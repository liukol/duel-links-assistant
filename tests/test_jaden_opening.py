import unittest
from unittest.mock import Mock, patch

from PIL import Image
import orb_duel as orb


class JadenOpeningTests(unittest.TestCase):
    def setUp(self):
        self.frame=Image.new('RGB',(1626,971))
        self.reader=Mock()
        self.reader.recognize.return_value=[]

    def test_first_turn_does_not_spend_guardna_with_alternative_summon(self):
        # Force Brave versus Grand on a typical turn-one legal menu.
        j=orb.Jaden({})
        j.begin(1)
        j.fusion_source='fusion'
        options=[('earth',orb.px(545,639)),('brave',orb.px(652,639))]
        with (patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'card_side',return_value='own'),
              patch.object(orb,'blue_ratio',side_effect=[.9,.1]),
              patch.object(orb,'line',side_effect=['选择融合怪兽','确认','7']),
              patch.object(orb,'card_matches',return_value=options)):
            self.assertIn('brave',j.modal(self.frame,self.reader)[1])
        opts=[('gardna',orb.px(545,639)),('mole',orb.px(652,639))]
        j.materials=['neos']
        j.fusion_turn=1
        self.frame.paste((64,64,64),(681,876,944,926))
        words={(482,538,881,570):'选择卡送去墓地。',(745,882,883,927):'确认',
               (921,101,1067,127):'你行动步骤',(973,61,1050,103):'回合1',
               (25,550,352,588):'元素一英雄新宇侠',(548,583,565,606):'3',(655,583,672,606):'3'}
        for source,expected in [('fusion','gardna'),('poly','mole')]:
            j.fusion_pick=None  # independent decisions, not a click in the previous effect
            j.fusion_source=source
            j.materials=['neos']
            j.waiting=False
            if source=='poly':
                words[482,538,881,570]=words[482,538,716,570]='选择2个怪兽用作融合素材。'
            with (patch.object(orb,'phase_visible',return_value=True),
                  patch.object(orb,'blue_ratio',side_effect=[.9,.1]),
                  patch.object(orb,'line',side_effect=lambda f,r,box,c:words.get(box,'')),
                  patch.object(orb,'card_side',return_value='own'),
                  patch.object(orb,'_material_zone',return_value='grave' if source=='poly' else 'deck'),
                  patch.object(orb,'card_matches',return_value=opts)):
                self.assertIn(expected,j.modal(self.frame,self.reader)[1])

    def test_contacts_and_miracle_before_lock_and_after_next_turn_only(self):
        j=orb.Jaden({})
        available=[('instant',(.4,.9)),('poly',(.55,.9)),('fusion',(.6,.9))]
        with (patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'card_matches',return_value=available),
              patch.object(orb,'can_finish',return_value=False),
              patch.object(orb,'field_stats',return_value=[])):
            self.assertIn('instant',j.step(self.frame,self.reader,'你行动',3)[1])
            with patch.object(orb,'line',side_effect=['发动','奇迹接触']):
                self.assertEqual(j.step(self.frame,self.reader,'你行动',3)[1],'发动奇迹接触')
            self.assertIn('poly',j.step(self.frame,self.reader,'你行动',3)[1])
            with patch.object(orb,'line',side_effect=['发动','奇迹融合']):
                self.assertEqual(j.step(self.frame,self.reader,'你行动',3)[1],'发动奇迹融合')
            self.assertIn('fusion',j.step(self.frame,self.reader,'你行动',3)[1])
            with patch.object(orb,'line',side_effect=['发动','新宇结合']):
                self.assertEqual(j.step(self.frame,self.reader,'你行动',3)[1],'发动新宇结合')
            j.tried.clear()
            available.append(('neos',(.67,.9)))
            self.assertNotIn('选择手牌',j.step(self.frame,self.reader,'你行动',3)[1])
            self.assertIn('instant',j.step(self.frame,self.reader,'你行动',5)[1])

    def test_clipped_contact_needs_exact_dual_titles_action_and_phase(self):
        for wide,narrow,side,button,phase,locked,allowed in (
                ('奇迹接','奇迹接触','奇迹接触','发动效果','你行动',False,True),
                ('奇迹接','奇迹接触','奇迹接触','发动效果','你战斗',False,False),
                ('奇迹接','奇迹接触','奇迹接触','发动效果','你行动',True,False),
                ('奇迹接','奇迹接触','奇迹接触','放置','你行动',False,False),
                ('奇迹接','奇迹接触','奇迹接触','不能发动效果','你行动',False,False),
                ('奇迹接','奇迹接触','奇迹结合','发动效果','你行动',False,False),
                ('奇迹接','奇迹接触品','奇迹接触','发动效果','你行动',False,False),
                ('奇迹接触品','奇迹接触','奇迹接触','发动效果','你行动',False,True),
                ('奇迹接触品','奇迹接触品','奇迹接触','发动效果','你行动',False,False),
                ('奇迹接触品','奇迹接触','奇迹结合','发动效果','你行动',False,False),
                ('奇迹接触体','奇迹接触','奇迹接触','发动效果','你行动',False,False)):
            with self.subTest(wide=wide,narrow=narrow,side=side,button=button,phase=phase,locked=locked):
                j=orb.Jaden({})
                j.begin(5)
                j.state='hand'
                j.target=('fusion','instant')
                if locked:j.fusion_turn=5
                labels={(584,232,980,268):wide,(584,232,728,268):narrow,
                        (25,550,144,589):side,(683,732,813,778):button}
                with patch.object(orb,'line',side_effect=lambda f,r,box,*a:labels.get(box,'')):
                    result=j.step(self.frame,self.reader,phase,5)
                self.assertEqual(result==(orb.px(754,715),'发动奇迹接触'),allowed)
                self.assertEqual(j.contact,allowed)

    def test_miracle_fusion_international_name_requires_matching_card_and_legal_action(self):
        for name,title,action,locked,allowed in (
                ('poly','奇迹结合','发动效果',False,True),
                ('poly','奇迹结合','放置',False,False),
                ('poly','奇迹结合','发动效果',True,False),
                ('poly','奇迹结合体','发动效果',False,False),
                ('poly','奇迹接触','发动效果',False,False),
                ('instant','奇迹结合','发动效果',False,False)):
            with self.subTest(name=name,title=title,action=action,locked=locked):
                j=orb.Jaden({})
                j.begin(6)
                j.state='hand'
                j.target=('fusion',name)
                if locked:j.fusion_turn=6
                with patch.object(orb,'line',side_effect=[action,title]):
                    move=j.step(self.frame,self.reader,'你行动',6)
                if allowed:
                    self.assertEqual(move,(orb.px(754,715),'发动奇迹结合'))
                    self.assertEqual(j.fusion_source,'poly')
                    self.assertFalse(j.contact)
                else:
                    self.assertEqual(move[1],'收起卡片')
                    self.assertIsNone(j.fusion_source)

    def test_setup_budget_doesnt_convert_two_free_interruptions_into_one_paid(self):
        self.assertEqual(orb.setup_backrow(['trap','book','cyclone'],set(),False,opening=True),
                         [('set','book'),('set','cyclone')])
        self.assertEqual(orb.setup_backrow(['trap','gardna','book','cyclone'],set(),False,opening=True),
                         [('set','trap'),('set','book')])
        self.assertEqual(orb.setup_backrow(['book'],set(),True,opening=True),[])
        self.assertEqual(orb.setup_backrow(['trap','fusion','cyclone'],set(),False,opening=True),[('set','cyclone')])

    def test_first_turn_uses_real_set_menu_not_activate(self):
        j=orb.Jaden({})
        hands=[('book',(.4,.9)),('cyclone',(.5,.9))]
        with (patch.object(orb,'phase_visible',return_value=True),patch.object(orb,'card_matches',return_value=hands)):
            self.assertEqual(j.step(self.frame,self.reader,'你行动',1)[1],'选择手牌 · book')
            with patch.object(orb,'line',side_effect=['发动','盖放','','月之书']):
                self.assertEqual(j.step(self.frame,self.reader,'你行动',1),(orb.px(811,715),'盖放 · book'))
            self.assertEqual(j.set_turn,{'book':1})

    def test_book_on_our_turn_needs_a_single_known_beatable_defense(self):
        for atk,defense,spent,expected in (
                (1900,'2500',(),None),(2500,'2500',(),None),
                (2600,'2500',(),'book'),(3100,'2500',(),None),
                (2600,'',(),None),(2600,'DEF2500',(),None),
                (2600,'2500',{(813,607)},None)):
            with self.subTest(atk=atk,defense=defense,spent=spent):
                def read(frame,reader,rect,*args):
                    return defense if rect==(799,338,861,360) else ''
                with (patch.object(orb,'field_stats',side_effect=[
                          [(3000,(813,329))],[(atk,(813,607))]]),
                      patch.object(orb,'board_load',return_value=(1,True)),
                      patch.object(orb,'line',side_effect=read)):
                    self.assertEqual(orb.support_choice(self.frame,self.reader,{'book'},4,
                                                        spent=spent),expected)

    def test_kaiba_book_set_not_activate_and_never_press_a_missing_set(self):
        # 1900 vs 2500/2000 plus 3000/2500. A second low DEF cannot
        # justify using Book on the stronger monster either.
        for right in ('放置','','不能放置'):
            j=orb.Jaden({})
            j.begin(4)
            j.summoned=True
            hand=[('neos',(.45,.93)),('book',(.50,.93))]
            with (patch.object(orb,'phase_visible',return_value=True),
                  patch.object(orb,'card_matches',return_value=hand),
                  patch.object(orb,'field_stats',return_value=[(2500,(714,329)),(3000,(813,329))]),
                  patch.object(orb,'can_finish',return_value=False)):
                self.assertEqual(j.step(self.frame,self.reader,'你行动',4)[1],'选择手牌 · book')
                self.assertEqual(j.target,('set','book'))
                with patch.object(orb,'line',side_effect=['发动效果','',right,'月之书']):
                    move=j.step(self.frame,self.reader,'你行动',4)
                if right=='放置':
                    self.assertEqual(move,(orb.px(874,715),'盖放 · book'))
                    self.assertEqual(j.set_turn,{'book':4})
                else:
                    self.assertEqual(move[1],'收起卡片')
                    self.assertFalse(j.set_turn)
                self.assertIsNone(j.effect)

    def test_later_book_set_keeps_raigeki_cost_and_does_not_dump_cyclone(self):
        def plan(hand,live=True,slots=2):
            return orb.setup_backrow(hand,set(),live,opening=False,save_book=True,slots_left=slots)
        self.assertEqual(plan(['book']),[])
        self.assertEqual(plan(['book','gardna']),[('set','book')])
        self.assertEqual(plan(['book','gardna'],slots=0),[])
        self.assertEqual(plan(['book','trap'],False),[('set','trap')])
        self.assertEqual(plan(['book','trap','gardna'],False),[('set','trap'),('set','book')])
        self.assertEqual(plan(['book','cyclone'],False),[('set','book')])

    def quick_menu(self,turn,action,card,wide,focused):
        j=orb.Jaden({})
        j.begin(turn)
        j.state='hand'
        j.target=(action,card)
        # Both buttons are present. Use the measured wide OCR errors from
        # the two menus; only the focused pass may recover the full name.
        labels={(683,732,813,778):'发动效果',(759,730,870,780):'效果放',
                (844,733,928,778):'放置',(584,232,980,268):wide,
                (584,232,720,268):focused}
        def read(frame,reader,rect,minimum=.82):
            if rect==(584,232,720,268):self.assertGreaterEqual(minimum,.90)
            return labels.get(rect,'')
        with patch.object(orb,'line',side_effect=read):
            return j,j.step(self.frame,self.reader,'你行动步骤',turn)

    def test_book_recovers_full_short_title_without_changing_action(self):
        first,cmd=self.quick_menu(1,'set','book','之书工','月之书')
        self.assertEqual(cmd,(orb.px(874,715),'盖放 · book'))
        self.assertEqual(first.set_turn,{'book':1})
        self.assertIsNone(first.effect)
        later,cmd=self.quick_menu(5,'support','book','之书','月之书')
        self.assertEqual(cmd,(orb.px(754,715),'发动月之书'))
        self.assertEqual(later.effect,'book')
        self.assertFalse(later.set_turn)

    def test_short_title_never_accepts_partial_or_conflicting_names(self):
        for card,wide,narrow in [('book','之书工','之书'),('book','之书','日全食之书'),
                                 ('book','气旋','月之书'),('book','','月之书工'),
                                 ('cyclone','宇宙气旋','气旋'),('cyclone','宇宙旋风','旋风')]:
            with self.subTest(card=card,wide=wide,narrow=narrow):
                j,cmd=self.quick_menu(1,'set',card,wide,narrow)
                self.assertEqual(cmd[1],'收起卡片')
                self.assertFalse(j.set_turn)
                self.assertIsNone(j.effect)
        self.assertEqual(self.quick_menu(1,'set','cyclone','气旋','')[1][1],'盖放 · cyclone')

    def response(self,j,title,cards,backrow=False,enemies=(),allies=()):
        with (patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'blue_ratio',return_value=.9),
              patch.object(orb,'line',side_effect=lambda frame,reader,rect,*args:
                  ('发动效果' if rect==(745,882,883,927) else title)),
              patch.object(orb,'card_matches',return_value=cards),
              patch.object(orb,'card_side',return_value='own'),
              patch.object(orb,'field_stats',side_effect=lambda f,r,enemy=False: enemies if enemy else allies),
              patch.object(orb,'board_load',return_value=(0,backrow)),
              patch.object(orb,'enemy_backrow_visible',return_value=backrow),
              patch.object(orb,'attack_arrow',return_value=False)):
            return j.modal(self.frame,self.reader)[1]

    def test_set_cyclone_waits_until_later_turn_and_real_end_phase(self):
        j=orb.Jaden({})
        j.begin(1)
        j.set_turn['cyclone']=1
        plays=[('cyclone',orb.px(545,639))]
        self.assertEqual(self.response(j,'对手结束回合',plays,True),'不追加连锁')
        j.observed_turn=2
        self.assertEqual(self.response(j,'对手结束战斗阶段',plays,True),'不追加连锁')
        self.assertEqual(self.response(j,'对手结束回合',plays,False),'不追加连锁')
        self.assertEqual(self.response(j,'对手结束回合',plays,True),'选择旋风')
        self.assertEqual(j.chain_context,'backrow')

    def test_book_on_visible_dangerous_attacker_and_no_extra_chain(self):
        j=orb.Jaden({})
        j.begin(1)
        j.observed_turn=2
        plays=[(k,orb.px(545+107*i,639)) for i,k in enumerate(('gardna','trap','book'))]
        title='对手宣告了攻击'
        self.assertEqual(self.response(j,title,plays,enemies=[(3000,(714,329))],allies=[(2700,(714,607))]),'选择月之书')
        self.assertEqual(j.chain_target,(714,329))
        j.chain_choice=None
        self.assertEqual(self.response(j,title,plays,enemies=[(1000,(714,329)),(3500,(912,329))]),'选择死灵守卫者')
        j.chain_choice=None
        j.effect='book'
        self.assertEqual(self.response(j,title,plays,enemies=[(3000,(714,329))]),'不追加连锁')

    def test_cyclone_does_not_confirm_wrong_card_when_circle_was_called(self):
        j=orb.Jaden({})
        j.begin(1)
        j.observed_turn=2
        cards=[('cyclone',orb.px(545,639))]
        self.assertEqual(self.response(j,'对手发动了黑之魔导阵的效果',cards),'选择旋风')
        self.assertEqual(j.chain_context,'circle')
        j.effect='cyclone'
        j.disruption_context='circle'
        def modal(name,enabled=True):
            with (patch.object(orb,'phase_visible',return_value=True),
                  patch.object(orb,'blue_ratio',side_effect=[.9,.9 if enabled else .1]),
                  patch.object(orb,'line',side_effect=['选择要破坏的卡','确认',name]),
                  patch.object(orb,'_selected_enemy',return_value=True),
                  patch.object(orb,'legal_enemy_slots',return_value=[(545,639),(652,639)])):
                return j.modal(self.frame,self.reader)
        self.assertEqual(modal('',False),(orb.px(545,639),'查找黑魔导阵'))
        j.action_time-=1
        self.assertEqual(modal('其他永续魔法'),(orb.px(652,639),'查找黑魔导阵'))
        self.assertEqual(modal('黑之魔导阵')[1],'确认干扰目标')

    def test_cyclone_name_does_not_confuse_cosmic_cyclone(self):
        self.assertTrue(orb.named_quick_spell('cyclone','气旋'))
        self.assertTrue(orb.named_quick_spell('cyclone','旋风'))
        self.assertFalse(orb.named_quick_spell('cyclone','宇宙气旋'))
        self.assertFalse(orb.named_quick_spell('cyclone','宇宙旋风'))

    def test_card_candidate_needs_hand_card_surface_not_blue_board(self):
        # Based on the first real run: the board left of two Neos cards was
        # erroneously recognised as Miracle Contact.
        self.frame.paste((48,64,86),(634,870,676,955))
        self.frame.paste((239,223,198),(713,941,744,955))
        self.assertFalse(orb.hand_card_surface(self.frame,659,893))
        self.assertTrue(orb.hand_card_surface(self.frame,727,901))

    def test_five_card_fan_keeps_outer_cards_and_distinct_copies(self):
        import cv2
        import numpy as np
        from jaden_features import FEATURES

        # Reconstruct the two visible hand layouts from our templates, not
        # screenshots. Most of the artwork is covered by the next card.
        positions=((647,912),(698,904),(752,900),(803,905),(875,913))
        for last in ('fusion','trap'):
            with self.subTest(rightmost=last):
                names=['mole','neos','poly','fusion',last]
                frame=Image.new('RGB',(1626,971),(47,64,84))
                for i,(name,(x,y)) in enumerate(zip(names,positions)):
                    art=cv2.resize(np.asarray(FEATURES[name],dtype=np.uint8),
                                   (79,79),interpolation=cv2.INTER_CUBIC)
                    left,width=(x-39,79) if i==4 else (x-19,40)
                    frame.paste(Image.fromarray(art[:,:width]),(left,y-39))
                    frame.paste((230,212,182),(left+4,y+40,left+width,958))
                hand=orb.card_matches(frame,True)
                self.assertEqual([key for key,_ in hand],names)
                for (_,pos),(x,y) in zip(hand,positions):
                    self.assertAlmostEqual(pos[0]*1626,x,delta=4)

    def six_fan(self,names=('instant','neos','trap','fusion','book','alias'),left_y=918):
        import cv2
        import numpy as np
        from jaden_features import FEATURES

        # Synthetic, partly overlapped illustrations. The first card's text
        # panel is clipped; the last card exposes its full illustration.
        positions=((632,left_y),(679,907),(726,903),(775,902),(819,908),(868,912))
        frame=Image.new('RGB',(1626,971),(47,64,84))
        for i,(name,(x,y)) in enumerate(zip(names,positions)):
            color=(180,55,130) if name=='trap' else (
                (190,140,72) if name in ('neos','alias','mole') else (38,160,145))
            frame.paste(color,(x-12,y-60,x+12,y-47))
            frame.paste(color,(x-28,y-28,x-20,y+28))
            art=cv2.resize(np.asarray(FEATURES[name],dtype=np.uint8),
                           (79,79),interpolation=cv2.INTER_CUBIC)
            a,b={2:(0,26),4:(19,42),5:(0,79)}.get(i,(0,40))
            frame.paste(Image.fromarray(art[:,a:b]),(x-19+a,y-39))
            if i:frame.paste((230,212,182),(x-14,y+40,x+18,958))
        return frame

    def test_six_fan_recovers_clipped_cards_and_preserves_copies(self):
        for names in (['instant','neos','trap','fusion','book','alias'],
                      ['instant','neos','book','fusion','trap','alias'],
                      ['instant','neos','trap','neos','book','neos']):
            with self.subTest(names=names):
                hand=orb.card_matches(self.six_fan(names),True)
                self.assertEqual([k for k,_ in hand],names)
                for (_,pos),x in zip(hand,(632,679,726,775,819,868)):
                    self.assertAlmostEqual(pos[0]*1626,x,delta=5)

    def test_six_fan_no_guess_with_missing_surface_or_ambiguous_art(self):
        from jaden_features import FEATURES
        for rect,missing in (((620,858,644,871),'instant'),  # Title
                             ((604,890,612,946),'instant'),  # Side frame
                             ((708,942,743,958),'trap')):    # Interior panel
            with self.subTest(rect=rect):
                frame=self.six_fan()
                frame.paste((47,64,84),rect)
                hand=orb.card_matches(frame,True)
                # Reject the unverified slot, not the independently strong one.
                expected=['instant','neos','trap','fusion','book','alias']
                expected.remove(missing)
                self.assertEqual([k for k,_ in hand],expected)
        with patch.dict(FEATURES,{'cyclone':FEATURES['instant']}):
            hand=orb.card_matches(self.six_fan(),True)
            self.assertFalse({'instant','cyclone'} & {k for k,_ in hand})

    def test_partial_six_fan_needs_four_original_anchors(self):
        # A short exposed strip of Book matches normally here, while a
        # similarly clipped Trap needs the second pass. Never count it as
        # an anchor for another uncertain slot. Slot three is obscured.
        for fifth,expected in (
                ('book',['mole','neos','fusion','book','alias']),
                ('trap',['neos','fusion','alias'])):
            with self.subTest(fifth=fifth):
                frame=self.six_fan(('mole','neos','trap','fusion',fifth,'alias'),left_y=914)
                frame.paste((47,64,84),(699,838,748,958))
                hand=orb.card_matches(frame,True)
                self.assertEqual([k for k,_ in hand],expected)
                self.assertTrue(all(abs(pos[0]*1626-726)>20 for _,pos in hand))

    def test_six_fan_needs_three_spread_anchors(self):
        frame=self.six_fan()
        for xs in ((679,775),(679,726,775),(647,698,752,803,875)):
            with self.subTest(xs=xs):
                picks=[('neos',x,906) for x in xs]
                self.assertIs(orb._complete_six_card_fan(frame,None,{'a':None,'b':None},picks),picks)

    def test_fan_edge_requires_a_real_panel_below_the_illustration(self):
        # At the left wing the slanted panel shows only three full rows
        # below the artwork centre; a fourth row appears farther inward.
        self.frame.paste((235,215,185),(634,955,667,958))
        self.assertFalse(orb.hand_card_surface(self.frame,647,912))
        self.frame.paste((235,215,185),(655,954,667,955))
        self.assertTrue(orb.hand_card_surface(self.frame,647,912))
        self.frame.paste((235,215,185),(860,926,894,941))
        self.assertFalse(orb.hand_card_surface(self.frame,875,913))

    def test_leftmost_contact_panel_clipped_to_a_four_pixel_corner(self):
        # The last few visible rows of Miracle Contact at the outer edge.
        # A bright illustration and only three panel rows are insufficient.
        self.frame.paste((241,234,188),(636,925,664,942))
        self.frame.paste((232,216,193),(646,955,658,958))
        self.assertFalse(orb.hand_card_surface(self.frame,646,915))
        self.frame.paste((232,216,193),(655,954,659,955))
        self.assertTrue(orb.hand_card_surface(self.frame,646,915))
        self.frame.paste((232,216,193),(769,955,781,958))
        self.frame.paste((232,216,193),(777,954,781,955))
        self.assertFalse(orb.hand_card_surface(self.frame,774,915))

    def test_two_attackers_remove_the_smaller_blackwing_first(self):
        # T3: the only way to clear both with strict ATK advantage is to
        # reserve the 3100 for the 2600. No opponent identity is needed.
        allies=[(3100,(813,607)),(2500,(714,607))]
        enemies=[(2600,(714,425)),(1300,(912,329))]
        outcome,move=orb.attack_plan(allies,enemies,4000)
        self.assertEqual(outcome,(2,1700))
        self.assertEqual(move,(allies[1],enemies[1][1]))

    def test_bright_live_atk_is_recognised_but_defense_is_not_an_attacker(self):
        # From the real third-turn Battle Phase screenshot.
        def read(frame,reader,rect,*args):
            return {(666,595):'2500',(765,595):'RTK3.100',(864,595):'DEF2000'}.get(rect[:2],'')
        with patch.object(orb,'line',side_effect=read):
            self.assertEqual(list(orb.field_stats(self.frame,self.reader)),[(3100,(813,607))])

    def test_live_battle_does_not_pass_when_brave_can_beat_yusei_monsters(self):
        j=orb.Jaden({})
        def stats(frame,reader,enemy=False):
            return [(1300,(912,329)),(2600,(714,425))] if enemy else [(3100,(813,607))]
        with (patch.object(orb,'field_stats',side_effect=stats),
              patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'board_load',return_value=(2,True)),
              patch.object(orb,'opponent_lp',return_value=4000)):
            self.assertIn('3100',j.step(self.frame,self.reader,'你战斗',3)[1])

    def test_face_down_fusion_turns_up_when_it_adds_a_safe_clear(self):
        from time import monotonic
        j=orb.Jaden({})
        opts=[(2500,(714,607))]
        def stats(frame,reader,enemy=False):
            return [(1300,(912,329)),(2600,(714,425))] if enemy else [(3100,(813,607))]
        with (patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'defensive_attackers',return_value=opts),
              patch.object(orb,'field_stats',side_effect=stats),
              patch.object(orb,'enemy_defenders',return_value=[]),
              patch.object(orb,'board_load',return_value=(2,True))):
            self.assertEqual(j.step(self.frame,self.reader,'你行动',3)[1],'检查守备怪兽')
            j.action_time=monotonic()
            with (patch.object(orb,'region',return_value=[([[777,749],[849,777]],'反转召唤',.99)]),
                  patch.object(orb,'line',return_value='')):
                self.assertEqual(j.step(self.frame,self.reader,'你行动',3)[1],'反转召唤 · 恢复战斗')

    def test_flip_is_never_guessed_when_button_is_unavailable(self):
        j=orb.Jaden({})
        j.begin(3)
        j.state='position'
        j.action_time-=3
        with (patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'region',return_value=[]),patch.object(orb,'line',return_value='')):
            self.assertEqual(j.step(self.frame,self.reader,'你行动',3)[1],'取消表示变更')

    def test_face_up_defense_is_not_confused_with_the_printed_attack(self):
        def read(frame,reader,rect,*args):
            return {(865,319):'1300',(865,339):'DEF-400'}.get(rect[:2],'')
        with patch.object(orb,'line',side_effect=read):
            self.assertEqual(list(orb.enemy_defenders(self.frame,self.reader,[(2700,(714,425))])),[(400,(912,329))])

    def test_missed_first_fusion_menu_try_second_visible_copy_once(self):
        j=orb.Jaden({})
        cards=[('fusion',(.46,.93)),('fusion',(.53,.93))]
        with (patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'card_matches',return_value=cards)):
            self.assertEqual(j.step(self.frame,self.reader,'你行动',1)[0],(.46,.93))
            with patch.object(orb,'line',side_effect=['发动','月之书']):
                self.assertEqual(j.step(self.frame,self.reader,'你行动',1)[1],'收起卡片')
            self.assertEqual(j.step(self.frame,self.reader,'你行动',1)[0],(.53,.93))
            with patch.object(orb,'line',side_effect=['发动','新宇结合']):
                self.assertEqual(j.step(self.frame,self.reader,'你行动',1)[1],'发动新宇结合')
