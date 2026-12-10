"""
career/data.py — the data pack as a career reads it: the app's DataStore
(or any object with teams / players / stadiums / team_season / variants_of /
get_players) plus the few lookups careers need. Read only.
"""
from app import variants as V


class CareerData:
    """Wraps a DataStore; anything not defined here is the DataStore's own."""

    def __init__(self, ds):
        self._ds = ds

    def __getattr__(self, name):
        return getattr(self._ds, name)

    @property
    def store(self):
        return self._ds

    def get_players(self, player_ids, season):
        """ds.get_players with "_data_season": the season each record is from."""
        out = {}
        for pid in player_ids:
            p = self._ds.players.get(str(pid))
            if not p or not p.get("stats"):
                continue
            use = str(season) if str(season) in p["stats"] else str(
                min((int(y) for y in p["stats"]), key=lambda y: abs(y - int(season))))
            flat = {k: v for k, v in p.items() if k != "stats"}
            flat.update(p["stats"][use])
            flat["_data_season"] = use
            out[int(pid)] = flat
        return out

    def record(self, pid, season, exact=False):
        """A player's flattened record for `season` (nearest when not exact)."""
        p = self._ds.players.get(str(pid))
        if not p or not p.get("stats"):
            return None
        if exact and str(season) not in p["stats"]:
            return None
        return self.get_players([str(pid)], str(season)).get(int(pid))

    def latest_record_upto(self, pid, season):
        p = self._ds.players.get(str(pid))
        if not p or not p.get("stats"):
            return None
        earlier = sorted(s for s in p["stats"] if s <= str(season))
        return self.get_players([str(pid)], earlier[-1]).get(int(pid)) if earlier else None

    def roster_season(self, tid, season):
        """The data season a team plays `season` with: the latest one at or
        before it with a full squad, else the earliest later one."""
        from app.tournament import engine
        seasons = self._ds.teams.get(str(tid)) or {}
        return V.previous_season(seasons, season, lambda s: len(engine.usable_squad(self._ds, tid, s)) >= 22) \
            or V.previous_season(seasons, season)

    def kit_season(self, tid, season):
        """The data season whose kits (crest, name) a team wears in `season`."""
        seasons = self._ds.teams.get(str(tid)) or {}
        return V.previous_season(seasons, season, lambda s: bool((seasons.get(s) or {}).get("kits"))) \
            or V.previous_season(seasons, season)

    def team_name(self, tid, season=None):
        seasons = self._ds.teams.get(str(tid)) or {}
        if not seasons:
            return str(tid)
        s = V.previous_season(seasons, str(season)) if season else max(seasons, key=int)
        return (seasons.get(s) or {}).get("name", str(tid))

    def nations(self):
        out = {}
        for tid, seasons in self._ds.teams.items():
            info = seasons[max(seasons)]
            if isinstance(info, dict) and info.get("type") == "international":
                out[tid] = info.get("name", tid)
        return dict(sorted(out.items(), key=lambda kv: kv[1]))


def wrap(ds):
    return ds if isinstance(ds, CareerData) else CareerData(ds)
