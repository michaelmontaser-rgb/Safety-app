from datetime import datetime
from pathlib import Path
import sqlite3
import pandas as pd
import streamlit as st

st.set_page_config(page_title="نظام السيفتي والتصاريح", layout="wide")

BASE_DIR = Path(".")
DB_PATH = BASE_DIR / "safety_system.db"
IMG_DIR = BASE_DIR / "safety_uploads"
IMG_DIR.mkdir(exist_ok=True)

USERS = {
    "admin": {"password": "123", "role": "admin", "name": "مسؤول السيفتي (أدمن)"},
    "user1": {"password": "456", "role": "user", "name": "مراقب موقع"},
}


def get_conn():
  conn = sqlite3.connect(DB_PATH, check_same_thread=False)
  conn.row_factory = sqlite3.Row
  return conn


def init_db():
  with get_conn() as conn:
    conn.execute("""
            CREATE TABLE IF NOT EXISTS violations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT,
                tech_name TEXT,
                violation_type TEXT,
                photo_path TEXT,
                added_by TEXT
            )
        """)
    conn.execute("""
            CREATE TABLE IF NOT EXISTS permits_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                permit_no TEXT,
                permit_date TEXT,
                tech_name TEXT,
                entry_signed TEXT,
                exit_signed TEXT,
                diff_status TEXT,
                front_photo TEXT,
                back_photo TEXT,
                added_by TEXT,
                created_at TEXT
            )
        """)


init_db()


def save_photo(uploaded_file, tag):
  ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
  safe_name = "".join(
      c for c in uploaded_file.name if c.isalnum() or c in (".", "_", "-")
  )
  path = IMG_DIR / f"{tag}_{ts}_{safe_name}"
  path.write_bytes(uploaded_file.getbuffer())
  return str(path)


def parse_names(raw_text):
  cleaned = raw_text.replace("،", "\n").replace(",", "\n")
  names = []
  for line in cleaned.splitlines():
    name = " ".join(line.strip().split())
    if name and name not in names:
      names.append(name)
  return names


def export_excel():
  out_path = BASE_DIR / "safety_full_report.xlsx"
  with get_conn() as conn:
    df_v = pd.read_sql_query(
        "SELECT id AS 'م', created_at AS 'التاريخ والوقت', tech_name AS 'اسم"
        " الفني', violation_type AS 'المخالفة', photo_path AS 'صورة"
        " المخالفة', added_by AS 'بواسطة' FROM violations ORDER BY id DESC",
        conn,
    )
    df_p = pd.read_sql_query(
        "SELECT id AS 'م', permit_no AS 'رقم التصريح', permit_date AS"
        " 'التاريخ', tech_name AS 'اسم الفني', entry_signed AS 'توقيع الدخول',"
        " exit_signed AS 'توقيع الخروج', diff_status AS 'حالة الفروق',"
        " front_photo AS 'صورة الوش (دخول)', back_photo AS 'صورة الضهر"
        " (خروج)', added_by AS 'بواسطة' FROM permits_records ORDER BY id DESC",
        conn,
    )
  with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
    df_v.to_excel(writer, sheet_name="Violations", index=False)
    df_p.to_excel(writer, sheet_name="Permits_Signoff", index=False)
  return out_path


# --- تسجيل الدخول ---
if "auth" not in st.session_state:
  st.session_state.auth = None

if not st.session_state.auth:
  st.title("تسجيل الدخول - نظام السيفتي والتصاريح")
  with st.form("login_form"):
    username = st.text_input("اسم المستخدم")
    password = st.text_input("كلمة المرور", type="password")
    ok = st.form_submit_button("دخول")
    if ok:
      acc = USERS.get(username.strip())
      if acc and acc["password"] == password:
        st.session_state.auth = acc
        st.rerun()
      else:
        st.error("اسم المستخدم أو كلمة المرور غير صحيحة.")
  st.stop()

role = st.session_state.auth["role"]
current_user = st.session_state.auth["name"]

st.sidebar.success(f"المستخدم: {current_user}")
st.sidebar.caption(f"الصلاحية: {role}")
if st.sidebar.button("تسجيل خروج"):
  st.session_state.auth = None
  st.rerun()

st.title("نظام متابعة مخالفات السيفتي والتصاريح")

tab_names = [
    "1. تسجيل مخالفة",
    "2. تصريح (وش وضهر + الفروق)",
    "3. الفلترة وتصدير Excel",
]
if role == "admin":
  tab_names.append("4. التعديل والحذف (أدمن)")

tabs = st.tabs(tab_names)

# --- التبويب 1: تسجيل المخالفات ---
with tabs[0]:
  st.subheader("تسجيل خطأ / مخالفة فني بالصورة")
  v_name = st.text_input("اسم الفني", key="v_name")
  v_desc = st.text_input("نوع / وصف المخالفة", key="v_desc")
  v_img = st.file_uploader(
      "صورة المخالفة", type=["jpg", "jpeg", "png"], key="v_img"
  )

  if st.button("حفظ المخالفة"):
    if v_name.strip() and v_desc.strip() and v_img is not None:
      img_path = save_photo(v_img, f"viol_{v_name.strip()}")
      with get_conn() as conn:
        conn.execute(
            """
                    INSERT INTO violations (created_at, tech_name, violation_type, photo_path, added_by)
                    VALUES (?, ?, ?, ?, ?)
                    """,
            (
                datetime.now().strftime("%Y-%m-%d %H:%M"),
                v_name.strip(),
                v_desc.strip(),
                img_path,
                current_user,
            ),
        )
      st.success(f"تم إضافة المخالفة أمام اسم الفني: {v_name.strip()}")
    else:
      st.warning("أدخل اسم الفني والمخالفة وارفع الصورة.")

# --- التبويب 2: التصاريح وش وضهر ومقارنة الفروق والموافقة ---
with tabs[1]:
  st.subheader("رفع التصريح (وش الدخول / ضهر الخروج) ومقارنة الفروق")
  permit_no = st.text_input("رقم التصريح", key="p_no")
  permit_date = st.date_input(
      "تاريخ التصريح", value=datetime.now().date(), key="p_date"
  )

  c1, c2 = st.columns(2)
  with c1:
    st.markdown("#### وش التصريح (توقيع الدخول)")
    front_img = st.file_uploader(
        "صورة وش التصريح", type=["jpg", "jpeg", "png"], key="front_img"
    )
    if front_img:
      st.image(front_img, caption="وش التصريح", use_container_width=True)
    front_text = st.text_area(
        "أسماء الدخول (اسم في كل سطر)", height=130, key="front_text"
    )

  with c2:
    st.markdown("#### ضهر التصريح (توقيع الخروج)")
    back_img = st.file_uploader(
        "صورة ضهر التصريح", type=["jpg", "jpeg", "png"], key="back_img"
    )
    if back_img:
      st.image(back_img, caption="ضهر التصريح", use_container_width=True)
    back_text = st.text_area(
        "أسماء الخروج (اسم في كل سطر)", height=130, key="back_text"
    )

  if st.button("مقارنة الأسماء وعرض الفروق"):
    in_names = parse_names(front_text)
    out_names = parse_names(back_text)
    all_names = list(dict.fromkeys(in_names + out_names))

    diff_rows = []
    for name in all_names:
      has_in = name in in_names
      has_out = name in out_names
      if has_in and not has_out:
        status = "مضى دخول - لم يمضِ خروج"
      elif not has_in and has_out:
        status = "لم يمضِ دخول - مضى خروج"
      elif has_in and has_out:
        status = "مضى دخول - مضى خروج"
      else:
        status = "غير محدد"

      diff_rows.append({
          "موافقة": True,
          "اسم الفني": name,
          "توقيع الدخول": "مضى" if has_in else "لم يمضِ",
          "توقيع الخروج": "مضى" if has_out else "لم يمضِ",
          "حالة الفروق": status,
      })

    st.session_state["review_df"] = pd.DataFrame(diff_rows)

  if (
      "review_df" in st.session_state
      and not st.session_state["review_df"].empty
  ):
    st.markdown("### مراجعة الفروق والموافقة قبل الحفظ")
    edited = st.data_editor(
        st.session_state["review_df"],
        column_config={
            "موافقة": st.column_config.CheckboxColumn("موافقة", default=True),
            "توقيع الدخول": st.column_config.SelectboxColumn(
                "توقيع الدخول", options=["مضى", "لم يمضِ"]
            ),
            "توقيع الخروج": st.column_config.SelectboxColumn(
                "توقيع الخروج", options=["مضى", "لم يمضِ"]
            ),
        },
        use_container_width=True,
        key="edited_review",
    )

    diffs_only = edited[edited["حالة الفروق"] != "مضى دخول - مضى خروج"]
    if not diffs_only.empty:
      st.warning("الأسماء التي بها فرق (لم يكملوا دخول/خروج):")
      st.dataframe(diffs_only, use_container_width=True)

    if st.button("اعتماد وحفظ الأسماء الموافق عليها"):
      if not permit_no.strip():
        st.error("اكتب رقم التصريح أولاً.")
      elif front_img is None or back_img is None:
        st.error("ارفع صورة الوش وصورة الضهر معاً.")
      else:
        f_path = save_photo(front_img, f"P{permit_no.strip()}_FRONT")
        b_path = save_photo(back_img, f"P{permit_no.strip()}_BACK")
        approved = edited[edited["موافقة"] == True]

        with get_conn() as conn:
          for _, row in approved.iterrows():
            conn.execute(
                """
                                INSERT INTO permits_records
                                (permit_no, permit_date, tech_name, entry_signed, exit_signed, diff_status, front_photo, back_photo, added_by, created_at)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                (
                    permit_no.strip(),
                    str(permit_date),
                    row["اسم الفني"],
                    row["توقيع الدخول"],
                    row["توقيع الخروج"],
                    row["حالة الفروق"],
                    f_path,
                    b_path,
                    current_user,
                    datetime.now().strftime("%Y-%m-%d %H:%M"),
                ),
            )
        st.success(
            f"تم حفظ {len(approved)} اسم برقم التصريح {permit_no.strip()} مع"
            " الصورتين."
        )

# --- التبويب 3: الفلترة وتصدير Excel ---
with tabs[2]:
  st.subheader("فلترة التصاريح والمخالفات وتصدير ملف Excel")
  with get_conn() as conn:
    df_p = pd.read_sql_query(
        "SELECT * FROM permits_records ORDER BY id DESC", conn
    )
    df_v = pd.read_sql_query("SELECT * FROM violations ORDER BY id DESC", conn)

  filter_opt = st.radio(
      "فلتر حسب حالة التوقيع:",
      [
          "الكل",
          "مضى دخول ولم يمضِ خروج",
          "لم يمضِ دخول",
          "مضى دخول ومضى خروج",
      ],
      horizontal=True,
  )

  if not df_p.empty:
    if filter_opt == "مضى دخول ولم يمضِ خروج":
      res_p = df_p[
          (df_p["entry_signed"] == "مضى") & (df_p["exit_signed"] == "لم يمضِ")
      ]
    elif filter_opt == "لم يمضِ دخول":
      res_p = df_p[df_p["entry_signed"] == "لم يمضِ"]
    elif filter_opt == "مضى دخول ومضى خروج":
      res_p = df_p[
          (df_p["entry_signed"] == "مضى") & (df_p["exit_signed"] == "مضى")
      ]
    else:
      res_p = df_p
    st.dataframe(res_p, use_container_width=True)
  else:
    st.info("لا توجد بيانات تصاريح بعد.")

  st.markdown("#### سجل المخالفات")
  if not df_v.empty:
    st.dataframe(df_v, use_container_width=True)
  else:
    st.info("لا توجد مخالفات مسجلة بعد.")

  if st.button("تحديث وتصدير ملف Excel (.xlsx)"):
    excel_file = export_excel()
    st.success(f"تم تجهيز الملف: {excel_file.name}")
    with open(excel_file, "rb") as f:
      st.download_button(
          label="تحميل ملف Excel الآن",
          data=f.read(),
          file_name="safety_full_report.xlsx",
          mime=(
              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          ),
      )

# --- التبويب 4: الأدمن فقط للتعديل والحذف ---
if role == "admin":
  with tabs[3]:
    st.subheader("تعديل وحذف سجلات التصاريح (أدمن فقط)")
    with get_conn() as conn:
      rows = conn.execute(
          "SELECT * FROM permits_records ORDER BY id DESC"
      ).fetchall()

    if rows:
      choice_map = {
          f"#{r['id']} | تصريح {r['permit_no']} | {r['tech_name']} | دخول:"
          f" {r['entry_signed']} | خروج: {r['exit_signed']}": r["id"]
          for r in rows
      }
      chosen_label = st.selectbox("اختر السجل:", list(choice_map.keys()))
      rec_id = choice_map[chosen_label]
      rec = next(r for r in rows if r["id"] == rec_id)

      new_in = st.selectbox(
          "توقيع الدخول",
          ["مضى", "لم يمضِ"],
          index=0 if rec["entry_signed"] == "مضى" else 1,
          key="adm_in",
      )
      new_out = st.selectbox(
          "توقيع الخروج",
          ["لم يمضِ", "مضى"],
          index=0 if rec["exit_signed"] == "لم يمضِ" else 1,
          key="adm_out",
      )

      b1, b2 = st.columns(2)
      with b1:
        if st.button("حفظ التعديل"):
          new_diff = (
              "مضى دخول - مضى خروج"
              if (new_in == "مضى" and new_out == "مضى")
              else (
                  "مضى دخول - لم يمضِ خروج"
                  if (new_in == "مضى" and new_out == "لم يمضِ")
                  else "لم يمضِ دخول - مضى خروج"
              )
          )
          with get_conn() as conn:
            conn.execute(
                """
                                UPDATE permits_records
                                SET entry_signed = ?, exit_signed = ?, diff_status = ?
                                WHERE id = ?
                                """,
                (new_in, new_out, new_diff, rec_id),
            )
          st.success("تم تعديل السجل.")
          st.rerun()
      with b2:
        if st.button("حذف السجل"):
          with get_conn() as conn:
            conn.execute("DELETE FROM permits_records WHERE id = ?", (rec_id,))
          st.warning("تم حذف السجل.")
          st.rerun()
    else:
      st.info("لا توجد سجلات للتعديل.")
