import datetime
from collections.abc import Mapping, Sequence
from typing import Any, cast

import pytest
from support.check_in_cards import FIRST_SUNDAY, field_of, opened
from support.closed_weeks import a_planned_squat_week, monday
from support.history import a_logged_workout, an_annotation
from support.plans import (
    a_frozen_prescription,
    a_plan_override,
    a_squat_program,
    an_approved_plan,
    squat_logged,
)
from support.program_drafts import a_line, a_session

from coach.core.check_in_card import Ask
from coach.core.units import KG_PER_LB
from coach.store.connection import Connection

CALF_RAISE_TEMPLATE = "5DA40761"
THURSDAY = (datetime.date.fromisoformat(monday(0)) + datetime.timedelta(days=3)).isoformat()

TOP_BACKOFF = a_line(
    "bb_back_squat",
    sets=[{"count": 1, "reps": 5, "rpe": 8}, {"count": 3, "reps": 5, "rpe": 7}],
    scheme={"name": "top_backoff", "pct_of_top": 85},
    start_load=100,
)
TOP_BACKOFF_FROZEN = [
    {"type": "working", "count": 1, "reps": 5, "rpe": 8, "load": 225},
    {"type": "working", "count": 3, "reps": 5, "rpe": 7, "load": 190},
]


def a_top_backoff_plan(
    conn: Connection, week: str, *, steps: Sequence[Mapping[str, object]] = ()
) -> str:
    plan_id = an_approved_plan(conn, week)
    a_frozen_prescription(
        conn,
        plan_id,
        "lower",
        week,
        "bb_back_squat",
        set_groups=TOP_BACKOFF_FROZEN,
        change="derived",
        steps=steps,
    )
    return plan_id


def a_top_backoff_week(*, steps: Sequence[Mapping[str, object]] = ()) -> Connection:
    """`lower` on Monday: the squat's top set of 5 at RPE 8 and 225 lb, three back-offs of 5 at
    RPE 7 and 190 lb."""
    conn = a_squat_program(a_session("lower", TOP_BACKOFF))
    a_top_backoff_plan(conn, monday(0), steps=steps)
    return conn


def sets(*logged: tuple[float, int, float | None]) -> list[dict[str, object]]:
    return [{"load": load, "reps": reps, "rpe": rpe} for load, reps, rpe in logged]


def prescribed(*groups: tuple[int, int, float, float | None]) -> list[dict[str, object]]:
    return [
        {"reps": reps, "reps_top": top, "rpe": rpe, "load": load} for reps, top, rpe, load in groups
    ]


def lift_asks(conn: Connection, on: datetime.date = FIRST_SUNDAY) -> Sequence[Ask]:
    return [a for a in field_of(opened(conn, on), "lifts").asks if a.kind != "soreness_and_niggles"]


def test_a_week_logged_with_an_rpe_on_every_set_asks_only_soreness_and_niggles() -> None:
    conn = a_squat_program()
    a_planned_squat_week(conn, monday(0))
    squat_logged(conn, "h-1", monday(0), *[(120, 8, 8)] * 4)

    lifts = field_of(opened(conn), "lifts")

    assert lifts.asks == (Ask("soreness_and_niggles"),)


def test_a_top_set_logged_with_no_rpe_asks_once_quoting_the_sets_and_the_prescription() -> None:
    conn = a_top_backoff_week()
    squat_logged(conn, "h-1", monday(0), (225, 5, None), *[(190, 5, 7)] * 3)

    assert lift_asks(conn) == [
        Ask(
            "lift_doubt",
            "exercise:bb_back_squat",
            reason="rpe_missing",
            params={
                "exposures": [
                    {
                        "session": "lower",
                        "date": monday(0),
                        "repair": "workout:h-1/bb_back_squat",
                        "logged": [
                            {"position": position, **row, "seconds": None}
                            for position, row in enumerate(sets((225, 5, None), *[(190, 5, 7)] * 3))
                        ],
                        "prescribed": [
                            {**row, "seconds": None}
                            for row in prescribed((5, 5, 8, 225), *[(5, 5, 7, 190)] * 3)
                        ],
                    }
                ]
            },
        )
    ]


def test_a_forgotten_rpe_is_cleared_by_a_repair_at_the_position_and_target_the_ask_gives() -> None:
    calf_raise = a_line(
        "db_single_leg_calf_raise", sets=[{"count": 3, "reps": [10, 15], "rpe": 8}], start_load=15
    )
    conn = a_squat_program(a_session("lower", calf_raise))
    a_frozen_prescription(
        conn,
        an_approved_plan(conn, monday(0)),
        "lower",
        monday(0),
        "db_single_leg_calf_raise",
        set_groups=[{"type": "working", "count": 3, "range": [10, 15], "rpe": 8, "load": 16.25}],
        change="held",
    )
    kg = 16.25 * KG_PER_LB
    a_logged_workout(
        conn, "h-1", monday(0), (CALF_RAISE_TEMPLATE, ((kg, 15, 8), (kg, 15, 8), (kg, 10, None)))
    )

    [ask] = lift_asks(conn)
    [exposure] = cast(list[dict[str, Any]], ask.params["exposures"])
    [missing] = [s for s in exposure["logged"] if s["rpe"] is None]
    assert ask.reason == "rpe_missing"
    assert (exposure["repair"], missing["position"], missing["load"], missing["reps"]) == (
        "workout:h-1/db_single_leg_calf_raise",
        2,
        16.25,
        10,
    )

    an_annotation(
        conn,
        "a-1",
        "repair",
        exposure["repair"],
        position=missing["position"],
        field="rpe",
        value=8,
    )

    assert lift_asks(conn) == []


def test_a_back_off_logged_with_no_rpe_asks_nothing_as_the_scheme_reads_only_the_top_set() -> None:
    conn = a_top_backoff_week()
    squat_logged(conn, "h-1", monday(0), (225, 5, 8), (190, 5, None), *[(190, 5, 7)] * 2)

    assert lift_asks(conn) == []


def test_two_exposures_far_apart_at_similar_effort_ask_once_quoting_both() -> None:
    conn = a_squat_program()
    a_planned_squat_week(conn, monday(0))
    squat_logged(conn, "h-1", monday(0), *[(176, 5, 8)] * 4)
    squat_logged(conn, "h-2", THURSDAY, *[(110, 5, 6)] * 4)

    assert lift_asks(conn) == [
        Ask(
            "lift_doubt",
            "exercise:bb_back_squat",
            reason="exposures_disagree",
            params={
                "exposures": [
                    {
                        "session": "lower",
                        "date": monday(0),
                        "logged": sets(*[(176, 5, 8)] * 4),
                        "prescribed": prescribed(*[(6, 8, 8, None)] * 4),
                        "e1rm": 217.07,
                    },
                    {
                        "session": None,
                        "date": THURSDAY,
                        "logged": sets(*[(110, 5, 6)] * 4),
                        "prescribed": [],
                        "e1rm": 143.0,
                    },
                ]
            },
        )
    ]


def test_a_light_day_at_a_matching_lower_effort_raises_no_doubt() -> None:
    conn = a_squat_program()
    a_planned_squat_week(conn, monday(0))
    squat_logged(conn, "h-1", monday(0), *[(176, 6, 8)] * 4)
    squat_logged(conn, "h-2", THURSDAY, *[(150, 6, 6)] * 4)

    assert lift_asks(conn) == []


def test_reps_short_of_the_range_at_a_low_rpe_ask_once_for_that_lift() -> None:
    conn = a_squat_program()
    a_planned_squat_week(conn, monday(0))
    squat_logged(conn, "h-1", monday(0), *[(120, 4, 6)] * 4)

    assert [(a.kind, a.reason) for a in lift_asks(conn)] == [
        ("lift_doubt", "reps_short_at_low_rpe")
    ]


def test_reps_short_of_the_range_at_the_authored_rpe_raise_no_doubt() -> None:
    conn = a_squat_program()
    a_planned_squat_week(conn, monday(0))
    squat_logged(conn, "h-1", monday(0), *[(120, 5, 8)] * 4)

    assert lift_asks(conn) == []


def squat_row(conn: Connection) -> dict[str, object]:
    rows = cast(list[dict[str, object]], field_of(opened(conn), "lifts").facts["rows"])
    return next(r for r in rows if r["exercise"] == "bb_back_squat")


def test_a_lift_logged_one_and_a_half_under_its_authored_rpe_is_stated_and_not_asked() -> None:
    conn = a_squat_program()
    a_planned_squat_week(conn, monday(0))
    squat_logged(conn, "h-1", monday(0), *[(120, 8, 6.5)] * 4)

    assert lift_asks(conn) == []
    assert squat_row(conn)["under_authored_rpe"] == [
        {"session": "lower", "date": monday(0), "rpe_gap": -1.5}
    ]


def test_a_lift_logged_just_inside_its_authored_rpe_states_nothing() -> None:
    conn = a_squat_program()
    a_planned_squat_week(conn, monday(0))
    squat_logged(conn, "h-1", monday(0), *[(120, 8, 7)] * 4)

    assert "under_authored_rpe" not in squat_row(conn)


def test_a_line_a_return_band_capped_reads_no_rpe_gap() -> None:
    conn = a_squat_program()
    plan_id = an_approved_plan(conn, monday(0))
    a_frozen_prescription(
        conn,
        plan_id,
        "lower",
        monday(0),
        "bb_back_squat",
        set_groups=[{"type": "working", "count": 4, "range": [6, 8], "rpe": 8, "rpe_cap": 6}],
        change="derived",
        steps=[{"cause": "return_band", "value": 0.8}],
    )
    squat_logged(conn, "h-1", monday(0), *[(100, 5, 6)] * 4)

    assert lift_asks(conn) == []
    assert "under_authored_rpe" not in squat_row(conn)


def too_heavy_ask(on: str, logged: tuple[float, int, float]) -> Ask:
    return Ask(
        "lift_doubt",
        "exercise:bb_back_squat",
        reason="load_too_heavy",
        params={
            "exposures": [
                {
                    "session": "lower",
                    "date": on,
                    "logged": sets(logged),
                    "prescribed": prescribed((5, 5, 8, 225)),
                }
            ]
        },
    )


@pytest.mark.parametrize("top", [(225, 5, 9.5), (225, 3, 8)])
def test_a_top_set_too_heavy_asks_quoting_it_and_what_was_prescribed(
    top: tuple[float, int, float],
) -> None:
    conn = a_top_backoff_week()
    squat_logged(conn, "h-1", monday(0), top, *[(190, 5, 7)] * 3)

    assert lift_asks(conn) == [too_heavy_ask(monday(0), top)]


def test_a_top_set_one_rpe_over_asks_nothing() -> None:
    conn = a_top_backoff_week()
    squat_logged(conn, "h-1", monday(0), (225, 5, 9), *[(190, 5, 7)] * 3)

    assert lift_asks(conn) == []


def test_a_top_set_too_heavy_in_a_light_week_asks_nothing() -> None:
    conn = a_top_backoff_week()
    a_plan_override(conn, f"wp-{monday(0)}", "light_week", None, None)
    squat_logged(conn, "h-1", monday(0), (225, 5, 10), *[(190, 5, 7)] * 3)

    assert lift_asks(conn) == []


def test_a_top_set_too_heavy_on_a_line_that_took_a_return_band_asks_nothing() -> None:
    conn = a_top_backoff_week(steps=[{"cause": "return_band", "value": 0.95}])
    squat_logged(conn, "h-1", monday(0), (225, 5, 10), *[(190, 5, 7)] * 3)

    assert lift_asks(conn) == []


def test_a_window_of_two_weeks_asks_only_about_the_sessions_newest_top_set() -> None:
    conn = a_top_backoff_week()
    a_top_backoff_plan(conn, monday(1))
    squat_logged(conn, "h-1", monday(0), (225, 5, 10), *[(190, 5, 7)] * 3)
    squat_logged(conn, "h-2", monday(1), (225, 5, 8), *[(190, 5, 7)] * 3)

    assert [a.reason for a in lift_asks(conn)] == ["load_too_heavy"]
    assert lift_asks(conn, FIRST_SUNDAY + datetime.timedelta(weeks=1)) == []
