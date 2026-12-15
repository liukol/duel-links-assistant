"""Bound placement on the crossing. No saved client image is distributed."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import jaden_lane_evidence as lane
import orb_duel as ui


class LandingEvidence(unittest.TestCase):
    def setUp(self):
        # Textured floor with a four-sided glow. A static gold mat, a flat
        # rectangle, a single missing edge or changed occupant is not enough.
        self.f=Image.new('RGB',(1626,971))
        self.box=(765,511,861,624)
        a=np.arange(113,dtype=np.int16)[:,None,None]%65+np.full((113,96,3),90,np.int16)
        self.old=a.copy()
        for x in (17,79):a[9:-9,x-8:x+9]=(241,233,125)
        for y in (9,103):a[y-8:y+9,15:81]=(241,233,125)
        a[18:-18:2,9:26]=(214,211,89)
        a[18:-18:2,71:88]=(226,217,97)
        self.f.paste(Image.fromarray(a.astype(np.uint8)),self.box)

    def test_differential_only(self):
        check=lambda f:lane.lit_vacancy(f,813,521,self.old)
        self.assertTrue(check(self.f))
        self.assertFalse(lane.lit_vacancy(self.f,813,521,lane._slot_tile(self.f,813,521)))
        for box in ((765,529,792,606),(835,529,861,606),(765,511,861,529),
                    (765,606,861,624),(799,540,828,593)):
            f=self.f.copy()
            f.paste('black',box)
            self.assertFalse(check(f))
        self.assertFalse(lane.lit_vacancy(self.f,714,424,self.old))
        self.assertFalse(lane.lit_vacancy(self.f,813,334,self.old))

    def test_only_bound_monster_after_exact_command(self):
        j=ui.Jaden({})
        j.begin(2)
        j.summoned=True
        j.hand_point=ui.px(806,909)
        j.action_time=ui.time.monotonic()
        words={(921,101,1067,127):'你行动步骤',(973,61,1050,103):'回合2',
               (683,732,813,778):'通常召唤'}
        self.enterContext(patch.object(ui,'line',side_effect=lambda f,r,b,*a:words.get(b,'')))
        hand=self.enterContext(patch.object(ui,'card_matches'))
        for key,label in [('alias','元素一英雄次新宇侠'),('mole','新空间人大地鼠')]:
            j.target=('summon',key)
            j.open_zones=(2,j.target,j.hand_point,{813:self.old},{})
            words[(25,550,352,588)]=words[(584,232,858,268)]=label
            words[(650,307,970,337)]=f'选择“{label}”的状态。'
            hand.return_value=[(key,ui.px(807,895))]
            j.landing=None
            with patch.dict(words,{(683,732,813,778):'上级召唤'}):
                j._arm_landing(self.f,None)
                self.assertIsNone(j.landing)
            j._arm_landing(self.f,None)
            self.assertEqual(j._lit_landing(self.f,None)[0],ui.px(813,566))
            for box,value in [((921,101,1067,127),'对手行动步骤'),((973,61,1050,103),'回合3'),
                              ((650,307,970,337),'选择“雷破”的状态。'),((25,550,352,588),'死灵守卫者')]:
                with patch.dict(words,{box:value}):self.assertFalse(j._lit_landing(self.f,None))
            hand.return_value=[(key,j.hand_point)]
            self.assertFalse(j._lit_landing(self.f,None))
            j.landing=(key,label,ui.time.monotonic()-16)
            self.assertFalse(j._lit_landing(self.f,None))
            self.assertIsNone(j.landing)

    def test_raised_contact_requires_both_reads_of_the_same_print(self):
        frame=Image.new('RGB',(1626,971),(111,116,114))
        frame.paste((25,132,116),(758,819,785,837))  # actual header region
        bound=ui.px(771,898)
        one=[('instant',ui.px(771,891))]
        two=[('instant',ui.px(771,895))]
        with patch.object(ui,'card_matches',side_effect=[[],one,two]):
            self.assertTrue(ui._raised_portrait(frame,'instant',bound))
        for sequence in (
            [[],one,[]],
            [[],one,[('instant',ui.px(774,895))]],  # within lane, wrong agreement
            [[],one,[('fusion',ui.px(771,895))]],
            [[('poly',ui.px(771,879))],one,two],  # do not override a risen rival match
        ):
            with patch.object(ui,'card_matches',side_effect=sequence):
                self.assertFalse(ui._raised_portrait(frame,'instant',bound))
        with patch.object(ui,'card_matches',return_value=[]) as matcher:
            self.assertFalse(ui._raised_portrait(frame,'poly',bound))
            matcher.assert_called_once()


@unittest.skipUnless(os.environ.get('JADEN_GARDNA_ARCHIVE'),'saved 140955 crossing')
class CrossingArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.root=Path(os.environ['JADEN_GARDNA_ARCHIVE'])

    def read(self,n):
        self.reader.begin_frame()
        stem=f'{n:03d}' if isinstance(n,int) else n
        with Image.open(self.root/(stem+'.png')) as im:return im.convert('RGB')

    def start(self,turn):
        self.game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                               SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        self.game.stage='match'
        self.j=self.game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(self.j.observe_deck(self.read(1)))
        self.j.begin(turn)
        self.j.position_checked=True

    def step(self,n):
        return self.game.step(self.read(n),self.reader)

    def land(self,n,x,y):
        w=f'wait-{n}'
        self.assertFalse(ui.placement(self.read(w),self.reader))
        self.assertEqual(self.step(w),(ui.px(x,y),'选择高亮空位'))
        self.assertIsNone(self.j.landing)
        self.assertIsNone(self.step(w))

    def test_gardna_then_neos(self):
        self.start(2)
        self.assertEqual(self.step(6)[1],'选择手牌 · gardna')
        self.assertFalse(self.j._lit_landing(self.read('wait-2'),self.reader))
        self.assertEqual(self.step(7)[1],'盖放 · gardna')
        for box in [(715,307,920,339),(25,550,352,588),(921,101,1067,127),(760,810,842,955),
                    (895,537,929,592),(866,529,898,607),(876,510,955,529)]:
            f=self.read('wait-2')
            f.paste('black',box)
            self.assertFalse(self.j._lit_landing(f,self.reader),box)
        for y in (566,680):
            fake=self.read('wait-2')
            rect=(647,501,968,747)
            fake.paste(self.read(6).crop(rect),rect)
            for x in (773,851):fake.paste((255,225,80),(x,y-40,x+2,y+40))
            self.assertTrue(ui.placement(fake,self.reader))
            self.assertIsNone(self.game.step(fake,self.reader))
        self.land(2,917,566)
        for n in range(8,12):self.step(n)
        self.assertEqual(self.step(12)[1],'发动新宇结合')
        self.land(3,813,680)

    def test_instant_then_neos_brave_and_book(self):
        self.start(4)
        self.step(36)
        self.assertEqual(self.step(37)[1],'发动奇迹接触')
        self.land(5,709,680)
        for n in range(38,51):self.step(n)
        self.assertEqual(self.step(51)[1],'发动新宇结合')
        self.land(6,709,680)
        for n in range(52,63):self.step(n)
        self.assertEqual(self.step(63)[1],'确认攻击表示')
        self.assertEqual(self.j.materials,['neos','mole'])
        self.assertEqual(set(self.j.open_zones[3]),{714})
        self.assertFalse(lane.empty_at(self.read(50),714,521))  # unchanged strategic reader
        with patch.object(self.j,'materials',['neos']):
            self.assertFalse(self.j._lit_landing(self.read('wait-7'),self.reader))
        self.land(7,709,566)
        for n in range(64,67):self.step(n)
        self.assertEqual(self.step(67)[1],'盖放 · book')
        self.land(8,709,680)

    def test_already_bound_contact_in_three_card_fan(self):
        self.start(6)
        self.assertEqual(self.step(99),(ui.px(771,898),'选择手牌 · instant'))
        self.assertEqual(self.step(100)[1],'发动奇迹接触')
        f=self.read('wait-13')
        self.assertIn(('fusion',ui.px(764,906)),ui.card_matches(f,True))
        rect=(600,782,970,971)
        # Keep the legal square, exact menu and left-card label intact.
        # Only replace/move the hand evidence below the board.
        not_lifted=f.copy()
        not_lifted.paste(self.read(99).crop(rect),rect)
        moved=f.copy()
        moved.paste(f.crop(rect),(618,782))
        wrong=f.copy()
        wrong.paste(self.read('wait-3').crop(rect),(637,771))
        covering=f.copy()
        covering.paste((126,130,124),(758,819,785,837))  # pavement, not a printed title
        self.assertIn(('fusion',ui.px(771,891)),ui.card_matches(wrong.crop((0,-12,1626,959)),True))
        self.assertIn(('instant',ui.px(789,895)),ui.card_matches(moved.crop((0,-16,1626,955)),True))
        for frame in (not_lifted,moved,wrong,covering):
            self.reader.begin_frame()
            self.assertIsNone(self.game.step(frame,self.reader))
        self.land(13,709,680)
