"""A filled main row does not make an unrelated bright zone legal."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from jaden_knight_landing import KnightLanding, _new_light
from jaden_lane_evidence import _slot_tile
import orb_duel as ui


class SharedLight(unittest.TestCase):
    def test_requires_both_caps_and_rails_not_a_color_or_an_occupied_core(self):
        source=Image.new('RGB',(1626,971),(105,115,130))
        x=714
        before=_slot_tile(source,x,424)
        for color,wanted in (((243,237,141),True),((243,243,243),False)):
            f=source.copy()
            for left in (676,738):f.paste(color,(left,423,left+13,518))
            for top in (422,507):f.paste(color,(684,top,745,top+9))
            self.assertEqual(_new_light(f,x,before),wanted)
        f=source.copy()
        for left in (676,738):f.paste((243,237,141),(left,423,left+13,518))
        for top in (422,507):f.paste((243,237,141),(684,top,745,top+9))
        self.assertFalse(_new_light(f,x,_slot_tile(f,x,424)))  # unchanged bright mat
        for box in ((692,415,735,438),(692,499,735,523),(670,432,691,506),
                    (736,432,758,506),(704,446,727,479)):
            altered=f.copy()
            altered.paste(source.crop(box),box)
            if box[0]==704:altered.paste('black',box)
            self.assertFalse(_new_light(altered,x,before),box)


@unittest.skipUnless(os.environ.get('JADEN_YUSEI_KNIGHT_LANDING_ARCHIVE'),
                     'saved Yusei shared placement')
class ArchivedKnightLanding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.root=Path(os.environ['JADEN_YUSEI_KNIGHT_LANDING_ARCHIVE'])

    def setUp(self):
        self.game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                                SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        self.game.stage='match'
        self.bot=self.game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(self.bot.observe_deck(self.read(1)))
        self.bot.begin(6)
        self.bot.position_checked=True

    def read(self,n):
        name=f'{n:03}.png' if isinstance(n,int) else f'{n}.png'
        with Image.open(self.root/name) as src:return src.convert('RGB')

    def step(self,n,now=None):
        frame=n if isinstance(n,Image.Image) else self.read(n)
        self.reader.begin_frame()
        with patch('orb_duel.time.monotonic',return_value=now if now is not None else n):
            return self.game.step(frame,self.reader)

    def approach(self):
        expected={121:'选择手牌 · fusion',122:'发动新宇结合',123:'选择高亮空位',
                  127:'选择融合怪兽 · knight',129:'选择融合素材 · neos',
                  131:'选择融合素材 · alias',132:'确认选择',133:'选择攻击表示'}
        for n in range(121,134):
            cmd=self.step(n)
            if n in expected:self.assertEqual(cmd[1],expected[n])
        self.assertIsNotNone(self.bot.knight_floor)
        self.assertIsNone(self.bot.knight_floor.ready_at)

    def test_real_fusion_attack_pose_and_two_late_highlights(self):
        self.approach()
        self.assertEqual(self.step(134)[1],'确认攻击表示')
        proof=self.bot.knight_floor
        self.assertEqual(proof.ready_at,134)
        first,late=self.read('wait-6'),self.read('wait-6-after-134')
        self.assertFalse(ui.placement(first,self.reader))
        self.assertFalse(ui.placement(late,self.reader))
        self.assertEqual([_new_light(first,x,old) for x,old in proof.tiles.items()],[True,False])
        self.assertEqual([_new_light(late,x,old) for x,old in proof.tiles.items()],[True,True])
        self.assertEqual(self.step(first,137),(ui.px(709,466),'选择高亮空位'))
        self.assertTrue(proof.committed)
        self.assertIsNone(self.step(late,140))  # no second placement during the same prompt
        with patch.object(proof,'committed',False):
            self.assertEqual(self.step(late,140),(ui.px(917,466),'选择高亮空位'))
        self.assertNotEqual(self.step(135),(ui.px(917,466),'选择高亮空位'))

    def test_real_pair_does_not_authorize_a_click_without_position_receipt(self):
        self.approach()
        late=self.read('wait-6-after-134')
        self.assertIsNone(self.step(late,134))
        # Identical titles and active footer, but right/defense option chosen.
        defense=self.read(134)
        left,right=(601,389,817,583),(817,389,1033,583)
        other=defense.crop(right)
        defense.paste(defense.crop(left),right)
        defense.paste(other,left)
        self.step(defense,134)
        proof=self.bot.knight_floor
        self.assertIsNone(proof.ready_at)
        self.assertIsNone(self.step(late,137))
        self.assertFalse(proof.committed)
        # An occupied pre-activation shared zone cannot mint the floor proof.
        pre=self.read(121)
        pre.paste(self.read(135).crop((880,424,961,517)),(880,424))
        self.reader.begin_frame()
        self.assertIsNone(KnightLanding.remember(self.bot,pre,self.reader))

    def test_witness_cannot_land_on_old_light_other_card_or_changed_board(self):
        self.approach()
        self.step(134)
        proof=self.bot.knight_floor
        f=self.read('wait-6-after-134')
        pre=self.read(121)
        for box in ((25,550,352,588),(659,310,950,333),(921,101,1067,127),
                    (690,450,732,494),(788,542,837,588)):
            changed=f.copy()
            changed.paste('black',box)
            self.assertIsNone(self.step(changed,137),box)
        for left,right in (((674,411,755,439),(872,411,956,439)),
                           ((674,500,755,518),(872,500,956,518)),
                           ((668,430,693,494),(866,430,891,494))):
            changed=f.copy()
            for box in (left,right):changed.paste(pre.crop(box),box)
            self.assertIsNone(self.step(changed,137))
        # False straight rails on any row must not steal the bound prompt.
        fake=f.copy()
        rect=(655,411,965,524)
        fake.paste(pre.crop(rect),rect)
        for x in (773,851):fake.paste((248,225,84),(x,526,x+3,606))
        self.reader.begin_frame()
        self.assertTrue(ui.placement(fake,self.reader))
        self.assertIsNone(self.step(fake,137))
        with patch.object(self.bot,'materials',['neos','gardna']):
            self.assertIsNone(self.step(f,137))
        self.assertIsNone(self.step(f,150))
        self.assertFalse(proof.committed)
        self.bot.begin(7)
        self.assertIsNone(self.bot.knight_floor)
