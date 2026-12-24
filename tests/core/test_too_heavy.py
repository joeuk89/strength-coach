from typing import Any

import pytest
from support.exposures import an_exposure
from support.prescribe import a_line, a_rack, a_request, warm_up, working

from coach.core.exposure import Exposure
from coach.core.flag import Flag
from coach.core.prescribe import prescribe
from coach.core.prescription import (
    DecisionInForce,
    LinePrescription,
    NiggleConstraint,
    PlanOverride,
)

BENCH = a_line(
    "bb_bench_press",
    warm_up(5),
    working(1, 5, 8),
    working(4, 6, None),
    scheme="top_backoff",
    pct_of_top=90,
)
RACK = a_rack(*[100 + 2.5 * i for i in range(40)])


def home(on: str, load: float, reps: int, rpe: float | None, **match: Any) -> Exposure:
    return an_exposure(on, (load, reps, rpe), *[(110, 6, 7)] * 4, session_id="lower", **match)


def gym(on: str, load: float, reps: int, rpe: float) -> Exposure:
    return an_exposure(on, (load, reps, rpe), workout_id=f"g-{on}", session_id="pt-chest")


GYM = gym("2026-10-13", 140, 5, 7)


def derive(*exposures: Exposure, rack: Any = RACK, **request: Any) -> LinePrescription:
    built = a_request(BENCH, exposures=exposures, racks={"barbell": rack}, **request)
    return prescribe(built).lines[0]


def top(line: LinePrescription) -> float | None:
    load = next(g.load for g in line.groups if g.type == "working")
    return None if load is None else load.amount


def flag(line: LinePrescription, code: str = "load_too_heavy") -> Flag | None:
    return next((f for f in line.flags if f.code == code), None)


def suggested(line: LinePrescription) -> object:
    warning = flag(line)
    assert warning is not None
    return warning.params["suggested_load"]


def pin(load: float) -> PlanOverride:
    return PlanOverride("pin_load", "lower", "bb_bench_press", params={"load": load})


def test_a_top_set_failed_at_home_holds_against_a_good_gym_day_and_suggests_a_lower_load() -> None:
    # 140 × (1 + 5/30) = 163.33; five at RPE 8 is 132.43, down to 130
    line = derive(GYM, home("2026-10-19", 140, 2, 10), home("2026-10-26", 140, 5, 10))

    assert top(line) == 140
    assert line.change == "held"
    warning = flag(line)
    assert warning is not None
    assert warning.key == "load_too_heavy@line:2026-11-02/lower/bb_bench_press"
    assert warning.severity == "warning"
    assert dict(warning.params) == {
        "exposure": "exposure:w-2026-10-26/bb_bench_press",
        "logged_set": {"load": 140, "reps": 5, "rpe": 10},
        "authored_reps": 5,
        "authored_rpe": 8,
        "rpe_gap": 2.0,
        "suggested_load": 130,
    }


@pytest.mark.parametrize(("rpe", "raised"), [(9, False), (9.5, True)])
def test_the_warning_raises_from_one_and_a_half_rpe_over(rpe: float, raised: bool) -> None:
    line = derive(home("2026-10-26", 140, 5, rpe))

    assert (flag(line) is not None) == raised


def test_a_top_set_short_of_its_reps_with_no_rpe_is_read_as_rpe_10() -> None:
    # 140 × (1 + 3/30) = 154; five at RPE 8 is 124.86, down to 122.5
    line = derive(home("2026-10-26", 140, 3, None))

    warning = flag(line)
    assert warning is not None
    assert warning.params["logged_set"] == {"load": 140, "reps": 3, "rpe": None}
    assert (warning.params["rpe_gap"], warning.params["suggested_load"]) == (2.0, 122.5)


def test_a_full_top_set_with_no_rpe_raises_nothing() -> None:
    assert flag(derive(home("2026-10-26", 140, 5, None))) is None


def test_hard_back_offs_under_a_clean_top_set_raise_nothing() -> None:
    hard = an_exposure("2026-10-26", (140, 5, 8), *[(125, 4, 10)] * 4, session_id="lower")

    assert flag(derive(hard)) is None


def test_the_suggestion_is_a_row_under_the_logged_load_when_the_set_models_no_lower() -> None:
    # Four at RPE 7 is five at RPE 8, so the set alone models 140
    assert suggested(derive(home("2026-10-26", 140, 4, 7))) == 137.5


def test_with_no_lower_row_the_suggestion_is_the_bottom_row() -> None:
    line = derive(home("2026-10-26", 140, 5, 10), rack=a_rack(140, 150))

    assert (top(line), suggested(line)) == (140, 140)


def test_the_suggestion_stays_under_a_safety_ceiling() -> None:
    ceiling = DecisionInForce(
        "d-0001", "safety_ceiling", exercise_id="bb_bench_press", params={"load": 121}
    )

    line = derive(home("2026-10-26", 140, 5, 10), decisions=(ceiling,))

    assert (top(line), suggested(line)) == (120, 120)


def test_the_same_load_done_cleanly_in_the_session_clears_the_warning_and_may_step_up() -> None:
    line = derive(GYM, home("2026-10-19", 140, 5, 10), home("2026-10-26", 140, 5, 8))

    assert flag(line) is None
    assert top(line) == 142.5


def test_a_clean_gym_day_does_not_clear_the_home_warning() -> None:
    line = derive(home("2026-10-26", 140, 5, 10), gym("2026-10-29", 145, 5, 7))

    assert flag(line) is not None
    assert top(line) == 140


def test_a_pin_at_the_suggested_load_raises_only_the_one_warning() -> None:
    line = derive(GYM, home("2026-10-26", 140, 5, 10), overrides=(pin(130),))

    assert top(line) == 130
    assert [f.code for f in line.flags] == ["load_too_heavy"]


def test_a_lower_load_done_cleanly_climbs_back_one_row_at_a_time_to_the_failed_load() -> None:
    failed = home("2026-10-05", 140, 5, 10)
    first = derive(GYM, failed, home("2026-10-26", 130, 5, 8))
    last = derive(GYM, failed, home("2026-10-19", 135, 5, 8), home("2026-10-26", 137.5, 5, 8))

    assert (top(first), top(last)) == (132.5, 140)
    assert flag(first) is None
    assert first.steps[0].cause == (
        "load_unproven, e1rm 177.33 from exposure:g-2026-10-13/bb_bench_press, model 143.78"
    )


def test_an_easier_day_after_the_climb_back_does_not_lower_the_load() -> None:
    line = derive(
        GYM,
        home("2026-10-05", 140, 5, 10),
        home("2026-10-19", 135, 5, 8),
        home("2026-10-26", 125, 5, 8),
    )

    assert top(line) == 137.5


def test_a_gym_e1rm_does_not_call_the_line_too_light_while_the_failed_load_is_unproven() -> None:
    strong = gym("2026-10-13", 170, 5, 8)

    held = derive(strong, home("2026-10-26", 140, 5, 10))
    climbing = derive(strong, home("2026-10-19", 140, 5, 10), home("2026-10-26", 130, 5, 8))

    assert [f.code for f in held.flags] == ["load_too_heavy"]
    assert climbing.flags == ()


def test_a_lower_load_logged_easy_suggests_no_more_than_the_failed_load() -> None:
    line = derive(
        gym("2026-10-13", 170, 5, 8),
        home("2026-10-19", 140, 5, 10),
        home("2026-10-26", 130, 5, 6),
    )

    light = flag(line, "load_too_light")
    assert light is not None
    assert light.params["suggested_load"] == 140


def test_a_light_week_neither_raises_nor_clears_the_warning() -> None:
    light = {"light_week": True}

    raised = derive(home("2026-10-19", 140, 5, 8), home("2026-10-26", 140, 5, 10, **light))
    standing = derive(home("2026-10-19", 140, 5, 10), home("2026-10-26", 140, 5, 8, **light))

    assert flag(raised) is None
    assert flag(standing) is not None


RETURNED = {"return_band_lines": frozenset({"bb_bench_press"})}


def test_a_return_week_exposure_raises_no_warning() -> None:
    line = derive(home("2026-10-12", 140, 5, 8), home("2026-10-26", 132.5, 5, 10, **RETURNED))

    assert flag(line) is None


def test_a_line_a_return_band_cuts_raises_no_warning() -> None:
    line = derive(home("2026-10-12", 140, 5, 10))

    assert "cut" in {step.step for step in line.steps}
    assert flag(line) is None


def test_after_a_return_week_the_load_goes_no_higher_than_the_failed_load() -> None:
    line = derive(
        gym("2026-10-06", 170, 5, 8),
        home("2026-10-07", 140, 5, 10),
        home("2026-10-28", 132.5, 5, 7, **RETURNED),
    )

    assert top(line) == 140
    assert suggested(line) == 130


def test_after_a_return_week_a_load_at_or_under_the_suggestion_raises_no_warning() -> None:
    line = derive(home("2026-10-07", 140, 5, 10), home("2026-10-28", 120, 5, 8, **RETURNED))

    assert (top(line), flag(line)) == (130, None)


def test_a_niggle_cap_still_lowers_a_held_load() -> None:
    cap = NiggleConstraint("n-0001", "load_cap", exercise_id="bb_bench_press", value=120)

    line = derive(home("2026-10-26", 140, 5, 10), niggle_constraints=(cap,))

    assert top(line) == 120
    assert flag(line) is not None


def test_a_logged_load_off_the_rack_is_proven_by_the_row_under_it() -> None:
    held = derive(GYM, home("2026-10-26", 141, 5, 10))
    proven = derive(GYM, home("2026-10-19", 141, 5, 10), home("2026-10-26", 140, 5, 8))

    assert (top(held), top(proven)) == (140, 142.5)


def blank(on: str, reps: int, rpe: float | None) -> Exposure:
    return an_exposure(on, (0, reps, rpe), *[(0, 6, 7)] * 4, session_id="lower")


@pytest.mark.parametrize(("reps", "rpe"), [(5, 10), (3, None)])
def test_a_hard_exposure_logged_at_zero_load_is_no_failed_top_set(
    reps: int, rpe: float | None
) -> None:
    line = derive(home("2026-10-19", 140, 5, 8), blank("2026-10-26", reps, rpe))

    assert (top(line), flag(line)) == (140, None)


def test_an_exposure_logged_at_zero_load_leaves_an_earlier_warning_standing() -> None:
    line = derive(home("2026-10-19", 140, 5, 10), blank("2026-10-26", 5, 10))

    warning = flag(line)
    assert warning is not None
    assert warning.params["exposure"] == "exposure:w-2026-10-19/bb_bench_press"
    assert (top(line), suggested(line)) == (140, 130)
