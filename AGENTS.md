# Rules for any coding assistant (Claude Code, Codex)

Read `docs/HANDOFF.md` first and update it in the same pull request. One branch and pull request per change.

- **Network:** only private IPv4 addresses for lights, `127.0.0.1:2942` for the game. PC lights go through shared memory
  to ClosedRGB (`pc_link.py`), not a network. Listen only in `govee_lan.find`, after a click.
  The only use of the internet is GitHub's releases of this repository (`updates.py`) and of ClosedRGB, the PC engine (`pc_engine.py`):
  only after a click and only when the SHA-256 matches.
- **The game:** read only, through CIG's official telemetry. No game memory, injection, key presses or game actions.
- **The screen:** only the shrunk picture leaves the graphics card. Never save, send or log it.
- **The passphrase:** only DPAPI-encrypted (`passphrase_store.py`); never in settings, logs or messages.
- **Flashing:** keep the red under 3 flashes a second, with the steady choice.
- **Updates:** raise `VERSION` in every pull request that changes the app. Merging it to main publishes that version to installed copies.
  Never touch `%LOCALAPPDATA%\Dreamview` from the installer.
- No GPL code in this repository. The installer carries ClosedRGB, built from a pinned commit, and its source as a separate program (`installer/engine.ps1`). Python 3.12, no new dependency without a clear reason.
- Match the dense style. Logic stays out of `window.py`. Run `python -m unittest discover -s tests` before a commit.
- Say what was really tested. A stand-in or CI is not the owner's light, PC or game.
