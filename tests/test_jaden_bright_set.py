"""A blown-out back row is not permission to click an unverified lane."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
import orb_duel as orb


def glow(frame,x,rails=(252,249,229),cap=16):
    frame.paste(rails,(x-42,637,x+42,723))
    frame.paste((169,177,195),(x-26,637,x+26,723))
    frame.paste((255,255,251),(x-42,637-cap,x+42,637))
    frame.paste((255,255,251),(x-42,723,x+42,723+cap))


class BrightSet(unittest.TestCase):
    def setUp(self):
        self.frame=Image.new('RGB',(1626,971),(160,170,185))
        glow(self.frame,917)
        self.words={(973,61,1050,103):'回合2',(921,101,1067,127):'你行动步骤',
                    (625,300,1000,339):'选择“月之书”的状态。',(25,550,152,588):'月之书'}
        self.hand=[('book',orb.px(727,892))]
        self.j=orb.Jaden({})
        self.j.begin(2)
        self.j.target=('set','book')
        self.j.hand_point=orb.px(727,905)
        for p in (patch.object(orb,'line',side_effect=lambda f,r,b,c:self.words.get(b,'')),
                  patch.object(orb,'card_matches',side_effect=lambda *a,**kw:self.hand)):
            p.start()
            self.addCleanup(p.stop)
        self.arm()

    def arm(self,prior=(709,),age=0):
        self.j.pending_set_slot=(2,'book',self.j.hand_point,set(prior),orb.time.monotonic()-age)

    def test_only_once_after_real_set_cleaner_side_wins(self):
        glow(self.frame,813,cap=9)
        self.assertFalse(orb.placement(self.frame,None))
        self.assertEqual(self.j.modal(self.frame,None),(orb.px(917,680),'选择高亮空位'))
        self.assertIsNone(self.j.pending_set_slot)
        self.assertFalse(self.j.modal(self.frame,None))

    def test_set_cyclone_and_break_keep_their_exact_own_labels_and_zone(self):
        for key,label in (('cyclone','气旋'),('trap','雷破')):
            self.j.pending_set_slot=(2,key,self.j.hand_point,{709},orb.time.monotonic())
            self.j.target=('set',key)
            self.hand=[(key,self.j.hand_point)]
            self.words[25,550,152,588]=label
            self.words[625,300,1000,339]=f'选择“{label}”的状态。'
            if key=='trap':
                self.j.pending_trap_hand_count=1
            else:
                with patch.dict(self.words,{(25,550,152,588):'宇宙气旋',
                                            (625,300,1000,339):'选择“宇宙气旋”的状态。'}):
                    self.assertFalse(self.j.modal(self.frame,None))
            self.assertEqual(self.j.modal(self.frame,None)[0],orb.px(917,680))
        self.assertEqual(self.j.trap_zone,917)

    def test_no_origin_wrong_step_changed_target_or_old_receipt(self):
        self.j.pending_set_slot=None
        self.assertFalse(self.j.modal(self.frame,None))
        self.arm(age=20)
        self.assertFalse(self.j.modal(self.frame,None))
        self.arm()
        with patch.object(orb,'phase_visible',return_value=True):
            self.assertFalse(self.j.modal(self.frame,None))
        for target in (('support','book'),('set','trap')):
            self.arm()
            with patch.object(self.j,'target',target):self.assertFalse(self.j.modal(self.frame,None))
        for rect,wrong in [((973,61,1050,103),'回合3'),((921,101,1067,127),'对手行动步骤'),
                           ((625,300,1000,339),'选择“雷破”的状态。'),((25,550,152,588),'气旋')]:
            self.arm()
            with patch.dict(self.words,{rect:wrong}):self.assertFalse(self.j.modal(self.frame,None))
        for hand in ([],[('book',orb.px(830,903))],[('cyclone',orb.px(727,893))]):
            self.arm()
            with patch.object(self,'hand',hand):self.assertFalse(self.j.modal(self.frame,None))
        self.arm()
        self.j.begin(4)
        self.assertIsNone(self.j.pending_set_slot)

    def test_white_dialogue_solid_fill_obstruction_and_single_rail(self):
        self.arm(prior=(709,917))
        self.assertFalse(self.j.modal(self.frame,None))
        self.arm()
        for color,rect in [((170,180,195),(870,617,965,641)),
                           ((170,180,195),(870,720,965,743)),
                           ((170,180,195),(870,639,893,721)),
                           ((255,255,255),(885,641,949,719)),
                           ((0,0,0),(887,641,947,719)),
                           ((30,155,125),(887,641,947,719))]:
            damaged=self.frame.copy()
            damaged.paste(color,rect)
            with self.subTest(color=color,rect=rect):
                self.assertFalse(self.j.modal(damaged,None))
        glow(self.frame,917,rails=(255,255,255))
        self.assertFalse(self.j.modal(self.frame,None))


@unittest.skipUnless(os.environ.get('JADEN_BRIGHT_PLACEMENT_ARCHIVE'),'saved Yusei duel')
class BrightLive(unittest.TestCase):
    def test_actual_book_set_then_right_landing_not_left_trap_or_covered_centre(self):
        from duel_assist import OCRReader
        reader=OCRReader()
        root=Path(os.environ['JADEN_BRIGHT_PLACEMENT_ARCHIVE'])

        def read(stem):
            reader.begin_frame()
            with Image.open(root/(stem+'.png')) as frame:
                return frame.convert('RGB')

        session=orb.OrbSession(None,{'deck':{'manual_profile':None}},
                               SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        session.stage='match'
        j=session.turns=orb.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(read('001')))
        j.begin(2)
        j.summoned=j.position_checked=j.trap_set=True
        j.fusion_turn=2
        j.fusion_source='fusion'
        j.fusion_type='brave'
        j.materials=['neos','gardna']
        j.tried.update(('fusion','cyclone'))
        j.traps_this_turn=j.trap_count=1
        j.set_turn['trap']=2
        self.assertEqual(session.step(read('036'),reader)[1],'选择手牌 · book')
        self.assertEqual(session.step(read('037'),reader)[1],'盖放 · book')
        f=read('wait-1')
        self.assertEqual(orb._backrow_backs(f),{709})
        self.assertFalse(orb.placement(f,reader))
        self.assertIsNone(orb._bright_backrow_slot(f,{709,917}))
        occupied=f.copy()
        occupied.paste(f.crop((680,641,738,719)),(888,641))
        self.assertIsNone(orb._bright_backrow_slot(occupied,orb._backrow_backs(occupied)))
        self.assertEqual(session.step(f,reader),(orb.px(917,680),'选择高亮空位'))
        self.assertEqual(j.traps_this_turn,1)
        self.assertIsNone(j.pending_set_slot)
        self.assertIsNone(orb._bright_backrow_slot(read('038'),{709}))
        self.assertIsNone(orb._bright_backrow_slot(read('039'),{709}))
