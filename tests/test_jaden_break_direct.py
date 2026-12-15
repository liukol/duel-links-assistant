"""Verify direct-attack evidence and Break's paid target using RGB frames only."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

import orb_duel as ui


def session(turn):
    game = ui.OrbSession(None, {'deck': {'manual_profile': None}},
                         SimpleNamespace(stop_requested=False, on_task=lambda *_: None), 0)
    game.stage = 'match'
    bot = game.turns = ui.Jaden(None, production_routes=True)
    bot.begin(turn)
    bot.observed_turn = turn+1
    bot.set_turn['book'] = turn
    if turn == 2:
        bot.set_turn['trap'] = turn
        bot.trap_count = 1
        bot.trap_set = True
    return game


def rails(frame, x, selected=False, own=False):
    color = (9, 51, 185) if own else (186, 47, 3) if selected else (173, 3, 3)
    for edge in (x-37, x+37):
        frame.paste(color, (edge-1, 610, edge+2, 668))


class PaidBreak(unittest.TestCase):
    def setUp(self):
        self.f = Image.new('RGB', (1626, 971), (60, 60, 60))
        self.j = session(2).turns
        self.j.effect = 'trap'
        self.j.discard = False
        self.lane = (714, 425)
        self.f.paste((150, 30, 95), (697, 475, 731, 497))
        self.j.direct_break = (3, self.lane, ui._attack_strip(self.f,self.lane))
        self.words = {(973,61,1050,103): '回合3', (921,101,1067,127): '对手战斗步骤',
                      (482,538,881,570): '选择卡并将其破坏。', (482,538,642,570): '选择卡并将其破坏。',
                      (745,882,883,927): '确认'}
        self.f.paste((5, 108, 225), (500, 540, 1140, 566))
        self.enterContext(patch.object(ui,'phase_visible',return_value=True))
        self.enterContext(patch.object(ui,'line',side_effect=lambda f,r,box,*a:self.words.get(box,'')))
        self.slot = self.enterContext(patch.object(ui,'target_slot',return_value=ui.px(652,639)))
        rails(self.f,545,own=True)
        rails(self.f,652)
        rails(self.f,759)

    def ready(self):
        self.f.paste((8,100,220),(681,876,944,926))

    def test_not_a_new_opening_cost_or_a_free_confirm(self):
        self.assertEqual(ui.setup_backrow(['book','trap','fusion'],set(),False,opening=True),
                         [('set','book')])
        self.assertEqual(ui.safe_break_costs(['fusion']),0)
        self.ready()
        rails(self.f,652,True)
        with self.assertLogs(level='WARNING'):
            self.assertIsNone(self.j.modal(self.f,None))  # no pick before this blue button
        self.j.begin(4)
        self.assertIsNone(self.j.direct_break)
        self.assertIsNone(self.j.effect)
        self.assertFalse(self.j.discard)

    def test_no_second_target_when_attacker_is_missing_or_ours(self):
        with self.assertLogs(level='WARNING') as warnings:
            for pos in (ui.px(545,639),None):
                self.slot.return_value=pos
                self.assertIsNone(self.j.modal(self.f,None))
            self.assertIsNone(self.j.panel_pick)
            self.assertEqual(len(warnings.output),1)
        self.words[482,903,542,945]='取消'
        self.assertEqual(self.j.modal(self.f,None)[0],ui.px(515,927))
        self.assertIsNone(self.j.direct_break)

    def test_wrong_turn_heading_or_changed_lane_cannot_choose_equal_atk(self):
        for key,word in [((973,61,1050,103),'回合4'), ((921,101,1067,127),'你战斗步骤'),
                         ((482,538,881,570),'选择怪兽为攻击对象。')]:
            with patch.dict(self.words,{key:word}):
                self.assertIsNone(self.j.modal(self.f,None))
        self.f.paste((80,90,20),(697,475,731,497))
        with self.assertLogs(level='WARNING'):
            self.assertIsNone(self.j.modal(self.f,None))
        self.slot.assert_not_called()

    def test_receipt_required_even_on_ordinary_non_warm_panel(self):
        self.assertEqual(self.j.modal(self.f,None)[0],ui.px(652,639))
        self.slot.assert_called_once_with(self.f,None,100000,preferred=self.lane,strict=True)
        self.assertIsNone(self.j.modal(self.f,None))  # still gray
        self.ready()
        rails(self.f,759,True)
        with self.assertLogs(level='WARNING'):
            self.assertIsNone(self.j.modal(self.f,None))
        rails(self.f,652,True)
        self.assertIsNone(self.j.modal(self.f,None))  # two selections
        rails(self.f,759)
        changed=self.f.copy()
        changed.paste((170,110,30),(630,617,674,661))
        self.assertIsNone(self.j.modal(changed,None))
        with patch.dict(self.words,{(482,538,881,570):'选择1张手卡丢弃。'}):
            self.assertIsNone(self.j.modal(self.f,None))
        self.assertEqual(self.j.modal(self.f,None),(ui.px(811,901),'确认干扰目标'))
        self.assertIsNone(self.j.direct_break)
        self.assertIsNone(self.j.effect)


@unittest.skipUnless(os.environ.get('JADEN_DIRECT_ATTACK_ARCHIVE'), 'optional saved Yusei duel frames')
class ArchivedYusei(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader = OCRReader()
        root = Path(os.environ['JADEN_DIRECT_ATTACK_ARCHIVE'])
        cls.win,cls.loss = root/'100103-dbb26b9',root/'105306-c6128df'

    def read(self,base,n):
        self.reader.begin_frame()
        with Image.open(base/f'{n:03}.png') as src:
            return src.convert('RGB')

    def test_equal_atk_break_binds_archer_and_rejects_old_warrior_confirmation(self):
        game=session(2)
        self.assertTrue(game.turns.observe_deck(self.read(self.win,1)))
        for n,label in enumerate(['选择死灵守卫者','发动死灵守卫者','不追加连锁',
                                  '选择雷破','发动雷破','雷破弃牌 · instant','确认弃牌'],60):
            self.assertEqual(game.step(self.read(self.win,n),self.reader)[1],label)
        self.assertEqual(game.turns.direct_break[:2],(3,(714,425)))
        frame=self.read(self.win,67)
        self.assertEqual(ui.legal_enemy_slots(frame),[(652,639),(759,639)])
        self.assertEqual(ui.target_slot(frame,self.reader,100000,strongest=True,intercept=True),
                         ui.px(759,639))  # prior choice: already attacked
        self.assertEqual(game.step(frame,self.reader),(ui.px(652,639),'雷破 · 拦截直击怪兽'))
        with self.assertLogs(level='WARNING'):
            self.assertIsNone(game.step(self.read(self.win,68),self.reader))  # actual wrong choice
        self.assertEqual(game.turns.effect,'trap')

    def test_final_direct_attack_offers_book_only_at_existing_threshold(self):
        game=session(1)
        self.assertTrue(game.turns.observe_deck(self.read(self.loss,1)))
        for n,label in enumerate(['选择死灵守卫者','发动死灵守卫者','不追加连锁',
                                  '不追加连锁','选择月之书'],35):
            self.assertEqual(game.step(self.read(self.loss,n),self.reader)[1],label)
        self.assertEqual(game.turns.chain_target,(813,329))
        self.assertEqual(game.turns.chain_context,'dangerous_attack')
        self.assertIsNone(game.turns.direct_break)
        self.assertIsNone(game.turns.effect)  # no client activation result was captured

    def test_stale_log_duplicate_portrait_obscured_trail_and_missing_power(self):
        f=self.read(self.win,63)
        old=self.read(self.win,60)
        units=[(2300,(813,329)),(2300,(714,425))]
        self.assertEqual(ui._logged_direct_attacker(f,self.reader,3,units),units[1])
        self.assertIsNone(ui._logged_direct_attacker(f,self.reader,3,units[:1]))
        self.assertIsNone(ui._logged_direct_attacker(f,self.reader,2,units))
        for box,substitute in [
                ((1164,809,1520,898),old.crop((1164,809,1520,898))),
                ((796,379,830,401),f.crop((697,475,731,497))),
                ((1462,832,1509,884),(15,15,15)),
                ((680,585,946,765),(110,20,10))]:
            self.reader.begin_frame()
            bad=f.copy()
            bad.paste(substitute,box)
            self.assertIsNone(ui._logged_direct_attacker(bad,self.reader,3,units))
