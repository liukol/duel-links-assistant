import unittest
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

import orb_duel as orb
from jaden_extra import EXTRA_ART
from jaden_features import FEATURES


class ExtraIdentityTests(unittest.TestCase):
    title='选择一个融合怪兽特殊召唤。'

    def setUp(self):
        self.frame=Image.new('RGB',(1626,971))
        self.frame.paste((170,20,220),(516,600,577,687))  # occupied but unknown
        self.j=orb.Jaden({})
        self.j.begin(2)
        self.j.fusion_source='fusion'
        self.j.fusion_turn=2
        for x in (508,582):self.frame.paste((15,30,205),(x,610,x+2,667))

    def modal(self,options,*,level='7',title=None,enabled=False):
        def line(frame,reader,rect,confidence):
            if rect in ((482,538,881,570),(482,538,642,570)):return title or self.title
            if rect==(745,882,883,927):return '确认'
            if rect==(548,583,565,606) and confidence>=.90:return level
            if rect==(973,61,1050,103):return '回合2'
            if rect==(921,101,1067,127):return '你行动步骤'
            if enabled and rect in ((25,550,352,588),(584,232,980,268)):return '元素一英雄新宇侠骑士'
            if rect==(25,550,352,588):return '元素一英雄新宇侠'
            if rect==(869,583,886,606):return '3'
            if rect==(762,583,779,606):return '3'
            return ''
        with (patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'blue_ratio',side_effect=[.9,.9 if enabled else .1]),
              patch.object(orb,'line',side_effect=line),
              patch.object(orb,'card_matches',return_value=options)):
            return self.j.modal(self.frame,None)

    def test_two_covered_reads_then_require_the_same_rank_and_identity(self):
        knight=('knight',orb.px(546,637))
        with patch.object(orb,'large_card',return_value=True):
            self.assertIsNone(self.modal([knight],title=self.title+'#'))
            self.assertIsNone(self.modal([knight],title=self.title+'##'))
            self.assertFalse(self.j.waiting)
            self.assertIsNone(self.modal([knight],level='9'))
            self.assertEqual(self.j.extra_cover_waits,2)
            self.assertEqual(self.modal([knight]),(knight[1],'选择融合怪兽 · knight'))
            self.assertIsNone(self.modal([knight],enabled=True))
        for x in (508,582):self.frame.paste((94,123,115),(x,610,x+2,667))
        self.assertEqual(self.modal([knight],enabled=True)[1],'确认选择')
        self.assertEqual(self.j.extra_cover_waits,0)

    def test_do_not_confirm_an_unobserved_pick_after_overlay(self):
        with patch.object(orb,'large_card',side_effect=[True,False]):
            self.assertIsNone(self.modal([('knight',orb.px(546,637))]))
            self.assertIsNone(self.modal([],enabled=True))
            self.assertIsNone(self.j.fusion_type)
            self.assertFalse(self.j.waiting)
            brave=('brave',orb.px(546,638))
            self.assertEqual(self.modal([brave]),(brave[1],'选择融合怪兽 · brave'))

    def test_wrong_extra_name_even_when_the_expected_slot_lights_up(self):
        brave=('brave',orb.px(545,638))
        self.assertEqual(self.modal([brave])[1],'选择融合怪兽 · brave')
        for x in (508,582):self.frame.paste((94,123,115),(x,610,x+2,667))
        # The selected name fields in modal() say Knight, not Brave.
        self.assertIsNone(self.modal([brave],enabled=True))
        self.assertTrue(self.j.waiting)

    def test_neither_a_blue_material_default_nor_old_waiting_state_is_a_pick(self):
        self.j.fusion_source='poly'
        self.j.fusion_type='brave'
        for waiting,history in [(False,[]),(True,['neos','gardna'])]:
            self.j.waiting=waiting
            self.j.materials=history
            self.assertIsNone(self.modal([],title='选择2个怪兽用作融合素材。',enabled=True))

    def test_enemy_extra_slot_is_not_an_owned_candidate(self):
        for x in (508,582):self.frame.paste((180,0,0),(x,610,x+2,667))
        self.assertIsNone(self.modal([('brave',orb.px(545,638))]))

    def test_generic_and_extra_templates_agree_on_named_base_art(self):
        self.assertFalse({'rainbow','god','storm','chaos','magma'} & FEATURES.keys())
        slots=[('dark',866,638),('aqua',973,638),('flare',1080,638),
               ('glow',545,757),('knight',759,757)]
        for name,x,y in slots:
            art=cv2.resize(np.asarray(EXTRA_ART[name],dtype=np.uint8),(54,54),
                           interpolation=cv2.INTER_CUBIC)
            self.frame.paste(Image.fromarray(art),(x-27,y-27))
        for extra in (False,True):
            observed=orb.card_matches(self.frame,extra=extra)
            self.assertEqual(len(observed),len(slots))
            for name,x,y in slots:
                self.assertTrue(any(k==name and abs(px*1626-x)<=3 and abs(py*971-y)<=3
                                    for k,(px,py) in observed),name)

    def test_match_needs_exact_level_seven_from_the_same_portrait(self):
        pos=orb.px(546,637)
        for level in ('9','7元','','10'):
            self.assertIsNone(self.modal([('knight',pos)],level=level))
        self.assertIsNone(self.modal([('knight',orb.px(558,637))]))
        self.assertIsNone(self.j.fusion_type)
        self.assertEqual(self.modal([('knight',pos)]),(pos,'选择融合怪兽 · knight'))

    def test_unverified_or_missing_routes_cannot_fall_back_to_first_cell(self):
        pos=orb.px(545,639)
        for src in ('instant','fusion','poly'):
            self.j.fusion_source=src
            for k in ('dark','aqua','flare','glow','storm','magma','chaos','rainbow','god'):
                self.assertIsNone(self.modal([(k,pos)]),k)
            self.assertIsNone(self.modal([]))
            self.assertIsNone(self.j.fusion_type)

    def test_contact_material_must_fit_chosen_fusion(self):
        self.j.fusion_source='instant'
        self.j.contact=True
        title='选择怪兽移回其拥有者的牌组。'
        pos=orb.px(760,638)
        self.j.materials=['neos']
        for name in (None,'magma','chaos','storm','dark','aqua','flare','glow','knight'):
            self.j.fusion_type=name
            self.assertIsNone(self.modal([('mole',pos)],title=title),name)
            self.assertEqual(self.j.materials,['neos'])
        self.j.fusion_type='brave'
        self.frame.paste((60,60,60),(681,876,944,926))
        for x in (722,796):self.frame.paste((9,51,185),(x-1,611,x+2,666))
        mark=Image.frombytes('1',(16,16),bytes.fromhex(orb._BRAVE_BADGES['grave']))
        self.frame.paste(mark.convert('RGB'),(721,673))
        self.assertEqual(self.modal([('mole',pos)],title=title),(pos,'选择融合素材 · mole'))

    def test_knight_uses_recognised_warrior_not_the_first_card(self):
        self.j.fusion_type='knight'
        self.j.materials=['neos']
        title='选择卡送去墓地。'
        for x in (829,903):self.frame.paste((15,30,205),(x,610,x+2,667))
        mark=Image.frombytes('1',(16,16),bytes.fromhex(orb._BRAVE_BADGES['deck']))
        self.frame.paste((200,110,25),(828,673,844,689),mark)
        self.assertIsNone(self.modal([('mole',orb.px(545,638))],title=title))
        cards=[('alias',orb.px(545,638)),('gardna',orb.px(866,638))]
        self.assertEqual(self.modal(cards,title=title),(cards[1][1],'选择融合素材 · gardna'))
