"""A replay is not a second attack and must not consume other attackers."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
import orb_duel as ui


class ReplayDefense(unittest.TestCase):
    def setUp(self):
        self.j = ui.Jaden(None)
        self.j.begin(2)
        self.j.pending_attacker = (813, 607)
        self.j.attacked.add(self.j.pending_attacker)
        self.j.planned_defender = (714, 329)
        self.j.attack_power = 1900
        self.frame = Image.new('RGB', (1626, 971))
        self.frame.paste((17, 34, 51), (667, 435, 759, 450))
        self.words = {
            (842,524,998,575): '确认', (645,463,980,502): '发生倒回。要继续攻击吗?',
            (662,523,750,575): '取消', (973,61,1050,103): '回合2',
            (921,101,1067,127): '你战斗步骤', (765,595,861,619): 'ATK1900',
            (1270,814,1309,836): '对手', (1325,805,1593,841): '以守备状态状态融合召唤[电子双头龙]',
            (766,616,858,641): '1300', (1252,469,1296,499): '攻击',
            (1188,520,1220,539): '对手', (1243,510,1487,541): '发动[电子负载结合]',
            (1329,614,1500,646): '将[原始电子龙]移回卡组', (1325,705,1499,739): '将[电子龙核]移回卡组',
            (664,407,764,426): '2800',
        }
        self.enterContext(patch.object(ui, 'phase_visible', return_value=False))
        self.enterContext(patch.object(ui, 'blue_ratio', return_value=.95))
        self.enterContext(patch.object(ui, 'line', side_effect=lambda f,r,box,*a: self.words.get(box,'')))
        self.attacks = self.enterContext(patch.object(ui, 'field_stats', return_value=[]))
        self.defenders = self.enterContext(patch.object(ui, 'enemy_defenders', return_value=[]))
        self.empty = self.enterContext(patch('jaden_lane_evidence.empty_at', return_value=True))

    def replay(self):
        return self.j.modal(self.frame, object())[1]

    def test_visible_defense_uses_def_not_atk_and_all_available_targets(self):
        self.words[1325,805,1593,841] = '以守备状态特殊召唤[其他怪兽]'
        for power in (1800, 1900, 2100):
            self.defenders.return_value = [(power,(714,329))]
            self.words[667,339,761,359] = f'DEF{power}'
            self.assertEqual(self.replay(), '倒回取消攻击' if power >= 1900 else '倒回继续攻击')
        self.defenders.return_value.append((1000,(813,329)))
        self.words[766,339,860,359] = 'DEF1000'
        self.assertEqual(self.replay(), '倒回继续攻击')
        self.defenders.return_value = [(2100,(714,329))]
        self.words[667,339,761,359] = '2100'
        self.assertEqual(self.replay(), '倒回继续攻击')
        self.words[667,339,761,359] = 'DEF2100'
        self.attacks.return_value = [(400,(813,329))]
        self.assertEqual(self.replay(), '倒回继续攻击')

    def test_hidden_def_requires_the_complete_current_attack_and_history(self):
        self.assertEqual(self.replay(), '倒回取消攻击')
        self.assertEqual(self.j.attacked, {(813,607)})
        for box in list(self.words)[2:]:
            with self.subTest(box=box), patch.dict(self.words, {box: ''}):
                self.assertEqual(self.replay(), '倒回继续攻击')
        for change in (dict(attacked=set()), dict(observed_turn=3), dict(state='hand'),
                       dict(pending_attacker=(714,607)), dict(planned_defender=None),
                       dict(effect='trap'), dict(chain_choice='book'), dict(waiting=True),
                       dict(bounce=True)):
            with self.subTest(change=change), patch.multiple(self.j, **change):
                self.assertFalse(self.j._blocked_defense_replay(self.frame, object()))
        for power in (900, 3200):
            with patch.object(self.j, 'attack_power', power), patch.dict(self.words, {(765,595,861,619): f'ATK{power}'}):
                self.assertEqual(self.replay(), '倒回继续攻击')

    def test_not_a_covering_dialog_or_no_longer_the_only_candidate(self):
        self.empty.return_value = False
        self.assertEqual(self.replay(), '倒回继续攻击')
        self.empty.return_value = True
        with patch.dict(self.words, {(1325,805,1593,841): '破坏[电子双头龙]', (664,407,764,426): ''}):
            self.assertEqual(self.replay(), '倒回继续攻击')
        with patch.dict(self.words, {(1325,805,1593,841): '以攻击状态融合召唤[电子双头龙]'}):
            self.assertEqual(self.replay(), '倒回继续攻击')
        with patch.dict(self.words, {(866,407,962,426): '1600'}):
            self.assertEqual(self.replay(), '倒回继续攻击')
        self.frame.paste('black', (667,435,759,450))
        self.assertEqual(self.replay(), '倒回继续攻击')


@unittest.skipUnless(os.environ.get('JADEN_ZANE_ARCHIVE'), 'optional 125902-4b1c811 frames')
class ZaneReplay(unittest.TestCase):
    def test_real_1900_replay_declines_but_does_not_end_battle(self):
        from duel_assist import OCRReader
        reader = OCRReader()

        def read(n):
            reader.begin_frame()
            with Image.open(Path(os.environ['JADEN_ZANE_ARCHIVE']) / f'{n:03d}.png') as im:
                return im.convert('RGB')

        game = ui.OrbSession(None, {'deck': {'manual_profile': None}},
                             SimpleNamespace(stop_requested=False, on_task=lambda *_: None), 0)
        game.stage = 'match'
        bot = game.turns = ui.Jaden(None, production_routes=True)
        self.assertTrue(bot.observe_deck(read(1)))
        bot.begin(2)
        bot.summoned = bot.position_checked = True
        for n, label in enumerate(('选择己方怪兽 · ATK 1900', '发动攻击', '选择已核实攻击目标',
                                   '确认选择', '跳过决斗对白', '跳过卡片展示'), 31):
            self.assertEqual(game.step(read(n), reader)[1], label)
        self.assertEqual(bot.state, 'scan')
        self.assertEqual(bot.attacked, {(813,607)})
        self.assertFalse(bot._blocked_defense_replay(read(36), reader))
        prompt = read(37)
        self.assertFalse(list(ui.enemy_defenders(prompt, reader, ())))
        self.assertEqual(game.step(prompt, reader), (ui.px(706,548), '倒回取消攻击'))
        self.assertEqual(bot.state, 'battle')
        self.assertEqual(bot.attacked, {(813,607)})
        # 038/040 are the historical continuation, not settlement evidence
        # for our counterfactual cancellation. The field bodies are unchanged.
        next_frame = read(38)
        self.assertFalse(bot._blocked_defense_replay(next_frame, reader))
        self.assertEqual(list(ui.enemy_defenders(next_frame, reader, ())), [(2100,(714,425))])
        self.assertEqual(game.step(read(40), reader)[1], '选择己方怪兽 · ATK 3200')
        self.assertEqual(bot.attacked, {(813,607)})
