"""
screens/career/setup.py — A new career.

  Competition (a league, or the World League) · Season · Role (club, both,
  nation) · Club · Nation · Difficulty · Can be sacked
  World League: a club only, from Division 3; Stars move up

Any season from the league's first to next year: a club without data that
season plays with its latest earlier squad and kit. START builds the world
(copied from the data pack, never changed) and opens it.
"""
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout, QWidget

from app.career import world, worldleague
from app.career.data import wrap
from app.career.session import CareerSession
from app.screen_base import Screen
from shared.log import get_logger
from ui.broadcast import Card, HintBar, page_header
from ui.editor_kit import ChoiceField, ConfirmDialog, FieldGrid, SegmentField, compact_button
from ui.theme import ACCENT, BG_PAGE, BTN_HEIGHT

log = get_logger(__name__)

ROLES = {"club": "Club", "both": "Club + nation", "national": "Nation"}
DIFFICULTY = {"relaxed": "Easy", "standard": "Normal", "hardcore": "Hard"}
YES_NO = {"yes": "Yes", "no": "No"}
WORLD_LEAGUE = "world_league"


def season_label(s):
    return f"{int(s) - 1}-{str(s)[-2:]}"


class CareerSetupScreen(Screen):
    def __init__(self, ds, on_back, on_created):
        super().__init__(on_back=on_back)
        self.ds = ds
        self.on_created = on_created
        self._leagues = []
        self._by_family = {}
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(page_header("New career", on_back=self.on_back_cb))
        body = QWidget()
        body.setObjectName("careerSetup")
        body.setStyleSheet(f"QWidget#careerSetup {{ background: {BG_PAGE}; }}")
        bl = QHBoxLayout(body)
        bl.setContentsMargins(80, 28, 80, 24)
        card = Card(stripe=ACCENT)
        card.setMaximumWidth(860)
        cv = QVBoxLayout(card)
        cv.setContentsMargins(28, 22, 28, 22)
        cv.setSpacing(14)
        self.role = SegmentField("Role", list(ROLES), display=ROLES.get)
        self.role.set_value("club")
        self.league = ChoiceField("Competition", allow_blank=False)
        self.season = ChoiceField("Season", allow_blank=False)
        self.season.display = season_label
        self.club = ChoiceField("Club", allow_blank=False)
        self.nation = ChoiceField("Nation", allow_blank=False)
        self.preset = SegmentField("Difficulty", list(DIFFICULTY), display=DIFFICULTY.get)
        self.preset.set_value("standard")
        self.stars = SegmentField("Stars move up", list(YES_NO), display=YES_NO.get)
        self.stars.set_value("yes")
        self.sack = SegmentField("Can be sacked", list(YES_NO), display=YES_NO.get)
        self.sack.set_value("yes")
        self.grid = FieldGrid(columns=1)
        for f in (self.league, self.season, self.role, self.club, self.nation, self.preset, self.stars, self.sack):
            self.grid.add(f)
            self.focus.register(f)
        self.grid.align_labels()
        cv.addWidget(self.grid)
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

        # Easy never sacks you, unless you say so
        self.preset.edited.connect(lambda v: self.sack.set_value("no" if self.preset.value() == "relaxed" else "yes"))

    # ── data ─────────────────────────────────────────────────────────────
    @property
    def world_league(self):
        return self.league.value() == WORLD_LEAGUE

    def on_show(self):
        super().on_show()
        if not self._leagues:
            self._load()

    def _load(self):
        data = wrap(self.ds)
        self._leagues = world.leagues(data)
        self._nations = data.nations()
        self._by_family = by_family = {lg["family"]: lg for lg in self._leagues}
        wl_seasons = worldleague.seasons(data)
        if wl_seasons:
            by_family[WORLD_LEAGUE] = {"family": WORLD_LEAGUE, "name": "World League", "seasons": wl_seasons,
                                       "editions": [{"season": "2024"}] if "2024" in wl_seasons else []}
        self.league.display = lambda fam: by_family[fam]["name"] if fam in by_family else fam
        self.league.set_options(sorted(by_family, key=lambda f: (f != WORLD_LEAGUE, by_family[f]["name"])))
        self.league.set_value(next((f for f, lg in by_family.items() if lg["name"].startswith("Top 14")),
                                   next(iter(by_family), "")))
        self.nation.display = lambda nid: self._nations.get(nid, nid)
        self.nation.set_options(sorted(self._nations, key=lambda n: self._nations[n]))
        self.nation.set_value(next((k for k, v in self._nations.items() if v == "France"),
                                   next(iter(self._nations), "")))
        self._league_changed()

    def _league_changed(self):
        lg = self._by_family.get(self.league.value()) or {}
        seasons = list(reversed(lg.get("seasons", [])))
        self.season.set_options(seasons)
        if self.season.value() not in seasons:
            data_seasons = [e["season"] for e in lg.get("editions", [])]
            self.season.set_value(max(data_seasons, key=int) if data_seasons else (seasons[0] if seasons else ""))
        self._season_changed()
        self._role_changed()

    def _season_changed(self):
        data = wrap(self.ds)
        if self.world_league:
            teams = [{"id": r["id"], "name": r["name"]} for r in worldleague.clubs_for(data, self.season.value())]
        else:
            teams = world.teams_for(data, self.league.value(), self.season.value())
        teams = sorted(teams, key=lambda t: t["name"])
        names = {t["id"]: t["name"] for t in teams}
        self.club.display = lambda tid: names.get(tid, tid)
        self.club.set_options(list(names))
        if self.club.value() not in names:
            self.club.set_value(next(iter(names), ""))

    def _role_changed(self):
        wl, role = self.world_league, self.role.value()
        self.role.setVisible(not wl)
        self.club.setVisible(wl or role != "national")
        self.nation.setVisible(not wl and role != "club")
        self.stars.setVisible(wl)
        self.sack.setVisible(wl or role != "national")

    # ── start ────────────────────────────────────────────────────────────
    def _start(self):
        season = self.season.value()
        wl = self.world_league
        role = "club" if wl else self.role.value()
        club = None if role == "national" else self.club.value()
        nation = None if role == "club" else self.nation.value()
        if not (club or nation):
            return
        who = self.club.display(club) if club else self._nations.get(nation, "")
        setup = {"name": f"{who} {season_label(season)}", "role": role, "league_family": self.league.value(),
                 "start_season": season, "club": club, "nation": nation, "preset": self.preset.value(),
                 "sackable": self.sack.value() == "yes"}
        if wl:
            setup.update(mode="world_league", star_draft=self.stars.value() == "yes")
        self.start_btn.setEnabled(False)
        QApplication.setOverrideCursor(Qt.WaitCursor)

        def build():
            try:
                session = CareerSession.new(self.ds, setup)
            except Exception as e:
                log.exception("creating career %s", setup)
                QApplication.restoreOverrideCursor()
                self.start_btn.setEnabled(True)
                ConfirmDialog(self, "Can't start", str(e), [("OK", "primary", "ok")],
                              lambda _r: None, cancel_role="ok")
                return
            QApplication.restoreOverrideCursor()
            self.start_btn.setEnabled(True)
            self.on_created(session)
        QTimer.singleShot(30, build)
