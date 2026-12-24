import contextlib
import os
import re
import shlex
import signal
import subprocess
import tempfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from coach.core.errors import Setup

UPSTREAM_FIELDS = "%(HEAD)%00%(upstream:remotename)%00%(upstream:remoteref)%00%(upstream)"
# What git names as the remote of a branch whose upstream is another local branch.
THIS_REPOSITORY = "."
PUSH_TIMEOUT_SECONDS: float = 60
STOP_SECONDS = 2
CREDENTIALS = re.compile(r"(?<=://)[^/@\s]+@")


@dataclass(frozen=True)
class Upstream:
    """Where the current branch pushes, and how many of its commits are not there as far as the
    local refs know."""

    remote: str
    ref: str
    unpushed: int


def is_repo(root: Path) -> bool:
    return (root / ".git").exists()


def check_can_commit(root: Path) -> None:
    """Raise Setup unless git is on the PATH and knows who is committing."""
    for ident in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
        completed = _run(root, "var", ident)
        if completed.returncode != 0:
            raise Setup(
                "git_identity_missing",
                "git does not know who is committing; set it with "
                "`git config --global user.name <name>` and "
                "`git config --global user.email <email>`, then run init again",
            )


def init(root: Path) -> None:
    _git(root, "init", "--quiet")


def changed(root: Path, paths: Sequence[str], *, besides: Iterable[str] = ()) -> bool:
    """Whether git sees any change, untracked files included, under `paths`, leaving out the
    files `besides` names."""
    left_out = [f":(exclude,literal){path}" for path in besides]
    return bool(
        _git(root, "status", "--porcelain", "--untracked-files=all", "--", *paths, *left_out)
    )


def committed(root: Path, path: str) -> bytes | None:
    """The content of `path` in the last commit, None when it holds no such file."""
    completed = _run_bytes(root, "show", f"HEAD:{path}")
    return completed.stdout if completed.returncode == 0 else None


def dirty(root: Path) -> tuple[str, ...]:
    """Every path git sees changed or untracked anywhere in the tree."""
    listed = _git(root, "status", "--porcelain", "--untracked-files=all")
    return tuple(line[3:] for line in listed.splitlines())


def tracks(root: Path, path: str) -> bool:
    """Whether git tracks `path` or any file under it."""
    return bool(_git(root, "ls-files", "--", path))


def commit(root: Path, paths: Sequence[str], message: str) -> str:
    """Commit exactly `paths`, whatever else is staged, and return the commit hash."""
    try:
        # A global excludes file may ignore .claude/; these paths are committed regardless.
        _git(root, "add", "--force", "--", *paths)
        _git(root, "commit", "--quiet", "--message", message, "--", *paths)
    except Setup as error:
        by_hand = f"git add --force -- {shlex.join(paths)} && git commit -m {shlex.quote(message)}"
        raise Setup(
            "git_commit_failed",
            f"the files are written but not committed: {error.message}; fix that, then "
            f"finish by hand with `{by_hand}`",
        ) from error
    return _git(root, "rev-parse", "HEAD").strip()


def has_remote(root: Path) -> bool:
    return bool(_git(root, "remote"))


def upstream(root: Path) -> Upstream | None:
    """The current branch's configured upstream, read from local refs with no network call."""
    for branch in _git(
        root, "for-each-ref", f"--format={UPSTREAM_FIELDS}", "refs/heads"
    ).splitlines():
        head, remote, ref, tracking = branch.split("\0")
        if head == "*" and tracking and remote != THIS_REPOSITORY:
            # An upstream branch not on the remote yet has no local ref, so it lacks every commit.
            unpushed = _git(root, "rev-list", "--count", "--ignore-missing", "HEAD", f"^{tracking}")
            return Upstream(remote, ref, int(unpushed))
    return None


def push(root: Path, to: Upstream) -> str | None:
    """Push the current commit to `to`, never forcing and never asking for input; return why it
    failed, or None once it is there."""
    # A file and not a pipe: an ssh connection kept open for reuse would hold a pipe open after
    # git has finished.
    with tempfile.TemporaryFile() as stderr:
        process = subprocess.Popen(
            ["git", "push", "--quiet", to.remote, f"HEAD:{to.ref}"],
            cwd=root,
            env=_without_prompts(root),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=stderr,
            start_new_session=True,
        )
        try:
            code = process.wait(PUSH_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            return f"git push gave up after {PUSH_TIMEOUT_SECONDS} s"
        finally:
            if process.returncode is None:
                _stop(process)
        if code == 0:
            return None
        stderr.seek(0)
        return _reason(stderr.read().decode("utf-8", errors="replace")) or f"git push exited {code}"


def _without_prompts(root: Path) -> dict[str, str]:
    environment = os.environ
    ssh = (
        environment.get("GIT_SSH_COMMAND")
        or _run(root, "config", "--get", "core.sshCommand").stdout.strip()
        or shlex.quote(environment.get("GIT_SSH") or "ssh")
    )
    return {
        **environment,
        "GIT_TERMINAL_PROMPT": "0",
        # Empty, not unset: git then skips core.askPass and SSH_ASKPASS too.
        "GIT_ASKPASS": "",
        "GCM_INTERACTIVE": "never",
        "GIT_SSH_COMMAND": f"{ssh} -o BatchMode=yes",
    }


def _stop(process: subprocess.Popen[bytes]) -> None:
    """End git and the ssh or credential helper it started, giving git time to remove its locks."""
    # macOS answers EPERM, not ESRCH, for a group whose only member has just exited.
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGTERM)
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(STOP_SECONDS)
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def _reason(stderr: str) -> str:
    lines = (line.strip() for line in stderr.splitlines())
    kept = [line for line in lines if line and not line.startswith(("hint:", "To "))]
    return CREDENTIALS.sub("", "; ".join(kept))


def _git(root: Path, *args: str) -> str:
    completed = _run(root, *args)
    if completed.returncode != 0:
        raise Setup("git_failed", f"git {args[0]} failed: {completed.stderr.strip()}")
    return completed.stdout


def _run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    done = _run_bytes(root, *args)
    return subprocess.CompletedProcess(
        done.args, done.returncode, done.stdout.decode("utf-8"), done.stderr.decode("utf-8")
    )


def _run_bytes(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    # Without it `git status` may rewrite the index, and a dry run touches no file.
    command = ["git", "--no-optional-locks", *args]
    try:
        return subprocess.run(command, cwd=root, capture_output=True, check=False)
    except FileNotFoundError as error:
        raise Setup("git_unavailable", "git is not on the PATH; install git") from error
