"""Read-only Yami archive: second-material choices on the same rainy mat."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
import orb_duel as ui


@unittest.skipUnless(os.environ.get('JADEN_YAMI_BRAVE_SECOND_ARCHIVE'),'saved Yami second-material grids')
class BraveSecondArchive(unittest.TestCase):
    def setUp(self):
        from duel_assist import OCRReader
        self.reader=OCRReader()
        self.root=Path(os.environ['JADEN_YAMI_BRAVE_SECOND_ARCHIVE'])

    def read(self,name):
        self.reader.begin_frame()
        with Image.open(self.root/(name+'.png')) as src:return src.convert('RGB')

    def bound_game(self,turn):
        game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                          SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        j=game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(self.read('001')))
        j.begin(turn)
        j.position_checked=True
        labels=('选择手牌 · fusion','发动新宇结合','跳过决斗对白','跳过卡片展示',
                '不追加连锁','选择融合怪兽 · brave','确认选择','选择融合素材 · neos','确认选择')
        for i,label in enumerate(labels,61 if turn==4 else 91):
            with patch.object(ui.time,'monotonic',return_value=100+i):
                self.assertEqual(game.step(self.read(f'{i:03}'),self.reader)[1],label)
        self.assertEqual(j.brave_proof,('neos',turn,'fusion'))
        self.assertIsNone(j.fusion_pick)
        return game,j

    def probe(self,j,frame,*,extra=()):
        self.reader.begin_frame()
        return j._brave_second_deck(frame,self.reader,[*ui.card_matches(frame),*extra])

    def test_actual_two_second_material_grids_and_safe_rejections(self):
        for turn,stem,after,kind in ((4,'wait-6','069','deck-alius-set-gardna'),
                                     (6,'wait-8','099','deck-alius-pair')):
            with self.subTest(turn=turn):
                game,j=self.bound_game(turn)
                f=self.read(stem)
                crops=ui.card_matches(f)
                self.assertTrue(any(k=='flare' and ui._picker_slot(p) is None for k,p in crops))
                self.assertFalse(j._last_brave_material(f,self.reader,crops,False))
                self.assertEqual(j._brave_fusion_page(f,self.reader),turn==4)
                self.assertEqual(self.probe(j,f),kind)
                self.assertEqual(self.probe(j,self.read(stem+'-after-'+after)),kind)
                self.assertIsNone(self.probe(j,f,extra=(('flare',ui.px(973,639)),)))
                for attr,value in (('target',('fusion','poly')),('brave_proof',None),
                                   ('observed_turn',turn+1),('fusion_turn',turn-1),
                                   ('materials',[]),('discard',True)):
                    with patch.object(j,attr,value):
                        self.assertIsNone(self.probe(j,f),attr)
                with patch.object(j.routes,'approved',False):
                    self.assertIsNone(self.probe(j,f))
                for box in ((482,538,881,570),(692,883,931,919),(962,612,979,658),
                            (509,666,528,693),(545,588,569,605)):
                    bad=f.copy()
                    bad.paste('white',box)
                    self.assertIsNone(self.probe(j,bad),box)
                if turn==4:
                    # Preserve owner rails and level while corrupting art or origin.
                    for box in ((842,620,888,658),(827,672,844,690),(869,583,886,606)):
                        bad=f.copy()
                        bad.paste('white',box)
                        self.assertIsNone(self.probe(j,bad),box)
                    bad=f.copy()
                    for edge in (866-53,866+53):
                        bad.paste((234,38,19),(edge-3,611,edge+4,665))
                    self.assertIsNone(self.probe(j,bad))
                else:
                    # An actual card at the next aligned position is not empty.
                    bad=f.copy()
                    with Image.open(self.root/'wait-6.png') as three:
                        bad.paste(three.crop((717,585,801,702)),(717,585))
                    self.assertIsNone(self.probe(j,bad))
                with patch.object(ui.time,'monotonic',return_value=200):
                    self.reader.begin_frame()
                    pos,label=game.step(f,self.reader)
                    self.assertEqual(label,'选择融合素材 · alias')
                    self.assertEqual(ui._picker_slot(pos),(545,639))
                    self.assertEqual(j.brave_proof,(kind,turn,'fusion'))
                    self.assertEqual(j.fusion_pick[:6],(turn,'fusion','alias',545,638,'deck'))
                    self.assertIsNone(game.step(self.read(stem+'-after-'+after),self.reader))

    def test_composited_blue_confirm_keeps_the_exact_physical_slot(self):
        # #18 has no post-click second-material frame. This test overlays
        # *real* selected rails, names and button from another game's frame
        # on #18. It is deliberately not a claim of live confirmation.
        donor=Path(os.environ.get('JADEN_BRAVE_SECOND_CONFIRM_FRAME',
                         self.root.parent/'150831-1233a3c'/'132.png'))
        if not donor.is_file():self.skipTest('need the selected Alius donor frame')
        with Image.open(donor) as src:blue=src.convert('RGB')
        self.reader.begin_frame()
        self.assertTrue(ui._picker_ready(blue))
        self.assertTrue(ui._selected_own_slot(blue,545,638))
        self.assertTrue(ui._fusion_name(blue,self.reader,'alias'))

        def compose(f,x):
            out=f.copy()
            for box in ((25,550,352,588),(584,232,980,268),(672,865,953,939)):
                out.paste(blue.crop(box),box[:2])
            for dx in (-37,37):
                out.paste(blue.crop((545+dx-3,609,545+dx+4,666)),(x+dx-3,609))
            return out

        for turn,stem in ((4,'wait-6'),(6,'wait-8')):
            with self.subTest(turn=turn):
                game,j=self.bound_game(turn)
                f=self.read(stem)
                with patch.object(ui.time,'monotonic',return_value=200):
                    self.assertEqual(game.step(f,self.reader)[1],'选择融合素材 · alias')
                pick=j.fusion_pick
                good=compose(f,545)
                wrong=compose(f,652)
                for tag in ('wrong-copy','title','art','both','not-selected','unrelated'):
                    bad=wrong.copy() if tag=='wrong-copy' else good.copy()
                    if tag=='title':bad.paste(f.crop((25,550,352,588)),(25,550))
                    if tag=='art':bad.paste('black',(526,614,565,650))
                    if tag=='both':
                        for dx in (-37,37):
                            box=(652+dx-3,609,652+dx+4,666)
                            bad.paste(wrong.crop(box),box[:2])
                    if tag=='not-selected':
                        for dx in (-37,37):
                            box=(545+dx-3,609,545+dx+4,666)
                            bad.paste(f.crop(box),box[:2])
                    # Pair-vs-Gardna topology cannot change after arming.
                    if tag=='unrelated':bad.paste('white',(849,621,880,659))
                    self.reader.begin_frame()
                    self.assertIsNone(j._confirm_fusion_pick(bad,self.reader),tag)
                    self.assertIs(j.fusion_pick,pick)
                self.reader.begin_frame()
                with patch.object(ui.time,'monotonic',return_value=201):
                    self.assertEqual(game.step(good,self.reader),(ui.px(811,901),'确认选择'))
                    self.assertIsNone(j.fusion_pick)
                    self.assertFalse(j.waiting)
                    self.assertIsNone(game.step(self.read(stem),self.reader))
