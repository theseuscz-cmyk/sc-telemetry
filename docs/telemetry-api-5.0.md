# Star Citizen Telemetry API 5.0 – reference notes

Summary of the official Telemetry API as announced on 18 Dec 2026, and what it means for SC Telemetry.
Source of truth is always the official docs and the proto files of the current game release; this file is
a digest so the details don't have to be looked up again.

- Announcement: https://robertsspaceindustries.com/en/comm-link/transmission/21500-Introducing-Telemetry-StarDeck
- Docs: https://developers.robertsspaceindustries.com/sc/sdk/5.0.0/telemetry/
- API reference: https://developers.robertsspaceindustries.com/sc/sdk/5.0.0/api/
- SDK (protos + Telemetry Viewer, one release per game release): https://github.com/cig-oss/starcitizen-sdk
  (first release `sc-5.0.4`; protos in `crates/sc-telemetry-proto/proto/sc/game/telemetry/v1/`)
- StarDeck (official Stream Deck plugin, open source): https://github.com/cig-oss/sc-stardeck-plugin

## Connection

- gRPC server hosted by the game client on `127.0.0.1:2942`, package `sc.game.telemetry.v1`
  (same as the undocumented 4.x service the app already uses). Several clients can connect at once.
- No backward-compatibility guarantee between game releases: use the protos of the players' game release.
- Methods: `TelemetryStream` (frame every 50 ms = 20 Hz by default), `ListTriggerableActions`, `TriggerGameAction`.

### Passphrase (new, required)

- Every call must send gRPC metadata `authorization: Bearer <passphrase>` (`Bearer` is case-sensitive).
- It is a local pairing key between the game and apps on the PC, **not** the RSI account password.
- Status codes: `UNAUTHENTICATED` = missing or wrong; `RESOURCE_EXHAUSTED` = burst of wrong passphrases, every
  call fails for up to 1 s; `UNAVAILABLE` = the game has no passphrase yet.
- Regenerating the passphrase in the game closes open streams with `UNAUTHENTICATED`; retrying with the old one
  fails, the app must ask the player for the new one.

### Enabling (off by default)

In game: Options -> Comms, FOIP, VR & Head Tracking:

| Setting | Effect |
|---|---|
| Local Services Access | "Local Only" = only connections from this PC |
| Game Telemetry | turns the service on (listens on 127.0.0.1:2942 at once) |
| Game Telemetry Actions | lets apps trigger game actions (off by default) |
| Game Telemetry Debug Info | adds debug statistics to frames (off by default) |
| Game Telemetry Passphrase | the passphrase to copy into apps |
| New Game Telemetry Passphrase | regenerate; closes open streams |

Or in `StarCitizen\LIVE\user.cfg` (also typable in the console without `=`):

```
server.game.telemetry.enabled = 1
server.game.telemetry.passphrase = MySecret123      ; up to 128 printable ASCII chars
server.game.telemetry.stream.interval.ms = 50
server.game.telemetry.debug.displayinfo = 1
server.game.telemetry.trigger.actions.enabled = 1
```

Empty passphrase -> the game generates one and saves it in the profile: verified 19 Dec 2026 on LIVE 5.0 –
`LIVE\user\client\0\Profiles\default\attributes.xml`, `<Attr name="GameTelemetryPassphrase" value="…"/>` (next to
`GameTelemetryEnabled`, `GameTelemetryDebugInfo`, `GameTelemetryTriggerActions`). The app reads it from there.
The connection is not encrypted; allowing other computers exposes passphrase and telemetry on the network.

### Acceptable use

For hardware integration and companion apps. Not for automating gameplay, unfair advantage, abuse or hacking.
CIG may remove parts of the API that are abused. Game actions are heavily rate limited and exclude combat actions.

## Frame contents (proto 5.0.4)

A frame carries only the parts that apply to the player's situation (on foot, EVA, seated).

| Part | Filled when | Contents |
|---|---|---|
| `header` | always | `sequence` (+1 per frame; stops = frozen stream), `game_time_unix_ms` |
| `game` | always, also in menus | `state` (FRONT_END / LOADING / IN_GAME), `menu_open` (pause menu), `game_mode` (e.g. "SC_Default", "EA_Duel"), `debug` |
| `actor` | a local player exists | `vitals`, `state`, `environment` |
| `vehicle` | seated at a vehicle's controls | `state` (identity, health, shields, doors, annunciators, power, master mode, flight, quantum travel) |
| `weapons` | weapon controls available | preset group, per-weapon status, settings, countermeasures |
| `turret` | operating a manned turret | `light_amplification` |
| `events` | something happened since the last frame | spawn, dead, enter seat, leave seat, respawn, downed |
| `force_feedback` | not filled yet | axis resistance/damping, gunfire, stick shaker |

A frame without `actor` means no player yet (e.g. main menu), not a lost connection.

### actor.state (ActorState)

| Field | Notes |
|---|---|
| `locomotion` (1) | ON_FOOT / EVA / SEATED |
| `crew_role` (2), `seat_name` (3) | only when seated |
| `uec_balance` (4) | **int64, unchanged field number** – the app's main input |
| `operator_mode` (5) | INACTIVE, FLIGHT, COMBAT, TURRET, MISSILE, SCANNING, MINING, QUANTUM_NAVIGATION, REFUEL, SALVAGE |
| `location` (6) | `hierarchy[]` outermost first (system, planet, moon, local location), each `{id, display_name}`; `jurisdiction`; `armistice_zone`. Cut at the first location hidden from the star map. |
| `tracked_contract` (7) | only while tracking one; `revision` + `details` sent once per revision (keep the last): `contract_id`, `title`, `giver_name`, `current_objective.text`, `objectives_completed`, `objectives_total`, `ends_at_unix_ms`. **No reward amount.** |
| `crime_stat` (8) | as the HUD shows it, 0 = none |
| `player_name` (9) | player handle – **never store it** |

### actor.vitals / environment

Health, oxygen, hunger, thirst, body temperature (Gauge current/max), heart rate, gravity (G), pressure (atm),
intoxication level 0–3; external temperature, radiation rate, breathable atmosphere.

### vehicle.state (VehicleState)

- `name` (localized, e.g. "RSI Aurora Mk I MR"), `class_name` ("RSI_Aurora_MR"), `manufacturer`, `type`
  (SPACESHIP / GROUND / GRAVLEV / BOAT), `lights_enabled`, `health` 0–1.
- `flight.instruments`: `speed` (m/s), `hydrogen_fuel` 0–1, `quantum_fuel` 0–1 (optional), `g_meter`, `boost`,
  `altitude` (near a planet), `radar_altitude`, `vertical_speed_indicator`, `atmospheric_density`, `heading` 0–360.
- `flight.state`: `is_landed`, gear, VTOL, transformation. `flight.settings`: IFCS toggles.
- `quantum_travel`: `state` (OFF / IDLE / ALIGNING / TRAVELING / COOLDOWN), `spool_ratio`, `calibration_ratio`,
  `destination` (while aligning/traveling to a visible named location), `eta_seconds`, `remaining_distance_m`.
- `shields` (level + faces), `power` (per system group), `annunciators`, `doors`, `master_mode` (NAV / SCM / STEALTH).

### game.debug (only with Debug Info on, refreshed ~1/s)

FPS, frame / main thread / render thread / GPU times, VRAM, network (`ping_ms`, packet loss, bitrate),
server performance (fps, frame times, hitches), `universe_time_unix_ms`, `shard_id`, `shard_name`.

### Not in the API

- No X/Y/Z coordinates, no velocity vector (only speed and heading).
- No kill events (NPC kills stay in Game.log), no contract rewards, no shop / trade data.
- `ACTOR_DEAD` did not arrive on a real death on LIVE 4.x (27 Nov 2026; `DOWNED` did). Deaths are counted from
  Game.log; plan: use `DEAD` / `RESPAWN` as a second source once verified on 5.0 (see TODO.md).

## What it means for SC Telemetry

Status 19 Dec 2026: 5.0 went LIVE (build 13468618, 5.0.205) without a PTU test of the API. Its embedded proto
descriptor is identical to SDK `sc-5.0.4`. Item 1 below is implemented (not yet tested against the real game);
open checks are in TODO.md, section "Další verze". In the 5.0 exe: the server answers UNAVAILABLE with
"Game telemetry has no passphrase yet. Retry later."; the passphrase is in the profile attribute `GameTelemetryPassphrase`
(verified, the app connected with it at the first try); `GRPC_CLIENT_SERVER_ENABLED` still appears once (effect unknown).

1. **Required before 5.0 LIVE:** send the `authorization` header; passphrase input in the app (stored in `data/`,
   never returned by the app's API); read it from `user.cfg` if set; banner on `UNAUTHENTICATED` with how-to;
   replace `proto/` with the official 5.0.4 protos and regenerate `gen/`; README how-to;
   mark `zapnout-telemetrii.ps1` (4.x env variable) as obsolete. Don't write to `user.cfg` ourselves.
2. **Verify on PTU:** where the options are, where a generated passphrase is stored, whether 4.x LIVE ignores the
   header.
3. **Later uses:** session pause from `game.state` / `game_mode` instead of Game.log; travel journal and TDD
   terminal names from `location`; QT distance from `quantum_travel`; ship name for expeditions; mining time from
   `operator_mode`; contract matching help from `tracked_contract`; shard / ping for the Issue Reporter.
4. **Not planned:** `TriggerGameAction` (Karel postponed indefinitely).
