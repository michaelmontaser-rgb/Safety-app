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
# اختياري: ضع هنا ID مجلد في Google Drive مشارَك مع إيميل الـ Service Account (أو اتركه فارغاً)
DRIVE_FOLDER_ID = ""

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


def get_credentials():
    creds_info = dict(st.secrets["gcp_service_account"])
    return Credentials.from_service_account_info(creds_info, scopes=SCOPES)


def get_or_create_log_worksheet(sheet_url: str, worksheet_name: str):
    creds = get_credentials()
    client = gspread.authorize(creds)
    spreadsheet = client.open_by_url(sheet_url)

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
        ws = spreadsheet.worksheet(worksheet_name)
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title=worksheet_name, rows=1000, cols=len(headers))
        ws.append_row(headers)
        return ws

    existing = ws.get_all_values()
    if not existing:
        ws.append_row(headers)
    return ws


def upload_proof_to_drive(uploaded_file, prefix: str) -> str:
    if not uploaded_file:
        return ""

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

        return created.get("webViewLink") or f"DriveFileID:{file_id} ({drive_filename})"
    except Exception as e:
        return f"لم يُرفع تلقائياً ({e}) — الملف: {drive_filename}"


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


st.set_page_config(page_title="تسجيل التصاريح والمخالفات", layout="centered")
st.title("تسجيل التصاريح والمخالفات")

# 1. إدخال الأسماء يدوياً
st.subheader("1. إدخال الأسماء (يدوي)")
manual_names_input = st.text_area(
    "اكتب الأسماء يدوياً (اسم واحد أو أكثر مفصول بفاصلة أو سطر جديد)",
    placeholder="مثال:\nأحمد محمود علي\nمحمد حسن إبراهيم",
    height=100,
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

permit_back = st.file_uploader(
    "صورة / تصوير ظهر التصريح (اختياري)",
    type=["png", "jpg", "jpeg", "webp"],
    key="permit_back_proof",
)
if permit_back:
    st.image(permit_back, caption="إثبات ظهر التصريح", use_container_width=True)

# بيانات التصريح
permit_number = st.text_input("رقم التصريح", placeholder="مثال: PTW-2026-001")
permit_date = st.date_input("تاريخ التصريح", value=date.today())
permit_type = st.selectbox(
    "نوع التصريح",
    ["عمل ساخن", "أماكن مغلقة", "عمل على ارتفاعات", "أعمال كهرباء", "أخرى"],
)

# 3. مخالفة اختيارية
st.subheader("3. تسجيل مخالفة (اختياري)")
violation_choice = st.selectbox(
    "نوع المخالفة",
    ["لا توجد مخالفة"] + VIOLATION_TYPES,
)

custom_violation = ""
if violation_choice == "أخرى":
    custom_violation = st.text_input(
        "اكتب نوع المخالفة بنفسك",
        placeholder="اكتب نوع المخالفة هنا...",
    )

violation_notes = st.text_area(
    "ملاحظات / تفاصيل المخالفة (اختياري)",
    placeholder="مثال: غير ملتزم بمهمات الوقاية الشخصية...",
    height=80,
)

violation_img = st.file_uploader(
    "صورة المخالفة (اختياري)",
    type=["png", "jpg", "jpeg", "webp"],
    key="violation_proof_img",
)
if violation_img:
    st.image(violation_img, caption="صورة المخالفة", use_container_width=True)

if st.button("إضافة للشيت"):
    names_list = parse_manual_names(manual_names_input)
    if not names_list:
        st.error("اكتب اسماً واحداً على الأقل أولاً.")
    elif not permit_front and not permit_back:
        st.error("ارفع أو صوّر ورقة التصريح كإثبات أولاً.")
    else:
        with st.spinner("جاري رفع الإثبات وإضافة الأسماء إلى الشيت..."):
            front_link = upload_proof_to_drive(permit_front, "PermitFront") if permit_front else ""
            back_link = upload_proof_to_drive(permit_back, "PermitBack") if permit_back else ""
            permit_proof_value = " | ".join([x for x in [front_link, back_link] if x])

            if violation_choice == "لا توجد مخالفة":
                final_violation = "لا توجد مخالفة"
            elif violation_choice == "أخرى":
                final_violation = custom_violation.strip() or "أخرى"
            else:
                final_violation = violation_choice

            violation_proof_value = (
                upload_proof_to_drive(violation_img, "ViolationProof") if violation_img else ""
            )

            try:
                ws = get_or_create_log_worksheet(SHEET_URL, LOG_WORKSHEET_NAME)
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
                rows_to_add = [
                    [
                        now_str,
                        person_name,
                        permit_number.strip(),
                        str(permit_date),
                        permit_type,
                        permit_proof_value,
                        final_violation,
                        violation_notes.strip(),
                        violation_proof_value,
                    ]
                    for person_name in names_list
                ]
                ws.append_rows(rows_to_add, value_input_option="USER_ENTERED")
                st.success(f"تمت إضافة {len(rows_to_add)} اسم مع إثبات التصريح إلى تبويب ({LOG_WORKSHEET_NAME}) في الشيت.")
            except Exception as e:
                st.error(f"حدث خطأ أثناء الإضافة للشيت: {e}")
