import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np
from PIL import Image, ImageDraw

import orb_duel as orb
from jaden_features import FEATURES


class HalfMoleTests(unittest.TestCase):
    def setUp(self):
        self.reader=Mock()
        self.reader.boxes.return_value=[]
        self.frame=Image.new('RGB',(1626,971),(110,110,110))
        self.own=[(450,(813,607))]
        self.enemy=[(2600,(714,425))]
        draw=ImageDraw.Draw(self.frame)
        for x,top in ((714,334),(813,334),(912,334),(912,424)):
            draw.rectangle((x-30,top,x+30,top+82),outline=(180,180,180))
        self.art('mole')
        self.observed={(765,617):'150',(584,232):'新空间人大地鼠',
                       (752,266):'ATK/450',(899,266):'DEF/150',
                       (584,355):'动。将该对手怪兽和此卡放回持有者的手牌。',
                       (755,732):'攻击'}
        self.j=orb.Jaden({})
        self.j.begin(4)

    def art(self,name):
        a=cv2.resize(np.asarray(FEATURES[name],dtype=np.uint8),(52,52),
                     interpolation=cv2.INTER_CUBIC)
        self.frame.paste(Image.fromarray(a),(787,537))

    def step(self,phase='你战斗',hand=()):
        def read(frame,reader,rect,*args):
            return self.observed.get(rect[:2],'')
        def stats(frame,reader,enemy=False):
            return self.enemy if enemy else self.own
        # A busy floor generates two spurious occupied zones in board_load.
        with (patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'field_stats',side_effect=stats),
              patch.object(orb,'line',side_effect=read),
              patch.object(orb,'board_load',return_value=(2,True)),
              patch.object(orb,'opponent_lp',return_value=4000),
              patch.object(orb,'card_matches',return_value=hand)):
            return self.j.step(self.frame,self.reader,phase,4)

    def test_one_blocker_proven_empty_remaining_zones_then_named_attack(self):
        self.assertEqual(self.step(),(orb.px(813,560),'选择己方怪兽 · ATK 450'))
        self.assertEqual(self.j.planned_defender,(714,425))
        self.assertTrue(self.j.bounce and self.j.auto_target)
        self.assertFalse(self.j.attacked)
        self.assertEqual(self.step(),(orb.px(813,716),'发动攻击'))
        self.assertEqual(self.j.attacked,{(813,607)})

    def test_power_alone_never_identifies_the_card(self):
        self.art('gardna')
        self.assertEqual(self.step()[1],'打开阶段菜单')
        self.art('mole')
        self.observed[765,617]='300'
        self.assertEqual(self.step()[1],'打开阶段菜单')
        self.assertFalse(self.j.bounce)

    def test_unread_set_or_second_shared_zone_blocks_probe(self):
        for rect in ((768,347,858,405),(868,441,956,499)):
            with self.subTest(rect=rect):
                old=self.frame.copy()
                self.frame.paste((14,11,7),rect)
                self.assertEqual(self.step()[1],'打开阶段菜单')
                self.frame=old
        self.enemy.append((1300,(813,329)))
        self.assertEqual(self.step()[1],'打开阶段菜单')
        self.enemy.pop()
        with patch.object(orb,'enemy_defenders',return_value=[(700,(813,329))]):
            self.assertEqual(self.step()[1],'打开阶段菜单')

    def test_menu_requires_identity_stats_effect_and_attack_button(self):
        for coord,bad in (((584,232),'新空间人大地新宇侠'),((752,266),'ATK/900'),
                          ((899,266),'DEF/300'),((584,355),'只将此卡放回持有者的手牌'),
                          ((755,732),'直接攻击'),((755,732),'')):
            with self.subTest(coord=coord,bad=bad):
                self.j.begin(4)
                self.assertIn('450',self.step()[1])
                self.j.action_time=0
                with patch.dict(self.observed,{coord:bad}):
                    self.assertNotEqual(self.step()[1],'发动攻击')
                self.assertFalse(self.j.attacked)

    def test_board_change_cancels_a_halved_mole_replay(self):
        self.step()
        self.step()
        with (patch.object(orb,'phase_visible',return_value=False),
              patch.object(orb,'blue_ratio',return_value=.95),
              patch.object(orb,'line',side_effect=['确认','发生倒回,继续攻击吗?'])):
            self.assertEqual(self.j.modal(self.frame,self.reader)[1],'倒回取消攻击')
            self.assertFalse(self.j.bounce)

    def test_grand_neos_probe_skips_only_proven_empty_field(self):
        self.own=[(2500,(714,508))]
        self.enemy=[]
        self.j.fusion_type='earth'
        self.assertNotEqual(self.step('你行动')[1],'检查大地新宇侠效果')
        self.j.begin(4)
        self.frame.paste((15,10,10),(768,347,858,405))
        self.assertEqual(self.step('你行动')[1],'检查大地新宇侠效果')
