"""Book the shared material, not an arbitrary tuner. No game input."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image
import orb_duel as ui


def session(turn=1):
    game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                       SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
    game.stage='match'
    bot=game.turns=ui.Jaden(None,production_routes=True)
    bot.begin(turn)
    bot.observed_turn=turn+1
    bot.set_turn['book']=turn
    return game


def border(frame,x,colour,radius=53):
    for dx in (-radius,radius):
        frame.paste(colour,(x+dx-1,610,x+dx+2,668))


class SynchroBook(unittest.TestCase):
    """Constructed picker flow; the original missed game had no target frames."""

    def setUp(self):
        self.game=session()
        self.j=self.game.turns
        self.f=f=Image.new('RGB',(1626,971),(129,82,30))
        f.paste((5,108,225),(500,527,1140,529))
        f.paste((10,88,109),(500,574,1140,579))
        f.paste((60,60,60),(681,876,944,926))
        border(f,652,(9,51,185),37)
        rng=np.random.default_rng(5)
        for rect,x,y in [((1184,598,1222,636),693,379),((1266,836,1304,874),893,373)]:
            tile=cv2.resize(rng.integers(0,256,(9,9,3),dtype=np.uint8),(38,38))
            f.paste(Image.fromarray(tile),rect)
            f.paste(Image.fromarray(cv2.resize(tile[::-1,::-1],(45,45))[20:,:28]),(x,y))
        quick=np.frombuffer(ui._QUICKDRAW_DEF,np.uint8).reshape(6,6,3)
        f.paste(Image.fromarray(cv2.resize(quick,(28,25))),(796,373))
        self.words={
            (921,101,1067,127):'对手行动步骤',(973,61,1050,103):'回合2',
            (482,529,881,553):'对手成功地特殊召唤了一个怪兽。',
            (482,554,665,582):'要发动卡的效果吗?',(745,882,883,927):'发动效果',
            (1230,93,1380,137):'不动游星',(1273,810,1309,833):'对手',(1188,580,1218,598):'对手',
            (1245,576,1430,606):'[废品同步士]的效果发动',
            (1333,809,1610,835):'以面朝上守备状态状态特殊召唤[废品转',(1333,831,1390,856):'换者]',
            (666,317,762,341):'ATK1300',(711,338,765,360):'500',(744,360,768,385):'3',
            (765,317,861,341):'700',(766,319,860,339):'700',(766,339,860,359):'DEF1400',
            (864,317,960,341):'400',(865,319,959,339):'400',(865,339,959,359):'DEF200',
            (942,360,966,385):'2',(584,232,728,268):'月之书',(25,550,152,588):'月之书',
            (584,232,980,268):'之书聘'}
        self.enterContext(patch.object(ui,'line',side_effect=lambda f,r,box,*a:self.words.get(box,'')))
        self.enterContext(patch.object(ui,'phase_visible',return_value=True))
        self.cards=self.enterContext(patch.object(ui,'card_matches',return_value=[('book',ui.px(652,639))]))
        self.zone=self.enterContext(patch.object(ui,'_material_zone',return_value='field'))

    def step(self,f=None):
        return self.game.step(f or self.f,object())

    def select(self):
        self.assertEqual(self.step(),(ui.px(652,639),'选择月之书'))
        self.assertEqual(self.j.chain_target,(912,329))
        self.assertIsNone(self.step())
        border(self.f,652,(54,89,151),37)
        self.f.paste((8,100,220),(681,876,944,926))

    def activate(self):
        self.select()
        self.assertEqual(self.step(),(ui.px(811,901),'发动月之书'))
        self.assertFalse(self.step())
        f=self.f
        f.paste('black',(480,523,1145,930))
        f.paste((5,108,225),(500,538,1140,539))
        f.paste((10,88,109),(500,566,1140,571))
        f.paste((60,60,60),(681,876,944,926))
        border(f,545,(173,3,3),37)
        border(f,652,(173,3,3))
        border(f,759,(173,3,3))
        f.paste(f.crop((1266,836,1304,874)).resize((51,51)),(622,617))
        title='选择怪兽变为里侧守备表示。'
        self.words.update({(482,538,757,570):title,(482,538,881,570):title,
                           (745,882,883,927):'确认',(655,583,672,606):'2',
                           (584,232,728,268):'废品转换者',(25,550,152,588):'废品转换者'})

    def test_no_guess_from_stale_log_stats_alone_or_same_turn_set(self):
        for box,value in [((921,101,1067,127),'你行动步骤'),((1230,93,1380,137),'海马濑人'),
                          ((482,529,881,553),'对手成功地通常召唤了一个怪兽。'),
                          ((1333,831,1390,856),'猬]'),((1273,810,1309,833),'你'),
                          ((1245,576,1430,606),'[废品弓箭手]的效果发动'),
                          ((864,317,960,341),'800'),((865,339,959,359),'DEF500'),
                          ((666,317,762,341),'ATK2300'),((942,360,966,385),'3')]:
            with self.subTest(box=box),patch.dict(self.words,{box:value}):
                self.assertFalse(self.step())
        for box in [(693,379,721,404),(796,373,824,398),(893,373,921,398),(1266,836,1304,874)]:
            bad=self.f.copy()
            bad.paste('white',box)
            self.assertFalse(self.step(bad))
        for seen in ({},{'book':2}):
            with patch.object(self.j,'set_turn',seen):self.assertFalse(self.step())
        self.cards.return_value*=2
        self.assertFalse(self.step())
        self.cards.return_value.pop()
        self.zone.return_value='grave'
        self.assertFalse(self.step())
        self.assertIsNone(self.j.chain_choice)

    def test_confirm_activation_rechecks_owner_event_and_exact_names(self):
        self.select()
        for box,value in [((1273,810,1309,833),'你'),((584,232,728,268),'气旋'),
                          ((25,550,152,588),'雷破'),((584,232,980,268),'雷破')]:
            with patch.dict(self.words,{box:value}):
                self.assertFalse(self.step())
        self.assertIsNone(self.j.effect)
        self.j.begin(3)
        self.assertIsNone(self.j.converter_proof)
        self.assertIsNone(self.j.chain_choice)

    def test_no_first_slot_fallback_or_confirmation_without_unique_receipt(self):
        self.activate()
        for box in [(893,373,921,398),(622,617,673,668),(595,610,603,668)]:
            bad=self.f.copy()
            bad.paste('black',box)
            self.assertFalse(self.step(bad))
        bad=self.f.copy()
        bad.paste(bad.crop((622,617,673,668)),(729,617))
        self.assertFalse(self.step(bad))
        with patch.dict(self.words,{(655,583,672,606):'5'}):
            self.assertFalse(self.step())
        self.assertEqual(self.step(),(ui.px(652,639),'月之书 · 盖废品转换者'))
        self.assertFalse(self.step())
        self.f.paste((8,100,220),(681,876,944,926))
        self.assertFalse(self.step())
        border(self.f,652,(186,47,3))
        bad=self.f.copy()
        border(bad,545,(186,47,3),37)
        self.assertFalse(self.step(bad))
        with patch.dict(self.words,{(584,232,728,268):'废品同步士'}):
            self.assertFalse(self.step())
        self.assertEqual(self.step(),(ui.px(811,901),'确认干扰目标'))
        self.assertFalse(self.step())


@unittest.skipUnless(os.environ.get('JADEN_JUNK_ARCHIVE'),'optional saved Yusei duel')
class ArchivedSynchroBook(unittest.TestCase):
    def test_only_the_revival_enters_the_interrupt(self):
        from duel_assist import OCRReader
        reader=OCRReader()
        root=Path(os.environ['JADEN_JUNK_ARCHIVE'])

        def read(i,folder=root):
            reader.begin_frame()
            with Image.open(folder/f'{i:03}.png') as source:return source.convert('RGB')

        game=session()
        self.assertTrue(game.turns.observe_deck(read(1)))
        self.assertEqual(game.step(read(27),reader)[1],'不追加连锁')
        self.assertEqual(game.step(read(28),reader)[1],'选择月之书')
        self.assertEqual(game.turns.chain_target,(912,329))
        self.assertIsNone(game.step(read(28),reader))
        self.assertEqual(session().step(read(29),reader)[1],'不追加连锁')
        if os.environ.get('JADEN_BRIGHT_PLACEMENT_ARCHIVE'):
            other=Path(os.environ['JADEN_BRIGHT_PLACEMENT_ARCHIVE'])
            # Junk Archer + two face-up defenders; the revived card is Hedgehog.
            self.assertEqual(session(2).step(read(57,other),reader)[1],'不追加连锁')
