import io
import re
from datetime import date, datetime
import gspread
import streamlit as st
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

SHEET_URL = "https://docs.google.com/spreadsheets/d/12iz38XucMF2hXbe-RlDgkAgIeOVwkFbNtOVf__QfvlU/edit?gid=0#gid=0"
LOG_WORKSHEET_NAME = "Permit_Logs"
DRAFT_WORKSHEET_NAME = "Draft_State"
DRIVE_FOLDER_ID = ""

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

PERMIT_TYPES = [
    "العمل أسفل القطار",
    "العمل بداخل القطار",
    "العمل أعلى القطار",
    "عمل ساخن",
    "أماكن مغلقة",
    "عمل على ارتفاعات",
    "أعمال كهرباء",
    "أخرى",
]

VIOLATION_TYPES = [
    "عدم ارتداء مهمات الوقاية الشخصية (PPE)",
    "العمل بدون تصريح ساري",
    "عدم الالتزام باشتراطات العمل الساخن / العزل",
    "سوء تخزين أو عدم تأمين المعدات والخامات",
    "إعاقة ممرات أو مخارج الطوارئ",
    "أخرى",
]

DRAFT_KEYS = [
    "manual_names_input",
    "permit_number_input",
    "permit_date_input",
    "permit_type_select",
    "violation_choice_select",
    "custom_violation_input",
    "violation_notes_input",
    "draft_front_link",
    "draft_back_link",
    "draft_violation_link",
]

st.set_page_config(page_title="تسجيل التصاريح والمخالفات", layout="centered")


def get_credentials():
    creds_info = dict(st.secrets["gcp_service_account"])
    return Credentials.from_service_account_info(creds_info, scopes=SCOPES)


def get_or_create_worksheet(sheet_url: str, worksheet_name: str, headers: list[str]):
    creds = get_credentials()
    client = gspread.authorize(creds)
    spreadsheet = client.open_by_url(sheet_url)

    try:
        ws = spreadsheet.worksheet(worksheet_name)
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title=worksheet_name, rows=1000, cols=max(len(headers), 10))
        ws.append_row(headers)
        return ws

    existing = ws.get_all_values()
    if not existing:
        ws.append_row(headers)
    return ws


def load_draft_from_sheet() -> tuple[dict, str]:
    headers = ["updated_at", "field_name", "field_value"]
    try:
        ws = get_or_create_worksheet(SHEET_URL, DRAFT_WORKSHEET_NAME, headers)
        rows = ws.get_all_values()
        data = {}
        for row in rows[1:]:
            if len(row) >= 3 and str(row[1]).strip():
                data[str(row[1]).strip()] = str(row[2])
        return data, ""
    except Exception as e:
        return {}, str(e)


def save_draft_to_sheet(state_map: dict) -> str:
    headers = ["updated_at", "field_name", "field_value"]
    try:
        ws = get_or_create_worksheet(SHEET_URL, DRAFT_WORKSHEET_NAME, headers)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        rows = [[now_str, k, str(v)] for k, v in state_map.items()]
        ws.clear()
        ws.append_row(headers)
        if rows:
            ws.append_rows(rows, value_input_option="USER_ENTERED")
        return ""
    except Exception as e:
        return str(e)


def clear_draft_in_sheet() -> str:
    headers = ["updated_at", "field_name", "field_value"]
    try:
        ws = get_or_create_worksheet(SHEET_URL, DRAFT_WORKSHEET_NAME, headers)
        ws.clear()
        ws.append_row(headers)
        return ""
    except Exception as e:
        return str(e)


def load_recent_logs(sheet_url: str, worksheet_name: str, limit: int = 15) -> list[dict]:
    headers = [
        "تاريخ التسجيل",
        "اسم العامل",
        "رقم التصريح",
        "تاريخ التصريح",
        "نوع التصريح",
        "إثبات صورة التصريح",
        "نوع المخالفة",
        "تفاصيل المخالفة",
        "إثبات صورة المخالفة",
    ]
    try:
        ws = get_or_create_worksheet(sheet_url, worksheet_name, headers)
        rows = ws.get_all_values()
        if len(rows) <= 1:
            return []
        sheet_headers = [str(h).strip() for h in rows[0]]
        records = []
        for row in rows[1:]:
            if not any(str(c).strip() for c in row):
                continue
            item = {
                sheet_headers[i] if i < len(sheet_headers) else f"عمود {i+1}": str(row[i]).strip()
                for i in range(len(row))
            }
            records.append(item)
        return list(reversed(records[-limit:]))
    except Exception:
        return []


def upload_proof_to_drive(uploaded_file, prefix: str) -> tuple[str, bool]:
    if not uploaded_file:
        return "", True

    file_bytes = uploaded_file.getvalue()
    mime_type = uploaded_file.type or "image/jpeg"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    clean_name = re.sub(r"[^\w.\-]", "_", uploaded_file.name or "proof.jpg")
    drive_filename = f"{prefix}_{stamp}_{clean_name}"

    try:
        creds = get_credentials()
        drive_service = build("drive", "v3", credentials=creds)

        metadata = {"name": drive_filename}
        if DRIVE_FOLDER_ID.strip():
            metadata["parents"] = [DRIVE_FOLDER_ID.strip()]

        media = MediaIoBaseUpload(io.BytesIO(file_bytes), mimetype=mime_type, resumable=False)
        created = (
            drive_service.files()
            .create(
                body=metadata,
                media_body=media,
                fields="id, webViewLink",
                supportsAllDrives=True,
            )
            .execute()
        )
        file_id = created.get("id", "")
        if file_id:
            try:
                drive_service.permissions().create(
                    fileId=file_id,
                    body={"role": "reader", "type": "anyone"},
                    supportsAllDrives=True,
                ).execute()
            except Exception:
                pass

        link = created.get("webViewLink") or f"DriveFileID:{file_id} ({drive_filename})"
        return link, True
    except Exception as e:
        return f"لم يُرفع تلقائياً ({e}) — الملف: {drive_filename}", False


def parse_manual_names(raw_text: str) -> list[str]:
    if not raw_text or not raw_text.strip():
        return []
    parts = re.split(r"[\n،,]+", raw_text)
    names = []
    seen = set()
    for p in parts:
        cleaned = re.sub(r"\s+", " ", p).strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            names.append(cleaned)
    return names


def init_state_from_draft():
    if st.session_state.get("draft_initialized"):
        return "", False

    saved, err = load_draft_from_sheet()
    st.session_state["manual_names_input"] = saved.get("manual_names_input", "")
    st.session_state["permit_number_input"] = saved.get("permit_number_input", "")

    raw_date = saved.get("permit_date_input", "")
    try:
        st.session_state["permit_date_input"] = date.fromisoformat(raw_date) if raw_date else date.today()
    except Exception:
        st.session_state["permit_date_input"] = date.today()

    saved_permit_type = saved.get("permit_type_select", PERMIT_TYPES[0])
    st.session_state["permit_type_select"] = (
        saved_permit_type if saved_permit_type in PERMIT_TYPES else PERMIT_TYPES[0]
    )

    violation_options = ["لا توجد مخالفة"] + VIOLATION_TYPES
    saved_violation = saved.get("violation_choice_select", "لا توجد مخالفة")
    st.session_state["violation_choice_select"] = (
        saved_violation if saved_violation in violation_options else "لا توجد مخالفة"
    )

    st.session_state["custom_violation_input"] = saved.get("custom_violation_input", "")
    st.session_state["violation_notes_input"] = saved.get("violation_notes_input", "")
    st.session_state["draft_front_link"] = saved.get("draft_front_link", "")
    st.session_state["draft_back_link"] = saved.get("draft_back_link", "")
    st.session_state["draft_violation_link"] = saved.get("draft_violation_link", "")
    st.session_state["draft_initialized"] = True
    return err, bool(saved)


def persist_current_draft() -> str:
    payload = {
        "manual_names_input": st.session_state.get("manual_names_input", ""),
        "permit_number_input": st.session_state.get("permit_number_input", ""),
        "permit_date_input": str(st.session_state.get("permit_date_input", date.today())),
        "permit_type_select": st.session_state.get("permit_type_select", PERMIT_TYPES[0]),
        "violation_choice_select": st.session_state.get("violation_choice_select", "لا توجد مخالفة"),
        "custom_violation_input": st.session_state.get("custom_violation_input", ""),
        "violation_notes_input": st.session_state.get("violation_notes_input", ""),
        "draft_front_link": st.session_state.get("draft_front_link", ""),
        "draft_back_link": st.session_state.get("draft_back_link", ""),
        "draft_violation_link": st.session_state.get("draft_violation_link", ""),
    }
    return save_draft_to_sheet(payload)


draft_err, had_saved_draft = init_state_from_draft()

st.title("تسجيل التصاريح والمخالفات")
st.caption("يتم حفظ المسودة والصور المرفوعة تلقائياً؛ لو قفلت الموبايل مؤقتاً ورجعت هتكمل على آخر حاجة كنت فيها.")

if draft_err:
    st.warning(f"تعذر استرجاع المسودة تلقائياً من الشيت ({draft_err}) — يمكنك متابعة العمل مباشرة.")
elif had_saved_draft:
    st.info("تم استرجاع آخر مسودة محفوظة.")

col_d1, col_d2 = st.columns(2)
with col_d1:
    if st.button("حفظ المسودة الآن"):
        save_err = persist_current_draft()
        if save_err:
            st.warning(f"تعذر حفظ المسودة في الشيت: {save_err}")
        else:
            st.success("تم حفظ المسودة الحالية.")
with col_d2:
    if st.button("مسح المسودة والبدء من جديد"):
        clear_draft_in_sheet()
        for k in DRAFT_KEYS:
            if k in st.session_state:
                del st.session_state[k]
        st.session_state["draft_initialized"] = False
        st.rerun()

# 1. إدخال الأسماء يدوياً
st.subheader("1. إدخال الأسماء (يدوي)")
st.text_area(
    "اكتب الأسماء يدوياً (اسم واحد أو أكثر مفصول بفاصلة أو سطر جديد)",
    placeholder="مثال:\nأحمد محمود علي\nمحمد حسن إبراهيم",
    height=100,
    key="manual_names_input",
    on_change=persist_current_draft,
)

# 2. رفع / تصوير ورقة التصريح كإثبات
st.subheader("2. إثبات ورقة التصريح")
permit_front = st.file_uploader(
    "صورة / تصوير وش التصريح (إثبات)",
    type=["png", "jpg", "jpeg", "webp"],
    key="permit_front_proof",
)
if permit_front:
    st.image(permit_front, caption="إثبات وش التصريح", use_container_width=True)
    if st.button("حفظ صورة وش التصريح في المسودة"):
        link, ok = upload_proof_to_drive(permit_front, "PermitFront_Draft")
        st.session_state["draft_front_link"] = link
        persist_current_draft()
        if ok:
            st.success("تم حفظ صورة وش التصريح في المسودة.")
        else:
            st.warning(link)

if st.session_state.get("draft_front_link"):
    st.info(f"صورة وش التصريح محفوظة في المسودة: {st.session_state['draft_front_link']}")

permit_back = st.file_uploader(
    "صورة / تصوير ظهر التصريح (اختياري)",
    type=["png", "jpg", "jpeg", "webp"],
    key="permit_back_proof",
)
if permit_back:
    st.image(permit_back, caption="إثبات ظهر التصريح", use_container_width=True)
    if st.button("حفظ صورة ظهر التصريح في المسودة"):
        link, ok = upload_proof_to_drive(permit_back, "PermitBack_Draft")
        st.session_state["draft_back_link"] = link
        persist_current_draft()
        if ok:
            st.success("تم حفظ صورة ظهر التصريح في المسودة.")
        else:
            st.warning(link)

if st.session_state.get("draft_back_link"):
    st.info(f"صورة ظهر التصريح محفوظة في المسودة: {st.session_state['draft_back_link']}")

# بيانات التصريح
st.text_input(
    "رقم التصريح",
    placeholder="مثال: PTW-2026-001",
    key="permit_number_input",
    on_change=persist_current_draft,
)
st.date_input(
    "تاريخ التصريح",
    key="permit_date_input",
    on_change=persist_current_draft,
)
st.selectbox(
    "نوع التصريح",
    PERMIT_TYPES,
    key="permit_type_select",
    on_change=persist_current_draft,
)

# 3. مخالفة اختيارية
st.subheader("3. تسجيل مخالفة (اختياري)")
violation_choice = st.selectbox(
    "نوع المخالفة",
    ["لا توجد مخالفة"] + VIOLATION_TYPES,
    key="violation_choice_select",
    on_change=persist_current_draft,
)

if violation_choice == "أخرى":
    st.text_input(
        "اكتب نوع المخالفة بنفسك",
        placeholder="اكتب نوع المخالفة هنا...",
        key="custom_violation_input",
        on_change=persist_current_draft,
    )

st.text_area(
    "ملاحظات / تفاصيل المخالفة (اختياري)",
    placeholder="مثال: غير ملتزم بمهمات الوقاية الشخصية...",
    height=80,
    key="violation_notes_input",
    on_change=persist_current_draft,
)

violation_img = st.file_uploader(
    "صورة المخالفة (اختياري)",
    type=["png", "jpg", "jpeg", "webp"],
    key="violation_proof_img",
)
if violation_img:
    st.image(violation_img, caption="صورة المخالفة", use_container_width=True)
    if st.button("حفظ صورة المخالفة في المسودة"):
        link, ok = upload_proof_to_drive(violation_img, "ViolationProof_Draft")
        st.session_state["draft_violation_link"] = link
        persist_current_draft()
        if ok:
            st.success("تم حفظ صورة المخالفة في المسودة.")
        else:
            st.warning(link)

if st.session_state.get("draft_violation_link"):
    st.info(f"صورة المخالفة محفوظة في المسودة: {st.session_state['draft_violation_link']}")

if st.button("إضافة للشيت"):
    names_list = parse_manual_names(st.session_state.get("manual_names_input", ""))
    has_front = bool(permit_front) or bool(st.session_state.get("draft_front_link"))
    has_back = bool(permit_back) or bool(st.session_state.get("draft_back_link"))

    if not names_list:
        st.error("اكتب اسماً واحداً على الأقل أولاً.")
    elif not has_front and not has_back:
        st.error("ارفع أو صوّر ورقة التصريح كإثبات أولاً.")
    else:
        with st.spinner("جاري رفع الإثبات وإضافة الأسماء إلى الشيت..."):
            if permit_front:
                front_link, front_ok = upload_proof_to_drive(permit_front, "PermitFront")
            else:
                front_link, front_ok = st.session_state.get("draft_front_link", ""), True

            if permit_back:
                back_link, back_ok = upload_proof_to_drive(permit_back, "PermitBack")
            else:
                back_link, back_ok = st.session_state.get("draft_back_link", ""), True

            permit_proof_value = " | ".join([x for x in [front_link, back_link] if x])

            current_viol_choice = st.session_state.get("violation_choice_select", "لا توجد مخالفة")
            if current_viol_choice == "لا توجد مخالفة":
                final_violation = "لا توجد مخالفة"
            elif current_viol_choice == "أخرى":
                final_violation = st.session_state.get("custom_violation_input", "").strip() or "أخرى"
            else:
                final_violation = current_viol_choice

            if violation_img:
                violation_proof_value, viol_ok = upload_proof_to_drive(violation_img, "ViolationProof")
            else:
                violation_proof_value, viol_ok = st.session_state.get("draft_violation_link", ""), True

            log_headers = [
                "تاريخ التسجيل",
                "اسم العامل",
                "رقم التصريح",
                "تاريخ التصريح",
                "نوع التصريح",
                "إثبات صورة التصريح",
                "نوع المخالفة",
                "تفاصيل المخالفة",
                "إثبات صورة المخالفة",
            ]

            try:
                ws = get_or_create_worksheet(SHEET_URL, LOG_WORKSHEET_NAME, log_headers)
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
                p_num = st.session_state.get("permit_number_input", "").strip()
                p_date = str(st.session_state.get("permit_date_input", date.today()))
                p_type = st.session_state.get("permit_type_select", PERMIT_TYPES[0])
                v_notes = st.session_state.get("violation_notes_input", "").strip()

                rows_to_add = [
                    [
                        now_str,
                        person_name,
                        p_num,
                        p_date,
                        p_type,
                        permit_proof_value,
                        final_violation,
                        v_notes,
                        violation_proof_value,
                    ]
                    for person_name in names_list
                ]
                ws.append_rows(rows_to_add, value_input_option="USER_ENTERED")
                clear_draft_in_sheet()
                for k in DRAFT_KEYS:
                    if k in st.session_state:
                        del st.session_state[k]
                st.session_state["draft_initialized"] = False

                st.success(f"تمت إضافة {len(rows_to_add)} اسم مع إثبات التصريح إلى تبويب ({LOG_WORKSHEET_NAME}) في الشيت.")
                if not (front_ok and back_ok and viol_ok):
                    st.warning("تم حفظ البيانات في الشيت، لكن أحد الصور لم يُرفع تلقائياً على Drive — راجع عمود الإثبات في الشيت.")
                st.rerun()
            except Exception as e:
                st.error(f"حدث خطأ أثناء الإضافة للشيت: {e}")

st.divider()
st.subheader("آخر السجلات المحفوظة في الشيت")
recent_rows = load_recent_logs(SHEET_URL, LOG_WORKSHEET_NAME, limit=15)
if recent_rows:
    st.dataframe(recent_rows, use_container_width=True)
else:
    st.info("لا توجد سجلات محفوظة في الشيت بعد.")
