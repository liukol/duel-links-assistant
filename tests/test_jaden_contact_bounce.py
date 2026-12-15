"""A raised Miracle Contact is not a second physical Neos Fusion."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
import numpy as np
import orb_duel as ui


class ContactBounce(unittest.TestCase):
    def test_only_one_unchanged_verified_pair(self):
        j=ui.Jaden({})
        j.begin(3)
        j.routes=SimpleNamespace(approved=True)
        j.target=('fusion','instant')
        j.hand_point=ui.px(815,903)
        j.action_time=ui.time.monotonic()
        other=('instant',ui.px(727,903))
        ghost=('fusion',ui.px(820,912))
        original=Image.new('RGB',(1626,971))
        rng=np.random.default_rng(185)
        for x,y,w,h in ((1161,678,424,220),(714,889,29,27),(780,547,67,67)):
            original.paste(Image.fromarray(rng.integers(0,256,(h,w,3),np.uint8)),(x,y))
        now=original.copy()
        now.paste(original.crop((780,547,847,614)),(782,852))
        words={(25,550,152,588):'奇迹接触',(584,232,728,268):'奇迹接触',
               (973,61,1050,103):'回合3',(921,101,1067,127):'你行动步骤',
               (770,732,858,778):'放置',(766,735,854,768):'放置'}
        reader=object()
        self.enterContext(patch.object(ui,'line',side_effect=lambda f,r,box,*a:words.get(box,'')))
        self.enterContext(patch.object(ui,'phase_visible',side_effect=lambda frame:frame is not original))
        cards=self.enterContext(patch.object(ui,'card_matches',return_value=[other]))

        def capture():
            return ui._ClosedContact.capture(j,original,reader,3,'奇迹接触','#放')

        self.assertIsNone(capture())  # first physical copy is still untried
        j.rejected_hand={'instant':[other[1]]}
        for box in words:
            with patch.dict(words,{box:''}):self.assertIsNone(capture())
        with patch.dict(words,{(844,733,928,778):'放置'}):self.assertIsNone(capture())
        receipt=capture()
        lifted=[('instant',ui.px(727,919)),('instant',ui.px(816,901))]
        cards.return_value=lifted
        self.assertEqual(receipt.duplicate(now,reader,3,[other,ghost]),ghost[1])
        for hand in ([ghost],[other,ghost,other],[other,('fusion',ui.px(830,912))],
                     [('instant',ui.px(718,903)),ghost],[other,('poly',ghost[1])]):
            self.assertIsNone(receipt.duplicate(now,reader,3,hand))
        for box in ((1161,678,1585,898),(714,889,743,916),(782,852,849,919)):
            bad=now.copy()
            bad.paste('black',box)
            self.assertIsNone(receipt.duplicate(bad,reader,3,[other,ghost]))
        self.assertIsNone(receipt.duplicate(now,reader,5,[other,ghost]))
        with patch.object(receipt,'sent',ui.time.monotonic()-5):
            self.assertIsNone(receipt.duplicate(now,reader,3,[other,ghost]))
        cards.return_value=[lifted[0]]
        self.assertIsNone(receipt.duplicate(now,reader,3,[other,ghost]))
        j.closed_contact=receipt
        j.step(now,reader,'你抽牌步骤',3)
        self.assertIsNone(j.closed_contact)


class Archive(unittest.TestCase):
    def prepare(self,variable,turn):
        from duel_assist import OCRReader
        reader=OCRReader()
        root=Path(os.environ[variable])

        def read(n):
            reader.begin_frame()
            with Image.open(root/f'{n:03}.png') as src:return src.convert('RGB')

        game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                          SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        j=game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(read(1)))
        j.begin(turn)
        j.summoned=j.position_checked=True
        return game,j,read,reader

    @unittest.skipUnless(os.environ.get('JADEN_BAKURA_PLACEMENT_ARCHIVE'),'saved Bakura night mat')
    def test_no_third_probe_but_real_fusion_still_checked(self):
        game,j,read,reader=self.prepare('JADEN_BAKURA_PLACEMENT_ARCHIVE',3)
        j.set_turn['cyclone']=1
        probes=['选择手牌 · instant','收起卡片']*2
        for n,label in enumerate(probes,22):
            self.assertEqual(game.step(read(n),reader)[1],label)
        self.assertIsNotNone(j.closed_contact)
        bounced=read(26)
        hand=ui.card_matches(bounced,True)
        self.assertEqual(dict(hand)['fusion'],ui.px(820,912))
        self.assertEqual(ui.line(read(27),reader,(584,232,728,268),.95),'奇迹接触')
        # Same ordinary labels and exact candidate coordinates, but a real
        # replacement card from T5. Do not veto it on an x-coordinate alone.
        replaced=bounced.copy()
        replaced.paste(read(45).crop((719,810,800,957)),(770,823))
        self.assertEqual(ui.card_matches(replaced,True),hand)
        self.assertIsNone(j.closed_contact.duplicate(replaced,reader,3,hand))
        reader.begin_frame()
        self.assertEqual(game.step(bounced,reader)[1],'打开阶段菜单')
        self.assertIsNone(j.closed_contact)
        self.assertNotIn('fusion',j.tried)
        self.assertNotIn('fusion',j.rejected_hand)
        j.begin(5)
        j.position_checked=True
        for n,label in enumerate(probes+['选择手牌 · fusion','发动新宇结合'],41):
            self.assertEqual(game.step(read(n),reader)[1],label)

    @unittest.skipUnless(os.environ.get('JADEN_KAIBA_POLY_ARCHIVE'),'saved Kaiba DM opener')
    def test_different_spell_after_set_only_poly(self):
        game,j,read,reader=self.prepare('JADEN_KAIBA_POLY_ARCHIVE',2)
        for n,label in enumerate(['选择手牌 · poly','收起卡片','选择手牌 · fusion','发动新宇结合'],9):
            self.assertEqual(game.step(read(n),reader)[1],label)
            self.assertIsNone(j.closed_contact)
