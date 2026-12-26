"""Study timer page — Pomodoro with configurable focus & break lengths.

The countdown itself lives in ``pages.timer_engine.ENGINE`` so it keeps running
(with a floating mini timer and an end-of-session sound) on every other page.
"""
from __future__ import annotations

from datetime import date, datetime

import flet as ft

from styles import C, WHITE
from pages.app import APP, SOUNDS
from pages.backend import client, state
from pages.components import (
    card, dropdown, fmt_minutes, ghost_button, page_header, primary_button, secondary_button, segmented,
    setting_row, switch, text_field, txt,
)
from pages.sidebar import build_sidebar
from pages.timer_engine import ENGINE, MAX_MINUTES

FOCUS_PRESETS = [15, 25, 45, 60, 90]
DIAL = 236


class TimerPage:
    def __init__(self, page: ft.Page):
        self.page = page
        ENGINE.load_settings(state.SETTINGS)
        self.phase_pill = txt("", 12.5, C.PRIMARY_TEXT, ft.FontWeight.W_700)
        self.pill_box = ft.Container(border_radius=999, padding=ft.Padding.symmetric(horizontal=14, vertical=5),
                                     content=self.phase_pill)
        self.clock = txt("", 58, C.INK, ft.FontWeight.W_700)
        self.sub = txt("", 14, C.MUTED)
        self.ring = ft.ProgressRing(width=DIAL, height=DIAL, stroke_width=8, value=1, stroke_cap=ft.StrokeCap.ROUND)
        self.start_icon = ft.Icon(ft.Icons.PLAY_ARROW_ROUNDED, color=WHITE, size=24)
        self.start_label = txt("Start", 16, WHITE, ft.FontWeight.W_600)
        self.start_btn = ft.Container(
            width=144, height=48, border_radius=13, alignment=ft.Alignment.CENTER, ink=True,
            on_click=lambda _: ENGINE.toggle(),
            content=ft.Row([self.start_icon, self.start_label], spacing=6, alignment=ft.MainAxisAlignment.CENTER),
        )
        self.dots = ft.Row(spacing=8, alignment=ft.MainAxisAlignment.CENTER)
        self.hint = txt("", 13.5, C.MUTED, text_align=ft.TextAlign.CENTER)
        self.phase_tabs = ft.Container()
        self.preset_row = ft.Row(spacing=8, run_spacing=8, alignment=ft.MainAxisAlignment.CENTER, wrap=True)
        self.label_field = text_field("What are you studying?", ENGINE.label, "e.g. Linear algebra — chapter 3",
                                      on_change=self._on_label, expand=True)
        self.custom = text_field("", "", "Minutes", width=104, input_filter=ft.NumbersOnlyInputFilter(),
                                 on_submit=self._apply_custom)
        ENGINE.listen(self.sync)
        ENGINE.listen_tick(self.tick)

    # ------------------------------------------------------------ engine -> UI
    def tick(self) -> None:
        """Every second: only update the big clock and the ring (no rebuilding, no page refresh)."""
        self.clock.value = ENGINE.clock
        self.ring.value = ENGINE.progress
        try:
            self.clock.update()
            self.ring.update()
        except Exception:
            pass

    def sync(self) -> None:
        is_break = ENGINE.is_break
        color = C.BREAK if is_break else C.PRIMARY
        soft = C.BREAK_SOFT if is_break else C.PRIMARY_SOFT
        self.phase_pill.value = ENGINE.phase_label.upper() + (" · RUNNING" if ENGINE.running else "")
        self.phase_pill.color = color
        self.pill_box.bgcolor = soft
        self.clock.value = ENGINE.clock
        self.sub.value = f"of {ENGINE.total // 60} min"
        self.ring.value = ENGINE.progress
        self.ring.color = color
        self.ring.bgcolor = soft
        self.start_icon.icon = ft.Icons.PAUSE_ROUNDED if ENGINE.running else ft.Icons.PLAY_ARROW_ROUNDED
        self.start_label.value = "Pause" if ENGINE.running else ("Resume" if 0 < ENGINE.remaining < ENGINE.total
                                                                 else "Start")
        self.start_btn.bgcolor = color
        n = ENGINE.sessions_before_long
        done_in_cycle = ENGINE.completed_focus % n
        self.dots.controls = [
            ft.Container(width=12, height=12, border_radius=6,
                         bgcolor=C.PRIMARY if i < done_in_cycle else C.BORDER,
                         tooltip=f"Focus session {i + 1} of {n}")
            for i in range(n)
        ]
        if ENGINE.running:
            self.hint.value = ("Relax — stretch, drink some water, look away from the screen." if is_break
                               else "Stay focused — you got this! Switching pages won't stop the timer.")
        elif 0 < ENGINE.remaining < ENGINE.total:
            self.hint.value = "Paused. Resume when you're ready."
        else:
            nxt = "long break" if (ENGINE.completed_focus and ENGINE.completed_focus % n == 0 and is_break) else ""
            self.hint.value = (f"Time for a {nxt or 'break'}. Press Start when ready." if is_break
                               else f"Focus {ENGINE.focus_min} min → break {ENGINE.short_break_min} min. "
                                    f"Long break ({ENGINE.long_break_min} min) after {n} sessions.")
        self.phase_tabs.content = segmented(
            [("focus", "Focus"), ("short_break", "Short break"), ("long_break", "Long break")],
            ENGINE.phase, lambda p: ENGINE.set_phase(p), item_w=None, height=34, text_size=13,
        )
        self._render_presets()
        try:
            self.page.update()
        except Exception:
            pass

    def _render_presets(self) -> None:
        items = []
        for m in FOCUS_PRESETS:
            sel = ENGINE.phase == "focus" and ENGINE.total == m * 60
            items.append(ft.Container(
                width=76, height=38, border_radius=11, alignment=ft.Alignment.CENTER, ink=True,
                bgcolor=C.PRIMARY_SOFT if sel else C.SURFACE,
                border=ft.Border.all(1.5 if sel else 1, C.PRIMARY if sel else C.INPUT_BORDER),
                on_click=lambda _, mm=m: self._set_focus(mm),
                content=txt(f"{m} min", 13.5, C.PRIMARY_TEXT if sel else C.TEXT,
                            ft.FontWeight.W_600 if sel else ft.FontWeight.W_500),
            ))
        self.preset_row.controls = items

    # ------------------------------------------------------------ actions
    def _set_focus(self, minutes: int) -> None:
        ENGINE.set_focus_minutes(minutes)
        client.api_update_settings({"focus_min": minutes})

    def _apply_custom(self, _=None) -> None:
        raw = (self.custom.value or "").strip()
        if not raw.isdigit() or not 1 <= int(raw) <= MAX_MINUTES:
            APP.toast(f"Enter a number between 1 and {MAX_MINUTES}.", kind="warning")
            return
        self.custom.value = ""
        self._set_focus(int(raw))

    def _on_label(self, e) -> None:
        ENGINE.label = (e.control.value or "").strip()

    def _save_setting(self, key: str, value) -> None:
        client.api_update_settings({key: value})
        ENGINE.load_settings(state.SETTINGS)
        ENGINE.notify()

    def _pick_task(self, e) -> None:
        if e.control.value:
            self.label_field.value = e.control.value
            ENGINE.label = e.control.value
            try:
                self.label_field.update()
            except Exception:
                pass

    # ------------------------------------------------------------ layout
    def dial_card(self) -> ft.Container:
        dial = ft.Stack([
            self.ring,
            ft.Container(width=DIAL, height=DIAL, alignment=ft.Alignment.CENTER,
                         content=ft.Column([self.pill_box, self.clock, self.sub], spacing=2,
                                           alignment=ft.MainAxisAlignment.CENTER,
                                           horizontal_alignment=ft.CrossAxisAlignment.CENTER)),
        ], width=DIAL, height=DIAL)
        return card(
            ft.Column([
                ft.Container(content=self.phase_tabs, padding=ft.Padding.symmetric(horizontal=8)),
                ft.Container(height=6),
                dial,
                ft.Container(height=4),
                self.dots,
                ft.Container(height=6),
                ft.Row([
                    self.start_btn,
                    secondary_button("Reset", lambda _: ENGINE.reset(), icon=ft.Icons.REFRESH, height=48),
                    secondary_button("Skip", lambda _: ENGINE.skip(), icon=ft.Icons.SKIP_NEXT, height=48,
                                     tooltip="Go to the next phase"),
                ], spacing=10, alignment=ft.MainAxisAlignment.CENTER),
                ft.Container(height=2),
                self.hint,
                ft.Divider(height=20, color=C.BORDER),
                txt("FOCUS LENGTH", 12, C.MUTED, ft.FontWeight.W_600),
                self.preset_row,
                ft.Row([txt("Custom:", 13.5, C.MUTED), self.custom,
                        primary_button("Set", self._apply_custom, height=38)],
                       spacing=10, alignment=ft.MainAxisAlignment.CENTER),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=7),
            padding=ft.Padding.symmetric(horizontal=24, vertical=20),
            radius=20,
            col={"xs": 12, "xl": 7},
        )

    def side_cards(self) -> ft.Column:
        s = state.SETTINGS
        today = date.today()
        try:
            from pages.reminders import next_task_today

            nxt = next_task_today()
        except Exception:
            nxt = None
        try:
            today_tasks = [
                t for t in client.api_get_tasks()
                if t["day"] <= today <= t.get("end_day", t["day"]) and not t["done"]
            ]
        except Exception:
            today_tasks = []

        task_picker = dropdown("…or pick from today's planner", None,
                               [(t["title"], t["title"]) for t in today_tasks] or [("", "No open tasks today")],
                               on_select=self._pick_task, width=None, expand=True)

        minute_opts = lambda rng: [(str(m), f"{m} min") for m in rng]
        breaks = card(ft.Column([
            txt("Focus & break settings", 17.5, C.INK, ft.FontWeight.W_700),
            txt("Saved to your profile and used every time.", 12.5, C.MUTED),
            ft.Container(height=2),
            ft.Row([
                dropdown("Focus", str(s.get("focus_min", 25)), minute_opts([10, 15, 20, 25, 30, 40, 45, 50, 60, 90]),
                         on_select=lambda e: (self._save_setting("focus_min", int(e.control.value)),
                                              ENGINE.set_focus_minutes(int(e.control.value))),
                         width=None, expand=True),
                dropdown("Short break", str(s.get("short_break_min", 5)), minute_opts([3, 5, 10, 15]),
                         on_select=lambda e: self._save_setting("short_break_min", int(e.control.value)),
                         width=None, expand=True),
                dropdown("Long break", str(s.get("long_break_min", 15)), minute_opts([10, 15, 20, 25, 30]),
                         on_select=lambda e: self._save_setting("long_break_min", int(e.control.value)),
                         width=None, expand=True),
            ], spacing=8),
            ft.Row([
                dropdown("Long break after", str(s.get("sessions_before_long", 4)),
                         [(str(n), f"{n} focus sessions") for n in (2, 3, 4, 5, 6)],
                         on_select=lambda e: self._save_setting("sessions_before_long", int(e.control.value)),
                         width=None, expand=True),
            ]),
            setting_row("Auto-start breaks", "Start the break as soon as focus ends.",
                        switch(s.get("auto_start_breaks"), lambda e: self._save_setting("auto_start_breaks",
                                                                                        e.control.value)), py=10),
            setting_row("Auto-start next focus", "Start focusing again after the break.",
                        switch(s.get("auto_start_focus"), lambda e: self._save_setting("auto_start_focus",
                                                                                       e.control.value)), py=10),
            setting_row("Sound when a session ends", f"Current sound: {SOUNDS.get(s.get('sound_name'), 'Chime')}",
                        ft.Row([
                            ft.Container(content=ft.Icon(ft.Icons.VOLUME_UP, size=18, color=C.PRIMARY_TEXT), padding=6,
                                         border_radius=8, ink=True, tooltip="Test sound",
                                         on_click=lambda _: self.page.run_task(APP.play_sound,
                                                                               s.get("sound_name", "chime"))),
                            switch(s.get("sound_enabled", True),
                                   lambda e: self._save_setting("sound_enabled", e.control.value)),
                        ], spacing=4, tight=True), py=10),
        ], spacing=8), padding=20, radius=20)

        if nxt:
            nxt_when = "all day" if nxt.get("all_day") else (
                f"at {int(nxt['start']):02d}:{int(round(nxt['start'] % 1 * 60)):02d}"
            )
            nxt_text = f"Next on your planner: {nxt['title']} ({nxt_when})"
        else:
            nxt_text = "Nothing else planned today."

        subject = card(ft.Column([
            txt("Session label", 17.5, C.INK, ft.FontWeight.W_700),
            ft.Row([self.label_field]),
            ft.Row([task_picker]),
            txt(nxt_text, 12.5, C.MUTED, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
        ], spacing=10), padding=20, radius=20)

        return ft.Column([subject, breaks], spacing=16, col={"xs": 12, "xl": 5})

    def build(self) -> ft.Control:
        header = page_header("Study timer", "Pomodoro focus sessions with breaks")
        body = ft.Container(
            padding=ft.Padding.symmetric(horizontal=24, vertical=20),
            content=ft.ResponsiveRow(
                [self.dial_card(), self.side_cards()],
                spacing=20,
                run_spacing=20,
                vertical_alignment=ft.CrossAxisAlignment.START,
            ),
        )
        self.sync()
        return ft.Row(
            [
                build_sidebar("timer"),
                ft.Container(expand=True, bgcolor=C.BG, content=ft.Column(
                    [header, ft.Column([body], scroll=ft.ScrollMode.AUTO, expand=True)], spacing=0, expand=True)),
            ],
            spacing=0,
            expand=True,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
        )


def build(page: ft.Page) -> ft.Control:
    return TimerPage(page).build()
