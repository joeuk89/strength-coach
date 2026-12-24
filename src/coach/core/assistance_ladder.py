"""`assistance_ladder` (docs/spec/prescription.md, "The move, per scheme"): rungs of assisted
load, most assistance first; a full hit climbs one rung, the last rung holds and raises
`ladder_top`."""

import datetime
from collections.abc import Iterable, Sequence
from typing import cast

from coach.core.anchor import StartLoad, anchor
from coach.core.exposure import Exposure
from coach.core.flag import Flag, Scope, raise_flag
from coach.core.load import Load
from coach.core.load_order import LoadOrder
from coach.core.program.form import Line
from coach.core.progression import judge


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
    order = LoadOrder.of_line(line)
    logged = exposure.top_load(order)
    if logged is None or not order.assists(logged.mode):
        return None
    return Load(rung_of(logged.amount, rungs(line)), logged.mode)


def rungs_to_go(
    line: Line, exposures: Iterable[Exposure], *, scope: Scope, on: datetime.date
) -> int:
    """The rungs still to hit, the one the line's anchor exposure stands on included until it is
    hit; every rung from the start load's with no exposure to read."""
    ladder = rungs(line)
    found = anchor(
        exposures,
        exercise_id=line.exercise,
        session_id=str(scope.session_id),
        on=on,
        start_load=None,
    )
    if not isinstance(found, StartLoad):
        rung = logged_rung(line, found.exposure)
        if rung is not None:
            hit = judge(line, found.exposure, rung).hit
            return sum(1 for r in ladder if r <= rung.amount) - int(hit)
    start = ladder[0] if line.start_load is None else rung_of(line.start_load, ladder)
    return sum(1 for r in ladder if r <= start)


def top_met(
    line: Line, exposures: Iterable[Exposure], *, scope: Scope, on: datetime.date
) -> Flag | None:
    """`ladder_top` when the line's anchor exposure is a hit on the last rung."""
    if line.scheme.name != "assistance_ladder":
        return None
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
    if rung is None or next_rung(rung.amount, rungs(line)) is not None:
        return None
    if not judge(line, found.exposure, rung).hit:
        return None
    return raise_flag(
        "ladder_top",
        scope,
        {"rung": {"load": rung.amount, "load_mode": rung.mode}},
        f"the {rung.amount:g} {rung.mode} rung, the ladder's last, was hit on "
        f"{found.exposure.ref}; the version may hold it or move the line on",
    )
