"""Band loads against the bands a location lists (docs/spec/prescription.md, "Band loads")."""

import datetime
from typing import Any

import pytest
from support.exposures import Logged, an_exposure
from support.prescribe import a_line, a_rack, a_request, facts, working

from coach.core.exposure import Exposure
from coach.core.flag import Flag
from coach.core.load import Load
from coach.core.prescribe import prescribe
from coach.core.prescription import DecisionInForce, LinePrescription, PlanOverride, Step
from coach.core.program.form import Advance, ExerciseLadder, Line, Rung, SchemeRef
from coach.core.rack import Rack

BAND = "band_pull_up"
LISTED = {"band": a_rack(10, 20, 30, 40)}
UNLISTED: dict[str, Rack] = {}
EITHER = pytest.mark.parametrize("racks", [LISTED, UNLISTED], ids=["listed", "unlisted"])
PULL_APART = a_line(BAND, working(3, (10, 15)))
LINEAR = a_line(BAND, working(3, 5), scheme="linear")
LAST_WEEK = "2026-10-26"
DAYS_OFF_25 = "2026-10-08"
LIGHT = PlanOverride(
    "light_week",
    params={"set_cut_pct": 40, "load_cut_pct": 10},
    because="fatigue",
    text="An easier week.",
)


def logged(*sets: Logged, on: str = LAST_WEEK) -> Exposure:
    return an_exposure(on, *sets, exercise_id=BAND, mode="band", session_id="lower")


def derive(
    line: Line, *exposures: Exposure, racks: dict[str, Rack], **request: Any
) -> LinePrescription:
    built = a_request(
        line, exposures=exposures, racks=racks, exercises={BAND: facts("band", "band")}, **request
    )
    return prescribe(built).lines[0]


def load_of(line: LinePrescription) -> Load | None:
    return line.groups[0].load


def dose_of(line: LinePrescription) -> tuple[Load | None, int, float | None]:
    [group] = line.groups
    return group.load, group.count, group.rpe_cap


def flag_of(line: LinePrescription, code: str) -> Flag:
    return next(f for f in line.flags if f.code == code)


def pin(load: float) -> PlanOverride:
    return PlanOverride(
        "pin_load",
        "lower",
        BAND,
        params={"load": load},
        because="coach_judgement",
        text="The athlete asked for it.",
    )


def two_misses(load: float) -> tuple[Exposure, Exposure]:
    short = ((load, 5, 8), (load, 5, 8), (load, 4, 8))
    return logged(*short, on="2026-10-19"), logged(*short)


@pytest.mark.parametrize(
    ("racks", "load"), [(LISTED, 20), (UNLISTED, 30)], ids=["listed", "unlisted"]
)
def test_after_25_days_off_the_band_steps_down_the_list_or_holds(
    racks: dict[str, Rack], load: float
) -> None:
    line = derive(PULL_APART, logged(*[(30, 12, 8)] * 3, on=DAYS_OFF_25), racks=racks)

    assert dose_of(line) == (Load(load, "band"), 2, 8)


@pytest.mark.parametrize(
    ("racks", "load"), [(LISTED, 20), (UNLISTED, 30)], ids=["listed", "unlisted"]
)
def test_in_a_light_week_the_band_steps_down_the_list_or_holds(
    racks: dict[str, Rack], load: float
) -> None:
    line = derive(PULL_APART, logged(*[(30, 12, 8)] * 3), racks=racks, overrides=(LIGHT,))

    assert dose_of(line) == (Load(load, "band"), 2, 8)


def test_a_full_hit_steps_up_to_the_next_listed_band() -> None:
    line = derive(PULL_APART, logged(*[(30, 15, 8)] * 3), racks=LISTED)

    assert load_of(line) == Load(40, "band")
    assert line.steps[0] == Step("scheme", 30, 40, "hit")
    assert line.flags == ()


def test_a_full_hit_with_no_bands_listed_holds_the_band() -> None:
    line = derive(PULL_APART, logged(*[(30, 15, 8)] * 3), racks=UNLISTED)

    assert (load_of(line), line.change, line.flags) == (Load(30, "band"), "held", ())


def test_two_misses_on_linear_reset_to_the_listed_band_under_the_target() -> None:
    line = derive(LINEAR, *two_misses(30), racks=LISTED)

    assert load_of(line) == Load(20, "band")
    assert line.change == "reset 30 → 20"


def test_two_misses_on_linear_with_no_bands_listed_hold_the_band_and_report_no_reset() -> None:
    line = derive(LINEAR, *two_misses(30), racks=UNLISTED)

    assert (load_of(line), line.change) == (Load(30, "band"), "held")
    assert line.steps == ()


def test_the_lightest_listed_band_stays_under_every_cut() -> None:
    returned = derive(PULL_APART, logged(*[(10, 12, 8)] * 3, on=DAYS_OFF_25), racks=LISTED)
    light = derive(PULL_APART, logged(*[(10, 12, 8)] * 3), racks=LISTED, overrides=(LIGHT,))
    reset = derive(LINEAR, *two_misses(10), racks=LISTED)

    assert [load_of(line) for line in (returned, light, reset)] == [Load(10, "band")] * 3
    assert reset.change == "held"


STRICT = "pull_up"
RUNG_SETS = (working(3, 5),)


def an_exercise_ladder(*rungs: Rung, start_load: float | None = None) -> Line:
    scheme = SchemeRef("exercise_ladder", {}, ExerciseLadder(rungs, Advance(exposures=2)))
    return Line(rungs[0].exercise, rungs[0].sets, 120, scheme, start_load=start_load)


BAND_RUNG = an_exercise_ladder(Rung(BAND, RUNG_SETS), Rung(STRICT, RUNG_SETS), start_load=60)


@EITHER
def test_a_band_rung_keeps_its_band_after_25_days_off(racks: dict[str, Rack]) -> None:
    line = derive(BAND_RUNG, logged(*[(60, 5, 8)] * 3, on=DAYS_OFF_25), racks=racks)

    assert dose_of(line) == (Load(60, "band"), 2, 8)
    assert "offgrid_anchor_ignored" not in [f.code for f in line.flags]


@EITHER
def test_a_band_rung_keeps_its_band_in_a_light_week(racks: dict[str, Rack]) -> None:
    line = derive(BAND_RUNG, logged(*[(60, 5, 8)] * 3), racks=racks, overrides=(LIGHT,))

    assert dose_of(line) == (Load(60, "band"), 2, 8)


@EITHER
def test_a_layoff_steps_a_ladder_back_to_a_band_rung_at_its_own_band(
    racks: dict[str, Rack],
) -> None:
    standing = DecisionInForce(
        "d-0001",
        "ladder_rung",
        session_id="lower",
        exercise_id=BAND,
        params={"rung": 2},
        on=datetime.date(2026, 10, 1),
    )
    strict = an_exposure(
        DAYS_OFF_25, *[(None, 5, 8)] * 3, exercise_id=STRICT, mode="bodyweight", session_id="lower"
    )

    line = derive(BAND_RUNG, strict, racks=racks, decisions=(standing,))

    assert (line.exercise_id, dose_of(line)) == (BAND, (Load(60, "band"), 2, 8))


def test_a_logged_load_off_the_list_anchors_on_the_band_below_it() -> None:
    line = derive(PULL_APART, logged(*[(35, 12, 8)] * 3), racks=LISTED)

    assert load_of(line) == Load(30, "band")
    assert flag_of(line, "offgrid_anchor_ignored").params["anchor_used"] == 30


def test_a_pin_off_the_list_is_off_grid_and_names_the_bands_beside_it() -> None:
    line = derive(PULL_APART, logged(*[(30, 12, 8)] * 3), racks=LISTED, overrides=(pin(35),))

    assert flag_of(line, "load_off_grid").params["nearest_grid_loads"] == [30, 40]


def test_effort_well_under_target_on_a_listed_band_raises_no_load_too_light() -> None:
    line = derive(PULL_APART, logged(*[(30, 12, 6)] * 3), racks=LISTED)

    assert line.flags == ()


@EITHER
@pytest.mark.parametrize(("on", "rung"), [(LAST_WEEK, 35), (DAYS_OFF_25, 60)])
def test_an_assistance_ladder_moves_by_its_rungs_whatever_the_list(
    racks: dict[str, Rack], on: str, rung: float
) -> None:
    ladder = a_line(BAND, working(3, 5), scheme="assistance_ladder", rungs=[60, 45, 35])

    line = derive(ladder, logged(*[(35, 4, 8)] * 3, on=on), racks=racks)

    assert load_of(line) == Load(rung, "band")
    assert "offgrid_anchor_ignored" not in [f.code for f in line.flags]
