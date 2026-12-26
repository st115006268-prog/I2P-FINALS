"""Arcadia design tokens with light & dark palettes.

Every page reads colours from the shared ``C`` object at build time
(``C.PRIMARY``, ``C.SURFACE`` ...). Switching the theme calls ``set_mode()``
which swaps every attribute, then the current page is rebuilt.
"""
from __future__ import annotations

LIGHT = {
    "MODE": "light",
    # brand
    "PRIMARY": "#22386B",
    "PRIMARY_HOVER": "#1B2A4A",
    "PRIMARY_DARK": "#1B2A4A",
    "PRIMARY_SOFT": "#E4EAF6",
    "PRIMARY_FAINT": "#F2F5FB",
    "PRIMARY_TEXT": "#22386B",
    "PRIMARY_DISABLED": "#A5B2CD",
    "PRIMARY_BORDER": "#C8D3E9",
    "ON_PRIMARY": "#FFFFFF",
    # surfaces
    "BG": "#ECEFF6",
    "SURFACE": "#FFFFFF",
    "SURFACE_2": "#F6F8FC",
    "SURFACE_HOVER": "#EEF2F9",
    "CHIP": "#EBEFF7",
    "SEG_BG": "#DFE5F0",
    "BORDER": "#D9E0ED",
    "INPUT_BORDER": "#C3CDDF",
    "GRID": "#E4E9F3",
    # text
    "INK": "#16213B",
    "TEXT": "#27324C",
    "MUTED": "#5A6580",
    "SUBTLE": "#808BA4",
    # accents
    "HERO_BG": "#1B2A4A",
    "HERO_TEXT": "#FFFFFF",
    "HERO_SUB": "#B4C1DD",
    "MINT_BTN": "#FFFFFF",
    "NAVY": "#1B2A4A",
    "DANGER": "#C1121F",
    "DANGER_SOFT": "#FCEEEF",
    "DANGER_BORDER": "#EFC3C7",
    "SUCCESS": "#15803D",
    "SUCCESS_SOFT": "#E6F4EA",
    "WARNING": "#B45309",
    "WARNING_SOFT": "#FEF3C7",
    "BREAK": "#C1121F",
    "BREAK_SOFT": "#F9E3E5",
    "SHADOW": "#1A1B2A4A",
    "OVERLAY_TEXT": "#FFFFFF",
    # sidebar (the logo's book cover: navy with a red spine)
    "SPINE": "#C1121F",
    "SPINE_HOVER": "#A30E1A",
    "SIDE_BG": "#1B2A4A",
    "SIDE_TEXT": "#E8EDF8",
    "SIDE_MUTED": "#A9B7D6",
    "SIDE_HOVER": "#2A3C66",
    "SIDE_ACTIVE": "#FFFFFF",
    "SIDE_ACTIVE_TEXT": "#1B2A4A",
    "SIDE_BORDER": "#36497A",
}

DARK = {
    "MODE": "dark",
    "PRIMARY": "#5B82D0",
    "PRIMARY_HOVER": "#6C92DD",
    "PRIMARY_DARK": "#4468B0",
    "PRIMARY_SOFT": "#22325A",
    "PRIMARY_FAINT": "#1B294A",
    "PRIMARY_TEXT": "#A9C1F2",
    "PRIMARY_DISABLED": "#3A4B75",
    "PRIMARY_BORDER": "#34477A",
    "ON_PRIMARY": "#FFFFFF",
    "BG": "#0E1629",
    "SURFACE": "#172240",
    "SURFACE_2": "#1C2849",
    "SURFACE_HOVER": "#223054",
    "CHIP": "#243257",
    "SEG_BG": "#101A31",
    "BORDER": "#2B3A61",
    "INPUT_BORDER": "#3B4C78",
    "GRID": "#222F52",
    "INK": "#F2F5FC",
    "TEXT": "#DDE4F3",
    "MUTED": "#A0ADCB",
    "SUBTLE": "#7785A8",
    "HERO_BG": "#22386B",
    "HERO_TEXT": "#FFFFFF",
    "HERO_SUB": "#B9C8EA",
    "MINT_BTN": "#5B82D0",
    "NAVY": "#1B2A4A",
    "DANGER": "#F0808A",
    "DANGER_SOFT": "#3A1F30",
    "DANGER_BORDER": "#6B3345",
    "SUCCESS": "#4ADE80",
    "SUCCESS_SOFT": "#14291C",
    "WARNING": "#FBBF24",
    "WARNING_SOFT": "#2B2412",
    "BREAK": "#D94654",
    "BREAK_SOFT": "#3A1F30",
    "SHADOW": "#50000000",
    "OVERLAY_TEXT": "#FFFFFF",
    # sidebar (the logo's book cover: navy with a red spine)
    "SPINE": "#C1121F",
    "SPINE_HOVER": "#A30E1A",
    "SIDE_BG": "#121C36",
    "SIDE_TEXT": "#E8EDF8",
    "SIDE_MUTED": "#A9B7D6",
    "SIDE_HOVER": "#1F2D52",
    "SIDE_ACTIVE": "#5B82D0",
    "SIDE_ACTIVE_TEXT": "#FFFFFF",
    "SIDE_BORDER": "#2B3A61",
}

# Task / calendar category colours ("blue" = imported from Google Calendar)
TASK_LIGHT = {
    "teal":   {"dot": "#22386B", "bg": "#E4EAF6", "edge": "#22386B", "line": "#C8D3E9", "text": "#22386B"},
    "purple": {"dot": "#6A5FCF", "bg": "#EFEEFB", "edge": "#7168C9", "line": "#DCD9F4", "text": "#5A52B5"},
    "orange": {"dot": "#E0782A", "bg": "#FCF1E7", "edge": "#E5893D", "line": "#F6DCC4", "text": "#D16A1C"},
    "gray":   {"dot": "#9CA3AF", "bg": "#F3F4F6", "edge": "#C3C8CF", "line": "#E5E7EB", "text": "#6B7280"},
    "blue":   {"dot": "#1E8FC4", "bg": "#E3F3FA", "edge": "#1E8FC4", "line": "#BFE1F0", "text": "#11648C"},
}
TASK_DARK = {
    "teal":   {"dot": "#7FA2E8", "bg": "#22325A", "edge": "#7FA2E8", "line": "#34477A", "text": "#BCD0F7"},
    "purple": {"dot": "#9C94F0", "bg": "#221F3A", "edge": "#9C94F0", "line": "#36325A", "text": "#C4BEFA"},
    "orange": {"dot": "#F59E5B", "bg": "#2E2116", "edge": "#F59E5B", "line": "#4A3422", "text": "#FBC08F"},
    "gray":   {"dot": "#9CA3AF", "bg": "#22292E", "edge": "#6B7680", "line": "#323B41", "text": "#B4BCC4"},
    "blue":   {"dot": "#4DB8E6", "bg": "#133449", "edge": "#4DB8E6", "line": "#22506B", "text": "#A3DCF4"},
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
NAVY = "#1B2A4A"
NAVY_1 = "#1B2A4A"
NAVY_2 = "#1B2A4A"
NAVY_3 = "#1B2A4A"
