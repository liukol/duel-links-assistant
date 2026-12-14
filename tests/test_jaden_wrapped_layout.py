"""The turn/chain guards may detect an open panel without approving it."""
import os
from pathlib import Path
import unittest

from PIL import Image

from duel_layout_evidence import opaque_picker_rails, wrapped_picker_rails


class WrappedLayoutTests(unittest.TestCase):
    def test_two_edges_not_blue_pavement_or_partial_top(self):
        frame = Image.new('RGB', (1626, 971), (30, 50, 230))
        self.assertFalse(wrapped_picker_rails(frame))
        frame.paste((150, 91, 80), (500, 501, 1140, 600))
        frame.paste((0, 120, 200), (500, 527, 1140, 529))
        frame.paste((0, 50, 95), (500, 574, 1140, 579))
        self.assertTrue(wrapped_picker_rails(frame))
        self.assertFalse(opaque_picker_rails(frame))
        frame.paste((0, 0, 0), (500, 527, 543, 529))
        self.assertFalse(wrapped_picker_rails(frame))

    @unittest.skipUnless(os.environ.get('JADEN_LIVE5_ARCHIVE'), 'optional Shark session')
    def test_shark_response_before_and_after_selection_not_contact(self):
        for n in (20, 21, 22, 23, 24, 25, 29, 30):
            with Image.open(Path(os.environ['JADEN_LIVE5_ARCHIVE']) / f'01-{n:03d}.png') as src:
                frame = src.convert('RGB')
            self.assertEqual(wrapped_picker_rails(frame), n < 29, n)
            self.assertEqual(opaque_picker_rails(frame), n >= 29, n)
