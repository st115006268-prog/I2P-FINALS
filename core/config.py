"""Configuration loaded from the project's .env file."""
from __future__ import annotations

import os

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_PATH = os.path.join(ROOT_DIR, ".env")
DB_PATH = os.path.join(ROOT_DIR, "database", "my_database.db")
ASSETS_DIR = os.path.join(ROOT_DIR, "assets")

API_HOST = "127.0.0.1"
API_PORT = 8000
API_BASE_URL = f"http://{API_HOST}:{API_PORT}"


def load_env() -> None:
    """Read KEY=VALUE lines from .env into os.environ (without overriding real env vars)."""
    if not os.path.exists(ENV_PATH):
        return
    try:
        with open(ENV_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and value and key not in os.environ:
                    os.environ[key] = value
    except OSError:
        pass


load_env()


def env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


def save_env_value(key: str, value: str) -> None:
    """Create or replace one KEY=VALUE line in .env and update os.environ."""
    value = (value or "").strip().strip('"').strip("'")
    os.environ[key] = value
    lines: list[str] = []
    replaced = False
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip().startswith(f"{key}="):
                    lines.append(f"{key}={value}\n")
                    replaced = True
                else:
                    lines.append(line if line.endswith("\n") else line + "\n")
    if not replaced:
        lines.append(f"{key}={value}\n")
    with open(ENV_PATH, "w", encoding="utf-8") as f:
        f.writelines(lines)


def gemini_key() -> str:
    key = env("GEMINI_API_KEY")
    return "" if key in ("", "your_gemini_api_key_here") else key


DEFAULT_GOOGLE_CLIENT_ID = "132015161106-orc2r72q31q4aup664j51ikd3hss6glu.apps.googleusercontent.com"
DEFAULT_GOOGLE_CLIENT_SECRET = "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"


def google_client_id() -> str:
    val = env("GOOGLE_CLIENT_ID")
    return DEFAULT_GOOGLE_CLIENT_ID if (not val or "your-client-id" in val) else val


def google_client_secret() -> str:
    val = env("GOOGLE_CLIENT_SECRET")
    return DEFAULT_GOOGLE_CLIENT_SECRET if (not val or val == "your-client-secret") else val


def google_configured() -> bool:
    cid = google_client_id()
    return bool(cid) and "your-client-id" not in cid and bool(google_client_secret())


def demo_login_allowed() -> bool:
    """Offline demo login is only offered when Google sign-in isn't set up (or explicitly allowed)."""
    return (not google_configured()) or env("ALLOW_DEMO_LOGIN", "0").lower() in ("1", "true", "yes")
