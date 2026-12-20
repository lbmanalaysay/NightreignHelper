import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib.constants import ARMAMENT_DETECTION_DEFAULT, GOOD_MATCH, NO_MATCH, PERFECT_MATCH, TEXT_ORIGIN_OCR
from lib.misc import PixelSet, find_match, text_matches, version_is_older


def test_version_is_older():
    assert version_is_older("2.0.0", "2.0.1")
    assert version_is_older("1.9.9", "2.0.0")
    assert not version_is_older("2.4.1", "2.4.1")
    assert not version_is_older("2.4.1", "2.3.0")
    # Versions of different length must compare as if padded with zeros.
    assert version_is_older("2.4", "2.4.1")
    assert not version_is_older("2.4.0", "2.4")


def test_text_matches_perfect_and_good():
    result, similarity = text_matches("Uchigatana", "Uchigatana", ARMAMENT_DETECTION_DEFAULT, "engus")
    assert (result, similarity) == (PERFECT_MATCH, 1)
    # A dropped letter keeps the same character set, which Jaccard similarity treats as a near-perfect match.
    result, _ = text_matches("Uchigatan", "Uchigatana", ARMAMENT_DETECTION_DEFAULT, "engus")
    assert result == GOOD_MATCH
    result, _ = text_matches("Completely different", "Uchigatana", ARMAMENT_DETECTION_DEFAULT, "engus")
    assert result == NO_MATCH


def test_text_matches_ocr_quirks():
    # "!" is read for "l" and "+" for "t" by the OCR, and curly quotes must be normalized.
    assert text_matches("Ba!d", "Bald", ARMAMENT_DETECTION_DEFAULT, "engus")[0] == PERFECT_MATCH
    assert text_matches("Raptor’s Black Feathers", "Raptor's Black Feathers", ARMAMENT_DETECTION_DEFAULT, "engus")[0] == PERFECT_MATCH


def test_find_match_prefers_best():
    names = ["Dagger", "Uchigatana", "Katana"]
    result, match = find_match(ARMAMENT_DETECTION_DEFAULT, "engus", TEXT_ORIGIN_OCR, "Uchigatana", names, lambda x: x)
    assert (result, match) == (PERFECT_MATCH, "Uchigatana")
    assert find_match(ARMAMENT_DETECTION_DEFAULT, "engus", TEXT_ORIGIN_OCR, "", names, lambda x: x) == (NO_MATCH, None)


def test_pixelset_collects_bright_pixels():
    from lib.misc import PixelSetCache
    import tempfile

    cropped = np.zeros((20, 30), dtype=np.uint8)
    cropped[3, 4] = 255
    cropped[10, 25] = 255
    with tempfile.TemporaryDirectory() as tmp:
        pixelset = PixelSet(PixelSetCache(tmp, "engus"), cropped, 1920, 1080, ARMAMENT_DETECTION_DEFAULT)
    assert pixelset.size() == 2
    assert pixelset.pixelset == {(4, 3), (25, 10)}


def test_find_match_accepts_fallback_ocr_origin():
    from lib.constants import TEXT_ORIGIN_OCR_FALLBACK

    names = ["Dagger", "Recluse's Staff"]
    result, match = find_match(ARMAMENT_DETECTION_DEFAULT, "engus", TEXT_ORIGIN_OCR_FALLBACK, "Recluse's Staff", names, lambda x: x)
    assert (result, match) == (PERFECT_MATCH, "Recluse's Staff")
