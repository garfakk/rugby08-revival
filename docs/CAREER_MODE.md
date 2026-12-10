# Career mode and World League

Game modes > Career: a club, a national team or both, managed season after
season. Game modes > World League: the stock game's club mode (four
divisions, trade points, job security), on the same engine. The full design
is in the mockup folder (`PLAN.md` of `r08-mockup-careermode`); this file
tracks what the mod has.

## Layout

```
src/frontend/app/career/        no Qt
  session.py     CareerSession: what the screens drive (advance, play in game,
                 enter or simulate a result, undo the last match, views, actions)
  model.py       Career: data + ONE player store shared by every tournament of
                 the season; saves in user_data/career/<id>/ (save version and
                 migrations: model.migrate; tuning merged with new defaults)
  world.py       a career from a data pack league; each season's tournaments
  worldleague.py the World League: clubs, divisions, cup, points, security
  calendar.py    weekly clock over the season's tournaments, match day
                 (attendance, pitch, money), weekly ticks
  rollover.py    season end: money, board, ageing/progression, contracts,
                 retirements, youth, sponsors, AI clubs, next season
  features.py    stat modifiers (form, morale, out of position, pitch/crowd),
                 call-up availability, match subscribers (lines, morale, caps)
  players.py club.py market.py board.py cabinet.py looks.py scoreline.py
  views.py       what the screens read (plain dicts); api.py the actions
  tuning.py      every constant; lab.py: headless balance runs (good/bad manager)
  data.py        read-only lookups on the DataStore
src/frontend/screens/career/    hub, setup, dashboard (shell + match flow),
                                tabs/ (home, transfers, club, season, nation),
                                cards.py (tiles, meters, to-do, upgrade tiles)
tests/test_career.py tests/test_worldleague.py   real data pack, temp saves
tests/qt/test_career_screens.py  every tab fits 1280x690 (R08_SHOTS=dir: PNGs)
```

Engine hooks (additive, tournament mode unchanged):
- `engine.schedule(ds, t, participants)`: the second half of
  `create_tournament`, so a career builds its own teams on shared players.
- option `career_recovery`: fatigue recovers once a week in the career,
  not per tournament day.

The data pack is never written: the world is copied into the career when
it starts.

## What the player sees

Tabs: Home, Squad, Transfers, Club, Season (+ Nation when coaching one).
World League: Home, Squad, Transfers, Season. A tab shows a count when
something waits there (the to-do list).

- Home: the next match (crests, form, win chance) with one primary button
  (PLAY MATCH / CONTINUE / NEXT SEASON), SIMULATE, MORE (a week, enter a
  result, the rest of the season, undo); four tiles (funds, wage room, job
  security, place; World League: points, security, division place, squad);
  to do; the top of your table; three headlines.
- Transfers: funds and the wage bill, then FIND (in reach / everyone / free
  agents, by position), YOUR SQUAD, OFFERS. A player opens a sheet: SIGN at
  his asking fee and wage for 1-3 years, or the one reason it can't be done;
  RENEW, FOR SALE, RELEASE for yours.
- Club: money (five lines: matchday, TV & prizes, sponsors, transfers, wages
  & costs), the board (job security, objectives), four upgrades (training,
  medical, academy, stadium, levels 0-5), the main sponsor, the ground.

What runs by itself: staff (from the upgrade levels: club.apply_tracks
writes the old staff and facilities the formulas read), ticket prices
(±10 % a season on how full the ground was), the other sponsor slots, player
roles, positions learnt in matches, baselayers in team colour.

## Any season

Setup offers every season from the league's first edition to next year. A
season without data plays the latest earlier edition's clubs, each with
its latest earlier squad of 22+ players (data.roster_season) and kit
(world.refresh_kits each season; squads never change with it). Players'
ages in the game follow the career's season (TeamSlot.age_season).

## World League

- 32 clubs from around the world at their latest data up to the season
  (none newer, none gone from the data more than 4 years). Divisions follow
  a rating: league level (LEAGUE_PRIOR) + the club's standing (built-in
  reputations, PEDIGREE) + squad strength in its league.
- 4 divisions x 8, home and away on alternate weeks, 2 up / 2 down; the
  World League Cup (all 32, one leg, lower seed at home) in between.
- You start in Division 3: your best players leave until your squad is no
  better than Division 3's typical one (generic players replace them) and
  your club's reputation drops to the division's.
- Points: earned by results (more in higher divisions, cup wins and tries),
  spent on players (value by where he ranks in the world; from a club x1.5,
  its top five not for sale), half back when sold. Squads 26-34, no wages.
  The world's best are locked to higher divisions (Elite / Division 1+ / 2+).
- Job security from win and losing streaks (the stock tables), season goals,
  promotion and relegation; at 0 you are sacked and pick one of 1-3 offers.
  Good runs bring offers in the transfer windows.
- In the game: the stock World League pads; a decider lifts the division's
  stock trophy (Elite / WL1-3 / WLKO).
- tools/wl_ingame_match.py builds a World League home match into a game copy
  (seen in game 2026-12-10).

## Seasons

- Competitions whose template pins real dates (an edition of another year)
  are moved by whole years into the career's season (world.fit_dates).
- NEXT SEASON shows the season review: four tiles (place, verdict or
  promotion, funds or points, trophies or security), goals met or missed,
  comings and goings, most improved.
- Board place target = expected place (reputation and squad strength
  ranks averaged) + 3 easy / 2 normal / 1 hard; a cash objective only on
  hard or when in debt.
- Squads: AI clubs sign up to 32 players, then the academy fills; your club
  never starts a season under 28 (the academy steps in, with a news item).
  Easy: the club renews its own first-team players (31 or younger, above the
  squad median) whose contract ends.
- tools/career_soak.py: N seasons headless (Top 14 2024: ~85 s a season,
  save ~4 MB after 3 seasons; SOAK_LEDGER=1 prints the money).

## Not yet

- Seen in a real match (2026-11-28, tools/career_ingame_match.py + reR08
  harness): sponsor ad boards, pitch logos, baselayers, gloves. Not yet seen
  close up: post pads, straps
- Shirt sponsor on the kit, stadium naming sponsor, giant screen
- Kit and stadium customisation, fictional world
- 3D trophies in the cabinet (emblems for now)
