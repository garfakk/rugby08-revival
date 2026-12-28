""" 
This file contains the core functions of the patch that are used to start a match with the desired configuration
The function start_match() is the only function that you should be using (unless you know what you are doing, like debugging etc.)

You can load this script as a module, in this case you need to call the function start_match().
This is the preferred option if you are using the user interface to start the game.
The function start_match() take one input argument 'match_data', which shall be a dict filled with the proper data.
The content of this variable must match the structure provided in 'match_data.yaml', converted as a python dict.

Alternatively you can run this script directly, in this case the match data will be read from the file 'match_data.yaml'.


"""
import hashlib
import struct
import os
import re
import time
import math
import random
from PIL import Image
import subprocess
import xml.etree.ElementTree as ET
import xml.dom.minidom
import yaml
import configparser
import argparse
import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent.parent))

# Custom modules
import backend.process_handler
from backend.game_specific_variables import *
from backend.mod_utils import *
from backend import ad_scroll, adboards, crowd, crowd_3d, game_strings, referee, pitch_lines, pitch_stripes, pitches, stadium_dressing, stadium_screen, team_colours
from shared.app_paths import assets_directory
from shared.config import *

from shared.log import get_logger
from shared import i18n, kit_files
from shared.game_text import game_name

log = get_logger(__name__)


# Players' names on the back of the shirts (shared/shirt_names.py): the
# printer that letters them onto the kit's back textures, and the name for
# each texture (index 0 = shirt 1), or (None, []) when the team has none.
def shirt_name_printer(team_data, kit_back_pattern):
  spec = team_data.get('shirt_names')
  if not spec or not spec.get('names'):
    return None, []
  if '%' not in kit_back_pattern:
    log.info(f"{team_data.get('name')}: shirt names need a PNG back-number series, not {kit_back_pattern}")
    return None, []
  try:
    from shared import shirt_names
    # the style arrives already merged (season + kit keys): one dict serves as both
    style = shirt_names.normalise_style(spec.get('style'), spec.get('style'))
    style['enabled'] = True
    font_path = spec.get('font_path') or ''
    variation = spec.get('font_variation')
    if not os.path.isfile(font_path):
      font_path, variation, _ = shirt_names.resolve_font(spec.get('style', {}).get('font'))
    printer = shirt_names.BackPrinter(style, font_path, shirt_names.expand_back_paths(kit_back_pattern),
                                      variation)
    return printer, list(spec['names'])
  except Exception as e:
    log.warning(f"{team_data.get('name')}: shirt names disabled: {e}")
    return None, []


# This function creates a mission file into the game directory with the match configuration (teams, stadium, environment, etc.)
# End of each period in the game's table (1st/2nd half, extra time 1/2, sudden death).
PERIOD_END = (2400, 4800, 5400, 6000, 6600)


def mission_mode_clock(time_, period):
    """<MODE time period> as strings, made consistent. The game takes the end
    of a period from the period number, not from the clock: a start at 79:30
    with the period blank (= 1st half) snaps back to 40:00, and a clock held
    at or past its period's end never equals it, so the next period (extra
    time) freezes at 80:00. So a blank or too early period becomes the one the
    time falls in (exactly 2400 / 4800 = the end of the half it closes), a
    later explicit period (extra time) is kept, and a time past the end of
    its period is capped to that end."""
    if time_ is None:
        return "", ("" if period is None else str(period))
    t = max(0, int(time_))
    natural = next((i for i, end in enumerate(PERIOD_END) if t <= end), len(PERIOD_END) - 1)
    p = min(max(natural if period is None else int(period), natural), len(PERIOD_END) - 1)
    return str(min(t, PERIOD_END[p])), str(p)


def create_mission_file(match_data):

    missionFilePath = os.path.join(config.game_launcher_directory, game_filenames['missionFile'])

    try:
        ctrl_map = {"team_A": "home", "team_B": "away", "cpu": "off"}
        controllers = match_data.get("controllers", {})
        c0 = ctrl_map.get(controllers.get(1, "cpu"), "off")
        c1 = ctrl_map.get(controllers.get(2, "cpu"), "off")
        c2 = ctrl_map.get(controllers.get(3, "cpu"), "off")
        c3 = ctrl_map.get(controllers.get(4, "cpu"), "off")

        # match_data["kick_off"] is "home" or "away" (resolved from "random" upstream)
        if match_data.get("kick_off", "home") == "home":
            kickoff = "home"
        else:
            kickoff = "away"

        mission_attrs = {
            "name": "user_mission",
            "date": "20061231",
            "type": "1",
            "league": "international",
            "halflength": str(match_data.get('halftime_length', 1)),
            "stadiumid": str(match_data.get("stadium", 70)),
            "hometeamid": str(teams_id['team_A']),
            "awayteamid": str(teams_id['team_B']),
            "diff": str(match_data.get('difficulty', 0)),
            "matchtype": str(match_data.get('matchType', 0)),
            "matchsubtype": str(match_data.get('matchSubType', 0)),
            "control": "0",
            # "control": str(1 if match_data.get('user_controlled_team', 0) == 1 else 0), # Should determined based on controllers, to be changed? if really necessary (hard coded 0 seems to works well also)
            "side": str(match_data.get('home_team_side', 'left')),
            "c0": c0,
            "c1": c1,
            "c2": c2,
            "c3": c3,
        }

        # ── advanced: presentation (each a real reR08 patch, default-on) ───
        # reR08 ENABLE_ANTHEM: anthem = a stock team code (match_data_builder
        # resolves it); intro = "anthem" / "club" forces that intro.
        anthem = match_data.get("anthem")
        if anthem is not None and str(anthem).isdigit():
            mission_attrs["anthem"] = str(anthem)
        if match_data.get("intro") in ("anthem", "club"):
            mission_attrs["intro"] = match_data["intro"]
        if match_data.get("haka_home"):
            mission_attrs["haka0"] = "1"          # reR08 ENABLE_HAKA
        if match_data.get("haka_away"):
            mission_attrs["haka1"] = "1"
        trophy_lift = match_data.get("trophy_lift")
        if trophy_lift and trophy_lift not in ("stock", "off"):
            mission_attrs["trophy_lift"] = trophy_lift   # reR08 ENABLE_TROPHY_LIFT
            if match_data.get("trophy_lifter"):
                mission_attrs["trophy_lifter"] = match_data["trophy_lifter"]
        stadium_flags = match_data.get("stadium_flags")
        if stadium_flags is not None:
            # reR08 ENABLE_STADIUM_FLAGS — no-op on stadiums without RWC
            # dressing groups, harmless everywhere else.
            mission_attrs["stadium_flags"] = "on" if stadium_flags else "off"
        if "match_restart" in match_data:
            # reR08 ENABLE_MATCH_RESTART: the quit popup's Restart Match
            mission_attrs["match_restart"] = "on" if match_data["match_restart"] else "off"
        if match_data.get("kick_assist"):
            # reR08 ENABLE_EASY_GOALKICK — depends on wind (below) being on.
            mission_attrs["kickassist"] = "on"
        # reR08 ENABLE_CPU_EDGE: legend/immortal CPU at lineouts and rucks
        # (app.difficulty; only set for a human vs CPU match).
        for key, value in (match_data.get("cpu_edge") or {}).items():
            mission_attrs[key] = value if isinstance(value, str) else str(int(value))
        # reR08 ENABLE_REFEREE_RULES: the chosen referee's ref_* strictness
        mission_attrs.update(referee.mission_rules(match_data))

        mission = ET.Element("MISSION", mission_attrs)

        # Create the GAME element
        game = ET.SubElement(mission, "GAME")

        # Add ENVIRONMENT element under GAME
        environment = ET.SubElement(game, "ENVIRONMENT")

        # Add WEATHER element under ENVIRONMENT
        # env/pitchtex: reR08 patches_dll ENABLE_ENVIRONMENT/ENABLE_PITCH.
        # pitch_texture's UI default/unset state is "default" (env is
        # always a concrete stadium environment, never unset) — neither
        # is in either patch's whitelist, so it's always safe to emit:
        # an unrecognized value just falls back to the stadium's own
        # stock behaviour.
        weather_attrs = {
            "pitch": "0",
            "temp": "0",
            # reR08 ENABLE_WEATHER: 0 = none, 1/2 = rain, 3 = snow.
            "precipitation": "1" if match_data.get("rain") else "0",
            "env": str(match_data.get("environment") or "default"),
            "pitchtex": str(match_data.get("pitch_texture") or "default"),
        }
        # ── advanced: precipitation mode (supersedes the plain rain flag
        # above when set) + real falling snow. precipitation="3" alone
        # renders no snow — reR08 ENABLE_SNOWFX needs its own precip=/
        # intensity= pair to actually show it; see game_specific_variables.
        precip_mode = match_data.get("precip_mode")
        if precip_mode and precip_mode != "stock":
            weather_attrs["precipitation"] = str(precipitation_id.get(precip_mode, 0))
            weather_attrs["precip"] = precip_mode
            if precip_mode == "snow" and match_data.get("snow_intensity") is not None:
                weather_attrs["intensity"] = str(match_data["snow_intensity"])
        fog = match_data.get("fog")
        if fog and fog != "off":
            weather_attrs["fog"] = fog                            # reR08 ENABLE_FOG preset
        breath = match_data.get("breath")
        if breath is not None:
            weather_attrs["breath"] = "on" if breath else "off"   # reR08 ENABLE_BREATH

        weather = ET.SubElement(environment, "WEATHER", weather_attrs)

        # WIND element under WEATHER. reR08 ENABLE_WIND: power = band
        # 0..10 (0 = calm, 1..3 stock bands, 4..10 extended); x/y/z direction
        # only (normalized) — match_data_builder turns the UI's compass
        # bearing into wind_x/wind_z (ground plane, y always 0).
        # Always written: the stock .mis reader (FUN_004bf0d0) reads <WIND>
        # attributes without a null check, so a mission without it crashes
        # the game during loading (AV at Rugby08.exe+0x46572c).
        # wind_power None (Settings > Wind: Default) rolls the stock random
        # wind instead: band rand(0,3), random ground-plane direction — what
        # the game itself does at 0x4c0047 / FUN_004f6cc0.
        wind_power = match_data.get("wind_power")
        if wind_power is None:
            wind_power = random.randint(0, 3)
            angle = random.uniform(0, 2 * math.pi)
            wind_x, wind_z = round(math.sin(angle), 4), round(math.cos(angle), 4)
        else:
            wind_x = match_data.get("wind_x", 0)
            wind_z = match_data.get("wind_z", 0)
        if not wind_power:
            wind_x = wind_z = 0
        # The stock reader parses x/y/z with atol (0x4bf1f1): "-0.7071" reads
        # as 0, and a zero vector is calm to the wind patch. Write integers;
        # the patch normalizes, so only the direction counts.
        ET.SubElement(weather, "WIND", {
            "power": str(wind_power),
            "x": str(round(float(wind_x) * WIND_VECTOR_SCALE)),
            "y": "0",
            "z": str(round(float(wind_z) * WIND_VECTOR_SCALE)),
        })

        state = ET.SubElement(game, "STATE")

        # ── advanced: hand-authored score-so-far. Empty by default (an
        # ordinary 0-0 kickoff, same as before this existed) — each entry
        # becomes one <EVENT>, in the same shape 93 stock missions use.
        score = ET.SubElement(state, "SCORE")
        for ev in match_data.get("score_events") or []:
            if not ev.get("type"):
                continue
            ET.SubElement(score, "EVENT", {
                "type": ev["type"],
                "team": ev.get("team") or "home",
                "player": str(ev.get("player", 0)),
                "time": str(ev.get("time", 0)),
            })

        # ── advanced: hand-authored start mode. "" (default) keeps the
        # mod's own long-standing behaviour: no name/time/period, just a
        # plain kickoff. EXPERIMENTAL beyond that — mode_name/time/period
        # are real stock <MODE> attrs (verified: this is the schema all 93
        # stock .mis files use), but dropping a mode like "PEN K" into an
        # otherwise-ordinary exhibition match (no matching NIS/history) is
        # not in-game confirmed.
        mission_state = match_data.get("mission_state") or {}
        mode_time, mode_period = mission_mode_clock(
            mission_state.get("mode_time"), mission_state.get("mode_period"))
        mode = ET.SubElement(state, "MODE", {
            'name': mission_state.get("mode_name", ""),
            'offensiveteam': kickoff,
            'time': mode_time,
            'period': mode_period,
        })

        # ── advanced: restart position(s) that go with the start mode
        # above (where to place the ball/players for a scrum/lineout/
        # penalty). Stock missions carry 0-2 of these, always right after
        # <MODE> inside <STATE> — same placement here. EXPERIMENTAL, same
        # caveat as MODE: schema verified, in-game behaviour outside a
        # plain kickoff is not.
        def _num_or_blank(v):
            return "" if v is None or v == "" else str(v)

        for nis in match_data.get("mission_nis") or []:
            ET.SubElement(state, "NIS", {
                "script_name": nis.get("script_name", ""),
                "controller": str(nis.get("controller", 0) or 0),
                "team": nis.get("team") or "home",
                "player": str(nis.get("player", 0) or 0),
                "angle": _num_or_blank(nis.get("angle")),
                "x": _num_or_blank(nis.get("x")),
                "y": _num_or_blank(nis.get("y")),
                "z": _num_or_blank(nis.get("z")),
            })

        # Add OBJECTIVES element under MISSION. Empty by default (same as
        # before). Each entry's Type must be one of gsv.objective_types —
        # anything else is a no-op UnknownObjective in the stock dispatcher,
        # see game_specific_variables.py.
        objectives = ET.SubElement(mission, "OBJECTIVES")
        for obj in match_data.get("objectives") or []:
            if not obj.get("type"):
                continue
            obj_el = ET.SubElement(objectives, "OBJECTIVE", {
                "stringid": obj.get("stringid", ""),
                "type": obj["type"],
                "mustpass": "1" if obj.get("mustpass") else "0",
            })
            for param in obj.get("parameters") or []:
                if not param.get("name"):
                    continue
                ET.SubElement(obj_el, "PARAMETER", {
                    "name": param["name"],
                    "value": str(param.get("value", "")),
                })

        # reR08 ENABLE_CARDS: cards the referee gives at a set match minute
        # (shown at the next stoppage, like a stock card). No element = stock.
        cards = [c for c in match_data.get("cards") or [] if c.get("jersey")]
        if cards:
            events = ET.SubElement(mission, "EVENTS")
            for card in cards:
                attrs = {"team": card.get("team") or "home", "jersey": str(int(card["jersey"])),
                         "type": card.get("type") or "yellow"}
                if card.get("minute") is not None:
                    attrs["minute"] = str(card["minute"])
                ET.SubElement(events, "CARD", attrs)

        # Write the XML to the file
        xml_str = ET.tostring(mission, encoding='utf-8', method='xml').decode()
        pretty_xml = xml.dom.minidom.parseString(xml_str).toprettyxml(indent="    ")

        with open(missionFilePath, 'w', encoding='utf-8') as file:
            file.write(pretty_xml)

        log.info(f"Mission file created successfully")

    except Exception as e:
        log.error(f"Error while creating mission file: {e}")


# True when the player's boot_style is an image path whose file exists (custom boots slot).
def has_custom_boots(player):
    value = player.get("boot_style", 0)
    return not isinstance(value, int) and custom_asset_exists(str(value), config.mod_data_directory)


# Stock boot style (0-9). Out-of-range ints and unusable paths fall back to 0.
def stock_boot_style(player):
    value = player.get("boot_style", 0)
    if isinstance(value, int) and value in boot_style_id:
        return value
    log.warning(f"Invalid boot style for player {player.get('name')}: {value!r}. Using style 0.")
    return 0


# True when the stock gloved skin texture should be used: gloves switched on, or a
# custom gloves image that cannot be found (keep gloves rather than a placeholder).
def wears_stock_gloves(player):
    gloves = player.get("gloves", False)
    if gloves is True:
        return True
    return is_custom_asset(gloves) and not custom_asset_exists(gloves, config.mod_data_directory)


def _adboard_templates():
    """(World Cup layout FSH, Standard layout FSH): the stock files whose
    headers every built set keeps (backend/adboards.py)."""
    with open(os.path.join(config.static_files_directory, game_filenames["adboards"]), "rb") as f:
        wc = f.read()
    with open(os.path.join(assets_directory(), "stock_game", "adboards_standard.fsh"), "rb") as f:
        std = f.read()
    return wc, std


def deploy_pads(match_data):
    """The game's pads-and-flags file (the stadium XML names one for every
    stadium) from the match's pads set and posts set (match_data["pads"] /
    ["posts"]: folders in the mod data or "stock:" references; none = the
    stock World Cup textures), backend/stadium_dressing.py."""
    pads_ref, posts_ref = match_data.get("pads") or "", match_data.get("posts") or ""
    stock = [stadium_dressing.stock_game_path(r) for r in (pads_ref, posts_ref)
             if stadium_dressing.is_stock(r)]
    stadium_dressing.prefetch_stock(stock)
    pads = stadium_dressing.load(pads_ref, "pads")
    posts = stadium_dressing.load(posts_ref, "posts")
    with open(os.path.join(config.game_launcher_directory, game_filenames["stadium_graphics"]), "wb") as f:
        f.write(stadium_dressing.build(pads, posts))
    log.info(f"Pads: {pads_ref or 'default'}, posts: {posts_ref or 'default'}")


# The XML that names, per "<stadium file>.<environment>", the ads and pads
# files a stadium scene loads (static_files; every entry points at the files
# deploy_pads / deploy_adboards write).
DRESSING_XML = "456c6d548b2e7a8a1d9c7016d63d7bfe.xml"


def ensure_dressing_entry(match_data):
    """A scene the XML has no entry for (an environment a custom stadium adds
    to its slot: Stade Marcel Michelin's day on the night-only Clermont slot)
    loads no pads, flags or posts: the game paints its missing-texture image
    on them. Add the match's "<file>.<environment>" with the ad layout of the
    slot's other entries (Standard when it has none). Returns True if added."""
    slot = STADIUM_SLOTS.get(int((match_data or {}).get("stadium") or 0))
    env = str((match_data or {}).get("environment") or "").lower()
    if not slot or not env:
        return False
    key = f"{slot['file']}.{env}"
    path = os.path.join(config.game_launcher_directory, DRESSING_XML)
    if not os.path.isfile(path):
        path_src = os.path.join(config.static_files_directory, DRESSING_XML)
        if not os.path.isfile(path_src) or not copy_file(path_src, path):
            return False
    with open(path, "r", encoding="utf-8") as f:
        xml = f.read()
    if f'<stadium name="{key}">' in xml:
        return False
    m = re.search(r'<stadium name="' + re.escape(slot["file"]) + r'\.[a-z]+">\s*(<default[^>]*/>)', xml)
    default = m.group(1) if m else '<default \t\tads="Standard\\France_Standard"\t\tpads="Tournaments\\World_Cup"/>'
    entry = f'\t<stadium name="{key}">\n\t\t{default}\n\t</stadium>\n'
    xml = xml.replace("</stadiums>", entry + "</stadiums>", 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(xml)
    log.info(f"Stadium dressing XML: {key} added (pads, flags, posts, ads)")
    return True


def deploy_adboards(match_data):
    """Put the match's ad set (match_data["adboards"]: a .fsh, an image or a
    folder in the mod data; none = the mod's own World Cup set) over the two
    ad files the stadium XML names, one per board layout: a stadium of the
    other layout would map the textures wrongly (backend/adboards.py)."""
    wc, std = _adboard_templates()
    chosen = (match_data or {}).get("adboards")
    ad_set = None
    if chosen:
        try:
            ad_set = adboards.load_ref(chosen)
        except (OSError, ValueError, struct.error) as e:
            log.warning(f"Ignoring adboards {chosen}: {e}")
    if ad_set is None:
        ad_set = adboards.from_fsh(wc)
    for name, data in adboards.build_all(ad_set, wc, std).items():
        with open(os.path.join(config.game_launcher_directory, name), "wb") as f:
            f.write(data)
    log.info(f"Adboards: {chosen or 'default'}")


def _add_roof_flag(banners_filepath, flag_filepath=""):
    """Give a team banners file the roof-flag texture the World Cup stadium
    dressing looks up ("_wcb", complete_banners in backend.mod_utils); without
    it the game paints its missing-texture image on the roof flags. The flag is
    the picture `flag_filepath`, or the file's own second flag."""
    flag = None
    if flag_filepath:
        try:
            with Image.open(flag_filepath) as img:
                flag = img.convert("RGBA")
        except OSError as e:
            log.warning(f"Pitch flag {flag_filepath} not read, second flag used: {e}")
    try:
        with open(banners_filepath, "rb") as f:
            data = f.read()
        full = complete_banners(data, flag)
        if full is not data:
            with open(banners_filepath, "wb") as f:
                f.write(full)
            log.debug(f"{os.path.basename(banners_filepath)}: _wcb roof flag added")
    except (OSError, ValueError, struct.error) as e:
        log.warning(f"Roof flag not added to {banners_filepath}: {e}")


# This function copies all the graphics files (logos, kits, etc) into the game folder and edit them if necessary
def edit_graphics_files(match_data):

  # Copy tournament logo file from template and edit it
  tournament_logo_filepath = os.path.join(config.game_launcher_directory, game_filenames['tournament_logo'])
  tournament_logo_template_filepath = os.path.join(config.templates_directory, template_filenames['tournament_logo'])
  tournament_logo_source_filepath = os.path.join(config.mod_data_directory, match_data['tournament_logo'])
  if copy_file(tournament_logo_template_filepath, tournament_logo_filepath):
    #   add_image_to_fsh_file(tournament_logo_filepath, tournament_logo_source_filepath, fsh_image_sizes["tournament_logo"], fsh_files_offsets["tournament_logo"])
      if match_data.get('tournament_logo'):
        replace_asset_in_fsh_file(tournament_logo_filepath, tournament_logo_source_filepath, index = 0)
      else:
        # no tournament logo: a fully transparent one, not the template's
        replace_asset_in_fsh_file(tournament_logo_filepath,
                                  Image.new("RGBA", fsh_image_sizes["tournament_logo"], (0, 0, 0, 0)),
                                  index = 0)
 
  # The competition's own trophy, standing in for the lifted ceremony's stock
  # one (match_data_builder._trophy_files): this match only, cleaned before the next
  for game_name, source in (match_data.get('trophy_files') or {}).items():
    copy_file(os.path.join(config.mod_data_directory, source),
              os.path.join(config.game_launcher_directory, game_name))

  # Create ball file (either copy .fsh file or create it from images)
  ball_filepath = os.path.join(config.game_launcher_directory, game_filenames['ball'])
  if match_data['ball'][-4:] == ".fsh":
      copy_file(os.path.join(config.mod_data_directory, match_data['ball']), ball_filepath)
  else:
        if copy_file(os.path.join(config.templates_directory, template_filenames['ball']), ball_filepath):
            for index in range (0, 2):
              ball_image_filepath = os.path.join(config.mod_data_directory, match_data['ball'].replace("%", str(index+1)))
            #   add_image_to_fsh_file(ball_filepath, ball_image_filepath, fsh_image_sizes['ball'], fsh_files_offsets[f"ball_{index+1}"])
              replace_asset_in_fsh_file(ball_filepath, ball_image_filepath, index = index)
        else:
            log.error("Error while copying ball template file")

  # Post pads, corner flags and posts: one file built from the two sets.
  try:
    ensure_dressing_entry(match_data)
  except (OSError, ValueError) as e:
    log.warning(f"Stadium dressing XML not updated: {e}")
  try:
    deploy_pads(match_data)
  except (OSError, ValueError, struct.error) as e:
    log.warning(f"Pads not written: {e}")
  # Ad boards, one file per stadium layout.
  try:
    deploy_adboards(match_data)
  except (OSError, ValueError, struct.error) as e:
    log.warning(f"Adboards not written: {e}")

  # Copy pitch logo file template and edit it
  pitch_logo_filepath = os.path.join(config.game_launcher_directory, game_filenames['pitch_logo'])
  pitch_logo_template_filepath = os.path.join(config.templates_directory, template_filenames['pitch_logo'])
  pitch_logo_pattern = match_data.get('pitch_logos', '')
  pitch_logo_1 = pitch_logo_pattern.replace('%', '1', 1)
  pitch_logo_2 = pitch_logo_pattern.replace('%', '2', 1)

  if copy_file(pitch_logo_template_filepath, pitch_logo_filepath):
    if pitch_logo_1:
      #   add_image_to_fsh_file(pitch_logo_filepath, os.path.join(config.mod_data_directory, pitch_logo_1), fsh_image_sizes["pitch_logo_1"], fsh_files_offsets["pitch_logo_1"])
      replace_asset_in_fsh_file(pitch_logo_filepath, os.path.join(config.mod_data_directory, pitch_logo_1), index = 0)
    if pitch_logo_2:
      #   add_image_to_fsh_file(pitch_logo_filepath, os.path.join(config.mod_data_directory, pitch_logo_2), fsh_image_sizes["pitch_logo_2"], fsh_files_offsets["pitch_logo_2"])
      replace_asset_in_fsh_file(pitch_logo_filepath, os.path.join(config.mod_data_directory, pitch_logo_2), index = 1)

  # A larger picture for the side logos (each layout entry shows its cell)
  if match_data.get('pitch_logo_sheet'):
    try:
      _write_pitch_logo_sheet(pitch_logo_filepath, match_data['pitch_logo_sheet'])
    except (OSError, ValueError, IndexError, struct.error) as e:
      log.warning(f"Pitch logo sheet not written: {e}")

  # The logos' places (and number): the game's own model unless the
  # stadium lays them out (backend/pitch_logos)
  layout = match_data.get('pitch_logo_layout')
  if layout is not None:
    from backend import pitch_logos
    try:
      with open(os.path.join(config.game_launcher_directory, pitch_logos.FILENAME), "wb") as fh:
        fh.write(pitch_logos.build(layout))
    except (OSError, ValueError, struct.error) as e:
      log.warning(f"Pitch logo layout not written: {e}")

  for team in ['team_A', 'team_B']:

    # Create banners file
    banners_filepath = os.path.join(config.game_launcher_directory, game_filenames[team]['banners'])
    if match_data[team]['banners'][-4:] == ".fsh":
        copy_file(os.path.join(config.mod_data_directory, match_data[team]['banners']), banners_filepath)
    else:
        if copy_file(os.path.join(config.templates_directory, template_filenames['banners']), banners_filepath):
            for index in range(0, 4):
                banner_image_filepath = os.path.join(config.mod_data_directory, match_data[team]['banners'].replace("%", str(index+1)))
                #   add_image_to_fsh_file(banners_filepath, banner_image_filepath, fsh_image_sizes['banners'], fsh_files_offsets["banner_1"] + (fsh_files_offsets["banner_n"] * index))
                replace_asset_in_fsh_file(banners_filepath, banner_image_filepath, index = index)
    _add_roof_flag(banners_filepath, pitch_flag_path(os.path.join(config.mod_data_directory, match_data[team]['banners'])))


    # Create crowd file
    # Warning: work in progress, not fully implemented yet
    # # 1. Extract the stadium BIG file from data.gob (temporary working file)
    # stadium_big_filename = "f989db0b8ad1f2a3c8b5ab10f314c1ed.big"
    # stadium_big_filepath = os.path.join(config.R08_directory, stadium_big_filename)
    # extract_result = extract_files_from_big_archive(config.R08_data_gob_filepath, stadium_big_filename, config.R08_directory)
    # # extract_result = extract_files_from_big_archive(stadium_big_filepath, "Crowd.fsh", config.temp_directory)
    # # 2. Create the crowd.fsh file (temporary working file, inserted into the BIG below)
    # crowd_filepath = os.path.join(config.temp_directory, game_filenames['crowd'])
    # if match_data['crowd'][-4:] == ".fsh":
    #     copy_file(os.path.join(config.mod_data_directory, match_data['crowd']), crowd_filepath)
    # else:
    #     if copy_file(os.path.join(config.templates_directory, template_filenames['crowd']), crowd_filepath):
    #         for index in range(0, 4):
    #             crowd_image_filepath = os.path.join(config.mod_data_directory, match_data['crowd'].replace("%", str(index+1)))
    #             add_image_to_fsh_file(crowd_filepath, crowd_image_filepath, fsh_image_sizes['crowd'], fsh_files_offsets["crowd_1"] + (fsh_files_offsets["crowd_n"] * index))
    # # 3. Add the edited crowd.fsh file into the stadium BIG file
    # add_file_to_big_archive(stadium_big_filepath, crowd_filepath, "Crowd.fsh", True)

    # Filepaths for minikits
    # minikit_filepath = os.path.join(config.game_launcher_directory, game_filenames[team]['minikit'])
    # minikit_template_filepath = os.path.join(config.templates_directory, template_filenames[team]['minikit'])

    # Kits filepaths
    kit_front_big_template_filepath = os.path.join(config.templates_directory, template_filenames[team]['kit_front_big'])
    kit_front_fsh_template_filepath = os.path.join(config.templates_directory, template_filenames[team]['kit_front_fsh'])
    kit_back_fsh_template_filepath = os.path.join(config.templates_directory, template_filenames[team]['kit_back'])
    kit_front_fsh_filepath = os.path.join(config.temp_directory, template_filenames[team]['kit_front_fsh'])   # This is a temporary file that will be inserted in the BIG file
    kit_front_big_filepath = os.path.join(config.game_launcher_directory, game_filenames[team]['kit_front'])    
    kit_back_fsh_filepath = os.path.join(config.game_launcher_directory, game_filenames[team]['kit_back'])
    kit_front_source_filepath = os.path.join(config.mod_data_directory, match_data[team]['kit_front'])
    kit_back_source_filepath = os.path.join(config.mod_data_directory, match_data[team]['kit_back'])
    
    # Filepaths for logos
    logos_filepath = os.path.join(config.game_launcher_directory, game_filenames[team]['logos'])
    logos_template_filepath = os.path.join(config.templates_directory, template_filenames[team]['logos'])
    logo_main_source_filepath = os.path.join(config.mod_data_directory, match_data[team]['logo'])
    logo_small_source_filepath = os.path.join(config.mod_data_directory, match_data[team]['logo_small'])
    logo_left_source_filepath = os.path.join(config.mod_data_directory, match_data[team]['logo_left'])
    logo_right_source_filepath = os.path.join(config.mod_data_directory, match_data[team]['logo_right'])

    # Copy minikit FSH template and edit it (the team logo is used for the in-game minikit)
    # if copy_file(minikit_template_filepath, minikit_filepath):
        # replace_asset_in_fsh_file(minikit_filepath, logo_main_source_filepath, index = 0)
        
    # Create logos FSH file
    if copy_file(logos_template_filepath, logos_filepath):
        # add_image_to_fsh_file(logos_filepath, logo_main_source_filepath, fsh_image_sizes['logo_main'], fsh_files_offsets["logo_main"])
        replace_asset_in_fsh_file(logos_filepath, logo_main_source_filepath, index = 0)
        # add_image_to_fsh_file(logos_filepath, logo_small_source_filepath, fsh_image_sizes['logo_small'], fsh_files_offsets["logo_small"])
        replace_asset_in_fsh_file(logos_filepath, logo_small_source_filepath, index = 1)
        # add_image_to_fsh_file(logos_filepath, logo_left_source_filepath, fsh_image_sizes['logo_left'], fsh_files_offsets["logo_left"])
        replace_asset_in_fsh_file(logos_filepath, logo_left_source_filepath, index = 2)
        # add_image_to_fsh_file(logos_filepath, logo_right_source_filepath, fsh_image_sizes['logo_right'], fsh_files_offsets["logo_right"])
        replace_asset_in_fsh_file(logos_filepath, logo_right_source_filepath, index = 3)

    # Create front kit .big file (either copy .big file or create it from images)
    if match_data[team]['kit_front'].lower().endswith(".big"):
      # Copy BIG file into game directory
      copy_file(kit_front_source_filepath, kit_front_big_filepath)

    else:
      # Create .fsh file from image and import it into a .big file
      copy_file(kit_front_fsh_template_filepath, kit_front_fsh_filepath)
      copy_file(kit_front_big_template_filepath, kit_front_big_filepath)
      add_image_to_fsh_file(kit_front_fsh_filepath, kit_front_source_filepath, fsh_image_sizes['front_kit'], fsh_files_offsets["front_kit"])
      add_file_to_big_archive(kit_front_big_filepath, kit_front_fsh_filepath)
      # Remove the temporary FSH file now that it has been inserted into the BIG archive
      try:
        os.remove(kit_front_fsh_filepath)
      except OSError as e:
        log.warning(f"could not remove temp file {kit_front_fsh_filepath}: {e}")

    # Create back kit .fsh file (either copy .fsh file or create it from images)
    if match_data[team]['kit_back'].lower().endswith(".fsh"):
      # Copy FSH file into game directory; shirt names are lettered onto its
      # decoded entries and written back over the named shirts only, the
      # others keep the file's own pixels
      copy_file(kit_back_source_filepath, kit_back_fsh_filepath)
      _add_back_23(kit_back_fsh_filepath, kit_back_source_filepath)
      if match_data[team].get('shirt_names'):
        kit_back_pattern = kit_files.back_pattern(kit_back_source_filepath)
        printer, names = shirt_name_printer(match_data[team], kit_back_pattern) if kit_back_pattern else (None, [])
        for index_file, name in enumerate(names[:SQUAD_SLOTS]):
          if printer is None or not name:
            continue
          try:
            image = printer.render(index_file, name)
          except Exception as e:
            log.warning(f"shirt name {name!r} not printed: {e}")
            continue
          if image:
            replace_asset_in_fsh_file(kit_back_fsh_filepath, image, index = index_file)

    else:
      # Create .fsh file from images (a strip is unpacked to one file per shirt)
        copy_file(kit_back_fsh_template_filepath, kit_back_fsh_filepath)

        kit_back_pattern = kit_files.back_pattern(kit_back_source_filepath)
        printer, names = shirt_name_printer(match_data[team], kit_back_pattern)
        for index_file, kit_back_image in enumerate(kit_files.back_paths(kit_back_source_filepath)):
            image = kit_back_image
            if printer is not None and index_file < len(names) and names[index_file]:
                try:
                    image = printer.render(index_file, names[index_file]) or kit_back_image
                except Exception as e:
                    log.warning(f"shirt name {names[index_file]!r} not printed: {e}")
            replace_asset_in_fsh_file(kit_back_fsh_filepath, image, index = index_file)

  # Create custom boots for players
  template_boots_filepath = os.path.join(config.templates_directory, template_filenames['boots'])
  boots_fsh_filepath = os.path.join(config.game_launcher_directory, game_filenames['boots'])
  if copy_file(template_boots_filepath, boots_fsh_filepath):

      for team in ['team_A', 'team_B']:
              team_offset = 0 if team == 'team_A' else SQUAD_SLOTS
              for player_index, player in enumerate(match_data[team]['players']):
                  if has_custom_boots(player):
                      custom_boot_filepath = os.path.join(config.mod_data_directory, str(player["boot_style"]))
                      replace_asset_in_fsh_file(boots_fsh_filepath, custom_boot_filepath, index = 10 + player_index + team_offset) # hardcoded offset value (10), to be replaced by variable in game_specific_variables.py


  # Create custom skins for players (custom skin textures, overlays and/or gloves)
  template_skins_filepath = os.path.join(config.templates_directory, template_filenames['skins'])
  skins_fsh_filepath = os.path.join(config.game_launcher_directory, game_filenames['skins'])
  if copy_file(template_skins_filepath, skins_fsh_filepath):

      for team in ['team_A', 'team_B']:
              team_offset = 0 if team == 'team_A' else SQUAD_SLOTS
              for player_index, player in enumerate(match_data[team]['players']):
                  dest_index = 8 + player_index + team_offset # hardcoded offset value (8), to be replaced by variable in game_specific_variables.py
                  # Textures to superpose, from bottom to top: the skin_overlay list (first item
                  # at the bottom), then custom gloves on top. Missing files are already dropped.
                  custom_skin_filepath, overlay_paths = resolve_player_skin_layers(player, config.mod_data_directory, skin_texture_id)

                  if overlay_paths:
                      # Determine the base skin image to superpose the overlays on
                      base_image = None
                      if custom_skin_filepath:
                          base_image = Image.open(custom_skin_filepath)
                      elif player["skin"] in skin_texture_id:
                          # Stock skin tone: extract it from the skins template FSH file.
                          # A custom glove overlay replaces the stock glove, so use the no-glove stock tone as the base.
                          stock_index = skin_texture_id[player["skin"]] + (1 if wears_stock_gloves(player) else 0) - 1
                          base_image = extract_asset_from_fsh_file(template_skins_filepath, stock_index)
                      else:
                          log.warning(f"Invalid skin for player {player['name']} ({player['skin']}), cannot apply overlays")

                      if base_image is not None:
                          # Composited in memory: no temporary PNG to encode, write and read back
                          skin_image = composite_baselayers_on_image(base_image, overlay_paths)
                          replace_asset_in_fsh_file(skins_fsh_filepath, skin_image, index = dest_index)

                  elif custom_skin_filepath:
                      replace_asset_in_fsh_file(skins_fsh_filepath, custom_skin_filepath, index = dest_index)

  else:
      log.error(f"Error while copying skins template file")


    

    # Create custom boots for players (if any)
    #TO DO

# This function edits the teams names by editing the game strings files (.english and .french)
# The new strings (with their ID) are added at the end of a template file (from which the strings we want to write have been previously removed)
def slot_team_names(game_data):
  """The names written for the two match teams. The game finds a team by
  its name on some screens (the pause menu's player statistics): a name
  shared with a stock team of a lower id, or with the other side, gets a
  trailing space, so it only matches its own slot (drawn the same)."""
  names = {}
  for team in ['team_B', 'team_A']:          # the away slot (56) comes first
    name = str(game_data[team]['name'])
    slot = teams_id[team]
    taken = {n.casefold() for i, n in stock_team_names_before_slots.items() if i < slot}
    taken |= {n.casefold() for n in names.values()}
    while name.casefold() in taken:
      name += " "
    names[team] = name
  return names


def game_text_language():
  """The language the game's texts are written in: the program's own when
  Settings > Translate Game Texts is on, else "en" (the game's own tables)."""
  from shared.user_prefs import user_prefs
  code = os.environ.get("R08_LANGUAGE") or user_prefs.language or "en"
  return code if user_prefs.translate_game and code in i18n.LANGUAGES else "en"


def edit_teams_name(game_data):
  """The game's two text tables (.english and .french, the game reads the one
  of its install language) next to the exe: the game's own, or both in the
  program's language (backend/game_strings.py), with this match's team names
  and custom stadium name over their slots'."""
  names = slot_team_names(game_data)
  stock = {key: game_strings.read(os.path.join(config.templates_directory, template_filenames[key]))
           for key in ('game_strings_english', 'game_strings_french')}
  code = game_text_language()
  table = game_strings.translated(stock['game_strings_english'], stock['game_strings_french'],
                                  code, i18n.game_entries(code))
  if table is not None:
    log.info(f"Game texts: {i18n.LANGUAGES.get(code, code)}")

  for key in ('game_strings_english', 'game_strings_french'):
    game_strings_filepath = os.path.join(config.game_launcher_directory, game_filenames[key])
    texts = dict(table if table is not None else stock[key])
    if not texts:
      log.error(f"Error while editing teams names: no {template_filenames[key]} template")
      continue
    for team in ['team_A', 'team_B']:
      texts[int.from_bytes(teams_string_id[team], 'little')] = names[team]
    # a custom stadium's name over its slot's
    stadium = game_data.get('stadium_name')
    if stadium:
      texts[int(stadium['string_id'])] = stadium['name']
    try:
      game_strings.write(game_strings_filepath, texts)
    except OSError as e:
      log.error(f"Error while editing teams names in {game_strings_filepath}: {e}")

# The custom stadium files put next to the exe by the last match (removed at
# the next one: the loose files would otherwise replace the stock stadium for
# good). Files the user dropped there by hand are never touched.
STADIUM_MANIFEST = "r08mod_stadium_files.txt"
OWN_SCENE = ".r08mod_own"        # a scene pack dropped there by hand, kept as it was during a match


def stadium_game_filename(game_path):
  """The loose file name next to the exe that replaces `game_path` in
  data.gob ("stadiums/auckland.day.big" or "stadiums/auckland.day" -> the
  md5 of the path without its extension + the extension; .big by default)."""
  base, ext = os.path.splitext(game_path)
  if ext.lower() not in (".big", ".fsh", ".o", ".xml", ".csv"):
    base, ext = game_path, ".big"
  return hashlib.md5(base.lower().encode()).hexdigest() + ext.lower()


def _dress_stadium_screen(big_path, screen, match_data):
  """The custom stadium's giant screen (texture screen["tag"] of the scene
  pack copied to `big_path`) showing this match's teams (backend/stadium_screen.py)."""
  def asset(rel):
    return stadium_screen.load_image(os.path.join(config.mod_data_directory, rel)) if rel else None

  teams = [{"name": match_data[t].get("name", ""),
            "logo": asset(match_data[t].get("logo_frontend") or match_data[t].get("logo"))}
           for t in ("team_A", "team_B")]
  try:
    if stadium_screen.dress_scene(big_path, screen["tag"], teams[0], teams[1],
                                  asset(screen.get("centre_logo"))):
      log.info(f"Stadium screen: {teams[0]['name']} v {teams[1]['name']}")
  except (OSError, ValueError, KeyError, struct.error) as e:
    log.warning(f"Stadium screen not dressed: {e}")


def _manifest_names(game_dir):
  try:
    with open(os.path.join(game_dir, STADIUM_MANIFEST), encoding="utf-8") as fh:
      return [line.strip() for line in fh if line.strip()]
  except OSError:
    return []


def _record(game_dir, name):
  """Name a file in the manifest before it is put in game_dir: it goes at the
  next match even when this one's preparation is cut short."""
  if name not in _manifest_names(game_dir):
    with open(os.path.join(game_dir, STADIUM_MANIFEST), "a", encoding="utf-8") as fh:
      fh.write(name + "\n")


def _restore_scenes(game_dir):
  """The stadium slots' loose scene packs as they were before the mod: the
  ones dropped there by hand back, and those still wearing an earlier match's
  crowd gone (left by a match cut short; the crowd can't be changed in them,
  and their many flags could crash the game)."""
  for slot in STADIUM_SLOTS.values():
    for scene in slot["scenes"].values():
      name = stadium_game_filename(scene)
      path = os.path.join(game_dir, name)
      try:
        if os.path.isfile(path + OWN_SCENE):
          os.replace(path + OWN_SCENE, path)
        if os.path.isfile(path) and crowd.dressed(path):
          os.remove(path)
          log.info(f"Removed {name} ({scene}), left by an earlier match")
      except (OSError, ValueError, struct.error) as e:
        log.warning(f"cannot restore the scene {scene}: {e}")


def deploy_stadium_files(match_data):
  """Remove the last match's custom stadium files, then put this match's
  (match_data["stadium_files"]: game path -> file in mod data) over the
  stadium slot's."""
  game_dir = config.game_launcher_directory
  manifest = os.path.join(game_dir, STADIUM_MANIFEST)
  kept = []                                     # still in use: for the next match
  for name in _manifest_names(game_dir):
    if os.path.basename(name) == name:          # a bare file name, never a path
      try:
        os.remove(os.path.join(game_dir, name))
      except FileNotFoundError:
        pass
      except OSError as e:
        log.warning(f"cannot remove the last custom stadium file {name}: {e}")
        kept.append(name)
  try:
    if kept:
      with open(manifest, "w", encoding="utf-8") as fh:
        fh.write("\n".join(kept) + "\n")
    elif os.path.exists(manifest):
      os.remove(manifest)
  except OSError as e:
    log.warning(f"cannot update {manifest}: {e}")
  _restore_scenes(game_dir)
  try:                                          # another match's 3D crowd: its seats fit no other ground
    os.remove(os.path.join(game_dir, crowd_3d.FILE))
  except FileNotFoundError:
    pass
  except OSError as e:
    log.warning(f"cannot remove the last match's 3D crowd: {e}")
  deployed = []
  for game_path, source in (match_data.get("stadium_files") or {}).items():
    name = stadium_game_filename(game_path)
    _record(game_dir, name)
    if copy_file(os.path.join(config.mod_data_directory, source), os.path.join(game_dir, name)):
      deployed.append(name)
      log.info(f"Custom stadium: {source} -> {game_path} ({name})")
      screen = match_data.get("stadium_screen") or {}
      if screen.get("scene") == game_path:
        _dress_stadium_screen(os.path.join(game_dir, name), screen, match_data)
      stripes = match_data.get("stadium_stripes") or {}
      if stripes.get("scene") == game_path:
        try:
          if pitch_stripes.apply(os.path.join(game_dir, name), stripes.get("values")):
            log.info(f"Pitch stripes: {stripes['values']}")
        except (OSError, ValueError, struct.error) as e:
          log.warning(f"Pitch stripes not applied: {e}")
  deployed += _deploy_stripes(match_data, game_dir, deployed)
  deployed += _deploy_own_pitch(match_data.get("own_pitch"), game_dir)
  deployed += _deploy_lines(match_data.get("pitch_lines"), game_dir, deployed)
  deployed += _deploy_crowd(match_data.get("crowd"), match_data, game_dir, deployed)
  deployed += _deploy_team_colours(match_data, game_dir, deployed)
  deployed += _deploy_ad_motion(match_data.get("ad_motion"), game_dir, deployed)
  deployed += _deploy_event_banner(match_data.get("event_banner"), game_dir, deployed)
  for name in deployed:
    _record(game_dir, name)


def _loose_copy(game_path, game_dir):
  """The loose file replacing `game_path` in game_dir: the one already there
  (a custom stadium's), else the game's own extracted from data.gob. Returns
  (file name, path), None when the game's can't be read."""
  name = stadium_game_filename(game_path)
  target = os.path.join(game_dir, name)
  if os.path.isfile(target):
    # once: the next steps of this match find it already changed
    if (game_path.startswith("stadiums/") and name not in _manifest_names(game_dir)
        and not os.path.exists(target + OWN_SCENE)):
      copy_file(target, target + OWN_SCENE)
    return name, target, False
  import tempfile
  with tempfile.TemporaryDirectory() as tmp:
    got = extract_files_from_big_archive(config.R08_data_gob_filepath, [name], tmp)
    if not got or not got.get(name) or not os.path.isfile(os.path.join(tmp, name)):
      return None
    _record(game_dir, name)
    if not copy_file(os.path.join(tmp, name), target):
      return None
  return name, target, True


def _deploy_own_pitch(own, game_dir):
  """A match on one of the mod's own pitches (backend pitches): its pack over
  the game's pitch pack path, the scene's Config2.bin pointing at it and the
  stadium's dirt probability at the lowest. Returns the file names put in
  the game dir (for the manifest)."""
  if not own:
    return []
  put = []
  try:
    name = stadium_game_filename("stadiums/pitches/" + own["name"].lower())
    _record(game_dir, name)
    if not copy_file(os.path.join(config.mod_data_directory, own["pack"]), os.path.join(game_dir, name)):
      return []
    put.append(name)
    scene = _loose_copy(own["scene"], game_dir)
    if scene is None or not pitches.set_line(scene[1], own["name"]):
      log.warning(f"Own pitch {own['name']}: the scene {own['scene']} can't be pointed at it")
      return put
    if scene[2]:
      put.append(scene[0])
    info = _loose_copy("xml/config/stadiuminfo.xml", game_dir)
    if info is not None:
      with open(info[1], "rb") as fh:
        xml = pitches.set_dirt(fh.read(), own["stadium"], own["environment"])
      if xml is not None:
        with open(info[1], "wb") as fh:
          fh.write(xml)
      if info[2]:
        put.append(info[0])
    log.info(f"Own pitch: {own['name']} on {own['scene']}")
  except (OSError, ValueError, struct.error) as e:
    log.warning(f"Own pitch {own['name']} not applied: {e}")
  return put


def _deploy_lines(spec, game_dir, deployed):
  """The stadium's line style (backend pitch_lines) in the match's scene
  pack: {"scene": game path, "style"}. Returns the file names it put in the
  game dir that aren't in `deployed` yet."""
  if not spec or not pitch_lines.clean(spec.get("style")):
    return []
  try:
    scene = _loose_copy(spec["scene"], game_dir)
    if scene is None:
      log.warning(f"Pitch lines: the scene {spec['scene']} can't be read")
      return []
    if pitch_lines.apply(scene[1], spec["style"]):
      log.info(f"Pitch lines: {spec['style']} on {spec['scene']}")
    return [scene[0]] if scene[2] and scene[0] not in deployed else []
  except (OSError, ValueError, struct.error) as e:
    log.warning(f"Pitch lines {spec.get('style')} not applied: {e}")
    return []


def _deploy_stripes(match_data, game_dir, deployed):
  """The grass stripes picked for a stadium of the game (a custom one gets
  its own with its files): the new file names it put in the game dir."""
  spec = match_data.get("stadium_stripes") or {}
  if not spec or spec.get("scene") in (match_data.get("stadium_files") or {}):
    return []
  try:
    scene = _loose_copy(spec["scene"], game_dir)
    if scene is None:
      return []
    pitch_stripes.apply(scene[1], spec.get("values"))
    return [scene[0]] if scene[2] and scene[0] not in deployed else []
  except (OSError, ValueError, KeyError, struct.error) as e:
    log.warning(f"Pitch stripes not applied: {e}")
    return []


def _add_back_23(fsh_path, source):
  """The 23rd back of a kit shipped as a .fsh of 22, added to its copy in the
  game folder."""
  try:
    with open(fsh_path, "rb") as fh:
      data = fh.read()
    entries = fsh_entries(data)
    if len(entries) != MIN_SQUAD:
      return
    image = kit_files.back_file(source, SQUAD_SLOTS)
    with open(fsh_path, "wb") as fh:
      fh.write(build_fsh(data[12:16], entries + entries[-1:]))
    replace_asset_in_fsh_file(fsh_path, image, index = MIN_SQUAD)
  except (OSError, ValueError, struct.error) as e:
    log.warning(f"No 23rd shirt added to {fsh_path}: {e}")


def _deploy_event_banner(spec, game_dir, deployed):
  """The match's own banner in place of the World Cup 2007 one in its scene
  pack: {"scene": game path, "image", "ribbon", "cloth": pictures or None}. Returns the file names it put in the
  game dir that aren't in `deployed` yet."""
  if not spec:
    return []
  try:
    from backend import stadium_scene
    scene = _loose_copy(spec["scene"], game_dir)
    if scene is None:
      return []
    pics = []
    for key in ("image", "ribbon", "cloth"):
      if spec.get(key):
        with Image.open(spec[key]) as im:
          pics.append(im.convert("RGBA"))
      else:
        pics.append(None)
    stadium_scene.set_event_banner(scene[1], *pics)
    return [scene[0]] if scene[2] and scene[0] not in deployed else []
  except (OSError, ValueError, KeyError, struct.error) as e:
    log.warning(f"Event banner not applied: {e}")
    return []


def _write_pitch_logo_sheet(path, image):
  """The side logos' picture of the pitch logos file, at the size of `image`."""
  with open(path, "rb") as fh:
    data = fh.read()
  entries = fsh_entries(data)
  tag, block = entries[1]
  with Image.open(image) as im:
    entries[1] = (tag, stadium_dressing._block(block, im.convert("RGBA")))
  with open(path, "wb") as fh:
    fh.write(build_fsh(data[12:16], entries))


def _deploy_ad_motion(spec, game_dir, deployed):
  """The match's ad boards still or scrolling (backend ad_scroll) in its
  scene pack: {"scene": game path, "mode"}. Returns the file names it put in
  the game dir that aren't in `deployed` yet."""
  if not spec:
    return []
  try:
    scene = _loose_copy(spec["scene"], game_dir)
    if scene is None:
      log.warning(f"Ad boards: the scene {spec['scene']} can't be read")
      return []
    if ad_scroll.apply(scene[1], spec["mode"]):
      log.info(f"Ad boards: {spec['mode']} on {spec['scene']}")
    return [scene[0]] if scene[2] and scene[0] not in deployed else []
  except (OSError, ValueError, KeyError, StopIteration, struct.error) as e:
    log.warning(f"Ad boards {spec.get('mode')} not applied: {e}")
    return []


def _team_colours(match_data, team):
  """[(r, g, b) main, second] of a side: the team's own (app/team_colours.py),
  else its kit's; [] when neither is known."""
  data = match_data.get(team) or {}
  if data.get("colours"):
    return [tuple(c) for c in data["colours"]]
  kit = data.get("kit_front")
  return crowd.kit_colours(os.path.join(config.mod_data_directory, kit)) if kit else []


def _deploy_team_colours(match_data, game_dir, deployed):
  """The two teams' colours on the minimap and the scoreboard: a loose
  teaminfo.xml (backend team_colours). Returns the file names it put in the
  game dir that aren't in `deployed` yet."""
  home, away = _team_colours(match_data, "team_A"), _team_colours(match_data, "team_B")
  if not home or not away:
    return []
  try:
    info = _loose_copy(team_colours.TEAM_INFO, game_dir)
    if info is None:
      log.warning("Team colours: the game's teaminfo.xml can't be read")
      return []
    pair = team_colours.told_apart(home, away)
    with open(info[1], "rb") as fh:
      xml = team_colours.set_team_info(fh.read(), dict(zip((int(teams_id[t]) for t in ("team_A", "team_B")), pair)))
    with open(info[1], "wb") as fh:
      fh.write(xml)
    log.info(f"Team colours: {pair[0]} / {pair[1]}")
    return [info[0]] if info[2] and info[0] not in deployed else []
  except (OSError, ValueError, KeyError) as e:
    log.warning(f"Team colours not applied: {e}")
    return []


def _deploy_crowd(spec, match_data, game_dir, deployed):
  """This match's crowd (backend crowd): the mod's supporters in the scene
  pack's stands, unless the game's own are kept ("stock"), in 3D too
  (crowd_3d.FILE, "near"), the crowd sound files quietened. Returns the
  file names it put in the game dir that aren't in `deployed` yet."""
  if not spec:
    return []
  put = []

  def created(loose):
    if loose[2] and loose[0] not in deployed and loose[0] not in put:
      put.append(loose[0])

  try:
    if not spec.get("stock"):
      colours = {}
      if spec.get("colours"):
        colours = {side: [tuple(c) for c in (match_data.get(team) or {}).get("crowd_colours") or []]
                   or _team_colours(match_data, team) for side, team in (("home", "team_A"), ("away", "team_B"))}
      scene = _loose_copy(spec["scene"], game_dir)
      if scene is None:
        log.warning(f"Crowd: the scene {spec['scene']} can't be read")
      else:
        created(scene)
        if spec.get("near"):
          _record(game_dir, crowd_3d.FILE)
        if crowd.apply(scene[1], spec.get("size", "full"), colours.get("home"), colours.get("away"),
                       spec.get("fill"), spec.get("shares"), bool(spec.get("winter")),
                       os.path.join(game_dir, crowd_3d.FILE) if spec.get("near") else None):
          if spec.get("near"):
            put.append(crowd_3d.FILE)
          log.info(f"Crowd: {spec.get('fill') or spec.get('size')} stands, colours {colours or 'own'} on {spec['scene']}")
    if spec.get("mood") == "quiet":
      for game_path, quieten in ((crowd.SOUND_EVENTS, crowd.quiet_events),
                                 (crowd.SOUND_CONSTANTS, crowd.quiet_constants)):
        loose = _loose_copy(game_path, game_dir)
        if loose is None:
          log.warning(f"Crowd: {game_path} can't be read")
          continue
        created(loose)
        with open(loose[1], "rb") as fh:
          xml = quieten(fh.read())
        with open(loose[1], "wb") as fh:
          fh.write(xml)
      log.info("Crowd: quiet")
  except (OSError, ValueError, KeyError, struct.error) as e:
    log.warning(f"Crowd not applied: {e}")
  return put


# This function copies all the "static files" necessary for the mod
def copy_static_files():

    excluded_files = config.exclude_static_files

    # Check if source directory exists
    if not os.path.exists(config.static_files_directory):
        log.warning(f"Source directory '{config.static_files_directory}' does not exist.")
        return
    
    # Ensure destination directory exists
    if not os.path.exists(config.game_launcher_directory):
        log.warning(f"Destination directory '{config.game_launcher_directory}' does not exist.")
        return

    # Loop through all files in the statics file directory
    for root, dirs, files in os.walk(config.static_files_directory):

        # Determine the relative path to preserve subfolders structure
        relative_path = os.path.relpath(root, config.static_files_directory)
        
        # Determine the absolute destination directory
        dest_subdir = os.path.join(config.game_launcher_directory, relative_path)
        
        # Ensure destination directory exists
        if not os.path.exists(dest_subdir):
            os.makedirs(dest_subdir)
        
        # Copy each file
        for file_name in files:
            if file_name not in excluded_files:
                log.debug(file_name)

                src_file = os.path.join(root, file_name)

                if file_name in ["eaenpc.vp6", "inenpc.vp6"]:
                    file_name = os.path.join("Data", file_name)

                dest_file = os.path.join(dest_subdir, file_name)
                
                # Copy file and overwrite if it already exists
                copy_file(src_file, dest_file)

            else:
                log.debug(f"Skipped excluded file {file_name}")

    log.info("Static files copied successfully")

# Names of the game files the mod writes for a match (graphics, kits, roster,
# mission, game strings, and the custom-face slots).
def generated_game_filenames():
    names = set()
    for value in game_filenames.values():
        if isinstance(value, dict):
            names.update(value.values())
        else:
            names.add(value)
    for faces in face_id_for_custom_faces.values():
        names.update(face['filename'] for face in faces)
    for files in trophy_files.values():          # a competition's own trophy
        names.update(files.values())
    from backend import pitch_logos
    names.add(pitch_logos.FILENAME)              # a stadium's own logo layout
    return names

# Removes what a previous match left in the game folder, so nothing stale
# (custom faces, kits, logos...) leaks into the next one. Only the files named
# by generated_game_filenames() are touched, never the game's own data, and the
# game falls back to its archive (data.gob) for the ones it ships. Must run
# before copy_static_files, which re-deploys the static files that share a name.
def clean_generated_files(directory=None):
    directory = directory or config.game_launcher_directory
    removed = 0
    for name in generated_game_filenames():
        path = os.path.join(directory, name)
        try:
            if os.path.isfile(path):
                os.remove(path)
                removed += 1
        except OSError as e:
            log.error(f"Could not remove {name}: {e}")
    log.info(f"Removed {removed} files left by the previous match")
    return removed

# Warning not implemented
# This function remves all the non-original R08 files
def clean_non_original_files():
    for file in os.listdir(config.game_launcher_directory):
        if file not in config.original_game_files:
            file_path = os.path.join(config.game_launcher_directory, file)
            try:
                if os.path.isfile(file_path):
                    os.remove(file_path)
                    log.debug(f"Removed non-original file: {file}")
            except Exception as e:
                log.error(f"Error while removing file {file}: {e}")

# # This function determines the players ID (depending on their position in the team and wether they are a star player or not)
# # DEPRECATED
# def determine_players_roster_id(star_players):
#   roster_ids = {'team_A': None, 'team_B': None}

#   id_normal_players = players_roster_id['normal_players']
#   id_star_players = players_roster_id['star_players']

#   for team in ['team_A', 'team_B']:
#     roster_ids[team] = [id_star_player if star_player else id_normal_player for id_star_player, id_normal_player, star_player in zip(id_star_players[team], id_normal_players[team], star_players[team])]

#   return roster_ids

# This function configures the players and team data in the roster file
def edit_roster_file(match_data):
  
  # Copy roster file from template
  roster_filepath = os.path.join(config.game_launcher_directory, game_filenames['roster'])
  copy_file(os.path.join(config.templates_directory, template_filenames['roster']), roster_filepath)

  for team in ['team_A', 'team_B']:
    nb_players = len(match_data[team]['players'])
    if not MIN_SQUAD <= nb_players <= SQUAD_SLOTS:
        log.warning(f"Invalid number of players for {team}: {nb_players} (expected {MIN_SQUAD} or {SQUAD_SLOTS}). Skipping roster modification.")
        return

  # Determine the ID to use for each player (depending on their position and if they are a star player or not)
  players_id = players_roster_id
  
  # Inserts the players ID into match_data
  for team, ids in players_id.items():
    for player, player_id in zip(match_data[team]['players'], ids):
      player['roster_id'] = player_id

  write_team_data_to_roster(roster_filepath, match_data)
  write_players_data_to_roster(roster_filepath, match_data)

# This function writes the team info in the roster (composition, roles and set plays)
def write_team_data_to_roster(roster_filepath, match_data):
    
    def pack_players_id(players_id):
        packed = bytearray()
        
        for player_id in players_id:
            packed.append(player_id & 0x00FF)
            packed.append((player_id >> 8) & 0x00FF)

        return packed

    try:
        with open(roster_filepath, 'r+b') as file:

          for team in ['team_A', 'team_B']:

            # Getting players id
            players_id = [p['roster_id'] for p in match_data[team]['players']]
        
            # Getting roles players ID
            ordered_roles_as_position_in_team = [match_data[team]['roles'][i] for i in team_roles]
            ordered_roles_as_player_ID = []
            
            for index_role in range(len(ordered_roles_as_position_in_team)):
                position = ordered_roles_as_position_in_team[index_role]
                if position not in range(1, 16):
                    log.warning(f"Position for role #{index_role} ({team_roles[index_role]}) is invalid: {position}. Must be between 1 and 15. Using player 10 by default")
                
                ordered_roles_as_player_ID.append(players_id[position-1])
        
            # Getting set plays IDs
            try:
              set_plays = [set_plays_id[i] for i in match_data[team]['set_plays']]
            except:
              set_plays = []
              log.warning(f"Set plays for {team} contains invalid data: {match_data[team]['set_plays']}. Authorized values are: {', '.join(set_plays_id.keys())}")

            
            # Write team players id
            # a squad of 22: nobody in the 23rd slot, or the game's own 23rd
            # man would sit on the bench
            players_data = pack_players_id(players_id + [0] * (SQUAD_SLOTS - len(players_id)))
            file.seek(roster_data_addresses[team])
            file.write(players_data)

            # Write team roles
            roles_data = pack_players_id(ordered_roles_as_player_ID)
            file.seek(roster_data_addresses[team] + 0x40)
            file.write(roles_data)

            # Write team set plays
            set_plays_data = bytearray(set_plays)
            file.seek(roster_data_addresses[team] + 0x5C)
            file.write(set_plays_data)

            # Team performance floors (app.difficulty legend/immortal CPU side):
            # never lower the stock value.
            floor = match_data[team].get('performance_floor')
            if floor:
                file.seek(roster_data_addresses[team] + team_performance_offset)
                current = bytearray(file.read(len(team_performance_keys)))
                for i, key in enumerate(team_performance_keys):
                    current[i] = max(current[i], min(99, int(floor.get(key, 0))))
                file.seek(roster_data_addresses[team] + team_performance_offset)
                file.write(current)
            
    except Exception as e:
        log.error(f"Error while writing team data to roster: {e}")
    
# This function writes the players
def write_players_data_to_roster(roster_filepath, match_data):

    # This function return a dict with all the players IDs and their position in the roster file
    def find_roster_positions(file):
        """Find and return player positions in the roster file."""
        roster_positions = {}
        file.seek(0x04)

        while file.tell() < min(0x2E7D0 - 0x64, os.fstat(file.fileno()).st_size - 0x64):
            # Read Player ID
            current_id = file.read(2)
            player_id = (current_id[1] << 8) + current_id[0]
            current_id_pos = file.tell() - 2
            roster_positions[player_id] = current_id_pos

            # Skip player data and go to next player
            file.seek(file.tell() + 0x62)

        return roster_positions


    def get_player_index_from_roster_id(roster_id):
        """Get player position (0-45) in concatenated team_A + team_B given roster ID"""
        try:
            # Check team_A (positions 0-22)
            return players_roster_id['team_A'].index(roster_id)
        except ValueError:
            # Check team_B (positions 23-45)
            return SQUAD_SLOTS + players_roster_id['team_B'].index(roster_id)

    # This function writes a player data at a given address in a roster file
    def write_player_data(file, position, player):
        """Write player data at the given position in the roster file."""
        file.seek(position + 2)  # Skip Player ID

        log.debug(f"Writing data for player: {player['roster_id']}")
        player_index =  get_player_index_from_roster_id(player["roster_id"])

        # Write Commentary
        commentary = player["commentary"].to_bytes(2, byteorder="little")
        file.write(commentary)

        # Write Player Name
        # plain ASCII only (the game's font): an accent left in a user's own
        # edit is dropped here, never drawn as garbage
        player_name = game_name(player["name"]).encode("ascii", "ignore")[:14]
        file.write(player_name.ljust(14, b"\x00"))

        # Skip empty space
        file.seek(file.tell() + 2)

        # Write Player Position
        pos1 = positions_id.get(player["pos1"], 0)
        pos2 = positions_id.get(player["pos2"], 0)
        pos3 = positions_id.get(player["pos3"], 0)
        
        pos1 = pos1 & 0x0F
        pos2 = (pos2 << 4) & 0xF0
        positions = bytes([pos1 + pos2, pos3])
        file.write(positions)

        # Write Weight
        weight = int(player["weight"] / 0.453 - 100) # Conversion from kg to lbs, with offset of 100 (ingame offset)
        file.write(bytes([weight % 256]))

        # Skip empty space
        file.seek(file.tell() + 1)

        # Write Nationality
        file.write(b"\x40\x00\x00")

        # Skip empty space
        file.seek(file.tell() + 1)

        # Write Height
        height = int(player["height"] / 2.54 - 59.21259842519685) # Conversion from cm to inches, with offset of ~60 (ingame offset)
        file.write(bytes([height]))

        # Write Birthdate
        birth_year = 107 - player['age']
        birth_month = 1
        birth_day_and_foot = 1 + foot_id.get(player['best_foot'], 0)
        birthdate = bytes([birth_year, birth_month, birth_day_and_foot])
        file.write(birthdate)

        # Write Special Ability
        file.write(bytes([player["special_ability"]]))

        # Write Stats Part 1
        stats_part1 = [
            player["attack"], player["defense"], player["speed"], player["acceleration"],
            player["agility"], player["handling"], player["passing"], player["kicking"],
            player["kicking_power"], player["goal_kicking"], player["tackling"],
            player["strength"], player["rucking"], player["scrummaging"], player["hooking"],
            player["line_out"], player["discipline"], player["aggression"]
        ]
        file.write(bytes(stats_part1))

        # Skip empty space
        file.seek(file.tell() + 3)

        # Write Stats Part 2
        stats_part2 = [
            player["stamina"], player["consistency"], player["temperament"], player["creativity"],
            player["bravery"], player["fitness"], player["crashball"], player["gap_defense"]
        ]
        file.write(bytes(stats_part2))

        # Skip empty space
        file.seek(file.tell() + 16)

        # Write player star attribute value
        file.write(bytes([player.get("star_attribute", 0)]))
        # file.write(b"\x03")

        # Write hidden star marker flag (1 = no star above the player's head, read by rugby08patches.dll)
        file.write(bytes([1 if player.get("hide_star") else 0]))

        # Write player goal kicking style value
        goal_kicking_style_value = goal_kicking_style_values.get(player.get("goal_kicking_style"), 0)
        log.debug(f"Player {player['name']} ({player['roster_id']}) goal kicking style: {player.get('goal_kicking_style', 'default')} (value: {goal_kicking_style_value})")
        file.write(bytes([goal_kicking_style_value]))

        # Write the star commentary voice (+0x51, 0 = none, 2..26 = whose star
        # lines; read by rugby08patches.dll instead of the star class)
        voice = player.get("star_voice", 0) or 0
        file.write(bytes([voice if 2 <= voice <= 26 else 0]))

        # Write player boot style value (new location, to allow more values using exe patch)
        if has_custom_boots(player):
            boot_style_value = 10 + player_index + 1 # hardcoded value (10), to be replaced by variable in game_specific_variables.py
        else:
            boot_style_value = stock_boot_style(player)
        log.debug(f"Player {player['name']} ({player['roster_id']}) boot style: {player['boot_style']} (value: {boot_style_value})")
        file.write(bytes([boot_style_value]))

        # Skip empty space
        file.seek(file.tell() + 1)

        # Write Special Skills
        special_skills_1 = player["ss_command"] + player["ss_passer"] * 2 + player["ss_play_maker"] * 4 + player["ss_scoring"] * 8 + player["ss_goal_kicker"] * 16 + player["ss_tactical_kicking"] * 32 + player["ss_crashball"] * 64 + player["ss_tackle_breaker"] * 128
        special_skills_2 = player["ss_tackling"] + player["ss_ball_winner"] * 2 + player["ss_defensive_organisation"] * 4 + player["ss_scrummager"] * 8 + player["ss_jumper"] * 16
            
        file.write(bytes([special_skills_1, special_skills_2]))

        # Write skin texture (new location, to allow more values using exe patch)
        # TO DO: add support for default skin tones (light, dark, etc) and image files to be added in FSH. Also add support for baselayers.
        log.debug(f"Player {player['name']} ({player['roster_id']}) skin: {player['skin']}")
        custom_skin_filepath, overlay_paths = resolve_player_skin_layers(player, config.mod_data_directory, skin_texture_id)
        has_valid_base = player["skin"] in skin_texture_id.keys() or custom_skin_filepath is not None
        # If player has overlays (baselayers/gloves) on top of a valid skin, a composited custom texture was written to the skins FSH file, so use the custom slot
        if overlay_paths and has_valid_base:
            skin_texture_value = 8 + player_index + 1  # hardcoded offset value (8), to be replaced by variable in game_specific_variables.py
        # If player skin is a stock texture (original skin tone + glove), use the original texture (first 8 textures of the skins FSH file)
        elif player["skin"] in skin_texture_id.keys():
            skin_texture_value = skin_texture_id.get(player["skin"]) + (1 if wears_stock_gloves(player) else 0)
        # If player skin is a custom texture, use the corresponding texture in the skins FSH file (textures 9-54 of the skins FSH file)
        elif custom_skin_filepath:
            skin_texture_value = 8 + player_index + 1  # hardcoded offset value (8), to be replaced by variable in game_specific_variables.py
        # Otherwise fallback to stock skin tone byte (0 here bypasses the skin patch and uses the stock one)
        else:
            skin_texture_value = 0 # warning: hardcoded value, to be replaced by default value in game_specific_variables.py
            log.warning(f"Invalid skin texture for player {player['name']} ({player['roster_id']}): {player['skin']}. Using default skin texture.")
            
        file.write(bytes([skin_texture_value]))

        # Skip empty space
        file.seek(file.tell() + 1)

        # Write Boot style and headgear
        # DEPECATED: the boot style is now written somehere else to allow more values (using exe patch). This is kept as a backup but it is not used anymore.
        boot_style = 4 * 16 + (0 if has_custom_boots(player) else stock_boot_style(player))
        file.write(bytes([boot_style]))

        # Write finger tape and socks up/down
        if player['finger_tape'] in tape_id:
            finger_tape = tape_id.get(player['finger_tape'])
        else:
            log.warning(f"Invalid finger tape")
            finger_tape = tape_id.get(player_default_values["finger_tape"])
                    
        if finger_tape == 1:
            finger_tape_and_socks = 16
        elif finger_tape == 2:
            finger_tape_and_socks = 8
        elif finger_tape == 3:
            finger_tape_and_socks = 24
        else:
            finger_tape_and_socks = 0
        
        finger_tape_and_socks += player["socks_up"] * 4
        file.write(bytes([finger_tape_and_socks]))

        # Write Face ID
        player_face = player['face']
        
        if isinstance(player_face, int):
            face_id = player_face
            
        elif player_face[-4:].lower() == ".big" and not os.path.isfile(
                os.path.join(config.mod_data_directory, player_face)):
            # e.g. a removed head still named in a tournament save's squad
            log.warning(f"{player.get('name')}: head {player_face} not found, default face used")
            face_id = player_default_values['face']

        elif player_face[-4:].lower() == ".big" and head_too_heavy(
                os.path.join(config.mod_data_directory, player_face)):
            log.warning(f"{player.get('name')}: head {player_face} has a model too heavy "
                        f"for the game (hangs the match load), default face used")
            face_id = player_default_values['face']

        elif player_face[-4:].lower() == ".big":
            face_id = face_id_for_custom_faces_by_roster_id.get(player['roster_id'])['face_id']
            custom_face_filepath = os.path.join(config.mod_data_directory, player_face)
            game_face_filepath = os.path.join(config.game_launcher_directory, face_id_for_custom_faces_by_roster_id[player['roster_id']]['filename'])
            copy_texture_file(custom_face_filepath, game_face_filepath)
        
        else:
            face_id = player_default_values['face']
#            print(f"Invalid face for player {player['name']} ({player['roster_id']}): {player_face}")
            
        file.write(face_id.to_bytes(2, byteorder="little"))

        # Skip empty space
        file.seek(file.tell() + 1)

        # Wrist tape
        if player['wrist_tape'] in tape_id:
            wrist_tape = tape_id.get(player['wrist_tape'])
        else:
            log.warning(f"Invalid wrist tape")
            wrist_tape = tape_id.get(player_default_values["wrist_tape"])

        # Write skin tone. DEPRECATED: the skin is now written somehere else to allow more values (using exe patch). This is kept as a backup but it is not used anymore.
        if player["skin"] in skin_tone_id:
            skin_tone = skin_tone_id.get(player["skin"])
        else:
            skin_tone = skin_tone_id.get(player_default_values["skin"])
            log.warning(f"Invalid skin tone")
        
        wrist_tape_nibble = wrist_tape & 0x03
        skin_tone_nibble = skin_tone & 0x03
        wrist_tape_and_skin_tone_value = (wrist_tape_nibble << 5) | skin_tone_nibble
        file.write(bytes([wrist_tape_and_skin_tone_value]))

        # Write gloves and thigh Tape
        # Note: gloves are deprecated here (they are now written with the skin texture using exe patch). This is kept as a backup but it is not used anymore.
        if player['thigh_tape'] in tape_id:
            gloves_and_thigh_tape = tape_id.get(player['thigh_tape'])
        else:
            gloves_and_thigh_tape = tape_id.get(player_default_values['thigh_tape'])
            log.warning(f"Invalid thigh tape")
        gloves_and_thigh_tape += (1 if player['gloves'] else 0) * 8 # a custom glove image counts as gloves on
        file.write(bytes([gloves_and_thigh_tape]))

    try:
        with open(roster_filepath, "r+b") as file:
            roster_positions = find_roster_positions(file)
            results = {}

            for team in ['team_A', 'team_B']:
                for player in match_data[team]['players']:
                    player_id = player.get("roster_id")
                    player_name = player.get("name")

                    if player_id is None:
                        log.warning(f"Player missing 'roster_id' field ({player_name}). Skipping.")
                        continue
                    
                    missing_keys = [key for key in player_default_values if key not in player]
                    if missing_keys:
                        log.warning(f"Player {player_id} missing keys: {missing_keys}. Using default values.")
                        player = {**player_default_values, **player}

                    if player_id in roster_positions:
                        position = roster_positions[player_id]
                        write_player_data(file, position, player)
                    else:
                        log.error(f"The player id {player_id} does not exist in the roster file")
                        
                    for position in ['pos1', 'pos2', 'pos3']:
                        player_position = player[position]
                        if player_position and not positions_id.get(player_position, 0):
                            log.warning(f"Invalid position {position} for player {player_name} ({player_id}): {player_position}. Authorized values are: {', '.join(positions_id.keys())}")
        
    except Exception as e:
        log.error(f"Error while writing players data to roster: {e}")


