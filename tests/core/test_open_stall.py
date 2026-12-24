"""The day an open `stall_streak` began (docs/spec/week.md, "When a check-in is due")."""

import datetime

from support.exposures import an_exposure
from support.prescribe import a_line

from coach.core.exposure import Exposure
from coach.core.line_history import newest_first
from coach.core.stall import Stall, open_stall


def held(on: str, reps: int = 6) -> Exposure:
    return an_exposure(on, *((120, reps, 8),) * 4, exercise_id="bb_back_squat", session_id="lower")


def stall(*exposures: Exposure) -> Stall | None:
    return open_stall(a_line(), newest_first(exposures))


def test_a_stall_opens_on_the_day_of_its_third_flat_exposure() -> None:
    found = stall(held("2026-10-05"), held("2026-10-12"), held("2026-10-19"))

    assert found is not None
    assert found.opened == datetime.date(2026, 10, 19)
    assert len(found.streak) == 3


def test_a_stall_that_goes_on_keeps_the_day_it_opened() -> None:
    days = ("2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26", "2026-11-02")

    found = stall(*(held(day) for day in days))

    assert found is not None
    assert found.opened == datetime.date(2026, 10, 19)
    assert [e.date.isoformat() for e in found.streak] == list(days[-3:])


def test_a_gain_ends_the_stall_and_a_later_one_opens_on_its_own_day() -> None:
    flat = [held(day) for day in ("2026-10-05", "2026-10-12", "2026-10-19")]
    gained = [*flat, held("2026-10-26", 7)]
    again = [*gained, held("2026-11-02", 7), held("2026-11-09", 7)]

    assert stall(*gained) is None
    found = stall(*again)
    assert found is not None
    assert found.opened == datetime.date(2026, 11, 9)


def test_two_flat_exposures_open_no_stall() -> None:
    assert stall(held("2026-10-05"), held("2026-10-12")) is None
