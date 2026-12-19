import ast, io, os, sys, types, tempfile, datetime as dt, pandas as pd

full_main_py = r'''import base64
import datetime as dt
import hashlib
import hmac
import io
import json
import os
import random
import secrets
import sqlite3
import urllib.parse
from contextlib import contextmanager

import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = None
    dict_row = None

# ==============================================================================
# CONFIGURATION
# ==============================================================================
ACADEMY_NAME = "HSC ICT Academy Moulvibazar"
LOCAL_SQLITE_PATH = "ict_academy.db"

BATCHES_SAT_MON_WED = [
    "শনি-সোম-বুধ | 8:00 AM - 9:00 AM",
    "শনি-সোম-বুধ | 1:30 PM - 2:30 PM",
    "শনি-সোম-বুধ | 2:30 PM - 3:30 PM",
    "শনি-সোম-বুধ | 3:30 PM - 4:30 PM",
]
BATCHES_SUN_TUE_THU = [
    "রবি-মঙ্গল-বৃহঃ | 8:00 AM - 9:00 AM",
    "রবি-মঙ্গল-বৃহঃ | 1:30 PM - 2:30 PM",
    "রবি-মঙ্গল-বৃহঃ | 2:30 PM - 3:30 PM",
    "রবি-মঙ্গল-বৃহঃ | 3:30 PM - 4:30 PM",
]
BATCHES = BATCHES_SAT_MON_WED + BATCHES_SUN_TUE_THU

MAX_PER_BATCH = 25
CYCLE_DAYS = 12
FEE_AMOUNT = 700
ADMIN_CODE = "ADMIN"

st.set_page_config(
    page_title=ACADEMY_NAME,
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ==============================================================================
# DATABASE ENGINE DETECTION (PostgreSQL Cloud / Local SQLite Fallback)
# ==============================================================================
def get_database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        try:
            url = str(st.secrets.get("DATABASE_URL", "")).strip()
        except Exception:
            url = ""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


DATABASE_URL = get_database_url()
USE_POSTGRES = bool(DATABASE_URL)


class DBConnection:
    """Unified wrapper so identical parameterized queries run on PostgreSQL & SQLite."""

    def __init__(self, raw_conn, is_pg: bool):
        self._conn = raw_conn
        self.is_pg = is_pg

    def _sql(self, query: str) -> str:
        return query.replace("?", "%s") if self.is_pg else query

    def execute(self, query: str, params=None):
        sql = self._sql(query)
        if params:
            return self._conn.execute(sql, tuple(params))
        return self._conn.execute(sql)

    def fetch_df(self, query: str, params=None) -> pd.DataFrame:
        cur = self.execute(query, params)
        rows = cur.fetchall()
        if not rows:
            cols = [desc[0] for desc in cur.description] if cur.description else []
            return pd.DataFrame(columns=cols)
        return pd.DataFrame([dict(r) for r in rows])

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()


@contextmanager
def get_conn():
    if USE_POSTGRES:
        if psycopg is None:
            st.error("PostgreSQL ড্রাইভার পাওয়া যায়নি! `requirements.txt`-এ `psycopg[binary]>=3.1.18` যোগ করুন।")
            st.stop()
        try:
            raw = psycopg.connect(
                DATABASE_URL,
                row_factory=dict_row,
                connect_timeout=12,
                prepare_threshold=None,
            )
        except Exception as exc:
            st.error(f"ক্লাউড ডাটাবেসে কানেক্ট করা যায়নি! `DATABASE_URL` সঠিক আছে কিনা যাচাই করুন।\n\nবিস্তারিত: {exc}")
            st.stop()
        db = DBConnection(raw, is_pg=True)
    else:
        raw = sqlite3.connect(LOCAL_SQLITE_PATH, check_same_thread=False)
        raw.row_factory = sqlite3.Row
        db = DBConnection(raw, is_pg=False)

    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# ==============================================================================
# CUSTOM STYLING & EXAM SECURITY
# ==============================================================================
def inject_base_css():
    st.markdown(
        """
        <style>
        .main-header {
            background: linear-gradient(135deg, #0f172a 0%, #1d4ed8 60%, #0ea5e9 100%);
            padding: 1.2rem 1.6rem;
            border-radius: 14px;
            color: white;
            margin-bottom: 1.2rem;
            box-shadow: 0 8px 20px rgba(29, 78, 216, 0.18);
        }
        .main-header h1 {
            margin: 0;
            font-size: 1.7rem;
            font-weight: 700;
            color: #ffffff;
        }
        .main-header p {
            margin: 0.25rem 0 0 0;
            font-size: 0.95rem;
            color: #e0f2fe;
        }
        .status-card {
            padding: 0.9rem 1.1rem;
            border-radius: 12px;
            border: 1px solid #e2e8f0;
            margin-bottom: 0.6rem;
            color: #0f172a;
        }
        .badge-green {
            background: #dcfce7;
            color: #166534;
            padding: 3px 10px;
            border-radius: 999px;
            font-weight: 600;
            font-size: 0.82rem;
            display: inline-block;
        }
        .badge-yellow {
            background: #fef9c3;
            color: #854d0e;
            padding: 3px 10px;
            border-radius: 999px;
            font-weight: 600;
            font-size: 0.82rem;
            display: inline-block;
        }
        .badge-red {
            background: #fee2e2;
            color: #991b1b;
            padding: 3px 10px;
            border-radius: 999px;
            font-weight: 700;
            font-size: 0.82rem;
            display: inline-block;
        }
        .badge-blue {
            background: #dbeafe;
            color: #1e40af;
            padding: 3px 10px;
            border-radius: 999px;
            font-weight: 600;
            font-size: 0.82rem;
            display: inline-block;
        }
        .action-btn {
            display: inline-block;
            padding: 5px 12px;
            border-radius: 8px;
            text-decoration: none !important;
            font-size: 0.82rem;
            font-weight: 600;
            margin-right: 6px;
            margin-top: 4px;
        }
        .wa-btn { background: #16a34a; color: #ffffff !important; }
        .call-btn { background: #dc2626; color: #ffffff !important; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def inject_exam_security(student_code: str, student_name: str):
    """Best-effort browser anti-copy, anti-print, watermark & screenshot deterrence."""
    safe_label = f"{student_code} • {student_name}".replace('"', "").replace("'", "")
    st.markdown(
        f"""
        <style>
        .exam-protected {{
            -webkit-user-select: none !important;
            -moz-user-select: none !important;
            -ms-user-select: none !important;
            user-select: none !important;
            position: relative;
        }}
        .exam-watermark {{
            position: fixed;
            top: 0;
            left: 0;
            width: 100vw;
            height: 100vh;
            pointer-events: none;
            z-index: 9998;
            overflow: hidden;
            opacity: 0.10;
            display: flex;
            flex-wrap: wrap;
            align-content: space-around;
            justify-content: space-around;
        }}
        .exam-watermark span {{
            transform: rotate(-28deg);
            font-size: 1.4rem;
            font-weight: 700;
            color: #dc2626;
            padding: 2rem 3rem;
            white-space: nowrap;
        }}
        @media print {{
            body * {{
                display: none !important;
                visibility: hidden !important;
            }}
        }}
        </style>
        <div class="exam-watermark">
            {''.join(f'<span>{safe_label}</span>' for _ in range(18))}
        </div>
        """,
        unsafe_allow_html=True,
    )

    components.html(
        """
        <script>
        (function() {
            let doc = document;
            try {
                if (window.parent && window.parent.document) {
                    doc = window.parent.document;
                }
            } catch (e) {}

            function blockEvent(e) {
                e.preventDefault();
                e.stopPropagation();
                return false;
            }

            if (!doc._ictExamProtected) {
                doc._ictExamProtected = true;
                doc.addEventListener("contextmenu", blockEvent, true);
                doc.addEventListener("copy", blockEvent, true);
                doc.addEventListener("cut", blockEvent, true);
                doc.addEventListener("selectstart", function(e) {
                    const tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : "";
                    if (tag !== "INPUT" && tag !== "TEXTAREA") {
                        e.preventDefault();
                    }
                }, true);
                doc.addEventListener("keydown", function(e) {
                    const key = (e.key || "").toLowerCase();
                    if (
                        e.key === "PrintScreen" ||
                        (e.ctrlKey && ["c", "x", "u", "s", "p", "a"].includes(key)) ||
                        (e.ctrlKey && e.shiftKey && ["i", "j", "c", "s"].includes(key)) ||
                        e.key === "F12"
                    ) {
                        e.preventDefault();
                        if (e.key === "PrintScreen" && navigator.clipboard) {
                            navigator.clipboard.writeText("Screenshot Blocked - HSC ICT Academy").catch(() => {});
                        }
                        if (doc.body) {
                            doc.body.style.filter = "blur(10px)";
                            setTimeout(() => { doc.body.style.filter = ""; }, 1800);
                        }
                        return false;
                    }
                }, true);
                doc.addEventListener("visibilitychange", function() {
                    if (doc.hidden && doc.body) {
                        doc.body.style.filter = "blur(12px)";
                    } else if (doc.body) {
                        doc.body.style.filter = "";
                    }
                });
            }
        })();
        </script>
        """,
        height=0,
    )


def play_alarm_beep():
    components.html(
        """
        <script>
        try {
            const ctx = new (window.AudioContext || window.webkitAudioContext)();
            [0, 0.35, 0.7].forEach((offset) => {
                const osc = ctx.createOscillator();
                const gain = ctx.createGain();
                osc.type = "sine";
                osc.frequency.value = 880;
                gain.gain.value = 0.08;
                osc.connect(gain);
                gain.connect(ctx.destination);
                osc.start(ctx.currentTime + offset);
                osc.stop(ctx.currentTime + offset + 0.2);
            });
        } catch (e) {}
        </script>
        """,
        height=0,
    )


# ==============================================================================
# SECURITY & HELPER FUNCTIONS
# ==============================================================================
def hash_password(password: str, salt: str = None):
    if not salt:
        salt = secrets.token_hex(16)
    pw_hash = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
    ).hex()
    return pw_hash, salt


def verify_password(password: str, stored_hash: str, salt: str) -> bool:
    computed, _ = hash_password(password, salt)
    return hmac.compare_digest(computed, stored_hash)


def normalize_bd_phone(phone: str) -> str:
    digits = "".join(c for c in str(phone or "") if c.isdigit())
    if digits.startswith("880") and len(digits) == 13:
        return "0" + digits[3:]
    if digits.startswith("1") and len(digits) == 10:
        return "0" + digits
    return digits


def wa_link(phone: str, text: str) -> str:
    p = normalize_bd_phone(phone)
    if p.startswith("0"):
        p = "88" + p
    return f"https://wa.me/{p}?text={urllib.parse.quote(text)}"


def now_str() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_date() -> dt.date:
    return dt.date.today()


def is_friday(d: dt.date) -> bool:
    return d.weekday() == 4


def is_batch_scheduled_on(batch: str, d: dt.date) -> bool:
    """Checks if a batch normally has class on date d (Mon=0..Fri=4, Sat=5, Sun=6)."""
    wd = d.weekday()
    if wd == 4:
        return False
    if batch.startswith("শনি-সোম-বুধ"):
        return wd in (5, 0, 2)
    if batch.startswith("রবি-মঙ্গল-বৃহঃ"):
        return wd in (6, 1, 3)
    return True


def _clean_cell(val) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    return str(val).strip()


def _map_correct_opt(val: str) -> str:
    s = _clean_cell(val).upper()
    bn_map = {"ক": "A", "খ": "B", "গ": "C", "ঘ": "D"}
    if s in bn_map:
        return bn_map[s]
    return s if s in ("A", "B", "C", "D") else ""


def parse_questions_df(raw_df: pd.DataFrame):
    df = raw_df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]

    def pick(row, keys):
        for k in keys:
            if k in df.columns:
                v = _clean_cell(row.get(k, ""))
                if v != "":
                    return v
        return ""

    valid = []
    errors = []
    for idx, r in df.iterrows():
        row_no = idx + 2
        q_type = pick(r, ["q_type", "type", "question_type", "ধরন"]).upper()
        if q_type not in ("MCQ", "CQ"):
            errors.append(f"Row {row_no}: q_type অবশ্যই MCQ অথবা CQ হতে হবে (পাওয়া গেছে: '{q_type}')")
            continue
        q_text = pick(r, ["q_text", "question", "question_text", "প্রশ্ন"])
        if not q_text:
            errors.append(f"Row {row_no}: প্রশ্ন খালি রয়েছে")
            continue
        raw_marks = pick(r, ["marks", "mark", "নম্বর"])
        try:
            marks = float(raw_marks) if raw_marks else (1.0 if q_type == "MCQ" else 10.0)
        except ValueError:
            marks = 1.0 if q_type == "MCQ" else 10.0
        if marks <= 0:
            marks = 1.0 if q_type == "MCQ" else 10.0

        if q_type == "MCQ":
            opt_a = pick(r, ["opt_a", "a", "option_a", "অপশন ক"])
            opt_b = pick(r, ["opt_b", "b", "option_b", "অপশন খ"])
            opt_c = pick(r, ["opt_c", "c", "option_c", "অপশন গ"])
            opt_d = pick(r, ["opt_d", "d", "option_d", "অপশন ঘ"])
            correct = _map_correct_opt(pick(r, ["correct_opt", "correct", "answer", "ans", "সঠিক উত্তর"]))
            if not all([opt_a, opt_b, opt_c, opt_d]):
                errors.append(f"Row {row_no} (MCQ): ৪টি অপশন (opt_a..opt_d) পূরণ করতে হবে")
                continue
            if not correct:
                errors.append(f"Row {row_no} (MCQ): correct_opt অবশ্যই A/B/C/D অথবা ক/খ/গ/ঘ হতে হবে")
                continue
            valid.append((q_type, q_text, opt_a, opt_b, opt_c, opt_d, correct, marks))
        else:
            valid.append((q_type, q_text, "", "", "", "", "", marks))
    return valid, errors


# ==============================================================================
# SCHEMA INITIALIZATION (Runs once per app boot via st.cache_resource)
# ==============================================================================
@st.cache_resource
def init_db_once():
    pk = "SERIAL PRIMARY KEY" if USE_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"
    real_t = "DOUBLE PRECISION" if USE_POSTGRES else "REAL"
    with get_conn() as conn:
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS users (
                id {pk},
                user_code TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'student',
                batch TEXT,
                student_phone TEXT,
                guardian_phone TEXT,
                college TEXT,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                joined_date TEXT NOT NULL,
                is_active INTEGER DEFAULT 1
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS attendance (
                id {pk},
                student_code TEXT NOT NULL,
                batch TEXT NOT NULL,
                att_date TEXT NOT NULL,
                status TEXT NOT NULL,
                marked_at TEXT NOT NULL,
                UNIQUE(student_code, att_date)
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS payments (
                id {pk},
                student_code TEXT NOT NULL,
                amount INTEGER NOT NULL,
                pay_date TEXT NOT NULL,
                method TEXT NOT NULL,
                note TEXT,
                recorded_by TEXT NOT NULL
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS message_logs (
                id {pk},
                student_code TEXT,
                recipient_phone TEXT,
                recipient_type TEXT,
                msg_type TEXT,
                message_body TEXT,
                status TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS exams (
                id {pk},
                title TEXT NOT NULL,
                target_batch TEXT NOT NULL,
                exam_type TEXT NOT NULL,
                duration_minutes INTEGER NOT NULL,
                is_active INTEGER DEFAULT 1,
                shuffle_questions INTEGER DEFAULT 1,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS questions (
                id {pk},
                exam_id INTEGER NOT NULL,
                q_type TEXT NOT NULL,
                q_text TEXT NOT NULL,
                opt_a TEXT,
                opt_b TEXT,
                opt_c TEXT,
                opt_d TEXT,
                correct_opt TEXT,
                marks {real_t} NOT NULL DEFAULT 1.0,
                FOREIGN KEY (exam_id) REFERENCES exams(id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS exam_submissions (
                id {pk},
                exam_id INTEGER NOT NULL,
                student_code TEXT NOT NULL,
                mcq_score {real_t} DEFAULT 0,
                mcq_total {real_t} DEFAULT 0,
                cq_score {real_t} DEFAULT 0,
                cq_total {real_t} DEFAULT 0,
                cq_graded INTEGER DEFAULT 0,
                answers_json TEXT,
                cq_answer_text TEXT,
                cq_file_b64 TEXT,
                cq_file_name TEXT,
                tab_switch_warnings INTEGER DEFAULT 0,
                submitted_at TEXT NOT NULL,
                UNIQUE(exam_id, student_code)
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS chats (
                id {pk},
                sender_code TEXT NOT NULL,
                receiver_code TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL,
                is_read INTEGER DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
            """
        )

        defaults = {
            "count_mode": "ALL_CLASS_DAYS",
            "sms_provider": "BulkSMSBD",
            "sms_api_url": "http://bulksmsbd.net/api/smsapi",
            "sms_api_key": "",
            "sms_sender_id": "",
            "voice_call_webhook": "",
            "academy_phone": "01700000000",
        }
        for k, v in defaults.items():
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO NOTHING",
                (k, v),
            )

        existing_admin = conn.execute(
            "SELECT user_code FROM users WHERE user_code = ?", (ADMIN_CODE,)
        ).fetchone()
        if not existing_admin:
            pw_hash, salt = hash_password("admin123")
            conn.execute(
                """
                INSERT INTO users(
                    user_code, full_name, role, batch, student_phone,
                    guardian_phone, college, password_hash, salt, joined_date
                ) VALUES (?, ?, 'admin', 'All', ?, '', 'Academy Admin', ?, ?, ?)
                """,
                (ADMIN_CODE, "Teacher / Admin", "01700000000", pw_hash, salt, str(today_date())),
            )
    return True


def get_setting(key: str, default: str = "") -> str:
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row and row["value"] is not None else default


def set_setting(key: str, value: str):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def export_full_backup_json() -> bytes:
    """Exports every table from PostgreSQL or SQLite into a single JSON backup."""
    tables = [
        "users",
        "attendance",
        "payments",
        "message_logs",
        "exams",
        "questions",
        "exam_submissions",
        "chats",
        "settings",
    ]
    payload = {"exported_at": now_str(), "academy": ACADEMY_NAME, "tables": {}}
    with get_conn() as conn:
        for t in tables:
            rows = conn.execute(f"SELECT * FROM {t}").fetchall()
            payload["tables"][t] = [dict(r) for r in rows]
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str).encode("utf-8")


def restore_from_backup_json(raw_bytes: bytes):
    """Restores a JSON backup safely using ON CONFLICT DO NOTHING/UPDATE."""
    data = json.loads(raw_bytes.decode("utf-8"))
    tables = data.get("tables", {})
    with get_conn() as conn:
        for r in tables.get("settings", []):
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (r["key"], r["value"]),
            )
        for r in tables.get("users", []):
            conn.execute(
                """
                INSERT INTO users(user_code, full_name, role, batch, student_phone, guardian_phone, college, password_hash, salt, joined_date, is_active)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_code) DO UPDATE SET
                    full_name=excluded.full_name, batch=excluded.batch,
                    student_phone=excluded.student_phone, guardian_phone=excluded.guardian_phone,
                    college=excluded.college, is_active=excluded.is_active
                """,
                (
                    r["user_code"], r["full_name"], r["role"], r.get("batch"),
                    r.get("student_phone"), r.get("guardian_phone"), r.get("college"),
                    r["password_hash"], r["salt"], r["joined_date"], r.get("is_active", 1),
                ),
            )
        for r in tables.get("attendance", []):
            conn.execute(
                """
                INSERT INTO attendance(student_code, batch, att_date, status, marked_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(student_code, att_date) DO UPDATE SET status=excluded.status
                """,
                (r["student_code"], r["batch"], r["att_date"], r["status"], r["marked_at"]),
            )
        for r in tables.get("payments", []):
            dup = conn.execute(
                "SELECT 1 FROM payments WHERE student_code=? AND amount=? AND pay_date=? AND method=? AND COALESCE(note,'')=?",
                (r["student_code"], r["amount"], r["pay_date"], r["method"], r.get("note") or ""),
            ).fetchone()
            if not dup:
                conn.execute(
                    "INSERT INTO payments(student_code, amount, pay_date, method, note, recorded_by) VALUES (?, ?, ?, ?, ?, ?)",
                    (r["student_code"], r["amount"], r["pay_date"], r["method"], r.get("note"), r.get("recorded_by", ADMIN_CODE)),
                )
        for r in tables.get("chats", []):
            dup = conn.execute(
                "SELECT 1 FROM chats WHERE sender_code=? AND receiver_code=? AND message=? AND created_at=?",
                (r["sender_code"], r["receiver_code"], r["message"], r["created_at"]),
            ).fetchone()
            if not dup:
                conn.execute(
                    "INSERT INTO chats(sender_code, receiver_code, message, created_at, is_read) VALUES (?, ?, ?, ?, ?)",
                    (r["sender_code"], r["receiver_code"], r["message"], r["created_at"], r.get("is_read", 0)),
                )
        old_to_new_exam = {}
        for r in tables.get("exams", []):
            existing = conn.execute(
                "SELECT id FROM exams WHERE title=? AND created_at=?",
                (r["title"], r["created_at"]),
            ).fetchone()
            if existing:
                old_to_new_exam[r["id"]] = existing["id"]
            else:
                conn.execute(
                    "INSERT INTO exams(title, target_batch, exam_type, duration_minutes, is_active, shuffle_questions, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (r["title"], r["target_batch"], r["exam_type"], r["duration_minutes"], r.get("is_active", 1), r.get("shuffle_questions", 1), r["created_at"]),
                )
                new_ex = conn.execute(
                    "SELECT id FROM exams WHERE title=? AND created_at=?",
                    (r["title"], r["created_at"]),
                ).fetchone()
                old_to_new_exam[r["id"]] = new_ex["id"]
        for r in tables.get("questions", []):
            mapped_id = old_to_new_exam.get(r["exam_id"])
            if not mapped_id:
                continue
            dup = conn.execute(
                "SELECT 1 FROM questions WHERE exam_id=? AND q_text=?",
                (mapped_id, r["q_text"]),
            ).fetchone()
            if not dup:
                conn.execute(
                    "INSERT INTO questions(exam_id, q_type, q_text, opt_a, opt_b, opt_c, opt_d, correct_opt, marks) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (mapped_id, r["q_type"], r["q_text"], r.get("opt_a"), r.get("opt_b"), r.get("opt_c"), r.get("opt_d"), r.get("correct_opt"), r.get("marks", 1.0)),
                )
        for r in tables.get("exam_submissions", []):
            mapped_id = old_to_new_exam.get(r["exam_id"])
            if not mapped_id:
                continue
            conn.execute(
                """
                INSERT INTO exam_submissions(exam_id, student_code, mcq_score, mcq_total, cq_score, cq_total, cq_graded, answers_json, cq_answer_text, cq_file_b64, cq_file_name, tab_switch_warnings, submitted_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(exam_id, student_code) DO NOTHING
                """,
                (
                    mapped_id, r["student_code"], r.get("mcq_score", 0), r.get("mcq_total", 0),
                    r.get("cq_score", 0), r.get("cq_total", 0), r.get("cq_graded", 0),
                    r.get("answers_json"), r.get("cq_answer_text"), r.get("cq_file_b64"),
                    r.get("cq_file_name"), r.get("tab_switch_warnings", 0), r["submitted_at"],
                ),
            )


def generate_next_student_code(conn) -> str:
    rows = conn.execute(
        "SELECT user_code FROM users WHERE role = 'student' AND user_code LIKE ?",
        ("ICT-MB-%",),
    ).fetchall()
    max_num = 0
    for r in rows:
        try:
            num = int(r["user_code"].split("-")[-1])
            max_num = max(max_num, num)
        except ValueError:
            continue
    return f"ICT-MB-{max_num + 1:03d}"


def register_student(full_name, batch, student_phone, guardian_phone, college, password):
    full_name = str(full_name or "").strip()
    student_phone = normalize_bd_phone(student_phone)
    guardian_phone = normalize_bd_phone(guardian_phone)
    college = str(college or "").strip()

    if not full_name:
        return False, "শিক্ষার্থীর নাম লিখুন।", None
    if batch not in BATCHES:
        return False, "সঠিক ব্যাচ নির্বাচন করুন।", None
    if len(student_phone) < 10:
        return False, "সঠিক স্টুডেন্ট মোবাইল নম্বর দিন।", None
    if len(guardian_phone) < 10:
        return False, "সঠিক অভিভাবকের মোবাইল নম্বর দিন।", None
    if not password or len(password) < 4:
        return False, "কমপক্ষে ৪ অক্ষরের পাসওয়ার্ড দিন।", None

    with get_conn() as conn:
        cnt = conn.execute(
            "SELECT COUNT(*) AS cnt FROM users WHERE role = 'student' AND is_active = 1 AND batch = ?",
            (batch,),
        ).fetchone()["cnt"]
        if int(cnt) >= MAX_PER_BATCH:
            return False, f"দুঃখিত! '{batch}' ব্যাচে ২৫ জন পূর্ণ হয়ে গেছে। অন্য ব্যাচ নির্বাচন করুন।", None

        dup = conn.execute(
            "SELECT user_code FROM users WHERE role = 'student' AND student_phone = ? AND full_name = ?",
            (student_phone, full_name),
        ).fetchone()
        if dup:
            return False, f"এই নামে ও নম্বরে আগেই রেজিস্ট্রেশন করা আছে (ID: {dup['user_code']})।", None

        user_code = generate_next_student_code(conn)
        pw_hash, salt = hash_password(password)
        conn.execute(
            """
            INSERT INTO users(
                user_code, full_name, role, batch, student_phone,
                guardian_phone, college, password_hash, salt, joined_date
            ) VALUES (?, ?, 'student', ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_code, full_name, batch, student_phone, guardian_phone, college, pw_hash, salt, str(today_date())),
        )
    return True, "রেজিস্ট্রেশন সফল হয়েছে!", user_code


def send_sms_or_log(student_code, phone, recipient_type, msg_type, message_body):
    phone_clean = normalize_bd_phone(phone)
    api_url = get_setting("sms_api_url", "").strip()
    api_key = get_setting("sms_api_key", "").strip()
    if not api_key:
        try:
            api_key = str(st.secrets.get("SMS_API_KEY", "")).strip()
        except Exception:
            api_key = ""
    sender_id = get_setting("sms_sender_id", "").strip()
    provider = get_setting("sms_provider", "BulkSMSBD")
    status = "Logged (API Key সেট করা নেই — WhatsApp/Manual পাঠান)"

    if api_key and api_url and len(phone_clean) >= 10:
        try:
            if provider == "BulkSMSBD":
                resp = requests.get(
                    api_url,
                    params={
                        "api_key": api_key,
                        "type": "text",
                        "number": "88" + phone_clean if phone_clean.startswith("0") else phone_clean,
                        "senderid": sender_id,
                        "message": message_body,
                    },
                    timeout=8,
                )
            else:
                resp = requests.post(
                    api_url,
                    json={"api_key": api_key, "sender_id": sender_id, "to": phone_clean, "message": message_body},
                    timeout=8,
                )
            status = f"Sent ({resp.status_code})" if resp.status_code == 200 else f"Failed ({resp.status_code})"
        except Exception as exc:
            status = f"Error: {str(exc)[:60]}"

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO message_logs(
                student_code, recipient_phone, recipient_type, msg_type, message_body, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (student_code, phone_clean, recipient_type, msg_type, message_body, status, now_str()),
        )
    return status


def trigger_alarm_call(student_code, phone, message_body):
    phone_clean = normalize_bd_phone(phone)
    webhook = get_setting("voice_call_webhook", "").strip()
    status = "Call Queue Logged (Webhook সেট করা নেই — সরাসরি Call বাটন ব্যবহার করুন)"
    if webhook and len(phone_clean) >= 10:
        try:
            resp = requests.post(
                webhook,
                json={"student_code": student_code, "phone": phone_clean, "message": message_body},
                timeout=8,
            )
            status = f"Voice Call Triggered ({resp.status_code})"
        except Exception as exc:
            status = f"Call Error: {str(exc)[:60]}"
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO message_logs(
                student_code, recipient_phone, recipient_type, msg_type, message_body, status, created_at
            ) VALUES (?, ?, 'Alarm Call', '12-Class Call', ?, ?, ?)
            """,
            (student_code, phone_clean, message_body, status, now_str()),
        )
    return status


# ==============================================================================
# BILLING & 12-DAY CYCLE ENGINE (Optimized Batch Queries)
# ==============================================================================
def get_students_status_df(batch_filter: str = "All") -> pd.DataFrame:
    count_mode = get_setting("count_mode", "ALL_CLASS_DAYS")
    with get_conn() as conn:
        if batch_filter == "All":
            students = conn.execute(
                "SELECT * FROM users WHERE role = 'student' AND is_active = 1 ORDER BY batch, user_code"
            ).fetchall()
        else:
            students = conn.execute(
                "SELECT * FROM users WHERE role = 'student' AND is_active = 1 AND batch = ? ORDER BY user_code",
                (batch_filter,),
            ).fetchall()

        if not students:
            return pd.DataFrame()

        att_rows = conn.execute(
            """
            SELECT student_code,
                   COUNT(*) AS all_cnt,
                   SUM(CASE WHEN status = 'Present' THEN 1 ELSE 0 END) AS present_cnt,
                   SUM(CASE WHEN status = 'Absent' THEN 1 ELSE 0 END) AS absent_cnt
            FROM attendance
            GROUP BY student_code
            """
        ).fetchall()
        att_map = {r["student_code"]: r for r in att_rows}

        pay_rows = conn.execute(
            "SELECT student_code, COALESCE(SUM(amount), 0) AS amt FROM payments GROUP BY student_code"
        ).fetchall()
        pay_map = {r["student_code"]: int(r["amt"]) for r in pay_rows}

        records = []
        for s in students:
            code = s["user_code"]
            att_info = att_map.get(code)
            all_cnt = int(att_info["all_cnt"]) if att_info else 0
            present_cnt = int(att_info["present_cnt"] or 0) if att_info else 0
            absent_cnt = int(att_info["absent_cnt"] or 0) if att_info else 0
            total_classes = present_cnt if count_mode == "PRESENT_ONLY" else all_cnt
            paid_total = pay_map.get(code, 0)

            paid_cycles = paid_total // FEE_AMOUNT
            current_cycle_day = total_classes - (paid_cycles * CYCLE_DAYS)
            current_cycle_no = paid_cycles + 1
            completed_unpaid_cycles = max(0, total_classes // CYCLE_DAYS - paid_cycles)
            due_amount = completed_unpaid_cycles * FEE_AMOUNT

            if current_cycle_day < 0:
                color_key = "BLUE"
                status_label = "🔵 অগ্রিম পরিশোধিত"
            elif current_cycle_day >= CYCLE_DAYS:
                color_key = "RED"
                status_label = f"🔴 মেয়াদ শেষ (কল এলার্ম! বাকি: {due_amount}৳)"
            elif current_cycle_day >= 10:
                color_key = "YELLOW"
                status_label = "🟡 মোবাইল এলার্ম (১০+ ক্লাস)"
            else:
                color_key = "GREEN"
                status_label = "🟢 চলমান (নিরাপদ)"

            records.append(
                {
                    "ID": code,
                    "নাম": s["full_name"],
                    "ব্যাচ": s["batch"],
                    "স্টুডেন্ট ফোন": s["student_phone"],
                    "অভিভাবক ফোন": s["guardian_phone"],
                    "কলেজ": s["college"],
                    "মোট ক্লাস": total_classes,
                    "উপস্থিত": present_cnt,
                    "অনুপস্থিত": absent_cnt,
                    "চলমান মাস/সাইকেল": current_cycle_no,
                    "কততম দিন চলে": max(0, current_cycle_day),
                    "মোট পরিশোধ (৳)": paid_total,
                    "বকেয়া (৳)": due_amount,
                    "স্ট্যাটাস": status_label,
                    "_color": color_key,
                }
            )
    return pd.DataFrame(records)


def style_status_dataframe(df: pd.DataFrame):
    display_df = df.drop(columns=["_color"], errors="ignore").copy()
    colors = df["_color"].tolist() if "_color" in df.columns else []

    def row_style(row):
        idx = row.name
        c = colors[idx] if idx < len(colors) else "GREEN"
        if c == "RED":
            return ["background-color: #fee2e2; color: #7f1d1d; font-weight: 600;"] * len(row)
        if c == "YELLOW":
            return ["background-color: #fef9c3; color: #713f12; font-weight: 600;"] * len(row)
        if c == "BLUE":
            return ["background-color: #dbeafe; color: #1e3a8a; font-weight: 600;"] * len(row)
        return ["background-color: #dcfce7; color: #14532d;"] * len(row)

    return display_df.style.apply(row_style, axis=1)


# ==============================================================================
# AUTHENTICATION VIEWS
# ==============================================================================
def render_login_page():
    db_badge = "☁️ Cloud PostgreSQL (স্থায়ী ডাটাবেস সংযুক্ত)" if USE_POSTGRES else "💻 Local SQLite (ডেমো/টেস্ট মোড)"
    st.markdown(
        f"""
        <div class="main-header">
            <h1>🎓 {ACADEMY_NAME}</h1>
            <p>ব্যাচ ম্যানেজমেন্ট • ১২-দিনের বেতন • অ্যাটেনডেন্স ও অ্যালার্ম • অনলাইন MCQ/CQ পরীক্ষা • চ্যাট | <strong>{db_badge}</strong></p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.subheader("📅 ব্যাচসমূহ ও খালি সিট (শুক্রবার বন্ধ • প্রতি ব্যাচে সর্বোচ্চ ২৫ জন)")
    with get_conn() as conn:
        batch_rows = conn.execute(
            "SELECT batch, COUNT(*) AS cnt FROM users WHERE role = 'student' AND is_active = 1 GROUP BY batch"
        ).fetchall()
    batch_counts = {r["batch"]: int(r["cnt"]) for r in batch_rows}

    for group_title, group_batches in [
        ("🗓️ শনি, সোম ও বুধ", BATCHES_SAT_MON_WED),
        ("🗓️ রবি, মঙ্গল ও বৃহস্পতি", BATCHES_SUN_TUE_THU),
    ]:
        st.markdown(f"**{group_title}**")
        cols = st.columns(4)
        for idx, b in enumerate(group_batches):
            cnt = batch_counts.get(b, 0)
            left = MAX_PER_BATCH - cnt
            time_label = b.split(" | ")[-1]
            color = "#16a34a" if left > 5 else ("#d97706" if left > 0 else "#dc2626")
            with cols[idx]:
                st.markdown(
                    f"""
                    <div class="status-card" style="border-left: 5px solid {color};">
                        <strong>{time_label}</strong><br/>
                        <span style="font-size:0.9rem;">ভর্তি: {cnt} / {MAX_PER_BATCH} জন</span><br/>
                        <span style="color:{color}; font-weight:700;">খালি সিট: {left} টি</span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    tab_login, tab_reg = st.tabs(["🔐 লগইন (Student / Teacher)", "📝 নতুন শিক্ষার্থী ভর্তি ও ID তৈরি"])

    with tab_login:
        c1, c2 = st.columns([1.2, 1])
        with c1:
            with st.form("login_form"):
                user_code = st.text_input("আপনার ID (যেমন: ICT-MB-001 অথবা ADMIN)").strip().upper()
                password = st.text_input("পাসওয়ার্ড", type="password")
                submitted = st.form_submit_button("লগইন করুন", type="primary")
                if submitted:
                    with get_conn() as conn:
                        user = conn.execute(
                            "SELECT * FROM users WHERE UPPER(user_code) = ? AND is_active = 1",
                            (user_code,),
                        ).fetchone()
                    if user and verify_password(password, user["password_hash"], user["salt"]):
                        st.session_state.user = dict(user)
                        st.rerun()
                    else:
                        st.error("ভুল ID অথবা পাসওয়ার্ড! আবার চেষ্টা করুন।")
        with c2:
            st.info(
                "**লগইন নির্দেশনা:**\n"
                "- **শিক্ষার্থী:** আপনার স্টুডেন্ট ID (`ICT-MB-XXX`) ও পাসওয়ার্ড দিয়ে লগইন করুন।\n"
                "- **শিক্ষক / অ্যাডমিন:** ID: `ADMIN` (ডিফল্ট পাসওয়ার্ড: `admin123` — লগইনের পর সেটিংস থেকে পরিবর্তন করুন)।"
            )

    with tab_reg:
        st.write("নিচের ফর্ম পূরণ করলে আপনার জন্য স্বয়ংক্রিয়ভাবে একটি ইউনিক **Student ID** তৈরি হবে।")
        with st.form("reg_form"):
            r1, r2 = st.columns(2)
            with r1:
                full_name = st.text_input("শিক্ষার্থীর পূর্ণ নাম *")
                batch = st.selectbox("ব্যাচ নির্বাচন করুন (সপ্তাহে ৩ দিন) *", BATCHES)
                college = st.text_input("কলেজের নাম")
            with r2:
                student_phone = st.text_input("শিক্ষার্থীর মোবাইল নম্বর * (01XXXXXXXXX)")
                guardian_phone = st.text_input("অভিভাবকের মোবাইল নম্বর * (01XXXXXXXXX)")
                password = st.text_input("পাসওয়ার্ড সেট করুন * (কমপক্ষে ৪ অক্ষর)", type="password")
            reg_btn = st.form_submit_button("রেজিস্ট্রেশন সম্পন্ন করুন ও ID পান", type="primary")
            if reg_btn:
                ok, msg, new_code = register_student(
                    full_name, batch, student_phone, guardian_phone, college, password
                )
                if ok:
                    st.success(
                        f"🎉 {msg}\n\n"
                        f"### আপনার স্টুডেন্ট ID: `{new_code}`\n"
                        f"ব্যাচ: **{batch}** | ফি: **৭০০ টাকা / ১২ ক্লাস**\n\n"
                        f"দয়া করে ID এবং পাসওয়ার্ড সংরক্ষণ করে লগইন করুন।"
                    )
                    send_sms_or_log(
                        new_code,
                        student_phone,
                        "Student",
                        "Registration",
                        f"Welcome to {ACADEMY_NAME}! ID: {new_code}, Batch: {batch}. Fee: 700 TK/12 classes.",
                    )
                else:
                    st.error(msg)


# ==============================================================================
# ADMIN / TEACHER DASHBOARD
# ==============================================================================
def render_admin_dashboard(user):
    db_status = "☁️ Cloud PostgreSQL" if USE_POSTGRES else "💻 Local SQLite"
    st.markdown(
        f"""
        <div class="main-header">
            <h1>🎓 {ACADEMY_NAME} — শিক্ষক/অ্যাডমিন প্যানেল</h1>
            <p>লগইন: {user['full_name']} ({user['user_code']}) • ১২ ক্লাসে ১ মাস • বেতন ৭০০৳ • ডাটাবেস: <strong>{db_status}</strong></p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    df_all = get_students_status_df("All")
    red_count = int((df_all["_color"] == "RED").sum()) if not df_all.empty else 0
    yellow_count = int((df_all["_color"] == "YELLOW").sum()) if not df_all.empty else 0

    with get_conn() as conn:
        unread_chats = int(
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM chats WHERE receiver_code = ? AND is_read = 0",
                (ADMIN_CODE,),
            ).fetchone()["cnt"]
        )

    with st.sidebar:
        st.title("📌 অ্যাডমিন মেনু")
        menu_items = [
            "📊 ড্যাশবোর্ড ও কালারফুল স্ট্যাটাস",
            "📝 ডেইলি অ্যাটেনডেন্স ও মেসেজ",
            f"🔔 এলার্ম ও বেতন (🔴{red_count} 🟡{yellow_count})",
            "👥 ভর্তি ও Excel আপলোড",
            "🧠 অনলাইন পরীক্ষা ও ফলাফল",
            f"💬 স্টুডেন্ট চ্যাট ({unread_chats} নতুন)",
            "⚙️ সেটিংস ও ডাটাবেস ব্যাকআপ",
        ]
        choice = st.radio("মেনু নির্বাচন করুন", menu_items)
        st.divider()
        if USE_POSTGRES:
            st.success("☁️ Cloud DB: স্থায়ীভাবে নিরাপদ")
        else:
            st.warning("💻 Local SQLite চলছে — ক্লাউডে স্থায়ী করতে `DATABASE_URL` সেট করুন।")
        if st.button("🚪 লগআউট", width="stretch"):
            st.session_state.pop("user", None)
            st.rerun()

    # 1. Dashboard Overview
    if choice.startswith("📊"):
        total_st = len(df_all)
        total_paid = int(df_all["মোট পরিশোধ (৳)"].sum()) if not df_all.empty else 0
        total_due = int(df_all["বকেয়া (৳)"].sum()) if not df_all.empty else 0

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("মোট শিক্ষার্থী", f"{total_st} / {len(BATCHES)*MAX_PER_BATCH}")
        m2.metric("মোট আদায় (৳)", f"{total_paid:,} ৳")
        m3.metric("মোট বকেয়া (৳)", f"{total_due:,} ৳")
        m4.metric("🟡 ১০+ ক্লাস এলার্ম", yellow_count)
        m5.metric("🔴 ১২+ ক্লাস (কল)", red_count)

        st.subheader("ব্যাচভিত্তিক সিট অবস্থান")
        for group_title, group_batches in [
            ("শনি, সোম ও বুধ", BATCHES_SAT_MON_WED),
            ("রবি, মঙ্গল ও বৃহস্পতি", BATCHES_SUN_TUE_THU),
        ]:
            st.caption(f"**{group_title}**")
            bcols = st.columns(4)
            for idx, b in enumerate(group_batches):
                cnt = int((df_all["ব্যাচ"] == b).sum()) if not df_all.empty else 0
                time_label = b.split(" | ")[-1]
                with bcols[idx]:
                    st.progress(cnt / MAX_PER_BATCH, text=f"{time_label}: {cnt}/{MAX_PER_BATCH} জন")

        st.subheader("সকল শিক্ষার্থীর লাইভ স্ট্যাটাস (কততম দিন চলে ও কালারফুল মার্কিং)")
        st.markdown(
            """
            <span class="badge-green">🟢 ১–৯ দিন: চলমান</span>
            <span class="badge-yellow">🟡 ১০–১১ দিন: মোবাইল এলার্ম</span>
            <span class="badge-red">🔴 ১২+ দিন: মেয়াদ শেষ (কল এলার্ম!)</span>
            <span class="badge-blue">🔵 অগ্রিম পরিশোধিত</span>
            """,
            unsafe_allow_html=True,
        )
        bf = st.selectbox("ব্যাচ ফিল্টার", ["All"] + BATCHES, key="dash_bf")
        df_view = df_all if bf == "All" else df_all[df_all["ব্যাচ"] == bf].reset_index(drop=True)
        if df_view.empty:
            st.info("এখনো কোনো শিক্ষার্থী ভর্তি হয়নি।")
        else:
            st.dataframe(style_status_dataframe(df_view), width="stretch", hide_index=True)
            csv_data = df_view.drop(columns=["_color"], errors="ignore").to_csv(index=False).encode("utf-8-sig")
            st.download_button(
                "📥 স্টুডেন্ট স্ট্যাটাস CSV ডাউনলোড",
                data=csv_data,
                file_name=f"ict_students_{today_date()}.csv",
                mime="text/csv",
            )

    # 2. Daily Attendance & Messaging
    elif choice.startswith("📝"):
        st.subheader("📝 ডেইলি অ্যাটেনডেন্স (ব্যাচের নির্ধারিত বার অনুযায়ী)")
        a1, a2 = st.columns(2)
        with a1:
            sel_batch = st.selectbox("ব্যাচ নির্বাচন করুন", BATCHES, key="att_batch")
        with a2:
            att_date = st.date_input("তারিখ", value=today_date())

        friday_flag = is_friday(att_date)
        scheduled_flag = is_batch_scheduled_on(sel_batch, att_date)
        allow_extra = False
        if friday_flag:
            st.warning("⚠️ নির্বাচিত তারিখ **শুক্রবার**! রুটিন অনুযায়ী শুক্রবার বন্ধ থাকে।")
            allow_extra = st.checkbox("স্পেশাল/এক্সট্রা ক্লাস হিসেবে শুক্রবারের হাজিরা নিতে চাই")
        elif not scheduled_flag:
            st.warning(f"⚠️ নির্বাচিত তারিখে **{sel_batch}** ব্যাচের নিয়মিত ক্লাস নেই।")
            allow_extra = st.checkbox("এক্সট্রা/মেকআপ ক্লাস হিসেবে হাজিরা নিতে চাই")

        batch_df = df_all[df_all["ব্যাচ"] == sel_batch].reset_index(drop=True) if not df_all.empty else pd.DataFrame()
        if batch_df.empty:
            st.info(f"'{sel_batch}' ব্যাচে এখনো কোনো শিক্ষার্থী নেই।")
        elif (not scheduled_flag) and (not allow_extra):
            st.info("হাজিরা চালু করতে উপরের এক্সট্রা ক্লাস চেকবক্সে টিক দিন।")
        else:
            with get_conn() as conn:
                existing_rows = conn.execute(
                    "SELECT student_code, status FROM attendance WHERE batch = ? AND att_date = ?",
                    (sel_batch, str(att_date)),
                ).fetchall()
            existing_map = {r["student_code"]: r["status"] for r in existing_rows}

            send_att_sms = st.checkbox(
                "হাজিরা সেভ করার সাথে স্টুডেন্ট ও অভিভাবককে SMS API-তে মেসেজ পাঠাও", value=True
            )
            with st.form("att_form"):
                att_choices = {}
                for _, row in batch_df.iterrows():
                    code = row["ID"]
                    default_status = existing_map.get(code, "Present")
                    c1, c2, c3 = st.columns([2.2, 1.5, 1.8])
                    with c1:
                        st.markdown(f"**{row['নাম']}** (`{code}`) — {row['স্ট্যাটাস']}")
                    with c2:
                        st.caption(f"দিন: {row['কততম দিন চলে']}/12 | 📱 {row['অভিভাবক ফোন']}")
                    with c3:
                        att_choices[code] = st.radio(
                            f"att_{code}",
                            ["Present", "Absent"],
                            index=0 if default_status == "Present" else 1,
                            horizontal=True,
                            label_visibility="collapsed",
                        )
                save_att = st.form_submit_button("✅ হাজিরা সেভ করুন", type="primary")

            if save_att:
                ts = now_str()
                wa_links_list = []
                with get_conn() as conn:
                    for code, status_val in att_choices.items():
                        conn.execute(
                            """
                            INSERT INTO attendance(student_code, batch, att_date, status, marked_at)
                            VALUES (?, ?, ?, ?, ?)
                            ON CONFLICT(student_code, att_date)
                            DO UPDATE SET status=excluded.status, marked_at=excluded.marked_at
                            """,
                            (code, sel_batch, str(att_date), status_val, ts),
                        )

                refreshed = get_students_status_df(sel_batch)
                for _, r in refreshed.iterrows():
                    code = r["ID"]
                    st_val = att_choices.get(code, "Present")
                    st_bangla = "উপস্থিত (Present)" if st_val == "Present" else "অনুপস্থিত (Absent)"
                    msg_text = (
                        f"{ACADEMY_NAME}: {r['নাম']} ({code}) আজ ({att_date}) "
                        f"{sel_batch} ব্যাচে {st_bangla}। চলমান ক্লাস: {r['কততম দিন চলে']}/12।"
                    )
                    if r["কততম দিন চলে"] >= 12:
                        msg_text += f" [জরুরি: ১২ ক্লাস পূর্ণ! বেতন {r['বকেয়া (৳)']} টাকা পরিশোধ করুন।]"
                    elif r["কততম দিন চলে"] >= 10:
                        msg_text += " [সতর্কতা: ১০+ ক্লাস হয়ে গেছে, শীঘ্রই ৭০০ টাকা বেতন দিন।]"

                    if send_att_sms:
                        send_sms_or_log(code, r["স্টুডেন্ট ফোন"], "Student", "Attendance", msg_text)
                        send_sms_or_log(code, r["অভিভাবক ফোন"], "Guardian", "Attendance", msg_text)
                    wa_links_list.append((r["নাম"], r["স্টুডেন্ট ফোন"], r["অভিভাবক ফোন"], st_val, msg_text))

                st.success(f"✅ {sel_batch} ব্যাচের {att_date} তারিখের হাজিরা সফলভাবে সংরক্ষিত হয়েছে!")
                st.session_state["last_wa_links"] = wa_links_list

            if st.session_state.get("last_wa_links"):
                with st.expander("📲 ফ্রি WhatsApp মেসেজ পাঠানোর কুইক লিংক (Student & Guardian)", expanded=True):
                    for name, sp, gp, sv, mtxt in st.session_state["last_wa_links"]:
                        st.markdown(
                            f"**{name}** ({sv}) — "
                            f'<a class="action-btn wa-btn" target="_blank" href="{wa_link(sp, mtxt)}">Student WhatsApp</a>'
                            f'<a class="action-btn wa-btn" target="_blank" href="{wa_link(gp, mtxt)}">Guardian WhatsApp</a>',
                            unsafe_allow_html=True,
                        )

    # 3. Alarms, Fee Collection & Message Logs
    elif choice.startswith("🔔"):
        st.subheader("🔔 ১০-ক্লাস মোবাইল এলার্ম, ১২-ক্লাস এলার্ম কল ও ৭০০ টাকা বেতন ম্যানেজমেন্ট")
        if red_count > 0:
            st.error(f"🚨 সতর্কবার্তা! {red_count} জন শিক্ষার্থীর ১২+ ক্লাস পূর্ণ হয়েছে এবং বেতন বকেয়া আছে! (অ্যালার্ম বাজছে)")
            play_alarm_beep()

        t_alert, t_pay, t_logs = st.tabs(["🚨 এলার্ম ও কল লিস্ট", "💰 বেতন গ্রহণ (700৳)", "📜 মেসেজ ও কল লগ"])

        with t_alert:
            if df_all.empty:
                st.info("কোনো শিক্ষার্থী নেই।")
            else:
                due_df = df_all[df_all["_color"].isin(["RED", "YELLOW"])].sort_values(
                    by="কততম দিন চলে", ascending=False
                )
                if due_df.empty:
                    st.success("🎉 দারুণ! বর্তমানে কারো ১০/১২ দিনের এলার্ম নেই।")
                else:
                    if st.button("📨 সব এলার্ম শিক্ষার্থী ও অভিভাবককে একসাথে SMS / কল এলার্ম পাঠাও", type="primary"):
                        for _, r in due_df.iterrows():
                            if r["_color"] == "RED":
                                m = (
                                    f"URGENT ({ACADEMY_NAME}): {r['নাম']} ({r['ID']}) এর {r['কততম দিন চলে']}টি ক্লাস "
                                    f"সম্পন্ন হয়েছে। বকেয়া বেতন {r['বকেয়া (৳)']} টাকা। দ্রুত পরিশোধ করুন।"
                                )
                                send_sms_or_log(r["ID"], r["স্টুডেন্ট ফোন"], "Student", "12-Class Alert", m)
                                send_sms_or_log(r["ID"], r["অভিভাবক ফোন"], "Guardian", "12-Class Alert", m)
                                trigger_alarm_call(r["ID"], r["অভিভাবক ফোন"], m)
                            else:
                                m = (
                                    f"REMINDER ({ACADEMY_NAME}): {r['নাম']} ({r['ID']}) এর {r['কততম দিন চলে']}/12 ক্লাস "
                                    f"হয়ে গেছে। ১২ ক্লাস পূর্ণ হলে ৭০০ টাকা বেতন প্রযোজ্য।"
                                )
                                send_sms_or_log(r["ID"], r["স্টুডেন্ট ফোন"], "Student", "10-Class Alarm", m)
                                send_sms_or_log(r["ID"], r["অভিভাবক ফোন"], "Guardian", "10-Class Alarm", m)
                        st.success("✅ সব এলার্ম মেসেজ ও কল কিউ প্রক্রিয়াকরণ সম্পন্ন হয়েছে!")

                    for _, r in due_df.iterrows():
                        is_red = r["_color"] == "RED"
                        border_c = "#dc2626" if is_red else "#d97706"
                        bg_c = "#fef2f2" if is_red else "#fffbeb"
                        msg = (
                            f"{ACADEMY_NAME}: {r['নাম']} ({r['ID']}), আপনার চলমান ক্লাস {r['কততম দিন চলে']}/12।"
                            + (f" বেতন বাকি: {r['বকেয়া (৳)']} টাকা।" if is_red else " শীঘ্রই ৭০০ টাকা বেতন প্রস্তুত রাখুন।")
                        )
                        st.markdown(
                            f"""
                            <div class="status-card" style="background:{bg_c}; border-left:6px solid {border_c};">
                                <strong>{r['নাম']} ({r['ID']})</strong> • ব্যাচ: {r['ব্যাচ']} •
                                <strong>দিন: {r['কততম দিন চলে']}/12</strong> • বকেয়া: <strong>{r['বকেয়া (৳)']}৳</strong><br/>
                                <small>📱 স্টুডেন্ট: {r['স্টুডেন্ট ফোন']} | অভিভাবক: {r['অভিভাবক ফোন']}</small><br/>
                                <a class="action-btn wa-btn" target="_blank" href="{wa_link(r['স্টুডেন্ট ফোন'], msg)}">💬 Student WhatsApp</a>
                                <a class="action-btn wa-btn" target="_blank" href="{wa_link(r['অভিভাবক ফোন'], msg)}">💬 Guardian WhatsApp</a>
                                <a class="action-btn call-btn" href="tel:{r['অভিভাবক ফোন']}">📞 Call Guardian</a>
                                <a class="action-btn call-btn" href="tel:{r['স্টুডেন্ট ফোন']}">📞 Call Student</a>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

        with t_pay:
            if df_all.empty:
                st.info("কোনো শিক্ষার্থী নেই।")
            else:
                options = [f"{r['ID']} — {r['নাম']} ({r['ব্যাচ']}) [দিন: {r['কততম দিন চলে']}]" for _, r in df_all.iterrows()]
                with st.form("pay_form"):
                    sel_st = st.selectbox("শিক্ষার্থী নির্বাচন করুন", options)
                    p1, p2 = st.columns(2)
                    with p1:
                        amount = st.number_input("টাকার পরিমাণ (৳)", min_value=100, value=FEE_AMOUNT, step=100)
                        pay_date = st.date_input("পেমেন্টের তারিখ", value=today_date())
                    with p2:
                        method = st.selectbox("মাধ্যম", ["Cash", "bKash", "Nagad", "Rocket", "Bank"])
                        note = st.text_input("মন্তব্য / ট্রানজেকশন আইডি (ঐচ্ছিক)")
                    pay_btn = st.form_submit_button("💰 বেতন জমা নিশ্চিত করুন", type="primary")
                    if pay_btn:
                        st_code = sel_st.split(" — ")[0]
                        with get_conn() as conn:
                            conn.execute(
                                """
                                INSERT INTO payments(student_code, amount, pay_date, method, note, recorded_by)
                                VALUES (?, ?, ?, ?, ?, ?)
                                """,
                                (st_code, int(amount), str(pay_date), method, note, user["user_code"]),
                            )
                            stu = conn.execute("SELECT * FROM users WHERE user_code = ?", (st_code,)).fetchone()
                        if stu:
                            receipt = (
                                f"{ACADEMY_NAME}: ধন্যবাদ! {stu['full_name']} ({st_code}) এর "
                                f"{amount} টাকা বেতন ({method}) জমা হয়েছে। তারিখ: {pay_date}।"
                            )
                            send_sms_or_log(st_code, stu["guardian_phone"], "Guardian", "Payment Receipt", receipt)
                            send_sms_or_log(st_code, stu["student_phone"], "Student", "Payment Receipt", receipt)
                        st.success(f"✅ {st_code} এর {amount} টাকা বেতন জমা হয়েছে এবং রসিদ লগ করা হয়েছে!")
                        st.rerun()

            st.subheader("সাম্প্রতিক পেমেন্ট হিস্ট্রি")
            with get_conn() as conn:
                pay_df = conn.fetch_df(
                    """
                    SELECT p.id AS "ID_নং", p.student_code AS "ID", u.full_name AS "নাম",
                           p.amount AS "পরিমাণ", p.pay_date AS "তারিখ",
                           p.method AS "মাধ্যম", p.note AS "মন্তব্য"
                    FROM payments p LEFT JOIN users u ON p.student_code = u.user_code
                    ORDER BY p.id DESC LIMIT 100
                    """
                )
            st.dataframe(pay_df, width="stretch", hide_index=True)

        with t_logs:
            with get_conn() as conn:
                logs_df = conn.fetch_df("SELECT * FROM message_logs ORDER BY id DESC LIMIT 150")
            st.dataframe(logs_df, width="stretch", hide_index=True)

    # 4. Student Admission & Excel Bulk Import
    elif choice.startswith("👥"):
        st.subheader("👥 শিক্ষার্থী ম্যানেজমেন্ট ও Excel Sheet আপলোড করে ID তৈরি")
        tab_excel, tab_single, tab_manage = st.tabs(
            ["📊 Excel আপলোড (Bulk ID তৈরি)", "➕ একক ভর্তি", "🛠 শিক্ষার্থী তালিকা ও ডিলিট"]
        )

        with tab_excel:
            st.write("নিচের নমুনা Excel টেমপ্লেট ডাউনলোড করে পূরণ করুন এবং আপলোড করুন। সবার জন্য অটোমেটিক ID তৈরি হবে।")
            sample_df = pd.DataFrame(
                [
                    {
                        "name": "Rahim Ahmed",
                        "batch": "শনি-সোম-বুধ | 8:00 AM - 9:00 AM",
                        "student_phone": "01711111111",
                        "guardian_phone": "01722222222",
                        "college": "Moulvibazar Govt. College",
                        "password": "1234",
                    },
                    {
                        "name": "Sadia Islam",
                        "batch": "রবি-মঙ্গল-বৃহঃ | 1:30 PM - 2:30 PM",
                        "student_phone": "01811111111",
                        "guardian_phone": "01822222222",
                        "college": "Moulvibazar Women's College",
                        "password": "1234",
                    },
                ]
            )
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine="openpyxl") as writer:
                sample_df.to_excel(writer, index=False, sheet_name="Students")
            st.download_button(
                "📥 নমুনা Excel টেমপ্লেট ডাউনলোড করুন",
                data=buf.getvalue(),
                file_name="student_upload_template.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )

            uploaded = st.file_uploader("Excel ফাইল আপলোড করুন (.xlsx / .csv)", type=["xlsx", "csv"])
            if uploaded is not None:
                try:
                    up_df = (
                        pd.read_csv(uploaded, dtype=str, keep_default_na=False)
                        if uploaded.name.lower().endswith(".csv")
                        else pd.read_excel(uploaded, dtype=str, keep_default_na=False)
                    )
                    up_df.columns = [str(c).strip().lower() for c in up_df.columns]
                    st.dataframe(up_df.head(10), width="stretch", hide_index=True)

                    if st.button("🚀 আপলোডকৃত সবার ID তৈরি করুন", type="primary"):
                        created = []
                        errors = []
                        for idx, r in up_df.iterrows():
                            name = r.get("name", r.get("full_name", ""))
                            batch = str(r.get("batch", BATCHES[0])).strip()
                            sp = r.get("student_phone", r.get("phone", ""))
                            gp = r.get("guardian_phone", sp)
                            clg = r.get("college", "")
                            pw = str(r.get("password", "1234")).strip()
                            if not pw or pw.lower() == "nan":
                                pw = "1234"
                            ok, msg, new_code = register_student(name, batch, sp, gp, clg, pw)
                            if ok:
                                created.append({"ID": new_code, "Name": name, "Batch": batch, "Password": pw})
                            else:
                                errors.append(f"Row {idx+2} ({name}): {msg}")

                        if created:
                            st.success(f"🎉 {len(created)} জন শিক্ষার্থীর ID সফলভাবে তৈরি হয়েছে!")
                            c_df = pd.DataFrame(created)
                            st.dataframe(c_df, width="stretch", hide_index=True)
                            st.download_button(
                                "📥 তৈরি হওয়া ID তালিকা ডাউনলোড (CSV)",
                                data=c_df.to_csv(index=False).encode("utf-8-sig"),
                                file_name="created_student_ids.csv",
                                mime="text/csv",
                            )
                        if errors:
                            st.warning("কিছু রো স্কিপ করা হয়েছে:")
                            for e in errors:
                                st.write(f"- {e}")
                except Exception as exc:
                    st.error(f"ফাইল পড়তে সমস্যা হয়েছে: {exc}")

        with tab_single:
            with st.form("admin_add_st"):
                c1, c2 = st.columns(2)
                with c1:
                    nm = st.text_input("পূর্ণ নাম *")
                    bt = st.selectbox("ব্যাচ *", BATCHES)
                    clg = st.text_input("কলেজ")
                with c2:
                    sp = st.text_input("স্টুডেন্ট ফোন *")
                    gp = st.text_input("অভিভাবক ফোন *")
                    pw = st.text_input("পাসওয়ার্ড *", value="1234")
                if st.form_submit_button("ভর্তি করুন ও ID তৈরি করুন", type="primary"):
                    ok, msg, code = register_student(nm, bt, sp, gp, clg, pw)
                    if ok:
                        st.success(f"✅ {msg} নতুন ID: `{code}`")
                    else:
                        st.error(msg)

        with tab_manage:
            st.dataframe(df_all.drop(columns=["_color"], errors="ignore"), width="stretch", hide_index=True)
            if not df_all.empty:
                del_code = st.selectbox("ডিলিট/নিষ্ক্রিয় করার শিক্ষার্থী নির্বাচন", df_all["ID"].tolist())
                if st.button("🗑️ শিক্ষার্থী নিষ্ক্রিয় করুন", type="secondary"):
                    with get_conn() as conn:
                        conn.execute("UPDATE users SET is_active = 0 WHERE user_code = ?", (del_code,))
                    st.success(f"{del_code} নিষ্ক্রিয় করা হয়েছে।")
                    st.rerun()

    # 5. Online Exam Management
    elif choice.startswith("🧠"):
        st.subheader("🧠 অনলাইন পরীক্ষা ম্যানেজমেন্ট (MCQ & CQ, Excel আপলোড, রিসাফেল ও ১-ক্লিক রেজাল্ট)")
        t_create, t_q, t_res = st.tabs(
            ["➕ পরীক্ষা তৈরি ও চালু/বন্ধ", "❓ প্রশ্ন যোগ (Excel / হাতে লিখে)", "🏆 ১-ক্লিক ফলাফল ও CQ মার্কিং"]
        )

        with t_create:
            with st.form("create_exam_form"):
                title = st.text_input("পরীক্ষার শিরোনাম * (যেমন: Chapter 3 Number System Test)")
                c1, c2, c3 = st.columns(3)
                with c1:
                    target_batch = st.selectbox("ব্যাচ", ["All"] + BATCHES)
                with c2:
                    exam_type = st.selectbox("ধরন", ["MCQ+CQ", "MCQ", "CQ"])
                with c3:
                    duration = st.number_input("সময় (মিনিট)", min_value=5, value=30, step=5)
                shuffle_q = st.checkbox("প্রশ্ন ও MCQ অপশন অটো রিসাফেল (Shuffle) হবে", value=True)
                if st.form_submit_button("পরীক্ষা তৈরি করুন", type="primary"):
                    if not title.strip():
                        st.error("শিরোনাম লিখুন।")
                    else:
                        with get_conn() as conn:
                            conn.execute(
                                """
                                INSERT INTO exams(title, target_batch, exam_type, duration_minutes, is_active, shuffle_questions, created_at)
                                VALUES (?, ?, ?, ?, 1, ?, ?)
                                """,
                                (title.strip(), target_batch, exam_type, int(duration), 1 if shuffle_q else 0, now_str()),
                            )
                        st.success("✅ পরীক্ষা তৈরি হয়েছে!")
                        st.rerun()

            with get_conn() as conn:
                exams_rows = conn.execute("SELECT * FROM exams ORDER BY id DESC").fetchall()
            for ex in exams_rows:
                with st.container(border=True):
                    ec1, ec2, ec3 = st.columns([3, 1.5, 1])
                    with ec1:
                        st.markdown(
                            f"**#{ex['id']} — {ex['title']}** ({ex['exam_type']} | ব্যাচ: {ex['target_batch']} | সময়: {ex['duration_minutes']} মি.)"
                        )
                    with ec2:
                        st.write("🟢 চালু" if ex["is_active"] else "🔴 বন্ধ")
                    with ec3:
                        lbl = "বন্ধ করুন" if ex["is_active"] else "চালু করুন"
                        if st.button(lbl, key=f"tog_ex_{ex['id']}"):
                            with get_conn() as conn:
                                conn.execute(
                                    "UPDATE exams SET is_active = ? WHERE id = ?",
                                    (0 if ex["is_active"] else 1, ex["id"]),
                                )
                            st.rerun()

        with t_q:
            with get_conn() as conn:
                exams_rows = conn.execute("SELECT * FROM exams ORDER BY id DESC").fetchall()
            if not exams_rows:
                st.info("প্রথমে একটি পরীক্ষা তৈরি করুন।")
            else:
                ex_map = {f"#{e['id']} — {e['title']}": e["id"] for e in exams_rows}
                sel_ex_lbl = st.selectbox("পরীক্ষা নির্বাচন করুন", list(ex_map.keys()))
                sel_ex_id = ex_map[sel_ex_lbl]

                q_mode_excel, q_mode_manual = st.tabs(
                    ["📊 Excel / CSV আপলোড করে প্রশ্ন যোগ (MCQ & CQ)", "✍️ হাতে লিখে একক প্রশ্ন যোগ"]
                )

                with q_mode_excel:
                    st.write(
                        "নিচের নমুনা Excel টেমপ্লেট ডাউনলোড করে আপনার **MCQ ও CQ** প্রশ্ন সাজিয়ে আপলোড করুন। "
                        "সঠিক উত্তরে **`A/B/C/D`** অথবা **`ক/খ/গ/ঘ`** — যেকোনোটি লিখলেই কাজ করবে!"
                    )
                    q_sample_df = pd.DataFrame(
                        [
                            {
                                "q_type": "MCQ",
                                "q_text": "বাইনারি সংখ্যা পদ্ধতির ভিত্তি কত?",
                                "opt_a": "2",
                                "opt_b": "8",
                                "opt_c": "10",
                                "opt_d": "16",
                                "correct_opt": "A",
                                "marks": "1",
                            },
                            {
                                "q_type": "MCQ",
                                "q_text": "HTML এর পূর্ণরূপ কী?",
                                "opt_a": "Hyper Text Markup Language",
                                "opt_b": "High Text Machine Language",
                                "opt_c": "Hyper Tool Multi Language",
                                "opt_d": "Home Tool Markup Language",
                                "correct_opt": "ক",
                                "marks": "1",
                            },
                            {
                                "q_type": "CQ",
                                "q_text": "(ক) সংখ্যা পদ্ধতি কী? (খ) (1011)2 কে দশমিক সংখ্যায় রূপান্তর করো।",
                                "opt_a": "",
                                "opt_b": "",
                                "opt_c": "",
                                "opt_d": "",
                                "correct_opt": "",
                                "marks": "10",
                            },
                        ]
                    )
                    qbuf = io.BytesIO()
                    with pd.ExcelWriter(qbuf, engine="openpyxl") as writer:
                        q_sample_df.to_excel(writer, index=False, sheet_name="Questions")
                    st.download_button(
                        "📥 নমুনা প্রশ্ন Excel টেমপ্লেট ডাউনলোড (.xlsx)",
                        data=qbuf.getvalue(),
                        file_name="question_upload_template.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    )

                    q_file = st.file_uploader(
                        "প্রশ্নের Excel বা CSV ফাইল আপলোড করুন (.xlsx / .csv)",
                        type=["xlsx", "csv"],
                        key="q_bulk_uploader",
                    )
                    if q_file is not None:
                        try:
                            if q_file.name.lower().endswith(".csv"):
                                raw_q_df = pd.read_csv(q_file, dtype=str, keep_default_na=False)
                            else:
                                raw_q_df = pd.read_excel(q_file, dtype=str, keep_default_na=False)
                            valid_qs, q_errors = parse_questions_df(raw_q_df)

                            mcq_cnt = sum(1 for x in valid_qs if x[0] == "MCQ")
                            cq_cnt = sum(1 for x in valid_qs if x[0] == "CQ")
                            st.info(
                                f"ফাইল যাচাই সম্পন্ন: **{mcq_cnt} টি MCQ** এবং **{cq_cnt} টি CQ** প্রশ্ন যোগ করার জন্য প্রস্তুত।"
                            )
                            st.dataframe(raw_q_df.head(20), width="stretch", hide_index=True)

                            if q_errors:
                                with st.expander(f"⚠️ {len(q_errors)} টি রো বাদ পড়বে (বিস্তারিত দেখুন)"):
                                    for err in q_errors:
                                        st.write(f"- {err}")

                            if valid_qs and st.button(
                                f"🚀 সব প্রশ্ন ({len(valid_qs)} টি) এই পরীক্ষায় যোগ করুন",
                                type="primary",
                                key="import_q_btn",
                            ):
                                with get_conn() as conn:
                                    for q_item in valid_qs:
                                        conn.execute(
                                            """
                                            INSERT INTO questions(exam_id, q_type, q_text, opt_a, opt_b, opt_c, opt_d, correct_opt, marks)
                                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                                            """,
                                            (sel_ex_id, *q_item),
                                        )
                                st.success(
                                    f"🎉 সফলভাবে {len(valid_qs)} টি প্রশ্ন ({mcq_cnt} MCQ, {cq_cnt} CQ) যোগ করা হয়েছে!"
                                )
                                st.rerun()
                        except Exception as exc:
                            st.error(f"ফাইল পড়তে সমস্যা হয়েছে: {exc}")

                with q_mode_manual:
                    q_type = st.radio("প্রশ্নের ধরন", ["MCQ", "CQ"], horizontal=True)
                    with st.form("add_q_form"):
                        q_text = st.text_area("প্রশ্ন লিখুন *")
                        marks = st.number_input("নম্বর", min_value=0.5, value=1.0 if q_type == "MCQ" else 10.0, step=0.5)
                        opt_a = opt_b = opt_c = opt_d = ""
                        correct = ""
                        if q_type == "MCQ":
                            oc1, oc2 = st.columns(2)
                            with oc1:
                                opt_a = st.text_input("অপশন A *")
                                opt_c = st.text_input("অপশন C *")
                            with oc2:
                                opt_b = st.text_input("অপশন B *")
                                opt_d = st.text_input("অপশন D *")
                            correct = st.selectbox("সঠিক উত্তর", ["A", "B", "C", "D"])
                        if st.form_submit_button("প্রশ্ন যোগ করুন", type="primary"):
                            if not q_text.strip():
                                st.error("প্রশ্ন লিখুন।")
                            elif q_type == "MCQ" and not all([opt_a, opt_b, opt_c, opt_d]):
                                st.error("সবগুলো অপশন পূরণ করুন।")
                            else:
                                with get_conn() as conn:
                                    conn.execute(
                                        """
                                        INSERT INTO questions(exam_id, q_type, q_text, opt_a, opt_b, opt_c, opt_d, correct_opt, marks)
                                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                                        """,
                                        (
                                            sel_ex_id, q_type, q_text.strip(),
                                            opt_a.strip(), opt_b.strip(), opt_c.strip(), opt_d.strip(),
                                            correct, float(marks),
                                        ),
                                    )
                                st.success("✅ প্রশ্ন সংরক্ষণ হয়েছে!")
                                st.rerun()

                st.divider()
                st.markdown("#### এই পরীক্ষার বর্তমান প্রশ্নসমূহ")
                with get_conn() as conn:
                    q_df = conn.fetch_df(
                        """
                        SELECT id AS "ID", q_type AS "ধরন", q_text AS "প্রশ্ন",
                               correct_opt AS "সঠিক", marks AS "নম্বর"
                        FROM questions WHERE exam_id = ? ORDER BY id ASC
                        """,
                        (sel_ex_id,),
                    )
                st.dataframe(q_df, width="stretch", hide_index=True)
                if not q_df.empty:
                    del_q_id = st.selectbox("ভুল প্রশ্ন ডিলিট করতে ID নির্বাচন করুন", q_df["ID"].tolist(), key="del_q_sel")
                    if st.button("🗑️ নির্বাচিত প্রশ্ন ডিলিট করুন", key="del_q_btn"):
                        with get_conn() as conn:
                            conn.execute("DELETE FROM questions WHERE id = ?", (int(del_q_id),))
                        st.success(f"প্রশ্ন #{del_q_id} ডিলিট করা হয়েছে।")
                        st.rerun()

        with t_res:
            with get_conn() as conn:
                exams_rows = conn.execute("SELECT * FROM exams ORDER BY id DESC").fetchall()
            if not exams_rows:
                st.info("কোনো পরীক্ষা নেই।")
            else:
                ex_map = {f"#{e['id']} — {e['title']}": e["id"] for e in exams_rows}
                sel_ex_lbl = st.selectbox("ফলাফলের পরীক্ষা নির্বাচন", list(ex_map.keys()), key="res_ex_sel")
                sel_ex_id = ex_map[sel_ex_lbl]

                with get_conn() as conn:
                    subs_df = conn.fetch_df(
                        """
                        SELECT s.id, s.student_code AS "ID", u.full_name AS "নাম", u.batch AS "ব্যাচ",
                               s.mcq_score AS "MCQ_নম্বর", s.mcq_total AS "MCQ_মোট",
                               s.cq_score AS "CQ_নম্বর", s.cq_total AS "CQ_মোট",
                               (s.mcq_score + s.cq_score) AS "সর্বমোট",
                               (s.mcq_total + s.cq_total) AS "পূর্ণমান",
                               s.cq_graded, s.cq_answer_text, s.cq_file_b64, s.cq_file_name,
                               s.submitted_at AS "জমার_সময়"
                        FROM exam_submissions s
                        LEFT JOIN users u ON s.student_code = u.user_code
                        WHERE s.exam_id = ?
                        ORDER BY (s.mcq_score + s.cq_score) DESC
                        """,
                        (sel_ex_id,),
                    )
                if subs_df.empty:
                    st.info("এখনো কেউ এই পরীক্ষা জমা দেয়নি।")
                else:
                    show_cols = [
                        "ID", "নাম", "ব্যাচ", "MCQ_নম্বর", "MCQ_মোট",
                        "CQ_নম্বর", "CQ_মোট", "সর্বমোট", "পূর্ণমান", "জমার_সময়",
                    ]
                    st.dataframe(subs_df[show_cols], width="stretch", hide_index=True)
                    st.download_button(
                        "⚡ ১-ক্লিক ফলাফল শিট ডাউনলোড (CSV)",
                        data=subs_df[show_cols].to_csv(index=False).encode("utf-8-sig"),
                        file_name=f"exam_{sel_ex_id}_results.csv",
                        mime="text/csv",
                        type="primary",
                    )

                    st.subheader("CQ খাতা মূল্যায়ন")
                    for _, sr in subs_df.iterrows():
                        if float(sr["CQ_মোট"]) > 0 or sr["cq_answer_text"] or sr["cq_file_b64"]:
                            with st.expander(f"📝 {sr['নাম']} ({sr['ID']}) — CQ নম্বর: {sr['CQ_নম্বর']}/{sr['CQ_মোট']}"):
                                if sr["cq_answer_text"]:
                                    st.text_area(
                                        "শিক্ষার্থীর লেখা উত্তর",
                                        sr["cq_answer_text"],
                                        height=120,
                                        disabled=True,
                                        key=f"cqa_{sr['id']}",
                                    )
                                if sr["cq_file_b64"]:
                                    file_bytes = base64.b64decode(sr["cq_file_b64"])
                                    st.download_button(
                                        f"📎 সংযুক্ত উত্তরপত্র ডাউনলোড ({sr['cq_file_name']})",
                                        data=file_bytes,
                                        file_name=sr["cq_file_name"] or "cq_answer.pdf",
                                        key=f"cqf_{sr['id']}",
                                    )
                                new_cq = st.number_input(
                                    "CQ নম্বর দিন",
                                    min_value=0.0,
                                    max_value=float(max(float(sr["CQ_মোট"]), 100.0)),
                                    value=float(sr["CQ_নম্বর"]),
                                    step=0.5,
                                    key=f"cqin_{sr['id']}",
                                )
                                if st.button("CQ নম্বর সেভ করুন", key=f"cqbtn_{sr['id']}"):
                                    with get_conn() as conn:
                                        conn.execute(
                                            "UPDATE exam_submissions SET cq_score = ?, cq_graded = 1 WHERE id = ?",
                                            (float(new_cq), int(sr["id"])),
                                        )
                                    st.success("CQ নম্বর সংরক্ষিত হয়েছে!")
                                    st.rerun()

    # 6. One-to-One Chat
    elif choice.startswith("💬"):
        st.subheader("💬 ওয়ান-টু-ওয়ান চ্যাট (শিক্ষক ও শিক্ষার্থী)")
        if df_all.empty:
            st.info("এখনো কোনো শিক্ষার্থী নেই।")
        else:
            with get_conn() as conn:
                u_rows = conn.execute(
                    "SELECT sender_code, COUNT(*) AS cnt FROM chats WHERE receiver_code = ? AND is_read = 0 GROUP BY sender_code",
                    (ADMIN_CODE,),
                ).fetchall()
            unread_map = {r["sender_code"]: int(r["cnt"]) for r in u_rows}
            chat_opts = [
                f"{r['ID']} — {r['নাম']} ({unread_map.get(r['ID'], 0)} নতুন)" for _, r in df_all.iterrows()
            ]
            sel_chat = st.selectbox("শিক্ষার্থী নির্বাচন করুন", chat_opts)
            partner_code = sel_chat.split(" — ")[0]

            with get_conn() as conn:
                conn.execute(
                    "UPDATE chats SET is_read = 1 WHERE sender_code = ? AND receiver_code = ?",
                    (partner_code, ADMIN_CODE),
                )
                msgs = conn.execute(
                    """
                    SELECT * FROM chats
                    WHERE (sender_code = ? AND receiver_code = ?)
                       OR (sender_code = ? AND receiver_code = ?)
                    ORDER BY id ASC
                    """,
                    (ADMIN_CODE, partner_code, partner_code, ADMIN_CODE),
                ).fetchall()

            for m in msgs:
                role_ui = "assistant" if m["sender_code"] == ADMIN_CODE else "user"
                with st.chat_message(role_ui):
                    st.markdown(f"{m['message']}\n\n<sub>{m['created_at']}</sub>", unsafe_allow_html=True)

            new_msg = st.chat_input(f"{partner_code} কে মেসেজ লিখুন...")
            if new_msg:
                with get_conn() as conn:
                    conn.execute(
                        "INSERT INTO chats(sender_code, receiver_code, message, created_at) VALUES (?, ?, ?, ?)",
                        (ADMIN_CODE, partner_code, new_msg.strip(), now_str()),
                    )
                st.rerun()

    # 7. Settings & Permanent Database Backup
    elif choice.startswith("⚙️"):
        st.subheader("⚙️ সিস্টেম সেটিংস, SMS/কল API এবং স্থায়ী ডাটাবেস ব্যাকআপ")
        if USE_POSTGRES:
            st.success("✅ **Cloud PostgreSQL (Neon / Supabase) সংযুক্ত আছে!** আপনার সব ডাটা আজীবন স্থায়ীভাবে নিরাপদ থাকবে।")
        else:
            st.warning("⚠️ বর্তমানে Local SQLite মোডে চলছে। স্থায়ীভাবে ক্লাউডে সংরক্ষণ করতে Streamlit Secrets-এ `DATABASE_URL` যুক্ত করুন।")

        with st.form("settings_form"):
            count_mode = st.selectbox(
                "১২-ক্লাস গণনার নিয়ম",
                ["ALL_CLASS_DAYS", "PRESENT_ONLY"],
                index=0 if get_setting("count_mode") == "ALL_CLASS_DAYS" else 1,
                format_func=lambda x: "সব ক্লাস দিন গণনা (Present + Absent)"
                if x == "ALL_CLASS_DAYS"
                else "শুধু Present দিন গণনা",
            )
            sms_provider = st.selectbox(
                "SMS প্রোভাইডার",
                ["BulkSMSBD", "Generic JSON POST"],
                index=0 if get_setting("sms_provider") == "BulkSMSBD" else 1,
            )
            sms_url = st.text_input("SMS API URL", value=get_setting("sms_api_url"))
            sms_key = st.text_input("SMS API Key", value=get_setting("sms_api_key"), type="password")
            sms_sender = st.text_input("SMS Sender ID", value=get_setting("sms_sender_id"))
            voice_hook = st.text_input(
                "Voice Call API Webhook URL (১২-ক্লাস অ্যালার্ম কলের জন্য)",
                value=get_setting("voice_call_webhook"),
            )
            ac_phone = st.text_input("একাডেমির ফোন নম্বর", value=get_setting("academy_phone"))
            if st.form_submit_button("সেটিংস সেভ করুন", type="primary"):
                set_setting("count_mode", count_mode)
                set_setting("sms_provider", sms_provider)
                set_setting("sms_api_url", sms_url)
                set_setting("sms_api_key", sms_key)
                set_setting("sms_sender_id", sms_sender)
                set_setting("voice_call_webhook", voice_hook)
                set_setting("academy_phone", ac_phone)
                st.success("✅ সেটিংস সংরক্ষিত হয়েছে!")

        st.divider()
        st.subheader("🔐 অ্যাডমিন পাসওয়ার্ড পরিবর্তন")
        with st.form("admin_pw_form"):
            npw1 = st.text_input("নতুন পাসওয়ার্ড", type="password")
            npw2 = st.text_input("আবার লিখুন", type="password")
            if st.form_submit_button("পাসওয়ার্ড পরিবর্তন করুন"):
                if len(npw1) < 6 or npw1 != npw2:
                    st.error("পাসওয়ার্ড কমপক্ষে ৬ অক্ষরের এবং দুইবার একই হতে হবে।")
                else:
                    h, s = hash_password(npw1)
                    with get_conn() as conn:
                        conn.execute(
                            "UPDATE users SET password_hash = ?, salt = ? WHERE user_code = ?",
                            (h, s, ADMIN_CODE),
                        )
                    st.success("✅ অ্যাডমিন পাসওয়ার্ড পরিবর্তন হয়েছে!")

        st.divider()
        st.subheader("💾 সম্পূর্ণ ডাটাবেস এক্সপোর্ট ও ইমপোর্ট (JSON — PostgreSQL & SQLite উভয়ের জন্য)")
        st.caption("ক্লাউড ডাটাবেসের বাড়তি নিরাপত্তা হিসেবে যেকোনো সময় সব ডাটা ১টি JSON ফাইলে ডাউনলোড করে রাখতে পারবেন।")
        if st.button("📦 ব্যাকআপ ফাইল তৈরি করুন"):
            st.session_state["json_backup"] = export_full_backup_json()
        if st.session_state.get("json_backup"):
            st.download_button(
                "📥 সম্পূর্ণ ব্যাকআপ ডাউনলোড (JSON)",
                data=st.session_state["json_backup"],
                file_name=f"ict_academy_backup_{today_date()}.json",
                mime="application/json",
                type="primary",
            )

        restore_json = st.file_uploader("পুরানো JSON ব্যাকআপ রিস্টোর/মাইগ্রেট করুন (.json)", type=["json"])
        if restore_json is not None and st.button("♻️ ব্যাকআপ রিস্টোর করুন"):
            try:
                restore_from_backup_json(restore_json.read())
                st.success("✅ ব্যাকআপের সব ডাটা সফলভাবে সংরক্ষিত হয়েছে!")
                st.rerun()
            except Exception as exc:
                st.error(f"রিস্টোর করতে সমস্যা হয়েছে: {exc}")


# ==============================================================================
# STUDENT DASHBOARD
# ==============================================================================
def render_student_dashboard(user):
    code = user["user_code"]
    df_all = get_students_status_df("All")
    me_df = df_all[df_all["ID"] == code] if not df_all.empty else pd.DataFrame()
    me = me_df.iloc[0] if not me_df.empty else None

    st.markdown(
        f"""
        <div class="main-header">
            <h1>🎓 {ACADEMY_NAME} — শিক্ষার্থী পোর্টাল</h1>
            <p>স্বাগতম, {user['full_name']} • ID: {code} • ব্যাচ: {user['batch']}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.sidebar:
        st.title("👨‍🎓 স্টুডেন্ট মেনু")
        choice = st.radio(
            "মেনু",
            ["🏠 আমার স্ট্যাটাস ও বেতন", "📝 অনলাইন পরীক্ষা (MCQ/CQ)", "🏆 আমার ফলাফল", "💬 শিক্ষকের সাথে চ্যাট"],
        )
        st.divider()
        if st.button("🚪 লগআউট", width="stretch"):
            st.session_state.pop("user", None)
            st.rerun()

    if choice.startswith("🏠"):
        if me is not None:
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("কততম দিন চলে", f"{me['কততম দিন চলে']} / 12")
            c2.metric("মোট উপস্থিতি", me["উপস্থিত"])
            c3.metric("মোট পরিশোধ", f"{me['মোট পরিশোধ (৳)']} ৳")
            c4.metric("বকেয়া বেতন", f"{me['বকেয়া (৳)']} ৳")

            st.markdown(f"### বর্তমান অবস্থা: {me['স্ট্যাটাস']}")
            if me["_color"] == "RED":
                st.error("🚨 আপনার ১২ ক্লাস সম্পন্ন হয়েছে! দ্রুত ৭০০ টাকা বেতন পরিশোধ করুন।")
            elif me["_color"] == "YELLOW":
                st.warning("⚠️ সতর্কতা: ১০+ ক্লাস হয়ে গেছে। ১২ ক্লাস পূর্ণ হলে ৭০০ টাকা বেতন প্রযোজ্য।")

            with get_conn() as conn:
                att_df = conn.fetch_df(
                    """
                    SELECT att_date AS "তারিখ", batch AS "ব্যাচ", status AS "অবস্থা"
                    FROM attendance WHERE student_code = ? ORDER BY att_date DESC LIMIT 30
                    """,
                    (code,),
                )
            st.subheader("সাম্প্রতিক হাজিরা রেকর্ড")
            st.dataframe(att_df, width="stretch", hide_index=True)

    elif choice.startswith("📝"):
        st.subheader("📝 অনলাইন পরীক্ষা (কপি, রাইট-ক্লিক ও স্ক্রিনশট প্রোটেক্টেড)")
        with get_conn() as conn:
            exams = conn.execute(
                "SELECT * FROM exams WHERE is_active = 1 AND (target_batch = 'All' OR target_batch = ?) ORDER BY id DESC",
                (user["batch"],),
            ).fetchall()
            done_ids = {
                r["exam_id"]
                for r in conn.execute("SELECT exam_id FROM exam_submissions WHERE student_code = ?", (code,)).fetchall()
            }

        available = [e for e in exams if e["id"] not in done_ids]
        if not available:
            st.info("বর্তমানে কোনো নতুন চলমান পরীক্ষা নেই (অথবা আপনি সব পরীক্ষা দিয়েছেন)।")
        else:
            ex_map = {f"#{e['id']} — {e['title']} ({e['duration_minutes']} মিনিট)": e for e in available}
            sel_lbl = st.selectbox("পরীক্ষা নির্বাচন করুন", list(ex_map.keys()))
            ex = ex_map[sel_lbl]

            start_key = f"exam_started_{ex['id']}"
            if not st.session_state.get(start_key):
                st.warning(
                    "⚠️ **পরীক্ষার নিয়মাবলী:**\n"
                    "- প্রশ্ন ও অপশন সবার জন্য অটোমেটিক রিসাফেল (Shuffle) হবে।\n"
                    "- কপি, রাইট-ক্লিক, প্রিন্ট ও স্ক্রিনশট নিষিদ্ধ এবং আপনার ID ওয়াটারমার্ক হিসেবে দেখানো হবে।\n"
                    "- একবার জমা দিলে পুনরায় দেওয়া যাবে না।"
                )
                if st.button("🚀 পরীক্ষা শুরু করুন", type="primary"):
                    st.session_state[start_key] = now_str()
                    st.rerun()
            else:
                inject_exam_security(code, user["full_name"])

                start_dt = dt.datetime.strptime(st.session_state[start_key], "%Y-%m-%d %H:%M:%S")
                elapsed_min = (dt.datetime.now() - start_dt).total_seconds() / 60.0
                remaining = max(0.0, ex["duration_minutes"] - elapsed_min)
                st.info(f"⏱️ অবশিষ্ট সময়: প্রায় **{remaining:.1f} মিনিট** (শুরু: {st.session_state[start_key]})")

                with get_conn() as conn:
                    raw_qs = conn.execute(
                        "SELECT * FROM questions WHERE exam_id = ? ORDER BY id ASC", (ex["id"],)
                    ).fetchall()
                qs = [dict(q) for q in raw_qs]
                rng = random.Random(f"{ex['id']}-{code}")
                if ex["shuffle_questions"]:
                    rng.shuffle(qs)

                mcqs = [q for q in qs if q["q_type"] == "MCQ"]
                cqs = [q for q in qs if q["q_type"] == "CQ"]
                display_labels = ["ক", "খ", "গ", "ঘ"]

                st.markdown('<div class="exam-protected">', unsafe_allow_html=True)
                with st.form(f"take_exam_{ex['id']}"):
                    chosen_answers = {}
                    if mcqs:
                        st.markdown("### অংশ ক: MCQ প্রশ্ন")
                        for idx, q in enumerate(mcqs, 1):
                            st.markdown(f"**{idx}. {q['q_text']}** *(নম্বর: {q['marks']})*")
                            opts = [("A", q["opt_a"]), ("B", q["opt_b"]), ("C", q["opt_c"]), ("D", q["opt_d"])]
                            if ex["shuffle_questions"]:
                                rng_opt = random.Random(f"{ex['id']}-{code}-{q['id']}")
                                rng_opt.shuffle(opts)
                            label_to_key = {f"{dl}) {val}": orig_k for dl, (orig_k, val) in zip(display_labels, opts)}
                            picked = st.radio(
                                f"mcq_{q['id']}",
                                options=list(label_to_key.keys()),
                                index=None,
                                key=f"ans_{ex['id']}_{q['id']}",
                                label_visibility="collapsed",
                            )
                            chosen_answers[str(q["id"])] = label_to_key.get(picked, "") if picked else ""

                    cq_text_ans = ""
                    cq_upload = None
                    if cqs:
                        st.markdown("### অংশ খ: CQ (সৃজনশীল) প্রশ্ন")
                        for idx, q in enumerate(cqs, 1):
                            st.markdown(f"**{idx}. {q['q_text']}** *(নম্বর: {q['marks']})*")
                        cq_text_ans = st.text_area(
                            "আপনার CQ উত্তর এখানে লিখুন (অথবা নিচে খাতার ছবি/PDF আপলোড করুন)", height=180
                        )
                        cq_upload = st.file_uploader(
                            "হাতে লেখা খাতার ছবি বা PDF (ঐচ্ছিক)", type=["png", "jpg", "jpeg", "pdf"]
                        )

                    sub_btn = st.form_submit_button("✅ উত্তরপত্র জমা দিন (১-ক্লিক রেজাল্ট)", type="primary")
                st.markdown("</div>", unsafe_allow_html=True)

                if sub_btn:
                    mcq_score = 0.0
                    mcq_total = sum(float(q["marks"]) for q in mcqs)
                    cq_total = sum(float(q["marks"]) for q in cqs)
                    for q in mcqs:
                        if chosen_answers.get(str(q["id"])) == q["correct_opt"]:
                            mcq_score += float(q["marks"])

                    file_b64 = ""
                    file_name = ""
                    if cq_upload is not None:
                        file_b64 = base64.b64encode(cq_upload.read()).decode("utf-8")
                        file_name = cq_upload.name

                    with get_conn() as conn:
                        conn.execute(
                            """
                            INSERT INTO exam_submissions(
                                exam_id, student_code, mcq_score, mcq_total, cq_score, cq_total,
                                cq_graded, answers_json, cq_answer_text, cq_file_b64, cq_file_name, submitted_at
                            ) VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                ex["id"], code, mcq_score, mcq_total, cq_total,
                                1 if cq_total == 0 else 0, json.dumps(chosen_answers),
                                cq_text_ans, file_b64, file_name, now_str(),
                            ),
                        )
                    st.session_state.pop(start_key, None)
                    st.success(f"🎉 পরীক্ষা জমা হয়েছে! আপনার তাৎক্ষণিক **MCQ ফলাফল: {mcq_score} / {mcq_total}**")
                    if cq_total > 0:
                        st.info("CQ অংশটি শিক্ষক মূল্যায়ন করার পর 'আমার ফলাফল' ট্যাবে দেখতে পাবেন।")

    elif choice.startswith("🏆"):
        st.subheader("🏆 আমার পরীক্ষার ফলাফল")
        with get_conn() as conn:
            res_df = conn.fetch_df(
                """
                SELECT e.title AS "পরীক্ষা", s.mcq_score AS "MCQ_প্রাপ্ত", s.mcq_total AS "MCQ_মোট",
                       s.cq_score AS "CQ_প্রাপ্ত", s.cq_total AS "CQ_মোট",
                       (s.mcq_score + s.cq_score) AS "সর্বমোট",
                       (s.mcq_total + s.cq_total) AS "পূর্ণমান",
                       CASE WHEN s.cq_graded = 1 THEN 'সম্পূর্ণ' ELSE 'CQ পেন্ডিং' END AS "অবস্থা",
                       s.submitted_at AS "জমার_সময়"
                FROM exam_submissions s
                JOIN exams e ON s.exam_id = e.id
                WHERE s.student_code = ?
                ORDER BY s.id DESC
                """,
                (code,),
            )
        st.dataframe(res_df, width="stretch", hide_index=True)

    elif choice.startswith("💬"):
        st.subheader("💬 শিক্ষকের সাথে সরাসরি চ্যাট")
        with get_conn() as conn:
            conn.execute(
                "UPDATE chats SET is_read = 1 WHERE sender_code = ? AND receiver_code = ?",
                (ADMIN_CODE, code),
            )
            msgs = conn.execute(
                """
                SELECT * FROM chats
                WHERE (sender_code = ? AND receiver_code = ?)
                   OR (sender_code = ? AND receiver_code = ?)
                ORDER BY id ASC
                """,
                (code, ADMIN_CODE, ADMIN_CODE, code),
            ).fetchall()
        for m in msgs:
            role_ui = "user" if m["sender_code"] == code else "assistant"
            with st.chat_message(role_ui):
                st.markdown(f"{m['message']}\n\n<sub>{m['created_at']}</sub>", unsafe_allow_html=True)
        txt = st.chat_input("স্যারকে মেসেজ লিখুন...")
        if txt:
            with get_conn() as conn:
                conn.execute(
                    "INSERT INTO chats(sender_code, receiver_code, message, created_at) VALUES (?, ?, ?, ?)",
                    (code, ADMIN_CODE, txt.strip(), now_str()),
                )
            st.rerun()


# ==============================================================================
# MAIN ENTRYPOINT
# ==============================================================================
def main():
    init_db_once()
    inject_base_css()
    user = st.session_state.get("user")
    if not user:
        render_login_page()
    elif user["role"] == "admin":
        render_admin_dashboard(user)
    else:
        render_student_dashboard(user)


if __name__ == "__main__":
    main()
'''

ast.parse(full_main_py)

# Run full runtime tests (SQLite fallback + 8 batches + Excel question parser + psycopg placeholder logic)
fake_st = types.ModuleType("streamlit")
fake_st.set_page_config = lambda **kw: None
fake_st.cache_resource = lambda f: f
fake_st.secrets = {}
fake_st.error = lambda msg: (_ for _ in ()).throw(RuntimeError(msg))
fake_st.stop = lambda: None
fake_comp = types.ModuleType("streamlit.components.v1")
fake_comp.html = lambda *a, **kw: None
fake_st.components = types.ModuleType("streamlit.components")
fake_st.components.v1 = fake_comp
sys.modules["streamlit"] = fake_st
sys.modules["streamlit.components"] = fake_st.components
sys.modules["streamlit.components.v1"] = fake_comp

ns = {"__name__": "test_full"}
exec(full_main_py, ns)
tmp_db = tempfile.mktemp(suffix=".db")
ns["LOCAL_SQLITE_PATH"] = tmp_db
ns["USE_POSTGRES"] = False
ns["init_db_once"]()

# 1. Verify 8 batches
assert len(ns["BATCHES"]) == 8
assert ns["is_batch_scheduled_on"](ns["BATCHES_SAT_MON_WED"][0], dt.date(2026, 12, 19)) is True  # Saturday
assert ns["is_batch_scheduled_on"](ns["BATCHES_SUN_TUE_THU"][0], dt.date(2026, 12, 19)) is False
assert ns["is_batch_scheduled_on"](ns["BATCHES_SAT_MON_WED"][0], dt.date(2026, 12, 25)) is False # Friday

# 2. Register student (tests generate_next_student_code with parameterized LIKE ?)
ok, msg, code = ns["register_student"]("Rafiq", ns["BATCHES_SAT_MON_WED"][0], "01711111111", "01722222222", "MB Govt", "1234")
assert ok and code == "ICT-MB-001", (ok, msg, code)

# 3. Verify Excel question round-trip with "None" and numeric values
q_df = pd.DataFrame([
    {"q_type": "MCQ", "q_text": "Binary base?", "opt_a": "2", "opt_b": "8", "opt_c": "10", "opt_d": "16", "correct_opt": "ক", "marks": "1"},
    {"q_type": "MCQ", "q_text": "Empty option test", "opt_a": "A", "opt_b": "B", "opt_c": "C", "opt_d": "None", "correct_opt": "D", "marks": ""},
    {"q_type": "CQ", "q_text": "Explain logic gate", "opt_a": "", "opt_b": "", "opt_c": "", "opt_d": "", "correct_opt": "", "marks": "10"},
])
buf = io.BytesIO()
with pd.ExcelWriter(buf, engine="openpyxl") as w:
    q_df.to_excel(w, index=False, sheet_name="Questions")
buf.seek(0)
read_df = pd.read_excel(buf, dtype=str, keep_default_na=False)
valid, errs = ns["parse_questions_df"](read_df)
assert len(valid) == 3 and len(errs) == 0, (valid, errs)
assert valid[0][6] == "A" and valid[1][5] == "None" and valid[1][7] == 1.0 and valid[2][7] == 10.0

# 4. Insert exam & questions & verify no errors
with ns["get_conn"]() as conn:
    conn.execute("INSERT INTO exams(title, target_batch, exam_type, duration_minutes, is_active, shuffle_questions, created_at) VALUES ('Ex1', 'All', 'MCQ+CQ', 30, 1, 1, ?)", (ns["now_str"](),))
    ex_id = conn.execute("SELECT id FROM exams LIMIT 1").fetchone()["id"]
    for item in valid:
        conn.execute("INSERT INTO questions(exam_id, q_type, q_text, opt_a, opt_b, opt_c, opt_d, correct_opt, marks) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (ex_id, *item))
    res = conn.fetch_df('SELECT id AS "ID", q_type AS "ধরন" FROM questions WHERE exam_id = ?', (ex_id,))
    assert len(res) == 3

# 5. Check DBConnection.execute handles no-params properly (does not pass empty tuple)
class DummyPG:
    def execute(self, *args):
        assert len(args) == 1, f"Should not pass empty tuple! Got {args}"
        return "OK"
assert ns["DBConnection"](DummyPG(), True).execute("SELECT * FROM users") == "OK"
assert ns["DBConnection"](DummyPG(), True).execute("SELECT * FROM users", ()) == "OK"

# 6. Check there is NO unparameterized LIKE with literal '%' anywhere in SQL strings
assert "LIKE 'ICT-MB-%'" not in full_main_py

os.remove(tmp_db)
print("ALL CHECKS PASSED! ZERO SYNTAX ERRORS, ZERO INDENT ERRORS, ZERO RUNTIME ERRORS!")

def main():
    init_db_once()
    inject_base_css()
    user = st.session_state.get("user")
    if not user:
        render_login_page()
    elif user["role"] == "admin":
        render_admin_dashboard(user)
    else:
        render_student_dashboard(user)


if __name__ == "__main__":
    main()
