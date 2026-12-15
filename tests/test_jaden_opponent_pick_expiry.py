"""A witnessed opponent turn terminates an outstanding prior fusion picker."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
import orb_duel as ui


class PendingFusionTransition(unittest.TestCase):
    def bot(self):
        j=ui.Jaden(None,production_routes=True)
        j.begin(7)
        j.observed_turn=8
        j.fusion_pick=(7,'fusion','brave',652,638,'deck',None,'brave')
        j.waiting=True
        j.fusion_turn=7
        j.fusion_source='fusion'
        j.fusion_type='brave'
        j.brave_proof=('neos',7,'fusion')
        j.set_turn={'book':5}
        j.trap_count=2
        return j

    def test_retire_without_inventing_progress_or_resetting_inventory(self):
        j=self.bot()
        f=Image.new('RGB',(1626,971))
        proof={(973,61,1050,103):'回合8',(979,63,1043,99):'回合8',
               (921,101,1067,127):'对手抽卡步骤',(918,99,1070,129):'对手抽卡步骤'}
        with patch.object(ui,'line',side_effect=lambda _f,_r,box,_min:proof[box]), \
                patch.object(ui,'_fusion_prompt',return_value=False):
            self.assertIsNone(j._expire_fusion_on_opponent_turn(f,object()))
        self.assertIsNone(j.fusion_pick)
        self.assertIsNone(j.fusion_type)
        self.assertIsNone(j.brave_proof)
        self.assertFalse(j.waiting)
        self.assertEqual((j.turn,j.fusion_turn,j.set_turn,j.trap_count),(7,7,{'book':5},2))

    def test_transition_requires_two_turn_reads_two_opponent_labels_and_no_fusion_prompt(self):
        f=Image.new('RGB',(1626,971))
        for conflict in ('number','phase','picker'):
            with self.subTest(conflict=conflict):
                j=self.bot()
                pick=j.fusion_pick
                proof={(973,61,1050,103):'回合8',(979,63,1043,99):'回合8',
                       (921,101,1067,127):'对手抽卡步骤',(918,99,1070,129):'对手抽卡步骤'}
                if conflict=='number':proof[(979,63,1043,99)]='回合7'
                if conflict=='phase':proof[(918,99,1070,129)]='你行动步骤'
                with patch.object(ui,'line',side_effect=lambda _f,_r,box,_min:proof[box]), \
                        patch.object(ui,'_fusion_prompt',return_value=conflict=='picker'):
                    j._expire_fusion_on_opponent_turn(f,object())
                self.assertIs(j.fusion_pick,pick)
                self.assertTrue(j.waiting)

    @unittest.skipUnless(os.environ.get('JADEN_OPPONENT_PICK_ARCHIVE'),'five-match resumption archive')
    def test_live_turn_header_retires_previous_selected_but_unconfirmed_brave(self):
        from duel_assist import OCRReader
        r=OCRReader()
        archive=Path(os.environ['JADEN_OPPONENT_PICK_ARCHIVE'])
        game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                           SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        j=game.turns=self.bot()
        pick=j.fusion_pick
        def frame(n):
            r.begin_frame()
            with Image.open(archive/(n+'.png')) as f:return f.convert('RGB')
        self.assertIsNone(game.step(frame('wait-1-after-013'),r))
        self.assertIs(j.fusion_pick,pick)
        self.assertIsNone(game.step(frame('turn-08'),r))
        self.assertIsNone(j.fusion_pick)
        self.assertFalse(j.waiting)
        self.assertEqual(game.status,'对手回合')


if __name__=='__main__':
    unittest.main()
