"""What the log cannot answer about a lift in a check-in window (docs/spec/check-in.md, "Views",
the Lifts row). A logged RPE is the athlete's answer: a lift is asked about only when a set the
scheme reads carries none, or its sets do not add up."""

import datetime
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from coach.core.closed_week.against import ROUNDING, LineAgainst
from coach.core.closed_week.sessions import SessionOutcome
from coach.core.e1rm import PRECISION, set_e1rm
from coach.core.exposure import Exposure
from coach.core.load import Load
from coach.core.program.form import Line
from coach.core.registries.schemes import SCHEMES, RpeOn, Scheme
from coach.core.rpe_gap import RPE_GAP
from coach.core.too_heavy import TopSet, top_set

type Reason = str

RPE_MISSING: Reason = "rpe_missing"
REPS_SHORT_AT_LOW_RPE: Reason = "reps_short_at_low_rpe"
EXPOSURES_DISAGREE: Reason = "exposures_disagree"
EFFORT_MISSING: Reason = "effort_missing"
LOAD_TOO_HEAVY: Reason = "load_too_heavy"
ANSWERED_BY_REPAIR = (RPE_MISSING, EFFORT_MISSING)
# Opinion: e1RMs from two exposures of a lift more than a fifth apart cannot both be right,
# beyond the day-to-day swing a rated RPE carries.
DISAGREE_SHARE = 0.2


@dataclass(frozen=True)
class LoggedLine:
    """One lift's sets in one session of the window beside the prescription, from the
    plan-against-log read. `rpe_on` is where the line's scheme reads RPE; a `capped` line took a
    return band, whose RPE cap sits under the prescribed RPE, so no RPE gap is read on it. An
    `effort_asked` line's template takes no RPE, so its effort is asked of the athlete.
    `exposures` are what the line's sets were logged in, one per workout in workout order. `top`
    is the logged top set of a `top_backoff` line; `light_week` says its week was a light one."""

    session_id: str | None
    date: datetime.date
    line: LineAgainst
    rpe_on: RpeOn
    capped: bool = False
    effort_asked: bool = False
    exposures: tuple[Exposure, ...] = ()
    top: TopSet | None = None
    light_week: bool = False

    @property
    def ordinary(self) -> bool:
        return not self.capped and not self.light_week

    @property
    def exercise(self) -> str:
        return self.line.exercise

    @property
    def rpe_missing(self) -> bool:
        """A set the scheme reads has no RPE against a prescribed one that authored it."""
        if self.line.hold or self.rpe_on == "none" or self.effort_asked:
            return False
        read = self.line.pairs[:1] if self.rpe_on == "top" else self.line.pairs
        return any(s.rpe is None and t.rpe is not None for s, t in read)

    @property
    def effort_missing(self) -> bool:
        """An effort-asked line whose logged sets carry no stored effort."""
        logged = self.line.logged
        return self.effort_asked and bool(logged) and all(s.rpe is None for s in logged)

    @property
    def short_at_low_rpe(self) -> bool:
        """A set short of the range's bottom at an RPE well under the prescribed one."""
        return not self.capped and any(
            short and off is not None and _well_under(off)
            for short, off in zip(self.line.reps_short, self.line.rpe_off, strict=True)
        )

    @property
    def rpe_gap(self) -> float | None:
        """The mean of logged minus prescribed RPE over the sets that carry both."""
        if self.capped:
            return None
        offs = [off for off in self.line.rpe_off if off is not None]
        return round(sum(offs) / len(offs), PRECISION) if offs else None

    @property
    def under_authored(self) -> bool:
        gap = self.rpe_gap
        return gap is not None and _well_under(gap)

    @property
    def e1rm(self) -> Load | None:
        """The best e1RM among the sets that carry an RPE."""
        points = [p for s in self.line.logged if s.rpe is not None and (p := set_e1rm(s))]
        return max(points, key=lambda p: p.total, default=None)


@dataclass(frozen=True)
class LiftDoubt:
    exercise: str
    reason: Reason
    lines: tuple[LoggedLine, ...]


def logged_lines(outcome: SessionOutcome, *, light_week: bool = False) -> tuple[LoggedLine, ...]:
    """Every line of a matched session that logged sets, dated by the first workout logging it."""
    session = outcome.session
    found: list[LoggedLine] = []
    for line in outcome.lines:
        if not line.logged:
            continue
        exposures = tuple(
            e for w in outcome.workouts for e in w.exposures if e.exercise_id == line.exercise
        )
        authored = _authored(session.lines, line.exercise)
        scheme = _scheme(authored)
        found.append(
            LoggedLine(
                session.session_id,
                exposures[0].date,
                line,
                "every_working" if scheme is None else scheme.rpe_on,
                line.exercise in outcome.work.returned,
                scheme is not None and _effort_asked(scheme, line),
                exposures,
                None if authored is None else top_set(authored, line.logged),
                light_week,
            )
        )
    return tuple(found)


def unmatched_line(exposure: Exposure) -> LoggedLine:
    """A lift logged in a workout no planned session in the window took: nothing prescribed."""
    line = LineAgainst(exposure.exercise_id, "not_prescribed", (), exposure.working)
    return LoggedLine(exposure.session_id, exposure.date, line, "none")


def lift_doubts(lines: Iterable[LoggedLine]) -> tuple[LiftDoubt, ...]:
    """One doubt per lift and reason, the lift's lines that raise it quoted, in lift order."""
    by_lift: dict[str, list[LoggedLine]] = {}
    for line in lines:
        by_lift.setdefault(line.exercise, []).append(line)
    found: list[LiftDoubt] = []
    for exercise, mine in sorted(by_lift.items()):
        unrated = tuple(line for line in mine if line.rpe_missing)
        if unrated:
            found.append(LiftDoubt(exercise, RPE_MISSING, unrated))
        unasked = tuple(line for line in mine if line.effort_missing)
        if unasked:
            found.append(LiftDoubt(exercise, EFFORT_MISSING, unasked))
        short = tuple(line for line in mine if line.short_at_low_rpe)
        if short:
            found.append(LiftDoubt(exercise, REPS_SHORT_AT_LOW_RPE, short))
        heavy = _too_heavy(mine)
        if heavy:
            found.append(LiftDoubt(exercise, LOAD_TOO_HEAVY, heavy))
        apart = _far_apart(mine)
        if apart:
            found.append(LiftDoubt(exercise, EXPOSURES_DISAGREE, apart))
    return tuple(found)


def _too_heavy(lines: Iterable[LoggedLine]) -> tuple[LoggedLine, ...]:
    """Each session's newest top set where it was too heavy, light and return weeks left out: the
    exposure the plan's own `load_too_heavy` reads."""
    newest = {
        line.session_id: line
        for line in sorted(lines, key=lambda line: line.date)
        if line.top is not None and line.ordinary
    }
    return tuple(line for line in newest.values() if line.top is not None and line.top.too_heavy)


def _far_apart(lines: Sequence[LoggedLine]) -> tuple[LoggedLine, ...]:
    """The lift's highest and lowest e1RM lines, in date order, when they are too far apart."""
    rated = [(line, e1rm) for line in lines if (e1rm := line.e1rm) is not None]
    if len(rated) < 2:
        return ()
    high = max(rated, key=lambda r: r[1].total)
    low = min(rated, key=lambda r: r[1].total)
    if low[1].total >= (1 - DISAGREE_SHARE) * high[1].total:
        return ()
    return tuple(sorted((high[0], low[0]), key=lambda line: line.date))


def _well_under(off: float) -> bool:
    return off <= -RPE_GAP + ROUNDING


def _effort_asked(scheme: Scheme, line: LineAgainst) -> bool:
    """`timed_load`, and an `exercise_ladder` line prescribed on a duration rung."""
    on_duration_rung = scheme.name == "exercise_ladder" and any(
        t.seconds is not None for t in line.targets
    )
    return scheme.effort_asked or on_duration_rung


def _authored(lines: Sequence[Line], exercise: str) -> Line | None:
    """A line swapped to another exercise froze under that exercise; its scheme is unknown here,
    so the prescription's own authored RPE says where it is read."""
    return next((e for e in lines if exercise == e.exercise or exercise in e.rung_exercises), None)


def _scheme(line: Line | None) -> Scheme | None:
    name = None if line is None else line.scheme.name
    return SCHEMES.get(name) if name is not None and name in SCHEMES else None
