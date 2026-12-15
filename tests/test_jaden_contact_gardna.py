import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

import orb_duel as orb


class ContactGardnaTests(unittest.TestCase):
    title='选择怪兽移回其拥有者的牌组。'
    neos='元素一英雄新宇侠'
    gardna='死灵守卫者'

    def setUp(self):
        self.j=orb.Jaden({})
        self.j.begin(3)
        self.j.fusion_source='instant'
        self.j.contact=True
        self.j.fusion_type='brave'
        self.im=Image.new('RGB',(1626,971))
        self.im.paste((0,80,150),(500,540,1140,566))
        badge=bytes.fromhex('fffcfffefcfff05ee02ec02ec04480c687068806c806c80ee81e7c3efffefffe')
        self.im.paste(Image.frombytes('1',(16,16),badge).convert('RGB'),(507,673))
        self.text={(973,61,1050,103):'回合3',(921,101,1067,127):'你行动步骤',
                   (1243,811,1360,837):'发动[奇迹接触]',(745,882,883,927):'确认',
                   (482,538,881,570):self.title,(548,583,565,606):'3'}
        self.cards=[('gardna',orb.px(545,638))]
        self.gray()

    def gray(self):
        for x in (508,582):self.im.paste((9,51,185),(x-1,611,x+2,666))
        self.im.paste((60,60,60),(681,876,944,926))
        self.text[25,550,352,588]=self.neos
        self.text[584,232,980,268]=''

    def selected(self,label):
        for x in (508,582):self.im.paste((94,123,115),(x-1,611,x+2,666))
        self.im.paste((0,95,168),(681,876,944,926))
        self.text[25,550,352,588]=self.text[584,232,980,268]=label

    def modal(self):
        with (patch.object(orb,'line',side_effect=lambda f,r,rect,c:self.text.get(rect,'')),
              patch.object(orb,'card_matches',return_value=self.cards)):
            return self.j.modal(self.im,None)

    def first(self):
        self.j.materials=[]
        self.gray()
        with patch.dict(self.text,{(548,583,565,606):'7',(25,550,352,588):'元素一英雄勇猛新宇侠'}), \
                patch.object(self,'cards',[('neos',orb.px(545,638))]):
            self.assertEqual(self.modal()[1],'选择融合素材 · neos')
            self.selected(self.neos)
            self.assertEqual(self.modal()[1],'确认选择')
        self.gray()

    def test_one_remaining_low_preference_material_can_finish(self):
        self.first()
        self.assertEqual(self.modal(),(orb.px(545,638),'选择融合素材 · gardna'))
        self.assertIsNone(self.modal())
        self.selected(self.neos)
        self.assertIsNone(self.modal())
        self.selected(self.gardna)
        self.assertEqual(self.modal()[1],'确认选择')
        self.assertIsNone(self.modal())

    def test_no_confirmation_history_or_no_named_selection(self):
        self.j.materials=['neos']
        self.assertIsNone(self.modal())
        self.selected(self.gardna)
        self.assertIsNone(self.modal())
        self.j.begin(5)
        self.assertIsNone(self.j.brave_proof)

    def test_wrong_source_turn_phase_card_icon_other_slot_or_button(self):
        self.first()
        for rect,value in [((1243,811,1360,837),'发动[奇迹结合]'),((973,61,1050,103),'回合4'),
                           ((921,101,1067,127),'你战斗步骤'),((548,583,565,606),'4'),
                           ((25,550,352,588),self.gardna),((745,882,883,927),'取消')]:
            with patch.dict(self.text,{rect:value}):self.assertIsNone(self.modal())
        for rect in [(507,673,523,689),(620,606,650,638),(681,876,944,926),(507,612,510,666)]:
            backup=self.im.crop(rect)
            self.im.paste((205,205,205),rect)
            self.assertIsNone(self.modal())
            self.im.paste(backup,rect)
        with patch.object(self.j,'fusion_source','poly'):self.assertIsNone(self.modal())
        self.cards=[('unknown',orb.px(545,638))]
        self.assertIsNone(self.modal())

    def test_mole_remains_preferred(self):
        self.first()
        self.im.paste(self.im.crop((497,587,585,697)),(604,587))
        self.text[655,583,672,606]='3'
        self.cards.append(('mole',orb.px(652,638)))
        self.assertEqual(self.modal(),(orb.px(652,638),'选择融合素材 · mole'))

    def test_same_verified_choice_twice_does_not_deadlock(self):
        self.first()
        self.im.paste(self.im.crop((497,587,585,697)),(604,587))
        self.text[655,583,672,606]='3'
        self.cards.append(('gardna',orb.px(652,638)))
        self.assertEqual(self.modal(),(orb.px(545,638),'选择融合素材 · gardna'))
        self.selected(self.gardna)
        self.assertEqual(self.modal()[1],'确认选择')

    def test_only_hand_gardna_ignores_only_a_dark_off_grid_match(self):
        self.first()
        hand=Image.frombytes('1',(16,16),bytes.fromhex(orb._BRAVE_BADGES['hand']))
        self.im.paste((0,0,0),(506,672,524,690))
        self.im.paste((200,110,25),(507,673,523,689),hand)
        self.cards.append(('flare',orb.px(961,639)))
        with patch.object(self,'cards',[self.cards[0],('unknown',orb.px(973,639))]):
            self.assertIsNone(self.modal())
        for x,y in ((1007,638),(936,636),(759,760)):
            self.im.putpixel((x,y),(255,130,50))
            self.assertIsNone(self.modal())
            self.im.putpixel((x,y),(0,0,0))
        self.assertEqual(self.modal()[1],'选择融合素材 · gardna')
        self.selected(self.gardna)
        self.assertEqual(self.modal()[1],'确认选择')

    def test_contact_rereads_the_short_prompt_without_the_overlaid_atk(self):
        self.text[482,538,751,570]='选择怪兽 移回拥有者的牌组。'
        for tail in ('#',' ＃ ','。!','TK45','ATK90'):
            with self.subTest(tail=tail):
                self.text[482,538,881,570]=self.title+tail
                self.first()
                self.assertEqual(self.modal()[1],'选择融合素材 · gardna')
                self.selected(self.gardna)
                self.assertEqual(self.modal()[1],'确认选择')

    def test_contact_first_uses_verified_slot_not_a_clean_footer(self):
        self.text[482,538,881,570]=self.title+'#'
        self.text[482,538,751,570]=self.title
        self.text[25,550,352,588]='元素一英雄勇猛新宇侠'
        self.text[548,583,565,606]='7'
        self.cards=[('neos',orb.px(545,638))]
        for rect,wrong in [((482,538,751,570),'选择怪兽移回对方的牌组。'),
                           ((482,538,751,570),'选择怪兽回其拥有者的牌组。'),
                           ((482,538,751,570),'选择卡送去墓地。'),
                           ((482,538,881,570),self.title+'对方'),
                           ((482,538,881,570),'选择怪兽移回牌组。'),
                           ((548,583,565,606),'3'),((921,101,1067,127),'对手行动步骤')]:
            with patch.dict(self.text,{rect:wrong}):self.assertIsNone(self.modal())
        with patch.object(orb,'card_side',return_value='enemy'):self.assertIsNone(self.modal())
        with patch.object(orb,'_material_zone',return_value='deck'):self.assertIsNone(self.modal())
        with patch.object(self.j,'contact',False):self.assertIsNone(self.modal())
        self.assertEqual(self.modal(),(orb.px(545,638),'选择融合素材 · neos'))

    def test_neos_fusion_noise_does_not_authorize_wrong_destination(self):
        self.fusion()
        self.text[482,538,881,570]='选择卡送去墓地。#'
        self.first()
        for rect in [(482,538,642,570),(482,538,881,570)]:
            with patch.dict(self.text,{rect:'选择卡送去墓地。除外'}):self.assertIsNone(self.modal())
        self.assertEqual(self.modal()[1],'选择融合素材 · alias')
        self.selected('元素一英雄次新宇侠')
        self.assertEqual(self.modal()[1],'确认选择')

    def test_selected_field_mole_can_finish_under_partial_atk_overlay_only(self):
        self.fusion()
        self.first()
        self.cards=[('mole',orb.px(545,638))]
        self.text[548,583,565,606]='3'
        badge=Image.frombytes('1',(16,16),bytes.fromhex(orb._BRAVE_BADGES['field']))
        self.im.paste((0,0,0),(506,672,524,690))
        self.im.paste((200,110,25),(507,673,523,689),badge)
        self.assertEqual(self.modal()[1],'选择融合素材 · mole')
        self.selected('新空间人大地鼠')
        title='选择卡送去墓地。'
        self.text[482,538,881,570]=title+'TK'
        self.assertIsNone(self.modal())  # no second crop
        self.text[482,538,724,570]=title
        for rect,wrong in [((482,538,881,570),title+'改为除外'),
                           ((482,538,881,570),'选择卡送去对方墓地。K'),
                           ((482,538,642,570),'选择卡送回牌组。'),
                           ((482,538,724,570),'选择卡除外。'),
                           ((548,583,565,606),'4'),((25,550,352,588),self.gardna)]:
            with patch.dict(self.text,{rect:wrong}):self.assertIsNone(self.modal())
        for prop,value in [('waiting',False),('effect','book'),('chain_choice','trap'),
                           ('fusion_source','instant'),('observed_turn',4)]:
            with patch.object(self.j,prop,value):self.assertIsNone(self.modal())
        with patch.object(orb,'_material_zone',return_value='deck'):self.assertIsNone(self.modal())
        with patch.object(orb,'card_side',return_value='enemy'):self.assertIsNone(self.modal())
        with patch.object(orb,'line',side_effect=lambda f,r,rect,c:self.text.get(rect,'')):
            for suffix in ('K','TK','ATK'):
                self.text[482,538,881,570]=title+suffix
                self.assertFalse(orb._fusion_prompt(self.im,None,'fusion'))
                self.assertTrue(orb._fusion_prompt(self.im,None,'fusion',confirming=True))
                self.assertFalse(orb._fusion_prompt(self.im,None,'instant',confirming=True))
        self.text[482,538,881,570]=title+'TK'
        self.assertEqual(self.modal()[1],'确认选择')
        self.assertIsNone(self.modal())

    def test_double_atk_overlay_needs_two_exact_crops_and_bound_fusion(self):
        prompt='选择卡送去墓地'
        wide=(482,538,881,570)
        first=(482,538,624,570)
        shifted=(485,540,626,569)
        self.text.update({wide:prompt+'1900TK900',first:prompt,shifted:prompt+'。'})
        with patch.object(orb,'line',side_effect=lambda f,r,box,c:self.text.get(box,'')):
            self.assertTrue(orb._fusion_prompt(self.im,None,'fusion',confirming=True))
            self.assertFalse(orb._fusion_prompt(self.im,None,'fusion'))
            for source in ('instant','poly','extra'):
                self.assertFalse(orb._fusion_prompt(self.im,None,source,confirming=True))
            for box,wrong in [(wide,'选择卡送去对方墓地1900TK900'),
                              (wide,prompt+'1900TK900改为除外'),(wide,prompt+'1900'),
                              (first,'选择卡除外'),(first,''),(shifted,'选择卡送回牌组。'),
                              (shifted,prompt)]:
                with self.subTest(box=box,wrong=wrong),patch.dict(self.text,{box:wrong}):
                    self.assertFalse(orb._fusion_prompt(self.im,None,'fusion',confirming=True))

    @unittest.skipUnless(os.environ.get('JADEN_FIELD_MOLE_ARCHIVE'),'optional saved Zane duel')
    def test_selected_field_mole_under_two_atk_values_in_real_earth_route(self):
        from duel_assist import OCRReader
        reader=OCRReader()
        root=Path(os.environ['JADEN_FIELD_MOLE_ARCHIVE'])

        def read(name):
            reader.begin_frame()
            with Image.open(root/f'{name}.png') as src:return src.convert('RGB')

        game=orb.OrbSession(None,{'deck':{'manual_profile':None}},
                            SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        bot=game.turns=orb.Jaden(None,production_routes=True)
        self.assertTrue(bot.observe_deck(read('001')))
        bot.begin(3)
        bot.summoned=True
        for i,label in enumerate(('选择手牌 · fusion','发动新宇结合','选择高亮空位',
                                  '跳过决斗对白','跳过卡片展示','选择融合怪兽 · earth',
                                  '确认选择','选择融合素材 · neos','确认选择','选择融合素材 · mole'),40):
            self.assertEqual(game.step(read(f'{i:03}'),reader)[1],label)
        self.assertEqual(bot.fusion_pick[1:6],('fusion','mole',545,638,'field'))
        selected=read('wait-2')
        self.assertFalse(orb._fusion_prompt(selected,reader,'fusion'))
        self.assertEqual(game.step(selected,reader),(orb.px(811,901),'确认选择'))
        self.assertEqual(bot.materials,['neos','mole'])
        self.assertFalse(bot.waiting)
        self.assertIsNone(game.step(read('wait-2'),reader))

    def test_same_name_other_source_or_different_art_cannot_confirm(self):
        self.text[25,550,352,588]='元素一英雄勇猛新宇侠'
        self.text[548,583,565,606]=self.text[655,702,672,725]='7'
        self.cards=[('neos',orb.px(545,638)),('neos',orb.px(652,757))]
        self.im.paste(self.im.crop((497,587,585,697)),(604,706))
        hand=Image.frombytes('1',(16,16),bytes.fromhex(orb._BRAVE_BADGES['hand']))
        self.im.paste((0,0,0),(613,791,631,809))
        self.im.paste((200,110,25),(614,792,630,808),hand)
        self.assertEqual(self.modal(),(orb.px(545,638),'选择融合素材 · neos'))
        self.selected(self.neos)
        backup=self.im.copy()
        for x in (508,582):self.im.paste((9,51,185),(x-1,611,x+2,666))
        for x in (615,689):self.im.paste((94,123,115),(x-1,730,x+2,785))
        self.assertIsNone(self.modal())
        self.im=backup.copy()
        self.im.paste((143,41,67),(529,622,562,645))
        self.assertIsNone(self.modal())
        self.im=backup
        with patch.object(orb,'_material_zone',return_value='hand'):self.assertIsNone(self.modal())
        with patch.dict(self.text,{(584,232,980,268):self.gardna,(584,232,802,268):self.neos}):
            self.assertIsNone(self.modal())
        with patch.dict(self.text,{(584,232,980,268):'',(584,232,802,268):self.neos}):
            self.assertEqual(self.modal()[1],'确认选择')
        self.assertIsNone(self.modal())

    def test_second_row_hand_preserves_original_identity_and_allows_next_slot(self):
        self.text[25,550,352,588]='元素一英雄勇猛新宇侠'
        self.text[548,702,565,725]='7'
        self.cards=[('gardna',orb.px(545,638)),('neos',orb.px(545,757))]
        for x in (508,582):self.im.paste((9,51,185),(x-1,730,x+2,785))
        hand=Image.frombytes('1',(16,16),bytes.fromhex(orb._BRAVE_BADGES['hand']))
        self.im.paste((200,110,25),(507,792,523,808),hand)
        self.assertEqual(self.modal(),(orb.px(545,757),'选择融合素材 · neos'))
        for x in (508,582):self.im.paste((94,123,115),(x-1,730,x+2,785))
        self.im.paste((0,95,168),(681,876,944,926))
        self.text[25,550,352,588]=self.text[584,232,980,268]=self.neos
        self.text[548,702,565,725]=''
        self.text[548,701,565,724]='7'
        self.assertEqual(self.modal()[1],'确认选择')
        self.assertEqual(self.j.brave_proof,('neos',3,'instant'))
        self.gray()
        self.im.paste((0,0,0),(497,705,597,816))
        self.cards=self.cards[:1]
        self.assertEqual(self.modal()[1],'选择融合素材 · gardna')

    def test_priority_is_not_the_eligibility_filter(self):
        cards=[(k,i) for i,k in enumerate(('unknown','neos','alias','mole','gardna','alias','brave'))]
        for src,order in [('instant',[2,5,3,4]),('fusion',[4,3,2,5])]:
            self.assertEqual(orb.rank_brave_materials(src,[],cards),[cards[1]])
            self.assertEqual(orb.rank_brave_materials(src,['neos'],cards),[cards[i] for i in order])
            for index in order:
                offered=[cards[index]]
                self.assertEqual(orb.rank_brave_materials(src,['neos'],offered),offered)
            for history in (['gardna'],['neos','mole']):
                self.assertEqual(orb.rank_brave_materials(src,history,cards),[])
        self.assertEqual(orb.rank_brave_materials('unknown',['neos'],cards),[])

    def fusion(self):
        self.j.contact=False
        self.j.fusion_source='fusion'
        self.j.fusion_turn=3
        self.text[1243,811,1360,837]='发动[新宇结合]'
        self.text[482,538,642,570]=self.text[482,538,881,570]='选择卡送去墓地。'
        self.cards=[('alias',orb.px(545,638))]
        self.text[548,583,565,606]='4'
        deck=Image.frombytes('1',(16,16),bytes.fromhex(orb._BRAVE_BADGES['deck']))
        self.im.paste((0,0,0),(507,673,523,689))
        self.im.paste((200,110,25),(507,673,523,689),deck)

    def test_alias_is_a_verified_last_resort_after_neos(self):
        self.fusion()
        self.j.materials=['neos']
        self.assertIsNone(self.modal())
        self.first()
        self.assertEqual(self.modal(),(orb.px(545,638),'选择融合素材 · alias'))
        self.selected(self.gardna)
        self.assertIsNone(self.modal())
        self.selected('元素一英雄次新宇侠')
        self.assertEqual(self.modal()[1],'确认选择')
        self.assertIsNone(self.modal())

    def test_fusion_ranks_physical_deck_alius_above_only_field_mole(self):
        cards=[('mole',1),('alias',2),('alias',3),('mole',4),('gardna',5)]
        zones={1:'field',2:'hand',3:'deck',4:'deck',5:'deck'}
        def ordered(slots,source='fusion'):
            return [p for _,p in orb.rank_brave_materials(source,['neos'],slots,zone_of=zones.get)]
        self.assertEqual(ordered(cards[:3]),[3,1,2])
        self.assertEqual(ordered(cards[:2]),[1,2])
        self.assertEqual(ordered(cards[:1]),[1])
        self.assertEqual(ordered(cards[:4])[0],4)
        self.assertEqual(ordered(cards)[0],5)
        self.assertEqual(ordered(cards[:2],'instant'),[2,1])

    def test_field_mole_is_spared_only_after_verified_neos_and_exact_deck_copy(self):
        self.fusion()
        self.first()
        self.im.paste(self.im.crop((497,587,585,697)),(604,587))
        self.text[655,583,672,606]='3'
        self.cards.append(('mole',orb.px(652,638)))
        badge=Image.frombytes('1',(16,16),bytes.fromhex(orb._BRAVE_BADGES['field']))
        self.im.paste((0,0,0),(613,672,631,690))
        self.im.paste((200,110,25),(614,673,630,689),badge)
        self.assertEqual(self.modal(),(orb.px(545,638),'选择融合素材 · alias'))
        self.assertEqual(self.j.brave_proof,('spare-field-mole',3,'fusion'))
        self.selected('新空间人大地鼠')
        self.assertIsNone(self.modal())
        self.selected('元素一英雄次新宇侠')
        with patch.object(orb,'_material_zone',return_value='hand'):self.assertIsNone(self.modal())
        with patch.dict(self.text,{(1243,811,1360,837):'发动[奇迹接触]'}):self.assertIsNone(self.modal())
        with patch.object(self.j,'chain_choice','trap'):self.assertIsNone(self.modal())
        self.assertEqual(self.modal()[1],'确认选择')
        self.assertIsNone(self.modal())

    def test_unverified_alternative_is_not_used_to_spare_field_mole(self):
        self.fusion()
        self.first()
        self.im.paste(self.im.crop((497,587,585,697)),(604,587))
        self.text[655,583,672,606]='3'
        self.cards.append(('mole',orb.px(652,638)))
        badge=Image.frombytes('1',(16,16),bytes.fromhex(orb._BRAVE_BADGES['field']))
        self.im.paste((0,0,0),(613,672,631,690))
        self.im.paste((200,110,25),(614,673,630,689),badge)
        self.text[548,583,565,606]='7'
        self.assertEqual(self.modal()[1],'选择融合素材 · mole')
        self.assertIsNone(self.j.brave_proof)

    def finishing_menu(self):
        from jaden_routes import Routes
        self.fusion()
        self.first()
        self.j.routes=Routes()
        self.j.routes.approved=True
        self.j.target=('fusion','fusion')
        self.j.gardna_finish=(3,3400,())
        self.im.paste(self.im.crop((497,587,585,697)),(604,587))
        self.text[655,583,672,606]='3'
        self.cards.append(('gardna',orb.px(652,638)))
        icon=Image.frombytes('1',(16,16),bytes.fromhex(orb._BRAVE_BADGES['field']))
        self.im.paste((0,0,0),(613,672,631,690))
        self.im.paste((200,110,25),(614,673,630,689),icon)

    def test_finishing_deck_alias_requires_exact_receipt_on_confirmation(self):
        self.finishing_menu()
        with patch('jaden_route_vision.gardna_finish',return_value=self.j.gardna_finish):
            self.assertEqual(self.modal(),(orb.px(545,638),'选择融合素材 · alias'))
        self.assertEqual(self.j.fusion_pick[:6],(3,'fusion','alias',545,638,'deck'))
        self.selected(self.gardna)
        self.assertIsNone(self.modal())
        self.selected('元素一英雄次新宇侠')
        with patch.object(orb,'_material_zone',return_value='hand'):self.assertIsNone(self.modal())
        with patch.dict(self.text,{(1243,811,1360,837):'发动[奇迹接触]'}):self.assertIsNone(self.modal())
        self.assertEqual(self.modal()[1],'确认选择')
        self.j.begin(5)
        self.assertIsNone(self.j.gardna_finish)

    def test_no_spending_hand_unknown_or_wrong_card_to_spare_field_gardna(self):
        with patch('jaden_route_vision.gardna_finish',return_value=(3,3400,())):
            for zone in (None,'field','hand','grave','deck'):
                self.setUp()
                self.finishing_menu()
                if zone=='deck':self.text[548,583,565,606]='3'
                with self.subTest(zone=zone), patch.object(orb,'_material_zone',
                        side_effect=lambda f,x,y:zone if x==545 else 'field'):
                    self.assertEqual(self.modal()[1],'选择融合素材 · gardna')

    def test_no_wrong_phase_zone_unknown_or_misleading_alias(self):
        self.fusion()
        self.first()
        for rect,value in [((921,101,1067,127),'你战斗步骤'),((548,583,565,606),'3'),
                           ((482,538,881,570),self.title),((1243,811,1360,837),'发动[奇迹接触]')]:
            with patch.dict(self.text,{rect:value}):self.assertIsNone(self.modal())
        self.im.paste((220,150,60),(620,601,671,660))
        self.assertIsNone(self.modal())
        self.im.paste((0,0,0),(620,601,671,660))
        for zone in ('grave',None):
            with patch.object(orb,'_material_zone',return_value=zone):self.assertIsNone(self.modal())
        with patch.object(orb,'card_side',return_value='enemy'):self.assertIsNone(self.modal())
        self.cards=[('unknown',orb.px(545,638))]
        self.assertIsNone(self.modal())


@unittest.skipUnless(os.environ.get('JADEN_BAKURA_ARCHIVE'),'optional 135303-d00547f frames')
class GardnaFinisherReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()

    def read(self,n):
        self.reader.begin_frame()
        with Image.open(Path(os.environ['JADEN_BAKURA_ARCHIVE'])/f'{n:03d}.png') as im:
            return im.convert('RGB')

    def test_two_attacks_instead_of_spending_the_only_ready_600(self):
        game=orb.OrbSession(None,{'deck':{'manual_profile':None}},
                            SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        bot=game.turns=orb.Jaden(None,production_routes=True)
        self.assertTrue(bot.observe_deck(self.read(1)))
        bot.begin(5)
        for n in range(41,53):
            self.assertTrue(game.step(self.read(n),self.reader),n)
        self.assertEqual(bot.brave_proof,('neos',5,'fusion'))
        self.assertEqual(bot.gardna_finish[:2],(5,3400))
        self.assertEqual(game.step(self.read(53),self.reader)[1],'选择融合素材 · alias')
        self.assertEqual(bot.fusion_pick[:6],(5,'fusion','alias',545,638,'deck'))
        # Historical 054 actually highlighted the attack-position Gardna.
        self.assertIsNone(game.step(self.read(54),self.reader))
        self.assertTrue(bot.waiting)

    def test_lp_unknown_no_damage_window_and_changed_board(self):
        import jaden_route_vision as v
        start=self.read(45)
        for life in (None,3200,3500,4000):
            with patch.object(orb,'opponent_lp',return_value=life):
                self.assertIsNone(v.gardna_finish(start,self.reader,5))
        with patch.object(v,'count',return_value=None):
            self.assertIsNone(v.gardna_finish(start,self.reader,5))
        proof=v.gardna_finish(start,self.reader,5)
        self.assertTrue(proof)
        second=self.read(53)
        self.assertIs(v.gardna_finish(second,self.reader,5,proof),proof)
        self.assertIsNone(v.gardna_finish(second,self.reader,5,(5,3300,proof[2])))
        for x,y in ((714,374),(813,374),(912,374),(714,468),(912,468),
                    (719,286),(813,286),(906,286),(709,527),(1006,520)):
            with self.subTest(slot=(x,y)):
                changed=second.copy()
                changed.paste((13,24,36),(x-28,y-31,x+28,y+31))
                self.reader.begin_frame()
                self.assertIsNone(v.gardna_finish(changed,self.reader,5,proof))
