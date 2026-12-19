"""
shared/pad_buttons.py — the pad layer's button names
==========================================================
Game buttons (PlayStation names, as the game's own help texts) and the pad
buttons they can take (the pad layer's names: SDL2 reads every pad by
position, Xbox names). Used by user_prefs (saving), Settings (rows) and
backend/pad_layer.py (r08pad.ini).
"""

# (key, label) of the game buttons the Settings rows show, in that order
GAME_BUTTONS = (
    ("cross", "Cross"), ("square", "Square"), ("triangle", "Triangle"), ("circle", "Circle"),
    ("l1", "L1"), ("r1", "R1"), ("l2", "L2"), ("r2", "R2"),
    ("start", "Start"), ("select", "Select"),
    ("maul", "Lineout Maul"),
)
# By position: Cross = the bottom face button (A on an Xbox pad)
DEFAULT_BUTTONS = {
    "cross": "a", "square": "x", "triangle": "y", "circle": "b",
    "l1": "lb", "r1": "rb", "l2": "lt", "r2": "rt",
    "start": "start", "select": "back",
    # not a game button: rugby08patches.dll's lineout maul-or-pass reads it
    # from the pad layer (R08PadExtraButtons), so it follows reassignment
    "maul": "rb",
}
# (key, label) of the pad buttons a game button can take (names as the proxy reads them)
PAD_BUTTONS = (
    ("a", "A / Cross"), ("b", "B / Circle"), ("x", "X / Square"), ("y", "Y / Triangle"),
    ("lb", "LB / L1"), ("rb", "RB / R1"), ("lt", "LT / L2"), ("rt", "RT / R2"),
    ("start", "Start / Options"), ("back", "Back / Share"),
    ("ls", "Left Stick Click"), ("rs", "Right Stick Click"),
    ("dpup", "D-Pad Up"), ("dpdown", "D-Pad Down"), ("dpleft", "D-Pad Left"), ("dpright", "D-Pad Right"),
    ("paddle1", "Paddle 1"), ("paddle2", "Paddle 2"), ("paddle3", "Paddle 3"), ("paddle4", "Paddle 4"),
    ("touchpad", "Touchpad"), ("misc1", "Capture / Mic"), ("guide", "Guide / PS"),
    ("none", "None"),
)
_PAD_KEYS = {key for key, _label in PAD_BUTTONS}
_GAME_KEYS = {key for key, _label in GAME_BUTTONS}


def button_map(overrides=None):
    """The game button -> pad button assignment: defaults, then `overrides`
    (unknown keys or pad buttons skipped)."""
    out = dict(DEFAULT_BUTTONS)
    for game, pad in (overrides or {}).items():
        game, pad = str(game).strip().lower(), str(pad).strip().lower()
        if game in _GAME_KEYS and pad in _PAD_KEYS:
            out[game] = pad
    return out


def parse_buttons(text):
    """'cross=a;square=x' (user_prefs.ini) -> {'cross': 'a', 'square': 'x'};
    anything malformed is skipped."""
    out = {}
    for part in (text or "").split(";"):
        game, sep, pad = part.partition("=")
        game, pad = game.strip().lower(), pad.strip().lower()
        if sep and game in _GAME_KEYS and pad in _PAD_KEYS:
            out[game] = pad
    return out


def format_buttons(buttons):
    """Only what differs from the defaults, so a later change of a default
    reaches users who never touched that button."""
    return ";".join(f"{game}={pad}" for game, pad in button_map(buttons).items()
                    if DEFAULT_BUTTONS.get(game) != pad)
