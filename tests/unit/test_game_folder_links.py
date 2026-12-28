"""A game folder partly made of links to another copy of the game, and files
replaced while a game still uses them (backend/mod_utils.py)."""
import os

import pytest

from backend import mod_utils


def _link(target, path):
    try:
        os.symlink(target, path)
    except (OSError, NotImplementedError):
        pytest.skip("no symbolic links here")


def test_a_copy_never_goes_through_a_link(tmp_path):
    new, other, link = tmp_path / "new.dll", tmp_path / "other.dll", tmp_path / "game.dll"
    new.write_bytes(b"new")
    other.write_bytes(b"other copy's")
    _link(other, link)
    assert mod_utils.copy_file(str(new), str(link))
    assert not link.is_symlink() and link.read_bytes() == b"new"
    assert other.read_bytes() == b"other copy's"


@pytest.mark.skipif(os.name == "nt", reason="Windows refuses to replace an open file")
def test_a_file_in_use_keeps_its_content(tmp_path):
    new, dll = tmp_path / "new.dll", tmp_path / "game.dll"
    new.write_bytes(b"new")
    dll.write_bytes(b"old")
    with open(dll, "rb") as used:                   # as a running game has its DLLs
        assert mod_utils.copy_file(str(new), str(dll))
        assert used.read() == b"old"
    assert dll.read_bytes() == b"new"
    assert sorted(os.listdir(tmp_path)) == ["game.dll", "new.dll"]


def test_a_failed_copy_leaves_the_file(tmp_path):
    dll = tmp_path / "game.dll"
    dll.write_bytes(b"old")
    assert not mod_utils.copy_file(str(tmp_path / "missing"), str(dll))
    assert dll.read_bytes() == b"old" and os.listdir(tmp_path) == ["game.dll"]


def test_linked_game_files_become_real_ones(tmp_path):
    stock, game = tmp_path / "stock", tmp_path / "game"
    (stock / "Data").mkdir(parents=True)
    game.mkdir()
    (stock / "Rugby08.exe").write_bytes(b"exe")
    (game / "own.xml").write_bytes(b"own")
    _link(stock / "Rugby08.exe", game / "Rugby08.exe")
    _link(stock / "gone.big", game / "gone.big")
    _link(stock / "Data", game / "Data")
    assert mod_utils.unlink_game_files(str(game)) == 2
    assert not (game / "Rugby08.exe").is_symlink() and (game / "Rugby08.exe").read_bytes() == b"exe"
    assert not os.path.lexists(game / "gone.big")
    assert (game / "Data").is_symlink() and (game / "own.xml").read_bytes() == b"own"
    (game / "Rugby08.exe").write_bytes(b"patched")
    assert (stock / "Rugby08.exe").read_bytes() == b"exe"
    assert mod_utils.unlink_game_files(str(game)) == 0
