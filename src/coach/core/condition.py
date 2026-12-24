"""What a follow-up waits for in place of a due date, which makes it a next step, and what a read
of one gives (docs/spec/goals.md, "Next steps")."""

import datetime
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from coach.core.draft_fields import Fields, required
from coach.core.goal import Target, parse_target
from coach.core.registries.ledger import FOLLOW_UP_CONDITIONS

BODYWEIGHT_KINDS = ("bodyweight_at_or_below", "bodyweight_at_or_above")

type Unmeasured = Literal["athletes_word", "line_gone", "manual_rung", "not_enough_logged"]


@dataclass(frozen=True)
class Condition:
    """The fields each kind takes are its registry row's."""

    kind: str
    session: str | None = None
    exercise: str | None = None
    target: Target | None = None
    value: float | None = None
    text: str | None = None

    def params(self) -> dict[str, object]:
        given: dict[str, object] = {
            "session": self.session,
            "exercise": self.exercise,
            "target": self.target.describe() if self.target else None,
            "value": self.value,
            "text": self.text,
        }
        return {name: given[name] for name in FOLLOW_UP_CONDITIONS.get(self.kind).params}

    def describe(self) -> dict[str, object]:
        return {"kind": self.kind, **self.params()}


@dataclass(frozen=True)
class ConditionRead:
    """`met` is the first day the condition held since it was set, and a met one stays met;
    `value` is what met it and `to_go` what remains. `unmeasured` is why the engine cannot tell
    whether it is met."""

    met: datetime.date | None = None
    value: Mapping[str, object] | None = None
    to_go: Mapping[str, float] | None = None
    unmeasured: Unmeasured | None = None


@dataclass(frozen=True)
class NextStep:
    """An open follow-up with a condition, set on `set_on`."""

    id: str
    text: str
    condition: Condition
    set_on: datetime.date
    read: ConditionRead

    @property
    def met_from(self) -> datetime.date | None:
        """The day it became a met step: a target can be reached before the step waits for it."""
        return None if self.read.met is None else max(self.read.met, self.set_on)

    @property
    def athlete_tells(self) -> bool:
        """Whether only the athlete can say that it is met."""
        return self.read.met is None and self.read.unmeasured in ("athletes_word", "manual_rung")

    def describe(self) -> dict[str, object]:
        read = self.read
        return {
            "id": self.id,
            "text": self.text,
            "condition": self.condition.describe(),
            "set_on": self.set_on.isoformat(),
            "met": None if read.met is None else read.met.isoformat(),
            "value": None if read.value is None else dict(read.value),
            "to_go": None if read.to_go is None else dict(read.to_go),
            "unmeasured": read.unmeasured,
        }


def parse_condition(f: Fields) -> Condition:
    kind = required(f.term("kind", FOLLOW_UP_CONDITIONS, required=True))
    if kind == "ladder_finished":
        return f.done(
            Condition(
                kind,
                session=required(f.text("session", required=True)),
                exercise=required(f.text("exercise", required=True)),
            )
        )
    if kind == "target_reached":
        exercise = required(f.text("exercise", required=True))
        return f.done(
            Condition(
                kind,
                exercise=exercise,
                target=parse_target(required(f.table("target", required=True))),
            )
        )
    if kind in BODYWEIGHT_KINDS:
        value = required(f.number("value", required=True))
        if value <= 0:
            raise f.wrong("value", "above 0")
        return f.done(Condition(kind, value=value))
    return f.done(Condition(kind, text=required(f.text("text", required=True))))


def stored_condition(document: Mapping[str, object]) -> Condition:
    return parse_condition(Fields(document, "a stored condition"))
