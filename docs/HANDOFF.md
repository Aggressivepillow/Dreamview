# Handoff

State as of 2026-12-31, version 0.1.0. This repository is public: never put names, addresses, device ids or secrets in it.

**Objective:** Govee lights that match the game on screen and pulse red on a missile warning, without Govee's software. Separate from the
owner's other app, Nexus, by their request (2026-12-31).

**The light it is made for:** Govee Gaming Light for Monitor G1 (H6609). A public list says it streams 10 sections over the network, checked on
hardware. Its starting corner and direction are not known, hence the test button.

| File | What |
|---|---|
| `dreamview/govee_lan.py` | Messages to the light, and finding lights |
| `dreamview/screen_capture.py` | Desktop Duplication and Direct3D through ctypes; is a game filling the screen |
| `dreamview/screen_colors.py` | Which pixels belong to which section; the red pulse |
| `dreamview/light_sync.py` | The background thread that puts these together |
| `dreamview/game_telemetry.py`, `official_schema.py` | The missile warning light |
| `dreamview/window.py`, `settings.py`, `passphrase_store.py` | The window and what it saves |

`official_schema.py` and `passphrase_store.py` come from Nexus.

**Tested:** unit tests with a stand-in light, screen and game server; `tests/test_windows.py` runs the real Windows calls in CI (see the latest Build run).

**Not tested:** a real light, a real game, HDR, frame rate cost while playing, and whether the game accepts Dreamview and Nexus at the
same time.

**Next step:** the owner tries it with the light.
