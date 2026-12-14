"""Offline coverage of the stock click layout. No client or live captures."""
import json
import os
from pathlib import Path
import unittest

from PIL import Image, ImageDraw

from click_duel import cards, ClickDuelPolicy


PROFILE = json.loads((Path(__file__).resolve().parents[1] / 'config.json').read_text(
    encoding='utf-8-sig'))['deck']['manual_profile']
SIZE = (1626, 971)


def points(image, area):
    centers = cards(image, PROFILE[area + '_roi'], .065 if area == 'hand' else .035)
    return [(round(x * image.width), round(y * image.height)) for x, y in centers]


class ClickVision(unittest.TestCase):
    def test_floor_is_not_a_card(self):
        for floor in ((180, 77, 22), (48, 187, 31), (63, 63, 63)):
            with self.subTest(floor=floor):
                image = Image.new('RGB', SIZE, floor)
                ImageDraw.Draw(image).rectangle((781, 520, 845, 613), fill='purple', outline='black', width=2)
                for area in ('own', 'enemy', 'hand', 'selection'):
                    self.assertEqual(points(image, area), [])
                policy = ClickDuelPolicy(PROFILE)
                self.assertIsNone(policy.next(image, [], None, top='对手 回合 2 行动步骤'))
                cmd = policy.next(image, [], None, top='你 回合 2 行动步骤')
                self.assertEqual(cmd.position, tuple(PROFILE['phase_position']))

    def test_field_requires_frame_texture_and_numbers(self):
        image = Image.new('RGB', SIZE, (180, 77, 22))
        paint = ImageDraw.Draw(image)
        paint.rectangle((781, 520, 845, 613), fill='black')
        for x in range(793, 834, 4):
            paint.line((x, 544, x, 588), fill='white')
        self.assertEqual(points(image, 'own'), [])
        paint.rectangle((772, 596, 855, 630), fill='black')
        for x in range(772, 853, 6):
            paint.rectangle((x, 596, x+3, 630), fill='white')
        self.assertEqual(points(image, 'own'), [(813, 566)])
        paint.rectangle((785, 544, 841, 588), fill='gray')
        self.assertEqual(points(image, 'own'), [])

    def test_target_needs_all_four_edges_and_art(self):
        image = Image.new('RGB', SIZE, 'black')
        paint = ImageDraw.Draw(image)
        for x, colour in ((546, 'red'), (653, 'blue')):
            paint.rectangle((x-52, 604, x+52, 680), outline=colour, width=3)
        self.assertEqual(points(image, 'selection'), [])
        for x in (546, 653):
            for col in range(x-27, x+27, 4):
                paint.line((col, 615, col, 668), fill='gray')
        self.assertEqual(points(image, 'selection'), [(546, 642), (653, 642)])
        paint.rectangle((494, 604, 598, 607), fill='black')
        self.assertEqual(points(image, 'selection'), [(653, 642)])

    def test_other_sizes_and_custom_rois_keep_contour_mode(self):
        for size, roi in [((813, 486), PROFILE['own_roi']), (SIZE, (.35, .52, .55, .65))]:
            self.assertEqual(len(cards(Image.new('RGB', size, (180, 77, 22)), roi)), 1)


class ArchiveClickVision(unittest.TestCase):
    def check_frames(self, env, frames):
        folder = Path(os.environ[env])
        for name, own, enemy, hand, targets in frames:
            with self.subTest(frame=name), Image.open(folder / (name + '.png')) as image:
                self.assertEqual(image.size, SIZE)
                self.assertEqual(points(image, 'own'), [(x, 566) for x in own])
                self.assertEqual(points(image, 'enemy'), [(x, 376) for x in enemy])
                self.assertEqual(points(image, 'selection'), [(546 + i*107, 642) for i in range(targets)])
                held = points(image, 'hand')
                self.assertEqual(len(held), hand)
                if hand == 1:
                    self.assertLessEqual(abs(held[0][0] - 772), 4)

    @unittest.skipUnless(os.getenv('JADEN_LIVE5_ARCHIVE'), 'optional live5 screenshots')
    def test_armed(self):
        self.check_frames('JADEN_LIVE5_ARCHIVE', [
            ('01-turn01', [], [], 4, 0), ('01-002', [], [716, 813], 5, 0),
            ('01-005', [710, 813], [716, 813], 3, 0), ('01-011', [813], [], 2, 0),
            ('01-026', [710, 813], [], 2, 0), ('01-027', [710, 813, 916], [], 1, 0),
            ('01-035', [710, 813, 916], [], 0, 0), ('01-039', [710, 916], [], 0, 0),
            ('02-turn01', [], [], 4, 0), ('02-041', [], [716, 813], 5, 0),
            ('02-051', [710, 813], [716, 813], 3, 0),
            *[(f'01-0{i}', [], [], 0, 6) for i in (29, 30, 31)],
        ])

    @unittest.skipUnless(os.getenv('JADEN_LIVE5_CONTROL_ARCHIVE'), 'optional control screenshots')
    def test_control(self):
        self.check_frames('JADEN_LIVE5_CONTROL_ARCHIVE', [
            ('01-turn01', [], [], 4, 0), ('01-turn02', [813], [], 2, 0),
            ('01-025', [710, 813], [], 1, 0), ('02-061', [710, 813], [716, 813], 1, 0),
            ('03-143', [], [], 5, 0), ('01-005', [], [], 0, 5),
            ('02-066', [], [], 0, 3), ('02-074', [], [], 0, 2),
            ('02-101', [], [], 0, 2), ('02-107', [], [], 0, 2),
        ])
