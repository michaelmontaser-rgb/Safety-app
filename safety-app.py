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
# اختياري: ضع هنا ID مجلد في Google Drive مشارَك مع إيميل الـ Service Account (أو اتركه فارغاً)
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


def load_draft_from_sheet() -> dict:
    headers = ["updated_at", "field_name", "field_value"]
    try:
        ws = get_or_create_worksheet(SHEET_URL, DRAFT_WORKSHEET_NAME, headers)
        rows = ws.get_all_values()
        data = {}
        for row in rows[1:]:
            if len(row) >= 3 and str(row[1]).strip():
                data[str(row[1]).strip()] = str(row[2])
        return data
    except Exception:
        return {}


def save_draft_to_sheet(state_map: dict):
    headers = ["updated_at", "field_name", "field_value"]
    try:
        ws = get_or_create_worksheet(SHEET_URL, DRAFT_WORKSHEET_NAME, headers)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        rows = [[now_str, k, str(v)] for k, v in state_map.items()]
        ws.clear()
        ws.append_row(headers)
        if rows:
            ws.append_rows(rows, value_input_option="USER_ENTERED")
    except Exception:
        pass


def clear_draft_in_sheet():
    headers = ["updated_at", "field_name", "field_value"]
    try:
        ws = get_or_create_worksheet(SHEET_URL, DRAFT_WORKSHEET_NAME, headers)
        ws.clear()
        ws.append_row(headers)
    except Exception:
        pass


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
        return
    saved = load_draft_from_sheet()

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
    saved
