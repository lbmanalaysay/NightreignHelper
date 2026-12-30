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


_VK = {"<ctrl>": 0x11, "<alt>": 0x12, "<shift>": 0x10, "<up>": 0x26, "<down>": 0x28, "<left>": 0x25, "<right>": 0x27, "<page_up>": 0x21, "<page_down>": 0x22,
       "<home>": 0x24, "<end>": 0x23, "<insert>": 0x2D, "<delete>": 0x2E, "<backspace>": 0x08, "<tab>": 0x09, "<space>": 0x20, "<enter>": 0x0D}


def keys_down(hotkey: str) -> bool:
    """Windows: are all the keys of a hotkey text such as "<ctrl>+<alt>+<up>" held down right now? (False elsewhere or for an empty text.)"""
    if not hotkey or hotkey.startswith("pad:"):
        return False
    try:
        from ctypes import windll
    except ImportError:
        return False
    codes = []
    for part in hotkey.split("+"):
        if part in _VK:
            codes.append(_VK[part])
        elif part.startswith("<f") and part[2:-1].isdigit():
            codes.append(0x6F + int(part[2:-1]))
        elif len(part) == 1:
            codes.append(ord(part.upper()))
        else:
            return False
    return bool(codes) and all(windll.user32.GetAsyncKeyState(code) & 0x8000 for code in codes)
