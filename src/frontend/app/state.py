"""
app/state.py — DataStore + MatchConfig
=========================================
DataStore loads teams/players/stadiums/tournaments ONCE, at startup, instead
of synchronously inside the old TeamSelectionWidget.__init__. MatchConfig is
the single source of truth the match-setup screen edits; match_data_builder
consumes it to produce the backend dict.
"""
import os
import random
from dataclasses import dataclass, field
from typing import Optional

from PyQt5.QtCore import QObject, pyqtSignal

from app import variants as V
from app import game_data as G
from app import user_stadiums
from app import referees
from app.team_browse import GROUPS, info_group
from app.user_edits import EditStore, KINDS
from shared.user_prefs import user_prefs
from team_data_loader import TeamDataLoader
from stadium_data_loader import StadiumDataLoader
from tournament_data_loader import TournamentDataLoader
from shared.config import config
from shared import kit_files
from shared import mod_overlay
from shared.app_paths import user_data_directory

def _group_key(group):
    try:
        return (0, GROUPS.index(group), "")
    except ValueError:
        return (1, 0, group)


def clear_data_caches():
    """Forget what was worked out from the mod data and kept for the whole
    run without checking the files again (crests, the competitions' team
    lists, stadium dressing looks): after a data update, read it afresh."""
    from app import dressing
    from screens.tournament import common
    common._CREST_CACHE.clear()
    dressing._TEMPLATES = None
    dressing._LOOKS.clear()


class DataEvents(QObject):
    """Broadcast when a record is saved, created or deleted, so every screen
    showing it (the other editor, match setup) can refresh instead of
    displaying what was true when it was last opened."""
    team_changed = pyqtSignal(str)
    team_removed = pyqtSignal(str)
    player_changed = pyqtSignal(str)
    player_removed = pyqtSignal(str)


def _apply_edits(loader, teams, players, edits):
    """Lay the user's edits over what the loader read from the pack, and
    register where the records the user created belong."""
    for tid in edits.reconcile("teams", loader.teams_raw, loader.teams_file_path):
        seasons = loader.teams_raw.get(tid)
        loader.sync_team(teams, tid, seasons)
        if seasons is not None and tid not in loader.teams_file_path:
            path = edits.pack.abspath(edits.get("teams", tid)["home"])
            loader.teams_file_path[tid] = path
            loader.teams_folder_path[tid] = os.path.dirname(path)
            loader.team_json_ids.setdefault(path, []).append(tid)
    for pid in edits.reconcile("players", players, loader.players_file_path):
        if pid not in players:
            loader.players_file_path.pop(pid, None)
            loader.players_sources.pop(pid, None)
        elif pid not in loader.players_file_path:
            path = edits.pack.abspath(edits.get("players", pid)["home"])
            loader.players_file_path[pid] = path
            loader.players_sources[pid] = [path]


class DataStore:
    """Loads once; every screen reads through this instead of re-loading."""

    def __init__(self, raw=None):
        """`raw` is what read_files() returned, possibly from another thread:
        the JSON parsing is the slow part and needs no Qt, so start-up does
        it behind the splash without stalling its animation."""
        (self.teams, self.players, self.teams_folder_path, self.teams_file_path,
         self.players_file_path, self.players_sources, self.team_json_ids,
         self.stadiums, self.tournaments, self.tournaments_folder_path,
         self.edits, self.team_drafts, self.team_no_kit) = raw or self.read_files()
        # saves go to the user's edits (or, maintainer, to the pack files)
        G.set_edit_store(self.edits, into_pack=config.save_edits_to == "mod")
        # every stadium (the stadium editor) and the ones played: a stadium
        # switched off there is left out of quick match, tournaments, challenges
        self.all_stadiums = self.stadiums
        self.stadiums = {}
        self.sync_stadiums()
        # the referees a match can have (app/referees.py; expert mode)
        self.referees = referees.load()
        self.events = DataEvents()

    @staticmethod
    def read_files():
        """Every data file parsed; touches no Qt object, so it can run on a
        worker thread."""
        loader = TeamDataLoader(config.directory_teams, config.directory_players,
                                show_no_kit=user_prefs.show_no_kit)
        teams = loader.load_teams()
        players = loader.load_players()
        edits = EditStore(config.directory_user_edits, config.mod_data_directory,
                          config.data_version,
                          user_files=mod_overlay.overlay_directory(user_data_directory()),
                          release_root=config.pack_directory).load()
        edits.enabled = user_prefs.use_edits
        if edits.enabled:
            _apply_edits(loader, teams, players, edits)
        # older squad variants could carry kits: they now live in the kit;
        # edits made before the kits were packed name the old .png files
        for registry in (teams, loader.team_drafts, loader.team_no_kit):
            for tid, seasons in registry.items():
                for info in seasons.values():
                    V.migrate_season(info)
                    kit_files.migrate_kit_files(info, loader.teams_folder_path.get(tid, ""))
        stadiums = StadiumDataLoader(config.directory_stadiums).load_stadiums()
        user_stadiums.apply(stadiums, edits.enabled)   # the stadium editor's edits (user_data)
        tournament_loader = TournamentDataLoader(config.directory_competitions)
        tournaments = tournament_loader.load_tournaments()
        # Where each record came from, so the editors can write it back to
        # the file it was actually read from (see TeamDataLoader).
        return (teams, players, loader.teams_folder_path, loader.teams_file_path,
                loader.players_file_path, loader.players_sources, loader.team_json_ids,
                stadiums, tournaments, tournament_loader.tournaments_folder_path, edits,
                loader.team_drafts, loader.team_no_kit)

    def sync_stadiums(self):
        """ds.stadiums again from all_stadiums: the ones switched on (same
        dict, changed in place, so holders of it see the change)."""
        playing = {sid: info for sid, info in self.all_stadiums.items()
                   if not isinstance(info, dict) or user_stadiums.enabled(info)}
        self.stadiums.clear()
        self.stadiums.update(playing)

    # ── the user's files (shared/mod_overlay.py, user_data/mod_data) ──────
    @staticmethod
    def place_user_file(rel, source):
        """Keep the file `source` as the user's `rel` ("players/heads/x.big")
        in user_data/mod_data, where no release erases it. True when it is
        usable before a restart (see mod_overlay.place_file)."""
        return mod_overlay.place_file(user_data_directory(), rel, source,
                                      config.mod_data_directory, config.pack_directory)

    # ── the user's edits (app/user_edits.py) ──────────────────────────────
    def import_edits(self, path, place=None):
        """Take an edits export in (EditStore.import_bundle) and merge each
        record with the pack as installed here, as at start-up."""
        out = self.edits.import_bundle(path, place=place)
        for kind, rid in out["records"]:
            self.edits.conflicts.pop((kind, rid), None)
            self.edits._recheck(kind, rid)
            self.refresh_record(kind, rid)
        return out

    def promote_edits(self, keys):
        """Write the edits `keys` [(kind, id)] into the data pack files (the
        maintainer integrating them); each then leaves the user's edits.
        Records with conflicts are skipped. Returns how many were written."""
        written = 0
        with G.writing_pack():
            for kind, rid in keys:
                env = self.edits.get(kind, rid)
                if env is None or (kind, rid) in self.edits.conflicts:
                    continue
                path = self.edits.pack.abspath(env["home"])
                if not path:
                    raise G.SaveError(f"{kind} {rid}: no data pack file recorded")
                # the user's record merged with the pack as installed (an
                # imported edit's base can be an older release)
                mine = self.edits.effective(kind, rid)
                exists = os.path.isfile(path)
                if kind == "players":
                    if mine is None:
                        if exists:
                            G.delete_player(path, rid)
                    elif exists:
                        G.save_player(path, rid, mine)
                    else:
                        raise G.SaveError(f"player {rid}: {env['home']} is not in the data pack")
                elif mine is None:
                    if exists:
                        G.delete_team(path, rid)
                elif exists:
                    G.save_team(path, rid, mine)
                else:
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    G.create_team_file(path, rid, mine)
                self.edits._drop(kind, rid)
                self.refresh_record(kind, rid, home=env["home"])    # as written (edits off too)
                written += 1
        return written

    def set_edits_enabled(self, on):
        """Use the user's edits or not (kept either way), from now on and at
        the next starts: every edited record is re-read and the screens told."""
        on = bool(on)
        user_prefs.use_edits = on
        user_prefs.save()
        if on == self.edits.enabled:
            return
        self.edits.enabled = on
        self.edits.conflicts.clear()
        for kind in KINDS:
            for rid in list(self.edits.envelopes[kind]):
                if on:
                    self.edits._recheck(kind, rid)
                self.refresh_record(kind, rid)

    def refresh_record(self, kind, rid, home=""):
        """Re-read one team or player as it is now (pack + the user's edit),
        after its edit was resolved, reverted or imported, and tell the
        screens. `home`: its pack file (pack-relative), when the edit that
        knew it is gone."""
        rid = str(rid)
        env = self.edits.get(kind, rid)
        home = home or (env["home"] if env else "")
        if not self.edits.enabled:
            env = None              # edits off: the pack's record
        if kind == "players":
            path = self.players_file_path.get(rid) or self.edits.pack.abspath(home)
            record = (self.edits.effective(kind, rid) if env else
                      self.edits.pack.record(self.edits.pack.relpath(path), rid))
            if record is None:
                if rid in self.players:
                    self.unregister_player(rid)
            else:
                self.register_player(rid, record, path)
            return
        path = self.teams_file_path.get(rid) or self.edits.pack.abspath(home)
        record = (self.edits.effective(kind, rid) if env else
                  self.edits.pack.record(self.edits.pack.relpath(path), rid))
        live, drafts, hidden = TeamDataLoader.split(record or {}, user_prefs.show_no_kit)
        if not live and not drafts and not hidden:
            if rid in self.teams or rid in self.team_drafts or rid in self.team_no_kit:
                self.unregister_team(rid)
            return
        for info in [*live.values(), *drafts.values(), *hidden.values()]:
            V.migrate_season(info)
            kit_files.migrate_kit_files(info, os.path.dirname(path))
        self.register_team(rid, record, os.path.dirname(path), path)

    # ── registry updates made by the editors ──────────────────────────────
    def players_files(self) -> list:
        d = config.directory_players
        if not os.path.isdir(d):
            return []
        return [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.endswith(".json")]

    def set_team_seasons(self, tid, seasons):
        """A team's seasons as the editor holds them: the ones with no
        errors are the mod's, the drafts (saved with errors) stay with the
        editor only, and so do the seasons waiting for a kit unless
        Settings › Seasons Without Kits dresses them in another season's."""
        seasons = {s: G.strip_borrowed(info) for s, info in (seasons or {}).items()}
        live, drafts, hidden = TeamDataLoader.split(seasons, user_prefs.show_no_kit)
        for registry, found in ((self.teams, live), (self.team_drafts, drafts),
                                (self.team_no_kit, hidden)):
            if found:
                registry[tid] = found
            else:
                registry.pop(tid, None)

    def team_seasons(self, tid) -> dict:
        """Every season of a team the editor shows, as stored: the mod's,
        the drafts and the ones waiting for a kit (never in a borrowed kit)."""
        merged = {**(self.teams.get(tid) or {}), **(self.team_drafts.get(tid) or {}),
                  **(self.team_no_kit.get(tid) or {})}
        return {s: G.strip_borrowed(info) for s, info in sorted(merged.items())}

    def team_ids(self) -> list:
        """Every team the editor lists, drafts and kitless ones included."""
        return list(dict.fromkeys([*self.teams, *self.team_drafts, *self.team_no_kit]))

    @staticmethod
    def _forget_crests(tid):
        """The tournament screens keep crests per team: an edited logo shows."""
        from screens.tournament import common
        for key in [k for k in common._CREST_CACHE if k[0] == tid]:
            del common._CREST_CACHE[key]

    def register_team(self, tid, seasons, folder, json_path):
        self._forget_crests(tid)
        self.set_team_seasons(tid, seasons)
        self.teams_folder_path[tid] = folder
        self.teams_file_path[tid] = json_path
        self.team_json_ids.setdefault(json_path, [])
        if tid not in self.team_json_ids[json_path]:
            self.team_json_ids[json_path].append(tid)
        self.events.team_changed.emit(tid)

    def unregister_team(self, tid):
        self._forget_crests(tid)
        path = self.teams_file_path.pop(tid, None)
        self.teams.pop(tid, None)
        self.team_drafts.pop(tid, None)
        self.team_no_kit.pop(tid, None)
        self.teams_folder_path.pop(tid, None)
        if path:
            self.team_json_ids.pop(path, None)
        self.events.team_removed.emit(tid)

    def register_player(self, pid, record, path):
        self.players[pid] = record
        self.players_file_path[pid] = path
        sources = self.players_sources.setdefault(pid, [])
        if path not in sources:
            sources.append(path)
        self.events.player_changed.emit(pid)

    def unregister_player(self, pid):
        self.players.pop(pid, None)
        self.players_file_path.pop(pid, None)
        self.players_sources.pop(pid, None)
        self.events.player_removed.emit(pid)

    def memberships(self, pid, with_variants=False) -> list:
        """[(team_id, team name, season, shirt)] for every squad listing
        `pid`. The squad list IS the shirt assignment, so index+1 is the
        number he wears. `with_variants` adds a 5th item, the variant id
        ("" = the season's default squad), and lists variant squads too."""
        found = []
        for tid, seasons in self.teams.items():
            for season, info in seasons.items():
                for variant in [V.DEFAULT] + (V.variant_ids(info) if with_variants else []):
                    if variant and "players" not in V.overrides(info, variant):
                        continue          # same squad as the default: listed once
                    block = V.resolve(info, variant) if variant else info
                    for index, listed in enumerate(str(p) for p in block.get("players", [])):
                        if listed == str(pid):
                            entry = (tid, block.get("name", tid), season, index + 1)
                            found.append(entry + (variant,) if with_variants else entry)
        return sorted(found, key=lambda e: (e[2], e[1]), reverse=True)

    # ── resolved team blocks (default squad or a competition variant) ─────
    def team_season(self, team_id, season, variant=V.DEFAULT, exact=True) -> dict:
        """Season block as `variant` sees it — a copy; see app/variants.py.
        `exact` (default): {} when the team has no such season."""
        return V.team_season(self.teams, team_id, season, variant, exact=exact)

    def variants_of(self, team_id, season) -> list:
        """Variant ids the team has in `season` (no default)."""
        return V.variant_ids(self.teams.get(str(team_id), {}).get(str(season), {}))

    # ── convenience lookups shared by every screen that touches teams ──────
    def seasons(self) -> list:
        return sorted({s for t in self.teams.values() for s in t})

    def all_groups(self) -> list:
        """Every group a team is in: the standard ones first, then the rest."""
        return sorted({info_group(info) for t in self.teams.values() for info in t.values()},
                      key=_group_key)

    def categories_for(self, season: str) -> list:
        """The groups with a team in `season` (what the classic picker calls
        its categories)."""
        return sorted({info_group(info[season]) for info in self.teams.values() if season in info},
                      key=_group_key)

    def teams_in_season(self, season: str) -> list:
        """[(team_id, name)] for every team that exists in `season`, across
        all categories, sorted by name — the match-setup team picker doesn't
        expose a separate category control, so this ignores category."""
        if not season:
            return []
        return sorted(
            ((tid, info[season]["name"]) for tid, info in self.teams.items() if season in info),
            key=lambda t: t[1],
        )

    def teams_for(self, season: str, category: str) -> dict:
        return {
            tid: info[season]
            for tid, info in self.teams.items()
            if season in info and info_group(info[season]) == category
        }

    def random_team(self, season: str) -> tuple:
        cats = self.categories_for(season)
        if not cats:
            return None, None
        cat = random.choice(cats)
        teams = self.teams_for(season, cat)
        if not teams:
            return None, None
        tid = random.choice(list(teams.keys()))
        return tid, cat

    def get_players(self, player_ids: list, season: str) -> dict:
        result = {}
        for pid in player_ids:
            if pid not in self.players:
                continue
            p = self.players[pid]
            if "stats" not in p:
                continue
            use_season = (
                season if season in p["stats"]
                else str(min((int(y) for y in p["stats"]), key=lambda y: abs(y - int(season))))
            )
            flat = {k: v for k, v in p.items() if k != "stats"}
            flat.update(p["stats"][str(use_season)])
            result[int(pid)] = flat
        return result

    def get_lineup(self, team_id: str, season: str, variant: str = V.DEFAULT) -> dict:
        team = self.team_season(team_id, season, variant)
        return {"players_id": team["players"], "roles": team["roles"], "set_plays": team["setPlays"]}


@dataclass
class TeamSlot:
    """One side's in-progress selection. `variant` picks a competition
    squad/look inside the season ("" = the season's default) — every read of
    the team goes through `info()`, never ds.teams[...] directly.
    `kit_variant` is a variant of the picked kit itself (a tournament patch…,
    "" = the plain kit), independent of the squad variant; a kit without it
    is worn plain."""
    team_id: Optional[str] = None
    season: Optional[str] = None
    variant: str = ""
    kit_index: int = 0
    kit_variant: str = ""
    # Kit file fields (frontKitFile/backKitFile/previewFile, team-folder relative)
    # replacing the picked kit's — a challenge's own kit, see app/challenges.
    kit_override: dict = field(default_factory=dict)
    lineup: dict = field(default_factory=dict)
    players: dict = field(default_factory=dict)
    # The season players' ages are counted in ("" = `season`): a career
    # plays years past the data season its kits come from.
    age_season: str = ""

    def info(self, ds) -> dict:
        """The resolved team block for this slot ({} when unset)."""
        if not (self.team_id and self.season):
            return {}
        return ds.team_season(self.team_id, self.season, self.variant)

    def kits(self, ds) -> dict:
        """The kits `kit_index` picks from ({} when unset), as stored."""
        return self.info(ds).get("kits", {})

    def kit_key(self, ds) -> str:
        keys = list(self.kits(ds))
        return keys[self.kit_index % len(keys)] if keys else ""

    def kit(self, ds) -> dict:
        """The picked kit with `kit_variant` and `kit_override` applied ({}
        when none)."""
        kits = self.kits(ds)
        kit = V.resolve_kit(kits[self.kit_key(ds)], self.kit_variant) if kits else {}
        kit.update(self.kit_override or {})
        return kit


# The game's four input devices, as (slot_id, kind, label). Slot n becomes the
# .mis c(n-1) attribute (backend.game_files_processor.create_mission_file) the
# reR08 controllers patch applies to device n-1: the keyboard is device 0, the
# gamepads follow in the order the game finds them.
CONTROLLER_SLOTS = (
    (1, "kbd", "KEYBOARD"),
    (2, "pad", "GAMEPAD 1"),
    (3, "pad", "GAMEPAD 2"),
    (4, "pad", "GAMEPAD 3"),
)


def controllers_for(zones):
    """MatchConfig.controllers from the devices' lanes, in slot order (the
    keyboard, then each connected pad): slots past the list are off."""
    return {slot_id: {"kind": kind, "label": label,
                      "zone": zones[i] if i < len(zones) else "none"}
            for i, (slot_id, kind, label) in enumerate(CONTROLLER_SLOTS)}


@dataclass
class MatchConfig:
    """The in-progress match selection — the single source of truth the
    match-setup screen edits, and what match_data_builder consumes."""
    home: TeamSlot = field(default_factory=TeamSlot)
    away: TeamSlot = field(default_factory=TeamSlot)

    # Backend only takes one competition for the whole match (tournament
    # logo/pads/pitch overlay are match-wide) — mirrors the home card's own
    # competition picker; see MatchSetupScreen.on_team_changed.
    shared_tournament: Optional[dict] = None

    stadium: Optional[dict] = None
    ball_choice: Optional[dict] = None
    # Stadium dressing (app/dressing.py): set references, None = the
    # stadium's own. A competition applied to the match sets them too.
    pads: Optional[str] = None      # post pads + corner flags
    posts: Optional[str] = None     # post + crossbar colours
    adboards: Optional[str] = None  # ad boards

    difficulty: str = "elite"  # club, pro, elite (stock levels), legend, immortal — see app/difficulty.py
    halftime_length: str = "5m"  # 2m, 5m, 10m, 20m, 40m — matches backend gsv.halftime_length / stock game's 5 levels
    home_team_side: str = "random"  # random, left, right — resolved to left/right at kick-off
    kick_off: str = "random"
    match_type: str = "exhibition"  # matches backend gsv.match_type
    match_subtype: str = "none"  # matches backend gsv.match_subtype
    environment: str = "day"  # day, night, overcast, cold — reR08 ENABLE_ENVIRONMENT;
                              # actual default is the selected stadium's first listed one
                              # (see MatchSetupScreen._sync_environment_choices)
    # "default" = the stadium's own pitch, unmodified (reR08 patches_dll
    # treats any non-whitelisted value as "stock behaviour", so this needs
    # no special-casing downstream).
    pitch_texture: str = "default"  # a gsv.pitch_textures name, e.g. Reg2_08_muddy_n — reR08 ENABLE_PITCH
    rain: bool = False  # reR08 ENABLE_WEATHER (precipitation on/off)
    fog: str = "off"    # rugby08patches.dll fog: gsv.fog_levels
    pitch_logo_choice: str = "none"  # tournament id, or "none"
    # Tournament id whose logo fills the tournament logo slot (scoreboard,
    # menus); "" = none chosen, the home team's crest is used
    tournament_logo_choice: str = ""

    # slot_id -> {"kind": "kbd"|"pad", "label": str, "zone": "home"|"away"|"none"}
    # (slot ids: CONTROLLER_SLOTS)
    controllers: dict = field(default_factory=dict)
    # In the game, no device can join a team given no human above (reR08
    # controller_lock: the pause-menu controller screen can't move anyone to
    # the opponent). Tournament (one managed side) and challenge matches; quick
    # match and tournament matches between two managed teams leave it off.
    lock_controllers: bool = False
    # The quit popup's Restart Match in the game (reR08 match_restart): quick
    # match only; a tournament or challenge result can't be replayed in game.
    restart_allowed: bool = True
    # Laws (rugby08patches.dll rule_5022 / rule_22m): the 50/22, and the 22m
    # gain in ground lost when the ball was taken back into the 22. Both are
    # current law; a tournament sets them by its era.
    law_5022: bool = True
    law_22m: bool = True
    # rugby08patches.dll penalty_touch_end (+ cpu_penalty_touch): after 80
    # minutes a penalty kicked to touch gets its line-out (the CPU knows it)
    law_penalty_touch: bool = True
    # 23 players a side (rugby08patches.dll squad_23), or 22; None = as in the
    # two teams' seasons (app/matchday.py)
    squad_23: Optional[bool] = None
    # The crowd (backend crowd): how full the stands are (crowd.SIZES), how
    # many % are neutral (the others in their team's colours), a quieter crowd. Defaults = the game's own.
    crowd_size: str = "full"
    crowd_neutral: int = 25
    crowd_mood: str = "normal"
    # A special match ("Final 2027"): its stadium flags and a banner of its own
    # (app/event_banner); "" = an ordinary one
    occasion: str = ""
    # The grass's stripes (backend/pitch_stripes values), None = the stadium's
    mowing: Optional[dict] = None
    # A career match's own crowd: how full the ground is (0..1) and the shares
    # of fans in the home and the away team's colours (None: the choices above)
    crowd_fill: Optional[float] = None
    crowd_fans: Optional[tuple] = None
    # The ad boards' motion (backend/ad_scroll): "static", "scrolling", or
    # "" = the stadium's own
    ad_motion: str = ""
    # The referee (app/referees.py): an id, referees.RANDOM, or "" = the
    # game's own. A tournament (expert mode only) draws one per fixture.
    referee: str = ""
    # The referee's kit (app/referees.py): "" = his own, or a kit
    referee_kit: str = ""
    # Who gets the close calls (app/referee_profile.favour), None = as this
    # referee is with a home crowd
    referee_favour: Optional[int] = None

    # ── Advanced/.mis fields (config.advanced_user) ─────────────────────
    # Only reachable from the ADVANCED pane's extra sections, which only
    # exist when config.advanced_user is True — see
    # screens/match_setup.py::MatchSetupScreen._build_advanced_panel and
    # backend/game_specific_variables.py for the verified value lists.
    # Every field here defaults to a "stock" sentinel (None / "stock" /
    # False / empty) that match_data_builder + game_files_processor treat
    # as "omit the .mis attribute entirely" — so a match built with
    # advanced_user off, or with the advanced panel never opened, produces
    # the exact same mission file as before these fields existed.
    wind_power: Optional[int] = None       # 0..4, reR08 ENABLE_WIND band; None = stock random wind, rolled by the backend
    wind_dir_deg: float = 0.0              # compass bearing; only used when wind_power is set
    precip_mode: str = "stock"             # stock, none, rain, snow — overrides `rain` above when set
    snow_intensity: Optional[float] = None  # 0..26, reR08 ENABLE_SNOWFX
    breath: Optional[bool] = None          # None=stock, reR08 ENABLE_BREATH otherwise
    anthem: str = "auto"                   # auto, home, away, off — gsv.anthem_choices
    haka_home: bool = False                # reR08 ENABLE_HAKA
    haka_away: bool = False
    trophy_lift: str = "stock"             # stock, off, on, <trophy name> — reR08 ENABLE_TROPHY_LIFT
    trophy_lifter: str = ""                # who lifts per result, "" = the winner (tournament/trophy.py)
    # the competition's own trophy (competition_branding.apply): {"ceremony":
    # a trophy_lift_choices name, "model"/"texture": paths under mod data}
    trophy: dict = field(default_factory=dict)
    stadium_flags: Optional[bool] = None   # None=stock, reR08 ENABLE_STADIUM_FLAGS otherwise
    kick_assist: bool = False              # reR08 ENABLE_EASY_GOALKICK (needs wind)

    # Hand-authored mission state — EXPERIMENTAL (see the writer's own
    # comment in game_files_processor.create_mission_file): the schema is
    # verified against 93 stock .mis files, the runtime behaviour of
    # anything but a plain kickoff dropped into an exhibition match is not.
    mission_mode_name: str = ""            # "", "KICK OFF", "FORMATION", "LINE OUT", "PEN K", "FREE"
    mission_mode_time: Optional[int] = None    # seconds into the half
    mission_mode_period: Optional[int] = None
    # Restart position(s) that go with the start mode above (scrum/lineout/
    # penalty placement) — stock missions carry 0-2 of these.
    # [{"script_name": "", "controller": 0, "team": "home", "player": 0,
    #   "angle": None, "x": None, "y": None, "z": None}, ...]
    mission_nis: list = field(default_factory=list)
    # [{"type": "SS_TRY", "team": "home", "player": 11, "time": 310}, ...]
    score_events: list = field(default_factory=list)
    # [{"type": "WinGame", "mustpass": True, "stringid": "",
    #   "parameters": [{"name": "amount", "value": 1}, ...]}, ...]
    objectives: list = field(default_factory=list)
    # Referee cards at set minutes (reR08 ENABLE_CARDS, .mis <EVENTS><CARD>):
    # [{"team": "home", "jersey": 12, "type": "yellow", "minute": 46}, ...]
    cards: list = field(default_factory=list)

    def controller_counts(self):
        home = sum(1 for c in self.controllers.values() if c["zone"] == "home")
        away = sum(1 for c in self.controllers.values() if c["zone"] == "away")
        return home, away

    def is_ready(self) -> bool:
        # No controller assigned is fine: CPU vs CPU.
        return bool(self.home.team_id and self.away.team_id)
