"""Pre-attack preservation from saved #16. No game window or input."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
import jaden_goal_gate as guard
from jaden_lane_evidence import empty_at
import orb_duel as ui


@unittest.skipUnless(os.environ.get('JADEN_CLEAR_DIRECT_ARCHIVE'),'saved 153318 Kaiba duel')
class ClearDirectArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()
        cls.root=Path(os.environ['JADEN_CLEAR_DIRECT_ARCHIVE'])

    def read(self,n):
        self.reader.begin_frame()
        stem=f'{n:03d}' if isinstance(n,int) else n
        with Image.open(self.root/(stem+'.png')) as src:return src.convert('RGB')

    def ready(self,late=False):
        game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                            SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
        game.stage='match'
        j=game.turns=ui.Jaden(None,production_routes=True)
        self.assertTrue(j.observe_deck(self.read(1)))
        j.begin(3)
        j.position_checked=True
        for n,cmd in enumerate(('选择手牌 · mole','通常召唤 · mole','选择高亮空位','跳过决斗对白'),31):
            self.assertEqual(game.step(self.read(n),self.reader)[1],cmd)
        if late:
            # Replay the logged Contact to reach the second, independent
            # decision point without applying the earlier new opportunity.
            with patch.object(guard,'clear_direct_probe',return_value=('fallback',None,'旧策略对照')):
                self.assertEqual(game.step(self.read(35),self.reader)[1],'选择手牌 · instant')
            for n,cmd in enumerate(('发动奇迹接触','选择高亮空位','跳过决斗对白','不追加连锁',
                                    '选择融合怪兽 · brave','确认选择','选择融合素材 · neos',
                                    '确认选择','选择融合素材 · mole','确认选择','选择攻击表示',
                                    '确认攻击表示','选择高亮空位',None),36):
                out=game.step(self.read(n),self.reader)
                self.assertEqual(None if out is None else out[1],cmd)
        return game,j

    def locked(self,late=False):
        game,j=self.ready(late)
        n=50 if late else 35
        self.assertIsNone(game.step(self.read(n),self.reader))
        first=j.direct_clear_sample
        self.assertIsNotNone(first)
        self.assertIsNone(j.direct_clear_offer)
        # The archive has one untouched frame at each decision. Replay
        # its pixels as a second exposure after a controlled elapsed time.
        # Do not call that a second independently archived observation.
        with patch.object(guard,'perf_counter',return_value=first.at+.25):
            self.assertEqual(game.step(self.read(n),self.reader)[1],'打开阶段菜单')
        self.assertEqual(j.state,'direct_clear_phase')
        return game,j

    def menu(self,n):
        # Actual native T3 menu, but paired with the earlier board. The
        # alternate route did not run live, so this is a UI control fixture.
        f=self.read(n)
        rect=(979,419,1156,721)
        f.paste(self.read(64).crop(rect),rect)
        return f

    def test_two_actual_decision_boards_then_native_battle_only(self):
        for late in (False,True):
            g,j=self.locked(late)
            n=50 if late else 35
            f=self.menu(n)
            self.assertTrue(guard.battle_offered(f,self.reader,3))
            key,sent,issued=j.direct_clear_offer
            self.assertFalse(issued)
            self.assertEqual(key[3],(((714,508),3100),((912,607),3100)) if late else
                                    (((714,508),3200),((912,607),900)))
            with patch.object(j,'direct_clear_offer',(key,ui.time.monotonic(),False)):
                self.assertEqual(g.step(f,self.reader)[1],'进入战斗阶段')
                self.assertIsNone(g.step(f,self.reader))  # no duplicate battle click
            # The next saved battle board really has a third monster and
            # different ATK. Drop the prediction and read the new attack.
            self.assertEqual(g.step(self.read(66),self.reader)[1],'选择己方怪兽 · ATK 3200')
            self.assertIsNone(j.direct_clear_offer)

    def test_current_card_zone_lp_and_ownership_are_not_decoration(self):
        for n,spell in ((35,'instant'),(50,'fusion')):
            f=self.read(n)
            self.assertIsNone(ui.opponent_lp(f,self.reader))
            self.assertIsNotNone(guard.clear_direct_key(f,self.reader,3,spell))
            self.assertIsNone(guard.clear_direct_key(f,self.reader,3,'instant' if n==50 else 'fusion'))
            # Same triangle texture cannot replace the missing neutral rails.
            bad=f.copy()
            bad.paste((137,136,146),(780,332,846,346))
            self.reader.begin_frame()
            self.assertFalse(empty_at(bad,813,334))
            self.assertIsNone(guard.clear_direct_key(bad,self.reader,3,spell))
            for box in ((677,432,748,496),(882,533,950,591),(486,122,615,197)):
                bad=f.copy()
                bad.paste((43,43,44),box)
                self.reader.begin_frame()
                self.assertIsNone(guard.clear_direct_key(bad,self.reader,3,spell))
            for x,y in ((779,335),(880,426),(779,245)):
                bad=f.copy()
                bad.paste(f.crop((780,637,846,726)).rotate(180),(x,y))
                self.reader.begin_frame()
                self.assertIsNone(guard.clear_direct_key(bad,self.reader,3,spell))
        for n in (31,32,34,36,48,49,65,'wait-3'):
            f=self.read(n)
            # 34/49 have only one attacker; pickers and battle themselves
            # cannot lend their numeric HP to a pre-fusion proof.
            self.assertIsNone(guard.clear_direct_key(f,self.reader,3,'instant'))
        f=self.read(35)
        base=ui.line
        with patch.object(ui,'line',side_effect=lambda image,r,rect,minimum=.82:
                          '400' if rect==(44,39,142,86) else base(image,r,rect,minimum)):
            self.assertIsNone(guard.clear_direct_key(f,self.reader,3,'instant'))

    def test_no_action_on_stale_or_changed_board_or_end_only_menu(self):
        g,j=self.ready()
        f=self.read(35)
        _,sample,_=guard.clear_direct_probe(f,self.reader,3,'instant',None)
        with patch.object(guard,'perf_counter',return_value=sample.at+.25):
            self.assertEqual(guard.clear_direct_probe(f,self.reader,3,'instant',sample)[0],'fallback')
        with patch.object(guard,'perf_counter',return_value=sample.at+4.05):
            self.assertEqual(guard.clear_direct_probe(self.read(35),self.reader,3,'instant',sample)[0],'fallback')
        with patch.object(j,'attacked',{(714,508)}):
            self.assertFalse(j._direct_clear_scope(3,'instant'))
        g,j=self.locked()
        key,*_=j.direct_clear_offer
        with patch.object(j,'direct_clear_offer',(key,ui.time.monotonic(),False)), \
             patch.object(ui,'phase_button',return_value=((.658,.64),'结束回合')):
            self.assertIsNone(g.step(self.menu(35),self.reader))
        with patch.object(j,'direct_clear_offer',(key,ui.time.monotonic(),False)):
            self.assertIsNone(g.step(self.read(64),self.reader))  # actually a changed three-monster board
        self.assertFalse(j.direct_clear_offer[-1])
