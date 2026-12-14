import unittest
from unittest.mock import patch

from PIL import Image

import orb_duel as orb


class BreakLandingTests(unittest.TestCase):
    def setUp(self):
        self.frame=Image.new('RGB',(1626,971),'gray')
        self.j=orb.Jaden({})
        self.j.begin(1)
        self.j.summoned=True
        self.menu={(584,232,728,268):'雷破',(759,730,870,780):'放置'}
        self.enterContext(patch.object(orb,'line',side_effect=lambda f,r,b,*_:self.menu.get(b,'')))
        self.enterContext(patch.object(orb,'phase_visible',return_value=True))
        self.enterContext(patch.object(orb,'phase_button',return_value=((.68,.65),'打开阶段菜单')))

    def step(self,*names):
        hand=[(k,orb.px(665+70*i,912)) for i,k in enumerate(names)]
        with patch.object(orb,'card_matches',return_value=hand):
            return self.j.step(self.frame,None,'你行动',1)

    def set_break(self,*names):
        self.assertEqual(self.step(*names)[1],'选择手牌 · trap')
        self.assertEqual(self.step(),(orb.px(811,715),'盖放 · trap'))

    def place(self,x):
        zone=(orb.px(x,680),'选择高亮空位')
        with (patch.object(orb,'phase_visible',return_value=False),
              patch.object(orb,'blue_ratio',return_value=0),
              patch.object(orb,'placement',return_value=zone)):
            self.assertEqual(self.j.modal(self.frame,None),zone)

    def back(self,x):
        self.frame.paste('black',(x-29,641,x+29,719))
        for edge in (x-29,x+22):
            self.frame.paste((170,95,30),(edge,641,edge+7,719))

    def accounting(self,count):
        self.assertEqual((self.j.trap_count,self.j.traps_this_turn,self.j.trap_set),
                         (count,count,bool(count)))
        self.assertEqual(self.j.set_turn,{'trap':1} if count else {})

    def test_two_affordable_copies_count_once_each_only_after_landing(self):
        self.set_break('trap','trap','gardna','gardna')
        self.accounting(0)
        self.place(813)
        self.accounting(0)
        self.frame.paste('white',(784,641,842,719))
        self.assertIsNone(self.step())  # an unrecognised hand is not an empty hand
        self.accounting(0)
        self.assertEqual(self.step('trap','gardna','gardna')[1],'选择手牌 · trap')
        self.accounting(1)
        self.back(813)
        self.assertEqual(self.step()[1],'盖放 · trap')
        self.place(709)
        self.accounting(1)
        self.back(709)
        self.assertEqual(self.step('gardna','gardna')[1],'打开阶段菜单')
        self.accounting(2)
        self.assertEqual(self.j.verified_discard_budget,2)

    def test_cancel_and_transient_hand_miss_do_not_create_a_trap(self):
        self.back(813)  # pre-existing set card is not a new landing
        self.set_break('trap','gardna')
        self.assertIsNone(self.step('gardna'))
        self.back(709)
        self.assertIsNone(self.step('trap','gardna'))
        self.assertEqual(self.step('trap','gardna')[1],'打开阶段菜单')
        self.assertIsNone(self.j.pending_trap_hand_count)
        self.accounting(0)

    def test_auto_placement_with_another_card_newly_visible(self):
        self.set_break('trap','neos')
        self.back(813)
        self.step('neos','instant')
        self.accounting(1)

    def test_side_dialogue_and_other_lane_cannot_verify_the_selected_slot(self):
        self.set_break('trap','gardna')
        self.place(917)
        self.frame.paste('white',(888,641,946,719))
        self.back(813)
        self.assertIsNone(self.step('gardna'))
        self.accounting(0)
        self.back(917)
        self.step('gardna')
        self.accounting(1)

    def test_wrong_menu_and_turn_reset_do_not_carry_pending_break_over(self):
        self.menu[584,232,728,268]='月之书'
        self.assertEqual(self.step('trap','gardna')[1],'选择手牌 · trap')
        self.assertEqual(self.step()[1],'收起卡片')
        self.assertIsNone(self.j.pending_trap_hand_count)
        self.accounting(0)
        self.j.begin(1)
        self.menu[584,232,728,268]='雷破'
        self.set_break('trap','gardna')
        self.j.begin(3)
        self.assertIsNone(self.j.pending_trap_hand_count)
        self.accounting(0)
