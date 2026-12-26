"""Arcadia — AI study companion (Python + Flet 1.0).

Run:  python ARCADIA.py
(Optional) start the API first in another terminal:  python backend_fastapi.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import traceback

if sys.version_info < (3, 10):
    sys.exit(
        f"\n[Arcadia Error] Python 3.10+ is required (found Python {sys.version.split()[0]}).\n"
        f"You are running with Python {sys.version.split()[0]} which has an older Flet version (< 1.0).\n"
        f"Please run the app using Python 3.15:\n"
        f"    python3.15 ARCADIA.py\n"
        f"Or select the Python 3.15 interpreter in VS Code (Ctrl+Shift+P -> 'Python: Select Interpreter').\n"
    )

import flet as ft

# In Flet 1.1+, ft.app was renamed to ft.run
if not hasattr(ft, "app") and hasattr(ft, "run"):
    def _app_compat(target=None, *args, **kwargs):
        fn = target if target is not None else (args[0] if args else None)
        return ft.run(fn, **{k: v for k, v in kwargs.items() if k != "target"})
    ft.app = _app_compat

if not hasattr(ft, "Alignment") or not hasattr(ft.Alignment, "CENTER"):
    sys.exit(
        "\n[Arcadia Error] Flet 1.0+ is required (found an older Flet version).\n"
        "Please install the correct version: pip install \"flet>=1.0.0,<2.0.0\"\n"
        "Or run with Python 3.15 where Flet 1.1.2 is installed:\n"
        "    python3.15 ARCADIA.py\n"
    )

import backend_fastapi as api  # creates / migrates the SQLite database on import
from core.config import ASSETS_DIR, ROOT_DIR
from styles import C, WHITE
from pages import ai_assistant, flashcards, login, profile, reminders, sidebar, study_planner, study_timer, study_view
from pages.app import APP
from pages.backend import client, state
from pages.timer_engine import ENGINE

PAGE_FADE_MS = 200
SESSION_FILE = os.path.join(ROOT_DIR, "database", ".session.json")

ROUTES = {
    "/": login.build,
    "/ai-assistant": ai_assistant.build,
    "/flashcards": flashcards.build,
    "/studyview": study_view.build,
    "/studyplanner": study_planner.build,
    "/studytimer": study_timer.build,
    "/profile": profile.build,
}


# ---------------------------------------------------------------- remembered session
def save_session() -> None:
    try:
        with open(SESSION_FILE, "w", encoding="utf-8") as f:
            json.dump({"user_id": state.CURRENT_USER_ID}, f)
    except OSError:
        pass


def clear_session() -> None:
    try:
        os.remove(SESSION_FILE)
    except OSError:
        pass


def restore_session() -> bool:
    try:
        with open(SESSION_FILE, "r", encoding="utf-8") as f:
            uid = int(json.load(f)["user_id"])
        data = api.get_user(uid)
    except Exception:
        return False
    if data["profile"].get("auth_provider") != "password":
        clear_session()  # only email + password accounts can be restored
        return False
    state.set_user(data)
    return True


# ---------------------------------------------------------------- floating mini timer
class MiniTimer:
    """Floating timer shown on every page (except the timer page) while a session is running or paused.

    * drag it anywhere by its body so it never blocks a button underneath
    * the X button collapses it into a small clock chip; click the chip to open it again
    """

    W_FULL = 300
    H_FULL = 96
    W_CHIP = 124
    H_CHIP = 44
    MARGIN = 16

    def __init__(self, page: ft.Page):
        self.page = page
        self._last_title = None
        self.minimized = False
        self.x: float | None = None   # left / top of the floating widget (None = default bottom-right corner)
        self.y: float | None = None
        self._drag0 = None            # (pointer_x, pointer_y, widget_x, widget_y) at drag start

        self.dot = ft.Container(width=10, height=10, border_radius=5)
        self.phase = ft.Text("", size=12, weight=ft.FontWeight.W_600)
        self.label = ft.Text("", size=11.5, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, width=130)
        self.clock = ft.Text("", size=22, weight=ft.FontWeight.W_700)
        self.toggle_icon = ft.Icon(ft.Icons.PAUSE_ROUNDED, size=20, color=WHITE)
        self.toggle_btn = ft.Container(width=38, height=38, border_radius=19, alignment=ft.Alignment.CENTER,
                                       ink=True, on_click=lambda _: ENGINE.toggle(), content=self.toggle_icon,
                                       tooltip="Pause / resume")
        self.bar = ft.ProgressBar(value=1, bar_height=3, border_radius=2)

        def small_btn(icon, tip, handler):
            return ft.Container(width=26, height=26, border_radius=8, alignment=ft.Alignment.CENTER, ink=True,
                                tooltip=tip, on_click=handler,
                                content=ft.Icon(icon, size=16, color=C.MUTED))

        self.card = ft.Container(
            width=self.W_FULL,
            border_radius=16,
            padding=ft.Padding.only(left=14, right=10, top=8, bottom=10),
            content=ft.Column([
                ft.Row([
                    ft.Icon(ft.Icons.DRAG_INDICATOR, size=16, color=C.SUBTLE),
                    ft.Text("Drag to move", size=10.5, color=C.SUBTLE, expand=True),
                    small_btn(ft.Icons.OPEN_IN_NEW, "Open the study timer", lambda _: APP.go("/studytimer")),
                    small_btn(ft.Icons.CLOSE, "Hide (shrink to a small clock)", lambda _: self.set_minimized(True)),
                ], spacing=2, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Row([
                    ft.Column([ft.Row([self.dot, self.phase], spacing=6), self.label], spacing=2, expand=True),
                    self.clock,
                    self.toggle_btn,
                ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                self.bar,
            ], spacing=6, tight=True),
        )

        self.chip_dot = ft.Container(width=9, height=9, border_radius=5)
        self.chip_clock = ft.Text("", size=15, weight=ft.FontWeight.W_700)
        self.chip = ft.Container(
            width=self.W_CHIP, height=self.H_CHIP, visible=False, border_radius=22,
            padding=ft.Padding.symmetric(horizontal=14), ink=True,
            tooltip="Show the timer",
            on_click=lambda _: self.set_minimized(False),
            content=ft.Row([self.chip_dot, ft.Icon(ft.Icons.TIMER_OUTLINED, size=16, color=C.MUTED), self.chip_clock],
                           spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        )

        self.box = ft.Container(
            visible=False,
            content=ft.GestureDetector(
                mouse_cursor=ft.MouseCursor.MOVE,
                drag_interval=16,  # ~60 updates/second: smooth without flooding the Python side
                on_pan_start=self._drag_start,
                on_pan_update=self._drag,
                on_pan_end=self._drag_end,
                on_pan_cancel=self._drag_end,
                content=ft.Stack([self.card, self.chip]),
            ),
        )
        self._place()

    # ------------------------------------------------------------ position
    def _size(self) -> tuple[float, float]:
        return (self.W_CHIP, self.H_CHIP) if self.minimized else (self.W_FULL, self.H_FULL)

    def _bounds(self) -> tuple[float, float]:
        pw = float(self.page.width or 1480)
        ph = float(self.page.height or 940)
        w, h = self._size()
        return max(0.0, pw - w), max(0.0, ph - h)

    def _place(self) -> None:
        max_x, max_y = self._bounds()
        if self.x is None or self.y is None:
            self.x, self.y = max_x - self.MARGIN, max_y - self.MARGIN
        self.x = min(max(0.0, self.x), max_x)
        self.y = min(max(0.0, self.y), max_y)
        self.box.left, self.box.top = self.x, self.y

    def _drag_start(self, e) -> None:
        """Remember where the pointer and the widget were when the drag began."""
        gp = getattr(e, "global_position", None)
        if gp is None or self.x is None or self.y is None:
            self._drag0 = None
            return
        self._drag0 = (gp.x, gp.y, self.x, self.y)

    def _drag(self, e) -> None:
        """Place the widget from the *absolute* pointer position (no accumulated deltas -> no drift, and it
        keeps following the cursor exactly even when some events are skipped or the window edge clamps)."""
        gp = getattr(e, "global_position", None)
        if gp is None or self._drag0 is None:
            d = getattr(e, "global_delta", None)
            if d is None:
                return
            self.x = (self.x or 0.0) + d.x
            self.y = (self.y or 0.0) + d.y
        else:
            px, py, bx, by = self._drag0
            self.x = bx + (gp.x - px)
            self.y = by + (gp.y - py)
        old = (self.box.left, self.box.top)
        self._place()
        if (self.box.left, self.box.top) == old:
            return  # nothing moved (e.g. pressed against the window edge)
        try:
            self.box.update()
        except Exception:
            pass

    def _drag_end(self, e=None) -> None:
        self._drag0 = None

    def reposition(self) -> None:
        """Keep the widget inside the window after a resize."""
        self._place()
        try:
            self.box.update()
        except Exception:
            pass

    def set_minimized(self, value: bool) -> None:
        # keep the widget's bottom-right corner anchored when it changes size
        old_w, old_h = self._size()
        self.minimized = value
        new_w, new_h = self._size()
        if self.x is not None and self.y is not None:
            self.x += old_w - new_w
            self.y += old_h - new_h
        self.sync()

    # ------------------------------------------------------------ engine -> UI
    def _title(self) -> bool:
        title = f"{ENGINE.clock} · {ENGINE.phase_label} — Arcadia" if ENGINE.active else "Arcadia"
        if title != self._last_title:
            self._last_title = title
            self.page.title = title
            return True
        return False

    def tick(self) -> None:
        """Called every second while running: only touch the clock text and the thin progress bar."""
        if self.box.visible:
            self.clock.value = ENGINE.clock
            self.chip_clock.value = ENGINE.clock
            self.bar.value = ENGINE.progress
            try:
                (self.chip_clock if self.minimized else self.clock).update()
                if not self.minimized:
                    self.bar.update()
            except Exception:
                pass
        if ENGINE.remaining % 60 == 0 and self._title():
            try:
                self.page.update()
            except Exception:
                pass

    def sync(self) -> None:
        """Full refresh (start / pause / phase change / navigation / minimise)."""
        color = C.BREAK if ENGINE.is_break else C.PRIMARY
        self.box.visible = bool(state.LOGGED_IN and ENGINE.active and APP.route != "/studytimer")
        self.card.visible = not self.minimized
        self.chip.visible = self.minimized
        for ctl in (self.card, self.chip):
            ctl.bgcolor = C.SURFACE
            ctl.border = ft.Border.all(1, C.BORDER)
            ctl.shadow = ft.BoxShadow(blur_radius=20, color=C.SHADOW, offset=ft.Offset(0, 6))
        self.dot.bgcolor = color
        self.chip_dot.bgcolor = color
        self.phase.value = ENGINE.phase_label + ("" if ENGINE.running else " · paused")
        self.phase.color = color
        self.label.value = ENGINE.label or "Study session"
        self.label.color = C.MUTED
        self.clock.value = ENGINE.clock
        self.clock.color = C.INK
        self.chip_clock.value = ENGINE.clock
        self.chip_clock.color = C.INK
        self.toggle_btn.bgcolor = color
        self.toggle_icon.icon = ft.Icons.PAUSE_ROUNDED if ENGINE.running else ft.Icons.PLAY_ARROW_ROUNDED
        self.bar.value = ENGINE.progress
        self.bar.color = color
        self.bar.bgcolor = C.BORDER
        self._place()
        # The window title shows the countdown too (visible in the taskbar).
        self._last_title = None
        self._title()
        try:
            self.page.update()
        except Exception:
            pass


# ---------------------------------------------------------------- app
async def main(page: ft.Page) -> None:
    page.title = "Arcadia"
    page.padding = 0
    page.spacing = 0
    try:
        page.window.width = 1480
        page.window.height = 940
        page.window.min_width = 1100
        page.window.min_height = 680
        page.window.icon = os.path.join(ASSETS_DIR, "logo.png")
    except Exception:
        pass

    switcher = ft.AnimatedSwitcher(
        content=ft.Container(expand=True),
        transition=ft.AnimatedSwitcherTransition.FADE,
        duration=PAGE_FADE_MS,
        reverse_duration=PAGE_FADE_MS,
        expand=True,
    )
    toast_host = ft.Column(spacing=10, tight=True, horizontal_alignment=ft.CrossAxisAlignment.END)
    mini = MiniTimer(page)
    page.on_resize = lambda e: mini.reposition()
    counter = {"n": 0}

    def error_view(trace: str) -> ft.Control:
        return ft.Container(
            expand=True, padding=24, bgcolor=C.BG,
            content=ft.Column([
                ft.Text("Something went wrong on this page", size=22, weight=ft.FontWeight.BOLD, color=C.DANGER),
                ft.Row([ft.TextButton(content="Back to the assistant", on_click=lambda _: navigate("/ai-assistant")),
                        ft.TextButton(content="Log out", on_click=lambda _: logout())]),
                ft.Container(content=ft.Text(trace, selectable=True, size=12, color=C.TEXT), bgcolor=C.SURFACE_2,
                             padding=15, border_radius=8),
            ], scroll=ft.ScrollMode.AUTO),
        )

    def navigate(route: str) -> None:
        if route not in ROUTES:
            route = "/ai-assistant"
        if route != "/" and not state.LOGGED_IN:
            route = "/"
        if route == "/" and state.LOGGED_IN:
            route = "/ai-assistant"
        page.on_keyboard_event = None
        sidebar.clear_listeners()
        APP.on_calendar_synced.clear()
        ENGINE.clear_listeners()
        ENGINE.listen(mini.sync)
        ENGINE.listen_tick(mini.tick)
        APP.route = route
        try:
            content = ROUTES[route](page)
        except Exception:
            content = error_view(traceback.format_exc())
        counter["n"] += 1
        switcher.content = ft.Container(key=f"{route}#{counter['n']}", expand=True, bgcolor=C.BG, content=content)
        page.bgcolor = C.BG
        mini.sync()  # also calls page.update()

    async def after_login() -> None:
        try:
            client.api_get_settings()
            client.api_google_status()
        except Exception:
            pass
        save_session()
        APP.apply_appearance(state.SETTINGS.get("theme", "light"), state.SETTINGS.get("font"))
        ENGINE.reset_all()
        ENGINE.load_settings(state.SETTINGS)
        ai_assistant.clear_inflight()
        reminders.reset_reminders()
        navigate("/ai-assistant")
        page.update()
        if state.SETTINGS.get("gcal_auto_sync", True):
            APP.sync_calendar_in_background()

    def logout() -> None:
        ENGINE.reset_all()
        ai_assistant.clear_inflight()
        state.logout()
        clear_session()
        APP.apply_appearance("light", None)
        navigate("/")
        page.update()

    def phase_complete(finished: str, nxt: str) -> None:
        minutes = max(1, ENGINE.total // 60)
        label = ENGINE.label
        if finished == "focus":
            async def log():
                try:
                    await asyncio.to_thread(client.api_log_timer, minutes, label)
                except Exception:
                    return
                if APP.route in ("/studytimer", "/profile"):
                    APP.reload()

            page.run_task(log)
            starts_auto = ENGINE.auto_start_breaks
            APP.toast(
                f"{minutes} minutes logged{' for ' + label if label else ''}. "
                f"{'Your break has started.' if starts_auto else 'Time for a ' + ('long' if nxt == 'long_break' else 'short') + ' break!'}",
                kind="success", title="Focus session complete 🎉",
                actions=None if starts_auto else [("Start break", ENGINE.start)], duration=12,
            )
        else:
            APP.toast("Break's over — ready for the next focus session?", kind="reminder", title="Back to work 💪",
                      actions=None if ENGINE.auto_start_focus else [("Start focus", ENGINE.start)], duration=12)
        page.run_task(APP.play_sound)

    APP.attach(page, navigate, toast_host)
    APP.after_login = after_login
    APP.logout = logout
    ENGINE.on_phase_complete = phase_complete

    page.add(ft.Stack(
        [
            ft.Container(content=switcher, left=0, top=0, right=0, bottom=0),
            ft.Container(content=toast_host, right=20, top=20, width=360),
            mini.box,
        ],
        expand=True,
    ))

    if restore_session():
        await after_login()
    else:
        APP.apply_appearance("light", None)
        navigate("/")
        page.update()

    async def calendar_sync_loop() -> None:
        """Keep Google Calendar events & tasks in sync while the app is open."""
        while True:
            await asyncio.sleep(45)
            if state.LOGGED_IN and state.GOOGLE.get("calendar_connected") and state.SETTINGS.get("gcal_auto_sync", True):
                APP.sync_calendar_in_background(silent=True)

    page.run_task(ENGINE.run)
    page.run_task(reminders.reminder_loop)
    page.run_task(calendar_sync_loop)


if __name__ == "__main__":
    if hasattr(ft, "run"):
        ft.run(main, assets_dir=ASSETS_DIR)
    else:
        ft.app(target=main, assets_dir=ASSETS_DIR)
