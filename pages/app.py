"""App-wide context: navigation, toasts, sounds, clipboard, theme.

Pages use the singleton ``APP``:

    from pages.app import APP
    APP.go("/flashcards")
    APP.toast("Saved!", kind="success")
    APP.page.run_task(APP.play_sound)
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from typing import Any, Callable, Optional

import flet as ft

from core.config import ASSETS_DIR
from styles import C, font_map, resolve_font, set_mode

try:  # optional extension: pip install flet-audio
    import flet_audio as fta
except Exception:  # pragma: no cover - depends on the environment
    fta = None

CALENDAR_UI_AVAILABLE = True

SOUNDS = {"chime": "Chime", "bell": "Bell", "digital": "Digital beeps", "soft": "Soft"}


class AppContext:
    def __init__(self) -> None:
        self.page: Optional[ft.Page] = None
        self.route: str = "/"
        self._navigate: Optional[Callable[[str], None]] = None
        self.toast_host: Optional[ft.Column] = None
        self._players: dict[str, Any] = {}
        self._audio_ok = fta is not None
        self._clipboard: Optional[ft.Clipboard] = None
        self._file_picker: Optional[ft.FilePicker] = None
        self._sync_task_running = False
        self.on_route_changed: list[Callable[[str], None]] = []
        self.on_calendar_synced: list[Callable[[dict], None]] = []
        self.after_login: Callable[[], Any] = self._noop_async
        self.logout: Callable[[], None] = lambda: None

    @staticmethod
    async def _noop_async() -> None:
        return None

    # ------------------------------------------------------------ setup
    def attach(self, page: ft.Page, navigate: Callable[[str], None], toast_host: ft.Column) -> None:
        self.page = page
        self._navigate = navigate
        self.toast_host = toast_host

    def _register_service(self, service: Any) -> None:
        try:
            if service not in self.page.services:
                self.page.services.append(service)
        except Exception:
            pass

    # ------------------------------------------------------------ navigation
    def go(self, route: str) -> None:
        if self._navigate is not None:
            self._navigate(route)

    def reload(self) -> None:
        self.go(self.route)

    # ------------------------------------------------------------ appearance
    def apply_appearance(self, theme: str = "light", font: Optional[str] = None) -> None:
        page = self.page
        set_mode("dark" if theme == "dark" else "light")
        family = resolve_font(font)
        page.fonts = font_map()
        page.theme = ft.Theme(font_family=family, color_scheme_seed="#22386B")
        page.dark_theme = ft.Theme(font_family=family, color_scheme_seed="#5B82D0")
        page.theme_mode = ft.ThemeMode.DARK if theme == "dark" else ft.ThemeMode.LIGHT
        page.bgcolor = C.BG

    # ------------------------------------------------------------ toasts
    def toast(
        self,
        message: str,
        kind: str = "info",
        title: Optional[str] = None,
        actions: Optional[list[tuple[str, Callable[[], None]]]] = None,
        duration: float = 4.0,
    ) -> None:
        """Small notification card in the top-right corner (works on every page)."""
        if self.toast_host is None or self.page is None:
            return
        icon, color, soft = {
            "success": (ft.Icons.CHECK_CIRCLE_ROUNDED, C.SUCCESS, C.SUCCESS_SOFT),
            "error": (ft.Icons.ERROR_ROUNDED, C.DANGER, C.DANGER_SOFT),
            "warning": (ft.Icons.WARNING_ROUNDED, C.WARNING, C.WARNING_SOFT),
            "reminder": (ft.Icons.ALARM_ROUNDED, C.PRIMARY, C.PRIMARY_SOFT),
            "info": (ft.Icons.INFO_ROUNDED, C.PRIMARY, C.PRIMARY_SOFT),
        }.get(kind, (ft.Icons.INFO_ROUNDED, C.PRIMARY, C.PRIMARY_SOFT))

        card = ft.Container(width=360)

        def dismiss(_=None):
            if card in self.toast_host.controls:
                self.toast_host.controls.remove(card)
                try:
                    self.toast_host.update()
                except Exception:
                    pass

        def run_action(cb):
            def handler(_):
                dismiss()
                cb()
            return handler

        action_row = None
        if actions:
            action_row = ft.Row(
                [
                    ft.Container(
                        content=ft.Text(label, size=13, weight=ft.FontWeight.W_600, color=C.PRIMARY_TEXT),
                        padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                        border_radius=8,
                        bgcolor=C.PRIMARY_SOFT,
                        ink=True,
                        on_click=run_action(cb),
                    )
                    for label, cb in actions
                ],
                spacing=8,
            )

        body = [ft.Text(message, size=13, color=C.TEXT)]
        if title:
            body.insert(0, ft.Text(title, size=14, weight=ft.FontWeight.W_700, color=C.INK))
        if action_row:
            body.append(action_row)

        card.content = ft.Row(
            [
                ft.Container(width=36, height=36, border_radius=10, bgcolor=soft, alignment=ft.Alignment.CENTER,
                             content=ft.Icon(icon, size=20, color=color)),
                ft.Column(body, spacing=6, expand=True, tight=True),
                ft.Container(content=ft.Icon(ft.Icons.CLOSE, size=16, color=C.SUBTLE), on_click=dismiss,
                             padding=4, border_radius=6, ink=True),
            ],
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.START,
        )
        card.bgcolor = C.SURFACE
        card.border = ft.Border.all(1, C.BORDER)
        card.border_radius = 14
        card.padding = 14
        card.shadow = ft.BoxShadow(blur_radius=18, color=C.SHADOW, offset=ft.Offset(0, 6))

        self.toast_host.controls.append(card)
        while len(self.toast_host.controls) > 4:
            self.toast_host.controls.pop(0)
        try:
            self.toast_host.update()
        except Exception:
            pass

        if duration and duration > 0:
            async def auto_close():
                await asyncio.sleep(duration)
                dismiss()

            self.page.run_task(auto_close)

    # ------------------------------------------------------------ sound
    def _os_play(self, name: str, volume: float) -> None:
        path = os.path.join(ASSETS_DIR, "sounds", f"{name}.wav")
        if not os.path.exists(path):
            return
        try:
            if sys.platform == "win32":
                import winsound

                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            elif sys.platform == "darwin":
                subprocess.Popen(["afplay", "-v", f"{max(0.05, volume):.2f}", path])
            else:
                for cmd in (["paplay", path], ["aplay", "-q", path]):
                    try:
                        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        break
                    except FileNotFoundError:
                        continue
        except Exception:
            pass

    async def play_sound(self, name: Optional[str] = None, volume: Optional[float] = None) -> None:
        from pages.backend import state

        if not state.SETTINGS.get("sound_enabled", True) and name is None:
            return
        name = name or state.SETTINGS.get("sound_name", "chime")
        if name not in SOUNDS:
            name = "chime"
        vol = float(volume if volume is not None else state.SETTINGS.get("sound_volume", 0.8))

        if self._audio_ok and self.page is not None:
            try:
                player = self._players.get(name)
                if player is None:
                    player = fta.Audio(src=f"sounds/{name}.wav", autoplay=False, volume=vol,
                                       release_mode=fta.ReleaseMode.STOP)
                    self._players[name] = player
                    self._register_service(player)
                player.volume = vol
                await asyncio.wait_for(player.play(), timeout=3)
                return
            except Exception:
                self._audio_ok = False  # e.g. desktop client without audio support -> use the OS player
        await asyncio.to_thread(self._os_play, name, vol)

    # ------------------------------------------------------------ clipboard & files
    async def copy(self, text: str) -> None:
        try:
            if self._clipboard is None:
                self._clipboard = ft.Clipboard()
                self._register_service(self._clipboard)
            await self._clipboard.set(text)
            self.toast("Copied to clipboard", kind="success", duration=2)
        except Exception as exc:
            self.toast(f"Could not copy: {exc}", kind="error")

    async def open_url(self, url: str) -> None:
        if not url:
            return
        try:
            launcher = ft.UrlLauncher()
            self._register_service(launcher)
            await launcher.launch_url(url)
        except Exception:
            import webbrowser

            webbrowser.open(url)

    def file_picker(self) -> ft.FilePicker:
        if self._file_picker is None:
            self._file_picker = ft.FilePicker()
            self._register_service(self._file_picker)
        return self._file_picker

    # ------------------------------------------------------------ dialogs
    def show_dialog(self, dlg: ft.AlertDialog) -> None:
        self.page.show_dialog(dlg)

    def close_dialog(self) -> None:
        try:
            self.page.pop_dialog()
        except Exception:
            pass

    # ------------------------------------------------------------ google calendar
    def sync_calendar_in_background(self, on_done: Optional[Callable[[dict], None]] = None,
                                    silent: bool = True) -> None:
        """Run a two-way Google Calendar sync without blocking the UI."""
        from pages.backend import client, state

        if not CALENDAR_UI_AVAILABLE:  # Google Calendar is shown as "currently unavailable" in the UI
            return
        if not state.GOOGLE.get("calendar_connected") or self._sync_task_running or self.page is None:
            return

        async def job():
            self._sync_task_running = True
            try:
                report = await asyncio.to_thread(client.api_google_sync)
                changed = report.get("pushed", 0) + report.get("pulled", 0) + report.get("updated", 0) + \
                    report.get("removed", 0)
                if report.get("errors") and not silent:
                    err_msg = str(report["errors"][0])
                    lower_err = err_msg.lower()
                    actions = None
                    if "tasks api" in lower_err and "not enabled" in lower_err:
                        from core import google

                        actions = [("Enable Tasks API", lambda: self.page.run_task(
                            self.open_url, google.tasks_api_enable_url()))]
                    elif "calendar api" in lower_err and "not enabled" in lower_err:
                        from core import google

                        actions = [("Enable Calendar API", lambda: self.page.run_task(
                            self.open_url, google.calendar_api_enable_url()))]
                    elif "permission" in lower_err or "reconnect" in lower_err:
                        from pages.study_planner import open_google_calendar_dialog

                        actions = [("Google settings", lambda: open_google_calendar_dialog())]
                    self.toast(err_msg, kind="warning", title="Calendar sync", actions=actions,
                               duration=14 if actions else 6)
                elif not silent:
                    self.toast(
                        f"{report.get('pushed', 0)} sent · {report.get('pulled', 0)} imported · "
                        f"{report.get('updated', 0)} updated · {report.get('removed', 0)} removed",
                        kind="success", title="Google Calendar synced",
                    )
                payload = {**report, "changed": changed}
                if on_done is not None:
                    on_done(payload)
                for cb in list(self.on_calendar_synced):
                    try:
                        cb(payload)
                    except Exception:
                        pass
            except Exception as exc:
                if not silent:
                    self.toast(str(exc), kind="error", title="Calendar sync failed")
            finally:
                self._sync_task_running = False

        self.page.run_task(job)


APP = AppContext()
