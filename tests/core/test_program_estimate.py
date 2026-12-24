from fractions import Fraction

from coach.core.program.estimate import SessionEstimate, SessionRatio, longest_estimate
from coach.core.program.form import Line, ProgramForm, Schedule, SchemeRef, Session, SetGroup

HOLD = SchemeRef("hold")


def a_line(*sets: SetGroup, rest_s: int = 120) -> Line:
    return Line("bb_bench_press", sets, rest_s, HOLD)


def a_session(*lines: Line, minutes: int | None = 60) -> Session:
    return Session("push", "Push", "strength", "core", minutes=minutes, lines=lines)


def estimated(session: Session, ratio: SessionRatio | None = None) -> SessionEstimate | None:
    schedule = Schedule(("A",), {"A": {"mon": (session.id,)}})
    form = ProgramForm("P", "redesign", "why", "strength", "home", schedule, (session,))
    return longest_estimate(form, session, ratio or SessionRatio())


def minutes_of(session: Session) -> int | None:
    found = estimated(session)
    return None if found is None else found.minutes


def test_a_set_without_a_duration_takes_forty_seconds_before_its_rest() -> None:
    assert minutes_of(a_session(a_line(SetGroup(3), rest_s=20))) == 3


def test_a_stated_duration_replaces_the_default_set_time() -> None:
    assert minutes_of(a_session(a_line(SetGroup(2, duration_s=70), rest_s=50))) == 4


def test_every_group_of_every_line_counts_and_the_total_rounds_up_to_a_minute() -> None:
    session = a_session(
        a_line(SetGroup(1, type="warm_up"), SetGroup(4), rest_s=180),
        a_line(SetGroup(3, duration_s=30), rest_s=0),
    )

    assert minutes_of(session) == 20


def test_a_session_with_no_lines_has_no_estimate() -> None:
    assert estimated(a_session()) is None


def test_a_session_with_no_minutes_has_no_estimate() -> None:
    assert estimated(a_session(a_line(SetGroup(3)), minutes=None)) is None


def test_a_65_minute_session_at_1_8_times_the_formula_is_estimated_at_117() -> None:
    session = a_session(a_line(SetGroup(15), rest_s=220))

    assert estimated(session, SessionRatio(Fraction(9, 5), 8)) == SessionEstimate(117, 65)


def test_the_ratio_scales_the_total_before_it_is_rounded() -> None:
    session = a_session(a_line(SetGroup(1), rest_s=30))

    assert estimated(session, SessionRatio(Fraction(3, 2), 8)) == SessionEstimate(2, 2)
