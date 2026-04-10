from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .models import Schedule, ScheduleEntry

HEADER_FILL = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)
BREAK_FILL = PatternFill(start_color="D9D9D9", end_color="D9D9D9", fill_type="solid")
BREAK_FONT = Font(italic=True, color="666666")

ROOM_COLORS = [
    "DAEEF3",  # light blue
    "E2EFDA",  # light green
    "FCE4D6",  # light orange
    "EDEDED",  # light gray
    "D5A6BD",  # light purple
    "FFF2CC",  # light yellow
    "D9E2F3",  # periwinkle
    "F4CCCC",  # light red
]

THIN_BORDER = Border(
    left=Side(style="thin"),
    right=Side(style="thin"),
    top=Side(style="thin"),
    bottom=Side(style="thin"),
)


def _style_header_row(ws, num_cols: int) -> None:
    for col in range(1, num_cols + 1):
        cell = ws.cell(row=1, column=col)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = THIN_BORDER
    ws.freeze_panes = "A2"


def _time_str(dt) -> str:
    return dt.strftime("%-I:%M %p")


def write_schedule(schedule: Schedule, output_path: Path) -> None:
    """Write the schedule to an Excel workbook."""
    wb = Workbook()
    entries = schedule.entries

    # Room color mapping
    room_names = sorted({e.room.name for e in entries})
    room_color = {name: ROOM_COLORS[i % len(ROOM_COLORS)] for i, name in enumerate(room_names)}

    # --- Overview sheet ---
    ws_overview = wb.active
    ws_overview.title = "Overview"
    headers = ["Time", "End", "Room", "Student", "Instrument", "Pieces", "Teacher", "Accompanist", "Duration (min)"]
    for col, h in enumerate(headers, 1):
        ws_overview.cell(row=1, column=col, value=h)
    _style_header_row(ws_overview, len(headers))
    widths = [12, 12, 20, 25, 15, 40, 15, 20, 13]
    for i, w in enumerate(widths, 1):
        ws_overview.column_dimensions[get_column_letter(i)].width = w

    sorted_entries = sorted(entries, key=lambda e: (e.start_time, e.room.name))
    for row_idx, entry in enumerate(sorted_entries, 2):
        p = entry.performance
        ws_overview.cell(row=row_idx, column=1, value=_time_str(entry.start_time))
        ws_overview.cell(row=row_idx, column=2, value=_time_str(entry.end_time))
        ws_overview.cell(row=row_idx, column=3, value=entry.room.name)
        ws_overview.cell(row=row_idx, column=4, value=p.student.name)
        ws_overview.cell(row=row_idx, column=5, value=p.instrument)
        ws_overview.cell(row=row_idx, column=6, value="; ".join(p.pieces))
        ws_overview.cell(row=row_idx, column=7, value=p.teacher.name)
        ws_overview.cell(row=row_idx, column=8, value=p.accompanist.name if p.accompanist else "")
        ws_overview.cell(row=row_idx, column=9, value=round(p.duration_minutes))
        # Color by room
        color = room_color.get(entry.room.name, "FFFFFF")
        fill = PatternFill(start_color=color, end_color=color, fill_type="solid")
        for col in range(1, len(headers) + 1):
            ws_overview.cell(row=row_idx, column=col).fill = fill
            ws_overview.cell(row=row_idx, column=col).border = THIN_BORDER

    # --- Per-room sheets ---
    entries_by_room: dict[str, list[ScheduleEntry]] = defaultdict(list)
    for entry in entries:
        entries_by_room[entry.room.name].append(entry)

    for room_name in room_names:
        room_entries = sorted(entries_by_room[room_name], key=lambda e: e.start_time)
        ws = wb.create_sheet(f"Room - {room_name}")
        headers = ["Block", "Start", "End", "Student", "Instrument", "Pieces", "Teacher", "Accompanist", "Family"]
        for col, h in enumerate(headers, 1):
            ws.cell(row=1, column=col, value=h)
        _style_header_row(ws, len(headers))
        widths = [8, 12, 12, 25, 15, 40, 15, 20, 15]
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w

        row_idx = 2
        prev_block = None
        for entry in room_entries:
            # Insert break row between blocks
            if prev_block is not None and entry.block_number != prev_block:
                for col in range(1, len(headers) + 1):
                    cell = ws.cell(row=row_idx, column=col, value="--- Intermission ---" if col == 4 else "")
                    cell.fill = BREAK_FILL
                    cell.font = BREAK_FONT
                    cell.border = THIN_BORDER
                row_idx += 1

            p = entry.performance
            ws.cell(row=row_idx, column=1, value=entry.block_number)
            ws.cell(row=row_idx, column=2, value=_time_str(entry.start_time))
            ws.cell(row=row_idx, column=3, value=_time_str(entry.end_time))
            ws.cell(row=row_idx, column=4, value=p.student.name)
            ws.cell(row=row_idx, column=5, value=p.instrument)
            ws.cell(row=row_idx, column=6, value="; ".join(p.pieces))
            ws.cell(row=row_idx, column=7, value=p.teacher.name)
            ws.cell(row=row_idx, column=8, value=p.accompanist.name if p.accompanist else "")
            ws.cell(row=row_idx, column=9, value=p.student.family_id or "")
            for col in range(1, len(headers) + 1):
                ws.cell(row=row_idx, column=col).border = THIN_BORDER
            prev_block = entry.block_number
            row_idx += 1

    # --- Warnings sheet ---
    ws_warn = wb.create_sheet("Warnings")
    ws_warn.cell(row=1, column=1, value="Type")
    ws_warn.cell(row=1, column=2, value="Details")
    _style_header_row(ws_warn, 2)
    ws_warn.column_dimensions["A"].width = 20
    ws_warn.column_dimensions["B"].width = 80

    for row_idx, warning in enumerate(schedule.warnings, 2):
        if warning.startswith("Family split"):
            ws_warn.cell(row=row_idx, column=1, value="Family Split")
        elif warning.startswith("Solver"):
            ws_warn.cell(row=row_idx, column=1, value="Solver")
        else:
            ws_warn.cell(row=row_idx, column=1, value="Info")
        ws_warn.cell(row=row_idx, column=2, value=warning)
        for col in range(1, 3):
            ws_warn.cell(row=row_idx, column=col).border = THIN_BORDER

    # --- Statistics sheet ---
    ws_stats = wb.create_sheet("Statistics")
    ws_stats.cell(row=1, column=1, value="Metric")
    ws_stats.cell(row=1, column=2, value="Value")
    _style_header_row(ws_stats, 2)
    ws_stats.column_dimensions["A"].width = 30
    ws_stats.column_dimensions["B"].width = 25

    for row_idx, (key, val) in enumerate(schedule.stats.items(), 2):
        ws_stats.cell(row=row_idx, column=1, value=key.replace("_", " ").title())
        ws_stats.cell(row=row_idx, column=2, value=str(val) if val is not None else "N/A")
        for col in range(1, 3):
            ws_stats.cell(row=row_idx, column=col).border = THIN_BORDER

    wb.save(output_path)
