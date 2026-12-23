"""Settings > Gameplay > Tactics Mod (backend/tactics_mod.py): ama1's code put
in the player's own Rugby08.exe when on, taken out when off, an exe it is not
made for never touched. The shipped files hold none of the edits the mod does
its own way (the match laws, cpu_edge, star perks)."""
import hashlib
import json
import os
import struct
import sys
import zlib

import pytest

from backend import tactics_mod
from backend.tactics_mod import ASSETS, LAA, deploy, laa_offset, md5_without_laa

PE = 0x80


def fake_stock(flag=False):
    exe = bytearray(b"MZ" + bytes(range(256)) * 4)
    struct.pack_into("<I", exe, 0x3C, PE)
    exe[laa_offset(exe)] = 0x0F | (LAA if flag else 0)
    return bytes(exe)


@pytest.fixture
def game(tmp_path, monkeypatch):
    """A made-up exe and matching files -> (exe path, exe with the mod)."""
    stock, tail = fake_stock(), b"tactics" * 50
    edits = [[300, stock[300:302].hex(), "aabb"], [500, stock[500:501].hex(), "cc"]]
    built = bytearray(stock)
    built[300:302], built[500:501] = b"\xaa\xbb", b"\xcc"
    built += tail
    assets = tmp_path / "tactics"
    assets.mkdir()
    (assets / "tactics.bin").write_bytes(zlib.compress(tail))
    (assets / "tactics.json").write_text(json.dumps({
        "stock_size": len(stock), "stock_md5": md5_without_laa(stock),
        "built_md5": md5_without_laa(bytes(built)), "edits": edits}))
    monkeypatch.setattr(tactics_mod, "ASSETS", str(assets))
    folder = tmp_path / "game"
    folder.mkdir()
    (folder / "Rugby08.exe").write_bytes(stock)
    return folder / "Rugby08.exe", bytes(built)


def test_off_by_default():
    from shared.user_prefs import UserPrefs
    prefs = UserPrefs.__new__(UserPrefs)
    UserPrefs.__init__(prefs)
    assert prefs.tactics_mod is False


@pytest.mark.parametrize("flag", [False, True])
def test_on_then_off_gives_the_same_exe_back(game, flag):
    exe, built = game
    before = fake_stock(flag)
    exe.write_bytes(before)
    assert deploy(str(exe.parent), True)
    on = exe.read_bytes()
    assert md5_without_laa(on) == md5_without_laa(built)
    assert bool(on[laa_offset(on)] & LAA) is flag                   # the 4 GB flag is kept
    assert deploy(str(exe.parent), True) and exe.read_bytes() == on
    assert not deploy(str(exe.parent), False)
    assert exe.read_bytes() == before
    assert os.listdir(exe.parent) == ["Rugby08.exe"]


def test_another_build_put_there_by_hand(game):
    """ama1's own exe (a different section): replaced by ours, or taken out."""
    exe, built = game
    theirs = built[:len(fake_stock())] + b"another build" * 9
    exe.write_bytes(theirs)
    assert deploy(str(exe.parent), True) and exe.read_bytes() == built
    exe.write_bytes(theirs)
    assert not deploy(str(exe.parent), False) and exe.read_bytes() == fake_stock()


@pytest.mark.parametrize("content", [b"", b"MZ", b"some other exe" * 200])
@pytest.mark.parametrize("enabled", [True, False])
def test_unknown_exe_left_alone(game, content, enabled):
    exe, _built = game
    exe.write_bytes(content)
    assert not deploy(str(exe.parent), enabled)
    assert exe.read_bytes() == content


def test_failed_write_keeps_the_exe(game, monkeypatch):
    exe, _built = game

    def busy(*_a):
        raise PermissionError("in use")
    monkeypatch.setattr(tactics_mod.os, "replace", busy)
    assert not deploy(str(exe.parent), True)
    assert exe.read_bytes() == fake_stock()
    assert os.listdir(exe.parent) == ["Rugby08.exe"]


def test_missing_exe(tmp_path):
    assert not deploy(str(tmp_path), True)


def test_shipped_files_leave_our_patches_alone():
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
    from make_tactics_payload import OURS
    with open(os.path.join(ASSETS, "tactics.json"), encoding="utf-8") as f:
        spec = json.load(f)
    with open(os.path.join(ASSETS, "tactics.bin"), "rb") as f:
        tail = zlib.decompress(f.read())
    assert len(tail) == 77312 and spec["stock_size"] == 6278656
    for _why, ranges in OURS:
        for first, last in ranges:
            for address in range(first, last + 1):
                a = struct.pack("<I", address)
                assert b"\xC7\x05" + a not in tail and b"\xC6\x05" + a not in tail, hex(address)


STOCK = os.environ.get("R08_STOCK_EXE", "")


@pytest.mark.skipif(not os.path.isfile(STOCK), reason="needs the real Rugby08.exe (R08_STOCK_EXE)")
def test_real_exe_round_trip(tmp_path):
    with open(STOCK, "rb") as f:
        before = f.read()
    (tmp_path / "Rugby08.exe").write_bytes(before)
    assert deploy(str(tmp_path), True)
    assert (tmp_path / "Rugby08.exe").stat().st_size == 6278656 + 77312
    deploy(str(tmp_path), False)
    after = (tmp_path / "Rugby08.exe").read_bytes()
    assert hashlib.md5(after).digest() == hashlib.md5(before).digest()
