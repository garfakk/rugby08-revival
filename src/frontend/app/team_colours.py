"""Each team's main and second colour, by season: the minimap, the
scoreboard and the supporters' clothes (backend/team_colours.py, crowd.py).

data/team_colours.json gives them for the teams of the data pack: {team id:
[{"primary", "secondary"}, {"from": season, ...}]}, a new entry only when a
team really changed colours; "crowd": "secondary" when the supporters wear
mostly the second one. The team editor's own choice is in the season
("colours"). A team with neither takes its kit's (match time).
"""
import json
import os
import re

from shared.config import config
from shared.log import get_logger
from shared.shirt_names import parse_color

log = get_logger(__name__)
KEYS = ("primary", "secondary")
_cache = {}


def _pack():
    path = os.path.join(config.mod_data_directory, "team_colours.json")
    try:
        stamp = (path, os.path.getmtime(path))
        if _cache.get("stamp") != stamp:
            with open(path, encoding="utf-8") as fh:
                _cache.update(stamp=stamp, data=json.load(fh))
        return _cache["data"]
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        log.warning(f"{path}: {e}")
        return {}


def _year(season):
    m = re.match(r"\d{4}", str(season))
    return int(m.group()) if m else 0


def of(team_id, season, info=None) -> dict:
    """{"primary": "#rrggbb", "secondary": ...} of a team's season ({} or
    one of them missing: not known). `info`: the season's own record."""
    out = {}
    for entry in _pack().get(str(team_id)) or []:
        if _year(season) >= entry.get("from", 0):
            out = {k: entry[k] for k in KEYS if entry.get(k)}
    own = (info or {}).get("colours") or {}
    out.update({k: own[k] for k in KEYS if parse_color(own.get(k))})
    return out


def rgb(team_id, season, info=None) -> list:
    """[(r, g, b) main, second]; [] when the main one isn't known."""
    found = of(team_id, season, info)
    out = [parse_color(found.get(k)) for k in KEYS]
    return [c for c in out if c] if out[0] else []


def crowd_rgb(team_id, season, info=None) -> list:
    """rgb() as the supporters wear them, the one most of them wear first."""
    entry = {}
    for e in _pack().get(str(team_id)) or []:
        if _year(season) >= e.get("from", 0):
            entry = e
    out = rgb(team_id, season, info)
    return out[::-1] if entry.get("crowd") == "secondary" else out


def set_own(seasons, team_id, season, key, value):
    """The team editor's choice (`value` "" = back to the pack's) for `season`
    and the seasons that had the same colour."""
    before = of(team_id, season, seasons.get(season)).get(key)
    for s, info in seasons.items():
        if s != season and of(team_id, s, info).get(key) != before:
            continue
        own = dict(info.get("colours") or {})
        own.pop(key, None)
        if value and value != of(team_id, s).get(key):
            own[key] = value
        if own:
            info["colours"] = own
        else:
            info.pop("colours", None)
