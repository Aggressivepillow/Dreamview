# Handoff

State as of 2027-01-01, version 0.13.0. This repository is public: never put names, addresses, device ids or secrets in it.

**Objective:** Govee lights that match the game on screen and pulse red on a missile warning and turn yellow or red on low ship readings, without Govee's software. Separate from the
owner's other app, Nexus, by their request (2026-12-31).

**The light it is made for:** Govee Gaming Light for Monitor G1 (H6609). A public list says it streams 10 sections over the network, checked on
hardware. Its starting corner and direction are not known, hence the test button. The owner has three
Govee lights (top, bottom, under the desk); the models of the other two and what each should follow are not known yet.

| File | What |
|---|---|
| `dreamview/govee_lan.py` | Messages to the light, and finding lights |
| `dreamview/screen_capture.py` | Desktop Duplication and Direct3D through ctypes; is a game filling the screen |
| `dreamview/screen_colors.py` | Which pixels belong to which section; the red pulse |
| `dreamview/effects.py` | What an unlinked light shows by itself |
| `dreamview/light_sync.py` | `Sync`: one light and its next step. `Rig`: the one thread for all lights. `Screens`: one shared capture per screen, as Windows allows no more |
| `dreamview/game_telemetry.py`, `official_schema.py` | The missile warning light, and the gauges a light can warn about |
| `dreamview/pc_link.py` | PC lights through ClosedRGB: a shared memory block with the game color or warning red |
| `dreamview/pc_status.py` | Temperatures, fan speeds and the cooler picture from the engine |
| `dreamview/pc_lighting.py`, `pc_panel.py` | The PC's own lighting in ClosedRGB's files, and the cards for it |
| `dreamview/startup.py` | Starting with Windows, and asking the Dreamview that is already open to show its window |
| `dreamview/updates.py` | Finds, checks and starts a newer installer from GitHub releases |
| `installer/` | Inno Setup script (per user, no administrator) and its CI check |
| `.github/workflows/release.yml` | Publishes the installer when a new `VERSION` reaches main |
| `dreamview/window.py`, `settings.py`, `passphrase_store.py` | The window and what it saves |

`official_schema.py` and `passphrase_store.py` come from Nexus.

**Tested:** unit tests with a stand-in light, screen and game server; `tests/test_windows.py` runs the real Windows calls in CI (see the latest Build run).

**On the owner's PC:** 0.1.0 found the H6609. **Not tested:** colors on a real light, several real lights, a real game, HDR, frame rate cost while playing, and whether the game accepts Dreamview and Nexus at the
same time.

**First game result (0.3.0):** the lights did not change in World of Warcraft at first, which only has windowed full screen, and later did. Cause
not confirmed on the owner's PC. 0.4.0 no longer judges by the one window at the middle of the screen, allows a few pixels' gap, ignores overlays, and the status
line names the window in the way.

**The owner's wish:** monitors turquoise without a game and matching it with one; the light under the desk always purple, so unlinked.

**Top light purple in dark scenes (reported on 0.6.0):** likely a faint tint, strengthened by the color boost, which an LED shows as purple.
0.6.1 fades near-black to off. Not confirmed on the light: if it stays purple on a fully black screen, the cause is something else.

**Top strip stayed purple:** found on 0.7.1: Dreamview had only two of the three lights (under the desk and the bottom monitor); the top one had never been found by the search,
so it kept its own color. The owner then reported that all seem to work.

**Close to tray (0.8.0):** the X button hides the window by default; Quit on the tray icon ends Dreamview, as do signing out and an update.

**Ship warnings (0.9.0):** each light can warn (yellow, then red, steady) for ship health, shields, hydrogen fuel, quantum fuel or the player's health.
Linked lights default to ship health at 75% and 40%; these thresholds are our guess, not the game's. The telemetry has one health number for the whole
ship, not the hull alone. A light can instead show a level bar (`bar`). A missile warning wins over both. Not tried in a real game. `lamp.source` is `'gauge'` while one shows.

**One app (owner approved 2027-01-01):** the owner uses only Dreamview; ClosedRGB stays a separate GPL program shipped as its "PC engine". 0.11.0 installs or updates it and
opens its window from the PC lights card (`pc_engine.py`; needs a ClosedRGB release of 1.1.0 or newer). Not tried on the owner's PC.

**PC lighting controls (0.14.0, owner: everything under one roof):** `pc_lighting.py` writes ClosedRGB's own files in `%APPDATA%\ClosedRGB` (the `Startup`
profile, named profiles, `ryujin-lcd.txt`, `reconnect.request`, `backup\`), which the running engine picks up; no engine change. `pc_panel.py` is the cards,
shown only with the engine installed. Apply both shows and saves; the first change keeps the earlier lighting as "Before Dreamview". A profile written by
`pc_lighting.py` was read back by the engine's real `Profile.cpp` built on Linux. Not tried on the owner's PC. 

**One download (0.15.0, owner: "lets bundle both"):** 0.15.0 first put the pinned ClosedRGB 1.1.0 release in `{app}\pc-engine` at build time,
with its source and the PawnIO modules' source (GPL and LGPL), without PawnIO's own installer (its install.bat fetches that only where missing). The button
runs that copy; running from source still downloads. To ship a newer engine, change the version and commit in `engine.ps1`. Not tried on the owner's PC.

**Only Dreamview (0.16.0, owner: one app with everything):** needs the engine from ClosedRGB 1.2.0 (commit in `engine.ps1`, now built from source in CI, so no
ClosedRGB tag is needed). The engine comes without its window and so without its tray icon; installing it removes an earlier window. `pc_status.py` reads
temperatures, fan speeds and the live cooler picture from `Local\\ClosedRGB_Status` (the engine's `include/StatusLink.h`), filled only while Dreamview holds
`Local\\DreamviewWatching`. Effect presets and the log are in Dreamview. Deliberately left out, as they did nothing to the hardware or were placeholders: the older
preview-only screen layouts, the made-up audio demo, sync groups, the GUI's own size and theme. Also left out: "colour from temperature". Names on disk and in
Windows (`ClosedRGB` folder and task) are unchanged so settings carry over. Not tried on the owner's PC.

**PC lights only in Star Citizen (0.13.0, owner's request):** game colors go to the PC only while the front window filling a followed screen is `StarCitizen.exe`
(process list, the game is not opened). A switch, on by default. Govee lights are unaffected. Not tried with the real game.

**PC lights (0.10.0):** OpenRGB was replaced by ClosedRGB (its `include/GameLink.h` has the block's layout; needs ClosedRGB 1.1.0). The game color is the average of
what linked lights take from the screen, so it needs screen matching on. Switches for colors, missile and
the RAM shield bar (`Rig.shields`, the same default thresholds as the Govee bar; which end of a stick is the bottom is unknown, hence a switch). Not tried on the owner's PC.

**Color punch (0.12.0):** the owner wanted game colors more in your face with brightness at maximum. A slider (default 50) strengthens color and raises dim ones; near black still
fades to off. Not seen on their lights.

**Settings:** each light has its own name, address, screen, layout and sections; the rest is shared. A 0.1.0 file is read as one light. The light's
own id is saved on the PC only, so a new address from the router keeps its choices.

**Next step:** the owner confirms each light follows as wanted (monitors match, under the desk purple and unlinked). The installer is not code signed.
