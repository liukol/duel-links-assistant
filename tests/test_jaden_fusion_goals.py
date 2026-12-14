"""Recorded visible boards and separately identified offline counterfactuals."""
from dataclasses import replace
import unittest

from jaden_fusion_goals import Board,Fighter,Foe,plan,preflight


def scenario(allies,enemies=(),life=4000,**changes):
    base=Board(life,tuple(Fighter(*p) for p in allies),tuple(Foe(p,True) for p in enemies),
               clear_backrow=True,other_cards=0,special_allowed=True,free_zone=True)
    return replace(base,**changes)


def route(advice,source,target,zones):
    return next(c for c in advice.options if c.source==source and c.target==target
                and [m.zone for m in c.materials]==zones)


class Goals(unittest.TestCase):
    def test_163937_092_before_activation_not_the_forced_stopped_screen(self):
        b=scenario([('brave',3000),('mole',900),('brave',3000)],life=3200,
                   hand=('gardna','fusion','poly','trap'))
        advice=plan(b)
        self.assertEqual(advice.best.source,'hold')
        self.assertTrue(advice.best.open_lethal)
        self.assertFalse(plan(replace(b,clear_backrow=False)).best.open_lethal)

    def test_poly_spending_contributors_loses_existing_wall_edge(self):
        b=scenario([('brave',3200)],[3100],hand=('poly',),extra=('brave',),
                   grave=('neos','mole'),hero_count=7)
        advice=plan(b)
        self.assertEqual(advice.best.source,'hold')
        self.assertEqual(advice.best.removed,(0,))
        worse=route(advice,'poly','brave',['grave','grave'])
        self.assertEqual([a.atk for a in worse.field],[3000,3000])
        self.assertEqual(worse.removed,())
        for term in ('不融合','奇迹结合','-200','3100','3000'):
            self.assertIn(term,advice.explanation)
        report=[]
        self.assertIsNone(preflight(b,same_frame=True,report=report.append))
        self.assertIn('优先：不融合',report[0])

    def test_172350_replay_deltas_count_only_named_hero_and_spacians(self):
        # 031/036/038/041: 3300 -> 3100; 048/050: two 3100 -> 3200.
        # The counts below are reconstructed for the new body's ATK only.
        b=scenario([('brave',3300)],[2800],life=3200,hand=('instant','neos','fusion'),
                   grave=('neos','mole'),extra=('brave',),hero_count=8,clear_backrow=False)
        a=plan(b)
        washed=route(a,'instant','brave',['grave','grave'])
        spared=route(a,'instant','brave',['hand','grave'])
        self.assertEqual([u.atk for u in washed.field],[3100,3100])
        self.assertEqual([u.atk for u in spared.field],[3200,3200])
        self.assertEqual(spared.hand_spent,washed.hand_spent+1)
        self.assertFalse(washed.open_lethal)
        second=replace(b,hand=('fusion',),allies=washed.field,hero_count=6,grave=(),
                       deck=('neos','gardna'))
        fed=route(plan(second),'fusion','brave',['deck','deck'])
        self.assertEqual([u.atk for u in fed.field],[3200,3200,3200])
        self.assertEqual(fed.brave_delta,100)

    def test_165834_counterfactual_magma_recalculates_after_each_hit(self):
        # 086 is the pre-spell board. Reserve/skill facts from 088..094 are
        # replay-only assumptions, not information the runner had on 086.
        b=scenario([('brave',3300),('alias',1900)],[3300,1900,1900,3300],
                   hand=('instant','mole','instant'),extra=('brave','magma'),
                   grave=('neos','scarab','mole'),hero_count=8,skill_magma=True)
        advice=plan(b)
        observed=route(advice,'instant','brave',['grave','hand'])
        self.assertEqual(observed.damage,2600)
        for zone,damage,old in [('grave',5000,3000),('hand',5100,3100)]:
            candidate=route(advice,'instant','magma',['grave','grave',zone])
            self.assertEqual(candidate.damage,damage)
            self.assertEqual([h.power for h in candidate.hits],[5800,old])
            self.assertEqual(candidate.hits[0].card,'magma')
            self.assertEqual(candidate.hits[0].damage,3900)
        self.assertEqual(advice.best.target,'magma')
        self.assertIn('仅评估',advice.explanation)
        self.assertIsNone(preflight(b,same_frame=True,report=lambda _:None))
        uncertain=plan(replace(b,clear_backrow=False))
        self.assertFalse(any(c.open_lethal for c in uncertain.options))

    def test_magma_using_field_mole_costs_a_body_and_400(self):
        b=scenario([('brave',3300),('mole',900)],[1900,1900],
                   hand=('instant',),extra=('magma',),skill_magma=True,
                   grave=('neos','scarab'))
        candidate=route(plan(b),'instant','magma',['grave','grave','field'])
        self.assertEqual([a.atk for a in candidate.field],[3100,4600])
        self.assertEqual(candidate.damage,3900)
        self.assertFalse(candidate.open_lethal)
        self.assertNotIn('mole',[h.card for h in candidate.hits])

    def test_165834_reconstructed_guard_stops_the_big_hit(self):
        # The guard trace is public; the 9-star stock here is a hypothetical
        # replay input, NOT an inference at 086 from the later 088/090 menus.
        b=scenario([('brave',3300),('alias',1900)],[3300,1900,1900,3300],
                   hand=('instant','mole','instant'),extra=('brave','magma'),
                   grave=('neos','scarab','mole'),hero_count=8,skill_magma=True,
                   known_guard_count=1)
        advice=plan(b)
        for target,zones,raw,floor in [
            ('magma',['grave','grave','grave'],5000,1100),
            ('magma',['grave','grave','hand'],5100,1200),
            ('brave',['grave','hand'],2600,1300)]:
            candidate=route(advice,'instant',target,zones)
            self.assertEqual((candidate.raw_damage,candidate.known_interrupt_floor),(raw,floor))
            self.assertFalse(candidate.open_lethal)
        self.assertEqual(advice.best.target,'brave')
        self.assertIn('原顺序保守伤害1100',advice.explanation)
        self.assertFalse(any(c.open_lethal for c in advice.options))
        with self.assertRaises(ValueError):plan(replace(b,known_guard_count=-1))

    def test_blocked_clear_prevents_both_planned_direct_attacks(self):
        # Simply subtracting the largest damage hit would overstate this line.
        b=scenario([('knight',3450),('brave',3000),('alias',1900)],[3400],known_guard_count=1)
        result=plan(b).best
        self.assertEqual([h.damage for h in result.hits],[0,3000,1900])
        self.assertEqual(result.known_interrupt_floor,0)
        self.assertFalse(result.open_lethal)
        self.assertFalse(plan(replace(b,next_pressure=4000)).best.next_window)

    def test_184136_reconstructed_same_name_hand_neos_keeps_gy_follow_up(self):
        b=scenario([('brave',3200)],[600],hand=('neos','instant','poly'),
                   grave=('neos','scarab','gardna'),extra=('brave','knight'),
                   clear_backrow=False,other_cards=1,hero_count=7)
        a=plan(b)
        self.assertEqual((a.best.source,a.best.target),('instant','brave'))
        self.assertEqual([(m.zone,m.card) for m in a.best.materials],[('hand','neos'),('grave','scarab')])
        self.assertFalse(a.best.lost)
        self.assertTrue(a.best.keeps_poly_neos)
        self.assertEqual(a.best.raw_damage,5600)
        alternate=route(a,'instant','brave',['grave','grave'])
        self.assertEqual(alternate.raw_damage,5400)
        self.assertFalse(alternate.keeps_poly_neos)
        self.assertFalse(any(c.open_lethal for c in a.options))
        self.assertTrue(plan(replace(b,clear_backrow=True)).best.keeps_poly_neos)
        self.assertFalse(plan(replace(b,hand=('instant','neos'))).best.keeps_poly_neos)

    def test_illegal_spells_unverified_extra_or_any_missing_resource_are_notes_only(self):
        b=scenario([('brave',3300)],[3500],hand=('instant',),extra=('magma',),
                   skill_magma=True,grave=('neos','scarab','mole'))
        for changes in [dict(hand=('poly','fusion')),dict(grave=('neos','mole','flare')),
                        dict(grave=('alias','scarab','mole')),dict(skill_magma=False),
                        dict(extra=()),dict(other_cards=None),dict(special_allowed=False),
                        dict(grave=('neos','scarab'),deck=('mole',)),dict(free_zone=False)]:
            with self.subTest(changes=changes):
                advice=plan(replace(b,**changes))
                self.assertEqual(advice.best.source,'hold')
                self.assertFalse(any(c.target=='magma' for c in advice.options))
                self.assertTrue(any('熔岩' in note for note in advice.unavailable))

    def test_direct_contact_requires_three_actual_field_bodies(self):
        b=scenario([('neos',2500),('scarab',500),('mole',900)],[3100],
                   extra=('magma',),skill_magma=True,free_zone=False)
        direct=route(plan(b),'direct','magma',['field']*3)
        self.assertEqual(direct.field,(Fighter('magma',3800),))
        self.assertEqual(direct.hand_spent,0)

    def test_knight_no_damage_and_does_not_replace_an_existing_finish(self):
        b=scenario([('brave',3300)],life=3300,hand=('poly',),extra=('knight',),
                   grave=('neos','alias'))
        advice=plan(b)
        self.assertEqual(advice.best.source,'hold')
        k=route(advice,'poly','knight',['grave','grave'])
        self.assertEqual([a.atk for a in k.field],[3100,3450])
        self.assertEqual(k.damage,3100)
        self.assertFalse(k.open_lethal)
        two=plan(replace(b,enemies=(Foe(3400,True),Foe(3350,True))))
        self.assertEqual(len(two.best.removed),2)
        self.assertEqual([h.damage for h in two.best.hits],[0,0,3100])

    def test_two_nonlethals_with_same_clear_gain_1200_and_enter_pressure_window(self):
        b=scenario([('brave',3300)],[1400],hand=('poly',),extra=('knight',),
                   grave=('neos','alias'),next_pressure=1000)
        advice=plan(b)
        self.assertEqual(advice.best.target,'knight')
        hold=advice.options[0]
        self.assertEqual(advice.best.removed,hold.removed)
        self.assertEqual(advice.best.damage-hold.damage,1200)
        self.assertFalse(advice.best.open_lethal)
        self.assertTrue(advice.best.next_window)
        self.assertFalse(hold.next_window)
        self.assertEqual(plan(replace(b,reserved_discards=1)).best.source,'hold')

    def test_gardna_protection_is_not_an_extra_100_attack(self):
        b=scenario([('brave',3300)],[200],hand=('poly',),extra=('knight',),
                   grave=('neos','gardna'),gardna_value=1900)
        advice=plan(b)
        self.assertEqual(advice.best.source,'hold')
        k=route(advice,'poly','knight',['grave','grave'])
        self.assertEqual(k.damage-advice.best.damage,100)
        self.assertEqual(k.brave_delta,-100)
        self.assertIn('死灵保护',k.lost)
        self.assertEqual(plan(replace(b,gardna_value=0)).best.target,'knight')

    def test_hidden_monster_defense_immunity_and_spent_attackers(self):
        b=scenario([('brave',3300),('alias',1900,False)],life=1200)
        for blocker in (Foe(None),Foe(1000),Foe(3000,False),Foe(400,True,defense=True)):
            a=plan(replace(b,enemies=(blocker,))).best
            self.assertFalse(a.open_lethal)
            self.assertEqual(a.damage,0)
        immune=replace(b,enemies=(Foe(3000,False,bounceable=True),),hand=('instant','neos','mole'),
                       extra=('earth',))
        self.assertEqual(plan(immune).best.target,'earth')
        self.assertEqual(plan(immune).best.removed,(0,))

    def test_alius_in_grave_cannot_substitute_for_effect_or_original_neos(self):
        b=scenario([],hand=('poly',),grave=('neos','alias'),hero_count=2,extra=('brave',))
        self.assertEqual(plan(b).best.source,'hold')
        self.assertEqual(plan(replace(b,grave=('alias','mole'))).best.source,'hold')
        with self.assertRaises(ValueError):plan(replace(b,hero_count=1))

    def test_preflight_reports_hindsight_but_only_proposes_current_supported_choices(self):
        history=[]
        b=scenario([('brave',3300)],[1400],hand=('poly',),extra=('knight',),grave=('neos','alias'))
        self.assertIsNone(preflight(b,report=history.append))
        proposal=preflight(b,same_frame=True,report=history.append)
        self.assertEqual(proposal[:2],('poly','knight'))
        self.assertEqual([(m.zone,m.index) for m in proposal[2]],[('grave',0),('grave',1)])
        self.assertIn('离线复盘',history[0])
        self.assertIn('优先：奇迹结合→骑士',history[1])
        scarab=scenario([],hand=('instant',),extra=('brave',),grave=('neos','scarab'),hero_count=2)
        self.assertEqual(plan(scarab).best.target,'brave')
        self.assertIsNone(preflight(scarab,same_frame=True,report=history.append))
