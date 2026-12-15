"""Only re-read the settled, locally bound two-opponent-backrow picker."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

import orb_duel as ui


class CycloneProof(unittest.TestCase):
    def test_exact_phase_and_footer_before_fallback_may_run(self):
        j=ui.Jaden(None)
        j.begin(2)
        frame=Image.new('RGB',(1626,971))
        j.effect='cyclone'
        j.target=('support','cyclone')
        j.tried.add('cyclone')
        j.cyclone_cast=(2,100)
        words={(1245,812,1398,833):'发动[气旋]',(25,550,152,588):'气旋',
               (482,538,881,570):'选择卡并将其破坏。',
               (482,538,651,570):'选择卡并将其破坏。',(488,538,645,568):'选择卡并将其破坏。'}
        self.enterContext(patch.object(ui,'line',side_effect=lambda f,r,b,*_:words.get(b,'')))
        self.enterContext(patch.object(ui,'_cyclone_set_pair',return_value=True))
        self.enterContext(patch.object(ui,'_cyclone_pair_field',return_value=True))
        self.enterContext(patch('orb_duel.time.monotonic',return_value=105))
        ask=lambda ready=False:j._cyclone_warm_heading(frame,None,ready)
        self.assertEqual(ask(),words[488,538,645,568])
        self.assertIsNone(ask(True))  # ready but not selected by us
        for box in words:
            with patch.dict(words,{box:''}):self.assertIsNone(ask())
        for k,v in dict(cyclone_cast=(2,80),observed_turn=3,target=('fusion','poly'),
                        effect='trap',discard=True,waiting=True,chain_choice=('x','x'),
                        disruption_context='circle',panel_pick=('x',),tried=set()).items():
            with self.subTest(k=k),patch.object(j,k,v):self.assertIsNone(ask())


@unittest.skipUnless(os.getenv('JADEN_SHARK_CYCLONE_ARCHIVE'),'saved Shark bronze mat')
class ArchivedDualCyclone(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.root=Path(os.environ['JADEN_SHARK_CYCLONE_ARCHIVE'])

    def read(self,n):
        with Image.open(self.root/(f'{n:03}.png' if isinstance(n,int) else n+'.png')) as src:
            return src.convert('RGB')

    def setUp(self):
        self.game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                                SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        self.game.stage='match'
        self.bot=self.game.turns=ui.Jaden(None)
        self.bot.begin(2)
        self.bot.position_checked=True

    def step(self,frame,second=11):
        self.reader.begin_frame()
        with patch('orb_duel.time.monotonic',return_value=second):
            return self.game.step(frame,self.reader)

    def approach(self):
        for n,label in enumerate(('选择手牌 · cyclone','发动旋风','选择高亮空位',
                                  '跳过决斗对白','跳过卡片展示'),6):
            self.assertEqual(self.step(self.read(n),n-5)[1],label)

    def test_real_title_glitch_and_two_enemy_options_without_resubmission(self):
        self.approach()
        f=self.read('wait-2')
        self.reader.begin_frame()
        self.assertIsNone(ui._picker_heading(f,self.reader))
        self.assertIs(ui._picker_ready(f),False)
        self.assertEqual(ui.legal_enemy_slots(f),list(ui._CYCLONE_PAIR))
        self.assertTrue(ui._cyclone_set_pair(f))
        self.assertEqual(self.step(f),(ui.px(545,639),'选择对手卡片'))
        self.assertEqual(self.bot.cyclone_target[0],(545,639))
        self.assertIsNone(self.step(f))

    def test_real_ownership_and_wrong_title_are_not_replaced_by_colors(self):
        self.approach()
        f=self.read('wait-2')
        for box in ((482,539,645,566),(1245,812,1398,833),(25,550,152,588),
                    (973,61,1050,103),(921,101,1067,127),(682,237,694,314),
                    (777,237,787,314),(789,260,839,309)):
            altered=f.copy()
            altered.paste('black',box)
            self.assertIsNone(self.step(altered),box)
            self.assertFalse(self.bot.cyclone_pair)
        # A mixed or third unknown slot must not pass, even if the first
        # two slots still look like matching red card backs.
        mixed=f.copy()
        for x,mid in ((652,652),(759,652),(759,None)):
            bad=mixed.copy()
            if mid:
                bad.paste(f.crop((613,588,692,692)),(x-39,588))
                for dx in (-37,37):bad.paste((30,85,210),(x+dx-1,611,x+dx+2,668))
            else:
                bad.paste('white',(x-6,613,x+6,628))
            self.assertIsNone(self.step(bad))
        self.assertIsNone(self.step(f,30))  # expired activation
        self.bot.cyclone_cast=None
        self.assertIsNone(self.step(f))

    def test_confirm_uses_a_bound_slot_not_an_unverified_blue_footer(self):
        self.approach()
        f=self.read('wait-2')
        self.assertIsNotNone(self.step(f))
        # No selected frame was archived in this match. Color only the
        # real control and chosen rails to exercise the existing receipt.
        def selected(x):
            z=f.copy()
            rect=(681,876,944,926)
            control=np.asarray(f.crop(rect)).copy()
            gray=control[:,:,2]<130
            control[gray]=(7,100,221)
            z.paste(Image.fromarray(control),rect)
            for dx in (-37,37):
                z.paste((185,43,4),(x+dx-1,612,x+dx+2,666))
            return z
        self.assertIsNone(self.step(selected(652),12))
        z=selected(545)
        self.assertIs(ui._picker_ready(z),True)
        for box in ((526,617,564,657),(612,597,683,689),(921,101,1067,127)):
            bad=z.copy()
            bad.paste('white',box)
            self.assertIsNone(self.step(bad,12))
        self.assertIsNone(self.step(z,30))
        # A selection moves the camera and may remove unselected field
        # glows. The menu's two red backs and chosen slot are unchanged.
        board=(478,213,1149,532)
        zoom=(self.root.parent.parent/'jaden-batch-20-20261214-1630'/
              '194655-de24672'/'02-120.png')
        if zoom.is_file():
            with Image.open(zoom) as source:z.paste(source.crop(board),board)
        else:
            z.paste('black',board)
        self.assertFalse(ui._cyclone_pair_field(z))
        self.assertEqual(self.step(z,12),(ui.px(811,901),'确认干扰目标'))
        self.assertIsNone(self.bot.cyclone_target)
        self.assertIsNone(self.step(z,13))
