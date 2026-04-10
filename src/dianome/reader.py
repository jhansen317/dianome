from __future__ import annotations

import csv
import re
from datetime import date, time
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from .models import (
    Performance,
    Person,
    RecitalInput,
    Role,
    Room,
    Settings,
    time_to_minutes,
)

HEADER_FILL = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True)


class InputValidationError(Exception):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__(f"{len(errors)} validation error(s):\n" + "\n".join(f"  - {e}" for e in errors))


def _normalize_instrument(raw: str) -> str:
    mapping = {
        "piano": "Piano",
        "violin": "Violin",
        "voilin": "Violin",
        "viola": "Viola",
        "cello": "Cello",
        "guitar": "Guitar",
        "flute": "Flute",
        "voice": "Voice",
        "bass": "Bass",
        "alto sax": "Alto Sax",
        "saxophone": "Saxophone",
        "tenor saxophone": "Tenor Saxophone",
    }
    return mapping.get(raw.strip().lower(), raw.strip().title())


def _parse_time(raw: str) -> time | None:
    raw = raw.strip()
    if not raw:
        return None
    for fmt in ("%H:%M", "%I:%M %p", "%I:%M%p"):
        try:
            from datetime import datetime as dt
            return dt.strptime(raw, fmt).time()
        except ValueError:
            continue
    return None


def _parse_bool(raw: str) -> bool:
    return raw.strip().lower() in ("yes", "true", "1", "y")


# --- CSV roster import ---

def read_roster_csv(path: Path) -> list[dict[str, str]]:
    """Read the school roster CSV and return normalized row dicts."""
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            student = (row.get("Student") or "").strip()
            if not student:
                continue
            rows.append({
                "student_name": student,
                "guardian": (row.get("Guardian/Adult") or "").strip(),
                "teacher": (row.get("Teacher") or "").strip(),
                "instrument": _normalize_instrument(row.get("Instrument") or ""),
                "program": (row.get("Program") or "").strip(),
            })
    return rows


def generate_template(output_path: Path, roster_path: Path | None = None) -> None:
    """Generate an input workbook template, optionally pre-filled from a roster CSV."""
    wb = Workbook()

    # --- Students sheet ---
    ws_students = wb.active
    ws_students.title = "Students"
    student_headers = [
        "student_name", "guardian", "family_id", "teacher", "instrument",
        "program", "accompanist", "pieces", "duration_min",
        "requested_time", "requested_room",
    ]
    for col_idx, header in enumerate(student_headers, 1):
        cell = ws_students.cell(row=1, column=col_idx, value=header)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center")
    # Column widths
    widths = [25, 25, 12, 15, 15, 20, 25, 40, 12, 15, 15]
    for i, w in enumerate(widths, 1):
        ws_students.column_dimensions[get_column_letter(i)].width = w
    ws_students.freeze_panes = "A2"

    if roster_path:
        roster_rows = read_roster_csv(roster_path)
        for row_idx, row in enumerate(roster_rows, 2):
            ws_students.cell(row=row_idx, column=1, value=row["student_name"])
            ws_students.cell(row=row_idx, column=2, value=row["guardian"])
            ws_students.cell(row=row_idx, column=4, value=row["teacher"])
            ws_students.cell(row=row_idx, column=5, value=row["instrument"])
            ws_students.cell(row=row_idx, column=6, value=row["program"])

    # --- People sheet ---
    ws_people = wb.create_sheet("People")
    people_headers = ["name", "role", "family_id", "available_from", "available_until"]
    for col_idx, header in enumerate(people_headers, 1):
        cell = ws_people.cell(row=1, column=col_idx, value=header)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center")
    for i, w in enumerate([25, 15, 12, 15, 15], 1):
        ws_people.column_dimensions[get_column_letter(i)].width = w
    ws_people.freeze_panes = "A2"
    role_dv = DataValidation(type="list", formula1='"Teacher,Accompanist"', allow_blank=False)
    role_dv.error = "Role must be Teacher or Accompanist"
    ws_people.add_data_validation(role_dv)
    role_dv.add(f"B2:B500")

    # --- Rooms sheet ---
    ws_rooms = wb.create_sheet("Rooms")
    room_headers = ["room_name", "available_from", "available_until", "has_piano"]
    for col_idx, header in enumerate(room_headers, 1):
        cell = ws_rooms.cell(row=1, column=col_idx, value=header)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center")
    for i, w in enumerate([25, 15, 15, 12], 1):
        ws_rooms.column_dimensions[get_column_letter(i)].width = w
    ws_rooms.freeze_panes = "A2"

    # --- Settings sheet ---
    ws_settings = wb.create_sheet("Settings")
    ws_settings.cell(row=1, column=1, value="setting").fill = HEADER_FILL
    ws_settings.cell(row=1, column=1).font = HEADER_FONT
    ws_settings.cell(row=1, column=2, value="value").fill = HEADER_FILL
    ws_settings.cell(row=1, column=2).font = HEADER_FONT
    ws_settings.column_dimensions["A"].width = 25
    ws_settings.column_dimensions["B"].width = 20
    ws_settings.freeze_panes = "A2"

    defaults = [
        ("event_date", "2026-06-15"),
        ("travel_time_min", "5"),
        ("changeover_time_min", "2"),
        ("block_duration_min", "60"),
        ("block_break_min", "10"),
        ("max_solver_time_sec", "120"),
    ]
    for row_idx, (key, val) in enumerate(defaults, 2):
        ws_settings.cell(row=row_idx, column=1, value=key)
        ws_settings.cell(row=row_idx, column=2, value=val)

    wb.save(output_path)


# --- Excel input reading ---

def read_input(path: Path) -> RecitalInput:
    """Parse the input workbook into a RecitalInput."""
    wb = load_workbook(path, data_only=True)
    errors: list[str] = []

    # --- Settings ---
    settings_dict: dict[str, str] = {}
    if "Settings" not in wb.sheetnames:
        errors.append("Missing 'Settings' sheet")
    else:
        ws = wb["Settings"]
        for row in ws.iter_rows(min_row=2, max_col=2, values_only=True):
            key, val = row
            if key and val is not None:
                settings_dict[str(key).strip()] = str(val).strip()

    event_date_str = settings_dict.get("event_date", "")
    try:
        event_date = date.fromisoformat(event_date_str)
    except ValueError:
        errors.append(f"Settings: invalid event_date '{event_date_str}'")
        event_date = date.today()

    settings = Settings(
        event_date=event_date,
        travel_time_min=int(settings_dict.get("travel_time_min", "5")),
        changeover_time_min=int(settings_dict.get("changeover_time_min", "2")),
        block_duration_min=int(settings_dict.get("block_duration_min", "60")),
        block_break_min=int(settings_dict.get("block_break_min", "10")),
        max_solver_time_sec=int(settings_dict.get("max_solver_time_sec", "120")),
    )

    # --- Rooms ---
    rooms: list[Room] = []
    if "Rooms" not in wb.sheetnames:
        errors.append("Missing 'Rooms' sheet")
    else:
        ws = wb["Rooms"]
        headers = [str(c.value).strip().lower() if c.value else "" for c in next(ws.iter_rows(min_row=1, max_row=1))]
        for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
            row_dict = {headers[i]: (str(row[i]).strip() if row[i] is not None else "") for i in range(len(headers))}
            name = row_dict.get("room_name", "")
            if not name:
                continue
            avail_from = _parse_time(row_dict.get("available_from", ""))
            avail_until = _parse_time(row_dict.get("available_until", ""))
            if not avail_from or not avail_until:
                errors.append(f"Rooms row {row_idx}: missing available_from or available_until for '{name}'")
                continue
            rooms.append(Room(
                name=name,
                available_from=avail_from,
                available_until=avail_until,
                has_piano=_parse_bool(row_dict.get("has_piano", "")),
            ))

    # --- People ---
    people: dict[str, Person] = {}
    if "People" in wb.sheetnames:
        ws = wb["People"]
        headers = [str(c.value).strip().lower() if c.value else "" for c in next(ws.iter_rows(min_row=1, max_row=1))]
        for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
            row_dict = {headers[i]: (str(row[i]).strip() if row[i] is not None else "") for i in range(len(headers))}
            name = row_dict.get("name", "")
            if not name:
                continue
            role_str = row_dict.get("role", "")
            try:
                role = Role(role_str)
            except ValueError:
                errors.append(f"People row {row_idx}: invalid role '{role_str}' for '{name}'")
                continue
            people[name] = Person(
                name=name,
                role=role,
                family_id=row_dict.get("family_id") or None,
            )

    # --- Students ---
    performances: list[Performance] = []
    guardian_families: dict[str, list[str]] = {}  # guardian_normalized -> [student_names]

    if "Students" not in wb.sheetnames:
        errors.append("Missing 'Students' sheet")
    else:
        ws = wb["Students"]
        headers = [str(c.value).strip().lower() if c.value else "" for c in next(ws.iter_rows(min_row=1, max_row=1))]
        for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
            row_dict = {headers[i]: (str(row[i]).strip() if i < len(row) and row[i] is not None else "") for i in range(len(headers))}
            student_name = row_dict.get("student_name", "")
            if not student_name:
                continue

            # Family inference
            guardian = row_dict.get("guardian", "")
            explicit_family_id = row_dict.get("family_id") or None
            if explicit_family_id:
                family_id = explicit_family_id
            elif guardian:
                family_id = guardian.strip().lower()
            else:
                family_id = None

            # Track guardian-based families
            if guardian:
                key = guardian.strip().lower()
                guardian_families.setdefault(key, []).append(student_name)

            student = Person(name=student_name, role=Role.STUDENT, family_id=family_id)

            # Teacher lookup/creation
            teacher_name = row_dict.get("teacher", "")
            if not teacher_name:
                errors.append(f"Students row {row_idx}: missing teacher for '{student_name}'")
                continue
            if teacher_name not in people:
                people[teacher_name] = Person(name=teacher_name, role=Role.TEACHER)
            teacher = people[teacher_name]

            # Accompanist lookup
            accompanist_name = row_dict.get("accompanist", "")
            accompanist: Person | None = None
            if accompanist_name:
                if accompanist_name in people:
                    accompanist = people[accompanist_name]
                else:
                    # Could be a student or an external person not yet seen
                    accompanist = Person(name=accompanist_name, role=Role.ACCOMPANIST)
                    people[accompanist_name] = accompanist

            # Pieces
            pieces_raw = row_dict.get("pieces", "")
            if not pieces_raw:
                errors.append(f"Students row {row_idx}: missing pieces for '{student_name}'")
                continue
            pieces = [p.strip() for p in pieces_raw.split(";") if p.strip()]

            # Duration
            duration_raw = row_dict.get("duration_min", "")
            if not duration_raw:
                errors.append(f"Students row {row_idx}: missing duration_min for '{student_name}'")
                continue
            try:
                duration = float(duration_raw)
            except ValueError:
                errors.append(f"Students row {row_idx}: invalid duration_min '{duration_raw}' for '{student_name}'")
                continue

            instrument = _normalize_instrument(row_dict.get("instrument", ""))
            if not instrument:
                errors.append(f"Students row {row_idx}: missing instrument for '{student_name}'")
                continue

            requested_time = _parse_time(row_dict.get("requested_time", ""))
            requested_room = row_dict.get("requested_room") or None

            performances.append(Performance(
                student=student,
                teacher=teacher,
                instrument=instrument,
                pieces=pieces,
                duration_minutes=duration,
                accompanist=accompanist,
                requested_start=requested_time,
                requested_room=requested_room,
                program=row_dict.get("program") or None,
            ))

    if errors:
        raise InputValidationError(errors)

    # Build family map: family_id -> [student_names] (only families with 2+ members)
    family_map: dict[str, list[str]] = {}
    fid_to_students: dict[str, list[str]] = {}
    for perf in performances:
        fid = perf.student.family_id
        if fid:
            fid_to_students.setdefault(fid, []).append(perf.student.name)
    family_map = {fid: names for fid, names in fid_to_students.items() if len(names) > 1}

    return RecitalInput(
        performances=performances,
        rooms=rooms,
        settings=settings,
        teachers=people,
        families=family_map,
    )
