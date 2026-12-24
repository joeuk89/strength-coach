from collections.abc import Mapping, Sequence
from pathlib import Path

from coach.cli import export_dir as exported
from coach.cli import git, pages_dir
from coach.cli.declaration import (
    Argument,
    Declaration,
    Example,
    InInstance,
    InstanceCall,
    Json,
    Outcome,
)
from coach.cli.instance import open_instance_store
from coach.cli.kit import read_kit_files
from coach.core.errors import Setup
from coach.core.flag import Flag
from coach.core.push import PUSH_OUTCOMES, PushOutcome, remote_behind
from coach.render.pages import PAGES_DIR, README
from coach.services.publish import publish

PROFILE = "profile.md"
ATHLETE_FILES = ("coach.toml", PROFILE)
KIT = "kit"
WRITE_AUDIT = "hevy/writes.jsonl"
COMMITTED = (exported.EXPORT, PAGES_DIR, README, *ATHLETE_FILES, KIT, WRITE_AUDIT)
MESSAGE = "coach publish"


def run(call: InstanceCall) -> Outcome:
    root = call.instance.root
    profile = root / PROFILE
    with open_instance_store(call.instance) as conn:
        publication = publish(
            conn,
            engine_version=call.engine_version,
            config=call.instance.config,
            kits=read_kit_files(call.instance),
            profile=profile.read_text(encoding="utf-8") if profile.is_file() else None,
            zone=call.clock.zone,
        )
    export_dir = call.instance.export_path
    to_make = exported.changes(export_dir, publication.export.files)
    pages = pages_dir.changes(root, publication.pages)
    athlete_files = _athlete_files(root)
    summary: Json = {
        "written": [f"{exported.EXPORT}/{name}" for name in to_make.written] + list(pages.written),
        "deleted": [f"{exported.EXPORT}/{name}" for name in to_make.deleted] + list(pages.deleted),
        "athlete_files": athlete_files,
        "rows": dict(publication.export.rows),
    }
    if call.args.get("dry_run") is True:
        push = _dry_push(
            root,
            {
                **{f"{exported.EXPORT}/{n}": publication.export.files[n] for n in to_make.written},
                **{path: publication.pages[path] for path in pages.written},
            },
            deleted=(*(f"{exported.EXPORT}/{n}" for n in to_make.deleted), *pages.deleted),
        )
        return Outcome({"dry_run": True, "push": push, **summary})
    if not git.is_repo(root):
        raise Setup("git_failed", f"{root} is not a git repository; publish commits there")
    git.check_can_commit(root)
    exported.write(export_dir, publication.export.files, to_make)
    pages_dir.write(root, publication.pages, pages)
    paths = [path for path in COMMITTED if _has_files(root / path) or git.tracks(root, path)]
    commit = git.commit(root, paths, MESSAGE) if git.changed(root, paths) else None
    push, warnings = _push(root)
    return Outcome({"commit": commit, "push": push, **summary}, warnings)


def _push(root: Path) -> tuple[PushOutcome, tuple[Flag, ...]]:
    upstream = git.upstream(root)
    outcome = _push_due(root, upstream)
    if upstream is None or outcome != "pushed":
        return outcome, ()
    why = git.push(root, upstream)
    return (outcome, ()) if why is None else ("failed", (remote_behind(upstream.unpushed, why),))


def _dry_push(root: Path, written: Mapping[str, str], deleted: Sequence[str]) -> PushOutcome:
    if not git.is_repo(root):
        return "no_remote"
    upstream = git.upstream(root)
    committing = upstream is not None and _would_commit(root, written, deleted)
    return _push_due(root, upstream, committing=committing)


def _would_commit(root: Path, written: Mapping[str, str], deleted: Sequence[str]) -> bool:
    return (
        any(git.committed(root, path) != text.encode("utf-8") for path, text in written.items())
        or any(git.committed(root, path) is not None for path in deleted)
        or git.changed(root, COMMITTED, besides=(*written, *deleted))
    )


def _push_due(
    root: Path, upstream: git.Upstream | None, *, committing: bool = False
) -> PushOutcome:
    """What a push that works would report, `committing` when a commit is still to be made."""
    if upstream is None:
        return "no_upstream" if git.has_remote(root) else "no_remote"
    return "pushed" if committing or upstream.unpushed else "up_to_date"


def _has_files(path: Path) -> bool:
    return path.is_file() or (path.is_dir() and any(p.is_file() for p in path.rglob("*")))


def _athlete_files(root: Path) -> list[str]:
    found = [name for name in ATHLETE_FILES if (root / name).is_file()]
    kit = root / KIT
    if kit.is_dir():
        found.extend(p.relative_to(root).as_posix() for p in kit.rglob("*") if p.is_file())
    return sorted(found)


DECLARATION = Declaration(
    name="publish",
    summary="Write export/, pages/ and README.md from the store and commit them with "
    "coach.toml, profile.md, kit/ and the Hevy write audit in one commit, then push the branch to "
    "its upstream; nothing changed means no commit, and a push that fails is a warning.",
    writes="git",
    arguments=(
        Argument(
            "--dry-run",
            "list the export files and pages publish would write and delete, the files it would "
            "commit, the export rows per table and whether it would push; write, commit and push "
            "nothing",
            takes_value=False,
        ),
    ),
    output={
        "type": "object",
        "properties": {
            "commit": {"type": ["string", "null"]},
            "push": {
                "enum": list(PUSH_OUTCOMES),
                "description": "on a dry run `pushed` means a real run would push",
            },
            "dry_run": {"type": "boolean"},
            "written": {"type": "array", "items": {"type": "string"}},
            "deleted": {"type": "array", "items": {"type": "string"}},
            "athlete_files": {"type": "array", "items": {"type": "string"}},
            "rows": {"type": "object", "additionalProperties": {"type": "integer"}},
        },
        "required": ["push", "written", "deleted", "athlete_files", "rows"],
    },
    run=InInstance(run),
    examples=(
        Example(("publish", "--dry-run"), "The files publish would write and commit."),
        Example(("publish",), "Write the export and the pages, commit them and push."),
    ),
)
