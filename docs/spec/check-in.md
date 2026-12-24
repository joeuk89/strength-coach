# Check-in

A check-in is deterministic output with the coach's prose as voice only. The athlete's answers
become records in the tables that already own those facts; the Check-in row is a small event; the
card, the rendered record, deep-tier due and week closure are views of the store at a date.

Decided on wayfinder ticket [Check-in as data](https://github.com/joeuk89/strength-coach/issues/21),
2026-10-27. The prose rule follows ADR 0005; the Observation lifecycle follows ADR 0009; the
closed week, Match, adherence, the fatigue triggers and the due rules are `week.md`'s
([The closed week](https://github.com/joeuk89/strength-coach/issues/38), 2026-10-31).

## The row

| Field | Meaning |
| --- | --- |
| `date` | The day the check-in was recorded |
| `tier` | `light` or `deep` |
| `window_start`, `window_end` | The span it reviews: the day after the previous `current` check-in's `window_end` to `date`. Derived once by the engine at `checkin record` and then stored, because it is a fact of the event. The first row has no previous one: its `window_start` is the first approved WeekPlan's Monday, or `date` with no plan, and the record file may set it on the first row only (`week.md`, `cutover.md`) |
| `readiness` | The athlete's reported readiness, `poor`, `ok` or `good`, asked before the card and passed to `checkin open --readiness`; `checkin record` stores it. A typed input the fatigue triggers need (`week.md`); null when the athlete gave none |
| `sleep` | How the athlete slept since the previous check-in, `poor`, `ok` or `good`: asked with readiness, passed to `checkin open --sleep` and stored by `checkin record`. A `poor` answer holds the Short-sleep week (`week.md`); null when the athlete gave none |
| `read` | The coach's read, prose, inserted verbatim wherever it is shown |
| `status` | `current` or `superseded` (see Correcting) |

Nothing else. Adherence, week kind, block count, e1RMs, triggers and the hard-week count are
views (`week.md`). A declined ceiling or a deferred deep review decided at the check-in is a
Decision row carrying the check-in reference; a light week taken is the `light_week` override on
the next WeekPlan, and the Block closes by the derived week kind (`week.md`).

Catch-up is not stored: a check-in whose window is longer than 10 days is a catch-up by
definition, and the deep tier is deferred to the next check-in by the same test (`week.md`).
`checkin open --tier deep` is honoured on a catch-up all the same: the flag only ever raises the
tier, so a coach who wants the deep pass now gets it, and the row records `deep`.

## The sourced records

Every record entered during a check-in carries a `check_in` reference to the row. Where each
answer lands:

| Answer | Record |
| --- | --- |
| Missed core session, with its reason tag | Annotation of kind `miss_tag` on the planned session; the tag is its `because`, one of the seven reasons (`schema.md`). Miss stays derived; only the tag is stored |
| A near-empty session the athlete says did not count (`week.md`, "The session gate") | Annotation of kind `miss_tag` on the matched planned session, the athlete's reason as its `because`; the session becomes untrained and a Miss. A session they say counted needs no record |
| Planned session called off on purpose, not a miss (a rest day agreed, a session the plan should not have held) | Annotation of kind `cancelled` on the planned session; it leaves both of `week.md`'s denominators |
| Coach-led session done | Normally nothing: the Hevy workout already fulfils it (see Matching). A hand-entered Workout with no sets, with minutes and session RPE, only when Hevy has nothing for that day |
| Trained but not logged | Annotation of kind `trained_unlogged` on the planned session |
| Sleep | The Check-in row's `sleep`. Nightly hours are optional and never asked for: those the athlete offers are Sleep night rows, source `check_in`. A period mean is not a night and is stored nowhere; the read may quote it, and when it is all the athlete has it is kept verbatim as an athlete note |
| Weight | Weigh-in, source `check_in` |
| Niggle reported, aggravated, easing, resolved | Niggle status event |
| Follow-up disposition | Follow-up event: `kept` (the due date or condition stands, or is set for the first time: the raising event is a `kept`), `deferred` (the due date moves later, or a different condition takes its place), `resolved` or `dropped`. A deep check-in gives every open one a disposition |
| Free note from the athlete | Athlete note: date, text verbatim, optional `about` reference (planned session, exercise, niggle, follow-up). Never classified by code |
| A pattern the coach has noticed, or one that stopped holding | Observation raised or retired (ADR 0009) |
| Phase opened, or the open one closed | Phase row (`goals.md`): the file's `[phase]` table, `kind`, `rate_pct_bw_per_week`, `until` and the reason, or `[phase] close = true` with the reason; the Check-in row is the `opened` or `closed` reference |
| Declined ceiling, deferred deep review, an agreement or an override for longer than a week | Decision (`overrides.md`) |

### Matching a coach-led session

Match is `week.md`'s rule for every session kind: an imported Hevy workout inside the planned
session's window, routine id as a tiebreaker, corrected by an Annotation of kind `match`, never
stored. For a coach-led session the matched workout fulfils it; minutes come from the workout's
start and end and session RPE is the mean working-set RPE. The card prefills "logged in Hevy,
60 min" and asks for the RPE only when the sets carry none.

### Athlete notes

A note is surfaced by rule in three places and nowhere else:

1. The next check-in card lists every note in its window, verbatim, under the athlete's answers.
2. The next plan Draft carries every note since the last approved WeekPlan in its `[[note]]`
   array, verbatim with `about`, and `plan draft`'s summary repeats them as `notes[]`
   (`verbs.md`, `overrides.md`); a note with an `about` reference is also placed beside that
   line, session or niggle in the Draft.
3. The rendered check-in page prints the window's notes verbatim.

A note has no lifecycle of its own. Once its window has closed it lives only on the rendered
record, unless its `about` reference is an open niggle or follow-up, in which case it rides with
that record until it closes. A note that turns out to be a niggle or a follow-up is cited as
evidence when the coach raises one; the note is never reclassified. Hevy's own notes stay on
the workout and are surfaced from there ("Hevy notes").

### Hevy notes

What the athlete typed in Hevy is shown word for word and never interpreted: no code reads a
number, a reason or a load out of it. An exercise's note sits on its lift's row, with the date and
session of the exposure, and in `query exposures`; a workout's note sits on its session's row. A
note with no such row (an optional or unmatched workout, a conditioning exercise, an exercise with
only warm-ups or none in the library) is listed in the Sessions field's `other_notes`.

An exercise note equal to one a WeekPlan pushed, the superseded plans' included, is not the
athlete's and is left out. The comparison is of the whole note, white space at its ends aside, so
a pushed note the athlete added to is shown whole.

## The record file

`checkin record` takes one file holding the tier, the read and the typed records above. The engine
derives the window, writes everything in one transaction and stamps each record with the check-in
reference. The athlete's yes is the conversational yes before the agent runs the verb (ADR 0009);
the verb touches neither Hevy nor git, so it is not a Writing verb and the hook
does not check it.

## Correcting

Rows are append-only. Re-running `checkin record` for the same date supersedes the earlier row
(`status = superseded`, the supersede write of `schema.md`). Records sourced from the superseded
row stay unless the new file withdraws them: annotations by a withdrawing annotation, niggle and
follow-up events by a later event, a weigh-in, sleep night or status span by a row that
`withdraws` it. A mistyped reading is corrected by withdrawing it and entering the right one in
the same file; a second live reading for one date and source is the violation
`reading_duplicate`. No edit in place, no delete.

A record in the new file identical to one the superseded check-in wrote, or one an earlier
check-in it superseded wrote, is **carried** while the stored one is still live: nothing is
written, its id stands and it keeps its original check-in stamp.

- **What is carried**: every record kind, a withdrawal, an Observation's retirement and the Phase
  opened or closed. The library does not say who edited it, so an `[[exercise]]` is carried when
  the library already holds every value it gives.
- **Identical** is equal after parsing: comments, key order and formatting do not matter. Two
  identical records in one file match two stored ones, never one twice.
- **Live** is not withdrawn, superseded, retired or closed; a niggle or follow-up event is live
  until a later version of the check-in records another for the same date; a Phase's close is
  live until a later version of the check-in opens another. A record replaced, withdrawn or
  retired by one the new file also holds is carried with it, unless the file enters it after the
  withdrawal or retirement: then it is a new record.
- A `key` on a carried record resolves to its stored id, so a new record can cite it.
- Changed and new records are written. The result, and the dry run, list carried ids apart from
  written ones. The same file again lists the same, except an `[[exercise]]` edit it made, which
  the library now holds and which is listed as carried.

## Views

All of these are pure functions of the store at a date and are never stored:

- **The card**: the fields below in this order, inapplicable fields dropped; prefill states what
  the store knows and asks only what it cannot. The `check-in` skill carries none of it.

  | # | Field | Prefill and ask |
  | --- | --- | --- |
  | 1 | Header | window, derived tier, `reasons` (why it is deep, `week.md`, "When a check-in is due"; `asked_for` where only `--tier deep` made it so), catch-up or not, plan in force |
  | 2 | Sessions | every planned core session in the window: matched (every matched workout, minutes summed over them, session RPE), trained-unlogged, cancelled or missed, a matched session carrying a `miss_tag` read as missed; working sets logged against working sets prescribed and the session's gate result; asks a miss tag per untagged miss and session RPE only where the sets carry none; a near-empty session (`week.md`) has no session RPE and raises `session_near_empty`, and its session RPE is asked only once the athlete says it counted; the against-the-prescription read per session; the Hevy notes on its workouts (`notes`), and in `other_notes` those with no row to sit beside ("Hevy notes"); optional sessions as a done streak. A skipped line of a matched session, core or optional, is its own ask (`skipped_line`, about the exercise): its session, date and prescribed sets, and in `unprescribed` every exercise that session logged and no line prescribed, by its Hevy title where the library has none, since one may be the replacement. The lines are the frozen prescription's, so one the plan dropped is never asked about; nor is any line of a near-empty session, a practice session or a workout that logged no exercise. The answer is an athlete note about the exercise, the session named in its text |
  | 3 | Week kind | the closed week's kind, trained fraction, gate passes (`week.md`) |
  | 4 | Block | hard weeks against the ceiling, triggers fired with evidence refs, the proposal: a light week with the proposed shape (`week.md`), `none` or `skipped (<n> hard weeks)` |
  | 5 | Adherence | figure, weeks counted, state (`ok`, `watch`, `low`, `insufficient`) |
  | 6 | Dose | per muscle and per priority lift (its counted variants included, `week.md`), delivered against the version's target, trailing four-ordinary-week mean |
  | 7 | Lifts | every lift trained in the window, priority lifts first (`goals.md`), then compounds: the last top set's load, reps and RPE with its exposure's date and session, the e1RM now and before the window, the number of exposures of the lift in the window and `e1rm_from`, the exposure, date and session the e1RM now was read from, which may lie before the window; the rendered record names that source on a row only where it is not the top set's exposure. A timed lift's row adds the logged seconds of each working set and the seconds its line prescribed. A logged RPE is the athlete's answer, on every emphasis: a lift is asked about (`lift_doubt`) only where its log cannot answer or does not add up, read line by line from the against-the-prescription read, and each ask carries its `reason` and, per exposure it rests on, the session, date, logged sets (load, reps, RPE) and prescribed sets: `rpe_missing`, a working set with no RPE where the line's scheme reads one (`program.md`, the line schemes' `rpe` column; never a `hold` line), quoted as `effort_missing` is, the athlete's answer recorded as a `repair` of `rpe` on the set missing it; `reps_short_at_low_rpe`, a set short of the range's bottom at an RPE 1.5 or more under the prescribed; `exposures_disagree`, two exposures of the lift in the window whose best RPE-rated e1RMs are more than 20% apart, both quoted with their e1RM; `load_too_heavy`, a `top_backoff` line whose top set was too heavy against the authored reps and RPE (`prescription.md`, **A line too heavy**), read on each session's newest exposure in the window with light-week and return-band ones left out, and quoting the top set alone beside the one prescribed for it; `effort_missing`, a line whose template takes no RPE (`timed_load`, ADR 0026, or an `exercise_ladder` line on a duration rung) and whose working sets carry none, one ask per exercise listing every session it was logged in, quoted per workout with each set's position and seconds, the prescribed seconds and the `repair` target `workout:<id>/<exercise>`: the athlete's effort, one answer for every session or one each, is recorded as a `repair` annotation of `rpe` on each working set, and such a line is never also asked `rpe_missing`. The Hevy notes on the lift's exposures in the window are shown on its row (`notes`: date, session, note) and never read by a rule. A line whose sets average 1.5 or more under the prescribed RPE is stated on the lift's row (`under_authored_rpe`: session, date, gap), never asked. A line a return band took reads no RPE gap. One ask for soreness and niggles stands on every card with lifts |
  | 7b | Ladders | every `exercise_ladder` line (ADR 0023): its session, the standing rung (index and exercise), the run of exposures toward the rung's criterion, of those that count on it (from the day after its `ladder_rung` Decision, or from adoption on the first rung, `prescription.md`), out of those it needs, `met` where `rung_met` or `ladder_top` stands, `held` where that flag is left as the approval prompt leaves it (an acknowledgement on the newest WeekPlan up to this week, or a `leave_warning` Decision in force), the next rung's exercise, and the labels of the standing and next rungs (`rung <n> · [<exercise name> · ]<dose>[ · <load>][ · <cues>]`, ADR 0025; the name only when the rung's exercise differs from the standing rung's); asks only on a `manual` rung with a rung above it, "ready for the next rung?". A yes is a `ladder_rung` Decision in the check-in's record file |
  | 8 | Readiness | asked: `poor`, `ok`, `good` |
  | 9 | Sleep | the athlete's `sleep` answer, the previous check-in's, and over the 7 nights the Short-sleep week reads (`week.md`), whatever the window's length: nights stored, short nights under the same 7 hours; Short-sleep week or not; asked where no answer was given: `poor`, `ok`, `good`, never nights or hours |
  | 10 | Weight and Phase | weigh-ins in the window, the 14-day average; asks when none stored. With an open Phase, the Phase line: kind, target rate, the 14-day trend against it, `rate_units` naming their unit (`pct_bw_per_week`) and the `until` condition; `phase_trend_off` and `phase_condition_met` are raised here, not at the block boundary (`goals.md`, **What the Phase changes**) |
  | 11 | Activities | runs and conditioning in the window, quality count against the cap, any run spike |
  | 12 | Niggles | each open one with status and constraints; asks a status |
  | 13 | Follow-ups | those due; the deep tier lists every open one and asks a disposition each. A next step's row adds its condition, the day it was met or what is to go (`goals.md`, **Next steps**), and `condition_met` is asked where only the athlete can tell |
  | 14 | Notes | athlete notes in the window, verbatim |
  | 14b | Long view | what outlasts the week: `next_steps`, each open next step as `coach progress` lists it, with what is to go where it can be measured; `stalls`, each priority lift with an open `stall_streak`, with the streak, the day it opened, whether it is flat, falling or holding in a deficit, the stall steps taken in it and the one that comes next with the day it is due from (`goals.md`, **Stall steps**); `phase`, the open Phase's kind, observed rate against target, `until` and whether that is met. A part with nothing to say is left out. It asks only where there is a decision: `disposition` on a met next step (a deep card asks that under Follow-ups), and `keep_or_close` on a Phase whose `until` is met, or on a `coachs_call` one at every deep check-in |
  | 15 | Deep tier | misses by tag since the last deep row; open Observations to confirm or retire; `progress`, the whole `coach progress` report on the card's date (`goals.md`), and `signals`, the cadence signals it raises |

  The outside-plan codes `checkin open` reports are `week.md`'s list, a session that keeps running
  over its `minutes` (`session_runs_over`) among them.
- **The program review** is a deep check-in's reading of the whole program. It ends in one of two
  outcomes, stated in the coach's read: keep the program, or name the changes, which go through the
  `program` skill. The long view on a light card is for noticing and changes nothing.
- **Week closure**, **due** (light and deep), **catch-up**: `week.md`. No stored flag, no title.
- **The rendered record**: rendered on demand from the row, its sourced records and the store as it
  stands now, so later annotations and imports improve an old page rather than being hidden from
  it. The long view and the progress report are left out: they say what is open now, which an old
  page would get wrong, and `pages/progress.md` holds them. The read is the only frozen text. The
  page is committed and regenerated at every publish (ADR 0012).

## The prose rule

The read is free voice. The renderer places every typed fact (adherence table, e1RM table, sleep,
weight, niggles, decisions) in generated sections beside it. Nothing parses or polices the read:
no regex, no word count, no check that it carries no number. A number in prose is voice; a number
in a typed field is data; only typed fields reach a rule or a page's tables (ADR 0005).

The test that replaces `bare_hevy_values`: every number in a rendered record's generated sections
equals a value derived from the store, and the read appears verbatim. Nothing asserts anything
about the read's wording.
