from __future__ import annotations

import time as time_module
from collections import defaultdict
from datetime import datetime, timedelta
from math import ceil

from ortools.sat.python import cp_model

from .models import (
    Performance,
    RecitalInput,
    Room,
    Schedule,
    ScheduleEntry,
    Settings,
    time_to_minutes,
)


# Soft constraint weights — 100x gaps for lexicographic-like priority
WEIGHT_FAMILY = 10_000
WEIGHT_TEACHER = 100
WEIGHT_ACCOMPANIST = 1


def _build_conflict_pairs(
    performances: list[Performance],
) -> list[tuple[int, int]]:
    """Find pairs of performances that share a person (student or accompanist)."""
    person_to_perfs: dict[str, list[int]] = defaultdict(list)
    for i, perf in enumerate(performances):
        for person in perf.involved_persons():
            person_to_perfs[person.name].append(i)

    pairs: set[tuple[int, int]] = set()
    for indices in person_to_perfs.values():
        for a_idx in range(len(indices)):
            for b_idx in range(a_idx + 1, len(indices)):
                pair = (min(indices[a_idx], indices[b_idx]), max(indices[a_idx], indices[b_idx]))
                pairs.add(pair)
    return sorted(pairs)


def solve(data: RecitalInput) -> Schedule:
    """Build and solve the CP-SAT model, returning a Schedule."""
    t0 = time_module.time()
    model = cp_model.CpModel()

    performances = data.performances
    rooms = data.rooms
    settings = data.settings
    num_p = len(performances)
    num_r = len(rooms)

    # --- Time discretization ---
    horizon_start = min(time_to_minutes(r.available_from) for r in rooms)
    horizon_end = max(time_to_minutes(r.available_until) for r in rooms)
    num_ticks = horizon_end - horizon_start

    changeover = settings.changeover_time_min
    travel = settings.travel_time_min

    # Duration in ticks (including changeover padding for interval sizing)
    dur_ticks = [ceil(p.duration_minutes) for p in performances]
    interval_sizes = [d + changeover for d in dur_ticks]

    # --- Decision variables ---
    # assigned[p][r] = BoolVar: is performance p in room r?
    assigned: list[list[cp_model.IntVar]] = []
    for p_idx in range(num_p):
        row = []
        for r_idx in range(num_r):
            row.append(model.new_bool_var(f"assign_{p_idx}_{r_idx}"))
        assigned.append(row)

    # start[p] = IntVar: start tick (relative to horizon_start)
    start: list[cp_model.IntVar] = []
    for p_idx in range(num_p):
        start.append(model.new_int_var(0, num_ticks, f"start_{p_idx}"))

    # interval[p][r] = OptionalFixedSizeIntervalVar for NoOverlap
    intervals: list[list[cp_model.IntervalVar]] = []
    for p_idx in range(num_p):
        row = []
        for r_idx in range(num_r):
            iv = model.new_optional_fixed_size_interval_var(
                start=start[p_idx],
                size=interval_sizes[p_idx],
                is_present=assigned[p_idx][r_idx],
                name=f"interval_{p_idx}_{r_idx}",
            )
            row.append(iv)
        intervals.append(row)

    # --- Hard Constraints ---

    # H0: Exactly one room per performance
    for p_idx in range(num_p):
        model.add_exactly_one(assigned[p_idx][r_idx] for r_idx in range(num_r))

    # H1: No double-booking + travel buffer
    conflict_pairs = _build_conflict_pairs(performances)
    for p1, p2 in conflict_pairs:
        for r1 in range(num_r):
            for r2 in range(num_r):
                if r1 == r2:
                    # Same room: NoOverlap handles this
                    continue
                # Different rooms: need travel buffer
                both = model.new_bool_var(f"both_{p1}_r{r1}_{p2}_r{r2}")
                model.add_bool_and([assigned[p1][r1], assigned[p2][r2]]).only_enforce_if(both)
                model.add_bool_or([
                    assigned[p1][r1].negated(),
                    assigned[p2][r2].negated(),
                ]).only_enforce_if(both.negated())

                # p1 finishes before p2 starts (with travel), or vice versa
                p1_before = model.new_bool_var(f"before_{p1}_r{r1}_{p2}_r{r2}")
                model.add(
                    start[p1] + dur_ticks[p1] + travel <= start[p2]
                ).only_enforce_if(both, p1_before)
                model.add(
                    start[p2] + dur_ticks[p2] + travel <= start[p1]
                ).only_enforce_if(both, p1_before.negated())

    # H2: Fixed time requests
    for p_idx, perf in enumerate(performances):
        if perf.requested_start is not None:
            req_tick = time_to_minutes(perf.requested_start) - horizon_start
            model.add(start[p_idx] == req_tick)
        if perf.requested_room is not None:
            for r_idx, room in enumerate(rooms):
                if room.name == perf.requested_room:
                    model.add(assigned[p_idx][r_idx] == 1)
                    break

    # H3: Room availability
    for p_idx in range(num_p):
        for r_idx, room in enumerate(rooms):
            room_open = time_to_minutes(room.available_from) - horizon_start
            room_close = time_to_minutes(room.available_until) - horizon_start
            model.add(start[p_idx] >= room_open).only_enforce_if(assigned[p_idx][r_idx])
            model.add(
                start[p_idx] + dur_ticks[p_idx] <= room_close
            ).only_enforce_if(assigned[p_idx][r_idx])

    # H4: No overlap per room
    for r_idx in range(num_r):
        room_intervals = [intervals[p_idx][r_idx] for p_idx in range(num_p)]
        model.add_no_overlap(room_intervals)

    # H5: Piano room constraint
    piano_rooms = {r_idx for r_idx, r in enumerate(rooms) if r.has_piano}
    for p_idx, perf in enumerate(performances):
        if perf.instrument.lower() == "piano":
            for r_idx in range(num_r):
                if r_idx not in piano_rooms:
                    model.add(assigned[p_idx][r_idx] == 0)

    # --- Soft Constraints ---
    penalties: list[tuple[cp_model.IntVar, int]] = []

    # S1: Families together (weight 10,000)
    # For each family with 2+ members, penalize members in different rooms
    perf_by_student: dict[str, int] = {p.student.name: i for i, p in enumerate(performances)}
    for fid, member_names in data.families.items():
        member_indices = [perf_by_student[n] for n in member_names if n in perf_by_student]
        if len(member_indices) < 2:
            continue
        # Pairwise same-room bonus
        for a in range(len(member_indices)):
            for b in range(a + 1, len(member_indices)):
                pi = member_indices[a]
                pj = member_indices[b]
                not_same = model.new_bool_var(f"fam_diff_{pi}_{pj}")
                # not_same = 1 iff they are in different rooms
                same_room_indicators = []
                for r_idx in range(num_r):
                    both_in_r = model.new_bool_var(f"fam_both_{pi}_{pj}_r{r_idx}")
                    model.add_bool_and([
                        assigned[pi][r_idx], assigned[pj][r_idx]
                    ]).only_enforce_if(both_in_r)
                    model.add_bool_or([
                        assigned[pi][r_idx].negated(),
                        assigned[pj][r_idx].negated(),
                    ]).only_enforce_if(both_in_r.negated())
                    same_room_indicators.append(both_in_r)
                # not_same = 1 iff none of the same_room indicators are true
                any_same = model.new_bool_var(f"fam_anysame_{pi}_{pj}")
                model.add_bool_or(same_room_indicators).only_enforce_if(any_same)
                model.add(sum(same_room_indicators) == 0).only_enforce_if(any_same.negated())
                # not_same is the negation of any_same
                model.add(not_same + any_same == 1)
                penalties.append((not_same, WEIGHT_FAMILY))

    # S2: Teachers at their students' recitals (weight 100)
    # Group performances by teacher, encourage same room
    teacher_perfs: dict[str, list[int]] = defaultdict(list)
    for p_idx, perf in enumerate(performances):
        teacher_perfs[perf.teacher.name].append(p_idx)

    for teacher_name, t_perfs in teacher_perfs.items():
        if len(t_perfs) < 2:
            continue
        # Pairwise penalty for students of same teacher in different rooms
        for a in range(len(t_perfs)):
            for b in range(a + 1, len(t_perfs)):
                pi = t_perfs[a]
                pj = t_perfs[b]
                not_same = model.new_bool_var(f"teach_diff_{pi}_{pj}")
                same_indicators = []
                for r_idx in range(num_r):
                    both_in_r = model.new_bool_var(f"teach_both_{pi}_{pj}_r{r_idx}")
                    model.add_bool_and([
                        assigned[pi][r_idx], assigned[pj][r_idx]
                    ]).only_enforce_if(both_in_r)
                    model.add_bool_or([
                        assigned[pi][r_idx].negated(),
                        assigned[pj][r_idx].negated(),
                    ]).only_enforce_if(both_in_r.negated())
                    same_indicators.append(both_in_r)
                any_same = model.new_bool_var(f"teach_anysame_{pi}_{pj}")
                model.add_bool_or(same_indicators).only_enforce_if(any_same)
                model.add(sum(same_indicators) == 0).only_enforce_if(any_same.negated())
                model.add(not_same + any_same == 1)
                penalties.append((not_same, WEIGHT_TEACHER))

    # S3: Accompanist room stability (weight 1)
    acc_perfs: dict[str, list[int]] = defaultdict(list)
    for p_idx, perf in enumerate(performances):
        if perf.accompanist:
            acc_perfs[perf.accompanist.name].append(p_idx)

    for acc_name, a_perfs in acc_perfs.items():
        if len(a_perfs) < 2:
            continue
        for a in range(len(a_perfs)):
            for b in range(a + 1, len(a_perfs)):
                pi = a_perfs[a]
                pj = a_perfs[b]
                not_same = model.new_bool_var(f"acc_diff_{pi}_{pj}")
                same_indicators = []
                for r_idx in range(num_r):
                    both_in_r = model.new_bool_var(f"acc_both_{pi}_{pj}_r{r_idx}")
                    model.add_bool_and([
                        assigned[pi][r_idx], assigned[pj][r_idx]
                    ]).only_enforce_if(both_in_r)
                    model.add_bool_or([
                        assigned[pi][r_idx].negated(),
                        assigned[pj][r_idx].negated(),
                    ]).only_enforce_if(both_in_r.negated())
                    same_indicators.append(both_in_r)
                any_same = model.new_bool_var(f"acc_anysame_{pi}_{pj}")
                model.add_bool_or(same_indicators).only_enforce_if(any_same)
                model.add(sum(same_indicators) == 0).only_enforce_if(any_same.negated())
                model.add(not_same + any_same == 1)
                penalties.append((not_same, WEIGHT_ACCOMPANIST))

    # --- Objective: minimize total penalty ---
    if penalties:
        model.minimize(sum(weight * var for var, weight in penalties))

    # --- Solve ---
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = settings.max_solver_time_sec
    solver.parameters.num_workers = 8
    solver.parameters.log_search_progress = True

    status = solver.solve(model)
    status_name = solver.status_name(status)
    solve_time = time_module.time() - t0

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return Schedule(
            entries=[],
            warnings=[f"Solver status: {status_name} — no feasible schedule found."],
            solver_status=status_name,
            stats={"solve_time_sec": round(solve_time, 2)},
        )

    # --- Extract solution ---
    base_dt = datetime.combine(settings.event_date, datetime.min.time())
    entries: list[ScheduleEntry] = []

    for p_idx, perf in enumerate(performances):
        for r_idx, room in enumerate(rooms):
            if solver.value(assigned[p_idx][r_idx]):
                start_tick = solver.value(start[p_idx])
                start_minutes = horizon_start + start_tick
                start_dt = base_dt + timedelta(minutes=start_minutes)
                end_dt = start_dt + timedelta(minutes=perf.duration_minutes)
                entries.append(ScheduleEntry(
                    performance=perf,
                    room=room,
                    start_time=start_dt,
                    end_time=end_dt,
                ))
                break

    entries.sort(key=lambda e: (e.room.name, e.start_time))

    # Assign block numbers post-solve based on gaps >= block_break_min
    block_break = settings.block_break_min
    entries_by_room: dict[str, list[ScheduleEntry]] = defaultdict(list)
    for entry in entries:
        entries_by_room[entry.room.name].append(entry)
    for room_name, room_entries in entries_by_room.items():
        room_entries.sort(key=lambda e: e.start_time)
        block_num = 1
        for i, entry in enumerate(room_entries):
            if i > 0:
                gap = (entry.start_time - room_entries[i - 1].end_time).total_seconds() / 60
                if gap >= block_break:
                    block_num += 1
            entry.block_number = block_num

    # --- Generate warnings and stats ---
    warnings: list[str] = []
    if status == cp_model.FEASIBLE:
        warnings.append("Solver found a feasible but potentially non-optimal solution (time limit reached).")

    # Check family splits
    family_rooms: dict[str, set[str]] = defaultdict(set)
    for entry in entries:
        fid = entry.performance.student.family_id
        if fid:
            family_rooms[fid].add(entry.room.name)
    families_split = 0
    families_total = 0
    for fid, room_names in family_rooms.items():
        if fid in data.families:
            families_total += 1
            if len(room_names) > 1:
                families_split += 1
                member_details = []
                for entry in entries:
                    if entry.performance.student.family_id == fid:
                        member_details.append(f"{entry.performance.student.name} in {entry.room.name}")
                warnings.append(f"Family split ({fid}): {', '.join(member_details)}")

    # Check teacher coverage
    teacher_rooms_map: dict[str, set[str]] = defaultdict(set)
    for entry in entries:
        teacher_rooms_map[entry.performance.teacher.name].add(entry.room.name)
    teachers_multi_room = sum(1 for r in teacher_rooms_map.values() if len(r) > 1)

    # Check accompanist stability
    acc_rooms_map: dict[str, set[str]] = defaultdict(set)
    for entry in entries:
        if entry.performance.accompanist:
            acc_rooms_map[entry.performance.accompanist.name].add(entry.room.name)
    acc_changes = sum(len(r) - 1 for r in acc_rooms_map.values())

    stats = {
        "total_performances": len(entries),
        "rooms_used": len({e.room.name for e in entries}),
        "families_together": f"{families_total - families_split}/{families_total}" if families_total else "N/A",
        "teachers_in_single_room": f"{len(teacher_rooms_map) - teachers_multi_room}/{len(teacher_rooms_map)}",
        "accompanist_room_changes": acc_changes,
        "solver_status": status_name,
        "solve_time_sec": round(solve_time, 2),
        "objective_value": solver.objective_value if penalties else 0,
    }

    return Schedule(
        entries=entries,
        warnings=warnings,
        solver_status=status_name,
        stats=stats,
    )
