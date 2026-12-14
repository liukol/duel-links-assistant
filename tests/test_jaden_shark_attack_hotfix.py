import os
from pathlib import Path
import unittest
from unittest.mock import patch

from PIL import Image

import orb_duel as ui


class SharedRead(unittest.TestCase):
    def setUp(self):
        self.frame = Image.new('RGB', (1626, 971))
        self.first = (666, 413, 762, 437)
        self.second = (665, 409, 762, 433)

    def read(self, first, second, trust=True):
        def line(frame, reader, box, confidence):
            if box == self.first:
                return first if trust or confidence < .85 else ''
            if box == self.second:
                return second
            return ''
        with patch.object(ui, 'line', side_effect=line):
            return list(ui.field_stats(self.frame, object(), True))

    def test_two_exact_reads_of_shared_attack(self):
        self.assertEqual(self.read('ATK.2800', 'ATK2800'), [(2800, (714, 425))])

    def test_bad_numbers_def_and_confidence_stay_unknown(self):
        for a, b, trust in [('ATK.2800', 'ATK2300', True), ('DEF.2800', 'ATK2800', True),
                            ('2800', 'ATK2800', True), ('ATK.2800', 'ATK2800', False),
                            ('ATK.2800', 'ATK.2800', True)]:
            with self.subTest(first=a, second=b, trust=trust):
                self.assertEqual(self.read(a, b, trust), [])


@unittest.skipUnless(os.environ.get('JADEN_LIVE5_ARCHIVE'), 'optional live screenshots')
class LiveShark(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.r = OCRReader()
        cls.root = Path(os.environ['JADEN_LIVE5_ARCHIVE'])

    def load(self, n):
        self.r.begin_frame()
        with Image.open(self.root / f'01-{n:03d}.png') as im:
            return im.convert('RGB')

    def test_shared_shark_not_an_empty_board(self):
        visible = self.load(35)
        reads = list(ui.field_stats(visible, self.r, True))
        self.assertIn((2800, (714, 425)), reads)
        self.assertIsNone(ui.attack_plan([(1900,(813,607))], reads, 1000)[1])
        self.assertIsNotNone(ui.attack_plan([(3100,(912,508))], reads, 1000)[1])

    def test_real_second_attack_menu_closes_after_failed_battle(self):
        old = self.load(35)
        j = ui.Jaden(None)
        j.begin(6)
        ui._remember_shared_attacks(old, list(ui.field_stats(old, self.r, True)), j.shared_attack_memory)
        j.state = 'attack_menu'
        j.pending_attacker = (813,607)
        j.attack_power = 1900
        fresh = self.load(38)
        self.assertFalse(list(ui.field_stats(fresh, self.r, True)))  # detail occludes ATK
        self.assertEqual(j.step(fresh, self.r, '你战斗步骤', 6), ((.69,.5),'收起怪兽菜单 · 共享区攻击不利'))
        self.assertEqual(j.state, 'battle')
        self.assertNotIn((813,607), j.attacked)
        j.begin(7)
        self.assertFalse(j.shared_attack_memory)

    def test_cache_never_overrides_fresh_attack_or_card_removal(self):
        old = self.load(35)
        memory = {}
        ui._remember_shared_attacks(old, list(ui.field_stats(old, self.r, True)), memory)
        masked = self.load(38)
        self.assertTrue(ui._lost_shared_attack(masked, 1900, (714,425), [], memory))
        self.assertFalse(ui._lost_shared_attack(masked, 1900, (714,425), [(1600,(714,425))], memory))
        self.assertFalse(ui._lost_shared_attack(masked, 3100, (714,425), [], memory))
        self.assertFalse(ui._lost_shared_attack(masked, 1900, (813,329), [], memory))
        synthetic = masked.copy()
        synthetic.paste((60, 60, 60), (693,486,738,511))
        self.assertFalse(ui._lost_shared_attack(synthetic, 1900, None, [], memory))
