# Dreamview

A small Windows app that makes Govee lights follow the game on screen, and pulses them red on a missile warning in Star Citizen, and turns them
yellow or red as your ship is damaged or runs low.
It talks to the light over your own network. It needs no Govee PC software, account or cloud; the internet is only used to look for updates. Personal project, not made or endorsed by
Govee or Cloud Imperium Games.

> **Status: 0.12.0.** Finding a real light works. Showing colors on one, and playing with it, are not confirmed yet.

## Set up

1. In the Govee Home phone app, open the light's settings and switch on **LAN Control**. The light and the PC must be on the same network.
2. Download and open [Dreamview-Setup.exe](https://github.com/Aggressivepillow/Dreamview/releases/latest/download/Dreamview-Setup.exe). It is not
   signed, so Windows may warn: choose More info, then Run anyway. Start Dreamview and press **Find my lights**. If Windows asks about the firewall, allow private networks.
3. Choose a light under **Light** and press **Test this light for 8 seconds**: left red, top green, right blue, bottom white (a strip: left half red,
   right half blue). If a side is wrong, change the corner or direction. Give it a name and its screen, then do the next light.
4. For the missile warning: in Star Citizen set Game Telemetry to Yes and Local Services Access to Local Only, then paste the Game Telemetry
   Passphrase and press Enter. It is saved encrypted for your Windows account and stays after you close or update the app.

**Ship warnings:** under **What this light shows**, each light can turn yellow, then red, for low ship health (the default), shields, hydrogen
fuel, quantum fuel or your own health, with its own two percentages. It needs the passphrase from step 4. The game reports one health number for the
whole ship, not the hull alone, and does not say which colors its own screen would use, so set the percentages to taste. Tick **Show it as a level bar** to fill the light in blue (or your color) and let it drop as the number falls: around a
screen it drains from the top down, a strip from right to left. Dreamview shows the numbers it
is receiving under the passphrase.

**PC lights:** press **Add PC lights** in Dreamview (**Update the PC engine** if you have it). This installs the PC engine,
[ClosedRGB](https://github.com/Aggressivepillow/ClosedRGB) (free software under the GPL, with its own license), which comes in Dreamview's own
download with its source and asks for administrator rights once. Dreamview then has the controls: **PC lighting** (effect, colors,
speed and brightness for all devices or one, then **Apply to my PC**), **Cooler screen** and **PC lighting profiles** (save, load, back up, reconnect).
Fan speeds, water temperatures, the cooler screen preview and the engine's log are still only in ClosedRGB's own window, which Dreamview can open. The
lights then follow the colors of Star Citizen (or of any game, if you switch that limit off) and pulse red on a missile warning, and the RAM can show your ship shields as a level bar (blue, then
yellow and red). Each has its own switch. Removing Dreamview leaves the engine installed; its `uninstall.bat` stays in
`%LOCALAPPDATA%\Programs\Dreamview\pc-engine`.

**Brighter, stronger colors:** under *What linked lights do*, move **Color punch in games** to the right.

**Start with Windows:** on at first, and it opens in the tray, next to the clock. Switch it off at the bottom of Dreamview. Uninstalling removes it too.

**Tray:** minimizing or closing Dreamview hides it in the tray, where it keeps running. Click its icon to open it, right-click for lights on or off and Quit.
To make the X button end Dreamview instead, switch that off at the bottom of the window.

**A light shows the wrong color:** *What each light is being sent* shows the colors going to every light and which screen edge they come from. If those look right
and the light does not, the cause is the light or the network, not the screen.

**Updates:** when a new version is out, a purple button appears at the top of Dreamview. **Check for updates**, next to Turn on, looks right away. Press it once; your choices and passphrase stay.

## How it works

- **Linked or unlinked:** a linked light follows the game, and shows a color of your choice (turquoise at first) while there is none. An unlinked one shows its own color or a slow animation, and neither the screen nor a
  missile warning changes it (a ship warning does, if you give it one). One still color stays on after Dreamview closes; animations need it open.
- **Screen colors:** Windows' Desktop Duplication gives the picture on the graphics card, the card shrinks it, and about 80 pixels across are
  read 20 times a second. Nothing goes inside the game and no picture is saved or sent. It stops when no game fills the screen.
- **Missile warning:** CIG's official local telemetry, read only. The game sends one "incoming missile" light. It does not say whether that
  means a lock or a missile in the air. The red pulses 1.5 times a second, under the limit of 3 for people sensitive to flashing;
  a steady red can be chosen.
- **The light:** Govee's documented LAN commands, plus its undocumented color stream. A Govee update could break that. Lights never confirm a
  command, so the app cannot tell whether one arrived.

## For developers

```powershell
python -m pip install -r requirements.txt
python launch.py
python -m unittest discover -s tests
```

`docs/HANDOFF.md` has the state and next step. Code is MIT (`LICENSE`); the telemetry schema keeps CIG's terms (`third_party/`). Qt is used
under the LGPL.
