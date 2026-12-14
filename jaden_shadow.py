"""Observation-only adapter for jaden_fusion_goals. No client or input APIs.

One immutable view per decision. An incomplete hand fan, a graveyard top or
an action request provides individual sightings, never an inventory census.
"""
from dataclasses import dataclass

from jaden_extra import LEGAL
from jaden_fusion_goals import Board, Fighter, Foe, Line, plan


@dataclass(frozen=True)
class Stamp:
    duel: str
    turn: int
    revision: int


@dataclass(frozen=True)
class Card:
    uid: str                 # physical instance, not the card name
    zone: str
    slot: int                # physical lane or original grid/fan position
    name: str | None
    power: int | None = None
    attack: bool | None = None  # None: upright is not proof of attack rights


@dataclass(frozen=True)
class Census:
    zone: str
    count: int
    witness: str             # full_grid or all_lanes; not top, OCR or click


@dataclass(frozen=True)
class EnemyGuard:
    """Independent public trace of one physical opposing Necro Gardna.

    'through' attests continuous review up to the decision, not simply the
    time of its arrival in the graveyard. A grave count cannot mint a trace.
    """
    uid: str
    sent: Stamp
    through: Stamp
    zone: str                # grave / banished

    def current(self,stamp):
        return (self.through==stamp and self.sent.duel==stamp.duel
                and 0<self.sent.turn<=stamp.turn and 0<=self.sent.revision<=stamp.revision
                and self.zone in ('grave','banished'))


@dataclass(frozen=True)
class View:
    stamp: Stamp
    phase: str               # own_main / battle / selection / chain / unknown
    cards: tuple[Card,...] = ()
    censuses: tuple[Census,...] = ()
    life: int | None = None
    enemies: tuple[Foe,...] = ()
    enemy_lanes_known: bool = False
    clear_backrow: bool | None = None
    other_cards: int | None = None
    free_zones: tuple[int,...] | None = None
    special_allowed: bool | None = None
    skill_magma: bool = False
    discard_reserve: int | None = None
    guards: tuple[EnemyGuard,...] = ()

    def __post_init__(self):
        if (not self.stamp.duel or self.stamp.turn<0 or self.stamp.revision<0
                or any(c.zone not in _ZONES or (c.power is not None and c.power<0)
                       for c in self.cards)):
            raise ValueError('invalid observation')
        if (len({c.uid for c in self.cards})!=len(self.cards)
                or len({(c.zone,c.slot) for c in self.cards})!=len(self.cards)
                or any(not c.uid or c.slot<0 for c in self.cards)):
            raise ValueError('non-unique card instance or physical slot')
        if len({c.zone for c in self.censuses})!=len(self.censuses):
            raise ValueError('conflicting inventory witnesses')
        if (len({g.uid for g in self.guards})!=len(self.guards)
                or any(not g.uid or g.uid in {c.uid for c in self.cards} for g in self.guards)):
            raise ValueError('duplicate or conflicting opponent guard identity')
        if self.free_zones is not None and (
                len(set(self.free_zones))!=len(self.free_zones)
                or any(i<0 for i in self.free_zones)
                or any(c.slot in self.free_zones for c in self.in_zone('field'))):
            raise ValueError('occupied or duplicated free zone')

    def in_zone(self,zone):
        return tuple(sorted((c for c in self.cards if c.zone==zone),key=lambda c:c.slot))

    def covered(self,zone):
        witness='all_lanes' if zone=='field' else 'full_grid'
        group=self.in_zone(zone)
        return (Census(zone,len(group),witness) in self.censuses
                and all(c.name and c.name!='unknown' for c in group))


@dataclass(frozen=True)
class Advice:
    status: str
    reason: str
    missing: tuple[str,...] = ()
    line: Line | None = None
    material_ids: tuple[str,...] = ()
    automatic=False

    def __str__(self):
        missing='、'.join(self.missing) or '无'
        return f'{self.status}：{self.reason}。未核实：{missing}。仅旁观，不自动出牌。'


@dataclass(frozen=True)
class Attempt:
    stamp: Stamp
    source: str
    actor: str                 # spell UID or attacking monster UID
    target: str = ''           # extra-deck UID
    materials: tuple[str,...] = ()


@dataclass(frozen=True)
class Receipt:
    attempt: Attempt
    stamp: Stamp
    result: str                # resolved / canceled / failed
    witness: str               # visible_history or attack_marker, never click


_ZONES={'hand':'手牌全貌','field':'我方场区','grave':'墓地全貌','banished':'除外区',
        'extra':'额外余量','deck':'主卡组余量'}
_BOOST={'neos','alias','brave','knight','earth','aqua','glow','dark','flare','magma',
        'rainbow','god','storm','chaos','scarab','mole'}
_KNOWN=_BOOST|{'fusion','instant','poly','gardna','book','trap','cyclone'}
_ALLOWED={'fusion':('hand','field','deck'),'instant':('hand','field','grave'),
          'poly':('field','grave')}


class Shadow:
    def __init__(self):
        self.view=None
        self.pending=None
        self.spent=set()
        self.locked=False
        self.settled=[]
        self._identity={}

    def attempt(self,action):
        """Record a request, without removing a card or applying its effect."""
        if not self.view or action.stamp!=self.view.stamp or self.pending:
            raise ValueError('stale or overlapping attempt')
        stock={c.uid:c for c in self.view.cards}
        actor=stock.get(action.actor)
        if action.source=='attack':
            valid=(actor and actor.zone=='field' and actor.attack is True
                   and actor.uid not in self.spent and self.view.phase=='battle'
                   and not action.materials and not action.target)
        else:
            target=stock.get(action.target)
            valid=(self.view.phase=='own_main' and not self.locked
                   and self.view.special_allowed is not False and action.source in _ALLOWED and actor
                   and actor.zone=='hand' and actor.name==action.source and target and target.zone=='extra'
                   and target.name in LEGAL[action.source]
                   and len(action.materials)>=2
                   and len(set((action.actor,action.target)+action.materials))==2+len(action.materials)
                   and all(uid in stock and stock[uid].name in _BOOST|{'gardna'}
                           and stock[uid].zone in _ALLOWED[action.source]
                           for uid in action.materials))
        if not valid:raise ValueError('attempt missing current physical identities')
        self.pending=action

    def observe(self,view,receipt=None):
        """Replace stale sightings. Never project a result from menu clicks."""
        if any(c.name and c.uid in self._identity and self._identity[c.uid]!=c.name
               for c in view.cards):
            raise ValueError('physical ID changed card names')
        if self.view:
            prev=self.view.stamp
            if (view.stamp.duel!=prev.duel or view.stamp.turn<prev.turn
                    or view.stamp.revision<=prev.revision):
                raise ValueError('out-of-order frame or another duel')
            if view.stamp.turn!=prev.turn:
                self.pending=None
                self.spent.clear()
                self.locked=False
        self.view=view
        self._identity.update((c.uid,c.name) for c in view.cards if c.name)
        if not self.pending or not receipt:return False
        a=self.pending
        if (receipt.stamp!=view.stamp or receipt.attempt!=a
                or view.phase not in ('own_main','battle')):return False
        if receipt.result in ('canceled','failed') and receipt.witness=='visible_history':
            self.pending=None
            return False
        if receipt.result!='resolved':return False
        now={c.uid:c for c in view.cards}
        if a.source=='attack':
            if (receipt.witness!='attack_marker' or a.actor not in now
                    or now[a.actor].zone!='field' or now[a.actor].attack is not False):return False
            self.spent.add(a.actor)
        else:
            if receipt.witness!='visible_history':return False
            destination={'fusion':'grave','instant':'deck','poly':'banished'}[a.source]
            required={a.actor:'grave',a.target:'field',**dict.fromkeys(a.materials,destination)}
            if any(uid not in now or not now[uid].name or now[uid].zone!=zone
                   for uid,zone in required.items()):return False
            if a.source=='fusion':self.locked=True
        self.settled.append(receipt)
        self.pending=None
        return True

    def advise(self,stamp,*,verified_set_slots=()):
        v=self.view
        if not v or stamp!=v.stamp:return Advice('等待','证据已过期或非本局',('当前帧',))
        if v.phase not in ('own_main','settling') or not stamp.turn:
            phase={'chain':'连锁','selection':'选择卡片','battle':'战斗','unknown':'未知或被遮挡'}
            return Advice('等待','不是无遮挡的我方行动步骤：'+phase.get(v.phase,v.phase),('稳定场面与资源',))
        if self.pending:return Advice('等待','动作尚无结算证据',('结算与当前资源',))
        field=v.in_zone('field')
        hand=tuple(c.name for c in v.in_zone('hand'))
        required=['field','hand','grave','extra','banished']
        if 'fusion' in hand:required.append('deck')
        missing=[_ZONES[z] for z in required if not v.covered(z)]
        if not v.life or v.life<0:missing.append('对方LP')
        if not v.enemy_lanes_known or any(e.power is None or e.breakable is None for e in v.enemies):
            missing.append('敌方怪兽格或抗性')
        if v.clear_backrow is not True:missing.append('对方后场干扰')
        if any(c.uid not in self.spent and c.attack is None for c in field):missing.append('攻击权')
        if any(c.power is None for c in field):missing.append('我方攻击力')
        if any(c.name not in _KNOWN for c in v.cards if c.zone in required):missing.append('卡名或类别')
        if v.special_allowed is None and not self.locked:missing.append('特召限制')
        if v.free_zones is None:missing.append('可用格')
        if v.discard_reserve is None:missing.append('需保留的弃牌数')
        if v.other_cards is None:missing.append('场上总数')
        stale=any(not g.current(stamp) for g in v.guards)
        if stale:missing.append('敌方死灵守卫者去向')
        stops=sum(g.current(stamp) and g.zone=='grave' for g in v.guards)
        # This is a reason to check attacks before committing resources,
        # not proof of a win. Never count a Knight, unknown or used attacker.
        candidates=[c for c in field if c.uid not in self.spent and c.attack is not False
                    and c.name in ('brave','mole','neos','gardna','alias','earth') and c.power]
        power=sum(c.power for c in candidates)
        floor=sum(sorted((c.power for c in candidates),reverse=True)[stops:])
        total=sum(c.power or 0 for c in field if c.attack is not False and c.uid not in self.spent)
        targets=sorted(e.power for e in v.enemies if e.power is not None and not e.defense)
        preview=''
        if candidates and targets:
            top=max(c.power for c in candidates)
            preview='若攻权与战伤有效，单击面板'+'、'.join(
                f'{top}打{n}得{max(0,top-n)}' for n in dict.fromkeys(targets))
            if len(candidates)==1 and v.life:
                preview+=f'，差{max(0,v.life-max(0,top-targets[0]))}'
        elif power and not v.enemies and v.life:
            preview=f'若可直攻，可辨面板{power}，差{max(0,v.life-power)}'
        if v.phase=='settling':
            return Advice('等待','尚有结算动画，须重新核对；'+preview,tuple(missing))
        risk=(v.clear_backrow is False and bool(verified_set_slots)
              and set(verified_set_slots)<={0,1,2})
        if (stamp.turn>1 and v.life and v.life>0 and v.enemy_lanes_known and not v.enemies
                and (v.clear_backrow is True or risk) and not stale and floor>=v.life):
            check=any(c.attack is None for c in candidates)
            note='，先转战斗核攻击权' if check else '，按现有攻击线复核'
            if stops:note=f'，已知死灵拦截后剩{floor}'+note
            lanes=(f'怪兽格空、{len(verified_set_slots)}张未知盖魔陷，可尝试但有干扰风险'
                   if risk else '五怪三后为空')
            return Advice('建议暂留融合',f'{lanes}，面板总计{total}，已辨卡合计{power}对LP{v.life}{note}，非保证斩杀',
                          tuple(missing))
        if self.locked or v.special_allowed is False:
            return Advice('保留','当前特召限制已核实',tuple(missing))
        if stamp.turn==1:return Advice('仅列条件','先攻不能按当回合战伤评估',tuple(missing))
        if missing and missing!=['对方后场干扰']:
            conditions=[preview,'不启动术式，不倒推后续菜单']
            if stops:
                conditions.append(f'已知死灵可拦{stops}次'+(
                    f'，直攻保守剩{floor}' if v.enemy_lanes_known and not v.enemies else ''))
            if 'instant' in hand:
                conditions.append('接触勇猛需原版、合法低星效果怪与剩余勇猛；骑士战伤为零')
            return Advice('仅列条件','；'.join(filter(None,conditions)),tuple(missing))
        names=lambda zone:tuple(c.name for c in v.in_zone(zone))
        b=Board(v.life,tuple(Fighter(c.name,c.power,c.attack and c.uid not in self.spent) for c in field),
                v.enemies,hand,names('grave'),names('deck'),names('extra'),
                hero_count=sum(card in _BOOST for card in names('grave')),other_cards=v.other_cards,
                clear_backrow=v.clear_backrow is True,skill_magma=v.skill_magma,special_allowed=True,
                free_zone=bool(v.free_zones),reserved_discards=v.discard_reserve,
                known_guard_count=stops)
        proposal=plan(b)
        if missing:
            # Never attach an actionable candidate to an unknown-backrow line.
            return Advice('仅作条件比较','假设后场未干扰，不保证斩杀。'+proposal.explanation,tuple(missing))
        best=proposal.best
        ids=tuple(v.in_zone(m.zone)[m.index].uid for m in best.materials)
        return Advice('离线建议',proposal.explanation,line=best,material_ids=ids)
