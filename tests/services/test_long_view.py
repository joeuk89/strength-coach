"""The card's long view, and the deep check-in that reviews the program and can come early
(docs/spec/check-in.md, "Views"; docs/spec/week.md, "When a check-in is due")."""

import datetime
from collections.abc import Mapping
from typing import cast

import pytest
from support.blocks import BENCH_TEMPLATE, BOUNDARY, a_push_program, two_closed_blocks
from support.check_in_cards import field_of, opened
from support.clock import FixedClock, at
from support.closed_weeks import a_check_in
from support.history import a_logged_workout
from support.ledger import a_store, a_weigh_in
from support.pages import the_pages
from support.program_drafts import a_line

from coach.core.check_in import CheckInDue, DeepReason
from coach.core.check_in_card import Ask, Card
from coach.core.progress_facts import progress_facts
from coach.core.units import KG_PER_LB
from coach.services.checkin_record import checkin_record
from coach.services.progress import progress
from coach.services.record import record
from coach.services.status import status
from coach.store.connection import Connection

DAY = datetime.timedelta(days=1)
BENCH_105 = (
    '{ kind = "target_reached", exercise = "bb_bench_press", '
    'target = { kind = "load_x_reps", load = 105, reps = 5 } }'
)
UNDER_80 = '{ kind = "bodyweight_at_or_below", value = 80 }'
STALLED_ON_23_NOV = DeepReason(
    "stall_opened", "exercise:bb_bench_press", datetime.date(2026, 11, 23)
)


def day(text: str) -> datetime.date:
    return datetime.date.fromisoformat(text)


def write(conn: Connection, text: str, on: str) -> None:
    record(conn, text.encode(), file="d.toml", clock=FixedClock(at(day(on))))


def write_phase(conn: Connection, until: str) -> None:
    text = (
        'date = 2026-11-01\ntier = "light"\nread = "x"\n'
        f'[phase]\nkind = "deficit"\nuntil = {until}\nbecause = "lean out"\n'
    )
    checkin_record(conn, text.encode(), file="c.toml", clock=FixedClock(at(day("2026-11-01"))))


def a_step(condition: str, on: str = "2026-11-08") -> str:
    return f'[[follow_up]]\nraised = {on}\ntext = "start a cut"\ncondition = {condition}\n'


def bench(conn: Connection, on: str, lb: float) -> None:
    a_logged_workout(conn, f"h-{on}", on, (BENCH_TEMPLATE, ((lb * KG_PER_LB, 5, 8),)))


def checked_in(conn: Connection, on: str, tier: str = "light") -> None:
    """A Check-in on a Sunday over the week it ends."""
    a_check_in(conn, (day(on) - 6 * DAY).isoformat(), on, tier=tier)


def a_deep_check_in_then_a_stall_two_weeks_later() -> Connection:
    """Deep on 8 Nov, light on 15 and 22 Nov; the bench's third flat exposure is on 23 Nov."""
    conn = a_push_program()
    for on, lb in (
        ("2026-11-02", 90),
        ("2026-11-09", 100),
        ("2026-11-16", 100),
        ("2026-11-23", 100),
    ):
        bench(conn, on, lb)
    checked_in(conn, "2026-11-08", "deep")
    checked_in(conn, "2026-11-15")
    checked_in(conn, "2026-11-22")
    return conn


def a_bench_at_one_load_deep_in_week_four(*reps: int) -> Connection:
    """Three sets of bench at 100 lb each Monday from 2 Nov, at `reps[week]` a set in a 5 to 8
    range, with a Check-in every Sunday but the last: deep on 29 Nov, light on the others."""
    sets = [{"count": 3, "reps": [5, 8], "rpe": 8}]
    conn = a_push_program(bench_line=a_line("bb_bench_press", sets=sets, start_load=100))
    for week, count in enumerate(reps):
        monday = day("2026-11-02") + week * 7 * DAY
        logged = ((100 * KG_PER_LB, count, 8),) * 3
        a_logged_workout(conn, f"h-{week}", monday.isoformat(), (BENCH_TEMPLATE, logged))
        if week < len(reps) - 1:
            sunday = (monday + 6 * DAY).isoformat()
            checked_in(conn, sunday, "deep" if week == 3 else "light")
    return conn


def due(conn: Connection, on: str) -> CheckInDue:
    return status(
        conn,
        FixedClock(at(day(on))),
        engine_version="0.4.0",
        pin="0.4.0",
        hevy_on=False,
        exported={},
        units="lb",
        bodyweight_units="kg",
    ).check_in


def reasons(card: Card) -> object:
    return field_of(card, "header").facts["reasons"]


def names(card: Card) -> list[str]:
    return [f.name for f in card.fields]


def test_a_light_check_in_shows_a_stalled_bench_and_an_open_next_step() -> None:
    conn = a_deep_check_in_then_a_stall_two_weeks_later()
    write(conn, a_step(BENCH_105), "2026-11-08")
    checked_in(conn, "2026-11-29", "deep")

    card = opened(conn, day("2026-12-06"))

    assert card.tier == "light"
    long_view = field_of(card, "long_view")
    assert long_view.facts["stalls"] == [
        {
            "exercise": "bb_bench_press",
            "stall_streak": 3,
            "opened": "2026-11-23",
            "state": "flat",
            "steps": [],
            "next": {"step": "check", "from": "2026-11-23", "due": True},
        }
    ]
    [step] = cast(list[Mapping[str, object]], long_view.facts["next_steps"])
    assert (step["text"], step["met"], step["to_go"]) == ("start a cut", None, {"load": 5.0})
    assert long_view.asks == ()


def test_the_long_view_shows_the_phase_against_its_target_and_what_ends_it() -> None:
    conn = a_push_program()
    a_weigh_in(conn, "2026-11-01", 80.0, id_="wi-1")
    a_weigh_in(conn, "2026-11-29", 80.8, id_="wi-2")

    long_view = field_of(opened(conn, day("2026-11-29"), tier="light"), "long_view")

    assert long_view.facts == {
        "phase": {
            "id": "ph-0001",
            "kind": "maintenance",
            "target_rate": 0,
            "observed_rate": 0.25,
            "rate_units": "pct_bw_per_week",
            "until": {"kind": "coachs_call", "value": None},
            "met": False,
        }
    }


def test_with_no_next_step_stall_or_phase_the_long_view_is_left_out() -> None:
    assert "long_view" not in names(opened(a_store(), day("2026-11-08")))


def test_a_stall_that_opens_after_a_deep_check_in_makes_the_next_one_deep_and_says_why() -> None:
    conn = a_deep_check_in_then_a_stall_two_weeks_later()

    card = opened(conn, day("2026-11-29"))

    assert card.tier == "deep"
    assert reasons(card) == [
        {"reason": "stall_opened", "about": "exercise:bb_bench_press", "on": "2026-11-23"}
    ]
    found = due(conn, "2026-11-29")
    assert (found.tier, found.reasons) == ("deep", (STALLED_ON_23_NOV,))


def test_the_check_in_after_that_is_light_while_the_same_stall_stands() -> None:
    conn = a_deep_check_in_then_a_stall_two_weeks_later()
    checked_in(conn, "2026-11-29", "deep")
    bench(conn, "2026-11-30", 100)

    card = opened(conn, day("2026-12-06"))

    assert (card.tier, reasons(card)) == ("light", [])
    assert "stalls" in field_of(card, "long_view").facts
    found = due(conn, "2026-12-06")
    assert (found.tier, found.reasons) == ("light", ())


def test_a_plateau_with_one_bad_session_brings_no_second_deep_check_in() -> None:
    conn = a_bench_at_one_load_deep_in_week_four(6, 6, 6, 6, 5, 6, 6, 6)

    card = opened(conn, day("2026-12-27"))

    [stall] = cast(list[Mapping[str, object]], field_of(card, "long_view").facts["stalls"])
    assert stall["opened"] == "2026-12-21"
    assert (card.tier, reasons(card)) == ("light", [])
    found = due(conn, "2026-12-27")
    assert (found.tier, found.reasons) == ("light", ())


def test_a_lift_that_beats_its_stalled_level_and_stalls_again_brings_a_deep_check_in() -> None:
    conn = a_bench_at_one_load_deep_in_week_four(6, 6, 6, 6, 7, 7, 7)
    again = DeepReason("stall_opened", "exercise:bb_bench_press", day("2026-12-14"))

    card = opened(conn, day("2026-12-20"))

    assert (card.tier, reasons(card)) == ("deep", [again.describe()])
    found = due(conn, "2026-12-20")
    assert (found.tier, found.reasons) == ("deep", (again,))


def test_a_deferred_deep_review_holds_a_stall_back_until_its_date() -> None:
    conn = a_deep_check_in_then_a_stall_two_weeks_later()
    write(
        conn,
        '[[decision]]\nkind = "defer_deep_review"\nuntil = 2026-11-29\n'
        'because = "schedule"\ntext = "travelling"\n',
        "2026-11-24",
    )

    assert opened(conn, day("2026-11-29")).tier == due(conn, "2026-11-29").tier == "light"
    assert opened(conn, day("2026-11-30")).tier == due(conn, "2026-11-30").tier == "deep"


def test_a_next_step_newly_met_makes_the_next_check_in_deep_once() -> None:
    conn = a_push_program()
    checked_in(conn, "2026-11-08", "deep")
    write(conn, a_step(UNDER_80), "2026-11-08")
    a_weigh_in(conn, "2026-11-10", 79.0, id_="wi-1")
    a_weigh_in(conn, "2026-11-12", 79.0, id_="wi-2")
    met = DeepReason("next_step_met", "follow_up:f-0001", day("2026-11-12"))

    card = opened(conn, day("2026-11-15"))
    assert (card.tier, reasons(card)) == ("deep", [met.describe()])
    assert due(conn, "2026-11-15").reasons == (met,)

    checked_in(conn, "2026-11-15", "deep")
    after = opened(conn, day("2026-11-22"))
    assert after.tier == due(conn, "2026-11-22").tier == "light"
    assert field_of(after, "long_view").asks == (Ask("disposition", "follow_up:f-0001"),)


def test_a_step_set_on_a_target_already_reached_is_newly_met_from_the_day_it_was_set() -> None:
    conn = a_push_program()
    bench(conn, "2026-11-02", 110)
    checked_in(conn, "2026-11-08", "deep")
    write(conn, a_step(BENCH_105, "2026-11-10"), "2026-11-10")

    assert due(conn, "2026-11-15").reasons == (
        DeepReason("next_step_met", "follow_up:f-0001", day("2026-11-10")),
    )


def test_a_coachs_call_phase_is_asked_about_on_a_deep_check_in_and_not_on_a_light_one() -> None:
    conn = a_push_program()

    light = field_of(opened(conn, day("2026-11-08")), "long_view")
    deep = field_of(opened(conn, day("2026-11-08"), tier="deep"), "long_view")

    assert light.asks == ()
    assert deep.asks == (Ask("keep_or_close", "phase:ph-0001"),)


@pytest.mark.parametrize(("on", "asked"), [("2026-11-08", False), ("2026-11-15", True)])
def test_a_phase_with_a_date_is_asked_about_once_the_date_is_reached(on: str, asked: bool) -> None:
    conn = a_store()
    until = '{ kind = "date", value = 2026-11-15 }'
    write_phase(conn, until)

    asks = field_of(opened(conn, day(on)), "long_view").asks

    assert [a.kind for a in asks] == (["keep_or_close"] if asked else [])


def test_asking_for_a_deep_check_in_is_its_own_reason() -> None:
    card = opened(a_push_program(), day("2026-11-08"), tier="deep")

    assert reasons(card) == [{"reason": "asked_for"}]


def test_a_deep_card_says_why_a_milestone_is_not_computable_and_gives_its_last_figure() -> None:
    conn = two_closed_blocks()
    a_weigh_in(conn, "2026-11-01", 80.0, id_="wi-1")
    a_weigh_in(conn, "2026-11-02", 80.0, id_="wi-2")

    deep = field_of(opened(conn, BOUNDARY, tier="deep"), "deep_tier").facts

    report = cast(Mapping[str, object], deep["progress"])
    best = {"date": "2026-11-02", "load": 100.0, "reps": 5, "load_mode": "total"}
    assert report["milestones"] == [
        {
            "exercise": "bb_bench_press",
            "target": {"kind": "load_x_reps", "load": 110, "reps": 5},
            "counts_from": None,
            "reached": None,
            "to_go": {"load": 10},
            "reason": None,
            "last": None,
            "best": best,
            "current": None,
        },
        {
            "exercise": "bb_bench_press",
            "target": {"kind": "bodyweight_multiple", "value": 0.75},
            "counts_from": None,
            "reached": None,
            "to_go": "not computable",
            "reason": {
                "code": "not_enough_weigh_ins",
                "message": "0 weigh-ins in the 14 days to 2026-12-07; two are needed",
            },
            "last": {"to_go": {"multiple": 0.05}, "date": "2026-11-09"},
            "best": best,
            "current": None,
        },
    ]


def test_a_deep_card_carries_the_progress_reports_figures_and_signals() -> None:
    conn = two_closed_blocks()

    deep = field_of(opened(conn, BOUNDARY, tier="deep"), "deep_tier").facts

    report = progress(conn, on=BOUNDARY, units="lb", bodyweight_units="kg", zone=datetime.UTC)
    assert deep["progress"] == progress_facts(report)
    [bench_row, _] = cast(
        list[Mapping[str, object]], cast(Mapping[str, object], deep["progress"])["priority_lifts"]
    )
    assert (bench_row["stall_streak"], bench_row["signal"]) == (3, "cadence_slow")
    assert {"exercise": "bb_bench_press", "signal": "cadence_slow"} in cast(
        list[object], deep["signals"]
    )


def test_a_recorded_check_ins_page_leaves_the_long_view_and_the_report_to_the_progress_page() -> (
    None
):
    conn = two_closed_blocks()
    checked_in(conn, "2026-12-20", "deep")

    page = the_pages(conn)["pages/check-ins/2026-12-20.md"]

    assert "## Deep tier" in page
    assert "Long view" not in page
    assert "priority_lifts" not in page
