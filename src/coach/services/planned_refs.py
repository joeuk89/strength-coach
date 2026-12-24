"""Whether a ref names something stored, a session the approved plan plans included
(docs/spec/schema.md, "Refs")."""

import datetime

from coach.core.errors import Invalid
from coach.core.planned_week import week_monday
from coach.core.ref import Ref
from coach.services.closed_weeks import PlannedWeek, planned_week
from coach.store import niggles, refs, week_plans
from coach.store.connection import Connection


def names_stored(conn: Connection, ref: Ref) -> bool:
    return refs.exists(conn, ref) or _planning(conn, ref) is not None


def refuse_dropped(conn: Connection, ref: Ref, where: str) -> None:
    """A session dropped and added back froze its own lines, so it still takes a workout."""
    if refs.exists(conn, ref):
        return
    week = _planning(conn, ref)
    if week is not None and _session_id(ref) in week.dropped:
        raise Invalid(
            "state_conflict",
            f"{where} cites {ref}, which the plan in force dropped; a dropped session takes no "
            "workout",
        )


def _planning(conn: Connection, ref: Ref) -> PlannedWeek | None:
    """The PlannedWeek that plans the ref's session on its date, as the card prints the ref."""
    if ref.kind != "planned_session":
        return None
    try:
        day = datetime.date.fromisoformat(ref.id.partition("/")[0])
    except ValueError:
        return None
    plan = week_plans.in_force(conn, week_monday(day).isoformat())
    if plan is None:
        return None
    week = planned_week(conn, plan, niggles.rehab_histories(conn))
    planned = {f"{date.isoformat()}/{session_id}" for date, session_id in week.refs()}
    return week if ref.id in planned else None


def _session_id(ref: Ref) -> str:
    return ref.id.partition("/")[2]
