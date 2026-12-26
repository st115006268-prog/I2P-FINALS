"""Client for the Arcadia FastAPI backend with an in-process fallback.

If ``backend_fastapi.py`` is running on 127.0.0.1:8000 the app uses HTTP;
otherwise the same route functions are called directly, so the desktop app
always works even with a single terminal.
"""
from __future__ import annotations

import base64
import mimetypes
import os
import socket
import time
from datetime import date
from typing import Any, Callable, Dict, List, Optional

import httpx

import backend_fastapi as api
from core.config import API_BASE_URL, API_HOST, API_PORT
from . import state

_server = {"online": False, "checked_at": 0.0}


def server_online() -> bool:
    now = time.monotonic()
    if now - _server["checked_at"] < 5.0:
        return _server["online"]
    _server["checked_at"] = now
    try:
        with socket.create_connection((API_HOST, API_PORT), timeout=0.05):
            _server["online"] = True
    except OSError:
        _server["online"] = False
    return _server["online"]


def _call(
    method: str,
    path: str,
    fallback: Callable[[], Any],
    json: Optional[dict] = None,
    params: Optional[dict] = None,
    timeout: float = 5.0,
) -> Any:
    """HTTP when the server runs, direct function call otherwise. Errors become ValueError."""
    if server_online():
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.request(method, f"{API_BASE_URL}{path}", json=json, params=params)
            if resp.status_code < 300:
                return resp.json() if resp.content else None
            try:
                detail = resp.json().get("detail", resp.text)
            except ValueError:
                detail = resp.text
            raise ValueError(detail if isinstance(detail, str) else str(detail))
        except ValueError:
            raise
        except Exception:
            _server["online"] = False  # server went away -> fall through to direct call
    try:
        return fallback()
    except api.HTTPException as exc:
        raise ValueError(exc.detail)


# ---------------------------------------------------------------- auth & user
def _apply_user(data: Dict[str, Any]) -> Dict[str, Any]:
    state.set_user(data)
    return data


def api_config() -> Dict[str, Any]:
    return _call("GET", "/api/config", api.public_config)


def api_signup(name: str, email: str, password: str) -> Dict[str, Any]:
    body = {"name": name, "email": email, "password": password}
    return _apply_user(_call("POST", "/api/auth/signup", lambda: api.signup(api.SignupIn(**body)), json=body))


def api_login(email: str, password: str) -> Dict[str, Any]:
    body = {"email": email, "password": password}
    return _apply_user(_call("POST", "/api/auth/login", lambda: api.login(api.LoginIn(**body)), json=body))


def api_get_user_profile(user_id: Optional[int] = None) -> Dict[str, Any]:
    uid = user_id or state.CURRENT_USER_ID
    data = _call("GET", f"/api/users/{uid}", lambda: api.get_user(uid))
    state.update_user(data)
    return data["profile"]


def api_update_user_profile(updates: Dict[str, Any]) -> Dict[str, Any]:
    uid = state.CURRENT_USER_ID
    data = _call("PUT", f"/api/users/{uid}/profile",
                 lambda: api.update_user_profile(uid, api.ProfileUpdate(**updates)), json=updates)
    state.update_user(data)
    return data["profile"]


def api_get_settings() -> Dict[str, Any]:
    uid = state.CURRENT_USER_ID
    data = _call("GET", f"/api/users/{uid}/settings", lambda: api.get_settings(uid))
    state.SETTINGS.update(data)
    return data


def api_update_settings(values: Dict[str, Any]) -> Dict[str, Any]:
    uid = state.CURRENT_USER_ID
    state.SETTINGS.update(values)
    data = _call("PUT", f"/api/users/{uid}/settings",
                 lambda: api.update_settings(uid, api.SettingsUpdate(values=values)), json={"values": values})
    state.SETTINGS.update(data)
    return data


def api_get_user_stats() -> Dict[str, Any]:
    uid = state.CURRENT_USER_ID
    return _call("GET", f"/api/users/{uid}/stats", lambda: api.get_user_stats(uid))


def api_weekly_summary(week_offset: int = 0) -> Dict[str, Any]:
    uid = state.CURRENT_USER_ID
    return _call("GET", f"/api/users/{uid}/weekly-summary",
                 lambda: api.get_weekly_summary(uid, week_offset), params={"week_offset": week_offset})


def api_save_gemini_key(key: str) -> None:
    _call("POST", "/api/settings/gemini-key", lambda: api.save_gemini_key(api.GeminiKeyIn(key=key)),
          json={"key": key})
    os.environ["GEMINI_API_KEY"] = key.strip()


# ---------------------------------------------------------------- timer
def api_log_timer(minutes: int, label: str = "") -> Dict[str, Any]:
    body = {"user_id": state.CURRENT_USER_ID, "minutes": int(minutes), "label": label}
    return _call("POST", "/api/timer/log", lambda: api.log_timer_session(api.TimerLogRequest(**body)), json=body)


def api_timer_sessions(day: Optional[date] = None) -> List[Dict[str, Any]]:
    d = (day or date.today()).isoformat()
    uid = state.CURRENT_USER_ID
    return _call("GET", "/api/timer/sessions", lambda: api.list_timer_sessions(uid, d),
                 params={"user_id": uid, "day": d})


# ---------------------------------------------------------------- chats
def api_get_chats() -> List[Dict[str, Any]]:
    uid = state.CURRENT_USER_ID
    return _call("GET", "/api/chats", lambda: api.list_chats(uid), params={"user_id": uid})


def api_create_chat() -> Dict[str, Any]:
    uid = state.CURRENT_USER_ID
    return _call("POST", "/api/chats", lambda: api.create_chat(api.ChatCreate(user_id=uid)), json={"user_id": uid})


def api_delete_chat(chat_id: int) -> None:
    _call("DELETE", f"/api/chats/{chat_id}", lambda: api.delete_chat(chat_id))


def api_clear_chat(chat_id: int) -> None:
    _call("DELETE", f"/api/chats/{chat_id}/messages", lambda: api.clear_chat(chat_id))


def _attachment_payload(attachment: Optional[dict]) -> Optional[dict]:
    if not attachment or not attachment.get("path"):
        return None
    path = attachment["path"]
    name = attachment.get("name") or os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    from core.ai import VIDEO_EXTS

    mime = VIDEO_EXTS.get(ext) or mimetypes.guess_type(name)[0] or "application/octet-stream"
    payload = {"filename": name, "mime_type": mime, "file_path": path}
    try:
        size = os.path.getsize(path)
        if 0 < size <= 25 * 1024 * 1024:
            with open(path, "rb") as f:
                payload["file_data_base64"] = base64.b64encode(f.read()).decode()
    except OSError:
        pass
    return payload


def api_ask(chat_id: int, question: str, attachment: Optional[dict] = None) -> Dict[str, Any]:
    """Blocking (AI call) — run it with asyncio.to_thread from the UI."""
    att = _attachment_payload(attachment)
    body = {"user_id": state.CURRENT_USER_ID, "chat_id": chat_id, "question": question, "attachment": att}
    return _call(
        "POST", "/api/assistant/ask",
        lambda: api.ask_assistant(api.AskQuestionRequest(
            user_id=body["user_id"], chat_id=chat_id, question=question,
            attachment=api.FileAttachment(**att) if att else None)),
        json=body, timeout=240,
    )


def api_regenerate(chat_id: int) -> Dict[str, Any]:
    return _call("POST", f"/api/chats/{chat_id}/regenerate", lambda: api.regenerate_answer(chat_id), timeout=240)


# ---------------------------------------------------------------- decks
def api_get_decks() -> List[Dict[str, Any]]:
    uid = state.CURRENT_USER_ID
    return _call("GET", "/api/decks", lambda: api.get_decks(uid), params={"user_id": uid})


def api_create_deck(title: str, subject: str = "General Study", accent: str = "#13766B") -> Dict[str, Any]:
    body = {"user_id": state.CURRENT_USER_ID, "title": title, "subject": subject, "accent": accent, "progress": 0.0}
    return _call("POST", "/api/decks", lambda: api.create_deck(api.DeckCreate(**body)), json=body)


def api_update_deck(deck_id: int, **updates) -> Dict[str, Any]:
    return _call("PATCH", f"/api/decks/{deck_id}", lambda: api.update_deck(deck_id, api.DeckUpdate(**updates)),
                 json=updates)


def api_delete_deck(deck_id: int) -> None:
    _call("DELETE", f"/api/decks/{deck_id}", lambda: api.delete_deck(deck_id))


def api_get_deck_cards(deck_id: int) -> List[Dict[str, Any]]:
    return _call("GET", f"/api/decks/{deck_id}/cards", lambda: api.get_flashcards(deck_id))


def api_add_flashcard(deck_id: int, question: str, answer: str) -> Dict[str, Any]:
    body = {"question": question, "answer": answer}
    return _call("POST", f"/api/decks/{deck_id}/cards",
                 lambda: api.add_flashcard(deck_id, api.FlashcardCreate(**body)), json=body)


def api_update_flashcard(card_id: int, **updates) -> Dict[str, Any]:
    return _call("PATCH", f"/api/flashcards/{card_id}",
                 lambda: api.update_flashcard(card_id, api.FlashcardUpdate(**updates)), json=updates)


def api_delete_flashcard(card_id: int) -> None:
    _call("DELETE", f"/api/flashcards/{card_id}", lambda: api.delete_flashcard(card_id))


def api_ai_generate_deck(source: str, count: int = 10, title: str = "", subject: str = "",
                         deck_id: Optional[int] = None) -> Dict[str, Any]:
    """Blocking (AI call) — run it with asyncio.to_thread from the UI."""
    body = {"user_id": state.CURRENT_USER_ID, "source": source, "count": count, "title": title,
            "subject": subject, "deck_id": deck_id}
    return _call("POST", "/api/decks/ai-generate", lambda: api.ai_generate_deck(api.AIDeckRequest(**body)),
                 json=body, timeout=180)


# ---------------------------------------------------------------- tasks
def _task(t: Dict[str, Any]) -> Dict[str, Any]:
    t = dict(t)
    try:
        t["day"] = date.fromisoformat(str(t.get("day"))[:10])
    except ValueError:
        t["day"] = date.today()
    try:
        end_d = date.fromisoformat(str(t.get("end_day") or t["day"].isoformat())[:10])
    except ValueError:
        end_d = t["day"]
    t["end_day"] = max(t["day"], end_d)
    t["all_day"] = bool(t.get("all_day", False))
    t["start"] = 0.0 if t["all_day"] else float(t.get("start", 9.0))
    t["end"] = 24.0 if t["all_day"] else float(t.get("end", 10.0))
    return t


def api_get_tasks() -> List[Dict[str, Any]]:
    uid = state.CURRENT_USER_ID
    return [_task(t) for t in _call("GET", "/api/tasks", lambda: api.get_tasks(uid), params={"user_id": uid})]


def api_create_task(title: str, day: date, start: float = 9.0, end: float = 10.0, color: str = "teal",
                    notes: str = "", all_day: bool = False, end_day: Optional[date] = None) -> Dict[str, Any]:
    ed = end_day if end_day is not None and end_day >= day else day
    body = {
        "user_id": state.CURRENT_USER_ID,
        "title": title,
        "day": day.isoformat(),
        "end_day": ed.isoformat(),
        "start": start,
        "end": end,
        "all_day": bool(all_day),
        "color": color,
        "done": False,
        "notes": notes,
    }
    return _task(_call("POST", "/api/tasks", lambda: api.create_task(api.TaskCreate(**body)), json=body))


def api_update_task(task_id: int, **updates) -> Dict[str, Any]:
    if isinstance(updates.get("day"), date):
        updates["day"] = updates["day"].isoformat()
    if isinstance(updates.get("end_day"), date):
        updates["end_day"] = updates["end_day"].isoformat()
    return _task(_call("PATCH", f"/api/tasks/{task_id}", lambda: api.update_task(task_id, api.TaskUpdate(**updates)),
                       json=updates))


def api_delete_task(task_id: int) -> None:
    _call("DELETE", f"/api/tasks/{task_id}", lambda: api.delete_task(task_id))


def api_suggest_task() -> Dict[str, Any]:
    body = {"user_id": state.CURRENT_USER_ID}
    return _task(_call("POST", "/api/tasks/suggest", lambda: api.suggest_task(api.UserIdIn(**body)), json=body))


# ---------------------------------------------------------------- google
def api_google_status() -> Dict[str, Any]:
    uid = state.CURRENT_USER_ID
    data = _call("GET", f"/api/google/status/{uid}", lambda: api.google_status(uid))
    state.GOOGLE.update(data)
    return data


def api_save_google_oauth(client_id: str, client_secret: str) -> Dict[str, Any]:
    body = {"client_id": client_id, "client_secret": client_secret}
    data = _call("POST", "/api/settings/google-oauth",
                 lambda: api.save_google_oauth(api.GoogleOAuthConfigIn(**body)), json=body)
    state.GOOGLE["configured"] = bool(data.get("configured", True))
    return data


def api_google_connect(token: Dict[str, Any]) -> Dict[str, Any]:
    body = {
        "user_id": state.CURRENT_USER_ID,
        "access_token": token["access_token"],
        "refresh_token": token.get("refresh_token"),
        "expires_in": token.get("expires_in", 3600),
        "scope": token.get("scope", ""),
    }
    data = _call("POST", "/api/google/connect", lambda: api.google_connect(api.GoogleConnectIn(**body)),
                 json=body, timeout=30)
    state.GOOGLE.update(data)
    return data


def api_google_disconnect() -> Dict[str, Any]:
    body = {"user_id": state.CURRENT_USER_ID}
    data = _call("POST", "/api/google/disconnect", lambda: api.google_disconnect(api.UserIdIn(**body)), json=body,
                 timeout=20)
    state.GOOGLE.update(data)
    return data


def api_google_sync() -> Dict[str, Any]:
    """Blocking (network) — run it with asyncio.to_thread from the UI."""
    body = {"user_id": state.CURRENT_USER_ID}
    return _call("POST", "/api/google/sync", lambda: api.google_sync(api.UserIdIn(**body)), json=body, timeout=120)
