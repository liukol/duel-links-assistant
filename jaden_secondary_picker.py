"""Evidence only for the five secondary Neos. No input, capture or state.

Caller owns the duel/turn, prior target and remaining recipe. Re-enumerate
after EACH material is accepted; pass the *original* Slot when confirming.
The historic selections were Brave, Grand and Knight, not these five. Full
five-way confirmation tests use stated composites, not claimed playthroughs.
"""
from dataclasses import dataclass, field
from hashlib import sha256
import re

import numpy as np
from PIL import Image

import orb_duel as ui
from jaden_secondary_fusion_scores import RECIPES
from jaden_secondary_picker_review import _GRID, _ex, _rails


@dataclass(frozen=True)
class Slot:
    key: str
    zone: str
    x: int
    y: int
    turn: int = 0
    proof: bytes = field(default=b'', repr=False)


# DL Chinese captions. 174804/005,007, extra-details/5..8 + 201818/047.
# Storm/Chaos and Hummingbird names are prospective pending their own detail.
# KONAMI 7177/7275/7442/6767/6988, 6768..6773; stats are printed, not live.
_NAMES = {
    'magma': '熔岩新宇侠', 'chaos': '混沌新宇侠', 'storm': '风暴新宇侠',
    'flare': '火焰新宇侠', 'glow': '光辉新宇侠', 'neos': '新宇侠',
    'mole': '大地鼹鼠', 'scarab': '火焰甲虫', 'moss': '光辉青苔',
    'dolphin': '水波海豚', 'panther': '漆黑猎豹', 'hummingbird': '天空蜂鸟',
}
# Level, ATK, DEF, attribute, small orb RGB. A small orb's belt includes the
# underlying card frame. Use different references even for Fire/Fire.
_SPEC = {
    'magma': (9, 3000, 2500, 'fire', (202, 67, 75)),
    'chaos': (9, 3000, 2500, 'dark', (155, 83, 130)),
    'storm': (9, 3000, 2500, 'wind', (106, 149, 115)),
    'flare': (7, 2500, 2000, 'fire', (203, 82, 94)),
    'glow': (7, 2500, 2000, 'light', (153, 120, 102)),
    'neos': (7, 2500, 2000, 'light', (164, 136, 88)),
    'mole': (3, 900, 300, 'earth', (99, 83, 70)),
    'dolphin': (3, 600, 800, 'water', (76, 144, 172)),
    'hummingbird': (3, 800, 600, 'wind', (112, 153, 98)),
    'moss': (3, 300, 900, 'light', (163, 129, 86)),
    'panther': (3, 1000, 500, 'dark', (162, 88, 113)),
    'scarab': (3, 500, 500, 'fire', (210, 78, 66)),
}
_BIG = {'fire': (156, 72, 81), 'light': (108, 105, 92), 'dark': (114, 78, 120),
        'earth': (61, 75, 85), 'water': (50, 129, 173)}
# 128 pairwise contrasts and 48 4-bit colour moments, cropped strictly to
# the interior. These are not slot numbers, and there are no card images.
_STAMPS = {
    'magma': ('7300009e3f61c894a9c4c6863062e6b3', 'eebedbdcafeba98887555777655889888888677668556888'),
    'chaos': ('6d87d020febe4c00a4b29f3b8bce6cc9', '47869a88969a6785677788aa76777757868987999a579257'),
    'storm': ('fdb381d47f698800d890c0460be98b97', '57848958934758958956876a6ab89a79a9bc69b58a68989a'),
    'flare': ('f900c01f031d080089808909080e56f6', 'dbda8a557357cbc857533434869745645644335544546545'),
    'glow': ('31d5ffbe85c23018d9c486a5e1483808', '89b9ab89a78bbcdcdeabbaacbcdbcdbdeabcaac99ba9b77a'),
    'dolphin': ('fbff731ff3ef94c0f0b272e4e4e6c4cf', '44566777944666799a89a67967aabc9accce8ad9bd99adde'),
    'hummingbird': ('e103003ee63cc980948f8e86968cc886', 'effbbbbabedfcdea78a79ddf9cda8abbc8beabd98a89b7be'),
    'mole': ('23c4e8fe8f386006e8ccda928414e6e2', 'a63b83b84d71db3975766a74db3ca6b95db4d81fc3b94c81'),
    'moss': ('3ec0cb3b8c900400d8c88c948696a2b2', 'aa9eedffe999eeebddceeedcfedeffdfeefebbbbccacbbbb'),
    'panther': ('2736fd7799ec2780a69e5c1a0c2212ca', '223112223336223223334334435334334335224334334335'),
    'scarab': ('700ffefff787bfe2a2a3b3f1f0a82b6b', '800831610500810754743610a51667666941962776786a61'),
    'neos': ('ff7dc0e7feb80000696cf4f4c8b868e8', '337669a8c77d55989aaab88b89caacbcd78c56a9ab89b45b'),
}
_SPELL = {'instant': '奇迹接触', 'fusion': '新宇结合'}
_ZONES = {'instant': ('hand', 'grave', 'field'), 'fusion': ('hand', 'deck', 'field')}
_LEFT = (25, 550, 352, 588)
_MIDDLE = (584, 232, 980, 268)


def capable(source, target):
    """Tested picker structure, not proof a particular summon is available.

    The archived Neos Fusion grids never offered Flare/Glow. Their two-card
    structure is readable below, but must not initiate a live route yet.
    """
    return source == 'instant' and target in RECIPES


def names(key):
    suffix = _NAMES[key]
    if key == 'neos' or key in RECIPES:
        return tuple(prefix + suffix for prefix in ('元素一英雄', '元素英雄', '元素-英雄'))
    if key == 'mole':
        return ('新空间人大地鼹鼠', '新空间人大地鼠')
    return tuple('新空间人' + mark + suffix for mark in ('', '・', '·'))


def _stamp(crop):
    tiny = np.asarray(crop.resize((9, 9)).convert('L'))
    directions = np.vstack((tiny[1:, :8] > tiny[:8, :8], tiny[:8, 1:] > tiny[:8, :8]))
    bits = int.from_bytes(np.packbits(directions).tobytes(), 'big')
    rgb = np.asarray(crop.resize((4, 4)), dtype=np.int16).reshape(-1) // 16
    return bits, rgb


def _matches(stamp, key):
    bits, rgb = stamp
    mask, colours = _STAMPS[key]
    return ((bits ^ int(mask, 16)).bit_count() <= 17
            and np.abs(rgb - [int(c, 16) for c in colours]).mean() <= .52)


def _identify(frame, x, y):
    data = _stamp(frame.crop((x-25, y-27, x+27, y+25)))
    keys = [k for k in _STAMPS if _matches(data, k)]
    return keys[0] if len(keys) == 1 else None


def _line(frame, reader, box):
    return ui.line(frame, reader, box, .90)


def previous(frame, reader):
    """Last detail heading, to compare to the caller's *already confirmed* key."""
    if (not isinstance(frame, Image.Image) or frame.size != (1626, 971)
            or frame.mode != 'RGB' or reader is None):
        return None
    title = _line(frame, reader, _LEFT)
    return next((key for key in _NAMES if title in names(key)), None)


def _detail(frame, reader, key, *, printed=True):
    """Both titles, printed art, level, attribute and printed ATK/DEF.

    Do not call this with printed=True for board combat estimates.
    """
    if _line(frame, reader, _LEFT) not in names(key):
        return 'name_mismatch'
    middle = _line(frame, reader, _MIDDLE)
    if not middle or (key == 'mole' and middle == '新空间人大地鼠中'):
        end = 854 if key in RECIPES else 802
        middle = _line(frame, reader, (584, 232, end, 268))
    if middle not in names(key):
        return 'name_mismatch'
    level, atk, defense, attr, _ = _SPEC[key]
    # The translucent centre may bleed the battlefield into a lone 3 or 7.
    # A conflicting confident read on either panel is a veto.
    seen = {_line(frame, reader, rect) for rect in
            ((627, 264, 657, 306), (58, 587, 91, 625))} - {''}
    if seen != {str(level)}:
        return 'detail_level'
    if printed and _line(frame, reader, (730, 266, 1034, 311)) != f'ATK/{atk}DEF/{defense}':
        return 'stats_mismatch'
    if not _matches(_stamp(frame.crop((137, 149, 352, 363))), key):
        return 'detail_portrait'
    colour = np.asarray(frame.crop((96, 594, 121, 618))).mean((0, 1))
    if attr == 'wind':
        # No left wind detail in this archive. Require the independently
        # checked *tile* wind orb AND a green-dominant left icon.
        if not (colour[1] > 92 and colour[1] > max(colour[0], colour[2])+12):
            return 'detail_attribute'
    elif np.abs(colour - _BIG[attr]).max() > 11:
        return 'detail_attribute'
    return ''


def _tile(frame, reader, key, x, y):
    """The art was matched separately. Check this particular tile, not a peer."""
    level = _line(frame, reader, (x+3, y-55, x+20, y-32))
    if not level:
        level = _line(frame, reader, (x+3, y-56, x+20, y-33))
    if level != str(_SPEC[key][0]):
        return 'slot_level'
    colour = np.asarray(frame.crop((x+24, y-40, x+30, y-34))).mean((0, 1))
    if np.abs(colour - _SPEC[key][4]).max() > (18 if key == 'mole' else 14):
        return 'slot_attribute'
    return ''


def _source_log(frame, reader, source):
    latest = _line(frame, reader, (1243, 811, 1360, 837))
    wanted = f'发动[{_SPELL[source]}]'
    if latest == wanted:
        return True
    # Archived Red-Eyes chain 172350/034 displaced the Contact line.
    # Never use an arbitrary earlier cast as a substitute for the latest.
    return (source == 'instant' and not latest.startswith('发动')
            and _line(frame, reader, (1243, 480, 1360, 506)) == wanted
            and _line(frame, reader, (1328, 580, 1517, 606)) == '发动[带锁链的真红眼牙]')


def _panel(frame, reader, source, extra, selected):
    if (not isinstance(frame, Image.Image) or frame.mode != 'RGB' or frame.size != (1626, 971)
            or reader is None):
        return 0, 'invalid_frame'
    if source not in _SPELL:
        return 0, 'unsupported_source'
    turn = re.fullmatch(r'回合([1-9][0-9]?)', _line(frame, reader, (973, 61, 1050, 103)))
    if not turn or _line(frame, reader, (921, 101, 1067, 127)) != '你行动步骤':
        return 0, 'wrong_turn'
    if ui.large_card(frame) or not ui._fusion_prompt(
            frame, reader, 'extra' if extra else source, confirming=selected):
        return 0, 'wrong_prompt'
    if not _source_log(frame, reader, source):
        return 0, 'wrong_source_log'
    if _line(frame, reader, (777, 882, 851, 922)) != '确认':
        return 0, 'wrong_button'
    a = np.asarray(frame.crop((692, 883, 931, 919)), dtype=np.int16)
    if selected:
        if (a[:, :, 2] - a[:, :, 0] > 39).mean() <= .75:
            return 0, 'confirm_disabled'
    elif ((np.ptp(a, axis=2) < 12) & (a[:, :, 1] > 25) & (a[:, :, 1] < 135)).mean() <= .8:
        return 0, 'not_idle'
    return int(turn.group(1)), ''


def _proof(frame, turn, source, target, row, grid):
    # The exact inner artwork pixels of each admitted physical slot are
    # invariant under the border change; include every sibling and its badge.
    digest = sha256(repr((turn, source, target, row, grid)).encode('ascii'))
    for x, y, _ in grid:
        digest.update(frame.crop((x-23, y-26, x+23, y+14)).tobytes())
    return digest.digest()


def _review(frame, reader, source, target, slot):
    selected = slot is not None
    if selected and not isinstance(slot, Slot):
        return (), 'unbound_slot'
    extra = slot.zone == 'extra' if selected else target is None
    if extra and selected:
        if target is not None and target != slot.key:
            return (), 'wrong_target'
        target = None
    if not extra and target not in RECIPES:
        return (), 'wrong_target'
    if source == 'fusion' and not extra and len(RECIPES[target]) != 2:
        return (), 'illegal_recipe'
    turn, issue = _panel(frame, reader, source, extra, selected)
    if issue:
        return (), issue
    if selected and (turn != slot.turn or not slot.proof or (slot.x, slot.y) not in _GRID):
        return (), 'unbound_slot'
    allowed = (tuple(k for k, recipe in RECIPES.items()
                     if source == 'instant' or len(recipe) == 2) if extra else RECIPES[target])
    if not selected:
        prior = _line(frame, reader, _LEFT)
        if extra and prior != _SPELL[source]:
            return (), 'wrong_source_name'
        if not extra and not any(prior in names(key) for key in (target, *allowed)):
            return (), 'wrong_prior_card'
    rails = {point: _rails(frame, *point) for point in _GRID}
    highlighted = [p for p in _GRID if rails[p] == 'selected']
    if highlighted != ([(slot.x, slot.y)] if selected else []):
        return (), 'wrong_highlight'
    grid = []
    found = []
    issue = 'slot_portrait'
    for x, y in _GRID:
        rail = rails[x, y]
        if rail == 'enemy':
            return (), 'wrong_owner'
        if not rail:
            if _identify(frame, x, y):
                return (), 'missing_rail'
            continue
        is_ex = _ex(frame, x, y)
        zone = 'extra' if is_ex else ui._material_zone(frame, x, y)
        if is_ex != extra or (not extra and zone not in _ZONES[source]):
            return (), 'slot_zone'
        grid.append((x, y, zone))
        key = _identify(frame, x, y)
        if key not in allowed:
            if extra and source == 'fusion' and key in RECIPES:
                return (), 'illegal_recipe'
            if not extra:
                return (), 'non_recipe_card'
            continue
        if extra and any(key == k for k, *_ in found):
            return (), 'duplicate_extra'
        issue = _tile(frame, reader, key, x, y)
        if issue:
            return (), issue
        found.append((key, zone, x, y))
    if not found:
        return (), issue
    bound = tuple(Slot(*row, turn, _proof(frame, turn, source, target, row, grid)) for row in found)
    if not selected:
        return bound, ''
    same = next((s for s in bound if (s.x, s.y) == (slot.x, slot.y)), None)
    if not same or same.key != slot.key:
        return (), 'slot_portrait'
    if same.zone != slot.zone:
        return (), 'slot_zone'
    if same.proof != slot.proof:
        return (), 'different_grid'
    issue = _detail(frame, reader, slot.key)
    return ((), issue) if issue else ((same,), '')


def options(frame, reader, source, target=None):
    """No target: visible extra offers. A target: current material entities only."""
    return _review(frame, reader, source, target, None)[0]


def confirmed(frame, reader, source, target, slot):
    """Exact selection identity, not a receipt of an effect or summon."""
    return slot is not None and not diagnose(frame, reader, source, target, slot)


def diagnose(frame, reader, source, target=None, slot=None):
    """Empty iff an offer or exact same-entity selection passes every check."""
    return _review(frame, reader, source, target, slot)[1]
