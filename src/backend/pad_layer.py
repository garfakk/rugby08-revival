"""
backend/pad_layer.py — Controller Mode "Pad Layer" (Settings > Controller)
=========================================================================
The last resort when a pad does not work with the game's own code (Controller
Mode "Fix", backend/controller_fix.py, comes first). Off by default. On: the pad layer (assets/padlayer, built from
reR08 patches_dll/padlayer) goes next to Rugby08.exe:

    dinput.dll   DirectInput proxy: keyboard and mouse stay the game's own;
                 every gamepad becomes one known pad the game reads right
                 (correct buttons, working right stick), fed by SDL2
    SDL2.dll     reads every kind of pad (Xbox, PlayStation, Switch, generic)
    r08pad.ini   written here: the button assignment from Settings

Off: those three files are taken away again, the game reads its pads itself.
The proxy falls back to that on its own too, whenever something is wrong
(SDL2.dll missing or failing, no pad at start): see its README.

The game's buttons go by PlayStation names (its own help texts do); the pad
buttons by Xbox names, as SDL2 reports every pad by position. "maul" is the
lineout maul-or-pass button of rugby08patches.dll, which reads it from the
layer. The layer plays the game's own rumble on the pads too.
"""
import filecmp
import os
import shutil

from shared.config import config
from shared.pad_buttons import PAD_BUTTONS, button_map
from shared.log import get_logger

log = get_logger(__name__)

INI_NAME = "r08pad.ini"
LOG_NAME = "r08pad.log"
DLL_NAME = "dinput.dll"
SDL_NAME = "SDL2.dll"
# A string only the pad layer's dinput.dll holds: a dinput.dll without it is
# somebody else's (a user's wrapper) and is never removed.
_MARKER = b"r08pad.ini"

# The proxy's own button names (its README) are not all what the game does with
# them. Its virtual pad has cross, square, triangle, circle, l1, r2, r1, start,
# l2, select, l3, r3 on DirectInput buttons 1..12, and the game always reads L3
# and R3 on 9 and 10: ini name -> what it feeds. The rest of the table is the
# layer's controltypes.csv row (controller_fix.LAYER_ROWS).
SLOTS = {"l2": "l3", "select": "r3", "l3": "l2", "r3": "select"}
_STICK_CLICKS = {"l3": "ls", "r3": "rs"}


def files_directory():
    return getattr(config, "pad_layer_directory", "") or os.path.join(
        config.mod_src_directory, "assets", "padlayer")


def ini_text(buttons=None, min_pads=0):
    lines = [
        "; Written by Rugby 08 Revival at each match (Settings > Controller > Controller Mode).",
        "; Every key: assets/padlayer/README.md of the mod.",
        "[pad]",
        "enabled=1",
        "log=1",
        f"min_pads={int(min_pads)}",
        "[buttons]",
    ]
    wanted = {**button_map(buttons), **_STICK_CLICKS}
    lines += [f"{name}={wanted[SLOTS.get(name, name)]}" for name in wanted]
    return "\n".join(lines) + "\n"


def with_maul(buttons, maul_button):
    """`buttons` with the lineout maul on user_prefs.lineout_maul_button
    (a pad button name, or a DirectInput number of an Xbox pad) unless the
    Settings rows set it."""
    out = dict(buttons or {})
    if "maul" in out:
        return out
    name = str(maul_button).strip().lower()
    if name in ("off", "0", ""):
        name = "none"
    name = _XBOX_DI.get(name, "back" if name == "select" else name)
    if name in {key for key, _label in PAD_BUTTONS}:
        out["maul"] = name
    return out


# DirectInput button number -> pad button, Xbox pads (mod_utils._PAD_BUTTONS)
_XBOX_DI = {"1": "a", "2": "b", "3": "x", "4": "y", "5": "lb", "6": "rb",
            "7": "back", "8": "start", "9": "ls", "10": "rs"}


def _is_ours(path):
    try:
        with open(path, "rb") as f:
            return _MARKER in f.read()
    except OSError:
        return False


def _copy_if_changed(src, dst):
    if os.path.isfile(dst) and filecmp.cmp(src, dst, shallow=False):
        return True
    shutil.copy2(src, dst)
    return True


def deploy(game_dir, enabled, buttons=None):
    """Before a match: the pad layer next to the game when `enabled`, else
    gone. Never raises; returns True when the layer is in place."""
    if not enabled:
        remove(game_dir)
        return False
    src_dir = files_directory()
    try:
        dll = os.path.join(game_dir, DLL_NAME)
        if os.path.isfile(dll) and not _is_ours(dll):
            log.warning(f"Pad Layer: {DLL_NAME} next to the game is not the mod's "
                        f"(another input wrapper?): left alone, the layer is not used")
            return False
        for name in (DLL_NAME, SDL_NAME):
            src = os.path.join(src_dir, name)
            if not os.path.isfile(src):
                log.error(f"Pad Layer: {src} missing, the layer is not used")
                remove(game_dir)
                return False
        for name in (DLL_NAME, SDL_NAME):
            _copy_if_changed(os.path.join(src_dir, name), os.path.join(game_dir, name))
        with open(os.path.join(game_dir, INI_NAME), "w", encoding="utf-8") as f:
            f.write(ini_text(buttons))
    except OSError as e:
        log.error(f"Pad Layer: could not deploy ({e}); the game reads its pads itself")
        remove(game_dir)
        return False
    _ensure_wine_override()
    log.info("Pad Layer on: " + ", ".join(f"{g}={p}" for g, p in button_map(buttons).items()))
    return True


def remove(game_dir):
    """The pad layer's files away from the game folder (only ours)."""
    dll = os.path.join(game_dir, DLL_NAME)
    ours = os.path.isfile(dll) and _is_ours(dll)
    names = [INI_NAME]
    if ours:
        names.append(DLL_NAME)
        # our SDL2.dll only: a game folder never ships one, but keep a
        # different build somebody put there
        sdl, src = os.path.join(game_dir, SDL_NAME), os.path.join(files_directory(), SDL_NAME)
        if os.path.isfile(sdl) and (not os.path.isfile(src) or filecmp.cmp(src, sdl, shallow=False)):
            names.append(SDL_NAME)
    for name in names:
        path = os.path.join(game_dir, name)
        try:
            if os.path.isfile(path):
                os.remove(path)
                log.debug(f"Pad Layer off: {name} removed")
        except OSError as e:
            log.warning(f"Pad Layer: could not remove {name}: {e}")


def _ensure_wine_override():
    """Wine only: load the dinput.dll next to the exe, not Wine's own."""
    if getattr(config, "platform", "") != "linux":
        return
    from backend import mod_utils
    exe_name = config.R08_filename
    if mod_utils._wine_user_reg_has(f"Software\\\\Wine\\\\AppDefaults\\\\{exe_name}\\\\DllOverrides",
                                    '"dinput"="native,builtin"'):
        return
    mod_utils._wine_reg_add(f"HKCU\\Software\\Wine\\AppDefaults\\{exe_name}\\DllOverrides",
                            "dinput", "native,builtin",
                            f"Wine dll override dinput=native,builtin set for {exe_name}")
