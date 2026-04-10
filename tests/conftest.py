from datetime import date, time

from dianome.models import Performance, Person, RecitalInput, Role, Room, Settings


def make_test_input(
    num_students: int = 10,
    num_rooms: int = 2,
    families: dict[str, list[str]] | None = None,
) -> RecitalInput:
    """Build a small RecitalInput for testing."""
    teachers = [
        Person(name="Teacher A", role=Role.TEACHER),
        Person(name="Teacher B", role=Role.TEACHER),
    ]
    accompanist = Person(name="Accompanist 1", role=Role.ACCOMPANIST)

    performances = []
    for i in range(num_students):
        teacher = teachers[i % len(teachers)]
        fid = None
        # Students 0-1 are siblings, 2-3 are siblings
        if i in (0, 1):
            fid = "family_1"
        elif i in (2, 3):
            fid = "family_2"

        performances.append(Performance(
            student=Person(name=f"Student {i}", role=Role.STUDENT, family_id=fid),
            teacher=teacher,
            instrument="Piano" if i % 3 == 0 else "Violin",
            pieces=[f"Piece {i}a", f"Piece {i}b"],
            duration_minutes=5.0,
            accompanist=accompanist if i % 2 == 0 else None,
        ))

    rooms = [
        Room(name=f"Room {chr(65 + r)}", available_from=time(9, 0), available_until=time(12, 0), has_piano=True)
        for r in range(num_rooms)
    ]

    settings = Settings(
        event_date=date(2026, 6, 15),
        travel_time_min=5,
        changeover_time_min=2,
        block_duration_min=60,
        block_break_min=10,
        max_solver_time_sec=30,
    )

    fam_map = {"family_1": ["Student 0", "Student 1"], "family_2": ["Student 2", "Student 3"]}

    return RecitalInput(
        performances=performances,
        rooms=rooms,
        settings=settings,
        teachers={t.name: t for t in teachers},
        families=fam_map,
    )
