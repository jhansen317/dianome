from collections import defaultdict

import pytest

from dianome.solver import solve
from tests.conftest import make_test_input


@pytest.fixture
def small_result():
    data = make_test_input(num_students=10, num_rooms=2)
    return data, solve(data)


def test_basic_solve(small_result):
    """Solver produces a feasible schedule for a small input."""
    data, result = small_result
    assert result.solver_status in ("OPTIMAL", "FEASIBLE")
    assert len(result.entries) == 10


def test_no_time_overlap_same_room(small_result):
    """No two performances overlap in the same room."""
    _, result = small_result

    by_room = defaultdict(list)
    for entry in result.entries:
        by_room[entry.room.name].append(entry)

    for room_name, entries in by_room.items():
        entries.sort(key=lambda e: e.start_time)
        for i in range(len(entries) - 1):
            assert entries[i].end_time <= entries[i + 1].start_time, (
                f"Overlap in {room_name}: {entries[i].performance.student.name} "
                f"ends at {entries[i].end_time} but {entries[i+1].performance.student.name} "
                f"starts at {entries[i+1].start_time}"
            )


def test_families_together(small_result):
    """Family members should be in the same room."""
    data, result = small_result
    student_rooms = {e.performance.student.name: e.room.name for e in result.entries}

    for fid, members in data.families.items():
        rooms_used = {student_rooms[m] for m in members if m in student_rooms}
        assert len(rooms_used) == 1, f"Family {fid} split across {rooms_used}"


def test_accompanist_conflict_respected(small_result):
    """Accompanist shared by multiple students should never be double-booked."""
    data, result = small_result
    acc_entries = [e for e in result.entries if e.performance.accompanist]
    by_acc = defaultdict(list)
    for entry in acc_entries:
        by_acc[entry.performance.accompanist.name].append(entry)

    travel = data.settings.travel_time_min
    for acc_name, entries in by_acc.items():
        entries.sort(key=lambda e: e.start_time)
        for i in range(len(entries) - 1):
            e1, e2 = entries[i], entries[i + 1]
            if e1.room.name == e2.room.name:
                assert e1.end_time <= e2.start_time
            else:
                gap = (e2.start_time - e1.end_time).total_seconds() / 60
                assert gap >= travel, (
                    f"Accompanist {acc_name} has {gap}min gap between rooms "
                    f"({e1.room.name} -> {e2.room.name}), need {travel}min"
                )
