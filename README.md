# Nightreign Helper

<p align="center">
    <img src="./images/banner.png" style="width:800px;" />
</p>

## Description

**Nightreign Helper** (armament helper and map overlay) is an Overlay mod for Elden Ring: Nightreign that is safe to use ONLINE and with EAC ENABLED. It aims to help players choose the best armaments for the character they are using. It does this in a very simple manner, by displaying three separate icons directly on top of the armament's image.

- ✔️: The weapon's stats are a **decent match** for the character's stats.
- ⭐: The weapon's stats are a **great match** for the character's stats.
- 🧤: The weapon is of the **type preferred** by the character.

<p align="center">
    <img src="./images/decent-match.png" width="100" />
    &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
    <img src="./images/great-match.png" width="100" />
    &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
    <img src="./images/two-matches.png" width="100" />
</p>

The mod also provides an **Advanced Mode** that in addition to the simple recommendation icons, also displays an armament's type and stats.

<p align="center">
    <img src="./images/advanced-mode.png" width="420" />
</p>

*Note:* The **Advanced Mode** being enabled does not impact performance in any way, so feel free to enable it if you prefer.

*Recommendations:*

- The **basic mode is recommended for newer players**, as it is simpler and easier to understand at a glance.
- The **advanced mode is recommended for experienced players** who want to see more information about the armament they are using, such as its type and stats.

## How to use

The mod does not require any installation. Simply download the latest `NightreignHelper-v<version>.exe` file from the [Releases](https://github.com/nextfinish/NightreignArmamentHelper/releases/latest) page and execute it while Elden Ring: Nightreign is running.

The mod will immediately start working, attempting to detect the character being chosen and the armament being viewed.

**Updates:** the helper asks GitHub for a newer release when it starts. If there is one, an **Update** button appears: it downloads the new exe, replaces the old one and restarts. Your settings are kept. Publishing a release is automatic: raise `APP_VERSION` in `lib/constants.py` and push.

**Windows warning:** the exe is not code-signed, so Windows may show "Windows protected your PC" the first time. Click **More info → Run anyway**. With Smart App Control turned on, Windows may block it with no such button. If you would rather not run a downloaded exe, [build it yourself](#build-it-yourself). If you make a shortcut to the exe, rename it to `NightreignHelper.exe` first, so updates keep that name.

**IMPORTANT**: The overlay requires the game to be running in **BORDERLESS WINDOWED** mode to work correctly.

Additionally, you may verify and/or manually change the currently selected character through the very discreet dropdown menu in the top left corner of the screen.

<p align="center">
    <img src="./images/character-dropdown.png" width="420" />
</p>

Furthermore, an additional window containing a control panel for the mod will appear. This window allows you to perform the following actions:

- Temporarily disable/enable the mod, without closing it.
- Disable/enable the automatic detection of the character.
- Disable/enable the advanced mode, which shows additional information about the armament.
- Fully stop the mod.

<p align="center">
    <img src="./images/control-panel.png" width="420" />
</p>

## Common Questions

### How does it work?

The mod uses Optical Character Recognition (OCR) to detect several elements on the screen, such as the currently opened menu, the character name (only on the character selection screen), and the armament name.

It then uses this information to determine which weapon the player is currently looking at and which character they are using. Based on this information, it then displays the icons mentioned above.

It is also important to note that the mod defines the categories "great" and "decent" based on a custom mathematical algorithm, which sometimes may not match the player's expectations. If you think that a weapon should be marked as "great" or "decent" but it is not, please open an issue on GitHub.

The mod also implements an **eventual responsiveness** method that learns, through analysis of perfect OCR matches, a set of reference points to detect the same text in the future without having to call the OCR again. As these reference points are learned, they are stored in the user's %LOCALAPPDATA% folder, thus persisting across game sessions.

*Note:* If the resolution of the screen is changed, the mod will have to relearn all the reference points for the new resolution. This is because the reference points are based on the position of the text on the screen, which may change with different resolutions.

### Will I get banned for using this mod?

**No**, you will not get banned for using this mod. The mod does not modify the game files in any way, and it does not interact with the game's memory. It simply reads the screen and displays information based on that.

## Limitations

1. **Display Mode**: For the overlay to be correctly shown on top of the game window, the game must be running in borderless windowed mode.
2. **Ground items**: Items found in the ground show their details in varying locations, making it difficult to detect them in a both efficient and accurate way. Therefore, the mod does not support the detection of items found on the ground. To circumvent this, you can simply pick up the item and then open the inventory to view its details.
3. **Language**: The mod is designed to work with the English version of Elden Ring: Nightreign. It may not work correctly with other languages, as the OCR is trained on English text.
4. **Responsiveness**: The mod is designed to be as efficient and responsive as possible, using multiple methods to avoid unnecessary OCR calls. However, it may sometimes take half a second to detect the armament and show the corresponding icons. This is due to the nature of OCR and the fact that it needs to analyze the screen in real-time.
5. **Accuracy**: The mod uses OCR to detect text on the screen, which is not always 100% accurate. This means that it may sometimes fail to detect the armament or the character correctly. To mitigate this, we use the *Jaccard* similarity algorithm to account for small inaccuracies in the OCR results. During our testing, we found that the mod seems to always be able to detect the armament and character correctly, but there may be some edge cases where this fails.

## Extensions

**As of version 2.2.0, Nightreign Armament Helper supports extensions** to customize the information provided for each armament. Extensions allow you to define custom logic for displaying icons or text based on the detected armament/item/talisman and character, in order to better suit your preferences. The following is an **example** of what an extension can do:

<p align="center">
    <img src="./images/extension-example.png" width="420" />

Unfortunately, you will have to be somewhat familiar with programming to create extensions, as they must be written in Python. However, I urge anyone to try creating their own extension, as it may be easier than you think!

### How Extensions Work

Extensions are Python files placed in the `extensions` folder. The mod automatically loads these files and checks for specific functions that match predefined specifications. If your extension implements these functions correctly, they will be used by the mod.

The necessary documentation to implement an extension can be found [here](./EXTENSIONS.md). Please read it carefully before attempting to create your own extension.

## About this project

Nightreign Helper is based on [AfonsoG6/NightreignArmamentHelper](https://github.com/AfonsoG6/NightreignArmamentHelper), created by **AfonsoG6** and released under the MIT License. All credit for the original mod, its detection method and its data belongs to the original author. See [Contributions and credits](#contributions-and-credits) for every project used.

Changes made since:

- Faster detection: the screen is converted to grayscale once and shared between the detection threads, button templates are cached, and pixel-set learning is vectorized.
- Items on the ground and other semi-transparent item panels are read more reliably: when the first OCR result is not a known weapon name, it is retried with cleaner variants of the image.
- Fixed the Dormant Power and Shop screens no longer being recognized after the mod had learned them once (pixel sets were saved under the wrong name; older saved files are still understood).
- **Detailed Scaling** can be turned on with a button in the control window: icons for each scaling attribute of an armament, and a line showing the character's favored attributes (based on the "detailed scaling" extension by SKCrawford).
- A **Character** selector in the control window, for when the character cannot be detected (for example after alt-tabbing).
- **Map overlay (new modern panel):** the control panel has an expandable *Map overlay* section. Click **Find pattern…**, click places on the map and say what the game shows there; the 320 patterns narrow down (usually in 2-3 clicks), and when 3 or fewer are left you can **Show overlay**: a transparent, click-through layer with only colored dots and short labels, drawn over the game's own map. The program recognizes the open in-game map (variant, zoom and position) and follows it when you zoom or scroll, and hides itself when you leave the map tab. Options: label length (full / short / tiny), opacity, dot and label size, categories, performance preset (low / balanced / full), manual alignment (*Edit alignment*, saved per screen size). Hotkeys can be set to keyboard keys or Xbox controller buttons. Use the game in *borderless windowed* mode, otherwise no overlay can be drawn over it. If the new panel cannot start, the classic window and map window are used. Data and map images come from the MIT-licensed [Nightreign Router](https://github.com/NikVince/nightreign-map-router) by NikVince (see `tools/build_map_data.py`), whose pattern data is from thefifthmatt's spreadsheet.
- **Hotkeys**: none are set by default; see "Hotkeys" below.
- Debug Mode can be turned on and off from the control window, and writes a log file to the `debug` folder in the program data folder (`%LOCALAPPDATA%\Nightreign Armament Helper\debug`).
- The language data is downloaded only when missing, so the mod also starts without an internet connection.
- Added unit tests (`tests` folder) and fixed a few small bugs.

Overlays hide, and screen reading pauses, while a program other than the game or the helper is in front (the timer keeps counting). Turn this off with "Hide overlays outside the game". Use Win+PrtScn for screenshots: the Snipping Tool takes the focus.

## Build it yourself

1. Install Python 3.10 or later from [python.org](https://www.python.org/downloads/).
2. On this repository's page, choose **Code → Download ZIP** and extract it.
3. Open PowerShell in the extracted folder and run:

```powershell
py -m pip install -r requirements.txt
py -m PyInstaller --onefile --noconsole --icon=images/icon.ico --add-data "resources;resources" -n NightreignHelper main.py
```

The exe is in the `dist` folder. Tesseract-OCR is already included in `resources`.

## Optional: Running Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests
```

## License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.

## Contributions and credits

| Project | By | What it gave this one |
|---|---|---|
| [NightreignArmamentHelper](https://github.com/AfonsoG6/NightreignArmamentHelper) | AfonsoG6 | The original mod: armament detection, data and overlay (MIT) |
| [nightreign-auto-timer](https://github.com/lud-berthe/nightreign-auto-timer) | [lud-berthe](https://github.com/lud-berthe) | The original idea of reading the screen with Tesseract and drawing a safe overlay; also on [Nexus Mods](https://www.nexusmods.com/eldenringnightreign/mods/139) |
| [nightreign-map-router](https://github.com/NikVince/nightreign-map-router) | NikVince | Map tiles, POI coordinates and the 320 map patterns (MIT, [license copy](resources/maps/LICENSE-nightreign-map-router.txt)) |
| [Nightreign map patterns](https://thefifthmatt.github.io/nightreign/) | thefifthmatt | The source of the pattern (seed) data |
| [Nightreign-Overlay](https://github.com/shahf215/Nightreign-Overlay) | shahf215 | Inspiration for the map overlay; a recommended companion tool. None of its code is used |
| Detailed scaling extension | SKCrawford | The basis of the Detailed Scaling feature |
| [Tesseract OCR](https://github.com/tesseract-ocr/tesseract), [tessdata](https://github.com/tesseract-ocr/tessdata) | tesseract-ocr | Text recognition and language data (Apache 2.0) |
| [Tesseract for Windows](https://github.com/UB-Mannheim/tesseract/wiki) | UB Mannheim | The bundled Windows build |
| [Elden Ring Nightreign wiki](https://eldenring.wiki.gg/wiki/Nightlords) | wiki.gg contributors | Reference for Nightlords |

Game names, map images and button graphics are property of FromSoftware / Bandai Namco and are not covered by the MIT License. This is a fan project and must stay non-commercial.

## Support the original author

If you like this project, consider supporting its original author, AfonsoG6, through [Ko-fi](https://ko-fi.com/afonsog6). Thank you!

<p align="center">
    <a href="https://ko-fi.com/afonsog6"><img src="https://cdn.ko-fi.com/cdn/kofi3.png" alt="Buy Me a Coffee at ko-fi.com" width="300" /></a>
</p>


## Notes

- The game must run in **borderless fullscreen** (the overlay and the screen reading do not work with exclusive fullscreen). 16:9 screens (1080p, 1440p, 4K) are expected; other layouts are untested.
- Versions: 1.x armament helper, 2.x with the map overlay, 3.x with the timer.

## Ring timer (3.0.0)
A small always-on-top timer counts down to the next ring event of each day (ring 1 closed, final ring closed; ring starts optional), shows the window in which a map event may start, and beeps at up to 3 configurable warnings (yellow, orange, red). It starts and corrects itself by reading the "tide grows stronger" / "rains gather" messages on screen, or press **Start** when a day begins (+/-1 s buttons correct an offset; all of these can be given hotkeys). After the final ring of Day 2 the map overlay is cleared.

## Hotkeys
There are no default hotkeys: open "Hotkeys and controller" in the panel and set your own keys or controller buttons. The panel tells you how many actions have none yet. Keys older versions came with are cleared once on first start (keys you chose yourself are kept).
