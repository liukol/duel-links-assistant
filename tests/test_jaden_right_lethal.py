"""Rainy Bakura T4: spend nothing when a verified Brave can attempt lethal."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
import jaden_goal_gate as gate
import jaden_right_lethal as right
from jaden_shadow_replay import empty_lanes
import orb_duel as ui


@unittest.skipUnless(os.environ.get('JADEN_RAIN_DIRECT_ARCHIVE'),'saved rainy Bakura T4')
class RightDirectArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.root=Path(os.environ['JADEN_RAIN_DIRECT_ARCHIVE'])

    def frame(self,n):
        self.reader.begin_frame()
        with Image.open(self.root/f'{n:03}.png') as source:return source.convert('RGB')

    def game(self):
        game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                           SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        with patch.dict(os.environ,{'JADEN_FUSION_GOAL_LIVE':'1','JADEN_FUSION_ROUTES':'1'}):
            bot=game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(bot.observe_deck(self.frame(1)))
        bot.begin(4)
        bot.fusion_turn=2
        return game,bot

    def armed(self):
        game,bot=self.game()
        self.assertIsNone(game.step(self.frame(31),self.reader))
        first=bot.right_direct_sample
        self.assertIsNotNone(first)
        # Only one archive exposure before the old launch of Alius. The
        # controlled second scan is not a second naturally recorded frame.
        with patch.object(gate,'perf_counter',return_value=first.at+.25):
            self.assertEqual(game.step(self.frame(31),self.reader)[1],'打开阶段菜单')
        self.assertEqual(bot.direct_clear_offer[0],(4,'right-brave',800,((912,508),3200)))
        self.assertFalse(bot.summoned or bot.tried)
        return game,bot

    def menu_for_earlier_position(self):
        # #021 = native phase controls over Brave/Gardna on the same mat
        # while LP was 4000. The HUD crops are from the native later T4 menu
        # #045. This is an alternate-route control fixture, not actual play.
        f=self.frame(21)
        later=self.frame(45)
        for rect in ((474,112,621,206),(973,61,1050,103)):
            f.paste(later.crop(rect),rect)
        self.reader.begin_frame()
        return f

    def test_archived_before_alias_reaches_battle_and_does_not_repeat(self):
        game,bot=self.game()
        before=self.frame(31)
        self.assertEqual(empty_lanes(before),(True,True,True,True,False,True,True,False))
        self.assertFalse(ui.can_finish(before,self.reader))
        self.assertEqual(ui.board_load(before),(0,True))
        with patch.object(bot,'goal_live',False):
            self.assertEqual(game.step(before,self.reader)[1],'选择手牌 · alias')
        game,bot=self.armed()
        self.assertEqual(game.step(self.menu_for_earlier_position(),self.reader)[1],'进入战斗阶段')
        self.assertIsNone(game.step(self.menu_for_earlier_position(),self.reader))
        # This original B frame has changed ATK and an additional monster.
        # Proves only that the live combat scanner is now in charge.
        self.assertEqual(game.step(self.frame(46),self.reader)[1],'选择己方怪兽 · ATK 3300')
        self.assertIsNone(bot.direct_clear_offer)
        self.assertIsNone(bot.right_direct_reference)

    def test_native_phase_menu_with_same_actual_later_board(self):
        before=self.frame(44)
        key=right.direct_key(before,self.reader,4)
        self.assertEqual(key,(4,'right-brave',800,((912,508),3300)))
        self.assertTrue(right.battle_ready(before,self.frame(45),self.reader,key))

    def test_faces_down_dark_or_covered_slots_cannot_create_an_open_board(self):
        f=self.frame(31)
        right_lp=right.direct_key(f,self.reader,4)
        self.assertIsNotNone(right_lp)
        for x,y,w,h in ((880,245,57,74),(785,341,58,72),(684,437,61,61)):
            with self.subTest(lane=(x,y)):
                bad=f.copy()
                back=f.crop((781,641,847,730)).rotate(180).resize((w,h))
                bad.paste(back,(x,y))
                self.reader.begin_frame()
                self.assertIsNone(right.direct_key(bad,self.reader,4))
        for rect in ((880,250,934,320),(780,334,845,418),(880,420,949,490),
                     (867,242,945,257),(479,114,616,201)):
            with self.subTest(rect=rect):
                bad=f.copy()
                bad.paste((39,43,47),rect)
                self.reader.begin_frame()
                self.assertIsNone(right.direct_key(bad,self.reader,4))
        for n in (20,29,30,32,34,45,46,48):
            self.assertIsNone(right.direct_key(self.frame(n),self.reader,4))

    def test_stale_high_lp_changed_board_or_non_battle_control_does_not_advance(self):
        game,bot=self.armed()
        key,sent,_=bot.direct_clear_offer
        self.assertIsNone(game.step(self.frame(45),self.reader))  # Brave changed to 3300
        f=self.menu_for_earlier_position()
        high=self.frame(21)
        f.paste(high.crop((474,112,621,206)),(474,112,621,206))
        self.reader.begin_frame()
        self.assertIsNone(game.step(f,self.reader))
        for box in ((882,247,925,311),(682,443,744,489),(981,590,1147,713)):
            bad=self.menu_for_earlier_position()
            bad.paste((36,39,44),box)
            self.reader.begin_frame()
            self.assertIsNone(game.step(bad,self.reader))
        self.assertEqual(bot.direct_clear_offer,(key,sent,False))
        with patch.object(ui.time,'monotonic',return_value=sent+5.1):
            with self.assertRaisesRegex(RuntimeError,'未核实直击'):
                game.step(self.menu_for_earlier_position(),self.reader)
