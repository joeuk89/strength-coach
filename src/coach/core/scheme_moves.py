"""Step 1 of the pipeline: each scheme's move from the anchor exposure, or its opening position
with no exposure anywhere (docs/spec/prescription.md, "The move, per scheme" and "Stalls")."""

import datetime
from dataclasses import dataclass, replace

from coach.core.anchor import StartLoad, anchor_load
from coach.core.assistance_ladder import logged_rung, next_rung, rungs
from coach.core.bounds import Proposal
from coach.core.carried_e1rm import E1rmRead
from coach.core.e1rm import PRECISION, WINDOW_DAYS, E1rm
from coach.core.effort import held_unread, weeks_spanned
from coach.core.exercise_ladder import StandingRung
from coach.core.exposure import Exposure, line_top_load
from coach.core.flag import Flag, Scope, raise_flag
from coach.core.line_history import (
    line_history,
    loads_on_grid,
    ordinary,
    since_redesign,
    top_on_grid,
)
from coach.core.linear import misses_at, misses_before_reset, reset_load
from coach.core.load import Load, LoadMode
from coach.core.load_order import LoadOrder
from coach.core.prescription import PrescribeRequest, Step
from coach.core.program.form import LOAD_BEARING_MODES, Line, SetGroup
from coach.core.progression import Verdict, judge
from coach.core.rack import Rack, Rounding, next_row_up
from coach.core.stall import judged, stall_streak
from coach.core.too_heavy import UnprovenTop
from coach.core.top_backoff import top_set
from coach.core.wave_531 import (
    REP_OUTS,
    TrainingMax,
    find_training_max,
    rep_out,
    rep_out_target,
    rep_outs_due,
    wave_index,
    wave_of,
    wave_targets,
)


@dataclass(frozen=True)
class SchemeInput:
    """`line` is the version's, which the hit test reads; `sets` are the week's. `standing` is a
    ladder's standing rung, which says which exposures count toward a stall. `unproven` is the
    top set the session failed and has not since completed."""

    request: PrescribeRequest
    line: Line
    sets: tuple[SetGroup, ...]
    mode: LoadMode
    rack: Rack | None
    scope: Scope
    e1rm: E1rmRead
    standing: StandingRung | None = None
    unproven: UnprovenTop | None = None

    @property
    def loaded(self) -> bool:
        return self.mode in LOAD_BEARING_MODES

    @property
    def on(self) -> datetime.date:
        return self.request.planned.date


@dataclass(frozen=True)
class Move:
    """The proposal `bound()` takes, the rounding it asks for, the line's sets as the scheme
    shapes them, the change where the scheme names one, and the e1RM that moved the load,
    which the line's change names whatever the later steps do."""

    proposal: Proposal
    rounding: Rounding
    sets: tuple[SetGroup, ...]
    change: str | None = None
    e1rm_source: str | None = None


@dataclass
class SchemeMoves:
    """`steps` and `flags` are the line's, appended to in pipeline order."""

    given: SchemeInput
    steps: list[Step]
    flags: list[Flag]

    @property
    def line(self) -> Line:
        return self.given.line

    @property
    def order(self) -> LoadOrder:
        return LoadOrder.of_line(self.line)

    @property
    def rung_mode(self) -> LoadMode:
        return "band" if self.given.mode == "band" else "assisted"

    def anchor_top(self, exposure: Exposure) -> Load | None:
        """The anchor's top working load on the grid the scheme moves over."""
        if not self.given.loaded:
            return None
        if self.line.scheme.name == "assistance_ladder":
            return self._rung(exposure)
        rack = self.given.rack
        if rack is None:
            top = exposure.top_load(self.order)
            return None if top is None else top.as_mode(self.given.mode)
        load, offgrid = anchor_load(
            exposure,
            rack,
            session_id=self.given.request.planned.session_id,
            monday=self.given.scope.monday,
            mode=self.given.mode,
        )
        if offgrid is not None:
            self.flags.append(offgrid)
        return load

    def opening(self, found: StartLoad) -> Move:
        """No exposure anywhere: the start load at the scheme's opening position."""
        ladder = rungs(self.line) if self.line.scheme.name == "assistance_ladder" else ()
        if ladder:
            first = Load(ladder[0], self.rung_mode)
            self.steps.append(Step("scheme", None, first.amount, "first_rung"))
            return self._held(first)
        if self.line.scheme.name == "wave_531":
            return self._wave(None)
        return self._held(self._start_load(found))

    def stall(self, exposure: Exposure) -> None:
        if not judged(self.given.request.planned.kind):
            return
        history = since_redesign(
            ordinary(line_history(self.given.request.exposures, exposure, on=self.given.on)),
            self.given.request.redesigned,
        )
        standing = self.given.standing
        streak = stall_streak(self.line, history if standing is None else standing.counted(history))
        if streak:
            self._raise(
                "stall_streak",
                {"streak": len(streak), "exposures": [e.ref for e in streak]},
                f"{len(streak)} exposures in a row with no gain on the "
                f"{self.line.scheme.name} metric",
            )

    def unread(self, exposure: Exposure) -> None:
        """A load-bearing line held `WEEKS_UNREAD` weeks with no effort reading is flagged."""
        if not self.given.loaded:
            return
        history = ordinary(line_history(self.given.request.exposures, exposure, on=self.given.on))
        run = held_unread(self.line, history)
        top = line_top_load(self.line, run[-1]) if run else None
        if top is None:
            return
        weeks = weeks_spanned(run)
        load = top.as_mode(self.given.mode).amount
        self._raise(
            "held_without_effort",
            {"weeks": weeks, "load": load, "exposures": [e.ref for e in run]},
            f"held at {load:g} for {weeks} weeks with no effort reading",
        )

    def held(self, exposure: Exposure, before: Load | None) -> Move:
        """A `hold` override: the anchor's dose repeated with no scheme step."""
        if self.line.scheme.name == "wave_531":
            repeated = self._wave_repeated(exposure)
            if repeated is not None:
                return repeated
        return self._held(before)

    def move(self, exposure: Exposure, before: Load | None) -> Move:
        if self.line.scheme.name == "assistance_ladder":
            return self._climb(exposure, before)
        if self.line.scheme.name == "top_backoff":
            return self._top(exposure, before)
        if self.line.scheme.name == "wave_531":
            return self._wave(exposure)
        verdict = self._judge(exposure, before)
        rack = self.given.rack
        if verdict.hit and before is not None and rack is not None:
            moved = next_row_up(rack, before)
            cause = "hit" if moved.cause == "row" else "rack_top"
            self.steps.append(Step("scheme", before.amount, moved.load.amount, cause))
            return Move(moved.load, "step_up" if moved.load != before else "hold", self.given.sets)
        if self.line.scheme.name == "linear" and before is not None and not verdict.incomplete:
            reset = self._reset(exposure, before)
            if reset is not None:
                return reset
        return self._held(before)

    def _rung(self, exposure: Exposure) -> Load | None:
        logged = line_top_load(self.line, exposure)
        rung = logged_rung(self.line, exposure)
        if logged is not None and rung is not None and rung != logged:
            self._raise(
                "offgrid_anchor_ignored",
                {
                    "exposure": exposure.ref,
                    "logged_load": logged.amount,
                    "anchor_used": rung.amount,
                },
                f"the logged {logged.amount:g} is not a rung; the anchor uses {rung.amount:g}",
            )
        return rung

    def _climb(self, exposure: Exposure, rung: Load | None) -> Move:
        if rung is None or not self._judge(exposure, rung).hit:
            return self._held(rung)
        up = next_rung(rung.amount, rungs(self.line))
        if up is None:
            self.steps.append(Step("scheme", rung.amount, rung.amount, "rack_top"))
            return self._held(rung)
        self.steps.append(Step("scheme", rung.amount, up, "hit"))
        return Move(Load(up, rung.mode), "step_up", self.given.sets)

    def _top(self, exposure: Exposure, before: Load | None) -> Move:
        found = self.given.e1rm.best
        if found is None:
            self._raise(
                "no_e1rm",
                {"exercise_id": self.line.exercise, "scheme": self.line.scheme.name},
                f"no e1RM for {self.line.exercise} in the window, so the top set holds",
            )
            return self._held(before)
        unproven, rack = self.given.unproven, self.given.rack
        if before is None or (unproven is not None and unproven.exposure == exposure):
            return self._held(before)
        floor = self._heaviest_top(exposure, before)
        e1rm_load = found.load.as_mode(self.given.mode)
        top = top_set(e1rm_load, self.line, floor, rack)
        if unproven is not None and rack is not None:
            limit = unproven.limit(before, rack)
            if top.load.amount > limit.amount:
                top = replace(top, load=limit, cause="load_unproven")
        if top.load == before:
            return Move(top.load, "hold", self.given.sets)
        if top.cause == "e1rm":
            cause, source = f"e1rm {found.exposure}", self._e1rm_source(found, e1rm_load)
        else:
            cause = (
                f"{top.cause}, e1rm {e1rm_load.amount:g} from {found.exposure}, "
                f"model {top.model.amount:g}"
            )
            source = None
        self.steps.append(Step("scheme", before.amount, top.load.amount, cause))
        return Move(top.load, "hold", self.given.sets, e1rm_source=source)

    def _e1rm_source(self, found: E1rm, load: Load) -> str:
        """`e1RM 120 from 2026-10-26, lower`: the session is left out of an unmatched workout."""
        source = next(e for e in self.given.request.exposures if e.ref == found.exposure)
        where = "" if source.session_id is None else f", {source.session_id}"
        return f"e1RM {load.amount:g} from {source.date.isoformat()}{where}"

    def _heaviest_top(self, exposure: Exposure, anchor_top: Load) -> Load:
        """The one-row cap counts from the line's heaviest top in the e1RM window, so a lighter
        bad day as the anchor never lowers the top set, and another session never lifts it.
        While the carried e1RM binds, the pre-layoff tops count at its factor."""
        tops = [anchor_top, *self._tops_in_window(exposure, self.given.on)]
        carried = self.given.e1rm.carried
        if carried is not None:
            tops += [
                replace(top, amount=round(top.amount * carried.factor, PRECISION))
                for top in self._tops_in_window(exposure, carried.pre_layoff_on)
            ]
        return max(tops, key=lambda t: t.amount)

    def _tops_in_window(self, exposure: Exposure, on: datetime.date) -> list[Load]:
        start = on - datetime.timedelta(days=WINDOW_DAYS)
        history = ordinary(line_history(self.given.request.exposures, exposure, on=on))
        tops = (
            top_on_grid(e, self.given.rack, self.given.mode) for e in history if e.date >= start
        )
        return [t for t in tops if t is not None]

    def _wave(self, exposure: Exposure | None) -> Move:
        training_max = find_training_max(
            self.given.request.decisions, self.line.exercise, self.line.start_load, self.given.mode
        )
        if training_max is None:
            self._start_load(StartLoad(None))
            return self._held(None)
        index = wave_index(self.given.request.hard_week_count)
        count = sum(group.count for group in self.given.sets if group.working)
        # Unrounded, so a cut multiplies the training max and the rack step rounds once.
        targets = wave_targets(training_max.load, index, count, rack=None)
        wave = f"wave {index + 1}"
        self.steps.append(
            Step("scheme", training_max.load.amount, tuple(t.amount for t in targets), wave)
        )
        if exposure is not None:
            self._read_rep_outs(exposure, training_max)
        return Move(
            targets,
            "cut",
            self._wave_sets(index),
            f"{wave}: training max {training_max.load.amount:g}",
        )

    def _wave_repeated(self, exposure: Exposure) -> Move | None:
        """The anchor's wave of the training max; off the waves, its logged loads at this
        week's reps. The training max stays put."""
        training_max = find_training_max(
            self.given.request.decisions, self.line.exercise, self.line.start_load, self.given.mode
        )
        if training_max is None:
            return None
        rack = self.given.rack
        count = sum(group.count for group in self.given.sets if group.working)
        index = wave_of(exposure, training_max.load, rack)
        if index is not None:
            loads = wave_targets(training_max.load, index, count, rack)
        else:
            index = wave_index(self.given.request.hard_week_count)
            loads = loads_on_grid(exposure, count, rack, self.given.mode)
        if not loads:
            return None
        return Move(loads, "hold", self._wave_sets(index), "held")

    def _wave_sets(self, index: int) -> tuple[SetGroup, ...]:
        return tuple(
            replace(group, reps=REP_OUTS[index]) if group.working else group
            for group in self.given.sets
        )

    def _read_rep_outs(self, exposure: Exposure, training_max: TrainingMax) -> None:
        rack = self.given.rack
        index = wave_of(exposure, training_max.load, rack)
        if index is not None and (reps := rep_out(exposure)) < (target := rep_out_target(index)):
            self._raise(
                "rep_range_missed",
                {
                    "set_index": len(exposure.working),
                    "reps": reps,
                    "range": [target, target],
                    "logged_rpe": exposure.working[-1].rpe,
                    "authored_rpe": None,
                },
                f"the rep-out logged {reps} reps, short of wave {index + 1}'s {target}",
            )
        history = ordinary(line_history(self.given.request.exposures, exposure, on=self.given.on))
        rep_outs = rep_outs_due(history, training_max.load, rack)
        if rep_outs:
            self._raise(
                "training_max_due",
                {
                    "training_max": training_max.load.amount,
                    "source": training_max.source,
                    "rep_outs": list(rep_outs),
                },
                f"all three waves logged at training max {training_max.load.amount:g}: rep-outs "
                f"{', '.join(map(str, rep_outs))}",
            )

    def _reset(self, exposure: Exposure, before: Load) -> Move | None:
        if not judged(self.given.request.planned.kind):
            return None
        history = ordinary(line_history(self.given.request.exposures, exposure, on=self.given.on))
        misses = misses_at(self.line, history, before, self.given.rack)
        if misses < misses_before_reset(self.line):
            return None
        reset = reset_load(self.line, before, self.given.rack)
        if reset == before:
            return None
        self.steps.append(Step("scheme", before.amount, reset.amount, f"reset, misses {misses}"))
        return Move(reset, "cut", self.given.sets, f"reset {before.amount:g} → {reset.amount:g}")

    def _start_load(self, found: StartLoad) -> Load | None:
        if not self.given.loaded:
            return None
        if found.load is None:
            self._raise(
                "start_load_missing",
                {"exercise_id": self.line.exercise},
                f"{self.line.exercise} has no Exposure yet and the line has no start_load",
            )
            return None
        self.steps.append(Step("scheme", None, found.load.amount, "start_load"))
        return found.load

    def _held(self, load: Load | None) -> Move:
        return Move(load, "hold", self.given.sets)

    def _judge(self, exposure: Exposure, load: Load | None) -> Verdict:
        verdict = judge(self.line, exposure, load)
        if verdict.missed is not None:
            missed = verdict.missed
            self._raise(
                "rep_range_missed",
                {
                    "set_index": missed.set_index,
                    "reps": missed.reps,
                    "range": list(missed.range),
                    "logged_rpe": missed.logged_rpe,
                    "authored_rpe": missed.authored_rpe,
                },
                f"working set {missed.set_index} logged {missed.reps} reps at RPE "
                f"{missed.logged_rpe}: over the line, so the load holds",
            )
        return verdict

    def _raise(self, code: str, params: dict[str, object], message: str) -> None:
        self.flags.append(raise_flag(code, self.given.scope, params, message))
