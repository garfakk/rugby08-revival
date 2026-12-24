"""screens/main_menu.py — Main Menu screen (broadcast redesign)."""
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout
from PyQt5.QtGui import QFont
from PyQt5.QtCore import (
    Qt, QVariantAnimation, QEasingCurve, QSequentialAnimationGroup,
    QParallelAnimationGroup,
)

from shared.config import config
from app.screen_base import Screen
from ui import motion, skin
from ui.broadcast import display_label, HintBar, MenuTile
from ui.theme import BG_PAGE, ACCENT, STOCK


class MainMenuScreen(Screen):
    def __init__(self, mw):
        super().__init__(on_back=None)
        self.mw = mw
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        body = QWidget()
        body.setStyleSheet(f"background: {BG_PAGE};")
        self._tiles = []
        if STOCK:
            self._build_stock(root, body)
            self._finish_build(root, body)
            return
        bl = QHBoxLayout(body)
        bl.setContentsMargins(120, 0, 120, 0)
        self._body_layout = bl

        hero = QVBoxLayout()
        hero.addStretch(1)
        hero.addWidget(display_label("RUGBY 08", 52, QFont.Bold, track=3.0))
        hero.addSpacing(6)
        hero.addWidget(display_label("REVIVAL", 17, QFont.DemiBold, track=6.0, color=ACCENT))
        hero.addStretch(2)
        hero_w = QWidget()
        hero_w.setLayout(hero)
        # 420 / 560 wide, narrower (and smaller margins) in a small window
        hero_w.setMinimumWidth(340)
        hero_w.setMaximumWidth(420)
        bl.addWidget(hero_w)

        bl.addStretch(1)

        menu_col = QVBoxLayout()
        menu_col.setSpacing(10)
        menu_col.addStretch(1)

        self._add_tiles(menu_col)
        menu_col.addStretch(1)
        menu_w = QWidget()
        menu_w.setLayout(menu_col)
        menu_w.setMinimumWidth(440)
        menu_w.setMaximumWidth(560)
        bl.addWidget(menu_w)
        self._finish_build(root, body)

    def _add_tiles(self, menu_col):
        items = [
            ("QUICK MATCH", "", lambda: self.mw.show_match_setup(new=True), False),
            ("GAME MODES", "", self.mw.show_game_modes, False),
            ("TOOLS", "", self.mw.show_tools, False),
            ("SETTINGS", "", self.mw.show_settings, False),
            ("ABOUT", "", self.mw.show_about, False),
            ("EXIT", "", self.mw.close, False),
        ]
        for title_txt, sub_txt, slot, soon in items:
            tile = MenuTile(title_txt, sub_txt, soon=soon)
            tile.activated.connect(slot)
            self.focus.register(tile)
            menu_col.addWidget(tile)
            self._tiles.append(tile)

    def _build_stock(self, root, body):
        """The stock main menu: title bar with the game's logo, the entries in
        a panel under it (xml/frontend main_menu_pc.rfe)."""
        self._title_bar = skin.TitleBar()
        root.addWidget(self._title_bar)
        menu_col = QVBoxLayout()
        menu_col.setSpacing(0)
        self._add_tiles(menu_col)
        self._panel = skin.MenuPanel(self._tiles, top=60)
        self._panel.setLayout(menu_col)
        bl = QHBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(self._panel, 0, Qt.AlignLeft | Qt.AlignTop)
        self._logo = skin.TitleLogo(self)

    def _finish_build(self, root, body):
        root.addWidget(body, stretch=1)

        self.hintbar = HintBar()
        self.hintbar.set_hints([("A", "select"), ("B", "exit")])
        root.addWidget(self.hintbar)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if STOCK:
            for part in (self._title_bar, self._panel, self._logo):
                part.fit(self.height())
            return
        side = max(32, min(120, (self.width() - 980) // 2))
        self._body_layout.setContentsMargins(side, 0, side, 0)

    # ── entrance ─────────────────────────────────────────────────────────
    ENTRANCE_MS = 300 if STOCK else 520        # per-tile slide+fade
    ENTRANCE_STAGGER = 50 if STOCK else 95     # gap between consecutive tiles starting

    def play_entrance(self):
        """Slide + fade the menu tiles in one after another, top to bottom.
        Called when the startup intro lifts (see MainWindow._show_intro); the
        tiles sit fully painted otherwise, so any other route to this screen
        is unaffected. Animations off: they stay as they are."""
        if not motion.enabled():
            for tile in self._tiles:
                tile.set_entrance(1.0)
            return
        group = QParallelAnimationGroup(self)
        for i, tile in enumerate(self._tiles):
            tile.set_entrance(0.0)
            anim = QVariantAnimation(self)
            anim.setDuration(self.ENTRANCE_MS)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.OutCubic)
            anim.valueChanged.connect(tile.set_entrance)
            seq = QSequentialAnimationGroup(self)
            seq.addPause(i * self.ENTRANCE_STAGGER)
            seq.addAnimation(anim)
            group.addAnimation(seq)
        # Kept on self: a QAbstractAnimation whose only reference is local
        # is garbage-collected mid-flight, leaving the tiles parked at
        # whatever opacity they had reached.
        self._entrance_group = motion.track(group)
        group.start()

    def keyPressEvent(self, event):
        w = self.focusWidget()
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and isinstance(w, MenuTile):
            w.activate()
            event.accept()
            return
        super().keyPressEvent(event)


MainMenu = MainMenuScreen
