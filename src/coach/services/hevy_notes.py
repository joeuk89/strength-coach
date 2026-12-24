from coach.core.config import Units
from coach.core.hevy_notes import ExerciseNote, HevyNotes, hevy_notes
from coach.services.projections import pushed_notes
from coach.store import exercises, workouts
from coach.store.connection import Connection


def read_hevy_notes(conn: Connection, units: Units) -> HevyNotes:
    """Read from the raw sets: Hevy's exercise note sits on the first, often a warm-up, which no
    Exposure keeps."""
    library = exercises.library(conn)
    notes = [
        ExerciseNote(
            n.workout_id,
            library[n.hevy_template_id].exercise_id
            if n.hevy_template_id in library
            else n.hevy_title or str(n.hevy_template_id),
            n.note,
        )
        for n in workouts.set_notes(conn)
    ]
    pushed = pushed_notes(conn, units) if notes else frozenset[str]()
    return hevy_notes(workouts.workout_notes(conn), notes, pushed)
