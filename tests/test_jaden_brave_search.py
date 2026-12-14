import unittest
from unittest.mock import patch

import orb_duel as orb


class BraveSearchTests(unittest.TestCase):
    prompt='选择卡从你的牌组加入手卡。'
    confirm=(orb.px(811,901),'确认选择')
    first=('instant',orb.px(546,639))
    second=('fusion',orb.px(652,640))
    third=('fusion',orb.px(759,640))

    def setUp(self):
        self.j=orb.Jaden({})
        self.j.begin(3)
        self.j.waiting=True
        self.options=[self.first,self.second,self.third]
        self.j.materials=['neos','gardna']

    def modal(self,title=None,selected='奇迹接触',side='own',phase='你战斗步骤',
              left=None,ready=True,narrow=None):
        title=title or self.prompt
        words={(482,538,881,570):title,(745,882,883,927):'确认',
               (482,538,751,570):title if narrow is None else narrow,
               (584,232,728,268):selected,(25,550,144,589):selected if left is None else left,
               (921,101,1067,127):phase}
        with (patch.object(orb,'phase_visible',return_value=True),
              patch.object(orb,'blue_ratio',side_effect=[.94,.94 if ready else .1]),
              patch.object(orb,'line',side_effect=lambda f,r,box,*a:words.get(box,'')),
              patch.object(orb,'card_side',return_value=side),
              patch.object(orb,'card_matches',return_value=self.options)):
            return self.j.modal(None,None)

    def test_slide_in_click_then_check_selected_title_and_same_slot(self):
        self.j.waiting=False
        self.options=[self.first]
        self.assertEqual(self.modal(title='选择卡从',ready=False)[1],'选择技能卡片 · instant')
        self.options=[self.first,self.second,self.third]
        self.assertEqual(self.modal(),(self.second[1],'改选检索 · 新宇结合'))
        self.assertIsNone(self.modal())  # Still showing the old frame.
        self.assertIsNone(self.modal(selected='新宇结合',left='奇迹接触'))
        self.assertIsNone(self.modal(selected='新宇结合',narrow=''))
        self.options=[self.first,self.third]
        self.assertIsNone(self.modal(selected='新宇结合'))
        self.options=[self.first,self.second]
        self.assertEqual(self.modal(selected='新宇结合',side=None),self.confirm)
        self.assertFalse(self.j.waiting)
        self.assertEqual(self.j.materials,['neos','gardna'])

    def test_unchanged_legal_choice_is_confirmed_once_without_repick(self):
        self.options=[self.first,('instant',orb.px(653,639)),self.third,('magma',orb.px(961,639))]
        self.assertEqual(self.modal(self.prompt+'#',narrow=self.prompt)[0],self.third[1])
        self.j.action_time-=2
        self.assertIsNone(self.modal(ready=False))
        self.assertIsNone(self.modal(left=''))
        self.assertEqual(self.modal(),self.confirm)
        self.assertIsNone(self.j.search_retry)
        self.assertEqual(self.modal(),self.confirm)  # stale frame can't issue another correction

    def test_no_other_verified_slot_no_correction(self):
        for other,side in [(self.second,'enemy'),(self.second,None),(('god',orb.px(760,629)),'own'),
                           (('fusion',orb.px(961,639)),'own'),(('fusion',orb.px(652,757)),'own'),
                           (('fusion',orb.px(545,639)),'own'),(('instant',orb.px(653,639)),'own')]:
            with self.subTest(other=other,side=side):
                self.j.waiting=True
                self.options=[self.first,other]
                self.assertEqual(self.modal(side=side),self.confirm)

    def test_no_change_to_existing_selection_skill_material_or_attack(self):
        for kwargs in [dict(selected='新宇结合'),dict(selected='奇迹接触品'),dict(left='新宇结合'),
                       dict(phase='你行动步骤'),dict(phase='对手战斗步骤'),dict(title='选择卡送去墓地。'),
                       dict(title='选择怪兽移回其拥有者的牌组。'),dict(title='选择怪兽为攻击对象。'),
                       dict(title='请选择要发动的任意效果。'),dict(title='选择技能卡片加入手卡。')]:
            with self.subTest(kwargs=kwargs):
                self.j.waiting=True
                self.assertEqual(self.modal(**kwargs),self.confirm)
        self.j.waiting=False
        self.assertEqual(self.modal(),self.confirm)

    def test_new_panel_or_turn_does_not_inherit_search(self):
        self.assertEqual(self.modal()[0],self.second[1])
        self.assertEqual(self.modal(title='选择卡送去墓地。'),self.confirm)
        self.j.waiting=True
        self.assertEqual(self.modal()[0],self.second[1])
        self.j.begin(5)
        self.assertIsNone(self.j.search_retry)
        self.assertFalse(self.j.waiting)
