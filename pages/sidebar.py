"""Unified sidebar used by every page after sign-in."""
from __future__ import annotations

from typing import Callable, Optional

import flet as ft

from styles import C, arcadia_logo, WHITE
from pages.app import APP
from pages.backend import client, state
from pages.components import avatar, hover_bg, txt

SIDEBAR_W = 300

_SIDEBAR_LISTENERS: list[Callable[[], None]] = []


def refresh_all_sidebars() -> None:
    for cb in list(_SIDEBAR_LISTENERS):
        try:
            cb()
        except Exception:
            _SIDEBAR_LISTENERS.remove(cb)


def clear_listeners() -> None:
    _SIDEBAR_LISTENERS.clear()


def build_sidebar(
    active_tab: str,
    chat_list_control: Optional[ft.Control] = None,
    on_new_chat: Optional[Callable] = None,
) -> ft.Container:
    active = {"ai": "assistant", "studyview": "flashcards"}.get(active_tab, active_tab)

    def nav_item(key: str, label: str, icon, route: str, badge: Optional[str] = None) -> ft.Container:
        sel = active == key
        row: list[ft.Control] = [
            ft.Icon(icon, size=21, color=C.PRIMARY if sel else C.MUTED),
            txt(label, 15.5, C.PRIMARY if sel else C.INK, ft.FontWeight.W_600 if sel else ft.FontWeight.W_500,
                no_wrap=True),
        ]
        if badge:
            row.append(ft.Container(
                content=txt(badge, 10, C.MUTED, ft.FontWeight.W_500, no_wrap=True),
                bgcolor=C.CHIP, border_radius=999,
                padding=ft.Padding.symmetric(horizontal=7, vertical=2),
            ))
        normal = C.PRIMARY_SOFT if sel else None
        return ft.Container(
            height=48,
            border_radius=12,
            bgcolor=normal,
            padding=ft.Padding.symmetric(horizontal=14),
            ink=True,
            on_hover=None if sel else hover_bg(normal, C.SURFACE_HOVER),
            on_click=lambda _: APP.go(route),
            content=ft.Row(row, spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        )

    def new_chat(e=None):
        if on_new_chat is not None:
            on_new_chat(e)
            return
        try:
            state.CURRENT_CHAT_ID = client.api_create_chat()["chat_id"]
        except Exception:
            pass
        APP.go("/ai-assistant")

    if chat_list_control is None:
        chats_col = ft.Column(spacing=2, scroll=ft.ScrollMode.AUTO, expand=True)

        def render_chats():
            try:
                chats = client.api_get_chats()
            except Exception:
                chats = []
            rows = []
            for c in chats[:30]:
                def open_chat(_, cid=c["chat_id"]):
                    state.CURRENT_CHAT_ID = cid
                    APP.go("/ai-assistant")

                rows.append(ft.Container(
                    height=42,
                    border_radius=10,
                    padding=ft.Padding.only(left=14, right=10),
                    ink=True,
                    on_hover=hover_bg(None, C.SURFACE_HOVER),
                    on_click=open_chat,
                    content=ft.Row(
                        [
                            ft.Icon(ft.Icons.CHAT_BUBBLE_OUTLINE, size=17, color=C.SUBTLE),
                            txt(c["title"], 14, C.MUTED, expand=True, max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS),
                        ],
                        spacing=10,
                    ),
                ))
            chats_col.controls = rows

        render_chats()
        chat_list_control = chats_col

    initials_text = state.USER.get("initials", "ST")
    name_ctrl = txt(state.USER.get("name", "Student"), 14.5, C.INK, ft.FontWeight.W_600, max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS)
    email_ctrl = txt(state.USER.get("email", ""), 11.5, C.MUTED, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)

    def _gcal_status() -> tuple[str, str, str]:
        g = state.GOOGLE
        if g.get("calendar_connected"):
            return ft.Icons.EVENT_AVAILABLE, C.PRIMARY, "Google Calendar synced"
        if g.get("google_email"):
            return ft.Icons.ACCOUNT_CIRCLE_OUTLINED, C.PRIMARY, "Google account linked · Connect Calendar"
        return ft.Icons.EVENT_NOTE_OUTLINED, C.SUBTLE, "Connect Google Calendar"

    ic0, col0, lbl0 = _gcal_status()
    sync_icon = ft.Icon(ic0, size=15, color=col0)
    sync_txt = txt(lbl0, 12, C.MUTED, expand=True)

    def update_user_card():
        name_ctrl.value = state.USER.get("name", "Student")
        email_ctrl.value = state.USER.get("email", "")
        ic, col, lbl = _gcal_status()
        sync_icon.icon = ic
        sync_icon.color = col
        sync_txt.value = lbl
        try:
            name_ctrl.update()
            email_ctrl.update()
            sync_icon.update()
            sync_txt.update()
        except Exception:
            pass

    _SIDEBAR_LISTENERS.append(update_user_card)

    is_profile = active == "profile"
    user_card = ft.Container(
        height=68,
        border_radius=12,
        bgcolor=C.PRIMARY_FAINT if is_profile else C.SURFACE,
        border=ft.Border.all(1, C.PRIMARY_BORDER if is_profile else C.BORDER),
        padding=ft.Padding.symmetric(horizontal=12),
        ink=True,
        on_click=lambda _: APP.go("/profile"),
        content=ft.Row(
            [
                avatar(initials_text, 40, state.USER.get("picture", "")),
                ft.Column([name_ctrl, email_ctrl], spacing=1, expand=True, alignment=ft.MainAxisAlignment.CENTER),
                ft.Icon(ft.Icons.SETTINGS_OUTLINED, size=18, color=C.SUBTLE, tooltip="Profile & settings"),
            ],
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
    )

    def open_gcal(_=None):
        from pages.study_planner import open_google_calendar_dialog

        open_google_calendar_dialog()

    sync_note = ft.Container(
        padding=ft.Padding.symmetric(horizontal=14, vertical=8),
        border_radius=10,
        ink=True,
        on_hover=hover_bg(None, C.SURFACE_HOVER),
        on_click=open_gcal,
        tooltip="Click to connect or manage Google Account & Calendar sync",
        content=ft.Row([sync_icon, sync_txt], spacing=8),
    )

    return ft.Container(
        width=SIDEBAR_W,
        bgcolor=C.SURFACE,
        border=ft.Border.only(right=ft.BorderSide(1, C.BORDER)),
        padding=ft.Padding.only(left=18, top=28, right=18, bottom=16),
        content=ft.Column(
            [
                ft.Container(
                    padding=ft.Padding.only(left=8),
                    content=ft.Row([arcadia_logo(42), txt("Arcadia", 24, C.INK, ft.FontWeight.W_700)], spacing=12),
                ),
                ft.Container(height=24),
                ft.Container(
                    height=48,
                    border_radius=12,
                    bgcolor=C.PRIMARY,
                    alignment=ft.Alignment.CENTER,
                    ink=True,
                    on_hover=hover_bg(C.PRIMARY, C.PRIMARY_HOVER),
                    on_click=new_chat,
                    content=ft.Row([ft.Icon(ft.Icons.ADD, color=WHITE, size=20),
                                    txt("New study chat", 15, WHITE, ft.FontWeight.W_600)],
                                   spacing=8, alignment=ft.MainAxisAlignment.CENTER),
                ),
                ft.Container(height=18),
                nav_item("assistant", "AI Assistant", ft.Icons.AUTO_AWESOME_OUTLINED, "/ai-assistant"),
                nav_item("flashcards", "Flashcards", ft.Icons.LAYERS_OUTLINED, "/flashcards"),
                nav_item("planner", "Study planner", ft.Icons.CALENDAR_MONTH_OUTLINED, "/studyplanner",
                         badge="To-do · Calendar"),
                nav_item("timer", "Study timer", ft.Icons.TIMER_OUTLINED, "/studytimer"),
                nav_item("profile", "Profile & settings", ft.Icons.PERSON_OUTLINE, "/profile"),
                sync_note,
                ft.Container(height=22),
                ft.Container(padding=ft.Padding.only(left=10, bottom=6),
                             content=txt("RECENT CHATS", 12, C.MUTED, ft.FontWeight.W_600)),
                ft.Container(content=chat_list_control, expand=True),
                ft.Container(height=10),
                user_card,
            ],
            spacing=4,
            expand=True,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        ),
    )
