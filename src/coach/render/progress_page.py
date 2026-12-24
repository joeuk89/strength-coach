"""`coach progress` as a page (docs/spec/goals.md, "`coach progress`")."""

import re
from collections.abc import Mapping

from coach.core.config import Units
from coach.core.flag import Flag
from coach.core.pages import PageNames
from coach.core.progress import NOTHING_LATELY, BestSet, LiftLevel, MilestoneRead, Progress
from coach.core.registries.ledger import STALL_STEPS
from coach.core.registries.program import MUSCLES
from coach.core.registries.registry import title_of
from coach.core.registries.schemes import CADENCE_SIGNALS, SCHEMES
from coach.core.stall_steps import StallRead, StallState
from coach.render.markdown import (
    MANUAL_CLIMB,
    bullets,
    cell,
    marked_rung,
    page,
    rn_link,
    section,
    table,
)
from coach.render.next_steps import condition_text, target_text, to_go_text

PER_MUSCLE = "per_muscle"
STALL_STATES: Mapping[StallState, str] = {
    "flat": "flat",
    "falling": "falling",
    "holding": "holding in a deficit",
}
SCHEME_CODE = re.compile(r"\b(?:" + "|".join(SCHEMES.names()) + r")\b")


def progress_page(
    report: Progress, *, names: PageNames, units: Units, bodyweight_units: Units, pin: str
) -> str:
    block = report.block
    intro = (
        f"The closed Block ran from {block.start.isoformat()} to {block.end.isoformat()}."
        if block
        else "No Block has closed yet."
    )
    return page(
        "Progress",
        intro,
        section(
            f"Priority lifts ({units})",
            table(
                [
                    "lift",
                    "scheme",
                    "e1RM now",
                    "change over the block",
                    "change over three",
                    "best set",
                    "stall streak",
                    "resets",
                    "signal",
                ],
                [
                    [
                        names.exercise(lift.exercise_id),
                        None if lift.scheme is None else title_of(SCHEMES, lift.scheme),
                        lift.e1rm_now,
                        lift.change_over_block,
                        lift.change_over_three,
                        None
                        if lift.best is None
                        else f"{cell(lift.best.load)} × {lift.best.reps} on {lift.best.date}",
                        lift.stall_streak,
                        lift.resets,
                        None if lift.signal is None else title_of(CADENCE_SIGNALS, lift.signal),
                    ]
                    for lift in report.lifts
                ],
            ),
        ),
        section("Stall steps", _stall_steps(report, names)),
        section(
            "Milestones",
            table(
                [
                    "lift",
                    "target",
                    "counts from",
                    "reached",
                    "to go",
                    "best set",
                    "current level",
                ],
                [
                    [
                        names.exercise(m.milestone.exercise),
                        target_text(m.milestone.target),
                        m.milestone.counts_from or "all history",
                        m.reached.isoformat() if m.reached else None,
                        _milestone_to_go(m),
                        _set(report.milestone_levels[m.milestone.exercise].best),
                        _current(report.milestone_levels[m.milestone.exercise]),
                    ]
                    for m in report.milestones
                ],
            ),
        ),
        section(
            f"Next steps ({units}, bodyweight {bodyweight_units})",
            table(
                ["next step", "waits for", "met", "to go"],
                [
                    [
                        step.text,
                        condition_text(step.condition, names),
                        step.read.met.isoformat() if step.read.met else None,
                        to_go_text(step.describe()),
                    ]
                    for step in report.next_steps
                ],
            ),
        ),
        section(
            "Ladders",
            table(
                [
                    "line",
                    "standing exercise",
                    "rungs",
                    "exposures toward the criterion",
                    "met",
                    "held",
                ],
                [
                    [
                        f"{names.session(r.line.session_id)}: {names.exercise(r.line.exercise)}",
                        names.exercise(r.exercise),
                        "<br>".join(
                            marked_rung(label, standing=index == r.rung)
                            for index, label in enumerate(r.labels, start=1)
                        ),
                        MANUAL_CLIMB if r.needed is None else f"{r.exposures} of {r.needed}",
                        r.met,
                        r.held,
                    ]
                    for r in report.ladders
                ],
            ),
        ),
        section(
            "Dose",
            "\n\n".join(
                part
                for part in (
                    table(
                        ["week", "kind", "muscles", "priority lifts"],
                        [
                            [
                                w.monday.isoformat(),
                                w.kind,
                                _muscles(w.muscles),
                                _named(w.lifts, names),
                            ]
                            for w in report.dose
                        ],
                    ),
                    _dose_target(report.dose_target, names),
                )
                if part
            ),
        ),
        section(
            "Adherence",
            ""
            if report.adherence is None
            else bullets(
                [
                    f"core sessions trained: {report.adherence.core_trained} of "
                    f"{report.adherence.core_planned}",
                    f"optional sessions trained: {report.adherence.optional_trained}",
                    f"misses by tag: {cell(report.adherence.misses) or 'none'}",
                ]
            ),
        ),
        section(
            "Phase",
            ""
            if report.phase is None
            else bullets(
                [
                    f"kind: {report.phase.kind}",
                    f"target rate: {cell(report.phase.target_rate)} % of bodyweight a week",
                    f"14-day trend: {cell(report.phase.observed_rate)} % of bodyweight a week",
                    f"until: {cell(report.phase.until)} ({bodyweight_units})",
                    f"met: {cell(report.phase.met)}",
                ]
            ),
        ),
        section(
            "Goal",
            ""
            if report.goal is None
            else f"{report.goal.kind}, adopted {report.goal.adopted}.\n\n{report.goal.why}",
        ),
        section("Signals", bullets([_signal(s, names, pin) for s in report.signals])),
    )


def _current(level: LiftLevel) -> str:
    if level.now is None:
        return NOTHING_LATELY
    return _set(level.now) if level.below_best else "as the best set"


def _set(best: BestSet | None) -> str:
    if best is None:
        return cell(None)
    mode = f" {best.load_mode}" if best.load_mode in ("assisted", "band") else ""
    return f"{cell(best.load)}{mode} × {best.reps} on {best.date}"


def _milestone_to_go(read: MilestoneRead) -> str:
    if read.reason is None:
        return cell(read.to_go)
    text = f"not computable: {read.reason.message}"
    if read.last is None:
        return text
    return f"{text}. Last computed on {read.last.date}: {cell(read.last.to_go)} to go"


def _stall_steps(report: Progress, names: PageNames) -> str:
    stalled = [
        _stall(names.exercise(lift.exercise_id), lift.stall)
        for lift in report.lifts
        if lift.stall is not None
    ]
    taken = table(
        ["lift", "step", "date", "because", "text", "this stall"],
        [
            [
                names.exercise(s.exercise_id),
                title_of(STALL_STEPS, s.step),
                s.on.isoformat(),
                s.because,
                s.text,
                report.in_open_stall(s),
            ]
            for s in report.stall_steps
        ],
    )
    return "\n\n".join(part for part in (bullets(stalled), taken) if part)


def _stall(lift: str, read: StallRead) -> str:
    text = f"{lift}: {STALL_STATES[read.state]}, stalled since {read.stall.opened.isoformat()}"
    if read.next is None:
        return f"{text}; no step is next"
    step = title_of(STALL_STEPS, read.next.step)
    return f"{text}; next, from {read.next.due_from.isoformat()}: {step}"


def _named(by_exercise: Mapping[str, int], names: PageNames) -> str:
    """Pairs, not a renamed mapping: two exercises can share a name and each keeps its figure."""
    return ", ".join(f"{names.exercise(id_)} {cell(n)}" for id_, n in by_exercise.items())


def _muscles(by_muscle: Mapping[str, float]) -> str:
    return ", ".join(f"{title_of(MUSCLES, m)} {cell(n)}" for m, n in by_muscle.items())


def _dose_target(target: Mapping[str, int], names: PageNames) -> str:
    """The muscle target sits under `per_muscle` beside the priority lifts' targets."""
    if not target:
        return ""
    lifts = {key: n for key, n in target.items() if key != PER_MUSCLE}
    parts = [f"per muscle {cell(target[PER_MUSCLE])}"] if PER_MUSCLE in target else []
    if lifts:
        parts.append(_named(lifts, names))
    return f"Target: {', '.join(parts)}."


def _signal(flag: Flag, names: PageNames, pin: str) -> str:
    """A cadence signal's message opens with the exercise its scope names and names schemes by
    their codes."""
    exercise = str(flag.scope.exercise_id)
    message = SCHEME_CODE.sub(
        lambda found: title_of(SCHEMES, found[0]),
        flag.message.replace(exercise, names.exercise(exercise), 1),
    )
    text = f"{flag.severity}, {title_of(CADENCE_SIGNALS, flag.code)}: {message}"
    return f"{text} ({rn_link(flag.rn, pin)})" if flag.rn else text
