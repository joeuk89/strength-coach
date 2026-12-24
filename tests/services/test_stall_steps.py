"""A stalled priority lift worked through one step at a time (docs/spec/goals.md, "Stall
steps")."""

import datetime
from collections.abc import Mapping, Sequence
from typing import cast

import pytest
from support.blocks import BENCH_TEMPLATE, a_push_program
from support.check_in_cards import opened
from support.clock import FixedClock, at
from support.history import a_logged_workout
from support.pages import the_pages
from support.plans import a_plan_override, a_squat_program, an_approved_plan, squat_logged

from coach.core.errors import Invalid
from coach.core.progress_facts import progress_facts
from coach.core.units import KG_PER_LB
from coach.services.checkin_record import checkin_record
from coach.services.progress import progress
from coach.services.record import record
from coach.store.connection import Connection

BENCH = "bb_bench_press"


def day(text: str) -> datetime.date:
    return datetime.date.fromisoformat(text)


def bench(conn: Connection, *logged: tuple[str, float]) -> None:
    for on, lb in logged:
        a_logged_workout(conn, f"h-{on}", on, (BENCH_TEMPLATE, ((lb * KG_PER_LB, 5, 8),)))


def a_bench_stalled_on_23_nov() -> Connection:
    conn = a_push_program()
    bench(conn, ("2026-11-02", 90), ("2026-11-09", 100), ("2026-11-16", 100), ("2026-11-23", 100))
    return conn


def write(conn: Connection, text: str, on: str) -> None:
    record(conn, text.encode(), file="d.toml", clock=FixedClock(at(day(on))))


def take(conn: Connection, step: str, on: str, *, exercise: str = BENCH, text: str = "why") -> None:
    write(
        conn,
        f'[[decision]]\nkind = "stall_step"\nexercise = "{exercise}"\nstep = "{step}"\n'
        f'because = "stall"\ntext = "{text}"\n',
        on,
    )


def a_deficit(conn: Connection) -> None:
    """The maintenance Phase closed on 1 Nov and a deficit opened on 8 Nov."""
    for on, phase in (
        ("2026-11-01", "close = true"),
        ("2026-11-08", 'kind = "deficit"\nuntil = { kind = "coachs_call" }'),
    ):
        text = f'date = {on}\ntier = "light"\nread = "x"\n[phase]\n{phase}\nbecause = "x"\n'
        checkin_record(conn, text.encode(), file="c.toml", clock=FixedClock(at(day(on))))


def stalls(conn: Connection, on: str) -> list[Mapping[str, object]]:
    fields = {f.name: f for f in opened(conn, day(on)).fields}
    if "long_view" not in fields:
        return []
    return cast(list[Mapping[str, object]], fields["long_view"].facts.get("stalls", []))


def report(conn: Connection, on: str) -> Mapping[str, object]:
    return progress_facts(
        progress(conn, on=day(on), units="lb", bodyweight_units="kg", zone=datetime.UTC)
    )


def offered(conn: Connection, on: str) -> object:
    """What the card's long view gives as next on the one stalled lift; `coach progress` agrees."""
    [row] = stalls(conn, on)
    lifts = cast(Sequence[Mapping[str, object]], report(conn, on)["priority_lifts"])
    [in_report] = [lift["stall"] for lift in lifts if lift["exercise"] == row["exercise"]]
    assert cast(Mapping[str, object], in_report)["next"] == row["next"]
    return row["next"]


def test_a_bench_that_stalls_is_offered_the_check_first() -> None:
    conn = a_bench_stalled_on_23_nov()

    assert offered(conn, "2026-11-29") == {"step": "check", "from": "2026-11-23", "due": True}


def test_three_flat_ordinary_weeks_after_the_check_the_sets_are_due() -> None:
    conn = a_bench_stalled_on_23_nov()
    take(conn, "check", "2026-11-29")
    bench(conn, ("2026-11-30", 100), ("2026-12-07", 100), ("2026-12-14", 100))

    assert offered(conn, "2026-12-13") == {"step": "sets", "from": "2026-12-20", "due": False}
    assert offered(conn, "2026-12-20") == {"step": "sets", "from": "2026-12-20", "due": True}


@pytest.mark.parametrize(
    ("override", "params", "lb"),
    [("light_week", {}, 60), ("minimum_week", {"keep": ["push"]}, 100)],
)
def test_a_light_or_disrupted_week_moves_the_next_step_out_by_a_week(
    override: str, params: dict[str, object], lb: float
) -> None:
    conn = a_bench_stalled_on_23_nov()
    take(conn, "check", "2026-11-29")
    plan = an_approved_plan(conn, "2026-12-07")
    a_plan_override(conn, plan, override, None, None, **params)
    bench(conn, ("2026-11-30", 100), ("2026-12-07", lb), ("2026-12-14", 100), ("2026-12-21", 100))

    assert offered(conn, "2026-12-20") == {"step": "sets", "from": "2026-12-27", "due": False}
    assert offered(conn, "2026-12-27") == {"step": "sets", "from": "2026-12-27", "due": True}


def test_a_gain_clears_the_steps_and_the_next_stall_starts_at_the_check() -> None:
    conn = a_bench_stalled_on_23_nov()
    take(conn, "check", "2026-11-29")
    bench(conn, ("2026-11-30", 105))
    assert stalls(conn, "2026-12-06") == []

    bench(conn, ("2026-12-07", 105), ("2026-12-14", 105))

    [row] = stalls(conn, "2026-12-20")
    assert row["steps"] == []
    assert row["next"] == {"step": "check", "from": "2026-12-14", "due": True}


def test_a_dip_and_the_climb_back_to_the_same_load_keep_the_steps() -> None:
    conn = a_bench_stalled_on_23_nov()
    take(conn, "check", "2026-11-29")
    bench(conn, ("2026-11-30", 95), ("2026-12-07", 100), ("2026-12-14", 100), ("2026-12-21", 100))

    [row] = stalls(conn, "2026-12-27")

    assert row["opened"] == "2026-12-21"
    assert row["steps"] == [{"step": "check", "date": "2026-11-29"}]
    assert row["next"] == {"step": "sets", "from": "2026-12-20", "due": True}


def test_in_a_deficit_a_flat_bench_is_holding_and_offered_no_step() -> None:
    conn = a_bench_stalled_on_23_nov()
    a_deficit(conn)

    [row] = stalls(conn, "2026-11-29")

    assert (row["state"], row["next"]) == ("holding", None)
    assert offered(conn, "2026-11-29") is None


@pytest.mark.parametrize("deficit", [False, True])
def test_a_falling_bench_is_reported_as_falling_with_its_step(deficit: bool) -> None:
    conn = a_push_program()
    bench(conn, ("2026-11-09", 100), ("2026-11-16", 97.5), ("2026-11-23", 95))
    if deficit:
        a_deficit(conn)

    [row] = stalls(conn, "2026-11-29")

    assert row["state"] == "falling"
    assert row["next"] == {"step": "check", "from": "2026-11-23", "due": True}


def test_a_flat_bench_outside_a_deficit_is_flat() -> None:
    [row] = stalls(a_bench_stalled_on_23_nov(), "2026-11-29")

    assert row["state"] == "flat"


def test_a_skipped_step_moves_on_from_the_one_taken() -> None:
    conn = a_bench_stalled_on_23_nov()
    take(conn, "check", "2026-11-29")
    take(conn, "variation", "2026-11-30")

    assert offered(conn, "2026-12-06") == {
        "step": "last_resort",
        "from": "2026-12-21",
        "due": False,
    }


def test_a_repeated_step_gets_three_more_weeks() -> None:
    conn = a_bench_stalled_on_23_nov()
    take(conn, "check", "2026-11-29")
    take(conn, "check", "2026-12-20", text="sleep was short, so look again")

    assert offered(conn, "2026-12-20") == {"step": "sets", "from": "2027-01-10", "due": False}


def test_after_the_last_resort_no_step_is_left() -> None:
    conn = a_bench_stalled_on_23_nov()
    take(conn, "last_resort", "2026-11-29")

    assert offered(conn, "2027-01-24") is None


def test_a_retired_step_counts_as_never_taken() -> None:
    conn = a_bench_stalled_on_23_nov()
    take(conn, "check", "2026-11-29")
    take(conn, "sets", "2026-11-29")
    write(
        conn,
        '[[decision]]\nkind = "retire"\ndecision = "d-0002"\n'
        'because = "coach_judgement"\ntext = "recorded by mistake"\n',
        "2026-11-30",
    )

    [row] = stalls(conn, "2026-12-06")

    assert row["steps"] == [{"step": "check", "date": "2026-11-29"}]
    assert offered(conn, "2026-12-06") == {"step": "sets", "from": "2026-12-20", "due": False}


def test_progress_lists_every_step_taken_past_the_later_ones_and_past_a_gain() -> None:
    conn = a_bench_stalled_on_23_nov()
    take(conn, "check", "2026-11-29", text="slept badly")
    bench(conn, ("2026-11-30", 105), ("2026-12-07", 105), ("2026-12-14", 105))
    take(conn, "check", "2026-12-20", text="sleep is fine")
    take(conn, "sets", "2027-01-10", text="one more set")

    assert report(conn, "2027-01-10")["stall_steps"] == [
        {
            "exercise": BENCH,
            "step": step,
            "date": on,
            "because": "stall",
            "text": text,
            "this_stall": this_stall,
        }
        for step, on, text, this_stall in (
            ("check", "2026-11-29", "slept badly", False),
            ("check", "2026-12-20", "sleep is fine", True),
            ("sets", "2027-01-10", "one more set", True),
        )
    ]


def test_a_step_taken_after_the_report_date_is_not_in_it() -> None:
    conn = a_bench_stalled_on_23_nov()
    take(conn, "check", "2026-11-30")

    assert report(conn, "2026-11-29")["stall_steps"] == []


def test_the_progress_page_shows_the_steps_and_what_is_next() -> None:
    conn = a_bench_stalled_on_23_nov()
    take(conn, "check", "2026-11-29", text="slept badly")

    page = the_pages(conn)["pages/progress.md"]

    assert "## Stall steps" in page
    assert "| check the trend and recovery | 2026-11-29 | stall | slept badly |" in page


def test_a_step_on_a_lift_that_is_no_priority_lift_is_refused() -> None:
    conn = a_bench_stalled_on_23_nov()

    with pytest.raises(Invalid) as raised:
        take(conn, "check", "2026-11-29", exercise="bb_back_squat")

    assert raised.value.code == "state_conflict"
    assert "bb_back_squat" in raised.value.message


def test_an_unknown_step_is_refused() -> None:
    with pytest.raises(Invalid) as raised:
        take(a_bench_stalled_on_23_nov(), "rest", "2026-11-29")

    assert "variation" in raised.value.message


def test_a_stalled_lift_that_is_no_priority_lift_shows_no_stall_and_no_step() -> None:
    conn = a_squat_program()
    for on in ("2026-11-09", "2026-11-16", "2026-11-23"):
        squat_logged(conn, f"h-{on}", on, *[(120, 6, 8)] * 4)

    assert stalls(conn, "2026-11-29") == []
    lifts = cast(Sequence[Mapping[str, object]], report(conn, "2026-11-29")["priority_lifts"])
    assert [(lift["exercise"], lift["stall"]) for lift in lifts] == [
        (BENCH, None),
        ("pull_up", None),
    ]
