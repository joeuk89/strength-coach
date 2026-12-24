# Skills

A skill is the coaching half of one moment in the loop. The code owns the procedure (ADR 0002:
each verb is one transaction, self-described by `--help` and `coach schema`); the skill says what
to ask the athlete, what to judge and how to explain, and names the verbs it uses in no order.

Decided on wayfinder ticket [Shape of the thin skills](https://github.com/joeuk89/strength-coach/issues/18),
2026-10-27. The old check-in and program-week skills alone were about 101k characters across
seventeen files. The per-skill budget is a guard against a runaway skill, not a target: the owner
raised it to 3,000 tokens on 2026-11-27 rather than cut lines a skill needs. The benchmark's
under-8k pass (`benchmark.md`) stays a measure, not what sizes a skill.

## The set

Seven skills, all in the plugin (ADR 0007), none in the instance. Five are the moments of the
coaching loop:

| Skill | Moment | When |
| --- | --- | --- |
| `check-in` | The weekly review | `status` says a check-in is due (`week.md`), or the athlete reports on the week |
| `plan-week` | The week's prescription | A check-in has closed a week, a light or constrained week is agreed, a midweek change is needed |
| `program` | Authoring or revising a program version | A new program, a block boundary swap, a sustained stall, a parked session promoted (detail: Program authoring). Its Judge answers `cadence_slow` and `cadence_fast` only with a move the flag lists (`may_schemes`, `may`, `never`); the switching table is engine code specified in `goals.md`, and the skill carries none of it (ADR 0020) |
| `kit` | A location or its equipment changes | After `coach init` when `coach.toml` has no location; the athlete reports equipment bought or lost, or a new place to train. Edits the inventory or the grid table, runs `npx plate-pool achievable`, explains the rack change and commits through `publish` on the athlete's yes; the athlete never runs a command (ADR 0021) |
| `onboard` | The first conversation | After `coach init`, or when no profile exists. Writes the profile (ADR 0009 sections), the first Goal and the Phase (`goal adopt`) on the athlete's yes, and designs no program: `program`'s own When covers the first version (decided on ticket [Worked program and onboard skills](https://github.com/joeuk89/strength-coach/issues/36), 2026-10-31) |

A ladder's rung moves only by a `ladder_rung` Decision on the athlete's yes (ADR 0023):
`check-in` asks at the card's Ladders field, `plan-week` answers `rung_met` and `ladder_top` on
the plan Draft, and `program` answers `ladder_top` at a block boundary with an `amend` giving
the line a new scheme. No skill puts a ladder in `cues`.

No pinned load lifts a line above a recovery ceiling: `plan-week` answers `pin_load_capped` by
lowering the pin to the prescribed load, removing it, or acknowledging the warning with the reason,
and `pin_load_no_effect` by removing the pin.
It answers `load_too_light` on the athlete's yes with a `pin_load` at the suggested load or the
load they name, and acknowledges the warning; the agent never invents the load.
It answers `load_too_heavy` the same way, after asking whether the hard set was a one-off: for a
one-off it acknowledges the warning and the load repeats. `check-in` asks first, at the card's
`lift_doubt`.

The illness cap ends on the athlete's word: after an illness, `check-in` and `plan-week` ask the
athlete how long they need at reduced effort and record the answer as the `ill` span's
`cap_ends`, "fully recovered" as its last ill day. The agent never infers the answer; with none
recorded, each lift stays capped until it is trained once. An answer that changes midweek is
recorded again and the week replanned.

Dropped: `hevy-sync` (drift is a warning on the plan draft, resolved by override or overwrite, ADR
0011), `goals` (the Goal is a record written by `goal adopt` inside `onboard` and `program`, its
why in the profile prose, ADR 0014; what the check-in asks per emphasis is the card's, what
each skill judges and explains per emphasis is that skill's own Judge, and `goals.md` shows the
four together as a design view, ADR 0020), `setup`
(config and the Hevy key were `coach init` in a terminal until ADR 0027), `framework-sync`
(`coach upgrade`), nutrition, recipes and meal plans (ADR 0004).

Two housekeeping skills sit outside the loop, because the plugin is the only install (ADR 0027)
and the athlete types no command:

| Skill | Moment | When |
| --- | --- | --- |
| `setup` | Creating the instance | The athlete wants to start and the folder holds no instance. Asks the `coach init` answers and runs it on the athlete's yes. The Hevy key never enters the conversation: the athlete saves it in `.env` themselves, the one file name a skill gives an athlete |
| `upgrade` | Bringing the instance up to the installed engine | `status` stops on `engine_pin_mismatch` or warns `generated_file_drift`, or the athlete asks to update. Runs `coach upgrade` on the athlete's yes, after `publish` when the tree is dirty. Updating the plugin itself is the athlete's step, and its commands are the only ones a skill gives an athlete |

Both keep the template below. They hold procedure a coaching skill may not, since no verb or
generated file can carry it: `setup` runs before an instance exists, and `upgrade` must ship
with the plugin to be newer than the instance it upgrades.

Every skill is model-invoked from its description and also runs as `/<name>`. No skill names
another skill: each When covers its own trigger, including the one that follows a check-in, so the
core loop in one session is two skill loads, never one skill driving another.

## What a running agent reads

Four things, and nothing else (ADR 0020): the profile, the skill body, the envelopes (the card,
flags, dry runs, `coach progress`) and its own coaching knowledge. No research note, spec table or
reference file. Knowledge the engine owns arrives as typed fields on the flag or result that needs
it: a cadence signal carries the moves the next version may make, every flag carries its `rn`
citation, `coach schema --registry flags` lists every code with its citation. The agent's own
knowledge is expected; where it disagrees with an engine rule, the rule stands and the departure
is recorded with a reason.

## The template

One `SKILL.md` per skill, nothing else: no step files, no `reference/` the agent reads, no
pointer at a CLAUDE.md section. Six sections, in this order. A seventh is a design smell to argue
on the map, not add.

```markdown
---
name: <skill>
description: <the When: the moments that call for this skill, in coaching terms>
---

## Read first
<the one or two inputs the judgement needs, by glossary name: "the profile", "the card from
`coach checkin open`">

## Ask
<what the athlete is asked and what is stated for confirmation, in coaching terms, never field
names. The manner: one message, follow-ups only for a gap that blocks the next step>

## Judge
<the coaching questions this moment holds, each naming the flag code or card field that prompts
it and answered with a recorded reason. Not every code gets an entry; the schema is the list>

## Explain
<what the athlete should come away knowing. Every figure comes from an envelope or the rendered
draft, so none is retyped. Ends with the fixed line below>

Run the verb's dry run and tell the athlete what it will record, every load quoted from it and
nothing of the system named; they say yes before the verb records it.

## Verbs
<the verbs this skill uses, as a plain list in no order: for the contract test and so a new agent
knows which `--help` to read>
```

The closing line of Explain is the one procedural sentence a skill carries, the same in every
skill. It exists because the yes in the conversation is the approval (ADR 0006): no
permission prompt attaches to any verb, and the code cannot enforce a conversational yes. It
covers `plan apply` too, so no skill quotes an approval sentence of its own.

`check-in`, `program` and `plan-week` add one paragraph after it, the same in all three: the
session ends with `coach publish` once its records are written, and a push that fails is told as
"saved here but not backed up". The yes to the records covers the publish, so it takes no yes of
its own, and a session that recorded nothing does not publish. It is a skill's line and not a
verb's work because one session may write several records and is saved once.

## Never in a skill

The review checklist for any skill edit. Each item has a home elsewhere, named here so the edit
goes there instead.

| Never | Where it lives |
| --- | --- |
| Command order, "run X then Y", re-run instructions | The verb's transaction (ADR 0002) |
| Exit codes and what to do on each | The envelope's `error.code`; the CLI maps classes once |
| Flags, argument shapes, JSON or file shapes | `coach <verb> --help`, `coach schema` |
| Thresholds and numbers | Code or config with the `rn:` citation; the skill names the flag code |
| File paths | The generated CLAUDE.md names `profile.md` once; skills say "the profile" |
| Formatting rules, word ceilings, table layouts | The renderer; the compact summary |
| An approval sentence of its own | The template's closing line (ADR 0006) |
| A rule the code already enforces, explained | Nowhere: the violation or warning says it |
| Another skill's name | Nowhere: each skill's description is its own trigger |
| Coaching principles shared across skills | The profile prose (preferences, voice, ADR 0009); otherwise each skill's own Judge |
| A table the skill would "cite" (switching rule, per-emphasis defaults) | The flag's params (`may_schemes`, `may`, `never`) and the adopt diff; the skill's own Judge in its own words (ADR 0020) |
| A research note, its claim or a pointer to one | The flag's `rn` field and `coach schema --registry flags`; a running agent reads no note (ADR 0020) |
| A glossary term's avoid-list word | The glossary term |
| A sentence that shows the athlete a Draft, dry run, flag or id | The generated CLAUDE.md's voice section (`voice.md`); skills quote figures from them |
| An offer to report, or words for a report that could not be sent | The generated CLAUDE.md's reporting line (`voice.md`) |

The generated CLAUDE.md carries no coaching content either: what the instance is, where the
profile is, that `coach status` opens a session and `coach --help` is the manual.

## The ad-hoc moment

A question outside the four moments ("why is my bench flat?" on a Wednesday) is not a skill. It
is answered from the profile and the read verbs (`coach status`, `coach progress`, `coach query`)
with nothing recorded. If the conversation turns into a change, `plan-week`'s own description (a
midweek change is needed) or `check-in`'s triggers it; an Observation waits for the next
check-in. The generated CLAUDE.md carries this as one line, which is procedure, not coaching
(`instance.md`). A fifth skill would have no Ask and no verbs beyond the read set.

## Budgets

Measured as characters divided by four, frontmatter included, the way `benchmark.md` counts
instruction tokens.

| Budget | Limit | Held by |
| --- | --- | --- |
| One skill | 3,000 tokens (about 12k characters), a guard against a runaway skill | One test per skill |
| Check-in plus plan pass | Under 8k: CLAUDE.md plus `check-in` plus `plan-week` | The benchmark script, re-run at each milestone |

The old caps were line counts (120 per `SKILL.md`, 150 per step file) and every file filled them.
A token budget with no sub-files leaves nowhere to grow sideways.

## Contract tests

Three, and nothing on wording:

1. **Verbs exist.** Every `coach <word>` token in a skill file, and every entry in its Verbs list,
   is a declared verb (the declarations also generate `--help` and `schema`, ADR 0002).
2. **Size.** Each skill is within its budget.
3. **Frontmatter.** A strict YAML parser reads each skill's frontmatter as a mapping whose `name`
   and `description` are non-empty strings, and `name` is the skill's directory. This is a check
   on structure, not wording: a frontmatter that fails to parse drops the skill silently at load.

No test reads a sentence, including no lint for digits in prose. A threshold that creeps back in
is caught at review against the never-list, not by a test. The old suite's 178 call sites that
asserted skill or CLAUDE.md wording have no successor.

## Worked example: `check-in`

The reference for register and length. Under budget (about 3.3k characters). The card and its
fields are the check-in spec (`check-in.md`); the verb names follow the Verb set ticket and the
contract test holds them to it. The per-emphasis asks of `goals.md`'s table are the card's Lifts
field, so the skill cites no table: it judges what the card shows (ADR 0020). Every bullet in its
Judge names a card field or a registered code and no number; the thresholds behind "a run of"
and "held across check-ins" are the engine's.

```markdown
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
  schedule problem for the plan, not a willpower problem.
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
- **Niggles.** Reported, aggravated, easing, resolved. Escalate to a professional when pain
  changes gait, sleep or daily tasks; never diagnose.
- **Block and tier.** When the card's Block line carries a proposal or the derived tier is deep,
  propose and let the athlete adopt, decline with a reason or defer. When adherence is `low`,
  present a smaller schedule with the same weekly hard sets per muscle. The rotation position is
  confirmed, not asked.
- **Patterns.** Raise an Observation when something has held across check-ins; retire one that
  stopped holding. Cite the exposures or notes it rests on (`coach query`).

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
`coach status`, `coach checkin open`, `coach checkin record`, `coach query`, `coach publish`
```

## Worked example: `program`

The heaviest judgement in the set, under budget (about 4.1k characters). Decided on wayfinder
ticket [Worked program and onboard skills](https://github.com/joeuk89/strength-coach/issues/36),
2026-10-31. It names no weekday, coach or gym: a fixed session is any session the athlete does
not control, and "the PT Tuesday" is profile prose. Design-level coverage (every pattern, each
muscle twice) is this Judge's and not a code check: `muscle_no_hard_sets` already catches what
a missing hinge or row looks like in muscle terms, and a carry has no muscle of its own. A
program that ships without a hinge while the muscle check stays quiet is the evidence to add
one. The phase judgement reads age and height from the profile and applies no formula, so
neither returns to `[athlete]` (`instance.md`).

```markdown
---
name: program
description: Authoring or revising a program version. Use for the first program once the
  profile and Goal exist, at a block boundary, after a cadence signal or a sustained stall,
  when a swap has persisted, when a parked session is promoted, or when the athlete's days,
  kit or fixed sessions change. Also /program.
---

## Read first
The profile, once. For a revision, the progress report from `coach progress` and the current
version from `coach program show --draft`. For a first program, the imported history and any
routines in the mirror, read as what the athlete has done, never as what they should do next.

## Ask
State for confirmation what is already known: the days and minutes, each location and its kit,
and every session the athlete does not control (coach-led, a sport, a class) with its day and
what it trains. Ask only what is missing: the lifts they want to feel first, exercises they
refuse or love, and for a revision what the last block taught them that the report cannot show.
One message; follow up only for a gap that blocks the design.
On a milestone's `not_enough_weigh_ins`, ask for a weigh-in.

## Judge
- **The split.** Fit the week to the days the athlete has, never the reverse. Each muscle
  twice across a rotation week where the days allow, once with a reason where they do not. A
  fixed session covers what it covers, its estimated sets count, and the designed sessions fill
  around it: never the same muscles hard the day after. Fewer sessions done beats more sessions
  missed; under `low` adherence design the smaller week with the same hard sets per muscle.
- **Coverage.** Every pattern in the rotation. The hinge and a carry go in on purpose because
  they are dropped first; `muscle_no_hard_sets` sees a muscle, not a pattern.
- **Order and time.** Priority lifts first (`priority_lift_not_first`), the heaviest work while
  fresh, accessories last and the first cut when `session_over_minutes` fires. Read each
  session's estimate against its `minutes` in the dry run; cut accessories first where it runs
  close. The estimate is scaled by how long their own sessions take; where it is not `calibrated`,
  say it may run longer. Superset small lifts to buy time, never the compounds.
- **Scheme, RPE and rest per line.** A top set and back-offs on a load-bearing priority lift,
  double progression elsewhere, a ladder while a lift is assisted (`assistance_ladder` takes one
  back-off group too, `back_off_rungs` easier). A coarse rack, a new lift or a technique lift
  stays on reps. `scheme_off_emphasis` marks each departure; acknowledge it
  with the reason or change the line.
- **Dose.** The filled targets open a block, they do not cap it. Raise a muscle the report shows
  behind and under target; leave what is growing alone. A deficit keeps the dose, a surplus can
  carry more; `dose_off_band` names the departure. An older athlete, or one who recovers slowly,
  earns the shorter block and the fuller deload, not a smaller dose.
- **Signals.** Answer `cadence_slow` and `cadence_fast` only with a move the flag lists, the
  Decision citing the flag. A stalled double-progression line wants sets, a swap or a new rep
  range, never a new scheme. RPE rising everywhere is fatigue for the deload policy; on one
  line it is technique or a niggle.
- **Stall steps.** On a stalled priority lift, make the change its current stall step names: the
  newest taken if the program does not have it yet, or `next` once due. `check` changes nothing,
  then come `sets`, a `variation`, and only as the `last_resort` a swap, or a new scheme a signal
  lists. Record it as a `stall_step` Decision with the reason, unless the check-in already did.
  `falling`: settle recovery first. `holding`: no step.
- **Emphasis and Phase.** The Goal's kind unless this block serves it better another way
  (`emphasis_off_goal`): maintenance when life asks for less, a strength block when a milestone
  is close. Re-read the Phase at every boundary against the trend the report shows and what the
  athlete says about their body; a new Phase travels in the Goal draft.
- **Milestones.** A new one counts from the day it is adopted, a restated one keeps its date. On
  `milestone_already_met`, ask whether the athlete is winning the level back or it should count, and
  set `counts_from` to suit.
- **Next steps.** Read the open ones in the report. Make a met one on the athlete's yes and
  record its follow-up `resolved`. A move the athlete agrees to beyond this version is a
  `[[follow_up]]` with a `condition` (`coach schema --registry follow-up-conditions`), never a
  block written ahead.
- **Kind.** A swap, a scheme change or a session changed inside the same split is an `amend`.
  A new split, emphasis or Phase is a `redesign`; one mid-block is acknowledged with why the
  block cannot finish (`block_open_at_redesign`).

## Explain
Walk the athlete through the week as they will live it, session by session, then the rules
that move it week to week. Say why each exercise is there and what would earn a swap. Quote
every load, set count and filled default from the adopt dry run; never retype one. For a
revision, lead with what the report says changed and what this version does about it.

Run the verb's dry run and tell the athlete what it will record, every load quoted from it and
nothing of the system named; they say yes before the verb records it.

Once their records are written, end with `coach publish`; that yes covers it, so do not ask again.
If nothing was recorded, skip it. On `remote_behind`, tell the athlete in plain words that their
records are saved here but not backed up.

## Verbs
`coach status`, `coach progress`, `coach program show`, `coach program adopt`,
`coach goal adopt`, `coach query`, `coach record`, `coach schema`, `coach publish`
```

## Worked example: `kit`

Under budget (about 2.8k characters). It owns every location write, so `onboard` names no skill
and `cutover.md` step 2 is one run of it. The athlete says what they have; the skill does the
files and the command.

```markdown
---
name: kit
description: Where the athlete trains and with what. Use after `coach init` when coach.toml has
  no location, or when the athlete reports equipment bought or lost or a new place to train.
  Writes the location, its inventory and its kit tables; the athlete runs nothing. Also /kit.
---

## Read first
`coach status`, for the locations recorded and whether any kit tables are stale. For a change,
the location's `kit/<name>.json` as it stands.

## Ask
Where they train, and for each place: a plate pool they load themselves (bar, adjustable
dumbbells, plates and collars), or fixed kit (a dumbbell rack, machines, a bar with a known
step). For a plate pool: every plate with its count and weight, the locking hardware, each
implement's bare weight and limit, which hardware each implement uses (collars, screws or
none) and whether a handle is loaded as a pair or single. For fixed kit: the step per
implement, the bar's weight, the dumbbells on the rack. A new purchase: what it is, how many,
what it weighs.

## Judge
- **Kind.** A place where the athlete builds loads from plates is `plate-pool`; anything else
  is `grid`. One pair of adjustable dumbbells with a dial is `grid` with an increment and a
  maximum.
- **Inventory.** Write `kit/<name>.json` in plate-pool's inventory format 1: `format: 1`,
  `name`, `lengthUnit`, `bore` on each plate type, `stackLength` on each plate but a `block`
  one, `kind` on each implement; no `positions` or `symmetric`. Mark a weight `verified` only when the maker states
  it, `owner` when the athlete weighed it, else `unverified`. Then run
  `npx plate-pool achievable --inventory kit/<name>.json > kit/<name>.achievable.json`; a
  schema error is the athlete's answer to fix, never a value to guess.
- **Location.** `[location.<name>]` is `kind = "plate-pool"`, `kit = "<name>"`, `implements`,
  and one `[location.<name>.implement.<id>]` table per implement `implements` names. Give
  `hardware` (an id from that implement's hardware options, or `none`) to every implement with
  options, the dumbbell included; never leave it to a default. When the options each reach part
  of the implement's range (one screw to 80 lb, a longer one from 67.5 to 120 lb), give a list
  instead, preferred hardware first, since the first id keeps a load two tables share; add
  `none` to keep the bare handle. Add `single = true` only on a handle loaded single.
- **Map.** `implements` names one implement at the location for every equipment kind the
  athlete's exercises use, or the kind is unsupplied there and `equipment_unsupplied` says so
  at adopt.
- **Rack change.** Say what the new tables reach that the old did not, and what they lose:
  the bar's top row, the heaviest pair, any load in the plan in force that no longer exists
  (`frozen_load_off_rack` at the next draft).

## Explain
The location as it will be written, the rack change in loads, and which planned loads it
touches. The athlete sees the files and says yes before `publish` commits them.

## Verbs
`coach status`, `coach publish`
```

## Worked example: `onboard`

Under budget (about 3.3k characters). It writes the profile, the Goal and the Phase and stops;
the first program is `program`'s moment, so the first conversation is two skill loads like the
core loop. `cutover.md` step 4 splits the same way. A priority lift is unbounded in number and
the Judge says what each costs instead of capping them.

```markdown
---
name: onboard
description: The first conversation with an athlete. Use after `coach init`, when no profile
  exists, or when the athlete wants to start over on who they are and what they train for.
  Writes the profile, the Goal and the Phase; the program is the next moment. Also /onboard.
---

## Read first
`coach status`, for what init recorded and whether a history was imported. With a history, the
exposures and weigh-ins from `coach query`, as evidence of where the athlete is today.

## Ask
One conversation in the coach's voice, in this order because each answer shapes the next: who
they are and how they got here; what they want and why, in their words, until the kind of goal
is plain (bigger, stronger, or both with named lifts); which lifts matter most and any number
that would mean something to them; how their body is (age, height, injuries, limits, and weight
if they volunteer it); the week as it stands (the days and minutes already recorded, stated for
confirmation; the sessions they do not control; where they train and with what kit); and how
they want to be coached (voice, how much a week may change, what a bad night does to a
session). A fact the history answers, what they lift, how often, their bodyweight, is stated
for confirmation, never asked.

## Judge
- **Goal kind.** Strength when the athlete names numbers on lifts; hypertrophy when they
  describe a look; both is hypertrophy with priority lifts. Maintenance is never a goal.
- **Priority lifts.** Any number, each one the athlete can train most weeks on the kit they
  have. Say what each costs before they name it: a strength scheme, its own weekly dose, first
  place in its session, a test single every light week, the first question at every check-in. A
  lift possible only at a second location is a milestone, not a priority.
- **Milestones.** Each measurable on one lift with no deadline; a dated target waits for the first
  check-in as a follow-up. Each counts from the day it is adopted, so a lost level can be won back;
  set `counts_from` earlier only when an old best should count. Set them from the history where
  there is one, from the athlete's words where not, and never from a formula.
- **Phase.** Deficit when the athlete wants to be leaner and the trend is flat or rising;
  surplus when they want to be bigger, are lean by their own account and the trend is flat;
  maintenance when unsure, in the first weeks of coaching, or when weight is not the point,
  until coach's call. The rate is the kind's default; a bodyweight condition only when the
  athlete has one. Calories are the athlete's own tool, never this conversation.
- **Prose or record.** A current pain or limit is a niggle with a constraint at the first
  check-in; a lift the athlete refuses is a coaching preference; a fixed session is part of why
  the week has its shape. Nothing goes in the profile that a record holds.
- **Done.** Onboarding ends when the profile, Goal and Phase are written. It designs no program.

## Explain
Read the profile back to the athlete, in their words and yours: who, the goal and why, the
week's shape and why it has it, limits, how they want to be coached, history. Then the Goal and
Phase as the draft states them. Say what changes each: the Goal when the aim changes, the
profile when they say so, the Phase at a check-in or a block boundary.

Run the verb's dry run and tell the athlete what it will record, every load quoted from it and
nothing of the system named; they say yes before the verb records it.

## Verbs
`coach status`, `coach query`, `coach goal adopt`
```
