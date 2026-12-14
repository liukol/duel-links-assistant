"""Offline Jaden pre-flight. Explicit, current UI observations only; no input.

Call plan() BEFORE opening a spell. A post-activation menu can reconstruct
alternatives for a replay; it is not evidence available on the earlier frame.
All damage figures are projections, not guarantees against hidden responses.
"""
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import product

from jaden_extra import LEGAL


@dataclass(frozen=True)
class Fighter:
    card: str
    atk: int
    ready: bool = True


@dataclass(frozen=True)
class Foe:
    # Use the visible DEF instead of ATK for a defense-position monster.
    power: int | None
    breakable: bool | None = None
    defense: bool = False
    bounceable: bool = False


@dataclass(frozen=True)
class Board:
    life: int | None
    allies: tuple[Fighter, ...]
    enemies: tuple[Foe, ...]
    hand: tuple[str, ...] = ()
    grave: tuple[str, ...] = ()
    deck: tuple[str, ...] = ()
    extra: tuple[str, ...] = ()  # still available, not starting stock
    hero_count: int | None = None  # verified HERO + Neo-Spacians, not GY size
    other_cards: int | None = None  # all other field cards, excluding spent spell
    clear_backrow: bool = False
    skill_magma: bool = False
    special_allowed: bool = False
    free_zone: bool = False
    # Optional, route-independent opportunities supported by replay evidence.
    next_pressure: int | None = None
    reserved_discards: int = 0
    gardna_value: int | None = None
    disruption_value: int | None = None
    # Current, independently tracked opposing graveyard guards, NOT the
    # count of card names seen in an old log or of opponent banished cards.
    known_guard_count: int = 0


@dataclass(frozen=True)
class Material:
    card: str
    zone: str
    index: int


@dataclass(frozen=True)
class Hit:
    card: str
    power: int
    against: int | None  # index on the original opposing board; None = direct
    damage: int


@dataclass(frozen=True)
class Line:
    source: str
    target: str
    materials: tuple[Material, ...]
    brave_delta: int
    field: tuple[Fighter, ...]
    hits: tuple[Hit, ...]
    removed: tuple[int, ...]
    open_lethal: bool
    next_window: bool
    hand_spent: int
    lost: tuple[str, ...]
    cost: int | None
    known_interrupt_floor: int
    keeps_poly_neos: bool

    @property
    def damage(self):
        return sum(hit.damage for hit in self.hits)

    @property
    def raw_damage(self):
        return self.damage

    @property
    def grade(self):
        # Do not spend another card for overkill. With comparable boards a
        # nonlethal gain matters, net of known protection/disruption lost.
        investment=(self.hand_spent, sum(m.zone=='field' for m in self.materials),
                    len(self.materials), self.source=='fusion')
        thrift=tuple(-v for v in investment)
        if self.open_lethal:
            return (1, -len(self.lost), self.keeps_poly_neos, thrift,
                    -len(self.hits), self.known_interrupt_floor)
        return (0, len(self.removed), self.cost is not None,
                self.known_interrupt_floor-(self.cost or 0), self.next_window,
                -len(self.lost), self.keeps_poly_neos, thrift)


@dataclass(frozen=True)
class Advice:
    best: Line
    options: tuple[Line, ...]
    unavailable: tuple[str, ...]
    explanation: str


_ZONES={'poly':('field','grave'), 'instant':('hand','field','grave'),
        'fusion':('hand','deck','field'), 'direct':('field',)}
_SPELL={'hold':'不融合','poly':'奇迹结合','instant':'奇迹接触',
        'fusion':'新宇结合','direct':'场上接触召唤'}
_TARGET={'brave':'勇猛','knight':'骑士','earth':'大地','magma':'熔岩'}
_ZONE_LABEL={'grave':'墓','field':'场','deck':'卡组','hand':'手'}
_MATERIAL={**_TARGET,'neos':'原版新宇侠','alias':'次新','mole':'鼹鼠',
           'scarab':'火焰甲虫','gardna':'死灵守卫者'}
_HERO={'neos','alias','mole','scarab','brave','earth','knight','magma'}
_WARRIOR={'alias':1900,'gardna':600,'brave':2500,'knight':2500,'earth':2500}


def _recipes(board,source,target):
    inventory={'hand':board.hand,'grave':board.grave,'deck':board.deck,
               'field':tuple(a.card for a in board.allies)}
    stock=[Material(name,z,i) for z in _ZONES[source] for i,name in enumerate(inventory[z])]
    def find(name):
        return tuple(m for m in stock if m.card==name)
    if target=='magma':
        return product(find('neos'),find('scarab'),find('mole'))
    if target=='earth':
        return product(find('neos'),find('mole'))
    if target=='knight':
        other=[m for m in stock if m.card in _WARRIOR]
    else:
        # Neos Alius (7195) is a Normal Monster in the GY and by default
        # on the field. Never infer its Gemini effect or a substitute name.
        other=[m for m in stock if m.card in ('mole','gardna','scarab')
               or (m.card=='alias' and m.zone in ('deck','hand'))]
    return product(find('neos'),other)


def _battle(field,enemies,others,life,open_board):
    """Search legal positive edges, recalculating Magma after each removal."""
    actors=tuple(i for i,u in enumerate(field) if u.ready
                 for _ in range(2 if u.card=='knight' else 1))

    def value(hits):
        damage=sum(h.damage for h in hits)
        lethal=bool(open_board and life and damage>=life)
        cleared=sum(h.against is not None for h in hits)
        return (lethal, damage if lethal else cleared, damage, -len(hits))

    @lru_cache(None)
    def search(ours,theirs):
        best=()
        for i in dict.fromkeys(ours):
            a=field[i]
            power=(3000+400*(len(field)+len(theirs)+others) if a.card=='magma' else a.atk)
            remaining=list(ours)
            remaining.remove(i)
            for j in theirs or (None,):
                foe=enemies[j] if j is not None else None
                if foe and (foe.power is None or not foe.breakable or power<=foe.power):
                    continue
                damage=0 if a.card=='knight' or (foe and foe.defense) else power-(foe.power if foe else 0)
                if not foe and not damage:continue
                tail=search(tuple(remaining),tuple(k for k in theirs if k!=j))
                attempt=(Hit(a.card,power,j,damage),)+tail
                if value(attempt)>value(best):best=attempt
        return best

    return search(actors,tuple(range(len(enemies))))


def _after_guards(hits,count):
    """Conservative damage for this fixed order, without inventing retargets.

    A negated attack leaves its intended monster on board. Later direct
    attacks require an empty field; a remaining body also buffs Magma.
    A guard can therefore be most valuable on a zero-damage Knight hit.
    """
    if not count:return sum(hit.damage for hit in hits)

    @lru_cache(None)
    def replay(i,available,blocked):
        if i==len(hits):return 0
        hit=hits[i]
        if hit.against is None and blocked:return replay(i+1,available,blocked)
        bonus=400*blocked if hit.card=='magma' and hit.damage else 0
        damage=hit.damage+bonus+replay(i+1,available,blocked)
        if available:
            damage=min(damage,replay(i+1,available-1,blocked+int(hit.against is not None)))
        return damage

    return replay(0,count,0)


def _project(board,source,target,mats):
    # 6432 banishes field/GY; 10213 returns hand/field/GY; 14137 sends to
    # the GY and locks further Special Summons. Only actual GY changes count.
    spent={m.index for m in mats if m.zone=='field'}
    delta=sum((1 if source=='fusion' else -int(m.zone=='grave'))
              for m in mats if m.card in _HERO)
    field=tuple(replace(a,atk=a.atk+100*delta) if a.card=='brave' else a
                for i,a in enumerate(board.allies) if i not in spent)
    if target=='brave':
        power=2500+100*(board.hero_count+delta)
    elif target=='knight':
        # 8866: the ATK bonus requires a Fusion Summon, not just a Special Summon.
        power=2500+(_WARRIOR[mats[1].card]//2 if source=='poly' else 0)
    elif target=='earth':
        power=2500
    elif target=='magma':
        power=3000+400*(len(field)+1+len(board.enemies)+board.other_cards)
    if target:field+=(Fighter(target,power),)
    hand_spent=int(source not in ('hold','direct'))+sum(m.zone=='hand' for m in mats)
    costs={}
    if any(m.zone=='grave' and m.card=='gardna' for m in mats):
        costs['死灵保护']=board.gardna_value
    if hand_spent and len(board.hand)-hand_spent<board.reserved_discards:
        costs['雷破代价']=board.disruption_value
    cost=None if None in costs.values() else sum(costs.values())
    # Keeping both is an option, not a promise of a second summon. Do not
    # spend a reserved discard or infer a second copy from one physical Neos.
    keeps_poly_neos=(board.hand.count('poly')>int(source=='poly')
                     and board.grave.count('neos')>sum(
                         m.zone=='grave' and m.card=='neos' for m in mats))
    # Unknown facedowns, immunity and backrow are not promises of damage.
    open_board=board.clear_backrow and all(e.power is not None and e.breakable is not None
                                            for e in board.enemies)
    def line(bounce):
        indices=tuple(i for i in range(len(board.enemies)) if i!=bounce)
        foes=tuple(board.enemies[i] for i in indices)
        hits=_battle(field,foes,board.other_cards,board.life,open_board)
        hits=tuple(replace(h,against=indices[h.against]) if h.against is not None else h
                   for h in hits)
        removed=(() if bounce is None else (bounce,))+tuple(h.against for h in hits if h.against is not None)
        floor=_after_guards(hits,board.known_guard_count)
        left=None if not board.life else board.life-floor
        uncertain_clear=board.known_guard_count and any(h.against is not None for h in hits)
        window=bool(left and left>0 and board.next_pressure and left<=board.next_pressure
                    and len(removed)==len(board.enemies) and open_board and not uncertain_clear)
        return Line(source,target,mats,delta*100,field,hits,removed,
                    bool(open_board and left is not None and left<=0),window,hand_spent,
                    tuple(costs),cost,floor,keeps_poly_neos)
    candidates=[line(None)]
    if target=='earth':
        candidates.extend(line(i) for i,e in enumerate(board.enemies) if e.bounceable)
    return max(candidates,key=lambda c:c.grade)


def plan(board):
    """Compare an existing attack line against verified single-spell routes.

    Does not issue a click, infer hidden resources, or grant the execution
    layer any new permission (notably the unverified 9-star material UI).
    """
    if type(board.known_guard_count) is not int or board.known_guard_count<0:
        raise ValueError('invalid known opposing guard count')
    if board.hero_count is not None and board.hero_count<sum(k in _HERO for k in board.grave):
        raise ValueError('named graveyard contributors exceed verified total')
    if any(a.card=='magma' for a in board.allies) and board.other_cards is None:
        raise ValueError('Magma requires a verified field count')
    hold=_project(board,'hold','',())
    options=[hold]
    skipped=[]
    for source in _ZONES:
        if source=='direct':
            if not {'neos','scarab','mole'}<={a.card for a in board.allies}:continue
        elif source not in board.hand:continue
        for target,label in _TARGET.items():
            if source=='direct' and target!='magma':continue
            desc=_SPELL[source]+'→'+label
            reason=None
            if source!='direct' and target not in LEGAL[source]:
                reason='术式不合法'
            elif not board.special_allowed:reason='特召锁或未核实'
            elif target not in board.extra:reason='剩余额外未核实'
            elif target=='magma' and not board.skill_magma:reason='技能追加未核实'
            elif target=='magma' and board.other_cards is None:reason='场卡数未核实'
            elif target=='brave' and board.hero_count is None:reason='墓地加攻总数未核实'
            if not reason:
                routes=[m for m in _recipes(board,source,target)
                        if board.free_zone or any(item.zone=='field' for item in m)]
                if not routes:reason='素材来源或可用区域未核实'
                else:options.extend(_project(board,source,target,m) for m in routes)
            if reason:skipped.append(desc+'：'+reason)
    best=max(options,key=lambda c:c.grade)
    def report(c):
        name=_SPELL[c.source]+('→'+_TARGET[c.target] if c.target else '')
        materials='、'.join(_ZONE_LABEL[m.zone]+':'+_MATERIAL[m.card] for m in c.materials)
        atk='/'.join(str(u.atk) for u in c.field if u.card=='brave')
        change=f'每只勇猛{c.brave_delta:+} 至{atk}' if atk else ''
        notes=[s for s in ('明场斩杀线' if c.open_lethal else '',
                           f'已知死灵可拦{board.known_guard_count}次，原顺序保守伤害{c.known_interrupt_floor}'
                           if board.known_guard_count else '',
                           '留墓原版与奇迹结合，后续另核' if c.keeps_poly_neos else '',
                           '进入下轮伤害区间' if c.next_window else '',
                           '失去'+'、'.join(c.lost) if c.lost else '',
                           '特召锁，最后用' if c.source=='fusion' else '',
                           '仅评估，结束阶段可能全场回手' if c.target=='magma' else '') if s]
        clear=('未拦时解' if board.known_guard_count else '解')+str(len(c.removed))
        return ' '.join(s for s in (name,materials,change,clear,
                         f'预计伤害{c.damage}',f'耗手{c.hand_spent}',','.join(notes)) if s)
    walls='/'.join('未知' if e.power is None else ('守' if e.defense else '攻')+str(e.power)
                   for e in board.enemies)
    explanation=f'敌LP{board.life or "未知"}，怪兽{walls or "空"}。优先：'+report(best)
    comparisons=dict.fromkeys(report(c) for c in options if c is not best)
    if comparisons:explanation+='。对比：'+'；'.join(comparisons)
    if skipped:explanation+='。暂不执行：'+'；'.join(skipped)
    return Advice(best,tuple(options),tuple(skipped),explanation)


def preflight(board, *, same_frame=False, report=print):
    """Return a proposed (source, target, physical materials) for UI review.

    No button coordinates or input. Never promote hindsight, 9-star summons
    or an unsupported client picker into an actionable spell. A future caller
    must still verify the actual menu and exact material slots before acting.
    """
    advice=plan(board)
    report(('当前局面：' if same_frame else '离线复盘：')+advice.explanation)
    best=advice.best
    if not same_frame or not best.target or best.target=='magma':return None
    # The current two-material selector cannot pick every legal partner.
    partners={'brave':{'gardna','mole','alias'},'earth':{'mole'},'knight':{'gardna','alias'}}
    if best.materials[1].card not in partners[best.target]:return None
    return best.source,best.target,best.materials
