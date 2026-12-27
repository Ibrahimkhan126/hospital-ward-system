"""
Hospital Ward & Patient Management System
Uses direct PostgreSQL connection (IPv4 pooler) for Streamlit Cloud compatibility
"""
import streamlit as st
import pandas as pd
from datetime import date, datetime
import io
import re
import psycopg2
from psycopg2.extras import RealDictCursor

# ==========================================
# 1. SECURE LOGIN GATE (3 roles)
# ==========================================
if "role" not in st.session_state:
    st.session_state.role = None

if st.session_state.role is None:
    st.title("🏥 Hospital Ward Management System")
    st.write("Please enter the password provided by the administrator.")
    pwd = st.text_input("Password", type="password")
    if st.button("Login"):
        if pwd == st.secrets["ADMIN_PASSWORD"]:
            st.session_state.role = "admin"
            st.rerun()
        elif pwd == st.secrets["DOCTOR_PASSWORD"]:
            st.session_state.role = "doctor"
            st.rerun()
        elif pwd == st.secrets["WARD_MASTER_PASSWORD"]:
            st.session_state.role = "ward_master"
            st.rerun()
        else:
            st.error("Incorrect password.")
    st.stop()

# ==========================================
# 2. POSTGRES CONNECTION (IPv4 Pooler)
# ==========================================
def get_conn():
    return psycopg2.connect(st.secrets["DATABASE_URL"])

def query_df(sql, params=None):
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params or ())
            rows = cur.fetchall()
            return pd.DataFrame(rows) if rows else pd.DataFrame()
    finally:
        conn.close()

def execute_sql(sql, params=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
        conn.commit()
    finally:
        conn.close()

# ==========================================
# 3. HELPERS
# ==========================================
def load_wards():
    return query_df("SELECT * FROM wards ORDER BY id")

def load_beds(ward_id=None):
    if ward_id:
        return query_df("SELECT * FROM beds WHERE ward_id = %s ORDER BY id", (ward_id,))
    return query_df("SELECT * FROM beds ORDER BY id")

def load_items():
    return query_df("SELECT * FROM item_types ORDER BY id")

def load_patients(status=None):
    if status:
        return query_df("SELECT * FROM patients WHERE status = %s ORDER BY id DESC", (status,))
    return query_df("SELECT * FROM patients ORDER BY id DESC")

def load_issues(patient_id):
    return query_df("SELECT * FROM item_issues WHERE patient_id = %s", (patient_id,))

def load_tokens(patient_id=None, week_start=None):
    sql = "SELECT * FROM haircut_tokens"
    params = []
    conditions = []
    if patient_id:
        conditions.append("patient_id = %s")
        params.append(patient_id)
    if week_start:
        conditions.append("issued_date >= %s")
        params.append(str(week_start))
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY id DESC"
    return query_df(sql, tuple(params) if params else None)

def load_bills():
    return query_df("SELECT * FROM barber_bills ORDER BY id DESC")
# ==========================================
# 4. HEADER + SIDEBAR
# ==========================================
st.set_page_config(page_title="Hospital Ward System", page_icon="🏥", layout="wide")
st.title("🏥 Hospital Ward & Patient Management System")

role = st.session_state.role

st.sidebar.header("Navigation")
if role == "admin":
    menu = st.sidebar.radio("Menu:", ["📊 Dashboard", "👥 Patients", "🛏️ Wards & Beds", "📦 Item Types", "➕ Admit Patient", "📋 Item Issues", "✂️ Haircut Tokens", "💰 Barber Bills"])
elif role == "doctor":
    menu = st.sidebar.radio("Menu:", ["📊 Dashboard", "➕ Admit Patient", "👥 View Patients"])
else:  # ward_master
    menu = st.sidebar.radio("Menu:", ["📊 Dashboard", "➕ Admit Patient", "👥 View Patients", "📦 Issue Items", "🔄 Discharge & Return", "✂️ Haircut Tokens", "💰 Barber Bills", "📋 Item Types", "🛏️ Wards & Beds"])

if st.sidebar.button("Log Out"):
    st.session_state.role = None
    st.rerun()

st.sidebar.markdown("---")
st.sidebar.caption(f"Logged in as: **{role.replace('_', ' ').title()}**")

# ==========================================
# 5. MENU PAGES
# ==========================================

# ---------- DASHBOARD ----------
if menu == "📊 Dashboard":
    st.subheader("Dashboard")
    wards_df = load_wards()
    beds_df = load_beds()
    patients_df = load_patients(status="admitted")
    items_df = load_items()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Wards", len(wards_df))
    c2.metric("Total Beds", len(beds_df))
    c3.metric("Occupied Beds", int((beds_df["status"] == "occupied").sum()) if not beds_df.empty else 0)
    c4.metric("Admitted Patients", len(patients_df))

    st.markdown("### Ward-wise Bed Status")
    if not wards_df.empty and not beds_df.empty:
        summary = []
        for _, w in wards_df.iterrows():
            wb = beds_df[beds_df["ward_id"] == w["id"]]
            summary.append({
                "Ward": w["ward_name"],
                "Total Beds": len(wb),
                "Occupied": int((wb["status"] == "occupied").sum()),
                "Free": int((wb["status"] == "free").sum()),
            })
        st.dataframe(pd.DataFrame(summary), use_container_width=True, hide_index=True)

# ---------- ADMIT PATIENT ----------
elif menu == "➕ Admit Patient":
    st.subheader("Admit New Patient")
    wards_df = load_wards()
    if wards_df.empty:
        st.warning("No wards configured. Please create wards first.")
    else:
        # Refresh-free form
        ward_options = {f"{r['ward_name']} (Free: {len(beds_df)} beds)": r["id"] for _, r in wards_df.iterrows() if True}
        # Fetch beds later per selected ward
        ward_label = st.selectbox("Select Ward", list(wards_df["ward_name"]))
        ward_id = int(wards_df[wards_df["ward_name"] == ward_label]["id"].iloc[0])
        beds = load_beds(ward_id)
        free_beds = beds[beds["status"] == "free"]

        if free_beds.empty:
            st.error("No free beds in this ward.")
        else:
            bed_label = st.selectbox("Select Free Bed", free_beds["bed_number"].tolist())
            bed_id = int(free_beds[free_beds["bed_number"] == bed_label]["id"].iloc[0])

            with st.form("admit_form", clear_on_submit=True):
                c1, c2 = st.columns(2)
                with c1:
                    name = st.text_input("Patient Name *")
                    father = st.text_input("Father's Name")
                    cnic = st.text_input("CNIC")
                    phone = st.text_input("Phone")
                    age = st.number_input("Age", min_value=0, max_value=120, value=30)
                    gender = st.selectbox("Gender", ["Male", "Female", "Other"])
                with c2:
                    address = st.text_input("Address")
                    diagnosis = st.text_area("Diagnosis / Reason for Admission")
                    admitted_by = st.text_input("Admitted By (Doctor / Ward Master Name)")

                if st.form_submit_button("✅ Admit Patient"):
                    if not name.strip():
                        st.error("Patient Name is required.")
                    else:
                        try:
                            supabase.table("patients").insert({
                                "name": name.strip(),
                                "father_name": father.strip(),
                                "cnic": cnic.strip() or None,
                                "phone": phone.strip(),
                                "address": address.strip(),
                                "age": int(age),
                                "gender": gender,
                                "diagnosis": diagnosis.strip(),
                                "admitted_by": admitted_by.strip(),
                                "ward_id": ward_id,
                                "bed_id": bed_id,
                                "status": "admitted",
                            }).execute()
                            supabase.table("beds").update({"status": "occupied"}).eq("id", bed_id).execute()
                            st.success(f"✅ {name} admitted to {ward_label} — Bed {bed_label}")
                            st.balloons()
                            st.rerun()
                        except Exception as e:
                            st.error(f"Error: {e}")

# ---------- VIEW PATIENTS ----------
elif menu == "👥 Patients" or menu == "👥 View Patients":
    st.subheader("Admitted Patients")
    patients = load_patients(status="admitted")
    if patients.empty:
        st.info("No admitted patients.")
    else:
        wards_df = load_wards()
        beds_df = load_beds()
        # Enrich names
        patients["ward"] = patients["ward_id"].apply(lambda x: wards_df[wards_df["id"] == x]["ward_name"].iloc[0] if not wards_df[wards_df["id"] == x].empty else "")
        patients["bed"] = patients["bed_id"].apply(lambda x: beds_df[beds_df["id"] == x]["bed_number"].iloc[0] if not beds_df[beds_df["id"] == x].empty else "")
        display_cols = ["id", "name", "father_name", "age", "gender", "ward", "bed", "admission_date", "diagnosis", "admitted_by"]
        st.dataframe(patients[display_cols], use_container_width=True, hide_index=True)

        # Quick action: view issues for a selected patient
        st.markdown("---")
        st.markdown("### View Items Issued to a Patient")
        pat_options = patients.apply(lambda r: f"#{r['id']} — {r['name']} ({r['ward']} / {r['bed']})", axis=1).tolist()
        choice = st.selectbox("Select patient", pat_options)
        pid = int(choice.split("#")[1].split(" ")[0])
        issues = load_issues(pid)
        if issues.empty:
            st.info("No items issued to this patient yet.")
        else:
            items_df = load_items()
            issues["item_name"] = issues["item_type_id"].apply(lambda x: items_df[items_df["id"] == x]["item_name"].iloc[0] if not items_df[items_df["id"] == x].empty else "")
            issues["rate"] = issues["item_type_id"].apply(lambda x: items_df[items_df["id"] == x]["rate"].iloc[0] if not items_df[items_df["id"] == x].empty else 0)
            st.dataframe(issues[["item_name", "quantity_issued", "quantity_returned", "status", "issue_date", "return_date", "issued_by"]], use_container_width=True, hide_index=True)

# ---------- ISSUE ITEMS ----------
elif menu == "📦 Issue Items":
    st.subheader("Issue Items to Admitted Patient")
    patients = load_patients(status="admitted")
    items_df = load_items()
    if patients.empty:
        st.info("No admitted patients.")
    elif items_df.empty:
        st.info("No item types configured.")
    else:
        pat_options = patients.apply(lambda r: f"#{r['id']} — {r['name']}", axis=1).tolist()
        choice = st.selectbox("Select patient", pat_options)
        pid = int(choice.split("#")[1].split(" ")[0])

        with st.form("issue_form"):
            item_name = st.selectbox("Item", items_df["item_name"].tolist())
            item_id = int(items_df[items_df["item_name"] == item_name]["id"].iloc[0])
            qty = st.number_input("Quantity", min_value=1, value=1)
            issued_by = st.text_input("Issued By", value=role.replace("_", " ").title())
            remarks = st.text_input("Remarks (optional)")

            if st.form_submit_button("✅ Issue Item"):
                try:
                    supabase.table("item_issues").insert({
                        "patient_id": pid,
                        "item_type_id": item_id,
                        "quantity_issued": int(qty),
                        "quantity_returned": 0,
                        "issued_by": issued_by.strip(),
                        "remarks": remarks.strip(),
                        "status": "issued",
                    }).execute()
                    st.success(f"✅ {qty} × {item_name} issued.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Error: {e}")

# ---------- DISCHARGE & RETURN ----------
elif menu == "🔄 Discharge & Return":
    st.subheader("Discharge Patient & Return Items")
    patients = load_patients(status="admitted")
    if patients.empty:
        st.info("No admitted patients.")
    else:
        pat_options = patients.apply(lambda r: f"#{r['id']} — {r['name']}", axis=1).tolist()
        choice = st.selectbox("Select patient to discharge", pat_options)
        pid = int(choice.split("#")[1].split(" ")[0])
        patient_row = patients[patients["id"] == pid].iloc[0]

        issues = load_issues(pid)
        if issues.empty:
            st.info("No items issued to this patient.")
            total_recoverable = 0
        else:
            items_df = load_items()
            issues["item_name"] = issues["item_type_id"].apply(lambda x: items_df[items_df["id"] == x]["item_name"].iloc[0] if not items_df[items_df["id"] == x].empty else "")
            issues["rate"] = issues["item_type_id"].apply(lambda x: items_df[items_df["id"] == x]["rate"].iloc[0] if not items_df[items_df["id"] == x].empty else 0)

            st.markdown("### Items Issued")
            total_recoverable = 0
            for idx, row in issues.iterrows():
                st.write(f"**{row['item_name']}** — Issued: {row['quantity_issued']}, Rate: {row['rate']} PKR")
                returned = st.number_input(f"Returned qty for {row['item_name']}", min_value=0, max_value=int(row["quantity_issued"]), value=int(row["quantity_returned"]), key=f"ret_{row['id']}")
                lost = int(row["quantity_issued"]) - int(returned)
                recoverable = lost * int(row["rate"])
                total_recoverable += recoverable
                st.caption(f"Missing: {lost} × {row['rate']} = **{recoverable} PKR**")

        st.markdown("---")
        st.metric("Total Recoverable Amount", f"{total_recoverable} PKR")

        remarks = st.text_area("Discharge Remarks")
        confirm = st.checkbox("I confirm discharge of this patient.")
        if st.button("🚪 Discharge Patient", disabled=not confirm):
            try:
                # Update item issues
                for idx, row in issues.iterrows():
                    returned_val = st.session_state.get(f"ret_{row['id']}", row["quantity_returned"])
                    lost = int(row["quantity_issued"]) - int(returned_val)
                    new_status = "returned" if lost == 0 else ("lost" if returned_val == 0 else "returned")
                    supabase.table("item_issues").update({
                        "quantity_returned": int(returned_val),
                        "return_date": str(date.today()),
                        "status": new_status,
                    }).eq("id", int(row["id"])).execute()

                # Discharge patient
                supabase.table("patients").update({
                    "status": "discharged",
                    "discharge_date": str(date.today()),
                    "discharge_remarks": remarks.strip(),
                }).eq("id", pid).execute()

                # Free bed
                supabase.table("beds").update({"status": "free"}).eq("id", int(patient_row["bed_id"])).execute()
                st.success("✅ Patient discharged. Bed freed.")
                st.balloons()
                st.rerun()
            except Exception as e:
                st.error(f"Error: {e}")

# ---------- HAIRCUT TOKENS ----------
elif menu == "✂️ Haircut Tokens":
    st.subheader("Haircut Tokens (Daily Issue)")
    patients = load_patients(status="admitted")
    if patients.empty:
        st.info("No admitted patients.")
    else:
        pat_options = patients.apply(lambda r: f"#{r['id']} — {r['name']}", axis=1).tolist()
        choice = st.selectbox("Select patient", pat_options)
        pid = int(choice.split("#")[1].split(" ")[0])

        with st.form("token_form"):
            rate = st.number_input("Rate per token (PKR)", min_value=0, value=70)
            if st.form_submit_button("✂️ Issue Haircut Token"):
                try:
                    # Generate token number
                    count_resp = supabase.table("haircut_tokens").select("id", count="exact").execute()
                    n = (count_resp.count or 0) + 1
                    token_no = f"HT-{date.today().year}-{n:04d}"
                    supabase.table("haircut_tokens").insert({
                        "patient_id": pid,
                        "token_number": token_no,
                        "issued_date": str(date.today()),
                        "issued_by": role.replace("_", " ").title(),
                        "status": "issued",
                        "rate": int(rate),
                    }).execute()
                    st.success(f"✅ Token {token_no} issued.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Error: {e}")

        st.markdown("### All Haircut Tokens")
        tokens = load_tokens()
        if tokens.empty:
            st.info("No tokens issued yet.")
        else:
            patients_full = load_patients()
            tokens["patient_name"] = tokens["patient_id"].apply(lambda x: patients_full[patients_full["id"] == x]["name"].iloc[0] if not patients_full[patients_full["id"] == x].empty else "")
            st.dataframe(tokens[["token_number", "patient_name", "issued_date", "issued_by", "status", "rate"]], use_container_width=True, hide_index=True)

# ---------- BARBER BILLS ----------
elif menu == "💰 Barber Bills":
    st.subheader("Weekly Barber Bill")
    st.caption("Barber bill is calculated from all haircut tokens issued this week and sanctioned by Ward Master.")

    today = date.today()
    week_start = st.date_input("Week Start (Monday)", value=today - pd.Timedelta(days=today.weekday()))
    week_end = st.date_input("Week End (Sunday)", value=week_start + pd.Timedelta(days=6))

    # Fetch tokens in that range
    tokens_in_week = load_tokens(week_start=week_start)
    if not tokens_in_week.empty:
        tokens_in_week = tokens_in_week[pd.to_datetime(tokens_in_week["issued_date"]).dt.date <= week_end]

    total_tokens = len(tokens_in_week)
    rate = 70
    st.metric("Tokens Issued this Week", total_tokens)
    st.metric("Rate per Token", f"{rate} PKR")
    st.metric("Total Barber Bill", f"{total_tokens * rate} PKR")

    barber_name = st.text_input("Barber Name", value="Barber")
    sanctioned_by = st.text_input("Sanctioned By", value=role.replace("_", " ").title())

    if st.button("✅ Sanction Weekly Bill", disabled=total_tokens == 0):
        try:
            supabase.table("barber_bills").insert({
                "barber_name": barber_name.strip(),
                "week_start": str(week_start),
                "week_end": str(week_end),
                "total_tokens": total_tokens,
                "rate_per_token": rate,
                "total_amount": total_tokens * rate,
                "sanctioned_by": sanctioned_by.strip(),
                "sanctioned_date": str(date.today()),
            }).execute()
            st.success(f"✅ Bill sanctioned: {total_tokens} tokens × {rate} PKR = {total_tokens * rate} PKR")
            st.rerun()
        except Exception as e:
            st.error(f"Error: {e}")

    st.markdown("### Previous Barber Bills")
    bills = load_bills()
    if bills.empty:
        st.info("No bills sanctioned yet.")
    else:
        st.dataframe(bills, use_container_width=True, hide_index=True)

# ---------- WARDS & BEDS MANAGEMENT ----------
elif menu == "🛏️ Wards & Beds":
    st.subheader("Wards & Beds")
    wards_df = load_wards()
    beds_df = load_beds()

    if wards_df.empty:
        st.info("No wards. Please create wards.")
    else:
        st.markdown("### Ward Overview")
        summary = []
        for _, w in wards_df.iterrows():
            wb = beds_df[beds_df["ward_id"] == w["id"]]
            summary.append({
                "Ward": w["ward_name"],
                "Total Beds": len(wb),
                "Occupied": int((wb["status"] == "occupied").sum()),
                "Free": int((wb["status"] == "free").sum()),
                "Incharge": w.get("incharge", ""),
            })
        st.dataframe(pd.DataFrame(summary), use_container_width=True, hide_index=True)

        st.markdown("### Bed Details (per ward)")
        ward_label = st.selectbox("Select Ward", wards_df["ward_name"].tolist())
        ward_id = int(wards_df[wards_df["ward_name"] == ward_label]["id"].iloc[0])
        beds = load_beds(ward_id)
        st.dataframe(beds[["bed_number", "status"]], use_container_width=True, hide_index=True)

        st.markdown("### Add New Bed")
        with st.form("add_bed_form"):
            new_bed_number = st.text_input("Bed Number (e.g., B-31)")
            if st.form_submit_button("Add Bed"):
                if new_bed_number.strip():
                    try:
                        supabase.table("beds").insert({
                            "ward_id": ward_id,
                            "bed_number": new_bed_number.strip(),
                            "status": "free",
                        }).execute()
                        st.success("Bed added.")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Error: {e}")

# ---------- ITEM TYPES MANAGEMENT ----------
elif menu == "📦 Item Types":
    st.subheader("Item Types")
    items = load_items()
    if items.empty:
        st.info("No item types.")
    else:
        st.dataframe(items[["item_name", "category", "unit", "chargeable", "rate"]], use_container_width=True, hide_index=True)

    st.markdown("### Add New Item Type")
    with st.form("add_item_form"):
        name = st.text_input("Item Name *")
        category = st.text_input("Category", value="Linen")
        unit = st.text_input("Unit", value="Piece")
        chargeable = st.checkbox("Chargeable if lost", value=True)
        rate = st.number_input("Rate (PKR)", min_value=0, value=100)

        if st.form_submit_button("Add Item Type"):
            if name.strip():
                try:
                    supabase.table("item_types").insert({
                        "item_name": name.strip(),
                        "category": category.strip(),
                        "unit": unit.strip(),
                        "chargeable": bool(chargeable),
                        "rate": int(rate),
                    }).execute()
                    st.success("Item type added.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Error: {e}")

# ---------- ITEM ISSUES (Admin view of all) ----------
elif menu == "📋 Item Issues":
    st.subheader("All Item Issues")
    r = supabase.table("item_issues").select("*").order("id", desc=True).execute()
    issues = pd.DataFrame(r.data) if r.data else pd.DataFrame()
    if issues.empty:
        st.info("No issues yet.")
    else:
        patients = load_patients()
        items_df = load_items()
        issues["patient_name"] = issues["patient_id"].apply(lambda x: patients[patients["id"] == x]["name"].iloc[0] if not patients[patients["id"] == x].empty else "")
        issues["item_name"] = issues["item_type_id"].apply(lambda x: items_df[items_df["id"] == x]["item_name"].iloc[0] if not items_df[items_df["id"] == x].empty else "")
        st.dataframe(issues[["id", "patient_name", "item_name", "quantity_issued", "quantity_returned", "status", "issue_date", "return_date", "issued_by"]], use_container_width=True, hide_index=True)

# ==========================================
# FOOTER
# ==========================================
st.markdown("---")
st.caption("Hospital Ward Management System | Data stored in Supabase")
