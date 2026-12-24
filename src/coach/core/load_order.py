"""Which of two loads is the harder (docs/spec/prescription.md, "Band loads"). Under assistance a
smaller number is harder; a band assists on an `assistance_ladder` and resists on every other
scheme, so its load alone cannot say."""

from collections.abc import Iterable
from dataclasses import dataclass

from coach.core.load import Load, LoadMode
from coach.core.program.form import Line, ProgramForm


@dataclass(frozen=True)
class LoadOrder:
    band_assists: bool

    @classmethod
    def of_line(cls, line: Line) -> "LoadOrder":
        return cls(line.scheme.name == "assistance_ladder")

    @classmethod
    def of_lift(cls, form: ProgramForm | None, exercise_id: str) -> "LoadOrder":
        """For a read of the exercise off any one line: its band assists when a line of the
        version puts it on an `assistance_ladder`."""
        lines = (line for s in (form.sessions if form else ()) for line in s.lines)
        return cls(any(cls.of_line(e).band_assists for e in lines if e.exercise == exercise_id))

    def assists(self, mode: LoadMode) -> bool:
        return mode == "assisted" or (mode == "band" and self.band_assists)

    def hardness(self, load: Load) -> float:
        """Assistance counts as minus its amount, so a larger number is always harder."""
        return -load.amount if self.assists(load.mode) else load.amount

    def band_hardness(self, load: Load) -> float:
        """`hardness` for a band; any other load, an `assisted` one included, by its plain
        amount, as the check-in card's top set and the drift read take it."""
        return self.hardness(load) if load.mode == "band" else load.amount

    def harder(self, a: Load, b: Load) -> bool:
        """Whether `a` is a heavier dose than `b`."""
        return a.amount < b.amount if self.assists(a.mode) else a.amount > b.amount

    def easier(self, a: Load, b: Load) -> Load:
        """The lighter dose: under assistance, the one with more assistance."""
        return b if self.harder(a, b) else a

    def hardest(self, loads: Iterable[Load]) -> Load | None:
        return max(loads, key=self.hardness, default=None)


BAND_RESISTS = LoadOrder(band_assists=False)
