"""SQLite persistence layer for user-owned app data.

Role:
    Own the local SQLite connection, schema bootstrap, and legacy pantry import.

Related modules:
    api_server.py uses the pantry repository functions during the transition
    from JSON storage to authenticated, per-user records.
"""

from __future__ import annotations

import json
import os
import hashlib
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional


ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("MEAL_AGENT_DB", ROOT / "instance" / "meal_agent.db"))


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


@contextmanager
def connection_scope() -> Iterator[sqlite3.Connection]:
    connection = _connect()
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database() -> None:
    with connection_scope() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS auth_sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS login_throttles (
                identifier_hash TEXT PRIMARY KEY,
                failures INTEGER NOT NULL DEFAULT 0,
                window_started_at TEXT NOT NULL,
                locked_until TEXT
            );
            CREATE TABLE IF NOT EXISTS user_profiles (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                profile_json TEXT NOT NULL DEFAULT '{}',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pantry_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                quantity REAL NOT NULL DEFAULT 1,
                unit TEXT NOT NULL DEFAULT '份',
                category TEXT NOT NULL DEFAULT '其他',
                expiry_date TEXT,
                UNIQUE(user_id, name)
            );
            CREATE TABLE IF NOT EXISTS recipe_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                recipe_name TEXT NOT NULL,
                feedback_type TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS menu_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                menu_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_pantry_user ON pantry_items(user_id);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_pantry_owner_name ON pantry_items(COALESCE(user_id, 0), name);
            CREATE INDEX IF NOT EXISTS idx_feedback_user ON recipe_feedback(user_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_menu_history_user ON menu_history(user_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_login_throttles_window ON login_throttles(window_started_at);
            """
        )


def import_legacy_pantry(path: Path) -> int:
    """Idempotently import the existing pantry JSON as unclaimed local data."""
    if not path.exists():
        return 0
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0
    if not isinstance(payload, dict):
        return 0

    added = 0
    with connection_scope() as db:
        for name, value in payload.items():
            item = value if isinstance(value, dict) else {}
            normalized_name = str(item.get("name", name)).strip()
            if not normalized_name:
                continue
            cursor = db.execute(
                """INSERT OR IGNORE INTO pantry_items
                   (user_id, name, quantity, unit, category, expiry_date)
                   VALUES (NULL, ?, ?, ?, ?, ?)""",
                (
                    normalized_name,
                    float(item.get("quantity", 1) or 1),
                    str(item.get("unit", "份")),
                    str(item.get("category", "其他")),
                    item.get("expiry_date"),
                ),
            )
            added += cursor.rowcount
    return added


def list_pantry(user_id: Optional[int] = None) -> List[Dict[str, Any]]:
    with connection_scope() as db:
        rows = db.execute(
            "SELECT name, quantity, unit, category, expiry_date FROM pantry_items WHERE user_id IS ? ORDER BY name",
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def upsert_pantry_item(item: Dict[str, Any], user_id: Optional[int] = None) -> None:
    with connection_scope() as db:
        existing = db.execute(
            "SELECT id FROM pantry_items WHERE user_id IS ? AND name = ?",
            (user_id, item["name"]),
        ).fetchone()
        if existing:
            db.execute(
                """UPDATE pantry_items SET quantity=?, unit=?, category=?, expiry_date=? WHERE id=?""",
                (item["quantity"], item["unit"], item["category"], item.get("expiry_date"), existing["id"]),
            )
        else:
            db.execute(
                """INSERT INTO pantry_items (user_id,name,quantity,unit,category,expiry_date)
                   VALUES (?,?,?,?,?,?)""",
                (user_id, item["name"], item["quantity"], item["unit"], item["category"], item.get("expiry_date")),
            )


def delete_pantry_item(name: str, user_id: Optional[int] = None) -> None:
    with connection_scope() as db:
        db.execute("DELETE FROM pantry_items WHERE user_id IS ? AND name = ?", (user_id, name))


def consume_pantry_items(ingredients: List[str], user_id: Optional[int] = None) -> List[str]:
    consumed: List[str] = []
    with connection_scope() as db:
        rows = db.execute("SELECT * FROM pantry_items WHERE user_id IS ?", (user_id,)).fetchall()
        for ingredient in ingredients:
            target = str(ingredient).strip()
            match = next((row for row in rows if row["name"] == target or row["name"] in target or target in row["name"]), None)
            if not match:
                continue
            if match["quantity"] <= 1:
                db.execute("DELETE FROM pantry_items WHERE id = ?", (match["id"],))
            else:
                db.execute("UPDATE pantry_items SET quantity = quantity - 1 WHERE id = ?", (match["id"],))
            consumed.append(match["name"])
    return consumed


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_user(email: str, password_hash: str) -> Optional[Dict[str, Any]]:
    with connection_scope() as db:
        try:
            cursor = db.execute(
                "INSERT INTO users(email,password_hash,created_at) VALUES(?,?,?)",
                (email.strip().lower(), password_hash, utc_now()),
            )
        except sqlite3.IntegrityError:
            return None
        user_id = cursor.lastrowid
        db.execute("INSERT INTO user_profiles(user_id,profile_json,updated_at) VALUES(?,?,?)", (user_id, "{}", utc_now()))
        db.execute("UPDATE pantry_items SET user_id=? WHERE user_id IS NULL", (user_id,))
        return {"id": user_id, "email": email.strip().lower()}


def find_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    with connection_scope() as db:
        row = db.execute("SELECT id,email,password_hash FROM users WHERE email=? COLLATE NOCASE", (email.strip(),)).fetchone()
    return dict(row) if row else None


def update_password_and_revoke_sessions(user_id: int, password_hash: str) -> None:
    with connection_scope() as db:
        db.execute("UPDATE users SET password_hash=? WHERE id=?", (password_hash, user_id))
        db.execute("DELETE FROM auth_sessions WHERE user_id=?", (user_id,))


def issue_session(user_id: int, days: int = 14) -> str:
    token = secrets.token_urlsafe(48)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)
    expires_at = now.timestamp() + days * 86400
    expires_text = datetime.fromtimestamp(expires_at, timezone.utc).isoformat()
    with connection_scope() as db:
        db.execute("DELETE FROM auth_sessions WHERE expires_at <= ?", (now.isoformat(),))
        db.execute("INSERT INTO auth_sessions(token_hash,user_id,expires_at,created_at) VALUES(?,?,?,?)", (token_hash, user_id, expires_text, now.isoformat()))
    return token


def get_session_user(token: str) -> Optional[Dict[str, Any]]:
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with connection_scope() as db:
        row = db.execute(
            """SELECT users.id, users.email FROM auth_sessions
               JOIN users ON users.id=auth_sessions.user_id
               WHERE auth_sessions.token_hash=? AND auth_sessions.expires_at>?""",
            (token_hash, utc_now()),
        ).fetchone()
    return dict(row) if row else None


def revoke_session(token: str) -> None:
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with connection_scope() as db:
        db.execute("DELETE FROM auth_sessions WHERE token_hash=?", (token_hash,))


def login_is_locked(identifier_hash: str) -> bool:
    with connection_scope() as db:
        row = db.execute(
            "SELECT locked_until FROM login_throttles WHERE identifier_hash=?", (identifier_hash,)
        ).fetchone()
    return bool(row and row["locked_until"] and row["locked_until"] > utc_now())


def record_login_failure(identifier_hash: str, max_failures: int = 5, window_minutes: int = 15) -> None:
    now = datetime.now(timezone.utc)
    now_text = now.isoformat()
    cutoff = (now - timedelta(minutes=window_minutes)).isoformat()
    with connection_scope() as db:
        db.execute(
            "DELETE FROM login_throttles WHERE window_started_at<? "
            "AND (locked_until IS NULL OR locked_until<=?)",
            (cutoff, now_text),
        )
        row = db.execute(
            "SELECT failures,window_started_at FROM login_throttles WHERE identifier_hash=?",
            (identifier_hash,),
        ).fetchone()
        if row:
            started = datetime.fromisoformat(row["window_started_at"])
            if (now - started).total_seconds() < window_minutes * 60:
                failures = row["failures"] + 1
                locked_until = (now.timestamp() + window_minutes * 60)
                db.execute(
                    "UPDATE login_throttles SET failures=?,locked_until=? WHERE identifier_hash=?",
                    (failures, datetime.fromtimestamp(locked_until, timezone.utc).isoformat() if failures >= max_failures else None, identifier_hash),
                )
                return
        db.execute(
            "INSERT INTO login_throttles(identifier_hash,failures,window_started_at,locked_until) VALUES(?,?,?,NULL) "
            "ON CONFLICT(identifier_hash) DO UPDATE SET failures=1,window_started_at=excluded.window_started_at,locked_until=NULL",
            (identifier_hash, 1, now.isoformat()),
        )


def clear_login_failures(identifier_hash: str) -> None:
    with connection_scope() as db:
        db.execute("DELETE FROM login_throttles WHERE identifier_hash=?", (identifier_hash,))


def read_profile(user_id: int) -> Dict[str, Any]:
    with connection_scope() as db:
        row = db.execute("SELECT profile_json FROM user_profiles WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        return {}
    try:
        value = json.loads(row["profile_json"])
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        return {}


def save_profile(user_id: int, profile: Dict[str, Any]) -> None:
    with connection_scope() as db:
        db.execute(
            """INSERT INTO user_profiles(user_id,profile_json,updated_at) VALUES(?,?,?)
               ON CONFLICT(user_id) DO UPDATE SET profile_json=excluded.profile_json, updated_at=excluded.updated_at""",
            (user_id, json.dumps(profile, ensure_ascii=False), utc_now()),
        )


def add_recipe_feedback(user_id: int, recipe_name: str, feedback_type: str) -> None:
    with connection_scope() as db:
        db.execute(
            "INSERT INTO recipe_feedback(user_id,recipe_name,feedback_type,created_at) VALUES(?,?,?,?)",
            (user_id, recipe_name.strip(), feedback_type, utc_now()),
        )


def recipe_feedback_preferences(user_id: int) -> Dict[str, List[str]]:
    with connection_scope() as db:
        rows = db.execute(
            "SELECT recipe_name,feedback_type FROM recipe_feedback WHERE user_id=? ORDER BY id DESC",
            (user_id,),
        ).fetchall()
    latest = {}
    for row in rows:
        latest.setdefault(row["recipe_name"], row["feedback_type"])
    return {
        "favorites": [name for name, kind in latest.items() if kind == "like"],
        "avoid": [name for name, kind in latest.items() if kind in {"dislike", "expensive", "spicy", "trouble"}],
    }


def add_menu_history(user_id: int, title: str, menu: Dict[str, Any]) -> int:
    with connection_scope() as db:
        cursor = db.execute(
            "INSERT INTO menu_history(user_id,title,menu_json,created_at) VALUES(?,?,?,?)",
            (user_id, title, json.dumps(menu, ensure_ascii=False), utc_now()),
        )
        db.execute(
            "DELETE FROM menu_history WHERE user_id=? AND id NOT IN "
            "(SELECT id FROM menu_history WHERE user_id=? ORDER BY created_at DESC,id DESC LIMIT 100)",
            (user_id, user_id),
        )
        return int(cursor.lastrowid)


def list_menu_history(user_id: int, limit: int = 50) -> List[Dict[str, Any]]:
    with connection_scope() as db:
        rows = db.execute(
            "SELECT id,title,menu_json,created_at FROM menu_history WHERE user_id=? "
            "ORDER BY created_at DESC,id DESC LIMIT ?",
            (user_id, max(1, min(int(limit), 100))),
        ).fetchall()
    result = []
    for row in rows:
        try:
            menu = json.loads(row["menu_json"])
        except json.JSONDecodeError:
            menu = {}
        result.append({"id": row["id"], "title": row["title"], "menu": menu, "created_at": row["created_at"]})
    return result


def delete_user(user_id: int) -> None:
    with connection_scope() as db:
        db.execute("DELETE FROM users WHERE id=?", (user_id,))


def export_user_data(user_id: int) -> Dict[str, Any]:
    with connection_scope() as db:
        user = db.execute("SELECT id,email,created_at FROM users WHERE id=?", (user_id,)).fetchone()
        pantry = db.execute("SELECT name,quantity,unit,category,expiry_date FROM pantry_items WHERE user_id=?", (user_id,)).fetchall()
        feedback = db.execute("SELECT recipe_name,feedback_type,created_at FROM recipe_feedback WHERE user_id=?", (user_id,)).fetchall()
        history = db.execute("SELECT title,menu_json,created_at FROM menu_history WHERE user_id=?", (user_id,)).fetchall()
    return {
        "account": dict(user) if user else {},
        "profile": read_profile(user_id),
        "pantry": [dict(row) for row in pantry],
        "feedback": [dict(row) for row in feedback],
        "menu_history": [dict(row) for row in history],
    }
