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
    if not text:
        return ""
    text = str(text).strip().lower()
    text = re.sub(r"[أإآا]", "ا", text)
    text = re.sub(r"ى", "ي", text)
    text = re.sub(r"ة", "ه", text)
    text = re.sub(r"\s+", " ", text)
    return text


@st.cache_data(ttl=15)
def load_employees_from_sheet(sheet_url: str, worksheet_name: str) -> list[dict]:
    creds_info = dict(st.secrets["gcp_service_account"])
    creds = Credentials.from_service_account_info(creds_info, scopes=SCOPES)
    client = gspread.authorize(creds)

    spreadsheet = client.open_by_url(sheet_url)
    worksheet = spreadsheet.worksheet(worksheet_name)
    rows = worksheet.get_all_values()

    if not rows:
        return []

    headers = [str(h).strip() for h in rows[0]]
    employees = []

    for idx, row in enumerate(rows[1:], start=2):
        cells = [str(c).strip() for c in row]
        if not any(cells):
            continue

        row_map = {
            headers[i]: cells[i]
            for i in range(min(len(headers), len(cells)))
            if headers[i]
        }
        name_ar = row_map.get("الاسم", "")
        name_en = row_map.get("Name", "")
        title = row_map.get("Title", "")

        fallback_values = [c for c in cells if c]
        display_name = name_ar or name_en or (fallback_values[0] if fallback_values else "")
        if not display_name:
            continue

        search_key = normalize_text(" ".join(fallback_values))
        employees.append({
            "row_num": idx,
            "display_name": display_name,
            "name_ar": name_ar,
            "name_en": name_en,
            "title": title,
            "search_key": search_key,
        })

    return employees


def search_employees(query: str, employees: list[dict]) -> list[dict]:
    if not query or not query.strip():
        return employees
    norm_query = normalize_text(query)
    return [emp for emp in employees if norm_query in emp["search_key"]]


st.set_page_config(page_title="Safety Permit App", layout="wide")
st.title("نظام إدارة تصاريح السلامة")

if st.button("تحديث البيانات من الشيت"):
    st.cache_data.clear()
    st.rerun()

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
