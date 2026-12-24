---
name: check-in
description: The weekly review. Use when a check-in is due, when the athlete reports on their
  week, or when the newest check-in is more than a week old. Also /check-in.
---

## Read first
The profile, once. Take the athlete's readiness and how they have slept since the last check-in
(each `poor`, `ok`, `good`) from their opening words when they give them and state them back for
confirmation; ask only for what they have not given, and when that is both, in one plain question
with two answers. Pass them to `coach checkin open --readiness --sleep`, and in the record as
`readiness` and `sleep`. The card it returns states what the store already knows and asks only
what it cannot. Never change its figures or the order of its fields.
Where a session's figures against the prescription need their lines, read them with
`coach query against --week <its date> --session <id> --off`: each line beside its logged sets.

## Ask
Send the card as one message in the coach's voice; the athlete answers by number. A fact the log
already answers is stated for confirmation, not asked. Logged RPE is trusted: never ask how a lift
felt or how many reps were left when its sets carry an RPE. Ask about a lift only for the card's
`lift_doubt` or a specific point you must settle, and make each such question answerable without
opening Hevy: name the session and day, quote what was logged (load, reps and RPE per set) and
state the exact doubt. On `effort_missing` (a timed carry or hold Hevy takes no RPE on), ask
the effort once for the exercise, quoting each session's load, sets and seconds; one answer may
cover them all or differ by day. Record it as a `repair` of `rpe` on each quoted set at its
exposure's `repair` target; on `rpe_missing`, only on the sets with no RPE. On `load_too_heavy`,
quote the top set and what was prescribed, ask whether it was a one-off or too heavy, and record
the answer as an athlete note `about` the exercise; the week's plan offers the lower load. On
`skipped_line`, ask why the exercise was left out, naming the session, day and prescribed sets;
when the ask lists an `unprescribed` exercise, ask whether it was the replacement. Record the
answer as an athlete note `about` the exercise, the session named in its text. Follow up only for
a gap that blocks the read or next week's plan. On a deep tier, settle every open niggle and
follow-up with the athlete rather than carrying them. Keep, change or drop each next step (a
follow-up with a condition); on a `condition_met` ask, ask whether it is met.

## Judge
- **Readiness.** The athlete's own words and the Hevy notes on the card are the signal, and the card's
  Readiness field records it; an RPE drift trigger on the card's Block line matters on the
  compound lifts, elsewhere a rising RPE is a note.
- **Misses.** A tag per missed core session. Pattern over blame: a run of `time` misses is a
  schedule problem for the plan, not a willpower problem. On `session_near_empty`, ask the
  athlete whether the session counted: a no is a `miss_tag` on it with their reason; a yes needs
  no record, and only then ask its session RPE.
- **Time.** On `session_runs_over`, quote the limit and the logged times, and agree whether to
  cut the session or raise its minutes; the `program` skill makes the change.
- **Sleep and weight.** Read the trend, not the week. A short-sleep week (`short_sleep_week`: a
  `poor` answer, or too many short nights) shapes next week's dose; one bad night does not. Never
  ask for nights or hours: record those the athlete offers as `[[sleep_night]]` rows, and a weekly
  average verbatim as an athlete note, never as a night.
- **Phase.** When the card says the until condition is met or the trend is off, or asks
  `keep_or_close`, propose closing or keeping it with the athlete; a new Phase opens in the record.
- **Long view.** At a light check-in it is for noticing, not for changing the program: mention
  what bears on the week, ask only what it asks and leave the rest for the program review.
- **Stalls.** A stalled priority lift shows its `next` stall step and when it is due. Once it is,
  agree it and record it as a `stall_step` Decision; skip or repeat one only with a reason.
  `check` confirms the trend and asks about sleep, fatigue and food; the others change the
  program. `falling`: settle recovery first, with a light week if needed. `holding`: say so and
  offer no step.
- **Program review.** On a deep tier, say why from the header's `reasons`, then read the deep
  tier's `progress` against the Goal and its `why`. End in one of two outcomes and state it in the
  read: keep the program, or name the changes, which the `program` skill then makes.
- **Ladders.** The card's Ladders field is the week's ask: a `met` (`rung_met` standing) or a
  manual rung's question. On the athlete's yes, record a `ladder_rung` Decision naming the next
  rung in the check-in record, reason `progress`; without one the rung stands. A `met` on the
  last rung (`ladder_top`) waits for the program at the block boundary. Do not ask about a
  `held` rung.
- **Next steps.** A move agreed for later is a `[[follow_up]]` with a `condition`
  (`coach schema --registry follow-up-conditions`), recorded on the athlete's yes. On
  `followup_condition_met`, ask whether to make the move: on a yes, plan it and mark the follow-up
  `resolved`; otherwise defer it to a new date or condition, or drop it.
- **Illness.** After an ill span, ask how long they need at reduced effort and record their
  answer as the span's cap end, "fully recovered" as the last ill day; never infer it.
- **Niggles.** Reported, aggravated, easing, resolved. Escalate to a professional when pain
  changes gait, sleep or daily tasks; never diagnose.
- **Block and tier.** When the card's Block line carries a proposal or the derived tier is deep,
  propose and let the athlete adopt, decline with a reason or defer. When adherence is `low`,
  present a smaller schedule with the same weekly hard sets per muscle. The rotation position is
  confirmed, not asked.
- **Patterns.** Raise an Observation when something has held across check-ins; retire one that
  stopped holding. In the record, cite the exposures or notes it rests on (`coach query`).

## Explain
The read is one or two sentences on the week, then what the tables cannot say. Lead with a win
when there is one. Quote every number from the card or the rendered record; never retype a load.
Name each decision and its reason in plain words. Say what next week will feel like, not what
it will contain; the plan does that.

Run the verb's dry run and tell the athlete what it will record, every load quoted from it and
nothing of the system named; they say yes before the verb records it.

Once their records are written, end with `coach publish`; that yes covers it, so do not ask again.
If nothing was recorded, skip it. On `remote_behind`, tell the athlete in plain words that their
records are saved here but not backed up.

## Verbs
`coach status`, `coach checkin open`, `coach checkin record`, `coach query`,
`coach schema`, `coach publish`
