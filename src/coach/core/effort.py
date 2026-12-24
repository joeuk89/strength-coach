"""A load-bearing line held at one load with no effort reading (docs/spec/prescription.md, "A
load held unread")."""

from collections.abc import Sequence

from coach.core.exposure import Exposure, line_top_load
from coach.core.planned_week import week_monday
from coach.core.program.form import Line

# Opinion: three weeks is long enough to say a load sits unnoticed, short of a Block.
WEEKS_UNREAD = 3


def held_unread(line: Line, history: Sequence[Exposure]) -> tuple[Exposure, ...]:
    """The newest run of `history` (newest first) at the newest one's top load with no RPE on
    any working set, oldest first, when it spans `WEEKS_UNREAD` weeks or more; empty otherwise."""
    load = line_top_load(line, history[0]) if history else None
    if load is None:
        return ()
    run: list[Exposure] = []
    for exposure in history:
        unread = all(s.rpe is None for s in exposure.working)
        if line_top_load(line, exposure) != load or not unread:
            break
        run.append(exposure)
    return tuple(reversed(run)) if weeks_spanned(run) >= WEEKS_UNREAD else ()


def weeks_spanned(run: Sequence[Exposure]) -> int:
    return len({week_monday(e.date) for e in run})
