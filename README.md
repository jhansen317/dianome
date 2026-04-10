# Dianome

*Dianome* (διανομή, dee-ah-noh-MEE) means "distribution" or "apportionment."

A recital scheduling tool for music schools. Takes a spreadsheet of students, teachers, instruments, and accompanists, then produces an optimized recital-day schedule across multiple simultaneous rooms.

Uses [Google OR-Tools CP-SAT](https://developers.google.com/optimization) to solve the scheduling problem with hard and soft constraints.

## Installation

Requires Python 3.11+.

```bash
# Clone and install
git clone https://github.com/jhansen317/dianome
cd dianome
uv venv && uv pip install -e ".[dev]"
```

Or without uv:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Quick Start

### 1. Generate an input template

If you have an existing student roster CSV (exported from your school management system):

```bash
dianome template input.xlsx --from-roster "All Students 2025-26 - Contact.csv"
```

This pre-fills student names, guardians, teachers, and instruments. Or generate a blank template:

```bash
dianome template input.xlsx
```

### 2. Fill in the recital-specific data

Open `input.xlsx` in Excel/Google Sheets and complete the four sheets (details below).

### 3. Run the scheduler

```bash
dianome schedule input.xlsx -o recital_schedule.xlsx
```

Options:
- `-o PATH` -- output file (default: `<input>_schedule.xlsx`)
- `-t SECONDS` -- override solver time limit (default: 120s)
- `-v` -- verbose solver output

## Input Workbook Format

The input is a single `.xlsx` file with four sheets:

### Sheet: Students

Each row is one student performing in the recital.

| Column | Required | Description |
|---|---|---|
| `student_name` | yes | Student's full name |
| `guardian` | yes | Parent/guardian name (used to infer family groupings) |
| `family_id` | no | Explicit family group ID (overrides guardian-based inference) |
| `teacher` | yes | Teacher's last name (e.g., "Coogan") |
| `instrument` | yes | e.g., "Piano", "Violin", "Cello" |
| `program` | no | e.g., "Suzuki Piano", "Traditional Strings" |
| `accompanist` | no | Name of accompanist (must match a name in People sheet or another student) |
| `pieces` | yes | Semicolon-separated list of pieces (e.g., "Sonatina in C; Minuet in G") |
| `duration_min` | yes | Total performance time in minutes |
| `requested_time` | no | Hard constraint -- exact start time in "HH:MM" format (e.g., "10:00") |
| `requested_room` | no | Hard constraint -- must perform in this room |

**Family inference:** Students sharing the same `guardian` value are automatically grouped as a family. Use the `family_id` column to override this (e.g., for blended families or to link a teacher-parent to their children).

### Sheet: People

Non-student participants: teachers, external accompanists, family members who need scheduling consideration.

| Column | Required | Description |
|---|---|---|
| `name` | yes | Person's name (must match references in Students sheet) |
| `role` | yes | "Teacher" or "Accompanist" |
| `family_id` | no | Links this person to a student family group |
| `available_from` | no | Earliest available time ("HH:MM") |
| `available_until` | no | Latest available time ("HH:MM") |

Teachers referenced in the Students sheet who are *not* listed here are auto-created. You only need to add teachers here if you want to set a `family_id` or availability window.

### Sheet: Rooms

| Column | Required | Description |
|---|---|---|
| `room_name` | yes | e.g., "Recital Hall A" |
| `available_from` | yes | Room opens at ("HH:MM") |
| `available_until` | yes | Room closes at ("HH:MM") |
| `has_piano` | no | "yes" or "no" -- piano students are only assigned to rooms with a piano |

### Sheet: Settings

Key-value pairs (two columns: `setting` and `value`):

| Setting | Default | Description |
|---|---|---|
| `event_date` | *(required)* | Date of the recital (e.g., "2026-06-15") |
| `travel_time_min` | 5 | Minutes buffer for someone to move between rooms |
| `changeover_time_min` | 2 | Gap between consecutive performances in the same room |
| `block_duration_min` | 60 | Target length of a recital block (used for output grouping) |
| `block_break_min` | 10 | Intermission length between blocks in output |
| `max_solver_time_sec` | 120 | Maximum time the solver will run before returning best solution found |

## Constraints

### Hard constraints (always enforced)

1. **No double-booking:** A person cannot be in two rooms at once. If someone finishes playing in one room and needs to be in another, there is a configurable travel buffer (`travel_time_min`).
2. **Time requests honored:** Students with a `requested_time` are placed at exactly that time. Students with a `requested_room` are placed in that room.
3. **Room availability:** Performances fit within each room's open/close window.
4. **No overlap:** No two performances overlap in the same room (with changeover gaps).
5. **Piano rooms:** Piano students are only scheduled in rooms marked `has_piano = yes`.

### Soft constraints (optimized in priority order)

The solver minimizes violations using a weighted objective. Higher-priority constraints are weighted 100x more than the next level, so they are never sacrificed for lower-priority improvements.

1. **Families together (highest priority):** Siblings and family members are placed in the same room so families can watch all their children without moving.
2. **Teachers at their students' recitals:** A teacher's students are grouped in the same room so the teacher can be present for all of them.
3. **Accompanist room stability (lowest priority):** Accompanists who play for multiple students are kept in one room to minimize moving.

## Output

The output workbook contains:

- **Overview** -- all performances sorted by time, color-coded by room
- **Room sheets** (e.g., "Room - Recital Hall A") -- per-room schedule with block groupings and intermission markers
- **Warnings** -- any split families, solver status notes
- **Statistics** -- summary metrics (families kept together, teacher coverage, solve time, etc.)

## Example

Here is a minimal working example. Create a file `example_input.xlsx` with these four sheets:

**Students:**

| student_name | guardian | family_id | teacher | instrument | program | accompanist | pieces | duration_min | requested_time | requested_room |
|---|---|---|---|---|---|---|---|---|---|---|
| Alice Smith | Jane Smith | | Coogan | Piano | Suzuki Piano | Mrs. Davis | Sonatina in C; Minuet in G | 8 | | |
| Bob Smith | Jane Smith | | Englert | Violin | Suzuki Strings | Mrs. Davis | Concerto mvt 1 | 6 | | |
| Carol Jones | Mary Jones | | Coogan | Piano | Traditional | Mr. Adams | Nocturne Op. 9; Waltz in B | 10 | | |
| Dan Jones | Mary Jones | | Evans | Cello | Suzuki Strings | Mr. Adams | Suite No. 1 Prelude | 7 | | |
| Eve Brown | Tom Brown | | Englert | Violin | Traditional | Mrs. Davis | Meditation from Thais | 5 | | |
| Iris Kim | Sue Kim | | Coogan | Piano | Traditional | | Fur Elise | 5 | 10:00 | |

Alice and Bob Smith share a guardian, so they are automatically treated as siblings. Same for Carol and Dan Jones. Iris Kim has a hard time request of 10:00 AM.

**People:**

| name | role | family_id | available_from | available_until |
|---|---|---|---|---|
| Mrs. Davis | Accompanist | | 9:00 | 12:00 |
| Mr. Adams | Accompanist | | 9:00 | 12:00 |
| Coogan | Teacher | | 9:00 | 12:00 |
| Englert | Teacher | | 9:00 | 12:00 |
| Evans | Teacher | | 9:00 | 12:00 |

**Rooms:**

| room_name | available_from | available_until | has_piano |
|---|---|---|---|
| Recital Hall A | 9:00 | 12:00 | yes |
| Room B | 9:00 | 12:00 | no |

**Settings:**

| setting | value |
|---|---|
| event_date | 2026-06-15 |
| travel_time_min | 5 |
| changeover_time_min | 2 |
| block_duration_min | 60 |
| block_break_min | 10 |
| max_solver_time_sec | 30 |

Run:

```bash
dianome schedule example_input.xlsx -o schedule.xlsx
```

Expected output:

```
Reading input from example_input.xlsx...
  6 performances, 2 rooms, 2 families
Solving...
Writing schedule to schedule.xlsx...

Done! Status: OPTIMAL
  total_performances: 6
  rooms_used: 2
  families_together: 2/2
  teachers_in_single_room: 3/3
  accompanist_room_changes: 0
  solver_status: OPTIMAL
  solve_time_sec: 0.02
  objective_value: 0.0
```

The Smith siblings and Jones siblings will be in the same room. Piano students (Alice, Carol, Iris) will be in Recital Hall A (the room with a piano). Iris Kim will start at exactly 10:00 AM.

## Development

```bash
# Run tests
pytest tests/ -v

# Install in dev mode
uv pip install -e ".[dev]"
```

## Roster CSV Format

The `--from-roster` option expects a CSV with these columns (as exported from typical school management systems):

| Column | Maps to |
|---|---|
| `Guardian/Adult` | `guardian` |
| `Student` | `student_name` |
| `Teacher` | `teacher` |
| `Instrument` | `instrument` (auto-normalized: "PIANO" -> "Piano", "Voilin" -> "Violin") |
| `Program` | `program` |

All other columns (Email, Phone, Address, etc.) are ignored.
