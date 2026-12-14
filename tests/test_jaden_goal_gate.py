"""Synthetic gates. Real frame exercises run separately on private archives."""
from contextlib import ExitStack
from dataclasses import replace
import os
import unittest
from unittest.mock import patch

from PIL import Image

import jaden_goal_gate as gate
from jaden_shadow import Card, Foe, Stamp, View
import orb_duel as duel


def clear():
    return View(Stamp('current',10,1),'own_main',(
        Card('B','field',0,'brave',3200),Card('M','field',1,'mole',900),
        Card('I','hand',0,'instant')),life=3200,enemy_lanes_known=True,clear_backrow=True)


class GoalGate(unittest.TestCase):
    def setUp(self):
        self.hand=[('instant',(.42,.93))]
        self.im=Image.new('RGB',(1626,971))
        self.stack=ExitStack()
        self.addCleanup(self.stack.close)
        self.mock=self.stack.enter_context
        self.mock(patch.object(gate,'perf_counter',side_effect=[100+i*.2 for i in range(40)]))
        self.lanes=self.mock(patch.object(gate,'empty_lanes',return_value=(True,)*8))
        self.view=self.mock(patch.object(gate,'read_view',return_value=clear()))

    def ask(self,previous=None,frame=None):
        return gate.probe(frame or self.im.copy(),object(),10,'instant',self.hand,previous)

    def test_two_distinct_observations_and_no_retry_loop(self):
        status,sample,reason=self.ask()
        self.assertEqual(status,'verify')
        self.assertIn('非保证斩杀',reason)
        self.assertEqual(self.ask(sample)[0],'preserve')
        self.assertEqual(self.ask(sample,sample.frame)[:2],('fallback',None))
        self.assertEqual(self.ask(replace(sample,at=sample.at-5))[:2],('fallback',None))
        self.view.return_value=replace(clear(),life=3000)
        self.assertEqual(self.ask(sample)[:2],('fallback',None))
        self.view.return_value=replace(clear(),cards=clear().cards[:2]+(Card('I','hand',2,'instant'),))
        self.assertEqual(self.ask(sample)[:2],('fallback',None))

    def test_chain_wrong_phase_enemy_wall_and_unknown_backrow_never_qualify(self):
        for change in [dict(phase='selection'),dict(phase='chain'),dict(phase='settling'),
                       dict(stamp=Stamp('current',9,1)),dict(life=4200),dict(life=None),
                       dict(enemies=(Foe(0),)),dict(enemy_lanes_known=False),
                       dict(clear_backrow=False),dict(clear_backrow=None)]:
            self.view.return_value=replace(clear(),**change)
            self.assertEqual(self.ask()[0],'fallback')
        self.view.return_value=clear()
        self.view.reset_mock()
        for i in range(8):
            self.lanes.return_value=tuple(j!=i for j in range(8))
            self.assertEqual(self.ask()[0],'fallback')
        self.view.assert_not_called()

    def test_actual_set_slot_hypothesis_not_a_guarantee_and_cyclone_has_priority(self):
        self.lanes.return_value=(True,)*6+(False,True)
        self.mock(patch.object(gate,'_backs',return_value=(1,)))
        self.view.return_value=replace(clear(),clear_backrow=False)
        status,sample,reason=self.ask()
        self.assertEqual(status,'verify')
        self.assertIn('干扰风险',reason)
        self.assertNotIn('三后为空',reason)
        self.assertEqual(self.ask(sample)[0],'preserve')
        self.hand.append(('cyclone',(.45,.93)))
        self.assertEqual(self.ask(sample)[0],'fallback')

    def engine(self,flag):
        with patch.dict(os.environ,JADEN_FUSION_GOAL_LIVE=flag):
            bot=duel.Jaden(None)
        bot.begin(10)
        bot.summoned=True
        bot.position_checked=True
        for name,value in dict(phase_visible=True,card_matches=self.hand,field_stats=[],
                               board_load=(3,True),can_finish=False).items():
            self.mock(patch.object(duel,name,return_value=value))
        self.phase=self.mock(patch.object(duel,'phase_button',return_value=((.68,.64),'打开阶段菜单')))
        return bot

    def tick(self,bot):
        return bot.step(self.im.copy(),object(),'你行动步骤',10)

    def test_flag_off_keeps_the_legacy_hand_choice(self):
        bot=self.engine('0')
        self.assertEqual(self.tick(bot)[1],'选择手牌 · instant')
        self.view.assert_not_called()

    def test_live_changes_action_not_just_log_and_never_marks_spell_tried(self):
        bot=self.engine('1')
        with self.assertLogs(level='INFO') as log:
            self.assertIsNone(self.tick(bot))
            self.assertEqual(self.tick(bot)[1],'打开阶段菜单')
            self.assertTrue(bot.goal_preserved)
            self.assertFalse(bot.tried)
            self.assertIsNone(bot.fusion_source)
            self.phase.return_value=((.666,.668),'进入战斗阶段')
            self.assertEqual(self.tick(bot)[1],'进入战斗阶段')
            self.assertIsNone(bot.step(self.im.copy(),object(),'你战斗步骤',10))
            self.assertFalse(bot.goal_preserved)
        for event in ['verify','preserve','battle']:
            self.assertEqual(sum('fusion-goal: '+event in v for v in log.output),1)

    def test_modal_breaks_the_pair_and_pending_actions_stay_out_of_gate(self):
        bot=self.engine('1')
        self.assertIsNone(self.tick(bot))
        bot.fusion_pick=('pending',)
        with patch.object(duel,'blue_ratio',return_value=.9),patch.object(
                bot,'_confirm_fusion_pick',return_value=('owned','确认选择')):
            self.assertEqual(bot.modal(self.im,object()),('owned','确认选择'))
        self.assertIsNone(bot.goal_sample)
        bot.fusion_pick=None
        self.assertIsNone(self.tick(bot))
        bot.begin(11)
        self.assertIsNone(bot.goal_sample)
        self.assertFalse(bot.goal_preserved)
