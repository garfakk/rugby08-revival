# Career mode: plan

Status: proposal, nothing built. Written 2026-11-28 after reading the tournament engine, the match bridge, the backend dressing modules, the reR08 findings and a round of research on other management games.

---

## 1. What we start from

### 1.1 The stock game has no career mode

Stock Rugby 08 only has: quick match, competitions (`C*Loader` classes: World Cup, Six Nations, Super 12/14, Premiership...), a tournament save (`.tmt`), a roster save (`.ros`), a profile (`.pro`) and Challenge missions (`StoryMode` objectives, see `reR08/docs/findings/2026-07-12-storymode-objectives.md`). No money, no contracts, no market, no progression. The roster record has unidentified bytes that *might* be "wage/value" (reR08 finding on `CRugbyPlayer`), but nothing reads them. Everything in this plan is therefore mod-side; the game stays the match engine.

Two stock things are worth keeping in mind:

- **Form / Chemistry XML** (`Xml/Chemistry/*.xml`, loose-file overridable, extracted in `reR08/docs/findings/config/`): per-position form events (try +15, scrum won +4, red card -15...) turning into attribute bonuses (A+ = +7, D = -5), unit combinations (front row...) and key-man bonuses (captain +5% set-piece, goal kicker...). Its runtime application site is still unidentified (finding 2026-07-12), so we do form in the mod (stat modifier) and keep the XML as a later "chemistry" tuning surface.
- **Match result bytes** the mod can already read (`backend/match_memory.py`): per player tries, tackles, conversions/penalties made and attempted, drop goals, yellow/red cards, minutes, man of the match, injury flag; per team scrums/lineouts/ruck turnovers won and lost. That is *all* the game tells us per player. Performance-based progression has to live with it (see 6.3 for the optional DLL hook that gives more).

### 1.2 The mod already has most of a management engine

`src/frontend/app/tournament/` is an event-driven engine (no Qt) with a plugin pattern: `events.bus` (`match_completed`, `day_completed`...), `effects` registries (condition kinds, **stat modifiers**, availability rules, components), selection weights, JSON saves with `components` dicts so features never need a schema migration. Stat modifiers are applied to the ratings written into the game's roster (`bridge.side_lineup` -> `effective_record`), so anything we model reaches the match played in the game.

| Existing piece | Where | Career use |
|---|---|---|
| Fatigue (minutes -> level, recovery per matchday, -25% physical at 100, AI rotation) | `fatigue.py` | keep; recovery becomes weekly + fitness staff |
| Injuries (table, durations, `injury_duration` scale, concussion rule) | `injuries.py` | keep; rate/duration scaled by physio, pitch, fatigue |
| Bans, yellow accumulation | `discipline.py` | keep; morale feeds discipline |
| Conditions, availability rules | `conditions.py`, `effects.py` | contracts/transfer-listed/away on international duty become conditions |
| Stat modifiers + `MatchContext.position` | `effects.py` | form, morale, **out-of-position** (docstring already reserves it) |
| Selection weights, auto/AI select, lineups | `selection.py`, `lineups.py` | AI clubs use them; morale/form weights |
| `position_fit`, `POSITION_WEIGHTS`, unit ratings | `strength.py` | retraining, market valuation, "overall in slot" |
| Reputation per team (World Rugby points scale) | `reputation.py` | club prestige seed, sponsor appeal, attendance, board expectations |
| Simulator (class gap, home edge, calibrated) + realism test | `simulator.py`, `tests/test_tournament_realism.py` | AI results; extend the test to multi-season |
| Calendar with real dates, weather, roof, pitch choice | `calendar.py`, `weather.py` | season calendar, transfer windows, pitch condition |
| Reality mode (real scores/injuries/bans of a real edition) | `reality.py` | "Real tournament" mode |
| Custom tournament compiler (league / groups / cup, legs, play-offs, bonus points) | `custom.py` | fictional leagues, cups, promotion/relegation tables |
| Competition templates per edition (`data/competitions/*`), `seasonal`, participants per season | `formats.py` | real world calendar per season |
| Stats, news, trophy, per-fixture seeded RNG, undo snapshots | `stats.py`, `news.py`, `trophy.py`, `persistence.py` | reuse as is |
| Player data per season (`players.json`: 8 545 players, seasons 2007-2027, 24 ratings, 3 positions, birthdate (97%), nationality) | `data/players` | real start squads, age curves, potential anchors |
| Team data per season/variant (squad list, kits, stadium, category: Top 14, Premiership, URC, Super Rugby, nations...) | `data/teams` | clubs and national teams |
| `create_player`, `typical_season`, `level_overall`, `allocate_player_id` | `app/player_ops.py` | youth / fictional player generator |
| Team creation/editing ops | `app/team_ops.py` | fictional clubs |

### 1.3 Mod features that become career levers

| Feature | Where | Career lever |
|---|---|---|
| Ad boards from an image set (World Cup + Standard layouts) | `backend/adboards.py` | **sponsor boards** built from the signed sponsors' logos |
| Pitch logos: layout, count, size (`centre`, `side_a`, `side_b`) | `backend/pitch_logos.py` | **sponsor on the pitch** (centre logo = title sponsor or league logo) |
| Pads / posts / corner flags image sets | `backend/stadium_dressing.py` | **sponsor on post pads**, club colours on posts |
| Stadium giant screen painted per match | `backend/stadium_screen.py` | sponsor strip, scoreline graphic |
| Crowd size in 4 steps (full/busy/half/sparse), home/away colours, "quiet" mood | `backend/crowd.py` | **attendance is visible**: stands empty when demand is low |
| Own pitches (synthetic, hybrid), pitch stripes, `ProbabilityDirt` | `backend/pitches.py`, `pitch_stripes.py` | **pitch quality upgrade** (mud, injuries) |
| 42 custom stadiums with day/overcast/night/cold, closed roof | `data/stadiums` | stadium choice / move; no capacity field yet |
| Referee choice + strictness rules in the `.mis` | `backend/referee.py` | league-level referee profile (optional) |
| Kits: more than 2 per team, kit variants per edition | `shared/kit_files.py` | kit sets, sponsor chest logo, merch |
| Controller / CPU difficulty patches (`cpu_edge`, `legend`, `immortal`) | `app/difficulty.py` | career difficulty presets |
| Match harness (CPU vs CPU, winedbg, Xvfb) | memory notes | headless in-game checks of whatever we change |

---

## 2. Research: what other games do, and what we take

Short list of what is useful; sources at the bottom.

| Game | What it does well | What we take |
|---|---|---|
| **Football Manager** | Budgets (wages / transfers separate), matchday = attendance x price x capacity, winning raises attendance, expansions slow and expensive, overspending -> board pressure/embargo; staff by specialty (coaches per training area, physio, scouts); facilities (training, youth) drive progression; Dynamics: morale, happiness, playing time, training satisfaction | board + budget split, specialist coaches, facilities, playing-time promises, morale drivers |
| **Rugby Union Team Manager 3** | Separate payroll / transfer / ground budgets, executive board reacts, assistants/coaches/doctors/physios, upgradeable stadium/gym/paddock/track, youth discovery, scouts, negotiated sales | same, rugby-sized (it is the closest comparison; reviews are mixed, mostly about shallow match engine - ours is the real game) |
| **Motorsport Manager** | Sponsors in two kinds: fixed income and **bonus sponsors with performance targets**; lesson: never accept targets you cannot reach | sponsor contract = fixed part + bonus clauses; offers scale with prestige |
| **Madden franchise** | XP from weekly goals and in-game performance; coaching staff boosts XP; regression from age/injury, offseason progression | match performance and goals give XP, staff multiplier, age regression, progression at season end |
| **Rugby Challenge / Rugby 20 / Rugby 25** | Rugby 20 "My Squad" trains abilities with staff; Rugby 25 fans ask for sponsors, merch, ticket pricing, staff roles, scouts (wishlist = what players expect) | validates the scope |
| Real rugby economics | Salary caps (Premiership ~£6.4m base, up to ~£7.8m with credits; Top 14 ~€10.7-11m, club caps from 2026-27; URC ~£6-7m), marquee/"excluded" players, academy credits, home-grown rules; Top 14 clubs ~44% revenue from partnerships; transfers mostly free agency, fees rare; Top stars ~£600k-1m | salary cap per league, marquee slot, academy credits, revenue mix, free-agency-first market |
| Sports economics | Attendance driven by team success, star players, population, stadium age; ticket demand is inelastic at current prices; capacity censors demand (sell-outs hide true demand); small gains from variable pricing (~3%) | attendance model below |
| Football valuation | Value peaks late 20s, falls with age; remaining contract length is a top driver (last 12-18 months => big drop); position and role matter | market value model below |

---

## 3. Product shape

### 3.1 Career setup: three independent choices

1. **World**: *Real* (clubs, nations, competitions and calendar from the data pack) or *Fictional* (a generated world league, generated players, optionally real nations).
2. **Squads**: *Real squads* or *Rookie* (start with a low-rated, high-potential squad and level up; the world itself can be rookie too).
3. **Role**: *Club manager*, *National coach*, or *Both*.

"Real tournament" mode = World: Real with a chosen competition/season (e.g. Top 14 2024, Rugby World Cup 2023 with `reality` mode). It can be played as a single season or continue into later seasons.

Difficulty presets for the management layer (not the on-pitch difficulty, which stays the existing one): **Relaxed** (no finance failure, generous board), **Standard**, **Hardcore** (salary cap enforced strictly, injuries/morale harsher, sacking possible). Toggles live in the same options dict style as tournaments (`default_options`), expert-only depth where possible, per the editor UX preference (clean, concise, no hub screens).

### 3.2 The season loop

Weekly clock, driven by real dates (`calendar.assign_dates`):

```
pre-season (training camp, friendlies optional, transfer window)
  -> regular season: week by week
       each week: training focus -> team selection -> play/sim the match -> morale, form, fatigue, injuries, finance tick, news/inbox
       international windows: players called up leave (club) / are released to you (national coach)
       winter window
  -> play-offs / cups / continental competition (several competitions in the same season)
season end: honours, contracts expire, retirements, progression/regression, youth intake,
            board review, sponsor review, budget for next season, new season created
```

Hub = one dashboard with tabs reusing the tournament dashboard pattern (Home with next match + one primary action, Squad, Competition, Stats, News, then Club tabs: Training, Staff, Finance, Market, Stadium, Sponsors). Same shell, same motion/theme kit. Must fit the 1280x690 / 1000x640 targets.

### 3.3 Making management decisive

Rule: management must be able to swing results by about as much as reputation already does. In the simulator the class gap is `0.45 x reputation difference` rating points (10 reputation points = 4.5 rating points). Target: a well-run club vs a badly-run club of equal start differ by **~5-7 rating points** after 3 seasons, via:

1. **Talent**: budget, cap and market skill buy better players (largest lever, as in real rugby).
2. **Development**: staff + facilities + playing time + training focus -> +/-1 to 3 rating points per player per season relative to default.
3. **Availability**: physio/doctor/fitness + pitch + rotation -> fewer and shorter injuries, lower fatigue (existing hooks).
4. **Morale & form**: up to about +/-3 points on mental and form-sensitive ratings, plus more cards and transfer requests when unhappy.
5. **Cohesion**: new-signing integration (games together), stable front row, captain/leaders.
6. **Money loops**: results -> popularity -> attendance/sponsors -> money -> talent. Snowball is damped by salary cap, wage inflation, ageing and diminishing returns, so a bad run is recoverable and a good run is not a lock.

A balance harness (section 8) enforces this numerically.

---

## 4. Systems design

All new state goes in `components` (player / team / career), all reactions through the event bus, as the engine's docstring asks. New code under `src/frontend/app/career/`, screens under `src/frontend/screens/career/`.

### 4.1 Structure: Career container above Tournament

- `Career` (save): id, setup choices, seed, current date, `players` (single authoritative store), `clubs`, `staff pool`, `market`, `seasons` (current + compact history), `honours`, `inbox`, `finance ledger`.
- A season = a **list of `Tournament` objects** (league, cup, European cup, internationals...) created from templates by the existing `engine.create_tournament`. Needed engine changes (small, additive):
  1. `create_tournament(..., roster=...)`: take players from the career's store instead of building `PlayerState` from the data pack; **share the same `PlayerState` objects across the season's tournaments** so injuries, bans, fatigue and morale are one truth. Save: the career stores players once, tournaments store references.
  2. A **calendar driver**: next human fixture = earliest unplayed *date* across all of the season's tournaments (fixtures already carry ISO dates); AI fixtures before it are simulated first (`simulate_earlier` already does this inside one tournament).
  3. New events on the bus: `week_advanced`, `window_opened/closed`, `season_started`, `season_ended`. `fatigue._recover` moves from `day_completed` (per tournament) to `week_advanced` (per career), otherwise a player in two competitions recovers twice.
  4. Condition ticking per team match already works across competitions once players are shared.
- Persistence: career file + one file per finished season (archive: tables, results, stats, honours) so the live save stays small; `json.dumps` one-shot (per memory notes); weekly autosave; undo snapshot of the last match as the tournament mode does.
- Data pack independence: like tournaments, the career snapshots player records and templates (`data_version`), so a data update never changes a running career. New real data (a later season) can be offered at season rollover (see 5.3).

### 4.2 Players: contracts, value, wages, age

New per-player component `career`:

```
{ "age"/"born", "contract": {"club", "wage", "start", "end", "release_fee", "role": star|first|rotation|prospect, "promise": ...},
  "potential": hidden 40..99, "form": 0..99, "morale": 0..100, "xp": {group: n},
  "positions": {pos: familiarity 0..100}, "listed": bool, "retire_year" ... }
```

- **Age** from `birthdate` (97% have one; the rest get an age by typical-career guess from first/last season in data).
- **Overall** = `strength.slot_rating` / `ratings.position_overall` at his best position (already exists, labelled as an estimate in the UI).
- **Wage** (annual, league-scaled): `wage = w_floor * exp(k * (overall - 50) / 10) * age_mult * position_mult * league_mult`, rounded to realistic steps; fly-half/back-row premium, hooker discount (RugbyPass: 10 best paid position, hooker worst). League multiplier so Top 14 > Premiership > URC > Super Rugby > rest. Calibrated so that the **sum of a league's squads sits near its cap** (Premiership ~£6.4m + credits, Top 14 ~€11m) and the best players are around £0.6-1m. All numbers labelled estimates (real wages are not public).
- **Market value / fee**: rugby has few transfer fees; most moves are at contract end. So: free agent (expiring contract) costs only wage + signing bonus + agent fee; a player under contract costs `release_fee = annual_wage x years_left x age_factor x demand_factor`, with a steep drop in the last 12-18 months (research). Age factor peaks 25-29, falls hard after 32. Marquee/international-qualified players carry a premium in leagues with qualification rules (Top 14 JIFF-style). Selling gives the same formula; AI buyers bid by need and budget.
- **Negotiation** (renewals and signings): asking wage vs offer, acceptance chance from morale, playing-time promise, club ambition (prestige/results), contract length wanted (young prospects want length, veterans 1 year), agent. No mini-game: three outcomes (accept / counter / refuse) with a visible reason.
- **Rules per league** (data in the template, like `discipline` rules): salary cap + credits (academy/home-grown, long-term injury relief), marquee slots, squad size limits, foreign-player quota, international release windows. Over cap = cannot register signings (Hardcore: fines/points deduction like real Premiership breaches).
- **Squad status/role promises** (star / first team / rotation / prospect) feed morale (playing time vs promise), as in FM.

### 4.3 Progression (and regression)

Season-end development plus a small in-season "XP tick" so a player visibly improves in the squad screen during the year.

Inputs per player: age curve by rating group, `potential`, playing time (minutes), **performance** (match lines), training focus, coaches (per group), facilities, injuries, morale.

- **Age curve by group** (physical peaks ~24-27 and declines from ~30; skill/set-piece/kicking/mental keep rising to ~30+, then flat; props/locks/hookers age later than wingers). Base delta per season, then multiplied by (potential gap) for young players and by regression for old ones; injuries (long) cost physical points.
- **Performance XP** from what the game reports: tries -> attack/speed group, tackles -> tackling/defence, goal kicks made/attempted -> goal_kicking, scrums/lineouts/ruck turnovers won (team-level, split among the relevant positions) -> set-piece ratings, MOTM -> bonus XP, cards -> discipline penalty, minutes -> general experience. With only these counters, the mapping is coarse by design; per-player carries/passes/metres would need the optional DLL hook (6.3).
- **Training focus**: each player picks one rating group (`ratings.GROUPS`: Attack, Defence, Mental, Physical, Kicking, Set piece) + team intensity slider (intensity raises XP and fatigue/injury risk). Coaches matter by group: forwards coach -> set piece/rucking, backs coach -> attack/handling/passing, kicking coach -> kicking group, defence coach -> tackling/defence, S&C -> physical/fitness.
- **Applied** by changing `PlayerState.base` ratings at season end (and a smaller monthly tick), always clamped 1..99 and logged ("+3 tackling, +2 rucking") for the UI; the data-pack record is untouched.
- **Real-data anchor** (real world only): for AI players, when the data pack has the *next* real season, blend our progressed ratings toward it (e.g. 50/50) so the world drifts with reality; users' own players are never overwritten. See 5.3.

### 4.4 Morale, form, fatigue

- **Fatigue**: keep the existing model (minutes -> level, recovery, physical modifier, injury risk, AI rotation). Changes: recovery per **week** (not per matchday), fitness coach and facilities add recovery, training intensity adds load, international duty adds load.
- **Form** (0-99, per player): moves with match events using the stock `Form.xml` idea (try, goal, missed kick, scrum/lineout/turnover won, cards) mapped from our result lines; grade -> stat modifier (A+ +4 ... D -4 on position-relevant ratings; smaller than stock's +7/-5 because we stack it with morale). It decays toward neutral.
- **Morale** (0-100, per player) + **team spirit**: drivers = playing time vs role promise, results, win/loss streaks, contract fairness vs squad peers, recent signings/sales, injuries and return, training load, captain/leaders, club ambition vs facilities, personal events (new contract, transfer rejected, call-up). Effects: stat modifier on mental/discipline ratings (consistency, temperament, aggression, discipline), cards more likely, transfer request / refusal to renew when low, ± AI selection weight (the engine already supports selection weights), and a team spirit modifier on set-piece and defence units.
- **Pre-match talk**: optional three-choice talk before the game (calm / fire up / protect) that nudges team morale; the game itself cannot do half-time talks (external), so none.
- **Chemistry / cohesion**: games played together per unit (front row, half-backs, centre pairing, back three) raise a small bonus; new signings start low; fits the stock Combinations idea without touching the XML.

### 4.5 Positions: assigning a new position

Today `position1..3` are static data and `position_fit` is a static table. New mechanism:

- Per-player **familiarity** per position (0-100). Starting values: position1 = 100, position2/3 = 85/75 (existing 0.95 rank penalty), same-group = 80.
- **Retrain**: pick a target position from the *learnable* set (the `_GROUP_FIT` pairs: prop<->hooker, lock<->back row, scrum half<->fly half, fly half<->centre, centre<->back three, winger<->full back; forwards <-> backs not allowed). Familiarity grows per week of training (faster with the right coach, younger player, suiting ratings: e.g. a hooker needs `hooking` and `lineout`) and per 80 minutes played there, cap by suitability.
- **Thresholds**: >=60 playable with reduced penalty; >=85 listed as `position2`; player can be set as `position1` (swap) when >=95. Writes `position2/3` in the career snapshot, which the existing selection/UI already read.
- **Out-of-position penalty**: a registered stat modifier reading `MatchContext.position` vs familiarity (the hook the engine already reserves) lowers the position-relevant ratings by `(1 - fit)`, so the game's roster feels it. Selection UI keeps its orange "out of position" shirt.
- Side effects: morale up for a player who asked to switch and got it; down if forced out of position long-term.

### 4.6 Staff

Relevant: **yes**, but eight roles with a visible effect each, not FM's thirty.

| Role | Effect (existing hook) |
|---|---|
| Head coach | team-wide XP multiplier, cohesion, morale from tactics/"man-management"; board sees him |
| Forwards coach / Backs coach | XP by group; set-piece and attack unit bonus |
| Kicking & defence specialist (one or two hires) | kicking group XP; tackling XP |
| Fitness / S&C | fatigue recovery, fitness/physical XP, injury rate |
| Physio + doctor | injury duration scale (`injury_duration`), return from injury, long-term cap relief |
| Analyst + scout | scouting accuracy and reach (market ratings shown as ranges until scouted), opposition preview (win probability, weak units) |
| Groundsman | **pitch condition** (less mud, fewer injuries; unlocks hybrid/synthetic upgrades) |
| Commercial manager | sponsor offers (quantity, value), merchandising, ticket price advice |
| Academy director | youth intake quality and size |

Each staff member: skill 1-20 (shown as stars), specialty, age, wage, contract, reputation; hired from a market pool; better ones want better clubs. Staff budget is a line in the finances. Fired/resigned staff leave a gap the AI fills.

### 4.7 Finance

Annual budget agreed with the board at season start, split in three like RUTM3/FM: **wages (payroll)**, **transfers**, **infrastructure**. Ledger per week.

Revenue: matchday (tickets, hospitality, catering), **sponsorship** (4.8), broadcasting/league distribution (by league and finishing position), competition prize money (cups, Europe), merchandising (popularity, kit changes), player sales, owner/benefactor top-up in Relaxed.

Costs: player wages, staff wages, facility maintenance and construction, travel (distance between club cities; long for Super Rugby), academy, agent and signing fees, taxes/levies, cap penalties.

Board: confidence meter (results vs objectives, finances, development of youth, cap compliance), season objectives set at the start (finish top X, qualify for Europe, reach the cup quarter-final, make a profit, develop N academy players). Low confidence -> budget cut, then dismissal (Hardcore). In Relaxed mode the board only advises. Nations: no wages; union budget with match fees, broadcast, sponsors, small staff, a development fund.

Real numbers per league (cap, average revenue mix: partnerships ~44% in the Top 14; matchday heavy in the Premiership) live in data files, flagged as estimates.

### 4.8 Sponsors

**Sponsor catalog**: fictional brands by default (no trademark issues; logos made by a generator or by the community pack), with categories and exclusivity per slot. Users can drop their own logo images in a folder to add sponsors (the mod already treats images as data: ads sets, pads, pitch logos).

**Slots** (each maps to an existing in-game surface):

| Slot | In game | Backend |
|---|---|---|
| Kit chest sponsor | shirt texture (needs a per-kit anchor rectangle; later) | kit files |
| Kit supplier | merch revenue, kit style choice | data |
| Stadium naming | frontend name, screen | `stadium_screen.py` |
| Ad boards (n panels) | sponsor logos around the pitch | `adboards.py` (image set -> both layouts) |
| Pitch logo | centre / 22 m logos (title sponsor, league logo) | `pitch_logos.py` + stadium `"pitch_logos"` |
| Post pads | sponsor on the pads | `stadium_dressing.py` |
| Giant screen | sponsor strip | `stadium_screen.py` |
| League/competition sponsor | tournament branding, not ours | `competition_branding.py` |

**Deal shape** (Motorsport Manager lesson): `fixed per season` + `bonus clauses` (win, try bonus, league position, cup round, clean sheet...) + `duration 1-4 seasons` + exclusivity + exit clause. Offers come from the sponsor pool, filtered and valued by **prestige** (reputation + recent results + stars + stadium TV exposure + popularity), commercial manager skill and market size. Sponsors can leave after relegation or a scandal (many red cards), and come back bigger after a title. More slots sold = more revenue but also **fan happiness cost** for aggressive commercialisation (optional tension). The user sees them in game because the per-match asset builders already take image sets; the career writes the sponsor images into a per-career ad set before the match is built.

### 4.9 Stadium, attendance, tickets

**Data gap**: the 42 stadiums and the stock grounds have no capacity. Add `capacity`, `tier`, `roof`, `age` to stadium JSON (seeded from public figures for the grounds we have, estimated otherwise).

**Attendance model** (per home match):

```
demand = base_support(club popularity, city size)
       * form_factor(recent results, table position, trend)
       * opponent_factor(opponent reputation, derby/rivalry, stars playing)
       * competition_factor(league < cup < knockout < final)
       * price_factor((price / reference)^-e),  e ~ 0.4-0.7  (inelastic near the reference, drops faster well above it)
       * schedule_factor(weekday, kick-off slot, school holidays)
       * weather_factor(forecast: rain/snow/cold, roof closed = bonus)
       * comfort_factor(stadium quality, facilities, pitch)
attendance = min(capacity, demand)
```

Capacity censors demand (sell-outs hide true demand): UI shows "turned away" figures and suggests a price increase. Popularity is a slow exponential moving average of results, silverware, star signings and ticket fairness; it feeds merchandising and sponsors too. Ticket prices: three levers (general, premium/hospitality, season-ticket share) with a "fan happiness" effect for gouging. The pre-match crowd option maps `attendance/capacity` -> `crowd_size` (`full >=85%`, `busy >=60%`, `half >=35%`, `sparse` below) and `quiet` mood when fan morale is low; `crowd_colours` on for clubs with strong support. Needs the crowd option to be set per match in the match config (it already is: `cfg.crowd_size`, `crowd_colours`, `crowd_mood`).

**Stadium customisation** (two kinds):

- *Functional* (money, time, board approval): capacity expansions in stages (construction takes seasons, partial capacity during works), hospitality boxes, club shop/fan zone, floodlights/roof (closed-roof environments exist), pitch surface (grass -> hybrid -> synthetic, using the mod's own pitches), drainage, training ground, academy facilities.
- *Visual* (free or cheap, unlockable by prestige): pads and posts sets, ad boards (via sponsors), pitch logos layout, **mowing stripes**, crowd colours, banners, kit choice, a custom screen graphic. These write into a **career-scoped overlay** (like `user_edits`, not the global edits), so career choices never leak into quick match.
- Moving to a different ground for good: choose among stadiums in the data pack with a long lease/construction cost and capacity; the stadium editor's `dressing` JSON is reused. A permanent move is a board decision with a fan-happiness hit (season-ticket holders lose their home).

#### 4.9.1 Renting a bigger ground (delocalisation)

Real precedents: Stade Francais at the Stade de France, Racing 92 at La Defense Arena, Leinster at the Aviva, Harlequins' Big Game at Twickenham, Toulouse/Bordeaux marquee fixtures in football stadiums. It pays only when demand really exceeds the home capacity, which is exactly the trap, so the mechanism is built to punish wishful thinking.

**What the user can do**: for any home fixture, book a *host venue* from the stadiums in the data pack (capacity, tier, roof, pitch type, city and distance known). Options: single match, a package of N matches (cheaper per match, more risk), or a season ground-share.

**Cost side (all known at booking)**
- Fixed hire fee by venue tier and date (finals-week and weekend premium).
- Variable: venue share of gate (8-15%), stewarding/security/safety cost **per attendee**, cleaning, broadcast and pitch-reinstatement fees.
- Minimum guarantee: pay the fee even if the match is moved or the crowd is small; deposit non-refundable inside N weeks of kick-off (booking window is fixed, e.g. 8-10 weeks ahead, so you cannot see the result of the previous match before you commit).
- Travel/logistics: the club's own move (team, staff, kit) and a bigger operations bill.
- Catering/hospitality: split with the venue (you keep a smaller share than at home) and hospitality uptake depends on the commercial manager.
- The host venue owns its ad boards and pitch surround: **your sponsors may not appear** (sponsor exposure bonus clauses are not paid, or only partially, for matches away from your ground); you can negotiate a boards share at higher fee.

**Demand side (what makes it risky)**
- Demand is *not* home demand scaled up: `demand_away_venue = home_demand x distance_factor x event_factor x price_factor x comfort_factor` with `distance_factor` decaying with km to the home fan base, `event_factor` = the one-off "big game" pull (opponent reputation, rivalry, final-like stakes, a star, kick-off slot) that **decays with each repeat** (novelty fades; fans see the tenth rental as a normal match), and season-ticket holders only partly follow.
- Walk-up and casual demand react to weather (outdoor, no roof) and to price more than loyal fans do.
- A match in a 50 000-seat ground with 12 000 people is visibly empty (crowd `sparse`), **atmosphere and home advantage fall with the fill ratio** (simulator `HOME_ADVANTAGE` x fill-ratio curve; crowd mood "quiet"; morale of home players dips on a deserted ground) and the club's popularity takes a hit ("embarrassing turnout" news).
- Ticket price is the main lever and is locked when sales open: set too high, it stays empty; too low, you sell out and leave money behind.

**Management tools that force good decisions**
- A **forecast panel** before booking: expected attendance with a band (pessimistic / expected / optimistic), revenue, cost, **break-even attendance** and the probability of a loss. The band's width shrinks with the analyst and commercial manager's skill and with data from past rentals (club learns its own drawing power). The forecast is intentionally imperfect, never a promise.
- Presale tracking as the date nears (sold vs target), with levers that cost money: marketing push, price cut, group offers, "bring a friend" and sponsor/community ticket blocks (which fill seats but give fan-happiness and revenue penalties if overused).
- Availability: the venue's own calendar (football, concerts, other tenants) blocks dates; popular dates and finals weeks go to the bidder with the best prestige/pay; fixtures are scheduled by the competition, so you may have to ask for a date change that costs relationship points with the league.
- Pitch: a shared/worn pitch lowers pitch quality and raises injury risk (a venue's pitch condition decays with other events); your groundsman cannot fix a pitch you do not own.
- League and cup rules: some competitions do not allow a home match to move, some require a minimum capacity or a neutral ground for semi-finals/finals (handled by the existing `venue`/`knockout_venue` template fields).
- Overspending: venue cost lines go in the **infrastructure** budget; a rental that leaves a hole triggers a board warning, then a budget cut for next season (Standard) or sanctions (Hardcore). In Relaxed the board only notes it.

**Profit logic (so it is a real trade-off)**

```
profit = gate_net + hospitality_net + merchandising_on_the_day + sponsor_bonus_clauses_won
         - hire_fee - venue_share - per_attendee_cost - logistics
break_even_attendance = (hire_fee + logistics) / (net_revenue_per_head - cost_per_head)
```

A sold-out 15 000 home ground can beat 40 000 empty seats at a big venue, so the "bigger = better" instinct loses money unless demand is genuinely there. The upside is real when it is: marquee fixtures (derbies, Europe knockout, a title decider), sponsor exposure and growth in popularity (a big-crowd match raises popularity and reputation, which feeds sponsors), and relief when the home ground is under construction.

**In the game**: `fixture.stadium_id` and `scheduler.assign_stadiums` already pick the ground per fixture, so the rental just sets the fixture's stadium and the crowd option from `attendance / venue capacity`. The weather/roof/pitch pickers (`weather.py`, `pitches.py`) already run per stadium.

### 4.10 Market

- **Pools**: free agents (expiring contracts of all clubs, retired-and-returned, unsigned youth), players under contract (release fee), loans (optional), academy graduates, scouted youth.
- **Windows**: summer (long) and winter (short) windows; free agents can be agreed 6 months before expiry (pre-contract) as in Top 14/Premiership practice.
- **Fog of war**: ratings of unscouted players shown as a range (width from scout skill and distance), potential only as stars/"high/low", full reveal after a scouting report.
- **AI clubs**: each AI club runs a light manager agent: needs by position and age, budget and cap, re-sign / release / sell / buy, youth promotion. Same rules as the user; no free money. Realistic prices come from the formula in 4.2; AI bids are +/- noise around value, influenced by need and prestige of the buyer.
- **Player behaviour**: refuse a move to a lesser club, ask for more playing time, request transfers, retire (age and rating), cap-qualified players tied to nations.
- **Filters** reuse the player list components (positions, nationality, age, overall in slot).

### 4.11 International team management

Mode "National coach" (or "Both": club manager who is also the national coach, with the conflict: club release windows, fatigue, morale of players who are away).

- Eligible pool = players with the nation's `nationality` in the career world (data has it for ~90%; the rest default to their team's country); eligibility rules (residency, "Both nationalities" optional later).
- Call-ups before each window (autumn tests, Six Nations, Rugby Championship, Nations Championship 2026 template exists, RWC cycle, Lions tour templates exist). Club coach sees "away on international duty" as a condition; injuries on duty hit the club.
- Union finance is small (no wages); focus is selection, cohesion (games together), caps (morale), development (U20 / A-team), pathway to world rankings (reputation from results on the rankings-points scale already in `reputation.py`).
- Nations are in the data pack (24 "international" teams), so this is mostly the same squad + selection UI with a different pool and no market.

### 4.12 Immersion: the players' look follows the story

Principle: the career state changes what the players *wear*, so the user sees the season on the pitch without opening a screen. All of it is a **per-match overlay** on the player's appearance (never written to the data pack or the user's edits), applied where the match is built, deterministic per fixture so a replay or reload looks the same.

**What already exists**
- Player appearance = `skin_tone`, `skin`, `skin_overlay` (layer images, bottom first: `players/baselayers/baselayer_<top|bottom>_[brand_]<colour>.png`, `players/straps/*`, tattoos), `gloves`, `socks`, wrist/tight/finger tape, `headgear`, `boot_style` (`app/appearance.py`). 22 baselayers (white, black, greys, six Canterbury colours incl. pink), 22 straps (knee, above/below knee, elbow, arm, wrist variants, left/right), 3 gloves.
- `game_files_processor` gives **each of the 44 players his own skin slot** and composites the layers in memory, so any player can carry any layers; the cost is build time per layer.
- `weather.forecast()` already computes `baselayers` (share of players who would wear one: 70% at <=4 C, 45% <=8, 20% <=12) and `gloves` (25% at <=2 C), but nothing applies them yet (bridge docstring: "only the ones set on the players").
- Rule written in `appearance.py`: anything that dresses players automatically (weather, team rules) leaves a player who has his own baselayer/gloves as he is and only adds to those who have none, baselayers under their straps.
- `injuries.py` already knows the injury *type* ("pulled hamstring", "twisted ankle", "sprained knee", "dislocated shoulder", "broken thumb", "concussion", "torn ACL"...).

**New hook**: a registry next to the stat modifiers in `effects.py`, `register_look_modifier(name, fn(t, player, look, ctx))`, applied in `bridge.side_lineup` after `effective_record`. A look modifier edits the transient `skin_overlay`, `gloves`, `headgear`, tape fields of that match's record. State for them lives in a player `look` component.

**1. Winter wear (baselayers, gloves)**
- Uses the forecast's shares, turned into a seeded per-player roll: the share is the chance a player with none wears one. Personal traits shift it: players from warm countries (Fiji, Samoa, Tonga, South Africa, Argentina, Pacific/Southern nations) wear more, forwards less, wingers/full backs more, a player who came back from injury more. A cold-weather decision is also a **team policy** (a staff/kit-manager rule: "all wear black", "free choice") so a whole side can look coordinated, as real teams do.
- Colour: auto-picked from the team's kit colours (`crowd.kit_colours` already extracts the main colour of a kit) to the nearest of the shipped colours (white, black, grey, marine, red, cyan, pink...). Top layer on arms (long sleeves under the jersey); bottom layer when it is very cold or for thighs/knees.
- Gloves from the forecast (<=2 C, snow, heavy wet for handlers/backs).
- Snow and a closed-roof stadium behave naturally: no layers indoors.
- This part is independent of the career and can ship with the **tournament mode** first: it is the cheapest immersion win.

**2. Straps after injuries (and after long ones, for good)**
- A new `look` entry is created when an injury ends: `{"layer": image, "side": left|right, "matches_left": n}`, with the body part chosen from the injury type: hamstring/thigh -> `above_knee_*`, calf/ankle -> `below_knee_*`, sprained knee -> `knee_*`, shoulder -> `arm_*` (or `elbow_*`), thumb/wrist -> `wrist_*` and the finger-tape field, cracked ribs -> a bottom baselayer top, concussion -> the `headgear` field (scrum cap) for the rest of the season. A knock that cost nothing adds nothing.
- Side is random once and **stored**, so he wears the same strap for the whole recovery, and the right one on the right leg.
- Lifetime: `n = matches missed + 2..4` (the strap is worn "to be safe" while fatigue/form catch up), fades out; a torn ACL leaves a permanent knee strap, a "scar" on his career look. A veteran with many injuries slowly accumulates straps, as real ones do.
- Link to existing mechanics: the `returning.py` slot-memory and a small morale/confidence dip while he wears it; the squad screen shows a strap icon ("returning from injury, 2 matches of caution"); news "back with a heavily strapped knee".
- Staff effect: a better physio shortens the period; strapping is always cosmetic (the injury effect is the modifier already in the engine).
- Only adds layers; a player who set his own straps/tattoos keeps them, injury straps go on top of the baselayer and below tattoos' order is kept by the `skin_overlay` list order.

**3. National selection look (custom baselayer, kit identity)**
- When a player takes the field for a nation (international fixtures in the national-coach role, or the user's club players called up in "both hats"), his look is switched to the **team's uniform policy**: a national baselayer in the nation's colours (e.g. black for New Zealand, green for Ireland, navy-and-red for France), plus the nation's strap/tape colours and optional crest on the forearm/collar area where the baselayer is visible.
- Needs **generated baselayer images**: a tool (`career/looks.py`, built on `composite_baselayers_on_image` and the 512x256 skin UV) that tints the shipped white baselayer by the team's kit colours (two-colour sleeve, trim band, optional small crest from the team's `logos.small`), cached under the mod data folder (`players/baselayers/generated/<team>_<season>.png`, because `appearance.exists` only looks inside mod data). One image per team and per kit, regenerated when the kit changes.
- Same mechanism for clubs: the team's own baselayer in club colours when "club uniform" is on, so a fictional league's clubs look distinct without hand-made art.
- Special **themed rounds** (calendar events, sponsor-linked): e.g. pink baselayers (`canterbury_pink` ships), remembrance, heritage and charity kits; limited-edition kit sets sell as merchandising (a small revenue event) and trigger news.
- Players keep a baselayer set by hand in the editor unless the user chooses "team uniform overrides" (an option).

**4. Other cheap immersion that reuses what exists**
- **Kit evolution across seasons**: teams already carry kit sets per season/edition (`kits_2023`, `kits_2024`, ...) and `variant`s; career rollover picks the new season's kit where the data has it, else keeps the last and (fictional clubs) regenerates a new design every two seasons, with a supplier change event.
- **Career tattoos**: the tattoo editor and store exist; a player may get a new tattoo after a defining moment (first cap, a World Cup, a long-term deal), capped at one per N years, persisted into his career record.
- **Boots and gear deals**: a boot-brand deal for stars (boots image set exists) shown on the pitch; starts with a few sets and can be extended by community art.
- **Socks up/down, headgear on props/locks** by age and personal preference, stable per player.
- **Captain and leaders**: captain/vice already live in the roster roles; the squad screen and news mention them; an armband needs a new texture overlay (optional, later).
- **Stadium and pitch story**: crowd colours follow the home kit (`crowd_colours`), pitch stripes by groundsman skill, banners and trophy cabinet text after titles.
- **Commentary memory** (stretch): the commentary-clip system (`name calls ~1/20 min`) could add "returning from a knee injury" or "captain's 50th cap" lines if clips are recorded.

**Constraints to verify in the game**: each extra layer costs build time (cap at ~3 layers per player; check a full 44-player build on a slow PC, per the `aems` slow-CPU note); `headgear` accepted values and models (the field exists but is empty in the whole player data); layer order and transparency of strap + baselayer + tattoo stacks; custom generated skins vs the 512x256 UV edges; any missing image must be skipped silently (the builder already logs and drops it).

---

## 5. World modes

### 5.1 Real world

- Start: pick a season (2008-2027 depending on team coverage), a club (or nation), see its squad as of that season (the existing season picker `variants.pick_season` falls back to the closest season the team has).
- Calendar per season from the competition templates (`data/competitions/*`, `seasonal`, participants per season). A club plays: its league (+ play-offs), its domestic/continental cup(s) if the template has them for that club, national windows.
- Real-tournament mode = the same but locked to one edition with `reality` on (real scores, injuries, bans for AI-vs-AI fixtures; only the user's results diverge).

### 5.2 Fictional world league

- Generator: N clubs (default 12-16 in the top tier, optional 2 tiers with promotion/relegation), names/cities/colours/crests, a stadium from the mod's 42 (capacities tiered by club size), kits from the existing kit templates recoloured (needs a small tool; the shipped kits are textures), banner/logo generator, per-club reputation/popularity.
- Player generator on top of `player_ops.create_player`/`typical_season`: names by country list, ages, positions with realistic squad composition (34 players per club), faces and skin tones from the existing head pool and scan notes, ratings from `level_overall` distributions per tier, potential distribution, birthdate.
- Competitions compiled with `tournament.custom.compile_template` (league + play-offs, cup, continental cup), points rules presets already exist.
- New entities are registered in the in-memory `DataStore` for the career (the match builder needs the team in `ds` for kits, logos, banners) and persisted in the career save dir, not in the global data pack. **Needs a short investigation**: how the DataStore overlay (`user_edits`, `mod_overlay`) can host per-career teams without touching the user's edits.
- Growing the world: yearly retirement + youth intake keep rosters stable; clubs merge/fold optional later.

### 5.3 Handling missing seasons (the multi-season rule)

The data is sparse: players have records in a handful of seasons (2018-2024 dense, 2008-2010 and 2016-2017 partial, 2011-2015 almost empty, 2025-2027 partial).

Design rule: **the career owns the world after day one.** Real data is a *starting snapshot* and an optional *anchor*, never a hard dependency.

| Situation | Handling |
|---|---|
| Start season has no data for a team | closest season (`pick_season`), same as tournaments; show the actual season used |
| Player has no record in the target season | take his latest earlier record, age-adjust with the age curve; if none earlier, take the nearest later and regress backwards (flagged "estimated") |
| Next season exists in data for an AI player | blend toward it (default 50%, option 0-100%) so reality keeps pulling the world; never applied to the user's players |
| Next season exists as a **team** squad list | option "real transfers": AI clubs re-seed their squad from the real list where the player exists in our world; the user's signings and contracts are respected |
| Season missing for a team entirely | carry the previous squad, apply progression, backfill positions from youth/free agents |
| Competition missing for the season | nearest edition of the template (as tournaments), or the generic template for the category |
| Player retires / not in any later data | age + rating rule retires him; academy replacements keep 34 per squad |
| Data pack updated mid-career | career is frozen at its snapshot; optional "import new real season" at rollover shows what it would change (the data-update flow already stages and previews) |
| User skips a year (sim a season) | full headless season: every competition simulated with the same engine (`simulate_to_end`), AI managers run windows, progression and finances apply |

---

## 6. Technical plan

### 6.1 Code layout

```
src/frontend/app/career/
  model.py         Career, SeasonRecord (dataclasses <-> JSON, components pattern)
  session.py       like tournament session: new/load/save/undo, advance week, play/sim match
  calendar.py      multi-tournament driver, windows, season rollover
  rollover.py      progression, retirement, intake, contracts, board review, new season
  players/         age_curve.py, progression.py, form.py, morale.py, positions.py, valuation.py, generator.py
  club/            finance.py, board.py, staff.py, facilities.py, sponsors.py, attendance.py, stadium.py
  market/          pool.py, negotiation.py, ai_manager.py, scouting.py
  international.py
  world/           real.py, fictional.py (club/league generator), anchor.py (data blending, missing seasons)
src/frontend/screens/career/   hub, setup wizard, tabs (squad, training, staff, finance, market, stadium, sponsors, club)
data/career/      leagues rules (cap, credits, revenue mix), sponsor catalog, name lists, age curves, stadium capacities, staff names
tests/unit/test_career_*.py ; tests/test_career_balance.py (multi-season harness)
```

Reuse of the tournament package is by import; new engine hooks (shared players, new events, calendar driver) are the only edits to `app/tournament`.

### 6.2 Save/versioning

`Career.schema_version`, `MIGRATIONS` like persistence.py; additive features in `components`. Per-season archive files. Prematch snapshot like tournaments for crash resume. Deterministic RNG: `random.Random(f"{seed}:{week}:{purpose}")` so reloading a week gives the same offers/injuries (anti save-scum, consistent with fixtures).

### 6.3 Game side (optional, "I can also develop new features")

- **Per-player match counters** (carries, metres, passes, offloads, turnovers won/conceded, penalties conceded, lineout throws/catches): the stock form-event dispatcher (`0x5C8D30`, GEVENT `0xC0`; reR08 finding 2026-07-12) already builds typed events for try/goal/miss/drop goal/scrum/lineout/ruck turnover/cards. Hooking it in the DLL and writing counters into spare record bytes (or a side buffer the handler reads) would give per-player scrum/lineout/turnover credit. More would need new hooks (carries/passes). Research task, not a blocker: phase 1-3 work with what the game already reports.
- **Sponsor visibility** needs nothing new: ad sets, pitch logos, pads, screen are already per-match.
- **Kit sponsor logos**: composite a logo onto the kit textures per match (kit PNG/WEBP -> game files). Needs an anchor rect per kit; a small tool in the team editor can store it.
- **Stadium capacity visual**: cap by `crowd_size` steps (4 levels). More levels would mean changing the removal share in `crowd.py` (continuous `SIZES`), easy.
- **Match-day weather/pitch condition** already per match; add `ProbabilityDirt` from groundsman quality.

### 6.4 Performance and UX constraints (from memory notes)

- JSON saves: use `dumps`, keep the live save small, `gc.freeze` / no slow `json.dump` (UI perf notes).
- Screens must fit 1280x690 logical and the 1000x640 minimum window; `scroll_wrap` helper; controller navigation like the tournament dashboard (pad Q/E tabs, A/B/X/Y).
- Editor UX preference: clean, concise, no subtext/verbosity, features inline; depth gated behind expert mode.
- Tests need `R08_GL_FALLBACK_TRIED=1`; Qt tests and screenshot harness exist (`tournament-screenshot-harness`).
- Any in-game effect (crowd size, sponsor boards on the pitch, pitch logos, pitch condition) must be verified in the game, as with earlier "in-game untested" features; the match harness (CPU vs CPU under Xvfb/wine) covers it.

---

## 7. Phases

Each phase ships something playable and testable.

| # | Phase | Delivers | Needs |
|---|---|---|---|
| 0a | **Winter look (tournament mode, no career needed)** | `register_look_modifier` hook, weather baselayers/gloves applied, team uniform policy, injury straps after returns | 4.12 |
| 0 | **Foundations** | career container, shared players across tournaments, calendar driver, season rollover with real data (start season -> next), save/undo; a user can play Top 14 2024, then 2025, 2026... with the existing fatigue/injuries | engine hooks (4.1), `week_advanced`, 5.3 policy |
| 1 | **Squad life** | ages, contracts (no money yet), progression/regression, training focus, form, morale, retirement, youth intake, **position retraining + out-of-position modifier**, squad screens | 4.2-4.5 |
| 2 | **Money v1** | wages from valuation, salary cap + credits, budgets, matchday revenue, board objectives/confidence, market: free agents + transfers with fog of war, AI manager agents, negotiation | 4.2, 4.7, 4.10 |
| 3 | **Staff & facilities** | the eight staff roles + effects, facility upgrades, groundsman -> pitch condition, scouting | 4.6 |
| 4 | **Stadium, attendance, sponsors (visible in game)** | capacity data, attendance + ticket prices, **venue rental with forecast, break-even and presale**, crowd size per match, sponsor catalog/deals/bonus clauses, ad boards, pitch logos, pads, screen written per match, stadium visual customisation | 4.8, 4.9, stadium capacity data |
| 5 | **Fictional world + rookie start** | club/league/player generators, promotion/relegation, rookie squads and "level up" start, career-scoped DataStore overlay | 5.2 |
| 6 | **National team** | pool, call-ups, windows, union finance, cycles (RWC, Six Nations...), "both hats", **national baselayer/uniform look and generated baselayers** | 4.11, 4.12 |
| 7 | **Depth & balance** | multi-season balance harness tuned, DLL counters, kit sponsors/kit customisation, chemistry, press/media, loans, dual registration, hard presets | 6.3 |

Suggested first slice (phases 0-1) is already a good game: a multi-season league with a living, ageing squad, without needing any economy tuning.

---

## 8. Testing and balance

- Look tests: forecast share is respected over many seeds, a player with his own baselayer/gloves is never changed, strap body part matches the injury type and the side stays the same during the recovery, same fixture -> same look, layer cap, missing generated image skipped, uniform policy overrides only when asked, generated national baselayer has the right UV size and alpha.
- Rental tests: break-even formula, attendance never above venue capacity, repeat rentals decay the event factor, a rental with demand below break-even always loses money, late cancellation keeps the deposit, forecast band narrows with staff skill but the expected value is not a guarantee. In the balance harness a scripted "always rent the biggest ground" manager must end **poorer** than a "rent only marquee fixtures" manager.
- Unit tests per system (valuation monotonic with overall and age, wage vs cap sums, attendance bounded by capacity and monotonic with success, contract expiry, progression bounds, familiarity growth, sponsor clause payouts, missing-season fallbacks).
- **Multi-season harness** `tests/test_career_balance.py` (headless, seeded): 10-20 seasons of a full league with AI managers on every club (and a scripted "good" and "bad" manager as the user). Assert: league average rating drift < 1 point/season, salary cap respected, no club bankrupt in Standard, **good-vs-bad manager gap in the 5-7 rating point band**, title distribution not degenerate (no club > 40% of titles with equal start), wage inflation within cap growth, population stable (retire vs intake), save size bounded. Extends the spirit of `test_tournament_realism.py`.
- Golden saves for migrations; undo round trips; determinism (same seed -> same season).
- In-game checks via the CPU-vs-CPU harness: crowd size steps, sponsor boards/pitch logos/pads on a mod stadium, groundsman pitch (Mod synthetic/hybrid), no crash from the generated assets (the heavy-head / address-space notes apply to generated teams too: cap head primitive count and kit sizes).

---

## 9. Risks

| Risk | Mitigation |
|---|---|
| Economy runaway or collapse across seasons | harness above, league caps as the brake, Relaxed preset |
| Realism of wages/prices (no public data) | formulas anchored on public cap figures and star wages; label estimates; tune from the harness |
| Per-player stats too thin for "performance based" progression | start with tries/tackles/kicks/MOTM/minutes + team set-piece stats; DLL counters later |
| Shared-player change touches the tournament engine | small, additive, covered by existing tournament tests; do it first (phase 0) |
| Fictional teams need assets (kits, crests, banners, faces) | generator tools with reuse of existing templates; cap quantity; test with heavy-head limits |
| Real brand logos (legal) | fictional sponsors by default; user-provided logos are their own responsibility |
| Save size / UI lag with 10+ seasons and ~700-1000 players | archive per season, one-shot dumps, lazy loading of history |
| Venue rental becomes a money exploit or an obvious trap | distance and novelty decay, per-attendee costs, minimum guarantee, forecast uncertainty, home-advantage/morale hit on empty ground, balance-harness test of "always rent big" |
| Extra skin layers slow the match build or break textures | cap layers per player, in-memory composite (already), slow-CPU build check, skip missing images |
| In-game visuals untestable remotely | match harness plus manual checklist entries |
| Scope | phases are independently shippable; stop after any |

---

## 10. Decisions needed before building

1. **Scope of the first release**: phases 0-1 only (living multi-season squad, no money), or through phase 2 (money + market) before showing it?
2. **Sponsors**: fictional brands only (recommended), or also a "real-brand pack" users load themselves?
3. **Fictional world size**: one league of 14 clubs (recommended first) or tiers with promotion/relegation from the start?
4. **Real-data anchor** default: blend 50% toward later real seasons for AI players (recommended), or pure own simulation?
5. **Currency**: one neutral currency (`$`-less points, "M") or € / £ per league with conversion? (recommended: one neutral unit, league multiplier hidden)
6. **National team**: separate career role (phase 6) or "both hats" from the start?
7. Willing to reverse-engineer the form-event hook in the DLL for per-player counters, or stay with the data we have for now?
8. Venue rental: single matches and packages only (recommended first), or also season ground-share and building your own ground?
9. Look system: ship phase 0a (winter baselayers, gloves, injury straps) in tournament mode before the career exists (recommended), and should the national uniform baselayer override a baselayer a player has set himself (default: no)?

---

## Sources

- Rugby Union Team Manager 3 (Steam): https://store.steampowered.com/app/1314410/Rugby_Union_Team_Manager_3/
- Football Manager finance, matchday and squad dynamics guides: https://www.fmscout.com/finances.htm, https://footballmanager.com/node/722, https://community.sports-interactive.com/manual/football-manager-2021/your-squad-team-report-and-dynamics-r766, https://www.fmscout.com/a-developing-youth-players-on-football-manager.html
- Motorsport Manager sponsors (fixed vs bonus): https://www.pocketgamer.com/articles/061258/r/, https://www.cubed3.com/games/reviews/pc/motorsport-manager
- Madden franchise progression and regression: https://help.ea.com/en/articles/madden-nfl/progression-regression-franchise-mode/
- Rugby salary caps and wages: https://rugbypass.com/news/top14s-massive-salary-cap-now-dwarfs-that-of-the-premiership-confirmed, https://www.rugbypass.com/news/club-by-club-top-14-salary-cap-revealed-for-2026-27-season/, https://rugbypass.com/news/no10-now-the-best-paid-position-in-the-premiership-and-top-14-but-it-remains-tough-love-for-players-at-hooker-rugby-player-salaries, https://www.ruck.co.uk/ranked-the-salary-caps-of-each-rugby-nation-revealed/3/
- Rugby club revenue: https://thepiraterugby.substack.com/p/where-french-rugby-teams-get-their, https://www.lboro.ac.uk/news-events/news/2026/november/leonard-curtis-report-exposes-challenges-in-rugby/
- Player valuation: https://footballbenchmark.com/player-valuation-methodology, https://footballwhispers.com/blog/how-is-players-market-value-calculated/
- Attendance demand literature: https://siepr.stanford.edu/publications/working-paper/endogeneity-attendance-demand-models, https://core.ac.uk/download/46959122.pdf
- Local: `src/frontend/app/tournament/*`, `src/backend/{adboards,pitch_logos,stadium_dressing,stadium_screen,crowd,pitches,match_memory}.py`, `reR08/docs/findings/2026-07-12-team-chemistry.md`, `2026-07-12-storymode-objectives.md`.
