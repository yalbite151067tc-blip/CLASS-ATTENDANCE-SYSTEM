import csv
import io
import os
import uuid
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

# ---------- Settings ----------
DATA_FOLDER = Path(__file__).parent / "data"
STUDENTS_FILE = DATA_FOLDER / "students.csv"
ATTENDANCE_FILE = DATA_FOLDER / "attendance.csv"

STUDENT_COLUMNS = ["id", "name"]
ATTENDANCE_COLUMNS = ["date", "student_id", "status"]

PRESENT = "Present"
ABSENT = "Absent"
NOT_MARKED = "Not marked"

GREEN = "#1f7a4d"
RED = "#b3362d"
MAX_NAME_LENGTH = 60

# How each choice is displayed on the Present/Absent radio buttons.
RADIO_LABELS = {PRESENT: ":green[Present]", ABSENT: ":red[Absent]"}

# ---------- Saving and loading ----------
def load_csv(path, columns):
    """Read a CSV file into a table. A missing or empty file gives an empty table."""
    try:
        table = pd.read_csv(path, dtype=str, keep_default_na=False)
    except (FileNotFoundError, pd.errors.EmptyDataError):
        return pd.DataFrame(columns=columns)
    # Make sure every expected column exists, in the expected order.
    return table.reindex(columns=columns, fill_value="")

def save_csv(table, path):
    DATA_FOLDER.mkdir(exist_ok=True)
    temp_path = path.with_suffix(".tmp")
    table.to_csv(temp_path, index=False)
    os.replace(temp_path, path)

def finish_with_message(message):
    st.session_state.flash = message
    st.rerun()

def clean_records(records, students):
    is_valid = records.status.isin([PRESENT, ABSENT]) & records.student_id.isin(students.id)
    return records[is_valid].drop_duplicates(["date", "student_id"], keep="last")

# ---------- Student helpers ----------
def clean_name(name):
    """Remove extra spaces, so '  Ana   Cruz ' becomes 'Ana Cruz'."""
    return " ".join(name.split())

def get_name_error(name, students, own_id=None):
    if not name:
        return "Enter a name."
    if len(name) > MAX_NAME_LENGTH:
        return f"Keep names to {MAX_NAME_LENGTH} characters or fewer."
    other_students = students[students.id != own_id]
    existing_names = {existing.casefold() for existing in other_students.name}
    if name.casefold() in existing_names:
        return f"{name} is already on the list. Add an initial to tell them apart."
    return None


def add_student(students, name):
    new_row = pd.DataFrame([{"id": uuid.uuid4().hex, "name": name}])
    return pd.concat([students, new_row], ignore_index=True)


def add_students_from_list(students, raw_names):
    added = 0
    skipped = 0
    for raw_name in raw_names:
        name = clean_name(raw_name)
        if get_name_error(name, students):
            skipped += 1
        else:
            students = add_student(students, name)
            added += 1
    return students, added, skipped

def names_with_status(roster, status_by_student, wanted_status):
    return [name for student_id, name in zip(roster.id, roster.name)
            if status_by_student.get(student_id) == wanted_status]

def mark_everyone_present(widget_keys):
    for key in widget_keys:
        st.session_state[key] = PRESENT

def colour_status(status):
    if status == PRESENT:
        return f"background-color:{GREEN};color:white"
    if status == ABSENT:
        return f"background-color:{RED};color:white"
    return ""

# ---------- Student tools (shown in the Students tab) ----------
def show_add_student_form(students):
    st.subheader("Add a student")
    with st.form("add", clear_on_submit=True):
        typed_name = st.text_input("Student name")
        if st.form_submit_button("Add student"):
            name = clean_name(typed_name)
            error = get_name_error(name, students)
            if error:
                st.error(error)
            else:
                save_csv(add_student(students, name), STUDENTS_FILE)
                finish_with_message(f"Added {name}.")


def show_upload_form(students):
    with st.expander("Upload a class list"):
        uploaded_file = st.file_uploader("CSV or text file, one name per line", type=["csv", "txt"])
        if uploaded_file and st.button("Add names from file"):
            try:
                text = uploaded_file.getvalue().decode("utf-8-sig")
                lines = csv.reader(io.StringIO(text))
                names = [line[0] for line in lines if line]  # first column of each non-empty line
            except (UnicodeDecodeError, csv.Error):
                st.error("That file couldn't be read. Save it as UTF-8 CSV or text.")
            else:
                if names and clean_name(names[0]).casefold() in {"name", "student name"}:
                    names = names[1:]
                students, added, skipped = add_students_from_list(students, names)
                save_csv(students, STUDENTS_FILE)
                finish_with_message(
                    f"Added {added} students. Skipped {skipped} blank, long or duplicate names.")


def show_edit_remove_form(students, records, roster):
    with st.expander("Edit or remove a student"):
        names_by_id = dict(zip(roster.id, roster.name))

        select_key = "student_select_" + "_".join(names_by_id)
        student_id = st.selectbox("Student", list(names_by_id),
                                    format_func=names_by_id.get, key=select_key)

        typed_name = st.text_input("New name", names_by_id[student_id], key=f"rename_{student_id}")
        if st.button("Save name"):
            name = clean_name(typed_name)
            error = get_name_error(name, students, own_id=student_id)
            if error:
                st.error(error)
            else:
                students.loc[students.id == student_id, "name"] = name
                save_csv(students, STUDENTS_FILE)
                finish_with_message(f"Renamed to {name}.")


        confirmed = st.checkbox("Also delete their attendance history", key=f"sure_{student_id}")
        if st.button("Remove student", disabled=not confirmed):
            save_csv(students[students.id != student_id], STUDENTS_FILE)
            save_csv(records[records.student_id != student_id], ATTENDANCE_FILE)
            finish_with_message(f"Removed {names_by_id[student_id]}.")


def show_student_tools(students, records, roster):
    show_add_student_form(students)
    show_upload_form(students)
    if not students.empty:
        show_edit_remove_form(students, records, roster)

# ---------- Load the data ----------
st.set_page_config(page_title="Class Attendance", page_icon="📋", layout="wide")

students = load_csv(STUDENTS_FILE, STUDENT_COLUMNS)
records = clean_records(load_csv(ATTENDANCE_FILE, ATTENDANCE_COLUMNS), students)
# The class list sorted A-Z, ignoring upper/lower case. Used everywhere students are shown.
roster = students.sort_values("name", key=lambda names: names.str.casefold())

# ---------- Sidebar: choose the date ----------
with st.sidebar:
    selected_date = st.date_input("Attendance date", date.today())
date_text = selected_date.isoformat()  # e.g. "2026-12-16", the format used in attendance.csv

# ---------- Header ----------
st.title("Class Attendance System")
st.caption(f"{selected_date:%A, %d %B %Y}")
if "flash" in st.session_state:
    st.success(st.session_state.pop("flash"))

if students.empty:
    st.info("Your class list is empty. Add a student or upload a class list below.")
    show_student_tools(students, records, roster)
    st.stop()

# ---------- Numbers for the selected date ----------
records_for_date = records[records.date == date_text]
status_by_student = dict(zip(records_for_date.student_id, records_for_date.status))
present_count = list(status_by_student.values()).count(PRESENT)
absent_count = list(status_by_student.values()).count(ABSENT)

# ---------- Metric cards ----------
total_column, present_column, rate_column = st.columns(3)
total_column.metric("Total students", len(students), border=True)
present_column.metric("Present", present_count, border=True)
rate_column.metric("Attendance rate", f"{present_count / len(students):.0%}",
                    help="Present ÷ total students in the class", border=True)
take_tab, dashboard_tab, saved_dates_tab, students_tab = st.tabs(
    ["Take attendance", "Dashboard", "Saved dates", "Students"])

# ---------- Tab: Take attendance ----------
with take_tab:

    widget_keys = {student_id: f"mark_{date_text}_{student_id}" for student_id in roster.id}
    st.button("Mark all present", on_click=mark_everyone_present,
                args=(list(widget_keys.values()),))

    for student_id, name in zip(roster.id, roster.name):
        key = widget_keys[student_id]
        if key not in st.session_state and student_id in status_by_student:
            st.session_state[key] = status_by_student[student_id]
        with st.container(border=True):
            st.radio(name, [PRESENT, ABSENT], index=None, key=key, horizontal=True,
                        format_func=RADIO_LABELS.get)

    current_marks = {student_id: st.session_state.get(key) for student_id, key in widget_keys.items()}
    unsaved_changes = sum(mark != status_by_student.get(student_id)
                            for student_id, mark in current_marks.items())
    if unsaved_changes:
        st.warning(f"{unsaved_changes} unsaved change(s). Save before switching dates.")

    if st.button("Save attendance", type="primary", disabled=not unsaved_changes):
        new_rows = pd.DataFrame(
            [(date_text, student_id, mark) for student_id, mark in current_marks.items() if mark],
            columns=ATTENDANCE_COLUMNS)
        other_dates = records[records.date != date_text]
        save_csv(pd.concat([other_dates, new_rows]), ATTENDANCE_FILE)
        finish_with_message(f"Attendance saved for {date_text}.")

# ---------- Tab: Dashboard ----------
with dashboard_tab:
    if not status_by_student:
        st.info("No attendance saved for this date. Mark students under Take attendance.")
    else:
        not_marked_count = len(students) - len(status_by_student)
        if not_marked_count:
            st.warning(f"{not_marked_count} student(s) not marked yet.")

        chart_column, names_column = st.columns([2, 3])
        with chart_column:
            counts = pd.DataFrame({"Status": [PRESENT, ABSENT],
                                    "Students": [present_count, absent_count]})
            st.bar_chart(counts.set_index("Status"), y="Students", width="stretch")
        with names_column:
            present_names = names_with_status(roster, status_by_student, PRESENT)
            absent_names = names_with_status(roster, status_by_student, ABSENT)
            st.success(f"**Present ({len(present_names)}):** {', '.join(present_names) or 'none'}")
            st.error(f"**Absent ({len(absent_names)}):** {', '.join(absent_names) or 'none'}")

    days_present = records[records.status == PRESENT].student_id.value_counts()
    days_absent = records[records.status == ABSENT].student_id.value_counts()
    summary_table = pd.DataFrame({
        "Student": roster.name,
        "Status": [status_by_student.get(student_id, NOT_MARKED) for student_id in roster.id],
        "Days present": [int(days_present.get(student_id, 0)) for student_id in roster.id],
        "Days absent": [int(days_absent.get(student_id, 0)) for student_id in roster.id],
    })
    st.dataframe(summary_table.style.map(colour_status, subset=["Status"]),
                    hide_index=True, width="stretch")

# ---------- Tab: Saved dates ----------
with saved_dates_tab:
    if records.empty:
        st.info("Saved dates will appear here after you save attendance.")
    else:
        by_date = records.groupby(["date", "status"]).size().unstack(fill_value=0)
        by_date = by_date.reindex(columns=[PRESENT, ABSENT], fill_value=0)
        st.caption("To review or correct a day, pick its date in the sidebar.")
        st.dataframe(by_date.sort_index(ascending=False), width="stretch")

# ---------- Tab: Students ----------
with students_tab:
    show_student_tools(students, records, roster)
