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


def resolve_database_path(configured: Optional[str | Path] = None) -> Path:
    value = configured if configured is not None else os.getenv("MEAL_AGENT_DB")
    candidate = Path(value).expanduser() if value else ROOT / "instance" / "meal_agent.db"
    return (candidate if candidate.is_absolute() else ROOT / candidate).resolve()


DB_PATH = resolve_database_path()


def _restrict_database_file_permissions() -> None:
    if os.name == "nt":
        return
    paths = (DB_PATH, Path(f"{DB_PATH}-wal"), Path(f"{DB_PATH}-shm"))
    for path in paths:
        try:
            path.chmod(0o600)
        except FileNotFoundError:
            pass


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    try:
        _restrict_database_file_permissions()
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        _restrict_database_file_permissions()
    except Exception:
        connection.close()
        raise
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
            CREATE TABLE IF NOT EXISTS recipe_servings (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                recipe_name TEXT NOT NULL,
                servings INTEGER NOT NULL CHECK(servings BETWEEN 1 AND 20),
                PRIMARY KEY(user_id, recipe_name)
            );
            CREATE TABLE IF NOT EXISTS agent_sessions (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                state_json TEXT NOT NULL,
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
            CREATE TABLE IF NOT EXISTS agent_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                run_type TEXT NOT NULL,
                trace_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS agent_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id INTEGER NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
                step_index INTEGER NOT NULL,
                node_name TEXT NOT NULL,
                status TEXT NOT NULL,
                duration_ms REAL NOT NULL DEFAULT 0,
                error_type TEXT,
                tool_name TEXT,
                args_summary_json TEXT,
                result_summary_json TEXT,
                input_tokens INTEGER,
                output_tokens INTEGER,
                total_tokens INTEGER,
                UNIQUE(run_id, step_index)
            );
            CREATE TABLE IF NOT EXISTS mcp_audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                tool_name TEXT NOT NULL,
                permission TEXT NOT NULL,
                outcome TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_pantry_user ON pantry_items(user_id);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_pantry_owner_name ON pantry_items(COALESCE(user_id, 0), name);
            CREATE INDEX IF NOT EXISTS idx_feedback_user ON recipe_feedback(user_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_menu_history_user ON menu_history(user_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_agent_runs_user ON agent_runs(user_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_agent_steps_run ON agent_steps(run_id, step_index);
            CREATE INDEX IF NOT EXISTS idx_mcp_audit_user ON mcp_audit_events(user_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_login_throttles_window ON login_throttles(window_started_at);
            """
        )
        existing_columns = {row[1] for row in db.execute("PRAGMA table_info(agent_steps)").fetchall()}
        for column, sql_type in (
            ("tool_name", "TEXT"), ("args_summary_json", "TEXT"), ("result_summary_json", "TEXT"),
            ("input_tokens", "INTEGER"), ("output_tokens", "INTEGER"), ("total_tokens", "INTEGER"),
        ):
            if column not in existing_columns:
                db.execute(f"ALTER TABLE agent_steps ADD COLUMN {column} {sql_type}")
        feedback_columns = {row[1] for row in db.execute("PRAGMA table_info(recipe_feedback)").fetchall()}
        for column, sql_type in (("history_id", "INTEGER"), ("day_index", "INTEGER"),
                                 ("meal_type", "TEXT"), ("part_type", "TEXT")):
            if column not in feedback_columns:
                db.execute(f"ALTER TABLE recipe_feedback ADD COLUMN {column} {sql_type}")
        db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_feedback_position
                      ON recipe_feedback(user_id,history_id,day_index,meal_type,part_type)
                      WHERE history_id IS NOT NULL AND feedback_type IN ('ate','skipped')""")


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


def consume_pantry_items(ingredients: List[Dict[str, Any]], user_id: Optional[int] = None) -> List[str]:
    """按用户确认的库存单位扣减；不使用模糊匹配或固定扣一。"""
    consumed: List[str] = []
    with connection_scope() as db:
        for ingredient in ingredients:
            target = str(ingredient.get("name", "")).strip()
            unit = str(ingredient.get("unit", "")).strip()
            try:
                amount = float(ingredient.get("quantity", 0))
            except (TypeError, ValueError):
                continue
            if not 0 < amount < float("inf"):
                continue
            match = db.execute("SELECT * FROM pantry_items WHERE user_id IS ? AND name = ? AND unit = ?",
                               (user_id, target, unit)).fetchone()
            if not match or amount > match["quantity"]:
                continue
            if amount == match["quantity"]:
                db.execute("DELETE FROM pantry_items WHERE id = ?", (match["id"],))
            else:
                db.execute("UPDATE pantry_items SET quantity = quantity - ? WHERE id = ?", (amount, match["id"]))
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


def list_recipe_servings(user_id: int) -> Dict[str, int]:
    with connection_scope() as db:
        rows = db.execute("SELECT recipe_name, servings FROM recipe_servings WHERE user_id=?", (user_id,)).fetchall()
    return {row["recipe_name"]: row["servings"] for row in rows}


def save_recipe_servings(user_id: int, name: str, servings: Optional[int]) -> None:
    with connection_scope() as db:
        if servings is None:
            db.execute("DELETE FROM recipe_servings WHERE user_id=? AND recipe_name=?", (user_id, name))
        else:
            db.execute("""INSERT INTO recipe_servings(user_id,recipe_name,servings) VALUES(?,?,?)
                       ON CONFLICT(user_id,recipe_name) DO UPDATE SET servings=excluded.servings""",
                       (user_id, name, servings))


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


def save_agent_session(user_id: int, prefs: Dict[str, Any], confirmed_fields: List[str]) -> None:
    """Persist minimal account-scoped preferences, never raw conversation text."""
    allowed_fields = {
        "people", "days", "budget", "avoid", "cuisine", "has_kitchen", "dish_count",
        "meat_count", "vegetable_count", "breakfast_style", "lunch_style", "dinner_style",
        "health_goal", "favorite_recipes", "recent_recipes", "feedback_avoid_recipes",
        "clear_inventory_mode", "today_status",
    }
    safe_prefs = {key: value for key, value in prefs.items() if key in allowed_fields}
    safe_state = {
        "prefs": safe_prefs,
        "confirmed_fields": sorted({field for field in confirmed_fields if field in allowed_fields}),
    }
    with connection_scope() as db:
        db.execute(
            "INSERT INTO agent_sessions(user_id,state_json,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET state_json=excluded.state_json,updated_at=excluded.updated_at",
            (int(user_id), json.dumps(safe_state, ensure_ascii=False), utc_now()),
        )


def load_agent_session(user_id: int) -> Dict[str, Any]:
    with connection_scope() as db:
        row = db.execute("SELECT state_json FROM agent_sessions WHERE user_id=?", (int(user_id),)).fetchone()
    if not row:
        return {}
    try:
        value = json.loads(row["state_json"])
    except (TypeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def add_recipe_feedback(user_id: int, recipe_name: str, feedback_type: str) -> None:
    with connection_scope() as db:
        db.execute(
            "INSERT INTO recipe_feedback(user_id,recipe_name,feedback_type,created_at) VALUES(?,?,?,?)",
            (user_id, recipe_name.strip(), feedback_type, utc_now()),
        )


def add_position_feedback(user_id: int, name: str, verdict: str, history_id: int,
                          day_index: int, meal_type: str, part_type: str) -> bool:
    """验证本人菜单的菜位，重复结算返回 False。"""
    if verdict not in {"ate", "skipped"}:
        raise ValueError("仅吃了或跳过可按菜位结算")
    with connection_scope() as db:
        row = db.execute("SELECT menu_json FROM menu_history WHERE id=? AND user_id=?",
                         (history_id, user_id)).fetchone()
        if row is None:
            raise ValueError("推荐记录不存在")
        try:
            days = json.loads(row["menu_json"])["menu"]
            day = next(d for d in days if d.get("day") == day_index)
            part = day["meals"][meal_type]["parts"][part_type]
            if not isinstance(part, dict) or part.get("name", "").strip() != name.strip():
                raise ValueError("菜位与菜名不匹配")
        except (KeyError, TypeError, StopIteration, AttributeError):
            raise ValueError("推荐菜位不存在") from None
        cursor = db.execute(
            """INSERT OR IGNORE INTO recipe_feedback
               (user_id,recipe_name,feedback_type,created_at,history_id,day_index,meal_type,part_type)
               VALUES(?,?,?,?,?,?,?,?)""",
            (user_id, name.strip(), verdict, utc_now(), history_id, day_index, meal_type, part_type),
        )
        return cursor.rowcount == 1


def recently_eaten_recipes(user_id: int, days: int = 7) -> List[str]:
    days = min(30, max(1, int(days)))
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with connection_scope() as db:
        rows = db.execute(
            "SELECT recipe_name FROM recipe_feedback WHERE user_id=? AND feedback_type='ate' "
            "AND created_at>=? ORDER BY id DESC",
            (user_id, cutoff),
        ).fetchall()
    return list(dict.fromkeys(row["recipe_name"] for row in rows if row["recipe_name"].strip()))


def menu_adoption_stats(user_id: Optional[int] = None, days: int = 30) -> Dict[str, Any]:
    """Aggregate menu-item recommendations matched one-to-one with ate/skipped feedback."""
    days = min(365, max(1, int(days)))
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    where = " WHERE user_id=? AND created_at>=?" if user_id is not None else " WHERE created_at>=?"
    params = (user_id, cutoff.isoformat()) if user_id is not None else (cutoff.isoformat(),)
    with connection_scope() as db:
        histories = db.execute(
            f"SELECT id,user_id,menu_json,created_at FROM menu_history{where}", params
        ).fetchall()
        feedback = db.execute(
            f"SELECT user_id,recipe_name,feedback_type,created_at,history_id,day_index,meal_type,part_type FROM recipe_feedback{where} "
            "AND feedback_type IN ('ate','skipped') ORDER BY created_at,id", params
        ).fetchall()

    recommendations = []
    for history in histories:
        try:
            artifact = json.loads(history["menu_json"])
            menu_days = artifact.get("menu", []) if isinstance(artifact, dict) else []
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(menu_days, list):
            continue
        for day in menu_days:
            meals = day.get("meals", {}) if isinstance(day, dict) else {}
            if not isinstance(meals, dict):
                continue
            for meal_type, mealset in meals.items():
                parts = mealset.get("parts", {}) if isinstance(mealset, dict) else {}
                if not isinstance(parts, dict):
                    continue
                for part_type, part in parts.items():
                    name = part.get("name") if isinstance(part, dict) else None
                    if isinstance(name, str) and name.strip():
                        recommendations.append({
                            "history_id": history["id"], "day_index": day.get("day"),
                            "meal_type": meal_type, "part_type": part_type,
                            "user_id": history["user_id"],
                            "name": name.strip(),
                            "created_at": history["created_at"],
                            "pending": True,
                        })
    recommendations.sort(key=lambda item: item["created_at"])
    adopted = 0
    skipped = 0
    for event in feedback:
        name = event["recipe_name"].strip()
        matches = [
            item for item in recommendations
            if item["pending"] and item["user_id"] == event["user_id"]
            and item["name"] == name and item["created_at"] <= event["created_at"]
            and (event["history_id"] is None or (
                item["history_id"] == event["history_id"] and item["day_index"] == event["day_index"]
                and item["meal_type"] == event["meal_type"] and item["part_type"] == event["part_type"]))
        ]
        if not matches:
            continue
        match = max(matches, key=lambda item: item["created_at"])
        match["pending"] = False
        if event["feedback_type"] == "ate":
            adopted += 1
        else:
            skipped += 1
    total = len(recommendations)
    return {
        "window_days": days,
        "recommendations": total,
        "adopted": adopted,
        "skipped": skipped,
        "adoption_rate_percent": round(adopted * 100 / total, 1) if total else None,
    }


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


def recipe_feedback_summary(user_id: int) -> Dict[str, Any]:
    with connection_scope() as db:
        counts = db.execute(
            "SELECT feedback_type,COUNT(*) AS count FROM recipe_feedback WHERE user_id=? GROUP BY feedback_type",
            (user_id,),
        ).fetchall()
        recent = db.execute(
            "SELECT recipe_name,feedback_type,created_at FROM recipe_feedback WHERE user_id=? ORDER BY id DESC LIMIT 10",
            (user_id,),
        ).fetchall()
    by_type = {row["feedback_type"]: row["count"] for row in counts}
    return {
        "total": sum(by_type.values()),
        "by_type": by_type,
        "recent": [dict(row) for row in recent],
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


def recent_menu_recipe_names(user_id: int, days: int = 30) -> List[str]:
    """Return distinct recipe names from this account's recent saved menus."""
    days = min(90, max(1, int(days)))
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with connection_scope() as db:
        rows = db.execute(
            "SELECT menu_json FROM menu_history WHERE user_id=? AND created_at>=? ORDER BY id DESC LIMIT 100",
            (int(user_id), cutoff),
        ).fetchall()
    names: List[str] = []
    for row in rows:
        try:
            artifact = json.loads(row["menu_json"])
        except (TypeError, json.JSONDecodeError):
            continue
        days_data = artifact.get("menu", []) if isinstance(artifact, dict) else []
        if not isinstance(days_data, list):
            continue
        for day in days_data:
            meals = day.get("meals", {}) if isinstance(day, dict) else {}
            if not isinstance(meals, dict):
                continue
            for meal_set in meals.values():
                parts = meal_set.get("parts", {}) if isinstance(meal_set, dict) else {}
                if not isinstance(parts, dict):
                    continue
                for part in parts.values():
                    name = part.get("name") if isinstance(part, dict) else None
                    if isinstance(name, str) and name.strip():
                        names.append(name.strip())
    return list(dict.fromkeys(names))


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


def add_agent_run(user_id: int, run_type: str, trace: List[Dict[str, Any]]) -> int:
    """Persist only allowlisted orchestration metadata, never prompts or artifacts."""
    safe_trace = []
    for step in trace[:100]:
        if not isinstance(step, dict):
            continue
        item = {
            "node": str(step.get("node", ""))[:80],
            "status": step.get("status") if step.get("status") in {"ok", "error"} else "unknown",
            "duration_ms": max(0.0, float(step.get("duration_ms", 0) or 0)),
        }
        error_type = step.get("error_type")
        if isinstance(error_type, str) and error_type.isidentifier():
            item["error_type"] = error_type[:80]
        if step.get("tool_name") in {
            "get_pantry", "get_expiring_items", "search_recipes", "get_recipe",
            "get_nutrition", "check_budget", "get_meal_history", "get_weather", "record_feedback",
        }:
            item["tool_name"] = step["tool_name"]
        for key, allowed in (("args_summary", {"keyword_chars", "name_chars", "limit", "field_count", "ingredient_count", "dish_name_chars"}),
                             ("result_summary", {"item_count", "found", "ingredient_count", "step_count", "status", "result_type"})):
            summary = step.get(key)
            if isinstance(summary, dict):
                clean = {}
                for name, value in summary.items():
                    if name not in allowed:
                        continue
                    if isinstance(value, bool) or isinstance(value, int) and value >= 0:
                        clean[name] = value
                    elif name == "status" and isinstance(value, str) and value in {"recorded", "denied", "unknown"}:
                        clean[name] = value
                    elif name == "result_type" and isinstance(value, str) and value in {"dict", "list", "str", "int", "float", "bool", "NoneType"}:
                        clean[name] = value
                if clean:
                    item[key] = clean
        for key in ("input_tokens", "output_tokens", "total_tokens"):
            value = step.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 1000000:
                item[key] = value
        safe_trace.append(item)
    now = utc_now()
    with connection_scope() as db:
        cursor = db.execute(
            "INSERT INTO agent_runs(user_id,run_type,trace_json,created_at) VALUES(?,?,?,?)",
            (user_id, run_type[:40], json.dumps(safe_trace, ensure_ascii=False), now),
        )
        run_id = int(cursor.lastrowid)
        db.executemany(
            "INSERT INTO agent_steps(run_id,step_index,node_name,status,duration_ms,error_type,tool_name,args_summary_json,result_summary_json,input_tokens,output_tokens,total_tokens) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                (run_id, index, item["node"], item["status"], item["duration_ms"], item.get("error_type"),
                 item.get("tool_name"), json.dumps(item["args_summary"]) if "args_summary" in item else None,
                 json.dumps(item["result_summary"]) if "result_summary" in item else None,
                 item.get("input_tokens"), item.get("output_tokens"), item.get("total_tokens"))
                for index, item in enumerate(safe_trace)
            ],
        )
        db.execute("DELETE FROM agent_runs WHERE user_id=? AND created_at < ?", (user_id, (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()))
        db.execute(
            "DELETE FROM agent_runs WHERE user_id=? AND id NOT IN "
            "(SELECT id FROM agent_runs WHERE user_id=? ORDER BY id DESC LIMIT 100)",
            (user_id, user_id),
        )
    return run_id


def list_agent_runs(user_id: int, limit: int = 50) -> List[Dict[str, Any]]:
    limit = min(100, max(1, int(limit)))
    with connection_scope() as db:
        rows = db.execute(
            "SELECT id,run_type,trace_json,created_at FROM agent_runs WHERE user_id=? "
            "ORDER BY id DESC LIMIT ?", (user_id, limit),
        ).fetchall()
        run_ids = [row["id"] for row in rows]
        step_rows = []
        if run_ids:
            placeholders = ",".join("?" for _ in run_ids)
            step_rows = db.execute(
                f"SELECT run_id,node_name,status,duration_ms,error_type,tool_name,args_summary_json,result_summary_json,input_tokens,output_tokens,total_tokens FROM agent_steps "
                f"WHERE run_id IN ({placeholders}) ORDER BY run_id,step_index", run_ids,
            ).fetchall()
    steps_by_run: Dict[int, List[Dict[str, Any]]] = {}
    for step in step_rows:
        item = {
            "node": step["node_name"], "status": step["status"],
            "duration_ms": step["duration_ms"],
        }
        if step["error_type"]:
            item["error_type"] = step["error_type"]
        if step["tool_name"]:
            item["tool_name"] = step["tool_name"]
        for column, key in (("args_summary_json", "args_summary"), ("result_summary_json", "result_summary")):
            if step[column]:
                item[key] = json.loads(step[column])
        for key in ("input_tokens", "output_tokens", "total_tokens"):
            if step[key] is not None:
                item[key] = step[key]
        steps_by_run.setdefault(step["run_id"], []).append(item)
    result = []
    for row in rows:
        trace = steps_by_run.get(row["id"])
        if trace is None:
            try:
                trace = json.loads(row["trace_json"])
            except json.JSONDecodeError:
                trace = []
        result.append({"id": row["id"], "run_type": row["run_type"],
                       "trace": trace, "created_at": row["created_at"]})
    return result


def get_agent_run(run_id: int) -> Optional[Dict[str, Any]]:
    with connection_scope() as db:
        row = db.execute(
            "SELECT id,run_type,trace_json,created_at FROM agent_runs WHERE id=?", (int(run_id),)
        ).fetchone()
        if row is None:
            return None
        steps = db.execute(
            "SELECT node_name,status,duration_ms,error_type,tool_name,args_summary_json,result_summary_json,input_tokens,output_tokens,total_tokens FROM agent_steps "
            "WHERE run_id=? ORDER BY step_index", (int(run_id),),
        ).fetchall()
    trace = []
    for step in steps:
        item = {
            "node": step["node_name"], "status": step["status"],
            "duration_ms": step["duration_ms"],
        }
        if step["error_type"]:
            item["error_type"] = step["error_type"]
        if step["tool_name"]:
            item["tool_name"] = step["tool_name"]
        for column, key in (("args_summary_json", "args_summary"), ("result_summary_json", "result_summary")):
            if step[column]:
                item[key] = json.loads(step[column])
        for key in ("input_tokens", "output_tokens", "total_tokens"):
            if step[key] is not None:
                item[key] = step[key]
        trace.append(item)
    if not trace:
        try:
            trace = json.loads(row["trace_json"])
        except json.JSONDecodeError:
            trace = []
    return {"id": row["id"], "run_type": row["run_type"],
            "trace": trace, "created_at": row["created_at"]}


def add_mcp_audit_event(user_id: Optional[int], tool_name: str, permission: str, outcome: str) -> None:
    initialize_database()
    now = datetime.now(timezone.utc)
    with connection_scope() as db:
        db.execute(
            "INSERT INTO mcp_audit_events(user_id,tool_name,permission,outcome,created_at) VALUES(?,?,?,?,?)",
            (user_id, tool_name[:80], permission[:40], outcome[:40], now.isoformat()),
        )
        db.execute("DELETE FROM mcp_audit_events WHERE created_at < ?", ((now - timedelta(days=30)).isoformat(),))
        db.execute(
            "DELETE FROM mcp_audit_events WHERE user_id IS ? AND id NOT IN "
            "(SELECT id FROM mcp_audit_events WHERE user_id IS ? ORDER BY id DESC LIMIT 1000)",
            (user_id, user_id),
        )


def list_mcp_audit_events(user_id: int, limit: int = 100) -> List[Dict[str, Any]]:
    limit = min(200, max(1, int(limit)))
    with connection_scope() as db:
        rows = db.execute(
            "SELECT tool_name,permission,outcome,created_at FROM mcp_audit_events "
            "WHERE user_id=? ORDER BY id DESC LIMIT ?", (user_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def delete_user(user_id: int) -> None:
    with connection_scope() as db:
        db.execute("DELETE FROM users WHERE id=?", (user_id,))


def export_user_data(user_id: int) -> Dict[str, Any]:
    with connection_scope() as db:
        user = db.execute("SELECT id,email,created_at FROM users WHERE id=?", (user_id,)).fetchone()
        pantry = db.execute("SELECT name,quantity,unit,category,expiry_date FROM pantry_items WHERE user_id=?", (user_id,)).fetchall()
        feedback = db.execute("SELECT recipe_name,feedback_type,created_at FROM recipe_feedback WHERE user_id=?", (user_id,)).fetchall()
        history = db.execute("SELECT title,menu_json,created_at FROM menu_history WHERE user_id=?", (user_id,)).fetchall()
        mcp_audit = db.execute(
            "SELECT tool_name,permission,outcome,created_at FROM mcp_audit_events WHERE user_id=?", (user_id,)
        ).fetchall()
    return {
        "account": dict(user) if user else {},
        "profile": read_profile(user_id),
        "agent_session": load_agent_session(user_id),
        "pantry": [dict(row) for row in pantry],
        "feedback": [dict(row) for row in feedback],
        "menu_history": [dict(row) for row in history],
        "mcp_audit": [dict(row) for row in mcp_audit],
        "agent_runs": list_agent_runs(user_id, limit=100),
    }
