import os
from pathlib import Path
from types import SimpleNamespace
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


    def test_clipped_power_requires_current_attack_menu_same_lane_and_digits(self):
        self.j.pending_attacker=(714,607)
        self.j.attacked={(714,607)}
        self.j.attack_power=3100
        self.words.update({(704,598):'3100',(708,595):'3100'})
        self.frame.paste('white',(672,510,700,515))
        self.frame.paste((12,24,110),(672,516,700,521))
        digits=np.arange(21*51,dtype=np.uint8).reshape(21,51)
        self.frame.paste(Image.fromarray(digits//4).convert('RGB'),(707,596))
        with patch.object(orb,'_picker_ready',return_value=False):
            for menu in [None,(4,(714,607),3100,digits),(5,(813,607),3100,digits),
                         (5,(714,607),3200,digits),(5,(714,607),3100,255-digits)]:
                self.j.left_attack_menu=menu
                self.assertIsNone(self.modal())
            self.j.left_attack_menu=(5,(714,607),3100,digits)
            for key,value in [((665,595),'ATK7100'),((704,598),'7100'),((708,595),'100')]:
                with patch.dict(self.words,{key:value}):
                    self.assertIsNone(self.modal())
            self.assertEqual(self.modal(),(orb.px(545,639),'选择已核实里守目标'))
            self.assertTrue(self.j.panel_pick[-1])
            self.assertIsNone(self.j.left_attack_menu)


@unittest.skipUnless(os.environ.get('JADEN_SET_PAIR_ARCHIVE'),'optional Shark double-set battle')
class SharkSetArchive(unittest.TestCase):
    def test_left_brave_power_is_partly_hidden_by_second_horizontal_choice(self):
        from duel_assist import OCRReader
        reader=OCRReader()
        root=Path(os.environ['JADEN_SET_PAIR_ARCHIVE'])

        def read(name):
            reader.begin_frame()
            with Image.open(root/(name+'.png')) as source:return source.convert('RGB')

        game=orb.OrbSession(None,{'deck':{'manual_profile':None}},
                            SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        bot=game.turns=orb.Jaden(None,production_routes=True)
        bot.begin(3)
        self.assertTrue(bot.observe_deck(read('001')))
        self.assertEqual(game.step(read('058'),reader)[1],'选择己方怪兽 · ATK 3100')
        self.assertEqual(game.step(read('059'),reader)[1],'发动攻击')
        self.assertEqual(bot.left_attack_menu[:3],(3,(714,607),3100))
        f=read('wait-1')
        self.assertEqual(orb.line(f,reader,(665,595,765,621),.85),'')
        self.assertFalse(orb._paired_set_targets(f,reader,(714,607),3100,3))
        self.assertEqual(game.step(f,reader),(orb.px(545,639),'选择已核实里守目标'))
        bot.action_time=0
        self.assertIsNone(game.step(read('wait-1'),reader))

        # The archive stops at the gray target grid. Explicitly synthetic
        # confirmations test the physical slot and card-back receipt.
        for x in (652,545):
            reader.begin_frame()
            ready=f.copy()
            footer=np.asarray(f.crop((681,876,944,926))).copy()
            footer[footer.max(axis=2)<135]=(8,100,220)
            ready.paste(Image.fromarray(footer),(681,876))
            for edge in (x-53,x+53):
                ready.paste((186,47,3),(edge-1,616,edge+2,664))
            self.assertTrue(orb._picker_marked(ready,x,639,'enemy'))
            expected=(orb.px(811,901),'确认选择') if x==545 else None
            self.assertEqual(game.step(ready,reader),expected)
