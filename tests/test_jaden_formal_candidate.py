import unittest
from unittest.mock import patch
from PIL import Image
import orb_duel as orb
from jaden_extra import BASE, ExtraBoard, order_extra


class FormalCandidateTests(unittest.TestCase):
    def test_actual_nine_and_standard_opening(self):
        self.assertEqual(sum(BASE.values()),9)
        self.assertEqual(BASE['brave'],3)
        self.assertEqual(order_extra('fusion',ExtraBoard())[0],'brave')

    def test_contact_bounce_and_no_false_fusion_legality(self):
        wall=ExtraBoard(turn=3,enemies=(3500,),allies=(1900,))
        self.assertEqual(order_extra('instant',wall)[0],'earth')
        self.assertNotIn('god',order_extra('instant',wall))
        self.assertNotIn('earth',order_extra('poly',wall))
        self.assertNotIn('rainbow',order_extra('poly',wall))
        self.assertNotIn('storm',order_extra('fusion',wall))

    def test_knight_clears_attackers_but_no_guess_through_backrow(self):
        self.assertEqual(order_extra('poly',ExtraBoard(turn=3,enemies=(1900,2300),confirmed_attack=True))[0],'knight')
        self.assertEqual(order_extra('poly',ExtraBoard(turn=3,enemies=(1900,2300),known_backrow=1))[0],'brave')

    def test_double_break_budgets_two_resources(self):
        self.assertIn(('set','trap'),orb.setup_backrow(['trap','gardna','alias'],set(),1,opening=True,slots_left=1))
        self.assertNotIn(('set','trap'),orb.setup_backrow(['trap','gardna','book'],set(),1,opening=True,slots_left=1))
        self.assertNotIn(('set','trap'),orb.setup_backrow(['trap','gardna','alias'],{'trap'},1,opening=True,slots_left=1))
        self.assertNotIn(('set','trap'),orb.setup_backrow(['trap','gardna','alias'],set(),2,opening=True,slots_left=1))

    def test_proactive_break_needs_actual_named_special_summon(self):
        self.assertIn('嵌合狂暴龙',orb.break_summon_threat('对手特殊召唤嵌合狂暴龙。'))
        for message in ('对手发动嵌合狂暴龙的效果','你特殊召唤嵌合狂暴龙','对手通常召唤次新宇侠','对手特殊召唤怪兽'):
            self.assertFalse(orb.break_summon_threat(message))

    def test_defensive_mole_requires_its_real_prompt(self):
        image=Image.new('RGB',(1626,971))
        offer='是否发动新空间人大地鼹鼠的效果？'
        with patch.object(orb,'line',return_value='对手伤害步骤'):
            self.assertTrue(orb.mole_defense_prompt(image,None,offer))
            self.assertFalse(orb.mole_defense_prompt(image,None,'对手发动新空间人大地鼹鼠的效果'))
            self.assertFalse(orb.mole_defense_prompt(image,None,'是否发动效果？'))
        with patch.object(orb,'line',return_value='对手行动步骤'):
            self.assertFalse(orb.mole_defense_prompt(image,None,offer))

    def test_simulated_defense_position_does_not_supply_lethal_damage(self):
        self.assertFalse(orb.break_summon_threat('对手进入结束阶段'))
        self.assertEqual(order_extra('instant',ExtraBoard(turn=3,enemies=(4000,),known_backrow=1))[0],'earth')
