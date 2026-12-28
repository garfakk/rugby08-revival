"""
shared/user_prefs.py — persisted UI preferences
====================================================
config.py only ever reads config.ini (rewriting it with configparser would
destroy its extensive hand-written comments), so preferences the UI itself
changes — the 3D player preview toggle, for now — live in a separate
user_prefs.ini next to it instead.
"""
import configparser
import os
from urllib.parse import quote, unquote

from shared import ini_file
from shared.app_paths import user_data_directory
from shared.config import config


from shared.log import get_logger
from shared.pad_buttons import format_buttons, parse_buttons

log = get_logger(__name__)


def _prefs_dir() -> str:
    """user_prefs.ini is per-user state, not a game asset, so it belongs next
    to config.ini (user_data_directory(): user_data/ under the install folder,
    or under the repo root from source) — never in mod_data_directory,
    which is the swappable, reinstallable teams/players/stadiums data pack."""
    path = user_data_directory()
    try:
        os.makedirs(path, exist_ok=True)
    except OSError as e:
        log.warning(f"could not create {path}: {e}")
    return path


PREFS_DIR = _prefs_dir()
_PREFS_FILE = os.path.join(PREFS_DIR, "user_prefs.ini")
_SECTION = "prefs"
# Settings > Controller > Controller Mode
CONTROLLER_MODES = ("off", "fix", "layer")
# Settings > Display > Menu Style: the mod's own look, or the stock game's
MENU_STYLES = ("revival", "stock")
#: whose crowd fills the stands: the game's own, the mod's as pictures, the mod's in 3D
CROWDS = ("stock", "2d", "3d")
# The coin toss before a match (Settings > Coin Toss) is not offered for now:
# the setting is hidden and always off, whatever user_prefs.ini says.
COIN_TOSS_OFFERED = False
# Not offered for now either: the 3D crowd (a saved "3d" is 2D) and career mode
# (its saves are kept).
CROWD_3D_OFFERED = False
CAREER_OFFERED = False
# Nor the stock game's menu style: always the mod's own look.
MENU_STYLE_OFFERED = False


def fit_rect(left, top, width, height, ratio):
    """The largest width / height = `ratio` rectangle centred in the given one
    (left, top, width, height); the rectangle itself when ratio is None (the
    picture fills it: Screen Ratio "Auto")."""
    if not ratio or width <= 0 or height <= 0:
        return left, top, width, height
    if width / height > ratio:
        w, h = max(1, round(height * ratio)), height
    else:
        w, h = width, max(1, round(width / ratio))
    # A screen within 1% of the ratio (1366x768 at 16:9 -> 1365 wide) is
    # filled: bars of a pixel or two help nobody, and a fullscreen game
    # window short of the monitor leaves the Windows taskbar over it.
    if w >= width * 0.99 and h >= height * 0.99:
        return left, top, width, height
    return left + (width - w) // 2, top + (height - h) // 2, w, h


# Settings > Screen Ratio presets (besides "Auto"), as width / height.
SCREEN_RATIOS = {"4:3": 4 / 3, "16:10": 16 / 10, "16:9": 16 / 9, "21:9": 21 / 9}


def nearest_screen_ratio(width, height):
    """The SCREEN_RATIOS label closest to a width x height screen (4:3 when
    the size is unknown): 1920x1080 -> "16:9", 2560x1080 / 3440x1440 ->
    "21:9", 5120x1440 (32:9) -> "21:9", the widest preset."""
    if width <= 0 or height <= 0:
        return "4:3"
    ratio = width / height
    return min(SCREEN_RATIOS, key=lambda label: abs(SCREEN_RATIOS[label] - ratio))


class UserPrefs:
    def __init__(self):
        # 3D preview is the plan's confirmed default ("replacing the kit
        # image"). No longer user-facing (the Settings toggle was removed) —
        # always this value now, never loaded from or saved to disk.
        self.player_3d_preview = True
        # SelectorRow/TeamNamePicker open a scrollable popup list on click
        # instead of stepping one value at a time with the arrows. No longer
        # user-facing (the Settings toggle was removed) — always this value
        # now, never loaded from or saved to disk.
        self.dropdown_menus = True
        # DEBUG: reveal the embedded game window immediately instead of hiding
        # it behind the loading screen while it boots. No longer user-facing
        # (the Settings toggle was removed) — always off now, never loaded
        # from or saved to disk.
        self.debug_show_game_window = False
        # Windowed (embedded in this app) vs unified fullscreen (this app
        # goes fullscreen, game stays embedded inside it) — drives BOTH the
        # frontend window (see main.MainWindow.apply_windowed_mode) and the
        # d3d8 proxy's own Mode= (see backend.mod_utils.configure_d3d8_proxy).
        # Settings > Windowed Mode; off by default.
        self.game_windowed = False
        # Expert mode: reveals unfinished features (shown disabled, "coming
        # soon") that are hidden from normal users, and the tournament's
        # match simulation (auto-generated or typed-in results of your own
        # matches). Each such feature carries an "EXPERT" tag (theme.EXPERT).
        # Not in Settings: opt in with `expert_mode = true` in the prefs file.
        self.expert_mode = False
        # Logging level chosen in Settings (DEBUG / INFO / WARNING / ERROR);
        # "" = not chosen, so R08_LOG_LEVEL / config.ini / INFO apply.
        self.log_level = ""
        # 3D player previews on/off. Off: kit stages show the flat kit picture.
        self.preview_3d = True
        # 3D match view in the game window's aspect ratio (rugby08patches.dll
        # widescreen patch) instead of a stretched 4:3. Settings > Screen Ratio;
        # config.ini's widescreen is only the default until it is toggled.
        self.widescreen = config.widescreen
        # Aspect ratio of that 3D view: "auto" (follow the window) or "W:H".
        # Settings > Screen Ratio; config.ini's widescreen_aspect is the default.
        self.widescreen_aspect = str(config.widescreen_aspect)
        # Whether a screen ratio was ever chosen (Settings, user_prefs.ini or
        # config.ini). Not yet: the first launch picks the screen's own
        # (main.MainWindow._pick_screen_ratio).
        self.screen_ratio_set = (config.is_set("widescreen")
                                 or config.is_set("widescreen_aspect"))
        # Coin toss before each quick/tournament match (World Rugby Law 6.3):
        # decides kick-off and ends, so match setup locks those two rows.
        # Settings > Coin Toss; off by default.
        self.coin_toss = False
        # "standard" = the game's stock random wind (rolled by the backend);
        # "advanced" = the reR08 wind patch, set per match (match setup,
        # challenge file, tournament fixture). Settings > Wind.
        self.wind_mode = "advanced"
        # rugby08patches.dll squad_23: squads of 23 in the seasons that had
        # them (app/matchday.py). Settings > Gameplay > 23rd Player.
        self.squad_23 = True
        # rugby08patches.dll tmo: doubtful tries are reviewed on video (replay,
        # then TRY / NO TRY). Settings > Gameplay > Video Referee (TMO).
        self.tmo = True
        # The match's crowd (CROWDS): the game's own, untouched, or the mod's
        # supporters (backend/crowd.py), as pictures or in 3D
        # (rugby08patches.dll crowd3d). Settings > Gameplay > Crowd.
        self.crowd = "2d"
        # rugby08patches.dll lineout_jump: the front and middle jumpers can
        # each set up a maul or pass to the scrum-half (human: jumper key +
        # maul key = maul, key alone = pass). Off = the stock lineout.
        # Settings > Lineout Maul Or Pass.
        self.lineout_jump = False
        # ama1's Tactics Mod added to Rugby08.exe before a match
        # (backend/tactics_mod.py). Settings > Tactics Mod.
        self.tactics_mod = False
        # The chosen referee's own strictness (referees.json rules, read by
        # rugby08patches.dll referee_rules). Off = every referee whistles like
        # the stock game's. Settings > Referee Strictness.
        self.referee_strictness = True
        # The maul key of that lineout: a keyboard key ("space", "shift",
        # "a", "f1", or a Windows virtual-key number) and a pad button
        # ("rb", "lb", "a", "b", "x", "y", "back", "start", "ls", "rs", or a
        # DirectInput button number; "none" = no pad button).
        # Only in user_prefs.ini (backend.mod_utils.maul_key_vk / maul_pad_button).
        # Settings > Advanced > Use dgVoodoo2: "on" / "off", or "" = on when
        # dgVoodoo2 is found (backend.mod_utils.dgvoodoo_wanted).
        self.use_dgvoodoo = ""
        self.lineout_maul_key = "space"
        self.lineout_maul_button = "rb"
        # Settings > Controller > Controller Mode (CONTROLLER_MODES):
        # "off" the game as shipped; "fix" the game's own DirectInput pads with
        # rows for today's pads in its controltypes.csv and the menus listing
        # pads in the game's order (backend/controller_fix.py); "layer" the
        # last resort: every pad read through the mod's pad layer (dinput.dll +
        # SDL2, backend/pad_layer.py) instead of the game's code.
        self.controller_mode = "off"
        # Its game button -> pad button choices that differ from the defaults
        # ({"cross": "x"}; pad_layer.DEFAULT_BUTTONS). Saved as "cross=x;...".
        self.pad_buttons = {}
        # The user's team/player edits (user_data/edits) laid over the data
        # pack. Off: the pack alone is used, the edits are kept. Tools › My edits.
        self.use_edits = True
        # The menus' animations: tournament transitions and recaps
        # (matchday results, new stage, champions...), fades, the main
        # menu's entrance, sliding panels. Off: everything opens on its
        # final frame (slow machines). Settings > Advanced > Animations.
        self.animations = True
        # Look on GitHub for a new program or data release at startup, at
        # most once a day (app/updater). Settings > Check For Updates.
        self.check_updates = True
        # How Quick Match picks a team (app/team_browse.py STYLES): "classic"
        # (season, category, team) or "groups" (group, team, season).
        # Settings > Quick Match Picker.
        self.match_picker = "groups"
        # The difficulty a match starts on (app/difficulty.py LEVELS): quick
        # match, a new tournament, a challenge. Settings > Preferred Difficulty.
        self.difficulty = "elite"
        # The program's language (shared/i18n.py LANGUAGES: "en", "fr", "it",
        # "es"). Settings > Language; applied at the next start.
        self.language = "en"
        # The game's own texts (its menus, match captions) in that language
        # too: written next to the game at each match. Off: the game's own.
        # Settings > Translate Game Texts.
        self.translate_game = True
        # Seasons with a squad but no kit yet ("noKit": true in the team
        # files): off = left out; on = played in the kit of the team's
        # nearest season that has one (TeamDataLoader.borrow_kit).
        # Settings > Advanced > Seasons Without Kits.
        self.show_no_kit = False
        # The menus' look: "revival", or "stock" = the original Rugby 08 menus'
        # (ui/skin.py). Settings > Menu Style; applied at the next start.
        self.menu_style = "revival"
        # Menu music turned off (ui/music.py track ids: the file name, "own/"
        # before it for the user's). Settings > Audio.
        self.music_off = set()
        self._load()

    def _load(self):
        if not os.path.isfile(_PREFS_FILE):
            return
        cp = ini_file.read(_PREFS_FILE)

        def flag(section, key, fallback):
            try:
                return cp.getboolean(section, key, fallback=fallback)
            except ValueError:
                log.warning(f"{key} in {_PREFS_FILE} is not True or False, ignored")
                return fallback

        if cp.has_section(_SECTION):
            self.game_windowed = flag(_SECTION, "game_windowed", fallback=self.game_windowed)
            self.log_level = cp.get(_SECTION, "log_level", fallback=self.log_level).strip().upper()
            self.preview_3d = flag(_SECTION, "preview_3d", fallback=self.preview_3d)
            self.widescreen = flag(_SECTION, "widescreen", fallback=self.widescreen)
            self.widescreen_aspect = cp.get(_SECTION, "widescreen_aspect",
                                            fallback=self.widescreen_aspect).strip() or "auto"
            if cp.has_option(_SECTION, "widescreen") or cp.has_option(_SECTION, "widescreen_aspect"):
                self.screen_ratio_set = True
            # the coin toss is not offered for now (COIN_TOSS_OFFERED): always off
            self.coin_toss = COIN_TOSS_OFFERED and flag(_SECTION, "coin_toss", fallback=self.coin_toss)
            self.expert_mode = flag(_SECTION, "expert_mode", fallback=self.expert_mode)
            self.use_edits = flag(_SECTION, "use_edits", fallback=self.use_edits)
            self.animations = flag(_SECTION, "animations", fallback=self.animations)
            self.check_updates = flag(_SECTION, "check_updates", fallback=self.check_updates)
            self.match_picker = cp.get(_SECTION, "match_picker", fallback=self.match_picker).strip().lower()
            if self.match_picker not in ("classic", "groups"):     # the older team-first styles
                self.match_picker = "groups"
            self.difficulty = cp.get(_SECTION, "difficulty", fallback=self.difficulty).strip().lower() \
                or "elite"
            self.language = cp.get(_SECTION, "language", fallback=self.language).strip().lower() or "en"
            self.translate_game = flag(_SECTION, "translate_game", fallback=self.translate_game)
            self.show_no_kit = flag(_SECTION, "show_no_kit", fallback=self.show_no_kit)
            style = cp.get(_SECTION, "menu_style", fallback=self.menu_style).strip().lower()
            self.menu_style = style if style in MENU_STYLES and MENU_STYLE_OFFERED else "revival"
            # raw and percent-encoded: a file name can hold anything
            self.music_off = {unquote(t) for t in cp.get(_SECTION, "music_off", fallback="", raw=True)
                              .replace("%%", "%").split() if t}
            mode = cp.get(_SECTION, "wind_mode", fallback=self.wind_mode).strip().lower()
            mode = "standard" if mode == "default" else mode      # older name
            if mode in ("standard", "advanced"):
                self.wind_mode = mode
            self.lineout_jump = flag(_SECTION, "lineout_jump", fallback=self.lineout_jump)
            self.squad_23 = flag(_SECTION, "squad_23", fallback=self.squad_23)
            self.tmo = flag(_SECTION, "tmo", fallback=self.tmo)
            # "crowd_3d": the older on/off choice
            older = "3d" if flag(_SECTION, "crowd_3d", fallback=False) else self.crowd
            crowd = cp.get(_SECTION, "crowd", fallback=older).strip().lower()
            self.crowd = crowd if crowd in CROWDS and (crowd != "3d" or CROWD_3D_OFFERED) else "2d"
            self.tactics_mod = flag(_SECTION, "tactics_mod", fallback=self.tactics_mod)
            self.referee_strictness = flag(_SECTION, "referee_strictness",
                                                    fallback=self.referee_strictness)
            self.use_dgvoodoo = cp.get(_SECTION, "use_dgvoodoo", fallback="").strip().lower()
            if self.use_dgvoodoo not in ("on", "off"):
                self.use_dgvoodoo = ""
            self.lineout_maul_key = cp.get(_SECTION, "lineout_maul_key",
                                           fallback=self.lineout_maul_key).strip().lower() or "space"
            self.lineout_maul_button = cp.get(_SECTION, "lineout_maul_button",
                                              fallback=self.lineout_maul_button).strip().lower() or "none"
            mode = cp.get(_SECTION, "controller_mode", fallback="").strip().lower()
            if mode not in CONTROLLER_MODES:        # before: pad_layer = True/False
                mode = "layer" if flag(_SECTION, "pad_layer", fallback=False) else "off"
            self.controller_mode = mode
            self.pad_buttons = parse_buttons(cp.get(_SECTION, "pad_buttons", fallback=""))

    @property
    def pad_layer(self):
        """Controller Mode "layer": the game reads pads through the pad layer."""
        return self.controller_mode == "layer"

    @property
    def controller_fix(self):
        """Controller Mode "fix": the game's own pad code, set right."""
        return self.controller_mode == "fix"

    def screen_ratio_label(self):
        """The Settings > Screen Ratio choice: "Auto" or a SCREEN_RATIOS label."""
        aspect = str(self.widescreen_aspect).strip().lower()
        if not self.widescreen or aspect == "4:3":
            return "4:3"
        return next((label for label in SCREEN_RATIOS if label == aspect), "Auto")

    def set_screen_ratio(self, label):
        """Settings > Screen Ratio: 4:3 = the game as shipped (widescreen patch
        off); "Auto" or any other ratio turns the patch on. Saved."""
        self.widescreen = label != "4:3"
        self.widescreen_aspect = label.lower()
        self.screen_ratio_set = True
        self.save()

    def picture_ratio(self):
        """Width / height the match picture keeps inside the window, as big
        as fits, black bars around it; None: it fills the window (the
        widescreen 3D view following the window's own ratio, "auto")."""
        if not self.widescreen:
            return 4 / 3
        text = str(self.widescreen_aspect).strip().lower()
        try:
            if ":" in text:
                w, h = (float(part) for part in text.split(":", 1))
                return w / h if w > 0 and h > 0 else None
            return float(text) or None
        except ValueError:
            return None                     # "auto"

    def save(self):
        cp = configparser.ConfigParser()
        cp[_SECTION] = {"game_windowed": str(self.game_windowed),
                        "log_level": self.log_level,
                        "preview_3d": str(self.preview_3d),
                        "widescreen": str(self.widescreen),
                        "widescreen_aspect": self.widescreen_aspect,
                        "coin_toss": str(self.coin_toss),
                        "expert_mode": str(self.expert_mode),
                        "use_edits": str(self.use_edits),
                        "animations": str(self.animations),
                        "check_updates": str(self.check_updates),
                        "match_picker": self.match_picker,
                        "difficulty": self.difficulty,
                        "language": self.language,
                        "translate_game": str(self.translate_game),
                        "show_no_kit": str(self.show_no_kit),
                        "menu_style": self.menu_style,
                        "music_off": " ".join(sorted(quote(t) for t in self.music_off)).replace("%", "%%"),
                        "wind_mode": self.wind_mode,
                        "lineout_jump": str(self.lineout_jump),
                        "tactics_mod": str(self.tactics_mod),
                        "squad_23": str(self.squad_23),
                        "tmo": str(self.tmo),
                        "crowd": self.crowd,
                        "referee_strictness": str(self.referee_strictness),
                        "use_dgvoodoo": self.use_dgvoodoo,
                        "lineout_maul_key": self.lineout_maul_key,
                        "lineout_maul_button": self.lineout_maul_button,
                        "controller_mode": self.controller_mode,
                        "pad_buttons": format_buttons(self.pad_buttons)}
        if not self.screen_ratio_set:
            # left out until chosen, so the first launch still detects it
            del cp[_SECTION]["widescreen"], cp[_SECTION]["widescreen_aspect"]
        try:
            ini_file.write(_PREFS_FILE, cp)
        except OSError as e:
            log.warning(f"could not save {_PREFS_FILE}: {e}")


user_prefs = UserPrefs()
