# Vietnam War — Save Editor

A standalone save editor for **Vietnam War** (ThoriumGameLab). The game stores its
save state in the Windows registry under
`HKEY_CURRENT_USER\SOFTWARE\ThoriumGameLab\Vietnam War`, and this tool reads and
writes those values through a tabbed GUI.

![tabs: Character · Resources · Skills · Weapons · Campaign · Bases · Units · StayDead · Raw](https://img.shields.io/badge/tabs-9-blue)

## ⚠️ Read this first — many settings may not work

The save contains **thousands** of registry values, and this editor surfaces a
large number of them. **Because there are so many settings, expect that a good
portion of them will not do what you hope** — some are:

- **read-only in practice** — the game recomputes or overwrites them on load,
- **derived** from other state, so editing them alone has no effect or gets reverted,
- **cosmetic or unused** leftovers,
- **interdependent** — changing one without its siblings can be ignored or cause odd behavior.

The values with obvious, reliable effects are the common ones (cash, skills, base
ownership, health, weapons). The deeper you go — particularly the **Units** tab
(convoys, squads, heli groups, positions) and obscure counters — the more
hit-or-miss it gets. **This is exploratory.** Treat every edit as "try it and see,"
not "guaranteed to work."

**Always make a backup first** (there's a Backup button, and see below).

## Features

- **Character** — health, deaths, kills, rank, branch, squad size, position, flags
- **Resources** — cash, bank, raw materials, and base stockpiles (wood, stone, food, fuel, water, munitions, build supplies, reinforcement points)
- **Skills** — every character skill as an editable value, plus Max-All / Zero-All
- **Weapons** — equipped weapon / equipment slot IDs, grenades, condition
- **Campaign** — game clock, war-status counters, region points, province flags
- **Bases** — list + interactive map of all USA and VC bases; set faction per-base or in bulk; favorites
- **Units** — indexed world objects: US/VC convoys, heli groups, US/VC squads (HP, type, position), and abandoned-base flags
- **StayDead** — companion state for the StayDead mod (`SD_*` keys)
- **Raw** — search and edit *any* registry value directly

## Usage

### Option A — the .exe (no Python needed)

1. Download `VietnamWarSaveEditor.exe`.
2. **Load a save in-game at least once** so the registry keys exist.
3. Run the .exe. For the base map background and base names to appear, place the
   exe in your game folder alongside (optional) `mapnorth.png`, `mapsouth.png`, and
   `BasesExport.json`. Without those, everything else still works — you just lose the
   map image and friendly base names.
4. Edit values, then click **Save All** (or Apply in per-item dialogs).

> The .exe is unsigned, so Windows SmartScreen may warn on first run
> ("More info → Run anyway"). It's a PyInstaller build of `SaveEditor.py` in this repo.

### Option B — run the Python script

Requires Python 3.10+ with `tkinter` (bundled with the standard Windows installer)
and Pillow for the map image:

```
pip install pillow
python SaveEditor.py
```

## Backups

- Click **Backup** to dump every registry value under the game's key to a
  timestamped JSON file in a `SaveBackups/` folder next to the editor.
- The editor only ever writes to `HKEY_CURRENT_USER`, so a bad edit can't touch
  anything outside the game's own save. Still — **back up before experimenting.**

## Notes

- **Floats vs ints:** most skills and progression stats are stored as IEEE-754
  float32 bit patterns inside `REG_DWORD` values; the editor handles the conversion.
- **Coordinates are signed:** world positions are signed int32 packed into DWORDs
  (e.g. `4294960154` = `-7142`); the Units tab shows and writes the real signed value.
- Everything the editor doesn't have a dedicated field for is reachable from the
  **Raw** tab.

## Disclaimer

Unofficial fan tool, not affiliated with ThoriumGameLab. Editing saves can corrupt
them or produce unexpected in-game behavior. Use at your own risk, and keep backups.
