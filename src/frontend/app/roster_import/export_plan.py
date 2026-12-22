"""
app/roster_import/export_plan.py — mod players into a stock roster
====================================================================
The base roster (the original game's, or any .ros / .rdf) keeps its 2000
player slots and 142 teams; each exported player lands in one slot:

  1. the same person already in the roster   -> his slot, his roster id
     (menu portrait, star class and team places stay his)
  2. else, a team-mate in a game team his mod team matches by name (same
     position first, then same unit, then anyone) who is not exported
  3. else an empty slot (the player joins Free Agents when it has room)
  4. else a roster player in no team
  5. else no room: the user picks a slot or leaves him out

A different person written over a slot gets a fresh roster id, and every
team place or role of the old id moves to the new one, so the game never
shows the old player's portrait or star skills for him. The user can pin
any player to any slot (`pin`); pinned slots are never handed out again.

Teams: a game team matched by name with a mod team some exported player
plays for takes the mod team's squad order (starters, bench, the rest up
to 30), roles and set plays, once every player of its match-day 22 is in
the roster (exported, or the same person already there). Otherwise the
game's squad stays, with the exported team-mates in their places.
"""
import struct

from app.roster_import import container as C
from app.roster_import import encode as E
from app.roster_import import names as N
from app.roster_import.reader import (
    ROLE_KEYS, SET_PLAYS, TEAM_SIZE, load_team_names, parse_player, parse_team,
)
from shared.app_paths import assets_directory

STOCK_ROSTER = "assets/templates/roster.rdf"
FORWARDS = {"loosehead_prop", "hooker", "tighthead_prop", "second_row", "blindside_flanker",
            "openside_flanker", "number_eight"}
NOT_LINKED = {"backup", "user", "college"}       # stock team types never matched by name
FREE_AGENTS = "Free Agents"
MAX_ID = 0x7FFF
SQUAD_SLOTS = 30                # a game team's squad list
MATCH_DAY = 22                  # starters + bench: all in the roster, or the team keeps its squad
STARTING_XV = 15


def stock_roster_path():
    import os
    return os.path.join(assets_directory(), "templates", "roster.rdf")


def _unit(position):
    return "f" if position in FORWARDS else ("b" if position else "")


class Slot:
    """One player slot of the base roster."""
    __slots__ = ("index", "rp", "teams")

    def __init__(self, index, rp):
        self.index = index
        self.rp = rp                     # parsed record, None for an empty slot
        self.teams = []                  # game team ids listing him

    @property
    def empty(self):
        return self.rp is None

    @property
    def name(self):
        return self.rp["name"] if self.rp else ""

    @property
    def position(self):
        return self.rp["positions"][0] if self.rp else ""


class ExportPlan:
    def __init__(self, ds, season, base_path=None, mod_dir=None):
        self.ds = ds
        self.season = str(season)
        self.mod_dir = mod_dir
        self.base_path = base_path or stock_roster_path()
        self.rdf, self.kind = C.load(self.base_path)
        self.team_names = load_team_names()
        self.slots = []
        for i in range(C.PLAYER_SLOTS):
            off = C.player_offset(i)
            rp = parse_player(bytes(self.rdf[off:off + C.PLAYER_SIZE]))
            ok = rp["roster_id"] and rp["name"]
            self.slots.append(Slot(i, rp if ok else None))
        self.by_id = {s.rp["roster_id"]: s for s in self.slots if s.rp}
        self.teams = {}
        for t in range(C.TEAM_COUNT):
            off = C.team_offset(t)
            self.teams[t + 1] = parse_team(bytes(self.rdf[off:off + TEAM_SIZE]), t + 1,
                                           self.team_names)
            for rid in self.teams[t + 1]["squad"]:
                if rid in self.by_id:
                    self.by_id[rid].teams.append(t + 1)
        self.faces = E.Faces([bytes(self.rdf[C.player_offset(s.index):C.player_offset(s.index)
                                             + C.PLAYER_SIZE]) for s in self.slots if s.rp])
        self._name_index = {}
        for s in self.slots:
            if s.rp:
                key = N.parse_name(s.rp["name"]).last_token
                if key:
                    self._name_index.setdefault(key, []).append(s.index)
        self._link = {}
        self._mod_teams = self._season_teams()
        self._same = {}
        self.ticked = []                 # pids, in tick order
        self.pinned = {}                 # pid -> slot index (None = left out)
        self.dest = {}                   # pid -> slot index or None (no room)

    # ── the mod side ─────────────────────────────────────────────────────
    def _season_teams(self):
        """pid -> [mod team ids] listing him in the season's own squad."""
        out = {}
        for tid, seasons in self.ds.teams.items():
            info = seasons.get(self.season)
            if not info:
                continue
            for pid in info.get("players", []):
                if pid:
                    out.setdefault(str(pid), []).append(tid)
        return out

    def player(self, pid):
        """The mod player flattened for the season, None without a block."""
        found = self.ds.get_players([pid], self.season)
        return next(iter(found.values()), None)

    def mod_position(self, pid):
        stats = (self.ds.players.get(pid) or {}).get("stats") or {}
        block = stats.get(self.season) or (stats[sorted(stats)[-1]] if stats else {})
        return block.get("position1", "")

    # ── links ────────────────────────────────────────────────────────────
    def game_team_for(self, mod_tid):
        """Game team id a mod team matches by name, None if none."""
        if mod_tid in self._link:
            return self._link[mod_tid]
        info = (self.ds.teams.get(mod_tid) or {}).get(self.season) or {}
        key = N.fold(info.get("name"))
        found = None
        if key:
            usable = {tid: N.fold(t["name"]) for tid, t in self.teams.items()
                      if t["squad"] and (t.get("type") or "").lower() not in NOT_LINKED}
            exact = [tid for tid, n in usable.items() if n == key]
            if exact:
                found = exact[0]
            else:
                near = [tid for tid, n in usable.items() if n and (n in key or key in n)
                        and min(len(n), len(key)) >= 4]
                found = near[0] if len(near) == 1 else None
        self._link[mod_tid] = found
        return found

    def same_person(self, pid):
        """Slot index of the same person in the base roster, or None."""
        if pid in self._same:
            return self._same[pid]
        record = self.ds.players.get(pid) or {}
        best, best_score = None, 0
        keys = {p.last_token for p in N.record_names(record) if p.last_token}
        position = self.mod_position(pid)
        for key in keys:
            for index in self._name_index.get(key, []):
                slot = self.slots[index]
                score, _why = N.name_score(slot.rp["name"], record)
                if score < 3:
                    continue
                if score < 5 and slot.position != position:
                    continue                     # surname only: the position must agree
                score += 1 if slot.position == position else 0
                if score > best_score:
                    best, best_score = index, score
        self._same[pid] = best
        return best

    # ── assignment ───────────────────────────────────────────────────────
    def set_ticked(self, pids):
        self.ticked = list(dict.fromkeys(str(p) for p in pids))
        for pid in list(self.pinned):
            if pid not in self.ticked:
                del self.pinned[pid]
        self.assign()

    def pin(self, pid, index):
        """The user's own choice for one player: a slot index, or None to
        let the rules decide again."""
        pid = str(pid)
        if index is None:
            self.pinned.pop(pid, None)
        else:
            for other, i in list(self.pinned.items()):
                if i == index and other != pid:
                    del self.pinned[other]
            self.pinned[pid] = index
        self.assign()

    def assign(self):
        dest = {pid: self.pinned[pid] for pid in self.ticked if pid in self.pinned}
        taken = set(i for i in dest.values() if i is not None)
        todo = [pid for pid in self.ticked if pid not in dest]
        # 1. same person
        rest = []
        for pid in todo:
            i = self.same_person(pid)
            if i is not None and i not in taken:
                dest[pid] = i
                taken.add(i)
            else:
                rest.append(pid)
        # 2. a team-mate of a matching game team (never one another exported
        #    player IS: he keeps his own slot even when pinned elsewhere)
        ticked = set(self.ticked)
        claimed = {self._same[p] for p in ticked if self._same.get(p) is not None}
        later = []
        for strict in (True, False):           # right position first, for everyone
            later = []
            for pid in rest:
                i = self._team_slot(pid, taken, claimed, strict)
                if i is not None:
                    dest[pid] = i
                    taken.add(i)
                else:
                    later.append(pid)
            rest = later
        # 3. empty slots, 4. players in no team, 5. players of the least
        #    played teams (all-stars, colleges, backups) and then anyone
        def spare(slot):
            if slot.empty:
                return (0,)
            if not slot.teams:
                return (1,)
            types = [(self.teams[t].get("type") or "").lower() for t in slot.teams]
            minor = all(t in NOT_LINKED or t == "allstars" for t in types)
            if minor:
                return (2,)
            return (4,) if any(self._national(t) for t in slot.teams) else (3,)
        free = iter(sorted((s for s in self.slots if s.index not in taken
                            and s.index not in claimed), key=lambda s: (spare(s), s.index)))
        for pid in later:
            slot = next(free, None)
            dest[pid] = slot.index if slot else None
        self.dest = dest
        return dest

    def _game_teams(self, pid):
        """Game teams his mod teams match, national side first."""
        def rank(tid):
            kind = ((self.ds.teams.get(tid) or {}).get(self.season) or {}).get("type", "")
            return {"international": 0, "club": 1}.get(kind, 2)
        mod = sorted(self._mod_teams.get(pid, []), key=rank)
        return list(dict.fromkeys(g for g in (self.game_team_for(t) for t in mod) if g))

    def _national(self, game_tid):
        return (self.teams[game_tid].get("type") or "").lower() == "international"

    def _team_slot(self, pid, taken, claimed, strict=False):
        game_teams = self._game_teams(pid)
        if not game_teams:
            return None
        position = self.mod_position(pid)
        best, best_key = None, None
        for order, g in enumerate(game_teams):
            for rid in self.teams[g]["squad"]:
                slot = self.by_id.get(rid)
                if slot is None or slot.index in taken or slot.index in claimed:
                    continue
                if strict and slot.position != position:
                    continue
                if any(t not in game_teams and self._national(t) for t in slot.teams):
                    continue        # he would also land in that other nation's squad
                shared = sum(1 for t in game_teams if t in slot.teams)
                key = (slot.position == position, shared, -order,
                       _unit(slot.position) == _unit(position))
                if best_key is None or key > best_key:
                    best, best_key = slot.index, key
        return best

    # ── what the screen shows ────────────────────────────────────────────
    def describe(self, pid):
        """(kind, text): kind "same" | "replace" | "empty" | "none"."""
        i = self.dest.get(str(pid))
        if i is None:
            return "none", "NO ROOM"
        slot = self.slots[i]
        if slot.empty:
            return "empty", "EMPTY SLOT"
        if self.is_same(pid, i):
            return "same", f"UPDATES {slot.name}"
        team = self.teams[slot.teams[0]]["name"] if slot.teams else ""
        return "replace", f"REPLACES {slot.name}" + (f" · {team}" if team else "")

    def is_same(self, pid, index):
        return self.same_person(str(pid)) == index

    def placed(self):
        return [p for p in self.ticked if self.dest.get(p) is not None]

    def left_out(self):
        return [p for p in self.ticked if self.dest.get(p) is None]

    # ── teams ────────────────────────────────────────────────────────────
    def _in_roster(self, pid, taken=None):
        """Slot index `pid` has once written: his export slot, or the same
        person's slot no exported player takes; None if not in the roster.
        `taken`: set(self.dest.values()), when already at hand."""
        i = self.dest.get(pid)
        if i is not None:
            return i
        if pid in self.dest:
            return None                          # ticked, no room
        same = self.same_person(pid)
        if same is None or same in (taken if taken is not None else set(self.dest.values())):
            return None
        return same

    def team_plan(self):
        """{game team id: (mod team id, [mod pids missing from the roster])}
        for each game team matching a mod team of an exported player; when
        two mod teams match one game team, the one with more of them."""
        placed = set(self.placed())
        best = {}
        for tid in sorted({t for p in placed for t in self._mod_teams.get(p, [])}):
            game = self.game_team_for(tid)
            if game is None:
                continue
            squad = self._mod_squad(tid)
            score = sum(1 for p in squad if p in placed)
            if game not in best or score > best[game][0]:
                best[game] = (score, tid)
        out = {}
        taken = set(self.dest.values())
        for game, (_score, tid) in best.items():
            squad = self._mod_squad(tid)
            missing = [p for p in squad[:MATCH_DAY] if self._in_roster(p, taken) is None]
            out[game] = (tid, missing)
        return out

    def teams_written(self):
        """Game team names whose squad the export writes."""
        return [self.teams[g]["name"] for g, (_t, missing) in self.team_plan().items() if not missing]

    def teams_kept(self):
        """Game team names that keep their squad: players of the mod
        match-day squad not in the roster."""
        return [self.teams[g]["name"] for g, (_t, missing) in self.team_plan().items() if missing]

    def _mod_squad(self, tid):
        info = (self.ds.teams.get(tid) or {}).get(self.season) or {}
        return list(dict.fromkeys(str(p) for p in info.get("players", []) if p))

    def _write_teams(self, rdf, rid_at):
        """Squads, roles and set plays of the teams team_plan() can write;
        `rid_at` = slot index -> roster id once written."""
        from app.team_ops import best_for_role
        written, placed = [], set()
        for game, (tid, missing) in self.team_plan().items():
            if missing:
                continue
            info = (self.ds.teams.get(tid) or {}).get(self.season) or {}
            off = C.team_offset(game - 1)
            old = [r for r in struct.unpack_from(f"<{SQUAD_SLOTS}H", rdf, off + 0x04) if r]
            rid_of = {}
            taken = set(self.dest.values())
            for pid in self._mod_squad(tid):
                i = self._in_roster(pid, taken)
                if i is not None and rid_at.get(i):
                    rid_of[pid] = rid_at[i]
            squad = list(dict.fromkeys(rid_of.values()))[:SQUAD_SLOTS]
            squad += [r for r in old if r not in squad][:SQUAD_SLOTS - len(squad)]
            struct.pack_into(f"<{SQUAD_SLOTS}H", rdf, off + 0x04,
                             *(squad + [0] * (SQUAD_SLOTS - len(squad))))
            starters = squad[:STARTING_XV]
            old_roles = struct.unpack_from(f"<{len(ROLE_KEYS)}H", rdf, off + 0x44)
            roles = []
            for key, was in zip(ROLE_KEYS, old_roles):
                pid = (info.get("roles") or {}).get(key) or ""
                rid = rid_of.get(str(pid))
                if rid not in starters:
                    rid = rid_of.get(str(best_for_role(info, self.ds.players, self.season, key)))
                if rid not in starters:
                    rid = was if was in starters else starters[0]
                roles.append(rid)
            struct.pack_into(f"<{len(ROLE_KEYS)}H", rdf, off + 0x44, *roles)
            plays = info.get("setPlays") or {}
            for n, way in enumerate(("up", "down", "left", "right")):
                if plays.get(way) in SET_PLAYS:
                    rdf[off + 0x60 + n] = SET_PLAYS.index(plays[way])
            written.append(self.teams[game]["name"])
            placed.update(squad)
        self._leave_free_agents(rdf, placed)
        return written

    def _leave_free_agents(self, rdf, rids):
        """A new player put in a team squad is no longer a free agent."""
        target = next((tid for tid, t in self.teams.items() if t["name"] == FREE_AGENTS), None)
        if target is None or not rids:
            return
        off = C.team_offset(target - 1)
        squad = [r for r in struct.unpack_from(f"<{SQUAD_SLOTS}H", rdf, off + 0x04)
                 if r and r not in rids]
        struct.pack_into(f"<{SQUAD_SLOTS}H", rdf, off + 0x04, *(squad + [0] * (SQUAD_SLOTS - len(squad))))

    # ── writing ──────────────────────────────────────────────────────────
    def _fresh_ids(self):
        used = {s.rp["roster_id"] for s in self.slots if s.rp}
        for t in self.teams.values():
            used.update(t["squad"])
        n = MAX_ID
        while n > 0:
            if n not in used:
                yield n
            n -= 1

    def build(self):
        """-> (rdf image, {"written", "faces", "teams"})."""
        rdf = bytearray(self.rdf)
        ids = self._fresh_ids()
        moved = {}                           # old roster id -> new roster id
        free_agents = []
        report = {"written": 0, "faces": 0}
        rid_at = {s.index: s.rp["roster_id"] for s in self.slots if s.rp}
        for pid in self.ticked:
            index = self.dest.get(pid)
            if index is None:
                continue
            player = self.player(pid)
            if player is None:
                continue
            slot = self.slots[index]
            off = C.player_offset(index)
            same = self.is_same(pid, index)
            base = bytes(rdf[off:off + C.PLAYER_SIZE]) if slot.rp else None
            if same:
                rid = slot.rp["roster_id"]
            else:
                rid = next(ids)
                if slot.rp:
                    moved[slot.rp["roster_id"]] = rid
                else:
                    free_agents.append(rid)
            face, how = E.face_for(player, base, self.faces, same, rid)
            if how == "generic":
                report["faces"] += 1
            rid_at[index] = rid
            rdf[off:off + C.PLAYER_SIZE] = E.encode_player(
                base, player, self.season, rid, self.faces, same_person=same,
                mod_dir=self.mod_dir, base_commentary=slot.rp["commentary"] if slot.rp else None)
            report["written"] += 1
        self._move_team_refs(rdf, moved)
        self._add_free_agents(rdf, free_agents)
        report["teams"] = self._write_teams(rdf, rid_at)
        return rdf, report

    def _move_team_refs(self, rdf, moved):
        if not moved:
            return
        for t in range(C.TEAM_COUNT):
            off = C.team_offset(t)
            for field, count in ((0x04, 30), (0x44, 7)):
                values = list(struct.unpack_from(f"<{count}H", rdf, off + field))
                new = [moved.get(v, v) for v in values]
                if new != values:
                    struct.pack_into(f"<{count}H", rdf, off + field, *new)

    def _add_free_agents(self, rdf, rids):
        target = next((tid for tid, t in self.teams.items() if t["name"] == FREE_AGENTS), None)
        if target is None or not rids:
            return
        off = C.team_offset(target - 1)
        squad = list(struct.unpack_from("<30H", rdf, off + 0x04))
        for rid in rids:
            if 0 in squad:
                squad[squad.index(0)] = rid
        struct.pack_into("<30H", rdf, off + 0x04, *squad)
