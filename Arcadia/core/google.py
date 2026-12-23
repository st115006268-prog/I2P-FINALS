"""Google OAuth 2.0 (desktop loopback flow) and Google Calendar REST helpers.

Sign-in flow (runs on the user's computer):
1. A tiny HTTP server starts on 127.0.0.1:<random port>.
2. The browser opens Google's consent page (PKCE + state).
3. Google redirects back to the local server with ``?code=...``.
4. The code is exchanged for tokens; the backend then verifies the token with
   Google's userinfo endpoint, so only real, verified Google accounts can sign in.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import secrets
import threading
import time
import urllib.parse
import webbrowser
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

import httpx

from .config import google_client_id, google_client_secret

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
CAL_API = "https://www.googleapis.com/calendar/v3"
TASKS_API = "https://tasks.googleapis.com/tasks/v1"

SCOPES_LOGIN = ["openid", "email", "profile"]
SCOPE_CALENDAR = "https://www.googleapis.com/auth/calendar.events"
SCOPE_TASKS = "https://www.googleapis.com/auth/tasks"
SCOPES_CALENDAR_AND_TASKS = [SCOPE_CALENDAR, SCOPE_TASKS]


class OAuthCancelled(Exception):
    pass


class OAuthError(Exception):
    pass


_SUCCESS_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>Arcadia</title>
<style>body{font-family:system-ui,sans-serif;background:#F4F5F7;display:flex;align-items:center;
justify-content:center;height:100vh;margin:0}.c{background:#fff;padding:40px 48px;border-radius:16px;
border:1px solid #E5E7EB;text-align:center}h1{color:#13766B;margin:0 0 8px}p{color:#6B7280}</style></head>
<body><div class="c"><h1>{title}</h1><p>{body}</p></div></body></html>"""


class _Handler(http.server.BaseHTTPRequestHandler):
    result: Dict[str, str] = {}

    def do_GET(self):  # noqa: N802 (http.server naming)
        query = urllib.parse.urlparse(self.path).query
        params = dict(urllib.parse.parse_qsl(query))
        if "code" not in params and "error" not in params:
            self.send_response(404)
            self.end_headers()
            return
        type(self).result.update(params)
        ok = "code" in params
        html = _SUCCESS_HTML.replace("{title}", "Signed in ✓" if ok else "Sign-in cancelled").replace(
            "{body}", "You can close this tab and return to Arcadia." if ok else "Return to Arcadia and try again."
        )
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # silence console logging
        return


def run_oauth_flow(
    scopes: List[str],
    login_hint: Optional[str] = None,
    cancel_event: Optional[threading.Event] = None,
    timeout: int = 300,
) -> Dict[str, Any]:
    """Blocking. Opens the browser and returns Google's token response dict."""
    client_id, client_secret = google_client_id(), google_client_secret()
    if not client_id or not client_secret:
        raise OAuthError("GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET are missing in .env")

    handler = type("ArcadiaOAuthHandler", (_Handler,), {"result": {}})
    server = http.server.HTTPServer(("127.0.0.1", 0), handler)
    server.timeout = 0.5
    redirect_uri = f"http://127.0.0.1:{server.server_port}"

    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes),
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "consent select_account" if SCOPE_CALENDAR in scopes else "select_account",
    }
    if login_hint:
        params["login_hint"] = login_hint
    webbrowser.open(f"{AUTH_URL}?{urllib.parse.urlencode(params)}")

    deadline = time.time() + timeout
    try:
        while not handler.result:
            if cancel_event is not None and cancel_event.is_set():
                raise OAuthCancelled()
            if time.time() > deadline:
                raise OAuthError("Timed out waiting for Google sign-in.")
            server.handle_request()
    finally:
        server.server_close()

    result = handler.result
    if result.get("error"):
        raise OAuthCancelled() if result["error"] == "access_denied" else OAuthError(result["error"])
    if result.get("state") != state:
        raise OAuthError("Security check failed (state mismatch). Please try again.")

    resp = httpx.post(
        TOKEN_URL,
        data={
            "code": result["code"],
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
            "code_verifier": verifier,
        },
        timeout=30,
    )
    if resp.status_code != 200:
        raise OAuthError(f"Token exchange failed: {resp.text[:200]}")
    return resp.json()


def fetch_userinfo(access_token: str) -> Dict[str, Any]:
    resp = httpx.get(USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"}, timeout=20)
    if resp.status_code != 200:
        raise OAuthError("Google rejected the access token.")
    return resp.json()


def refresh_access_token(refresh_token: str) -> Dict[str, Any]:
    resp = httpx.post(
        TOKEN_URL,
        data={
            "client_id": google_client_id(),
            "client_secret": google_client_secret(),
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=20,
    )
    if resp.status_code != 200:
        raise OAuthError("Google session expired. Please reconnect Google Calendar.")
    return resp.json()


def revoke(token: str) -> None:
    try:
        httpx.post(REVOKE_URL, params={"token": token}, timeout=10)
    except Exception:
        pass


# ---------------------------------------------------------------- calendar
def _hours_to_datetime(day: date, hours: float) -> datetime:
    whole = int(hours)
    minutes = int(round((hours - whole) * 60))
    base = datetime(day.year, day.month, day.day) + timedelta(hours=whole, minutes=minutes)
    return base.astimezone()  # attach the computer's local UTC offset


def event_body(task: Dict[str, Any]) -> Dict[str, Any]:
    day = date.fromisoformat(str(task["day"])[:10])
    start = _hours_to_datetime(day, float(task["start"]))
    end = _hours_to_datetime(day, float(task["end"]))
    if end <= start:
        end = start + timedelta(minutes=30)
    color_ids = {"teal": "2", "purple": "3", "orange": "6", "gray": "8", "blue": "9"}
    title = task["title"] + (" ✓" if task.get("done") else "")
    return {
        "summary": title,
        "description": (task.get("notes") or "") + "\n\nCreated with Arcadia study planner.",
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": end.isoformat()},
        "colorId": color_ids.get(task.get("color", "teal"), "2"),
        "extendedProperties": {"private": {"arcadia_task_id": str(task["id"])}},
    }


def _auth(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _project_number() -> str:
    cid = google_client_id() or ""
    return cid.split("-", 1)[0] if "-" in cid else ""


def calendar_api_enable_url() -> str:
    proj = _project_number()
    if proj:
        return f"https://console.developers.google.com/apis/api/calendar-json.googleapis.com/overview?project={proj}"
    return "https://console.cloud.google.com/apis/library/calendar-json.googleapis.com"


def tasks_api_enable_url() -> str:
    proj = _project_number()
    if proj:
        return f"https://console.developers.google.com/apis/api/tasks.googleapis.com/overview?project={proj}"
    return "https://console.cloud.google.com/apis/library/tasks.googleapis.com"


def _check_google_response(r: httpx.Response, api_name: str = "Google Calendar API") -> None:
    if r.status_code < 400:
        return
    msg = ""
    raw_err = ""
    try:
        err = (r.json() or {}).get("error") or {}
        msg = err.get("message") or ""
        raw_err = str(err)
    except Exception:
        msg = (r.text or "").strip()[:240]
    lower = f"{msg} {raw_err}".lower()
    if r.status_code == 403 and (
        "has not been used in project" in lower
        or "is disabled" in lower
        or "accessnotconfigured" in lower
        or "service_disabled" in lower
    ):
        url = tasks_api_enable_url() if "tasks" in api_name.lower() else calendar_api_enable_url()
        raise OAuthError(
            f"{api_name} is not enabled yet in your Google Cloud project. "
            f"Click 'Enable {api_name}' below (or open {url}), click Enable in Google Cloud, then click Sync now."
        )
    if r.status_code == 403 and ("insufficient" in lower or "permission" in lower):
        raise OAuthError(
            f"{api_name} permission was not granted ({msg or '403 Forbidden'}). "
            f"Click Disconnect, then Connect Google Calendar again and tick all permission checkboxes."
        )
    raise OAuthError(f"{api_name} error ({r.status_code}): {msg or r.reason_phrase}")


def insert_event(token: str, task: Dict[str, Any]) -> str:
    r = httpx.post(f"{CAL_API}/calendars/primary/events", headers=_auth(token), json=event_body(task), timeout=20)
    _check_google_response(r, "Google Calendar API")
    return r.json()["id"]


def update_event(token: str, event_id: str, task: Dict[str, Any], minimal: bool = False) -> Optional[str]:
    """PATCH an event. ``minimal`` (for events imported from Google) only touches title and time."""
    body = event_body(task)
    if minimal:
        body = {"summary": task["title"], "start": body["start"], "end": body["end"]}
    r = httpx.patch(f"{CAL_API}/calendars/primary/events/{event_id}", headers=_auth(token), json=body, timeout=20)
    if r.status_code in (404, 410):
        return None if minimal else insert_event(token, task)
    _check_google_response(r, "Google Calendar API")
    return event_id


def delete_event(token: str, event_id: str) -> None:
    r = httpx.delete(f"{CAL_API}/calendars/primary/events/{event_id}", headers=_auth(token), timeout=20)
    if r.status_code not in (200, 204, 404, 410):
        _check_google_response(r, "Google Calendar API")


def list_events(token: str, start_day: date, end_day: date) -> List[Dict[str, Any]]:
    time_min = datetime(start_day.year, start_day.month, start_day.day).astimezone().isoformat()
    time_max = datetime(end_day.year, end_day.month, end_day.day).astimezone().isoformat()
    events: List[Dict[str, Any]] = []
    page_token = None
    while True:
        params = {
            "timeMin": time_min,
            "timeMax": time_max,
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": "250",
        }
        if page_token:
            params["pageToken"] = page_token
        r = httpx.get(f"{CAL_API}/calendars/primary/events", headers=_auth(token), params=params, timeout=30)
        _check_google_response(r, "Google Calendar API")
        data = r.json()
        events.extend(data.get("items", []))
        page_token = data.get("nextPageToken")
        if not page_token:
            return events


def parse_event_time(ev: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Convert a Google event (timed or all-day) to (day, start_hours, end_hours) in local time."""
    start_obj = ev.get("start") or {}
    end_obj = ev.get("end") or {}
    start_raw = start_obj.get("dateTime")
    end_raw = end_obj.get("dateTime")
    if start_raw and end_raw:
        try:
            start = datetime.fromisoformat(start_raw.replace("Z", "+00:00")).astimezone()
            end = datetime.fromisoformat(end_raw.replace("Z", "+00:00")).astimezone()
        except ValueError:
            return None
        start_h = start.hour + start.minute / 60
        if end.date() > start.date():
            end_h = 24.0
        else:
            end_h = end.hour + end.minute / 60
        return {
            "day": start.date(),
            "start": round(start_h, 2),
            "end": round(max(end_h, start_h + 0.25), 2),
            "all_day": False,
        }

    # All-day event (or date-only event/task in Google Calendar)
    date_raw = start_obj.get("date")
    if date_raw:
        try:
            day = date.fromisoformat(str(date_raw)[:10])
        except ValueError:
            return None
        return {"day": day, "start": 9.0, "end": 10.0, "all_day": True}
    return None


# ---------------------------------------------------------------- google tasks
def list_google_tasks(token: str, start_day: date, end_day: date) -> List[Dict[str, Any]]:
    """Fetch Google Tasks across the user's task lists.

    If the Google Tasks API or scope is not enabled on the user's Google Cloud project,
    this returns an empty list rather than failing the calendar sync.
    """
    try:
        r = httpx.get(f"{TASKS_API}/users/@me/lists", headers=_auth(token), params={"maxResults": "20"}, timeout=15)
        if r.status_code != 200:
            return []
        lists = r.json().get("items") or []
    except Exception:
        return []

    out: List[Dict[str, Any]] = []
    for tlist in lists:
        list_id = tlist.get("id")
        if not list_id:
            continue
        page_token = None
        while True:
            params: Dict[str, Any] = {
                "maxResults": "100",
                "showCompleted": "true",
                "showHidden": "true",
            }
            if page_token:
                params["pageToken"] = page_token
            try:
                tr = httpx.get(f"{TASKS_API}/lists/{list_id}/tasks", headers=_auth(token), params=params, timeout=20)
                if tr.status_code != 200:
                    break
                data = tr.json()
            except Exception:
                break
            for item in data.get("items") or []:
                if item.get("deleted") or not (item.get("title") or "").strip():
                    continue
                parsed = parse_google_task(item, list_id, start_day, end_day)
                if parsed is not None:
                    out.append(parsed)
            page_token = data.get("nextPageToken")
            if not page_token:
                break
    return out


def parse_google_task(item: Dict[str, Any], list_id: str, start_day: date, end_day: date) -> Optional[Dict[str, Any]]:
    """Normalize a Google Task resource into an Arcadia planner task payload."""
    task_id = item.get("id")
    title = (item.get("title") or "").strip()
    if not task_id or not title:
        return None
    due_raw = item.get("due") or item.get("updated")
    day = date.today()
    start_h, end_h = 9.0, 10.0
    if due_raw:
        try:
            dt = datetime.fromisoformat(str(due_raw).replace("Z", "+00:00"))
            # Google Tasks due dates are often midnight UTC (date-only); keep the calendar date intact.
            if "T00:00:00" in str(due_raw):
                day = date.fromisoformat(str(due_raw)[:10])
            else:
                local_dt = dt.astimezone()
                day = local_dt.date()
                if local_dt.hour or local_dt.minute:
                    start_h = round(local_dt.hour + local_dt.minute / 60, 2)
                    end_h = round(min(24.0, start_h + 1.0), 2)
        except ValueError:
            try:
                day = date.fromisoformat(str(due_raw)[:10])
            except ValueError:
                day = date.today()
    if not (start_day <= day < end_day):
        return None
    return {
        "gcal_event_id": f"gtask:{list_id}:{task_id}",
        "title": title,
        "notes": item.get("notes") or "",
        "day": day,
        "start": start_h,
        "end": end_h,
        "done": item.get("status") == "completed",
    }


def update_google_task(token: str, gtask_ref: str, task: Dict[str, Any]) -> None:
    """Sync title/notes/done status back to a Google Task (``gtask:<list_id>:<task_id>``)."""
    parts = gtask_ref.split(":", 2)
    if len(parts) != 3:
        return
    _, list_id, task_id = parts
    due_day = date.fromisoformat(str(task["day"])[:10])
    body = {
        "title": task["title"],
        "notes": task.get("notes") or "",
        "status": "completed" if task.get("done") else "needsAction",
        "due": f"{due_day.isoformat()}T00:00:00.000Z",
    }
    r = httpx.patch(f"{TASKS_API}/lists/{list_id}/tasks/{task_id}", headers=_auth(token), json=body, timeout=20)
    if r.status_code not in (200, 403, 404, 410):
        r.raise_for_status()


def delete_google_task(token: str, gtask_ref: str) -> None:
    parts = gtask_ref.split(":", 2)
    if len(parts) != 3:
        return
    _, list_id, task_id = parts
    r = httpx.delete(f"{TASKS_API}/lists/{list_id}/tasks/{task_id}", headers=_auth(token), timeout=20)
    if r.status_code not in (200, 204, 403, 404, 410):
        r.raise_for_status()
