"""Read-only evidence for optional effects, delayed resets and live ATK.

No keyboard, taps or effect permissions. There are real examples of Grand's
button, Cyclone/Break targets and an opposing Magma returning; the archived
five do NOT include an own Glow/Storm/Chaos effect sequence. A menu, a choice,
a chain activation and a resolved effect are different pieces of evidence.
"""
from dataclasses import dataclass
from hashlib import sha256

import numpy as np
from PIL import Image

import orb_duel as ui
import jaden_secondary_picker as pick
from jaden_secondary_fusion_scores import CHAOS_BRANCHES, Sweep


@dataclass(frozen=True)
class Observation:
    status: str
    reason: str = ''
    power: int | None = None
    automatic = False


@dataclass(frozen=True)
class Target:
    """Explicit outside evidence of a face-up opponent card, not lane inference."""
    name: str
    kind: str
    enemy: bool = False
    face_up: bool = False
    targetable: bool = False
    destructible: bool = False


@dataclass(frozen=True)
class Highlight:
    target: Target
    turn: int
    cell: tuple[int, int]
    proof: bytes
    automatic = False


def _blocked(why):
    return Observation('unverified', why)


def _valid(frame, reader, turn, *phases):
    return (type(turn) is int and turn >= 1 and reader is not None
            and isinstance(frame, Image.Image) and frame.size == (1626, 971)
            and frame.mode == 'RGB'
            and pick._line(frame, reader, (973, 61, 1050, 103)) == f'回合{turn}'
            and pick._line(frame, reader, (921, 101, 1067, 127)) in phases)


def menu(frame, reader, key, turn):
    """Narrow *post-summon* optional effect UI, not permission to activate it."""
    if key not in ('glow', 'storm', 'chaos'):
        return _blocked('no_optional_main_effect')
    if not _valid(frame, reader, turn, '你行动步骤') or ui.large_card(frame):
        return _blocked('wrong_phase_or_frame')
    reason = pick._detail(frame, reader, key)
    if reason:
        return _blocked(reason)
    if (pick._line(frame, reader, (750, 730, 872, 770)) != '发动效果'
            or ui.legal_enemy_slots(frame)
            or pick._line(frame, reader, (777, 882, 851, 922)) == '确认'):
        return _blocked('not_activation_menu')
    # Three consecutive sections of the same summon line; require own role.
    who = pick._line(frame, reader, (1243, 810, 1498, 839))
    body = pick._line(frame, reader, (1329, 810, 1607, 838))
    end = (pick._line(frame, reader, (1328, 827, 1496, 854))
           or pick._line(frame, reader, (1328, 829, 1454, 855)))
    if (who not in ('你以面朝上攻击状态状态特', '你以面朝上攻击状态特殊')
            or body.replace('元素—', '元素一') not in ('以面朝上攻击状态状态特殊召唤[元素一', '以面朝上攻击状态特殊召唤[元素一')
            or end not in ('英雄' + pick._NAMES[key], '英雄' + pick._NAMES[key] + ']')):
        return _blocked('no_own_summon_receipt')
    return Observation('menu_only')


def _trigger(frame, reader, key, box):
    label = pick._line(frame, reader, box)
    return any(label == f'[{name}]的效果发动' for name in pick.names(key))


def end_event(frame, reader, key, turn, *, enemy=False):
    """Observe the chain, not resolution. Never infer the board was cleared."""
    if key not in ('magma', 'storm', 'chaos') or not _valid(
            frame, reader, turn, '对手结束步骤' if enemy else '你结束步骤'):
        return _blocked('wrong_end_window')
    if not _trigger(frame, reader, key, (1243, 810, 1498, 839)):
        return _blocked('missing_trigger')
    returned = pick._line(frame, reader, (1326, 710, 1607, 737))
    if (any(returned == f'将[{name}]移回额外卡组' for name in pick.names(key))
            and _trigger(frame, reader, key, (1243, 609, 1498, 636))):
        return Observation('returned_followup_pending')
    return Observation('activation_only')


def end_result(key, *, returned_by_own_effect, followup_resolved):
    """For use only after actual return AND the corresponding resolution."""
    if returned_by_own_effect is not True or followup_resolved is not True:
        return None
    return {'magma': 'return_all_to_hand', 'storm': 'shuffle_all_into_deck',
            'chaos': 'set_faceup_monsters'}.get(key)


def chaos_result(heads, *, resolved):
    if resolved is not True or type(heads) is not int or not 0 <= heads <= 3:
        return None
    return CHAOS_BRANCHES[heads].result


def storm_removed(before: Sweep, after: Sweep, *, resolved, other_changes=False):
    """Both sides' *actual* changes; no credit for intervening chains or sets."""
    if (resolved is not True or other_changes is not False
            or not isinstance(before, Sweep) or not isinstance(after, Sweep)
            or any(type(i) is not int or i < 0 for i in
                   (before.own, before.enemy, after.own, after.enemy))
            or after.own > before.own or after.enemy > before.enemy):
        return None
    return Sweep(before.own - after.own, before.enemy - after.enemy)


def verify_power(frame, reader, key, turn, at, *, field_cards, spell_traps, enemy=False):
    """Recheck an already identified field slot, not an identity classifier.

    Counts are current, after costs, completed sets and responses. Require a
    labelled ATK read PLUS separate digit and DEF crops; never return the model
    if the physical number is missing. Enemy observations are not attack rights.
    """
    if key not in ('magma', 'flare'):
        return _blocked('not_dynamic')
    if (type(field_cards) is not int or type(spell_traps) is not int
            or not 0 <= spell_traps < field_cards):
        return _blocked('unknown_counts')
    prefix = '对手' if enemy else '你'
    if not _valid(frame, reader, turn, *(prefix + s for s in ('行动步骤', '战斗步骤', '结束步骤'))):
        return _blocked('wrong_phase_or_frame')
    rows = (329, 425) if enemy else (607, 508)
    if at not in [(x, y) for y in rows for x in (714, 813, 912) if x != 813 or y == rows[0]]:
        return _blocked('wrong_lane')
    x, y = at
    _, base, defense, _, _ = pick._SPEC[key]
    expected = base + 400 * (field_cards if key == 'magma' else spell_traps)
    if (dict((p, n) for n, p in ui.field_stats(frame, reader, enemy)).get(at) != expected
            or pick._line(frame, reader, (x-16, y-13, x+53, y+8)) != str(expected)
            or pick._line(frame, reader, (x-16, y+7, x+51, y+28)) != str(defense)):
        return _blocked('stat_mismatch_or_transition')
    return Observation('power_only', power=expected)


# Actual thumbnails from 194655/03-170, 172350/02-078 and 174804/01-073.
# Break is a type/portrait negative control: its archival card is OUR SET.
# It is not an indication of a useful face-up trap target on a real board.
_FACES = {
    '黑魔导': ('monster', 'e3f7657ffa812409f0d48c8e8ab4f4cd',
            '234333255044355444444177566677666455456544444333'),
    '黑之魔导阵': ('spell', '7efd3eff24c0413f2b9cf8797179f19e',
              '878877998878a99dddede998a99eeeeeeaa999a988988a9a'),
    '雷破': ('trap', '674ffe56f0d8090463c89cdcaccd2496',
           '733924832723853953e73b53a65972764655854852553356'),
    '元素一英雄勇猛新宇侠': ('monster', '618ea44c37d2418466a6a44d1bcb6d94',
                    '89caac89bbbc9ac98a99aa9b89b9ab99b99c99c88988a78a'),
}
_FACES['黑魔导阵'] = _FACES['黑之魔导阵']


def _admissible(t):
    return (isinstance(t, Target) and t.name in _FACES and t.kind == _FACES[t.name][0]
            and all(b is True for b in (t.enemy, t.face_up, t.targetable, t.destructible)))


def glow_result(target, *, same_target_destroyed):
    """A highlighted Spell, a redirected hit or a failed destruction isn't direct."""
    if not _admissible(target) or same_target_destroyed is not True:
        return None
    return {'monster': 'cannot_attack', 'spell': 'direct_allowed',
            'trap': 'defense'}[target.kind]


def _face(art, t):
    bits, colours = pick._stamp(art)
    _, mask, rgb = _FACES[t.name]
    return ((bits ^ int(mask, 16)).bit_count() <= 16
            and np.abs(colours - [int(c, 16) for c in rgb]).mean() <= .5)


def _enemy_field(frame, x, y):
    # Red field badge is distinct from the blue source badge on own cards.
    tile = np.asarray(frame.crop((x-39, y+34, x-21, y+52)), dtype=np.int16)
    r, _, b = tile.transpose(2, 0, 1)
    gold = (r > 75) & (r > b+35)
    code = 'ebefebef2a2e2a2e2e2eefefefef0808ffffffffd7ebf7ebf66b562a542a542a'
    mask = np.unpackbits(np.frombuffer(bytes.fromhex(code), np.uint8)).reshape(16, 16)
    return (np.abs(tile.mean((0, 1)) - (129, 62, 36)).max() <= 8
            and min(np.count_nonzero(gold[i:i+16, j:j+16] != mask)
                    for i in range(3) for j in range(3)) <= 32)


def _glow(frame, reader, turn, target, old=None):
    if not _admissible(target):
        return (), 'unknown_or_protected_target'
    if (not _valid(frame, reader, turn, '你行动步骤')
            or not _trigger(frame, reader, 'glow', (1243, 810, 1498, 839))
            or pick._line(frame, reader, (482, 538, 642, 570)) != '选择卡并将其破坏。'
            or (pick._line(frame, reader, (777, 882, 851, 922))
                or pick._line(frame, reader, (767, 881, 857, 924))) != '确认'):
        return (), 'wrong_effect_window'
    active = old is not None
    btn = np.asarray(frame.crop((692, 883, 931, 919)), dtype=np.int16)
    if active:
        if (btn[:, :, 2] - btn[:, :, 0] > 39).mean() <= .75:
            return (), 'confirm_disabled'
    elif (pick.previous(frame, reader) != 'glow'
          or ((np.ptp(btn, axis=2) < 12) & (btn[:, :, 1] > 25) & (btn[:, :, 1] < 135)).mean() <= .8):
        return (), 'not_glow_idle'
    legal = ui.legal_enemy_slots(frame)
    # No set cards, own cards, horizontal cards or unrecognised profiles.
    # A genuine Glow picker should contain only face-up enemy cards.
    grid = []
    hits = []
    for x, y in pick._GRID:
        rail = pick._rails(frame, x, y)
        cell = (x, 639 if y == 638 else 757)
        if not rail and cell not in legal:
            continue
        if rail != 'enemy' or cell not in legal or not _enemy_field(frame, x, y):
            return (), 'not_enemy_field'
        face = frame.crop((x-25, y-27, x+27, y+25))
        if not any(_face(face, Target(name, data[0])) for name, data in _FACES.items()):
            return (), 'unknown_or_set_face'
        if _face(face, target):
            if target.kind == 'monster' and pick._line(
                    frame, reader, (x+3, y-55, x+20, y-32)) != '7':
                return (), 'target_level'
            hits.append(cell)
        grid.append((cell, sha256(face.tobytes()).digest()))
    if len(hits) != 1:
        return (), 'missing_or_duplicate_target'
    marked = [s for s in legal if ui._selected_enemy(frame, *s)]
    if marked != (hits if active else []):
        return (), 'wrong_highlight'
    matched = Highlight(target, turn, hits[0], sha256(repr(grid).encode()).digest())
    if active:
        if matched != old:
            return (), 'changed_entity'
        short = len(target.name) < 7
        left = (25, 550, 204, 589) if short else pick._LEFT
        middle = (584, 232, 772, 268) if short else pick._MIDDLE
        if (pick._line(frame, reader, left) != target.name
                or pick._line(frame, reader, middle) != target.name
                or not _face(frame.crop((137, 149, 352, 363)), target)):
            return (), 'wrong_detail'
        if target.kind == 'monster':
            if pick._line(frame, reader, (627, 264, 657, 306)) != '7':
                return (), 'wrong_card_type'
        else:
            kind = '魔法' if target.kind == 'spell' else '陷阱'
            if (pick._line(frame, reader, (613, 270, 705, 307)) != kind
                    or pick._line(frame, reader, (57, 589, 125, 630)) != kind):
                return (), 'wrong_card_type'
    return (matched,), ''


def glow_options(frame, reader, turn, target):
    return _glow(frame, reader, turn, target)[0]


def glow_confirmed(frame, reader, turn, slot):
    return isinstance(slot, Highlight) and not _glow(frame, reader, turn, slot.target, slot)[1]


def glow_diagnose(frame, reader, turn, target, slot=None):
    return _glow(frame, reader, turn, target, slot)[1]
