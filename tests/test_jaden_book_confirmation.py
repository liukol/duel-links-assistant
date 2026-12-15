"""Opponent attack chain receipts. No input: only compare returned actions."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

import orb_duel as ui


def session():
    game = ui.OrbSession(None, {'deck': {'manual_profile': None}},
                         SimpleNamespace(stop_requested=False, on_task=lambda *_: None), 0)
    game.stage = 'match'
    bot = game.turns = ui.Jaden(None, production_routes=True)
    bot.begin(1)
    bot.observed_turn = 2
    bot.set_turn['book'] = 1
    return game


def mark(frame, x, color):
    for edge in (x-37, x+37):
        frame.paste(color, (edge-1, 610, edge+2, 668))


class BookChain(unittest.TestCase):
    def setUp(self):
        # Synthetic lower picker, including real rails, borders and footer.
        self.frame = Image.new('RGB', (1626, 971), (129, 82, 30))
        self.frame.paste((5, 108, 225), (500, 527, 1140, 529))
        self.frame.paste((10, 88, 109), (500, 574, 1140, 579))
        self.frame.paste((8, 100, 220), (681, 876, 944, 926))
        mark(self.frame, 652, (54, 89, 151))
        self.words = {(973, 61, 1050, 103): '回合2', (921, 101, 1067, 127): '对手战斗步骤',
                      (745, 882, 883, 927): '发动效果', (482, 554, 881, 582): '要发动卡的效果吗?',
                      (483, 531, 690, 553): '对手宣告了战斗。', (584, 232, 980, 268): '之书聘',
                      (25, 550, 152, 588): '月之书', (584, 232, 728, 268): '月之书'}
        self.enterContext(patch.object(ui, 'line', side_effect=lambda f,r,rect,*a: self.words.get(rect, '')))
        self.enterContext(patch.object(ui, 'phase_visible', return_value=True))
        self.zone = self.enterContext(patch.object(ui, '_material_zone', return_value='field'))
        self.j = session().turns
        self.j.chain_context = 'dangerous_attack'
        self.j.chain_target = (714, 425)
        self.j.chain_choice = ('book', '月之书')
        before = self.frame.copy()
        mark(before, 652, (9, 51, 185))
        self.assertTrue(self.j._remember_panel(before, ui.px(652,639), 'chain', '选择月之书', True, 'book'))

    def test_both_exact_names_and_same_unique_selection_required(self):
        for box, value in [((25,550,152,588),'气旋'), ((584,232,728,268),'雷破'),
                           ((921,101,1067,127),'你战斗步骤'), ((973,61,1050,103),'回合4'),
                           ((745,882,883,927),'确认'), ((482,554,881,582),'')]:
            with self.subTest(box=box), patch.dict(self.words, {box:value}):
                self.assertFalse(self.j.modal(self.frame,None))
        for x, color in [(652, (9,51,185)), (652, (186,47,3)), (545, (54,89,151))]:
            bad = self.frame.copy()
            mark(bad,x,color)
            self.assertFalse(self.j.modal(bad,None))
        for box in ((681,876,944,926),(630,617,670,645)):
            bad = self.frame.copy()
            bad.paste((60,60,60),box)
            self.assertFalse(self.j.modal(bad,None))
        self.zone.return_value = 'grave'
        self.assertFalse(self.j.modal(self.frame,None))
        self.zone.return_value = 'field'
        self.assertEqual(self.j.modal(self.frame,None),(ui.px(811,901),'发动月之书'))
        self.assertIsNone(self.j.panel_pick)
        self.assertEqual(self.j.effect,'book')
        self.assertFalse(self.j.modal(self.frame,None))

    def test_lethal_priority_uses_the_same_exact_book_confirmation(self):
        self.j.chain_context='lethal_attack'
        self.assertEqual(self.j.modal(self.frame,None),(ui.px(811,901),'发动月之书'))
        self.assertEqual(self.j.disruption_context,'lethal_attack')
        self.assertEqual(self.j.chain_target,(714,425))

    def test_wrong_wide_name_does_not_inherit_the_fallback(self):
        self.words[584,232,980,268] = '气旋'
        self.j.action_time = 0
        self.assertEqual(self.j.modal(self.frame,None)[1], '放弃未确认的连锁')
        self.assertIsNone(self.j.effect)

    def test_no_fallback_after_lost_battle_context(self):
        self.j.chain_target = None
        self.j.action_time = 0
        self.assertEqual(self.j.modal(self.frame,None)[1], '放弃未确认的连锁')
        self.assertIsNone(self.j.effect)


@unittest.skipUnless(os.environ.get('JADEN_BOOK_CHAIN_ARCHIVE'), 'optional saved Shark attack frames')
class ArchivedBookChain(unittest.TestCase):
    def test_both_shark_attacks_reach_activation_without_blind_reclick(self):
        from duel_assist import OCRReader
        reader = OCRReader()
        root = Path(os.environ['JADEN_BOOK_CHAIN_ARCHIVE'])

        def read(n):
            reader.begin_frame()
            with Image.open(root / f'{n:03}.png') as source:
                return source.convert('RGB')

        for first in (35, 37):
            # Independent counterfactuals, not two Book activations in one duel.
            game = session()
            bot = game.turns
            self.assertEqual(game.step(read(first), reader)[1], '选择月之书')
            self.assertEqual(bot.chain_target, (714,425))
            bot.action_time = 0
            self.assertFalse(game.step(read(first), reader))  # still gray
            ready = read(first+1)
            self.assertTrue(ui._picker_identity(ready,reader,'book'))
            self.assertTrue(ui._picker_ready(ready))
            self.assertTrue(bot._same_panel_pick(ready, reader, 'chain'))
            self.assertEqual(game.step(ready,reader),(ui.px(811,901),'发动月之书'))
            self.assertEqual((bot.effect,bot.chain_target), ('book',(714,425)))
            self.assertIsNone(bot.chain_choice)
            self.assertIsNone(bot.panel_pick)
            self.assertFalse(game.step(read(first+1),reader))
