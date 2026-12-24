"""The date a milestone counts from (goals.md, "Milestone"), through `goal adopt` and `progress`
together. The athlete once did three strict pull-ups, on 30 January, and adopts Goals from 30
October."""

import datetime
from collections.abc import Mapping
from typing import cast

import pytest
from support.clock import FixedClock, at
from support.history import a_logged_workout
from support.ledger import a_store
from support.programs import a_goal

from coach.core.goal import Milestone, Target
from coach.core.progress import MilestoneRead, NotComputable, Progress
from coach.core.progress_facts import progress_facts
from coach.services.goal_adopt import GoalAdoptResult, goal_adopt
from coach.services.progress import progress
from coach.store import exercises
from coach.store.catalogue import seed_catalogue
from coach.store.connection import Connection

PULL_UP = "1B2B1E7C"
JANUARY = datetime.date(2026, 1, 30)
ADOPTION = datetime.date(2026, 10, 30)
ONE_REP = 'kind = "load_x_reps", load = 0, reps = 1'
FIVE_REPS = 'kind = "load_x_reps", load = 0, reps = 5'


def a_goal_draft(*targets: str, why: str = "strict pull-ups", counts_from: str = "") -> str:
    dated = f"counts_from = {counts_from}\n" if counts_from else ""
    milestones = "".join(
        f'\n[[milestones]]\nexercise = "pull_up"\ntarget = {{ {target} }}\n{dated}'
        for target in targets
    )
    return f'kind = "strength"\nbecause = "a nearer marker"\nwhy = "{why}"\n{milestones}'


def pull_ups(conn: Connection, on: datetime.date, reps: int) -> None:
    a_logged_workout(conn, f"h-{on}", on.isoformat(), (PULL_UP, ((None, reps, 8),)))


def adopt(
    conn: Connection, draft: str, on: datetime.date = ADOPTION, *, dry_run: bool = False
) -> GoalAdoptResult:
    return goal_adopt(
        conn, draft.encode(), file="g.toml", clock=FixedClock(at(on)), units="kg", dry_run=dry_run
    )


def report(conn: Connection, on: datetime.date) -> Progress:
    return progress(conn, on=on, units="kg", bodyweight_units="kg", zone=datetime.UTC)


def milestones(conn: Connection, on: datetime.date = ADOPTION) -> tuple[MilestoneRead, ...]:
    return report(conn, on).milestones


def level_facts(conn: Connection, on: datetime.date) -> tuple[object, object]:
    [row] = cast(list[Mapping[str, object]], progress_facts(report(conn, on))["milestones"])
    return row["best"], row["current"]


def a_day(days: int) -> datetime.date:
    return ADOPTION + datetime.timedelta(days=days)


@pytest.fixture
def conn() -> Connection:
    store = a_store()
    with store:
        seed_catalogue(store)
    pull_ups(store, JANUARY, 3)
    return store


def test_a_milestone_adopted_today_is_not_reached_by_old_history_and_the_dry_run_warns(
    conn: Connection,
) -> None:
    [warning] = adopt(conn, a_goal_draft(ONE_REP), dry_run=True).warnings

    adopt(conn, a_goal_draft(ONE_REP))
    [read] = milestones(conn)

    assert warning.key == "milestone_already_met@exercise:pull_up"
    assert warning.params == {
        "target": {"kind": "load_x_reps", "load": 0.0, "reps": 1},
        "first_met": "2026-01-30",
        "counts_from": "2026-10-30",
        "reached": None,
    }
    assert warning.message == (
        "pull_up already met this milestone (0 × 1) on 2026-01-30. It counts from 2026-10-30, so "
        "that does not count and the milestone is not reached"
    )
    assert (read.reached, read.to_go) == (None, None)
    assert read.reason == NotComputable("no_history", "no working set logged since 2026-10-30")


def test_one_rep_logged_after_adoption_reaches_the_milestone_on_that_day(conn: Connection) -> None:
    adopt(conn, a_goal_draft(ONE_REP))
    pull_ups(conn, a_day(3), 1)

    [read] = milestones(conn, a_day(4))

    assert read.reached == a_day(3)


def test_reps_to_go_are_read_from_the_sets_since_the_date(conn: Connection) -> None:
    adopt(conn, a_goal_draft(FIVE_REPS))
    pull_ups(conn, a_day(0), 1)

    [read] = milestones(conn, a_day(1))

    assert read.to_go == {"reps": 4}


def test_an_earlier_date_in_the_draft_lets_an_old_set_reach_it(conn: Connection) -> None:
    result = adopt(conn, a_goal_draft(ONE_REP, counts_from="2026-01-30"))

    [read] = milestones(conn)
    [warning] = result.warnings

    assert read.reached == JANUARY
    assert warning.params["reached"] == "2026-01-30"
    assert warning.message == (
        "pull_up already met this milestone (0 × 1) on 2026-01-30. It counts from 2026-01-30, so "
        "that counts and the milestone reads as reached that day"
    )


def test_the_warning_names_a_later_set_that_does_count(conn: Connection) -> None:
    pull_ups(conn, datetime.date(2026, 6, 1), 2)

    [warning] = adopt(conn, a_goal_draft(ONE_REP, counts_from="2026-05-01")).warnings

    assert (warning.params["first_met"], warning.params["reached"]) == ("2026-01-30", "2026-06-01")
    assert warning.message.endswith(
        "that does not count, but the milestone reads as reached on 2026-06-01"
    )


def test_a_milestone_history_does_not_meet_adopts_without_a_warning(conn: Connection) -> None:
    assert adopt(conn, a_goal_draft(FIVE_REPS)).warnings == ()


def test_revising_the_why_leaves_a_reached_milestone_reached_on_the_same_date(
    conn: Connection,
) -> None:
    adopt(conn, a_goal_draft(ONE_REP))
    pull_ups(conn, a_day(3), 1)

    revised = adopt(conn, a_goal_draft(ONE_REP, why="strict pull-ups for the beach"), a_day(30))
    [read] = milestones(conn, a_day(30))

    assert read.reached == a_day(3)
    assert read.milestone.counts_from == ADOPTION
    assert revised.warnings == ()
    assert revised.diff is not None
    assert set(revised.diff) == {"why"}


def test_changing_the_target_gives_the_milestone_a_new_date(conn: Connection) -> None:
    adopt(conn, a_goal_draft(ONE_REP))
    pull_ups(conn, a_day(3), 2)
    two_reps = ONE_REP.replace("reps = 1", "reps = 2")

    [warning] = adopt(conn, a_goal_draft(ONE_REP, two_reps), a_day(30)).warnings
    [kept, new] = milestones(conn, a_day(30))

    assert (kept.milestone.counts_from, kept.reached) == (ADOPTION, a_day(3))
    assert (new.milestone.counts_from, new.reached) == (a_day(30), None)
    assert warning.params["first_met"] == "2026-01-30"


def test_a_draft_moves_the_date_of_a_milestone_it_restates(conn: Connection) -> None:
    adopt(conn, a_goal_draft(ONE_REP))

    moved = adopt(conn, a_goal_draft(ONE_REP, counts_from="2026-01-01"), a_day(30))
    [read] = milestones(conn, a_day(30))

    assert read.reached == JANUARY
    assert moved.diff == {
        "milestones": {
            "added": [],
            "removed": [],
            "counts_from": [
                {
                    "exercise": "pull_up",
                    "target": {"kind": "load_x_reps", "load": 0.0, "reps": 1},
                    "from": "2026-10-30",
                    "to": "2026-01-01",
                }
            ],
        }
    }


def test_a_milestone_stored_with_no_date_keeps_counting_all_history_when_restated(
    conn: Connection,
) -> None:
    one_rep = Milestone("pull_up", Target("load_x_reps", load=0.0, reps=1))
    a_goal(conn, "strength", (), why="strict pull-ups", milestones=(one_rep,))
    before = milestones(conn)

    adopt(conn, a_goal_draft(ONE_REP))

    assert before[0].reached == JANUARY
    assert milestones(conn) == before


def test_the_same_draft_again_later_gives_the_warnings_it_gave_at_adoption(
    conn: Connection,
) -> None:
    met = adopt(conn, a_goal_draft(ONE_REP, FIVE_REPS))
    pull_ups(conn, a_day(3), 5)

    again = adopt(conn, a_goal_draft(ONE_REP, FIVE_REPS), a_day(10))

    assert again.no_op
    assert again.warnings == met.warnings
    assert len(met.warnings) == 1


def test_progress_shows_the_current_level_only_when_it_is_below_the_best(conn: Connection) -> None:
    adopt(conn, a_goal_draft(FIVE_REPS))
    best = {"date": "2026-01-30", "load": None, "reps": 3, "load_mode": None}

    lapsed = level_facts(conn, a_day(0))
    pull_ups(conn, a_day(3), 1)
    below = level_facts(conn, a_day(4))
    pull_ups(conn, a_day(10), 3)
    level = level_facts(conn, a_day(11))

    assert lapsed == (best, "nothing logged in 42 days")
    assert below == (best, {"date": "2026-11-02", "load": None, "reps": 1, "load_mode": None})
    assert level == (best, None)


def test_an_assisted_set_reads_as_a_lower_level_than_an_unassisted_one(conn: Connection) -> None:
    adopt(conn, a_goal_draft(FIVE_REPS))
    with conn:
        exercises.update(conn, "pull_up", {"load_mode": "assisted"})
    a_logged_workout(conn, "h-assisted", "2026-11-02", (PULL_UP, ((20, 5, 8),)))

    best, current = level_facts(conn, a_day(4))

    assert best == {"date": "2026-01-30", "load": None, "reps": 3, "load_mode": None}
    assert current == {"date": "2026-11-02", "load": 20, "reps": 5, "load_mode": "assisted"}
