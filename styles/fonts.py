"""Font choices for Arcadia.

All fonts are Google *variable* fonts, so a single file covers every weight
(Flutter maps FontWeight to the variable "wght" axis). The old app registered
"Inter SemiBold" / "Jakarta Bold" aliases that pointed at one file, which is
why bold text looked inconsistent.
"""
from __future__ import annotations

_GF = "https://raw.githubusercontent.com/google/fonts/main/ofl"

FONT_CHOICES: dict[str, str | None] = {
    "Inter": f"{_GF}/inter/Inter%5Bopsz,wght%5D.ttf",
    "Plus Jakarta Sans": f"{_GF}/plusjakartasans/PlusJakartaSans%5Bwght%5D.ttf",
    "Nunito": f"{_GF}/nunito/Nunito%5Bwght%5D.ttf",
    "Outfit": f"{_GF}/outfit/Outfit%5Bwght%5D.ttf",
    "Lexend": f"{_GF}/lexend/Lexend%5Bwght%5D.ttf",
    "DM Sans": f"{_GF}/dmsans/DMSans%5Bopsz,wght%5D.ttf",
    "System default": None,
}

DEFAULT_FONT = "Inter"

# Headline face for page titles (bundled in assets/fonts, works offline).
DISPLAY_FONT = "Bitter"


def font_map() -> dict[str, str]:
    """Mapping passed to ``page.fonts`` (fonts load once, on first use)."""
    fonts = {name: url for name, url in FONT_CHOICES.items() if url}
    fonts[DISPLAY_FONT] = "fonts/Bitter.ttf"
    return fonts


def resolve(name: str | None) -> str | None:
    """Return the family name to put in ``ft.Theme(font_family=...)``."""
    if not name or name not in FONT_CHOICES:
        name = DEFAULT_FONT
    return name if FONT_CHOICES.get(name) else None
