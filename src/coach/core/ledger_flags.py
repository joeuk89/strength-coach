from collections.abc import Mapping
from typing import cast

from coach.core.condition import NextStep
from coach.core.flag import Flag, Scope, raise_flag


def niggle_unconstrained(niggle_id: str, opened: str) -> Flag:
    return raise_flag(
        "niggle_unconstrained",
        Scope("instance"),
        {"niggle_id": niggle_id, "opened": opened},
        f"niggle {niggle_id}, open since {opened}, carries no constraint; give it one with a "
        "[[niggle]] event, or resolve it",
    )


def followup_due(follow_up_id: str, due: str) -> Flag:
    return raise_flag(
        "followup_due",
        Scope("instance"),
        {"follow_up_id": follow_up_id, "due": due},
        f"follow-up {follow_up_id} was due {due}; keep, defer, resolve or drop it",
    )


def followup_condition_met(step: NextStep) -> Flag | None:
    """Stands until the follow-up is deferred, resolved or dropped (goals.md, "Next steps")."""
    met, value = step.read.met, step.read.value
    if met is None or value is None:
        return None
    return raise_flag(
        "followup_condition_met",
        Scope("instance"),
        {
            "follow_up_id": step.id,
            "condition": step.condition.describe(),
            "value": dict(value),
            "met": met.isoformat(),
        },
        f"next step {step.id} ({step.text}) had its condition met on {met}: "
        f"{_met_by(step.condition.kind, value)}; agree it with the athlete, then resolve, defer "
        "or drop it",
    )


def _met_by(kind: str, value: Mapping[str, object]) -> str:
    if kind == "ladder_finished":
        rung = value["rung"]
        if isinstance(rung, Mapping):
            assisted = cast(Mapping[str, object], rung)
            return f"the ladder's last rung, {assisted['load']:g} {assisted['load_mode']}, was hit"
        return f"rung {rung}, the ladder's last, met its criterion"
    if "bodyweight" in value:
        return f"the 14-day bodyweight average was {value['bodyweight']:g}"
    if "multiple" in value:
        return f"the lift reached {value['multiple']:g} times bodyweight"
    if "reps" in value:
        return f"a set of {value['reps']} at {value['load']:g}"
    return f"an e1RM of {value['load']:g}"


def training_max_unused(exercise_id: str, scheme: str | None, decision_id: str) -> Flag:
    """A `training_max` Decision on an exercise whose scheme does not read one (overrides.md)."""
    return raise_flag(
        "training_max_unused",
        Scope("exercise", exercise_id=exercise_id),
        {"scheme": scheme, "decision_id": decision_id},
        f"training max {decision_id} on {exercise_id} is read by no line"
        + (f": its scheme is {scheme}" if scheme else ""),
    )
