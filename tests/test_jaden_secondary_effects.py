"""Only Magma's enemy ATK/return, Grand/Cyclone/Break are real footage.
The optional action and three Glow class examples are hypothetical composites.
"""
from dataclasses import replace
import os
from pathlib import Path
import unittest

import jaden_secondary_effects as fx
import jaden_secondary_picker as p
from tests.test_jaden_secondary_picker import OCR, get, label


class Resolution(unittest.TestCase):
    def test_costs_and_return_conditions(self):
        before = fx.Sweep(2, 1)
        self.assertEqual(fx.storm_removed(before, fx.Sweep(0, 0), resolved=True), before)
        self.assertEqual(fx.storm_removed(before, fx.Sweep(1, 0), resolved=True), fx.Sweep(1, 1))
        self.assertIsNone(fx.storm_removed(before, fx.Sweep(0, 0), resolved=False))
        self.assertIsNone(fx.storm_removed(before, fx.Sweep(0, 0), resolved=True, other_changes=True))
        for k in ('magma', 'storm', 'chaos'):
            self.assertIsNone(fx.end_result(k, returned_by_own_effect=False, followup_resolved=True))
            self.assertIsNone(fx.end_result(k, returned_by_own_effect=True, followup_resolved=False))
        self.assertEqual(fx.end_result('storm', returned_by_own_effect=True, followup_resolved=True),
                         'shuffle_all_into_deck')

    def test_chaos_does_not_credit_an_unknown_toss(self):
        for n in (None, True, 4, -1, 3.0):
            self.assertIsNone(fx.chaos_result(n, resolved=True))
        self.assertIsNone(fx.chaos_result(3, resolved=False))
        self.assertEqual([fx.chaos_result(n, resolved=True) for n in range(4)], [
            'no_change', 'return_own_monsters', 'negate_enemy_faceup_monsters_this_turn',
            'destroy_enemy_monsters'])

    def test_glow_requires_the_same_card_actually_destroyed(self):
        for name, kind, outcome in (('黑魔导', 'monster', 'cannot_attack'),
                                    ('黑之魔导阵', 'spell', 'direct_allowed'),
                                    ('雷破', 'trap', 'defense')):
            t = fx.Target(name, kind, True, True, True, True)
            self.assertEqual(fx.glow_result(t, same_target_destroyed=True), outcome)
            self.assertIsNone(fx.glow_result(t, same_target_destroyed=False))
            for x in (replace(t, enemy=False), replace(t, face_up=False),
                      replace(t, targetable=False), replace(t, destructible=False),
                      replace(t, kind='unknown')):
                self.assertIsNone(fx.glow_result(x, same_target_destroyed=True))

    def test_no_generic_activation(self):
        for key in ('flare', 'magma', 'brave', 'storm', 'chaos', 'glow'):
            self.assertEqual(fx.menu(None, None, key, 2).status, 'unverified')
        self.assertIsNone(fx.verify_power(None, None, 'flare', 2, (714, 607),
                                          field_cards=None, spell_traps=4).power)


def mockmenu(key):
    f = get('174804-fd33a84/01-066')
    pane = get('174804-fd33a84/01-005')
    x, y = p._GRID[{'glow': 6, 'storm': 2, 'chaos': 1}[key]]
    f.paste(pane.crop((x-25, y-27, x+27, y+25)).resize((215, 214)), (137, 149))
    lv, atk, df, attr, _ = p._SPEC[key]
    f.paste(p._BIG.get(attr, (58, 144, 101)), (96, 594, 121, 618))
    for box in (p._LEFT, p._MIDDLE):
        label(f, box, p.names(key)[0])
    label(f, (627, 264, 657, 306), str(lv))
    label(f, (58, 587, 91, 625), str(lv))
    label(f, (730, 266, 1034, 311), f'ATK/{atk}    DEF/{df}')
    f.paste((14, 48, 78), (1327, 832, 1604, 863))
    label(f, (1328, 831, 1496, 854), '英雄'+p._NAMES[key], 15)
    return f


def mockglow(kind, active):
    f = get('174804-fd33a84/01-067')
    spell = kind == 'spell'
    monster = kind == 'monster'
    trap = kind == 'trap'
    key = {'spell':'黑之魔导阵', 'monster':'黑魔导', 'trap':'雷破'}[kind]
    t = fx.Target(key, kind, True, True, True, True)
    label(f, (1243, 810, 1498, 839), '[元素一英雄光辉新宇侠]的效果发动', 14)
    label(f, p._LEFT, '元素一英雄光辉新宇侠')
    label(f, (482, 538, 642, 570), '选择卡并将其破坏。', 16)
    f.paste((32, 34, 40), (480, 579, 1142, 823))
    grid = get('194655-de24672/03-170')
    x = 973 if spell else 759
    f.paste(grid.crop((x-46, 582, x+47, 696)), (499, 582))
    if trap:
        f.paste(get('174804-fd33a84/01-073').crop((520, 611, 572, 663)), (520, 611))
    if active:
        chosen = get('194655-de24672/03-171')
        rect = (675, 865, 945, 934)
        f.paste(chosen.crop(rect), rect)
        for dx in (-37, 37):
            f.paste(chosen.crop((759+dx-2, 612, 759+dx+3, 667)), (545+dx-2, 612))
        label(f, (25, 550, 204, 589), key)
        label(f, (584, 232, 772, 268), key)
        f.paste(f.crop((520, 611, 572, 663)).resize((215, 214)), (137, 149))
        if monster:
            label(f, (627, 264, 657, 306), '7')
        else:
            for box in ((613, 270, 705, 307), (57, 589, 125, 630)):
                label(f, box, '魔法' if spell else '陷阱')
    return f, t


@unittest.skipUnless(os.environ.get('JADEN_PICKER_ARCHIVE'), 'local archival screens')
class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = OCR()

    def test_real_magma_pending_then_return_and_live_power(self):
        first, second = (get('201818-5dc9356/01-0' + str(i)) for i in (51, 52))
        self.assertEqual(fx.end_event(first, self.r, 'magma', 4, enemy=True).status,
                         'activation_only')
        self.assertEqual(fx.end_event(second, self.r, 'magma', 4, enemy=True).status,
                         'returned_followup_pending')
        self.assertEqual(fx.end_event(first, self.r, 'magma', 4).status, 'unverified')

        def power(f, n):
            return fx.verify_power(f, self.r, 'magma', 4, (714, 425),
                                   field_cards=n, spell_traps=2, enemy=True).power

        self.assertEqual(power(first, 5), 5000)
        self.assertIsNone(power(first, 6))
        self.assertIsNone(power(second, 5))

    def test_archived_other_effects_must_not_be_credited(self):
        target = fx.Target('黑魔导', 'monster', True, True, True, True)
        for stem in ('174804-fd33a84/01-066', '174804-fd33a84/01-067',
                     '174804-fd33a84/01-073', '194655-de24672/03-171'):
            f = get(stem)
            self.assertFalse(fx.glow_options(f, self.r, 6, target))
            self.assertEqual(fx.menu(f, self.r, 'glow', 6).status, 'unverified')

    @unittest.skipUnless(Path(r'C:\Windows\Fonts\msyhbd.ttc').exists(), 'local font')
    def test_composite_menus_and_single_target_contract(self):
        for key in ('storm', 'chaos', 'glow'):
            f = mockmenu(key)
            self.assertEqual(fx.menu(f, self.r, key, 6).status, 'menu_only')
            self.assertFalse(fx.menu(f, self.r, key, 6).automatic)
            self.assertEqual(fx.menu(f, self.r, key, 4).status, 'unverified')
        for kind in ('monster', 'spell', 'trap'):
            f, t = mockglow(kind, False)
            g, _ = mockglow(kind, True)
            slot, = fx.glow_options(f, self.r, 6, t)
            self.assertTrue(fx.glow_confirmed(g, self.r, 6, slot))
            self.assertFalse(fx.glow_options(g, self.r, 6, t))
            self.assertFalse(fx.glow_options(f, self.r, 6, replace(t, targetable=False)))
            self.assertFalse(fx.glow_confirmed(g, self.r, 6, replace(slot, turn=5)))
            g.putpixel((545, 640), (0, 0, 0))
            self.assertFalse(fx.glow_confirmed(g, self.r, 6, slot))
