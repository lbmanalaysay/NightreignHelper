# --------------------------- Imports --------------------------#
from tkinter import Tk, Toplevel, Button, Label, StringVar, OptionMenu, PhotoImage, Frame, LEFT, TOP, RAISED
from threading import Thread, Event, Lock
from concurrent.futures import ThreadPoolExecutor
from argparse import ArgumentParser
from traceback import format_exc
from numpy import ndarray, array
from time import time, sleep
from os import path, makedirs
from shutil import rmtree, move
from datetime import datetime
from PIL import Image, ImageGrab
from pytesseract import pytesseract
from cv2 import cvtColor, threshold, bitwise_and, resize, morphologyEx, getStructuringElement, COLOR_BGR2GRAY, COLOR_RGB2BGR, THRESH_BINARY_INV, INTER_AREA, MORPH_TOPHAT, MORPH_RECT
from inspect import getfullargspec
from typing import Any, Callable
from functools import lru_cache
from os import environ, getenv, listdir
import json
import sys

# ---------------------- Project Imports -----------------------#
from lib.debug import DebugWindow
from lib.constants import *
from lib.characters import *
from lib.default_extension import *
from lib.ocr import read_text
from lib.misc import *
import lib.detailed_scaling as detailed_scaling

# ------------------------ Constants ---------------------------#

PROGRAM_START_TIME: str = datetime.now().strftime("%Y%m%d_%H%M%S")
if getattr(sys, "frozen", False):
    BASE_PATH = sys._MEIPASS  # type: ignore
    PROGRAM_DATA_PATH: str = path.join(getenv("LOCALAPPDATA", path.expanduser("~\\AppData\\Local")), DATA_FOLDER_NAME)
else:
    BASE_PATH = path.dirname(__file__)
    PROGRAM_DATA_PATH: str = path.join(BASE_PATH, "temp")

PIXEL_SETS_PATH: str = path.join(PROGRAM_DATA_PATH, "pixel_sets")
TESSDATA_PATH: str = path.join(PROGRAM_DATA_PATH, "languages")
DEBUG_PATH: str = path.join(PROGRAM_DATA_PATH, "debug")
RESOURCES_PATH: str = path.join(BASE_PATH, "resources")

EXTENSIONS_PATH: str = path.join(PROGRAM_DATA_PATH, "extensions")
CONFIG_PATH: str = path.join(PROGRAM_DATA_PATH, "config.json")
MAP_SETTINGS_PATH: str = path.join(PROGRAM_DATA_PATH, "map_settings.json")
ERROR_LOG_PATH: str = path.join(PROGRAM_DATA_PATH, f"error_log_{PROGRAM_START_TIME}.txt")

TESSERACT_PATH: str = path.join(RESOURCES_PATH, "Tesseract-OCR", "tesseract.exe")
ICON_PATH: str = path.join(RESOURCES_PATH, "icon.png")

pytesseract.tesseract_cmd = TESSERACT_PATH
pytesseract.environ["TESSDATA_PREFIX"] = TESSDATA_PATH

DEBUG: bool = False
if __name__ == "__main__":
    parser = ArgumentParser(description="Run Nightreign Helper.")
    parser.add_argument("-d", "--debug", action="store_true", help="Enable debug mode.")
    args = parser.parse_args()
    DEBUG = args.debug

# ---------------------- Global Variables ----------------------#

enabled: bool = True
enabled_lock: Lock = Lock()
enable_disable_button: Button

character_detection_enabled: bool = True
character_detection_enabled_lock: Lock = Lock()
character_detection_button: Button

advanced_mode_enabled: bool = False
advanced_mode_enabled_lock: Lock = Lock()
advanced_mode_button: Button
debug_mode_button: Button
detailed_scaling_button: Button
map_overlay = None
map_hotkeys = None
map_feature = None
control_panel = None
detailed_scaling_enabled: bool = False
control_character_frame: Frame | None = None
control_character_menu: OptionMenu | None = None

current_menu_state: str = MENU_STATE_DEFAULT
menu_override_until: float = 0.0  # while time() is below this, a menu state found from the armament name is not reset by the title detection
current_menu_state_lock: Lock = Lock()
current_character_id: int = 0
current_character_id_lock: Lock = Lock()

OCR_POOL = ThreadPoolExecutor(max_workers=len(OCR_FALLBACK_TOPHAT_VARIANTS))  # the cleaned-up readings, side by side
environ.setdefault("OMP_THREAD_LIMIT", "1")  # one thread per Tesseract process, so parallel readings do not fight for the cores
previous_imgs_lock: Lock = Lock()
previous_imgs: dict[str, ndarray | None] = {
    ARMAMENT_DETECTION_DEFAULT: None,
    ARMAMENT_DETECTION_DEFAULT_REPLACE: None,
    ARMAMENT_DETECTION_BOSS_DROP: None,
    ARMAMENT_DETECTION_SHOP: None,
    MENU_DETECTION: None,
    CHARACTER_DETECTION: None,
}

previous_matches_lock: Lock = Lock()
previous_matches: dict[str, tuple[int, str]] = {
    ARMAMENT_DETECTION_DEFAULT: (TEXT_ORIGIN_NONE, ""),
    ARMAMENT_DETECTION_DEFAULT_REPLACE: (TEXT_ORIGIN_NONE, ""),
    ARMAMENT_DETECTION_BOSS_DROP: (TEXT_ORIGIN_NONE, ""),
    ARMAMENT_DETECTION_SHOP: (TEXT_ORIGIN_NONE, ""),
    MENU_DETECTION: (TEXT_ORIGIN_NONE, ""),
    CHARACTER_DETECTION: (TEXT_ORIGIN_NONE, ""),
}

last_pixelsets_lock: Lock = Lock()
last_pixelsets: dict[str, PixelSet | None] = {
    ARMAMENT_DETECTION_DEFAULT: None,
    ARMAMENT_DETECTION_DEFAULT_REPLACE: None,
    ARMAMENT_DETECTION_BOSS_DROP: None,
    ARMAMENT_DETECTION_SHOP: None,
    MENU_DETECTION: None,
    CHARACTER_DETECTION: None,
}

root: Tk
screen_width_ui: int
screen_height_ui: int
screen_width_real: int
screen_height_real: int
basic_armament_feedback_label: Label
advanced_armament_feedback_label: Label
replace_basic_armament_feedback_label: Label
replace_advanced_armament_feedback_label: Label
current_character_var: StringVar
current_character_label: Label | None = None

last_screengrab: Image.Image | None = None
last_screengrab_gray: ndarray | None = None
last_screengrab_time: float = 0.0
screengrab_lock: Lock = Lock()
pixelset_cache: PixelSetCache
button_detection_required: bool = False
image_cache: ImageCache = ImageCache()

extension_load_mode: str = ""
loaded_extensions: dict[str, list[str]]

selected_language_lock: Lock = Lock()
selected_language: str = DEFAULT_LANGUAGE
language_var: StringVar
language_dropdown: OptionMenu

# ---------------------- Functions -----------------------------#


def save_configs() -> None:
    global detailed_scaling_enabled, enabled, character_detection_enabled, advanced_mode_enabled, CONFIG_PATH, character_detection_enabled_lock, advanced_mode_enabled_lock, selected_language
    with character_detection_enabled_lock, advanced_mode_enabled_lock:
        config_data = {
            "version": VERSION,
            "character_detection_enabled": character_detection_enabled,
            "advanced_mode_enabled": advanced_mode_enabled,
            "language": selected_language,
            "debug_enabled": DEBUG,
            "detailed_scaling_enabled": detailed_scaling_enabled,
        }
    makedirs(PROGRAM_DATA_PATH, exist_ok=True)
    with open(CONFIG_PATH, "w") as config_file:
        json.dump(config_data, config_file, indent=4)


def load_configs() -> None:
    global DEBUG, detailed_scaling_enabled, enabled, character_detection_enabled, advanced_mode_enabled, CONFIG_PATH, character_detection_enabled_lock, advanced_mode_enabled_lock, selected_language
    try:
        with open(CONFIG_PATH, "r") as config_file:
            config_data = json.load(config_file)
            with character_detection_enabled_lock, advanced_mode_enabled_lock:
                character_detection_enabled = config_data.get("character_detection_enabled", True)
                advanced_mode_enabled = config_data.get("advanced_mode_enabled", False)
                selected_language = config_data.get("language", DEFAULT_LANGUAGE)
                detailed_scaling_enabled = bool(config_data.get("detailed_scaling_enabled", False))
                DEBUG = DEBUG or bool(config_data.get("debug_enabled", False))
                data_version = config_data.get("version", "0.0.0")
                if version_is_older(data_version, "2.0.1"):
                    rmtree(PIXEL_SETS_PATH, ignore_errors=True)
                if version_is_older(data_version, "2.3.0"):
                    ENGUS_PIXEL_SETS_PATH = path.join(PIXEL_SETS_PATH, "engus")
                    makedirs(ENGUS_PIXEL_SETS_PATH, exist_ok=True)
                    for dir in listdir(PIXEL_SETS_PATH):
                        # Check that dir has format <number>x<number>
                        if len(dir.split("x")) != 2 or not all(part.isnumeric() for part in dir.split("x")):
                            continue
                        move(path.join(PIXEL_SETS_PATH, dir), ENGUS_PIXEL_SETS_PATH)
                    for dir in listdir(ENGUS_PIXEL_SETS_PATH):
                        if len(dir.split("x")) != 2 or not all(part.isnumeric() for part in dir.split("x")):
                            continue
                        # Rename all character_detection pixelsets to the correct casing (ex: "GUARDIAN" -> "Guardian")
                        characters_path = path.join(ENGUS_PIXEL_SETS_PATH, dir, CHARACTER_DETECTION)
                        if not path.exists(characters_path):
                            continue
                        for file in listdir(characters_path):
                            name, extension = path.splitext(file)
                            if name.isupper():
                                name = name.capitalize()
                                move(path.join(characters_path, file), path.join(characters_path, name + extension))
                        # Rename menu_detection pixelsets "DORMANT POWER" and "SHOP" to the correct language and casing
                        menu_detection_path = path.join(ENGUS_PIXEL_SETS_PATH, dir, MENU_DETECTION)
                        if not path.exists(menu_detection_path):
                            continue
                        for file in listdir(menu_detection_path):
                            name, extension = path.splitext(file)
                            if name == "DORMANT POWER":
                                name = DORMANT_POWER_LANGUAGES["engus"]
                                move(path.join(menu_detection_path, file), path.join(menu_detection_path, name + extension))
                            elif name == "SHOP":
                                name = SHOP_LANGUAGES["engus"]
                                move(path.join(menu_detection_path, file), path.join(menu_detection_path, name + extension))
            if data_version != VERSION:
                save_configs()
    except (FileNotFoundError, json.JSONDecodeError):
        with character_detection_enabled_lock, advanced_mode_enabled_lock:
            character_detection_enabled = True
            advanced_mode_enabled = False
        selected_language = DEFAULT_LANGUAGE
        save_configs()


def log_error(e: Exception, fatal: bool = False) -> None:
    global ERROR_LOG_PATH
    """
    Logs an error message to an error log file, that is named as the timestamp of the start of the program.
    :param e: Exception to log.
    """
    type: str = "FATAL" if fatal else "ERROR"
    makedirs(PROGRAM_DATA_PATH, exist_ok=True)

    if not path.exists(ERROR_LOG_PATH):
        open(ERROR_LOG_PATH, "w").close()

    with open(ERROR_LOG_PATH, "a") as f:
        f.write(f"[{type}] {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} - {format_exc()}\n")
    from lib import diag

    diag.error("armaments", f"{type} (also in {path.basename(ERROR_LOG_PATH)})")


def on_character_selected(e) -> None:
    global current_character_var, current_character_id, current_character_id_lock
    selected_character_name = current_character_var.get()
    if selected_character_name != NO_CHARACTER:
        selected_character = find_character_by_name(selected_character_name)
        with current_character_id_lock:
            if selected_character is None:
                current_character_id = 0
            else:
                current_character_id = selected_character["id"]
        update_current_character_dropdown(selected_character)
    else:
        with current_character_id_lock:
            current_character_id = 0


def show_character_name(*_) -> None:
    name = current_character_var.get()
    current_character_label.config(text="" if name == NO_CHARACTER else name)


def create_character_dropdown() -> None:
    """The character's name at the top left (chosen in the menu, or recognized), and the menu of the classic window."""
    global current_character_label, current_character_var

    if current_character_label:
        current_character_label.destroy()
    current_character_label = Label(root, fg="white", bg="black", font=("Arial", current_character_label_font_size))
    relx, rely = get_ui_element_coordinates_rel("character_dropdown", screen_width_ui, screen_height_ui)
    current_character_label.place(relx=relx, rely=rely, anchor="ne")
    if not current_character_var.trace_info():
        current_character_var.trace_add("write", show_character_name)

    current_character: dict | None = get_current_character_spec()
    current_character_var.set(current_character["name"] if current_character else NO_CHARACTER)

    create_control_character_menu()
    root.update_idletasks()


def on_language_selected(e) -> None:
    global selected_language, language_var
    selected = language_var.get()
    if selected not in LANGUAGES or selected == selected_language:
        return
    # Download the language data before taking the lock, so the detection threads are not blocked by the network.
    download_tessdata(selected, TESSDATA_PATH)
    with selected_language_lock:
        selected_language = selected
        load_all_character_specs(RESOURCES_PATH, selected_language)
        load_all_grabbable_specs(RESOURCES_PATH, selected_language)
        create_character_dropdown()
        pixelset_cache.change_language(selected_language)
        save_configs()


def quit_app() -> None:
    global root, character_detection_thread, menu_detection_thread, armament_detection_thread, replace_armament_detection_thread
    try:
        if map_hotkeys is not None:
            map_hotkeys.stop()
        if map_overlay is not None:
            map_overlay._save_now()
        if map_feature is not None:
            map_feature.stop()
    except Exception as e:
        log_error(e)
    root.quit()
    character_detection_thread.stop()
    menu_detection_thread.stop()
    armament_detection_thread.stop()
    replace_armament_detection_thread.stop()


def get_current_character_spec() -> dict | None:
    global current_character_id, current_character_id_lock
    with current_character_id_lock:
        character_id = current_character_id
    if character_id == 0:
        return None
    return find_character_by_id(character_id)


def call_get_basic_label_icons(character_spec: dict, grabbable_spec: dict) -> list[str]:
    global loaded_extensions, extension_load_mode
    if detailed_scaling_enabled:
        return detailed_scaling.get_basic_label_icons(character_spec, grabbable_spec)
    icons: list[str] = []
    if extension_load_mode == LOAD_MODE_AFTER:
        icons.extend(get_basic_label_icons(character_spec, grabbable_spec))
    if "get_basic_label_icons" in loaded_extensions:
        for module_name in loaded_extensions["get_basic_label_icons"]:
            module = sys.modules.get(module_name)
            if module and hasattr(module, "get_basic_label_icons"):
                result = module.get_basic_label_icons(character_spec, grabbable_spec)
                if isinstance(result, list):
                    icons.extend(result)
        if extension_load_mode == LOAD_MODE_OVERRIDE:
            return icons
    if extension_load_mode == LOAD_MODE_BEFORE or extension_load_mode == "":
        icons.extend(get_basic_label_icons(character_spec, grabbable_spec))
    return icons


def call_get_advanced_label_text(character_spec: dict, grabbable_spec: dict) -> str:
    global loaded_extensions, extension_load_mode
    if detailed_scaling_enabled:
        return detailed_scaling.get_advanced_label_text(character_spec, grabbable_spec)
    text = ""
    if extension_load_mode == LOAD_MODE_AFTER:
        text += get_advanced_label_text(character_spec, grabbable_spec)
    if "get_advanced_label_text" in loaded_extensions:
        for module_name in loaded_extensions["get_advanced_label_text"]:
            module = sys.modules.get(module_name)
            if module and hasattr(module, "get_advanced_label_text"):
                result = module.get_advanced_label_text(character_spec, grabbable_spec)
                if isinstance(result, str):
                    if len(result) > 0 and len(text) > 0:
                        text += "\n"
                    text += result
                    if extension_load_mode == LOAD_MODE_BEFORE and len(result) > 0 and len(text) > 0:
                        text += "\n"
        return text
    if extension_load_mode == LOAD_MODE_BEFORE or extension_load_mode == "":
        text += get_advanced_label_text(character_spec, grabbable_spec)
    return text


def update_basic_armament_feedback_label(character_spec: dict, grabbable_spec: dict, relx: float, rely: float) -> None:
    global basic_armament_feedback_label
    icons: list[str] = call_get_basic_label_icons(character_spec, grabbable_spec)
    text = "\n".join(icons) if len(icons) > 0 else ""

    basic_armament_feedback_label.place(relx=relx, rely=rely, anchor="nw")
    basic_armament_feedback_label.config(text=text)


def update_advanced_armament_feedback_label(character_spec: dict, grabbable_spec: dict, relx: float, rely: float) -> None:
    global advanced_armament_feedback_label, advanced_mode_enabled, advanced_mode_enabled_lock
    text = call_get_advanced_label_text(character_spec, grabbable_spec)
    with advanced_mode_enabled_lock:
        if advanced_mode_enabled:
            advanced_armament_feedback_label.config(text=text)
            advanced_armament_feedback_label.place(relx=relx, rely=rely, anchor="sw")
        else:
            advanced_armament_feedback_label.config(text="")
            advanced_armament_feedback_label.place_forget()


def update_armament_feedback_labels(character_spec: dict | None = None, grabbable_spec: dict | None = None) -> None:
    global basic_armament_feedback_label, advanced_armament_feedback_label, screen_width_ui, screen_height_ui, current_menu_state, current_menu_state_lock
    if character_spec is None or grabbable_spec is None:
        basic_armament_feedback_label.config(text="")
        basic_armament_feedback_label.place_forget()
        advanced_armament_feedback_label.config(text="")
        advanced_armament_feedback_label.place_forget()
        return
    with current_menu_state_lock:
        if current_menu_state == MENU_STATE_SHOP:
            basic_relx, basic_rely = get_ui_element_coordinates_rel(ARMAMENT_DETECTION_SHOP, screen_width_ui, screen_height_ui)
            advanced_rely, _, advanced_relx, _ = get_detection_box_coordinates_rel(ARMAMENT_DETECTION_SHOP, screen_width_ui, screen_height_ui)
        elif current_menu_state == MENU_STATE_DORMANT_POWER:
            basic_relx, basic_rely = get_ui_element_coordinates_rel(ARMAMENT_DETECTION_BOSS_DROP, screen_width_ui, screen_height_ui)
            advanced_rely, _, advanced_relx, _ = get_detection_box_coordinates_rel(ARMAMENT_DETECTION_BOSS_DROP, screen_width_ui, screen_height_ui)
        else:
            basic_relx, basic_rely = get_ui_element_coordinates_rel(ARMAMENT_DETECTION_DEFAULT, screen_width_ui, screen_height_ui)
            advanced_rely, _, advanced_relx, _ = get_detection_box_coordinates_rel(ARMAMENT_DETECTION_DEFAULT, screen_width_ui, screen_height_ui)

    update_basic_armament_feedback_label(character_spec, grabbable_spec, basic_relx, basic_rely)
    update_advanced_armament_feedback_label(character_spec, grabbable_spec, advanced_relx, advanced_rely)
    root.update_idletasks()


def update_armament_feedback_labels_general(detection_id: str, character_spec: dict | None = None, grabbable_spec: dict | None = None) -> None:
    if detection_id == ARMAMENT_DETECTION_DEFAULT:
        update_armament_feedback_labels(character_spec, grabbable_spec)
    elif detection_id == ARMAMENT_DETECTION_DEFAULT_REPLACE:
        update_replace_armament_feedback_labels(character_spec, grabbable_spec)


def update_replace_basic_armament_feedback_label(character_spec: dict, grabbable_spec: dict, relx: float, rely: float) -> None:
    global replace_basic_armament_feedback_label
    icons: list[str] = call_get_basic_label_icons(character_spec, grabbable_spec)
    text = "\n".join(icons) if len(icons) > 0 else ""

    replace_basic_armament_feedback_label.place(relx=relx, rely=rely, anchor="nw")
    replace_basic_armament_feedback_label.config(text=text)


def update_replace_advanced_armament_feedback_label(character_spec: dict, grabbable_spec: dict, relx: float, rely: float) -> None:
    global replace_advanced_armament_feedback_label, advanced_mode_enabled, advanced_mode_enabled_lock
    text = call_get_advanced_label_text(character_spec, grabbable_spec)
    with advanced_mode_enabled_lock:
        if advanced_mode_enabled:
            replace_advanced_armament_feedback_label.config(text=text)
            replace_advanced_armament_feedback_label.place(relx=relx, rely=rely, anchor="sw")
        else:
            replace_advanced_armament_feedback_label.config(text="")
            replace_advanced_armament_feedback_label.place_forget()


def update_replace_armament_feedback_labels(character_spec: dict | None = None, grabbable_spec: dict | None = None) -> None:
    global replace_basic_armament_feedback_label, replace_advanced_armament_feedback_label, screen_width_ui, screen_height_ui
    if character_spec is None or grabbable_spec is None:
        replace_basic_armament_feedback_label.config(text="")
        replace_basic_armament_feedback_label.place_forget()
        replace_advanced_armament_feedback_label.config(text="")
        replace_advanced_armament_feedback_label.place_forget()
        return

    basic_relx, basic_rely = get_ui_element_coordinates_rel(ARMAMENT_DETECTION_DEFAULT, screen_width_ui, screen_height_ui)
    advanced_rely, _, advanced_relx, _ = get_detection_box_coordinates_rel(ARMAMENT_DETECTION_DEFAULT, screen_width_ui, screen_height_ui)
    basic_relx += REPLACE_ARMAMENT_REL_POS_TO_NAME
    advanced_relx += REPLACE_ARMAMENT_REL_POS_TO_NAME

    update_replace_basic_armament_feedback_label(character_spec, grabbable_spec, basic_relx, basic_rely)
    update_replace_advanced_armament_feedback_label(character_spec, grabbable_spec, advanced_relx, advanced_rely)
    root.update_idletasks()


def update_current_character_dropdown(character: dict | None) -> None:
    if character is None:
        current_character_var.set(NO_CHARACTER)
    else:
        current_character_var.set(character["name"])
    root.update_idletasks()


def toggle_character_detection() -> None:
    global character_detection_enabled, character_detection_thread, character_detection_button, enabled, character_detection_enabled_lock, enabled_lock
    with enabled_lock, character_detection_enabled_lock:
        character_detection_enabled = not character_detection_enabled
        if (enabled and character_detection_enabled) and not character_detection_thread.is_alive():
            character_detection_thread = DetectionThread(detection_id=CHARACTER_DETECTION, function=detect_character, daemon=True)
            character_detection_thread.start()
        elif not (enabled and character_detection_enabled) and character_detection_thread.is_alive():
            character_detection_thread.stop()
        character_detection_button.config(
            text=f"{'Disable' if character_detection_enabled else 'Enable'} Character Detection",
            bg=BUTTON_ENABLED_COLOR if character_detection_enabled else BUTTON_DISABLED_COLOR,
            activebackground=BUTTON_ENABLED_ACTIVE_COLOR if character_detection_enabled else BUTTON_DISABLED_COLOR,
        )
    save_configs()


def toggle_advanced_mode() -> None:
    global advanced_mode_enabled, advanced_mode_button
    with advanced_mode_enabled_lock:
        advanced_mode_enabled = not advanced_mode_enabled
        advanced_mode_button.config(
            text=f"{'Disable' if advanced_mode_enabled else 'Enable'} Advanced Mode",
            bg=BUTTON_ENABLED_COLOR if advanced_mode_enabled else BUTTON_DISABLED_COLOR,
            activebackground=BUTTON_ENABLED_ACTIVE_COLOR if advanced_mode_enabled else BUTTON_DISABLED_ACTIVE_COLOR,
        )
    save_configs()


def toggle_detailed_scaling() -> None:
    global detailed_scaling_enabled, detailed_scaling_button
    detailed_scaling_enabled = not detailed_scaling_enabled
    detailed_scaling_button.config(
        text=f"{'Disable' if detailed_scaling_enabled else 'Enable'} Detailed Scaling",
        bg=BUTTON_ENABLED_COLOR if detailed_scaling_enabled else BUTTON_DISABLED_COLOR,
        activebackground=BUTTON_ENABLED_ACTIVE_COLOR if detailed_scaling_enabled else BUTTON_DISABLED_ACTIVE_COLOR,
    )
    save_configs()


def get_map_overlay():
    global map_overlay
    # Imported here so a problem with the map feature can never stop the armament overlay from starting.
    if map_overlay is None:
        from lib.map_overlay import MapOverlay

        makedirs(PROGRAM_DATA_PATH, exist_ok=True)
        map_overlay = MapOverlay(root, path.join(RESOURCES_PATH, "maps"), MAP_SETTINGS_PATH)
    return map_overlay


def open_map_overlay() -> None:
    try:
        get_map_overlay().show()
    except Exception as e:
        log_error(e)


def toggle_map_overlay() -> None:
    try:
        get_map_overlay().toggle()
    except Exception as e:
        log_error(e)


def map_action(method: str, *args) -> Callable[[], None]:
    """Hotkey action that calls a method of the map overlay, but only while its window is open."""

    def action() -> None:
        try:
            if map_overlay is not None and map_overlay.is_visible():
                getattr(map_overlay, method)(*args)
        except Exception as e:
            log_error(e)

    return action


def start_map_hotkeys() -> None:
    global map_hotkeys
    try:
        from lib.hotkeys import HotkeyManager
        from lib.map_view import load_settings, ZOOM_STEP

        step = 80
        actions = {
            "toggle_map": toggle_map_overlay,
            "zoom_in": map_action("zoom_center", ZOOM_STEP),
            "zoom_out": map_action("zoom_center", 1 / ZOOM_STEP),
            "fit": map_action("fit"),
            "pan_left": map_action("pan_by", step, 0),
            "pan_right": map_action("pan_by", -step, 0),
            "pan_up": map_action("pan_by", 0, step),
            "pan_down": map_action("pan_by", 0, -step),
            "next_pattern": map_action("step_pattern", 1),
            "previous_pattern": map_action("step_pattern", -1),
        }
        map_hotkeys = HotkeyManager(root, load_settings(MAP_SETTINGS_PATH)["hotkeys"], actions)
        if not map_hotkeys.start():
            print(f"Map hotkeys are not available: {map_hotkeys.error}")
    except Exception as e:
        log_error(e)


class ConfigProxy:
    """Stands in for a Tk button of the old control window when the new panel is used: the panel refreshes itself, so .config does nothing."""

    def config(self, *args, **kwargs) -> None:
        pass

    configure = config


class PanelHost:
    """What the new control panel needs from this program."""

    title = PROGRAM_NAME
    version = APP_VERSION
    icon_path = ICON_PATH

    @property
    def languages(self) -> list[str]:
        return list(LANGUAGES)

    @property
    def extensions_text(self) -> str:
        if not loaded_extensions:
            return ""
        return "Extensions: " + ", ".join(loaded_extensions)

    def characters(self) -> list[str]:
        return [NO_CHARACTER, *get_all_character_names()]

    def state(self) -> dict:
        return {
            "enabled": enabled,
            "character_detection": character_detection_enabled,
            "advanced": advanced_mode_enabled,
            "detailed": detailed_scaling_enabled,
            "debug": DEBUG,
            "character": current_character_var.get(),
            "language": selected_language,
        }

    def select_character(self, name: str) -> None:
        current_character_var.set(name)
        on_character_selected(None)

    def select_language(self, name: str) -> None:
        language_var.set(name)
        on_language_selected(None)

    toggle_enabled = staticmethod(lambda: toggle_enabled())
    toggle_character_detection = staticmethod(lambda: toggle_character_detection())
    toggle_advanced_mode = staticmethod(lambda: toggle_advanced_mode())
    toggle_detailed_scaling = staticmethod(lambda: toggle_detailed_scaling())
    toggle_debug_mode = staticmethod(lambda: toggle_debug_mode())
    quit = staticmethod(lambda: quit_app())


def grab_bgr_region(bbox: tuple[int, int, int, int]) -> ndarray:
    """Picture (BGR) of a part of the screen, for the map tracking (a small grab is much cheaper than the whole screen)."""
    return cvtColor(array(ImageGrab.grab(bbox=bbox)), COLOR_RGB2BGR)


def hide_armament_overlay(away: bool) -> None:
    """Hides the armament overlay while the game is not in front (see through, not withdrawn: showing it again takes no focus)."""
    root.attributes("-alpha", 0.0 if away and not DEBUG else 1.0)


def create_new_control_panel():
    """Creates the modern Qt panel and the map feature. Returns the panel, or None (and the old window is used) if anything fails."""
    global map_feature, control_panel, enable_disable_button, character_detection_button, advanced_mode_button, debug_mode_button, detailed_scaling_button
    try:
        from lib.qt_bridge import start_qt

        start_qt(root)
        from lib.control_panel import ControlPanel
        from lib.map_feature import MapFeature

        makedirs(PROGRAM_DATA_PATH, exist_ok=True)
        map_feature = MapFeature(root, path.join(RESOURCES_PATH, "maps"), MAP_SETTINGS_PATH, (screen_width_real, screen_height_real), PROGRAM_DATA_PATH)
        proxy = ConfigProxy()
        enable_disable_button = character_detection_button = advanced_mode_button = debug_mode_button = detailed_scaling_button = proxy
        control_panel = ControlPanel(PanelHost(), map_feature)
        control_panel.show()
        map_feature.on_away = hide_armament_overlay
        map_feature.start(grab_bgr_region)
        map_feature.start_inputs()
        return control_panel
    except Exception as e:
        log_error(e)
        print(f"The new interface could not start, using the classic one: {e}")
        map_feature = None
        control_panel = None
        return None


def create_control_character_menu() -> None:
    """(Re)creates the character selector of the control window, which shares its value with the dropdown of the overlay."""
    global control_character_menu
    if control_character_frame is None:
        return
    if control_character_menu is not None:
        control_character_menu.destroy()
    control_character_menu = OptionMenu(control_character_frame, current_character_var, NO_CHARACTER, *get_all_character_names(), command=on_character_selected)
    control_character_menu.config(bg="lightgray", fg="black", font=("Arial", 10, "bold"), bd=0, highlightthickness=0)
    control_character_menu.pack(side=LEFT, fill="x", expand=True, padx=(10, 0))


def toggle_debug_mode() -> None:
    global DEBUG, debug_mode_button
    DEBUG = not DEBUG
    if DEBUG:
        makedirs(DEBUG_PATH, exist_ok=True)
    DEBUG_WINDOW.set_enabled(DEBUG)
    pixelset_cache.debug = DEBUG
    debug_mode_button.config(
        text=f"{'Disable' if DEBUG else 'Enable'} Debug Mode",
        bg=BUTTON_ENABLED_COLOR if DEBUG else BUTTON_DISABLED_COLOR,
        activebackground=BUTTON_ENABLED_ACTIVE_COLOR if DEBUG else BUTTON_DISABLED_ACTIVE_COLOR,
    )
    save_configs()


def toggle_enabled() -> None:
    global enabled, enable_disable_button, character_detection_thread, menu_detection_thread, armament_detection_thread, replace_armament_detection_thread, root
    with enabled_lock:
        enabled = not enabled
        if enabled:
            # Restart threads if they are not alive
            with character_detection_enabled_lock:
                if character_detection_enabled and not character_detection_thread.is_alive():
                    character_detection_thread = DetectionThread(detection_id=CHARACTER_DETECTION, function=detect_character, daemon=True)
                    character_detection_thread.start()
            if not menu_detection_thread.is_alive():
                menu_detection_thread = DetectionThread(detection_id=MENU_DETECTION, function=detect_menu, daemon=True)
                menu_detection_thread.start()
            if not armament_detection_thread.is_alive():
                armament_detection_thread = DetectionThread(detection_id=ARMAMENT_DETECTION_DEFAULT, function=detect_armament, daemon=True)
                armament_detection_thread.start()
            if not replace_armament_detection_thread.is_alive():
                replace_armament_detection_thread = DetectionThread(detection_id=ARMAMENT_DETECTION_DEFAULT_REPLACE, function=detect_armament, daemon=True)
                replace_armament_detection_thread.start()
            # Show all the Overlay UI elements
            root.deiconify()
        else:
            # Stop threads
            if character_detection_thread.is_alive():
                character_detection_thread.stop()
            if menu_detection_thread.is_alive():
                menu_detection_thread.stop()
            if armament_detection_thread.is_alive():
                armament_detection_thread.stop()
            if replace_armament_detection_thread.is_alive():
                replace_armament_detection_thread.stop()
            # Hide all the Overlay UI elements
            root.withdraw()
        enable_disable_button.config(
            text="Disable" if enabled else "Enable",
            bg=BUTTON_ENABLED_COLOR if enabled else BUTTON_DISABLED_COLOR,
            activebackground=BUTTON_ENABLED_ACTIVE_COLOR if enabled else BUTTON_DISABLED_COLOR,
        )
    save_configs()


def create_control_window() -> Toplevel:
    global control_character_frame, detailed_scaling_button, enable_disable_button, character_detection_button, advanced_mode_button, debug_mode_button, screen_height_ui, screen_width_ui, control_window
    global language_var, language_dropdown, selected_language
    SIZE_X = 330
    SIZE_Y = 350
    if len(loaded_extensions) > 0:
        SIZE_Y += 40
    control_window = Toplevel()
    control_window.title(PROGRAM_NAME)
    padding_x = int(screen_width_ui * 0.05)
    padding_y = int(screen_height_ui * 0.15)
    control_window.geometry(f"{SIZE_X}x{SIZE_Y}+{screen_width_ui - SIZE_X - padding_x}+{screen_height_ui - SIZE_Y - padding_y}")
    icon_image = PhotoImage(file=ICON_PATH)
    control_window.iconphoto(True, icon_image)
    control_window.protocol("WM_DELETE_WINDOW", quit_app)

    top_button_frame = Frame(control_window)
    top_button_frame.pack(pady=2, padx=5, fill="x")

    button_style = {
        "font": ("Arial", 12, "bold"),
        "fg": "white",
        "activeforeground": "white",
        "relief": RAISED,
        "bd": 3,
        "height": 1,
    }

    enable_disable_button = Button(
        top_button_frame,
        text="Disable" if enabled else "Enable",
        command=toggle_enabled,
        bg=BUTTON_ENABLED_COLOR if enabled else BUTTON_DISABLED_COLOR,
        activebackground=BUTTON_ENABLED_ACTIVE_COLOR if enabled else BUTTON_DISABLED_COLOR,
        **button_style,
    )
    enable_disable_button.pack(side=LEFT, fill="x", expand=True, padx=(0, 2))

    quit_button = Button(top_button_frame, text="Quit", command=quit_app, bg=BUTTON_QUIT_COLOR, activebackground=BUTTON_QUIT_ACTIVE_COLOR, **button_style)
    quit_button.pack(side=LEFT, fill="x", expand=True, padx=(2, 0))

    bottom_button_frame = Frame(control_window)
    bottom_button_frame.pack(pady=2, padx=5, fill="x")

    character_detection_button = Button(
        bottom_button_frame,
        text=f"{'Disable' if character_detection_enabled else 'Enable'} Character Detection",
        command=toggle_character_detection,
        bg=BUTTON_ENABLED_COLOR if character_detection_enabled else BUTTON_DISABLED_COLOR,
        activebackground=BUTTON_ENABLED_ACTIVE_COLOR if character_detection_enabled else BUTTON_DISABLED_COLOR,
        **button_style,
    )
    character_detection_button.pack(side=TOP, fill="x", expand=True, pady=2)

    advanced_mode_button = Button(
        bottom_button_frame,
        text=f"{'Disable' if advanced_mode_enabled else 'Enable'} Advanced Mode",
        command=toggle_advanced_mode,
        bg=BUTTON_ENABLED_COLOR if advanced_mode_enabled else BUTTON_DISABLED_COLOR,
        activebackground=BUTTON_ENABLED_ACTIVE_COLOR if advanced_mode_enabled else BUTTON_DISABLED_ACTIVE_COLOR,
        **button_style,
    )
    advanced_mode_button.pack(side=TOP, fill="x", expand=True, pady=2)

    debug_mode_button = Button(
        bottom_button_frame,
        text=f"{'Disable' if DEBUG else 'Enable'} Debug Mode",
        command=toggle_debug_mode,
        bg=BUTTON_ENABLED_COLOR if DEBUG else BUTTON_DISABLED_COLOR,
        activebackground=BUTTON_ENABLED_ACTIVE_COLOR if DEBUG else BUTTON_DISABLED_ACTIVE_COLOR,
        **button_style,
    )
    debug_mode_button.pack(side=TOP, fill="x", expand=True, pady=2)

    detailed_scaling_button = Button(
        bottom_button_frame,
        text=f"{'Disable' if detailed_scaling_enabled else 'Enable'} Detailed Scaling",
        command=toggle_detailed_scaling,
        bg=BUTTON_ENABLED_COLOR if detailed_scaling_enabled else BUTTON_DISABLED_COLOR,
        activebackground=BUTTON_ENABLED_ACTIVE_COLOR if detailed_scaling_enabled else BUTTON_DISABLED_ACTIVE_COLOR,
        **button_style,
    )
    detailed_scaling_button.pack(side=TOP, fill="x", expand=True, pady=2)

    Button(bottom_button_frame, text="Open Map", command=open_map_overlay, bg=BUTTON_QUIT_COLOR, activebackground=BUTTON_QUIT_ACTIVE_COLOR, **button_style).pack(
        side=TOP, fill="x", expand=True, pady=2
    )

    control_character_frame = Frame(control_window)
    control_character_frame.pack(side=TOP, fill="x", expand=False, padx=5, pady=4)
    Label(control_character_frame, text="Character:", font=("Arial", 10, "bold")).pack(side=LEFT, padx=(10, 10))
    create_control_character_menu()

    language_frame = Frame(control_window)
    language_frame.pack(side=TOP, fill="x", expand=False, padx=5, pady=4)

    language_label = Label(language_frame, text="Language:", font=("Arial", 10, "bold"))
    language_label.pack(side=LEFT, padx=(10, 10))

    language_var = StringVar(value=selected_language)
    language_dropdown = OptionMenu(language_frame, language_var, *LANGUAGES, command=on_language_selected)
    language_dropdown.config(bg="lightgray", fg="black", font=("Arial", 10, "bold"), bd=0, highlightthickness=0)
    language_dropdown.pack(side=LEFT, fill="x", expand=True, padx=(10, 0))

    extensions_text = "No extensions loaded."
    if len(loaded_extensions) > 0:
        extensions_text = f"Loaded Extensions (mode: {extension_load_mode}):\n"
        for extension_name, module_names in loaded_extensions.items():
            module_names_py = [f"{module_name}.py" for module_name in module_names]
            extensions_text += f"- {extension_name} ({', '.join(module_names_py)})\n"
    extensions_label = Label(
        control_window,
        text=extensions_text,
        font=("Consolas", 8),
        fg="white",
        bg="black",
        justify="left",
        anchor="nw",
    )
    extensions_label.pack(side=TOP, fill="both", expand=True, padx=5, pady=5)

    version_label = Label(
        control_window,
        text=f"Version {APP_VERSION}",
        font=("Arial", 8),
        fg="gray",
        anchor="sw",
    )
    version_label.place(relx=0.99, rely=1, anchor="se")

    return control_window


@lru_cache(maxsize=128)
def get_resized_button_image(image_path: str, width: int, height: int) -> ndarray:
    # Button templates and masks are static, so each resized version is computed once per resolution.
    # The returned arrays are shared, so callers must not modify them in place.
    return resize(array(IMAGE_CACHE.get_image(image_path)), (width, height), interpolation=INTER_AREA)


# Separate check_confirm_button into two functions to improve readability and maintainability.
def find_button(gray: ndarray) -> bool:
    screen_height, screen_width = gray.shape[:2]

    for button_type in BUTTON_TYPES:
        for geometry_type in BUTTON_GEOMETRY_TYPES:
            top, bottom, left, right = get_button_coordinates(screen_width, screen_height, geometry_type)
            comp_img_np = gray[top:bottom, left:right]
            width, height = comp_img_np.shape[1], comp_img_np.shape[0]
            mask_path = path.join(RESOURCES_PATH, "buttons", f"{geometry_type}_mask.png")
            mask_np = get_resized_button_image(mask_path, width, height)
            comp_img_np = bitwise_and(comp_img_np, mask_np)

            for controller_type in CONTROLLER_TYPES_BY_BUTTON_GEOMETRY[geometry_type]:
                ref_img_path = path.join(RESOURCES_PATH, "buttons", f"{button_type}_{controller_type}.png")
                ref_img_np = bitwise_and(get_resized_button_image(ref_img_path, width, height), mask_np)

                found: bool = not are_images_different(ref_img_np, comp_img_np, 15)
                if found:
                    DEBUG_WINDOW.found_button(button_type, geometry_type, screen_width, screen_height)
                    return True
    return False


def get_screen_grab_gray() -> ndarray:
    """
    Returns the latest screen grab as a grayscale array. The grab is refreshed at most once per
    MINIMUM_TIME_BETWEEN_SCREENGRABS, and the (expensive) grayscale conversion is shared between all detection threads.
    """
    global last_screengrab, last_screengrab_gray, last_screengrab_time, screengrab_lock, screen_width_real, screen_height_real
    with screengrab_lock:
        current_time = time()
        if current_time - last_screengrab_time >= MINIMUM_TIME_BETWEEN_SCREENGRABS or last_screengrab is None:
            last_screengrab = ImageGrab.grab()
            last_screengrab_gray = None
            last_screengrab_time = current_time
            if last_screengrab.width != screen_width_real or last_screengrab.height != screen_height_real:
                # Update the real screen dimensions if they have changed
                screen_width_real = last_screengrab.width
                screen_height_real = last_screengrab.height
        if last_screengrab_gray is None:
            last_screengrab_gray = cvtColor(array(last_screengrab), COLOR_BGR2GRAY)
        return last_screengrab_gray


def get_eff_detection_id(detection_id: str) -> str | None:
    global current_menu_state, current_menu_state_lock
    if detection_id == ARMAMENT_DETECTION_DEFAULT_REPLACE:
        with current_menu_state_lock:
            if current_menu_state == MENU_STATE_DEFAULT:
                return ARMAMENT_DETECTION_DEFAULT_REPLACE
            else:
                return None
    elif detection_id == ARMAMENT_DETECTION_DEFAULT:
        with current_menu_state_lock:
            if current_menu_state == MENU_STATE_DEFAULT:
                return ARMAMENT_DETECTION_DEFAULT
            elif current_menu_state == MENU_STATE_SHOP:
                return ARMAMENT_DETECTION_SHOP
            elif current_menu_state == MENU_STATE_DORMANT_POWER:
                return ARMAMENT_DETECTION_BOSS_DROP
    return detection_id


def get_cropped_area(box_identifier: str) -> ndarray | None:
    global button_detection_required
    gray = get_screen_grab_gray()
    try:
        button_detected: bool = find_button(gray)
        if button_detection_required and not button_detected:
            return None
        elif not button_detection_required and button_detected:
            # The first time that we detect one of the buttons in question, we enable the "detection_required" flag,
            # so that we can start preventing the OCR from running when it's not necessary.
            button_detection_required = True
    except Exception as e:
        log_error(e, fatal=False)
        # Ignore error and continue as normal

    height, width = gray.shape[:2]
    top, bottom, left, right = get_detection_box_coordinates(box_identifier, width, height)
    return gray[top:bottom, left:right]


def run_ocr(eff_detection_id: str, img_for_ocr: ndarray) -> str:
    DEBUG_WINDOW.begin_ocr(eff_detection_id, img_for_ocr)
    tessdata_lang = TESSERACT_LANGUAGES[selected_language]
    text = read_text(img_for_ocr, tessdata_lang, 7, TESSERACT_VARIABLES, TESSERACT_TIMEOUT)
    text = text.strip()
    DEBUG_WINDOW.end_ocr(eff_detection_id, text)
    return text


def run_ocr_with_fallback(eff_detection_id: str, cropped: ndarray, img_for_ocr: ndarray, is_valid: Callable[[str], bool] | None) -> tuple[str, bool]:
    """
    Runs the OCR on the regular image. If the result is not accepted by is_valid, retries with cleaner variants of the same area
    (see OCR_FALLBACK_TOPHAT_VARIANTS) and returns the first accepted text, or the original text if none is accepted.
    The second value tells whether a fallback variant produced the returned text.
    """
    text = run_ocr(eff_detection_id, img_for_ocr)
    if is_valid is None or is_valid(text):
        return text, False
    variants = []
    for kernel_1080p, level in OCR_FALLBACK_TOPHAT_VARIANTS:
        kernel = max(3, int(round(kernel_1080p * screen_height_real / 1080))) | 1
        tophat = morphologyEx(cropped, MORPH_TOPHAT, getStructuringElement(MORPH_RECT, (kernel, kernel)))
        _, variant = threshold(tophat, level, 255, THRESH_BINARY_INV)
        variants.append(variant)
    # Each reading is its own Tesseract process, so reading the variants side by side costs about the time of one.
    for variant_text in OCR_POOL.map(lambda image: run_ocr(eff_detection_id, image), variants):
        if is_valid(variant_text):
            return variant_text, True
    return text, False


def detect_text(detection_id: str, is_valid: Callable[[str], bool] | None = None, force_eff_id: str | None = None) -> tuple[int, str]:
    global previous_armament_img, previous_armament_name, last_armament_pixel_set, last_replace_armament_pixel_set, previous_replace_armament_img, previous_replace_armament_name, current_menu_state, current_menu_state_lock, pixelset_cache, screen_width_real, screen_height_real, previous_imgs_lock, previous_matches_lock, last_pixelsets_lock, previous_imgs, previous_matches, last_pixelsets, DEBUG_WINDOW

    # Get a more specific detection ID if necessary, for example, due to the current menu state.
    eff_detection_id = force_eff_id or get_eff_detection_id(detection_id)
    if eff_detection_id is None:
        return (TEXT_ORIGIN_NONE, "")

    cropped = get_cropped_area(eff_detection_id)
    if cropped is None:
        return (TEXT_ORIGIN_NONE, "")
    _, img_for_ocr = threshold(cropped, 115, 255, THRESH_BINARY_INV)

    # To avoid unnecessary processing, we check if the image has changed since the last detection.
    with previous_imgs_lock, previous_matches_lock:
        if same_picture(previous_imgs[eff_detection_id], img_for_ocr):
            return previous_matches[eff_detection_id]

    # To save time and resources in future detection of the same armament, we generate a pixel set
    # and check if it matches any of the previously saved pixel sets.
    pixel_set: PixelSet = PixelSet(pixelset_cache, cropped, screen_width_real, screen_height_real, eff_detection_id)
    pixel_set_match = pixel_set.find_match(eff_detection_id)
    if pixel_set_match != "":
        DEBUG_WINDOW.matched_pixelset(eff_detection_id, pixel_set_match)
        with previous_imgs_lock, previous_matches_lock, last_pixelsets_lock:
            previous_imgs[eff_detection_id] = img_for_ocr
            previous_matches[eff_detection_id] = (TEXT_ORIGIN_PIXELSET, pixel_set_match)
            last_pixelsets[eff_detection_id] = None
        return (TEXT_ORIGIN_PIXELSET, pixel_set_match)

    # If the detection area contains too few relevant colored pixels, we assume that the OCR will be unable to detect anything useful.
    if pixel_set.size() / (pixel_set.width * pixel_set.height) < OCR_MINIMUM_PIXELS_PERCENTS[eff_detection_id]:
        return (TEXT_ORIGIN_NONE, "")

    # Character detection is stable enough that we can ditch the OCR completely if we have already learned a pixel set for each character for this resolution.
    if eff_detection_id == CHARACTER_DETECTION and pixelset_cache.all_characters_learned(screen_width_real, screen_height_real):
        return (TEXT_ORIGIN_NONE, "")

    # Last resource: OCR
    text, used_fallback = run_ocr_with_fallback(eff_detection_id, cropped, img_for_ocr, is_valid)
    text_origin = TEXT_ORIGIN_OCR_FALLBACK if used_fallback else TEXT_ORIGIN_OCR

    # Save all the relevant data for the next detection.
    with previous_imgs_lock, previous_matches_lock, last_pixelsets_lock:
        previous_imgs[eff_detection_id] = img_for_ocr
        previous_matches[eff_detection_id] = (text_origin, text)
        # Pixel sets are only learned from regular OCR results, so a noisy backdrop cannot overwrite a clean reference.
        last_pixelsets[eff_detection_id] = None if used_fallback else pixel_set
    return (text_origin, text)


# -------------------------- Classes ---------------------------#


class DetectionThread(Thread):
    def __init__(self, detection_id: str, function: Callable, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._stop_event = Event()
        self.detection_id = detection_id
        self.function = function

    def run(self) -> None:
        DEBUG_WINDOW.thread_started(self.detection_id)
        while not self.is_stopped():
            if map_feature is not None and map_feature.away and not DEBUG:
                sleep(0.3)
                continue
            # after Day 2 only the character selection screen (a reset point) is still watched
            if map_feature is not None and map_feature.run_over and self.detection_id != CHARACTER_DETECTION:
                if self.detection_id != MENU_DETECTION:
                    update_armament_feedback_labels_general(self.detection_id)
                sleep(0.3)
                continue
            t0 = time()
            try:
                self.function(self.detection_id)
            except Exception as e:
                log_error(e)
            t1 = time()
            sleep_time = max(0, DETECTION_LOOP_PERIODS[self.detection_id] - (t1 - t0))
            sleep(sleep_time)
        DEBUG_WINDOW.thread_stopped(self.detection_id)

    def stop(self) -> None:
        self._stop_event.set()

    def is_stopped(self) -> bool:
        return self._stop_event.is_set()


def convert_menu_title_to_state(title: str) -> str:
    if title in MENU_STATES:
        return title
    if title in SHOP_LANGUAGES.values():
        return MENU_STATE_SHOP
    elif title in DORMANT_POWER_LANGUAGES.values():
        return MENU_STATE_DORMANT_POWER
    return MENU_STATE_DEFAULT


def learn_pixelset(detection_id: str, text_origin: int, match_result: int, match: Any, get_id: Callable) -> None:
    # Learn the pixel set if it is a perfect match
    with last_pixelsets_lock:
        last_pixelset: PixelSet | None = last_pixelsets[detection_id]
        if last_pixelset and text_origin == TEXT_ORIGIN_OCR and match_result == PERFECT_MATCH:
            last_pixelset.write(get_id(match))
        last_pixelsets[detection_id] = None  # Reset the last pixel set


def detect_menu(detection_id: str) -> None:
    global current_menu_state, current_menu_state_lock
    with selected_language_lock:
        text_origin, text = detect_text(MENU_DETECTION)
        dormant_power_title = DORMANT_POWER_LANGUAGES[selected_language]
        shop_title = SHOP_LANGUAGES[selected_language]
        if text_origin == TEXT_ORIGIN_PIXELSET:
            # Older versions saved these pixel sets under the state name instead of the menu title, so translate them.
            text = {MENU_STATE_DORMANT_POWER: dormant_power_title, MENU_STATE_SHOP: shop_title}.get(text, text)
        match_result, matched_title = find_match(detection_id, selected_language, text_origin, text, [dormant_power_title, shop_title], lambda x: x)
        match = convert_menu_title_to_state(matched_title) if match_result != NO_MATCH else MENU_STATE_DEFAULT
    with current_menu_state_lock:
        if match == current_menu_state:
            return
        if match == MENU_STATE_DEFAULT and time() < menu_override_until:
            return  # the state was found from an item name a moment ago; the title could not be read, so do not undo it
        DEBUG_WINDOW.found_match(detection_id, text_origin, text, match_result, match)
        current_menu_state = match
        if match != MENU_STATE_DEFAULT:  # Do not learn pixelset for the default menu state (which represents the absence of a menu)
            # The pixel set must be saved under the menu title (not the state name), because that is what the matching compares against.
            learn_pixelset(detection_id, text_origin, match_result, matched_title, lambda x: x)


def detect_character(detection_id: str) -> None:
    global current_character_id, current_character_id_lock, character_detection_enabled, character_detection_enabled_lock, DEBUG_WINDOW
    with character_detection_enabled_lock:
        if not character_detection_enabled:
            return
    with selected_language_lock:
        text_origin, text = detect_text(detection_id)
        match_result, match = find_match(
            detection_id, selected_language, text_origin, text, get_all_character_specs(), lambda character_spec: character_spec["name"]
        )
    if match_result == NO_MATCH:
        return
    if map_feature is not None:
        map_feature.character_screen_seen()  # the character selection screen is open
    with current_character_id_lock:
        if match["id"] != current_character_id:
            DEBUG_WINDOW.found_match(detection_id, text_origin, text, match_result, match["name"])
            current_character_id = match["id"]
            update_current_character_dropdown(match)
            learn_pixelset(detection_id, text_origin, match_result, match, lambda x: x["name"])


def refresh_menu_override() -> None:
    """While the menu state was found from an armament name (not from the title), keep it for a few seconds after each new match."""
    global menu_override_until
    if time() < menu_override_until:
        menu_override_until = time() + MENU_OVERRIDE_SECONDS


def detect_in_other_menus(is_known_name: Callable[[str], bool], grabbable_specs: list) -> tuple[int, Any]:
    """
    The title of the menu is how the program knows where the name of the item is (Dormant Power and the shop show it elsewhere).
    If the title could not be read, nothing is found in the usual place; so the other places are tried too, and the menu state is
    corrected when an item name is found there.
    """
    global current_menu_state, menu_override_until
    with current_menu_state_lock:
        if current_menu_state != MENU_STATE_DEFAULT:
            return NO_MATCH, None
    for alt_id, alt_state in ((ARMAMENT_DETECTION_BOSS_DROP, MENU_STATE_DORMANT_POWER), (ARMAMENT_DETECTION_SHOP, MENU_STATE_SHOP)):
        text_origin, text = detect_text(ARMAMENT_DETECTION_DEFAULT, is_known_name, force_eff_id=alt_id)
        result, spec = find_match(alt_id, selected_language, text_origin, text, grabbable_specs, lambda grabbable_spec: grabbable_spec["name"])
        if result != NO_MATCH:
            with current_menu_state_lock:
                current_menu_state = alt_state
                menu_override_until = time() + MENU_OVERRIDE_SECONDS
            DEBUG_WINDOW.found_match(MENU_DETECTION, text_origin, alt_state, PERFECT_MATCH, alt_state)
            return result, spec
    return NO_MATCH, None


def detect_armament(detection_id: str) -> None:
    character_spec: dict | None = get_current_character_spec()
    if character_spec is None:
        return
    with selected_language_lock:
        grabbable_specs = get_all_grabbable_specs()

        def is_known_name(text: str) -> bool:
            # Used to decide whether a result is worth trusting or the OCR should be retried with a cleaner image.
            result, _ = find_match(detection_id, selected_language, TEXT_ORIGIN_OCR, text, grabbable_specs, lambda spec: spec["name"], exhaustive=False)
            return result != NO_MATCH

        text_origin, text = detect_text(detection_id, is_known_name)
        match_result, match_spec = find_match(
            detection_id, selected_language, text_origin, text, get_all_grabbable_specs(), lambda grabbable_spec: grabbable_spec["name"]
        )
        if match_result == NO_MATCH and detection_id == ARMAMENT_DETECTION_DEFAULT:
            match_result, match_spec = detect_in_other_menus(is_known_name, grabbable_specs)
    if match_result != NO_MATCH:
        refresh_menu_override()
    if match_result == NO_MATCH:
        update_armament_feedback_labels_general(detection_id)
        return
    DEBUG_WINDOW.found_match(detection_id, text_origin, text, match_result, match_spec["name"])
    update_armament_feedback_labels_general(detection_id, character_spec, match_spec)
    eff_detection_id = get_eff_detection_id(detection_id)
    if eff_detection_id is not None:
        learn_pixelset(eff_detection_id, text_origin, match_result, match_spec, lambda x: x["id"])


# -------------------------- Main ------------------------------#


if __name__ == "__main__":
    load_configs()
    makedirs(PROGRAM_DATA_PATH, exist_ok=True)
    makedirs(TESSDATA_PATH, exist_ok=True)
    makedirs(PIXEL_SETS_PATH, exist_ok=True)
    makedirs(EXTENSIONS_PATH, exist_ok=True)
    if DEBUG:
        makedirs(DEBUG_PATH, exist_ok=True)

    root = Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.wm_attributes("-transparentcolor", "black")
    icon_image = PhotoImage(file=ICON_PATH)
    root.iconphoto(True, icon_image)

    screen_width_ui = root.winfo_screenwidth()
    screen_height_ui = root.winfo_screenheight()

    img = ImageGrab.grab()
    screen_width_real = img.width
    screen_height_real = img.height
    del img

    root.geometry(f"{screen_width_ui}x{screen_height_ui}+0+0")
    root.config(bg="black")
    root.withdraw()

    basic_armament_feedback_label_font_size = int(screen_height_ui * 0.014)
    advanced_armament_feedback_label_font_size = int(screen_height_ui * 0.012)
    current_character_label_font_size = int(screen_height_ui * 0.008)

    basic_armament_feedback_label = Label(root, text="", fg="white", bg="black", font=("Arial", basic_armament_feedback_label_font_size))
    basic_armament_feedback_label.pack()
    relx, rely = get_ui_element_coordinates_rel(ARMAMENT_DETECTION_DEFAULT, screen_width_ui, screen_height_ui)
    basic_armament_feedback_label.place(relx=relx, rely=rely, anchor="nw")

    advanced_armament_feedback_label = Label(root, text="", fg="white", bg="black", font=("Consolas", advanced_armament_feedback_label_font_size))
    advanced_armament_feedback_label.pack()
    rely, _, relx, _ = get_detection_box_coordinates(ARMAMENT_DETECTION_DEFAULT, screen_width_ui, screen_height_ui)
    advanced_armament_feedback_label.place(relx=relx, rely=rely, anchor="sw")

    replace_basic_armament_feedback_label = Label(root, text="", fg="white", bg="black", font=("Arial", basic_armament_feedback_label_font_size))
    replace_basic_armament_feedback_label.pack()
    relx, rely = get_ui_element_coordinates_rel(ARMAMENT_DETECTION_DEFAULT, screen_width_ui, screen_height_ui)
    relx += REPLACE_ARMAMENT_REL_POS_TO_NAME
    replace_basic_armament_feedback_label.place(relx=relx, rely=rely, anchor="nw")

    replace_advanced_armament_feedback_label = Label(root, text="", fg="white", bg="black", font=("Consolas", advanced_armament_feedback_label_font_size))
    replace_advanced_armament_feedback_label.pack()
    rely, _, relx, _ = get_detection_box_coordinates(ARMAMENT_DETECTION_DEFAULT, screen_width_ui, screen_height_ui)
    relx += REPLACE_ARMAMENT_REL_POS_TO_NAME
    replace_advanced_armament_feedback_label.place(relx=relx, rely=rely, anchor="sw")

    character_detection_thread = DetectionThread(detection_id=CHARACTER_DETECTION, function=detect_character, daemon=True)
    menu_detection_thread = DetectionThread(detection_id=MENU_DETECTION, function=detect_menu, daemon=True)
    armament_detection_thread = DetectionThread(detection_id=ARMAMENT_DETECTION_DEFAULT, function=detect_armament, daemon=True)
    replace_armament_detection_thread = DetectionThread(detection_id=ARMAMENT_DETECTION_DEFAULT_REPLACE, function=detect_armament, daemon=True)
    DEBUG_WINDOW = DebugWindow(root, DEBUG, DEBUG_PATH)

    extensible_function_specs = {
        "get_basic_label_icons": getfullargspec(get_basic_label_icons),
        "get_advanced_label_text": getfullargspec(get_advanced_label_text),
    }
    extension_load_mode, loaded_extensions = load_extensions(EXTENSIONS_PATH, extensible_function_specs)

    if selected_language not in LANGUAGES:
        selected_language = DEFAULT_LANGUAGE
    download_tessdata(selected_language, TESSDATA_PATH)
    load_all_character_specs(RESOURCES_PATH, selected_language)
    load_all_grabbable_specs(RESOURCES_PATH, selected_language)

    current_character_var = StringVar(value=NO_CHARACTER)
    create_character_dropdown()

    pixelset_cache = PixelSetCache(PIXEL_SETS_PATH, selected_language, DEBUG)
    update_armament_feedback_labels()
    update_current_character_dropdown(None)
    control_window = None
    language_var = StringVar(value=selected_language)
    if create_new_control_panel() is None:
        control_window = create_control_window()
        start_map_hotkeys()
    try:
        root.deiconify()
        do_start: bool
        with character_detection_enabled_lock:
            do_start = character_detection_enabled
        if do_start:
            character_detection_thread.start()
        menu_detection_thread.start()
        armament_detection_thread.start()
        replace_armament_detection_thread.start()
        print("Ready!")
        root.mainloop()
    except Exception as e:
        log_error(e, True)
    except KeyboardInterrupt:
        print("Manual program stop.")
        quit_app()
