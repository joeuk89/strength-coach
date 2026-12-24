"""Finds each URL in a command's text whose host is, or can expand to, the Hevy host.

It walks the text once, keeping every place in the host that the text so far can have reached.
A pattern moves those places and is never expanded, so the time taken grows with the length of
the text and not with the number of its expansions.
"""

import posixpath
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from typing import NamedTuple
from urllib.parse import unquote

from coach.core.hevy_api import HEVY_HOST


@dataclass(frozen=True)
class HevyCall:
    path: str
    pattern: bool = False
    """True when curl or the shell can expand the path, such as `/v1/{a,b}`, `/v1/*` or `/v1/$X`."""
    host_pattern: bool = False
    """True when the host is not spelled out, such as `api.hevyapp.{com}` or `$H.hevyapp.com`."""


class _Place(NamedTuple):
    """One reading of the text up to a point: `at` counts the host's letters it has matched."""

    at: int
    letters: int = 0
    in_url: bool = False
    expanded: bool = False
    variable: bool = False
    open_ended: bool = False
    """True when a variable ended the host, so its value can hold the start of the path too."""


type _Places = frozenset[_Place]

HOST_END = len(HEVY_HOST)
TRAILING_DOT = HOST_END + 1
PORT_START = HOST_END + 2
PORT = HOST_END + 3

TEXT = _Place(-1)
COLON = _Place(-2)
SLASHES = _Place(-3)
USER_INFO = _Place(-4)
URL_REST = _Place(-5)
WORD_START = _Place(0)
URL_HOST = _Place(0, in_url=True)

API_ROOT = "/v1/"
MAX_HOST_ENDS = 20
"""One call is enough to refuse a command; the limit bounds the work on overlapping paths."""
UNREAD_CALL = HevyCall("/", pattern=True, host_pattern=True)
"""Stands for the calls past the limit, whose paths are not read."""

RECOGNISABLE = 3
"""How many of the host's letters must stand beside a variable when nothing else marks a URL."""

UNKNOWN = "${_}"
HOST_LETTERS = frozenset(HEVY_HOST)
NOT_A_HOST_LETTER = "0"
ENDS_URL = frozenset(" \t\r\n'\"`;|()<>")
STARTS_WORD = ENDS_URL | frozenset("=,&{}[]@")
ENDS_HOST = ENDS_URL | frozenset("/?#&,}]")
PATH = r"[/$`][^\s'\"`;|&()<>]*"
LITERAL_URL = re.compile(
    re.escape(HEVY_HOST) + rf"\.?(?::\d+)?(?P<path>{PATH})?(?P<substituted>`)?", re.IGNORECASE
)
PATH_AT = re.compile(PATH)
PATH_PATTERN = re.compile(r"[{}\[\]*$`]")
ESCAPED = re.compile(r"\\(.)", re.S)
PATTERN_MARKS = re.compile(r"[{},]")
ESCAPED_OR_QUOTED = r"\\.|(?P<quoted>\$'(?:\\.|[^'\\])*+'|'[^']*'|\"(?:\\.|[^\"\\])*+\")"
IN_TEXT = re.compile(ESCAPED_OR_QUOTED, re.S)
IN_VARIABLE = re.compile(rf"{ESCAPED_OR_QUOTED}|(?P<opened>\$\{{)|(?P<closed>\}})", re.S)
QUOTE_OR_ESCAPE = re.compile(r"\\(.)|['\"]", re.S)
SUBSTITUTION = re.compile(r"\$\([^()]*\)|`[^`]*`")
VARIABLE = re.compile(r"\$(?:[A-Za-z_]\w*|[\d@*#?!$-])")
BRACKETS = re.compile(r"\[([^\[\]\s/]{1,64})\]")
LETTER_RANGE = re.compile(r"(.)-(.)(?::(\d{1,6}))?")
BRACE_RANGE = re.compile(r"\{(.)\.\.(.)(?:\.\.-?(\d{1,6}))?\}")
# Decoding `%252525...` one layer at a time would take a pass over the path for every `25`.
ENCODED_PERCENTS = re.compile(r"%(?:25)+")
MAY_EXPAND = re.compile(r"[{\[$`]")


def names_hevy(text: str) -> bool:
    return "hevy" in _unquoted(text).lower()


def hevy_calls(sources: Iterable[str], hevy_named: bool) -> list[HevyCall]:
    """Each call to the Hevy host in `sources`, which are readings of one command's text.

    A host that holds a variable counts only when the command names Hevy.
    """
    readings = dict.fromkeys(
        reading
        for source in sources
        for shown in (source, *without_hidden_braces(source))
        for reading in (shown, _unquoted(shown), _unquoted(SUBSTITUTION.sub(UNKNOWN, shown)))
    )
    literal = [call for reading in readings for call in _literal_calls(reading)]
    spelled_out = {call.path for call in literal}
    expanded = [
        call
        for reading in readings
        for call in _pattern_calls(reading, hevy_named, WORD_START)
        if call.path not in spelled_out
    ]
    return list(dict.fromkeys([*literal, *expanded]))


def hevy_url_argument(word: str, hevy_named: bool) -> list[HevyCall]:
    """The calls in one argument that an HTTP client reads as a URL, with or without a scheme."""
    return list(_pattern_calls(word, hevy_named, URL_HOST))


def without_hidden_braces(text: str) -> list[str]:
    """`text` without the braces and commas that an escape or a quote keeps out of its patterns.

    There are three readings: the escaped ones dropped, then also the quoted ones in each `${...}`,
    or also each quoted brace with no partner in its quotes. They differ because inside double
    quotes a `'` can be a plain letter, and because curl expands a whole pattern that is quoted.
    None is safe to read alone: read each as well as `text`.
    """
    escapes_dropped = ESCAPED.sub(
        lambda match: "" if match.group(1) in "{}," else match.group(), text
    )
    readings = dict.fromkeys(
        (
            escapes_dropped,
            _without_quoted_braces_in_variables(escapes_dropped),
            IN_TEXT.sub(_without_unpaired_braces, escapes_dropped),
        )
    )
    return [reading for reading in readings if reading != text]


def _without_unpaired_braces(match: re.Match[str]) -> str:
    quoted = match.group("quoted")
    if not quoted:
        return match.group()
    paired = _closed_braces(quoted)
    return "".join(char for index, char in enumerate(quoted) if char not in "{}" or index in paired)


def _without_quoted_braces_in_variables(text: str) -> str:
    """`text` without the braces and commas in the quoted parts of each `${...}`."""
    out: list[str] = []
    index = 0
    while (start := text.find("${", index)) >= 0:
        out.append(text[index : start + 2])
        index, depth = start + 2, 1
        while depth and (match := IN_VARIABLE.search(text, index)):
            out.append(text[index : match.start()])
            quoted = match.group("quoted")
            out.append(PATTERN_MARKS.sub("", quoted) if quoted else match.group())
            depth += bool(match.group("opened")) - bool(match.group("closed"))
            index = match.end()
        if depth:
            break
    out.append(text[index:])
    return "".join(out)


def _unquoted(text: str) -> str:
    return QUOTE_OR_ESCAPE.sub(lambda match: match.group(1) or "", text)


def _literal_calls(text: str) -> Iterator[HevyCall]:
    for match in LITERAL_URL.finditer(text):
        path = _normalised(match.group("path") or "/")
        yield HevyCall(path, bool(PATH_PATTERN.search(path) or match.group("substituted")))


@lru_cache(maxsize=64)
def _pattern_calls(text: str, hevy_named: bool, start: _Place) -> tuple[HevyCall, ...]:
    if not MAY_EXPAND.search(text):
        return ()
    calls: dict[HevyCall, None] = {}
    host_ends = (
        (index, place)
        for index, place in _pattern_host_ends(text, start)
        if hevy_named or not place.variable
    )
    for examined, (index, place) in enumerate(host_ends):
        if examined == MAX_HOST_ENDS:
            calls[UNREAD_CALL] = None
            break
        path = _path_at(text, index)
        path_unknown = place.open_ended and not path.startswith(API_ROOT)
        calls[HevyCall(path, path_unknown or bool(PATH_PATTERN.search(path)), True)] = None
    return tuple(calls)


def _path_at(text: str, index: int) -> str:
    match = PATH_AT.match(text, index)
    return _normalised(match.group()) if match else "/"


def _pattern_host_ends(text: str, start: _Place) -> Iterator[tuple[int, _Place]]:
    """Where a host that some pattern spells ends in `text`, with the reading that spells it."""
    closed_braces = _closed_braces(text)
    variable_ends = _variable_ends(text)
    places: _Places = frozenset({TEXT, start})
    # Each open brace pattern: the places before it, and those its finished alternatives reach.
    groups: list[tuple[_Places, _Places]] = []
    # Where the text after a variable or a range starts, with the places it leads to.
    resumed: dict[int, _Places] = {}
    for index, char in enumerate(text.lower()):
        places |= resumed.pop(index, frozenset())
        if index in closed_braces:
            if char == "{":
                skipped = BRACE_RANGE.match(text, index)
                if skipped:
                    _resume(resumed, skipped.end(), _expanded(_ranged(places, skipped)))
                places = _expanded(places)
                groups.append((places, frozenset()))
            else:
                places = _expanded(places | groups.pop()[1])
            continue
        if char == "," and groups:
            before, reached = groups[-1]
            groups[-1] = (before, reached | places)
            places = before
            continue
        if index in variable_ends:
            yield from ((index, place) for place in places if _ends_before_variable(place))
            _resume(resumed, variable_ends[index], _after_variable(places))
            places = frozenset({TEXT})
            continue
        if char == "[":
            brackets = BRACKETS.match(text, index)
            if brackets:
                _resume(resumed, brackets.end(), _expanded(_bracketed(places, brackets.group(1))))
        if char in ENDS_HOST:
            yield from ((index, place) for place in places if _ends_host(place, char))
        places = _step(places, char)
    places |= resumed.pop(len(text), frozenset())
    yield from ((len(text), place) for place in places if _ends_host(place, "/"))


def _closed_braces(text: str) -> frozenset[int]:
    """The index of each brace that has a partner."""
    opened: list[int] = []
    closed: set[int] = set()
    for match in re.finditer(r"[{}]", text):
        if match.group() == "{":
            opened.append(match.start())
        elif opened:
            closed.update((opened.pop(), match.start()))
    return frozenset(closed)


def _variable_ends(text: str) -> dict[int, int]:
    """Where each variable that starts in `text` ends, keyed by the index of its `$`."""
    ends = {match.start(): match.end() for match in VARIABLE.finditer(text)}
    opened: list[int] = []
    # As in bash, a plain `{` inside `${...}` needs no partner: `${A:-{}` is whole.
    for match in re.finditer(r"\$\{|\}", text):
        if match.group() == "${":
            opened.append(match.start())
        elif opened:
            ends[opened.pop()] = match.end()
    return ends


def _resume(resumed: dict[int, _Places], index: int, places: _Places) -> None:
    resumed[index] = resumed.get(index, frozenset()) | places


def _ends_host(place: _Place, char: str) -> bool:
    if not place.expanded or place.at < HOST_END:
        return False
    if place.at == PORT_START and char.isspace():
        return False
    return not place.variable or place.in_url or place.letters >= RECOGNISABLE


def _ends_before_variable(place: _Place) -> bool:
    # After an open-ended host the next variable may as well continue the host: `$A$B.example.com`.
    return not place.open_ended and _ends_host(place, "$")


@lru_cache(maxsize=4096)
def _step(places: _Places, char: str) -> _Places:
    return frozenset(after for place in places for after in _next(place, char))


def _next(place: _Place, char: str) -> Iterator[_Place]:
    if place.at >= 0:
        yield from _next_in_host(place, char)
    elif place in (COLON, SLASHES) and char == "/":
        yield SLASHES
        yield URL_HOST
    elif place in (SLASHES, USER_INFO) and char == "@":
        yield USER_INFO
        yield URL_HOST
    elif place in (SLASHES, USER_INFO, URL_REST) and char not in ENDS_URL:
        yield URL_REST if place == URL_REST or char in "/?#" else USER_INFO
    elif char == ":":
        yield COLON
    else:
        yield TEXT
        if char in STARTS_WORD:
            yield WORD_START


def _next_in_host(place: _Place, char: str) -> Iterator[_Place]:
    if place.at < HOST_END:
        if HEVY_HOST[place.at] == char:
            letters = min(place.letters + 1, RECOGNISABLE)
            yield place._replace(at=place.at + 1, letters=letters, open_ended=False)
    elif char == "." and place.at == HOST_END:
        yield place._replace(at=TRAILING_DOT)
    elif char == ":" and place.at <= TRAILING_DOT:
        yield place._replace(at=PORT_START)
    elif char.isdigit() and place.at >= PORT_START:
        yield place._replace(at=PORT)


@lru_cache(maxsize=4096)
def _expanded(places: _Places) -> _Places:
    return frozenset(place._replace(expanded=True) if place.at >= 0 else place for place in places)


@lru_cache(maxsize=4096)
def _after_variable(places: _Places) -> _Places:
    """The places a variable of any value leads to, the empty value included."""
    after: set[_Place] = set()
    for place in places:
        if place.at < 0:
            after.add(USER_INFO if place == SLASHES else place)
            continue
        varied = place._replace(expanded=True, variable=True)
        if place.at >= HOST_END:
            after.add(varied._replace(open_ended=True))
            continue
        after.update(varied._replace(at=at) for at in range(place.at, HOST_END))
        after.add(varied._replace(at=HOST_END, open_ended=True))
    return frozenset(after)


def _ranged(places: _Places, limits: re.Match[str]) -> _Places:
    first, last, step = limits.groups()
    return _any_of(places, _letters_between(first, last, step))


def _bracketed(places: _Places, inside: str) -> _Places:
    limits = LETTER_RANGE.fullmatch(inside)
    if limits:
        return _any_of(places, _letters_between(*limits.groups()))
    negated = inside[0] in "!^"
    listed = LETTER_RANGE.sub("", inside).lower()
    letters = HOST_LETTERS.intersection(listed)
    for first, last, _ in LETTER_RANGE.findall(inside):
        letters |= _letters_between(first, last, None)
    return _any_of(places, HOST_LETTERS - letters if negated else letters)


def _letters_between(first: str, last: str, step: str | None) -> frozenset[str]:
    """The host's letters in a range such as `a-z`; the host ignores case, so either case counts."""
    every = int(step or 1) or 1
    low, high = sorted((ord(first), ord(last)))
    return frozenset(
        letter
        for letter in HOST_LETTERS
        for code in (ord(letter), ord(letter.upper()))
        if low <= code <= high and (code - ord(first)) % every == 0
    )


def _any_of(places: _Places, letters: frozenset[str]) -> _Places:
    chars = letters or NOT_A_HOST_LETTER
    return frozenset(place for char in chars for place in _step(places, char))


def _normalised(path: str) -> str:
    path = path.split("?")[0].split("#")[0]
    while (decoded := unquote(ENCODED_PERCENTS.sub("%25", path))) != path:
        path = decoded
    return posixpath.normpath(re.sub("/+", "/", path)).lower()
