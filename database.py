"""Database layer for GharDoc AI.

Uses SQLite by default (data/ghardoc.db, overridable via GHARDOC_DB_PATH) for local
development and single-node deployments, with a clean connection/repository boundary
so a persistent hosted PostgreSQL/Supabase backend can replace SQLite later without
changing application logic.

Note on Streamlit Community Cloud: local filesystem storage (including SQLite files
and uploaded photos) is ephemeral and may reset on app reboot or redeploy. For
permanent cloud persistence, connect an external hosted database and object storage.
"""
import json
import os
import sqlite3
import re
import secrets
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(ROOT, "data", "ghardoc.db")
DEFAULT_UPLOAD_DIR = os.path.join(ROOT, "data", "uploads")


def get_db_path(db_path=None):
    return db_path or os.environ.get("GHARDOC_DB_PATH") or DEFAULT_DB_PATH


def get_upload_dir(upload_dir=None):
    d = upload_dir or os.environ.get("GHARDOC_UPLOAD_DIR") or DEFAULT_UPLOAD_DIR
    os.makedirs(d, exist_ok=True)
    return d


@contextmanager
def connect(db_path=None):
    path = get_db_path(db_path)
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path=None):
    """Create all required tables if they do not exist."""
    with connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                full_name TEXT NOT NULL DEFAULT '',
                city TEXT NOT NULL DEFAULT 'Lahore',
                preferred_lang TEXT NOT NULL DEFAULT 'en',
                password_hash TEXT NOT NULL,
                password_salt TEXT NOT NULL,
                recovery_code_hash TEXT NOT NULL,
                recovery_code_salt TEXT NOT NULL,
                recovery_code_used INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS diagnoses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                report_id TEXT NOT NULL UNIQUE,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                city TEXT NOT NULL DEFAULT 'Lahore',
                lang TEXT NOT NULL DEFAULT 'en',
                photo_path TEXT,
                thumb_blob BLOB,
                issue_type TEXT NOT NULL,
                severity TEXT NOT NULL,
                confidence REAL NOT NULL DEFAULT 0.0,
                result_json TEXT NOT NULL,
                cost_json TEXT,
                product_calc_json TEXT,
                model_used TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_diagnoses_user ON diagnoses(user_id, id DESC);

            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                diagnosis_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                overall_rating INTEGER NOT NULL CHECK(overall_rating BETWEEN 1 AND 5),
                helpfulness_rating INTEGER NOT NULL CHECK(helpfulness_rating BETWEEN 1 AND 5),
                product_rating INTEGER NOT NULL CHECK(product_rating BETWEEN 1 AND 5),
                cost_rating INTEGER NOT NULL CHECK(cost_rating BETWEEN 1 AND 5),
                comments TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (diagnosis_id) REFERENCES diagnoses(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_feedback_user ON feedback(user_id, diagnosis_id);
            """
        )


def save_diagnosis(
    user_id,
    report_id,
    city,
    lang,
    photo_bytes,
    thumb_bytes,
    scan_dict,
    cost_dict=None,
    product_calc_dict=None,
    db_path=None,
    upload_dir=None,
):
    """Persist a diagnosis record and its uploaded photograph for a specific user."""
    init_db(db_path)
    photo_path = None
    if photo_bytes:
        udir = get_upload_dir(upload_dir)
        # Never let a report identifier become a filesystem path.
        fname = f"u{int(user_id)}_{secrets.token_hex(16)}.jpg"
        photo_path = os.path.abspath(os.path.join(udir, fname))
        fd = os.open(photo_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(photo_bytes)

    d = scan_dict.get("d", {})
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO diagnoses (
                report_id, user_id, created_at, city, lang, photo_path, thumb_blob,
                issue_type, severity, confidence, result_json, cost_json, product_calc_json, model_used
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                report_id,
                int(user_id),
                now,
                city or "Lahore",
                lang or "en",
                photo_path,
                sqlite3.Binary(thumb_bytes) if thumb_bytes else None,
                d.get("issue_type", "unclear"),
                scan_dict.get("level", "yellow"),
                float(d.get("confidence", 0.0)),
                json.dumps(scan_dict, ensure_ascii=False),
                json.dumps(cost_dict or {}, ensure_ascii=False),
                json.dumps(product_calc_dict or {}, ensure_ascii=False),
                scan_dict.get("model", ""),
            ),
        )
        return cur.lastrowid


def list_diagnoses(user_id, db_path=None):
    """Return ONLY the specified user's diagnosis history, newest first."""
    init_db(db_path)
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM diagnoses WHERE user_id = ? ORDER BY id DESC",
            (int(user_id),),
        ).fetchall()
    out = []
    for r in rows:
        out.append(
            {
                "id": r["id"],
                "report_id": r["report_id"],
                "user_id": r["user_id"],
                "created_at": r["created_at"],
                "city": r["city"],
                "lang": r["lang"],
                "photo_path": r["photo_path"],
                "thumb": bytes(r["thumb_blob"]) if r["thumb_blob"] else None,
                "issue_type": r["issue_type"],
                "severity": r["severity"],
                "confidence": r["confidence"],
                "scan": json.loads(r["result_json"]),
                "cost": json.loads(r["cost_json"]) if r["cost_json"] else {},
                "product_calc": json.loads(r["product_calc_json"]) if r["product_calc_json"] else {},
                "model_used": r["model_used"],
            }
        )
    return out


def get_diagnosis(diagnosis_id, user_id, db_path=None):
    """Fetch a single diagnosis ONLY if it belongs to user_id."""
    init_db(db_path)
    with connect(db_path) as conn:
        r = conn.execute(
            "SELECT * FROM diagnoses WHERE id = ? AND user_id = ?",
            (int(diagnosis_id), int(user_id)),
        ).fetchone()
    if not r:
        return None
    return {
        "id": r["id"],
        "report_id": r["report_id"],
        "user_id": r["user_id"],
        "created_at": r["created_at"],
        "city": r["city"],
        "lang": r["lang"],
        "photo_path": r["photo_path"],
        "thumb": bytes(r["thumb_blob"]) if r["thumb_blob"] else None,
        "issue_type": r["issue_type"],
        "severity": r["severity"],
        "confidence": r["confidence"],
        "scan": json.loads(r["result_json"]),
        "cost": json.loads(r["cost_json"]) if r["cost_json"] else {},
        "product_calc": json.loads(r["product_calc_json"]) if r["product_calc_json"] else {},
        "model_used": r["model_used"],
    }


def delete_user_history(user_id, db_path=None):
    """Delete ONLY the specified user's diagnosis history."""
    init_db(db_path)
    with connect(db_path) as conn:
        paths = conn.execute("SELECT photo_path FROM diagnoses WHERE user_id = ?", (int(user_id),)).fetchall()
        conn.execute("DELETE FROM diagnoses WHERE user_id = ?", (int(user_id),))
    for row in paths:
        if row["photo_path"]:
            try:
                Path(row["photo_path"]).unlink(missing_ok=True)
            except OSError:
                # Surface an actual deletion failure rather than claiming all bytes were erased.
                raise OSError("Saved report deleted, but its photograph could not be removed. Check folder permissions.")


def save_feedback(
    diagnosis_id,
    user_id,
    overall_rating,
    helpfulness_rating,
    product_rating,
    cost_rating,
    comments="",
    db_path=None,
):
    """Save feedback associated with a specific user and their own diagnosis."""
    init_db(db_path)
    with connect(db_path) as conn:
        owner = conn.execute(
            "SELECT user_id FROM diagnoses WHERE id = ?",
            (int(diagnosis_id),),
        ).fetchone()
        if not owner or owner["user_id"] != int(user_id):
            raise PermissionError("Cannot submit feedback for another user's diagnosis.")
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur = conn.execute(
            """
            INSERT INTO feedback (
                diagnosis_id, user_id, overall_rating, helpfulness_rating,
                product_rating, cost_rating, comments, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(diagnosis_id),
                int(user_id),
                int(overall_rating),
                int(helpfulness_rating),
                int(product_rating),
                int(cost_rating),
                (comments or "").strip()[:1000],
                now,
            ),
        )
        return cur.lastrowid


def get_feedback_for_diagnosis(diagnosis_id, user_id, db_path=None):
    """Return feedback submitted by user_id for diagnosis_id."""
    init_db(db_path)
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM feedback WHERE diagnosis_id = ? AND user_id = ? ORDER BY id DESC",
            (int(diagnosis_id), int(user_id)),
        ).fetchall()
    return [dict(r) for r in rows]
