from coach.cli.declaration import Declaration, Example, InInstance, InstanceCall, Json, Outcome
from coach.cli.instance import open_instance_store
from coach.cli.pull import PULL_SCHEMA
from coach.core.phase_trend import RATE_UNITS
from coach.core.progress import NOTHING_LATELY, LineHistory
from coach.core.progress_facts import progress_facts
from coach.core.registries.ledger import STALL_STEPS
from coach.services.progress import progress


def run(call: InstanceCall) -> Outcome:
    with open_instance_store(call.instance) as conn:
        found = progress(
            conn,
            on=call.clock.today(),
            units=call.instance.units,
            bodyweight_units=call.instance.bodyweight_units,
            full=call.full,
            zone=call.clock.zone,
        )
    result: Json = progress_facts(found)
    if call.full:
        result["history"] = [_history(h) for h in found.history]
    return Outcome(result, warnings=found.signals)


def _history(line: LineHistory) -> Json:
    return {
        "exercise": line.exercise_id,
        "session": line.session_id,
        "exposures": [
            {"date": day.isoformat(), "sets": [[load, reps] for load, reps in sets]}
            for day, sets in line.exposures
        ],
    }


NEXT_STEP_SCHEMA: Json = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "text": {"type": "string"},
        "condition": {"type": "object"},
        "set_on": {"type": "string", "format": "date"},
        "met": {
            "description": "the first day the condition held since it was set; a target's is the "
            "day the lift first reached it",
            "type": ["string", "null"],
            "format": "date",
        },
        "value": {"description": "what met it", "type": ["object", "null"]},
        "to_go": {
            "description": "rungs, load, reps, load and reps together, multiple or "
            "bodyweight to go; null once met",
            "type": ["object", "null"],
        },
        "unmeasured": {
            "description": "why the engine cannot tell; line_gone when a later version took the "
            "line or its ladder out",
            "enum": ["athletes_word", "line_gone", "manual_rung", "not_enough_logged", None],
        },
    },
}
NULLABLE_NUMBER: Json = {"type": ["number", "null"]}
LEVEL_SET: Json = {
    "date": {"type": "string", "format": "date"},
    "load": NULLABLE_NUMBER,
    "reps": {"type": "integer"},
    "load_mode": {
        "description": "null for bodyweight alone; on assisted, less load is the better set",
        "type": ["string", "null"],
    },
}
STALL_PROPERTIES: Json = {
    "opened": {"type": "string", "format": "date"},
    "state": {
        "description": "falling: the streak ends on a lower e1RM than it starts on; holding: not "
        "falling, in a deficit, so no step is next",
        "enum": ["flat", "falling", "holding"],
    },
    "steps": {
        "type": "array",
        "description": "the stall steps taken in this stall, oldest first",
        "items": {
            "type": "object",
            "properties": {
                "step": {"enum": list(STALL_STEPS.names())},
                "date": {"type": "string", "format": "date"},
            },
        },
    },
    "next": {
        "description": "the stall step that comes next, the day it is due from and whether that "
        "day has come; null while holding and once the last step is taken",
        "type": ["object", "null"],
        "properties": {
            "step": {"enum": list(STALL_STEPS.names())},
            "from": {"type": "string", "format": "date"},
            "due": {"type": "boolean"},
        },
    },
}

DECLARATION = Declaration(
    name="progress",
    summary=(
        "The block-boundary report: per priority lift the e1RM now and at the end of each of "
        "the last three closed Blocks, its change over the closed Block and over those three, "
        "the best set, the stall streak and resets under the current scheme and any cadence "
        "signal, and on a stalled one whether it is flat, falling or holding and the stall step "
        "that comes next; every stall step taken, with its date and reason; each milestone's "
        "reached date, what is to go or why that is not computable, the date it counts from, and "
        "its lift's all-time best set beside the current level; each open next step with the "
        "day its condition was first met or what is to go; each ladder line's standing "
        "rung, its exposures toward the criterion and whether it is met; hard sets by muscle and "
        "priority lift for each week of the closed Block against target; core adherence and "
        "misses by tag; the Phase and its 14-day bodyweight trend; the Goal with its `why` "
        "verbatim. --full adds each line's history since the closed Block opened. Open cadence "
        "signals come in warnings[], each carrying the moves a version may make."
    ),
    writes="store",
    pulls_first=True,
    output={
        "type": "object",
        "properties": {
            "pull": PULL_SCHEMA,
            "block": {
                "description": "the newest closed Block, or null before one closes",
                "type": ["object", "null"],
                "properties": {
                    "id": {"type": "string"},
                    "start": {"type": "string", "format": "date"},
                    "end": {"type": "string", "format": "date"},
                },
            },
            "priority_lifts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "exercise": {"type": "string"},
                        "scheme": {"type": ["string", "null"]},
                        "e1rm_now": NULLABLE_NUMBER,
                        "e1rm_by_block": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "block": {"type": "string"},
                                    "e1rm": NULLABLE_NUMBER,
                                },
                            },
                        },
                        "change_over_block": NULLABLE_NUMBER,
                        "change_over_three": NULLABLE_NUMBER,
                        "best": {"type": ["object", "null"]},
                        "stall_streak": {"type": "integer"},
                        "stall": {
                            "description": "the open stall, or null",
                            "type": ["object", "null"],
                            "properties": STALL_PROPERTIES,
                        },
                        "resets": {"type": "integer"},
                        "signal": {"enum": ["cadence_slow", "cadence_fast", None]},
                    },
                },
            },
            "stall_steps": {
                "type": "array",
                "description": "every stall step taken, on any lift and in any stall, oldest first",
                "items": {
                    "type": "object",
                    "properties": {
                        "exercise": {"type": "string"},
                        "step": {"enum": list(STALL_STEPS.names())},
                        "date": {"type": "string", "format": "date"},
                        "because": {"type": "string"},
                        "text": {"type": "string"},
                        "this_stall": {
                            "description": "taken in the stall now open on the lift",
                            "type": "boolean",
                        },
                    },
                },
            },
            "milestones": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "exercise": {"type": "string"},
                        "target": {"type": "object"},
                        "counts_from": {
                            "description": "only exposures on or after it count; null is all "
                            "history",
                            "type": ["string", "null"],
                            "format": "date",
                        },
                        "reached": {"type": ["string", "null"], "format": "date"},
                        "to_go": {
                            "description": "load, reps, load and reps together, or multiple to go; "
                            "null once reached; `not computable` with a reason",
                            "type": ["object", "string", "null"],
                        },
                        "reason": {
                            "description": "why it is not computable, or null",
                            "type": ["object", "null"],
                            "properties": {
                                "code": {
                                    "enum": ["no_history", "no_e1rm", "not_enough_weigh_ins"],
                                },
                                "message": {"type": "string"},
                            },
                        },
                        "last": {
                            "description": "on one not computable, what was left to go on the "
                            "newest exposure it could be computed on: a past figure, never "
                            "today's; null where there is none",
                            "type": ["object", "null"],
                            "properties": {
                                "to_go": {"type": "object"},
                                "date": {"type": "string", "format": "date"},
                            },
                        },
                        "best": {
                            "description": "the lift's all-time best set, whatever counts_from "
                            "says; null where none is logged",
                            "type": ["object", "null"],
                            "properties": LEVEL_SET,
                        },
                        "current": {
                            "description": "the lift's best set in the live e1RM's window; null "
                            f"when it equals the best; `{NOTHING_LATELY}` when it is empty",
                            "type": ["object", "string", "null"],
                            "properties": LEVEL_SET,
                        },
                    },
                },
            },
            "next_steps": {
                "type": "array",
                "description": "every open follow-up with a condition",
                "items": NEXT_STEP_SCHEMA,
            },
            "ladders": {
                "type": "array",
                "description": (
                    "every exercise_ladder line on its standing rung, as the check-in card shows it"
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "session": {"type": "string"},
                        "line": {"type": "string"},
                        "rung": {"type": "integer"},
                        "exercise": {"type": "string"},
                        "rungs": {"type": "integer"},
                        "exposures": {"type": "integer"},
                        "needed": {
                            "description": "null on a manual rung: the athlete's word",
                            "type": ["integer", "null"],
                        },
                        "met": {"type": "boolean"},
                        "held": {
                            "description": (
                                "an acknowledgement or leave_warning leaves rung_met or ladder_top"
                            ),
                            "type": "boolean",
                        },
                        "next": {"type": ["string", "null"]},
                        "label": {"type": "string"},
                        "next_label": {"type": ["string", "null"]},
                    },
                },
            },
            "dose": {
                "type": "object",
                "properties": {
                    "target": {"type": "object"},
                    "weeks": {"type": "array", "items": {"type": "object"}},
                },
            },
            "adherence": {"type": ["object", "null"]},
            "phase": {
                "type": ["object", "null"],
                "properties": {
                    "kind": {"type": "string"},
                    "target_rate": {"type": "number"},
                    "observed_rate": NULLABLE_NUMBER,
                    "rate_units": {"const": RATE_UNITS},
                    "until": {"type": "object"},
                    "met": {"type": "boolean"},
                },
            },
            "goal": {
                "type": ["object", "null"],
                "properties": {
                    "kind": {"type": "string"},
                    "adopted": {"type": "string", "format": "date"},
                    "why": {"type": "string"},
                },
            },
            "history": {
                "description": "with --full only: each line's exposures since the Block opened",
                "type": "array",
                "items": {"type": "object"},
            },
        },
        "required": [
            "block",
            "priority_lifts",
            "stall_steps",
            "milestones",
            "next_steps",
            "dose",
            "adherence",
            "phase",
            "goal",
        ],
    },
    run=InInstance(run),
    examples=(
        Example(("progress",), "Where the athlete stands against the Goal."),
        Example(("progress", "--full"), "The same with each line's history."),
    ),
)
