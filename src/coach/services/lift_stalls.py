"""How each priority lift is judged and whether it has stalled: what `coach progress`, the
check-in card's long view and the deep due rule share (docs/spec/prescription.md, "Stalls")."""

import datetime
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from coach.core.config import Units
from coach.core.exposure import Exposure
from coach.core.line_history import newest_first, ordinary, since_redesign
from coach.core.prescription import DecisionInForce
from coach.core.stall import JudgedLine, Stall, judged_line, open_stall
from coach.core.stall_steps import StallRead, StallStep, stall_read
from coach.services.closed_weeks import WeekLog
from coach.services.history import read_history
from coach.services.ladders import RUNG_DECISIONS, standing_line
from coach.store import decisions, goals, phases, programs
from coach.store.connection import Connection


@dataclass(frozen=True)
class JudgedLift:
    """A lift on its judged line, None where no judged session has it. `history` is what that
    line's session logged under its current scheme, ordinary exposures newest first."""

    exercise_id: str
    judged: JudgedLine | None = None
    history: tuple[Exposure, ...] = ()
    stall: StallRead | None = None


def judged_priority_lifts(
    conn: Connection,
    *,
    on: datetime.date,
    units: Units,
    zone: datetime.tzinfo,
    log: WeekLog | None = None,
) -> tuple[JudgedLift, ...]:
    """The current Goal's priority lifts in its order. `log` is the closed-week log already built
    for the same store, if any."""
    goal_id = goals.current_id(conn)
    stored = goals.get(conn, goal_id) if goal_id else None
    if stored is None:
        return ()
    log = log or WeekLog(conn, units)
    versions = programs.newest_first(conn)
    exposures = read_history(conn, units, log).lifting
    rungs = decisions.in_force_dated(conn, on, RUNG_DECISIONS, zone)
    opened = programs.block_opened(conn)
    redesigned = None if opened is None else datetime.date.fromisoformat(opened)
    steps = stall_steps_taken(conn, on=on, zone=zone)
    phase = phases.in_force(conn)

    def read(exercise: str, stall: Stall) -> StallRead:
        return stall_read(
            stall,
            [s for s in steps if s.exercise_id == exercise],
            on=on,
            deficit=phase is not None and phase.kind == "deficit",
            ordinary=lambda monday: log.week(monday).ordinary,
        )

    return tuple(
        _judged_lift(exercise, versions, exposures, rungs, redesigned, on, read)
        for exercise in stored.goal.priority_lifts
    )


def stall_steps_taken(
    conn: Connection, *, on: datetime.date, zone: datetime.tzinfo
) -> tuple[StallStep, ...]:
    """Every step recorded up to `on`, on any lift and in any stall."""
    return tuple(s for s in decisions.stall_steps(conn, zone) if s.on <= on)


def open_stalls(
    conn: Connection,
    *,
    on: datetime.date,
    units: Units,
    zone: datetime.tzinfo,
    log: WeekLog | None = None,
) -> dict[str, StallRead]:
    """The stalled priority lifts by exercise, in the Goal's order."""
    lifts = judged_priority_lifts(conn, on=on, units=units, zone=zone, log=log)
    return {lift.exercise_id: lift.stall for lift in lifts if lift.stall is not None}


def _judged_lift(
    exercise: str,
    versions: Sequence[programs.VersionRow],
    exposures: Sequence[Exposure],
    rungs: Sequence[DecisionInForce],
    redesigned: datetime.date | None,
    on: datetime.date,
    read: Callable[[str, Stall], StallRead],
) -> JudgedLift:
    judged = judged_line(versions[0].form, exercise) if versions else None
    if judged is None:
        return JudgedLift(exercise)
    since = _scheme_since(versions, exercise, judged.line.scheme.name)
    history = ordinary(
        newest_first(
            e
            for e in exposures
            if e.session_id in (None, judged.session_id) and since <= e.date <= on
        )
    )
    standing, counted = standing_line(
        judged.line,
        judged.session_id,
        rungs,
        since_redesign(history, redesigned),
        adopted=versions[0].adopted_on,
    )
    # A ladder is read on its standing rung's exercise alone.
    on_lift = [e for e in counted if e.exercise_id == standing.exercise]
    stall = open_stall(standing, on_lift)
    return JudgedLift(exercise, judged, history, None if stall is None else read(exercise, stall))


def _scheme_since(
    versions: Sequence[programs.VersionRow], exercise: str, scheme: str
) -> datetime.date:
    """The adoption date of the oldest version in the unbroken run giving the exercise's judged
    line its current scheme."""
    since = versions[0].adopted_on
    for version in versions:
        judged = judged_line(version.form, exercise)
        if judged is None or judged.line.scheme.name != scheme:
            break
        since = version.adopted_on
    return since
