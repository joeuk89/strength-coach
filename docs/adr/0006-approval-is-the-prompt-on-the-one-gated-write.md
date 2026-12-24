---
status: accepted
date: 2026-10-26
amended: 2026-10-31 by wayfinder #46 (the Approval record is `approved_at` and `write_plan_hash` on the `week_plan` row, no route); 2026-10-31 by wayfinder #43 (the hook gates every verb declared `writes: hevy` or `git` through its dry run; the Hevy deny is every method on `/v1/workouts*`, ADR 0011); 2026-11-07 by wayfinder #230 (the gate also covers `writes: github`, the `report` verb; its prompt shows the full issue body the athlete approves and is exempt from the 40-line budget, `docs/spec/voice.md`); 2026-11-08 by wayfinder #277 (a ladder line below the top rung ends with the next rung's exercise name, in the Hevy note's wording); 2026-11-09 by the owner's review of PR #305 (a ladder line carries its rung label and the next rung's, not the next exercise's name; a line the return band steps back shows that week's rung label and no next rung); 2026-12-24 by the owner on #410 (reverses the permission prompt: the yes in the conversation is the approval, and the hook refuses or stays silent and never asks); 2026-12-24 by #411 (the yes to a session's records covers the `publish` that saves them); 2026-12-24 by #427 (the Hevy host may be a pattern; a bare variable host needs `hevy` in the command); 2026-12-24 by #430 (a verb known only when the shell runs it is refused)
---

# Approval is the human's yes to the one gated write, bound by a Write plan hash

Approval has no verb of its own. It is the athlete saying yes to `coach plan apply`, the one
verb that writes to Hevy: in Claude Code, in the conversation, after the agent has told them the
week, its changes and their reasons from the verb's dry run; in a terminal, at the verb's own
`[y/N]` prompt on a TTY. The yes is bound to exactly what gets pushed by a hash, the Write plan,
that the dry run prints and the real run must be handed back and recompute. The draft is the plan
file; the WeekPlan row is born approved inside the `plan apply` transaction.

## The reversal, and what it costs

Until 2026-12-24 the approval in Claude Code was a permission prompt: a PreToolUse hook filled it
with the dry run, and nothing the agent could produce counted as a yes. The owner removed it. The
athlete had already said yes in the conversation, so they approved everything twice, the second
time over a shell command or raw dry-run output, and they always approved it.

The cost is that the prompt was the one approval step the agent could not bypass. Nothing in code
now proves that the athlete said yes, or that they were shown what the dry run says: an agent
that skips the question can write to Hevy, git or the issue tracker. The skills and the generated
`CLAUDE.md` tell it to ask. What the code still guarantees is that a push is exactly the plan
whose hash was handed back, that a write whose dry run is refused does not run, and that workout
history stays closed: the client has no write for it and the hook refuses any direct call. This
holds for every athlete; no setting brings the prompts back.

## Considered options

- **The yes in the conversation, the hook refusing what it cannot vouch for (chosen).** One
  ceremony, in coaching words.
- **The permission prompt on the gated write.** We did this and dropped it: safe against an agent
  that stamps its own plan, but it asked for a yes the athlete had already given.
- **The prompts as a setting, off by default.** Two approval paths to keep and test, for a prompt
  that adds nothing to a yes already given.
- **A separate `plan approve` step the human types.** Under Claude Code the agent could type it,
  so it is a second ceremony for no extra safety. This was the old
  `overlay approve`, which sat on the auto-allow list and so was self-stamped.
- **Both.** The second step adds only the chance that the approved row and the pushed plan drift.

## The Write plan

- `plan apply <file> --dry-run` prints the summary and the hash. `plan apply <file>` refuses
  without `--expect <hash>` and refuses when the recomputed hash differs. The hash covers the
  WeekPlan row that would be frozen (overrides, derived prescriptions, rotation position), the
  list of Hevy writes, and the current version of each routine touched. A history import, an
  edited file or a routine changed in the Hevy app between dry run and apply all change it.
- The hook compares the flag to its own dry run and refuses when it is missing or stale.

## The hook

- PreToolUse on Bash. It refuses with a reason or gives no answer, which leaves the command to the
  permission rules. It never asks and never answers allow, and it does the same in every
  permission mode, headless included.
- It finds coach verbs whose declaration says `writes: hevy`, `git` or `github` (never a
  hard-coded name) and runs their `--dry-run`, which every such verb declares
  (`docs/spec/verbs.md`). A dry run that passes gets no answer; one that is refused refuses the
  command with the same reason.
- A Writing verb it cannot vouch for is refused, and the reason says what to do instead: a word
  known only when the shell runs it (write the command out with literal values), arguments that do
  not parse, a dry run that fails.
- The same goes for the verb itself: when the words name no verb and one in the verb's place holds
  a variable, a command substitution, a brace pattern or a wildcard, the command is refused, with
  `--dry-run` or `--help` too. The verb's place is each word up to the point where a literal word
  rules out every verb, options aside, so `coach plan $V` is refused and `coach nonsense $X` is
  not. The rule gives no answer when the hook knows the program never runs its arguments, as in
  `grep coach *.md`, or for `find` and `git` without a form that runs a command, such as `-exec`
  or `bisect run`. Any other program may be a wrapper such as `timeout 5`, so the rule covers it.
- A raw HTTP call to the Hevy API in a Bash command is refused. On `/v1/workouts*`, or a pattern
  that can expand to it, that is every method, GET included, because no command may touch workout
  history (ADR 0011: the client's allow-list is four endpoints and workout POST is not among
  them). On any other path the reason names the coach verbs to use. Permission config also denies
  `WebFetch` to the Hevy host.
- The Hevy host may be a pattern. The hook refuses a URL whose host can expand to it: a brace or
  bracket pattern with one alternative that spells it, or a variable or command substitution that
  could complete it in a command that also contains `hevy`, in any case. An HTTP client's argument
  that starts with a variable, such as `curl $URL`, counts as a URL, unless it is the value of an
  option such as `-o`. The limit: `https://$HOST/...` in a command with no `hevy` in it gets no
  answer, because refusing it would block unrelated calls.
- A command that mentions coach or the Hevy host and that the hook cannot read is refused, with
  the reason and the advice to write it plainly.
- If the hook itself fails, it refuses a command that mentions coach or the Hevy host and gives no
  answer on any other, so a fault cannot block all of Bash.

## Consequences

- **The approval prompt**, the dry run's `prompt` and what the terminal's `[y/N]` shows, is a
  fixed layout budgeted to about 40 lines, held by a test: span and rotation
  position; per session, each line as exercise, sets × reps at load, with the delta against the
  last exposure, and a ladder line ending with that week's rung label and, below its top rung,
  `· Next: <rung label>`, the label the Hevy note's `Next:` line prints, on the same line so it
  adds none, and no `Next:` on a week the return band steps the line back (`prescription.md`);
  every override with its
  kind and reason; warnings; the Hevy actions (folder create, routine update, create and retire,
  template create); then the hash. More is behind `--dry-run --full`.
- **The Approval record** is the WeekPlan row itself: `approved_at` and `write_plan_hash` on
  `week_plan` (`docs/spec/schema.md`), no separate table and no route column (the conversation
  and the TTY are the same yes). Not the summary text: it is reproducible from the frozen row.
  Nothing names the person; one athlete owns the instance.
- **WeekPlan status** is `approved | superseded`. There is no stored draft and no editing an
  approved plan: a changed file applied in the same span creates a new WeekPlan that supersedes
  the old, with its own approval and push, and its dry run shows the delta against the
  superseded plan. ADR 0005's "approval naming a WeekPlan that is not the current draft" is now
  the Write plan hash check.
- **Instance without Hevy:** same verb, same gate, same `--expect`. The dry run shows
  prescriptions with no Hevy actions. Approval is the athlete's commitment to the week's
  numbers, not only a Hevy safeguard.
- **Push fails after the yes** (Hevy unreachable): the WeekPlan and Approval rows persist.
  Re-running the same command resumes the push and refuses if the hash changed.
- **Saying no** leaves no record. The agent takes the reason from the conversation, edits the
  file, and returns with a new hash. There is no partial approval.
- **`publish`** (export, one git commit and a push to the upstream) is its own verb. It also
  follows block close, check-ins and imports, so it is not folded into `plan apply`. At the end
  of a check-in, program or planning session the athlete's yes to the records covers it, since it
  only saves what they agreed to; anywhere else it takes its own yes.
- The shell-command parser ports trimmed from the old `gate.py`; it is the hook's only logic of
  its own (ADR 0002).
