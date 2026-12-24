from itertools import pairwise, product

import pytest
from support.prescribe import HOME_RACKS

from coach.core.config import IncrementImplement, RackImplement
from coach.core.load import Load
from coach.core.rack import ListedRack, Position, Rack, RackRow, grid_rack, warm_up_ladder
from coach.core.warm_up import warm_up_loads

BARBELL = HOME_RACKS["barbell"]
BAR_18 = {
    18: (),
    38: (10,),
    58: (10, 10),
    63: (22.5,),
    83: (22.5, 10),
    103: (22.5, 10, 10),
}


def a_row(load: float, *per_side: float) -> RackRow:
    return RackRow(load, (Position("left", per_side), Position("right", per_side)))


def ladder(rack: Rack, working: float, *targets: float) -> list[float]:
    return [warm_up.load for warm_up in warm_up_ladder(rack, targets, working)]


def bar_18() -> ListedRack:
    return ListedRack(tuple(a_row(load, *plates) for load, plates in BAR_18.items()))


def test_warm_ups_only_add_plates_on_the_way_to_the_first_working_set() -> None:
    assert ladder(bar_18(), 103, 51.5, 77.25) == [63, 83]


def test_the_first_of_several_warm_ups_stays_under_65_percent_of_a_light_working_load() -> None:
    assert ladder(bar_18(), 83, 41.5, 62.25) == [38, 63]


def test_when_a_plate_must_come_off_the_fewest_do_and_the_loads_stay_near_the_targets() -> None:
    assert ladder(BARBELL, 135, 67.5, 101.25) == [70, 100]


def test_a_single_warm_up_may_go_over_its_target_to_keep_its_plates_on() -> None:
    rack = ListedRack((a_row(60, 10, 10), a_row(80, 25, 5), a_row(100, 25, 5, 10)))

    assert ladder(rack, 100, 60) == [80]


def test_a_single_warm_up_never_goes_over_85_percent_of_the_working_load() -> None:
    rack = ListedRack((a_row(60, 10, 10), a_row(90, 25, 10), a_row(100, 25, 10, 5)))

    assert ladder(rack, 100, 60) == [60]


def test_the_empty_bar_is_not_a_warm_up_just_because_it_is_quick() -> None:
    rack = ListedRack((a_row(20), a_row(30, 5), a_row(45, 10, 2.5)))

    assert ladder(rack, 45, 27) == [30]


def test_loads_equally_close_to_the_target_go_lighter() -> None:
    rack = ListedRack((a_row(55, 17.5), a_row(65, 22.5), a_row(100, 22.5, 17.5)))

    assert ladder(rack, 100, 60) == [55]


def test_with_no_row_in_its_limits_a_warm_up_takes_the_row_below_its_target() -> None:
    rack = ListedRack((a_row(20), a_row(90, 25, 10), a_row(100, 25, 10, 5)))

    assert ladder(rack, 100, 60) == [20]


def test_a_warm_up_below_the_bare_implement_is_the_bare_implement() -> None:
    rack = ListedRack((a_row(20), a_row(70, 25)))

    assert ladder(rack, 20, 12) == [20]


@pytest.mark.parametrize("count", [1, 2, 3])
def test_no_plate_comes_off_wherever_a_sequence_inside_the_limits_allows_it(count: int) -> None:
    ramp = {1: (0.6,), 2: (0.5, 0.75), 3: (0.4, 0.6, 0.8)}[count]
    tops = {1: (0.85,), 2: (0.65, 0.85), 3: (0.65, 0.85, 0.85)}[count]
    allowing = 0
    for working in BARBELL.rows_within(0, 200):
        targets = [working.load * share for share in ramp]
        limits = [
            BARBELL.rows_within(target * 0.9, working.load * top)
            for target, top in zip(targets, tops, strict=True)
        ]
        if not all(limits):
            continue
        if not any(only_adds_plates((*rows, working)) for rows in product(*limits)):
            continue
        allowing += 1
        chosen = warm_up_ladder(BARBELL, targets, working.load)
        assert only_adds_plates((*chosen, working))
        assert all(row in rows for row, rows in zip(chosen, limits, strict=True))
    assert allowing > 5


def only_adds_plates(rows: tuple[RackRow, ...]) -> bool:
    sides = [sorted(row.positions[0].plates) if row.positions else [] for row in rows]
    return all(
        earlier.load <= later.load and all(before.count(p) <= after.count(p) for p in before)
        for (earlier, later), (before, after) in zip(pairwise(rows), pairwise(sides), strict=True)
    )


@pytest.mark.parametrize("count", [2, 3, 4, 8])
def test_warm_up_loads_never_go_down(count: int) -> None:
    for working in BARBELL.rows_within(0, 200):
        _, loads = warm_up_loads(Load(working.load, "total"), count, BARBELL)
        amounts = [load.amount for load in loads]
        assert amounts == sorted(amounts)
        assert amounts[-1] <= working.load


def test_on_an_increment_grid_a_warm_up_takes_the_row_no_heavier_than_its_target() -> None:
    rack = grid_rack(IncrementImplement(increment=2.5, base=20))

    assert ladder(rack, 125, 62.5, 93.75) == [62.5, 92.5]


def test_on_a_listed_grid_a_warm_up_takes_the_row_no_heavier_than_its_target() -> None:
    rack = grid_rack(RackImplement((20, 40, 55, 100)))

    assert ladder(rack, 100, 40, 60, 80) == [40, 55, 55]
    assert ladder(rack, 20, 12) == [20]


def test_a_listed_grid_that_repeats_the_working_load_still_warms_up() -> None:
    rack = grid_rack(RackImplement((20, 40, 40, 55)))

    _, loads = warm_up_loads(Load(40, "total"), 2, rack)

    assert [load.amount for load in loads] == [20, 20]


def test_a_grid_whose_increment_is_finer_than_the_rack_precision_still_warms_up() -> None:
    rack = grid_rack(IncrementImplement(increment=0.45359237))

    _, loads = warm_up_loads(Load(40.823313, "total"), 2, rack)

    assert [load.amount for load in loads] == [20.411657, 30.390689]
