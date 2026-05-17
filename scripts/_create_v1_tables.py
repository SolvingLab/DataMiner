"""Create DataMiner v1 tables in the new database."""
import os
from pathlib import Path

env_path = Path(__file__).resolve().parent.parent / "backend" / ".env"
if env_path.exists():
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

import psycopg2

DB_URL = os.environ.get("DATABASE_URL", "postgresql://dataminer:chudian123@localhost:5434/dataminer")
conn = psycopg2.connect(DB_URL)
cur = conn.cursor()

cur.execute("CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, role TEXT DEFAULT 'user', status TEXT DEFAULT 'active', created_at TEXT NOT NULL)")
cur.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, title TEXT DEFAULT 'New Chat', user_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
cur.execute("CREATE TABLE IF NOT EXISTS messages (id SERIAL PRIMARY KEY, session_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, metadata TEXT DEFAULT '{}', created_at TEXT NOT NULL)")
cur.execute("CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id)")
cur.execute("CREATE TABLE IF NOT EXISTS audit_logs (id SERIAL PRIMARY KEY, admin_id TEXT NOT NULL, action TEXT NOT NULL, target_type TEXT NOT NULL, target_id TEXT, detail TEXT DEFAULT '', created_at TEXT NOT NULL)")
cur.execute("CREATE TABLE IF NOT EXISTS usage_log (user_id TEXT NOT NULL, date DATE NOT NULL DEFAULT CURRENT_DATE, count INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (user_id, date))")
conn.commit()

cur.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")
tables = [r[0] for r in cur.fetchall()]
print(f"All tables ({len(tables)}): {', '.join(tables)}")
cur.close()
conn.close()
