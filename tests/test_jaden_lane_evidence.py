"""No input events: synthetic controls and opt-in actual, unmodified screen stills."""
import os
from pathlib import Path
import unittest

import numpy as np
from PIL import Image, ImageDraw

import jaden_lane_evidence as lanes


# In order: their back row, their mains, both shared, our mains, our back row.
# Y = affirmative vacancy; N = occupied; ? = withhold (overlay or unresolved
# centre, including the two highly reflective/printed patches in 172350 and
# 181058). No conclusion about whose turn it is or whether to attack.
_ARCHIVE = (
    ('163937-4e3e60b/01-092', 'YYY YYY YY NNN Y??'),
    ('172350-b8e3bbd/02-069', 'YYY YNY NY YNY YYY'),
    ('174804-fd33a84/01-034', 'YYY YNY NY NNY YYY'),
    ('174804-fd33a84/01-057', 'YYY YNY NY NNN YYY'),
    ('194655-de24672/01-028', 'YNY YYY NY NNY YN?'),
    ('194655-de24672/02-117', 'YNY NNY NN NNY YNY'),
    ('201818-5dc9356/01-070', 'YYY YYY YY YNY NNY'),
    ('165834-477e249/02-086', 'YYY NNN NY NNY YYY'),
    ('live/01-027', 'YNY YYY NY NNN Y??'),
    ('163937-4e3e60b/01-082', 'YYY YYY YY N?? ???'),
    ('172350-b8e3bbd/02-065', 'YYY YNY NY YYY YYY'),
    ('174804-fd33a84/01-002', 'YYY YNY NY YYY YYY'),
    ('194655-de24672/01-002', 'YYY YNY NY YYY YYY'),
    ('194655-de24672/02-051', 'NNY NNY YY YYY YYY'),
    ('201818-5dc9356/01-002', 'YYY YYY YY YYY YYY'),
    ('live/01-002', 'NNY NNY YY YYY YYY'),
    ('live/01-026', 'YNY YYY NY NNY YNY'),
    ('live/01-029', 'YNY YYY NY ??? ???'),
    ('165834-477e249/02-083', 'YYY NNN NY ??? ???'),
    ('172350-b8e3bbd/01-002', 'NNY YYY NY ?YY YYY'),
    ('181058-0fb64c3/01-002', 'YYY YYY ?Y YYY YYY'),
    ('182247-3d13c05/01-002', 'YYY YYY YY YYY YYY'),
    ('184136-fabc89c/01-002', 'YNY YYY YY YYY YYY'),
    ('194655-de24672/03-151', 'NNN YNY YY ??? ???'),
    ('live/01-035', 'YNY YYY NN NNN ?N?'),
)
_KEYS = tuple((x, top) for top, xs in (
    (243, (719, 813, 906)), (334, (714, 813, 912)), (424, (714, 912)),
    (521, (714, 813, 912)), (635, (704, 813, 922))) for x in xs)


class EmptyZone(unittest.TestCase):
    def test_only_valid_physical_positions(self):
        blank = Image.new('RGB', (1626, 971), (156, 158, 165))
        for frame in (None, blank, blank.convert('RGBA'), blank.resize((800, 600))):
            self.assertFalse(any(lanes.empty_at(frame, *key) for key in _KEYS))
        self.assertFalse(lanes.empty_at(blank, 813, 424))
        self.assertFalse(lanes.empty_at(blank, 719, 334))

    def test_rim_is_necessary_but_not_sufficient(self):
        # Intentionally varying mat, with the client border at the true centre.
        for color in ((65, 72, 83), (153, 91, 30), (165, 174, 180)):
            image = Image.new('RGB', (1626, 971))
            y, x = np.indices((102, 92))
            floor = np.asarray(color) + ((x + 2*y) % 11)[:, :, None]
            image.paste(Image.fromarray(floor.astype(np.uint8)), (767, 325))
            draw = ImageDraw.Draw(image)
            ink = (156, 158, 165)
            draw.line((784, 335, 843, 335), ink, width=1)
            draw.line((784, 344, 783, 408), ink, width=1)
            self.assertFalse(lanes.empty_at(image, 813, 334))
            draw.line((842, 344, 843, 408), ink, width=1)
            self.assertTrue(lanes.empty_at(image, 813, 334), color)
            for mask, box in (
                ((105, 80, 70), (792, 353, 834, 397)),  # centre masked
                ((20, 12, 7), (797, 358, 829, 394)),   # dark back
                ((255, 255, 255), (795, 355, 834, 387)),
                ((56, 61, 60), (767, 351, 859, 402)),  # horizontal defender
                ((156, 158, 165), (772, 325, 855, 344)),  # no real cap
            ):
                covered = image.copy()
                covered.paste(mask, box)
                self.assertFalse(lanes.empty_at(covered, 813, 334), (color, box))

    @unittest.skipUnless(os.environ.get('JADEN_LIVE5_ARCHIVE') and os.environ.get('JADEN_ROUTE_ARCHIVE'),
                         'optional screenshot captures')
    def test_known_occupied_and_covered_across_mats(self):
        for name, expected in _ARCHIVE:
            group, rest = name.split('/')
            if group == 'live':
                filename = Path(os.environ['JADEN_LIVE5_ARCHIVE']) / (rest + '.png')
            else:
                filename = Path(os.environ['JADEN_ROUTE_ARCHIVE']) / (name + '.png')
            with Image.open(filename) as capture:
                image = capture.convert('RGB')
            for key, proof in zip(_KEYS, expected.replace(' ', ''), strict=True):
                self.assertIs(lanes.empty_at(image, *key), proof == 'Y', (name, key, proof))
