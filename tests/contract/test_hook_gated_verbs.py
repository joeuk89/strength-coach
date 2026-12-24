from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from support.hook import DECLARATIONS, HASH, a_bash_call, a_declaration, run_hook

from coach.cli.declaration import Declaration
from coach.cli.registry import declarations

EVERY_DECLARATION = [*declarations(), *DECLARATIONS]


def a_command(declaration: Declaration) -> str:
    required = [f"{a.key}.toml" for a in declaration.arguments if a.positional and a.required]
    return " ".join(["coach", declaration.name, *required])


def a_passing_command(declaration: Declaration) -> str:
    expect = f" --expect {HASH}" if any(a.name == "--expect" for a in declaration.arguments) else ""
    return a_command(declaration) + expect


@pytest.mark.parametrize("declaration", EVERY_DECLARATION, ids=lambda d: d.name)
@pytest.mark.parametrize("mode", ["default", "auto", "bypassPermissions", "a-new-mode"])
def test_a_verb_whose_dry_run_passes_gets_no_answer_and_only_a_writing_verb_is_dry_run(
    declaration: Declaration, mode: str
) -> None:
    run = run_hook(
        "pre-tool-use",
        a_bash_call(a_passing_command(declaration), mode=mode),
        declarations=[declaration],
    )

    assert run.stdout == ""
    assert (len(run.dry_runs) == 1) == (declaration.writes in ("hevy", "git", "github"))


@pytest.mark.parametrize(
    "declaration",
    [d for d in EVERY_DECLARATION if d.writes in ("hevy", "git", "github")],
    ids=lambda d: d.name,
)
def test_a_writing_verb_whose_dry_run_is_refused_is_denied(declaration: Declaration) -> None:
    def refusing(argv: Sequence[str], cwd: Path) -> dict[str, Any]:
        return {"ok": False, "error": {"code": "no_instance", "message": "no coach.toml here"}}

    run = run_hook(
        "pre-tool-use",
        a_bash_call(a_passing_command(declaration)),
        declarations=[declaration],
        run_coach=refusing,
    )

    assert run.decision == "deny"
    assert "no_instance" in run.reason


def test_a_new_declaration_writing_hevy_is_dry_run_with_no_change_to_the_hook() -> None:
    added = a_declaration("program adopt", "hevy")

    run = run_hook("pre-tool-use", a_bash_call("coach program adopt"), declarations=[added])

    assert run.dry_runs[0][0] == ["program", "adopt", "--dry-run"]
