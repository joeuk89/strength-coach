"""How long the athlete's sessions take against the formula, and which keep running over
(docs/spec/program.md, "Adopt"; docs/spec/week.md, "A session running over")."""

import datetime
from collections.abc import Sequence
from typing import Any

import pytest

from coach.core.closed_week.against import TargetSet
from coach.core.closed_week.match import WeekWorkout
from coach.core.closed_week.sessions import PlannedWork, SessionOutcome, session_outcome
from coach.core.exposure import Exposure, ExposureSet
from coach.core.prescription import PlannedSession
from coach.core.program.estimate import SessionRatio
from coach.core.program.form import (
    ExerciseLadder,
    Line,
    ProgramForm,
    Rung,
    Schedule,
    SchemeRef,
    Session,
    SetGroup,
)
from coach.core.session_times import (
    AdoptedForm,
    LoggedSession,
    TimedSet,
    calibrates,
    session_ratio,
    sessions_run_over,
)

MONDAY = datetime.date(2026, 11, 2)
HOLD = SchemeRef("hold")
SQUAT = Line("bb_back_squat", (SetGroup(4),), 180, HOLD)
CALF = Line("calf_raise", (SetGroup(3),), 60, HOLD)


def a_logged(
    n: int, minutes: int, *sets: TimedSet, lines: tuple[Line, ...] = (SQUAT, CALF)
) -> LoggedSession:
    """`sets` default to ten squat sets: 2200 s by the formula."""
    logged = sets or (TimedSet("bb_back_squat"),) * 10
    return LoggedSession(MONDAY + datetime.timedelta(weeks=n), minutes, lines, logged)


def ratio(*logged: LoggedSession) -> float:
    return round(float(session_ratio(logged).value), 3)


def test_the_ratio_is_logged_minutes_over_the_formula_on_the_sets_logged() -> None:
    assert ratio(*(a_logged(n, 55) for n in range(3))) == 1.5


def test_a_session_with_skipped_exercises_is_compared_with_the_sets_it_logged() -> None:
    squats_only = (TimedSet("bb_back_squat"),) * 3

    assert ratio(*(a_logged(n, 22, *squats_only) for n in range(3))) == 2.0


def test_a_logged_set_takes_its_own_duration() -> None:
    carries = (TimedSet("calf_raise", duration_s=90),) * 4

    assert ratio(*(a_logged(n, 20, *carries) for n in range(3))) == 2.0


@pytest.mark.parametrize("exercise", ["db_curl", None])
def test_an_exercise_with_no_line_takes_the_mean_rest_of_the_sessions_lines(
    exercise: str | None,
) -> None:
    curls = (TimedSet(exercise),) * 3

    assert ratio(*(a_logged(n, 16, *curls) for n in range(3))) == 2.0


def test_a_later_rungs_exercise_takes_its_lines_rest() -> None:
    rungs = (Rung("push_up", (SetGroup(3),)), Rung("ring_push_up", (SetGroup(3),)))
    ladder = SchemeRef("exercise_ladder", ladder=ExerciseLadder(rungs))
    push_up = Line("push_up", (SetGroup(3),), 80, ladder)
    rings = (TimedSet("ring_push_up"),) * 3

    logged = [a_logged(n, 12, *rings, lines=(push_up, SQUAT)) for n in range(3)]

    assert ratio(*logged) == 2.0


def test_two_sessions_leave_the_ratio_at_one_and_not_calibrated() -> None:
    found = session_ratio([a_logged(0, 110), a_logged(1, 110)])

    assert (found, found.calibrated) == (SessionRatio(sessions=2), False)


def test_three_sessions_calibrate() -> None:
    found = session_ratio([a_logged(n, 110) for n in range(3)])

    assert (found.value, found.sessions, found.calibrated) == (3, 3, True)


def test_sessions_faster_than_the_formula_never_take_the_ratio_below_one() -> None:
    found = session_ratio([a_logged(n, 20) for n in range(4)])

    assert (found.value, found.sessions, found.calibrated) == (1, 4, True)


def test_one_workout_left_running_for_five_hours_barely_moves_the_ratio() -> None:
    usual = [a_logged(n, 66 + n) for n in range(7)]

    assert ratio(*usual, a_logged(7, 300)) == 1.895
    assert ratio(*usual) == 1.882


def test_only_the_newest_eight_sessions_count() -> None:
    old = [a_logged(n, 110) for n in range(8)]
    new = [a_logged(n, 55) for n in range(8, 16)]

    found = session_ratio([*new, *old])

    assert (float(found.value), found.sessions) == (1.5, 8)


def test_a_session_that_logged_no_set_or_has_no_lines_is_no_evidence() -> None:
    minutes_only = LoggedSession(MONDAY, 60, (SQUAT,), ())
    no_lines = LoggedSession(MONDAY, 60, (), (TimedSet("bb_back_squat"),))

    assert session_ratio([minutes_only, no_lines]).sessions == 0


def an_outcome(
    *minutes: int | None,
    n: int = 0,
    session_id: str = "lower",
    kind: str = "lifting",
    logged: int = 4,
    **facts: Any,
) -> SessionOutcome:
    """`session_id` planned on the Monday of week `n`, four squat sets prescribed and `logged` of
    them logged, one workout per given minutes."""
    day = MONDAY + datetime.timedelta(weeks=n)
    planned = PlannedSession(session_id, day, "home", kind, (SQUAT,))
    work = PlannedWork(planned, {"bb_back_squat": (TargetSet(8, 8),) * 4})
    sets = tuple(ExposureSet(i, "working", None, 8, 8) for i in range(logged))
    workouts = [
        WeekWorkout(
            f"h-{n}-{i}",
            day,
            (Exposure(f"h-{n}-{i}", "bb_back_squat", day, sets),),
            minutes=took,
        )
        for i, took in enumerate(minutes)
    ]
    return session_outcome(work, workouts=workouts, **facts)


def test_a_trained_lifting_session_with_minutes_on_every_workout_calibrates() -> None:
    assert calibrates(an_outcome(60))
    assert calibrates(an_outcome(40, 30))


@pytest.mark.parametrize("kind", ["coach_led", "conditioning", "practice", "rehab"])
def test_no_other_session_kind_calibrates(kind: str) -> None:
    assert not calibrates(an_outcome(60, kind=kind))


def test_an_untrained_near_empty_or_part_timed_session_does_not_calibrate() -> None:
    assert not calibrates(an_outcome())
    assert not calibrates(an_outcome(trained_unlogged=True))
    assert not calibrates(an_outcome(60, miss_tagged=True))
    assert not calibrates(an_outcome(60, logged=1))
    assert not calibrates(an_outcome(60, None))


def a_form(*lines: Line, minutes: int | None = 75, session_id: str = "lower") -> ProgramForm:
    session = Session(session_id, "Lower", "lifting", "core", minutes=minutes, lines=lines)
    schedule = Schedule(("A",), {"A": {"mon": (session_id,)}})
    return ProgramForm("P", "amend", "why", "hypertrophy", "home", schedule, (session,))


ADOPTED = datetime.date(2026, 10, 30)
FIRST = AdoptedForm(ADOPTED, a_form(SQUAT))


def over(
    outcomes: Sequence[SessionOutcome], *versions: AdoptedForm
) -> list[tuple[str, dict[str, object]]]:
    flags = sessions_run_over(versions or (FIRST,), outcomes)
    return [(flag.key, dict(flag.params)) for flag in flags]


def weeks(*minutes: int | None) -> list[SessionOutcome]:
    return [an_outcome(took, n=n) for n, took in enumerate(minutes)]


def test_three_of_the_last_four_over_the_limit_are_reported_with_their_dates() -> None:
    assert over(weeks(60, 118, 70, 112, 90)) == [
        (
            "session_runs_over@session:lower",
            {
                "minutes": 75,
                "logged": [
                    {"date": "2026-11-09", "minutes": 118},
                    {"date": "2026-11-16", "minutes": 70},
                    {"date": "2026-11-23", "minutes": 112},
                    {"date": "2026-11-30", "minutes": 90},
                ],
            },
        )
    ]


def test_the_message_gives_the_limit_and_the_logged_times() -> None:
    [flag] = sessions_run_over((FIRST,), weeks(118, 112, 90))

    assert flag.message == (
        "lower ran over its 75 minutes in 3 of its last 3 trained occurrences: "
        "118 on 2026-11-02, 112 on 2026-11-09, 90 on 2026-11-16"
    )


def test_two_of_the_last_four_over_the_limit_are_not_reported() -> None:
    assert over(weeks(118, 118, 60, 60, 118, 118)) == []
    assert over(weeks(118, 118)) == []


def test_a_session_that_takes_exactly_its_minutes_is_not_over() -> None:
    assert over(weeks(75, 75, 75, 75)) == []


def test_a_split_session_sums_its_workouts() -> None:
    assert len(over([an_outcome(40, 40, n=n) for n in range(3)])) == 1


def test_an_untrained_week_is_no_occurrence_and_an_untimed_one_is_not_over() -> None:
    missed = an_outcome(n=3)

    assert len(over([*weeks(118, 118, 118), missed])) == 1
    assert over(weeks(118, 118, None, 60)) == []


def test_a_session_with_no_minutes_or_gone_from_the_program_is_not_reported() -> None:
    assert over(weeks(118, 118, 118), AdoptedForm(ADOPTED, a_form(SQUAT, minutes=None))) == []
    assert over(weeks(118, 118, 118), AdoptedForm(ADOPTED, a_form(SQUAT, session_id="b"))) == []


@pytest.mark.parametrize("changed", [a_form(SQUAT, CALF), a_form(SQUAT, minutes=80)])
def test_changing_the_sessions_lines_or_minutes_starts_the_count_again(
    changed: ProgramForm,
) -> None:
    amended = AdoptedForm(datetime.date(2026, 11, 16), changed)

    assert over(weeks(118, 118, 118, 118, 118), amended, FIRST) == []
    assert len(over(weeks(118, 118, 118, 118, 118, 118), amended, FIRST)) == 1


def test_a_version_that_leaves_the_session_alone_does_not_start_the_count_again() -> None:
    same = AdoptedForm(datetime.date(2026, 11, 16), a_form(SQUAT))

    assert len(over(weeks(118, 118, 118), same, FIRST)) == 1
