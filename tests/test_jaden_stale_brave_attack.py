"""Missing second material receipt and later real attack: rounds 4 and 6."""
from copy import copy
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
import orb_duel as ui


class StaleBraveStateTests(unittest.TestCase):
    def test_new_turn_clears_the_bridge(self):
        j=ui.Jaden(None)
        j.begin(4)
        j.brave_proof=('neos',4,'fusion')
        j.brave_right_bridge=('issued',4,3400)
        j.begin(5)
        self.assertIsNone(j.brave_right_bridge)
        self.assertIsNone(j.brave_proof)


@unittest.skipUnless(os.environ.get('JADEN_STALE_BRAVE_ATTACK_ARCHIVE'),'saved #18 attack archive')
class StaleBraveAttackArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.root=Path(os.environ['JADEN_STALE_BRAVE_ATTACK_ARCHIVE'])

    def frame(self,n):
        self.reader.begin_frame()
        stem=f'{n:03d}' if isinstance(n,int) else n
        with Image.open(self.root/(stem+'.png')) as src:return src.convert('RGB')

    def replay(self,turn,skip_pose=False):
        g=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                        SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        g.stage='match'
        j=g.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(self.frame(1)))
        j.begin(turn)
        j.summoned=j.position_checked=True
        j.fusion_source='poly' if turn==4 else 'fusion'
        if turn==6:
            j.fusion_turn=4
            j.materials=['neos']
            j.fusion_type='brave'
        start,power,material_wait=(61,3400,'wait-6') if turn==4 else (91,3600,'wait-8')
        expected=('选择手牌 · fusion','发动新宇结合','跳过决斗对白','跳过卡片展示',
                  '不追加连锁','选择融合怪兽 · brave','确认选择','选择融合素材 · neos','确认选择',
                  '选择攻击表示','确认攻击表示','跳过决斗对白','选择手牌 · book','盖放 · book',
                  '跳过决斗对白','打开阶段菜单','进入战斗阶段',f'选择己方怪兽 · ATK {power}','发动攻击')
        for i,(n,label) in enumerate(zip(range(start,start+len(expected)),expected)):
            if i==9:
                proof=('neos',turn,'fusion')
                self.assertEqual(j.brave_proof,proof)
                self.assertIsNone(g.step(self.frame(material_wait),self.reader))
                self.assertEqual(j.brave_proof,proof)
                if skip_pose:continue
            action=g.step(self.frame(n),self.reader)
            self.assertEqual(action[1],label,n)
            if i in (12,17):
                self.assertEqual(j.brave_proof,('neos',turn,'fusion'))
        self.assertEqual(j.pending_attacker,(912,508))
        if skip_pose:
            self.assertEqual(j.brave_right_bridge,('cast',turn,j.brave_right_bridge[2]))
        else:
            self.assertEqual(j.brave_right_bridge,('issued',turn,power))
        return g,j

    def test_t4_and_t6_both_real_wait_images_resume_ordinary_attack(self):
        for turn,names in ((4,('wait-7','wait-7-after-079')),(6,('wait-9','wait-9-after-109'))):
            g,issued=self.replay(turn)
            for stem in names:
                with self.subTest(turn=turn,frame=stem):
                    j=g.turns=copy(issued)
                    f=self.frame(stem)
                    self.assertEqual(ui.legal_enemy_slots(f),[(545,639),(652,639)])
                    self.assertEqual(j.planned_defender,(714,425))
                    choice=g.step(f,self.reader)
                    self.assertEqual(choice[0],ui.px(545,639))
                    self.assertIsNone(j.brave_proof)
                    self.assertIsNone(j.brave_right_bridge)
                    self.assertEqual(j.materials,['neos'])  # no invented second receipt

    def test_without_actual_pose_selection_do_not_adopt_a_completed_fusion(self):
        g,j=self.replay(4,skip_pose=True)
        self.assertIsNone(g.step(self.frame('wait-7'),self.reader))
        self.assertEqual(j.brave_proof,('neos',4,'fusion'))

    def test_wrong_art_history_picker_or_own_lane_still_refuse(self):
        g,issued=self.replay(4)
        for name,rect in (('art',(884,442,940,494)),('summon history',(1326,713,1603,734)),
                          ('picker heading',(482,538,685,570)),('sword',(870,411,898,437))):
            with self.subTest(witness=name):
                j=g.turns=copy(issued)
                f=self.frame('wait-7')
                f.paste((15,15,15),rect)
                self.reader.begin_frame()
                self.assertIsNone(g.step(f,self.reader))
                self.assertEqual(j.brave_proof,('neos',4,'fusion'))
        j=g.turns=copy(issued)
        with patch.object(j,'pending_attacker',(714,607)):
            self.assertIsNone(g.step(self.frame('wait-7'),self.reader))
            self.assertEqual(j.brave_proof,('neos',4,'fusion'))
        for n in (73,'wait-6'):
            self.assertFalse(j._brave_attack_completed(self.frame(n),self.reader))
