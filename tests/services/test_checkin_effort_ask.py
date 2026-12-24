from collections.abc import Mapping, Sequence
from typing import cast

from support.check_in_cards import field_of, opened
from support.closed_weeks import a_planned_squat_week, monday
from support.history import an_annotation
from support.ledger import RECORDED_AT
from support.plans import (
    SQUAT_LINE,
    SQUAT_TEMPLATE,
    a_frozen_prescription,
    a_squat_program,
    an_approved_plan,
)
from support.program_drafts import a_ladder_line, a_line, a_rung, a_session

from coach.core.check_in_card import Ask
from coach.core.units import KG_PER_LB
from coach.store import annotations, exercises, workouts
from coach.store.connection import Connection

HANG_TEMPLATE = "B9380898"
TUESDAY, SATURDAY = "2026-11-03", "2026-11-07"
CARRY_TEMPLATE = "F00DCA22"
CARRY = {
    "name": "Farmer's carry",
    "load_mode": "per_hand_x2",
    "equipment_kind": "dumbbell",
    "pattern": "carry",
    "muscles": {"primary": ["forearms"], "secondary": []},
    "hevy_title": "Farmer's Carry (Timed)",
    "hevy_exercise_type": "weight_duration",
    "hevy_equipment": "dumbbell",
    "hevy_muscle_group": "forearms",
}


def a_planned_carry_week() -> Connection:
    """`lower` on Monday: the squat at 4×6–8 @8, then a timed-load carry at 3×30 s @8, 40 lb."""
    carry = a_line(
        "farmers_carry",
        sets=[{"count": 3, "duration_s": 30, "rpe": 8}],
        scheme={"name": "timed_load"},
        start_load=40,
    )
    conn = a_squat_program(a_session("lower", SQUAT_LINE, carry), exercise={"farmers_carry": CARRY})
    with conn:
        exercises.update(conn, "farmers_carry", {"hevy_template_id": CARRY_TEMPLATE})
    plan_id = a_planned_squat_week(conn, monday(0))
    a_frozen_prescription(
        conn,
        plan_id,
        "lower",
        monday(0),
        "farmers_carry",
        set_groups=[{"type": "working", "count": 3, "duration_s": 30, "rpe": 8, "load": 40}],
        change="first prescription",
    )
    return conn


type LoggedSet = tuple[str, float | None, int | None, int | None, float | None]


def carry_logged(conn: Connection, *carry: tuple[int, float | None]) -> None:
    """Four squat sets of 120 lb × 8 @8, then carry sets of (seconds, rpe) at 40 lb a hand."""
    squats: list[LoggedSet] = [(SQUAT_TEMPLATE, 120 * KG_PER_LB, 8, None, 8.0)] * 4
    carries: list[LoggedSet] = [(CARRY_TEMPLATE, 80 * KG_PER_LB, None, s, rpe) for s, rpe in carry]
    logged(conn, "h-1", monday(0), *squats, *carries)


def logged(conn: Connection, id_: str, on: str, *logged_sets: LoggedSet) -> None:
    """Hevy sets of (template, kg, reps, seconds, rpe)."""
    sets = [
        workouts.SetRow(
            position=position,
            hevy_template_id=template,
            hevy_title=None,
            set_type="working",
            weight_kg=kg,
            reps=reps,
            duration_s=seconds,
            rpe=rpe,
        )
        for position, (template, kg, reps, seconds, rpe) in enumerate(logged_sets)
    ]
    with conn:
        workouts.insert(
            conn,
            workouts.WorkoutRow(
                id=id_,
                updated_at=f"{on}T18:00:00+00:00",
                source="hevy",
                date=on,
                title=None,
                routine_id=None,
                session_id=None,
                minutes=None,
                session_rpe=None,
                notes=None,
                raw="{}",
                check_in=None,
                draft_hash=None,
                recorded_at=RECORDED_AT,
            ),
            sets,
        )


def lift_asks(conn: Connection) -> Sequence[Ask]:
    return [a for a in field_of(opened(conn), "lifts").asks if a.kind != "soreness_and_niggles"]


def test_a_timed_load_line_logged_with_no_effort_asks_it_once_quoting_load_sets_and_seconds() -> (
    None
):
    conn = a_planned_carry_week()
    carry_logged(conn, (30, None), (31, None), (30, None))

    assert lift_asks(conn) == [
        Ask(
            "lift_doubt",
            "exercise:farmers_carry",
            reason="effort_missing",
            params={
                "exposures": [
                    {
                        "session": "lower",
                        "date": monday(0),
                        "repair": "workout:h-1/farmers_carry",
                        "logged": [
                            {"position": p, "load": 40.0, "reps": None, "rpe": None, "seconds": s}
                            for p, s in ((4, 30), (5, 31), (6, 30))
                        ],
                        "prescribed": [
                            {"reps": None, "reps_top": None, "rpe": 8, "load": 40, "seconds": 30}
                        ]
                        * 3,
                    }
                ]
            },
        )
    ]


def test_a_timed_load_line_whose_effort_is_stored_by_repair_asks_nothing() -> None:
    conn = a_planned_carry_week()
    carry_logged(conn, (30, None), (31, None), (30, None))
    for n, position in enumerate((4, 5, 6), start=1):
        an_annotation(
            conn,
            f"a-{n}",
            "repair",
            "workout:h-1/farmers_carry",
            position=position,
            field="rpe",
            value=8,
        )

    assert lift_asks(conn) == []


def test_a_lift_whose_sets_carry_an_rpe_gets_no_effort_ask() -> None:
    conn = a_planned_carry_week()
    carry_logged(conn, (30, 8), (30, 8), (30, 9))

    assert lift_asks(conn) == []


HANG_LADDER = a_ladder_line(
    "dead_hang",
    a_rung(sets=[{"count": 2, "duration_s": 30, "rpe": 7}]),
    a_rung("dead_hang", sets=[{"count": 2, "duration_s": 40, "rpe": 7}]),
)
HANG_HOLD = a_line(
    "dead_hang",
    scheme={"name": "hold"},
    start_load=None,
    sets=[{"count": 2, "duration_s": 30, "rpe": 7}],
)


def a_daily_hang_week(line: dict[str, object] = HANG_LADDER) -> Connection:
    """`daily-hang`, a practice of 2×30 s @7, planned every day."""
    drill = a_session("daily-hang", line, kind="practice", tier="optional", cadence="daily")
    conn = a_squat_program(a_session("lower", SQUAT_LINE), drill)
    plan_id = an_approved_plan(conn, monday(0))
    for on in (TUESDAY, SATURDAY):
        a_frozen_prescription(
            conn,
            plan_id,
            "daily-hang",
            on,
            "dead_hang",
            set_groups=[{"type": "working", "count": 2, "duration_s": 30, "rpe": 7}],
            change="held",
        )
    return conn


def hung(conn: Connection, on: str, *sets: tuple[int, float | None]) -> None:
    logged(conn, f"h-{on}", on, *[(HANG_TEMPLATE, None, None, s, rpe) for s, rpe in sets])


def effort_repaired(conn: Connection, target: str, positions: Sequence[int], rpe: float) -> None:
    for position in positions:
        an_annotation(
            conn,
            f"a-{len(annotations.every(conn)) + 1}",
            "repair",
            target,
            position=position,
            field="rpe",
            value=rpe,
        )


def hang_row(conn: Connection) -> Mapping[str, object]:
    [row] = cast(list[Mapping[str, object]], field_of(opened(conn), "ladders").facts["rows"])
    return row


def test_a_duration_rung_held_on_two_days_asks_its_effort_once_with_a_target_per_day() -> None:
    conn = a_daily_hang_week()
    hung(conn, TUESDAY, (30, None), (31, None))
    hung(conn, SATURDAY, (30, None), (30, None))

    prescribed = [{"reps": None, "reps_top": None, "rpe": 7, "load": None, "seconds": 30}] * 2
    assert lift_asks(conn) == [
        Ask(
            "lift_doubt",
            "exercise:dead_hang",
            reason="effort_missing",
            params={
                "exposures": [
                    {
                        "session": "daily-hang",
                        "date": on,
                        "repair": f"workout:h-{on}/dead_hang",
                        "logged": [
                            {"position": p, "load": None, "reps": None, "rpe": None, "seconds": s}
                            for p, s in enumerate(seconds)
                        ],
                        "prescribed": prescribed,
                    }
                    for on, seconds in ((TUESDAY, (30, 31)), (SATURDAY, (30, 30)))
                ]
            },
        )
    ]


def test_the_climb_waits_for_each_days_hold_to_be_given_its_effort() -> None:
    conn = a_daily_hang_week()
    hung(conn, TUESDAY, (30, None), (30, None))
    hung(conn, SATURDAY, (30, None), (30, None))
    assert (hang_row(conn)["exposures"], hang_row(conn)["met"]) == (0, False)

    effort_repaired(conn, f"workout:h-{SATURDAY}/dead_hang", (0, 1), 7)

    [ask] = lift_asks(conn)
    [left] = cast(list[Mapping[str, object]], ask.params["exposures"])
    assert (ask.reason, left["date"]) == ("effort_missing", TUESDAY)
    assert (hang_row(conn)["exposures"], hang_row(conn)["met"]) == (1, False)

    effort_repaired(conn, f"workout:h-{TUESDAY}/dead_hang", (0, 1), 6)

    assert lift_asks(conn) == []
    assert (hang_row(conn)["exposures"], hang_row(conn)["met"]) == (2, True)


def test_a_timed_hold_on_the_hold_scheme_is_never_asked_its_effort() -> None:
    conn = a_daily_hang_week(HANG_HOLD)
    hung(conn, TUESDAY, (30, None), (30, None))

    assert lift_asks(conn) == []


def test_a_carry_split_over_two_workouts_is_quoted_with_each_workouts_own_target() -> None:
    conn = a_planned_carry_week()
    carry_logged(conn, (30, None))
    logged(conn, "h-2", monday(0), *[(CARRY_TEMPLATE, 80 * KG_PER_LB, None, 30, None)] * 2)

    [ask] = lift_asks(conn)
    quoted = cast(list[dict[str, list[dict[str, object]]]], ask.params["exposures"])

    assert [
        (q["repair"], [s["position"] for s in q["logged"]], len(q["prescribed"])) for q in quoted
    ] == [("workout:h-1/farmers_carry", [4], 1), ("workout:h-2/farmers_carry", [0, 1], 2)]
