"""`coach progress`: where the athlete stands against the Goal at the block boundary
(docs/spec/goals.md, "`coach progress`")."""

import datetime
from collections import Counter
from collections.abc import Mapping, Sequence

from coach.core.cadence import BlockSpan
from coach.core.closed_week.week import ClosedWeek
from coach.core.config import Units
from coach.core.e1rm import e1rm
from coach.core.exposure import Exposure
from coach.core.linear import resets
from coach.core.load_order import BAND_RESISTS, LoadOrder
from coach.core.phase_trend import observed_rate, phase_condition_met
from coach.core.program.form import Line, ProgramForm
from coach.core.progress import (
    PRECISION,
    AdherenceRead,
    DoseWeek,
    GoalRead,
    LiftProgress,
    LineHistory,
    PhaseRead,
    Progress,
    best_set,
    lift_level,
    milestone_read,
)
from coach.services.cadence import cadence_signals, closed_spans
from coach.services.closed_weeks import ClosedWeeks, WeekLog
from coach.services.history import read_history
from coach.services.ladders import ladder_reads
from coach.services.lift_stalls import JudgedLift, judged_priority_lifts, stall_steps_taken
from coach.services.next_steps import next_steps
from coach.store import annotations, check_ins, decisions, goals, phases, programs, readings
from coach.store.connection import Connection

BLOCKS_READ = 3
_DAY = datetime.timedelta(days=1)


def progress(
    conn: Connection,
    *,
    on: datetime.date,
    units: Units,
    bodyweight_units: Units,
    zone: datetime.tzinfo,
    full: bool = False,
    log: WeekLog | None = None,
) -> Progress:
    """`log` is the closed-week log already built for the same store, if any."""
    log = log or WeekLog(conn, units)
    closed = log.closed_by(check_ins.current_windows(conn))
    spans = closed_spans(closed)
    block = spans[-1] if spans else None
    dosed = _weeks_in(closed, block)
    exposures = read_history(conn, units, log).lifting
    version = programs.latest(conn)
    form = version.form if version else None
    stored = goals.current(conn)
    signals = cadence_signals(conn, closed, units=units, on=on, zone=zone)
    by_exercise = {str(s.scope.exercise_id): s.code for s in signals}
    weigh_ins = readings.weigh_ins(conn)
    milestones = stored.goal.milestones if stored else ()
    return Progress(
        block=block,
        lifts=tuple(
            _lift(lift, form, exposures, spans, on, by_exercise.get(lift.exercise_id))
            for lift in judged_priority_lifts(conn, on=on, units=units, zone=zone, log=log)
        ),
        stall_steps=stall_steps_taken(conn, on=on, zone=zone),
        milestones=tuple(
            milestone_read(m, exposures, weigh_ins, units, LoadOrder.of_lift(form, m.exercise))
            for m in milestones
        ),
        milestone_levels={
            exercise: lift_level(exposures, exercise, LoadOrder.of_lift(form, exercise), on)
            for exercise in {m.exercise for m in milestones}
        },
        next_steps=next_steps(
            conn, on=on, units=units, bodyweight_units=bodyweight_units, zone=zone, log=log
        ),
        ladders=ladder_reads(conn, units=units, on=on, zone=zone),
        dose=_dose(dosed),
        dose_target=_dose_target(dosed),
        adherence=_adherence(conn, closed, block),
        phase=_phase(conn, weigh_ins, on, bodyweight_units),
        goal=GoalRead(stored.goal.kind, stored.adopted, stored.goal.why) if stored else None,
        history=_history(form, exposures, block) if full and form else (),
        signals=signals,
    )


def newest_day(conn: Connection, units: Units, zone: datetime.tzinfo) -> datetime.date | None:
    """The newest day the store records a logged exposure, a live weigh-in, a current
    Check-in's window end, a stall step or the open Phase's start."""
    phase = phases.in_force(conn)
    days = [
        *(e.date for e in read_history(conn, units).exposures),
        *readings.weigh_ins(conn),
        *(end for _, end in check_ins.current_windows(conn)),
        *(step.on for step in decisions.stall_steps(conn, zone)),
        *((phase.opened,) if phase else ()),
    ]
    return max(days, default=None)


def _lift(
    lift: JudgedLift,
    form: ProgramForm | None,
    exposures: Sequence[Exposure],
    spans: Sequence[BlockSpan],
    today: datetime.date,
    signal: str | None,
) -> LiftProgress:
    exercise = lift.exercise_id
    line = lift.judged.line if lift.judged else None
    read = spans[-BLOCKS_READ:]
    return LiftProgress(
        exercise_id=exercise,
        scheme=line.scheme.name if line else None,
        e1rm_now=_e1rm(exposures, exercise, today + _DAY),
        e1rm_by_block=tuple((s.id, _e1rm(exposures, exercise, s.end + _DAY)) for s in read),
        change_over_block=_change(exposures, exercise, read[-1:]),
        change_over_three=_change(exposures, exercise, read),
        best=best_set(exposures, exercise, LoadOrder.of_lift(form, exercise)),
        stall_streak=len(lift.stall.stall.streak) if lift.stall else 0,
        resets=_resets(line, lift.history),
        signal=signal,
        stall=lift.stall,
    )


def _e1rm(exposures: Sequence[Exposure], exercise: str, on: datetime.date) -> float | None:
    found = e1rm(exposures, exercise, on)
    return None if found is None else found.load.amount


def _change(
    exposures: Sequence[Exposure], exercise: str, spans: Sequence[BlockSpan]
) -> float | None:
    if not spans:
        return None
    start = _e1rm(exposures, exercise, spans[0].start)
    end = _e1rm(exposures, exercise, spans[-1].end + _DAY)
    return None if start is None or end is None else round(end - start, PRECISION)


def _resets(line: Line | None, history: Sequence[Exposure]) -> int:
    if line is None or line.scheme.name != "linear":
        return 0
    on_line = [e for e in history if e.exercise_id == line.exercise]
    loads = [top for e in on_line if (top := e.top_load(BAND_RESISTS)) is not None]
    return len(resets(line, on_line, None, loads[0].mode)) if loads else 0


def _weeks_in(closed: ClosedWeeks, block: BlockSpan | None) -> list[ClosedWeek]:
    if block is None:
        return []
    return [w for w in closed.weeks if block.holds(w.monday)]


def _dose(weeks: Sequence[ClosedWeek]) -> tuple[DoseWeek, ...]:
    return tuple(
        DoseWeek(
            week.monday,
            week.kind,
            {m: round(v, 1) for m, v in sorted(week.dose.items())},
            dict(week.lift_dose),
        )
        for week in weeks
    )


def _dose_target(weeks: Sequence[ClosedWeek]) -> dict[str, int]:
    """The targets the block's newest closed week was judged against."""
    if not weeks or weeks[-1].dose_target is None:
        return {}
    return {"per_muscle": weeks[-1].dose_target, **weeks[-1].lift_dose_target}


def _adherence(
    conn: Connection, closed: ClosedWeeks, block: BlockSpan | None
) -> AdherenceRead | None:
    if block is None:
        return None
    weeks = _weeks_in(closed, block)
    ordinary_weeks = [w for w in weeks if w.ordinary]
    optional = sum(
        1
        for w in weeks
        for outcome in w.sessions
        if outcome.session.tier == "optional" and outcome.trained
    )
    return AdherenceRead(
        sum(w.adherence_planned for w in ordinary_weeks),
        sum(w.adherence_trained for w in ordinary_weeks),
        optional,
        _misses(conn, block),
    )


def _misses(conn: Connection, block: BlockSpan) -> dict[str, int]:
    tags: Counter[str] = Counter()
    for row in annotations.every(conn):
        if row["kind"] != "miss_tag" or row["withdrawn_by"] or row["withdraws"]:
            continue
        day = datetime.date.fromisoformat(str(row["target"]).partition(":")[2][:10])
        if block.holds(day):
            tags[str(row["because"])] += 1
    return dict(sorted(tags.items()))


def _phase(
    conn: Connection,
    weigh_ins: Mapping[datetime.date, float],
    today: datetime.date,
    bodyweight_units: Units,
) -> PhaseRead | None:
    phase = phases.in_force(conn)
    if phase is None:
        return None
    value = phase.until.value
    return PhaseRead(
        phase.kind,
        phase.rate_pct_bw_per_week,
        observed_rate(weigh_ins, today),
        {
            "kind": phase.until.kind,
            "value": value.isoformat() if isinstance(value, datetime.date) else value,
        },
        phase_condition_met(phase, weigh_ins, today, units=bodyweight_units) is not None,
    )


def _history(
    form: ProgramForm, exposures: Sequence[Exposure], block: BlockSpan | None
) -> tuple[LineHistory, ...]:
    since = block.start if block else datetime.date.min
    found: list[LineHistory] = []
    for session in form.sessions:
        for line in session.lines:
            logged = sorted(
                (e for e in exposures if e.exercise_id == line.exercise and e.date >= since),
                key=lambda e: e.date,
            )
            found.append(
                LineHistory(
                    line.exercise,
                    session.id,
                    tuple(
                        (
                            e.date,
                            tuple(
                                (None if s.load is None else s.load.amount, s.reps)
                                for s in e.working
                            ),
                        )
                        for e in logged
                    ),
                )
            )
    return tuple(found)
