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

The mod does not require any installation. Simply download the latest version of the `NightreignArmamentHelper.exe` file from the [Releases](https://github.com/nextfinish/NightreignHelper/releases) page and execute it while Elden Ring: Nightreign is running.

The mod will immediately start working, attempting to detect the character being chosen and the armament being viewed.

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

## About this fork

This project is a fork of [AfonsoG6/NightreignArmamentHelper](https://github.com/AfonsoG6/NightreignArmamentHelper), created by **AfonsoG6** and released under the MIT License. All credit for the original mod, its detection method and its data belongs to the original author.

Changes made in this fork:

- Faster detection: the screen is converted to grayscale once and shared between the detection threads, button templates are cached, and pixel-set learning is vectorized.
- Items on the ground and other semi-transparent item panels are read more reliably: when the first OCR result is not a known weapon name, it is retried with cleaner variants of the image.
- Fixed the Dormant Power and Shop screens no longer being recognized after the mod had learned them once (pixel sets were saved under the wrong name; older saved files are still understood).
- **Detailed Scaling** can be turned on with a button in the control window: icons for each scaling attribute of an armament, and a line showing the character's favored attributes (based on the "detailed scaling" extension by SKCrawford).
- A **Character** selector in the control window, for when the character cannot be detected (for example after alt-tabbing).
- **Map overlay (new modern panel):** the control panel has an expandable *Map overlay* section. Click **Find pattern…**, click places on the map and say what the game shows there; the 320 patterns narrow down (usually in 2-3 clicks), and when 3 or fewer are left you can **Show overlay**: a transparent, click-through layer with only colored dots and short labels, drawn over the game's own map. The program recognizes the open in-game map (variant, zoom and position) and follows it when you zoom or scroll, and hides itself when you leave the map tab. Options: label length (full / short / tiny), opacity, dot and label size, categories, performance preset (low / balanced / full), manual alignment (*Edit alignment*, saved per screen size). Hotkeys can be rebound to keyboard keys or Xbox controller buttons (default: hold View and press the D-pad). Use the game in *borderless windowed* mode, otherwise no overlay can be drawn over it. If the new panel cannot start, the classic window and map window are used. Data and map images come from the MIT-licensed [Nightreign Router](https://github.com/NikVince/nightreign-map-router) by NikVince (see `tools/build_map_data.py`), whose pattern data is from thefifthmatt's spreadsheet.
- **Map hotkeys** (work while the game has the focus; change them in `map_settings.json`, in [pynput format](https://pynput.readthedocs.io/en/latest/keyboard.html#global-hotkeys)): `Ctrl+Alt+M` show/hide the map, `Ctrl+Alt+=` / `Ctrl+Alt+-` zoom, `Ctrl+Alt+0` fit, `Ctrl+Alt+Arrows` move, `Ctrl+Alt+PageDown` / `PageUp` next/previous pattern.
- Debug Mode can be turned on and off from the control window, and writes a log file to the `debug` folder in the program data folder (`%LOCALAPPDATA%\Nightreign Armament Helper\debug`).
- The language data is downloaded only when missing, so the mod also starts without an internet connection.
- Added unit tests (`tests` folder) and fixed a few small bugs.

## Optional: Manual Compilation

If you want to compile the program yourself, you will need to have Python 3.10 or later installed.

You will also need to install the packages listed in `requirements.txt`. You can do this by running the following command in your preferred terminal:

```bash
pip install -r requirements.txt
```

Additionally, you must install [Tesseract-OCR](https://github.com/UB-Mannheim/tesseract/wiki) either directly to the main directory of the project or to the default location and then copy it.

Lastly, run the following command to compile the program:

```bash
pyinstaller --onefile --noconsole --icon=images/icon.ico --add-data "resources;resources" -n NightreignHelper main.py
```

Upon successful completion, you will find the executable in the `dist` folder.

## Optional: Running Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests
```

## License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.

## Acknowledgements

Thanks to [lud-berthe](https://github.com/lud-berthe) for the original idea which inspired me to make this mod.
The ideas of using Tesseract-OCR to safely get information from the game and a simple Overlay to also safely provide additional information to the player all came from his project.

Check out his mod **Nightreign Auto-Timer** on [Nexus Mods](https://www.nexusmods.com/eldenringnightreign/mods/139) or on [GitHub](https://github.com/lud-berthe/nightreign-auto-timer) if you haven't already.

### Related projects

- [Nightreign Router](https://github.com/NikVince/nightreign-map-router) by **NikVince** (MIT License) is the source of the map tiles, POI coordinates and the 320 map patterns used by the map overlay. The map images are game assets (c) FromSoftware / Bandai Namco, so this project must stay non-commercial.
- [Nightreign Overlay](https://github.com/shahf215/Nightreign-Overlay) by **shahf215** is a seed finder and map overlay for Nightreign. It is a separate project with its own license ("personal, non-commercial use"), so none of its code is included here; it is listed as a recommended companion tool and as the inspiration for a possible future map overlay.
- [thefifthmatt's Nightreign pattern sheet](https://thefifthmatt.github.io/nightreign/) is the source of the map seed information used by that overlay.

## Support the original author

If you like this project, consider supporting its original author, AfonsoG6, through [Ko-fi](https://ko-fi.com/afonsog6). Thank you!

<p align="center">
    <a href="https://ko-fi.com/afonsog6"><img src="https://cdn.ko-fi.com/cdn/kofi3.png" alt="Buy Me a Coffee at ko-fi.com" width="300" /></a>
</p>


## Notes

- The game must run in **borderless fullscreen** (the overlay and the screen reading do not work with exclusive fullscreen). 16:9 screens (1080p, 1440p, 4K) are expected; other layouts are untested.
- Versions: 1.x armament helper, 2.x with the map overlay, 3.x with the timer.

## Ring timer (3.0.0)
A small always-on-top timer counts down to the next ring event of each day (ring 1 closed, final ring closed; ring starts optional), shows the window in which a map event may start, and beeps at up to 3 configurable warnings (yellow, orange, red). It starts and corrects itself by reading the "tide grows stronger" / "rains gather" messages on screen, or press **Ctrl+Alt+T** when a day starts (Ctrl+Alt+Up/Down = +/-1 s). After the final ring of Day 2 the map overlay is cleared.
