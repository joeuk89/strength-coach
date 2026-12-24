# The closed week

What a week counted as once it has passed: its kind, the Block count it moves, the adherence it
feeds, the fatigue triggers it fired, when the check-in that closes it is due, and how a logged
workout is matched to a planned session in the first place. Every figure here is a view of the
store at a date, never stored (ADR 0018). The prescribing read of a week, the transform each
kind applies to a line before it is trained, is `prescription.md`'s; this document is the read
after the fact.

Decided on wayfinder ticket [The closed week](https://github.com/joeuk89/strength-coach/issues/38),
2026-10-31. Every threshold is an engine constant with its `rn:` citation beside it in code (ADR
0013); the citations here name the claim each constant is filled from.

## Match

The link from a workout to the planned session it fulfilled, or none.

A workout can match only a planned session whose **window** covers the workout's date:

| Cadence | Window |
| --- | --- |
| `weekly` | the planned date |
| `standing` | any day of the plan's week |
| `daily` | the day itself (each day is its own planned session) |

A session's **lines** here are the exercises frozen in the WeekPlan for it, `hold` lines
included, so a line under `swap_exercise` counts as the exercise it swapped to and no longer as
the one it swapped out. A session with nothing frozen counts its lines as authored. Each workout
matches at most one planned session; a planned session may hold several workouts, as when an
athlete splits one session across two Hevy workouts. Workouts are matched in
date order, then by Hevy start time, and each takes the first of these that applies among the
planned sessions whose window covers its date:

1. The unmatched session whose routine equals the workout's `routine_id`, whatever its window.
2. An already-matched session holding a workout on that date, whose routine equals the
   workout's `routine_id` or whose lines share an exercise with the workout. The routine wins,
   then the larger number of shared exercises, then session order. A `standing` session matched
   on another day of its week is not joined.
3. The unmatched candidate with the narrowest window: a `weekly` or `daily` session planned on
   that day before a `standing` one, so a standing session takes a workout only on a day no
   unmatched one-day session claims it. Session order breaks ties between candidates of the same
   window. A `conditioning` or `practice` session is a candidate here only when its lines share
   an exercise with the workout.

A workout none of these places is unmatched, so a second workout on a day whose one planned
session it shares nothing with stays unmatched. A routine id is a hint inside the window, never a
Match on its own: a workout logged from a routine on a day no session's window covers is
unmatched.

A matched session's figures cover all its workouts: its sets in start-time order are what the
gate and the against-the-prescription read pair against the prescription, its minutes are their
sum and its session RPE their mean working-set RPE.

A `match` Annotation naming the planned session overrides the rule for that workout (a session
logged on the wrong date, a workout the rule places elsewhere). Naming an already-matched session
adds the workout to it. Pre-cutover workouts have no Match because no WeekPlan covers them
(`cutover.md`).

### What an unmatched workout is

A workout with no Match is classed by its content:

- **Conditioning** when every logged set sits on an Exercise whose load mode is `duration` or
  `distance`. It yields an Activity view (minutes from start and end, RPE from the log or 7,
  quality when the RPE is 7 or more, rn:running-load.6) and no Exposures.
- **Lifting** otherwise. It yields Exposures (history is history; the anchor rule in
  `prescription.md` reads "same session, any session") and nothing else: it counts for no
  planned session, so it enters neither the gate nor adherence until an `add_session` override or
  a `match` Annotation claims it.
- A workout whose templates no Exercise carries yields `exercise_unmapped` and nothing else.

A matched workout yields what ADR 0010 says its session kind yields.

## Session kinds in the week

Two tiers, two denominators:

- The **gate denominator** is the planned core `lifting` and `coach_led` sessions of the week.
  Conditioning, practice and rehab never make a week hard and never fail it (ADR 0010).
- The **adherence denominator** is the planned core sessions of every kind.

A planned session on a day inside a status span (`ill`, `injured`, `travel`, `no_training`) that
was **not** trained leaves both denominators: the athlete agreed not to train that day
(rn:deloads.13, read to include illness and injury). One trained anyway counts in numerator and
denominator alike. A `cancelled` Annotation removes the session from both denominators. A session
with zero prescribed working sets (every line `hold`, or none authored) is outside the gate
denominator and neither passes nor fails (ADR 0005); it stays in the adherence denominator.

A planned session is **trained** when it has a Match, a `trained_unlogged` Annotation, or is a
coach-led session that happened (a Match, or a hand-entered Workout with no sets), and carries no
`miss_tag` Annotation. A shortened session is trained. A `miss_tag` on a matched session is the
athlete saying it did not count: the session is untrained for adherence, the week kind and the
Block count, while its workouts stay history and still yield their Exposures. A `trained_unlogged` Annotation and a hand-entered Workout also count as a
lifting exposure date for the days off that set the return band (`prescription.md`). A Miss is a planned core session whose week has closed untrained, unmoved and
uncancelled, a matched session carrying a `miss_tag` among them.

## The session gate

A trained core lifting session **passes** when at least two-thirds of its prescribed working
sets were logged and the mean logged RPE is no more than 1.5 below the mean prescribed RPE; a set
with no RPE counts as on target. A coach-led session passes when it happened. A lifting session
added by `add_session` is in the gate denominator like any other. The gate counts training stress
for the fatigue count, not whether the prescription was met (rn:deloads.11). The
against-the-prescription read (reps missed, effort off by 1.5 or more, RPE missing) is a card
figure per session and never a gate.

A matched core session with prescribed working sets and under **one-third** of them logged is
**near-empty**: the sets counted are the logged working sets paired with a prescribed one, over
every workout matched to the session, as the gate counts them. It raises `session_near_empty` on
the planned session at `checkin open`, has no session RPE, and the coach asks the athlete whether
it counted. A no is a `miss_tag` Annotation with the athlete's reason, which makes the session
untrained; with no answer it stays trained. One-third is opinion: a session that short may be a
started-and-stopped attempt rather than training, and the athlete knows which.

## A session running over

`checkin open` raises `session_runs_over` on a session whose logged minutes were over its
`minutes` in at least three of its last four trained occurrences, over the closed weeks with those
this check-in closes among them. It gives the limit and the logged minutes with their dates. An
occurrence's minutes are the sum over its workouts; one with a workout that has none is still an
occurrence, and is not counted as over. Only occurrences after the day the program last changed
that session's lines or `minutes` count, so a fix clears the warning; a workout on that day was
the session as it stood. Three of four is opinion: a habit rather than one slow day.

## Week kind

The closed week's kind is derived once the week has passed, by one precedence order; the first
that holds names the week and sets what it does to the Block count. Fractions are over the gate
denominator after the exclusions above.

| Order | Kind | Holds when | Block count |
| --- | --- | --- | --- |
| 1 | `light` | the plan in force carried `light_week` | the Block closes; count 0 |
| 2 | `return` | the athlete's gap between their last lifting workout before the week's first lifting workout and that workout is over 10 days | the Block closes; count 0 |
| 3 | `break` | every planned core lifting and coach-led session was untrained on a status-span day, so the gate denominator is empty | paused |
| 4 | `minimum` | the plan carried `minimum_week` | paused |
| 5 | `one_off` | the plan carried `one_off_week` | paused |
| 6 | `hard` | at least 75 % of the gate denominator passed the gate | +1 |
| 7 | `missed` | under 50 % of the gate denominator was trained | the Block closes; count 0 |
| 8 | `partial` | otherwise: 50 to 75 % trained, or 75 % or more trained with under 75 % passing | paused |

Citations: 75 % and 50 % are rn:deloads.2; the paused kinds are rn:deloads.13; `return` is a
whole-week layoff, so a line in a return band while the athlete kept training other lifts does
not make the week `return`, and the 10-day edge is the first return band's (`prescription.md`).
A week with nothing planned at all is `partial`. `illness` is not a closed-week kind: an `ill`
span prorates the denominators like any span, and the per-line illness transform stays
`prescription.md`'s.

The **ordinary** kinds are `hard`, `partial` and `missed`: a week the program ran as authored,
however it went. The other five are disrupted weeks.

### The Block

The Block is a run of weeks under one hard-week ceiling (glossary). Its count is the number of
`hard` closed weeks since it opened. It opens at a `redesign` adoption or the week after a week
that closed it, and closes by a `light`, `return` or `missed` closed week or by a `redesign`
version (ADR 0015); paused weeks leave the count where it was. `wave_531` reads the count mod 3
(`prescription.md`); `block_ceiling_exceeded` reads it against the version's
`hard_weeks_ceiling` (`validation.md`); `cadence_slow` reads closed hard Blocks (`goals.md`).

## Adherence

Trained over the adherence denominator, summed across the last four **ordinary** closed weeks
inside the trailing eight calendar weeks. Fewer than four ordinary weeks in that lookback is
`insufficient`. The eight-week cap is the engine's opinion: adherence from before a month-long
break says nothing about the athlete now.

| State | Figure | Reader |
| --- | --- | --- |
| `ok` | 80 % or more | none |
| `watch` | under 80 % | `adopt`: a version adding a core session raises `core_session_added_low_adherence` (rn:deloads.7) |
| `low` | under 70 % | the `check-in` skill's Judge presents a smaller schedule with the same weekly hard sets per muscle (rn:deloads.6); no code |
| `insufficient` | fewer than four ordinary weeks | none |

Optional sessions never enter adherence; their done-count is a streak on the card.

## Fatigue triggers and the light-week proposal

Four triggers, read over the check-in's window:

| Trigger | Holds when | Source |
| --- | --- | --- |
| readiness | the check-in's `readiness` is `poor`, given at `checkin open`; with none given the trigger does not hold | the Check-in row (`check-in.md`) |
| RPE drift | a compound lift's logged RPE was 1 or more over target on 2 or more working sets in each of two consecutive exposures, each set against its own prescription with none extra, heavier, longer or with more reps, after an earlier steady exposure at the prescription, outside deload, light and return work | rn:autoregulation.4 |
| niggle | a Niggle status event `aggravated` inside the window, or a niggle still `aggravated` on the window's first day | Niggle events |
| Short-sleep week | the check-in's `sleep` answer is `poor`, given at `checkin open`, or at least 4 of the 7 calendar nights ending the day before the check-in measured under 7 hours, with at least 4 of those nights measured; one trigger when both hold, and its evidence says which did: `reported_poor`, the short nights' dates or both; with no answer and no nights it does not hold | the Check-in row (`check-in.md`) and Sleep nights; 7 hours is rn:sleep-dieting.1, 4 of 7 and the 4-night floor are opinion |

Two triggers in one window **propose** a light week; one is a **watch** (rn:deloads.5). Under 3
completed hard weeks nothing is proposed and the card says `skipped (<n> hard weeks)`
(rn:deloads.4). The count reaching the version's `hard_weeks_ceiling` proposes whatever else is
true (rn:deloads.3; `block_ceiling_exceeded` holds the plan to it).

The proposed **shape**: the version's `[deload]` policy (sets cut, load held), plus a load cut
when the ceiling, RPE drift or a niggle fired, and none when readiness or sleep alone did
(rn:deloads.8 to .10; the policy's own numbers are `program.md`'s). The cut is
`prescription.md`'s. The coach takes the light week on the plan, restating the policy's
`set_cut_pct`, `load_cut_pct` or `rpe_cap` for the week with a reason where the proposal or
their judgement says so; `light_week_shape_off_trigger` and `light_week_unprompted` judge the
plan against this proposal (`overrides.md`).

A proposal **stands** until the next plan carries a `light_week` override or a `decline_ceiling`
Decision is written after it; `status` reports a standing one as "light week or deload pending".
Two triggers with no light week taken is the coach's call and raises nothing.

## Dose

Per muscle, the fractional hard sets delivered in the closed week (direct 1, indirect 0.5; a
hard set is a working set above RPE 5, rn:volume-frequency.2, rn:proximity-to-failure.5) against
the version's target, and the mean over the trailing four ordinary weeks. The card carries it;
`plan draft` raises `dose_under_target` when delivered dose is under target in at least three of
the trailing four ordinary weeks (rn:volume-frequency.1; three of four is opinion) and
`session_dose_high` when a planned session exceeds 11 fractional sets (rn:volume-frequency.3). `progress` keeps its block-boundary
view.

Per priority lift, the hard sets of the lift and of its counted variants (`program.md`, "Dose and
deload"), one each, from the same exposures the per-muscle figure reads, against the version's
per-lift target. The card carries it beside the muscle rows; `plan draft` raises
`lift_dose_under_target` on the same three-of-four rule. The disrupted-week floor
(`minimum_week_floor`) counts a variant's planned hard sets toward the lift's two.

In a rotation week that leaves a line out (`program.md`, **Line weeks**), these three warnings
count the line's authored hard sets as delivered, up to what the week's other authored sets leave
short of the target (for the floor, of the lift's two). Sets missed on the lines that did run
still count against it. The figures shown stay the delivered ones.

## Activity rules

Three rules, each a code; the rest of the old activity layer is gone (ADR 0004 amended).

| Rule | Code | Where |
| --- | --- | --- |
| Quality bouts (session RPE 7 or more) capped at 2 a week, runs and conditioning together | `activity_cap_exceeded` | outside a plan, history |
| A run over 1.10 times the longest run in the previous 30 days, judged only once 14 days of activity history exist before it | `run_spike` | outside a plan, history; clears when the week closes |
| A planned quality conditioning session within 24 hours before a planned heavy squat or hinge session (a working set at RPE 7 or above, or 6 reps or fewer with no RPE), or on the same day as any lifting session with under 6 hours between. The rule reads only planned sessions with a day (`weekly` and `daily`); a `standing` session is outside it on either side, and its stacking is judged from the logged Activity | `session_drop_suggested`, reason `quality_stack` | plan draft |

Citations: rn:running-load.5 and .6; rn:running-load.1 and .4; rn:concurrent-training.4 and .5.
Dropped: the warning on each conditioning session in a light week, the "sleep debt" reason (the
Short-sleep week trigger covers it) and the 43+ re-test (ADR 0005 already says it is not a rule).

## The weekly sheet

`pages/week.md` lists the sessions the plan in force plans, derived from the version in force
when the plan was approved exactly as the closed week derives them, a dropped session left out.
A frozen prescription row whose (date, session) that derivation no longer plans is never lost:
it renders after the derived sessions, in date then session order, marked as not in the current
derivation. A plan with no version in force at its approval renders its frozen rows alone the
same way.

## When a check-in is due

| Tier | Due when |
| --- | --- |
| light | today minus the newest `current` Check-in's `date` is at least `[athlete].checkin_cadence_days` (default 7). With no row, from the first approved WeekPlan's Monday plus the cadence minus one day |
| deep | 42 days since the newest `current` row with `tier = deep` (rn:deloads.12), or a light week newly proposed, or a `redesign` version adopted since that row, or the previous check-in was a catch-up, or a next step newly met or a `stall_streak` newly open on a priority lift since that row; suppressed by a `defer_deep_review` Decision until its date |

The 42 days are the longest gap: the last two rules bring the deep check-in forward (ADR 0014).

- A next step is **newly met** when the day its condition was met (`goals.md`, **Next steps**), or
  the day the step was set if that is later, is after the last deep row's date.
- A stall is **newly open** when the day the lift first stalled at a level it has not beaten since
  is after that date: the day of the third flat exposure (`prescription.md`, **Stalls**) at that
  level. A dip and the climb back leave the day alone, though the stall may end and open again, so
  one plateau brings one deep check-in forward. Only what ends the stall steps (`goals.md`, **Stall
  steps**), such as a gain, moves it, to the day the next stall opens. So a lift that drops
  a long way and stalls again below its old level brings no early deep check-in; the 42 days still
  do.
- With no deep row yet, both count from the first approved WeekPlan's Monday, as the 42 days do.

`checkin open` and `status` give every reason that holds as `reasons`:

| `reason` | `about`, `on` |
| --- | --- |
| `longest_gap`, `light_week_proposed`, `redesign`, `after_catch_up` | none |
| `next_step_met` | the follow-up, the day it was newly met |
| `stall_opened` | the lift, the day it first stalled at a level it has not beaten since |
| `asked_for` | none; on the card only, where `--tier deep` raised a light check-in |

A **catch-up** is a check-in whose window is longer than 10 days; its deep tier is deferred to
the next check-in by the same test. `checkin open --tier deep` is honoured on a catch-up, since
the flag only raises the tier.

The first Check-in's `window_start` is the first approved WeekPlan's Monday, or the `date` itself
with no plan; the record file may set `window_start` on the first row only, which is how the
cutover check-in names the old instance's final week (`cutover.md`). Every later window starts
the day after the previous `current` row's `window_end`.

A week is **closed** when a `current` Check-in's window covers its Sunday.

## Which verb reports which outside-plan code

| Verb | Codes |
| --- | --- |
| `checkin open` | `phase_trend_off`, `phase_condition_met`, `followup_due`, `followup_condition_met`, `niggle_unconstrained`, `cadence_slow`, `cadence_fast`, `training_max_unused`, `activity_cap_exceeded`, `run_spike`, `session_near_empty`, `session_runs_over` |
| `import`, and every verb that pulls first (`verbs.md`, "The pull") | `routine_drift`, `workout_reappeared`, `exercise_unmapped` |
| `status` | `engine_pin_dev`, `generated_file_drift`, `remote_behind`, `plan_behind_program`, and every code standing |
| `publish` | `remote_behind`, when its push fails |
| `program adopt` | `plan_behind_program`, when the version it records leaves this week's plan in force behind |
| `plan draft` | `frozen_load_off_rack` (ADR 0021), `followup_condition_met`, and any of the above that bears on a line (`validation.md`) |
