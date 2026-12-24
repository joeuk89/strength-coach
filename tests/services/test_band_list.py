"""A plate-pool location's band list from `coach.toml` through the services that read racks."""

import dataclasses
import datetime
from typing import Any

import pytest
from support.clock import FixedClock
from support.history import a_logged_workout
from support.kit_fixtures import kit_files
from support.plans import a_frozen_prescription, a_squat_program, an_approved_plan
from support.program_drafts import a_line, a_session
from support.programs import a_banded_config, a_config

from coach.core.flag import Flag
from coach.core.kit import KitFiles
from coach.core.units import KG_PER_LB
from coach.services.plan_draft import plan_draft
from coach.services.racks import current_racks, racks_by_location
from coach.services.status import StatusResult, status
from coach.store import exercises
from coach.store.connection import Connection

NEXT_MONDAY = datetime.date(2026, 11, 2)
LAST_MONDAY = "2026-10-26"
TEMPLATE = "BAND-0001"
BAND = "band_pull_apart"
PULL_APART = a_line(BAND, sets=[{"count": 3, "reps": [10, 15], "rpe": 8}], start_load=30)
LADDER = a_line(
    BAND,
    sets=[{"count": 3, "reps": 5, "rpe": 8}],
    scheme={"name": "assistance_ladder", "rungs": [60, 45]},
    start_load=60,
)
KIT = kit_files()
STALE_KIT = dataclasses.replace(KIT, inventory_sha256="0" * 64)


def training(line: dict[str, Any]) -> Connection:
    conn = a_squat_program(a_session("lower", line))
    with conn:
        exercises.update(conn, BAND, {"hevy_template_id": TEMPLATE})
    return conn


def frozen_at(line: dict[str, Any], load: float) -> Connection:
    conn = training(line)
    a_frozen_prescription(
        conn,
        an_approved_plan(conn, LAST_MONDAY),
        "lower",
        LAST_MONDAY,
        BAND,
        set_groups=[{"type": "working", "count": 3, "load": load}],
        change="held",
    )
    return conn


def status_of(conn: Connection, kit: KitFiles) -> StatusResult:
    return status(
        conn,
        FixedClock(),
        engine_version="0.3.0",
        pin="0.3.0",
        hevy_on=False,
        exported={},
        units="lb",
        kits=(kit,),
        locations=a_banded_config().locations,
    )


def off_rack(result: StatusResult) -> list[Flag]:
    return [w for w in result.warnings if w.code == "frozen_load_off_rack"]


def test_a_plate_pool_location_with_bands_keeps_its_kit_racks() -> None:
    before = racks_by_location(a_config(), (KIT,), {"home"})["home"]
    after = racks_by_location(a_banded_config(), (KIT,), {"home"})["home"]

    assert {kind: after[kind] for kind in before} == before
    assert set(before) == {"barbell", "dumbbell", "kettlebell"}
    assert set(after) == {*before, "band"}


def test_stale_kit_tables_leave_the_band_list_as_the_locations_only_rack() -> None:
    assert set(current_racks(a_banded_config().locations, (STALE_KIT,), "lb")["home"]) == {"band"}


def test_a_logged_band_steps_up_to_the_next_band_the_location_lists() -> None:
    conn = training(PULL_APART)
    thirty = round(30 * KG_PER_LB, 4)
    a_logged_workout(conn, "h-1", LAST_MONDAY, (TEMPLATE, ((thirty, 15, 8),) * 3))

    drafted = plan_draft(
        conn, config=a_banded_config(), kits=(KIT,), clock=FixedClock(), week=NEXT_MONDAY
    )

    [line] = drafted.draft.sessions[0].lines
    assert line.groups[0].load is not None
    assert line.groups[0].load.amount == 40


@pytest.mark.parametrize("kit", [KIT, STALE_KIT], ids=["current", "stale"])
def test_a_frozen_band_the_list_does_not_hold_is_frozen_load_off_rack(kit: KitFiles) -> None:
    [flag] = off_rack(status_of(frozen_at(PULL_APART, 35), kit))

    assert (flag.params["line"], flag.params["frozen_load"]) == (BAND, 35)


def test_a_frozen_band_on_an_assistance_ladder_is_not_read_against_the_list() -> None:
    assert off_rack(status_of(frozen_at(LADDER, 45), KIT)) == []


def test_status_reports_the_kit_tables_of_a_location_with_bands_as_current() -> None:
    assert [kit.tables for kit in status_of(training(PULL_APART), KIT).kit] == ["current"]
