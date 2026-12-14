import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image
import orb_duel as orb
from jaden_sim import battle,run


class GradeZeroTests(unittest.TestCase):
    def setUp(self):
        self.frame=Image.new('RGB',(1626,971))

    def test_take_a_real_lethal_instead_of_spending_a_small_attack(self):
        # Only one enemy can be beaten. The 3500 must punch the weak enemy now.
        self.assertEqual(battle([1900,3500],[1200,4500],False),(1,700))
        self.assertEqual(battle([1900,3500],[1200,4500],True),(1,2300))
        j=orb.Jaden({})
        def stats(_,__,enemy=False):
            if enemy:return [(1200,(714,329)),(4500,(813,329))]
            return [(1900,(714,607)),(3500,(813,607))]
        with patch.object(orb,'field_stats',side_effect=stats),patch.object(orb,'phase_visible',return_value=True):
            self.assertIn('3500',j.step(self.frame,None,'你战斗',2)[1])
            self.assertEqual(j.planned_defender,(714,329))

    def test_false_finish_into_wall_no_longer_skips_fusion(self):
        def stats(_,__,enemy=False):
            return [(4500,(714,329))] if enemy else [(3200,(714,607)),(1900,(813,607))]
        j=orb.Jaden({})
        with (patch.object(orb,'field_stats',side_effect=stats),
              patch.object(orb,'board_load',return_value=(1,False)),
              patch.object(orb,'opponent_lp',return_value=800),
              patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'card_matches',return_value=[('fusion',(.5,.9))]),
              patch.object(orb,'line',return_value='')):
            self.assertFalse(orb.can_finish(self.frame,Mock()))
            self.assertIn('fusion',j.step(self.frame,Mock(),'你行动',2)[1])
            self.assertTrue(j.prefer_earth)
        self.assertTrue(orb.enough_damage([3200,1900],800,1,False))

    def test_grand_neos_prioritised_only_when_legal_menu_offers_it(self):
        for offers,expected in [(['brave','earth'],'earth'),(['brave'],'brave')]:
            j=orb.Jaden({})
            j.begin(3)
            j.prefer_earth=True
            j.fusion_source='fusion'
            with (patch.object(orb,'phase_visible',return_value=True),
                  patch.object(orb,'card_side',return_value='own'),
                  patch.object(orb,'blue_ratio',side_effect=[.9,.1]),
                  patch.object(orb,'line',side_effect=['选择融合怪兽','确认','7']),
                  patch.object(orb,'card_matches',return_value=[(k,orb.px(545+107*i,639)) for i,k in enumerate(offers)])):
                self.assertIn(expected,j.modal(self.frame,None)[1])

    def test_dont_click_first_portrait_when_target_is_unverified(self):
        j=orb.Jaden({})
        j.begin(2)
        j.state='attack_target'
        j.attack_power=2500
        self.frame.paste((100,0,200),(516,600,570,660))
        with (patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'blue_ratio',side_effect=[.9,.1]),
              patch.object(orb,'line',side_effect=['选择攻击对象','确认','']),
              patch.object(orb,'target_slot',return_value=None),
              patch.object(orb,'legal_enemy_slots',return_value=[(545,639),(652,639)])):
            self.assertIsNone(j.modal(self.frame,None))

    def test_blackwing_wall_isnt_confirmed_and_mole_still_can_attack(self):
        for bounce,expected in [(False,'取消攻击 · 已确认战斗抗性'),(True,'确认选择')]:
            j=orb.Jaden({})
            j.begin(2)
            j.bounce=bounce
            lines=['选择攻击对象','确认']+([] if bounce else ['Blackwing - Armor Master','取消'])
            with (patch.object(orb,'phase_visible',return_value=True),
                  patch.object(orb,'blue_ratio',return_value=.9),patch.object(orb,'line',side_effect=lines)):
                self.assertEqual(j.modal(self.frame,None)[1],expected)

    def test_zane_named_multihit_prefers_removal_not_single_negate(self):
        title='对手的嵌合狂暴龙宣告攻击'
        j=orb.Jaden({})
        with (patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'blue_ratio',return_value=.9),
              patch.object(orb,'line',side_effect=[title,'发动效果']),
              patch.object(orb,'card_matches',return_value=[('gardna',(.33,.66)),('trap',(.4,.66))]),
              patch.object(orb,'card_side',return_value='own')):
            self.assertEqual(j.modal(self.frame,None)[1],'选择雷破')
        self.assertEqual(orb.named_response_order('对手宣告攻击')[0],'gardna')

    def test_zane_cyber_end_piercing_is_not_multiple_attacks(self):
        for name in ('电子终结龙','電子終極龍','Cyber End Dragon'):
            self.assertEqual(orb.named_response_order(name),('gardna','trap'))
        self.assertEqual(orb.named_response_order('電子雙生龍'),('trap','gardna'))
        title='对手的电子终结龙宣告攻击'
        for keys,expected in (
            (('gardna','trap'),'选择死灵守卫者'),
            (('gardna','trap','book'),'选择月之书'),
            (('trap',),'选择雷破'),
        ):
            j=orb.Jaden({})
            with (patch.object(orb,'phase_visible',return_value=True),
                  patch.object(orb,'blue_ratio',return_value=.9),
                  patch.object(orb,'line',side_effect=[title,'发动效果']),
                  patch.object(orb,'card_matches',return_value=[
                      (k,(.33+i*.07,.66)) for i,k in enumerate(keys)]),
                  patch.object(orb,'card_side',return_value='own'),
                  patch.object(orb,'field_stats',side_effect=[[(4000,(714,329))],[]])):
                self.assertEqual(j.modal(self.frame,None)[1],expected)

    def test_moon_book_needs_follow_up(self):
        with (patch.object(orb,'field_stats',side_effect=[[(3000,(714,329))],[]])):
            self.assertIsNone(orb.support_choice(self.frame,None,{'book'},2))

    def test_old_log_repeated_animation_uses_panel_not_just_click(self):
        session=orb.OrbSession(Path('.'),{},Mock(),0)
        cmd=(.5,.49),'跳过卡片展示'
        for tone in (0,48,96,144,192,240):
            self.frame.paste((tone,tone,tone),(605,300,1020,810))
            self.assertTrue(session.register_action(self.frame,*cmd))
        self.assertTrue(all(session.register_action(self.frame,*cmd) for _ in range(3)))
        self.assertFalse(session.register_action(self.frame,*cmd))
        other=(.5,.6),'确认选择'
        self.assertTrue(all(session.register_action(self.frame,*other) for _ in range(4)))
        with self.assertRaisesRegex(RuntimeError,'未响应'):
            session.register_action(self.frame,*other)

    def test_simulation_is_reproducible_and_avoids_false_skips(self):
        result=run(seed=613,cases=300)
        self.assertGreater(result['old','false_skip'],0)
        self.assertEqual(result['new','false_skip'],0)
        self.assertGreaterEqual(result['new','battle_lethal'],result['old','battle_lethal'])
