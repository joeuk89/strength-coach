"""A line too heavy (docs/spec/prescription.md, "A line too heavy"): a `top_backoff` top set short
of its authored reps, or far over its authored RPE. The warning suggests one lower load; the line
holds the logged load and goes no higher until the session completes it cleanly."""

import datetime
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from coach.core.anchor import SAME_SESSION_WINDOW_DAYS
from coach.core.ceilings import under_safety_ceiling
from coach.core.closed_week.against import ROUNDING
from coach.core.e1rm import PRECISION, model_load, set_e1rm
from coach.core.exposure import Exposure, ExposureSet
from coach.core.flag import Flag, Scope, raise_flag
from coach.core.line_history import newest_first, ordinary
from coach.core.load import Load, LoadMode
from coach.core.program.form import RACK_MODES, Line, Number
from coach.core.rack import Rack, next_row_down, next_row_up, round_to_rack
from coach.core.rpe_gap import RPE_GAP

SCHEME = "top_backoff"
RPE_OF_A_MISS = 10


@dataclass(frozen=True)
class TopTarget:
    reps: int
    rpe: float

    @classmethod
    def of_line(cls, line: Line) -> "TopTarget | None":
        """The authored top set; none on a line of another scheme."""
        if line.scheme.name != SCHEME:
            return None
        group = line.working_groups()[0]
        assert isinstance(group.reps, int) and group.rpe is not None
        return cls(group.reps, float(group.rpe))


@dataclass(frozen=True)
class TopSet:
    """The logged top set beside the authored one."""

    logged: ExposureSet
    load: Load
    reps: int
    target: TopTarget

    @property
    def short(self) -> bool:
        return self.reps < self.target.reps

    @property
    def read(self) -> ExposureSet:
        """The set with the RPE it is judged and modelled at: a miss with none is a 10."""
        missed_unrated = self.logged.rpe is None and self.short
        return replace(self.logged, rpe=RPE_OF_A_MISS) if missed_unrated else self.logged

    @property
    def rpe_gap(self) -> float | None:
        rpe = self.read.rpe
        return None if rpe is None else round(rpe - self.target.rpe, PRECISION)

    @property
    def too_heavy(self) -> bool:
        gap = self.rpe_gap
        return self.short or (gap is not None and gap >= RPE_GAP - ROUNDING)


def top_set(line: Line, sets: Iterable[ExposureSet]) -> TopSet | None:
    """The first of the heaviest working sets, on a rack-mode `top_backoff` line; none where every
    set was logged at 0, a logging gap."""
    target = TopTarget.of_line(line)
    if target is None:
        return None
    tops = [
        TopSet(s, s.load, s.reps, target)
        for s in sets
        if s.load is not None
        and s.load.amount > 0
        and s.load.mode in RACK_MODES
        and s.reps is not None
    ]
    return max(tops, key=lambda top: top.load.amount, default=None)


@dataclass(frozen=True)
class UnprovenTop:
    """The newest too-heavy top set the session has not since completed cleanly. `load` is its
    load on the rack; `clean` the heaviest top completed cleanly since, always lighter."""

    exposure: Exposure
    top: TopSet
    load: Load
    clean: Load | None

    def limit(self, anchor_top: Load, rack: Rack) -> Load:
        """The most the scheme may prescribe: one row over what the session did since, and never
        over the unproven load."""
        if self.clean is None:
            return self.load
        done = max(self.clean, anchor_top, key=lambda load: load.amount)
        return min(self.load, next_row_up(rack, done).load, key=lambda load: load.amount)


def unproven_top(
    line: Line,
    exposures: Iterable[Exposure],
    *,
    session_id: str,
    on: datetime.date,
    rack: Rack | None,
    mode: LoadMode,
) -> UnprovenTop | None:
    if line.scheme.name != SCHEME or rack is None or mode not in RACK_MODES:
        return None
    since = on - datetime.timedelta(days=SAME_SESSION_WINDOW_DAYS)
    clean: Load | None = None
    for exposure in _history(exposures, line.exercise, session_id, since, on):
        top = top_set(line, exposure.working)
        if top is None:
            continue
        load = round_to_rack(rack, top.load.as_mode(mode), "hold").load
        if clean is not None and load.amount <= clean.amount:
            continue
        if top.too_heavy:
            return UnprovenTop(exposure, top, load, clean)
        clean = load
    return None


def _history(
    exposures: Iterable[Exposure],
    exercise_id: str,
    session_id: str,
    since: datetime.date,
    on: datetime.date,
) -> Sequence[Exposure]:
    return ordinary(
        newest_first(
            e
            for e in exposures
            if (e.exercise_id, e.session_id) == (exercise_id, session_id) and since <= e.date < on
        )
    )


def too_heavy(
    unproven: UnprovenTop,
    anchor: Exposure,
    prescribed: Load,
    *,
    rack: Rack,
    safety_ceiling: Number | None,
    scope: Scope,
) -> Flag | None:
    """None once the session has done a lighter top cleanly, or where a return week since has
    already brought the line to the suggested load."""
    if unproven.clean is not None:
        return None
    suggested = under_safety_ceiling(_suggested(unproven, rack), safety_ceiling, rack)
    if anchor != unproven.exposure and prescribed.amount <= suggested.amount:
        return None
    top, target = unproven.top, unproven.top.target
    logged = top.load.as_mode(unproven.load.mode).amount
    params: dict[str, object] = {
        "exposure": unproven.exposure.ref,
        "logged_set": {
            "load": round(logged, PRECISION),
            "reps": top.reps,
            "rpe": top.logged.rpe,
        },
        "authored_reps": target.reps,
        "authored_rpe": target.rpe,
        "rpe_gap": top.rpe_gap,
        "suggested_load": suggested.amount,
    }
    effort = "no RPE" if top.logged.rpe is None else f"RPE {top.logged.rpe:g}"
    message = (
        f"the top set on {unproven.exposure.date.isoformat()} logged {top.reps} reps at "
        f"{logged:g}, {effort}, against {target.reps} at RPE {target.rpe:g}: "
        f"suggested {suggested.amount:g}"
    )
    return raise_flag("load_too_heavy", scope, params, message)


def _suggested(unproven: UnprovenTop, rack: Rack) -> Load:
    """The set's own e1RM for the authored dose, rounded down, at least a row under its load
    where there is one."""
    lower = next_row_down(rack, unproven.load) or unproven.load
    e1rm = set_e1rm(unproven.top.read)
    if e1rm is None:
        return lower
    target = unproven.top.target
    model = model_load(e1rm.as_mode(lower.mode), target.reps, target.rpe)
    return min(lower, round_to_rack(rack, model, "cut").load, key=lambda load: load.amount)
