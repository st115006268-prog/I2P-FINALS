"""FastAPI backend for Arcadia.

Run it with ``python backend_fastapi.py`` (http://127.0.0.1:8000, docs at /docs).
The Flet app talks to this server over HTTP when it is running; when it is not,
the app calls the same route functions directly, so the app also works alone.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from core import ai, google
from core.config import API_HOST, API_PORT, gemini_key, google_configured, save_env_value
from core.db import DEFAULT_SETTINGS, get_db, init_db, read_settings

init_db()

app = FastAPI(
    title="Arcadia API",
    description="Backend for the Arcadia study assistant (Flet 1.0 desktop app).",
    version="2.0.0",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

DEFAULT_CHAT_TITLE = "New study chat"
TASK_COLORS = ("teal", "purple", "orange", "gray", "blue")


# ============================================================================
# Schemas
# ============================================================================
class GoogleTokenIn(BaseModel):
    access_token: str
    refresh_token: Optional[str] = None
    expires_in: Optional[int] = 3600
    scope: Optional[str] = ""


class GoogleConnectIn(GoogleTokenIn):
    user_id: int


USERNAME_RE = re.compile(r"^[^\s]{3,64}$")


class SignupIn(BaseModel):
    name: str = ""
    email: str
    password: str


class LoginIn(BaseModel):
    email: str
    password: str


class UserIdIn(BaseModel):
    user_id: int


class UserResponse(BaseModel):
    user_id: int
    email: str
    profile: Dict[str, Any]
    settings: Dict[str, Any] = {}


class ProfileUpdate(BaseModel):
    name: Optional[str] = None
    school: Optional[str] = None
    major: Optional[str] = None
    year: Optional[str] = None
    daily_goal_min: Optional[int] = None
    bio: Optional[str] = None
    reminders: Optional[bool] = None
    weekly_summary: Optional[bool] = None


class SettingsUpdate(BaseModel):
    values: Dict[str, Any]


class GeminiKeyIn(BaseModel):
    key: str


class GoogleOAuthConfigIn(BaseModel):
    client_id: str
    client_secret: str


class ChatCreate(BaseModel):
    user_id: int = 1


class FileAttachment(BaseModel):
    filename: str
    mime_type: Optional[str] = None
    file_data_base64: Optional[str] = None
    file_path: Optional[str] = None


class AskQuestionRequest(BaseModel):
    user_id: int = 1
    chat_id: Optional[int] = None
    question: str = ""
    attachment: Optional[FileAttachment] = None


class DeckCreate(BaseModel):
    user_id: int = 1
    title: str
    subject: str = "General Study"
    accent: str = "#13766B"
    progress: float = 0.0
    last_card_idx: int = 0


class DeckUpdate(BaseModel):
    title: Optional[str] = None
    subject: Optional[str] = None
    accent: Optional[str] = None
    progress: Optional[float] = None
    last_card_idx: Optional[int] = None


class FlashcardCreate(BaseModel):
    question: str
    answer: str
    is_multiple_choice: bool = False
    repetition_interval: int = 0


class FlashcardUpdate(BaseModel):
    question: Optional[str] = None
    answer: Optional[str] = None
    is_multiple_choice: Optional[bool] = None
    repetition_interval: Optional[int] = None


class AIDeckRequest(BaseModel):
    user_id: int = 1
    source: str
    count: int = 10
    title: Optional[str] = None
    subject: Optional[str] = None
    deck_id: Optional[int] = None  # add to an existing deck instead of creating one


class TaskCreate(BaseModel):
    user_id: int = 1
    title: str
    day: str  # YYYY-MM-DD
    end_day: Optional[str] = None  # YYYY-MM-DD (inclusive; defaults to day)
    start: float = 9.0
    end: float = 10.0
    all_day: bool = False
    color: str = "teal"
    done: bool = False
    notes: str = ""


class TaskUpdate(BaseModel):
    title: Optional[str] = None
    day: Optional[str] = None
    end_day: Optional[str] = None
    start: Optional[float] = None
    end: Optional[float] = None
    all_day: Optional[bool] = None
    color: Optional[str] = None
    done: Optional[bool] = None
    notes: Optional[str] = None


class TimerLogRequest(BaseModel):
    user_id: int = 1
    minutes: int = Field(..., ge=1, le=600)
    label: str = ""


class StudyMaterialCreate(BaseModel):
    user_id: int = 1
    title: str
    summary_content: Optional[str] = None


# ============================================================================
# Helpers
# ============================================================================
def _now_local() -> datetime:
    return datetime.now()


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _focus_minutes_between(conn, user_id: int, start: date, end_exclusive: date) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(minutes), 0) FROM FocusSessions WHERE user_id = ? AND created_at >= ? AND created_at < ?",
        (user_id, start.isoformat(), end_exclusive.isoformat()),
    ).fetchone()
    return int(row[0] or 0)


def _sessions_between(conn, user_id: int, start: date, end_exclusive: date) -> int:
    row = conn.execute(
        "SELECT COUNT(*) FROM FocusSessions WHERE user_id = ? AND created_at >= ? AND created_at < ?",
        (user_id, start.isoformat(), end_exclusive.isoformat()),
    ).fetchone()
    return int(row[0] or 0)


def _profile(conn, row) -> Dict[str, Any]:
    today = date.today()
    monday = _monday(today)
    uid = row["user_id"]
    email = row["email"] or ""
    name = row["name"] or " ".join(w.capitalize() for w in email.split("@")[0].replace(".", " ").split()) or "Student"
    return {
        "name": name,
        "email": email,
        "school": row["school"] or "Arcadia University",
        "major": row["major"] or "Computer Science",
        "year": row["year"] or "First year",
        "daily_goal_min": int(row["daily_goal_min"] or 90),
        "done_today_min": _focus_minutes_between(conn, uid, today, today + timedelta(days=1)),
        "sessions_this_week": _sessions_between(conn, uid, monday, monday + timedelta(days=7)),
        "focus_minutes_this_week": _focus_minutes_between(conn, uid, monday, monday + timedelta(days=7)),
        "bio": row["bio"] if row["bio"] is not None else f"Hi! I'm {name}, studying with Arcadia.",
        "reminders": bool(row["reminders"]) if row["reminders"] is not None else True,
        "weekly_summary": bool(row["weekly_summary"]) if row["weekly_summary"] is not None else True,
        "member_since": row["member_since"] or date.today().strftime("%B %Y"),
        "picture": row["picture"] or "",
        "auth_provider": row["auth_provider"] or "password",
    }


def _user_response(conn, user_id: int) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM Users WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="User not found")
    return {
        "user_id": row["user_id"],
        "email": row["email"],
        "profile": _profile(conn, row),
        "settings": read_settings(row),
    }


def _seed_welcome_chat(conn, user_id: int, name: str) -> None:
    cur = conn.execute("INSERT INTO Chats (user_id) VALUES (?)", (user_id,))
    conn.execute(
        "INSERT INTO Messages (chat_id, sender, content) VALUES (?, 'AI', ?)",
        (
            cur.lastrowid,
            f"Welcome to Arcadia, {name}! I'm your AI study assistant. Ask me about your notes, "
            "build a study plan, or turn any answer into flashcards with one click.",
        ),
    )


def _encode_deck_name(title: str, subject: str, accent: str, progress: float, last_idx: int = 0) -> str:
    return f"{title}||{subject}||{accent}||{progress}||{last_idx}"


def _decode_deck_name(raw: str, card_count: int) -> Dict[str, Any]:
    parts = (raw or "").split("||")
    title = parts[0] if parts and parts[0] else "Untitled Deck"
    subject = parts[1] if len(parts) > 1 else "Study Deck"
    accent = parts[2] if len(parts) > 2 else "#13766B"
    try:
        progress = float(parts[3]) if len(parts) > 3 else 0.0
    except ValueError:
        progress = 0.0
    try:
        last_idx = int(parts[4]) if len(parts) > 4 else 0
    except ValueError:
        last_idx = 0
    if card_count > 0:
        last_idx = max(0, min(last_idx, card_count - 1))
        progress = max(0.0, min(1.0, progress))
    else:
        last_idx, progress = 0, 0.0
    word = "card" if card_count == 1 else "cards"
    return {
        "title": title,
        "subject": subject,
        "accent": accent,
        "progress": progress,
        "last_card_idx": last_idx,
        "subtitle": f"{card_count} {word} · {subject}",
        "card_count": card_count,
    }


def _task_dict(row) -> Dict[str, Any]:
    keys = row.keys()
    day = (row["exam_date"] or date.today().isoformat())[:10]
    raw_end_day = row["end_date"] if "end_date" in keys and row["end_date"] else day
    end_day = str(raw_end_day)[:10]
    if end_day < day:
        end_day = day
    all_day = bool(row["all_day"]) if "all_day" in keys and row["all_day"] is not None else False
    try:
        start = float(row["scheduled_time"]) if row["scheduled_time"] is not None else (0.0 if all_day else 9.0)
    except (TypeError, ValueError):
        start = 0.0 if all_day else 9.0
    if all_day:
        start, end = 0.0, 24.0
    else:
        end = row["end_time"] if row["end_time"] is not None else min(24.0, start + 1.0)
    color = row["color"] if row["color"] in TASK_COLORS else "teal"
    return {
        "id": row["task_id"],
        "user_id": row["user_id"],
        "title": row["task_name"],
        "day": day,
        "end_day": end_day,
        "start": float(start),
        "end": float(end),
        "all_day": all_day,
        "color": color,
        "done": row["status"] == "Completed",
        "notes": row["notes"] or "",
        "source": row["source"] or "arcadia",
        "gcal_event_id": row["gcal_event_id"],
        "synced": bool(row["gcal_event_id"]) and not bool(row["gcal_dirty"]),
    }


def _clamp_hours(start: float, end: float, all_day: bool = False, multi_day: bool = False) -> tuple[float, float]:
    if all_day:
        return 0.0, 24.0
    start = max(0.0, min(23.75, float(start)))
    if multi_day:
        end = max(0.25, min(24.0, float(end)))
    else:
        end = max(start + 0.25, min(24.0, float(end)))
    return round(start, 4), round(end, 4)


# ============================================================================
# General
# ============================================================================
@app.get("/")
def root():
    return {"app": "Arcadia", "backend": "FastAPI", "status": "online", "docs_url": "/docs"}


@app.get("/api/health")
def health_check():
    with get_db() as conn:
        conn.execute("SELECT 1").fetchone()
    return {"status": "healthy", "database": "connected", "gemini_key": bool(gemini_key()),
            "google_oauth": google_configured()}


@app.get("/api/config")
def public_config():
    return {"google_configured": google_configured(), "gemini_key_set": bool(gemini_key())}


@app.post("/api/settings/gemini-key")
def save_gemini_key(body: GeminiKeyIn):
    key = (body.key or "").strip()
    if len(key) < 10:
        raise HTTPException(status_code=400, detail="That does not look like a valid API key.")
    save_env_value("GEMINI_API_KEY", key)
    return {"saved": True}


@app.post("/api/settings/google-oauth")
def save_google_oauth(body: GoogleOAuthConfigIn):
    cid = (body.client_id or "").strip()
    csec = (body.client_secret or "").strip()
    if not cid or not csec or "your-client-id" in cid:
        raise HTTPException(status_code=400, detail="Please enter a valid Google OAuth Client ID and Client Secret.")
    save_env_value("GOOGLE_CLIENT_ID", cid)
    save_env_value("GOOGLE_CLIENT_SECRET", csec)
    return {"saved": True, "configured": google_configured()}


# ============================================================================
# Authentication (email + password) & profile
# ============================================================================
def _store_tokens(conn, user_id: int, email: str, tok: GoogleTokenIn) -> None:
    existing = conn.execute("SELECT * FROM GoogleTokens WHERE user_id = ?", (user_id,)).fetchone()
    scopes = set((tok.scope or "").split())
    refresh = tok.refresh_token
    if existing:
        scopes |= set((existing["scope"] or "").split())
        refresh = refresh or existing["refresh_token"]
    expires_at = time.time() + int(tok.expires_in or 3600)
    conn.execute(
        "INSERT INTO GoogleTokens (user_id, email, access_token, refresh_token, expires_at, scope) "
        "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET email=excluded.email, "
        "access_token=excluded.access_token, refresh_token=excluded.refresh_token, "
        "expires_at=excluded.expires_at, scope=excluded.scope",
        (user_id, email, tok.access_token, refresh, expires_at, " ".join(sorted(scopes))),
    )


def _hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 200_000).hex()
    return f"pbkdf2${salt}${digest}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt, digest = (stored or "").split("$")
        if scheme != "pbkdf2":
            return False
        test = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 200_000).hex()
        return hmac.compare_digest(test, digest)
    except ValueError:
        return False


@app.post("/api/auth/signup", response_model=UserResponse)
def signup(body: SignupIn):
    """Create a new account with username + password."""
    username = body.email.lower().strip()
    name = (body.name or "").strip() or username.split("@")[0]
    if not USERNAME_RE.match(username):
        raise HTTPException(status_code=400, detail="Username must be 3–64 characters with no spaces.")
    if len(body.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")
    with get_db() as conn:
        if conn.execute("SELECT 1 FROM Users WHERE LOWER(email) = ?", (username,)).fetchone():
            raise HTTPException(status_code=409, detail="That username is already taken. Please log in or pick another.")
        cur = conn.execute(
            "INSERT INTO Users (email, password_hash, name, bio, member_since, auth_provider, settings_json) "
            "VALUES (?, ?, ?, ?, ?, 'password', ?)",
            (username, _hash_password(body.password), name, f"Hi! I'm {name}, studying with Arcadia.",
             date.today().strftime("%B %Y"), json.dumps(DEFAULT_SETTINGS)),
        )
        user_id = cur.lastrowid
        _seed_welcome_chat(conn, user_id, name)
        return _user_response(conn, user_id)


@app.post("/api/auth/login", response_model=UserResponse)
def login(body: LoginIn):
    """Log in with username + password (existing email logins work as usernames)."""
    username = body.email.lower().strip()
    with get_db() as conn:
        row = conn.execute("SELECT * FROM Users WHERE LOWER(email) = ?", (username,)).fetchone()
        if not row or not _verify_password(body.password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="Incorrect username or password.")
        return _user_response(conn, row["user_id"])


@app.get("/api/users/{user_id}", response_model=UserResponse)
def get_user(user_id: int):
    with get_db() as conn:
        return _user_response(conn, user_id)


@app.put("/api/users/{user_id}/profile", response_model=UserResponse)
def update_user_profile(user_id: int, update: ProfileUpdate):
    data = update.model_dump(exclude_unset=True) if hasattr(update, "model_dump") else update.dict(exclude_unset=True)
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM Users WHERE user_id = ?", (user_id,)).fetchone():
            raise HTTPException(status_code=404, detail="User not found")
        cols = [c for c in ("name", "school", "major", "year", "daily_goal_min", "bio", "reminders", "weekly_summary")
                if c in data]
        if cols:
            conn.execute(
                f"UPDATE Users SET {', '.join(c + ' = ?' for c in cols)} WHERE user_id = ?",
                tuple(data[c] for c in cols) + (user_id,),
            )
        return _user_response(conn, user_id)


@app.get("/api/users/{user_id}/settings")
def get_settings(user_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM Users WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found")
        return read_settings(row)


@app.put("/api/users/{user_id}/settings")
def update_settings(user_id: int, body: SettingsUpdate):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM Users WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found")
        settings = read_settings(row)
        for k, v in (body.values or {}).items():
            if k in DEFAULT_SETTINGS:
                settings[k] = v
        conn.execute("UPDATE Users SET settings_json = ? WHERE user_id = ?", (json.dumps(settings), user_id))
        return settings


@app.get("/api/users/{user_id}/stats")
def get_user_stats(user_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM Users WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found")
        prof = _profile(conn, row)
        decks = conn.execute("SELECT COUNT(*) FROM Decks WHERE user_id = ?", (user_id,)).fetchone()[0]
        month_start = date.today().replace(day=1).isoformat()
        total = conn.execute("SELECT COUNT(*) FROM Tasks WHERE user_id = ? AND exam_date >= ?",
                             (user_id, month_start)).fetchone()[0]
        done = conn.execute("SELECT COUNT(*) FROM Tasks WHERE user_id = ? AND exam_date >= ? AND status = 'Completed'",
                            (user_id, month_start)).fetchone()[0]
        pct = int(round(done / total * 100)) if total else 0
        return {
            "sessions_this_week": prof["sessions_this_week"],
            "focus_minutes_this_week": prof["focus_minutes_this_week"],
            "focus_hours_str": f"{prof['focus_minutes_this_week'] / 60:.1f}h",
            "active_decks": decks,
            "tasks_completed_pct": f"{pct}%",
            "done_today_min": prof["done_today_min"],
            "daily_goal_min": prof["daily_goal_min"],
        }


@app.get("/api/users/{user_id}/weekly-summary")
def get_weekly_summary(user_id: int, week_offset: int = 0):
    """Focus time per day, tasks, streak and comparison with the previous week."""
    today = date.today()
    monday = _monday(today) + timedelta(weeks=week_offset)
    sunday = monday + timedelta(days=6)
    with get_db() as conn:
        row = conn.execute("SELECT * FROM Users WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found")
        goal = int(row["daily_goal_min"] or 90)
        days = []
        for i in range(7):
            d = monday + timedelta(days=i)
            days.append({
                "day": d.isoformat(),
                "label": d.strftime("%a"),
                "minutes": _focus_minutes_between(conn, user_id, d, d + timedelta(days=1)),
                "sessions": _sessions_between(conn, user_id, d, d + timedelta(days=1)),
            })
        total = sum(d["minutes"] for d in days)
        prev_total = _focus_minutes_between(conn, user_id, monday - timedelta(days=7), monday)
        labels = conn.execute(
            "SELECT label, SUM(minutes) AS m FROM FocusSessions WHERE user_id = ? AND created_at >= ? AND created_at < ? "
            "AND label != '' GROUP BY label ORDER BY m DESC LIMIT 3",
            (user_id, monday.isoformat(), (sunday + timedelta(days=1)).isoformat()),
        ).fetchall()
        tasks = conn.execute(
            "SELECT * FROM Tasks WHERE user_id = ? AND exam_date >= ? AND exam_date <= ?",
            (user_id, monday.isoformat(), sunday.isoformat()),
        ).fetchall()
        task_list = [_task_dict(t) for t in tasks]
        done_tasks = [t for t in task_list if t["done"]]
        cards = conn.execute(
            "SELECT COUNT(*) FROM Flashcards f JOIN Decks d ON d.deck_id = f.deck_id WHERE d.user_id = ?", (user_id,)
        ).fetchone()[0]

        streak = 0
        d = today
        if _focus_minutes_between(conn, user_id, d, d + timedelta(days=1)) == 0:
            d -= timedelta(days=1)  # today not studied yet doesn't break the streak
        while _focus_minutes_between(conn, user_id, d, d + timedelta(days=1)) > 0:
            streak += 1
            d -= timedelta(days=1)

    best = max(days, key=lambda x: x["minutes"]) if total else None
    change = None if prev_total == 0 else round((total - prev_total) / prev_total * 100)
    return {
        "week_start": monday.isoformat(),
        "week_end": sunday.isoformat(),
        "is_current_week": week_offset == 0,
        "days": days,
        "total_minutes": total,
        "previous_total_minutes": prev_total,
        "change_pct": change,
        "sessions": sum(d["sessions"] for d in days),
        "goal_min": goal,
        "goal_days_hit": sum(1 for d in days if d["minutes"] >= goal),
        "best_day": best["label"] if best else None,
        "best_day_minutes": best["minutes"] if best else 0,
        "top_subjects": [{"label": r["label"], "minutes": int(r["m"])} for r in labels],
        "tasks_total": len(task_list),
        "tasks_done": len(done_tasks),
        "done_task_titles": [t["title"] for t in done_tasks][:6],
        "streak_days": streak,
        "flashcards_total": cards,
    }


# ============================================================================
# Study timer
# ============================================================================
@app.post("/api/timer/log")
def log_timer_session(req: TimerLogRequest):
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM Users WHERE user_id = ?", (req.user_id,)).fetchone():
            raise HTTPException(status_code=404, detail="User not found")
        conn.execute(
            "INSERT INTO FocusSessions (user_id, minutes, label, created_at) VALUES (?, ?, ?, ?)",
            (req.user_id, req.minutes, (req.label or "").strip()[:80], _now_local().isoformat(timespec="seconds")),
        )
        return {"status": "logged", "profile": _user_response(conn, req.user_id)["profile"]}


@app.get("/api/timer/sessions")
def list_timer_sessions(user_id: int, day: Optional[str] = None):
    d = date.fromisoformat(day) if day else date.today()
    with get_db() as conn:
        rows = conn.execute(
            "SELECT session_id, minutes, label, created_at FROM FocusSessions WHERE user_id = ? AND created_at >= ? "
            "AND created_at < ? ORDER BY session_id DESC",
            (user_id, d.isoformat(), (d + timedelta(days=1)).isoformat()),
        ).fetchall()
        return [dict(r) for r in rows]


# ============================================================================
# AI assistant & chats
# ============================================================================
def _chat_payload(conn, chat_row) -> Dict[str, Any]:
    msgs = conn.execute(
        "SELECT message_id, sender, content FROM Messages WHERE chat_id = ? ORDER BY message_id ASC",
        (chat_row["chat_id"],),
    ).fetchall()
    messages = [
        {"message_id": m["message_id"], "role": "user" if m["sender"] == "User" else "assistant", "text": m["content"]}
        for m in msgs
    ]
    first_user = next((m["text"] for m in messages if m["role"] == "user"), None)
    title = DEFAULT_CHAT_TITLE
    if first_user:
        clean = first_user.replace("📎 **Attached File:**", "").replace("📹 **Attached Video:**", "").strip()
        clean = clean.replace("`", "").splitlines()[0] if clean else DEFAULT_CHAT_TITLE
        title = clean[:40] + ("…" if len(clean) > 40 else "")
    return {"chat_id": chat_row["chat_id"], "user_id": chat_row["user_id"], "title": title, "messages": messages}


@app.get("/api/chats")
def list_chats(user_id: int = 1):
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM Chats WHERE user_id = ? ORDER BY chat_id DESC", (user_id,)).fetchall()
        return [_chat_payload(conn, r) for r in rows]


@app.post("/api/chats", status_code=status.HTTP_201_CREATED)
def create_chat(body: ChatCreate):
    with get_db() as conn:
        cur = conn.execute("INSERT INTO Chats (user_id) VALUES (?)", (body.user_id,))
        row = conn.execute("SELECT * FROM Chats WHERE chat_id = ?", (cur.lastrowid,)).fetchone()
        return _chat_payload(conn, row)


@app.delete("/api/chats/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_chat(chat_id: int):
    with get_db() as conn:
        conn.execute("DELETE FROM Messages WHERE chat_id = ?", (chat_id,))
        conn.execute("DELETE FROM Chats WHERE chat_id = ?", (chat_id,))
    ai._chat_attachments.pop(chat_id, None)
    return None


@app.delete("/api/chats/{chat_id}/messages")
def clear_chat(chat_id: int):
    with get_db() as conn:
        conn.execute("DELETE FROM Messages WHERE chat_id = ?", (chat_id,))
    ai._chat_attachments.pop(chat_id, None)
    return {"cleared": True}


@app.get("/api/chats/{chat_id}/messages")
def get_chat_messages(chat_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM Chats WHERE chat_id = ?", (chat_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Chat not found")
        return _chat_payload(conn, row)["messages"]


def _read_chat_context(conn, chat_id: int, user_id: int):
    history = [
        {"sender": r["sender"], "content": r["content"]}
        for r in conn.execute("SELECT sender, content FROM Messages WHERE chat_id = ? ORDER BY message_id ASC",
                              (chat_id,)).fetchall()
    ]
    user = conn.execute("SELECT * FROM Users WHERE user_id = ?", (user_id,)).fetchone()
    info = {"name": user["name"], "major": user["major"], "school": user["school"]} if user else None
    language = read_settings(user).get("ai_language", "Auto") if user else "Auto"
    return history, info, language


@app.post("/api/assistant/ask")
def ask_assistant(req: AskQuestionRequest):
    with get_db() as conn:
        chat_id = req.chat_id
        if not chat_id or not conn.execute("SELECT 1 FROM Chats WHERE chat_id = ?", (chat_id,)).fetchone():
            chat_id = conn.execute("INSERT INTO Chats (user_id) VALUES (?)", (req.user_id,)).lastrowid
        conn.execute("INSERT INTO Messages (chat_id, sender, content) VALUES (?, 'User', ?)", (chat_id, req.question))
        history, info, language = _read_chat_context(conn, chat_id, req.user_id)

    # Call Gemini outside the SQLite transaction so concurrent chats never block each other.
    answer = ai.assistant_reply(req.question, history=history, user_info=info, attachment=req.attachment,
                                chat_id=chat_id, language=language)

    with get_db() as conn:
        if conn.execute("SELECT 1 FROM Chats WHERE chat_id = ?", (chat_id,)).fetchone():
            conn.execute("INSERT INTO Messages (chat_id, sender, content) VALUES (?, 'AI', ?)", (chat_id, answer))
    return {"chat_id": chat_id, "question": req.question, "answer": answer}


@app.post("/api/chats/{chat_id}/regenerate")
def regenerate_answer(chat_id: int):
    """Drop the last AI message and answer the last user question again."""
    with get_db() as conn:
        chat = conn.execute("SELECT * FROM Chats WHERE chat_id = ?", (chat_id,)).fetchone()
        if not chat:
            raise HTTPException(status_code=404, detail="Chat not found")
        last = conn.execute("SELECT message_id, sender FROM Messages WHERE chat_id = ? ORDER BY message_id DESC LIMIT 1",
                            (chat_id,)).fetchone()
        if last and last["sender"] == "AI":
            conn.execute("DELETE FROM Messages WHERE message_id = ?", (last["message_id"],))
        q = conn.execute("SELECT content FROM Messages WHERE chat_id = ? AND sender = 'User' ORDER BY message_id DESC "
                         "LIMIT 1", (chat_id,)).fetchone()
        if not q:
            raise HTTPException(status_code=400, detail="Nothing to regenerate yet.")
        question = q["content"]
        user_id = chat["user_id"]
        history, info, language = _read_chat_context(conn, chat_id, user_id)

    answer = ai.assistant_reply(question, history=history, user_info=info, chat_id=chat_id, language=language)

    with get_db() as conn:
        if conn.execute("SELECT 1 FROM Chats WHERE chat_id = ?", (chat_id,)).fetchone():
            conn.execute("INSERT INTO Messages (chat_id, sender, content) VALUES (?, 'AI', ?)", (chat_id, answer))
    return {"chat_id": chat_id, "answer": answer}


# ============================================================================
# Flashcards & decks
# ============================================================================
@app.get("/api/decks")
def get_decks(user_id: int = 1):
    with get_db() as conn:
        decks = conn.execute(
            "SELECT d.deck_id, d.user_id, d.deck_name, COUNT(f.card_id) AS card_count FROM Decks d "
            "LEFT JOIN Flashcards f ON d.deck_id = f.deck_id WHERE d.user_id = ? GROUP BY d.deck_id "
            "ORDER BY d.deck_id ASC",
            (user_id,),
        ).fetchall()
        out = []
        for d in decks:
            parsed = _decode_deck_name(d["deck_name"], d["card_count"])
            out.append({"deck_id": d["deck_id"], "user_id": d["user_id"], **parsed})
        return out


@app.post("/api/decks", status_code=status.HTTP_201_CREATED)
def create_deck(deck: DeckCreate):
    encoded = _encode_deck_name(deck.title.strip() or "Untitled Deck", deck.subject.strip() or "General Study",
                                deck.accent, deck.progress, deck.last_card_idx)
    with get_db() as conn:
        cur = conn.execute("INSERT INTO Decks (user_id, deck_name) VALUES (?, ?)", (deck.user_id, encoded))
        return {"deck_id": cur.lastrowid, "user_id": deck.user_id, **_decode_deck_name(encoded, 0)}


@app.patch("/api/decks/{deck_id}")
def update_deck(deck_id: int, update: DeckUpdate):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM Decks WHERE deck_id = ?", (deck_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Deck not found")
        count = conn.execute("SELECT COUNT(*) FROM Flashcards WHERE deck_id = ?", (deck_id,)).fetchone()[0]
        cur = _decode_deck_name(row["deck_name"], count)
        encoded = _encode_deck_name(
            update.title if update.title is not None else cur["title"],
            update.subject if update.subject is not None else cur["subject"],
            update.accent if update.accent is not None else cur["accent"],
            update.progress if update.progress is not None else cur["progress"],
            update.last_card_idx if update.last_card_idx is not None else cur["last_card_idx"],
        )
        conn.execute("UPDATE Decks SET deck_name = ? WHERE deck_id = ?", (encoded, deck_id))
        return {"deck_id": deck_id, "user_id": row["user_id"], **_decode_deck_name(encoded, count)}


@app.delete("/api/decks/{deck_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_deck(deck_id: int):
    with get_db() as conn:
        conn.execute("DELETE FROM Flashcards WHERE deck_id = ?", (deck_id,))
        conn.execute("DELETE FROM Decks WHERE deck_id = ?", (deck_id,))
    return None


@app.get("/api/decks/{deck_id}/cards")
def get_flashcards(deck_id: int):
    with get_db() as conn:
        rows = conn.execute(
            "SELECT card_id, deck_id, question, answer, is_multiple_choice, repetition_interval FROM Flashcards "
            "WHERE deck_id = ? ORDER BY card_id ASC",
            (deck_id,),
        ).fetchall()
        return [dict(r) for r in rows]


@app.post("/api/decks/{deck_id}/cards", status_code=status.HTTP_201_CREATED)
def add_flashcard(deck_id: int, card: FlashcardCreate):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO Flashcards (deck_id, question, answer, is_multiple_choice, repetition_interval) "
            "VALUES (?, ?, ?, ?, ?)",
            (deck_id, card.question.strip(), card.answer.strip(), card.is_multiple_choice, card.repetition_interval),
        )
        row = conn.execute("SELECT card_id, deck_id, question, answer, is_multiple_choice, repetition_interval "
                           "FROM Flashcards WHERE card_id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


@app.patch("/api/flashcards/{card_id}")
def update_flashcard(card_id: int, update: FlashcardUpdate):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM Flashcards WHERE card_id = ?", (card_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Flashcard not found")
        conn.execute(
            "UPDATE Flashcards SET question = ?, answer = ?, is_multiple_choice = ?, repetition_interval = ? "
            "WHERE card_id = ?",
            (
                update.question if update.question is not None else row["question"],
                update.answer if update.answer is not None else row["answer"],
                update.is_multiple_choice if update.is_multiple_choice is not None else row["is_multiple_choice"],
                update.repetition_interval if update.repetition_interval is not None else row["repetition_interval"],
                card_id,
            ),
        )
        new = conn.execute("SELECT card_id, deck_id, question, answer, is_multiple_choice, repetition_interval "
                           "FROM Flashcards WHERE card_id = ?", (card_id,)).fetchone()
        return dict(new)


@app.delete("/api/flashcards/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_flashcard(card_id: int):
    with get_db() as conn:
        conn.execute("DELETE FROM Flashcards WHERE card_id = ?", (card_id,))
    return None


@app.post("/api/decks/ai-generate")
def ai_generate_deck(req: AIDeckRequest):
    """Generate flashcards with Gemini from a topic / notes and save them in a (new) deck."""
    with get_db() as conn:
        user = conn.execute("SELECT * FROM Users WHERE user_id = ?", (req.user_id,)).fetchone()
        language = read_settings(user).get("ai_language", "Auto") if user else "Auto"
    cards, note = ai.generate_flashcards(req.source, req.count, language)
    if not cards:
        raise HTTPException(status_code=400, detail=note or "Could not generate flashcards.")

    with get_db() as conn:
        deck_id = req.deck_id
        if deck_id and not conn.execute("SELECT 1 FROM Decks WHERE deck_id = ?", (deck_id,)).fetchone():
            deck_id = None
        if not deck_id:
            title = (req.title or "").strip() or ai.suggest_title(req.source)
            subject = (req.subject or "").strip() or "AI generated"
            encoded = _encode_deck_name(title, subject, "#5B5BD6", 0.0, 0)
            deck_id = conn.execute("INSERT INTO Decks (user_id, deck_name) VALUES (?, ?)",
                                   (req.user_id, encoded)).lastrowid
        for c in cards:
            conn.execute("INSERT INTO Flashcards (deck_id, question, answer) VALUES (?, ?, ?)",
                         (deck_id, c["question"], c["answer"]))
    return {"deck_id": deck_id, "created": len(cards), "note": note, "cards": cards}


# ============================================================================
# Study planner tasks
# ============================================================================
@app.get("/api/tasks")
def get_tasks(user_id: int = 1):
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM Tasks WHERE user_id = ? ORDER BY exam_date, scheduled_time", (user_id,))
        return [_task_dict(r) for r in rows.fetchall()]


@app.post("/api/tasks", status_code=status.HTTP_201_CREATED)
def create_task(task: TaskCreate):
    day = task.day[:10]
    end_day = (task.end_day or day)[:10]
    if end_day < day:
        end_day = day
    all_day = bool(task.all_day)
    start, end = _clamp_hours(task.start, task.end, all_day=all_day, multi_day=end_day > day)
    color = task.color if task.color in TASK_COLORS else "teal"
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO Tasks (user_id, task_name, exam_date, end_date, scheduled_time, end_time, all_day, color, "
            "status, notes, source, gcal_dirty) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'arcadia', 1)",
            (task.user_id, task.title.strip(), day, end_day, str(start), end, 1 if all_day else 0, color,
             "Completed" if task.done else "Pending", task.notes),
        )
        return _task_dict(conn.execute("SELECT * FROM Tasks WHERE task_id = ?", (cur.lastrowid,)).fetchone())


@app.patch("/api/tasks/{task_id}")
def update_task(task_id: int, update: TaskUpdate):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM Tasks WHERE task_id = ?", (task_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Task not found")
        cur = _task_dict(row)
        day = (update.day if update.day is not None else cur["day"])[:10]
        if update.end_day is not None:
            end_day = update.end_day[:10]
        elif update.day is not None and cur["end_day"] == cur["day"]:
            end_day = day
        else:
            end_day = cur["end_day"]
        if end_day < day:
            end_day = day
        all_day = bool(update.all_day) if update.all_day is not None else bool(cur["all_day"])
        start, end = _clamp_hours(
            update.start if update.start is not None else cur["start"],
            update.end if update.end is not None else cur["end"],
            all_day=all_day,
            multi_day=end_day > day,
        )
        color = update.color if update.color in TASK_COLORS else cur["color"]
        done = update.done if update.done is not None else cur["done"]
        conn.execute(
            "UPDATE Tasks SET task_name = ?, exam_date = ?, end_date = ?, scheduled_time = ?, end_time = ?, "
            "all_day = ?, color = ?, status = ?, notes = ?, gcal_dirty = 1 WHERE task_id = ?",
            (
                (update.title if update.title is not None else cur["title"]).strip(),
                day, end_day, str(start), end, 1 if all_day else 0, color, "Completed" if done else "Pending",
                update.notes if update.notes is not None else cur["notes"],
                task_id,
            ),
        )
        return _task_dict(conn.execute("SELECT * FROM Tasks WHERE task_id = ?", (task_id,)).fetchone())


@app.delete("/api/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM Tasks WHERE task_id = ?", (task_id,)).fetchone()
        if row and row["gcal_event_id"]:
            conn.execute("INSERT INTO GcalDeletions (user_id, event_id) VALUES (?, ?)",
                         (row["user_id"], row["gcal_event_id"]))
        conn.execute("DELETE FROM Tasks WHERE task_id = ?", (task_id,))
    return None


SUGGESTIONS = [
    ("Spaced-repetition review: {deck}", 0.5, "teal"),
    ("Summarize today's lecture notes", 1.0, "purple"),
    ("Practice past exam questions", 1.0, "orange"),
    ("Quiz yourself: {deck}", 0.5, "teal"),
    ("Outline the next assignment", 1.0, "purple"),
]


@app.post("/api/tasks/suggest", status_code=status.HTTP_201_CREATED)
def suggest_task(body: UserIdIn):
    """Create a study task in the next free slot today (or tomorrow morning)."""
    decks = get_decks(body.user_id)
    tasks = [t for t in get_tasks(body.user_id)]
    now = _now_local()
    with get_db() as conn:
        n = conn.execute("SELECT COUNT(*) FROM Tasks WHERE user_id = ?", (body.user_id,)).fetchone()[0]
    title_t, dur, color = SUGGESTIONS[n % len(SUGGESTIONS)]
    deck_title = decks[n % len(decks)]["title"] if decks else "your flashcards"
    title = title_t.format(deck=deck_title)

    def free(day: date, start: float) -> bool:
        iso = day.isoformat()
        for t in tasks:
            if t.get("all_day"):
                continue
            if t["day"] <= iso <= t.get("end_day", t["day"]):
                t_start = t["start"] if t["day"] == iso else 0.0
                t_end = t["end"] if t.get("end_day", t["day"]) == iso else 24.0
                if start < t_end and start + dur > t_start:
                    return False
        return True

    day = now.date()
    minutes = now.hour * 60 + now.minute
    start = max(8.0, ((minutes + 29) // 30) * 30 / 60.0)
    while start + dur > 22.0 or not free(day, start):
        start += 0.5
        if start + dur > 22.0:
            day += timedelta(days=1)
            start = 9.0
            if (day - now.date()).days > 7:
                break
    return create_task(TaskCreate(user_id=body.user_id, title=title, day=day.isoformat(), start=start,
                                  end=start + dur, color=color))


# ============================================================================
# Google Calendar
# ============================================================================
def _calendar_token(conn, user_id: int) -> str:
    row = conn.execute("SELECT * FROM GoogleTokens WHERE user_id = ?", (user_id,)).fetchone()
    if not row or google.SCOPE_CALENDAR not in (row["scope"] or ""):
        raise HTTPException(status_code=400, detail="Google Calendar is not connected.")
    if (row["expires_at"] or 0) - 60 > time.time() and row["access_token"]:
        return row["access_token"]
    if not row["refresh_token"]:
        raise HTTPException(status_code=401, detail="Google session expired. Please reconnect Google Calendar.")
    try:
        data = google.refresh_access_token(row["refresh_token"])
    except Exception as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    conn.execute("UPDATE GoogleTokens SET access_token = ?, expires_at = ? WHERE user_id = ?",
                 (data["access_token"], time.time() + int(data.get("expires_in", 3600)), user_id))
    conn.commit()
    return data["access_token"]


@app.get("/api/google/status/{user_id}")
def google_status(user_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT email, scope FROM GoogleTokens WHERE user_id = ?", (user_id,)).fetchone()
    scopes = (row["scope"] or "") if row else ""
    email = row["email"] if row else None
    return {
        "configured": google_configured(),
        "google_email": email,
        "account_connected": bool(email),
        "calendar_connected": bool(row and google.SCOPE_CALENDAR in scopes),
        "tasks_connected": bool(row and google.SCOPE_TASKS in scopes),
    }


@app.post("/api/google/connect")
def google_connect(body: GoogleConnectIn):
    try:
        info = google.fetch_userinfo(body.access_token)
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"Google rejected the token: {exc}")
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM Users WHERE user_id = ?", (body.user_id,)).fetchone():
            raise HTTPException(status_code=404, detail="User not found")
        _store_tokens(conn, body.user_id, (info.get("email") or "").lower(), body)
    return google_status(body.user_id)


@app.post("/api/google/disconnect")
def google_disconnect(body: UserIdIn):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM GoogleTokens WHERE user_id = ?", (body.user_id,)).fetchone()
        if row:
            scopes = [s for s in (row["scope"] or "").split() if s not in (google.SCOPE_CALENDAR, google.SCOPE_TASKS)]
            conn.execute("UPDATE GoogleTokens SET scope = ? WHERE user_id = ?", (" ".join(scopes), body.user_id))
            conn.execute("UPDATE Tasks SET gcal_dirty = 1 WHERE user_id = ? AND source = 'arcadia'", (body.user_id,))
            if row["refresh_token"]:
                google.revoke(row["refresh_token"])
                conn.execute("UPDATE GoogleTokens SET refresh_token = NULL, access_token = NULL, email = NULL "
                             "WHERE user_id = ?", (body.user_id,))
    return google_status(body.user_id)


@app.post("/api/google/sync")
def google_sync(body: UserIdIn):
    """Two-way sync between Arcadia tasks and the user's Google Calendar events & Google Tasks."""
    uid = body.user_id
    report = {"pushed": 0, "pulled": 0, "updated": 0, "removed": 0, "errors": []}
    window_start = date.today() - timedelta(days=30)
    window_end = date.today() + timedelta(days=120)
    arcadia_footer = "\n\nCreated with Arcadia study planner."

    def _clean_notes(raw: Any) -> str:
        text = str(raw or "")
        if text.endswith(arcadia_footer):
            text = text[: -len(arcadia_footer)]
        elif text.strip() == arcadia_footer.strip():
            text = ""
        return text

    with get_db() as conn:
        token = _calendar_token(conn, uid)

        # Probe & pull Google Calendar events first so if the Calendar API isn't enabled yet in Google Cloud,
        # we report a single clear message instead of failing on every local task push.
        calendar_ok = True
        events: list = []
        try:
            events = google.list_events(token, window_start, window_end)
        except Exception as exc:
            calendar_ok = False
            report["errors"].append(str(exc))

        # 1) events / tasks deleted in Arcadia
        deleted_ids: set[str] = set()
        for d in conn.execute("SELECT rowid, event_id FROM GcalDeletions WHERE user_id = ?", (uid,)).fetchall():
            ev_id = d["event_id"] or ""
            is_gtask = ev_id.startswith("gtask:")
            if not is_gtask and not calendar_ok:
                continue
            try:
                if is_gtask:
                    google.delete_google_task(token, ev_id)
                else:
                    google.delete_event(token, ev_id)
                conn.execute("DELETE FROM GcalDeletions WHERE rowid = ?", (d["rowid"],))
                if ev_id:
                    deleted_ids.add(ev_id)
            except Exception as exc:
                report["errors"].append(f"delete: {exc}")

        # 2) push new / changed Arcadia tasks (and edits to imported Google events/tasks)
        just_synced_ids: set[str] = set()
        for row in conn.execute("SELECT * FROM Tasks WHERE user_id = ? AND ((COALESCE(source,'arcadia') = 'arcadia' "
                                "AND (gcal_event_id IS NULL OR gcal_dirty = 1)) OR (source = 'gcal' AND gcal_dirty = 1))",
                                (uid,)).fetchall():
            t = _task_dict(row)
            ev_id = str(t["gcal_event_id"] or "")
            is_gtask = t["source"] == "gcal" and ev_id.startswith("gtask:")
            if not is_gtask and not calendar_ok:
                continue
            try:
                if t["source"] == "gcal":
                    if is_gtask:
                        google.update_google_task(token, ev_id, t)
                    else:
                        google.update_event(token, ev_id, t, minimal=True)
                    conn.execute("UPDATE Tasks SET gcal_dirty = 0 WHERE task_id = ?", (t["id"],))
                    just_synced_ids.add(ev_id)
                    report["updated"] += 1
                    continue
                if t["gcal_event_id"]:
                    event_id = google.update_event(token, t["gcal_event_id"], t)
                    report["updated"] += 1
                else:
                    event_id = google.insert_event(token, t)
                    report["pushed"] += 1
                if event_id:
                    just_synced_ids.add(event_id)
                conn.execute("UPDATE Tasks SET gcal_event_id = ?, gcal_dirty = 0 WHERE task_id = ?",
                             (event_id, t["id"]))
            except Exception as exc:
                report["errors"].append(f"push '{t['title']}': {exc}")
        conn.commit()

        # 3) import / update events (timed, multi-day, and all-day) from Google Calendar
        live_events = {
            ev["id"]: ev for ev in events
            if ev.get("id") and ev.get("status") != "cancelled"
        } if calendar_ok else {}
        linked = {r["gcal_event_id"]: r for r in conn.execute(
            "SELECT * FROM Tasks WHERE user_id = ? AND gcal_event_id IS NOT NULL", (uid,)).fetchall()}

        for ev_id, ev in live_events.items():
            if ev_id in deleted_ids or ev_id in just_synced_ids:
                continue
            try:
                parsed = google.parse_event_time(ev)
                if parsed is None:
                    continue
                raw_summary = (ev.get("summary") or "(no title)").strip()
                marked_done = raw_summary.endswith("✓")
                title = raw_summary.removesuffix("✓").strip() or "(no title)"
                notes = _clean_notes(ev.get("description"))
                day_iso = parsed["day"].isoformat()
                end_day_iso = (parsed.get("end_day") or parsed["day"]).isoformat()
                all_day = bool(parsed.get("all_day"))
                start_h, end_h = _clamp_hours(
                    parsed["start"], parsed["end"], all_day=all_day, multi_day=end_day_iso > day_iso
                )
                row = linked.get(ev_id)
                if row is not None:
                    t = _task_dict(row)
                    if row["gcal_dirty"]:
                        continue
                    changed = (
                        t["title"] != title
                        or t["day"] != day_iso
                        or t["end_day"] != end_day_iso
                        or bool(t["all_day"]) != all_day
                        or (not all_day and (abs(t["start"] - start_h) > 0.01 or abs(t["end"] - end_h) > 0.01))
                        or t["done"] != marked_done
                        or (t.get("notes") or "") != notes
                    )
                    if changed:
                        conn.execute(
                            "UPDATE Tasks SET task_name = ?, exam_date = ?, end_date = ?, scheduled_time = ?, "
                            "end_time = ?, all_day = ?, status = ?, notes = ?, gcal_dirty = 0 WHERE task_id = ?",
                            (title, day_iso, end_day_iso, str(start_h), end_h, 1 if all_day else 0,
                             "Completed" if marked_done else "Pending", notes, t["id"]),
                        )
                        report["updated"] += 1
                    continue
                private = ((ev.get("extendedProperties") or {}).get("private") or {})
                if private.get("arcadia_task_id"):
                    continue  # created by Arcadia on another device / already deleted here
                conn.execute(
                    "INSERT INTO Tasks (user_id, task_name, exam_date, end_date, scheduled_time, end_time, all_day, "
                    "color, status, notes, source, gcal_event_id, gcal_dirty) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 'blue', ?, ?, 'gcal', ?, 0)",
                    (uid, title, day_iso, end_day_iso, str(start_h), end_h, 1 if all_day else 0,
                     "Completed" if marked_done else "Pending", notes, ev_id),
                )
                report["pulled"] += 1
            except Exception as exc:
                ev_title = (ev.get("summary") or ev_id or "event")
                report["errors"].append(f"import '{ev_title}': {exc}")

        # 3b) pull Google Tasks (report clear setup guidance if Tasks API/scope is missing)
        tok_row = conn.execute("SELECT scope FROM GoogleTokens WHERE user_id = ?", (uid,)).fetchone()
        has_tasks_scope = bool(tok_row and google.SCOPE_TASKS in (tok_row["scope"] or ""))
        gtasks: list = []
        has_gtask_api = False
        if has_tasks_scope:
            gtasks, has_gtask_api, gtasks_error = google.list_google_tasks_with_status(token, window_start, window_end)
            if gtasks_error:
                report["errors"].append(gtasks_error)
        else:
            report["errors"].append(
                "Google Tasks permission was not granted yet. Open Google Calendar settings, click Disconnect, "
                "then Connect Google Calendar again and tick all permission checkboxes to sync Google Tasks."
            )
        live_gtasks = {gt["gcal_event_id"]: gt for gt in gtasks}
        for gt_id, gt in live_gtasks.items():
            if gt_id in deleted_ids or gt_id in just_synced_ids:
                continue
            try:
                row = linked.get(gt_id)
                status_val = "Completed" if gt["done"] else "Pending"
                day_iso = gt["day"].isoformat()
                end_day_iso = (gt.get("end_day") or gt["day"]).isoformat()
                all_day = bool(gt.get("all_day"))
                start_h, end_h = _clamp_hours(
                    gt["start"], gt["end"], all_day=all_day, multi_day=end_day_iso > day_iso
                )
                if row is not None:
                    t = _task_dict(row)
                    if row["gcal_dirty"]:
                        continue
                    # Google Tasks API v1 strips time-of-day from `due` (always midnight UTC).
                    # If the user already assigned a specific time in Arcadia, preserve it across syncs.
                    keep_local_time = all_day and not bool(t["all_day"])
                    eff_all_day = False if keep_local_time else all_day
                    eff_start = t["start"] if keep_local_time else start_h
                    eff_end = t["end"] if keep_local_time else end_h
                    eff_end_day = t["end_day"] if (keep_local_time and t["day"] == day_iso) else end_day_iso
                    changed = (
                        t["title"] != gt["title"]
                        or t["day"] != day_iso
                        or t["end_day"] != eff_end_day
                        or bool(t["all_day"]) != eff_all_day
                        or (not eff_all_day and (abs(t["start"] - eff_start) > 0.01 or abs(t["end"] - eff_end) > 0.01))
                        or t["done"] != gt["done"]
                        or (t.get("notes") or "") != (gt.get("notes") or "")
                    )
                    if changed:
                        conn.execute(
                            "UPDATE Tasks SET task_name = ?, exam_date = ?, end_date = ?, scheduled_time = ?, "
                            "end_time = ?, all_day = ?, status = ?, notes = ?, gcal_dirty = 0 WHERE task_id = ?",
                            (gt["title"], day_iso, eff_end_day, str(eff_start), eff_end, 1 if eff_all_day else 0,
                             status_val, gt["notes"], t["id"]),
                        )
                        report["updated"] += 1
                    continue
                conn.execute(
                    "INSERT INTO Tasks (user_id, task_name, exam_date, end_date, scheduled_time, end_time, all_day, "
                    "color, status, notes, source, gcal_event_id, gcal_dirty) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 'blue', ?, ?, 'gcal', ?, 0)",
                    (uid, gt["title"], day_iso, end_day_iso, str(start_h), end_h, 1 if all_day else 0,
                     status_val, gt["notes"], gt_id),
                )
                report["pulled"] += 1
            except Exception as exc:
                report["errors"].append(f"import task '{gt.get('title') or gt_id}': {exc}")

        # 4) events / tasks deleted in Google -> remove the local copy (inside the synced window only)
        live_all = set(live_events.keys()) | set(live_gtasks.keys())
        for ev_id, row in linked.items():
            if ev_id in live_all or ev_id in just_synced_ids or ev_id in deleted_ids or row["gcal_dirty"]:
                continue
            is_gtask = str(ev_id).startswith("gtask:")
            if is_gtask and not has_gtask_api:
                continue
            if not is_gtask and not calendar_ok:
                continue
            day = (row["exam_date"] or "")[:10]
            end_day = ((row["end_date"] if "end_date" in row.keys() and row["end_date"] else day) or day)[:10]
            if end_day >= window_start.isoformat() and day < window_end.isoformat():
                conn.execute("DELETE FROM Tasks WHERE task_id = ?", (row["task_id"],))
                report["removed"] += 1
    return report


# ============================================================================
# Study materials (kept from v1)
# ============================================================================
@app.get("/api/materials")
def get_study_materials(user_id: int = 1):
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM StudyMaterials WHERE user_id = ?", (user_id,)).fetchall()
        return [dict(r) for r in rows]


@app.post("/api/materials", status_code=status.HTTP_201_CREATED)
def create_study_material(material: StudyMaterialCreate):
    with get_db() as conn:
        cur = conn.execute("INSERT INTO StudyMaterials (user_id, title, summary_content) VALUES (?, ?, ?)",
                           (material.user_id, material.title, material.summary_content))
        return dict(conn.execute("SELECT * FROM StudyMaterials WHERE material_id = ?", (cur.lastrowid,)).fetchone())


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend_fastapi:app", host=API_HOST, port=API_PORT, reload=False)
