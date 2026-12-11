# Dobyvatel legacy Android recon

## Build and assets
- Input: `/home/ari/Stažené/Dobyvatel_2019.04.17_APKPure.apk`
- SHA-256: `efc13a1f5207353b3d54dec17e9c11daa2fe29beb7e8203e698219cc313bb925`
- AIR app id `com.triviador.trcz`; Android package `air.com.triviador.trcz`; version `2019.04.17`.
- The APK contains all game files (76 SWFs plus maps/UI). No OBB is needed.
- Original runtime was ARMv7; the working revival package is a captive AIR 51 64-bit build.

## Reverse engineering
FFDec output is under `recon/as3/`. The most useful protocol reference is `recon/as3/syscode_2019_04_17/scripts/syscode/Semu.as`, an embedded offline server emulator/state machine. Client game parsing is in `client/assets/modules/triviador/scripts/triviador/Game.as`.

The retired host was `dobyvatel.triviador.net`. Traffic uses JSON `/mobil.php`, several legacy PHP JSON endpoints, and ChaCha8-framed XML over HTTP `/game`. Full framing is documented in `PROTOCOL.md`.

## Runtime proof
Waydroid network: host `192.168.240.1`, guest `192.168.240.112`. Live captures prove the patched client contacts the local emulator. Verified screens are under `artifacts/`, including `village-retest.png`, `map-retest.png`, `account-login2.png`, and `question-live3.png`.
