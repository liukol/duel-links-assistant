"""Saved boundaries from the Kaiba 0-ATK target picker (all read only)."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from PIL import Image
import orb_duel as ui
from jaden_battle_evidence import _isolated_zero_atk


ZERO=(ui.px(652,639),'选择已核实攻击目标 · 0 ATK')


class ZeroInk(unittest.TestCase):
    def test_blank_never_needs_ocr_or_counts_as_zero(self):
        self.assertFalse(_isolated_zero_atk(Image.new('RGB',(1626,971)),None,(813,329)))


@unittest.skipUnless(os.environ.get('JADEN_KAIBA_ZERO_ARCHIVE'),'saved Kaiba T3 target picker')
class KaibaZeroArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.root=Path(os.environ['JADEN_KAIBA_ZERO_ARCHIVE'])
        cls.reader=OCRReader()

    def frame(self,name):
        self.reader.begin_frame()
        with Image.open(self.root/(name+'.png')) as source:return source.convert('RGB')

    def attack(self):
        game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                           SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        bot=game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(bot.observe_deck(self.frame('001')))
        bot.begin(3)
        bot.fusion_turn=1
        self.assertEqual(game.step(self.frame('031'),self.reader)[1],'选择己方怪兽 · ATK 3200')
        self.assertEqual(game.step(self.frame('032'),self.reader)[1],'发动攻击')
        return game

    def test_selects_and_confirms_the_original_slot_on_both_real_waits(self):
        for wait in ('wait-4','wait-4-after-032'):
            with self.subTest(wait=wait):
                game=self.attack()
                frame=self.frame(wait)
                self.assertEqual(list(ui.field_stats(frame,self.reader,True)),[])
                self.assertEqual(ui.legal_enemy_slots(frame),[(545,639),(652,639)])
                self.assertEqual(game.step(frame,self.reader),ZERO)
                self.assertEqual(game.turns.panel_pick[:5],('attack',3,(652,639),'enemy',None))
                self.assertIsNone(game.step(self.frame(wait),self.reader))
                ready=self.frame('033')
                self.assertTrue(game.turns._same_panel_pick(ready,self.reader,'attack'))
                double=ready.copy()
                for x in (545-53,545+53):
                    double.paste((203,65,0),(x-2,611,x+3,666))
                self.assertIsNone(game.step(double,self.reader))
                self.assertEqual(game.step(self.frame('033'),self.reader),(ui.px(811,901),'确认选择'))
                self.assertIsNone(game.turns.panel_pick)

    def test_zero_without_glyph_art_or_current_attacker_is_not_selected(self):
        game=self.attack()
        original=self.frame('wait-4')
        for box in ((843,319,862,338),(767,319,800,340),(628,612,677,669),(870,411,898,437)):
            with self.subTest(box=box):
                broken=original.copy()
                broken.paste('black',box)
                self.reader.begin_frame()
                self.assertNotEqual(game.step(broken,self.reader),ZERO)
                self.assertIsNone(game.turns.panel_pick)
        previous_digit=original.copy()
        previous_digit.paste(original.crop((845,320,862,339)),(826,320))
        self.reader.begin_frame()
        self.assertFalse(_isolated_zero_atk(previous_digit,self.reader,(813,329)))
        game.turns.attacked.clear()
        self.assertIsNone(game.step(self.frame('wait-4'),self.reader))
