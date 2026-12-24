"""shared/stock_menu.py: the stock menus' pictures and sounds, on archives
made here (no game file in the repository)."""
import struct
import wave

import pytest

from shared.stock_menu import BACKGROUND, SOUNDS, StockMenu, _pcm_clip, entry_name, join_slices


def big(files):
    names = b""
    size = 16 + sum(8 + len(n) + 1 for n in files)
    at, body = size, b""
    for name, data in files.items():
        names += struct.pack(">II", at, len(data)) + name.encode() + b"\0"
        at += len(data)
        body += data
    return b"BIGF" + struct.pack("<I", at) + struct.pack(">II", len(files), size - 16) + names + body


def bank(clips):
    """A BNKl bank of mono clips, slot 0 empty as in the game's."""
    count = len(clips) + 1
    head = bytearray(b"BNKl" + struct.pack("<HH", 5, count) + bytes(12) + bytes(4 * count))
    heads_size = 32
    data_at = len(head) + heads_size * len(clips)
    for i, samples in enumerate(clips):
        at = 20 + (i + 1) * 4
        pos = len(head)
        struct.pack_into("<I", head, at, pos - at)
        tags = (b"PT\0\0\xfd" + b"\x85\x02" + len(samples).to_bytes(2, "big")
                + b"\x84\x02" + (22050).to_bytes(2, "big") + b"\x88\x02" + data_at.to_bytes(2, "big") + b"\xff")
        head += tags.ljust(heads_size, b"\0")
        data_at += len(samples) * 2
    return bytes(head) + b"".join(struct.pack(f"<{len(c)}h", *c) for c in clips)


@pytest.fixture
def clips():
    return [[n * 100 + k for k in range(8)] for n in range(1, 8)]


def test_entry_names_are_the_games():
    assert entry_name("Frontend/Textures/FE_common.FSH") == entry_name("frontend/textures/fe_common.fsh")
    assert entry_name("a/b.fsh").endswith(".fsh") and len(entry_name("a/b.fsh")) == 36


def test_every_menu_sound_is_its_own_clip(tmp_path, clips):
    aems = tmp_path / "aems.big"
    aems.write_bytes(big({"other.abk": b"x", "fe_sfx.abk": b"ABKC" + bytes(20) + bank(clips)}))
    menu = StockMenu(str(tmp_path / "no.gob"), str(aems), str(tmp_path / "cache"))
    for event, numbers in SOUNDS.items():
        files = menu.sounds(event)
        assert len(files) == len(numbers)
        for path, number in zip(files, numbers):
            with wave.open(path) as w:
                assert (w.getframerate(), w.getnchannels()) == (22050, 1)
                assert struct.unpack("<8h", w.readframes(8)) == tuple(clips[number - 1])


def test_clip_outside_the_bank(clips):
    with pytest.raises(ValueError):
        _pcm_clip(bank(clips), 9)


def test_background_sets_are_counted_in_the_archive(tmp_path):
    gob = tmp_path / "data.gob"
    gob.write_bytes(big({entry_name(BACKGROUND.format(3, n, 1)): b"x" for n in (1, 2, 3)}))
    menu = StockMenu(str(gob), "", str(tmp_path / "cache"))
    assert menu.background_sets(3) == [1, 2, 3]
    assert menu.background_sets(4) == []
    assert menu.background(3, 1, 1) is None            # there, but not a picture


def test_no_game_files_is_no_error(tmp_path):
    menu = StockMenu(str(tmp_path / "a"), str(tmp_path / "b"), str(tmp_path / "cache"))
    assert menu.background_sets(0) == []
    assert menu.background(0, 1, 1) is None and menu.texture("title") is None
    assert menu.sounds("move") == []


def test_photo_slices_joined_without_the_black_band():
    from PIL import Image
    slices = {}
    for i, colour in enumerate(((200, 0, 0), (0, 200, 0), (0, 0, 200))):
        s = Image.new("RGBA", (64, 128), (0, 0, 0, 255))
        s.paste(colour + (255,), (0, 0, 64, 100))
        slices[f"bg{i + 1}"] = s
    full = join_slices(slices)
    assert full.size == (192, 100)
    assert full.getpixel((10, 10)) == (200, 0, 0) and full.getpixel((180, 90)) == (0, 0, 200)
