"""
ui/theme.py — Design Tokens
============================
THE ONLY FILE you need to edit to retheme the entire application.

Broadcast-sports direction (dark stadium palette, condensed display type,
crest-forward) approved from the mockup review. Matches the tokens used to
render the mockups in scratchpad/mockup/gen_mockups.py so the built app and
the approved mockups agree.
"""
import os
from pathlib import Path
from PyQt5.QtGui import QFont, QFontDatabase

from shared.user_prefs import user_prefs

#: The menus look like the stock game's (Settings > Menu Style, ui/skin.py).
#: Fixed for the whole run: every module takes its colours when imported.
MENU_STYLE = user_prefs.menu_style
STOCK = (os.environ.get("R08_MENU_STYLE") or MENU_STYLE) == "stock"

# ── Colour Palette ────────────────────────────────────────────────────────────

# "Pitch at night": near-black, more saturated greens, like turf under
# floodlights, lifting toward a lit-grass green for highlights.
BG_BASE       = "#050f05"
# What a screen's own body is filled with: the skin lets its photo through.
BG_PAGE       = BG_BASE
# Panels drawn over another screen: never see-through
BG_SOLID      = "#091406"
# Text and marks on an accent-filled button; empty tracks; selected table rows
ON_ACCENT     = BG_BASE
TRACK_BG      = "#10200c"
ROW_SELECTED  = "#173d16"
ROW_LINE      = "#0f240c"
MOMENT_BG, MOMENT_GLOW = "#040a04", 46
BG_PANEL      = "#091406"
BG_CARD       = "#091a09"
BG_RAISED     = "#10200c"
BG_HIGHLIGHT  = "#0d1d0a"
# Dropdown surfaces use a blue field so open lists are distinct from panels.
DROPDOWN_BG   = "#071f37"
DROPDOWN_ROW  = "#0a2b4c"
DROPDOWN_FOCUS = "#0a2b4c"
DROPDOWN_BORDER = "#0c3a6b"
DROPDOWN_DISABLED_BG = "#091b2d"
DROPDOWN_TEXT = "#eef3ef"
DROPDOWN_SUBDUED_TEXT = "#cddbd3"
DROPDOWN_DISABLED_TEXT = "#5d7266"
DROPDOWN_FOCUS_TEXT = "#8fd3f4"
DROPDOWN_TAG = "#a9bdb2"
DROPDOWN_SUBTITLE = "#a9bdb2"
DROPDOWN_FOCUS_RAIL = "#8fd3f4"
DROPDOWN_SUBDUED_RAIL = "#46524b"
DROPDOWN_LABEL = "#cddbd3"
DROPDOWN_VALUE = "#eef3ef"
DROPDOWN_ARROW = "#5d7266"
DROPDOWN_TITLE = "#799bbc"

# Squad editor player-picker mode buttons (SUGGESTED / ALL).
SQUAD_PICKER_ACTIVE_BG = "#12304e"
SQUAD_PICKER_INACTIVE_BG = "#091b2d"
SQUAD_PICKER_ACTIVE_TEXT = "#A0A7B5"
SQUAD_PICKER_INACTIVE_TEXT = "#cddbd3"
SQUAD_PICKER_BORDER = "#4C536E"
SQUAD_PICKER_DIVIDER = "#3c4d6b"

# Non-dropdown list panels (for example SearchList in the editors).
LIST_BG = "#041E05"
LIST_ROW = "#043D07"
LIST_SELECTED = "#641d4f"
LIST_HOVER = "#81396b"
LIST_BORDER = "#041e04"
LIST_TEXT = "#eef3ef"
LIST_SUBDUED_TEXT = "#a9bdb2"
LIST_TAG = "#8fd3f4"
LIST_SUBTITLE = "#a9bdb2"

# Quiet borders stay in the green family; emphasised ones pick up the red.
# BORDER was #141f10 — only ~11,5,7 away from BG_CARD, so every dropdown /
# selector box it outlined read as a borderless smear against its own card.
# First bump (#2c3d24) still measured out too close to the fill once
# rendered (and worse over a remote display, which softens 1px lines) —
# this is ~5x the original's perceived brightness, on par with a typical
# dark-theme input border, not just a shade more green.
BORDER        = "#4a6b3c"
BORDER_EM     = "#107a13"
DIVIDER       = "#18301a"      # hairline between list rows (Settings)

# Rugby 08 menu red — pure red, not pink (ACCENT ≈4.1:1 on BG_BASE,
# ACCENT_LITE ≈5.9:1, both large-text/decorative rather than body copy).
ACCENT        = "#e0202b"
ACCENT_LITE   = "#ff4d4d"
ACCENT_DARK   = "#a8121c"
# Selection / fill tint behind ACCENT_LITE text.
ACCENT_DIM    = "#3d1013"

HOME_TINT     = "#4fa8e8"
AWAY_TINT     = "#f2c14e"
GREEN         = "#7ccf4a"
GREEN_2         = "#095A0C"
# Orange, deliberately a different hue from ACCENT's red: a warning and a
# section heading must never be mistaken for each other at a glance.
WARN          = "#ff9f1c"
INFO          = "#8fd3f4"
BLOCKED       = "#46524b"
# The "EXPERT" tag on every expert mode feature (user_prefs.expert_mode).
EXPERT        = INFO

FG_PRIMARY    = "#eef3ef"
FG_SECONDARY  = "#cddbd3"
# Readable de-emphasised text (≈7.9:1 on BG_CARD, passes WCAG AA) — for
# placeholders, hints and secondary values the user still has to read.
FG_TERTIARY   = "#a9bdb2"
# Decorative only (≈3:1): dividers, disabled chrome. Never for text that
# carries information.
FG_MUTED      = "#5d7266"

# Pinker than ACCENT so an error doesn't read as a heading.
DANGER        = "#5c1020"
DANGER_LITE   = "#ff6b8a"

if STOCK:
    # The stock menus' own language: silver text on see-through black over a
    # photo, thin lines dying away at their ends, white for what is selected.
    # Red is the "08" of the logo, and what deletes.
    BG_PAGE = "transparent"
    BG_BASE = "#0a0a0a"
    BG_SOLID = "#0e0e0e"
    BG_PANEL = "#8c000000"
    BG_CARD = "#8c000000"
    BG_RAISED = "#1cffffff"
    BG_HIGHLIGHT = "#3cffffff"
    PRIMARY, PRIMARY_LITE, PRIMARY_DARK = "#5c5c5c", "#767676", "#3c3c3c"
    ON_ACCENT = "#ffffff"
    TRACK_BG = "#262626"
    ROW_SELECTED = "#4c4c4c"
    ROW_LINE = "#1effffff"
    MOMENT_BG, MOMENT_GLOW = "#000000", 16
    DROPDOWN_BG = "#0e0e0e"
    DROPDOWN_ROW = "#1c1c1c"
    DROPDOWN_FOCUS = "#484848"
    DROPDOWN_BORDER = "#6e6e6e"
    DROPDOWN_DISABLED_BG = "#141414"
    DROPDOWN_TEXT = "#ffffff"
    DROPDOWN_SUBDUED_TEXT = DROPDOWN_LABEL = "#d2d2d2"
    DROPDOWN_DISABLED_TEXT = DROPDOWN_ARROW = "#7a7a7a"
    DROPDOWN_FOCUS_TEXT = DROPDOWN_FOCUS_RAIL = DROPDOWN_VALUE = "#ffffff"
    DROPDOWN_TAG = DROPDOWN_SUBTITLE = DROPDOWN_TITLE = "#bfbfbf"
    DROPDOWN_SUBDUED_RAIL = "#5a5a5a"
    SQUAD_PICKER_ACTIVE_BG = "#5a5a5a"
    SQUAD_PICKER_INACTIVE_BG = "#161616"
    SQUAD_PICKER_ACTIVE_TEXT = "#ffffff"
    SQUAD_PICKER_INACTIVE_TEXT = "#bfbfbf"
    SQUAD_PICKER_BORDER = "#3a3a3a"
    SQUAD_PICKER_DIVIDER = "#3a3a3a"
    LIST_BG = "#111111"
    LIST_ROW = "#191919"
    LIST_SELECTED = "#5e5e5e"
    LIST_HOVER = "#333333"
    LIST_BORDER = "#2a2a2a"
    LIST_TEXT = "#ffffff"
    LIST_SUBDUED_TEXT = LIST_SUBTITLE = "#bfbfbf"
    LIST_TAG = "#d2d2d2"
    BORDER = "#24ffffff"
    BORDER_EM = "#6effffff"
    DIVIDER = "#1effffff"
    ACCENT = "#e6e6e6"
    ACCENT_LITE = "#ffffff"
    ACCENT_DARK = "#8c8c8c"
    ACCENT_DIM = "#4c4c4c"
    GREEN_2 = "#4c4c4c"
    INFO = EXPERT = "#d2d2d2"
    BLOCKED = "#5a5a5a"
    FG_PRIMARY = "#ffffff"
    FG_SECONDARY = "#d2d2d2"
    FG_TERTIARY = "#bfbfbf"
    FG_MUTED = "#8c8c8c"
else:
    PRIMARY, PRIMARY_LITE, PRIMARY_DARK = ACCENT, ACCENT_LITE, ACCENT_DARK

# Back-compat aliases (old code / widgets still reference these names)
BG_HIGH = BG_HIGHLIGHT

# ── Typography ────────────────────────────────────────────────────────────────
# Bundled OFL fonts registered with Qt below — never rely on the OS having them.
_FONTS_DIR = Path(__file__).parent / "fonts"
_FONT_FILES = [
    "BarlowCondensed-Bold.ttf",
    "BarlowCondensed-SemiBold.ttf",
    "BarlowCondensed-Regular.ttf",
    "Barlow-Regular.ttf",
    "Barlow-Medium.ttf",
]
if STOCK:
    # Jost, a Futura like the stock menus' font, fitted to Barlow's widths and
    # line heights (tools/make_stock_menu_fonts.py): same layouts either way.
    _FONT_FILES += [
        "R08MenuCondensed-Regular.ttf", "R08MenuCondensed-SemiBold.ttf", "R08MenuCondensed-Bold.ttf",
        "R08Menu-Regular.ttf", "R08Menu-Medium.ttf", "R08MenuWide-Bold.ttf",
        "R08MenuNarrow-SemiBold.ttf", "R08MenuNarrow-Bold.ttf", "R08MenuBook-SemiBold.ttf", "R08MenuBook-Bold.ttf",
    ]

_fonts_registered = False


def register_fonts():
    """Load the bundled fonts into the Qt font database. Safe to call more than
    once; safe to call before a QApplication exists (Qt just no-ops)."""
    global _fonts_registered
    if _fonts_registered:
        return
    for fname in _FONT_FILES:
        fp = _FONTS_DIR / fname
        if fp.exists():
            QFontDatabase.addApplicationFont(str(fp))
    _fonts_registered = True


FONT_DISPLAY = "Barlow Condensed"
FONT_BODY    = "Barlow"
# The stock menus' entries and page titles, at the font's natural width
FONT_MENU    = FONT_DISPLAY
if STOCK:
    FONT_DISPLAY, FONT_BODY, FONT_MENU = "R08 Menu Condensed", "R08 Menu", "R08 Menu Wide"
# Fallback stacks for QSS (font-family accepts a comma list)
FONT_DISPLAY_STACK = f"'{FONT_DISPLAY}', 'DejaVu Sans Condensed', sans-serif"
FONT_BODY_STACK    = f"'{FONT_BODY}', 'DejaVu Sans', sans-serif"


def _qfont(family, size, weight=QFont.Normal):
    f = QFont(family, size, weight)
    f.setStyleStrategy(QFont.PreferAntialias)
    return f


F_HUGE  = _qfont(FONT_DISPLAY, 34, QFont.Bold)
F_H1    = _qfont(FONT_DISPLAY, 22, QFont.Bold)
F_H2    = _qfont(FONT_DISPLAY, 14, QFont.DemiBold)
F_H3    = _qfont(FONT_DISPLAY, 11, QFont.DemiBold)
F_BODY  = _qfont(FONT_BODY,    10)
F_SMALL = _qfont(FONT_BODY,     9)
F_MONO  = _qfont(FONT_DISPLAY,  9, QFont.DemiBold)

# ── Spacing & Geometry ────────────────────────────────────────────────────────
HEADER_HEIGHT    = 76
HEADER_BAR_H     = 3
BTN_HEIGHT       = 48
BTN_HEIGHT_SM    = 36
BTN_HEIGHT_BACK  = 40
PAGE_MARGIN      = 28
PAGE_MARGIN_WIDE = 100
SECTION_SPACING  = 16
KIT_PREVIEW_SIZE = 260

# Editor type scale (points). Nothing in the editors goes below T_SMALL.
T_DISPLAY = 26
T_TITLE   = 18
T_SECTION = 11
T_LABEL   = 11
T_VALUE   = 13
T_SMALL   = 10

EDITOR_ROW_H = 40

# Settings screen type scale (points): row labels, values, tabs, row tags.
T_SETTING_LABEL = 12
T_SETTING_VALUE = 11
T_SETTING_TAB   = 15

# Focus ring — applied to every focusable widget by the focus system.
FOCUS_RING = f"2px solid {ACCENT}"

# ── Gradient helpers (for QSS) ────────────────────────────────────────────────
_GRAD_TOP = "#000000" if STOCK else "#050b08"
GRAD_HEADER = (
    f"qlineargradient(x1:0, y1:0, x2:0, y2:1,"
    f" stop:0 {_GRAD_TOP}, stop:1 {BG_PANEL})"
)
GRAD_PANEL = (
    f"qlineargradient(x1:0, y1:0, x2:0, y2:1,"
    f" stop:0 {BG_PANEL}, stop:1 {BG_BASE})"
)
GRAD_ACCENT_BTN = (
    f"qlineargradient(x1:0, y1:0, x2:0, y2:1,"
    f" stop:0 {PRIMARY_LITE}, stop:0.5 {PRIMARY}, stop:1 {PRIMARY_DARK})"
)
GRAD_ACCENT_BTN_HOVER = (
    f"qlineargradient(x1:0, y1:0, x2:0, y2:1,"
    f" stop:0 {'#8a8a8a' if STOCK else '#ff7a7a'}, stop:0.5 {PRIMARY_LITE}, stop:1 {PRIMARY})"
)
