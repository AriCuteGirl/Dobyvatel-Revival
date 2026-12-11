# Dobyvatel 2019.04.17 protocol

## Client routing
`assets/client/clientparams_cz.xml` supplies `SERVERADDRESS`, `HTTPPORT`, and the external-data base URL. The current 64-bit revival build uses clear-text HTTP so an IP address and one TCP port are enough.

## Game transport
- Endpoint: `POST http://HOST:PORT/game?CID=<id>&CH=<C|L|H>&MN=<n>&TRY=<n>`
- Frame: 4-byte **little-endian** `((entire_frame_length << 8) | flags)`, followed by an 8-byte nonce and payload.
- Payload: ChaCha8-encrypted XML. The bootstrap key is bytes `01..20` hex.
- `C` is command/reply, `L` is the long-poll state channel, and `H` is the auxiliary poll channel.
- Login starts with `<LOGIN .../>`; the reply assigns `CID`. Subsequent `L` snapshots carry `STATE`, `GAMEPARAMS`, `MYDATA`, and screen-specific tags.

## HTTP account API
`POST /mobil.php` uses JSON. Implemented commands:
- `login`: `loginname` + `password`; first use creates an account, later use signs in.
- `register_guid` / `login_guid`: legacy device-local guest accounts.
- `ping`.

Passwords are PBKDF2-SHA256 hashes with per-account random salt. Accounts persist in `server/data/accounts.json` with mode 0600.

## Verified local flow
Waydroid has completed: launch → username/password account creation → village → room list → waiting room → three-player map → base selection → three numeric trivia/conquest rounds → podium/results → return to village. The two other players are server bots. Login tickets bind `/mobil.php` authentication to the encrypted `/game` login and are single-use.

## Match-state details recovered from the client
- Starting-territory turns are separate states: `ST="1,1,1"` requests a choice and `ST="1,1,3"` displays its result. Bots need both phases just like humans.
- `SEL` is exactly three one-byte area values (six hexadecimal characters). `B` uses `area | (base_state << 6)`; an intact new base has `base_state=0`.
- The Czech map has 15 areas. This is confirmed both by
  `Semu.map_areanum = 15` and `gfx/maps/cz.swf` exporting exactly
  `MARKER1..MARKER15`. `AA` and `CMD AVAILABLE` therefore use bits 0–14
  (`007fff` before selection), and `A` is exactly 15 bytes. Advertising area
  16 or above makes selection animation target a missing marker.
- `READY` may arrive as a command-channel `<READY/>` or as `<LISTEN READY="1"/>` on the long-poll channel. Both forms acknowledge only the generation already delivered to that client.
- Room-creation `RULES="2"` configures the friendly-room UI. In-match `PLAYERS RULES="0,0"` is a different field and selects the ordinary three-player map behavior.
- `MYDATA ULS` is the 21-entry village-building unlock/intact gate. `CASTLELEVEL` and `HFS` alone do not make locked buildings render as usable.

Numeric estimate questions use `TIPQUESTION`, `CMD="TIP"`, `TIPINFO`, and
`TIPRESULT`. The revival question data lives in `server/questions_cz.json`; one
question is shared by every participant in a match and recent IDs are excluded
from the next random draw.

## Full match state machine
The server mirrors `Semu.HandleGamePhase`. `ST="state,round,phase"`; every
emitted phase waits for all humans' READY, or for the awaited command.
- `11` prepare → `1` bases (`SELECT` per player) → rule 0: `2` spreading
  (three selections, then `QUESTION` + `CMD ANSWER` to all, `ANSWERRESULT`)
  → `3` numeric free areas (`FAO` = win order) → `4` war → `5` tiebreak if
  scores tie → `15` `GAMEOVER` → `16`.
- War: `CP="lpnum,nextplayer,defender"`, `WO` is the war order
  (`123231312132213321` long, `123231312444` blitz). Phases: 1 select,
  3 attack, 4 MC question with `OPPONENT`, 6 result, 10/12 numeric tiebreak,
  15 castle tower destroyed, 17 own tower rebuilt, 21 turn result.
- `A` byte: owner in bits 0–1, value code in bits 4–6 (1=1000 castle,
  2=400, 4=200), fortress bit 7. Clients answer with `SELECT AREA`,
  `TIP TIP`, and `ANSWER ANSWER` (1–4).
