"""
career/ground.py — your stadium. It is the one of the game, with its own
seats: nothing here changes what the match shows, except the pitch.

  works    hospitality (money a spectator), the club shop (merchandise), a fan
           zone (more people come), three levels each; the hybrid pitch, which
           the match shows too. Ten weeks each
  LED      the ad boards can scroll in the match, and sell for more (some
           grounds have them)
  move     another ground of the mod for next season: the match is played there

club["ground"]: {"hospitality", "shop", "fans": 0..3, "hybrid", "led", "ads":
"static" | "scrolling", "works": [{what, ready}], "move"}. The AI clubs' grounds follow their "stadium" track.
"""
from datetime import timedelta

from . import club as C
from .balls import BALLS

WORKS = {"hospitality": "Hospitality", "shop": "Club shop", "fans": "Fan zone"}
ONCE = {"hybrid": "Hybrid pitch", "led": "LED boards"}
LABELS = {**WORKS, **ONCE}
ADS = ("static", "scrolling")
LEVELS = 3
#: the looks of the posts: a picture of the library, or a pattern in the
#: club's colours; needs: ("popularity", n) | ("titles", n)
POSTS = {"white": {"label": "White", "ref": "stadium_graphics/posts/generic.png"},
         "club": {"label": "Club colours", "pattern": "plain", "needs": ("popularity", 40)},
         "hoops": {"label": "Club hoops", "pattern": "hoops", "needs": ("popularity", 60)},
         "gold": {"label": "Black & gold", "ref": "stadium_graphics/posts/black_gold.png", "needs": ("titles", 1)},
         "gold_hoops": {"label": "Gold hoops", "ref": "stadium_graphics/posts/black_gold_hoops.png",
                        "needs": ("titles", 3)}}
#: how the grass is mown (backend/pitch_stripes, percent)
GRASS = {"plain": {"opacity": 0, "brightness": 100}, "bold": {"opacity": 45, "brightness": 100}}
WEEKS = 10


def true_capacity(career, club):
    """The seats of the stadium the club's matches are played in."""
    return C.capacity_of(career.ds.stadiums.get(str(club.get("stadium_id"))) or {})


def true_seats(career):
    """Every club has its stadium's seats (saves from when works added some)."""
    for club in career.clubs.values():
        if club.get("stadium_id") and "capacity" in club:
            club["capacity"] = true_capacity(career, club)


def ensure(career, cid=None):
    cid = cid or career.user_club
    if not cid:
        return None
    club = career.clubs[cid]
    if "hospitality" not in (club.get("ground") or {}):
        fac = club.setdefault("facilities", {})
        # stadium works paid for as a track are done now
        for job in [j for j in fac.get("building", []) if j["key"] == "stadium"]:
            fac["building"].remove(job)
            club["tracks"]["stadium"] = min(C.TRACK_MAX, int(club["tracks"].get("stadium", 0)) + 1)
        level = int(club["tracks"].get("stadium", 0))
        club["ground"] = {"hospitality": min(LEVELS, level // 2), "shop": 0, "fans": 0, "hybrid": level >= 4,
                          "works": [], "move": None}
        C.apply_tracks(club, career.T)
    if "led" not in club["ground"]:
        club["ground"]["led"] = has_led(career, club)
        club["ground"]["ads"] = "scrolling" if club["ground"]["led"] else "static"
    return club["ground"]


def has_led(career, club):
    """The stadium of the game has scrolling boards of its own."""
    from backend import game_specific_variables as gsv
    st = career.ds.stadiums.get(str(club.get("stadium_id"))) or {}
    try:
        own = gsv.STOCK_DRESSING.get(int(st.get("game_id") or 0)) or {}
    except (TypeError, ValueError):
        return False
    return not st.get("scenes") and own.get("ads", "").startswith("scrolling/")


def set_ads(career, mode):
    g = ensure(career)
    if mode not in ADS or not g["led"]:
        return {"ok": False, "text": "Not available."}
    g["ads"] = mode
    return {"ok": True, "text": f"Ads: {mode}."}


def unlocked(career, club, key, looks=POSTS):
    what, n = looks[key].get("needs") or ("popularity", 0)
    have = club.get("popularity", 40) if what == "popularity" else titles(career, club)
    return have >= n


def titles(career, club):
    """Titles won since you took the club."""
    return sum(1 for h in career.data["honours"] if h.get("team") == club["id"] and h.get("result") == "winner")


def set_look(career, posts=None, grass=None, ball=None):
    """Pick the posts, the grass stripes ("" = the stadium's own) and the
    ball ("" = the competition's)."""
    g, club = ensure(career), career.clubs[career.user_club]
    if posts is not None and (posts == "" or posts in POSTS and unlocked(career, club, posts)):
        g["posts"] = posts
    if grass is not None and (grass == "" or grass in GRASS):
        g["grass"] = grass
    if ball is not None and (ball == "" or ball in BALLS and unlocked(career, club, ball, BALLS)):
        g["ball"] = ball
    return {"ok": True, "text": ""}


def looks_view(career):
    """{"posts", "grass", "ball", "ads", "led", "open": [posts you may pick], "next": (label, what, n) or
    None, and "open_balls", "next_ball"}."""
    g, club = ensure(career), career.clubs[career.user_club]
    can = [k for k in POSTS if unlocked(career, club, k)]
    balls = [k for k in BALLS if unlocked(career, club, k, BALLS)]
    nxt, ball = (next((x for k, x in looks.items() if k not in have), None)
                 for looks, have in ((POSTS, can), (BALLS, balls)))
    return {"posts": g.get("posts") or "", "grass": g.get("grass") or "", "ads": g["ads"], "led": g["led"],
            "open": can, "next": (nxt["label"], *nxt["needs"]) if nxt else None, "ball": g.get("ball") or "",
            "open_balls": balls, "next_ball": (ball["label"], *ball["needs"]) if ball else None}


def cost(career, club, what):
    T = career.T
    if what in ONCE:
        k = T[f"{what}_cost"]
    else:
        base = club.get("capacity", 15000) * T["hospitality_cost"] if what == "hospitality" else T[f"{what}_cost"]
        k = base * (1 + 0.5 * club["ground"][what])
    return int(round(k * club.get("price_scale", 1.0), -1))


def working(g, what):
    return next((w for w in g["works"] if w["what"] == what), None)


def full(g, what):
    return bool(g[what]) if what in ONCE else g[what] >= LEVELS


def build(career, what):
    """Start a work: done, or one reason."""
    g = ensure(career)
    club = career.clubs[career.user_club]
    if what not in LABELS or full(g, what) or working(g, what):
        return {"ok": False, "text": "Not available."}
    if g.get("move"):
        return {"ok": False, "text": "You move to a new ground this summer."}
    price = cost(career, club, what)
    if club["finance"]["cash"] < price:
        return {"ok": False, "text": "Not enough funds."}
    career.ledger(career.user_club, -price, "facilities")
    fac = club["facilities"]
    fac["spent"] = fac.get("spent", 0) + price                 # its upkeep
    label = LABELS[what]
    g["works"].append({"what": what, "ready": (career.today + timedelta(weeks=WEEKS)).isoformat()})
    career.news(f"{label}: works start.", "stadium", [career.user_club])
    return {"ok": True, "text": f"{label}: ready in {WEEKS} weeks."}


def _finish(career, club, job):
    g = club["ground"]
    g["works"].remove(job)
    if job["what"] == "led":
        g["led"], g["ads"] = True, "scrolling"
    elif job["what"] == "hybrid":
        g["hybrid"] = True
        club["pitch"] = {"health": 95.0}
    else:
        g[job["what"]] = min(LEVELS, g[job["what"]] + 1)
    C.apply_tracks(club, career.T)
    if club["id"] == career.user_club:
        career.news(f"{LABELS[job['what']]} finished.", "stadium", [club["id"]])


def week(career):
    for club in career.clubs.values():
        for job in list((club.get("ground") or {}).get("works", [])):
            if job["ready"] <= career.data["date"]:
                _finish(career, club, job)


# ── another ground ────────────────────────────────────────────────────────

def move_cost(career, club, seats):
    return int(round(seats * career.T["new_ground_cost"] * club.get("price_scale", 1.0), -2))


def grounds(career, n=6):
    """The bigger grounds you could move to: the mod's stadiums, nobody's
    home, in your country first."""
    club = career.clubs[career.user_club]
    cap = club.get("capacity", 15000)
    taken = {str(c.get("stadium_id")) for c in career.clubs.values()}
    out = {}
    for sid, st in career.ds.stadiums.items():
        seats, name = C.capacity_of(st), st.get("name", "")
        if seats < cap * 1.2 or str(sid) in taken or not name or name in out:
            continue
        home = str(st.get("country", "")).lower() == str(club.get("country", "")).lower()
        out[name] = {"id": str(sid), "name": name, "country": st.get("country", ""), "seats": seats,
                     "cost": move_cost(career, club, seats), "home": home}
    rows = sorted(out.values(), key=lambda r: (not r["home"], r["seats"], r["name"]))[:n]
    return sorted(rows, key=lambda r: r["seats"])


def move(career, stadium_id):
    g = ensure(career)
    club = career.clubs[career.user_club]
    pick = next((r for r in grounds(career) if r["id"] == str(stadium_id)), None)
    if pick is None or g.get("move"):
        return {"ok": False, "text": "Not available."}
    if g["works"]:
        return {"ok": False, "text": "Wait for the works to finish."}
    if club["finance"]["cash"] < pick["cost"]:
        return {"ok": False, "text": "Not enough funds."}
    career.ledger(career.user_club, -pick["cost"], "facilities")
    g["move"] = {"id": pick["id"], "name": pick["name"]}
    career.news(f"The club will play at {pick['name']} next season.", "stadium", [career.user_club])
    return {"ok": True, "text": f"{pick['name']}: your home next season."}


def season_start(career):
    """The new grounds are ready: their own seats; the club's shop and fan
    zone move with it."""
    for club in career.clubs.values():
        g = club.get("ground")
        if not g or not g.get("move"):
            continue
        new, g["move"] = g["move"], None
        club["stadium_id"] = new["id"]
        club["capacity"] = true_capacity(career, club)
        club["popularity"] = round(min(100, club["popularity"] + 6), 1)
        g["hybrid"] = False
        g["led"] = has_led(career, club)
        g["ads"] = "scrolling" if g["led"] else "static"
        club["pitch"] = {"health": 95.0}
        C.apply_tracks(club, career.T)
        if club["id"] == career.user_club:
            career.news(f"First season at {new['name']}: {club['capacity']:,} seats.", "stadium", [club["id"]])


def view(career):
    g = ensure(career)
    club = career.clubs[career.user_club]
    cash = club["finance"]["cash"]
    fills = club.get("fills") or []
    st = career.ds.stadiums.get(str(club.get("stadium_id"))) or {}
    crowd = (club.get("capacity") or 0) * (sum(fills) / len(fills) if fills else 0.8)
    notes = {"hospitality": round(crowd * career.T["hospitality_per_head"] / 1000.0)}
    works = []
    for what, label in LABELS.items():
        w, done = working(g, what), full(g, what)
        price = None if done else cost(career, club, what)
        works.append({"key": what, "label": label, "level": int(g[what]), "max": 1 if what in ONCE else LEVELS,
                      "ready": w["ready"] if w else None, "cost": price, "gain": notes.get(what),
                      "affordable": price is not None and cash >= price})
    return {"name": st.get("name", ""), "capacity": club.get("capacity"), "works": works, "fills": fills,
            "fill": round(sum(fills) / len(fills), 2) if fills else None,
            "pitch": round((club.get("pitch") or {}).get("health", 80)), "surface": C.surface(club),
            "ads": g["ads"], "move": g.get("move")}
