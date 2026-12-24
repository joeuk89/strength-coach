"""A line's `weeks` at adopt (docs/spec/program.md, "Line weeks")."""

from typing import Any

import pytest
from support.program_drafts import a_draft, a_line, a_session, toml

from coach.core.errors import Invalid
from coach.core.flag import Flag
from coach.core.goal import Goal
from coach.core.program.checks import AdoptContext, violations
from coach.core.program.diff import diff
from coach.core.program.form import ProgramForm
from coach.core.program.parse import parse_form, parse_program_draft
from coach.core.program.warnings import adopt_warnings
from coach.core.rack import IncrementRack

LIBRARY: dict[str, dict[str, object]] = {
    "bb_bench_press": {"load_mode": "total", "equipment_kind": "barbell"},
    "bb_bent_over_row": {"load_mode": "total", "equipment_kind": "barbell"},
    "pull_up": {"load_mode": "bodyweight", "equipment_kind": "bodyweight"},
}
CONTEXT = AdoptContext(
    version_id="pv-1",
    library=LIBRARY,
    racks={"home": {"barbell": IncrementRack(2.5, base=20)}},
    goal=Goal("hypertrophy", "first goal", ("pull_up",), ""),
)
ROTATION = ["A", "B", "C", "D"]
ROW = a_line("bb_bent_over_row")
BENCH = a_line()


def a_test_line(*weeks: str) -> dict[str, Any]:
    return a_line(
        "pull_up",
        sets=[{"count": 1, "reps": 1, "rpe": 10}],
        scheme={"name": "hold"},
        start_load=None,
        weeks=list(weeks) or None,
    )


def a_rotation(*lines: dict[str, Any], weeks: list[str] | None = None, **session: Any) -> Any:
    """`pull` on Wednesday of each of `weeks`, every week of A to D unless given."""
    scheduled = {week: {"wed": "pull"} for week in weeks or ROTATION}
    return a_draft(
        a_session("pull", *lines, **session), schedule={"rotation": ROTATION, **scheduled}
    )


def form_of(draft: dict[str, Any]) -> ProgramForm:
    return parse_program_draft(toml(draft), file="d.toml").form


def flags_of(draft: dict[str, Any]) -> list[Flag]:
    parsed = parse_program_draft(toml(draft), file="d.toml")
    return list(violations(parsed.form, CONTEXT, parsed.unknown_keys))


def warned(draft: dict[str, Any], code: str) -> list[dict[str, object]]:
    return [dict(f.params) for f in adopt_warnings(form_of(draft), CONTEXT) if f.code == code]


def test_a_line_carries_its_weeks_through_the_stored_document() -> None:
    form = form_of(a_rotation(a_test_line("B", "D"), ROW))

    stored, unknown = parse_form(form.to_document(), file="stored")

    assert [line.weeks for line in stored.sessions[0].lines] == [("B", "D"), None]
    assert unknown == ()
    assert flags_of(a_rotation(a_test_line("B", "D"), ROW)) == []


def test_the_diff_names_weeks_as_the_changed_field_of_the_line() -> None:
    before = form_of(a_rotation(a_test_line(), ROW))
    after = form_of(a_rotation(a_test_line("D"), ROW))

    [session] = diff(before, after).sessions_changed

    assert [(line.exercise, line.fields) for line in session.lines_changed] == [
        ("pull_up", ("weeks",))
    ]


@pytest.mark.parametrize("weeks", [[], ["D", "D"], ["D", ""], "D"])
def test_an_empty_or_repeated_list_of_weeks_is_refused(weeks: object) -> None:
    line = {**a_test_line(), "weeks": weeks}

    with pytest.raises(Invalid, match=r"pull_up\.weeks must be a non-empty list of distinct"):
        form_of(a_rotation(line, ROW))


def test_a_week_the_rotation_lacks_is_a_violation_on_the_line() -> None:
    [flag] = flags_of(a_rotation(a_test_line("D", "E"), ROW))

    assert flag.key == "line_weeks_unscheduled@line:pull/pull_up"
    assert flag.params == {"week": "E", "scheduled_weeks": ROTATION}


def test_a_week_the_session_is_not_scheduled_in_is_a_violation_on_the_line() -> None:
    [flag] = flags_of(a_rotation(a_test_line("A", "D"), ROW, weeks=["A", "C"]))

    assert flag.key == "line_weeks_unscheduled@line:pull/pull_up"
    assert flag.params == {"week": "D", "scheduled_weeks": ["A", "C"]}


@pytest.mark.parametrize("cadence", ["standing", "daily"])
def test_weeks_on_a_session_outside_the_rotation_is_a_violation(cadence: str) -> None:
    draft = a_draft(
        a_session("push", BENCH),
        a_session("pull", a_test_line("A"), ROW, tier="optional", cadence=cadence),
    )

    [flag] = flags_of(draft)

    assert flag.key == "line_weeks_unscheduled@line:pull/pull_up"
    assert flag.params == {"week": "A", "scheduled_weeks": []}


def test_a_session_left_with_no_line_in_one_of_its_weeks_is_a_violation() -> None:
    [flag] = flags_of(a_rotation(a_test_line("D"), {**ROW, "weeks": ["A", "B"]}))

    assert flag.key == "session_week_empty@session:pull"
    assert flag.params == {"session_id": "pull", "week": "C"}


def test_a_priority_lift_that_runs_in_one_week_is_present() -> None:
    assert warned(a_rotation(a_test_line("D"), ROW), "priority_lift_absent") == []


def test_a_priority_lift_is_judged_first_only_among_the_lines_of_the_weeks_it_runs() -> None:
    elsewhere = a_rotation({**ROW, "weeks": ["A", "B", "C"]}, a_test_line("D"), BENCH)
    beside = a_rotation({**BENCH, "weeks": ["A"]}, ROW, a_test_line("C", "D"))

    assert warned(elsewhere, "priority_lift_not_first") == []
    assert warned(beside, "priority_lift_not_first") == [{"exercise_id": "pull_up", "position": 2}]


def test_a_sessions_time_estimate_is_its_longest_weeks() -> None:
    """Three sets of 40 s work and 120 s rest are 8 minutes a line."""
    alternating = [{**ROW, "weeks": ["A", "C"]}, {**BENCH, "weeks": ["B", "D"]}]
    together = [ROW, {**BENCH, "weeks": ["B", "D"]}]

    assert warned(a_rotation(*alternating, minutes=10), "session_over_minutes") == []
    [over] = warned(a_rotation(*together, minutes=10), "session_over_minutes")
    assert (over["estimate"], over["unadjusted_estimate"], over["minutes"]) == (16, 16, 10)


def test_superset_rests_are_compared_only_between_lines_that_run_together() -> None:
    row = {**ROW, "superset": "a", "rest_s": 60}
    bench = {**BENCH, "superset": "a", "rest_s": 90}

    apart = a_rotation({**row, "weeks": ["A", "C"]}, {**bench, "weeks": ["B", "D"]})
    together = a_rotation(row, {**bench, "weeks": ["D"]}, a_test_line())

    assert warned(apart, "superset_rest_differs") == []
    assert warned(together, "superset_rest_differs") == [{"superset": "a", "rest_values": [60, 90]}]
