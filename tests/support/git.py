import subprocess
from pathlib import Path

import pytest


def isolate_git(monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
    """A committer identity and no global or system git config, so tests never read the user's."""
    for name, value in {
        "GIT_CONFIG_GLOBAL": str(home / "no-global-gitconfig"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Athlete",
        "GIT_AUTHOR_EMAIL": "athlete@example.com",
        "GIT_COMMITTER_NAME": "Athlete",
        "GIT_COMMITTER_EMAIL": "athlete@example.com",
    }.items():
        monkeypatch.setenv(name, value)


def commit_subjects(root: Path) -> list[str]:
    listed = subprocess.run(
        ["git", "log", "--format=%s"], cwd=root, capture_output=True, text=True, check=True
    )
    return listed.stdout.splitlines()


def committed_files(root: Path) -> set[str]:
    listed = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", "HEAD"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    return set(listed.stdout.splitlines())


def commit_everything(root: Path, message: str) -> None:
    subprocess.run(["git", "add", "--all"], cwd=root, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", message], cwd=root, check=True)


def git_output(root: Path, *args: str) -> str:
    completed = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True)
    return completed.stdout.strip()


def a_bare_remote(root: Path, bare: Path) -> Path:
    """A local bare repository as `root`'s origin, with no upstream set on any branch."""
    subprocess.run(["git", "init", "--quiet", "--bare", str(bare)], check=True)
    git_output(root, "remote", "add", "origin", str(bare))
    return bare


def an_upstream(root: Path, bare: Path) -> Path:
    """`a_bare_remote` that the current branch tracks and is level with."""
    a_bare_remote(root, bare)
    git_output(root, "push", "--quiet", "--set-upstream", "origin", "HEAD")
    return bare


def branch_tip(root: Path, bare: Path) -> str:
    """The commit `bare` holds for the branch `root` is on."""
    branch = git_output(root, "symbolic-ref", "HEAD")
    return git_output(bare, "rev-parse", branch)


def an_executable(path: Path, script: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\n{script}", encoding="utf-8")
    path.chmod(0o755)
    return path


def a_watched_remote(root: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point `root`'s origin at an ssh address whose `ssh` never connects; the returned file
    exists once anything has tried to reach it."""
    contacted = root.parent / "contacted"
    ssh = an_executable(root.parent / "watched" / "ssh", f'touch "{contacted}"\nexit 255\n')
    monkeypatch.setenv("GIT_SSH_COMMAND", str(ssh))
    git_output(root, "remote", "set-url", "origin", "ssh://git@backup.invalid/athlete.git")
    return contacted
