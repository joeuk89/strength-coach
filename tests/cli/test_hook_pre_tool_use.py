import json
from pathlib import Path
from typing import Any

import pytest
from support.hook import HASH, a_bash_call, clean_dry_run, run_hook

from coach.cli.registry import declarations

EVERY_MODE = [
    "default",
    "acceptEdits",
    "plan",
    "auto",
    "bypassPermissions",
    "dontAsk",
    "a-new-mode",
    None,
]


@pytest.mark.parametrize("mode", EVERY_MODE)
def test_plan_apply_with_a_current_expect_gets_no_answer_in_any_mode(mode: str | None) -> None:
    run = run_hook(
        "pre-tool-use", a_bash_call(f"coach plan apply x.toml --expect {HASH}", mode=mode)
    )

    assert run.code == 0
    assert run.stdout == ""
    assert run.dry_runs[0][0] == ["plan", "apply", "x.toml", "--expect", HASH, "--dry-run"]


STALE_APPLY = "coach plan apply x.toml --expect wp-old"


@pytest.mark.parametrize(
    "command",
    [
        STALE_APPLY,
        f"if true; then {STALE_APPLY}; fi",
        f"nice {STALE_APPLY}",
        f"timeout 5 {STALE_APPLY}",
        f"sudo -u me {STALE_APPLY}",
        f"{{ {STALE_APPLY}; }}",
    ],
)
@pytest.mark.parametrize("mode", EVERY_MODE)
def test_a_stale_expect_is_denied_in_every_mode(command: str, mode: str | None) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command, mode=mode))

    assert run.decision == "deny"
    assert "wp-old" in run.reason
    assert HASH in run.reason


@pytest.mark.parametrize("mode", EVERY_MODE)
def test_a_missing_expect_is_denied_in_every_mode(mode: str | None) -> None:
    run = run_hook("pre-tool-use", a_bash_call("coach plan apply x.toml", mode=mode))

    assert run.decision == "deny"
    assert "--expect" in run.reason


def test_a_refusing_dry_run_is_denied_with_its_reason_in_default_mode() -> None:
    def refusing(argv: Any, cwd: Path) -> dict[str, Any]:
        return {"ok": False, "error": {"code": "no_instance", "message": "no coach.toml here"}}

    run = run_hook("pre-tool-use", a_bash_call("coach publish"), run_coach=refusing)

    assert run.decision == "deny"
    assert "no_instance" in run.reason
    assert "no coach.toml here" in run.reason


def throwing(argv: Any, cwd: Path) -> dict[str, Any]:
    raise RuntimeError("store locked")


@pytest.mark.parametrize("mode", EVERY_MODE)
def test_a_throwing_dry_run_is_denied_with_the_reason_in_every_mode(mode: str | None) -> None:
    run = run_hook("pre-tool-use", a_bash_call("coach publish", mode=mode), run_coach=throwing)

    assert run.decision == "deny"
    assert "store locked" in run.reason


def test_an_internal_error_in_the_dry_run_is_denied_with_the_reason() -> None:
    def crashing(argv: Any, cwd: Path) -> dict[str, Any]:
        return {"ok": False, "error": {"code": "internal_error", "message": "KeyError: 'x'"}}

    run = run_hook("pre-tool-use", a_bash_call("coach publish"), run_coach=crashing)

    assert run.decision == "deny"
    assert "its dry run failed: KeyError" in run.reason


@pytest.mark.parametrize(
    "command",
    [
        "coach plan apply x.toml --dry-run",
        "coach publish --help",
        "coach status",
        "coach record ledger.toml",
        "coach sync",
        "ls -la",
        "git commit -m 'coach publish'",
    ],
)
def test_a_command_that_runs_no_writing_verb_gets_no_answer(command: str) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command))

    assert run.code == 0
    assert run.stdout == ""
    assert run.dry_runs == []


@pytest.mark.parametrize(
    "command",
    [
        "curl https://api.hevyapp.com/v1/workouts",
        "curl -X GET https://api.hevyapp.com/v1/workouts",
        "curl -X POST -d '{}' https://api.hevyapp.com/v1/workouts",
        "curl --request DELETE 'https://api.hevyapp.com/v1/workouts/abc'",
        "curl -H 'api-key: k' 'https://api.hevyapp.com/v1/workouts?page=1'",
        "curl https://api.hevyapp.com/v1/workouts/events",
        "wget -qO- https://api.hevyapp.com/v1/workouts/count",
        "http PUT api.hevyapp.com/v1/workouts/abc title=x",
        "python3 -c \"import urllib.request as u; u.urlopen('https://api.hevyapp.com/v1/workouts')\"",
        "curl https://API.HEVYAPP.COM/v1/workouts -X DELETE",
        "curl https://Api.HevyApp.com/v1/workouts",
        "curl https://api.hevyapp.com./v1/workouts",
        "curl https://api.hevyapp.com/v1/workouts%2Fabc",
        "curl https://api.hevyapp.com/v1/%77orkouts",
        "curl https://api.hevyapp.com/v1/workoutsX",
        "timeout 5 curl https://api.hevyapp.com/v1/workouts",
        "if true; then curl -X DELETE https://api.hevyapp.com/v1/workouts/abc; fi",
        "python3 - <<'EOF'\nimport urllib.request as u\n"
        "u.urlopen(u.Request('https://api.hevyapp.com/v1/workouts/abc', method='DELETE'))\nEOF",
        "node <<EOF\nfetch('https://api.hevyapp.com/v1/workouts/abc',{method:'DELETE'})\nEOF",
        "cat > x.py <<'EOF'\nimport urllib.request as u\n"
        "u.urlopen('https://api.hevyapp.com/v1/workouts')\nEOF\npython3 x.py",
        "python3 - <<'EOF'\n# don't log the key\n"
        "import urllib.request as u; u.urlopen('https://api.hevyapp.com/v1/workouts')\nEOF",
        'curl https://api.hevyapp.com/v1/work"outs"',
        "curl 'https://api.hevyapp.com/v1/'workouts",
        "curl https://api.hevyapp.com/v1/work\\outs",
        "curl 'https://api.hevyapp.com/v1/{workouts,routines}'",
        "curl https://api.hevyapp.com/v1/[w]orkouts",
        "curl 'https://api.hevyapp.com/v1/*'",
        "X=outs; curl -X DELETE https://api.hevyapp.com/v1/work$X/abc",
        'curl -X DELETE "https://api.hevyapp.com/v1/$(echo workouts)/abc"',
        "P=/v1/workouts/abc; curl -X DELETE https://api.hevyapp.com$P",
        "curl -X DELETE https://api.hevyapp.com/v1/`echo workouts`/abc",
    ],
)
@pytest.mark.parametrize("mode", EVERY_MODE)
def test_any_method_on_hevy_workouts_is_denied(command: str, mode: str | None) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command, mode=mode))

    assert run.decision == "deny"
    assert "/v1/workouts" in run.reason


@pytest.mark.parametrize(
    "command",
    [
        "curl https://api.hevyapp.com/v1/routines",
        "curl -X PUT -d @r.json https://api.hevyapp.com/v1/routines/r1",
        "wget https://api.hevyapp.com/v1/exercise_templates",
        "python3 - <<'EOF'\nimport urllib.request as u\n"
        "u.urlopen(u.Request('https://api.hevyapp.com/v1/routines/r1', method='PUT'))\nEOF",
    ],
)
@pytest.mark.parametrize("mode", EVERY_MODE)
def test_a_raw_call_on_another_hevy_path_is_denied_and_names_the_coach_verbs(
    command: str, mode: str | None
) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command, mode=mode))

    assert run.decision == "deny"
    assert "coach import" in run.reason
    assert "coach plan apply" in run.reason
    assert run.dry_runs == []


@pytest.mark.parametrize(
    "command",
    [
        "coach publish",
        "/home/a/.local/bin/coach publish",
        "python3 -m coach publish",
        "python3.12 -I -m coach publish",
        "uv run coach publish",
        "env COACH_X=1 coach publish",
        "git add -A && coach publish 2>&1 | tail -5",
        "bash -c 'coach publish'",
        "eval coach publish",
        'echo "$(coach publish)"',
        "echo `coach publish`",
        "(coach publish)",
        "sh -c \"bash -c 'coach publish'\"",
        "if true; then coach publish; fi",
        "for i in 1; do coach publish; done",
        "while true; do coach publish; done",
        "{ coach publish; }",
        "! coach publish",
        "f() { coach publish; }",
        "case x in x) coach publish;; esac",
        "nice coach publish",
        "nice -n 5 coach publish",
        "timeout 60 coach publish",
        "xargs coach publish",
        "nohup coach publish",
        "stdbuf -oL coach publish",
        "uvx coach publish",
        "uvx --from coach coach publish",
        "sudo -u me coach publish",
        "env -C /x coach publish",
        "uv run --with x coach publish",
        "timeout 5 python3 -m coach publish",
        "echo a#b; coach publish",
        "echo x # note\ncoach publish",
        "bash -o pipefail -c 'coach publish'",
        "bash -euo pipefail -c 'coach publish'",
        "bash --norc -c 'coach publish'",
        "bash --rcfile x -c 'coach publish'",
        "bash +O extglob -c 'coach publish'",
        "bash -c -e 'coach publish'",
    ],
)
def test_the_hook_finds_a_writing_verb_wherever_the_shell_runs_it(command: str) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command))

    assert run.stdout == ""
    assert run.dry_runs[0][0] == ["publish", "--dry-run"]


def test_the_dry_run_runs_where_the_command_would() -> None:
    run = run_hook("pre-tool-use", a_bash_call("cd me && coach publish", cwd="/athletes"))

    assert run.dry_runs[0][1] == Path("/athletes/me")


def test_fields_are_dropped_from_the_dry_run_so_it_returns_its_hash() -> None:
    run = run_hook(
        "pre-tool-use", a_bash_call(f"coach plan apply x.toml --expect {HASH} --fields ok")
    )

    assert run.stdout == ""
    assert run.dry_runs[0][0] == ["plan", "apply", "x.toml", "--expect", HASH, "--dry-run"]


@pytest.mark.parametrize(
    ("command", "why"),
    [
        ("coach plan apply x.toml --expect $HASH", "literal values"),
        ('coach plan apply x.toml --expect "$(cat hash)"', "literal values"),
        ("coach publish $FLAGS", "literal values"),
        ("coach plan apply 'x.toml --expect", "No closing quotation"),
        ("coach plan apply x.toml --bogus", "unknown option --bogus"),
    ],
)
@pytest.mark.parametrize("mode", EVERY_MODE)
def test_a_command_the_hook_cannot_vet_is_denied_with_the_reason(
    command: str, why: str, mode: str | None
) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command, mode=mode))

    assert run.decision == "deny"
    assert why in run.reason
    assert run.dry_runs == []


@pytest.mark.parametrize(
    "command",
    [
        "H=api.hevyapp.com; curl https://$H/v1/workouts",
        "curl $(cat hevy-url)  # api.hevyapp.com",
        '"$(which coach)" publish',
        "echo 'coach publish' | bash",
        "bash -s < coach-publish.sh",
    ],
)
def test_a_program_or_hevy_url_known_only_when_the_shell_runs_is_denied(command: str) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command))

    assert run.decision == "deny"
    assert "cannot read" in run.reason
    assert "write it plainly" in run.reason
    assert run.dry_runs == []


@pytest.mark.parametrize(
    "command",
    [
        "V=publish; coach $V",
        "coach plan $V x.toml",
        "coach pub$X",
        "coach plan app${X}",
        "python -m coach $V",
        "timeout 5 coach $V",
        "bash -c 'coach $V'",
        "coach $(echo publish)",
        "coach `echo publish`",
        "coach {publish,}",
        "coach {plan,apply} x.toml",
        "coach pub*",
        "coach publis?",
        "coach publis[h]",
        "coach $V --help",
        "coach --help $V",
        "coach plan $V --dry-run",
        "coach --dry-run $V",
        "coach --fields x $V",
        "coach --fields=x $V",
        "coach --full $V",
        "coach plan --last 5 $V",
        "coach --$X",
        "coach $X nonsense",
        "time -p coach $V",
        "find . -exec coach $V \\;",
        "find . -name x -execdir timeout 5 coach $V \\;",
        "find . -exec true \\; -ok coach $V \\;",
        "git bisect run coach $V",
        "git -C repo submodule --quiet foreach coach $V",
        "for V in publish; do coach $V; done",
    ],
)
def test_a_verb_known_only_when_the_shell_runs_is_denied_without_a_dry_run(command: str) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command), declarations=declarations)

    assert run.decision == "deny"
    assert "literal values" in run.reason
    assert run.dry_runs == []


@pytest.mark.parametrize(
    "command",
    [
        "coach query $KIND",
        "coach query {flags,lines}",
        "coach program show $X",
        "coach --fields x query $KIND",
        "coach --fields $PATHS",
        "coach --last $N status",
        "coach nonsense",
        "coach nonsense $X",
        "coach plan nonsense $X",
        "coach",
        "coach plan",
        "coach --help",
        "grep coach *.md",
        "ls src/coach $DIR",
        "find src/coach -name '*.py'",
        "find . -name coach -path '*x*'",
        "find . \\( -name coach -o -name '*.py' \\)",
        "find . -exec grep coach {} +",
        "find . -exec true \\; -exec grep coach {} \\;",
        "git diff src/coach '*.md'",
        "git add src/coach $X",
        "sed -n 1p coach *.md",
        "awk 1 coach *.md",
        "stat coach *",
        "chmod 755 coach *",
        "chown me coach *",
        "du -sh ~/coach *",
        "tree coach *",
        "tar czf a.tgz coach *.md",
        "touch coach *.md",
        "sort coach *.md",
        "test -e coach -o $X",
        "[ -e coach -o $X ]",
        "for d in src/coach tests/*; do ls $d; done",
        "for d in tests src/coach docs/*; do ls $d; done",
    ],
)
def test_a_command_whose_words_name_no_writing_verb_gets_no_answer(command: str) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command), declarations=declarations)

    assert run.code == 0
    assert run.stdout == ""
    assert run.dry_runs == []


@pytest.mark.parametrize("command", ["coach publish *.md", "coach publish {a,b}"])
def test_a_pattern_in_the_arguments_of_a_writing_verb_still_reads_as_literal(command: str) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command))

    assert run.decision == "deny"
    assert "does not parse" in run.reason


HEVY_HOST_PATTERNS = [
    "curl https://api.hevyapp.{com}/v1/workouts",
    "curl https://{api}.hevyapp.com/v1/workouts",
    "curl https://api.hevyapp.co[m-m]/v1/workouts",
    "curl https://api.hevy{app,x}.com/v1/workouts",
    "H=com; curl https://api.hevyapp.$H/v1/workouts",
    "H=api; curl https://$H.hevyapp.com/v1/workouts",
    "H=hevyapp; curl https://api.$H.com/v1/workouts",
    "U=https://api.hevyapp; curl $U.com/v1/workouts",
]


@pytest.mark.parametrize(
    "command",
    [
        *HEVY_HOST_PATTERNS,
        *(f"bash -c '{command}'" for command in HEVY_HOST_PATTERNS),
        "curl -X DELETE https://api.hevyapp.{com}/v1/workouts/abc",
        "curl https://API.HevyApp.{x,COM}/v1/workouts",
        "curl https://{x,{y,api}}.hevyapp.com/v1/workouts",
        "curl https://api.hevyapp{,.x}.com/v1/workouts",
        "curl https://api.{hevyapp.com/v1/workouts,x}",
        "curl {https://api,x}.hevyapp.com/v1/workouts",
        "curl https://{api.hevyapp.com}/v1/workouts",
        "curl https://api.hevyapp.com{/v1/workouts,/x}",
        "curl https://api.hevyapp.{com}/v1/{workouts,routines}",
        "curl https://api.hevyapp.co{l..n}/v1/workouts",
        "curl 'https://api.hevyapp.co[a-z:2]/v1/workouts'",
        "curl https://api[.]hevyapp.com/v1/workouts",
        "curl https://api.hevyapp.{com}:443/v1/workouts",
        "curl https://api.hevyapp.{com}./v1/workouts",
        "curl https://me:pw@api.hevyapp.{com}/v1/workouts",
        "curl api.hevyapp.{com}/v1/workouts",
        "curl --url=https://api.hevyapp.{com}/v1/workouts",
        'curl https://api.hevyapp."{com}"/v1/workouts',
        "curl https://a\\pi.hevyapp.{'com',x}/v1/workouts",
        "python3 -c \"import os; os.system('curl https://api.hevyapp.{com}/v1/workouts')\"",
        "curl https://api.hevyapp.${H:-com}/v1/workouts",
        "curl https://api.hevyapp.${A:-${B}}/v1/workouts",
        "H=com; curl https://api.hevyapp.${X:-${H}}/v1/workouts",
        "curl https://api.hevyapp.${A:-${B:-${C}}}/v1/workouts",
        "curl https://api.hevyapp.${A:-$(echo com)}/v1/workouts",
        "curl https://api.hevyapp.${A:-{}/v1/workouts",
        "curl 'https://api.hevyapp.'\"${A:-{com}}/v1/workouts\"",
        'curl "https://${HEVY_HOST:-${FALLBACK}}/v1/workouts"',
        "curl https://api.{x,${A:-${B}}}.com/v1/workouts  # hevy",
        "curl https://api.hevyapp.$(echo com)/v1/workouts",
        "curl https://api.hevyapp.$(echo ')' >x; echo com)/v1/workouts",
        "curl https://api.hevyapp.`echo com`/v1/workouts",
        "cat <<EOF\ndon't\nEOF\ncurl https://api.hevyapp.$(echo com)/v1/workouts",
        "A=api.h; B=evyapp.com; curl https://$A$B/v1/workouts  # HEVY",
        "H=hevyapp; bash -c 'curl https://api.$H.com/v1/workouts'",
        "H=hevyapp; echo $(curl https://api.$H.com/v1/workouts)",
        "curl $HEVY_URL/v1/workouts",
        "curl -s --url=$HEVY_URL/v1/workouts",
        "curl $HEVY_URL/workouts",
        "curl -s $HEVY_URL",
        "curl -sS $HEVY_URL",
        "curl -XGET $HEVY_URL",
        "curl -ofoo $HEVY_URL",
        "curl -s$O $HEVY_URL",
        "curl -o -H $HEVY_URL",
        "curl -sSo out.json $HEVY_URL",
        "curl --compressed $HEVY_URL",
        "curl --url $HEVY_URL",
        "wget -q $HEVY_URL",
        "wget -qO- $HEVY_URL",
        "wget -i $HEVY_URL",
        "http GET $HEVY_URL",
        "curl $(cat hevy-url)",
    ],
)
def test_a_host_that_can_expand_to_hevy_is_denied_and_names_workout_history(command: str) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command))

    assert run.decision == "deny"
    assert "api.hevyapp.com/v1/workouts" in run.reason
    assert "Hevy workout history" in run.reason
    assert "write the host out" in run.reason


@pytest.mark.parametrize(
    "command",
    [
        "curl https://api.hevyapp.{com}/v1/routines",
        "H=com; curl https://api.hevyapp.$H/v1/routines",
    ],
)
def test_a_pattern_host_on_another_hevy_path_is_denied_and_names_the_coach_verbs(
    command: str,
) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command))

    assert run.decision == "deny"
    assert "coach plan apply" in run.reason


HIDDEN_BRACES = [
    r"H=com; curl https://api.hevyapp.${H%\}*}/v1/workouts",
    r'H=com; curl "https://api.hevyapp."${H%\}*}/v1/workouts',
    r'H=com; curl "https://api.hevyapp.${H%\}*}/v1/workouts"',
    r"H=api; curl https://${H%\}*}.hevyapp.com/v1/workouts",
    'H=com; curl https://api.hevyapp.${H%"}x"*}/v1/workouts',
    "H=com; curl https://api.hevyapp.${H%'}x'*}/v1/workouts",
    "H=com; curl https://api.hevyapp.${H%$'\\'}x'*}/v1/workouts",
    'H=com; curl "https://api.hevyapp.${H%"}x"*}/v1/workouts"',
    r'H=com; curl https://api.hevyapp.${H%"\"}x"*}/v1/workouts',
    r"""H=com; curl "https://api.hevyapp.${H:-it's\}x}/v1/workouts" -H 'a: b'""",
    'H=com; curl https://api.hevyapp.${H:-"${X}"\\}x}/v1/workouts',
    r"H=https://api.hevyapp.com; curl ${H%\}*}/v1/workouts",
    """H=https://api.hevyapp.com; curl "${H%'}x'*}/v1/workouts\"""",
    r"curl https://api.hevyapp.{\}x,com}/v1/workouts",
    'curl https://api.hevyapp.{"}x",com}/v1/workouts',
    "curl https://api.hevyapp.{'{',com}/v1/workouts",
    "curl https://api.{'}',hevyapp}.com/v1/workouts",
    "curl https://api.hevyapp.{$'\\'}x',com}/v1/workouts",
    """curl https://api.hevyapp.{"it's}x",com}/v1/workouts -H 'a: b'""",
    'curl "https://{api,x}.hevyapp."{"}x",com}/v1/workouts',
]


@pytest.mark.parametrize(
    "command",
    [
        *HIDDEN_BRACES,
        r"bash -c 'H=com; curl https://api.hevyapp.${H%\}*}/v1/workouts'",
        r'H=com; bash -c "curl https://api.hevyapp.${H%\}*}/v1/workouts"',
        'H=com; bash -c "curl https://api.hevyapp.${H%"}x"*}/v1/workouts"',
        """bash -c 'curl https://api.hevyapp.{"}x",com}/v1/workouts'""",
    ],
)
def test_a_hevy_host_with_an_escaped_or_quoted_brace_in_its_pattern_is_denied(
    command: str,
) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command))

    assert run.decision == "deny"
    assert "Hevy workout history" in run.reason
    assert "a pattern or variable in a URL's host" in run.reason


@pytest.mark.parametrize(
    "command",
    [
        "curl https://{a,b}.example.com/v1/workouts",
        "curl https://$HOST/v1/workouts",
        "curl $URL",
        r"curl https://${HOST%\}*}/v1/workouts",
        r"H=hevy; curl https://${H%\}*}.example.com/v1/workouts",
        """H=hevy; curl https://${H%'}x'*}.example.com/v1/workouts""",
        r"curl -o ${OUT%\}*} https://example.com/hevy",
        r"grep -r https://api.hevyapp.${H%\}*}/v1/workouts docs",
        "curl https://api.hevyapp.{org,net}/v1/workouts",
        "curl 'https://api.hevyapp.{org,net}/v1/workouts'",
        'curl https://api.hevyapp.{"}x",org}/v1/workouts',
        "curl https://api.hevyapp.co[a-l]/v1/workouts",
        "curl 'https://api.hevyapp.co[b-z:2]/v1/workouts'",
        "curl https://api.hevyapp.{com}.example.com/v1/workouts",
        "curl https://my{api}.hevyapp.com/v1/workouts",
        "H=hevy; curl https://$H.example.com/v1/workouts",
        "H=hevy; curl https://$H$X.example.com:$PORT/v1/workouts",
        "curl https://example.com/hevy/$X/v1/workouts",
        "curl https://example.com/api.$X/hevy",
        "curl 'https://example.com/?from=hevy&to=$X.com'",
        'curl -H "$AUTH" -u "$U:$P" -o "$OUT" https://example.com/hevy',
        'curl -H "x-key: $HEVY_KEY" https://example.com/',
        'curl -sSo "$OUT" https://example.com/hevy.json',
        'curl -sH "$AUTH" https://example.com/hevy',
        *(
            f'curl {option} "$X" https://example.com/hevy'
            for option in ("-A", "-b", "-w", "-m", "-T", "-x", "--max-time", "--cacert")
        ),
        'curl --output-dir "$DIR" -O https://example.com/hevy',
        *(
            f'wget {option} "$X" https://example.com/hevy.json'
            for option in ("-O", "-qO", "-o", "-P", "--header", "--output-document")
        ),
        'http -a "$U:$P" https://example.com/hevy',
        'curl "https://${HOST:-${FALLBACK}}/v1/workouts"',
        'curl "https://${A:-${B}}.example.com/hevy"',
        'for f in hevy/*.json; do python3 read.py "$f"; done',
        "grep -r 'api.hevyapp.{com}/v1/workouts' docs",
        "grep -r https://api.hevyapp.$H/v1/workouts docs",
    ],
)
def test_a_command_that_cannot_reach_the_hevy_host_gets_no_answer(command: str) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command))

    assert run.code == 0
    assert run.stdout == ""


@pytest.mark.parametrize(
    "command",
    [
        "curl 'https://api.hevyapp.{com}/v1/workouts",
        "echo 'curl https://api.hevyapp.{com}/v1/workouts' | bash",
        "H=hevyapp; $CLIENT https://api.$H.com/v1/workouts",
        "curl https://api.hevyapp.{com}/v1/routines $FLAGS",
    ],
)
def test_an_unreadable_command_with_a_pattern_for_the_hevy_host_is_denied(command: str) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command))

    assert run.decision == "deny"
    assert "cannot read" in run.reason


@pytest.mark.parametrize(
    "pattern",
    [
        "{" * 20_000 + "com" + "}" * 20_000,
        "{a,b}" * 20_000,
        "{" * 50_000,
        "[a-z]" * 20_000,
        "$H" * 20_000,
        "${" * 20_000,
        "${" * 20_000 + "}" * 20_000,
        "${A:-{" * 20_000,
        "$(" * 20_000,
        "//$H/" * 20_000,
        "https://$H/../../" * 5_000,
        "https://$H/#" * 10_000,
        " https://$H/%" + "25" * 40_000 + "2f",
        r"${H%\}" * 20_000,
        "${H%'}'}" * 10_000,
        "{'}',a}" * 10_000,
    ],
    ids=[
        "nested",
        "repeated",
        "unclosed",
        "brackets",
        "variables",
        "parameters",
        "nested parameters",
        "parameters and braces",
        "substitutions",
        "urls",
        "urls with one path",
        "urls with no path",
        "percent signs",
        "escaped braces",
        "quoted braces in variables",
        "quoted braces in patterns",
    ],
)
def test_a_huge_pattern_beside_a_pattern_for_the_hevy_host_is_still_denied(pattern: str) -> None:
    command = f"curl https://api.hevyapp.{{com}}/v1/workouts https://api.hevyapp.{pattern}/"

    run = run_hook("pre-tool-use", a_bash_call(command))

    assert run.decision == "deny"
    assert "Hevy workout history" in run.reason


def test_workout_history_after_many_other_pattern_urls_is_still_named() -> None:
    others = " ".join(f"https://api.hevyapp.$H/v1/routines/{number}" for number in range(100))

    run = run_hook("pre-tool-use", a_bash_call(f"curl {others} https://api.hevyapp.$H/v1/workouts"))

    assert run.decision == "deny"
    assert "Hevy workout history" in run.reason


def test_a_deny_anywhere_in_the_command_denies_it_whole() -> None:
    run = run_hook(
        "pre-tool-use", a_bash_call("coach publish; curl https://api.hevyapp.com/v1/workouts")
    )

    assert run.decision == "deny"
    assert "/v1/workouts" in run.reason


def test_two_refused_verbs_are_denied_once_with_both_reasons() -> None:
    run = run_hook("pre-tool-use", a_bash_call("coach plan apply x.toml && coach publish --bogus"))

    assert run.decision == "deny"
    assert "coach plan apply" in run.reason
    assert "coach publish" in run.reason


def test_a_tool_other_than_bash_gets_no_answer() -> None:
    stdin = json.dumps(
        {"tool_name": "Write", "tool_input": {"file_path": "x"}, "permission_mode": "default"}
    )

    run = run_hook("pre-tool-use", stdin)

    assert run.stdout == ""


@pytest.mark.parametrize(
    "stdin",
    [
        "not json",
        "[]",
        '{"tool_name": "Bash"}',
        '{"tool_name": "Bash", "tool_input": {}, "cwd": "/me/coach"}',
    ],
)
def test_hook_input_that_holds_no_command_gets_no_answer(stdin: str) -> None:
    run = run_hook("pre-tool-use", stdin)

    assert run.code == 0
    assert run.stdout == ""


def broken_registry() -> Any:
    raise RuntimeError("no registry")


@pytest.mark.parametrize("command", ["ls", "git status"])
@pytest.mark.parametrize("mode", EVERY_MODE)
def test_a_failure_inside_the_hook_gives_no_answer_on_any_other_command(
    command: str, mode: str | None
) -> None:
    run = run_hook(
        "pre-tool-use",
        a_bash_call(command, mode=mode, cwd="/me/coach"),
        declarations=broken_registry,
    )

    assert run.code == 0
    assert run.stdout == ""


@pytest.mark.parametrize(
    "command",
    [
        "coach status",
        "coach publish",
        "curl https://API.hevyapp.com/v1/workouts",
        *HEVY_HOST_PATTERNS,
        'curl https://api.hevyapp."{com}"/v1/workouts',
        *HIDDEN_BRACES,
    ],
)
@pytest.mark.parametrize("mode", EVERY_MODE)
def test_a_failure_inside_the_hook_denies_a_command_that_mentions_coach_or_hevy(
    command: str, mode: str | None
) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command, mode=mode), declarations=broken_registry)

    assert run.code == 0
    assert run.decision == "deny"
    assert "no registry" in run.reason


def test_a_dry_run_whose_envelope_the_hook_cannot_read_is_denied() -> None:
    def broken(argv: Any, cwd: Path) -> dict[str, Any]:
        return {"ok": True}

    run = run_hook(
        "pre-tool-use", a_bash_call(f"coach plan apply x.toml --expect {HASH}"), run_coach=broken
    )

    assert run.code == 0
    assert run.decision == "deny"


EVERY_KIND_OF_COMMAND = [
    *(f"coach plan apply x.toml{flag}" for flag in ("", f" --expect {HASH}", " --expect wp-old")),
    "coach publish",
    "coach publish $X",
    "coach publish --bogus",
    "coach publish 'oops",
    "coach status",
    "curl https://api.hevyapp.com/v1/routines",
    "curl https://api.hevyapp.com/v1/workouts",
    "ls",
]


@pytest.mark.parametrize("command", EVERY_KIND_OF_COMMAND)
@pytest.mark.parametrize("mode", EVERY_MODE)
@pytest.mark.parametrize("dry_run", [clean_dry_run(), throwing], ids=["clean", "throwing"])
def test_the_hook_only_ever_denies_or_stays_silent(
    command: str, mode: str | None, dry_run: Any
) -> None:
    run = run_hook("pre-tool-use", a_bash_call(command, mode=mode), run_coach=dry_run)

    assert run.decision in (None, "deny")
