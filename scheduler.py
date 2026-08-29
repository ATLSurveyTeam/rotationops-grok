"""
RotationOps scheduling engine – Version 4
- All 7 Divest positions hard-covered by 3:45 AM staff when available
- Lunch windows balanced within each shift
- Break relief: same Area only, prefer Tier 4 → Tier 3 → Tier 2
"""

import pandas as pd
from collections import defaultdict


def get_lunch_options(shift: str) -> list[str]:
    mapping = {
        "3:45 AM": ["8:00 AM", "9:00 AM"],
        "5:45 AM": ["9:00 AM", "10:00 AM"],
        "12:15 PM": ["4:00 PM", "5:00 PM"],
        "2:00 PM": ["6:00 PM", "7:00 PM"],
        "9:15 PM": ["1:00 AM", "2:00 AM"],
    }
    return mapping.get(str(shift).strip(), ["12:00 PM"])


def pick_balanced_lunch(shift: str, lunch_counts: dict) -> str:
    """Pick the lunch window that has been used least so far for this shift."""
    options = get_lunch_options(shift)
    # Choose the option with the lowest current count
    best = min(options, key=lambda t: lunch_counts.get(t, 0))
    lunch_counts[best] = lunch_counts.get(best, 0) + 1
    return best


def build_schedule(employees: pd.DataFrame, positions: pd.DataFrame) -> pd.DataFrame:
    emp = employees.copy()
    pos = positions.copy()

    emp.columns = [str(c).strip() for c in emp.columns]
    pos.columns = [str(c).strip() for c in pos.columns]

    if "Active" in emp.columns:
        emp = emp[emp["Active"].astype(str).str.upper().isin(["Y", "YES", "TRUE", "1"])].copy()

    id_col = "Employee ID"
    name_col = "Employee Name" if "Employee Name" in emp.columns else "Name"
    shift_col = "Shift"

    DIVEST_IDS = {46, 47, 48, 49, 50, 51, 52}

    # Priority: Divest first, then other Tier 1, then lower
    def pos_priority(row):
        pid = row["Position #"]
        tier = str(row.get("Tier", ""))
        if pid in DIVEST_IDS:
            return 0
        if tier == "Tier 1":
            return 1
        if tier == "Tier 2":
            return 2
        if tier == "Tier 3":
            return 3
        return 4

    pos = pos.copy()
    pos["_priority"] = pos.apply(pos_priority, axis=1)
    pos = pos.sort_values(["_priority", "Position #"])

    emp_345 = emp[emp[shift_col].astype(str).str.strip() == "3:45 AM"].copy().reset_index(drop=True)
    emp_545 = emp[emp[shift_col].astype(str).str.strip() == "5:45 AM"].copy().reset_index(drop=True)
    emp_other = emp[~emp[shift_col].astype(str).str.strip().isin(["3:45 AM", "5:45 AM"])].copy().reset_index(drop=True)

    used_ids = set()
    results = []
    lunch_counts = defaultdict(int)  # global balance across the day

    def take_from_pool(pool: pd.DataFrame, preferred_shift_name: str | None = None):
        """Return (row, shift, remaining_pool) or (None, None, pool)."""
        for idx, row in pool.iterrows():
            eid = row[id_col]
            if eid in used_ids:
                continue
            used_ids.add(eid)
            shift = preferred_shift_name or str(row[shift_col]).strip()
            return row, shift, pool.drop(idx).reset_index(drop=True)
        return None, None, pool

    # --------------------------------------------------
    # 1. HARD RULE: All 7 Divest positions open with 3:45 AM
    # --------------------------------------------------
    divest_positions = pos[pos["Position #"].isin(DIVEST_IDS)]

    for _, p in divest_positions.iterrows():
        pos_id = p["Position #"]
        area = str(p.get("Area", "")).strip()
        pname = p.get("Position Name", "Divest")
        tier = p.get("Tier", "Tier 1")

        opener, opener_shift, emp_345 = take_from_pool(emp_345, "3:45 AM")

        if opener is None:
            # Absolute last resort – should almost never happen
            opener, opener_shift, emp_545 = take_from_pool(emp_545, "5:45 AM")

        if opener is not None:
            emp_name = opener[name_col]
            emp_id = opener[id_col]
            lunch = pick_balanced_lunch(opener_shift, lunch_counts)
            if opener_shift == "3:45 AM":
                status = "OK – Divest opened by 3:45"
                notes = "Opens at 3:45 AM. May be tapped out by 5:45 AM staff."
            else:
                status = "OPENED BY 5:45 (fallback)"
                notes = "No 3:45 available – opened by 5:45."
        else:
            emp_name = ""
            emp_id = ""
            lunch = ""
            status = "UNFILLED – DIVEST HARD FAIL"
            notes = "CRITICAL: No early staff left for Divest."

        results.append({
            "Pos #": pos_id,
            "Area": area,
            "Position Name": pname,
            "Tier": tier,
            "Assigned Employee": emp_name,
            "Employee ID": emp_id,
            "Shift": opener_shift or "",
            "Assigned Lunch": lunch,
            "Break Relief Agent": "",
            "Relief From Position": "",
            "Relief Lunch": "",
            "Handoff / Notes": notes,
            "Status": status
        })

    # --------------------------------------------------
    # 2. Other Tier 1 positions
    # --------------------------------------------------
    other_tier1 = pos[(pos["Tier"] == "Tier 1") & (~pos["Position #"].isin(DIVEST_IDS))]

    for _, p in other_tier1.iterrows():
        pos_id = p["Position #"]
        area = str(p.get("Area", "")).strip()
        pname = p.get("Position Name", "")
        tier = "Tier 1"

        assigned, assigned_shift = None, None

        # Prefer early shifts
        for pool_name, shift_name in [("345", "3:45 AM"), ("545", "5:45 AM"), ("other", None)]:
            if pool_name == "345":
                assigned, assigned_shift, emp_345 = take_from_pool(emp_345, "3:45 AM")
            elif pool_name == "545":
                assigned, assigned_shift, emp_545 = take_from_pool(emp_545, "5:45 AM")
            else:
                assigned, assigned_shift, emp_other = take_from_pool(emp_other, None)
            if assigned is not None:
                break

        if assigned is not None:
            emp_name = assigned[name_col]
            emp_id = assigned[id_col]
            lunch = pick_balanced_lunch(assigned_shift, lunch_counts)
            status = "OK"
        else:
            emp_name = ""
            emp_id = ""
            lunch = ""
            status = "UNFILLED"

        results.append({
            "Pos #": pos_id,
            "Area": area,
            "Position Name": pname,
            "Tier": tier,
            "Assigned Employee": emp_name,
            "Employee ID": emp_id,
            "Shift": assigned_shift or "",
            "Assigned Lunch": lunch,
            "Break Relief Agent": "",
            "Relief From Position": "",
            "Relief Lunch": "",
            "Handoff / Notes": "",
            "Status": status
        })

    # --------------------------------------------------
    # 3. Lower-tier positions
    # --------------------------------------------------
    lower = pos[~pos["Tier"].isin(["Tier 1"])]
    remaining = pd.concat([emp_345, emp_545, emp_other], ignore_index=True)

    for _, p in lower.iterrows():
        pos_id = p["Position #"]
        area = str(p.get("Area", "")).strip()
        pname = p.get("Position Name", "")
        tier = p.get("Tier", "")

        assigned, assigned_shift, remaining = take_from_pool(remaining, None)

        if assigned is not None:
            emp_name = assigned[name_col]
            emp_id = assigned[id_col]
            lunch = pick_balanced_lunch(assigned_shift, lunch_counts)
            status = "OK"
        else:
            emp_name = ""
            emp_id = ""
            lunch = ""
            status = "UNFILLED"

        results.append({
            "Pos #": pos_id,
            "Area": area,
            "Position Name": pname,
            "Tier": tier,
            "Assigned Employee": emp_name,
            "Employee ID": emp_id,
            "Shift": assigned_shift or "",
            "Assigned Lunch": lunch,
            "Break Relief Agent": "",
            "Relief From Position": "",
            "Relief Lunch": "",
            "Handoff / Notes": "",
            "Status": status
        })

    board = pd.DataFrame(results)

    # --------------------------------------------------
    # 4. Break relief – same Area, Tier 4 → 3 → 2, different lunch preferred
    # --------------------------------------------------
    tier1_indices = board[board["Tier"] == "Tier 1"].index.tolist()

    # Build candidate lists per area, ordered by preferred tier
    lower_board = board[board["Tier"].isin(["Tier 2", "Tier 3", "Tier 4"])].copy()

    def tier_rank(t):
        return {"Tier 4": 0, "Tier 3": 1, "Tier 2": 2}.get(str(t), 9)

    lower_board["_tier_rank"] = lower_board["Tier"].map(tier_rank)
    lower_board = lower_board.sort_values(["Area", "_tier_rank", "Pos #"])

    used_relief = set()

    for idx in tier1_indices:
        primary_lunch = board.at[idx, "Assigned Lunch"]
        primary_area = str(board.at[idx, "Area"]).strip()

        if not board.at[idx, "Assigned Employee"] or not primary_lunch:
            if "UNFILLED" not in str(board.at[idx, "Status"]):
                board.at[idx, "Status"] = "NO RELIEF"
            continue

        # Candidates in same area, Tier 4 first
        candidates = lower_board[
            (lower_board["Area"] == primary_area) &
            (~lower_board.index.isin(used_relief)) &
            (lower_board["Assigned Employee"] != "")
        ]

        found = False

        # Pass 1: different lunch
        for ridx, crow in candidates.iterrows():
            if crow["Assigned Lunch"] != primary_lunch:
                board.at[idx, "Break Relief Agent"] = crow["Assigned Employee"]
                board.at[idx, "Relief From Position"] = crow["Position Name"]
                board.at[idx, "Relief Lunch"] = crow["Assigned Lunch"]
                if "Divest" in str(board.at[idx, "Status"]):
                    board.at[idx, "Status"] = "OK – Divest + Relief"
                else:
                    board.at[idx, "Status"] = "OK"
                used_relief.add(ridx)
                found = True
                break

        # Pass 2: same area even if lunch matches
        if not found:
            for ridx, crow in candidates.iterrows():
                board.at[idx, "Break Relief Agent"] = crow["Assigned Employee"]
                board.at[idx, "Relief From Position"] = crow["Position Name"]
                board.at[idx, "Relief Lunch"] = crow["Assigned Lunch"]
                board.at[idx, "Status"] = "SAME LUNCH (same area)"
                used_relief.add(ridx)
                found = True
                break

        if not found:
            board.at[idx, "Status"] = "NO RELIEF (no same-area option)"

    return board
