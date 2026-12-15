"""A verified Back button may retire one unresolved attack, never choose a twin."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import orb_duel as ui


BACK=(ui.px(515,927),'取消攻击 · 同图目标无法区分')


class AmbiguousAttack(unittest.TestCase):
    def setUp(self):
        self.f=Image.new('RGB',(1626,971))
        self.f.paste((5,142,230),(500,538,1140,539))
        self.f.paste((6,106,186),(500,540,1140,566))
        self.f.paste((16,100,175),(500,566,1140,571))
        self.f.paste((62,62,62),(681,876,944,926))
        self.f.paste((5,110,190),(482,903,542,945))
        self.f.paste('white',(771,510,799,516))
        self.f.paste((12,24,110),(771,517,799,524))
        tile=Image.fromarray(np.random.default_rng(1).integers(0,255,(40,46,3),dtype=np.uint8))
        for x in (545,652):
            self.f.paste(tile,(x-23,613))
            for u in (x-37,x+37):self.f.paste((190,0,0),(u-2,612,u+3,666))
        self.words={(482,538,881,570):'选择怪兽为攻击对象。',(482,538,685,570):'选择怪兽为攻击对象。',
                    (921,101,1067,127):'你战斗步骤',(973,61,1050,103):'回合4',
                    (745,882,883,927):'确认',(765,595,861,619):'ATK3200',
                    (482,903,542,945):'←',(487,904,539,944):'←'}
        self.foes=[(3400,(714,329)),(3000,(714,425))]
        self.enterContext(patch.object(ui,'phase_visible',return_value=True))
        self.enterContext(patch.object(ui,'line',side_effect=lambda f,r,b,*a:self.words.get(b,'')))
        self.enterContext(patch.object(ui,'field_stats',side_effect=lambda f,r,enemy=False:
                                     self.foes if enemy else [(3200,(813,607)),(3500,(912,607))]))
        self.target=self.enterContext(patch.object(ui,'target_slot',return_value=None))
        j=self.j=ui.Jaden({})
        j.begin(4)
        j.state='attack_target'
        j.pending_attacker=(813,607)
        j.attacked.add(j.pending_attacker)
        j.menu_attempts[j.pending_attacker]=1
        j.attack_power=3200
        j.planned_defender=(714,425)
        j.action_time=ui.time.monotonic()-5

    def test_one_back_does_not_end_battle_or_spend_the_other_attacker(self):
        self.assertEqual(self.j.modal(self.f,object()),BACK)
        self.assertIsNone(self.j.modal(self.f,object()))
        self.assertEqual(self.j.attacked,{(813,607)})
        with patch.object(ui,'board_load',return_value=(1,True)),patch.object(ui,'opponent_lp',return_value=2500):
            self.assertEqual(self.j.step(self.f,object(),'你战斗步骤',4),
                             (ui.px(912,560),'选择己方怪兽 · ATK 3500'))

    def test_no_back_without_the_current_declaration_and_ambiguous_pair(self):
        for attr,value in [('attacked',set()),('menu_attempts',{}),('observed_turn',5),
                           ('state','scan'),('pending_attacker',None),('panel_pick',('attack',4,None,None,None,None,None,False)),
                           ('waiting',True),('auto_target',True),('planned_defender',(714,329)),
                           ('planned_defense',True),('attack_power',3100),
                           ('action_time',ui.time.monotonic()),('action_time',ui.time.monotonic()-16)]:
            with self.subTest(attr=attr),patch.object(self.j,attr,value):
                self.assertIsNone(self.j.modal(self.f,object()))
        for rect in self.words:
            with self.subTest(rect=rect),patch.dict(self.words,{rect:''}):
                self.assertNotEqual(self.j.modal(self.f,object()),BACK)
        for rect in [(482,903,542,945),(771,510,799,536),(629,613,675,653),(500,538,1140,539),
                     (503,611,514,668),(681,876,944,926)]:
            frame=self.f.copy()
            frame.paste('black',rect)
            with self.subTest(rect=rect):
                self.assertIsNone(self.j.modal(frame,object()))
        selected=self.f.copy()
        for u in (545-37,545+37):selected.paste((200,65,0),(u-2,612,u+3,666))
        self.assertIsNone(self.j.modal(selected,object()))
        ready=self.f.copy()
        ready.paste((5,120,198),(681,876,944,926))
        self.assertFalse(self.j._ambiguous_attack_back(ready,object(),ui.legal_enemy_slots(ready)))
        self.foes[0]=(3100,(714,329))
        self.assertIsNone(self.j.modal(self.f,object()))
        self.foes[0]=(3400,(714,329))
        self.target.return_value=ui.px(652,639)
        self.assertEqual(self.j.modal(self.f,object()),(ui.px(652,639),'选择已核实攻击目标'))


@unittest.skipUnless(os.environ.get('JADEN_JOEY_BOOK_ARCHIVE'),'saved Joey attack picker')
class JoeyAttackArchive(unittest.TestCase):
    def test_actual_second_attack_two_black_slash_dragons(self):
        from duel_assist import OCRReader
        reader=OCRReader()
        root=Path(os.environ['JADEN_JOEY_BOOK_ARCHIVE'])

        def read(stem):
            reader.begin_frame()
            with Image.open(root/(stem+'.png')) as src:return src.convert('RGB')

        game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                          SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        j=game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(read('001')))
        j.begin(4)
        j.state='battle'
        j.attacked.add((714,607))
        j.fusion_type='brave'
        self.assertEqual(game.step(read('098'),reader)[1],'选择己方怪兽 · ATK 3200')
        self.assertEqual(game.step(read('099'),reader)[1],'发动攻击')
        self.assertEqual(j.planned_defender,(714,425))
        f=read('wait-8')
        self.assertIsNone(ui.target_slot(f,reader,3200,preferred=j.planned_defender))
        self.assertEqual(ui.legal_enemy_slots(f),[(545,639),(652,639)])
        j.action_time-=5
        self.assertEqual(game.step(f,reader),BACK)
        self.assertEqual(j.state,'battle')
        self.assertEqual(j.attacked,{(714,607),(813,607)})
        self.assertIsNone(j.pending_attacker)
        self.assertIsNone(game.step(read('wait-8'),reader))
