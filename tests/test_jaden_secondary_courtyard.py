"""Warm-board census: old UI artwork, no session or post-cast inventory."""
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from PIL import Image

import orb_duel as ui
import jaden_secondary_goal as goal
from jaden_fusion_goals import Board, Fighter, Foe
from jaden_secondary_fusion_scores import RECIPES


class BoundedComparison(unittest.TestCase):
    def test_grave_size_is_only_an_upper_bound_and_existing_line_kept(self):
        board = Board(1000, (Fighter('facedown', 1900, False), Fighter('alias', 1900),
                             Fighter('gardna', 600)), (Foe(2800, True),), ('instant',),
                      other_cards=2, free_zone=True, special_allowed=True)
        scene = goal.Scene(6, 'instant', board, 1, 1, grave_ceiling=9)
        with patch.object(goal, 'score_secondary', wraps=goal.score_secondary) as score:
            self.assertIsNone(goal.choose(scene, RECIPES, ('brave',)))
            self.assertEqual([call.args[1] for call in score.call_args_list], list(RECIPES))
        self.assertIsNone(board.hero_count)
        self.assertFalse(board.allies[0].ready)
        self.assertEqual(board.grave, ())
        no_limit = goal.Scene(6, 'instant', board, 1, 1)
        self.assertIsNone(goal.choose(no_limit, RECIPES, ('brave',)))


@unittest.skipUnless(os.environ.get('JADEN_LIVE5_ARCHIVE'), 'optional live5 screenshots')
class Courtyard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.r = OCRReader()
        cls.root = Path(os.environ['JADEN_LIVE5_ARCHIVE'])

    def load(self, n):
        self.r.begin_frame()
        with Image.open(self.root / f'01-{n:03d}.png') as f:
            return f.convert('RGB')

    def test_real_action_to_menu_not_future_materials(self):
        env = dict(JADEN_FUSION_GOAL_LIVE='1', JADEN_FUSION_ROUTES='1',
                   JADEN_FUSION_SECONDARY='1')
        with patch.dict(os.environ, env):
            bot = ui.Jaden(None)
            self.assertTrue(bot.observe_deck(self.load(1)))
            bot.begin(6)
            bot.summoned = bot.position_checked = True
            self.assertIn('instant', bot.step(self.load(27), self.r, '你行动步骤', 6)[1])
            scene = bot.routes.secondary.scene
            self.assertIsNotNone(scene)
            self.assertEqual(scene.enemy_positions, ((2800, (714, 425)),))
            self.assertEqual((scene.own_st, scene.enemy_st, scene.grave_ceiling), (1, 1, 9))
            self.assertIsNone(scene.board.hero_count)
            self.assertFalse(scene.board.clear_backrow)
            self.assertEqual(scene.board.extra, ())
            self.assertEqual([a.ready for a in scene.board.allies], [False, True, True])
            self.assertEqual(bot.step(self.load(28), self.r, '你行动步骤', 6)[1], '发动奇迹接触')
            seen = {}
            original = goal.score_secondary

            def record(board, key, source, facts):
                score = original(board, key, source, facts)
                seen[key] = score.options[0].atk
                return score

            with patch.object(goal, 'score_secondary', side_effect=record):
                self.assertEqual(bot.modal(self.load(29), self.r)[1], '选择融合怪兽 · brave')
            self.assertEqual(seen, {'magma': 5800, 'flare': 3300, 'glow': 2500,
                                    'storm': 3000, 'chaos': 3000})
            self.assertFalse(bot.routes.secondary.busy)

    def test_uncovered_and_covered_edges_but_not_blank_or_changed_slots(self):
        for n in (26, 27):
            before = self.load(n)
            self.assertEqual(goal.spell_counts(before, goal.empty_lanes(before)), (1, 1))
        for box in ((693, 250, 745, 316), (781, 636, 845, 650), (889, 635, 920, 649),
                    (880, 250, 932, 316), (808, 656, 945, 675)):
            altered = before.copy()
            altered.paste((36, 36, 36), box)
            self.assertIsNone(goal.spell_counts(altered, goal.empty_lanes(altered)), box)
        self.assertIsNone(goal.observe(self.load(28), self.r, 6, 'instant', ('instant',)))
        self.assertIsNone(goal.observe(self.load(29), self.r, 6, 'instant', ('instant',)))

    def test_recheck_shared_and_unread_lane_not_a_clear(self):
        scene = goal.observe(self.load(27), self.r, 6, 'instant', ('instant',))
        self.assertIsNotNone(scene)
        after = self.load(29)
        self.assertTrue(goal.same_enemy(after, self.r, scene))
        for box in ((884, 442, 940, 494), (686, 442, 742, 494), (788, 348, 839, 410),
                    (665, 409, 763, 438), (1244, 709, 1410, 736)):
            altered = after.copy()
            altered.paste((98, 75, 12), box)
            self.r.begin_frame()
            self.assertFalse(goal.same_enemy(altered, self.r, scene), box)
