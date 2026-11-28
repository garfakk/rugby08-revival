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
- Sponsors (career/dressing.py), a club's home match: every sponsor on the
  ad boards, the pitch-logo sponsor on the centre and 22 m logos, the pads
  sponsor along the post pads. Generated per match in
  user_data/career/<id>/match_dressing (absolute paths in cfg / match_data).
- Looks (career/looks.py, through the tournament hook
  `effects.register_look_modifier`, applied in `effective_record`): winter
  baselayers (team colour or own choice) and gloves from the forecast,
  bottoms below 5 °C, a national baselayer made in the nation's colour
  (user_data/career/<id>/looks), straps on the injured part after an
  injury, a scrum cap after a concussion. A player's own baselayer or
  gloves are kept; layers go tattoos < baselayer < straps.
- Squad: the tournament squad screen on the career's tournament (lineups
  saved in the career).

## Seasons

- Competitions whose template pins real dates (an edition of another year)
  are moved by whole years into the career's season (world.fit_dates).
- NEXT SEASON shows the season review (screens/career/widgets.py): place,
  champion, board objectives, money, leavers, retirements, academy,
  progression. Cabinet: one card per competition with its emblem.
- Board place target = expected place (reputation and squad strength
  ranks averaged) + 3 relaxed / 2 standard / 1 hardcore.

- Squads: AI clubs sign up to 32 players, then the academy fills; your club
  never starts a season under 28 (the academy steps in, with a news item).
  Relaxed board: the club renews its own first-team players (31 or younger,
  above the squad median) whose contract ends.
- tools/career_soak.py: N seasons headless (5 seasons Top 14 2024: seasons end
  late June, save ~4.5 MB after 5 seasons, ~85 s a season).

## Not yet

- Seen in a real match (2026-11-28, tools/career_ingame_match.py + reR08
  harness): sponsor ad boards, pitch logos, baselayers, gloves. Not yet seen
  close up: post pads, straps
- Shirt sponsor on the kit, stadium naming sponsor, giant screen
- Kit and stadium customisation, fictional world, rookie leagues
- 3D trophies in the cabinet (emblems for now)
- Balance: see the mockup Lab results
