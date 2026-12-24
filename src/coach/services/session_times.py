"""What the store says about how long sessions take (docs/spec/program.md, "Adopt";
docs/spec/week.md, "A session running over")."""

from collections.abc import Sequence

from coach.core.closed_week.sessions import SessionOutcome
from coach.core.closed_week.week import ClosedWeek
from coach.core.flag import Flag
from coach.core.program.estimate import SessionRatio
from coach.core.program.form import AdoptedForm
from coach.core.session_times import (
    LoggedSession,
    TimedSet,
    calibrates,
    form_on,
    logged_minutes,
    session_ratio,
    sessions_run_over,
    trained_on,
)
from coach.services.closed_weeks import WeekLog
from coach.store import programs
from coach.store.connection import Connection


def athlete_ratio(conn: Connection, log: WeekLog, weeks: Sequence[ClosedWeek]) -> SessionRatio:
    versions = _versions(conn)
    return session_ratio(
        logged
        for week in weeks
        for outcome in week.sessions
        if calibrates(outcome) and (logged := _logged(log, versions, outcome)) is not None
    )


def run_over_warnings(conn: Connection, weeks: Sequence[ClosedWeek]) -> tuple[Flag, ...]:
    return sessions_run_over(_versions(conn), [o for week in weeks for o in week.sessions])


def _versions(conn: Connection) -> list[AdoptedForm]:
    return [AdoptedForm(row.adopted_on, row.form) for row in programs.newest_first(conn)]


def _logged(
    log: WeekLog, versions: Sequence[AdoptedForm], outcome: SessionOutcome
) -> LoggedSession | None:
    minutes = logged_minutes(outcome)
    if minutes is None:
        return None
    on = trained_on(outcome)
    form = form_on(versions, on)
    authored = form.session(outcome.session.session_id) if form else None
    return LoggedSession(
        on,
        minutes,
        authored.lines if authored else outcome.session.lines,
        tuple(
            TimedSet(log.exercise_of(logged), logged.duration_s)
            for workout_id in outcome.workout_ids
            for logged in log.stored_sets[workout_id]
        ),
    )
