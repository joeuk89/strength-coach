"""The athlete's Hevy notes, shown word for word and never interpreted (docs/spec/check-in.md,
"Hevy notes")."""

from collections.abc import Container, Iterable, Mapping
from dataclasses import dataclass, field

NO_EXERCISE_NOTES: Mapping[str, str] = {}


@dataclass(frozen=True)
class ExerciseNote:
    """A note stored on one of an exercise's sets. `exercise` is the library's id, or the Hevy
    title of one no Exercise carries."""

    workout_id: str
    exercise: str
    text: str


@dataclass(frozen=True)
class HevyNotes:
    """The current workouts' notes, by workout id and then by exercise."""

    workouts: Mapping[str, str] = field(default_factory=dict[str, str])
    exercises: Mapping[str, Mapping[str, str]] = field(default_factory=dict[str, Mapping[str, str]])

    def on_workout(self, workout_id: str) -> str | None:
        return self.workouts.get(workout_id)

    def on_exercises(self, workout_id: str) -> Mapping[str, str]:
        return self.exercises.get(workout_id, NO_EXERCISE_NOTES)

    def on_exercise(self, workout_id: str, exercise_id: str) -> str | None:
        return self.on_exercises(workout_id).get(exercise_id)


def hevy_notes(
    workouts: Mapping[str, str], exercises: Iterable[ExerciseNote], pushed: Container[str]
) -> HevyNotes:
    """A note equal to one the plan pushed is left out, white space at its ends aside; one the
    athlete added to is kept whole. An exercise holding several notes, as when it is entered
    twice, shows each on its own line."""
    found: dict[str, dict[str, str]] = {}
    for note in exercises:
        typed = note.text.strip()
        if not typed or typed in pushed:
            continue
        notes = found.setdefault(note.workout_id, {})
        earlier = notes.get(note.exercise)
        notes[note.exercise] = note.text if earlier is None else f"{earlier}\n{note.text}"
    return HevyNotes({id_: text for id_, text in workouts.items() if text.strip()}, found)
