"""
tournament/bridge.py — Between a tournament fixture and the real game.

to_match_config()  fixture + both selections -> app.state.MatchConfig, fed
                   to build_match_data like any quick match. Players carry
                   their *effective* ratings (effects.effective_record), so
                   fatigue and future form/morale reach the game's roster.
                   The fixture's weather (tournament/weather.py) sets the
                   environment, pitch, rain/snow, fog, breath and (calm under a
                   closed roof) wind. Baselayers and gloves are only the
                   ones set on the players.
from_game_result() R08_handler.read_match_result() dict -> MatchResult.

The game reports per-player lines by roster id (gsv.players_roster_id:
the fixed ids the slots of each team are written under), team_A = home.
"""
from backend import crowd
from backend import game_specific_variables as gsv
from shared.log import get_logger
from shared.user_prefs import user_prefs

from app import competition_branding, matchday
from app.state import MatchConfig

from . import calendar, officials, rules, trophy, weather
from .engine import kit_variant
from .effects import MatchContext, effective_record, effective_stats, is_available
from .model import MatchResult, PlayerLine, SideResult
from .simulator import settle_knockout_draw
from .strength import SLOT_POSITIONS

log = get_logger(__name__)

# More "injured" players than this in one team means the byte isn't the
# flag we think it is for this build: ignore it rather than gut the squad.
MAX_PLAUSIBLE_INJURIES = 4


def _source_pid(t, pid) -> int:
    p = t.players[pid]
    return int(p.base.get("_source_pid", pid))


def side_lineup(t, fixture, tid):
    """(lineup, players) of a team's selection for the game: roster ids (the
    data pack's), each player's record with the tournament's effects."""
    sel = t.teams[tid].selection
    positions = sel.get("positions") or SLOT_POSITIONS
    ids, players = [], {}
    for i, pid in enumerate(sel.get("players", [])[:matchday.tournament_size(t)]):
        if pid not in t.players:
            continue
        pos = positions[i] if i < len(positions) else SLOT_POSITIONS[i]
        ctx = MatchContext(fixture=fixture, team_id=tid, position=pos, slot=i + 1)
        src = _source_pid(t, pid)
        ids.append(src)
        players[src] = effective_record(t, t.players[pid], ctx)
    roles = {k: _source_pid(t, v) for k, v in (sel.get("roles") or {}).items() if v in t.players}
    lineup = {"players_id": ids, "roles": roles, "set_plays": dict(sel.get("set_plays") or {})}
    return lineup, players


def editable_squad(t, fixture, tid):
    """What the squad editor offers before a match: (players, lineup,
    to_pid). players = the selection first, then every other available
    squad player, by roster id; to_pid maps a roster id back to the
    tournament's player id (for TournamentSession.set_selection)."""
    lineup, players = side_lineup(t, fixture, tid)
    to_pid = {_source_pid(t, pid): pid for pid in t.teams[tid].squad if pid in t.players}
    for src, pid in to_pid.items():
        p = t.players[pid]
        ctx = MatchContext(fixture=fixture, team_id=tid)
        if src not in players and is_available(t, p, ctx):
            players[src] = effective_record(t, p, ctx)
    return players, lineup, to_pid


def game_match_type(tpl, fixture) -> str:
    """The game's competition (gsv.match_type) for a fixture: the template's
    "match_type". A knockout game of a competition the game doesn't have
    ("exhibition": Top 14, URC...) takes the template's "playoff_match_type",
    else the closest the game has — "premiership" (its club league with
    play-offs) for a club league, "world_cup" otherwise — so a semi-final
    or a final gets the game's knockout presentation, not a friendly's."""
    mt = tpl.get("match_type")
    mt = mt if mt in gsv.match_type else "exhibition"
    if mt != "exhibition" or not fixture.knockout:
        return mt
    playoff = tpl.get("playoff_match_type")
    if playoff in gsv.match_type and playoff != "exhibition":
        return playoff
    return "premiership" if tpl.get("category") else "world_cup"


def _game_stage(t, fixture, match_type) -> str:
    """The .mis matchsubtype (the game's competition stage) of a fixture. The
    game's competition commentary and intros need a stage: a competition
    match at stage 0 ("none") gets none of them — quick match never sends
    one (pool / quarter / semi / final). A table stage is "pool" (many
    templates say "none" there, the Six Nations ones all of them), a final
    "final"; a knockout round the template leaves at "none" keeps it."""
    sub = fixture.match_subtype if fixture.match_subtype in gsv.match_subtype else "none"
    if match_type == "exhibition" or sub != "none":
        return sub
    if fixture.final:
        return "final"
    stage = t.stage(fixture.stage_id) if fixture.stage_id else None
    if stage is not None and stage.kind == "round_robin":
        return "pool"
    return sub


def fixture_referee(ds, t, fixture):
    """The referee of `fixture` (tournament/officials.py)."""
    return officials.fixture_referee(getattr(ds, "referees", None) or {}, t, fixture)


def referee_briefing(ds, t, fixture):
    """officials.briefing with the ground as full as this match's."""
    from app.match_data_builder import crowd_share
    return officials.briefing(getattr(ds, "referees", None) or {}, t, fixture,
                              crowd_share(t.options.get("crowd_size", "full")))


def fixture_referee_kit(ds, t, fixture, colours):
    """The referee's kit for `fixture` (app/referees.py) from option
    "referee_kits", the kits the competition's referees wear: the one that
    stands out most from both teams' `colours`, a draw (the same every time
    for the same fixture) between kits as good; "" = the referee's own."""
    from app import referees
    from .engine import fixture_rng
    allowed = set(referees.kits())
    listed = [k for k in t.options.get("referee_kits") or [] if k in allowed]
    return referees.best_kit(listed, colours, fixture_rng(t, fixture, "referee_kit")) or referees.OWN_KIT


def to_match_config(ds, t, fixture) -> MatchConfig:
    cfg = MatchConfig()
    humans = []
    for side, tid, slot in (("home", fixture.home, cfg.home), ("away", fixture.away, cfg.away)):
        entry = t.teams[tid]
        slot.team_id, slot.season, slot.variant = tid, entry.season, entry.variant
        info = slot.info(ds)
        kits = list(info.get("kits", {}))
        slot.kit_index = 0 if side == "home" or len(kits) < 2 else 1
        # the competition's kit version (a World Cup patch) when the kit has
        # one — independent of whether the team has a squad for it
        kit_template = dict(t.template, id=t.template.get("id") or t.template_id)
        stored = info.get("kits", {}).get(kits[slot.kit_index]) if kits else None
        slot.kit_variant = kit_variant(kit_template, tid, stored or {})
        slot.lineup, slot.players = side_lineup(t, fixture, tid)
        if entry.human:
            humans.append(side)

    sid = str(fixture.stadium_id or "")
    if sid not in ds.stadiums:
        sid = next(iter(ds.stadiums), "")
    if sid:
        info = ds.stadiums[sid]
        cfg.stadium = {"stadium_id": int(info.get("game_id", sid)), "data": info}
        envs = info.get("environments") or []
        if envs:
            cfg.environment = envs[0] if isinstance(envs, list) else str(envs)
    _apply_weather(ds, t, fixture, cfg)

    opts = t.options
    cfg.difficulty = opts.get("difficulty", "pro")
    cfg.halftime_length = opts.get("halftime_length", "5m")
    tpl = t.template
    # the laws of the edition's time, unless set in the wizard (rules.laws)
    cfg.law_5022, cfg.law_22m, cfg.law_penalty_touch = (rules.laws(t)[k] for k in
                                                        ("law_5022", "law_22m", "law_penalty_touch"))
    cfg.squad_23 = matchday.tournament_size(t) == matchday.FULL
    cfg.crowd_size = opts.get("crowd_size", "full")
    neutral = int(opts.get("crowd_neutral", crowd.NEUTRAL))
    cfg.crowd_neutral = neutral if neutral in crowd.NEUTRALS else crowd.NEUTRAL      # 100: an older "not set"
    cfg.crowd_mood = opts.get("crowd_mood", "normal")
    if user_prefs.expert_mode:      # a tournament's referee settings are expert mode's
        cfg.referee = fixture_referee(ds, t, fixture)
        brief = referee_briefing(ds, t, fixture)
        cfg.referee_favour = brief["favour"] if brief else 0
        cfg.referee_kit = fixture_referee_kit(ds, t, fixture,
                                              [slot.kit(ds).get("color") for slot in (cfg.home, cfg.away)])
    cfg.match_type = game_match_type(tpl, fixture)
    cfg.match_subtype = _game_stage(t, fixture, cfg.match_type)
    day = calendar.fixture_date(t, fixture) if fixture.final else None
    cfg.occasion = f"Final {day.year if day else ''}".strip() if fixture.final else ""
    if tpl.get("trophy_lift", True):
        if fixture.final:
            cfg.trophy_lift = "on"
        else:
            # no final: the match that decides the title (tournament/trophy.py)
            by_result = trophy.lifters(t, fixture)
            if by_result and any(by_result.values()):
                cfg.trophy_lift = "on"
                cfg.trophy_lifter = trophy.lifter_attr(by_result)
    branding = tpl.get("branding")
    if branding and branding in ds.tournaments:
        # The template's own season's textures (e.g. the RWC 2023 template
        # gets "world_cup:2023"); a season without textures of its own gets
        # none rather than another edition's. Each texture only when its
        # file is on disk (ball, logo, pitch logo, pads / posts / ads sets).
        season = str(tpl.get("branding_season") or "")
        if not season:
            competition_branding.apply(ds, cfg, branding)
        elif season in ds.tournaments[branding]:
            competition_branding.apply(ds, cfg, f"{branding}:{season}")

    if len(humans) == 2:
        cfg.controllers = {1: {"kind": "kbd", "label": "KEYBOARD", "zone": "home"},
                           2: {"kind": "pad", "label": "GAMEPAD 1", "zone": "away"}}
    else:
        cfg.controllers = {1: {"kind": "kbd", "label": "KEYBOARD", "zone": humans[0] if humans else "home"}}
    # Lock only when the user manages one side. Both managed: the pause menu's
    # Reassign Controllers must reach either team, and the DLL lock would close
    # whichever side the pre-match board left without a device.
    cfg.lock_controllers = len(humans) < 2
    cfg.restart_allowed = False                  # the result counts: no Restart Match in game
    return cfg


def _apply_weather(ds, t, fixture, cfg):
    fc = weather.forecast(t, fixture, ds)
    envs = ((cfg.stadium or {}).get("data") or {}).get("environments") or []
    if fc["environment"] in envs or not envs:
        cfg.environment = fc["environment"]
    cfg.pitch_texture = fc["pitch"]
    cfg.rain = fc["precip"] == "rain"
    cfg.precip_mode = fc["precip"]
    if fc["precip"] == "snow":
        cfg.snow_intensity = 18.0 if fc["heavy"] else 8.0
    cfg.breath = fc["breath"]
    cfg.fog = fc.get("fog", "off")
    stadium = (cfg.stadium or {}).get("data")
    if fc["roof_closed"] or weather.roof_environment(stadium) == cfg.environment:
        cfg.wind_power = 0           # calm under the roof, whatever Settings > Wind says


_GAME_KIND = {"try": "try", "conversion": "conversion", "penalty": "penalty", "drop_goal": "drop"}


def game_minute(clock) -> int:
    """Match minute (1-based, as a scoreboard reads it) of a displayed clock in seconds."""
    return int(float(clock or 0) // 60) + 1


def _game_events(t, fixture, result) -> list:
    """The scores the game's clock timed -> [{minute, team, kind, pid}]; empty
    when the clock could not be read (result["events"] is None)."""
    out = []
    for ev in (result or {}).get("events") or []:
        key = ev.get("team")
        tid = fixture.home if key == "team_A" else fixture.away
        roster_ids = gsv.players_roster_id.get(key, [])
        sel = t.teams[tid].selection.get("players", [])
        rid = ev.get("id")
        slot = roster_ids.index(rid) if rid in roster_ids else ev.get("slot", -1)
        kind = _GAME_KIND.get(ev.get("type"))
        if kind and 0 <= slot < len(sel):
            out.append({"minute": game_minute(ev.get("clock")), "team": tid, "kind": kind, "pid": sel[slot]})
    return sorted(out, key=lambda e: e["minute"])


def from_game_result(t, fixture, result: dict, rng) -> MatchResult:
    """The game's result dict -> MatchResult. Players are matched to the
    selection by roster id. Minutes are the time each player spent on the
    pitch when the game's lineups could be followed during the match
    (result["lineup_events"] not None); otherwise bench players with nothing
    on the sheet are assumed not to have come on, starters to have played 80."""
    sides = []
    raw_injury = {}
    for key, tid in (("team_A", fixture.home), ("team_B", fixture.away)):
        sel = t.teams[tid].selection.get("players", [])
        roster_ids = gsv.players_roster_id.get(key, [])
        lines = []
        raw = (result or {}).get(key, {}).get("players", [])
        tracked = (result or {}).get("lineup_events") is not None
        starters = set(((result or {}).get(key, {}).get("starting_lineup") or {}).values())
        for i, row in enumerate(raw):
            slot = roster_ids.index(row.get("id")) if row.get("id") in roster_ids else i
            if slot >= len(sel):
                continue
            if tracked:
                started = row.get("id") in starters
                minutes = round(row.get("seconds_on_field", 0) / 60)
            else:
                started = slot < 15
                did = any(row.get(k) for k in ("tries", "conversions_attempted", "penalties_attempted",
                                               "drop_goals", "tackles", "yellow_cards", "red_cards"))
                minutes = 80 if started else (20 if did else 0)
            lines.append(PlayerLine(
                pid=sel[slot], started=started, minutes=minutes,
                tries=row.get("tries", 0), conversions=row.get("conversions_scored", 0),
                conversions_attempted=row.get("conversions_attempted", 0),
                penalties=row.get("penalties_scored", 0),
                penalties_attempted=row.get("penalties_attempted", 0),
                drop_goals=row.get("drop_goals", 0), yellow_cards=row.get("yellow_cards", 0),
                red_cards=row.get("red_cards", 0), tackles=row.get("tackles", 0),
                injured=bool(row.get("injury"))))
            raw_injury[sel[slot]] = row.get("injury", 0)
        flagged = [l for l in lines if l.injured]
        if len(flagged) > MAX_PLAUSIBLE_INJURIES:
            log.warning("tournament: %d players flagged injured for %s — ignoring the injury byte",
                        len(flagged), tid)
            for l in flagged:
                l.injured = False
        sides.append(SideResult(team_id=tid, players=lines,
                                stats=dict((result or {}).get(key, {}).get("stats", {}))))
    mr = MatchResult(home=sides[0], away=sides[1], source="game",
                     events=_game_events(t, fixture, result),
                     extra={"raw_injury": raw_injury})
    if fixture.knockout and mr.home.points == mr.away.points:
        def kickers(tid):
            sel = t.teams[tid].selection.get("players", [])[:15]
            return sorted((effective_stats(t, t.players[p])["goal_kicking"] for p in sel if p in t.players),
                          reverse=True)[:5]
        settle_knockout_draw(t, mr, rng, kickers(fixture.home), kickers(fixture.away))
    return mr


def forfeit_result(t, fixture, losing_team) -> MatchResult:
    """Walkover: the template's forfeit score (default 25-0 / 5 tries,
    the usual "bonus point win" award). `losing_team` None = double forfeit
    (both sides managed and the match was left): 0-0, no winner, both lose."""
    if losing_team is None:
        winner = None
    else:
        winner = fixture.away if losing_team == fixture.home else fixture.home
    tries = int(t.template.get("forfeit_tries", 5))
    sides = {}
    for tid in (fixture.home, fixture.away):
        sel = t.teams[tid].selection.get("players", [])
        lines = [PlayerLine(pid=p, started=i < 15, minutes=0) for i, p in enumerate(sel)]
        side = SideResult(team_id=tid, players=lines)
        if tid == winner:
            # Awarded tries belong to nobody: a scorer-less line (pid "")
            # that every subscriber skips since it isn't a squad member.
            side.players.append(PlayerLine(pid="", started=False, minutes=0, tries=tries))
        sides[tid] = side
    return MatchResult(home=sides[fixture.home], away=sides[fixture.away], source="forfeit",
                       winner=winner, decided_by="forfeit")
