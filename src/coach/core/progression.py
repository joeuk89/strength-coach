"""The hit test each scheme runs on its anchor (docs/spec/prescription.md, "The move, per
scheme"). It reads the version's authored groups, never a past plan."""

from collections.abc import Sequence
from dataclasses import dataclass

from coach.core.exposure import Exposure, ExposureSet
from coach.core.load import Load
from coach.core.load_order import LoadOrder
from coach.core.program.form import Line, Number, Reps

RPE_OVER = 2


@dataclass(frozen=True)
class Missed:
    """The first working set over the line: RPE two or more above the authored, or below the
    bottom of the range."""

    set_index: int
    reps: int
    range: tuple[int, int]
    logged_rpe: float | None
    authored_rpe: Number | None


@dataclass(frozen=True)
class Verdict:
    hit: bool
    missed: Missed | None = None
    incomplete: bool = False


HOLD = Verdict(hit=False)
INCOMPLETE = Verdict(hit=False, incomplete=True)


def judge(line: Line, anchor: Exposure, load: Load | None = None) -> Verdict:
    """`load` is the anchor load the line moves from; a working set logged lighter than it is
    not at the anchor load, so it reaches no target."""
    authored = [
        (group.reps, group.rpe) for group in line.working_groups() for _ in range(group.count)
    ]
    logged = anchor.working[: len(authored)]
    if line.scheme.name == "timed_load":
        return _timed_load(line, logged, load)
    # Fewer working sets logged than authored is not a hit and raises nothing.
    if len(logged) < len(authored) or any(s.reps is None for s in logged):
        return INCOMPLETE
    pairs = list(zip(authored, logged, strict=True))
    order = LoadOrder.of_line(line)
    at_load = all(_at_load(s, load, order) for s in logged)
    match line.scheme.name:
        case "double_progression":
            return _double_progression(pairs, at_load)
        case "linear":
            return Verdict(at_load and _all_reached(pairs))
        case "assistance_ladder":
            return _assistance_ladder(pairs, at_load)
        case _:
            return HOLD


def short(line: Line, anchor: Exposure) -> bool:
    """A working set logged below the top of its authored reps, whatever its RPE."""
    authored = [group.reps for group in line.working_groups() for _ in range(group.count)]
    return any(
        logged.reps is not None and logged.reps < _top(reps)
        for reps, logged in zip(authored, anchor.working, strict=False)
    )


def _timed_load(line: Line, logged: Sequence[ExposureSet], load: Load | None) -> Verdict:
    """Every authored set held for its seconds at the anchor load, and the highest stored effort
    at or under the target. No stored effort is not a hit: the template takes no RPE, so a set
    with none is unread, not on target."""
    authored = [group for group in line.working_groups() for _ in range(group.count)]
    if len(logged) < len(authored):
        return INCOMPLETE
    order = LoadOrder.of_line(line)
    held = all(
        s.duration_s is not None
        and s.duration_s >= (group.duration_s or 0)
        and _at_load(s, load, order)
        for s, group in zip(logged, authored, strict=True)
    )
    efforts = [s.rpe for s in logged if s.rpe is not None]
    target = authored[0].rpe if authored else None
    on_target = bool(efforts) and (target is None or max(efforts) <= target)
    return Verdict(held and on_target)


type Pair = tuple[tuple[Reps | None, Number | None], ExposureSet]


def _double_progression(pairs: list[Pair], at_load: bool) -> Verdict:
    for index, ((reps, rpe), logged) in enumerate(pairs, start=1):
        assert logged.reps is not None
        low, high = _range(reps)
        over = rpe is not None and logged.rpe is not None and logged.rpe >= rpe + RPE_OVER
        if over or logged.reps < low:
            return Verdict(False, Missed(index, logged.reps, (low, high), logged.rpe, rpe))
    return Verdict(at_load and _all_reached(pairs))


def _assistance_ladder(pairs: list[Pair], at_load: bool) -> Verdict:
    for index, ((reps, rpe), logged) in enumerate(pairs, start=1):
        assert logged.reps is not None
        if rpe is not None and logged.rpe is not None and logged.rpe >= rpe + RPE_OVER:
            return Verdict(False, Missed(index, logged.reps, _range(reps), logged.rpe, rpe))
    return Verdict(at_load and _all_reached(pairs))


def _all_reached(pairs: list[Pair]) -> bool:
    return all(_reached(logged, reps, rpe) for (reps, rpe), logged in pairs)


def _at_load(logged: ExposureSet, load: Load | None, order: LoadOrder) -> bool:
    if load is None:
        return True
    if logged.load is None:
        return False
    return not order.harder(load, logged.load.as_mode(load.mode))


def _reached(logged: ExposureSet, reps: Reps | None, rpe: Number | None) -> bool:
    """At the top of the authored reps at or under the authored RPE; a set with no RPE counts
    as on target."""
    on_target = rpe is None or logged.rpe is None or logged.rpe <= rpe
    return (logged.reps or 0) >= _top(reps) and on_target


def _range(reps: Reps | None) -> tuple[int, int]:
    if isinstance(reps, tuple):
        return reps
    top = _top(reps)
    return top, top


def _top(reps: Reps | None) -> int:
    if isinstance(reps, tuple):
        return reps[1]
    if isinstance(reps, str):
        return int(reps.rstrip("+"))
    return reps or 0
