import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np
from PIL import Image
import orb_duel as orb


class PairedSetTargets(unittest.TestCase):
    def setUp(self):
        self.j=orb.Jaden({})
        self.j.begin(5)
        self.j.state='attack_target'
        self.j.pending_attacker=(714,508)
        self.j.attacked.add(self.j.pending_attacker)
        self.j.attack_power=3500
        self.words={(482,538):'选择怪兽为攻击对象。',(745,882):'确认',
                    (921,101):'你战斗步骤',(973,61):'回合5',(665,496):'ATK3500'}
        self.frame=Image.new('RGB',(1626,971))
        # Synthetic, identical opaque backs on the grid and rotated on the mat.
        rng=np.random.default_rng(4)
        noise=cv2.resize(rng.random((16,24)),(94,62),interpolation=cv2.INTER_NEAREST)
        tile=np.zeros((62,94,3),dtype=np.uint8)
        tile[noise<.24]=(181,107,28)
        tile[noise>.84]=(133,110,99)
        tile[22:40,29:65]=0
        for x in (545,652):
            self.frame.paste(Image.fromarray(tile),(x-46,611))
            for dx in (-53,53):self.frame.paste((150,0,0),(x+dx-2,608,x+dx+3,673))
        for x in (716,813):
            self.frame.paste(Image.fromarray(cv2.resize(tile,(90,54))[::-1,::-1]),(x-45,349))
        self.frame.paste('white',(672,411,700,416))
        self.frame.paste((12,24,110),(672,417,700,422))

    def modal(self,frame=None,enemies=(),defenders=(),target=None):
        def read(f,r,rect,*args):
            return self.words.get(rect[:2],'')
        with (patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'blue_ratio',side_effect=[.9,.0]),
              patch.object(orb,'line',side_effect=read),
              patch.object(orb,'field_stats',return_value=enemies),
              patch.object(orb,'enemy_defenders',return_value=defenders),
              patch.object(orb,'target_slot',return_value=target)):
            return self.j.modal(frame or self.frame,Mock())

    def test_one_grid_click_no_repeat_and_known_target_takes_priority(self):
        target=orb.px(652,639)
        self.assertEqual(self.modal(target=target),(target,'选择已核实攻击目标'))
        self.assertEqual(self.modal(),(orb.px(545,639),'选择已核实里守目标'))
        self.j.action_time-=2
        self.assertIsNone(self.modal())

    def test_no_matching_attack_no_guess(self):
        for key,value in [((665,496),'ATK3S00'),((665,496),'ATK3200'),((921,101),''),
                          ((921,101),'对手战斗步骤'),((973,61),'回合7'),
                          ((482,538),'选择攻击对象')]:
            with self.subTest(key=key,value=value):
                old=self.words[key]
                self.words[key]=value
                self.assertIsNone(self.modal())
                self.words[key]=old
        self.assertIsNone(self.modal(enemies=[(2600,(912,329))]))
        self.assertIsNone(self.modal(defenders=[(1200,(912,329))]))
        self.j.planned_defender=(912,329)
        self.assertIsNone(self.modal())
        self.j.planned_defender=None
        self.j.attack_power=2900
        self.words[665,496]='ATK2900'
        self.assertIsNone(self.modal())
        self.j.attack_power=3500
        self.words[665,496]='ATK3500'
        self.j.attacked.clear()
        self.assertIsNone(self.modal())

    def test_single_set_target_is_still_legal(self):
        f=self.frame.copy()
        f.paste('black',(606,600,710,689))
        self.assertEqual(self.modal(f),(orb.px(545,639),'攻击唯一可选暗牌'))

    def test_reject_unknown_mixed_missing_and_extra_slots(self):
        for box,color in [((672,411,700,437),'black'),((768,349,858,403),'black'),
                          ((606,611,700,673),'black'),((701,605,711,675),'black'),
                          ((486,605,499,675),'black')]:
            with self.subTest(box=box):
                f=self.frame.copy()
                f.paste(color,box)
                self.assertIsNone(self.modal(f))
        for color in ('blue','red'):
            f=self.frame.copy()
            for x in (759-37,759+37):f.paste(color,(x-2,612,x+3,667))
            self.assertIsNone(self.modal(f))
        f=self.frame.copy()
        f.paste(f.crop((768,349,858,403)),(865,349))
        self.assertIsNone(self.modal(f))
