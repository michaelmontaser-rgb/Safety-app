import re
import gspread
import streamlit as st
from google.oauth2.service_account import Credentials

SHEET_URL = "https://docs.google.com/spreadsheets/d/12iz38XucMF2hXbe-RlDgkAgIeOVwkFbNtOVf__QfvlU/edit?gid=0#gid=0"
WORKSHEET_NAME = "Employees"

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


def normalize_text(text: str) -> str:
    """توحيد بعض الحروف العربية وتصغير الإنجليزية لتسهيل البحث."""
    if not text:
        return ""
    text = str(text).strip().lower()
    text = re.sub(r"[أإآا]", "ا", text)
    text = re.sub(r"ى", "ي", text)
    text = re.sub(r"ة", "ه", text)
    text = re.sub(r"\s+", " ", text)
    return text


@st.cache_data(ttl=60)
def load_employees_from_sheet(sheet_url: str, worksheet_name: str) -> list[dict]:
    creds_info = dict(st.secrets["gcp_service_account"])
    creds = Credentials.from_service_account_info(creds_info, scopes=SCOPES)
    client = gspread.authorize(creds)

    spreadsheet = client.open_by_url(sheet_url)
    worksheet = spreadsheet.worksheet(worksheet_name)
    records = worksheet.get_all_records()

    employees = []
    for row in records:
        name_en = str(row.get("Name", "")).strip()
        title = str(row.get("Title", "")).strip()
        name_ar = str(row.get("الاسم", "")).strip()

        display_name = name_ar or name_en
        if not display_name:
            continue

        searchable_parts = [p for p in [name_ar, name_en, title] if p]
        employees.append({
            "display_name": display_name,
            "name_ar": name_ar,
            "name_en": name_en,
            "title": title,
            "search_key": normalize_text(" ".join(searchable_parts)),
        })
    return employees


def search_employees(query: str, employees: list[dict]) -> list[dict]:
    if not query or not query.strip():
        return employees
    norm_query = normalize_text(query)
    return [emp for emp in employees if norm_query in emp["search_key"]]


st.set_page_config(page_title="Safety Permit App", layout="wide")
st.title("نظام إدارة تصاريح السلامة")

st.subheader("البحث عن عامل")

try:
    all_employees = load_employees_from_sheet(SHEET_URL, WORKSHEET_NAME)
except Exception as e:
    st.error(f"تعذر قراءة بيانات العاملين من Google Sheets: {e}")
    st.stop()

query = st.text_input(
    "اكتب أي جزء من الاسم (الأول، الأوسط، أو الأخير)",
    placeholder="مثال: عماد، العسوي، عبدالرحمن، حسين...",
)

matches = search_employees(query, all_employees)

if matches:
    options = {
        f"{m['display_name']}" + (f" — {m['title']}" if m["title"] else ""): m
        for m in matches
    }
    selected_label = st.selectbox("الأسماء المقترحة", list(options.keys()))
    selected_emp = options[selected_label]
    st.success(f"تم اختيار: {selected_emp['display_name']}")
else:
    st.warning("لا توجد أسماء مطابقة لبحثك.")
