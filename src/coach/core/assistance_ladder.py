"""`assistance_ladder` (docs/spec/prescription.md, "The move, per scheme"): rungs of assisted
load, most assistance first; a full hit climbs one rung, the last rung holds and raises
`ladder_top`."""

import datetime
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import cast

from coach.core.anchor import StartLoad, anchor
from coach.core.cut import rungs_back
from coach.core.exposure import Exposure, line_top_load, line_top_sets
from coach.core.flag import Flag, Scope, raise_flag
from coach.core.load import Load
from coach.core.load_order import LoadOrder
from coach.core.program.form import Line, Number
from coach.core.progression import judge
from coach.core.scheme_params import number


def rungs(line: Line) -> tuple[float, ...]:
    authored = cast(Sequence[float], line.scheme.params.get("rungs", ()))
    return tuple(sorted((float(r) for r in authored), reverse=True))


def rung_of(load: float, ladder: Sequence[float]) -> float:
    """The rung a logged load stands on: the nearest at or above it, so never less assistance
    than was logged."""
    at_or_above = [rung for rung in ladder if rung >= load]
    return min(at_or_above) if at_or_above else ladder[0]


def next_rung(rung: float, ladder: Sequence[float]) -> float | None:
    lighter = [r for r in ladder if r < rung]
    return max(lighter) if lighter else None


def logged_rung(line: Line, exposure: Exposure) -> Load | None:
    """The rung the exposure's top working load stands on; None where it logged no assistance."""
    logged = line_top_load(line, exposure)
    if logged is None or not LoadOrder.of_line(line).assists(logged.mode):
        return None
    return Load(rung_of(logged.amount, rungs(line)), logged.mode)


@dataclass(frozen=True)
class LoggedEffort:
    """The highest RPE an exposure's top group logged, and the rung of `ladder` it was logged on."""

    rpe: float
    rung: Load
    ladder: tuple[float, ...]

    @property
    def rungs_available(self) -> int:
        return self.ladder.index(self.rung.amount)

    def rungs_owed(self, cap: Number) -> int:
        """One rung back per RPE point over the cap, rounded up."""
        return max(0, math.ceil(self.rpe - cap))

    def eased(self, cap: Number) -> Load:
        return rungs_back(self.ladder, self.rung, self.rungs_owed(cap))


def logged_effort(line: Line, exposure: Exposure) -> LoggedEffort | None:
    """None off an `assistance_ladder`, or where no top set logged both an RPE and assistance. Of
    two sets at the highest RPE, the easier rung's counts."""
    if line.scheme.name != "assistance_ladder":
        return None
    order = LoadOrder.of_line(line)
    ladder = rungs(line)
    efforts = [
        LoggedEffort(s.rpe, Load(rung_of(s.load.amount, ladder), s.load.mode), ladder)
        for s in line_top_sets(line, exposure)
        if s.rpe is not None and s.load is not None and order.assists(s.load.mode)
    ]
    return max(efforts, key=lambda e: (e.rpe, e.rung.amount), default=None)


def rungs_to_go(
    line: Line, exposures: Iterable[Exposure], *, scope: Scope, on: datetime.date
) -> int:
    """The rungs still to hit, the one the line's anchor exposure stands on included until it is
    hit; every rung from the start load's with no exposure to read."""
    ladder = rungs(line)
    standing = _anchor_rung(line, exposures, scope=scope, on=on)
    if standing is not None:
        exposure, rung = standing
        hit = judge(line, exposure, rung).hit
        return sum(1 for r in ladder if r <= rung.amount) - int(hit)
    start = ladder[0] if line.start_load is None else rung_of(line.start_load, ladder)
    return sum(1 for r in ladder if r <= start)


def _anchor_rung(
    line: Line, exposures: Iterable[Exposure], *, scope: Scope, on: datetime.date
) -> tuple[Exposure, Load] | None:
    """The line's anchor exposure and the rung it stands on; None with no exposure to read."""
    found = anchor(
        exposures,
        exercise_id=line.exercise,
        session_id=str(scope.session_id),
        on=on,
        start_load=None,
    )
    if isinstance(found, StartLoad):
        return None
    rung = logged_rung(line, found.exposure)
    return None if rung is None else (found.exposure, rung)


def back_off_load(top: Load, line: Line) -> Load:
    """`back_off_rungs` easier than the top, stopping at the first rung and never harder than a
    top that is itself easier than the ladder."""
    back = rungs_back(rungs(line), top, int(number(line.scheme, "back_off_rungs")))
    return LoadOrder.of_line(line).easier(back, top)


def top_met(
    line: Line, exposures: Iterable[Exposure], *, scope: Scope, on: datetime.date
) -> Flag | None:
    """`ladder_top` when the line's anchor exposure is a hit on the last rung."""
    if line.scheme.name != "assistance_ladder":
        return None
    standing = _anchor_rung(line, exposures, scope=scope, on=on)
    if standing is None:
        return None
    exposure, rung = standing
    if next_rung(rung.amount, rungs(line)) is not None or not judge(line, exposure, rung).hit:
        return None
    return raise_flag(
        "ladder_top",
        scope,
        {"rung": {"load": rung.amount, "load_mode": rung.mode}},
        f"the {rung.amount:g} {rung.mode} rung, the ladder's last, was hit on "
        f"{exposure.ref}; the version may hold it or move the line on",
    )
