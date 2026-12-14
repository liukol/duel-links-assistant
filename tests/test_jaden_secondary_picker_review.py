"""Synthetic selection structures are NOT observations of a selected Flare/Glow.

Set JADEN_PICKER_ARCHIVE to the directory containing the dated local duels
for the real, read-only archive test. No screenshots or hand histories ship.
"""
from dataclasses import replace
import os
from pathlib import Path
import unittest

import cv2
import numpy as np
from PIL import Image

from jaden_extra import EXTRA_ART
import jaden_secondary_picker_review as picker


def render(key, selected=False):
    """Deliberately synthetic tiles and OCR. No claim of selected-state recall."""
    img = Image.new('RGB', (1626, 971), (35, 35, 35))
    if selected:
        img.paste((0, 75, 162), (692, 883, 931, 919))
        img.paste(picker._DETAILS[key], (96, 594, 121, 618))
        art = Image.fromarray(np.asarray(EXTRA_ART[key], np.uint8))
        img.paste(art.resize((231, 228), Image.Resampling.NEAREST), (127, 142))
    tile(img, key, 545, 638, selected)
    return picker.SavedFrame('constructed', 1 + int(selected), 2, img)


def tile(img, key, x, y, selected=False):
    pic = cv2.resize(np.asarray(EXTRA_ART[key], np.uint8), (54, 54), interpolation=cv2.INTER_CUBIC)
    img.paste(Image.fromarray(pic), (x-27, y-28))
    img.paste(picker._ATTRIBUTE[key], (x+24, y-40, x+30, y-34))
    img.paste(Image.fromarray(picker._EX*255).convert('RGB'), (x-29, y+47))
    for dx in (-37, 37):
        color = (94, 123, 115) if selected else (10, 20, 210)
        img.paste(color, (x+dx-1, y-24, x+dx+1, y+26))


def synthetic(key, overrides=None):
    name = '元素一英雄' + picker._NAMES[key]

    def read(im, box):
        selected = im.getpixel((700, 900))[2] > 100
        lookup = {
            (973, 61, 1050, 103): '回合2', (921, 101, 1067, 127): '你行动步骤',
            (482, 538, 881, 570): '选择一个融合怪兽特殊召唤。', (777, 882, 851, 922): '确认',
            (1243, 811, 1360, 837): '发动[奇迹接触]',
            (25, 550, 352, 588): name if selected else '奇迹接触',
            (584, 232, 980, 268): name, (627, 264, 657, 306): '7',
            (730, 266, 1034, 311): 'ATK/2500DEF/2000', (548, 583, 565, 606): '7',
        }
        return (overrides or {}).get(box, (lookup.get(box, ''), .99))
    return read


class Structures(unittest.TestCase):
    def test_same_entity_only_reports_structure(self):
        for key in ('flare', 'glow'):
            before, after = render(key), render(key, True)
            result = picker.review_picker(before, key, synthetic(key), after)
            self.assertEqual((result.status, result.cell), ('structure_only', (1, 1)))
            self.assertFalse(result.automatic)
            self.assertFalse(result.selection_verified)

    def test_no_stale_pairs_or_cross_turn_reuse(self):
        before, after = render('flare'), render('flare', True)
        for other in (replace(after, number=4), replace(after, duel='other'),
                      replace(after, turn=4), replace(after, image=before.image)):
            self.assertEqual(picker.review_picker(before, 'flare', synthetic('flare'), other).status,
                             'rejected')

    def test_no_duplicate_or_foreign_copy(self):
        for issue in ('duplicate', 'red', 'ex', 'attribute'):
            b = render('flare')
            if issue == 'duplicate':
                tile(b.image, 'flare', 652, 638)
            if issue == 'red':
                for x in (508, 582):
                    b.image.paste((210, 0, 0), (x-1, 611, x+1, 666))
            if issue == 'ex':
                b.image.paste((0, 0, 0), (516, 685, 530, 694))
            if issue == 'attribute':
                b.image.paste(picker._ATTRIBUTE['glow'], (569, 598, 575, 604))
            self.assertEqual(picker.review_picker(b, 'flare', synthetic('flare')).status,
                             'rejected', issue)

    def test_turn_source_title_level_attribute_and_stats_are_not_interchangeable(self):
        b, a = render('glow'), render('glow', True)
        for box, bad in [
            ((973, 61, 1050, 103), ('回合3', .99)),
            ((921, 101, 1067, 127), ('对手行动步骤', .99)),
            ((482, 538, 881, 570), ('选择怪兽移回其拥有者的牌组。', .99)),
            ((1243, 811, 1360, 837), ('发动[奇迹结合]', .99)),
            ((548, 583, 565, 606), ('9', .99)), ((548, 583, 565, 606), ('7', .80)),
            ((584, 232, 980, 268), ('元素一英雄勇猛新宇侠', .99)),
            ((730, 266, 1034, 311), ('ATK/2500DEF/1000', .99))]:
            self.assertEqual(picker.review_picker(b, 'glow', synthetic('glow', {box: bad}), a).status,
                             'rejected', box)
        a.image.paste(picker._DETAILS['flare'], (96, 594, 121, 618))
        self.assertEqual(picker.review_picker(b, 'glow', synthetic('glow'), a).status, 'rejected')

    def test_highlight_does_not_override_a_changed_grid_or_portrait(self):
        b, a = render('flare'), render('flare', True)
        for other in (render('glow', True), render('flare', True)):
            if other.image.getpixel((99, 600)) == picker._DETAILS['flare']:
                tile(other.image, 'glow', 652, 638)
            result = picker.review_picker(b, 'flare', synthetic('flare'), other)
            self.assertEqual(result.reason, 'changed_grid')
        a.image.paste((35, 35, 35), (127, 142, 358, 370))
        self.assertEqual(picker.review_picker(b, 'flare', synthetic('flare'), a).status, 'rejected')

    def test_two_highlights_and_stale_log_are_both_rejected(self):
        b, a = render('flare'), render('flare', True)
        tile(b.image, 'glow', 652, 638)
        tile(a.image, 'glow', 652, 638, True)
        pair = picker.review_picker(b, 'flare', synthetic('flare'), a)
        self.assertEqual(pair.reason, 'wrong_selection_or_owner')
        stale = synthetic('flare', {(1243, 811, 1360, 837): ('发动[新宇结合]', .98),
                                    (1243, 480, 1360, 506): ('发动[奇迹接触]', .98)})
        self.assertEqual(picker.review_picker(b, 'flare', stale).status, 'rejected')


@unittest.skipUnless(os.environ.get('JADEN_PICKER_ARCHIVE'), 'optional local saved images')
class SavedScreens(unittest.TestCase):
    def test_actual_offers_and_wrong_selections(self):
        from rapidocr_onnxruntime import RapidOCR
        root = Path(os.environ['JADEN_PICKER_ARCHIVE'])
        engine = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
        memory = {}

        def read(im, box):
            crop = im.crop(box)
            token = (crop.size, crop.tobytes())
            if token not in memory:
                lines = engine(np.asarray(crop), use_det=False, use_cls=False)[0] or []
                memory[token] = lines[0] if len(lines) == 1 else None
            return memory[token]

        def load(path):
            with Image.open(root / (path+'.png')) as pic:
                return pic.convert('RGB')

        for k, n in [('flare', 7), ('glow', 8)]:
            im = load('extra-details/extra-' + str(n))
            self.assertEqual(picker._text(read, im, (25, 550, 352, 588)), '元素一英雄'+picker._NAMES[k])
            self.assertEqual(picker._text(read, im, (58, 587, 91, 625)), '7')
            self.assertTrue(picker._color(im, (96, 594, 121, 618), picker._DETAILS[k]))
            art = np.asarray(im.crop((127, 142, 358, 370)).resize((8, 8)), dtype=float)
            self.assertGreater(np.corrcoef(art.ravel(), np.ravel(EXTRA_ART[k]))[0, 1], .92)

        pairs = (
            ('163937-4e3e60b/01-086', 10), ('165834-477e249/02-088', 4),
            ('172350-b8e3bbd/01-034', 4), ('172350-b8e3bbd/02-141', 10),
            ('174804-fd33a84/01-005', 2), ('184136-fabc89c/02-050', 1),
            ('184136-fabc89c/03-071', 3), ('194655-de24672/01-031', 4),
            ('194655-de24672/02-125', 6), ('201818-5dc9356/01-073', 9),
        )
        for stem, turn in pairs:
            n = int(stem[-3:])
            before = picker.SavedFrame(stem[:-3], n, turn, load(stem))
            after = replace(before, number=n+1, image=load(stem[:-3] + f'{n+1:03d}'))
            shifted = stem.endswith('02-125')
            for key, expected in [('flare', (1, 5) if shifted else (1, 6)),
                                  ('glow', (1, 6) if shifted else (2, 1))]:
                candidate = picker.review_picker(before, key, read)
                self.assertEqual((candidate.status, candidate.cell), ('candidate', expected), stem)
                rejected = picker.review_picker(before, key, read, after)
                self.assertEqual(rejected.reason, 'wrong_selection_or_owner', stem)
            self.assertEqual(picker.review_picker(before, 'magma', read).status, 'rejected')

        # Chain, material, Neos Fusion, and Miracle Fusion are not this picker.
        for stem, turn in [('174804-fd33a84/01-004', 2), ('174804-fd33a84/01-007', 2),
                           ('174804-fd33a84/01-016', 2), ('194655-de24672/02-078', 4)]:
            frame = picker.SavedFrame(stem[:-3], int(stem[-3:]), turn, load(stem))
            self.assertEqual(picker.review_picker(frame, 'flare', read).status, 'rejected', stem)
