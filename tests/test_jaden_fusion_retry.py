"""Simulate a dropped selection or confirmation, never a blind second tap."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

import orb_duel as orb


class RetryProof(unittest.TestCase):
    def setUp(self):
        self.now=100.
        for mock in (patch.object(orb,'time',SimpleNamespace(monotonic=lambda:self.now)),
                     patch.object(orb,'line',side_effect=lambda f,r,rect,c:self.words.get(rect,'')),
                     patch.object(orb,'card_matches',side_effect=lambda *a,**kw:self.cards),
                     patch.object(orb,'phase_visible',return_value=True)):
            mock.start()
            self.addCleanup(mock.stop)

    def start(self,confirm=False):
        self.j=orb.Jaden({})
        self.j.begin(4)
        self.j.fusion_source='fusion'
        self.j.fusion_turn=4
        self.im=Image.new('RGB',(1626,971))
        self.im.paste((5,142,230),(500,538,1140,539))
        self.im.paste((6,106,186),(500,540,1140,566))
        self.im.paste((16,100,175),(500,566,1140,571))
        self.im.paste((62,62,62),(681,876,944,926))
        self.border(545)
        self.border(652)
        self.cards=[('brave',orb.px(x,638)) for x in (545,652)]
        self.words={(973,61,1050,103):'回合4',(921,101,1067,127):'你行动步骤',
                    (745,882,883,927):'确认',(482,538,881,570):'选择一个融合怪兽特殊召唤。',
                    (548,583,565,606):'7',(25,550,152,588):'新宇结合'}
        self.assertEqual(self.tick(),(orb.px(545,638),'选择融合怪兽 · brave'))
        if confirm:
            self.select()
            self.assertEqual(self.tick(),(orb.px(811,901),'确认选择'))
        self.assertIsNotNone(self.j.fusion_retry)

    def border(self,x,color=(15,30,205)):
        for u in (x-37,x+37):self.im.paste(color,(u,610,u+2,667))

    def select(self):
        self.border(545,(94,123,115))
        self.im.paste((0,100,195),(681,876,944,926))
        self.words[25,550,352,588]=self.words[584,232,980,268]='元素一英雄勇猛新宇侠'

    def tick(self,dt=0):
        self.now+=dt
        return self.j.modal(self.im,object())

    def test_delayed_select_and_confirm_once_each_without_recommitting(self):
        self.start()
        original=self.j.fusion_pick
        self.assertIsNone(self.tick(1.6))  # one late read is insufficient
        self.assertIsNone(self.tick(.1))
        self.assertEqual(self.tick(.2)[0],orb.px(545,638))
        self.assertIsNone(self.tick(.4))
        self.assertIs(self.j.fusion_pick,original)
        with self.assertLogs(level='WARNING'):
            self.assertIsNone(self.tick(2))
        self.assertIsNone(self.tick(1))
        self.assertIs(self.j.fusion_pick,original)
        self.select()  # even after exhaustion a late acknowledgement is valid
        self.assertEqual(self.tick(),(orb.px(811,901),'确认选择'))
        self.assertIsNone(self.tick(.5))
        self.assertIsNone(self.tick(.7))
        self.assertEqual(self.tick(.5)[0],orb.px(811,901))
        self.assertIsNone(self.tick(.2))
        self.assertFalse(self.j.waiting or self.j.fusion_pick or self.j.materials)
        with self.assertLogs(level='WARNING'):
            self.assertIsNone(self.tick(2))
        self.assertIsNone(self.tick(1))
        self.assertIsNone(self.j.fusion_retry)

    def test_wrong_turn_step_heading_footer_level_source_or_identity(self):
        for confirm in (False,True):
            for rect,value in [((973,61,1050,103),'回合6'),((921,101,1067,127),'对手行动步骤'),
                               ((745,882,883,927),'取消'),((482,538,881,570),'选择卡送去墓地。'),
                               ((548,583,565,606),'9'),
                               ((584,232,980,268),'元素一英雄新宇侠骑士') if confirm else
                               ((25,550,152,588),'奇迹接触')]:
                with self.subTest(confirm=confirm,rect=rect):
                    self.start(confirm)
                    self.assertIsNone(self.tick(.5))
                    self.words[rect]=value
                    self.assertIsNone(self.tick(1.5))
                    self.assertIsNone(self.j.fusion_retry)

    def test_switched_copy_art_zone_ownership_and_highlight_cancel_the_receipt(self):
        for confirm in (False,True):
            for change in ('second','other','badge','portrait','enemy','other_art','recognition'):
                with self.subTest(confirm=confirm,change=change):
                    self.start(confirm)
                    self.assertIsNone(self.tick(.5))
                    if change=='second':self.border(652,(94,123,115))
                    if change=='other':
                        self.border(545)
                        self.border(652,(94,123,115))
                    if change=='badge':
                        mask=Image.frombytes('1',(16,16),bytes.fromhex(orb._BRAVE_BADGES['deck']))
                        self.im.paste((200,110,25),(507,673,523,689),mask)
                    if change=='portrait':self.im.paste((200,0,0),(523,613,565,647))
                    if change=='other_art':self.im.paste((200,0,0),(630,613,672,647))
                    if change=='enemy':self.border(545,(215,30,10))
                    if change=='recognition':self.cards=self.cards[1:]
                    self.assertIsNone(self.tick(1.5))
                    self.assertIsNone(self.j.fusion_retry)

    def test_expiration_reset_and_new_turn_do_not_replay(self):
        self.start()
        self.assertIsNone(self.tick(.5))
        with self.assertLogs(level='WARNING'):
            self.assertIsNone(self.tick(8))
        self.assertIsNone(self.j.fusion_retry)
        self.assertTrue(self.j.waiting)
        self.start(True)
        self.j.begin(6)
        self.assertIsNone(self.j.fusion_retry)
        self.assertIsNone(self.tick(2))

    def test_delayed_gray_before_confirmation_cannot_reselect_or_rearm(self):
        self.start()
        gray=self.im.copy()
        old_words=self.words.copy()
        self.select()
        self.assertEqual(self.tick(.1)[1],'确认选择')
        blue,selected=self.im,self.words
        self.im,self.words=gray,old_words
        with self.assertLogs(level='WARNING') as warning:
            for dt in (.4,2):
                self.assertIsNone(self.tick(dt))
                self.assertIsNone(self.j.fusion_pick)
        self.assertEqual(len(warning.output),1)
        self.im,self.words=blue,selected
        for dt in (.4,2):
            self.assertIsNone(self.tick(dt))
            self.assertIsNone(self.j.fusion_pick)
        self.words[482,538,881,570]='选择卡送去墓地。'
        self.assertIsNone(self.tick(1))
        self.assertIsNone(self.j.fusion_retry)


@unittest.skipUnless(os.environ.get('JADEN_LIVE5_ARCHIVE'),'saved duel menu images')
class ArchivedFusion(unittest.TestCase):
    def test_every_dropped_click_on_same_six_real_brave_frames(self):
        from duel_assist import OCRReader
        reader=OCRReader()
        root=Path(os.environ['JADEN_LIVE5_ARCHIVE'])

        def frame(n):
            reader.begin_frame()
            with Image.open(root/f'02-{n:03}.png') as im:
                return im.convert('RGB')

        session=orb.OrbSession(None,{'deck':{'manual_profile':None}},
                               SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        session.stage='match'
        j=session.turns=orb.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(frame(40)))
        j.begin(2)
        j.fusion_source='fusion'
        j.fusion_turn=2
        j.summoned=j.position_checked=True
        now=100.
        with patch.object(orb,'time',SimpleNamespace(monotonic=lambda:now)), \
             patch.object(j.routes,'receipt',wraps=j.routes.receipt) as commits:
            for n in range(45,51):
                first=session.step(frame(n),reader)
                self.assertIn('选择融合' if n%2 else '确认选择',first[1])
                self.assertFalse(j.routes.active)
                before=list(j.materials)
                now+=.4
                self.assertIsNone(session.step(frame(n),reader))
                now+=1.4
                retry=session.step(frame(n),reader)
                self.assertIn('重选同一实体' if n%2 else '重试确认',retry[1])
                self.assertAlmostEqual(first[0][0],retry[0][0],delta=3/1626)
                self.assertAlmostEqual(first[0][1],retry[0][1],delta=3/971)
                self.assertEqual(j.materials,before)
                now+=.5
        self.assertEqual(commits.call_count,3)
        self.assertEqual(j.materials,['neos','gardna'])
        self.assertFalse(j.waiting or j.fusion_pick)
