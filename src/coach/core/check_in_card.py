"""The check-in card: seventeen fields in a fixed order, each prefilled from the store and asking
only what the store cannot know; a field with nothing to say is dropped (docs/spec/check-in.md,
"Views")."""

import datetime
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from coach.core.check_in import DeepReason, Window
from coach.core.closed_week.adherence import Adherence
from coach.core.closed_week.against import LineAgainst, TargetSet
from coach.core.closed_week.dose import lift_trailing_mean, trailing_mean
from coach.core.closed_week.sessions import SessionOutcome
from coach.core.closed_week.week import ClosedWeek
from coach.core.condition import NextStep
from coach.core.exercise_ladder import LadderRead
from coach.core.exposure import ExposureSet
from coach.core.fatigue import (
    SHORT_NIGHT_HOURS,
    Proposal,
    measured_nights,
    nights_read,
    short_night,
    short_sleep_week,
)
from coach.core.flag import Flag
from coach.core.lift_doubts import (
    ANSWERED_BY_REPAIR,
    EXPOSURES_DISAGREE,
    LOAD_TOO_HEAVY,
    LiftDoubt,
    LoggedLine,
    lift_doubts,
)
from coach.core.phase_trend import RATE_UNITS
from coach.core.progress import Progress
from coach.core.progress_facts import ladder_row, progress_facts
from coach.core.stall_steps import StallRead

FIELDS = (
    "header",
    "sessions",
    "week_kind",
    "block",
    "adherence",
    "dose",
    "lifts",
    "ladders",
    "readiness",
    "sleep",
    "weight_phase",
    "activities",
    "niggles",
    "follow_ups",
    "notes",
    "long_view",
    "deep_tier",
)
FIGURE_PRECISION = 2

type Facts = Mapping[str, object]


@dataclass(frozen=True)
class Ask:
    """A question the card leaves for the athlete, about one record when it names one;
    `detail` states the form the answer takes where the kind alone does not. `reason` names the
    rule that fired it and `params` the evidence the coach quotes."""

    kind: str
    about: str | None = None
    detail: Facts = field(default_factory=dict[str, object])
    reason: str | None = None
    params: Facts = field(default_factory=dict[str, object])


@dataclass(frozen=True)
class CardField:
    name: str
    facts: Facts
    asks: tuple[Ask, ...] = ()


@dataclass(frozen=True)
class Card:
    window: Window
    tier: str
    fields: tuple[CardField, ...]
    warnings: tuple[Flag, ...] = ()

    @property
    def catch_up(self) -> bool:
        return self.window.catch_up


def assemble(found: Iterable[CardField | None]) -> tuple[CardField, ...]:
    """The fields in card order, the dropped ones left out."""
    by_name = {f.name: f for f in found if f is not None}
    return tuple(by_name[name] for name in FIELDS if name in by_name)


def header(
    window: Window, tier: str, reasons: Sequence[DeepReason], plan_in_force: str | None
) -> CardField:
    return CardField(
        "header",
        {
            "window": {"start": window.start.isoformat(), "end": window.end.isoformat()},
            "tier": tier,
            "reasons": [r.describe() for r in reasons],
            "catch_up": window.catch_up,
            "plan_in_force": plan_in_force,
        },
    )


@dataclass(frozen=True)
class SessionRead:
    """One planned session as the card reads it; `closes` is whether this check-in closes its
    week, which is what makes an untrained session a Miss rather than still to come. `unmapped`
    are the Hevy titles its workouts logged that no Exercise carries, `notes` its workouts' Hevy
    notes."""

    outcome: SessionOutcome
    closes: bool
    unmapped: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def ref(self) -> str:
        session = self.outcome.session
        return f"planned_session:{session.date.isoformat()}/{session.session_id}"

    @property
    def state(self) -> str:
        outcome = self.outcome
        if outcome.cancelled:
            return "cancelled"
        if outcome.workouts and outcome.trained:
            return "matched"
        if outcome.trained:
            return "trained_unlogged"
        if outcome.rested:
            return "status_span"
        return "missed" if self.closes or outcome.miss_tagged else "to_come"

    @property
    def minutes(self) -> int | None:
        known = [w.minutes for w in self.outcome.workouts if w.minutes is not None]
        return sum(known) if known else None

    @property
    def session_rpe(self) -> float | None:
        """The mean working-set RPE over every workout; a hand-entered workout carries its own.
        A near-empty session has none: a single test set is no session's effort."""
        if self.outcome.near_empty:
            return None
        workouts = self.outcome.workouts
        rated = [
            s.rpe for w in workouts for e in w.exposures for s in e.working if s.rpe is not None
        ]
        if not rated:
            rated = [w.session_rpe for w in workouts if w.session_rpe is not None]
        return round(sum(rated) / len(rated), 1) if rated else None

    @property
    def skipped(self) -> tuple[LineAgainst, ...]:
        """The prescribed lines to ask about: none where the session has its own question, is
        practice, or logged no exercise at all, as a workout entered with only its minutes."""
        outcome = self.outcome
        asked_already = self.state != "matched" or outcome.near_empty
        if asked_already or outcome.session.kind == "practice":
            return ()
        if not self.unmapped and not any(line.logged for line in outcome.lines):
            return ()
        return tuple(line for line in outcome.lines if line.state == "not_logged")

    @property
    def unprescribed(self) -> tuple[str, ...]:
        """The exercises logged and not prescribed, by Hevy title where the library has none."""
        lines = self.outcome.lines
        return (*(ln.exercise for ln in lines if ln.state == "not_prescribed"), *self.unmapped)


@dataclass(frozen=True)
class NoteOn:
    """A Hevy note with the date and session of its workout; `exercise` is `None` on a workout's
    own note, and a Hevy title where the library has no such exercise."""

    date: datetime.date
    session: str | None
    text: str
    exercise: str | None = None


def sessions(reads: Sequence[SessionRead], other_notes: Sequence[NoteOn] = ()) -> CardField | None:
    """`other_notes` are the window's Hevy notes with no session or lift row to sit beside."""
    core = [r for r in reads if r.outcome.session.tier == "core"]
    optional = [r for r in reads if r.outcome.session.tier != "core"]
    if not core and not optional and not other_notes:
        return None
    rows: list[Facts] = []
    asks: list[Ask] = []
    for read in core:
        rows.append(_session_row(read))
        if read.state == "missed" and not read.outcome.miss_tagged:
            asks.append(Ask("miss_tag", read.ref))
        if read.state == "matched" and read.session_rpe is None and not read.outcome.near_empty:
            asks.append(Ask("session_rpe", read.ref))
    asks += [_skipped_ask(read, line) for read in reads for line in read.skipped]
    done = sum(1 for r in optional if r.outcome.trained)
    facts: dict[str, object] = {
        "core": rows,
        "optional": {"done": done, "planned": len(optional)},
    }
    if other_notes:
        facts["other_notes"] = [
            {
                "date": n.date.isoformat(),
                "session": n.session,
                "exercise": n.exercise,
                "note": n.text,
            }
            for n in other_notes
        ]
    return CardField("sessions", facts, tuple(asks))


def _skipped_ask(read: SessionRead, line: LineAgainst) -> Ask:
    """Why the line was skipped: `about` is what the athlete note that answers it is about."""
    return Ask(
        "skipped_line",
        f"exercise:{line.exercise}",
        params={
            "session": read.outcome.session.session_id,
            "date": read.outcome.workouts[0].date.isoformat(),
            "prescribed": [
                _prescribed_row(t) | ({} if t.seconds is None else {"seconds": t.seconds})
                for t in line.targets
            ],
            "unprescribed": list(read.unprescribed),
        },
    )


def _session_row(read: SessionRead) -> Facts:
    row: dict[str, object] = {
        "session": read.ref,
        "kind": read.outcome.session.kind,
        "state": read.state,
    }
    if read.outcome.workouts:
        row |= {
            "workouts": list(read.outcome.workout_ids),
            "minutes": read.minutes,
            "session_rpe": read.session_rpe,
        }
    row |= {
        "sets_logged": read.outcome.sets_logged,
        "sets_prescribed": read.outcome.sets_prescribed,
        "gate_passed": read.outcome.passed,
    }
    against = read.outcome.against
    if against is not None:
        row["against"] = {
            "reps_missed": against.reps_missed,
            "effort_off": against.effort_off,
            "rpe_missing": against.rpe_missing,
        }
    if read.notes:
        row["notes"] = list(read.notes)
    return row


def week_kind(closing: Sequence[ClosedWeek]) -> CardField | None:
    if not closing:
        return None
    return CardField("week_kind", {"weeks": [_week_row(w) for w in closing]})


def _week_row(week: ClosedWeek) -> Facts:
    gate = [s for s in week.sessions if s.in_gate]
    return {
        "monday": week.monday.isoformat(),
        "kind": week.kind,
        "trained": f"{sum(1 for s in gate if s.trained)}/{len(gate)}",
        "gate_passed": f"{sum(1 for s in gate if s.passed)}/{len(gate)}",
    }


def block(
    current: Proposal,
    *,
    block_id: str | None,
    standing: Proposal | None = None,
    standing_from: str | None = None,
) -> CardField:
    """The hard weeks and triggers are this window's. `standing` is the proposal of the earlier
    check-in `standing_from` that nothing has answered; it is the proposal shown unless this
    window proposes afresh."""
    shown = standing if standing is not None and current.state != "propose" else current
    facts: dict[str, object] = {
        "block": block_id,
        "hard_weeks": current.hard_weeks,
        "ceiling": current.ceiling,
        "triggers": [{"trigger": t.name, "evidence": list(t.evidence)} for t in current.triggers],
        "proposal": shown.line,
    }
    if current.state == "watch":
        facts["watch"] = current.triggers[0].name
    if shown.shape is not None:
        facts["shape"] = {
            "set_cut_pct": shown.shape.set_cut_pct,
            "load_cut_pct": shown.shape.load_cut_pct,
            "rpe_cap": shown.shape.rpe_cap,
        }
        facts["reasons"] = list(shown.reasons)
    if standing_from is not None:
        facts["standing_from"] = standing_from
    return CardField("block", facts)


def adherence(found: Adherence) -> CardField:
    figure = None if found.figure is None else round(found.figure, FIGURE_PRECISION)
    return CardField("adherence", {"figure": figure, "weeks": found.weeks, "state": found.state})


def dose(closing: Sequence[ClosedWeek], weeks: Sequence[ClosedWeek]) -> CardField | None:
    """The newest closing week's delivered dose per muscle and per priority lift against the
    version's targets, beside the trailing four-ordinary-week mean."""
    if not closing or closing[-1].dose_target is None:
        return None
    latest = closing[-1]
    muscles = sorted(set(latest.dose) | {m for w in weeks for m in w.dose})
    rows = [
        {
            "muscle": muscle,
            "delivered": latest.dose.get(muscle, 0),
            "mean": _rounded(trailing_mean(weeks, muscle)),
        }
        for muscle in muscles
    ]
    lifts = [
        {
            "lift": lift,
            "delivered": latest.lift_dose.get(lift, 0),
            "target": target,
            "mean": _rounded(lift_trailing_mean(weeks, lift)),
        }
        for lift, target in latest.lift_dose_target.items()
    ]
    return CardField("dose", {"target": latest.dose_target, "muscles": rows, "lifts": lifts})


@dataclass(frozen=True)
class ExposureSource:
    """The exposure a lift row's figure was read from, which may lie before the window."""

    exposure: str
    date: datetime.date
    session: str | None


@dataclass(frozen=True)
class LiftRead:
    """A lift trained in the window: its last top set and its e1RM before and after the window,
    in athlete units, with the exposure each was read from and how many exposures of the lift
    the window holds. A timed lift adds the seconds of each working set of that exposure and
    the seconds its line prescribed. `notes` are the Hevy notes on its exposures in the window."""

    exercise_id: str
    priority: bool
    compound: bool
    top_set: tuple[float | None, int | None, float | None]
    e1rm: float | None = None
    e1rm_before: float | None = None
    seconds: tuple[int | None, ...] = ()
    prescribed_seconds: int | None = None
    top_from: ExposureSource | None = None
    e1rm_from: ExposureSource | None = None
    exposures: int = 1
    notes: tuple[NoteOn, ...] = ()

    @property
    def timed(self) -> bool:
        return any(s is not None for s in self.seconds)


def lifts(
    reads: Sequence[LiftRead], *, emphasis: str, lines: Sequence[LoggedLine] = ()
) -> CardField | None:
    """Priority lifts lead, then compounds. A logged RPE is the athlete's answer: a lift is
    asked about only where its `lines` leave a doubt, and soreness and niggles always; a line
    logged well under its prescribed RPE is stated on the lift's row. e1RM rows compounds
    first."""
    if not reads:
        return None
    ordered = sorted(reads, key=lambda r: (not r.priority, not r.compound, r.exercise_id))
    shown = {r.exercise_id for r in reads}
    mine = [line for line in lines if line.exercise in shown]
    asks = (*(_doubt_ask(d) for d in lift_doubts(mine)), Ask("soreness_and_niggles"))
    under: dict[str, list[Facts]] = {}
    for line in mine:
        if line.under_authored:
            under.setdefault(line.exercise, []).append(
                {"session": line.session_id, "date": line.date.isoformat(), "rpe_gap": line.rpe_gap}
            )
    rows = [_lift_row(r, under.get(r.exercise_id, [])) for r in ordered]
    return CardField("lifts", {"emphasis": emphasis, "rows": rows}, asks)


def _doubt_ask(doubt: LiftDoubt) -> Ask:
    if doubt.reason in ANSWERED_BY_REPAIR:
        exposures = [quote for line in doubt.lines for quote in _repairable_quotes(line)]
    elif doubt.reason == LOAD_TOO_HEAVY:
        exposures = [_top_quoted(line) for line in doubt.lines]
    else:
        with_e1rm = doubt.reason == EXPOSURES_DISAGREE
        exposures = [_quoted(line, with_e1rm=with_e1rm) for line in doubt.lines]
    return Ask(
        "lift_doubt",
        f"exercise:{doubt.exercise}",
        reason=doubt.reason,
        params={"exposures": exposures},
    )


def _repairable_quotes(line: LoggedLine) -> list[dict[str, object]]:
    """One quote per workout the line was logged in, since the answer is repaired onto a
    workout's sets by position. The prescribed sets are shared out in the order they pair, the
    last workout taking those never logged."""
    quotes: list[dict[str, object]] = []
    left = line.line.targets
    for exposure in line.exposures:
        last = exposure is line.exposures[-1]
        mine = left if last else left[: len(exposure.working)]
        left = left[len(mine) :]
        quotes.append(
            {
                "session": line.session_id,
                "date": exposure.date.isoformat(),
                "repair": f"workout:{exposure.workout_id}/{line.exercise}",
                "logged": [
                    {"position": s.position, **_logged_row(s), "seconds": s.duration_s}
                    for s in exposure.working
                ],
                "prescribed": [_prescribed_row(t) | {"seconds": t.seconds} for t in mine],
            }
        )
    return quotes


def _quoted(line: LoggedLine, *, with_e1rm: bool) -> dict[str, object]:
    quote: dict[str, object] = {
        "session": line.session_id,
        "date": line.date.isoformat(),
        "logged": [_logged_row(s) for s in line.line.logged],
        "prescribed": [_prescribed_row(t) for t in line.line.targets],
    }
    if with_e1rm:
        e1rm = line.e1rm
        quote["e1rm"] = None if e1rm is None else e1rm.amount
    return quote


def _top_quoted(line: LoggedLine) -> dict[str, object]:
    """The top set alone, beside the one prescribed for it."""
    return {
        "session": line.session_id,
        "date": line.date.isoformat(),
        "logged": [] if line.top is None else [_logged_row(line.top.logged)],
        "prescribed": [_prescribed_row(t) for t in line.line.targets[:1]],
    }


def _logged_row(s: ExposureSet) -> dict[str, object]:
    return {"load": None if s.load is None else s.load.amount, "reps": s.reps, "rpe": s.rpe}


def _prescribed_row(t: TargetSet) -> dict[str, object]:
    return {"reps": t.reps, "reps_top": t.top, "rpe": t.rpe, "load": t.load}


def _lift_row(read: LiftRead, under_authored: Sequence[Facts]) -> Facts:
    row: dict[str, object] = {
        "exercise": read.exercise_id,
        "priority": read.priority,
        "top_set": {
            "load": read.top_set[0],
            "reps": read.top_set[1],
            "rpe": read.top_set[2],
            **_where(read.top_from),
        },
        "e1rm": read.e1rm,
        "e1rm_before": read.e1rm_before,
        "exposures": read.exposures,
        "e1rm_from": None if read.e1rm_from is None else _source(read.e1rm_from),
    }
    if read.timed:
        row["seconds"] = list(read.seconds)
        row["prescribed_seconds"] = read.prescribed_seconds
    if under_authored:
        row["under_authored_rpe"] = list(under_authored)
    if read.notes:
        row["notes"] = [
            {"date": n.date.isoformat(), "session": n.session, "note": n.text} for n in read.notes
        ]
    return row


def _source(source: ExposureSource) -> Facts:
    return {"exposure": source.exposure, **_where(source)}


def _where(source: ExposureSource | None) -> Facts:
    if source is None:
        return {}
    return {"date": source.date.isoformat(), "session": source.session}


def ladders(reads: Sequence[LadderRead]) -> CardField | None:
    """Every `exercise_ladder` line on its standing rung; a `manual` rung with a rung above it
    asks the athlete whether they are ready for it, since the logs cannot tell."""
    if not reads:
        return None
    rows = [ladder_row(r) for r in reads]
    asks = tuple(
        Ask("ready_for_next_rung", f"line:{r.line.session_id}/{r.line.exercise}")
        for r in reads
        if r.needed is None and r.next is not None
    )
    return CardField("ladders", {"rows": rows}, asks)


def readiness(previous: str | None) -> CardField:
    return CardField("readiness", {"previous": previous}, (Ask("readiness"),))


def sleep(nights: Mapping[datetime.date, float], check_in: datetime.date) -> CardField:
    """The nights the Short-sleep week reads; with none of them stored, the ask names those
    nights and the hours under which a night is short."""
    measured = measured_nights(nights, check_in)
    facts = {
        "nights": len(measured),
        "short_nights": sum(1 for hours in measured.values() if short_night(hours)),
        "short_sleep_week": short_sleep_week(nights, check_in) is not None,
    }
    return CardField("sleep", facts, () if measured else (_sleep_ask(check_in),))


def _sleep_ask(check_in: datetime.date) -> Ask:
    return Ask(
        "sleep_nights",
        detail={
            "record": "sleep_night",
            "under_hours": SHORT_NIGHT_HOURS,
            "nights": [night.isoformat() for night in nights_read(check_in)],
            "give": (
                f"night and hours for every night under {SHORT_NIGHT_HOURS} hours; "
                "other nights optional"
            ),
        },
    )


@dataclass(frozen=True)
class PhaseRead:
    id: str
    kind: str
    target_rate: float
    observed_rate: float | None
    until: Facts
    met: bool


def weight_phase(
    weigh_ins: int, average: float | None, units: str, phase: PhaseRead | None
) -> CardField:
    facts: dict[str, object] = {
        "weigh_ins": weigh_ins,
        "average_14_days": None if average is None else round(average, 1),
        "units": units,
    }
    if phase is not None:
        facts["phase"] = _phase_row(phase)
    return CardField("weight_phase", facts, () if weigh_ins else (Ask("weigh_in"),))


def _phase_row(phase: PhaseRead) -> dict[str, object]:
    return {
        "id": phase.id,
        "kind": phase.kind,
        "target_rate": phase.target_rate,
        "observed_rate": phase.observed_rate,
        "rate_units": RATE_UNITS,
        "until": phase.until,
    }


@dataclass(frozen=True)
class ActivityRead:
    id: str
    date: datetime.date
    kind: str
    minutes: int | None
    rpe: float
    quality: bool


def activities(
    reads: Sequence[ActivityRead], *, cap: int, spikes: Sequence[str]
) -> CardField | None:
    if not reads:
        return None
    rows = [
        {
            "id": r.id,
            "date": r.date.isoformat(),
            "kind": r.kind,
            "minutes": r.minutes,
            "rpe": r.rpe,
            "quality": r.quality,
        }
        for r in reads
    ]
    quality = sum(1 for r in reads if r.quality)
    return CardField(
        "activities", {"rows": rows, "quality": quality, "cap": cap, "run_spikes": list(spikes)}
    )


@dataclass(frozen=True)
class NiggleRead:
    id: str
    site: str
    status: str
    constraints: int


def niggles(reads: Sequence[NiggleRead]) -> CardField | None:
    if not reads:
        return None
    rows = [
        {"id": r.id, "site": r.site, "status": r.status, "constraints": r.constraints}
        for r in reads
    ]
    return CardField(
        "niggles", {"open": rows}, tuple(Ask("niggle_status", f"niggle:{r.id}") for r in reads)
    )


@dataclass(frozen=True)
class FollowUpRead:
    id: str
    text: str
    due: datetime.date | None
    step: NextStep | None = None

    def due_by(self, day: datetime.date) -> bool:
        return self.due is not None and self.due <= day


def follow_ups(reads: Sequence[FollowUpRead], *, on: datetime.date, deep: bool) -> CardField | None:
    """Those due; a deep check-in lists every open one and asks a disposition each, and whether
    a condition only the athlete can tell is met."""
    listed = [r for r in reads if deep or r.due_by(on)]
    if not listed:
        return None
    return CardField(
        "follow_ups",
        {"listed": [_follow_up_row(r) for r in listed]},
        tuple(ask for r in listed for ask in _follow_up_asks(r)),
    )


def _follow_up_row(read: FollowUpRead) -> Facts:
    row: Facts = {
        "id": read.id,
        "text": read.text,
        "due": None if read.due is None else read.due.isoformat(),
    }
    return row if read.step is None else {**row, **read.step.describe()}


def _follow_up_asks(read: FollowUpRead) -> tuple[Ask, ...]:
    about = f"follow_up:{read.id}"
    disposition = Ask("disposition", about)
    if read.step is None or not read.step.athlete_tells:
        return (disposition,)
    return (Ask("condition_met", about), disposition)


@dataclass(frozen=True)
class NoteRead:
    date: datetime.date
    text: str
    about: str | None = None


def notes(reads: Sequence[NoteRead]) -> CardField | None:
    if not reads:
        return None
    rows = [{"date": r.date.isoformat(), "text": r.text, "about": r.about} for r in reads]
    return CardField("notes", {"notes": rows})


def long_view(
    steps: Sequence[NextStep],
    stalls: Mapping[str, StallRead],
    phase: PhaseRead | None,
    *,
    deep: bool,
) -> CardField | None:
    """The open next steps, the stalled priority lifts by exercise, each with its state and next
    stall step, and the open Phase, asking only where there is a decision to make. A deep card asks
    about each next step under its follow-ups."""
    facts: dict[str, object] = {}
    asks: list[Ask] = []
    if steps:
        facts["next_steps"] = [step.describe() for step in steps]
    if not deep:
        asks += [Ask("disposition", f"follow_up:{s.id}") for s in steps if s.read.met is not None]
    if stalls:
        facts["stalls"] = [
            {
                "exercise": exercise,
                "stall_streak": len(read.stall.streak),
                **read.describe(),
            }
            for exercise, read in stalls.items()
        ]
    if phase is not None:
        facts["phase"] = {**_phase_row(phase), "met": phase.met}
        if phase.met or (deep and phase.until["kind"] == "coachs_call"):
            asks.append(Ask("keep_or_close", f"phase:{phase.id}"))
    return CardField("long_view", facts, tuple(asks)) if facts else None


@dataclass(frozen=True)
class DeepRead:
    """`report` is `coach progress` on the card's date; a recorded check-in carries none."""

    misses_by_tag: Mapping[str, int] = field(default_factory=dict[str, int])
    observations: tuple[str, ...] = ()
    report: Progress | None = None


def deep_tier(read: DeepRead, *, tier: str) -> CardField | None:
    if tier != "deep":
        return None
    facts: dict[str, object] = {
        "misses_by_tag": dict(read.misses_by_tag),
        "observations": list(read.observations),
    }
    if read.report is not None:
        facts["progress"] = progress_facts(read.report)
        facts["signals"] = [
            {"exercise": s.scope.exercise_id, "signal": s.code} for s in read.report.signals
        ]
    return CardField(
        "deep_tier",
        facts,
        tuple(Ask("confirm_or_retire", f"observation:{o}") for o in read.observations),
    )


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, FIGURE_PRECISION)
