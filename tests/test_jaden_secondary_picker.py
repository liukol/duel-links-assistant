"""The real archive has offers for five, but NO selected examples of these five.

Real source menu, zone badges, portraits, counterpart negatives and other
monsters' selected states are from user-approved local duel archives only.
Tests named composite reassemble real slots over real panel backgrounds and
draw hypothetical details. They test the contract, not real selection recall.
"""
from dataclasses import replace
from functools import lru_cache
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import jaden_secondary_picker as p
from jaden_secondary_picker_review import _EX


class Contract(unittest.TestCase):
    def setUp(self):
        self.img = Image.new('RGB', (1626, 971), (48, 48, 48))
        self.reader = object()
        self.text = {
            (973, 61, 1050, 103): '回合2', (921, 101, 1067, 127): '你行动步骤',
            (777, 882, 851, 922): '确认', (1243, 811, 1360, 837): '发动[奇迹接触]',
            p._LEFT: '奇迹接触', (482, 538, 881, 570): '选择一个融合怪兽特殊召唤。',
        }
        self.portraits = {}
        self.addtile('magma', 545)
        for stub in [
            patch.object(p.ui, 'line', side_effect=lambda f, r, b, m: self.text.get(b, '')),
            patch.object(p, '_identify', side_effect=lambda f, x, y: self.portraits.get((x, y))),
            patch.object(p, '_matches', return_value=True),
        ]:
            stub.start()
            self.addCleanup(stub.stop)

    def addtile(self, key, x, selected=False):
        self.portraits[x, 638] = key
        for dx in (-37, 37):
            rgb = (95, 129, 120) if selected else (20, 50, 195)
            self.img.paste(rgb, (x+dx-2, 614, x+dx+2, 664))
        self.img.paste(Image.fromarray(_EX*255).convert('RGB'), (x-29, 685))
        self.img.paste(p._SPEC[key][-1], (x+24, 598, x+30, 604))
        self.text[x+3, 583, x+20, 606] = str(p._SPEC[key][0])

    def choose(self):
        slot, = p.options(self.img, self.reader, 'instant')
        self.addtile('magma', 545, True)
        self.img.paste((7, 70, 200), (692, 883, 931, 919))
        self.img.paste(p._BIG['fire'], (96, 594, 121, 618))
        self.text.update({
            p._LEFT: '元素一英雄熔岩新宇侠', p._MIDDLE: '元素一英雄熔岩新宇侠',
            (627, 264, 657, 306): '9', (730, 266, 1034, 311): 'ATK/3000DEF/2500',
        })
        return slot

    def why(self, slot=None):
        return p.diagnose(self.img, self.reader, 'instant', 'magma' if slot else None, slot)

    def test_supported_sources_are_explicit(self):
        for target in p.RECIPES:
            self.assertTrue(p.capable('instant', target))
            for source in ('poly', 'fusion', 'direct', None):
                self.assertFalse(p.capable(source, target))
        self.assertFalse(p.capable('instant', 'brave'))
        self.assertEqual(p.options(self.img, self.reader, 'poly'), ())
        self.assertEqual(p.options(None, None, 'instant'), ())
        self.assertFalse(p.confirmed(self.img, self.reader, 'instant', None, None))
        self.assertEqual(p.diagnose(self.img, self.reader, 'fusion', 'storm'), 'illegal_recipe')

    def test_source_turn_and_heading(self):
        self.assertEqual(self.why(), '')
        for rect, wrong, reason in (
            ((1243, 811, 1360, 837), '发动[奇迹结合]', 'wrong_source_log'),
            ((921, 101, 1067, 127), '对手行动步骤', 'wrong_turn'),
            (p._LEFT, '新宇结合', 'wrong_source_name'),
            ((482, 538, 881, 570), '选择卡送去墓地。', 'wrong_prompt'),
            ((777, 882, 851, 922), '取消', 'wrong_button'),
            ((548, 583, 565, 606), '7', 'slot_level'),
        ):
            with patch.dict(self.text, {rect: wrong}):
                self.assertEqual(self.why(), reason, rect)

    def test_name_stats_level_and_source_must_stay_bound(self):
        slot = self.choose()
        self.assertEqual(self.why(slot), '')
        self.assertTrue(p.confirmed(self.img, self.reader, 'instant', 'magma', slot))
        self.assertEqual(self.why(replace(slot, turn=4)), 'unbound_slot')
        self.assertEqual(self.why(replace(slot, proof=b'')), 'unbound_slot')
        self.assertFalse(p.confirmed(self.img, self.reader, 'instant', 'storm', slot))
        self.assertEqual(self.why(replace(slot, x=652)), 'wrong_highlight')
        for box, bad, why in (
            (p._LEFT, '元素一英雄混沌新宇侠', 'name_mismatch'),
            (p._MIDDLE, '元素一英雄勇猛新宇侠', 'name_mismatch'),
            ((58, 587, 91, 625), '7', 'detail_level'),
            ((730, 266, 1034, 311), 'ATK/3000DEF/2000', 'stats_mismatch'),
        ):
            with patch.dict(self.text, {box: bad}):
                self.assertEqual(self.why(slot), why)
        self.img.paste(p._BIG['light'], (96, 594, 121, 618))
        self.assertEqual(self.why(slot), 'detail_attribute')

    def test_reject_rail_zone_and_attribute_mismatch(self):
        self.img.paste((186, 19, 18), (506, 614, 510, 664))
        self.assertEqual(self.why(), 'missing_rail')
        self.addtile('magma', 545)
        self.img.paste((0, 0, 0), (516, 685, 530, 694))
        self.assertEqual(self.why(), 'slot_zone')
        self.addtile('magma', 545)
        self.img.paste(p._SPEC['chaos'][-1], (569, 598, 575, 604))
        self.assertEqual(self.why(), 'slot_attribute')

    def test_extra_duplicates_and_double_highlights(self):
        slot = self.choose()
        self.addtile('magma', 652)
        self.assertEqual(self.why(slot), 'duplicate_extra')
        self.addtile('chaos', 652, True)
        self.assertEqual(self.why(slot), 'wrong_highlight')

    def test_exact_sibling_and_body_proof(self):
        slot = self.choose()
        self.img.putpixel((544, 638), (1, 2, 3))
        self.assertEqual(self.why(slot), 'different_grid')
        self.img.putpixel((544, 638), (48, 48, 48))
        self.addtile('glow', 652)
        self.assertEqual(self.why(slot), 'different_grid')


class OCR:
    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR
        self.engine = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
        self.cache = {}

    def recognize(self, image, line=False):
        token = image.size, image.tobytes()
        if token not in self.cache:
            self.cache[token] = self.engine(np.asarray(image), use_det=False, use_cls=False)[0] or []
        return self.cache[token]


def get(path):
    with Image.open(Path(os.environ['JADEN_PICKER_ARCHIVE']) / (path + '.png')) as f:
        return f.convert('RGB')


@lru_cache(None)
def shot(n):
    return get(f'174804-fd33a84/01-{n:03d}')


SRC = {'dolphin': 0, 'hummingbird': 1, 'mole': 2, 'moss': 3, 'panther': 4, 'scarab': 5, 'neos': 6}


def label(im, box, value, size=20):
    left, top, right, bottom = box
    d = ImageDraw.Draw(im)
    d.rectangle((left, top, right-1, bottom-1), fill=(14, 48, 78))
    font = ImageFont.truetype(r'C:\Windows\Fonts\msyhbd.ttc', size)
    d.text((left+8, (top+bottom)//2), value, fill='white', font=font, anchor='lm')


def normal(source='instant', target=None, remaining=(), previous=None):
    base = shot(5 if target is None else 7).copy()
    if source == 'fusion':
        sample = shot(16 if target is None else 18)
        for rect in ((482, 538, 881, 570), (1155, 777, 1600, 885), p._LEFT):
            base.paste(sample.crop(rect), rect)
    if source == 'fusion' and target is None:
        base.paste((32, 34, 40), (480, 579, 990, 697))  # exclude all the 9-stars
    if target:
        label(base, p._LEFT, p.names(previous or target)[0])
        base.paste((32, 34, 40), (480, 579, 1142, 823))
        for i, key in enumerate(remaining):
            x, y = p._GRID[SRC[key]]
            a, b = p._GRID[i]
            base.paste(shot(7).crop((x-46, y-56, x+47, y+58)), (a-46, b-56))
            if source == 'fusion' and key != 'neos':
                base.paste(shot(18).crop((501, 667, 528, 694)), (a-44, b+29))
    return base


def select(base, i, key):
    im = base.copy()
    x, y = p._GRID[i]
    for dx in (-37, 37):
        im.paste((95, 129, 120), (x+dx-2, y-24, x+dx+3, y+26))
    rect = (675, 865, 945, 934)
    im.paste(shot(6).crop(rect), rect)
    # Large detail card is reconstructed from the *individual* small tile.
    # Generated heading text and stats are hypotheses, not collected UI.
    im.paste(im.crop((x-25, y-27, x+27, y+25)).resize((215, 214)), (137, 149))
    lv, atk, df, attr, _ = p._SPEC[key]
    im.paste(p._BIG.get(attr, (58, 144, 101)), (96, 594, 121, 618))
    for box in (p._LEFT, p._MIDDLE):
        label(im, box, p.names(key)[0])
    label(im, (627, 264, 657, 306), str(lv))
    label(im, (58, 587, 91, 625), str(lv))
    label(im, (730, 266, 1034, 311), f'ATK/{atk}    DEF/{df}')
    return im


@unittest.skipUnless(os.environ.get('JADEN_PICKER_ARCHIVE'), 'optional local duel archive')
class Archive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = OCR()

    def test_real_offers_and_contradictory_selections(self):
        stems = (
            '163937-4e3e60b/01-086', '165834-477e249/02-088', '172350-b8e3bbd/01-034',
            '172350-b8e3bbd/02-141', '174804-fd33a84/01-005', '184136-fabc89c/02-050',
            '184136-fabc89c/03-071', '194655-de24672/01-031', '194655-de24672/02-125',
            '201818-5dc9356/01-073',
        )
        for stem in stems:
            frame = get(stem)
            slots = p.options(frame, self.r, 'instant')
            self.assertEqual({s.key for s in slots}, set(p.RECIPES) - (
                {'magma'} if stem.endswith('02-125') else set()), stem)
            self.assertEqual(len(slots), len({s.key for s in slots}))
            after = get(stem[:-3] + f'{int(stem[-3:])+1:03d}')
            for s in slots:
                self.assertEqual(s.zone, 'extra')
                self.assertFalse(p.confirmed(after, self.r, 'instant', s.key, s))
            self.assertFalse(p.options(after, self.r, 'instant'))
            self.assertFalse(p.options(frame, self.r, 'fusion'))
        for k in (4, 7, 16, 18):
            self.assertFalse(p.options(shot(k), self.r, 'instant'))
        self.assertFalse(p.options(shot(16), self.r, 'fusion'))
        self.assertFalse(p.options(get('201818-5dc9356/01-030'), self.r, 'fusion'))

    def test_real_material_evidence_is_not_a_route(self):
        # 007 was a Brave picker. The six raw Spacian templates and original
        # Neos are valid, but the wrong preceding monster is a hard veto.
        f = shot(7)
        for key, idx in SRC.items():
            x, y = p._GRID[idx]
            self.assertEqual(p._identify(f, x, y), key)
            self.assertEqual(p._tile(f, self.r, key, x, y), '')
            self.assertEqual(p.ui._material_zone(f, x, y), 'hand' if key == 'neos' else 'grave')
        for k in p.RECIPES:
            self.assertEqual(p.diagnose(f, self.r, 'instant', k), 'wrong_prior_card')
        self.assertEqual(p.previous(shot(8), self.r), 'neos')
        self.assertEqual(p._detail(shot(8), self.r, 'neos'), '')
        self.assertEqual(p._detail(shot(10), self.r, 'mole'), '')
        self.assertEqual(p.diagnose(shot(9), self.r, 'instant', 'storm'), 'non_recipe_card')
        self.assertEqual(p._detail(get('194655-de24672/02-128'), self.r, 'neos'), '')
        # Real Grand material page. Same-name grave and field copies both
        # shown: visual identity only. The caller must check prior history.
        a, b = (get(f'194655-de24672/01-0{i}') for i in (35, 36))
        first, second = p.options(a, self.r, 'instant', 'magma')
        self.assertEqual([(s.key, s.zone) for s in (first, second)],
                         [('mole', 'grave'), ('mole', 'field')])
        self.assertTrue(p.confirmed(b, self.r, 'instant', 'magma', first))
        self.assertFalse(p.confirmed(b, self.r, 'instant', 'magma', second))
        self.assertFalse(p.confirmed(b, self.r, 'instant', 'magma', replace(first, zone='field')))

    @unittest.skipUnless(Path(r'C:\Windows\Fonts\msyhbd.ttc').exists(), 'local Chinese font')
    def test_composite_extra_and_every_reordered_material_with_real_ocr(self):
        for source in ('instant', 'fusion'):
            base = normal(source)
            choices = p.options(base, self.r, source)
            self.assertEqual(len(choices), 5 if source == 'instant' else 2)
            for s in choices:
                target = s.key
                a = select(base, p._GRID.index((s.x, s.y)), target)
                self.assertTrue(p.confirmed(a, self.r, source, target, s),
                                (target, p.diagnose(a, self.r, source, target, s)))
                recipe = p.RECIPES[target]
                for i, key in enumerate(recipe):
                    prior = recipe[i-1] if i else target
                    f = normal(source, target, recipe[i:], prior)
                    self.assertEqual(p.previous(f, self.r), prior)
                    slots = p.options(f, self.r, source, target)
                    self.assertEqual([x.key for x in slots], list(recipe[i:]))
                    detail = select(f, 0, key)
                    self.assertTrue(p.confirmed(detail, self.r, source, target, slots[0]),
                                    (source, target, key, p.diagnose(
                                        detail, self.r, source, target, slots[0])))
                    self.assertFalse(p.confirmed(detail, self.r, source, target, s))
                    self.assertFalse(p.confirmed(detail, self.r, 'poly', target, slots[0]))
                    # Borrowing another card's full-size art invalidates both headings.
                    detail.paste(shot(6).crop((137, 149, 352, 363)), (137, 149))
                    self.assertFalse(p.confirmed(detail, self.r, source, target, slots[0]))
