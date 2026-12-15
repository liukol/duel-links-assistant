"""Match #3 actual selections: post-click portraits relit by the client."""
import os
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

import orb_duel as ui


_CASES={
    'cyclone':('190419-aa29f5c',3,25,('选择手牌 · cyclone','发动旋风','跳过卡片展示',
                                      '选择对手卡片'),'wait-2','确认干扰目标'),
    'earth':('190419-aa29f5c',5,55,('选择手牌 · instant','发动奇迹接触','跳过卡片展示',
                                    '选择融合怪兽 · earth'),'wait-3','确认选择'),
    'brave':('191315-aa29f5c',7,10,('选择手牌 · fusion','发动新宇结合','跳过卡片展示',
                                    '选择融合怪兽 · brave'),'wait-1','确认选择'),
}


@unittest.skipUnless(os.environ.get('JADEN_JOEY_CONFIRM_ARCHIVE'),'saved match #3 timelines')
class JoeyConfirmationArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.root=Path(os.environ['JADEN_JOEY_CONFIRM_ARCHIVE'])

    def read(self,run,n):
        stem=f'{n:03}' if isinstance(n,int) else n
        with Image.open(self.root/run/(stem+'.png')) as src:return src.convert('RGB')

    def step(self,g,f,t):
        self.reader.begin_frame()
        with patch.object(ui.time,'monotonic',return_value=t):
            return g.step(f,self.reader)

    def approach(self,case):
        run,turn,start,actions,stem,result=_CASES[case]
        game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                           SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        bot=game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(bot.observe_deck(self.read('190419-aa29f5c',1)))
        bot.begin(turn)
        bot.position_checked=bot.summoned=True
        bot.fusion_turn=1
        # Retain the unmodified historical Earth transaction to recheck its
        # confirmation frames. The production decision to select Magma
        # instead on this same board is tested in test_jaden_magma_armor.
        policy=(patch('jaden_secondary_goal.blade.observe',return_value=None)
                if case=='earth' else nullcontext())
        with policy:
            for i,label in enumerate(actions):
                self.assertEqual(self.step(game,self.read(run,start+i),100+i)[1],label)
        return game,bot,self.read(run,stem),self.read(run,stem+f'-after-{start+3:03}'),result

    def test_all_real_early_and_late_frames_confirm_once(self):
        for case in _CASES:
            for late in (False,True):
                with self.subTest(case=case,late=late):
                    game,bot,early,after,result=self.approach(case)
                    f=after if late else early
                    if case=='cyclone':
                        slot,old,proof=bot.cyclone_target
                        self.assertEqual(slot,(652,639))
                        self.assertIsNotNone(proof)
                        self.assertEqual(ui.legal_enemy_slots(f),[slot])
                        self.assertEqual(ui.card_side(f,545,639),'own')
                        self.assertGreater(np.abs(old-np.asarray(f.crop((633,620,671,658)))).mean(),10)
                    else:
                        turn,source,key,x,y,zone,old,target=bot.fusion_pick
                        self.assertEqual((x,y),(652,757 if case=='earth' else 638))
                        self.assertEqual(key,target)
                        self.assertGreater(np.abs(old-ui._fusion_art(f,x,y)).mean(),4)
                        self.assertEqual(ui._selected_own_slot(f,x,y),not late)
                        self.assertEqual(ui._picker_marked(f,x,y,'own'),late)
                    self.assertEqual(self.step(game,f,113 if late else 106),(ui.px(811,901),result))
                    self.assertFalse(bot.cyclone_target or bot.fusion_pick or bot.fusion_retry or bot.waiting)
                    self.assertIsNone(self.step(game,after,114))

    def test_cyclone_zoom_requires_own_activation_enemy_mark_back_and_badge(self):
        game,bot,_,f,_=self.approach('cyclone')
        receipt=bot.cyclone_target
        for area in ((614,666,634,694),(625,598,677,686),(519,616,571,658),
                     (25,550,152,588),(1243,811,1360,837),(681,876,944,926),
                     (482,538,647,570),(921,101,1067,127)):
            modified=f.copy()
            modified.paste('black',area)
            with self.subTest(area=area):
                self.assertIsNone(self.step(game,modified,106))
                self.assertIs(bot.cyclone_target,receipt)
        for x,color in ((652,(9,51,185)),(545,(52,88,152))):
            modified=f.copy()
            for dx in (-37,37):
                modified.paste(color,(x+dx-2,612,x+dx+3,666))
            self.assertIsNone(self.step(game,modified,106))
            self.assertIs(bot.cyclone_target,receipt)
        self.assertIsNone(self.step(game,f,124))
        with patch.object(bot,'cyclone_target',None):
            self.assertIsNone(self.step(game,f,107))  # no evidence of our tap
        self.assertEqual(self.step(game,f,108),(ui.px(811,901),'确认干扰目标'))

    def test_fusion_preview_requires_the_original_owned_slot_and_one_mark(self):
        for case in ('earth','brave'):
            game,bot,_,f,_=self.approach(case)
            receipt=bot.fusion_pick
            _,_,_,x,y,_,_,_=receipt
            for area in ((x-41,y+34,x-21,y+54),(x-23,y-26,x+23,y+14),
                         (759-23,y-26,759+23,y+14),(25,550,352,588),
                         (584,232,980,268),(1243,811,1360,837),(676,866,954,936)):
                modified=f.copy()
                modified.paste('black',area)
                with self.subTest(case=case,area=area):
                    self.assertIsNone(self.step(game,modified,106))
                    self.assertIs(bot.fusion_pick,receipt)
            for conflict in ('swapped','double','enemy'):
                modified=f.copy()
                for dx in (-37,37):
                    if conflict!='enemy':
                        modified.paste((52,88,152),(759+dx-2,y-25,759+dx+3,y+27))
                    if conflict!='double':
                        color=(9,51,185) if conflict=='swapped' else (216,29,20)
                        modified.paste(color,(x+dx-2,y-25,x+dx+3,y+27))
                with self.subTest(case=case,conflict=conflict):
                    self.assertIsNone(self.step(game,modified,106))
                    self.assertIs(bot.fusion_pick,receipt)
            self.assertIsNone(self.step(game,f,119))
            self.assertEqual(self.step(game,f,108),(ui.px(811,901),'确认选择'))
