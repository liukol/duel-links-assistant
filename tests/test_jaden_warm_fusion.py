"""Synthetic title-band and negative controls; a timeout overlay is not playable."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

import orb_duel as orb


class WarmFusionTests(unittest.TestCase):
    def setUp(self):
        self.j=orb.Jaden({})
        self.j.begin(1)
        self.j.fusion_source='fusion'
        self.j.fusion_turn=1
        self.im=Image.new('RGB',(1626,971))
        self.im.paste((75,60,90),(500,540,1140,566))
        self.im.paste((0,100,199),(500,538,1140,539))
        self.im.paste((0,65,97),(500,566,1140,571))
        self.im.paste((62,62,62),(681,876,944,926))
        self.text={(973,61,1050,103):'回合1',(921,101,1067,127):'你行动步骤',
                   (1243,811,1360,837):'发动[新宇结合]',(745,882,883,927):'确认',
                   (482,538,881,570):'选择一个融合怪兽特殊召唤。',(25,550,152,588):'新宇结合'}
        self.cards=[]
        for i,k in enumerate(('earth','knight','brave','brave','brave')):
            x=545+107*i
            self.text[x+3,583,x+20,606]='7'
            self.cards.append((k,orb.px(x,638)))
            for u in (x-37,x+37):self.im.paste((15,30,205),(u,610,u+2,667))

    def modal(self):
        with (patch.object(orb,'line',side_effect=lambda f,r,rect,c:self.text.get(rect,'')),
              patch.object(orb,'card_matches',return_value=self.cards)):
            return self.j.modal(self.im,None)

    def confirm(self,name):
        self.im.paste((0,100,195),(681,876,944,926))
        self.text[25,550,352,588]=self.text[584,232,980,268]=name
        if self.j.fusion_pick:
            x,y=self.j.fusion_pick[3:5]
            for u in (x-37,x+37):self.im.paste((94,123,115),(u,y-28,u+2,y+28))
        self.assertEqual(self.modal()[1],'确认选择')
        for u in (x-37,x+37):self.im.paste((15,30,205),(u,y-28,u+2,y+28))
        self.im.paste((62,62,62),(681,876,944,926))

    def test_same_chain_only_with_verified_selection_and_materials(self):
        self._same_chain()

    def second(self):
        self.j.begin(2)
        self.j.fusion_turn=2
        self.j.fusion_source='fusion'
        self.text[973,61,1050,103]='回合2'

    def test_second_player_first_turn_warm_extra_through_both_materials(self):
        self.second()
        self._same_chain()

    def _same_chain(self):
        self.assertLess(orb.blue_ratio(self.im,(500,540,1140,566)),.58)
        self.assertEqual(self.modal(),(orb.px(759,638),'选择融合怪兽 · brave'))
        self.confirm('元素一英雄勇猛新宇侠')
        self.text[482,538,642,570]=self.text[482,538,881,570]='选择卡送去墓地。'
        self.cards=[('neos',orb.px(545,638)),('gardna',orb.px(652,638))]
        mask=Image.frombytes('1',(16,16),bytes.fromhex(orb._BRAVE_BADGES['deck']))
        for x in (545,652):self.im.paste((200,110,25),(x-38,673,x-22,689),mask)
        self.text[655,583,672,606]='3'
        self.assertEqual(self.modal()[1],'选择融合素材 · neos')
        self.confirm('元素一英雄新宇侠')
        self.assertEqual(self.modal()[1],'选择融合素材 · gardna')
        self.confirm('死灵守卫者')
        self.assertFalse(self.j.warm_fusion)
        self.assertIsNone(self.modal())

    def handoff(self):
        self.second()
        self.im.paste((0,0,0),(701,609,1120,668))
        self.cards=[('neos',orb.px(545,638)),('gardna',orb.px(652,638))]
        self.text[482,538,642,570]=self.text[482,538,881,570]='选择卡送去墓地。'
        self.text[25,550,352,588]='元素一英雄勇猛新宇侠'
        self.text[58,587,91,625]='7'
        self.text[655,583,672,606]='3'
        mask=Image.frombytes('1',(16,16),bytes.fromhex(orb._BRAVE_BADGES['deck']))
        for x in (545,652):
            self.im.paste((200,110,25),(x-38,673,x-22,689),mask)

    def test_adopt_only_the_unselected_first_grid_not_a_confirmation(self):
        self.handoff()
        self.assertIsNone(self.modal())  # wrong large art, despite matching text
        with patch('jaden_route_vision._match',return_value=True):
            self.assertEqual(self.modal(),(orb.px(545,638),'选择融合素材 · neos'))
            self.assertEqual(self.j.fusion_type,'brave')
            self.assertEqual(self.j.fusion_pick[2:6],('neos',545,638,'deck'))
            self.assertEqual(self.j.materials,['neos'])
            self.assertIsNone(self.modal())
            self.confirm('元素一英雄新宇侠')
            self.assertFalse(self.j.resume_grid)

    def test_no_recovery_on_untrusted_page_or_state(self):
        self.handoff()
        with patch('jaden_route_vision._match',return_value=True):
            for rect,wrong in [((25,550,352,588),'元素一英雄大地新宇侠'),
                               ((25,550,352,588),'元素一英雄新宇侠'),
                               ((921,101,1067,127),'对手行动步骤'),
                               ((1243,811,1360,837),'发动[奇迹接触]'),
                               ((482,538,642,570),'选择卡加入手卡。'),
                               ((973,61,1050,103),'回合1'),
                               ((58,587,91,625),'9'),((548,583,565,606),'4')]:
                with self.subTest(rect=rect,wrong=wrong),patch.dict(self.text,{rect:wrong}):
                    self.assertFalse(self.modal())
            for key,wrong in [('turn',1),('observed_turn',3),('fusion_turn',1),
                              ('fusion_source','poly'),('fusion_source','instant'),
                              ('effect','trap'),('chain_choice','book'),('state','battle'),
                              ('contact',True),('discard',True),('waiting',True)]:
                with self.subTest(key=key),patch.object(self.j,key,wrong):
                    self.assertFalse(self.modal())
            for box,color in [((500,538,1140,539),(30,30,30)),((566,566,1138,571),(40,40,40)),
                              ((681,876,944,926),(0,100,195)),((503,613,589,664),(200,0,0)),
                              ((507,672,529,692),(0,0,0))]:
                previous=self.im.crop(box)
                self.im.paste(color,box)
                self.assertFalse(self.modal(),box)
                self.im.paste(previous,box)
            self.cards.pop()
            self.assertFalse(self.modal())
            self.assertFalse(self.j.fusion_pick or self.j.materials or self.j.waiting or self.j.fusion_type)

    def test_no_bypass_for_dark_overlay_partial_title_wrong_log_or_phase(self):
        for rect in ((500,538,1140,539),(500,566,1140,571),(681,876,944,926)):
            original=self.im.crop(rect)
            self.im.paste((10,15,30),rect)
            self.assertFalse(self.modal())
            self.im.paste(original,rect)
        for rect in self.text:
            with patch.dict(self.text,{rect:self.text[rect][1:]}):self.assertFalse(self.modal())
        for prop in ('phase_visible','large_card'):
            with patch.object(orb,prop,return_value=True):self.assertFalse(self.modal())
        for key,value in [('turn',2),('observed_turn',2),('fusion_turn',None),
                          ('fusion_source','instant'),('state','battle'),('effect','cyclone')]:
            with patch.object(self.j,key,value):self.assertFalse(self.modal())
        self.assertFalse(self.j.waiting)

    def test_all_five_portraits_need_rank_seven_and_ownership(self):
        with patch.dict(self.text,{(976,583,993,606):'9'}):self.assertIsNone(self.modal())
        self.cards[-1]=('dark',orb.px(973,638))
        self.assertIsNone(self.modal())
        self.cards[-1]=('brave',orb.px(973,638))
        self.im.paste((180,0,0),(935,608,1013,669))
        self.assertIsNone(self.modal())
        self.cards.pop()
        self.assertIsNone(self.modal())

    def test_no_orphan_or_mismatched_confirmation(self):
        self.im.paste((0,100,195),(681,876,944,926))
        self.assertIsNone(self.modal())
        self.im.paste((62,62,62),(681,876,944,926))
        self.assertEqual(self.modal()[1],'选择融合怪兽 · brave')
        self.im.paste((0,100,195),(681,876,944,926))
        self.text[25,550,352,588]='元素一英雄勇猛新宇侠'
        self.text[584,232,980,268]='元素一英雄大地新宇侠'
        self.assertIsNone(self.modal())
        self.assertTrue(self.j.waiting)


@unittest.skipUnless(os.environ.get('JADEN_LIVE5_ARCHIVE'),'optional 215629-189b04b photos')
class LiveFive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()

    def frame(self,name):
        self.reader.begin_frame()
        with Image.open(Path(os.environ['JADEN_LIVE5_ARCHIVE'])/(name+'.png')) as src:
            return src.convert('RGB')

    def setup_bot(self):
        bot=orb.Jaden(None)
        if bot.routes:self.assertTrue(bot.observe_deck(self.frame('01-001')))
        bot.begin(2)
        bot.position_checked=bot.summoned=True
        return bot

    def test_shark_external_choice_real_warm_first_material_and_wrong_duel(self):
        bot=self.setup_bot()
        for name,command in (('01-003','选择手牌 · fusion'),('01-004','发动新宇结合')):
            self.assertEqual(bot.step(self.frame(name),self.reader,'你行动步骤',2)[1],command)
        self.assertIsNone(bot.fusion_type)  # original action log had no extra pick
        original=self.frame('01-stall-01-T02')
        self.assertLess(orb.blue_ratio(original,(500,540,1140,566)),.40)
        self.assertEqual(bot.modal(original,self.reader)[1],'选择融合素材 · neos')
        self.assertEqual(bot.fusion_pick[2:6],('neos',545,638,'deck'))
        self.assertEqual(bot.fusion_type,'brave')
        # Other game's same T2, Neos, source, level and (545,638) highlight,
        # but at least one sibling in another zone. Never confirm this frame.
        self.assertIsNone(bot.modal(self.frame('02-048'),self.reader))
        self.assertTrue(bot.waiting)

    def test_real_unmodified_second_player_grid_and_handoff(self):
        for handoff in (False,True):
            bot=self.setup_bot()
            bot.fusion_source='fusion'
            bot.fusion_turn=2
            commands=['选择融合怪兽 · brave','确认选择','选择融合素材 · neos',
                      '确认选择','选择融合素材 · gardna','确认选择']
            for index in range(47 if handoff else 45,51):
                result=bot.modal(self.frame(f'02-{index:03d}'),self.reader)
                self.assertIsNotNone(result,(handoff,index))
                self.assertEqual(result[1],commands[index-45])
            self.assertEqual(bot.materials,['neos','gardna'])
            self.assertFalse(bot.waiting or bot.fusion_pick or bot.resume_grid)


@unittest.skipUnless(os.environ.get('JADEN_SHARK_FOOTER_ARCHIVE'),'saved 144241-fc60698 duel')
class SharkFirstFooter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.root=Path(os.environ['JADEN_SHARK_FOOTER_ARCHIVE'])

    def read(self,stem):
        self.reader.begin_frame()
        with Image.open(self.root/(stem+'.png')) as src:return src.convert('RGB')

    def before_first(self):
        game=orb.OrbSession(None,{'deck':{'manual_profile':None}},
                            SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        j=game.turns=orb.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(self.read('001')))
        j.begin(2)
        j.summoned=j.position_checked=True
        commands=['选择手牌 · fusion','发动新宇结合','选择高亮空位','跳过决斗对白','跳过卡片展示',
                  '选择融合怪兽 · brave','确认选择']
        for index,command in enumerate(commands,15):
            self.assertEqual(game.step(self.read(f'{index:03d}'),self.reader)[1],command)
        self.assertEqual(j.fusion_type,'brave')
        self.assertFalse(j.fusion_pick or j.waiting or j.materials)
        return j,game

    def test_two_exact_footer_reads_bind_but_do_not_confirm(self):
        j,game=self.before_first()
        f=self.read('wait-3')
        self.assertEqual(orb.line(f,self.reader,(745,882,883,927),.75),'确认')
        self.assertEqual(orb.line(f,self.reader,(745,882,883,927),.80),'')
        self.assertEqual(game.step(f,self.reader),(orb.px(546,637),'选择融合素材 · neos'))
        receipt=j.fusion_pick
        self.assertEqual(receipt[:6],(2,'fusion','neos',545,638,'deck'))
        self.assertIsNone(game.step(self.read('wait-3'),self.reader))
        self.assertIs(j.fusion_pick,receipt)  # still unconfirmed

    def test_grey_footer_reread_is_not_a_generic_permission(self):
        j,game=self.before_first()
        selected=self.read('wait-3')
        for x in (508,582):selected.paste((94,123,115),(x,610,x+2,667))
        self.assertTrue(orb._selected_own_slot(selected,545,638))
        wrong_slot=self.read('wait-3')
        wrong_slot.paste((8,12,18),(508,575,583,703))
        wrong_origin=self.read('wait-3')
        wrong_origin.paste(wrong_origin.crop((613,791,631,809)),(506,672))
        self.assertEqual(orb._material_zone(wrong_origin,545,638),'hand')
        wrong_rank=self.read('wait-3')
        wrong_rank.paste(wrong_rank.crop((869,583,886,606)),(548,583))
        self.reader.begin_frame()
        self.assertEqual(orb.line(wrong_rank,self.reader,(548,583,565,606),.90),'4')
        blue=self.read('021')
        self.assertIs(orb._picker_ready(blue),True)
        for f in (selected,wrong_slot,wrong_origin,wrong_rank,blue):
            self.reader.begin_frame()
            self.assertFalse(game.step(f,self.reader))
            self.assertFalse(j.fusion_pick or j.waiting or j.materials)
        f=self.read('wait-3')
        for rect in ((784,886,842,915),(792,885,847,918),(482,538,642,570),
                     (25,550,352,588)):
            original=orb.line
            with patch.object(orb,'line',side_effect=lambda fr,r,b,minimum=.82:
                              '返回' if b==rect else original(fr,r,b,minimum)):
                self.assertIsNone(game.step(f,self.reader),rect)
        with patch.object(j,'target',('fusion','instant')):
            self.assertIsNone(game.step(f,self.reader))
        self.assertFalse(j.fusion_pick or j.waiting or j.materials)
