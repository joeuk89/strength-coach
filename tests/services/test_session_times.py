"""Session estimates scaled by the athlete's logged times, and the sessions that keep running
over, through `program adopt`, `checkin open` and `status` (docs/spec/program.md, "Adopt";
docs/spec/week.md, "A session running over")."""

import datetime
from typing import Any

from support.check_in_cards import opened
from support.clock import FixedClock, at
from support.closed_weeks import a_check_in, a_planned_squat_week, closed_through, monday
from support.history import a_logged_workout, an_annotation
from support.kit_fixtures import kit_files
from support.plans import SQUAT_TEMPLATE, a_squat_program
from support.program_drafts import a_draft, a_line, a_session, toml
from support.programs import a_config

from coach.core.flag import Flag
from coach.services.program import AdoptResult, adopt, show_draft
from coach.store.connection import Connection

WEEKS = 8


def a_squat_line(sets: int = 15) -> dict[str, object]:
    """Fifteen sets at 220 s of rest are 65 minutes by the formula."""
    return a_line(
        "bb_back_squat",
        sets=[{"count": sets, "reps": [6, 8], "rpe": 8}],
        rest_s=220,
        start_load=100,
    )


def lower(sets: int = 15, minutes: int = 75) -> dict[str, object]:
    return a_session("lower", a_squat_line(sets), minutes=minutes)


def trained(
    conn: Connection, week: int, minutes: int | None, *, sets: int = 15, id_: str | None = None
) -> None:
    logged = (SQUAT_TEMPLATE, ((54.4, 8, 8.0),) * sets)
    a_logged_workout(conn, id_ or f"h-{week}", monday(week), logged, minutes=minutes)


def a_program_trained(
    *minutes: int | None, sets: int = 15, closed: int | None = None
) -> Connection:
    """`lower` planned every Monday and trained in as many minutes as given."""
    conn = a_squat_program(lower())
    for week, took in enumerate(minutes):
        a_planned_squat_week(conn, monday(week))
        trained(conn, week, took, sets=sets)
    closed_through(conn, len(minutes) if closed is None else closed)
    return conn


def adopting(
    conn: Connection,
    data: bytes,
    *,
    on: datetime.date = datetime.date(2026, 12, 28),
    dry_run: bool = True,
) -> AdoptResult:
    return adopt(
        conn,
        data,
        file="v2.toml",
        config=a_config(),
        kits=(kit_files(),),
        clock=FixedClock(at(on)),
        dry_run=dry_run,
    )


def amended(session: dict[str, object], **fields: Any) -> bytes:
    return toml(a_draft(session, kind="amend", because="time", **fields))


def over_minutes(result: AdoptResult) -> list[Flag]:
    return [flag for flag in result.warnings if flag.code == "session_over_minutes"]


def test_eight_sessions_at_1_8_times_the_formula_turn_65_minutes_into_117() -> None:
    conn = a_program_trained(*[117] * WEEKS)

    result = adopting(conn, amended(lower(), name="Next"))

    assert list(result.sessions) == [
        {
            "id": "lower",
            "minutes": 75,
            "estimate": 117,
            "unadjusted_estimate": 65,
            "ratio": 1.8,
            "ratio_sessions": 8,
            "calibrated": True,
        }
    ]
    [flag] = over_minutes(result)
    assert flag.params == {
        "estimate": 117,
        "unadjusted_estimate": 65,
        "ratio": 1.8,
        "set_times": {"bb_back_squat": [[15, 40, 220]]},
        "minutes": 75,
    }
    assert flag.message == (
        "lower takes about 117 minutes against 75 "
        "(65 by its sets and rests, times 1.8 from the last 8 sessions logged)"
    )


def test_a_session_cut_short_is_compared_with_the_sets_it_logged() -> None:
    conn = a_program_trained(*[52] * 3, sets=6)

    [row] = adopting(conn, amended(lower(), name="Next")).sessions

    assert (row["ratio"], row["estimate"]) == (2.0, 130)


def test_two_sessions_leave_the_estimate_as_the_formula_has_it() -> None:
    conn = a_program_trained(117, 117)

    [row] = adopting(conn, amended(lower(), name="Next")).sessions

    assert (row["estimate"], row["ratio"]) == (65, 1.0)
    assert (row["ratio_sessions"], row["calibrated"]) == (2, False)


def test_logged_warm_ups_and_discounted_sets_count_as_time_spent() -> None:
    conn = a_squat_program(lower())
    for week in range(3):
        a_planned_squat_week(conn, monday(week))
        trained(conn, week, 40, sets=8)
        a_logged_workout(
            conn,
            f"h-warm-{week}",
            monday(week),
            (SQUAT_TEMPLATE, ((20.0, 5, None),) * 2),
            set_type="warm_up",
            minutes=12,
        )
        an_annotation(
            conn, f"a-{week + 1:04d}", "discount", f"workout:h-{week}/bb_back_squat", position=0
        )
        an_annotation(
            conn,
            f"a-{week + 11:04d}",
            "match",
            f"workout:h-warm-{week}",
            planned_session=f"planned_session:{monday(week)}/lower",
        )
    closed_through(conn, 3)

    [row] = adopting(conn, amended(lower(), name="Next")).sessions

    assert row["ratio"] == 1.2


def test_a_logged_set_takes_the_rest_of_the_version_in_force_that_day() -> None:
    """The amend halves the rest after three weeks; each earlier set keeps its 220 s."""
    conn = a_program_trained(*[130] * 3)
    quick = a_line(
        "bb_back_squat",
        sets=[{"count": 15, "reps": [6, 8], "rpe": 8}],
        rest_s=110,
        start_load=100,
    )
    adopting(
        conn,
        amended(a_session("lower", quick, minutes=75)),
        on=datetime.date(2026, 11, 22),
        dry_run=False,
    )

    [row] = adopting(conn, amended(a_session("lower", quick, minutes=80))).sessions

    assert row["ratio"] == 2.0


def test_near_empty_unmatched_and_untimed_workouts_are_left_out() -> None:
    conn = a_program_trained(117, 117, 117, None, closed=5)
    a_planned_squat_week(conn, monday(4))
    trained(conn, 4, 90, sets=1)
    a_logged_workout(
        conn, "h-extra", "2026-11-05", (SQUAT_TEMPLATE, ((54.4, 8, 8.0),)), minutes=300
    )

    [row] = adopting(conn, amended(lower(), name="Next")).sessions

    assert (row["ratio"], row["ratio_sessions"]) == (1.8, 3)


def test_an_acknowledged_warning_outlasts_a_new_workout_and_returns_when_a_set_is_added() -> None:
    conn = a_program_trained(117, 117, 130, 130)
    [raised] = over_minutes(adopting(conn, amended(lower(), name="Next")))
    left: dict[str, Any] = {
        "flag": raised.key,
        "params_hash": raised.params_hash,
        "because": "athlete_request",
        "text": "They would rather stay late.",
    }
    adopting(conn, amended(lower(), name="Next", acknowledge=[left]), dry_run=False)

    a_planned_squat_week(conn, monday(4))
    trained(conn, 4, 200)
    a_check_in(conn, monday(4), sunday(4).isoformat())
    shown = show_draft(
        conn,
        config=a_config(),
        kits=(kit_files(),),
        clock=FixedClock(at(datetime.date(2026, 12, 28))),
    ).text

    [kept] = over_minutes(adopting(conn, (shown + "\n# again\n").encode()))
    [asked] = over_minutes(adopting(conn, amended(lower(16), name="Next", acknowledge=[left])))

    assert (raised.params["ratio"], kept.params["ratio"]) == (1.9, 2.0)
    assert kept.params["estimate"] != raised.params["estimate"]
    assert kept.left is not None
    assert asked.left is None


def test_a_rest_moved_between_lines_asks_again_though_the_total_stands() -> None:
    def rested(squat: int, bench: int) -> bytes:
        sets = [{"count": 5, "reps": [6, 8], "rpe": 8}]
        lines = (
            a_line("bb_back_squat", sets=sets, rest_s=squat, start_load=100),
            a_line("bb_bench_press", sets=sets, rest_s=bench),
        )
        return toml(a_draft(a_session("lower", *lines, minutes=10)))

    conn = a_squat_program(lower())
    [before] = over_minutes(adopting(conn, rested(180, 120)))
    [moved] = over_minutes(adopting(conn, rested(120, 180)))

    assert before.params["estimate"] == moved.params["estimate"]
    assert before.params_hash != moved.params_hash


def running_over(flags: tuple[Flag, ...]) -> list[dict[str, object]]:
    return [dict(flag.params) for flag in flags if flag.code == "session_runs_over"]


def sunday(week: int) -> datetime.date:
    return datetime.date.fromisoformat(monday(week)) + datetime.timedelta(days=6)


def test_checkin_open_reports_a_session_over_its_minutes_in_three_of_its_last_four() -> None:
    conn = a_program_trained(118, 70, 112, 90, closed=3)

    assert running_over(opened(conn, sunday(3)).warnings) == [
        {
            "minutes": 75,
            "logged": [
                {"date": monday(0), "minutes": 118},
                {"date": monday(1), "minutes": 70},
                {"date": monday(2), "minutes": 112},
                {"date": monday(3), "minutes": 90},
            ],
        }
    ]


def test_checkin_open_is_quiet_when_two_of_the_last_four_ran_over() -> None:
    conn = a_program_trained(118, 70, 70, 90, closed=3)

    assert running_over(opened(conn, sunday(3)).warnings) == []


def test_an_amend_that_changes_the_sessions_lines_clears_the_report() -> None:
    conn = a_program_trained(118, 118, 118, 118, closed=3)
    assert len(running_over(opened(conn, sunday(3)).warnings)) == 1

    adopting(conn, amended(lower(10)), on=sunday(3), dry_run=False)

    assert running_over(opened(conn, sunday(3)).warnings) == []


def test_an_amend_that_leaves_the_session_alone_keeps_the_report() -> None:
    conn = a_program_trained(118, 118, 118, 118, closed=3)

    adopting(conn, amended(lower(), name="Next"), on=sunday(3), dry_run=False)

    assert len(running_over(opened(conn, sunday(3)).warnings)) == 1
