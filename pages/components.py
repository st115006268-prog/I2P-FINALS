"""Reusable UI building blocks (buttons, cards, inputs, dialogs, headers)."""
from __future__ import annotations

from typing import Callable, Iterable, Optional

import flet as ft

from styles import C, DISPLAY_FONT, WHITE, card_shadow

from pages.app import APP


def txt(value, size: float = 14, color: Optional[str] = None, weight=None, **kw) -> ft.Text:
    return ft.Text(value, size=size, color=color or C.TEXT, weight=weight, **kw)


def hover_bg(normal: Optional[str], hover: str):
    def handler(e):
        e.control.bgcolor = hover if e.data in (True, "true") else normal
        try:
            e.control.update()
        except Exception:
            pass
    return handler


def _button(label: str, icon, on_click, bg: Optional[str], fg: str, hover: str, border: Optional[str] = None,
            height: float = 44, expand=False, width: Optional[float] = None, tooltip: Optional[str] = None,
            disabled: bool = False, size: float = 14) -> ft.Container:
    row: list[ft.Control] = []
    if icon:
        row.append(ft.Icon(icon, size=size + 4, color=fg))
    if label:
        row.append(ft.Text(label, size=size, weight=ft.FontWeight.W_600, color=fg, no_wrap=True))
    return ft.Container(
        height=height,
        width=width,
        expand=expand,
        bgcolor=bg,
        border=ft.Border.all(1, border) if border else None,
        border_radius=10,
        padding=ft.Padding.symmetric(horizontal=16 if label else 0),
        alignment=ft.Alignment.CENTER if (width is not None or expand) else None,
        ink=True,
        tooltip=tooltip,
        opacity=0.5 if disabled else 1,
        on_click=None if disabled else on_click,
        on_hover=None if disabled else hover_bg(bg, hover),
        content=ft.Row(row, spacing=8, tight=True, alignment=ft.MainAxisAlignment.CENTER,
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
    )


def primary_button(label: str, on_click=None, icon=None, **kw) -> ft.Container:
    return _button(label, icon, on_click, C.PRIMARY, WHITE, C.PRIMARY_HOVER, **kw)


def secondary_button(label: str, on_click=None, icon=None, **kw) -> ft.Container:
    return _button(label, icon, on_click, C.SURFACE, C.PRIMARY_TEXT, C.PRIMARY_FAINT, border=C.INPUT_BORDER, **kw)


def soft_button(label: str, on_click=None, icon=None, **kw) -> ft.Container:
    return _button(label, icon, on_click, C.PRIMARY_SOFT, C.PRIMARY_TEXT, C.PRIMARY_BORDER, **kw)


def danger_button(label: str, on_click=None, icon=None, **kw) -> ft.Container:
    return _button(label, icon, on_click, C.SURFACE, C.DANGER, C.DANGER_SOFT, border=C.DANGER_BORDER, **kw)


def ghost_button(label: str, on_click=None, icon=None, **kw) -> ft.Container:
    return _button(label, icon, on_click, None, C.MUTED, C.SURFACE_HOVER, **kw)


def icon_button(icon, on_click=None, tooltip: Optional[str] = None, color: Optional[str] = None,
                size: float = 36, bg: Optional[str] = None, icon_size: float = 18) -> ft.Container:
    return ft.Container(
        width=size,
        height=size,
        border_radius=10,
        bgcolor=bg,
        alignment=ft.Alignment.CENTER,
        tooltip=tooltip,
        ink=True,
        on_click=on_click,
        on_hover=hover_bg(bg, C.SURFACE_HOVER if bg is None else C.BORDER),
        content=ft.Icon(icon, size=icon_size, color=color or C.MUTED),
    )


def card(content: ft.Control, padding=24, radius: float = 16, **kw) -> ft.Container:
    return ft.Container(
        content=content,
        bgcolor=kw.pop("bgcolor", C.SURFACE),
        border=kw.pop("border", ft.Border.all(1, C.BORDER)),
        border_radius=radius,
        padding=padding,
        shadow=kw.pop("shadow", card_shadow()),
        **kw,
    )


def page_header(title: str, subtitle: str = "", actions: Optional[Iterable[ft.Control]] = None) -> ft.Container:
    return ft.Container(
        height=84,
        bgcolor=C.SURFACE,
        border=ft.Border.only(bottom=ft.BorderSide(1, C.BORDER)),
        padding=ft.Padding.symmetric(horizontal=28),
        content=ft.Row(
            [
                ft.Column(
                    [
                        txt(title, 24, C.INK, ft.FontWeight.W_700, font_family=DISPLAY_FONT,
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                        txt(subtitle, 13.5, C.MUTED, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ],
                    spacing=2,
                    alignment=ft.MainAxisAlignment.CENTER,
                    expand=True,
                ),
                ft.Row(list(actions or []), spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER, tight=True),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=16,
        ),
    )


def _border(radius: float = 10) -> ft.OutlineInputBorder:
    return ft.OutlineInputBorder(border_radius=radius, side=ft.BorderSide(1, C.INPUT_BORDER))


def text_field(label: str = "", value: str = "", hint: str = "", **kw) -> ft.TextField:
    return ft.TextField(
        label=label or None,
        value=value,
        hint_text=hint or None,
        border=kw.pop("border", _border()),
        text_size=kw.pop("text_size", 14),
        color=kw.pop("color", C.INK),
        cursor_color=C.PRIMARY,
        dense=kw.pop("dense", True),
        **kw,
    )


def dropdown(label: str, value: str, options: list[tuple[str, str]], on_select=None, width: Optional[float] = 200,
             **kw) -> ft.Dropdown:
    extra = {"width": width} if width is not None else {}
    if width is None and kw.get("expand") and "expanded_insets" not in kw:
        extra["expanded_insets"] = 0
    return ft.Dropdown(
        label=label,
        value=value,
        border=_border(),
        menu_height=320,
        text_size=14,
        options=[ft.DropdownOption(key=k, text=t) for k, t in options],
        on_select=on_select,
        **extra,
        **kw,
    )


def segmented(options: list[tuple[str, str]], current: str, on_pick: Callable[[str], None],
              item_w: Optional[float] = None, height: float = 38, text_size: float = 13.5) -> ft.Container:
    items = []
    for key, label in options:
        sel = key == current
        items.append(
            ft.Container(
                expand=item_w is None,
                width=item_w,
                height=height,
                border_radius=9,
                alignment=ft.Alignment.CENTER,
                bgcolor=C.SURFACE if sel else None,
                shadow=ft.BoxShadow(blur_radius=3, color=C.SHADOW, offset=ft.Offset(0, 1)) if sel else None,
                on_click=lambda _, k=key: on_pick(k),
                ink=True,
                content=txt(label, text_size, C.PRIMARY_TEXT if sel else C.MUTED,
                            ft.FontWeight.W_600 if sel else ft.FontWeight.W_500),
            )
        )
    return ft.Container(bgcolor=C.SEG_BG, border_radius=12, padding=4,
                        content=ft.Row(items, spacing=0, tight=item_w is not None))


def switch(value: bool, on_change=None) -> ft.Switch:
    return ft.Switch(value=bool(value), active_color=WHITE, active_track_color=C.PRIMARY, on_change=on_change)


def setting_row(title: str, subtitle: str, control: ft.Control, divider: bool = True,
                py: float = 14) -> ft.Container:
    return ft.Container(
        padding=ft.Padding.symmetric(vertical=py),
        border=ft.Border.only(top=ft.BorderSide(1, C.BORDER)) if divider else None,
        content=ft.Row(
            [
                ft.Column([txt(title, 14, C.INK, ft.FontWeight.W_600), txt(subtitle, 12, C.MUTED)],
                          spacing=3, expand=True),
                control,
            ],
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
    )


def dialog(title: str, content: ft.Control, actions: list[ft.Control], width: float = 440,
           icon=None) -> ft.AlertDialog:
    head: list[ft.Control] = []
    if icon:
        head.append(ft.Container(width=36, height=36, border_radius=10, bgcolor=C.PRIMARY_SOFT,
                                 alignment=ft.Alignment.CENTER, content=ft.Icon(icon, size=20, color=C.PRIMARY_TEXT)))
    head.append(txt(title, 20, C.INK, ft.FontWeight.W_700, font_family=DISPLAY_FONT))
    if isinstance(content, ft.Column):
        content.tight = True
    return ft.AlertDialog(
        modal=True,
        bgcolor=C.SURFACE,
        title=ft.Row(head, spacing=12),
        content=ft.Container(width=width, content=ft.Column([content], tight=True, spacing=0)),
        actions=[ft.Row(actions, spacing=10, alignment=ft.MainAxisAlignment.END)],
        shape=ft.RoundedRectangleBorder(radius=18),
    )


def confirm(title: str, message: str, confirm_label: str, on_confirm: Callable[[], None],
            danger: bool = True) -> None:
    def do(_):
        APP.close_dialog()
        on_confirm()

    btn = danger_button(confirm_label, do) if danger else primary_button(confirm_label, do)
    APP.show_dialog(dialog(title, txt(message, 14, C.MUTED), [ghost_button("Cancel", lambda _: APP.close_dialog()), btn],
                           width=380))


def empty_state(icon, title: str, subtitle: str, action: Optional[ft.Control] = None) -> ft.Container:
    controls: list[ft.Control] = [
        ft.Icon(icon, size=44, color=C.SUBTLE),
        txt(title, 17, C.INK, ft.FontWeight.W_700),
        txt(subtitle, 13.5, C.MUTED, text_align=ft.TextAlign.CENTER),
    ]
    if action:
        controls.append(ft.Container(height=6))
        controls.append(action)
    return ft.Container(
        padding=40,
        alignment=ft.Alignment.CENTER,
        content=ft.Column(controls, spacing=8, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
    )


def avatar(initials: str, size: float = 42, picture: str = "", bg: Optional[str] = None) -> ft.Control:
    if picture:
        return ft.Container(width=size, height=size, border_radius=size / 2, bgcolor=bg or C.PRIMARY_SOFT,
                            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                            content=ft.Image(src=picture, width=size, height=size))
    return ft.Container(width=size, height=size, border_radius=size / 2, bgcolor=bg or C.PRIMARY_SOFT,
                        alignment=ft.Alignment.CENTER,
                        content=txt(initials, size * 0.36, WHITE if bg else C.PRIMARY_TEXT, ft.FontWeight.W_700))


def fmt_hours(h: float) -> str:
    """9.5 -> '09:30'; 24 -> '24:00'."""
    whole = int(h)
    minutes = int(round((h - whole) * 60))
    if minutes == 60:
        whole, minutes = whole + 1, 0
    return f"{whole:02d}:{minutes:02d}"


def fmt_minutes(total: int) -> str:
    h, m = divmod(int(total), 60)
    if h and m:
        return f"{h}h {m}m"
    if h:
        return f"{h}h"
    return f"{m}m"


def focus(control: ft.Control) -> None:
    """Focus a TextField whether ``focus()`` is sync or async in the installed Flet version."""
    import inspect

    async def _do():
        try:
            result = control.focus()
            if inspect.isawaitable(result):
                await result
        except Exception:
            pass

    try:
        APP.page.run_task(_do)
    except Exception:
        pass
