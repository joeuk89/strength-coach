---
name: plan-week
description: The week's prescription. Use when a check-in has closed a week, when a light or
  constrained week is agreed, or when a midweek change is needed, such as a session moved,
  dropped or added, a line swapped, a place away from home. Also /plan-week.
---

## Read first
The profile, once. The plan Draft from `coach plan draft` with its flags: each line carries its
prescription, the steps that derived it and its change from last week. Judge the lines that
carry a flag or an override; show the rest as they stand. The summary lists each flag code
with its count and keys; to read one code's flags with their messages, run
`coach query flags --draft <path> --code <code>`, or `--full` for every flag.
Last week's lines beside what was logged, sets and RPE against the prescription, come from
`coach query against --week <a date in last week> --off`.

## Ask
State the week for confirmation: the rotation position, the day each session falls on, where
each is trained, and any light, minimum or one-off week already agreed. Ask only what the Draft
cannot know: a day lost, a trip, a lift that hurts today. One message; follow up only for a gap
that blocks the plan.

## Judge
Every answer is an override with its reason, an override Decision, or an Acknowledgement with
its reason. A load the engine derived is never retyped. Fill each warning's stub
or delete it; after adding overrides, `coach plan draft --refresh <path>` adds their flags. A
warning recurring unchanged takes a standing `leave_warning` Decision, its key undated.
- **Stalls.** `stall_streak` wants `hold`, `restate_sets` or `swap_exercise`, chosen by the
  emphasis. Under hypertrophy, read dose against target: a flat line early in a block wants sets,
  late it wants the deload. On a priority lift, answer with its current stall step, not a choice of
  the three. `stall` in `coach progress` gives it: the newest taken, or `next` once due. `check`
  holds the line, `sets` restates them, and the later ones are the program version's. `falling`:
  settle recovery first. `holding`: hold.
- **Rungs.** `rung_met`: the standing rung met its criterion and the next is offered. Ask the
  athlete in training terms; on their yes record a `ladder_rung` Decision naming the next rung,
  reason `progress`, or acknowledge the warning with the reason to hold. Never move a rung by
  an override or in `cues`. `ladder_top`: the last rung is met; acknowledge it with the reason
  and take the line's next step to the program version.
- **Missed reps.** `rep_range_missed`: the sets fell short of the range or ran past the RPE.
  Hold the load and look again next week, or restate the sets when the athlete says the range is
  wrong for them now.
- **Dose.** `dose_under_target`: a muscle has run under its target. Find the misses behind it
  before adding sets; then restate the sets on a line that trains it. `lift_dose_under_target`
  is the same for a priority lift, its counted variants included: restate the sets on the lift
  or on a variant it counts. `session_dose_high`: one session carries too much; move a line's
  sets to a lighter day or drop a line, the accessories first, never the priority lifts.
- **Fatigue.** When the check-in proposed a light week, take it as a `light_week` override,
  restating its cut or RPE cap with a reason where the triggers say so, or decline it with a
  `decline_ceiling` Decision and the reason. `light_week_shape_off_trigger` and
  `light_week_unprompted` name where the week departs from the proposal: acknowledge with the
  reason or change the week. A watch is a note for next week, not a lighter one. On a priority
  lift, read fatigue against its RPE cap; under maintenance, nothing weekly matters beyond the
  recovery ceilings.
- **Sessions.** `session_drop_suggested` names its reason: a status span, or a stack of hard
  work on one day. Answer with `drop_session` or `move_session`, the optional sessions first.
  A constrained week is a `minimum_week` that keeps what matters; a session somewhere else is
  `relocate_session`, a week away a `one_off_week`.
- **Persisting overrides.** `override_persisting` has three answers and none happens on its own:
  promote the override into a new program version, extend it with an override Decision and an
  until date, or leave it with an Acknowledgement and meet it again next week. Promote what the
  athlete will keep doing; extend what has an end in sight.
- **Illness.** A line's illness cap names its end. When the athlete has not said how long they
  need at reduced effort, ask, and record their answer as the span's cap end; never infer it.
  A changed answer midweek is recorded again and the week replanned.
- **Pins.** `pin_load_capped`: a recovery ceiling lowered a pin or left it with no effect.
  Lower the pin to the prescribed load, remove it, or acknowledge the warning with the reason.
  `pin_load_no_effect`: the line bears no load. Remove the pin.
  `load_too_light`: offer its suggested load; on the athlete's yes pin it, or the load they name,
  and acknowledge the warning. Never invent the load.
  `load_too_heavy`: the last top set was too heavy, so the load holds. Ask whether it was a one-off,
  unless the check-in's notes say. If not, pin the suggested load and acknowledge the warning; if
  so, only acknowledge it and the load repeats.
- **Rack.** `frozen_load_off_rack`: a load in the plan in force is gone from the location's
  rack. Say which planned loads move and to what, each load from the Draft.
- **Next steps.** `followup_condition_met`: a move agreed for later is ready. It takes no
  acknowledgement. Ask the athlete; on their yes make the move, in the program version when it
  changes the program, and record the follow-up `resolved`, or `deferred` or `dropped` on a no.
- **Drift.** `routine_drift`: the athlete changed a routine in Hevy. Its changes name the
  session, the exercise, the set and the planned and found values. Keep the change with the
  athlete's reason, or let this week's plan replace it; ask them which, in those words, when
  the reason is not plain.

## Explain
What the week is for in one sentence, then each session as the athlete will live it. Explain a
changed line by its emphasis: under hypertrophy, last week's reps at the authored RPE from the
steps; on a priority lift, the e1RM and what the scheme makes of it; under maintenance, held.
Every load and change comes from the Draft or the dry run; never retype one. Say each change
and its reason in plain words. Lines with no flag and no override are shown, not explained.

Run the verb's dry run and tell the athlete what it will record, every load quoted from it and
nothing of the system named; they say yes before the verb records it.

Once their records are written, end with `coach publish`; that yes covers it, so do not ask again.
If nothing was recorded, skip it. On `remote_behind`, tell the athlete in plain words that their
records are saved here but not backed up.

## Verbs
`coach status`, `coach plan draft`, `coach plan apply`, `coach progress`, `coach query`,
`coach record`, `coach publish`
