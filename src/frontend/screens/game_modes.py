"""screens/game_modes.py — Game Modes hub: challenge mode, tournament, career
and World League."""
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout

from app.screen_base import Screen
from app.input import Action, KEYMAP
from ui.broadcast import HintBar, MenuTile, page_header
from ui import skin
from ui.theme import BG_PAGE, STOCK


class GameModesScreen(Screen):
    def __init__(self, on_back, on_challenge, on_tournament, on_career=None, on_world_league=None):
        super().__init__(on_back=on_back)
        self._build(on_challenge, on_tournament, on_career, on_world_league)

    def _build(self, on_challenge, on_tournament, on_career=None, on_world_league=None):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(page_header("Game modes", on_back=self.on_back_cb))

        body = QWidget()
        body.setStyleSheet(f"background: {BG_PAGE};")
        bl = QHBoxLayout(body)
        bl.setContentsMargins(80, 40, 80, 24)

        menu = QVBoxLayout()
        menu.setSpacing(10)
        menu.addStretch(1)
        for title, slot in (
            ("CHALLENGE MODE", on_challenge),
            ("TOURNAMENT", on_tournament),
        ) + ((("CAREER", on_career),) if on_career is not None else ()) + (
            (("WORLD LEAGUE", on_world_league),) if on_world_league is not None else ()):
            tile = MenuTile(title)
            if slot is not None:
                tile.activated.connect(slot)
            self.focus.register(tile)
            menu.addWidget(tile)
        menu.addStretch(2)
        if STOCK:
            self._panel = skin.menu_panel(menu, bl)
        else:
            menu_w = QWidget()
            menu_w.setLayout(menu)
            bl.addWidget(menu_w, stretch=3)
        root.addWidget(body, stretch=1)

        self.hintbar = HintBar()
        self.hintbar.set_hints([("A", "select"), ("B", "back")])
        root.addWidget(self.hintbar)

    def keyPressEvent(self, event):
        if KEYMAP.get(event.key()) == Action.CONFIRM:
            w = self.focusWidget()
            if isinstance(w, MenuTile):
                w.activate()
                event.accept()
                return
        super().keyPressEvent(event)


GameModesMenu = GameModesScreen
