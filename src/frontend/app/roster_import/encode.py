"""
app/roster_import/encode.py — a mod player as a stock roster record
=====================================================================
`encode_player` writes one 0x64-byte player record for the ORIGINAL game,
on top of a base record (the slot's current bytes, or a donor's for a new
slot), so bits nobody has decoded stay as the game had them.

What the stock game cannot show falls back to the closest stock thing:
  custom head (.big)   -> his own stock face, else a stock head named after
                          him, else a common stock head of his skin tone
  custom skin image    -> the stock tone the mod keeps beside it (skin_tone),
                          else the tone nearest to the picture's brightness
  boots image          -> the stock style nearest in colour
  gloves image         -> stock gloves
  tattoos, baselayers  -> dropped
  new commentary clip  -> the slot's own name call, else none
  nation not in game   -> none
Bytes only the mod's exe/DLL read (star class, hidden star, kick style,
star voice, the patched boots/skin slots) are cleared.
"""
import os
import struct
import zlib

from app import appearance as A
from app.roster_import import names as N
from app.roster_import.reader import (
    NATIONALITY_BITS, POSITIONS, RATINGS_1, RATINGS_2, SKILL_BITS_1, SKILL_BITS_2, SKIN_TONES,
    TAPES,
)
from shared.game_text import game_name as game_safe

NAME_BYTES = 15                       # + the NUL: 0x04..0x13
MIN_HEIGHT, MAX_HEIGHT = 151, 214     # cm; byte range of the game's inch scale, kept sane
MIN_WEIGHT, MAX_WEIGHT = 46, 160      # kg
POSITION_IDS = {v: k for k, v in POSITIONS.items()}
NATION_BITS = {name: (byte, bit) for name, byte, bit in NATIONALITY_BITS}
NATION_ALIASES = {"united states": "USA", "usa": "USA", "united states of america": "USA"}
MOD_ONLY = (0x4E, 0x4F, 0x50, 0x51, 0x52, 0x53, 0x56)
CUSTOM_CLIP_BASE = 3000               # shared.commentary.CUSTOM_BASE
# Forearm brightness of the four stock body textures (head-skin-tone scan).
TONE_LUMA = (("light", 180), ("l_medium", 107), ("d_medium", 70))


def _int(value, default=0):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def roster_name(display_name):
    """The in-game name as the stock roster stores it: game characters only
    (accents folded, never dropped), at most 15 bytes."""
    text = game_safe(display_name or "").strip()
    if len(text) <= NAME_BYTES:
        return text
    parsed = N.parse_name(text)
    if parsed.initial:
        name = N.game_name(parsed.initial, parsed.surname, "^" in text, NAME_BYTES, fit="tight")
        if len(name) <= NAME_BYTES:
            return name
    return text[:NAME_BYTES].rstrip()


def nation_bits(nationality):
    name = str(nationality or "").strip()
    name = NATION_ALIASES.get(name.lower(), name)
    for known, (byte, bit) in NATION_BITS.items():
        if known.lower() == name.lower():
            return bit << (8 * byte)
    return 0


# ── appearance fallbacks ─────────────────────────────────────────────────
def tone_of_image(path):
    """Stock tone closest to a skin picture (brightness of the arm tile)."""
    try:
        from PIL import Image
        im = Image.open(path).convert("L")
        w, h = im.size
        arm = im.crop((int(w * 0.05), 0, int(w * 0.20), int(h * 0.45))).resize((8, 8))
        luma = sum(arm.getdata()) / 64.0
    except Exception:           # unreadable picture: the most common tone
        return "light"
    best = min(TONE_LUMA, key=lambda t: abs(t[1] - luma))[0]
    return "dark" if best == "d_medium" and luma < 60 else best


def skin_tone_for(player, mod_dir=None):
    for key in ("skin", "skin_tone"):
        tone = A.normalize_tone(player.get(key))
        if tone:
            return tone
    skin = str(player.get("skin") or "")
    if skin and mod_dir and A.exists(mod_dir, skin):
        return tone_of_image(A.abs_path(mod_dir, skin))
    return "light"


_boot_colours = None


def _mean_rgb(image):
    im = image.convert("RGBA").resize((32, 32))
    px = [p for p in im.getdata() if p[3] > 128] or list(im.getdata())
    n = float(len(px))
    return tuple(sum(p[i] for p in px) / n for i in range(3))


def stock_boot_colours():
    """[(style, mean rgb)] of the game's boot textures 0..9."""
    global _boot_colours
    if _boot_colours is None:
        _boot_colours = []
        try:
            from backend.mod_utils import extract_asset_from_fsh_file
            from shared.config import config
            path = os.path.join(config.templates_directory, "boots.fsh")
            for style in range(len(A.BOOT_STYLES)):
                _boot_colours.append((style, _mean_rgb(extract_asset_from_fsh_file(path, style))))
        except Exception:
            _boot_colours = []
    return _boot_colours


def boot_style_for(value, mod_dir=None):
    raw = str(value if value is not None else "").strip()
    if A.boot_kind(raw) == "stock":
        return _int(raw, 0)
    if mod_dir and A.exists(mod_dir, raw):
        try:
            from PIL import Image
            rgb = _mean_rgb(Image.open(A.abs_path(mod_dir, raw)))
        except Exception:
            return 0
        colours = stock_boot_colours()
        if colours:
            return min(colours, key=lambda c: sum((a - b) ** 2 for a, b in zip(c[1], rgb)))[0]
    return 0


class Faces:
    """Stock heads to fall back on: the catalogue (assets/stock_game/
    faces.json) and the heads the base roster's own players share."""

    def __init__(self, base_records=()):
        from app.stock_faces import _load_catalog
        catalogue = _load_catalog()             # with each head's skin tone
        self.ids = {int(f["id"]) for f in catalogue}
        self.tone = {int(f["id"]): f.get("skin_tone") for f in catalogue}
        self.by_name = {}
        for f in catalogue:
            key = N.fold(f.get("name"))
            if key and "reserve" not in key and "average" not in key and "best" not in key:
                self.by_name.setdefault(key, int(f["id"]))
        self.donor = {}                         # face id -> a record wearing it
        uses = {}
        for rec in base_records:
            face = struct.unpack_from("<H", rec, 0x5A)[0]
            if rec[0x5D] & 0x10 or face not in self.ids:
                continue
            uses[face] = uses.get(face, 0) + 1
            self.donor.setdefault(face, bytes(rec))
        anonymous = {int(f["id"]) for f in catalogue if any(
            w in N.fold(f.get("name")) for w in ("reserve", "average", "best", "newhead"))}
        self.pool = {}
        for face, count in sorted(uses.items(), key=lambda kv: (-kv[1], kv[0])):
            tone = self.tone.get(face)
            if count >= 3 and tone in SKIN_TONES and face in anonymous:
                self.pool.setdefault(tone, []).append(face)
        for f in catalogue:                     # a roster with no shared heads
            fid, tone = int(f["id"]), f.get("skin_tone")
            if tone in SKIN_TONES and not self.pool.get(tone) and "reserve" in N.fold(f["name"]):
                self.pool.setdefault(tone, []).append(fid)

    def is_stock(self, face):
        return face in self.ids

    def generic(self, tone, seed):
        pool = self.pool.get(tone) or self.pool.get("light") or sorted(self.ids)[:1]
        if not pool:
            return 0
        return pool[zlib.crc32(str(seed).encode()) % len(pool)]

    def named(self, player):
        first = (player.get("first_name") or "").strip()
        last = (player.get("last_name") or "").strip()
        return self.by_name.get(N.fold(f"{first} {last}")) if first and last else None


def face_for(player, base, faces, same_person, seed):
    """-> (face id, fallback used: "" | "own" | "named" | "generic")."""
    value = str(player.get("face", "") or "").strip()
    if value.isdigit() and faces.is_stock(int(value)):
        return int(value), ""
    if same_person and base is not None and not base[0x5D] & 0x10:
        own = struct.unpack_from("<H", base, 0x5A)[0]
        if faces.is_stock(own):
            return own, "own"
    named = faces.named(player)
    if named:
        return named, "named"
    return faces.generic(skin_tone_for(player), seed), "generic"


# ── the record ───────────────────────────────────────────────────────────
def birth_bytes(player, season):
    """(year byte, month, day): the year as the game's 2007 world sees it
    (107 - age, like the mod's own roster), the real month and day."""
    text = str(player.get("birthdate") or "")
    year = _int(text[:4], 0) if len(text) >= 4 else 0
    season_year = _int(season, 2026) or 2026
    age = max(16, season_year - year) if year else 24
    month = day = 1
    parts = text.replace("-", "/").split("/")
    if len(parts) >= 3:
        month, day = _int(parts[1], 1), _int(parts[2], 1)
    if not (1 <= month <= 12 and 1 <= day <= 31):
        month = day = 1
    return _clamp(107 - age, 0, 255), month, day


def encode_player(base, player, season, roster_id, faces, same_person=False,
                  mod_dir=None, base_commentary=None):
    """One stock record (bytes). `player` = the mod player flattened for
    `season` (DataStore.get_players); `base` = the record it lands on, or
    None for a free slot."""
    from shared import commentary as clips
    face, _how = face_for(player, base, faces, same_person, roster_id)
    if base is None:
        base = faces.donor.get(face)
        rec = bytearray(base) if base is not None else bytearray(0x64)
        if base is None:
            rec[0x55] = 0x40                    # set on almost every stock player
    else:
        rec = bytearray(base)
    keep_hair = base is not None and struct.unpack_from("<H", base, 0x5A)[0] == face \
        and not base[0x5D] & 0x10
    if not keep_hair and face in faces.donor:   # hair styles that go with this head
        donor = faces.donor[face]
        rec[0x5C] = donor[0x5C]
        rec[0x58] = (rec[0x58] & 0x0F) | (donor[0x58] & 0xF0)
        rec[0x59] = (rec[0x59] & 0xFC) | (donor[0x59] & 0x03)

    struct.pack_into("<H", rec, 0x00, roster_id)

    cid = _int(player.get("commentary"), 0)
    try:
        cid = clips.match_clip(cid, player.get("last_name", ""))
    except Exception:
        pass
    if not 0 < cid < CUSTOM_CLIP_BASE:          # a mod-only clip: the game has no such sound
        cid = base_commentary if (same_person and base_commentary) else 0
    struct.pack_into("<H", rec, 0x02, _clamp(cid, 0, 0xFFFF))

    name = roster_name(player.get("display_name") or player.get("name") or "").encode("ascii", "ignore")
    rec[0x04:0x14] = name[:NAME_BYTES].ljust(16, b"\0")

    pos = [POSITION_IDS.get(player.get(f"position{i}") or "", 0) for i in (1, 2, 3)]
    if not pos[0]:
        pos[0] = rec[0x14] & 0x0F or POSITION_IDS["centre"]
    rec[0x14] = (pos[0] & 0x0F) | ((pos[1] & 0x0F) << 4)
    rec[0x15] = pos[2]

    kg = _clamp(_int(player.get("weight"), 95) or 95, MIN_WEIGHT, MAX_WEIGHT)
    rec[0x16] = _clamp(int(kg / 0.453 - 100), 0, 255)
    struct.pack_into("<I", rec, 0x18, nation_bits(player.get("nationality")))
    cm = _clamp(_int(player.get("height"), 185) or 185, MIN_HEIGHT, MAX_HEIGHT)
    rec[0x1C] = _clamp(int(round(cm / 2.54 - 59.2126)), 0, 255)
    year, month, day = birth_bytes(player, season)
    right = "left" not in str(player.get("foot") or "right").lower()
    rec[0x1D], rec[0x1E], rec[0x1F] = year, month, day | (0x80 if right else 0)

    rec[0x20] = _clamp(_int(player.get("special_ability"), 0), 0, 10)
    aliases = {"lineout": ("lineout", "line_out"), "consitance": ("consitance", "consistency")}
    for offset, keys in ((0x21, RATINGS_1), (0x36, RATINGS_2)):
        for i, key in enumerate(keys):
            value = next((player.get(k) for k in aliases.get(key, (key,))
                          if player.get(k) not in (None, "")), 50)
            rec[offset + i] = _clamp(_int(value, 50), 1, 99)
    for off in MOD_ONLY:
        rec[off] = 0

    def on(key):
        return str(player.get(f"ss_{key}", "")).strip().lower() in ("yes", "true", "1", "on")
    rec[0x54] = sum(1 << i for i, k in enumerate(SKILL_BITS_1) if on(k))
    rec[0x55] = (rec[0x55] & 0xE0) | sum(1 << i for i, k in enumerate(SKILL_BITS_2) if on(k))

    rec[0x58] = (rec[0x58] & 0xF0) | (boot_style_for(player.get("boot_style"), mod_dir) & 0x0F)
    finger = {"left": 0x10, "right": 0x08, "both": 0x18}.get(player.get("finger_tape"), 0)
    socks = 0x04 if str(player.get("socks", "")).strip().lower() == "up" else 0
    rec[0x59] = (rec[0x59] & 0xE3) | finger | socks
    struct.pack_into("<H", rec, 0x5A, face)
    tone = SKIN_TONES.index(skin_tone_for(player, mod_dir))
    wrist = TAPES.index(player.get("wrist_tape")) if player.get("wrist_tape") in TAPES else 0
    rec[0x5D] = (rec[0x5D] & 0x80) | (wrist << 5) | tone           # GameFace bit cleared
    thigh = player.get("thigh_tape", player.get("tight_tape"))
    thigh = TAPES.index(thigh) if thigh in TAPES else 0
    gloves = A.gloves_kind(player.get("gloves")) in ("stock", "image")
    rec[0x5E] = (rec[0x5E] & 0xF4) | thigh | (0x08 if gloves else 0)
    return bytes(rec)
