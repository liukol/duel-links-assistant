"""Only the bound same-copy Brave formation may use the centre floor delta."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from jaden_brave_center import BraveCenter
from jaden_lane_evidence import lit_vacancy
import orb_duel as ui


@unittest.skipUnless(os.environ.get('JADEN_KAIBA_BRAVE_CENTER_ARCHIVE'),
                     'saved Kaiba triangle mat')
class ArchivedBraveCenter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.root=Path(os.environ['JADEN_KAIBA_BRAVE_CENTER_ARCHIVE'])

    def read(self,n):
        name=f'{n:03}.png' if isinstance(n,int) else f'{n}.png'
        with Image.open(self.root/name) as src:return src.convert('RGB')

    def step(self,n,now=None):
        f=n if isinstance(n,Image.Image) else self.read(n)
        self.reader.begin_frame()
        with patch('orb_duel.time.monotonic',return_value=now if now is not None else n):
            return self.game.step(f,self.reader)

    def approach(self):
        self.game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                                SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        self.game.stage='match'
        self.bot=self.game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(self.bot.observe_deck(self.read(1)))
        self.bot.begin(3)
        self.bot.position_checked=True
        expected={50:'选择手牌 · fusion',51:'发动新宇结合',52:'选择高亮空位',
                  54:'选择融合怪兽 · brave',56:'选择融合素材 · neos',
                  58:'选择融合素材 · gardna',59:'确认选择',60:'选择攻击表示'}
        for n in range(50,61):
            command=self.step(n)
            if n in expected:self.assertEqual(command[1],expected[n])
        self.assertEqual(self.bot.neos_front[3].keys(),{813})
        self.assertIsNotNone(self.bot.brave_center)
        self.assertFalse(self.bot.brave_center.name)

    def test_both_real_frames_may_land_once_and_show_new_dialogue(self):
        for first,second in (('wait-2','wait-2-after-061'),('wait-2-after-061','wait-2')):
            with self.subTest(first=first):
                self.approach()
                self.assertEqual(self.step(61)[1],'确认攻击表示')
                f=self.read(first)
                self.reader.begin_frame()
                self.assertFalse(ui.placement(f,self.reader))
                self.assertFalse(ui._neos_glow(f,813,566,ui._neos_floor(self.read(50),813,566)))
                self.assertTrue(lit_vacancy(f,813,521,self.bot.brave_center.vacant))
                self.assertEqual(self.step(f,64),(ui.px(813,566),'选择高亮空位'))
                self.assertIsNone(self.bot.pending_neos_slot)
                self.assertTrue(self.bot.brave_center.used)
                # Even if scenery next triggers the legacy reader, do not
                # submit a second placement for this card.
                with patch.object(ui,'placement',return_value=(ui.px(709,566),'wrong')):
                    self.assertIsNone(self.step(second,70))
                self.assertEqual(self.step(62,71)[1],'跳过决斗对白')

    def test_requires_vacant_centre_and_the_actual_attack_receipt(self):
        self.approach()
        f=self.read('wait-2')
        self.assertIsNone(self.step(f,61))
        ground=self.bot.neos_front[3]
        spell=self.read(52)
        self.reader.begin_frame()
        self.assertIsNone(BraveCenter.remember(spell,self.reader,3,self.bot.hand_point,
                                              {**ground,714:ground[813]}))
        filled=spell.copy()
        filled.paste(spell.crop((878,518,953,601)),(773,518))
        self.reader.begin_frame()
        self.assertIsNone(BraveCenter.remember(filled,self.reader,3,self.bot.hand_point,ground))
        pose=self.read(61)
        a,b=(601,389,817,583),(817,389,1033,583)
        defense=pose.crop(b)
        pose.paste(pose.crop(a),b)
        pose.paste(defense,a)
        self.step(pose,61)
        self.assertFalse(self.bot.brave_center.name)
        self.assertIsNone(self.step(f,64))

    def test_no_stale_glow_wrong_material_or_changed_formation(self):
        self.approach()
        self.step(61)
        f=self.read('wait-2-after-061')
        for name,value in dict(materials=['neos','mole'],fusion_turn=2,
                               hand_point=ui.px(815,920)).items():
            with self.subTest(name=name),patch.object(self.bot,name,value),patch.object(
                    self.bot,'pending_neos_slot',('brave',61)):
                self.assertIsNone(self.step(f,64))
        for box in ((25,550,352,588),(657,310,959,331),(921,101,1067,127),
                    (688,442,726,477),(901,545,933,583),(791,658,835,701),(789,542,836,591)):
            bad=f.copy()
            bad.paste('black',box)
            self.assertIsNone(self.step(bad,64),box)
        # Keep the legal-looking left outline and restore the old outlined
        # centre with its static triangle from the actual pre-activation mat.
        stale=f.copy()
        area=(763,503,862,631)
        stale.paste(self.read(50).crop(area),area)
        with patch.object(ui,'placement',return_value=(ui.px(709,566),'wrong')):
            self.assertIsNone(self.step(stale,64))
        self.assertIsNone(self.step(f,77))
        self.assertFalse(self.bot.brave_center.used)
        self.bot.begin(4)
        self.assertIsNone(self.bot.brave_center)
