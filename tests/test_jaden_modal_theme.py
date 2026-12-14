"""Exercise modal dispatch only. All commands stay Python return values.

The archive tests suppress *only* the translucent band's score. The original
screenshots, card detector, rails, labels, stage and button checks stay live.
Missing physical presentations (Book, discard and attack start) use synthetic
fixtures explicitly; these are not evidence that the client printed the text.
"""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

import orb_duel as ui


def session(turn, observed=None, **values):
    match = ui.OrbSession(None, {}, SimpleNamespace(on_task=lambda *_:None), 0)
    match.stage = 'match'
    j = match.turns = ui.Jaden(None)
    j.begin(turn)
    j.observed_turn = observed or turn
    for key, value in values.items():
        setattr(j, key, value)
    return match


def synthetic(wrapped=False):
    image = Image.new('RGB', (1626, 971), (129, 82, 30))
    y = 527 if wrapped else 538
    image.paste((5, 108, 225), (500, y, 1140, y+(2 if wrapped else 1)))
    y = 574 if wrapped else 566
    image.paste((10, 88, 109), (500, y, 1140, y+5))
    footer(image, False)
    return image


def footer(image, ready):
    color = (8, 100, 220) if ready else (60, 60, 60)
    image.paste(color, (681, 876, 944, 926))


def slot(image, x=545, side='enemy', selected=False, horizontal=False):
    radius = 53 if horizontal else 37
    if side == 'enemy':
        color = (186, 47, 3) if selected else (173, 3, 3)
    else:
        color = (54, 89, 151) if selected else (9, 51, 185)
    for edge in (x-radius, x+radius):
        image.paste(color, (edge-1, 610, edge+2, 668))


class GuardedFallback(unittest.TestCase):
    def setUp(self):
        self.im = synthetic()
        self.words = {(973,61,1050,103):'回合4',(921,101,1067,127):'你战斗步骤',
                      (745,882,883,927):'确认'}
        self.enterContext(patch.object(ui, 'line', side_effect=lambda f,r,rect,*a:self.words.get(rect,'')))

    def title(self, value, end):
        self.words[482,538,881,570] = self.words[482,538,end,570] = value

    def test_cancel_clears_receipt_and_a_new_turn_cannot_inherit_it(self):
        j = session(4).turns
        self.assertIsNone(j.panel_pick)
        slot(self.im)
        j._remember_panel(self.im,ui.px(545,639),'attack','sample',True)
        j.begin(6)
        self.assertIsNone(j.panel_pick)
        j._remember_panel(self.im,ui.px(545,639),'attack','sample',True)
        self.assertIsNotNone(j.panel_pick)
        j.effect='cyclone'
        self.words[482,903,542,945]='取消'
        with patch.object(ui, 'legal_enemy_slots', return_value=[]):
            self.assertEqual(j._cyclone_choice(self.im,None,'选择卡并将其破坏。'),
                             (ui.px(515,927),'取消未核实的气旋目标'))
        self.assertIsNone(j.panel_pick)

    def test_attack_current_foreign_target_same_slot_and_disabled_controls(self):
        for horizontal in (False, True):
            self.im = synthetic()
            self.title('选择怪兽为攻击对象。', 685)
            slot(self.im, horizontal=horizontal)
            attacker = (813, 607)
            j = session(4, state='attack_target', attack_power=3100,
                        pending_attacker=attacker, attacked={attacker}).turns
            with patch.object(ui,'target_slot',return_value=ui.px(545,639)):
                for k,v in (('state','scan'),('observed_turn',6),('attacked',set())):
                    with patch.object(j,k,v):
                        self.assertFalse(j.modal(self.im, None))
                self.assertEqual(j.modal(self.im,None)[0],ui.px(545,639))
            footer(self.im,True)
            self.assertIsNone(j.modal(self.im,None))  # blue alone
            slot(self.im,652,selected=True)
            self.assertIsNone(j.modal(self.im,None))  # different slot
            slot(self.im,selected=True,horizontal=horizontal)
            self.assertIsNone(j.modal(self.im,None))  # ambiguous
            slot(self.im,652)
            changed = self.im.copy()
            changed.paste((4,6,8),(524,617,566,650))
            self.assertIsNone(j.modal(changed,None))
            with patch.dict(self.words,{(921,101,1067,127):'对手战斗步骤'}):
                self.assertIsNone(j.modal(self.im,None))
            self.assertEqual(j.modal(self.im,None)[1],'确认选择')
            self.assertIsNone(j.modal(self.im,None))

    def test_book_target_reject_wrong_chains_and_untracked_highlight(self):
        self.title('选择怪兽变为里侧守备表示。',757)
        self.words[921,101,1067,127]='对手战斗步骤'
        slot(self.im)
        j = session(3,4,effect='book').turns
        for wrong in ('trap','earth','cyclone',None):
            with patch.object(j,'effect',wrong):
                self.assertFalse(j.modal(self.im,None))
        with patch.object(ui,'target_slot',return_value=ui.px(545,639)):
            self.assertEqual(j.modal(self.im,None)[1],'干扰对手怪兽')
        footer(self.im,True)
        slot(self.im,side='own',selected=True)
        self.assertIsNone(j.modal(self.im,None))
        slot(self.im,selected=True)
        self.assertIsNone(session(3,4,effect='book').turns.modal(self.im,None))
        self.assertEqual(j.modal(self.im,None)[1],'确认干扰目标')

    def test_discard_requires_hand_owner_same_card_and_cost(self):
        self.title('选择要丢弃的手卡。',666)
        self.words[921,101,1067,127]='对手战斗步骤'
        slot(self.im,side='own')
        j = session(3,4,effect='trap',discard=True).turns
        with patch.object(ui,'card_matches',return_value=[('gardna',ui.px(545,639))]):
            with patch.object(ui,'_material_zone',return_value='grave'):
                self.assertIsNone(j.modal(self.im,None))
            with patch.object(ui,'_material_zone',return_value='hand'):
                self.assertEqual(j.modal(self.im,None)[1],'雷破弃牌 · gardna')
                footer(self.im,True)
                slot(self.im,side='own',selected=True)
                self.words[25,550,352,588]='死灵守卫者'
                self.words[584,232,980,268]='雷破'
                self.assertIsNone(j.modal(self.im,None))
                self.words[584,232,980,268]='死灵守卫者'
                self.assertEqual(j.modal(self.im,None)[1],'确认弃牌')
        self.assertFalse(j.discard)
        self.assertEqual(j.effect,'trap')

    def test_no_action_on_unknown_layout_or_partial_gray(self):
        self.title('选择怪兽为攻击对象。',685)
        slot(self.im)
        j = session(4,state='attack_target',pending_attacker=(714,607),
                    attacked={(714,607)},attack_power=3100).turns
        for rect in ((500,538,1140,539),(500,566,1140,571),(681,876,944,926)):
            damaged=self.im.copy()
            damaged.paste((20,10,5),rect)
            self.assertFalse(j.modal(damaged,None))
        with patch.dict(self.words,{(482,538,881,570):'选择怪兽为攻击对象。并除外'}):
            self.assertFalse(j.modal(self.im,None))


@unittest.skipUnless(os.environ.get('JADEN_LIVE5_ARCHIVE') and os.environ.get('JADEN_LIVE5_CONTROL_ARCHIVE')
                     and os.environ.get('JADEN_ROUTE_ARCHIVE'), 'optional local battle archives')
class RealMenus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.shark=Path(os.environ['JADEN_LIVE5_ARCHIVE'])
        cls.control=Path(os.environ['JADEN_LIVE5_CONTROL_ARCHIVE'])
        cls.batch=Path(os.environ['JADEN_ROUTE_ARCHIVE'])/'194655-de24672'

    def image(self,root,name):
        self.reader.begin_frame()
        with Image.open(root/(name+'.png')) as src:
            return src.convert('RGB')

    def replay(self,match,frame):
        blue=ui.blue_ratio
        with patch.object(ui,'blue_ratio',side_effect=lambda f,rect: .35 if rect==(500,540,1140,566)
                          else blue(f,rect)):
            self.reader.begin_frame()
            return match.step(frame,self.reader)

    def test_shark_contact_second_row_through_both_materials(self):
        match=session(6,fusion_source='instant',contact=True)
        first=self.image(self.shark,'01-029')
        wrong=session(6,fusion_source='poly')
        self.assertIsNone(self.replay(wrong,first))
        labels=['选择融合怪兽 · brave','确认选择','选择融合素材 · neos',
                '确认选择','选择融合素材 · mole','确认选择']
        for n,name in enumerate(labels,29):
            self.assertEqual(self.replay(match,self.image(self.shark,f'01-{n:03d}'))[1],name)
        self.assertEqual(match.turns.materials,['neos','mole'])

    def test_first_turn_short_log_and_sixth_deck_alius_occluding_phase_icon(self):
        root=self.batch.parent/'182247-3d13c05'
        match=session(1,fusion_source='fusion',fusion_turn=1)
        labels=['选择融合怪兽 · brave','确认选择','选择融合素材 · neos',
                '确认选择','选择融合素材 · gardna','确认选择']
        for n,name in enumerate(labels,4):
            frame=self.image(root,f'01-{n:03d}')
            if n==6:
                self.assertTrue(ui.phase_visible(frame))
                self.assertEqual(ui._material_zone(frame,1080,638),'deck')
                blocked=frame.copy()
                blocked.paste((18,24,20),(1041,672,1059,691))
                self.assertTrue(ui.phase_visible(blocked))
                self.assertIsNone(self.replay(match,blocked))
            self.assertEqual(self.replay(match,frame)[1],name)

    def test_both_rails_chain_break_then_physical_enemy_target(self):
        match=session(2,3)
        for n,name in enumerate(['选择雷破','发动雷破','干扰对手怪兽','确认干扰目标'],168):
            # 169 -> 170 jumps over the discard, not saved by the launcher.
            frame=self.image(self.batch,f'03-{n:03d}')
            if n==169:
                self.assertIsNone(self.replay(session(2,3),frame))  # orphan activation
                damaged=frame.copy()
                damaged.paste((25,20,10),(523,616,565,645))
                self.assertIsNone(self.replay(match,damaged))
            if n==171:
                self.assertIsNone(self.replay(session(2,3,effect='trap'),frame))
            self.assertEqual(self.replay(match,frame)[1],name)
        self.assertIsNone(match.turns.effect)

    def test_shark_gardna_selected_same_turn_same_slot_not_another_chain(self):
        # Launcher saved the decision AFTER the click, not the click itself.
        # Replay the receipt with the actual previous grid's own grave Gardna.
        match=session(4,5)
        j=match.turns
        before=self.image(self.shark,'01-023')
        selected=self.image(self.shark,'01-024')
        self.assertIsNone(self.replay(match,selected))
        j.chain_choice=('gardna','死灵守卫者')
        j.action_time=0
        self.assertTrue(j._remember_panel(before,ui.px(545,638),'chain','选择死灵守卫者',True,'gardna'))
        self.assertEqual(self.replay(match,selected)[1],'发动死灵守卫者')
        self.assertEqual(self.replay(match,self.image(self.shark,'01-025'))[1],'不追加连锁')

    def test_cyclone_selected_enemy_and_earth_horizontal_enemy(self):
        for root,names,match in [
                (self.batch,['02-119','02-120'],session(6,effect='cyclone')),
                (self.control,['02-132','02-133'],session(7,effect='earth'))]:
            self.assertEqual(self.replay(match,self.image(root,names[0]))[1],'选择对手卡片')
            self.assertEqual(self.replay(match,self.image(root,names[1]))[1],'确认干扰目标')

    def test_optional_brave_only_correct_own_field_glow(self):
        match=session(3)
        self.assertEqual(self.replay(match,self.image(self.control,'02-069'))[1],'选择可发动效果')
        self.assertEqual(self.replay(match,self.image(self.control,'02-070'))[1],'确认选择')
