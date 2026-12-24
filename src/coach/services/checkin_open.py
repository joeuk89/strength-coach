"""`checkin open`: the check-in card at a date and the outside-plan codes it reports (docs/spec/
check-in.md, "Views"; docs/spec/week.md, "Which verb reports which outside-plan code")."""

import datetime
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import cast

from coach.core import check_in_card as card
from coach.core.activity_rules import QUALITY_CAP, run_spikes
from coach.core.check_in import Answers, DeepReason, Window, check_in_window
from coach.core.check_in_card import Card, CardField
from coach.core.clock import Clock
from coach.core.closed_week.adherence import adherence
from coach.core.closed_week.week import ClosedWeek
from coach.core.condition import NextStep
from coach.core.config import DEFAULT_CHECKIN_CADENCE_DAYS, Units
from coach.core.e1rm import e1rm
from coach.core.exposure import Exposure, ExposureSet
from coach.core.hevy_notes import HevyNotes
from coach.core.lift_doubts import LoggedLine, logged_lines, unmatched_line
from coach.core.load_order import LoadOrder
from coach.core.phase_trend import (
    WeighIns,
    fourteen_day_average,
    observed_rate,
    phase_condition_met,
)
from coach.core.planned_week import DAYS_IN_WEEK, week_monday
from coach.core.program.form import ProgramForm
from coach.core.progress import Progress
from coach.core.registries.program import COMPOUND_PATTERNS
from coach.core.units import from_kg
from coach.services.cadence import cadence_signals
from coach.services.check_in_warnings import activities, check_in_warnings
from coach.services.closed_weeks import WeekLog
from coach.services.fatigue import Fatigue
from coach.services.hevy_notes import read_hevy_notes
from coach.services.ladders import ladder_reads
from coach.services.lift_stalls import open_stalls
from coach.services.next_steps import next_steps
from coach.services.progress import progress
from coach.services.status import check_in_due_on, deep_events
from coach.store import (
    annotations,
    check_ins,
    exercises,
    follow_ups,
    goals,
    niggles,
    notes,
    observations,
    phases,
    programs,
    readings,
    week_plans,
    workouts,
)
from coach.store.connection import Connection
from coach.store.rows import Row

WEEK = datetime.timedelta(days=DAYS_IN_WEEK)
_DAY = datetime.timedelta(days=1)


def checkin_open(
    conn: Connection,
    clock: Clock,
    *,
    units: Units,
    bodyweight_units: Units,
    date: datetime.date | None = None,
    tier: str | None = None,
    readiness: str | None = None,
    sleep: str | None = None,
    cadence_days: int = DEFAULT_CHECKIN_CADENCE_DAYS,
) -> Card:
    """`tier` only raises the derived tier to `deep`, and is honoured on a catch-up. `readiness`
    and `sleep` are the athlete's answers for this check-in, asked before the card."""
    on = date or clock.today()
    previous = check_ins.newest_current(conn, before=on)
    window = check_in_window(
        on,
        previous_end=previous.window.end if previous else None,
        first_plan_monday=week_plans.first_week(conn),
    )

    log = WeekLog(conn, units)
    zone = clock.zone
    steps = next_steps(
        conn, on=on, units=units, bodyweight_units=bodyweight_units, zone=zone, log=log
    )
    stalls = open_stalls(conn, on=on, units=units, zone=zone, log=log)

    def chosen(proposed: bool) -> _Tier:
        due = check_in_due_on(
            conn, on, cadence_days, deep_events(steps, stalls), light_week_proposed=proposed
        )
        if due.tier == "deep" and not window.catch_up:
            return _Tier("deep", due.reasons)
        return _Tier("deep", (DeepReason("asked_for"),)) if tier == "deep" else _Tier("light")

    def review(chosen: str, phase: card.PhaseRead | None) -> _Review:
        deep = chosen == "deep"
        return _Review(
            card.long_view(steps, stalls, phase, deep=deep),
            progress(
                conn, on=on, units=units, bodyweight_units=bodyweight_units, zone=zone, log=log
            )
            if deep
            else None,
        )

    return _card(
        conn,
        log,
        on,
        window,
        previous,
        Answers(readiness, sleep),
        steps,
        chosen,
        review,
        units=units,
        bodyweight_units=bodyweight_units,
        zone=zone,
    )


@dataclass(frozen=True)
class _Tier:
    name: str
    reasons: tuple[DeepReason, ...] = ()


@dataclass(frozen=True)
class _Review:
    """What only an opening card shows of the whole program."""

    long_view: CardField | None = None
    report: Progress | None = None


def record_card(
    conn: Connection,
    row: check_ins.StoredCheckIn,
    *,
    units: Units,
    bodyweight_units: Units,
    zone: datetime.tzinfo,
) -> Card:
    """The card over a recorded Check-in's own window and tier, from the store as it stands now:
    what its rendered record shows (check-in.md, "Views"). The long view and the progress report
    read what is open now, so an old check-in's page carries neither."""
    log = WeekLog(conn, units)
    return _card(
        conn,
        log,
        row.date,
        row.window,
        check_ins.newest_current(conn, before=row.date),
        row.answers,
        next_steps(
            conn, on=row.date, units=units, bodyweight_units=bodyweight_units, zone=zone, log=log
        ),
        lambda _: _Tier(row.tier),
        lambda _tier, _phase: _Review(),
        units=units,
        bodyweight_units=bodyweight_units,
        zone=zone,
    )


def _card(
    conn: Connection,
    log: WeekLog,
    on: datetime.date,
    window: Window,
    previous: check_ins.StoredCheckIn | None,
    answers: Answers,
    steps: Sequence[NextStep],
    tier_of: Callable[[bool], _Tier],
    review_of: Callable[[str, card.PhaseRead | None], _Review],
    *,
    units: Units,
    bodyweight_units: Units,
    zone: datetime.tzinfo,
) -> Card:
    fatigue = Fatigue(conn, log)
    earlier = [r for r in fatigue.check_ins if r.date < on]
    windows = [*((r.window.start, r.window.end) for r in earlier), (window.start, window.end)]
    opened = fatigue.opened(window, answers, windows)
    standing = fatigue.standing(before=on)
    tier = tier_of(opened.proposal.state == "propose")
    chosen = tier.name
    closed = log.closed_by(windows)
    closing = [w for w in closed.weeks if window.start <= w.monday + WEEK - _DAY <= window.end]
    plan = week_plans.in_force(conn, week_monday(on).isoformat())
    version = programs.latest(conn)
    weighed = readings.weigh_ins(conn)
    logged = activities(conn, log)
    phase = _phase_read(conn, weighed, on, bodyweight_units)
    review = review_of(chosen, phase)
    hevy_notes = read_hevy_notes(conn, units)
    session_reads = _session_reads(log, window, closing, hevy_notes)
    fields: list[CardField | None] = [
        card.header(window, chosen, tier.reasons, None if plan is None else str(plan["id"])),
        card.sessions(session_reads, _other_notes(log, window, session_reads, hevy_notes)),
        card.week_kind(closing),
        None
        if version is None
        else card.block(
            opened.proposal,
            block_id=opened.block.id if opened.block else None,
            standing=standing.proposal if standing else None,
            standing_from=standing.check_in if standing else None,
        ),
        None if version is None else card.adherence(adherence(closed.weeks, on)),
        card.dose(closing, closed.weeks),
        card.lifts(
            _lift_reads(conn, log, window, version.form if version else None, hevy_notes),
            emphasis=version.form.emphasis if version else "hypertrophy",
            lines=_logged_lines(log, window, session_reads),
        ),
        card.ladders(ladder_reads(conn, units=units, on=on, zone=zone)),
        card.readiness(previous.answers.readiness if previous else None),
        card.sleep(
            fatigue.nights,
            window.end,
            answers.sleep,
            previous=previous.answers.sleep if previous else None,
        ),
        card.weight_phase(
            sum(1 for d in weighed if window.start <= d <= window.end),
            _in_units(fourteen_day_average(weighed, on), bodyweight_units),
            bodyweight_units,
            phase,
        ),
        card.activities(
            [
                card.ActivityRead(a.id, a.date, a.kind, a.minutes, a.rpe, a.quality)
                for a in logged
                if window.start <= a.date <= window.end
            ],
            cap=QUALITY_CAP,
            spikes=[
                str(f.scope.workout_id)
                for f in run_spikes([a for a in logged if a.date <= on], since=window.start)
            ],
        ),
        card.niggles(_niggle_reads(conn)),
        card.follow_ups(_follow_up_reads(conn, steps), on=on, deep=chosen == "deep"),
        card.notes(_note_reads(conn, window)),
        review.long_view,
        card.deep_tier(_deep_read(conn, review.report), tier=chosen),
    ]
    warnings = (
        *check_in_warnings(
            conn,
            log,
            window,
            on=on,
            bodyweight_units=bodyweight_units,
            steps=steps,
            closed=closed.weeks,
        ),
        *cadence_signals(conn, closed, units=units, on=on, zone=zone),
    )
    return Card(window, chosen, card.assemble(fields), warnings)


def _session_reads(
    log: WeekLog, window: Window, closing: Sequence[ClosedWeek], hevy_notes: HevyNotes
) -> list[card.SessionRead]:
    closes = {w.monday for w in closing}
    found: list[card.SessionRead] = []
    if not log.redesigns:
        return found
    unmapped = _unmapped_titles(log.conn)
    monday = max(week_monday(window.start), week_monday(log.redesigns[0]))
    while monday <= window.end:
        for outcome in log.week(monday).sessions:
            if not window.start <= outcome.session.date <= window.end:
                continue
            titles = dict.fromkeys(t for w in outcome.workout_ids for t in unmapped.get(w, ()))
            notes = (hevy_notes.on_workout(w) for w in outcome.workout_ids)
            found.append(
                card.SessionRead(
                    outcome,
                    monday in closes,
                    tuple(titles),
                    tuple(note for note in notes if note is not None),
                )
            )
        monday += WEEK
    return found


def _unmapped_titles(conn: Connection) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for logged in workouts.unmapped_sets(conn):
        found.setdefault(logged.workout_id, []).append(logged.hevy_title or logged.hevy_template_id)
    return found


def _other_notes(
    log: WeekLog, window: Window, reads: Sequence[card.SessionRead], hevy_notes: HevyNotes
) -> list[card.NoteOn]:
    """The window's Hevy notes with no core session's row or lift's row to sit beside."""
    rowed = {w for r in reads if r.outcome.session.tier == "core" for w in r.outcome.workout_ids}
    lifted = {(e.workout_id, e.exercise_id) for e in _trained(log, window)}
    found: list[card.NoteOn] = []
    for workout in log.workouts:
        if not window.start <= workout.date <= window.end:
            continue
        match = log.match_of(workout.id)
        session = None if match is None else match.session_id
        note = hevy_notes.on_workout(workout.id)
        if note is not None and workout.id not in rowed:
            found.append(card.NoteOn(workout.date, session, note))
        found += [
            card.NoteOn(workout.date, session, text, exercise)
            for exercise, text in hevy_notes.on_exercises(workout.id).items()
            if (workout.id, exercise) not in lifted
        ]
    return found


def _trained(log: WeekLog, window: Window) -> list[Exposure]:
    """The window's exposures the Lifts rows read."""
    return [e for e in log.exposures if window.start <= e.date <= window.end and e.working]


def _logged_lines(
    log: WeekLog, window: Window, reads: Sequence[card.SessionRead]
) -> list[LoggedLine]:
    """Each session's lines, then every exposure in the window no session took."""
    taken = {w for read in reads for w in read.outcome.workout_ids}
    return [
        *(
            line
            for read in reads
            for line in logged_lines(
                read.outcome, light_week=_in_light_week(log, read.outcome.workout_ids)
            )
        ),
        *(unmatched_line(e) for e in _trained(log, window) if e.workout_id not in taken),
    ]


def _in_light_week(log: WeekLog, workout_ids: Sequence[str]) -> bool:
    matches = (log.match_of(w) for w in workout_ids)
    return any(match is not None and match.light_week for match in matches)


def _top_set(exposure: Exposure, order: LoadOrder) -> ExposureSet:
    return max(
        exposure.working,
        key=lambda s: (order.band_hardness(s.load) if s.load else 0, s.reps or 0),
    )


def _lift_reads(
    conn: Connection,
    log: WeekLog,
    window: Window,
    form: ProgramForm | None,
    hevy_notes: HevyNotes,
) -> list[card.LiftRead]:
    every = log.exposures
    inside = sorted(_trained(log, window), key=lambda e: e.date)
    patterns = {str(r["id"]): r["pattern"] for r in exercises.every(conn)}
    priority = _priority_lifts(conn)
    by_ref = {e.ref: e for e in every}
    counts = Counter(e.exercise_id for e in inside)
    latest: dict[str, Exposure] = {}
    notes: dict[str, list[card.NoteOn]] = {}
    for exposure in inside:
        latest[exposure.exercise_id] = exposure
        note = hevy_notes.on_exercise(exposure.workout_id, exposure.exercise_id)
        if note is not None:
            notes.setdefault(exposure.exercise_id, []).append(
                card.NoteOn(exposure.date, exposure.session_id, note)
            )
    reads: list[card.LiftRead] = []
    for exercise_id, exposure in latest.items():
        top = _top_set(exposure, LoadOrder.of_lift(form, exercise_id))
        after = e1rm(every, exercise_id, window.end + _DAY)
        before = e1rm(every, exercise_id, window.start)
        reads.append(
            card.LiftRead(
                exercise_id,
                exercise_id in priority,
                patterns.get(exercise_id) in COMPOUND_PATTERNS,
                (top.load.amount if top.load else None, top.reps, top.rpe),
                after.load.amount if after else None,
                before.load.amount if before else None,
                tuple(s.duration_s for s in exposure.working),
                _prescribed_seconds(log, exposure),
                _source(exposure),
                _source(by_ref[after.exposure]) if after else None,
                counts[exercise_id],
                tuple(notes.get(exercise_id, ())),
            )
        )
    return reads


def _source(exposure: Exposure) -> card.ExposureSource:
    return card.ExposureSource(exposure.ref, exposure.date, exposure.session_id)


def _prescribed_seconds(log: WeekLog, exposure: Exposure) -> int | None:
    """The longest set the line prescribed in the session the exposure's workout matched."""
    monday = log.week_of(exposure.workout_id)
    if not log.redesigns or monday < week_monday(log.redesigns[0]):
        return None
    for outcome in log.week(monday).sessions:
        if exposure.workout_id not in outcome.workout_ids:
            continue
        for line in outcome.lines:
            if line.exercise == exposure.exercise_id:
                return max((t.seconds for t in line.targets if t.seconds is not None), default=None)
    return None


def _niggle_reads(conn: Connection) -> list[card.NiggleRead]:
    return [
        card.NiggleRead(
            str(n["id"]),
            str(n["site"]),
            str(n["status"]),
            len(cast(list[Row], n["constraints"])),
        )
        for n in niggles.every(conn)
        if n["status"] != "resolved"
    ]


def _follow_up_reads(conn: Connection, steps: Sequence[NextStep]) -> list[card.FollowUpRead]:
    by_id = {step.id: step for step in steps}
    return [
        card.FollowUpRead(
            str(f["id"]),
            str(f["text"]),
            None if f["due"] is None else datetime.date.fromisoformat(str(f["due"])),
            by_id.get(str(f["id"])),
        )
        for f in follow_ups.still_open(conn)
    ]


def _note_reads(conn: Connection, window: Window) -> list[card.NoteRead]:
    found: list[card.NoteRead] = []
    for row in notes.every(conn):
        day = datetime.date.fromisoformat(str(row["date"]))
        if window.start <= day <= window.end:
            found.append(card.NoteRead(day, str(row["text"]), cast(str | None, row["about"])))
    return found


def _phase_read(
    conn: Connection, weighed: WeighIns, on: datetime.date, bodyweight_units: Units
) -> card.PhaseRead | None:
    phase = phases.in_force(conn)
    if phase is None:
        return None
    return card.PhaseRead(
        phase.id,
        phase.kind,
        phase.rate_pct_bw_per_week,
        observed_rate(weighed, on),
        {"kind": phase.until.kind, "value": _plain(phase.until.value)},
        phase_condition_met(phase, weighed, on, units=bodyweight_units) is not None,
    )


def _deep_read(conn: Connection, report: Progress | None) -> card.DeepRead:
    """Misses by tag since the last deep check-in, and the open Observations."""
    since = check_ins.last_deep(conn)
    tags: Counter[str] = Counter()
    for row in annotations.every(conn):
        if row["kind"] != "miss_tag" or row["withdrawn_by"] or row["withdraws"]:
            continue
        day = str(row["target"]).partition(":")[2][:10]
        if since is None or day > since.isoformat():
            tags[str(row["because"])] += 1
    return card.DeepRead(dict(sorted(tags.items())), tuple(observations.current(conn)), report)


def _priority_lifts(conn: Connection) -> tuple[str, ...]:
    stored = goals.current(conn)
    return stored.goal.priority_lifts if stored else ()


def _in_units(kg: float | None, units: Units) -> float | None:
    return None if kg is None else from_kg(kg, units)


def _plain(value: object) -> object:
    return value.isoformat() if isinstance(value, datetime.date) else value
