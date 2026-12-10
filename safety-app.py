import io
import datetime
import streamlit as st
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

st.set_page_config(page_title="نظام تسجيل مخالفات السلامة", layout="centered")

# 1. إعداد الاتصال بـ Google Drive عبر OAuth من st.secrets
SCOPES = ["https://www.googleapis.com/auth/drive.file"]

@st.cache_resource
def get_drive_service():
    oauth_info = st.secrets["google_oauth_drive"]
    creds = Credentials(
        token=None,
        refresh_token=oauth_info["refresh_token"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=oauth_info["client_id"],
        client_secret=oauth_info["client_secret"],
        scopes=SCOPES,
    )
    return build("drive", "v3", credentials=creds)

def upload_file_to_drive(uploaded_file, prefix=""):
    """رفع الملف إلى Google Drive وإرجاع رابط المشاهدة"""
    service = get_drive_service()
    folder_id = st.secrets["google_oauth_drive"].get("folder_id", "")

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{prefix}_{timestamp}_{uploaded_file.name}"

    file_metadata = {"name": filename}
    if folder_id:
        file_metadata["parents"] = [folder_id]

    media = MediaIoBaseUpload(
        io.BytesIO(uploaded_file.getvalue()),
        mimetype=uploaded_file.type or "application/octet-stream",
        resumable=True,
    )
    created_file = (
        service.files()
        .create(body=file_metadata, media_body=media, fields="id, webViewLink")
        .execute()
    )
    return created_file.get("webViewLink", "")

# 2. واجهة تسجيل المخالفة
st.title("تسجيل مخالفة سلامة وصحة مهنية")

violation_types = [
    "مخالفة مهمات الوقاية الشخصية (PPE)",
    "ترتيب ونظافة موقع العمل (Housekeeping)",
    "مخالفة سقالات أو عمل على ارتفاعات",
    "مخالفة كهرباء أو معدات",
    "مخالفة تصريح عمل (PTW)",
    "أعمال ساخنة بدون تصريح",
    "أخرى",
]

# الأنواع التي تتطلب صورة تصريح العمل إلزامياً
PERMIT_REQUIRED_TYPES = [
    "مخالفة تصريح عمل (PTW)",
    "أعمال ساخنة بدون تصريح",
    "مخالفة سقالات أو عمل على ارتفاعات",
]

violation_type = st.selectbox("نوع المخالفة", violation_types)
requires_permit = violation_type in PERMIT_REQUIRED_TYPES

with st.form("safety_violation_form", clear_on_submit=True):
    location = st.text_input("الموقع / المنطقة")
    contractor = st.text_input("اسم المقاول / الجهة")
    description = st.text_area("وصف المخالفة")

    # صورة المخالفة (اختيارية أو أساسية حسب رغبتك)
    violation_photo = st.file_uploader(
        "صورة المخالفة (اختياري)",
        type=["png", "jpg", "jpeg"],
        key="violation_img",
    )

    # صورة التصريح: تتغير تسميتها وتصبح إلزامية فقط في حالات تصاريح العمل
    permit_label = (
        "صورة ورقة التصريح (إلزامي لهذا النوع من المخالفات)"
        if requires_permit
        else "صورة ورقة التصريح (اختياري)"
    )
    permit_photo = st.file_uploader(
        permit_label,
        type=["png", "jpg", "jpeg", "pdf"],
        key="permit_img",
    )

    submitted = st.form_submit_button("حفظ وإرسال المخالفة")

# 3. التحقق والرفع عند الضغط على إرسال
if submitted:
    if not location.strip() or not description.strip():
        st.error("يرجى إدخال الموقع ووصف المخالفة أولاً.")
        st.stop()

    if requires_permit and permit_photo is None:
        st.error("ارفع أو صوّر ورقة التصريح كإثبات أولاً لأن المخالفة مرتبطة بتصريح عمل.")
        st.stop()

    try:
        with st.spinner("جاري رفع المرفقات وحفظ البيانات..."):
            violation_url = (
                upload_file_to_drive(violation_photo, prefix="Violation")
                if violation_photo is not None
                else ""
            )
            permit_url = (
                upload_file_to_drive(permit_photo, prefix="Permit")
                if permit_photo is not None
                else ""
            )

        st.success("تم تسجيل المخالفة بنجاح!")
        if violation_url:
            st.write(f"رابط صورة المخالفة: {violation_url}")
        if permit_url:
            st.write(f"رابط صورة التصريح: {permit_url}")

    except Exception as e:
        st.error(f"حدث خطأ أثناء الاتصال بـ Google Drive: {e}")
