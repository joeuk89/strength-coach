"""A line's `weeks` from adopt to push (docs/spec/program.md, "Line weeks")."""

import datetime

import pytest
from support.clock import FixedClock
from support.closed_weeks import closed_through, monday
from support.fake_hevy import FakeHevy
from support.history import a_logged_workout
from support.kit_fixtures import kit_files
from support.plan_drafts import a_plan_draft
from support.plans import (
    SQUAT_LINE,
    a_frozen_prescription,
    a_squat_program,
    an_approved_plan,
    squat_logged,
)
from support.program_drafts import a_line, a_session
from support.programs import a_config
from support.pushes import push

from coach.core.flag import Flag
from coach.core.prescription import LinePrescription
from coach.core.units import KG_PER_LB
from coach.services.hevy_import import import_hevy
from coach.services.plan_draft import plan_draft
from coach.store import exercises, programs, routine_map
from coach.store.connection import Connection

ROTATION = ["A", "B", "C", "D"]
PULL_UP_TEST = a_line(
    "pull_up",
    sets=[{"count": 1, "reps": 1, "rpe": 10}],
    scheme={"name": "hold"},
    start_load=None,
    weeks=["D"],
)


def a_rotation_program(*lines: dict[str, object], **draft: object) -> Connection:
    """`lower` on the Monday of each of rotation weeks A to D."""
    schedule = {"rotation": ROTATION, **{week: {"mon": "lower"} for week in ROTATION}}
    return a_squat_program(a_session("lower", *lines), schedule=schedule, **draft)


def planned(
    conn: Connection, week: str, position: str
) -> tuple[dict[str, LinePrescription], dict[str, Flag]]:
    on = datetime.date.fromisoformat(week)
    eve = datetime.datetime.combine(on - datetime.timedelta(1), datetime.time(12), datetime.UTC)
    draft = plan_draft(
        conn,
        config=a_config(),
        kits=(kit_files(),),
        clock=FixedClock(eve),
        week=on,
        position=position,
    ).draft
    [session] = draft.sessions
    return {line.exercise_id: line for line in session.lines}, {f.code: f for f in draft.flags}


def load_of(line: LinePrescription) -> float | None:
    load = line.groups[-1].load
    return None if load is None else load.amount


def test_a_version_keeps_each_lines_weeks_in_the_store() -> None:
    conn = a_rotation_program(PULL_UP_TEST, SQUAT_LINE)

    version = programs.latest(conn)

    assert version is not None
    assert [line.weeks for line in version.form.sessions[0].lines] == [("D",), None]
    assert conn.execute(
        "SELECT exercise_id, weeks FROM program_line ORDER BY position"
    ).fetchall() == [("pull_up", '["D"]'), ("bb_back_squat", None)]


@pytest.mark.parametrize(
    ("position", "exercises_planned"),
    [
        ("A", ["bb_back_squat"]),
        ("B", ["bb_back_squat"]),
        ("C", ["bb_back_squat"]),
        ("D", ["pull_up", "bb_back_squat"]),
    ],
)
def test_the_rest_of_the_session_takes_its_loads_from_last_weeks_in_every_week(
    position: str, exercises_planned: list[str]
) -> None:
    conn = a_rotation_program(PULL_UP_TEST, SQUAT_LINE)
    squat_logged(conn, "h-0", "2026-10-19", *[(110, 8, 8)] * 4)
    squat_logged(conn, "h-1", "2026-10-26", *[(120, 7, 8)] * 4)

    lines, _ = planned(conn, "2026-11-02", position)

    squat = lines["bb_back_squat"]
    assert list(lines) == exercises_planned
    assert squat.derived_from == "exposure:h-1/bb_back_squat"
    assert load_of(squat) == 120


ALTERNATING = {"db_bench_press": ("A", "C"), "db_fly": ("B", "D")}


def test_accessories_on_alternate_weeks_progress_from_their_own_last_exposure_unwarned() -> None:
    lines = [
        a_line(
            exercise,
            sets=[{"count": 10, "reps": [8, 10], "rpe": 8}],
            start_load=load,
            weeks=list(weeks),
        )
        for (exercise, weeks), load in zip(ALTERNATING.items(), (30, 15), strict=True)
    ]
    conn = a_rotation_program(SQUAT_LINE, *lines)
    with conn:
        for exercise in ALTERNATING:
            exercises.update(conn, exercise, {"hevy_template_id": f"T-{exercise}"})
    for n, position in enumerate(ROTATION):
        [(accessory, _)] = [(e, w) for e, w in ALTERNATING.items() if position in w]
        total = 60 if accessory == "db_bench_press" else 30
        plan_id = an_approved_plan(conn, monday(n), position)
        a_frozen_prescription(
            conn,
            plan_id,
            "lower",
            monday(n),
            accessory,
            set_groups=[{"type": "working", "count": 10, "range": [8, 10], "rpe": 8}],
            change="held",
        )
        a_logged_workout(
            conn, f"h-{n}", monday(n), (f"T-{accessory}", ((total * KG_PER_LB, 10, 8),) * 10)
        )
    closed_through(conn, 4)

    week_a, flags_a = planned(conn, monday(4), "A")
    squat_logged(conn, "h-4", monday(4), *[(120, 8, 8)] * 4)
    week_b, flags_b = planned(conn, monday(5), "B")

    bench, fly = week_a["db_bench_press"], week_b["db_fly"]
    assert "db_fly" not in week_a and "db_bench_press" not in week_b
    assert bench.derived_from == "exposure:h-2/db_bench_press"
    assert fly.derived_from == "exposure:h-3/db_fly"
    assert (bench.change, fly.change) == ("10×8–10 @8: 30 → 35", "10×8–10 @8: 15 → 20")
    # Chest is judged first, so naming the untrained lats clears it.
    assert under_target(flags_a) == under_target(flags_b) == ("lats", "bb_bench_press")


def under_target(flags: dict[str, Flag]) -> tuple[object, object]:
    muscle, lift = flags.get("dose_under_target"), flags.get("lift_dose_under_target")
    return muscle and muscle.params["muscle"], lift and lift.params["exercise_id"]


@pytest.mark.parametrize(
    ("weeks", "warned"), [(["D"], ("lats", "pull_up")), (None, ("chest", "bb_bench_press"))]
)
def test_weeks_a_chest_line_was_off_raise_no_volume_warning(
    weeks: list[str] | None, warned: tuple[object, object]
) -> None:
    bench = a_line(sets=[{"count": 10, "reps": [6, 8], "rpe": 8}], weeks=weeks)
    conn = a_rotation_program(SQUAT_LINE, bench)
    for n, position in enumerate(ROTATION[:3]):
        plan_id = an_approved_plan(conn, monday(n), position)
        a_frozen_prescription(
            conn,
            plan_id,
            "lower",
            monday(n),
            "bb_back_squat",
            set_groups=[{"type": "working", "count": 4, "range": [6, 8], "rpe": 8}],
            change="held",
        )
        squat_logged(conn, f"h-{n}", monday(n), *[(120, 8, 8)] * 4)
    closed_through(conn, 3)

    _, flags = planned(conn, monday(3), "D")

    assert under_target(flags) == warned


def test_a_line_coming_and_going_by_schedule_keeps_one_routine_and_is_no_drift() -> None:
    conn = a_rotation_program({**PULL_UP_TEST, "weeks": ["B"]}, SQUAT_LINE)
    with conn:
        exercises.update(conn, "pull_up", {"hevy_template_id": "PU-0001"})
    squat_logged(conn, "h-1", "2026-10-26", *[(120, 8, 8)] * 4)
    hevy = FakeHevy(FixedClock())
    pushed: list[list[str]] = []
    routines: list[dict[str, str]] = []
    drift: list[str] = []

    for n in range(3):
        week = datetime.date.fromisoformat(monday(n))
        push(conn, hevy, a_plan_draft(conn, hevy=True, week=week))
        routines.append(dict(routine_map.mapped(conn)))
        routine = hevy.routine(routines[-1]["lower"])
        pushed.append([e.hevy_template_id for e in routine.exercises])
        found = import_hevy(conn, hevy, FixedClock(), full=False, units="lb").warnings
        drift.extend(f.key for f in found if f.code == "routine_drift")

    assert pushed == [["SQ-0001"], ["PU-0001", "SQ-0001"], ["SQ-0001"]]
    assert routines[0] == routines[1] == routines[2]
    assert drift == []
