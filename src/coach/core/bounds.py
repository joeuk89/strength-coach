"""Steps 4 to 7 of the pipeline on the load step 1 proposed: the one cut, the niggle
constraints, the RPE ceilings, the safety ceiling and the rack (ADR 0017, docs/spec/
prescription.md, "The pipeline"). No step raises a load an earlier step lowered."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import cast

from coach.core.assistance_ladder import LoggedEffort
from coach.core.ceilings import (
    ILLNESS,
    ILLNESS_RPE_CAP,
    constraints_on,
    fewest_reps,
    illness_cap,
    niggle_load_caps,
    reps_within_model,
    safety_ceiling,
)
from coach.core.cut import (
    Band,
    close_rep_outs,
    cut_each_working_group,
    light_shape,
    one_working_set_fewer,
    return_band,
    rungs_back,
    working_set_count,
)
from coach.core.days_off import line_days_off
from coach.core.e1rm import E1rm, model_load
from coach.core.exposure import Exposure
from coach.core.flag import Flag, Scope, raise_flag
from coach.core.load import Load, LoadMode
from coach.core.load_order import LoadOrder
from coach.core.prescription import (
    ExerciseFacts,
    NiggleConstraint,
    PlanOverride,
    PrescribeRequest,
    Step,
    StepValue,
)
from coach.core.program.form import Line, Number, SetGroup
from coach.core.rack import Rack, Rounding, on_rack, round_to_rack, rows_beside

TEST_SCHEMES = ("top_backoff", "wave_531")
TEST_RPE = 9

type Proposal = Load | tuple[Load, ...] | None


@dataclass(frozen=True)
class RpeCap:
    """An RPE ceiling on the line: `kind` is the ceiling kind flags report, `cause` the step's."""

    value: Number
    kind: str
    cause: str


@dataclass(frozen=True)
class Unpinned:
    """The scheme's own proposal a pin replaced, bounded again to tell a pin an RPE ceiling
    reduced from one it left with no effect."""

    proposal: Proposal
    rounding: Rounding


@dataclass(frozen=True)
class LineContext:
    """`anchor_effort` is set on an `assistance_ladder` line whose anchor logged an RPE."""

    request: PrescribeRequest
    line: Line
    exercise: ExerciseFacts
    mode: LoadMode
    rack: Rack | None
    scope: Scope
    anchor: Exposure | None = None
    anchor_top: Load | None = None
    anchor_effort: LoggedEffort | None = None
    scheme_load: Load | None = None
    pin: Load | None = None
    unpinned: Unpinned | None = None
    e1rm: E1rm | None = None
    rung_exercises: tuple[str, ...] = ()
    scheduled_gap: int = 0


@dataclass(frozen=True)
class Bounded:
    """`load` is the first working set's; `set_loads` holds one load per working set when the
    line carries a load per set."""

    sets: tuple[SetGroup, ...]
    load: Load | None
    rpe_cap: Number | None = None
    test: Load | None = None
    dropped: bool = False
    set_loads: tuple[Load, ...] = ()


def bound(
    context: LineContext,
    proposal: Proposal,
    rounding: Rounding,
    steps: list[Step],
    flags: list[Flag],
) -> Bounded:
    """One load for every working set, or a tuple of one load per working set of a line whose
    single working group carries a load per set (`wave_531`). Every step maps over the loads.
    `steps` and `flags` are the line's, appended to in pipeline order."""
    per_set = isinstance(proposal, tuple)
    loads = proposal if isinstance(proposal, tuple) else () if proposal is None else (proposal,)
    sets = context.line.sets
    return _Bounding(context, loads, per_set, rounding, steps, flags, sets).run()


def _unpinned_load(context: LineContext) -> Bounded | None:
    unpinned = context.unpinned
    if unpinned is None:
        return None
    alone = replace(context, pin=None, unpinned=None)
    return bound(alone, unpinned.proposal, unpinned.rounding, [], [])


@dataclass
class _Bounding:
    context: LineContext
    loads: tuple[Load, ...]
    per_set: bool
    rounding: Rounding
    steps: list[Step]
    flags: list[Flag]
    sets: tuple[SetGroup, ...]
    rpe_caps: list[RpeCap] = field(default_factory=list[RpeCap])
    load_ceilings: list[Load] = field(default_factory=list[Load])
    unchecked_cap: Number | None = None
    pin_capped_by: RpeCap | None = None

    def run(self) -> Bounded:
        self._cut()
        constraints = constraints_on(
            self.context.request.niggle_constraints,
            self.context.line.exercise,
            self.context.exercise.pattern,
        )
        avoided = next((c for c in constraints if c.kind == "avoid"), None)
        if avoided is not None:
            self.steps.append(Step("niggle", None, None, f"avoid niggle:{avoided.niggle_id}"))
            return Bounded((), None, dropped=True)
        self._niggle_loads(constraints)
        cap = self._rpe_ceiling(constraints)
        self._rack()
        self._unchecked()
        self._pin_capped()
        first = self.loads[0] if self.loads else None
        set_loads = self.loads if self.per_set else ()
        return Bounded(self.sets, first, cap, self._test(), set_loads=set_loads)

    @property
    def order(self) -> LoadOrder:
        return LoadOrder.of_line(self.context.line)

    @property
    def load(self) -> Load | None:
        """The single load of a line that carries one."""
        return self.loads[0] if self.loads and not self.per_set else None

    def _cut(self) -> None:
        request = self.context.request
        days = line_days_off(
            request.exposures,
            request.trained,
            exercise_id=self.context.line.exercise,
            session_id=request.planned.session_id,
            on=request.planned.date,
            rungs=self.context.rung_exercises,
            scheduled_gap=self.context.scheduled_gap,
        )
        band = return_band(days.days)
        if band is not None:
            self._return_band(band, days.days)
            return
        light_week = self._override("light_week")
        if light_week is not None:
            self._light_cut(light_week)

    def _return_band(self, band: Band, days: int) -> None:
        cause = f"return {band.label}, {days} days off"
        if self.per_set:
            cut = tuple(self._band_load(band, load) for load in self.loads)
            if cut != self.loads:
                self._lower("cut", cut, cause)
        else:
            self._return_band_load(band, days, cause)
        self._set_count(one_working_set_fewer(self.sets))
        if self.context.line.scheme.name == "wave_531":
            self.sets = close_rep_outs(self.sets)
        self.rpe_caps.append(RpeCap(band.rpe_cap, "return_band", "return_band"))

    def _return_band_load(self, band: Band, days: int, cause: str) -> None:
        base = self.context.scheme_load
        if base is not None and self.context.anchor_top is not None:
            base = self.order.easier(base, self.context.anchor_top)
        if base is not None:
            target = self._band_load(band, base)
            pin = self._pin()
            if pin is not None and not self.order.harder(pin, target):
                target = pin
            if target != self.load:
                self._lower("cut", (target,), cause)
            if pin is not None and self.order.harder(pin, target):
                self._raise(
                    "return_band_disagrees",
                    {
                        "days_off": days,
                        "band": band.label,
                        "load": target.amount,
                        "set_delta": -band.set_delta,
                        "rpe_cap": band.rpe_cap,
                    },
                    f"the pinned {pin.amount:g} is over the return band's {target.amount:g}; "
                    "no override waives the band",
                )

    def _band_load(self, band: Band, base: Load) -> Load:
        if self.context.line.scheme.name == "assistance_ladder":
            rungs = cast(Sequence[float], self.context.line.scheme.params.get("rungs", ()))
            if rungs:
                return rungs_back(rungs, base, band.rungs_back)
        return self._cut_by(base, band.load_factor)

    def _cut_by(self, load: Load, factor: float) -> Load:
        """Assistance is never cut, and a band with no rack holds: there is no list to step down,
        or an `exercise_ladder` rung names the band without saying which way it runs."""
        band_without_rack = load.mode == "band" and self.context.rack is None
        if band_without_rack or self.order.assists(load.mode):
            return load
        return replace(load, amount=round(load.amount * factor, 4))

    def _light_cut(self, light_week: PlanOverride) -> None:
        shape = light_shape(self.context.request.version.form.deload, light_week.params)
        cut = tuple(self._cut_by(load, 1 - shape.load_cut_pct / 100) for load in self.loads)
        if cut != self.loads:
            self._lower("cut", cut, "light")
        self._set_count(cut_each_working_group(self.sets, shape.set_cut_pct))
        self.sets = close_rep_outs(self.sets)
        if shape.rpe_cap is not None:
            self.rpe_caps.append(RpeCap(shape.rpe_cap, "light_week", "light_week"))

    def _set_count(self, cut: tuple[SetGroup, ...]) -> None:
        before, after = working_set_count(self.sets), working_set_count(cut)
        if after != before:
            self.steps.append(Step("cut", before, after, "sets"))
        self.sets = cut
        if self.per_set:
            self.loads = self.loads[:after]

    def _niggle_loads(self, constraints: tuple[NiggleConstraint, ...]) -> None:
        caps = niggle_load_caps(
            constraints, mode=self.context.mode, anchor_top=self.context.anchor_top
        )
        if not caps:
            return
        strictest, by = caps[0]
        for cap, constraint in caps[1:]:
            if self.order.harder(strictest, cap):
                strictest, by = cap, constraint
        self.load_ceilings.append(strictest)
        pin = self._pin()
        if pin is not None and self.order.harder(pin, strictest):
            self._raise(
                "recovery_ceiling_exceeded",
                {
                    "ceiling_kind": "niggle",
                    "ceiling": strictest.amount,
                    "prescribed": pin.amount,
                    "ref": f"niggle:{by.niggle_id}",
                },
                f"the pinned {pin.amount:g} is over niggle {by.niggle_id}'s "
                f"{by.kind} of {strictest.amount:g}",
            )
        if not self.loads:
            return
        if not self._limit("niggle", strictest, f"{by.kind} niggle:{by.niggle_id}"):
            self.steps.append(Step("niggle", strictest.amount, self._amounts(), "not_binding"))

    def _rpe_ceiling(self, constraints: tuple[NiggleConstraint, ...]) -> Number | None:
        self.rpe_caps += [
            RpeCap(c.value, "niggle", f"niggle:{c.niggle_id}")
            for c in constraints
            if c.kind == "rpe_cap" and c.value is not None
        ]
        request = self.context.request
        anchor = self.context.anchor
        illness = (
            None
            if anchor is None
            else illness_cap(
                request.status_spans,
                request.exposures,
                exercise_id=self.context.line.exercise,
                anchor_date=anchor.date,
                on=request.planned.date,
            )
        )
        if illness is not None:
            self.rpe_caps.append(RpeCap(ILLNESS_RPE_CAP, ILLNESS, illness.cause))
        if not self.rpe_caps:
            return None
        binding = min(self.rpe_caps, key=lambda c: c.value)
        cap = binding.value
        authored = [g.rpe for g in self.sets if g.working and g.rpe is not None]
        self.steps.append(
            Step("rpe_ceiling", max(authored) if authored else None, cap, binding.cause)
        )
        for other in self.rpe_caps:
            if other.cause != binding.cause:
                self.steps.append(Step("rpe_ceiling", other.value, cap, "not_binding"))
        self.sets = tuple(
            replace(g, rpe=cap if g.rpe is None else min(g.rpe, cap)) if g.working else g
            for g in self.sets
        )
        eased_by = self._ease_rung()
        lowered_by = binding if self._limit_load(cap) else eased_by
        if lowered_by is not None and self._pin() is not None and lowered_by.kind != "return_band":
            self.pin_capped_by = lowered_by
        return cap

    def _ease_rung(self) -> RpeCap | None:
        """The cap that stepped an `assistance_ladder` line back from the rung its effort was
        logged on. A return band has its own count of rungs, so its cap adds none."""
        effort = self.context.anchor_effort
        caps = [c for c in self.rpe_caps if c.kind != "return_band"]
        if effort is None or not caps or not self.loads:
            return None
        strictest = min(caps, key=lambda c: c.value)
        if effort.rungs_owed(strictest.value) == 0:
            return None
        eased = effort.eased(strictest.value)
        return strictest if self._limit("rpe_ceiling", eased, strictest.cause) else None

    def _limit_load(self, cap: Number) -> bool:
        """Whether the cap lowered a load."""
        if not self.loads:
            return False
        found = self.context.e1rm
        if found is None or self.order.assists(self.loads[0].mode):
            return self._clip_to_anchor(cap)
        self.sets = reps_within_model(self.sets, cap)
        reps = self._limiting_reps()
        if reps is None:
            return False
        limit = model_load(found.load, reps, cap).as_mode(self.loads[0].mode)
        return self._limit("rpe_ceiling", limit, "e1rm")

    def _limiting_reps(self) -> int | None:
        """Every working group carries the line's load, so the group with the most reps limits
        it; under `top_backoff` the back-offs follow the top, so the top limits it."""
        working = [g for g in self.sets if g.working]
        if self.context.line.scheme.name == "top_backoff":
            working = working[:1]
        reps = [r for g in working if (r := fewest_reps(g.reps)) is not None]
        return max(reps, default=None)

    def _clip_to_anchor(self, cap: Number) -> bool:
        self.unchecked_cap = cap
        top = self.context.anchor_top
        return top is not None and self._limit("rpe_ceiling", top, "anchor")

    def _unchecked(self) -> None:
        """Raised after the rack step, so the load it quotes is the one the line prescribes."""
        cap = self.unchecked_cap
        if cap is None:
            return
        anchor = self.context.anchor
        clipped = self._amounts()
        effort = self.context.anchor_effort
        if effort is None:
            why = f"no usable e1RM to check RPE {cap:g}"
        elif self._first_rung_short(effort, cap):
            why = (
                f"RPE {effort.rpe:g} logged at {effort.rung.amount:g} is over the RPE {cap:g} "
                f"cap by more than the first rung, {effort.ladder[0]:g}, makes up"
            )
        else:
            return
        self._raise(
            "rpe_ceiling_unchecked",
            {
                "cap": cap,
                "clipped_load": list(clipped) if isinstance(clipped, tuple) else clipped,
                "anchor_exposure": None if anchor is None else anchor.ref,
            },
            f"{why}; the load is held at {_describe(clipped)}",
        )

    def _first_rung_short(self, effort: LoggedEffort, cap: Number) -> bool:
        first = replace(effort.rung, amount=effort.ladder[0])
        on_first = not any(self.order.harder(load, first) for load in self.loads)
        return on_first and effort.rungs_owed(cap) > effort.rungs_available

    def _pin_capped(self) -> None:
        """Raised after the rack step, so the load it quotes is the one the line prescribes."""
        pin, capped = self._pin(), self.pin_capped_by
        if pin is None or capped is None:
            return
        cap, kind = capped.value, capped.kind
        niggle = capped.cause.partition(":")[2] if kind == "niggle" else ""
        prescribed = self._amounts()
        alone = _unpinned_load(self.context)
        same = alone is not None and _amounts(_loads(alone), self.per_set) == prescribed
        outcome = "no_effect" if same else "reduced"
        by = f"niggle {niggle}'s" if niggle else f"the {kind.replace('_', ' ')}"
        self._raise(
            "pin_load_capped",
            {
                "load": pin.amount,
                "prescribed": list(prescribed) if isinstance(prescribed, tuple) else prescribed,
                "ceiling_kind": kind,
                "rpe_cap": cap,
                "ref": capped.cause if niggle else None,
                "outcome": outcome,
            },
            f"the pinned {pin.amount:g} is held at {_describe(prescribed)} by {by} RPE "
            f"{cap:g} ceiling; the pin {'has no effect' if same else 'is reduced'}",
        )

    def _rack(self) -> None:
        rack = self.context.rack
        if self.loads and rack is not None:
            rounded = tuple(round_to_rack(rack, load, self.rounding) for load in self.loads)
            before = self._amounts()
            self.loads = tuple(r.load for r in rounded)
            cause = "rack_top" if any(r.cause == "rack_top" for r in rounded) else "row"
            self.steps.append(Step("rack", before, self._amounts(), cause))
        pin = self._pin()
        ceiling = safety_ceiling(self.context.request.decisions, self.context.line.exercise)
        if ceiling is None or not self.loads:
            self._pin_on_rack(pin, rack)
            return
        limit = Load(ceiling, self.loads[0].mode)
        if rack is not None:
            limit = round_to_rack(rack, limit, "cut").load
        self.load_ceilings.append(limit)
        if pin is not None and self.order.harder(pin, limit):
            self._off_grid(
                pin,
                [limit.amount],
                f"the pinned {pin.amount:g} is over the safety ceiling of {ceiling:g}",
            )
        else:
            self._pin_on_rack(pin, rack)
        if not self._limit("rack", limit, "safety_ceiling", lowers_rounding=False):
            self.steps.append(Step("rack", ceiling, self._amounts(), "not_binding"))

    def _pin_on_rack(self, pin: Load | None, rack: Rack | None) -> None:
        if pin is None or rack is None or on_rack(rack, pin.amount):
            return
        nearest = list(rows_beside(rack, pin.amount))
        implement = self.context.exercise.equipment_kind
        location = self.context.request.planned.location
        self._off_grid(
            pin,
            nearest,
            f"the pinned {pin.amount:g} is not a row of the {implement} rack at {location}; "
            f"nearest {', '.join(f'{load:g}' for load in nearest)}",
        )

    def _off_grid(self, pin: Load, nearest: list[float], message: str) -> None:
        self._raise(
            "load_off_grid",
            {
                "load": pin.amount,
                "implement": self.context.exercise.equipment_kind,
                "location": self.context.request.planned.location,
                "nearest_grid_loads": nearest,
            },
            message,
        )

    def _test(self) -> Load | None:
        request = self.context.request
        form = request.version.form
        deload = form.deload
        priority = form.dose is not None and self.context.line.exercise in form.dose.lift
        light_week = self._override("light_week") is not None
        if not (light_week and deload is not None and deload.test_priority_lifts and priority):
            return None
        if self.context.line.scheme.name not in TEST_SCHEMES:
            return None
        other_caps = [c for c in self.rpe_caps if c.kind != "light_week"]
        if other_caps:
            binding = min(other_caps, key=lambda c: c.value)
            self.steps.append(Step("test", None, None, binding.cause))
            return None
        found = self.context.e1rm
        if found is None:
            return None
        single = model_load(found.load, 1, TEST_RPE).as_mode(self.context.mode)
        for ceiling in self.load_ceilings:
            single = self.order.easier(single, ceiling)
        rack = self.context.rack
        return single if rack is None else round_to_rack(rack, single, "cut").load

    def _limit(self, step: str, ceiling: Load, cause: str, *, lowers_rounding: bool = True) -> bool:
        """Every load over `ceiling` lowered to it; whether any was."""
        if not any(self.order.harder(load, ceiling) for load in self.loads):
            return False
        limited = tuple(self.order.easier(load, ceiling) for load in self.loads)
        if lowers_rounding:
            self._lower(step, limited, cause)
        else:
            self.steps.append(Step(step, self._amounts(), _amounts(limited, self.per_set), cause))
            self.loads = limited
        return True

    def _lower(self, step: str, to: tuple[Load, ...], cause: str) -> None:
        self.steps.append(Step(step, self._amounts(), _amounts(to, self.per_set), cause))
        self.loads = to
        self.rounding = "cut"

    def _amounts(self) -> StepValue:
        return _amounts(self.loads, self.per_set)

    def _override(self, kind: str) -> PlanOverride | None:
        planned = self.context.request.planned
        return next(
            (
                o
                for o in self.context.request.overrides
                if o.kind == kind
                and o.session_id in (None, planned.session_id)
                and o.exercise_id in (None, self.context.line.exercise)
            ),
            None,
        )

    def _pin(self) -> Load | None:
        return self.context.pin

    def _raise(self, code: str, params: dict[str, object], message: str) -> None:
        self.flags.append(raise_flag(code, self.context.scope, params, message))


def _amounts(loads: tuple[Load, ...], per_set: bool) -> StepValue:
    """A step's value: one amount for a single load, a tuple for per-set loads."""
    if per_set:
        return tuple(load.amount for load in loads)
    return loads[0].amount if loads else None


def _loads(bounded: Bounded) -> tuple[Load, ...]:
    if bounded.set_loads:
        return bounded.set_loads
    return () if bounded.load is None else (bounded.load,)


def _describe(amounts: StepValue) -> str:
    if isinstance(amounts, tuple):
        return ", ".join(f"{amount:g}" for amount in amounts)
    return "" if amounts is None else f"{amounts:g}"
