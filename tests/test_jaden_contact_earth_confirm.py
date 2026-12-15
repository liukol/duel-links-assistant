"""Real T8 Miracle Contact: the round label is weak and the EX border pulses."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
import orb_duel as ui


@unittest.skipUnless(os.environ.get('JADEN_STALE_BRAVE_ATTACK_ARCHIVE'),'saved #18 T8 Extra picker')
class ContactEarthArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.root=Path(os.environ['JADEN_STALE_BRAVE_ATTACK_ARCHIVE'])

    def frame(self,n):
        self.reader.begin_frame()
        stem=f'{n:03d}' if isinstance(n,int) else n
        with Image.open(self.root/(stem+'.png')) as src:return src.convert('RGB')

    def selected(self):
        game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                           SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        j=game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(self.frame(1)))
        j.begin(8)
        j.fusion_turn=6
        actions=('选择手牌 · instant','发动奇迹接触','跳过决斗对白','跳过卡片展示',
                 '不追加连锁','选择融合怪兽 · earth')
        for n,label in enumerate(actions,119):
            self.assertEqual(game.step(self.frame(n),self.reader)[1],label,n)
        self.assertEqual(j.fusion_pick[:6],(8,'instant','earth',652,757,None))
        self.assertIs(j.contact_earth_fade[0].pick,j.fusion_pick)
        return game,j

    def test_contact_confirms_original_slot_once_on_both_real_pulses(self):
        for name,age in (('wait-13',3),('wait-13-after-124',9.6)):
            with self.subTest(frame=name):
                game,j=self.selected()
                f=self.frame(name)
                self.assertEqual(ui._selected_own_slot(f,652,757),name=='wait-13')
                self.assertEqual(ui._picker_marked(f,652,757,'own'),name!='wait-13')
                self.assertEqual(ui.line(f,self.reader,(973,61,1050,103),.76),'回合8')
                with patch.object(j.contact_earth_fade[0],'sent',ui.time.monotonic()-age):
                    self.assertEqual(game.step(f,self.reader),(ui.px(811,901),'确认选择'))
                self.assertFalse(j.waiting or j.fusion_pick or j.fusion_retry or j.contact_earth_fade)
                self.assertEqual(j.materials,[])
                self.assertIsNone(game.step(self.frame(name),self.reader))
                # Last archived image: the real unselected material grid.
                self.assertEqual(game.step(self.frame('last'),self.reader)[1],'选择融合素材 · neos')
                self.assertEqual(j.fusion_pick[:6],(8,'instant','neos',545,638,'grave'))

    def test_changed_grid_mark_badge_or_stale_pick_cannot_confirm(self):
        game,j=self.selected()
        pick=j.fusion_pick
        f=self.frame('wait-13-after-124')
        for change in ('other','double','badge','portrait','neighbor','grey','enemy','stale'):
            with self.subTest(change=change):
                bad=f.copy()
                if change in ('other','double'):
                    for x in (759-37,759+37):
                        bad.paste((52,88,152),(x-2,730,x+3,783))
                    self.assertTrue(ui._picker_marked(bad,759,757,'own'))
                if change in ('other','enemy'):
                    for x in (652-37,652+37):
                        bad.paste((9,51,185) if change=='other' else (216,29,20),(x-2,730,x+3,783))
                if change=='badge':bad.paste('black',(611,791,631,811))
                if change=='portrait':bad.paste(f.crop((736,731,782,771)),(629,731))
                if change=='neighbor':bad.paste('black',(736,731,782,771))
                if change=='grey':bad.paste(self.frame(124).crop((676,866,954,936)),(676,866))
                self.reader.begin_frame()
                with patch.object(j.contact_earth_fade[0],'sent',ui.time.monotonic()-(16 if change=='stale' else 3)):
                    self.assertIsNone(game.step(bad,self.reader))
                    self.assertIs(j.fusion_pick,pick)
        j.begin(9)
        self.assertIsNone(j.contact_earth_fade)

    def test_recheck_never_overrides_conflicting_turn_source_title_or_name(self):
        game,j=self.selected()
        pick=j.fusion_pick
        f=self.frame('wait-13')
        read=ui.line
        for box,wrong in (((979,63,1043,99),'回合6'),((984,69,1043,97),'回合6'),
                          ((973,61,1050,103),'回合6'),((1243,811,1360,837),'发动[新宇结合]'),
                          ((482,538,881,570),'选择卡送去墓地。'),
                          ((25,550,352,588),'元素一英雄新宇侠骑士'),
                          ((584,232,980,268),'元素一英雄勇猛新宇侠')):
            def changed(frame,reader,rect,minimum=.82):
                if rect==box:return wrong
                if rect==(973,61,1050,103) and minimum>=.80:return ''
                return read(frame,reader,rect,minimum)
            with self.subTest(box=box),patch.object(ui,'line',side_effect=changed), \
                    patch.object(j.contact_earth_fade[0],'sent',ui.time.monotonic()-4):
                self.reader.begin_frame()
                self.assertIsNone(game.step(f,self.reader))
                self.assertIs(j.fusion_pick,pick)
