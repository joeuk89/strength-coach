"""The warning on a new milestone the athlete's history already meets (docs/spec/goals.md,
"Milestone")."""

from collections.abc import Sequence
from dataclasses import replace

from coach.core.config import Units
from coach.core.exposure import Exposure
from coach.core.flag import Flag, Scope, raise_flag
from coach.core.goal import Milestone, Target
from coach.core.load_order import LoadOrder
from coach.core.phase_trend import WeighIns
from coach.core.progress import milestone_read


def milestone_already_met(
    milestone: Milestone,
    exposures: Sequence[Exposure],
    weigh_ins: WeighIns,
    units: Units,
    order: LoadOrder,
) -> Flag | None:
    """Given a milestone that has a date to count from."""
    ever = replace(milestone, counts_from=None)
    first = milestone_read(ever, exposures, weigh_ins, units, order).reached
    if first is None:
        return None
    reached = milestone_read(milestone, exposures, weigh_ins, units, order).reached
    if reached == first:
        verdict = "that counts and the milestone reads as reached that day"
    elif reached is None:
        verdict = "that does not count and the milestone is not reached"
    else:
        verdict = f"that does not count, but the milestone reads as reached on {reached}"
    return raise_flag(
        "milestone_already_met",
        Scope("exercise", exercise_id=milestone.exercise),
        {
            "target": milestone.target.describe(),
            "first_met": first.isoformat(),
            "counts_from": str(milestone.counts_from),
            "reached": None if reached is None else reached.isoformat(),
        },
        f"{milestone.exercise} already met this milestone ({_target(milestone.target)}) on "
        f"{first}. It counts from {milestone.counts_from}, so {verdict}",
    )


def _target(target: Target) -> str:
    if target.kind == "load_x_reps":
        return f"{target.load:g} × {target.reps}"
    if target.kind == "e1rm":
        return f"an e1RM of {target.value:g}"
    return f"{target.value:g} times bodyweight"
