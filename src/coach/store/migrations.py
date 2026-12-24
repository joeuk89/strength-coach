import json
import sqlite3
from collections.abc import Callable, Mapping, Sequence

type Migration = Callable[[sqlite3.Connection], None]

# MIGRATIONS[n - 1] moves a store from schema version n to n + 1, and is added with
# schema_history/v<n>.sql, the schema.sql it leaves behind (schema.md, "Schema version and
# migrations").

REASONS_V1 = "'athlete_request','coach_judgement')"
REASONS_V2 = "'athlete_request','coach_judgement','progress')"
DECISION_KINDS_V1 = "'against_research','retire')"
DECISION_KINDS_V2 = "'against_research','ladder_rung','retire')"


def m0001(conn: sqlite3.Connection) -> None:
    """The reason `progress` and the Decision kind `ladder_rung` (ADR 0023)."""
    for table in ("acknowledgement", "override", "annotation"):
        widen_checks(conn, table, ((REASONS_V1, REASONS_V2),))
    widen_checks(
        conn, "decision", ((REASONS_V1, REASONS_V2), (DECISION_KINDS_V1, DECISION_KINDS_V2))
    )


PRESCRIPTION_V3 = """CREATE TABLE prescription (                -- frozen at approval, derivation steps included
  plan_id      TEXT NOT NULL REFERENCES week_plan(id),
  session_id   TEXT NOT NULL REFERENCES session(id),
  date         TEXT NOT NULL,
  exercise_id  TEXT NOT NULL REFERENCES exercise(id),
  position     INTEGER NOT NULL,           -- order within the plan
  set_groups   TEXT NOT NULL,              -- JSON [{type, load, load_kg, reps|range|duration_s, rpe}]; load is athlete units for pages, load_kg the Hevy-bound value the Write plan hash covers (ADR 0006)
  derived_from TEXT NOT NULL,              -- 'exposure:<workout>/<exercise>' or 'start_load'
  steps        TEXT NOT NULL,              -- JSON [{step, from, to, cause}]
  flags        TEXT NOT NULL,              -- JSON [Flag]
  change       TEXT NOT NULL,
  PRIMARY KEY (plan_id, session_id, date, exercise_id)
)"""  # noqa: E501


def m0002(conn: sqlite3.Connection) -> None:
    """A prescription line's position within its plan. Rows already frozen number by date, session
    and exercise id, the order every reader showed them in, since their Draft order was never
    kept."""
    rebuild_table(
        conn,
        "prescription",
        PRESCRIPTION_V3,
        filled={
            "position": "ROW_NUMBER() OVER (PARTITION BY plan_id "
            "ORDER BY date, session_id, exercise_id)"
        },
    )


NO_MUSCLES = '{"primary":[],"secondary":[]}'
FULL_BODY = ('{"primary":["full_body"],"secondary":[]}', NO_MUSCLES)
CARDIO = ('{"primary":["cardio"],"secondary":[]}', NO_MUSCLES)
CARDIO_AND_CALVES = (
    '{"primary":["cardio"],"secondary":["calves"]}',
    '{"primary":[],"secondary":["calves"]}',
)
RETIRED_MUSCLES = {
    "burpee": FULL_BODY,
    "cycling": CARDIO,
    "elliptical": CARDIO,
    "jump_rope": CARDIO_AND_CALVES,
    "mountain_climber": FULL_BODY,
    "rowing_machine": CARDIO,
    "running": CARDIO,
    "stationary_bike": CARDIO,
    "treadmill": CARDIO,
}


def m0003(conn: sqlite3.Connection) -> None:
    """Seeded rows off the retired muscles `cardio` and `full_body` (ADR 0024). A row whose muscles
    differ carries the athlete's edit. Compares values because adopt rewrites the text with spaces
    and in the Draft's key order."""
    for id_, (before, after) in RETIRED_MUSCLES.items():
        found = conn.execute(
            "SELECT muscles FROM exercise WHERE id = ? AND source = 'catalogue'", (id_,)
        ).fetchone()
        if found is not None and json.loads(found[0]) == json.loads(before):
            conn.execute("UPDATE exercise SET muscles = ? WHERE id = ?", (after, id_))


PRESCRIPTION_V5 = PRESCRIPTION_V3.replace(
    "-- order within the plan\n",
    "-- order within the plan\n"
    "  rung         INTEGER,                    "
    "-- the ladder rung this row prescribes, from 1; NULL off a ladder and on rows frozen before "
    "m0004\n",
)


def m0004(conn: sqlite3.Connection) -> None:
    """The rung a prescription line prescribes (ADR 0025). Rows already frozen keep no rung: adopt
    refused two rungs on one exercise when they froze, so their exercise still finds the rung."""
    rebuild_table(conn, "prescription", PRESCRIPTION_V5)


PRESCRIPTION_V6 = PRESCRIPTION_V5.replace(
    "exercise_id)\n)", "exercise_id),\n  UNIQUE (plan_id, position)\n)"
)


def m0005(conn: sqlite3.Connection) -> None:
    """One prescription per position in a plan. m0002 and `plan apply` both number across the
    whole plan, so every row already held satisfies it."""
    rebuild_table(conn, "prescription", PRESCRIPTION_V6)


STATUS_SPAN_V7 = """CREATE TABLE status_span (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('ill','injured','travel','no_training')),
  from_date TEXT NOT NULL, to_date TEXT,   -- NULL is open-ended
  cap_ends TEXT,                           -- ill only: the last day of the illness cap, as the athlete stated it; NULL is no answer
  text TEXT,
  withdraws TEXT REFERENCES status_span(id),  -- as annotation: a withdrawing row names the one it withdraws
  check_in TEXT REFERENCES check_in(id), draft_hash TEXT NOT NULL, recorded_at TEXT NOT NULL
)"""  # noqa: E501


def m0006(conn: sqlite3.Connection) -> None:
    """The athlete's stated end of the illness cap on a status span. Every span already held keeps
    no answer, so its cap holds until each lift is trained once, as it did."""
    rebuild_table(conn, "status_span", STATUS_SPAN_V7)


PROGRAM_LINE_V8 = """CREATE TABLE program_line (
  version_id  TEXT NOT NULL,
  session_id  TEXT NOT NULL,
  exercise_id TEXT NOT NULL REFERENCES exercise(id),
  position    INTEGER NOT NULL,            -- order within the session
  load_mode   TEXT,                        -- NULL means the exercise's
  set_groups  TEXT NOT NULL,               -- JSON [{count, type, reps|duration_s, rpe}]
  rest_s      INTEGER,
  cues        TEXT,
  scheme      TEXT NOT NULL,               -- JSON {name, ...params}, filled
  start_load  REAL,                        -- athlete units, per hand where per hand
  superset    TEXT,
  weeks       TEXT,                        -- JSON [rotation week name]; NULL means every week
  PRIMARY KEY (version_id, session_id, exercise_id),
  FOREIGN KEY (version_id, session_id) REFERENCES program_session(version_id, session_id),
  UNIQUE (version_id, session_id, position)
)"""


def m0007(conn: sqlite3.Connection) -> None:
    """The rotation weeks a program line runs in. Every line already held names none, so it runs in
    every week, as it did."""
    rebuild_table(conn, "program_line", PROGRAM_LINE_V8)


FOLLOW_UP_EVENT_V9 = """CREATE TABLE follow_up_event (             -- the raising event is 'kept' with the first due date or condition, if any
  id           TEXT PRIMARY KEY,
  follow_up_id TEXT NOT NULL REFERENCES follow_up(id),
  date         TEXT NOT NULL,
  kind         TEXT NOT NULL CHECK (kind IN ('deferred','kept','resolved','dropped')),
  due          TEXT,                       -- kept: the due date set or confirmed; deferred: moved later than the previous due (a record-time check)
  condition_kind TEXT CHECK (condition_kind IN ('ladder_finished','target_reached','bodyweight_at_or_below','bodyweight_at_or_above','athletes_word')),
  condition    TEXT,                       -- JSON by kind: {session, exercise}, {exercise, target}, {value} or {text} (goals.md)
  text         TEXT,
  check_in     TEXT REFERENCES check_in(id),
  draft_hash   TEXT NOT NULL,
  recorded_at  TEXT NOT NULL,
  CHECK (due IS NULL OR condition_kind IS NULL),
  CHECK ((condition_kind IS NULL) = (condition IS NULL)),
  CHECK (kind <> 'deferred' OR due IS NOT NULL OR condition_kind IS NOT NULL)
)"""  # noqa: E501


FOLLOW_UP_CURRENT_V9 = """CREATE VIEW follow_up_current AS           -- latest event per follow-up
  SELECT f.id AS follow_up_id, f.text, f.about, e.kind, e.due, e.condition_kind, e.condition
  FROM follow_up f JOIN follow_up_event e ON e.follow_up_id = f.id
  WHERE e.id = (SELECT id FROM follow_up_event WHERE follow_up_id = f.id ORDER BY date DESC, id DESC LIMIT 1)"""  # noqa: E501


def m0008(conn: sqlite3.Connection) -> None:
    """A follow-up event with a due date, a condition or neither. Every event already held keeps
    its due date and carries no condition."""
    conn.execute("DROP VIEW follow_up_current")
    rebuild_table(conn, "follow_up_event", FOLLOW_UP_EVENT_V9)
    conn.execute(FOLLOW_UP_CURRENT_V9)


DECISION_KINDS_V9 = "'against_research','ladder_rung','retire')"
DECISION_KINDS_V10 = "'against_research','ladder_rung','stall_step','retire')"


def m0009(conn: sqlite3.Connection) -> None:
    """The Decision kind `stall_step`."""
    widen_checks(conn, "decision", ((DECISION_KINDS_V9, DECISION_KINDS_V10),))


CHECK_IN_V11 = """CREATE TABLE check_in (
  id            TEXT PRIMARY KEY,          -- 'ci-<date>[-n]'
  date          TEXT NOT NULL,
  tier          TEXT NOT NULL CHECK (tier IN ('light','deep')),
  window_start  TEXT NOT NULL,             -- derived; the record file may set it on the first row only (week.md)
  window_end    TEXT NOT NULL,
  readiness     TEXT CHECK (readiness IN ('poor','ok','good')),
  sleep         TEXT CHECK (sleep IN ('poor','ok','good')),
  read          TEXT NOT NULL,             -- the coach's read, verbatim
  status        TEXT NOT NULL CHECK (status IN ('current','superseded')),
  superseded_by TEXT REFERENCES check_in(id),  -- the supersede write
  draft_hash    TEXT NOT NULL,
  recorded_at   TEXT NOT NULL
)"""  # noqa: E501


def m0010(conn: sqlite3.Connection) -> None:
    """The athlete's sleep answer on a check-in. Every check-in already held keeps none."""
    rebuild_table(conn, "check_in", CHECK_IN_V11)


MILESTONE_V12 = """CREATE TABLE milestone (                   -- a restated milestone on a new Goal gets a new id
  id          TEXT PRIMARY KEY,
  goal_id     TEXT NOT NULL REFERENCES goal(id),
  exercise_id TEXT NOT NULL REFERENCES exercise(id),
  target_kind TEXT NOT NULL CHECK (target_kind IN ('e1rm','load_x_reps','bodyweight_multiple')),
  target      TEXT NOT NULL,               -- JSON: {value} for e1rm and bodyweight_multiple, {load, reps} for load_x_reps (goals.md)
  counts_from TEXT,                        -- only exposures on or after this date count; NULL is all history (goals.md)
  CHECK ((target_kind = 'load_x_reps') = (json_type(target, '$.load') IS NOT NULL AND json_type(target, '$.reps') IS NOT NULL)),
  CHECK ((target_kind <> 'load_x_reps') = (json_type(target, '$.value') IS NOT NULL))
)"""  # noqa: E501


def m0011(conn: sqlite3.Connection) -> None:
    """The date a milestone counts from. Every milestone already held keeps none, so it counts all
    history, as it did."""
    rebuild_table(conn, "milestone", MILESTONE_V12)


MIGRATIONS: tuple[Migration, ...] = (
    m0001,
    m0002,
    m0003,
    m0004,
    m0005,
    m0006,
    m0007,
    m0008,
    m0009,
    m0010,
    m0011,
)


def widen_checks(
    conn: sqlite3.Connection, table: str, replacements: Sequence[tuple[str, str]]
) -> None:
    """Rebuild `table` from its own stored DDL with each CHECK list text replaced, keeping its
    indexes as they were."""
    (create,) = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    for before, after in replacements:
        if before not in create:
            raise sqlite3.OperationalError(f"{table} has no CHECK list {before!r} to widen")
        create = create.replace(before, after)
    indexes = [
        sql
        for (sql,) in conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'index' AND tbl_name = ? "
            "AND sql IS NOT NULL ORDER BY name",
            (table,),
        )
    ]
    rebuild_table(conn, table, create, indexes=indexes)


def rebuild_table(
    conn: sqlite3.Connection,
    table: str,
    create: str,
    *,
    indexes: Sequence[str] = (),
    filled: Mapping[str, str] | None = None,
) -> None:
    """Give `table` the shape `create` declares, keeping the columns both shapes share and setting
    each new column in `filled` from its SQL expression over the old rows.

    SQLite alters no UNIQUE or CHECK in place (ADR 0001). Runs inside `migrate`, which holds
    foreign keys off; legacy renaming leaves the views and child tables naming `table` as they are.
    """
    filled = filled or {}
    aside = f"{table}__before_migration"
    conn.execute("PRAGMA legacy_alter_table = ON")
    try:
        conn.execute(f"ALTER TABLE {_quoted(table)} RENAME TO {_quoted(aside)}")
        conn.execute(create)
        kept = [_quoted(name) for name in _columns(conn, table) if name in _columns(conn, aside)]
        names = ", ".join((*kept, *map(_quoted, filled)))
        values = ", ".join((*kept, *filled.values()))
        conn.execute(
            f"INSERT INTO {_quoted(table)} ({names}) SELECT {values} FROM {_quoted(aside)}"
        )
        conn.execute(f"DROP TABLE {_quoted(aside)}")
        for index in indexes:
            conn.execute(index)
    finally:
        conn.execute("PRAGMA legacy_alter_table = OFF")


def _columns(conn: sqlite3.Connection, table: str) -> tuple[str, ...]:
    return tuple(row[1] for row in conn.execute(f"PRAGMA table_info({_quoted(table)})"))


def _quoted(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'
