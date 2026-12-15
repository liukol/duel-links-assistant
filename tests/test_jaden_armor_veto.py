"""No LP estimate is needed to decline a known targeting risk."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

import orb_duel as ui
import jaden_route_vision as v
import jaden_routes as routes


class ArmorRisk(unittest.TestCase):
    def setUp(self):
        self.frame = Image.new('RGB', (1626,971))
        self.faces = {(714,468,29,28,'8d8b96e6daa3b3b11dbf370458980637'),
                      (813,286,25,24,'dad2d6ec0e5ae93bff80168d0c7e01e3')}
        self.enemy = [(3400,(714,425))]
        for module, fn, answer in ((ui,'phase_visible',True), (ui,'large_card',False),
                                   (v,'_transition',False), (v,'board_exposed',True),
                                   (v,'turn_ok',True), (ui,'opponent_lp',None),
                                   (v,'_same',True)):
            self.enterContext(patch.object(module,fn,return_value=answer))
        self.enterContext(patch.object(v,'_match',side_effect=lambda f,*args: args in self.faces))
        self.enterContext(patch.object(ui,'field_stats',side_effect=self.stats))

    def stats(self, frame, reader, enemy=False):
        self.assertTrue(enemy, 'unknown LP must not enter the Mole / lethal planner')
        return self.enemy

    def test_negative_evidence_only(self):
        book = routes.Routes(default_enabled=True)
        book.approved = True
        self.assertEqual(book.inspect(self.frame,None,2,'fusion',[('fusion',(.5,.9))],{'fusion'}),'fusion')
        self.assertTrue(book.veto)
        self.assertIsNone(book.offer)
        self.assertIsNone(book.sample)
        self.assertEqual(book.extra_order(self.frame,None,2,'fusion',['earth','brave'],[]),['brave','earth'])
        self.assertEqual(book.extra_order(self.frame,None,2,'fusion',['earth'],[]),['earth'])
        with patch.object(v,'_same',return_value=False):
            self.assertIsNone(v.scout(self.frame,None,2))
        for attack, slot in [(2800,(714,425)), (3400,(912,425)), (3000,(714,425))]:
            self.enemy = [(attack,slot)]
            self.assertIsNone(v.scout(self.frame,None,2))

    def test_no_equipment_wrong_monster_and_other_unknown_lp_routes(self):
        for face in tuple(self.faces):
            self.faces.remove(face)
            self.assertIsNone(v.scout(self.frame,None,2))
            self.faces.add(face)
        # The other recognized wall, twin and gates patterns cannot authorize
        # a spell or a lethal projection when LP is unknown.
        with patch.object(v,'_match',side_effect=lambda *args: args[-1]!='8d8b96e6daa3b3b11dbf370458980637'):
            self.assertIsNone(v.scout(self.frame,None,2))


@unittest.skipUnless(os.environ.get('JADEN_ARMOR_ARCHIVE'), 'optional 131444-ff1dd5e frames')
class JoeyReplay(unittest.TestCase):
    def test_before_both_spells_and_actual_extra_menu(self):
        from duel_assist import OCRReader
        reader = OCRReader()

        def read(n):
            reader.begin_frame()
            with Image.open(Path(os.environ['JADEN_ARMOR_ARCHIVE']) / f'{n:03d}.png') as im:
                return im.convert('RGB')

        game = ui.OrbSession(None, {'deck': {'manual_profile': None}},
                             SimpleNamespace(stop_requested=False, on_task=lambda *_: None), 0)
        game.stage = 'match'
        bot = game.turns = ui.Jaden(None, production_routes=True)
        self.assertTrue(bot.observe_deck(read(1)))
        bot.begin(2)
        bot.summoned = bot.position_checked = True
        for n,label in enumerate(('选择手牌 · poly','收起卡片','选择手牌 · fusion','发动新宇结合',
                                  '选择高亮空位','跳过决斗对白','跳过卡片展示','选择融合怪兽 · brave'),10):
            frame = read(n)
            if n in (10,12):
                self.assertIsNone(ui.opponent_lp(frame,reader))
                self.assertEqual(v.scout(frame,reader,2),v.Scene('armor',None,(),(),False))
            self.assertEqual(game.step(frame,reader)[1],label)
            self.assertTrue(bot.routes.veto)
        # The archive selected Earth. Never confirm that portrait as Brave.
        self.assertIsNone(game.step(read(18),reader))
