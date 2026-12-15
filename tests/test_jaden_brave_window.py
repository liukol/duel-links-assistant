"""Post-Contact pressure is not permission to attack through an unknown card."""
import os
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

import jaden_goal_gate as gate
import jaden_route_vision as vision
from jaden_shadow import Card, Foe, Stamp, View
import orb_duel as ui


def after_contact():
    bot=ui.Jaden(None,production_routes=True)
    bot.begin(6)
    bot.position_checked=True
    bot.target=('fusion','instant')
    bot.tried.add('instant')
    bot.fusion_type='earth'
    bot.fusion_source='instant'
    bot.materials=['neos','mole']
    bot.earth_checked=True
    return bot


class Pressure(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ,JADEN_FUSION_GOAL_LIVE='1',JADEN_FUSION_ROUTES='1'))
        self.bot=after_contact()
        self.bot.routes.approved=True

    def test_never_intercept_an_issued_spell_or_spent_attack(self):
        j=self.bot
        self.assertTrue(j._after_earth(6))
        for k,v in dict(fusion_source='poly',fusion_type='knight',fusion_turn=6,
                        tried={'instant','poly'},target=('fusion','fusion'),materials=['neos'],
                        fusion_pick=('slot',),fusion_retry=object(),waiting=True,earth_checked=False,
                        search_retry=1,effect='earth',panel_pick=1,attacked={(714,607)},
                        menu_attempts={(912,607):1},pending_attacker=(714,607),observed_turn=5,
                        chain_choice='book',pending_set_slot=1,landing=object()).items():
            with self.subTest(k=k),patch.object(j,k,v):
                self.assertFalse(j._after_earth(6))
        for k,v in dict(approved=False,active=object(),offer=object()).items():
            with patch.object(j.routes,k,v):self.assertFalse(j._after_earth(6))
        j.state='pressure_phase'
        j.goal_preserved=True
        j.fusion_source='poly'
        j.waiting=True
        with patch.object(ui,'phase_visible',return_value=True):
            self.assertIsNone(j.step(object(),object(),'你行动步骤',6))
        self.assertFalse(j.goal_preserved)
        self.assertTrue(j.waiting)

    def test_no_battle_permission_never_turns_into_end_turn(self):
        j=self.bot
        j.state='pressure_phase'
        j.goal_preserved=True
        j.action_time=10
        self.enterContext(patch.object(ui,'phase_visible',return_value=False))
        self.enterContext(patch.object(ui,'phase_button',return_value=((.658,.64),'结束回合')))
        clock=self.enterContext(patch('orb_duel.time.monotonic',return_value=11))
        for t in (11,13,14):
            clock.return_value=t
            self.assertIsNone(j.step(object(),object(),'你行动步骤',6))
        clock.return_value=15
        with self.assertRaisesRegex(RuntimeError,'未点击结束回合'):
            j.step(object(),object(),'你行动步骤',6)

    def test_two_fresh_observations_and_no_implicit_lethal(self):
        frame=Image.new('RGB',(1626,971))
        hand=[('poly',(.5,.93)),('fusion',(.45,.93))]
        cards=tuple(Card(str(x),'field',607*1626+x,key,atk) for x,key,atk in
                    ((714,'brave',3000),(813,None,2500),(912,'brave',3000)))
        view=View(Stamp('current',6,1),'own_main',cards,life=2100,clear_backrow=False)
        mock=self.enterContext
        now=mock(patch.object(gate,'perf_counter',return_value=100))
        mock(patch.object(gate,'empty_lanes',return_value=(False,True,True,True,True,True,False,True)))
        backs=mock(patch.object(gate,'_backs',return_value=(1,)))
        read=mock(patch.object(gate,'read_view',return_value=view))
        for key in ('turn_ok','_back','_match','brave_art'):
            mock(patch.object(vision,key,return_value=True))
        count=mock(patch.object(vision,'count',return_value=11))
        mock(patch.object(ui,'board_load',return_value=(1,True)))
        phase=mock(patch.object(ui,'phase_button',return_value=((.682,.647),'打开阶段菜单')))
        mock(patch.object(ui,'line',side_effect=lambda f,r,b,c:
                          '对手将[某怪兽]移回手卡' if b[1]==806 else '[元素一英雄大地新宇侠]的效果发动'))
        def ask(previous=None,image=None):
            return gate.probe(image or frame.copy(),object(),6,'poly',hand,previous,after_earth=True)
        self.assertEqual(gate.probe(frame,object(),6,'poly',hand,None)[0],'fallback')
        result,first,_=ask()
        self.assertEqual(result,'verify')
        self.assertEqual(ask(first)[0],'fallback')
        now.return_value=100.3
        self.assertEqual(ask(first)[0],'pressure')
        self.assertIn('非保证斩杀',ask(first)[2])
        self.assertEqual(ask(first,first.frame)[0],'fallback')
        self.assertEqual(ask(replace(first,at=95))[0],'fallback')
        for change in (dict(life=2000),dict(life=None),dict(life=3100),dict(phase='selection'),
                       dict(enemies=(Foe(0),)),dict(cards=cards[:2]),
                       dict(cards=(replace(cards[0],name=None),*cards[1:])),
                       dict(cards=(*cards[:2],replace(cards[2],name='knight'))),
                       dict(cards=(*cards[:2],replace(cards[2],power=2900)))):
            read.return_value=replace(view,**change)
            self.assertEqual(ask(first)[0],'fallback')
        read.return_value=view
        for box in ((979,505,1037,591),(1161,681,1594,895),(790,531,836,580)):
            altered=frame.copy()
            altered.paste('white',box)
            self.assertEqual(ask(first,altered)[0],'fallback')
        for value in (None,12):
            count.return_value=value
            self.assertEqual(ask(first)[0],'fallback')
        count.return_value=11
        phase.return_value=None
        self.assertEqual(ask(first)[0],'fallback')
        phase.return_value=((.682,.647),'打开阶段菜单')
        for value in (None,(0,1)):
            backs.return_value=value
            self.assertEqual(ask(first)[0],'fallback')
        backs.return_value=(1,)
        hand.append(('cyclone',(.36,.93)))
        self.assertEqual(ask(first)[0],'fallback')


@unittest.skipUnless(os.environ.get('JADEN_JOEY_CROSSWALK_ARCHIVE'),'saved Joey DM crossing')
class Archive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.root=Path(os.environ['JADEN_JOEY_CROSSWALK_ARCHIVE'])

    def read(self,n):
        self.reader.begin_frame()
        with Image.open(self.root/(f'{n:03}.png' if isinstance(n,int) else n+'.png')) as src:
            return src.convert('RGB')

    def test_earth_resolution_to_pressure_not_another_spell(self):
        j=after_contact()
        self.assertTrue(j.observe_deck(self.read(1)))
        j.contact=True
        j.earth_checked=False
        game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                           SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        game.turns=j
        expected={113:'检查大地新宇侠效果',114:'发动大地新宇侠',117:'干扰对手怪兽',
                  118:'确认干扰目标',119:'不追加连锁'}
        for n in range(113,120):
            decision=game.step(self.read(n),self.reader)
            if n in expected:self.assertEqual(decision[1],expected[n])
        # 120 is the only unobscured post-bounce frame in this archive.
        # Decode it independently twice. 121 is already the spell menu.
        with patch.object(gate,'perf_counter',side_effect=(100,101)):
            self.assertIsNone(game.step(self.read(120),self.reader))
            self.assertEqual(j.goal_sample.key[0],'pressure')
            self.assertEqual(game.step(self.read(120),self.reader)[1],'打开阶段菜单')
        self.assertEqual(j.tried,{'instant'})
        self.assertEqual((j.fusion_source,j.state),('instant','pressure_phase'))
        self.assertFalse(ui.can_finish(self.read(120),self.reader))
        # Only earlier turns actually show the phase chooser. A real End
        # menu is not an available attack. Covering Battle must fail too.
        self.assertFalse(gate.battle_offered(self.read(27),self.reader,2))
        self.assertTrue(gate.battle_offered(self.read(25),self.reader,2))
        self.assertTrue(gate.battle_offered(self.read(70),self.reader,4))
        menu=self.read(70)
        menu.paste(self.read(120).crop((899,58,1069,127)),(899,58))
        masked=menu.copy()
        masked.paste('black',(981,602,1148,698))
        with patch('orb_duel.time.monotonic',return_value=j.action_time+1):
            self.assertIsNone(j.step(masked,self.reader,'你行动步骤',6))
            self.reader.begin_frame()
            self.assertEqual(j.step(menu,self.reader,'你行动步骤',6)[1],'进入战斗阶段')

    def test_no_appropriating_earlier_chain_or_second_blocker_or_wrong_art(self):
        f=self.read(120)
        hand=ui.card_matches(f,True)
        def refused(image):
            self.reader.begin_frame()
            self.assertEqual(gate.probe(image,self.reader,6,'poly',hand,None,after_earth=True)[0],
                             'fallback')
        for n in (112,113,119,121,'wait-14'):refused(self.read(n))
        changed=f.copy()
        changed.paste(f.crop((668,344,764,408)),(765,344))
        refused(changed)
        for x in (709,917):
            changed=f.copy()
            changed.paste(f.crop((785,537,841,589)),(x-28,537))
            self.assertEqual(tuple(p for p,_ in ui.field_stats(changed,self.reader)),(3000,2500,3000))
            refused(changed)
