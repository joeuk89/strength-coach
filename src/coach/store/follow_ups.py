import json
from collections.abc import Mapping

from coach.store.connection import Connection
from coach.store.rows import Row, insert, select


def insert_follow_up(conn: Connection, row: Mapping[str, object]) -> None:
    insert(conn, "follow_up", row)


def insert_event(conn: Connection, row: Mapping[str, object]) -> None:
    condition = row["condition"]
    stored = None if condition is None else json.dumps(condition, ensure_ascii=False)
    insert(conn, "follow_up_event", {**row, "condition": stored})


def exists(conn: Connection, follow_up_id: str) -> bool:
    found = conn.execute("SELECT 1 FROM follow_up WHERE id = ?", (follow_up_id,)).fetchone()
    return found is not None


def last_kept(conn: Connection, follow_up_id: str) -> Row:
    """The latest `kept` or `deferred` event: what the follow-up waits for, or last did."""
    [found] = select(
        conn,
        "SELECT date, kind, due, condition_kind, condition FROM follow_up_event "
        "WHERE follow_up_id = ? AND kind IN ('kept', 'deferred') "
        "ORDER BY date DESC, id DESC LIMIT 1",
        (follow_up_id,),
    )
    return _decoded(found)


def every(conn: Connection) -> list[Row]:
    """Every follow-up with its latest event's kind, due date and condition and its events
    oldest first."""
    rows = select(
        conn,
        "SELECT f.id, f.raised, f.text, f.about, c.kind, c.due, c.condition_kind, c.condition, "
        "f.check_in, f.draft_hash, f.recorded_at FROM follow_up f "
        "JOIN follow_up_current c ON c.follow_up_id = f.id "
        "ORDER BY f.id",
    )
    for row in rows:
        _decoded(row)
        row["events"] = [
            _decoded(event)
            for event in select(
                conn,
                "SELECT id, date, kind, due, condition_kind, condition, text, check_in, "
                "draft_hash, recorded_at FROM follow_up_event WHERE follow_up_id = ? "
                "ORDER BY date, id",
                (row["id"],),
            )
        ]
    return rows


def still_open(conn: Connection) -> list[Row]:
    """Those of `every` neither resolved nor dropped."""
    return [row for row in every(conn) if row["kind"] in ("kept", "deferred")]


def _decoded(row: Row) -> Row:
    """The condition as one table, `kind` first, in place of its two columns."""
    kind = row.pop("condition_kind")
    row["condition"] = None if kind is None else {"kind": kind, **json.loads(str(row["condition"]))}
    return row
