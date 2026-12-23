"""Session state shared by every page (signed-in user, settings, current chat/deck)."""
from __future__ import annotations

from typing import Any, Dict, Optional

from core.db import DEFAULT_SETTINGS

DEFAULT_TITLE = "New study chat"

LOGGED_IN: bool = False
CURRENT_USER_ID: int = 0
CURRENT_DECK_ID: Optional[int] = None
CURRENT_STUDY_MODE: str = "flashcards"  # "flashcards" | "quiz"
CURRENT_CHAT_ID: Optional[int] = None

USER: Dict[str, Any] = {"name": "Student", "initials": "ST", "email": "", "picture": ""}
PROFILE: Dict[str, Any] = {}
SETTINGS: Dict[str, Any] = dict(DEFAULT_SETTINGS)
GOOGLE: Dict[str, Any] = {
    "configured": False,
    "google_email": None,
    "account_connected": False,
    "calendar_connected": False,
    "tasks_connected": False,
}

SUGGESTIONS = ["Summarize my notes", "Make a study plan", "Create practice questions", "Explain this simply"]


def _initials(name: str) -> str:
    parts = [p[0].upper() for p in (name or "").split() if p]
    return "".join(parts[:2]) or "ST"


def update_user(data: Dict[str, Any]) -> None:
    prof = data.get("profile", {})
    PROFILE.clear()
    PROFILE.update(prof)
    USER["name"] = prof.get("name", "Student")
    USER["initials"] = _initials(USER["name"])
    USER["email"] = data.get("email", prof.get("email", ""))
    USER["picture"] = prof.get("picture", "")
    if data.get("settings"):
        SETTINGS.update(data["settings"])
    try:
        from pages import sidebar

        sidebar.refresh_all_sidebars()
    except Exception:
        pass


def set_user(data: Dict[str, Any]) -> None:
    global LOGGED_IN, CURRENT_USER_ID, CURRENT_CHAT_ID, CURRENT_DECK_ID
    LOGGED_IN = True
    CURRENT_USER_ID = int(data["user_id"])
    CURRENT_CHAT_ID = None
    CURRENT_DECK_ID = None
    SETTINGS.clear()
    SETTINGS.update(DEFAULT_SETTINGS)
    update_user(data)


def logout() -> None:
    global LOGGED_IN, CURRENT_USER_ID, CURRENT_CHAT_ID, CURRENT_DECK_ID
    LOGGED_IN = False
    CURRENT_USER_ID = 0
    CURRENT_CHAT_ID = None
    CURRENT_DECK_ID = None
    USER.update({"name": "Student", "initials": "ST", "email": "", "picture": ""})
    PROFILE.clear()
    GOOGLE.update({"google_email": None, "account_connected": False, "calendar_connected": False, "tasks_connected": False})
