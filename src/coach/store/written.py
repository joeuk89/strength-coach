"""The rows a set of Drafts wrote, whole, with the rows of their child tables nested under the
child table's name."""

from collections.abc import Sequence

from coach.store import exercises
from coach.store.connection import Connection
from coach.store.rows import Row, select


def rows(conn: Connection, table: str, hashes: Sequence[str]) -> list[Row]:
    """The rows of a ledger table the Drafts wrote, in id order."""
    found = _under(conn, table, hashes)
    for row in found:
        match table:
            case "niggle":
                row["niggle_event"] = _with_constraints(conn, _raising_event(conn, table, row))
                sessions = select(
                    conn, "SELECT * FROM rehab_session WHERE niggle_id = ?", (row["id"],)
                )
                row["rehab_session"] = sessions[0] if sessions else None
            case "follow_up":
                row["follow_up_event"] = _raising_event(conn, table, row)
            case "workout":
                row["logged_set"] = _logged_sets(conn, row)
            case _:
                pass
    return found


def later_events(conn: Connection, table: str, hashes: Sequence[str]) -> list[Row]:
    """The events of a niggle or follow-up the Drafts wrote beside the ones that raised it."""
    found = select(
        conn,
        f"SELECT * FROM {table}_event WHERE draft_hash IN ({_marks(hashes)}) "
        f"AND id NOT IN (SELECT min(id) FROM {table}_event GROUP BY {table}_id) ORDER BY id",
        hashes,
    )
    return [_with_constraints(conn, row) for row in found] if table == "niggle" else found


def one(conn: Connection, table: str, id_: str) -> Row:
    return select(conn, f"SELECT * FROM {table} WHERE id = ?", (id_,))[0]


def withdrawal_of(conn: Connection, table: str, id_: str) -> Row | None:
    found = select(conn, f"SELECT * FROM {table} WHERE withdraws = ?", (id_,))
    return found[0] if found else None


def _under(conn: Connection, table: str, hashes: Sequence[str]) -> list[Row]:
    return select(
        conn, f"SELECT * FROM {table} WHERE draft_hash IN ({_marks(hashes)}) ORDER BY id", hashes
    )


def _marks(values: Sequence[str]) -> str:
    return ", ".join("?" for _ in values)


def _raising_event(conn: Connection, table: str, row: Row) -> Row:
    return select(
        conn, f"SELECT * FROM {table}_event WHERE {table}_id = ? ORDER BY id LIMIT 1", (row["id"],)
    )[0]


def _with_constraints(conn: Connection, event: Row) -> Row:
    found = select(
        conn, "SELECT * FROM niggle_constraint WHERE event_id = ? ORDER BY id", (event["id"],)
    )
    return {**event, "niggle_constraint": found}


def _logged_sets(conn: Connection, workout: Row) -> list[Row]:
    """Each set's `exercise` is the set of ids it may name."""
    found = select(
        conn,
        "SELECT * FROM logged_set WHERE workout_id = ? AND workout_updated_at = ? "
        "ORDER BY position",
        (workout["id"], workout["updated_at"]),
    )
    return [{**row, "exercise": _exercises_of(conn, row)} for row in found]


def _exercises_of(conn: Connection, logged: Row) -> frozenset[str]:
    """By its template, else by its title, since either may have been edited since; empty when
    the library holds neither."""
    carrying = exercises.carrying_template(conn, str(logged["hevy_template_id"]))
    if carrying is not None:
        return frozenset({carrying})
    return frozenset(exercises.titled(conn, str(logged["hevy_title"])))
