"""
career/tuning.py — every number the career systems use, in one place.

The Lab page edits them. A career keeps its own overrides (career.tuning),
the defaults file (saves/tuning.json) changes the defaults of new careers.
Money is in a neutral unit "k" (thousands of credits).
"""
import copy
import json
import os

DEFAULTS = {
    # ── money / leagues ──
    "salary_cap": {"Top 14": 11000, "Premiership": 7400, "URC": 7000, "Pro14": 6500, "Super Rugby": 6000,
                   "Super Rugby Pacific": 6000, "Argentina": 1500, "Super Rugby Americas": 1800,
                   "Italy": 3000, "default": 5000},
    "payroll_share_of_cap": 0.82,        # league wage calibration: an average club pays this share of the cap
    "academy_credit": 120,               # cap relief per home-grown player aged <= 23 (max 6)
    "wage_base": 150,                    # k / season at overall 80 (before the league factor)
    "wage_scale": 5.0,                   # overall points that multiply the wage by e
    "wage_min": 25,
    "position_wage": {"fly_half": 1.25, "number_eight": 1.05, "openside_flanker": 1.05,
                      "tighthead_prop": 1.1, "hooker": 0.85, "scrum_half": 1.05},
    "fee_factor": {"u25": 2.0, "25_29": 1.6, "30_32": 0.8, "33": 0.3},
    "fee_last_year": 0.5,               # fee multiplier when only this season is left
    "fee_key": 1.3, "fee_star": 1.8,     # times this for his club's best 12, best 5
    "broadcast": {"Top 14": 2500, "Premiership": 2400, "URC": 2200, "default": 1500},
    "merit_per_place": 120,              # extra distribution per place above last
    "title_prize": 1500, "final_prize": 600, "semi_prize": 250,
    "merch_per_popularity": 9,           # k per season per popularity point
    "travel_per_away": 25,
    "starting_cash_weeks": 12,           # cash at start = weeks of total running cost

    # ── attendance / tickets ──
    "ticket_reference": 32,              # unit price fans see as fair (league scale x1)
    "price_elasticity": 0.55,
    "price_elasticity_far": 0.9,         # far above the reference, demand falls faster
    "base_support_per_pop": 260,         # fans per popularity point (club)
    "derby_bonus": 1.25,
    "knockout_bonus": 1.35, "final_bonus": 1.6,
    "rain_factor": 0.88, "cold_factor": 0.93, "roof_bonus": 1.05,
    "season_ticket_share": 0.45,         # of capacity sold before the season at a discount
    "season_ticket_discount": 0.7,
    "per_head_cost": 4.0,                # stewarding, cleaning per spectator (own ground)
    "hospitality_per_head": 3.0,         # extra revenue per spectator from hospitality level 1
    "popularity_win": 0.6, "popularity_loss": -0.4, "popularity_title": 8,

    # ── squad life ──
    "ai_wage_adjust": 0.05,              # AI clubs raise / cut their wage level by this when rich / in debt
    "progression_young": 2.5, "progression_peak": 0.6, "decline_physical": 1.6, "decline_skill": 0.7,
    "potential_pull": 0.18,
    "minutes_weight": 1.0,               # share of possible minutes scales the positive part
    "coach_effect": 0.04,                # per coach skill point above 10: +4% positive progression
    "noise": 0.8,
    "retire_age": 34, "retire_age_max": 38,
    "youth_intake": 4, "youth_level": 64, "youth_potential": (75, 92),
    "anchor_blend": 0.5,                 # AI players blend toward the real next-season data
    "squad_min": 32, "squad_max": 46,
    "form_decay": 0.7, "form_scale": 0.6,
    "form_bonus": {"85": 4, "75": 2, "65": 1, "50": 0, "35": -2, "0": -4},
    "morale_drift": 1.0, "morale_win": 3, "morale_loss": -3, "morale_dropped": {"star": -4, "first": -2, "rotation": -1, "prospect": 0},
    "morale_effect": 4,                  # mental ratings +/- at morale 100 / 0
    "familiarity_week": 2.5, "familiarity_match": 4.0, "oop_penalty": 0.25,
    "fatigue_recovery": 14, "training_load": 4,
    "empty_ground_penalty": 0.03,        # rating share lost by the home side at fill 0 (linear to fill 0.6)
    "user_squad_floor": 28,

    # ── staff / facilities / pitch ──
    "staff_wage_per_skill": 14,          # k per skill point per season
    "medical_effect": 0.04,              # injury length -4% per skill point above 10
    "fitness_effect": 0.6,               # extra weekly recovery per skill point above 10
    "track_cost": {"training": 600, "medical": 400, "academy": 450, "stadium": 1200},
    "facility_upkeep": 0.06,             # per season, share of what was spent
    "pitch_wear": 6, "pitch_wear_rain": 4, "pitch_wear_heavy": 8,
    "pitch_growth": [0.5, 1, 3, 6, 7, 5, 3, 2, 5, 5, 2, 0.5],   # health per week, Jan..Dec (north)
    "groundsman_effect": 0.06,

    # ── sponsors ──
    "sponsor_spots": {"shirt": 1600, "board_1": 340, "board_2": 340, "board_3": 340, "pitch_1": 340,
                      "pitch_2": 260, "pitch_3": 220, "pitch_4": 200, "pads": 240, "ball": 280},       # k a season at prestige 70
    "led_boards": 1.25,                  # LED boards: times the ad boards' price

    # ── board ──
    "board_win": 1.5, "board_loss": -1.5, "board_sack": 15,
    "board_streak": [1.0, 1.2, 1.5, 1.8, 2.0],      # times this for the 1st, 2nd... match of a run
    "job_chance": [5, 15, 25, 40, 50],   # % a week in a window that a club wants you, by winning run
    "job_bonus": [300, 800],             # what the new club adds to its funds for you

    # ── match goals, stories, staff, ground ──
    "goal_money": 30,                    # a sure goal pays this; a harder one up to 4 times
    "story_every": 24,                   # days at least between two stories
    "hospitality_cost": 0.09, "shop_cost": 450, "fans_cost": 550, "led_cost": 700,       # k (a seat; whole), +50 % a level
    "hybrid_cost": 900, "new_ground_cost": 0.55,         # k; k a seat

    "rich_wages": 0.2, "rich_wages_max": 0.25,       # your wage limit rises by this share of the funds; at most (of the limit)

    # ── transfers ──
    "patience": 3,                       # low offers a club listens to
    "rival_bid": 0.35, "rival_signs": 0.3,       # chance another club wants him too; that it signs him, a week
    "poach_week": 0.05,                  # chance a week (Feb-May) that a club signs one of your players out of contract
    "ai_buys": 0.4,                     # chance a week in a window that an AI club buys from another

    # ── Champions Cup prizes, k ──
    "cup": {"match": 60, "pool_win": 120, "knockout_win": 300, "champion": 1000},

    # ── World League (the stock game's world_league_config, rugby-sized) ──
    "wl": {
        "clubs_per_division": 8, "promote": 2,
        "price_scale": 0.9,
        # by division: the wage limit, TV money a season, prize money a win, share of the end-of-season prizes
        "cap": {"elite": 11000, "d1": 9200, "d2": 7700, "d3": 6500},
        "broadcast": {"elite": 2500, "d1": 2000, "d2": 1600, "d3": 1300},
        "win_money": {"elite": 200, "d1": 150, "d2": 110, "d3": 80},
        "prize_share": {"elite": 1.0, "d1": 0.7, "d2": 0.5, "d3": 0.35},
        "cup_win": 150, "cup_try": 10,
        "promoted": 10, "relegated": -20,    # job security
        "draft_gap": 1.5,                    # how much stronger each division starts than the one below
        "summer_gap": 1.2,                   # kept up by AI clubs' moves every summer
        "swaps_max": 14, "free_agent_pool": 200,
    },
}


def merged(saved):
    """`saved` (a career's frozen tuning) with any key it lacks taken from
    the defaults; its own values win, dicts merged a level down."""
    out = copy.deepcopy(DEFAULTS)
    for k, v in (saved or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = dict(out[k], **v)
        else:
            out[k] = v
    return out


def defaults_path(saves_dir):
    return os.path.join(saves_dir, "tuning.json")


def load_defaults(saves_dir) -> dict:
    out = copy.deepcopy(DEFAULTS)
    try:
        with open(defaults_path(saves_dir), encoding="utf-8") as fh:
            out.update(json.load(fh))
    except (OSError, ValueError):
        pass
    return out


def save_defaults(saves_dir, values: dict) -> None:
    os.makedirs(saves_dir, exist_ok=True)
    with open(defaults_path(saves_dir), "w", encoding="utf-8") as fh:
        json.dump(values, fh, indent=1)
