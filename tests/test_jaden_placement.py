"""Regression for an occupied centre and two sloping placement rails."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

import orb_duel as orb


def tilted(x=709,y=566):
    frame=Image.new('RGB',(1626,971),(165,176,186))
    draw=ImageDraw.Draw(frame)
    # Outer and inner edges both move several pixels from top to bottom.
    draw.polygon([(x-38,y-55),(x+42,y-55),(x+38,y+55),(x-42,y+55)],fill=(255,249,168))
    draw.polygon([(x-24,y-43),(x+28,y-43),(x+24,y+43),(x-28,y+43)],fill=(165,176,186))
    return frame


class PerspectivePlacement(unittest.TestCase):
    def test_tilted_rails_on_side_slots(self):
        with patch.object(orb,'line',return_value='选择“勇猛新宇侠”的状态。'):
            for x,y in ((709,566),(917,566),(709,466),(917,680)):
                with self.subTest(x=x,y=y):
                    self.assertEqual(orb.placement(tilted(x,y),None),(orb.px(x,y),'选择高亮空位'))

    def test_incomplete_or_filled_slot_and_wrong_prompt_rejected(self):
        with patch.object(orb,'line',return_value='选择“勇猛新宇侠”的状态。'):
            for rect in ((659,525,690,607),(730,525,760,607),(659,503,760,526),(659,607,760,630)):
                f=tilted()
                f.paste((165,176,186),rect)
                with self.subTest(missing=rect):
                    self.assertFalse(orb.placement(f,None))
            f=tilted()
            f.paste((255,249,168),(690,526,728,606))
            self.assertFalse(orb.placement(f,None))
        for msg in ('','选择攻击对象','确认战斗状态','选择战斗状态','请确认选择勇猛新宇侠的状态'):
            with patch.object(orb,'line',return_value=msg):
                self.assertFalse(orb.placement(tilted(),None))

    def test_straight_choice_stays_first_and_non_slot_rejected(self):
        with patch.object(orb,'line',return_value='选择“勇猛新宇侠”的状态。'):
            self.assertFalse(orb.placement(tilted(813,466),None))
            frame=tilted(709,566)
            for x in (877,955):
                frame.paste((255,225,80),(x,526,x+2,606))
            self.assertEqual(orb.placement(frame,None)[0],orb.px(917,566))
            self.assertFalse(orb.placement(tilted().crop((0,0,1200,900)),None))

    @unittest.skipUnless(os.environ.get('JADEN_PLACEMENT_ARCHIVE'),'saved placement duel')
    def test_real_after_attack_position_and_before_summon(self):
        from duel_assist import OCRReader
        root=Path(os.environ['JADEN_PLACEMENT_ARCHIVE'])
        reader=OCRReader()

        def read(stem):
            reader.begin_frame()
            with Image.open(root/(stem+'.png')) as frame:
                return frame.convert('RGB')

        for name,point in (('006',(813,566)),('010',(813,680))):
            self.assertEqual(orb.placement(read(name),reader)[0],orb.px(*point))
        session=orb.OrbSession(None,{'deck':{'manual_profile':None}},
                               SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        session.stage='match'
        j=session.turns=orb.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(read('001')))
        j.begin(1)
        j.summoned=True
        j.fusion_source='fusion'
        j.fusion_turn=1
        j.fusion_type='brave'
        j.materials=['neos','gardna']
        self.assertEqual(session.step(read('020'),reader)[1],'确认攻击表示')
        self.assertEqual(session.step(read('stall-1'),reader),(orb.px(709,566),'选择高亮空位'))
        for name in ('020','021','stall-2'):
            self.assertFalse(orb.placement(read(name),reader))
