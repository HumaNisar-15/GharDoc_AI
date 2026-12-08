"""Secure user authentication, profile management, and one-time recovery code handling.

- Uses PBKDF2-HMAC-SHA256 with per-user random salt (260,000 iterations).
- Never stores plaintext passwords or plaintext recovery codes.
- Generates a one-time recovery code during signup, returns it once for display,
  stores only its salted hash, and invalidates it after a single use.
"""
import hashlib
import hmac
import re
import secrets
from datetime import datetime

import database

PBKDF2_ITERATIONS = 260_000
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")


def _hash_secret(secret_text, salt_hex=None):
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", secret_text.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return dk.hex(), salt.hex()


def _verify_secret(secret_text, expected_hash_hex, salt_hex):
    actual_hash, _ = _hash_secret(secret_text, salt_hex)
    return hmac.compare_digest(actual_hash, expected_hash_hex)


def _generate_recovery_code():
    """Generate a human-readable one-time recovery code like GD-XXXX-XXXX-XXXX."""
    parts = [secrets.token_hex(2).upper() for _ in range(6)]
    return "GD-" + "-".join(parts)


def signup(username, email, password, full_name="", city="Lahore", preferred_lang="en", db_path=None):
    """Create a new user account. Returns (ok, result_dict_or_error_code)."""
    database.init_db(db_path)
    username = (username or "").strip()
    email = (email or "").strip().lower()
    full_name = (full_name or "").strip()
    city = (city or "Lahore").strip()

    if not USERNAME_RE.match(username):
        return False, "auth_err_username"
    if not EMAIL_RE.match(email):
        return False, "auth_err_email"
    if not password or len(password) < 8:
        return False, "auth_err_pw_short"

    pw_hash, pw_salt = _hash_secret(password)
    recovery_code = _generate_recovery_code()
    rc_hash, rc_salt = _hash_secret(recovery_code.upper())
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    try:
        with database.connect(db_path) as conn:
            cur = conn.execute(
                """
                INSERT INTO users (
                    username, email, full_name, city, preferred_lang,
                    password_hash, password_salt,
                    recovery_code_hash, recovery_code_salt, recovery_code_used,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    username,
                    email,
                    full_name or username,
                    city,
                    preferred_lang,
                    pw_hash,
                    pw_salt,
                    rc_hash,
                    rc_salt,
                    now,
                    now,
                ),
            )
            uid = cur.lastrowid
    except Exception as e:
        if "UNIQUE" in str(e).upper():
            return False, "auth_err_exists"
        raise

    return True, {
        "user": get_user_by_id(uid, db_path=db_path),
        "recovery_code": recovery_code,
    }


def login(identifier, password, db_path=None):
    """Authenticate by username or email. Returns (ok, user_dict_or_error_code)."""
    database.init_db(db_path)
    ident = (identifier or "").strip()
    if not ident or not password:
        return False, "auth_err_invalid"

    with database.connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username = ? COLLATE NOCASE OR email = ? COLLATE NOCASE",
            (ident, ident.lower()),
        ).fetchone()

    if not row:
        return False, "auth_err_invalid"
    if not _verify_secret(password, row["password_hash"], row["password_salt"]):
        return False, "auth_err_invalid"
    return True, _safe_user(row)


def _safe_user(row):
    return {
        "id": row["id"],
        "username": row["username"],
        "email": row["email"],
        "full_name": row["full_name"],
        "city": row["city"],
        "preferred_lang": row["preferred_lang"],
        "recovery_code_used": bool(row["recovery_code_used"]),
        "created_at": row["created_at"],
    }


def get_user_by_id(user_id, db_path=None):
    database.init_db(db_path)
    with database.connect(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
    return _safe_user(row) if row else None


def update_profile(user_id, full_name, city, preferred_lang=None, db_path=None):
    database.init_db(db_path)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with database.connect(db_path) as conn:
        if preferred_lang:
            conn.execute(
                "UPDATE users SET full_name = ?, city = ?, preferred_lang = ?, updated_at = ? WHERE id = ?",
                ((full_name or "").strip(), (city or "Lahore").strip(), preferred_lang, now, int(user_id)),
            )
        else:
            conn.execute(
                "UPDATE users SET full_name = ?, city = ?, updated_at = ? WHERE id = ?",
                ((full_name or "").strip(), (city or "Lahore").strip(), now, int(user_id)),
            )
    return get_user_by_id(user_id, db_path=db_path)


def change_password(user_id, current_password, new_password, db_path=None):
    database.init_db(db_path)
    if not new_password or len(new_password) < 8:
        return False, "auth_err_pw_short"
    with database.connect(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
        if not row or not _verify_secret(current_password, row["password_hash"], row["password_salt"]):
            return False, "auth_err_wrong_pw"
        pw_hash, pw_salt = _hash_secret(new_password)
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "UPDATE users SET password_hash = ?, password_salt = ?, updated_at = ? WHERE id = ?",
            (pw_hash, pw_salt, now, int(user_id)),
        )
    return True, "auth_pw_changed"


def recover_password(identifier, recovery_code, new_password, db_path=None):
    """Reset password using the one-time recovery code and invalidate it after use."""
    database.init_db(db_path)
    ident = (identifier or "").strip()
    code = (recovery_code or "").strip().upper()
    if not new_password or len(new_password) < 8:
        return False, "auth_err_pw_short"
    with database.connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM users WHERE username = ? COLLATE NOCASE OR email = ? COLLATE NOCASE",
            (ident, ident.lower()),
        ).fetchone()
        if not row:
            return False, "auth_err_recovery"
        if row["recovery_code_used"]:
            return False, "auth_err_recovery_used"
        if not _verify_secret(code, row["recovery_code_hash"], row["recovery_code_salt"]):
            return False, "auth_err_recovery"
        pw_hash, pw_salt = _hash_secret(new_password)
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            """
            UPDATE users
            SET password_hash = ?, password_salt = ?, recovery_code_used = 1, updated_at = ?
            WHERE id = ?
            """,
            (pw_hash, pw_salt, now, row["id"]),
        )
    return True, "auth_pw_recovered"
