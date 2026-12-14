import unittest
from unittest.mock import patch
from PIL import Image
import orb_duel as orb
from jaden_features import BLUE_EYES_ART


def portrait(name,size):
    return Image.frombytes('RGB',(8,8),BLUE_EYES_ART[name]).resize((size,size),Image.Resampling.NEAREST)


class NamedTwinTests(unittest.TestCase):
    def setUp(self):
        self.frame=Image.new('RGB',(1626,971))
        self.j=orb.Jaden({})
        self.j.begin(2)
        self.j.state='attack_target'
        self.j.pending_attacker=(714,607)
        self.j.attacked.add(self.j.pending_attacker)
        self.j.attack_power=3100
        self.words={(482,538):'选择怪兽为攻击对象。',(745,882):'确认',
                    (584,232):'青眼双爆裂龙',(25,550):'青眼双爆裂龙',
                    (747,266):'ATK/3000',(586,425):'此卡不会因战斗被破坏',
                    (548,583):'10',(655,583):'8'}
        self.life=4000
        self.enabled=True
        self.enterContext(patch.object(orb,'phase_visible',return_value=True))
        self.enterContext(patch.object(orb,'blue_ratio',side_effect=lambda f,b:
                              .1 if b==(681,876,944,926) and not self.enabled else .9))
        self.enterContext(patch.object(orb,'opponent_lp',side_effect=lambda f,r:self.life))
        self.enterContext(patch.object(orb,'line',side_effect=lambda f,r,b,*a:self.words.get(b[:2],'')))
        self.slot(545,'twin',True)
        self.slot(652,'alternative',False)

    def slot(self,x,name,selected):
        self.frame.paste(portrait(name,51),(x-25,613))
        for edge in (x-37,x+37):
            self.frame.paste((185,42 if selected else 3,3),(edge-1,611,edge+2,669))

    def modal(self):
        return self.j.modal(self.frame,object())

    def test_field_requires_level_stats_and_art_not_just_both_3000(self):
        self.words.update({(666,413):'ATK3000',(666,432):'2500',(733,454):'10'})
        def field(name):self.frame.paste(portrait(name,50).transpose(Image.Transpose.ROTATE_180),(689,450))
        field('alternative')
        self.assertFalse(orb._visible_twin(self.frame,object()))
        field('twin')
        self.assertTrue(orb._visible_twin(self.frame,object()))
        self.words[733,454]='8'
        self.assertFalse(orb._visible_twin(self.frame,object()))

    def test_reselect_once_verify_name_slot_and_current_atk(self):
        self.assertEqual(self.modal()[0],orb.px(652,639))
        self.assertIsNone(self.modal())
        self.words[584,232]=self.words[25,550]='青眼亚白龙'
        self.assertIsNone(self.modal())  # same title but old highlight
        self.slot(545,'twin',False)
        self.slot(652,'alternative',True)
        self.words[747,266]='ATK/3200'
        self.assertIsNone(self.modal())
        self.words[747,266]='ATK/3000'
        self.assertEqual(self.modal()[1],'确认选择')

    def test_unknown_portrait_equal_power_and_stale_selection_never_confirm(self):
        self.j.attack_power=3000
        self.assertIsNone(self.modal())
        self.j.attack_power=3100
        self.slot(652,'twin',False)
        self.assertIsNone(self.modal())
        self.slot(652,'alternative',False)
        self.words[655,583]='10'
        self.assertIsNone(self.modal())
        self.words[655,583]='8'
        self.words[584,232]=''
        self.assertIsNone(self.modal())

    def test_only_verified_damage_or_bounce_bypasses_the_wall(self):
        self.life=100
        self.assertEqual(self.modal()[1],'确认选择')
        self.j.state='attack_target'
        self.j.fusion_type='knight'
        self.assertEqual(self.modal()[0],orb.px(652,639))

    def test_earth_bounce_checks_twin_identity_and_selected_slot(self):
        self.j.effect='earth'
        self.j.twin_bounce=True
        self.words[482,538]='选择回到手牌的卡'
        self.enabled=False
        self.assertEqual(self.modal()[0],orb.px(545,639))
        self.enabled=True
        self.words[584,232]='青眼亚白龙'
        self.assertIsNone(self.modal())
        self.words[584,232]='青眼双爆裂龙'
        self.assertEqual(self.modal()[1],'确认干扰目标')
