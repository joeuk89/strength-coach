import dataclasses
import datetime
import json
import tomllib
from typing import Any, cast

import pytest
from support.clock import FixedClock
from support.history import a_logged_workout, an_annotation
from support.kit_fixtures import kit_files
from support.ladders import a_ladder_program, ladder_rung_decision
from support.plans import a_mapped_routine
from support.program_drafts import (
    BALANCE_STANCES_DRAFT,
    WORKED_DRAFT_COMPLETE,
    a_draft,
    a_line,
    a_session,
    toml,
)
from support.programs import a_config, a_goal, a_library_store, a_phase, the_worked_store

from coach.core.errors import Invalid, Setup
from coach.core.kit import KitFiles
from coach.core.program.form import AcknowledgeEntry
from coach.services.program import AdoptResult, adopt, show, show_draft
from coach.services.record import record
from coach.store import exercises, programs
from coach.store.connection import Connection

CLOCK = FixedClock()


def run(
    conn: Connection,
    data: bytes | str,
    *,
    dry_run: bool = False,
    position: str | None = None,
    kits: tuple[KitFiles, ...] | None = None,
    **config: Any,
) -> AdoptResult:
    return adopt(
        conn,
        data.encode() if isinstance(data, str) else data,
        file="draft.toml",
        config=a_config(**config),
        kits=(kit_files(),) if kits is None else kits,
        clock=CLOCK,
        dry_run=dry_run,
        position=position,
    )


def drafted(conn: Connection, **config: Any) -> str:
    return show_draft(conn, config=a_config(**config), kits=(kit_files(),), clock=CLOCK).text


def uncalibrated(id_: str, minutes: int | None, estimate: int | None) -> dict[str, object]:
    """A dry run's session row for an athlete with no logged session."""
    return {
        "id": id_,
        "minutes": minutes,
        "estimate": estimate,
        "unadjusted_estimate": estimate,
        "ratio": 1.0,
        "ratio_sessions": 0,
        "calibrated": False,
    }


def rotation_draft(**fields: Any) -> bytes:
    draft = a_draft(a_session("push"), a_session("pull", a_line("bb_bent_over_row")), **fields)
    draft["schedule"] = {"rotation": ["A", "B"], "A": {"mon": "push"}, "B": {"mon": "pull"}}
    return toml(draft)


def test_the_worked_draft_adopts_with_no_violations_as_the_first_version() -> None:
    conn = the_worked_store()

    result = run(conn, WORKED_DRAFT_COMPLETE)

    assert (result.version_id, result.kind, result.position) == ("pv-1", "redesign", "A")
    assert (result.block, result.block_reset) == ("b-2026-10-30", True)
    stored = programs.latest(conn)
    assert stored is not None and stored.adopted == "2026-10-30"
    assert programs.line_counts(conn, "pv-1")[:4] == [
        ("pt-tuesday", 0),
        ("a-mon-lower", 6),
        ("b-sat-push", 1),
        ("a-sat-pull", 3),
    ]


def test_omitted_dose_and_deload_are_filled_stored_and_marked_in_the_dry_run() -> None:
    conn = the_worked_store()

    dry = run(conn, WORKED_DRAFT_COMPLETE, dry_run=True)
    run(conn, WORKED_DRAFT_COMPLETE)

    change: Any = dry.diff.to_json()
    assert change["version"]["dose"]["filled"] is True
    assert change["version"]["deload"]["to"] == {
        "hard_weeks_ceiling": 6,
        "set_cut_pct": 40,
        "load_cut_pct": 0,
        "rpe_cap": 8,
        "test_priority_lifts": True,
    }
    assert "session.a-mon-lower.minutes" in change["filled"]
    row = conn.execute("SELECT dose, deload FROM program_version WHERE id = 'pv-1'").fetchone()
    assert json.loads(row[0]) == {"per_muscle": 10, "lift": {"bb_bench_press": 8, "pull_up": 8}}
    assert json.loads(row[1])["set_cut_pct"] == 40


def test_the_filled_version_keeps_every_authored_scheme_rpe_and_rest() -> None:
    conn = the_worked_store()

    run(conn, WORKED_DRAFT_COMPLETE)

    rows = conn.execute(
        "SELECT set_groups, rest_s, scheme FROM program_line "
        "WHERE session_id = 'b-sat-push' AND exercise_id = 'bb_bench_press'"
    ).fetchone()
    assert json.loads(rows[0])[2] == {"count": 4, "reps": 5, "rpe": 8}
    assert rows[1] == 180
    assert json.loads(rows[2]) == {"name": "linear"}


def test_a_dry_run_shows_each_start_load_with_its_hevy_kg_and_writes_nothing() -> None:
    conn = the_worked_store()

    result = run(conn, WORKED_DRAFT_COMPLETE, dry_run=True)

    assert result.dry_run and programs.latest(conn) is None
    assert {
        "session": "b-sat-push",
        "exercise": "bb_bench_press",
        "start_load": 120,
        "units": "lb",
        "kg": 54.4311,
    } in result.start_loads


def test_a_dry_run_lists_every_session_with_its_minutes_and_time_estimate() -> None:
    result = run(the_worked_store(), WORKED_DRAFT_COMPLETE, dry_run=True, session_minutes=75)

    elided = [
        "a-wed-lower",
        "a-fri-push",
        "a-sun-push",
        "b-mon-pull",
        "b-wed-push",
        "b-fri-lower",
        "b-sun-pull",
    ]
    assert list(result.sessions) == [
        uncalibrated("pt-tuesday", None, None),
        uncalibrated("a-mon-lower", 75, 49),
        uncalibrated("b-sat-push", 90, 22),
        uncalibrated("a-sat-pull", 90, 17),
        *(uncalibrated(id_, 75, 8) for id_ in elided),
    ]


def test_a_session_estimate_is_the_one_session_over_minutes_reports() -> None:
    draft = toml(a_draft(a_session("push", minutes=5)))

    result = run(the_worked_store(), draft, dry_run=True)

    over = [flag for flag in result.warnings if flag.code == "session_over_minutes"]
    assert [(flag.params["estimate"], flag.params["minutes"]) for flag in over] == [(8, 5)]
    assert list(result.sessions) == [uncalibrated("push", 5, 8)]


def test_a_dry_run_of_the_draft_in_force_still_lists_its_sessions() -> None:
    conn = the_worked_store()
    run(conn, WORKED_DRAFT_COMPLETE, session_minutes=75)

    again = run(conn, WORKED_DRAFT_COMPLETE, dry_run=True, session_minutes=75)

    assert again.no_op
    assert again.sessions[:2] == (
        uncalibrated("pt-tuesday", None, None),
        uncalibrated("a-mon-lower", 75, 49),
    )


def test_a_conditioning_session_with_lines_but_no_minutes_has_no_estimate() -> None:
    emom = {
        "name": "emom_density",
        "minutes": 12,
        "minutes_cap": 16,
        "minutes_step": 2,
        "reps": {"kb_swing": 12},
        "reps_cap": {"kb_swing": 15},
        "rpe_target": 7,
    }
    swings = a_session(
        "swings",
        a_line("pull_up", scheme={"name": "hold"}, start_load=None),
        kind="conditioning",
        tier="optional",
        cadence="standing",
        scheme=emom,
    )

    result = run(the_worked_store(), toml(a_draft(a_session("push"), swings)), dry_run=True)

    assert uncalibrated("swings", None, None) in result.sessions


def test_a_per_hand_start_load_reports_the_dumbbell_total_hevy_stores() -> None:
    dumbbells = a_line("db_bulgarian_split_squat", start_load=15)
    draft = toml(a_draft(a_session("legs", dumbbells), location="gym"))

    in_kg = run(the_worked_store(), draft, dry_run=True, units="kg")
    in_lb = run(
        the_worked_store(), draft.replace(b"start_load = 15", b"start_load = 25"), dry_run=True
    )

    assert [load["kg"] for load in in_kg.start_loads] == [30]
    assert [load["start_load"] for load in in_lb.start_loads] == [25]
    assert [load["kg"] for load in in_lb.start_loads] == [round(50 * 0.45359237, 4)]


def test_a_draft_with_violations_is_refused_with_every_flag_and_writes_nothing() -> None:
    conn = the_worked_store()
    draft = a_draft(a_session("push", a_line(start_load=121), a_line("bb_floor_press")))

    with pytest.raises(Invalid) as refused:
        run(conn, toml(draft))

    assert refused.value.code == "start_load_off_rack"
    flags = cast(list[dict[str, Any]], refused.value.details["violations"])
    keys = [flag["key"] for flag in flags]
    assert keys == [
        "start_load_off_rack@line:push/bb_bench_press",
        "unknown_exercise@line:push/bb_floor_press",
    ]
    assert programs.latest(conn) is None


def test_the_same_draft_again_is_a_no_op_with_the_same_version_number() -> None:
    conn = the_worked_store()
    run(conn, WORKED_DRAFT_COMPLETE)

    again = run(conn, WORKED_DRAFT_COMPLETE)

    assert again.no_op and again.version_id == "pv-1"
    assert conn.execute("SELECT count(*) FROM program_version").fetchone() == (1,)


def test_going_back_to_an_earlier_draft_records_a_new_version_in_force() -> None:
    conn = the_worked_store()
    run(conn, rotation_draft())
    run(conn, rotation_draft(because="block 2"))

    back = run(conn, rotation_draft())

    assert not back.no_op and back.version_id == "pv-3"
    assert show(conn, units="lb", zone=datetime.UTC).version_id == "pv-3"


def test_adopt_returns_the_acknowledgements_it_froze_and_so_does_the_no_op() -> None:
    conn = the_worked_store()

    adopted = run(conn, WORKED_DRAFT_COMPLETE)
    again = run(conn, WORKED_DRAFT_COMPLETE)

    flags = ["scheme_off_emphasis@line:a-sat-pull/pull_up"]
    assert [entry.flag for entry in adopted.acknowledgements] == flags
    assert again.no_op and again.acknowledgements == adopted.acknowledgements


def test_a_redesign_starts_at_the_first_week_or_at_position() -> None:
    conn = the_worked_store()

    first = run(conn, rotation_draft())
    second = run(conn, rotation_draft(because="block 2"), position="B")

    assert (first.position, second.position) == ("A", "B")
    assert second.block_reset


def test_an_amend_keeps_the_position_and_the_block() -> None:
    conn = the_worked_store()
    run(conn, rotation_draft(), position="B")

    amend = run(conn, rotation_draft(kind="amend", because="swap"))

    assert (amend.version_id, amend.position) == ("pv-2", "B")
    assert (amend.block, amend.block_reset) == ("b-2026-10-30", False)


@pytest.mark.parametrize(
    ("draft", "position"),
    [
        (rotation_draft(kind="amend"), None),
        (rotation_draft(), "C"),
    ],
)
def test_an_amend_with_no_version_and_a_position_outside_the_rotation_are_invalid(
    draft: bytes, position: str | None
) -> None:
    with pytest.raises(Invalid) as refused:
        run(the_worked_store(), draft, position=position)

    assert refused.value.code == "state_conflict"


def test_position_on_an_amend_is_invalid() -> None:
    conn = the_worked_store()
    run(conn, rotation_draft())

    with pytest.raises(Invalid) as refused:
        run(conn, rotation_draft(kind="amend", because="swap"), position="B")

    assert refused.value.code == "state_conflict"


def test_an_amend_whose_rotation_drops_the_position_is_refused() -> None:
    conn = the_worked_store()
    run(conn, rotation_draft(), position="B")
    draft = a_draft(a_session("push"), kind="amend", because="one week")
    draft["schedule"] = {"rotation": ["A"], "A": {"mon": "push"}}

    with pytest.raises(Invalid) as refused:
        run(conn, toml(draft))

    assert "'B'" in refused.value.message
    assert refused.value.code == "state_conflict"


def test_show_draft_re_adopts_as_an_amend_with_an_empty_diff() -> None:
    conn = the_worked_store()
    run(conn, WORKED_DRAFT_COMPLETE)

    text = drafted(conn)
    dry = run(conn, text, dry_run=True)
    amend = run(conn, text)

    assert dry.diff.empty and dry.diff.filled == ()
    assert (amend.version_id, amend.kind, amend.block_reset) == ("pv-2", "amend", False)


def test_show_reads_the_version_in_force() -> None:
    conn = the_worked_store()
    run(conn, WORKED_DRAFT_COMPLETE)

    shown = show(conn, units="lb", zone=datetime.UTC)

    assert (shown.version_id, shown.kind, shown.emphasis, shown.adopted) == (
        "pv-1",
        "redesign",
        "hypertrophy",
        "2026-10-30",
    )
    assert shown.because.startswith("first program")
    assert shown.sessions[1] == ("a-mon-lower", 6)


def test_show_with_no_version_is_invalid() -> None:
    with pytest.raises(Invalid) as refused:
        show(a_library_store(), units="lb", zone=datetime.UTC)

    assert refused.value.code == "state_conflict"


def test_a_stale_kit_at_a_location_the_draft_names_is_kit_tables_stale() -> None:
    conn = the_worked_store()
    stale = dataclasses.replace(kit_files(), inventory_sha256="0" * 64)

    with pytest.raises(Setup) as refused:
        run(conn, WORKED_DRAFT_COMPLETE, kits=(stale,))

    assert refused.value.code == "kit_tables_stale"


def test_a_stale_kit_at_a_location_the_draft_never_names_is_not_read() -> None:
    conn = the_worked_store()
    stale = dataclasses.replace(kit_files(), inventory_sha256="0" * 64)
    draft = a_draft(a_session("push", a_line(start_load=60)), location="gym")

    assert run(conn, toml(draft), kits=(stale,)).version_id == "pv-1"


def test_a_declared_exercise_is_upserted_without_a_template_id() -> None:
    conn = the_worked_store()
    ring = {
        "name": "Ring push-up",
        "load_mode": "bodyweight",
        "equipment_kind": "bodyweight",
        "pattern": "horizontal_push",
        "muscles": {"primary": ["chest"], "secondary": ["triceps"]},
        "hevy_title": "Ring Push Up",
    }
    draft = a_draft(
        a_session("push", a_line("custom_ring_push_up", start_load=None)),
        exercise={"custom_ring_push_up": ring, "custom_hollow_hold": {"hevy_title": "Hollow"}},
    )

    run(conn, toml(draft))

    stored = exercises.get(conn, "custom_ring_push_up")
    assert stored is not None and (stored["source"], stored["hevy_template_id"]) == ("draft", None)
    hollow = exercises.get(conn, "custom_hollow_hold")
    assert hollow is not None and (hollow["hevy_title"], hollow["hevy_template_id"]) == (
        "Hollow",
        "C-0005",
    )


def test_a_new_declared_exercise_missing_a_library_column_is_invalid() -> None:
    draft = a_draft(
        a_session("push", a_line("custom_ring_push_up", start_load=None)),
        exercise={"custom_ring_push_up": {"name": "Ring push-up", "load_mode": "bodyweight"}},
    )

    with pytest.raises(Invalid) as refused:
        run(the_worked_store(), toml(draft))

    assert refused.value.code == "invalid_argument"


def test_a_declared_exercise_with_malformed_muscles_writes_nothing() -> None:
    conn = the_worked_store()
    ring = {
        "name": "Ring push-up",
        "load_mode": "bodyweight",
        "equipment_kind": "bodyweight",
        "pattern": "horizontal_push",
        "muscles": "chest",
        "hevy_title": "Ring Push Up",
    }
    draft = a_draft(
        a_session("push", a_line("custom_ring_push_up", start_load=None)),
        exercise={"custom_ring_push_up": ring},
    )

    with pytest.raises(Invalid) as refused:
        run(conn, toml(draft))

    assert refused.value.code == "invalid_argument"
    assert exercises.get(conn, "custom_ring_push_up") is None
    assert conn.execute("SELECT count(*) FROM program_version").fetchone()[0] == 0


def test_a_surplus_phase_fills_the_upper_half_of_the_dose_band() -> None:
    conn = a_library_store()
    a_goal(conn)
    a_phase(conn, "surplus")

    run(conn, toml(a_draft()))

    row = conn.execute("SELECT dose FROM program_version").fetchone()
    assert json.loads(row[0])["per_muscle"] == 15


def a_store_with_bench_history(*, set_type: str = "working", voided: bool = False) -> Connection:
    conn = the_worked_store()
    with conn:
        exercises.update(conn, "bb_bench_press", {"hevy_template_id": "T-BENCH"})
    a_logged_workout(conn, "h-1", "2026-10-20", ("T-BENCH", ((62.5, 8, 8),)), set_type=set_type)
    if voided:
        an_annotation(conn, "a-0001", "void", "workout:h-1/bb_bench_press")
    return conn


def test_a_logged_working_set_waives_the_start_load() -> None:
    draft = toml(a_draft(a_session("push", a_line(start_load=None))))

    assert run(a_store_with_bench_history(), draft, dry_run=True).version_id == "pv-1"


@pytest.mark.parametrize(
    "history", [{"voided": True}, {"set_type": "test"}], ids=["voided", "test_only"]
)
def test_history_that_resolves_to_no_exposure_still_needs_a_start_load(
    history: dict[str, Any],
) -> None:
    draft = toml(a_draft(a_session("push", a_line(start_load=None))))

    with pytest.raises(Invalid) as refused:
        run(a_store_with_bench_history(**history), draft, dry_run=True)

    assert refused.value.code == "start_load_missing"


EVERY_DAY = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def test_the_worked_draft_raises_one_warning_left_by_its_acknowledgement() -> None:
    result = run(the_worked_store(), WORKED_DRAFT_COMPLETE, available_days=EVERY_DAY)

    assert [(flag.key, flag.left is not None) for flag in result.warnings] == [
        ("scheme_off_emphasis@line:a-sat-pull/pull_up", True)
    ]
    assert result.acknowledgements == (
        AcknowledgeEntry(
            "scheme_off_emphasis@line:a-sat-pull/pull_up",
            "coach_judgement",
            "The pull-up progresses through the assistance ladder and negatives; "
            "the weekly single is the measure.",
            result.warnings[0].params_hash,
        ),
    )


def keys(result: AdoptResult) -> list[str]:
    return [flag.key for flag in result.warnings]


def test_the_acknowledgements_are_frozen_on_the_version_and_read_back_by_the_no_op() -> None:
    conn = the_worked_store()
    adopted = run(conn, WORKED_DRAFT_COMPLETE, available_days=EVERY_DAY)

    again = run(conn, WORKED_DRAFT_COMPLETE, available_days=EVERY_DAY)

    assert programs.acknowledgements(conn, "pv-1") == adopted.acknowledgements
    assert again.no_op and again.acknowledgements == adopted.acknowledgements


def test_a_dry_run_freezes_nothing() -> None:
    conn = the_worked_store()

    run(conn, WORKED_DRAFT_COMPLETE, dry_run=True)

    assert programs.acknowledgements(conn, "pv-1") == ()


def test_a_strength_version_under_a_goal_with_no_priority_lifts_is_refused() -> None:
    conn = a_library_store()
    a_goal(conn, "strength", ())

    with pytest.raises(Invalid) as refused:
        run(conn, toml(a_draft(emphasis="strength")))

    assert refused.value.code == "priority_lifts_required"
    assert programs.latest(conn) is None


def test_a_maintenance_version_under_a_hypertrophy_goal_warns_and_adopts() -> None:
    conn = the_worked_store()

    result = run(conn, toml(a_draft(emphasis="maintenance")))

    assert "emphasis_off_goal@version:pv-1" in keys(result)
    assert show(conn, units="lb", zone=datetime.UTC).emphasis == "maintenance"


def test_a_session_outside_the_available_days_warns_session_on_unavailable_day() -> None:
    draft = toml(a_draft(a_session("push"), a_session("pull", a_line("bb_bent_over_row"))))

    result = run(the_worked_store(), draft, available_days=["monday", "friday"])

    [flag] = [f for f in result.warnings if f.code == "session_on_unavailable_day"]
    assert (flag.key, flag.params) == (
        "session_on_unavailable_day@session:pull",
        {"session_id": "pull", "weekday": "wednesday", "available_days": ["monday", "friday"]},
    )


def test_a_start_load_beside_logged_history_warns_start_load_ignored() -> None:
    result = run(a_store_with_bench_history(), toml(a_draft()), dry_run=True)

    [flag] = [f for f in result.warnings if f.code == "start_load_ignored"]
    assert (flag.key, flag.params) == (
        "start_load_ignored@line:push/bb_bench_press",
        {"start_load": 60, "last_exposure_load": 137.79, "exposure": "exposure:h-1/bb_bench_press"},
    )


def test_a_redesign_dropping_a_mapped_session_warns_session_retired_and_block_open() -> None:
    conn = the_worked_store()
    run(conn, rotation_draft())
    a_mapped_routine(conn, "pull", "r-pull", updated_at="2026-10-01T00:00:00Z")

    result = run(conn, toml(a_draft()))

    flags = {flag.code: (flag.key, flag.params) for flag in result.warnings}
    assert flags["session_retired"] == (
        "session_retired@version:pv-2",
        {"session_id": "pull", "routine_id": "r-pull"},
    )
    assert flags["block_open_at_redesign"] == (
        "block_open_at_redesign@version:pv-2",
        {"block_id": "b-2026-10-30", "hard_weeks": 0},
    )


def test_an_acknowledgement_whose_params_hash_moved_leaves_nothing_and_freezes_nothing() -> None:
    conn = the_worked_store()
    stale = WORKED_DRAFT_COMPLETE.replace(
        'flag = "scheme_off_emphasis@line:a-sat-pull/pull_up"',
        'flag = "scheme_off_emphasis@line:a-sat-pull/pull_up"\nparams_hash = "sha256:'
        + "0" * 64
        + '"',
    )

    result = run(conn, stale, available_days=EVERY_DAY)

    assert [(flag.key, flag.left) for flag in result.warnings] == [
        ("scheme_off_emphasis@line:a-sat-pull/pull_up", None)
    ]
    assert result.acknowledgements == () == programs.acknowledgements(conn, "pv-1")


def off_band_dose(*acknowledged: str) -> str:
    dose = "[dose]\nper_muscle = 10\n[dose.lift]\nbb_bench_press = 4\npull_up = 1\n\n[[session]]"
    entries = "".join(
        f'\n[[acknowledge]]\nflag = "{key}"\nbecause = "coach_judgement"\ntext = "Rungs."\n'
        for key in acknowledged
    )
    return WORKED_DRAFT_COMPLETE.replace("[[session]]", dose, 1) + entries


def test_acknowledging_one_off_band_dose_target_leaves_the_other_standing() -> None:
    result = run(
        the_worked_store(),
        off_band_dose("dose_off_band@dose:pv-1/pull_up"),
        available_days=EVERY_DAY,
        dry_run=True,
    )

    dose = {f.key: f.left is not None for f in result.warnings if f.code == "dose_off_band"}
    assert dose == {
        "dose_off_band@dose:pv-1/bb_bench_press": False,
        "dose_off_band@dose:pv-1/pull_up": True,
    }


def test_a_draft_with_every_off_band_dose_target_acknowledged_adopts() -> None:
    conn = the_worked_store()
    both = ("dose_off_band@dose:pv-1/bb_bench_press", "dose_off_band@dose:pv-1/pull_up")

    result = run(conn, off_band_dose(*both), available_days=EVERY_DAY)

    assert [f.key for f in result.warnings if f.left is None] == []
    frozen = [entry.flag for entry in programs.acknowledgements(conn, "pv-1")]
    assert set(both) <= set(frozen)


def test_a_version_wide_dose_acknowledgement_is_refused_naming_the_dose_keys() -> None:
    with pytest.raises(Invalid) as refused:
        run(
            the_worked_store(),
            off_band_dose("dose_off_band@version:pv-1"),
            available_days=EVERY_DAY,
        )

    [violation] = cast(list[dict[str, Any]], refused.value.details["violations"])
    assert violation["code"] == "acknowledgement_unmatched"
    assert violation["message"].endswith(
        "dose_off_band@dose:pv-1/bb_bench_press, dose_off_band@dose:pv-1/pull_up"
    )


def test_a_stale_acknowledgement_is_refused_as_acknowledgement_unmatched() -> None:
    stale = WORKED_DRAFT_COMPLETE.replace("a-sat-pull/pull_up", "b-sat-push/bb_bench_press")

    with pytest.raises(Invalid) as refused:
        run(the_worked_store(), stale, available_days=EVERY_DAY)

    assert refused.value.code == "acknowledgement_unmatched"


def test_a_carried_acknowledgement_leaves_nothing_once_its_warning_params_change() -> None:
    conn = the_worked_store()
    run(conn, WORKED_DRAFT_COMPLETE, available_days=EVERY_DAY)
    draft = tomllib.loads(drafted(conn, available_days=EVERY_DAY))
    [pull] = [s for s in draft["session"] if s["id"] == "a-sat-pull"]
    [line] = [x for x in pull["line"] if x["exercise"] == "pull_up"]
    line["sets"] = [{"count": 3, "reps": [8, 12], "rpe": 8}]
    line["scheme"] = {"name": "double_progression"}

    result = run(conn, toml(draft), available_days=EVERY_DAY)

    [flag] = [f for f in result.warnings if f.code == "scheme_off_emphasis"]
    assert (flag.key, flag.params["scheme"], flag.left) == (
        "scheme_off_emphasis@line:a-sat-pull/pull_up",
        "double_progression",
        None,
    )
    assert result.acknowledgements == () == programs.acknowledgements(conn, "pv-2")


def test_a_carried_acknowledgement_still_leaves_its_unchanged_warning() -> None:
    conn = the_worked_store()
    adopted = run(conn, WORKED_DRAFT_COMPLETE, available_days=EVERY_DAY)

    again = run(conn, drafted(conn, available_days=EVERY_DAY), available_days=EVERY_DAY)

    assert again.version_id == "pv-2"
    assert again.acknowledgements == adopted.acknowledgements
    assert programs.acknowledgements(conn, "pv-2") == adopted.acknowledgements


def test_a_left_version_warning_re_adopts_from_show_draft_under_the_next_version() -> None:
    conn = the_worked_store()
    draft = a_draft(emphasis="maintenance")
    draft["acknowledge"] = [
        {
            "flag": "emphasis_off_goal@version:pv-1",
            "because": "coach_judgement",
            "text": "A maintenance block while travelling.",
        }
    ]
    adopted = run(conn, toml(draft))

    again = run(conn, drafted(conn))

    [left] = [f for f in again.warnings if f.code == "emphasis_off_goal"]
    assert left.key == "emphasis_off_goal@version:pv-2"
    assert left.left is not None and left.left.text == "A maintenance block while travelling."
    [entry] = programs.acknowledgements(conn, "pv-2")
    assert (entry.flag, entry.params_hash) == (
        "emphasis_off_goal@version:pv-2",
        adopted.acknowledgements[0].params_hash,
    )


def test_dose_acknowledgements_re_adopt_from_show_draft_under_the_next_version() -> None:
    conn = the_worked_store()
    both = ("dose_off_band@dose:pv-1/bb_bench_press", "dose_off_band@dose:pv-1/pull_up")
    adopted = run(conn, off_band_dose(*both), available_days=EVERY_DAY)

    again = run(conn, drafted(conn, available_days=EVERY_DAY), available_days=EVERY_DAY)

    dose = {f.key: f.left is not None for f in again.warnings if f.code == "dose_off_band"}
    assert dose == {
        "dose_off_band@dose:pv-2/bb_bench_press": True,
        "dose_off_band@dose:pv-2/pull_up": True,
    }
    hashes = {e.flag: e.params_hash for e in adopted.acknowledgements}
    frozen = {e.flag: e.params_hash for e in programs.acknowledgements(conn, "pv-2")}
    assert {k: frozen[k.replace("pv-1", "pv-2")] for k in both} == {k: hashes[k] for k in both}


def with_pull_up_counting(*variants: str, acknowledge: str = "") -> str:
    counts = ", ".join(f'"{v}"' for v in variants)
    return (
        WORKED_DRAFT_COMPLETE
        + f"""
[dose]
per_muscle = 10

[dose.lift]
bb_bench_press = 8
pull_up = {{ sets = 8, counts = [{counts}] }}
"""
        + acknowledge
    )


def test_a_pull_up_counting_its_negatives_and_band_pull_ups_adopts_inside_the_band() -> None:
    conn = the_worked_store()

    result = run(
        conn, with_pull_up_counting("negative_pull_up", "band_pull_up"), available_days=EVERY_DAY
    )

    assert keys(result) == ["scheme_off_emphasis@line:a-sat-pull/pull_up"]
    row = conn.execute("SELECT dose FROM program_version WHERE id = 'pv-1'").fetchone()
    assert json.loads(row[0])["lift"] == {
        "bb_bench_press": 8,
        "pull_up": {"sets": 8, "counts": ["negative_pull_up", "band_pull_up"]},
    }


def test_a_lat_pulldown_counts_toward_the_pull_up_and_a_fly_warns() -> None:
    pulldown = run(
        the_worked_store(), with_pull_up_counting("lat_pulldown"), available_days=EVERY_DAY
    )
    fly = run(the_worked_store(), with_pull_up_counting("db_fly"), available_days=EVERY_DAY)

    assert [k for k in keys(pulldown) if k.startswith("counted_variant_off_pattern")] == []
    assert "counted_variant_off_pattern@counted_variant:pv-1/pull_up/db_fly" in keys(fly)


def test_an_acknowledgement_leaves_counted_variant_off_pattern_on_its_variant() -> None:
    entry = """
[[acknowledge]]
flag = "counted_variant_off_pattern@counted_variant:pv-1/pull_up/db_fly"
because = "coach_judgement"
text = "Counted on purpose."
"""
    result = run(
        the_worked_store(),
        with_pull_up_counting("db_fly", acknowledge=entry),
        available_days=EVERY_DAY,
    )

    [flag] = [f for f in result.warnings if f.code == "counted_variant_off_pattern"]
    assert flag.left is not None
    assert flag.params["variant"] == "db_fly"


def test_a_version_wide_counted_variant_acknowledgement_is_refused_naming_the_new_key() -> None:
    old = "counted_variant_off_pattern@version:pv-1"
    entry = f'\n[[acknowledge]]\nflag = "{old}"\nbecause = "coach_judgement"\ntext = "x"\n'

    with pytest.raises(Invalid) as refused:
        run(
            the_worked_store(),
            with_pull_up_counting("db_fly", acknowledge=entry),
            available_days=EVERY_DAY,
        )

    [violation] = cast(list[dict[str, Any]], refused.value.details["violations"])
    assert violation["code"] == "acknowledgement_unmatched"
    assert violation["params"] == {"flag_key": old, "flag_keys": [old]}
    assert violation["message"].endswith(
        "acknowledge each counted variant on its own key: "
        "counted_variant_off_pattern@counted_variant:pv-1/pull_up/db_fly"
    )


def test_two_stale_acknowledgements_are_refused_as_one_violation_naming_both() -> None:
    keys = ("emphasis_off_goal@version:pv-1", "priority_lift_absent@priority_lift:pv-1/pull_up")
    entries = "".join(
        f'\n[[acknowledge]]\nflag = "{key}"\nbecause = "coach_judgement"\ntext = "x"\n'
        for key in keys
    )

    with pytest.raises(Invalid) as refused:
        run(the_worked_store(), WORKED_DRAFT_COMPLETE + entries, available_days=EVERY_DAY)

    violations = cast(list[dict[str, Any]], refused.value.details["violations"])
    assert [(v["code"], v["params"]["flag_keys"]) for v in violations] == [
        ("acknowledgement_unmatched", list(keys))
    ]


def test_show_holds_each_ladder_line_with_its_session_and_its_standing_rung() -> None:
    conn = a_ladder_program()
    record(conn, ladder_rung_decision(2).encode(), file="d.toml", clock=FixedClock())

    [shown] = show(conn, units="lb", zone=datetime.UTC).ladders

    assert (shown.line.session_id, shown.line.exercise) == ("lower", "dead_bug")
    assert [rung.standing for rung in shown.rungs] == [False, True, False]


def test_the_balance_board_ladder_adopts_with_its_declared_stances_and_re_adopts_unchanged() -> (
    None
):
    conn = the_worked_store()

    adopted = run(conn, BALANCE_STANCES_DRAFT)
    text = drafted(conn)
    dry = run(conn, text, dry_run=True)

    assert adopted.version_id == "pv-1"
    assert exercises.get(conn, "custom_balance_board_one_foot_eyes_closed") is not None
    [shown] = show(conn, units="lb", zone=datetime.UTC).ladders
    assert shown.line.session_id == "daily-balance"
    assert [rung.standing for rung in shown.rungs] == [True, False, False, False, False]
    assert dry.diff.empty


def with_scheme_changed_and_acknowledged(text: str) -> bytes:
    draft = tomllib.loads(text)
    [lower] = [s for s in draft["session"] if s["id"] == "a-mon-lower"]
    [lunge] = [x for x in lower["line"] if x["exercise"] == "db_lunge"]
    lunge["scheme"] = {"name": "linear"}
    draft["acknowledge"] = [
        *draft.get("acknowledge", []),
        {
            "flag": "scheme_change_off_signal@line:a-mon-lower/db_lunge",
            "because": "coach_judgement",
            "text": "Linear while the lunge groove settles.",
        },
    ]
    return toml(draft)


def test_show_draft_leaves_out_a_scheme_change_acknowledgement_and_dry_adopts_clean() -> None:
    conn = the_worked_store()
    run(conn, WORKED_DRAFT_COMPLETE, available_days=EVERY_DAY)
    changed = run(
        conn, with_scheme_changed_and_acknowledged(drafted(conn)), available_days=EVERY_DAY
    )

    text = drafted(conn, available_days=EVERY_DAY)
    dry = run(conn, text, dry_run=True, available_days=EVERY_DAY)

    assert "scheme_change_off_signal@line:a-mon-lower/db_lunge" in {
        e.flag for e in changed.acknowledgements
    }
    assert "scheme_change_off_signal" not in text
    assert dry.diff.empty


def test_show_draft_carries_a_content_acknowledgement_the_shown_version_still_raises() -> None:
    conn = the_worked_store()
    run(conn, WORKED_DRAFT_COMPLETE, available_days=EVERY_DAY)
    run(conn, with_scheme_changed_and_acknowledged(drafted(conn)), available_days=EVERY_DAY)

    flags = [
        e["flag"] for e in tomllib.loads(drafted(conn, available_days=EVERY_DAY))["acknowledge"]
    ]

    assert "scheme_off_emphasis@line:a-sat-pull/pull_up" in flags


def test_a_stale_entry_added_to_a_show_draft_is_still_acknowledgement_unmatched() -> None:
    conn = the_worked_store()
    run(conn, WORKED_DRAFT_COMPLETE, available_days=EVERY_DAY)
    run(conn, with_scheme_changed_and_acknowledged(drafted(conn)), available_days=EVERY_DAY)
    draft = tomllib.loads(drafted(conn, available_days=EVERY_DAY))
    stale = "scheme_change_off_signal@line:a-mon-lower/db_lunge"
    draft["acknowledge"].append({"flag": stale, "because": "coach_judgement", "text": "Stale."})

    with pytest.raises(Invalid) as refused:
        run(conn, toml(draft), dry_run=True, available_days=EVERY_DAY)

    assert refused.value.code == "acknowledgement_unmatched"
    [violation] = cast(list[dict[str, Any]], refused.value.details["violations"])
    assert violation["params"]["flag_keys"] == [stale]
