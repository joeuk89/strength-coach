"""The closed weeks and their Blocks as a view of the store (docs/spec/week.md; ADR 0018)."""

import datetime
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from typing import cast

from coach.core.closed_week.against import TargetSet
from coach.core.closed_week.block import Block, blocks
from coach.core.closed_week.close import WeekFacts, close_week, week_matches
from coach.core.closed_week.dose import MuscleMap, off_week_dose
from coach.core.closed_week.kind import is_return_week
from coach.core.closed_week.match import PlannedRef, WeekWorkout, workout_class
from coach.core.closed_week.sessions import PlannedWork
from coach.core.closed_week.week import ClosedWeek, OffWeekDose
from coach.core.config import Units
from coach.core.days_off import SessionTrained
from coach.core.exposure import Annotation, Exposure, LoggedWorkout, Matched, lifting_reads, resolve
from coach.core.load_order import LoadOrder
from coach.core.log import StoredSet, WorkoutVersion
from coach.core.muscles import read_muscles
from coach.core.planned_week import DAYS_IN_WEEK, choose_sessions, planned_sessions, week_monday
from coach.core.prescription import PlannedSession, PlanOverride, StatusSpan
from coach.core.program.form import ProgramForm
from coach.core.ref import Ref
from coach.core.routine_projection import authored_exercise
from coach.store import (
    annotations,
    check_ins,
    decisions,
    exercises,
    niggles,
    programs,
    readings,
    routine_map,
    week_plans,
    workouts,
)
from coach.store.connection import Connection
from coach.store.programs import VersionRow
from coach.store.rows import Row

WEEK_OVERRIDES = ("light_week", "minimum_week", "one_off_week")

type WindowList = Sequence[tuple[datetime.date, datetime.date]]


@dataclass(frozen=True)
class ClosedWeeks:
    weeks: tuple[ClosedWeek, ...] = ()
    blocks: tuple[Block, ...] = ()

    @property
    def open_block(self) -> Block | None:
        return self.blocks[-1] if self.blocks else None


def closed_weeks(conn: Connection, units: Units = "kg") -> ClosedWeeks:
    return WeekLog(conn, units).closed()


def status_spans(conn: Connection) -> tuple[StatusSpan, ...]:
    return tuple(
        StatusSpan(
            str(row["kind"]),
            datetime.date.fromisoformat(str(row["from_date"])),
            _date_or_none(row["to_date"]),
            _date_or_none(row["cap_ends"]),
        )
        for row in readings.live(conn, "status_span")
    )


def _date_or_none(value: object) -> datetime.date | None:
    return None if value is None else datetime.date.fromisoformat(str(value))


def muscle_map(conn: Connection) -> MuscleMap:
    return {str(row["id"]): read_muscles(row["muscles"]) or {} for row in exercises.every(conn)}


def parked_sessions(conn: Connection, monday: datetime.date) -> frozenset[str]:
    """A park supersedes the resume before it on the same session, and the other way round."""
    return frozenset(
        str(row["session_id"])
        for row in decisions.in_force(conn, monday.isoformat())
        if row["kind"] == "park_session"
    )


def _closed_mondays(windows: WindowList, first: datetime.date) -> list[datetime.date]:
    if not windows:
        return []
    last = max(end for _, end in windows)
    found: list[datetime.date] = []
    monday = week_monday(first)
    while monday <= last:
        sunday = monday + datetime.timedelta(days=DAYS_IN_WEEK - 1)
        if any(start <= sunday <= end for start, end in windows):
            found.append(monday)
        monday += datetime.timedelta(weeks=1)
    return found


@dataclass(frozen=True)
class PlannedWeek:
    """The sessions a stored WeekPlan plans, as the version in force when it was approved
    derives them. The closed week and the week page both read this, so they agree."""

    version: VersionRow | None
    overrides: tuple[PlanOverride, ...]
    sessions: tuple[PlannedSession, ...]

    @property
    def form(self) -> ProgramForm | None:
        return self.version.form if self.version else None

    def drops(self, ref: PlannedRef) -> bool:
        """Whether a `drop_session` covers the session on this date: never on a date an
        `add_session` puts it on."""
        _, session_id = ref
        return session_id in _dropped_ids(self.overrides) and ref not in _added_refs(self.overrides)

    @property
    def kept(self) -> tuple[PlannedSession, ...]:
        """The sessions the week trains: a dropped session left out."""
        return tuple(s for s in self.sessions if not self.drops((s.date, s.session_id)))

    def refs(self) -> frozenset[PlannedRef]:
        return frozenset((s.date, s.session_id) for s in self.sessions)


def _dropped_ids(overrides: Sequence[PlanOverride]) -> frozenset[str]:
    return frozenset(o.session_id for o in overrides if o.kind == "drop_session" and o.session_id)


def _added_refs(overrides: Sequence[PlanOverride]) -> frozenset[PlannedRef]:
    return frozenset(
        (o.date, o.session_id)
        for o in overrides
        if o.kind == "add_session" and o.date and o.session_id
    )


def planned_week(conn: Connection, plan: Row, rehab: Sequence[niggles.RehabHistory]) -> PlannedWeek:
    """A plan with no version in force at its approval plans nothing."""
    version = programs.in_force_at(conn, str(plan["approved_at"]))
    overrides = week_plans.stored_overrides(conn, str(plan["id"]))
    sessions = plan_sessions(conn, plan, version.form, overrides, rehab) if version else ()
    return PlannedWeek(version, overrides, sessions)


@dataclass(frozen=True)
class _WeekPlan:
    """A week's PlannedWeek with each session's frozen targets. A week with no WeekPlan still
    reads the version in force at its end, for its dose targets."""

    week: PlannedWeek
    planned: tuple[PlannedWork, ...] = ()

    @property
    def form(self) -> ProgramForm | None:
        return self.week.form

    @property
    def overrides(self) -> tuple[PlanOverride, ...]:
        return self.week.overrides


class WeekLog:
    """What every closed week reads, loaded once. A week closes when a window covers its Sunday,
    so a window not yet recorded closes its weeks the same way (`checkin open`)."""

    def __init__(self, conn: Connection, units: Units = "kg") -> None:
        self.conn = conn
        self.redesigns = [datetime.date.fromisoformat(d) for d in programs.redesigns(conn)]
        self._weeks: dict[datetime.date, ClosedWeek] = {}
        library = self._library = exercises.library(conn)
        live = annotations.live(conn)
        current = workouts.current_workouts(conn)
        self.stored_sets = {v.id: v.sets for v in current}
        rpes = workouts.session_rpes(conn)
        sessions = workouts.sessions_of_current(conn)
        exposures = resolve(
            (LoggedWorkout(v.id, _day(v.date), v.sets) for v in current), library, live, units
        )
        self.workouts = tuple(
            WeekWorkout(
                v.id,
                _day(v.date),
                tuple(e for e in exposures if e.workout_id == v.id),
                v.routine_id,
                _started(v.raw),
                workout_class(v.sets, library),
                v.minutes,
                rpes.get(v.id),
            )
            for v in current
        )
        self._by_id = {w.id: w for w in self.workouts}
        self._named = sessions
        self.claims = _claims(live, self.workouts, sessions)
        self.trained_unlogged = _planned_refs(live, "trained_unlogged")
        self.cancelled = _planned_refs(live, "cancelled")
        self.miss_tagged = _planned_refs(live, "miss_tag")
        self.spans = status_spans(conn)
        self.routines = routine_map.mapped(conn)
        self.rehab = niggles.rehab_histories(conn)
        self.muscles = muscle_map(conn)
        self._by_week: dict[datetime.date, list[WeekWorkout]] = {}
        for workout in self.workouts:
            self._by_week.setdefault(self._week_of(workout), []).append(workout)
        self._plans: dict[datetime.date, _WeekPlan] = {}
        self._matches: dict[datetime.date, dict[str, PlannedSession]] = {}
        self.conditioning = frozenset(
            w.id for w in self.workouts if self.kind_of(w.id) == "conditioning"
        )
        self.trained = trained_without_sets(live, current, sessions)
        self.lifting_dates = [
            *(
                w.date
                for w in self.workouts
                if w.kind == "lifting" and w.id not in self.conditioning
            ),
            *(t.date for t in self.trained),
        ]

    def closed(self) -> ClosedWeeks:
        """The weeks the recorded Check-ins closed."""
        return self.closed_by(check_ins.current_windows(self.conn))

    def closed_by(self, windows: WindowList) -> ClosedWeeks:
        if not self.redesigns:
            return ClosedWeeks()
        weeks = tuple(self.week(m) for m in _closed_mondays(windows, self.redesigns[0]))
        return ClosedWeeks(weeks, blocks([(w.monday, w.kind) for w in weeks], self.redesigns))

    def week(self, monday: datetime.date) -> ClosedWeek:
        if monday not in self._weeks:
            self._weeks[monday] = close_week(self.facts(monday))
        return self._weeks[monday]

    def exercise_of(self, logged: StoredSet) -> str | None:
        entry = self._library.get(logged.hevy_template_id or "")
        return entry.exercise_id if entry else None

    def workout(self, workout_id: str) -> WeekWorkout:
        return self._by_id[workout_id]

    def week_of(self, workout_id: str) -> datetime.date:
        return self._week_of(self.workout(workout_id))

    @cached_property
    def matched_exposures(self) -> tuple[Exposure, ...]:
        """Every Exposure, each carrying its workout's Match."""
        matches = {w.id: self.match_of(w.id) for w in self.workouts}
        return tuple(replace(e, match=matches[w.id]) for w in self.workouts for e in w.exposures)

    @property
    def exposures(self) -> tuple[Exposure, ...]:
        """A workout matched to a conditioning session yields an Activity, not lifting
        Exposures (ADR 0010), whatever its sets carry."""
        return lifting_reads(self.matched_exposures)

    def match_of(self, workout_id: str) -> Matched | None:
        """The week's derived Match; a manual coach-led workout the derivation leaves unplaced
        still names its own session."""
        monday = self._week_of(self.workout(workout_id))
        plan = self._plan(monday)
        light = any(o.kind == "light_week" for o in plan.overrides)
        session = self._matched(monday).get(workout_id)
        if session is not None:
            lines = frozenset(
                line for w in plan.planned if w.session == session for line in w.returned
            )
            return Matched(session.session_id, light, lines, session.kind)
        named = self._named.get(workout_id)
        if named is None:
            return None
        authored = plan.form.session(named) if plan.form else None
        lines = frozenset(
            line for w in plan.planned if w.session.session_id == named for line in w.returned
        )
        return Matched(named, light, lines, authored.kind if authored else None)

    def kind_of(self, workout_id: str) -> str | None:
        """The workout's effective kind: its Match's session kind, else its own class. Match
        reads no week kind, so it is known before the return week's lifting dates."""
        match = self.match_of(workout_id)
        return self.workout(workout_id).kind if match is None else match.kind

    def facts(self, monday: datetime.date) -> WeekFacts:
        plan = self._plan(monday)
        form = plan.form
        return WeekFacts(
            monday,
            planned=plan.planned,
            workouts=self._workouts_of(monday),
            routines=self.routines,
            claims=self.claims,
            trained_unlogged=self.trained_unlogged,
            cancelled=self.cancelled,
            miss_tagged=self.miss_tagged,
            spans=self.spans,
            carried=frozenset(o.kind for o in plan.overrides if o.kind in WEEK_OVERRIDES),
            returned=is_return_week(monday, self.lifting_dates),
            muscles=self.muscles,
            estimated={s.id: s.estimated_sets for s in form.sessions if s.estimated_sets}
            if form
            else {},
            dose_target=form.dose.per_muscle if form and form.dose else None,
            lift_dose=form.dose.lift if form and form.dose else {},
            off=off_week_dose(
                form,
                plan.week.sessions,
                self.muscles,
                per_muscle=form.dose.per_muscle,
                lifts=form.dose.lift,
            )
            if form and form.dose
            else OffWeekDose(),
        )

    def _matched(self, monday: datetime.date) -> dict[str, PlannedSession]:
        if monday not in self._matches:
            self._matches[monday] = (
                week_matches(
                    self._plan(monday).planned,
                    self._workouts_of(monday),
                    routines=self.routines,
                    claims=self.claims,
                )
                if self.redesigns and monday >= week_monday(self.redesigns[0])
                else {}
            )
        return self._matches[monday]

    def _plan(self, monday: datetime.date) -> _WeekPlan:
        if monday not in self._plans:
            plan = week_plans.in_force(self.conn, monday.isoformat())
            if plan is None:
                sunday = monday + datetime.timedelta(days=DAYS_IN_WEEK - 1)
                version = programs.in_force_at(self.conn, f"{sunday.isoformat()}T23:59:59")
                self._plans[monday] = _WeekPlan(PlannedWeek(version, (), ()))
            else:
                week = planned_week(self.conn, plan, self.rehab)
                self._plans[monday] = _WeekPlan(week, self._work(str(plan["id"]), week))
        return self._plans[monday]

    def _workouts_of(self, monday: datetime.date) -> tuple[WeekWorkout, ...]:
        return tuple(self._by_week.get(monday, ()))

    def _week_of(self, workout: WeekWorkout) -> datetime.date:
        """A claimed workout belongs to the week of the session it claims, not of its date."""
        claim = self.claims.get(workout.id)
        return week_monday(claim[0] if claim else workout.date)

    def _work(self, plan_id: str, week: PlannedWeek) -> tuple[PlannedWork, ...]:
        """Each planned session with its frozen targets; a drop stays as a Miss."""
        held = {(o.session_id, o.exercise_id) for o in week.overrides if o.kind == "hold"}
        hold_lines = held | {
            (s.session_id, line.exercise)
            for s in week.sessions
            for line in s.lines
            if line.scheme.name == "hold"
        }
        frozen = week_plans.prescriptions(self.conn, plan_id)
        targets = _targets(frozen)
        returned = _returned(frozen)
        lines = _lines(frozen)
        orders = _orders(frozen, week.sessions)
        return tuple(
            PlannedWork(
                s,
                targets.get((s.date, s.session_id), {}),
                dropped=week.drops((s.date, s.session_id)),
                returned=returned.get((s.date, s.session_id), frozenset()),
                held=frozenset(
                    e for session, e in hold_lines if session == s.session_id and e is not None
                ),
                lines=lines.get((s.date, s.session_id))
                or frozenset(line.exercise for line in s.lines),
                orders=orders.get((s.date, s.session_id), {}),
            )
            for s in week.sessions
        )


def plan_sessions(
    conn: Connection,
    plan: Row,
    form: ProgramForm,
    overrides: Sequence[PlanOverride],
    rehab: Sequence[niggles.RehabHistory],
) -> tuple[PlannedSession, ...]:
    """The sessions a stored plan plans, in date then plan order. A drop stays in the week as a
    Miss, so the sessions derive without it, unless an add puts it back on the same date: then
    only the added one is planned there. The rehab sessions are those open when the plan was
    approved, so a later niggle event leaves the week as it closed."""
    monday = datetime.date.fromisoformat(str(plan["week"]))
    approved_on = str(plan["approved_at"])[:10]
    open_rehab = tuple(r.session for r in rehab if r.open_on(approved_on))
    sessions = choose_sessions(
        planned_sessions(
            form,
            position=str(plan["position"]),
            monday=monday,
            rehab=open_rehab,
            parked=parked_sessions(conn, monday),
        ),
        [o for o in overrides if o.kind != "drop_session"],
        form=form,
        position=str(plan["position"]),
        monday=monday,
        rehab=open_rehab,
    )
    return _without_replaced(sessions, overrides)


def _without_replaced(
    sessions: tuple[PlannedSession, ...], overrides: Sequence[PlanOverride]
) -> tuple[PlannedSession, ...]:
    """`choose_sessions` puts an added session after the others of its date, so the last of two
    is the added one."""
    dropped = _dropped_ids(overrides)
    replaced = {ref for ref in _added_refs(overrides) if ref[1] in dropped}
    last = {(s.date, s.session_id): n for n, s in enumerate(sessions)}
    return tuple(
        s
        for n, s in enumerate(sessions)
        if (s.date, s.session_id) not in replaced or last[(s.date, s.session_id)] == n
    )


def trained_without_sets(
    live: Sequence[Annotation], current: Sequence[WorkoutVersion], sessions: Mapping[str, str]
) -> tuple[SessionTrained, ...]:
    """The session dates trained with no logged sets: each `trained_unlogged` Annotation and each
    hand-entered Workout with no sets."""
    return (
        *(SessionTrained(*_planned_ref(a.target)) for a in live if a.kind == "trained_unlogged"),
        *(
            SessionTrained(_day(v.date), sessions.get(v.id))
            for v in current
            if v.source == "manual" and not v.sets
        ),
    )


def _targets(rows: Sequence[Row]) -> dict[PlannedRef, dict[str, tuple[TargetSet, ...]]]:
    found: dict[PlannedRef, dict[str, tuple[TargetSet, ...]]] = {}
    for row in rows:
        session_id, exercise_id = str(row["session_id"]), str(row["exercise_id"])
        groups = cast(list[dict[str, object]], row["set_groups"])
        sets = tuple(
            TargetSet(
                _bottom(group),
                _number(group.get("rpe")),
                _top(group),
                _number(group.get("load")),
                _seconds(group.get("duration_s")),
            )
            for group in groups
            if group.get("type") == "working"
            for _ in range(int(cast(int, group.get("count", 1))))
        )
        if sets:
            found.setdefault((_day(str(row["date"])), session_id), {})[exercise_id] = sets
    return found


def _returned(rows: Sequence[Row]) -> dict[PlannedRef, frozenset[str]]:
    """The lines that took a return band, by planned session (prescription.md, "The cut")."""
    found: dict[PlannedRef, set[str]] = {}
    for row in rows:
        steps = cast(list[dict[str, object]], row["steps"])
        if any(str(step.get("cause", "")).startswith("return") for step in steps):
            ref = (_day(str(row["date"])), str(row["session_id"]))
            found.setdefault(ref, set()).add(str(row["exercise_id"]))
    return {ref: frozenset(lines) for ref, lines in found.items()}


def _lines(rows: Sequence[Row]) -> dict[PlannedRef, frozenset[str]]:
    """Every frozen exercise by planned session; a swapped line froze as the exercise it swapped
    to."""
    found: dict[PlannedRef, set[str]] = {}
    for row in rows:
        ref = (_day(str(row["date"])), str(row["session_id"]))
        found.setdefault(ref, set()).add(str(row["exercise_id"]))
    return {ref: frozenset(lines) for ref, lines in found.items()}


def _orders(
    rows: Sequence[Row], sessions: Sequence[PlannedSession]
) -> dict[PlannedRef, dict[str, LoadOrder]]:
    """Each frozen line's LoadOrder. A swapped line keeps the scheme of the line it swapped, and
    a ladder's later rung, authored under no line of its own, is left out."""
    authored = {(s.session_id, line.exercise): line for s in sessions for line in s.lines}
    found: dict[PlannedRef, dict[str, LoadOrder]] = {}
    for row in rows:
        session_id, exercise_id = str(row["session_id"]), str(row["exercise_id"])
        steps = cast(list[dict[str, object]], row["steps"])
        line = authored.get((session_id, authored_exercise(exercise_id, steps)))
        if line is not None:
            ref = (_day(str(row["date"])), session_id)
            found.setdefault(ref, {})[exercise_id] = LoadOrder.of_line(line)
    return found


def _claims(
    live: Sequence[Annotation], logged: Sequence[WeekWorkout], manual: Mapping[str, str]
) -> dict[str, PlannedRef]:
    dates = {w.id: w.date for w in logged}
    found: dict[str, PlannedRef] = {
        workout_id: (dates[workout_id], session_id)
        for workout_id, session_id in manual.items()
        if workout_id in dates
    }
    for annotation in live:
        planned = annotation.params.get("planned_session")
        if annotation.kind == "match" and isinstance(planned, str):
            workout_id = Ref.parse(annotation.target).id.partition("/")[0]
            found[workout_id] = _planned_ref(planned)
    return found


def _planned_refs(live: Sequence[Annotation], kind: str) -> frozenset[PlannedRef]:
    return frozenset(_planned_ref(a.target) for a in live if a.kind == kind)


def _planned_ref(text: str) -> PlannedRef:
    day, _, session_id = Ref.parse(text).id.partition("/")
    return (_day(day), session_id)


def _bottom(group: Mapping[str, object]) -> int | None:
    reps = group.get("range") or group.get("reps")
    if isinstance(reps, list):
        return int(cast(list[int], reps)[0])
    return reps if isinstance(reps, int) else None


def _top(group: Mapping[str, object]) -> int | None:
    reps = group.get("range") or group.get("reps")
    if isinstance(reps, list):
        return int(cast(list[int], reps)[-1])
    if isinstance(reps, str):
        return None
    return reps if isinstance(reps, int) else None


def _seconds(value: object) -> int | None:
    return value if isinstance(value, int) else None


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) else None


def _started(raw: str | None) -> str:
    """Hevy's start time orders two workouts on one day; a manual workout has none."""
    payload: object = json.loads(raw) if raw else {}
    started = (
        cast(dict[str, object], payload).get("start_time") if isinstance(payload, dict) else None
    )
    return started if isinstance(started, str) else ""


def _day(text: str) -> datetime.date:
    return datetime.date.fromisoformat(text)
