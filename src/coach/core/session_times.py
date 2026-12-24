"""How long the athlete's sessions take: the ratio that scales the session estimate
(docs/spec/program.md, "Adopt") and the sessions that keep running over their minutes
(docs/spec/week.md, "A session running over")."""

import datetime
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from statistics import median

from coach.core.closed_week.sessions import SessionOutcome
from coach.core.flag import Flag, Scope, raise_flag
from coach.core.program.estimate import MIN_CALIBRATING_SESSIONS, SessionRatio, work_s
from coach.core.program.form import Line, ProgramForm, Session

# Opinion, all three: enough sessions for a steady median, and a habit rather than one bad day.
RATIO_SESSIONS = 8
RECENT_OCCURRENCES = 4
OVER_OCCURRENCES = 3


@dataclass(frozen=True)
class TimedSet:
    """One logged set of any type; `exercise_id` is None where the library has no such
    exercise."""

    exercise_id: str | None
    duration_s: int | None = None


@dataclass(frozen=True)
class LoggedSession:
    """A trained session's minutes and sets over all its workouts, with the lines the program
    gave it that day."""

    date: datetime.date
    minutes: int
    lines: tuple[Line, ...]
    sets: tuple[TimedSet, ...]


@dataclass(frozen=True)
class AdoptedForm:
    adopted: datetime.date
    form: ProgramForm


def form_on(versions: Sequence[AdoptedForm], day: datetime.date) -> ProgramForm | None:
    """The program in force on `day`, of versions newest first."""
    return next((version.form for version in versions if version.adopted <= day), None)


def trained_on(outcome: SessionOutcome) -> datetime.date:
    """The day the session was logged, which a standing or a claimed one need not share with its
    plan."""
    return outcome.workouts[0].date if outcome.workouts else outcome.session.date


def logged_minutes(outcome: SessionOutcome) -> int | None:
    """The minutes over every workout; None unless each has some."""
    known = [w.minutes for w in outcome.workouts if w.minutes is not None]
    return sum(known) if known and len(known) == len(outcome.workouts) else None


def calibrates(outcome: SessionOutcome) -> bool:
    return (
        outcome.session.kind == "lifting"
        and outcome.trained
        and not outcome.near_empty
        and logged_minutes(outcome) is not None
    )


def session_ratio(logged: Iterable[LoggedSession]) -> SessionRatio:
    """The median of logged time over the formula's across the newest sessions, never below 1;
    exactly 1 while too few sessions say otherwise."""
    timed = [
        (session.date, Fraction(session.minutes * 60) / seconds)
        for session in logged
        if (seconds := _formula_seconds(session)) is not None
    ]
    newest = sorted(timed, key=lambda t: t[0], reverse=True)[:RATIO_SESSIONS]
    if len(newest) < MIN_CALIBRATING_SESSIONS:
        return SessionRatio(sessions=len(newest))
    return SessionRatio(max(Fraction(1), median(ratio for _, ratio in newest)), len(newest))


def _formula_seconds(session: LoggedSession) -> Fraction | None:
    """The formula over the sets logged; None with no set or no line to take a rest from."""
    if not session.sets or not session.lines:
        return None
    mean_rest = Fraction(sum(line.rest_s for line in session.lines), len(session.lines))
    rests = {
        exercise: Fraction(line.rest_s)
        for line in session.lines
        for exercise in (line.exercise, *line.rung_exercises)
    }
    return sum(
        (work_s(s.duration_s) + rests.get(s.exercise_id or "", mean_rest) for s in session.sets),
        Fraction(0),
    )


def sessions_run_over(
    versions: Sequence[AdoptedForm], outcomes: Iterable[SessionOutcome]
) -> tuple[Flag, ...]:
    """A flag per session of the program in force, the first of `versions`, that keeps running
    over its minutes."""
    if not versions:
        return ()
    trained = sorted((o for o in outcomes if o.trained), key=trained_on)
    found = (
        _runs_over(
            session,
            [o for o in trained if o.session.session_id == session.id],
            _last_changed(session, versions),
        )
        for session in versions[0].form.sessions
    )
    return tuple(flag for flag in found if flag is not None)


def _runs_over(
    session: Session, trained: Sequence[SessionOutcome], changed: datetime.date | None
) -> Flag | None:
    limit = session.minutes
    if limit is None:
        return None
    # A workout on the day of the change was the session as it stood before it.
    since = [o for o in trained if changed is None or trained_on(o) > changed]
    recent = [(trained_on(o), logged_minutes(o)) for o in since[-RECENT_OCCURRENCES:]]
    over = [(day, took) for day, took in recent if took is not None and took > limit]
    if len(over) < OVER_OCCURRENCES:
        return None
    times = ", ".join(f"{took} on {day}" for day, took in over)
    return raise_flag(
        "session_runs_over",
        Scope("session", session_id=session.id),
        {
            "minutes": limit,
            "logged": [{"date": day.isoformat(), "minutes": took} for day, took in recent],
        },
        f"{session.id} ran over its {limit} minutes in {len(over)} of its last {len(recent)} "
        f"trained occurrences: {times}",
    )


def _last_changed(session: Session, versions: Sequence[AdoptedForm]) -> datetime.date | None:
    """The day the version that gave the session its present lines and minutes was adopted; None
    when it has had them since it first appeared. A version without the session changes nothing."""
    since: datetime.date | None = None
    for version in versions:
        held = version.form.session(session.id)
        if held is None:
            continue
        if (held.lines, held.minutes) != (session.lines, session.minutes):
            return since
        since = version.adopted
    return None
