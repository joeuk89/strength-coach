"""The session time estimate `program adopt` reads (docs/spec/program.md, "Adopt")."""

import math
from dataclasses import replace

from coach.core.program.form import ProgramForm, Session

# The time one set takes before its rest, when it states no duration_s; an opinion.
SET_WORK_S = 40


def session_estimate(session: Session) -> int | None:
    """Whole minutes, rounded up; None for a session with no lines or no minutes."""
    if session.minutes is None or not session.lines:
        return None
    seconds = sum(
        group.count * ((group.duration_s or SET_WORK_S) + line.rest_s)
        for line in session.lines
        for group in line.sets
    )
    return math.ceil(seconds / 60)


def longest_estimate(form: ProgramForm, session: Session) -> int | None:
    """The estimate of the session's longest rotation week."""
    weeks = (
        session_estimate(replace(session, lines=lines)) for lines in form.lines_by_week(session)
    )
    return max((estimate for estimate in weeks if estimate is not None), default=None)
