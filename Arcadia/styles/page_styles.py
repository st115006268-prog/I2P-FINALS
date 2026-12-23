"""Shared visual helpers (shadows, radii, logo)."""
from __future__ import annotations

import flet as ft

from .theme import C, WHITE, NAVY

RADIUS_SM = 8
RADIUS_MD = 12
RADIUS_LG = 16
RADIUS_FULL = 999


def card_shadow() -> ft.BoxShadow:
    return ft.BoxShadow(blur_radius=6, color=C.SHADOW, offset=ft.Offset(0, 2))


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
