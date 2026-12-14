"""Extra visual evidence for the warm courtyard, no game input or state.

These tests supplement the generic board reader only. The empty edges were
calibrated on the preceding unobstructed frame (live5 T6 026); no card pools
or action results from a later picker are used to reconstruct a board.
"""
import numpy as np

import jaden_route_vision as vision
from jaden_lane_evidence import empty_at


# Only card portraits and two partial edge witnesses behind Gardna speech.
# Never use these scene fragments to declare a normal exposed slot vacant.
_TILES = {
    'set_edge': ((781,636,845,650), '9b43e6c6d6c6cac0bf5b402cd1c41e87', (67,18,2)),
    'empty_edge': ((889,635,920,649), '29a1aff383a1a1c170c77ee006820300', (149,75,17)),
    'shark': ((686,442,742,494), '8b785b6c2c92dad83fffb2c1793fa6d8', (108,116,115)),
    'alias': ((788,537,838,587), 'eae6f4fcecd8109bffef7ff68880c530', (129,165,190)),
    'gardna': ((892,537,942,587), 'b4b0191d8db5b0f79ca3ef701a3da140', (156,128,154)),
}


def _tile(frame, name):
    box, stamp, rgb = _TILES[name]
    crop = frame.crop(box)
    if np.abs(np.asarray(crop).mean((0,1)) - rgb).max() > 7:
        return False
    a = np.asarray(crop.resize((9,9)).convert('L'))
    bits = np.packbits(np.vstack((a[:8,1:] > a[:8,:-1], a[1:,:8] > a[:-1,:8])))
    return (int.from_bytes(bits.tobytes(), 'big') ^ int(stamp, 16)).bit_count() <= 9


def enemy_back(frame, is_set):
    return (is_set(frame, 813, 283) and empty_at(frame, 719, 243)
            and empty_at(frame, 906, 243))


def _summon_cover(frame):
    # The speech bubble hides the bodies, not the top of either portrait.
    # Require both outer edges and the actual opaque overlay; never infer
    # "empty" from a low-detail white patch or from a remembered click.
    white = np.asarray(frame.crop((808,656,945,675)))
    floor = np.asarray(frame.crop((808,711,945,730)))
    return (white.min() > 222 and floor.min() > 222
            and _tile(frame, 'set_edge') and _tile(frame, 'empty_edge'))


def backrow(frame, is_set):
    if not enemy_back(frame, is_set) or not empty_at(frame, 704, 635):
        return None
    if ((is_set(frame, 813, 683) and empty_at(frame, 922, 635))
            or _summon_cover(frame)):
        return 1, 1
    return None


def enemy(frame, reader, is_set):
    # All three opposing main zones and the other shared zone are empty.
    # This proves an Extra Deck body has a place even with three full mains.
    return (enemy_back(frame, is_set)
            and all(empty_at(frame, x, 334) for x in (714, 813, 912))
            and empty_at(frame, 912, 424) and _tile(frame, 'shark')
            and vision._same(frame, reader, (698,432,765,453), '2100', confidence=.93))


def bodies(frame, reader, is_set):
    same = vision._same
    return (enemy(frame, reader, is_set) and _summon_cover(frame)
            and same(frame, reader, (803,675,1092,709), '我以攻击状态召唤一个怪兽!', confidence=.92)
            and same(frame, reader, (1244,811,1410,836), '通常召唤[死灵守卫者]', confidence=.92)
            and same(frame, reader, (25,550,352,588), '死灵守卫者', confidence=.92)
            and _tile(frame, 'gardna') and _tile(frame, 'alias')
            and same(frame, reader, (903,596,961,620), '600', confidence=.90)
            and same(frame, reader, (768,616,862,637), '1300', confidence=.93)
            and vision._back(frame, 705, 566)
            and same(frame, reader, (665,596,762,617), '1900', confidence=.93)
            and same(frame, reader, (665,616,762,638), 'DEF1300', confidence=.93))
