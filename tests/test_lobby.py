from os import path

import cv2
import numpy as np

from lib.lobby import TITLE_X, TITLE_Y, LobbyDetector

RESOURCES = path.join(path.dirname(path.dirname(__file__)), "resources")


def screen(width=1920, height=1080, menu=True):
    picture = np.full((1080, 1920, 3), 30, np.uint8)
    picture[::7, ::5] = 90  # some background detail
    if menu:
        title = cv2.imread(path.join(RESOURCES, "lobby", "expeditions.png"))
        picture[TITLE_Y:TITLE_Y + title.shape[0], TITLE_X:TITLE_X + title.shape[1]] = title
    return cv2.resize(picture, (width, height), interpolation=cv2.INTER_AREA if height < 1080 else cv2.INTER_CUBIC)


def seen(picture):
    height, width = picture.shape[:2]
    return LobbyDetector(RESOURCES, (width, height)).visible(lambda b: picture[b[1]:b[3], b[0]:b[2]])


def test_menu_found_at_common_resolutions():
    for size in ((1920, 1080), (2560, 1440), (3840, 2160), (1600, 900)):
        assert seen(screen(*size)), size


def test_other_screens_are_not_the_menu():
    assert not seen(screen(menu=False))
    assert not seen(np.zeros((1080, 1920, 3), np.uint8))
