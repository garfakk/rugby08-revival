# Career mode

Game modes > Career: a club, a national team or both, managed season after
season, in the competition you choose: a league, or the World League (the
stock game's club mode: four divisions). Same money, transfers, board, jobs
and season end for all. The full design is in the mockup folder (`PLAN.md` of `r08-mockup-careermode`); this file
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
  worldleague.py the World League: clubs, divisions, cup, star lines, prize
                 money, goals, promotion
  jobs.py        sacked, job offers, taking another club
  calendar.py    weekly clock over the season's tournaments, match day
                 (attendance, pitch, money), weekly ticks
  rollover.py    season end: money, board, ageing/progression, contracts,
                 retirements, youth, sponsors, AI clubs, next season
  goals.py       three match goals before kick-off, one picked, paid from the result
  stories.py     a story every few weeks with two answers; resting a player
  manager.py     your reputation, record, rival, seasons, most used players
  staff.py       four people (stars and one perk each)
  ground.py      your stadium: works around it, posts, grass, LED boards, another ground
  sponsors.py    the spots of the ground, the offers, the logos on the pitch
  dressing.py    what the match (and the 3D view) shows of all that
  cup.py         the Champions Cup and its foreign "guest" clubs
  features.py    stat modifiers (form, morale, out of position, pitch/crowd),
                 call-up availability, match subscribers (lines, morale, caps)
  players.py club.py market.py board.py cabinet.py looks.py scoreline.py
  views.py       what the screens read (plain dicts); api.py the actions
  tuning.py      every constant; lab.py: headless balance runs (good/bad manager)
  data.py        read-only lookups on the DataStore
src/frontend/screens/career/    hub, setup, dashboard (shell + match flow),
                                tabs/ (home, transfers, club, season, nation),
                                cards.py (tiles, meters, to-do, upgrade tile),
                                pieces.py (goal, target, staff, work cards; the crowds)
                                sponsor_view.py (the ground from above, placing a logo)
                                ground_view.py (the ground in 3D, posts, grass, ads)
tests/test_career.py test_worldleague.py test_career_life.py   real data pack, temp saves
tests/qt/test_career_screens.py  fits, pad only, both menu styles (R08_SHOTS=dir: PNGs)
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
A tab shows a count when
something waits there (the to-do list).

- Home: the next match (crests, form, win chance), three match goals to pick
  from, with one primary button
  (PLAY MATCH / CONTINUE / NEXT SEASON), SIMULATE, MORE (a week, the rest
  of the season, undo; expert mode: enter a result); four tiles (funds, wage room, job
  security, place in the league or division);
  to do; the top of your table; three headlines.
- Transfers: funds and the wage bill, then TARGETS (your weakest positions
  against the other clubs', three players for each: best, bargain, prospect),
  FIND (in reach / everyone / free agents, by position), YOUR SQUAD, OFFERS
  (ACCEPT, REJECT, ASK MORE). A player opens a sheet: SIGN or MAKE OFFER for
  1-3 years, SIGN FOR NEXT SEASON, or the one reason it can't be done;
  RENEW, FOR SALE, RELEASE for yours.
- Season: TABLE, FIXTURES (with match reports), BRACKET of the competition
  picked, TROPHIES, NEWS, CAREER (reputation, record, seasons, most games).
- Club: OVERVIEW (money, the board, sponsors, the academy), STAFF,
  STADIUM (3D VIEW: posts, grass, ads), SPONSORS.

The screens are built from the tournament dashboard's pieces
(screens/tournament/common.py: standings_table, fixtures_table; TeamBlock,
BracketView). In the Rugby 08 menu style the tabs become a menu:
ui/stock_screens.career. Under 1120 px wide Home hides its table and news.

## Between two matches

- Goals: a result, a style and a people goal; harder pays more (tuning
  goal_money), up to four times. A met one also helps job security and your
  reputation. Never paid on a forfeit. None for a nation's matches.
- Offers: a club has a hidden lowest price. Under it, it comes down a little
  and loses patience (3; an insult costs 2); at 0 it stops until the next
  window. Another club may want him too and sign him first.
- Next season: from January a player whose contract ends signs for no fee.
  From February AI clubs do it to yours (not on Easy).
- AI clubs buy from each other in the windows (tuning ai_buys).
- Staff: each perk works in the real match (attack, defence), or in recovery,
  injuries, growth, fees, wages, academy. Their stars set the old training
  and medical levels. Contracts of 1-3 seasons.
- Stadium: always the game's own, with its real seats (ground.true_seats).
  Hospitality, club shop and fan zone (three levels each) and the hybrid
  pitch (seen in the match) take ten weeks. New ground: another stadium of
  the mod from next season, and the matches are played there.
  LED boards let the ads scroll (backend/ad_scroll) and sell for more; some
  grounds have them. Posts are unlocked by popularity and titles (ground.POSTS).
- Sponsors: the main one, three more ad boards, the post pads, and one to four
  pitch logos (sponsors.NEEDS: popularity). Three offers a month for each free
  spot: a fixed fee, a bonus, or three seasons with money now. A free spot is
  blank in the match, and a deal that ends frees it. You place each pitch logo;
  the centre of the pitch is the competition's.
- Crowd: as full as the attendance (backend/crowd.split_fill), and the more
  popular a club, the more fans in its colours (club.fans_in_colours).
- Wage limit: the league's, plus a fifth of your funds at season start, up to
  25 % more (club.rich_season).
- Dressing: baselayers only from about 11 °C down, up to 9 players in 10 when it
  freezes, always the same players first (weather.BASELAYER_SHARES). Their
  colours are the kit's (sleeves, shorts, socks), whichever kit is picked: a
  team wears one, two or three of them for the season, a player always the
  same. A few don't care (looks.habit_of): a white, grey or black one, or
  always the home kit's, or the away kit's. Gloves up to the 2010 season only (looks.GLOVES_UNTIL). After
  an injury, a strap on the injured part and side for a few matches.
- Champions Cup: Top 14, Premiership and Celtic leagues. Six clubs of yours,
  ten of the two others; four pools of one match each, then knockouts.
- Reputation: better job offers and staff. Old saves get all this when
  opened, the Champions Cup at their next season.

What runs by itself: ticket prices
(±10 % a season on how full the ground was), the AI clubs' sponsors, player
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
- Setup "Stars move up" (star_draft): before the first season players swap
  between divisions until each is 1.5 stronger than the next (best 23), and
  AI clubs keep a gap of 1.2 every summer. Off: divisions start equal.
- Money: wage limit, TV money, prize per win and end-of-season prizes grow
  with the division (tuning "wl"). On promotion the limit rises at once and
  players ask for part of it.
- The world's best only join a higher division ("Elite clubs only"...).
- Goals: promotion, a top place, staying up; a cup run in the top two.

## Jobs and difficulty

- Setup "Can be sacked" (sackable; Yes, and No on Easy until changed): under
  15 job security after a defeat or at the season review you are sacked, and
  1-3 clubs offer you a job. Never the end of a career.
- Winning and losing runs weigh more with each match. A good run brings job
  offers in the transfer windows; the new club adds money for you.
- A fee follows what the player would earn today (not an old contract), x1.3
  for his club's best 12, x1.8 for its best 5. A player signed this season
  can't be sold before the next.
- Saves of version 2 convert when opened (worldleague.upgrade: points become
  funds, players get contracts); the old file stays as career_v2.json.

## The World League in the game

- In the game: the stock World League pads; a decider lifts the division's
  stock trophy (Elite / WL1-3 / WLKO).
- tools/wl_ingame_match.py builds a World League home match into a game copy
  (seen in game 2026-12-10).

## Seasons

- Competitions whose template pins real dates (an edition of another year)
  are moved by whole years into the career's season (world.fit_dates).
- NEXT SEASON shows the season review: four tiles (place, verdict or
  promotion, funds, trophies), goals met or missed,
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

- Seen in a real match (2026-12-24, up to kick-off): blank and sold boards,
  scrolling ads, placed logos, pads, posts, baselayers, straps, crowd size
- Shirt sponsor on the kit, giant screen
- Kit customisation, fictional world
- 3D trophies in the cabinet (emblems for now)

## Balls, brands, patches and banners

- `career/balls.py`: the ball of your home matches. Side 1 keeps the competition's mark (your crest on a
  ball of your own), side 2 carries the ball sponsor. Balls unlock with popularity or titles (`BALLS`).
- `career/brands.py`: the made-up sponsors, about two of the club's country for one international, and
  their logos (drawing, letters and colours from the name). `board()` on its cloth, `painted()` for grass.
- `shared/sleeve_patch.py`: Settings > Advanced > Sleeve Patch. "Competition" sews the competition's
  `patch` picture (a file named in its json), else its logo, on both teams' right sleeve; "Own Picture"
  uses yours. A logo already there is covered.
- `app/event_banner.py`: finals and World Cup matches hang a banner with the competition's logo instead
  of the game's "Rugby World Cup 2007" one, on the grounds that have it. Any other match shows none.
- Baselayers carry the Canterbury mark, except the few neutral ones.
