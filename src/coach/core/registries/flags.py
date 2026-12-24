from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from coach.core.registries.registry import Registry, Row

type Severity = Literal["violation", "warning"]
type ScopeKind = Literal[
    "week",
    "session",
    "line",
    "exposure",
    "routine",
    "workout",
    "instance",
    "version",
    "dose",
    "priority_lift",
    "counted_variant",
    "exercise",
]
type Refs = tuple[str, ...]
type AcknowledgementSource = Literal["weekplan", "version", "decision"]

ON_A_PLAN: tuple[AcknowledgementSource, ...] = ("weekplan", "decision")
ON_A_VERSION: tuple[AcknowledgementSource, ...] = ("version", "decision")


@dataclass(frozen=True)
class ByCase:
    """A code whose citation depends on one of its params, as `recovery_ceiling_exceeded`'s on
    its ceiling kind."""

    param: str
    cases: tuple[tuple[str, Refs], ...]

    def refs_for(self, value: object) -> Refs:
        return next((refs for case, refs in self.cases if case == value), ())


type Citation = Refs | ByCase


@dataclass(frozen=True)
class FlagCode:
    name: str
    severity: Severity
    left_by: tuple[AcknowledgementSource, ...]
    scopes: tuple[ScopeKind, ...]
    params: tuple[str, ...]
    rn: Citation = ()
    cleared_by: tuple[str, ...] = ()
    hashed: tuple[str, ...] | None = None

    def hashed_params(self, params: Mapping[str, object]) -> Mapping[str, object]:
        """The params the hash covers: every one unless the row names fewer."""
        if self.hashed is None:
            return params
        return {name: value for name, value in params.items() if name in self.hashed}

    def refs_for(self, params: Mapping[str, object]) -> Refs:
        if isinstance(self.rn, ByCase):
            return self.rn.refs_for(params.get(self.rn.param))
        return self.rn

    def describe(self) -> Row:
        row: Row = {
            "code": self.name,
            "severity": self.severity,
            "left_by": list(self.left_by),
            "scope": list(self.scopes),
            "params": list(self.params),
            "rn": _citation(self.rn),
        }
        if self.cleared_by:
            row["cleared_by"] = list(self.cleared_by)
        if self.hashed is not None:
            row["hashed"] = list(self.hashed)
        return row


def _citation(rn: Citation) -> object:
    if isinstance(rn, ByCase):
        return {"by": rn.param, "cases": {case: _refs(refs) for case, refs in rn.cases}}
    return _refs(rn)


def _refs(refs: Refs) -> object:
    if not refs:
        return None
    return refs[0] if len(refs) == 1 else list(refs)


def violation(
    name: str,
    scopes: tuple[ScopeKind, ...],
    params: tuple[str, ...],
    cleared_by: tuple[str, ...],
    rn: Citation = (),
) -> FlagCode:
    return FlagCode(name, "violation", (), scopes, params, rn, cleared_by)


def acknowledgeable_warning(
    name: str,
    scopes: tuple[ScopeKind, ...],
    params: tuple[str, ...],
    rn: Citation = (),
    left_by: tuple[AcknowledgementSource, ...] = ON_A_PLAN,
    *,
    hashed: tuple[str, ...] | None = None,
) -> FlagCode:
    return FlagCode(name, "warning", left_by, scopes, params, rn, hashed=hashed)


def adopt_warning(
    name: str,
    scopes: tuple[ScopeKind, ...],
    params: tuple[str, ...],
    rn: Citation = (),
    *,
    hashed: tuple[str, ...] | None = None,
) -> FlagCode:
    return acknowledgeable_warning(name, scopes, params, rn, ON_A_VERSION, hashed=hashed)


def outside_warning(
    name: str,
    scopes: tuple[ScopeKind, ...],
    params: tuple[str, ...],
    rn: Citation = (),
    left_by: tuple[AcknowledgementSource, ...] = (),
) -> FlagCode:
    return FlagCode(name, "warning", left_by, scopes, params, rn)


# docs/spec/validation.md, "Code registry": one row per code, in the spec's order.
VIOLATIONS = (
    violation(
        "load_off_grid",
        ("line",),
        ("load", "implement", "location", "nearest_grid_loads"),
        ("plan apply",),
    ),
    violation(
        "recovery_ceiling_exceeded",
        ("line",),
        ("ceiling_kind", "ceiling", "prescribed", "ref"),
        ("[[niggle]]", "[[annotation]]", "[[workout]]", "plan apply"),
        ByCase(
            "ceiling_kind",
            (
                ("return_band", ("rn:detraining-return.3",)),
                ("illness", ("rn:detraining-return.4",)),
                ("light_week", ("rn:deloads.10",)),
                ("niggle", ()),
            ),
        ),
    ),
    violation(
        "return_band_disagrees",
        ("line",),
        ("days_off", "band", "load", "set_delta", "rpe_cap"),
        ("plan apply",),
        ("rn:detraining-return.3",),
    ),
    violation(
        "block_ceiling_exceeded",
        ("week",),
        ("hard_weeks", "ceiling", "block_id"),
        ("[[decision]]", "plan apply", "program adopt"),
        ("rn:deloads.3",),
    ),
    violation(
        "hevy_template_missing",
        ("line",),
        ("exercise_id", "missing_columns"),
        ("[[exercise]]", "program adopt"),
    ),
    violation(
        "hevy_template_value_unknown",
        ("line",),
        ("exercise_id", "column", "value"),
        ("[[exercise]]", "program adopt"),
    ),
    violation(
        "load_mode_mismatch",
        ("line",),
        ("exercise_load_mode", "line_load_mode"),
        ("[[exercise]]", "plan apply"),
    ),
    violation("rotation_unconfirmed", ("week",), ("inferred_position", "source"), ("plan apply",)),
    violation("goal_missing", ("version",), (), ("goal adopt",)),
    violation(
        "priority_lifts_required", ("version",), ("emphasis",), ("goal adopt", "program adopt")
    ),
    violation("unknown_key", ("version",), ("key_path",), ("program adopt",)),
    violation("unknown_exercise", ("line",), ("exercise_id",), ("program adopt",)),
    violation("unknown_scheme", ("line", "session"), ("scheme", "param"), ("program adopt",)),
    violation("unknown_load_mode", ("line",), ("load_mode",), ("program adopt",)),
    violation("unknown_pattern", ("exercise",), ("pattern",), ("[[exercise]]", "program adopt")),
    violation(
        "unknown_muscle", ("exercise", "session"), ("muscle",), ("[[exercise]]", "program adopt")
    ),
    violation("duplicate_id", ("version",), ("session_id", "exercise_id"), ("program adopt",)),
    violation(
        "schedule_session_missing",
        ("version",),
        ("week", "weekday", "session_id"),
        ("program adopt",),
    ),
    violation("session_unscheduled", ("session",), ("session_id",), ("program adopt",)),
    violation("cadence_on_scheduled", ("session",), ("session_id", "cadence"), ("program adopt",)),
    violation("line_weeks_unscheduled", ("line",), ("week", "scheduled_weeks"), ("program adopt",)),
    violation("session_week_empty", ("session",), ("session_id", "week"), ("program adopt",)),
    violation("location_unknown", ("version", "session"), ("location",), ("program adopt",)),
    violation(
        "equipment_unsupplied", ("line",), ("equipment_kind", "location"), ("program adopt",)
    ),
    violation("rehab_in_version", ("session",), ("session_id",), ("program adopt",)),
    violation("practice_not_optional", ("session",), ("session_id",), ("program adopt",)),
    violation("coach_led_has_lines", ("session",), ("session_id",), ("program adopt",)),
    violation(
        "start_load_missing", ("line",), ("exercise_id", "rung"), ("program adopt", "plan apply")
    ),
    violation(
        "start_load_off_rack",
        ("line",),
        ("start_load", "location", "nearest_rows", "rung"),
        ("program adopt",),
    ),
    violation("no_working_sets", ("line",), ("scheme",), ("program adopt",)),
    violation("set_type_not_allowed", ("line",), ("set_type", "scheme"), ("program adopt",)),
    violation("set_groups_off_scheme", ("line",), ("scheme", "expected_shape"), ("program adopt",)),
    violation("rpe_missing", ("line",), ("scheme", "group_index"), ("program adopt",)),
    violation(
        "template_untimed",
        ("line",),
        ("exercise_id", "hevy_exercise_type", "needs"),
        ("program adopt",),
    ),
    violation("rung_exercise_unknown", ("version",), ("rung", "exercise_id"), ("program adopt",)),
    violation("ladder_too_short", ("line",), ("rungs",), ("program adopt",)),
    violation("rung_repeated", ("line",), ("rung", "previous_rung"), ("program adopt",)),
    violation(
        "advance_criterion_off_rung", ("line",), ("rung", "criterion_key"), ("program adopt",)
    ),
    violation(
        "acknowledgement_unmatched", ("version",), ("flag_key", "flag_keys"), ("program adopt",)
    ),
    violation("counted_variant_unknown", ("version",), ("lift", "exercise_id"), ("program adopt",)),
    violation(
        "counted_variant_not_exclusive", ("version",), ("exercise_id", "lifts"), ("program adopt",)
    ),
    violation(
        "record_kind_not_allowed",
        ("instance",),
        ("record_kind", "verb"),
        ("record", "checkin record"),
    ),
    violation("override_conflict", ("week", "session", "line"), ("kinds",), ("plan apply",)),
    violation(
        "reading_duplicate",
        ("instance",),
        ("reading_kind", "date", "source", "live_id"),
        ("record", "checkin record"),
    ),
    violation(
        "draft_ref_unresolved",
        ("instance",),
        ("ref", "file"),
        ("record", "checkin record", "goal adopt"),
    ),
    violation("niggle_constraint_on_resolved", ("instance",), ("niggle_id",), ("[[niggle]]",)),
)

PLAN_WARNINGS = (
    acknowledgeable_warning(
        "top_set_above_e1rm",
        ("line",),
        ("e1rm", "model", "load", "rpe_target"),
        ("rn:autoregulation.6",),
    ),
    acknowledgeable_warning(
        "no_e1rm", ("line",), ("exercise_id", "scheme"), ("rn:autoregulation.5",)
    ),
    acknowledgeable_warning(
        "carried_e1rm",
        ("line",),
        ("pre_layoff_exposure", "pre_layoff_e1rm", "factor", "carried", "expires"),
        ("rn:detraining-return.5",),
    ),
    acknowledgeable_warning(
        "increment_over_step",
        ("line",),
        ("increment", "scheme_step", "from_exposure"),
        hashed=("increment", "scheme_step"),
    ),
    acknowledgeable_warning(
        "load_too_light",
        ("line",),
        (
            "anchor_exposure",
            "logged_sets",
            "rpe_gap",
            "e1rm",
            "e1rm_exposure",
            "e1rm_date",
            "e1rm_session",
            "model_load",
            "suggested_load",
        ),
    ),
    acknowledgeable_warning(
        "load_too_heavy",
        ("line",),
        (
            "exposure",
            "logged_set",
            "authored_reps",
            "authored_rpe",
            "rpe_gap",
            "suggested_load",
        ),
    ),
    acknowledgeable_warning(
        "offgrid_anchor_ignored", ("line",), ("exposure", "logged_load", "anchor_used")
    ),
    acknowledgeable_warning(
        "anchor_load_unusable", ("line",), ("exposure", "logged_load", "anchor_used")
    ),
    acknowledgeable_warning(
        "over_rep_cap", ("exposure",), ("reps", "cap"), ("rn:autoregulation.5",)
    ),
    acknowledgeable_warning(
        "short_sleep_week",
        ("week",),
        ("short_nights", "threshold", "window"),
        ("rn:sleep-dieting.1",),
    ),
    acknowledgeable_warning(
        "stall_streak", ("line",), ("streak", "exposures"), ("rn:progression-methods §4",)
    ),
    acknowledgeable_warning(
        "rep_range_missed",
        ("line",),
        ("set_index", "reps", "range", "logged_rpe", "authored_rpe"),
    ),
    acknowledgeable_warning(
        "training_max_due",
        ("line",),
        ("training_max", "source", "rep_outs"),
        ("rn:progression-training-age.9",),
    ),
    acknowledgeable_warning(
        "rung_met",
        ("line",),
        ("rung", "next", "next_rung", "exposures"),
        ("rn:bodyweight-skill-progression.3",),
        hashed=("rung", "next"),
    ),
    acknowledgeable_warning(
        "ladder_top", ("line",), ("rung",), ("rn:bodyweight-skill-progression.3",)
    ),
    acknowledgeable_warning("held_without_effort", ("line",), ("weeks", "load", "exposures")),
    acknowledgeable_warning(
        "rpe_ceiling_unchecked",
        ("line",),
        ("cap", "clipped_load", "anchor_exposure"),
        ("rn:autoregulation.6",),
        hashed=("cap",),
    ),
    acknowledgeable_warning(
        "pin_load_capped",
        ("line",),
        ("load", "prescribed", "ceiling_kind", "rpe_cap", "ref", "outcome"),
        hashed=("load", "ceiling_kind", "rpe_cap", "ref", "outcome"),
    ),
    acknowledgeable_warning("pin_load_no_effect", ("line",), ("load", "load_mode")),
    acknowledgeable_warning(
        "unexplained_drift", ("line",), ("last_prescription", "this_prescription", "delta")
    ),
    acknowledgeable_warning(
        "session_drop_suggested",
        ("session",),
        ("reason", "evidence"),
        ByCase(
            "reason",
            (
                ("quality_stack", ("rn:concurrent-training.4", "rn:concurrent-training.5")),
                ("status_span", ()),
            ),
        ),
        hashed=("reason",),
    ),
    acknowledgeable_warning(
        "dose_under_target",
        ("week",),
        ("muscle", "target", "weekly_figures"),
        ("rn:volume-frequency.1",),
    ),
    acknowledgeable_warning(
        "lift_dose_under_target",
        ("week",),
        ("exercise_id", "target", "weekly_figures", "counted"),
        ("rn:volume-frequency.1", "rn:minimum-effective-dose.4"),
    ),
    acknowledgeable_warning(
        "session_dose_high", ("session",), ("planned_sets", "ceiling"), ("rn:volume-frequency.3",)
    ),
    acknowledgeable_warning(
        "override_persisting", ("line",), ("kind", "weeks", "plan_ids"), hashed=("kind",)
    ),
    acknowledgeable_warning(
        "light_week_shape_off_trigger",
        ("week",),
        ("proposed_shape", "plan_shape", "triggers"),
        ("rn:deloads.5", "rn:deloads.8", "rn:deloads.9", "rn:deloads.10"),
    ),
    acknowledgeable_warning(
        "light_week_unprompted",
        ("week",),
        ("hard_weeks", "ceiling"),
        ("rn:deloads.3", "rn:deloads.4"),
    ),
    acknowledgeable_warning(
        "minimum_week_floor",
        ("week",),
        ("priority_lift", "kept_sessions"),
        ("rn:minimum-effective-dose.4",),
    ),
)

ADOPT_WARNINGS = (
    adopt_warning("emphasis_off_goal", ("version",), ("goal_kind", "emphasis")),
    adopt_warning(
        "scheme_off_emphasis",
        ("line",),
        ("scheme", "emphasis", "expected_band"),
        ("rn:goal-programming §4",),
    ),
    adopt_warning("priority_lift_absent", ("priority_lift",), ("exercise_id",)),
    adopt_warning(
        "priority_lift_not_first",
        ("session",),
        ("exercise_id", "position"),
        ("rn:goal-programming §7",),
    ),
    adopt_warning(
        "dose_off_band",
        ("dose",),
        ("target_of", "target", "band", "phase"),
        ("rn:goal-programming §3",),
    ),
    adopt_warning(
        "counted_variant_off_pattern",
        ("counted_variant",),
        ("lift", "variant", "patterns", "primary_muscles"),
    ),
    adopt_warning(
        "deload_off_emphasis",
        ("version",),
        ("deload_policy", "expected_shape"),
        ("rn:goal-programming §6",),
    ),
    adopt_warning(
        "muscle_no_hard_sets",
        ("version",),
        ("muscle", "sessions_searched"),
        ("rn:volume-frequency.1",),
    ),
    adopt_warning(
        "session_over_minutes",
        ("session",),
        ("estimate", "unadjusted_estimate", "ratio", "set_times", "minutes"),
        hashed=("unadjusted_estimate", "set_times", "minutes"),
    ),
    adopt_warning(
        "session_on_unavailable_day", ("session",), ("session_id", "weekday", "available_days")
    ),
    adopt_warning("block_open_at_redesign", ("version",), ("block_id", "hard_weeks")),
    adopt_warning(
        "start_load_ignored", ("line",), ("start_load", "last_exposure_load", "exposure")
    ),
    adopt_warning("superset_rest_differs", ("session",), ("superset", "rest_values")),
    adopt_warning("session_retired", ("version",), ("session_id", "routine_id")),
    adopt_warning(
        "scheme_change_off_signal",
        ("line",),
        ("previous_scheme", "new_scheme", "signal_key", "may_schemes"),
        ("rn:progression-methods §4",),
    ),
    adopt_warning(
        "core_session_added_low_adherence",
        ("session",),
        ("session_id", "adherence", "weeks"),
        ("rn:deloads.7",),
    ),
)

OUTSIDE_WARNINGS = (
    outside_warning(
        "routine_drift",
        ("routine",),
        ("drift_class", "plan_in_force", "session_id", "changes", "diff"),
    ),
    outside_warning("workout_reappeared", ("workout",), ("noticed_at", "updated_at")),
    outside_warning("followup_due", ("instance",), ("follow_up_id", "due")),
    outside_warning(
        "followup_condition_met", ("instance",), ("follow_up_id", "condition", "value", "met")
    ),
    outside_warning("niggle_unconstrained", ("instance",), ("niggle_id", "opened")),
    outside_warning("engine_pin_dev", ("instance",), ("pinned_version", "running_version")),
    outside_warning("generated_file_drift", ("instance",), ("file", "engine_version")),
    outside_warning("remote_behind", ("instance",), ("unpushed", "why")),
    outside_warning(
        "frozen_load_off_rack", ("session",), ("week", "line", "frozen_load", "location")
    ),
    outside_warning(
        "cadence_slow",
        ("exercise",),
        ("scheme", "metric", "blocks", "may_schemes", "may", "never"),
        ("rn:training-level §2",),
        ("decision",),
    ),
    outside_warning(
        "cadence_fast",
        ("exercise",),
        ("scheme", "metric", "may_schemes", "may", "never"),
        ("rn:training-level §2",),
        ("decision",),
    ),
    outside_warning("phase_condition_met", ("instance",), ("phase_id", "condition", "value")),
    outside_warning(
        "phase_trend_off",
        ("instance",),
        ("phase_id", "target_rate", "observed_rate", "rate_units", "window"),
        ("rn:training-level §4",),
    ),
    outside_warning(
        "activity_cap_exceeded",
        ("week",),
        ("cap", "observed", "activities"),
        ("rn:running-load.5", "rn:running-load.6"),
    ),
    # validation.md scopes run_spike on "workout or activity"; activity is no scope kind.
    outside_warning(
        "run_spike",
        ("workout",),
        ("distance", "longest_30_days", "ratio"),
        ("rn:running-load.1", "rn:running-load.4"),
    ),
    outside_warning("session_near_empty", ("session",), ("date", "sets_logged", "sets_prescribed")),
    outside_warning("session_runs_over", ("session",), ("minutes", "logged")),
    outside_warning("training_max_unused", ("exercise",), ("scheme", "decision_id")),
    outside_warning("exercise_unmapped", ("workout",), ("hevy_template_id", "title")),
    outside_warning("plan_behind_program", ("week",), ("plan_id", "approved_under", "version_id")),
)

GOAL_WARNINGS = (
    outside_warning(
        "milestone_already_met", ("exercise",), ("target", "first_met", "counts_from", "reached")
    ),
)

FLAGS = Registry(
    "flags", VIOLATIONS + PLAN_WARNINGS + ADOPT_WARNINGS + GOAL_WARNINGS + OUTSIDE_WARNINGS
)
