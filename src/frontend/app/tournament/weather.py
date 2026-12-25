"""
tournament/weather.py — The conditions a fixture is played in.

forecast(t, fixture) rolls, from the fixture's date (tournament/calendar.py)
and its ground's climate, the temperature, rain or snow, the kick-off (day
or evening) and from those:
  * the lighting environment — one the stadium actually has (stadiums.json
    "environments": day / night / overcast / cold),
  * the pitch texture (a gsv.pitch_textures name: hard and dry in a warm
    dry spell, worn and muddy in a wet winter, frosty or snow-covered in a
    freeze), from the texture pack of the ground's region and in the light
    variant that matches the environment,
  * at a ground with a roof (the Millennium Stadium), whether it is closed:
    in the rain or the cold. Closed = its covered scene, no rain or snow,
    no wind,
  * fog (rugby08patches.dll presets light / medium / thick): mist on a
    cool, still day, more in a wet season and in the evening, a haze of
    spray in heavy rain; never under a closed roof or in the snow,
  * cold breath, and how many players would wear baselayers or gloves
    (worked out, not applied to players yet).
It is seeded per fixture (engine.fixture_rng), so a fixture always gets the
same weather, before and after it is played.

The bridge applies it to the game's match (to_match_config), the simulator
reads it (wet ball: fewer tries, harder kicks) and the dashboard shows it.
"""
import math

from . import calendar
from app.game_data import SNOW_ENVIRONMENTS

# Monthly match-time temperature (°C) and chance of rain during a match,
# January first.
CLIMATES = {
    "uk": ([6, 6, 9, 12, 15, 18, 20, 20, 17, 13, 9, 7],
           [.38, .32, .32, .28, .27, .25, .27, .28, .28, .34, .38, .38]),
    "celtic": ([6, 6, 8, 11, 14, 16, 18, 18, 16, 12, 8, 6],
               [.45, .40, .40, .35, .33, .33, .35, .38, .38, .43, .45, .47]),
    "scotland": ([5, 5, 7, 10, 13, 15, 17, 17, 15, 11, 7, 5],
                 [.45, .40, .40, .33, .30, .30, .33, .36, .38, .43, .45, .47]),
    "france": ([7, 8, 12, 15, 19, 22, 25, 25, 21, 16, 11, 8],
               [.30, .27, .27, .27, .27, .22, .18, .18, .22, .28, .30, .30]),
    "france_south": ([11, 12, 15, 17, 21, 26, 29, 29, 25, 20, 14, 11],
                     [.20, .18, .20, .22, .20, .12, .07, .10, .15, .22, .22, .20]),
    "italy": ([12, 13, 16, 19, 23, 28, 31, 31, 27, 22, 16, 13],
              [.22, .22, .20, .22, .18, .10, .06, .08, .15, .22, .25, .25]),
    "georgia": ([6, 8, 12, 17, 22, 27, 30, 30, 25, 19, 12, 8],
                [.15, .18, .22, .25, .25, .22, .15, .15, .15, .18, .15, .15]),
    "new_zealand": ([21, 21, 19, 17, 14, 12, 11, 12, 13, 15, 17, 19],
                    [.25, .22, .25, .28, .32, .38, .38, .38, .32, .30, .28, .27]),
    "south_africa": ([27, 27, 25, 22, 20, 17, 17, 20, 23, 25, 26, 27],
                     [.30, .28, .25, .15, .08, .05, .05, .06, .10, .18, .25, .28]),
    "australia": ([27, 27, 25, 22, 19, 16, 15, 17, 20, 22, 24, 26],
                  [.20, .22, .22, .18, .18, .18, .15, .12, .12, .15, .18, .18]),
    "argentina": ([29, 28, 25, 21, 18, 14, 14, 16, 18, 21, 24, 27],
                  [.18, .18, .20, .15, .12, .12, .10, .10, .12, .18, .18, .18]),
    "pacific_northwest": ([6, 8, 10, 13, 17, 20, 22, 22, 19, 14, 9, 6],
                          [.55, .45, .45, .35, .30, .25, .15, .15, .25, .45, .55, .55]),
    "california": ([14, 16, 17, 18, 19, 21, 21, 22, 23, 21, 17, 14],
                   [.30, .30, .25, .12, .05, .02, .01, .01, .03, .10, .20, .30]),
    "tropical": ([30, 30, 30, 29, 28, 27, 26, 26, 27, 28, 29, 30],
                 [.45, .45, .45, .38, .30, .25, .22, .22, .25, .30, .35, .42]),
    "japan": ([9, 10, 13, 18, 22, 25, 29, 30, 27, 21, 16, 11],
              [.15, .20, .30, .32, .35, .45, .40, .35, .45, .38, .25, .15]),
}
DEFAULT_CLIMATE = "uk"
# Grounds whose climate isn't their listed country's (some are listed under
# the wrong one in the data). Matched as lowercase words of the name.
_BY_NAME = {
    "brisbane": "australia", "sydney": "australia", "canberra": "australia", "perth": "australia",
    "buenos": "argentina", "vancouver": "pacific_northwest", "san francisco": "california",
    "suva": "tropical", "perpignan": "france_south", "marseille": "france_south",
    "toulouse": "france_south", "castres": "france_south", "murrayfield": "scotland",
    "japan": "japan", "melbourne": "australia", "velodrome": "france_south", "stade de nice": "france_south",
}
_BY_COUNTRY = {
    "england": "uk", "wales": "celtic", "ireland": "celtic", "scotland": "scotland",
    "france": "france", "italy": "italy", "georgia": "georgia", "new zealand": "new_zealand",
    "south africa": "south_africa", "australia": "australia", "argentina": "argentina",
    "americas": "pacific_northwest", "asia pacific": "tropical", "fiji": "tropical",
    "japan": "japan", "usa": "california",
}

# The game's pitch texture packs by region, as its own stadium scenes use
# them (each scene's Config2.bin): Reg1 Australia and North America, Reg2
# Europe and New Zealand, Reg3 South Africa, Reg4 Argentina and the Pacific.
REGIONS = {"australia": "Reg1", "pacific_northwest": "Reg1", "california": "Reg1",
           "south_africa": "Reg3", "argentina": "Reg4", "tropical": "Reg4"}
DEFAULT_REGION = "Reg2"
# Grounds with a roof (game id) and the environment whose scene has it
# closed: the game loads "milleniumcovered.cold" for the Millennium Stadium.
# A mod stadium names its own in its JSON: "roof": "<environment>" (an
# indoor ground whose only scene is under its roof, e.g. La Defense Arena).
COVERED = {32: "cold"}

NIGHT_SHARE = 0.4             # evening kick-offs, unless the template says ("night_share")
COLD = 6                      # °C at or below which the "cold" environment is preferred
BREATH = 8                    # °C at or below which breath shows
# chance of fog in a dry match by temperature (°C, up to): mist forms in cool,
# damp air, hardly ever in the warmth
FOG_CHANCE = ((8, 0.06), (12, 0.04), (16, 0.015))
FOG_WET_SEASON, FOG_EVENING = 1.8, 1.5   # how much more often then
FOG_HEAVY_RAIN = 0.5          # chance of a light haze of spray in heavy rain
WET_SEASON = 0.27             # a month's rain chance from which pitches are worn and muddy
RAIN_SCALE = 0.8              # CLIMATES' rain chances are "a wet day"; this makes them "rain during the match"

# Pitch conditions available per region pack, with their light variants
# (from gsv.pitch_textures).
_TEXTURES = None


def textures():
    global _TEXTURES
    if _TEXTURES is None:
        try:
            from backend import game_specific_variables as gsv
            names = list(gsv.pitch_textures)
        except Exception:
            names = []
        _TEXTURES = set(names)
    return _TEXTURES


def climate_of(stadium) -> str:
    name = str((stadium or {}).get("name", "")).lower()
    for word, climate in _BY_NAME.items():
        if word in name:
            return climate
    return _BY_COUNTRY.get(str((stadium or {}).get("country", "")).lower(), DEFAULT_CLIMATE)


def stadium_info(t, fixture, ds=None) -> dict:
    """{name, country, environments} of the fixture's ground: from the
    data store when given, else the copy kept with the tournament."""
    sid = str(fixture.stadium_id or "")
    if ds is not None and sid in getattr(ds, "stadiums", {}):
        return ds.stadiums[sid]
    return (t.components.get("stadiums") or {}).get(sid, {})


def keep_stadiums(t, ds) -> None:
    """Store what the weather needs of every stadium with the tournament,
    so the simulator (which has no data store) knows the grounds."""
    t.components["stadiums"] = {
        str(sid): {"name": info.get("name", ""), "country": info.get("country", ""),
                   "game_id": info.get("game_id"), "roof": info.get("roof"),
                   "environments": list(info.get("environments") or []),
                   "pitches": list(info.get("pitches") or [])}
        for sid, info in (getattr(ds, "stadiums", None) or {}).items()}


def region_of(climate) -> str:
    return REGIONS.get(climate, DEFAULT_REGION)


def _gid(stadium):
    gid = (stadium or {}).get("game_id")
    if gid is None and "millennium" in str((stadium or {}).get("name", "")).lower():
        gid = 32
    try:
        return int(gid)
    except (TypeError, ValueError):
        return None


def _covered(stadium):
    """The environment whose scene has the ground's roof shut, or None."""
    own = (stadium or {}).get("roof")
    if isinstance(own, str) and own:
        return own
    return COVERED.get(_gid(stadium))


def env_label(stadium, env) -> str:
    """The name of an environment at a ground: "closed" for the one that has
    the roof shut, else its own."""
    return "closed" if env == _covered(stadium) else str(env)


def roof_environment(stadium):
    """The environment in which the ground's roof is closed, or None for
    a ground without one (or a saved copy that lost its game id: the
    Millennium Stadium is also known by name)."""
    env = _covered(stadium)
    have = set((stadium or {}).get("environments") or []) | set((stadium or {}).get("scenes") or {})
    return env if env in have else None


def _interp(monthly, d):
    """The monthly value at date d, interpolated between month middles."""
    pos = d.month - 1 + (d.day - 15) / 30.0
    lo = math.floor(pos)
    frac = pos - lo
    return monthly[lo % 12] * (1 - frac) + monthly[(lo + 1) % 12] * frac


def _environment(envs, temp, night, wet, cloudy):
    envs = envs or ["day"]
    if temp <= COLD:
        prefs = ["cold", "night" if night else "overcast", "overcast", "night", "day"]
    elif night:
        prefs = ["night"] + (["cold"] if temp <= COLD + 2 else []) + ["overcast", "day"]
    elif wet or cloudy:
        prefs = ["overcast"] + (["cold"] if temp <= COLD + 2 else []) + ["day", "night"]
    else:
        prefs = ["day", "overcast", "night"]
    return next((e for e in prefs if e in envs), envs[0])


_LIGHT = {"day": "d", "night": "n", "overcast": "o", "cold": "o"}
# The nearest light when a pack has no texture in the wanted one (Reg1, Reg3
# and Reg4 have no overcast textures: grey light reads closer to day).
_LIGHTS = {"d": ["d", "o", "n"], "o": ["o", "d", "n"], "n": ["n", "o", "d"]}
# When a condition has no texture in the wanted light / region, the closest
# condition that may.
_FALLBACK = {"snow": ["frosty", "muddier", "norm"], "frosty": ["snow", "norm"],
             "muddier": ["muddy", "light_Mud", "soggy", "norm"], "muddy": ["light_Mud", "muddier", "soggy", "norm"],
             "light_Mud": ["soggy", "muddy", "norm"], "soggy": ["light_Mud", "norm"],
             "hard": ["dry", "best", "norm"], "dry": ["hard", "best", "norm"], "best": ["norm"], "norm": ["best"]}
# Whatever the region's pack has, when none of a condition's fallbacks is in
# it (a wet day in South Africa: the pack has only dry, hard and best pitches).
_ANY = ["norm", "best", "hard", "dry"]


def allowed_textures(stadium) -> list:
    """The pitch textures the ground's "pitches" lets a match use (the
    game's names; [] = any)."""
    names = {n.lower(): n for n in textures()}
    return [names[str(n).lower()] for n in ((stadium or {}).get("pitches") or []) if str(n).lower() in names]


def pitch_texture(condition, environment, region="Reg2", allowed=()) -> str:
    """The texture name for a condition in a light, falling back to the
    nearest available one; "default" when nothing matches. `allowed` limits
    the choice to those textures (a ground's own list): none of the
    condition's then takes the one nearest in light."""
    have = set(allowed) if allowed else textures()
    lights = _LIGHTS[_LIGHT.get(environment, "d")]
    regions = [region] + [r for r in ("Reg2", "Reg3", "Reg1", "Reg4") if r != region]
    # the region's own pack first (another region's grass looks out of
    # place), then the right light (a night match on a day-lit texture looks
    # wrong, "muddy" for "muddier" doesn't), then the condition
    conditions = [condition] + _FALLBACK.get(condition, [])
    conditions += [c for c in _ANY if c not in conditions]
    for reg in regions:
        for lt in lights:
            for cond in conditions:
                name = f"{reg}_08_{cond}_{lt}"
                if name in have:
                    return name
    if allowed:
        order = {lt: i for i, lt in enumerate(lights)}
        return min(sorted(allowed), key=lambda n: order.get(n.rsplit("_", 1)[-1], len(order)))
    return "default"


def _fog(rng, temp, precip, heavy, night, wet_season, roof_closed) -> str:
    """"off" / "light" / "medium" / "thick" (see FOG_CHANCE). Draws its two
    numbers last, so the rest of a fixture's weather is as it always was."""
    chance_roll, level_roll = rng.random(), rng.random()
    if roof_closed or precip == "snow":
        return "off"
    if precip == "rain":
        return "light" if heavy and chance_roll < FOG_HEAVY_RAIN else "off"
    chance = next((c for limit, c in FOG_CHANCE if temp <= limit), 0.0)
    chance *= (FOG_WET_SEASON if wet_season else 1.0) * (FOG_EVENING if night else 1.0)
    if chance_roll >= chance:
        return "off"
    return "light" if level_roll < 0.45 else "medium" if level_roll < 0.85 else "thick"


# up to a temperature (°C), the share of the players in a baselayer
BASELAYER_SHARES = ((0, 0.9), (4, 0.7), (8, 0.4), (11, 0.15))


def forecast(t, fixture, ds=None) -> dict:
    """The fixture's weather (see the module docstring). Keys: date, temp,
    precip ("none"/"rain"/"snow"), heavy, night, environment, pitch,
    condition, roof_closed, fog, breath, baselayers / gloves (share of players
    who would wear them — not applied to players yet),
    summary ("6°C · heavy rain · evening")."""
    from .engine import fixture_rng
    rng = fixture_rng(t, fixture, "weather")
    d = calendar.fixture_date(t, fixture)
    stadium = stadium_info(t, fixture, ds)
    # a template played on stand-in grounds names the host country's climate
    # (RWC 2019: Japanese autumn at grounds the game doesn't have)
    climate = (t.template or {}).get("climate")
    climate = climate if climate in CLIMATES else climate_of(stadium)
    temps, rains = CLIMATES[climate]
    if d is None:
        temp_mean, rain_chance = 14.0, 0.25
    else:
        temp_mean, rain_chance = _interp(temps, d), _interp(rains, d) * RAIN_SCALE
    night = rng.random() < float((t.template or {}).get("night_share", NIGHT_SHARE)
                                 + (0.3 if temp_mean >= 26 else 0.0))
    temp = rng.gauss(temp_mean, 3.0) - (3.0 if night else 0.0)
    precip, heavy = "none", False
    if rng.random() < rain_chance:
        heavy = rng.random() < 0.35
        precip = "snow" if temp <= -1 else "rain"        # sleet around freezing reads as rain
    cloudy = precip != "none" or rng.random() < min(0.85, rain_chance * 1.4 + 0.15)
    environment = _environment(stadium.get("environments"), temp, night, precip != "none", cloudy)
    # a roof is closed for the rain or the cold (and the game's cold scene
    # of such a ground is the covered one): dry under it, whatever falls
    roof = roof_environment(stadium)
    roof_closed = roof is not None and (environment == roof or precip != "none")
    if roof_closed:
        environment, precip, heavy = roof, "none", False
    elif precip == "snow" and environment not in SNOW_ENVIRONMENTS:
        precip, heavy = "none", False                   # snow only falls in the cold scene
    # the ground's lighting decides what the kick-off can look like
    if environment == "night":
        night = True
    elif environment == "day":
        night = False

    wet_season = rain_chance >= WET_SEASON
    roll = rng.random()
    if roof_closed:
        condition = "best" if roll < 0.5 else "norm"
    elif environment not in SNOW_ENVIRONMENTS and temp <= 1 and precip == "none":
        condition = "hard" if roll < 0.5 else "norm"   # frosty / snow pitches: the cold scene only
    elif precip == "snow" or (temp <= -2 and roll < 0.3):
        condition = "snow"
    elif temp <= 1 and precip == "none":
        condition = "frosty"
    elif precip == "rain":
        condition = ("muddier" if wet_season else "muddy") if heavy else ("light_Mud" if wet_season else "soggy")
    elif wet_season and temp <= 12:
        condition = "soggy" if roll < 0.25 else ("light_Mud" if roll < 0.4 else "norm")
    elif temp >= 22 and rain_chance <= 0.15:
        condition = "hard" if roll < 0.5 else "dry"
    else:
        condition = "best" if roll < 0.5 else "norm"

    fog = _fog(rng, temp, precip, heavy, night, wet_season, roof_closed)

    # with the wet the cold feels colder
    feels = temp - (2.0 if precip != "none" and not roof_closed else 0.0)
    baselayers = next((share for top, share in BASELAYER_SHARES if feels <= top), 0.0)
    words = [f"{round(temp)}°C"]
    if roof_closed:
        words.append("roof closed")
    elif precip != "none":
        words.append(("heavy " if heavy else "light ") + precip)
    elif cloudy:
        words.append("overcast")
    else:
        words.append("clear")
    if fog != "off":
        words.append({"light": "haze", "medium": "mist", "thick": "fog"}[fog])
    words.append("evening" if night else "afternoon")
    return {
        "date": d.isoformat() if d else "", "temp": round(temp, 1), "precip": precip, "heavy": heavy,
        "night": night, "environment": environment, "condition": condition, "roof_closed": roof_closed,
        "pitch": pitch_texture(condition, environment, region_of(climate), allowed_textures(stadium)), "breath": temp <= BREATH,
        "baselayers": baselayers, "gloves": 0.3 if feels <= 2 else 0.1 if feels <= 5 else 0.0, "fog": fog,
        "summary": " · ".join(words),
    }
