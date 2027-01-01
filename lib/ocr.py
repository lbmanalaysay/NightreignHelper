"""
Text reading with Tesseract loaded into the program. Running tesseract.exe for every reading (what pytesseract does) starts a
process and loads the whole language file each time; here that happens once. If the library cannot be used, pytesseract is.
"""

import ctypes
import os
from queue import Empty, Queue
from threading import Lock

import numpy as np
from pytesseract import pytesseract

from lib import diag

_library = None
_library_failed = False
_unavailable: set = set()  # (language, variables) no engine could be made for
_lock = Lock()
_idle: dict[tuple, Queue] = {}  # (language, variables) -> engines ready to use; an engine serves one thread at a time


def _load(folder: str):
    if hasattr(os, "add_dll_directory"):  # Windows: the libraries Tesseract needs are next to it
        os.add_dll_directory(folder)
        lib = ctypes.CDLL(os.path.join(folder, "libtesseract-5.dll"))
    else:
        lib = ctypes.CDLL("libtesseract.so.5")
    handle, text = ctypes.c_void_p, ctypes.c_char_p
    number = ctypes.c_int
    for name, result, arguments in (
        ("TessBaseAPICreate", handle, []),
        ("TessBaseAPIInit3", number, [handle, text, text]),
        ("TessBaseAPISetVariable", number, [handle, text, text]),
        ("TessBaseAPISetPageSegMode", None, [handle, number]),
        ("TessBaseAPISetImage", None, [handle, ctypes.c_void_p, number, number, number, number]),
        ("TessBaseAPISetSourceResolution", None, [handle, number]),
        ("TessBaseAPIGetUTF8Text", ctypes.c_void_p, [handle]),
        ("TessBaseAPIClear", None, [handle]),
        ("TessDeleteText", None, [ctypes.c_void_p]),
    ):
        function = getattr(lib, name)
        function.restype, function.argtypes = result, arguments
    return lib


def _library_for_reading():
    global _library, _library_failed
    with _lock:
        if _library is None and not _library_failed:
            try:
                _library = _load(os.path.dirname(pytesseract.tesseract_cmd))
                diag.log("ocr", "Tesseract loaded into the program")
            except Exception as error_:
                _library_failed = True
                diag.error("ocr", f"Tesseract could not be loaded, using tesseract.exe instead: {error_!r}")
        return _library


def _new_engine(lib, language: str, variables: tuple):
    engine = lib.TessBaseAPICreate()
    data = os.environ.get("TESSDATA_PREFIX")
    if lib.TessBaseAPIInit3(engine, data.encode() if data else None, language.encode()) != 0:
        return None
    for name, value in variables:
        lib.TessBaseAPISetVariable(engine, name.encode(), value.encode())
    return engine


def read_text(image: np.ndarray, language: str, psm: int, variables: tuple = (), timeout: float = 3) -> str:
    """The text in a grayscale or black-and-white picture. `variables` are Tesseract settings as (name, value) pairs."""
    lib = _library_for_reading()
    if lib is not None and (language, variables) not in _unavailable:
        engines = _idle.setdefault((language, variables), Queue())
        try:
            engine = engines.get_nowait()
        except Empty:
            engine = _new_engine(lib, language, variables)
        if engine is not None:
            pixels = np.ascontiguousarray(image, dtype=np.uint8)
            height, width = pixels.shape[:2]
            lib.TessBaseAPISetPageSegMode(engine, psm)
            lib.TessBaseAPISetImage(engine, pixels.ctypes.data_as(ctypes.c_void_p), width, height, 1, width)
            lib.TessBaseAPISetSourceResolution(engine, 70)
            found = lib.TessBaseAPIGetUTF8Text(engine)
            text = ctypes.string_at(found).decode("utf-8", "replace") if found else ""
            if found:
                lib.TessDeleteText(found)
            lib.TessBaseAPIClear(engine)
            engines.put(engine)
            return text
        _unavailable.add((language, variables))
        diag.error("ocr", f"Tesseract could not load the language {language!r}, using tesseract.exe instead")
    config = f"--oem 3 --psm {psm}" + "".join(f" -c {name}={value}" for name, value in variables)
    return pytesseract.image_to_string(image, config=config, lang=language, timeout=timeout)
