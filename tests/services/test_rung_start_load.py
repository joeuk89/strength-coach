import datetime
import tomllib
from typing import Any, cast

import pytest
from support.clock import FixedClock
from support.fake_hevy import FakeHevy
from support.history import a_logged_workout
from support.instances import a_coach_toml
from support.kit_fixtures import kit_files
from support.program_drafts import a_draft, a_ladder_line, a_rung, a_session, toml
from support.programs import HOME, the_worked_store

from coach.core.config import Config, parse_config
from coach.core.errors import Invalid
from coach.core.prescription import LinePrescription
from coach.core.units import KG_PER_LB
from coach.services.plan_apply import apply, dry_run
from coach.services.plan_draft import PlanDraftResult, plan_draft
from coach.services.program import AdoptResult, adopt, show, show_draft
from coach.services.record import record
from coach.store import exercises
from coach.store.connection import Connection

NEXT_MONDAY = datetime.date(2026, 11, 2)
VEST_TEMPLATE = "VEST-0001"
VEST_GYM = {
    "kind": "grid",
    "implements": {"barbell": "bar", "vest": "vest"},
    "implement": {"bar": {"increment": 2.5, "base": 20}, "vest": {"rack": [5, 10, 15]}},
}
WEIGHTED_NEGATIVE = {
    "name": "Weighted Negative",
    "load_mode": "total",
    "equipment_kind": "vest",
    "pattern": "vertical_pull",
    "muscles": {"primary": ["lats"], "secondary": ["biceps"]},
}
REPS = [{"count": 3, "reps": 4, "rpe": 8}]


def a_config(*, hevy: bool = False) -> Config:
    document = a_coach_toml(pin="0.3.0", hevy=hevy, location={"home": HOME, "gym": VEST_GYM})
    document["athlete"] |= {"units": "lb"}
    return parse_config(document)


def a_weighted_ladder(**rung: Any) -> dict[str, Any]:
    fields = {"sets": REPS, "cues": "vest on", "start_load": 5, **rung}
    return a_ladder_line(
        "pull_up",
        a_rung(sets=REPS, cues="lower for 4 s"),
        a_rung("weighted_negative", **fields),
    )


def adopting(**rung: Any) -> tuple[Connection, bytes]:
    session = a_session("pull", a_weighted_ladder(**rung), location="gym")
    draft = a_draft(session, exercise={"weighted_negative": WEIGHTED_NEGATIVE})
    return the_worked_store(), toml(draft)


def adopted(conn: Connection, draft: bytes, *, dry: bool = False) -> AdoptResult:
    return adopt(
        conn,
        draft,
        file="d.toml",
        config=a_config(),
        kits=(kit_files(),),
        clock=FixedClock(),
        dry_run=dry,
    )


def climbed_to_rung_2(conn: Connection, line_key: str, *, session: str = "pull") -> None:
    record(
        conn,
        f'[[decision]]\nkind = "ladder_rung"\nsession = "{session}"\nexercise = "{line_key}"\n'
        'rung = 2\nbecause = "progress"\ntext = "Clean sets; the athlete said yes."\n'.encode(),
        file="decision.toml",
        clock=FixedClock(),
    )


def standing_on_the_weighted_rung(**rung: Any) -> Connection:
    conn, draft = adopting(**rung)
    adopted(conn, draft)
    with conn:
        exercises.update(conn, "weighted_negative", {"hevy_template_id": VEST_TEMPLATE})
    climbed_to_rung_2(conn, "pull_up")
    return conn


def next_weeks_plan(conn: Connection, *, hevy: bool = False) -> PlanDraftResult:
    return plan_draft(
        conn, config=a_config(hevy=hevy), kits=(kit_files(),), clock=FixedClock(), week=NEXT_MONDAY
    )


def the_line(conn: Connection) -> LinePrescription:
    [line] = next_weeks_plan(conn).draft.sessions[0].lines
    return line


def working_load(line: LinePrescription) -> float:
    [group] = line.groups
    assert group.load is not None
    return group.load.amount


def test_a_weighted_last_rung_with_its_start_load_adopts() -> None:
    conn, draft = adopting()

    result = adopted(conn, draft)

    assert result.version_id


def test_the_same_ladder_with_no_start_load_is_refused_at_adopt() -> None:
    conn, draft = adopting(start_load=None)

    with pytest.raises(Invalid) as refused:
        adopted(conn, draft)

    assert refused.value.code == "start_load_missing"


def test_a_rung_start_load_off_the_rack_is_refused_at_adopt() -> None:
    conn, draft = adopting(start_load=7)

    with pytest.raises(Invalid) as refused:
        adopted(conn, draft)

    assert refused.value.code == "start_load_off_rack"


def test_a_dry_run_shows_a_rungs_start_load_with_its_rung_and_hevy_kg() -> None:
    conn, draft = adopting()

    result = adopted(conn, draft, dry=True)

    assert list(result.start_loads) == [
        {
            "session": "pull",
            "exercise": "weighted_negative",
            "rung": 2,
            "start_load": 5,
            "units": "lb",
            "kg": 2.268,
        }
    ]


def test_a_rungs_start_load_survives_the_store_and_the_program_draft() -> None:
    conn = standing_on_the_weighted_rung()

    shown = show_draft(conn, config=a_config(), kits=(kit_files(),), clock=FixedClock()).text
    [_, rung] = tomllib.loads(shown)["session"][0]["line"][0]["scheme"]["rungs"]
    assert rung["start_load"] == 5


def test_standing_on_the_weighted_rung_plan_draft_prescribes_its_load_and_raises_nothing() -> None:
    line = the_line(standing_on_the_weighted_rung())

    assert line.exercise_id == "weighted_negative"
    assert working_load(line) == 5
    assert line.flags == ()


def test_older_logs_of_the_rungs_exercise_at_another_load_do_not_anchor_it() -> None:
    conn = standing_on_the_weighted_rung()
    heavy = ((15 * KG_PER_LB, 4, 8),) * 3
    a_logged_workout(conn, "h-old", "2026-10-29", (VEST_TEMPLATE, heavy))

    line = the_line(conn)

    assert working_load(line) == 5
    assert line.derived_from == "start_load"


def test_a_shared_rung_opens_on_its_own_load_after_a_workout_on_the_decisions_date() -> None:
    conn = the_worked_store()
    ladder = a_ladder_line(
        "weighted_negative",
        a_rung(sets=REPS, cues="lower for 4 s"),
        a_rung("weighted_negative", sets=REPS, cues="lower for 8 s", start_load=15),
    )
    session = a_session("pull", ladder | {"start_load": 5}, location="gym")
    adopted(conn, toml(a_draft(session, exercise={"weighted_negative": WEIGHTED_NEGATIVE})))
    with conn:
        exercises.update(conn, "weighted_negative", {"hevy_template_id": VEST_TEMPLATE})
    earned_the_climb = ((5 * KG_PER_LB, 4, 8),) * 3
    a_logged_workout(
        conn, "h-climb", FixedClock().today().isoformat(), (VEST_TEMPLATE, earned_the_climb)
    )
    climbed_to_rung_2(conn, "weighted_negative")

    line = the_line(conn)

    assert working_load(line) == 15
    assert line.derived_from == "start_load"


def test_the_hevy_routine_for_the_weighted_rung_carries_the_load() -> None:
    conn = standing_on_the_weighted_rung()
    hevy = FakeHevy(FixedClock())
    plan = next_weeks_plan(conn, hevy=True).text.encode()
    data = plan.replace(b"confirmed = false", b"confirmed = true")
    dry = dry_run(
        conn,
        data,
        file="plan.toml",
        config=a_config(hevy=True),
        kits=(kit_files(),),
        clock=FixedClock(),
    )

    apply(
        conn,
        hevy,
        data,
        file="plan.toml",
        expect=dry.write_plan_hash,
        config=a_config(hevy=True),
        kits=(kit_files(),),
        clock=FixedClock(),
    )

    [routine] = hevy.routines()
    [exercise] = [e for e in routine.exercises if e.hevy_template_id == VEST_TEMPLATE]
    assert [s.weight_kg for s in exercise.sets] == [round(5 * KG_PER_LB, 4)] * 3


def test_a_loaded_rung_reads_its_load_in_the_athletes_units_on_its_label() -> None:
    conn, draft = adopting()
    adopted(conn, draft)

    [ladder] = show(conn, units="lb", zone=datetime.UTC).ladders

    assert [rung.label for rung in ladder.rungs][1] == (
        "rung 2 · Weighted Negative · 3×4 @8 · 5 lb · vest on"
    )


BAND_DIP = {
    "name": "Band Dip",
    "load_mode": "band",
    "equipment_kind": "band",
    "pattern": "horizontal_push",
    "muscles": {"primary": ["chest", "triceps"], "secondary": ["front_delts"]},
}
BAND_CUES = "knees in the band"


def a_dip_path(first_rung: dict[str, Any], **line: Any) -> bytes:
    """A 20 lb band, a 10 lb band, negatives at 4 s and 6 s, then full dips."""
    ladder = a_ladder_line(
        "custom_band_dip",
        first_rung,
        a_rung("custom_band_dip", sets=REPS, cues=BAND_CUES, start_load=10),
        a_rung("custom_dip_negatives", sets=REPS, cues="lower for 4 s"),
        a_rung("custom_dip_negatives", sets=REPS, cues="lower for 6 s"),
        a_rung("chest_dip", sets=REPS, cues="full depth"),
    )
    session = a_session("sat-bench", ladder | line)
    return toml(a_draft(session, exercise={"custom_band_dip": BAND_DIP}))


def test_a_band_load_on_the_first_rung_is_refused_naming_the_lines_start_load() -> None:
    draft = a_dip_path(a_rung(sets=REPS, cues=BAND_CUES, start_load=20))

    with pytest.raises(Invalid) as refused:
        adopted(the_worked_store(), draft, dry=True)

    violations = cast(list[dict[str, Any]], refused.value.details["violations"])
    assert [v["key"] for v in violations] == [
        "start_load_missing@line:sat-bench/custom_band_dip",
        "unknown_key@version:pv-1",
    ]
    assert "session.sat-bench.line.custom_band_dip.start_load" in violations[1]["message"]


def test_one_ladder_goes_from_bands_to_harder_variants_on_the_same_band_cues() -> None:
    conn = the_worked_store()
    adopted(conn, a_dip_path(a_rung(sets=REPS, cues=BAND_CUES), start_load=20))

    [ladder] = show(conn, units="lb", zone=datetime.UTC).ladders
    assert [rung.label for rung in ladder.rungs] == [
        "rung 1 · 3×4 @8 · 20 lb · knees in the band",
        "rung 2 · 3×4 @8 · 10 lb · knees in the band",
        "rung 3 · custom dip negatives · 3×4 @8 · lower for 4 s",
        "rung 4 · custom dip negatives · 3×4 @8 · lower for 6 s",
        "rung 5 · Chest Dip · 3×4 @8 · full depth",
    ]
    assert working_load(the_line(conn)) == 20

    climbed_to_rung_2(conn, "custom_band_dip", session="sat-bench")

    assert working_load(the_line(conn)) == 10
