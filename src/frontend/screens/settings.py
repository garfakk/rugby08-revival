"""screens/settings.py — Settings screen

One tab per topic, whichever file a setting is saved to (user_prefs.ini for
the mod's own, game_profile.ini for the game's, see shared.game_profile):
Display, Audio, Gameplay, Controller, Camera, HUD, Advanced. A tab is a flat list of
rows (ui.widgets.SettingRow), grouped under small headings where it has
more than one kind of setting. Every value is saved as soon as it
changes.

Keys go through app.input's actions, so a pad drives it the same way:
Up/Down pick a row, Left/Right (or a click) change it, round, Q/E (LB/RB)
switch tabs, Y resets the tab, Esc (B) goes back.
"""
import os
import sys
import logging
from pathlib import Path

from PyQt5.QtWidgets import (
    QApplication,
    QVBoxLayout, QHBoxLayout, QWidget, QSizePolicy, QStackedWidget,
)
from PyQt5 import sip
from PyQt5.QtCore import Qt, QEvent, QStandardPaths, QTimer

sys.path.append(str(Path(__file__).parent.parent.parent))
from shared.user_prefs import user_prefs, COIN_TOSS_OFFERED, SCREEN_RATIOS
from shared.game_profile import game_profile, SECTIONS, RESOLUTIONS, UNSAFE_RESOLUTIONS

from shared.log import ROOT as LOG_ROOT, setup_logging
from shared import i18n
from app import difficulty
from app.display import native_resolution, native_screen_ratio
from app.team_browse import DEFAULT_STYLE, STYLES, style_label
from app.input import Action, KEYMAP, HINT_GLYPH
from ui import StyledButton, ToggleRow, CycleRow, SliderRow
from ui.widgets import ActionRow, RemovableRow
from shared.pad_buttons import GAME_BUTTONS, PAD_BUTTONS, button_map
from ui.music import MenuMusic, USER_FORMATS, add_user_tracks
from ui.pad_diagram import PadDiagram
from ui.broadcast import HintBar, page_header
from ui.editor_kit import TabStrip, TabPage, ConfirmDialog
from ui.broadcast import eyebrow_label
from ui import skin
from ui.theme import STOCK, ACCENT, BTN_HEIGHT_BACK, MENU_STYLE, T_SETTING_TAB

TABS = ("Display", "Audio", "Gameplay", "Controller", "Camera", "HUD", "Advanced")
# The game's own option group (shared.game_profile.SECTIONS) on each tab
GAME_SECTION = {"Display": "VIDEO", "Audio": "AUDIO", "Gameplay": "GAMEPLAY",
                "Camera": "CAMERA", "HUD": "HUD"}
RATIO_CHOICES = ["Auto", *SCREEN_RATIOS]
# Game options with no visible effect: kept in the profile, not offered
HIDDEN_SETTINGS = {"gamma"}
LOG_LEVELS = ["OFF", "DEBUG", "INFO", "WARNING", "ERROR"]
# The game's Gameplay options shown under "controls" rather than "rules"
CONTROL_KEYS = ("offload", "lineout")
CONTROLLER_MODE_LABEL = "Controller Mode"
CONTENT_WIDTH = 900     # the tabs and rows, centred
FULL_WIDTH = 16777215   # Rugby 08 style: a strip across the screen
PAD_CONTENT_WIDTH = 1240    # with the pad drawing beside the rows
PAD_ROWS_MIN_WIDTH = 540    # the rows beside it, never cut
# user_prefs.CONTROLLER_MODES, as the row shows them
# user_prefs.MENU_STYLES, as the row shows them
MENU_STYLE_CHOICES = (("revival", "Revival"), ("stock", "Rugby 08"))
CONTROLLER_MODE_CHOICES = (("off", "Off"), ("fix", "Fix"), ("layer", "Pad Layer"))


def restart_app():
    """Start the program again (a new language), then quit this one."""
    from PyQt5.QtCore import QProcess
    from PyQt5.QtWidgets import QApplication
    if getattr(sys, "frozen", False):
        program, arguments = sys.executable, sys.argv[1:]
    else:
        program, arguments = sys.executable, [os.path.abspath(sys.argv[0])] + sys.argv[1:]
    if not QProcess.startDetached(program, arguments):
        logging.getLogger(__name__).warning("could not restart the program")
        return
    app = QApplication.instance()
    app.closeAllWindows()
    app.quit()


#: Settings > Advanced > Sleeve Patch (user_prefs.sleeve_patch)
PATCHES = {"": "Off", "competition": "Competition", "own": "Own Picture"}


class SettingsScreen(QWidget):
    def __init__(self, back_callback, on_windowed_mode_changed=None, music=None,
                 on_data_changed=None):
        super().__init__()
        self.back_callback = back_callback
        # reloads the mod data and its screens (MainWindow.reload_data): a
        # setting that changes which teams are offered applies right away
        self._on_data_changed = on_data_changed
        self._on_windowed_mode_changed = on_windowed_mode_changed
        # The frontend's own menu-music player, so the "Music" slider below
        # (the game's own vol_music setting) can apply live to it too — one
        # volume for both rather than a separate frontend-only preference.
        self._music = music
        self._pages = []            # TabPage per tab
        self._rows = []             # per tab: [SettingRow]
        self._pad_rows = {}         # Controller tab, Pad Layer: button rows -> game button
        self._init_ui()
        self._profile_revision = game_profile.revision

    def showEvent(self, event):
        # Options changed in-game since the pages were built (game_profile.import_ingame)
        if self._profile_revision != game_profile.revision:
            self._profile_revision = game_profile.revision
            self._build_pages()
        super().showEvent(event)
        QTimer.singleShot(0, self._focus_first_row)

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(page_header("Settings", on_back=self._leave))

        content = self._content = QWidget()
        content.setMaximumWidth(FULL_WIDTH if STOCK else CONTENT_WIDTH)
        content.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        skin.on_panel(content, "settingsPanel")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(20, 20, 20, 24)
        cl.setSpacing(0)

        self.tabs = TabStrip(TABS, font_size=T_SETTING_TAB)
        self.tabs.changed.connect(self._on_tab)
        self.tabs.installEventFilter(self)
        # the same on every tab, the Controller one wider
        self.tabs.setFixedWidth(CONTENT_WIDTH - 40)     # fits the smallest window
        cl.addWidget(self.tabs, 0, Qt.AlignHCenter)

        # Controller tab with the Pad Layer: the pad drawing left of the
        # button rows, kept in view as they scroll (ui.pad_diagram)
        self.pad_diagram = PadDiagram()
        self.pad_diagram.setMinimumWidth(360)
        self.pad_diagram.setMaximumWidth(600)
        self.pad_diagram.picked.connect(self._pad_picked)
        self.pad_diagram.game_clicked.connect(self._pad_game_clicked)
        self.pad_diagram.hide()

        self.stack = QStackedWidget()
        for _tab in TABS:
            page = TabPage()
            page.layout_.setSpacing(0)          # rows sit on their hairlines, no gaps
            self._pages.append(page)
            self._rows.append([])
            self.stack.addWidget(page)
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self.pad_diagram, 1, Qt.AlignTop)
        body.addWidget(self.stack, 1)
        cl.addLayout(body, stretch=1)
        self._build_pages()

        cl.addSpacing(14)
        footer = QHBoxLayout()
        footer.addStretch(1)
        self.reset_btn = StyledButton("RESET TO DEFAULTS", "neutral")
        self.reset_btn.clicked.connect(self._ask_reset)
        self.reset_btn.setMinimumHeight(BTN_HEIGHT_BACK)
        self.reset_btn.installEventFilter(self)
        footer.addWidget(self.reset_btn)
        cl.addLayout(footer)

        center = QHBoxLayout()
        center.addStretch(1)
        center.addWidget(content, 100)      # fills the width up to its maximum
        center.addStretch(1)
        root.addLayout(center, stretch=1)

        self.hintbar = HintBar()
        self.hintbar.set_hints([
            ("↕", "select"), ("←→", "change"),
            (HINT_GLYPH[Action.TAB_PREV], "previous tab"), (HINT_GLYPH[Action.TAB_NEXT], "next tab"),
            (HINT_GLYPH[Action.AUX], "reset to defaults"), ("B", "back"),
        ])
        root.addWidget(self.hintbar)
        self._on_tab(0)

    def _on_tab(self, index):
        self.stack.setCurrentIndex(index)
        self._show_pad_diagram()

    def _show_pad_diagram(self):
        shown = TABS[self.stack.currentIndex()] == "Controller" and bool(self._pad_rows)
        self.pad_diagram.setVisible(shown)
        self._content.setMaximumWidth(FULL_WIDTH if STOCK else PAD_CONTENT_WIDTH if shown else CONTENT_WIDTH)
        self.stack.setMinimumWidth(PAD_ROWS_MIN_WIDTH if shown else 0)

    # ── pages ──
    def _build_pages(self):
        for index in range(len(TABS)):
            self._fill_page(index)

    def _fill_page(self, index):
        layout = self._pages[index].layout_
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().hide()            # gone from this frame, not only once deleted
                item.widget().deleteLater()
        tab = TABS[index]
        if tab == "Display":
            groups = [("window", self._window_rows()), ("language", self._language_rows()),
                      ("graphics", self._game_rows("VIDEO"))]
        elif tab == "Gameplay":
            groups = [("match setup", self._match_rows()), ("controls", self._control_rows()),
                      ("rules", self._game_rows("GAMEPLAY", skip=CONTROL_KEYS))]
        elif tab == "Audio":
            groups = [("volume", self._game_rows("AUDIO")), ("menu music", self._music_rows())]
        elif tab == "Controller":
            groups = [("", self._pad_layer_rows())]
        elif tab == "Advanced":
            groups = [("", self._advanced_rows())]
        else:
            groups = [("", self._game_rows(GAME_SECTION[tab]))]
        rows = []
        for title, group in groups:
            if title:
                heading = eyebrow_label(title, color=ACCENT, size=11)
                heading.setContentsMargins(17, 22 if rows else 16, 0, 8)
                if STOCK:           # over the values, in the labels' grey
                    heading.setAlignment(Qt.AlignHCenter)
                    heading.setContentsMargins(0, 12, 0, 2)
                    heading.setStyleSheet(heading.styleSheet().replace(ACCENT, "#8c8c8c"))
                layout.addWidget(heading)
            for row in group:
                row.installEventFilter(self)
                layout.addWidget(row)
            rows += group
        layout.addStretch()
        self._rows[index] = rows
        if tab == "Controller":
            self._show_pad_diagram()

    def _window_rows(self):
        # Windowed: the normal resizable window. Off (default): unified
        # fullscreen. Applied live — see main.MainWindow.apply_windowed_mode.
        rows = [ToggleRow("Windowed Mode", user_prefs.game_windowed, self._set_windowed),
                self._resolution_row()]
        # Screen ratio of the match picture, drawn as big as fits at that
        # ratio, black bars around it (screens.ingame). 4:3 = the game as
        # shipped (widescreen patch off); the others turn the widescreen patch
        # on, its 3D view at that ratio (Auto: the window's own, no bars).
        # Written to rugby08patches.ini at the next match start
        # (backend.mod_utils.configure_game_widescreen). Default: the screen's
        # own, closest preset (main.MainWindow._pick_screen_ratio).
        rows.append(CycleRow("Screen Ratio", RATIO_CHOICES, user_prefs.screen_ratio_label(),
                              user_prefs.set_screen_ratio))
        rows.append(self._style_row())
        return rows

    def _style_row(self):
        """The menus' look (ui/skin.py): applied at the next start, like the language."""
        def _set(name):
            user_prefs.menu_style = next(code for code, n in MENU_STYLE_CHOICES if n == name)
            user_prefs.save()

        return CycleRow("Menu Style", [n for _c, n in MENU_STYLE_CHOICES],
                        dict(MENU_STYLE_CHOICES)[user_prefs.menu_style], _set)

    def _language_rows(self):
        """The program's language and whether the game's own texts follow it
        (no effect in English). A new language applies at the next start:
        leaving Settings offers to restart (_leave), stepping through the
        languages asks nothing and never adds or drops a row."""
        names = list(i18n.LANGUAGES.values())
        by_name = {name: code for code, name in i18n.LANGUAGES.items()}

        def _set_language(name):
            user_prefs.language = by_name[name]
            user_prefs.save()

        def _set_translate_game(on):
            user_prefs.translate_game = bool(on)
            user_prefs.save()

        return [CycleRow("Language", names, i18n.LANGUAGES.get(user_prefs.language, names[0]),
                         _set_language),
                ToggleRow("Translate Game Texts", user_prefs.translate_game, _set_translate_game)]

    def _leave(self):
        """Back: when the language or menu style picked is not the one running,
        offer to restart now (LATER goes back, Esc stays here)."""
        restyled = user_prefs.menu_style != MENU_STYLE
        if user_prefs.language == i18n.language() and not restyled:
            self.back_callback()
            return
        ConfirmDialog(self, "Restart to change the menu style?" if restyled
                      else "Restart to change the language?", "",
                      [("LATER", "neutral", "later"), ("RESTART", "primary", "restart")],
                      lambda role: restart_app() if role == "restart"
                      else self.back_callback() if role == "later" else None)

    def _set_windowed(self, on):
        user_prefs.game_windowed = bool(on)
        user_prefs.save()
        if self._on_windowed_mode_changed:
            self._on_windowed_mode_changed(user_prefs.game_windowed)

    def _resolution_row(self):
        current = game_profile.get_resolution()
        sizes = list(RESOLUTIONS)
        if current not in sizes and current not in UNSAFE_RESOLUTIONS:
            sizes.append(current)
        if current in UNSAFE_RESOLUTIONS:
            current = sizes[0]
        labels = [f"{w}x{h}" for w, h in sizes]

        def apply(label):
            w, h = label.split("x")
            game_profile.set_resolution(int(w), int(h))
            game_profile.save()

        return CycleRow("Resolution", labels, f"{current[0]}x{current[1]}", apply)

    def _game_rows(self, section, keys=None, skip=()):
        """One row per game option of that SECTIONS group (only `keys`, in
        that order, when given; none of `skip`), written into the game's
        profile at every launch."""
        def _set(key):
            def apply(value):
                game_profile.set(key, value)
                game_profile.save()
                if key == "vol_music" and self._music is not None:
                    self._music.set_volume(value)
            return apply

        settings = dict(SECTIONS)[section]
        if keys is not None:
            by_key = {s.key: s for s in settings}
            settings = [by_key[k] for k in keys if k in by_key]
        rows = []
        for s in settings:
            if s.key in HIDDEN_SETTINGS or s.key in skip:
                continue
            current = game_profile.get(s.key)
            if s.kind == "bool":
                row = ToggleRow(s.label, bool(current), lambda v, a=_set(s.key): a(int(v)))
            elif s.kind == "range":
                row = SliderRow(s.label, s.minimum, s.maximum, current, _set(s.key), s.step)
            else:
                labels = [label for label, _v in s.choices]
                by_label = dict(s.choices)
                initial = next((l for l, v in s.choices if v == current), labels[0])
                choose = lambda label, a=_set(s.key), m=by_label: a(m[label])
                row = CycleRow(s.label, labels, initial, choose)
            rows.append(row)
        return rows

    def _music_rows(self):
        """The menus' tracks, each on or off, then the user's own (ui/music.py)."""
        rows = []
        for track in MenuMusic.all_tracks():
            label = f"{track['title']}  ·  {track['artist']}" if track["artist"] else track["title"]
            on = track["id"] not in user_prefs.music_off
            toggle = lambda v, i=track["id"]: self._set_track(i, v)
            rows.append(RemovableRow(label, on, toggle, lambda t=track: self._ask_remove_track(t))
                        if track["own"] else ToggleRow(label, on, toggle))
            rows[-1].track_id = track["id"]
        return rows + [ActionRow("Your Own Music", "ADD FILES…", self._add_music)]

    def _set_track(self, track_id, on):
        (user_prefs.music_off.discard if on else user_prefs.music_off.add)(track_id)
        user_prefs.save()
        if self._music is not None:
            self._music.reload()
            self._music.start()

    def _refill_audio(self, focus):
        """The Audio rows again (a track added or gone), on the one `focus` accepts."""
        index = TABS.index("Audio")
        self._fill_page(index)
        row = next((r for r in self._rows[index] if focus(r)), self._rows[index][-1])
        row.setFocus(Qt.TabFocusReason)
        QTimer.singleShot(0, lambda: None if sip.isdeleted(row) else self._pages[index].ensureWidgetVisible(row))

    def _add_music(self):
        from ui.file_dialog import FileDialog
        paths, _ = FileDialog.getOpenFileNames(
            self, "Add music", QStandardPaths.writableLocation(QStandardPaths.MusicLocation) or os.path.expanduser("~"),
            f"Music ({' '.join('*' + e for e in USER_FORMATS)})")
        if not paths:
            return
        added, refused = add_user_tracks(paths)
        if added and self._music is not None:
            self._music.reload()
            self._music.start()
        self._refill_audio(lambda r: getattr(r, "track_id", None) in added)
        if refused:
            ConfirmDialog(self, "Not added", "\n".join(f"{name}: {why}" for name, why in refused),
                          [("OK", "primary", "ok")], lambda _role: None)

    def _ask_remove_track(self, track):
        def remove(role):
            if role != "remove":
                return
            self._music.remove_user_track(track["id"])
            self._refill_audio(lambda r: isinstance(r, ActionRow))
        ConfirmDialog(self, f"Remove {track['title']}?", "",
                      [("CANCEL", "neutral", "cancel"), ("REMOVE", "danger", "remove")], remove)

    def _match_rows(self):
        """The mod's own match options (not the game's profile): applied by
        match setup."""
        def _set_wind_mode(label):
            user_prefs.wind_mode = label.lower()
            user_prefs.save()

        def _set_coin_toss(on):
            user_prefs.coin_toss = bool(on)
            user_prefs.save()

        def _set_difficulty(label):
            user_prefs.difficulty = label.lower()
            user_prefs.save()

        def _set_tactics_mod(on):
            user_prefs.tactics_mod = bool(on)
            user_prefs.save()

        def _set_squad_23(on):
            user_prefs.squad_23 = bool(on)
            user_prefs.save()

        def _set_tmo(on):
            user_prefs.tmo = bool(on)
            user_prefs.save()

        def _set_referee_strictness(on):
            user_prefs.referee_strictness = bool(on)
            user_prefs.save()

        # Wind: Standard = the game's own random wind; Advanced = the reR08
        # wind patch, strength set in match setup (direction random).
        # Coin toss before each quick/tournament match: decides kick-off and
        # ends (match setup locks those two rows while it is on).
        # The difficulty quick match, a new tournament and a challenge start on
        # (app.difficulty.preferred); each can still be changed there.
        # Tactics Mod: ama1's gameplay (backend/tactics_mod.py), from the next match.
        # 23rd Player: squads of 23 in the seasons that had them (app/matchday.py).
        # Video Referee: doubtful tries reviewed (rugby08patches.dll tmo).
        levels = [level.capitalize() for level in difficulty.LEVELS]
        rows = [
            CycleRow("Preferred Difficulty", levels, difficulty.preferred().capitalize(), _set_difficulty),
            CycleRow("Wind", ["Standard", "Advanced"], user_prefs.wind_mode.capitalize(), _set_wind_mode),
            ToggleRow("23rd Player", user_prefs.squad_23, _set_squad_23),
            ToggleRow("Video Referee (TMO)", user_prefs.tmo, _set_tmo),
            ToggleRow("Tactics Mod (ama1)", user_prefs.tactics_mod, _set_tactics_mod),
        ]
        if user_prefs.expert_mode:      # referees are chosen in expert mode only
            rows.append(ToggleRow("Referee Strictness", user_prefs.referee_strictness, _set_referee_strictness))
        if COIN_TOSS_OFFERED:      # not offered for now (shared/user_prefs.py)
            rows.insert(2, ToggleRow("Coin Toss", user_prefs.coin_toss, _set_coin_toss))
        return rows

    def _control_rows(self):
        """How the player controls the match: the game's offload and
        line-out options, then the mod's lineout maul-or-pass."""
        def _set_lineout_jump(on):
            user_prefs.lineout_jump = bool(on)
            user_prefs.save()

        # rugby08patches.dll lineout_jump (backend.mod_utils.configure_match_laws)
        return self._game_rows("GAMEPLAY", keys=CONTROL_KEYS) + [
            ToggleRow("Lineout Maul Or Pass", user_prefs.lineout_jump, _set_lineout_jump),
        ]

    def _pad_layer_rows(self):
        """Controller Mode: Off, Fix (backend/controller_fix.py: the game's own
        pad code set right) or Pad Layer (backend/pad_layer.py: every pad read
        through the mod's layer, the last resort); with the layer, which pad
        button plays each game button."""
        labels = [label for _key, label in CONTROLLER_MODE_CHOICES]
        current = dict(CONTROLLER_MODE_CHOICES).get(user_prefs.controller_mode, labels[0])
        rows = [CycleRow(CONTROLLER_MODE_LABEL, labels, current, self._set_controller_mode)]
        self._pad_rows = {}
        if not user_prefs.pad_layer:
            return rows
        labels = [label for _key, label in PAD_BUTTONS]
        current = button_map(user_prefs.pad_buttons)
        diagram = self.pad_diagram
        diagram.set_buttons(user_prefs.pad_buttons)
        diagram.set_selected(GAME_BUTTONS[0][0])

        def _set(game):
            def apply(label):
                pad = next(key for key, l in PAD_BUTTONS if l == label)
                user_prefs.pad_buttons = {**user_prefs.pad_buttons, game: pad}
                user_prefs.save()
                diagram.set_buttons(user_prefs.pad_buttons)
            return apply
        for game, label in GAME_BUTTONS:
            pad_label = next(l for key, l in PAD_BUTTONS if key == current[game])
            row = CycleRow(label, labels, pad_label, _set(game))
            self._pad_rows[row] = game
            rows.append(row)
        return rows

    def _pad_picked(self, pad):
        """A pad button clicked on the drawing: the game button being set
        (the lit one) now plays it."""
        game = self.pad_diagram.selected()
        row = next((r for r, g in self._pad_rows.items() if g == game), None)
        if row is None:
            return
        row.set_current(next(l for key, l in PAD_BUTTONS if key == pad))
        row.setFocus(Qt.MouseFocusReason)

    def _pad_game_clicked(self, game):
        row = next((r for r, g in self._pad_rows.items() if g == game), None)
        if row is not None:
            row.setFocus(Qt.MouseFocusReason)
            self._pages[TABS.index("Controller")].ensureWidgetVisible(row)

    def _set_controller_mode(self, label):
        mode = next((key for key, l in CONTROLLER_MODE_CHOICES if l == label), "off")
        if user_prefs.controller_mode == mode:
            return
        user_prefs.controller_mode = mode
        user_prefs.save()
        from app import gamepad
        gamepad.reopen_source()                     # Windows: which pads the menus list, in which order
        index = TABS.index("Controller")
        self._fill_page(index)                      # the button rows come or go
        row = next((r for r in self._rows[index] if r.label.text() == CONTROLLER_MODE_LABEL), None)
        if row is not None:
            row.setFocus()

    def _advanced_rows(self):
        def _set_preview_3d(on):
            user_prefs.preview_3d = bool(on)
            user_prefs.save()

        # Once a day at startup, ask GitHub for a new version of the mod
        # (app/updater); Tools > Updates can always check by hand.
        def _set_picker(label):
            user_prefs.match_picker = next(i for i, l in STYLES if l == label)
            user_prefs.save()

        def _set_animations(on):
            user_prefs.animations = bool(on)
            user_prefs.save()

        def _set_check_updates(on):
            user_prefs.check_updates = bool(on)
            user_prefs.save()

        def _set_log_level(name):
            user_prefs.log_level = name
            user_prefs.save()
            setup_logging(name)     # applies immediately

        current = logging.getLevelName(logging.getLogger(LOG_ROOT).getEffectiveLevel())
        return [
            # seasons with a squad but no kit yet, in the nearest season's kit
            ToggleRow("Seasons Without Kits", user_prefs.show_no_kit, self._set_show_no_kit),
            ToggleRow("3D Player Preview", user_prefs.preview_3d, _set_preview_3d),
            # Off on a slow machine: menus, recaps and transitions open on
            # their final frame (ui/motion.py).
            ToggleRow("Animations", user_prefs.animations, _set_animations),
            # How Quick Match picks teams (app/team_browse.py): the classic
            # season > category > team, or group > team > season.
            # Takes effect the next time Quick Match opens.
            CycleRow("Quick Match Picker", [label for _id, label in STYLES],
                     style_label(user_prefs.match_picker), _set_picker),
            ToggleRow("Check For Updates", user_prefs.check_updates, _set_check_updates),
            CycleRow("Log Level", LOG_LEVELS, user_prefs.log_level or current, _set_log_level),
            CycleRow("Sleeve Patch", list(PATCHES.values()), PATCHES[user_prefs.sleeve_patch], self._set_patch),
            ActionRow("Sleeve Patch Picture", "CHOOSE…", self._pick_patch),
            self._dgvoodoo_row(),
        ]

    def _set_patch(self, label):
        user_prefs.sleeve_patch = next(k for k, v in PATCHES.items() if v == label)
        user_prefs.save()

    def _pick_patch(self):
        """The picture of Sleeve Patch "Own Picture"."""
        from PIL import Image
        from ui.file_dialog import FileDialog
        path, _ = FileDialog.getOpenFileName(self, "Sleeve patch", os.path.expanduser("~"),
                                             "Pictures (*.png *.jpg *.jpeg *.webp)")
        if not path:
            return
        try:
            with Image.open(path) as im:
                im.load()
        except (OSError, ValueError):
            ConfirmDialog(self, "Not added", "This picture can't be read.", [("OK", "primary", "ok")], lambda _r: None)
            return
        user_prefs.sleeve_patch, user_prefs.sleeve_patch_file = "own", path
        user_prefs.save()
        index = TABS.index("Advanced")
        self._fill_page(index)
        row = next((r for r in self._rows[index] if r.label.text() == "Sleeve Patch"), None)
        if row is not None:
            row.setFocus()

    def _set_show_no_kit(self, on):
        if user_prefs.show_no_kit == bool(on):
            return
        user_prefs.show_no_kit = bool(on)
        user_prefs.save()
        if self._on_data_changed is not None:
            self._on_data_changed()

    def _dgvoodoo_row(self):
        """Use dgVoodoo2 (the game's Direct3D 8 through dgVoodoo2, for PCs
        where the game shows nothing or crashes without it): a toggle, on by
        default, when its D3D8.dll is there (next to the game, the original
        game folder or added here); else ADD FILES to pick it."""
        from backend import mod_utils
        found = mod_utils.find_dgvoodoo()
        if not found:
            return ActionRow("Use dgVoodoo2", "ADD FILES…", self._add_dgvoodoo)

        def _set(on):
            user_prefs.use_dgvoodoo = "on" if on else "off"
            user_prefs.save()
        return ToggleRow("Use dgVoodoo2", mod_utils.dgvoodoo_wanted(found), _set)

    def _add_dgvoodoo(self):
        from ui.file_dialog import FileDialog
        from backend import mod_utils
        path, _ = FileDialog.getOpenFileName(
            self, "dgVoodoo2's D3D8.dll (in its MS\\x86 folder)", os.path.expanduser("~"),
            "D3D8.dll (D3D8.dll d3d8.dll);;DLL (*.dll)")
        if not path:
            return
        ok, message = mod_utils.add_dgvoodoo(path)
        if ok:
            user_prefs.use_dgvoodoo = "on"
            user_prefs.save()
            index = TABS.index("Advanced")
            self._fill_page(index)                    # the toggle, now that it is there
            row = next((r for r in self._rows[index] if r.label.text() == "Use dgVoodoo2"), None)
            if row is not None:
                row.setFocus()
        ConfirmDialog(self, "dgVoodoo2" if ok else "Not added", message,
                      [("OK", "primary", "ok")], lambda _role: None)

    # ── reset ──
    def _ask_reset(self):
        index = self.tabs.index()
        tab = TABS[index]
        text = "Every setting on this tab goes back to its default."
        if tab == "Display":
            text += " Resolution and Screen Ratio go back to this screen's own."
        ConfirmDialog(self, f"Reset {tab} to defaults?", text,
                      [("CANCEL", "neutral", "cancel"), ("RESET", "primary", "reset")],
                      lambda role: self._on_reset_choice(role, index))

    def _on_reset_choice(self, role, index):
        if role == "reset":
            self.reset_tab(index)
        self.reset_btn.setFocus()

    def reset_tab(self, index):
        """Every setting of tab `index` back to its default."""
        tab = TABS[index]
        if tab == "Advanced":
            user_prefs.preview_3d = True
            user_prefs.animations = True
            user_prefs.check_updates = True
            user_prefs.log_level = ""
            user_prefs.match_picker = DEFAULT_STYLE
            user_prefs.use_dgvoodoo = ""
            user_prefs.sleeve_patch = ""
            user_prefs.save()
            setup_logging()
            self._set_show_no_kit(False)
        elif tab == "Controller":
            user_prefs.controller_mode = "off"
            user_prefs.pad_buttons = {}
            user_prefs.save()
            from app import gamepad
            gamepad.reopen_source()
        else:
            if tab == "Gameplay":
                user_prefs.wind_mode = "standard"
                user_prefs.coin_toss = False
                user_prefs.difficulty = "elite"
                user_prefs.lineout_jump = False
                user_prefs.tactics_mod = False
                user_prefs.squad_23 = True
                user_prefs.tmo = True
                user_prefs.referee_strictness = True
                user_prefs.save()
            game_profile.reset([s.key for s in dict(SECTIONS)[GAME_SECTION[tab]]])
            if tab == "Audio" and user_prefs.music_off:
                user_prefs.music_off = set()
                user_prefs.save()
                if self._music is not None:
                    self._music.reload()
                    self._music.start()
            if tab == "Audio" and self._music is not None:
                self._music.set_volume(game_profile.get("vol_music"))
            if tab == "Display":
                game_profile.set_resolution(*native_resolution())
                game_profile.save()
                user_prefs.set_screen_ratio(native_screen_ratio())
                if user_prefs.game_windowed:
                    self._set_windowed(False)
        self._fill_page(index)

    # ── keyboard / pad ──
    def _focus_first_row(self):
        rows = self._rows[self.tabs.index()]
        if self.isVisible() and rows:
            rows[0].setFocus(Qt.TabFocusReason)

    def _move_focus(self, current, delta):
        """Up / Down: tab strip, then the tab's rows, then the footer."""
        index = self.tabs.index()
        rows = self._rows[index]
        if current is self.reset_btn:
            target = rows[-1] if delta < 0 and rows else None
        else:
            order = [self.tabs] + rows
            i = order.index(current) + delta if current in order else 0
            target = order[i] if 0 <= i < len(order) else (self.reset_btn if i >= len(order) else None)
        if target is not None:
            target.setFocus(Qt.TabFocusReason)
            if target in rows:
                self._pages[index].ensureWidgetVisible(target)

    def focusNextPrevChild(self, forward):
        """Tab / Shift+Tab, a pad's triggers: the same order as Up / Down."""
        before = QApplication.focusWidget()
        self._move_focus(before, 1 if forward else -1)
        if QApplication.focusWidget() is before:        # at an end: round to the other
            (self.tabs if forward else self.reset_btn).setFocus(Qt.TabFocusReason)
        return True

    def eventFilter(self, obj, event):
        """Keys on the tab strip, the rows and the footer buttons: whatever
        the row itself doesn't use (see ui.widgets.SettingRow)."""
        if event.type() == QEvent.FocusIn and obj in self._pad_rows:
            self.pad_diagram.set_selected(self._pad_rows[obj])    # light its pad button
            return False
        if event.type() != QEvent.KeyPress:
            return False
        action = KEYMAP.get(event.key())
        if action in (Action.TAB_PREV, Action.TAB_NEXT):
            on_row = obj is not self.tabs
            self.tabs.step(-1 if action == Action.TAB_PREV else 1)
            if on_row:
                self._focus_first_row()
        elif action == Action.BACK:
            self._leave()
        elif action == Action.AUX:
            self._ask_reset()
        elif action in (Action.NAV_UP, Action.NAV_DOWN):
            self._move_focus(obj, -1 if action == Action.NAV_UP else 1)
        elif obj is self.reset_btn and action == Action.CONFIRM:
            obj.click()
        else:
            return False
        return True


SettingsMenu = SettingsScreen
