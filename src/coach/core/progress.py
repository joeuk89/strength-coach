"""The pieces of the block-boundary report that are arithmetic (docs/spec/goals.md, "`coach
progress`" and "Milestone")."""

import datetime
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from coach.core.cadence import BlockSpan
from coach.core.condition import NextStep
from coach.core.config import Units
from coach.core.e1rm import WINDOW_DAYS, live_window, point
from coach.core.exercise_ladder import LadderRead
from coach.core.exposure import Exposure, ExposureSet
from coach.core.flag import Flag
from coach.core.goal import Milestone
from coach.core.load import LoadMode
from coach.core.load_order import BAND_RESISTS, LoadOrder
from coach.core.phase_trend import AVERAGE_DAYS, WeighIns, fourteen_day_average
from coach.core.stall_steps import StallRead, StallStep
from coach.core.units import from_kg

# Two weigh-ins in the 14 days is the engine's opinion (goals.md, "Milestone").
WEIGH_INS_FOR_AN_AVERAGE = 2
PRECISION = 2
NOTHING_LATELY = f"nothing logged in {WINDOW_DAYS} days"
_DAY = datetime.timedelta(days=1)

type Measure = Callable[[Exposure], float | None]


@dataclass(frozen=True)
class NotComputable:
    """Why a milestone has no distance to go: a code, and the facts in words."""

    code: Literal["no_history", "no_e1rm", "not_enough_weigh_ins"]
    message: str


@dataclass(frozen=True)
class LastComputable:
    """What was left to go on the newest exposure it could be computed on."""

    to_go: dict[str, float]
    date: datetime.date


@dataclass(frozen=True)
class MilestoneRead:
    """`to_go` is what remains (load, reps, both or multiple) while unreached and computable;
    `value` is what reached it, in the same terms. `last` is a past figure, given only
    with a `reason`."""

    milestone: Milestone
    reached: datetime.date | None
    to_go: dict[str, float] | None = None
    value: dict[str, float] | None = None
    reason: NotComputable | None = None
    last: LastComputable | None = None

    @property
    def computable(self) -> bool:
        return self.reason is None


@dataclass(frozen=True)
class BestSet:
    date: datetime.date
    load: float | None
    reps: int
    load_mode: LoadMode | None


@dataclass(frozen=True)
class LiftLevel:
    """The all-time best set, and `now`, the best in the live e1RM's window."""

    best: BestSet | None
    now: BestSet | None
    below_best: bool


def milestone_read(
    milestone: Milestone,
    exposures: Iterable[Exposure],
    weigh_ins: WeighIns,
    units: Units,
    order: LoadOrder = BAND_RESISTS,
) -> MilestoneRead:
    """Reached by the first Exposure it counts that meets the target; never stored."""
    history = sorted(
        (e for e in exposures if e.exercise_id == milestone.exercise and _counts(milestone, e)),
        key=lambda e: e.date,
    )
    if not history:
        logged = f"no working set logged{_since(milestone)}"
        return MilestoneRead(milestone, None, reason=NotComputable("no_history", logged))
    target = milestone.target
    if target.kind == "load_x_reps":
        assert target.load is not None and target.reps is not None
        return _load_x_reps(milestone, history, target.load, target.reps, order)
    assert target.value is not None
    if target.kind == "e1rm":
        return _reached_by(milestone, history, target.value, best_e1rm, "load")
    return _bodyweight_multiple(milestone, history, target.value, weigh_ins, units)


def _counts(milestone: Milestone, exposure: Exposure) -> bool:
    if milestone.counts_from is None:
        return True
    return exposure.date >= milestone.counts_from and bool(exposure.working)


def _since(milestone: Milestone) -> str:
    return "" if milestone.counts_from is None else f" since {milestone.counts_from}"


def lift_level(
    exposures: Sequence[Exposure], exercise_id: str, order: LoadOrder, on: datetime.date
) -> LiftLevel:
    """The level as `on` ends."""
    best = _hardest(exposures, exercise_id, order)
    now = _hardest(live_window(exposures, exercise_id, on + _DAY), exercise_id, order)
    return LiftLevel(
        None if best is None else _as_best(*best),
        None if now is None else _as_best(*now),
        best is not None and now is not None and _rank(now[1], order) < _rank(best[1], order),
    )


def best_set(exposures: Iterable[Exposure], exercise_id: str, order: LoadOrder) -> BestSet | None:
    """The heaviest working set, then the most reps at it, first logged; under assistance, the
    least assistance."""
    found = _hardest(exposures, exercise_id, order)
    return None if found is None else _as_best(*found)


def _hardest(
    exposures: Iterable[Exposure], exercise_id: str, order: LoadOrder
) -> tuple[datetime.date, ExposureSet] | None:
    found = [
        (exposure.date, logged)
        for exposure in sorted(exposures, key=lambda e: e.date)
        if exposure.exercise_id == exercise_id
        for logged in exposure.working
        if logged.reps
    ]
    return max(found, key=lambda pair: _rank(pair[1], order), default=None)


def _rank(logged: ExposureSet, order: LoadOrder) -> tuple[float, int]:
    return _load(logged, order), logged.reps or 0


def _as_best(day: datetime.date, logged: ExposureSet) -> BestSet:
    load = logged.load
    return BestSet(
        day,
        None if load is None else load.amount,
        logged.reps or 0,
        None if load is None else load.mode,
    )


def best_e1rm(exposure: Exposure) -> float | None:
    points = [found.load.amount for s in exposure.working if (found := point(exposure, s))]
    return max(points, default=None)


def _load_x_reps(
    milestone: Milestone, history: Sequence[Exposure], load: float, reps: int, order: LoadOrder
) -> MilestoneRead:
    sets = [(e.date, s) for e in history for s in e.working if s.reps is not None]
    for day, logged in sets:
        if _load(logged, order) >= load and (logged.reps or 0) >= reps:
            lifted = 0 if logged.load is None else logged.load.amount
            met_by = {"load": round(lifted, PRECISION), "reps": logged.reps or 0}
            return MilestoneRead(milestone, day, value=met_by)
    at_load = [s.reps or 0 for _, s in sets if _load(s, order) >= load]
    if at_load:
        return MilestoneRead(milestone, None, {"reps": reps - max(at_load)})
    at_reps = [_load(s, order) for _, s in sets if (s.reps or 0) >= reps]
    if at_reps:
        return MilestoneRead(milestone, None, {"load": _load_to_go(load, max(at_reps))})
    hardest = _hardest(history, milestone.exercise, order)
    if hardest is None:
        none = f"no working set with reps logged{_since(milestone)}"
        return MilestoneRead(milestone, None, reason=NotComputable("no_history", none))
    best_load, best_reps = _rank(hardest[1], order)
    return MilestoneRead(
        milestone, None, {"load": _load_to_go(load, best_load), "reps": reps - best_reps}
    )


def _load_to_go(target: float, lifted: float) -> float:
    """At least the smallest figure shown, because 0 to go reads as reached."""
    return max(round(target - lifted, PRECISION), 10**-PRECISION)


def _reached_by(
    milestone: Milestone,
    history: Sequence[Exposure],
    target: float,
    measure: Measure,
    unit: str,
) -> MilestoneRead:
    measured = [(e.date, m) for e in history if (m := measure(e)) is not None]
    reached = next(((day, m) for day, m in measured if m >= target), None)
    if reached is not None:
        day, met_by = reached
        return MilestoneRead(milestone, day, value={unit: round(met_by, PRECISION)})
    if not measured:
        none = (
            "no logged working set gives an e1RM"
            if milestone.counts_from is None
            else f"no working set logged{_since(milestone)} gives an e1RM"
        )
        return MilestoneRead(milestone, None, reason=NotComputable("no_e1rm", none))
    best = max(m for _, m in measured)
    return MilestoneRead(milestone, None, {unit: round(target - best, PRECISION)})


def _bodyweight_multiple(
    milestone: Milestone,
    history: Sequence[Exposure],
    target: float,
    weigh_ins: WeighIns,
    units: Units,
) -> MilestoneRead:
    def multiple(exposure: Exposure) -> float | None:
        e1rm = best_e1rm(exposure)
        if e1rm is None or not enough_weigh_ins(weigh_ins, exposure.date):
            return None
        average = fourteen_day_average(weigh_ins, exposure.date)
        assert average is not None
        return round(e1rm / from_kg(average, units), PRECISION)

    read = _reached_by(milestone, history, target, multiple, "multiple")
    reason = None if read.reached else _no_multiple(history[-1], weigh_ins)
    if reason is None:
        return read
    last = None
    if read.to_go is not None:
        newest = max(e.date for e in history if multiple(e) is not None)
        last = LastComputable(read.to_go, newest)
    return MilestoneRead(milestone, None, reason=reason, last=last)


def _no_multiple(latest: Exposure, weigh_ins: WeighIns) -> NotComputable | None:
    if best_e1rm(latest) is None:
        return NotComputable("no_e1rm", f"no working set on {latest.date} gives an e1RM")
    if enough_weigh_ins(weigh_ins, latest.date):
        return None
    count = _weigh_ins_averaged(weigh_ins, latest.date)
    return NotComputable(
        "not_enough_weigh_ins",
        f"{count} weigh-in{'' if count == 1 else 's'} in the {AVERAGE_DAYS} days to "
        f"{latest.date}; two are needed",
    )


def enough_weigh_ins(weigh_ins: WeighIns, on: datetime.date) -> bool:
    """Whether the 14-day average on `on` rests on more than one weigh-in."""
    return _weigh_ins_averaged(weigh_ins, on) >= WEIGH_INS_FOR_AN_AVERAGE


def _weigh_ins_averaged(weigh_ins: WeighIns, on: datetime.date) -> int:
    start = on - datetime.timedelta(days=AVERAGE_DAYS - 1)
    return sum(1 for day in weigh_ins if start <= day <= on)


def _load(logged: ExposureSet, order: LoadOrder) -> float:
    """An unloaded bodyweight set counts as load 0, an assisted one as minus its assistance."""
    return 0 if logged.load is None else order.hardness(logged.load)


@dataclass(frozen=True)
class LiftProgress:
    """`e1rm_by_block` is the e1RM at the end of each of the last three closed Blocks, oldest
    first; the changes run over the closed Block and over those three."""

    exercise_id: str
    scheme: str | None
    e1rm_now: float | None
    e1rm_by_block: tuple[tuple[str, float | None], ...]
    change_over_block: float | None
    change_over_three: float | None
    best: BestSet | None
    stall_streak: int
    resets: int
    signal: str | None
    stall: StallRead | None = None


@dataclass(frozen=True)
class DoseWeek:
    """Hard sets delivered: fractional per muscle, whole per priority lift."""

    monday: datetime.date
    kind: str
    muscles: Mapping[str, float]
    lifts: Mapping[str, int]


@dataclass(frozen=True)
class AdherenceRead:
    """Core sessions over the closed Block's ordinary weeks, optional sessions trained, and the
    misses by tag inside it."""

    core_planned: int
    core_trained: int
    optional_trained: int
    misses: Mapping[str, int]


@dataclass(frozen=True)
class PhaseRead:
    kind: str
    target_rate: float
    observed_rate: float | None
    until: Mapping[str, object]
    met: bool


@dataclass(frozen=True)
class GoalRead:
    kind: str
    adopted: str
    why: str


@dataclass(frozen=True)
class LineHistory:
    exercise_id: str
    session_id: str
    exposures: tuple[tuple[datetime.date, tuple[tuple[float | None, int | None], ...]], ...]


@dataclass(frozen=True)
class Progress:
    """`stall_steps` is every one taken, whatever became of its lift or its stall.
    `milestone_levels` holds the level of each milestone's exercise, by its id."""

    block: BlockSpan | None
    lifts: tuple[LiftProgress, ...] = ()
    stall_steps: tuple[StallStep, ...] = ()
    milestones: tuple[MilestoneRead, ...] = ()
    milestone_levels: Mapping[str, LiftLevel] = field(default_factory=dict[str, LiftLevel])
    next_steps: tuple[NextStep, ...] = ()
    ladders: tuple[LadderRead, ...] = ()
    dose: tuple[DoseWeek, ...] = ()
    dose_target: Mapping[str, int] = field(default_factory=dict[str, int])
    adherence: AdherenceRead | None = None
    phase: PhaseRead | None = None
    goal: GoalRead | None = None
    history: tuple[LineHistory, ...] = ()
    signals: tuple[Flag, ...] = ()

    def in_open_stall(self, step: StallStep) -> bool:
        return any(step in lift.stall.taken for lift in self.lifts if lift.stall is not None)
