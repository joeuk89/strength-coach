# Verb set and default outputs

The seventeen verbs the agent, the hooks and a human terminal can run, what each returns by
default, what a second identical call does, and the rule for adding one. Decided 2026-10-31
(wayfinder #16). The architecture they sit on is ADR 0002: a CLI over plain service functions,
one JSON envelope per call, one declaration per verb generating `--help`, `schema` and the
contract tests. Amended 2026-10-31 by [Verb, hook and validation amendments](https://github.com/joeuk89/strength-coach/issues/43):
the `writes` declaration field, `--dry-run` on every Writing verb, the exit-class codes, the
Draft-local key, `notes` in the plan Draft, and what `status` and `query` return. Amended
2026-11-07 by the `report` verb (`voice.md`, "Reporting"): the seventeenth leaf, declared
`writes: github`. Amended 2026-12-24 by the owner on #410: no verb raises a permission prompt
(ADR 0006). Amended 2026-11-27 by the owner on #362: no envelope has a size budget, a list
returns whole by default, and only the history views page.

## Budget and admission

A **verb** is one leaf the agent can run: `coach status` is one, `coach checkin open` and
`coach checkin record` are two. A noun groups leaves only where two or more actions share it.

The v1 set is seventeen leaves and that is the cap. A leaf is added later for exactly two reasons:

1. A write the agent must make that no existing verb can make (ADR 0005: every hard
   constraint sits downstream of a record the agent can change through a verb).
2. An inline filter in the transcript benchmark (`benchmark.md`) that `--fields` cannot remove.

Convenience never qualifies. The baseline transcripts held 119 inline Python filters: 14 were
hand edits of data files (now the `record` verb and the Drafts), 27 unwrapped an envelope after a
write, 25 projected fields, 5 discovered a schema, 15 stripped a stray `coach:` prefix the old CLI
printed before its JSON, and the rest asked the six questions the `query` views answer.

## The seventeen

| Leaf | Kind | Does |
| --- | --- | --- |
| `status` | read | where we stand and what needs attention; what the SessionStart hook shows |
| `schema [verb ...] [--registry <name>]` | read | the verb declarations as JSON Schema, or one registry as data; a two-word verb is given as two words or quoted as one |
| `import [--full]` | store write | Hevy workouts append-only with tombstones (ADR 0011); kit is a committed file, never imported (ADR 0021); like every verb, rebuilds a missing database from `export/` first (`schema.md`, "The rebuild") |
| `checkin open [--date <d>] [--tier light\|deep] [--readiness poor\|ok\|good] [--sleep poor\|ok\|good]` | store write (the pull) | the check-in card (`check-in.md`) |
| `checkin record <draft> [--dry-run]` | store write | the Check-in row plus every record the file carries |
| `record <draft> [--dry-run]` | store write | ledger writes outside a check-in, any mix of record kinds |
| `plan draft [--week <monday>] [--out <path>] [--refresh <path>]` | store write (the pull), writes a Draft file | derives the week's Prescriptions, writes the plan Draft (with the window's Athlete notes as context and an empty acknowledgement stub per warning), returns its path and summary; `--refresh` re-derives an edited Draft in place |
| `plan apply <draft> [--dry-run] [--expect <hash>]` | Writing verb (Hevy) | the one Hevy write (ADR 0006, 0011) |
| `program show [--draft [--apply-plan <week>]]` | read, may write a Draft file | the version in force, or the current version as a Draft to edit |
| `program adopt <draft> [--dry-run] [--position <week>]` | store write | a new Program version (`program.md`) |
| `goal adopt <draft> [--dry-run]` | store write | the Goal, and a Phase opened or closed in the same file (`goals.md`) |
| `progress` | store write (the pull) | the progress view (`goals.md`) |
| `query <view> [params]` | read | one of the eight read views below |
| `publish [--dry-run]` | Writing verb (git) | export, pages, the athlete-authored files (`coach.toml`, `profile.md`, `kit/`), one commit (ADR 0001, 0012, 0021), then a push of the branch to its upstream ("The push") |
| `upgrade [--dry-run]` | Writing verb (git) | migrate, export, bump the pin, regenerate, commit (ADR 0007) |
| `init [--dry-run] [--pin <X.Y.Z>]` | Writing verb (git) | create an instance (`instance.md`), then the full pull when Hevy is on and a key is set |
| `report <draft> [--dry-run]` | Writing verb (github) | file a bug or a Gap on the engine's issue tracker, the engine's footer and labels added (`voice.md`, "Reporting") |

Kinds: a **read** changes nothing (`program show` may write a Draft file, below). A **store write** changes
only the engine's own store. A **Writing verb** changes Hevy, git or the engine's issue tracker.
The kind is one declaration field, `writes: none | store | hevy | git | github`, and nothing else
separates them: the hook runs the dry run of a verb declared `hevy`, `git` or `github` and
refuses the command when that is refused, and `coach schema` prints the field. No verb of any
kind raises a permission prompt: the athlete's yes in the conversation is the approval
(ADR 0006). The five Writing verbs are `plan apply` (`hevy`), `publish`, `upgrade` and `init`
(`git`), and `report` (`github`). Every one declares `--dry-run`, which is what the agent tells
the athlete from: `plan apply` the Hevy actions and the hash (ADR 0006), `publish` the files it
would write, the athlete-authored files it would commit, the export row counts per table and
whether it would push,
`upgrade` the migrations it would run and the files it would regenerate, `init` the tree it would
write, `report` the repo, title, labels and the whole issue body. A Writing verb's dry run
touches no file.

A Draft verb's dry run runs the real write inside its transaction and rolls back instead of
committing, so the ids it reports are the ones the next real run assigns, barring another write
in between. A Writing verb's dry run opens no transaction.

A Draft verb's declaration names the Draft it reads, so `coach <verb> --help` and `coach schema
<verb>` give the file's shape as well as the arguments: its `draft` holds the kind, a JSON
Schema recorded from the verb's own parser over a minimal example and coverage Drafts (so it
cannot drift from what the parser reads), and the example. A scheme's params come from the
`schemes` registry and the record tables from `record-kinds`, `check_in_only` kinds in the
check-in file's schema alone, and an annotation's params from `annotation-kinds`, which names
each kind's target and params; the parser refuses a param its kind does not declare or a
required one left out. The plan Draft's schema marks the keys `plan draft` writes and `plan
apply` ignores on read (`supersedes`, `note`, `[[session]]`, `[[flag]]`). The schema states
shape, not the cross-field rules the checks and the dry run report.

**The pull.** A verb whose result derives from workouts pulls Hevy first, through the same
service function `import` runs, when `[hevy]` is on: `checkin open`, `plan draft`, `progress`,
`program adopt` (its dry run included, since the warnings read the last exposures) and `init`,
which runs it last, after its commit. With no previous import the pull is full. It runs every
time; there is no freshness window and no offline flag. Hevy unreachable refuses the verb (exit
4, `hevy_unreachable`) with nothing written; `init`'s tree stands and the next pulling verb runs
the full pull. The verb's `result` carries the `pull` object `import` returns (`kind`, `window`,
`workouts` new, versioned, gone, back, `weigh_ins`, `routines`, `folders`, and `rebuilt` when the
store was rebuilt first), and `import`'s standing warnings ride in its `warnings[]`. With no
`[hevy]` table the verb runs as it would without the pull and carries no `pull`. `status`,
`query` and `program show` do not pull: the SessionStart hook runs `status`, and the others read
records rather than derive from workouts. Not a skill step, since a skill never orders commands
(`skills.md`), and not a hook.

**The push.** After its commit, `publish` pushes the current branch to its configured upstream;
there is no flag or config key. `push` in the result says what happened:

| `push` | When |
| --- | --- |
| `pushed` | the upstream now holds every commit, those an earlier run left behind included, even when this run made none |
| `up_to_date` | no commit was made and the upstream lacked none; nothing is sent |
| `no_remote` | the repository has no remote; the commit stands |
| `no_upstream` | there is a remote, but the branch tracks none of its branches; the commit stands |
| `failed` | the push was refused, unreachable or timed out; the commit stands, the exit class is 0 and the warning `remote_behind` says why (`validation.md`) |

The push never forces, pulls or merges. It never waits for a password or a host key: a remote
that asks for one fails. It gives up after 60 seconds. `publish --dry-run` pushes nothing and
gives the `push` a real run would report if its push works, so `pushed` there means it would
push. The dry run and `status` count unpushed commits from local git, with no network call, so
both know the upstream as of the last push or fetch.

Not leaves, and why:

- **`plan validate`**: `plan apply --dry-run` is the only check. It validates the Draft, diffs
  against the stored routine projection offline, and prints the Write plan hash. No second verb
  can disagree with the one that writes.
- **`explain`**: the plan Draft already carries evidence and constraints per line (ADR 0005);
  `--full` on a line and the `query` views cover the rest.
- **`sync`, `log add`, `niggle`, `followup`, `annotate`, `decide`, `observation`, `phase`**:
  `import` is the pull by hand, and every verb that reads workouts pulls first; everything the agent records between check-ins goes through `record`;
  Observations and Phases ride in the files that already carry the athlete's yes (ADR 0009,
  `goals.md`).
- **An exercise verb**: an Exercise edit is a record kind (below), not a verb and not a version.
- **A render verb**: pages are files `publish` writes (ADR 0012). No verb prints a page to stdout:
  `checkin open` returns the card as data the agent voices, `program show --draft` returns a form
  by path.

## Envelope and lists

The envelope is ADR 0002's: `schema_version`, `ok`, `verb`, `result` or `error {code, message}`,
`warnings[]`. `coach --version` needs no instance and returns the same envelope with `verb: null`
and `result: {version}`, the installed engine version, as `coach --help` returns its help.
Three rules every leaf obeys:

- **Stdout is exactly one JSON document.** Nothing before it, nothing after it, on any exit class.
  Diagnostics go to stderr. A contract test parses the stdout of every declared example as JSON.
- **No size budget.** No envelope is cut to meet a size. A cut result leaves the agent acting on
  part of the data or spending calls to fetch the rest, and every cap so far proved arbitrary.
  `--fields a.b,c` is a comma list of dotted paths into `result` only, allowed on every verb, and
  excludes `--full`; the envelope's own fields stay, `warnings[]` always present, and a path
  naming one is refused saying so.
- **A list is whole, a history view pages.** A row list carries `count` and `truncated` (or
  `<list>_count` and `<list>_truncated`) and returns every row by default: card field rows,
  `plan draft` flags (every code and every key) and notes, `plan apply` outcomes, `program show`
  sessions, `schema --registry` rows and the `query` views `flags`, `lines`, `routines` and
  `against`. Each is bounded by a week, a program or a registry, and the agent acts on all of it.
  `--last <n>` keeps the first n when the agent asks. Four views read history that grows without
  end, so they page at 50 rows: `query exposures` (every logged exercise), `query readings`
  (Weigh-ins, Sleep nights and Activities), `query ledger` (a record kind's rows and event
  history) and `query exercises` (a search over the whole library). The page is not a budget:
  `truncated` says there is more, `--last <n>` sets the page and `--full` returns every row.
  `schema --registry views` names each view's `page`. A declared field never drops.
- **`--full` adds detail.** It gives each line's history on `progress`, the full pull on
  `import`, one row per flag on `query flags`, every row of a paged view and the whole approval
  prompt on `plan apply --dry-run`. Elsewhere it is accepted and changes nothing.

## Drafts written by the engine

ADR 0002 has documents travel as files the agent wrote. Two reads hand the agent a form it
edits, so they write it: `plan draft` and `program show --draft` write a TOML Draft
(through the one emitter in `render`, ADR 0019) to
`.coach/drafts/<date>-<kind>.toml` (or `--out <path>`) and return the path, the file hash and a
compact summary. The agent edits the file in place and passes the path to `plan apply` or
`program adopt`. The engine never overwrites a Draft, except the one a `plan draft --refresh`
names (below). When the default path already exists and
its content equals what the verb would write (same hash), the verb returns `ok` with that path:
an identical re-derivation is a no-op. When the content differs, the verb writes to the next free
suffix, `<date>-<kind>-2.toml`, `-3`, and returns that path, so an edited Draft is never lost and
a re-draft on one day needs no flag. An explicit `--out` path that exists with different content
is exit 1, `error.code = draft_exists`, naming the path. The glossary's Draft entry is widened
accordingly.

### A Draft-local key

Ids are assigned inside the writing transaction (`schema.md`), so one file cannot cite a record
it raises by id. Any record table in a Draft may carry `key = "<word>"`, unique within the file,
and any ref in the same file may cite it as `<kind>:@<word>` (`evidence = ["niggle:@hamstring"]`,
an Annotation's target, a note's `about`). The writing service resolves every `@` ref to the
assigned id before it writes; the stored rows carry only real ids and the key is not stored. A
`@` ref with no matching key in the file is the violation `draft_ref_unresolved`
(`validation.md`). The same rule serves `checkin record`, `record` and `goal adopt`.

## Default summaries

What each leaf's `result` carries without `--fields` or `--full`. Row lists follow the list rule
(above).

| Leaf | Default `result` |
| --- | --- |
| `status` | in order: engine version against the pin; Hevy on or off, age of the last import, workouts stored (Hevy and manual counts); store schema version; each plate-pool location's kit tables, current or stale against its inventory (`kit_tables_stale`, ADR 0021); plan in force (week, approved date, hash, routines verified or `unverified` against the newest approved WeekPlan, which it names: next week's once `plan apply` has pushed it); the rotation's week and position; program version in force; the current Goal (id, kind, priority lifts) and the open Phase (id, kind, `until`); Block (hard weeks against the ceiling, light week or deload pending); check-in due, its derived tier and the `reasons` it is deep; open niggles and due follow-ups as counts with ids; Decisions in force as counts by kind with ids; current Observations as a count with ids; the outside-plan warnings standing (`validation.md`), `plan_behind_program` among them while this week's plan in force was approved under an older version and no plan for next week was approved under the version in force; whether the export is behind the store, or the store behind the export (`store_behind_export`, `schema.md`); `unpushed`, the number of commits the upstream lacks, null with no upstream ("The push"). No prose line. The cutover acceptance check reads this summary and nothing else (`cutover.md`) |
| `schema` | the declaration(s), or the registry rows. A Draft verb's declaration carries `draft`: the Draft `kind` (`program`, `plan`, `ledger`, `check-in`, `goal`, `report`), a JSON Schema 2020-12 `schema` of the TOML file recorded from the verb's own parser, and one minimal `example` the parser accepts. The verb-less listing keeps only the Draft `kind` in each Draft verb's row, never the schema or example. `query --draft` reads a plan Draft too and points to `schema plan apply` for its shape. With `--registry`, a registry whose rows need a pointer carries a `note`: `errors` names `--registry flags` for the codes a Draft violation is refused with |
| `import` | whether the store was rebuilt from the export first (`rebuilt`, with the manifest's schema version); workouts new, versioned, gone, back, window |
| `checkin open` | the card (`check-in.md`), derived tier, window, `pull`; the outside-plan codes it reports in `warnings[]` (`week.md`) |
| `checkin record` | row id, window, tier, ids written by record kind, ids carried by record kind (`check-in.md`, "Correcting"), superseded row id if any. The file may carry `window_start` on the instance's first row only (`week.md`) |
| `checkin record --dry-run` | the real result with `dry_run: true`, `no_op: true` on an already-stored Draft |
| `record` | ids written by record kind, withdrawn or superseded ids if any |
| `record --dry-run` | the real result with `dry_run: true`, `no_op: true` on an already-stored Draft |
| `plan draft` | path, hash, week, superseded plan id if any, line count, every flag code with its count and keys (each key with the params hash an acknowledgement copies), rotation position and its source, `notes[]` (the Athlete notes since the last approved WeekPlan, verbatim with `about`; `check-in.md`), `pull` |
| `plan apply --dry-run` | ADR 0006's prompt summary: week, folders to create, routine changes (update, create, retire), templates to create, every flag in validation order, whole: `{key, code, severity, scope, params, params_hash, rn, message, left}` (`left` the acknowledgement that leaves it, or null) with `flag_count`, the hash |
| `plan apply` | WeekPlan id, hash, per-routine outcome (written, verified, unverified), audit lines appended |
| `program show` | version number, kind, emphasis, adopted date, `because`, sessions with line counts, the lines that state `weeks`; with `--draft`: path and hash |
| `program adopt --dry-run` | the diff against the previous version with filled defaults, violations, warnings (`program.md`), `pull`; `plan_behind_program` in `warnings[]` when the version would leave this week's plan in force behind |
| `program adopt` | version number, kind, Block reset or kept, acknowledgements frozen, `pull`; `plan_behind_program` in `warnings[]` when the version leaves this week's plan in force behind, so the week is redrafted and applied again |
| `goal adopt` | goal id, kind, priority lifts, phase opened or closed, and the diff from the Goal it supersedes: kind, priority lifts and `why` in full as from and to, milestones added and removed, and the date of a restated one where it moved; `milestone_already_met` in `warnings[]` for each new milestone the history already meets |
| `goal adopt --dry-run` | the real result with `dry_run: true`, `no_op: true` on an already-stored Draft |
| `progress` | `goals.md`'s view: per priority lift e1RM trend, cadence signal and open stall, the stall steps taken, milestones, open next steps, Phase status, Block, `pull` |
| `query` | `rows[]`, `count`, `truncated` |
| `publish` | commit hash, `push` ("The push"), files written and deleted, export rows per table; with `--dry-run` the same with no commit hash |
| `upgrade`, `init` | ADR 0007 and `instance.md`, and `init`'s `pull`; with `--dry-run`, the migrations and files `upgrade` would touch, the tree `init` would write |
| `report --dry-run` | repo, title, labels, the whole body as it will be sent, and `similar[]` (open `bug` or `enhancement` issues sharing two or more title words, as `{number, title, url}`, or null with a warning when GitHub cannot be read) |
| `report` | `{number, url, labels}` of the filed issue |

## Arguments with rules

- **`checkin open --tier`** only raises the derived tier to `deep`; it never lowers it, and it is
  honoured on a catch-up (`week.md`, `check-in.md`).
- **`plan draft --week`** defaults to the next week with no approved plan, or the current week
  while its plan is unapproved. When an approved WeekPlan exists for the week, the Draft is a
  superseding one and the summary names the plan it supersedes.
- **`plan draft --refresh <path>`** reads an edited plan Draft and re-derives it from its own
  week, overrides, confirmed position and filled acknowledgements, so the flags the overrides
  raise appear with their stubs without a dry run in between. It rewrites that file in place,
  or writes to `--out` when given; `--week` beside it is `invalid_argument`. The Athlete notes,
  the superseded plan, every `[[flag]]` table and the stubs are derived again, so an empty stub
  for a warning that no longer stands goes.
- **`import`** has one source, Hevy; with no `[hevy]` table it reports `skipped` and exits 0.
  Kit is read from `kit/` by the verbs that round, never pulled (ADR 0021).
- **`program show --apply-plan <week>`** folds that WeekPlan's swap and pin overrides into the
  Draft (`program.md`; the kinds and what each folds to are `overrides.md`'s).
- **`schema --registry`** takes the name of any registry a `schema.md` CHECK list or a Draft
  parser is tested against, and `errors` (every `error.code` with its exit class).
  `coach schema` with no argument lists every name it takes, in the code's order. It is the one
  source every contract test reads a registry from. `flags` carries each code's `rn` citation, the one place
  a new agent sees every code with its evidence (ADR 0020).
- **`init --pin`** is required on a `.dev` build of the engine: `init` refuses (exit 5,
  `engine_pin_required`) rather than write a `.dev` pin into `coach.toml`, since only `upgrade`
  rewrites `[engine]` and `engine_pin_dev` would otherwise never clear (ADR 0007). On a release
  build the pin is the engine's own version and `--pin` is refused if it differs.

## Record kinds

A **record kind** is one typed table a ledger Draft may carry. One registry serves both
`checkin record` and `record`: the file is TOML, one array of tables per kind, any mix. The
check-in file adds its own header (`date`, `tier`, `read`; `check-in.md`).

| Kind | Table | Writes | Reserved to the check-in |
| --- | --- | --- | --- |
| niggle | `[[niggle]]` | a Niggle status event, with its load constraint and rehab session link (ADR 0010) | |
| follow_up | `[[follow_up]]` | a Follow-up event: deferred, kept, resolved, dropped; a `due` date, a `condition` or neither (`goals.md`, **Next steps**) | |
| decision | `[[decision]]` | a Decision of any of the twelve kinds in `overrides.md` (`override`, `park_session`, `resume_session`, `leave_warning`, `training_max`, `safety_ceiling`, `activity_cap`, `decline_ceiling`, `defer_deep_review`, `against_research`, `ladder_rung`, `stall_step`), or a `retire` of one | |
| annotation | `[[annotation]]` | an Annotation, or the withdrawal of one | |
| note | `[[note]]` | an Athlete note with its optional `about` ref | |
| workout | `[[workout]]` | a workout Hevy never saw: Hevy off (ADR 0006, `instance.md`), or a session the athlete reports and did not log (`cutover.md`); never sent to Hevy | |
| weigh_in | `[[weigh_in]]` | a Weigh-in | |
| sleep_night | `[[sleep_night]]` | a Sleep night | |
| activity | `[[activity]]` | an Activity | |
| status_span | `[[status_span]]` | a Status span: ill, injured, travel, `no_training`; withdrawn, never deleted. An `ill` span with a `to_date` may carry `cap_ends`, on or after it: the last day of the illness cap as the athlete stated it | |
| exercise | `[[exercise]]` | an edit to an existing library Exercise (the four Hevy template columns, load mode, equipment kind; name and identity stay), or a new library Exercise with every column, `source = record`, for a Hevy template the history uses and no program line names (`cutover.md`) | |
| observation | `[[observation]]` | an Observation raised or retired (ADR 0009) | yes |

A reserved kind in a plain `record` file is the violation `record_kind_not_allowed`. A Phase is
opened or closed inside a check-in file or a `goal adopt` Draft (`goals.md`), so it is not a
`record` kind.

## Read views

Eight parametrised reads under `query`, each a row list; `exposures`, `readings`, `ledger` and
`exercises` page at 50 rows (the list rule):

| View | Params | Rows |
| --- | --- | --- |
| `exposures` | `--exercise <id>` (repeatable), `--since <date>` or `--last <n>` | exercise, date, session (the workout's matched planned session, for every workout, `null` when unmatched; rows matched to a conditioning session are shown, not hidden), load, reps, RPE, the seconds of each set where the sets carry a duration (`duration_s`) and the metres where they carry a distance (`distance_m`), the Hevy note on the exercise where there is one (`note`, `check-in.md`), e1RM, annotations applied |
| `readings` | `--kind weigh_in\|sleep_night\|activity`, `--last <n>` | the record's fields with source |
| `flags` | `--code`, `--severity`, `--scope`, `--summary`, `--draft <path>` | flags frozen on the plan in force, or, with `--draft`, on that plan Draft re-validated now (the same validation `plan apply --dry-run` runs, read-only). With no filter, one row per flag code: `code`, `severity`, `count`, `keys[]` (each key with its params hash, in the Draft's order); the message is the registry's (`schema --registry flags`). A filter (`--code`, `--severity`, `--scope`) or `--full` gives one row per flag with its message; `--summary` gives counts by (code, severity) |
| `lines` | `--exercise`, `--session`, `--date`, `--changed`, `--draft <path>` | lines of the plan in force, or of the named Draft: date, session, exercise, prescription, change from last week, flags |
| `routines` | none | the Routine map joined to folders: session, routine id, folder, status, last verified |
| `ledger` | `--kind <record kind>`, `--id <id>`, `--open` | the record's fields and its event history |
| `exercises` | `--match <text>`, `--pattern <pattern>` (repeatable), `--muscle <muscle>` (repeatable), `--last <n>` | the library by id: id, name, load mode, equipment kind, pattern, muscles (primary and secondary), Hevy template id, source. `--match` is a case-insensitive substring of the id or name; a repeated `--pattern` or `--muscle` keeps any of them, a muscle counting in primary or secondary; the filters combine, and one that matches nothing gives no rows |
| `against` | `--week <date>`, `--session <id>`, `--off`, `--last <n>` | each line of the week's own WeekPlan (the week holding `--week`, else today; so a past week stays readable after the next plan is in force), in session then plan order, `hold` lines included and marked `hold`, then each exercise the session's matched workouts logged and no line prescribed: date, session, exercise, workouts (every workout matched to the session, in start-time order), state (`logged`, `not_logged`, `not_prescribed`), the prescription as runs of identical prescribed sets (sets, reps or range, seconds, load, authored RPE), the logged working sets as parallel lists (load, reps, seconds, RPE), per logged set the reps short of the bottom of the range and the RPE off the authored RPE (logged minus authored; `null` for a set beyond the prescription), sets missing, RPE missing, and `off`: not logged, not prescribed, or any set missing, short, unrated against an authored RPE or off by 1.5 RPE or more. `--off` keeps only those rows. The card's `against` counts per session are these rows' counts over its logged lines, `hold` lines left out |

Field projection is `--fields`, never a view. No verb knows a "current" Draft: a Draft is read by
nothing after its verb consumes it (`instance.md`), so a read either names the file by path or
reads the plan in force.

## Re-run safety

Every verb does a whole job and is safe to run twice (review principle 3).

**Same Draft, same answer.** Every verb that takes a Draft hashes the file and stores the hash
with what it wrote. A second call with an identical hash finds those rows and returns them with
`ok` and the same ids, writing nothing of its own; a verb that pulls first still records its
pull ("The pull"). A differing hash does what the record's spec says:

| Leaf | Identical hash | Different hash, same subject |
| --- | --- | --- |
| `checkin record` | no-op, same row id | the new row supersedes the earlier one for that date and carries its unchanged records (`check-in.md`) |
| `record` | no-op, same ids | appends new rows; a withdrawing annotation or later event supersedes as its spec says |
| `program adopt` | no-op, same version number | a new version; a redesign resets the Block once per version, never per call |
| `goal adopt` | no-op, same goal id | a new Goal row; the earlier is superseded |
| `plan apply` | resumes: re-PUTs only `unverified` routines and those whose stored projection differs, verifies, and is a no-op `ok` once all are verified (ADR 0006, 0011) | exit 3, `--expect` mismatch; nothing sent |

`report` takes a Draft and stores nothing, so a second call files a second issue: each
takes its own yes, and the dry run's `similar[]` shows the first.

Verbs without a Draft:

| Leaf | Second call |
| --- | --- |
| `import` | no new versions, no-op counts of zero |
| `publish` | nothing to export and no page changed: no commit, `ok`; commits the upstream lacks are still pushed |
| `plan draft`, `program show --draft` | `ok` with the same path when the file equals what it would write; the next `-n` suffix when it differs (above); `plan draft --refresh` rewrites the file it names, the same bytes again on an unchanged store |
| `upgrade` | pin already at the engine version: no-op |
| `init` | an instance already exists: exit 5, `instance_exists` |
| reads | pure |

`plan apply` after a partial failure: the WeekPlan row is approved and frozen before the first
Hevy call (approval survives a failed push, ADR 0006), each routine is PUT, read back and marked
`active` or left `unverified`; the client writes the audit's request line before each send and
its response line when the attempt ends (ADR 0011), so a request with no response line marks
where a process died. The re-run with the same `--expect` resumes from the
Routine map's statuses. If a routine the Write plan touches changed in the mirror after approval,
other than by this push's own read-back, the dry run prints a new hash covering the changed
versions, and the re-run refuses `expect_mismatch` until that hash is approved. On a resume the
dry run shows the frozen WeekPlan, not a fresh derivation. Its summary and Hevy actions come from
the frozen rows, and no Draft check runs again, because the plan was approved as it stands. To
change the numbers, draft a superseding plan.

## Exit classes

| Class | When |
| --- | --- |
| 0 | ok, including every no-op above |
| 1 | a Draft with any violation on `plan apply --dry-run`, `program adopt`, `checkin record`, `record`, `goal adopt`; `draft_exists` on an explicit `--out`; an unknown view or record kind; a routine read-back that differs (`verify_failed`, ADR 0011); malformed input: an unknown or ill-typed argument, a Draft field that does not parse, an id in the wrong form, a file argument that cannot be read (`invalid_argument`); well-formed input that stored state or a rule forbids, the message naming the rule and the fact (`state_conflict`); a goal naming a priority lift twice (`priority_lift_duplicate`) or a milestone with no target (`milestone_target_missing`); a `[phase]` opening while another is open (`phase_already_open`) |
| 3 | a guard refuses a write: `plan apply` without `--expect` (`expect_missing`), with a changed hash (`expect_mismatch`), with a routine moved in Hevy since the import (`routine_moved`, ADR 0011), with two Hevy folders sharing the title of a folder it must adopt (`folder_title_shared`, ADR 0011), or when the write audit cannot be opened for append (`audit_unwritable`, ADR 0011). |
| 4 | Hevy unreachable or answering with a payload the client cannot read, on `import`, `plan apply` and every pulling verb (`hevy_unreachable`); `init` exits 4 with its tree written and committed; GitHub unreachable or answering `report` with anything but 201, with a hint naming `COACH_GITHUB_TOKEN` on 401, 403 and 404 (`github_unreachable`), the Draft kept |
| 5 | setup stops it: `init` on an instance (`instance_exists`), `init` on a `.dev` build without `--pin` (`engine_pin_required`), `init` where git is not on the PATH (`git_unavailable`) or knows no committer (`git_identity_missing`), both before a file is written, `init` where a `.env` already exists (`env_file_exists`), before a file is written; `upgrade` on a git tree with uncommitted changes (`git_tree_dirty`), or git refuses the commit (`git_commit_failed`, naming the command that finishes it), or another git step fails (`git_failed`), a pin mismatch (`engine_pin_mismatch`), outside an instance (`no_instance`), a schema behind the engine (`schema_behind`), a `[hevy]` table with no key in the environment or `.env` (`hevy_key_missing`, on `import`, `plan apply` and every pulling verb but `init`, which leaves the pull to the next verb when no key is set yet), an unknown table or key in `coach.toml`, or an `implements` value naming no implement of its location (`config_unknown_key`, on every verb; `instance.md`), a plate-pool location whose `kit/<name>.achievable.json` is missing or carries an `inventory_sha256` other than the hash of `kit/<name>.json` (`kit_tables_stale`, naming the location and the generator command, on `plan draft` and `program adopt`; ADR 0021); on the rebuild, `export_newer_than_engine`, or an export row that does not parse (`jsonl_row_malformed`); on any store write, `store_behind_export` (`schema.md`, "The rebuild"); `report` with no `COACH_GITHUB_TOKEN` in the environment or `.env` (`github_token_missing`; its dry run needs none) |

`error.code` carries the flag code or the refusal reason named above. Nothing else refuses. A
refusal reason is not a flag: it has no scope and no `rn`, and its one registry row is in
`errors`.

## Contract tests

Generated from the declarations, none hand-written per verb:

- Seventeen leaves exist and no more; every leaf a skill names exists (`skills.md`). `coach-hook`
  is a separate console entry point for the plugin's hooks (ADR 0019), not a leaf, and is absent
  from `--help`, `schema` and the generated permission rules.
- Every declared example's stdout parses as exactly one JSON document.
- Every declared example and every view on the fixture instance carries each field its
  declaration requires, and each `truncated` a declaration names is true on some call
  (`testing.md`); this test lives in `tests/contract/` only.
- Every verb declared `writes: hevy`, `git` or `github` declares `--dry-run`, and its dry run on the
  fixture instance writes no file and opens no transaction.
- Every verb with a `draft` argument declares `--dry-run`, and its dry run on the fixture
  instance leaves the tree and the store unchanged.
- Every violation code's clearing verb or record exists (`validation.md`).
- The registries `schema --registry` prints are the ones the validator, the record parser and
  `query` dispatch on.

## Hand-offs

- **Override catalogue** (#19, settled in `overrides.md`): the Decision kinds `[[decision]]` accepts; the override kinds
  `--apply-plan` folds in.
- **Schema** (settled in `schema.md`): the `draft_hash` column on every row a Draft verb writes;
  the record-kind and view registries stay in code and `schema --registry` is how a contract
  test reads them.
- **Skills**: the four skills name only these leaves; `check-in` names `status`, `checkin open`,
  `checkin record` and `query` (`skills.md`'s worked example is the list).
