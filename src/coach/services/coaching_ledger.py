import datetime
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import cast

from coach.core.coaching_records import (
    AnnotationRecord,
    DecisionRecord,
    FollowUpRecord,
    NiggleRecord,
    supersede_subject,
)
from coach.core.condition import Condition
from coach.core.draft_fields import required
from coach.core.errors import Invalid
from coach.core.exercise_ladder import ladder_of
from coach.core.next_step import on_a_ladder
from coach.core.ref import Ref
from coach.core.withdrawal import withdrawable
from coach.services import planned_refs, record_columns
from coach.store import (
    annotations,
    decisions,
    exercises,
    follow_ups,
    goals,
    niggles,
    programs,
    sessions,
)
from coach.store.connection import Connection
from coach.store.ids import next_ids
from coach.store.rows import Row

# overrides.md, "Decision kinds": an override Decision lasts at most eight weeks.
OVERRIDE_DECISION_DAYS = 56
# Refs to things with no table: a Block is derived and a research note is not in the store.
UNSTORED_REF_KINDS = ("block", "rn")


@dataclass(frozen=True)
class Writing:
    """What a coaching record's write needs from the Draft writer."""

    conn: Connection
    stamp: Mapping[str, object]
    today: datetime.date
    resolve: Callable[[Ref], Ref]

    def row(self, **columns: object) -> dict[str, object]:
        return {**columns, **self.stamp}

    def stored_ref(self, ref: Ref, where: str) -> Ref:
        """The ref with any Draft-local key resolved, refused unless it names a stored row
        or a session the approved plan plans."""
        resolved = self.resolve(ref)
        if resolved.kind in UNSTORED_REF_KINDS:
            return resolved
        if not planned_refs.names_stored(self.conn, resolved):
            raise Invalid(
                "draft_ref_unresolved", f"{where} cites {resolved}, which names no stored row"
            )
        return resolved


def write_niggle(w: Writing, record: NiggleRecord, niggle_id: str) -> None:
    if record.niggle is None:
        _raise_niggle(w, record, niggle_id)
    elif not niggles.exists(w.conn, niggle_id):
        raise Invalid("draft_ref_unresolved", f"[[niggle]] names {niggle_id}, which is not stored")
    for constraint in record.constraints:
        if constraint.exercise:
            _library_exercise(w.conn, constraint.exercise, "[[niggle]] constraint")
    (event_id,) = next_ids(w.conn, "niggle_event", "ne-", 1)
    constraint_ids = next_ids(w.conn, "niggle_constraint", "nc-", len(record.constraints))
    niggles.insert_event(
        w.conn,
        w.row(
            id=event_id,
            niggle_id=niggle_id,
            **record_columns.niggle_event(record),
        ),
        [
            {"id": id_, **record_columns.niggle_constraint(c)}
            for id_, c in zip(constraint_ids, record.constraints, strict=True)
        ],
    )


def _raise_niggle(w: Writing, record: NiggleRecord, niggle_id: str) -> None:
    rehab = record.rehab
    if rehab is not None:
        if sessions.exists(w.conn, rehab.session):
            raise Invalid(
                "duplicate_id",
                f"[[niggle]] rehab session {rehab.session!r} is already a session id",
            )
        for line in rehab.lines:
            _library_exercise(w.conn, str(line["exercise_id"]), "[[niggle]] rehab line")
        sessions.insert(w.conn, rehab.session, niggle_id)
    niggles.insert_niggle(
        w.conn,
        {
            "id": niggle_id,
            **record_columns.niggle(record),
            "draft_hash": w.stamp["draft_hash"],
            "recorded_at": w.stamp["recorded_at"],
        },
    )
    if rehab is not None:
        niggles.insert_rehab_session(
            w.conn,
            {
                "niggle_id": niggle_id,
                **record_columns.rehab_session(rehab),
                "draft_hash": w.stamp["draft_hash"],
                "recorded_at": w.stamp["recorded_at"],
            },
        )


def _library_exercise(conn: Connection, exercise_id: str, where: str) -> None:
    if exercises.get(conn, exercise_id) is None:
        raise Invalid(
            "unknown_exercise",
            f"{where} names exercise {exercise_id!r}, which is not in the library",
        )


def write_follow_up(w: Writing, record: FollowUpRecord, follow_up_id: str) -> None:
    if record.follow_up is None:
        if record.about:
            w.stored_ref(record.about, "[[follow_up]] about")
        if record.condition:
            _check_condition(w.conn, record.condition)
        follow_ups.insert_follow_up(
            w.conn, w.row(id=follow_up_id, **record_columns.follow_up(record, w.resolve))
        )
    elif not follow_ups.exists(w.conn, follow_up_id):
        raise Invalid(
            "draft_ref_unresolved", f"[[follow_up]] names {follow_up_id}, which is not stored"
        )
    elif record.kind in ("kept", "deferred"):
        _check_kept_open(w.conn, follow_up_id, record)
    (event_id,) = next_ids(w.conn, "follow_up_event", "fe-", 1)
    follow_ups.insert_event(
        w.conn,
        w.row(
            id=event_id,
            follow_up_id=follow_up_id,
            **record_columns.follow_up_event(record),
        ),
    )


def _check_kept_open(conn: Connection, follow_up_id: str, record: FollowUpRecord) -> None:
    """The event against what the follow-up waits for so far. An unchanged condition may name a
    line a later version removed: the step stays open."""
    previous = follow_ups.last_kept(conn, follow_up_id)
    condition = None if record.condition is None else record.condition.describe()
    if record.condition is not None and condition != previous["condition"]:
        _check_condition(conn, record.condition)
    if record.kind == "deferred":
        _check_deferred(follow_up_id, record, previous)
    elif record.due is None and condition is None and (previous["due"] or previous["condition"]):
        raise Invalid(
            "state_conflict",
            f"[[follow_up]] kept {follow_up_id} names neither its due date nor its condition; "
            "restate the one that stands or give its replacement",
        )


def _check_deferred(follow_up_id: str, record: FollowUpRecord, previous: Row) -> None:
    if record.condition is not None:
        if record.condition.describe() == previous["condition"]:
            raise Invalid(
                "state_conflict",
                f"[[follow_up]] deferred {follow_up_id} to the condition it already has; a "
                "deferral gives a later due date or a different condition",
            )
        return
    due = record.due.isoformat() if record.due else ""
    earliest = str(previous["due"] or record.date.isoformat())
    if due <= earliest:
        named = "due date" if previous["due"] else "deferral on"
        raise Invalid(
            "state_conflict",
            f"[[follow_up]] deferred {follow_up_id} to {due}, which is not later than its "
            f"{named} {earliest}; a deferral moves the due date later",
        )


def _check_condition(conn: Connection, condition: Condition) -> None:
    exercise = condition.exercise
    if condition.kind == "target_reached":
        _library_exercise(conn, str(exercise), "[[follow_up]] condition")
    if condition.kind != "ladder_finished":
        return
    version = programs.latest(conn)
    session = str(condition.session)
    line = None if version is None else version.form.line(session, str(exercise))
    if not on_a_ladder(line):
        raise Invalid(
            "state_conflict",
            f"[[follow_up]] condition names {session}/{exercise}, which is no ladder line of the "
            "version in force; a ladder line is named by its first rung's exercise",
        )


def write_decision(w: Writing, record: DecisionRecord, decision_id: str) -> None:
    if record.session and not sessions.exists(w.conn, record.session):
        raise Invalid(
            "draft_ref_unresolved",
            f"[[decision]] names session {record.session!r}, "
            "which no program version or niggle has raised",
        )
    if record.exercise:
        _library_exercise(w.conn, record.exercise, "[[decision]]")
    if record.kind == "ladder_rung":
        _check_rung(w.conn, record)
    if record.kind == "stall_step":
        _check_priority_lift(w.conn, required(record.exercise))
    for ref in record.evidence:
        w.stored_ref(ref, "[[decision]] evidence")
    _check_until(w.today, record)
    target = _retired_target(w.conn, record) if record.kind == "retire" else None
    decisions.insert_decision(
        w.conn, w.row(id=decision_id, **record_columns.decision(record, w.resolve, w.today))
    )
    if target is not None:
        decisions.retire(w.conn, target, decision_id)
    subject = supersede_subject(record.kind, record.session, record.exercise, record.params)
    if subject is not None:
        superseded = [
            str(row["id"])
            for row in decisions.in_force(w.conn)
            if row["id"] != decision_id
            and supersede_subject(
                str(row["kind"]),
                row["session_id"],
                row["exercise_id"],
                cast(Mapping[str, object], row["params"]),
            )
            == subject
        ]
        decisions.supersede(w.conn, superseded, decision_id)


def _check_rung(conn: Connection, record: DecisionRecord) -> None:
    """A `ladder_rung` names a rung of an `exercise_ladder` line of the version in force, the
    line by its key: the first rung's exercise."""
    version = programs.latest(conn)
    session, exercise = required(record.session), required(record.exercise)
    ladder = None if version is None else ladder_of(version.form, session, exercise)
    if ladder is None:
        raise Invalid(
            "state_conflict",
            f"[[decision]] ladder_rung names {session}/{exercise}, which is no exercise_ladder "
            "line of the version in force; a ladder line is named by its first rung's exercise",
        )
    rung = cast(int, record.params["rung"])
    if rung > len(ladder.rungs):
        raise Invalid(
            "state_conflict",
            f"[[decision]] ladder_rung names rung {rung} of {session}/{exercise}, whose ladder "
            f"has {len(ladder.rungs)} rungs",
        )


def _check_priority_lift(conn: Connection, exercise: str) -> None:
    stored = goals.current(conn)
    if stored is None or exercise not in stored.goal.priority_lifts:
        raise Invalid(
            "state_conflict",
            f"[[decision]] stall_step names {exercise}, which is no priority lift of the current "
            "Goal; only a priority lift is given stall steps",
        )


def _check_until(today: datetime.date, record: DecisionRecord) -> None:
    if record.kind == "override":
        latest = today + datetime.timedelta(days=OVERRIDE_DECISION_DAYS)
        if record.until and record.until > latest:
            raise Invalid(
                "state_conflict",
                f"[[decision]] override until {record.until} is more than eight weeks out; "
                f"the latest is {latest}",
            )
    if record.kind == "decline_ceiling":
        sunday = record_columns.sunday_of(today)
        if record.until and record.until != sunday:
            raise Invalid(
                "state_conflict",
                f"[[decision]] decline_ceiling lasts to the Sunday of the week it is made in, "
                f"{sunday}; drop until or give that date",
            )


def _retired_target(conn: Connection, record: DecisionRecord) -> str:
    target = str(record.params["decision"])
    stored = decisions.get(conn, target)
    if stored is None:
        raise Invalid(
            "draft_ref_unresolved", f"[[decision]] retire names {target}, no stored Decision"
        )
    if stored["kind"] == "retire":
        raise Invalid("state_conflict", f"[[decision]] retire names {target}, a retire row")
    ended = stored["superseded_by"] or stored["retired_by"]
    if ended:
        raise Invalid(
            "state_conflict", f"[[decision]] retire names {target}, already ended by {ended}"
        )
    return target


def write_annotation(w: Writing, record: AnnotationRecord, annotation_id: str) -> str | None:
    """Write the annotation; return the id it withdraws, if it is a withdrawal."""
    if record.withdraws is not None:
        _withdraw_annotation(w, annotation_id, record.withdraws)
        return record.withdraws
    target = w.stored_ref(required(record.target), "[[annotation]] target")
    if record.kind == "trained_unlogged":
        planned_refs.refuse_dropped(w.conn, target, "[[annotation]] trained_unlogged")
    if record.params and record.kind == "match":
        planned = Ref.parse(str(record.params["planned_session"]))
        w.stored_ref(planned, "[[annotation]] match")
        planned_refs.refuse_dropped(w.conn, planned, "[[annotation]] match")
    annotations.insert_annotation(
        w.conn, w.row(id=annotation_id, **record_columns.annotation(record, w.resolve))
    )
    return None


def _withdraw_annotation(w: Writing, annotation_id: str, target: str) -> None:
    withdrawn = withdrawable(
        "annotation",
        target,
        annotations.get(w.conn, target),
        annotations.withdrawn_by(w.conn, target),
    )
    # schema.md, "Views": a withdrawing row restates the withdrawn row's required columns.
    annotations.insert_annotation(
        w.conn,
        w.row(
            id=annotation_id,
            kind=withdrawn["kind"],
            target=withdrawn["target"],
            because=withdrawn["because"],
            withdraws=target,
        ),
    )
