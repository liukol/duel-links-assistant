"""Replay the real Joey auto-placed Breaks without submitting any input."""
from copy import copy
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
import orb_duel as ui


@unittest.skipUnless(os.environ.get('JADEN_JOEY_DELAYED_BREAK_ARCHIVE'),'saved Joey Auto Break sequence')
class DelayedBreakArchive(unittest.TestCase):
    def setUp(self):
        from duel_assist import OCRReader
        self.reader=OCRReader()
        self.root=Path(os.environ['JADEN_JOEY_DELAYED_BREAK_ARCHIVE'])

    def read(self,n):
        self.reader.begin_frame()
        with Image.open(self.root/f'{n:03}.png') as src:return src.convert('RGB')

    def step(self,game,n,t):
        with patch.object(ui.time,'monotonic',return_value=t):
            command=game.step(self.read(n),self.reader)
        return command[1] if command else None

    def armed(self,turn):
        game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                          SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        j=game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(self.read(1)))
        j.begin(turn)
        j.position_checked=True
        j.fusion_turn=turn
        j.fusion_source='fusion'
        j.fusion_type='earth' if turn==2 else 'brave'
        # The frozen incident had not counted the first Break, so the
        # later independent T4 setup starts with zero software credit too.
        n=18 if turn==2 else 50
        self.assertEqual(self.step(game,n,100),'选择手牌 · trap')
        self.assertEqual(self.step(game,n+1,101),'盖放 · trap')
        self.assertIsNotNone(j.delayed_break_set)
        return game,j

    def released(self,turn):
        game,j=self.armed(turn)
        n=20 if turn==2 else 52
        # Only action-before frames were archived. Replay the actual
        # still-glowing frame for the two intermediate no-action polls.
        for t in (102,103):self.assertIsNone(self.step(game,n,t))
        self.assertEqual(self.step(game,n,104),'选择手牌 · gardna' if turn==2 else '打开阶段菜单')
        self.assertIsNone(j.pending_trap_hand_count)
        self.assertTrue(j.delayed_break_set.seen)
        self.assertEqual(j.trap_count,0)
        self.assertIn('trap',j.tried)
        return game,j

    def test_real_joey_archives_resume_without_another_set_command(self):
        for turn,n,lane,before,after in ((2,20,813,set(),{813}),
                                      (4,52,917,{813},{813,917})):
            with self.subTest(turn=turn):
                self.assertEqual(ui._backrow_backs(self.read(n)),before)
                self.assertEqual(ui._backrow_backs(self.read(n+2)),after)
                game,j=self.released(turn)
                self.assertEqual(self.step(game,n+1,105),'盖放 · gardna' if turn==2 else '进入战斗阶段')
                with self.assertLogs(level='INFO') as logs:
                    self.assertEqual(self.step(game,n+2,106),
                        '打开阶段菜单' if turn==2 else '选择己方怪兽 · ATK 3500')
                self.assertTrue(any(f'延迟核实 · 本回合第 1 张 槽 {lane}' in s for s in logs.output))
                self.assertEqual((j.trap_count,j.traps_this_turn,j.trap_set,j.set_turn['trap']),
                                 (1,1,True,turn))
                self.assertIsNone(j.delayed_break_set)
                self.assertIn('trap',j.tried)
                self.step(game,n+2,107)
                self.assertEqual(j.trap_count,1)

    def test_no_confirmation_on_a_missing_wrong_or_conflicting_witness(self):
        _,base=self.released(4)
        for kind in ('no-history','enemy-history','no-hand','same-hand','added-two',
                     'old-disappeared','other-set','wrong-lane','expired','next-turn'):
            with self.subTest(kind=kind):
                j=copy(base)
                j.delayed_break_set=copy(base.delayed_break_set)
                j.tried=base.tried.copy()
                j.set_turn=dict(base.set_turn)
                f=self.read(54)
                t,turn=106,4
                if kind=='no-history':
                    f.paste('black',(1180,800,1520,851))
                if kind=='enemy-history':
                    other=self.read(66)
                    box=(1186,803,1221,834)
                    f.paste(other.crop(box),box[:2])
                if kind=='added-two':
                    f.paste(f.crop((889,641,946,719)),(681,641))
                    self.assertEqual(ui._backrow_backs(f),{709,813,917})
                if kind=='old-disappeared':
                    f.paste('white',(784,641,842,719))
                    self.assertEqual(ui._backrow_backs(f),{917})
                if kind=='wrong-lane':j.trap_zone=709
                if kind=='expired':t=110
                if kind=='next-turn':j.observed_turn=5
                original=ui.line
                def conflict(frame,reader,box,*args):
                    if kind=='other-set' and box==(1243,808,1497,842):return '放置[月之书]'
                    return original(frame,reader,box,*args)
                hand=ui.card_matches(f,True)
                if kind=='no-hand':hand=[]
                if kind=='same-hand':hand.append(('trap',ui.px(815,905)))
                self.reader.begin_frame()
                with (patch.object(ui,'line',side_effect=conflict),
                      patch.object(ui,'card_matches',return_value=hand),
                      patch.object(ui.time,'monotonic',return_value=t)):
                    self.assertIsNone(j._observe_delayed_break(f,self.reader,'你战斗步骤',turn))
                self.assertEqual(j.trap_count,0)
                if kind in ('added-two','other-set','wrong-lane','expired','next-turn'):
                    self.assertIsNone(j.delayed_break_set)

    def test_moved_history_cannot_supply_the_original_witness(self):
        _,j=self.armed(2)
        self.assertFalse(j.delayed_break_set.seen)
        j.pending_trap_hand_count=None
        with patch.object(ui.time,'monotonic',return_value=106):
            self.assertIsNone(j._observe_delayed_break(self.read(22),self.reader,'你行动步骤',2))
        self.assertEqual(j.trap_count,0)

    def test_short_set_success_consumes_the_late_receipt_too(self):
        _,j=self.armed(4)
        f=self.read(54)
        self.assertTrue(j._settle_break(f,ui.card_matches(f,True)))
        self.assertEqual(j.trap_count,1)
        self.assertIsNone(j.delayed_break_set)
        with patch.object(ui.time,'monotonic',return_value=106):
            j._observe_delayed_break(f,self.reader,'你战斗步骤',4)
        self.assertEqual(j.trap_count,1)
