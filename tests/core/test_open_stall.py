"""The day an open `stall_streak` began (docs/spec/week.md, "When a check-in is due")."""

import datetime

from support.exposures import an_exposure
from support.prescribe import a_line, working

from coach.core.exposure import Exposure
from coach.core.line_history import newest_first
from coach.core.program.form import Line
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


def found(line: Line, *exposures: Exposure) -> Stall:
    stalled = open_stall(line, newest_first(exposures))
    assert stalled is not None
    return stalled


def with_sets(on: str, count: int, reps: int = 6, load: float = 120) -> Exposure:
    return an_exposure(
        on, *((load, reps, 8),) * count, exercise_id="bb_back_squat", session_id="lower"
    )


FLAT = [with_sets(day, 4) for day in ("2026-10-05", "2026-10-12", "2026-10-19")]
OCT_19 = datetime.date(2026, 10, 19)


def test_a_set_added_to_a_stalled_line_is_no_gain_by_itself() -> None:
    longer = [with_sets(day, 5) for day in ("2026-10-26", "2026-11-02", "2026-11-09")]

    assert found(a_line(), *FLAT, *longer).unbeaten_since == OCT_19


def test_a_rep_more_on_the_same_sets_beats_the_level_even_with_a_set_added() -> None:
    better = [with_sets(day, 5, reps=7) for day in ("2026-10-26", "2026-11-02", "2026-11-09")]

    assert found(a_line(), *FLAT, *better).unbeaten_since == datetime.date(2026, 11, 9)


def test_a_dip_and_the_climb_back_do_not_beat_the_level() -> None:
    back = [
        with_sets("2026-10-26", 4, reps=5),
        *(with_sets(day, 4) for day in ("2026-11-02", "2026-11-09", "2026-11-16")),
    ]

    stalled = found(a_line(), *FLAT, *back)

    assert (stalled.opened, stalled.unbeaten_since) == (datetime.date(2026, 11, 16), OCT_19)


def test_on_linear_an_exposure_with_every_set_made_beats_the_misses() -> None:
    linear = a_line("bb_back_squat", working(4, 6), scheme="linear")
    missed = [with_sets(day, 4, reps=5) for day in ("2026-10-05", "2026-10-12", "2026-10-19")]
    again = [with_sets(day, 4, reps=5) for day in ("2026-11-02", "2026-11-09", "2026-11-16")]

    stalled = found(linear, *missed, with_sets("2026-10-26", 4, load=105), *again)

    assert stalled.unbeaten_since == datetime.date(2026, 11, 16)


def test_a_stall_is_falling_when_its_last_e1rm_is_under_its_first() -> None:
    assert not found(a_line(), *FLAT).falling
    assert found(a_line(), *FLAT[:2], with_sets("2026-10-19", 4, load=117.5)).falling
    assert not found(a_line(), FLAT[0], with_sets("2026-10-12", 4, load=115), FLAT[2]).falling


def test_a_lift_with_no_e1rm_falls_on_its_schemes_metric() -> None:
    """Twenty reps are too far from one to estimate."""
    line = a_line("bb_back_squat", working(3, (15, 20)))
    days = ("2026-10-05", "2026-10-12", "2026-10-19")

    def twenties(*reps: int) -> Stall:
        return found(line, *(with_sets(on, 3, reps=n) for on, n in zip(days, reps, strict=True)))

    assert twenties(20, 20, 18).falling
    assert not twenties(20, 18, 20).falling
