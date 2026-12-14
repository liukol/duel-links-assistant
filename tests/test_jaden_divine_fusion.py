import unittest
from unittest.mock import Mock,patch

from PIL import Image
import orb_duel as o


class DivineFusionTests(unittest.TestCase):
    def setUp(self):
        self.f=Image.new('RGB',(1626,971))
        self.j=o.Jaden({})
        self.j.begin(3)
        self.j.fusion_source='poly'
        for x in (508,582):self.f.paste((10,20,200),(x,610,x+2,667))
        self.r=Mock()

    def modal(self,title,options,focus='奇迹结合',slot=None):
        def line(frame,reader,rect,confidence):
            if rect==(25,550,152,588): return focus
            if rect==(745,882,883,927): return '确认'
            if rect==(548,583,565,606): return '7'
            return title
        with patch.object(o,'phase_visible',return_value=True), patch.object(o,'blue_ratio',side_effect=[.9,.1]), patch.object(o,'line',side_effect=line), patch.object(o,'card_matches',return_value=options), patch.object(o,'divine_fusion_slot',return_value=slot):
            return self.j.modal(self.f,self.r)

    def test_verified_divine_without_changing_default_brave_priority(self):
        title='选择一个融合怪兽特殊召唤。'
        pos=o.px(545,639)
        self.assertIsNone(self.modal(title,[],focus='奇迹接触',slot=pos))
        self.assertIsNone(self.modal(title,[('earth',pos)]))
        self.assertIn('brave',self.modal(title,[('brave',pos)],slot=pos)[1])
        self.j.waiting=False
        self.j.fusion_pick=None
        self.assertEqual(self.modal(title,[],slot=pos),(pos,'选择融合怪兽 · god'))

    def test_divine_uses_only_identified_eligible_material_and_permits_second_copy(self):
        self.j.fusion_type='god'
        pos=o.px(545,639)
        self.j.materials=['neos','mole','alias','brave']
        self.assertIsNone(self.modal('选择融合素材',[('gardna',pos)]))
        self.assertEqual(self.modal('选择融合素材',[('neos',pos)]),(pos,'选择融合素材 · neos'))
        self.j.waiting=False
        self.assertIsNone(self.modal('选择融合素材',[('neos',pos)]))

    def test_black_art_is_not_divine(self):
        self.assertIsNone(o.divine_fusion_slot(self.f))
