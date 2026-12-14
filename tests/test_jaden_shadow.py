"""Pure unit tests. The 01/03 replay labels describe archived public frames;
their reduced facts here are not substitutes for an end-to-end OCR replay.
"""
from dataclasses import replace
from datetime import datetime
import unittest

import numpy as np
from PIL import Image

from jaden_shadow import Attempt, Card, Census, EnemyGuard, Foe, Receipt, Shadow, Stamp, View
from jaden_shadow_replay import _zero_at_centre, empty_lanes, recent_click


def stamp(n=1,turn=3):
    return Stamp('a',turn,n)


def snapshot(n=1,source='instant',phase='own_main'):
    origin='deck' if source=='fusion' else 'grave'
    cards=(Card('A','field',0,'brave',2700,True),Card('B','hand',0,source),
           Card('C',origin,0,'neos'),Card('D',origin,1,'mole'),Card('E','extra',0,'brave'))
    counts=tuple(Census(z,sum(c.zone==z for c in cards),'all_lanes' if z=='field' else 'full_grid')
                 for z in ('hand','field','grave','extra','banished','deck'))
    return View(stamp(n),phase,cards,counts,life=4000,enemy_lanes_known=True,
                clear_backrow=True,free_zones=(1,2),special_allowed=True,
                other_cards=0,discard_reserve=0)


def result(v,rev,dest):
    a,b,c,d,e=v.cards
    return View(stamp(rev),'own_main',(
        a,replace(b,zone='grave',slot=4),replace(c,zone=dest),
        replace(d,zone=dest),replace(e,zone='field',slot=2,power=2500)))


def advise(v):
    s=Shadow()
    s.observe(v)
    proposal=s.advise(v.stamp)
    assert not proposal.automatic
    return proposal


class LedgerTests(unittest.TestCase):
    def test_known_positive_requires_physical_coverage_and_current_attack_rights(self):
        v=snapshot()
        proposal=advise(v)
        self.assertEqual((proposal.line.source,proposal.line.target),('instant','brave'))
        self.assertEqual(proposal.material_ids,('C','D'))
        self.assertEqual(proposal.line.damage,5000)
        self.assertIn('不自动',str(proposal))
        for zone in ('field','hand','grave','extra','banished'):
            for weak in ('top','ocr','click'):
                counts=tuple(replace(c,witness=weak) if c.zone==zone else c for c in v.censuses)
                self.assertIsNone(advise(replace(v,censuses=counts)).line)
        v=snapshot(source='fusion')
        self.assertIsNone(advise(replace(v,censuses=v.censuses[:-1])).line)
        for change in [dict(phase='chain'),dict(phase='battle'),dict(phase='selection'),
                       dict(phase='settling'),dict(special_allowed=None),dict(free_zones=None),
                       dict(clear_backrow=False),dict(clear_backrow=None),dict(life=None),
                       dict(enemy_lanes_known=False),dict(enemies=(Foe(0),)),
                       dict(discard_reserve=None),dict(other_cards=None),
                       dict(cards=(replace(v.cards[0],attack=None),)+v.cards[1:]),
                       dict(cards=v.cards[:-1]),dict(stamp=stamp(1,1))]:
            self.assertIsNone(advise(replace(v,**change)).line)

    def test_identity_census_and_freshness(self):
        v=snapshot()
        for duplicate in [Card('E','grave',2,'brave'),Card('X','hand',0,'neos')]:
            with self.assertRaises(ValueError):replace(v,cards=v.cards+(duplicate,))
        with self.assertRaises(ValueError):replace(v,free_zones=(0,2))
        with self.assertRaises(ValueError):replace(v,censuses=v.censuses+(v.censuses[0],))
        s=Shadow()
        s.observe(v)
        for bad in [v,replace(v,stamp=Stamp('b',3,2)),replace(v,stamp=stamp(2,2)),
                    replace(v,stamp=stamp(2),cards=(replace(v.cards[0],name='alias'),))]:
            with self.assertRaises(ValueError):s.observe(bad)
        s.observe(View(stamp(2),'own_main'))
        self.assertEqual(s.advise(v.stamp).status,'等待')
        self.assertIsNone(s.advise(stamp(2)).line)
        self.assertEqual(s.view.cards,())

    def test_no_commit_from_click_menu_wrong_post_state_or_cancellation(self):
        for failure in ('failed','canceled'):
            s=Shadow()
            v=snapshot(source='fusion')
            s.observe(v)
            a=Attempt(v.stamp,'fusion','B','E',('C','D'))
            for invalid in [replace(a,stamp=stamp(0)),replace(a,materials=('C','C')),
                            replace(a,target='A'),replace(a,source='poly')]:
                with self.assertRaises(ValueError):s.attempt(invalid)
            s.attempt(a)
            self.assertFalse(s.locked)
            self.assertEqual(s.view,v)
            self.assertEqual(s.advise(v.stamp).status,'等待')
            with self.assertRaises(ValueError):s.attempt(a)
            for rev,phase,destination,proof in [
                    (2,'selection','grave','visible_history'),(3,'own_main','grave','click'),
                    (4,'own_main','deck','visible_history')]:
                end=replace(result(v,rev,destination),phase=phase)
                self.assertFalse(s.observe(end,Receipt(a,end.stamp,'resolved',proof)))
                self.assertFalse(s.locked)
            self.assertFalse(s.observe(replace(v,stamp=stamp(5)),
                                       Receipt(a,stamp(5),failure,'visible_history')))
            self.assertFalse(s.settled)
            self.assertIsNone(s.pending)

    def test_distinct_destinations_and_lock_only_after_resolution(self):
        for source,dest in [('instant','deck'),('poly','banished'),('fusion','grave')]:
            s=Shadow()
            v=snapshot(source=source)
            s.observe(v)
            a=Attempt(v.stamp,source,'B','E',('C','D'))
            s.attempt(a)
            self.assertFalse(s.observe(result(v,2,dest),Receipt(a,stamp(1),'resolved','visible_history')))
            self.assertTrue(s.observe(result(v,3,dest),Receipt(a,stamp(3),'resolved','visible_history')))
            self.assertEqual(s.locked,source=='fusion')
            self.assertEqual(len(s.settled),1)
            if s.locked:self.assertEqual(s.advise(stamp(3)).status,'保留')
            s.observe(View(stamp(4,5),'own_main'))
            self.assertFalse(s.locked)

    def test_attack_spent_is_not_a_click_or_an_upright_pose(self):
        s=Shadow()
        v=snapshot(phase='battle')
        a=Attempt(v.stamp,'attack','A')
        s.observe(v)
        s.attempt(a)
        self.assertFalse(s.observe(replace(v,stamp=stamp(2)),Receipt(a,stamp(2),'resolved','attack_marker')))
        self.assertFalse(s.spent)
        done=replace(v,stamp=stamp(3),cards=(replace(v.cards[0],attack=False),)+v.cards[1:])
        self.assertTrue(s.observe(done,Receipt(a,stamp(3),'resolved','attack_marker')))
        s.observe(replace(v,stamp=stamp(4)))
        with self.assertRaises(ValueError):s.attempt(replace(a,stamp=stamp(4)))
        s.observe(replace(v,stamp=stamp(5,5)))
        self.assertFalse(s.spent)


class EvidenceTests(unittest.TestCase):
    def test_one_banished_guard_does_not_erase_the_new_grave_guard(self):
        seen=stamp(86,4)
        g1=EnemyGuard('opp:1',stamp(60,2),seen,'banished')
        g2=EnemyGuard('opp:2',stamp(83,4),seen,'grave')
        board=View(seen,'own_main',(Card('b','field',0,'brave',3300),
                   Card('a','field',1,'alias',1900)),life=4000,
                   enemy_lanes_known=True,clear_backrow=True,guards=(g1,g2))
        self.assertIn('直攻保守剩1900',advise(board).reason)
        self.assertEqual(advise(replace(board,guards=(g1,))).status,'建议暂留融合')
        with self.assertRaises(ValueError):replace(board,guards=(g2,g2))
        for bad in [replace(g2,through=stamp(85,4)),replace(g2,sent=stamp(88,4)),
                    replace(g2,sent=Stamp('other',3,65))]:
            stale=advise(replace(board,guards=(bad,)))
            self.assertIn('敌方死灵守卫者去向',stale.missing)
            self.assertEqual(stale.status,'仅列条件')

    def test_synthesized_full_hand_and_grave_neos_remain_distinct(self):
        v=snapshot()
        stock=(replace(v.cards[0],power=3200),v.cards[1],v.cards[2],
               replace(v.cards[3],name='scarab'),v.cards[4],
               Card('H','hand',1,'neos'),Card('P','hand',2,'poly'),Card('G','grave',2,'gardna'))
        stock+=tuple(Card(f'U{i}','grave',i,name)
                     for i,name in enumerate(('earth','alias','glow','dark','knight'),3))
        counts=tuple(replace(c,count=sum(u.zone==c.zone for u in stock)) for c in v.censuses)
        board=replace(v,cards=stock,censuses=counts,enemies=(Foe(600,True),))
        result=advise(board)
        self.assertEqual(result.material_ids,('H','D'))
        self.assertEqual(result.line.damage,5600)
        self.assertFalse(result.line.lost)
        blocked=advise(replace(board,clear_backrow=False))
        self.assertIsNone(blocked.line)
        self.assertEqual(blocked.material_ids,())
        self.assertIn('不保证斩杀',blocked.reason)
        self.assertIn('5600',blocked.reason)
        self.assertNotIn('明场斩杀线',blocked.reason)

    def test_163937_guard_084_and_092_do_not_require_inventory_or_guess_attack_rights(self):
        for rev,total,power in [(84,4100,3200),(92,6900,3000)]:
            cards=(Card('b','field',0,'brave',power),Card('m','field',1,'mole',900))
            if rev==92:cards+=(Card('x','field',2,None,3000),)
            v=View(stamp(rev,10),'own_main',cards,life=3200,enemy_lanes_known=True,clear_backrow=True)
            proposal=advise(v)
            self.assertEqual(proposal.status,'建议暂留融合')
            self.assertIn('攻击权',proposal.missing)
            self.assertIn(str(total),proposal.reason)
            self.assertIn('非保证',proposal.reason)
            for changes in [dict(phase='chain'),dict(phase='selection'),dict(phase='settling'),
                            dict(clear_backrow=None),dict(enemy_lanes_known=False),
                            dict(enemies=(Foe(0),)),dict(cards=(replace(cards[0],attack=False),)+cards[1:]),
                            dict(cards=(replace(cards[0],name='knight'),)+cards[1:])]:
                self.assertNotEqual(advise(replace(v,**changes)).status,proposal.status)

    def test_184136_030_zero_is_a_target_but_animation_blocks_play(self):
        v=View(stamp(30,4),'settling',(Card('b','field',1,'brave',3200),),
               life=800,enemies=(Foe(2500),Foe(0)))
        advice=advise(v)
        self.assertEqual(advice.status,'等待')
        for text in ('打0得3200','打2500得700'):self.assertIn(text,advice.reason)

    def test_184136_069_unknown_backrow_and_future_menu_never_supply_resources(self):
        v=View(stamp(69),'own_main',(Card('b','field',1,'brave',3200),
               Card('spell','hand',2,'instant'),Card('n','hand',1,'neos')),
               life=4000,enemies=(Foe(600),),clear_backrow=False)
        advice=advise(v)
        self.assertEqual(advice.status,'仅列条件')
        self.assertIn('2600，差1400',advice.reason)
        for item in ('墓地全貌','额外余量','对方后场干扰'):self.assertIn(item,advice.missing)
        self.assertIsNone(advice.line)

    def test_same_duel_log_only_strictly_before_cutoff_not_a_receipt(self):
        log=['2026-12-14 16:30:00,000 第 1 场：开始匹配',
             '2026-12-14 16:30:01,000 click 选择 at (1, 2)',
             '2026-12-14 16:30:02,000 click 确认 at (3, 4)']
        cutoff=datetime(2026,12,14,16,30,2)
        self.assertEqual(recent_click(log,1,cutoff),'选择')
        self.assertIsNone(recent_click(log,2,cutoff))

    def test_blank_image_neither_empty_zone_nor_zero_target(self):
        blank=Image.fromarray(np.zeros((971,1626,3),np.uint8))
        self.assertFalse(any(empty_lanes(blank)))
        with self.assertRaises(ValueError):empty_lanes(blank,blank)
        from unittest.mock import patch
        with patch('jaden_shadow_replay.vision.line',side_effect=['ATKO','ATKO','1500']):
            self.assertFalse(_zero_at_centre(blank,None))
