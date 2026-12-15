"""Archived Joey T5 decision only. No test claims a subsequent summon."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from PIL import Image
import orb_duel as ui
import jaden_secondary_goal as goal
import jaden_secondary_picker as picker


@unittest.skipUnless(os.environ.get('JADEN_MAGMA_ARMOR_ARCHIVE'),'Joey T5 visible board and Extra picker')
class MagmaArmorArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.archive=Path(os.environ['JADEN_MAGMA_ARMOR_ARCHIVE'])

    def frame(self,n):
        self.reader.begin_frame()
        with Image.open(self.archive/f'{n:03d}.png') as src:return src.convert('RGB')

    def scene(self,frame):
        hand=tuple(name for name,_ in ui.card_matches(frame,hand=True))
        return goal.observe(frame,self.reader,5,'instant',hand)

    def activated(self):
        g=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                        SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        g.stage='match'
        j=g.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(self.frame(1)))
        j.begin(5)
        j.position_checked=j.summoned=True
        j.fusion_turn=1
        j.fusion_source,j.fusion_type,j.materials='fusion','brave',['neos','gardna']
        for n,label in ((55,'选择手牌 · instant'),(56,'发动奇迹接触'),(57,'跳过卡片展示')):
            self.assertEqual(g.step(self.frame(n),self.reader)[1],label)
        self.assertTrue(j.routes.secondary.armed)
        return g,j

    def test_real_census_distinguishes_faceup_equips_and_unknown_set_def(self):
        s=self.scene(self.frame(55))
        known=s.red_eyes
        self.assertEqual((known.opening_cards,known.retained_cards,known.wall_attack),(8,6,4200))
        blade=next(lane for lane in known.front if lane.state=='表侧攻击')
        self.assertEqual((blade.location,blade.card,blade.attack,blade.defense),
                         ('左额外怪兽区','真红眼黑刃龙',4200,2400))
        covered=next(lane for lane in known.front if lane.state=='里侧守备')
        self.assertEqual((covered.location,covered.card,covered.attack,covered.defense),
                         ('中主怪兽区',None,None,None))
        self.assertEqual([(a.location,a.state,a.card) for a in known.rear],
                         [('左','表侧装备','黑钢龙'),('中','表侧装备','黑钢龙'),
                          ('右','表侧装备','闪电战神 吉尔福德')])
        self.assertTrue(goal.same_enemy(self.frame(58),self.reader,s))
        self.assertEqual(known.battle_atk_floor,5800)

    def test_real_turn_emits_only_bound_extra_choice(self):
        g,j=self.activated()
        f=self.frame(58)
        slots=picker.options(f,self.reader,'instant')
        self.assertEqual({v.key for v in slots},{'magma','chaos','storm','flare','glow'})
        self.assertEqual(g.step(f,self.reader),(ui.px(545,638),'选择融合怪兽 · magma'))
        route=j.routes.secondary.intent
        self.assertEqual((route.target,route.attack,route.damage,route.floor),('magma',5800,0,0))
        self.assertEqual(route.preferred,(('neos',None),('scarab',None),('mole',None)))
        self.assertTrue(route.guard_risk)
        self.assertTrue(j.routes.secondary.pending.slot.proof)
        self.assertEqual(j.materials,[])
        self.assertIsNone(j.effect)

    def test_changed_or_occluded_witness_will_not_arm_or_reuse_census(self):
        original=self.frame(55)
        scene=self.scene(original)
        hidden_log=original.copy()
        hidden_log.paste((17,29,40),(1331,251,1599,296))
        self.reader.begin_frame()
        self.assertIsNone(self.scene(hidden_log))
        for name,box in (('third equip',(881,262,931,310)),('left equip',(694,262,744,310)),
                         ('Blade',(685,440,743,496)),('unknown blocker',(773,353,853,401)),
                         ('own Brave',(884,442,940,494))):
            with self.subTest(witness=name):
                for n in (55,58):
                    frame=self.frame(n)
                    frame.paste((18,20,22),box)
                    self.reader.begin_frame()
                    if n==55:self.assertIsNone(self.scene(frame))
                    else:self.assertFalse(goal.same_enemy(frame,self.reader,scene))
        f=self.frame(58)
        f.paste(f.crop((788,262,838,310)),(881,262))
        self.reader.begin_frame()
        self.assertFalse(goal.same_enemy(f,self.reader,scene))

    def test_offered_magma_required_and_no_other_secondary_promoted(self):
        g,j=self.activated()
        f=self.frame(58)
        f.paste((27,31,33),(520,611,572,663)) # remove the one real Magma portrait
        self.reader.begin_frame()
        slots=picker.options(f,self.reader,'instant')
        self.assertEqual({v.key for v in slots},{'chaos','storm','flare','glow'})
        self.assertEqual(g.step(f,self.reader),(ui.px(653,757),'选择融合怪兽 · earth'))
        self.assertFalse(j.routes.secondary.busy)
