"""Stores tickets and step logs. Postgres if DATABASE_URL is set, else SQLite."""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()
DSN = os.getenv("DATABASE_URL", "")


@contextmanager
def database():
    if DSN:
        import psycopg
        conn = psycopg.connect(DSN)
    else:
        conn = sqlite3.connect("tickets.db", timeout=10)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def query(sql: str, params: tuple = ()):
    with database() as conn:
        cursor = conn.execute(sql.replace("?", "%s") if DSN else sql, params)
        return cursor.fetchall() if cursor.description else []


def init_db():
    key = "SERIAL PRIMARY KEY" if DSN else "INTEGER PRIMARY KEY AUTOINCREMENT"
    query(f"CREATE TABLE IF NOT EXISTS tickets (n {key}, id TEXT NOT NULL, text TEXT NOT NULL)")
    query(f"""CREATE TABLE IF NOT EXISTS step_logs (
        n {key}, ticket_id TEXT NOT NULL, step TEXT NOT NULL,
        data TEXT NOT NULL, created_at TEXT NOT NULL)""")


def add_ticket(ticket_id: str, text: str):
    query("INSERT INTO tickets (id, text) VALUES (?, ?)", (ticket_id, text))


def list_tickets() -> list[dict]:
    rows = query("SELECT id, text FROM tickets ORDER BY n DESC LIMIT 20")
    return [{"id": i, "text": t} for i, t in rows]


def log_step(ticket_id: str, step: str, data: dict):
    query(
        "INSERT INTO step_logs (ticket_id, step, data, created_at) VALUES (?, ?, ?, ?)",
        (ticket_id, step, json.dumps(data), datetime.now(timezone.utc).isoformat()),
    )


def get_logs(ticket_id: str) -> list[dict]:
    rows = query(
        "SELECT step, data, created_at FROM step_logs WHERE ticket_id = ? ORDER BY n",
        (ticket_id,),
    )
    return [{"step": s, "data": json.loads(d), "at": t} for s, d, t in rows]
