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
    "fee_last_year": 0.35,               # fee multiplier when only this season is left
    "broadcast": {"Top 14": 2500, "Premiership": 1600, "URC": 1500, "default": 1200},
    "merit_per_place": 120,              # extra distribution per place above last
    "title_prize": 1500, "final_prize": 600, "semi_prize": 250,
    "merch_per_popularity": 9,           # k per season per popularity point
    "travel_per_away": 25,
    "starting_cash_weeks": 12,           # cash at start = weeks of total running cost
    "board_overspend_tolerance": 0.05,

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
    "hospitality_per_head": 3.5,         # extra revenue per spectator from hospitality level 1
    "popularity_win": 0.6, "popularity_loss": -0.4, "popularity_title": 8, "popularity_price_gouge": -0.3,

    # ── venue rental ──
    "rental_fee_per_seat": 0.5,          # k per 1000 seats of venue capacity -> fixed fee (x capacity/1000)
    "rental_gate_share": 0.12,
    "rental_per_head_cost": 7.0,
    "rental_booking_weeks": 6,           # book at least this many weeks before the match
    "rental_deposit_share": 0.5,         # of the fixed fee, kept on cancellation
    "rental_distance_same_country": 0.75,
    "rental_distance_abroad": 0.35,
    "rental_novelty": 1.35,              # event pull of the first rental...
    "rental_novelty_decay": 0.7,         # ...multiplied by this for each previous one (halved back each season)
    "rental_event_weight": 1.6,          # casual "event" fans: base support x (novelty - 1 + big game x 1.5) x this
    "rental_big_game_weight": 1.5,
    "rental_logistics": 40,
    "empty_ground_penalty": 0.03,        # rating share lost by the home side at fill 0 (linear to fill 0.6)
    "marketing_step": 30,                # k per marketing push
    "marketing_effect": 0.08,            # demand +8% per push, halving each time

    # ── squad life ──
    "ai_wage_adjust": 0.05,              # AI clubs raise / cut their wage level by this when rich / in debt
    "progression_young": 2.5, "progression_peak": 0.6, "decline_physical": 1.6, "decline_skill": 0.7,
    "potential_pull": 0.18,
    "minutes_weight": 1.0,               # share of possible minutes scales the positive part
    "focus_bonus": 1.2,                  # rating points per season for the training focus group
    "coach_effect": 0.04,                # per coach skill point above 10: +4% positive progression
    "noise": 0.8,
    "retire_age": 34, "retire_age_max": 38,
    "youth_intake": 4, "youth_level": 64, "youth_potential": (75, 92),
    "rookie_scale": 0.55,                # rookie squads: rating = 40 + (r - 40) x scale
    "rookie_potential_bonus": 6,
    "anchor_blend": 0.5,                 # AI players blend toward the real next-season data
    "squad_min": 32, "squad_max": 46,
    "form_decay": 0.7, "form_scale": 0.6,
    "form_bonus": {"85": 4, "75": 2, "65": 1, "50": 0, "35": -2, "0": -4},
    "morale_drift": 1.0, "morale_win": 3, "morale_loss": -3, "morale_dropped": {"star": -4, "first": -2, "rotation": -1, "prospect": 0},
    "morale_effect": 4,                  # mental ratings +/- at morale 100 / 0
    "familiarity_week": 2.5, "familiarity_match": 4.0, "oop_penalty": 0.25,
    "fatigue_recovery": 14, "training_load": {"light": 0, "normal": 4, "hard": 9},
    "training_xp": {"light": 0.7, "normal": 1.0, "hard": 1.3},

    # ── staff / facilities / pitch ──
    "staff_wage_per_skill": 14,          # k per skill point per season
    "medical_effect": 0.04,              # injury length -4% per skill point above 10
    "fitness_effect": 0.6,               # extra weekly recovery per skill point above 10
    "facility_cost": {"training": 900, "medical": 600, "academy": 700, "drainage": 500, "irrigation": 300,
                      "heating": 1200, "lights": 400, "hospitality": 1500, "hybrid": 1400, "synthetic": 1000,
                      "expansion": 2500},
    "expansion_seats": 2500,
    "facility_upkeep": 0.06,             # per season, share of what was spent
    "pitch_wear": 6, "pitch_wear_rain": 4, "pitch_wear_heavy": 8,
    "pitch_growth": [0.5, 1, 3, 6, 7, 5, 3, 2, 5, 5, 2, 0.5],   # health per week, Jan..Dec (north)
    "groundsman_effect": 0.06,

    # ── sponsors ──
    "sponsor_slots": {"shirt": 1000, "kit_supplier": 550, "naming": 1200, "boards": 350, "pitch_logo": 280,
                      "pads": 110, "screen": 90},
    "sponsor_bonus_share": 0.35,         # share of an offer's value put in performance clauses

    # ── board ──
    "board_win": 1.5, "board_loss": -1.5, "board_sack": 15,
}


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
