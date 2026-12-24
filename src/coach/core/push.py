from typing import Literal, get_args

from coach.core.flag import Flag, Scope, raise_flag

type PushOutcome = Literal["pushed", "up_to_date", "no_remote", "no_upstream", "failed"]
PUSH_OUTCOMES: tuple[PushOutcome, ...] = get_args(PushOutcome.__value__)


def remote_behind(unpushed: int, why: str | None = None) -> Flag:
    """`why` is the reason a push just failed, None where no push was tried."""
    commits = "1 commit" if unpushed == 1 else f"{unpushed} commits"
    reason = f"the push failed: {why}" if why else "`coach publish` pushes what is missing"
    return raise_flag(
        "remote_behind",
        Scope("instance"),
        {"unpushed": unpushed, "why": why},
        f"the records are saved here, but the remote is behind by {commits}; {reason}",
    )
