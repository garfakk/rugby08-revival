"""
career/features.py — the career's plug-ins into the copied engine: stat
modifiers (form, morale, out of position, pitch, empty ground), an
availability rule (international duty) and match_completed subscribers
(season lines, form, morale, familiarity, injuries' look, medical staff).

The engine calls modifiers without the career: each finds it through
t.components["career"] (model.CAREERS). The fixture being prepared or
played is put in CURRENT by the calendar driver (the engine's availability
checks get no fixture).
"""
from datetime import date, timedelta

from app.tournament.effects import (register_availability_rule, register_stat_modifier)
from app.tournament.events import on
from app.tournament.strength import POSITION_WEIGHTS, group_of

from . import club as C
from . import players as P
from . import staff
from .model import CAREERS

CURRENT = {}            # tournament id -> fixture being prepared / played
MENTAL = ("consitance", "temperament", "discipline", "aggression", "creativity", "bravery")
BODY_PART = {"pulled hamstring": "above_knee", "bruised thigh": "above_knee", "twisted ankle": "below_knee",
             "pulled calf": "below_knee", "sprained knee": "knee", "torn ACL": "knee",
             "dislocated shoulder": "arm", "broken thumb": "wrist", "cracked ribs": "ribs",
             "concussion": "headgear"}


def career_of(t):
    return CAREERS.get((t.components or {}).get("career"))


def _cc(player):
    return player.components.get("career")


# ── stat modifiers ────────────────────────────────────────────────────────

def _form(t, player, stats, ctx):
    c = _cc(player)
    if not c:
        return
    career = career_of(t)
    if career is None:
        return
    f = c.get("form", 50)
    bonus = 0
    for lo, b in sorted(((int(k), v) for k, v in career.T["form_bonus"].items()), reverse=True):
        if f >= lo:
            bonus = b
            break
    if not bonus:
        return
    for k in POSITION_WEIGHTS[group_of(ctx.position or player.position or "centre")]:
        stats[k] = stats[k] + bonus


def _morale(t, player, stats, ctx):
    c = _cc(player)
    if not c:
        return
    career = career_of(t)
    if career is None:
        return
    m = c.get("morale", 60)
    d = career.T["morale_effect"] * (m - 60) / 40.0
    for k in MENTAL:
        stats[k] = stats[k] + d


def _out_of_position(t, player, stats, ctx):
    c = _cc(player)
    if not c or not ctx.position or ctx.position in player.positions:
        return
    career = career_of(t)
    if career is None:
        return
    fam = P.familiarity(c, ctx.position)
    loss = career.T["oop_penalty"] * (1 - fam / 100.0)
    if loss <= 0:
        return
    for k in POSITION_WEIGHTS[group_of(ctx.position)]:
        stats[k] = stats[k] * (1 - loss)


def _pitch_and_crowd(t, player, stats, ctx):
    f = ctx.fixture or CURRENT.get(t.id)
    if f is None:
        return
    career = career_of(t)
    if career is None:
        return
    info = career.data["match_info"].get(f.id)
    if not info:
        return
    mult, _inj = C.condition_effect(info.get("condition"))
    if mult != 1.0:
        for k in ("speed", "agility", "handling", "acceleration"):
            stats[k] = stats[k] * mult
    fill = info.get("fill")
    if fill is not None and fill < 0.6 and ctx.team_id == f.home and info.get("home_club") == f.home:
        loss = career.T["empty_ground_penalty"] * (0.6 - fill) / 0.6
        for k in stats:
            stats[k] = stats[k] * (1 - loss)


register_stat_modifier("career_form", _form, priority=65)
register_stat_modifier("career_morale", _morale, priority=70)
register_stat_modifier("career_oop", _out_of_position, priority=75)
register_stat_modifier("career_pitch_crowd", _pitch_and_crowd, priority=80)


# ── availability: international duty ──────────────────────────────────────

def _duty(t, player, ctx):
    if (t.components or {}).get("international"):
        return None
    f = (ctx.fixture if ctx else None) or CURRENT.get(t.id)
    if f is None or not f.date:
        return None
    career = career_of(t)
    if career is None:
        return None
    windows = career.data.get("duty", {}).get(player.pid)
    if not windows:
        return None
    d = f.date[:10]
    for nid, start, end in windows:
        if start <= d <= end:
            return f"on international duty ({career.clubs.get(nid, {}).get('name', nid)})"
    return None


register_availability_rule("career_duty", _duty)


def rebuild_duty(career):
    """pid -> [(nation, start, end)] from the international fixtures' dates."""
    out = {}
    for t in career.tournaments:
        if not t.components.get("international"):
            continue
        for nid, entry in t.teams.items():
            dates = sorted({f.date[:10] for f in t.fixtures if f.involves(nid) and f.date}
                           | {f.date[:10] for f in t.fixtures if f.knockout and f.date})
            spans = []
            for d in dates:
                dd = date.fromisoformat(d)
                spans.append(((dd - timedelta(days=5)).isoformat(), (dd + timedelta(days=1)).isoformat()))
            for pid in entry.squad:
                out.setdefault(pid, []).extend((nid, a, b) for a, b in spans)
    career.data["duty"] = out


# ── after every match ─────────────────────────────────────────────────────

@on("match_completed", priority=52)
def _injury_bookkeeping(t, fixture, result, rng):
    career = career_of(t)
    if career is None:
        return
    for side in (result.home, result.away):
        club = career.clubs.get(side.team_id) or {}
        med = C.skill(club, "medical") if club.get("kind") == "club" else 10
        fac = (club.get("facilities") or {}).get("medical", 0)
        scale = max(0.5, 1 - career.T["medical_effect"] * (med - 10) - 0.05 * fac)
        scale *= 1 - staff.perk_value(career, side.team_id, "injuries") / 100.0
        for line in side.players:
            p = t.players.get(line.pid)
            if not p or not line.injured:
                continue
            inj = [c for c in p.conditions if c.kind == "injury" and c.since_day == t.day
                   and not c.data.get("career_scaled")]
            for c in inj:
                if c.matches_left and c.matches_left < 99:
                    c.matches_left = max(1, round(c.matches_left * scale))
                c.data["career_scaled"] = True
                cc = _cc(p)
                if cc is not None:
                    side = c.data.setdefault("side", career.rng("side", fixture.id, p.pid).choice(("left", "right")))
                    cc.setdefault("look", {})["pending_injury"] = {
                        "type": c.data.get("type", "injury"), "matches": c.matches_left or 1, "side": side}


@on("match_completed", priority=85)
def _season_lines(t, fixture, result, rng):
    career = career_of(t)
    if career is None:
        return
    T = career.T
    motm = result.extra.get("motm")
    winner = result.winner_id()
    for side in (result.home, result.away):
        entry = t.teams.get(side.team_id)
        if entry is None:
            continue
        won, drew = winner == side.team_id, winner is None
        sel = list(entry.selection.get("players", []))
        positions = list(entry.selection.get("positions") or [])
        played = {line.pid: line for line in side.players if line.minutes > 0 or line.started}
        is_club = career.clubs.get(side.team_id, {}).get("kind") == "club"
        for pid in entry.squad:
            p = t.players.get(pid)
            c = _cc(p) if p else None
            if c is None:
                continue
            line = played.get(pid)
            s = c.setdefault("season", P.new_season_line())
            if is_club:
                s["team_matches"] = s.get("team_matches", 0) + 1
            if line is None:
                if is_club and not p.conditions:
                    role = c.get("role", "rotation")
                    c["morale"] = max(0, c.get("morale", 60) + T["morale_dropped"].get(role, 0))
                    s["dropped"] = s.get("dropped", 0) + 1
                continue
            if not is_club:
                c["caps"] = c.get("caps", 0) + 1
            s["apps"] += 1
            s["starts"] += 1 if line.started else 0
            s["minutes"] += line.minutes
            s["tries"] += line.tries
            s["tackles"] += line.tackles
            s["kicks"] += line.conversions_attempted + line.penalties_attempted
            s["kicks_made"] += line.conversions + line.penalties
            s["yellow"] += line.yellow_cards
            s["red"] += line.red_cards
            s["motm"] += 1 if pid == motm else 0
            # form: stock Form.xml-like points
            pts = (15 * line.tries + 8 * (line.conversions + line.penalties + line.drop_goals)
                   - 8 * (line.conversions_attempted - line.conversions + line.penalties_attempted - line.penalties)
                   + 1 * min(line.tackles, 15) - 8 * line.yellow_cards - 15 * line.red_cards
                   + (15 if pid == motm else 0) + (5 if won else -3 if not drew else 0))
            pts *= min(1.0, line.minutes / 60.0)
            c["form"] = round(max(0, min(99, 50 + (c.get("form", 50) - 50) * T["form_decay"]
                                         + pts * T["form_scale"])), 1)
            c["morale"] = round(max(0, min(100, c.get("morale", 60) + (T["morale_win"] if won else 0 if drew
                                                                      else T["morale_loss"]) + (1 if line.started else 0))), 1)
            # familiarity from the slot he played
            if pid in sel:
                slot = sel.index(pid)
                pos = positions[slot] if slot < len(positions) else None
                if pos and pos not in p.positions and line.minutes:
                    fam = c.setdefault("fam", {})
                    cap = 60 + 40 * P.suitability(p, pos)
                    fam[pos] = round(min(cap, P.familiarity(c, pos) + T["familiarity_match"] * line.minutes / 80), 1)
                    P.sync_positions(career, p)
            look = c.get("look") or {}
            for strap in look.get("straps", []):
                if strap.get("matches_left") is not None:
                    strap["matches_left"] -= 1
            look["straps"] = [s2 for s2 in look.get("straps", []) if s2.get("matches_left") is None
                              or s2["matches_left"] > 0]


def straps_week(career, rng):
    """A player back from injury wears a strap for a few matches (a torn ACL: for good)."""
    for pid, p in career.players.items():
        c = p.components.get("career")
        if not c:
            continue
        look = c.get("look") or {}
        pend = look.get("pending_injury")
        if not pend or any(x.kind == "injury" for x in p.conditions):
            continue
        part = BODY_PART.get(pend["type"])
        look.pop("pending_injury", None)
        if not part:
            continue
        side = pend.get("side") or rng.choice(("left", "right"))
        n = None if pend["type"] == "torn ACL" else pend["matches"] + rng.randint(2, 4)
        if part == "headgear":
            look["headgear_season"] = career.season
            continue
        # hurt again at the same place: one strap there
        look["straps"] = [s for s in look.get("straps", []) if (s["part"], s["side"]) != (part, side)
                          or s.get("matches_left") is None]
        if any((s["part"], s["side"]) == (part, side) for s in look["straps"]):
            continue
        look["straps"].append({"part": part, "side": side, "matches_left": n, "why": pend["type"]})
        c["look"] = look
