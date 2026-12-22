"""Turns a key pressed in the interface into the pynput hotkey format used by HotkeyManager, e.g. Ctrl+Alt+M -> "<ctrl>+<alt>+m"."""

SPECIAL = {
    "Left": "<left>", "Right": "<right>", "Up": "<up>", "Down": "<down>", "PageUp": "<page_up>", "PageDown": "<page_down>", "Home": "<home>",
    "End": "<end>", "PgUp": "<page_up>", "PgDown": "<page_down>", "Ins": "<insert>", "Del": "<delete>", "Backspace": "<backspace>", "Insert": "<insert>", "Delete": "<delete>", "Tab": "<tab>", "Space": "<space>", "Return": "<enter>", "Enter": "<enter>",
}
MODIFIER_KEYS = {"Control", "Ctrl", "Shift", "Alt", "Meta", "AltGr", "Super_L", "Super_R"}


def to_hotkey(key_name: str, ctrl: bool, alt: bool, shift: bool, text: str = "") -> str:
    """key_name is the name of the key ("M", "F5", "PageUp", ...). Returns "" for a lone modifier key, which cannot be a hotkey."""
    if key_name in MODIFIER_KEYS or not key_name:
        return ""
    if key_name in SPECIAL:
        main = SPECIAL[key_name]
    elif len(key_name) > 1 and key_name[0] == "F" and key_name[1:].isdigit():
        main = f"<{key_name.lower()}>"
    elif len(key_name) == 1:
        main = key_name.lower()
    elif text and len(text) == 1 and text.isprintable():
        main = text.lower()
    else:
        return ""
    parts = (["<ctrl>"] if ctrl else []) + (["<alt>"] if alt else []) + (["<shift>"] if shift else [])
    return "+".join(parts + [main])
