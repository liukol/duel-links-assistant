"""Only recover witnessed Neos placements, never generic light patches."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import orb_duel as ui


def crosswalk(x,y):
    f=Image.new('RGB',(1626,971),(30,100,100))
    # Use a textured floor, plus unchanged highlights behind the two caps.
    floor=np.linspace(0,98,70,dtype=np.uint8)[:,None,None]+np.full((70,36,3),(45,90,85),dtype=np.uint8)
    f.paste(Image.fromarray(floor),(x-18,y-35))
    gold=(247,252,110)
    for at in (x-36,x+36):
        f.paste(gold if y==680 else (255,255,247),(at-5,y-40,at+6,y+40))
    f.paste(gold,(x-39,y-58,x-11 if y==680 else x+39,y-40))
    f.paste(gold,(x-39,y+40,x+39,y+58))
    return f


class NeosPlacement(unittest.TestCase):
    def setUp(self):
        self.j=ui.Jaden({})
        self.j.begin(3)
        self.j.target=('fusion','fusion')
        self.j.hand_point=ui.px(726,905)
        self.j.fusion_source='fusion'
        self.j.fusion_turn=3
        self.spell=crosswalk(709,680)
        self.brave=crosswalk(813,566)
        self.j.neos_floor=(3,self.j.hand_point,ui._neos_rear(self.spell),
                            ui._neos_floor(self.brave,813,566),False)
        self.words={(921,101,1067,127):'你行动步骤',(973,61,1050,103):'回合3',
                    (25,550,152,588):'新宇结合',(715,307,920,339):'选择“新宇结合”的状态。',
                    (694,615,760,638):'2000',(25,550,352,588):'元素一英雄勇猛新宇侠',
                    (650,307,970,337):'选择“元素一英雄勇猛新宇侠”的状态。'}
        self.enterContext(patch.object(ui,'line',side_effect=lambda f,r,b,*a:self.words.get(b,'')))
        self.backs=self.enterContext(patch.object(ui,'_backrow_backs',return_value={813}))
        self.hand=self.enterContext(patch.object(ui,'card_matches',return_value=[('fusion',self.j.hand_point)]))
        self.allies=self.enterContext(patch.object(ui,'field_stats',return_value=[(2600,(714,607)),(900,(912,607))]))

    def check(self,kind='spell',age=0):
        self.j.pending_neos_slot=(kind,ui.time.monotonic()-age)
        return self.j._bound_neos_slot(self.spell if kind=='spell' else self.brave,None)

    def test_binding_expiry_turn_label_and_obstruction(self):
        self.assertFalse(self.j._bound_neos_slot(self.spell,None))
        self.assertEqual(self.check()[0],ui.px(709,680))
        self.assertFalse(self.check(age=18))
        for key,value in [('hand_point',ui.px(830,905)),('observed_turn',4),('target',('set','book')),
                          ('fusion_source','instant'),('waiting',True),('effect','book'),('contact',True)]:
            with patch.object(self.j,key,value):
                self.assertFalse(self.check())
        for box,bad in [((973,61,1050,103),'回合5'),((921,101,1067,127),'对手行动步骤'),
                        ((25,550,152,588),'奇迹接触'),((694,615,760,638),''),
                        ((715,307,920,339),'选择“新宇融合”的状态。')]:
            with patch.dict(self.words,{box:bad}):
                self.assertFalse(self.check())
        self.backs.return_value={709,813}
        self.assertFalse(self.check())
        self.backs.return_value={813}
        self.hand.return_value=[('trap',self.j.hand_point)]
        self.assertFalse(self.check())
        self.hand.return_value=[('fusion',ui.px(880,905))]
        self.assertFalse(self.check())

    def test_open_row_requires_every_outline_floor_and_bound_spell(self):
        self.backs.return_value=set()
        self.allies.return_value=[]
        self.words.pop((694,615,760,638))
        for x in (709,813,917):
            rect=(x-47,617,x+47,743)
            self.spell.paste(crosswalk(x,680).crop(rect),rect)
            self.spell.paste((247,252,110),(x-39,622,x+39,640))
        self.j.neos_floor=(3,self.j.hand_point,ui._neos_rear(self.spell),None,False)
        self.assertEqual(self.check()[0],ui.px(813,680))
        self.assertFalse(self.check(age=16))
        for x in (709,813,917):
            for rect in [(x-47,640,x-22,720),(x+22,640,x+47,720),
                         (x-47,617,x+47,639),(x-47,721,x+47,743),
                         (x-18,645,x+18,715)]:
                changed=self.spell.copy()
                changed.paste('black',rect)
                with patch.object(self,'spell',changed):self.assertFalse(self.check())
            with patch.object(ui,'_backrow_backs',return_value={x}):self.assertFalse(self.check())
        for rect in [(715,307,920,339),(25,550,152,588),(921,101,1067,127),(973,61,1050,103)]:
            with patch.dict(self.words,{rect:''}):self.assertFalse(self.check())
        self.hand.return_value=[('book',self.j.hand_point)]
        self.assertFalse(self.check())

    def test_brave_only_after_the_bound_two_materials(self):
        self.assertFalse(self.check('brave'))
        self.j.fusion_type='brave'
        self.j.materials=['neos']
        self.assertFalse(self.check('brave'))
        self.j.materials.append('gardna')
        self.assertEqual(self.check('brave')[0],ui.px(813,566))
        with patch.dict(self.words,{(650,307,970,337):'选择“大地新宇侠”的状态。'}):
            self.assertFalse(self.check('brave'))
        self.allies.return_value=[(2600,(714,607)),(900,(912,607)),(2600,(813,607))]
        self.assertFalse(self.check('brave'))
        self.j.begin(5)
        self.assertIsNone(self.j.neos_floor)
        self.assertIsNone(self.j.pending_neos_slot)

    def test_each_rail_and_cap_and_matching_clear_floor_required(self):
        for x,y,f in [(709,680,self.spell),(813,566,self.brave)]:
            before=ui._neos_floor(f,x,y)
            self.assertTrue(ui._neos_glow(f,x,y,before))
            for rect in [(x-47,y-40,x-22,y+40),(x+22,y-40,x+47,y+40),
                         (x-47,y-63,x+47,y-40),(x-47,y+40,x+47,y+63),
                         (x-18,y-35,x+18,y+35)]:
                bad=f.copy()
                bad.paste('black',rect)
                self.assertFalse(ui._neos_glow(bad,x,y,before))
            self.assertFalse(ui._neos_glow(f,x,y,before[::-1]))
            white=f.copy()
            white.paste('white',(x-47,y-63,x+47,y+63))
            self.assertFalse(ui._neos_glow(white,x,y,before))

    def test_night_pair_requires_both_outlines_and_all_three_interiors(self):
        f=self.spell.copy()
        f.paste(crosswalk(917,680).crop((870,617,964,743)),(870,617))
        f.paste((247,252,110),(878,622,956,640))
        before=ui._neos_rear(f)
        self.assertTrue(ui._neos_pair_glow(f,before))
        for x in (709,917):
            for rect in [(x-47,640,x-22,720),(x+22,640,x+47,720),
                         (x-47,617,x+47,639),(x-47,721,x+47,743),
                         (x-18,645,x+18,715),(795,645,831,715)]:
                bad=f.copy()
                bad.paste('black',rect)
                self.assertFalse(ui._neos_pair_glow(bad,before))


@unittest.skipUnless(os.environ.get('JADEN_KITE_PLACEMENT_ARCHIVE'),'saved Kite crossing')
class KiteArchive(unittest.TestCase):
    def test_spell_left_then_brave_middle_no_duplicate_clicks(self):
        from duel_assist import OCRReader
        reader=OCRReader()
        root=Path(os.environ['JADEN_KITE_PLACEMENT_ARCHIVE'])

        def read(stem):
            reader.begin_frame()
            with Image.open(root/(stem+'.png')) as src:return src.convert('RGB')

        game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                          SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        j=game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(read('001')))
        j.begin(3)
        j.summoned=j.position_checked=True
        j.fusion_turn=j.set_turn['book']=1
        self.assertEqual(game.step(read('044'),reader)[1],'选择手牌 · fusion')
        self.assertIsNone(j.pending_neos_slot)
        self.assertEqual(game.step(read('045'),reader)[1],'发动新宇结合')
        self.assertEqual(j.pending_neos_slot[0],'spell')
        rear=read('wait-2')
        self.assertFalse(ui.placement(rear,reader))
        self.assertEqual(game.step(rear,reader),(ui.px(709,680),'选择高亮空位'))
        self.assertIsNone(game.step(read('wait-2'),reader))
        labels=['跳过决斗对白','不追加连锁','选择融合怪兽 · brave','确认选择',
                '选择融合素材 · neos','确认选择','选择融合素材 · gardna','确认选择',
                '选择攻击表示','确认攻击表示']
        for n,label in enumerate(labels,46):
            self.assertIsNone(j.pending_neos_slot)
            self.assertEqual(game.step(read(f'{n:03}'),reader)[1],label)
        self.assertEqual(j.pending_neos_slot[0],'brave')
        front=read('wait-3')
        self.assertFalse(ui.placement(front,reader))
        self.assertEqual(game.step(front,reader),(ui.px(813,566),'选择高亮空位'))
        self.assertIsNone(game.step(read('wait-3'),reader))
        self.assertIsNone(j.neos_floor)
        self.assertEqual(game.step(read('056'),reader)[1],'跳过决斗对白')


@unittest.skipUnless(os.environ.get('JADEN_JOEY_PLACEMENT_ARCHIVE'),'saved Joey crossing')
class JoeyArchive(unittest.TestCase):
    def test_neos_three_open_slots_after_actual_activation(self):
        from duel_assist import OCRReader
        reader=OCRReader()
        root=Path(os.environ['JADEN_JOEY_PLACEMENT_ARCHIVE'])

        def read(stem):
            reader.begin_frame()
            with Image.open(root/(stem+'.png')) as src:return src.convert('RGB')

        for lines in (False,True):
            game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                              SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
            game.stage='match'
            j=game.turns=ui.Jaden(None,production_routes=True)
            self.assertTrue(j.observe_deck(read('001')))
            j.begin(2)
            self.assertEqual(game.step(read('006'),reader)[1],'选择手牌 · fusion')
            self.assertEqual(game.step(read('007'),reader)[1],'发动新宇结合')
            self.assertEqual(j.pending_neos_slot[0],'spell')
            self.assertFalse(j._bound_neos_slot(read('wait-2'),reader))  # skill cut-in
            f=read('wait-3')
            if lines:
                for x in (773,851):f.paste((255,225,80),(x,526,x+2,606))
                self.assertEqual(ui.placement(f,reader)[0],ui.px(813,566))
            else:self.assertFalse(ui.placement(f,reader))
            self.assertEqual(game.step(f,reader),(ui.px(813,680),'选择高亮空位'))
            self.assertIsNone(j.pending_neos_slot)
            reader.begin_frame()
            self.assertIsNone(game.step(f,reader))


@unittest.skipUnless(os.environ.get('JADEN_BAKURA_PLACEMENT_ARCHIVE'),'saved Bakura night mat')
class BakuraArchive(unittest.TestCase):
    def test_two_outer_rears_with_centre_occupied(self):
        from duel_assist import OCRReader
        reader=OCRReader()
        root=Path(os.environ['JADEN_BAKURA_PLACEMENT_ARCHIVE'])

        def read(stem):
            reader.begin_frame()
            with Image.open(root/(stem+'.png')) as src:return src.convert('RGB')

        game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                          SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        j=game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(read('001')))
        j.begin(5)
        j.set_turn['cyclone']=1
        j.position_checked=True
        labels=['选择手牌 · instant','收起卡片']*2+['选择手牌 · fusion','发动新宇结合']
        for n,label in enumerate(labels,41):
            self.assertEqual(game.step(read(f'{n:03}'),reader)[1],label)
        self.assertTrue(j.neos_floor[4])
        before=read('045')
        f=read('wait-5')
        self.assertFalse(ui.placement(f,reader))
        self.assertEqual(ui._backrow_backs(f),{813})
        self.assertNotIn('fusion',dict(ui.card_matches(f,True)))
        for x in (709,917):
            occupied=before.copy()
            occupied.paste(before.crop((784,641,842,719)),(x-29,641))
            self.assertFalse(ui._neos_dark_pair(occupied,reader,ui._neos_rear(occupied)))
            bad=f.copy()
            bad.paste(f.crop((784,641,842,719)),(x-29,641))
            self.assertFalse(j._bound_neos_slot(bad,reader))
        for rect in [(795,645,831,715),(715,307,920,339),(25,550,152,588),
                     (715,811,822,956),(765,615,861,639),(921,101,1067,127)]:
            bad=f.copy()
            bad.paste('black',rect)
            reader.begin_frame()
            self.assertFalse(j._bound_neos_slot(bad,reader))
        # Two straight strokes alone can trick the generic detector in any
        # row. They must not override this activation's bound pair.
        for x,y in ((813,566),(813,680),(709,680)):
            fake=f.copy()
            for u in (709,917):
                box=(u-47,617,u+47,743)
                fake.paste(before.crop(box),box)
            for at in (x-40,x+38):
                fake.paste((255,225,80),(at,y-40,at+2,y+40))
            reader.begin_frame()
            self.assertEqual(ui.placement(fake,reader)[0],ui.px(x,y))
            self.assertIsNone(game.step(fake,reader))
        reader.begin_frame()
        self.assertEqual(game.step(f,reader),(ui.px(709,680),'选择高亮空位'))
        self.assertIsNone(j.pending_neos_slot)
        self.assertIsNone(game.step(read('wait-5'),reader))
        for n,label in enumerate(('跳过决斗对白','不追加连锁','选择融合怪兽 · brave','确认选择'),47):
            self.assertEqual(game.step(read(f'{n:03}'),reader)[1],label)
