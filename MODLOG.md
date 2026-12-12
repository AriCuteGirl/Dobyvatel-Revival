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

## 2026-12-11 — admin dashboard

- Added `server/admin.py` and `server/admin_ui/`: a web dashboard served at
  `/admin` by the game server itself. Live match control (map edits, points,
  towers, eliminate/kick, force answers, skip waits, end/close, chat as any
  player), player management, question bank with custom/disabled questions,
  settings (registration toggle), activity log, Pi stats.
- Dashboard data lives in `data/` (`admin.json`, `settings_override.json`,
  `questions_custom.json`, `questions_disabled.json`) because the service can
  only write there and deploys replace the install directory.
- In-game chat now works: player MESSAGE commands are relayed to everyone in
  the room via the long poll.
- Banned accounts cannot log in or reconnect; closed registration refuses new
  usernames at login.

## 2026-12-11 — friendly game modes were swapped

- The friendly-game dialog sends `RULES="1"` for Dlouhá kampaň and `RULES="2"`
  for Bleskový útok (client strings `game_rule_1` / `game_rule_2`); the server
  had them reversed. Lobby room 2 is still the long campaign.

## 2026-12-11 — friendly-game subjects and the open room list

- The server now sends `<QCATS CATEGORIES="id^name|…">` at login; without it
  `FriendlyGame` hid its subject buttons. A friendly room's `QCATS` limits its
  numeric and multiple-choice questions to those categories (all categories
  when none are chosen or none match).
- `triviador.Game.ProcessDataXML` clears the friendly room list on every
  long-poll answer and rebuilds it from that answer's `SEPROOM` tags, so open
  rooms flashed for a moment. Every lobby long-poll answer now carries them.

## 2026-12-11 — emoticons, XP on game over, profile statistics

- Emoticons play on the sender's avatar (`Standings.ShowEmotion` →
  `AvatarMov.ShowUID` with an animation id), and players had no avatar, so
  nothing moved. Every account now has an AvatarFactory avatar string
  (random on first login, saved by the avatar editor's `SETDATA`). It goes out
  in MYDATA `CUSTOMAVATAR`, in the match `PD` field 8, in `GETEXTDATA` `USER`
  tags and from `client_extdata.php`. Bots stay static, as in the original.
- Game over follows `Semu.HandleGameOver`: a flat 100 XP per game up to
  level 10, then place XP plus point-share and opponent-level bonuses. The
  `GAMEOVER` tag carries real XP, answers and tips. Levels use
  `Semu.CalculateXPLevel` (shifted to start at 1), and a level-up sends
  `LEVELCHANGE` plus MYDATA `ACTION="LVL:LEVELUP"` until `SEENWINDOW`, so the
  village plays `tutorial.Lvlup`.
- Profile: places, friendly games, glorious wins (1st place with at least half
  of all points), full-map wins, towers destroyed, games in the last 30 days
  and answer power (VEP/MCQ/GUESS) are tracked per account. First-login and
  last-game dates are sent formatted (`ProfilePage` prints them verbatim; raw
  Unix timestamps were the "random numbers").

## 2026-12-11 — village economy and daily reward

- MYDATA `HFS` claimed every building was ready to collect, so all nine showed
  a bubble; `COLLECTHELP`, `UPGRADEFORGE`, `BUYHELP` and in-match `HELP` got
  an empty OK and did nothing, and the market prices were 0.
- Each account now has per-help stock (`helps`, 12 types) and forge levels
  (`forge_levels`, 1–5). GAMEPARAMS is built per player (`HFUG` = next level and
  its price, market and help prices from Semu) and is resent with MYDATA after
  any purchase.
- Daily reward: one building per day (random per player, never the same two
  days running) is ready to collect; it gives as many helps of its type as
  its level. The other buildings count down to midnight.
- Upgrades cost 5 000 / 15 000 / 40 000 / 100 000 gold; the market sells
  1 / 10 / 100 helps for 1 000 / 9 000 / 70 000. Prices are checked on the
  server, and too little gold answers R=77, which opens the bank.
- In-match helps (50/50, answer stats, average, range) use stock first, then
  2 000 gold, once per question. Each player's question tag carries their own
  button state.
- The dashboard's "Helps (each type)" field sets every help count.

## 2026-12-11 — browser version (/web/)

- The game now runs in a browser through Ruffle (self-hosted nightly
  2026-12-11), served by the emulator under `/web/`. `/` redirects there.
- `web-revival/src/trclient11_web.as` + `syscode/platform/Android.as`: a web
  launcher that boots the same loader and modules as the app (mobile UI),
  with SharedObject storage and stubs for billing/ads/Facebook. Built with
  FFDec `-importScript` over the app launcher (the AIR SDK's mxmlc emits ABC
  that Ruffle rejects).
- Web-only module overrides (`web-revival/overrides/`, rebuilt from
  `web-revival/patch-src/`):
  - loader11: initialise timeline children once Ruffle has built them.
  - 01_syscode: flag image pack from `bootparams.flagbase` instead of `app:/`;
    `concatenatedColorTransform` computed up the parent chain (Ruffle stub).
  - triviador Map: area layers are copies of the raw red shape that only show
    knockout glows; Ruffle draws the shapes when caching, so the fill is drawn
    translucent white and the outline copies hidden. Fixes black/red areas.
- Fonts: the game asks for `aabasefont`/`aabasefontbold` (Tinos in fonts.swf);
  they are exported and renamed (`web-revival/rename_font.py`) and given to
  Ruffle as font sources, with Noto Sans for device text.
- `server/web.py` serves the site (ETag revalidation) and generates
  `clientparams_cz.xml` per request from the Host / X-Forwarded-Proto the
  browser used; the login response's server address uses the same origin, so
  an HTTPS proxy in front (port 443) works.
- `web-revival/build_site.py OUT` assembles the site; `deploy_oracle.sh`
  ships it as `server/web` when the build inputs exist.
- `?debug=1` on the page enables the game's console logging.
- Checked in the browser pane against a local server: login, village, blitz
  match with number questions, area picks, correct player colours, and a page
  refresh mid-match rejoining the game.

## 2026-12-11 — 4-player matches, server side

- The match engine takes a player count per match (`game['n']`, 3 or 4).
  Attack orders are per count (`WAR_ROUNDS`): the 3-player orders are Semu's
  unchanged; 4 players rotate 1234/2341/3412/4123 (+4321/3214 in the long
  campaign), and the last blitz round is still ordered by points. Ties,
  placings, loops and the STATE/PLAYERS tags (HC, CHS, PTS, SEL, B, Pn/PDn,
  YOU) follow the count.
- New setting `match_players` (3/4, admin Settings → "Players per match"):
  bot matches get that many seats, and friendly rooms seat a robot in the
  extra place. Default 3: the stock client only draws 3 players, so 4 needs
  the patched client (in progress).
- Admin match tools accept slot 4; the dashboard has a 4th player colour.
- Tests play whole 4-player long and blitz matches with two humans.

## 2026-12-11 — desktop web client, public domain

- The browser version now runs the original desktop client (`mobile=0`):
  desktop layout, no touch controls, crisp text. `?mobile=1` keeps the phone
  UI. Login happens on the page (`web-revival/index.html` → `/mobil.php`);
  the session is passed as flashvars and `SysInit.StartLogin` (web override)
  connects with it like `LoginScreen.OnLoginResult`. The session is kept in
  localStorage for 6 days (tickets last 7); "Odhlásit" clears it.
  `?mute=1` silences the player for testing.
- Public at https://dobyvatel.xyz: Cloudflare Tunnel → Caddy (127.0.0.1:8085,
  any Host) → the server. `web._origin` / `public_endpoint` follow Host and
  X-Forwarded-Proto, so the client talks to dobyvatel.xyz:443. The admin page
  refuses any request carrying proxy headers (CF-Connecting-IP,
  X-Forwarded-*): home network and ZeroTier only. The server listens on
  0.0.0.0 again for the phone apps.
- The deploy script syncs the web site with throttled rsync at idle priority:
  copying the whole ~85 MB site at once froze the Pi Zero 2 W.

## 2026-12-11 — web: filters, area clicks, zoom, cache busting

- Ruffle's `BitmapData.draw` leaves out filters (an object's own and its
  children's), and the game's renderer (Imitation) caches everything through
  draw — text outlines, glows and shadows were missing and map areas drew as
  raw shapes. `Imitator.DrawFiltered` (01_syscode override, used by
  `GpuImage.DrawObj` and the CPU path) hides filtered children, draws the rest,
  then draws each filtered object into a temporary bitmap and applies its
  filters with `applyFilter` (which Ruffle supports), scaled to the snapshot.
  The earlier map-fill tint hack is gone.
- Map area clicks compared stage coordinates with marker coordinates inside
  the scaled desktop map layer; `Map.MarkerStageDistance` converts first.
- Village zoom: wheel / +/−/⟲ buttons on the page call `webZoom` (ExternalInterface)
  in VillageMap; keys + − 0 work in the game.
- Every build is served under `/web/v/<build id>/…` so browsers never keep an
  old module; `build_site.py --muted` makes silent local test builds.
- Rejoining a running match (page refresh, app restart) now gets
  `<RECONNECT/>` on the first poll when the shown snapshot is past state 11;
  the client's `Game.Handle_RECONNECT` rebuilds the standings, map layers and
  the open question window. Before, the top bar and area colours stayed empty
  and a rejoin during a number-question result threw an error.

## 2026-12-12 — 4-player matches in the web client

- `web-revival/add_player4.py` generates the art from the player's own SWFs:
  an orange fourth frame for every red/green/blue graphic (match, skin,
  soldiers, castles, map arrows, game over), extra area-disc/value/answer
  button frames, a "IV" rank, and a fourth instance of each per-player slot.
- `web-revival/patch-src/four_players.py` (decompiled sources, ignored by git)
  imports the script changes into triviador, uibase (castle colour) and
  gameover. Run it after `add_player4.py`, which starts from
  `web-revival/build/triviador.base.swf`.
- The stock client read an area's owner with a two-bit mask (`ac & 3`), so a
  fourth player's areas came through as unowned and the state update threw.
- The phone app still draws three players only: a match is 4-player only when
  `match_players` is 4 and every human in it logged in from the web client
  (user agent without "AdobeAIR"). A phone joining a friendly room drops the
  extra robot.
- Played in the browser pane: blitz from base selection to the podium, the
  start of a long campaign, and a 3-player blitz on the patched client.
- Not covered: a friendly room still invites at most two humans (the third
  seat beyond them is a robot), and chat can mute only two opponents.

