"""
career/model.py — a career save: one JSON per career in <user_data>/career/<id>/career.json.

  data         everything plain (setup, clubs, finance, staff, inbox, honours...)
  players      {pid: PlayerState}: ONE store shared by every tournament of the
               season (t.players is this very dict), so an injury in a Six
               Nations match is the club's problem too
  tournaments  the season's Tournament objects (league first)

Tournaments are saved without their players (stored once in the career).
Finished seasons go to <saves>/<id>/season_<year>.json.
"""
import copy
import json
import os
import random
import threading
import uuid
from datetime import date, datetime, timedelta

from app.tournament.model import PlayerState, Tournament

from . import saves_directory, tuning
from .data import wrap

SAVE_VERSION = 2
CAREERS = {}            # id -> Career (open careers; modifiers find theirs by t.components["career"])


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    os.replace(tmp, path)


class Career:
    def __init__(self, data, players=None, tournaments=None, ds=None):
        self.data = data
        self.players = players if players is not None else {}
        self.tournaments = tournaments or []
        self.ds = wrap(ds) if ds is not None else None
        self.lock = threading.RLock()
        CAREERS[self.id] = self

    # ── identity / shortcuts ──
    @property
    def id(self):
        return self.data["id"]

    @property
    def T(self):
        return self.data["tuning"]

    @property
    def mode(self):
        """"career" or "world_league"."""
        return self.data["setup"].get("mode", "career")

    @property
    def clubs(self):
        return self.data["clubs"]

    @property
    def user_club(self):
        return self.data["setup"].get("club") or None

    @property
    def user_nation(self):
        return self.data["setup"].get("nation") or None

    @property
    def season(self):
        return self.data["season"]

    @property
    def today(self) -> date:
        return date.fromisoformat(self.data["date"])

    def set_today(self, d: date):
        self.data["date"] = d.isoformat()

    @property
    def league(self):
        return self.tournaments[0] if self.tournaments else None

    def rng(self, *purpose) -> random.Random:
        return random.Random(":".join([str(self.data["seed"])] + [str(p) for p in purpose]))

    def human_ids(self):
        return [x for x in (self.user_club, self.user_nation) if x]

    def tournament(self, tid):
        return next((t for t in self.tournaments if t.id == tid), None)

    def find_fixture(self, fid):
        for t in self.tournaments:
            f = t.fixture(fid)
            if f is not None:
                return t, f
        return None, None

    def player(self, pid):
        return self.players.get(str(pid))

    def cc(self, pid) -> dict:
        """The career component of a player."""
        p = self.players[str(pid)]
        return p.components.setdefault("career", {})

    # ── news / inbox ──
    def news(self, text, kind="info", teams=(), pid=None):
        self.data["inbox"].insert(0, {"date": self.data["date"], "kind": kind, "text": text,
                                      "teams": list(teams), "pid": pid, "season": self.season})
        del self.data["inbox"][400:]

    def ledger(self, club_id, amount, what):
        club = self.clubs[club_id]
        fin = club["finance"]
        fin["cash"] = round(fin["cash"] + amount, 1)
        season = fin.setdefault("season", {})
        season[what] = round(season.get(what, 0) + amount, 1)
        if club_id == self.user_club:
            log = self.data.setdefault("ledger", [])
            log.insert(0, {"date": self.data["date"], "what": what, "amount": round(amount, 1),
                           "cash": fin["cash"]})
            del log[300:]

    # ── persistence ──
    @staticmethod
    def directory(cid):
        return os.path.join(saves_directory(), cid)

    def save(self):
        with self.lock:
            tours = []
            for t in self.tournaments:
                d = t.to_dict()
                d["players"] = {}
                tours.append(d)
            out = {"data": self.data,
                   "players": {k: v.to_dict() for k, v in self.players.items()},
                   "tournaments": tours}
            self.data["updated"] = datetime.now().isoformat(timespec="seconds")
            _write(os.path.join(self.directory(self.id), "career.json"), out)

    def archive_season(self):
        tours = []
        for t in self.tournaments:
            d = t.to_dict()
            d["players"] = {}
            tours.append(d)
        _write(os.path.join(self.directory(self.id), f"season_{self.season}.json"), {"tournaments": tours})

    @classmethod
    def load(cls, cid, ds):
        if cid in CAREERS:
            return CAREERS[cid]
        with open(os.path.join(cls.directory(cid), "career.json"), encoding="utf-8") as fh:
            raw = json.load(fh)
        migrate(raw)
        players = {k: PlayerState.from_dict(v) for k, v in raw["players"].items()}
        tours = []
        for d in raw["tournaments"]:
            t = Tournament.from_dict(d)
            t.players = players
            tours.append(t)
        return cls(raw["data"], players, tours, ds)

    @staticmethod
    def list_saves():
        out = []
        saves = saves_directory()
        if not os.path.isdir(saves):
            return out
        for name in sorted(os.listdir(saves)):
            path = os.path.join(saves, name, "career.json")
            if not os.path.isfile(path):
                continue
            try:
                with open(path, encoding="utf-8") as fh:
                    raw = json.load(fh)
                d = raw["data"]
                club = d["clubs"].get(d["setup"].get("club") or "", {})
                nation = d["clubs"].get(d["setup"].get("nation") or "", {})
                out.append({"id": d["id"], "name": d.get("name", d["id"]), "season": d["season"],
                            "date": d["date"], "club": club.get("name"), "nation": nation.get("name"),
                            "club_id": d["setup"].get("club"), "mode": d["setup"].get("mode", "career"),
                            "division": _division_name(d),
                            "updated": d.get("updated", "")})
            except Exception as e:
                out.append({"id": name, "name": name, "error": str(e)})
        return sorted(out, key=lambda s: s.get("updated", ""), reverse=True)

    @staticmethod
    def delete(cid):
        import shutil
        CAREERS.pop(cid, None)
        saves = saves_directory()
        d = os.path.join(saves, cid)
        if os.path.isdir(d) and os.path.dirname(os.path.abspath(d)) == os.path.abspath(saves):
            shutil.rmtree(d)


def _division_name(d):
    """The World League division of the save's club ("Division 3"), else None."""
    cid = d["setup"].get("club")
    for div, ids in ((d.get("wl") or {}).get("divisions") or {}).items():
        if cid in ids:
            return {"elite": "Elite", "d1": "Division 1", "d2": "Division 2", "d3": "Division 3"}.get(div)
    return None


def new_data(setup, seed, tuning_values) -> dict:
    return {
        "id": f"career-{uuid.uuid4().hex[:8]}",
        "version": SAVE_VERSION,
        "name": setup.get("name") or "Career",
        "seed": seed,
        "setup": setup,
        "tuning": copy.deepcopy(tuning_values),
        "season": str(setup["start_season"]),
        "season_index": 0,
        "date": "",
        "clubs": {},
        "inbox": [],
        "ledger": [],
        "honours": [],
        "awards": [],
        "records": {},
        "history": [],
        "market": {"free_agents": [], "listed": [], "offers": []},
        "sponsor_choice": [],
        "match_info": {},
        "finished_season": False,
        "sacked": False,
        "created": datetime.now().isoformat(timespec="seconds"),
    }


# ── save versions ─────────────────────────────────────────────────────────

def _v1_to_v2(raw):
    """Version 1 (12 tabs): staff, 11 facilities, rentals, scouting, focus,
    budgets -> the four tracks; the rest dropped."""
    from . import club as C
    d = raw["data"]
    setup = d["setup"]
    setup.setdefault("mode", "career")
    for k in ("intensity", "uniform", "squads"):
        setup.pop(k, None)
    for k in ("rentals", "rental_count", "staff_pool", "sponsor_offers"):
        d.pop(k, None)
    d["sponsor_choice"] = []
    d["tuning"]["training_load"] = 4
    m = d.setdefault("market", {})
    m.pop("scouted", None)
    m.pop("scouting", None)
    for club in d.get("clubs", {}).values():
        if club.get("kind") != "club":
            continue
        if "tracks" not in club:
            staff = club.get("staff") or {}
            fac = club.get("facilities") or {}
            lvl = lambda sk: max(0, min(5, round((sk - 6) / 2.4)))
            mean = lambda roles: sum(staff.get(r, {}).get("skill", 8) for r in roles) / len(roles)
            stad = sum(int(bool(fac.get(k))) for k in ("drainage", "lights", "irrigation", "heating")) \
                + int(bool(fac.get("hybrid") or fac.get("synthetic")))
            club["tracks"] = {"training": max(lvl(mean(("head_coach", "forwards", "backs"))), fac.get("training", 0)),
                              "medical": max(lvl(mean(("medical",))), fac.get("medical", 0)),
                              "academy": max(lvl(mean(("academy",))), fac.get("academy", 0)),
                              "stadium": min(5, stad)}
            fac["building"] = []
            club["facilities"] = fac
            C.apply_tracks(club, d.get("tuning"))
        b = club.get("board") or {}
        for k in ("budget", "spent", "warnings"):
            b.pop(k, None)
        b["objectives"] = [o for o in b.get("objectives", []) if o.get("kind") != "youth"]
    for p in raw.get("players", {}).values():
        c = (p.get("components") or {}).get("career") or {}
        c.pop("focus", None)
        c.pop("retrain", None)


MIGRATIONS = {1: _v1_to_v2}


def migrate(raw):
    """Bring a saved career up to SAVE_VERSION, then its tuning up to date
    (new keys from the defaults, the save's own values kept)."""
    from . import tuning
    d = raw["data"]
    v = int(d.get("version", 1))
    while v < SAVE_VERSION:
        d["tuning"] = tuning.merged(d.get("tuning"))
        MIGRATIONS[v](raw)
        v += 1
    d["version"] = SAVE_VERSION
    d["tuning"] = tuning.merged(d.get("tuning"))
    return raw


def saturday_on_or_after(d: date) -> date:
    return d + timedelta(days=(5 - d.weekday()) % 7)
