# Weekly prescription: how last week's exposures move this week's dose

Spec for wayfinder #26, decided 2026-10-31. The decision behind the pipeline is ADR 0017; the
pure function and the freeze at approval are ADR 0003; the hard and warning line is ADR 0005;
the schemes that exist are `program.md`'s; the override kinds are `overrides.md`'s; the
rounding and the ladder are ADR 0008's. Flag codes raised here are rows in `validation.md`.
Nouns are in `GLOSSARY.md`.

The shape in one paragraph: for every line of every planned session, `prescribe` picks one
**anchor exposure**, lets the line's scheme move the dose from it, applies the plan's line
override and any override Decision in force, applies **one** cut (the return band or the light
cut), then the niggle constraints, the RPE ceilings, the safety ceiling and the rack, and finally
derives the warm-ups. Each step is recorded as a **derivation step** (step, from, to, cause), so the agent
reads why a line landed where it did instead of a prose rationale. The rule never writes a
number the agent did not ask for: it holds and warns where the old engine guessed.

## What prescribe is handed

`prescribe` is a pure function of one immutable **prescribe request**, assembled by the shell
(`plan draft`, `plan apply --dry-run`) from the store for the planned date. This list is the
only place the request is stated; the ADRs that name `prescribe` point here (ADR 0003, 0005,
0016, 0017). The request is rebuilt on demand and never stored: the approved WeekPlan freezes
the prescriptions and their derivation steps, not the inputs (ADR 0003). It is a code type, not
a glossary noun.

| Input | Read by |
| --- | --- |
| the Program version (the form with its filled `[dose]`, `[deload]` and session `minutes`) | every step; the scheme's hit test reads the authored groups |
| the Exposures | the anchor, e1RM, days off, stalls |
| the plan's typed overrides | step 2, the week override before any line derives |
| the Decisions in force on the planned date: `override`, `safety_ceiling`, `training_max`, `ladder_rung`, each with the date it was recorded on | steps 3, 7, the `wave_531` scheme and the `exercise_ladder` standing rung |
| the open Niggles' constraint rows | step 5 |
| the status spans (`no_training`, `ill`) | which sessions derive; days off; the illness cap |
| the rack snapshot per location (ADR 0008) | steps 7 and 8, every load step |
| the Block's hard-week count | the `wave_531` wave |
| the latest redesign's adoption date | stalls (none before it count) |
| the version's own adoption date | an `exercise_ladder`'s first rung's start |
| the last matched Activity per conditioning session | the session schemes |
| the planned date | everything dated |

Never in the request: a WeekPlan (ADR 0005), the Goal or the Phase (ADR 0014), the profile,
a Weigh-in. The goal reaches the week only through the version it shaped; a bodyweight line
carries no load, so nothing here reads bodyweight.

## The anchor exposure

Per line, in this order:

1. The newest Exposure of the line's exercise **in the same session id**, skipping any
   exposure matched to a planned session in a `light_week` (deload logs are never a baseline).
   A return-week exposure is kept, including one from a line that took the return band inside
   a light week: the return week's logs are the baseline for the week after (ADR 0005: no 43+
   re-test rule).
2. If none in the last 90 days (two Blocks at the default ceiling; opinion): the newest exposure
   of the exercise in **any** session (a redesign with new session ids, a swap, a new line of an
   exercise already trained).
3. If none: the line's `start_load` (or the `swap_exercise` override's) and the scheme's
   opening position (`program.md`, the scheme table). A load-bearing line with neither is
   `start_load_missing`.

A lifting or rehab line never anchors on an Exposure from a workout matched to a conditioning
session, by any step, and the e1RM window below never reads one: those sets anchor their own
session's lines and nothing else (ADR 0010). A conditioning line's `hold` anchors within its own
session by step 1, and with no history of its own falls through to steps 2 and 3 as any line.

On a line in a rack mode (`total`, `per_hand_x2`, `single_implement`), steps 1 and 2 also skip
an exposure with no working set at a positive load (a logging gap, such as a carry logged at 0):
it has no usable anchor load, so the next older exposure anchors, and with none, step 3 applies.
The line warns `anchor_load_unusable` naming the newest skipped exposure, its logged load and
the anchor used. Under assistance 0 is a real load (no assistance) and is never skipped. The
skipped exposure still counts as a day trained: days off per lift read its date as before.

e1RM is always exercise-wide: the best qualifying point in the 42 days before the planned date
(one Block at the default ceiling, rn:deloads.3; the window is opinion), every session included.
A qualifying set has 12 or fewer reps to failure, reps plus 10 minus RPE (rn:autoregulation.5).
A newer exposure with more than 12 reps to failure at or above that point's load invalidates it
until a newer qualifying point exists.

**The anchor's load.** The anchor's top working load, as logged. A logged load that is not a row
of the session location's rack is replaced by the nearest row **at or below** it, and the line
warns `offgrid_anchor_ignored` naming both. A historical load never defines the grid. A zero
logged load on a line in a rack mode never anchors (the skip above), so it never snaps to the
rack's bottom row.

**Band loads.** The weight logged on a `band` exercise is the band's load, in athlete units.
Which way it runs depends on the line's scheme. On an `assistance_ladder` it is assistance: a
smaller number is harder, and every rule here for assistance holds for it. The top working load
is the least assistance logged (on a line with back-offs, by its top group), a load cap is a floor, and nothing cuts it but the rungs. On
every other scheme it is resistance: a bigger number is harder. A read of the exercise off any
one line (`query exposures`, the check-in card's top set, the best set, a milestone) takes it as
assistance when a line of the version in force has the exercise on an `assistance_ladder`. A band
load gives no e1RM.

The scheme and the cuts move a band load only between the bands the session location lists
(`instance.md`):

- **Bands listed**, on every scheme but the two ladders: the list is the line's rack, with every
  rounding rule here. A step-up goes to the next band; a return band, light cut or `linear` reset
  goes to the heaviest band at or under its target, or the lightest where none is. A start load,
  pin or logged load off the list is off the rack like any other.
- **No bands listed**: nothing says which band is next, so a hit, a return band, a light cut and a
  `linear` reset all hold the band. The set cut and the RPE cap still apply, and nothing is raised.
- **On the ladders**, listed or not, the list is never read. An `assistance_ladder` moves by its
  rungs alone. No cut changes the load of an `exercise_ladder`'s band rung, since the engine cannot
  tell whether that band helps or resists; the steps back, the set cut and the RPE cap still apply.

**Days off per lift** = `max(layoff, exposure age − usual interval)`, where the layoff is the
gap since the last lifting exposure of any kind (coach-led counts), the usual interval is the
median of the lift's last four gaps clamped to 7–14 days (opinion), and 10 days of grace apply
before a lift counts as decayed (the band with no change, rn:detraining-return.3). `no_training` status spans count as days off. A `trained_unlogged`
Annotation on a planned session, or a hand-entered Workout with no sets (`week.md`), counts as a
lifting exposure **date** for every line of that session: it resets the layoff and those lifts'
exposure age, carries no load and never anchors. Nothing else moves days off.

For a line that states `weeks` (`program.md`), the usual interval is at least the longest gap the
schedule leaves between two dates that train its exercise, in any lifting session and with the
rotation wrapping round. The time between its scheduled weeks is then never days off, however long
the rotation; a layoff, or an exposure older than that gap, still counts.

**What the hit test compares against.** `prescribe` cannot see any WeekPlan (ADR 0005), so a
scheme judges the anchor against the **program version's authored** reps, range and RPE for the
line, as amended by an override Decision in force on the exposure's date. A past plan's
`restate_sets` or `pin_load` does not enter the test. Two shared rules:

- Fewer working sets logged than the authored count: not a hit, hold, no flag (the check-in's
  against-the-prescription report says so). Extra logged sets are ignored.
- A logged set with no RPE counts as on target, except on a timed line (`timed_load`, a duration
  rung), where an exposure with no stored effort is unread. In the e1RM it yields a lower bound.

## The move, per scheme

Every step in load is at most **one rack row** on the session location's rack for the
exercise's equipment kind (grid increment at a grid location). No scheme has an `increment`.
No scheme changes the set count: sets come from the version, a `restate_sets` override or the
cut.

| Scheme | Reads from the anchor | Hit | Move on a hit | Under | Over |
| --- | --- | --- | --- | --- | --- |
| `double_progression` | reps and RPE per working set | every working set reached the top of its range at or under the authored RPE | load to the next rack row; reps back to the bottom of the range | hold load and range | a set at RPE ≥ authored + 2, or below the bottom of the range: hold and warn `rep_range_missed`. The rule never cuts |
| `linear` | reps per working set at the anchor load | every working set at the authored reps at or under the authored RPE | load to the next rack row | a short attempted set is a **miss**: hold. A set never logged is incomplete, not a miss | see **Stalls**: the second consecutive miss at one load resets |
| `hold` | nothing | | the authored sets at the anchor load (`start_load` with no anchor) | | |
| `timed_load` | seconds per working set at the anchor load, and the stored effort: the highest RPE on those sets, logged or repaired (`check-in.md`) | every authored working set logged at or over the authored `duration_s` at the anchor load, and the stored effort at or under the authored RPE | load to the next rack row | a set short of the seconds, an effort over the target, or no stored effort: hold. A set with no RPE is unread here, not on target, since its template takes none | none: a step down is the coach's |
| `assistance_ladder` | reps and RPE per set on the current rung, the top group's alone on a line with back-offs (below) | every working set read at the group's reps at or under its RPE | one rung up (less assistance); on the last rung hold and warn `ladder_top` | hold the rung | hold the rung and warn `rep_range_missed` on a set at RPE ≥ the group's RPE + 2 |
| `exercise_ladder` | the standing rung (below), its exercise's ordinary exposures that count on the rung (from the day after its Decision, below), its `start_load` on a load-bearing rung | the rung's advance criterion (`program.md`) on its run of the newest exposures; on a duration rung an exposure with no stored effort, logged or repaired (`check-in.md`), does not count towards it | never moves: warn `rung_met` naming the next rung, or `ladder_top` on the last; a `manual` rung raises neither | hold the rung | hold the rung |
| `top_backoff` | the exercise's best e1RM in the window, or the carried e1RM while it binds (**The carried e1RM**, below) | not a hit test: the top load is `load_for(e1RM, reps, rpe)` of the top group (the first working group, `program.md`) rounded down, **capped at one rack row above the heaviest top load in the e1RM window (the anchor's included; while the carried e1RM binds, the pre-layoff heaviest top × the band factor too)**, and held after a top set that was too heavy (**A line too heavy**, below); every later working group is a back-off at `pct_of_top` of the top, rounded nearest | | no e1RM in the window and no carried e1RM: hold the anchor's top load and warn `no_e1rm` | a top set logged above the model raises the e1RM; nothing else |
| `wave_531` | the current `training_max` Decision (`start_load` until one exists), the Block's hard-week count and the last rep-out | the wave is `hard weeks completed in the block mod 3`; loads are the wave's percentages of the training max rounded down; the last working set is open | | a rep-out below its wave's reps: warn `rep_range_missed` | after the third wave is logged at one training max: warn `training_max_due` with the three rep-out counts. The rule **never** moves the training max; the agent records a `training_max` Decision: the published step, 2.5 kg upper body or 5 kg lower body, in athlete units (rn:progression-training-age.9), or about 10 % down (rn:progression-methods §4) |

Citations: `timed_load` is this framework's (opinion, ADR 0026); `double_progression` rn:progression-training-age.2; `linear` rn:progression-training-age.3;
`assistance_ladder` and `exercise_ladder` rn:bodyweight-skill-progression.3; `top_backoff` rn:progression-training-age.6
and .8, rn:autoregulation.1; `wave_531` rn:progression-training-age.9. The one-row cap, the
"RPE 2 over" test and `load_for` rounding down are this framework's (opinion). The catalogue
behind the registry is rn:progression-methods §1 and §2.

Notes:

- The one-row cap on `top_backoff` is a rule, not a warning: a bigger jump is the model
  over-reading one great day. Because every scheme's own step is at most one row,
  `increment_over_step` fires only on a `pin_load` more than one row above the anchor, and not
  on one at or under a `load_too_light` suggestion (below). After a
  return week the cap counts from the pre-layoff heaviest top scaled by the band, so the line
  gets back to its pre-layoff level in about one week rather than one row a week.
- `top_backoff` reads the **best** point in the window, so one bad day short of **A line too
  heavy** (below) never drops the top set; only a recovery ceiling or the window expiring lowers
  it.
- When the e1RM moves the `top_backoff` top (the one-row cap does not bind), the `scheme` step
  records `cause = e1rm <exposure ref>`, the exposure the e1RM came from (the pre-layoff one
  while the carried e1RM binds), and the line's `change` ends with it (below). When the cap
  binds, the cause records the e1RM and the model load it discarded:
  `one_row_cap, e1rm 215.83 from <exposure ref>, model 175`. A top kept down by a load not yet
  completed cleanly (**A line too heavy**, below) records the same with `load_unproven`.
- An `assistance_ladder` line may carry a back-off group after its top group (`program.md`). The
  top group stands on the rung. The back-offs are prescribed `back_off_rungs` rungs easier (more
  assistance) than the bounded top, stopping at the first rung and never harder than the top. A
  log does not name a set's group, so the top group is read from the first logged working sets,
  one per top-group set. The rung, the climb, the hold, `rep_range_missed`, `ladder_top` and the
  stall read those sets alone; a logged back-off moves nothing. Text that names one load for the
  line (the approval prompt, the Hevy note) names the top group's, and the frozen back-off group
  carries `back_off` so it can. Two groups a `restate_sets` puts on a line authored with one both
  stand on the rung.
- With no next rack row (a band at the top of its ladder, a dumbbell rack's heaviest pair) a
  hit holds and the step records `cause = rack_top`; the agent swaps or the version changes.
- A `test` single is never authored; the deload policy prescribes it in a light week, below.
- A `hold` override replaces the scheme's move only: the cut, constraints and
  ceilings still apply to a held line.
- Conditioning sessions carry a session scheme and read the last matched Activity:
  `emom_density` at or under `rpe_target` → `minutes + minutes_step` up to `minutes_cap`, then
  one rep per exercise up to `reps_cap`; over target → hold. `circuit_rounds` → one round up to
  `rounds_cap`, then reps. No Activity → the params as authored. Their lines run `hold`. An
  exercise whose line is off that rotation week is left out of the reps.
- An `exercise_ladder` line stands on the rung its `ladder_rung` Decision names (`overrides.md`),
  or the first with none, and prescribes that rung's exercise, cues and working group (ADR 0023),
  and on a load-bearing rung its load (`program.md`, **Start loads**; ADR 0025).
  The rung's start is the Decision's date, or the version's adoption for the first rung. From a
  Decision's date, exposures count from the day after it: neither carries a time of day and the
  workout that earned the climb is often logged that day, so a session trained on the new rung on
  that date does not count. From adoption they count on the date itself, since no earlier rung
  earned the first. The load, the criterion and `stall_streak` read only the standing rung's
  exercise's exposures that count: ordinary ones (light-week and return-band exposures skipped)
  from the rung's start, in the session or unmatched. Exposures on another rung's exercise, on
  its own before they count, or from a week a return band stepped the line back, count for
  nothing, so two rungs may share an exercise (ADR 0025). The line's key
  stays its first rung's exercise for every flag and override; the prescription and history
  matching carry the standing rung's. A
  light week holds the rung with its sets cut. The climb is the agent's: a `ladder_rung` Decision
  after the athlete's yes.

## A line too light

The one-row step stands, so a line far under what the athlete can lift climbs slowly. The
engine says so and suggests the jump; the athlete agrees or names another load, and the coach
pins it. A `double_progression`, `linear` or `top_backoff` line in a rack mode with an anchor
exposure warns `load_too_light` when either holds:

- the mean of logged minus authored RPE over the anchor's working sets, paired in order with the
  authored working sets and counting only pairs that carry both, is 1.5 or more under. An anchor
  from a week a return band capped the line's RPE is not read this way.
- the rack row nearest the model load is more than one rack row above the prescribed load. The
  model load is `model_load` of the line's e1RM (exercise-wide, every session included, the
  carried e1RM while it binds) for the top working group's reps, the top of a range, at its RPE,
  before any rack. The prescribed load is the scheme's own move on the rack, before the cut and
  the ceilings.

Both thresholds are opinion: the 1.5 is the session gate's slack (`week.md`), one number the
engine reads as effort well off the authored RPE, and the one row matches the scheme's step.

The params carry the anchor's logged sets, the e1RM with its source exposure (date, session),
the model load and one suggested load: the rack row nearest the model load, no heavier than any
safety ceiling. With no e1RM the warning still raises on the RPE gap, with no model and no
suggestion. A line a return band cuts raises none: the carried e1RM is its catch-up, and a pin
above the band is `return_band_disagrees`.

The warning never moves a load and never changes the anchor: another session's exposure is
evidence only. The coach answers with `pin_load`. A pin at or under the suggested load needs one
acknowledgement, of this warning, and raises no `increment_over_step`; a pin above it raises
`increment_over_step` as before. The pin is bounded like any other: an RPE ceiling still lowers
it and warns `pin_load_capped`. The warning recurs each week until neither condition holds.

## A line too heavy

A top set that was clearly too heavy is asked about, not acted on: only the athlete knows whether
it was a one-off. A `top_backoff` line in a rack mode reads its newest ordinary exposure
(light-week and return-week exposures skipped, and any with no working set at a positive load) in
the **same session id**, no older than the anchor's 90 days. Its top set, the first set at the heaviest working load, is too heavy when it is
short of the authored reps, or its RPE is 1.5 or more over the authored RPE. A set short of its
reps with no RPE is read as RPE 10; one with every rep and no RPE is on target. The 1.5 is the
same number **A line too light** reads, and reading it as too heavy is opinion.

The line then warns `load_too_heavy` with the exposure, the logged top set, the authored reps and
RPE, the RPE gap and one suggested load. The suggestion is the model load of **that top set
alone**, never the window's best e1RM, for the authored reps and RPE, rounded down to a rack row:
at least one row below the logged load where a lower row exists, and no heavier than any safety
ceiling. A line a return band cuts raises none.

What the scheme does about it:

- While the warning stands the top is the logged top load: no step up, whatever another session or
  an older exposure supports, and no automatic drop. The cut, constraints and ceilings still
  apply.
- The top never goes above that load until a later exposure in the same session completes it
  cleanly: every authored rep, less than 1.5 RPE over. Another session's exposure proves nothing.
- Once a lighter top is completed cleanly the warning is gone, and the top climbs at most one rack
  row above the heaviest top completed cleanly since, up to the unproven load.
- After a return week the line moves from the return exposure as usual, no higher than the
  unproven load, and warns only where that move is over the suggested load.

The coach pins the suggested load, or acknowledges the warning as a one-off and the load repeats.
A pin needs only that acknowledgement.

`load_too_light` is never raised beside `load_too_heavy`. While a load is unproven the e1RM alone
does not call the line too light, only the anchor's own RPE does, and the suggestion is no heavier
than the unproven load.

Worked example: bench 1×5 @8, 140×5 @7 in a coach-led session, then 140×2 @10 and 140×5 @10 at
home. The home line holds 140 and suggests 130: 140×5 @10 is an e1RM of 163.33, and five at RPE 8
on it is 132.43, rounded down.

## A load held unread

A load-bearing line whose newest ordinary exposures (light-week and return-week exposures
skipped) sit at one top load (the top group's on an `assistance_ladder` with back-offs) with no RPE on any working set, across three or more calendar
weeks, warns `held_without_effort` with the weeks, the load and the exposure refs. Any scheme
raises it, `hold` included, so a carry or a held accessory with no effort reading cannot sit
unnoticed. Three weeks is opinion: long enough to be a pattern, short of a Block. The warning
moves nothing; the coach asks the effort, records it, or changes the line.

## Stalls

One definition: three consecutive ordinary exposures of the line (light-week and return-week
exposures skipped) with no gain on the scheme's metric raise `stall_streak` with the three
exposure refs. Three is opinion: the sources say read the trend, not one session, and name no
count (rn:progression-methods §4). A line in a `practice` session raises none, and the progress
view shows its streak as 0. It never resets either: a reset is a judgement on failed progress and
a practice is never judged, so a `practice` line on `linear` holds through its misses and the
progress view shows its resets as 0. The progress view reads a lift's streak and resets on its
first line in a judged session, from the exposures matched to that session or to none.

The streak reads exposures on or after the latest redesign's adoption date and none before it: a
redesign starts every line with a clean streak, because a stall under the old design says
nothing about the new one. An amend (a swap, a fix, a scheme change) leaves the streak alone, as
does a light, return or missed week; the streak spans the light week by skipping its exposures,
and `cadence_slow` relies on it surviving the Block boundary (`goals.md`). The metric per scheme:

| Scheme | Metric | The rule's own response |
| --- | --- | --- |
| `double_progression` | total reps at or under the authored RPE at the anchor load | none: hold. Sets, a deload or a swap are the agent's (`goals.md`, the cadence table at the boundary) |
| `linear` | a miss | the **reset**: the second consecutive miss at one load (`misses_before_reset = 2`, Starting Strength's "the 2nd time in a row", rn:training-level §2) sets the load to `reset_factor` × the anchor load, rounded **down** to the rack. Both are `linear` params (`program.md`); the registry default `reset_factor = 0.9` is the over-40 reset (5 % under 40, 10 % over 40, rn:training-level §2), so a coach names `reset_factor = 0.95` on the line for a younger athlete. A reset that finds no lighter load (the lightest row, or a band with no list) is a hold, and is reported as one. The miss count restarts once an exposure at a lighter load is logged. Resets per lift are derived from history; `cadence_slow` reads them |
| `timed_load` | the top load, then the seconds held at it: a heavier load is a gain whatever the seconds | none: hold |
| `assistance_ladder` | the rung, the top group's on a line with back-offs | hold the rung |
| `exercise_ladder` | total reps, or seconds on a duration rung, at or under the authored RPE on the standing rung, reading only exposures that count on the rung (from the day after its Decision) | hold the rung |
| `top_backoff` | e1RM | none: the model holds the top set |
| `wave_531` | the rep-out's e1RM (counts fall wave to wave by design) | none: `training_max_due` or `rep_range_missed` says what happened |

A stalled priority lift is answered one step at a time (`goals.md`, **Stall steps**); the steps
change nothing about when `stall_streak` is raised.

A stall is a warning the agent judges within the block; the scheme may change only at the block
boundary (`goals.md`, **Response to a cadence signal**). RPE rising at a held load on many lines
is fatigue, not a stall, and is the deload policy's.

## The pipeline

ADR 0017. Each step runs once, in this order, and records `(step, from, to, cause)` on the line
when it changed anything. No step may raise a load a previous step lowered.

Before any line derives, the plan's week override and the status spans choose **which sessions
derive and where**: a `no_training` span covering the whole week plans nothing (`week.md`'s
`break`); a `minimum_week` override derives only the kept sessions; a `one_off_week` override
with a `location` derives every session there. These choose sessions, never numbers: a kept
session in a minimum week still takes its return bands, illness caps and niggle constraints.

| # | Step | Reads | Does |
| --- | --- | --- | --- |
| 1 | `scheme` | the anchor, the version's line | the move above |
| 2 | `override` | the plan's line override | `swap_exercise` re-runs step 1 on the other exercise; `pin_load` sets the working load of a load-bearing line, whether or not the anchor logged one (grid and ceilings still apply), and on any other line warns `pin_load_no_effect`; `hold` repeats the anchor's dose; `restate_sets` replaces the set groups; `drop_line` ends the line |
| 3 | `decision` | override Decisions in force on the planned date | the same kinds; the plan's override wins on the same kind and line |
| 4 | `cut` | the lift's days off, the plan's `light_week` override | exactly one of: the return band, the light cut, nothing (below) |
| 5 | `niggle` | open Niggles | constraints, strictest binds (below) |
| 6 | `rpe_ceiling` | the return band, the light week's `rpe_cap`, illness, niggle caps | every capped set's load limited through the e1RM model (below) |
| 7 | `rack` | the location's rack, a `safety_ceiling` Decision | the safety ceiling truncates the rack; the load rounds to a row (ADR 0008: nearest by direction; a cut rounds to the nearest row no heavier than its target) |
| 8 | `warm_up` | the first working set's load | the registry ramp, then the ADR 0008 ladder (below) |

Ceilings never compose: a load cap from a niggle, a safety ceiling, an illness RPE cap, the
light week's RPE ceiling and a `pin_load` all bind by `min`. A step that found a stricter
ceiling already binding records `cause = not_binding`.

### The cut

Step 4 applies exactly one cut per lifting line, the first that holds:

| Order | Cut | Holds when | Does |
| --- | --- | --- | --- |
| 1 | the return band | the lift's days off > 10 | the band, below |
| 2 | the light cut | the plan carries `light_week` | `set_cut_pct` off each working group's sets (rounded, min 1), `load_cut_pct` off the working load step 1 produced, rep-outs closed; the policy's `rpe_cap` is a ceiling in step 6 |
| 3 | none | otherwise | |

The return band wins because it is measured from the pre-layoff anchor; a light cut on top of it
is the #257 shape (ADR 0017, amended). A line that took the return band inside a light week is a
return line: its exposure anchors next week, where a light-week exposure would not.

The light cut's shape is the version's `[deload]` table (`set_cut_pct`, `load_cut_pct`,
`rpe_cap`; `program.md`, filled from the emphasis), as restated for the week by the `light_week`
override (`overrides.md`). The load cut multiplies the working load step 1 produced (the anchor's
move, the `top_backoff` top, the wave loads of the training max), so it is defined for every
scheme, and back-offs follow their top; at 0 the load is held, as is a band with no list to step
down (**Band loads**, above). A `hold` line is cut like any
other (ADR 0017).

Illness is not a cut and not a week kind here: an `ill` span caps every set of the line at RPE 7
in step 6 (rn:detraining-return.4), where it binds by `min` with the other ceilings. The cap ends
on the athlete's word: the span's `cap_ends`, the last day they say they need reduced effort,
caps every line dated after the span began up to that day and none after, trained or not; a
`cap_ends` on the last ill day is fully recovered and caps nothing after it. With no answer the
cap stays on the cautious side: a span since the line's anchor with no exposure of the lift since
it ended caps the line, so each lift is capped until it has been trained once. The step's cause
names the end, `illness until 2026-11-12` or `illness until this lift is trained once`, and the
approval prompt prints it on the line. A new answer midweek is a withdrawal and a fresh span,
and a superseding WeekPlan replans the sessions left.

The closed week's kind for the Block's count (light, return, break, minimum, one_off, hard,
missed, partial) is `week.md`'s read after the fact. `week.md`'s `return` is the athlete's
whole-week layoff; the band here is per lift.

### The return band

Days off per lift as above. The cut is measured from the **lower** of the scheme's proposal and
the anchor's load, so a return week never carries a progression, and from the pre-layoff
anchor only: the week after derives from the return-week exposure by the ordinary scheme, which
under `top_backoff` reads the carried e1RM (below).

The band is a safety bound (ADR 0005, amended): no override waives or softens it, and `pin_load`
lowers only. The one lawful route is the fact behind it: days off, which a `trained_unlogged`
Annotation or a hand-entered Workout moves (above). `restate_sets` may still change the set
groups of a return line, and the band's set delta then applies to the restated groups.

The bands are rn:detraining-return.3, load factors as targets before rounding:

| Days off | Load | Working sets | RPE cap |
| --- | --- | --- | --- |
| 0–10 | none | none | none |
| 11–21 | ×0.95 | −1 (min 1) | ≤ 8 |
| 22–42 | ×0.90 | −1 | ≤ 8 |
| 43+ | ×0.85 | −1 | ≤ 7 |

Per scheme: `assistance_ladder` steps back 0/1/2/3 rungs by band instead of a load cut, and
assistance is never cut, nor a band with no list to step down (**Band loads**, above); `exercise_ladder` steps back the same count of rungs (never below the
first) and prescribes the earlier rung's exercise and sets for the return weeks with the band's
set delta and RPE cap, no Decision written, its days off read across every rung's exercise; `wave_531` multiplies the training max by the band factor for the
return week only, with no rep-out set. A return line whose band, load, set delta and RPE cap do
not all derive together (an override fought the band) is `return_band_disagrees`.

A load-bearing rung a return band steps back to reads no exposure, so it opens on its own
`start_load` (the line's on the first rung) with the band's load factor, except a `band` rung, which
keeps its load; its log never anchors
the standing rung, which returns at the load it held before the layoff (`program.md`, **Start
loads**).

A week an `exercise_ladder` line steps back offers no climb, since the line returns to its standing
rung next: it raises no `rung_met` or `ladder_top`, and they return with the rung. An
`assistance_ladder` line raises no `ladder_top` in a week a band steps it back either. The approval
prompt and the Hevy note name that week's rung by index alone, since the band cut the dose a label
would print, with no `Next:`; the note says it on a `This week:` line. The `cut` step names both
rungs by index, for example from `rung 3` to `rung 1`, with its cause, and the plan Draft and the week page show that step. The
step also stores the week's rung as `rung`, and the note and prompt read that, never the step's
text; a plan frozen before the step stored it reads the index from its `to`. The
check-in card still measures from the standing rung. All of this reads the frozen line's `rung` and
steps, not the Decisions in force, so a Decision recorded after approval leaves the note alone. A
line in a band that steps back no rung, because it stands on the first, keeps its `Next:`.

A week whose rung a `swap_exercise` or `restate_sets` override changed, from the plan or a
Decision, still offers the climb, but the approval prompt names its rung by index alone, since the
rung's label would print an exercise or sets the line no longer runs.

Illness alone (gap ≤ 10 days) is not a cut: the RPE 7 cap is the whole return. Illness with
days off > 10 is a return line with the cap at 7.

#### The carried e1RM

After a return week, a `top_backoff` line's own 42-day window holds only the return-week sets,
which were easy, so the model alone would climb one row a week from the return load. The
**carried e1RM** lets it catch up to the pre-layoff level, discounted by the band
(rn:detraining-return.5: what is lost returns faster than it was built). It is derived on every
`prescribe` from exposures alone and never stored.

- The **return exposure** R is the lift's latest exposure whose days off on its own date
  exceeded 10. A planned date that is itself a return week carries nothing: the return week is
  unchanged.
- While R is 42 days or fewer before the planned date, the carried e1RM is the best qualifying
  point in the 42 days ending on the lift's last exposure before R (the same window rules and
  invalidation as the live read), × the load factor of the band R's days off gave (×0.95,
  ×0.90 or ×0.85). With no qualifying point there it does not exist, and `no_e1rm` behaves as
  without it.
- It **binds** while it is above the live window's e1RM. A live point at or above it, or R plus
  42 days passing, ends it.
- While it binds, every e1RM read on the line is `max(live, carried)`: the top move, the RPE
  ceilings' load limit, the test single and the `top_set_above_e1rm` check. The one-row cap
  counts from `max(heaviest top in the live window, pre-layoff heaviest top × the factor)`, the
  pre-layoff top read from the same slid window on the line.
- Every week it binds the line warns `carried_e1rm` with the pre-layoff exposure, the pre-layoff
  e1RM, the factor, the carried value and the date it expires.

Worked example: `bb_deadlift`, last exposure 2026-09-16 at 135 lb, the August best 170.5×6 @7.5
(e1RM 218.81), planned 2026-11-01 after 46 days off (×0.85). The return week cuts 135 × 0.85 as
before. The week after, the carried e1RM is 218.81 × 0.85 = 185.99, so six at RPE 7.5 asks for
144.93, rounded down; the cap is one row above 170 × 0.85 = 144.5, so the model binds. From
there the live e1RM takes over and the ordinary one-row climb resumes.

### Niggle constraints

Four kinds on the Niggle record (`niggle_constraint` rows per event, `schema.md`). The set in
force is the latest event's rows, whatever its status short of `resolved`: `reported`,
`aggravated`, `easing` and `chronic` all bind, and relaxing a constraint is an event that lists
the smaller set, never a status change. A `resolved` event carries no rows. The strictest across
every open niggle binds:

| Kind | Scope | `value` | Does |
| --- | --- | --- | --- |
| `rpe_cap` | global (no exercise, no pattern), one exercise, or one pattern | the RPE, required | caps every set's RPE; a load limit follows in step 6 |
| `load_cap` | one exercise only | the load in athlete units, required | caps the working load |
| `no_added_load` | global, one exercise, or one pattern | none | caps the working load at the anchor's top load; a floor on assistance |
| `avoid` | exactly one of exercise, pattern | none | the line is dropped by derivation |

Every row names at most one of `exercise_id` and `pattern`; `schema.md`'s CHECKs are this table.

A line over a constraint is `recovery_ceiling_exceeded` naming the niggle; so is a `pin_load`
above one.

### RPE ceilings

Every set under a cap (the return band's, the deload policy's `rpe_cap` in a light week, illness,
a niggle's `rpe_cap`) has
its load limited to `load_for(e1RM, fewest allowed reps, cap)` rounded down (the model and its
limits, rn:autoregulation.5 and .6). A set whose implied reps to failure would exceed 12 has its
reps cut to fit the model. With no usable e1RM the load
is clipped to the anchor's top load and the line warns `rpe_ceiling_unchecked`, quoting the
load as the rack step leaves it.

An `assistance_ladder` line has no e1RM, so the cap is compared with the effort instead: the
highest RPE the anchor exposure's top group logged. Where it is over the cap, the line steps back
one rung for each RPE point over, rounded up, counted from the rung that effort was logged on, and
stops at the first rung. One rung per point is opinion. Logged 4 at RPE 9.5 on 20 lb, rungs 60 to
10: a cap of 7 is 2.5 over, so three rungs back to 50; a cap of 8 gives 40. The back-offs follow
the new top. The strictest cap decides, except that a return band's cap adds no rungs, since the
band steps back by its own count; with a band and another cap, the easier rung wins. An effort at
or under the cap holds the anchor's rung. The `rpe_ceiling` step names the cap as its cause. Such
a line warns `rpe_ceiling_unchecked` only when no RPE was logged, or when it is on the first rung
with rungs still owed.

No `pin_load` lifts a line above an RPE ceiling: a pin the
illness, light-week or niggle cap lowers warns `pin_load_capped`, saying whether the pin was
reduced or had no effect, and the approval prompt marks the pin the same way. It marks a
`pin_load_no_effect` pin as having no effect too.

### The test set

In a `light_week`, when the version's deload policy has `test_priority_lifts`, a priority lift
under `top_backoff` or `wave_531` is prescribed one `test` single at `load_for(e1RM, 1, 9)`
rounded down (RPE 9 is opinion), before its working groups under the light cut. No test single
is prescribed on a line a return band or the illness RPE cap binds; the step records which
(`cause = return_band`, or the illness cap's cause with its end). This is the only `test` set there is: `test` is never authored (`set_type_not_allowed`, `program.md`), so a weekly max attempt is a
`working` single. The rule writes nothing from the result; the agent reads it at the block
boundary and records a `training_max` Decision if the lift moves to `wave_531`.

### Warm-ups

Step 8 derives each `warm_up` group's target as a percentage of the line's first working set's
load after step 7 (the `top_backoff` top, the first wave load, a pinned load), from the registry
ramp: one warm-up 60 %; two 50, 75; three 40, 60, 80; four or more spread evenly from 40 to 80.
Reps are the group's own. The ramp is this framework's heuristic, cited to no source, and lives in
the registry without an `rn:`.

Where the rack knows its plates, the ADR 0008 ladder chooses all the line's warm-ups together, as
one sequence that ends at the first working set's row:

1. Fewest plates taken off across the whole sequence, the change to the first working set included.
2. Then fewest plates put on, counted from the empty implement. Rule 1 already settles this: every
   plate put on is either on the working set or was taken off before it.
3. Then closest to the ramp targets, by the sum of the distances; a tie goes lighter.

Limits, which always win over quick loading (the numbers are opinion):

- No warm-up is more than 10 % under its ramp target.
- The first of several warm-ups is at or under 65 % of the first working set's load, and the last or
  the only one at or under 85 %. Any between them sit between their neighbours.
- Loads never go down from one warm-up to the next. Two may be equal.
- A warm-up with no row inside its limits takes the row at or under its target, or the bare
  implement where there is none.

So a bar of 18 with one pair of 22.5s and two pairs of 10s warms up to 103 with 63 then 83. Where the
rack has no plate data (a grid location) each warm-up takes the row at or under its target, or the
lowest row.

## No last week

| Situation | The rule reads | Refuses or warns |
| --- | --- | --- |
| A line with no exposure of its exercise anywhere | `start_load` and the scheme's opening position | `start_load_missing` (violation) without one |
| A swap (`swap_exercise`) | the other exercise's own history (anchor rule steps 1–3), else the override's `start_load` | `start_load_missing`; never an e1RM borrowed from a substitute |
| An `amend` version | nothing changes: session ids and exercises carry their history | |
| A `redesign` with new session ids | anchor rule step 2: the exercise's newest exposure in any session | `start_load_ignored` at adopt where both exist and differ |
| A scheme change on a line | the new scheme's read of the same history (a `linear` line moving to `double_progression` starts from the anchor load at the bottom of the range) | |
| `top_backoff` with no e1RM in 42 days and no carried e1RM | the anchor's top load, held | `no_e1rm` |
| `wave_531` with no `training_max` Decision | `start_load` as the training max | `training_max_unused` is the reverse case |
| A layoff with no pre-layoff anchor in the session | anchor rule steps 2–3, then the band | |
| An exposure logged at 0 (or with no load) on a line in a rack mode | the next older exposure, else `start_load` (anchor rule, the skip); the band, if any, measures from that | `anchor_load_unusable`; `start_load_missing` without either |

## What the agent is handed

Per line, in the `plan draft` envelope and the `plan apply --dry-run` envelope:

| Field | Content |
| --- | --- |
| `prescription` | the set groups with loads (athlete units and Hevy kg), reps or range, RPE |
| `derived_from` | `exposure:<workout>/<exercise>` or `start_load` |
| `steps` | the derivation steps, in pipeline order, only those that changed something or found a ceiling not binding |
| `flags` | the line's violations and warnings, `validation.md`'s shape |
| `change` | one string, `4×6–8 @8: 120 → 125`, `4×8 @8: 40` (a pin where the anchor logged no load), `held`, `first prescription`, `reset 120 → 107.5`; a `top_backoff` top the e1RM moved adds the e1RM and its exposure's date and session, `1×5 @8 + 4×5: 117.5 → 120 (e1RM 150 from 2026-10-13, pt-chest-back)`, whatever the later steps did to the load (the session is left out for a workout that matched none) |

No prose rationale. The `plan-week` skill judges only lines carrying a flag or an override and
shows the rest; its coaching questions are `skills.md`'s. `unexplained_drift` is the
validator's: `plan apply --dry-run` may read the previous WeekPlan's frozen prescription to
compare; `prescribe` never does.

## Worked examples from version 1

Home rack rows are plate-pool's; the barbell row above 120 is 125 and the row below 108 is
107.5 in these examples.

**Squat, `double_progression`, 4×6–8 @8, anchor 120.** Logged 8, 8, 8, 8 at RPE 7.5, 8, 8, 8:
every set at the top of the range at or under 8. Steps: `scheme 120 → 125 (hit)`, `rack 125
(row)`, `warm_up 70, 95` (ramp 62.5 and 93.75, laddered). Change `4×6–8 @8: 120 → 125`. Logged 8, 8, 7, 6 instead: under, hold at
120, no flag. Logged 8, 8, 8, 8 with the last at RPE 10: over, hold, `rep_range_missed`.

**Bench, `linear`, 4×5 @8, anchor 120.** Week 1 logged 5, 5, 5, 4: one miss, hold at 120.
Week 2 logged 5, 5, 4, 3: second consecutive miss at 120, reset to 0.9 × 120 = 108, rounded down
to 107.5. Steps: `scheme 120 → 107.5 (reset, misses 2)`. Change `reset 120 → 107.5`. The miss
count restarts when an exposure at 107.5 is logged; a second reset within two blocks is
`cadence_slow` at the boundary.

**Assisted pull-up, `assistance_ladder`, rungs 60…0, working group 4×8 @8, on rung 40, after 25 days off.**
Band 22–42: two rungs back to 60, sets 4 → 3, RPE ≤ 8. Steps: `cut rung 40 → 60 (return
22–42, 25 days off)`, `cut sets 4 → 3`, `rpe_ceiling 8`. Change `4×8 @8 rung 40 → 3×8 @≤8 rung
60`. The week after derives from this exposure: a hit at 60 moves to 50, not back to 40.

## Handed to other tickets

- **Schema** (#29, #42): the Niggle constraint field shapes and the scope CHECKs above; nothing
  else, since no derived value is stored (ADR 0003). The derivation steps are frozen with the
  prescriptions at approval.
- **Migration**: the old `linear` state (`misses`, `through`) is not migrated; the count derives
  from the imported exposures.
