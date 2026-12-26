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


def _parse_iso_dt(raw: Any) -> Optional[datetime]:
    """Parse an RFC 3339 / ISO-8601 datetime string into a local timezone-aware datetime."""
    if not raw:
        return None
    s = str(raw).strip()
    if s.endswith(("Z", "z")):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.astimezone()
    return dt.astimezone()


def _parse_iso_date(raw: Any) -> Optional[date]:
    if not raw:
        return None
    try:
        return date.fromisoformat(str(raw).strip()[:10])
    except ValueError:
        return None


def event_body(task: Dict[str, Any], for_patch: bool = False) -> Dict[str, Any]:
    day = _parse_iso_date(task.get("day")) or date.today()
    end_day = _parse_iso_date(task.get("end_day")) or day
    if end_day < day:
        end_day = day
    all_day = bool(task.get("all_day"))

    if all_day:
        start_field: Dict[str, Any] = {"date": day.isoformat()}
        end_field: Dict[str, Any] = {"date": (end_day + timedelta(days=1)).isoformat()}
        if for_patch:
            # Google Calendar PATCH requires explicitly nulling the opposite key when switching types.
            start_field["dateTime"] = None
            end_field["dateTime"] = None
    else:
        start = _hours_to_datetime(day, float(task.get("start", 9.0)))
        end = _hours_to_datetime(end_day, float(task.get("end", 10.0)))
        if end <= start:
            end = start + timedelta(minutes=30)
        start_field = {"dateTime": start.isoformat()}
        end_field = {"dateTime": end.isoformat()}
        if for_patch:
            start_field["date"] = None
            end_field["date"] = None

    color_ids = {"teal": "2", "purple": "3", "orange": "6", "gray": "8", "blue": "9"}
    title = task["title"] + (" ✓" if task.get("done") else "")
    return {
        "summary": title,
        "description": (task.get("notes") or "") + "\n\nCreated with Arcadia study planner.",
        "start": start_field,
        "end": end_field,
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
    r = httpx.post(
        f"{CAL_API}/calendars/primary/events",
        headers=_auth(token),
        json=event_body(task, for_patch=False),
        timeout=20,
    )
    _check_google_response(r, "Google Calendar API")
    return r.json()["id"]


def update_event(token: str, event_id: str, task: Dict[str, Any], minimal: bool = False) -> Optional[str]:
    """PATCH an event. ``minimal`` (for events imported from Google) only touches title and time."""
    body = event_body(task, for_patch=True)
    if minimal:
        summary = task["title"] + (" ✓" if task.get("done") else "")
        body = {"summary": summary, "start": body["start"], "end": body["end"]}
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
    """Convert a Google Calendar event (timed, multi-day, or all-day) into local planner fields."""
    start_obj = ev.get("start") or {}
    end_obj = ev.get("end") or {}
    start_raw = start_obj.get("dateTime")
    end_raw = end_obj.get("dateTime")

    if start_raw:
        start = _parse_iso_dt(start_raw)
        if start is None:
            return None
        end = _parse_iso_dt(end_raw) if end_raw else None
        if end is None:
            end_date_only = _parse_iso_date(end_obj.get("date"))
            if end_date_only is not None:
                end = datetime(end_date_only.year, end_date_only.month, end_date_only.day).astimezone()
            else:
                end = start + timedelta(hours=1)
        if end <= start:
            end = start + timedelta(minutes=30)

        start_day = start.date()
        start_h = start.hour + start.minute / 60.0 + start.second / 3600.0

        # Exact midnight on a subsequent day belongs to the end (24:00) of the preceding day.
        if end.date() > start_day and end.hour == 0 and end.minute == 0 and end.second == 0:
            end_day = end.date() - timedelta(days=1)
            end_h = 24.0
        else:
            end_day = end.date()
            end_h = end.hour + end.minute / 60.0 + end.second / 3600.0

        start_h = round(max(0.0, min(23.75, start_h)), 2)
        if end_day == start_day:
            end_h = round(min(24.0, max(end_h, start_h + 0.25)), 2)
        else:
            end_h = round(max(0.25, min(24.0, end_h)), 2)

        return {
            "day": start_day,
            "end_day": end_day,
            "start": start_h,
            "end": end_h,
            "all_day": False,
        }

    # All-day event (single-day or multi-day period in Google Calendar; end.date is exclusive)
    start_day = _parse_iso_date(start_obj.get("date"))
    if start_day is not None:
        end_exclusive = _parse_iso_date(end_obj.get("date"))
        if end_exclusive is None and end_raw:
            end_dt = _parse_iso_dt(end_raw)
            if end_dt is not None:
                end_exclusive = end_dt.date() + timedelta(days=1)
        if end_exclusive is not None and end_exclusive > start_day:
            end_day = end_exclusive - timedelta(days=1)
        else:
            end_day = start_day
        return {
            "day": start_day,
            "end_day": end_day,
            "start": 0.0,
            "end": 24.0,
            "all_day": True,
        }
    return None


# ---------------------------------------------------------------- google tasks
def list_google_tasks_with_status(
    token: str, start_day: date, end_day: date
) -> tuple[List[Dict[str, Any]], bool, Optional[str]]:
    """Fetch Google Tasks across all task lists, returning (tasks, ok, error_message)."""
    lists: List[Dict[str, Any]] = []
    list_page_token = None
    try:
        while True:
            params: Dict[str, Any] = {"maxResults": "100"}
            if list_page_token:
                params["pageToken"] = list_page_token
            r = httpx.get(f"{TASKS_API}/users/@me/lists", headers=_auth(token), params=params, timeout=15)
            if r.status_code >= 400:
                try:
                    _check_google_response(r, "Google Tasks API")
                except OAuthError as exc:
                    return [], False, str(exc)
                return [], False, f"Google Tasks API error ({r.status_code})"
            data = r.json() or {}
            lists.extend(data.get("items") or [])
            list_page_token = data.get("nextPageToken")
            if not list_page_token:
                break
    except Exception as exc:
        return [], False, f"Google Tasks sync error: {exc}"

    if not lists:
        lists = [{"id": "@default"}]

    out: List[Dict[str, Any]] = []
    first_err: Optional[str] = None
    for tlist in lists:
        list_id = tlist.get("id")
        if not list_id:
            continue
        encoded_list = urllib.parse.quote(str(list_id), safe="")
        page_token = None
        while True:
            params = {
                "maxResults": "100",
                "showCompleted": "true",
                "showHidden": "true",
            }
            if page_token:
                params["pageToken"] = page_token
            try:
                tr = httpx.get(f"{TASKS_API}/lists/{encoded_list}/tasks", headers=_auth(token), params=params, timeout=20)
                if tr.status_code >= 400:
                    if first_err is None:
                        try:
                            _check_google_response(tr, "Google Tasks API")
                        except OAuthError as exc:
                            first_err = str(exc)
                    break
                data = tr.json() or {}
            except Exception as exc:
                if first_err is None:
                    first_err = f"Google Tasks sync error: {exc}"
                break
            for item in data.get("items") or []:
                if item.get("deleted") or not (item.get("title") or "").strip():
                    continue
                parsed = parse_google_task(item, str(list_id), start_day, end_day)
                if parsed is not None:
                    out.append(parsed)
            page_token = data.get("nextPageToken")
            if not page_token:
                break
    return out, (first_err is None), first_err


def list_google_tasks(token: str, start_day: date, end_day: date) -> List[Dict[str, Any]]:
    """Fetch Google Tasks across the user's task lists."""
    tasks, _, _ = list_google_tasks_with_status(token, start_day, end_day)
    return tasks


def parse_google_task(item: Dict[str, Any], list_id: str, start_day: date, end_day: date) -> Optional[Dict[str, Any]]:
    """Normalize a Google Task resource into an Arcadia planner task payload."""
    task_id = item.get("id")
    title = (item.get("title") or "").strip()
    if not task_id or not title:
        return None
    due_raw = item.get("due")
    done = item.get("status") == "completed"
    day = date.today()
    start_h, end_h = 0.0, 24.0
    all_day = True

    if due_raw:
        due_str = str(due_raw).strip()
        # Google Tasks due dates are typically midnight UTC (date-only); treat them as all-day tasks.
        if "T00:00:00" in due_str or "T" not in due_str:
            day = _parse_iso_date(due_str) or date.today()
            all_day = True
            start_h, end_h = 0.0, 24.0
        else:
            local_dt = _parse_iso_dt(due_str)
            if local_dt is not None:
                day = local_dt.date()
                if local_dt.hour or local_dt.minute:
                    start_h = round(max(0.0, min(23.75, local_dt.hour + local_dt.minute / 60.0)), 2)
                    end_h = round(min(24.0, max(start_h + 0.25, start_h + 1.0)), 2)
                    all_day = False
            else:
                day = _parse_iso_date(due_str) or date.today()
    else:
        # Undated task: keep active tasks visible on today; completed undated tasks use updated date.
        if not done:
            day = date.today()
        else:
            upd = _parse_iso_dt(item.get("updated"))
            day = upd.date() if upd is not None else (_parse_iso_date(item.get("updated")) or date.today())
        all_day = True
        start_h, end_h = 0.0, 24.0

    if not (start_day <= day < end_day):
        return None
    return {
        "gcal_event_id": f"gtask:{list_id}:{task_id}",
        "title": title,
        "notes": item.get("notes") or "",
        "day": day,
        "end_day": day,
        "start": start_h,
        "end": end_h,
        "all_day": all_day,
        "done": done,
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
    el = urllib.parse.quote(list_id, safe="")
    et = urllib.parse.quote(task_id, safe="")
    r = httpx.patch(f"{TASKS_API}/lists/{el}/tasks/{et}", headers=_auth(token), json=body, timeout=20)
    if r.status_code not in (200, 404, 410):
        _check_google_response(r, "Google Tasks API")


def delete_google_task(token: str, gtask_ref: str) -> None:
    parts = gtask_ref.split(":", 2)
    if len(parts) != 3:
        return
    _, list_id, task_id = parts
    el = urllib.parse.quote(list_id, safe="")
    et = urllib.parse.quote(task_id, safe="")
    r = httpx.delete(f"{TASKS_API}/lists/{el}/tasks/{et}", headers=_auth(token), timeout=20)
    if r.status_code not in (200, 204, 404, 410):
        _check_google_response(r, "Google Tasks API")
