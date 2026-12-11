# Dobyvatel Revival mod log

## 2026-10-20 — bot turns, map encoding, buildings, and questions

- Replaced instant bot-base assignment with explicit `select` and
  `select_result` phases for every player slot. Bot choices are made server-side
  from the remaining 20 valid areas after a short animation delay.
- Corrected `SEL` to six hexadecimal characters and intact `B` base bytes to
  state zero. Restricted `A`, `AA`, random bot choices, and `CMD AVAILABLE` to
  the Czech map's 15 exported markers. A live bot had selected area 18, causing
  `Error #1009` in the selection animation; the valid initial mask is `007fff`.
- Accepted both command-channel and long-poll-channel READY acknowledgements,
  while retaining the delivered-generation guard and the no-stage-change
  duplicate guard.
- Moved ordinary solo games onto the shared room state machine so bot and human
  matches serialize identically.
- Sent the 21 `MYDATA ULS` building flags from the account's
  `buildings_unlocked` setting. Existing/default unlocked profiles now receive
  intact/unlocked values; deliberately locked profiles remain locked.
- Added `server/questions_cz.json` with 60 Czech numeric questions, randomized
  selection, an eight-question repeat window, synchronized answers, and result
  validation.
- Restricted conquest selection commands to the winning player.
- Added server-side conquest selection for a bot that wins a question. The
  client shows the bot turn/hourglass, then receives `free_result`; it no
  longer waits forever for a `SELECT` command that only a human can send.
- Added unit and HTTP integration coverage for base encoding, bot phases,
  fifteen-area masks, building flags, synchronized friendly matches, questions,
  and `<LISTEN READY="1"/>`.
- Added the question database to `deploy/deploy_oracle.sh`. No production
  deployment was performed in this change set.
- Replaced the old debug-style new-account bundle (level 200/max castle/99 of
  every hint) with entry-level progression: level 1, castle tier 1, 15 energy,
  3 lives, and zero hints. Buildings remain intact and accessible; rewards now
  come from completed matches. Wins award 250 gold and 100 XP; other finishes
  award 100 gold and 40 XP. Every 100 XP advances one level. Existing saved
  account values are preserved.
- Disabled the season system, removed its Server Manager fields, and restored
  the pre-season village SWF so the Season Pass building/button is absent.

Validation: Python compilation and the complete local unittest suite pass. The
exact rebuilt AIR client was installed over ADB on an ARM64 phone and verified
against the local emulator through login and the level-1 village: 15 energy,
0/100 XP, no preloaded hints, low-tier buildings, and no Season Pass button.
The revised complete match/bot sequence is covered by HTTP integration tests;
the full match still needs a hands-on pass in the AIR UI before deployment.
- Expanded the Czech question bank from 60 to 83 entries with 23 source-tagged,
  date-qualified Czech 2025/2026 questions based on current ČSÚ, MPSV,
  Parliament, and Senate publications. Date-sensitive answers carry `as_of` and
  `source_url` metadata while the legacy numeric TIP protocol stays unchanged.
- Added 40 explicitly non-political questions across 2026 football and winter sports, Czech EXPO culture, astronomy, science, team sports, and technology. The time-sensitive 2025/2026 entries retain official source and date metadata.
- Added 60 more non-political numeric questions: 20 historical events and
  cultural milestones, 20 exact mathematics questions, and 20 sports questions
  led by pool, snooker, and carom billiards. Cue-sport rules reference WPA,
  WPBSA, and UMB material.
- Fixed normal matches ending after only three questions. That value belonged to
  the early smoke-test implementation; free conquest now lasts up to twelve
  rounds, filling every neutral area on the 15-area Czech map before results.
- Added 40 card-game questions: 20 Texas Hold'em/Omaha poker questions and 20
  blackjack questions, with numeric answers and linked rules references.

## 2026-12-11 — full match rules: war phase, long and short campaigns

- Replaced the simplified bases → numeric-rounds → results flow with a
  multi-player port of the client's own `Semu.HandleGamePhase`. Matches now
  continue past territory selection into the war phase (state 4): the
  attacker picks a neighbouring area, attacker and defender answer a
  four-option question, ties go to a numeric question, castles lose towers
  and a player whose castle falls is eliminated. Ties at the end are settled
  by a numeric tiebreak (state 5) before results.
- Long campaign ("Dlouhá kampaň", game rule 0): base selection, MC-question
  spreading rounds (state 2), numeric free-area rounds, then 6 war rounds.
  Blitz ("Bleskový útok", rule 1): base selection, numeric rounds where the
  winner takes two areas and second place one, then 4 war rounds with the
  last round ordered by score. Friendly `RULES="2"` and lobby room 2 map to
  the long campaign; `RULES="1"` and room 1 to blitz. The lobby now lists
  room 2 (`TITLE="LONG"`).
- Area availability uses the Czech map's adjacency table from the
  `NEIGHBOURS` field of `gfx/maps/cz.swf`.
- `EXITROOM` no longer destroys a running friendly match (FriendlyGame's
  window handlers can send it after the start). `CLOSEGAME` or leaving
  mid-match hands that player's slot to a bot instead of ending everyone's
  game.
- Unanswered human commands are completed server-side 60 s after they are
  sent, so a closed app cannot stall the room.
- Added 96 Czech multiple-choice questions (`type: "mc"`) to
  `server/questions_cz.json`.

Validation: unit simulations play complete short and long matches with one
and two humans; HTTP integration tests run two real client sessions through
full short and long friendly matches, including a stray owner `EXITROOM`
during the war and a player leaving mid-match. Not yet played in the AIR
client.

## 2026-12-11 — game modes visible below level 10

- New accounts start at level 1, and StartWindowMov lists only rooms titled
  `DEFAULT` below level 10. The lobby rooms are now both `TITLE="DEFAULT"`;
  buttons are captioned by room id (2 = long campaign), so titles never show.
- The patched `triviador.Waithall.AddFixRoomTag` dropped lobby rooms that
  shared TYPE and TITLE; it now also compares ID
  (`port64/patch-src/triviador/Waithall.as` → `port64/patched/triviador-rooms.swf`,
  installed as `port64/app/client/assets/modules/triviador.swf`).
- Moved the live server to the Raspberry Pi (`deploy/pi.env`) and rebuilt
  the Pi LAN/ZeroTier APKs.
- Known: after a server restart the client's Reconnect button replays its
  single-use login ticket and fails; restarting the app logs in again.
- Blitz castles are placed randomly (Semu rule 1); the client has no castle
  picker outside the long campaign and crashed with Error #1009.
- Login tickets are stateless HMACs (`data/login_secret.key`) valid for 7
  days, so the client's automatic reconnect works after a dropped connection
  or server restart; a reconnecting player takes over their room slot.
- Verified on a Samsung A36 against the Pi: blitz solo match through castle
  placement, numeric rounds, and into the war phase.
- Added 53 Czech comedy film questions (19 numeric premiere years, 34
  four-option questions on directors, actors and plots), ids `czcomedy-*` and
  `czcomedymc-*`, category 9. The server reads the bank per question, so it
  went live on the Pi without a restart.
- Added 61 Czech film and actor questions (24 numeric: premieres, Oscar
  years, Karlovy Vary festival, actors' birth years; 37 four-option: fairy
  tales, New Wave, Hrabal/Vančura/Ota Pavel adaptations, actors and roles),
  ids `czfilm-*` and `czfilmmc-*`, category 9. Pushed live without a restart.
- Added 59 Czech music questions (22 numeric: singers' and composers' birth
  years, band founding years, opera premieres, the anthem, Eurovision; 37
  four-option: hits and their singers, band frontmen, protest songs, composers'
  birthplaces, the anthem's authors, Eurovision entries), ids `czmusic-*` and
  `czmusicmc-*`, category 1 (music). Pushed live without a restart.
- Added 32 Columbo questions (10 numeric, 22 four-option: Peter Falk, the
  raincoat, cigar, Peugeot, basset "Pes", "Ještě jedna věc…", creators,
  Spielberg's episode, recurring murderers, Mrs. Columbo), ids `columbo-*` and
  `columbomc-*`, category 9. Pushed live without a restart.
