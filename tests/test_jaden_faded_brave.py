"""The Extra picker can open underneath the fading Neos Fusion illustration."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import orb_duel as ui


def rails(frame,x,col):
    for r in (x-37,x+37):frame.paste(col,(r-2,612,r+3,665))


class FadedBrave(unittest.TestCase):
    def test_only_the_original_copy_with_the_same_badge_and_grid(self):
        j=ui.Jaden({})
        j.begin(4)
        j.target=('fusion','fusion')
        frame=Image.new('RGB',(1626,971))
        frame.paste((5,142,230),(500,538,1140,539))
        frame.paste((6,106,186),(500,540,1140,566))
        frame.paste((16,100,175),(500,566,1140,571))
        frame.paste((0,100,195),(681,876,944,926))
        for x in (759,866):
            rails(frame,x,(9,51,185))
            frame.paste((185,150,95),(x-16,615,x+15,647))
            frame.paste((220,135,50),(x-35,673,x-17,685))
        self.enterContext(patch.object(ui,'_material_zone',return_value='deck'))
        cards=self.enterContext(patch.object(ui,'card_matches',return_value=[
            ('brave',ui.px(759,638)),('brave',ui.px(866,638))]))
        old=Image.blend(frame,Image.new('RGB',frame.size,(115,120,125)),.12)
        j.fusion_pick=(4,'fusion','brave',759,638,None,ui._fusion_art(old,759,638),'brave')
        receipt=ui._FusionRetry(j.fusion_pick,False,old)
        j.brave_fade=(receipt,ui._extra_icon(old,759,638))
        self.assertFalse(j._same_faded_brave(frame))
        weak=(52,88,152)
        rails(frame,866,weak)  # second physical copy selected
        self.assertFalse(j._same_faded_brave(frame))
        rails(frame,759,weak)  # both marked
        self.assertFalse(j._same_faded_brave(frame))
        rails(frame,866,(9,51,185))
        self.assertTrue(j._same_faded_brave(frame))
        for rect in [(716,668,746,697),(736,612,782,652),(843,612,889,652),(681,876,944,926)]:
            bad=frame.copy()
            bad.paste('black',rect)
            self.assertFalse(j._same_faded_brave(bad))
        cards.return_value=[('knight',ui.px(759,638)),('brave',ui.px(866,638))]
        self.assertFalse(j._same_faded_brave(frame))
        cards.return_value=[('brave',ui.px(759,638))]
        with patch.object(receipt,'sent',ui.time.monotonic()-16):
            self.assertFalse(j._same_faded_brave(frame))
        with patch.object(j,'fusion_pick',tuple(list(receipt.pick))):
            self.assertFalse(j._same_faded_brave(frame))
        j.begin(6)
        self.assertIsNone(j.brave_fade)


@unittest.skipUnless(os.environ.get('JADEN_ZANE_BRAVE_ARCHIVE'),'saved Zane Extra picker')
class ZaneArchive(unittest.TestCase):
    def test_original_turn_four_plus_conflicting_selections(self):
        from duel_assist import OCRReader
        reader=OCRReader()
        root=Path(os.environ['JADEN_ZANE_BRAVE_ARCHIVE'])

        def read(stem):
            reader.begin_frame()
            with Image.open(root/(stem+'.png')) as src:return src.convert('RGB')

        game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                          SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        j=game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(read('001')))
        j.begin(4)
        j.fusion_turn=j.set_turn['trap']=2
        labels=['选择手牌 · fusion','发动新宇结合','选择高亮空位','跳过决斗对白',
                '跳过卡片展示','选择融合怪兽 · brave']
        for n,label in enumerate(labels,55):
            self.assertEqual(game.step(read(f'{n:03}'),reader)[1],label)
        pick=j.fusion_pick
        self.assertEqual(pick[:6],(4,'fusion','brave',759,638,None))
        f=read('wait-4')
        self.assertEqual(ui._material_zone(f,759,638),'deck')
        self.assertGreater(np.abs(ui._fusion_art(f,759,638)-pick[6]).mean(),4)
        self.assertFalse(ui._selected_own_slot(f,759,638))
        self.assertTrue(ui._picker_marked(f,759,638,'own'))
        for change in ('swap','double','knight','heading','badge','enemy'):
            bad=f.copy()
            if change in ('swap','double'):
                rails(bad,866,(52,88,152))
                if change=='swap':rails(bad,759,(9,51,185))
            if change=='knight':bad.paste(f.crop((629,612,675,652)),(736,612))
            if change=='heading':bad.paste('black',(584,232,980,268))
            if change=='badge':bad.paste('black',(716,668,746,697))
            if change=='enemy':rails(bad,759,(216,29,20))
            reader.begin_frame()
            with self.subTest(change=change):
                self.assertIsNone(j._confirm_fusion_pick(bad,reader))
                self.assertIs(j.fusion_pick,pick)
        reader.begin_frame()
        self.assertEqual(game.step(f,reader),(ui.px(811,901),'确认选择'))
        self.assertFalse(j.waiting or j.fusion_pick or j.brave_fade)
        self.assertIsNone(game.step(read('wait-4'),reader))
