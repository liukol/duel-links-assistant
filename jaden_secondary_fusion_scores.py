"""Offline, one-summon counterfactuals; no menu recognition, input or live advice.

Use a pre-cast Board. A skill count is not proof of any particular addition.
The caller supplies confirmed card identities (including exact non-monster
counts), not clicks. Compare scores with the hold/Brave line separately.
Effect projections assume success; re-read the board after each response.
"""
from dataclasses import dataclass, replace
from itertools import product

from jaden_fusion_goals import Board, Fighter, Hit, Material, _after_guards, _battle


# KONAMI card database 7177, 7442, 7275, 6767, 6988. The 9-stars are not
# starting stock. "instant" is Miracle Contact, not Miracle Fusion ("poly").
RECIPES = {
    'magma': ('neos', 'scarab', 'mole'),
    'storm': ('neos', 'hummingbird', 'dolphin'),
    'chaos': ('neos', 'panther', 'moss'),
    'flare': ('neos', 'scarab'),
    'glow': ('neos', 'moss'),
}
_ZONES = {'instant': ('hand', 'field', 'grave'), 'direct': ('field',),
          'fusion': ('hand', 'field', 'deck')}
_SETTABLE = {'book', 'cyclone', 'trap', 'instant', 'fusion', 'poly'}


@dataclass(frozen=True)
class GlowTarget:
    kind: str                      # verified original type, not inferred from a lane
    index: int                     # enemy monster index or enemy spell/trap index
    face_up: bool = False
    targetable: bool = False
    destructible: bool = False     # effect destruction, not battle destruction


@dataclass(frozen=True)
class Sweep:
    """Both sides of a Spell/Trap count; not just the desirable enemy loss."""
    own: int
    enemy: int


@dataclass(frozen=True)
class EnemyEquipATK:
    """One visible enemy equip's current, continuous ATK contribution.

    Indices refer to distinct physical enemy Spell/Trap cards and to the
    original enemy monsters on this Board. The caller, not the number of
    occupied slots, must establish the attachment and destruction eligibility.
    """
    backrow_index: int
    monster_index: int
    bonus: int
    attached: bool = False
    continuous: bool = False
    destructible: bool = False
    verified: bool = False


@dataclass(frozen=True)
class Facts:
    own_st: int | None = None      # existing Spell/Trap cards, including equips/fields
    enemy_st: int | None = None
    skill_added: tuple[str, ...] = ()
    set_indices: tuple[int, ...] = ()  # verified spare hand slots set AFTER effects
    free_set_slots: int = 0
    battle_available: bool = False
    sweep: bool = False
    protected_st: Sweep = Sweep(0, 0)
    glow: GlowTarget | None = None
    toss: bool = False
    enemy_equip_atk: tuple[EnemyEquipATK, ...] = ()


@dataclass(frozen=True)
class CoinBranch:
    heads: int
    eighths: int
    result: str


# Independent fair tosses. Do not turn a 1/8 board wipe into certain damage.
CHAOS_BRANCHES = (
    CoinBranch(0, 1, 'no_change'),
    CoinBranch(1, 3, 'return_own_monsters'),
    CoinBranch(2, 3, 'negate_enemy_faceup_monsters_this_turn'),
    CoinBranch(3, 1, 'destroy_enemy_monsters'),
)


@dataclass(frozen=True)
class Score:
    target: str
    source: str
    materials: tuple[Material, ...]
    set_indices: tuple[int, ...]
    field: tuple[Fighter, ...]     # post-summon, before combat or optional random toss
    brave_delta: int
    st_count: int
    field_count: int
    attack_mode: str
    sweep: Sweep
    glow: GlowTarget | None
    end_if_returned: str          # never count the delayed effect as an immediate clear
    end_exposure: tuple[int, int] | None  # own/foe, excluding self, before battle changes
    coins: tuple[CoinBranch, ...]
    hits: tuple[Hit, ...]
    known_interrupt_floor: int
    enemy_atk_drops: tuple[tuple[int, int], ...] = ()  # (original monster index, projected drop)
    automatic = False             # unsupported client picker and effect workflows

    @property
    def atk(self):
        return self.field[-1].atk

    @property
    def raw_damage(self):
        return None if self.coins else sum(h.damage for h in self.hits)

    @property
    def sweep_net(self):
        return self.sweep.enemy - self.sweep.own


@dataclass(frozen=True)
class Review:
    options: tuple[Score, ...] = ()
    unavailable: str = ''
    automatic = False
    client_status = 'pending_picker_and_effect_verification'


def _count(n):
    return type(n) is int and n >= 0


def _equip_drops(b, f):
    """Use proven modifiers only, and only inside a successful-sweep branch."""
    if not isinstance(f.enemy_equip_atk, tuple):
        return None
    seen = set()
    drops = {}
    for equip in f.enemy_equip_atk:
        if (not isinstance(equip, EnemyEquipATK)
                or not _count(equip.backrow_index) or equip.backrow_index >= f.enemy_st
                or equip.backrow_index in seen
                or not _count(equip.monster_index) or equip.monster_index >= len(b.enemies)
                or not _count(equip.bonus) or not equip.bonus
                or not all(v is True for v in (equip.attached, equip.continuous,
                                                equip.destructible, equip.verified))):
            return None
        seen.add(equip.backrow_index)
        foe = b.enemies[equip.monster_index]
        # A missing attack reading remains missing. A known DEF is not ATK.
        if foe.power is None or foe.defense:
            continue
        if not _count(foe.power):
            return None
        m = equip.monster_index
        drops[m] = drops.get(m, 0) + equip.bonus
        if drops[m] > foe.power:
            return None  # inconsistent evidence; do not invent a base ATK
    if f.sweep and len(seen) > f.enemy_st - f.protected_st.enemy:
        return None
    return drops if f.sweep else {}


def _check(b, target, source, f):
    if target not in RECIPES:
        return 'unsupported_target'
    triple = len(RECIPES[target]) == 3
    if source not in _ZONES or (source == 'fusion' and triple):
        return 'illegal_spell'
    if b.special_allowed is not True:
        return 'special_locked_or_unknown'
    if target not in b.extra:
        return 'remaining_extra_unverified'
    if triple and target not in f.skill_added and not (target == 'magma' and b.skill_magma is True):
        return 'skill_addition_unverified'
    if not _count(f.own_st) or not _count(f.enemy_st):
        return 'spell_trap_count_unverified'
    if b.other_cards is not None and (not _count(b.other_cards)
                                      or b.other_cards != f.own_st + f.enemy_st):
        return 'conflicting_field_count'
    if not _count(b.known_guard_count) or not _count(b.reserved_discards):
        return 'invalid_reserves'
    if not _count(f.free_set_slots) or len(f.set_indices) > f.free_set_slots:
        return 'no_set_slot'
    if (any(not _count(i) or i >= len(b.hand) or b.hand[i] not in _SETTABLE for i in f.set_indices)
            or len(set(f.set_indices)) != len(f.set_indices)):
        return 'invalid_set_identity'
    if source != 'direct' and not any(k == source and i not in f.set_indices
                                      for i, k in enumerate(b.hand)):
        return 'spell_missing_or_reserved'
    p = f.protected_st
    if (type(f.sweep) is not bool or (f.sweep and target != 'storm')
            or not _count(p.own) or not _count(p.enemy)
            or p.own > f.own_st or p.enemy > f.enemy_st
            or (not f.sweep and (p.own or p.enemy))):
        return 'invalid_sweep'
    if type(f.toss) is not bool or (f.toss and target != 'chaos'):
        return 'invalid_toss'
    g = f.glow
    if g is not None:
        if (target != 'glow' or g.kind not in ('monster', 'spell', 'trap')
                or not _count(g.index)
                or g.index >= (len(b.enemies) if g.kind == 'monster' else f.enemy_st)
                or g.face_up is not True or g.targetable is not True or g.destructible is not True):
            return 'glow_target_unverified'
    return ''


def _project(b, target, source, f, materials, drops):
    spent = {m.index for m in materials if m.zone == 'field'}
    # All five recipes consist solely of HERO/Neo-Spacian cards. A hand
    # material shuffled back by Contact was never a GY contributor.
    delta = 100 * (len(materials) if source == 'fusion'
                   else -sum(m.zone == 'grave' for m in materials))
    wipe = (Sweep(f.own_st - f.protected_st.own, f.enemy_st - f.protected_st.enemy)
            if f.sweep else Sweep(0, 0))
    g = f.glow
    st = (f.own_st + f.enemy_st - wipe.own - wipe.enemy + len(f.set_indices)
          - int(g is not None and g.kind != 'monster'))
    indices = tuple(i for i in range(len(b.enemies))
                    if not (g and g.kind == 'monster' and g.index == i))
    foes = tuple(replace(b.enemies[i], power=b.enemies[i].power-drops[i])
                 if i in drops else b.enemies[i] for i in indices)
    count = len(b.allies) - len(spent) + 1 + len(foes) + st
    power = {'magma': 3000 + 400 * count, 'storm': 3000, 'chaos': 3000,
             'flare': 2500 + 400 * st, 'glow': 2500}
    mode = {'monster': 'cannot_attack', 'spell': 'direct_allowed',
            'trap': 'defense'}[g.kind] if g else 'normal'
    team = []
    for i, unit in enumerate(b.allies):
        if i in spent:
            continue
        if unit.card == 'brave':
            unit = replace(unit, atk=unit.atk + delta)
        elif unit.card in ('flare', 'magma'):
            unit = replace(unit, atk=power[unit.card])
        team.append(unit)
    ready = f.battle_available is True and mode in ('normal', 'direct_allowed')
    field = tuple(team) + (Fighter(target, power[target], ready),)
    hits = ()
    if f.battle_available is True and not f.toss:
        # The shared battle search recomputes Magma per defeated monster and
        # the guard replay keeps blockers when an attack was negated.
        open_board = b.clear_backrow is True and all(
            foe.power is not None and foe.breakable is not None for foe in foes)

        def battle(units):
            line = _battle(units, foes, st, b.life, open_board)
            return tuple(replace(h, against=indices[h.against]) if h.against is not None else h
                         for h in line)

        hits = battle(field)
        if mode == 'direct_allowed' and foes:
            # A Spell lets only Glow bypass the wall. Other units still have
            # to fight it. A negated hit by Glow leaves that wall unchanged.
            remaining = field[:-1] + (replace(field[-1], ready=False),)
            direct = (Hit('glow', 2500, None, 2500),) + battle(remaining)
            hits = max((hits, direct), key=lambda line: (
                _after_guards(line, b.known_guard_count), sum(h.damage for h in line)))
    end = {'magma': 'return_all_to_hand', 'storm': 'shuffle_all_into_deck',
           'chaos': 'set_faceup_monsters'}.get(target, 'self_only')
    exposure = None
    if target in ('magma', 'storm'):
        exposure = (len(team) + f.own_st - wipe.own + len(f.set_indices),
                    len(foes) + f.enemy_st - wipe.enemy)
    return Score(target, source, materials, f.set_indices, field, delta, st, count, mode,
                 wipe, g, end, exposure, CHAOS_BRANCHES if f.toss else (), hits,
                 _after_guards(hits, b.known_guard_count), tuple(sorted(drops.items())))


def score_secondary(board: Board, target: str, source: str = 'instant',
                    facts: Facts = Facts()) -> Review:
    """Return one provisional score per physical recipe, or a missing-evidence tag.

    Omit the optional effect to score the ordinary attack instead. Never use
    a later picker to fill in pre-cast resources, or a projected wipe as proof
    that it resolved. No score here authorizes client actions.
    """
    why = _check(board, target, source, facts)
    if why:
        return Review(unavailable=why)
    drops = _equip_drops(board, facts)
    if drops is None:
        return Review(unavailable='enemy_equip_atk_unverified_or_conflicting')
    zones = {'hand': board.hand, 'grave': board.grave, 'deck': board.deck,
             'field': tuple(u.card for u in board.allies)}
    stock = tuple(Material(name, zone, i)
                  for zone in _ZONES[source] for i, name in enumerate(zones[zone]))
    slots = [tuple(m for m in stock if m.card == key) for key in RECIPES[target]]
    options = []
    for mats in product(*slots):
        if board.free_zone is not True and not any(m.zone == 'field' for m in mats):
            continue
        spent = int(source != 'direct') + sum(m.zone == 'hand' for m in mats)
        if facts.set_indices and len(board.hand) - spent - len(facts.set_indices) < board.reserved_discards:
            continue
        options.append(_project(board, target, source, facts, mats, drops))
    return Review(tuple(options), '' if options else 'materials_zone_or_cost_unverified')
