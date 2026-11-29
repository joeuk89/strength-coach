# strength-coach

A strength coach that runs inside Claude Code. You talk to Claude about your training; Claude plans
your week, reviews it with you at each check-in and pushes the sessions to Hevy, the workout app.
Underneath sits the `coach` engine. It owns everything that must be exact: arithmetic, units,
rounding loads to the plates and dumbbells you own, safety bounds, data integrity and the shape of
what goes to Hevy. Claude owns the coaching judgement and records a reason for every decision.

**The engine never changes or deletes your existing Hevy workout history.** It reads workouts and
weigh-ins, and its only writes are creating and updating routines, creating routine folders and
creating custom exercise templates (ADR 0011, `ALLOWED_WRITES` in `src/coach/hevy/client.py`).

## Contents

- [Quick start](#quick-start): install and create your instance
- [Your first week, step by step](#your-first-week-step-by-step)
- [Using the coach week to week](#using-the-coach-week-to-week)
- [Update](#update)
- [Development](#development)

## Quick start

### 1. Check what you need

- [Claude Code](https://claude.com/claude-code)
- [`uv`](https://docs.astral.sh/uv/), which also fetches Python 3.12 if you don't have it
- git, with a committer name and email set
- Optional: a Hevy Pro account and its API key, if you log workouts in Hevy
- Optional: Node, if you train at home with a plate set (the coach runs `npx plate-pool` to work
  out which loads your plates can make)

### 2. Install

Paste this into a terminal:

```
claude plugin install coach --marketplace joeuk89/strength-coach
```

That is the whole install. The plugin carries the coaching skills, the guard rails and the
engine; the engine builds itself the first time Claude Code uses it, which takes a few seconds
and needs a network connection.

### 3. Create your instance

Your instance is a folder that holds your own training data: your settings, your profile, your
history and the pages the coach writes for you. Make an empty folder and open Claude Code in it:

```
mkdir ~/training && cd ~/training
claude
```

Then say:

> **You:** Set up my strength coach.

The coach asks a few questions, each with a default you can accept:

| Question | Default |
| --- | --- |
| Units for loads and for bodyweight | kg |
| The day your training week starts | Monday |
| Your timezone | your machine's |
| The days you can train | every day |
| Minutes in a usual session | 60 |
| Days between check-ins | a week |
| Whether you log workouts in Hevy | |

It shows you what it will create and asks for your yes.

If you use Hevy, the coach asks you to save your API key in a file named `.env` in the folder,
as one line: `HEVY_API_KEY=your-key`. Don't paste the key into the conversation. Git ignores
that file. The coach then reads your whole Hevy history, so it starts from what you can lift
today.

The folder is a git repository. Push it to a private remote if you want a backup.

From here on you talk to the coach in plain words, always from this folder.

## Your first week, step by step

The coach notices what's missing and walks you through setup, one conversation at a time. You can
do them in one sitting or spread them out; the coach picks up where you stopped. The coach records
nothing until you say yes.

### Conversation 1: your kit

The coach asks where you train and what you have there: a gym, a home plate set, or both. It uses
this to round every load to something you can put on the bar.

> **Coach:** Before we talk training, where do you lift, and what kit do you have there?
>
> **You:** At home. A barbell, two dumbbell handles, and plates: 4×10 kg, 4×5 kg, 4×2.5 kg and
> 4×1.25 kg.

### Conversation 2: about you

The coach asks about your training history, what you want and why, which lifts matter most to
you, and anything to work around. If you have a Hevy history, it states what it already knows and
asks you to confirm, instead of asking again. It ends by reading your profile and goal back to you.

> **You:** I've lifted on and off for three years. I want a 100 kg bench and to look bigger
> through the shoulders. My left knee complains on deep squats.

### Conversation 3: your program

The coach designs a program around your days, kit and goal. It walks you through each session,
says why each exercise is there and explains how the loads will move from week to week. Ask for
changes until it suits you, then approve it.

> **You:** Let's build my program.
>
> **You, later:** Can we swap the lunges for something easier on my knee?

### Conversation 4: your first week

The coach plans the week's sessions with every load, set and rep. Once you approve, it sends them
to Hevy as routines. Before anything goes to Hevy, you see exactly what will change.

> **You:** Plan my first week.

### Train

Open Hevy, start the coach's routine for the day and log your sets as usual. Log an RPE on your
sets when you can; the coach reads it and won't ask how the lift felt.

### Your first check-in

At the end of the week, tell the coach. It pulls your workouts from Hevy, shows you what it
already knows and asks only what it can't: how you feel, how you slept, any aches. You answer its
short list of questions by number.

> **You:** Time for my check-in. Felt good this week.
>
> **Coach:** *(shows the week: sessions done, lifts that moved, and three numbered questions)*
>
> **You:** 1. Slept badly Tuesday, fine otherwise. 2. Knee was fine. 3. Yes, count Friday.

Then ask for next week. The coach adjusts each load from what you did, explains every change and
sends the new routines to Hevy once you approve.

> **You:** Plan next week.

## Using the coach week to week

Every week runs the same way:

1. **Train.** Start the day's routine in Hevy and log your sets.
2. **Check in.** At the end of the week, say "time for my check-in" and answer the questions.
3. **Plan the next week.** Say "plan my week", read the changes and approve them.

The coach tells you at the start of a session when a check-in is due.

### When plans change midweek

Tell the coach when it happens. It reworks the week and updates Hevy once you approve.

- "I'm away Thursday, can we move lower body to Saturday?"
- "My shoulder's sore, can we swap overhead press this week?"
- "I've only got 30 minutes today."
- "I've got a cold, I need an easy week."

### Other things to ask

- "How's my bench going?"
- "Why did my squat drop this week?"
- "I bought a pair of 30 kg dumbbells."
- "I've joined a gym, here's what it has."
- "This block's nearly done, what's next?"

### Slash commands

You can also start a step with a slash command:

| Command | Use it to |
| --- | --- |
| `/coach:check-in` | Review your week |
| `/coach:plan-week` | Plan next week, or change this one: move, drop or swap a session |
| `/coach:program` | Rework your program, for example at the end of a training block |
| `/coach:kit` | Add a place to train, or record equipment you bought or lost |
| `/coach:onboard` | Start over on who you are and what you train for |
| `/coach:setup` | Create your instance in a new folder |
| `/coach:upgrade` | Bring your instance up to an updated plugin |

### You stay in charge

- The coach records nothing until you say yes.
- Before anything goes to Hevy, you see exactly what will change and approve it.
- Every coaching decision is saved with its reason, so you can always ask why.
- The coach writes readable pages into your instance: this week's plan under `pages/week.md`, each
  routine, your progress and every check-in.

## Update

An update has two parts: the plugin, then your instance.

**1. Update the plugin.** Paste these into a terminal, then restart Claude Code:

```
claude plugin marketplace update strength-coach
claude plugin update coach@strength-coach
```

To skip this step in future, turn on auto-update for the `strength-coach` marketplace: run
`/plugin` in Claude Code and open the Marketplaces tab.

You always get a tagged release, never work in progress.

**2. Upgrade your instance.** Open Claude Code in your instance folder. The coach sees that the
plugin is newer than your instance, shows you what the upgrade will change and asks for your
yes. You can also say "upgrade my instance". One approved step then:

- migrates your data to the new version's shape,
- adds any new exercises to your library,
- rewrites the files the engine owns (`CLAUDE.md` and `.claude/settings.json`),
- records the new engine version in `coach.toml`, and
- commits the result, so git holds the state before and after.

Until you upgrade, the coach stops before touching your data. Nothing is migrated behind your
back. If your instance has unsaved changes, the coach publishes your pages first, with your yes.

### Coming from 0.9 or earlier

Earlier versions needed a second install, `uv tool install`. Remove it once, or the old engine
keeps running in place of the plugin's:

```
uv tool uninstall coach
```

Then update as above. If you forget, the coach reminds you at the start of a session.

## Development

Clone the repo, then open Claude Code in an instance folder with the plugin loaded from your
checkout. The skills, the hooks and the engine all run from your working copy:

```
git clone https://github.com/joeuk89/strength-coach
cd ~/training
claude --plugin-dir <path to your strength-coach checkout>
```

Claude runs the `coach` CLI on your behalf. To run it yourself, call
`<checkout>/bin/coach`: `--help` lists its verbs, and `schema <verb>` gives one verb's arguments
and output. `tests/fixtures/instance/` is a complete example instance.

The checks:

```
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run pyright
```

CI runs these five on every push and pull request (`.github/workflows/ci.yml`). Tests make no
network calls and no live Hevy calls.

To release: set the new version in `pyproject.toml`, run `uv lock`, set the same version and
its `vX.Y.Z` tag in `.claude-plugin/marketplace.json`, commit, then tag the commit and push
both. A test fails while the three disagree.

## Learn more

- `GLOSSARY.md`: the domain terms (Instance, Program version, WeekPlan, Draft, check-in and more).
- `docs/spec/`: how each part behaves; `verbs.md`, `skills.md` and `instance.md` are good starts.
- `docs/adr/`: the architecture decisions and why they were made.
