"""
ui/music.py — menu background music
========================================
A shuffled rock playlist that runs under the menus, handing off to a single
dedicated loop (see LOADING_TRACK_FILE) while a match loads, and shutting up
entirely once the game's own audio takes over. Two pieces:

* `MenuMusic` — the player. Reads assets/audio/menu/tracks.json (see
  CREDITS.md next to it: every track is Creative Commons (BY, some with SA/NC/ND), so the artist MUST
  stay credited — that is what the medal below is for, not decoration).
  Drop a file in that folder and add a manifest entry to extend the
  playlist; no code change needed.
* The user's own files (Settings > Audio): copied to user_data/music by
  `add_user_tracks`, played with the rest. Any track can be turned off there
  (user_prefs.music_off); the loading loop always plays.
* `TrackMedal` — the bottom-left "now playing" plate that slides in whenever
  a track starts and fades itself back out a few seconds later.
* `missing_downloads` / `MusicDownloader` — the mp3s are not in git; a dev
  run (python, not the released exe, which ships them) offers to fetch the
  missing ones from each manifest entry's `download_url`.

Alt skips to the next track; the skip is wired app-wide in
main.MainWindow.eventFilter, since menu focus lives in whatever tile or row
the user is on, not in a widget this module owns.
"""
import filecmp
import json
import os
import random
import re
import shutil
import threading
import urllib.request

from PyQt5.QtWidgets import QWidget, QGraphicsOpacityEffect
from PyQt5.QtGui import QPainter, QColor, QFont, QFontMetrics, QPen
from PyQt5.QtCore import (
    Qt, QObject, QUrl, QRectF, QPropertyAnimation, QSequentialAnimationGroup,
    QEasingCurve, QEvent, QPoint, QVariantAnimation, pyqtSignal,
)
from PyQt5.QtMultimedia import QMediaPlayer, QMediaContent

from shared.config import config
from shared.game_profile import game_profile
from shared.user_prefs import user_prefs
from ui.theme import (
    STOCK,
    BG_RAISED, BORDER, ACCENT, FG_PRIMARY, FG_SECONDARY, FG_MUTED,
    FONT_DISPLAY, FONT_BODY,
)
from ui.broadcast import tracked_font, draw_frame

# Dedicated loading-screen loop — kept separate from the shuffled menu
# playlist (tracks.json) entirely, so it never turns up at random in the
# menus and the menus never turn up during a load.
LOADING_TRACK_FILE = "rock_metal_energetic_instrumental.mp3"
# Fade-out of the loading loop once the loading ring reaches 100 %.
LOADING_FADE_OUT_MS = 1500


from shared.log import get_logger

log = get_logger(__name__)


# The user's own music: what the system's player reads (Windows: Media Foundation)
USER_FORMATS = (".mp3", ".wav", ".wma", ".m4a", ".aac", ".flac", ".ogg")
OWN = "own/"        # before a user file's name in a track id


def _id3_names(path):
    """(title, artist) of an mp3's ID3v2 tag, "" for what it does not say."""
    found = {}
    try:
        with open(path, "rb") as f:
            head = f.read(10)
            if head[:3] != b"ID3" or head[3] not in (3, 4) or head[5] & 0x40:
                return "", ""
            size = lambda b, bits: sum(v << (bits * (3 - i)) for i, v in enumerate(b))
            data = f.read(min(size(head[6:10], 7), 1 << 20))
        at, bits = 0, 7 if head[3] == 4 else 8
        while at + 10 < len(data) and data[at:at + 1].isalnum() and len(found) < 2:
            name, length = data[at:at + 4], size(data[at + 4:at + 8], bits)
            if name in (b"TIT2", b"TPE1") and length > 1:
                body = data[at + 10:at + 10 + length]
                codec = {0: "latin-1", 1: "utf-16", 2: "utf-16-be", 3: "utf-8"}.get(body[0], "latin-1")
                found[name] = body[1:].decode(codec, "ignore").split("\0")[0].strip()
            at += 10 + length
    except OSError:
        pass
    return found.get(b"TIT2", ""), found.get(b"TPE1", "")


def track_names(path):
    """(title, artist) of a user's file: its tag, else "Artist - Title.mp3"."""
    title, artist = _id3_names(path) if path.lower().endswith(".mp3") else ("", "")
    if not title:
        stem = os.path.splitext(os.path.basename(path))[0].replace("_", " ").strip()
        stem = re.sub(r"^\d{1,3}[ .-]+(?=\D)", "", stem)          # a track number
        first, sep, rest = stem.partition(" - ")
        title, artist = (rest.strip(), artist or first.strip()) if sep and rest.strip() else (stem, artist)
    return title, artist


def add_user_tracks(paths):
    """Copy the user's files to user_data/music. Returns (ids added,
    [(name, reason)] left out)."""
    directory = config.user_music_directory
    added, refused = [], []
    for path in paths:
        name = os.path.basename(path)
        stem, ext = os.path.splitext(name)
        if ext.lower() not in USER_FORMATS:
            refused.append((name, "Not a music file"))
            continue
        try:
            os.makedirs(directory, exist_ok=True)
            dest, n = os.path.join(directory, name), 2
            while os.path.exists(dest) and not (os.path.samefile(dest, path)
                                                or filecmp.cmp(dest, path, shallow=False)):
                dest, n = os.path.join(directory, f"{stem} ({n}){ext}"), n + 1
            if not os.path.exists(dest):
                shutil.copyfile(path, dest + ".part")
                os.replace(dest + ".part", dest)
            added.append(OWN + os.path.basename(dest))
        except OSError as exc:
            log.warning(f"Menu music: could not add {path}: {exc}")
            refused.append((name, exc.strerror or str(exc)))
    return added, refused


class MenuMusic(QObject):
    """Shuffled, endlessly looping playlist. Every public method is safe to
    call when no tracks were found or the platform has no working media
    backend — the whole feature then silently does nothing rather than
    taking the menus down with it."""

    track_started = pyqtSignal(str, str)   # title, artist

    # Share of the music volume kept while a sound clip is previewed.
    DUCK_SHARE = 0.35
    _instance = None

    def __init__(self, parent=None):
        super().__init__(parent)
        MenuMusic._instance = self
        self._ducked = False
        self._tracks = self._load_manifest()
        self._order = list(range(len(self._tracks)))
        random.shuffle(self._order)
        self._pos = 0
        self._suspended = False   # a match owns the speakers right now
        self._loading = False     # looping the dedicated loading track, not the playlist
        self._failed = False
        self._bad = set()         # ids of the files the player can't read

        self._player = QMediaPlayer(self)
        self._player.setVolume(self._target_volume())
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.error.connect(self._on_error)

    def _target_volume(self):
        """Same "Music" slider as the game's own audio settings
        (shared.game_profile, key "vol_music") — one volume for both.
        Lowered while a clip preview plays (see duck)."""
        volume = max(0, min(100, int(game_profile.get("vol_music"))))
        return int(volume * self.DUCK_SHARE) if self._ducked else volume

    @classmethod
    def duck(cls, on):
        """Lower the music under a sound clip preview (on) / restore it."""
        music = cls._instance
        if music is None or music._ducked == on:
            return
        music._ducked = on
        if not music._suspended and getattr(music, "_fade_anim", None) is None:
            music._player.setVolume(music._target_volume())

    def _loading_track_path(self):
        directory = getattr(config, "menu_music_directory", None)
        if not directory:
            return None
        path = os.path.join(directory, LOADING_TRACK_FILE)
        return path if os.path.isfile(path) else None

    # ── manifest ─────────────────────────────────────────────────────────
    @staticmethod
    def all_tracks():
        """Every track there is, the mod's then the user's, on or off:
        [{"id", "path", "title", "artist", "own"}]."""
        return MenuMusic._mod_tracks() + MenuMusic._user_tracks()

    @staticmethod
    def _mod_tracks():
        directory = getattr(config, "menu_music_directory", None)
        if not directory or not os.path.isdir(directory):
            return []
        manifest = os.path.join(directory, "tracks.json")
        try:
            with open(manifest, "r", encoding="utf-8") as fh:
                entries = json.load(fh).get("tracks", [])
        except (OSError, ValueError) as exc:
            log.warning(f"Menu music: cannot read {manifest}: {exc}")
            return []
        tracks = []
        for entry in entries:
            path = os.path.join(directory, entry.get("file", ""))
            if not os.path.isfile(path):
                log.warning(f"Menu music: missing file {path}, skipped")
                continue
            tracks.append({
                "id": entry["file"],
                "path": path,
                "title": entry.get("title", os.path.basename(path)),
                "artist": entry.get("artist", ""),
                "own": False,
            })
        return tracks

    @staticmethod
    def _user_tracks():
        directory = getattr(config, "user_music_directory", None)
        try:
            names = sorted(os.listdir(directory), key=str.lower) if directory else []
        except OSError:
            return []                       # none added yet
        tracks = []
        for name in names:
            if name.lower().endswith(USER_FORMATS):
                path = os.path.join(directory, name)
                title, artist = track_names(path)
                tracks.append({"id": OWN + name, "path": path, "title": title, "artist": artist, "own": True})
        return tracks

    @staticmethod
    def _load_manifest():
        """The tracks to play: all but those turned off in Settings."""
        return [t for t in MenuMusic.all_tracks() if t["id"] not in user_prefs.music_off]

    def reload(self):
        """Read the tracks again (missing ones downloaded, Settings > Audio).
        What is playing goes on when it still is in the list; else the next
        one starts, or silence when none is left."""
        playing = self.current()
        self._tracks = self._load_manifest()
        self._order = list(range(len(self._tracks)))
        random.shuffle(self._order)
        self._pos = 0
        if self._suspended:
            return
        kept = next((i for i, t in enumerate(self._tracks) if playing and t["id"] == playing["id"]), None)
        if kept is not None:
            self._order.remove(kept)
            self._order.insert(0, kept)
        elif self._player.state() != QMediaPlayer.StoppedState:
            self._player.stop()
            self.start()

    def remove_user_track(self, track_id):
        """Delete one of the user's own files from user_data/music."""
        path = os.path.join(config.user_music_directory, os.path.basename(track_id[len(OWN):]))
        if self.current() and self.current()["id"] == track_id and not self._suspended:
            self._player.stop()
            self._player.setMedia(QMediaContent())      # Windows: let go of the file first
        try:
            os.remove(path)
        except OSError as exc:
            log.warning(f"Menu music: could not remove {path}: {exc}")
        user_prefs.music_off.discard(track_id)
        user_prefs.save()
        self.reload()
        self.start()

    @property
    def available(self):
        return bool(self._tracks) and not self._failed

    def current(self):
        if not self.available:
            return None
        return self._tracks[self._order[self._pos]]

    # ── transport ────────────────────────────────────────────────────────
    def start(self):
        """First play, or resume after a match. No-op while already
        playing, so screen changes can call it freely."""
        if not self.available or self._suspended:
            return
        if self._player.state() == QMediaPlayer.PlayingState:
            return
        if self._player.state() == QMediaPlayer.PausedState:
            self._player.setVolume(self._target_volume())
            self._player.play()
            return
        self._play_current()

    def suspend(self):
        self._cancel_fade()
        self._suspend_now()

    def _suspend_now(self):
        """A match is starting: stop dead and refuse to restart until
        `release()`. Stops rather than pauses — the game owns audio for
        however long the match lasts, and a paused player holding the
        device open is what makes the game's own sound stutter on some
        ALSA/PulseAudio setups."""
        self._suspended = True
        self._loading = False
        self._player.stop()

    def play_loading(self):
        """A match is loading: swap to the dedicated loading track (see
        LOADING_TRACK_FILE), looping, instead of the shuffled playlist. Call
        `stop_loading()` once loading ends, before the game's own audio takes
        over."""
        self._suspended = True
        self._loading = True
        path = self._loading_track_path()
        if path is None:
            log.warning(f"Menu music: loading track {LOADING_TRACK_FILE} not found")
            self._player.stop()
            return
        self._player.setMedia(QMediaContent(QUrl.fromLocalFile(path)))
        self._player.setVolume(self._target_volume())
        self._player.play()

    def stop_loading(self, fade_ms=LOADING_FADE_OUT_MS):
        """Loading is over — fade the loop out, then stop dead like
        `suspend()`. The player stays suspended meanwhile, so nothing else
        can restart it."""
        self._cancel_fade()
        if (fade_ms <= 0 or not self._loading
                or self._player.state() != QMediaPlayer.PlayingState):
            self.suspend()
            return
        self._suspended = True
        start = self._player.volume()
        anim = QVariantAnimation(self)
        anim.setStartValue(start)
        anim.setEndValue(0)
        anim.setDuration(fade_ms)
        anim.setEasingCurve(QEasingCurve.InQuad)
        anim.valueChanged.connect(lambda v: self._player.setVolume(int(v)))
        anim.finished.connect(self._finish_fade)
        self._fade_anim = anim
        anim.start()

    def _cancel_fade(self):
        anim = getattr(self, "_fade_anim", None)
        if anim is not None:
            self._fade_anim = None
            anim.stop()
            anim.deleteLater()

    def _finish_fade(self):
        self._fade_anim = None
        self.suspend()
        self._player.setVolume(self._target_volume())

    def release(self):
        """Back in the menus — allowed to play again."""
        self._cancel_fade()
        self._suspended = False
        self._loading = False

    def skip(self):
        """Alt: next track, restarting the shuffle order once it runs out."""
        if not self.available or self._suspended:
            return
        self._pos = (self._pos + 1) % len(self._order)
        if self._pos == 0:
            random.shuffle(self._order)
        self._play_current()

    def set_volume(self, value):
        self._player.setVolume(max(0, min(100, int(value))))

    def _play_current(self):
        track = self.current()
        if track is None:
            return
        self._player.setMedia(QMediaContent(QUrl.fromLocalFile(track["path"])))
        self._player.setVolume(self._target_volume())
        self._player.play()
        self.track_started.emit(track["title"], track["artist"])

    # ── player callbacks ─────────────────────────────────────────────────
    def _on_status(self, status):
        if status == QMediaPlayer.EndOfMedia:
            if self._loading:
                self._player.setPosition(0)
                self._player.play()
            elif not self._suspended:
                self.skip()
        elif status == QMediaPlayer.InvalidMedia:
            if self._loading:
                log.warning(f"Menu music: unplayable loading track {LOADING_TRACK_FILE}")
            else:
                log.warning(f"Menu music: unplayable file {self.current()}")
                self._bad.add((self.current() or {}).get("id"))
                if any(t["id"] not in self._bad for t in self._tracks):     # else silence, not a loop
                    self.skip()

    def _on_error(self, *_args):
        # A missing platform codec/backend reports here, once per media.
        # Give up on music entirely rather than error-looping the playlist.
        if self._player.error() in (QMediaPlayer.ResourceError,
                                    QMediaPlayer.ServiceMissingError):
            log.warning(f"Menu music disabled: {self._player.errorString()}")
            self._failed = True
            self._player.stop()


# ── downloading missing tracks (dev runs) ────────────────────────────────
DOWNLOAD_TIMEOUT_S = 30
DOWNLOAD_UA = "Rugby08Revival/1.0 (menu music download)"


def missing_downloads():
    """[{"file", "title", "url", "size", "dest"}] for every manifest track —
    playlist and loading loop — whose file is not on disk but which has a
    `download_url`. Empty when nothing is missing or the manifest is
    unreadable."""
    directory = getattr(config, "menu_music_directory", None)
    if not directory or not os.path.isdir(directory):
        return []
    try:
        with open(os.path.join(directory, "tracks.json"), "r", encoding="utf-8") as fh:
            manifest = json.load(fh)
    except (OSError, ValueError):
        return []
    entries = list(manifest.get("tracks", []))
    if manifest.get("loading_track"):
        entries.append(manifest["loading_track"])
    out = []
    for entry in entries:
        name, url = entry.get("file", ""), entry.get("download_url", "")
        dest = os.path.join(directory, name)
        if name and url and not os.path.isfile(dest):
            out.append({"file": name, "title": entry.get("title", name), "url": url,
                        "size": int(entry.get("download_size") or 0), "dest": dest})
    return out


class MusicDownloader(QObject):
    """Fetches `missing_downloads()` entries on a worker thread, one after
    the other. Each file is written to <name>.part and renamed only once
    complete, so an interrupted download never leaves a truncated mp3 that
    the manifest would then pick up. Signals are emitted from the worker
    thread; Qt queues them to the receiver's (GUI) thread."""

    progress = pyqtSignal(int, int, str)   # index (1-based), total, title
    finished = pyqtSignal(list, list)      # downloaded files, [(title, error)]

    def __init__(self, items, parent=None):
        super().__init__(parent)
        self._items = list(items)

    def start(self):
        threading.Thread(target=self._run, name="music-download", daemon=True).start()

    def _run(self):
        done, failed = [], []
        for i, item in enumerate(self._items, 1):
            self.progress.emit(i, len(self._items), item["title"])
            part = item["dest"] + ".part"
            try:
                req = urllib.request.Request(item["url"], headers={"User-Agent": DOWNLOAD_UA})
                with urllib.request.urlopen(req, timeout=DOWNLOAD_TIMEOUT_S) as resp, \
                        open(part, "wb") as fh:
                    while True:
                        chunk = resp.read(1 << 16)
                        if not chunk:
                            break
                        fh.write(chunk)
                os.replace(part, item["dest"])
                done.append(item["file"])
                log.info(f"Menu music: downloaded {item['file']}")
            except Exception as exc:          # network, HTTP, disk — report, keep going
                failed.append((item["title"], str(exc)))
                log.warning(f"Menu music: could not download {item['url']}: {exc}")
                try:
                    os.remove(part)
                except OSError:
                    pass
        self.finished.emit(done, failed)


class TrackMedal(QWidget):
    """Bottom-left "now playing" plate. Deliberately a leaf widget with no
    children and no repaint timer of its own: a QGraphicsOpacityEffect over
    a widget that repaints itself collides with Qt's effect renderer (see
    the same note in ui/intro.py)."""

    MARGIN = 26          # from the bottom-left corner of the anchor (else the window)
    HEIGHT = 58
    IN_MS = 380
    HOLD_MS = 4200
    OUT_MS = 700

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._title = ""
        self._artist = ""
        self._eyebrow_font = tracked_font(FONT_BODY, 9, QFont.DemiBold, track=2.0)
        self._title_font = tracked_font(FONT_DISPLAY, 17, QFont.Bold, track=1.0)
        self._artist_font = tracked_font(FONT_BODY, 10, QFont.DemiBold, track=1.2)

        self._fx = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._fx)
        self._fx.setOpacity(0.0)
        self._group = None
        self._anchor = None
        self.hide()

    def set_anchor(self, widget):
        """Align to `widget`'s left edge instead of the window's: on a wide
        window the app's content is centred and capped in width, and the plate
        belongs to that column, not to the far edge of the screen. It follows
        the anchor whenever the anchor moves or resizes."""
        self._anchor = widget
        widget.installEventFilter(self)
        self.reposition()

    def eventFilter(self, watched, event):
        if watched is self._anchor and event.type() in (QEvent.Resize, QEvent.Move):
            self.reposition()
        return super().eventFilter(watched, event)

    # ── content ──────────────────────────────────────────────────────────
    def show_track(self, title, artist):
        self._title = (title or "").upper()
        self._artist = (artist or "").upper()
        self._resize_to_text()
        self.reposition()
        self.show()
        self.raise_()
        self._play()

    def _resize_to_text(self):
        title_w = QFontMetrics(self._title_font).horizontalAdvance(self._title)
        artist_w = QFontMetrics(self._artist_font).horizontalAdvance(self._artist)
        eyebrow_w = QFontMetrics(self._eyebrow_font).horizontalAdvance("NOW PLAYING")
        width = 30 + max(title_w, artist_w, eyebrow_w) + 26
        self.setFixedSize(max(220, min(width, 520)), self.HEIGHT)

    def reposition(self):
        """Parked against the anchor's (default: the parent's) bottom-left
        corner, above the hint bar.
        Called by the owner on every window resize and screen change — this
        widget floats over the screen stack rather than sitting in any layout.

        The hint bar belongs to whichever screen is showing, so its height is
        looked up rather than assumed; without it the plate sat on top of the
        bar's own "SELECT / EXIT" hints."""
        parent = self.parentWidget()
        if parent is None:
            return
        from ui.broadcast import HintBar
        bars = [b.height() for b in parent.window().findChildren(HintBar) if b.isVisible()]
        left = 0
        if self._anchor is not None:
            left = self._anchor.mapTo(parent, QPoint(0, 0)).x()
        self.move(left + self.MARGIN,
                  parent.height() - self.height() - self.MARGIN - (max(bars) if bars else 0))

    # ── animation ────────────────────────────────────────────────────────
    def _fade(self, start, end, ms, curve=QEasingCurve.InOutQuad):
        anim = QPropertyAnimation(self._fx, b"opacity", self)
        anim.setDuration(ms)
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.setEasingCurve(curve)
        return anim

    def _play(self):
        if self._group is not None:
            self._group.stop()
        seq = QSequentialAnimationGroup(self)
        seq.addAnimation(self._fade(self._fx.opacity(), 1.0, self.IN_MS,
                                    QEasingCurve.OutCubic))
        seq.addPause(self.HOLD_MS)
        seq.addAnimation(self._fade(1.0, 0.0, self.OUT_MS))
        seq.finished.connect(self.hide)
        self._group = seq
        seq.start()

    def dismiss(self):
        """Hide immediately — used when a match takes the screen."""
        if self._group is not None:
            self._group.stop()
            self._group = None
        self._fx.setOpacity(0.0)
        self.hide()

    # ── paint ────────────────────────────────────────────────────────────
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, False)
        rect = self.rect()
        p.fillRect(rect, QColor("#e6000000" if STOCK else BG_RAISED))
        draw_frame(p, rect, BORDER)
        p.fillRect(QRectF(0, 0, 4, self.height()), QColor(ACCENT))

        p.setFont(self._eyebrow_font)
        p.setPen(QColor(ACCENT))
        p.drawText(QRectF(18, 8, self.width() - 26, 13),
                   Qt.AlignLeft | Qt.AlignVCenter, "NOW PLAYING")

        p.setFont(self._title_font)
        p.setPen(QColor(FG_PRIMARY))
        p.drawText(QRectF(17, 20, self.width() - 26, 21),
                   Qt.AlignLeft | Qt.AlignVCenter, self._title)

        if self._artist:
            p.setFont(self._artist_font)
            p.setPen(QColor(FG_SECONDARY))
            p.drawText(QRectF(18, 40, self.width() - 26, 14),
                       Qt.AlignLeft | Qt.AlignVCenter, self._artist)

        # The licences these tracks ship under (CC BY / BY-SA) require
        # attribution wherever they are played — the artist line above is
        # that attribution, hence no option to hide it.
        p.setFont(self._eyebrow_font)
        p.setPen(QColor(FG_MUTED))
        # p.drawText(QRectF(0, 0, self.width() - 10, self.height()),
                #    Qt.AlignRight | Qt.AlignVCenter, "ALT ›")
