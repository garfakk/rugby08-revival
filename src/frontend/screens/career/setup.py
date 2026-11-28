"""
screens/career/setup.py — NEW CAREER: who you manage and where.

  Role          club manager, national coach, or both
  League        a club league of the data pack, its first season, your club
  Nation        the national team you coach (national / both)
  Internationals the international competitions of each season (their
                windows take your players away)
  Squads        the real squads, or a rookie start (weaker squad, higher
                potentials: build it up)
  Board         relaxed / standard / hardcore (you can be sacked)

START creates the career (the world is copied from the data pack: the
pack itself is never changed) and opens it.
"""
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout, QWidget

from app.career import world
from app.career.data import wrap
from app.career.session import CareerSession
from app.screen_base import Screen
from shared.log import get_logger
from ui.broadcast import Card, HintBar, eyebrow_label, page_header
from ui.editor_kit import (ChoiceField, ConfirmDialog, FieldGrid, Note, SegmentField, TextField, ToggleGrid,
                           compact_button)
from ui.theme import ACCENT, BG_BASE, BTN_HEIGHT, FG_TERTIARY

log = get_logger(__name__)

ROLES = {"club": "Club", "both": "Both", "national": "Nation"}
SQUADS = {"real": "Real squads", "rookie": "Rookie start"}
PRESETS = {"relaxed": "Relaxed", "standard": "Standard", "hardcore": "Hardcore"}
DEFAULT_INTERNATIONALS = ("six_nations", "nations_championship", "world_cup")


class CareerSetupScreen(Screen):
    def __init__(self, ds, on_back, on_created):
        super().__init__(on_back=on_back)
        self.ds = ds
        self.on_created = on_created
        self._leagues = []
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(page_header("New career", on_back=self.on_back_cb))
        body = QWidget()
        body.setObjectName("careerSetup")
        body.setStyleSheet(f"QWidget#careerSetup {{ background: {BG_BASE}; }}")
        bl = QHBoxLayout(body)
        bl.setContentsMargins(80, 28, 80, 24)
        card = Card(stripe=ACCENT)
        card.setMaximumWidth(980)
        cv = QVBoxLayout(card)
        cv.setContentsMargins(28, 20, 28, 20)
        cv.setSpacing(12)

        self.name = TextField("Career name", placeholder="My career")
        self.role = SegmentField("Role", list(ROLES), display=ROLES.get)
        self.role.set_value("club")
        self.league = ChoiceField("League", allow_blank=False)
        self.season = ChoiceField("First season", allow_blank=False)
        self.club = ChoiceField("Your club", allow_blank=False)
        self.nation = ChoiceField("Your nation", allow_blank=False)
        self.squads = SegmentField("Squads", list(SQUADS), display=SQUADS.get)
        self.squads.set_value("real")
        self.preset = SegmentField("Board", list(PRESETS), display=PRESETS.get)
        self.preset.set_value("standard")
        grid = FieldGrid(columns=2)
        for f in (self.name, self.role, self.league, self.season, self.club, self.nation, self.squads, self.preset):
            grid.add(f)
            self.focus.register(f)
        grid.align_labels()
        cv.addWidget(grid)
        cv.addWidget(eyebrow_label("internationals each season", color=FG_TERTIARY, size=11))
        self.internationals = ToggleGrid([], columns=3)
        self.focus.register(self.internationals)
        cv.addWidget(self.internationals)
        self.note = Note("", color=FG_TERTIARY)
        cv.addWidget(self.note)
        row = QHBoxLayout()
        row.addStretch(1)
        self.start_btn = compact_button("START CAREER", "primary", height=BTN_HEIGHT)
        self.start_btn.setMinimumWidth(240)
        self.start_btn.clicked.connect(self._start)
        self.focus.register(self.start_btn)
        row.addWidget(self.start_btn)
        cv.addLayout(row)
        bl.addStretch(1)
        bl.addWidget(card, stretch=100, alignment=Qt.AlignTop)
        bl.addStretch(1)
        root.addWidget(body, stretch=1)
        self.hints = HintBar()
        self.hints.set_hints([("A", "select"), ("B", "back")])
        root.addWidget(self.hints)

        self.role.edited.connect(lambda _v: self._role_changed())
        self.league.edited.connect(lambda _v: self._league_changed())
        self.season.edited.connect(lambda _v: self._season_changed())

    # ── data ─────────────────────────────────────────────────────────────
    def on_show(self):
        super().on_show()
        if not self._leagues:
            self._load()

    def _load(self):
        data = wrap(self.ds)
        self._leagues = world.leagues(data)
        self._nations = data.nations()
        self._intl = world.internationals(data)
        by_family = {lg["family"]: lg for lg in self._leagues}
        self._by_family = by_family
        self.league.display = lambda fam: by_family[fam]["name"] if fam in by_family else fam
        self.league.set_options(list(by_family))
        start = "top_14" if "top_14" in by_family else next(iter(by_family), "")
        self.league.set_value(start)
        self.nation.display = lambda nid: self._nations.get(nid, nid)
        self.nation.set_options(list(self._nations))
        self.nation.set_value(next((k for k, v in self._nations.items() if v == "France"),
                                   next(iter(self._nations), "")))
        self.internationals.set_items([(i["family"], i["name"]) for i in self._intl])
        self.internationals.on = {i["family"] for i in self._intl if i["family"] in DEFAULT_INTERNATIONALS}
        self.internationals.update()
        self._league_changed()
        self._role_changed()

    def _editions(self):
        lg = self._by_family.get(self.league.value()) or {}
        return {e["id"]: e for e in lg.get("editions", [])}

    def _league_changed(self):
        eds = self._editions()
        self.season.display = lambda eid: eds[eid]["label"] if eid in eds else eid
        ids = sorted(eds, key=lambda e: eds[e]["season"])
        self.season.set_options(ids)
        self.season.set_value(ids[-1] if ids else "")
        self._season_changed()

    def _season_changed(self):
        ed = self._editions().get(self.season.value()) or {}
        teams = sorted(ed.get("teams", []), key=lambda t: t["name"])
        names = {t["id"]: t["name"] for t in teams}
        self.club.display = lambda tid: names.get(tid, tid)
        self.club.set_options(list(names))
        if self.club.value() not in names:
            self.club.set_value(next(iter(names), ""))
        self.note.setText(f"{len(teams)} clubs. The world is copied from the data pack when the career starts: "
                          "later data updates don't change it.")

    def _role_changed(self):
        role = self.role.value()
        self.club.setEnabled(role != "national")
        self.nation.setEnabled(role != "club")

    # ── start ────────────────────────────────────────────────────────────
    def _start(self):
        role = self.role.value()
        if role != "national" and not self.club.value():
            return
        if role != "club" and not self.nation.value():
            return
        setup = {"name": (self.name.value() or "").strip() or "My career", "role": role,
                 "league": self.season.value(), "club": None if role == "national" else self.club.value(),
                 "nation": None if role == "club" else self.nation.value(),
                 "internationals": sorted(self.internationals.on), "squads": self.squads.value(),
                 "preset": self.preset.value()}
        self.start_btn.setEnabled(False)
        QApplication.setOverrideCursor(Qt.WaitCursor)

        def build():
            try:
                session = CareerSession.new(self.ds, setup)
            except Exception as e:
                log.exception("creating career %s", setup)
                QApplication.restoreOverrideCursor()
                self.start_btn.setEnabled(True)
                ConfirmDialog(self, "Can't start this career", str(e), [("OK", "primary", "ok")],
                              lambda _r: None, cancel_role="ok")
                return
            QApplication.restoreOverrideCursor()
            self.start_btn.setEnabled(True)
            self.on_created(session)
        QTimer.singleShot(30, build)
