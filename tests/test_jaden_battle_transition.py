import os
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import orb_duel as ui


@unittest.skipUnless(os.getenv("JADEN_JOEY_CROSSWALK_ARCHIVE"), "saved live phase transition")
class BattleTransitionArchive(unittest.TestCase):
    def setUp(self):
        from duel_assist import OCRReader
        self.reader = OCRReader()
        self.bot = ui.Jaden(None)
        self.bot.begin(2)
        self.bot.state = "phase"

    def step(self, number, seconds):
        self.reader.begin_frame()
        with Image.open(Path(os.environ["JADEN_JOEY_CROSSWALK_ARCHIVE"]) / f"{number:03}.png") as original:
            frame = original.convert("RGB")
        top = ui.line(frame, self.reader, (921, 101, 1067, 127), .65)
        with patch("orb_duel.time.monotonic", return_value=seconds):
            return self.bot.step(frame, self.reader, top, 2)

    def test_no_repeat_or_premature_end_while_battle_enters(self):
        self.assertEqual(self.step(25, 100)[1], "进入战斗阶段")
        self.assertIsNone(self.step(26, 101.6))
        self.assertIsNone(self.step(27, 102.9))
        self.assertEqual(self.bot.battle_entry_time, 100)
        # A missed actual click can still be retried after its bounded wait.
        self.assertEqual(self.step(26, 104.1)[1], "进入战斗阶段")
        self.bot.begin(4)
        self.assertIsNone(self.bot.battle_entry_time)

    def test_settled_battle_does_not_wait_out_the_guard(self):
        self.assertEqual(self.step(25, 100)[1], "进入战斗阶段")
        self.reader.begin_frame()
        with Image.open(Path(os.environ["JADEN_JOEY_CROSSWALK_ARCHIVE"]) / "024.png") as original:
            frame = original.convert("RGB")
        self.assertTrue(ui.phase_visible(frame))
        with patch("orb_duel.time.monotonic", return_value=101):
            self.assertIn("ATK 3200", self.bot.step(frame, self.reader, "你战斗步骤", 2)[1])
        self.assertIsNone(self.bot.battle_entry_time)
