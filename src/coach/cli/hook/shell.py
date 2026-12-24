"""Finds coach verbs and raw Hevy calls in one Bash command line.

It reads the shell well enough to find what a command runs, and reports what it cannot read
rather than guess, so an unreadable command is refused instead of slipping through.
"""

import os
import re
import shlex
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from coach.cli.hook.hevy_host import (
    UNKNOWN,
    HevyCall,
    hevy_calls,
    hevy_url_argument,
    names_hevy,
    without_hidden_braces,
)
from coach.cli.hook.http_clients import HTTP_CLIENTS, url_arguments


@dataclass(frozen=True)
class CoachCall:
    words: tuple[str, ...]
    cwd: Path
    opaque: bool
    """True when a word is only known once the shell runs, such as `$HASH` or `$(cat f)`."""
    runs: bool
    """False when the command only takes `coach` as text or a path, such as `grep coach *.md`."""


@dataclass(frozen=True)
class Unreadable:
    why: str


type Finding = CoachCall | HevyCall | Unreadable

MAX_DEPTH = 4
PUNCTUATION = "();<>|&\n"
SEPARATORS = set(";|&()\n")
SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
SHELL_OPTIONS_WITH_VALUE = frozenset({"-o", "+o", "-O", "+O", "--rcfile", "--init-file"})
RESERVED_WORDS = frozenset(
    {"if", "then", "elif", "else", "fi", "do", "done", "while", "until", "for", "case", "esac"}
    | {"select", "function", "time", "{", "}", "!", "[[", "]]"}
)
INTERPRETER = re.compile(r"^(python[\d.]*|node|ruby|perl|php|deno|bun)$")
TAKES_TEXT_OR_PATHS = frozenset(
    {"[", "awk", "cat", "chmod", "chown", "cp", "diff", "du", "echo", "egrep", "fgrep", "grep"}
    | {"head", "ls", "mkdir", "mv", "printf", "rg", "rm", "sed", "sort", "stat", "tail", "tar"}
    | {"test", "touch", "tree", "wc", "which"}
)
"""Programs that never run their arguments. Any other may be a wrapper such as `timeout 5`."""
FIND_RUNS = frozenset({"-exec", "-execdir", "-ok", "-okdir"})
GIT_RUNS = (frozenset({"bisect", "run"}), frozenset({"submodule", "foreach"}))
TIME_OPTIONS = frozenset({"-p", "--"})
PYTHON = re.compile(r"^python[\d.]*$")
PYTHON_OPTIONS_WITH_VALUE = frozenset({"-X", "-W", "--check-hash-based-pycs"})
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=", re.S)
BRACE_OR_WILDCARD = re.compile(r"[{*?\[]")
FD_BEFORE_REDIRECT = re.compile(r"(?<![\w-])\d+(?=[<>])")
SUBSTITUTED = "__coach_hook_substituted__"


def scan(command: str, cwd: Path) -> list[Finding]:
    return list(dict.fromkeys(_scan(command, cwd, 0, names_hevy(command))))


def _scan(text: str, cwd: Path, depth: int, hevy_named: bool) -> Iterator[Finding]:
    yield from _scan_reading(text, cwd, depth, hevy_named)
    for reading in without_hidden_braces(text):
        found = _scan_reading(reading, cwd, depth, hevy_named)
        yield from (finding for finding in found if isinstance(finding, HevyCall))


def _scan_reading(text: str, cwd: Path, depth: int, hevy_named: bool) -> Iterator[Finding]:
    if depth > MAX_DEPTH:
        if _mentions(text, hevy_named):
            yield Unreadable("shell commands nested too deeply")
        return
    scripts: list[str] = []
    try:
        tokens = _tokens(_lift_substitutions(text.replace("\\\n", " "), scripts))
    except ValueError as error:
        if _mentions(text, hevy_named):
            yield Unreadable(str(error))
            yield from _hevy_calls(text, hevy_named)
        return
    for script in scripts:
        yield from _scan(script, cwd, depth + 1, hevy_named)
    for words in _simple_commands(tokens):
        words = _unwrapped(words)
        if not words:
            continue
        if os.path.basename(words[0]) in ("cd", "pushd"):
            cwd = _changed_dir(cwd, words[1:])
            continue
        yield from _command(words, text, cwd, depth, hevy_named)


def _command(
    words: list[str], text: str, cwd: Path, depth: int, hevy_named: bool
) -> Iterator[Finding]:
    """What one simple command runs, wherever in it a wrapper such as `timeout 5` puts it."""
    for position in range(len(words)):
        rest = words[position:]
        program = os.path.basename(rest[0])
        nested = _nested_script(rest)
        if nested is not None:
            yield from _scan(nested, cwd, depth + 1, hevy_named)
            return
        if program in SHELLS:
            if _mentions(text, hevy_named):
                yield Unreadable("it runs a shell whose script the hook cannot read")
            return
        argv = _coach_argv(rest)
        if argv and os.path.basename(argv[0]) == "coach":
            continue
        if argv is not None:
            opaque = any(_opaque(word) for word in argv)
            yield CoachCall(tuple(argv), cwd, opaque, _may_run_next(words[:position]))
            return
        if program in HTTP_CLIENTS or INTERPRETER.match(program):
            # The whole text, because a heredoc or a file written earlier in it can carry the URL.
            calls = _hevy_calls(text, hevy_named)
            yield from calls
            for word in url_arguments(program, rest[1:]):
                yield from hevy_url_argument(word.replace(SUBSTITUTED, UNKNOWN), hevy_named)
            if calls and any(_opaque(word) for word in rest[1:]):
                yield Unreadable("a URL in it is only known when the shell runs it")
            return
    if _opaque(words[0]) and _mentions(text, hevy_named):
        yield Unreadable("the program it runs is only known when the shell runs it")


def _may_run_next(before: list[str]) -> bool:
    """False when the words `before` one show that it is text or a path, not a program."""
    if not before:
        return True
    if before[1:2] == ["in"]:  # `for name in`, whose `for` is already stripped
        return False
    program = os.path.basename(before[0])
    if program == "git":
        return any(form <= set(before) for form in GIT_RUNS)
    # An escaped `(` or `;` splits a `find`, so the rest of one starts with an option.
    if program == "find" or (program.startswith("-") and program not in TIME_OPTIONS):
        runs_at = [index for index, word in enumerate(before) if word in FIND_RUNS]
        return bool(runs_at) and _may_run_next(before[runs_at[-1] + 1 :])
    return program not in TAKES_TEXT_OR_PATHS


def _opaque(word: str) -> bool:
    return "$" in word or SUBSTITUTED in word


def may_expand(word: str) -> bool:
    """True when the shell can turn `word` into another word."""
    return _opaque(word) or bool(BRACE_OR_WILDCARD.search(word))


def mentions(text: str) -> bool:
    return _mentions(text, names_hevy(text))


def _mentions(text: str, hevy_named: bool) -> bool:
    return "coach" in text or bool(_hevy_calls(text, hevy_named))


@lru_cache(maxsize=16)
def _hevy_calls(text: str, hevy_named: bool) -> tuple[HevyCall, ...]:
    sources = [text]
    with suppress(ValueError):
        sources.append(_lift_substitutions(text, []).replace(SUBSTITUTED, UNKNOWN))
    return tuple(hevy_calls(sources, hevy_named))


def _tokens(text: str) -> list[str]:
    lexer = shlex.shlex(FD_BEFORE_REDIRECT.sub("", text), posix=True, punctuation_chars=PUNCTUATION)
    lexer.whitespace = " \t\r"
    # Bash keeps `#` inside a word; reading a comment as words can only add an answer.
    lexer.commenters = ""
    lexer.whitespace_split = True
    return list(lexer)


def _lift_substitutions(text: str, scripts: list[str]) -> str:
    """`text` with each `$(...)` and backquoted script outside single quotes moved to `scripts`."""
    out: list[str] = []
    index, single, double = 0, False, False
    while index < len(text):
        char = text[index]
        if single:
            single = char != "'"
        elif char == "\\":
            out.append(text[index : index + 2])
            index += 2
            continue
        elif char == "'" and not double:
            single = True
        elif char == '"':
            double = not double
        elif char == "`" or text.startswith("$(", index):
            begin = index + (1 if char == "`" else 2)
            end = _closing_backquote(text, begin) if char == "`" else _closing_paren(text, begin)
            scripts.append(text[begin:end])
            out.append(SUBSTITUTED)
            index = end + 1
            continue
        out.append(char)
        index += 1
    if single or double:
        raise ValueError("No closing quotation")
    return "".join(out)


def _closing_backquote(text: str, index: int) -> int:
    while index < len(text):
        if text[index] == "`":
            return index
        index += 2 if text[index] == "\\" else 1
    raise ValueError("No closing backquote")


def _closing_paren(text: str, index: int) -> int:
    depth, single, double = 1, False, False
    while index < len(text):
        char = text[index]
        if single:
            single = char != "'"
        elif char == "\\":
            index += 1
        elif char == "'" and not double:
            single = True
        elif char == '"':
            double = not double
        elif char in "()" and not double:
            depth += 1 if char == "(" else -1
            if depth == 0:
                return index
        index += 1
    raise ValueError("No closing parenthesis")


def _simple_commands(tokens: list[str]) -> Iterator[list[str]]:
    """The words of each simple command, split at separators, redirection targets dropped."""
    words: list[str] = []
    skip_target = False
    for token in tokens:
        if skip_target:
            skip_target = False
        elif token and (set(token) <= SEPARATORS or token in ("<(", ">(")):
            if words:
                yield words
            words = []
        elif token and set(token) <= set(PUNCTUATION):
            skip_target = True
        else:
            words.append(token)
    if words:
        yield words


def _unwrapped(words: list[str]) -> list[str]:
    """`words` without leading assignments and reserved words such as `if` or `{`."""
    index = 0
    while index < len(words) and (ASSIGNMENT.match(words[index]) or words[index] in RESERVED_WORDS):
        index += 1
    return words[index:]


def _changed_dir(cwd: Path, args: list[str]) -> Path:
    targets = [arg for arg in args if not arg.startswith("-")]
    if not targets:
        return Path.home()
    return cwd / os.path.expanduser(targets[0])


def _nested_script(words: list[str]) -> str | None:
    """The script of `bash -c '...'` or `eval ...`, else None."""
    name = os.path.basename(words[0])
    if name == "eval":
        return " ".join(words[1:])
    if name not in SHELLS:
        return None
    reads_script = False
    position = 1
    while position < len(words):
        word = words[position]
        if word in ("-", "--"):
            position += 1
            break
        if word[:1] not in ("-", "+"):
            break
        if word.startswith("--"):
            position += 2 if word in SHELL_OPTIONS_WITH_VALUE else 1
            continue
        reads_script = reads_script or (word.startswith("-") and "c" in word)
        position += 1 + sum(word[1:].count(flag) for flag in "oO")
    return words[position] if reads_script and position < len(words) else None


def _coach_argv(words: list[str]) -> list[str] | None:
    """The arguments after `coach` or `python -m coach`, else None."""
    program = os.path.basename(words[0])
    if program == "coach":
        return words[1:]
    if not PYTHON.match(program):
        return None
    position = 1
    while position < len(words) and words[position].startswith("-"):
        option = words[position]
        if option == "-mcoach":
            return words[position + 1 :]
        if option == "-m":
            return (
                words[position + 2 :] if words[position + 1 : position + 2] == ["coach"] else None
            )
        if option == "-c":
            return None
        position += 2 if option in PYTHON_OPTIONS_WITH_VALUE else 1
    return None
