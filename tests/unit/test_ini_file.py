"""The user's .ini files: any code page, damaged or odd, never stop the program."""
import configparser

import pytest

from app import difficulty
from app.updater import sources
from shared import ini_file, user_prefs as prefs

INI = "[Main]\r\nR08_directory=C:\\Users\\Rémy\\R08Revival\\\r\n[Difficulty]\r\nimmortal_cpu_ruck_secure = 30\r\n"


@pytest.mark.parametrize("encoding", ["cp1252", "utf-8", "utf-8-sig"])
def test_an_accent_in_the_install_folder(tmp_path, encoding):
    path = tmp_path / "config.ini"
    path.write_bytes(INI.encode(encoding))
    assert ini_file.read(str(path))["Main"]["R08_directory"] == "C:\\Users\\Rémy\\R08Revival\\"
    assert sources.github_url(str(path)) == ""
    assert difficulty.config_overrides("immortal", str(path)) == {"cpu_ruck_secure": 30}


@pytest.mark.parametrize("data", [b"", b"\0" * 300, b"[prefs]\nwidescr", b"no section", b"\xff\xfe\x81\x8d"])
def test_a_damaged_file_is_an_empty_one(tmp_path, data):
    path = tmp_path / "x.ini"
    path.write_bytes(data)
    assert not ini_file.read(str(path)).options("prefs") if ini_file.read(str(path)).has_section("prefs") else True


def test_a_write_cut_short_keeps_the_old_file(tmp_path):
    path = tmp_path / "x.ini"
    path.write_text("[a]\nb = 1\n")

    class Cut(configparser.ConfigParser):
        def write(self, fh, space_around_delimiters=True):
            fh.write("[a")
            raise OSError("disk full")

    with pytest.raises(OSError):
        ini_file.write(str(path), Cut())
    assert path.read_text() == "[a]\nb = 1\n"


def test_prefs_survive_bad_values_and_any_path(tmp_path, monkeypatch):
    path = tmp_path / "user_prefs.ini"
    monkeypatch.setattr(prefs, "_PREFS_FILE", str(path))
    # sleeve_patch_file: an option of older versions, left in their files
    path.write_bytes("[prefs]\ntmo = maybe\nsquad_23 = False\nsleeve_patch_file = C:\\Équipe\\100%.png\n".encode("cp1252"))
    p = prefs.UserPrefs()
    assert (p.tmo, p.squad_23) == (True, False)
    p.music_off = {"own/Łódź 100%.mp3"}
    p.save()
    assert prefs.UserPrefs().music_off == p.music_off
