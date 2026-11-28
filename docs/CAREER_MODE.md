# Career mode

Game modes > Career. A club, a national team or both, managed season after
season. The full design is in the mockup folder (`PLAN.md` of
`r08-mockup-careermode`); this file tracks what the mod has.

## Layout

```
src/frontend/app/career/        no Qt
  session.py     CareerSession: what the screens drive (advance, play in game,
                 enter or simulate a result, undo the last match, views, actions)
  model.py       Career: data + ONE player store shared by every tournament of
                 the season; saves in user_data/career/<id>/
  world.py       a career from a data pack league; each season's tournaments
  calendar.py    weekly clock over the season's tournaments, match day
                 (attendance, pitch, money), weekly ticks
  rollover.py    season end: money, board, ageing/progression, contracts,
                 retirements, youth, sponsors, staff, AI clubs, next season
  features.py    stat modifiers (form, morale, out of position, pitch/crowd),
                 call-up availability, match subscribers (lines, morale, caps)
  players.py club.py market.py board.py cabinet.py looks.py scoreline.py
  api.py         views (plain dicts) and actions for the screens
  tuning.py      every constant; lab.py: headless balance runs (good/bad manager)
  data.py        read-only lookups on the DataStore
src/frontend/screens/career/    hub, setup, dashboard
tests/test_career.py            real data pack (read only), saves in a temp folder
```

Engine hooks (additive, tournament mode unchanged):
- `engine.schedule(ds, t, participants)`: the second half of
  `create_tournament`, so a career builds its own teams on shared players.
- option `career_recovery`: fatigue recovers once a week in the career,
  not per tournament day.

The data pack is never written: the world is copied into the career when
it starts.

## In the game

- PLAY MATCH: the tournament bridge builds the match; the career sets the
  crowd size (attendance / capacity) and the pitch texture of the pitch's
  condition. The result comes back through the tournament bridge.
- Squad: the tournament squad screen on the career's tournament (lineups
  saved in the career).

## Not yet

- Sponsor boards / pitch logos / pads / screen written per match
- Looks (baselayers, gloves, straps, national baselayer) applied to the game
- Kit and stadium customisation, fictional world, rookie leagues
- 3D trophy cabinet (text for now)
- Balance: see the mockup Lab results
