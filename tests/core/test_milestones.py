import datetime

import pytest
from support.exposures import an_exposure

from coach.core.exposure import Exposure, ExposureSet
from coach.core.goal import Milestone, Target
from coach.core.load import LoadMode
from coach.core.load_order import LoadOrder
from coach.core.progress import (
    LastComputable,
    NotComputable,
    best_set,
    lift_level,
    milestone_read,
)

HISTORY = (
    an_exposure("2026-09-01", (100, 5, 8)),
    an_exposure("2026-09-08", (105, 4, 9)),
    an_exposure("2026-09-15", (105, 5, 9), (100, 5, 8)),
    an_exposure("2026-09-22", (110, 5, 9)),
)


def day(text: str) -> datetime.date:
    return datetime.date.fromisoformat(text)


def test_a_load_x_reps_milestone_is_reached_by_the_first_exposure_meeting_load_and_reps() -> None:
    read = milestone_read(
        Milestone("bb_bench_press", Target("load_x_reps", load=105, reps=5)), HISTORY, {}, "kg"
    )

    assert (read.reached, read.to_go, read.computable) == (day("2026-09-15"), None, True)


def test_an_unreached_load_x_reps_milestone_shows_the_reps_to_go_at_its_load() -> None:
    read = milestone_read(
        Milestone("bb_bench_press", Target("load_x_reps", load=110, reps=8)), HISTORY, {}, "kg"
    )

    assert (read.reached, read.to_go) == (None, {"reps": 3})


def test_a_load_out_of_reach_shows_the_load_to_go_at_its_reps() -> None:
    read = milestone_read(
        Milestone("bb_bench_press", Target("load_x_reps", load=120, reps=5)), HISTORY, {}, "kg"
    )

    assert read.to_go == {"load": 10}


def test_an_e1rm_milestone_is_reached_on_the_first_exposure_whose_e1rm_meets_it() -> None:
    reached = milestone_read(Milestone("bb_bench_press", Target("e1rm", 125)), HISTORY, {}, "kg")
    short = milestone_read(Milestone("bb_bench_press", Target("e1rm", 140)), HISTORY, {}, "kg")

    assert reached.reached == day("2026-09-15")
    assert (short.reached, short.to_go) == (None, {"load": 8.0})


def test_a_bodyweight_multiple_with_one_weigh_in_in_14_days_is_not_computable() -> None:
    weigh_ins = {day("2026-09-20"): 80.0}

    read = milestone_read(
        Milestone("bb_bench_press", Target("bodyweight_multiple", 1.5)), HISTORY, weigh_ins, "kg"
    )

    assert (read.reached, read.to_go, read.computable) == (None, None, False)


def test_a_bodyweight_multiple_reads_the_14_day_average_on_the_exposures_date() -> None:
    weigh_ins = {day("2026-09-10"): 81.0, day("2026-09-20"): 79.0}

    reached = milestone_read(
        Milestone("bb_bench_press", Target("bodyweight_multiple", 1.6)), HISTORY, weigh_ins, "kg"
    )
    short = milestone_read(
        Milestone("bb_bench_press", Target("bodyweight_multiple", 2.0)), HISTORY, weigh_ins, "kg"
    )

    assert reached.reached == day("2026-09-22")
    assert (short.computable, short.to_go) == (True, {"multiple": 0.35})
    assert (short.reason, short.last) == (None, None)


BENCH_TWICE_BODYWEIGHT = Milestone("bb_bench_press", Target("bodyweight_multiple", 2.0))
TWENTY_REPS = an_exposure("2026-09-29", (60, 20, 8))


def test_a_lift_trained_after_the_weigh_ins_stopped_says_how_many_there_were_and_to_which_day() -> (
    None
):
    one = milestone_read(BENCH_TWICE_BODYWEIGHT, HISTORY, {day("2026-09-09"): 80.0}, "kg")
    none = milestone_read(BENCH_TWICE_BODYWEIGHT, HISTORY, {day("2026-09-08"): 80.0}, "kg")

    assert (one.to_go, one.reason) == (
        None,
        NotComputable(
            "not_enough_weigh_ins", "1 weigh-in in the 14 days to 2026-09-22; two are needed"
        ),
    )
    assert none.reason == NotComputable(
        "not_enough_weigh_ins", "0 weigh-ins in the 14 days to 2026-09-22; two are needed"
    )


def test_a_milestone_that_stopped_being_computable_keeps_its_last_figure_and_date() -> None:
    weigh_ins = {day("2026-08-31"): 80.0, day("2026-09-02"): 80.0}

    read = milestone_read(BENCH_TWICE_BODYWEIGHT, HISTORY, weigh_ins, "kg")

    # 105 kg for 4 at RPE 9 on 8 September is an e1RM of 122.5 kg, 1.53 times 80 kg. By the 15th
    # one weigh-in is left in the 14 days.
    assert read.to_go is None
    assert read.last == LastComputable({"multiple": 0.47}, day("2026-09-08"))


def test_the_last_figure_counts_from_the_best_exposure_up_to_its_date() -> None:
    history = (
        an_exposure("2026-09-01", (120, 1, 10)),
        an_exposure("2026-09-08", (90, 1, 10)),
        an_exposure("2026-10-20", (120, 1, 10)),
    )
    weigh_ins = {day("2026-08-31"): 80.0, day("2026-09-01"): 80.0}
    best = milestone_read(BENCH_TWICE_BODYWEIGHT, history[:1], weigh_ins, "kg")
    on_the_day = milestone_read(BENCH_TWICE_BODYWEIGHT, history[:2], weigh_ins, "kg")

    read = milestone_read(BENCH_TWICE_BODYWEIGHT, history, weigh_ins, "kg")

    assert best.to_go == on_the_day.to_go == {"multiple": 0.45}
    assert read.last == LastComputable({"multiple": 0.45}, day("2026-09-08"))


def test_a_milestone_that_was_never_computable_has_no_last_figure() -> None:
    read = milestone_read(BENCH_TWICE_BODYWEIGHT, HISTORY, {}, "kg")

    assert read.reason is not None
    assert read.last is None


@pytest.mark.parametrize(
    "target",
    [
        Target("load_x_reps", load=110, reps=8),
        Target("e1rm", 140),
        Target("bodyweight_multiple", 1.5),
    ],
    ids=lambda target: target.kind,
)
def test_a_milestone_on_an_exercise_never_logged_says_so(target: Target) -> None:
    read = milestone_read(Milestone("bb_deadlift", target), HISTORY, {}, "kg")

    assert (read.reached, read.to_go, read.last) == (None, None, None)
    assert read.reason == NotComputable("no_history", "no working set logged")


def test_a_bodyweight_multiple_whose_latest_exposure_has_no_e1rm_says_so_before_the_weigh_ins() -> (
    None
):
    weigh_ins = {day("2026-09-20"): 80.0, day("2026-09-21"): 80.0}

    read = milestone_read(BENCH_TWICE_BODYWEIGHT, (*HISTORY, TWENTY_REPS), weigh_ins, "kg")
    unweighed = milestone_read(BENCH_TWICE_BODYWEIGHT, (*HISTORY, TWENTY_REPS), {}, "kg")

    assert read.reason == NotComputable("no_e1rm", "no working set on 2026-09-29 gives an e1RM")
    assert read.last == LastComputable({"multiple": 0.35}, day("2026-09-22"))
    assert unweighed.reason == read.reason


def test_an_e1rm_milestone_needs_one_exposure_with_an_e1rm_not_the_latest() -> None:
    milestone = Milestone("bb_bench_press", Target("e1rm", 140))

    earlier = milestone_read(milestone, (*HISTORY, TWENTY_REPS), {}, "kg")
    never = milestone_read(milestone, (TWENTY_REPS,), {}, "kg")

    assert (earlier.to_go, earlier.reason, earlier.last) == ({"load": 8.0}, None, None)
    assert (never.to_go, never.last) == (None, None)
    assert never.reason == NotComputable("no_e1rm", "no logged working set gives an e1RM")


def test_a_reached_milestone_gives_no_reason_after_the_weigh_ins_stop() -> None:
    milestone = Milestone("bb_bench_press", Target("bodyweight_multiple", 1.5))
    weigh_ins = {day("2026-08-31"): 80.0, day("2026-09-02"): 80.0}

    read = milestone_read(milestone, HISTORY, weigh_ins, "kg")

    assert (read.reached, read.value) == (day("2026-09-08"), {"multiple": 1.53})
    assert (read.reason, read.last) == (None, None)


PULL_UP_8 = Milestone("pull_up", Target("load_x_reps", load=0, reps=8))


def pull_ups(on: str, load: float | None, reps: int) -> Exposure:
    mode: LoadMode = "assisted" if load is not None else "bodyweight"
    return an_exposure(on, (load, reps, 8), exercise_id="pull_up", mode=mode)


def test_an_assisted_set_does_not_reach_an_unassisted_bodyweight_milestone() -> None:
    read = milestone_read(PULL_UP_8, (pull_ups("2026-09-01", 30, 8),), {}, "kg")

    assert (read.reached, read.to_go) == (None, {"load": 30})


def test_an_unassisted_set_reaches_the_bodyweight_milestone() -> None:
    history = (pull_ups("2026-09-01", 30, 8), pull_ups("2026-09-08", None, 8))

    assert milestone_read(PULL_UP_8, history, {}, "kg").reached == day("2026-09-08")


def test_the_load_to_go_under_assistance_is_the_least_assistance_used() -> None:
    history = (pull_ups("2026-09-01", 30, 8), pull_ups("2026-09-08", 20, 8))

    assert milestone_read(PULL_UP_8, history, {}, "kg").to_go == {"load": 20}


def band_pull_ups(on: str, load: float) -> Exposure:
    return an_exposure(on, (load, 8, 8), exercise_id="pull_up", mode="band")


def test_a_band_on_an_assistance_ladder_does_not_reach_an_unassisted_milestone() -> None:
    history = (band_pull_ups("2026-09-01", 40), band_pull_ups("2026-09-08", 30))

    read = milestone_read(PULL_UP_8, history, {}, "kg", LoadOrder(band_assists=True))

    assert (read.reached, read.to_go) == (None, {"load": 30})


PULL_UP_5 = Milestone("pull_up", Target("load_x_reps", load=0, reps=5))
ONLY_20_BY_3 = (pull_ups("2026-09-01", 20, 3),)


@pytest.mark.parametrize(
    ("history", "to_go"),
    [
        (ONLY_20_BY_3, {"load": 20, "reps": 2}),
        ((*ONLY_20_BY_3, pull_ups("2026-09-08", 50, 4)), {"load": 20, "reps": 2}),
        ((*ONLY_20_BY_3, pull_ups("2026-09-08", 20, 4)), {"load": 20, "reps": 1}),
        ((*ONLY_20_BY_3, pull_ups("2026-09-08", 50, 5)), {"load": 50}),
        ((*ONLY_20_BY_3, pull_ups("2026-09-08", None, 1)), {"reps": 4}),
    ],
    ids=["one set", "more reps at more assistance", "more reps", "at the reps", "at the load"],
)
def test_assisted_sets_short_of_an_unassisted_milestone_show_what_is_left(
    history: tuple[Exposure, ...], to_go: dict[str, float]
) -> None:
    read = milestone_read(PULL_UP_5, history, {}, "kg")

    assert (read.reached, read.to_go) == (None, to_go)


def test_a_set_short_of_both_load_and_reps_shows_both_to_go() -> None:
    milestone = Milestone("bb_bench_press", Target("load_x_reps", load=120, reps=5))

    read = milestone_read(milestone, (an_exposure("2026-09-01", (110, 3, 9)),), {}, "kg")

    assert (read.reached, read.to_go) == (None, {"load": 10, "reps": 2})


@pytest.mark.parametrize(
    ("reps", "to_go"),
    [(5, {"load": 0.01}), (3, {"load": 0.01, "reps": 2})],
    ids=["at the reps", "short of the reps"],
)
def test_a_load_short_by_less_than_two_decimals_can_show_is_never_0_to_go(
    reps: int, to_go: dict[str, float]
) -> None:
    milestone = Milestone("bb_bench_press", Target("load_x_reps", load=100.004, reps=5))

    read = milestone_read(milestone, (an_exposure("2026-09-01", (100, reps, 9)),), {}, "kg")

    assert (read.reached, read.to_go) == (None, to_go)


def test_a_band_on_an_assistance_ladder_short_of_the_reps_is_measured_as_assistance() -> None:
    milestone = Milestone("pull_up", Target("load_x_reps", load=0, reps=10))
    history = (band_pull_ups("2026-09-01", 40), band_pull_ups("2026-09-08", 30))

    read = milestone_read(milestone, history, {}, "kg", LoadOrder(band_assists=True))

    assert (read.reached, read.to_go) == (None, {"load": 30, "reps": 2})


@pytest.mark.parametrize(
    "logged",
    [ExposureSet(0, "warm_up", None, 5, None), ExposureSet(0, "working", None, None, None, 30)],
    ids=["warm-up", "no reps"],
)
def test_a_load_for_reps_with_no_working_set_with_reps_is_not_computable(
    logged: ExposureSet,
) -> None:
    history = (Exposure("w-1", "pull_up", day("2026-09-01"), (logged,)),)

    read = milestone_read(PULL_UP_5, history, {}, "kg")

    assert (read.reached, read.to_go) == (None, None)
    assert read.reason == NotComputable("no_history", "no working set with reps logged")


def test_the_best_set_on_a_band_is_the_least_assistance_or_the_most_resistance() -> None:
    history = (band_pull_ups("2026-09-01", 40), band_pull_ups("2026-09-08", 30))

    assisted = best_set(history, "pull_up", LoadOrder(band_assists=True))
    resisted = best_set(history, "pull_up", LoadOrder(band_assists=False))

    assert assisted is not None and assisted.load == 30
    assert resisted is not None and resisted.load == 40


EVERY_TARGET_KIND = pytest.mark.parametrize(
    "target",
    [
        Target("load_x_reps", load=0, reps=1),
        Target("e1rm", 100),
        Target("bodyweight_multiple", 1.0),
    ],
    ids=lambda target: target.kind,
)
WEIGHED = {day("2026-09-10"): 80.0, day("2026-09-20"): 80.0}


@EVERY_TARGET_KIND
def test_a_milestone_with_nothing_logged_since_its_date_is_not_computable(target: Target) -> None:
    all_history = milestone_read(Milestone("bb_bench_press", target), HISTORY, WEIGHED, "kg")
    dated = milestone_read(
        Milestone("bb_bench_press", target, day("2026-09-23")), HISTORY, WEIGHED, "kg"
    )

    assert all_history.reached is not None
    assert (dated.reached, dated.to_go, dated.last) == (None, None, None)
    assert dated.reason == NotComputable("no_history", "no working set logged since 2026-09-23")


@EVERY_TARGET_KIND
def test_a_milestone_is_reached_by_an_exposure_on_the_day_it_counts_from(target: Target) -> None:
    read = milestone_read(
        Milestone("bb_bench_press", target, day("2026-09-22")), HISTORY, WEIGHED, "kg"
    )

    assert read.reached == day("2026-09-22")


@EVERY_TARGET_KIND
def test_a_warm_up_alone_since_the_date_is_nothing_logged(target: Target) -> None:
    warm_up = Exposure(
        "w-1", "bb_bench_press", day("2026-09-29"), (ExposureSet(0, "warm_up", None, 5, None),)
    )

    read = milestone_read(
        Milestone("bb_bench_press", target, day("2026-09-23")), (*HISTORY, warm_up), WEIGHED, "kg"
    )

    assert read.reason == NotComputable("no_history", "no working set logged since 2026-09-23")


def test_a_dated_e1rm_milestone_says_the_sets_since_its_date_give_no_e1rm() -> None:
    milestone = Milestone("bb_bench_press", Target("e1rm", 140), day("2026-09-23"))

    read = milestone_read(milestone, (*HISTORY, TWENTY_REPS), {}, "kg")

    assert read.reason == NotComputable(
        "no_e1rm", "no working set logged since 2026-09-23 gives an e1RM"
    )


def level(history: tuple[Exposure, ...], on: str, order: LoadOrder | None = None) -> object:
    found = lift_level(
        history, history[0].exercise_id, order or LoadOrder(band_assists=False), day(on)
    )
    sets = [None if s is None else (s.load, s.reps, str(s.date)) for s in (found.best, found.now)]
    return (*sets, found.below_best)


def test_the_current_level_is_the_best_set_of_the_last_42_days() -> None:
    history = (an_exposure("2026-01-30", (120, 5, 9)), *HISTORY)

    # 42 days up to 20 October start on 9 September.
    assert level(history, "2026-10-20") == (
        (120, 5, "2026-01-30"),
        (110, 5, "2026-09-22"),
        True,
    )
    assert level(HISTORY[:2], "2026-10-19") == (
        (105, 4, "2026-09-08"),
        (105, 4, "2026-09-08"),
        False,
    )
    assert level(HISTORY[:2], "2026-10-20") == ((105, 4, "2026-09-08"), None, False)


def test_the_best_set_repeated_later_is_the_same_level() -> None:
    history = (an_exposure("2026-01-30", (110, 5, 9)), *HISTORY)

    assert level(history, "2026-10-20") == (
        (110, 5, "2026-01-30"),
        (110, 5, "2026-09-22"),
        False,
    )


def test_less_assistance_is_the_better_level() -> None:
    history = (pull_ups("2026-01-30", 20, 5), pull_ups("2026-09-22", 30, 5))

    assert level(history, "2026-10-20") == ((20, 5, "2026-01-30"), (30, 5, "2026-09-22"), True)


def test_a_band_on_an_assistance_ladder_counts_less_band_as_the_better_level() -> None:
    history = (band_pull_ups("2026-01-30", 30), band_pull_ups("2026-09-22", 40))

    assisted = level(history, "2026-10-20", LoadOrder(band_assists=True))
    resisted = level(history, "2026-10-20", LoadOrder(band_assists=False))

    assert assisted == ((30, 8, "2026-01-30"), (40, 8, "2026-09-22"), True)
    assert resisted == ((40, 8, "2026-09-22"), (40, 8, "2026-09-22"), False)


def test_the_same_number_added_and_assisted_are_two_levels() -> None:
    added = an_exposure("2026-01-30", (20, 5, 8), exercise_id="pull_up")
    history = (added, pull_ups("2026-09-22", 20, 5))

    assert level(history, "2026-10-20") == ((20, 5, "2026-01-30"), (20, 5, "2026-09-22"), True)


def test_a_lift_never_logged_has_no_level() -> None:
    found = lift_level(HISTORY, "bb_deadlift", LoadOrder(band_assists=False), day("2026-10-20"))

    assert (found.best, found.now, found.below_best) == (None, None, False)
