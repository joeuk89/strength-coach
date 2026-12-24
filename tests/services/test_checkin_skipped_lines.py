"""A prescribed line with no logged set in a matched session is asked about once
(docs/spec/check-in.md, "Views", the Sessions row)."""

from collections.abc import Mapping, Sequence

from support.check_in_cards import field_of, opened
from support.closed_weeks import SQUAT_WORKING, monday
from support.hevy_payloads import Json
from support.history import a_logged_workout, an_annotation
from support.plans import (
    SQUAT_LINE,
    SQUAT_TEMPLATE,
    a_frozen_prescription,
    a_squat_program,
    an_approved_plan,
)
from support.program_drafts import a_line, a_session
from support.pulled import a_pulled_workout, an_entry, lb_sets, template_of

from coach.core.check_in_card import Ask
from coach.store.connection import Connection

LOWER = f"planned_session:{monday(0)}/lower"
PLANK = a_line(
    "plank", sets=[{"count": 2, "duration_s": 30}], scheme={"name": "hold"}, start_load=None
)
PLANK_WORKING = {"type": "working", "count": 2, "duration_s": 30}
CURL = a_line("bb_curl", sets=[{"count": 2, "reps": 12}], scheme={"name": "hold"}, start_load=50)
CURL_WORKING = {"type": "working", "count": 2, "reps": 12, "load": 50}


def a_planned_week(
    *,
    curl: Sequence[Mapping[str, object]] = (CURL_WORKING,),
    **session: object,
) -> Connection:
    """`lower` on Monday: the squat at 4×6–8 @8, a plank at 2×30 s and a curl at 2×12."""
    conn = a_squat_program(a_session("lower", SQUAT_LINE, PLANK, CURL, **session))
    plan_id = an_approved_plan(conn, monday(0))
    for exercise, groups in (
        ("bb_back_squat", [SQUAT_WORKING]),
        ("plank", [PLANK_WORKING]),
        ("bb_curl", list(curl)),
    ):
        a_frozen_prescription(
            conn, plan_id, "lower", monday(0), exercise, set_groups=groups, change="held"
        )
    return conn


def squat() -> Json:
    return an_entry(SQUAT_TEMPLATE, *lb_sets(4, 120, 8))


def plank(conn: Connection) -> Json:
    held = [s | {"duration_seconds": 30} for s in lb_sets(2, None, 0, None)]
    return an_entry(template_of(conn, "plank"), *held)


def curl(conn: Connection) -> Json:
    return an_entry(template_of(conn, "bb_curl"), *lb_sets(2, 50, 12))


def session_asks(conn: Connection) -> list[Ask]:
    return list(field_of(opened(conn), "sessions").asks)


def skipped(conn: Connection) -> list[str | None]:
    return [a.about for a in session_asks(conn) if a.kind == "skipped_line"]


def test_a_line_with_no_logged_set_is_one_ask_naming_it_its_session_and_its_sets() -> None:
    conn = a_planned_week()
    a_pulled_workout(conn, "h-1", monday(0), squat(), plank(conn))

    assert session_asks(conn) == [
        Ask(
            "skipped_line",
            "exercise:bb_curl",
            params={
                "session": "lower",
                "date": monday(0),
                "prescribed": [{"reps": 12, "reps_top": 12, "rpe": None, "load": 50.0}] * 2,
                "unprescribed": [],
            },
        )
    ]


def test_a_skipped_timed_hold_quotes_its_seconds() -> None:
    conn = a_planned_week()
    a_pulled_workout(conn, "h-1", monday(0), squat(), curl(conn))

    [ask] = session_asks(conn)

    assert ask.about == "exercise:plank"
    assert (
        ask.params["prescribed"]
        == [{"reps": None, "reps_top": None, "rpe": None, "load": None, "seconds": 30}] * 2
    )


def test_the_ask_lists_what_the_session_logged_unprescribed_in_the_library_or_not() -> None:
    conn = a_planned_week()
    a_pulled_workout(
        conn,
        "h-1",
        monday(0),
        squat(),
        plank(conn),
        an_entry(template_of(conn, "db_hammer_curl"), *lb_sets(2, 30, 12)),
        an_entry("NOT-MAPPED", *lb_sets(2, 30, 12), title="Preacher Curl"),
    )

    [ask] = session_asks(conn)

    assert ask.about == "exercise:bb_curl"
    assert ask.params["unprescribed"] == ["db_hammer_curl", "Preacher Curl"]


def test_a_session_with_every_line_logged_asks_nothing() -> None:
    conn = a_planned_week()
    a_pulled_workout(conn, "h-1", monday(0), squat(), plank(conn), curl(conn))

    assert session_asks(conn) == []


def test_a_line_logged_in_the_sessions_second_workout_is_not_asked_about() -> None:
    conn = a_planned_week()
    a_pulled_workout(conn, "h-1", monday(0), squat())
    a_pulled_workout(conn, "h-2", monday(0), plank(conn), curl(conn))

    assert skipped(conn) == []


def test_a_missed_session_asks_only_for_its_miss_tag() -> None:
    conn = a_planned_week()

    assert session_asks(conn) == [Ask("miss_tag", LOWER)]


def test_a_cancelled_or_trained_unlogged_session_asks_about_no_line() -> None:
    for kind in ("cancelled", "trained_unlogged"):
        conn = a_planned_week()
        an_annotation(conn, "a-1", kind, LOWER)

        assert skipped(conn) == []


def test_a_session_the_athlete_said_did_not_count_asks_about_no_line() -> None:
    for kind in ("miss_tag", "cancelled"):
        conn = a_planned_week()
        a_pulled_workout(conn, "h-1", monday(0), squat(), plank(conn))
        an_annotation(conn, "a-1", kind, LOWER)

        assert skipped(conn) == []


def test_a_near_empty_session_asks_about_no_line() -> None:
    conn = a_planned_week()
    a_pulled_workout(conn, "h-1", monday(0), an_entry(SQUAT_TEMPLATE, *lb_sets(1, 120, 8)))

    assert [w.code for w in opened(conn).warnings].count("session_near_empty") == 1
    assert skipped(conn) == []


def test_a_practice_session_asks_about_no_line() -> None:
    conn = a_planned_week(kind="practice", tier="optional")
    a_pulled_workout(conn, "h-1", monday(0), squat(), plank(conn))

    assert skipped(conn) == []


def test_an_optional_session_that_was_trained_is_asked_about_too() -> None:
    conn = a_planned_week(tier="optional")
    a_pulled_workout(conn, "h-1", monday(0), squat(), plank(conn))

    assert skipped(conn) == ["exercise:bb_curl"]


def test_a_workout_with_minutes_and_no_sets_asks_about_no_line() -> None:
    conn = a_planned_week(tier="optional")
    a_logged_workout(conn, "w-1", monday(0), session_id="lower", minutes=40)

    assert skipped(conn) == []


def test_a_line_the_plan_dropped_is_not_asked_about() -> None:
    conn = a_planned_week(curl=())
    a_pulled_workout(conn, "h-1", monday(0), squat(), plank(conn))

    assert skipped(conn) == []
