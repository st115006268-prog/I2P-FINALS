"""Study planner — to-do list + Day/Week/Month calendar synced with Google Calendar.

Fixes vs. v1: the calendar now shows the full day (00:00–24:00) and the task
dialog lets you pick any date, any start/end hour and minute (5-minute steps).
"""
from __future__ import annotations

import asyncio
import calendar as pycal
import json
from datetime import date, datetime, timedelta
from typing import Callable, Optional

import flet as ft

from core import google
from core.config import google_client_id, google_client_secret, google_configured
from styles import C, TASK_CATEGORIES, WHITE
from pages.app import APP
from pages.backend import client, state
from pages.components import (
    card, confirm, danger_button, dialog, dropdown, fmt_hours, ghost_button, icon_button, page_header,
    primary_button, secondary_button, segmented, soft_button, text_field, txt,
)
from pages.sidebar import build_sidebar, refresh_all_sidebars

HOUR_H = 52          # pixel height of one hour in the day/week grid
TIME_COL_W = 58
TODO_W = 400
GRID_VIEW_H = 640    # visible height of the scrollable 24h grid
DAY_NAMES = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]

HOUR_OPTIONS = [(str(h), f"{h:02d}") for h in range(24)]
END_HOUR_OPTIONS = [(str(h), f"{h:02d}") for h in range(25)]
MINUTE_OPTIONS = [(str(m), f"{m:02d}") for m in range(0, 60, 5)]


def _split(h: float, is_end: bool = False) -> tuple[int, int]:
    h = max(0.0, min(24.0, float(h)))
    whole = int(h)
    minutes = int(round((h - whole) * 60 / 5) * 5)
    if minutes >= 60:
        whole, minutes = whole + 1, 0
    if is_end:
        if whole >= 24:
            return 24, 0
        return whole, minutes
    if whole >= 24:
        return 23, 55
    return whole, minutes


def _task_end_day(task: dict) -> date:
    d = task["day"]
    ed = task.get("end_day") or d
    return ed if ed >= d else d


def _task_covers_day(task: dict, d: date) -> bool:
    return task["day"] <= d <= _task_end_day(task)


def _task_day_slice(task: dict, d: date) -> tuple[bool, float, float]:
    """Return (show_in_all_day_bar, start_h, end_h) for how ``task`` renders on day ``d``."""
    if task.get("all_day"):
        return True, 0.0, 24.0
    start_d, end_d = task["day"], _task_end_day(task)
    if start_d == end_d:
        return False, float(task["start"]), float(task["end"])
    if start_d < d < end_d:
        return True, 0.0, 24.0
    if d == start_d:
        return False, float(task["start"]), 24.0
    return False, 0.0, float(task["end"])


def _format_task_when(task: dict, today: date) -> str:
    start_d, end_d = task["day"], _task_end_day(task)
    all_day = bool(task.get("all_day"))
    if all_day:
        if end_d > start_d:
            return f"{start_d.strftime('%b %d')} – {end_d.strftime('%b %d')} · All day"
        if start_d != today:
            return f"{start_d.strftime('%a, %b ')}{start_d.day} · All day"
        return "All day"
    if end_d > start_d:
        return f"{start_d.strftime('%b %d')} {fmt_hours(task['start'])} – {end_d.strftime('%b %d')} {fmt_hours(task['end'])}"
    when = f"{fmt_hours(task['start'])} – {fmt_hours(task['end'])}"
    if start_d != today:
        when = start_d.strftime("%a, %b ") + str(start_d.day) + " · " + when
    return when


# ---------------------------------------------------------------- task dialog (also used by the AI chat)
def open_task_dialog(task: Optional[dict] = None, day: Optional[date] = None, start: float = 9.0,
                     title: str = "", notes: str = "", on_saved: Optional[Callable[[], None]] = None) -> None:
    editing = task is not None
    if editing:
        day = task["day"]
        end_day = _task_end_day(task)
        all_day = bool(task.get("all_day"))
        start = 9.0 if all_day else float(task["start"])
        end = 10.0 if all_day else float(task["end"])
        title = task["title"]
        notes = task.get("notes", "")
    else:
        day = day or date.today()
        end_day = day
        all_day = False
        end = min(24.0, start + 1.0)

    st = {"day": day, "end_day": end_day}
    title_f = text_field("Task title", title, "e.g. Practice calculus problems", autofocus=not editing)
    notes_f = text_field("Notes (optional)", notes, multiline=True, min_lines=2, max_lines=5)
    day_label = txt("", 13.5, C.INK, ft.FontWeight.W_600)
    end_day_label = txt("", 13.5, C.INK, ft.FontWeight.W_600)

    sh, sm = _split(start, is_end=False)
    eh, em = _split(end, is_end=True)
    start_h = dropdown("Start hour", str(sh), HOUR_OPTIONS, width=110)
    start_m = dropdown("Min", str(sm), MINUTE_OPTIONS, width=90)
    end_h = dropdown("End hour", str(eh), END_HOUR_OPTIONS, width=110)
    end_m = dropdown("Min", str(em), MINUTE_OPTIONS, width=90)
    color_dd = dropdown("Category", task.get("color", "teal") if editing else "teal",
                        [c for c in TASK_CATEGORIES if c[0] != "blue" or (editing and task.get("color") == "blue")],
                        width=220)
    error = txt("", 12.5, C.DANGER, visible=False)
    all_day_cb = ft.Checkbox(label="All-day event", value=all_day, active_color=C.PRIMARY)
    done_cb = ft.Checkbox(label="Completed", value=bool(task.get("done")) if editing else False,
                          active_color=C.PRIMARY)

    def show_days():
        d = st["day"]
        ed = st["end_day"]
        day_label.value = ("Today · " if d == date.today() else "") + d.strftime("%a, %d %b %Y")
        end_day_label.value = ("Same day · " if ed == d else "") + ed.strftime("%a, %d %b %Y")

    show_days()

    def on_start_date(e):
        val = e.control.value
        if isinstance(val, datetime):
            val = val.date()
        if isinstance(val, date):
            delta = st["end_day"] - st["day"]
            st["day"] = val
            if delta.days <= 0 or st["end_day"] < val:
                st["end_day"] = val
            show_days()
            try:
                day_label.update()
                end_day_label.update()
            except Exception:
                pass

    def on_end_date(e):
        val = e.control.value
        if isinstance(val, datetime):
            val = val.date()
        if isinstance(val, date):
            st["end_day"] = max(st["day"], val)
            show_days()
            try:
                end_day_label.update()
            except Exception:
                pass

    start_picker = ft.DatePicker(
        value=datetime(day.year, day.month, day.day),
        first_date=datetime(date.today().year - 1, 1, 1),
        last_date=datetime(date.today().year + 2, 12, 31),
        on_change=on_start_date,
    )
    end_picker = ft.DatePicker(
        value=datetime(end_day.year, end_day.month, end_day.day),
        first_date=datetime(date.today().year - 1, 1, 1),
        last_date=datetime(date.today().year + 2, 12, 31),
        on_change=on_end_date,
    )

    def quick(minutes: int):
        def handler(_):
            s = int(start_h.value or 9) + int(start_m.value or 0) / 60
            e_ = min(24.0, s + minutes / 60)
            h, m = _split(e_, is_end=True)
            end_h.value, end_m.value = str(h), str(m)
            try:
                end_h.update()
                end_m.update()
            except Exception:
                pass
        return handler

    time_section = ft.Column(
        [
            ft.Row([start_h, txt(":", 18, C.MUTED), start_m, ft.Container(width=8), txt("→", 16, C.MUTED),
                    ft.Container(width=8), end_h, txt(":", 18, C.MUTED), end_m],
                   spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Row([txt("Duration:", 12.5, C.MUTED)] + [
                ft.Container(content=txt(lbl, 12.5, C.PRIMARY_TEXT, ft.FontWeight.W_600), bgcolor=C.PRIMARY_SOFT,
                             border_radius=8, padding=ft.Padding.symmetric(horizontal=10, vertical=5), ink=True,
                             on_click=quick(mins))
                for lbl, mins in (("25 min", 25), ("30 min", 30), ("45 min", 45), ("1 h", 60), ("1.5 h", 90),
                                  ("2 h", 120), ("3 h", 180))
            ], spacing=6, wrap=True),
        ],
        spacing=10,
        visible=not all_day,
    )

    def toggle_all_day(e):
        time_section.visible = not bool(e.control.value)
        try:
            time_section.update()
        except Exception:
            pass

    all_day_cb.on_change = toggle_all_day

    def save(_):
        name = (title_f.value or "").strip()
        is_all_day = bool(all_day_cb.value)
        if not name:
            title_f.error_text = "Please enter a title"
            title_f.update()
            return
        if is_all_day:
            s, e_ = 0.0, 24.0
        else:
            s = int(start_h.value or 9) + int(start_m.value or 0) / 60
            e_ = int(end_h.value or 10) + int(end_m.value or 0) / 60
            if e_ > 24:
                e_ = 24.0
            if st["end_day"] == st["day"] and e_ <= s:
                error.value = "End time must be after the start time."
                error.visible = True
                error.update()
                return
        try:
            if editing:
                client.api_update_task(
                    task["id"], title=name, day=st["day"], end_day=st["end_day"],
                    start=s, end=e_, all_day=is_all_day,
                    color=color_dd.value, notes=notes_f.value or "", done=bool(done_cb.value),
                )
            else:
                client.api_create_task(
                    name, st["day"], s, e_, color_dd.value, notes_f.value or "",
                    all_day=is_all_day, end_day=st["end_day"],
                )
        except Exception as exc:
            error.value = str(exc)
            error.visible = True
            error.update()
            return
        APP.close_dialog()
        when_str = "All day" if is_all_day else f"{fmt_hours(s)}–{fmt_hours(e_)}"
        date_str = (f"{st['day'].strftime('%d %b')}–{st['end_day'].strftime('%d %b')}"
                    if st["end_day"] > st["day"] else st["day"].strftime("%a %d %b"))
        APP.toast(f"“{name}” {'updated' if editing else 'added'} · {date_str} {when_str}", kind="success")
        if on_saved:
            on_saved()
        elif APP.route == "/studyplanner":
            APP.reload()
        APP.sync_calendar_in_background(on_done=lambda r: APP.reload() if r.get("changed") and
                                        APP.route == "/studyplanner" else None)

    def delete(_):
        APP.close_dialog()

        def do():
            client.api_delete_task(task["id"])
            APP.toast("Task deleted.", kind="success")
            if on_saved:
                on_saved()
            elif APP.route == "/studyplanner":
                APP.reload()
            APP.sync_calendar_in_background()

        confirm("Delete task?", f"“{task['title']}” will be removed"
                + (" from Arcadia and Google Calendar." if task.get("gcal_event_id") else "."), "Delete", do)

    def start_timer(_):
        from pages.timer_engine import ENGINE

        APP.close_dialog()
        ENGINE.label = (title_f.value or "").strip() or ENGINE.label
        ENGINE.set_phase("focus")
        ENGINE.start()
        APP.go("/studytimer")

    content = ft.Column(
        [
            title_f,
            ft.Row([
                ft.Icon(ft.Icons.EVENT, size=18, color=C.PRIMARY_TEXT),
                txt("Start:", 12.5, C.MUTED),
                day_label,
                ft.Container(expand=True),
                secondary_button("Start date", lambda _: APP.page.show_dialog(start_picker),
                                 icon=ft.Icons.EDIT_CALENDAR, height=34),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Row([
                ft.Icon(ft.Icons.EVENT_REPEAT, size=18, color=C.MUTED),
                txt("End:", 12.5, C.MUTED),
                end_day_label,
                ft.Container(expand=True),
                secondary_button("End date", lambda _: APP.page.show_dialog(end_picker),
                                 icon=ft.Icons.DATE_RANGE, height=34),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            all_day_cb,
            time_section,
            color_dd,
            notes_f,
            done_cb if editing else ft.Container(),
            error,
        ],
        spacing=10,
        tight=True,
        scroll=ft.ScrollMode.AUTO,
    )
    actions: list[ft.Control] = [ghost_button("Cancel", lambda _: APP.close_dialog()),
                                 primary_button("Save" if editing else "Add task", save)]
    if editing:
        actions = [ghost_button("Delete", delete, icon=ft.Icons.DELETE_OUTLINE),
                   ghost_button("Focus on this", start_timer, icon=ft.Icons.TIMER_OUTLINED),
                   ft.Container(expand=True)] + actions
    if editing and task.get("source") == "gcal":
        is_gtask = str(task.get("gcal_event_id") or "").startswith("gtask:")
        banner_msg = (
            "Imported from Google Tasks — Google's Tasks API only exposes the due date (not the clock time). "
            "Any time you set here is preserved in Arcadia; for automatic time syncing, create a Google Calendar Event."
            if is_gtask else
            "Imported from Google Calendar — title and time changes are sent back to Google on the "
            "next sync. Deleting it here also deletes the Google event."
        )
        content.controls.insert(0, ft.Container(
            bgcolor=C.PRIMARY_SOFT, border_radius=8, padding=10,
            content=txt(banner_msg, 12, C.TEXT)))
    APP.show_dialog(dialog("Edit task" if editing else "New task", content, actions, width=560,
                           icon=ft.Icons.EDIT_CALENDAR if editing else ft.Icons.ADD_TASK))


# ---------------------------------------------------------------- google account & calendar connection dialog
def open_google_calendar_dialog(on_changed: Optional[Callable[[], None]] = None) -> None:
    """Two-step dialog: (1) Connect Google Account -> (2) Connect Google Calendar & Sync events/tasks."""
    try:
        client.api_google_status()
    except Exception:
        pass

    cur_cid = google_client_id()
    cur_sec = google_client_secret()
    cid_field = text_field(
        "Google OAuth Client ID",
        "" if "your-client-id" in cur_cid else cur_cid,
        "123456-abcdef.apps.googleusercontent.com",
        expand=True,
    )
    sec_field = text_field(
        "Google OAuth Client Secret",
        "" if cur_sec == "your-client-secret" else cur_sec,
        "GOCSPX-...",
        password=True,
        can_reveal_password=True,
        expand=True,
    )
    status_line = txt("", 12.5, C.PRIMARY_TEXT, visible=False)
    error_line = txt("", 12.5, C.DANGER, visible=False)
    enable_api_box = ft.Container(
        visible=False,
        padding=12,
        border_radius=10,
        bgcolor=C.WARNING_SOFT,
        content=ft.Column(
            [
                txt("One-time Google Cloud step: enable the Google Calendar API (and optionally Google Tasks API) "
                    "on your project, then click Sync now.", 12.5, C.INK, ft.FontWeight.W_600),
                ft.Row(
                    [
                        primary_button(
                            "Enable Google Calendar API",
                            lambda _: APP.page.run_task(APP.open_url, google.calendar_api_enable_url()),
                            icon=ft.Icons.OPEN_IN_NEW,
                            height=36,
                        ),
                        secondary_button(
                            "Enable Google Tasks API",
                            lambda _: APP.page.run_task(APP.open_url, google.tasks_api_enable_url()),
                            icon=ft.Icons.OPEN_IN_NEW,
                            height=36,
                        ),
                    ],
                    spacing=8,
                ),
            ],
            spacing=8,
            tight=True,
        ),
    )
    step1_holder = ft.Container()
    step2_holder = ft.Container()
    oauth_icon = ft.Icon(ft.Icons.CHECK_CIRCLE, size=18, color=C.PRIMARY_TEXT)
    oauth_status_txt = txt("Configured ✓", 12, C.MUTED)
    toggle_btn_holder = ft.Container()
    oauth_form = ft.Column(
        visible=not google_configured(),
        spacing=10,
        tight=True,
    )
    oauth_header_holder = ft.Container(
        padding=12,
        border_radius=12,
        bgcolor=C.SURFACE_2,
        border=ft.Border.all(1, C.BORDER),
        content=ft.Column(
            [
                ft.Row(
                    [
                        oauth_icon,
                        ft.Column(
                            [
                                txt("Google OAuth client", 13.5, C.INK, ft.FontWeight.W_600),
                                oauth_status_txt,
                            ],
                            spacing=1,
                            tight=True,
                            expand=True,
                        ),
                        toggle_btn_holder,
                    ],
                    spacing=10,
                ),
                oauth_form,
            ],
            spacing=8,
            tight=True,
        ),
    )

    def notify_changed() -> None:
        refresh_all_sidebars()
        if on_changed is not None:
            try:
                on_changed()
            except Exception:
                pass

    def set_msg(status: str = "", err: str = "", show_enable_api: bool = False) -> None:
        status_line.value = status
        status_line.visible = bool(status)
        error_line.value = err
        error_line.visible = bool(err)
        combined = f"{status} {err}".lower()
        enable_api_box.visible = show_enable_api or ("not enabled yet" in combined) or ("403" in combined)
        try:
            APP.page.update()
        except Exception:
            pass

    async def import_json(_=None) -> None:
        try:
            files = await APP.file_picker().pick_files(
                dialog_title="Select Google client_secret.json",
                allow_multiple=False,
                allowed_extensions=["json"],
                file_type=ft.FilePickerFileType.CUSTOM,
            )
        except Exception as exc:
            set_msg(err=f"Could not open file picker: {exc}")
            return
        if not files or not getattr(files[0], "path", None):
            return
        try:
            raw = json.load(open(files[0].path, "r", encoding="utf-8"))
            block = raw.get("installed") or raw.get("web") or raw
            cid = (block.get("client_id") or "").strip()
            sec = (block.get("client_secret") or "").strip()
            if not cid or not sec:
                raise ValueError("JSON file does not contain client_id and client_secret.")
            cid_field.value = cid
            sec_field.value = sec
            save_oauth()
        except Exception as exc:
            set_msg(err=f"Invalid JSON file: {exc}")

    def save_oauth(_=None) -> bool:
        cid = (cid_field.value or "").strip()
        sec = (sec_field.value or "").strip()
        try:
            client.api_save_google_oauth(cid, sec)
        except Exception as exc:
            set_msg(err=str(exc))
            return False
        oauth_form.visible = False
        set_msg(status="Google OAuth credentials saved ✓")
        render_steps()
        return True

    def ensure_oauth_ready() -> bool:
        if google_configured() and not oauth_form.visible:
            return True
        if (cid_field.value or "").strip() and (sec_field.value or "").strip():
            return save_oauth()
        oauth_form.visible = True
        set_msg(err="Please enter your Google OAuth Client ID and Client Secret (or import client_secret.json) first.")
        render_steps()
        return False

    async def do_connect_account(_=None) -> None:
        if not ensure_oauth_ready():
            return
        set_msg(status="Browser opened — choose your Google account to connect…")
        try:
            hint = state.GOOGLE.get("google_email") or (
                state.USER.get("email") if "@" in (state.USER.get("email") or "") else None
            )
            token = await asyncio.to_thread(
                google.run_oauth_flow,
                google.SCOPES_LOGIN,
                hint,
            )
            await asyncio.to_thread(client.api_google_connect, token)
        except google.OAuthCancelled:
            set_msg(err="Google account sign-in was cancelled.")
            return
        except Exception as exc:
            set_msg(err=str(exc))
            return
        email = state.GOOGLE.get("google_email") or "Google account"
        set_msg(status=f"Step 1 complete: connected to {email}. Now click Step 2 to connect Google Calendar.")
        render_steps()
        notify_changed()

    async def do_connect_calendar(_=None) -> None:
        if not ensure_oauth_ready():
            return
        set_msg(status="Browser opened — grant Arcadia access to your Google Calendar & Tasks…")
        try:
            scopes = google.SCOPES_LOGIN + google.SCOPES_CALENDAR_AND_TASKS
            hint = state.GOOGLE.get("google_email") or (
                state.USER.get("email") if "@" in (state.USER.get("email") or "") else None
            )
            token = await asyncio.to_thread(
                google.run_oauth_flow,
                scopes,
                hint,
            )
            await asyncio.to_thread(client.api_google_connect, token)
        except google.OAuthCancelled:
            set_msg(err="Google Calendar connection was cancelled.")
            return
        except Exception as exc:
            set_msg(err=str(exc))
            return
        if not state.GOOGLE.get("calendar_connected"):
            set_msg(err="Calendar permission was not granted on Google's consent screen. Please tick the calendar box.")
            render_steps()
            return
        set_msg(status="Google Calendar connected! Syncing events and tasks with your Study Planner…")
        render_steps()
        notify_changed()
        await do_sync_now()

    async def do_sync_now(_=None) -> None:
        set_msg(status="Syncing events and tasks with Google Calendar…")
        try:
            report = await asyncio.to_thread(client.api_google_sync)
        except Exception as exc:
            set_msg(err=f"Sync failed: {exc}")
            return
        pulled = report.get("pulled", 0)
        pushed = report.get("pushed", 0)
        updated = report.get("updated", 0)
        removed = report.get("removed", 0)
        if report.get("errors"):
            set_msg(
                status=f"Synced ({pulled} imported · {pushed} sent · {updated} updated · {removed} removed).",
                err=report["errors"][0],
            )
            APP.toast(report["errors"][0], kind="warning", title="Calendar sync warning", duration=10)
        else:
            set_msg(status=f"Synced ✓ — {pulled} imported from Google · {pushed} sent · "
                           f"{updated} updated · {removed} removed.")
            APP.toast(
                f"{pulled} imported · {pushed} sent · {updated} updated · {removed} removed",
                kind="success",
                title="Google Calendar synced",
            )
        notify_changed()

    def do_disconnect(_=None) -> None:
        try:
            client.api_google_disconnect()
        except Exception as exc:
            set_msg(err=str(exc))
            return
        set_msg(status="Disconnected from Google Account & Calendar. Local planner tasks were kept.")
        render_steps()
        notify_changed()

    def toggle_oauth_box(_=None) -> None:
        oauth_form.visible = not oauth_form.visible
        render_steps()

    oauth_form.controls = [
        txt("Paste your Desktop OAuth 2.0 Client ID & Secret from Google Cloud Console (APIs & Services → "
            "Credentials), or import the downloaded client_secret.json file.", 12.5, C.MUTED),
        ft.Row([cid_field]),
        ft.Row([sec_field]),
        ft.Row(
            [
                secondary_button("Import client_secret.json",
                                 lambda _: APP.page.run_task(import_json),
                                 icon=ft.Icons.UPLOAD_FILE, height=36),
                primary_button("Save keys", save_oauth, icon=ft.Icons.SAVE_OUTLINED, height=36),
                ghost_button(
                    "Google Cloud Console",
                    lambda _: APP.page.run_task(
                        APP.open_url, "https://console.cloud.google.com/apis/credentials"
                    ),
                    icon=ft.Icons.OPEN_IN_NEW,
                    height=36,
                ),
            ],
            spacing=8,
        ),
    ]

    def render_steps() -> None:
        g = state.GOOGLE
        configured = google_configured()
        acct_email = g.get("google_email")
        acct_ok = bool(acct_email)
        cal_ok = bool(g.get("calendar_connected"))

        oauth_icon.icon = ft.Icons.CHECK_CIRCLE if configured else ft.Icons.KEY
        oauth_icon.color = C.PRIMARY if configured else C.WARNING
        oauth_status_txt.value = "Configured ✓" if configured else "Client ID & Secret required (one-time setup)"
        toggle_btn_holder.content = ghost_button(
            "Hide" if oauth_form.visible else ("Edit keys" if configured else "Set keys"),
            toggle_oauth_box,
            height=34,
        )

        # Step 1 card: Google Account
        step1_holder.content = ft.Container(
            padding=14,
            border_radius=12,
            bgcolor=C.PRIMARY_FAINT if acct_ok else C.SURFACE,
            border=ft.Border.all(1, C.PRIMARY_BORDER if acct_ok else C.BORDER),
            content=ft.Row(
                [
                    ft.Container(
                        width=32, height=32, border_radius=16,
                        bgcolor=C.PRIMARY if acct_ok else C.CHIP,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Icon(ft.Icons.CHECK, size=16, color=WHITE) if acct_ok
                        else txt("1", 13, C.INK, ft.FontWeight.W_700),
                    ),
                    ft.Column(
                        [
                            txt("Step 1 · Connect Google Account", 14, C.INK, ft.FontWeight.W_600),
                            txt(f"Connected as {acct_email}" if acct_ok
                                else "Sign in with your Google account so Arcadia knows which account to use.",
                                12.5, C.PRIMARY if acct_ok else C.MUTED),
                        ],
                        spacing=2,
                        tight=True,
                        expand=True,
                    ),
                    (secondary_button("Switch account", lambda _: APP.page.run_task(do_connect_account),
                                      icon=ft.Icons.PERSON_OUTLINE, height=38)
                     if acct_ok else
                     primary_button("Connect Google Account", lambda _: APP.page.run_task(do_connect_account),
                                    icon=ft.Icons.ACCOUNT_CIRCLE_OUTLINED, height=38)),
                ],
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        )

        # Step 2 card: Google Calendar & Tasks
        if cal_ok:
            step2_actions = ft.Row(
                [
                    primary_button("Sync now", lambda _: APP.page.run_task(do_sync_now),
                                   icon=ft.Icons.SYNC, height=38),
                    danger_button("Disconnect", do_disconnect, height=38),
                ],
                spacing=8,
                tight=True,
            )
            step2_sub = "Connected · Google Calendar events & tasks sync live with your Study Planner."
        else:
            step2_actions = primary_button(
                "Connect Google Calendar",
                lambda _: APP.page.run_task(do_connect_calendar),
                icon=ft.Icons.EVENT_AVAILABLE,
                height=38,
            )
            step2_sub = ("Grant calendar & tasks permission to pull your Google events and tasks into the planner."
                         if acct_ok else
                         "Connects your Google Account and Google Calendar & Tasks in one flow.")

        step2_holder.content = ft.Container(
            padding=14,
            border_radius=12,
            bgcolor=C.PRIMARY_FAINT if cal_ok else C.SURFACE,
            border=ft.Border.all(1, C.PRIMARY_BORDER if cal_ok else C.BORDER),
            content=ft.Row(
                [
                    ft.Container(
                        width=32, height=32, border_radius=16,
                        bgcolor=C.PRIMARY if cal_ok else C.CHIP,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Icon(ft.Icons.CHECK, size=16, color=WHITE) if cal_ok
                        else txt("2", 13, C.INK, ft.FontWeight.W_700),
                    ),
                    ft.Column(
                        [
                            txt("Step 2 · Connect Google Calendar & Tasks", 14, C.INK, ft.FontWeight.W_600),
                            txt(step2_sub, 12.5, C.PRIMARY_TEXT if cal_ok else C.MUTED),
                        ],
                        spacing=2,
                        tight=True,
                        expand=True,
                    ),
                    step2_actions,
                ],
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        )
        try:
            APP.page.update()
        except Exception:
            pass

    render_steps()
    body = ft.Column(
        [
            txt("Connect your Google Account and Google Calendar to automatically import your Google Calendar events "
                "and tasks into the Study Planner, and sync your planned study sessions both ways.", 13, C.MUTED),
            oauth_header_holder,
            step1_holder,
            step2_holder,
            status_line,
            error_line,
            enable_api_box,
        ],
        spacing=12,
        tight=True,
    )
    APP.show_dialog(
        dialog(
            "Google Account & Calendar Sync",
            body,
            [ghost_button("Close", lambda _: APP.close_dialog())],
            width=620,
            icon=ft.Icons.EVENT_AVAILABLE,
        )
    )


# ---------------------------------------------------------------- page
class PlannerPage:
    def __init__(self, page: ft.Page):
        self.page = page
        self.today = date.today()
        self.tab = "today"
        self.view = "week"
        self.anchor = self.today
        self.tasks: list[dict] = []
        self.root = ft.Container(expand=True)
        self.grid_scroll: Optional[ft.Column] = None
        self._did_initial_scroll = False
        try:
            client.api_google_status()
        except Exception:
            pass
        self.reload_tasks()
        APP.on_calendar_synced.append(self._on_external_sync)

    def _on_external_sync(self, report: dict) -> None:
        if APP.route == "/studyplanner":
            self.refresh(reload=True)

    def reload_tasks(self) -> None:
        try:
            self.tasks = client.api_get_tasks()
        except Exception as exc:
            self.tasks = []
            APP.toast(str(exc), kind="error")

    def refresh(self, reload: bool = True) -> None:
        if reload:
            self.reload_tasks()
        self.render()
        try:
            self.page.update()
        except Exception:
            pass

    # ------------------------------------------------------------ actions
    def toggle(self, task: dict) -> None:
        try:
            client.api_update_task(task["id"], done=not task["done"])
        except Exception as exc:
            APP.toast(str(exc), kind="error")
            return
        self.refresh()
        APP.sync_calendar_in_background()

    def add_task(self, day: Optional[date] = None, start: float = 9.0) -> None:
        open_task_dialog(day=day or self.anchor, start=start, on_saved=self.refresh)

    def edit_task(self, task: dict) -> None:
        open_task_dialog(task=task, on_saved=self.refresh)

    def suggest(self, _=None) -> None:
        try:
            t = client.api_suggest_task()
        except Exception as exc:
            APP.toast(str(exc), kind="error")
            return
        self.anchor = t["day"]
        self.refresh()
        APP.toast(f"Scheduled “{t['title']}” on {t['day'].strftime('%a')} {fmt_hours(t['start'])}–"
                  f"{fmt_hours(t['end'])}", kind="success", title="AI suggestion")
        APP.sync_calendar_in_background()

    async def connect_calendar(self, _=None) -> None:
        if not google_configured():
            open_google_calendar_dialog(on_changed=self.refresh)
            return
        APP.toast("A browser window opened — allow Arcadia to manage your calendar events.", title="Google Calendar",
                  duration=8)
        try:
            scopes = google.SCOPES_LOGIN + google.SCOPES_CALENDAR_AND_TASKS
            hint = state.GOOGLE.get("google_email") or (
                state.USER.get("email") if "@" in (state.USER.get("email") or "") else None
            )
            token = await asyncio.to_thread(
                google.run_oauth_flow,
                scopes,
                hint,
            )
            await asyncio.to_thread(client.api_google_connect, token)
        except google.OAuthCancelled:
            APP.toast("Calendar connection cancelled.", kind="warning")
            return
        except Exception as exc:
            APP.toast(str(exc), kind="error", title="Could not connect")
            return
        if not state.GOOGLE.get("calendar_connected"):
            APP.toast("Calendar permission was not granted. Tick the calendar checkbox on Google's screen.",
                      kind="warning", duration=8)
            return
        refresh_all_sidebars()
        APP.toast("Google Calendar connected. Syncing events and tasks now…", kind="success")
        APP.sync_calendar_in_background(on_done=lambda r: self.refresh(), silent=False)
        self.refresh(reload=False)

    def sync_now(self, _=None) -> None:
        APP.toast("Syncing events and tasks with Google Calendar…", duration=2)
        APP.sync_calendar_in_background(silent=False)

    # ------------------------------------------------------------ to-do
    def checkbox(self, task: dict) -> ft.Container:
        done = task["done"]
        return ft.Container(
            width=22, height=22, border_radius=6,
            bgcolor=C.PRIMARY if done else C.SURFACE,
            border=ft.Border.all(1.3, C.PRIMARY if done else C.INPUT_BORDER),
            alignment=ft.Alignment.CENTER,
            on_click=lambda _, t=task: self.toggle(t),
            tooltip="Mark as done" if not done else "Mark as not done",
            content=ft.Icon(ft.Icons.CHECK, size=15, color=WHITE) if done else None,
        )

    def todo_item(self, task: dict) -> ft.Container:
        p = C.task(task["color"])
        when = _format_task_when(task, self.today)
        badges: list[ft.Control] = []
        if task.get("source") == "gcal":
            badges.append(ft.Icon(ft.Icons.EVENT, size=14, color=p["dot"], tooltip="From Google Calendar"))
        elif task.get("synced"):
            badges.append(ft.Icon(ft.Icons.CLOUD_DONE_OUTLINED, size=14, color=C.SUBTLE, tooltip="Synced to Google"))
        return ft.Container(
            bgcolor=C.SURFACE, border_radius=12, border=ft.Border.all(1, C.BORDER),
            padding=ft.Padding.only(left=14, right=8, top=10, bottom=10),
            opacity=0.6 if task["done"] else 1,
            ink=True,
            on_click=lambda _, t=task: self.edit_task(t),
            content=ft.Row([
                self.checkbox(task),
                ft.Column([
                    txt(task["title"], 14.5, C.INK, ft.FontWeight.W_500, max_lines=2,
                        style=ft.TextStyle(decoration=ft.TextDecoration.LINE_THROUGH) if task["done"] else None),
                    ft.Row([txt(when, 12.5, C.MUTED, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)] + badges,
                           spacing=6),
                ], spacing=2, expand=True),
                ft.Container(width=8, height=8, border_radius=4, bgcolor=p["dot"]),
                icon_button(ft.Icons.PLAY_CIRCLE_OUTLINE, lambda _, t=task: self.focus_on(t), "Start focus timer",
                            size=32, icon_size=18),
            ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        )

    def focus_on(self, task: dict) -> None:
        from pages.timer_engine import ENGINE

        ENGINE.label = task["title"]
        ENGINE.set_phase("focus")
        ENGINE.start()
        APP.go("/studytimer")

    def build_todo(self) -> ft.Container:
        key = lambda t: (t["day"], 0 if t.get("all_day") else 1, t["start"])
        if self.tab == "today":
            shown = sorted([t for t in self.tasks if _task_covers_day(t, self.today)], key=key)
        elif self.tab == "upcoming":
            shown = sorted([t for t in self.tasks if t["day"] > self.today and not t["done"]], key=key)[:30]
        else:
            shown = sorted([t for t in self.tasks if t["done"]], key=key, reverse=True)[:30]
        today_tasks = [t for t in self.tasks if _task_covers_day(t, self.today)]
        done_n = sum(1 for t in today_tasks if t["done"])
        empty_msg = {"today": "Nothing planned for today.", "upcoming": "No upcoming tasks.",
                     "done": "No completed tasks yet."}[self.tab]
        items = [self.todo_item(t) for t in shown] or [
            ft.Container(height=60, alignment=ft.Alignment.CENTER, content=txt(empty_msg, 13.5, C.MUTED))]
        return card(
            ft.Column([
                ft.Row([
                    txt("To-do", 21, C.INK, ft.FontWeight.W_700),
                    ft.Container(bgcolor=C.PRIMARY_SOFT, border_radius=20,
                                 padding=ft.Padding.symmetric(horizontal=12, vertical=5),
                                 content=txt(f"Today {done_n}/{len(today_tasks)} done", 12.5, C.PRIMARY_TEXT,
                                             ft.FontWeight.W_600)),
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                segmented([("today", "Today"), ("upcoming", "Upcoming"), ("done", "Done")], self.tab, self._set_tab),
                ft.Column(items, spacing=10),
                ft.Container(
                    height=48, border_radius=12, bgcolor=C.PRIMARY_FAINT, border=ft.Border.all(1, C.PRIMARY_BORDER),
                    alignment=ft.Alignment.CENTER, ink=True, on_click=lambda _: self.add_task(self.today, self._next_slot()),
                    content=ft.Row([ft.Icon(ft.Icons.ADD, size=16, color=C.PRIMARY_TEXT),
                                    txt("Add a task", 14.5, C.PRIMARY_TEXT, ft.FontWeight.W_600)],
                                   spacing=8, alignment=ft.MainAxisAlignment.CENTER),
                ),
            ], spacing=16, tight=True),
            radius=20,
            col={"xs": 12, "xl": 4},
        )

    def _next_slot(self) -> float:
        now = datetime.now()
        return min(23.0, ((now.hour * 60 + now.minute + 29) // 30) * 30 / 60)

    def _set_tab(self, tab: str) -> None:
        self.tab = tab
        self.refresh(reload=False)

    # ------------------------------------------------------------ calendar
    def step(self, delta: int) -> None:
        a = self.anchor
        if self.view == "day":
            self.anchor = a + timedelta(days=delta)
        elif self.view == "week":
            self.anchor = a + timedelta(weeks=delta)
        else:
            m = a.month - 1 + delta
            y, m = a.year + m // 12, m % 12 + 1
            self.anchor = date(y, m, min(a.day, pycal.monthrange(y, m)[1]))
        self.refresh(reload=False)

    def _set_view(self, v: str) -> None:
        self.view = v
        self.refresh(reload=False)

    def _go_today(self, _=None) -> None:
        self.anchor = self.today
        self.refresh(reload=False)

    def cal_header(self) -> ft.Row:
        a, v = self.anchor, self.view
        mon = a - timedelta(days=a.weekday())
        sun = mon + timedelta(days=6)
        if v == "day":
            title, sub = a.strftime("%B %d, %Y"), a.strftime("%A") + (" · Today" if a == self.today else "")
        elif v == "week":
            title = mon.strftime("%B %Y")
            end = f"{sun.day}" if mon.month == sun.month else sun.strftime("%b ") + str(sun.day)
            sub = f"Week of {mon.strftime('%b')} {mon.day}–{end}"
        else:
            title, sub = a.strftime("%B %Y"), "Month overview — click a day to open it"
        return ft.Row([
            ft.Column([txt(title, 21, C.INK, ft.FontWeight.W_700, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                       txt(sub, 13.5, C.MUTED, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)],
                      spacing=1, expand=True),
            ft.Row([
                segmented([("day", "Day"), ("week", "Week"), ("month", "Month")], v, self._set_view, item_w=64,
                          height=34, text_size=13),
                secondary_button("Today", self._go_today, height=38),
                icon_button(ft.Icons.CHEVRON_LEFT, lambda _: self.step(-1), "Previous", bg=C.SURFACE_2),
                icon_button(ft.Icons.CHEVRON_RIGHT, lambda _: self.step(1), "Next", bg=C.SURFACE_2),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER, tight=True),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, spacing=12)

    def all_day_pill(self, task: dict) -> ft.Container:
        p = C.task(task["color"])
        return ft.Container(
            bgcolor=p["bg"],
            border_radius=6,
            opacity=0.6 if task["done"] else 1,
            border=ft.Border.all(1, p["line"]),
            padding=ft.Padding.symmetric(horizontal=6, vertical=3),
            ink=True,
            tooltip=f"{task['title']}\n{_format_task_when(task, self.today)}",
            on_click=lambda _, t=task: self.edit_task(t),
            content=ft.Row([
                ft.Container(width=6, height=6, border_radius=3, bgcolor=p["edge"]),
                txt(task["title"], 11.5, p["text"], ft.FontWeight.W_600, max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS, expand=True,
                    style=ft.TextStyle(decoration=ft.TextDecoration.LINE_THROUGH) if task["done"] else None),
            ], spacing=5, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        )

    def event_block(self, task: dict, top: float, height: float, start_h: float, end_h: float,
                    left_inset: float = 3) -> ft.Container:
        p = C.task(task["color"])
        compact = height < 42
        max_title_lines = 1 if height < 60 else 2
        return ft.Container(
            left=left_inset, right=3, top=top, height=height,
            bgcolor=p["bg"], border_radius=8, opacity=0.55 if task["done"] else 1,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            border=ft.Border(left=ft.BorderSide(3, p["edge"]), top=ft.BorderSide(0.8, p["line"]),
                             right=ft.BorderSide(0.8, p["line"]), bottom=ft.BorderSide(0.8, p["line"])),
            padding=ft.Padding.only(left=7, right=5, top=2 if compact else 5, bottom=2),
            ink=True,
            tooltip=f"{task['title']}\n{_format_task_when(task, self.today)}",
            on_click=lambda _, t=task: self.edit_task(t),
            content=ft.Column([
                txt(task["title"], 12, p["text"], ft.FontWeight.W_600, max_lines=max_title_lines,
                    overflow=ft.TextOverflow.ELLIPSIS,
                    style=ft.TextStyle(decoration=ft.TextDecoration.LINE_THROUGH) if task["done"] else None),
                *([txt(f"{fmt_hours(start_h)}–{fmt_hours(end_h)}", 10.5, p["text"], max_lines=1,
                       overflow=ft.TextOverflow.ELLIPSIS)] if not compact else []),
            ], spacing=1),
        )

    def build_grid(self, days: list[date]) -> ft.Control:
        total_h = 24 * HOUR_H
        hdr: list[ft.Control] = [ft.Container(width=TIME_COL_W)]
        all_day_per_day: list[list[dict]] = []
        timed_per_day: list[list[tuple[dict, float, float]]] = []

        for d in days:
            is_today = d == self.today
            hdr.append(ft.Container(
                expand=True, height=56, border_radius=ft.BorderRadius.only(top_left=12, top_right=12),
                bgcolor=C.PRIMARY_FAINT if is_today else None, alignment=ft.Alignment.CENTER, ink=True,
                on_click=lambda _, dd=d: (setattr(self, "anchor", dd), self._set_view("day")),
                content=ft.Column([
                    txt(DAY_NAMES[d.weekday()], 11.5, C.PRIMARY_TEXT if is_today else C.MUTED, ft.FontWeight.W_600),
                    txt(str(d.day), 18, C.PRIMARY_TEXT if is_today else C.INK, ft.FontWeight.W_700),
                ], spacing=0, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    alignment=ft.MainAxisAlignment.CENTER),
            ))
            ad_list: list[dict] = []
            tm_list: list[tuple[dict, float, float]] = []
            for t in self.tasks:
                if not _task_covers_day(t, d):
                    continue
                is_banner, sh, eh = _task_day_slice(t, d)
                if is_banner:
                    ad_list.append(t)
                else:
                    sh = max(0.0, min(23.75, sh))
                    eh = max(sh + 0.25, min(24.0, eh))
                    tm_list.append((t, sh, eh))
            ad_list.sort(key=lambda t: (t["day"], t["title"].lower()))
            tm_list.sort(key=lambda item: (item[1], item[2]))
            all_day_per_day.append(ad_list)
            timed_per_day.append(tm_list)

        has_any_all_day = any(all_day_per_day)
        all_day_bar: list[ft.Control] = []
        if has_any_all_day:
            ad_cells: list[ft.Control] = [
                ft.Container(
                    width=TIME_COL_W,
                    alignment=ft.Alignment.TOP_RIGHT,
                    padding=ft.Padding.only(right=10, top=6),
                    content=txt("All day", 10.5, C.MUTED, ft.FontWeight.W_600),
                )
            ]
            for idx, (d, ad_list) in enumerate(zip(days, all_day_per_day)):
                is_today = d == self.today
                ad_cells.append(ft.Container(
                    expand=True,
                    bgcolor=C.PRIMARY_FAINT if is_today else None,
                    border=ft.Border.only(left=ft.BorderSide(1, C.GRID)) if idx else None,
                    padding=ft.Padding.symmetric(horizontal=3, vertical=4),
                    content=ft.Column([self.all_day_pill(t) for t in ad_list], spacing=3, tight=True),
                ))
            all_day_bar = [
                ft.Container(
                    border=ft.Border.only(top=ft.BorderSide(1, C.BORDER), bottom=ft.BorderSide(1, C.BORDER)),
                    content=ft.Row(ad_cells, spacing=0, vertical_alignment=ft.CrossAxisAlignment.START),
                )
            ]

        time_col = ft.Column(
            [ft.Container(height=HOUR_H, alignment=ft.Alignment.TOP_RIGHT, padding=ft.Padding.only(right=10, top=0),
                          content=txt(f"{h:02d}:00", 11.5, C.MUTED)) for h in range(24)],
            spacing=0, width=TIME_COL_W,
        )
        now = datetime.now()
        now_h = now.hour + now.minute / 60
        cols = []
        for idx, (d, tm_list) in enumerate(zip(days, timed_per_day)):
            is_today = d == self.today
            slots = ft.Column(
                [ft.Container(height=HOUR_H, border=ft.Border.only(top=ft.BorderSide(1, C.GRID)), ink=True,
                              on_click=lambda _, dd=d, hh=h: self.add_task(dd, float(hh)),
                              tooltip=f"Add task at {h:02d}:00") for h in range(24)],
                spacing=0,
            )
            events = []
            # Track end times of active overlapping lanes so simultaneous events stay visible & clickable.
            lane_ends: list[float] = []
            for t, sh, eh in tm_list:
                lane = 0
                while lane < len(lane_ends) and lane_ends[lane] > sh + 0.01:
                    lane += 1
                if lane == len(lane_ends):
                    lane_ends.append(eh)
                else:
                    lane_ends[lane] = eh
                top = sh * HOUR_H + 1
                height = max(22, (eh - sh) * HOUR_H - 2)
                left_inset = 3 + min(lane, 3) * 10
                events.append(self.event_block(t, top, height, sh, eh, left_inset=left_inset))
            layers: list[ft.Control] = [slots, *events]
            if is_today:
                layers.append(ft.Container(left=0, right=0, top=now_h * HOUR_H, height=2, bgcolor=C.DANGER))
                layers.append(ft.Container(left=-4, top=now_h * HOUR_H - 4, width=10, height=10, border_radius=5,
                                           bgcolor=C.DANGER))
            cols.append(ft.Container(
                expand=True, height=total_h, bgcolor=C.PRIMARY_FAINT if is_today else None,
                border=ft.Border.only(left=ft.BorderSide(1, C.GRID)) if idx else None,
                content=ft.Stack(layers, clip_behavior=ft.ClipBehavior.NONE),
            ))
        self.grid_scroll = ft.Column(
            [ft.Row([time_col, *cols], spacing=0, vertical_alignment=ft.CrossAxisAlignment.START)],
            scroll=ft.ScrollMode.AUTO,
            height=GRID_VIEW_H,
            spacing=0,
        )
        return ft.Column([ft.Row(hdr, spacing=0), *all_day_bar, ft.Container(height=6), self.grid_scroll], spacing=0)

    def build_month(self) -> ft.Control:
        a = self.anchor
        weeks = pycal.Calendar(firstweekday=0).monthdatescalendar(a.year, a.month)
        rows: list[ft.Control] = [ft.Row([
            ft.Container(expand=True, alignment=ft.Alignment.CENTER, padding=ft.Padding.only(bottom=6),
                         content=txt(n, 12, C.MUTED, ft.FontWeight.W_600)) for n in DAY_NAMES
        ], spacing=6)]
        for wk in weeks:
            cells = []
            for d in wk:
                in_m, is_t = d.month == a.month, d == self.today
                day_tasks = sorted(
                    [t for t in self.tasks if _task_covers_day(t, d)],
                    key=lambda t: (0 if t.get("all_day") else 1, t["start"]),
                )
                pills = []
                for t in day_tasks[:3]:
                    is_banner, sh, _ = _task_day_slice(t, d)
                    label = t["title"] if is_banner else f"{fmt_hours(sh)} {t['title']}"
                    pills.append(ft.Container(
                        bgcolor=C.task(t["color"])["bg"], border_radius=5,
                        padding=ft.Padding.symmetric(horizontal=6, vertical=2),
                        content=txt(label, 10.5, C.task(t["color"])["text"],
                                    ft.FontWeight.W_600, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ))
                if len(day_tasks) > 3:
                    pills.append(txt(f"+{len(day_tasks) - 3} more", 10.5, C.MUTED))
                cells.append(ft.Container(
                    expand=True, height=108, border_radius=10, padding=7, ink=True,
                    bgcolor=C.PRIMARY_FAINT if is_t else (C.SURFACE if in_m else C.SURFACE_2),
                    border=ft.Border.all(1.3 if is_t else 1, C.PRIMARY if is_t else C.BORDER),
                    on_click=lambda _, dd=d: (setattr(self, "anchor", dd), self._set_view("day")),
                    content=ft.Column([
                        txt(str(d.day), 13, C.PRIMARY_TEXT if is_t else (C.INK if in_m else C.SUBTLE),
                            ft.FontWeight.W_700 if is_t else ft.FontWeight.W_500),
                        *pills,
                    ], spacing=3),
                ))
            rows.append(ft.Row(cells, spacing=6))
        return ft.Column(rows, spacing=6)

    def build_calendar(self) -> ft.Container:
        a = self.anchor
        if self.view == "day":
            body = self.build_grid([a])
        elif self.view == "week":
            mon = a - timedelta(days=a.weekday())
            body = self.build_grid([mon + timedelta(days=i) for i in range(7)])
        else:
            self.grid_scroll = None
            body = self.build_month()
        return card(ft.Column([self.cal_header(), ft.Container(height=16), body], spacing=0, tight=True),
                    radius=20, padding=ft.Padding.only(left=20, right=20, top=20, bottom=18),
                    col={"xs": 12, "xl": 8})

    # ------------------------------------------------------------ layout
    def sync_pill(self) -> ft.Control:
        g = state.GOOGLE
        email = g.get("google_email")
        if g.get("calendar_connected"):
            tip = f"Connected as {email} — click to sync with Google Calendar now" if email else "Sync with Google Calendar now"
            return ft.Row(
                [
                    ft.Container(
                        border=ft.Border.all(1, C.PRIMARY_BORDER),
                        bgcolor=C.PRIMARY_FAINT,
                        border_radius=22,
                        height=40,
                        ink=True,
                        padding=ft.Padding.symmetric(horizontal=14),
                        on_click=self.sync_now,
                        tooltip=tip,
                        content=ft.Row(
                            [ft.Icon(ft.Icons.SYNC, size=16, color=C.PRIMARY_TEXT),
                             txt("Calendar synced · Sync now", 13, C.PRIMARY_TEXT, ft.FontWeight.W_600, no_wrap=True)],
                            spacing=6,
                            tight=True,
                        ),
                    ),
                    icon_button(
                        ft.Icons.MANAGE_ACCOUNTS_OUTLINED,
                        lambda _: open_google_calendar_dialog(on_changed=self.refresh),
                        "Google Account & Calendar settings",
                        bg=C.SURFACE,
                    ),
                ],
                spacing=6,
                tight=True,
            )
        if email:
            return ft.Row(
                [
                    secondary_button(
                        "Connect Google Calendar",
                        lambda _: self.page.run_task(self.connect_calendar),
                        icon=ft.Icons.EVENT_AVAILABLE,
                        tooltip=f"Connected account: {email}",
                    ),
                    icon_button(
                        ft.Icons.MANAGE_ACCOUNTS_OUTLINED,
                        lambda _: open_google_calendar_dialog(on_changed=self.refresh),
                        "Google Account & Calendar settings",
                        bg=C.SURFACE,
                    ),
                ],
                spacing=6,
                tight=True,
            )
        return secondary_button(
            "Connect Google Calendar",
            lambda _: open_google_calendar_dialog(on_changed=self.refresh),
            icon=ft.Icons.EVENT_AVAILABLE,
        )

    def render(self) -> None:
        header = page_header("Study planner", "To-do list and calendar", [
            self.sync_pill(),
            primary_button("Add task", lambda _: self.add_task(self.anchor, self._next_slot()), icon=ft.Icons.ADD),
        ])
        self.root.content = ft.Column([
            header,
            ft.Column([
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=24, vertical=20),
                    content=ft.ResponsiveRow(
                        [self.build_todo(), self.build_calendar()],
                        spacing=20,
                        run_spacing=20,
                        vertical_alignment=ft.CrossAxisAlignment.START,
                    ),
                ),
            ], expand=True, scroll=ft.ScrollMode.AUTO, spacing=0),
        ], spacing=0, expand=True)
        if not self._did_initial_scroll:
            self._did_initial_scroll = True
            self.page.run_task(self._scroll_to_morning)

    async def _scroll_to_morning(self) -> None:
        """Start the 24-hour grid around 07:00 (or the first task of the visible days)."""
        await asyncio.sleep(0.15)
        grid = self.grid_scroll
        if grid is None:
            return
        hour = 7.0
        if self.view == "day":
            day_tasks = [t["start"] for t in self.tasks if _task_covers_day(t, self.anchor) and not t.get("all_day")]
            if day_tasks:
                hour = max(0.0, min(day_tasks) - 1)
        if self.anchor == self.today or self.view == "week":
            now_h = datetime.now().hour
            if now_h >= 10:
                hour = max(0, now_h - 2)
        try:
            await grid.scroll_to(offset=hour * HOUR_H, duration=300)
        except Exception:
            pass

    def build(self) -> ft.Control:
        self.render()
        APP.sync_calendar_in_background(
            on_done=lambda r: self.refresh() if r.get("changed") and APP.route == "/studyplanner" else None)
        return ft.Row(
            [build_sidebar("planner"), ft.Container(content=self.root, expand=True, bgcolor=C.BG)],
            spacing=0,
            expand=True,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
        )


def build(page: ft.Page) -> ft.Control:
    return PlannerPage(page).build()
