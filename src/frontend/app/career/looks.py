"""
career/looks.py — what each player would wear in the game for a match
(the mockup shows it as text): winter baselayers and gloves from the
forecast's shares, straps after injuries, the national baselayer, gear
habits, career tattoos, boot deals, the captain.

Same rule as the mod's app/appearance.py: a baselayer or gloves the player
has set himself are kept; automatic dressing only adds to players with none.
"""
from app.tournament import weather

PALETTE = {"white": (240, 240, 240), "black": (20, 20, 20), "grey": (120, 120, 120),
           "light_grey": (190, 190, 190), "canterbury_blue": (30, 60, 160), "canterbury_cyan": (40, 170, 210),
           "canterbury_marine": (20, 30, 70), "canterbury_pink": (230, 110, 170), "canterbury_red": (190, 25, 35)}
WARM = {"fiji", "samoa", "tonga", "south africa", "argentina", "australia", "japan", "namibia", "uruguay"}


def nearest_colour(hexcol):
    try:
        h = hexcol.lstrip("#")
        rgb = tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return "black"
    return min(PALETTE, key=lambda k: sum((a - b) ** 2 for a, b in zip(PALETTE[k], rgb)))


def _own(p, kind):
    layers = p.base.get("skin_overlay") or []
    return any(f"/{kind}" in str(x) for x in layers)


def for_match(career, t, fixture, team_id):
    """{pid: [what he wears]} for the team's selection in `fixture`."""
    fc = weather.forecast(t, fixture, career.ds)
    entry = t.teams[team_id]
    club = career.clubs.get(team_id, {})
    national = club.get("kind") == "nation"
    colour = nearest_colour(club.get("kit_color", "#000000"))
    policy = career.data["setup"].get("uniform", "team") if team_id in career.human_ids() else "team"
    out = {}
    sel = entry.selection.get("players", [])
    roles = entry.selection.get("roles") or {}
    for i, pid in enumerate(sel):
        p = t.players.get(pid)
        if p is None:
            continue
        c = p.components.get("career") or {}
        rng = career.rng("look", fixture.id, pid)
        items = []
        share = 0.0 if fc.get("roof_closed") else fc.get("baselayers", 0)
        warm = str(p.base.get("nationality", "")).lower() in WARM
        pos = p.base.get("position1", "")
        share *= 1.4 if warm else 1.0
        share *= 0.7 if pos in ("loosehead_prop", "tighthead_prop", "hooker", "second_row") else 1.2 if pos in ("winger", "fullback") else 1.0
        if _own(p, "baselayers"):
            items.append("own baselayer (kept)")
        elif national:
            items.append(f"national baselayer ({club.get('name')} colours, generated)")
        elif rng.random() < share:
            col = colour if policy == "team" else rng.choice(list(PALETTE))
            items.append(f"baselayer top {col}" + (" + bottom" if fc.get("temp", 10) <= 4 else "") +
                         f" ({round(fc.get('temp', 0))}°C)")
        if fc.get("gloves", 0) and rng.random() < fc["gloves"] * (1.5 if pos in ("winger", "fullback", "centre", "fly_half", "scrum_half") else 0.6):
            items.append("gloves")
        look = c.get("look") or {}
        for s in look.get("straps", []):
            items.append(f"{s['part'].replace('_', ' ')} strap ({s['side']})" +
                         (" for good" if s.get("matches_left") is None else f", {s['matches_left']} more match(es)")
                         + f" — after {s.get('why')}")
        if look.get("headgear_season") == career.season or (pos in ("loosehead_prop", "tighthead_prop", "hooker", "second_row")
                                                            and career.rng("habit", pid).random() < 0.3):
            items.append("scrum cap")
        habit = career.rng("socks", pid).random()
        items.append("socks up" if habit < 0.3 else "socks down")
        for tat in c.get("tattoos", []):
            items.append(f"tattoo: {tat}")
        if c.get("boot_deal"):
            items.append(f"boots: {c['boot_deal']}")
        if roles.get("captain") == pid:
            items.append("captain")
        out[pid] = items
    return {"forecast": fc.get("summary"), "players": out}
