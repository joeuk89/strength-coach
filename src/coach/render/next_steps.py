"""A next step's condition and how far it has to go, in words for a page (docs/spec/goals.md,
"Next steps")."""

from collections.abc import Mapping
from typing import cast

from coach.core.condition import Condition
from coach.core.goal import Target
from coach.core.pages import PageNames
from coach.core.registries.ledger import MILESTONE_TARGET_KINDS
from coach.core.registries.registry import title_of
from coach.render.markdown import cell

UNMEASURED = {
    "athletes_word": "yours to say",
    "line_gone": "no longer measurable: its line is off the program or on no ladder",
    "manual_rung": "the last rung is yours to call",
    "not_enough_logged": "not enough logged to tell",
}


def condition_text(condition: Condition, names: PageNames) -> str:
    exercise = names.exercise(str(condition.exercise))
    match condition.kind:
        case "ladder_finished":
            return f"ladder finished on {names.session(str(condition.session))}: {exercise}"
        case "target_reached" if condition.target is not None:
            return f"{exercise}, {target_text(condition.target)}"
        case "bodyweight_at_or_below":
            return f"14-day average bodyweight at or under {cell(condition.value)}"
        case "bodyweight_at_or_above":
            return f"14-day average bodyweight at or over {cell(condition.value)}"
        case _:
            return str(condition.text)


def target_text(target: Target) -> str:
    title = title_of(MILESTONE_TARGET_KINDS, target.kind)
    if target.kind == "load_x_reps":
        return f"{title}: {cell(target.load)} × {cell(target.reps)}"
    return f"{title}: {cell(target.value)}"


def to_go_text(step: Mapping[str, object]) -> str:
    """`step` is `NextStep.describe()`."""
    to_go = step["to_go"]
    unmeasured = step["unmeasured"]
    parts = (
        None if to_go is None else cell(cast(Mapping[str, object], to_go)),
        None if unmeasured is None else UNMEASURED[str(unmeasured)],
    )
    return "; ".join(part for part in parts if part) or cell(None)
