"""
main.py — Application entry point
===================================
App shell: ScreenManager owns navigation with a real back-history stack;
DataStore loads teams/players/stadiums/tournaments once, at startup.
"""
import gc
import os
import sys
import traceback
import argparse
import threading
import time
from pathlib import Path

# The project root, so `shared` imports below work however this is launched.
ROOT = Path(__file__).parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# PyOpenGL guesses its backend from env vars (e.g. XDG_SESSION_TYPE); pin it on
# Windows so the released exe is deterministic.
if sys.platform == "win32":
    os.environ.setdefault("PYOPENGL_PLATFORM", "nt")

# Released (windowed) exe has no console: sys.stdout/stderr are None, which
# breaks any code that flushes or writes to them. Send them to a log file
# next to the exe instead (useful for bug reports). The file is only created
# on the first write. The previous run's log is kept as R08Revival.prev.log, so
# the log of a first launch survives the second one.
class _LazyLogFile:
    def __init__(self, path):
        self._path = path
        self._fh = None

    def _open(self):
        if self._fh is None:
            try:
                os.makedirs(os.path.dirname(self._path), exist_ok=True)
                self._fh = open(self._path, "w", encoding="utf-8", buffering=1)
            except OSError:
                self._fh = open(os.devnull, "w")
        return self._fh

    def write(self, text):
        return self._open().write(text) if text else 0

    def flush(self):
        if self._fh is not None:
            self._fh.flush()

    def isatty(self):
        return False


if getattr(sys, "frozen", False) and (sys.stdout is None or sys.stderr is None):
    from shared.app_paths import user_data_directory
    os.makedirs(user_data_directory(), exist_ok=True)
    _log_path = os.path.join(user_data_directory(), "R08Revival.log")
    try:
        os.replace(_log_path, _log_path[:-4] + ".prev.log")   # keep the previous run's log
    except OSError:
        pass
    _log = _LazyLogFile(_log_path)
    sys.stdout = sys.stdout or _log
    sys.stderr = sys.stderr or _log

# Logging goes to stderr (R08Revival.log in the released exe). Set up here with the
# environment's level so import-time messages are not lost; main() applies
# --log-level and the config file's level once those are known.
from shared.log import get_logger, setup_logging

setup_logging()
log = get_logger(__name__)

from PyQt5.QtWidgets import QApplication, QMainWindow, QMessageBox, QWidget, QHBoxLayout, QSizePolicy
from PyQt5.QtCore import Qt, QEvent, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QIcon, QSurfaceFormat

# Scale the WHOLE UI with the display, not just the text. Every size in this UI
# is a pixel count (fixed row/header heights, paddings) while the fonts are in
# points, which grow with the screen's DPI: on a 150 % display a 24 pt title
# needs 65 px inside a header fixed at 76 px that also has to hold an 11 pt
# breadcrumb (30 px), so the bottom of the text was cut off. With this, Qt
# reports 96 dpi and a device pixel ratio instead, so points and pixels keep
# the proportions the layout was designed with at any scaling factor.
# Set at import time: these must be set BEFORE the QApplication is built, and
# main() is not the only entry point that builds one (see devR08/tools).
#: Logical space the screens are laid out for. Below this they start to
#: overlap (the match-setup middle column is the tightest), so the UI scale is
#: reduced rather than letting that happen — see _fit_ui_scale().
DESIGN_SIZE = (1280, 720)


def _fit_ui_scale(design=DESIGN_SIZE):
    """Windows: the UI is laid out in logical pixels — the desktop divided by
    the display's scaling — and a 1080p screen at 150 % leaves only 1280x680 of
    them, less than the screens need. QT_SCALE_FACTOR multiplies the display's
    own scaling, so setting it to the missing fraction buys the layout its
    design space back (slightly smaller text, nothing overlapping).
    Best-effort; never raises."""
    if sys.platform != "win32" or os.environ.get("QT_SCALE_FACTOR"):
        return
    try:
        import ctypes
        import math
        from ctypes import wintypes
        user32 = ctypes.windll.user32

        def metrics():
            rect = wintypes.RECT()
            user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)  # SPI_GETWORKAREA
            return (user32.GetSystemMetrics(0), user32.GetSystemMetrics(1),   # SM_CX/CYSCREEN
                    rect.right - rect.left, rect.bottom - rect.top)

        # Unaware (this runs before Qt touches DPI): Windows hands back the
        # scaled-down numbers. Under a per-monitor-aware thread context: the
        # real ones. The two together give the display's scaling.
        virtual_w, _, _, _ = metrics()
        previous = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))   # PMv2
        try:
            screen_w, screen_h, work_w, work_h = metrics()
        finally:
            if previous:
                user32.SetThreadDpiAwarenessContext(previous)
        display_scale = screen_w / float(virtual_w or screen_w)

        # Biggest UI scale that still leaves the layout its design space.
        fit = min(display_scale, work_w / design[0], work_h / design[1])
        # Then snap DOWN to a scale that divides the screen into whole logical
        # pixels. A fractional one leaves the last fraction of a pixel
        # unpainted, showing a hairline of desktop down the right and bottom
        # edges of a fullscreen window.
        step = screen_w // math.gcd(int(screen_w), int(screen_h))
        if step:
            logical_w = math.ceil(screen_w / fit / step) * step
            if logical_w > 0 and (screen_h * logical_w) % screen_w == 0:
                fit = screen_w / logical_w
        # Never below 1: Qt 5 clips every widget to a corner of itself at a
        # device pixel ratio under 1. Smaller screens (1024x768, 1280x720) get
        # the layout at its minimum size and its scroll bars instead.
        fit = max(fit, 1.0)
        factor = fit / display_scale
        if abs(factor - 1.0) > 0.005:
            os.environ["QT_SCALE_FACTOR"] = f"{factor:.6f}"
            log.info(f"UI scale {fit:.4f}x instead of the display's {display_scale:.2f}x: "
                  f"{int(screen_w)}x{int(screen_h)} screen, {int(work_w)}x{int(work_h)} work "
                  f"area, screens need {design[0]}x{design[1]} logical pixels")
    except Exception as e:
        log.warning(f"could not work out the UI scale: {e}")


_fit_ui_scale()
QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
# Qt 5 rounds the scale factor to a whole number by default, which turns a
# 150 % display into 200 % — everything a third too big, and the window then
# too small to hold it. PassThrough uses the display's real factor.
try:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
except AttributeError:      # Qt < 5.14
    pass

from ui import APP_STYLESHEET, key_focus, motion
from ui.theme import register_fonts
from app import matchday
from app.shell import ScreenManager
from app.state import DataStore, clear_data_caches
from screens.main_menu import MainMenuScreen
from screens.match_setup import MatchSetupContainer
from screens.settings import SettingsScreen
from screens.about import AboutScreen
from screens.game_modes import GameModesScreen
from screens.match_presentation import MatchPresentationScreen, Presentation, SideSpec
from screens.ingame import GameWidget
from screens.post_match import PostMatchScreen
from screens.tools import ToolsScreen
from screens.user_edits import UserEditsScreen
from screens.updates import UpdatesScreen
from ui.update_notice import UpdateNotice
from screens.challenge_editor import ChallengeEditorScreen
from screens.tournament_editor import TournamentEditorScreen
from screens.stadium_editor import StadiumEditorScreen
from screens.referee_editor import RefereeEditorScreen

from screens.squad_editor import SquadEditorScreen
from screens.challenge_mode import ChallengeModeScreen
from screens.challenge_result import ChallengeResultScreen
from screens.tournament import (TournamentDashboardScreen, TournamentHubScreen,
                                TournamentIntroScreen, TournamentWizardScreen)
from screens.team_editor import TeamEditorScreen
from screens.player_editor import PlayerEditorScreen
from screens.game_roster import GameRosterScreen
from shared.config import config
from shared.user_prefs import CAREER_OFFERED, user_prefs
from shared.game_profile import game_profile
from app.display import native_resolution, native_screen_ratio, screen_pixels
from app.gamepad import GamepadNavigator, open_source as open_gamepads, key_target
from ui import skin
from ui.theme import BG_BASE, STOCK
from ui.music import MenuMusic, TrackMedal

# Every screen is designed and hand-tuned around roughly a 16:9 desktop
# width — on an ultrawide/superwide monitor (or "unified fullscreen" on one),
# letting it stretch edge to edge would spread cards and text across empty
# space rather than making anything more readable. Centered and letterboxed
# past this width instead; below it, unaffected (no screen's content
# actually reaches it in normal windowed use).
MAX_CONTENT_WIDTH = 1920


# The screens built on the DataStore: rebuilt from fresh data after a data
# update (MainWindow.reload_data). The others hold no mod data.
DATA_SCREENS = ("match_setup", "presentation", "tools", "user_edits", "team_editor",
                "player_editor", "challenge_editor", "tournament_editor", "stadium_editor", "referee_editor",
                "challenge_mode", "game_roster", "tournament_hub", "tournament_wizard",
                "tournament_intro", "tournament")


class MainWindow(QMainWindow):
    """Top-level window. Owns the ScreenManager and all navigation. Screens
    receive callbacks — they never import MainWindow directly."""

    fullscreen: bool = False

    #: The screens are all built and the data loaded (see _boot_steps).
    booted = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Rugby 08 Revival")
        from shared.app_paths import assets_directory
        self.setWindowIcon(QIcon(os.path.join(assets_directory(), "app_icon.png")))
        self.setMinimumSize(1000, 640)

        self.screens = ScreenManager()
        self.screens.setMaximumWidth(MAX_CONTENT_WIDTH)
        self.screens.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        if STOCK:
            letterbox = self._backdrop = skin.Backdrop()
        else:
            letterbox = QWidget()
            letterbox.setAttribute(Qt.WA_StyledBackground, True)
            letterbox.setStyleSheet(f"background: {BG_BASE};")
        lb = QHBoxLayout(letterbox)
        lb.setContentsMargins(0, 0, 0, 0)
        # Stretch factor deliberately huge: addStretch()'s spacers carry an
        # explicit factor of 1, which suppresses Qt's usual auto-boost for
        # Expanding widgets sitting next to zero-stretch items -- without an
        # explicit factor here `screens` would just sit at its sizeHint and
        # the spacers would eat all the extra width. A big factor makes it
        # claim space first, capped by setMaximumWidth above; only the
        # overflow past that cap goes to the two side spacers.
        lb.addStretch(1)
        lb.addWidget(self.screens, 1000)
        lb.addStretch(1)
        self.setCentralWidget(letterbox)
        self._intro = None
        self.track_medal = None
        self.music = None
        if STOCK:
            skin.dress(self, self.screens, self._backdrop)
        self._menus_ready = False
        self._intro_done = False
        self._boot_done = False
        self.tournament = None
        self._tournament_fixture = None
        self._tournament_force = None
        # Career mode: the open career (None outside the mode) and, while one
        # of its matches runs in the game, (tournament, fixture)
        self.career = None
        self._career_match = None
        # The window and the intro splash come up at once; the data and the
        # screens are built behind it, one step per event-loop turn so the
        # splash keeps animating (see _boot_steps).
        self.apply_windowed_mode(user_prefs.game_windowed)
        self._show_intro()
        # The data files are parsed on a worker thread from the very start;
        # the GUI steps below pick the result up (see _boot_steps).
        self._raw_data = None
        self._data_thread = threading.Thread(target=self._read_data, name="data-load", daemon=True)
        self._data_thread.start()
        self._step_ms = 150      # how long a step is expected to block (grows with the slowest seen)
        self._boot = self._boot_steps()
        QTimer.singleShot(30, self._boot_next)

    # ── start-up: build everything behind the splash ───────────────────────
    def _read_data(self):
        try:
            self._raw_data = DataStore.read_files()
        except BaseException as e:      # re-raised on the GUI thread
            self._raw_data = e

    def _boot_steps(self):
        """Generator: each `yield` hands control back to the event loop; a
        `yield <ms>` also waits that long first."""
        # First GL context + shader compile now, while only the splash is up,
        # rather than when the match-setup 3D previews first appear.
        self._warm_up_gl()
        yield
        while self._data_thread.is_alive():
            yield 15
        if isinstance(self._raw_data, BaseException):
            raise self._raw_data
        self.data = DataStore(self._raw_data)
        self._raw_data = None
        yield
        self._build_music()
        yield
        yield from self._build_screens()
        self.show_main()
        # Park the menu tiles before the splash lifts, so the reveal never
        # flashes a fully-drawn menu for a frame first.
        for tile in self.screen_main._tiles:
            tile.set_entrance(0.0)
        self._connect_navigation()

    def _boot_next(self):
        # Steps freeze the GUI thread for as long as they run: hold them back
        # while the splash is moving, and let them go in its still moments.
        if self._intro is not None and not self._intro.quiet_for(self._step_ms):
            QTimer.singleShot(20, self._boot_next)
            return
        started = time.perf_counter()
        try:
            delay = next(self._boot)
        except StopIteration:
            # Everything built so far (the data above all) lives as long as
            # the app: out of the collector's sight, a full collection no
            # longer walks it — one took ~70 ms, a visible hitch in any
            # animation it landed in.
            gc.collect()
            gc.freeze()
            self._boot_done = True
            self.booted.emit()
            self._open_when_ready()
            return
        # What the slowest step so far needed, with some margin.
        self._step_ms = min(300, max(self._step_ms, 1.2 * 1000 * (time.perf_counter() - started)))
        QTimer.singleShot(delay or 0, self._boot_next)

    def _open_when_ready(self):
        """The menus open once the splash has lifted AND the build is over."""
        if not (self._intro_done and self._boot_done) or self._menus_ready:
            return
        if not game_profile.has_resolution():
            self._pick_resolution()
        if not user_prefs.screen_ratio_set:
            self._pick_screen_ratio()
        self._open_menus()

    # ── menu music ─────────────────────────────────────────────────────────
    def _build_music(self):
        """Rock playlist under the menus, silenced for the duration of a
        match. See ui/music.py; the tracks and their CC attribution live in
        assets/audio/menu/."""
        self.music = MenuMusic(self)
        self.track_medal = TrackMedal(self.centralWidget())
        self.track_medal.set_anchor(self.screens)     # the content column, not the screen edge
        self.music.track_started.connect(self.track_medal.show_track)
        # "UPDATE AVAILABLE" on the main menu, from the startup check
        self.update_notice = UpdateNotice(self.centralWidget())
        self.update_notice.set_anchor(self.screens)
        self.update_notice.clicked.connect(self.show_updates)
        # Nothing plays until the intro splash lifts — the intro is its own
        # quiet piece, and the first track landing with the menu is the
        # point at which the medal is actually visible.
        self._alt_held = False   # see eventFilter: Alt-alone vs Alt+key

    def _connect_navigation(self):
        """Once every screen exists (these handlers look at screen_ingame)."""
        # Screen changes drive the music rather than each navigation method
        # doing it by hand: every route into and out of the match screen —
        # kick off, back, rematch, post-match — then behaves the same.
        self.screens.currentChanged.connect(self._on_screen_changed)
        # Alt is a modifier, so it never reaches a focused widget's
        # keyPressEvent as a plain key on its own; an application-wide
        # filter is the only place it can be caught reliably.
        QApplication.instance().installEventFilter(self)

    def _on_screen_changed(self, _index):
        # Screens differ in whether they carry a hint bar, and the medal parks
        # above it — so it has to be placed again on every change, not only on
        # resize.
        self.track_medal.reposition()
        self._show_update_notice()
        if self.screens.currentWidget() is self.screen_ingame:
            self.track_medal.dismiss()
        else:
            self.music.release()
            if self._menus_ready:
                self.music.start()

    def eventFilter(self, obj, event):
        """Alt (pressed and released on its own) skips to the next track.
        Watched on press AND release so an Alt+something shortcut is not
        mistaken for a skip when the modifier is let go; nothing is ever
        swallowed (always returns to the base filter), so Alt keeps working
        as a modifier everywhere else."""
        key_focus.note(event)
        etype = event.type()
        if etype == QEvent.KeyPress:
            if event.key() == Qt.Key_Alt:
                if not event.isAutoRepeat():
                    self._alt_held = True
            elif self._alt_held:
                self._alt_held = False
        elif etype == QEvent.KeyRelease and event.key() == Qt.Key_Alt:
            skip = self._alt_held and not event.isAutoRepeat()
            self._alt_held = False
            if skip and self.screens.currentWidget() is not self.screen_ingame:
                self.music.skip()
        return super().eventFilter(obj, event)

    def _show_intro(self):
        # Parented to the central widget, not self: QMainWindow's own
        # internal layout manages/stacks its central widget specially, and
        # a raw child of the QMainWindow itself gets silently re-stacked
        # behind it (raise_() doesn't stick) — a plain QWidget's child has
        # no such interference.
        from ui.intro import IntroSplash
        host = self.centralWidget()
        self._intro = IntroSplash(host)
        self._intro.setGeometry(host.rect())
        self._intro.finished.connect(self._on_intro_finished)
        # Never lift the splash on a half-built app (it can end early: ESC).
        self._intro.ready = lambda: self._boot_done
        self._intro.show()
        self._intro.raise_()

    @staticmethod
    def _warm_up_gl():
        from ui.player_view import warm_up_gl
        if warm_up_gl() is False and os.environ.get("R08_GL_FALLBACK_TRIED") != "1":
            # No usable OpenGL 3.3 core context (see warm_up_gl()'s docstring —
            # typically a VM/RDP session with no GPU passthrough). Retry the
            # whole process once with Qt's bundled software rasterizer, which
            # does support it, just on the CPU. QT_OPENGL must be set before
            # QApplication exists, so this has to be a fresh process, not a
            # live switch; the env var guards against retrying forever if the
            # software renderer turns out to be unusable too (e.g. missing
            # from a stripped install) — that second run just shows the "3D
            # preview unavailable" placeholder instead of retrying again.
            log.warning("Retrying once with the software OpenGL renderer (QT_OPENGL=software)")
            os.environ["QT_OPENGL"] = "software"
            os.environ["R08_GL_FALLBACK_TRIED"] = "1"
            # Frozen: the exe is the program. From source: keep the script
            # (sys.argv[0], main.py) or python would start with none.
            args = sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv
            os.execv(sys.executable, [sys.executable] + args)

    def _on_intro_finished(self):
        self._intro = None
        self._intro_done = True
        self._open_when_ready()

    def _pick_resolution(self):
        """First launch only: silently choose this screen's resolution (or the
        closest offered one). The user can change it later in Settings."""
        w, h = native_resolution()
        game_profile.set_resolution(w, h)
        game_profile.save()
        log.info(f"first launch: game resolution set to {w}x{h}")

    def _pick_screen_ratio(self):
        """First launch only (no ratio in user_prefs.ini or config.ini): match
        the picture to this screen's shape, the closest Screen Ratio preset.
        The user can change it later in Settings."""
        label = native_screen_ratio()
        user_prefs.set_screen_ratio(label)
        log.info(f"first launch: screen ratio set to {label} (screen %dx%d)" % screen_pixels())

    def _open_menus(self):
        # Idle-time preparation of the match-setup 3D previews (see
        # MatchSetupScreen.prewarm) — after the splash, before anyone gets there.
        # Both wait for the menu's entrance (and any other motion) to end:
        # each blocks the GUI thread for a while.
        # Looked up when they run: a data update may have rebuilt the screens.
        motion.when_idle(lambda: self.screen_match_setup.prewarm(), delay=1200)
        # Same for the player editor's list (thousands of players).
        motion.when_idle(lambda: self.screen_player_editor.prewarm(), delay=1500)
        self._menus_ready = True
        self._start_gamepads()
        self.screen_main.play_entrance()
        self.music.start()
        QTimer.singleShot(900, self._offer_music_download)
        QTimer.singleShot(700, self._report_edits_after_update)
        QTimer.singleShot(2500, self._startup_update_check)

    # ── online updates (app/updater) ───────────────────────────────────────
    def _startup_update_check(self):
        """Once a day (Settings > Check For Updates), in the background: a
        new version or new data shows the notice on the main menu, and
        Tools > Updates opens on what was found."""
        from app.updater import schedule
        from shared.version import APP_VERSION, DATA_SCHEMA
        from ui.background import Job
        updates = self.screen_updates.updates
        if not user_prefs.check_updates or not schedule.due(updates.journal_dir):
            return
        mod_data = updates.roots["mod_data"]

        def done(result):
            self.screen_updates.set_result(result)
            if result.anything:
                log.info("Update available: %s", result.version)
                self.update_notice.set_result(result)
                self._show_update_notice()
        self._update_job = Job(lambda _r, _c: schedule.check_all(updates.journal_dir, mod_data,
                                                                 APP_VERSION, DATA_SCHEMA),
                               self, "update-check")
        self._update_job.done.connect(done)
        self._update_job.failed.connect(lambda err: log.info("Update check failed: %s", err))
        self._update_job.start()

    def _show_update_notice(self):
        on_menu = self.screens.currentWidget() is self.screen_main and self.update_notice.has_news
        self.update_notice.setVisible(on_menu)
        if on_menu:
            self.update_notice.reposition()
            self.update_notice.raise_()

    # ── gamepads (app/gamepad.py) ─────────────────────────────────────────
    def _start_gamepads(self):
        source = open_gamepads()
        if source is not None:
            self._gamepads = GamepadNavigator(source, fallback=self.screens.currentWidget,
                                              enabled=self._gamepads_drive_menus, parent=self)
            from ui.pad_keyboard import PadKeyboard
            self._gamepads.keyboard = PadKeyboard(self)

    def _gamepads_drive_menus(self):
        """Not during a match (the game reads the pads itself), nor while
        another application is in front."""
        return (QApplication.activeWindow() is not None
                and self.screens.currentWidget() is not self.screen_ingame)

    def keyPressEvent(self, event):
        # Nothing in the screen focused (one that never took the focus, or
        # the window itself has it): the keys still reach the current screen.
        screen = self.screens.currentWidget()
        if (self._menus_ready and screen is not None and screen is not self.screen_ingame
                and key_target() in (None, self, self.centralWidget())
                and not getattr(self, "_forwarding_key", False)):
            self._forwarding_key = True        # an ignored key bubbles back up here
            try:
                QApplication.sendEvent(screen, event)
            finally:
                self._forwarding_key = False
            return
        super().keyPressEvent(event)

    # ── the user's edits after a data update (app/user_edits.py) ──────────
    def _report_edits_after_update(self):
        """A new data release changed records the user had edited: written to the log only (no popup at
        start); conflicts stay listed in Tools › My edits, and the user's version is used until settled."""
        edits = self.data.edits
        merged = sum(1 for n in edits.notes if n[0] == "merged")
        integrated = sum(1 for n in edits.notes if n[0] == "integrated")
        conflicts = len(edits.conflicts)
        if merged or integrated or conflicts:
            log.info(f"user edits after data update: {integrated} now part of the data pack, {merged} merged "
                     f"with the release's changes, {conflicts} conflict(s) to settle in Tools > My edits")

    # ── missing menu music (dev runs only) ─────────────────────────────────
    def _offer_music_download(self):
        """The mp3s are gitignored: a fresh checkout run from python has no
        menu music. Offer once per launch to fetch the missing tracks from
        their CC sources (tracks.json download_url). Never in the released
        exe, which ships the tracks itself."""
        from shared.app_paths import FROZEN
        from ui.music import missing_downloads
        if FROZEN or getattr(self, "_music_downloader", None) is not None:
            return
        missing = missing_downloads()
        if not missing:
            return
        from ui.editor_kit import ConfirmDialog
        total_mb = sum(m["size"] for m in missing) / 1e6
        count = (f"{len(missing)} menu music tracks are" if len(missing) > 1
                 else f"The menu track \"{missing[0]['title']}\" is")
        size = f" (about {total_mb:.0f} MB)" if total_mb >= 1 else ""
        text = (f"{count} not installed. Download {'them' if len(missing) > 1 else 'it'} "
                f"now{size}? Creative Commons tracks from the artists' pages "
                f"(see assets/audio/menu/CREDITS.md).")

        def choice(role):
            if role == "ok":
                self._download_music(missing)
        ConfirmDialog(self.centralWidget(), "Menu music missing", text,
                      [("NOT NOW", "neutral", "cancel"), ("DOWNLOAD", "primary", "ok")], choice)

    def _download_music(self, missing):
        from ui.music import MusicDownloader
        self._music_downloader = MusicDownloader(missing, self)
        self._music_downloader.progress.connect(
            lambda i, n, title: log.info(f"Menu music: downloading {i}/{n} {title}"))
        self._music_downloader.finished.connect(self._on_music_downloaded)
        self._music_downloader.start()

    def _on_music_downloaded(self, done, failed):
        if done:
            self.music.reload()
            if self._menus_ready and self.screens.currentWidget() is not self.screen_ingame:
                self.music.start()
        if failed:
            from ui.editor_kit import ConfirmDialog
            titles = ", ".join(title for title, _err in failed)
            ConfirmDialog(self.centralWidget(), "Music download failed",
                          f"Couldn't download: {titles} (see the log). The menus will "
                          f"play what is installed.",
                          [("OK", "primary", "ok")], lambda _role: None, cancel_role="ok")

    def changeEvent(self, event):
        """Re-assert the fullscreen geometry when the window is activated again
        (e.g. coming back from the match): Qt can put its stale frame margins
        back at any re-show, leaving a strip of desktop around the window."""
        super().changeEvent(event)
        if (event.type() in (QEvent.ActivationChange, QEvent.WindowStateChange)
                and getattr(self, "fullscreen", False) and self.isVisible()):
            app = QApplication.instance()
            screen = app.screenAt(self.frameGeometry().center()) or app.primaryScreen()
            QTimer.singleShot(0, lambda s=screen: self._force_native_fullscreen(s))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._intro is not None:
            self._intro.setGeometry(self.centralWidget().rect())
        if self.track_medal is not None:
            self.track_medal.reposition()
            self.update_notice.reposition()

    def closeEvent(self, event):
        # screen_ingame.closeEvent never fires on its own here: it's a
        # child widget inside the screen stack, not a top-level window, and
        # Qt only delivers closeEvent to the widget that was actually
        # closed. Without this, quitting the app while a match is loading
        # or in progress left Rugby08.exe running as an orphan process —
        # the same cleanup on_hide() gives every other way to navigate away
        # from that screen, just reached from window-close instead of
        # screen navigation.
        if hasattr(self, "screen_ingame"):
            self.screen_ingame.on_hide()
        super().closeEvent(event)

    def apply_windowed_mode(self, windowed: bool):
        """Live: the normal resizable window, or unified fullscreen (this
        app fullscreen, the embedded game filling it) — see
        shared.user_prefs.UserPrefs.game_windowed. Called once at startup
        and again immediately by Settings when the toggle changes; no app
        restart needed. The embedded game's own windowed/fullscreen split
        (d3d8 proxy Mode=) is a separate concern, only settled at the next
        match launch — see backend.mod_utils.configure_d3d8_proxy."""
        self.fullscreen = not windowed
        # NO setWindowFlag(FramelessWindowHint) here. Changing a window flag on
        # a live window makes Qt destroy and recreate the native window, and the
        # recreated one came back never repainted (the app showed an empty
        # window with only the odd child redrawing itself) and 10 px short of
        # the screen. showFullScreen() drops the decorations by itself.
        app = QApplication.instance()
        if self.fullscreen:
            # Pick the screen the window is on, not always the primary one.
            screen = app.screenAt(self.frameGeometry().center()) or app.primaryScreen()
            self.setGeometry(screen.geometry())
            self.showFullScreen()
            # Safety net: Qt can apply frame margins of its own to the native
            # window, leaving a strip of desktop around it. No-op when the
            # window already covers the screen exactly.
            for delay_ms in (0, 150, 600):
                QTimer.singleShot(delay_ms, lambda s=screen: self._force_native_fullscreen(s))
        else:
            # showNormal() FIRST: resizing/moving while the window is still
            # fullscreen makes Qt keep the fullscreen (caption-less) native
            # style, so the window came back without a title bar.
            self.showNormal()
            screen = app.primaryScreen().availableGeometry()
            # Never open bigger than the desktop can show: 1440x900 is the
            # intended size, but on a smaller (or scaled) display the work
            # area itself is smaller, and the screens need DESIGN_SIZE.
            self.resize(min(1440, screen.width()), min(900, screen.height()))
            # The title bar and borders sit OUTSIDE that size, so a window
            # sized to the work area hangs off it — and with the frame off the
            # top edge the title bar is not there to grab.
            frame = self.frameGeometry()
            self.resize(min(self.width(), screen.width() - (frame.width() - self.width())),
                        min(self.height(), screen.height() - (frame.height() - self.height())))
            frame = self.frameGeometry()
            frame.moveCenter(screen.center())
            frame.moveLeft(max(screen.left(), frame.left()))
            frame.moveTop(max(screen.top(), frame.top()))
            self.move(frame.topLeft())
        self.show()
        self.raise_()
        self.activateWindow()

    def _force_native_fullscreen(self, screen=None):
        """Windows only: put the native window exactly on its monitor.

        The monitor rectangle is read natively, in physical pixels: Qt's own
        geometry is in logical ones once high-DPI scaling is on, and feeding
        those to SetWindowPos resized the window to a fraction of the screen
        while it was in the fullscreen (caption-less) state — which is how the
        window ended up borderless and unmovable. Best-effort, never raises."""
        if sys.platform != "win32" or not self.fullscreen:
            return
        try:
            import win32api
            import win32con
            import win32gui
            hwnd = int(self.winId())
            monitor = win32api.MonitorFromWindow(hwnd, win32con.MONITOR_DEFAULTTONEAREST)
            left, top, right, bottom = win32api.GetMonitorInfo(monitor)["Monitor"]
            if win32gui.GetWindowRect(hwnd) == (left, top, right, bottom):
                return
            win32gui.SetWindowPos(hwnd, win32con.HWND_TOP, left, top,
                                  right - left, bottom - top,
                                  win32con.SWP_NOZORDER | win32con.SWP_FRAMECHANGED)
        except Exception as e:
            log.warning(f"could not force fullscreen geometry: {e}")

    # ── Screen construction ────────────────────────────────────────────────
    def _build_screens(self):
        """Generator, like _boot_steps: yields between the heavier screens."""
        self.screen_main = MainMenuScreen(self)
        self.screen_settings = SettingsScreen(self.show_main, on_windowed_mode_changed=self.apply_windowed_mode,
                                              music=self.music, on_data_changed=self.reload_data)
        yield
        self.screen_about = AboutScreen(self.show_main)
        self.screen_game_modes = GameModesScreen(self.show_main, self.show_challenge_mode,
                                                 self.show_tournament_hub,
                                                 self.show_career_hub if CAREER_OFFERED else None)
        self.screen_ingame = GameWidget(self.show_main, self.show_match_setup,
                                         result_callback=self.show_post_match,
                                         on_loading_end=self.music.stop_loading)
        self.screen_post_match = PostMatchScreen(on_main_menu=self.show_main)
        self.screen_challenge_result = ChallengeResultScreen(
            on_retry=self.rematch,
            on_challenges=self.show_challenge_mode_from_result,
        )
        # on_quit: the program update's installer takes over (it reopens the mod)
        self.screen_updates = UpdatesScreen(self._editor_back, on_quit=self.close,
                                            on_data_changed=self.reload_data)
        yield
        yield from self._build_data_screens()

        for screen in (
            self.screen_main,
            self.screen_match_setup,
            self.screen_settings,
            self.screen_about,
            self.screen_game_modes,
            self.screen_presentation,
            self.screen_ingame,
            self.screen_post_match,
            self.screen_challenge_result,
            self.screen_tools,
            self.screen_user_edits,
            self.screen_updates,
            self.screen_team_editor,
            self.screen_player_editor,
            self.screen_game_roster,
            self.screen_challenge_editor,
            self.screen_tournament_editor,
            self.screen_stadium_editor,
            self.screen_referee_editor,
            self.screen_challenge_mode,
            self.screen_tournament_hub,
            self.screen_tournament_wizard,
            self.screen_tournament,
            self.screen_tournament_intro,
        ):
            self.screens.addWidget(screen)
            yield

    def _editor_back(self):
        self.screens.go_back(default=self.screen_tools)

    def _build_data_screens(self):
        """The screens built on the DataStore (DATA_SCREENS): at start-up, and
        again from the fresh data after a data update (reload_data)."""
        editor_back = self._editor_back
        self.screen_match_setup = MatchSetupContainer(
            self.data, self.show_main, self.begin_match_launch, self.reveal_match)
        yield
        self.screen_presentation = MatchPresentationScreen(self.data, self.begin_match_launch, self.reveal_match)
        self.screen_tools = ToolsScreen(
            self.data, self.show_main, self.show_team_editor, self.show_player_editor,
            on_import=self.show_game_roster, on_challenge_editor=self.show_challenge_editor,
            on_edits=self.show_user_edits, on_updates=self.show_updates,
            on_tournament_editor=self.show_tournament_editor,
            on_stadium_editor=self.show_stadium_editor,
            on_referee_editor=self.show_referee_editor)
        self.screen_user_edits = UserEditsScreen(self.data, editor_back,
                                                 open_team=self.open_team,
                                                 open_player=self.open_player)
        yield
        self.screen_team_editor = TeamEditorScreen(self.data, editor_back,
                                                   open_player=self.open_player)
        self.screen_player_editor = PlayerEditorScreen(self.data, editor_back,
                                                       open_team=self.open_team)
        yield
        self.screen_challenge_editor = ChallengeEditorScreen(
            self.data, editor_back, on_edit_squad=self.edit_challenge_squad)
        self.screen_tournament_editor = TournamentEditorScreen(
            self.data, editor_back, on_play=self.play_custom_tournament)
        self.screen_stadium_editor = StadiumEditorScreen(self.data, editor_back)
        self.screen_referee_editor = RefereeEditorScreen(self.data, editor_back)
        yield
        self.screen_challenge_mode = ChallengeModeScreen(
            self.data, lambda: self.screens.go_back(default=self.screen_game_modes),
            on_play=self.start_challenge, on_present=self.show_challenge_presentation)
        self.screen_game_roster = GameRosterScreen(self.data, editor_back)
        # Tournament mode. The session being played is self.tournament (None
        # outside the mode); self._tournament_fixture is set only while one of
        # its matches is running in the game (both start as None, in __init__).
        yield
        self.screen_tournament_hub = TournamentHubScreen(
            self.data, self.show_main_game_modes, on_new=self.show_tournament_wizard,
            on_open=self.open_tournament,
            on_create=self.show_tournament_editor)
        self.screen_tournament_wizard = TournamentWizardScreen(
            self.data, lambda: self.screens.go_back(default=self.screen_tournament_hub),
            on_created=self.begin_tournament)
        self.screen_tournament_intro = TournamentIntroScreen(self.data, self._open_intro_session)
        self.screen_tournament = TournamentDashboardScreen(
            self.data, self.leave_tournament, on_play=self.play_tournament_match)
        # Career mode's screens are built the first time it is opened
        # (_career_screens), not at start-up
        self._drop_career_screens()

    # ── data update installed: reload without a restart ────────────────────
    def reload_data(self, on_done=None):
        """Read the mod data again and rebuild every screen built on it, in
        place — after a data update was installed (or undone), so it is used
        right away instead of after a restart. The reading (and the rebuild of
        the user's-files mirror, see config.refresh_mod_data) runs on a worker
        thread; the screens are rebuilt on the GUI thread, a few per event
        loop turn. `on_done(error)` gets None on success, else the message."""
        from ui.background import Job
        if getattr(self, "_reload_job", None) is not None:
            # a setting changed again while reading: read once more after
            self._reload_again = True
            return
        self._reload_again = False

        def again():
            if getattr(self, "_reload_again", False):
                self.reload_data()

        def work(_report, _cancelled):
            config.refresh_mod_data()
            return DataStore.read_files()

        def done(raw):
            self._reload_job = None
            try:
                old = {name: getattr(self, "screen_" + name) for name in DATA_SCREENS}
                gc.unfreeze()           # what the old screens and data held can go
                self.data = DataStore(raw)
                clear_data_caches()
                steps = self._build_data_screens()
            except Exception as e:
                log.exception("reloading the mod data failed")
                on_done and on_done(str(e) or type(e).__name__)
                return

            def step():
                try:
                    next(steps)
                    QTimer.singleShot(0, step)
                    return
                except StopIteration:
                    pass
                except Exception as e:
                    log.exception("rebuilding the screens failed")
                    on_done and on_done(str(e) or type(e).__name__)
                    return
                for name, before in old.items():
                    self.screens.replace_screen(before, getattr(self, "screen_" + name))
                    before.deleteLater()
                motion.when_idle(lambda: self.screen_match_setup.prewarm(), delay=1200)
                motion.when_idle(lambda: self.screen_player_editor.prewarm(), delay=1500)
                log.info(f"mod data reloaded (data {config.data_version})")

                def settle():
                    gc.collect()
                    gc.freeze()
                QTimer.singleShot(2000, settle)
                on_done and on_done(None)
                again()
            step()

        def failed(err):
            self._reload_job = None
            log.warning(f"reloading the mod data failed: {err}")
            on_done and on_done(str(err) or "cancelled")
            again()

        self._reload_job = Job(work, self, "data-reload")
        self._reload_job.done.connect(done)
        self._reload_job.failed.connect(failed)
        self._reload_job.start()

    # ── Navigation ─────────────────────────────────────────────────────────
    def show_main(self):
        if self.career and self._career_match:
            # Left the game screen mid career match: forfeited
            self._record_career_result(getattr(self, "_last_match_data", None), None)
            self.show_career("")
            return
        if self.tournament and self._tournament_fixture:
            # Left the game screen mid tournament match (no result came
            # back): the match is forfeited.
            self._record_tournament_result(getattr(self, "_last_match_data", None), None)
            self.show_tournament("")
            return
        self.screens.show_screen(self.screen_main, push_history=False)
        self.screens.reset_history()

    def show_match_setup(self, new=False):
        """`new`: opened from the main menu, a fresh random pair (see
        MatchSetupScreen.new_match); a return from the game keeps the teams."""
        if new:
            self.screen_match_setup.new_match()
        self.screens.show_screen(self.screen_match_setup)

    def show_game_modes(self):
        self.screens.show_screen(self.screen_game_modes)

    def show_main_game_modes(self):
        """Main menu -> game modes as the history, e.g. leaving the
        tournament hub (which resets history on the way in)."""
        self.screens.show_screen(self.screen_main, push_history=False)
        self.screens.reset_history()
        self.show_game_modes()

    def show_tools(self):
        self.screens.show_screen(self.screen_tools)

    def show_team_editor(self):
        self.screens.show_screen(self.screen_team_editor)

    def show_user_edits(self):
        self.screens.show_screen(self.screen_user_edits)

    def show_updates(self):
        self.screens.show_screen(self.screen_updates)

    def show_player_editor(self):
        self.screens.show_screen(self.screen_player_editor)

    def show_challenge_editor(self):
        self.screens.show_screen(self.screen_challenge_editor)

    def edit_challenge_squad(self, side, team_name, players, lineup, on_confirm):
        """Challenge editor -> squad editor; confirm or discard returns to it."""
        def close():
            self.screens.go_back(default=self.screen_challenge_editor)
            QTimer.singleShot(0, lambda: (self.screens.removeWidget(widget), widget.deleteLater()))

        def confirm(result):
            on_confirm(result)
            close()
        widget = SquadEditorScreen(side, team_name, players, lineup,
                                   on_confirm=confirm, on_discard=close, size=matchday.largest())
        self.screens.show_screen(widget)

    def show_challenge_mode(self):
        self.screens.show_screen(self.screen_challenge_mode)

    def show_challenge_mode_from_result(self):
        """Challenge result -> list without keeping the result in Back history."""
        self.screens.show_screen(self.screen_challenge_mode, push_history=False)
        self.screens.reset_history()

    def show_challenge_presentation(self, presentation):
        """Challenge mode -> the pre-match presentation; BACK returns to the list."""
        if presentation.on_back is None:
            presentation.on_back = lambda: self.screens.go_back(default=self.screen_challenge_mode)
        self.screen_presentation.present(presentation)
        self.screens.show_screen(self.screen_presentation)

    def start_challenge(self, match_data):
        """Challenge mode -> kick off; a rematch replays the same challenge."""
        self.start_match(match_data)

    # ── Tournament mode ────────────────────────────────────────────────────
    def show_tournament_hub(self):
        self.tournament = None
        self.screens.show_screen(self.screen_tournament_hub, push_history=False)
        self.screens.reset_history()

    def show_tournament_wizard(self):
        self.screens.show_screen(self.screen_tournament_wizard)

    def show_tournament_editor(self):
        self.screens.show_screen(self.screen_tournament_editor)

    def show_stadium_editor(self):
        self.screens.show_screen(self.screen_stadium_editor)

    def show_referee_editor(self):
        self.screens.show_screen(self.screen_referee_editor)

    def play_custom_tournament(self, template_id):
        """The tournament editor's PLAY IT: New tournament, on that one."""
        self.screen_tournament_wizard.open_on(template_id)
        self.screens.show_screen(self.screen_tournament_wizard)

    def open_tournament(self, session, message=""):
        """Hub (load) or wizard (new) -> the dashboard; BACK from there goes
        to the hub, not through the wizard again."""
        self.tournament = session
        self.screen_tournament.set_session(session, message)
        self.screens.show_screen(self.screen_tournament, push_history=False)
        self.screens.reset_history()

    def begin_tournament(self, session):
        """Wizard -> a short intro on the competition -> the dashboard."""
        self._intro_session = session
        self.screen_tournament_intro.set_session(session)
        self.screens.show_screen(self.screen_tournament_intro, push_history=False)
        self.screens.reset_history()

    def _open_intro_session(self):
        self.open_tournament(self._intro_session)

    def leave_tournament(self):
        """Dashboard -> main menu (the tournament is saved at every step)."""
        self.tournament = None
        self.show_main()

    def show_tournament(self, message=None):
        if message is not None:
            self.screen_tournament.set_message(message)
        self.screens.show_screen(self.screen_tournament, push_history=False)
        self.screens.reset_history()

    def play_tournament_match(self, session, fixture, start=None, force=None):
        """Dashboard PLAY -> the pre-match presentation (kits) -> kick off.
        BACK from the presentation drops the pre-match snapshot again.
        `start` = (minute, home points, away points): expert mode's MORE >
        Play from a given minute (the stock mid-match restart).
        `force` = (winner team id, forfeit): expert mode's MORE > Play but
        force the result (session.finish_forced), recorded whatever happens."""
        from app.match_data_builder import build_match_data
        from app.tournament import bridge, calendar, report, weather
        from screens.tournament.common import competition_emblem
        cfg, repairs = session.begin_game(fixture)
        if start:
            from app.challenges import mid_match_start
            mid_match_start(cfg, *start)
        if repairs:
            log.info("Tournament: selection repaired before kick-off: %s", repairs)

        def kits(slot):
            return list(slot.kits(self.data))

        def side(slot):
            return SideSpec(slot.team_id, slot.season, slot.kit_key(self.data),
                            variant=slot.variant, kit_variant=slot.kit_variant)

        def set_kit(name, key):
            slot = cfg.home if name == "home" else cfg.away
            keys = kits(slot)
            if key in keys:
                slot.kit_index = keys.index(key)

        def kickoff():
            if user_prefs.coin_toss:
                # The toss decides kick-off and ends (Settings > Coin Toss
                # Before Match); BACK during it just stays on this screen.
                from ui.coin_toss import toss_for_match
                toss_for_match(self.screen_presentation, self.data, cfg, launch)
            else:
                launch(cfg)

        def launch(cfg):
            match_data = build_match_data(self.data, cfg)
            if not match_data:
                session.abandon_game()
                self.show_tournament("Couldn't set up this match.")
                return
            self._tournament_fixture = fixture
            self._tournament_force = force
            self.start_match(match_data)

        def back():
            session.abandon_game()
            self.show_tournament()

        def edit_squad(name):
            """EDIT SQUAD: the quick match squad editor on the tournament's
            squad, for this match only — the default lineup (the dashboard's
            Squad tab) is left as it is."""
            slot = cfg.home if name == "home" else cfg.away
            tid = slot.team_id
            players, lineup, to_pid = bridge.editable_squad(session.t, fixture, tid)

            def close():
                self.screens.go_back(default=self.screen_presentation)
                QTimer.singleShot(0, lambda: (self.screens.removeWidget(widget), widget.deleteLater()))

            def confirm(result):
                pids = [to_pid[int(src)] for src in result.get("players_id", []) if int(src) in to_pid]
                roles = {k: to_pid[int(v)] for k, v in (result.get("roles") or {}).items()
                         if v is not None and int(v) in to_pid}
                session.set_match_selection(tid, pids, roles=roles,
                                            set_plays=dict(result.get("set_plays") or {}))
                slot.lineup, slot.players = bridge.side_lineup(session.t, fixture, tid)
                close()
            widget = SquadEditorScreen(name, session.t.team_name(tid), players, lineup,
                                       on_confirm=confirm, on_discard=close,
                                       size=matchday.tournament_size(session.t))
            self.screens.show_screen(widget)

        t = session.t
        # the sides you manage: the only ones a controller may join
        managed = {name for name, tid in (("home", fixture.home), ("away", fixture.away))
                   if t.teams[tid].human}
        venue = report.venue_name(self.data, fixture) or (cfg.stadium or {}).get("data", {}).get("name", "")
        stage = fixture.label or fixture.round_name
        self.screen_presentation.present(Presentation(
            title=t.name, eyebrow=stage or t.template.get("name", "tournament"),
            title_icon=competition_emblem(self.data, t.template, 52),
            heading=report.fixture_caption(t, fixture),
            details=[f"Date: {calendar.short_date(calendar.fixture_date(t, fixture))}",
                     f"Stadium: {venue}" if venue else "",
                     f"Weather: {weather.forecast(t, fixture, self.data)['summary']}",
                     f"Difficulty: {cfg.difficulty}",
                     f"Half length: {cfg.halftime_length}"],
            home=side(cfg.home), away=side(cfg.away),
            on_kit=set_kit, on_kickoff=kickoff, on_back=back,
            controlled=lambda: managed,
            on_edit_squad=edit_squad,
            controller_sides=managed, controllers=cfg.controllers,
            on_controllers=lambda c: setattr(cfg, "controllers", c),
            referee=bridge.referee_briefing(self.data, t, fixture),
            play_label="PERFORM TOSS" if user_prefs.coin_toss else "KICK OFF"))
        self.screens.show_screen(self.screen_presentation)

    def _record_tournament_result(self, match_data, result):
        """A tournament match just ended in the game: record it and queue
        the dashboard's full-time recap (which also shows the game's match
        report: `match_data`, `result`)."""
        session, fixture = self.tournament, self._tournament_fixture
        force, self._tournament_force = self._tournament_force, None
        self._tournament_fixture = None
        from screens.tournament import moments
        before = moments.snapshot(session.t)
        if force:
            done = session.finish_forced(fixture, result, *force)
        elif not result or result.get("finished") is False:
            humans = [tid for tid in (fixture.home, fixture.away) if session.t.teams[tid].human]
            if not humans:
                session.abandon_game()
                return
            # the user left before full time: their team forfeits it (the
            # template's walkover score). Both sides managed: no way to tell
            # who walked off, so both forfeit.
            done = session.forfeit(fixture, humans[0] if len(humans) == 1 else None)
        else:
            done = session.finish_game(fixture, result)
        self.screen_tournament.queue_moments(before, done, game=(match_data, result))

    def show_game_roster(self):
        self.screens.show_screen(self.screen_game_roster)

    # ── Career mode ────────────────────────────────────────────────────────
    def _career_screens(self):
        """Built on first use, on the current data (a data reload drops them)."""
        if getattr(self, "screen_career", None) is None:
            from screens.career import CareerDashboardScreen, CareerHubScreen, CareerSetupScreen
            self.screen_career_hub = CareerHubScreen(
                self.data, self.show_main_game_modes, on_new=self.show_career_setup, on_open=self.open_career)
            self.screen_career_setup = CareerSetupScreen(
                self.data, lambda: self.screens.go_back(default=self.screen_career_hub),
                on_created=self.open_career)
            self.screen_career = CareerDashboardScreen(self.data, self.leave_career,
                                                       on_play=self.play_career_match)
            for screen in (self.screen_career_hub, self.screen_career_setup, self.screen_career):
                self.screens.addWidget(screen)

    def _drop_career_screens(self):
        for name in ("screen_career_hub", "screen_career_setup", "screen_career"):
            old = getattr(self, name, None)
            if old is not None:
                self.screens.removeWidget(old)
                old.deleteLater()
            setattr(self, name, None)

    def show_career_hub(self):
        self._career_screens()
        if self.career:
            self.career.close()
        self.career = None
        self.screens.show_screen(self.screen_career_hub, push_history=False)
        self.screens.reset_history()

    def show_career_setup(self):
        self._career_screens()
        self.screens.show_screen(self.screen_career_setup)

    def open_career(self, session, message=""):
        """Hub (load) or setup (new) -> the dashboard."""
        self._career_screens()
        self.career = session
        self.screen_career.set_session(session, message)
        self.screens.show_screen(self.screen_career, push_history=False)
        self.screens.reset_history()

    def show_career(self, message=None):
        self._career_screens()
        if message is not None:
            self.screen_career.set_message(message)
        self.screens.show_screen(self.screen_career, push_history=False)
        self.screens.reset_history()

    def leave_career(self):
        """Dashboard -> main menu, as from a tournament (the career is saved
        at every step)."""
        if self.career:
            self.career.close()
        self.career = None
        self.show_main()

    def play_career_match(self, session, t, fixture):
        """Career Home PLAY MATCH -> the pre-match presentation -> kick off.
        BACK from the presentation leaves the match to play."""
        from app.match_data_builder import build_match_data
        from app.tournament import calendar, report, weather
        from screens.tournament.common import competition_emblem
        from app.career.dressing import on_show as sponsors_on_show
        cfg, repairs = session.begin_game(t, fixture)
        if repairs:
            log.info("Career: selection repaired before kick-off: %s", repairs)

        def kits(slot):
            return list(slot.kits(self.data))

        def side(slot):
            return SideSpec(slot.team_id, slot.season, slot.kit_key(self.data),
                            variant=slot.variant, kit_variant=slot.kit_variant)

        def set_kit(name, key):
            slot = cfg.home if name == "home" else cfg.away
            keys = kits(slot)
            if key in keys:
                slot.kit_index = keys.index(key)

        def kickoff():
            if user_prefs.coin_toss:
                from ui.coin_toss import toss_for_match
                toss_for_match(self.screen_presentation, self.data, cfg, launch)
            else:
                launch(cfg)

        def launch(cfg):
            session.wear_kits(t, fixture, cfg)
            match_data = session.finish_match_data(build_match_data(self.data, cfg))
            if not match_data:
                session.abandon_game()
                self.show_career("Couldn't set up this match.")
                return
            self._career_match = (t, fixture)
            self.start_match(match_data)

        def back():
            session.abandon_game()
            self.show_career()

        def edit_squad(name):
            from app.tournament import bridge
            slot = cfg.home if name == "home" else cfg.away
            tid = slot.team_id
            players, lineup, to_pid = bridge.editable_squad(t, fixture, tid)
            team_session = session.team_session(t)

            def close():
                self.screens.go_back(default=self.screen_presentation)
                QTimer.singleShot(0, lambda: (self.screens.removeWidget(widget), widget.deleteLater()))

            def confirm(result):
                pids = [to_pid[int(src)] for src in result.get("players_id", []) if int(src) in to_pid]
                roles = {k: to_pid[int(v)] for k, v in (result.get("roles") or {}).items()
                         if v is not None and int(v) in to_pid}
                team_session.set_match_selection(tid, pids, roles=roles,
                                                 set_plays=dict(result.get("set_plays") or {}))
                slot.lineup, slot.players = bridge.side_lineup(t, fixture, tid)
                close()
            widget = SquadEditorScreen(name, t.team_name(tid), players, lineup,
                                       on_confirm=confirm, on_discard=close,
                                       size=matchday.tournament_size(t))
            self.screens.show_screen(widget)

        managed = {name for name, tid in (("home", fixture.home), ("away", fixture.away)) if t.teams[tid].human}
        info = session.career.data["match_info"].get(fixture.id) or {}
        venue = info.get("stadium") or report.venue_name(self.data, fixture) or \
            (cfg.stadium or {}).get("data", {}).get("name", "")
        crowd = (f"Crowd: {info['attendance']:,} ({info.get('crowd')})"
                 if info.get("attendance") is not None else "")
        stage = fixture.label or fixture.round_name
        self.screen_presentation.present(Presentation(
            title=t.name, eyebrow=stage or t.template.get("name", "career"),
            title_icon=competition_emblem(self.data, t.template, 52),
            heading=report.fixture_caption(t, fixture),
            details=[f"Date: {calendar.short_date(calendar.fixture_date(t, fixture))}",
                     f"Stadium: {venue}" if venue else "",
                     f"Weather: {weather.forecast(t, fixture, self.data)['summary']}",
                     crowd,
                     f"Pitch: {info['condition']}" if info.get("condition") else "",
                     *(f"{what.capitalize()}: {who}" for what, who in sponsors_on_show(session.career, fixture).items()),
                     f"Difficulty: {cfg.difficulty}"],
            home=side(cfg.home), away=side(cfg.away),
            on_kit=set_kit, on_kickoff=kickoff, on_back=back,
            controlled=lambda: managed,
            on_edit_squad=edit_squad,
            controller_sides=managed, controllers=cfg.controllers,
            on_controllers=lambda c: setattr(cfg, "controllers", c),
            play_label="PERFORM TOSS" if user_prefs.coin_toss else "KICK OFF"))
        self.screens.show_screen(self.screen_presentation)

    def _record_career_result(self, match_data, result):
        """A career match just ended in the game: record it, queue the recap."""
        session = self.career
        t, fixture = self._career_match
        self._career_match = None
        from screens.tournament import moments
        before = moments.snapshot(t)
        played_before = {f.id for f in t.fixtures if f.played}
        if not result or result.get("finished") is False:
            humans = [tid for tid in (fixture.home, fixture.away) if t.teams[tid].human]
            if not humans:
                session.abandon_game()
                return
            session.forfeit(t, fixture, humans[0] if len(humans) == 1 else None)
        else:
            session.finish_game(t, fixture, result)
        done = [f for f in t.fixtures if f.played and f.id not in played_before]
        self.screen_career.queue_moments(t, before, done, game=(match_data, result))

    def open_player(self, pid, season=None):
        """Team editor → player editor; BACK returns to the team."""
        self.screens.show_screen(self.screen_player_editor)
        self.screen_player_editor.show_player(pid, season)

    def open_team(self, tid, season=None, shirt=None, variant=""):
        """Player editor → team editor on that squad (a competition variant's
        squad when `variant`); BACK returns to the player."""
        self.screens.show_screen(self.screen_team_editor)
        self.screen_team_editor.show_team(tid, season, shirt, variant)

    def show_settings(self):
        self.screens.show_screen(self.screen_settings)

    def show_about(self):
        self.screens.show_screen(self.screen_about)

    def begin_match_launch(self, match_data):
        """Starts the actual backend work (file prep, launching the game)
        without switching the visible screen — the match-setup screen calls
        this the instant Kick off is pressed, before its own vanish/walk-off
        animation, so real progress is already ahead by the time the loading
        screen is revealed."""
        config.match_data = match_data
        self._last_match_data = match_data
        # Swap the shuffled playlist for the dedicated loading loop (see
        # ui/music.py:play_loading) — it plays until GameWidget's
        # on_loading_end fires (self.music.stop_loading, wired at
        # construction) right as the game is revealed.
        self.music.play_loading()
        self.track_medal.dismiss()
        log.info("Starting match: %s vs %s",
                 (match_data.get("team_A") or {}).get("name"), (match_data.get("team_B") or {}).get("name"))
        log.debug("Match data: %s", match_data)
        self.screen_ingame.start_executable(match_data)

    def reveal_match(self):
        self.screens.show_screen(self.screen_ingame)
        self.screen_ingame.restart_loading_display()

    def start_match(self, match_data):
        """Kick off. From the pre-match presentation (challenge, tournament)
        the same sequence as quick match plays — chrome vanishes, players
        zoom, crests fly to the loading screen. Where there is no screen to
        vanish first (a rematch) it begins + reveals together."""
        if self.screens.currentWidget() is self.screen_presentation:
            self.screen_presentation.start_kickoff_sequence(match_data)
            return
        self.begin_match_launch(match_data)
        self.reveal_match()

    def show_post_match(self, result):
        match_data = getattr(self, "_last_match_data", None)
        if (match_data or {}).get("challenge"):
            self.screen_challenge_result.set_result(match_data, result)
            self.screens.show_screen(self.screen_challenge_result, push_history=False)
            self.screens.reset_history()
            return
        if self.career and self._career_match:
            self._record_career_result(match_data, result)
            self.show_career("")
            return
        if self.tournament and self._tournament_fixture:
            # no full-time screen: the dashboard's full-time recap shows the
            # result, the match statistics folded under it
            self._record_tournament_result(match_data, result)
            self.show_tournament("")
            return
        self.screen_post_match.set_result(getattr(self, "_last_match_data", None), result)
        self.screens.show_screen(self.screen_post_match, push_history=False)
        self.screens.reset_history()

    def rematch(self):
        match_data = getattr(self, "_last_match_data", None)
        if match_data:
            self.start_match(match_data)


# ── Entry point ───────────────────────────────────────────────────────────

def apply_language(code=None):
    """The program in the language chosen in Settings (R08_LANGUAGE wins),
    before any screen is built."""
    from shared import i18n
    from ui import i18n_qt
    code = (code or os.environ.get("R08_LANGUAGE") or user_prefs.language or "en").lower()
    i18n.set_language(code)
    i18n_qt.install()
    if code != "en":
        log.info(f"Language: {i18n.LANGUAGES.get(code, code)}")


def _keep_running(kind, error, trace):
    """sys.excepthook: without one, PyQt5 closes the whole program at the first
    error in a click or a timer. Logged instead (R08Revival.log) and carried on
    from; an error while the screens are built ends it, with a message."""
    traceback.print_exception(kind, error, trace)
    if issubclass(kind, KeyboardInterrupt):
        os._exit(130)
    app = QApplication.instance()
    if app is None or QThread.currentThread() is not app.thread():
        return
    window = next((w for w in app.topLevelWidgets() if isinstance(w, MainWindow)), None)
    if window is None or not window._boot_done:
        QMessageBox.critical(None, "Rugby 08 Revival", f"Rugby 08 Revival can't start:\n{kind.__name__}: {error}")
        os._exit(1)


def main():
    parser = argparse.ArgumentParser(description="Rugby 08 Revival")
    parser.add_argument("--show-config", action="store_true",
                        help="Print the loaded config and exit")
    parser.add_argument("--log-level", default=None, metavar="LEVEL",
                        help="DEBUG, INFO, WARNING or ERROR (default: log_level in config.ini, else INFO; OFF in the released exe)")
    parser.add_argument("--selftest", action="store_true",
                        help="Build the whole UI, then quit after a moment (release smoke test)")
    args, _ = parser.parse_known_args()
    # --log-level and R08_LOG_LEVEL win; else the level chosen in Settings
    setup_logging(args.log_level or (None if os.environ.get("R08_LOG_LEVEL")
                                     else user_prefs.log_level or None))

    if args.show_config:
        config.print_all()
        sys.exit(0)

    # GLX/EGL pick the process-wide pixel format off the *first* GL context
    # created, so a per-widget alpha request (PlayerView's transparent 3D
    # stage) can get silently downgraded to opaque unless alpha is already
    # in the default format before anything creates a context.
    fmt = QSurfaceFormat.defaultFormat()
    fmt.setAlphaBufferSize(8)
    QSurfaceFormat.setDefaultFormat(fmt)

    app = QApplication(sys.argv)
    sys.excepthook = _keep_running
    apply_language()
    register_fonts()
    app.setStyleSheet(APP_STYLESHEET)
    from ui import perf
    perf.start_if_requested()         # R08_PERF=1: log what stalls the GUI thread

    # The data that came with a new program version, before anything reads it
    from app.updater import pending
    from app.updates import default_updates
    updates = default_updates()
    pending.finish(updates, updates.program_version)

    window = MainWindow()  # __init__ already applies the current windowed-mode setting

    if args.selftest:
        # The screens are built behind the splash: wait for that, then a
        # moment more for the first paint of the finished UI.
        window.booted.connect(lambda: QTimer.singleShot(1500, app.quit))
        QTimer.singleShot(80000, lambda: (print("SELFTEST FAILED: UI not built"), app.exit(1)))
        code = app.exec_()
        if code == 0:
            print("SELFTEST OK")
        sys.exit(code)

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
