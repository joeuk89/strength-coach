"""Band loads (docs/spec/prescription.md, "Band loads"): assistance on an `assistance_ladder`,
resistance on every other scheme."""

import datetime
from typing import Any

import pytest
from support.exposures import Logged, an_exposure
from support.prescribe import a_line, a_request, facts, working

from coach.core.e1rm import e1rm, set_e1rm
from coach.core.exposure import Exposure, LibraryEntry, LoggedWorkout, resolve
from coach.core.flag import Flag
from coach.core.load import Load, LoadMode
from coach.core.log import StoredSet
from coach.core.prescribe import prescribe
from coach.core.prescription import (
    DecisionInForce,
    LinePrescription,
    NiggleConstraint,
    PlanOverride,
    Step,
)
from coach.core.program.form import Line

BAND = "band_pull_up"
BANDS = {BAND: facts("band", "band")}
LADDER = a_line(BAND, working(3, 5), scheme="assistance_ladder", rungs=[60, 40, 30])
PULL_APART = a_line(BAND, working(3, (10, 15)))


def logged(*sets: Logged, on: str = "2026-10-26", mode: LoadMode = "band") -> Exposure:
    return an_exposure(on, *sets, exercise_id=BAND, mode=mode, session_id="lower")


def derive(line: Line, *exposures: Exposure, **request: Any) -> LinePrescription:
    return prescribe(a_request(line, exposures=exposures, exercises=BANDS, **request)).lines[0]


def load_of(line: LinePrescription) -> Load | None:
    return line.groups[0].load


def codes(line: LinePrescription) -> list[str]:
    return [flag.code for flag in line.flags]


def flag_of(line: LinePrescription, code: str) -> Flag:
    return next(f for f in line.flags if f.code == code)


def pin(load: float, exercise: str = BAND) -> PlanOverride:
    return PlanOverride(
        "pin_load",
        "lower",
        exercise,
        params={"load": load},
        because="coach_judgement",
        text="The athlete asked for it.",
    )


def read(mode: LoadMode, kg: float) -> Exposure:
    stored = StoredSet(0, "T1", None, "working", kg, 5, None, None, 8, None)
    workout = LoggedWorkout("w1", datetime.date(2026, 10, 26), (stored,), None)
    [exposure] = resolve([workout], {"T1": LibraryEntry(BAND, mode)}, [], "lb")
    return exposure


def test_a_logged_band_weight_reads_back_as_a_load_in_band_mode() -> None:
    assert read("band", 27.2155).sets[0].load == Load(60, "band")


@pytest.mark.parametrize("mode", ["bodyweight", "duration", "distance"])
def test_a_weight_logged_on_an_unloaded_mode_reads_back_as_no_load(mode: LoadMode) -> None:
    assert read(mode, 27.2155).sets[0].load is None


def test_with_no_exposure_a_band_ladder_opens_on_its_first_rung_in_band_mode() -> None:
    assert load_of(derive(LADDER)) == Load(60, "band")


def test_a_hit_on_a_band_ladder_climbs_to_the_next_lighter_band() -> None:
    line = derive(LADDER, logged(*[(60, 5, 8)] * 3))

    assert load_of(line) == Load(40, "band")
    assert line.steps[0] == Step("scheme", 60, 40, "hit")
    assert line.flags == ()


def test_a_short_set_holds_the_band() -> None:
    line = derive(LADDER, logged((60, 5, 8), (60, 5, 8), (60, 4, 8)))

    assert (load_of(line), line.change) == (Load(60, "band"), "held")


def test_a_band_ladder_stands_on_the_least_assistance_logged() -> None:
    line = derive(LADDER, logged((40, 5, 8), (60, 5, 8), (60, 5, 8)))

    assert load_of(line) == Load(40, "band")


def test_a_band_between_rungs_stands_on_the_rung_with_more_assistance() -> None:
    line = derive(LADDER, logged((35, 4, 8), (35, 4, 8), (35, 4, 8)))

    assert load_of(line) == Load(40, "band")
    assert flag_of(line, "offgrid_anchor_ignored").params["anchor_used"] == 40


def test_a_pin_on_a_logged_band_ladder_sets_the_load() -> None:
    line = derive(LADDER, logged((60, 5, 8), (60, 5, 8), (60, 4, 8)), overrides=(pin(40),))

    assert load_of(line) == Load(40, "band")
    assert codes(line) == []


def test_a_pin_sets_the_load_where_the_last_band_exposure_logged_no_weight() -> None:
    line = derive(LADDER, logged(*[(None, 5, 8)] * 3), overrides=(pin(40),))

    assert load_of(line) == Load(40, "band")
    assert line.change == "3×5 @8: 40"
    assert codes(line) == []


@pytest.mark.parametrize(("on", "rung"), [("2026-10-14", 40), ("2026-10-05", 60)])
def test_a_return_band_steps_a_band_ladder_back_towards_more_assistance(
    on: str, rung: float
) -> None:
    line = derive(LADDER, logged(*[(30, 5, 8)] * 3, on=on))

    assert load_of(line) == Load(rung, "band")


def test_a_return_band_cuts_a_band_ladder_from_the_anchor_not_from_the_climb() -> None:
    line = derive(LADDER, logged(*[(40, 5, 8)] * 3, on="2026-10-14"))

    assert load_of(line) == Load(60, "band")


def test_a_pin_with_less_assistance_than_the_return_band_is_refused() -> None:
    line = derive(LADDER, logged(*[(40, 5, 8)] * 3, on="2026-10-14"), overrides=(pin(30),))

    assert load_of(line) == Load(60, "band")
    assert flag_of(line, "return_band_disagrees").params["load"] == 60


def test_a_light_week_never_cuts_the_assistance_of_a_band_ladder() -> None:
    light = PlanOverride(
        "light_week", params={"load_cut_pct": 10}, because="fatigue", text="An easier week."
    )

    line = derive(LADDER, logged((60, 5, 8), (60, 5, 8), (60, 4, 8)), overrides=(light,))

    assert load_of(line) == Load(60, "band")


def test_a_load_cap_on_a_band_ladder_is_a_floor_on_assistance() -> None:
    cap = NiggleConstraint("n-0001", "load_cap", exercise_id=BAND, value=60)

    line = derive(LADDER, logged(*[(60, 5, 8)] * 3), niggle_constraints=(cap,))

    assert load_of(line) == Load(60, "band")


def test_a_safety_ceiling_on_a_band_ladder_is_a_floor_on_assistance() -> None:
    ceiling = DecisionInForce("d-0001", "safety_ceiling", exercise_id=BAND, params={"load": 60})

    line = derive(LADDER, logged(*[(60, 5, 8)] * 3), decisions=(ceiling,))

    assert load_of(line) == Load(60, "band")


def test_an_rpe_cap_holds_a_band_ladder_at_the_assistance_last_used() -> None:
    cap = NiggleConstraint("n-0001", "rpe_cap", exercise_id=BAND, value=7)

    line = derive(LADDER, logged(*[(60, 5, 8)] * 3), niggle_constraints=(cap,))

    assert load_of(line) == Load(60, "band")
    assert flag_of(line, "rpe_ceiling_unchecked").params["clipped_load"] == 60


def three_weeks(*loads: float, rpe: float | None = 8) -> list[Exposure]:
    days = ("2026-10-12", "2026-10-19", "2026-10-26")
    return [logged(*[(x, 4, rpe)] * 3, on=on) for on, x in zip(days, loads, strict=True)]


def test_three_exposures_on_one_band_rung_stall_and_a_lighter_band_is_a_gain() -> None:
    assert "stall_streak" in codes(derive(LADDER, *three_weeks(60, 60, 60)))
    assert "stall_streak" not in codes(derive(LADDER, *three_weeks(60, 60, 40)))


def test_a_band_held_three_weeks_with_no_effort_reading_is_flagged() -> None:
    line = derive(LADDER, *three_weeks(40, 40, 40, rpe=None))

    assert flag_of(line, "held_without_effort").params["load"] == 40


def test_off_a_ladder_the_heaviest_band_logged_is_the_load() -> None:
    line = derive(PULL_APART, logged((20, 12, 8), (30, 12, 8), (20, 12, 8)))

    assert load_of(line) == Load(30, "band")


def test_off_a_ladder_a_load_cap_is_a_ceiling_on_the_band() -> None:
    cap = NiggleConstraint("n-0001", "load_cap", exercise_id=BAND, value=20)

    line = derive(PULL_APART, logged(*[(30, 12, 8)] * 3), niggle_constraints=(cap,))

    assert load_of(line) == Load(20, "band")


def test_a_band_load_gives_no_e1rm() -> None:
    exposure = logged((60, 5, 8))

    assert set_e1rm(exposure.sets[0]) is None
    assert e1rm([exposure], BAND, datetime.date(2026, 11, 2)) is None


BODYWEIGHT = a_line("pull_up", working(3, 5))


def bodyweight_logged() -> Exposure:
    return an_exposure(
        "2026-10-26",
        *[(None, 5, 8)] * 3,
        exercise_id="pull_up",
        mode="bodyweight",
        session_id="lower",
    )


@pytest.mark.parametrize("exposures", [(), (bodyweight_logged(),)], ids=["opening", "logged"])
def test_a_pin_on_a_line_that_bears_no_load_warns_and_names_the_pinned_load(
    exposures: tuple[Exposure, ...],
) -> None:
    line = derive(BODYWEIGHT, *exposures, overrides=(pin(40, "pull_up"),))

    flag = flag_of(line, "pin_load_no_effect")
    assert load_of(line) is None
    assert (flag.severity, dict(flag.params)) == (
        "warning",
        {"load": 40, "load_mode": "bodyweight"},
    )
    assert flag.message == "the pinned 40 has no effect: pull_up is bodyweight and bears no load"
