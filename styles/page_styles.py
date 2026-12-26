"""Shared visual helpers (shadows, radii, logo)."""
from __future__ import annotations

import math

import flet as ft

from .theme import C, WHITE, NAVY

RADIUS_SM = 8
RADIUS_MD = 12
RADIUS_LG = 16
RADIUS_FULL = 999


def card_shadow() -> ft.BoxShadow:
    return ft.BoxShadow(blur_radius=3, color=C.SHADOW, offset=ft.Offset(0, 1))


def modal_shadow() -> ft.BoxShadow:
    return ft.BoxShadow(blur_radius=20, color=C.SHADOW, offset=ft.Offset(0, 6))


def arcadia_logo(size: float = 44) -> ft.Container:
    """Arcadia brand mark (loaded from assets/logo.png)."""
    k = size / 44.0
    return ft.Container(
        width=size,
        height=size,
        border_radius=max(4, 10 * k),
        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        alignment=ft.Alignment.CENTER,
        shadow=ft.BoxShadow(blur_radius=6, color="#33111827", offset=ft.Offset(0, 2)) if size >= 36 else None,
        content=ft.Image(
            src="logo.png",
            width=size,
            height=size,
            fit=ft.BoxFit.CONTAIN,
            filter_quality=ft.FilterQuality.HIGH,
        ),
    )


def suit(name: str, size: float = 18, on_white: bool = False, flipped: bool = False) -> ft.Image:
    """Card suit from the logo: "spade" or "heart" (picks a readable colour in dark mode)."""
    light = C.MODE == "dark" and not on_white
    variant = "light" if light else ("navy" if name == "spade" else "red")
    return ft.Image(src=f"suits/{name}_{variant}.svg", width=size, height=size * 1.1, fit=ft.BoxFit.CONTAIN,
                    rotate=ft.Rotate(math.pi) if flipped else None)


def card_fan(h: float = 200) -> ft.Stack:
    """Three overlapping playing cards, as in the logo (decorative)."""
    w = h * 0.66

    def one(left: float, top: float, angle: float, name: str | None) -> ft.Container:
        if name is None:
            inner = ft.Container(border=ft.Border.all(max(1, h * 0.012), WHITE), border_radius=h * 0.05, expand=True)
        else:
            inner = ft.Container(
                border=ft.Border.all(max(1, h * 0.01), NAVY), border_radius=h * 0.05, expand=True,
                padding=h * 0.04,
                alignment=ft.Alignment.CENTER if name == "spade" else ft.Alignment.TOP_LEFT,
                content=suit(name, h * (0.25 if name == "spade" else 0.13), on_white=True))
        return ft.Container(width=w, height=h, left=left, top=top, padding=h * 0.05, border_radius=h * 0.08,
                            bgcolor="#3A5585" if name is None else WHITE, rotate=ft.Rotate(angle),
                            shadow=ft.BoxShadow(blur_radius=h * 0.08, color="#40000000", offset=ft.Offset(0, h * 0.02)),
                            content=inner)

    return ft.Stack(
        [one(h * 0.10, h * 0.13, -0.24, None), one(h * 0.32, h * 0.06, 0.0, "heart"), one(h * 0.55, h * 0.14, 0.22, "spade")],
        width=h * 1.36, height=h * 1.26,
    )
