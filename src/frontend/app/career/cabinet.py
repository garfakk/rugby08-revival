"""
career/cabinet.py — the trophy cabinet: honours (titles and how far the
user's teams went), individual awards and records.

An honour is keyed by tournament id, so closing a tournament twice (reload,
undo) never adds it twice.
"""
from app.tournament import engine, stats, standings


def _placing(t, tid):
    """("winner"|"runner_up"|"semi_final"|"quarter_final"|"pool", place)."""
    if t.champion == tid:
        return "winner", 1
    finals = [f for f in t.fixtures if f.final and f.result]
    if finals and finals[-1].involves(tid):
        return "runner_up", 2
    for f in t.fixtures:
        if f.result and f.involves(tid) and f.knockout:
            sub = f.match_subtype or ""
            if f.result.winner_id() != tid:
                if "semi" in sub or f.round_id.startswith("sf"):
                    return "semi_final", 3
                if "quarter" in sub or f.round_id.startswith("qf"):
                    return "quarter_final", 5
    stage = t.stages[0] if t.stages else None
    if stage and stage.kind == "round_robin":
        for g in stage.groups:
            if tid in g.teams:
                tab = standings.group_table(t, stage, g)
                ids = [r.team_id for r in tab]
                return "pool", ids.index(tid) + 1
    return "pool", 0


def close_tournament(career, t):
    """Called once a tournament of the season is finished."""
    family = t.template.get("branding") or t.template_id
    trophy = t.template.get("id") or t.template_id
    for tid in career.human_ids():
        if tid not in t.teams:
            continue
        how, place = _placing(t, tid)
        final = next((f for f in reversed(t.fixtures) if f.final and f.result and f.involves(tid)), None)
        squad = set(t.teams[tid].squad)
        top = [r for r in stats.leaders(t, "points", 400) if r[0] in squad][:1]
        tries = [r for r in stats.leaders(t, "tries", 400) if r[0] in squad][:1]
        entry = {"tournament_id": t.id, "competition": t.name.rsplit(" ", 1)[0] if t.name[-4:].isdigit() else t.name,
                 "name": t.name, "family": family, "trophy": trophy, "season": t.season, "team": tid,
                 "team_name": career.clubs.get(tid, {}).get("name", tid), "result": how, "place": place,
                 "final": ({"score": final.result.score_text(),
                            "opponent": t.team_name(final.away if final.home == tid else final.home),
                            "date": final.date} if final else None),
                 "captain": t.player_name((t.teams[tid].selection.get("roles") or {}).get("captain", "")),
                 "top_scorer": [t.player_name(top[0][0]), top[0][1]] if top else None,
                 "top_try_scorer": [t.player_name(tries[0][0]), tries[0][1]] if tries else None}
        honours = career.data["honours"]
        honours[:] = [h for h in honours if not (h["tournament_id"] == t.id and h["team"] == tid)]
        honours.append(entry)
        if how == "winner":
            career.clubs[tid]["titles"] = career.clubs[tid].get("titles", 0) + 1
            career.clubs[tid]["popularity"] = min(100, career.clubs[tid]["popularity"] + career.T["popularity_title"])
            career.news(f"CHAMPIONS! {entry['team_name']} win the {t.name}.", "trophy", [tid])
            for s in career.clubs[tid].get("sponsors", []):
                if (s.get("bonus") or {}).get("kind") == "title":
                    career.ledger(tid, s["bonus"]["amount"], "sponsor bonus")
        else:
            from .views import ordinal
            where = {"runner_up": "runners-up", "semi_final": "out in the semi-final",
                     "quarter_final": "out in the quarter-final"}.get(how) or (ordinal(place) if place else "knocked out")
            career.news(f"{entry['team_name']}: {where}, {t.name}.", "season", [tid])
    # individual awards of the competition (every team)
    awards = career.data["awards"]
    awards[:] = [a for a in awards if a["tournament_id"] != t.id]
    for key, label in (("tries", "Top try scorer"), ("points", "Top points scorer"), ("motm", "Most player-of-the-match awards")):
        top = stats.leaders(t, key, 1)
        if top:
            pid, value = top[0]
            p = t.players.get(pid)
            awards.append({"tournament_id": t.id, "name": t.name, "season": t.season, "award": label,
                           "pid": pid, "player": t.player_name(pid), "value": value,
                           "team": career.clubs.get(p.team_id, {}).get("name", "") if p else ""})
    tot = stats.team_of_the_tournament(t)
    if tot:
        mine = [pid for _pos, pid in tot if t.players.get(pid) and t.players[pid].team_id in career.human_ids()]
        awards.append({"tournament_id": t.id, "name": t.name, "season": t.season, "award": "Team of the tournament",
                       "players": [[pos, t.player_name(pid)] for pos, pid in tot], "yours": len(mine)})


def view(career):
    by = {}
    for h in career.data["honours"]:
        key = (h["family"], h["team"])
        g = by.setdefault(key, {"competition": h["competition"], "team_name": h["team_name"], "trophy": h["trophy"],
                                "family": h["family"],
                                "wins": 0, "runner_up": 0, "semis": 0, "editions": []})
        g["wins"] += h["result"] == "winner"
        g["runner_up"] += h["result"] == "runner_up"
        g["semis"] += h["result"] == "semi_final"
        g["editions"].append(h)
    shelves = sorted(by.values(), key=lambda g: (-g["wins"], -g["runner_up"], g["competition"]))
    return {"shelves": shelves, "awards": career.data["awards"],
            "records": {career.clubs.get(k, {}).get("name", k): v for k, v in career.data["records"].items()}}
