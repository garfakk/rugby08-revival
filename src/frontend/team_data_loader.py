"""
team_data_loader.py — Loads team and player data from disk.
"""
import copy
import os
import json


from shared.log import get_logger

log = get_logger(__name__)


class TeamDataLoader:
    def __init__(self, teams_dir: str, players_dir: str, show_no_kit: bool = False):
        self.teams_dir = teams_dir
        self.players_dir = players_dir
        self.teams_folder_path: dict[str, str] = {}
        # Which file each record was actually read from. Both directories can
        # hold several files defining the same ids (a team folder with a
        # "(copy)" beside its real json, two player files listing the same
        # roster), and the last one read wins — so an editor that wants to
        # write a record back has to be told where it came from rather than
        # guessing at a filename.
        self.teams_file_path: dict[str, str] = {}
        self.players_file_path: dict[str, str] = {}
        # Every file that defines each player id, in load order (the last
        # one is the one in effect). More than one entry means the same
        # player is defined twice and only the last copy is used.
        self.players_sources: dict[str, list] = {}
        # Every team id found in ANY *.json under a team folder, loaded or
        # not — a new team must not reuse an id an ignored file already has.
        self.team_json_ids: dict[str, list] = {}
        # Every team as stored in its file, disabled seasons included: what
        # the user's edits (app/user_edits.py) are compared with.
        self.teams_raw: dict[str, dict] = {}
        # Seasons saved with errors ("draft": true): kept for the team editor,
        # never offered to the rest of the mod until they are fixed.
        self.team_drafts: dict[str, dict] = {}
        # Seasons with a squad but no kit yet ("noKit": true) the mod does
        # not show: kept for the team editor (see split).
        self.team_no_kit: dict[str, dict] = {}
        # Settings › Seasons Without Kits: a noKit season joins the mod in
        # the kit of the nearest season that has one (borrow_kits).
        self.show_no_kit = show_no_kit

    @staticmethod
    def team_json_name(folder_name: str) -> str:
        """The only file a team folder is loaded from."""
        return f"{folder_name.lower().replace(' ', '_')}.json"

    @staticmethod
    def is_draft(info) -> bool:
        return isinstance(info, dict) and info.get("draft") is True and info.get("enabled") is not False

    @staticmethod
    def is_no_kit(info) -> bool:
        """A season with its squad but no kit yet ("noKit": true)."""
        return (isinstance(info, dict) and info.get("noKit") is True
                and info.get("enabled") is not False and info.get("draft") is not True)

    @staticmethod
    def enabled_seasons(seasons: dict) -> dict:
        """The seasons the mod uses as stored: not disabled, not a draft, not
        waiting for a kit."""
        return {s: info for s, info in seasons.items()
                if not (isinstance(info, dict) and (info.get("enabled") is False
                                                    or info.get("draft") is True
                                                    or info.get("noKit") is True))}

    @staticmethod
    def draft_seasons(seasons: dict) -> dict:
        """The seasons saved with errors: only the team editor lists them."""
        return {s: info for s, info in seasons.items() if TeamDataLoader.is_draft(info)}

    @staticmethod
    def no_kit_seasons(seasons: dict) -> dict:
        return {s: info for s, info in seasons.items() if TeamDataLoader.is_no_kit(info)}

    @staticmethod
    def has_own_kit(info) -> bool:
        kits = (info or {}).get("kits") or {}
        return any(isinstance(k, dict) and k.get("frontKitFile") for k in kits.values())

    @staticmethod
    def kit_source(seasons: dict, season) -> str:
        """The season whose kit a noKit `season` wears: the nearest earlier
        one with a kit of its own, else the nearest later one; "" if none.
        Disabled seasons, drafts and other noKit seasons never lend one."""
        lenders = []
        for s, info in seasons.items():
            if str(s) == str(season) or not TeamDataLoader.has_own_kit(info):
                continue
            if info.get("enabled") is False or info.get("draft") is True or info.get("noKit") is True:
                continue
            try:
                lenders.append(int(s))
            except ValueError:
                continue
        try:
            year = int(season)
        except ValueError:
            return ""
        earlier = [y for y in lenders if y < year]
        later = [y for y in lenders if y > year]
        if earlier:
            return str(max(earlier))
        return str(min(later)) if later else ""

    @staticmethod
    def borrow_kit(seasons: dict, season) -> dict | None:
        """A copy of noKit `season` in the kit of its kit_source (and that
        season's crest, ball and banners where its own are blank). The keys
        taken are under "_borrowed" with their own values, so a save puts
        them back (game_data.strip_borrowed). None: no season to borrow from."""
        source = TeamDataLoader.kit_source(seasons, season)
        if not source:
            return None
        info, lender = seasons[season], seasons[source]
        out = copy.deepcopy(info)
        borrowed = {"kits": copy.deepcopy(info.get("kits"))}
        out["kits"] = copy.deepcopy(lender.get("kits") or {})
        for key in ("logos", "ball", "banners"):
            own = info.get(key)
            blank = not any((own or {}).values()) if isinstance(own, dict) else not own
            if blank and lender.get(key):
                borrowed[key] = copy.deepcopy(own)
                out[key] = copy.deepcopy(lender[key])
        out["_borrowed"] = borrowed
        return out

    @staticmethod
    def split(seasons: dict, show_no_kit: bool):
        """A team's seasons as stored -> (the mod's, drafts, hidden noKit).
        With show_no_kit the noKit seasons that can borrow a kit are the
        mod's, as borrow_kit copies; the rest stay with the editor."""
        seasons = seasons or {}
        live = TeamDataLoader.enabled_seasons(seasons)
        drafts = TeamDataLoader.draft_seasons(seasons)
        hidden = {}
        for s, info in TeamDataLoader.no_kit_seasons(seasons).items():
            dressed = TeamDataLoader.borrow_kit(seasons, s) if show_no_kit else None
            if dressed is None:
                hidden[s] = info
            else:
                live[s] = dressed
        return dict(sorted(live.items())), drafts, hidden

    def sync_team(self, teams: dict, tid, seasons) -> None:
        """Put one team's `seasons` (as stored) into `teams`, `team_drafts`
        and `team_no_kit`."""
        live, drafts, hidden = self.split(seasons, self.show_no_kit)
        for registry, found in ((teams, live), (self.team_drafts, drafts),
                                (self.team_no_kit, hidden)):
            if found:
                registry[tid] = found
            else:
                registry.pop(tid, None)

    def load_teams(self) -> dict:
        """Return {team_id: {season: {...}}} for every team folder found."""
        teams = {}
        if not os.path.isdir(self.teams_dir):
            log.warning(f"teams directory not found: {self.teams_dir}")
            return teams

        for folder_name in sorted(os.listdir(self.teams_dir)):
            folder_path = os.path.join(self.teams_dir, folder_name)
            if not os.path.isdir(folder_path):
                continue
            for fname in sorted(os.listdir(folder_path)):
                if not fname.endswith(".json"):
                    continue
                try:
                    with open(os.path.join(folder_path, fname), "r", encoding="utf-8") as fh:
                        ids = [str(k) for k in json.load(fh)]
                    self.team_json_ids[os.path.join(folder_path, fname)] = ids
                except Exception:
                    pass
            json_path = os.path.join(folder_path, self.team_json_name(folder_name))
            if not os.path.exists(json_path):
                continue
            try:
                with open(json_path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                team_id = next(iter(data))
                self.teams_folder_path[team_id] = folder_path
                self.teams_file_path[team_id] = json_path
                # A season with "enabled": false stays in the file but is not
                # loaded, so no screen offers it. A team with no enabled
                # season is left out altogether. A draft is not loaded either
                # (see team_drafts).
                for tid, seasons in data.items():
                    self.teams_raw[tid] = seasons
                    self.sync_team(teams, tid, seasons)
            except Exception as e:
                log.error(f"Error loading team '{folder_name}': {e}")

        return teams

    def load_players(self) -> dict:
        """Return {player_id: {...}} for every .json file in the players directory. Handles both dict and list formats."""
        players = {}
        if not os.path.isdir(self.players_dir):
            log.warning(f"players directory not found: {self.players_dir}")
            return players

        duplicates = 0
        # Sorted, so which duplicate wins is the same on every machine and
        # every run instead of whatever order the filesystem returns.
        for fname in sorted(os.listdir(self.players_dir)):
            if not fname.endswith(".json"):
                continue
            fpath = os.path.join(self.players_dir, fname)
            try:
                with open(fpath, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    entries = [(str(pid), pdata) for pid, pdata in data.items()]
                elif isinstance(data, list):
                    entries = [(str(p.get("id") or p.get("player_id") or p.get("display_name")
                                    or len(players) + 1), p) for p in data]
                else:
                    log.warning(f"Unexpected data format in '{fname}': {type(data)}")
                    continue
                for pid, pdata in entries:
                    if pid in players:
                        duplicates += 1
                    players[pid] = pdata
                    self.players_file_path[pid] = fpath
                    self.players_sources.setdefault(pid, []).append(fpath)
            except Exception as e:
                log.error(f"Error loading players file '{fname}': {e}")

        if duplicates:
            log.warning(f"{duplicates} player ids are defined in more than one file;"
                  f" the last file read wins.")
        return players
