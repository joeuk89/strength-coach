# Validation: flags, their keys and how a warning is left

A flag is a violation or a warning. Its identity is the condition it states, never the words that
describe it, so rewording a message or re-deriving a plan cannot move it. A violation is cleared
only by changing the fact behind it through a verb (ADR 0005). A warning is left by a typed,
reasoned Acknowledgement that lives on the WeekPlan, or on a Decision when the coach wants it to
outlast the week.

Decided on wayfinder ticket [Flag identity and lifecycle](https://github.com/joeuk89/strength-coach/issues/23),
2026-10-27. The hard and warning conditions are ADR 0005's; Hevy's are ADR 0011's; the drop
warnings are ADR 0010's; the frozen-load warning is ADR 0008's as ADR 0021 restates it. Amended 2026-10-31 by
[Verb, hook and validation amendments](https://github.com/joeuk89/strength-coach/issues/43):
`plan_not_current` dropped, `frozen_load_off_snapshot` moved outside the plan,
`generated_file_drift`, `draft_ref_unresolved` and `niggle_constraint_on_resolved` registered,
every outside-plan code given its raising verb and clearing fact, and a Decision's calendar-free
scopes widened to `exercise` and `version`. Amended again the same day by
[Who owns the athlete's kit](https://github.com/joeuk89/strength-coach/issues/49): the import-age
warning is Hevy's alone, `frozen_load_off_snapshot` is `frozen_load_off_rack` raised by `plan draft`, and
stale kit tables are the setup refusal `kit_tables_stale`, not a flag (ADR 0021). Amended
2026-11-01 by [Pull before the check-in](https://github.com/joeuk89/strength-coach/issues/169):
the import-age warning goes, since every verb that reads workouts pulls first (ADR 0011), and
the three import codes are raised by every pulling verb as well as `import`.

## Severity

Two severities, fixed per code: `violation` and `warning`. There is no `info`: anything the old
system reported at that level is either a warning the coach should judge or a figure on a
rendered page, not a flag. There is no coaching mode and no run-mode downgrade (ADR 0004: no
feature toggles); the structural warnings the old mode softened are ordinary warnings, left with
a reason like any other. No code changes severity at runtime: where the old system emitted one
code at two severities (planned versus logged volume), the registry holds two codes or one.

## Identity

The key of a flag is `(code, scope)`. Nothing else enters it.

- **Code**: a registry name, `[a-z][a-z0-9_]*`, one condition per code.
- **Scope**: the typed target the condition is about. Scope kinds and their refs:

| Kind | Ref | Raised on |
| --- | --- | --- |
| `week` | Monday date | a WeekPlan as a whole |
| `session` | Monday date, session id | a planned session |
| `line` | Monday date, session id, exercise id | one line of a planned session |
| `exposure` | Hevy workout id, exercise id | a logged exposure a line derives from |
| `routine` | Hevy routine id | a Routine map row at import |
| `workout` | Hevy workout id | a workout version at import |
| `instance` | none | the instance itself (setup, pins, snapshots) |
| `version` | program version id | a program version at adopt (ADR 0014) |
| `dose` | program version id, dose target (`per_muscle` or the `[dose.lift]` lift id) | one dose target of a program version at adopt |
| `priority_lift` | program version id, priority lift exercise id | one priority lift of the Goal at a program version's adopt |
| `counted_variant` | program version id, lift id, counted variant exercise id | one variant in a `[dose.lift]` lift's `counts` at adopt |
| `exercise` | exercise id | one exercise across blocks, for cadence signals and milestones (ADR 0014) |

Two flags with the same code on the same scope cannot exist: a code states one condition per
scope, so the key is a key. The exceptions are `program adopt`'s, since a ladder line's rungs share
its scope: one scope holds `hevy_template_missing` once per exercise, `hevy_template_value_unknown`
once per exercise and bad column, `equipment_unsupplied` once per equipment kind,
`start_load_missing` and `start_load_off_rack` once per rung, and `rung_repeated` once per
repeated pair. `goal adopt`'s `milestone_already_met` is another: once per milestone on the
exercise. Each carries the same key, and the params tell them apart. The message is display only
and is never stored. The params (the facts of the condition: a streak length, a ceiling and its
kind, a drift class) ride alongside the key and are hashed separately; they are condition facts only, never derived display numbers that move with rounding.

The key renders as one string, the one key grammar every document uses:
`code@<scope kind>:<ref parts joined by />`, the kind alone when the scope has no ref. A dated
scope (`week`, `session`, `line` on a WeekPlan) leads with the Monday; the calendar-free form
(the same scopes at `program adopt`, and on a Decision, below) drops it:

```
stall_streak@line:2026-11-03/upper-a/bb_overhead_press
block_ceiling_exceeded@week:2026-11-03
scheme_off_emphasis@line:a-sat-pull/pull_up
routine_drift@routine:3f9d2c7e-1b44-4a0e-8d55-c6a1e2b7f904
engine_pin_dev@instance
dose_off_band@dose:pv-2/bb_deadlift
priority_lift_absent@priority_lift:pv-2/pull_up
counted_variant_off_pattern@counted_variant:pv-2/pull_up/lat_pulldown
```

That string is what the agent writes in a Draft to acknowledge a warning and what `--fields`
filters on. The params hash is a separate field, never part of the string. Refs inside params
and evidence use `schema.md`'s ref grammar, which is separate from this key.

## One Flag shape everywhere

Every violation and warning, in the envelope's `warnings[]` or in a plan result's `violations[]`
and `warnings[]`, is the same object:

```json
{
  "key": "stall_streak@line:2026-11-03/upper-a/bb_overhead_press",
  "code": "stall_streak",
  "severity": "warning",
  "scope": {"kind": "line", "week": "2026-11-03", "session": "upper-a", "exercise": "bb_overhead_press"},
  "params": {"streak": 3, "exposures": ["exposure:b7e2c1a0-5d3f-4e8a-9c21-7f0a4d6b9e13/bb_overhead_press", "exposure:0c4a9e61-2f7b-4d13-b8e0-5a3d7c2f1e88/bb_overhead_press", "exposure:9a1f6d3b-7e25-4c60-a2d4-e8b5f0c3a716/bb_overhead_press"]},
  "params_hash": "sha256:…",
  "rn": "rn:…",
  "message": "OHP has stalled for 3 exposures at 42.5 kg",
  "left": null
}
```

`rn` is the citation of the constant that raised the flag: `rn:<note>.<n>` (a claim of a claims
note) or `rn:<note> §<n>` (a section of a prose note), `research-notes.md`'s two forms, or
`null` when a code rests on none (a Hevy shape, a pin, a number this framework chose). It sits outside `params` and the hash, so a note
renumbered or a citation added moves no key. It is the ref an `against_research` Decision or a
coach's explanation quotes; a running agent reads no note (ADR 0020). Rendered pages link it to
the note at the pinned engine tag.

`left` is `null` or `{because, text, source: "weekplan" | "decision", evidence: [...]}`. A
violation's `left` is always `null`: the shape has the field so one renderer serves both, and a
contract test holds that no verb declaration accepts a violation key as an acknowledgement.

## Leaving a warning

A warning is left by an **Acknowledgement**, a record of `{key, params_hash, because, text,
evidence}`. The `because` categories are the override's (pain, kit, stall, fatigue, schedule,
athlete request, coach judgement, progress); the text is the coach's voice, unpoliced; evidence refs are
optional (niggle, exposure, check-in). `plan apply --dry-run` refuses an acknowledgement with no
`because`.

In the plan Draft an acknowledgement is an `[[acknowledge]]` table, which names the key as `flag`,
as `program.md` and `overrides.md` show. The engine writes each `[[flag]]` table at the top of the
Draft, or under the `[[session.line]]` the flag is about, one for every flag the dry run can raise,
the second-week flags and `hevy_template_missing` included. For each warning a WeekPlan can leave,
it also writes an `[[acknowledge]]` stub with `flag` and `params_hash` copied from that warning
and `because` and `text` empty. The agent fills the two in, or deletes the stub. A stub left with
both empty is ignored on read, so the warning stays unacknowledged and never blocks; one with
only one of them filled is refused like any entry missing it. A filled entry:

```toml
[[acknowledge]]
flag = "offgrid_anchor_ignored@line:2026-11-02/lower/bb_back_squat"
params_hash = "sha256:…"
because = "kit"
text = "The 121 was a mislabelled plate."
evidence = ["niggle:n-0001"]  # optional
```

- **Overrides raise flags.** An override added to the Draft can raise a warning the Draft did
  not carry (a `pin_load` more than a row up raises `increment_over_step`). `plan draft --refresh
  <path>` re-derives the Draft in place, keeping its overrides, position and filled entries and
  adding the new flags with their stubs (`verbs.md`).
- **Home.** The agent writes acknowledgements in the plan Draft next to the overrides. They freeze
  onto the WeekPlan at approval and show at the approval prompt as "left warnings" with their
  reasons, beside the overrides.
- **Not leaving it.** A warning the agent does not acknowledge stays in the envelope and at the
  approval prompt for the athlete to see. Approval still proceeds: warnings never block. "Must
  read but may leave" means the athlete always sees what the coach left and why, or that it was
  left unexplained.
- **Binding.** An acknowledgement matches a flag when the key matches and the params hash is
  unchanged. A stall streak growing from 2 to 3 changes the hash, so the warning returns fresh
  and must be judged again.
- **No inheritance.** A superseding WeekPlan in the same span inherits nothing: `plan apply --dry-run`
  reports a warning as left only if the Draft acknowledges it or a Decision covers it. Re-planning
  midweek restates the acknowledgements, which the agent does by starting the Draft from the
  current plan's export (`query flags` and `query lines`, `verbs.md`). No judgement is carried silently into a plan the
  coach did not look at.

### Longer than a week

An acknowledgement on a WeekPlan dies with that week: if the condition holds next week the
warning returns and the coach judges it again. When the coach wants it quiet for longer (the old
`repeated_decline` walk and the adherence suppression windows, which the parity checklist
replaced with a snooze date), the acknowledgement is a **Decision** of kind `leave_warning`: the
same `{key, params_hash, because, text, evidence}` plus an until date. The validator treats the
warning as left while the Decision is in force and the params hash is unchanged. A warning that
recurs unchanged each week hashes only its standing facts, never the latest exposure, a dated ref
or a week count, so the Decision keeps matching while the condition stands; the registry rows
below name the params each such hash covers.

A Decision names one full key, never a bare code: the coach cannot silence `session_dose_high`
everywhere for a block. A pattern that holds across lines earns a program change or an override
Decision, not a blanket silence. Because a Decision outlives any one week, its key uses the
calendar-free form of the scope: `session` and `line` refs without the Monday date (`session id`,
`session id / exercise id`); `exposure`, `routine`, `workout`, `instance`, `exercise` and
`version` refs are already calendar-free, so a `leave_warning` may name a cadence signal
(`cadence_slow@exercise:bb_bench_press`, `goals.md`) or an adopt warning on a version; a `week`
scope cannot be the target of a Decision. The validator matches a Decision's key against the
dated scopes that resolve to it.

### Never deleted

No acknowledgement is deleted. A WeekPlan's are superseded with the plan; a Decision's ends by
its until date or is retired with a reason. Both stay readable in the ledger.

## Warnings outside a plan

Warnings the validator does not raise on a plan have no acknowledgement path. Each is raised by
one verb, reported in that verb's envelope `warnings[]` and by `status` while it stands, shown on
the next plan's warnings where it bears on a line, and clears only when the fact behind it
changes through its own verb. This table is the whole list; `week.md` restates the raising
verbs:

| Code | Raised by | Clears by |
| --- | --- | --- |
| `routine_drift` (ADR 0011) | `import` and every pulling verb (`verbs.md`). The comparison ignores a note's `Next:` line on both sides, since the engine derives it: an edit to that line alone is not drift. A push's read-back verify still compares it | an override on the next WeekPlan, or the next push overwriting it |
| `workout_reappeared` (ADR 0011) | `import` and every pulling verb | a `match` or `void` Annotation on the new version |
| `exercise_unmapped` (`cutover.md`) | `import` and every pulling verb | an `[[exercise]]` record that maps or declares the Exercise |
| `frozen_load_off_rack` (ADR 0021) | `plan draft` | the next WeekPlan, whose loads freeze on the current rack (`plan apply`); a frozen load never re-rounds (ADR 0008) |
| `followup_due` | `checkin open` | a Follow-up event (kept, deferred, resolved, dropped) |
| `followup_condition_met` | `checkin open`, `status`, `plan draft` | a Follow-up event (deferred, resolved, dropped), or a `kept` giving it another condition or a due date |
| `niggle_unconstrained` | `checkin open` | a Niggle constraint or close, through a `[[niggle]]` record (`verbs.md`) |
| `cadence_slow`, `cadence_fast` | `checkin open` | the signal no longer holding, or a version giving the exercise another scheme; left by a `leave_warning` Decision |
| `phase_trend_off` | `checkin open` | the observed rate back inside the band, or the Phase closing |
| `phase_condition_met` | `checkin open` | the Phase closing (`goal adopt` or a check-in file) |
| `training_max_unused` | `checkin open` | retiring the Decision, or a version giving the exercise a scheme that reads it |
| `activity_cap_exceeded`, `run_spike` | `checkin open` | history; the week closing |
| `session_near_empty` | `checkin open` | a `miss_tag` Annotation on the planned session (the athlete said it did not count), or the check-in that reviews it with none (it counted) |
| `session_runs_over` | `checkin open` | a version changing the session's lines or `minutes`, or the session back inside its `minutes` (`week.md`, "A session running over") |
| `engine_pin_dev` (ADR 0007) | `status` | `coach upgrade` on a release build, the only writer of `[engine]`; `init` refuses to write a `.dev` pin (`verbs.md`) |
| `generated_file_drift` (ADR 0007, 0013) | `status` | `coach upgrade` regenerating the file |
| `remote_behind` | `publish` when its push fails, and `status` while the upstream lacks a commit (`verbs.md`, "The push") | the next `publish` whose push works |
| `plan_behind_program` | `status`, and the `program adopt` whose version creates it (its dry run included) | a superseding WeekPlan for the week through `plan apply`, or next week's WeekPlan approved under the version in force; it reads only the current week, so it also ends with the week |

A milestone reached is a `progress` figure, not a code (`goals.md`), so nothing here can only
clear by time.

`milestone_already_met` is not in the table because it never stands: `goal adopt` says it once, in
its own envelope and its dry run's, and `status` does not repeat it.

## Violations

No verb and no flag writes around a violation. `plan apply --dry-run` (the only plan check, `verbs.md`) reports every violation per
scope in one envelope and refuses approval while any stands anywhere in the plan. Each code in
the registry names the verb or record that clears it; a contract test holds that every
violation code has one (ADR 0005's consequence), so no constraint can exist that the agent cannot
lawfully change the fact behind.

## Code registry

The v1 codes, drawn from ADR 0005, 0008, 0010, 0011, 0014 and 0015 (`program.md`). Later tickets add a code only by adding
a row here; a contract test holds that every code the engine emits is in this table. The
tables carry the registry's `rn` column, the citation each flag's `rn` field is filled from
(ADR 0020); `coach schema --registry flags` prints it. Where a code rests on several constants
the column names the citation per case. `null` marks a code that rests on no research: a shape,
a pin, or a number this framework chose, which `research-notes.md` lists as opinion.

### Violations

| Code | Scope | Params | Cleared by | `rn` |
| --- | --- | --- | --- | --- |
| `load_off_grid` | line | load, implement, location, nearest grid loads | a `pin load` override on a grid value; a kit change in `coach.toml` or in `kit/` through the `kit` skill (ADR 0021) | `null` |
| `recovery_ceiling_exceeded` | line | ceiling kind (niggle: raised on a `pin load` above a niggle's `load_cap` or `no_added_load`; a pin over a return band is `return_band_disagrees`, one an RPE ceiling lowers is `pin_load_capped`), ceiling, prescribed load, ref | a `[[niggle]]` record (close, or an event with a smaller constraint set); a lower `pin load` | by ceiling kind: return band rn:detraining-return.3, illness rn:detraining-return.4, light week rn:deloads.10, niggle `null` |
| `return_band_disagrees` | line | days off, band, load, set delta, RPE cap | removing or correcting the conflicting override so the band, load, set delta and RPE cap derive together; no override waives the band | rn:detraining-return.3 |
| `block_ceiling_exceeded` | week | hard-week count, ceiling, block id | a `decline_ceiling` Decision, a `light_week` override, or a `redesign` version | rn:deloads.3 |
| `hevy_template_missing` | line | exercise id, missing columns | an Exercise with a `hevy_template_id`, or one with all four template columns so `plan apply` can create the template; an Exercise that has the id never needs the other three (`cutover.md`). Raised only when `coach.toml` has a `[hevy]` table: without Hevy no template is needed and the plan is approved on its numbers alone (ADR 0006) | `null` |
| `hevy_template_value_unknown` | line | exercise id, column, value | a value from the column's registry (`hevy-exercise-types`, `hevy-equipment` or `hevy-muscle-groups`), listable with `coach schema --registry`. Raised under the same conditions as `hevy_template_missing`, once per exercise and present column outside its registry | `null` |
| `load_mode_mismatch` | line | exercise load mode, line load mode | editing the Exercise or the line's `pin load` | `null` |
| `rotation_unconfirmed` | week | inferred position, source | the agent confirming the rotation position in the Draft | `null` |
| `goal_missing` | version | none | `goal adopt` | `null` |
| `priority_lifts_required` | version | emphasis | a Goal with priority lifts, or a different emphasis | `null` |
| `unknown_key` | version | key path | removing the key from the program Draft, or moving a first rung's `start_load` to the line, as the message says (`program.md`, "Start loads") | `null` |
| `unknown_exercise` | line | exercise id | an `[exercise.<id>]` declaration in the Draft, or a library id | `null` |
| `unknown_scheme` | line, session | scheme name, param | a registry scheme and its params | `null` |
| `unknown_load_mode` | line | load mode | a glossary load mode | `null` |
| `unknown_pattern` | exercise | pattern | a `patterns` registry name on the exercise, in the Draft or an `[[exercise]]` record | `null` |
| `unknown_muscle` | exercise, session | muscle | a `muscles` registry name on the exercise or in `estimated_sets` | `null` |
| `duplicate_id` | version | session id or (session, exercise); a rung exercise counts once per line | unique ids; merging the duplicate lines | `null` |
| `schedule_session_missing` | version | week, weekday, session id | a session with that id, or removing the slot | `null` |
| `session_unscheduled` | session | session id | a slot in a rotation week, or a `cadence` | `null` |
| `line_weeks_unscheduled` | line | the week named, the weeks that schedule the session | naming only weeks that schedule the session, or removing `weeks` | `null` |
| `session_week_empty` | session | session id, week | a line that runs in that week, or removing the slot | `null` |
| `cadence_on_scheduled` | session | session id, cadence | removing the cadence | `null` |
| `location_unknown` | version, session | location | a `[location.<name>]` in `coach.toml` | `null` |
| `equipment_unsupplied` | line | equipment kind, location | mapping the kind in the location's `implements` (`instance.md`), or another location or exercise | `null` |
| `rehab_in_version` | session | session id | removing it; a rehab session is raised on a niggle | `null` |
| `practice_not_optional` | session | session id | `tier = "optional"` | `null` |
| `coach_led_has_lines` | session | session id | removing the lines or the `estimated_sets` | `null` |
| `start_load_missing` | line | exercise id; the rung index on a ladder rung after the first | a `start_load` on the line, or on the `swap_exercise` override that put the exercise there, raised only with no Exposure of the exercise anywhere, the same rule at adopt and in `prescribe`; or a `start_load` on the rung, which adopt asks of a load-bearing rung whatever its exercise's history | `null` |
| `start_load_off_rack` | line | start load, location, two nearest rows; the rung index on a ladder rung after the first | a start load on a rack row | `null` |
| `no_working_sets` | line | scheme | a working group, or `hold` | `null` |
| `set_type_not_allowed` | line | set type, scheme | a permitted type (`test` is never authored: a max attempt is a `working` single) | `null` |
| `set_groups_off_scheme` | line | scheme, expected shape | working groups that fit the scheme's registry row (`program.md`) | `null` |
| `rpe_missing` | line | scheme, group index | an `rpe` on the working group the scheme's row requires it on, a rung's included | `null` |
| `template_untimed` | line | exercise id, its `hevy_exercise_type` (null when unknown), the type the scheme needs (`weight_duration`) | an exercise on a `weight_duration` template, or another scheme (`program.md`, ADR 0026) | `null` |
| `rung_exercise_unknown` | version | rung index, exercise id | an `[exercise.<id>]` declaration in the Draft, or a library id (`program.md`, "Schemes") | `null` |
| `ladder_too_short` | line | rung count | a second rung, or another scheme | `null` |
| `rung_repeated` | line | rung index, the previous rung's index | a rung that differs from the one before it in `sets`, `cues` or `start_load` (the line's on the first rung); only neighbours are compared (ADR 0025) | `null` |
| `advance_criterion_off_rung` | line | rung index, criterion key | a criterion key the rung can read: `reps` on a reps rung, `duration_s` on a duration rung, `manual` alone | `null` |
| `acknowledgement_unmatched` | version | the first stale flag key, every stale flag key in Draft order | removing the stale `[[acknowledge]]` entries | `null` |
| `counted_variant_unknown` | version | lift, exercise id | an `[exercise.<id>]` declaration in the Draft, a library id, or removing it from the lift's `counts` (`program.md`, "Dose and deload") | `null` |
| `counted_variant_not_exclusive` | version | exercise id, the lifts counting it | the exercise in one lift's `counts` only, and no priority lift in any | `null` |
| `record_kind_not_allowed` | instance | record kind, verb | moving the table to the file that may carry it (`verbs.md`: an Observation only in a check-in file) | `null` |
| `override_conflict` | week, session, line | the two kinds | removing one of the two overrides (`overrides.md`) | `null` |
| `reading_duplicate` | instance | reading kind, date or night, source, the live row's id | withdrawing one of the two rows in the Draft (`schema.md`, `check-in.md` "Correcting") | `null` |
| `draft_ref_unresolved` | instance | the `@` ref, the file | a `key` on a record in the same file, or the stored id (`verbs.md`, "A Draft-local key") | `null` |
| `niggle_constraint_on_resolved` | instance | niggle id | removing the constraint rows from the `resolved` event; a resolved niggle binds nothing (`prescription.md`) | `null` |

### Warnings on a plan (acknowledgeable)

| Code | Scope | Params | `rn` |
| --- | --- | --- | --- |
| `top_set_above_e1rm` | line | e1RM, model, load, RPE target | rn:autoregulation.6 |
| `no_e1rm` | line | exercise id, scheme | rn:autoregulation.5 |
| `carried_e1rm` | line | pre-layoff exposure ref, pre-layoff e1RM, band factor, carried value, expiry date (`prescription.md`, **The carried e1RM**) | rn:detraining-return.5 |
| `increment_over_step` | line | increment, scheme step, from exposure; the params hash covers the increment and the scheme step only | `null` |
| `load_too_light` | line | anchor exposure ref, the anchor's logged working sets (load, reps, RPE), the mean RPE gap, the e1RM with its exposure ref, date and session, the model load, the suggested load (the e1RM fields, model and suggestion null with no e1RM; `prescription.md`, **A line too light**) | `null` |
| `load_too_heavy` | line | the exposure ref, its logged top set (load, reps, RPE), the authored reps and RPE, the RPE gap (a set short of its reps with no RPE read as RPE 10), the suggested load (`prescription.md`, **A line too heavy**) | `null` |
| `offgrid_anchor_ignored` | line | exposure ref, logged load, anchor used | `null` |
| `anchor_load_unusable` | line | skipped exposure ref, logged load, anchor used (`start_load` or the older exposure's ref) | `null` |
| `over_rep_cap` | exposure | reps, cap | rn:autoregulation.5 |
| `short_sleep_week` | week | short nights, threshold, window | rn:sleep-dieting.1 |
| `stall_streak` | line | streak length, exposure refs (all on or after the latest redesign's adoption date; `prescription.md`, **Stalls**) | rn:progression-methods §4 |
| `rep_range_missed` | line | set index, reps, range, logged RPE, authored RPE | `null` |
| `training_max_due` | line | training max, decision id or `start_load`, the three rep-out counts | rn:progression-training-age.9 |
| `rung_met` | line | `rung` the standing rung (from 1), `next` the next rung's exercise id, `next_rung` its index, `exposures` the qualifying exposure refs (`prescription.md`, the `exercise_ladder` row); the message names the next rung by its label (ADR 0025); the params hash covers `rung` and `next` only, so a further qualifying exposure leaves an acknowledgement or `leave_warning` standing until the rung moves | rn:bodyweight-skill-progression.3 |
| `ladder_top` | line | `rung` the ladder's last: on an `exercise_ladder` its index, raised instead of `rung_met` when the last rung's criterion holds; on an `assistance_ladder` its load and load mode (`{"load": 10, "load_mode": "band"}`), raised when the anchor exposure is a hit on it, so an acknowledgement or `leave_warning` stands until the last rung's load changes | rn:bodyweight-skill-progression.3 |
| `held_without_effort` | line | weeks, the held load, the exposure refs (`prescription.md`, **A load held unread**) | `null` |
| `rpe_ceiling_unchecked` | line | cap, clipped load (as the rack step leaves it, the load the line prescribes), anchor exposure ref; on an `assistance_ladder` raised only with no logged RPE, or on the first rung with rungs still owed, when the message gives the logged RPE, the cap and the rung (`prescription.md`, **RPE ceilings**); the params hash covers the cap only | rn:autoregulation.6 |
| `pin_load_capped` | line | the pinned load, the prescribed load (as the rack step leaves it), ceiling kind (illness, light week, niggle: the RPE ceiling that lowered the pin; a return band's is `return_band_disagrees`), RPE cap, ref (the niggle, else none), outcome (`no_effect` when the line prescribes what it would without the pin, else `reduced`); the params hash covers every param but the prescribed load | `null` |
| `pin_load_no_effect` | line | the pinned load, the line's load mode (`bodyweight`, `duration` or `distance`: the line bears no load for the pin to set) | `null` |
| `unexplained_drift` | line | last prescription, this prescription, delta | `null` |
| `session_drop_suggested` | session | reason (`status_span`, `quality_stack`; `week.md` defines the stack), evidence refs; the params hash covers the reason only | `quality_stack` rn:concurrent-training.4 and .5; `status_span` `null` |
| `dose_under_target` | week | muscle, target, the four weekly figures (`week.md`) | rn:volume-frequency.1 |
| `lift_dose_under_target` | week | priority lift, target, the four weekly figures, the counted variants (`week.md`) | rn:volume-frequency.1, rn:minimum-effective-dose.4 |
| `session_dose_high` | session | planned fractional sets, ceiling (`week.md`) | rn:volume-frequency.3 |
| `override_persisting` | line | kind, weeks, plan ids; the params hash covers the kind only | `null` |
| `light_week_shape_off_trigger` | week | proposed shape, the plan's shape, triggers | rn:deloads.5, .8 to .10 |
| `light_week_unprompted` | week | hard-week count, ceiling | rn:deloads.3 and .4 |
| `minimum_week_floor` | week | priority lift, kept sessions | rn:minimum-effective-dose.4 |

### Warnings on a program version at adopt (acknowledgeable, frozen on the version)

| Code | Scope | Params | `rn` |
| --- | --- | --- | --- |
| `emphasis_off_goal` | version | goal kind, emphasis | `null` |
| `scheme_off_emphasis` | line | line scheme, emphasis, expected band (`goals.md` names the band per emphasis) | rn:goal-programming §4 |
| `priority_lift_absent` | priority_lift | exercise id | `null` |
| `priority_lift_not_first` | session | exercise id, position among the lines carrying a working group | rn:goal-programming §7 |
| `dose_off_band` | dose | muscle or lift, target, band, phase | rn:goal-programming §3 |
| `counted_variant_off_pattern` | counted_variant | lift, counted variant, the two patterns, the two primary muscle lists | `null` |
| `deload_off_emphasis` | version | deload policy, expected shape | rn:goal-programming §6 |
| `muscle_no_hard_sets` | version | muscle, sessions searched | rn:volume-frequency.1 |
| `session_over_minutes` | session | estimate, unadjusted estimate, ratio (`program.md`, "Adopt"), `set_times` (each line's set groups as count, work and rest seconds), `minutes`; the hash covers the unadjusted estimate, `set_times` and `minutes`, so a new workout moving the ratio leaves an acknowledgement standing and a changed set, rest or limit asks again | `null` |
| `session_on_unavailable_day` | session | session id, weekday, `[athlete].available_days` | `null` |
| `block_open_at_redesign` | version | block id, hard weeks so far | `null` |
| `start_load_ignored` | line | start load, last exposure load, exposure ref | `null` |
| `superset_rest_differs` | session | superset label, rest values | `null` |
| `session_retired` | version | session id, routine id if mapped | `null` |
| `scheme_change_off_signal` | line | previous scheme, new scheme, signal key or none, `may_schemes` (`goals.md`, **Response to a cadence signal**) | rn:progression-methods §4 |
| `core_session_added_low_adherence` | session | session id, adherence, weeks counted (`week.md`) | rn:deloads.7 |

### Warnings on a Goal at adopt (said once)

| Code | Scope | Params | `rn` |
| --- | --- | --- | --- |
| `milestone_already_met` | exercise | target, the first date in all history that met it, `counts_from`, the date the milestone reads as reached or null (`goals.md`, **Milestone**) | `null` |

### Warnings outside a plan (clear by fact)

| Code | Scope | Params | `rn` |
| --- | --- | --- | --- |
| `routine_drift` | routine | class (structural, load), plan in force, session id, the changes (each with field, exercise id, set, planned and found value, a load in athlete units), diff summary | `null` |
| `workout_reappeared` | workout | tombstone noticed at, new version `updated_at` | `null` |
| `followup_due` | instance | follow-up id, due date | `null` |
| `followup_condition_met` | instance | follow-up id, condition, the value that met it, the day it was met (`goals.md`, **Next steps**) | `null` |
| `niggle_unconstrained` | instance | niggle id, opened | `null` |
| `engine_pin_dev` | instance | pinned version, running version | `null` |
| `generated_file_drift` | instance | file (`CLAUDE.md` or `.claude/settings.json`), engine version that generated it | `null` |
| `remote_behind` | instance | number of unpushed commits, why the push failed (`null` from `status`, which tries none) | `null` |
| `frozen_load_off_rack` | session | week, line, frozen load, location | `null` |
| `cadence_slow` | exercise | scheme, the scheme's metric (resets, stall streak or e1RM slope), blocks, `may_schemes`, `may`, `never` (the per-scheme condition and the switching table's row, `goals.md`) | rn:training-level §2 |
| `cadence_fast` | exercise | scheme, the scheme's metric (exposures at top of range, or exposures the one-row cap bound), `may_schemes`, `may`, `never`; raised only on `double_progression` and `top_backoff` | rn:training-level §2 |
| `phase_condition_met` | instance | phase id, condition, value | `null` |
| `phase_trend_off` | instance | phase id, target rate, observed rate, rate units, window | rn:training-level §4 |
| `activity_cap_exceeded` | week | cap, observed, activity refs; history, so it has no acknowledgement path and clears when the week closes | rn:running-load.5 and .6 |
| `run_spike` | workout or activity | run distance, longest in the previous 30 days, ratio; history, clears when the week closes (`week.md`) | rn:running-load.1 and .4 |
| `session_near_empty` | session | date, working sets logged, working sets prescribed; a matched core session under one-third of its prescribed working sets (`week.md`, "The session gate"; the one-third is opinion) | `null` |
| `session_runs_over` | session | `minutes`, `logged` (the date and logged minutes of each of the last four trained occurrences; `week.md`, "A session running over") | `null` |
| `training_max_unused` | exercise | scheme, decision id | `null` |
| `exercise_unmapped` | workout | Hevy template id, title; a view over logged sets whose template id no Exercise carries, so an `[[exercise]]` record mapping or declaring the Exercise clears it for every version at once (`cutover.md`) | `null` |
| `plan_behind_program` | week | plan id, the version in force when the plan was approved (or none), the version in force now; raised while the current week's plan in force was approved before the version in force was recorded and no plan for next week was approved under it, so the hash moves only with the plan or the version | `null` |

### Codes pending other tickets

Settled by [The closed week](https://github.com/joeuk89/strength-coach/issues/38): volume
undershoot is `dose_under_target`, session volume high is `session_dose_high`, the run spike is
`run_spike`, same-day lift and quality activity is `session_drop_suggested` with reason
`quality_stack`, and `milestone_reached` is no code but a `progress` figure. The "choose the
load" state is `start_load_missing` on a swapped line and the cardio cap is
`activity_cap_exceeded` (`overrides.md`). The priority lift floor unplaceable (`minimum_week_floor`),
double-progression mismatch (`rep_range_missed`) and infeasible RPE target
(`rpe_ceiling_unchecked`) already have their rows.

## Contract tests

- Every code the engine emits is a row in this registry, at the registry's severity and scope.
- Every violation code names a clearing verb or record, and that verb exists in the verb set.
- No verb declaration accepts a violation key as an acknowledgement.
- Rewording a message changes no key and no params hash: a fixture plan validated under two
  renderers reports identical keys.
- An acknowledgement whose params hash no longer matches is reported as not left.
- Every `rn` in the registry resolves to a current claim in a research note (the ref test of
  ADR 0004 covers the registry as well as code).
