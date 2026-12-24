"""e1RM (docs/spec/prescription.md, "The anchor exposure"): Epley on reps to failure."""

import datetime
from collections.abc import Iterable
from dataclasses import dataclass

from coach.core.exposure import Exposure, ExposureSet
from coach.core.load import Load, LoadMode
from coach.core.rack import Rack, round_to_rack

WINDOW_DAYS = 42
WINDOW_DAYS_RN = None
MAX_REPS_TO_FAILURE = 12
MAX_REPS_TO_FAILURE_RN = "rn:autoregulation.5"
LOAD_BEARING: frozenset[LoadMode] = frozenset({"total", "per_hand_x2", "single_implement"})
PRECISION = 2


@dataclass(frozen=True)
class E1rm:
    load: Load
    lower_bound: bool
    exposure: str


def reps_to_failure(reps: int, rpe: float | None) -> float:
    """With no RPE every rep counts as taken to failure, so the estimate is a lower bound."""
    return reps if rpe is None else reps + 10 - rpe


def point(exposure: Exposure, logged: ExposureSet) -> E1rm | None:
    """The set's e1RM when it qualifies."""
    found = set_e1rm(logged)
    return None if found is None else E1rm(found, logged.rpe is None, exposure.ref)


def set_e1rm(logged: ExposureSet) -> Load | None:
    """One set's e1RM, a lower bound with no RPE; none for a set the model cannot read."""
    if not _estimable(logged):
        return None
    assert logged.load is not None and logged.reps is not None
    to_failure = reps_to_failure(logged.reps, logged.rpe)
    if to_failure > MAX_REPS_TO_FAILURE:
        return None
    return Load(round(logged.load.amount * (1 + to_failure / 30), PRECISION), logged.load.mode)


def live_window(
    exposures: Iterable[Exposure], exercise_id: str, on: datetime.date
) -> list[Exposure]:
    """The exercise's exposures in the window before `on` that the live e1RM is read from."""
    start = on - datetime.timedelta(days=WINDOW_DAYS)
    return [e for e in exposures if e.exercise_id == exercise_id and start <= e.date < on]


def e1rm(exposures: Iterable[Exposure], exercise_id: str, on: datetime.date) -> E1rm | None:
    """The best qualifying point in the window before `on`, exercise-wide. A newer set too far
    from failure at or above a point's load invalidates that point."""
    window = live_window(exposures, exercise_id, on)
    points: list[tuple[datetime.date, E1rm, float]] = []
    too_easy: list[tuple[datetime.date, float]] = []
    for exposure in window:
        for logged in exposure.working:
            if not _estimable(logged):
                continue
            assert logged.load is not None
            found = point(exposure, logged)
            if found is None:
                too_easy.append((exposure.date, logged.load.amount))
            else:
                points.append((exposure.date, found, logged.load.amount))
    standing = [
        found
        for day, found, load in points
        if not any(later > day and heavier >= load for later, heavier in too_easy)
    ]
    return max(standing, key=lambda found: found.load.amount, default=None)


def load_for(e1rm: Load, reps: int, rpe: float, rack: Rack) -> Load:
    """The load the model gives for `reps` at `rpe`, rounded down to a rack row."""
    return round_to_rack(rack, model_load(e1rm, reps, rpe), "cut").load


def model_load(e1rm: Load, reps: int, rpe: float) -> Load:
    """The model's load for `reps` at `rpe`, before any rack."""
    return Load(round(e1rm.amount / (1 + reps_to_failure(reps, rpe) / 30), PRECISION), e1rm.mode)


def implied_rpe(e1rm: Load, load: Load, reps: int) -> float:
    """The RPE the model gives `reps` at `load`: the inverse of `model_load`."""
    to_failure = 30 * (e1rm.as_mode(load.mode).amount / load.amount - 1)
    return round(10 + reps - to_failure, PRECISION)


def most_reps_over_cap(exposure: Exposure) -> float | None:
    """The most reps to failure among the working sets the cap keeps out of the e1RM."""
    over = [
        to_failure
        for logged in exposure.working
        if _estimable(logged)
        and (to_failure := reps_to_failure(logged.reps or 0, logged.rpe)) > MAX_REPS_TO_FAILURE
    ]
    return max(over, default=None)


def _estimable(logged: ExposureSet) -> bool:
    return (
        logged.load is not None
        and logged.load.mode in LOAD_BEARING
        and logged.reps is not None
        and logged.reps > 0
    )
