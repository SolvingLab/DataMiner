"""Authentication service — register, login, JWT."""

import asyncio
import uuid
import bcrypt
import jwt
from datetime import datetime, timedelta, timezone

import asyncpg
from app.config import JWT_SECRET, JWT_ALGORITHM, JWT_EXPIRE_HOURS
from app.db import get_pool


_USERNAME_RE = __import__("re").compile(r"^[a-zA-Z0-9_\-]{2,32}$")


async def register(username: str, password: str) -> dict:
    username = username.strip()
    if not _USERNAME_RE.match(username):
        raise ValueError("Username must be 2-32 characters: letters, digits, - or _ only")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    password_hash = (await asyncio.to_thread(bcrypt.hashpw, password.encode(), bcrypt.gensalt())).decode()
    user_id = uuid.uuid4().hex[:16]
    now = datetime.now(timezone.utc).isoformat()
    pool = get_pool()
    # first user becomes admin
    count = await pool.fetchval("SELECT COUNT(*) FROM users")
    role = "admin" if count == 0 else "user"
    try:
        await pool.execute(
            "INSERT INTO users (id, username, password_hash, created_at, role) VALUES ($1, $2, $3, $4, $5)",
            user_id, username, password_hash, now, role,
        )
    except asyncpg.UniqueViolationError:
        raise ValueError("Username already exists")
    return {"token": _make_token(user_id, username, role), "username": username}


async def login(username: str, password: str) -> dict:
    pool = get_pool()
    row = await pool.fetchrow("SELECT * FROM users WHERE username = $1", username)
    if not row or not await asyncio.to_thread(bcrypt.checkpw, password.encode(), row["password_hash"].encode()):
        raise ValueError("Invalid username or password")
    if row["status"] == "disabled":
        raise ValueError("Account is disabled")
    role = row["role"]
    return {"token": _make_token(row["id"], row["username"], role), "username": row["username"]}


def verify_token(token: str) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        raise ValueError("Invalid token")


def _make_token(user_id: str, username: str, role: str = "user") -> str:
    payload = {
        "sub": user_id,
        "username": username,
        "role": role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRE_HOURS),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
