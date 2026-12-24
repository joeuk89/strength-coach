"""The four fatigue triggers and the light-week proposal (docs/spec/week.md, "Fatigue triggers
and the light-week proposal")."""

import datetime
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from coach.core.check_in import DAY, Window
from coach.core.closed_week.against import TargetSet
from coach.core.cut import LightShape, light_shape
from coach.core.exposure import ExposureSet
from coach.core.flag import Flag, Scope, raise_flag
from coach.core.load_order import BAND_RESISTS, LoadOrder
from coach.core.prescription import PlanOverride
from coach.core.program.form import Deload

type ProposalState = Literal["propose", "watch", "none", "skipped"]

# rn:sleep-dieting.1: 7 hours a night; 4 of 7 nights and the 4-night floor are opinion.
SHORT_NIGHT_HOURS = 7
SHORT_NIGHTS = 4
MEASURED_NIGHTS = 4
NIGHTS_READ = 7
REPORTED_POOR = "reported_poor"
# rn:deloads.5: two triggers propose, one is a watch.
PROPOSE_AT = 2
# rn:deloads.4: below 3 completed hard weeks nothing is proposed.
MIN_HARD_WEEKS = 3
# rn:deloads.9: the standard deload takes 10 % off loads; rn:deloads.10 holds them for
# readiness or sleep alone.
LOAD_CUT_PCT = 10
LOAD_CUT_REASONS = ("ceiling", "rpe_drift", "niggle")
# rn:autoregulation.4: 1 RPE or more over target on 2 or more working sets.
DRIFT_RPE = 1
DRIFT_SETS = 2
# Load is compared in athlete units to two decimals.
LOAD_TOLERANCE = 0.005


@dataclass(frozen=True)
class Trigger:
    """`evidence` holds refs; sleep has no ref kind, so its evidence is `REPORTED_POOR`, the short
    nights' dates, or both."""

    name: str
    evidence: tuple[str, ...] = ()


def nights_read(check_in: datetime.date) -> tuple[datetime.date, ...]:
    """The 7 calendar nights ending the night before the check-in, oldest first."""
    return tuple(check_in - DAY * n for n in range(NIGHTS_READ, 0, -1))


def measured_nights(
    nights: Mapping[datetime.date, float], check_in: datetime.date
) -> dict[datetime.date, float]:
    return {night: nights[night] for night in nights_read(check_in) if night in nights}


def short_night(hours: float) -> bool:
    return hours < SHORT_NIGHT_HOURS


def short_sleep_week(
    nights: Mapping[datetime.date, float], check_in: datetime.date, answer: str | None
) -> Trigger | None:
    """One trigger whether the athlete's sleep answer, the measured nights or both hold it."""
    reported = (REPORTED_POOR,) if answer == "poor" else ()
    evidence = (*reported, *_too_many_short(nights, check_in))
    return Trigger("short_sleep_week", evidence) if evidence else None


def _too_many_short(
    nights: Mapping[datetime.date, float], check_in: datetime.date
) -> tuple[str, ...]:
    measured = measured_nights(nights, check_in)
    short = sorted(night for night, hours in measured.items() if short_night(hours))
    if len(measured) < MEASURED_NIGHTS or len(short) < SHORT_NIGHTS:
        return ()
    return tuple(night.isoformat() for night in short)


@dataclass(frozen=True)
class DriftExposure:
    """One exposure of a compound lift at its prescription, outside deload, light and return
    work: each logged working set beside its own prescribed set, and whether more working sets
    were logged than prescribed. `order` is its line's."""

    exercise_id: str
    date: datetime.date
    ref: str
    sets: tuple[tuple[ExposureSet, TargetSet], ...]
    extra: bool = False
    order: LoadOrder = BAND_RESISTS

    @property
    def judged(self) -> bool:
        return not self.extra and not any(_beyond(s, t, self.order) for s, t in self.sets)

    @property
    def drifted(self) -> bool:
        over = sum(
            1
            for s, t in self.sets
            if s.rpe is not None and t.rpe is not None and s.rpe - t.rpe >= DRIFT_RPE
        )
        return self.judged and over >= DRIFT_SETS

    @property
    def steady(self) -> bool:
        return self.judged and not self.drifted


@dataclass(frozen=True)
class NiggleHistory:
    """A niggle's dated status events, oldest first."""

    id: str
    events: tuple[tuple[datetime.date, str], ...]


@dataclass(frozen=True)
class Proposal:
    """`reasons` names the triggers that fired and `ceiling` when the count reached it; `shape`
    is the light week proposed, set only when `state` is `propose`."""

    state: ProposalState
    triggers: tuple[Trigger, ...]
    hard_weeks: int
    ceiling: int | None = None
    shape: LightShape | None = None

    @property
    def reasons(self) -> tuple[str, ...]:
        names = tuple(t.name for t in self.triggers)
        return (*names, "ceiling") if self.at_ceiling else names

    @property
    def at_ceiling(self) -> bool:
        return self.ceiling is not None and self.hard_weeks >= self.ceiling

    @property
    def line(self) -> str:
        """The Block line's proposal as the card states it."""
        if self.state == "skipped":
            return f"skipped ({self.hard_weeks} hard weeks)"
        return "light_week" if self.state == "propose" else "none"


def readiness_trigger(readiness: str | None) -> Trigger | None:
    return Trigger("readiness") if readiness == "poor" else None


def niggle_trigger(niggles: Iterable[NiggleHistory], window: Window) -> Trigger | None:
    fired = tuple(f"niggle:{n.id}" for n in niggles if _aggravated_in(n, window))
    return Trigger("niggle", fired) if fired else None


def rpe_drift(exposures: Iterable[DriftExposure], window: Window) -> Trigger | None:
    """Two consecutive drifting exposures of one lift, the later inside the window, after an
    earlier steady one; two with no steady one before read as load calibration."""
    by_lift: dict[str, list[DriftExposure]] = {}
    for exposure in sorted(exposures, key=lambda e: e.date):
        by_lift.setdefault(exposure.exercise_id, []).append(exposure)
    fired: list[str] = []
    for run in by_lift.values():
        for i in range(2, len(run)):
            first, second = run[i - 1], run[i]
            if (
                first.drifted
                and second.drifted
                and window.start <= second.date <= window.end
                and any(e.steady for e in run[: i - 1])
            ):
                fired.extend((first.ref, second.ref))
                break
    return Trigger("rpe_drift", tuple(fired)) if fired else None


def propose(triggers: Sequence[Trigger], *, hard_weeks: int, deload: Deload | None) -> Proposal:
    ceiling = deload.hard_weeks_ceiling if deload else None
    proposal = Proposal("none", tuple(triggers), hard_weeks, ceiling)
    if proposal.at_ceiling:
        state: ProposalState = "propose"
    elif hard_weeks < MIN_HARD_WEEKS:
        state = "skipped"
    elif len(triggers) >= PROPOSE_AT:
        state = "propose"
    else:
        state = "watch" if triggers else "none"
    if state != "propose":
        return Proposal(state, tuple(triggers), hard_weeks, ceiling)
    return Proposal(state, tuple(triggers), hard_weeks, ceiling, _shape(proposal, deload))


def light_week_flags(
    overrides: Iterable[PlanOverride],
    standing: Proposal | None,
    *,
    hard_weeks: int,
    deload: Deload | None,
    monday: datetime.date,
) -> list[Flag]:
    """The plan's `light_week` judged against the proposal standing (week.md; overrides.md)."""
    light = next((o for o in overrides if o.kind == "light_week"), None)
    if light is None:
        return []
    scope = Scope("week", monday)
    if standing is None or standing.shape is None:
        ceiling = deload.hard_weeks_ceiling if deload else None
        return [
            raise_flag(
                "light_week_unprompted",
                scope,
                {"hard_weeks": hard_weeks, "ceiling": ceiling},
                f"the plan takes a light week with no proposal standing ({hard_weeks} hard weeks)",
                rn="rn:deloads.4" if hard_weeks < MIN_HARD_WEEKS else "rn:deloads.3",
            )
        ]
    planned = light_shape(deload, light.params)
    if planned == standing.shape:
        return []
    return [
        raise_flag(
            "light_week_shape_off_trigger",
            scope,
            {
                "proposed_shape": _shape_json(standing.shape),
                "plan_shape": _shape_json(planned),
                "triggers": list(standing.reasons),
            },
            f"the plan's light week differs from the one {', '.join(standing.reasons)} proposed",
            rn="rn:deloads.5",
        )
    ]


def _shape_json(shape: LightShape) -> dict[str, object]:
    return {
        "set_cut_pct": shape.set_cut_pct,
        "load_cut_pct": shape.load_cut_pct,
        "rpe_cap": shape.rpe_cap,
    }


def _shape(proposal: Proposal, deload: Deload | None) -> LightShape:
    policy = light_shape(deload, {})
    if not set(proposal.reasons) & set(LOAD_CUT_REASONS):
        return policy
    return LightShape(policy.set_cut_pct, max(policy.load_cut_pct, LOAD_CUT_PCT), policy.rpe_cap)


def _aggravated_in(niggle: NiggleHistory, window: Window) -> bool:
    before = [status for day, status in niggle.events if day < window.start]
    if before and before[-1] == "aggravated":
        return True
    return any(
        status == "aggravated" and window.start <= day <= window.end
        for day, status in niggle.events
    )


def _beyond(logged: ExposureSet, target: TargetSet, order: LoadOrder) -> bool:
    """Heavier, or longer (more reps) than the set prescribed."""
    heavier = (
        logged.load is not None
        and target.load is not None
        and order.band_hardness(logged.load)
        > order.band_hardness(replace(logged.load, amount=target.load)) + LOAD_TOLERANCE
    )
    longer = logged.reps is not None and target.top is not None and logged.reps > target.top
    return heavier or longer
