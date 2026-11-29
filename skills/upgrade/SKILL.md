---
name: upgrade
description: Bringing the instance up to the installed engine. Use when `coach status` stops on
  `engine_pin_mismatch` or warns `generated_file_drift`, or when the athlete asks to update or
  upgrade their coach. Also /upgrade.
---

## Read first
`coach upgrade --dry-run`: the versions it moves between, what it migrates, the files it
rewrites and any notes for the athlete.

## Ask
Nothing but the yes. An upgrade holds no coaching question.

## Judge
- **First.** While the instance is behind the engine nothing else can be read or recorded.
  Upgrade, then return to what the athlete came for.
- **Unsaved changes.** On `git_tree_dirty`, publish the athlete's pages with `coach publish` on
  their yes, then upgrade.
- **Notes.** When the dry run carries notes, give the athlete each one in plain words before
  they say yes.
- **Nothing to do.** When the dry run changes nothing, the instance is level with the installed
  engine. An athlete who expected a newer coach has not updated the coach itself yet.
- **The engine is the older one.** When `engine_pin_mismatch` says the engine is older than the
  instance, the instance was upgraded on another machine and only the athlete can catch this
  one up.
- **Updating the coach itself.** The athlete does it, in a terminal, and these are the only
  commands that reach them: `claude plugin marketplace update strength-coach`, then
  `claude plugin update coach@strength-coach`, then a restart of Claude Code.

## Explain
In plain words: the coach has been updated and their records move to its new shape. Nothing in
their training, their history or Hevy changes, and the step is saved so it can be seen later.
After it, carry on with what they asked for.

Run the verb's dry run and tell the athlete what it will record, every load quoted from it and
nothing of the system named; they say yes before the verb records it.

## Verbs
`coach status`, `coach upgrade`, `coach publish`
