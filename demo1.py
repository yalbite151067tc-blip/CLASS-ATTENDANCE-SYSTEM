import csv
import io
import os
import uuid
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

DATA = Path(__file__).parent / "data"
STUDENTS, ATTENDANCE = DATA / "students.csv", DATA / "attendance.csv"
PRESENT, ABSENT, UNMARKED = "Present", "Absent", "Not marked"
GREEN, RED = "#1f7a4d", "#b3362d"


# ---------- Storage ----------
def load_csv(path, columns):
    try:
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
    except (FileNotFoundError, pd.errors.EmptyDataError):
        return pd.DataFrame(columns=columns)
    return df.reindex(columns=columns, fill_value="")


def save_csv(df, path):
    """Write to a temp file first so a crash can't leave a half-written CSV."""
    DATA.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_csv(tmp, index=False)
    os.replace(tmp, path)


def done(message):
    st.session_state.flash = message
    st.rerun()


# ---------- Students ----------
def clean(name):
    return " ".join(name.split())


def name_error(name, students, own_id=None):
    if not name:
        return "Enter a name."
    if len(name) > 60:
        return "Keep names to 60 characters or fewer."
    others = students[students.id != own_id]
    if name.casefold() in {n.casefold() for n in others.name}:
        return f"{name} is already on the list. Add an initial to tell them apart."
    return None


def add_names(names, students):
    added, skipped = 0, 0
    for raw in names:
        name = clean(raw)
        if name_error(name, students):
            skipped += 1
            continue
        students.loc[len(students)] = [uuid.uuid4().hex, name]
        added += 1
    return added, skipped


def mark_all(keys):
    for key in keys:
        st.session_state[key] = PRESENT


st.set_page_config(page_title="Class Attendance", page_icon="📋", layout="wide")

students = load_csv(STUDENTS, ["id", "name"])
records = load_csv(ATTENDANCE, ["date", "student_id", "status"])
# One record per student per date; drop bad statuses and removed students.
records = records[records.status.isin([PRESENT, ABSENT])
                & records.student_id.isin(students.id)]
records = records.drop_duplicates(["date", "student_id"], keep="last")
roster = students.sort_values("name", key=lambda s: s.str.casefold())


# ---------- Student tools (shown in the Students tab) ----------
def student_tools():
    st.subheader("Add a student")
    with st.form("add", clear_on_submit=True):
        new_name = st.text_input("Student name")
        if st.form_submit_button("Add student"):
            name = clean(new_name)
            error = name_error(name, students)
            if error:
                st.error(error)
            else:
                add_names([name], students)
                save_csv(students, STUDENTS)
                done(f"Added {name}.")

    with st.expander("Upload a class list"):
        upload = st.file_uploader("CSV or text file, one name per line", type=["csv", "txt"])
        if upload and st.button("Add names from file"):
            try:
                rows = csv.reader(io.StringIO(upload.getvalue().decode("utf-8-sig")))
                names = [row[0] for row in rows if row]
            except (UnicodeDecodeError, csv.Error):
                st.error("That file couldn't be read. Save it as UTF-8 CSV or text.")
            else:
                if names and clean(names[0]).casefold() in {"name", "student name"}:
                    names = names[1:]
                added, skipped = add_names(names, students)
                save_csv(students, STUDENTS)
                done(f"Added {added} students. Skipped {skipped} blank, long or duplicate names.")

    if not students.empty:
        with st.expander("Edit or remove a student"):
            names_by_id = dict(zip(roster.id, roster.name))
            # A roster-derived key drops stale selection state after a student is removed.
            select_key = "student_select_" + "_".join(names_by_id)
            sid = st.selectbox("Student", list(names_by_id), format_func=names_by_id.get, key=select_key)
            renamed = st.text_input("New name", names_by_id[sid], key=f"rename_{sid}")
            if st.button("Save name"):
                name = clean(renamed)
                error = name_error(name, students, sid)
                if error:
                    st.error(error)
                else:
                    students.loc[students.id == sid, "name"] = name
                    save_csv(students, STUDENTS)
                    done(f"Renamed to {name}.")
            sure = st.checkbox("Also delete their attendance history", key=f"sure_{sid}")
            if st.button("Remove student", disabled=not sure):
                save_csv(students[students.id != sid], STUDENTS)
                save_csv(records[records.student_id != sid], ATTENDANCE)
                done(f"Removed {names_by_id[sid]}.")


# ---------- Sidebar ----------
with st.sidebar:
    chosen = st.date_input("Attendance date", date.today())
    day = chosen.isoformat()

# ---------- Header and metrics ----------
st.title("Class Attendance System")
st.caption(f"{chosen:%A, %d %B %Y}")
if "flash" in st.session_state:
    st.success(st.session_state.pop("flash"))

if students.empty:
    st.info("Your class list is empty. Add a student or upload a class list below.")
    student_tools()
    st.stop()

today = records[records.date == day]
status = dict(zip(today.student_id, today.status))
present = sum(v == PRESENT for v in status.values())
absent = sum(v == ABSENT for v in status.values())
unmarked = len(students) - len(status)

c1, c2, c3 = st.columns(3)
c1.metric("Total students", len(students), border=True)
c2.metric("Present", present, border=True)
c3.metric("Attendance rate", f"{present / len(students):.0%}",
        help="Present ÷ total students in the class", border=True)

take, dash, history, manage = st.tabs(
    ["Take attendance", "Dashboard", "Saved dates", "Students"])

# ---------- Take attendance ----------
with take:
    keys = {sid: f"mark_{day}_{sid}" for sid in roster.id}
    st.button("Mark all present", on_click=mark_all, args=(list(keys.values()),))
    for sid, name in zip(roster.id, roster.name):
        if keys[sid] not in st.session_state and sid in status:
            st.session_state[keys[sid]] = status[sid]
        with st.container(border=True):
            st.radio(name, [PRESENT, ABSENT], index=None, key=keys[sid], horizontal=True,
                    format_func={PRESENT: ":green[Present]", ABSENT: ":red[Absent]"}.get)

    marks = {sid: st.session_state.get(k) for sid, k in keys.items()}
    changes = sum(value != status.get(sid) for sid, value in marks.items())
    if changes:
        st.warning(f"{changes} unsaved change(s). Save before switching dates.")
    if st.button("Save attendance", type="primary", disabled=not changes):
        new = pd.DataFrame(
            [(day, sid, value) for sid, value in marks.items() if value],
            columns=records.columns)
        save_csv(pd.concat([records[records.date != day], new]), ATTENDANCE)
        done(f"Attendance saved for {day}.")

# ---------- Dashboard ----------
with dash:
    if not status:
        st.info("No attendance saved for this date. Mark students under Take attendance.")
    else:
        if unmarked:
            st.warning(f"{unmarked} student(s) not marked yet.")
        left, right = st.columns([2, 3])
        with left:
            counts = pd.DataFrame({"Status": [PRESENT, ABSENT], "Students": [present, absent]})
            st.bar_chart(counts.set_index("Status"), y="Students", width="stretch")
        with right:
            for label, box in ((PRESENT, st.success), (ABSENT, st.error)):
                who = [n for s, n in zip(roster.id, roster.name) if status.get(s) == label]
                box(f"**{label} ({len(who)}):** {', '.join(who) or 'none'}")

    totals = {label: records[records.status == label].student_id.value_counts()
            for label in (PRESENT, ABSENT)}
    table = pd.DataFrame({
        "Student": roster.name,
        "Status": [status.get(s, UNMARKED) for s in roster.id],
        "Days present": [int(totals[PRESENT].get(s, 0)) for s in roster.id],
        "Days absent": [int(totals[ABSENT].get(s, 0)) for s in roster.id],
    })
    colours = {PRESENT: f"background-color:{GREEN};color:white",
            ABSENT: f"background-color:{RED};color:white"}
    st.dataframe(table.style.map(lambda v: colours.get(v, ""), subset=["Status"]),
                hide_index=True, width="stretch")

# ---------- Saved dates ----------
with history:
    if records.empty:
        st.info("Saved dates will appear here after you save attendance.")
    else:
        by_date = records.groupby(["date", "status"]).size().unstack(fill_value=0)
        by_date = by_date.reindex(columns=[PRESENT, ABSENT], fill_value=0)
        st.caption("To review or correct a day, pick its date in the sidebar.")
        st.dataframe(by_date.sort_index(ascending=False), width="stretch")

# ---------- Students ----------
with manage:
    student_tools()




