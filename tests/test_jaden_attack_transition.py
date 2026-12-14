import unittest
from unittest.mock import Mock, patch

from PIL import Image
import orb_duel as orb


class AttackTransitionTests(unittest.TestCase):
    def setUp(self):
        self.j=orb.Jaden({})
        self.j.begin(4)
        self.j.state='battle'
        self.j.pending_attacker=(714,607)
        self.j.attacked.add(self.j.pending_attacker)
        self.j.planned_defender=(714,425)
        self.j.attack_power=3200
        self.frame=Image.new('RGB',(1626,971))
        self.reader=Mock()
        self.words={(584,232):'青眼双爆裂龙',(25,550):'青眼双爆裂龙',
                    (973,61):'回合4',(921,101):'你战斗步骤',(747,266):'ATK/3000',
                    (894,266):'DEF/2500',(586,425):'①：此卡不会因战斗被破坏。',
                    (1256,762):'攻击',(1216,805):'对手受到了200LP伤害'}

    def step(self,top='你战斗步骤',blue=None):
        def score(f,rect):
            return .95 if rect==blue else 0
        with (patch.object(orb,'blue_ratio',side_effect=score),
              patch.object(orb,'line',side_effect=lambda f,r,rect,*a:self.words.get(rect[:2],''))):
            return self.j.step(self.frame,self.reader,top,4)

    def test_settled_detail_is_dismissed_once_not_an_end_turn_command(self):
        self.assertEqual(self.step(),((.69,.5),'收起已结算的双爆详情'))
        self.assertIsNone(self.step())
        self.assertEqual(self.j.state,'battle')
        self.assertEqual(self.j.attacked,{(714,607)})
        self.j.begin(6)
        self.assertFalse(self.j.closed_wall_detail)

    def test_no_detail_dismissal_on_partial_evidence_or_an_active_action(self):
        for key in self.words:
            with self.subTest(key=key):
                original=self.words[key]
                self.words[key]=''
                self.assertIsNone(self.step())
                self.words[key]=original
        self.assertIsNone(self.step(top='对手战斗步骤'))
        for rect in ((500,540,1140,566),(681,876,944,926),(768,687,859,773)):
            self.assertIsNone(self.step(blue=rect))
        self.words[755,732]='攻击'
        self.assertIsNone(self.step())
        self.assertFalse(self.j.closed_wall_detail)
        self.j.state='attack_menu'
        self.assertEqual(self.step()[1],'发动攻击')

    def test_resolution_with_visible_stats_does_not_click_a_monster(self):
        self.words[584,232]=''
        for auto in (False,True):
            self.j.state='attack_target'
            self.j.auto_target=auto
            with (patch.object(orb,'region',return_value=[]),
                  patch.object(orb,'field_stats',return_value=[(3000,(714,425))])):
                self.assertIsNone(self.step())
            self.assertEqual(self.j.state,'battle')
            self.assertEqual(self.j.attacked,{(714,607)})

    def test_legal_grid_still_selects_and_confirms_damage_or_bounce(self):
        self.j.state='attack_target'
        target=orb.px(652,639)
        with (patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'blue_ratio',side_effect=[.9,.1]),
              patch.object(orb,'line',side_effect=['选择怪兽为攻击对象。','确认']),
              patch.object(orb,'target_slot',return_value=target)):
            self.assertEqual(self.j.modal(self.frame,self.reader),(target,'选择已核实攻击目标'))
        for life,bounce,expected in [(3400,False,'取消攻击 · 已确认战斗抗性'),
                                     (200,False,'确认选择'),(3400,True,'确认选择')]:
            self.j.bounce=bounce
            with (patch.object(orb,'phase_visible',return_value=True),
                  patch.object(orb,'blue_ratio',return_value=.9),
                  patch.object(orb,'line',side_effect=['选择怪兽为攻击对象。','确认','青眼双爆裂龙','ATK/3000','取消']),
                  patch.object(orb,'opponent_lp',return_value=life),
                  patch.object(orb,'field_stats',return_value=[(3000,(714,425))])):
                self.assertEqual(self.j.modal(self.frame,self.reader)[1],expected)
