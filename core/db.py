"""SQLite schema, migrations and small helpers for Arcadia."""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date

from .config import DB_PATH

SCHEMA_VERSION = 2

DEFAULT_SETTINGS: dict = {
    # appearance
    "theme": "light",              # light | dark
    "font": "Inter",
    # study timer
    "focus_min": 25,
    "short_break_min": 5,
    "long_break_min": 15,
    "sessions_before_long": 4,
    "auto_start_breaks": False,
    "auto_start_focus": False,
    "sound_enabled": True,
    "sound_name": "chime",        # chime | bell | digital | soft
    "sound_volume": 0.8,
    # reminders
    "reminder_lead_min": 10,
    "last_summary_week": "",
    # google calendar
    "gcal_auto_sync": True,
    # ai
    "ai_language": "Auto",        # Auto | English | Bahasa Indonesia | 中文
}


@contextmanager
def get_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _add_columns(conn: sqlite3.Connection, table: str, defs: list[tuple[str, str]]) -> None:
    existing = _columns(conn, table)
    for name, sql_type in defs:
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}")


def init_db() -> None:
    """Create tables and migrate databases created by the previous (Flet 0.28) version."""
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS Users (
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                email VARCHAR(255) UNIQUE NOT NULL,
                password_hash VARCHAR(255) NOT NULL,
                name VARCHAR(255) DEFAULT 'Student',
                school VARCHAR(255) DEFAULT 'Arcadia University',
                major VARCHAR(255) DEFAULT 'Computer Science',
                year VARCHAR(100) DEFAULT 'First year',
                daily_goal_min INT DEFAULT 90,
                done_today_min INT DEFAULT 0,
                sessions_this_week INT DEFAULT 0,
                focus_minutes_this_week INT DEFAULT 0,
                bio TEXT DEFAULT '',
                reminders BOOLEAN DEFAULT 1,
                weekly_summary BOOLEAN DEFAULT 1,
                member_since VARCHAR(100) DEFAULT 'October 2026',
                gcal_sync_token VARCHAR(255)
            )
            """
        )
        _add_columns(conn, "Users", [
            ("name", "VARCHAR(255) DEFAULT 'Student'"),
            ("school", "VARCHAR(255) DEFAULT 'Arcadia University'"),
            ("major", "VARCHAR(255) DEFAULT 'Computer Science'"),
            ("year", "VARCHAR(100) DEFAULT 'First year'"),
            ("daily_goal_min", "INT DEFAULT 90"),
            ("done_today_min", "INT DEFAULT 0"),
            ("sessions_this_week", "INT DEFAULT 0"),
            ("focus_minutes_this_week", "INT DEFAULT 0"),
            ("bio", "TEXT DEFAULT ''"),
            ("reminders", "BOOLEAN DEFAULT 1"),
            ("weekly_summary", "BOOLEAN DEFAULT 1"),
            ("member_since", "VARCHAR(100) DEFAULT 'October 2026'"),
            ("google_sub", "VARCHAR(255)"),
            ("picture", "TEXT"),
            ("auth_provider", "VARCHAR(50) DEFAULT 'password'"),
            ("settings_json", "TEXT"),
        ])
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON Users(google_sub)")

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS Chats (
                chat_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INT REFERENCES Users(user_id) ON DELETE CASCADE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS Messages (
                message_id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INT REFERENCES Chats(chat_id) ON DELETE CASCADE,
                sender VARCHAR(50) CHECK (sender IN ('User', 'AI')),
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS StudyMaterials (
                material_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INT REFERENCES Users(user_id) ON DELETE CASCADE,
                title VARCHAR(255) NOT NULL,
                summary_content TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS Decks (
                deck_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INT REFERENCES Users(user_id) ON DELETE CASCADE,
                deck_name VARCHAR(255) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS Flashcards (
                card_id INTEGER PRIMARY KEY AUTOINCREMENT,
                deck_id INT REFERENCES Decks(deck_id) ON DELETE CASCADE,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                is_multiple_choice BOOLEAN DEFAULT FALSE,
                next_review_date TIMESTAMP,
                repetition_interval INT DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS Tasks (
                task_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INT REFERENCES Users(user_id) ON DELETE CASCADE,
                task_name VARCHAR(255) NOT NULL,
                exam_date TIMESTAMP,
                scheduled_time TIMESTAMP,
                status VARCHAR(50) DEFAULT 'Pending' CHECK (status IN ('Pending', 'Completed')),
                gcal_event_id VARCHAR(255)
            )
            """
        )
        _add_columns(conn, "Tasks", [
            ("end_time", "REAL"),
            ("color", "VARCHAR(20) DEFAULT 'teal'"),
            ("source", "VARCHAR(20) DEFAULT 'arcadia'"),
            ("gcal_dirty", "INT DEFAULT 1"),
            ("notes", "TEXT DEFAULT ''"),
            ("all_day", "INT DEFAULT 0"),
            ("end_date", "TIMESTAMP"),
        ])
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS FocusSessions (
                session_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INT REFERENCES Users(user_id) ON DELETE CASCADE,
                minutes INT NOT NULL,
                label TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS GoogleTokens (
                user_id INTEGER PRIMARY KEY REFERENCES Users(user_id) ON DELETE CASCADE,
                email TEXT,
                access_token TEXT,
                refresh_token TEXT,
                expires_at REAL DEFAULT 0,
                scope TEXT DEFAULT ''
            )
            """
        )

        conn.execute("CREATE TABLE IF NOT EXISTS GcalDeletions (user_id INT, event_id TEXT)")

        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version < 2:
            # v1 stored "end|color" inside Tasks.gcal_event_id. Move it to real columns.
            rows = conn.execute("SELECT task_id, scheduled_time, gcal_event_id FROM Tasks").fetchall()
            for r in rows:
                meta = r["gcal_event_id"] or ""
                try:
                    start = float(r["scheduled_time"]) if r["scheduled_time"] is not None else 9.0
                except (TypeError, ValueError):
                    start = 9.0
                end, color = start + 1.0, "teal"
                if "|" in meta:
                    end_s, color = meta.split("|", 1)
                    try:
                        end = float(end_s)
                    except ValueError:
                        end = start + 1.0
                elif meta in ("teal", "purple", "orange", "gray"):
                    color = meta
                conn.execute(
                    "UPDATE Tasks SET end_time = ?, color = ?, gcal_event_id = NULL, source = 'arcadia', "
                    "gcal_dirty = 1 WHERE task_id = ?",
                    (end, color, r["task_id"]),
                )
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def read_settings(row: sqlite3.Row | None) -> dict:
    settings = dict(DEFAULT_SETTINGS)
    if row is not None and "settings_json" in row.keys() and row["settings_json"]:
        try:
            stored = json.loads(row["settings_json"])
            if isinstance(stored, dict):
                for k, v in stored.items():
                    if k in DEFAULT_SETTINGS:
                        settings[k] = v
        except (TypeError, ValueError):
            pass
    return settings
