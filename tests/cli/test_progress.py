from pathlib import Path

import pytest
from support.blocks import BOUNDARY, WHY, two_closed_blocks
from support.cli import Run, run_coach
from support.clock import FixedClock, at
from support.instances import an_instance

from coach.cli import app
from coach.store.connection import connect

ENGINE = "0.3.0"


@pytest.fixture
def instance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An instance whose store holds two closed Blocks of bench and pull-ups."""
    monkeypatch.setattr(app, "engine_version", lambda: ENGINE)
    root = an_instance(tmp_path, pin=ENGINE)
    (root / ".coach").mkdir()
    built = two_closed_blocks(bench_tops=(100, 105, 105, 110, 115, 115), thursday_pull_ups=True)
    on_disk = connect(root / ".coach" / "coach.db")
    built.backup(on_disk)
    on_disk.close()
    monkeypatch.chdir(root)
    return root


def coach(*argv: str) -> Run:
    return run_coach(*argv, clock=FixedClock(at(BOUNDARY)))


def test_progress_reports_the_closed_block(instance: Path) -> None:
    run = coach("progress")

    assert run.code == 0
    result = run.envelope["result"]
    assert result["block"]["id"] == "b-2026-11-23"
    bench = result["priority_lifts"][0]
    assert bench["exercise"] == "bb_bench_press"
    assert [b["block"] for b in bench["e1rm_by_block"]] == ["b-2026-10-30", "b-2026-11-23"]
    assert result["goal"]["why"] == WHY
    assert [w["code"] for w in run.envelope["warnings"]] == ["cadence_slow"]


def test_full_adds_per_line_history(instance: Path) -> None:
    compact = coach("progress").envelope["result"]
    full = coach("progress", "--full").envelope["result"]

    assert "history" not in compact
    assert [h["exercise"] for h in full["history"]] == ["bb_bench_press", "pull_up"]
    assert len(full["history"][0]["exposures"]) == 3


def test_the_verb_keeps_exercise_ids_where_the_page_shows_names(instance: Path) -> None:
    run = coach("progress")

    assert [lift["exercise"] for lift in run.envelope["result"]["priority_lifts"]] == [
        "bb_bench_press",
        "pull_up",
    ]
    assert run.envelope["warnings"][0]["message"].startswith("pull_up on double_progression")


def test_progress_lists_each_open_next_step(instance: Path) -> None:
    draft = instance / "drafts" / "step.toml"
    draft.parent.mkdir(exist_ok=True)
    draft.write_text(
        '[[follow_up]]\nraised = 2026-12-01\ntext = "add a second bench day"\n'
        'condition = { kind = "target_reached", exercise = "bb_bench_press", '
        'target = { kind = "load_x_reps", load = 135, reps = 5 } }\n'
    )
    assert coach("record", str(draft)).code == 0

    [step] = coach("progress").envelope["result"]["next_steps"]

    # The best set of 5 is at 115 lb, 52.16 kg; the instance reads in kg.
    assert (step["id"], step["met"], step["to_go"]) == ("f-0001", None, {"load": 82.84})
    assert step["condition"] == {
        "kind": "target_reached",
        "exercise": "bb_bench_press",
        "target": {"kind": "load_x_reps", "load": 135, "reps": 5},
    }


def test_progress_gives_each_milestones_reason_in_the_declared_shape(instance: Path) -> None:
    [_, multiple] = coach("progress").envelope["result"]["milestones"]
    output = coach("schema", "progress").envelope["result"]["output"]

    assert (multiple["to_go"], multiple["last"]) == ("not computable", None)
    assert multiple["reason"] == {
        "code": "not_enough_weigh_ins",
        "message": "0 weigh-ins in the 14 days to 2026-12-07; two are needed",
    }
    declared = output["properties"]["milestones"]["items"]["properties"]
    assert set(multiple) == set(declared)
    assert declared["reason"]["properties"]["code"] == {
        "enum": ["no_history", "no_e1rm", "not_enough_weigh_ins"]
    }
    assert set(declared["last"]["properties"]) == {"to_go", "date"}
    assert set(multiple["best"]) == set(declared["best"]["properties"])
    assert set(declared["current"]["properties"]) == set(declared["best"]["properties"])


def test_the_phase_names_its_rate_units(instance: Path) -> None:
    phase = coach("progress").envelope["result"]["phase"]

    assert (phase["kind"], phase["target_rate"], phase["rate_units"]) == (
        "maintenance",
        0.0,
        "pct_bw_per_week",
    )


def test_the_schema_lists_the_phase_rate_units(instance: Path) -> None:
    output = coach("schema", "progress").envelope["result"]["output"]

    phase = output["properties"]["phase"]
    assert phase["properties"]["rate_units"] == {"const": "pct_bw_per_week"}
