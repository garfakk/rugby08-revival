"""
app/match_data_builder.py — MatchConfig -> backend match_data dict
======================================================================
Ported verbatim from the pre-redesign TeamSelectionWidget._build_match_data /
_build_team_match_data / _player_to_match_data (screens/team_selection.py).
Only the source of truth changed — from QComboBox state to MatchConfig/
DataStore — the ~60 per-player field mappings and asset %-pattern handling
are untouched, per the migration plan's "preserve, do not rewrite blind".
"""
import os
import random

from backend import game_specific_variables as gsv
from backend import pitch_lines, pitch_stripes
from shared.config import config
from shared import commentary, shirt_names
from app import appearance, competition_branding, difficulty, dressing, matchday, team_colours
from app.game_data import WIND_POWER_MAX, frontend_logo, normalise_position, wind_world_xz
from app.state import DataStore, MatchConfig, TeamSlot


from shared.log import get_logger

log = get_logger(__name__)


def _relative_to_mod_data(path: str) -> str:
    if not path:
        return ""
    if not os.path.isabs(path):
        return path.replace("\\", "/")
    return os.path.relpath(path, config.mod_data_directory).replace("\\", "/")


def _team_asset_path(ds: DataStore, team_id: str, relative_path: str) -> str:
    if not relative_path:
        return ""
    team_root = ds.teams_folder_path.get(team_id, "")
    return _relative_to_mod_data(os.path.join(team_root, relative_path))


def _asset_on_disk(path: str) -> bool:
    """A file, or a "%" frame pattern with at least one frame on disk."""
    if not path:
        return False
    if "%" in path:
        return any(os.path.isfile(path.replace("%", str(i))) for i in (1, 2))
    return os.path.isfile(path)


def _tournament_asset_path(ds: DataStore, tournament_id, relative_path: str) -> str:
    if not tournament_id or not relative_path:
        return ""
    folder = ds.tournaments_folder_path.get(tournament_id, "")
    full = os.path.normpath(os.path.join(folder, relative_path))
    # Missing file: "" so the caller falls back (home team's ball, logo, ...).
    return _relative_to_mod_data(full) if _asset_on_disk(full) else ""


def _existing_ball(path: str) -> str:
    """`path` (relative to the mod data) when its frames exist, else ""."""
    if not path:
        return ""
    return path if _asset_on_disk(os.path.join(config.mod_data_directory, path)) else ""


def _selected_kit_data(ds: DataStore, slot: TeamSlot) -> dict:
    return slot.kit(ds)


def _appearance_to_match_data(player: dict):
    """(skin, skin_overlay, gloves, boot_style) as the backend expects them.
    Only files that exist are handed over — a missing custom texture would
    otherwise leave the player on an empty custom slot — see app/appearance."""
    mod_dir = config.mod_data_directory
    name = player.get("display_name", "?")
    tone = appearance.normalize_tone(player.get("skin_tone")) or "light"

    skin = str(player.get("skin") or "").strip()
    if skin and appearance.normalize_tone(skin):
        skin = appearance.normalize_tone(skin)
    elif skin and not appearance.exists(mod_dir, skin):
        log.warning(f"{name}: skin image {skin} not found, using {tone}")
        skin = ""
    skin = skin.replace("\\", "/") if skin else tone

    layers = []
    for rel in appearance.overlay_list(player.get("skin_overlay")):
        if appearance.exists(mod_dir, rel):
            layers.append(rel.replace("\\", "/"))
        else:
            log.warning(f"{name}: skin layer {rel} not found, skipped")

    raw_gloves = player.get("gloves", "")
    kind = appearance.gloves_kind(raw_gloves)
    if kind == "image" and appearance.exists(mod_dir, raw_gloves):
        gloves = str(raw_gloves).replace("\\", "/")
    else:
        if kind == "image":
            log.warning(f"{name}: gloves image {raw_gloves} not found, using stock gloves")
        gloves = kind in ("stock", "image")

    raw_boot = str(player.get("boot_style", "") or "").strip()
    bkind = appearance.boot_kind(raw_boot)
    if bkind == "stock":
        boot = int(raw_boot) if raw_boot else 0
    elif bkind == "image" and appearance.exists(mod_dir, raw_boot):
        boot = raw_boot.replace("\\", "/")
    else:
        log.warning(f"{name}: boot style {raw_boot!r} unusable, using style 0")
        boot = 0
    return skin, (layers or False), gloves, boot


def _player_age(player: dict, season) -> int:
    """Age the player had in `season`'s squad. The backend stores it as a
    birth year relative to the game's own fixed reference year (see
    game_files_processor: 107 - age), so ageing a player from today's date
    shows a 2008-season squad as 40-somethings in game."""
    birthdate = str(player.get("birthdate", ""))
    if len(birthdate) >= 4 and birthdate[:4].isdigit():
        season_year = int(season) if str(season).isdigit() else 2026
        return max(16, season_year - int(birthdate[:4]))
    return 24


def _player_to_match_data(player: dict, season=None) -> dict:
    age = _player_age(player, season)

    face_value = player.get("face", "")
    if isinstance(face_value, str) and face_value.isdigit():
        face_value = int(face_value)

    foot = str(player.get("foot", "right")).lower()
    best_foot = "left" if "left" in foot else "right"

    skin_value, skin_overlay, gloves_value, boot_value = _appearance_to_match_data(player)

    def position_value(key):
        return normalise_position(player.get(key, ""))

    def to_int(value, default=0):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def to_bool(value):
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"1", "true", "yes", "on", "up"}

    return {
        "name": player.get("display_name", player.get("name", "Unknown")),
        "commentary": commentary.in_game(commentary.match_clip(
            to_int(player.get("commentary", 0), 0), player.get("last_name", ""))),
        "age": age,
        "weight": to_int(player.get("weight", 80), 80),
        "height": to_int(player.get("height", 180), 180),
        "pos1": position_value("position1") or normalise_position(player.get("pos1", "")),
        "pos2": position_value("position2") or normalise_position(player.get("pos2", "")),
        "pos3": position_value("position3") or normalise_position(player.get("pos3", "")),
        "face": face_value,
        "best_foot": best_foot,
        "skin": skin_value,
        "skin_overlay": skin_overlay,
        "headgear": to_int(player.get("headgear", 0), 0),
        "boot_style": boot_value,
        "socks_up": str(player.get("socks", "")).strip().lower() == "up",
        "gloves": gloves_value,
        "wrist_tape": player.get("wrist_tape", "none") or "none",
        "thigh_tape": player.get("thigh_tape", player.get("tight_tape", "none")) or "none",
        "finger_tape": player.get("finger_tape", "none") or "none",
        "special_ability": to_int(player.get("special_ability", 0), 0),
        "goal_kicking_style": str(player.get("goal_kicking_style") or "default"),
        "star_attribute": to_int(player.get("star_attribute", 0), 0),
        # Hidden (no UI): roster-only switch for the star above the head
        "hide_star": to_bool(player.get("hide_star", False)),
        # Whose star commentary (0 none, 2..26 a class's real player): .rdf +0x51
        "star_voice": to_int(player.get("star_voice", 0), 0),
        "attack": to_int(player.get("attack", 0), 0),
        "defense": to_int(player.get("defense", 0), 0),
        "speed": to_int(player.get("speed", 0), 0),
        "acceleration": to_int(player.get("acceleration", 0), 0),
        "agility": to_int(player.get("agility", 0), 0),
        "handling": to_int(player.get("handling", 0), 0),
        "passing": to_int(player.get("passing", 0), 0),
        "kicking": to_int(player.get("kicking", 0), 0),
        "kicking_power": to_int(player.get("kicking_power", 0), 0),
        "goal_kicking": to_int(player.get("goal_kicking", 0), 0),
        "tackling": to_int(player.get("tackling", 0), 0),
        "strength": to_int(player.get("strength", 0), 0),
        "rucking": to_int(player.get("rucking", 0), 0),
        "scrummaging": to_int(player.get("scrummaging", 0), 0),
        "hooking": to_int(player.get("hooking", 0), 0),
        "line_out": to_int(player.get("lineout", player.get("line_out", 0)), 0),
        "discipline": to_int(player.get("discipline", 0), 0),
        "aggression": to_int(player.get("aggression", 0), 0),
        "stamina": to_int(player.get("stamina", 0), 0),
        "consistency": to_int(player.get("consistency", player.get("consitance", 0)), 0),
        "temperament": to_int(player.get("temperament", 0), 0),
        "creativity": to_int(player.get("creativity", 0), 0),
        "bravery": to_int(player.get("bravery", 0), 0),
        "fitness": to_int(player.get("fitness", 0), 0),
        "crashball": to_int(player.get("crashball", 0), 0),
        "gap_defense": to_int(player.get("gap_defense", 0), 0),
        "ss_command": to_bool(player.get("ss_command", False)),
        "ss_passer": to_bool(player.get("ss_passer", False)),
        "ss_play_maker": to_bool(player.get("ss_play_maker", False)),
        "ss_scoring": to_bool(player.get("ss_scoring", False)),
        "ss_goal_kicker": to_bool(player.get("ss_goal_kicker", False)),
        "ss_tactical_kicking": to_bool(player.get("ss_tactical_kicking", False)),
        "ss_crashball": to_bool(player.get("ss_crashball", False)),
        "ss_tackle_breaker": to_bool(player.get("ss_tackle_breaker", False)),
        "ss_tackling": to_bool(player.get("ss_tackling", False)),
        "ss_ball_winner": to_bool(player.get("ss_ball_winner", False)),
        "ss_defensive_organisation": to_bool(player.get("ss_defensive_organisation", False)),
        "ss_scrummager": to_bool(player.get("ss_scrummager", False)),
        "ss_jumper": to_bool(player.get("ss_jumper", False)),
    }


def squad_size(ds, cfg) -> int:
    """How many players each side of the match has (app/matchday.py)."""
    return matchday.match_size(cfg.squad_23, [(slot.age_season or slot.season, slot.info(ds).get("type"))
                                              for slot in (cfg.home, cfg.away)])


def _match_ids(slot: TeamSlot, size: int) -> list:
    """The ids of `slot`'s match squad, shirt 1 first."""
    def positions(pid):
        return matchday.player_positions(slot.players.get(int(pid)) if pid else None)
    ids = [str(pid) for pid in (slot.lineup or {}).get("players_id", [])]
    return matchday.squad(ids, size, positions, [str(pid) for pid in slot.players])


def _build_team_match_data(ds: DataStore, slot: TeamSlot, is_home: bool, size: int = matchday.CLASSIC) -> dict:
    team_info = slot.info(ds)
    lineup = slot.lineup or {}
    selected_player_ids = _match_ids(slot, size)
    selected_players = []
    shirt_texts = []      # the name on each back, same order as selected_players

    style = shirt_names.season_style_for(team_info, slot.kit(ds))
    for player_id in selected_player_ids:
        # A source roster can carry an empty "" slot (a reserve jersey with
        # no valid player behind it) rather than dropping the slot outright
        # — see squad_editor.py's same guard. int("") would otherwise crash
        # kick-off for a team whose squad was never opened/edited first.
        if not player_id:
            continue
        player = slot.players.get(int(player_id))
        if player is None:
            continue
        selected_players.append(_player_to_match_data(player, slot.age_season or slot.season))
        if style["enabled"]:
            shirt_texts.append(shirt_names.shirt_text(player, style["text"], style["case"]))

    role_key_map = {
        "captain": "captain",
        "viceCaptain": "vice-captain",
        "longGK": "long_GK",
        "shortGK": "short_GK",
        "longPunt": "long_punt",
        "shortPunt": "short_punt",
        "kickoff": "kick_off",
    }
    starting_ids = [str(p) for p in selected_player_ids[:15]]
    roles = {}
    for source_key, target_key in role_key_map.items():
        selected_player_id = lineup.get("roles", {}).get(source_key)
        try:
            roles[target_key] = starting_ids.index(str(int(selected_player_id))) + 1
        except (ValueError, TypeError):
            roles[target_key] = 10

    set_play_defaults = {"up": "classic", "down": "pivot", "left": "pocket", "right": "dummy_switch"}
    set_play_data = lineup.get("set_plays", {})
    set_plays = [
        set_play_data.get(direction) or set_play_defaults[direction]
        for direction in ("up", "down", "left", "right")
    ]

    selected_kit = _selected_kit_data(ds, slot)
    logos = team_info.get("logos", {})

    team = {
        "name": team_info.get("name", "team_A" if is_home else "team_B"),
        "kit_front": _team_asset_path(ds, slot.team_id, selected_kit.get("frontKitFile", "")),
        "kit_back": _team_asset_path(ds, slot.team_id, selected_kit.get("backKitFile", "")),
        "banners": _team_asset_path(ds, slot.team_id, team_info.get("banners", "")),
        # main and second, [] = the kit's (backend/team_colours.py)
        "colours": team_colours.rgb(slot.team_id, slot.season, team_info),
        "logo": _team_asset_path(ds, slot.team_id, logos.get("main", "")),
        "logo_frontend": _team_asset_path(ds, slot.team_id, frontend_logo(team_info)),
        "logo_small": _team_asset_path(ds, slot.team_id, logos.get("small", "")),
        "logo_left": _team_asset_path(ds, slot.team_id, logos.get("left", "")),
        "logo_right": _team_asset_path(ds, slot.team_id, logos.get("right", "")),
        "roles": roles,
        "set_plays": set_plays,
        "players": selected_players,
    }
    if style["enabled"] and any(shirt_texts):
        font_path, variation, _found = shirt_names.resolve_font(
            style["font"], ds.teams_folder_path.get(slot.team_id, ""))
        team["shirt_names"] = {"style": style, "font_path": font_path,
                               "font_variation": variation, "names": shirt_texts}
    return team


def _lifting(cfg) -> bool:
    return cfg.trophy_lift not in ("", "stock", "off", None)


def _trophy_lift(cfg):
    """The reR08 trophy-lift ceremony: the competition's own trophy's ("on" =
    the match's own; a named one is kept), else cfg's."""
    trophy = getattr(cfg, "trophy", None) or {}
    if _lifting(cfg) and cfg.trophy_lift == "on" and trophy.get("ceremony"):
        return trophy["ceremony"]
    return cfg.trophy_lift


def _trophy_files(cfg) -> dict:
    """{game file name: path under mod data} standing in for the ceremony's stock
    trophy (gsv.trophy_files), only when that trophy is lifted."""
    trophy = getattr(cfg, "trophy", None) or {}
    ceremony = _trophy_lift(cfg)
    names = gsv.trophy_files.get(ceremony) if _lifting(cfg) else None
    if not names or trophy.get("ceremony") != ceremony:
        return {}
    return {names["model"]: trophy["model"], names["texture"]: trophy["texture"]}


def _custom_stadium(cfg):
    """A custom stadium's game files for this match ({game path: file in mod
    data}: the scene pack of the match's environment + its other files) and
    {"string_id", "name"}; ({}, None) for a stock stadium."""
    info = (cfg.stadium or {}).get("data") or {}
    slot = gsv.STADIUM_SLOTS.get(info.get("game_id"))
    if not info.get("is_custom") or not slot:
        return {}, None
    files = dict(info.get("files") or {})
    env = cfg.environment
    scene = (info.get("scenes") or {}).get(env)
    if scene:
        files[slot["scenes"].get(env) or f"stadiums/{slot['file']}.{env}"] = scene
    sid = slot["string_id"]
    # club grounds (Bourgoin, Castres, Clermont...) share their name string
    # with a team's (Clermont's 2174 is the away team's name slot): renamed,
    # it would rename that team too, so those keep the stock name
    own_string = sid >= gsv.STADIUM_NAME_STRINGS_FROM and sid not in gsv.TEAM_NAME_STRING_IDS
    name = {"string_id": sid, "name": info["name"]} if info.get("name") and own_string else None
    return files, name


def _stadium_screen(cfg, stadium_files, centre_logo):
    """The custom stadium's giant screen for this match (backend
    stadium_screen): {"scene": game path of the scene pack, "tag": its
    texture, "centre_logo": competition logo or ""}; None when it has none."""
    info = (cfg.stadium or {}).get("data") or {}
    tag = (info.get("screen") or "").strip()
    scene = (info.get("scenes") or {}).get(cfg.environment)
    if not tag or not scene:
        return None
    game_path = next((g for g, f in stadium_files.items() if f == scene), None)
    if not game_path:
        return None
    return {"scene": game_path, "tag": tag, "centre_logo": centre_logo or ""}


def _stadium_stripes(cfg, stadium_files):
    """The custom stadium's own pitch stripes for this match's environment
    (backend pitch_stripes): {"scene": game path of the scene pack, "values":
    {"opacity", "brightness"}}; None when it keeps the pack's own."""
    info = (cfg.stadium or {}).get("data") or {}
    if cfg.mowing:
        scene = _scene(cfg)
        return {"scene": scene, "values": pitch_stripes.clean(cfg.mowing)} if scene else None
    values = pitch_stripes.clean(((info.get("stripes") or {}).get(cfg.environment)))
    scene = (info.get("scenes") or {}).get(cfg.environment)
    game_path = next((g for g, f in stadium_files.items() if f == scene), None) if scene else None
    return {"scene": game_path, "values": values} if values and game_path else None


def pitch_name(cfg):
    """The pitch texture of the match: the pick, or on "default" the
    stadium's default pitch (the stadium editor's); "default" = the scene's own."""
    name = cfg.pitch_texture or "default"
    if name == "default":
        name = ((cfg.stadium or {}).get("data") or {}).get("pitch") or "default"
    return name


def _own_pitch(cfg, stadium_files):
    """The mod's own pitch of this match (backend pitches): {"name", "pack"
    (file in mod data), "scene" (game path of the scene pack of the
    environment), "stadium" (the slot's FileName), "environment"}; None on
    one of the game's."""
    from backend import pitches
    name = pitch_name(cfg)
    info = (cfg.stadium or {}).get("data") or {}
    slot = gsv.STADIUM_SLOTS.get(info.get("game_id"))
    if not pitches.is_own(name) or not slot:
        return None
    env = cfg.environment
    scene = slot["scenes"].get(env) or f"stadiums/{slot['file']}.{env}"
    return {"name": name, "pack": os.path.join("pitches", str(name).lower() + ".big"),
            "scene": scene, "stadium": slot["file"], "environment": env}


def _pitch_lines(cfg):
    """The stadium's line style (backend pitch_lines): {"scene" (game path of
    the scene pack of the environment), "style"}; None for the game's lines."""
    info = (cfg.stadium or {}).get("data") or {}
    style = pitch_lines.clean(info.get("lines") or "")
    try:
        slot = gsv.STADIUM_SLOTS.get(int(info.get("game_id")))
    except (TypeError, ValueError):
        slot = None
    if not style or not slot:
        return None
    env = cfg.environment
    return {"scene": slot["scenes"].get(env) or f"stadiums/{slot['file']}.{env}", "style": style}


def _scene(cfg):
    """The game path of the match's scene pack (stadium, environment); None
    when the stadium has no slot."""
    info = (cfg.stadium or {}).get("data") or {}
    try:
        slot = gsv.STADIUM_SLOTS.get(int(info.get("game_id")))
    except (TypeError, ValueError):
        slot = None
    return slot and (slot["scenes"].get(cfg.environment) or f"stadiums/{slot['file']}.{cfg.environment}")


def _ad_motion(cfg):
    """{"ad_motion": {"scene", "mode"}} when the match sets it, else {}."""
    scene = _scene(cfg) if cfg.ad_motion else None
    return {"ad_motion": {"scene": scene, "mode": cfg.ad_motion}} if scene else {}


def _winter(cfg) -> bool:
    """A cold day: coats and scarves in the stands."""
    return cfg.environment == "cold" or cfg.precip_mode == "snow" or cfg.breath is True


def _crowd(cfg):
    """The crowd of this match (backend crowd): {"scene" (game path of the
    scene pack of the environment), "size", "colours" (bool: supporters in
    them, "shares" of the crowd), "winter" (coats), "mood"}; None
    when it is the game's own (always, while crowd.OPTIONS_ENABLED is off,
    and outside expert mode). A career match brings its attendance: "fill"
    and "shares" (cfg.crowd_fill, crowd_fans), for everyone."""
    if cfg.crowd_fill is not None:
        scene = _scene(cfg)
        return scene and {"scene": scene, "size": "full", "fill": cfg.crowd_fill, "colours": bool(cfg.crowd_fans),
                          "shares": cfg.crowd_fans, "winter": _winter(cfg), "mood": "normal"}
    from backend import crowd
    from shared.user_prefs import user_prefs
    if not crowd.OPTIONS_ENABLED or not user_prefs.expert_mode:
        return None
    fans = cfg.crowd_neutral < 100
    if cfg.crowd_size == "full" and not fans and cfg.crowd_mood == "normal" and not _winter(cfg):
        return None
    scene = _scene(cfg)
    return scene and {
            "scene": scene, "size": cfg.crowd_size, "colours": fans, "winter": _winter(cfg),
            "shares": crowd.fan_shares(cfg.crowd_neutral) if fans else None, "mood": cfg.crowd_mood}


def _stadium_flags(cfg):
    """The flags some grounds hang from the roof, and lay on the pitch: a
    World Cup match and a final left on "stock" get them, any other match
    none. An explicit on or off is kept."""
    if cfg.stadium_flags is None:
        return cfg.match_type == "world_cup" or bool(cfg.occasion)
    return cfg.stadium_flags


def _sleeve_patch(cfg, ds):
    """{"sleeve_patch": {"image", "badge"}}: the player's own picture, the
    competition's patch or a badge of its logo (Settings > Sleeve Patch);
    {} = the kits as they are."""
    from shared.user_prefs import user_prefs
    mode, own = user_prefs.sleeve_patch, user_prefs.sleeve_patch_file
    if mode == "own":
        return {"sleeve_patch": {"image": own, "badge": False}} if os.path.isfile(own) else {}
    tid, info = competition_branding.resolve(ds, getattr(cfg, "tournament_logo_choice", "") or "")
    for key in ("patch", "logo") if mode == "competition" else ():
        rel = _tournament_asset_path(ds, tid, (info or {}).get(key, ""))
        if rel:
            return {"sleeve_patch": {"image": os.path.join(config.mod_data_directory, rel), "badge": key == "logo"}}
    return {}


def _event_banner(cfg, ds):
    """{"event_banner": {"scene", "image", "ribbon", "cloth"}}: the competition's
    own dressing instead of the ground's World Cup one, when the flags are
    out; {} otherwise."""
    scene = _scene(cfg) if _stadium_flags(cfg) else None
    if not scene:
        return {}
    from app import event_banner
    return {"event_banner": {"scene": scene, **event_banner.for_match(ds, cfg)}}


def _anthem_code(info: dict):
    if info.get("type") == "club":
        return None
    return gsv.anthem_codes.get((info.get("name") or "").strip().lower())


def _presentation(home_info: dict, away_info: dict, cfg) -> dict:
    """Pre-match intro, anthem and haka (see gsv.anthem_choices)."""
    mode = {"stock": "auto"}.get(cfg.anthem, cfg.anthem)
    home_code, away_code = _anthem_code(home_info), _anthem_code(away_info)
    no_club = "club" not in (home_info.get("type"), away_info.get("type"))
    if mode == "away":
        code = away_code or home_code
    else:
        code = home_code or away_code
    if mode == "off":
        code, intro = None, "club"
    elif mode in ("home", "away"):
        intro = "anthem" if code else None
    else:
        intro = "anthem" if code and no_club else None
    auto_haka = mode != "off"
    def haka(info):
        return auto_haka and (info.get("name") or "").strip().lower() in gsv.haka_teams
    return {
        "anthem": code,
        "intro": intro,
        "haka_home": bool(cfg.haka_home or haka(home_info)),
        "haka_away": bool(cfg.haka_away or haka(away_info)),
    }


def _referee(ds, cfg):
    """match_data["referee"] (backend/referee.py): the chosen referee's head,
    kit and rules; {} = the game's own (always, outside expert mode)."""
    from app import referees
    from shared.user_prefs import user_prefs
    if not user_prefs.expert_mode:
        return {}
    pool = getattr(ds, "referees", None) or {}
    colours = [slot.kit(ds).get("color") for slot in (cfg.home, cfg.away)]
    kit = referees.resolve_kit(getattr(cfg, "referee_kit", ""), colours)
    return referees.match_data(pool, referees.pick(pool, cfg.referee), kit)


def build_match_data(ds: DataStore, cfg: MatchConfig):
    """Returns the backend match_data dict, or None if the selection is
    incomplete. Difficulty/half length/home side are the three newly-exposed
    keys the advanced panel adds — everything else matches the pre-redesign
    output byte-for-byte for a fixed selection."""
    if not (cfg.home.team_id and cfg.home.season and cfg.away.team_id and cfg.away.season):
        return None

    home_info = cfg.home.info(ds)
    selected_ball = _team_asset_path(ds, cfg.home.team_id, home_info.get("ball", ""))
    selected_banners = _team_asset_path(ds, cfg.home.team_id, home_info.get("banners", ""))

    ball_entry = cfg.ball_choice
    if isinstance(ball_entry, dict):
        source = ball_entry.get("source")
        # A picked ball whose files are missing (a tournament without one, say)
        # falls back to the home team's own.
        if source == "teams_json":
            picked = _team_asset_path(ds, ball_entry.get("team_id"), ball_entry.get("path", ""))
        elif source == "tournament":
            picked = _tournament_asset_path(ds, ball_entry.get("team_id"), ball_entry.get("path", ""))
        elif ball_entry.get("path"):
            picked = _relative_to_mod_data(ball_entry.get("path"))
        else:
            picked = ""
        selected_ball = _existing_ball(picked) or selected_ball

    stadium_id = 70  # default (Stade de France)
    if cfg.stadium and cfg.stadium.get("stadium_id"):
        stadium_id = int(cfg.stadium["stadium_id"])
    stadium_files, stadium_name = _custom_stadium(cfg)
    own_pitch = _own_pitch(cfg, stadium_files)

    home_count, away_count = cfg.controller_counts()
    user_controlled = 1 if home_count > 0 else 2

    kick_off = cfg.kick_off
    if kick_off == "random":
        kick_off = random.choice(["home", "away"])

    home_team_side = cfg.home_team_side
    if home_team_side == "random":
        home_team_side = random.choice(["left", "right"])

    tournament = cfg.shared_tournament
    if tournament:
        tid = tournament.get("tournament_id")
        tournament_logo = _tournament_asset_path(ds, tid, tournament.get("logo", ""))
    else:
        tournament_logo = _team_asset_path(ds, cfg.home.team_id, home_info.get("logos", {}).get("main", ""))

    # The advanced panel's "tournament logo" picker: a tournament's own logo
    # instead of the home team's.
    logo_choice = getattr(cfg, "tournament_logo_choice", "")
    logo_tid, t_info = competition_branding.resolve(ds, logo_choice)
    if logo_choice == "none":
        tournament_logo = ""        # no logo at all (game_files_processor writes a blank one)
    elif logo_tid:
        tournament_logo = _tournament_asset_path(ds, logo_tid, t_info.get("logo", "")) or tournament_logo
    competition_logo = tournament_logo if (tournament or logo_tid) and logo_choice != "none" else ""
    # Pads, posts and ads: the match's picks, else the stadium's own
    # (app/dressing.py).
    dressing_refs = {kind: dressing.resolve(cfg, kind) for kind in dressing.KINDS}

    # cfg.pitch_logo_choice (the advanced panel's own picker) overrides
    # whatever the tournament/team fallback above would have given — that
    # fallback in practice never fires anyway, since nothing ever sets
    # cfg.shared_tournament (see on_team_changed).
    pl_tid, pl_info = competition_branding.resolve(ds, cfg.pitch_logo_choice)
    if pl_tid:
        pl_raw = pl_info.get("pitch_logo", "")
        pitch_logo = _tournament_asset_path(ds, pl_tid, pl_raw) if pl_raw else ""
    elif tournament:
        pitch_logo_raw = tournament.get("pitch_logo", "")
        pitch_logo = (_tournament_asset_path(ds, tournament.get("tournament_id"), pitch_logo_raw)
                     if pitch_logo_raw else "")
    else:
        pitch_logo = ""

    halftime_length_map = {"2m": 0, "5m": 1, "10m": 2, "20m": 3, "40m": 4}

    # ── Advanced/.mis fields (config.advanced_user) ─────────────────────
    # Every one of these stays at its "omit the attribute" value unless the
    # advanced panel was actually used — see MatchConfig's own comment and
    # game_files_processor.create_mission_file, which is what treats these
    # keys as optional. wind_dir_deg (a compass bearing, the natural UI
    # control) is turned into a ground-plane unit vector here since x/y/z is
    # the .mis's own representation, not something the UI needs to expose.
    wind_x = wind_z = 0.0
    if cfg.wind_power:
        from app.challenges import attack_sign
        wind_x, wind_z = wind_world_xz(
            cfg.wind_dir_deg % 360.0,
            attack_sign("home", home_team_side, cfg.mission_mode_period))

    mission_state = {}
    # A time with no mode name is the stock mid-match restart (MODE name=""
    # time=... + NIS kick_off) — see app/challenges.start_state.
    if cfg.mission_mode_name or cfg.mission_mode_time is not None:
        mission_state = {
            "mode_name": cfg.mission_mode_name,
            "mode_time": cfg.mission_mode_time,
            "mode_period": cfg.mission_mode_period,
        }

    size = squad_size(ds, cfg)
    match_data = {
        "difficulty": difficulty.mission_difficulty(cfg.difficulty),
        "halftime_length": halftime_length_map.get(cfg.halftime_length, 1),
        "matchType": gsv.match_type.get(cfg.match_type, 0),
        "matchSubType": gsv.match_subtype.get(cfg.match_subtype, 0),
        "user_controlled_team": user_controlled,
        "controllers": {
            slot_id: {"kbd": "cpu", "cpu": "cpu"}.get(c["zone"], c["zone"]).replace("home", "team_A").replace("away", "team_B")
            if c["zone"] in ("home", "away") else "cpu"
            for slot_id, c in cfg.controllers.items()
        },
        "lock_controllers": cfg.lock_controllers,
        "laws": {"rule_5022": cfg.law_5022, "rule_22m": cfg.law_22m,
                 "penalty_touch_end": cfg.law_penalty_touch, "squad_23": size == matchday.FULL},
        "stadium": stadium_id,
        # a custom stadium: game path -> file (mod data) put over its slot's,
        # and the name it shows in the game ({} / None: the stock stadium)
        "stadium_files": stadium_files,
        "stadium_name": stadium_name,
        "stadium_screen": _stadium_screen(cfg, stadium_files, competition_logo),
        "stadium_stripes": _stadium_stripes(cfg, stadium_files),
        "pitch_lines": _pitch_lines(cfg),
        "pads": dressing_refs["pads"],
        "posts": dressing_refs["posts"],
        "adboards": dressing_refs["ads"],
        "kick_off": kick_off,
        # Was set on cfg by the advanced panel's side row but never actually
        # read into this dict — create_mission_file's side= always fell back
        # to its own "left" default regardless of the picker.
        "home_team_side": home_team_side,
        "environment": cfg.environment,
        "pitch_texture": "default" if own_pitch else pitch_name(cfg),   # the game takes only its own names
        "own_pitch": own_pitch,
        "crowd": _crowd(cfg),
        **_ad_motion(cfg),
        **_event_banner(cfg, ds),
        **_sleeve_patch(cfg, ds),
        "rain": cfg.rain,
        "fog": cfg.fog if cfg.fog in gsv.fog_levels else "off",
        "ball": selected_ball,
        "banners": selected_banners,
        "tournament_logo": tournament_logo,
        # NOT "pitch_logo" — game_files_processor.edit_graphics_files reads
        # match_data["pitch_logos"] (plural); the singular key here meant
        # this was silently a no-op for every match until now.
        "pitch_logos": pitch_logo,
        # where the logos go and how many (the stadium's "pitch_logos",
        # backend/pitch_logos): None = the game's own layout
        "pitch_logo_layout": ((cfg.stadium or {}).get("data") or {}).get("pitch_logos"),
        "flags": _team_asset_path(ds, cfg.home.team_id, home_info.get("flags", "")),
        "referee": _referee(ds, cfg),
        # ── Advanced/.mis fields — see the comment above and MatchConfig's
        # own for what each depends on. All at their "omit" default unless
        # the advanced panel (config.advanced_user) was used.
        "wind_power": None if cfg.wind_power is None else min(WIND_POWER_MAX, cfg.wind_power),
        "wind_x": wind_x,
        "wind_z": wind_z,
        "precip_mode": cfg.precip_mode,
        "snow_intensity": cfg.snow_intensity,
        "breath": cfg.breath,
        **_presentation(home_info, cfg.away.info(ds), cfg),
        "trophy_lift": _trophy_lift(cfg),
        "trophy_files": _trophy_files(cfg),
        "trophy_lifter": cfg.trophy_lifter,
        "stadium_flags": _stadium_flags(cfg),
        "kick_assist": cfg.kick_assist,
        "match_restart": bool(cfg.restart_allowed),
        "mission_state": mission_state,
        "mission_nis": list(cfg.mission_nis),
        "score_events": list(cfg.score_events),
        "objectives": list(cfg.objectives),
        "cards": list(cfg.cards),
        "team_A": _build_team_match_data(ds, cfg.home, True, size),
        "team_B": _build_team_match_data(ds, cfg.away, False, size),
    }
    # legend/immortal: stock elite AI plus a strengthened CPU roster.
    return difficulty.apply(match_data, cfg.difficulty, home_count, away_count)
