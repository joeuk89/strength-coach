"""`coach progress` as facts: the one shape its verb and the check-in card's deep tier give
(docs/spec/goals.md, "`coach progress`")."""

from collections.abc import Mapping

from coach.core.exercise_ladder import LadderRead
from coach.core.phase_trend import RATE_UNITS
from coach.core.progress import (
    NOTHING_LATELY,
    AdherenceRead,
    BestSet,
    DoseWeek,
    GoalRead,
    LiftLevel,
    LiftProgress,
    MilestoneRead,
    PhaseRead,
    Progress,
)

type Facts = dict[str, object]


def progress_facts(found: Progress) -> Facts:
    block = found.block
    return {
        "block": None
        if block is None
        else {"id": block.id, "start": block.start.isoformat(), "end": block.end.isoformat()},
        "priority_lifts": [_lift(lift) for lift in found.lifts],
        "stall_steps": [
            {
                "exercise": s.exercise_id,
                "step": s.step,
                "date": s.on.isoformat(),
                "because": s.because,
                "text": s.text,
                "this_stall": found.in_open_stall(s),
            }
            for s in found.stall_steps
        ],
        "milestones": [
            _milestone(m, found.milestone_levels[m.milestone.exercise]) for m in found.milestones
        ],
        "next_steps": [step.describe() for step in found.next_steps],
        "ladders": [ladder_row(r) for r in found.ladders],
        "dose": {"target": dict(found.dose_target), "weeks": [_week(w) for w in found.dose]},
        "adherence": _adherence(found.adherence),
        "phase": _phase(found.phase),
        "goal": _goal(found.goal),
    }


def ladder_row(read: LadderRead) -> Mapping[str, object]:
    return {
        "session": read.line.session_id,
        "line": read.line.exercise,
        "rung": read.rung,
        "exercise": read.exercise,
        "rungs": read.rungs,
        "exposures": read.exposures,
        "needed": read.needed,
        "met": read.met,
        "held": read.held,
        "next": read.next,
        "label": read.label,
        "next_label": read.next_label,
    }


def _lift(lift: LiftProgress) -> Facts:
    return {
        "exercise": lift.exercise_id,
        "scheme": lift.scheme,
        "e1rm_now": lift.e1rm_now,
        "e1rm_by_block": [{"block": b, "e1rm": e} for b, e in lift.e1rm_by_block],
        "change_over_block": lift.change_over_block,
        "change_over_three": lift.change_over_three,
        "best": _best(lift.best),
        "stall_streak": lift.stall_streak,
        "stall": None if lift.stall is None else lift.stall.describe(),
        "resets": lift.resets,
        "signal": lift.signal,
    }


def _best(best: BestSet | None) -> Facts | None:
    if best is None:
        return None
    return {"date": best.date.isoformat(), "load": best.load, "reps": best.reps}


def _milestone(read: MilestoneRead, level: LiftLevel) -> Facts:
    counts_from = read.milestone.counts_from
    return {
        "exercise": read.milestone.exercise,
        "target": read.milestone.target.describe(),
        "counts_from": None if counts_from is None else counts_from.isoformat(),
        "reached": None if read.reached is None else read.reached.isoformat(),
        "to_go": read.to_go if read.computable else "not computable",
        "reason": None
        if read.reason is None
        else {"code": read.reason.code, "message": read.reason.message},
        "last": None
        if read.last is None
        else {"to_go": read.last.to_go, "date": read.last.date.isoformat()},
        "best": _level_set(level.best),
        "current": _current(level),
    }


def _current(level: LiftLevel) -> Facts | str | None:
    if level.now is None:
        return NOTHING_LATELY
    return _level_set(level.now) if level.below_best else None


def _level_set(best: BestSet | None) -> Facts | None:
    facts = _best(best)
    return None if best is None or facts is None else {**facts, "load_mode": best.load_mode}


def _week(week: DoseWeek) -> Facts:
    return {
        "week": week.monday.isoformat(),
        "kind": week.kind,
        "muscles": dict(week.muscles),
        "lifts": dict(week.lifts),
    }


def _adherence(read: AdherenceRead | None) -> Facts | None:
    if read is None:
        return None
    return {
        "core": {"planned": read.core_planned, "trained": read.core_trained},
        "optional_trained": read.optional_trained,
        "misses_by_tag": dict(read.misses),
    }


def _phase(read: PhaseRead | None) -> Facts | None:
    if read is None:
        return None
    return {
        "kind": read.kind,
        "target_rate": read.target_rate,
        "observed_rate": read.observed_rate,
        "rate_units": RATE_UNITS,
        "until": dict(read.until),
        "met": read.met,
    }


def _goal(read: GoalRead | None) -> Facts | None:
    if read is None:
        return None
    return {"kind": read.kind, "adopted": read.adopted, "why": read.why}
