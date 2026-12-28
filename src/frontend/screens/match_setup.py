"""
screens/match_setup.py — Match Setup screen (broadcast redesign)
====================================================================
Replaces team_selection.py's TeamSelectionWidget. Three columns — home /
match / away — built on MatchConfig/DataStore instead of QComboBox state.
The backend contract (_build_match_data) is unchanged: see
app/match_data_builder.py, ported verbatim.
"""
import os
import random
import threading
from copy import deepcopy

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QBoxLayout, QLabel, QStackedWidget, QFrame,
    QScrollArea,
)
from PyQt5.QtGui import QPixmap, QFont
from PyQt5.QtCore import (
    Qt, QPoint, QRect, QEasingCurve, QPropertyAnimation, QParallelAnimationGroup, QTimer,
)

from backend import game_specific_variables as gsv
from backend.mod_utils import stock_head_path
from shared.config import config
from shared import kit_files
from shared.user_prefs import user_prefs
from app.screen_base import Screen
from app.input import Action, KEYMAP
from app.state import DataStore, MatchConfig, TeamSlot, controllers_for
from app import difficulty, matchday
from app import variants as V
from app.match_data_builder import build_match_data, squad_size
from app.game_data import (
    SNOW_ENVIRONMENTS, WEATHER, WINTER_PITCHES, WIND_POWER_NAMES, frontend_logo, random_wind,
    weather_choices,
)
from app.season import nearest_season, season_label
from app.shell import present
from app.team_browse import DEFAULT_STYLE, STYLE_IDS, TeamIndex, group_label, info_group
from ui import StyledButton
from ui.player_stage import KitStage, _try_load_model
from ui.dropdown import DropdownRow
from ui.controller_board import KBD, ControllerBoard
from ui.atmosphere import AtmosphereWidget
from ui.kickoff_transition import KickoffTransition, WALKOFF_MS
from ui.side_panel import SidePanelSlide
from ui.pixmap_utils import fit_pixmap
from ui.broadcast import (
    Card, SelectorRow, TeamNamePicker, GroupPicker, HintBar,
    page_header, eyebrow_label, display_label, scroll_wrap,
)
from ui import stock_screens
from ui.theme import (
    STOCK,
    BG_SOLID,
    BG_PANEL, BORDER,
    ACCENT, HOME_TINT, AWAY_TINT,
    FG_MUTED, BTN_HEIGHT, EXPERT,
)
from screens.squad_editor import SquadEditorScreen


# Degrees each column's 3D player turns toward the centre by default —
# home turns right, away turns left, so they read as facing off rather
# than each looking straight out of the screen.
FACE_YAW = 18.0

ADVANCED_PANEL_W = 520   # slide-over width; also its travel (see ui/side_panel.py)


from shared.log import get_logger

log = get_logger(__name__)


def _load_crest(path: str) -> QPixmap:
    """Full-resolution crest — scaled to the card's current crest box by
    TeamColumn, which sizes it as a share of card height."""
    if path and os.path.exists(path):
        pix = QPixmap(path)
        if not pix.isNull():
            return pix
    return QPixmap()


# The two 3D mannequins are drawn from this pool every time the match setup
# screen opens (see MatchSetupScreen.on_show) instead of always wearing the
# same generic head, so the preview reads as two different players each
# time rather than a fixed pair. Each entry is (face_id, bare-hand skin.fsh
# entry) — face_id is a `playermanager.xml` location value with a
# confirmed skin="1..4" tag, and the tone was verified by decoding the
# actual face texture, not just trusting the tag: one or two real players
# per stock tone (light, light-medium, dark-medium, dark). One light and
# one dark entry also carry a scrum cap (medhairstyle="SCR" in the same
# file), confirmed by rendering — headgear isn't limited to either tone.
MANNEQUIN_POOL = [
    (5535,   "wksk"),   # Ignacio Lobbe        — light, scrum cap
    (4966,   "wksk"),   # Andrew Farrell       — light, no headgear
    (24221,  "lmsk"),   # Chris Masoe          — light-medium
    (16343,  "dmsk"),   # Jonah Lomu           — dark-medium
    (21963,  "dksk"),   # Ayoola Erinle        — dark, no headgear
    (41105,  "dksk"),   # location 41105       — dark, scrum cap
]


class TeamColumn(QWidget):
    """One team card, laid out in three bands: identity (season/competition
    pickers, crest, name), kit (stage + selector), actions (edit squad).
    Crest and kit stage are sized as a share of the card height —
    CREST_SHARE / KIT_SHARE — so the proportions hold at any window size."""

    CREST_SHARE = 0.20
    KIT_SHARE = 0.40   # crest and name share a line, so the kit gets the rest
    MIN_STAGE = 90

    def __init__(self, side, tint, screen, parent=None):
        super().__init__(parent)
        self.side = side           # "home" | "away"
        self._head_path = None
        self._skin_entry = None
        self.tint = tint
        self.screen = screen       # back-reference to MatchSetupScreen (data + callbacks)

        # This wrapper is a bare QWidget around the card, normally fully
        # hidden behind it — but the app-wide stylesheet paints every
        # unscoped QWidget with a background, and the kickoff sequence now
        # fades the CARD's own fill to nothing (Card.bg_opacity) so the
        # player stays opaque while the box disappears. Without scoping
        # this wrapper too, that reveals not the atmosphere behind it but
        # this widget's own flat inherited fill — a second, harder-edged
        # box exactly the size of the card, right where the first one used
        # to be.
        self.setObjectName(f"teamColumn{side}")
        self.setStyleSheet(f"QWidget#{self.objectName()} {{ background: transparent; }}")

        self.card = Card(stripe=tint, translucent=True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.card)

        v = QVBoxLayout(self.card)
        v.setContentsMargins(22, 16, 22, 16)
        v.setSpacing(8)

        # Everything but the 3D stage lives in these two wrapper widgets, so
        # the kickoff sequence can fade "all UI except the players" in one
        # shot per wrapper instead of chasing individual widgets.
        self._chrome_top = QWidget()
        self._chrome_bottom = QWidget()
        # Plain QWidgets pick up the app-wide QSS background (BG_BASE),
        # which is darker than the card and shows as a band over it.
        for i, w in enumerate((self._chrome_top, self._chrome_bottom)):
            w.setObjectName(f"chrome{side}{i}")
            w.setStyleSheet(f"QWidget#{w.objectName()} {{ background: transparent; }}")
        chrome_top_v = QVBoxLayout(self._chrome_top)
        chrome_top_v.setContentsMargins(0, 0, 0, 0)
        chrome_top_v.setSpacing(8)
        chrome_bottom_v = QVBoxLayout(self._chrome_bottom)
        chrome_bottom_v.setContentsMargins(0, 0, 0, 0)
        chrome_bottom_v.setSpacing(8)

        # ── band 1: identity ────────────────────────────────────────────
        # Side label left, the two pickers grouped together on the right so
        # neither sits above the crest.
        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        top_row.addWidget(eyebrow_label(side, color=tint, size=13), alignment=Qt.AlignVCenter)
        top_row.addStretch(1)

        self.season_row = SelectorRow("season", compact=True)
        self.season_row.set_values(screen.ds.seasons())
        self.season_row._display = season_label
        self.season_row.setMinimumWidth(150)
        self.season_row.setMaximumWidth(190)
        self.season_row.changed.connect(self._on_season_row_changed)
        screen.focus.register(self.season_row)
        top_row.addWidget(self.season_row)

        # Filters this column's own team list to one group (international
        # sides vs. French clubs, etc.) — not a tournament/branding picker;
        # see _reload_teams / _reload_teams_for_category.
        self.category_row = SelectorRow("group", display=group_label, compact=True)
        self.category_row.setMinimumWidth(150)
        self.category_row.setMaximumWidth(184)
        self.category_row.changed.connect(self._on_category_row_changed)
        screen.focus.register(self.category_row)
        top_row.addWidget(self.category_row)

        # The groups picker (Settings > Quick Match Picker): the team's
        # group, cycled like the team (app/team_browse.py). Right above the
        # team's name, in its column, so the two pickers line up.
        self.index = TeamIndex(screen.ds)
        self.group_picker = GroupPicker(display=group_label)
        self.group_picker.changed.connect(self._on_group_changed)
        screen.focus.register(self.group_picker)
        self.group_picker.hide()

        chrome_top_v.addLayout(top_row)
        chrome_top_v.addStretch(1)

        # Crest and name share one line. Away mirrors home (name left,
        # crest right) rather than repeating the same order, so the two
        # cards read as a symmetric pair either side of the middle column.
        ident_row = QHBoxLayout()
        ident_row.setSpacing(16)

        self.crest_lbl = QLabel()
        self.crest_lbl.setFixedSize(132, 132)
        self.crest_lbl.setAlignment(Qt.AlignCenter)
        self.crest_lbl.setStyleSheet("background: transparent;")

        self.name_picker = TeamNamePicker(
            display=lambda tid: self._info_for(tid).get("name", tid),
            subtitle=self._team_subtitle,
        )
        self.name_picker.changed.connect(self._on_team_changed)
        screen.focus.register(self.name_picker)

        # The groups picker: only the team's own seasons, right under its
        # name (same column, so it centres on the name, not the card), always
        # from a dropdown list.
        self.style = "classic"   # built as classic; set_style switches
        self.season_row2 = SelectorRow("season", compact=True)
        self.season_row2._display = season_label
        self.season_row2.set_force_popup(True)
        self.season_row2.set_inline(True)
        self.season_row2.setMinimumWidth(240)
        self.season_row2.setMaximumWidth(260)
        self.season_row2.changed.connect(self._on_season_widget_changed)
        self.season_row2.hide()
        screen.focus.register(self.season_row2)
        name_col = QVBoxLayout()
        name_col.setSpacing(4)
        name_col.addWidget(self.group_picker)
        name_col.addWidget(self.name_picker)
        name_col.addWidget(self.season_row2, alignment=Qt.AlignHCenter)
        name_col.addStretch(1)

        if side == "home":
            ident_row.addWidget(self.crest_lbl, alignment=Qt.AlignVCenter)
            ident_row.addLayout(name_col, stretch=1)
        else:
            ident_row.addLayout(name_col, stretch=1)
            ident_row.addWidget(self.crest_lbl, alignment=Qt.AlignVCenter)

        chrome_top_v.addLayout(ident_row)

        chrome_top_v.addStretch(1)

        rule = QFrame()
        rule.setFixedHeight(1)
        rule.setStyleSheet(f"background: {BORDER}; border: none;")
        chrome_top_v.addWidget(rule)
        chrome_top_v.addSpacing(2)

        v.addWidget(self._chrome_top)

        # ── band 2: kit — the one thing that survives the kickoff fade ──
        # Angled slightly toward the centre — two players both staring
        # dead ahead read as posing for separate ID photos, not lining up
        # across from each other. Positive yaw turns the model to face
        # screen-right, negative screen-left (see FACE_YAW).
        self.stage = KitStage(default_yaw=FACE_YAW if side == "home" else -FACE_YAW)
        self.stage.setFixedHeight(196)
        v.addWidget(self.stage)

        self.kit_row = SelectorRow("kit", compact=True)
        # Home/away is a 2-3 item list — always cycle with < / >, never the
        # popup, regardless of the dropdown_menus preference.
        self.kit_row.set_force_arrows(True)
        self.kit_row.changed.connect(self._on_kit_changed)
        screen.focus.register(self.kit_row)
        chrome_bottom_v.addWidget(self.kit_row)

        # Variants of the picked kit itself (a tournament patch…) — only
        # shown when that kit has one. The squad variant is picked in the
        # squad editor, independently.
        self.kit_variant_row = SelectorRow("variant", display=self._kit_variant_label,
                                           compact=True)
        self.kit_variant_row.set_force_arrows(True)
        self.kit_variant_row.changed.connect(self._on_kit_variant_changed)
        screen.focus.register(self.kit_variant_row)
        # Under the kit row, its space kept while hidden: a team with a
        # variant would otherwise push the crest, name and kit up.
        keep = self.kit_variant_row.sizePolicy()
        keep.setRetainSizeWhenHidden(True)
        self.kit_variant_row.setSizePolicy(keep)
        chrome_bottom_v.addWidget(self.kit_variant_row)
        self.kit_variant_row.hide()
        # The variant last picked by hand: kept while switching kits, so
        # home → away → home with a World Cup patch keeps the patch.
        self._wanted_kit_variant = ""

        chrome_bottom_v.addStretch(1)

        # ── band 3: actions ─────────────────────────────────────────────
        self.edit_squad_btn = StyledButton("EDIT SQUAD", "neutral")
        self.edit_squad_btn.setMinimumHeight(BTN_HEIGHT)
        self.edit_squad_btn.clicked.connect(lambda: screen.open_squad_editor(side))
        screen.focus.register(self.edit_squad_btn)
        chrome_bottom_v.addWidget(self.edit_squad_btn)

        v.addWidget(self._chrome_bottom)

        self._kit_cache = {}
        self._crest_src = QPixmap()
        self._crest_size = 132

    # ── proportional sizing ──────────────────────────────────────────────
    def _card_height(self):
        """The height the card has to fill: the screen's body (so a short
        window shrinks the crest and kit instead of scrolling), else its own."""
        avail = getattr(self.screen, "card_height", None)
        h = avail() if callable(avail) else 0
        return h if h > 0 else self.card.height()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_height()

    def fit_height(self):
        h = self._card_height()
        if STOCK:
            if hasattr(self, "pitch"):
                stock_screens.fit_column(self, h)
            return
        if h <= 0:
            return
        crest = max(64, int(h * self.CREST_SHARE))
        if crest != self._crest_size:
            self._crest_size = crest
            self.crest_lbl.setFixedSize(crest, crest)
            self._apply_crest()
        self._apply_stage_height()

    def restore_stage(self):
        """Puts the stage back between the two chrome wrappers after the
        kickoff sequence reparented it."""
        if STOCK:
            self.stage.setParent(self.pitch)
            stock_screens.place_players(self)
            self.stage.show()
            return
        self.card.layout().insertWidget(1, self.stage)
        self._apply_stage_height()

    def _apply_stage_height(self):
        """Restores the stage's card-proportional fixed height — needed
        after the kickoff sequence relaxes it to animate the stage's
        geometry freely, then reparents it back into the card."""
        h = self._card_height()
        if h > 0:
            # its share, but never more than what the rest of the card leaves
            m = self.card.layout().contentsMargins()
            chrome = (self._chrome_top.minimumSizeHint().height()
                      + self._chrome_bottom.minimumSizeHint().height()
                      + m.top() + m.bottom() + 2 * self.card.layout().spacing())
            self.stage.setFixedHeight(max(self.MIN_STAGE, min(int(h * self.KIT_SHARE), h - chrome)))

    def _apply_crest(self):
        if self._crest_src.isNull():
            return
        self.crest_lbl.setPixmap(fit_pixmap(self._crest_src, self._crest_size))

    # ── the groups picker (app/team_browse.py) ─────────────────────────────
    def _info_for(self, tid):
        """The team's block of the slot's season, the latest it has when it
        has no such season (a team list spans seasons in the new styles)."""
        seasons = self.screen.ds.teams.get(tid) or {}
        block = seasons.get(self._season())
        return block if block is not None else (seasons[max(seasons)] if seasons else {})

    def _team_subtitle(self, tid):
        """Under the team's name: its group (classic); nothing in the
        groups picker, where the group is said above."""
        if self.style == "groups":
            return ""
        return group_label(info_group(self._info_for(tid)))

    def set_style(self, style):
        """Switch how this card picks its team (see app/team_browse.STYLES),
        keeping the team and season it shows."""
        style = style if style in STYLE_IDS else DEFAULT_STYLE
        before, self.style = self.style, style
        classic = style == "classic"
        self.season_row.setVisible(classic)
        self.category_row.setVisible(classic)
        self.group_picker.setVisible(not classic)
        self.season_row2.setVisible(not classic)
        # no subtitle under the name in the groups picker: no room kept for it
        if STOCK:
            self.fit_height()
        else:
            self.name_picker.setFixedHeight(78 if classic else 54)
        slot = self._slot()
        if before == style or not slot.team_id:
            self.name_picker.update()
            return
        if classic:
            self._sync_classic()
        else:
            self._adopt_team(slot.team_id, season=slot.season)

    def _sync_classic(self):
        """The classic rows (season, category, team list) shown for the slot's
        current team and season, nothing reloaded."""
        ds, slot = self.screen.ds, self._slot()
        idx = self.season_row.index_of(slot.season)
        self.season_row.set_index(idx if idx is not None else 0)
        cats = ds.categories_for(slot.season) if slot.season else []
        cat = info_group(self._info_for(slot.team_id))
        self.category_row.set_values(cats, index=cats.index(cat) if cat in cats else 0)
        teams = ds.teams_for(slot.season, self.category_row.current()) if cats else {}
        ids = sorted(teams, key=lambda t: teams[t]["name"])
        self.name_picker.set_values(ids, index=ids.index(slot.team_id) if slot.team_id in ids else 0)

    def _adopt_team(self, tid, season=None):
        """Make `tid` the card's team in the groups picker: its season is
        `season`, else the one showing if the team has it, else the nearest
        it has. Reloads the card."""
        slot = self._slot()
        have = self.index.seasons(tid)
        if not have:
            return
        wanted = season or slot.season
        new = nearest_season(have, wanted) if wanted else have[-1]
        slot.team_id, slot.season, slot.variant = tid, new, ""
        group = self.index.group(tid)
        groups = self.index.groups()
        self.group_picker.set_values(groups, index=groups.index(group))
        teams = self.index.in_group(group)
        self.name_picker.set_values(teams, index=teams.index(tid))
        # oldest first, the order the seasons were played in
        self.season_row2.set_values(have, index=have.index(new))
        self._load_team()
        self.name_picker.update()

    def _on_group_changed(self):
        """Another group: its first team, on the season showing or the
        nearest it has."""
        teams = self.index.in_group(self.group_picker.current())
        if teams:
            self._adopt_team(teams[0])

    def _on_season_widget_changed(self):
        if self.style == "classic":
            return
        season = self.season_row2.current()
        slot = self._slot()
        if not season or season == slot.season:
            return
        slot.season, slot.variant = season, ""
        self._load_team()
        self.name_picker.update()

    def pick(self):
        """(team id, season, kit key) shown, for swapping sides."""
        slot = self._slot()
        return slot.team_id, slot.season, self.kit_row.current()

    def set_pick(self, tid, season, kit):
        if not tid:
            return
        self._adopt_team(tid, season=season)
        idx = self.kit_row.index_of(kit)
        if idx is not None:
            self.kit_row.set_index(idx)
            self._on_kit_changed()

    # ── state plumbing ───────────────────────────────────────────────────
    def _slot(self) -> TeamSlot:
        return self.screen.cfg.home if self.side == "home" else self.screen.cfg.away

    def _season(self):
        return self._slot().season or (self.screen.ds.seasons() or [""])[-1]

    def init_random(self, season, category, avoid=None, among=None):
        """Startup only: force the SAME randomly-picked season and category
        on both columns, so home/away start in sync (an international vs.
        international opener, not a country vs. a club) — each stays
        independently editable afterward. `avoid` is the other column's
        team, so the two sides never open on the same team; `among`, when
        given, the teams the pick is made from."""
        idx = self.season_row.index_of(season)
        self.season_row.set_index(idx if idx is not None else 0)
        self._slot().season = season
        cats = self.screen.ds.categories_for(season) if season else []
        cat_idx = cats.index(category) if category in cats else 0
        self.category_row.set_values(cats, index=cat_idx)
        self._reload_teams_for_category(pick_random=True, avoid=avoid, among=among)

    def _reload_teams(self, season, pick_random, avoid=None):
        """Season changed — refill the category list for the new season
        (keeping the current category if it still exists there, same as
        the team preservation below), then refill the team list from it."""
        ds = self.screen.ds
        slot = self._slot()
        slot.season = season
        cats = ds.categories_for(season) if season else []
        prev_cat = self.category_row.current()
        if pick_random or prev_cat not in cats:
            cat_idx = random.randrange(len(cats)) if cats else 0
        else:
            cat_idx = cats.index(prev_cat)
        self.category_row.set_values(cats, index=cat_idx)
        self._reload_teams_for_category(pick_random, avoid=avoid)

    def _reload_teams_for_category(self, pick_random, avoid=None, among=None):
        ds = self.screen.ds
        slot = self._slot()
        season = slot.season
        category = self.category_row.current()
        teams = ds.teams_for(season, category) if season and category else {}
        team_ids = sorted(teams.keys(), key=lambda tid: teams[tid]["name"])
        if not team_ids:
            self.name_picker.set_values([])
            self.crest_lbl.clear()
            return
        prev = slot.team_id
        if pick_random or prev not in team_ids:
            pool = [t for t in team_ids if among is None or t in among] or team_ids
            choices = [t for t in pool if t != avoid] or pool
            idx = team_ids.index(random.choice(choices))
        else:
            idx = team_ids.index(prev)
        self.name_picker.set_values(team_ids, index=idx)
        self._on_team_changed()

    def _on_category_row_changed(self):
        self._reload_teams_for_category(pick_random=False)

    def _on_season_row_changed(self):
        self._reload_teams(self.season_row.current(), pick_random=False)

    def _stored_kit(self):
        """The picked kit as stored (with its "variants")."""
        return self._slot().kits(self.screen.ds).get(self.kit_row.current() or "", {})

    def _kit_variant_label(self, vid):
        return V.kit_variant_label(self._stored_kit(), vid)

    def _sync_kit_variants(self):
        """Refill the variant row for the picked kit; hidden without any."""
        ids = V.kit_variant_ids(self._stored_kit())
        values = [""] + ids
        want = self._wanted_kit_variant if self._wanted_kit_variant in ids else ""
        self.kit_variant_row.set_values(values, index=values.index(want))
        self.kit_variant_row.setVisible(bool(ids))

    def _on_kit_changed(self):
        self._sync_kit_variants()
        self._refresh_kit_preview()

    def _on_kit_variant_changed(self):
        self._wanted_kit_variant = self.kit_variant_row.current() or ""
        self._refresh_kit_preview()

    def _on_team_changed(self):
        """Team picked: back to its default squad (a competition squad is
        picked in the squad editor), then load it."""
        slot = self._slot()
        tid = self.name_picker.current()
        if self.style != "classic":
            if tid:
                self._adopt_team(tid)
            return
        slot.team_id = tid
        slot.variant = ""
        if not tid:
            return
        self._load_team()

    def _load_crest(self):
        ds = self.screen.ds
        slot = self._slot()
        info = slot.info(ds)
        crest_path = os.path.join(ds.teams_folder_path.get(slot.team_id, ""),
                                   frontend_logo(info))
        self._crest_src = _load_crest(crest_path)
        if not self._crest_src.isNull():
            self._apply_crest()
        else:
            self.crest_lbl.clear()
            self.crest_lbl.setText("NO CREST")
            self.crest_lbl.setStyleSheet(f"color: {FG_MUTED}; background: transparent;")

    def _load_team(self):
        ds = self.screen.ds
        slot = self._slot()
        self._load_crest()
        slot.lineup = ds.get_lineup(slot.team_id, slot.season, slot.variant)
        slot.players = ds.get_players(slot.lineup.get("players_id", []), slot.season)

        # Home side opens on its home kit, away side on its away kit —
        # the usual pairing, and it stops both sides showing the same
        # strip. Falls back to the first kit when a side isn't named.
        kit_keys = list(slot.kits(ds)) or ["default"]
        preferred = "home" if self.side == "home" else "away"
        kit_index = kit_keys.index(preferred) if preferred in kit_keys else 0
        self.kit_row.set_values(kit_keys, index=kit_index)
        self._wanted_kit_variant = ""
        self._sync_kit_variants()
        self._refresh_kit_preview()
        self.screen.on_team_changed(self.side)

    def refresh_from_data(self, team_changed, players_changed):
        """The data under this card changed (see MatchSetupScreen.
        _apply_data_changes). Its team edited: reload it, on the same kit
        when it still has it; deleted (or no longer playable): the next one
        in its list. Players edited: the squad's records read again."""
        ds, slot = self.screen.ds, self._slot()
        if not slot.team_id:
            return
        if slot.team_id not in ds.teams or slot.season not in ds.teams[slot.team_id]:
            if self.style == "classic":
                self._reload_teams(self._season(), pick_random=False)
            else:
                self._on_group_changed()
            return
        if team_changed:
            kit, variant = self.kit_row.current(), slot.variant
            if self.style == "classic":
                self._sync_classic()
            else:
                groups = self.index.groups()
                group = self.index.group(slot.team_id)
                self.group_picker.set_values(groups, index=groups.index(group))
                teams = self.index.in_group(group)
                self.name_picker.set_values(teams, index=teams.index(slot.team_id))
            if variant not in [""] + ds.variants_of(slot.team_id, slot.season):
                variant = ""
            slot.variant = variant
            self._load_team()
            idx = self.kit_row.index_of(kit)
            if idx is not None and kit != self.kit_row.current():
                self.kit_row.set_index(idx)
                self._on_kit_changed()
            self.name_picker.update()
        elif players_changed:
            slot.players = ds.get_players(slot.lineup.get("players_id", []), slot.season)

    def set_mannequin(self, face_id, skin_entry):
        """Which stock head/skin the 3D preview's player wears — picked by
        MatchSetupScreen.on_show from MANNEQUIN_POOL, not stored per-column,
        so a screen re-open re-rolls it. Doesn't refresh the stage itself;
        the caller does that once both columns are set."""
        self._head_path = stock_head_path(face_id, os.path.join(config.temp_directory, "stock_heads"))
        self._skin_entry = skin_entry

    def _kit_files(self):
        """(kit dict, front kit path, back-panel path) of the selected kit."""
        ds = self.screen.ds
        slot = self._slot()
        self._apply_kit_choice()
        kit = slot.kit(ds)
        team_root = ds.teams_folder_path.get(slot.team_id, "")
        # backKitFile is the shirt's own back panel ("jbck") — without it that
        # panel falls back to plain white. It ships as a %-pattern, one image
        # per shirt number (a strip, or home_back_1.png, ...); "1" stands in
        # since this preview isn't tied to a specific player.
        kit_source = os.path.join(team_root, kit.get("frontKitFile", "")) if kit else ""
        back_pattern = kit.get("backKitFile", "") if kit else ""
        back_source = kit_files.back_file(os.path.join(team_root, back_pattern)) if back_pattern else ""
        return kit, kit_source, back_source

    def _apply_kit_choice(self):
        """Store the kit and variant rows' picks on the slot; returns the
        kit key."""
        slot = self._slot()
        key = self.kit_row.current() or ""
        keys = list(slot.kits(self.screen.ds))
        slot.kit_index = keys.index(key) if key in keys else 0
        slot.kit_variant = (self.kit_variant_row.current() or "") \
            if self.kit_variant_row.has_values() else ""
        return key

    def kit_model_args(self):
        """The (args, kwargs) `_try_load_model` gets for this column's kit, or
        None with no team picked — lets a worker thread decode the same
        textures ahead of time (see MatchSetupScreen._start_preload)."""
        slot = self._slot()
        if not slot.team_id or not slot.season:
            return None
        kit, kit_source, back_source = self._kit_files()
        return ((kit_source, back_source, kit.get("model3d") if kit else None),
                {"head_path": self._head_path, "skin_entry": self._skin_entry})

    def _refresh_kit_preview(self):
        ds = self.screen.ds
        slot = self._slot()
        if not slot.team_id or not slot.season:
            self.stage.set_placeholder()
            return
        key = self._apply_kit_choice()
        kit = slot.kit(ds)
        team_root = ds.teams_folder_path.get(slot.team_id, "")
        fp = os.path.join(team_root, kit.get("previewFile", ""))
        cache_key = (slot.team_id, slot.season, slot.kit_variant, key)
        if cache_key not in self._kit_cache:
            self._kit_cache[cache_key] = QPixmap(fp) if os.path.exists(fp) else None
        pix = self._kit_cache[cache_key]

        # The 3D kit textures are separate assets from the flat preview image
        # (usually PNGs, occasionally real .big/.fsh) that KitStage loads
        # directly.
        _, kit_source, back_source = self._kit_files()
        self.stage.update_kit(pix if pix and not pix.isNull() else None, kit_source, back_source,
                              kit.get("model3d") if kit else None,
                              head_path=self._head_path, skin_entry=self._skin_entry,
                              load_3d=not self.screen._defer_3d)


class MatchSetupScreen(KickoffTransition, Screen):
    _auto_pitch = None      # the pitch _default_pitch last picked (_sync_pitch_choices)

    def __init__(self, ds: DataStore, on_back, on_play_begin, on_play_reveal, on_edit_squad,
                 on_edit_mission=None):
        super().__init__(on_back=on_back)
        # Building this screen must not load 3D models (~0.3 s cold, at
        # start-up, before anyone can see them): the columns show their flat
        # previews, a worker thread warms the texture/model caches, and the
        # first on_show does the (now cheap) 3D load.
        self._defer_3d = True
        self._first_show = True
        self._reroll = False             # see new_match
        # The user picked the stadium: changing teams no longer moves it
        # (_auto_select_home_stadium). A new quick match from the menu clears it.
        self._stadium_picked = False
        self.ds = ds
        self.cfg = MatchConfig()
        # Split in two so the backend can start working (file prep, the
        # game process itself) the instant Kick off is pressed, while the
        # loading screen itself only appears once the vanish/walk-off
        # animation finishes — see _start_kickoff_sequence.
        self.on_play_begin = on_play_begin
        self.on_play_reveal = on_play_reveal
        self.on_edit_squad = on_edit_squad
        # Only reachable from the advanced panel's own button, which only
        # exists when config.advanced_user is True — see
        # _build_advanced_panel. None (the container's default) is never
        # actually called: the button that would call it doesn't exist.
        self.on_edit_mission = on_edit_mission
        self._advanced_open = False
        self._kickoff_running = False
        self._toss = None              # the coin toss overlay while it runs
        self._picker_style = "classic"   # what the columns are built as
        self._build()
        self._init_devices()

        # Same random season/category for both teams at startup only — each
        # stays independently editable from here on (no centre linking).
        # Prefer a season that can actually field two different teams —
        # some seasons in the data only carry one, and opening on a team
        # against itself looks broken even though it's just thin data.
        # The pick is a (season, category) pair with at least two teams, so
        # home and away always come from the same competition and season
        # and are never the same team.
        self.roll_opening()
        self.on_team_changed("home")   # sync cfg.stadium from the initial pick
        self._apply_picker_style(first=True)

        # A kit edited in the team editor must not keep showing the cached
        # picture from before the save.
        self._stale_teams, self._stale_players = set(), False
        ds.events.team_changed.connect(self._on_team_data_changed)
        ds.events.team_removed.connect(self._on_team_data_changed)
        ds.events.player_changed.connect(self._on_player_data_changed)
        ds.events.player_removed.connect(self._on_player_data_changed)

        self._defer_3d = False
        self._pick_mannequins()
        self._start_preload()

    def roll_opening(self):
        """Two random, different teams of one season and one group."""
        seasons = self.ds.seasons()
        pools = {}
        for s in seasons:
            for c in self.ds.categories_for(s):
                if not c:
                    continue
                for tid in self.ds.teams_for(s, c):
                    pools.setdefault((s, c), []).append(tid)
        pools = {k: v for k, v in pools.items() if len(v) >= 2}
        among = None
        if pools:
            season, category = random.choice(list(pools))
            among = pools[(season, category)]
        else:
            season = random.choice(seasons) if seasons else None
            cats = self.ds.categories_for(season) if season else []
            category = random.choice(cats) if cats else None
        self.home_col.init_random(season, category, among=among)
        self.away_col.init_random(season, category, avoid=self.cfg.home.team_id, among=among)

    def _pick_mannequins(self):
        """Which two mannequins (of MANNEQUIN_POOL's 8) wear the kits — two
        distinct picks so home and away are never the same player."""
        home_pick, away_pick = random.sample(MANNEQUIN_POOL, 2)
        self.home_col.set_mannequin(*home_pick)
        self.away_col.set_mannequin(*away_pick)

    def _start_preload(self):
        """Decode the two opening kits' textures and models on a worker thread
        (PIL/numpy do most of it outside the GIL) so the first visit to this
        screen finds them in the caches. Only warms caches; nothing here
        touches Qt or GL."""
        if not user_prefs.player_3d_preview:
            return
        jobs = [args for args in (self.home_col.kit_model_args(), self.away_col.kit_model_args()) if args]
        if not jobs:
            return

        def work():
            for args, kwargs in jobs:
                try:
                    _try_load_model(*args, **kwargs)
                except Exception as e:      # a warm-up must never matter
                    log.warning(f"3D preview preload failed: {e}")

        self._preload_thread = threading.Thread(target=work, name="kit-preload", daemon=True)
        self._preload_thread.start()

    def prewarm(self):
        """Build the two 3D previews and render their first frame while the
        screen is still hidden, so opening it shows finished players instead of
        creating GL contexts and uploading textures on the click. Idle-time
        work: called shortly after start-up; a later call is a no-op (same kit,
        same mannequin — see KitStage.update_kit)."""
        if not user_prefs.player_3d_preview or self.isVisible():
            return
        thread = getattr(self, "_preload_thread", None)
        if thread is not None and thread.is_alive():
            QTimer.singleShot(150, self.prewarm)       # caches are still filling
            return
        for col in (self.home_col, self.away_col):
            col._refresh_kit_preview()
            view = col.stage.player_view
            if view is not None:
                view.render_first_frame()

    # ── Settings > Quick Match Picker ─────────────────────────────────────
    def _apply_picker_style(self, first=False):
        style = user_prefs.match_picker
        style = style if style in STYLE_IDS else DEFAULT_STYLE
        if style == self._picker_style and not first:
            return
        self._picker_style = style
        for col in (self.home_col, self.away_col):
            col.set_style(style)

    def new_match(self):
        """Opened from the main menu: the groups picker ("Category first")
        rolls a new random pair on the next show. Not on the first show,
        which keeps the pair rolled (and preloaded) at build time, nor on a
        return from the game or the squad editor, which keep their teams."""
        self._reroll = True
        self._stadium_picked = False

    def _maybe_reroll(self):
        reroll, self._reroll = self._reroll, False
        if reroll and not self._first_show and self._picker_style != "classic":
            self.roll_opening()
            self.on_team_changed("home")   # the stadium follows the home team

    def _on_team_data_changed(self, tid):
        """A team saved, created or deleted in the editors: the cards showing
        it reload (name, crest, kits, squad) — now if the screen is up, else
        when it next opens — so the edit shows without a restart."""
        for col in (self.home_col, self.away_col):
            col._kit_cache.clear()
        self._stale_teams.add(str(tid))
        if self.isVisible():
            self._apply_data_changes()

    def _on_player_data_changed(self, pid):
        self._stale_players = True
        if self.isVisible():
            self._apply_data_changes()

    def _apply_data_changes(self):
        teams, self._stale_teams = self._stale_teams, set()
        players, self._stale_players = self._stale_players, False
        for col in (self.home_col, self.away_col):
            col.refresh_from_data(col._slot().team_id in teams, players)

    def on_show(self):
        super().on_show()
        # Undoes a kickoff sequence that was interrupted (game exited back
        # to team selection before a rematch, say) — the cards need their
        # players and chrome back before anything else on this screen makes
        # sense again.
        self.reset_kickoff_visuals()
        self._apply_data_changes()     # teams / players edited meanwhile
        self._sync_stadium_list()      # stadiums switched on / off in the stadium editor
        self._sync_environment_choices()   # the stadium editor's environments / pitches
        self._sync_pitch_choices()
        self._sync_referees()          # the referee editor's changes
        self._apply_expert_mode()      # picks up a Settings toggle flipped meanwhile
        self._apply_picker_style()     # same, for Settings > Quick Match Picker
        self._maybe_reroll()
        self._apply_coin_toss_lock()   # same, for Settings > Coin Toss Before Match
        if difficulty.preferred() != self._preferred_difficulty:   # Settings > Preferred Difficulty
            self._preferred_difficulty = difficulty.preferred()
            self.difficulty_row.set_index(difficulty.LEVELS.index(self._preferred_difficulty))
            self.cfg.difficulty = self._preferred_difficulty
        # Settings > Wind: Advanced = a strength row, set to a random strength
        # each time the screen opens (the direction is always random);
        # Standard = no row, the game's own wind.
        self.squad_row.setVisible(user_prefs.squad_23)
        self._sync_squad_row()
        self.wind_power_row.setVisible(user_prefs.wind_mode == "advanced")
        self.wind_power_row.set_index(self.wind_power_row.index_of(random_wind(random)[0]))
        self._roof_calm = False
        self._sync_roof_wind()
        self._on_wind_changed()
        # Re-roll which two mannequins wear the kits each time the screen is
        # opened — except the first, which uses the ones already picked (and
        # preloaded) when the screen was built.
        if self._first_show:
            self._first_show = False
        else:
            self._pick_mannequins()
        # Re-decides flat vs 3D per kit stage — picks up a settings toggle
        # flipped while this screen was hidden, without needing a team/kit
        # change to trigger it.
        self.home_col._refresh_kit_preview()
        self.away_col._refresh_kit_preview()
        if STOCK:
            stock_screens.match_step(self, stock_screens.TEAMS)
            self.continue_btn.setFocus()
        else:
            self.play_btn.setFocus()

    def _sync_referees(self):
        """The referee choices again (the referee editor may have changed
        them), keeping the current one."""
        from app import referees
        keep = self.cfg.referee
        values = ([(referees.RANDOM, "random")]
                  + [(rid, r["name"] or rid) for rid, r in (getattr(self.ds, "referees", None) or {}).items()])
        index = next((i for i, v in enumerate(values) if v[0] == keep), 0)
        self.referee_row.set_values(values, index=index)
        self.cfg.referee = values[index][0]
        self._sync_referee_kits()

    def _on_referee_changed(self):
        """Another referee: in his kit."""
        from app import referees
        self.cfg.referee = (self.referee_row.current() or ("", ""))[0]
        self.cfg.referee_kit = referees.OWN_KIT
        self._sync_referee_kits()

    def _sync_referee_kits(self):
        """The kits to choose from, on the chosen one: the referee's until
        another is picked. A referee drawn at random: "random", the kit of
        whoever is drawn."""
        from app import referees
        record = (getattr(self.ds, "referees", None) or {}).get(self.cfg.referee)
        kits = referees.grouped_kits()
        if record and record["kit"] not in kits:
            kits.append(record["kit"])
        values = [(kit, referees.kit_label(kit)) for kit in kits]
        if not record:
            values.insert(0, (referees.OWN_KIT, "random"))
        if self.cfg.referee_kit not in kits:
            self.cfg.referee_kit = referees.OWN_KIT
        shown = self.cfg.referee_kit or (record["kit"] if record else referees.OWN_KIT)
        self.referee_kit_row.set_values(values, index=[v[0] for v in values].index(shown))

    def _on_referee_kit_changed(self):
        from app import referees
        kit = (self.referee_kit_row.current() or ("", ""))[0]
        record = (getattr(self.ds, "referees", None) or {}).get(self.cfg.referee)
        # his own kit stays "his own": it can have its own back
        self.cfg.referee_kit = referees.OWN_KIT if record and kit == record["kit"] else kit

    def _referee_preview(self, referee, kit):
        """(head, front, back) of referee choice `referee` in kit choice
        `kit` for the 3D preview (ui/referee_picker.py); None = a referee
        drawn at random."""
        from app import referees
        from backend.referee import preview_files
        if referee == referees.RANDOM:
            return None
        record = (getattr(self.ds, "referees", None) or {}).get(referee) if referee else None
        face = record["face"] if record else "45000"
        chosen = referees.resolve_kit(kit, self._team_colours(), random.Random(0))
        if chosen:
            return preview_files(face, chosen, referees.kit_back(chosen))
        return preview_files(face, record["kit"] if record else "stock:a",
                             record["kit_back"] if record else "")

    def _kit_preview(self, kit):
        """Kit choice `kit` on the chosen referee, or on anyone when he is
        drawn at random."""
        from app import referees
        anyone = kit and self.cfg.referee == referees.RANDOM
        return self._referee_preview(referees.STOCK if anyone else self.cfg.referee, kit)

    def _team_colours(self):
        """The main colour of both teams' chosen kits."""
        try:
            return [slot.kit(self.ds).get("color") for slot in (self.cfg.home, self.cfg.away)]
        except Exception:
            return []

    def _referee_stats(self, referee):
        """The record the stats of referee choice `referee` come from; None =
        none to show (drawn at random, or all whistle the same)."""
        from app import referee_profile, referees
        if referee == referees.RANDOM or not referee_profile.active():
            return None
        return (getattr(self.ds, "referees", None) or {}).get(referee) or {}

    def _referee_kit_list(self, row):
        """How the kit row's list shows the kits: by competition, a small
        shirt each."""
        from app import referees
        from ui.referee_card import shirt_pixmap
        special = (referees.OWN_KIT,)
        row.section = lambda v: "" if v[0] in special else referees.kit_names(v[0])[0]
        row.name = lambda v: v[1] if v[0] in special else referees.kit_names(v[0])[1]
        row.icon = lambda v: None if v[0] in special else shirt_pixmap(v[0])

    def _apply_expert_mode(self):
        """Show the expert rows only in expert mode. Hidden rows are skipped
        by keyboard/pad navigation (FocusManager.alive)."""
        for row in self._late_start_rows():
            row.setVisible(user_prefs.expert_mode)
        for attr, row in getattr(self, "crowd_rows", {}).items():
            # the game's own crowd (Settings) has a mood, nothing else to choose
            row.setVisible(user_prefs.expert_mode and (attr == "crowd_mood" or user_prefs.crowd != "stock"))
        if getattr(self, "_crowd_heading", None) is not None:
            self._crowd_heading.setVisible(user_prefs.expert_mode)

    def _late_start_rows(self):
        if not hasattr(self, "start_minute_row"):
            return []
        return [self.start_minute_row] + list(self.start_score_rows.values())

    def _sync_late_start_rows(self):
        """The score rows only mean something once a minute is picked."""
        kick_off = self.start_minute_row.current() == "kick-off"
        for row in self.start_score_rows.values():
            row.set_disabled_visual(kick_off)

    def late_start(self):
        """(minute, home points, away points) of expert mode's start minute,
        None for an ordinary kick-off (or with expert mode off)."""
        if not user_prefs.expert_mode or not hasattr(self, "start_minute_row"):
            return None
        minute = self.start_minute_row.current()
        if not minute or minute == "kick-off":
            return None
        return (int(minute[:-1]), int(self.start_score_rows["home"].current() or 0),
                int(self.start_score_rows["away"].current() or 0))

    def _apply_coin_toss_lock(self):
        """With the coin toss on, the toss decides who kicks off and which
        end each team takes — the two rows show that instead of a value and
        take no input (a disabled row is skipped by pad/keyboard navigation),
        and the start button reads PERFORM TOSS (the toss's own last button
        is KICK OFF). cfg keeps their values for when the toss is turned off
        again."""
        locked = user_prefs.coin_toss
        self.play_btn.setText("PERFORM TOSS" if locked else "KICK OFF")
        for row in (self.side_row, self.kickoff_row):
            row.set_free_text("coin toss" if locked else None)
            row.set_disabled_visual(locked)

    _roof_calm = False          # the wind row was set to none by a closed roof
    _wind_before_roof = 0       # ...and the strength it had before

    def _on_crowd_changed(self, attr, value):
        if attr == "crowd_neutral":
            value = int(value.rstrip("%"))
        setattr(self.cfg, attr, value)

    def _on_wind_changed(self):
        """Strength None = the game's stock random wind (Standard mode,
        rolled by the backend), else the row's strength, 0 = none. The
        direction (relative to home, see app.game_data) is rolled at
        kick-off (_roll_wind)."""
        if user_prefs.wind_mode == "advanced":
            self.cfg.wind_power = self.wind_power_row.current()
        else:
            self.cfg.wind_power = 0 if self._roof_closed() else None

    def _roof_closed(self):
        """The selected stadium has a roof and the environment is the one
        it is closed in (the Millennium Stadium's cold scene)."""
        from app.tournament import weather
        info = (self.cfg.stadium or {}).get("data")
        return weather.roof_environment(info) == self.cfg.environment

    def _sync_roof_wind(self):
        """Under a closed roof the wind defaults to none and the weather to
        clear (the rows can still be changed); leaving it puts them back."""
        if not hasattr(self, "wind_power_row") or not hasattr(self, "weather_row"):
            return
        closed = self._roof_closed()
        if closed and not self._roof_calm:
            self._wind_before_roof = self.wind_power_row.current()
            self._weather_before_roof = self.weather_row.current()
            self.wind_power_row.set_index(self.wind_power_row.index_of(0))
            self.weather_row.set_index(self.weather_row.index_of("clear"))
            self._on_weather_changed()
        elif not closed and self._roof_calm:
            self.wind_power_row.set_index(self.wind_power_row.index_of(self._wind_before_roof))
            before = self.weather_row.index_of(getattr(self, "_weather_before_roof", "clear"))
            if before is not None:
                self.weather_row.set_index(before)
                self._on_weather_changed()
        self._roof_calm = closed
        self._on_wind_changed()

    def _on_environment_changed(self):
        self.cfg.environment = self.environment_row.current()
        self._sync_weather_choices()
        self._sync_roof_wind()
        self._sync_pitch_choices()      # the stadium's own pitch is per environment

    def _roll_wind(self):
        """Settle the wind for this match: the strength is the row's (none
        under a closed roof, in either wind mode), the direction always
        random, any of WIND_BEARINGS."""
        if user_prefs.wind_mode != "advanced":
            self.cfg.wind_power = 0 if self._roof_closed() else None
            return
        self.cfg.wind_power = self.wind_power_row.current()
        self.cfg.wind_dir_deg = random_wind(random)[1]

    # ── kickoff transition hooks (ui/kickoff_transition.py) ──────────────
    def kt_columns(self):
        return self.home_col, self.away_col

    def kt_fade_widgets(self):
        return [self.home_col._chrome_top, self.home_col._chrome_bottom,
                self.away_col._chrome_top, self.away_col._chrome_bottom,
                self.mid_col, self.header_widget, self.hintbar, self.play_btn]

    # ── layout ───────────────────────────────────────────────────────────
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.header_widget = page_header("Quick match", right="",
                                          on_back=self._on_back_clicked)
        root.addWidget(self.header_widget)
        self._header_layout = self.header_widget.layout()

        # The atmosphere backdrop spans the whole screen (see resizeEvent), not
        # just the body: the kickoff sequence fades the header, hint bar and kick
        # off row to nothing, and over a body-only backdrop that left flat dark
        # bands at the top and bottom.
        self._backdrop = AtmosphereWidget(self)
        self._backdrop.lower()
        body = QWidget()
        body.setObjectName("matchSetupBody")
        body.setStyleSheet("QWidget#matchSetupBody { background: transparent; }")
        bl = QHBoxLayout(body)
        bl.setContentsMargins(80, 16, 80, 12)     # tight: no scrolling on a 900-line screen
        bl.setSpacing(24)

        self.home_col = TeamColumn("home", HOME_TINT, self)
        self.mid_col = self._build_mid_column()
        self.away_col = TeamColumn("away", AWAY_TINT, self)

        # Team cards carry the content, the match column is a narrow spine.
        self.mid_col.setMinimumWidth(320)
        self.mid_col.setMaximumWidth(360)
        bl.addWidget(self.home_col, stretch=5)
        bl.addWidget(self.mid_col, stretch=2)
        bl.addWidget(self.away_col, stretch=5)
        self._body_layout = bl
        # a small window scrolls the cards instead of squashing them
        self.body_scroll = scroll_wrap(body)
        root.addWidget(self.body_scroll, stretch=1)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(80, 0, 80, 20)
        self._bottom_layout = bottom
        bottom.addStretch(1)
        self.play_btn = StyledButton("KICK OFF", "primary")
        self.play_btn.setMinimumHeight(BTN_HEIGHT + 12)
        self.play_btn.setMinimumWidth(220)
        self.play_btn.clicked.connect(self._play)
        self.focus.register(self.play_btn)
        bottom.addWidget(self.play_btn)
        root.addLayout(bottom)

        self.hintbar = HintBar()
        root.addWidget(self.hintbar)
        self._update_hints()

        # Advanced slide-over, absolutely positioned over the right side —
        # SidePanelSlide moves it in and out through the screen edge it
        # rests against (see ui/side_panel.py).
        self.advanced_panel = self._build_advanced_panel()
        self.advanced_panel.setParent(self)
        self.advanced_panel.hide()
        self._advanced_slide = SidePanelSlide(self.advanced_panel, self._advanced_rect)
        if STOCK:
            stock_screens.match_setup(self)

    def _build_mid_column(self):
        wrap = QWidget()
        wv = QVBoxLayout(wrap)
        wv.setContentsMargins(0, 0, 0, 0)
        wv.setSpacing(10)

        card = Card(translucent=True)
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 10, 16, 10)
        v.setSpacing(6)

        v.addWidget(eyebrow_label("match", color=ACCENT, size=15))

        # Difficulty + half length live here now instead of behind Advanced
        # — they're core match settings, not advanced ones, and a compact
        # pair matches how season/competition sit on the team cards.
        settings_row = QHBoxLayout()
        settings_row.setSpacing(10)
        # Starts on Settings > Preferred Difficulty, and follows it when it
        # changes (on_show); a pick made here holds until then.
        self.difficulty_row = SelectorRow("difficulty", compact=True)
        self._preferred_difficulty = difficulty.preferred()
        self.difficulty_row.set_values(difficulty.LEVELS,
                                       index=difficulty.LEVELS.index(self._preferred_difficulty))
        self.cfg.difficulty = self._preferred_difficulty
        self.difficulty_row.changed.connect(
            lambda: setattr(self.cfg, "difficulty", self.difficulty_row.current()))
        self.focus.register(self.difficulty_row)
        settings_row.addWidget(self.difficulty_row, stretch=1)

        self.half_row = SelectorRow("half length", compact=True)
        self.half_row.set_values(["2m", "5m", "10m", "20m", "40m"], index=1)
        self.half_row.changed.connect(
            lambda: setattr(self.cfg, "halftime_length", self.half_row.current()))
        self.focus.register(self.half_row)
        settings_row.addWidget(self.half_row, stretch=1)
        v.addLayout(settings_row)

        self.stadium_row = DropdownRow("stadium")
        self._stadium_list = self._stadium_entries()
        self.stadium_row.set_values(self._stadium_list)
        self.stadium_row._display = lambda t: t[1].get("name", str(t[0]))
        self.stadium_row.group = lambda t: t[1].get("country")
        self.stadium_row.changed.connect(self._on_stadium_picked)
        self.focus.register(self.stadium_row)
        v.addWidget(self.stadium_row)

        # Right after the stadium it belongs to — a core match setting
        # (which environment the ground loads), not an advanced one. Values
        # are only ever whatever the selected stadium supports (stadiums.json
        # "environments"); see _sync_environment_choices, called both below
        # and from _on_stadium_changed.
        self.environment_row = SelectorRow("environment")
        self._full_rows = [self.environment_row]
        self.environment_row._display = self._environment_label
        self.environment_row.changed.connect(self._on_environment_changed)
        self.focus.register(self.environment_row)
        v.addWidget(self.environment_row)

        # Wind, then weather, a row each. Wind (the reR08 wind patch,
        # Settings > Wind: Advanced): strength = the .mis <WIND power>
        # strength 0..4, picked at random each time the screen opens; the
        # direction (relative to home) is always random, rolled afresh at
        # each kick-off (_roll_wind). Weather: one of rain, snow or fog
        # (app.game_data.WEATHER); snow only in the cold environment
        # (_sync_weather_choices).
        self.wind_power_row = SelectorRow("wind")
        self.wind_power_row.set_values(list(WIND_POWER_NAMES), index=0)
        self.wind_power_row._display = lambda n: WIND_POWER_NAMES.get(n, '')
        self.wind_power_row.changed.connect(self._on_wind_changed)
        self.focus.register(self.wind_power_row)
        # one row each, side by side on a short screen (_apply_compact)
        self._wind_weather = QBoxLayout(QBoxLayout.TopToBottom)
        self._wind_weather.setSpacing(6)
        self._wind_weather.addWidget(self.wind_power_row)
        v.addLayout(self._wind_weather)

        self.weather_row = SelectorRow("weather")
        self.weather_row.set_values(weather_choices(self.cfg.environment), index=0)
        self.weather_row._display = lambda k: WEATHER[k][0]
        self.weather_row.changed.connect(self._on_weather_changed)
        self.focus.register(self.weather_row)
        self._wind_weather.addWidget(self.weather_row)
        self._full_rows += [self.wind_power_row, self.weather_row]

        self.advanced_btn = StyledButton("ADVANCED", "neutral")
        self.advanced_btn.setMinimumHeight(BTN_HEIGHT)
        self.advanced_btn.clicked.connect(self.toggle_advanced)
        self.focus.register(self.advanced_btn)
        v.addWidget(self.advanced_btn)
        wv.addWidget(card)

        # Controllers — its own container below the match card: an icon for
        # the keyboard and each gamepad connected, moved by that device itself
        # into the home lane, the away lane or CPU in the middle
        # (ui/controller_board.py). They become the .mis c0..c3 the reR08
        # controllers patch reads (keyboard = the game's device 0, pads in
        # their connection order). Every device on CPU = CPU vs CPU.
        controls_card = Card(translucent=True)
        cv = QVBoxLayout(controls_card)
        cv.setContentsMargins(24, 10, 24, 10)
        cv.setSpacing(10)
        cv.addWidget(eyebrow_label("Controllers", color=ACCENT, size=15))
        self.controller_board = ControllerBoard()
        self.controller_board.changed.connect(self._on_controllers_changed)
        self.focus.register(self.controller_board)
        cv.addWidget(self.controller_board)
        # A click anywhere on the card (its title, margins) focuses the board.
        controls_card.mousePressEvent = lambda _e: self.controller_board.setFocus(Qt.MouseFocusReason)
        wv.addWidget(controls_card)

        wv.addStretch(1)

        if self._stadium_list:
            self._on_stadium_changed()
        return wrap

    def _build_advanced_panel(self):
        panel = Card(solid=True)
        panel.setObjectName("advancedPanel")
        panel.setStyleSheet(f"QWidget#advancedPanel {{ background: {BG_SOLID}; border-left: 3px solid {ACCENT}; }}")
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        head = QHBoxLayout()
        head.setContentsMargins(34, 26, 34, 14)
        head.addWidget(display_label("ADVANCED", 22, QFont.Bold, track=1.6))
        head.addStretch(1)
        close_btn = StyledButton("CLOSE", "ghost")
        close_btn.clicked.connect(self.toggle_advanced)
        head.addWidget(close_btn)
        outer.addLayout(head)

        # config.advanced_user adds a lot of rows below (wind/weather extras,
        # presentation toggles, the mission-state button) — a plain fixed
        # panel would run off the bottom of a short window, so the body
        # scrolls (only when it actually needs to: widgetResizable + no
        # horizontal bar means a panel that fits shows no scrollbar at all).
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        body = QWidget()
        body.setStyleSheet(f"background: {BG_SOLID};")
        scroll.viewport().setStyleSheet(f"background: {BG_SOLID};")
        v = QVBoxLayout(body)
        v.setContentsMargins(34, 0, 34, 26)
        v.setSpacing(14)
        scroll.setWidget(body)
        outer.addWidget(scroll, stretch=1)

        def section(title, first=False):
            if not first:
                v.addSpacing(8)
            v.addWidget(eyebrow_label(title, color=ACCENT, size=13))

        # ── Match ──
        section("MATCH", first=True)
        self.side_row = SelectorRow("home team side")
        self.side_row.set_values(["random", "left", "right"], index=0)
        self.side_row.changed.connect(
            lambda: setattr(self.cfg, "home_team_side", self.side_row.current()))
        self.focus.register(self.side_row)
        v.addWidget(self.side_row)

        self.kickoff_row = SelectorRow("kick-off")
        self.kickoff_row.set_values([("home", "home"), ("away", "away"), ("random", "random")], index=2)
        self.kickoff_row._display = lambda t: t[0]
        self.kickoff_row.changed.connect(
            lambda: setattr(self.cfg, "kick_off",
                             self.kickoff_row.current()[1] if self.kickoff_row.current() else "random"))
        self.focus.register(self.kickoff_row)
        v.addWidget(self.kickoff_row)

        self.match_type_row = SelectorRow("match type")
        self.match_type_row.set_values(list(gsv.match_type.keys()), index=0)
        self.match_type_row.changed.connect(self._on_match_type_changed)
        self.focus.register(self.match_type_row)
        v.addWidget(self.match_type_row)

        self.match_subtype_row = SelectorRow("match subtype")
        self.match_subtype_row.changed.connect(
            lambda: setattr(self.cfg, "match_subtype", self.match_subtype_row.current()))
        self.focus.register(self.match_subtype_row)
        v.addWidget(self.match_subtype_row)
        self._sync_match_subtype()

        # Laws (rugby08patches.dll rule_5022 / rule_22m)
        self.law_rows = {}
        for attr, label in (("law_5022", "50/22"), ("law_22m", "22m"),
                            ("law_penalty_touch", "80' penalty touch")):
            row = SelectorRow(label)
            row.set_values(["on", "off"], index=0 if getattr(self.cfg, attr) else 1)
            row.changed.connect(lambda a=attr, r=row: setattr(self.cfg, a, r.current() == "on"))
            self.focus.register(row)
            v.addWidget(row)
            self.law_rows[attr] = row
        self.squad_row = SelectorRow("23rd player")
        self.squad_row.set_values(["no", "yes"], index=0)
        self._squad_sides = None
        self.squad_row.changed.connect(
            lambda: setattr(self.cfg, "squad_23", self.squad_row.current() == "yes"))
        self.focus.register(self.squad_row)
        v.addWidget(self.squad_row)

        # Expert mode: kick off from a given minute and score (the stock
        # mid-match restart, as the tournament's "Play from a given minute").
        from app.challenges import possible_scores
        self._late_applied = False
        self.start_minute_row = SelectorRow("start minute")
        self.start_minute_row.set_values(["kick-off"] + [f"{m}'" for m in range(1, 80)], index=0)
        self.start_minute_row.set_status("EXPERT", EXPERT)
        self.start_minute_row.changed.connect(self._sync_late_start_rows)
        self.focus.register(self.start_minute_row)
        v.addWidget(self.start_minute_row)
        self.start_score_rows = {}
        for side in ("home", "away"):
            row = SelectorRow(f"{side} score")
            row.set_values(possible_scores(), index=0)
            row.set_status("EXPERT", EXPERT)
            self.focus.register(row)
            v.addWidget(row)
            self.start_score_rows[side] = row
        self._sync_late_start_rows()

        # Referee (app/referees.py)
        from ui.referee_picker import RefereeRow
        self.referee_row = RefereeRow(
            "referee", lambda v: self._referee_preview(v[0], ""))
        self.referee_row.stats = lambda v: self._referee_stats(v[0])
        self.referee_row.changed.connect(self._on_referee_changed)
        self.focus.register(self.referee_row)
        v.addWidget(self.referee_row)
        self.referee_kit_row = RefereeRow(
            "referee kit", lambda v: self._kit_preview(v[0]))
        self._referee_kit_list(self.referee_kit_row)
        self.referee_kit_row.changed.connect(self._on_referee_kit_changed)
        self.focus.register(self.referee_kit_row)
        v.addWidget(self.referee_kit_row)
        self._sync_referees()

        # ── Crowd (expert mode) ── how full the stands are, how many
        # fans are neutral, a quieter crowd (backend/crowd.py)
        from backend import crowd
        self.crowd_rows = {}
        self._crowd_heading = None
        if crowd.OPTIONS_ENABLED:
            v.addSpacing(8)
            self._crowd_heading = eyebrow_label("CROWD", color=ACCENT, size=13)
            v.addWidget(self._crowd_heading)
        for attr, label, values in (("crowd_size", "crowd", ["full", "busy", "half", "sparse"]),
                                    ("crowd_neutral", "neutral fans", [f"{n}%" for n in crowd.NEUTRALS]),
                                    ("crowd_mood", "atmosphere", ["normal", "quiet"])) \
                if crowd.OPTIONS_ENABLED else ():
            row = SelectorRow(label)
            row.set_status("EXPERT", EXPERT)
            current = getattr(self.cfg, attr)
            if attr == "crowd_neutral":
                current = f"{current}%"
            row.set_values(values, index=values.index(current) if current in values else 0)
            row.changed.connect(lambda a=attr, r=row: self._on_crowd_changed(a, r.current()))
            self.focus.register(row)
            v.addWidget(row)
            self.crowd_rows[attr] = row
        self._apply_expert_mode()

        # ── Pitch & weather ──
        section("PITCH")
        # reR08 ENABLE_PITCH's whitelist (gsv.pitch_textures: the game's own
        # names, which the DLL matches exactly), or the ones the stadium's
        # "pitches" lists. "default" (not in the whitelist) = the stadium's
        # own pitch, unset.
        from ui.pitch_picker import PitchRow
        self.pitch_row = PitchRow("pitch conditions")
        self.pitch_row.changed.connect(
            lambda: setattr(self.cfg, "pitch_texture",
                            (self.pitch_row.current() or ("default", ""))[0]))
        self.focus.register(self.pitch_row)
        v.addWidget(self.pitch_row)
        self._sync_pitch_choices()

        if config.advanced_user:
            self._build_advanced_weather_rows(v)

        # ── Stadium ──
        # Pads (+ corner flags), posts and ads: each the stadium's own unless
        # picked (app/dressing.py); the open lists preview them.
        section("STADIUM")
        from app import competition_branding, dressing
        from ui.dressing_picker import DressingRow, PitchLogoRow, ads_strip, pitch_logo_preview
        from backend import stadium_dressing

        def stadium_info():
            return (self.cfg.stadium or {}).get("data") or {}

        def dressing_choices(kind, current):
            # suggested first: the stadium's own sets, the teams'
            # competitions', the home team's ground's
            teams = [(s.team_id, s.info(self.ds) if s.team_id and s.season else {})
                     for s in (self.cfg.home, self.cfg.away)]
            ground_id = str(teams[0][1].get("primaryStadium") or "")
            ground = next((info for sid, info in getattr(self, "_stadium_list", []) if str(sid) == ground_id), None) \
                if ground_id else None
            suggested = dressing.suggested_refs(self.ds, kind, teams, stadium_info(), ground)
            return dressing.choices(self.ds, kind, current, stadium_info(), suggested)

        def goal_preview(kind):
            def preview(option):
                rows = {"pads": self.pads_row, "posts": self.posts_row}
                refs = {k: r.effective_ref() for k, r in rows.items() if r is not None}
                refs[kind] = rows[kind].effective_ref(option)
                return stadium_dressing.preview_images(refs.get("pads", ""), refs.get("posts", ""))
            return preview

        self.pads_row = self.posts_row = None
        self.dressing_rows = {}
        for kind, label in (("pads", "post pads & flags"), ("posts", "posts"), ("ads", "stadium ads")):
            preview = (lambda option, k=kind: ads_strip(self.dressing_rows[k].effective_ref(option))) \
                if kind == "ads" else goal_preview(kind)
            row = DressingRow(label, kind, lambda cur, k=kind: dressing_choices(k, cur), preview)
            row.refresh(getattr(self.cfg, dressing.CFG_ATTR[kind]) or "")
            row.changed.connect(lambda k=kind, r=row: setattr(
                self.cfg, dressing.CFG_ATTR[k], r.current_ref() or None))
            self.focus.register(row)
            v.addWidget(row)
            self.dressing_rows[kind] = row
        self.pads_row, self.posts_row = self.dressing_rows["pads"], self.dressing_rows["posts"]
        self.ads_row = self.dressing_rows["ads"]

        # Pitch logo: "none" (the default: a quick match has no competition)
        # or a competition's pack (data/competitions/*/assets/pitch_logos),
        # one entry per distinct pack; previewed where the stadium paints them.
        self._pitch_logo_choices = [("none", "none")] + competition_branding.unique_choices(self.ds, "pitch_logo")
        default_index = 0
        self.pitch_logo_row = PitchLogoRow("pitch logo", lambda choice: pitch_logo_preview(
            self.ds, choice, stadium_info().get("pitch_logos")))
        self.pitch_logo_row.set_values(self._pitch_logo_choices, index=default_index)
        self.pitch_logo_row.changed.connect(
            lambda: setattr(self.cfg, "pitch_logo_choice",
                            (self.pitch_logo_row.current() or ("none", ""))[0]))
        self.focus.register(self.pitch_logo_row)
        v.addWidget(self.pitch_logo_row)
        self.cfg.pitch_logo_choice = self._pitch_logo_choices[default_index][0]

        # ── Presentation ──
        section("PRESENTATION")
        # Tournament logo (scoreboard / in-game graphics): "none" (the
        # default, a blank logo) or a competition's.
        self._tournament_logo_choices = [("none", "none")] + competition_branding.unique_choices(self.ds, "logo")
        logo_index = 0
        from ui.dressing_picker import TournamentLogoRow, tournament_logo_preview
        self.tournament_logo_row = TournamentLogoRow(
            "tournament logo", lambda choice: tournament_logo_preview(self.ds, choice))
        self.tournament_logo_row.set_values(self._tournament_logo_choices, index=logo_index)
        self.tournament_logo_row.changed.connect(
            lambda: setattr(self.cfg, "tournament_logo_choice",
                            (self.tournament_logo_row.current() or ("", ""))[0]))
        self.focus.register(self.tournament_logo_row)
        v.addWidget(self.tournament_logo_row)
        self.cfg.tournament_logo_choice = self._tournament_logo_choices[logo_index][0]

        # Which ball the match uses: the home team's (default), the away
        # team's or a tournament's. The open list previews the ball in 3D.
        from ui.ball_picker import BallRow
        from app.ball_options import frames_for
        self.ball_row = BallRow("ball", frames_for)
        self._ball_pick_key = None     # what the player picked; None = follow the home team
        self.ball_row.changed.connect(self._on_ball_changed)
        self.focus.register(self.ball_row)
        v.addWidget(self.ball_row)
        self._refresh_ball_options()

        if config.advanced_user:
            self._build_advanced_presentation_rows(v)

        v.addStretch(1)

        panel.setFixedWidth(ADVANCED_PANEL_W)
        return panel

    # ── config.advanced_user rows ────────────────────────────────────────
    def _build_advanced_weather_rows(self, v):
        """The weather extras beyond the match card's wind and weather
        (_build_mid_column). Left at its default it produces the exact
        same .mis this screen has always produced."""

        self.breath_row = SelectorRow("cold breath")
        self.breath_row.set_values(["stock", "off", "on"], index=0)
        self.breath_row.changed.connect(lambda: setattr(
            self.cfg, "breath", {"off": False, "on": True}.get(self.breath_row.current())))
        self.focus.register(self.breath_row)
        v.addWidget(self.breath_row)

    def _on_weather_changed(self):
        """The weather row (rain, snow or fog: app.game_data.WEATHER) into
        the match config."""
        (self.cfg.rain, self.cfg.precip_mode, self.cfg.snow_intensity,
         self.cfg.fog) = WEATHER[self.weather_row.current()][1]
        self._sync_pitch_choices()      # snow brings a snow pitch by default

    def _build_advanced_presentation_rows(self, v):
        """.mis presentation attrs (anthem/haka/trophy/stadium dressing) and
        the kick-assist gameplay toggle — each a real reR08 patch, default
        on; see game_specific_variables.py."""

        self.anthem_row = SelectorRow("anthem")
        self.anthem_row.set_values(gsv.anthem_choices, index=0)
        self.anthem_row.changed.connect(
            lambda: setattr(self.cfg, "anthem", self.anthem_row.current()))
        self.focus.register(self.anthem_row)
        v.addWidget(self.anthem_row)

        self.haka_home_row = SelectorRow("haka (home)")
        self.haka_home_row.set_values(["no", "yes"], index=0)
        self.haka_home_row.changed.connect(
            lambda: setattr(self.cfg, "haka_home", self.haka_home_row.current() == "yes"))
        self.focus.register(self.haka_home_row)
        v.addWidget(self.haka_home_row)

        self.haka_away_row = SelectorRow("haka (away)")
        self.haka_away_row.set_values(["no", "yes"], index=0)
        self.haka_away_row.changed.connect(
            lambda: setattr(self.cfg, "haka_away", self.haka_away_row.current() == "yes"))
        self.focus.register(self.haka_away_row)
        v.addWidget(self.haka_away_row)

        self.trophy_row = SelectorRow("trophy lift")
        self.trophy_row.set_values(gsv.trophy_lift_choices, index=0)
        self.trophy_row.changed.connect(
            lambda: setattr(self.cfg, "trophy_lift", self.trophy_row.current()))
        self.focus.register(self.trophy_row)
        v.addWidget(self.trophy_row)

        self.stadium_flags_row = SelectorRow("stadium flags (RWC dressing)")
        self.stadium_flags_row.set_values(["stock", "off", "on"], index=0)
        self.stadium_flags_row.changed.connect(lambda: setattr(
            self.cfg, "stadium_flags",
            {"off": False, "on": True}.get(self.stadium_flags_row.current())))
        self.focus.register(self.stadium_flags_row)
        v.addWidget(self.stadium_flags_row)

        self.kick_assist_row = SelectorRow("kick assist")
        self.kick_assist_row.set_values(["no", "yes"], index=0)
        self.kick_assist_row.changed.connect(
            lambda: setattr(self.cfg, "kick_assist", self.kick_assist_row.current() == "yes"))
        self.focus.register(self.kick_assist_row)
        v.addWidget(self.kick_assist_row)

        v.addSpacing(6)
        v.addWidget(eyebrow_label("MISSION STATE", color=ACCENT, size=13))
        mission_btn = StyledButton("EDIT MISSION STATE…", "neutral")
        mission_btn.setMinimumHeight(BTN_HEIGHT)
        if self.on_edit_mission:
            mission_btn.clicked.connect(lambda: self.on_edit_mission(self.cfg))
        self.focus.register(mission_btn)
        v.addWidget(mission_btn)

    # Below this screen height (a 1080p laptop at 150 % leaves ~690) the
    # setup fits without scrolling: KICK OFF in the header, slim selectors,
    # wind and weather side by side, the kits sized to what is left.
    COMPACT_BELOW_H = 860

    def _apply_compact(self, compact):
        if getattr(self, "_compact", None) == compact:
            return
        self._compact = compact
        for row in self._full_rows:
            row.set_compact(compact)
        self._wind_weather.setDirection(QBoxLayout.LeftToRight if compact else QBoxLayout.TopToBottom)
        if compact:
            self._header_layout.insertWidget(self._header_layout.count(), self.play_btn,
                                             alignment=Qt.AlignVCenter)
        else:
            self._bottom_layout.addWidget(self.play_btn)

    def card_height(self):
        """Height of a team card when it fills the body without scrolling."""
        if not hasattr(self, "body_scroll"):
            return 0
        m = self._body_layout.contentsMargins()
        return self.body_scroll.viewport().height() - m.top() - m.bottom()

    def _advanced_rect(self):
        return QRect(self.width() - ADVANCED_PANEL_W, 0,
                     ADVANCED_PANEL_W, self.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "_backdrop"):
            self._backdrop.setGeometry(self.rect())
            self._backdrop.lower()
        if STOCK and hasattr(self, "stadium_page"):
            stock_screens.fit_match(self)
        elif hasattr(self, "_body_layout"):
            compact = self.height() < self.COMPACT_BELOW_H
            # 80 px sides on a big screen, down to 16 on a small one
            side = max(16, min(80, (self.width() - 1200) // 4))
            self._body_layout.setContentsMargins(side, 10 if compact else 24, side, 8 if compact else 20)
            self._body_layout.setSpacing(24 if self.width() >= 1400 else 12)
            self._bottom_layout.setContentsMargins(side, 0, side, 0 if compact else 20)
            self._apply_compact(compact)
            for col in (self.home_col, self.away_col):
                col.fit_height()
        if hasattr(self, "_advanced_slide"):
            self._advanced_slide.sync_geometry()

    # ── controllers (ui/controller_board.py) ─────────────────────────────
    def _init_devices(self):
        # Keyboard home, every pad CPU.
        for device in self.controller_board.devices():
            self.controller_board.set_zone(device, "home" if device == KBD else "none")
        self._on_controllers_changed()

    def _on_controllers_changed(self):
        """The board's lanes as cfg.controllers: the keyboard, then each
        connected pad in order; slots for pads not there are off."""
        self.cfg.controllers = controllers_for(self.controller_board.slot_zones())

    def _refresh_controller_teams(self):
        from screens.tournament.common import team_crest
        names, crests = {}, {}
        for side, slot in (("home", self.cfg.home), ("away", self.cfg.away)):
            names[side] = (slot.info(self.ds).get("name") or side) if slot.team_id else side
            if slot.team_id:
                crests[side] = team_crest(self.ds, slot.team_id, slot.season, 64, names[side], slot.variant)
        self.controller_board.set_teams(names, crests)

    # ── competition options / backend sync ──────────────────────────────────
    def on_team_changed(self, side):
        # The old tournament/branding picker is gone — "competition" is now
        # each column's own category filter (see TeamColumn.category_row),
        # not a match-wide tournament choice, so there's no longer a value
        # to feed cfg.shared_tournament. build_match_data already falls
        # back to the home team's own crest/pads whenever it's None.
        if side == "home":
            self.cfg.shared_tournament = None
            self._auto_select_home_stadium()
        else:
            for row in getattr(self, "dressing_rows", {}).values():
                row.refresh()          # the suggestions follow the teams
        self._refresh_ball_options()
        self._refresh_controller_teams()
        self._sync_squad_row()

    def _sync_squad_row(self):
        """The 23rd player as in the two teams' seasons; the user's own choice
        holds until a season changes."""
        sides = [(slot.season, slot.info(self.ds).get("type")) for slot in (self.cfg.home, self.cfg.away)]
        if sides != self._squad_sides:
            self._squad_sides = sides
            self.cfg.squad_23 = None
        full = squad_size(self.ds, self.cfg) == matchday.FULL
        self.squad_row.set_index(self.squad_row.index_of("yes" if full else "no"))

    def _on_ball_changed(self):
        option = self.ball_row.current() or {}
        self._ball_pick_key = None if option.get("key") == "home" else option.get("key")
        self.cfg.ball_choice = option.get("choice")

    def _refresh_ball_options(self):
        """Rebuild the ball list for the current home/away teams, keeping the
        same pick (home / away / a tournament) when it still exists — the home
        team's ball otherwise."""
        if not hasattr(self, "ball_row"):      # called while the panel is still being built
            return
        from app.ball_options import list_ball_options
        options = list_ball_options(self.ds, self.cfg)
        index = next((i for i, o in enumerate(options)
                      if o["key"] == (self._ball_pick_key or "home")), 0)
        self.ball_row.set_values(options, index=index)
        self.cfg.ball_choice = options[index]["choice"] if options else None

    # ── stadium ──────────────────────────────────────────────────────────
    def _on_stadium_picked(self):
        """The user chose a stadium (the row only signals the user's picks)."""
        self._stadium_picked = True
        self._on_stadium_changed()

    def _auto_select_home_stadium(self, force=False):
        """Picks the venue for the home team's season (its `primaryStadium`
        in teams/*.json) whenever the home side or its season changes —
        matches drop into that team's actual home ground without the user
        having to set it by hand every time. Random when the team carries
        no primaryStadium yet, or it points at a stadium not in the loaded
        list (unset team, or an id that doesn't resolve)."""
        if not self._stadium_list:
            return
        if self._stadium_picked and not force:
            return
        slot = self.cfg.home
        sid = None
        if slot.team_id and slot.season:
            info = slot.info(self.ds)
            sid = info.get("primaryStadium") or None
        idx = None
        if sid:
            for i, (list_sid, _info) in enumerate(self._stadium_list):
                if str(list_sid) == str(sid):
                    idx = i
                    break
        if idx is None:
            idx = random.randrange(len(self._stadium_list))
        self.stadium_row.set_index(idx)
        self._on_stadium_changed()

    def _stadium_entries(self):
        stadiums = sorted(self.ds.stadiums.items(),
                          key=lambda x: int(x[1].get("game_id", x[0])) if isinstance(x[1], dict) else 0)
        return [(sid, info) for sid, info in stadiums if isinstance(info, dict)]

    def _sync_stadium_list(self):
        """The stadium list as ds.stadiums is now; the pick stays if it is
        still played, else the home team's ground (or another) is picked."""
        entries = self._stadium_entries()
        if [sid for sid, _i in entries] == [sid for sid, _i in self._stadium_list]:
            return
        current = (self.stadium_row.current() or (None,))[0]
        self._stadium_list = entries
        self.stadium_row.set_values(entries)
        ids = [sid for sid, _i in entries]
        if current in ids:
            self.stadium_row.set_index(ids.index(current))
            self._on_stadium_changed()
        else:
            self._auto_select_home_stadium(force=True)     # the picked one is gone

    def _on_stadium_changed(self):
        entry = self.stadium_row.current()
        if not entry:
            return
        sid, info = entry
        self.cfg.stadium = {"stadium_id": int(info.get("game_id", sid)), "data": info}
        self._sync_environment_choices()
        self._sync_pitch_choices()
        # "Stadium default" now names this stadium's own sets
        for row in getattr(self, "dressing_rows", {}).values():
            row.refresh()

    def _sync_pitch_choices(self):
        """The pitches the selected stadium allows (all of the game's when
        it lists none). No "default" entry: while nothing is picked
        (cfg "default") the row shows the stadium's own pitch for the
        environment; a pick stays if it is still one."""
        row = getattr(self, "pitch_row", None)
        if row is None:
            return
        from backend import pitches
        info = (self.cfg.stadium or {}).get("data") or {}
        names = pitches.allowed(info) or list(pitches.NAMES)
        own = self._stadium_pitch(info)
        if own and own not in names:
            names.append(own)
        names = sorted(names, key=pitches.condition_order)      # driest first, the game's order within
        labels = pitches.simple_labels(names)
        values = [(n, labels[n]) for n in names]
        if not own:                     # the stadium's own pitch unknown (no game): the game picks
            values.insert(0, ("default", "Default", ""))
        # A pick made by the rules below (not by the player) follows them
        # when the weather or environment changes.
        auto = self._default_pitch(names, own)
        current = self.cfg.pitch_texture
        if current == "default" or current == self._auto_pitch or current not in names:
            picked = auto or "default"
        else:
            picked = current
        self._auto_pitch = auto
        index = next((i for i, (n, *_rest) in enumerate(values) if n == (own if picked == "default" else picked)), 0)
        row.set_values(values, index=index)
        self.cfg.pitch_texture = picked

    def _default_pitch(self, names, own):
        """The pitch picked for the player, or None for the stadium's own:
        a snow pitch in the snow; never a frosty or snow one outside the
        cold environment (another of the stadium's, in its light)."""
        from app.tournament import weather
        from backend import pitches
        env = self.cfg.environment
        if self.cfg.precip_mode == "snow":
            snow = [n for n in names if pitches.condition(n) == "snow"]
            return weather.pitch_texture("snow", env, allowed=snow) if snow else None
        if env not in SNOW_ENVIRONMENTS and own and pitches.condition(own) in WINTER_PITCHES:
            others = [n for n in names if pitches.condition(n) not in WINTER_PITCHES]
            if others:
                return weather.pitch_texture("norm", env, own.split("_", 1)[0], allowed=others)
        return None

    def _stadium_pitch(self, info):
        """The pitch a match at stadium `info` plays on unless one is picked:
        the stadium editor's, else its scene's own for the environment; ""
        when unknown."""
        from backend import pitches, stadium_scene
        if info.get("pitch"):
            return info["pitch"]
        try:
            path = stadium_scene.pack_path(info, self.cfg.environment)
        except Exception as e:
            log.warning(f"stadium pitch: {e}")
            path = None
        if not path:
            return ""
        cache = self.__dict__.setdefault("_scene_pitch_cache", {})
        if path not in cache:
            cache[path] = pitches.own_name(path)
        return cache[path] if cache[path] in pitches.NAMES else ""

    # ── advanced panel ───────────────────────────────────────────────────
    def _environment_label(self, env):
        from app.tournament import weather
        return weather.env_label((self.cfg.stadium or {}).get("data"), env)

    def _sync_environment_choices(self):
        """Only offer environments the selected stadium actually has (its
        own stadiums.json "environments" list) — picking one it doesn't
        have would just silently fall back in-game (reR08 ENABLE_ENVIRONMENT
        validates and falls back rather than crashing), which reads as the
        control not working. No "auto": defaults to the stadium's own first
        listed environment (a stadium with none listed falls back to "day")."""
        envs = (self.cfg.stadium or {}).get("data", {}).get("environments", []) or ["day"]
        current = self.cfg.environment if self.cfg.environment in envs else envs[0]
        self.environment_row.set_values(envs, index=envs.index(current))
        self.cfg.environment = current
        self._sync_weather_choices()
        self._sync_roof_wind()

    def _sync_weather_choices(self):
        """The weathers the environment allows (snow: the cold one only); a
        pick it doesn't allow goes back to clear."""
        row = getattr(self, "weather_row", None)
        if row is None:
            return
        keys = weather_choices(self.cfg.environment)
        current = row.current()
        if row._values == keys:
            return
        row.set_values(keys, index=keys.index(current) if current in keys else 0)
        if row.current() != current:
            self._on_weather_changed()

    def _on_match_type_changed(self):
        self.cfg.match_type = self.match_type_row.current()
        self._sync_match_subtype()

    def _sync_match_subtype(self):
        """Exhibition has no subtype in the stock game: force 'none' and lock
        the row. Every other match type requires a real subtype, so drop
        'none' from the choices instead of leaving a value the game ignores."""
        if self.match_type_row.current() == "exhibition":
            self.match_subtype_row.set_values(["none"], index=0)
            self.match_subtype_row.set_disabled_visual(True)
        else:
            subtypes = [k for k in gsv.match_subtype.keys() if k != "none"]
            self.match_subtype_row.set_values(subtypes, index=0)
            self.match_subtype_row.set_disabled_visual(False)
        self.cfg.match_subtype = self.match_subtype_row.current()

    def toggle_advanced(self):
        self._advanced_open = not self._advanced_open
        self._advanced_slide.set_open(self._advanced_open)
        self.panel_focus(self.advanced_panel, self._advanced_open)
        self._update_hints()

    # ── hints ────────────────────────────────────────────────────────────
    def _update_hints(self):
        if self._advanced_open:
            self.hintbar.set_hints([("A", "change"), ("B", "close panel")])
        elif STOCK and getattr(self, "stock_step", None) == stock_screens.STADIUM:
            self.hintbar.set_hints([("A", "select"), ("START", "advanced"), ("B", "back")])
        else:
            self.hintbar.set_hints([
                ("A", "select"), ("X", "home squad"), ("Y", "away squad"),
                ("START", "advanced"), ("B", "back"),
            ])

    def keyPressEvent(self, event):
        action = KEYMAP.get(event.key())
        if action == Action.ADVANCED:
            self.toggle_advanced(); event.accept(); return
        if action == Action.ALT:
            self.open_squad_editor("home"); event.accept(); return
        if action == Action.AUX:
            self.open_squad_editor("away"); event.accept(); return
        if action == Action.BACK and self._advanced_open:
            self.toggle_advanced(); event.accept(); return
        if action == Action.BACK and self._to_team_select():
            event.accept(); return
        super().keyPressEvent(event)

    def _to_team_select(self):
        """Rugby 08 style: back from the stadium select to the teams."""
        if not STOCK or self.stock_step != stock_screens.STADIUM:
            return False
        stock_screens.match_step(self, stock_screens.TEAMS)
        return True

    def _on_back_clicked(self):
        """The header's mouse-clickable back button — same precedence as
        the keyboard/pad BACK action: close the advanced panel first if
        it's open, only leave the screen once it isn't."""
        if self._advanced_open:
            self.toggle_advanced()
        elif self._to_team_select():
            pass
        elif self.on_back_cb:
            self.on_back_cb()

    # ── squad editing / play ────────────────────────────────────────────
    def open_squad_editor(self, side):
        self.on_edit_squad(side, self.cfg)

    def refresh_after_lineup_edit(self, side, data, variant="", players=None):
        slot = self.cfg.home if side == "home" else self.cfg.away
        if variant != slot.variant:
            slot.variant = variant
            slot.players = players or {}
        slot.lineup = data

    def _play(self):
        if self._kickoff_running or self._toss is not None:
            return
        self._roll_wind()
        if user_prefs.coin_toss:
            from ui.coin_toss import toss_for_match
            self._toss = toss_for_match(self, self.ds, self.cfg,
                                        self._on_toss_done, self._on_toss_cancelled)
            return
        self._launch(self.cfg)

    def _on_toss_done(self, cfg):
        self._toss = None
        self._launch(cfg)

    def _on_toss_cancelled(self):
        self._toss = None
        self.play_btn.setFocus()

    def _launch(self, cfg):
        # after the coin toss: the restart's kick-off follows its winner
        from app.challenges import kick_off_start, mid_match_start
        late = self.late_start()
        if late:
            mid_match_start(cfg, *late)
            self._late_applied = True
        elif self._late_applied:
            kick_off_start(cfg)
            self._late_applied = False
        match_data = build_match_data(self.ds, cfg)
        if match_data is None:
            return
        if STOCK:           # the players walk off from the team select
            stock_screens.match_step(self, stock_screens.TEAMS)
        self.start_kickoff_sequence(match_data)

    def _begin_walk_off(self):
        # Each player detaches from its card's layout and is reparented onto
        # the screen itself with the same on-screen rect, so the swap is
        # invisible — only then can it be animated past the card's bounds
        # toward whichever edge is nearest its side.
        group = QParallelAnimationGroup(self)
        for col, direction in ((self.home_col, -1), (self.away_col, 1)):
            stage = col.stage
            top_left = stage.mapTo(self, QPoint(0, 0))
            rect = stage.geometry()
            rect.moveTopLeft(top_left)
            layout = stage.parentWidget().layout()
            if layout is not None:
                layout.removeWidget(stage)
            stage.setParent(self)
            stage.setMinimumHeight(0)
            stage.setMaximumHeight(16777215)
            stage.setGeometry(rect)
            stage.show()
            stage.raise_()

            if stage.player_view is not None:
                from ui.player_anim import WalkAnimation, BlendAnimation
                rnd = stage.player_view.renderer
                # Crossfade out of whatever idle pose the body is in, and
                # turn round rather than snapping — the viewer may have
                # orbited the model to any angle, so neither the pose nor
                # the heading can be assumed.
                rnd.anim = BlendAnimation(rnd.anim, WalkAnimation(rnd.rig),
                                          start_t=rnd.now(), duration=0.5)
                rnd.turn_to(270 if direction < 0 else 90, rate=0.12)
                stage.player_view.resume()

            # Longer than a plain slide off-screen, and shrinking as it goes:
            # reads as running away into the distance rather than sliding at
            # a fixed size, so stretching the duration (which is also what
            # hides more of the real backend work behind it — see
            # _start_kickoff_sequence) still looks like acceleration, not
            # slow motion.
            end_w, end_h = max(1, int(rect.width() * 0.4)), max(1, int(rect.height() * 0.4))
            end_x = -end_w - 60 if direction < 0 else self.width() + 60
            end_y = rect.y() + (rect.height() - end_h) // 2
            end_rect = QRect(end_x, end_y, end_w, end_h)
            anim = QPropertyAnimation(stage, b"geometry", self)
            anim.setDuration(WALKOFF_MS)
            anim.setStartValue(rect)
            anim.setEndValue(end_rect)
            # Gentler than InCubic: a walk travels at a fairly steady pace,
            # and a hard acceleration at the end would outrun the leg cycle.
            anim.setEasingCurve(QEasingCurve.InQuad)
            group.addAnimation(anim)
        self._walkoff_group = group
        group.finished.connect(self._finish_kickoff)
        group.start()

class MatchSetupContainer(QWidget):
    """Owns the nested MatchSetup <-> LineupEdit sub-flow, same pattern the
    pre-redesign TeamSelectionMenu used."""

    def __init__(self, ds: DataStore, on_back, on_play_begin, on_play_reveal):
        super().__init__()
        self.ds = ds
        self.stack = QStackedWidget(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)

        self.setup_screen = MatchSetupScreen(
            ds, on_back, on_play_begin, on_play_reveal, self._open_squad_editor,
            on_edit_mission=self._open_mission_editor)
        self.stack.addWidget(self.setup_screen)
        self.new_match = self.setup_screen.new_match
        self._editing_side = None
        self.mission_editor_screen = None

    def prewarm(self):
        self.setup_screen.prewarm()

    def on_show(self):
        self.stack.setCurrentWidget(self.setup_screen)
        self.setup_screen.on_show()

    def _open_mission_editor(self, cfg):
        if self.mission_editor_screen is None:
            from screens.mission_editor import MissionEditorScreen
            self.mission_editor_screen = MissionEditorScreen(on_back=self._show_setup)
            self.stack.addWidget(self.mission_editor_screen)
        self.mission_editor_screen.bind(cfg)
        present(self.stack, self.mission_editor_screen)

    def _open_squad_editor(self, side, cfg):
        slot = cfg.home if side == "home" else cfg.away
        if not slot.team_id:
            return
        self._editing_side = side
        team_name = slot.info(self.ds).get("name", slot.team_id)
        tid, season = slot.team_id, slot.season
        block = self.ds.teams.get(tid, {}).get(season, {})
        # Only variants with a squad of their own: a kit-only variant is the
        # default squad, and its kit is picked on the setup card.
        variants = [(vid, V.variant_label(block, vid)) for vid in V.variant_ids(block)
                    if "players" in V.overrides(block, vid)]

        def load_variant(vid):
            lineup = self.ds.get_lineup(tid, season, vid)
            return self.ds.get_players(lineup.get("players_id", []), season), lineup

        widget = SquadEditorScreen(
            side, team_name, slot.players, deepcopy(slot.lineup),
            on_confirm=self._on_confirm,
            on_discard=self._show_setup,
            variants=variants, variant=slot.variant, load_variant=load_variant,
            size=squad_size(self.ds, cfg),
        )
        self.stack.addWidget(widget)
        present(self.stack, widget)

    def _show_setup(self):
        present(self.stack, self.setup_screen, call_on_show=False)

    def _on_confirm(self, data, variant="", players=None):
        self.setup_screen.refresh_after_lineup_edit(self._editing_side, data, variant, players)
        self._show_setup()
