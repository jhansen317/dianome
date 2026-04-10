from __future__ import annotations

from datetime import date, time, datetime, timedelta
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Role(str, Enum):
    STUDENT = "Student"
    TEACHER = "Teacher"
    ACCOMPANIST = "Accompanist"
    FAMILY = "Family"


class Person(BaseModel):
    name: str
    role: Role
    family_id: str | None = None

    def __hash__(self) -> int:
        return hash(self.name)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Person):
            return NotImplemented
        return self.name == other.name


class Performance(BaseModel):
    student: Person
    teacher: Person
    instrument: str
    pieces: list[str]
    duration_minutes: float
    accompanist: Person | None = None
    requested_start: time | None = None
    requested_room: str | None = None
    program: str | None = None

    @property
    def id(self) -> str:
        return self.student.name

    def involved_persons(self) -> list[Person]:
        persons = [self.student]
        if self.accompanist:
            persons.append(self.accompanist)
        return persons


class Room(BaseModel):
    name: str
    available_from: time
    available_until: time
    has_piano: bool = False


class Settings(BaseModel):
    event_date: date
    travel_time_min: int = 5
    changeover_time_min: int = 2
    block_duration_min: int = 60
    block_break_min: int = 10
    max_solver_time_sec: int = 120


class ScheduleEntry(BaseModel):
    performance: Performance
    room: Room
    start_time: datetime
    end_time: datetime
    block_number: int = 0


class Schedule(BaseModel):
    entries: list[ScheduleEntry]
    warnings: list[str] = Field(default_factory=list)
    solver_status: str = ""
    stats: dict[str, object] = Field(default_factory=dict)


class RecitalInput(BaseModel):
    performances: list[Performance]
    rooms: list[Room]
    settings: Settings
    teachers: dict[str, Person] = Field(default_factory=dict)
    families: dict[str, list[str]] = Field(default_factory=dict)


# --- Time utility functions ---

def time_to_minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def minutes_to_time(minutes: int) -> time:
    return time(hour=minutes // 60, minute=minutes % 60)


def compute_block_boundaries(
    room: Room, block_duration: int, block_break: int
) -> list[tuple[int, int]]:
    """Return list of (start_tick, end_tick) for each block in a room."""
    room_start = time_to_minutes(room.available_from)
    room_end = time_to_minutes(room.available_until)
    blocks = []
    cursor = room_start
    while cursor + block_duration <= room_end:
        blocks.append((cursor, cursor + block_duration))
        cursor += block_duration + block_break
    # If there's remaining time that doesn't fill a full block, add a shorter block
    if cursor < room_end and (not blocks or cursor > blocks[-1][1]):
        blocks.append((cursor, room_end))
    return blocks
