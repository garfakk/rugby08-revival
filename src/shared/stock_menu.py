"""
shared/stock_menu.py — the stock game's menu art and sounds
===========================================================
For the Rugby 08 menu style (ui/skin.py). Nothing of the game is shipped with
the mod: the pictures come from the player's own data.gob and the sounds from
its aems.big, decoded once and kept in the cache folder.

data.gob names its entries md5(path without extension) + extension, in lower
case. A menu background is a set of three photos the game shows in turn, each
an .fsh of three slices:
    frontend/textures/backgrounds/bg_<category>_<set>_<1..3>
The menu sounds are PCM clips in aems.big's fe_sfx.abk, one BNKl sample bank.
"""
import hashlib
import io
import os
import re
import struct
import threading
import wave

from shared.log import get_logger

log = get_logger(__name__)

BACKGROUND = "frontend/textures/backgrounds/bg_{:02d}_{:02d}_{:02d}.fsh"
PHOTOS_PER_SET = 3
#: The picture area of a background: the slices are 512 px tall, the photo is not.
_BLACK = 10

#: Menu event -> its clips in fe_sfx.abk, by number in the sample bank (0 is
#: empty), from the bank's own play lists; a transition plays one of its two
#: at random.
SOUNDS = {"wipe": (1, 2), "select": (3,), "move": (4,), "change": (5,), "back": (6,), "alert": (7,)}
_RATE = 22050


def entry_name(path):
    stem, _, ext = path.lower().rpartition(".")
    return f"{hashlib.md5(stem.encode('latin-1')).hexdigest()}.{ext}"


class BigFile:
    """A BIGF archive read by entry, its directory read once in one go."""

    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            head = f.read(16)
            if head[:4] not in (b"BIGF", b"BIG4"):
                raise ValueError(f"{path}: not a BIG archive")
            count, size = struct.unpack(">II", head[8:16])
            data = head + f.read(size)
        self.entries, pos = {}, 16
        for _ in range(count):
            offset, length = struct.unpack_from(">II", data, pos)
            end = data.index(b"\0", pos + 8)
            self.entries[data[pos + 8:end].decode("latin-1").lower()] = (offset, length)
            pos = end + 1

    def __contains__(self, name):
        return name in self.entries

    def read(self, name):
        from backend.mod_utils import is_refpack, refpack_decompress
        offset, length = self.entries[name]
        with open(self.path, "rb") as f:
            f.seek(offset)
            data = f.read(length)
        return refpack_decompress(data) if is_refpack(data) else data


def textures(data):
    """{name: PIL RGBA image} of an .fsh file (its long names when it has them)."""
    from PIL import Image
    from backend.mod_utils import _decode_a8r8g8b8, _decode_dxt1, _decode_dxt5, fsh_entries
    decoders = {0x60: (_decode_dxt1, 0.5), 0x62: (_decode_dxt5, 1), 0x7d: (_decode_a8r8g8b8, 4)}
    out = {}
    for tag, block in fsh_entries(data):
        code = block[0] & 0x7f
        if code not in decoders:
            continue
        w, h = struct.unpack_from("<HH", block, 4)
        decode, bytes_per_pixel = decoders[code]
        size = int(w * h * bytes_per_pixel)
        named = re.search(rb"p\0\0\0([A-Za-z0-9_]{2,31})\0", block[16 + size:])
        name = named.group(1).decode() if named else tag.strip("\0 ")
        out[name] = Image.fromarray(decode(block[16:16 + size], w, h), "RGBA")
    return out


def join_slices(images):
    """The slices of a full-screen picture side by side, without the black
    band under (and over) the photo."""
    import numpy as np
    from PIL import Image
    slices = [images[k] for k in sorted(images)]
    full = Image.new("RGB", (sum(s.width for s in slices), max(s.height for s in slices)))
    x = 0
    for s in slices:
        full.paste(s.convert("RGB"), (x, 0))
        x += s.width
    lit = np.asarray(full).max(axis=2) > _BLACK
    rows, cols = np.where(lit.mean(axis=1) > 0.05)[0], np.where(lit.mean(axis=0) > 0.05)[0]
    if len(rows) and len(cols):
        full = full.crop((int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1))
    return full


def _pcm_clip(bank, index):
    """WAV bytes of clip `index` of a BNKl bank: 16-bit PCM, mono or stereo."""
    count = struct.unpack_from("<H", bank, 6)[0]
    if index >= count:
        raise ValueError(f"no clip {index} in a bank of {count}")
    at = 20 + index * 4
    pos = at + struct.unpack_from("<I", bank, at)[0]
    if bank[pos:pos + 4] != b"PT\0\0":
        raise ValueError("not an EA sample header")
    pos += 4
    tags = {}
    while bank[pos] != 0xFF:
        tag = bank[pos]
        pos += 1
        if tag in (0xFC, 0xFD, 0xFE):
            continue
        n = bank[pos]
        tags[tag] = int.from_bytes(bank[pos + 1:pos + 1 + n], "big")
        pos += 1 + n
    samples, channels = tags[0x85], tags.get(0x82, 1)
    starts = [tags[0x88]] + ([tags[0x89]] if channels == 2 else [])
    import numpy as np
    tracks = [np.frombuffer(bank[s:s + samples * 2], "<i2") for s in starts]
    if any(len(t) != samples for t in tracks):
        raise ValueError("clip cut short")
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(tags.get(0x84, _RATE))
        w.writeframes(np.stack(tracks, axis=1).tobytes())
    return out.getvalue()


class StockMenu:
    """The stock menu assets as files in `cache_dir`. Every method gives a
    path, or None when the game files cannot be read (logged once)."""

    def __init__(self, gob_path, aems_path, cache_dir):
        self._paths = {"gob": gob_path, "aems": aems_path}
        self.cache_dir = cache_dir
        self._archives, self._failed = {}, set()

    def _archive(self, which):
        if which not in self._archives:
            self._archives[which] = BigFile(self._paths[which])
        return self._archives[which]

    def _file(self, name, make):
        """The cached file `name`, written with make()'s bytes the first time."""
        path = os.path.join(self.cache_dir, name)
        if os.path.isfile(path):
            return path
        if name in self._failed:
            return None
        try:
            data = make()
            os.makedirs(self.cache_dir, exist_ok=True)
            # never a half-written file under the final name
            part = f"{path}.{os.getpid()}-{threading.get_ident()}.part"
            with open(part, "wb") as f:
                f.write(data)
            os.replace(part, path)
            return path
        except Exception as e:          # an unusual or damaged game file: do without
            self._failed.add(name)
            log.warning(f"stock menu: no {name}: {e}")
            return None

    def background_sets(self, category):
        """The numbers of the photo sets the game has for a category."""
        try:
            gob = self._archive("gob")
        except (OSError, ValueError, struct.error) as e:
            if "gob" not in self._failed:
                self._failed.add("gob")
                log.warning(f"stock menu: cannot read the game's data.gob: {e}")
            return []
        out, n = [], 1
        while entry_name(BACKGROUND.format(category, n, 1)) in gob:
            out.append(n)
            n += 1
        return out

    def background(self, category, number, photo):
        def make():
            data = self._archive("gob").read(entry_name(BACKGROUND.format(category, number, photo)))
            picture = join_slices(textures(data))
            if min(picture.size) < 64:
                raise ValueError("empty picture")
            out = io.BytesIO()
            picture.save(out, "JPEG", quality=92)
            return out.getvalue()
        return self._file(f"bg_{category:02d}_{number:02d}_{photo:02d}.jpg", make)

    def texture(self, name, package="frontend/textures/fe_common"):
        """One picture of the menus' common texture pack (title, underline...)."""
        def make():
            out = io.BytesIO()
            pack = textures(self._archive("gob").read(entry_name(package + ".fsh")))
            (pack.get(name) or pack[name[:4]]).save(out, "PNG")     # no long name: its 4-letter tag
            return out.getvalue()
        return self._file(f"{name}.png", make)

    def sounds(self, event):
        """The WAV files of a menu event (SOUNDS)."""
        def clip(index):
            abk = self._archive("aems").read("fe_sfx.abk")
            return _pcm_clip(abk[abk.index(b"BNKl"):], index)
        files = [self._file(f"sfx_{i}.wav", lambda i=i: clip(i)) for i in SOUNDS[event]]
        return [f for f in files if f]
