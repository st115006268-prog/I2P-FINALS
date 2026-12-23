"""Arcadia design tokens with light & dark palettes.

Every page reads colours from the shared ``C`` object at build time
(``C.PRIMARY``, ``C.SURFACE`` ...). Switching the theme calls ``set_mode()``
which swaps every attribute, then the current page is rebuilt.
"""
from __future__ import annotations

LIGHT = {
    "MODE": "light",
    # brand
    "PRIMARY": "#13766B",
    "PRIMARY_HOVER": "#0F685D",
    "PRIMARY_DARK": "#0F5E55",
    "PRIMARY_SOFT": "#E6F4F1",
    "PRIMARY_FAINT": "#F2F9F7",
    "PRIMARY_TEXT": "#14786C",
    "PRIMARY_DISABLED": "#8CC4BA",
    "PRIMARY_BORDER": "#D5E9E5",
    "ON_PRIMARY": "#FFFFFF",
    # surfaces
    "BG": "#F4F5F7",
    "SURFACE": "#FFFFFF",
    "SURFACE_2": "#F9FAFB",
    "SURFACE_HOVER": "#F3F6F5",
    "CHIP": "#F3F4F6",
    "SEG_BG": "#F1F3F5",
    "BORDER": "#E5E7EB",
    "INPUT_BORDER": "#D9DDE3",
    "GRID": "#ECEEF1",
    # text
    "INK": "#111827",
    "TEXT": "#1F2937",
    "MUTED": "#6B7280",
    "SUBTLE": "#9CA3AF",
    # accents
    "HERO_BG": "#12322C",
    "HERO_TEXT": "#FFFFFF",
    "HERO_SUB": "#A7C4BE",
    "MINT_BTN": "#D5ECE7",
    "NAVY": "#1B2337",
    "DANGER": "#C0392B",
    "DANGER_SOFT": "#FDF3F2",
    "DANGER_BORDER": "#F1C9C4",
    "SUCCESS": "#15803D",
    "SUCCESS_SOFT": "#E6F4EA",
    "WARNING": "#B45309",
    "WARNING_SOFT": "#FEF3C7",
    "BREAK": "#6A5FCF",
    "BREAK_SOFT": "#EFEEFB",
    "SHADOW": "#14111827",
    "OVERLAY_TEXT": "#FFFFFF",
}

DARK = {
    "MODE": "dark",
    "PRIMARY": "#2BA392",
    "PRIMARY_HOVER": "#34B5A3",
    "PRIMARY_DARK": "#1E8476",
    "PRIMARY_SOFT": "#16302C",
    "PRIMARY_FAINT": "#132522",
    "PRIMARY_TEXT": "#5FD0BF",
    "PRIMARY_DISABLED": "#2E5A53",
    "PRIMARY_BORDER": "#24453F",
    "ON_PRIMARY": "#FFFFFF",
    "BG": "#0F1417",
    "SURFACE": "#171D21",
    "SURFACE_2": "#1C2328",
    "SURFACE_HOVER": "#20292E",
    "CHIP": "#232B31",
    "SEG_BG": "#11171A",
    "BORDER": "#2A3339",
    "INPUT_BORDER": "#36414A",
    "GRID": "#232C31",
    "INK": "#F3F4F6",
    "TEXT": "#E5E7EB",
    "MUTED": "#9AA4AE",
    "SUBTLE": "#6B7680",
    "HERO_BG": "#0C2420",
    "HERO_TEXT": "#FFFFFF",
    "HERO_SUB": "#8FB5AD",
    "MINT_BTN": "#2BA392",
    "NAVY": "#1B2337",
    "DANGER": "#F07167",
    "DANGER_SOFT": "#2A1A1A",
    "DANGER_BORDER": "#5A2B27",
    "SUCCESS": "#4ADE80",
    "SUCCESS_SOFT": "#14291C",
    "WARNING": "#FBBF24",
    "WARNING_SOFT": "#2B2412",
    "BREAK": "#9C94F0",
    "BREAK_SOFT": "#221F3A",
    "SHADOW": "#40000000",
    "OVERLAY_TEXT": "#FFFFFF",
}

# Task / calendar category colours ("blue" = imported from Google Calendar)
TASK_LIGHT = {
    "teal":   {"dot": "#13766B", "bg": "#E9F5F2", "edge": "#13766B", "line": "#CDE6E0", "text": "#0E6157"},
    "purple": {"dot": "#6A5FCF", "bg": "#EFEEFB", "edge": "#7168C9", "line": "#DCD9F4", "text": "#5A52B5"},
    "orange": {"dot": "#E0782A", "bg": "#FCF1E7", "edge": "#E5893D", "line": "#F6DCC4", "text": "#D16A1C"},
    "gray":   {"dot": "#9CA3AF", "bg": "#F3F4F6", "edge": "#C3C8CF", "line": "#E5E7EB", "text": "#6B7280"},
    "blue":   {"dot": "#3B82F6", "bg": "#EAF2FE", "edge": "#3B82F6", "line": "#CFE0FB", "text": "#1D4ED8"},
}
TASK_DARK = {
    "teal":   {"dot": "#2BA392", "bg": "#16302C", "edge": "#2BA392", "line": "#24453F", "text": "#7FDCCD"},
    "purple": {"dot": "#9C94F0", "bg": "#221F3A", "edge": "#9C94F0", "line": "#36325A", "text": "#C4BEFA"},
    "orange": {"dot": "#F59E5B", "bg": "#2E2116", "edge": "#F59E5B", "line": "#4A3422", "text": "#FBC08F"},
    "gray":   {"dot": "#9CA3AF", "bg": "#22292E", "edge": "#6B7680", "line": "#323B41", "text": "#B4BCC4"},
    "blue":   {"dot": "#60A5FA", "bg": "#172437", "edge": "#60A5FA", "line": "#263B57", "text": "#A5C8FB"},
}

TASK_CATEGORIES = [
    ("teal", "Study / Review"),
    ("purple", "Deep work"),
    ("orange", "Assignment"),
    ("gray", "Personal"),
    ("blue", "Google Calendar"),
]


class Palette:
    """Mutable attribute bag. Read colours as ``C.PRIMARY`` at build time."""

    MODE = "light"

    def task(self, key: str) -> dict:
        table = TASK_DARK if self.MODE == "dark" else TASK_LIGHT
        return table.get(key) or table["teal"]


C = Palette()


def set_mode(mode: str) -> None:
    values = DARK if mode == "dark" else LIGHT
    for k, v in values.items():
        setattr(C, k, v)


set_mode("light")

# Static colours that do not change with the theme
WHITE = "#FFFFFF"
NAVY = "#1B2337"
NAVY_1 = "#111827"
NAVY_2 = "#162033"
NAVY_3 = "#1B2337"
