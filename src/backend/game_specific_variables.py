# This file contains all the game specific variables for the mod

# These are the ID of the set plays in the roster file
set_plays_id = {"classic": 0, "pivot": 1, "pocket": 2, "dummy_switch": 3, "miss": 4, "cross_kick": 5, "loop": 6, "miss_pivot": 7}

# These are the roles names in a team order by their position in the roster file
# Team record performance bytes, at roster_data_addresses + 0x4E (after the
# roles); in memory team record +0xbca.. (attack read by the CPU set-play
# chooser and flair options, defence by its defensive-error chance).
team_performance_keys = ["attack", "defence", "scrums", "lineouts", "rucking", "kicking",
                         "technique", "stamina", "flair", "rating"]
team_performance_offset = 0x4E
team_roles = ['captain', 'vice-captain', 'long_GK', 'short_GK', 'long_punt', 'short_punt', 'kick_off']

# Players positions ID for the roster file
# Note: it seems that the game makes no difference between loosehead and tighthead props, and between openside and blindside flankers (?)
positions_id = {
    'loosehead_prop': 1,
    'hooker': 2,
    'tighthead_prop': 3,
    'second_row': 4,
    'blindside_flanker': 5,
    'openside_flanker': 6,
    'number_eight': 7,
    'scrum_half': 8,
    'fly_half': 9,
    'winger': 10,
    'centre': 11,
    'fullback': 12
}

# Foot values for the roster file
foot_id = {'left': 0, 'right': 128}

# Boot style values
boot_style_id = range(0, 10)

# Skin tone values for the roster file . DEPRECATED, the skin is now loaded by texture ID using the exe patch.
skin_tone_id = {'light': 96, 'l_medium': 97, 'd_medium': 98, 'dark': 99}

# Skin texture values for the roster file
skin_texture_id = {'light': 1, 'l_medium': 3, 'd_medium': 5, 'dark': 7}

# Tape values for the roster file
tape_id = {'none': 0, 'left': 1, 'right': 2, 'both': 3}

# Special abilities for the roster file
special_ability_id = {'default': 0, 'scrum': 1, 'lineout': 2, 'tackler':3, 'runner': 4, 'passer': 5, 'kicker': 6, 'crasher': 7, 'ruck': 8, 'goalkicker': 9, 'playmaker': 10}

# Length of the half-times for the mission file
halftime_length = {"2m": 0, "5m": 1, "10m": 2, "20m": 3, "40m": 4}

# Difficulty for the mission file
difficulty = {"club": 0, "pro": 1, "elite": 2}

# Match type for the mission file (this only influence the commentaries)
match_type = {"exhibition": 0, "world_cup": 1, "tri_nations": 2, "six_nations": 3, "ten_nations": 5, "european_cup": 6, "super_14": 7, "premiership": 8}
match_subtype = {"none": 0, "pool": 5, "quarter_final": 8, "semi_final": 9, "final": 10}

# .mis <WIND x/z> scale: the stock reader parses them as integers (atol), so
# the unit direction is written as integers of this many units.
WIND_VECTOR_SCALE = 1000

# Weather precipitation IDs. Note: this is a custom setting that works only with the DLL patch
precipitation_id = {"none": 0, "rain": 1, "snow": 3}
# rugby08patches.dll fog presets (visibility: light 1500 m haze, medium 700 m
# mist, thick 350 m fog); "off" = a clear match
fog_levels = ["off", "light", "medium", "thick"]

# Pre-match anthem (reR08 ENABLE_ANTHEM, .mis MISSION intro= / anthem=).
# Every match is played in two club slots (teams_id), so the stock game picks
# the club intro (no anthem, no haka) and, in the World Cup intro, finds no
# anthem for the slots' teams. The mod sends intro="anthem" and the nation's
# stock team code instead (one anthem per match, an engine limit).
#   auto: anthem intro when neither team is a club side and one of them has an
#         anthem (home team's first); New Zealand performs the haka
#   home / away: that team's anthem (the other's when it has none)
#   off: club intro, no anthem
anthem_choices = ["auto", "home", "away", "off"]

# Stock team code -> anthem in Audio/anthems.big (exe table 0x98cdc8), by
# team name. No stock anthem: Chile, Russia, Spain, Tunisia, Uruguay.
anthem_codes = {
  "argentina": 1, "australia": 2, "canada": 3, "england": 5, "fiji": 6, "france": 7,
  "georgia": 8, "ireland": 9, "italy": 10, "japan": 11, "namibia": 12, "new zealand": 13,
  "portugal": 14, "romania": 15, "scotland": 17, "south africa": 18, "samoa": 20,
  "tonga": 21, "usa": 24, "united states": 24, "wales": 25,
}

# Teams that perform the haka in the anthem intro (auto mode)
haka_teams = {"new zealand"}

# .mis trophy_lift="..." (reR08 ENABLE_TROPHY_LIFT). "on" = the match's own
# competition trophy (World Cup if none); a named trophy forces that one
# regardless of competition. Skipped by the patch when the stock game
# already awards a trophy (a real tournament final).
trophy_lift_choices = [
    "stock", "off", "on",
    "WorldCup", "TriNations", "SixNations", "TenNations", "EuroCup",
    "Super12", "Premiership", "Bledisloe", "Elite", "WL1", "WL2", "WL3", "WLKO",
]

# The trophy each reR08 trophy-lift ceremony shows (trophy_lift_choices): its
# model and texture, misc/models/<name>.o and misc/textures/<name>.fsh in
# data.gob. A competition's own trophy (competition definition "trophy") is
# copied under these names for that match only, standing in for the stock one.
trophy_files = {
  "WorldCup": {"model": "fbf7142285e1a3d0ca98ab7dcb66a73d.o", "texture": "c0afaac6cbf4428134e62d33704444a6.fsh"},   # worldcup
  "TriNations": {"model": "1391daea71437b5e76f727e81bf10fae.o", "texture": "0ef0c973a75e07fa59998aad6601b4dd.fsh"},   # trinations
  "SixNations": {"model": "61a803eaf7b76bb03bc02ecb6bebe580.o", "texture": "16f6ef00aa02f300034084803e83a7f8.fsh"},   # sixnations
  "TenNations": {"model": "8ed872c8ae0907487f2bfe0e6f5b9c16.o", "texture": "8261fa1c7c66925750e91ed497b22f0f.fsh"},   # tentrophies
  "EuroCup": {"model": "1408b2efca5887a3c39b95cfb8f99e8b.o", "texture": "77ea945f4ff7705241c337ad958beae4.fsh"},   # heineken
  "Super12": {"model": "1d4fc890a72591299c3a01cc84974c41.o", "texture": "50ce6937a335bd8c94c4b7ad81bd2945.fsh"},   # super12
  "Premiership": {"model": "5e96572c958089fa462b6d116a8ebc54.o", "texture": "c59a0bd52420aaa35d84a949a985e30c.fsh"},   # premiership
  "Bledisloe": {"model": "8eabe3dad781d713b161f6cf399dad22.o", "texture": "adc99c12c8cf2cf97d0ceb3ead5d6fe4.fsh"},   # bledisloe
  "Elite": {"model": "ea7ada288e92dbcf684dd6c9658b9745.o", "texture": "5836b1395dc8d3a29e7c8c5716dad43c.fsh"},   # wl_elite
  "WL1": {"model": "bbdfdb5789772a75b830e43512baf498.o", "texture": "0b44a259cce828b15c4abb0f484c407c.fsh"},   # wl_div1
  "WL2": {"model": "327531b32d2d7617dff73febb3579dd1.o", "texture": "d8d25cf86a7132c62c74501bcb4043a7.fsh"},   # wl_div2
  "WL3": {"model": "b69eee34e014fa7898932d75d18f9d8d.o", "texture": "1a70d47e579bf7315f8b5cb47db8284a.fsh"},   # wl_div3
  "WLKO": {"model": "50727ddd29de24dab74f4ae94f260da5.o", "texture": "751a3f23bac913d916cd4b0453d2b539.fsh"},   # wl_k0
}


# .mis <STATE><MODE name="..."> — the values actually seen across the 93
# stock .mis files in data.gob (KICK OFF dominates; the others are
# challenge/story-mission restart points). "" = today's default: no name/
# time/period override, match starts at a normal kickoff.
mission_mode_names = ["", "KICK OFF", "FORMATION", "LINE OUT", "PEN K", "FREE"]

# .mis <SCORE><EVENT type="..."> — the only 4 event types found in any stock
# mission (no reversed code found for this reader; kept to the values proven
# to load in EA's own shipped missions rather than guessing at others).
score_event_types = ["SS_TRY", "SS_CONVERSION", "SS_PENALTY", "SS_DROPGOAL"]

# .mis <OBJECTIVES><OBJECTIVE type="..."> — the objective Type strings
# code-verified against the mission-objective factory's dispatch chain (see
# reR08/docs/findings/2026-07-12-storymode-objectives.md: parsers 0x4bec00/
# 0x4bef30, dispatcher 0x4c3550). A handful of other Type strings appear in
# stock missions too (ScoreWithPlayerRange, ScoreType, WinMatch, GamePlay,
# SellPlayer, BuyPlayer) but aren't in that dispatch chain — an unmatched
# Type falls back to a no-op UnknownObjective, so they're left out here as
# "no effect" rather than offered as if they did something.
objective_types = [
    "WinGame", "PlayerEvent", "RangedDropGoal", "Possession", "MinScore",
    "HalfTimeLead", "Waltz", "DoNotLoseAt80Minutes",
    "WinAndScoreWithDifferentBacks", "HandleBallWithPlayers", "MultiScore",
    "PositionScore", "DropGoalShootout", "SoccerKick", "Turnover",
    "ScrumScore", "NoCheat", "KickForTouch", "CatchKick", "Run", "LineOut",
]

# .mis <STATE><NIS> — the restart-position element that usually accompanies
# a non-kickoff MODE (where to place the ball/players for a scrum, lineout,
# penalty...). Up to 2 per stock mission, sometimes 0 even alongside a named
# MODE (a KICK OFF's own NIS looks like uninitialized noise — controller
# values like -842150451 are not meaningful; left as free fields rather
# than validated, same reasoning as PARAMETER above).
#
# script_name below is offered as autocomplete only, never enforced — the
# fixed names are every Team-suffixed / _NN-suffixed restart-script string
# in the exe's own string table matching the exact naming convention stock
# .mis NIS elements actually use (Rugby08.exe strings, cross-checked against
# every script_name the 93 stock missions use — none of those are missing
# here). Deliberately excludes the much larger set of ALL_CAPS_WITH_
# UNDERSCORE strings nearby (SCRUM_HOLD_LOOP_COLLAPSE_9, LINEOUT_JUMPCLOSE,
# KICK_OFF_TORPEDO...) — those are the animation-BANK clip names a
# different subsystem selects by, a different naming convention than the
# restart-SCENE scripts NIS actually references, and offering them here
# would just be wrong, not merely unverified.
_scrum_scene_names = (
    # Scrum_Home_%d / ScrumAway%d are honest-to-god printf templates in the
    # exe (found as literal format strings), not a fixed list — so this
    # range is GENERATED, not observed. Stock missions only ever used
    # 9-36; 1-40 gives room either side without claiming a confirmed
    # ceiling that doesn't exist in any reversed code.
    [f"Scrum_Home_{n:02d}" for n in range(1, 41)]
    + [f"ScrumAway{n:02d}" for n in range(1, 41)]
)
nis_script_names = [
    "",
    "kick_off",
    "lineout01_teama", "lineout01_teamb",
    "lineout_kick_teama", "lineout_kick_teamb",
    "lineout_catch", "lineout_tap",
    "scrum_cockup_TeamA", "scrum_cockup_TeamB",
    "scrum_decision_teamA_01", "scrum_decision_teamB_01",
    "penalty_general_TeamA", "penalty_general_TeamB",
    "Penalty_kick_chosen_01", "Penalty_kick_miss_01",
    "Penalty_kick_success_01", "Penalty_kick_success_big_01",
    "Penalty_punt_TeamA_01", "Penalty_punt_TeamB_01",
    "Penalty_run_01", "Penalty_try_TeamA_01", "Penalty_try_TeamB_01",
    "Ref_collapse_scrum_penalty_01",
    "Ref_free_kick_TeamA_01", "Ref_free_kick_TeamB_01",
    "ref_lecture_home", "ref_lecture_away",
    "ref_offside_TeamA_01", "ref_offside_TeamB_01",
    "Ref_quick_penalty_TeamA_01", "Ref_quick_penalty_TeamB_01",
    "Ref_ruck_penalty_TeamA_01", "Ref_ruck_penalty_TeamB_01",
    "Restart_TeamA_01", "Restart_TeamB_01",
    "knock_on_TeamA_01", "mark_TeamA", "mark_TeamB",
    "ART_scene_test1",
] + _scrum_scene_names

# PARAMETER name= values seen under stock OBJECTIVE elements — offered as
# autocomplete only; PARAMETER is a free name/value pair (no per-type schema
# was reversed), so the editor doesn't restrict input to this list.
objective_parameter_names = [
    "player_start", "player_end", "amount", "try", "num_required_before_score",
    "num_required", "longpass", "dropgoal", "any_score", "distance", "setplay",
    "num_players", "minrange", "sidestep", "handoff", "and_win", "wingers",
    "standing", "player_winger", "offload", "scrumhalf", "rucks", "player_id",
    "interception", "in_extra_time", "first_half", "dummypass", "dive_on_ball",
    "with_one_player", "use_to_score", "up_and_under", "time_limit", "time",
    "shoulder_charge", "scrums", "props", "prop_must_score", "percent", "pass",
    "or_tie", "num_action_required", "max_x", "locations", "lineouts",
    "in_end_zone", "flyhalf", "dropkick", "dont_need_to_score",
    "both_props_must_score",
]

# These are the pitch textures available in the game
pitch_textures = [
  "Reg1_08_hard_d", "Reg1_08_hard_n", "Reg1_08_norm_d", "Reg1_08_norm_n",
  "Reg2_08_best_d", "Reg2_08_best_n", "Reg2_08_best_o", 
  # "Reg2_08_best_t",
  "Reg2_08_norm_d", "Reg2_08_norm_n", "Reg2_08_norm_o",
  "Reg2_08_soggy_d", "Reg2_08_soggy_n", "Reg2_08_soggy_o",
  "Reg2_08_light_Mud_n", "Reg2_08_light_Mud_o",
  "Reg2_08_muddy_n", "Reg2_08_muddy_o", "Reg2_08_muddier_n", "Reg2_08_muddier_o",
  # "Reg2_08_fried_d",
  "Reg2_08_frosty_n", "Reg2_08_frosty_o",
  "Reg2_08_snow_n", "Reg2_08_snow_o",
  "Reg3_08_best_d", "Reg3_08_best_n", "Reg3_08_dry_d",
  "Reg3_08_hard_d", "Reg3_08_hard_n", "Reg4_08_hard_d", "Reg4_08_hard_n",
]

# These are the name of the game files that should be created/edited by the mod
game_filenames={
  'roster': "73cb47d1d69c90f28fd1cc4186ac1926.rdf", # Default roster
  'ball': "313d4a95ec2acea949c53fa28e1e8ab6.fsh",
  'stadium_graphics': "9b569b7cf7da2ee6ca753256884a6718.fsh",
  'tournament_logo': "df8c343a1c88fade15492c0eb1079877.fsh",
  'pitch_logo': "b95c433dfa0054d5bda8fbedd0df61d0.fsh",
  'adboards': '485c3bef5972390ec66b2ff013c45d14.fsh',
  'crowd': "8bded45ac947bbcebc2bd17f63b396c3.fsh",
  'skins': "e6032b2303f4b08e2765786e39b6a5f0.fsh",
  'boots': "5f1c1437ecb6fb9c7f280f5b54e47f7e.fsh",
  'game_strings_english': "dc371d84ed78d4cf88a641a8d8abc38a.english",
  'game_strings_french': "dc371d84ed78d4cf88a641a8d8abc38a.french",
  'missionFile': "cf12092fb7b5ff22912df9cca89d0c30.mis",

  # Toulouse
  'team_A': {
    'banners': "c27080d73bf5f8b2417710602515153e.fsh",
    'logos': "26476cb81a1912eee33ab218a8b499b6.fsh",
    'kit_front': "185e5b1413336cc8fb1d3592fc1236e6.big",	# Toulouse home kit front
    'kit_back': "5c654389f32b72567c92de52fc65cdb9.fsh",		# Toulouse home kit back
   },

  # Clermont
  'team_B': {
    'banners': "99cabc43472a3c9e3b9b5b17b188e406.fsh",
    'logos': "1ac3c7e1589343c5b3c91be148dd5571.fsh",
    'kit_front': "48907084330b37ed8a59352b7c098652.big",	# Clermont home kit front
    'kit_back': "2135ae8bb4df0dc91849cd78000467f1.fsh",		# Clermont home kit back

  },

  # The match referee (backend/referee.py): DB record 45000 always wears head
  # 45000 and kit slot 2, "referee.a" or "referee.d" (the game picks one,
  # config+0x18f8), so a chosen referee goes over all of them
  'referee': {
    'head': "e05aceea3d0263a4541928878709070f.big",
    'kit_a': "cd8db44ecfb1003bd4768062033be6f0.big",
    'kit_d': "f6a77a69ddf16a1d5f30c95aa5422403.big",
    'numbers_a': "15b082c5bb78287464ba44368bcc277d.fsh",
    'numbers_d': "6c145d650a283f675abc5a818c00c849.fsh",
  },
}

# Teams ID
teams_id = {
 'team_A': 59,	# Toulouse
 'team_B': 56,	# Clermont
}

# The stock team names the game holds under ids 0..58 (read from the running
# game, team-name table 0x9C86C8). Screens that find a team by its NAME
# (pause > match statistics > player statistics: FUN_00578b70 ->
# FUN_005b8130, a case-insensitive compare over ids 0..142, first hit wins)
# land on one of these instead of the match's slot (59 home, 56 away) when
# the mod team has the same name, and show an empty table. Ids past 59 can't
# clash: the slot comes first.
stock_team_names_before_slots = {
  1: "Argentina", 2: "Australia", 3: "Canada", 4: "Chile", 5: "England", 6: "Fiji",
  7: "France", 8: "Georgia", 9: "Ireland", 10: "Italy", 11: "Japan", 12: "Namibia",
  13: "New Zealand", 14: "Portugal", 15: "Romania", 16: "Russia", 17: "Scotland",
  18: "South Africa", 19: "Spain", 20: "Samoa", 21: "Tonga", 22: "Tunisia", 23: "Uruguay",
  24: "United States", 25: "Wales", 26: "Jr. All Blacks", 27: "Lions", 28: "Brumbies",
  29: "Waratahs", 30: "Reds", 31: "Western Force", 32: "NEC Harlequins", 33: "Earth Titans",
  34: "Bath", 35: "Bristol", 36: "Gloucester", 38: "Leeds", 39: "Leicester Tigers",
  40: "London Irish", 41: "Newcastle", 42: "Northampton", 43: "Rotherham", 44: "Sale",
  45: "Saracens", 46: "London Wasps", 47: "Worcester", 48: "Cornish Pirates", 49: "England",
  50: "Agen", 51: "Beziers", 52: "Biarritz", 53: "Bourgoin", 54: "Brive", 55: "Castres",
  57: "Perpignan", 58: "Paris",
}

# These are the adresses of team data in the roster file
roster_data_addresses = {
  'team_A': 0x3253C,	# Toulouse
  'team_B': 0x32404,	# Clermont
}

# These are the ID of the strings in the files .english & .french
teams_string_id = {
  'team_A': b'\x39\x04',  # Toulouse
  'team_B': b'\x7E\x08',  # Clermont
}

# A match squad: 22 players (7 replacements), or 23 with rugby08patches.dll
# squad_23 (8). Every team has room for 23 in the files written for a match.
MIN_SQUAD, SQUAD_SLOTS = 22, 23

# These are the roster ID to use for each player from number 1 to 23 (the 23rd: SQUAD_SLOTS)
players_roster_id = {
    'team_A': [24114, 248, 11478, 23199, 27938, 13064, 467, 745, 27008, 24648, 17807, 14310, 1620, 5249, 9961, 13712, 29996, 21136, 18058, 26667, 3487, 10883, 24596],
    'team_B': [16439, 12508, 24722, 750, 18238, 32498, 2995, 58, 27595, 28633, 22648, 24750, 20326, 24021, 7462, 31762, 31758, 31754, 31690, 31673, 31647, 31601, 18397],
}

# These are the filenames and ID of the faces for each player from 1 to 23 when using a custom face
face_id_for_custom_faces = {
  'team_A': [
    {'face_id': 10202, 'filename': "decedf4a5f531cfb420072621f0b2190.big"},
    {'face_id': 10816, 'filename': "5217b83315b531c9c658a767fa332a01.big"},
    {'face_id': 11075, 'filename': "4461fb5d77a4658c7e3933abe53f46e4.big"},
    {'face_id': 12779, 'filename': "a5af13e645bef96d7d86c510d70c8fcf.big"},
    {'face_id': 12859, 'filename': "8fe5e6f57e912f09ad2839e0180b6569.big"},
    {'face_id': 13392, 'filename': "9d1346022b2b40cf8712d76c85044a8b.big"},
    {'face_id': 144, 'filename': "f3315270acb4877a300dee0bc026b8d1.big"},
    {'face_id': 14507, 'filename': "de2af6a04670a769ebc648b7feb6f099.big"},
    {'face_id': 14625, 'filename': "b9d830b35b54c31bcdf454a100a661f9.big"},
    {'face_id': 14688, 'filename': "703d69cd2e07b12c38bf517cef9e51e4.big"},
    {'face_id': 15264, 'filename': "90a2f4f98f9728d185f600110d4c552f.big"},
    {'face_id': 1543, 'filename': "42c71ea185dd8ba879632a5caecb3715.big"},
    {'face_id': 15629, 'filename': "d51635f7de061a36208cd699653f76a8.big"},
    {'face_id': 16139, 'filename': "7519a8b52e59217de6af1c9519f284e5.big"},
    {'face_id': 16202, 'filename': "efb68c2c103aa9c1d8056a024c795909.big"},
    {'face_id': 16279, 'filename': "f43dcc85acff71fd7b9b101b05359d3b.big"},
    {'face_id': 16290, 'filename': "ee322aaeb51def5912e66028d27ee533.big"},
    {'face_id': 16398, 'filename': "11fb440ac4b70ffd433d4c34c83db601.big"},
    {'face_id': 17192, 'filename': "6dacead972129e2f9b1ad2be320d386f.big"},
    {'face_id': 18538, 'filename': "e3748fc3496ffa60453df3b1ee4bceb3.big"},
    {'face_id': 19264, 'filename': "de3716110fed8e6c8cd0d0444ef65fd4.big"},
    {'face_id': 19357, 'filename': "8cec961eb710c5e766fbf80bd984a829.big"},
    {'face_id': 41012, 'filename': "efcdd74b1c405f40720e09d9010a942d.big"},
  ],
  'team_B': [
    {'face_id': 19711, 'filename': "d081507ef57cc3a6e53012b45139524c.big"},
    {'face_id': 19866, 'filename': "2e017ea9835d12cdc1ead3831fc27ae2.big"},
    {'face_id': 19949, 'filename': "6c4ff8f89bfc94e2f4c07883251af7d8.big"},
    {'face_id': 20078, 'filename': "d3e5d62fcecbb1b36718839adad70609.big"},
    {'face_id': 20489, 'filename': "ae8281d1bad94a80efa54ab8218cdbd3.big"},
    {'face_id': 20537, 'filename': "6d5dca4a2939fec62bd1d72c96742bb2.big"},
    {'face_id': 21543, 'filename': "edb84591db19a98f40b86bdb8b2c6c9d.big"},
    {'face_id': 21577, 'filename': "165518eea871c04a3ce6a9548a2b3cfa.big"},
    {'face_id': 21911, 'filename': "9f1ab4b29fd3eb6d7e162436ef48c13d.big"},
    {'face_id': 21979, 'filename': "3039bd6a7b04aae138d3e51356473d05.big"},
    {'face_id': 22658, 'filename': "a45a79de683e2d7a4041995ff3d5cf8c.big"},
    {'face_id': 22867, 'filename': "ad417653e603eac0cce51682d2c32c35.big"},
    {'face_id': 2368, 'filename': "fc49174bf501d129dd1867a38e585bfe.big"},
    {'face_id': 23811, 'filename': "61dd64285b8ba71443e57b98118e7232.big"},
    {'face_id': 23831, 'filename': "c94bd1f0304438a8cc6dd68216c8dc08.big"},
    {'face_id': 23955, 'filename': "539bd7843354cd011248fea34aacdff0.big"},
    {'face_id': 2598, 'filename': "dce420932510b39d5a78d7059710c6d1.big"},
    {'face_id': 26018, 'filename': "bdf5cb889009a126cb55e2011cab8cbd.big"},
    {'face_id': 2623, 'filename': "a264e97f82d181eb2996b716c9a25d7c.big"},
    {'face_id': 27352, 'filename': "caad8fcaa5306e24604cd35077fc3a92.big"},
    {'face_id': 27529, 'filename': "af404738de26f8be44a038397c0d5149.big"},
    {'face_id': 27594, 'filename': "607c4f526a9eb7cdb5c983df01b246cc.big"},
    {'face_id': 41121, 'filename': "cdd8abfea9b33998aa2ae360c6161623.big"},
  ]}

# The following code assigns the roster ID from players_roster_id with the faces ID in face_id_for_custom_faces
face_id_for_custom_faces_by_roster_id = {}

for team, players in players_roster_id.items():
    face_ids = face_id_for_custom_faces[team]
    face_id_for_custom_faces_by_roster_id.update({roster_id: face for roster_id, face in zip(players, face_ids)})

# These are the default values for a player if the fields are missing
player_default_values = {
    "commentary": 0, "name": "Unknown", "pos1": None, "pos2": None, "pos3": None, "weight": 70, "height": 180, "age": 24,
    "special_ability": 0, "attack": 0, "defense": 0, "speed": 0, "acceleration": 0, "agility": 0, "handling": 0,  "passing": 0,
    "kicking": 0, "kicking_power": 0, "goal_kicking": 0, "tackling": 0, "strength": 0, "rucking": 0, "scrummaging": 0, "hooking": 0,
    "line_out": 0, "discipline": 0, "aggression": 0, "stamina": 0, "consistency": 0, "temperament": 0, "creativity": 0, "bravery": 0,
    "fitness": 0, "crashball": 0, "gap_defense": 0, "ss_command": 0, "ss_passer": 0, "ss_play_maker": 0, "ss_scoring": 0,
    "ss_goal_kicker": False, "ss_tactical_kicking": False, "ss_crashball": False, "ss_tackle_breaker": False, "ss_tackling": False,
    "ss_ball_winner": False, "ss_defensive_organisation": False, "ss_scrummager": False, "ss_jumper": False,
    "headgear": 0, "boot_style": 0, "socks_up": False, "face": 666, "skin": 'light', "gloves": False,
    "best_foot": "right", "finger_tape": "none", "wrist_tape": "none", "thigh_tape": "none",
    "skin_overlay": False,
}

# Goal kicking style: single-byte index (1..20) written at record offset +0x50
goal_kicking_style_values = {
    "default": 0,
    "flatley": 1,
    "mortlock": 2,
    "hill": 3,
    "ogara": 4,
    "henson": 5,
    "carter": 6,
    "gopperth": 7,
    "wilkinson": 8,
    "barkley": 9,
    "hodgson": 10,
    "humphreys": 11,
    "quesada": 12,
    "yachivilli": 13,
    "spencer": 14,
    "conrad": 15,
    "hewat": 16,
    "huxley": 17,
    "michalak": 18,
    "macdonald": 19,
    "pretorious": 20,
}

# These are the template filenames (located in config/templates)
template_filenames = {  
  'roster': "roster.rdf",
  'tournament': "tournament.tmt", # Not used
  'tournament_logo': "tournament_logo.fsh",
  'pitch_logo': "pitch_logo.fsh",
  'ball': "ball.fsh",
  'banners': "banners.fsh",
  'crowd': "crowd.fsh",
  'skins': "skins.fsh",
  'boots': "boots.fsh",
  'game_strings_english': "game_strings.english",
  'game_strings_french': "game_strings.french",

  'team_A': {
    'minikit': "minikit_team_A.fsh",
    'logos': "logos_team_A.fsh",
    'kit_front_fsh': "kit.fsh",
    'kit_front_big': "kit_front.big",
    'kit_back': "kit_back.fsh",
  },

  'team_B': {
    'minikit': "minikit_team_B.fsh",
    'logos': "logos_team_B.fsh",
    'kit_front_fsh': "kit.fsh",
    'kit_front_big': "kit_front.big",
    'kit_back': "kit_back.fsh",
  }
}

# Offsets of items in the .fsh files
fsh_files_offsets = {
  'minikit': 0x30,
  'logo_main': 0x40,
  'logo_small': 0x400C0,
  'logo_left': 0x48130,
  'logo_right': 0x501A0,
  'front_kit': 0x30,
  'back_kit_0': 0xD0,
  'back_kit_n': 512*512*4 + 320 - 0xD0,
  'tournament_logo': 0x30,
  'pitch_logo_1': 0x30,
  'pitch_logo_2': 0x400A0,
  'ball_1': 0x30,
  'ball_2': 0x000200F0,
  'banner_1': 0x40,
  'banner_n': 512*128*4 + 256 - 0x40,
  'crowd_1': 0x98,
  # 'crowd_n': 512*128*4 + 0x110 - 0x98,
  'crowd_n': 0x40070
  }

# Images sizes for the .fsh files
fsh_image_sizes = {
  'minikit': (256,256),
  'logo_main':(256,256),
  'logo_small': (128, 64),
  'logo_left': (128, 64),
  'logo_right': (128, 64),
  'front_kit': (512, 512),
  'back_kit': (512, 512),
  'tournament_logo': (256,256),
  'pitch_logo_1': (256,256),
  'pitch_logo_2': (128,128),
  'ball': (256, 128),
  'banners': (512, 128),
  'crowd': (512, 128),
  }


# Game string ids: the mod's two team-name strings (teams_string_id) and the
# first of the stadium-only name strings (2145..2196; below them, club grounds
# use their team's name string)
TEAM_NAME_STRING_IDS = {int.from_bytes(v, "little") for v in teams_string_id.values()}
STADIUM_NAME_STRINGS_FROM = 2140

# Stock stadium slots (xml/config/stadiuminfo + the data.gob file list), by
# game id: "file" = the FileName the scene packs are named after, "string_id"
# = the stadium name in the game strings, "scenes" = environment -> game path
# of the scene pack (a loose md5(path).big next to the exe replaces it; the
# Millennium roof-closed pack is milleniumcovered.cold). A custom stadium
# (stadium_data_loader) replaces these files for one match.
STADIUM_SLOTS = {
  1: {"file": "stadiumaustralia", "string_id": 2175, "scenes": {"night": "stadiums/stadiumaustralia.night"}},
  2: {"file": "brisbane", "string_id": 2182, "scenes": {"day": "stadiums/brisbane.day"}},
  3: {"file": "sydney", "string_id": 2183, "scenes": {"night": "stadiums/sydney.night"}},
  4: {"file": "canberra", "string_id": 2173, "scenes": {"night": "stadiums/canberra.night"}},
  6: {"file": "bristol", "string_id": 2146, "scenes": {"overcast": "stadiums/bristol.overcast"}},
  7: {"file": "madejski", "string_id": 2150, "scenes": {"night": "stadiums/madejski.night"}},
  8: {"file": "welfordroad", "string_id": 2156, "scenes": {"overcast": "stadiums/welfordroad.overcast"}},
  9: {"file": "bath", "string_id": 2145, "scenes": {"day": "stadiums/bath.day"}},
  10: {"file": "northampton", "string_id": 2152, "scenes": {"night": "stadiums/northampton.night"}},
  11: {"file": "newcastle", "string_id": 2151, "scenes": {"cold": "stadiums/newcastle.cold", "night": "stadiums/newcastle.night"}},
  12: {"file": "gloucester", "string_id": 2148, "scenes": {"overcast": "stadiums/gloucester.overcast"}},
  14: {"file": "twickenham", "string_id": 2154, "scenes": {"day": "stadiums/twickenham.day", "night": "stadiums/twickenham.night", "overcast": "stadiums/twickenham.overcast"}},
  17: {"file": "leinster", "string_id": 1082, "scenes": {"cold": "stadiums/leinster.cold", "overcast": "stadiums/leinster.overcast"}},
  18: {"file": "ulster", "string_id": 1084, "scenes": {"overcast": "stadiums/ulster.overcast"}},
  20: {"file": "leparc", "string_id": 2177, "scenes": {"day": "stadiums/leparc.day", "night": "stadiums/leparc.night"}},
  22: {"file": "bourgoin", "string_id": 1077, "scenes": {"day": "stadiums/bourgoin.day"}},
  23: {"file": "castres", "string_id": 1078, "scenes": {"night": "stadiums/castres.night"}},
  24: {"file": "irishpark", "string_id": 2159, "scenes": {"overcast": "stadiums/irishpark.overcast"}},
  25: {"file": "lansdownroad", "string_id": 2158, "scenes": {"overcast": "stadiums/lansdownroad.overcast"}},
  26: {"file": "clermont", "string_id": 2174, "scenes": {"night": "stadiums/clermont.night"}},
  27: {"file": "paris", "string_id": 1079, "scenes": {"overcast": "stadiums/paris.overcast"}},
  28: {"file": "northernpark", "string_id": 2163, "scenes": {"cold": "stadiums/northernpark.cold", "night": "stadiums/northernpark.night"}},
  29: {"file": "murrayfield", "string_id": 2162, "scenes": {"day": "stadiums/murrayfield.day", "night": "stadiums/murrayfield.night", "overcast": "stadiums/murrayfield.overcast"}},
  30: {"file": "perpignan", "string_id": 1080, "scenes": {"night": "stadiums/perpignan.night", "overcast": "stadiums/perpignan.overcast"}},
  31: {"file": "perth", "string_id": 2176, "scenes": {"night": "stadiums/perth.night"}},
  32: {"file": "millenium", "string_id": 2160, "scenes": {"day": "stadiums/millenium.day", "night": "stadiums/millenium.night", "overcast": "stadiums/millenium.overcast", "cold": "stadiums/milleniumcovered.cold"}},
  33: {"file": "neath", "string_id": 2161, "scenes": {"cold": "stadiums/neath.cold", "overcast": "stadiums/neath.overcast"}},
  34: {"file": "llanelli", "string_id": 1088, "scenes": {"day": "stadiums/llanelli.day"}},
  35: {"file": "newport", "string_id": 2164, "scenes": {"cold": "stadiums/newport.cold", "night": "stadiums/newport.night"}},
  36: {"file": "cardiff", "string_id": 1087, "scenes": {"overcast": "stadiums/cardiff.overcast"}},
  37: {"file": "bloemfontain", "string_id": 2189, "scenes": {"day": "stadiums/bloemfontain.day"}},
  38: {"file": "tibilisi", "string_id": 2196, "scenes": {"overcast": "stadiums/tibilisi.overcast"}},
  39: {"file": "rome", "string_id": 2178, "scenes": {"day": "stadiums/rome.day"}},
  40: {"file": "arenacivica", "string_id": 2179, "scenes": {"day": "stadiums/arenacivica.day"}},
  43: {"file": "buenosaires", "string_id": 2180, "scenes": {"overcast": "stadiums/buenosaires.overcast"}},
  44: {"file": "vancouver", "string_id": 2172, "scenes": {"day": "stadiums/vancouver.day"}},
  45: {"file": "sanfrancisco", "string_id": 2181, "scenes": {"day": "stadiums/sanfrancisco.day"}},
  48: {"file": "christchurch", "string_id": 2185, "scenes": {"day": "stadiums/christchurch.day", "night": "stadiums/christchurch.night"}},
  49: {"file": "auckland", "string_id": 2184, "scenes": {"day": "stadiums/auckland.day", "night": "stadiums/auckland.night"}},
  50: {"file": "wellington", "string_id": 2188, "scenes": {"night": "stadiums/wellington.night"}},
  51: {"file": "dunedin", "string_id": 2186, "scenes": {"night": "stadiums/dunedin.night", "overcast": "stadiums/dunedin.overcast"}},
  52: {"file": "hamilton", "string_id": 2187, "scenes": {"overcast": "stadiums/hamilton.overcast"}},
  55: {"file": "pretoria", "string_id": 2193, "scenes": {"night": "stadiums/pretoria.night"}},
  56: {"file": "capetown", "string_id": 2190, "scenes": {"day": "stadiums/capetown.day"}},
  57: {"file": "johannesburg", "string_id": 2192, "scenes": {"day": "stadiums/johannesburg.day", "night": "stadiums/johannesburg.night"}},
  58: {"file": "durban", "string_id": 2191, "scenes": {"day": "stadiums/durban.day"}},
  62: {"file": "southpacific", "string_id": 2194, "scenes": {"day": "stadiums/southpacific.day"}},
  63: {"file": "training", "string_id": 2195, "scenes": {"night": "stadiums/training.night"}},
  65: {"file": "stadedelabeaujoire", "string_id": 2169, "scenes": {"overcast": "stadiums/stadedelabeaujoire.overcast"}},
  68: {"file": "stadevelodrome", "string_id": 2171, "scenes": {"day": "stadiums/stadevelodrome.day", "night": "stadiums/stadevelodrome.night", "overcast": "stadiums/stadevelodrome.overcast"}},
  69: {"file": "felixbollaert", "string_id": 2165, "scenes": {"night": "stadiums/felixbollaert.night", "overcast": "stadiums/felixbollaert.overcast"}},
  70: {"file": "stadedefrance", "string_id": 2167, "scenes": {"night": "stadiums/stadedefrance.night", "overcast": "stadiums/stadedefrance.overcast"}},
  72: {"file": "stadedegerland", "string_id": 2168, "scenes": {"night": "stadiums/stadedegerland.night", "overcast": "stadiums/stadedegerland.overcast"}},
  73: {"file": "stademunicipal", "string_id": 2170, "scenes": {"night": "stadiums/stademunicipal.night", "overcast": "stadiums/stademunicipal.overcast"}},
  75: {"file": "edgeleypark", "string_id": 2147, "scenes": {"cold": "stadiums/edgeleypark.cold", "night": "stadiums/edgeleypark.night"}},
  76: {"file": "worcester", "string_id": 2157, "scenes": {"day": "stadiums/worcester.day"}},
  78: {"file": "thestoop", "string_id": 2153, "scenes": {"cold": "stadiums/thestoop.cold", "overcast": "stadiums/thestoop.overcast"}},
  79: {"file": "vicaragerd", "string_id": 2155, "scenes": {"overcast": "stadiums/vicaragerd.overcast"}},
}


# ── Stadium dressing (backend/stadium_dressing.py, frontend app/dressing.py) ──
# The game's own pads-and-flags files (stadiums/pads_and_flags/<name>) and ad
# sets (stadiums/adboards/<name>), read from data.gob, and each stock
# stadium's own (the stock stadiumadsandpads <default>): a match at a stadium
# wears these unless a competition, the player or the stadium's JSON
# ("dressing") gives others. Posts come from the pads file too.
STOCK_PADS = [
  "standard/arena_civica", "standard/auckland", "standard/bath", "standard/bath_day",
  "standard/bloemfontain", "standard/bourgoin", "standard/brisbane", "standard/bristol",
  "standard/buenos_aires", "standard/canberra", "standard/capetown", "standard/cardiff",
  "standard/castres", "standard/christchurch", "standard/clermont", "standard/dunedin",
  "standard/durban", "standard/edgeley_park", "standard/england_day",
  "standard/felix_bollaert", "standard/gloucester", "standard/hamilton",
  "standard/high_wycombe", "standard/irish_park", "standard/johannesburg", "standard/lansdown",
  "standard/le_parc", "standard/leinster", "standard/llanelli", "standard/madejski",
  "standard/millenium", "standard/murrayfield", "standard/neath", "standard/newcastle",
  "standard/newport", "standard/northampton", "standard/northern_park",
  "standard/parc_des_princes", "standard/paris", "standard/perpignan", "standard/perth",
  "standard/pretoria", "standard/rome", "standard/san_francisco", "standard/south_pacific",
  "standard/stade_de_france", "standard/stade_de_gerland", "standard/stade_de_la_beaujoire",
  "standard/stade_municipal", "standard/stade_velodrome", "standard/stadium_australia",
  "standard/sydney", "standard/tblisi", "standard/the_stoop", "standard/training",
  "standard/twickenham", "standard/ulster", "standard/vancouver", "standard/vicarage_road",
  "standard/welford_road", "standard/wellington", "standard/worcester", "tournaments/european",
  "tournaments/premiership", "tournaments/premiership_fr", "tournaments/six_nations",
  "tournaments/super14", "tournaments/tri_nations", "tournaments/world_cup",
  "tournaments/world_league", "tournaments/world_league_day",
]
STOCK_ADS = [
  "scrolling/australia_scrolling", "scrolling/england_scrolling",
  "scrolling/england_scrolling_six_nations", "scrolling/georgia_scrolling",
  "scrolling/ireland_scrolling", "scrolling/italy_scrolling",
  "scrolling/new_zealand_scrolling", "scrolling/sa_super14_scrolling",
  "scrolling/sa_super14_scrolling2", "scrolling/south_africa_scrolling",
  "scrolling/south_africa_scrolling2", "scrolling/south_africa_scrolling3",
  "scrolling/south_africa_scrolling4", "scrolling/south_america_scrolling",
  "standard/england_standard", "standard/england_standard_day",
  "standard/england_standard_prem", "standard/england_standard_prem_fr",
  "standard/france_standard", "standard/ireland_standard", "standard/italy_standard",
  "standard/north_america_standard", "standard/scotland_standard",
  "standard/south_pacific_standard", "standard/training_standard", "standard/wales_standard",
  "world_cup/france_nonwc", "world_cup/france_nonwc_f", "world_cup/millennium_standard",
  "world_cup/murrayfield_six_nations", "world_cup/murrayfield_standard", "world_cup/world_cup",
  "world_cup/world_cup_f",
]
STOCK_DRESSING = {
  1: {"pads": "standard/stadium_australia", "ads": "scrolling/australia_scrolling"},
  2: {"pads": "standard/brisbane", "ads": "scrolling/australia_scrolling"},
  3: {"pads": "standard/sydney", "ads": "scrolling/australia_scrolling"},
  4: {"pads": "standard/canberra", "ads": "scrolling/australia_scrolling"},
  6: {"pads": "standard/bristol", "ads": "standard/england_standard"},
  7: {"pads": "standard/madejski", "ads": "standard/england_standard"},
  8: {"pads": "standard/welford_road", "ads": "standard/england_standard"},
  9: {"pads": "standard/bath", "ads": "standard/england_standard"},
  10: {"pads": "standard/northampton", "ads": "standard/england_standard"},
  11: {"pads": "standard/newcastle", "ads": "standard/england_standard"},
  12: {"pads": "standard/gloucester", "ads": "standard/england_standard"},
  14: {"pads": "standard/twickenham", "ads": "scrolling/england_scrolling"},
  17: {"pads": "standard/leinster", "ads": "standard/ireland_standard"},
  18: {"pads": "standard/ulster", "ads": "standard/ireland_standard"},
  20: {"pads": "standard/le_parc", "ads": "world_cup/france_nonwc_f"},
  22: {"pads": "standard/bourgoin", "ads": "standard/france_standard"},
  23: {"pads": "standard/castres", "ads": "world_cup/france_nonwc_f"},
  24: {"pads": "standard/irish_park", "ads": "standard/ireland_standard"},
  25: {"pads": "standard/lansdown", "ads": "scrolling/ireland_scrolling"},
  26: {"pads": "standard/clermont", "ads": "standard/france_standard"},
  27: {"pads": "standard/paris", "ads": "standard/france_standard"},
  28: {"pads": "standard/northern_park", "ads": "standard/scotland_standard"},
  29: {"pads": "standard/murrayfield", "ads": "world_cup/murrayfield_standard"},
  30: {"pads": "standard/perpignan", "ads": "world_cup/france_nonwc_f"},
  31: {"pads": "standard/perth", "ads": "scrolling/australia_scrolling"},
  32: {"pads": "standard/millenium", "ads": "world_cup/millennium_standard"},
  33: {"pads": "standard/neath", "ads": "standard/wales_standard"},
  34: {"pads": "standard/llanelli", "ads": "standard/wales_standard"},
  35: {"pads": "standard/newport", "ads": "standard/wales_standard"},
  36: {"pads": "standard/cardiff", "ads": "standard/wales_standard"},
  37: {"pads": "standard/bloemfontain", "ads": "scrolling/south_africa_scrolling"},
  38: {"pads": "standard/tblisi", "ads": "scrolling/georgia_scrolling"},
  39: {"pads": "standard/rome", "ads": "standard/italy_standard"},
  40: {"pads": "standard/arena_civica", "ads": "standard/italy_standard"},
  43: {"pads": "standard/buenos_aires", "ads": "scrolling/south_america_scrolling"},
  44: {"pads": "standard/vancouver", "ads": "standard/north_america_standard"},
  45: {"pads": "standard/san_francisco", "ads": "standard/north_america_standard"},
  48: {"pads": "standard/christchurch", "ads": "scrolling/new_zealand_scrolling"},
  49: {"pads": "standard/auckland", "ads": "scrolling/new_zealand_scrolling"},
  50: {"pads": "standard/wellington", "ads": "scrolling/new_zealand_scrolling"},
  51: {"pads": "standard/dunedin", "ads": "scrolling/new_zealand_scrolling"},
  52: {"pads": "standard/hamilton", "ads": "scrolling/new_zealand_scrolling"},
  55: {"pads": "standard/pretoria", "ads": "scrolling/south_africa_scrolling4"},
  56: {"pads": "standard/capetown", "ads": "scrolling/south_africa_scrolling2"},
  57: {"pads": "standard/johannesburg", "ads": "scrolling/south_africa_scrolling3"},
  58: {"pads": "standard/durban", "ads": "scrolling/south_africa_scrolling"},
  62: {"pads": "standard/south_pacific", "ads": "standard/south_pacific_standard"},
  63: {"pads": "standard/training", "ads": "standard/training_standard"},
  65: {"pads": "standard/stade_de_la_beaujoire", "ads": "world_cup/france_nonwc_f"},
  68: {"pads": "standard/stade_velodrome", "ads": "world_cup/france_nonwc"},
  69: {"pads": "standard/felix_bollaert", "ads": "world_cup/france_nonwc"},
  70: {"pads": "standard/stade_de_france", "ads": "world_cup/france_nonwc"},
  72: {"pads": "standard/stade_de_gerland", "ads": "world_cup/france_nonwc"},
  73: {"pads": "standard/stade_municipal", "ads": "world_cup/france_nonwc"},
  75: {"pads": "standard/edgeley_park", "ads": "standard/england_standard"},
  76: {"pads": "standard/worcester", "ads": "standard/england_standard"},
  78: {"pads": "standard/the_stoop", "ads": "standard/england_standard"},
  79: {"pads": "standard/vicarage_road", "ads": "standard/england_standard"},
}
