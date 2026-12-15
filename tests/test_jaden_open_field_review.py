"""Visible field and conditional alternatives, frozen T4 archive only."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from PIL import Image
import orb_duel as ui
import jaden_secondary_open_field as review


@unittest.skipUnless(os.environ.get('JADEN_OPEN_FIELD_ARCHIVE'),'frozen bcca640 T4 archive')
class OpenFieldArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.archive=Path(os.environ['JADEN_OPEN_FIELD_ARCHIVE'])

    def frame(self,n):
        self.reader.begin_frame()
        with Image.open(self.archive/f'{n:03}.png') as src:return src.convert('RGB')

    def scene(self):
        return review.observe(self.frame(46),self.reader,4)

    def test_census_distinguishes_own_unknown_and_enemy_verified_vacancy(self):
        scene=self.scene()
        self.assertTrue(scene.armades_only())
        self.assertTrue(scene.visible_other_hand)
        self.assertEqual([v.state for v in scene.enemy_front],['空','空','空','表侧攻击','己方占用'])
        self.assertEqual([(v.card,v.attack,v.defense) for v in scene.enemy_front[3:]],
                         [('幻层保卫者阿尔玛迪斯',2300,1500),('元素英雄勇猛新宇侠',3300,None)])
        self.assertEqual([v.state for v in scene.enemy_rear],['空','空','空'])
        self.assertEqual([v.state for v in scene.own_main],['空','表侧攻击','未知'])
        self.assertEqual(scene.own_main[1].attack,1900)

    def test_material_receipts_and_conditional_comparison(self):
        scene=self.scene()
        offers=review.offers(self.frame(49),self.reader,scene)
        magma=next(o for o in offers if o.key=='magma')
        self.assertEqual((magma.x,magma.y,magma.zone),(545,638,'extra'))
        first=review.inventory(self.frame(51),self.reader,scene,'brave')
        second=review.inventory(self.frame(53),self.reader,scene,'neos')
        self.assertTrue({'neos','scarab','mole'}<=first)
        self.assertIn('gardna',second)       # remained eligible after original Neos
        result=review.compare(scene,offers,first,second)
        self.assertEqual((result.magma_atk_with_alias,result.magma_atk_without_alias),(4600,4200))
        self.assertEqual((result.magma_two_hits_magma_first,result.magma_two_hits_brave_first),(5300,4900))
        self.assertEqual((result.magma_two_hits_no_alias_magma_first,
                          result.magma_two_hits_no_alias_brave_first),(4900,4500))
        self.assertEqual((result.brave_gardna_two_hits,result.brave_mole_two_hits),(4100,3900))
        self.assertEqual(result.current_planner_first,'brave')
        self.assertIsNone(review.compare(scene,(),first,second))
        self.assertIsNone(review.compare(scene,offers,first,second-{'gardna'}))

    def test_wrong_or_hidden_occupancy_and_missing_extra_are_not_offers(self):
        scene=self.scene()
        f=self.frame(46)
        f.paste((10,16,20),(781,242,846,322))
        self.reader.begin_frame()
        obscured=review.observe(f,self.reader,4)
        self.assertEqual(obscured.enemy_rear[1].state,'未知')
        self.assertFalse(obscured.armades_only())
        self.assertEqual(review.offers(self.frame(49),self.reader,obscured),())
        for bounds in ((781,242,846,322),(685,440,743,496),(789,520,837,536)):
            f=self.frame(49)
            f.paste((18,20,22),bounds)
            self.reader.begin_frame()
            self.assertEqual(review.offers(f,self.reader,scene),())
        f=self.frame(49)
        f.paste((17,19,21),(520,611,572,663))
        self.reader.begin_frame()
        self.assertNotIn('magma',{v.key for v in review.offers(f,self.reader,scene)})

    def test_missing_grave_badge_disqualifies_material_and_live_policy_is_unchanged(self):
        scene=self.scene()
        f=self.frame(51)
        f.paste((20,20,20),(613,791,631,809))  # Scarab's actual GY badge
        self.reader.begin_frame()
        self.assertNotIn('scarab',review.inventory(f,self.reader,scene,'brave'))
        g=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                        SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        j=g.turns=ui.Jaden(None,production_routes=True)
        g.stage='match'
        self.assertTrue(j.observe_deck(self.frame(1)))
        j.begin(4)
        j.summoned=j.position_checked=True
        j.fusion_source,j.fusion_type,j.fusion_turn='fusion','brave',2
        j.materials=['neos','gardna']
        for n,label in ((46,'选择手牌 · instant'),(47,'发动奇迹接触'),
                        (48,'跳过卡片展示'),(49,'选择融合怪兽 · brave')):
            self.assertEqual(g.step(self.frame(n),self.reader)[1],label)
