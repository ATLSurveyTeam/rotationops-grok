import streamlit as st
import pandas as pd
from pathlib import Path
from datetime import date
from io import BytesIO
from scheduler import build_schedule

st.set_page_config(
    page_title="RotationOps Scheduler",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.title("RotationOps Scheduler")
st.caption("AM / PM Continuous Coverage  •  3:45 AM – 11:00 PM")

WORKBOOK_PATH = Path(__file__).parent / "RotationOps_v1.1_Coverage_Rules.xlsx"

# --------------------------------------------------
# Sidebar
# --------------------------------------------------
st.sidebar.header("Schedule Controls")
selected_date = st.sidebar.date_input("Select Schedule Date", value=date.today())
run_button = st.sidebar.button("Run Schedule", type="primary")
st.sidebar.divider()
st.sidebar.caption("Overnight will be added later.")
st.sidebar.caption("Week simulation comes after daily engine is stable.")

@st.cache_data
def load_data():
    if not WORKBOOK_PATH.exists():
        return None
    return {
        "employees": pd.read_excel(WORKBOOK_PATH, sheet_name="Employee Master"),
        "positions": pd.read_excel(WORKBOOK_PATH, sheet_name="Position Library"),
    }

data = load_data()

st.header("1. Selected Date")
st.write(f"**{selected_date.strftime('%A, %B %d, %Y')}**")

if data is None:
    st.error("Workbook not found.")
    st.stop()

c1, c2 = st.columns(2)
with c1:
    st.metric("Employees in Master", len(data["employees"]))
with c2:
    tier1 = data["positions"][data["positions"]["Tier"] == "Tier 1"]
    st.metric("Tier 1 Positions", len(tier1))

st.divider()

# --------------------------------------------------
# Helpers for export and area views
# --------------------------------------------------
def to_excel_bytes(board: pd.DataFrame, date_str: str) -> bytes:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        # Full board
        board.to_excel(writer, sheet_name="Full Board", index=False)

        # One sheet per Area (mirrors how leads think about the day)
        for area, group in board.groupby("Area", sort=False):
            safe_name = str(area)[:28].replace("/", "-")
            cols = [c for c in [
                "Pos #", "Position Name", "Tier",
                "Assigned Employee", "Shift", "Assigned Lunch",
                "Break Relief Agent", "Relief From Position", "Relief Lunch",
                "Handoff / Notes", "Status"
            ] if c in group.columns]
            group[cols].to_excel(writer, sheet_name=safe_name or "Area", index=False)

        # Divest-only sheet
        divest = board[board["Position Name"].astype(str).str.contains("Divest", na=False)]
        if len(divest) > 0:
            divest.to_excel(writer, sheet_name="Divesting", index=False)

    return output.getvalue()


def style_status(val):
    val = str(val)
    if "OK" in val:
        return "background-color: #C6EFCE; color: #006100"
    if "NO RELIEF" in val or "UNFILLED" in val or "HARD FAIL" in val:
        return "background-color: #FFC7CE; color: #9C0006"
    if "SAME LUNCH" in val:
        return "background-color: #FFEB9C; color: #9C5700"
    return ""


# --------------------------------------------------
# Main generation
# --------------------------------------------------
st.header("2. Generated Schedule")

if run_button:
    with st.spinner("Building schedule …"):
        board = build_schedule(data["employees"], data["positions"])

    st.success("Schedule created (Engine v4)")

    # ----- Summary metrics -----
    st.subheader("Quick Summary")
    m1, m2, m3, m4 = st.columns(4)
    with m1:
        ok = len(board[board["Status"].astype(str).str.contains("OK", na=False)])
        st.metric("OK", ok)
    with m2:
        no_relief = len(board[board["Status"].astype(str).str.contains("NO RELIEF", na=False)])
        st.metric("NO RELIEF", no_relief)
    with m3:
        unfilled = len(board[board["Status"].astype(str).str.contains("UNFILLED", na=False)])
        st.metric("UNFILLED", unfilled)
    with m4:
        divest = board[board["Position Name"].astype(str).str.contains("Divest", na=False)]
        divest_ok = len(divest[divest["Status"].astype(str).str.contains("OK", na=False)])
        st.metric("Divest Covered", f"{divest_ok} / {len(divest)}")

    # ----- Export button (top of results) -----
    date_str = selected_date.strftime("%Y-%m-%d")
    excel_bytes = to_excel_bytes(board, date_str)
    st.download_button(
        label="📥 Download Excel Assignment Sheet",
        data=excel_bytes,
        file_name=f"CXR_Daily_Assignment_{date_str}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary"
    )

    st.caption("The Excel file contains: Full Board + one sheet per Work Area + a Divesting sheet.")

    # ----- Lunch balance -----
    with st.expander("Lunch Window Balance", expanded=False):
        lunch_counts = board[board["Assigned Lunch"] != ""]["Assigned Lunch"].value_counts().sort_index()
        st.bar_chart(lunch_counts)

    # ----- Problems first -----
    problems = board[
        board["Status"].astype(str).str.contains("NO RELIEF|UNFILLED|HARD FAIL|fallback", case=False, na=False)
    ]
    if len(problems) > 0:
        st.error(f"{len(problems)} position(s) need attention")
        st.dataframe(problems, use_container_width=True, height=min(400, 40 + 35 * len(problems)))

    # ----- Area-by-Area view (mirrors lead sheet) -----
    st.subheader("Assignment by Work Area")
    st.caption("This layout follows the same work areas your lead agents use on the CXR Daily Assignment Sheet.")

    # Preferred display order of areas (matches the Word doc flow as closely as possible)
    area_order = [
        "Main Security Checkpoint",
        "Atrium",
        "South Security Checkpoint",
        "North Security Checkpoint",
        "Lower North Security Checkpoint",
        "AGT Level",
        "Information Desk",
    ]

    # Add any extra areas that appear
    all_areas = list(board["Area"].dropna().unique())
    for a in all_areas:
        if a not in area_order:
            area_order.append(a)

    for area in area_order:
        area_df = board[board["Area"] == area]
        if len(area_df) == 0:
            continue

        with st.expander(f"📍 {area}  ({len(area_df)} positions)", expanded=True):
            # Split Tier 1 (Primary feel) vs lower (Secondary feel)
            primary = area_df[area_df["Tier"] == "Tier 1"]
            secondary = area_df[area_df["Tier"] != "Tier 1"]

            cols = [c for c in [
                "Pos #", "Position Name", "Tier",
                "Assigned Employee", "Shift", "Assigned Lunch",
                "Break Relief Agent", "Relief From Position", "Relief Lunch", "Status"
            ] if c in area_df.columns]

            if len(primary) > 0:
                st.markdown("**PRIMARY (Tier 1)**")
                st.dataframe(primary[cols], use_container_width=True, hide_index=True)

            if len(secondary) > 0:
                st.markdown("**SECONDARY / SUPPORT (Tier 2–4)**")
                st.dataframe(secondary[cols], use_container_width=True, hide_index=True)

    # ----- Full board at bottom -----
    with st.expander("Full Board (all positions)", expanded=False):
        st.dataframe(board, use_container_width=True, height=500)

    st.info(
        "Engine v4 rules in effect:\n"
        "- All 7 Divest positions open with 3:45 AM staff when available\n"
        "- Lunch times are balanced within each shift\n"
        "- Break relief stays in the same work Area\n"
        "- Relief prefers Tier 4 → Tier 3 → Tier 2"
    )

else:
    st.info("Select a date and click **Run Schedule** to generate a new schedule.")
