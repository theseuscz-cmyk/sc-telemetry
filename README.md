# SC Telemetry – aUEC balance tracker for Star Citizen

🇬🇧 English · 🇨🇿 [Česky](README.cs.md)

> Fan project, not affiliated with Cloud Imperium Games. Star Citizen® is a trademark of Cloud Imperium
> Rights LLC. The app only reads data the game itself offers on your PC – it sends nothing anywhere and
> doesn't touch the game.
> It only goes online when you click "Check for updates" (asks GitHub whether a new version is out).

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/dashboard-light.jpg">
  <img alt="SC Telemetry dashboard – live balance, sections, sessions, savings goal and ship rentals" src="docs/live.gif">
</picture>

A small Windows tray app that tracks your **aUEC balance** from the game's local telemetry and works out
**where the money came from and went** by reading `Game.log`:

- current balance, last hour, this / last play session (incl. aUEC/h); balance chart over play time only,
  per hour, per session and **per section**; tint by your own **play styles** (name + colour, up to 8)
- transactions sorted into sections – **TDD trading, vehicles, purchases, sales, contracts, upkeep**
  (fuel / ammo, ASOP terminal, food stands), mining / refinery (incl. refinery sales), ship rentals –
  anything unknown lands in *Unassigned*
  and can be sorted by hand
- **TDD overview**: trade runs (FIFO buy → sell, even weeks apart; split sales grouped), margins per
  commodity, routes, price history, unsold cargo with write-off for lost cargo
- **combat**: NPC kills via the *Call to Arms* contract reward, own deaths, times downed
- **savings goal**: how much is left and an ETA at the pace of the last hour / session / 3 sessions
- **ship rentals**: countdown to the end of each rental (read from the log, incl. free IAE rentals;
  manual entry too)
- **refinery**: a paid work order is offered for a countdown (type in the time from the terminal) and
  you get a browser notification when it's done
- **expedition stopwatch**: named phases (e.g. mining, haul, refinery), optional start on hangar
  departure clearance, SCU at the end → SCU/h; refinery orders appear in the phase list by themselves
- **blueprints** (`/blueprinty`): every blueprint you received, read from the log incl. older log backups;
  armour as a set × piece grid, the rest by the game's own item type (ship weapons, components, mining…),
  with your own notes; anything missing from the log (older or deleted logs) can be added by hand or ticked
  off in a catalog of every craftable blueprint in the game; **recipes** for every blueprint (slots, resources
  in SCU, minimum quality, what the resource quality changes on the item, craft time) and a **crafting plan**
  that adds up the resources you need. After a game patch the app re-reads catalog and recipes from your own
  game files; a recipe can also be edited by hand
- **bug reports** (`/reporty`): press **Pause** in the game – the app beeps and saves what happened around that
  moment: a Game.log excerpt (5 min before, 30 s after) with your character name, GEID and account replaced, a
  summary (build, shard, game notifications, errors, disconnects) and a timeline from telemetry (location, ship,
  quantum travel, tracked contract, events; with *Game Telemetry Debug Info* on also ping and server FPS),
  plus a **screenshot** of the game screen at the key press and your own in-game screenshots (PrintScreen) from
  10 min before to 15 min after – tick the ones to attach (unticked by default: screenshots can show your name
  or chat). That is usually all you need to **Contribute** to an existing issue. For a new one, open the form
  laid out like the Issue Council (category, title, steps, what happened, expected, workaround, severity) with
  live character counters, and copy it field by field. Nothing is sent anywhere – you submit it yourself. The
  shortcut can be changed on the page
- **resources** (`/suroviny`): your own notes on where to find what
- dark / light theme, **English / Czech** UI, opens on your second monitor when the game starts
  (single monitor: click the tray icon); cards that aren't in use fold into buttons

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/tdd-light.jpg">
  <img alt="TDD overview – profit per commodity, trade runs, routes, price history and unsold cargo" src="docs/tdd.jpg">
</picture>

The app has a dark and a light theme – the pictures follow your GitHub theme.

## Install

1. Download `SC-Telemetry-Setup-<version>.exe` from [Releases](../../releases) and run it.
   Windows may say "Windows protected your PC" (the installer isn't code-signed) →
   **More info → Run anyway**. No admin rights needed.
2. Tick start with Windows if you like.
3. *(Game 4.x only: keep the GRPC_CLIENT_SERVER_ENABLED variable checked and fully restart the RSI Launcher.)*
4. **Game version 5.0 and later:** in the game open **Options → Comms, FOIP, VR & Head Tracking**, scroll all the
   way down and switch **Game Telemetry** to **Yes** (leave **Local Services Access** on *Local Only* and **Game
   Telemetry Actions** on *No*; **Game Telemetry Debug Info** on *Yes* adds ping and server FPS to bug reports).
   Then click the button next to **Game Telemetry Passphrase** – the game generates a passphrase (a new one any
   time via **Regenerate**). The app reads it from the game profile by itself; if it can't, a yellow bar shows
   where to paste it. The passphrase stays on your PC and is not your RSI account password – keep it out of
   screenshots and streams.
5. Start the game. The tray icon turns green; click it to open the charts.

> ℹ️ The app uses the game's **official Telemetry API** (since 5.0, [CIG docs](https://developers.robertsspaceindustries.com/sc/sdk/5.0.0/telemetry/)).
> CIG doesn't guarantee compatibility between game versions, and on **PTU** the API may be off. Without
> telemetry no balance is recorded, so no balance, sections or TDD stats either; your collected history stays
> viewable. The app detects this and shows "game is running, but telemetry is unavailable" (and what to do
> when the passphrase is missing).

- Game language: **English and Czech**. Contract accept / complete is verified in both; the English
  format of the *Call to Arms* kill reward hasn't been seen yet (a generic "N aUEC" notification match is
  in place). Other game languages: everything works except contracts / rewards, which end up in
  *Unassigned*.
- Your data lives in `%LOCALAPPDATA%\SC Telemetry`. Updates don't touch it; the first start of a new
  version backs up the database into `zalohy` (last 3 kept). Uninstall asks whether to delete the data –
  default is No.

## Who is this for

I make SC Telemetry primarily for myself, based on what I need in my own play. I share it because it
might be useful to someone else too. Ideas and bug reports are welcome ([Issues](../../issues)); I'll try to
fix bugs, but new features based on feedback aren't guaranteed – they'll come when I want them myself or
when they make sense to me.

If you want to change it your way, take the source – the [MIT](LICENSE) license allows it. Exception: `proto/`
(official telemetry schema from the [Star Citizen SDK](https://github.com/cig-oss/starcitizen-sdk), unchanged) and
`gen/` (code generated from it) are under RSI's licence – see [proto/LICENSE-RSI.txt](proto/LICENSE-RSI.txt).

## Run from source / build

Python 3.12+:

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\pythonw tray.py          # data goes to .\data next to the code
```

Installer: `pip install pyinstaller`, [Inno Setup 6](https://jrsoftware.org/isinfo.php), then
`powershell -ExecutionPolicy Bypass -File build.ps1` → `dist\SC-Telemetry-Setup-<version>.exe`.
Version is in `VERSION`. Detailed technical notes (matching rules, schema checks after patches) are in the
[Czech README](README.cs.md); code comments are in Czech too.

## Also by the author

🧠 **[NeuronIdle: AI Tycoon](https://neuronidle.com/?utm_source=sc-telemetry&utm_medium=github&utm_campaign=cross-promo)** – an idle tycoon where you train your own AI models.
No two are ever the same: configure, optimize, experiment, sell.
Free on [Google Play](https://play.google.com/store/apps/details?id=com.nuroidle&referrer=utm_source%3Dsc-telemetry%26utm_medium%3Dgithub%26utm_campaign%3Dcross-promo).
