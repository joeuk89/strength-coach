"""What a `planned_session` ref resolves to: a session with no prescription lines and a dropped one
included (docs/spec/schema.md, "Refs")."""

from typing import Any, cast

import pytest
from support.blocks import BENCH_TEMPLATE
from support.check_in_cards import BENCH_WORKING, field_of, opened
from support.clock import FixedClock
from support.closed_weeks import a_planned_squat_week, closed_through, monday
from support.history import a_logged_workout
from support.plans import (
    SQUAT_LINE,
    SQUAT_TEMPLATE,
    a_frozen_prescription,
    a_plan_override,
    a_squat_program,
    an_added_session,
)
from support.program_drafts import a_line, a_session

from coach.core.check_in_card import Ask
from coach.core.errors import Invalid
from coach.services.closed_weeks import closed_weeks
from coach.services.record import RecordResult, record
from coach.store.connection import Connection

PT = "planned_session:2026-11-03/pt"
PUSH = "planned_session:2026-11-04/push"
PUSH_ON_FRIDAY = "planned_session:2026-11-06/push"
THURSDAY = "2026-11-05"


def a_week_with_a_coach_led_tuesday(*, push_frozen: bool = True) -> tuple[Connection, str]:
    """`lower` on Monday 2 Nov, the coach-led `pt` on the Tuesday with no lines, `push` on the
    Wednesday, and a workout logged on the Thursday."""
    conn = a_squat_program(
        a_session("lower", SQUAT_LINE),
        a_session("pt", kind="coach_led", line=None, estimated_sets={"chest": 4}),
        a_session("push", a_line("bb_bench_press")),
        schedule={"rotation": ["A"], "A": {"mon": "lower", "tue": "pt", "wed": "push"}},
    )
    plan_id = a_planned_squat_week(conn, monday(0))
    if push_frozen:
        push_frozen_on(conn, plan_id, "2026-11-04")
    a_logged_workout(conn, "h-1", THURSDAY, (SQUAT_TEMPLATE, ((60.0, 8, 7.0),)), minutes=55)
    return conn, plan_id


def a_week_with_push_dropped() -> Connection:
    conn, plan_id = a_week_with_a_coach_led_tuesday(push_frozen=False)
    a_plan_override(conn, plan_id, "drop_session", "push", None)
    return conn


def replaced_on_friday(conn: Connection, plan_id: str, session: str) -> None:
    a_plan_override(conn, plan_id, "drop_session", session, None)
    an_added_session(conn, plan_id, session, "2026-11-06")


def push_frozen_on(conn: Connection, plan_id: str, on: str) -> None:
    a_frozen_prescription(
        conn, plan_id, "push", on, "bb_bench_press", set_groups=[BENCH_WORKING], change="held"
    )


def a_week_with_push_replaced_on_friday() -> Connection:
    conn, plan_id = a_week_with_a_coach_led_tuesday(push_frozen=False)
    replaced_on_friday(conn, plan_id, "push")
    push_frozen_on(conn, plan_id, "2026-11-06")
    return conn


def run(conn: Connection, text: str) -> RecordResult:
    return record(conn, text.encode("utf-8"), file="d.toml", clock=FixedClock())


def annotation(kind: str, target: str, because: str = "schedule") -> str:
    return f'[[annotation]]\nkind = "{kind}"\ntarget = "{target}"\nbecause = "{because}"\n'


def a_match(planned: str) -> str:
    params = f'params = {{ planned_session = "{planned}" }}\n'
    return annotation("match", "workout:h-1") + params


def a_note_about(planned: str) -> str:
    return f'[[note]]\ndate = 2026-11-05\ntext = "Trainer was away."\nabout = "{planned}"\n'


def row_of(conn: Connection, planned: str) -> dict[str, Any]:
    core = cast(list[dict[str, Any]], field_of(opened(conn), "sessions").facts["core"])
    return next(row for row in core if row["session"] == planned)


def asks_for_a_miss_tag(conn: Connection, planned: str) -> bool:
    return Ask("miss_tag", planned) in field_of(opened(conn), "sessions").asks


def test_a_coach_led_session_trained_two_days_later_is_matched_on_the_next_card() -> None:
    conn, _ = a_week_with_a_coach_led_tuesday()
    assert asks_for_a_miss_tag(conn, PT)

    run(conn, a_match(PT))

    row = row_of(conn, PT)
    assert (row["state"], row["workouts"], row["minutes"]) == ("matched", ["h-1"], 55)
    assert not asks_for_a_miss_tag(conn, PT)


def test_a_coach_led_session_matched_on_another_day_counts_in_the_gate_and_adherence() -> None:
    conn, _ = a_week_with_a_coach_led_tuesday()
    closed_through(conn, 1)
    [before] = closed_weeks(conn).weeks

    run(conn, a_match(PT))

    [week] = closed_weeks(conn).weeks
    [pt] = [s for s in week.sessions if s.session.session_id == "pt"]
    assert (pt.trained, pt.in_gate, pt.passed) == (True, True, True)
    assert (before.adherence_trained, before.adherence_planned) == (0, 3)
    assert (week.adherence_trained, week.adherence_planned) == (1, 3)


@pytest.mark.parametrize(
    ("kind", "state"),
    [
        ("miss_tag", "missed"),
        ("cancelled", "cancelled"),
        ("trained_unlogged", "trained_unlogged"),
    ],
)
def test_a_coach_led_session_takes_every_planned_session_annotation(kind: str, state: str) -> None:
    conn, _ = a_week_with_a_coach_led_tuesday()

    run(conn, annotation(kind, PT))

    assert row_of(conn, PT)["state"] == state
    assert not asks_for_a_miss_tag(conn, PT)


def test_a_note_may_be_about_a_coach_led_session() -> None:
    conn, _ = a_week_with_a_coach_led_tuesday()

    assert run(conn, a_note_about(PT)).ids == {"note": ["an-0001"]}


def test_a_miss_tag_on_a_dropped_core_session_stops_the_card_asking_for_it() -> None:
    conn = a_week_with_push_dropped()
    assert asks_for_a_miss_tag(conn, PUSH)

    run(conn, annotation("miss_tag", PUSH))

    assert row_of(conn, PUSH)["state"] == "missed"
    assert not asks_for_a_miss_tag(conn, PUSH)


def test_a_dropped_session_may_be_cancelled_or_noted() -> None:
    conn = a_week_with_push_dropped()

    run(conn, annotation("cancelled", PUSH) + a_note_about(PUSH))

    assert row_of(conn, PUSH)["state"] == "cancelled"


@pytest.mark.parametrize("draft", [a_match(PUSH), annotation("trained_unlogged", PUSH)])
def test_a_dropped_session_takes_no_workout(draft: str) -> None:
    with pytest.raises(Invalid) as raised:
        run(a_week_with_push_dropped(), draft)

    assert raised.value.code == "state_conflict"
    assert PUSH in raised.value.message
    assert "dropped" in raised.value.message


def test_a_session_dropped_and_added_back_on_another_day_may_be_trained_unlogged() -> None:
    conn = a_week_with_push_replaced_on_friday()

    run(conn, annotation("trained_unlogged", PUSH_ON_FRIDAY))

    assert row_of(conn, PUSH_ON_FRIDAY)["state"] == "trained_unlogged"


def test_a_match_to_the_date_a_dropped_session_was_added_on_leaves_only_the_first_a_miss() -> None:
    conn = a_week_with_push_replaced_on_friday()

    run(conn, a_match(PUSH_ON_FRIDAY))

    added = row_of(conn, PUSH_ON_FRIDAY)
    assert (added["state"], added["workouts"]) == ("matched", ["h-1"])
    assert not asks_for_a_miss_tag(conn, PUSH_ON_FRIDAY)
    assert row_of(conn, PUSH)["state"] == "missed"
    assert asks_for_a_miss_tag(conn, PUSH)


def test_a_match_to_the_date_a_dropped_coach_led_session_was_added_on_counts() -> None:
    conn, plan_id = a_week_with_a_coach_led_tuesday()
    replaced_on_friday(conn, plan_id, "pt")
    added = "planned_session:2026-11-06/pt"

    run(conn, a_match(added))

    assert (row_of(conn, added)["state"], row_of(conn, added)["workouts"]) == ("matched", ["h-1"])
    assert not asks_for_a_miss_tag(conn, added)
    assert row_of(conn, PT)["state"] == "missed"
    assert asks_for_a_miss_tag(conn, PT)


def test_a_workout_on_the_added_date_matches_with_no_annotation_and_the_pair_counts_twice() -> None:
    conn = a_week_with_push_replaced_on_friday()
    a_logged_workout(conn, "h-2", "2026-11-06", (BENCH_TEMPLATE, ((60.0, 8, 7.0),)))
    closed_through(conn, 1)

    [week] = closed_weeks(conn).weeks

    pushes = [s for s in week.sessions if s.session.session_id == "push"]
    assert [(s.session.date.isoformat(), s.workout_ids, s.trained) for s in pushes] == [
        ("2026-11-04", (), False),
        ("2026-11-06", ("h-2",), True),
    ]
    assert [s.in_adherence for s in pushes] == [True, True]
    assert (week.adherence_trained, week.adherence_planned) == (1, 4)


@pytest.mark.parametrize("draft", [a_match(PUSH), annotation("trained_unlogged", PUSH)])
def test_the_first_date_of_a_session_added_on_another_day_takes_no_workout(draft: str) -> None:
    with pytest.raises(Invalid) as raised:
        run(a_week_with_push_replaced_on_friday(), draft)

    assert raised.value.code == "state_conflict"
    assert PUSH in raised.value.message
    assert "dropped" in raised.value.message


def test_a_session_dropped_and_added_on_one_date_counts_once_at_the_location_added() -> None:
    conn, plan_id = a_week_with_a_coach_led_tuesday()
    a_plan_override(conn, plan_id, "drop_session", "push", None)
    an_added_session(conn, plan_id, "push", "2026-11-04", location="gym")
    a_logged_workout(conn, "h-2", "2026-11-04", (BENCH_TEMPLATE, ((60.0, 8, 7.0),)))

    core = cast(list[dict[str, Any]], field_of(opened(conn), "sessions").facts["core"])
    assert [(r["state"], r["workouts"]) for r in core if r["session"] == PUSH] == [
        ("matched", ["h-2"])
    ]
    assert not asks_for_a_miss_tag(conn, PUSH)
    closed_through(conn, 1)
    [week] = closed_weeks(conn).weeks
    [push] = [s for s in week.sessions if s.session.session_id == "push"]
    assert push.session.location == "gym"
    assert (week.adherence_trained, week.adherence_planned) == (1, 3)


def test_a_coach_led_session_dropped_and_added_back_is_refused_only_on_its_first_date() -> None:
    conn, plan_id = a_week_with_a_coach_led_tuesday()
    replaced_on_friday(conn, plan_id, "pt")
    added = "planned_session:2026-11-06/pt"

    run(conn, annotation("trained_unlogged", added))

    assert row_of(conn, added)["state"] == "trained_unlogged"
    with pytest.raises(Invalid) as raised:
        run(conn, annotation("trained_unlogged", PT))
    assert raised.value.code == "state_conflict"
    assert PT in raised.value.message
    assert "dropped" in raised.value.message


def test_a_moved_coach_led_session_resolves_on_the_date_the_card_prints() -> None:
    conn, plan_id = a_week_with_a_coach_led_tuesday()
    a_plan_override(conn, plan_id, "move_session", "pt", None, to="2026-11-06")
    moved = "planned_session:2026-11-06/pt"

    run(conn, a_match(moved))

    assert row_of(conn, moved)["state"] == "matched"
    with pytest.raises(Invalid) as raised:
        run(conn, a_note_about(PT))
    assert raised.value.code == "draft_ref_unresolved"


@pytest.mark.parametrize(
    "planned",
    [
        "planned_session:2026-11-03/swim",
        "planned_session:2026-11-05/pt",
        "planned_session:2026-11-10/pt",
        "planned_session:20261103/pt",
        "planned_session:tuesday/pt",
        "planned_session:2026-11-03",
    ],
)
@pytest.mark.parametrize("draft", [a_match, a_note_about])
def test_a_session_no_approved_plan_holds_on_that_date_is_refused(draft: Any, planned: str) -> None:
    conn, _ = a_week_with_a_coach_led_tuesday()

    with pytest.raises(Invalid) as raised:
        run(conn, draft(planned))

    assert raised.value.code == "draft_ref_unresolved"
    assert planned in raised.value.message
