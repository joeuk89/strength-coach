"""A line's `weeks` in the planned week and its days off (docs/spec/program.md, "Line weeks";
docs/spec/prescription.md, "The anchor exposure")."""

import datetime
from dataclasses import replace

import pytest
from support.exposures import an_exposure
from support.prescribe import (
    DELOAD,
    EXERCISES,
    HOME_RACKS,
    a_line,
    working,
)

from coach.core.errors import Invalid
from coach.core.exposure import Exposure
from coach.core.load import Load
from coach.core.planned_week import choose_sessions, planned_sessions
from coach.core.prescribe import prescribe
from coach.core.prescription import (
    LinePrescription,
    PlannedSession,
    PlanOverride,
    PrescribeRequest,
    ProgramVersion,
    RungNaming,
)
from coach.core.program.form import Line, ProgramForm, Schedule, SchemeRef, Session

ROTATION = ("A", "B", "C", "D", "E", "F")
MONDAY = datetime.date(2026, 11, 2)
SQUAT = a_line()
BENCH = replace(a_line("bb_bench_press", working(3, (6, 8)), start_load=100), weeks=("F",))


def a_form(
    *lines: Line, extra: tuple[Session, ...] = (), days: dict[str, str] | None = None
) -> ProgramForm:
    """`full` on Monday of six rotation weeks, with each extra session on its weekday of `days`."""
    week: dict[str, tuple[str, ...]] = {"mon": ("full",)}
    for id_, day in (days or {}).items():
        week[day] = (*week.get(day, ()), id_)
    return ProgramForm(
        name="Test",
        kind="redesign",
        because="first program",
        emphasis="hypertrophy",
        location="home",
        schedule=Schedule(ROTATION, dict.fromkeys(ROTATION, week)),
        sessions=(Session("full", "Full", "lifting", "core", lines=lines), *extra),
        deload=DELOAD,
    )


def the_week(form: ProgramForm, week: str, *overrides: PlanOverride) -> tuple[PlannedSession, ...]:
    return choose_sessions(
        planned_sessions(form, position=week, monday=MONDAY),
        overrides,
        form=form,
        position=week,
        monday=MONDAY,
    )


def exercises(sessions: tuple[PlannedSession, ...]) -> list[list[str]]:
    return [[line.exercise for line in session.lines] for session in sessions]


def weeks_ago(*counts: int, exercise: str, session: str = "full") -> tuple[Exposure, ...]:
    return tuple(
        an_exposure(
            (MONDAY - datetime.timedelta(weeks=n)).isoformat(),
            *[(100, 7, 8)] * 3,
            exercise_id=exercise,
            session_id=session,
            workout_id=f"w-{exercise}-{n}",
        )
        for n in counts
    )


def prescribed(
    form: ProgramForm, *exposures: Exposure, session: str = "full", exercise: str, week: str = "F"
) -> LinePrescription:
    [planned] = [s for s in the_week(form, week) if s.session_id == session]
    request = PrescribeRequest(
        version=ProgramVersion(form, EXERCISES),
        exposures=exposures,
        racks={"home": HOME_RACKS},
        planned=planned,
        rung_naming=RungNaming("lb", {}),
    )
    [line] = [found for found in prescribe(request).lines if found.exercise_id == exercise]
    return line


def cuts(line: LinePrescription) -> list[str]:
    return [step.cause for step in line.steps if step.step == "cut"]


def test_a_line_is_planned_only_in_the_weeks_it_names() -> None:
    form = a_form(BENCH, SQUAT)

    assert exercises(the_week(form, "E")) == [["bb_back_squat"]]
    assert exercises(the_week(form, "F")) == [["bb_bench_press", "bb_back_squat"]]


def test_an_override_on_a_line_off_this_week_is_refused_naming_its_weeks() -> None:
    hold = PlanOverride("hold", session_id="full", exercise_id="bb_bench_press")

    with pytest.raises(Invalid) as refused:
        the_week(a_form(BENCH, SQUAT), "E", hold)

    assert refused.value.code == "state_conflict"
    assert refused.value.message == (
        "the hold override names bb_bench_press, which is off in rotation week E: full runs it in F"
    )


def test_an_added_session_plans_the_lines_of_the_plans_week() -> None:
    form = a_form(BENCH, SQUAT)
    added = PlanOverride("add_session", session_id="full", date=MONDAY + datetime.timedelta(2))

    assert exercises(the_week(form, "E", added)) == [["bb_back_squat"], ["bb_back_squat"]]


def test_an_added_session_with_no_line_this_week_is_refused() -> None:
    arms = Session("arms", "Arms", "lifting", "optional", lines=(BENCH,))
    added = PlanOverride("add_session", session_id="arms", date=MONDAY)

    with pytest.raises(Invalid, match="arms, which runs no line in rotation week E"):
        the_week(a_form(SQUAT, extra=(arms,)), "E", added)


def test_a_line_run_every_sixth_week_takes_no_cut_for_the_gap_its_schedule_leaves() -> None:
    squats = weeks_ago(1, 2, 3, 4, 5, 6, exercise="bb_back_squat")
    first_gap = weeks_ago(6, exercise="bb_bench_press")
    later_gap = weeks_ago(6, 12, 18, exercise="bb_bench_press")

    for bench in (first_gap, later_gap):
        line = prescribed(a_form(BENCH, SQUAT), *squats, *bench, exercise="bb_bench_press")
        assert cuts(line) == []


def test_a_finished_assistance_ladder_run_every_sixth_week_raises_ladder_top() -> None:
    pull_up = replace(
        a_line("assisted_pull_up", working(3, 5), scheme="assistance_ladder", rungs=(20, 10)),
        weeks=("F",),
    )
    last_rung = an_exposure(
        "2026-09-21",
        *[(10, 5, 8)] * 3,
        exercise_id="assisted_pull_up",
        mode="assisted",
        session_id="full",
    )

    line = prescribed(
        a_form(pull_up, SQUAT),
        *weeks_ago(1, 2, 3, 4, 5, 6, exercise="bb_back_squat"),
        last_rung,
        exercise="assisted_pull_up",
    )

    assert [flag.code for flag in line.flags] == ["ladder_top"]
    assert (cuts(line), line.groups[0].load) == ([], Load(10, "assisted"))


def test_the_same_gap_on_a_line_with_no_weeks_still_cuts() -> None:
    squats = weeks_ago(1, 2, 3, 4, 5, 6, exercise="bb_back_squat")
    every_week = replace(BENCH, weeks=None)

    line = prescribed(
        a_form(every_week, SQUAT),
        *squats,
        *weeks_ago(6, 7, exercise="bb_bench_press"),
        exercise="bb_bench_press",
    )

    assert cuts(line)[0] == "return 22–42, 35 days off"


def test_a_real_layoff_cuts_a_line_run_every_sixth_week() -> None:
    form = a_form(BENCH, SQUAT)

    line = prescribed(
        form,
        *weeks_ago(4, 5, 6, exercise="bb_back_squat"),
        *weeks_ago(6, exercise="bb_bench_press"),
        exercise="bb_bench_press",
    )

    assert cuts(line)[0] == "return 22–42, 28 days off"


def test_a_line_that_missed_its_own_week_is_cut_by_the_days_past_its_scheduled_gap() -> None:
    line = prescribed(
        a_form(BENCH, SQUAT),
        *weeks_ago(1, 2, exercise="bb_back_squat"),
        *weeks_ago(12, exercise="bb_bench_press"),
        exercise="bb_bench_press",
    )

    assert cuts(line)[0] == "return 22–42, 42 days off"


def test_the_longest_gap_counts_when_the_scheduled_weeks_are_uneven() -> None:
    """Weeks A and B are 7 days apart, then 35: B a week after a missed A is 42 days on."""
    uneven = replace(BENCH, weeks=("A", "B"))

    line = prescribed(
        a_form(uneven, SQUAT),
        *weeks_ago(1, 2, exercise="bb_back_squat"),
        *weeks_ago(6, exercise="bb_bench_press"),
        exercise="bb_bench_press",
        week="B",
    )

    assert cuts(line) == []


def test_a_lift_another_session_schedules_every_week_is_still_cut_when_it_was_not_trained() -> None:
    push = Session(
        "push", "Push", "lifting", "core", lines=(replace(BENCH, weeks=("A", "B", "C", "D", "E")),)
    )
    form = a_form(BENCH, SQUAT, extra=(push,), days={"push": "thu"})

    line = prescribed(
        form,
        *weeks_ago(1, 2, exercise="bb_back_squat"),
        *weeks_ago(5, exercise="bb_bench_press", session="push"),
        exercise="bb_bench_press",
    )

    assert cuts(line)[0] == "return 22–42, 25 days off"


def test_a_line_swapped_for_another_exercise_keeps_its_scheduled_gap() -> None:
    form = a_form(BENCH, SQUAT)
    swap = PlanOverride(
        "swap_exercise", session_id="full", exercise_id="bb_bench_press", params={"to": "db_lunge"}
    )
    [planned] = the_week(form, "F", swap)
    request = PrescribeRequest(
        version=ProgramVersion(form, EXERCISES),
        exposures=(
            *weeks_ago(1, exercise="bb_back_squat"),
            an_exposure("2026-09-21", (20, 8, 8), exercise_id="db_lunge", mode="per_hand_x2"),
        ),
        racks={"home": HOME_RACKS},
        planned=planned,
        rung_naming=RungNaming("lb", {}),
        overrides=(swap,),
    )

    assert cuts(prescribe(request).lines[0]) == []


def test_a_top_set_line_run_every_sixth_week_reads_no_carried_e1rm() -> None:
    top = replace(
        BENCH,
        sets=(working(1, 5), working(2, 5, None)),
        scheme=SchemeRef("top_backoff", {"pct_of_top": 90}),
    )

    line = prescribed(
        a_form(top, SQUAT),
        *weeks_ago(1, 2, 3, exercise="bb_back_squat"),
        *weeks_ago(6, 12, exercise="bb_bench_press"),
        exercise="bb_bench_press",
    )

    assert cuts(line) == []
    assert "carried_e1rm" not in {flag.code for flag in line.flags}


def test_a_circuits_dose_leaves_out_the_exercise_off_this_week() -> None:
    circuit = Session(
        "circuit",
        "Circuit",
        "conditioning",
        "optional",
        scheme=SchemeRef(
            "circuit_rounds",
            {
                "rounds": 4,
                "rounds_cap": 6,
                "time_cap_minutes": 25,
                "reps": {"goblet_squat": 10, "pull_up": 5},
                "rpe_target": 7,
            },
        ),
        lines=(
            a_line("goblet_squat", working(4, 10, None), scheme="hold", start_load=30),
            replace(a_line("pull_up", working(4, 5, None), scheme="hold"), weeks=("F",)),
        ),
    )
    form = a_form(SQUAT, extra=(circuit,), days={"circuit": "tue"})

    def reps(week: str) -> dict[str, int]:
        [planned] = [s for s in the_week(form, week) if s.session_id == "circuit"]
        dose = prescribe(
            PrescribeRequest(
                version=ProgramVersion(form, EXERCISES),
                exposures=(),
                racks={"home": HOME_RACKS},
                planned=planned,
                rung_naming=RungNaming("lb", {}),
            )
        ).dose
        assert dose is not None
        return dict(dose.reps)

    assert reps("E") == {"goblet_squat": 10}
    assert reps("F") == {"goblet_squat": 10, "pull_up": 5}


def test_a_conditioning_line_run_every_sixth_week_takes_no_cut_for_its_scheduled_gap() -> None:
    swing = replace(a_line("goblet_squat", working(4, 10), scheme="hold"), weeks=("F",))
    circuit = Session("circuit", "Circuit", "conditioning", "optional", lines=(swing, SQUAT))
    form = a_form(SQUAT, extra=(circuit,), days={"circuit": "mon"})

    line = prescribed(
        form,
        *weeks_ago(1, 2, exercise="bb_back_squat"),
        *weeks_ago(6, exercise="goblet_squat", session="circuit"),
        session="circuit",
        exercise="goblet_squat",
    )

    assert cuts(line) == []
