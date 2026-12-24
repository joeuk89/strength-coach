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
week's shape and why it has it, limits, how they want to be coached, history. Then the goal and
where they are in it, as the Draft states them, in plain words. Say what changes each: the Goal
when the aim changes, the profile when they say so, the Phase at a check-in or a block boundary.

Run the verb's dry run and tell the athlete what it will record, every load quoted from it and
nothing of the system named; they say yes before the verb records it.

## Verbs
`coach status`, `coach query`, `coach goal adopt`
