"""ui/music.py download of the menu music missing from a source checkout
(e42a7b64): only missing files with a URL are offered, and a download is
written to <name>.part and renamed only once complete."""
import io
import json
import os

import pytest

from shared.config import config
from ui import music


@pytest.fixture
def music_dir(tmp_path, monkeypatch):
    manifest = {"tracks": [
        {"file": "a.mp3", "title": "A", "download_url": "http://x/a.mp3", "download_size": 3},
        {"file": "b.mp3", "title": "B", "download_url": "http://x/b.mp3"},
        {"file": "c.mp3", "title": "C"},                                    # no URL
    ], "loading_track": {"file": "load.mp3", "title": "L", "download_url": "http://x/l.mp3"}}
    (tmp_path / "tracks.json").write_text(json.dumps(manifest))
    (tmp_path / "b.mp3").write_bytes(b"already here")
    monkeypatch.setattr(config, "menu_music_directory", str(tmp_path))
    return tmp_path


def test_missing_downloads(music_dir):
    items = music.missing_downloads()
    assert [i["file"] for i in items] == ["a.mp3", "load.mp3"]
    assert items[0]["size"] == 3 and items[0]["dest"] == str(music_dir / "a.mp3")


def test_missing_downloads_unreadable_manifest(music_dir, monkeypatch):
    (music_dir / "tracks.json").write_text("{broken")
    assert music.missing_downloads() == []
    monkeypatch.setattr(config, "menu_music_directory", str(music_dir / "nope"))
    assert music.missing_downloads() == []


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_downloader_part_then_rename(music_dir, monkeypatch):
    seen_parts = []

    def fake_urlopen(req, timeout):
        assert req.get_header("User-agent") == music.DOWNLOAD_UA
        if "l.mp3" in req.full_url:
            raise OSError("HTTP 404")
        seen_parts.append(os.listdir(music_dir))
        return _Resp(b"MP3DATA")

    monkeypatch.setattr(music.urllib.request, "urlopen", fake_urlopen)
    results = []
    dl = music.MusicDownloader(music.missing_downloads())
    dl.finished.connect(lambda done, failed: results.append((done, failed)))
    dl._run()                                               # synchronously
    done, failed = results[0]
    assert done == ["a.mp3"]
    assert failed == [("L", "HTTP 404")]
    assert (music_dir / "a.mp3").read_bytes() == b"MP3DATA"
    assert not any(n.endswith(".part") for n in os.listdir(music_dir))
    assert not (music_dir / "load.mp3").exists()


def test_bundled_manifest_tracks_are_downloadable():
    """Every bundled track has a URL and a size, loading loop included."""
    with open(os.path.join(config.menu_music_directory, "tracks.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    entries = manifest["tracks"] + ([manifest["loading_track"]] if manifest.get("loading_track") else [])
    assert entries
    for e in entries:
        assert e.get("download_url") and e.get("download_size"), e.get("file")


@pytest.fixture
def own_dir(music_dir, tmp_path, monkeypatch):
    from shared.user_prefs import user_prefs
    monkeypatch.setattr(config, "user_music_directory", str(tmp_path / "own"))
    monkeypatch.setattr(user_prefs, "music_off", set())
    monkeypatch.setattr(user_prefs, "save", lambda: None)
    return tmp_path / "own"


def _id3(title, artist, encoding=3):
    codec = {1: "utf-16", 3: "utf-8"}[encoding]
    frames = b"".join(n + (len(t.encode(codec)) + 1).to_bytes(4, "big") + b"\0\0" + bytes([encoding]) + t.encode(codec)
                      for n, t in ((b"TPE1", artist), (b"TIT2", title)))
    return b"ID3\x03\0\0" + bytes([0, 0, len(frames) >> 7, len(frames) & 127]) + frames


def test_names_of_a_users_file(tmp_path):
    def name(file, data=b""):
        (tmp_path / file).write_bytes(data)
        return music.track_names(str(tmp_path / file))
    assert name("x.mp3", _id3("Été", "Zoé")) == ("Été", "Zoé")
    assert name("y.mp3", _id3("Été", "Zoé", 1)) == ("Été", "Zoé")
    assert name("03 - Some Band - Loud_Song.mp3") == ("Loud Song", "Some Band")
    assert name("1984.ogg") == ("1984", "") and name("Loud.wav") == ("Loud", "")
    assert name("cut.mp3", _id3("A title", "B")[:14]) == ("cut", "")         # a broken tag


def test_user_tracks_added_turned_off_removed(own_dir, tmp_path, qapp):
    from shared.user_prefs import user_prefs
    source = tmp_path / "Band - 100% Loud.mp3"
    source.write_bytes(b"one")
    (tmp_path / "text.txt").write_bytes(b"no")
    added, refused = music.add_user_tracks([str(source), str(tmp_path / "text.txt"), str(tmp_path / "gone.mp3")])
    assert added == ["own/Band - 100% Loud.mp3"] and [n for n, _why in refused] == ["text.txt", "gone.mp3"]
    assert music.add_user_tracks([str(source)])[0] == added                 # the same file: once
    source.write_bytes(b"two")                                              # another one, same name
    assert music.add_user_tracks([str(source)])[0] == ["own/Band - 100% Loud (2).mp3"]
    assert [t["id"] for t in music.MenuMusic.all_tracks()] == ["b.mp3", *sorted(added + ["own/Band - 100% Loud (2).mp3"], key=str.lower)]
    player = music.MenuMusic()
    user_prefs.music_off = {"b.mp3", added[0]}
    player.reload()
    assert [t["title"] for t in player._tracks] == ["100% Loud (2)"]
    player.remove_user_track("own/Band - 100% Loud (2).mp3")
    assert sorted(os.listdir(own_dir)) == ["Band - 100% Loud.mp3"] and not player.available
    player.start(), player.skip()                                           # silence, no error


def test_playing_track_goes_on_when_another_is_turned_off(own_dir, tmp_path, qapp):
    from shared.user_prefs import user_prefs
    for n in "cd":
        (tmp_path / f"{n}.mp3").write_bytes(b"x")
    player = music.MenuMusic()
    playing = player.current()["id"]
    other = next(t["id"] for t in player._tracks if t["id"] != playing)
    user_prefs.music_off = {other}
    player.reload()
    assert player.current()["id"] == playing
    user_prefs.music_off = {playing}
    player.reload()
    assert player.current()["id"] == other


def test_music_off_saved(tmp_path, monkeypatch):
    from shared import user_prefs as module
    monkeypatch.setattr(module, "_PREFS_FILE", str(tmp_path / "p.ini"))
    prefs = module.UserPrefs()
    assert prefs.music_off == set()
    prefs.music_off = {"a.mp3", "own/Zoé 100% & ; = Живой.mp3"}
    prefs.save()
    assert module.UserPrefs().music_off == prefs.music_off
