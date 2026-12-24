"""What brings a deep check-in forward, and why one is deep (docs/spec/week.md, "When a check-in
is due")."""

import datetime

import pytest

from coach.core.check_in import CheckInDue, DeepReason, LastCheckIn, Window, check_in_due

D = datetime.date
TODAY = D(2026, 11, 8)
LAST_DEEP = D(2026, 10, 25)
STALL = DeepReason("stall_opened", "exercise:bb_bench_press", D(2026, 11, 4))
STEP = DeepReason("next_step_met", "follow_up:f-0001", D(2026, 11, 6))


def due(
    *events: DeepReason,
    last_deep: datetime.date | None = LAST_DEEP,
    last_days: int = 7,
    today: datetime.date = TODAY,
    first_plan_monday: datetime.date | None = None,
    light_week_proposed: bool = False,
    deferred_until: datetime.date | None = None,
) -> CheckInDue:
    end = D(2026, 11, 1)
    window = Window(end - datetime.timedelta(days=last_days - 1), end)
    return check_in_due(
        today,
        cadence_days=7,
        last=LastCheckIn(end, "light", window),
        last_deep=last_deep,
        first_plan_monday=first_plan_monday,
        light_week_proposed=light_week_proposed,
        deep_deferred_until=deferred_until,
        since_deep=events,
    )


@pytest.mark.parametrize("event", [STALL, STEP])
def test_an_event_since_the_last_deep_check_in_makes_the_next_one_deep(event: DeepReason) -> None:
    found = due(event)

    assert (found.tier, found.reasons) == ("deep", (event,))


def test_an_event_the_last_deep_check_in_already_saw_leaves_the_next_one_light() -> None:
    found = due(STALL, STEP, last_deep=D(2026, 11, 6))

    assert (found.tier, found.reasons) == ("light", ())


def test_with_no_deep_check_in_yet_an_event_counts_from_the_first_plans_monday() -> None:
    before = due(STALL, last_deep=None, first_plan_monday=D(2026, 11, 9))
    after = due(STALL, last_deep=None, first_plan_monday=D(2026, 10, 26))

    assert (before.tier, after.tier) == ("light", "deep")


def test_a_deferred_deep_review_and_a_catch_up_hold_an_event_back() -> None:
    held = due(STALL, deferred_until=TODAY)
    catch_up = due(STALL, today=D(2026, 11, 12))

    assert (held.tier, held.reasons) == ("light", ())
    assert (catch_up.catch_up, catch_up.tier, catch_up.reasons) == (True, "light", ())


def test_every_reason_a_check_in_is_deep_is_given() -> None:
    found = due(STALL, last_deep=D(2026, 9, 27), last_days=11, light_week_proposed=True)

    assert [r.kind for r in found.reasons] == [
        "longest_gap",
        "light_week_proposed",
        "after_catch_up",
        "stall_opened",
    ]
