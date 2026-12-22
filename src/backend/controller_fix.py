"""
backend/controller_fix.py — Controller Mode "Fix" (Settings > Controller)
========================================================================
The game's own controller mechanism, set right for today's pads. Rugby 08
reads pads with DirectInput and picks each pad's buttons and right stick by
its name in Data/controltypes.csv (the first row whose pattern matches,
literal apart from '*'). That file predates the DualShock 4, the DualSense and
the Logitech F310/F710 "D" mode, and its Logitech Dual Action pattern
(*Logitech*DualAction*) never matches the real name "Logitech Dual Action".
Those pads fall to the generic rows, with their buttons on other game buttons
than an Xbox pad's in the same places.

On: rows for them go at the top of the game's table, marked ROW_MARK in the
Notes column: the stock Xbox 360 row with each button number moved to the
button in the same place on these pads, so they play exactly like an Xbox pad;
DEVICE_CONF_DUAL = right stick on Z / Rz, as these pads report it. Off: those
rows taken out again, the file as shipped.

How the game reads a row (0x8218a0, traced in game): columns Sqr, Crs, Circ,
Tri, L1, R1, L2, R2, Strt, Sel (1-based DirectInput buttons, empty = a fixed
default) set its logical buttons 0, 1, 2, 3, 10, 13, 11, 14, 4, 5; logical
12 and 15 always stay on DirectInput buttons 9 and 10.

The other half of the mode is in the menus (app/dinput_order.py on Windows):
pads listed in the game's own DirectInput order, so every pad gets a lane on
the controllers board and PAD n there is the game's n-th pad.
"""
import os

from shared.log import get_logger

log = get_logger(__name__)

CSV_RELATIVE = os.path.join("Data", "controltypes.csv")
ROW_MARK = "R08 Revival"

# Stock Xbox 360 row (DirectInput 1 A, 2 B, 3 X, 4 Y, 5 LB, 6 RB, 7 Back,
# 8 Start): Sqr..Sel = 1,3,4,2,5,6,(7),(8),8,7 (L2/R2 empty = 7/8). The same
# places on a PlayStation pad (1 Square, 2 Cross, 3 Circle, 4 Triangle,
# 5 L1, 6 R1, 7 L2, 8 R2, 9 Share, 10 Options), shared by the Logitech D mode
# pads (1 X, 2 A, 3 B, 4 Y, 5 LB, 6 RB, 7 LT, 8 RT, 9 Back, 10 Start):
_BUTTONS = "2,1,4,3,5,6,9,10,10,9"
# (friendly name, pattern 1, pattern 2, image tip)
ROWS = (
    ("Sony DualShock 4 / DualSense", "Wireless Controller", "*Sony*Wireless Controller*", "GENE"),
    ("Sony DualSense / DualShock", "*DualSense*", "*DUALSHOCK*", "GENE"),
    ("Logitech Dual Action (D mode)", "*Logitech Dual Action*", "*Logitech*RumblePad 2*", "WING"),
)


def _row(name, pat1, pat2, tip):
    # Order,Friendly Name,CF,Hardcoded Recognition,Name Pattern 1,Name Pattern 2,Image Tip,
    # Map Buttons,Buts,Dual,Sqr,Crs,Circ,Tri,L1,R1,L2,R2,Strt,Sel,1,2,3,4,Notes
    return f"1,{name},42,DEVICE_CONF_DUAL,{pat1},{pat2},{tip},12,12+,1,{_BUTTONS},,,,,{ROW_MARK}"


def _is_ours(line):
    return line.rstrip("\r\n").endswith("," + ROW_MARK)


def fixed_text(text):
    """controltypes.csv `text` with the mode's rows (once), after the
    "do not delete" rows of order 0 (keyboard, mouse, default)."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = [l for l in stock_text(text).split(newline)]
    at = 1
    while at < len(lines) and lines[at].startswith("0,"):
        at += 1
    lines[at:at] = [_row(*r) for r in ROWS]
    return newline.join(lines)


def stock_text(text):
    """`text` without the mode's rows."""
    newline = "\r\n" if "\r\n" in text else "\n"
    return newline.join(l for l in text.split(newline) if not _is_ours(l))


def deploy(game_dir, enabled):
    """Before a match: the game's controltypes.csv with the mode's rows when
    `enabled`, without them otherwise. Never raises; True when in place."""
    path = os.path.join(game_dir, CSV_RELATIVE)
    try:
        with open(path, "r", encoding="latin-1", newline="") as f:
            text = f.read()
    except OSError as e:
        if enabled:
            log.warning(f"Controller Mode Fix: {path} not readable ({e})")
        return False
    want = fixed_text(text) if enabled else stock_text(text)
    if want != text:
        try:
            with open(path, "w", encoding="latin-1", newline="") as f:
                f.write(want)
            log.info(f"Controller Mode Fix: controltypes.csv {'rows added' if enabled else 'back to stock'}")
        except OSError as e:
            log.warning(f"Controller Mode Fix: could not write {path}: {e}")
            return False
    return enabled
