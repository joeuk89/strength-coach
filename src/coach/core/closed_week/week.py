"""A closed week as one value: its kind, its planned sessions as they counted and the dose it
delivered (docs/spec/week.md)."""

import datetime
from collections.abc import Mapping
from dataclasses import dataclass, field

from coach.core.closed_week.kind import ORDINARY, WeekKind
from coach.core.closed_week.sessions import SessionOutcome


@dataclass(frozen=True)
class OffWeekDose:
    """The hard sets of each target that only a line off this rotation week would have filled, per
    muscle and per lift: the shortfall the schedule leaves, which no volume warning counts."""

    muscles: Mapping[str, float] = field(default_factory=dict[str, float])
    lifts: Mapping[str, int] = field(default_factory=dict[str, int])


@dataclass(frozen=True)
class ClosedWeek:
    monday: datetime.date
    kind: WeekKind
    sessions: tuple[SessionOutcome, ...] = ()
    dose: Mapping[str, float] = field(default_factory=dict[str, float])
    dose_target: int | None = None
    lift_dose: Mapping[str, int] = field(default_factory=dict[str, int])
    lift_dose_target: Mapping[str, int] = field(default_factory=dict[str, int])
    off: OffWeekDose = field(default_factory=OffWeekDose)

    @property
    def ordinary(self) -> bool:
        return self.kind in ORDINARY

    def under_target(self, muscle: str) -> bool:
        delivered = self.dose.get(muscle, 0) + self.off.muscles.get(muscle, 0)
        return delivered < (self.dose_target or 0)

    def lift_under_target(self, lift: str) -> bool:
        delivered = self.lift_dose.get(lift, 0) + self.off.lifts.get(lift, 0)
        return delivered < self.lift_dose_target[lift]

    @property
    def adherence_planned(self) -> int:
        return sum(1 for s in self.sessions if s.in_adherence)

    @property
    def adherence_trained(self) -> int:
        return sum(1 for s in self.sessions if s.in_adherence and s.trained)
