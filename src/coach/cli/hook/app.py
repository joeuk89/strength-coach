"""`coach-hook <event>`: the plugin's hooks, a second entry point beside `coach` (ADR 0019)."""

import json
import os
import shutil
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, TextIO, cast

from coach.cli import registry
from coach.cli.declaration import Declaration
from coach.cli.hook.gate import decide
from coach.cli.hook.in_process import CoachRun, run_in_process

NO_INSTANCE = "no_instance"
PLUGIN_BIN = "COACH_PLUGIN_BIN"


def shadowing_coach() -> str | None:
    """The `coach` on PATH that runs instead of the plugin's own, which sits last on the Bash
    tool's PATH (ADR 0027)."""
    plugin_bin = os.environ.get(PLUGIN_BIN)
    found = shutil.which("coach")
    if (
        not plugin_bin
        or found is None
        or Path(found).parent.resolve() == Path(plugin_bin).resolve()
    ):
        return None
    return found


def main(
    argv: Sequence[str],
    stdin: TextIO,
    stdout: TextIO,
    stderr: TextIO,
    *,
    declarations: Callable[[], Sequence[Declaration]] = registry.declarations,
    run_coach: CoachRun = run_in_process,
    shadowing: Callable[[], str | None] = shadowing_coach,
) -> int:
    event = argv[0] if argv else None
    hook_input = _read(stdin)
    if event == "session-start":
        output = _session_start(hook_input, run_coach, shadowing())
    elif event == "pre-tool-use":
        output = _pre_tool_use(hook_input, declarations(), run_coach)
    else:
        stderr.write(f"coach-hook: unknown event {event!r}; one of session-start, pre-tool-use\n")
        return 1
    if output is not None:
        stdout.write(json.dumps({"hookSpecificOutput": output}) + "\n")
    return 0


def run() -> int:
    return main(sys.argv[1:], sys.stdin, sys.stdout, sys.stderr)


def _read(stdin: TextIO) -> object:
    try:
        return json.loads(stdin.read())
    except ValueError:
        return None


def _session_start(
    hook_input: object, run_coach: CoachRun, shadowing: str | None
) -> dict[str, Any] | None:
    fields = cast(dict[str, Any], hook_input) if isinstance(hook_input, dict) else {}
    status = run_coach(["status"], Path(fields.get("cwd") or Path.cwd()))
    if status.get("error", {}).get("code") == NO_INSTANCE:
        return None
    context = json.dumps(status, separators=(",", ":"))
    if shadowing is not None:
        context = (
            f"Another coach at {shadowing} runs instead of the plugin's engine, so this instance "
            "misses engine updates. Tell the athlete to remove it with `uv tool uninstall coach` "
            f"and restart Claude Code.\n{context}"
        )
    return {"hookEventName": "SessionStart", "additionalContext": context}


def _pre_tool_use(
    hook_input: object, declarations: Sequence[Declaration], run_coach: CoachRun
) -> dict[str, Any] | None:
    answer = decide(hook_input, declarations, run_coach)
    if answer is None:
        return None
    return {
        "hookEventName": "PreToolUse",
        "permissionDecision": answer.decision,
        "permissionDecisionReason": answer.reason,
    }
