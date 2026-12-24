import datetime
from typing import cast

from support.check_in_cards import (
    a_planned_two_session_week,
    a_two_session_program,
    field_of,
    monday,
    opened,
)
from support.clock import FixedClock
from support.history import a_logged_workout
from support.ledger import a_store, a_weigh_in
from support.plans import squat_logged

from coach.core.check_in_card import Ask
from coach.services.record import record


def test_one_closing_week_gives_the_card_its_fields_in_order_with_the_empty_ones_dropped() -> None:
    conn = a_two_session_program()
    a_planned_two_session_week(conn, monday(0))
    squat_logged(conn, "h-1", monday(0), *[(120, 8, 8)] * 4)

    card = opened(conn)

    assert [f.name for f in card.fields] == [
        "header",
        "sessions",
        "week_kind",
        "block",
        "adherence",
        "dose",
        "lifts",
        "readiness",
        "sleep",
        "weight_phase",
        "long_view",
    ]
    assert field_of(card, "header").facts == {
        "window": {"start": "2026-11-02", "end": "2026-11-08"},
        "tier": "light",
        "reasons": [],
        "catch_up": False,
        "plan_in_force": "wp-2026-11-02",
    }


def test_a_matched_session_is_prefilled_and_only_the_miss_is_asked_a_tag() -> None:
    conn = a_two_session_program()
    a_planned_two_session_week(conn, monday(0))
    squat_logged(conn, "h-1", monday(0), *[(120, 8, 8)] * 4)

    sessions = field_of(opened(conn), "sessions")

    lower, push = cast(list[dict[str, object]], sessions.facts["core"])
    assert (lower["state"], lower["workouts"], lower["session_rpe"]) == ("matched", ["h-1"], 8.0)
    assert push["state"] == "missed"
    assert sessions.asks == (Ask("miss_tag", "planned_session:2026-11-04/push"),)


def test_the_week_kind_line_reads_the_week_this_check_in_closes() -> None:
    conn = a_two_session_program()
    a_planned_two_session_week(conn, monday(0))
    squat_logged(conn, "h-1", monday(0), *[(120, 8, 8)] * 4)

    assert field_of(opened(conn), "week_kind").facts == {
        "weeks": [
            {"monday": "2026-11-02", "kind": "partial", "trained": "1/2", "gate_passed": "1/2"}
        ]
    }


def test_deep_raises_the_tier_and_adds_the_deep_field() -> None:
    conn = a_two_session_program()
    a_planned_two_session_week(conn, monday(0))

    card = opened(conn, tier="deep")

    assert card.tier == "deep"
    assert card.fields[-1].name == "deep_tier"


def test_activities_niggles_follow_ups_and_notes_appear_in_order_when_they_have_content() -> None:
    conn = a_two_session_program()
    a_planned_two_session_week(conn, monday(0))
    record(
        conn,
        b"""
[[activity]]
date = 2026-11-05
kind = "run"
minutes = 30
rpe = 6
quality = false

[[niggle]]
site = "left knee"
opened = 2026-11-03
date = 2026-11-03
status = "reported"
constraints = [{ kind = "rpe_cap", pattern = "squat", value = 7 }]

[[follow_up]]
raised = 2026-11-01
text = "retest the bench"
due = 2026-11-07

[[note]]
date = 2026-11-06
text = "the knee felt fine on stairs"
""",
        file="d.toml",
        clock=FixedClock(),
    )

    card = opened(conn)

    assert [f.name for f in card.fields][-5:] == [
        "activities",
        "niggles",
        "follow_ups",
        "notes",
        "long_view",
    ]
    assert field_of(card, "notes").facts == {
        "notes": [{"date": "2026-11-06", "text": "the knee felt fine on stairs", "about": None}]
    }
    assert field_of(card, "niggles").asks == (Ask("niggle_status", "niggle:n-0001"),)
    assert [w.code for w in card.warnings] == ["followup_due"]


def test_a_catch_up_is_light_and_tier_deep_is_honoured_on_it() -> None:
    conn = a_two_session_program()
    a_planned_two_session_week(conn, monday(0))
    late = datetime.date(2026, 11, 15)

    assert (opened(conn, late).tier, opened(conn, late).catch_up) == ("light", True)
    assert opened(conn, late, tier="deep").tier == "deep"


def test_the_weight_field_shows_the_average_in_bodyweight_units() -> None:
    conn = a_store()
    a_weigh_in(conn, "2026-11-27", 79.4, id_="wi-0001")

    weight = field_of(opened(conn, datetime.date(2026, 11, 29)), "weight_phase")

    assert (weight.facts["average_14_days"], weight.facts["units"]) == (79.4, "kg")


def test_the_dose_line_reads_each_priority_lifts_figure_and_target_from_the_closed_week() -> None:
    conn = a_two_session_program()
    a_planned_two_session_week(conn, monday(0))
    squat_logged(conn, "h-1", monday(0), *[(120, 8, 8)] * 4)
    a_logged_workout(conn, "h-2", "2026-11-04", ("79D0BB3A", ((60, 8, 8), (60, 8, 8), (60, 8, 4))))

    lifts = field_of(opened(conn), "dose").facts["lifts"]

    assert lifts == [
        {"lift": "bb_bench_press", "delivered": 2, "target": 8, "mean": 2.0},
        {"lift": "pull_up", "delivered": 0, "target": 8, "mean": 0.0},
    ]


def test_four_sleep_nights_under_seven_hours_and_no_others_are_a_short_sleep_week() -> None:
    conn = a_two_session_program()
    a_planned_two_session_week(conn, monday(0))
    short = ("2026-11-02", "2026-11-03", "2026-11-05", "2026-11-07")
    nights = "".join(f"[[sleep_night]]\nnight = {n}\nhours = 6.5\n" for n in short)
    record(conn, nights.encode(), file="s.toml", clock=FixedClock())

    card = opened(conn)

    triggers = cast(list[dict[str, object]], field_of(card, "block").facts["triggers"])
    assert {"trigger": "short_sleep_week", "evidence": list(short)} in triggers
    assert field_of(card, "sleep").facts == {
        "answer": None,
        "previous": None,
        "nights": 4,
        "short_nights": 4,
        "short_sleep_week": True,
    }
