---
status: accepted
date: 2026-11-29
amends: ADR 0007 (the install, the hook declarations, the marketplace source, the dev route)
---

# The plugin carries the engine, and a release is a tag

An athlete installs one thing: the Claude Code plugin. The plugin's `bin/` holds two wrappers,
`coach` and `coach-hook`, that run the engine from the plugin's own copy of this repo. Claude
Code puts a plugin's `bin/` on the Bash tool's PATH, which removes the reason ADR 0007 gave for a
second install. ADR 0007 chose two installs so that `coach` reached a plain terminal and cron;
in practice the only command an athlete typed there was `coach init`, and nothing runs from cron.
Two installs cost a second update step and let the engine and the skills sit on different
versions.

## Considered options

- **The plugin carries the engine (chosen).** One install, one update, one version. Cost:
  `coach` is on PATH only inside Claude Code, so `coach init` moves into a conversation.
- **Keep both installs and have `coach init` install the plugin.** Less to build, but two things
  stay installed and can still drift apart.
- **Keep ADR 0007 as it stood.** Rejected for the reasons above.

## Consequences

- **The wrappers build the engine once per plugin version.** On first use a wrapper runs
  `uv sync --no-dev --frozen` into `.venv` in the plugin root, then runs the console script
  there; later calls skip `uv`. Claude Code keeps each plugin version in its own folder, so a
  new version builds its own engine and an old one leaves with its folder. `uv` stays a
  requirement, and the first build needs the network.
- **A hook never blocks a session.** The hook declarations call
  `"${CLAUDE_PLUGIN_ROOT}/bin/coach-hook" <event>`. When the build fails, the `coach-hook`
  wrapper prints why and exits 0. This replaces ADR 0007's `command -v` guard.
- **A release is a tag, and the marketplace serves only the tag.** The marketplace entry's
  source is this repo at `ref: vX.Y.Z`, with `version: X.Y.Z`. A contract test keeps both equal
  to the package version, so the release commit moves all three and nobody installs unreleased
  `main`.
- **Setup is a conversation.** The `setup` skill asks the `coach init` questions and runs the
  verb. The Hevy key never enters the conversation: the athlete saves it in `.env` themselves.
- **Upgrade is a skill.** After a plugin update the engine no longer matches the Engine pin;
  the `upgrade` skill runs `coach upgrade` on the athlete's yes. No verb migrates implicitly,
  as before.
- **An older `coach` on PATH hides the plugin's**, because a plugin's `bin/` comes last. The
  SessionStart hook names it and the way out (`uv tool uninstall coach`). This is the one-time
  cost of moving from 0.9.
- **The dev route** is `claude --plugin-dir <checkout>`: the wrappers build an editable engine
  from the working copy. `uv sync` still makes the dev environment the suite runs under.
- **Other hosts.** A terminal or cron that needs `coach` calls the wrapper by its path, or
  installs the package with `uv tool install` and accepts the warning above. Neither is a
  documented route.
