import os
from pathlib import Path
import unittest
from unittest.mock import patch

from PIL import Image
import orb_duel as ui


class DuelResult(unittest.TestCase):
    def test_no_result_based_on_replay_only(self):
        frame=Image.new('RGB',(1626,971))
        with patch.object(ui,'line',return_value=''):
            self.assertEqual(ui.verified_duel_outcome(frame,object(),'保存重放确定'),'')
            self.assertEqual(ui.verified_duel_outcome(frame,object(),'你赢了你输了'),'')
            self.assertEqual(ui.verified_duel_outcome(frame,object(),'保存重放平局结束'),'平局结束')

    @unittest.skipUnless(os.environ.get('JADEN_LIVE5_CONTROL_ARCHIVE'),'optional real loss')
    def test_real_kaiser_defeat_high_title(self):
        from duel_assist import OCRReader
        reader=OCRReader()
        with Image.open(Path(os.environ['JADEN_LIVE5_CONTROL_ARCHIVE'])/'stopped.png') as im:
            frame=im.convert('RGB')
        reader.begin_frame()
        old=ui.line(frame,reader,(638,452,986,593),.55)
        self.assertNotIn('你输了',old)
        self.assertEqual(ui.verified_duel_outcome(frame,reader,old),'你输了')
