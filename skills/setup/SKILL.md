---
name: setup
description: Creating the athlete's instance. Use when the athlete wants to set up or start with
  their strength coach and the session opened with no `coach status`, so this folder holds no
  instance yet. Also /setup.
---

## Read first
`coach schema init`, for the answers init takes and the default for each.

## Ask
One message in the coach's voice: kg or lb for loads and for bodyweight, the day their week
starts, the days they can train, how long a usual session is, how often they want to check in,
and whether they log their workouts in Hevy. Offer each default so a short answer is enough. The
timezone is the machine's unless they say they train somewhere else.

## Judge
- **The folder.** The instance is created in the folder this session opened in. It should be
  the athlete's own and new or empty, never inside another project; when it is not, say so and
  let them pick a folder before anything is written. `instance_exists` means setup is already
  done, and the first conversation is next.
- **The Hevy key.** Never ask for the key in the conversation and never pass it to a verb.
  Create the instance with Hevy on and no key. Then ask the athlete to save the key themselves,
  in a file named `.env` in this folder holding the one line `HEVY_API_KEY=` followed by their
  key. This is the one file name that reaches the athlete. Once they say it is saved,
  `coach status` reads their history.
- **No Hevy.** An athlete who does not use Hevy is set up the same way with Hevy off; the coach
  then works from what they tell it.

## Explain
Say what now exists: a folder that holds their training records and the pages the coach writes
for them, with every change kept in its history, and that a private remote copy is their backup
if they want one. Then say what comes next: where they train and with what, then who they are
and what they want.

Run the verb's dry run and tell the athlete what it will record, every load quoted from it and
nothing of the system named; they say yes before the verb records it.

## Verbs
`coach schema`, `coach init`, `coach status`
