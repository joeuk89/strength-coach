import datetime
import os
import shutil
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import pytest
from support.blocks import BOUNDARY, two_closed_blocks
from support.cli import Run, run_coach
from support.clock import FixedClock, at
from support.git import (
    a_bare_remote,
    a_watched_remote,
    an_executable,
    an_upstream,
    branch_tip,
    commit_everything,
    commit_subjects,
    committed_files,
    git_output,
    isolate_git,
)
from support.plans import a_mapped_routine, an_approved_plan
from support.scenarios import a_check_in, a_history_on_the_catalogue, a_session

from coach.cli import app, git
from coach.store import routine_map, rows
from coach.store.connection import open_store

ENGINE = "0.3.0"


@pytest.fixture(scope="module")
def initialised(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One `coach init` per module, copied into each test; init alone costs a tenth of a second."""
    home = tmp_path_factory.mktemp("home")
    root = home / "athlete"
    root.mkdir()
    with pytest.MonkeyPatch.context() as patch:
        isolate_git(patch, home)
        patch.setattr(app, "engine_version", lambda: ENGINE)
        patch.chdir(root)
        assert run_coach("init", "--defaults").code == 0
    with open_store(root / ".coach" / "coach.db") as conn:
        a_history_on_the_catalogue(conn)
    conn.close()
    return root


@pytest.fixture
def instance(initialised: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    isolate_git(monkeypatch, tmp_path)
    monkeypatch.setattr(app, "engine_version", lambda: ENGINE)
    root = tmp_path / "athlete"
    shutil.copytree(initialised, root)
    monkeypatch.chdir(root)
    return root


def test_publish_twice_on_an_unchanged_store_makes_one_commit_then_none(instance: Path) -> None:
    first = run_coach("publish")
    second = run_coach("publish")

    assert first.code == 0, first.stdout
    assert second.code == 0, second.stdout
    assert commit_subjects(instance) == ["coach publish", f"coach init v{ENGINE}"]
    assert first.envelope["result"]["commit"] is not None
    assert second.envelope["result"]["commit"] is None
    assert second.envelope["result"]["written"] == []


def test_publish_commits_the_export_with_rows_per_table(instance: Path) -> None:
    run = run_coach("publish")

    result = run.envelope["result"]
    assert result["rows"]["workout"] == 2
    assert result["rows"]["logged_set"] == 14
    assert "export/manifest.json" in result["written"]
    assert "export/workout.jsonl" in result["written"]
    assert {"export/manifest.json", "export/workout.jsonl"} <= committed_files(instance)


def test_publish_commits_the_athlete_authored_files_and_the_write_audit(instance: Path) -> None:
    (instance / "profile.md").write_text("# Athlete\n", encoding="utf-8")
    (instance / "kit" / "home.json").write_text("{}\n", encoding="utf-8")
    (instance / "hevy").mkdir()
    (instance / "hevy" / "writes.jsonl").write_text("{}\n", encoding="utf-8")
    with (instance / "coach.toml").open("a", encoding="utf-8") as toml:
        toml.write("\n")

    run = run_coach("publish")

    assert run.code == 0, run.stdout
    assert run.envelope["result"]["athlete_files"] == ["coach.toml", "kit/home.json", "profile.md"]
    assert {"profile.md", "kit/home.json", "hevy/writes.jsonl"} <= committed_files(instance)
    status = run_coach("status")
    assert status.envelope["result"]["export"]["behind_store"] is False


def test_an_athlete_edit_alone_is_committed_by_the_next_publish(instance: Path) -> None:
    run_coach("publish")
    (instance / "profile.md").write_text("# Athlete\n", encoding="utf-8")

    run = run_coach("publish")

    assert run.envelope["result"]["commit"] is not None
    assert run.envelope["result"]["written"] == ["pages/athlete.md"]
    assert "profile.md" in committed_files(instance)
    assert "## Profile\n\n# Athlete\n" in (instance / "pages" / "athlete.md").read_text(
        encoding="utf-8"
    )


def test_a_dry_run_lists_files_and_row_counts_and_writes_and_commits_nothing(
    instance: Path,
) -> None:
    run = run_coach("publish", "--dry-run")

    assert run.code == 0, run.stdout
    result = run.envelope["result"]
    assert result["dry_run"] is True
    assert "commit" not in result
    assert result["rows"]["workout"] == 2
    assert "export/workout.jsonl" in result["written"]
    assert result["athlete_files"] == ["coach.toml"]
    assert not (instance / "export").exists()
    assert commit_subjects(instance) == [f"coach init v{ENGINE}"]


def test_a_new_row_after_publish_is_written_and_committed_by_the_next(instance: Path) -> None:
    run_coach("publish")
    with open_store(instance / ".coach" / "coach.db") as conn:
        a_session(conn, "push_b")
    conn.close()

    run = run_coach("publish")

    assert run.envelope["result"]["written"] == ["export/manifest.json", "export/session.jsonl"]
    assert len(commit_subjects(instance)) == 3


def test_an_export_file_for_no_table_is_deleted(instance: Path) -> None:
    run_coach("publish")
    (instance / "export" / "block.jsonl").write_text("", encoding="utf-8")

    run = run_coach("publish")

    assert run.envelope["result"]["deleted"] == ["export/block.jsonl"]
    assert not (instance / "export" / "block.jsonl").exists()


def test_publish_outside_a_git_repository_stops_with_git_failed(instance: Path) -> None:
    shutil.rmtree(instance / ".git")

    run = run_coach("publish")

    assert run.code == 5
    assert run.envelope["error"]["code"] == "git_failed"
    assert not (instance / "export").exists()


def test_publish_clears_store_behind_export(instance: Path) -> None:
    run_coach("publish")
    database = instance / ".coach" / "coach.db"
    database.unlink()
    open_store(database).close()
    assert run_coach("status").envelope["result"]["export"]["store_behind_export"] is True

    assert run_coach("publish").code == 0

    assert run_coach("status").envelope["result"]["export"] == {
        "behind_store": False,
        "store_behind_export": False,
    }


def test_a_deleted_kit_file_is_removed_by_the_next_publish(instance: Path) -> None:
    (instance / "kit" / "home.json").write_text("{}\n", encoding="utf-8")
    (instance / "kit" / "gym.json").write_text("{}\n", encoding="utf-8")
    run_coach("publish")
    (instance / "kit" / "gym.json").unlink()

    run = run_coach("publish")

    assert run.envelope["result"]["commit"] is not None
    assert "kit/gym.json" not in committed_files(instance)
    assert "kit/home.json" in committed_files(instance)


def test_a_deleted_profile_is_removed_by_the_next_publish(instance: Path) -> None:
    (instance / "profile.md").write_text("# Athlete\n", encoding="utf-8")
    run_coach("publish")
    (instance / "profile.md").unlink()

    run = run_coach("publish")

    assert run.envelope["result"]["commit"] is not None
    assert "profile.md" not in committed_files(instance)


def pages_on_disk(root: Path) -> dict[str, bytes]:
    found = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.glob("pages/**/*.md")}
    return found | {"README.md": (root / "README.md").read_bytes()}


def test_publish_writes_the_pages_and_the_readme_and_commits_them(instance: Path) -> None:
    run = run_coach("publish")

    assert run.code == 0, run.stdout
    written = run.envelope["result"]["written"]
    assert {
        "README.md",
        "pages/week.md",
        "pages/athlete.md",
        "pages/progress.md",
        "pages/check-ins/2026-11-01.md",
    } <= set(written)
    assert {"README.md", "pages/week.md", "pages/check-ins/2026-11-01.md"} <= committed_files(
        instance
    )


def test_two_publishes_of_an_unchanged_store_write_byte_identical_pages(instance: Path) -> None:
    run_coach("publish")
    first = pages_on_disk(instance)

    second = run_coach("publish")

    assert pages_on_disk(instance) == first
    assert second.envelope["result"]["commit"] is None
    assert second.envelope["result"]["written"] == []


def test_a_retired_sessions_page_and_a_superseded_check_ins_page_go_at_the_next_publish(
    instance: Path,
) -> None:
    store = instance / ".coach" / "coach.db"
    with open_store(store) as conn:
        a_mapped_routine(conn, "upper_a", "r-upper", updated_at="2026-11-01T08:00:00+00:00")
    conn.close()
    run_coach("publish")
    assert (instance / "pages" / "routines" / "upper_a.md").is_file()
    with open_store(store) as conn:
        plan_id = an_approved_plan(conn, "2026-11-02")
        routine_map.record(
            conn,
            "upper_a",
            "r-upper",
            "retired",
            plan_id=plan_id,
            at="2026-11-02T08:00:00+00:00",
            verified=True,
        )
        a_check_in(conn, "ci-2026-11-08")
        rows.supersede(conn, "check_in", "ci-2026-11-01-2", "ci-2026-11-08")
    conn.close()

    run = run_coach("publish")

    assert set(run.envelope["result"]["deleted"]) == {
        "pages/routines/upper_a.md",
        "pages/check-ins/2026-11-01.md",
    }
    assert not (instance / "pages" / "routines" / "upper_a.md").exists()
    assert "pages/check-ins/2026-11-01.md" not in committed_files(instance)
    assert "pages/check-ins/2026-11-08.md" in committed_files(instance)


def test_a_hand_edit_to_a_page_is_overwritten_by_the_next_publish(instance: Path) -> None:
    run_coach("publish")
    first = (instance / "pages" / "week.md").read_bytes()
    (instance / "pages" / "week.md").write_text("mine\n", encoding="utf-8")
    (instance / "pages" / "notes.md").write_text("mine\n", encoding="utf-8")

    run = run_coach("publish")

    assert (instance / "pages" / "week.md").read_bytes() == first
    assert not (instance / "pages" / "notes.md").exists()
    assert run.envelope["result"]["written"] == ["pages/week.md"]


def test_a_dry_run_lists_the_pages_and_writes_none(instance: Path) -> None:
    run = run_coach("publish", "--dry-run")

    assert "pages/week.md" in run.envelope["result"]["written"]
    assert not (instance / "pages").exists()
    assert not (instance / "README.md").exists()


def test_publish_prints_no_page_to_stdout(instance: Path) -> None:
    run = run_coach("publish")

    assert "hand edits are overwritten" not in run.stdout
    assert "Training went well." not in run.stdout


def test_a_publish_weeks_later_on_an_unchanged_store_writes_the_same_pages(
    instance: Path,
) -> None:
    store = instance / ".coach" / "coach.db"
    store.unlink()
    with (
        closing(two_closed_blocks(pull_up_reps=(6, 6, 7, 7, 8, 8))) as built,
        closing(sqlite3.connect(store)) as target,
    ):
        built.backup(target)
    run_coach("publish", clock=FixedClock(at(BOUNDARY)))
    first = pages_on_disk(instance)

    later = run_coach("publish", clock=FixedClock(at(BOUNDARY + datetime.timedelta(days=60))))

    assert later.code == 0, later.stdout
    assert pages_on_disk(instance) == first
    assert later.envelope["result"]["commit"] is None


def two_commits_by_hand(root: Path) -> None:
    for name in ("one.txt", "two.txt"):
        (root / name).write_text(name, encoding="utf-8")
        commit_everything(root, name)


def test_publish_with_an_upstream_leaves_it_at_the_new_commit(instance: Path) -> None:
    bare = an_upstream(instance, instance.parent / "remote.git")

    run = run_coach("publish")

    assert run.code == 0, run.stdout
    assert run.envelope["result"]["push"] == "pushed"
    assert run.envelope["result"]["commit"] == branch_tip(instance, bare)
    assert run.envelope["warnings"] == []


def test_publish_with_nothing_to_commit_pushes_the_commits_the_upstream_lacks(
    instance: Path,
) -> None:
    run_coach("publish")
    bare = an_upstream(instance, instance.parent / "remote.git")
    two_commits_by_hand(instance)

    run = run_coach("publish")

    assert run.envelope["result"]["commit"] is None
    assert run.envelope["result"]["push"] == "pushed"
    assert branch_tip(instance, bare) == git_output(instance, "rev-parse", "HEAD")


def test_publish_with_nothing_to_commit_and_nothing_to_push_is_up_to_date(instance: Path) -> None:
    an_upstream(instance, instance.parent / "remote.git")
    run_coach("publish")

    run = run_coach("publish")

    assert run.envelope["result"]["commit"] is None
    assert run.envelope["result"]["push"] == "up_to_date"


def test_publish_with_no_remote_commits_only_and_says_so(instance: Path) -> None:
    run = run_coach("publish")

    assert run.code == 0, run.stdout
    assert run.envelope["result"]["push"] == "no_remote"
    assert run.envelope["result"]["commit"] == git_output(instance, "rev-parse", "HEAD")
    assert run.envelope["warnings"] == []


def test_publish_with_a_remote_and_no_upstream_commits_only_and_says_so(instance: Path) -> None:
    bare = a_bare_remote(instance, instance.parent / "remote.git")

    run = run_coach("publish")

    assert run.code == 0, run.stdout
    assert run.envelope["result"]["push"] == "no_upstream"
    assert run.envelope["result"]["commit"] == git_output(instance, "rev-parse", "HEAD")
    assert git_output(bare, "for-each-ref") == ""


def test_publish_on_a_detached_head_or_a_local_upstream_has_no_upstream(instance: Path) -> None:
    an_upstream(instance, instance.parent / "remote.git")
    branch = git_output(instance, "symbolic-ref", "--short", "HEAD")
    git_output(instance, "checkout", "--quiet", "-b", "side", "--track", branch)

    tracking_a_local_branch = run_coach("publish").envelope["result"]["push"]
    git_output(instance, "checkout", "--quiet", "--detach")
    detached = run_coach("publish").envelope["result"]["push"]

    assert (tracking_a_local_branch, detached) == ("no_upstream", "no_upstream")


def test_publish_creates_the_upstream_branch_of_a_remote_that_is_still_empty(
    instance: Path,
) -> None:
    bare = a_bare_remote(instance, instance.parent / "remote.git")
    branch = git_output(instance, "symbolic-ref", "--short", "HEAD")
    git_output(instance, "config", f"branch.{branch}.remote", "origin")
    git_output(instance, "config", f"branch.{branch}.merge", f"refs/heads/{branch}")

    run = run_coach("publish")

    assert run.envelope["result"]["push"] == "pushed"
    assert branch_tip(instance, bare) == run.envelope["result"]["commit"]


def test_publish_pushes_to_an_upstream_branch_of_another_name(instance: Path) -> None:
    bare = an_upstream(instance, instance.parent / "remote.git")
    git_output(instance, "push", "--quiet", "--set-upstream", "origin", "HEAD:refs/heads/backup")

    run = run_coach("publish")

    assert run.envelope["result"]["push"] == "pushed"
    assert git_output(bare, "rev-parse", "backup") == run.envelope["result"]["commit"]
    assert branch_tip(instance, bare) != run.envelope["result"]["commit"]


def the_push_failure(run: Run, instance: Path) -> str:
    """The one warning's reason, once the publish is seen to have succeeded with its commit."""
    assert run.code == 0, run.stdout
    result = run.envelope["result"]
    assert result["push"] == "failed"
    assert result["commit"] == git_output(instance, "rev-parse", "HEAD")
    [warning] = run.envelope["warnings"]
    assert (warning["key"], warning["severity"]) == ("remote_behind@instance", "warning")
    assert warning["params"]["unpushed"] == 1
    assert warning["params"]["why"] in warning["message"]
    return warning["params"]["why"]


def test_a_push_the_remote_rejects_keeps_the_commit_and_never_forces_or_merges(
    instance: Path,
) -> None:
    bare = an_upstream(instance, instance.parent / "remote.git")
    elsewhere = instance.parent / "elsewhere"
    git_output(instance.parent, "clone", "--quiet", str(bare), str(elsewhere))
    (elsewhere / "theirs.txt").write_text("theirs", encoding="utf-8")
    commit_everything(elsewhere, "theirs")
    git_output(elsewhere, "push", "--quiet")
    theirs = branch_tip(instance, bare)

    run = run_coach("publish")

    assert "rejected" in the_push_failure(run, instance)
    assert branch_tip(instance, bare) == theirs
    assert commit_subjects(instance) == ["coach publish", f"coach init v{ENGINE}"]


def test_a_remote_that_cannot_be_reached_keeps_the_commit_and_says_why(instance: Path) -> None:
    bare = an_upstream(instance, instance.parent / "remote.git")
    shutil.rmtree(bare)

    run = run_coach("publish")

    assert "remote.git" in the_push_failure(run, instance)


def test_the_publish_after_a_failed_push_pushes_what_was_left_behind(instance: Path) -> None:
    bare = an_upstream(instance, instance.parent / "remote.git")
    away = bare.rename(bare.with_name("away.git"))
    failed = run_coach("publish")
    away.rename(bare)

    run = run_coach("publish")

    assert run.envelope["result"]["push"] == "pushed"
    assert run.envelope["warnings"] == []
    assert branch_tip(instance, bare) == failed.envelope["result"]["commit"]


def test_an_https_remote_that_wants_a_password_fails_without_asking(
    instance: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    an_upstream(instance, instance.parent / "remote.git")
    tools = instance.parent / "tools"
    asked = instance.parent / "asked"
    askpass = an_executable(tools / "askpass", f'echo "$1" >> "{asked}"\necho secret\n')
    # Stands in for git's own https helper, which gets its credentials from the same command.
    an_executable(
        tools / "git-remote-locked",
        "printf 'protocol=https\\nhost=backup.invalid\\n\\n' | git credential fill >&2\nexit 128\n",
    )
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("GIT_ASKPASS", str(askpass))
    monkeypatch.setenv("SSH_ASKPASS", str(askpass))
    monkeypatch.setattr(git, "PUSH_TIMEOUT_SECONDS", 10)
    git_output(instance, "remote", "set-url", "origin", "locked::backup")

    run = run_coach("publish")

    assert "could not read Username" in the_push_failure(run, instance)
    assert not asked.exists()


@pytest.mark.parametrize("configured_in", ["environment", "config", "program"])
def test_an_ssh_remote_that_wants_a_password_fails_without_asking(
    instance: Path, monkeypatch: pytest.MonkeyPatch, configured_in: str
) -> None:
    an_upstream(instance, instance.parent / "remote.git")
    ssh = an_executable(
        instance.parent / "tools" / "ssh",
        'case "$*" in *BatchMode=yes*) echo "Permission denied (publickey)." >&2; exit 255;; esac\n'
        "sleep 30\n",
    )
    for name in ("GIT_SSH_COMMAND", "GIT_SSH"):
        monkeypatch.delenv(name, raising=False)
    if configured_in == "environment":
        monkeypatch.setenv("GIT_SSH_COMMAND", str(ssh))
    elif configured_in == "config":
        git_output(instance, "config", "core.sshCommand", str(ssh))
    else:
        monkeypatch.setenv("GIT_SSH", str(ssh))
    monkeypatch.setattr(git, "PUSH_TIMEOUT_SECONDS", 10)
    git_output(instance, "remote", "set-url", "origin", "ssh://git@backup.invalid/athlete.git")

    run = run_coach("publish")

    assert "Permission denied (publickey)" in the_push_failure(run, instance)


def test_a_push_that_hangs_is_given_up_and_leaves_nothing_running(
    instance: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    an_upstream(instance, instance.parent / "remote.git")
    started = instance.parent / "started"
    an_executable(
        instance / ".git" / "hooks" / "pre-push", f'echo $$ > "{started}"\nexec sleep 30\n'
    )
    monkeypatch.setattr(git, "PUSH_TIMEOUT_SECONDS", 1)

    run = run_coach("publish")

    assert "gave up after 1 s" in the_push_failure(run, instance)
    assert stops_running(int(started.read_text(encoding="utf-8")))


def stops_running(pid: int) -> bool:
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


def test_a_password_in_the_remotes_address_stays_out_of_the_warning(
    instance: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    an_upstream(instance, instance.parent / "remote.git")
    tools = instance.parent / "tools"
    an_executable(tools / "git-remote-locked", 'echo "fatal: cannot reach $2" >&2\nexit 128\n')
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
    git_output(
        instance, "remote", "set-url", "origin", "locked::https://athlete:s3cret@backup.invalid/a"
    )

    run = run_coach("publish")

    assert "https://backup.invalid/a" in the_push_failure(run, instance)
    assert "s3cret" not in run.stdout


def git_state(root: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in (root / ".git").rglob("*") if p.is_file()}


def test_a_dry_run_says_a_real_run_would_push_and_reaches_no_remote(
    instance: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    an_upstream(instance, instance.parent / "remote.git")
    contacted = a_watched_remote(instance, monkeypatch)
    before = git_state(instance)

    dry = run_coach("publish", "--dry-run")

    assert dry.code == 0, dry.stdout
    assert dry.envelope["result"]["push"] == "pushed"
    assert dry.envelope["warnings"] == []
    assert not contacted.exists()
    assert git_state(instance) == before
    assert run_coach("publish").envelope["result"]["push"] == "failed"
    assert contacted.exists()


def test_a_dry_run_with_only_unpushed_commits_says_a_real_run_would_push(instance: Path) -> None:
    run_coach("publish")
    an_upstream(instance, instance.parent / "remote.git")
    two_commits_by_hand(instance)

    assert run_coach("publish", "--dry-run").envelope["result"]["push"] == "pushed"


def test_a_dry_run_with_only_an_athlete_edit_says_a_real_run_would_push(instance: Path) -> None:
    (instance / "profile.md").write_text("# Athlete\n", encoding="utf-8")
    run_coach("publish")
    an_upstream(instance, instance.parent / "remote.git")
    with (instance / "coach.toml").open("a", encoding="utf-8") as toml:
        toml.write("\n")

    assert run_coach("publish", "--dry-run").envelope["result"]["push"] == "pushed"
    assert run_coach("publish").envelope["result"]["push"] == "pushed"


def test_a_dry_run_agrees_with_a_real_run_that_only_undoes_hand_edits(instance: Path) -> None:
    run_coach("publish")
    an_upstream(instance, instance.parent / "remote.git")
    (instance / "pages" / "week.md").write_text("mine\n", encoding="utf-8")
    (instance / "pages" / "notes.md").write_text("mine\n", encoding="utf-8")

    dry = run_coach("publish", "--dry-run").envelope["result"]
    real = run_coach("publish").envelope["result"]

    assert dry["written"] == real["written"] == ["pages/week.md"]
    assert dry["deleted"] == real["deleted"] == ["pages/notes.md"]
    assert real["commit"] is None
    assert (dry["push"], real["push"]) == ("up_to_date", "up_to_date")


def test_a_dry_run_that_would_delete_a_committed_file_says_a_real_run_would_push(
    instance: Path,
) -> None:
    run_coach("publish")
    (instance / "export" / "block.jsonl").write_text("", encoding="utf-8")
    commit_everything(instance, "a table no more")
    an_upstream(instance, instance.parent / "remote.git")

    assert run_coach("publish", "--dry-run").envelope["result"]["push"] == "pushed"
    assert run_coach("publish").envelope["result"]["push"] == "pushed"


@pytest.mark.parametrize(
    ("path", "content", "listed"),
    [("pages/.DS_Store", b"\x00\xff", "deleted"), ("pages/week.md", b"\xff\n", "written")],
)
def test_a_dry_run_reads_past_a_committed_file_that_is_not_text(
    instance: Path, path: str, content: bytes, listed: str
) -> None:
    run_coach("publish")
    (instance / path).write_bytes(content)
    commit_everything(instance, "not text")
    an_upstream(instance, instance.parent / "remote.git")

    dry = run_coach("publish", "--dry-run")
    real = run_coach("publish")

    assert dry.code == 0, dry.stdout
    assert dry.envelope["result"][listed] == real.envelope["result"][listed] == [path]
    assert dry.envelope["result"]["push"] == real.envelope["result"]["push"] == "pushed"
    assert real.envelope["result"]["commit"] is not None


def test_a_dry_run_sees_that_a_committed_page_differs_only_in_its_line_endings(
    instance: Path,
) -> None:
    run_coach("publish")
    week = instance / "pages" / "week.md"
    week.write_bytes(week.read_bytes().replace(b"\n", b"\r\n"))
    commit_everything(instance, "other line endings")
    an_upstream(instance, instance.parent / "remote.git")
    week.write_text("mine\n", encoding="utf-8")

    dry = run_coach("publish", "--dry-run").envelope["result"]
    real = run_coach("publish").envelope["result"]

    assert real["commit"] is not None
    assert (dry["push"], real["push"]) == ("pushed", "pushed")


def test_a_dry_run_with_no_remote_or_no_upstream_says_which(instance: Path) -> None:
    no_remote = run_coach("publish", "--dry-run").envelope["result"]["push"]
    a_bare_remote(instance, instance.parent / "remote.git")
    no_upstream = run_coach("publish", "--dry-run").envelope["result"]["push"]

    assert (no_remote, no_upstream) == ("no_remote", "no_upstream")
