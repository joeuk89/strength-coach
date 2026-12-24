import json
import sqlite3
from collections.abc import Mapping
from pathlib import Path

import pytest
from support.chains import TEMPORARY
from support.seeded_rows import SEEDED_MUSCLES, a_store_seeded_at

from coach.core.goal import Milestone, Target
from coach.store import exercises, goals, week_plans
from coach.store.catalogue import seed_catalogue
from coach.store.chain import ENGINE, Chain, Migrated, migrate
from coach.store.connection import connect, schema_version
from coach.store.export import export
from coach.store.rebuild import Rebuilt, rebuild_missing


def at_version(chain: Chain, version: int) -> sqlite3.Connection:
    conn = connect(":memory:")
    conn.executescript(chain.ddl(version))
    conn.execute(f"PRAGMA user_version = {version}")
    return conn


def schema_of(conn: sqlite3.Connection) -> list[tuple[str, str, str]]:
    return conn.execute(
        "SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()


def an_export_dir(tmp_path: Path, files: Mapping[str, str]) -> Path:
    export_dir = tmp_path / "export"
    export_dir.mkdir()
    for name, text in files.items():
        (export_dir / name).write_text(text, encoding="utf-8")
    return export_dir


def a_v1_store_with_rows() -> sqlite3.Connection:
    conn = at_version(TEMPORARY, 1)
    with conn:
        conn.execute("INSERT INTO kind VALUES ('k1', 'a'), ('k2', 'b')")
        conn.execute("INSERT INTO item VALUES ('i1', 'k1'), ('i2', 'k2')")
    return conn


@pytest.mark.parametrize("chain", [ENGINE, TEMPORARY], ids=["engine", "temporary"])
def test_every_frozen_ddl_migrates_to_the_current_schema(chain: Chain) -> None:
    current = schema_of(at_version(chain, chain.version))
    for version in range(1, chain.version):
        conn = at_version(chain, version)

        migrate(conn, chain)

        assert schema_version(conn) == chain.version
        assert schema_of(conn) == current


def test_the_engine_carries_one_frozen_ddl_per_past_version() -> None:
    assert set(ENGINE.frozen) == set(range(1, ENGINE.version))


def test_a_migration_moves_the_version_and_keeps_every_row() -> None:
    conn = a_v1_store_with_rows()

    migrated = migrate(conn, TEMPORARY)

    assert migrated == Migrated(from_version=1, to_version=2, steps=("m0001",))
    assert schema_version(conn) == 2
    assert conn.execute("SELECT * FROM item_label ORDER BY id").fetchall() == [
        ("i1", "a"),
        ("i2", "b"),
    ]


def test_a_check_change_rebuilds_the_table_under_the_new_check_with_foreign_keys_on() -> None:
    conn = a_v1_store_with_rows()

    migrate(conn, TEMPORARY)

    conn.execute("INSERT INTO kind VALUES ('k3', 'c')")
    assert conn.execute("PRAGMA foreign_keys").fetchone() == (1,)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO item VALUES ('i3', 'no_such_kind')")


def test_a_store_at_the_current_version_runs_no_migration() -> None:
    conn = at_version(TEMPORARY, 2)

    assert migrate(conn, TEMPORARY) == Migrated(from_version=2, to_version=2, steps=())


def test_a_failing_migration_leaves_the_version_and_the_rows_as_they_were() -> None:
    def breaks(conn: sqlite3.Connection) -> None:
        conn.execute("DELETE FROM item")
        raise RuntimeError("migration failed")

    broken = Chain(current=TEMPORARY.current, frozen=TEMPORARY.frozen, steps=(breaks,))
    conn = a_v1_store_with_rows()

    with pytest.raises(RuntimeError):
        migrate(conn, broken)

    assert schema_version(conn) == 1
    assert conn.execute("SELECT count(*) FROM item").fetchone() == (2,)
    assert conn.execute("PRAGMA foreign_keys").fetchone() == (1,)


def test_a_migration_that_orphans_a_row_is_rolled_back() -> None:
    def orphans(conn: sqlite3.Connection) -> None:
        conn.execute("DELETE FROM kind WHERE id = 'k1'")

    broken = Chain(current=TEMPORARY.current, frozen=TEMPORARY.frozen, steps=(orphans,))
    conn = a_v1_store_with_rows()

    with pytest.raises(sqlite3.IntegrityError):
        migrate(conn, broken)

    assert schema_version(conn) == 1
    assert conn.execute("SELECT count(*) FROM kind").fetchone() == (2,)


def test_an_export_at_version_n_rebuilds_through_the_frozen_ddl_and_migrates_with_identical_rows(
    tmp_path: Path,
) -> None:
    files = export(a_v1_store_with_rows(), "0.3.0").files
    database = tmp_path / "coach.db"

    rebuilt = rebuild_missing(database, an_export_dir(tmp_path, files), TEMPORARY)

    assert rebuilt == Rebuilt(schema_version=1)
    conn = connect(database)
    assert schema_version(conn) == 2
    again = export(conn, "0.3.0").files
    assert {n: t for n, t in again.items() if n != "manifest.json"} == {
        n: t for n, t in files.items() if n != "manifest.json"
    }
    assert '"schema_version": 2' in again["manifest.json"]


V1_DECISION = (
    "INSERT INTO decision (id, kind, params, because, text, draft_hash, recorded_at) "
    "VALUES (?, ?, '{}', ?, 'agreed', 'sha256:x', '2026-10-30T12:00:00Z')"
)


def test_m0001_keeps_every_decision_and_takes_ladder_rung_and_the_reason_progress() -> None:
    conn = at_version(ENGINE, 1)
    with conn:
        conn.execute(V1_DECISION, ("d-0001", "against_research", "coach_judgement"))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(V1_DECISION, ("d-0002", "ladder_rung", "progress"))

    migrate(conn)

    with conn:
        conn.execute(V1_DECISION, ("d-0002", "ladder_rung", "progress"))
    assert conn.execute(
        "SELECT id, kind, because FROM decision_in_force ORDER BY id"
    ).fetchall() == [
        ("d-0001", "against_research", "coach_judgement"),
        ("d-0002", "ladder_rung", "progress"),
    ]


def with_unpositioned_prescriptions(conn: sqlite3.Connection) -> sqlite3.Connection:
    """Rows as a store below version 3 holds them, written out of exercise order."""
    with conn:
        conn.execute(
            "INSERT INTO session VALUES ('lower', 'pv-1'), ('upper', 'pv-1'), ('core', 'pv-1')"
        )
        for id_ in ("ab_wheel", "bb_back_squat", "bb_bench_press"):
            conn.execute(
                "INSERT INTO exercise (id, name, load_mode, equipment_kind, pattern, muscles, "
                "source) VALUES (?, ?, 'total', 'barbell', 'squat', '{}', 'catalogue')",
                (id_, id_),
            )
        for plan, status in (("wp-2026-11-02", "superseded"), ("wp-2026-11-02-2", "approved")):
            conn.execute(
                "INSERT INTO week_plan (id, week, position, status, approved_at, write_plan_hash, "
                "draft_hash, recorded_at) VALUES (?, '2026-11-02', 'A', ?, "
                "'2026-11-01T08:00:00Z', 'sha256:w', 'sha256:d', '2026-11-01T08:00:00Z')",
                (plan, status),
            )
        for plan, session, day, exercise in (
            ("wp-2026-11-02", "lower", "2026-11-02", "bb_bench_press"),
            ("wp-2026-11-02", "core", "2026-11-02", "bb_back_squat"),
            ("wp-2026-11-02", "lower", "2026-11-02", "ab_wheel"),
            ("wp-2026-11-02", "lower", "2026-11-02", "bb_back_squat"),
            ("wp-2026-11-02", "lower", "2026-11-05", "bb_bench_press"),
            ("wp-2026-11-02", "upper", "2026-11-03", "bb_bench_press"),
            ("wp-2026-11-02-2", "lower", "2026-11-02", "bb_bench_press"),
        ):
            conn.execute(
                "INSERT INTO prescription (plan_id, session_id, date, exercise_id, set_groups, "
                "derived_from, steps, flags, change) "
                "VALUES (?, ?, ?, ?, '[]', 'start_load', '[]', '[]', 'held')",
                (plan, session, day, exercise),
            )
    return conn


def positions(
    conn: sqlite3.Connection, plan_id: str = "wp-2026-11-02"
) -> list[tuple[object, object, object, object]]:
    return [
        (r["session_id"], r["date"], r["exercise_id"], r["position"])
        for r in week_plans.prescriptions(conn, plan_id)
    ]


NUMBERED_ACROSS_THE_PLAN = [
    ("core", "2026-11-02", "bb_back_squat", 1),
    ("lower", "2026-11-02", "ab_wheel", 2),
    ("lower", "2026-11-02", "bb_back_squat", 3),
    ("lower", "2026-11-02", "bb_bench_press", 4),
    ("upper", "2026-11-03", "bb_bench_press", 5),
    ("lower", "2026-11-05", "bb_bench_press", 6),
]


def test_m0002_numbers_a_v2_stores_rows_across_each_plan_in_the_order_readers_showed_them() -> None:
    conn = with_unpositioned_prescriptions(at_version(ENGINE, 2))

    migrated = migrate(conn)

    assert migrated.steps == tuple(f"m{n:04d}" for n in range(2, 12))
    assert positions(conn) == NUMBERED_ACROSS_THE_PLAN
    assert positions(conn, "wp-2026-11-02-2") == [("lower", "2026-11-02", "bb_bench_press", 1)]


def test_a_v1_store_with_prescriptions_migrates_through_every_step() -> None:
    conn = with_unpositioned_prescriptions(at_version(ENGINE, 1))

    migrated = migrate(conn)

    assert migrated.steps == tuple(f"m{n:04d}" for n in range(1, 12))
    assert positions(conn) == NUMBERED_ACROSS_THE_PLAN


def test_a_migrated_prescription_table_has_a_fresh_stores_definition() -> None:
    conn = with_unpositioned_prescriptions(at_version(ENGINE, 2))
    fresh = at_version(ENGINE, ENGINE.version)

    migrate(conn)

    definition = "SELECT sql FROM sqlite_master WHERE name = 'prescription'"
    assert conn.execute(definition).fetchall() == fresh.execute(definition).fetchall()


def test_an_export_written_at_v2_rebuilds_with_its_prescriptions_numbered(tmp_path: Path) -> None:
    files = export(with_unpositioned_prescriptions(at_version(ENGINE, 2)), "0.6.0").files
    assert "position" not in json.loads(files["prescription.jsonl"].splitlines()[0])
    database = tmp_path / "coach.db"

    rebuilt = rebuild_missing(database, an_export_dir(tmp_path, files))

    assert rebuilt == Rebuilt(schema_version=2)
    conn = connect(database)
    assert schema_version(conn) == ENGINE.version
    assert positions(conn) == NUMBERED_ACROSS_THE_PLAN
    first = json.loads(export(conn, "0.6.0").files["prescription.jsonl"].splitlines()[0])
    assert list(first)[:5] == ["plan_id", "session_id", "date", "exercise_id", "position"]


def a_v4_store_with_prescriptions() -> sqlite3.Connection:
    conn = with_unpositioned_prescriptions(at_version(ENGINE, 2))
    migrate(conn, Chain(current=ENGINE.ddl(4), frozen=ENGINE.frozen, steps=ENGINE.steps[:3]))
    return conn


def test_m0004_gives_a_v4_stores_rows_no_rung_and_keeps_the_rest() -> None:
    conn = a_v4_store_with_prescriptions()

    migrated = migrate(conn)

    assert migrated.steps == (
        "m0004",
        "m0005",
        "m0006",
        "m0007",
        "m0008",
        "m0009",
        "m0010",
        "m0011",
    )
    assert positions(conn) == NUMBERED_ACROSS_THE_PLAN
    assert {r["rung"] for r in week_plans.prescriptions(conn, "wp-2026-11-02")} == {None}


def test_an_export_written_at_v4_rebuilds_with_no_rung_on_its_rows(tmp_path: Path) -> None:
    files = export(a_v4_store_with_prescriptions(), "0.7.0").files
    database = tmp_path / "coach.db"

    rebuilt = rebuild_missing(database, an_export_dir(tmp_path, files))

    assert rebuilt == Rebuilt(schema_version=4)
    conn = connect(database)
    assert schema_version(conn) == ENGINE.version
    assert positions(conn) == NUMBERED_ACROSS_THE_PLAN
    assert {r["rung"] for r in week_plans.prescriptions(conn, "wp-2026-11-02")} == {None}


def a_v5_store_with_prescriptions() -> sqlite3.Connection:
    conn = with_unpositioned_prescriptions(at_version(ENGINE, 2))
    migrate(conn, Chain(current=ENGINE.ddl(5), frozen=ENGINE.frozen, steps=ENGINE.steps[:4]))
    with conn:
        conn.execute("UPDATE prescription SET rung = 2 WHERE plan_id = 'wp-2026-11-02-2'")
    return conn


def another_row_at_position_1(conn: sqlite3.Connection) -> None:
    with conn:
        conn.execute(
            "INSERT INTO prescription (plan_id, session_id, date, exercise_id, position, "
            "set_groups, derived_from, steps, flags, change) VALUES ('wp-2026-11-02', 'upper', "
            "'2026-11-06', 'ab_wheel', 1, '[]', 'start_load', '[]', '[]', 'held')"
        )


def assert_a_second_row_at_position_1_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(
        sqlite3.IntegrityError, match=r"prescription\.plan_id, prescription\.position"
    ):
        another_row_at_position_1(conn)


def test_m0005_keeps_a_v5_stores_rows_and_refuses_a_second_row_at_one_position_in_a_plan() -> None:
    conn = a_v5_store_with_prescriptions()
    another_row_at_position_1(conn)
    with conn:
        conn.execute("DELETE FROM prescription WHERE date = '2026-11-06'")

    migrated = migrate(conn)

    assert migrated.steps == ("m0005", "m0006", "m0007", "m0008", "m0009", "m0010", "m0011")
    assert schema_version(conn) == ENGINE.version
    assert positions(conn) == NUMBERED_ACROSS_THE_PLAN
    assert positions(conn, "wp-2026-11-02-2") == [("lower", "2026-11-02", "bb_bench_press", 1)]
    assert {r["rung"] for r in week_plans.prescriptions(conn, "wp-2026-11-02-2")} == {2}
    assert_a_second_row_at_position_1_is_refused(conn)


def test_an_export_written_at_v5_rebuilds_with_its_rows_under_the_constraint(
    tmp_path: Path,
) -> None:
    files = export(a_v5_store_with_prescriptions(), "0.7.0").files
    database = tmp_path / "coach.db"

    rebuilt = rebuild_missing(database, an_export_dir(tmp_path, files))

    assert rebuilt == Rebuilt(schema_version=5)
    conn = connect(database)
    assert schema_version(conn) == ENGINE.version
    assert positions(conn) == NUMBERED_ACROSS_THE_PLAN
    assert {r["rung"] for r in week_plans.prescriptions(conn, "wp-2026-11-02-2")} == {2}
    assert_a_second_row_at_position_1_is_refused(conn)


V6_STATUS_SPAN = (
    "INSERT INTO status_span (id, kind, from_date, to_date, withdraws, draft_hash, recorded_at) "
    "VALUES (?, ?, ?, ?, ?, 'sha256:x', '2026-10-30T12:00:00Z')"
)
V6_SPANS = [
    ("ss-0001", "ill", "2026-10-20", "2026-10-23", None),
    ("ss-0002", "travel", "2026-10-26", None, None),
    ("ss-0003", "ill", "2026-10-20", "2026-10-23", "ss-0001"),
]


def a_v6_store_with_status_spans() -> sqlite3.Connection:
    conn = at_version(ENGINE, 6)
    with conn:
        conn.executemany(V6_STATUS_SPAN, V6_SPANS)
    return conn


def spans(conn: sqlite3.Connection) -> list[tuple[object, ...]]:
    return conn.execute(
        "SELECT id, kind, from_date, to_date, withdraws, cap_ends FROM status_span ORDER BY id"
    ).fetchall()


WITH_NO_STATED_END = [(*span, None) for span in V6_SPANS]


def test_m0006_leaves_every_existing_status_span_without_a_stated_end() -> None:
    conn = a_v6_store_with_status_spans()

    migrated = migrate(conn)

    assert migrated.steps == ("m0006", "m0007", "m0008", "m0009", "m0010", "m0011")
    assert schema_version(conn) == ENGINE.version
    assert spans(conn) == WITH_NO_STATED_END
    assert conn.execute("SELECT id FROM status_span_current").fetchall() == [("ss-0002",)]


def test_an_export_written_at_v6_rebuilds_with_no_stated_end_on_its_spans(tmp_path: Path) -> None:
    files = export(a_v6_store_with_status_spans(), "0.8.0").files
    assert "cap_ends" not in json.loads(files["status_span.jsonl"].splitlines()[0])
    database = tmp_path / "coach.db"

    rebuilt = rebuild_missing(database, an_export_dir(tmp_path, files))

    assert rebuilt == Rebuilt(schema_version=6)
    conn = connect(database)
    assert schema_version(conn) == ENGINE.version
    assert spans(conn) == WITH_NO_STATED_END
    first = json.loads(export(conn, "0.8.0").files["status_span.jsonl"].splitlines()[0])
    assert list(first)[:5] == ["id", "kind", "from_date", "to_date", "cap_ends"]


def a_v7_store_with_a_program_line() -> sqlite3.Connection:
    conn = at_version(ENGINE, 7)
    with conn:
        conn.execute(
            "INSERT INTO exercise (id, name, load_mode, equipment_kind, pattern, muscles, source) "
            "VALUES ('pull_up', 'Pull up', 'bodyweight', 'bodyweight', 'vertical_pull', '{}', "
            "'record')"
        )
        conn.execute(
            "INSERT INTO program_version VALUES ('pv-1', 1, 'Test', 'redesign', 'first', "
            "'strength', 'home', 'A', '2026-10-30', '{}', '{}', '{}', '{}', 'sha256:x', "
            "'2026-10-30T12:00:00Z')"
        )
        conn.execute("INSERT INTO session VALUES ('pull', 'pv-1')")
        conn.execute(
            "INSERT INTO program_session VALUES "
            "('pv-1', 'pull', 'Pull', 'lifting', 'core', 'weekly', NULL, 60, NULL, NULL)"
        )
        conn.execute(
            "INSERT INTO program_line VALUES ('pv-1', 'pull', 'pull_up', 1, NULL, '[]', 120, "
            "'dead hang', '{}', 10, 'a')"
        )
    return conn


def program_lines(conn: sqlite3.Connection) -> list[tuple[object, ...]]:
    return conn.execute(
        "SELECT session_id, exercise_id, position, rest_s, cues, start_load, superset, weeks "
        "FROM program_line"
    ).fetchall()


IN_EVERY_WEEK = [("pull", "pull_up", 1, 120, "dead hang", 10, "a", None)]


def test_m0007_leaves_every_existing_program_line_in_every_week() -> None:
    conn = a_v7_store_with_a_program_line()

    migrated = migrate(conn)

    assert migrated.steps == ("m0007", "m0008", "m0009", "m0010", "m0011")
    assert schema_version(conn) == ENGINE.version
    assert program_lines(conn) == IN_EVERY_WEEK
    assert schema_of(conn) == schema_of(at_version(ENGINE, ENGINE.version))


def test_an_export_written_at_v7_rebuilds_with_its_lines_in_every_week(tmp_path: Path) -> None:
    files = export(a_v7_store_with_a_program_line(), "0.10.0").files
    assert "weeks" not in json.loads(files["program_line.jsonl"].splitlines()[0])
    database = tmp_path / "coach.db"

    rebuilt = rebuild_missing(database, an_export_dir(tmp_path, files))

    assert rebuilt == Rebuilt(schema_version=7)
    conn = connect(database)
    assert schema_version(conn) == ENGINE.version
    assert program_lines(conn) == IN_EVERY_WEEK


def a_fresh_catalogue() -> sqlite3.Connection:
    conn = at_version(ENGINE, ENGINE.version)
    with conn:
        seed_catalogue(conn)
    return conn


def stored_muscles(conn: sqlite3.Connection, id_: str) -> str:
    (text,) = conn.execute("SELECT muscles FROM exercise WHERE id = ?", (id_,)).fetchone()
    return text


def holding_a_retired_muscle(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT id FROM exercise WHERE muscles LIKE '%cardio%' OR muscles LIKE '%full_body%'"
    )
    return {id_ for (id_,) in rows}


def test_m0003_gives_a_v3_stores_seeded_rows_the_muscles_the_catalogue_now_holds() -> None:
    conn = a_store_seeded_at(3)

    migrated = migrate(conn)

    assert migrated.steps == (
        "m0003",
        "m0004",
        "m0005",
        "m0006",
        "m0007",
        "m0008",
        "m0009",
        "m0010",
        "m0011",
    )
    assert stored_muscles(conn, "burpee") == '{"primary":[],"secondary":[]}'
    assert stored_muscles(conn, "jump_rope") == '{"primary":[],"secondary":["calves"]}'
    assert (
        export(conn, "0.6.0").files["exercise.jsonl"]
        == export(a_fresh_catalogue(), "0.6.0").files["exercise.jsonl"]
    )


V8_FOLLOW_UP = (
    "INSERT INTO follow_up (id, raised, text, about, draft_hash, recorded_at) "
    "VALUES (?, '2026-10-24', ?, ?, 'sha256:x', '2026-10-24T12:00:00Z')"
)
V8_FOLLOW_UPS = [
    ("f-0001", "retest the deadlift", "exercise:bb_deadlift"),
    ("f-0002", "ask about the knee", None),
]
V8_EVENT = (
    "INSERT INTO follow_up_event (id, follow_up_id, date, kind, due, text, draft_hash, "
    "recorded_at) VALUES (?, ?, ?, ?, ?, ?, 'sha256:x', '2026-10-24T12:00:00Z')"
)
V8_EVENTS = [
    ("fe-0001", "f-0001", "2026-10-24", "kept", "2026-11-14", None),
    ("fe-0002", "f-0001", "2026-11-14", "deferred", "2026-11-28", "no news yet"),
    ("fe-0003", "f-0002", "2026-10-24", "kept", "2026-10-31", None),
    ("fe-0004", "f-0002", "2026-10-31", "resolved", None, "settled"),
]


def a_v8_store_with_follow_ups() -> sqlite3.Connection:
    conn = at_version(ENGINE, 8)
    with conn:
        conn.executemany(V8_FOLLOW_UP, V8_FOLLOW_UPS)
        conn.executemany(V8_EVENT, V8_EVENTS)
    return conn


def assert_every_follow_up_kept_with_no_condition(conn: sqlite3.Connection) -> None:
    assert schema_version(conn) == ENGINE.version
    assert conn.execute("SELECT id, text, about FROM follow_up ORDER BY id").fetchall() == (
        V8_FOLLOW_UPS
    )
    assert conn.execute(
        "SELECT id, follow_up_id, date, kind, due, text, condition_kind, condition "
        "FROM follow_up_event ORDER BY id"
    ).fetchall() == [(*event, None, None) for event in V8_EVENTS]
    assert conn.execute(
        "SELECT follow_up_id, kind, due FROM follow_up_current ORDER BY follow_up_id"
    ).fetchall() == [("f-0001", "deferred", "2026-11-28"), ("f-0002", "resolved", None)]


def test_m0008_keeps_every_follow_up_event_with_its_due_date_and_no_condition() -> None:
    conn = a_v8_store_with_follow_ups()

    migrated = migrate(conn)

    assert migrated.steps == ("m0008", "m0009", "m0010", "m0011")
    assert_every_follow_up_kept_with_no_condition(conn)
    assert schema_of(conn) == schema_of(at_version(ENGINE, ENGINE.version))


def test_an_export_written_at_v8_rebuilds_with_no_condition_on_its_follow_ups(
    tmp_path: Path,
) -> None:
    files = export(a_v8_store_with_follow_ups(), "0.10.0").files
    assert "condition" not in json.loads(files["follow_up_event.jsonl"].splitlines()[0])
    database = tmp_path / "coach.db"

    rebuilt = rebuild_missing(database, an_export_dir(tmp_path, files))

    assert rebuilt == Rebuilt(schema_version=8)
    assert_every_follow_up_kept_with_no_condition(connect(database))


@pytest.mark.parametrize(
    ("kind", "due", "condition_kind", "condition"),
    [
        ("kept", "2026-11-14", "athletes_word", '{"text":"when the shoulder feels ready"}'),
        ("kept", None, "athletes_word", None),
        ("kept", None, None, "{}"),
        ("kept", None, "when_ready", "{}"),
        ("deferred", None, None, None),
    ],
)
def test_the_store_refuses_a_follow_up_event_off_its_shape(
    kind: str, due: str | None, condition_kind: str | None, condition: str | None
) -> None:
    conn = a_v8_store_with_follow_ups()
    migrate(conn)

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute(
            "INSERT INTO follow_up_event (id, follow_up_id, date, kind, due, condition_kind, "
            "condition, draft_hash, recorded_at) "
            "VALUES ('fe-0009', 'f-0001', '2026-12-01', ?, ?, ?, ?, 'sha256:x', 'now')",
            (kind, due, condition_kind, condition),
        )


def test_the_nine_seeded_rows_are_the_only_ones_a_v3_store_holds_with_a_retired_muscle() -> None:
    conn = a_store_seeded_at(3)

    assert holding_a_retired_muscle(conn) == set(SEEDED_MUSCLES)
    migrate(conn)
    assert holding_a_retired_muscle(conn) == set()


@pytest.mark.parametrize(
    "written",
    [
        {"primary": ["cardio"], "secondary": ["calves"]},
        {"secondary": ["calves"], "primary": ["cardio"]},
    ],
    ids=["spaced_as_adopt_writes_it", "keys_in_the_drafts_order"],
)
def test_m0003_matches_a_seeded_row_on_its_value_not_its_text(
    written: dict[str, list[str]],
) -> None:
    conn = a_store_seeded_at(3)
    with conn:
        exercises.update(conn, "jump_rope", {"muscles": written})
    assert stored_muscles(conn, "jump_rope") != SEEDED_MUSCLES["jump_rope"]

    migrate(conn)

    assert stored_muscles(conn, "jump_rope") == '{"primary":[],"secondary":["calves"]}'


@pytest.mark.parametrize(
    ("id_", "edited"),
    [
        ("burpee", {"primary": ["abdominals"], "secondary": []}),
        ("jump_rope", {"primary": ["cardio"], "secondary": []}),
        ("running", {"primary": ["cardio"], "secondary": ["calves"]}),
    ],
    ids=["a_new_muscle", "a_dropped_secondary", "an_added_secondary"],
)
def test_m0003_leaves_a_row_the_athlete_edited_alone(
    id_: str, edited: dict[str, list[str]]
) -> None:
    conn = a_store_seeded_at(3)
    with conn:
        exercises.update(conn, id_, {"muscles": edited})

    migrate(conn)

    found = exercises.get(conn, id_)
    assert found is not None
    assert found["muscles"] == edited


@pytest.mark.parametrize("source", ["draft", "record"])
def test_m0003_leaves_a_row_the_catalogue_did_not_seed_alone(source: str) -> None:
    conn = a_store_seeded_at(3)
    with conn:
        conn.execute("UPDATE exercise SET source = ? WHERE id = 'treadmill'", (source,))

    migrate(conn)

    assert stored_muscles(conn, "treadmill") == SEEDED_MUSCLES["treadmill"]


@pytest.mark.parametrize(
    ("version", "steps"),
    [
        (
            1,
            (
                "m0001",
                "m0002",
                "m0003",
                "m0004",
                "m0005",
                "m0006",
                "m0007",
                "m0008",
                "m0009",
                "m0010",
                "m0011",
            ),
        ),
        (
            2,
            (
                "m0002",
                "m0003",
                "m0004",
                "m0005",
                "m0006",
                "m0007",
                "m0008",
                "m0009",
                "m0010",
                "m0011",
            ),
        ),
    ],
    ids=["v1", "v2"],
)
def test_a_seeded_store_below_v3_reaches_the_current_version_with_the_new_muscles(
    version: int, steps: tuple[str, ...]
) -> None:
    conn = a_store_seeded_at(version)

    migrated = migrate(conn)

    assert migrated.steps == steps
    assert schema_version(conn) == ENGINE.version
    assert stored_muscles(conn, "cycling") == '{"primary":[],"secondary":[]}'


V9_DECISION = (
    "INSERT INTO decision (id, kind, params, because, text, superseded_by, draft_hash, "
    "recorded_at) VALUES (?, ?, ?, ?, ?, ?, 'sha256:x', '2026-10-24T12:00:00Z')"
)
V9_DECISIONS = [
    ("d-0002", "ladder_rung", '{"rung":3}', "progress", "climbed again", None),
    ("d-0001", "ladder_rung", '{"rung":2}', "progress", "climbed", "d-0002"),
]


def a_v9_store_with_decisions() -> sqlite3.Connection:
    conn = at_version(ENGINE, 9)
    with conn:
        conn.executemany(V9_DECISION, V9_DECISIONS)
    return conn


def assert_the_decisions_stand_and_a_stall_step_is_taken(conn: sqlite3.Connection) -> None:
    assert schema_version(conn) == ENGINE.version
    assert (
        conn.execute(
            "SELECT id, kind, params, because, text, superseded_by FROM decision ORDER BY id DESC"
        ).fetchall()
        == V9_DECISIONS
    )
    assert conn.execute("SELECT id FROM decision_in_force").fetchall() == [("d-0002",)]
    row = ("d-0003", "stall_step", '{"step":"check"}', "stall", "flat", None)
    conn.execute(V9_DECISION, row)
    assert conn.execute("SELECT count(*) FROM decision").fetchone() == (3,)


def test_m0009_keeps_every_decision_and_admits_a_stall_step() -> None:
    conn = a_v9_store_with_decisions()
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute(V9_DECISION, ("d-0003", "stall_step", "{}", "stall", "flat", None))

    migrated = migrate(conn)

    assert migrated.steps == ("m0009", "m0010", "m0011")
    assert schema_of(conn) == schema_of(at_version(ENGINE, ENGINE.version))
    assert_the_decisions_stand_and_a_stall_step_is_taken(conn)


def test_an_export_written_at_v9_rebuilds_and_admits_a_stall_step(tmp_path: Path) -> None:
    files = export(a_v9_store_with_decisions(), "0.10.0").files
    database = tmp_path / "coach.db"

    rebuilt = rebuild_missing(database, an_export_dir(tmp_path, files))

    assert rebuilt == Rebuilt(schema_version=9)
    assert_the_decisions_stand_and_a_stall_step_is_taken(connect(database))


V10_CHECK_INS = [
    ("ci-2026-10-23", "poor", "worn out", "superseded", "ci-2026-10-23-2"),
    ("ci-2026-10-23-2", "ok", "worn out, then better", "current", None),
    ("ci-2026-10-30", None, "a steady week", "current", None),
]


def a_v10_store_with_check_ins() -> sqlite3.Connection:
    conn = at_version(ENGINE, 10)
    with conn:
        for id_, readiness, read, status, superseded_by in reversed(V10_CHECK_INS):
            date = id_[3:13]
            conn.execute(
                "INSERT INTO check_in (id, date, tier, window_start, window_end, readiness, read, "
                "status, superseded_by, draft_hash, recorded_at) "
                "VALUES (?, ?, 'light', ?, ?, ?, ?, ?, ?, 'sha256:x', '2026-10-30T12:00:00Z')",
                (id_, date, date, date, readiness, read, status, superseded_by),
            )
        conn.execute(
            "INSERT INTO sleep_night (id, night, hours, source, check_in, draft_hash, recorded_at) "
            "VALUES ('sn-0001', '2026-10-29', 6, 'check_in', 'ci-2026-10-30', 'sha256:x', "
            "'2026-10-30T12:00:00Z')"
        )
    return conn


def assert_every_check_in_is_kept_with_no_sleep_answer(conn: sqlite3.Connection) -> None:
    assert schema_version(conn) == ENGINE.version
    kept = conn.execute(
        "SELECT id, readiness, read, status, superseded_by FROM check_in ORDER BY id"
    ).fetchall()
    assert kept == V10_CHECK_INS
    assert conn.execute("SELECT DISTINCT sleep FROM check_in").fetchall() == [(None,)]
    assert conn.execute("SELECT check_in FROM sleep_night").fetchall() == [("ci-2026-10-30",)]


def test_m0010_keeps_every_check_in_with_no_sleep_answer() -> None:
    conn = a_v10_store_with_check_ins()

    migrated = migrate(conn)

    assert migrated.steps == ("m0010", "m0011")
    assert schema_of(conn) == schema_of(at_version(ENGINE, ENGINE.version))
    assert_every_check_in_is_kept_with_no_sleep_answer(conn)


def test_an_export_written_at_v10_rebuilds_with_no_sleep_answer_on_its_check_ins(
    tmp_path: Path,
) -> None:
    files = export(a_v10_store_with_check_ins(), "0.11.0").files
    database = tmp_path / "coach.db"

    rebuilt = rebuild_missing(database, an_export_dir(tmp_path, files))

    assert rebuilt == Rebuilt(schema_version=10)
    assert_every_check_in_is_kept_with_no_sleep_answer(connect(database))


V11_MILESTONES = [
    ("m-0001", "bb_deadlift", "bodyweight_multiple", '{"value": 2.0}'),
    ("m-0002", "pull_up", "load_x_reps", '{"load": 0.0, "reps": 1}'),
    ("m-0003", "bb_bench_press", "e1rm", '{"value": 120.0}'),
]


def a_v11_store_with_milestones() -> sqlite3.Connection:
    conn = at_version(ENGINE, 11)
    with conn:
        seed_catalogue(conn)
        conn.execute(
            "INSERT INTO goal (id, kind, why, because, adopted, status, draft_hash, recorded_at) "
            "VALUES ('g-0001', 'strength', 'w', 'b', '2026-10-01', 'current', 'sha256:x', "
            "'2026-10-01T12:00:00Z')"
        )
        conn.executemany(
            "INSERT INTO milestone (id, goal_id, exercise_id, target_kind, target) "
            "VALUES (?, 'g-0001', ?, ?, ?)",
            V11_MILESTONES,
        )
    return conn


def assert_every_milestone_is_kept_and_counts_all_history(conn: sqlite3.Connection) -> None:
    assert schema_version(conn) == ENGINE.version
    stored = goals.current(conn)
    assert stored is not None
    assert stored.milestone_ids == ("m-0001", "m-0002", "m-0003")
    assert stored.goal.milestones == (
        Milestone("bb_deadlift", Target("bodyweight_multiple", 2.0), counts_from=None),
        Milestone("pull_up", Target("load_x_reps", load=0.0, reps=1), counts_from=None),
        Milestone("bb_bench_press", Target("e1rm", 120.0), counts_from=None),
    )


def test_m0011_keeps_every_milestone_with_no_date_to_count_from() -> None:
    conn = a_v11_store_with_milestones()

    migrated = migrate(conn)

    assert migrated.steps == ("m0011",)
    assert schema_of(conn) == schema_of(at_version(ENGINE, ENGINE.version))
    assert_every_milestone_is_kept_and_counts_all_history(conn)


def test_an_export_written_at_v11_rebuilds_with_milestones_that_count_all_history(
    tmp_path: Path,
) -> None:
    files = export(a_v11_store_with_milestones(), "0.11.0").files
    database = tmp_path / "coach.db"

    rebuilt = rebuild_missing(database, an_export_dir(tmp_path, files))

    assert rebuilt == Rebuilt(schema_version=11)
    assert_every_milestone_is_kept_and_counts_all_history(connect(database))
