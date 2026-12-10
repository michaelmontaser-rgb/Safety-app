import io
import datetime
import streamlit as st
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

st.set_page_config(page_title="نظام تسجيل مخالفات السلامة", layout="centered")

# ==========================================
# 1. إعدادات الاتصال بـ Google Drive و Sheets
# ==========================================
SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/spreadsheets",
]

@st.cache_resource
def get_google_services():
    oauth_info = st.secrets["google_oauth_drive"]
    creds = Credentials(
        token=None,
        refresh_token=oauth_info["refresh_token"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=oauth_info["client_id"],
        client_secret=oauth_info["client_secret"],
        scopes=SCOPES,
    )
    drive_service = build("drive", "v3", credentials=creds)
    sheets_service = build("sheets", "v4", credentials=creds)
    return drive_service, sheets_service

def upload_file_to_drive(uploaded_file, prefix=""):
    """رفع الملف إلى Google Drive وإرجاع رابط المشاهدة"""
    if uploaded_file is None:
        return ""
    drive_service, _ = get_google_services()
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
        drive_service.files()
        .create(body=file_metadata, media_body=media, fields="id, webViewLink")
        .execute()
    )
    return created_file.get("webViewLink", "")

def append_row_to_sheet(row_values):
    """إضافة صف جديد في Google Sheet"""
    _, sheets_service = get_google_services()
spreadsheet_id = st.secrets["google_oauth_drive"]["spreadsheet_id"]
