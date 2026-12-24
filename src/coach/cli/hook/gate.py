import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, cast

from coach.cli.argv import GLOBAL_OPTIONS, find_leaf, parse_options
from coach.cli.declaration import Declaration
from coach.cli.hook.hevy_host import HevyCall
from coach.cli.hook.in_process import CoachRun
from coach.cli.hook.shell import CoachCall, Finding, Unreadable, may_expand, mentions, scan
from coach.core.errors import Invalid
from coach.core.hevy_api import HEVY_HOST, WORKOUTS_PATH

GATED_WRITES = frozenset({"hevy", "git", "github"})
EXPECT = "--expect"
HASH_FIELD = "write_plan_hash"
INTERNAL_ERROR = "internal_error"
FIELDS = "--fields"
GLOBALS_WITH_VALUE = frozenset(option.name for option in GLOBAL_OPTIONS if option.takes_value)
BASH = "Bash"


def refusal(
    hook_input: object, declarations: Callable[[], Sequence[Declaration]], dry_run: CoachRun
) -> str | None:
    """Why one PreToolUse call is refused, or None to leave it to the permission rules."""
    try:
        reasons = _reasons(hook_input, declarations(), dry_run)
    except Exception as error:
        tool_input = _tool_input(hook_input)
        # The dump escapes the quotes that `mentions` reads through, so it reads the command too.
        if not mentions(json.dumps(tool_input)) and not mentions(_command_of(tool_input) or ""):
            return None
        return f"the hook failed, so it cannot check this command: {type(error).__name__}: {error}"
    return "\n\n".join(reasons) or None


def _tool_input(hook_input: object) -> object:
    if not isinstance(hook_input, dict):
        return None
    return cast(dict[str, object], hook_input).get("tool_input")


def _command_of(tool_input: object) -> str | None:
    if not isinstance(tool_input, dict):
        return None
    command = cast(dict[str, object], tool_input).get("command")
    return command if isinstance(command, str) else None


def _reasons(
    hook_input: object, declarations: Sequence[Declaration], dry_run: CoachRun
) -> list[str]:
    if not isinstance(hook_input, dict):
        raise ValueError("the hook input is not a JSON object")
    fields = cast(dict[str, Any], hook_input)
    if fields.get("tool_name") != BASH:
        if not isinstance(fields.get("tool_name"), str):
            raise ValueError("the hook input names no tool")
        return []
    tool_input = _tool_input(fields)
    command = _command_of(tool_input)
    if command is None:
        raise ValueError("the hook input has no Bash command")
    cwd = Path(fields.get("cwd") or Path.cwd())
    reviewed = (_review(found, declarations, dry_run) for found in scan(command, cwd))
    return [reason for reason in reviewed if reason is not None]


def _review(found: Finding, declarations: Sequence[Declaration], dry_run: CoachRun) -> str | None:
    if isinstance(found, HevyCall):
        reason = _raw_hevy(found)
        if not found.host_pattern:
            return reason
        return (
            f"a pattern or variable in a URL's host can make it {HEVY_HOST}, and {reason}; "
            "if it is another host, write the host out"
        )
    if isinstance(found, Unreadable):
        return (
            f"the hook cannot read this command: {found.why}; "
            "write it plainly, with literal values and no nested shell"
        )
    return _coach(found, declarations, dry_run)


# ADR 0011: the client's allow-list has no workout write, so no method on /v1/workouts* passes.
def _raw_hevy(found: HevyCall) -> str:
    url = f"{HEVY_HOST}{found.path}"
    if found.path.startswith(WORKOUTS_PATH):
        return (
            f"{url} is Hevy workout history, which no command may touch by any method; "
            "only `coach` reads it, through its pull"
        )
    if found.pattern:
        return (
            f"{url} is a pattern that can expand to {HEVY_HOST}{WORKOUTS_PATH}, Hevy workout "
            "history, which no command may touch by any method"
        )
    return (
        f"{url} is a direct call to the Hevy API, which skips the coach verbs' checks and the "
        "write audit; use the coach verbs: `coach import` reads Hevy and `coach plan apply` "
        "writes to it"
    )


def _coach(found: CoachCall, declarations: Sequence[Declaration], dry_run: CoachRun) -> str | None:
    try:
        declaration, tokens = find_leaf(found.words, declarations)
    except Invalid:
        declaration, tokens = None, []
    if declaration is None:
        unknown = found.runs and _verb_unknown(found.words, declarations)
        return _not_literal("coach") if unknown else None
    if declaration.writes not in GATED_WRITES:
        return None
    label = f"coach {declaration.name}"
    try:
        options = parse_options(declaration, tokens)
    except Invalid as error:
        return _not_literal(label) if found.opaque else f"{label} does not parse: {error.message}"
    if options.help or options.args.get("dry_run") is True:
        return None
    if found.opaque:
        return _not_literal(label)
    try:
        argv = [*declaration.name.split(), *_without_fields(tokens), "--dry-run"]
        envelope = dry_run(argv, found.cwd)
    except Exception as error:
        return f"{label} cannot be checked, its dry run failed: {type(error).__name__}: {error}"
    if not envelope.get("ok"):
        error = envelope["error"]
        if error["code"] == INTERNAL_ERROR:
            return f"{label} cannot be checked, its dry run failed: {error['message']}"
        return f"{label} would be refused: {error['code']}: {error['message']}"
    if any(a.name == EXPECT for a in declaration.arguments):
        return _stale_expect(label, options.args.get("expect"), envelope["result"].get(HASH_FIELD))
    return None


def _verb_unknown(words: Sequence[str], declarations: Sequence[Declaration]) -> bool:
    """True when a word the shell can expand comes before the literal words settle the verb."""
    verbs = [declaration.name.split() for declaration in declarations]
    spelled: list[str] = []
    rest = iter(words)
    for word in rest:
        option, has_inline, _ = word.partition("=")
        if option.startswith("-") and not may_expand(option):
            if option in GLOBALS_WITH_VALUE and not has_inline:
                next(rest, None)
            continue
        if may_expand(word):
            return True
        spelled.append(word)
        if spelled in verbs or not any(verb[: len(spelled)] == spelled for verb in verbs):
            return False
    return False


def _not_literal(label: str) -> str:
    return (
        f"{label} has a word that is only known when the shell runs it; "
        "write the command out with literal values"
    )


def _stale_expect(label: str, expected: object, current: object) -> str | None:
    if not isinstance(expected, str):
        return (
            f"{label} needs {EXPECT} {current}, the Write plan hash of its own dry run; "
            "review the dry run and pass that hash"
        )
    if expected != current:
        return (
            f"{label} {EXPECT} {expected} is stale: its dry run now gives {current}; "
            "review the dry run again and pass the new hash"
        )
    return None


def _without_fields(tokens: Sequence[str]) -> list[str]:
    """`tokens` without `--fields`, which would project the hash out of the dry run."""
    kept: list[str] = []
    skip_value = False
    for token in tokens:
        if skip_value:
            skip_value = False
        elif token == FIELDS:
            skip_value = True
        elif not token.startswith(f"{FIELDS}="):
            kept.append(token)
    return kept
