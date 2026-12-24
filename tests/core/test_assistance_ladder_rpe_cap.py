"""An RPE cap under the effort logged on an `assistance_ladder` rung (docs/spec/prescription.md,
"RPE ceilings")."""

import datetime
from typing import Any

import pytest
from support.exposures import Logged, an_exposure
from support.prescribe import a_line, a_request, facts, working

from coach.core.exposure import Exposure
from coach.core.flag import Flag
from coach.core.load import Load, LoadMode
from coach.core.prescribe import prescribe
from coach.core.prescription import (
    LinePrescription,
    NiggleConstraint,
    PlanOverride,
    StatusSpan,
    Step,
)
from coach.core.program.form import (
    Advance,
    ExerciseLadder,
    Line,
    Rung,
    SchemeRef,
    SetGroup,
)

BAND = "band_pull_up"
MACHINE = "assisted_pull_up"
EXERCISES = {BAND: facts("band", "band"), MACHINE: facts("assisted", "machine")}
TOP, BACK_OFFS = working(1, (3, 5), 9), working(3, (5, 8), 8)


def a_ladder(*sets: SetGroup, exercise: str = BAND) -> Line:
    return a_line(
        exercise,
        *(sets or (TOP, BACK_OFFS)),
        scheme="assistance_ladder",
        rungs=[60, 50, 40, 30, 20, 10],
        back_off_rungs=4,
    )


def logged(
    *sets: Logged,
    on: str = "2026-10-26",
    exercise: str = BAND,
    mode: LoadMode = "band",
    light_week: bool = False,
) -> Exposure:
    return an_exposure(
        on, *sets, exercise_id=exercise, mode=mode, session_id="lower", light_week=light_week
    )


def derive(line: Line, *exposures: Exposure, **request: Any) -> LinePrescription:
    return prescribe(a_request(line, exposures=exposures, exercises=EXERCISES, **request)).lines[0]


def loads(line: LinePrescription) -> list[float | None]:
    return [None if g.load is None else g.load.amount for g in line.groups]


def codes(line: LinePrescription) -> list[str]:
    return [flag.code for flag in line.flags]


def flag_of(line: LinePrescription, code: str) -> Flag:
    return next(f for f in line.flags if f.code == code)


def light_week(rpe_cap: float) -> PlanOverride:
    params = {"set_cut_pct": 40, "load_cut_pct": 10, "rpe_cap": rpe_cap}
    return PlanOverride("light_week", params=params, because="fatigue", text="An easier week.")


def niggle(rpe_cap: float) -> NiggleConstraint:
    return NiggleConstraint("n-0001", "rpe_cap", exercise_id=BAND, value=rpe_cap)


def pin(load: float) -> PlanOverride:
    return PlanOverride(
        "pin_load", "lower", BAND, params={"load": load}, because="coach_judgement", text="Asked."
    )


ILL = StatusSpan("ill", datetime.date(2026, 10, 28), datetime.date(2026, 10, 30))
HARD_ON_20 = logged((20, 4, 9.5), (60, 8, 8), (60, 8, 8), (60, 8, 8))


@pytest.mark.parametrize(("cap", "rung"), [(7, 50), (8, 40)])
def test_a_light_weeks_cap_steps_back_a_rung_for_each_rpe_point_over_rounded_up(
    cap: float, rung: float
) -> None:
    line = derive(a_ladder(), HARD_ON_20, overrides=(light_week(cap),))

    assert loads(line) == [rung, 60]
    assert Step("rpe_ceiling", 20, rung, "light_week") in line.steps
    assert codes(line) == []


def test_an_assisted_machine_steps_back_the_same_way() -> None:
    line = derive(
        a_ladder(exercise=MACHINE),
        logged((20, 4, 9.5), exercise=MACHINE, mode="assisted"),
        overrides=(light_week(7),),
    )

    assert [g.load for g in line.groups] == [Load(50, "assisted"), Load(60, "assisted")]


@pytest.mark.parametrize(("reps", "rpe"), [(4, 7), (5, 7), (4, 8)], ids=["under", "hit", "at"])
def test_an_effort_at_or_under_the_cap_keeps_the_rung_and_raises_nothing(
    reps: int, rpe: float
) -> None:
    line = derive(a_ladder(), logged((20, reps, rpe)), overrides=(light_week(8),))

    assert loads(line) == [20, 60]
    assert "rpe_ceiling_unchecked" not in codes(line)


def test_with_no_logged_rpe_the_rung_holds_and_the_cap_is_unchecked() -> None:
    line = derive(a_ladder(), logged((20, 4, None), (60, 8, 9.5)), overrides=(light_week(7),))

    assert loads(line) == [20, 60]
    assert dict(flag_of(line, "rpe_ceiling_unchecked").params) == {
        "cap": 7,
        "clipped_load": 20,
        "anchor_exposure": "exposure:w-2026-10-26/band_pull_up",
    }


def test_the_first_rung_is_as_easy_as_a_cap_makes_it_and_the_rungs_still_owed_are_flagged() -> None:
    line = derive(a_ladder(), logged((50, 4, 9.5)), overrides=(light_week(7),))

    assert loads(line) == [60, 60]
    flag = flag_of(line, "rpe_ceiling_unchecked")
    assert (flag.params["cap"], flag.params["clipped_load"]) == (7, 60)
    assert flag.message == (
        "RPE 9.5 logged at 50 is over the RPE 7 cap by more than the first rung, 60, makes up; "
        "the load is held at 60"
    )


def test_a_cap_met_exactly_on_the_first_rung_raises_nothing() -> None:
    line = derive(a_ladder(), logged((50, 4, 9)), overrides=(light_week(8),))

    assert (loads(line), codes(line)) == ([60, 60], [])


def test_a_niggle_cap_steps_back_and_names_the_niggle() -> None:
    line = derive(a_ladder(), HARD_ON_20, niggle_constraints=(niggle(7),))

    assert loads(line) == [50, 60]
    assert Step("rpe_ceiling", 20, 50, "niggle:n-0001") in line.steps


def test_an_illness_cap_steps_back_and_names_the_illness() -> None:
    line = derive(a_ladder(), HARD_ON_20, status_spans=(ILL,))

    assert loads(line) == [50, 60]
    cause = "illness until this lift is trained once"
    assert Step("rpe_ceiling", 20, 50, cause) in line.steps


def test_the_strictest_of_two_caps_decides_the_rung() -> None:
    line = derive(
        a_ladder(), HARD_ON_20, overrides=(light_week(8),), niggle_constraints=(niggle(7),)
    )

    assert loads(line) == [50, 60]


def test_the_cap_reads_the_highest_rpe_of_the_top_group_from_the_rung_it_was_logged_on() -> None:
    line = a_ladder(working(2, (3, 5), 9), BACK_OFFS)

    eased = derive(line, logged((20, 4, 8), (30, 4, 9), (60, 8, 10)), overrides=(light_week(8),))

    assert loads(eased) == [40, 60]


def test_a_restated_shape_still_reads_the_top_group_the_version_authored() -> None:
    restated = PlanOverride("restate_sets", "lower", BAND, params={"sets": (working(3, 5, 9),)})

    line = derive(a_ladder(), logged((20, 4, 8), (60, 8, 10)), overrides=(light_week(8), restated))

    assert loads(line) == [20]


def test_a_hit_over_the_cap_steps_back_from_the_logged_rung_not_the_climb() -> None:
    line = derive(a_ladder(), logged((20, 5, 9)), overrides=(light_week(8),))

    assert loads(line) == [30, 60]
    assert Step("rpe_ceiling", 10, 30, "light_week") in line.steps


@pytest.mark.parametrize(("on", "rung"), [("2026-10-14", 30), ("2026-10-05", 40)])
def test_a_return_band_alone_steps_back_only_its_own_rungs(on: str, rung: float) -> None:
    line = derive(a_ladder(), logged((20, 4, 9.5), on=on))

    assert loads(line)[0] == rung
    assert codes(line) == []


def test_a_return_band_from_the_first_rung_flags_the_cap_it_cannot_meet() -> None:
    line = derive(a_ladder(), logged((60, 4, 9.5), on="2026-10-14"))

    assert loads(line)[0] == 60
    assert codes(line) == ["rpe_ceiling_unchecked"]


@pytest.mark.parametrize(("cap", "rung"), [(7, 50), (9, 30)])
def test_the_easier_rung_wins_between_a_return_band_and_another_cap(
    cap: float, rung: float
) -> None:
    line = derive(
        a_ladder(), logged((20, 4, 9.5), on="2026-10-14"), niggle_constraints=(niggle(cap),)
    )

    assert loads(line)[0] == rung


def test_a_pin_harder_than_the_eased_rung_is_lowered_to_it_and_flagged() -> None:
    line = derive(a_ladder(), HARD_ON_20, overrides=(light_week(7), pin(20)))

    assert loads(line) == [50, 60]
    assert dict(flag_of(line, "pin_load_capped").params) == {
        "load": 20,
        "prescribed": 50,
        "ceiling_kind": "light_week",
        "rpe_cap": 7,
        "ref": None,
        "outcome": "no_effect",
    }


def test_a_pin_easier_than_the_eased_rung_stands() -> None:
    line = derive(a_ladder(), HARD_ON_20, overrides=(light_week(7), pin(60)))

    assert loads(line) == [60, 60]
    assert codes(line) == []


def test_a_pin_the_return_band_allows_is_flagged_when_a_niggles_cap_moves_the_rung() -> None:
    line = derive(
        a_ladder(),
        logged((20, 4, 10), on="2026-10-14"),
        niggle_constraints=(niggle(8),),
        overrides=(pin(30),),
    )

    assert loads(line)[0] == 40
    assert flag_of(line, "pin_load_capped").params["ceiling_kind"] == "niggle"


def test_the_week_after_a_light_week_prescribes_from_the_standing_rung() -> None:
    eased = logged((50, 4, 7), (60, 8, 7), on="2026-10-28", light_week=True)

    assert loads(derive(a_ladder(), HARD_ON_20, eased)) == [20, 60]


def test_the_week_after_a_niggles_cap_climbs_from_the_eased_rung() -> None:
    eased = logged((50, 5, 7), (60, 8, 7), on="2026-10-28")

    assert loads(derive(a_ladder(), HARD_ON_20, eased)) == [40, 60]


BAND_RUNG_LADDER = Line(
    exercise=BAND,
    sets=(working(3, 5),),
    rest_s=120,
    scheme=SchemeRef(
        "exercise_ladder",
        {},
        ExerciseLadder(
            (Rung(BAND, (working(3, 5),)), Rung("pull_up", (working(3, 3),))), Advance(exposures=2)
        ),
    ),
    start_load=20,
)
ASSISTED_OFF_A_LADDER = a_line(MACHINE, working(3, 5), scheme="hold")
LOADED = a_line("bb_back_squat", working(3, 15))


@pytest.mark.parametrize(
    ("line", "exercise", "mode", "reps", "load"),
    [
        (BAND_RUNG_LADDER, BAND, "band", 4, 20),
        (ASSISTED_OFF_A_LADDER, MACHINE, "assisted", 4, 20),
        (LOADED, "bb_back_squat", "total", 14, 120),
    ],
    ids=["exercise ladder", "assisted under hold", "loaded with no e1RM"],
)
def test_any_other_line_with_no_e1rm_is_still_held_and_unchecked(
    line: Line, exercise: str, mode: LoadMode, reps: int, load: float
) -> None:
    exposure = logged(*[(load, reps, 9.5)] * 3, exercise=exercise, mode=mode)
    week = PlanOverride("light_week", params={"load_cut_pct": 0, "rpe_cap": 7})

    derived = derive(line, exposure, overrides=(week,), adopted=datetime.date(2026, 10, 1))

    assert loads(derived) == [load]
    assert flag_of(derived, "rpe_ceiling_unchecked").message == (
        f"no usable e1RM to check RPE 7; the load is held at {load}"
    )
