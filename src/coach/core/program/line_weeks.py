"""What a line's `weeks` mean for its days off (docs/spec/prescription.md, "Days off per lift")."""

import itertools
from collections.abc import Collection

from coach.core.planned_week import DAYS_IN_WEEK
from coach.core.program.form import WEEKDAYS, Line, ProgramForm, Session


def longest_scheduled_gap(
    form: ProgramForm, session_id: str, line: Line, exercises: Collection[str]
) -> int:
    """The most days the schedule leaves between two dates it trains the line or any of
    `exercises`, the rotation wrapping round; 0 for a line that states no `weeks`."""
    if line.weeks is None:
        return 0

    def trains(session: Session, found: Line) -> bool:
        if session.id == session_id and found.exercise == line.exercise:
            return True
        if session.kind == "conditioning":
            return False
        return not {found.exercise, *found.rung_exercises}.isdisjoint(exercises)

    rotation = form.schedule.rotation
    days = sorted(
        {
            rotation.index(week) * DAYS_IN_WEEK + WEEKDAYS.index(weekday)
            for week, weekday, id_ in form.schedule.slots()
            if (session := form.session(id_)) is not None
            for found in session.lines_in(week)
            if trains(session, found)
        }
    )
    if not days:
        return 0
    around = [*days, days[0] + len(rotation) * DAYS_IN_WEEK]
    return max(later - earlier for earlier, later in itertools.pairwise(around))
