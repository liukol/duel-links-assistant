"""Miracle Fusion Knight EX confirmation on #17. Does not enter materials."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
import orb_duel as ui


@unittest.skipUnless(os.environ.get('JADEN_POLY_KNIGHT_ARCHIVE'),'saved 160147-f9ffbbd EX grid')
class PolyKnightArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.root=Path(os.environ['JADEN_POLY_KNIGHT_ARCHIVE'])

    def read(self,n):
        self.reader.begin_frame()
        stem=f'{n:03d}' if isinstance(n,int) else n
        with Image.open(self.root/(stem+'.png')) as src:return src.convert('RGB')

    def selected(self):
        game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                            SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        j=game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(self.read(1)))
        j.begin(4)
        j.summoned=j.position_checked=True
        j.fusion_type,j.fusion_source,j.materials='brave','fusion',['neos','gardna']
        for n,action in enumerate(('选择手牌 · poly','发动奇迹结合','跳过决斗对白',
                                   '选择融合怪兽 · knight'),54):
            self.assertEqual(game.step(self.read(n),self.reader)[1],action)
        unconfirmed=j.fusion_pick
        self.assertEqual(unconfirmed[:6],(4,'poly','knight',652,638,'deck'))
        self.assertIs(j.poly_knight_fade[0].pick,unconfirmed)
        return game,j,unconfirmed

    def test_both_real_highlight_pulses_only_confirm_once(self):
        for stem,age in (('wait-7',3.18),('wait-7-after-057',9.18)):
            g,j,_=self.selected()
            f=self.read(stem)
            self.assertEqual(ui._selected_own_slot(f,652,638),stem=='wait-7')
            self.assertEqual(ui._picker_marked(f,652,638,'own'),stem!='wait-7')
            with patch.object(j.poly_knight_fade[0],'sent',ui.time.monotonic()-age):
                self.assertEqual(g.step(f,self.reader),(ui.px(811,901),'确认选择'))
            self.assertIsNone(j.fusion_pick)
            self.assertIsNone(j.fusion_retry)
            self.assertFalse(j.waiting)
            self.assertEqual(j.materials,[])
            self.assertIsNone(g.step(self.read(stem),self.reader))
            self.assertIsNone(g.step(self.read('wait-7-after-057'),self.reader))

    def test_other_slot_or_changed_badge_cannot_confirm(self):
        g,j,receipt=self.selected()
        f=self.read('wait-7-after-057')
        other=f.copy()
        double=f.copy()
        for im in (other,double):
            for x in (759-37,759+37):
                im.paste((52,88,152),(x-2,610,x+3,666))
            self.assertTrue(ui._picker_marked(im,759,638,'own'))
        for x in (652-37,652+37):
            other.paste((9,51,185),(x-2,610,x+3,666))
        self.assertFalse(ui._picker_marked(other,652,638,'own'))
        self.assertTrue(ui._picker_marked(double,652,638,'own'))
        glyph=f.copy()
        glyph.paste((8,12,18),(612,669,626,677))
        # A recognisable deck badge is not enough: it must be the same EX glyph.
        self.assertEqual(ui._material_zone(glyph,652,638),'deck')
        other_art=f.copy()
        other_art.paste(f.crop((736,612,782,652)),(629,612))
        for bad in (other,double,glyph,other_art):
            self.reader.begin_frame()
            with patch.object(j.poly_knight_fade[0],'sent',ui.time.monotonic()-8):
                self.assertIsNone(g.step(bad,self.reader))
                self.assertIs(j.fusion_pick,receipt)
        with patch.object(j.poly_knight_fade[0],'sent',ui.time.monotonic()-16):
            self.assertIsNone(g.step(self.read('wait-7'),self.reader))
            self.assertIs(j.fusion_pick,receipt)

    def test_material_page_wrong_name_and_grey_footer_are_not_confirm(self):
        g,j,receipt=self.selected()
        f=self.read('wait-7')
        bad=f.copy()
        footer=(681,876,944,926)
        bad.paste(self.read(57).crop(footer),footer)
        self.assertIs(ui._picker_ready(bad),False)
        self.reader.begin_frame()
        self.assertIsNone(g.step(bad,self.reader))
        read=ui.line
        for box,incorrect in (((482,538,881,570),'选择2个怪兽用作融合素材。'),
                              ((25,550,352,588),'元素一英雄勇猛新宇侠'),
                              ((584,232,826,268),'元素一英雄勇猛新宇侠')):
            self.reader.begin_frame()
            with patch.object(ui,'line',side_effect=lambda fr,r,rect,minimum=.82:
                              incorrect if rect==box else read(fr,r,rect,minimum)), \
                 patch.object(j.poly_knight_fade[0],'sent',ui.time.monotonic()-8):
                self.assertIsNone(g.step(f,self.reader))
                self.assertIs(j.fusion_pick,receipt)
        self.assertIsNone(g.step(self.read('last'),self.reader))  # no manual handoff recovery
        self.assertIs(j.fusion_pick,receipt)
