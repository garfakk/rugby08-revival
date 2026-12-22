"""app/roster_import: the .ros / .rdf containers, the reader's fixes, a mod
player written as a stock record, export slots and the import's
NEW / UPDATE / REPLACE + undo."""
import copy
import struct

import pytest

from app.roster_import import container as C
from app.roster_import import encode as E
from app.roster_import import plan as P
from app.roster_import.export_plan import ExportPlan, stock_roster_path
from app.roster_import.reader import parse_player, read_roster, RosterError
from shared import ea_memcard


@pytest.fixture(scope="module")
def stock():
    rdf, kind = C.load(stock_roster_path())
    assert kind == "rdf"
    return rdf


def _records(rdf):
    return [bytes(rdf[C.player_offset(i):C.player_offset(i) + C.PLAYER_SIZE])
            for i in range(C.PLAYER_SLOTS)]


def _named(rdf, name):
    for i, rec in enumerate(_records(rdf)):
        if rec[4:20].split(b"\0")[0] == name.encode():
            return i, rec
    raise KeyError(name)


# ── containers ───────────────────────────────────────────────────────────
def test_rdf_ros_round_trip(stock, tmp_path):
    ros = C.to_ros(stock)
    assert len(ros) == C.ROS_SIZE
    assert ea_memcard.unpack(ros, size=C.ROS_PAYLOAD) is not None       # both CRCs valid
    back, kind = C.parse(ros)
    assert kind == "ros" and back == stock
    path = C.write(str(tmp_path / "X.ros" / "X.ros"), stock)
    assert C.load(path)[0] == stock
    assert C.load(C.write(str(tmp_path / "x.rdf"), stock))[0] == stock


def test_hand_edited_ros_still_reads(stock):
    ros = bytearray(C.to_ros(stock))
    ros[0x1C + 0x3A18 + 0x30] ^= 0x01          # a hex edit: payload CRC now stale
    assert C.parse(bytes(ros))[1] == "ros"


def test_wrong_files_are_refused(tmp_path):
    for data in (bytes(100), bytes(C.RDF_SIZE + 1), b"20CM" + bytes(C.ROS_SIZE - 4)):
        with pytest.raises(RosterError):
            C.parse(data)


def test_ros_2001st_slot_comes_from_the_team_table(stock, tmp_path):
    """A .ros keeps the 2001st player at the head of its team table; the
    GameFace table after the 2000 players is not a player."""
    rdf = bytearray(stock)
    _i, donor = _named(stock, "D.Yachvili")
    slot = bytearray(donor)
    struct.pack_into("<H", slot, 0, 30001)
    slot[4:20] = b"Z.Slot".ljust(16, b"\0")
    rdf[C.TABLE_OFF:C.TABLE_OFF + C.PLAYER_SIZE] = slot
    rdf[C.GAMEFACE_OFF:C.GAMEFACE_OFF + 20] = b"\x00\x06\x02\x07Junk name\x00" + bytes(6)
    path = C.write(str(tmp_path / "s.ros"), rdf)
    players = read_roster(path)["players"]
    assert players[30001]["name"] == "Z.Slot"
    assert 0x0600 not in players


def test_reader_nations_and_tones(stock):
    roster = read_roster(stock_roster_path())
    nations = [n for p in roster["players"].values() for n in p["nationalities"]]
    assert nations.count("Spain") >= 25 and nations.count("Portugal") >= 25
    tones = {p["skin_tone"] for p in roster["players"].values()}
    assert {"light", "dark"} <= tones          # from the stock heads, not the empty rdf bits


# ── a mod player as a stock record ───────────────────────────────────────
def _mod_player(**extra):
    p = {"display_name": "J.Pérez", "first_name": "Juan", "last_name": "Pérez",
         "birthdate": "1998/04/12", "commentary": "3005", "position1": "scrum_half",
         "position2": "fly_half", "position3": "", "nationality": "Spain", "height": "140",
         "weight": "80", "foot": "left_footed", "face": "players/heads/perez.big",
         "skin": "players/skins/x_tint.png", "skin_tone": "d_medium", "boot_style": "4",
         "gloves": "players/gloves/red.png", "socks": "up", "wrist_tape": "left",
         "tight_tape": "both", "finger_tape": "right", "special_ability": "7",
         "ss_passer": "yes", "ss_jumper": "yes", "star_attribute": "8",
         "goal_kicking_style": "wilkinson", "skin_overlay": ["players/tattoos/a.png"]}
    for k in ("attack", "defense", "speed", "acceleration", "agility", "handling", "passing",
              "kicking", "kicking_power", "goal_kicking", "tackling", "strength", "rucking",
              "scrummaging", "hooking", "lineout", "discipline", "aggression", "stamina",
              "consitance", "temperament", "creativity", "bravery", "fitness", "crashball",
              "gap_defense"):
        p[k] = "70"
    p["attack"], p["defense"] = "120", "0"
    p.update(extra)
    return p


def test_encode_falls_back_to_stock(stock):
    faces = E.Faces(_records(stock))
    rec = E.encode_player(None, _mod_player(), "2024", 31000, faces)
    rp = parse_player(rec)
    assert rp["roster_id"] == 31000 and rp["name"] == "J.Perez"           # accent folded
    assert rp["commentary"] == 0                                           # mod-only clip
    assert rp["positions"][:2] == ["scrum_half", "fly_half"]
    assert rp["nationalities"] == ["Spain"]
    assert rp["height_cm"] >= 150 and rp["foot"] == "left_footed"
    assert rp["birth"] == (1900 + 107 - 26, 4, 12)
    assert rp["ratings"]["attack"] == 99 and rp["ratings"]["defense"] == 1
    assert set(rp["skills"]) == {"passer", "jumper"} and rp["tendency"] == 7
    assert rp["socks"] == "up" and rp["wrist_tape"] == "left" and rp["thigh_tape"] == "both"
    assert rp["finger_tape"] == "right" and rp["gloves"] is True and rp["boot_style"] == 4
    assert faces.is_stock(rp["face_id"]) and faces.tone[rp["face_id"]] == "d_medium"
    assert rec[0x5D] & 0x03 == 2                                           # d_medium bits
    assert all(rec[o] == 0 for o in E.MOD_ONLY)


def test_encode_on_a_slot_keeps_unknown_bits(stock):
    faces = E.Faces(_records(stock))
    _i, base = _named(stock, "D.Yachvili")
    rec = E.encode_player(base, _mod_player(face="", display_name="D.Yachvili",
                                            commentary="0"), "2008", 777, faces,
                          same_person=True, base_commentary=4321)
    assert rec[0x5A:0x5C] == base[0x5A:0x5C]                               # his own stock face
    assert rec[0x55] & 0xE0 == base[0x55] & 0xE0
    assert struct.unpack_from("<H", rec, 2)[0] == 4321


@pytest.mark.parametrize("name", ["J-B.Gros-Dupontelongue", "Ö.Örnsköldsvikssonen", "^A.Verylongsurname"])
def test_long_names_fit(name):
    out = E.roster_name(name)
    assert len(out.encode("ascii")) <= E.NAME_BYTES and out


def test_unknown_nation_is_none():
    assert E.nation_bits("Germany") == 0 and E.nation_bits("Portugal") == 0x1000000


# ── export ───────────────────────────────────────────────────────────────
def _team(ds, name, season):
    return next(tid for tid, s in ds.teams.items() if season in s and s[season]["name"] == name)


def test_export_slots(ds, tmp_path):
    season = "2008"
    plan = ExportPlan(ds, season)
    fra = _team(ds, "New Zealand", season)
    squad = [str(p) for p in ds.teams[fra][season]["players"]][:22]
    plan.set_ticked(squad)
    kinds = [plan.describe(p)[0] for p in squad]
    assert "none" not in kinds and kinds.count("same") >= 10   # 2008 All Blacks: same people
    indices = [plan.dest[p] for p in squad]
    assert len(set(indices)) == len(indices)
    rdf, report = plan.build()
    assert report["written"] == len(squad)
    roster_path = C.write(str(tmp_path / "e.ros"), rdf)
    roster = read_roster(roster_path)
    ids = [struct.unpack_from("<H", rdf, C.player_offset(i))[0] for i in range(C.PLAYER_SLOTS)]
    assert len({i for i in ids if i}) == len([i for i in ids if i])        # ids stay unique
    game_fra = next(t for t in roster["teams"].values() if t["name"] == "New Zealand")
    names = {roster["players"][r]["name"] for r in game_fra["squad"] if r in roster["players"]}
    mod_names = {E.roster_name(ds.players[p]["display_name"]) for p in squad}
    assert len(names & mod_names) >= 18


def test_export_other_person_gets_a_new_id(ds):
    season = "2024"
    plan = ExportPlan(ds, season)
    eng = _team(ds, "England", season)
    pid = str(ds.teams[eng][season]["players"][0])
    plan.set_ticked([pid])
    index = plan.dest[pid]
    old = plan.slots[index].rp
    assert plan.describe(pid)[0] == "replace" and old is not None
    rdf, _ = plan.build()
    new_id = struct.unpack_from("<H", rdf, C.player_offset(index))[0]
    assert new_id != old["roster_id"]
    for t in range(C.TEAM_COUNT):
        squad = struct.unpack_from("<30H", rdf, C.team_offset(t) + 4)
        roles = struct.unpack_from("<7H", rdf, C.team_offset(t) + 0x44)
        assert old["roster_id"] not in squad + roles


def test_export_pins_and_cap(ds):
    plan = ExportPlan(ds, "2024")
    pids = [p for p in ds.players if "2024" in ds.players[p]["stats"]][:3]
    plan.set_ticked(pids)
    empty = next(s.index for s in plan.slots if s.empty)
    plan.pin(pids[0], empty)
    assert plan.describe(pids[0])[0] == "empty"
    plan.pin(pids[1], empty)                    # a slot holds one player: the first is let go
    assert plan.dest[pids[1]] == empty and plan.dest[pids[0]] != empty
    many = [str(10 ** 6 + i) for i in range(C.PLAYER_SLOTS + 5)]
    plan.set_ticked(many)
    assert len(plan.left_out()) == 5


# ── import ───────────────────────────────────────────────────────────────
@pytest.fixture
def store(data_dir):
    from app.state import DataStore
    return DataStore()


def _plan(store, season="2024"):
    plan = P.ImportPlan(read_roster(stock_roster_path()), store, season)
    plan.scope = "picked"
    plan.keep_identity = True
    plan.groups = {k for k, _l, _on in P.GROUPS} - {"squads"}
    return plan


def _rid(plan, name):
    return next(r for r, c in plan.players.items() if c.rp["name"] == name)


def test_import_update_keeps_identity_and_custom_art(store):
    plan = _plan(store, "2007")
    rid = next(r for r, c in plan.players.items() if c.decision == P.UPDATE
               and c.confidence == "exact")
    pid = plan.players[rid].pid
    record = store.players[pid]
    block = record["stats"][sorted(record["stats"])[-1]]
    block["face"] = "players/heads/custom.big"
    block["boot_style"] = "players/boots/boots_22.png"
    record["display_name"] = "Curated Name"
    plan.picked = [rid]
    result = P.apply_import(plan)
    assert result["players_updated"] == [pid]
    after = store.players[pid]
    assert after["display_name"] == "Curated Name"
    new_block = after["stats"]["2007"]
    assert new_block["face"] == "players/heads/custom.big"
    assert new_block["boot_style"] == "players/boots/boots_22.png"


def test_import_replace_takes_squad_places_and_undo(store):
    plan = _plan(store, "2024")
    eng = _team(store, "England", "2024")
    info = store.teams[eng]["2024"]
    old = str(info["players"][0])
    captain_before = info["roles"].get("captain")
    rid = _rid(plan, "D.Yachvili")
    plan.set_target(rid, old)
    assert plan.players[rid].decision == P.REPLACE                 # not the same person
    plan.picked = [rid]
    before_teams = copy.deepcopy(store.teams[eng])
    result = P.apply_import(plan)
    new = result["players_created"][0]
    squad = [str(p) for p in store.teams[eng]["2024"]["players"]]
    assert squad[0] == new and old not in squad
    if str(captain_before) == old:
        assert str(store.teams[eng]["2024"]["roles"]["captain"]) == new
    assert old in store.players                                      # the old player stays
    P.undo_import(store, result["undo"])
    assert new not in store.players
    assert store.teams[eng] == before_teams


def test_import_new_player_gets_a_stock_head(store):
    plan = _plan(store)
    rid = _rid(plan, "D.Yachvili")
    plan.set_target(rid, None)
    plan.players[rid].rp["face_id"] = 65000          # a head the game doesn't have
    plan.picked = [rid]
    pid = P.apply_import(plan)["players_created"][0]
    face = store.players[pid]["stats"]["2024"]["face"]
    assert face.isdigit() and int(face) in E.Faces().ids


def test_export_never_lands_in_another_nations_squad(ds, tmp_path):
    """A slot shared with a national squad the player isn't in (a club alias
    of an international) would put him in that nation's team too."""
    season = "2024"
    plan = ExportPlan(ds, season)
    fra = _team(ds, "France", season)
    squad = [str(p) for p in ds.teams[fra][season]["players"]]
    assert len(squad) > 30                      # more than the game's France squad holds
    game = {t["name"]: g for g, t in plan.teams.items()}
    linked = [game["France"], game["Toulouse"]]       # stock Toulouse shares players with Argentina
    plan._game_teams = lambda pid: linked
    plan.set_ticked(squad)
    rdf, _ = plan.build()
    roster = read_roster(C.write(str(tmp_path / "n.rdf"), rdf))
    names = {E.roster_name(ds.players[p]["display_name"]) for p in squad}
    for team in roster["teams"].values():
        if team["type"] != "international" or team["name"] == "France":
            continue
        inside = {roster["players"][r]["name"] for r in team["squad"] if r in roster["players"]}
        assert not inside & names, team["name"]


def test_export_writes_the_team(ds, tmp_path):
    """A whole match-day squad exported: the game team takes the mod squad
    order, its roles and set plays; one player short, it keeps its own."""
    season = "2024"
    plan = ExportPlan(ds, season)
    eng = _team(ds, "England", season)
    info = ds.teams[eng][season]
    squad = list(dict.fromkeys(str(p) for p in info["players"]))
    plan.set_ticked(squad)
    assert "England" in plan.teams_written() and not plan.teams_kept()
    rdf, report = plan.build()
    assert "England" in report["teams"]
    roster = read_roster(C.write(str(tmp_path / "t.rdf"), rdf))
    game = next(t for t in roster["teams"].values() if t["name"] == "England")
    names = [roster["players"][r]["name"] for r in game["squad"][:22]]
    assert names == [E.roster_name(ds.players[p]["display_name"]) for p in squad[:22]]
    starters = game["squad"][:15]
    assert all(r in starters for r in game["roles"].values())
    captain = info.get("roles", {}).get("captain")
    if captain in squad[:15]:
        assert roster["players"][game["roles"]["captain"]]["name"] == \
            E.roster_name(ds.players[captain]["display_name"])
    for way, play in (info.get("setPlays") or {}).items():
        if play:
            assert game["set_plays"][way] == play
    free = next((t["squad"] for t in roster["teams"].values() if t["name"] == "Free Agents"), [])
    assert not set(free) & set(game["squad"])

    plan.set_ticked(squad[:5])                  # the rest not in the roster: squad kept
    unknown = [p for p in squad[:22] if plan._in_roster(p) is None]
    assert bool(unknown) == ("England" in plan.teams_kept())
