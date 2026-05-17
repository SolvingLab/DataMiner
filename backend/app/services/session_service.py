"""Session management and PostgreSQL persistence."""

from __future__ import annotations
import asyncio
import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from app.config import DATA_DIR
from app.db import get_pool


class SessionService:
    _initialized = False

    @classmethod
    async def init_db(cls):
        if cls._initialized:
            return
        pool = get_pool()

        await pool.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT DEFAULT 'user',
                status TEXT DEFAULT 'active',
                created_at TEXT NOT NULL
            )
        """)

        await pool.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                title TEXT DEFAULT 'New Chat',
                user_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        await pool.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id SERIAL PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                metadata TEXT DEFAULT '{}',
                created_at TEXT NOT NULL
            )
        """)

        await pool.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id)
        """)

        await pool.execute("""
            CREATE TABLE IF NOT EXISTS audit_logs (
                id SERIAL PRIMARY KEY,
                admin_id TEXT NOT NULL,
                action TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_id TEXT,
                detail TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
        """)

        await pool.execute("""
            CREATE TABLE IF NOT EXISTS usage_log (
                user_id TEXT NOT NULL,
                date DATE NOT NULL DEFAULT CURRENT_DATE,
                count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, date)
            )
        """)

        # migrations
        await pool.execute("ALTER TABLE sessions ADD COLUMN IF NOT EXISTS user_id TEXT")
        await pool.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS role TEXT DEFAULT 'user'")
        await pool.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS status TEXT DEFAULT 'active'")

        cls._initialized = True

    @staticmethod
    async def create_session(title: str = "New Chat", user_id: str | None = None) -> dict:
        session_id = uuid.uuid4().hex[:16]
        now = datetime.now(timezone.utc).isoformat()

        pool = get_pool()
        await pool.execute(
            "INSERT INTO sessions (id, title, user_id, created_at, updated_at) VALUES ($1, $2, $3, $4, $5)",
            session_id, title, user_id, now, now,
        )
        return {"id": session_id, "title": title, "created_at": now, "updated_at": now}

    @staticmethod
    async def get_session(session_id: str) -> dict | None:
        pool = get_pool()
        row = await pool.fetchrow("SELECT * FROM sessions WHERE id = $1", session_id)
        if row:
            return dict(row)
        return None

    @staticmethod
    async def update_session_title(session_id: str, title: str):
        now = datetime.now(timezone.utc).isoformat()
        pool = get_pool()
        await pool.execute(
            "UPDATE sessions SET title = $1, updated_at = $2 WHERE id = $3",
            title, now, session_id,
        )

    @staticmethod
    async def list_sessions(limit: int = 50, offset: int = 0, user_id: str | None = None) -> list[dict]:
        pool = get_pool()
        if user_id:
            rows = await pool.fetch(
                "SELECT * FROM sessions WHERE user_id = $1 ORDER BY updated_at DESC LIMIT $2 OFFSET $3",
                user_id, limit, offset,
            )
        else:
            rows = await pool.fetch(
                "SELECT * FROM sessions ORDER BY updated_at DESC LIMIT $1 OFFSET $2",
                limit, offset,
            )
        return [dict(row) for row in rows]

    @staticmethod
    async def delete_session(session_id: str):
        pool = get_pool()
        await pool.execute("DELETE FROM messages WHERE session_id = $1", session_id)
        await pool.execute("DELETE FROM sessions WHERE id = $1", session_id)

    @staticmethod
    async def add_message(session_id: str, role: str, content: str, metadata: dict | None = None) -> int:
        now = datetime.now(timezone.utc).isoformat()
        meta_str = json.dumps(metadata or {}, ensure_ascii=False)
        pool = get_pool()
        msg_id = await pool.fetchval(
            "INSERT INTO messages (session_id, role, content, metadata, created_at) VALUES ($1, $2, $3, $4, $5) RETURNING id",
            session_id, role, content, meta_str, now,
        )
        await pool.execute(
            "UPDATE sessions SET updated_at = $1 WHERE id = $2",
            now, session_id,
        )
        return msg_id

    @staticmethod
    async def list_all_users() -> list[dict]:
        pool = get_pool()
        rows = await pool.fetch("""
            SELECT u.id, u.username, u.role, u.status, u.created_at,
                   COUNT(DISTINCT s.id) AS session_count,
                   COUNT(m.id) AS message_count
            FROM users u
            LEFT JOIN sessions s ON s.user_id = u.id
            LEFT JOIN messages m ON m.session_id = s.id
            GROUP BY u.id, u.username, u.role, u.status, u.created_at
            ORDER BY u.created_at
        """)
        return [dict(r) for r in rows]

    @staticmethod
    async def delete_user(user_id: str):
        pool = get_pool()
        rows = await pool.fetch("SELECT id FROM sessions WHERE user_id = $1", user_id)
        session_ids = [r["id"] for r in rows]
        for sid in session_ids:
            await pool.execute("DELETE FROM messages WHERE session_id = $1", sid)
            await pool.execute("DELETE FROM sessions WHERE id = $1", sid)
        await pool.execute("DELETE FROM users WHERE id = $1", user_id)
        user_dir = DATA_DIR / user_id
        if user_dir.exists():
            await asyncio.to_thread(shutil.rmtree, user_dir)

    @staticmethod
    async def update_user_role(user_id: str, role: str):
        pool = get_pool()
        await pool.execute("UPDATE users SET role = $1 WHERE id = $2", role, user_id)

    @staticmethod
    async def reset_user_password(user_id: str, password_hash: str):
        pool = get_pool()
        await pool.execute("UPDATE users SET password_hash = $1 WHERE id = $2", password_hash, user_id)

    @staticmethod
    async def get_stats() -> dict:
        pool = get_pool()
        users = await pool.fetchval("SELECT COUNT(*) FROM users")
        sessions = await pool.fetchval("SELECT COUNT(*) FROM sessions")
        messages = await pool.fetchval("SELECT COUNT(*) FROM messages")
        total = await asyncio.to_thread(
            lambda: sum(f.stat().st_size for f in DATA_DIR.rglob("*") if f.is_file()) if DATA_DIR.exists() else 0
        )
        return {"users": users, "sessions": sessions, "messages": messages, "disk_bytes": total}

    @staticmethod
    async def list_all_sessions() -> list[dict]:
        pool = get_pool()
        rows = await pool.fetch(
            "SELECT s.*, u.username FROM sessions s LEFT JOIN users u ON s.user_id = u.id ORDER BY s.updated_at DESC"
        )
        return [dict(r) for r in rows]

    @staticmethod
    async def get_messages(session_id: str) -> list[dict]:
        pool = get_pool()
        rows = await pool.fetch(
            "SELECT * FROM messages WHERE session_id = $1 ORDER BY id ASC",
            session_id,
        )
        results = []
        for row in rows:
            d = dict(row)
            d["metadata"] = json.loads(d.get("metadata") or "{}")
            results.append(d)
        return results

    @staticmethod
    async def update_user_status(user_id: str, status: str):
        pool = get_pool()
        await pool.execute("UPDATE users SET status = $1 WHERE id = $2", status, user_id)

    @staticmethod
    async def add_audit_log(admin_id: str, action: str, target_type: str, target_id: str | None = None, detail: str = ""):
        now = datetime.now(timezone.utc).isoformat()
        pool = get_pool()
        await pool.execute(
            "INSERT INTO audit_logs (admin_id, action, target_type, target_id, detail, created_at) VALUES ($1, $2, $3, $4, $5, $6)",
            admin_id, action, target_type, target_id, detail, now,
        )

    @staticmethod
    async def list_audit_logs(limit: int = 100, offset: int = 0) -> list[dict]:
        pool = get_pool()
        rows = await pool.fetch("""
            SELECT a.*, u.username AS admin_username, t.username AS target_username
            FROM audit_logs a
            LEFT JOIN users u ON a.admin_id = u.id
            LEFT JOIN users t ON a.target_type = 'user' AND a.target_id = t.id
            ORDER BY a.created_at DESC LIMIT $1 OFFSET $2
        """, limit, offset)
        return [dict(r) for r in rows]
