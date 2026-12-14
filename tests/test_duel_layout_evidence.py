import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

from PIL import Image
import duel_layout_evidence as layout
import orb_duel as ui


def screen(color=(172,96,34)):
    return Image.new('RGB',(1626,971),color)


def rails(frame):
    frame.paste((5,142,230),(500,538,1140,539))
    frame.paste((16,100,175),(500,566,1140,571))
    return frame


class PickerDispatch(unittest.TestCase):
    def test_two_rails_support_multiple_backgrounds_not_single_edge(self):
        for color in ((170,85,40),(38,79,125),(20,25,32),(221,201,186)):
            with self.subTest(color=color):
                frame=rails(screen(color))
                self.assertTrue(layout.opaque_picker_rails(frame))
                frame.paste(color,(500,566,660,571))
                self.assertFalse(layout.opaque_picker_rails(frame))
        self.assertFalse(layout.opaque_picker_rails(screen((21,112,230))))
        self.assertFalse(layout.opaque_picker_rails(Image.new('RGB',(800,600))))

    def test_placement_needs_two_local_rails_not_global_gold(self):
        gold=(255,225,80)
        for color in ((177,104,33),(30,62,122),(33,34,38)):
            positive=screen(color)
            positive.paste(gold,(773,526,775,606))
            positive.paste(gold,(851,526,853,606))
            with patch.object(ui,'line',return_value='选择勇猛新宇侠的状态'):
                self.assertEqual(ui.placement(positive,None)[0],ui.px(813,566))
                self.assertFalse(ui.placement(screen(gold),None))
                positive.paste(color,(851,526,853,570))
                self.assertFalse(ui.placement(positive,None))
        with patch.object(ui,'line',return_value='选择是否继续攻击'):
            self.assertFalse(ui.placement(positive,None))

    def test_warm_picker_without_turn_never_reaches_generic_result(self):
        frame=rails(screen())
        self.assertLess(ui.blue_ratio(frame,(500,540,1140,566)),.58)
        session=ui.OrbSession(None,{},SimpleNamespace(on_task=lambda *_:None),0)
        session.stage='match'
        session.turns=SimpleNamespace(routes=None,modal=Mock(return_value=False))
        session.finish_match=Mock(return_value='unexpected')
        # A coincidental OCR "好" plus win text cannot bypass the picker rails.
        def read(_,__,rect,confidence=None):
            if rect==(760,887,868,946):return '好'
            if rect==(638,452,986,593):return '你赢了'
            return ''
        with patch.object(ui,'line',side_effect=read):
            self.assertIsNone(session.step(frame,object()))
            wrapped=screen()
            wrapped.paste((4,150,200),(500,527,1140,529))
            wrapped.paste((16,100,173),(500,574,1140,579))
            self.assertTrue(layout.wrapped_picker_rails(wrapped))
            self.assertIsNone(session.step(wrapped,object()))
            session.finish_match.assert_not_called()
            session.turns.modal.assert_not_called()
            self.assertEqual(session.step(screen((21,112,230)),object()),'unexpected')
            session.turns.modal.assert_not_called()
            session.finish_match.assert_called_once()


@unittest.skipUnless(os.environ.get('JADEN_LIVE5_ARCHIVE') and os.environ.get('JADEN_LIVE5_CONTROL_ARCHIVE'),
                     'saved real duels')
class RealBackground(unittest.TestCase):
    @staticmethod
    def read(key,name):
        with Image.open(Path(os.environ[key])/(name+'.png')) as image:
            return image.convert('RGB')

    def test_real_warm_grid_and_bare_or_animated_board(self):
        live='JADEN_LIVE5_ARCHIVE'
        self.assertTrue(layout.opaque_picker_rails(self.read(live,'01-stall-01-T02')))
        for name in ('01-026','01-027','01-035','01-038','02-turn02'):
            with self.subTest(name=name):
                self.assertFalse(layout.opaque_picker_rails(self.read(live,name)))

    @unittest.skipUnless(os.environ.get('JADEN_ROUTE_ARCHIVE'),'historical arena archive')
    def test_open_stone_board_and_real_hidden_cards_reach_goal_different_ways(self):
        archive='JADEN_ROUTE_ARCHIVE'
        clear=self.read(archive,'182247-3d13c05/01-002')
        occupied=self.read(archive,'194655-de24672/02-117')
        self.assertEqual(ui.board_load(clear),(0,False))
        self.assertGreater(ui.board_load(occupied)[0],0)
        self.assertTrue(ui.board_load(occupied)[1])
        with patch.object(ui,'opponent_lp',return_value=1000), \
             patch.object(ui,'field_stats',side_effect=lambda f,r,enemy=False: [] if enemy else [(1900,(813,607))]):
            self.assertTrue(ui.can_finish(clear,object()))
            self.assertFalse(ui.can_finish(screen((80,96,80)),object()))
            self.assertFalse(ui.can_finish(occupied,object()))

    def test_pavement_is_not_contact_but_real_copies_are(self):
        key='JADEN_LIVE5_CONTROL_ARCHIVE'
        def hand(folder,name):
            return [name for name,_ in ui.card_matches(self.read(folder,name),True)]
        for name in ('02-061','02-062'):
            self.assertEqual(hand(key,name),['neos'])
        for name in ('02-042','02-043','02-113'):
            self.assertIn('instant',hand(key,name))
        self.assertIn('instant',hand('JADEN_LIVE5_ARCHIVE','01-027'))
