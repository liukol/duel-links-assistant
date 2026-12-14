import unittest
from unittest.mock import patch
from PIL import Image
import orb_duel as orb


class CycloneSafetyTests(unittest.TestCase):
    def setUp(self):
        self.f=Image.new('RGB',(1626,971),'gray')
        self.j=orb.Jaden({})
        self.j.begin(4)
        self.j.summoned=True
        self.j.position_checked=True
        self.j.fusion_turn=4

    def cover(self,x,y):
        self.f.paste('black',(x-26,y-37,x+26,y+38))
        for edge in (x-26,x+19):
            self.f.paste((190,102,31),(edge,y-37,edge+7,y+38))

    def first(self):
        hand=[('cyclone',orb.px(728,905)),('trap',orb.px(815,905))]
        with (patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'can_finish',return_value=False),
              patch.object(orb,'field_stats',return_value=[]),
              patch.object(orb,'card_matches',return_value=hand),
              patch.object(orb,'board_load',return_value=(3,True)),
              patch.object(orb,'phase_button',return_value=(None,'结束回合'))):
            return self.j.step(self.f,None,'你行动步骤',4)

    def rails(self,x,color):
        for dx in (-37,37):
            self.f.paste(color,(x+dx-1,611,x+dx+2,669))

    def modal(self,ready=True):
        with (patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'blue_ratio',side_effect=[.9,.9 if ready else .1]),
              patch.object(orb,'line',side_effect=['选择卡并将其破坏。','确认',''])):
            return self.j.modal(self.f,None)

    def test_own_break_and_opponent_set_monster_are_not_enemy_backrow(self):
        self.cover(813,680)
        self.cover(813,378)
        self.j.trap_set=True
        self.j.trap_count=1
        self.assertFalse(orb.enemy_backrow_visible(self.f))
        self.assertEqual(self.first()[1],'结束回合')
        self.j.state='hand'
        self.j.target=('support','cyclone')
        with patch.object(orb,'line',side_effect=['发动效果','气旋']):
            self.assertEqual(self.j.step(self.f,None,'你行动步骤',4)[1],'收起卡片')
        self.assertIsNone(self.j.effect)

    def test_keep_cyclone_as_break_cost_when_enemy_row_empty(self):
        self.assertEqual(self.first()[1],'选择手牌 · trap')

    def test_only_recheck_same_selected_red_target_before_confirming(self):
        self.cover(813,282)
        self.assertEqual(self.first()[1],'选择手牌 · cyclone')
        with patch.object(orb,'line',side_effect=['发动效果','气旋']):
            self.assertEqual(self.j.step(self.f,None,'你行动步骤',4)[1],'发动旋风')
        self.rails(545,(173,3,3))
        self.assertEqual(self.modal(False)[0],orb.px(545,639))
        self.assertIsNone(self.modal())  # red but not selected
        self.rails(652,(185,42,3))
        self.assertIsNone(self.modal())  # selection moved to a different cell
        self.rails(652,(173,3,3))
        self.rails(545,(25,80,210))
        self.assertIsNone(self.modal())  # target now belongs to us
        self.rails(545,(185,42,3))
        self.f.paste('white',(525,619,565,659))
        self.assertIsNone(self.modal())  # another portrait replaced the target
        self.f.paste('gray',(525,619,565,659))
        self.assertEqual(self.modal()[1],'确认干扰目标')
        self.assertIsNone(self.modal())  # stale duplicate

    def test_blue_confirmation_without_tracking_is_never_sufficient(self):
        for effect in ('cyclone',None):
            for color in ((25,80,210),(185,42,3)):
                self.j.effect=effect
                self.rails(545,color)
                self.assertIsNone(self.modal())


class ForcedCycloneRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.f=Image.new('RGB',(1626,971))
        self.j=orb.Jaden({})
        self.j.begin(6)
        self.j.effect='cyclone'
        self.j.trap_count=1
        self.j.trap_set=True
        self.f.paste((46,170,239),(499,668,518,679))
        for edge in (508,582):
            self.f.paste((109,137,108),(edge-1,611,edge+2,669))
        self.labels={(482,538):'选择卡并将其破坏。',(745,882):'确认',
                     (973,61):'回合6',(921,101):'你行动步骤',
                     (1244,715):'放置[雷破]',(1243,811):'发动[气旋]',
                     (584,232):'雷破',(25,550):'雷破'}
        self.enabled=True
        self.enterContext(patch.object(orb,'phase_visible',return_value=True))
        self.enterContext(patch.object(orb,'blue_ratio',side_effect=lambda f,b:
                              .1 if b==(681,876,944,926) and not self.enabled else .9))
        self.enterContext(patch.object(orb,'line',side_effect=lambda f,r,b,*a:self.labels.get(b[:2],'')))
        self.enterContext(patch.object(orb,'card_matches',return_value=[('trap',orb.px(546,639))]))

    def modal(self):
        return self.j.modal(self.f,None)

    def test_only_already_active_same_turn_and_exact_log_name(self):
        for effect in (None,'book','trap','earth','unknown'):
            self.j.effect=effect
            self.assertIsNone(self.modal())
        self.j.effect='cyclone'
        for key in ((973,61),(1244,715),(1243,811),(25,550),(584,232)):
            old=self.labels.pop(key)
            self.assertIsNone(self.modal())
            self.labels[key]=old
        self.assertEqual(self.modal()[1],'气旋已发动无可取消 · 确认唯一己方盖牌')
        self.assertFalse(self.j.trap_set)
        self.assertIsNone(self.modal())

    def test_cancel_first_and_never_assume_an_unread_control_is_blank(self):
        self.f.paste('blue',(490,914,530,937))
        self.assertIsNone(self.modal())
        self.labels[482,903]='取消'
        self.assertEqual(self.modal()[1],'取消未核实的气旋目标')
        self.assertTrue(self.j.trap_set)

    def test_enemy_red_target_beats_own_and_unknown_second_slot_blocks(self):
        self.f.paste('white',(640,621,658,653))
        self.assertIsNone(self.modal())
        for edge in (615,689):
            self.f.paste((173,3,3),(edge-1,611,edge+2,669))
        self.assertEqual(self.modal(),(orb.px(652,639),'选择对手卡片'))
        self.assertTrue(self.j.trap_set)
        self.assertIsNone(self.modal())

    def test_unselected_own_card_must_be_highlighted_and_verified_before_confirm(self):
        self.enabled=False
        for edge in (508,582):
            self.f.paste((15,77,200),(edge-1,611,edge+2,669))
        self.assertEqual(self.modal()[0],orb.px(545,639))
        self.assertIsNone(self.modal())
        self.enabled=True
        self.assertIsNone(self.modal())
        for edge in (508,582):
            self.f.paste((109,137,108),(edge-1,611,edge+2,669))
        self.f.paste('black',(499,668,518,679))
        self.assertIsNone(self.modal())
        self.f.paste((46,170,239),(499,668,518,679))
        self.assertEqual(self.modal()[0],orb.px(811,901))
