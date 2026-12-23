"""Log in / sign up page (email + password, stored in the local database)."""
from __future__ import annotations

import flet as ft

from styles import C, NAVY_1, NAVY_2, NAVY_3, WHITE, arcadia_logo
from pages.app import APP
from pages.backend import client
from pages.components import primary_button, text_field, txt

FEATURES = [
    ("01", "AI study assistant", "Ask questions and turn answers into flashcards."),
    ("02", "AI flashcards & quizzes", "Generate decks from any topic or your notes."),
    ("03", "Study planner & timer", "Plan sessions, get reminders, stay focused."),
]


def _feature_row(num: str, title: str, desc: str) -> ft.Row:
    return ft.Row(
        [
            ft.Container(width=38, height=38, border_radius=9, alignment=ft.Alignment.CENTER,
                         border=ft.Border.all(1, ft.Colors.with_opacity(0.18, WHITE)),
                         content=txt(num, 12, "#E8EDF5", ft.FontWeight.W_600)),
            ft.Column([txt(title, 14, WHITE, ft.FontWeight.W_600), txt(desc, 13, "#C3CBDB")], spacing=2),
        ],
        spacing=14,
    )


def _ring(size: float, offset: float) -> ft.Container:
    return ft.Container(width=size, height=size, right=-300 + offset, bottom=-330 + offset,
                        shape=ft.BoxShape.CIRCLE, border=ft.Border.all(1, ft.Colors.with_opacity(0.07, WHITE)))


def brand_panel() -> ft.Container:
    hero = ft.Column(
        [
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                border_radius=999,
                border=ft.Border.all(1, ft.Colors.with_opacity(0.16, WHITE)),
                bgcolor=ft.Colors.with_opacity(0.08, WHITE),
                content=txt("YOUR STUDY SPACE", 11.5, "#E4F2EF", ft.FontWeight.W_600,
                            style=ft.TextStyle(letter_spacing=1.2)),
            ),
            ft.Container(height=22),
            ft.Container(width=580, content=txt("Make every study session count.", 46, WHITE, ft.FontWeight.W_700,
                                                style=ft.TextStyle(letter_spacing=-1.5, height=1.15))),
            ft.Container(height=18),
            ft.Container(width=520, content=txt(
                "Plan focused work, review with AI-made flashcards, and get help whenever a difficult "
                "topic slows you down.", 16, "#C9D2E3", style=ft.TextStyle(height=1.6))),
            ft.Container(height=34),
            ft.Column([_feature_row(*f) for f in FEATURES], spacing=18),
        ],
        spacing=0,
    )
    return ft.Container(
        expand=55,
        gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                                   colors=[NAVY_1, NAVY_2, NAVY_3]),
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
        content=ft.Stack(
            [
                _ring(760, 0),
                _ring(560, 100),
                ft.Container(
                    left=0, right=0, top=0, bottom=0,
                    padding=ft.Padding.only(left=64, right=56, top=48, bottom=44),
                    content=ft.Column(
                        [
                            ft.Row([arcadia_logo(44), txt("Arcadia", 26, WHITE, ft.FontWeight.W_700)], spacing=14),
                            ft.Container(expand=1),
                            hero,
                            ft.Container(expand=1),
                            txt("“Small, focused sessions become meaningful progress.”", 13, "#8F9BB3"),
                        ],
                        spacing=0,
                    ),
                ),
            ],
            expand=True,
        ),
    )


def auth_panel() -> ft.Container:
    st = {"mode": "login", "busy": False}

    name_field = text_field("Full name", hint="Your name", visible=False)
    email_field = text_field("Email", hint="you@example.com", keyboard_type=ft.KeyboardType.EMAIL)
    password_field = text_field("Password", password=True, can_reveal_password=True)
    confirm_field = text_field("Confirm password", password=True, can_reveal_password=True, visible=False)
    error_text = txt("", 13, C.DANGER, visible=False)

    title = txt("Welcome back", 24, C.INK, ft.FontWeight.W_700)
    subtitle = txt("Log in to access your chats, flashcards and planner.", 13.5, C.MUTED)
    submit_label = {"v": None}
    switch_prompt = txt("Don't have an account?", 13, C.MUTED)
    switch_link = ft.TextButton(content="Sign up")
    submit_holder = ft.Container()

    def show_error(msg: str = "") -> None:
        error_text.value = msg
        error_text.visible = bool(msg)

    def build_submit() -> None:
        label = "Log in" if st["mode"] == "login" else "Create account"
        if st["busy"]:
            label = "Please wait…"
        submit_holder.content = primary_button(label, on_click=lambda _: APP.page.run_task(submit),
                                               height=50, disabled=st["busy"])

    def apply_mode() -> None:
        login = st["mode"] == "login"
        title.value = "Welcome back" if login else "Create your account"
        subtitle.value = ("Log in to access your chats, flashcards and planner." if login
                          else "Sign up to save your chats, flashcards and study plans.")
        name_field.visible = not login
        confirm_field.visible = not login
        switch_prompt.value = "Don't have an account?" if login else "Already have an account?"
        switch_link.content = "Sign up" if login else "Log in"
        show_error()
        build_submit()
        APP.page.update()

    def toggle_mode(_=None) -> None:
        st["mode"] = "signup" if st["mode"] == "login" else "login"
        apply_mode()

    switch_link.on_click = toggle_mode

    async def submit(_=None) -> None:
        if st["busy"]:
            return
        email = (email_field.value or "").strip()
        password = password_field.value or ""
        if not email or not password:
            show_error("Please enter your email and password.")
            APP.page.update()
            return
        if st["mode"] == "signup":
            if len(password) < 6:
                show_error("Password must be at least 6 characters.")
                APP.page.update()
                return
            if password != (confirm_field.value or ""):
                show_error("Passwords do not match.")
                APP.page.update()
                return
        show_error()
        st["busy"] = True
        build_submit()
        APP.page.update()
        try:
            import asyncio
            if st["mode"] == "signup":
                await asyncio.to_thread(client.api_signup, (name_field.value or "").strip(), email, password)
            else:
                await asyncio.to_thread(client.api_login, email, password)
        except Exception as exc:
            st["busy"] = False
            build_submit()
            show_error(str(exc))
            APP.page.update()
            return
        st["busy"] = False
        await APP.after_login()

    email_field.on_submit = submit
    password_field.on_submit = submit
    confirm_field.on_submit = submit
    build_submit()

    card_box = ft.Container(
        width=440,
        bgcolor=C.SURFACE,
        border_radius=18,
        padding=ft.Padding.symmetric(horizontal=36, vertical=34),
        border=ft.Border.all(1, C.BORDER),
        shadow=ft.BoxShadow(blur_radius=18, color=C.SHADOW, offset=ft.Offset(0, 4)),
        content=ft.Column(
            [
                title, subtitle, ft.Container(height=6),
                name_field, email_field, password_field, confirm_field,
                error_text,
                submit_holder,
                ft.Row([switch_prompt, switch_link], alignment=ft.MainAxisAlignment.CENTER, spacing=0),
            ],
            spacing=14, horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        ),
    )
    return ft.Container(
        expand=45,
        bgcolor=C.BG,
        alignment=ft.Alignment.CENTER,
        padding=32,
        content=ft.Column([card_box], alignment=ft.MainAxisAlignment.CENTER,
                          horizontal_alignment=ft.CrossAxisAlignment.CENTER, scroll=ft.ScrollMode.AUTO),
    )


def build(page: ft.Page) -> ft.Control:
    return ft.Row([brand_panel(), auth_panel()], spacing=0, expand=True,
                  vertical_alignment=ft.CrossAxisAlignment.STRETCH)
