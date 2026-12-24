"""A top group and its back-offs on an `assistance_ladder` (docs/spec/prescription.md, "The move,
per scheme")."""

from typing import Any, cast

import pytest
from support.exposures import Logged, an_exposure
from support.prescribe import a_line, a_request, facts, working

from coach.core.exposure import Exposure
from coach.core.frozen_prescription import frozen_groups
from coach.core.load import Load, LoadMode
from coach.core.prescribe import prescribe
from coach.core.prescription import LinePrescription, NiggleConstraint, PlanOverride, Step
from coach.core.program.form import Line, SetGroup
from coach.core.routine_projection import FrozenLine, SessionRoutine, project_routine
from coach.core.units import KG_PER_LB

BAND = "band_pull_up"
EXERCISES = {BAND: facts("band", "band"), "assisted_pull_up": facts("assisted", "machine")}
TOP, BACK_OFFS = working(1, (3, 5), 9), working(2, (5, 8), 7)


def a_ladder(*sets: SetGroup, exercise: str = BAND, **params: Any) -> Line:
    rungs = params.pop("rungs", [60, 40, 30])
    return a_line(
        exercise, *(sets or (TOP, BACK_OFFS)), scheme="assistance_ladder", rungs=rungs, **params
    )


def logged(
    *sets: Logged, on: str = "2026-10-26", exercise: str = BAND, mode: LoadMode = "band"
) -> Exposure:
    return an_exposure(on, *sets, exercise_id=exercise, mode=mode, session_id="lower")


def derive(line: Line, *exposures: Exposure, **request: Any) -> LinePrescription:
    return prescribe(a_request(line, exposures=exposures, exercises=EXERCISES, **request)).lines[0]


def loads(line: LinePrescription) -> list[float | None]:
    return [None if g.load is None else g.load.amount for g in line.groups]


def codes(line: LinePrescription) -> list[str]:
    return [flag.code for flag in line.flags]


def override(kind: str, **params: object) -> PlanOverride:
    return PlanOverride(
        kind, "lower", BAND, params=params, because="coach_judgement", text="Asked for."
    )


SHORT_ON_40: tuple[Logged, ...] = ((40, 4, 9), (60, 8, 7), (60, 8, 7))


@pytest.mark.parametrize(("exercise", "mode"), [(BAND, "band"), ("assisted_pull_up", "assisted")])
def test_the_back_offs_are_prescribed_one_rung_easier_than_the_top(
    exercise: str, mode: LoadMode
) -> None:
    line = derive(
        a_ladder(exercise=exercise, back_off_rungs=1),
        logged(*SHORT_ON_40, exercise=exercise, mode=mode),
    )

    assert [(g.count, g.load) for g in line.groups] == [(1, Load(40, mode)), (2, Load(60, mode))]


@pytest.mark.parametrize(("params", "back_off"), [({}, 40), ({"back_off_rungs": 2}, 60)])
def test_the_back_offs_step_back_the_stated_rungs_or_one(
    params: dict[str, Any], back_off: float
) -> None:
    line = derive(a_ladder(**params), logged((30, 4, 9), (40, 8, 7), (40, 8, 7)))

    assert loads(line) == [30, back_off]


@pytest.mark.parametrize("exposures", [(), (logged(*[(60, 4, 8)] * 3),)], ids=["opening", "held"])
def test_with_the_top_on_the_first_rung_the_back_offs_are_on_it_too(
    exposures: tuple[Exposure, ...],
) -> None:
    assert loads(derive(a_ladder(back_off_rungs=2), *exposures)) == [60, 60]


@pytest.mark.parametrize(
    "back_offs",
    [((60, 3, 10), (60, 2, 10)), ((60, 8, 7),), ()],
    ids=["short and hard", "one not logged", "none logged"],
)
def test_a_hit_on_the_top_group_climbs_one_rung_whatever_the_back_offs_did(
    back_offs: tuple[Logged, ...],
) -> None:
    line = derive(a_ladder(), logged((40, 5, 9), *back_offs))

    assert line.steps[0] == Step("scheme", 40, 30, "hit")
    assert loads(line) == [30, 40]
    assert codes(line) == []


@pytest.mark.parametrize("back_off", [30, 35, 60])
def test_a_logged_back_off_never_sets_the_rung(back_off: float) -> None:
    line = derive(a_ladder(), logged((40, 4, 9), (back_off, 8, 7), (back_off, 8, 7)))

    assert loads(line) == [40, 60]
    assert codes(line) == []


def test_a_top_group_of_two_sets_reads_the_first_two_logged() -> None:
    line = a_ladder(working(2, 5, 9), BACK_OFFS)

    assert loads(derive(line, logged((40, 5, 9), (40, 5, 9), (60, 5, 7), (60, 5, 7)))) == [30, 40]
    assert loads(derive(line, logged((40, 5, 9), (40, 4, 9), (30, 5, 7), (60, 5, 7)))) == [40, 60]


def test_a_top_set_two_rpe_over_holds_and_warns_rep_range_missed() -> None:
    line = derive(a_ladder(working(1, 5, 8), BACK_OFFS), logged((40, 5, 10), (60, 8, 7)))

    assert loads(line) == [40, 60]
    [flag] = line.flags
    assert (flag.code, flag.params["set_index"]) == ("rep_range_missed", 1)


def test_the_top_hit_on_the_last_rung_raises_ladder_top_whatever_the_back_offs_did() -> None:
    line = derive(a_ladder(), logged((30, 5, 9), (40, 4, 9), (40, 4, 9)))

    [flag] = line.flags
    assert (flag.code, dict(flag.params)) == (
        "ladder_top",
        {"rung": {"load": 30, "load_mode": "band"}},
    )
    assert loads(line) == [30, 40]


def test_a_back_off_on_the_last_rung_raises_no_ladder_top() -> None:
    assert codes(derive(a_ladder(), logged((40, 5, 9), (30, 8, 7), (30, 8, 7)))) == []


def test_the_back_offs_follow_the_pinned_top() -> None:
    line = derive(a_ladder(), logged(*SHORT_ON_40), overrides=(override("pin_load", load=30),))

    assert loads(line) == [30, 40]


def test_a_top_pinned_easier_than_the_first_rung_keeps_the_back_offs_as_easy() -> None:
    line = derive(a_ladder(), logged(*SHORT_ON_40), overrides=(override("pin_load", load=80),))

    assert loads(line) == [80, 80]


def test_the_back_offs_follow_the_top_a_return_band_steps_back() -> None:
    line = derive(a_ladder(rungs=[60, 50, 40, 30]), logged((30, 5, 9), (40, 8, 7), on="2026-10-14"))

    assert [(g.count, g.load) for g in line.groups] == [
        (1, Load(40, "band")),
        (1, Load(50, "band")),
    ]


def test_a_load_cap_is_a_floor_on_the_back_offs_assistance_too() -> None:
    cap = NiggleConstraint("n-0001", "load_cap", exercise_id=BAND, value=70)

    assert loads(derive(a_ladder(), logged(*SHORT_ON_40), niggle_constraints=(cap,))) == [70, 70]


def three_weeks(*tops: float, back_off: float, rpe: float | None = 9) -> list[Exposure]:
    days = ("2026-10-12", "2026-10-19", "2026-10-26")
    return [
        logged((top, 4, rpe), *[(back_off, 8, rpe)] * 2, on=on)
        for on, top in zip(days, tops, strict=True)
    ]


def test_a_stall_reads_the_top_groups_rung() -> None:
    stalled = three_weeks(40, 40, 40, back_off=60)
    lighter_back_off = [*stalled[:2], logged((40, 4, 9), (30, 8, 7))]

    assert "stall_streak" in codes(derive(a_ladder(), *lighter_back_off))
    assert "stall_streak" not in codes(derive(a_ladder(), *three_weeks(60, 60, 40, back_off=30)))


def test_a_load_held_unread_is_the_top_groups() -> None:
    line = derive(a_ladder(), *three_weeks(40, 40, 40, back_off=30, rpe=None))

    [flag] = [f for f in line.flags if f.code == "held_without_effort"]
    assert flag.params["load"] == 40


@pytest.mark.parametrize("extra", [(), ((30, 5, 9),)], ids=["as authored", "an extra set"])
def test_a_single_group_line_reads_every_working_set_for_its_rung(
    extra: tuple[Logged, ...],
) -> None:
    line = derive(a_ladder(working(2, 5, 9)), logged((40, 4, 9), (40, 4, 9), *extra))

    assert loads(line) == [30 if extra else 40]


def test_two_groups_restated_on_a_single_group_line_both_stand_on_the_rung() -> None:
    line = derive(
        a_ladder(working(3, 5, 9)),
        logged(*[(40, 4, 9)] * 3),
        overrides=(override("restate_sets", sets=(TOP, BACK_OFFS)),),
    )

    assert loads(line) == [40, 40]


def test_the_hevy_note_names_the_tops_load_and_each_set_carries_its_own() -> None:
    line = a_ladder()
    groups = frozen_groups(derive(line, logged(*SHORT_ON_40)).groups, "lb")
    session = SessionRoutine("Lower", "9000", "Week A", (line,), (FrozenLine(BAND, groups),))

    body = cast(dict[str, Any], project_routine(session, {BAND: "BAND-1"}, "lb"))

    [exercise] = body["exercises"]
    assert "Target: 1×3–5 + 2×5–8 at 40 lb" in exercise["notes"]
    assert [round(s["weight_kg"] / KG_PER_LB) for s in exercise["sets"]] == [40, 60, 60]
