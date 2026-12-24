"""The open next steps, each read against the store: what the warning, `coach progress` and the
check-in card share (docs/spec/goals.md, "Next steps")."""

import datetime
from collections.abc import Mapping, Sequence
from functools import cached_property
from typing import cast

from coach.core.condition import Condition, ConditionRead, NextStep, stored_condition
from coach.core.config import Units
from coach.core.exposure import Exposure
from coach.core.flag import Flag
from coach.core.ledger_flags import followup_condition_met
from coach.core.load_order import LoadOrder
from coach.core.next_step import (
    AdoptedForm,
    LadderHistory,
    RungChoice,
    bodyweight_read,
    ladder_finished_read,
    target_read,
)
from coach.core.phase_trend import WeighIns
from coach.services.closed_weeks import WeekLog
from coach.services.history import read_history
from coach.services.projections import rung_naming
from coach.store import decisions, follow_ups, programs, readings
from coach.store.connection import Connection
from coach.store.rows import Row


def next_steps(
    conn: Connection,
    *,
    on: datetime.date,
    units: Units,
    bodyweight_units: Units,
    zone: datetime.tzinfo,
    log: WeekLog | None = None,
) -> tuple[NextStep, ...]:
    """Every open follow-up with a condition, in id order. `log` is the closed-week log already
    built for the same store, if any."""
    facts = _Facts(conn, units, bodyweight_units, zone, log)
    return tuple(
        _next_step(row, facts, on)
        for row in follow_ups.every(conn)
        if row["kind"] in ("kept", "deferred") and row["condition"]
    )


def met_warnings(steps: Sequence[NextStep]) -> tuple[Flag, ...]:
    raised = (followup_condition_met(step) for step in steps)
    return tuple(flag for flag in raised if flag is not None)


class _Facts:
    """The history the conditions read, each part loaded by the first that needs it."""

    def __init__(
        self,
        conn: Connection,
        units: Units,
        bodyweight_units: Units,
        zone: datetime.tzinfo,
        log: WeekLog | None,
    ) -> None:
        self.conn = conn
        self.units: Units = units
        self.bodyweight_units: Units = bodyweight_units
        self.zone = zone
        self.log = log

    @cached_property
    def exposures(self) -> tuple[Exposure, ...]:
        return read_history(self.conn, self.units, self.log).lifting

    @cached_property
    def weigh_ins(self) -> WeighIns:
        return {
            datetime.date.fromisoformat(str(r["date"])): float(str(r["kg"]))
            for r in readings.live(self.conn, "weigh_in")
        }

    @cached_property
    def ladders(self) -> LadderHistory:
        versions = reversed(programs.newest_first(self.conn))
        return LadderHistory(
            versions=[AdoptedForm(v.form, v.adopted_on) for v in versions],
            choices=[
                RungChoice(decision, ended)
                for decision, ended in decisions.every_dated(self.conn, "ladder_rung", self.zone)
            ],
            exposures=self.exposures,
            naming=rung_naming(self.conn, self.units),
        )

    def read(self, condition: Condition, since: datetime.date, on: datetime.date) -> ConditionRead:
        match condition.kind:
            case "ladder_finished":
                return ladder_finished_read(condition, self.ladders, since=since, on=on)
            case "target_reached":
                version = programs.latest(self.conn)
                return target_read(
                    condition,
                    [e for e in self.exposures if e.date <= on],
                    self.weigh_ins,
                    self.units,
                    LoadOrder.of_lift(version.form if version else None, str(condition.exercise)),
                )
            case "athletes_word":
                return ConditionRead(unmeasured="athletes_word")
            case _:
                return bodyweight_read(
                    condition, self.weigh_ins, self.bodyweight_units, since=since, on=on
                )


def _next_step(row: Row, facts: _Facts, on: datetime.date) -> NextStep:
    condition = stored_condition(cast(Mapping[str, object], row["condition"]))
    set_on = _set_on(cast(Sequence[Row], row["events"]))
    # A page reads as of the store's newest logged day, which a step can be set after.
    read = facts.read(condition, set_on, max(on, set_on))
    return NextStep(str(row["id"]), str(row["text"]), condition, set_on, read)


def _set_on(events: Sequence[Row]) -> datetime.date:
    """The date of the event that set the condition in force: a `kept` restating it sets nothing
    new, a deferral or a reopening does. `events` are oldest first."""
    current = events[-1]
    for event in reversed(events[:-1]):
        if (
            current["kind"] == "deferred"
            or event["kind"] not in ("kept", "deferred")
            or event["condition"] != current["condition"]
        ):
            break
        current = event
    return datetime.date.fromisoformat(str(current["date"]))
