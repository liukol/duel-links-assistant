"""No client. Replays label hypothetical resources separately from actual observations."""
from dataclasses import replace
import unittest

from jaden_fusion_goals import Board, Fighter, Foe, plan
from jaden_secondary_fusion_scores import EnemyEquipATK, Facts, GlowTarget, Sweep, score_secondary


CLEAR = Facts(own_st=0, enemy_st=0, battle_available=True)


def board(target, grave, **changes):
    b = Board(4000, (), (), hand=('instant',), extra=(target,), grave=grave,
              special_allowed=True, free_zone=True)
    return replace(b, **changes)


def one(b, target, facts=CLEAR, source='instant'):
    result = score_secondary(b, target, source, facts)
    if result.unavailable:
        raise AssertionError(result.unavailable)
    value, = result.options
    return value


def equip(slot, monster, bonus):
    return EnemyEquipATK(slot, monster, bonus, attached=True, continuous=True,
                         destructible=True, verified=True)


class Secondary(unittest.TestCase):
    def test_165834_086_no_hindsight_and_known_guard(self):
        # 065 GY top Scarab, 077 Neos, 086 hand Mole. 088 Magma is later.
        b = board('magma', ('neos', 'scarab'), hand=('instant', 'mole', 'instant'),
                  allies=(Fighter('brave', 3300), Fighter('alias', 1900)),
                  enemies=tuple(Foe(a, True) for a in (3300, 1900, 1900, 3300)),
                  known_guard_count=1)
        self.assertEqual(score_secondary(replace(b, extra=()), 'magma', facts=CLEAR).unavailable,
                         'remaining_extra_unverified')
        self.assertEqual(score_secondary(b, 'magma', facts=CLEAR).unavailable,
                         'skill_addition_unverified')
        # Only the explicit, hypothetical skill witness permits this replay.
        b = replace(b, skill_magma=True)
        s = one(b, 'magma')
        self.assertEqual([m.zone for m in s.materials], ['grave', 'grave', 'hand'])
        self.assertEqual((s.atk, s.field_count, s.brave_delta), (5800, 7, -200))
        self.assertEqual((s.raw_damage, s.known_interrupt_floor), (5100, 1200))
        self.assertEqual([h.power for h in s.hits], [5800, 3100])
        self.assertFalse(s.automatic)
        self.assertEqual(s.end_if_returned, 'return_all_to_hand')
        # 090 revealed a second copy in the grave; never assume it at 086.
        two = score_secondary(replace(b, grave=b.grave + ('mole',)), 'magma', facts=CLEAR)
        self.assertEqual({(s.raw_damage, s.known_interrupt_floor) for s in two.options},
                         {(5100, 1200), (5000, 1100)})

    def test_174804_002_hypothetical_magma_grand_plus_spare_set(self):
        # 002 alone does not prove the generated Mole or Magma. 005/007 are
        # post-activation menus. Construct them explicitly for a what-if only.
        b = board('magma', ('scarab', 'mole'), skill_magma=True,
                  hand=('neos', 'instant', 'cyclone', 'fusion', 'fusion'),
                  enemies=(Foe(3000, False, bounceable=True), Foe(3000, True)),
                  deck=('neos', 'mole'), extra=('magma', 'earth'))
        for sets, expected in [((), 3700), ((2,), 4100)]:
            s = one(b, 'magma', replace(CLEAR, set_indices=sets, free_set_slots=1))
            self.assertEqual(s.field_count, 3 + len(sets))
            # Explicit next board: after a successful summon, NOT an inferred click.
            next_board = replace(b, allies=s.field, extra=('earth',), grave=(),
                                 other_cards=s.st_count, hand=('fusion',), clear_backrow=True)
            line = plan(next_board).best
            self.assertEqual((line.target, line.removed[0], line.damage), ('earth', 0, expected))
            self.assertEqual(line.hits[0].power, 4200 + 400 * len(sets))

    def test_magma_direct_contact_consumes_all_three_bodies(self):
        b = board('magma', (), hand=(), free_zone=False, skill_magma=True,
                  allies=(Fighter('neos', 2500), Fighter('scarab', 500), Fighter('mole', 900)))
        s = one(b, 'magma', source='direct')
        self.assertEqual((s.field_count, s.atk, s.brave_delta), (1, 3400, 0))
        self.assertEqual(len(s.field), 1)

    def test_flare_only_counts_spells_traps_and_verified_sets(self):
        b = board('flare', ('neos', 'scarab'), hand=('instant', 'book', 'trap'),
                  allies=(Fighter('brave', 3200),), enemies=(Foe(3200, True),))
        f = replace(CLEAR, own_st=1, enemy_st=1, free_set_slots=1)
        s = one(b, 'flare', f)
        self.assertEqual((s.atk, s.st_count, s.field_count, s.field[0].atk), (3300, 2, 5, 3000))
        s = one(b, 'flare', replace(f, set_indices=(1,)))
        self.assertEqual((s.atk, s.st_count, s.field_count), (3700, 3, 6))
        for i in ((0,), (1, 1), (2, 3), (-1,), (9,), (True,)):
            self.assertFalse(score_secondary(b, 'flare', facts=replace(f, set_indices=i)).options)
        self.assertFalse(score_secondary(replace(b, reserved_discards=2), 'flare',
                                         facts=replace(f, set_indices=(2,))).options)
        self.assertFalse(score_secondary(b, 'flare', facts=replace(f, set_indices=(1,),
                                                                   free_set_slots=0)).options)

    def test_fusion_cannot_send_skill_grave_or_summon_three_materials(self):
        b = board('flare', ('scarab',), hand=('fusion',), deck=('neos',))
        self.assertFalse(score_secondary(b, 'flare', 'fusion', CLEAR).options)
        s = one(replace(b, deck=('neos', 'scarab')), 'flare', source='fusion')
        self.assertEqual((s.atk, s.brave_delta), (2500, 200))
        for target in ('storm', 'chaos', 'magma'):
            self.assertEqual(score_secondary(b, target, 'fusion', CLEAR).unavailable, 'illegal_spell')
        for target in ('storm', 'chaos', 'magma', 'glow', 'flare'):
            self.assertEqual(score_secondary(b, target, 'poly', CLEAR).unavailable, 'illegal_spell')

    def test_storm_own_loss_and_delayed_reset_include_the_new_set(self):
        b = board('storm', ('neos', 'hummingbird', 'dolphin'), hand=('instant', 'book'),
                  allies=(Fighter('brave', 3300),), enemies=(Foe(3300, True),))
        f = replace(CLEAR, own_st=2, enemy_st=1, skill_added=('storm',))
        no = one(b, 'storm', f)
        self.assertEqual((no.st_count, no.sweep_net, no.end_exposure), (3, 0, (3, 2)))
        s = one(b, 'storm', replace(f, sweep=True, set_indices=(1,), free_set_slots=1))
        self.assertEqual((s.sweep, s.sweep_net, s.st_count), (Sweep(2, 1), -1, 1))
        self.assertEqual((s.end_if_returned, s.end_exposure), ('shuffle_all_into_deck', (2, 1)))
        self.assertEqual(s.raw_damage, 0)  # 3300 is still there during combat
        p = one(b, 'storm', replace(f, sweep=True, protected_st=Sweep(0, 1)))
        self.assertEqual(p.sweep, Sweep(2, 0))

    def test_match_three_attack_and_sweep_counterfactuals_keep_the_unknown_set(self):
        # 190419 T5 (055/058): our Brave 3200, field Mole and own set;
        # their 4200 Slash with three equips, one unknown defender, 4000 LP.
        # This is conditional on the explicit material and equipment
        # witnesses below. The original play chose Earth, not these lines.
        b = board('magma', ('neos', 'scarab', 'hummingbird', 'dolphin'),
                  allies=(Fighter('brave', 3200), Fighter('mole', 900)),
                  enemies=(Foe(4200, True), Foe(None, defense=True)),
                  hand=('fusion', 'trap', 'instant'), extra=('magma', 'storm'),
                  other_cards=4, skill_magma=True)
        f = replace(CLEAR, own_st=1, enemy_st=3, skill_added=('storm',))
        m = one(b, 'magma', f)
        self.assertEqual(tuple(mat.zone for mat in m.materials), ('grave', 'grave', 'field'))
        self.assertEqual((m.field_count, m.atk, m.raw_damage), (8, 6200, 2000))
        boosted = one(b, 'magma', replace(f, set_indices=(1,), free_set_slots=1))
        self.assertEqual((boosted.atk, boosted.raw_damage), (6600, 2400))
        amps = (equip(0, 0, 600), equip(1, 0, 600), equip(2, 0, 200))
        pending = one(b, 'storm', replace(f, enemy_equip_atk=amps))
        self.assertEqual((pending.enemy_atk_drops, pending.raw_damage), ((), 0))
        sweep = replace(f, sweep=True)
        self.assertEqual(one(b, 'storm', sweep).raw_damage, 0)  # count alone proves no ATK change
        self.assertEqual(one(b, 'storm', replace(sweep, enemy_equip_atk=amps[:2])).raw_damage, 0)
        s = one(b, 'storm', replace(sweep, enemy_equip_atk=amps))
        self.assertEqual((s.sweep, s.sweep_net, s.enemy_atk_drops), (Sweep(1, 3), 2, ((0, 1400),)))
        self.assertEqual([(h.card, h.against, h.damage) for h in s.hits], [('storm', 0, 200)])
        self.assertEqual(s.end_if_returned, 'shuffle_all_into_deck')
        self.assertFalse(s.automatic)

    def test_magma_lethal_after_a_bounce_uses_the_new_card_count_and_real_defense(self):
        # Match #3 what-if, not a claim that a second Mole was visible or
        # that the face-down could be killed. Only after independently
        # resolving Mole's bounce do Slash, its equips and the Mole leave.
        base = board('magma', ('neos', 'scarab', 'mole'), skill_magma=True,
                     allies=(Fighter('brave', 3200), Fighter('mole', 900)),
                     enemies=(Foe(4200, True), Foe(None, defense=True)), other_cards=4)
        f = replace(CLEAR, own_st=1, enemy_st=3)
        routes = score_secondary(base, 'magma', facts=f).options
        m = next(r for r in routes if r.materials[-1].zone=='grave')
        self.assertEqual((m.atk, m.field_count, m.raw_damage), (6600, 9, 2400))
        post = Board(4000, (Fighter('brave', 2900), Fighter('magma', 4600)),
                     (Foe(None, defense=True),), other_cards=1, clear_backrow=True)
        self.assertFalse(plan(post).best.open_lethal)
        # An independently known 1800 DEF is a test branch, not a guessed
        # reveal. Brave clears it for zero; the direct hit uses 3 cards.
        readable = replace(post, enemies=(Foe(1800, True, defense=True),))
        line = plan(readable).best
        self.assertTrue(line.open_lethal)
        self.assertEqual([(h.card, h.power, h.damage) for h in line.hits],
                         [('brave', 2900, 0), ('magma', 4200, 4200)])
        self.assertFalse(plan(replace(readable, known_guard_count=1)).best.open_lethal)

    def test_storm_can_open_battle_damage_even_if_wipe_count_is_negative(self):
        b = board('storm', ('neos', 'hummingbird', 'dolphin'),
                  allies=(Fighter('brave', 3600),), enemies=(Foe(3500, True),), other_cards=3)
        f = replace(CLEAR, own_st=2, enemy_st=1, skill_added=('storm',),
                    enemy_equip_atk=(equip(0, 0, 1200),))
        self.assertEqual(one(b, 'storm', f).raw_damage, 0)
        s = one(b, 'storm', replace(f, sweep=True))
        self.assertEqual((s.sweep_net, s.raw_damage, s.enemy_atk_drops), (-1, 4000, ((0, 1200),)))
        self.assertEqual(s.known_interrupt_floor, 4000)  # no guards supplied in this branch
        locked = one(b, 'storm', replace(f, sweep=True, battle_available=False))
        self.assertEqual(locked.raw_damage, 0)
        guarded = one(replace(b, known_guard_count=1), 'storm', replace(f, sweep=True))
        self.assertLess(guarded.known_interrupt_floor, b.life)  # raw projection is not certainty

    def test_equip_witness_never_fills_an_unknown_or_reduces_defense(self):
        b = board('storm', ('neos', 'hummingbird', 'dolphin'), enemies=(Foe(None, None),))
        f = replace(CLEAR, enemy_st=1, skill_added=('storm',), sweep=True,
                    enemy_equip_atk=(equip(0, 0, 600),))
        for foe in (Foe(None, None), Foe(3200, True, defense=True)):
            s = one(replace(b, enemies=(foe,)), 'storm', f)
            self.assertEqual((s.enemy_atk_drops, s.raw_damage), ((), 0))

    def test_equip_witness_must_be_distinct_attached_active_and_destroyable(self):
        b = board('storm', ('neos', 'hummingbird', 'dolphin'),
                  enemies=(Foe(2000, True), Foe(2800, True)))
        e = equip(1, 0, 1000)
        f = replace(CLEAR, enemy_st=2, skill_added=('storm',), sweep=True)
        for bad in (replace(e, backrow_index=2), replace(e, backrow_index=True),
                    replace(e, monster_index=-1), replace(e, monster_index=2),
                    replace(e, bonus=0), replace(e, bonus=2001), replace(e, bonus=True),
                    replace(e, attached=False), replace(e, continuous=False),
                    replace(e, destructible=False), replace(e, verified=False)):
            r = score_secondary(b, 'storm', facts=replace(f, enemy_equip_atk=(bad,)))
            self.assertEqual(r.unavailable, 'enemy_equip_atk_unverified_or_conflicting')
        for bad in (replace(f, enemy_equip_atk=(e, replace(e, monster_index=1))),
                    replace(f, enemy_equip_atk=(e, equip(0, 0, 1001))),
                    replace(f, enemy_equip_atk=(e, equip(0, 1, 600)), protected_st=Sweep(0, 1))):
            self.assertFalse(score_secondary(b, 'storm', facts=bad).options)
        # One verified destructible equip, plus one protected or unknown
        # unrelated card. The second monster keeps its independent ATK.
        s=one(b, 'storm', replace(f, enemy_equip_atk=(e,), protected_st=Sweep(0, 1)))
        self.assertEqual((s.enemy_atk_drops, s.sweep), (((0, 1000),), Sweep(0, 1)))

    def test_chaos_toss_cannot_be_treated_as_lethal(self):
        b = board('chaos', ('neos', 'panther', 'moss'), life=2500)
        f = replace(CLEAR, skill_added=('chaos',))
        self.assertEqual(one(b, 'chaos', f).raw_damage, 3000)
        s = one(b, 'chaos', replace(f, toss=True))
        self.assertEqual([(c.heads, c.eighths) for c in s.coins], [(0, 1), (1, 3), (2, 3), (3, 1)])
        self.assertEqual(s.coins[1].result, 'return_own_monsters')
        self.assertEqual(s.end_if_returned, 'set_faceup_monsters')
        self.assertEqual((s.raw_damage, s.known_interrupt_floor), (None, 0))

    def test_glow_requires_positive_target_evidence(self):
        b = board('glow', ('neos', 'moss'), enemies=(Foe(4000, False),))
        g = GlowTarget('monster', 0, True, True, True)
        for bad in (replace(g, face_up=False), replace(g, targetable=None),
                    replace(g, destructible=False), replace(g, index=1),
                    replace(g, kind='spell'), replace(g, kind='unknown')):
            self.assertEqual(score_secondary(b, 'glow', facts=replace(CLEAR, glow=bad)).unavailable,
                             'glow_target_unverified')

    def test_glow_effect_only_restricts_glow(self):
        b = board('glow', ('neos', 'moss'), enemies=(Foe(4000, False),),
                  allies=(Fighter('brave', 3200),))
        for kind, mode, dmg in [('monster', 'cannot_attack', 3000),
                                ('trap', 'defense', 0), ('spell', 'direct_allowed', 2500)]:
            f = replace(CLEAR, enemy_st=1, glow=GlowTarget(kind, 0, True, True, True))
            s = one(b, 'glow', f)
            self.assertEqual((s.attack_mode, s.raw_damage), (mode, dmg))
            self.assertEqual(s.st_count, int(kind == 'monster'))
            self.assertFalse(s.automatic)
            self.assertEqual(one(replace(b, known_guard_count=1), 'glow', f).known_interrupt_floor, 0)

    def test_pending_phase_or_unknown_count_never_gives_damage(self):
        b = board('flare', ('neos', 'scarab'))
        self.assertEqual(one(b, 'flare', replace(CLEAR, battle_available=False)).raw_damage, 0)
        self.assertFalse(score_secondary(b, 'flare').options)
        for bad in (replace(b, other_cards=1), replace(b, special_allowed=False),
                    replace(b, free_zone=False), replace(b, extra=())):
            self.assertFalse(score_secondary(bad, 'flare', facts=CLEAR).options)

    def test_only_a_distinct_copy_of_the_spell_can_be_set(self):
        b = board('flare', ('neos', 'scarab'), hand=('instant', 'instant'))
        f = replace(CLEAR, free_set_slots=1, set_indices=(0,))
        s = one(b, 'flare', f)
        self.assertEqual((s.st_count, s.atk), (1, 2900))
        self.assertFalse(score_secondary(replace(b, hand=('instant',)), 'flare', facts=f).options)

    def test_partial_or_cross_card_effects_do_not_get_scored(self):
        b = board('storm', ('neos', 'dolphin', 'hummingbird'), extra=('storm', 'chaos'))
        f = replace(CLEAR, skill_added=('storm',), sweep=True, own_st=1)
        for bad in (replace(f, toss=True), replace(f, protected_st=Sweep(2, 0)),
                    replace(f, glow=GlowTarget('monster', 0, True, True, True)),
                    replace(f, skill_added=('chaos',))):
            self.assertFalse(score_secondary(b, 'storm', facts=bad).options)
        self.assertFalse(score_secondary(replace(b, grave=('neos', 'dolphin')),
                                         'storm', facts=f).options)

    def test_glow_bypass_does_not_remove_its_body_from_magma_count(self):
        b = board('glow', ('neos', 'moss'), allies=(Fighter('magma', 5000),),
                  enemies=(Foe(3900, True), Foe(9000, False)))
        f = replace(CLEAR, enemy_st=1, glow=GlowTarget('spell', 0, True, True, True))
        s = one(b, 'glow', f)
        self.assertEqual((s.st_count, s.field_count), (0, 4))
        self.assertEqual([(h.card, h.against, h.damage) for h in s.hits],
                         [('glow', None, 2500), ('magma', 0, 700)])


if __name__ == '__main__':
    unittest.main()
