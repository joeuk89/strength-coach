"""The columns each ledger record fills, apart from its id and its stamp. The writer inserts them,
and a corrected check-in file is compared with the stored rows by them."""

import datetime
from collections.abc import Callable, Mapping
from dataclasses import asdict

from coach.core.coaching_records import (
    AnnotationRecord,
    Constraint,
    DecisionRecord,
    FollowUpRecord,
    NiggleRecord,
    RehabSession,
)
from coach.core.ledger_draft import (
    ActivityRecord,
    ExerciseRecord,
    LedgerRecord,
    NoteRecord,
    ObservationRecord,
    SleepNightRecord,
    StatusSpanRecord,
    WeighInRecord,
    WorkoutRecord,
)
from coach.core.ref import Ref

type Columns = dict[str, object]
type Resolve = Callable[[Ref], Ref]


def record_columns(record: LedgerRecord, resolve: Resolve, today: datetime.date) -> Columns:
    """The record as the row it writes, rows of child tables nested under the table's name. A
    withdrawal or a retirement is only what it ends and why."""
    match record:
        case (
            WeighInRecord(withdraws=str(target))
            | SleepNightRecord(withdraws=str(target))
            | StatusSpanRecord(withdraws=str(target))
            | AnnotationRecord(withdraws=str(target))
        ):
            return {"withdraws": target}
        case ObservationRecord(retire=str(target)):
            return {"id": target, "retired_because": record.because}
        case NiggleRecord(niggle=str(named)):
            return {"niggle_id": named, **_whole_niggle_event(record)}
        case NiggleRecord():
            return {
                **niggle(record),
                "niggle_event": _whole_niggle_event(record),
                "rehab_session": rehab_session(record.rehab) if record.rehab else None,
            }
        case FollowUpRecord(follow_up=str(named)):
            return {"follow_up_id": named, **follow_up_event(record)}
        case FollowUpRecord():
            return {**follow_up(record, resolve), "follow_up_event": follow_up_event(record)}
        case DecisionRecord():
            return decision(record, resolve, today)
        case AnnotationRecord():
            return annotation(record, resolve)
        case NoteRecord():
            return note(record, resolve)
        case WeighInRecord():
            return weigh_in(record)
        case SleepNightRecord():
            return sleep_night(record)
        case ActivityRecord():
            return activity(record)
        case StatusSpanRecord():
            return status_span(record)
        case WorkoutRecord():
            return _workout(record)
        case ExerciseRecord():
            return {"id": record.id, **record.fields}
        case ObservationRecord():
            return observation(record, resolve, today)


def niggle(record: NiggleRecord) -> Columns:
    return {
        "opened": iso(record.opened or record.date),
        "site": record.site,
        "rehab_session_id": record.rehab.session if record.rehab else None,
    }


def niggle_event(record: NiggleRecord) -> Columns:
    return {"date": iso(record.date), "status": record.status, "text": record.text}


def niggle_constraint(constraint: Constraint) -> Columns:
    return {
        "kind": constraint.kind,
        "exercise_id": constraint.exercise,
        "pattern": constraint.pattern,
        "value": constraint.value,
    }


def _whole_niggle_event(record: NiggleRecord) -> Columns:
    constraints = [niggle_constraint(c) for c in record.constraints]
    return {**niggle_event(record), "niggle_constraint": constraints}


def rehab_session(rehab: RehabSession) -> Columns:
    return {
        "session_id": rehab.session,
        "title": rehab.title,
        "tier": rehab.tier,
        "cadence": rehab.cadence,
        "location": rehab.location,
        "lines": list(rehab.lines),
    }


def follow_up(record: FollowUpRecord, resolve: Resolve) -> Columns:
    return {
        "raised": iso(record.date),
        "text": record.raised_text,
        "about": _ref(record.about, resolve),
    }


def follow_up_event(record: FollowUpRecord) -> Columns:
    return {
        "date": iso(record.date),
        "kind": record.kind,
        "due": iso(record.due),
        "condition_kind": record.condition.kind if record.condition else None,
        "condition": record.condition.params() if record.condition else None,
        "text": record.text,
    }


def decision(record: DecisionRecord, resolve: Resolve, today: datetime.date) -> Columns:
    until = record.until
    if record.kind == "decline_ceiling" and until is None:
        until = sunday_of(today)
    return {
        "kind": record.kind,
        "session_id": record.session,
        "exercise_id": record.exercise,
        "params": dict(record.params),
        "until": iso(until),
        "because": record.because,
        "text": record.text,
        "evidence": [str(resolve(ref)) for ref in record.evidence],
    }


def sunday_of(day: datetime.date) -> datetime.date:
    return day + datetime.timedelta(days=6 - day.weekday())


def annotation(record: AnnotationRecord, resolve: Resolve) -> Columns:
    return {
        "kind": record.kind,
        "target": _ref(record.target, resolve),
        "params": _annotation_params(record, resolve),
        "because": record.because,
        "text": record.text,
        "withdraws": None,
    }


def _annotation_params(record: AnnotationRecord, resolve: Resolve) -> Mapping[str, object] | None:
    params = record.params
    if not params or record.kind != "match":
        return params
    planned = Ref.parse(str(params["planned_session"]))
    return {**params, "planned_session": str(resolve(planned))}


def note(record: NoteRecord, resolve: Resolve) -> Columns:
    return {
        "date": iso(record.date),
        "text": record.text,
        "about": _ref(record.about, resolve),
    }


def weigh_in(record: WeighInRecord) -> Columns:
    return {"date": iso(record.date), "kg": record.kg, "withdraws": None}


def sleep_night(record: SleepNightRecord) -> Columns:
    return {"night": iso(record.night), "hours": record.hours, "withdraws": None}


def activity(record: ActivityRecord) -> Columns:
    return {
        "date": iso(record.date),
        "kind": record.kind,
        "minutes": record.minutes,
        "distance_km": record.distance_km,
        "rpe": record.rpe,
        "quality": int(record.quality),
        "text": record.text,
    }


def status_span(record: StatusSpanRecord) -> Columns:
    return {
        "kind": record.kind,
        "from_date": iso(record.from_date),
        "to_date": iso(record.to_date),
        "cap_ends": iso(record.cap_ends),
        "text": record.text,
        "withdraws": None,
    }


def _workout(record: WorkoutRecord) -> Columns:
    columns = {name: value for name, value in asdict(record).items() if name not in ("key", "sets")}
    sets = [asdict(logged) for logged in record.sets]
    return {**columns, "date": iso(record.date), "logged_set": sets}


def observation(record: ObservationRecord, resolve: Resolve, today: datetime.date) -> Columns:
    return {
        "raised": iso(today),
        "text": record.text,
        "evidence": [str(resolve(ref)) for ref in record.evidence],
    }


def iso(day: datetime.date | None) -> str | None:
    return day.isoformat() if day else None


def _ref(ref: Ref | None, resolve: Resolve) -> str | None:
    return str(resolve(ref)) if ref else None
