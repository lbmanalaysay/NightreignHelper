# Nightreign Helper

An on-screen companion for **Elden Ring: Nightreign** on Windows: a map that fills itself in, a ring countdown, and quick hints about the weapons you find.

It only looks at the screen. It does not read the game's memory or change its files.

**[Download the latest version](../../releases/latest)**

## What it does

| | |
|---|---|
| **Map** | Recognizes the map, Nightlord, your spawn and building icons, narrows down which of the 520 map patterns (The Forsaken Hollows included, marked "-DLC") you got, and labels the places on your in-game map. |
| **Cleared places** | A place is taken off once the game shows its grace circle (a Sorcerer's Rise turns blue). |
| **Ring timer** | Starts from the Day banner, counts down to each ring closing and beeps before it does. |
| **Weapon hints** | ✔️ the stats suit your character well enough, ⭐ they suit it very well, 🧤 it is your character's favored weapon type. |
| **Fresh start** | Opening the Expeditions menu or the character screen clears the map and timer for the next run. |
| **Out of the way** | Overlays hide while you are in another program. |
| **Updates** | One button downloads the new version and restarts. |

## Start playing

1. Set the game to **borderless windowed**, in **English**, with Windows display scaling at **100%**.
2. Download `NightreignHelper-v<version>.exe` from [Releases](../../releases/latest) and run it. There is nothing to install.
3. In the helper, open **Hotkeys and controller** and set the buttons you want. None are set for you.
4. Play. Open your in-game map and the labels appear.

### "Windows protected your PC"

The exe is not code-signed, so Windows may warn the first time. Choose **More info → Run anyway**. With Smart App Control turned on, Windows may block it outright; then [build it yourself](#build-it-yourself).

## In the helper window

- **Map overlay:** *Find pattern* lets you say what you see if recognition is unsure. *Recognize again* starts over. *Edit alignment* lines the dots up with your map.
- **Ring timer:** *Start* and *Reset*, move or resize the timer on screen, pick your own warning sound and volume.
- **Armaments:** character detection, advanced mode (type and stats) and detailed scaling.
- **Something wrong?** *Save report for troubleshooting* makes one zip with the log, the picture it saw and your settings. It is not sent anywhere.

Settings are kept in `%LOCALAPPDATA%\Nightreign Armament Helper` (the folder name is from earlier versions).

## Good to know

- The only internet use is asking GitHub for a newer version when the helper starts, and fetching language data if it is missing.
- To keep a desktop shortcut working across updates, rename the exe to `NightreignHelper.exe` before making it.
- The overlays are left out of screenshots and recordings, so the helper never reads its own labels. Turn on *Show overlay in screenshots* to include them. Snipping Tool takes focus, which hides the overlays, so use `Win+PrtScn`.
- Items lying on the ground are hard to read; check them in your inventory.
- Want your own weapon hints? See [extensions](EXTENSIONS.md).

## Build it yourself

With [Python](https://www.python.org/downloads/) 3.10 or newer, download this repository (**Code → Download ZIP**), then run in its folder:

```powershell
py -m pip install -r requirements.txt
py -m PyInstaller --onefile --noconsole --icon=images/icon.ico --add-data "resources;resources" -n NightreignHelper main.py
```

The exe appears in `dist`.

**Maintainers:** raise `APP_VERSION` in `lib/constants.py` and push; GitHub builds and publishes the release. Tests: `py -m pip install -r requirements-dev.txt`, then `py -m pytest tests`.

## Credits

Nightreign Helper grew out of [AfonsoG6/NightreignArmamentHelper](https://github.com/AfonsoG6/NightreignArmamentHelper), which supplies the weapon hint core and its data. The map, timer, control window and updater were added here.

| Project | Used for |
|---|---|
| [AfonsoG6/NightreignArmamentHelper](https://github.com/AfonsoG6/NightreignArmamentHelper) | Weapon detection, data and overlay (MIT) |
| [NikVince/nightreign-map-router](https://github.com/NikVince/nightreign-map-router) | Map tiles, places and pattern data (MIT, [license](resources/maps/LICENSE-nightreign-map-router.txt)) |
| [thefifthmatt's map patterns](https://thefifthmatt.github.io/nightreign/) | Source of the pattern data, The Forsaken Hollows map and building icons |
| [andrii-baldyniuk/nightreign-seed-finder](https://github.com/andrii-baldyniuk/nightreign-seed-finder) | The Forsaken Hollows pattern data (community research) |
| [lud-berthe/nightreign-auto-timer](https://github.com/lud-berthe/nightreign-auto-timer) | The idea of reading the screen safely |
| [shahf215/Nightreign-Overlay](https://github.com/shahf215/Nightreign-Overlay) | Inspiration for the map overlay (no code used) |
| SKCrawford's detailed scaling extension | Basis of detailed scaling |
| [tesseract-ocr/tesseract](https://github.com/tesseract-ocr/tesseract), [tessdata](https://github.com/tesseract-ocr/tessdata) | Text recognition (Apache 2.0) |
| [UB-Mannheim/tesseract](https://github.com/UB-Mannheim/tesseract) | The bundled Windows build |
| [Elden Ring Nightreign wiki](https://eldenring.wiki.gg/wiki/Nightlords) | Nightlord reference |

## License

Code: [MIT](LICENSE). Game names, map images and button graphics belong to FromSoftware / Bandai Namco and are not covered by it. This is an unofficial, non-commercial fan project.
