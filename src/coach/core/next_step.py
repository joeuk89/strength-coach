"""Whether a next step's condition is met, when it first was and how far it has to go
(docs/spec/goals.md, "Next steps"). Every read is over the history up to `on`."""

import datetime
from collections.abc import Sequence
from dataclasses import dataclass

from coach.core import assistance_ladder
from coach.core.condition import Condition, ConditionRead
from coach.core.config import Units
from coach.core.draft_fields import required
from coach.core.exercise_ladder import LineRef, StandingRung, climb_offer, standing_rung
from coach.core.exposure import Exposure
from coach.core.flag import Flag, Scope
from coach.core.goal import Milestone, Target
from coach.core.load_order import LoadOrder
from coach.core.phase_trend import WEIGHT_PRECISION, WeighIns, fourteen_day_average
from coach.core.prescription import DecisionInForce, RungNaming
from coach.core.program.form import ExerciseLadder, Line, ProgramForm
from coach.core.progress import PRECISION, enough_weigh_ins, milestone_read
from coach.core.units import from_kg

_DAY = datetime.timedelta(days=1)


def target_read(
    condition: Condition,
    exposures: Sequence[Exposure],
    weigh_ins: WeighIns,
    units: Units,
    order: LoadOrder,
) -> ConditionRead:
    """As a milestone is read, so a target reached before the step was set is already met."""
    milestone = Milestone(required(condition.exercise), required(condition.target))
    read = milestone_read(milestone, exposures, weigh_ins, units, order)
    if read.reached is not None:
        return ConditionRead(met=read.reached, value=read.value)
    if read.computable:
        return ConditionRead(to_go=read.to_go)
    if milestone.target.kind == "bodyweight_multiple":
        return ConditionRead(unmeasured="not_enough_logged")
    return ConditionRead(to_go=_whole_load(milestone.target))


def _whole_load(target: Target) -> dict[str, float]:
    """A lift that gives nothing to measure has all of the target's load to go."""
    load = target.load if target.kind == "load_x_reps" else target.value
    return {"load": round(required(load), PRECISION)}


def bodyweight_read(
    condition: Condition,
    weigh_ins: WeighIns,
    units: Units,
    *,
    since: datetime.date,
    on: datetime.date,
) -> ConditionRead:
    """An average resting on one weigh-in is not read: a met condition stays met, so one odd
    reading would stand."""
    wanted = required(condition.value)
    below = condition.kind == "bodyweight_at_or_below"
    average: float | None = None
    for offset in range((on - since).days + 1):
        day = since + offset * _DAY
        average = _average(weigh_ins, day, units)
        if average is not None and (average <= wanted if below else average >= wanted):
            return ConditionRead(met=day, value={"bodyweight": average})
    if average is None:
        return ConditionRead(unmeasured="not_enough_logged")
    return ConditionRead(to_go={"bodyweight": round(abs(average - wanted), WEIGHT_PRECISION)})


def _average(weigh_ins: WeighIns, on: datetime.date, units: Units) -> float | None:
    kg = fourteen_day_average(weigh_ins, on)
    if kg is None or not enough_weigh_ins(weigh_ins, on):
        return None
    return round(from_kg(kg, units), WEIGHT_PRECISION)


@dataclass(frozen=True)
class AdoptedForm:
    form: ProgramForm
    adopted: datetime.date


@dataclass(frozen=True)
class RungChoice:
    """A `ladder_rung` Decision and the day it was superseded or retired."""

    decision: DecisionInForce
    ended: datetime.date | None


@dataclass(frozen=True)
class LadderHistory:
    """What a ladder's standing on any day rests on: every version, oldest first, every
    `ladder_rung` Decision and the exposures."""

    versions: Sequence[AdoptedForm]
    choices: Sequence[RungChoice]
    exposures: Sequence[Exposure]
    naming: RungNaming


def on_a_ladder(line: Line | None) -> bool:
    return line is not None and (line.ladder is not None or line.scheme.name == "assistance_ladder")


def ladder_finished_read(
    condition: Condition, history: LadderHistory, *, since: datetime.date, on: datetime.date
) -> ConditionRead:
    """A ladder finished on any day since `since`, under the version and rung of that day, so an
    amend that moves the line on leaves the step met."""
    ref = LineRef(required(condition.session), required(condition.exercise))
    line = _LadderLine(ref, history)
    finished = line.first_finished(since, on)
    met = None if finished is None else finished[0]
    value = None if finished is None else dict(finished[1].params)
    now = line.standing(on)
    if now is None:
        return ConditionRead(met=met, value=value, unmeasured="line_gone")
    if met is not None:
        return ConditionRead(met=met, value=value)
    return ConditionRead(
        to_go={"rungs": now.rungs_to_go()},
        unmeasured="manual_rung" if now.ends_on_a_manual_rung else None,
    )


class _LadderLine:
    def __init__(self, ref: LineRef, history: LadderHistory) -> None:
        self.ref = ref
        self.history = history
        lines = [v.form.line(ref.session_id, ref.exercise) for v in history.versions]
        named = {ref.exercise} | {
            rung.exercise for line in lines if line and line.ladder for rung in line.ladder.rungs
        }
        self.exposures = [e for e in history.exposures if e.exercise_id in named]
        self.choices = [
            c
            for c in history.choices
            if (c.decision.session_id, c.decision.exercise_id) == (ref.session_id, ref.exercise)
        ]

    def first_finished(
        self, since: datetime.date, on: datetime.date
    ) -> tuple[datetime.date, Flag] | None:
        for day in self._days(since, on):
            # The session that finished a ladder can share its day with the amend it earned.
            for known in (day,) if day == since else (day - _DAY, day):
                standing = self.standing(known, before=day + _DAY)
                flag = None if standing is None else standing.finished()
                if flag is not None:
                    return day, flag
        return None

    def _days(self, since: datetime.date, on: datetime.date) -> list[datetime.date]:
        """`since` and each later day something that moves the read happened."""
        moved = {
            *(e.date for e in self.exposures),
            *(v.adopted for v in self.history.versions),
            *(c.decision.on for c in self.choices if c.decision.on is not None),
            *(c.ended for c in self.choices if c.ended is not None),
        }
        return [since, *sorted(day for day in moved if since < day <= on)]

    def standing(
        self, known: datetime.date, *, before: datetime.date | None = None
    ) -> "_Standing | None":
        """The line as the version and Decisions of `known` leave it on the exposures before
        `before`; None where that version has it on no ladder."""
        version = next((v for v in reversed(self.history.versions) if v.adopted <= known), None)
        if version is None:
            return None
        line = version.form.line(self.ref.session_id, self.ref.exercise)
        if line is None or not on_a_ladder(line):
            return None
        chosen = [
            c.decision
            for c in self.choices
            if c.decision.on is not None
            and c.decision.on <= known
            and (c.ended is None or c.ended > known)
        ]
        rung = (
            None
            if line.ladder is None
            else standing_rung(chosen, line.ladder, line=self.ref, adopted=version.adopted)
        )
        return _Standing(self.ref, line, rung, self, before or known + _DAY)


@dataclass(frozen=True)
class _Standing:
    ref: LineRef
    line: Line
    rung: StandingRung | None
    within: _LadderLine
    before: datetime.date

    @property
    def scope(self) -> Scope:
        return Scope("line", session_id=self.ref.session_id, exercise_id=self.ref.exercise)

    @property
    def ends_on_a_manual_rung(self) -> bool:
        ladder = self.line.ladder
        return ladder is not None and bool(ladder.criterion(len(ladder.rungs)).manual)

    def finished(self) -> Flag | None:
        if self.line.ladder is None:
            return assistance_ladder.top_met(
                self.line, self.within.exposures, scope=self.scope, on=self.before
            )
        offer = self._offer(self.line.ladder)
        return offer if offer is not None and offer.code == "ladder_top" else None

    def rungs_to_go(self) -> int:
        """The rungs whose criterion is still to be met, the standing one included until it is."""
        if self.line.ladder is None:
            return assistance_ladder.rungs_to_go(
                self.line, self.within.exposures, scope=self.scope, on=self.before
            )
        left = len(self.line.ladder.rungs) - required(self.rung).index
        return left + int(self._offer(self.line.ladder) is None)

    def _offer(self, ladder: ExerciseLadder) -> Flag | None:
        return climb_offer(
            self.line,
            ladder,
            required(self.rung),
            self.within.exposures,
            scope=self.scope,
            on=self.before,
            naming=self.within.history.naming,
        )
