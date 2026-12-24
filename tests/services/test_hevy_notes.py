"""The athlete's Hevy notes on the check-in card and in `query exposures`, word for word, and the
notes the plan pushed left out (docs/spec/check-in.md, "Hevy notes")."""

from typing import Any, cast

from support.check_in_cards import (
    a_planned_two_session_week,
    a_two_session_program,
    field_of,
    opened,
)
from support.closed_weeks import a_check_in, a_planned_squat_week, monday
from support.history import an_annotation
from support.pages import the_pages
from support.plan_drafts import a_plan_draft
from support.plans import SQUAT_LINE, SQUAT_TEMPLATE, a_squat_program
from support.program_drafts import a_session
from support.pulled import a_pulled_workout, an_entry, lb_sets, template_of
from support.pushes import a_pushed_week, push

from coach.services.query import exposures
from coach.store.connection import Connection

TOO_LIGHT = "11.25 was far too easy, moved to 15 | next time start there\nreps 12, 12, 10"
SLEPT_BADLY = "Slept 4 hours, cut it short."


def a_squat_week() -> Connection:
    conn = a_squat_program()
    a_planned_squat_week(conn, monday(0))
    return conn


def lift(conn: Connection, exercise: str = "bb_back_squat") -> dict[str, Any]:
    rows = cast(list[dict[str, Any]], field_of(opened(conn), "lifts").facts["rows"])
    return next(r for r in rows if r["exercise"] == exercise)


def sessions(conn: Connection) -> dict[str, Any]:
    return dict(field_of(opened(conn), "sessions").facts)


def exposure(conn: Connection, workout: str, exercise: str = "bb_back_squat") -> dict[str, Any]:
    rows = exposures(conn, exercises=(exercise,), since=None, last=None, units="lb").rows
    return next(r for r in rows if r["exposure"] == f"exposure:{workout}/{exercise}")


def test_a_note_on_an_exercise_that_starts_with_a_warm_up_is_shown_verbatim_in_both_reads() -> None:
    conn = a_squat_week()
    sets = (*lb_sets(1, 45, 5, None, set_type="warmup"), *lb_sets(4, 120, 8))
    a_pulled_workout(conn, "h-1", monday(0), an_entry(SQUAT_TEMPLATE, *sets, note=TOO_LIGHT))

    assert lift(conn)["notes"] == [{"date": monday(0), "session": "lower", "note": TOO_LIGHT}]
    assert exposure(conn, "h-1")["note"] == TOO_LIGHT


def test_a_lift_trained_twice_carries_each_exposures_note_with_its_date() -> None:
    conn = a_squat_week()
    for id_, on, note in (("h-1", monday(0), "Felt fast."), ("h-2", "2026-11-05", "Knee sore.")):
        a_pulled_workout(conn, id_, on, an_entry(SQUAT_TEMPLATE, *lb_sets(4, 120, 8), note=note))

    assert lift(conn)["notes"] == [
        {"date": monday(0), "session": "lower", "note": "Felt fast."},
        {"date": "2026-11-05", "session": None, "note": "Knee sore."},
    ]


def test_an_exercise_entered_twice_in_one_workout_keeps_both_notes() -> None:
    conn = a_squat_week()
    a_pulled_workout(
        conn,
        "h-1",
        monday(0),
        an_entry(SQUAT_TEMPLATE, *lb_sets(2, 120, 8), note="First half."),
        an_entry(SQUAT_TEMPLATE, *lb_sets(2, 120, 8), note="Second half."),
    )

    assert exposure(conn, "h-1")["note"] == "First half.\nSecond half."


def test_with_no_note_no_row_carries_the_field() -> None:
    conn = a_squat_week()
    a_pulled_workout(conn, "h-1", monday(0), an_entry(SQUAT_TEMPLATE, *lb_sets(4, 120, 8)))

    found = sessions(conn)

    assert "notes" not in lift(conn)
    assert "notes" not in found["core"][0]
    assert "other_notes" not in found
    assert "note" not in exposure(conn, "h-1")


def test_a_workout_note_sits_on_its_session() -> None:
    conn = a_squat_week()
    a_pulled_workout(
        conn,
        "h-1",
        monday(0),
        an_entry(SQUAT_TEMPLATE, *lb_sets(4, 120, 8)),
        description=SLEPT_BADLY,
    )

    [lower] = sessions(conn)["core"]

    assert lower["notes"] == [SLEPT_BADLY]


def test_a_note_with_no_row_to_sit_beside_is_listed_on_the_sessions_field() -> None:
    """A workout no session took, an exercise with only warm-ups and one not in the library."""
    conn = a_squat_week()
    a_pulled_workout(
        conn,
        "h-1",
        monday(0),
        an_entry(SQUAT_TEMPLATE, *lb_sets(4, 120, 8)),
        an_entry(
            template_of(conn, "bb_curl"), *lb_sets(1, 45, 5, set_type="warmup"), note="Elbow hurt."
        ),
        an_entry("NOT-MAPPED", *lb_sets(1, 45, 5), title="Preacher Curl", note="Instead of curls."),
    )
    a_pulled_workout(
        conn,
        "h-2",
        "2026-11-05",
        an_entry(SQUAT_TEMPLATE, *lb_sets(4, 120, 8)),
        description="Hotel gym.",
    )

    assert sessions(conn)["other_notes"] == [
        {"date": monday(0), "session": "lower", "exercise": "bb_curl", "note": "Elbow hurt."},
        {
            "date": monday(0),
            "session": "lower",
            "exercise": "Preacher Curl",
            "note": "Instead of curls.",
        },
        {"date": "2026-11-05", "session": None, "exercise": None, "note": "Hotel gym."},
    ]


def test_an_optional_sessions_workout_note_is_on_the_card() -> None:
    conn = a_squat_program(a_session("lower", SQUAT_LINE, tier="optional"))
    a_planned_squat_week(conn, monday(0))
    a_pulled_workout(
        conn,
        "h-1",
        monday(0),
        an_entry(SQUAT_TEMPLATE, *lb_sets(4, 120, 8)),
        description=SLEPT_BADLY,
    )

    assert sessions(conn)["other_notes"] == [
        {"date": monday(0), "session": "lower", "exercise": None, "note": SLEPT_BADLY}
    ]


def test_a_note_outside_the_window_stays_off_the_card_and_in_the_exposures() -> None:
    conn = a_squat_week()
    squat = an_entry(SQUAT_TEMPLATE, *lb_sets(4, 120, 8), note="Last month.")
    a_pulled_workout(conn, "h-0", "2026-10-05", squat, description="Old.")
    a_pulled_workout(conn, "h-1", monday(0), an_entry(SQUAT_TEMPLATE, *lb_sets(4, 120, 8)))

    assert "notes" not in lift(conn)
    assert "other_notes" not in sessions(conn)
    assert exposure(conn, "h-0")["note"] == "Last month."


def test_a_discounted_first_set_keeps_the_exercises_note() -> None:
    conn = a_squat_week()
    a_pulled_workout(
        conn, "h-1", monday(0), an_entry(SQUAT_TEMPLATE, *lb_sets(4, 120, 8), note="Felt fast.")
    )
    an_annotation(conn, "a-1", "discount", "workout:h-1/bb_back_squat", position=0)

    assert exposure(conn, "h-1")["note"] == "Felt fast."


def the_pushed_note() -> tuple[Connection, str]:
    """A week pushed through `plan apply`, and the note Hevy holds on its squat."""
    conn, hevy, routine = a_pushed_week()
    note = hevy.routine(routine).exercises[0].notes
    assert note is not None and note.startswith("Week of 2026-11-02")
    return conn, note


def test_a_pushed_note_left_as_it_was_is_not_shown() -> None:
    conn, note = the_pushed_note()
    a_pulled_workout(
        conn, "h-2", monday(0), an_entry(SQUAT_TEMPLATE, *lb_sets(4, 120, 8), note=note)
    )

    assert "notes" not in lift(conn)
    assert "other_notes" not in sessions(conn)
    assert "note" not in exposure(conn, "h-2")


def test_a_pushed_note_the_athlete_added_to_is_shown_whole() -> None:
    conn, note = the_pushed_note()
    added = f"{note}, moved to 135"
    a_pulled_workout(
        conn, "h-2", monday(0), an_entry(SQUAT_TEMPLATE, *lb_sets(4, 120, 8), note=added)
    )

    assert [n["note"] for n in lift(conn)["notes"]] == [added]
    assert exposure(conn, "h-2")["note"] == added


def test_a_note_pushed_by_a_plan_since_superseded_is_not_shown() -> None:
    conn, hevy, routine = a_pushed_week()
    first = hevy.routine(routine).exercises[0].notes or ""
    pin = """
[[override]]
kind = "pin_load"
session = "lower"
exercise = "bb_back_squat"
load = 115
because = "coach_judgement"
text = "Hold the squat under the last top set."
"""
    push(conn, hevy, a_plan_draft(conn, hevy=True, overrides=pin))
    assert hevy.routine(routine).exercises[0].notes != first

    a_pulled_workout(
        conn, "h-2", monday(0), an_entry(SQUAT_TEMPLATE, *lb_sets(4, 120, 8), note=first)
    )

    assert "note" not in exposure(conn, "h-2")


def test_the_rendered_record_prints_the_notes_under_the_sessions_name() -> None:
    conn = a_two_session_program()
    a_planned_two_session_week(conn, monday(0))
    a_pulled_workout(
        conn,
        "h-1",
        monday(0),
        an_entry(SQUAT_TEMPLATE, *lb_sets(4, 120, 8), note="Felt fast."),
        an_entry("NOT-MAPPED", *lb_sets(1, 45, 5), title="Preacher Curl", note="Instead of curls."),
        description=SLEPT_BADLY,
    )
    a_check_in(conn, monday(0), "2026-11-08")

    page = the_pages(conn)["pages/check-ins/2026-11-08.md"]

    assert SLEPT_BADLY in page
    assert f"date {monday(0)}, session Lower, note Felt fast." in page
    assert f"| {monday(0)} | Lower | Preacher Curl | Instead of curls. |" in page
