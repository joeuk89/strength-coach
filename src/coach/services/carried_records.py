"""Which records of a corrected check-in file the store already holds (check-in.md,
"Correcting"), derived from its rows and never stored."""

import json
from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import cast

from coach.core.check_in_file import CheckInFile
from coach.core.coaching_records import (
    AnnotationRecord,
    DecisionRecord,
    FollowUpRecord,
    NiggleRecord,
    supersede_subject,
)
from coach.core.goal import PhaseClose, PhaseOpen
from coach.core.ledger_draft import (
    ExerciseRecord,
    LedgerRecord,
    ObservationRecord,
    SleepNightRecord,
    StatusSpanRecord,
    WeighInRecord,
    kind_of,
)
from coach.core.ref import Ref
from coach.core.registries.agent import RECORD_KINDS
from coach.services.record_columns import Columns, record_columns
from coach.store import check_ins, decisions, exercises, observations, phases, written
from coach.store.connection import Connection
from coach.store.rows import Row


@dataclass(frozen=True)
class Carried:
    """The stored id of each carried record, by its index in the file, and of a carried Phase."""

    records: Mapping[int, str] = field(default_factory=lambda: {})
    phase: str | None = None


def carried_by(conn: Connection, checkin: CheckInFile, check_in: str) -> Carried:
    """What `checkin`, recorded as `check_in`, found already written by the check-ins on its date
    before it, as the store stood when it was recorded."""
    versions = check_ins.versions_on(conn, checkin.date)
    at = next(i for i, version in enumerate(versions) if version.id == check_in)
    if at == 0:
        return Carried()
    history = _History(conn, versions, at)
    return Carried(_Matcher(conn, checkin, history).match(), _phase(conn, checkin, history))


class _History:
    """The store as one version of a check-in found it."""

    def __init__(self, conn: Connection, versions: Sequence[check_ins.Version], at: int) -> None:
        self.conn = conn
        self.earlier = versions[:at]
        self.hashes = [version.draft_hash for version in self.earlier]
        self.refs = [f"check_in:{version.id}" for version in self.earlier]
        self._unseen = {version.draft_hash for version in versions[at:]}
        self._recorded_at = versions[at].recorded_at

    def had(self, row: Row) -> bool:
        if row["draft_hash"] in self.hashes:
            return True
        return (
            row["draft_hash"] not in self._unseen and str(row["recorded_at"]) <= self._recorded_at
        )

    def had_ref(self, ref: Ref) -> bool:
        return self.had(written.one(self.conn, ref.kind, ref.id))


@dataclass(frozen=True)
class _Candidate:
    """A stored row a record may match. `replaced_by` are the slots of the records that
    replaced or ended it, which the file must hold too."""

    id: str
    row: Row
    slot: str
    replaced_by: tuple[str, ...] = ()


class _Matcher:
    def __init__(self, conn: Connection, checkin: CheckInFile, history: _History) -> None:
        self.conn = conn
        self.today = checkin.date
        self.history = history
        self.records = checkin.draft.records
        self.keys = checkin.draft.keys()
        self.ended = {
            end: index for index, record in enumerate(self.records) if (end := _ends(record))
        }
        self.candidates = [self._candidates(i, record) for i, record in enumerate(self.records)]
        self.found: dict[int, _Candidate] = {}

    def match(self) -> dict[int, str]:
        rewritten: set[int] = set()
        while True:
            self._match_all(rewritten)
            overtaken = self._overtaken()
            if not overtaken:
                return {index: found.id for index, found in sorted(self.found.items())}
            rewritten |= overtaken

    def _match_all(self, rewritten: set[int]) -> None:
        """Until a pass adds nothing: a match can settle a key another record cites, or what
        replaced another record."""
        self.found = {}
        matched = -1
        while matched != len(self.found):
            matched = len(self.found)
            for index in reversed(range(len(self.records))):
                if index in self.found or index in rewritten:
                    continue
                found = self._matching(index)
                if found is not None:
                    self.found[index] = found

    def _matching(self, index: int) -> _Candidate | None:
        record = self.records[index]
        wanted = record_columns(record, self._resolve, self.today)
        kind = kind_of(record)
        held = {(kind_of(self.records[i]), found.slot) for i, found in self.found.items()}
        for candidate in reversed(self.candidates[index]):
            if (
                (kind, candidate.slot) not in held
                and all((kind, by) in held for by in candidate.replaced_by)
                and _holds(candidate.row, wanted)
            ):
                return candidate
        return None

    def _resolve(self, ref: Ref) -> Ref:
        """A key's stored id once its record is matched; until then a ref no stored row holds."""
        key = ref.local_key
        found = None if key is None else self.found.get(self.keys[key])
        return ref if found is None else ref.resolved(found.id)

    def _overtaken(self) -> set[int]:
        """Matched records a new one earlier in the file would replace, though the file has them
        the other way round."""
        new: set[Hashable] = set()
        overtaken: set[int] = set()
        for index, record in enumerate(self.records):
            subject = _subject(record)
            if subject is None:
                continue
            if index not in self.found:
                new.add(subject)
            elif subject in new:
                overtaken.add(index)
        return overtaken

    def _candidates(self, index: int, record: LedgerRecord) -> list[_Candidate]:
        kind = RECORD_KINDS.get(kind_of(record))
        match record:
            case ExerciseRecord():
                stored = exercises.get(self.conn, record.id)
                return [_Candidate(record.id, stored, record.id)] if stored else []
            case ObservationRecord(retire=str(target)):
                retired = [
                    id_
                    for version in self.history.earlier
                    for id_ in observations.retired_by(self.conn, version.id)
                ]
                stored = observations.get(self.conn, target)
                if stored is None or target not in retired:
                    return []
                return [_Candidate(target, stored, _retirement_slot(target))]
            case NiggleRecord(niggle=str()) | FollowUpRecord(follow_up=str()):
                events = written.later_events(self.conn, kind.store_table, self.history.hashes)
                return [self._event(event, events, kind.store_table) for event in events]
            case _:
                stored_rows = written.rows(self.conn, kind.store_table, self.history.hashes)
                return [
                    _Candidate(
                        str(row["id"]),
                        row,
                        str(row["id"]),
                        self._replaced_by(kind.store_table, row),
                    )
                    for row in stored_rows
                    if self.ended.get((kind.name, str(row["id"])), index) >= index
                ]

    def _event(self, event: Row, events: Sequence[Row], table: str) -> _Candidate:
        parent = f"{table}_id"
        later = tuple(
            str(other["id"])
            for other in events
            if (other[parent], other["date"]) == (event[parent], event["date"])
            and str(other["id"]) > str(event["id"])
        )
        return _Candidate(str(event[parent]), event, str(event["id"]), later)

    def _replaced_by(self, table: str, row: Row) -> tuple[str, ...]:
        """The slot of the record that withdrew, retired or superseded the row, if one had."""
        if "withdraws" in row:
            withdrawal = written.withdrawal_of(self.conn, table, str(row["id"]))
            return (str(withdrawal["id"]),) if withdrawal and self.history.had(withdrawal) else ()
        if row.get("retired_check_in"):
            retired = self.history.had_ref(Ref("check_in", str(row["retired_check_in"])))
            return (_retirement_slot(str(row["id"])),) if retired else ()
        ending = row.get("superseded_by") or row.get("retired_by")
        if ending is None:
            return ()
        decision = decisions.get(self.conn, str(ending))
        return (str(ending),) if decision and self.history.had(decision) else ()


def _retirement_slot(observation: str) -> str:
    return f"retired {observation}"


def _ends(record: LedgerRecord) -> tuple[str, str] | None:
    """The kind and id of the row a record withdraws or retires."""
    match record:
        case (
            WeighInRecord(withdraws=str(target))
            | SleepNightRecord(withdraws=str(target))
            | StatusSpanRecord(withdraws=str(target))
            | AnnotationRecord(withdraws=str(target))
            | ObservationRecord(retire=str(target))
        ):
            return kind_of(record), target
        case DecisionRecord(kind="retire"):
            return "decision", str(record.params["decision"])
        case _:
            return None


def _subject(record: LedgerRecord) -> Hashable | None:
    """What a later record on the same subject would replace."""
    match record:
        case DecisionRecord():
            return supersede_subject(record.kind, record.session, record.exercise, record.params)
        case NiggleRecord(niggle=str(named)) | FollowUpRecord(follow_up=str(named)):
            return kind_of(record), named, record.date
        case _:
            return None


def _holds(row: Row, wanted: Columns) -> bool:
    return all(name in row and _same(row[name], value) for name, value in wanted.items())


def _same(stored: object, wanted: object) -> bool:
    """A child table's row is compared by the columns the record fills; a JSON column, whole. A
    stored set of ids matches any of them, and anything when it is empty."""
    if isinstance(stored, frozenset):
        return not stored or wanted in stored
    if isinstance(wanted, dict | list) and isinstance(stored, str):
        return json.loads(stored) == json.loads(json.dumps(wanted))
    if isinstance(stored, dict) and isinstance(wanted, dict):
        return _holds(cast(Row, stored), cast(Columns, wanted))
    if isinstance(stored, list) and isinstance(wanted, list):
        pairs = (cast(list[object], stored), cast(list[object], wanted))
        return len(pairs[0]) == len(pairs[1]) and all(map(_same, *pairs))
    return stored == wanted or (stored is None and wanted == [])


def _phase(conn: Connection, checkin: CheckInFile, history: _History) -> str | None:
    stored = list(reversed(phases.every(conn)))
    open_ = [
        phase
        for phase in stored
        if history.had_ref(Ref.parse(phase.opened_by))
        and not (phase.closed_by and history.had_ref(Ref.parse(phase.closed_by)))
    ]
    match checkin.phase:
        case PhaseOpen() as wanted:
            same = [p for p in open_ if p.opened_by in history.refs and p.phase == wanted]
        case PhaseClose(because=because) if not open_:
            same = [
                p for p in stored if p.closed_by in history.refs and p.closed_because == because
            ]
        case _:
            same = []
    return same[0].id if same else None
