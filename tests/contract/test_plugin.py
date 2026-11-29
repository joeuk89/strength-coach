import json
import os
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest
from support.cli import run_coach

from coach.cli import registry
from coach.cli.registry import declarations
from coach.render.instance_files import settings_json

ROOT = Path(__file__).resolve().parents[2]
WRAPPERS = ("coach", "coach-hook")


def hook_commands() -> dict[str, str]:
    document = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    return {
        event: hook["command"]
        for event, matchers in document["hooks"].items()
        for matcher in matchers
        for hook in matcher["hooks"]
    }


def test_the_plugin_declares_session_start_and_pre_tool_use_on_bash_only() -> None:
    document = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))

    assert set(document["hooks"]) == {"SessionStart", "PreToolUse"}
    assert [m.get("matcher") for m in document["hooks"]["PreToolUse"]] == ["Bash"]
    assert set(hook_commands()) == {"SessionStart", "PreToolUse"}


@pytest.mark.parametrize(
    ("event", "argument"), [("SessionStart", "session-start"), ("PreToolUse", "pre-tool-use")]
)
def test_each_hook_calls_the_plugins_own_coach_hook_with_its_event(
    event: str, argument: str
) -> None:
    assert hook_commands()[event] == f'"${{CLAUDE_PLUGIN_ROOT}}/bin/coach-hook" {argument}'


def a_plugin_copy(tmp_path: Path, *, built: bool) -> Path:
    """The plugin's `bin/` in a root of its own, with a stand-in for the built engine."""
    root = tmp_path / "plugin root"
    shutil.copytree(ROOT / "bin", root / "bin")
    if built:
        engine_bin = root / ".venv" / "bin"
        engine_bin.mkdir(parents=True)
        for name in WRAPPERS:
            engine = engine_bin / name
            engine.write_text(f'#!/bin/sh\necho "{name} $* $COACH_PLUGIN_BIN"\n', encoding="utf-8")
            engine.chmod(0o755)
    return root


def run_wrapper(root: Path, name: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(root / "bin" / name), *arguments],
        env={"PATH": ""},
        cwd=root.parent,
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_plugin_ships_a_wrapper_for_each_console_script() -> None:
    pyproject: dict[str, Any] = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))

    assert sorted(path.name for path in (ROOT / "bin").iterdir()) == sorted(WRAPPERS)
    assert sorted(pyproject["project"]["scripts"]) == sorted(WRAPPERS)
    assert all(os.access(ROOT / "bin" / name, os.X_OK) for name in WRAPPERS)


@pytest.mark.parametrize("name", WRAPPERS)
def test_a_wrapper_runs_the_engine_built_in_its_own_plugin_root(name: str, tmp_path: Path) -> None:
    root = a_plugin_copy(tmp_path, built=True)

    completed = run_wrapper(root, name, "status", "--fields", "a b")

    assert completed.returncode == 0
    assert completed.stdout.startswith(f"{name} status --fields a b")


def test_the_hook_wrapper_tells_the_engine_where_the_plugins_bin_is(tmp_path: Path) -> None:
    root = a_plugin_copy(tmp_path, built=True)

    completed = run_wrapper(root, "coach-hook", "session-start")

    assert completed.stdout.strip().endswith(str((root / "bin").resolve()))


def test_with_uv_absent_the_hook_wrapper_says_why_and_exits_0(tmp_path: Path) -> None:
    root = a_plugin_copy(tmp_path, built=False)

    completed = run_wrapper(root, "coach-hook", "session-start")

    assert completed.returncode == 0
    assert completed.stdout.startswith("coach engine could not build itself; it needs uv")


def test_with_uv_absent_the_coach_wrapper_says_why_and_fails(tmp_path: Path) -> None:
    root = a_plugin_copy(tmp_path, built=False)

    completed = run_wrapper(root, "coach")

    assert completed.returncode == 1
    assert "coach: the engine could not build itself; it needs uv" in completed.stderr


def test_the_marketplace_lists_the_one_plugin_at_the_release_tag_of_the_package() -> None:
    plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    marketplace = json.loads(
        (ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8")
    )
    pyproject: dict[str, Any] = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    release = pyproject["project"]["version"]

    (listed,) = marketplace["plugins"]
    assert listed["name"] == plugin["name"]
    assert listed["version"] == release
    assert listed["source"] == {
        "source": "github",
        "repo": "joeuk89/strength-coach",
        "ref": f"v{release}",
    }


def test_coach_hook_is_a_second_console_script() -> None:
    pyproject: dict[str, Any] = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))

    assert pyproject["project"]["scripts"]["coach-hook"] == "coach.cli.hook.app:run"


def test_coach_hook_is_not_a_leaf_and_leaves_the_count_unchanged() -> None:
    before = len(declarations())
    registry.declarations.cache_clear()

    import coach.cli.hook.app  # noqa: F401  # pyright: ignore[reportUnusedImport]

    assert len(registry.declarations()) == before
    assert not any("hook" in d.name for d in registry.declarations())


def test_coach_hook_is_absent_from_help_schema_and_the_permission_rules() -> None:
    asked = [d.name for d in declarations() if d.writes in ("hevy", "git", "github")]

    for text in (run_coach("--help").stdout, run_coach("schema").stdout, settings_json(asked)):
        assert "coach-hook" not in text
