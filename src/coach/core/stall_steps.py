"""What a stalled priority lift is given, one step at a time (docs/spec/goals.md, "Stall
steps")."""

import datetime
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from coach.core.planned_week import DAYS_IN_WEEK, week_monday
from coach.core.registries.ledger import STALL_STEPS
from coach.core.stall import Stall

WEEKS_PER_STEP = 3
_DAY = datetime.timedelta(days=1)

type StallState = Literal["flat", "falling", "holding"]


@dataclass(frozen=True)
class StallStep:
    """A `stall_step` Decision, dated by the day it was recorded on."""

    id: str
    exercise_id: str
    step: str
    on: datetime.date
    because: str
    text: str


@dataclass(frozen=True)
class NextStallStep:
    step: str
    due_from: datetime.date
    due: bool

    def describe(self) -> dict[str, object]:
        return {"step": self.step, "from": self.due_from.isoformat(), "due": self.due}


@dataclass(frozen=True)
class StallRead:
    """An open stall with the steps taken in it, oldest first. `next` is None on a lift holding in
    a deficit and once the last step is taken."""

    stall: Stall
    state: StallState
    taken: tuple[StallStep, ...]
    next: NextStallStep | None

    def describe(self) -> dict[str, object]:
        return {
            "opened": self.stall.opened.isoformat(),
            "state": self.state,
            "steps": [{"step": s.step, "date": s.on.isoformat()} for s in self.taken],
            "next": None if self.next is None else self.next.describe(),
        }


def stall_read(
    stall: Stall,
    steps: Sequence[StallStep],
    *,
    on: datetime.date,
    deficit: bool,
    ordinary: Callable[[datetime.date], bool],
) -> StallRead:
    """`steps` are the lift's, oldest first. `ordinary` says whether the week of a Monday is
    one."""
    taken = tuple(s for s in steps if s.on >= stall.unbeaten_since)
    state: StallState = "falling" if stall.falling else "holding" if deficit else "flat"
    return StallRead(
        stall, state, taken, None if state == "holding" else _next(stall, taken, on, ordinary)
    )


def _next(
    stall: Stall,
    taken: Sequence[StallStep],
    on: datetime.date,
    ordinary: Callable[[datetime.date], bool],
) -> NextStallStep | None:
    order = STALL_STEPS.names()
    if not taken:
        return NextStallStep(order[0], stall.opened, due=stall.opened <= on)
    newest = taken[-1]
    left = order[order.index(newest.step) + 1 :]
    if not left:
        return None
    due_from = _given_its_weeks(newest.on, on, ordinary)
    return NextStallStep(left[0], due_from, due=due_from <= on)


def _given_its_weeks(
    taken_on: datetime.date, on: datetime.date, ordinary: Callable[[datetime.date], bool]
) -> datetime.date:
    """The day three weeks' worth of days in ordinary weeks have passed. A week after `on`'s
    counts as ordinary."""
    day, left = taken_on, WEEKS_PER_STEP * DAYS_IN_WEEK
    while left:
        day += _DAY
        monday = week_monday(day)
        if monday > on or ordinary(monday):
            left -= 1
    return day
