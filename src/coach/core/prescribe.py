"""The derivation pipeline (ADR 0017, docs/spec/prescription.md, "The pipeline"): the scheme's
move from the anchor exposure, the plan's line overrides and the override Decisions in force,
the cut, the ceilings and the rack (`bounds`), then the warm-ups. Each step that changed
something is recorded as `(step, from, to, cause)`."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field, replace
from typing import cast

from coach.core.anchor import StartLoad, anchor, anchor_load_unusable
from coach.core.assistance_ladder import back_off_load as assistance_back_off_load
from coach.core.assistance_ladder import logged_effort, top_met
from coach.core.assistance_ladder import rungs as assistance_rungs
from coach.core.bounds import TEST_RPE, Bounded, LineContext, Proposal, Unpinned, bound
from coach.core.carried_e1rm import E1rmRead, carried_e1rm, e1rm_read
from coach.core.ceilings import safety_ceiling
from coach.core.conditioning import conditioning_dose
from coach.core.cut import close_rep_outs, return_band
from coach.core.days_off import DaysOff, line_days_off
from coach.core.e1rm import e1rm
from coach.core.e1rm_checks import over_rep_cap, top_set_above_e1rm
from coach.core.exercise_ladder import (
    OPENING_RUNG,
    LineRef,
    StandingRung,
    climb_offer,
    rung_anchors,
    rung_line,
    standing_rung,
)
from coach.core.exposure import Exposure, lifting_reads
from coach.core.flag import Flag, Scope, raise_flag
from coach.core.load import Load, LoadMode
from coach.core.overrides import line_override
from coach.core.planned_week import week_monday
from coach.core.prescription import (
    ConditioningDose,
    ExerciseFacts,
    LinePrescription,
    PlanOverride,
    PrescribedGroup,
    PrescribeRequest,
    SessionPrescription,
    Step,
    rung_step_back,
)
from coach.core.program.form import (
    LOAD_BEARING_MODES,
    RACK_MODES,
    RACK_READING_MODES,
    ExerciseLadder,
    Line,
    Number,
    Reps,
    SchemeRef,
    SetGroup,
)
from coach.core.program.line_weeks import longest_scheduled_gap
from coach.core.rack import Rack, Rounding, line_rack, next_row_up, round_to_rack
from coach.core.scheme_moves import Move, SchemeInput, SchemeMoves
from coach.core.too_heavy import UnprovenTop, too_heavy, unproven_top
from coach.core.too_light import TooLight, too_light
from coach.core.top_backoff import back_off_load
from coach.core.warm_up import warm_up_loads


def prescribe(request: PrescribeRequest) -> SessionPrescription:
    planned = request.planned
    lines = planned.lines
    if planned.kind == "conditioning":
        lines = tuple(replace(line, scheme=SchemeRef("hold", {})) for line in lines)
    else:
        request = replace(request, exposures=lifting_reads(request.exposures))
    derived = (_Derivation(request, line).derive() for line in lines)
    kept = tuple(line for line in derived if line is not None)
    return SessionPrescription(planned, kept, _session_dose(request))


def _session_dose(request: PrescribeRequest) -> ConditioningDose | None:
    session = request.version.form.session(request.planned.session_id)
    if session is None or session.scheme is None:
        return None
    running = {line.exercise for line in request.planned.lines}
    off = {line.exercise for line in session.lines} - running
    return conditioning_dose(session.scheme, request.activities.get(session.id), off=off)


type Applied = tuple[str, PlanOverride]


@dataclass
class _Derivation:
    request: PrescribeRequest
    line: Line
    steps: list[Step] = field(default_factory=list[Step])
    flags: list[Flag] = field(default_factory=list[Flag])
    standing: StandingRung | None = None
    week_rung: int | None = None
    anchor_exposures: tuple[Exposure, ...] | None = None
    scheduled_gap: int = 0

    @property
    def scope(self) -> Scope:
        planned = self.request.planned
        return Scope(
            "line",
            week_monday(planned.date),
            session_id=planned.session_id,
            exercise_id=self.line.exercise,
        )

    def derive(self) -> LinePrescription | None:
        overrides = self._overrides()
        if "drop_line" in overrides:
            return None
        ladder = self.line.ladder
        self.scheduled_gap = self._longest_gap(self.line.exercise)
        authored = self.line if ladder is None else self._week_rung_line(ladder)
        self._keep(self._assistance_top())
        if "swap_exercise" in overrides:
            authored = self._swap(authored, *overrides["swap_exercise"])
            self.scheduled_gap = self._longest_gap(authored.exercise)
        exercise = self.request.version.exercises.get(authored.exercise)
        if exercise is None:
            self._raise(
                "unknown_exercise",
                {"exercise_id": authored.exercise},
                f"{authored.exercise} is not in the library",
            )
            unknown = Bounded(authored.sets, None)
            return self._prescription(authored, None, self._groups(authored, None, unknown), "held")
        sets = authored.sets
        if "restate_sets" in overrides:
            sets = self._restate(authored, *overrides["restate_sets"])
        mode = cast(LoadMode, authored.load_mode or exercise.load_mode)
        if not _convertible(exercise.load_mode, mode):
            self._raise(
                "load_mode_mismatch",
                {"exercise_load_mode": exercise.load_mode, "line_load_mode": mode},
                f"the line's load mode {mode} cannot be read from the exercise's "
                f"{exercise.load_mode}",
            )
            unloaded = Bounded(sets, None)
            return self._prescription(
                authored, None, self._groups(authored, None, unloaded), "held"
            )
        rack = self._rack(authored, exercise, mode)
        start = None if authored.start_load is None else Load(authored.start_load, mode)
        found = anchor(
            self.request.exposures if self.anchor_exposures is None else self.anchor_exposures,
            exercise_id=authored.exercise,
            session_id=self.request.planned.session_id,
            on=self.request.planned.date,
            start_load=start,
            mode=mode,
        )
        self._keep(anchor_load_unusable(found, self.scope))
        line = replace(authored, sets=sets)
        read = self._e1rm_read(authored)
        unproven = unproven_top(
            authored,
            self.request.exposures,
            session_id=self.request.planned.session_id,
            on=self.request.planned.date,
            rack=rack,
            mode=mode,
        )
        schemes = SchemeMoves(
            SchemeInput(
                self.request,
                authored,
                sets,
                mode,
                rack,
                self.scope,
                read,
                standing=self.standing,
                unproven=unproven,
            ),
            self.steps,
            self.flags,
        )
        pin = overrides.get("pin_load")
        if isinstance(found, StartLoad):
            pinned_only = pin is not None and found.load is None and line.scheme.name != "wave_531"
            move = Move(None, "hold", line.sets) if pinned_only else schemes.opening(found)
            line = replace(line, sets=move.sets)
            context = LineContext(
                self.request,
                line,
                exercise,
                mode,
                rack,
                self.scope,
                e1rm=read.best,
                rung_exercises=self.line.rung_exercises,
                scheduled_gap=self.scheduled_gap,
            )
            opening = _first(move.proposal)
            pinned = None if pin is None else self._pin(opening, authored, mode, *pin)
            unpinned = Unpinned(move.proposal, move.rounding)
            context = replace(context, scheme_load=opening, pin=pinned, unpinned=unpinned)
            proposal = move.proposal if pinned is None else _pinned(move.proposal, pinned)
            bounded = bound(context, proposal, move.rounding, self.steps, self.flags)
            change = "first prescription"
            return self._bounded(line, found.derived_from, rack, bounded, change, read)
        self._keep(over_rep_cap(authored, found.exposure))
        self._carried(read, mode)
        before = schemes.anchor_top(found.exposure)
        move = self._move_or_hold(schemes, found.exposure, before, overrides)
        schemes.stall(found.exposure)
        schemes.unread(found.exposure)
        line = replace(line, sets=move.sets)
        moved = _first(move.proposal)
        racked = _racked(moved, rack, move.rounding)
        light = self._load_warning(authored, found.exposure, racked, rack, read, unproven)
        pinned = None if pin is None else self._pin(moved, authored, mode, *pin)
        context = LineContext(
            self.request,
            line,
            exercise,
            mode,
            rack,
            self.scope,
            anchor=found.exposure,
            anchor_top=before,
            anchor_effort=logged_effort(authored, found.exposure),
            scheme_load=moved,
            pin=pinned,
            unpinned=Unpinned(move.proposal, move.rounding),
            e1rm=read.best,
            rung_exercises=self.line.rung_exercises,
            scheduled_gap=self.scheduled_gap,
        )
        if pinned is not None:
            bounded = bound(context, _pinned(move.proposal, pinned), "hold", self.steps, self.flags)
        else:
            bounded = bound(context, move.proposal, move.rounding, self.steps, self.flags)
        if pin is not None:
            suggested = None if light is None else light.suggested
            self._check_increment(found.exposure, rack, before, bounded.load, suggested)
        change = _change(line, before, bounded, move.change, racked)
        if move.e1rm_source is not None:
            change = f"{change} ({move.e1rm_source})"
        return self._bounded(line, found.derived_from, rack, bounded, change, read)

    def _longest_gap(self, exercise_id: str) -> int:
        return longest_scheduled_gap(
            self.request.version.form,
            self.request.planned.session_id,
            self.line,
            (exercise_id, *self.line.rung_exercises),
        )

    def _bounded(
        self,
        line: Line,
        derived_from: str,
        rack: Rack | None,
        bounded: Bounded,
        change: str,
        read: E1rmRead,
    ) -> LinePrescription:
        if bounded.dropped:
            return self._prescription(line, derived_from, (), "dropped")
        groups = self._groups(line, rack, bounded)
        self._keep(top_set_above_e1rm(groups, read.best, self.scope))
        return self._prescription(line, derived_from, groups, change)

    def _e1rm_read(self, line: Line) -> E1rmRead:
        """One e1RM for every read on the line: under `top_backoff` the carried e1RM while it
        binds (docs/spec/prescription.md, "The carried e1RM")."""
        planned = self.request.planned
        live = e1rm(self.request.exposures, line.exercise, planned.date)
        if line.scheme.name != "top_backoff":
            return E1rmRead(live)
        carried = carried_e1rm(
            self.request.exposures,
            self.request.trained,
            exercise_id=line.exercise,
            session_id=planned.session_id,
            on=planned.date,
            scheduled_gap=self.scheduled_gap,
        )
        return e1rm_read(live, carried)

    def _carried(self, read: E1rmRead, mode: LoadMode) -> None:
        carried = read.carried
        if carried is None:
            return
        value = carried.load.as_mode(mode).amount
        pre_layoff = carried.pre_layoff.load.as_mode(mode).amount
        self._raise(
            "carried_e1rm",
            {
                "pre_layoff_exposure": carried.pre_layoff.exposure,
                "pre_layoff_e1rm": pre_layoff,
                "factor": carried.factor,
                "carried": value,
                "expires": carried.expires.isoformat(),
            },
            f"the pre-layoff e1RM of {pre_layoff:g} from "
            f"{carried.pre_layoff.exposure}, ×{carried.factor:g}, carries as {value:g} until "
            f"{carried.expires.isoformat()}",
        )

    def _move_or_hold(
        self,
        schemes: SchemeMoves,
        exposure: Exposure,
        before: Load | None,
        overrides: Mapping[str, Applied],
    ) -> Move:
        if "hold" not in overrides:
            return schemes.move(exposure, before)
        step, _ = overrides["hold"]
        self.steps.append(Step(step, None, _amount(before), "hold"))
        return schemes.held(exposure, before)

    def _overrides(self) -> dict[str, Applied]:
        """The line's override Decisions in force, then the plan's own: the plan wins on the same
        kind (docs/spec/overrides.md, "Precedence and conflicts")."""
        session_id = self.request.planned.session_id
        found: dict[str, Applied] = {}
        for decision in self.request.decisions:
            if (decision.kind, decision.session_id, decision.exercise_id) == (
                "override",
                session_id,
                self.line.exercise,
            ):
                params = cast(Mapping[str, object], decision.params["override"])
                override = line_override(params, where=f"decision {decision.id}")
                found[override.kind] = ("decision", override)
        for override in self.request.overrides:
            if (override.session_id, override.exercise_id) == (session_id, self.line.exercise):
                found[override.kind] = ("override", override)
        return found

    def _week_rung_line(self, ladder: ExerciseLadder) -> Line:
        """The standing rung, or in a return band the rung the band steps back to; only a week on
        the standing rung offers the climb."""
        request, planned = self.request, self.request.planned
        standing = standing_rung(
            request.decisions,
            ladder,
            line=LineRef(planned.session_id, self.line.exercise),
            adopted=request.adopted,
        )
        self.standing = standing
        rungs = self.line.rung_exercises
        standing_exercise = rungs[standing.index - 1]
        days = self._days_off(standing_exercise, rungs)
        week = standing.index
        band = return_band(days.days)
        if band is not None:
            week = max(OPENING_RUNG, standing.index - band.rungs_back)
            if week != standing.index:
                cause = f"return {band.label}, {days.days} days off"
                self.steps.append(rung_step_back(standing.index, week, cause))
        self.week_rung = week
        if week == standing.index:
            self._keep(
                climb_offer(
                    self.line,
                    ladder,
                    standing,
                    request.exposures,
                    scope=self.scope,
                    on=planned.date,
                    naming=request.rung_naming,
                )
            )
        line = rung_line(self.line, ladder, week)
        if line.start_load is not None:
            self.anchor_exposures = rung_anchors(
                request.exposures, standing, week, planned.session_id
            )
        return line

    def _assistance_top(self) -> Flag | None:
        """`ladder_top` on an `assistance_ladder`, unless a return band steps the line back this
        week. It reads the line's own exercise, whatever the week swaps in."""
        request, planned = self.request, self.request.planned
        found = top_met(self.line, request.exposures, scope=self.scope, on=planned.date)
        if found is None or len(assistance_rungs(self.line)) == 1:
            return found
        days = self._days_off(self.line.exercise)
        return found if return_band(days.days) is None else None

    def _days_off(self, exercise_id: str, rungs: Collection[str] = ()) -> DaysOff:
        request, planned = self.request, self.request.planned
        return line_days_off(
            request.exposures,
            request.trained,
            exercise_id=exercise_id,
            session_id=planned.session_id,
            on=planned.date,
            rungs=rungs,
            scheduled_gap=self.scheduled_gap,
        )

    def _swap(self, authored: Line, step: str, swap: PlanOverride) -> Line:
        """The other exercise under the line's scheme and sets, with the swap's own start load
        and load mode: nothing of the swapped-out exercise carries."""
        self.anchor_exposures = None
        to = str(swap.params["to"])
        self.steps.append(Step(step, authored.exercise, to, "swap_exercise"))
        start = cast(float | None, swap.params.get("start_load"))
        return replace(
            authored,
            exercise=to,
            load_mode=cast(str | None, swap.params.get("load_mode")),
            start_load=start,
        )

    def _restate(self, authored: Line, step: str, restate: PlanOverride) -> tuple[SetGroup, ...]:
        sets = cast(tuple[SetGroup, ...], restate.params["sets"])
        before = sum(group.count for group in authored.working_groups())
        after = sum(group.count for group in sets if group.working)
        self.steps.append(Step(step, before, after, "restate_sets"))
        return sets

    def _pin(
        self, working: Load | None, line: Line, mode: LoadMode, step: str, pin: PlanOverride
    ) -> Load | None:
        load = cast(float, pin.params["load"])
        if mode not in LOAD_BEARING_MODES:
            self._raise(
                "pin_load_no_effect",
                {"load": load, "load_mode": mode},
                f"the pinned {load:g} has no effect: {line.exercise} is {mode} and bears no load",
            )
            return None
        pinned = Load(load, mode if working is None else working.mode)
        self.steps.append(Step(step, _amount(working), pinned.amount, "pin_load"))
        return pinned

    def _check_increment(
        self,
        exposure: Exposure,
        rack: Rack | None,
        before: Load | None,
        pinned: Load | None,
        suggested: Load | None,
    ) -> None:
        """Every scheme steps at most one rack row, so only a pin can step further. A pin at or
        under the suggested load answers `load_too_light`, whose acknowledgement covers it."""
        if rack is None or before is None or pinned is None:
            return
        one_row = next_row_up(rack, before).load
        if pinned.amount <= one_row.amount:
            return
        if suggested is not None and pinned.amount <= suggested.amount:
            return
        self._raise(
            "increment_over_step",
            {
                "increment": pinned.amount - before.amount,
                "scheme_step": one_row.amount - before.amount,
                "from_exposure": exposure.ref,
            },
            f"the pinned {pinned.amount:g} is more than one rack row above the anchor's "
            f"{before.amount:g}",
        )

    def _load_warning(
        self,
        line: Line,
        exposure: Exposure,
        prescribed: Load | None,
        rack: Rack | None,
        read: E1rmRead,
        unproven: UnprovenTop | None,
    ) -> TooLight | None:
        """`load_too_heavy`, else `load_too_light`, never both, and only in a rack mode. Neither
        on a line a return band cuts: a pin over the band is `return_band_disagrees`."""
        if rack is None or prescribed is None or prescribed.mode not in RACK_MODES:
            return None
        if return_band(self._days_off(line.exercise).days) is not None:
            return None
        request = self.request
        ceiling = safety_ceiling(request.decisions, line.exercise)
        if unproven is not None:
            heavy = too_heavy(
                unproven,
                exposure,
                prescribed,
                rack=rack,
                safety_ceiling=ceiling,
                scope=self.scope,
            )
            if heavy is not None:
                self.flags.append(heavy)
                return None
        light = too_light(
            line,
            exposure,
            prescribed,
            e1rm=read.best,
            exposures=request.exposures,
            rack=rack,
            safety_ceiling=ceiling,
            unproven=None if unproven is None else unproven.load,
            scope=self.scope,
        )
        if light is not None:
            self.flags.append(light.flag)
        return light

    def _rack(self, line: Line, exercise: ExerciseFacts, mode: LoadMode) -> Rack | None:
        if mode not in RACK_READING_MODES:
            return None
        return line_rack(
            self.request.racks.get(self.request.planned.location, {}),
            equipment_kind=exercise.equipment_kind,
            mode=mode,
            scheme=line.scheme.name,
        )

    def _prescription(
        self,
        authored: Line,
        derived_from: str | None,
        groups: tuple[PrescribedGroup, ...],
        change: str,
    ) -> LinePrescription:
        return LinePrescription(
            exercise_id=authored.exercise,
            scheme=authored.scheme.name,
            groups=groups,
            derived_from=derived_from,
            steps=tuple(self.steps),
            flags=tuple(self.flags),
            change=change,
            rung=self.week_rung,
        )

    def _groups(
        self, line: Line, rack: Rack | None, bounded: Bounded
    ) -> tuple[PrescribedGroup, ...]:
        working = bounded.load
        count = sum(group.count for group in bounded.sets if group.type == "warm_up")
        warm_ups: list[Load | None] = [None] * count
        if working is not None and count:
            targets, loads = warm_up_loads(working, count, rack)
            self.steps.append(
                Step("warm_up", targets, tuple(load.amount for load in loads), "ladder")
            )
            warm_ups = list(loads)
        groups: list[PrescribedGroup] = []
        test = bounded.test
        top = True
        for group in bounded.sets:
            if group.type == "warm_up":
                groups.extend(_group(group, warm_ups.pop(0), count=1) for _ in range(group.count))
                continue
            if group.working and test is not None:
                groups.append(PrescribedGroup("test", 1, test, 1, None, TEST_RPE))
                test = None
            if not group.working:
                groups.append(_group(group, None))
                continue
            if bounded.set_loads:
                groups.extend(_per_set(group, bounded))
                continue
            load = working if top else self._back_off(line, rack, working)
            prescribed = _group(group, load, rpe_cap=bounded.rpe_cap)
            assisted_back_off = not top and self.line.has_unjudged_back_offs
            groups.append(replace(prescribed, back_off=assisted_back_off))
            top = False
        return tuple(groups)

    def _back_off(self, line: Line, rack: Rack | None, top: Load | None) -> Load | None:
        """A working group after the first follows the bounded top under `top_backoff`, and on an
        `assistance_ladder` authored with back-offs."""
        if top is None:
            return None
        if self.line.has_unjudged_back_offs:
            return assistance_back_off_load(top, line)
        if line.scheme.name != "top_backoff":
            return top
        return back_off_load(top, line, rack)

    def _raise(self, code: str, params: dict[str, object], message: str) -> None:
        self.flags.append(raise_flag(code, self.scope, params, message))

    def _keep(self, flag: Flag | None) -> None:
        if flag is not None:
            self.flags.append(flag)


def _convertible(exercise_mode: LoadMode, line_mode: LoadMode) -> bool:
    """The Load type converts between the rack modes through the total; nothing else converts."""
    return exercise_mode == line_mode or {exercise_mode, line_mode} <= set(RACK_MODES)


def _group(
    group: SetGroup,
    load: Load | None,
    *,
    count: int | None = None,
    rpe_cap: Number | None = None,
    reps: Reps | None = None,
) -> PrescribedGroup:
    return PrescribedGroup(
        group.type,
        group.count if count is None else count,
        load,
        group.reps if reps is None else reps,
        group.duration_s,
        group.rpe,
        rpe_cap,
    )


def _per_set(group: SetGroup, bounded: Bounded) -> tuple[PrescribedGroup, ...]:
    """The group as one set per load; every set but the last at the closed reps."""
    last = len(bounded.set_loads) - 1
    closed = close_rep_outs((group,))[0].reps
    return tuple(
        _group(
            group, load, count=1, rpe_cap=bounded.rpe_cap, reps=group.reps if i == last else closed
        )
        for i, load in enumerate(bounded.set_loads)
    )


def _change(
    line: Line, before: Load | None, bounded: Bounded, named: str | None, proposed: Load | None
) -> str:
    """`4×6–8 @8: 120 → 125`; with the shape changed, `4×8 @8 rung 40 → 3×8 @≤8 rung 60`; the
    scheme's own change (`reset 120 → 107.5`) when the later steps left its load and shape alone."""
    after = bounded.load
    authored = _shape(line.sets, None)
    shaped = _shape(bounded.sets, bounded.rpe_cap)
    if shaped == authored and named is not None and after == proposed:
        return named
    if shaped == authored:
        if after is None or after == before:
            return "held"
        if before is None:
            return f"{authored}: {after.amount:g}"
        return f"{authored}: {before.amount:g} → {after.amount:g}"
    if before is None or after is None:
        return f"{authored} → {shaped}"
    sep = " rung " if line.scheme.name == "assistance_ladder" else ": "
    return f"{authored}{sep}{before.amount:g} → {shaped}{sep}{after.amount:g}"


def _shape(sets: tuple[SetGroup, ...], rpe_cap: Number | None) -> str:
    """The working groups as `4×6–8 @8`, a capped RPE as `@≤8`."""
    return " + ".join(_describe(group, rpe_cap) for group in sets if group.working)


def _describe(group: SetGroup, rpe_cap: Number | None) -> str:
    reps = group.reps
    if isinstance(reps, tuple):
        dose = f"{reps[0]}–{reps[1]}"
    elif reps is not None:
        dose = str(reps)
    else:
        dose = f"{group.duration_s} s"
    if rpe_cap is not None:
        rpe = f" @≤{rpe_cap:g}"
    else:
        rpe = "" if group.rpe is None else f" @{group.rpe:g}"
    return f"{group.count}×{dose}{rpe}"


def _first(proposal: Proposal) -> Load | None:
    if isinstance(proposal, tuple):
        return proposal[0] if proposal else None
    return proposal


def _racked(load: Load | None, rack: Rack | None, rounding: Rounding) -> Load | None:
    """The proposal as the rack step alone would leave it."""
    if load is None or rack is None:
        return load
    return round_to_rack(rack, load, rounding).load


def _pinned(proposal: Proposal, pinned: Load) -> Proposal:
    """A pin keeps a per-set proposal per set, so only the last set stays open."""
    if isinstance(proposal, tuple):
        return tuple(pinned for _ in proposal)
    return pinned


def _amount(load: Load | None) -> float | None:
    return None if load is None else load.amount
