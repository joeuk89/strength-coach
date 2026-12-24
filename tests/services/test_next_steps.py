"""Next steps: follow-ups waiting for a condition (docs/spec/goals.md, "Next steps")."""

import datetime

import pytest
from support.check_in_cards import field_of, opened
from support.clock import FixedClock, at
from support.history import a_logged_workout
from support.kit_fixtures import kit_files
from support.ladders import a_ladder_program, ladder_rung_decision, logged
from support.ledger import a_store, a_weigh_in
from support.pages import the_pages
from support.plan_drafts import a_plan_draft
from support.plans import SQUAT_LINE, a_squat_program
from support.program_drafts import a_draft, a_ladder_line, a_line, a_rung, a_session, toml
from support.programs import a_config, a_goal

from coach.core.condition import ConditionRead, NextStep
from coach.core.goal import Milestone, Target
from coach.core.units import KG_PER_LB, Units
from coach.services.checkin_record import checkin_record
from coach.services.next_steps import next_steps
from coach.services.plan_apply import dry_run
from coach.services.plan_draft import plan_draft
from coach.services.program import adopt
from coach.services.progress import progress
from coach.services.record import record
from coach.services.status import status
from coach.store.connection import Connection

CODE = "followup_condition_met"
LADDER_FINISHED = '{ kind = "ladder_finished", session = "lower", exercise = "dead_bug" }'
UNDER_80 = '{ kind = "bodyweight_at_or_below", value = 80 }'
WHEN_READY = '{ kind = "athletes_word", text = "when the shoulder feels ready" }'


def day(text: str) -> datetime.date:
    return datetime.date.fromisoformat(text)


def write(conn: Connection, text: str, on: str = "2026-10-30") -> None:
    record(conn, text.encode(), file="d.toml", clock=FixedClock(at(day(on))))


def waiting_for(condition: str, text: str = "move to a loaded dip", on: str = "2026-10-30") -> str:
    return f'[[follow_up]]\nraised = {on}\ntext = "{text}"\ncondition = {condition}\n'


def an_event(kind: str, on: str, extra: str = "") -> str:
    return f'[[follow_up]]\nfollow_up = "f-0001"\nkind = "{kind}"\ndate = {on}\n{extra}\n'


def steps(conn: Connection, on: str, bodyweight_units: Units = "kg") -> tuple[NextStep, ...]:
    return next_steps(
        conn,
        on=day(on),
        units="lb",
        bodyweight_units=bodyweight_units,
        zone=datetime.UTC,
    )


def read(conn: Connection, on: str, bodyweight_units: Units = "kg") -> ConditionRead:
    [step] = steps(conn, on, bodyweight_units)
    return step.read


def status_codes(conn: Connection, on: str) -> list[str]:
    result = status(
        conn,
        FixedClock(at(day(on))),
        engine_version="0.4.0",
        pin="0.4.0",
        hevy_on=False,
        exported={},
        units="lb",
        bodyweight_units="kg",
        locations=(),
        kits=(),
    )
    return [w.code for w in result.warnings]


def card_codes(conn: Connection, on: str) -> list[str]:
    return [w.code for w in opened(conn, day(on)).warnings]


def plan_codes(conn: Connection, on: str) -> list[str]:
    week = day(on) + datetime.timedelta(days=7 - day(on).weekday())
    run = plan_draft(
        conn, config=a_config(), kits=(kit_files(),), clock=FixedClock(at(day(on))), week=week
    )
    return [f.code for f in run.draft.flags]


def on_the_last_rung() -> Connection:
    """The step set with the line on its last rung, one session logged of the two it takes."""
    conn = a_ladder_program()
    write(conn, ladder_rung_decision(3))
    write(conn, waiting_for(LADDER_FINISHED))
    logged(conn, "hanging_leg_raise", "2026-11-02", 6)
    return conn


def weighed(conn: Connection, *kg: tuple[str, float]) -> None:
    for on, amount in kg:
        a_weigh_in(conn, on, amount, id_=f"wi-{on}")


def test_a_step_on_a_ladder_warns_nowhere_until_the_last_rung_is_met_then_everywhere() -> None:
    conn = on_the_last_rung()

    assert read(conn, "2026-11-05") == ConditionRead(to_go={"rungs": 1})
    assert CODE not in status_codes(conn, "2026-11-05")
    assert CODE not in card_codes(conn, "2026-11-05")
    assert CODE not in plan_codes(conn, "2026-11-05")

    logged(conn, "hanging_leg_raise", "2026-11-06", 6)

    assert read(conn, "2026-11-08") == ConditionRead(met=day("2026-11-06"), value={"rung": 3})
    assert CODE in status_codes(conn, "2026-11-08")
    assert CODE in card_codes(conn, "2026-11-08")
    assert CODE in plan_codes(conn, "2026-11-08")


def test_a_rung_met_below_the_last_leaves_the_step_waiting() -> None:
    conn = a_ladder_program()
    write(conn, waiting_for(LADDER_FINISHED))
    assert read(conn, "2026-10-31") == ConditionRead(to_go={"rungs": 3})

    logged(conn, "dead_bug", "2026-10-31", 10)
    logged(conn, "dead_bug", "2026-11-02", 10)

    assert read(conn, "2026-11-08") == ConditionRead(to_go={"rungs": 2})
    assert CODE not in status_codes(conn, "2026-11-08")


def test_the_warning_names_the_follow_up_and_what_met_it() -> None:
    conn = on_the_last_rung()
    logged(conn, "hanging_leg_raise", "2026-11-06", 6)

    [warning] = [w for w in opened(conn, day("2026-11-08")).warnings if w.code == CODE]

    assert dict(warning.params) == {
        "follow_up_id": "f-0001",
        "condition": {"kind": "ladder_finished", "session": "lower", "exercise": "dead_bug"},
        "value": {"rung": 3},
        "met": "2026-11-06",
    }
    for part in ("f-0001", "move to a loaded dip", "rung 3", "2026-11-06"):
        assert part in warning.message


def test_an_assistance_ladder_finishes_when_its_last_rung_is_hit() -> None:
    conn = a_squat_program(
        a_session(
            "lower",
            a_line(
                "assisted_pull_up",
                sets=[{"count": 3, "reps": 5, "rpe": 8}],
                scheme={"name": "assistance_ladder", "rungs": [60, 40, 30]},
                start_load=60,
            ),
        )
    )
    template = conn.execute(
        "SELECT hevy_template_id FROM exercise WHERE id = 'assisted_pull_up'"
    ).fetchone()[0]
    write(conn, waiting_for(LADDER_FINISHED.replace("dead_bug", "assisted_pull_up")))
    assert read(conn, "2026-11-01") == ConditionRead(to_go={"rungs": 3})

    def log(on: str, lb: float) -> None:
        a_logged_workout(conn, f"h-{on}", on, (template, ((round(lb * KG_PER_LB, 4), 5, 8),) * 3))

    log("2026-11-02", 40)
    assert read(conn, "2026-11-03") == ConditionRead(to_go={"rungs": 1})

    log("2026-11-05", 30)
    found = read(conn, "2026-11-08")
    assert (found.met, found.value) == (
        day("2026-11-05"),
        {"rung": {"load": 30, "load_mode": "assisted"}},
    )
    assert CODE in status_codes(conn, "2026-11-08")


def without_the_ladder(conn: Connection, on: str) -> None:
    draft = a_draft(a_session("lower", SQUAT_LINE), kind="redesign", because="simpler")
    adopt(
        conn,
        toml(draft),
        file="p.toml",
        config=a_config(),
        kits=(kit_files(),),
        clock=FixedClock(at(day(on))),
    )


def test_a_line_a_later_version_removes_leaves_the_step_open_and_unmeasured() -> None:
    conn = a_ladder_program()
    write(conn, waiting_for(LADDER_FINISHED))

    without_the_ladder(conn, "2026-11-04")

    assert read(conn, "2026-11-08") == ConditionRead(unmeasured="line_gone")
    assert CODE not in status_codes(conn, "2026-11-08")
    write(conn, an_event("kept", "2026-11-08", f"condition = {LADDER_FINISHED}"), "2026-11-08")
    assert read(conn, "2026-11-08") == ConditionRead(unmeasured="line_gone")


def test_a_finished_ladder_stays_met_once_its_line_is_removed() -> None:
    conn = on_the_last_rung()
    logged(conn, "hanging_leg_raise", "2026-11-04", 6)

    without_the_ladder(conn, "2026-11-04")

    assert read(conn, "2026-11-08") == ConditionRead(
        met=day("2026-11-04"), value={"rung": 3}, unmeasured="line_gone"
    )
    assert CODE in status_codes(conn, "2026-11-08")


def test_a_ladder_ending_on_a_manual_rung_is_asked_about_and_never_warned() -> None:
    conn = a_ladder_program(
        a_ladder_line(
            "dead_bug",
            a_rung(sets=[{"count": 3, "reps": 10, "rpe": 8}]),
            a_rung("ab_wheel", advance={"manual": True}),
        )
    )
    write(conn, waiting_for(LADDER_FINISHED))

    assert read(conn, "2026-11-08") == ConditionRead(to_go={"rungs": 2}, unmeasured="manual_rung")
    asks = field_of(opened(conn, day("2026-11-08"), tier="deep"), "follow_ups").asks
    assert [a.about for a in asks if "condition_met" in str(a)] == ["follow_up:f-0001"]


def test_a_step_on_bodyweight_reads_the_14_day_average_and_not_one_weigh_in() -> None:
    conn = a_ladder_program()
    write(conn, waiting_for(UNDER_80, "start a cut"))
    weighed(conn, ("2026-10-31", 82.0), ("2026-11-02", 82.0), ("2026-11-04", 79.0))

    assert read(conn, "2026-11-04") == ConditionRead(to_go={"bodyweight": 1.0})
    assert CODE not in status_codes(conn, "2026-11-04")
    assert CODE not in card_codes(conn, "2026-11-04")
    assert CODE not in plan_codes(conn, "2026-11-04")

    weighed(conn, ("2026-11-06", 79.0), ("2026-11-08", 78.0))

    assert read(conn, "2026-11-08") == ConditionRead(
        met=day("2026-11-08"), value={"bodyweight": 80.0}
    )
    assert CODE in status_codes(conn, "2026-11-08")
    assert CODE in card_codes(conn, "2026-11-08")
    assert CODE in plan_codes(conn, "2026-11-08")


def test_two_steps_met_in_one_week_both_reach_the_plans_dry_run_and_block_nothing() -> None:
    conn = a_ladder_program()
    weighed(conn, ("2026-10-29", 79.0), ("2026-10-30", 79.0))
    write(conn, waiting_for(UNDER_80, "end the cut") + waiting_for(UNDER_80, "add a bench day"))

    checked = dry_run(
        conn,
        a_plan_draft(conn),
        file="plan.toml",
        config=a_config(),
        kits=(kit_files(),),
        clock=FixedClock(),
    ).checked

    assert checked is not None
    assert [f.params["follow_up_id"] for f in checked.flags if f.code == CODE] == [
        "f-0001",
        "f-0002",
    ]
    assert checked.violations == ()


def test_one_weigh_in_is_not_enough_to_read_an_average() -> None:
    conn = a_store()
    write(conn, waiting_for(UNDER_80))
    weighed(conn, ("2026-10-31", 70.0))

    assert read(conn, "2026-11-01") == ConditionRead(unmeasured="not_enough_logged")


def test_a_met_average_stays_met_when_the_weight_comes_back() -> None:
    conn = a_store()
    write(conn, waiting_for(UNDER_80))
    weighed(conn, ("2026-10-31", 79.0), ("2026-11-02", 79.0), ("2026-11-20", 90.0))
    weighed(conn, ("2026-11-21", 90.0))

    assert read(conn, "2026-11-22").met == day("2026-11-02")


def test_a_step_can_wait_for_the_average_to_rise_in_the_athletes_own_units() -> None:
    conn = a_store()
    write(conn, waiting_for('{ kind = "bodyweight_at_or_above", value = 180 }'))
    weighed(conn, ("2026-10-31", 80.0), ("2026-11-01", 80.0))
    assert read(conn, "2026-11-01", "lb") == ConditionRead(to_go={"bodyweight": 3.6})

    weighed(conn, ("2026-11-02", 86.0))

    assert read(conn, "2026-11-02", "lb") == ConditionRead(
        met=day("2026-11-02"), value={"bodyweight": 180.8}
    )


def squat(conn: Connection, on: str, lb: float, reps: int) -> None:
    template = conn.execute(
        "SELECT hevy_template_id FROM exercise WHERE id = 'bb_back_squat'"
    ).fetchone()[0]
    a_logged_workout(conn, f"h-{on}", on, (template, ((round(lb * KG_PER_LB, 4), reps, 8),)))


@pytest.mark.parametrize(
    ("target", "to_go", "value"),
    [
        ('{ kind = "load_x_reps", load = 220, reps = 5 }', {"load": 20}, {"load": 225, "reps": 5}),
        ('{ kind = "e1rm", value = 260 }', {"load": 13.33}, {"load": 277.5}),
        (
            '{ kind = "bodyweight_multiple", value = 1.4 }',
            {"multiple": 0.04},
            {"multiple": 1.54},
        ),
    ],
)
def test_a_target_takes_the_same_three_forms_as_a_milestone(
    target: str, to_go: dict[str, float], value: dict[str, float]
) -> None:
    conn = a_ladder_program()
    weighed(conn, ("2026-10-31", 82.0), ("2026-11-01", 82.0))
    condition = f'{{ kind = "target_reached", exercise = "bb_back_squat", target = {target} }}'
    write(conn, waiting_for(condition))
    squat(conn, "2026-11-02", 200, 5)
    assert read(conn, "2026-11-03") == ConditionRead(to_go=to_go)
    assert CODE not in status_codes(conn, "2026-11-03")

    squat(conn, "2026-11-05", 225, 5)

    assert read(conn, "2026-11-08") == ConditionRead(met=day("2026-11-05"), value=value)
    assert CODE in status_codes(conn, "2026-11-08")


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ('{ kind = "load_x_reps", load = 220, reps = 5 }', ConditionRead(to_go={"load": 220})),
        ('{ kind = "e1rm", value = 260 }', ConditionRead(to_go={"load": 260})),
        (
            '{ kind = "bodyweight_multiple", value = 1.4 }',
            ConditionRead(unmeasured="not_enough_logged"),
        ),
    ],
)
def test_a_target_on_a_lift_never_logged_has_all_of_its_load_to_go(
    target: str, expected: ConditionRead
) -> None:
    conn = a_ladder_program()
    weighed(conn, ("2026-10-31", 82.0), ("2026-11-01", 82.0))
    condition = f'{{ kind = "target_reached", exercise = "bb_back_squat", target = {target} }}'
    write(conn, waiting_for(condition))

    assert read(conn, "2026-11-03") == expected


def test_a_target_short_of_both_load_and_reps_shows_both_to_go_as_its_milestone_does() -> None:
    conn = a_ladder_program()
    target = '{ kind = "load_x_reps", load = 220, reps = 5 }'
    condition = f'{{ kind = "target_reached", exercise = "bb_back_squat", target = {target} }}'
    write(conn, waiting_for(condition))
    a_goal(
        conn,
        id_="g-0002",
        milestones=(Milestone("bb_back_squat", Target("load_x_reps", load=220, reps=5)),),
    )
    squat(conn, "2026-11-02", 210, 3)

    found = progress(
        conn, on=day("2026-11-03"), units="lb", bodyweight_units="kg", zone=datetime.UTC
    )

    [milestone] = found.milestones
    [step] = found.next_steps
    assert milestone.to_go == {"load": 10, "reps": 2}
    assert step.read == ConditionRead(to_go={"load": 10, "reps": 2})


def test_an_e1rm_target_has_all_of_its_load_to_go_while_every_set_is_too_long_to_estimate() -> None:
    conn = a_ladder_program()
    target = '{ kind = "e1rm", value = 260 }'
    condition = f'{{ kind = "target_reached", exercise = "bb_back_squat", target = {target} }}'
    write(conn, waiting_for(condition))
    squat(conn, "2026-11-02", 100, 20)

    assert read(conn, "2026-11-03") == ConditionRead(to_go={"load": 260})


def test_the_athletes_word_never_warns_and_is_asked_about_at_a_deep_check_in() -> None:
    conn = a_ladder_program()
    write(conn, waiting_for(WHEN_READY, "press overhead again"))

    assert read(conn, "2027-10-30") == ConditionRead(unmeasured="athletes_word")
    assert CODE not in status_codes(conn, "2026-11-08")
    assert CODE not in plan_codes(conn, "2026-11-08")
    deep = opened(conn, day("2026-11-08"), tier="deep")
    assert CODE not in [w.code for w in deep.warnings]
    field = field_of(deep, "follow_ups")
    [row] = field.facts["listed"]  # type: ignore[misc]
    assert row["condition"] == {"kind": "athletes_word", "text": "when the shoulder feels ready"}
    assert [(a.kind, a.about) for a in field.asks] == [
        ("condition_met", "follow_up:f-0001"),
        ("disposition", "follow_up:f-0001"),
    ]


def test_a_deep_check_in_asks_a_disposition_of_every_open_step_and_a_light_one_of_none() -> None:
    conn = a_ladder_program()
    write(
        conn,
        waiting_for(LADDER_FINISHED)
        + waiting_for(UNDER_80, "start a cut")
        + '[[follow_up]]\nraised = 2026-10-30\ntext = "some day"\n',
    )

    deep = field_of(opened(conn, day("2026-11-08"), tier="deep"), "follow_ups")
    light = opened(conn, day("2026-11-08"), tier="light")

    assert [(a.kind, a.about) for a in deep.asks] == [
        ("disposition", f"follow_up:f-000{n}") for n in (1, 2, 3)
    ]
    assert "follow_ups" not in [f.name for f in light.fields]


@pytest.mark.parametrize(
    "answer",
    [
        an_event("resolved", "2026-11-08"),
        an_event("dropped", "2026-11-08"),
        an_event("deferred", "2026-11-08", "due = 2026-12-01"),
        an_event("deferred", "2026-11-08", 'condition = { kind = "athletes_word", text = "x" }'),
    ],
)
def test_the_warning_stands_until_the_follow_up_is_answered(answer: str) -> None:
    conn = on_the_last_rung()
    logged(conn, "hanging_leg_raise", "2026-11-06", 6)
    write(conn, an_event("kept", "2026-11-07", f"condition = {LADDER_FINISHED}"), "2026-11-07")
    assert CODE in status_codes(conn, "2026-11-08")

    write(conn, answer, "2026-11-08")

    assert CODE not in status_codes(conn, "2026-11-08")


def test_a_dated_follow_up_and_one_waiting_for_nothing_are_no_next_steps() -> None:
    conn = a_store()
    write(
        conn,
        '[[follow_up]]\nraised = 2026-10-24\ntext = "retest"\ndue = 2026-11-14\n'
        '[[follow_up]]\nraised = 2026-10-24\ntext = "some day"\n',
    )

    assert steps(conn, "2026-12-01") == ()
    assert status_codes(conn, "2026-12-01").count("followup_due") == 1


def test_a_recorded_deep_check_in_names_each_steps_condition_on_its_page() -> None:
    conn = on_the_last_rung()
    write(conn, waiting_for(WHEN_READY, "press overhead again"))
    checkin_record(
        conn,
        b'date = 2026-11-08\ntier = "deep"\nread = "Steady."\n',
        file="c.toml",
        clock=FixedClock(at(day("2026-11-08"))),
    )

    [page] = [text for path, text in the_pages(conn).items() if "2026-11-08" in path]

    follow_ups = page[page.index("## Follow-ups") :]
    assert "Dead Bug" in follow_ups
    assert "when the shoulder feels ready" in follow_ups
    assert "rungs" in follow_ups


def test_progress_lists_the_open_next_steps_with_how_far_each_has_to_go() -> None:
    conn = on_the_last_rung()
    write(conn, waiting_for(WHEN_READY, "press overhead again"))

    found = progress(
        conn,
        on=day("2026-11-05"),
        units="lb",
        bodyweight_units="kg",
        full=False,
        zone=datetime.UTC,
    ).next_steps

    assert [(s.id, s.read) for s in found] == [
        ("f-0001", ConditionRead(to_go={"rungs": 1})),
        ("f-0002", ConditionRead(unmeasured="athletes_word")),
    ]


def test_the_progress_and_athlete_pages_list_the_open_next_steps() -> None:
    conn = on_the_last_rung()
    write(conn, waiting_for(UNDER_80, "start a cut") + waiting_for(WHEN_READY, "press overhead"))
    write(conn, an_event("resolved", "2026-10-30").replace("f-0001", "f-0002"))

    pages = the_pages(conn)

    text = pages["pages/progress.md"]
    listed = text[text.index("## Next steps") : text.index("## Ladders")]
    assert "move to a loaded dip" in listed
    assert "Dead Bug" in listed
    assert "rungs" in listed
    assert "when the shoulder feels ready" in listed
    assert "start a cut" not in listed
    assert "when the shoulder feels ready" in pages["pages/athlete.md"]
