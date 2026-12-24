import datetime
from typing import Any

import pytest
from support.clock import FixedClock
from support.history import Logged, a_logged_workout
from support.kit_fixtures import kit_files
from support.ledger import a_store, an_exercise
from support.plan_drafts import a_plan_draft
from support.plans import a_squat_program
from support.program_drafts import a_ladder_line, a_line, a_rung, a_session
from support.programs import a_config, a_goal

from coach.core.goal import Milestone, Target
from coach.core.prescription import LinePrescription, PlanOverride
from coach.core.units import KG_PER_LB
from coach.render.approval_prompt import approval_prompt
from coach.services.plan_apply import DryRun, dry_run
from coach.services.plan_draft import plan_draft
from coach.services.progress import progress
from coach.services.query import exposures
from coach.services.record import record
from coach.store import exercises
from coach.store.connection import Connection

NEXT_MONDAY = datetime.date(2026, 11, 2)
TEMPLATE = "BAND-0001"
BAND_PULL_UP = {
    "name": "Band Pull Up",
    "load_mode": "band",
    "equipment_kind": "band",
    "pattern": "vertical_pull",
    "muscles": {"primary": ["lats"], "secondary": ["biceps"]},
}
SETS = [{"count": 3, "reps": 5, "rpe": 8}]
LADDER = a_line(
    "band_pull_up",
    sets=SETS,
    scheme={"name": "assistance_ladder", "rungs": [60, 40, 30]},
    start_load=60,
)


def training(line: dict[str, Any]) -> Connection:
    conn = a_squat_program(a_session("lower", line), exercise={"band_pull_up": BAND_PULL_UP})
    with conn:
        exercises.update(conn, "band_pull_up", {"hevy_template_id": TEMPLATE})
    return conn


def log(conn: Connection, on: str, *sets: tuple[float, int]) -> None:
    kg: tuple[Logged, ...] = tuple((round(lb * KG_PER_LB, 4), reps, 8) for lb, reps in sets)
    a_logged_workout(conn, f"h-{on}", on, (TEMPLATE, kg))


def dry(conn: Connection, overrides: str = "") -> DryRun:
    return dry_run(
        conn,
        a_plan_draft(conn, overrides=overrides),
        file="plan.toml",
        config=a_config(),
        kits=(kit_files(),),
        clock=FixedClock(),
    )


def planned_line(conn: Connection) -> LinePrescription:
    drafted = plan_draft(
        conn, config=a_config(), kits=(kit_files(),), clock=FixedClock(), week=NEXT_MONDAY
    )
    [line] = drafted.draft.sessions[0].lines
    return line


def first_load(run: DryRun) -> object:
    return run.summary.sessions[0].lines[0].set_groups[0].get("load")


def pin(load: float, exercise: str = "band_pull_up") -> str:
    return f"""
[[override]]
kind = "pin_load"
session = "lower"
exercise = "{exercise}"
load = {load}
because = "coach_judgement"
text = "The athlete asked for it."
"""


def prompt_of(run: DryRun) -> list[str]:
    return approval_prompt(run.summary, run.actions, run.write_plan_hash, units="lb").splitlines()


@pytest.mark.parametrize(("last_reps", "load"), [(5, 40), (4, 60)], ids=["hit", "short"])
def test_a_band_ladder_logged_in_hevy_moves_on_its_logged_band(last_reps: int, load: float) -> None:
    conn = training(LADDER)
    log(conn, "2026-10-26", (60, 5), (60, 5), (60, last_reps))

    assert first_load(dry(conn)) == load


def test_a_pin_on_a_logged_band_ladder_is_the_load_the_plan_prescribes() -> None:
    conn = training(LADDER)
    log(conn, "2026-10-26", (60, 5), (60, 5), (60, 4))

    run = dry(conn, pin(40))

    assert first_load(run) == 40
    assert [f.code for f in run.flags] == []


def test_a_band_rung_of_an_exercise_ladder_keeps_its_load_once_logged() -> None:
    conn = training(
        a_ladder_line(
            "pull_up",
            a_rung(sets=SETS, cues="lower for 4 s"),
            a_rung("band_pull_up", sets=SETS, cues="light band", start_load=20),
        )
    )
    decision = (
        '[[decision]]\nkind = "ladder_rung"\nsession = "lower"\nexercise = "pull_up"\nrung = 2\n'
        'because = "progress"\ntext = "Clean sets; the athlete said yes."\n'
    )
    record(conn, decision.encode(), file="d.toml", clock=FixedClock())
    opened = first_load(dry(conn))
    log(conn, "2026-10-31", (20, 5), (20, 5), (20, 5))

    line = planned_line(conn)

    assert opened == 20
    assert line.derived_from == "exposure:h-2026-10-31/band_pull_up"
    assert line.groups[0].load is not None
    assert (line.groups[0].load.amount, line.groups[0].load.mode) == (20, "band")


def test_a_pin_on_a_bodyweight_line_warns_in_the_draft_and_the_dry_run() -> None:
    conn = training(a_line("pull_up", sets=SETS, start_load=None))

    drafted = plan_draft(
        conn,
        config=a_config(),
        kits=(kit_files(),),
        clock=FixedClock(),
        week=NEXT_MONDAY,
        overrides=(
            PlanOverride(
                "pin_load",
                "lower",
                "pull_up",
                params={"load": 40.0},
                because="coach_judgement",
                text="The athlete asked for it.",
            ),
        ),
    )
    run = dry(conn, pin(40, "pull_up"))

    [flag] = run.flags
    assert flag.key in [f.key for f in drafted.draft.flags]
    assert (flag.key, flag.severity) == (
        "pin_load_no_effect@line:2026-11-02/lower/pull_up",
        "warning",
    )
    assert "the pinned 40 has no effect" in flag.message
    assert any(
        line.startswith("  pin_load lower/pull_up ")
        and line.endswith(" · no effect: the line bears no load")
        for line in prompt_of(run)
    )


def test_the_prompt_marks_a_pin_on_a_ladder_standing_on_an_unloaded_later_rung() -> None:
    rungs = (a_rung(sets=SETS), a_rung("chin_up", sets=SETS))
    conn = training(a_ladder_line("pull_up", *rungs))
    decision = (
        '[[decision]]\nkind = "ladder_rung"\nsession = "lower"\nexercise = "pull_up"\nrung = 2\n'
        'because = "progress"\ntext = "Clean sets; the athlete said yes."\n'
    )
    record(conn, decision.encode(), file="d.toml", clock=FixedClock())

    lines = prompt_of(dry(conn, pin(40, "pull_up")))

    assert any(line.endswith(" · no effect: the line bears no load") for line in lines)


def test_the_exposures_view_shows_the_least_assistance_of_a_band_on_a_ladder() -> None:
    conn = training(LADDER)
    log(conn, "2026-10-26", (60, 5), (40, 5))

    [row] = exposures(conn, exercises=("band_pull_up",), since=None, last=1, units="lb").rows

    assert (row["load"], row["load_mode"], row["e1rm"]) == (40, "band", None)


def test_the_exposures_view_shows_the_heaviest_band_with_no_ladder_in_force() -> None:
    conn = a_store()
    an_exercise(conn, "band_pull_up", load_mode="band", hevy_template_id=TEMPLATE)
    log(conn, "2026-10-26", (60, 5), (40, 5))

    [row] = exposures(conn, exercises=("band_pull_up",), since=None, last=1, units="lb").rows

    assert row["load"] == 60


def test_a_band_on_a_ladder_leaves_an_unassisted_milestone_open_and_shows_the_best_band() -> None:
    conn = training(LADDER)
    a_goal(
        conn,
        id_="g-0002",
        priority_lifts=("band_pull_up",),
        milestones=(Milestone("band_pull_up", Target("load_x_reps", load=0, reps=5)),),
    )
    log(conn, "2026-10-26", (60, 5), (40, 5))

    found = progress(
        conn, on=NEXT_MONDAY, units="lb", bodyweight_units="kg", zone=datetime.UTC, full=False
    )

    [milestone] = found.milestones
    [lift] = found.lifts
    assert (milestone.reached, milestone.to_go) == (None, {"load": 40})
    assert lift.best is not None
    assert lift.best.load == 40
