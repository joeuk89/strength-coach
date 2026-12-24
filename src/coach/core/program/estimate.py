"""The session time estimate `program adopt` reads (docs/spec/program.md, "Adopt")."""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction

from coach.core.program.form import Line, ProgramForm, Session

# The time one set takes before its rest, when it states no duration_s; an opinion.
SET_WORK_S = 40
# Opinion: fewer sessions than this say too little about how long the athlete takes.
MIN_CALIBRATING_SESSIONS = 3


@dataclass(frozen=True)
class SessionRatio:
    """How long the athlete's sessions take against the formula, and how many it rests on."""

    value: Fraction = Fraction(1)
    sessions: int = 0

    @property
    def calibrated(self) -> bool:
        return self.sessions >= MIN_CALIBRATING_SESSIONS

    @property
    def shown(self) -> float:
        return round(float(self.value), 2)


@dataclass(frozen=True)
class SessionEstimate:
    """Whole minutes, rounded up: with the athlete's ratio and by the formula alone."""

    minutes: int
    unadjusted: int


def work_s(duration_s: int | None) -> int:
    return duration_s or SET_WORK_S


def longest_estimate(
    form: ProgramForm, session: Session, ratio: SessionRatio
) -> SessionEstimate | None:
    """The estimate of the session's longest rotation week; None for a session with no lines or
    no minutes."""
    if session.minutes is None or not session.lines:
        return None
    seconds = max(_seconds(lines) for lines in form.lines_by_week(session))
    return SessionEstimate(math.ceil(seconds * ratio.value / 60), math.ceil(seconds / 60))


def set_times(session: Session) -> dict[str, list[list[int]]]:
    """Each line's set groups as count, work and rest seconds: all the formula reads of it."""
    return {
        line.exercise: [[group.count, work_s(group.duration_s), line.rest_s] for group in line.sets]
        for line in session.lines
    }


def _seconds(lines: Iterable[Line]) -> int:
    return sum(
        group.count * (work_s(group.duration_s) + line.rest_s)
        for line in lines
        for group in line.sets
    )
