"""Opt-in Neos executor. Positive board evidence first; menu evidence stays local.

This is a bounded adapter to the offline line planner, not a second controller.
It never presses a button. Jaden owns the hand, picker and confirmation checks.
"""
from dataclasses import dataclass
import logging
import os
from time import monotonic

import numpy as np

import orb_duel as ui
import jaden_route_vision as vision
from jaden_fusion_goals import Board, plan
from jaden_knight import Knight


@dataclass(frozen=True)
class Choice:
    turn: int
    source: str
    goal: str
    target: str
    partners: tuple
    prior: bool
    reason: str


def choose(scene,turn,source,hand,partners=()):
    """Evaluate a certified inventory, OR a client-filtered compulsory menu.

    Missing material evidence never creates an instruction to open a spell.
    On an already open grid the client has certified legality, but source
    attribution still has to be made independently on the material page.
    """
    if source not in ('fusion','instant'):return None
    if scene.goal in ('brave','twin'):
        target,needed='earth','mole'
    elif scene.goal=='gates' and any(a.ready and a.card=='brave' for a in scene.allies):
        target,needed='knight','gardna'
    else:return None
    if not partners:
        return Choice(turn,source,scene.goal,target,(),False,
                      '已开合法菜单，解明示墙' if target=='earth' else
                      '已开合法菜单，骑士清守给勇猛开路；自身战伤0')
    if not scene.free or source not in hand:return None
    if tuple(m[0] for m in partners)!=('neos',needed):return None
    if source=='fusion' and any(zone!='deck' for _,zone in partners):return None
    if source=='instant' and tuple(z for _,z in partners)!=('hand','grave'):return None
    if any(zone=='hand' and key not in hand for key,zone in partners):return None
    board=Board(scene.life,scene.allies,scene.foes,hand=hand,extra=(target,),
                grave=tuple(k for k,z in partners if z=='grave'),
                deck=tuple(k for k,z in partners if z=='deck'),
                free_zone=True,special_allowed=True,clear_backrow=scene.clear_back)
    advice=plan(board)
    hold=advice.options[0]
    if hold.known_interrupt_floor>=scene.life:return None
    candidates=[c for c in advice.options if c.target==target and c.source==source
                and tuple((m.card,m.zone) for m in c.materials)==partners]
    if not candidates:return None
    selected=max(candidates,key=lambda c:c.grade)
    if target=='earth':
        if 0 not in selected.removed or len(selected.removed)<=len(hold.removed):return None
        detail='大地弹明示墙，剩余里守/连锁另核'
    else:
        if (selected.damage<=hold.damage and len(selected.removed)<=len(hold.removed)
                or not any(h.card=='knight' and h.against is not None for h in selected.hits)):
            return None
        detail='骑士先清场，战伤0，勇猛补伤；二击须另核'
    return Choice(turn,source,scene.goal,target,partners,True,
                  f'{detail}；未受干扰估算{hold.damage}→{selected.damage}，攻击权待核')


def _slot(pos):
    return 545+107*round((pos[0]*1626-545)/107),638 if pos[1]*971<698 else 757


def _own_slots(frame,reader,options,key,zone):
    for name,pos in options:
        if name!=key:continue
        x,y=_slot(pos)
        if not 545<=x<=1080 or abs(x-pos[0]*1626)>3 or abs(y-pos[1]*971)>3:continue
        if (ui.card_side(frame,x,y)=='own' and vision._same(
                frame,reader,(x+3,y-55,x+20,y-32),ui._BRAVE_LEVELS[name],confidence=.90)
                and ui._material_zone(frame,x,y)==zone):
            yield name,pos


class Routes:
    def __init__(self,*,default_enabled=False):
        self.default_enabled=default_enabled
        self.secondary=None
        if os.environ.get('JADEN_FUSION_SECONDARY','1' if default_enabled else '0')=='1':
            from jaden_secondary_routes import Controller
            self.secondary=Controller()
        self.approved=False
        self.previous_extra=None
        self.guard_pair=None
        self.begin()

    def observe_deck(self,frame):
        self.__init__(default_enabled=self.default_enabled)
        self.approved=vision.approved(frame)
        logging.info('fusion-route: deck verified=%s',self.approved)
        return self.approved

    def begin(self):
        if self.secondary:self.secondary.clear()
        self.sample=None
        self.offer=None
        self.active=None
        self.picked=False
        self.completed=0
        self.earth_slot=None
        self.veto=False
        self.knight=Knight()
        self.resent=False

    def witness_guards(self,frame,reader,turn,options):
        # The only inventory credited is two *different* 3-star, own GY
        # cards in the opponent's current response, not a submitted click.
        if not self.approved or not turn or not vision.valid(frame):return
        if not vision._same(frame,reader,(973,61,1050,103),f'回合{turn}'):return
        if not ui.line(frame,reader,(921,101,1067,127),.83).startswith('对手'):return
        slots={_slot(pos) for _,pos in _own_slots(frame,reader,options,'gardna','grave')}
        if (len(slots)==2 and vision.count(frame,reader,'grave')==12
                and vision._same(frame,reader,(1064,516,1095,538),'2',confidence=.75)):
            self.guard_pair=turn

    def _pre(self,scene,frame,reader,turn,hand,available):
        if not self.approved or not scene.free:return None
        if (scene.goal in ('twin','brave') and 'fusion' in available
                and vision.opening(frame,reader,turn,hand)):
            return choose(scene,turn,'fusion',hand,(('neos','deck'),('mole','deck')))
        # The approved extra contains exactly three Braves. All three
        # accounted for and 10/13 still in the extra. Knight was independently
        # seen among those 11 before the third Brave left. A single observed
        # grave expenditure since the two-Gardna response leaves >=1.
        if (scene.goal=='gates' and self.previous_extra==turn-2
                and self.guard_pair==turn-1 and 'instant' in available
                and hand.count('neos')==1 and len(scene.allies)==3
                and vision.count(frame,reader,'extra')==10
                and vision.count(frame,reader,'banished')==3
                and vision.count(frame,reader,'grave')==11
                and vision.guard_spent(frame,reader)):
            return choose(scene,turn,'instant',hand,(('neos','hand'),('gardna','grave')))
        return None

    def inspect(self,frame,reader,turn,first,hand,available):
        old=self.sample
        self.begin()
        scene=vision.scout(frame,reader,turn)
        if scene is None:
            if self.secondary and self.approved:
                self.secondary.observe(frame,reader,turn,first,hand)
            return first
        if scene.goal in ('mole','armor'):
            self.veto=True
            logging.info('fusion-route: armor turn=%s 黑刃装备，禁用取对象弹回估算',turn)
            return 'battle' if scene.goal=='mole' else first
        names=tuple(k for k,_ in hand)
        if scene.goal=='gates' and not scene.allies:return first
        key=(turn,scene,names)
        # First read is a tentative board, never proof of inventory. The
        # second must independently satisfy every launch requirement.
        if not old and self.approved and scene.free:
            self.sample=(key,frame,monotonic())
            return 'verify'
        if (old and key==old[0] and frame is not old[1] and .07<=monotonic()-old[2]<=6):
            self.offer=self._pre(scene,frame,reader,turn,names,available)
        if not self.offer:
            # No authorization to change the spell. A subsequent *legal*
            # client menu can still choose among the admitted cards.
            self.offer=choose(scene,turn,first,names)
        if self.offer:
            logging.info('fusion-route: %s turn=%s %s→%s %s',
                         'plan' if self.offer.prior else 'conditional',turn,
                         self.offer.source,self.offer.target,self.offer.reason)
            return self.offer.source
        return first

    def activate(self,turn,source):
        if self.secondary:self.secondary.declare(turn,source)
        self.active=self.offer if self.offer and (turn,source)==(self.offer.turn,self.offer.source) else None
        self.offer=None
        if self.active:logging.info('fusion-route: activate turn=%s source=%s',turn,source)

    def extra_order(self,frame,reader,turn,source,order,options):
        if not (self.approved or self.active or self.veto):return order
        if not vision.valid(frame) or not turn or not vision.turn_ok(frame,reader,turn):return order
        visible={name for name,pos in options if name in order and ui._level_seven_slot(frame,reader,pos)
                 and ui.card_side(frame,*_slot(pos))=='own'}
        if self.veto:
            # A compulsory sole Earth summon still has to resolve. Its
            # optional targeting effect is disabled separately.
            order=[k for k in order if k!='earth']+(['earth'] if 'earth' in order else [])
        if (self.approved and source=='fusion' and 'knight' in visible
                and ui._fusion_prompt(frame,reader,'extra')
                and vision.count(frame,reader,'extra')==11):
            self.previous_extra=turn
        route=self.active
        if not route:
            if self.secondary and self.approved and not self.veto:
                return self.secondary.offer(frame,reader,turn,source,order,options)
            return order
        if ((route.turn,route.source)!=(turn,source)
                or not ui._fusion_prompt(frame,reader,'extra') or route.target not in visible):
            logging.info('fusion-route: fallback 目标不在确证菜单，回到同术式合法候选')
            self.active=None
            return order
        self.picked=True
        logging.info('fusion-route: extra turn=%s %s→%s %s',turn,source,route.target,route.reason)
        return [route.target]+[name for name in order if name!=route.target]

    def material(self,frame,reader,turn,source,target,materials,options):
        """None => normal policy. [] => invalid phase, never blind-click."""
        route=self.active
        if not route or not self.picked:return None
        if (not vision.turn_ok(frame,reader,turn)
                or (route.turn,route.source,route.target)!=(turn,source,target)
                or tuple(materials) not in ((),('neos',))
                or len(materials)!=self.completed or not ui._fusion_prompt(frame,reader,source)):
            return []
        if route.partners:
            key,zone=route.partners[self.completed]
        else:
            key='neos' if not materials else ('mole' if target=='earth' else 'gardna')
            zone='deck' if source=='fusion' else 'grave'
        matches=list(_own_slots(frame,reader,options,key,zone))
        if not matches:
            # An opened spell is compulsory. Never follow a stale slot.
            # Invalidate the old recipe and allow the existing per-spell,
            # per-monster legal-material verifier to bind a new safe entity.
            logging.info('fusion-route: replan 材料%s:%s不再可见，仅用当前合法候选',zone,key)
            return None
        return matches

    def receipt(self,pick):
        self.resent=False
        if not self.active:return
        turn,source,name,x,y,zone,_,target=pick
        if (turn,source,target)!=(self.active.turn,self.active.source,self.active.target):
            self.active=None
            return
        if name!=target:
            self.completed+=1
            logging.info('fusion-route: material-confirm %s:%s x=%s y=%s step=%d',
                         zone,name,x,y,self.completed)

    def retry(self,frame,reader,turn,pick,elapsed):
        """One missed tap, only on the very same still-unselected portrait."""
        if not self.active or self.resent or elapsed<1.25 or not vision.valid(frame):return None
        previous,source,key,x,y,zone,art,target=pick
        if ((previous,source,target)!=(turn,self.active.source,self.active.target)
                or self.active.turn!=turn or not vision.turn_ok(frame,reader,turn)
                or ui.large_card(frame) or ui.card_side(frame,x,y)!='own'
                or ui.blue_ratio(frame,(681,876,944,926))>.20
                or not vision._same(frame,reader,(758,884,868,925),'确认',confidence=.60)
                or not ui._fusion_prompt(frame,reader,'extra' if key==target else source)
                or ui._material_zone(frame,x,y)!=zone
                or np.abs(ui._fusion_art(frame,x,y)-art).mean()>4
                or any(ui._selected_own_slot(frame,u,v)
                       for u in (545,652,759,866,973,1080) for v in (638,757))):return None
        if not vision._same(frame,reader,(x+3,y-55,x+20,y-32),
                            '7' if key==target else ui._BRAVE_LEVELS[key],confidence=.90):return None
        if not any(k==key and _slot(p)==(x,y) for k,p in ui.card_matches(frame,extra=key==target)):
            return None
        self.resent=True
        return ui.px(x,y),'复核后重选同一实体 · '+key

    def bounce(self,frame,reader,turn):
        route=self.active
        if (not route or route.target!='earth' or route.turn!=turn or self.completed!=2
                or not vision.turn_ok(frame,reader,turn)
                or not vision._same(frame,reader,(482,538,881,570),'选择卡移回手卡。','选择卡移回手卡')):
            return None
        slots=ui.legal_enemy_slots(frame)
        if route.goal=='twin':
            candidates=[slot for slot in slots if vision.twin_target(frame,reader,slot)]
        else:
            brave={(x,639) for name,pos in ui.card_matches(frame,extra=True)
                   for x,y in [_slot(pos)] if name=='brave' and y==638
                   and vision._same(frame,reader,(x+3,583,x+20,606),'7',confidence=.90)}
            candidates=[slot for slot in slots if slot in brave]
        if len(candidates)!=1:return None
        slot=candidates[0]
        art=ui._fusion_art(frame,*slot)
        if ui.blue_ratio(frame,(681,876,944,926))<=.61:
            if self.earth_slot is not None:return None
            self.earth_slot=(slot,art)
            return ui.px(*slot),'大地新宇侠 · 选择'+('双爆裂龙' if route.goal=='twin' else '勇猛新宇侠')
        selected=vision.horizontal_selected if route.goal=='twin' else ui._selected_enemy
        if (not self.earth_slot or self.earth_slot[0]!=slot
                or np.abs(art-self.earth_slot[1]).mean()>5
                or [s for s in slots if selected(frame,*s)]!=[slot]):return None
        if route.goal=='twin':
            if ui.known_battle_wall(ui.line(frame,reader,(584,232,772,268),.90))!='twin':return None
        elif not ui._fusion_name(frame,reader,'brave'):return None
        self.active=None
        logging.info('fusion-route: bounce-confirm turn=%s target=%s 等待结算',turn,route.goal)
        return ui.px(811,901),'确认大地新宇侠目标'
