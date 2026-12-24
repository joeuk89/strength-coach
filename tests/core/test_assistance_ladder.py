import pytest
from support.exposures import an_exposure
from support.prescribe import a_line, a_request, facts, working

from coach.core.exposure import Exposure
from coach.core.flag import Flag
from coach.core.load import Load
from coach.core.prescribe import prescribe
from coach.core.prescription import LinePrescription, PlanOverride, Step

RUNGS = [60, 50, 40, 30, 20, 10, 0]
PULL_UP = a_line("assisted_pull_up", working(4, 8), scheme="assistance_ladder", rungs=RUNGS)


def pull_up(rung: float, *sets: tuple[int, float]) -> Exposure:
    return an_exposure(
        "2026-10-26",
        *[(rung, reps, rpe) for reps, rpe in sets],
        exercise_id="assisted_pull_up",
        mode="assisted",
        session_id="lower",
    )


def derive(*exposures: Exposure) -> LinePrescription:
    return prescribe(a_request(PULL_UP, exposures=exposures)).lines[0]


def test_a_full_hit_moves_one_rung_up() -> None:
    line = derive(pull_up(40, *[(8, 8)] * 4))

    assert line.steps[0] == Step("scheme", 40, 30, "hit")
    assert line.groups[0].load == Load(30, "assisted")
    assert line.flags == ()


def test_a_short_set_holds_the_rung() -> None:
    line = derive(pull_up(40, (8, 8), (8, 8), (8, 8), (7, 9)))

    assert (line.change, line.groups[0].load, line.flags) == ("held", Load(40, "assisted"), ())


def test_a_set_at_rpe_two_over_holds_and_warns_rep_range_missed() -> None:
    line = derive(pull_up(40, (8, 8), (8, 8), (8, 8), (8, 10)))

    assert line.groups[0].load == Load(40, "assisted")
    assert [(f.code, dict(f.params)) for f in line.flags] == [
        (
            "rep_range_missed",
            {"set_index": 4, "reps": 8, "range": [8, 8], "logged_rpe": 10, "authored_rpe": 8},
        )
    ]


def test_a_hit_on_the_last_rung_holds_with_cause_rack_top() -> None:
    line = derive(pull_up(0, *[(8, 8)] * 4))

    assert line.steps[0] == Step("scheme", 0, 0, "rack_top")
    assert (line.change, line.groups[0].load) == ("held", Load(0, "assisted"))


def test_a_logged_load_between_rungs_stands_on_the_rung_with_more_assistance() -> None:
    line = derive(pull_up(35, (8, 8), (8, 8), (8, 8), (7, 9)))

    assert line.groups[0].load == Load(40, "assisted")
    assert [(f.code, dict(f.params)) for f in line.flags] == [
        (
            "offgrid_anchor_ignored",
            {
                "exposure": "exposure:w-2026-10-26/assisted_pull_up",
                "logged_load": 35,
                "anchor_used": 40,
            },
        )
    ]


def test_with_no_exposure_the_ladder_opens_on_the_first_rung() -> None:
    line = derive()

    assert line.groups[0].load == Load(60, "assisted")
    assert line.flags == ()


def banded(load: float, *reps: int, on: str = "2026-10-26") -> Exposure:
    return an_exposure(
        on,
        *[(load, r, 8) for r in reps],
        exercise_id="band_pull_up",
        mode="band",
        session_id="lower",
    )


def derive_banded(
    *exposures: Exposure,
    rungs: tuple[float, ...] = (20, 10),
    overrides: tuple[PlanOverride, ...] = (),
) -> LinePrescription:
    line = a_line("band_pull_up", working(3, 5), scheme="assistance_ladder", rungs=rungs)
    exercises = {"band_pull_up": facts("band", "band")}
    return prescribe(
        a_request(line, exposures=exposures, exercises=exercises, overrides=overrides)
    ).lines[0]


def tops(line: LinePrescription) -> list[Flag]:
    return [f for f in line.flags if f.code == "ladder_top"]


def test_a_band_line_that_hits_its_last_rung_raises_ladder_top_and_holds_the_rung() -> None:
    line = derive_banded(banded(10, 5, 5, 5))

    [flag] = line.flags
    assert (flag.key, dict(flag.params)) == (
        "ladder_top@line:2026-11-02/lower/band_pull_up",
        {"rung": {"load": 10, "load_mode": "band"}},
    )
    assert flag.message == (
        "the 10 band rung, the ladder's last, was hit on exposure:w-2026-10-26/band_pull_up; "
        "the version may hold it or move the line on"
    )
    assert line.groups[0].load == Load(10, "band")


def test_an_assisted_line_that_hits_its_last_rung_raises_ladder_top() -> None:
    [flag] = derive(pull_up(0, *[(8, 8)] * 4)).flags

    assert (flag.code, dict(flag.params)) == (
        "ladder_top",
        {"rung": {"load": 0, "load_mode": "assisted"}},
    )


@pytest.mark.parametrize("reps", [(5, 5, 4), (5, 5)], ids=["reps short", "set not logged"])
def test_a_set_short_on_the_last_rung_raises_nothing(reps: tuple[int, ...]) -> None:
    line = derive_banded(banded(10, *reps))

    assert (line.flags, line.groups[0].load) == ((), Load(10, "band"))


def test_a_hit_on_an_earlier_rung_climbs_and_raises_nothing() -> None:
    line = derive_banded(banded(20, 5, 5, 5))

    assert (line.flags, line.groups[0].load) == ((), Load(10, "band"))


def test_a_week_a_return_band_steps_the_line_back_raises_no_ladder_top() -> None:
    line = derive_banded(banded(10, 5, 5, 5, on="2026-10-08"))

    assert line.groups[0].load == Load(20, "band")
    assert tops(line) == []


@pytest.mark.parametrize(
    ("kind", "params"),
    [("hold", {}), ("swap_exercise", {"to": "pull_up"})],
)
def test_an_override_of_the_week_leaves_ladder_top_standing(
    kind: str, params: dict[str, object]
) -> None:
    override = PlanOverride(
        kind,
        "lower",
        "band_pull_up",
        params=params,
        because="coach_judgement",
        text="Busy week.",
    )

    assert len(tops(derive_banded(banded(10, 5, 5, 5), overrides=(override,)))) == 1


def test_ladder_top_hashes_on_the_last_rung_alone() -> None:
    def hashed(line: LinePrescription) -> str:
        [flag] = tops(line)
        return flag.params_hash

    first = hashed(derive_banded(banded(10, 5, 5, 5)))

    assert hashed(derive_banded(banded(10, 5, 5, 6, on="2026-10-30"))) == first
    assert hashed(derive_banded(banded(10, 5, 5, 5), rungs=(20, 15, 10))) == first
    assert hashed(derive_banded(banded(5, 5, 5, 5), rungs=(20, 10, 5))) != first
