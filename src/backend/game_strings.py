"""
backend/game_strings.py — the game's text table (its menus, match captions).

Rugby 08 reads its texts from strings/stablesku.english or .french (loose
files next to the exe override the ones in data.gob, the game picks one of
the two from its install language). The format:

    u32 count, u32 size of what follows, u32 highest id
    then per text: u16 id, the text in Latin-1, a 0 byte

The game's fonts draw Latin-1, but some of its codes (¡ ¢ ¤ ¸ »...) are
controller button pictures, not the characters: a translation keeps only
the ones its English text has.

Languages: English and French are the game's own tables
(assets/templates/game_strings.*); Italian and Spanish are the English table
with the texts of assets/i18n/game/<code>.json over it.
"""
import os
import struct
import unicodedata

# codes the fonts draw as button pictures or symbols: kept only when the
# English text has them
_SYMBOLS = {chr(c) for c in range(0xA1, 0xC0)} - {"·"}
_PLAIN = {"’": "'", "‘": "'", "“": '"', "”": '"', "«": '"', "»": '"', "–": "-", "—": "-",
          "…": "...", "¡": "", "¿": "", " ": " ", " ": " ", "œ": "oe", "Œ": "OE"}


def read(path):
    """id -> text of a table file ({} when it can't be read)."""
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return {}
    return parse(data)


def parse(data):
    out = {}
    pos = 12
    while pos + 2 < len(data):
        sid = struct.unpack_from("<H", data, pos)[0]
        end = data.find(b"\0", pos + 2)
        if end < 0:
            break
        out[sid] = data[pos + 2:end].decode("latin-1")
        pos = end + 1
    return out


def build(texts):
    """The file bytes of an id -> text table."""
    body = bytearray()
    for sid in sorted(texts):
        body += struct.pack("<H", sid) + encode(texts[sid]) + b"\0"
    return struct.pack("<III", len(texts), len(body), max(texts) if texts else 0) + bytes(body)


def write(path, texts):
    with open(path, "wb") as fh:
        fh.write(build(texts))


def encode(text):
    """Latin-1 bytes; a character outside it loses its accent or goes."""
    out = []
    for ch in str(text):
        if ord(ch) < 256:
            out.append(ch)
            continue
        if ch in _PLAIN:
            out.append(_PLAIN[ch])
            continue
        base = "".join(c for c in unicodedata.normalize("NFKD", ch)
                       if not unicodedata.combining(c) and ord(c) < 256)
        out.append(base)
    return "".join(out).encode("latin-1", errors="replace").replace(b"\0", b"")


def game_safe(translation, english):
    """A translation the game shows as written: typographic marks made plain
    (¡ ¿ « » are button pictures in the game's fonts), and only the button
    codes its English text has."""
    out = []
    for ch in translation:
        if ch in _SYMBOLS and ch not in english:
            out.append(_PLAIN.get(ch, ""))
        elif ch in _PLAIN and ord(ch) >= 256:
            out.append(_PLAIN[ch])
        else:
            out.append(ch)
    return "".join(out)


def translated(english, french, code, entries):
    """The table for language `code`: French = the game's own French; another
    language = the English with `entries` (id -> text) over it. None for
    English."""
    if code == "fr":
        return dict(french)
    if code == "en" or not entries:
        return None
    out = dict(english)
    for sid, text in entries.items():
        if sid in out and text:
            out[sid] = game_safe(text, out[sid])
    return out
