"""
backend/tactics_mod.py — ama1's Tactics Mod (Settings > Gameplay)
==================================================================
"Rugby 08 PC - Tactics Mod" by ama1 (therugbyforum.com, thread 51083): CPU and
team tactics (attack shape, defensive formations, breakdown, goal-line
drop-outs...). Published as a whole Rugby08.exe; here only its own code
(assets/tactics, made by tools/make_tactics_payload.py) is added to the
player's own exe before a match, and taken out again when the setting is off.

Its edits that the mod does its own way are left out of assets/tactics: 50:22
and the penalty to touch after full time (match setup laws), the CPU's penalty
choice, the ruck hooks of cpu_edge, the star players' kicking perks. Nothing
it patches is patched by rugby08patches.dll too, so it does not matter which
of the two starts first.

Only a known exe is touched: the stock one, or one with this section (ama1's
own, put there by hand, included). Any other is left alone.
"""
import functools
import hashlib
import json
import os
import struct
import zlib

from shared.config import config
from shared.log import get_logger

log = get_logger(__name__)

EXE_NAME = "Rugby08.exe"
ASSETS = os.path.join(config.mod_src_directory, "assets", "tactics")
LAA = 0x20              # large-address-aware flag (mod_utils): set or not, kept as it is


def laa_offset(exe):
    """Where the PE characteristics' low byte is."""
    return struct.unpack_from("<I", exe, 0x3C)[0] + 22


def md5_without_laa(exe):
    at = laa_offset(exe)
    return hashlib.md5(exe[:at] + bytes([exe[at] & ~LAA]) + exe[at + 1:]).hexdigest()


@functools.lru_cache(maxsize=None)
def _payload(folder):
    with open(os.path.join(folder, "tactics.json"), encoding="utf-8") as f:
        spec = json.load(f)
    with open(os.path.join(folder, "tactics.bin"), "rb") as f:
        return spec, zlib.decompress(f.read())


def stock_exe(exe, spec):
    """The stock exe inside `exe` (itself, or without the tactics section);
    None when it is another one."""
    size = spec["stock_size"]
    if len(exe) < size:
        return None
    out = bytearray(exe[:size])
    if len(exe) > size:
        for at, old, _new in spec["edits"]:
            out[at:at + len(old) // 2] = bytes.fromhex(old)
    try:
        return bytes(out) if md5_without_laa(out) == spec["stock_md5"] else None
    except (struct.error, IndexError):
        return None


def tactics_exe(stock, spec, tail):
    out = bytearray(stock)
    for at, _old, new in spec["edits"]:
        out[at:at + len(new) // 2] = bytes.fromhex(new)
    out += tail
    if md5_without_laa(out) != spec["built_md5"]:
        raise ValueError("tactics files damaged")
    return bytes(out)


def deploy(game_dir, enabled):
    """Before a match: Rugby08.exe with the Tactics Mod when `enabled`, else
    without. Never raises; returns True when the Tactics Mod is in."""
    path = os.path.join(game_dir, EXE_NAME)
    tmp = path + ".tmp"
    try:
        spec, tail = _payload(ASSETS)
        size = os.path.getsize(path)
        if not enabled and size == spec["stock_size"]:
            return False                                # nothing to take out
        with open(path, "rb") as f:
            exe = f.read()
        stock = stock_exe(exe, spec)
        if stock is None:
            if enabled:
                log.warning(f"Tactics Mod: {EXE_NAME} is not the version it is made for, not used")
            return False
        wanted = tactics_exe(stock, spec, tail) if enabled else stock
        if wanted != exe:
            with open(tmp, "wb") as f:
                f.write(wanted)
            os.replace(tmp, path)
            log.info(f"Tactics Mod {'added to' if enabled else 'taken out of'} {EXE_NAME}")
    except (OSError, ValueError, zlib.error) as e:
        log.error(f"Tactics Mod: {EXE_NAME} left as it is ({e})")
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False
    if enabled:
        log.info("Tactics Mod on")
    return enabled
