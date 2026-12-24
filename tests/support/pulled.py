"""Hevy workouts as a pull stores them: a Hevy payload through the real parser."""

import datetime

from coach.core.units import KG_PER_LB
from coach.core.workout_import import version_of
from coach.hevy.parse import parse_workout
from coach.store import exercises, workouts
from coach.store.connection import Connection
from support.hevy_payloads import Json, a_set, a_workout
from support.ledger import RECORDED_AT


def lb_sets(
    count: int, lb: float | None, reps: int, rpe: float | None = 8, *, set_type: str = "normal"
) -> list[Json]:
    kg = None if lb is None else lb * KG_PER_LB
    return [a_set(set_type, weight_kg=kg, reps=reps) | {"rpe": rpe} for _ in range(count)]


def an_entry(template: str, *sets: Json, note: str = "", title: str = "Exercise") -> Json:
    """One exercise of a Hevy workout with the athlete's note on it."""
    return {
        "index": 0,
        "title": title,
        "notes": note,
        "exercise_template_id": template,
        "superset_id": None,
        "sets": list(sets),
    }


def a_pulled_workout(
    conn: Connection, id_: str, on: str, *entries: Json, description: str = ""
) -> str:
    payload = a_workout(
        id_,
        updated_at=f"{on}T19:05:00Z",
        start=f"{on}T18:00:00+00:00",
        end=f"{on}T19:00:00+00:00",
        exercises=list(entries),
    )
    version = version_of(parse_workout(payload | {"description": description}), datetime.UTC)
    with conn:
        workouts.append_version(conn, version, RECORDED_AT)
    return id_


def template_of(conn: Connection, exercise: str) -> str:
    row = exercises.get(conn, exercise)
    assert row is not None and row["hevy_template_id"]
    return str(row["hevy_template_id"])
