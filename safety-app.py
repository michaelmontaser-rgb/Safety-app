import re
from datetime import date
import gspread
import pytesseract
import streamlit as st
from google.oauth2.service_account import Credentials
from PIL import Image

SHEET_URL = "https://docs.google.com/spreadsheets/d/12iz38XucMF2hXbe-RlDgkAgIeOVwkFbNtOVf__QfvlU/edit?gid=0#gid=0"
WORKSHEET_NAME = "Employees"

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

VIOLATION_TYPES = [
    "عدم ارتداء مهمات الوقاية الشخصية (PPE)",
    "العمل بدون تصريح ساري",
    "عدم الالتزام باشتراطات العمل الساخن / العزل",
    "سوء تخزين أو عدم تأمين المعدات والخامات",
    "إعاقة ممرات أو مخارج الطوارئ",
    "أخرى",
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


def extract_text_from_image(uploaded_file) -> str:
    if not uploaded_file:
        return ""
    image = Image.open(uploaded_file)
    try:
        return pytesseract.image_to_string(image, lang="ara+eng").strip()
    except Exception:
        return pytesseract.image_to_string(image, lang="eng").strip()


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
        return []
    norm_query = normalize_text(query)
    return [emp for emp in employees if norm_query in emp["search_key"]]


def employee_lookup_widget(label: str, input_key: str, select_key: str, all_employees: list[dict]) -> dict | None:
    typed = st.text_input(
        label,
        key=input_key,
        placeholder="اكتب أي جزء من الاسم ليظهر لك من الشيت...",
    )
    if not typed.strip():
        return None

    matches = search_employees(typed, all_employees)
    if not matches:
        st.caption("لا يوجد اسم مطابق في الشيت بعد — يمكنك تعديل الكتابة أو استخدام الاسم كما كتبته.")
        return {
            "display_name": typed.strip(),
            "title": "",
            "matched_in_sheet": False,
        }

    options = {
        f"{m['display_name']}" + (f" — {m['title']}" if m["title"] else ""): m
        for m in matches
    }
    chosen_label = st.selectbox("اختر الاسم الصحيح من الاقتراحات", list(options.keys()), key=select_key)
    chosen = dict(options[chosen_label])
    chosen["matched_in_sheet"] = True
    return chosen


st.set_page_config(page_title="Safety Permit App", layout="wide")
st.title("نظام إدارة تصاريح السلامة")

if st.button("تحديث البيانات من الشيت"):
    st.cache_data.clear()
    st.rerun()

try:
    all_employees = load_employees_from_sheet(SHEET_URL, WORKSHEET_NAME)
except Exception as e:
    st.error(f"تعذر قراءة بيانات العاملين من Google Sheets: {e}")
    st.stop()

st.session_state.setdefault("permit_names", [])
st.session_state.setdefault("ocr_extracted_text", "")
st.session_state.setdefault("saved_records", [])

# 1. تصوير / رفع صور التصريح وتعديل الأسماء الموجودة في التصريح
st.subheader("1. تصوير التصريح وتعديل / مطابقة الأسماء اللي فيه")
col_front, col_back = st.columns(2)

with col_front:
    front_img = st.file_uploader(
        "صورة وش التصريح",
        type=["png", "jpg", "jpeg", "webp"],
        key="permit_front",
    )
    if front_img:
        st.image(front_img, caption="وش التصريح", use_container_width=True)

with col_back:
    back_img = st.file_uploader(
        "صورة ظهر التصريح",
        type=["png", "jpg", "jpeg", "webp"],
        key="permit_back",
    )
    if back_img:
        st.image(back_img, caption="ظهر التصريح", use_container_width=True)

if st.button("قراءة النص من الصور (للمساعدة فقط)"):
    texts = []
    if front_img:
        t_front = extract_text_from_image(front_img)
        if t_front:
            texts.append(f"--- وش التصريح ---\n{t_front}")
    if back_img:
        t_back = extract_text_from_image(back_img)
        if t_back:
            texts.append(f"--- ظهر التصريح ---\n{t_back}")

    if texts:
        st.session_state["ocr_extracted_text"] = "\n\n".join(texts)
        st.info("تم استخراج محاولة أولية للنص — راجع وعدّل الأسماء أو الملاحظات بالأسفل لأن خط اليد قد يحتاج تصحيح.")
    else:
        st.warning("ارفع صورة الوش أو الظهر أولاً.")

extracted_notes = st.text_area(
    "النص المستخرج / تعديل الأسماء والملاحظات اللي في التصريح",
    value=st.session_state["ocr_extracted_text"],
    height=110,
)

st.markdown("**إضافة أو تصحيح أسماء الأشخاص المذكورين في التصريح:**")
permit_candidate = employee_lookup_widget(
    "اكتب اسم الشخص الموجود في التصريح لتصحيحه أو اختياره",
    input_key="permit_name_search",
    select_key="permit_name_select",
    all_employees=all_employees,
)

if permit_candidate and st.button("إضافة الاسم لقائمة التصريح"):
    name_val = permit_candidate["display_name"]
    if name_val not in [x["الاسم"] for x in st.session_state["permit_names"]]:
        st.session_state["permit_names"].append({
            "الاسم": name_val,
            "الوظيفة": permit_candidate.get("title", ""),
        })
        st.success(f"تمت إضافة: {name_val}")

if st.session_state["permit_names"]:
    st.markdown("**الأسماء المعتمدة في هذا التصريح:**")
    for i, item in enumerate(st.session_state["permit_names"]):
        c1, c2 = st.columns([5, 1])
        with c1:
            role_txt = f" — {item['الوظيفة']}" if item.get("الوظيفة") else ""
            st.write(f"• {item['الاسم']}{role_txt}")
        with c2:
            if st.button("حذف", key=f"del_permit_name_{i}"):
                st.session_state["permit_names"].pop(i)
                st.rerun()

st.divider()

# 2. بيانات التصريح
st.subheader("2. بيانات التصريح")
permit_number = st.text_input("رقم التصريح", placeholder="مثال: PTW-2026-001")
permit_date = st.date_input("تاريخ التصريح", value=date.today())
permit_type = st.selectbox(
    "نوع التصريح",
    ["عمل ساخن (Hot Work)", "أماكن مغلقة (Confined Space)", "عمل على ارتفاعات", "أعمال كهرباء", "أخرى"],
)

st.divider()

# 3. تسجيل مخالفة (اختياري) — اكتب اسم الشخص وهتظهر اقتراحاته فوراً
st.subheader("3. تسجيل مخالفة (اختياري)")

with st.expander("إضافة مخالفة على شخص (اختياري)", expanded=True):
    violator = employee_lookup_widget(
        "اكتب اسم الشخص المخالف ليظهر لك من الشيت",
        input_key="violator_name_search",
        select_key="violator_name_select",
        all_employees=all_employees,
    )

    violation_choice = st.selectbox(
        "نوع المخالفة",
        ["لا توجد مخالفة"] + VIOLATION_TYPES,
    )

    custom_violation_text = ""
    if violation_choice == "أخرى":
        custom_violation_text = st.text_input(
            "اكتب نوع المخالفة بنفسك",
            placeholder="اكتب نوع المخالفة هنا...",
        )

    violation_details = st.text_area(
        "تفاصيل المخالفة (اختياري)",
        placeholder="مثال: غير ملتزم بمهمات الوقاية الشخصية...",
        height=85,
    )

    violation_photo = st.file_uploader(
        "صورة المخالفة (اختياري)",
        type=["png", "jpg", "jpeg", "webp"],
        key="violation_photo",
    )
    if violation_photo:
        st.image(violation_photo, caption="صورة المخالفة", use_container_width=True)

if st.button("حفظ التصريح"):
    permit_names_str = "، ".join([x["الاسم"] for x in st.session_state["permit_names"]])
    violator_name = violator["display_name"] if violator else ""
    violator_title = violator.get("title", "") if violator else ""

    if violation_choice == "لا توجد مخالفة":
        final_violation_type = "لا توجد مخالفة"
    elif violation_choice == "أخرى":
        final_violation_type = custom_violation_text.strip() or "أخرى (غير محددة)"
    else:
        final_violation_type = violation_choice

    st.session_state["saved_records"].append({
        "رقم التصريح": permit_number.strip(),
        "التاريخ": str(permit_date),
        "نوع التصريح": permit_type,
        "أسماء التصريح": permit_names_str,
        "المخالف": violator_name,
        "وظيفة المخالف": violator_title,
        "نوع المخالفة": final_violation_type,
        "تفاصيل المخالفة": violation_details.strip(),
        "صورة مخالفة مرفقة": "نعم" if violation_photo else "لا",
        "النص / ملاحظات التصريح": extracted_notes.strip(),
    })
    st.success("تم حفظ التصريح بنجاح.")

if st.session_state["saved_records"]:
    st.markdown("### السجلات المضافة في هذه الجلسة")
    st.dataframe(st.session_state["saved_records"], use_container_width=True)
