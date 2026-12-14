"""Entry-point tests for translucent menus. No game session or input backend."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from duel_layout_evidence import opaque_picker_rails
import jaden_secondary_goal as goal
from jaden_shadow_replay import board_exposed, empty_lanes, picker_layout, read_view
import orb_duel as ui


def warm_panel():
    panel = Image.new('RGB', (1626, 971), (168, 97, 35))
    panel.paste((5, 142, 230), (500, 538, 1140, 539))
    panel.paste((16, 100, 175), (500, 566, 1140, 571))
    return panel


ON = dict(JADEN_FUSION_GOAL_LIVE='1', JADEN_FUSION_ROUTES='1', JADEN_FUSION_SECONDARY='1')


class TranslucentPicker(unittest.TestCase):
    def test_rails_never_authorize_an_unknown_title_or_hand_off_materials(self):
        image = warm_panel()
        self.assertLess(ui.blue_ratio(image, (500, 540, 1140, 566)), .40)
        self.assertTrue(picker_layout(image))
        self.assertFalse(board_exposed(image))
        with patch.dict(os.environ, ON), patch.object(ui, 'line', return_value=''), \
                patch.object(ui, 'phase_visible', return_value=True), \
                patch('jaden_secondary_routes.monotonic', return_value=101.), \
                patch('jaden_route_vision.turn_ok', return_value=True):
            self.assertEqual(read_view(image, object(), 'probe', 1, begin=False).phase,
                             'selection')
            j = ui.Jaden(None)
            j.begin(4)
            j.contact = j.routes.approved = True
            j.fusion_source = 'instant'
            ctl = j.routes.secondary
            ctl.scene = SimpleNamespace(turn=4, source='instant')
            ctl.start = ctl.at = 100.
            ctl.declare(4, 'instant')
            # Prior authenticated page disappeared. A low blue fraction
            # must not release the watcher or enable a generic confirmation.
            ctl.grid_since = 100.
            self.assertTrue(ctl.guard_grid(j, image, object()))
            self.assertIsNone(j.fusion_pick)
            ctl.bound()
            ctl.intent = SimpleNamespace(target='flare')
            ctl.done = j.materials = ['neos', 'scarab']
            j.waiting, j.fusion_type = True, 'flare'
            self.assertIsNone(ctl.tick(j, image, object()))
            self.assertTrue(ctl.busy and j.waiting)
            ctl.cancel_pending = True
            self.assertIsNone(ctl.tick(j, image, object()))
            self.assertTrue(ctl.busy and j.waiting)

    def test_wrapped_menu_protects_field_but_is_not_a_fusion_picker(self):
        for color in ((168, 97, 35), (33, 95, 190)):
            frame = Image.new('RGB', (1626, 971), color)
            frame.paste((4, 150, 200), (500, 527, 1140, 529))
            frame.paste((16, 100, 173), (500, 574, 1140, 579))
            self.assertFalse(opaque_picker_rails(frame))
            self.assertFalse(picker_layout(frame))
            self.assertFalse(board_exposed(frame))
            with patch.object(ui, 'line', return_value=''):
                self.assertEqual(read_view(frame, object(), 'probe', 1, begin=False).phase,
                                 'selection')

    def test_textures_and_low_detail_do_not_prove_a_slot(self):
        for fill in ((110, 105, 112), (60, 80, 205), (162, 158, 165)):
            blank = Image.new('RGB', (1626, 971), fill)
            self.assertFalse(any(empty_lanes(blank)))
            self.assertIsNone(goal.spell_counts(blank, empty_lanes(blank)))


@unittest.skipUnless(os.environ.get('JADEN_LIVE5_ARCHIVE'), 'optional actual T2 and T6 stills')
class RealMenu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader = OCRReader()

    def get(self, n):
        self.reader.begin_frame()
        with Image.open(Path(os.environ['JADEN_LIVE5_ARCHIVE']) / f'01-{n}.png') as capture:
            return capture.convert('RGB')

    def test_actual_warm_material_and_exposed_rows_on_blue_board(self):
        image = self.get('stall-01-T02')
        self.assertLess(ui.blue_ratio(image, (500, 540, 1140, 566)), .4)
        self.assertTrue(opaque_picker_rails(image))
        self.assertTrue(picker_layout(image))
        self.assertFalse(board_exposed(image))
        self.assertFalse(board_exposed(image, .58))
        board = self.get('002')
        with patch.object(ui, 'blue_ratio', return_value=.94):
            self.assertTrue(board_exposed(board))
            self.assertFalse(picker_layout(board))
            # A missing rear row, even with an exposed front row, is not proof.
            board.paste((15, 30, 172), (648, 626, 978, 744))
            self.assertFalse(board_exposed(board))

    def test_precast_to_warm_grid_and_changed_backrow_veto(self):
        with patch.dict(os.environ, ON), patch('jaden_secondary_routes.monotonic', return_value=50.):
            j = ui.Jaden(None)
            self.assertTrue(j.observe_deck(self.get('001')))
            j.begin(6)
            j.summoned = j.position_checked = True
            self.assertIn('instant', j.step(self.get('027'), self.reader, '你行动步骤', 6)[1])
            self.assertEqual(j.step(self.get('028'), self.reader, '你行动步骤', 6)[1],
                             '发动奇迹接触')
            ctl = j.routes.secondary
            frame = self.get('029')
            # Simulate a warmer transparent right margin *outside* the
            # prompt and all card slots. Retain both opaque UI dividers.
            frame.paste((145, 82, 32), (884, 540, 1140, 566))
            self.assertLess(ui.blue_ratio(frame, (500, 540, 1140, 566)), .58)
            self.assertTrue(opaque_picker_rails(frame))
            self.assertFalse(ctl.guard_grid(j, frame, self.reader))
            changed = frame.copy()
            changed.paste(frame.crop((781, 243, 845, 321)), (687, 243))
            self.reader.begin_frame()
            self.assertFalse(goal.same_enemy(changed, self.reader, ctl.scene))
            self.reader.begin_frame()
            self.assertEqual(j.modal(frame, self.reader)[1], '选择融合怪兽 · brave')
            self.assertFalse(ctl.armed or ctl.busy)
