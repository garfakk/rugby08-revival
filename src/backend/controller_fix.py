"""
backend/controller_fix.py — the game's controltypes.csv per Controller Mode
===========================================================================
Rugby 08 reads pads with DirectInput and picks each pad's buttons and right
stick by its name in Data/controltypes.csv (the first row whose pattern
matches; case does not count, '*' is any text). That file predates every pad
after the wired Xbox 360 one: Xbox One/Series, DualShock 4, DualSense and the
Logitech "D" mode (its *Logitech*DualAction* never matches the real name
"Logitech Dual Action") fall to rows with Map Buttons = 0, whose fixed default
map has no Start and no Select, and puts an Xbox pad's A on Square.

Fix: rows for those pads at the top of the game's table and one for any other
pad before its catch-all rows, marked ROW_MARK in the Notes column, so all
play like the wired Xbox 360 pad. Pad Layer: one row
for the layer's virtual pad instead (backend/pad_layer.py). Off: none, the
file as shipped.

How the game reads a row (parser 0x822100, mapper 0x8218a0, both run in an
emulator on every row here; a number is a 1-based DirectInput button):

    column   Sqr    Crs     Circ      Tri     L1  R1  L2  R2  Strt   Sel
    button   Cross  Square  Triangle  Circle  L1  R1  L2  R2  Start  Select

(the first four headings are not what they set). An empty cell is a fixed
default. L3 and R3 have no column: always buttons 9 and 10, so on a pad with
Share/Options there, those press L3/R3 too, as every PlayStation style pad of
the stock table does. When the friendly name holds "XBOX 360" (in capitals,
0x81ffa9) L2 and R2 come from the Z axis, where Xbox pads have their triggers.

DEVICE_CONF_DUAL reads the right stick on Z / Rz: right for PlayStation style
pads. No configuration of the game reads an Xbox pad's (Rx / Ry), so its right
stick only works with the Pad Layer.

The other half of the Fix mode is in the menus (app/dinput_order.py on
Windows): pads listed in the game's own DirectInput order, so every pad gets a
lane on the controllers board and PAD n there is the game's n-th pad.
"""
import os

from shared.log import get_logger

log = get_logger(__name__)

CSV_RELATIVE = os.path.join("Data", "controltypes.csv")
ROW_MARK = "R08 Revival"

# Sqr..Sel. Xbox pads (1 A, 2 B, 3 X, 4 Y, 5 LB, 6 RB, 7 Back, 8 Start,
# triggers on Z), the stock Xbox 360 row's:
_XBOX = "1,3,4,2,5,6,,,8,7"
# PlayStation pads (1 Square, 2 Cross, 3 Circle, 4 Triangle, 5 L1, 6 R1, 7 L2,
# 8 R2, 9 Share, 10 Options), shared by the Logitech D mode pads (1 X, 2 A,
# 3 B, 4 Y, 5 LB, 6 RB, 7 LT, 8 RT, 9 Back, 10 Start):
_PLAYSTATION = "2,1,4,3,5,6,7,8,10,9"
# The Pad Layer's virtual pad, as r08pad.ini feeds it (pad_layer.SLOTS):
_LAYER = "1,2,3,4,5,7,11,6,8,12"
# (friendly name, pattern 1, pattern 2, image tip, buttons). Windows names
# every XInput pad "Controller (...)".
ROWS = (
    ("XBOX 360 style pad (Xbox One / Series / XInput)", "Controller (*", "*Xbox*", "WING", _XBOX),
    ("Sony DualShock 4 / DualSense", "Wireless Controller", "*Sony*Wireless Controller*", "GENE", _PLAYSTATION),
    ("Sony DualSense / DualShock", "*DualSense*", "*DUALSHOCK*", "GENE", _PLAYSTATION),
    ("Logitech Dual Action (D mode)", "*Logitech Dual Action*", "*Logitech*RumblePad 2*", "WING", _PLAYSTATION),
)
# Every other pad, before the stock catch-all rows (order 100 and up): the
# game's fixed map is the PlayStation one, this only adds Start and Select.
# No device configuration: the game then finds the right stick by itself.
ANY_ROW = ("Any other pad", "*", "", "GENE", _PLAYSTATION)
LAYER_ROWS = (("Revival pad layer", "*Logitech*DualAction*", "", "WING", _LAYER),)


def _row(name, pat1, pat2, tip, buttons, conf="DEVICE_CONF_DUAL"):
    # Order,Friendly Name,CF,Hardcoded Recognition,Name Pattern 1,Name Pattern 2,Image Tip,
    # Map Buttons,Buts,Dual,Sqr,Crs,Circ,Tri,L1,R1,L2,R2,Strt,Sel,1,2,3,4,Notes
    return f"1,{name},42,{conf},{pat1},{pat2},{tip},12,12+,1,{buttons},,,,,{ROW_MARK}"


def _is_ours(line):
    return line.rstrip("\r\n").endswith("," + ROW_MARK)


def fixed_text(text, rows=ROWS):
    """controltypes.csv `text` with a mode's rows (once), after the
    "do not delete" rows of order 0 (keyboard, mouse, default)."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = [l for l in stock_text(text).split(newline)]
    at = 1
    while at < len(lines) and lines[at].startswith("0,"):
        at += 1
    lines[at:at] = [_row(*r) for r in rows]
    if rows is ROWS:
        end = next((i for i, l in enumerate(lines[1:], 1)
                    if l.split(",")[0].isdigit() and int(l.split(",")[0]) >= 100), len(lines))
        lines.insert(end, _row(*ANY_ROW, conf=""))
    return newline.join(lines)


def stock_text(text):
    """`text` without the mode's rows."""
    newline = "\r\n" if "\r\n" in text else "\n"
    return newline.join(l for l in text.split(newline) if not _is_ours(l))


def deploy(game_dir, mode):
    """Before a match: the game's controltypes.csv with the rows of `mode`
    ("fix" or "layer"), without any otherwise. Never raises; True when in place."""
    rows = {"fix": ROWS, "layer": LAYER_ROWS}.get(mode)
    enabled = rows is not None
    path = os.path.join(game_dir, CSV_RELATIVE)
    try:
        with open(path, "r", encoding="latin-1", newline="") as f:
            text = f.read()
    except OSError as e:
        if enabled:
            log.warning(f"Controller Mode: {path} not readable ({e})")
        return False
    want = fixed_text(text, rows) if enabled else stock_text(text)
    if want != text:
        try:
            with open(path, "w", encoding="latin-1", newline="") as f:
                f.write(want)
            log.info(f"Controller Mode: controltypes.csv {'rows added (' + mode + ')' if enabled else 'back to stock'}")
        except OSError as e:
            log.warning(f"Controller Mode: could not write {path}: {e}")
            return False
    return enabled
