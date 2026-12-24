"""A changed check-in file for the same date carries its unchanged records (check-in.md,
"Correcting")."""

import datetime
from collections.abc import Callable
from dataclasses import replace

import pytest
from support.check_in_cards import a_planned_two_session_week, a_two_session_program
from support.clock import FixedClock
from support.closed_weeks import monday
from support.goals import WORKED
from support.ledger import a_hevy_workout, a_store, an_exercise
from support.pages import the_pages
from support.plans import squat_logged

from coach.core.errors import Invalid
from coach.services.checkin_record import CheckInRecordResult, checkin_record
from coach.services.goal_adopt import goal_adopt
from coach.services.record import RecordResult, record
from coach.store.catalogue import seed_catalogue
from coach.store.connection import Connection

WORKOUT = "b7e2c1a0-5d3f-4e8a-9c21-7f0a4d6b9e13"
NOV_1 = datetime.datetime(2026, 11, 1, 18, 0, tzinfo=datetime.UTC)

ILL = """
[[status_span]]
kind = "ill"
from_date = 2026-10-27
to_date = 2026-10-29
"""
CAPPED = """
[[status_span]]
withdraws = "ss-0001"

[[status_span]]
kind = "ill"
from_date = 2026-10-27
to_date = 2026-10-29
cap_ends = 2026-11-03
"""
REPAIR = f"""
[[annotation]]
kind = "repair"
target = "workout:{WORKOUT}/bb_bench_press"
because = "athlete_request"
params = {{ position = 0, field = "rpe", value = 8 }}
"""
KNEE = """
[[niggle]]
key = "knee"
site = "left knee"
date = 2026-11-01
status = "reported"
constraints = [{ kind = "rpe_cap", pattern = "squat", value = 7 }]
"""
WEIGHT = """
[[weigh_in]]
date = 2026-11-01
kg = 82.4
"""
PHASE = """
[phase]
kind = "deficit"
rate_pct_bw_per_week = -0.5
until = { kind = "bodyweight_at_or_below", value = 80 }
because = "lean out"
"""
CLOSE = '\n[phase]\nclose = true\nbecause = "done"\n'
BENCHED = """
[[workout]]
date = 2026-10-28

[[workout.sets]]
exercise = "bb_bench_press"
reps = 5
"""
NEW_TEMPLATE = '\n[[exercise]]\nid = "bb_bench_press"\nhevy_template_id = "NEW1"\n'
EVERY_KIND = (
    PHASE
    + KNEE
    + WEIGHT
    + REPAIR
    + ILL
    + """
[[niggle]]
site = "right elbow"
date = 2026-11-01
status = "easing"

[niggle.rehab]
session = "elbow-rehab"
title = "Elbow rehab"
cadence = "daily"

[[niggle.rehab.line]]
exercise = "bb_bench_press"
rest_s = 60

[[niggle.rehab.line.sets]]
count = 3
reps = [8, 10]

[[follow_up]]
key = "ask"
text = "ask about the knee"
raised = 2026-11-01
due = 2026-11-08
about = "niggle:@knee"

[[decision]]
kind = "activity_cap"
activity_kind = "run"
weekly_distance = 17
because = "pain"
text = "runs capped while the knee settles"
evidence = ["niggle:@knee"]

[[decision]]
kind = "override"
session = "elbow-rehab"
exercise = "bb_bench_press"
override = { kind = "restate_sets", sets = [{ count = 3, reps = 5, rpe = 8 }] }
until = 2026-12-01
because = "fatigue"
text = "three sets of five"

[[decision]]
kind = "decline_ceiling"
block = "b-2026-10-05"
because = "fatigue"
text = "the ceiling waits a week"

[[annotation]]
kind = "discount"
target = "workout:@pt"
because = "coach_judgement"

[[note]]
date = 2026-10-31
text = "slept badly before the Friday session"
about = "follow_up:@ask"

[[workout]]
key = "pt"
date = 2026-10-28
title = "PT session"
minutes = 60

[[workout.sets]]
exercise = "bb_bench_press"
weight_kg = 60
reps = 5
rpe = 7.5

[[sleep_night]]
night = 2026-10-31
hours = 6.5

[[activity]]
date = 2026-10-29
kind = "run"
minutes = 30
rpe = 6
quality = false

[[exercise]]
id = "bb_bench_press"
hevy_title = "Bench Press (Barbell)"

[[observation]]
text = "drift adds volume"
evidence = ["niggle:@knee"]
"""
)
LEDGER = (
    "niggle",
    "niggle_event",
    "niggle_constraint",
    "rehab_session",
    "follow_up",
    "follow_up_event",
    "decision",
    "annotation",
    "athlete_note",
    "workout",
    "logged_set",
    "weigh_in",
    "sleep_night",
    "activity",
    "status_span",
    "observation",
    "phase",
)


def a_file(records: str = "", *, read: str = "a steady week", date: str = "2026-11-01") -> str:
    return f'date = {date}\ntier = "light"\nread = "{read}"\n{records}'


def run(
    conn: Connection, text: str, *, at: datetime.datetime = NOV_1, dry_run: bool = False
) -> CheckInRecordResult:
    return checkin_record(
        conn, text.encode(), file="ci.toml", clock=FixedClock(at), dry_run=dry_run
    )


def coach_record(
    conn: Connection, text: str, *, at: datetime.datetime = NOV_1 + datetime.timedelta(hours=1)
) -> RecordResult:
    return record(conn, text.encode(), file="d.toml", clock=FixedClock(at))


def a_store_with_a_workout() -> Connection:
    conn = a_store()
    an_exercise(conn, "bb_bench_press", hevy_template_id="AAAA0001")
    a_hevy_workout(conn, WORKOUT, templates=(("AAAA0001", "Bench Press (Barbell)"),))
    return conn


def rows_held(conn: Connection) -> dict[str, int]:
    return {table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in LEDGER}


def in_force(conn: Connection) -> list[str]:
    return [id_ for (id_,) in conn.execute("SELECT id FROM decision_in_force ORDER BY id")]


def ran_cap(distance: int, text: str = "runs capped") -> str:
    return (
        '\n[[decision]]\nkind = "activity_cap"\nactivity_kind = "run"\n'
        f'weekly_distance = {distance}\nbecause = "fatigue"\ntext = "{text}"\n'
    )


def knee_event(status: str, date: str = "2026-11-01") -> str:
    return f'\n[[niggle]]\nniggle = "n-0001"\ndate = {date}\nstatus = "{status}"\n'


def test_a_file_that_withdrew_a_span_takes_one_more_annotation_and_writes_only_that() -> None:
    conn = a_store_with_a_workout()
    coach_record(conn, ILL, at=NOV_1 - datetime.timedelta(days=2))
    first = run(conn, a_file(CAPPED))

    second = run(conn, a_file(CAPPED + REPAIR))

    assert (first.ids, first.withdrawn, first.carried) == (
        {"status_span": ["ss-0002", "ss-0003"]},
        ["ss-0001"],
        {},
    )
    assert (second.check_in, second.superseded) == ("ci-2026-11-01-2", "ci-2026-11-01")
    assert (second.ids, second.withdrawn) == ({"annotation": ["a-0001"]}, [])
    assert second.carried == {"status_span": ["ss-0002", "ss-0003"]}
    assert conn.execute("SELECT id FROM status_span_current").fetchall() == [("ss-0003",)]
    assert conn.execute("SELECT check_in FROM annotation").fetchall() == [("ci-2026-11-01-2",)]


def test_every_kind_of_record_is_carried_when_only_the_read_changes() -> None:
    conn = a_store_with_a_workout()
    first = run(conn, a_file(EVERY_KIND))
    held = rows_held(conn)

    second = run(conn, a_file(EVERY_KIND, read="a better week"))

    assert rows_held(conn) == held
    assert (second.ids, second.withdrawn, second.phase_opened) == ({}, [], None)
    assert second.carried == {**first.ids, "phase": ["ph-0001"]}
    assert {len(ids) for ids in second.carried.values()} == {1, 2, 3}


def test_a_third_and_fourth_version_carry_what_the_first_wrote() -> None:
    conn = a_store_with_a_workout()
    first = run(conn, a_file(EVERY_KIND))
    held = rows_held(conn)

    for read in ("second", "third", "fourth"):
        latest = run(conn, a_file(EVERY_KIND, read=read))

    assert rows_held(conn) == held
    assert latest.check_in == "ci-2026-11-01-4"
    assert latest.carried == {**first.ids, "phase": ["ph-0001"]}


def test_formatting_comments_and_key_order_do_not_matter() -> None:
    conn = a_store()
    run(conn, a_file(KNEE + ran_cap(17)))
    reordered = """
# the knee, as before
[[niggle]]
status = "reported"
constraints = [ { value = 7.0, pattern = "squat", kind = "rpe_cap" } ]
date = 2026-11-01
site = 'left knee'

[[decision]]
text = "runs capped"
weekly_distance = 17.0
because = "fatigue"
kind = "activity_cap"
activity_kind = "run"
"""

    second = run(conn, a_file(reordered))

    assert (second.ids, second.carried) == ({}, {"niggle": ["n-0001"], "decision": ["d-0001"]})


def test_two_identical_records_match_two_stored_ones_and_a_third_is_written() -> None:
    conn = a_store()
    note = '\n[[note]]\ndate = 2026-11-01\ntext = "tired"\n'
    run(conn, a_file(note * 2))

    second = run(conn, a_file(note * 3))

    assert second.carried == {"note": ["an-0001", "an-0002"]}
    assert second.ids == {"note": ["an-0003"]}


def test_a_new_note_about_a_carried_niggle_by_key_cites_its_existing_id() -> None:
    conn = a_store()
    run(conn, a_file(KNEE))
    note = '\n[[note]]\ndate = 2026-11-01\ntext = "sore on stairs"\nabout = "niggle:@knee"\n'

    second = run(conn, a_file(KNEE + note))

    assert (second.carried, second.ids) == ({"niggle": ["n-0001"]}, {"note": ["an-0001"]})
    assert conn.execute("SELECT about FROM athlete_note").fetchall() == [("niggle:n-0001",)]


def test_a_record_citing_a_changed_one_by_key_is_written_with_it() -> None:
    conn = a_store()
    note = '\n[[note]]\ndate = 2026-11-01\ntext = "sore on stairs"\nabout = "niggle:@knee"\n'
    run(conn, a_file(KNEE + note))

    second = run(conn, a_file(KNEE.replace("left", "right") + note))

    assert (second.carried, second.ids) == ({}, {"niggle": ["n-0002"], "note": ["an-0002"]})


def test_a_changed_field_no_other_record_shares_is_written_as_new() -> None:
    conn = a_store()
    run(conn, a_file(KNEE + ran_cap(17)))

    second = run(conn, a_file(KNEE + ran_cap(20)))

    assert (second.carried, second.ids) == ({"niggle": ["n-0001"]}, {"decision": ["d-0002"]})
    assert in_force(conn) == ["d-0002"]


def test_withdrawing_what_an_unrelated_record_withdrew_is_still_refused() -> None:
    conn = a_store()
    coach_record(conn, ILL)
    run(conn, a_file())
    coach_record(conn, '[[status_span]]\nwithdraws = "ss-0001"\n')

    with pytest.raises(Invalid) as raised:
        run(conn, a_file('[[status_span]]\nwithdraws = "ss-0001"\n'))

    assert raised.value.code == "state_conflict"


def test_a_reading_withdrawn_since_is_written_again() -> None:
    conn = a_store()
    run(conn, a_file(WEIGHT))
    coach_record(conn, '[[weigh_in]]\nwithdraws = "wi-0001"\n')

    second = run(conn, a_file(WEIGHT, read="again"), at=NOV_1 + datetime.timedelta(hours=2))

    assert (second.carried, second.ids) == ({}, {"weigh_in": ["wi-0003"]})


def test_a_reading_the_file_withdraws_and_enters_again_is_not_carried() -> None:
    conn = a_store()
    run(conn, a_file(WEIGHT))
    redone = '\n[[weigh_in]]\nwithdraws = "wi-0001"\n' + WEIGHT

    run(conn, a_file(redone))
    third = run(conn, a_file(redone, read="again"))

    assert third.carried == {"weigh_in": ["wi-0002", "wi-0003"]}
    assert conn.execute("SELECT id FROM weigh_in_current").fetchall() == [("wi-0003",)]


DRIFT = '\n[[observation]]\ntext = "drift"\n'
RETIRED_DRIFT = '\n[[observation]]\nretire = "o-0001"\nbecause = "it stopped"\n'
RETIRED_CAP = """
[[decision]]
kind = "retire"
decision = "d-0001"
because = "progress"
text = "no cap needed"
"""
SLEPT = "\n[[sleep_night]]\nnight = 2026-10-31\nhours = 6.5\n"
LIVE = {
    "status_span": "SELECT id FROM status_span_current",
    "weigh_in": "SELECT id FROM weigh_in_current",
    "sleep_night": "SELECT id FROM sleep_night_current",
    "annotation": "SELECT id FROM annotation_current WHERE withdraws IS NULL",
    "observation": "SELECT id FROM observation WHERE retired_at IS NULL",
    "decision": "SELECT id FROM decision_in_force WHERE kind <> 'retire'",
}


@pytest.mark.parametrize(
    ("kind", "original", "ending", "original_id", "ending_id"),
    [
        ("status_span", ILL, '\n[[status_span]]\nwithdraws = "ss-0001"\n', "ss-0001", "ss-0002"),
        ("weigh_in", WEIGHT, '\n[[weigh_in]]\nwithdraws = "wi-0001"\n', "wi-0001", "wi-0002"),
        ("sleep_night", SLEPT, '\n[[sleep_night]]\nwithdraws = "sn-0001"\n', "sn-0001", "sn-0002"),
        ("annotation", REPAIR, '\n[[annotation]]\nwithdraws = "a-0001"\n', "a-0001", "a-0002"),
        ("observation", DRIFT, RETIRED_DRIFT, "o-0001", "o-0001"),
        ("decision", ran_cap(17), RETIRED_CAP, "d-0001", "d-0002"),
    ],
)
def test_a_record_the_file_goes_on_to_end_is_carried_and_only_the_ending_is_written(
    kind: str, original: str, ending: str, original_id: str, ending_id: str
) -> None:
    conn = a_store_with_a_workout()
    run(conn, a_file(original))
    ended = a_file(original + ending)

    second = run(conn, ended)
    held = rows_held(conn)
    third = run(conn, a_file(original + ending, read="again"))
    fourth = run(conn, a_file(original + ending, read="and again"))

    assert (second.carried, second.ids) == ({kind: [original_id]}, {kind: [ending_id]})
    assert conn.execute(LIVE[kind]).fetchall() == []
    assert rows_held(conn) == held
    for later in (third, fourth):
        assert (later.ids, later.withdrawn) == ({}, [])
        assert later.carried == {kind: [original_id, ending_id]}
    assert run(conn, ended) == replace(second, no_op=True)


def test_a_reading_ended_and_entered_again_after_it_keeps_both_rows() -> None:
    conn = a_store()
    run(conn, a_file(WEIGHT))
    redone = WEIGHT + '\n[[weigh_in]]\nwithdraws = "wi-0001"\n' + WEIGHT

    second = run(conn, a_file(redone))
    third = run(conn, a_file(redone, read="again"))

    assert second.carried == {"weigh_in": ["wi-0001"]}
    assert second.ids == {"weigh_in": ["wi-0002", "wi-0003"]}
    assert (third.ids, third.carried) == ({}, {"weigh_in": ["wi-0001", "wi-0002", "wi-0003"]})
    assert conn.execute("SELECT id FROM weigh_in_current").fetchall() == [("wi-0003",)]


def test_a_version_that_goes_back_to_an_earlier_value_puts_it_in_force_again() -> None:
    conn = a_store()
    coach_record(conn, KNEE, at=NOV_1 - datetime.timedelta(days=2))
    run(conn, a_file(ran_cap(17) + knee_event("easing")))
    run(conn, a_file(ran_cap(20) + knee_event("aggravated")))

    third = run(conn, a_file(ran_cap(17) + knee_event("easing"), read="again"))

    assert third.carried == {}
    assert in_force(conn) == ["d-0003"]
    assert conn.execute("SELECT status FROM niggle_current").fetchall() == [("easing",)]


def test_a_record_replaced_by_another_in_the_same_file_is_carried_with_it() -> None:
    conn = a_store()
    coach_record(conn, KNEE, at=NOV_1 - datetime.timedelta(days=2))
    run(conn, a_file(ran_cap(17) + knee_event("easing")))
    both = ran_cap(17) + ran_cap(20) + knee_event("easing") + knee_event("resolved")

    second = run(conn, a_file(both))
    third = run(conn, a_file(both, read="again"))

    assert second.ids == {"decision": ["d-0002"], "niggle": ["n-0001"]}
    assert (third.ids, third.carried) == (
        {},
        {"decision": ["d-0001", "d-0002"], "niggle": ["n-0001", "n-0001"]},
    )
    assert in_force(conn) == ["d-0002"]


def test_the_last_decision_on_a_subject_in_the_file_is_the_one_in_force() -> None:
    conn = a_store()
    run(conn, a_file(ran_cap(17)))

    second = run(conn, a_file(ran_cap(20) + ran_cap(17)))
    third = run(conn, a_file(ran_cap(20) + ran_cap(17), read="again"))

    assert second.ids == {"decision": ["d-0002", "d-0003"]}
    assert third.carried == {"decision": ["d-0002", "d-0003"]}
    assert in_force(conn) == ["d-0003"]


def test_a_follow_up_raised_with_a_condition_is_carried_unchanged() -> None:
    conn = a_store()
    waiting = (
        '\n[[follow_up]]\ntext = "start a cut"\nraised = 2026-11-01\n'
        'condition = { kind = "bodyweight_at_or_above", value = 85 }\n'
        '\n[[follow_up]]\ntext = "press overhead"\nraised = 2026-11-01\n'
        'condition = { kind = "athletes_word", text = "when the shoulder feels ready" }\n'
    )
    run(conn, a_file(waiting))

    second = run(conn, a_file(waiting + WEIGHT))

    assert second.carried == {"follow_up": ["f-0001", "f-0002"]}
    assert conn.execute("SELECT COUNT(*) FROM follow_up_event").fetchone()[0] == 2


def test_a_follow_up_whose_condition_changed_is_not_carried() -> None:
    conn = a_store()
    waiting = (
        '\n[[follow_up]]\ntext = "start a cut"\nraised = 2026-11-01\n'
        'condition = { kind = "bodyweight_at_or_above", value = 85 }\n'
    )
    run(conn, a_file(waiting))

    second = run(conn, a_file(waiting.replace("85", "86")))

    assert (second.ids, second.carried) == ({"follow_up": ["f-0002"]}, {})


def test_a_follow_up_deferral_is_carried() -> None:
    conn = a_store()
    coach_record(
        conn, '[[follow_up]]\ntext = "ask"\nraised = 2026-10-20\ndue = 2026-11-01\n', at=NOV_1
    )
    deferral = (
        '\n[[follow_up]]\nfollow_up = "f-0001"\nkind = "deferred"\n'
        "date = 2026-11-01\ndue = 2026-11-15\n"
    )
    run(conn, a_file(deferral))

    second = run(conn, a_file(deferral, read="again"))

    assert (second.ids, second.carried) == ({}, {"follow_up": ["f-0001"]})


def test_retirements_and_an_annotation_withdrawal_are_carried() -> None:
    conn = a_store_with_a_workout()
    run(conn, a_file('\n[[observation]]\ntext = "drift"\n' + ran_cap(17) + REPAIR))
    ends = """
[[observation]]
retire = "o-0001"
because = "it stopped"

[[decision]]
kind = "retire"
decision = "d-0001"
because = "progress"
text = "no cap needed"

[[annotation]]
withdraws = "a-0001"
"""
    nov_8 = NOV_1 + datetime.timedelta(days=7)
    run(conn, a_file(ends, date="2026-11-08"), at=nov_8)

    second = run(conn, a_file(ends, date="2026-11-08", read="again"), at=nov_8)

    assert (second.ids, second.withdrawn) == ({}, [])
    assert second.carried == {
        "observation": ["o-0001"],
        "decision": ["d-0002"],
        "annotation": ["a-0002"],
    }


def test_annotations_on_planned_sessions_are_carried() -> None:
    conn = a_two_session_program()
    a_planned_two_session_week(conn, monday(0))
    squat_logged(conn, "h-1", "2026-11-03", (120, 8, 8))
    tags = """
[[annotation]]
kind = "match"
target = "workout:h-1"
because = "coach_judgement"
params = { planned_session = "planned_session:2026-11-02/lower" }

[[annotation]]
kind = "miss_tag"
target = "planned_session:2026-11-02/lower"
because = "fatigue"
"""
    nov_8 = NOV_1 + datetime.timedelta(days=7)
    run(conn, a_file(tags, date="2026-11-08"), at=nov_8)

    second = run(conn, a_file(tags, date="2026-11-08", read="again"), at=nov_8)

    assert (second.ids, second.carried) == ({}, {"annotation": ["a-0001", "a-0002"]})


def test_a_phase_close_is_carried() -> None:
    conn = a_store()
    run(conn, a_file(PHASE))
    run(conn, a_file(CLOSE, date="2026-11-08"))

    second = run(conn, a_file(CLOSE, date="2026-11-08", read="again"))

    assert (second.phase_closed, second.carried) == (None, {"phase": ["ph-0001"]})
    assert conn.execute("SELECT closed_by FROM phase").fetchall() == [("check_in:ci-2026-11-08",)]


def test_a_version_that_goes_back_to_a_close_closes_the_phase_opened_between() -> None:
    conn = a_store()
    run(conn, a_file(PHASE))
    close = a_file(CLOSE, date="2026-11-08")
    run(conn, close)
    run(conn, a_file(PHASE.replace("80", "79"), date="2026-11-08"))
    again = a_file(CLOSE, date="2026-11-08", read="again")

    third = run(conn, again)
    replayed = run(conn, again)
    fourth = run(conn, a_file(CLOSE, date="2026-11-08", read="fourth"))

    assert (third.phase_closed, third.carried) == ("ph-0002", {})
    assert replayed == replace(third, no_op=True)
    assert (fourth.phase_closed, fourth.carried) == (None, {"phase": ["ph-0002"]})
    assert conn.execute("SELECT id FROM phase WHERE closed IS NULL").fetchall() == []


def test_a_carried_close_is_still_reported_after_a_later_check_in_opens_a_phase() -> None:
    conn = a_store()
    run(conn, a_file(PHASE))
    run(conn, a_file(CLOSE, date="2026-11-08"))
    changed = a_file(CLOSE, date="2026-11-08", read="again")
    second = run(conn, changed)
    nov_15 = NOV_1 + datetime.timedelta(days=14)
    run(conn, a_file(PHASE, date="2026-11-15"), at=nov_15)

    replayed = run(conn, changed, at=nov_15)

    assert second.carried == {"phase": ["ph-0001"]}
    assert replayed == replace(second, no_op=True)


def a_check_in_opens_a_phase(conn: Connection, at: datetime.datetime) -> None:
    run(conn, a_file(PHASE, date=at.date().isoformat()), at=at)


def a_goal_opens_a_phase(conn: Connection, at: datetime.datetime) -> None:
    goal_adopt(conn, WORKED.encode(), file="g.toml", clock=FixedClock(at), units="lb")


@pytest.mark.parametrize("open_later", [a_check_in_opens_a_phase, a_goal_opens_a_phase])
def test_a_corrected_close_leaves_a_phase_opened_since_by_something_else_open(
    open_later: Callable[[Connection, datetime.datetime], None],
) -> None:
    conn = a_store()
    with conn:
        seed_catalogue(conn)
    run(conn, a_file(PHASE))
    run(conn, a_file(CLOSE, date="2026-11-08"))
    nov_15 = NOV_1 + datetime.timedelta(days=14)
    open_later(conn, nov_15)
    note = '\n[[note]]\ndate = 2026-11-07\ntext = "slept badly"\n'

    second = run(conn, a_file(CLOSE + note, date="2026-11-08"), at=nov_15)

    assert (second.phase_closed, second.carried) == (None, {"phase": ["ph-0001"]})
    assert second.ids == {"note": ["an-0001"]}
    assert conn.execute(
        "SELECT id, opened, closed, closed_by FROM phase ORDER BY id"
    ).fetchall() == [
        ("ph-0001", "2026-11-01", "2026-11-08", "check_in:ci-2026-11-08"),
        ("ph-0002", "2026-11-15", None, None),
    ]


def test_a_changed_phase_beside_the_open_one_is_still_refused() -> None:
    conn = a_store()
    run(conn, a_file(PHASE))

    with pytest.raises(Invalid) as raised:
        run(conn, a_file(PHASE.replace("80", "79")))

    assert raised.value.code == "phase_already_open"


def test_a_changed_exercise_edit_is_written_and_an_unchanged_one_carried() -> None:
    conn = a_store_with_a_workout()
    edit = '\n[[exercise]]\nid = "bb_bench_press"\nhevy_title = "Bench"\n'
    run(conn, a_file(edit))

    changed = run(conn, a_file(edit.replace('"Bench"', '"Flat Bench"')))
    unchanged = run(conn, a_file(edit.replace('"Bench"', '"Flat Bench"'), read="again"))

    assert (changed.ids, changed.carried) == ({"exercise": ["bb_bench_press"]}, {})
    assert (unchanged.ids, unchanged.carried) == ({}, {"exercise": ["bb_bench_press"]})


def test_a_workout_is_carried_after_its_exercises_title_changes() -> None:
    conn = a_store_with_a_workout()
    run(conn, a_file(BENCHED))
    edit = '\n[[exercise]]\nid = "bb_bench_press"\nhevy_title = "Flat Bench"\n'
    run(conn, a_file(BENCHED + edit))

    third = run(conn, a_file(BENCHED + edit, read="again"))

    assert third.carried == {"workout": ["w-0001"], "exercise": ["bb_bench_press"]}


@pytest.mark.parametrize("title", ["", 'hevy_title = "Flat Bench"\n'])
def test_a_workout_is_carried_after_its_exercises_template_changes(title: str) -> None:
    conn = a_store_with_a_workout()
    run(conn, a_file(BENCHED))
    edited = a_file(BENCHED + NEW_TEMPLATE + title)

    second = run(conn, edited)
    third = run(conn, a_file(BENCHED + NEW_TEMPLATE + title, read="again"))
    replayed = run(conn, edited)

    assert second.carried == {"workout": ["w-0001"]}
    assert third.carried == {"workout": ["w-0001"], "exercise": ["bb_bench_press"]}
    assert (replayed.ids, replayed.carried) == ({}, third.carried)
    assert conn.execute("SELECT id FROM workout WHERE source = 'manual'").fetchall() == [
        ("w-0001",)
    ]


def test_a_set_moved_to_another_exercise_is_written_after_the_first_ones_template_changes() -> None:
    conn = a_store_with_a_workout()
    an_exercise(conn, "bb_row", hevy_template_id="AAAA0002")
    run(conn, a_file(BENCHED))
    run(conn, a_file(BENCHED + NEW_TEMPLATE))

    third = run(conn, a_file(BENCHED.replace("bb_bench_press", "bb_row") + NEW_TEMPLATE))

    assert third.ids == {"workout": ["w-0002"]}
    assert third.carried == {"exercise": ["bb_bench_press"]}


def test_a_record_an_unrelated_check_in_wrote_is_not_carried() -> None:
    conn = a_store()
    note = '\n[[note]]\ndate = 2026-11-01\ntext = "tired"\n'
    run(conn, a_file(note))

    later = run(conn, a_file(note, date="2026-11-08"))

    assert (later.ids, later.carried) == ({"note": ["an-0002"]}, {})


def test_a_dry_run_reports_what_the_real_run_carries_and_stores_nothing() -> None:
    conn = a_store_with_a_workout()
    run(conn, a_file(EVERY_KIND))
    held = rows_held(conn)
    changed = a_file(EVERY_KIND + '\n[[note]]\ndate = 2026-11-01\ntext = "tired"\n')

    dry = run(conn, changed, dry_run=True)

    assert rows_held(conn) == held
    assert conn.execute("SELECT id FROM check_in").fetchall() == [("ci-2026-11-01",)]
    assert dry.ids == {"note": ["an-0002"]}
    assert dry == replace(run(conn, changed), dry_run=True)


def test_the_same_file_again_returns_the_ids_it_carried_whatever_came_after() -> None:
    conn = a_store()
    run(conn, a_file(WEIGHT + ran_cap(17) + KNEE + PHASE.replace("deficit", "surplus")))
    changed = a_file(
        PHASE.replace("deficit", "surplus") + WEIGHT + ran_cap(17) + KNEE, read="again"
    )
    second = run(conn, changed)
    coach_record(conn, '[[weigh_in]]\nwithdraws = "wi-0001"\n' + ran_cap(20))
    nov_8 = NOV_1 + datetime.timedelta(days=7)
    run(conn, a_file(knee_event("resolved") + CLOSE, date="2026-11-08"), at=nov_8)
    run(conn, a_file(knee_event("aggravated"), read="third"), at=nov_8)

    repeated = run(conn, changed, at=nov_8)

    assert second.carried == {
        "niggle": ["n-0001"],
        "decision": ["d-0001"],
        "weigh_in": ["wi-0001"],
        "phase": ["ph-0001"],
    }
    assert repeated == replace(second, no_op=True)


def test_the_check_in_page_keeps_the_decisions_a_corrected_file_carried() -> None:
    conn = a_store()
    run(conn, a_file(ran_cap(17, "a cap of seventeen")))
    run(conn, a_file(ran_cap(17, "a cap of seventeen"), read="again"))

    page = the_pages(conn)["pages/check-ins/2026-11-01.md"]

    assert page.count("a cap of seventeen") == 1


def test_the_check_in_page_leaves_out_a_decision_a_later_version_replaced() -> None:
    conn = a_store()
    run(conn, a_file(ran_cap(17, "a cap of seventeen")))
    run(conn, a_file(ran_cap(20, "a cap of twenty")))

    page = the_pages(conn)["pages/check-ins/2026-11-01.md"]

    assert "a cap of twenty" in page
    assert "a cap of seventeen" not in page
