"""Profile page with two tabs: Overview and Settings.

Settings: appearance (theme + font), study timer & sounds, reminders,
Google Calendar (currently unavailable), AI assistant and account actions.
"""
from __future__ import annotations

import os

import flet as ft

from styles import C, FONT_CHOICES, WHITE
from pages.app import APP, SOUNDS
from pages.backend import client, state
from pages.components import (
    avatar, card, danger_button, dialog, dropdown, fmt_minutes, ghost_button, page_header, primary_button,
    secondary_button, segmented, setting_row, soft_button, switch, text_field, txt,
)
from pages.sidebar import build_sidebar

_TAB = {"value": "overview"}


class ProfilePage:
    def __init__(self, page: ft.Page):
        self.page = page
        self.tab = _TAB["value"]
        self.body = ft.Container()
        self.load()

    def load(self) -> None:
        try:
            self.prof = client.api_get_user_profile()
            self.stats = client.api_get_user_stats()
            client.api_get_settings()
            client.api_google_status()
        except Exception as exc:
            self.prof = dict(state.PROFILE)
            self.stats = {}
            APP.toast(str(exc), kind="error")

    def refresh(self, reload: bool = False) -> None:
        if reload:
            self.load()
        self.render()
        try:
            self.page.update()
        except Exception:
            pass

    def set_tab(self, tab: str) -> None:
        self.tab = tab
        _TAB["value"] = tab
        self.refresh()

    # ------------------------------------------------------------ overview
    def edit_profile_dialog(self, _=None) -> None:
        p = self.prof
        name_f = text_field("Full name", p.get("name", ""))
        school_f = text_field("School", p.get("school", ""))
        major_f = text_field("Major or course", p.get("major", ""))
        year_f = dropdown("Year of study", p.get("year", "First year"),
                          [(y, y) for y in ("First year", "Second year", "Third year", "Fourth year", "Graduate",
                                            "Other")], width=440)
        bio_f = text_field("About me", p.get("bio", ""), multiline=True, min_lines=2, max_lines=4)

        def save(_):
            try:
                client.api_update_user_profile({
                    "name": (name_f.value or "Student").strip(),
                    "school": (school_f.value or "").strip(),
                    "major": (major_f.value or "").strip(),
                    "year": year_f.value,
                    "bio": (bio_f.value or "").strip(),
                })
            except Exception as exc:
                APP.toast(str(exc), kind="error")
                return
            APP.close_dialog()
            APP.toast("Profile updated.", kind="success")
            self.refresh(reload=True)

        APP.show_dialog(dialog(
            "Edit profile",
            ft.Column([name_f, txt(f"Email: {p.get('email', '')} (can't be changed)", 12, C.MUTED),
                       school_f, major_f, year_f, bio_f], spacing=12, tight=True, scroll=ft.ScrollMode.AUTO),
            [ghost_button("Cancel", lambda _: APP.close_dialog()), primary_button("Save changes", save)],
            icon=ft.Icons.PERSON_OUTLINE,
        ))

    def hero(self) -> ft.Container:
        p = self.prof
        badge = ft.Container(
            bgcolor=C.SURFACE, border=ft.Border.all(1, C.BORDER), border_radius=20,
            padding=ft.Padding.symmetric(horizontal=10, vertical=4),
            content=ft.Row([ft.Icon(ft.Icons.VERIFIED, size=14, color=C.PRIMARY),
                            txt("Arcadia account", 11.5, C.MUTED)],
                           spacing=4, tight=True),
        )
        return ft.Container(
            padding=32,
            border_radius=20,
            border=ft.Border.all(1, C.PRIMARY_BORDER),
            gradient=ft.LinearGradient(begin=ft.Alignment.CENTER_LEFT, end=ft.Alignment.CENTER_RIGHT,
                                       colors=[C.PRIMARY_SOFT, C.SURFACE, C.SURFACE], stops=[0.0, 0.55, 1.0]),
            content=ft.Row([
                avatar(state.USER.get("initials", "ST"), 92, p.get("picture", ""), bg=C.PRIMARY),
                ft.Container(width=12),
                ft.Column([
                    ft.Row([txt("STUDENT PROFILE", 12, C.PRIMARY_TEXT, ft.FontWeight.W_700,
                                style=ft.TextStyle(letter_spacing=1.6)), badge], spacing=10),
                    txt(p.get("name", ""), 30, C.INK, ft.FontWeight.W_700),
                    txt(f"{p.get('major', '')} · {p.get('year', '')} · {p.get('school', '')}", 14.5, C.MUTED),
                ], spacing=6, expand=True),
                primary_button("Edit profile", self.edit_profile_dialog, icon=ft.Icons.EDIT_OUTLINED, height=46),
                danger_button("Log out", lambda _: APP.logout(), icon=ft.Icons.LOGOUT, height=46),
            ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        )

    def stat(self, value: str, title: str, sub: str, icon) -> ft.Container:
        return card(ft.Row([
            ft.Container(width=44, height=44, border_radius=12, bgcolor=C.PRIMARY_SOFT, alignment=ft.Alignment.CENTER,
                         content=ft.Icon(icon, size=22, color=C.PRIMARY)),
            ft.Column([txt(value, 22, C.INK, ft.FontWeight.W_700), txt(f"{title} · {sub}", 12, C.MUTED)], spacing=0),
        ], spacing=14), padding=20, expand=True)

    def info_card(self) -> ft.Container:
        p = self.prof

        def field(label, value):
            return ft.Container(expand=True, padding=ft.Padding.symmetric(vertical=14),
                                border=ft.Border.only(bottom=ft.BorderSide(1, C.BORDER)),
                                content=ft.Column([txt(label, 12, C.MUTED), txt(value, 15, C.INK, ft.FontWeight.W_500)],
                                                  spacing=6))
        return card(ft.Column([
            ft.Row([ft.Column([txt("Personal information", 19, C.INK, ft.FontWeight.W_700),
                               txt("Keep your academic details up to date.", 12.5, C.MUTED)], spacing=4, expand=True),
                    ft.Container(bgcolor=C.CHIP, border_radius=14, padding=ft.Padding.symmetric(horizontal=11, vertical=5),
                                 content=txt(f"Member since {p.get('member_since', '')}", 11.5, C.MUTED))]),
            ft.Row([field("Full name", p.get("name", "")), ft.Container(width=30),
                    field("Email address", p.get("email", ""))]),
            ft.Row([field("School", p.get("school", "")), ft.Container(width=30),
                    field("Major or course", p.get("major", ""))]),
            ft.Row([field("Year of study", p.get("year", "")), ft.Container(width=30),
                    ft.Container(expand=True)]),
            ft.Container(height=8),
            txt("About me", 12, C.MUTED),
            txt(p.get("bio", ""), 14.5, C.TEXT),
        ], spacing=6), padding=28, expand=True)

    def overview(self) -> ft.Control:
        s = self.stats
        return ft.Column([
            self.hero(),
            ft.Row([
                self.stat(str(s.get("active_decks", 0)), "Decks", "flashcards", ft.Icons.LAYERS_OUTLINED),
                self.stat(s.get("tasks_completed_pct", "0%"), "Tasks done", "this month", ft.Icons.TASK_ALT),
            ], spacing=18),
            ft.Row([self.info_card()], spacing=20, vertical_alignment=ft.CrossAxisAlignment.START),
        ], spacing=20)

    # ------------------------------------------------------------ settings
    def _save(self, values: dict, toast: str = "Saved", reload_app: bool = False) -> None:
        try:
            client.api_update_settings(values)
        except Exception as exc:
            APP.toast(str(exc), kind="error")
            return
        if "focus_min" in values or "short_break_min" in values or "long_break_min" in values or \
                "sessions_before_long" in values or "auto_start_breaks" in values or "auto_start_focus" in values:
            from pages.timer_engine import ENGINE

            ENGINE.load_settings(state.SETTINGS)
        if reload_app:
            APP.apply_appearance(state.SETTINGS.get("theme", "light"), state.SETTINGS.get("font"))
            APP.reload()
        else:
            APP.toast(toast, kind="success", duration=1.5)

    def _save_profile_flag(self, key: str, value: bool) -> None:
        try:
            self.prof = client.api_update_user_profile({key: bool(value)})
            APP.toast("Saved", kind="success", duration=1.5)
        except Exception as exc:
            APP.toast(str(exc), kind="error")

    def section(self, icon, title: str, subtitle: str, rows: list[ft.Control]) -> ft.Container:
        return card(ft.Column([
            ft.Row([ft.Container(width=38, height=38, border_radius=10, bgcolor=C.PRIMARY_SOFT,
                                 alignment=ft.Alignment.CENTER, content=ft.Icon(icon, size=20, color=C.PRIMARY)),
                    ft.Column([txt(title, 17, C.INK, ft.FontWeight.W_700), txt(subtitle, 12.5, C.MUTED)], spacing=1)],
                   spacing=12),
            ft.Container(height=6),
            *rows,
        ], spacing=0), padding=24)

    def settings(self) -> ft.Control:
        s = state.SETTINGS

        font_preview = txt("The quick brown fox studies for the exam — 0123456789", 14, C.MUTED,
                           font_family=s.get("font") if FONT_CHOICES.get(s.get("font")) else None)
        appearance = self.section(ft.Icons.PALETTE_OUTLINED, "Appearance", "Theme and font for the whole app", [
            setting_row("Theme", "Light or dark mode.",
                        segmented([("light", "☀  Light"), ("dark", "☾  Dark")], s.get("theme", "light"),
                                  lambda v: self._save({"theme": v}, reload_app=True), item_w=110, height=34),
                        divider=False),
            setting_row("Font", "Fonts download once from Google Fonts, then work offline.",
                        dropdown("Font", s.get("font", "Inter"), [(f, f) for f in FONT_CHOICES],
                                 on_select=lambda e: self._save({"font": e.control.value}, reload_app=True),
                                 width=220)),
            font_preview,
        ])

        minutes = lambda rng: [(str(m), f"{m} min") for m in rng]
        timer = self.section(ft.Icons.TIMER_OUTLINED, "Study timer", "Default focus & break lengths and sounds", [
            ft.Row([
                dropdown("Focus", str(s.get("focus_min", 25)), minutes([10, 15, 20, 25, 30, 40, 45, 50, 60, 90]),
                         on_select=lambda e: self._save({"focus_min": int(e.control.value)}), width=120),
                dropdown("Short break", str(s.get("short_break_min", 5)), minutes([3, 5, 10, 15]),
                         on_select=lambda e: self._save({"short_break_min": int(e.control.value)}), width=130),
                dropdown("Long break", str(s.get("long_break_min", 15)), minutes([10, 15, 20, 25, 30]),
                         on_select=lambda e: self._save({"long_break_min": int(e.control.value)}), width=130),
                dropdown("Long break after", str(s.get("sessions_before_long", 4)),
                         [(str(n), f"{n} sessions") for n in (2, 3, 4, 5, 6)],
                         on_select=lambda e: self._save({"sessions_before_long": int(e.control.value)}), width=150),
            ], spacing=10, wrap=True),
            ft.Container(height=8),
            setting_row("Auto-start breaks", "Begin the break automatically when focus ends.",
                        switch(s.get("auto_start_breaks"), lambda e: self._save({"auto_start_breaks": e.control.value}))),
            setting_row("Auto-start next focus", "Begin focusing again automatically after a break.",
                        switch(s.get("auto_start_focus"), lambda e: self._save({"auto_start_focus": e.control.value}))),
            setting_row("Sounds", "Play a sound when a session ends and for reminders.",
                        switch(s.get("sound_enabled", True), lambda e: self._save({"sound_enabled": e.control.value}))),
            setting_row("Sound", "Choose the alert sound.", ft.Row([
                dropdown("Sound", s.get("sound_name", "chime"), list(SOUNDS.items()),
                         on_select=lambda e: (self._save({"sound_name": e.control.value}),
                                              self.page.run_task(APP.play_sound, e.control.value)), width=170),
                secondary_button("Test", lambda _: self.page.run_task(APP.play_sound, s.get("sound_name", "chime")),
                                 icon=ft.Icons.VOLUME_UP, height=40),
            ], spacing=8, tight=True)),
            setting_row("Volume", "Alert volume.", ft.Slider(
                value=float(s.get("sound_volume", 0.8)), min=0.1, max=1.0, divisions=9, width=220,
                active_color=C.PRIMARY, on_change_end=lambda e: self._save({"sound_volume": round(e.control.value, 2)}))),
        ])

        reminders = self.section(ft.Icons.NOTIFICATIONS_OUTLINED, "Reminders",
                                 "Stay on track with your plan", [
            setting_row("Study reminders", "Show a reminder (with sound) before a planned task starts.",
                        switch(self.prof.get("reminders", True), lambda e: self._save_profile_flag("reminders",
                                                                                                   e.control.value)),
                        divider=False),
            setting_row("Remind me", "How long before the task starts.",
                        dropdown("Lead time", str(s.get("reminder_lead_min", 10)),
                                 [(str(m), f"{m} min before") for m in (0, 5, 10, 15, 30, 60)],
                                 on_select=lambda e: self._save({"reminder_lead_min": int(e.control.value)}),
                                 width=170)),
        ])

        from pages.study_planner import open_google_calendar_dialog

        g = state.GOOGLE
        g_email = g.get("google_email")
        cal_ok = bool(g.get("calendar_connected"))

        cal_rows: list[ft.Control] = [
            setting_row(
                "1. Google Account",
                f"Connected as {g_email}" if g_email else "Not connected — link your Google account first.",
                secondary_button(
                    "Manage account" if g_email else "Connect account",
                    lambda _: open_google_calendar_dialog(on_changed=lambda: self.refresh(reload=True)),
                    icon=ft.Icons.ACCOUNT_CIRCLE_OUTLINED,
                    height=38,
                ),
                divider=False,
            ),
        ]
        if cal_ok:
            cal_rows += [
                setting_row(
                    "2. Google Calendar & Tasks",
                    "Connected · events & tasks sync live with your Study Planner.",
                    ft.Row(
                        [
                            secondary_button(
                                "Sync now",
                                lambda _: APP.sync_calendar_in_background(silent=False),
                                icon=ft.Icons.SYNC,
                                height=38,
                            ),
                            danger_button(
                                "Disconnect",
                                lambda _: (client.api_google_disconnect(), self.refresh(reload=True)),
                                height=38,
                            ),
                        ],
                        spacing=8,
                        tight=True,
                    ),
                ),
                setting_row(
                    "Auto-sync",
                    "Sync automatically when the planner opens, after task changes, and in the background.",
                    switch(
                        s.get("gcal_auto_sync", True),
                        lambda e: self._save({"gcal_auto_sync": e.control.value}),
                    ),
                ),
            ]
        else:
            cal_rows.append(
                setting_row(
                    "2. Google Calendar & Tasks",
                    "Connect Google Calendar to pull events & tasks into the Study Planner.",
                    primary_button(
                        "Connect Calendar",
                        lambda _: open_google_calendar_dialog(on_changed=lambda: self.refresh(reload=True)),
                        icon=ft.Icons.EVENT_AVAILABLE,
                        height=38,
                    ),
                )
            )
        google_sec = self.section(
            ft.Icons.EVENT_NOTE_OUTLINED,
            "Google Account & Calendar",
            "Connect your Google account and sync events & tasks with the Study Planner",
            cal_rows,
        )

        key_set = bool(os.environ.get("GEMINI_API_KEY"))
        from pages.ai_assistant import open_gemini_key_dialog

        ai_sec = self.section(ft.Icons.AUTO_AWESOME, "AI assistant", "Gemini key and answer language", [
            setting_row("Gemini API key", "Set ✓" if key_set else "Not set — AI features use offline fallbacks.",
                        secondary_button("Change key" if key_set else "Add key",
                                         lambda _: open_gemini_key_dialog(on_saved=self.refresh), icon=ft.Icons.KEY,
                                         height=38), divider=False),
            setting_row("Answer language", "Language for chat answers and AI flashcards.",
                        dropdown("Language", s.get("ai_language", "Auto"),
                                 [("Auto", "Same as my question"), ("English", "English"),
                                  ("Bahasa Indonesia", "Bahasa Indonesia"), ("中文", "中文 (Chinese)")],
                                 on_select=lambda e: self._save({"ai_language": e.control.value}), width=220)),
        ])

        account = self.section(ft.Icons.MANAGE_ACCOUNTS_OUTLINED, "Account", "Profile and session", [
            setting_row("Profile details", "Name, school, major, year and bio.",
                        secondary_button("Edit profile", self.edit_profile_dialog, height=38), divider=False),
            setting_row("Sign out", "You can log back in with your email and password.",
                        danger_button("Log out", lambda _: APP.logout(), icon=ft.Icons.LOGOUT, height=38)),
        ])

        return ft.Row([
            ft.Column([appearance, timer], spacing=20, expand=True),
            ft.Column([reminders, google_sec, ai_sec, account], spacing=20, expand=True),
        ], spacing=20, vertical_alignment=ft.CrossAxisAlignment.START)

    # ------------------------------------------------------------ layout
    def render(self) -> None:
        tabs = segmented([("overview", "Overview"), ("settings", "Settings")], self.tab, self.set_tab, item_w=130)
        self.body.content = ft.Column([
            tabs,
            ft.Container(height=4),
            self.overview() if self.tab == "overview" else self.settings(),
        ], spacing=16)

    def build(self) -> ft.Control:
        self.render()
        header = page_header("Profile", "Your account and settings")
        return ft.Row(
            [
                build_sidebar("profile"),
                ft.Container(expand=True, bgcolor=C.BG, content=ft.Column([
                    header,
                    ft.Column([ft.Container(content=self.body, padding=ft.Padding.symmetric(horizontal=36,
                                                                                            vertical=24))],
                              scroll=ft.ScrollMode.AUTO, expand=True),
                ], spacing=0, expand=True)),
            ],
            spacing=0,
            expand=True,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
        )


def build(page: ft.Page) -> ft.Control:
    return ProfilePage(page).build()


def open_settings() -> None:
    _TAB["value"] = "settings"
    APP.go("/profile")
