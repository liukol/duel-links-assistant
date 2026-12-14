"""Pure logic by default. Opt-in PNG replay: JADEN_ROUTE_ARCHIVE=<batch root>."""
import os
from pathlib import Path
import unittest
from dataclasses import replace
from unittest.mock import patch

from PIL import Image

import orb_duel as ui
import jaden_route_vision as vision
import jaden_routes as routes
from jaden_knight import Knight
from jaden_fusion_goals import Board, Fighter, Foe, plan


WALL=vision.Scene('brave',4000,(),(Foe(3200,False,False,True),Foe(None,None,True)),True)
GATES=vision.Scene('gates',900,(Fighter('brave',3100),)*3,
                   (Foe(800,True,True),Foe(1400,True,True),Foe(2300,True)),True)
PAIR=(('neos','deck'),('mole','deck'))
CONTACT=(('neos','hand'),('gardna','grave'))
ON={'JADEN_FUSION_GOAL_LIVE':'1','JADEN_FUSION_ROUTES':'1'}


class TestRoutes(unittest.TestCase):
    def test_two_keys_and_bad_deck(self):
        for a,b in [('0','0'),('1','0'),('0','1'),('1','1')]:
            with patch.dict(os.environ,JADEN_FUSION_GOAL_LIVE=a,JADEN_FUSION_ROUTES=b):
                bot=ui.Jaden(None)
            self.assertEqual(bool(bot.routes),a==b=='1')
            self.assertFalse(bot.observe_deck(Image.new('RGB',(1626,971))))

    def test_recipe_and_no_zone_cannot_authorize_spell(self):
        self.assertTrue(routes.choose(WALL,2,'fusion',('fusion',),PAIR).prior)
        self.assertFalse(routes.choose(WALL,2,'fusion',('fusion',)).prior)
        for scene,source,hand,materials in (
                (WALL,'poly',('poly',),PAIR),(WALL,'instant',('instant',),PAIR),
                (WALL,'fusion',(),PAIR),(WALL,'fusion',('fusion',),CONTACT),
                (replace(WALL,free=False),'fusion',('fusion',),PAIR),
                (replace(WALL,goal='armor'),'fusion',('fusion',),PAIR),
                (replace(WALL,goal='mole'),'fusion',('fusion',),PAIR)):
            self.assertIsNone(routes.choose(scene,2,source,hand,materials))

    def test_knight_for_clearance_not_damage(self):
        def pick(s):return routes.choose(s,6,'instant',('instant','neos'),CONTACT)
        self.assertEqual(pick(GATES).target,'knight')
        self.assertIsNone(pick(replace(GATES,life=800)))
        self.assertIsNone(pick(replace(GATES,allies=())))
        self.assertIsNone(pick(replace(GATES,allies=(Fighter('brave',3100,False),))))
        self.assertIsNone(pick(replace(GATES,foes=())))
        self.assertIsNone(routes.choose(GATES,6,'instant',('instant',),CONTACT))
        board=Board(900,(Fighter('brave',3100),),GATES.foes[:2],hand=('instant','neos'),
                    grave=('gardna',),extra=('knight',),special_allowed=True,free_zone=True)
        line=next(c for c in plan(board).options if c.target=='knight'
                  and tuple((m.card,m.zone) for m in c.materials)==CONTACT)
        self.assertEqual([(h.card,h.damage) for h in line.hits],
                         [('knight',0),('knight',0),('brave',3100)])
        self.assertFalse(line.open_lethal)  # no guarantee through unknown backrow
        only=plan(replace(board,allies=(),enemies=(),life=1,clear_backrow=True))
        self.assertTrue(all(c.damage==0 and not c.open_lethal for c in only.options))

    def test_stable_fresh_deck_before_optional_activation(self):
        hand=[('poly',(.4,.9)),('fusion',(.44,.9))]
        im=Image.new('RGB',(1626,971))
        def inspect(a):return book.inspect(a,None,2,'poly',hand,{'poly','fusion'})
        with patch.object(vision,'scout',return_value=WALL),patch.object(vision,'opening',return_value=True):
            book=routes.Routes()
            self.assertEqual(inspect(im),'poly')
            book.approved=True
            for valid,delay in ((True,1.),(False,1.),(True,10.)):
                with patch.object(routes,'monotonic',side_effect=[1.,1.+delay]):
                    self.assertEqual(inspect(im),'verify')
                    self.assertEqual(inspect(im.copy() if valid else im),
                                     'fusion' if valid and delay<6 else 'poly')
            book.begin()
            self.assertIsNone(book.offer)

    def test_no_inventory_from_an_extra_click_or_later_menu(self):
        book=routes.Routes()
        book.approved=True
        hand=('instant','neos')
        with patch.object(vision,'count',side_effect=lambda f,r,z:
                          {'extra':10,'grave':11,'banished':3}[z]),patch.object(vision,'guard_spent',return_value=True):
            for prior,guardian in [(None,None),(4,None),(None,5),(2,5),(4,3),(4,5)]:
                book.previous_extra,book.guard_pair=prior,guardian
                choice=book._pre(GATES,None,None,6,hand,set(hand))
                self.assertEqual(bool(choice),(prior,guardian)==(4,5))
        self.assertFalse(book.observe_deck(None))
        self.assertIsNone(book.previous_extra)
        self.assertIsNone(book.guard_pair)

    def test_menu_binds_same_source_and_alternate_slot(self):
        book=routes.Routes()
        book.active=routes.choose(GATES,6,'instant',('instant','neos'),CONTACT)
        book.picked=True
        options=[('neos',ui.px(546,637)),('neos',ui.px(867,637))]
        with patch.object(vision,'turn_ok',return_value=True),patch.object(ui,'_fusion_prompt',return_value=True), \
             patch.object(ui,'card_side',return_value='own'),patch.object(vision,'_same',return_value=True), \
             patch.object(ui,'_material_zone',side_effect=lambda f,x,y:'hand' if x==866 else 'grave'):
            self.assertEqual(book.material(None,None,6,'instant','knight',[],options),options[1:])
            self.assertEqual(book.material(None,None,6,'fusion','knight',[],options),[])
            self.assertEqual(book.material(None,None,4,'instant','knight',[],options),[])
            self.assertFalse(book.completed)
        book.receipt((6,'instant','neos',866,638,'hand',None,'knight'))
        self.assertEqual(book.completed,1)

    def test_current_menu_only_picks_legal_earth_or_knight(self):
        book=routes.Routes()
        with patch.object(vision,'valid',return_value=True),patch.object(vision,'turn_ok',return_value=True), \
             patch.object(ui,'_level_seven_slot',return_value=True),patch.object(ui,'card_side',return_value='own'), \
             patch.object(ui,'_fusion_prompt',return_value=True):
            for s,key in ((WALL,'earth'),(GATES,'knight')):
                order=['brave','earth','knight']
                book.active=routes.choose(s,6,'fusion',('fusion',))
                options=[('brave',ui.px(545,638)),(key,ui.px(652,638))]
                self.assertEqual(book.extra_order(None,None,6,'fusion',order,options)[0],key)
                self.assertEqual(book.extra_order(None,None,6,'fusion',order,options[:1])[0],'brave')
                self.assertIsNone(book.active)

    @patch('jaden_knight._battle',return_value=True)
    @patch.object(ui,'phase_visible',return_value=True)
    @patch.object(vision,'knight_field',return_value=True)
    @patch.object(vision,'_own_brave',return_value=True)
    @patch.object(vision,'two_blockers',return_value=True)
    def test_second_attack_requires_a_fresh_legal_body_and_confirmed_removal(self,*mocks):
        blade=Knight()
        own=[(2500,blade.lane),(3100,(714,607))]
        busy={blade.lane}
        with patch.object(ui,'field_stats',return_value=[(2300,(912,425))]) as foes, \
                patch.object(vision,'_same',return_value=True) as entry, \
                patch.object(vision,'_match',return_value=True) as body, \
                patch('jaden_knight._knight_menu',return_value=True) as permit:
            self.assertTrue(blade.observe(None,None,6,own,set(),0))
            self.assertTrue(blade.arm(None,None,6))
            self.assertFalse(blade.arm(None,None,6))
            self.assertFalse(blade.observe(None,None,6,own,busy,1))
            blade.targeting=False
            self.assertFalse(blade.observe(None,None,6,own,busy,1))
            blade.first_confirmed=True
            self.assertFalse(blade.observe(None,None,6,own,busy,1))
            foes.return_value=[]
            self.assertFalse(blade.observe(None,None,6,own,busy,1))
            body.return_value=False
            entry.return_value=False
            self.assertFalse(blade.observe(None,None,6,own,busy,1))
            entry.return_value=True
            self.assertFalse(blade.observe(None,None,6,own,busy|{(714,607)},1))
            self.assertTrue(blade.observe(None,None,6,own,busy,1))
            permit.return_value=False
            self.assertFalse(blade.arm(None,None,6))
            permit.return_value=True
            self.assertTrue(blade.arm(None,None,6))
            blade.targeting=False
            self.assertFalse(blade.observe(None,None,6,own,busy,1))
            self.assertEqual(blade.issued,2)


@unittest.skipUnless(os.environ.get('JADEN_ROUTE_ARCHIVE'),'private archived frames not supplied')
class TestArchivedRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.base=Path(os.environ['JADEN_ROUTE_ARCHIVE'])

    def load(self,n):
        self.reader.begin_frame()
        with Image.open(self.base/self.batch/(n+'.png')) as image:return image.convert('RGB')

    def start(self,batch,lobby,turn,enabled=True):
        self.batch=batch
        with patch.dict(os.environ,ON if enabled else dict(ON,JADEN_FUSION_ROUTES='0')):
            self.bot=ui.Jaden(None)
        self.assertEqual(self.bot.observe_deck(self.load(lobby)),enabled)
        self.bot.begin(turn)
        self.bot.summoned=True
        self.bot.position_checked=True

    def tick(self,n):
        return self.bot.step(self.load(n),self.reader,'你行动步骤',self.bot.turn)

    def panel(self,n):
        return self.bot.modal(self.load(n),self.reader)

    def stabilize(self,a,b):
        # When a == b, these are synthetic repeat reads of one real still.
        with patch.object(routes,'monotonic',side_effect=[1.,1.5]):
            self.assertIsNone(self.tick(a))
            return self.tick(b)

    def test_verified_early_spell_and_earth_choice(self):
        self.start('172350-b8e3bbd','02-064',2,False)
        self.assertIn('poly',self.tick('02-067')[1])
        self.start('172350-b8e3bbd','02-064',2)
        self.assertIn('fusion',self.stabilize('02-067','02-069')[1])
        self.assertTrue(self.bot.routes.offer.prior)
        self.assertIn('发动新宇结合',self.tick('02-070')[1])
        for i,card in ((71,'earth'),(73,'neos'),(75,'mole')):
            self.assertIn(card,self.panel(f'02-{i:03d}')[1])
            self.assertEqual(self.bot.fusion_pick[5],'deck')
            self.assertIn('确认选择',self.panel(f'02-{i+1:03d}')[1])
        # First unselected post-summon board is not archived. Resume on
        # the actual effect menu, not a fabricated field or settlement.
        self.bot.state='earth_menu'
        self.assertIn('发动大地',self.tick('02-077')[1])
        self.assertIsNone(self.panel('02-079'))  # cannot confirm untracked
        self.assertIn('勇猛',self.panel('02-078')[1])
        self.assertIn('确认大地',self.panel('02-079')[1])

    def test_twin_defense_changes_extra_not_an_unseen_confirmation(self):
        for enabled in (False,True):
            self.start('174804-fd33a84','01-001',4,enabled)
            act=self.stabilize('01-034','01-034') if enabled else self.tick('01-034')
            self.assertIn('fusion',act[1])
            self.assertIn('发动新宇结合',self.tick('01-035')[1])
            self.assertIn('earth' if enabled else 'brave',self.panel('01-037')[1])
            if enabled:self.assertIsNone(self.panel('01-038'))  # wrong Brave highlight
        self.start('174804-fd33a84','01-001',6)
        self.assertIn('fusion',self.stabilize('01-057','01-057')[1])
        self.assertIn('发动新宇结合',self.tick('01-058')[1])
        for i in range(60,66):self.assertTrue(self.panel(f'01-{i:03d}'))
        self.bot.state='earth_menu'
        self.assertIn('发动大地',self.tick('01-066')[1])
        self.assertIn('双爆裂',self.panel('01-067')[1])
        self.assertIn('确认大地',self.panel('01-068')[1])

    def test_armor_mole_no_targeted_bounce(self):
        self.start('194655-de24672','01-001',4)
        self.assertIn('打开阶段菜单',self.tick('01-028')[1])

    def test_prior_knight_does_not_accept_other_neos(self):
        self.start('194655-de24672','02-050',4)
        self.bot.fusion_source='fusion'
        self.bot.fusion_turn=4
        self.assertIn('brave',self.panel('02-087')[1])
        # Advance to next observed response, not a claim that the click
        # settled. Recount all three Braves on the board below.
        self.bot.waiting=False
        self.bot.fusion_pick=None
        self.bot.observed_turn=5
        self.panel('02-112')
        self.assertEqual((self.bot.routes.previous_extra,self.bot.routes.guard_pair),(4,5))
        self.bot.begin(6)
        self.bot.position_checked=True
        self.assertIsNone(vision.scout(self.load('02-122'),self.reader,6))  # spell still moving
        # Counterfactual: no usable cyclone. Re-read 117 as two stable
        # captures; 123+ are the real subsequent contact picker layout.
        self.bot.tried.add('cyclone')
        self.assertIn('instant',self.stabilize('02-117','02-117')[1])
        self.assertTrue(self.bot.routes.offer.prior)
        self.assertIn('接触',self.tick('02-123')[1])
        self.assertIn('不追加连锁',self.panel('02-124')[1])
        self.assertIn('knight',self.panel('02-125')[1])
        self.assertIn('确认',self.panel('02-126')[1])
        self.assertIn('neos',self.panel('02-127')[1])
        self.assertEqual(self.bot.fusion_pick[3:6],(866,638,'hand'))
        self.assertIsNone(self.panel('02-128'))  # archive actually chose grave
        self.assertEqual(self.bot.routes.completed,0)

    def test_knight_real_menu_and_target_shapes_not_a_second_strike_replay(self):
        self.start('194655-de24672','02-050',6)
        bot=self.bot
        bot.fusion_type='knight'
        blade=bot.routes.knight
        # No ordinary battle screenshot between phase entry and the first
        # open menu. Simulate only the preliminary menu probe.
        blade.pending=True
        blade.turn=6
        bot.pending_attacker=blade.lane
        bot.attack_power=2500
        bot.state='attack_menu'
        self.assertIn('第1击',bot.step(self.load('02-135'),self.reader,'你战斗步骤',6)[1])
        self.assertEqual(blade.issued,1)
        for n,slot,name in [('02-136',(545,639),'废品战士'),('02-139',(652,639),'快枪同步士')]:
            # 139 is the same defender selector used by Brave in the log;
            # only a layout test, NOT proof of a second Knight attack.
            if n=='02-139':
                blade.issued=2
                blade.targeting=True
            self.assertIsNone(self.panel(n))
            im=self.load(n)
            blade.target=(slot,ui._fusion_art(im,*slot))
            self.assertIn(name,bot.modal(im,self.reader)[1])
            self.assertFalse(blade.targeting)
        self.assertTrue(blade.first_confirmed)
