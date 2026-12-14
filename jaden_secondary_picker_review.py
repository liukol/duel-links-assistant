"""Read-only review of saved Miracle Contact grids, not a client adapter.

Only unselected Flare/Glow and other cards' selected states were archived.
Even a fully consistent pair is structural evidence, never proof of a real
selection, legal materials, effect resolution or permission to act.
"""
from dataclasses import dataclass
from unicodedata import normalize

import cv2
import numpy as np
from PIL import Image

from jaden_extra import EXTRA_ART


@dataclass(frozen=True)
class SavedFrame:
    duel: str
    number: int
    turn: int
    image: Image.Image


@dataclass(frozen=True)
class Review:
    status: str
    reason: str
    cell: tuple[int, int] | None = None  # one-based row and column, not an input
    automatic = False
    selection_verified = False


_NAMES = {'flare': '火焰新宇侠', 'glow': '光辉新宇侠'}
# RGB means of the *small* Fire and Light orbs, not artwork class labels.
_ATTRIBUTE = {'flare': (203, 82, 94), 'glow': (153, 120, 102)}
_DETAILS = {'flare': (156, 72, 81), 'glow': (107, 104, 92)}
_GRID = tuple((545 + 107 * c, y) for y in (638, 757) for c in range(6))
# Lower-right EX glyph on an unrelated extra card (174804/01-016).
_EX = np.unpackbits(np.frombuffer(bytes.fromhex('00000003ed8c143460d0db050ca60000'),
                                  dtype=np.uint8))[:126].reshape(9, 14)


def _text(read, im, box):
    result = read(im, box)
    if (not result or len(result) != 2 or not isinstance(result[0], str)
            or result[1] is None or not 0.90 <= result[1] <= 1):
        return ''
    return ''.join(normalize('NFKC', result[0]).split())


def _panel(read, frame, selected):
    im = frame.image
    if not isinstance(im, Image.Image) or im.size != (1626, 971) or im.mode != 'RGB':
        return False
    if not frame.duel or frame.turn <= 0 or frame.number < 1:
        return False
    if (_text(read, im, (973, 61, 1050, 103)) != f'回合{frame.turn}'
            or _text(read, im, (921, 101, 1067, 127)) != '你行动步骤'
            or _text(read, im, (482, 538, 881, 570)) not in (
                '选择一个融合怪兽特殊召唤。', '选择一个融合怪兽特殊召唤')
            or _text(read, im, (777, 882, 851, 922)) != '确认'):
        return False
    if not selected and _text(read, im, (25, 550, 352, 588)) != '奇迹接触':
        return False
    # The second history layout follows a Red-Eyes chain (172350/01-034).
    latest = _text(read, im, (1243, 811, 1360, 837))
    if latest.startswith('发动[') and latest != '发动[奇迹接触]':
        return False
    if latest != '发动[奇迹接触]' and _text(read, im, (1243, 480, 1360, 506)) != '发动[奇迹接触]':
        return False
    a = np.asarray(im.crop((692, 883, 931, 919)), dtype=np.int16)
    if selected:
        return (a[:, :, 2] - a[:, :, 0] > 39).mean() > .75
    return ((np.ptp(a, axis=2) < 12) & (a[:, :, 1] > 25) & (a[:, :, 1] < 135)).mean() > .8


def _rails(im, x, y):
    flags = []
    for dx in (-37, 37):
        a = np.asarray(im.crop((x+dx-2, y-23, x+dx+3, y+25)), dtype=np.int16)
        r, g, b = a.transpose(2, 0, 1)
        for label, mask in (
            ('enemy', (r > 95) & (r > g+63) & (r > b+65)),
            ('selected', (g > 100) & (r > 72) & (g > r+10) & (b > 65) & (b < 165)),
            ('own', (b > 95) & (b > r+65) & (b > g+48)),
        ):
            if mask.mean(axis=0).max() > .85:
                flags.append(label)
                break
    return flags[0] if len(flags) == 2 and flags[0] == flags[1] else None


def _ex(im, x, y):
    glyph = np.asarray(im.crop((x-29, y+47, x-15, y+56))).min(axis=2) > 78
    return np.count_nonzero(glyph != _EX) <= 24


def _color(im, box, expected):
    return np.max(np.abs(np.asarray(im.crop(box)).mean((0, 1)) - expected)) < 12


def _portrait(im, x, y, key):
    tile = np.asarray(im.crop((x-32, y-35, x+33, y+28)))
    reference = cv2.resize(np.asarray(EXTRA_ART[key], dtype=np.uint8), (54, 54),
                           interpolation=cv2.INTER_CUBIC)[9:-9, 9:-9]
    scores = cv2.matchTemplate(cv2.GaussianBlur(tile, (7, 7), 2), reference,
                               cv2.TM_CCOEFF_NORMED)
    # Only the interior at this very slot. Do not snap arbitrary near misses.
    return float(scores[14:21, 11:18].max()) >= .88


def _same_grid(a, b):
    for x, y in _GRID:
        if _ex(a, x, y) != _ex(b, x, y):
            return False
        if _ex(a, x, y):
            box = (x-23, y-26, x+23, y+14)
            if np.abs(np.asarray(a.crop(box), dtype=np.int16) - np.asarray(b.crop(box))).mean() > 4:
                return False
    return True


def _detail(im, key, read):
    names = ('元素一英雄' + _NAMES[key], '元素英雄' + _NAMES[key])
    if (any(_text(read, im, box) not in names for box in
            ((25, 550, 352, 588), (584, 232, 980, 268)))
            or _text(read, im, (627, 264, 657, 306)) != '7'
            or _text(read, im, (730, 266, 1034, 311)) != 'ATK/2500DEF/2000'
            or not _color(im, (96, 594, 121, 618), _DETAILS[key])):
        return False
    ref = np.asarray(EXTRA_ART[key], dtype=float)
    art = np.asarray(im.crop((127, 142, 358, 370)).resize((8, 8)), dtype=float)
    return (np.abs(art - ref).mean() < 16 and art.std() > 0
            and np.corrcoef(art.ravel(), ref.ravel())[0, 1] > .92)


def review_picker(before: SavedFrame, key: str, read, after: SavedFrame | None = None) -> Review:
    """read(PIL_image, rectangle) returns (one_text_line, confidence) or None."""
    if key not in _NAMES or not _panel(read, before, False):
        return Review('rejected', 'unsupported_or_wrong_panel')
    im = before.image
    matches = [i for i, (x, y) in enumerate(_GRID) if _portrait(im, x, y, key)]
    if len(matches) != 1:
        return Review('rejected', 'missing_or_duplicate_portrait')
    i, = matches
    x, y = _GRID[i]
    cell = (i // 6 + 1, i % 6 + 1)
    for selected, shot in ((False, before), (True, after)):
        if shot is None:
            return Review('candidate', 'no_selected_evidence', cell)
        if selected:
            if (shot.duel != before.duel or shot.turn != before.turn
                    or shot.number != before.number + 1 or not _panel(read, shot, True)):
                return Review('rejected', 'stale_or_wrong_panel')
            if not _same_grid(im, shot.image):
                return Review('rejected', 'changed_grid')
        panel = shot.image
        rails = tuple(_rails(panel, u, v) for u, v in _GRID)
        highlighted = [j for j, rail in enumerate(rails) if rail == 'selected']
        if highlighted != ([i] if selected else []) or (not selected and rails[i] != 'own'):
            return Review('rejected', 'wrong_selection_or_owner')
        if (not _ex(panel, x, y) or not _portrait(panel, x, y, key)
                or _text(read, panel, (x+3, y-55, x+20, y-32)) != '7'
                or not _color(panel, (x+24, y-40, x+30, y-34), _ATTRIBUTE[key])):
            return Review('rejected', 'slot_evidence_missing')
    if not _detail(after.image, key, read):
        return Review('rejected', 'conflicting_or_missing_details')
    return Review('structure_only', 'real_selected_workflow_not_verified', cell)
