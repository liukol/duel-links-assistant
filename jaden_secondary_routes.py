"""Verified secondary picker transaction; the only output is a Jaden command.

Opt in explicitly. This module never starts a duel, fires an optional monster
effect, supplies guessed grid positions or credits a submitted click as play.
"""
from dataclasses import dataclass
import logging
from time import monotonic

import numpy as np

import jaden_route_vision as v
import jaden_secondary_goal as goal
from jaden_extra import LEGAL
from jaden_shadow_replay import board_exposed, picker_layout
from jaden_secondary_fusion_scores import RECIPES
import orb_duel as ui


@dataclass
class Pick:
    slot: object
    art: object
    sent: float
    retried: bool=False


class Controller:
    def __init__(self,picker=None):
        if picker is None:
            try:
                import jaden_secondary_picker as picker
            except ModuleNotFoundError as exc:
                if exc.name!='jaden_secondary_picker':raise
                logging.warning('fusion-secondary: no picker; use original menu policy')
        self.picker=picker
        self.clear()

    def clear(self):
        self.scene=None
        self.armed=False
        self.start=0
        self.intent=None
        self.rescue=()
        self.pending=None
        self.previous=None
        self.done=[]
        self.at=0
        self.cancel_pending=False
        self.stopped=None
        self.grid_since=None

    @property
    def busy(self):
        return self.intent is not None

    def observe(self,frame,reader,turn,source,hand):
        if (self.picker and source in ('instant','fusion')
                and any(self.picker.capable(source,key) for key in RECIPES)):
            self.scene=goal.observe(frame,reader,turn,source,tuple(key for key,_ in hand))
            self.start=monotonic()

    def declare(self,turn,source):
        self.armed=bool(self.scene and self.scene.turn==turn and self.scene.source==source
                        and monotonic()-self.start<=10)

    def can_open(self,bot):
        return (self.armed and self.scene and bot.turn==bot.observed_turn==self.scene.turn
                and self.scene.source==bot.fusion_source and not bot.fusion_type
                and bot.contact==(bot.fusion_source=='instant') and bot.state=='scan'
                and not (bot.waiting or bot.effect or bot.chain_choice or bot.fusion_pick
                         or bot.materials or bot.discard)
                and (bot.fusion_source!='fusion' or bot.fusion_turn==bot.turn))

    def guard_grid(self,bot,frame,reader,*,extra=False):
        """Bound an exposed extra grid, not the preceding animation/response.

        Once observed, a disappearing header or a conflicting action cannot
        pass this grid to ordinary confirmation. Only an authenticated retry
        or a recorded pick transfers control to a material transaction.
        """
        if self.stopped:raise RuntimeError(self.stopped)
        if not self.armed or self.busy:return False
        visible=v.valid(frame) and ui._fusion_prompt(frame,reader,'extra')
        if self.grid_since is None:
            if not (visible or extra):return False
            self.grid_since=monotonic()
        if monotonic()-self.grid_since>=5:
            self.stopped='请接手当前融合选择：额外菜单未核实（unbound_extra_grid），已停止自动点击'
            logging.warning('fusion-secondary: manual-before-selection turn=%s',self.scene.turn)
            raise RuntimeError(self.stopped)
        return not (visible and self.can_open(bot) and v.turn_ok(frame,reader,self.scene.turn)
                    and not ui.large_card(frame)
                    and picker_layout(frame))

    def bound(self):
        self.armed=False
        self.grid_since=None

    def legal(self,slot,extra):
        if (slot.turn!=self.scene.turn or not slot.proof or slot.y not in (638,757)
                or slot.x not in (545,652,759,866,973,1080)):return False
        s=self.scene.source
        if extra:
            return (slot.zone=='extra' and slot.key in RECIPES and slot.key in LEGAL[s]
                    and self.picker.capable(s,slot.key))
        return (slot.zone in (('hand','grave','field') if s=='instant' else ('hand','deck','field'))
                and slot.key in RECIPES[self.intent.target] and slot.key not in self.done)

    def offer(self,frame,reader,turn,source,order,options):
        if (not self.armed or self.busy or self.scene.turn!=turn or self.scene.source!=source
                or monotonic()-self.start>28 or ui.large_card(frame)
                or not ui._fusion_prompt(frame,reader,'extra')
                or not goal.same_enemy(frame,reader,self.scene)):return order
        slots=[s for s in self.picker.options(frame,reader,source) if self.legal(s,True)]
        if not slots:return order
        safe=[]
        for key in order:
            for name,pos in options:
                if (key!=name or not ui._level_seven_slot(frame,reader,pos)
                        or ui.card_side(frame,round(pos[0]*1626),round(pos[1]*971))!='own'):continue
                safe.append((name,pos,ui._fusion_art(frame,round(pos[0]*1626),round(pos[1]*971))))
        base=tuple(k for k,_,_ in safe)
        if base and base[0]=='earth' and not self.scene.red_eyes:return order
        route=goal.choose(self.scene,[s.key for s in slots],base)
        if not route:return order
        matches=[s for s in slots if s.key==route.target]
        if len(matches)!=1:return order
        self.rescue=safe
        self.intent=route
        self.pending=self._pick(matches[0],frame)
        if self.scene.red_eyes:
            logging.info('fusion-secondary: offer turn=%s %s→%s 已核敌方装备，估算ATK下界%s>%s；'
                         '仅作战破候选，不算斩杀或主动效果，素材、实际打点及攻击权另验',
                         turn,source,route.target,route.attack,self.scene.red_eyes.wall_attack)
        else:
            logging.info('fusion-secondary: offer turn=%s %s→%s 本体ATK估算%s 未受干扰伤害上界比较%s→%s '
                         '仅条件路线，未计主动效果；素材页、实际打点与攻击权另验%s',
                         turn,source,route.target,route.attack,route.normal,route.damage,
                         '，有干扰风险' if route.guard_risk else '')
        return [route.target]+order

    def _pick(self,slot,frame):
        self.at=monotonic()
        return Pick(slot,ui._fusion_art(frame,slot.x,slot.y),self.at)

    def open(self,bot):
        if not self.can_open(bot):return None
        self.bound()
        slot=self.pending.slot
        bot.fusion_type=slot.key
        bot.brave_proof=None
        bot.twin_bounce=False
        bot.materials=[]
        bot.waiting=True
        bot.action_time=self.at
        logging.info('fusion-secondary: select-extra turn=%s source=%s target=%s slot=%s,%s',
                     bot.turn,bot.fusion_source,slot.key,slot.x,slot.y)
        return ui.px(slot.x,slot.y),'选择融合怪兽 · '+slot.key

    def _selected(self,frame,reader,pick):
        slot=pick.slot
        return (np.abs(pick.art-ui._fusion_art(frame,slot.x,slot.y)).mean()<=4
                and self.picker.confirmed(frame,reader,self.scene.source,self.intent.target,slot))

    def _fail(self,bot,frame,reader,reason,now,*,recover=False):
        if now-self.at<5 and now-self.start<56:return None
        source=self.scene.source
        target=self.intent.target
        logging.warning('fusion-secondary: verify-failed turn=%s %s→%s %s',
                        self.scene.turn,source,target,reason)
        if recover and not ui.large_card(frame):
            # Only BEFORE committing the EX: same grey/blue grid, original
            # own 7-star slot, current level, same art and freshly seen name.
            extra=self.pending and self.pending.slot.zone=='extra'
            if extra and ui._fusion_prompt(frame,reader,'extra'):
                offers=ui.card_matches(frame,extra=True)
                for name,pos,old in self.rescue:
                    x,y=round(pos[0]*1626),round(pos[1]*971)
                    if (not any(k==name and abs(p[0]-pos[0])*1626<=2 and abs(p[1]-pos[1])*971<=2
                                for k,p in offers)
                            or ui.card_side(frame,x,y)!='own'
                            or np.abs(ui._fusion_art(frame,x,y)-old).mean()>4
                            or not ui._level_seven_slot(frame,reader,pos)
                            or not bot._remember_fusion_pick(frame,reader,name,pos,True)):continue
                    bot.fusion_type=name
                    bot.action_time=now
                    self.clear()
                    return pos,'复核已开放额外 · '+name
            if (ui._fusion_prompt(frame,reader,'extra' if extra else source)
                    and ui.line(frame,reader,(482,903,542,945),.93)=='取消'
                    and ui.blue_ratio(frame,(482,903,542,945))>.54):
                self.cancel_pending=True
                self.at=now
                bot.tried.add(source)
                return ui.px(515,927),'取消未核实的融合选择'
        # Outer session already handles RuntimeError as a stop for manual
        # control. Do not return an inert command forever on an unknown page.
        self.stopped=f'请接手当前融合选择：{target} 未核实（{reason}），已停止自动点击'
        raise RuntimeError(self.stopped)

    def tick(self,bot,frame,reader):
        if self.stopped:raise RuntimeError(self.stopped)
        now=monotonic()
        s=self.scene.source
        t=self.scene.turn
        key=self.intent.target
        fail=lambda why:self._fail(bot,frame,reader,why,now)
        if (not v.valid(frame) or bot.turn!=t or bot.observed_turn!=t or bot.fusion_source!=s
                or bot.fusion_type!=key or bot.state!='scan' or bot.effect or bot.chain_choice
                or bot.fusion_pick or bot.discard or bot.contact!=(s=='instant') or not bot.waiting
                or bot.materials!=self.done or (s=='fusion' and bot.fusion_turn!=t)):
            return fail('stale_turn_or_action')
        if now-self.start>56:return fail('transaction_expired')
        if self.cancel_pending:
            if (v.turn_ok(frame,reader,t) and ui.phase_visible(frame) and not ui.large_card(frame)
                    and board_exposed(frame)
                    and not ui._fusion_prompt(frame,reader,s,confirming=True)
                    and not ui._fusion_prompt(frame,reader,'extra')):
                bot.waiting=bot.contact=False
                bot.fusion_source=bot.fusion_type=None
                bot.materials=[]
                self.clear()
                return False
            return fail('cancel_not_acknowledged')
        final=len(self.done)==len(RECIPES[key])
        # Release to standard placement / position / chain UI only when the
        # last *material* picker has actually left. Never label it a summon.
        if (final and not self.pending and v.turn_ok(frame,reader,t)
                and not ui._fusion_prompt(frame,reader,s,confirming=True)
                and not ui._fusion_prompt(frame,reader,'extra')
                and ((board_exposed(frame) and (
                        ui.phase_visible(frame) or ui.large_card(frame)
                        or ui.line(frame,reader,(728,340,900,381),.72)=='战斗状态'
                        or ui.placement(frame,reader)))
                     or ui.line(frame,reader,(745,882,883,927),.86)=='发动效果')):
            bot.waiting=False
            bot.warm_fusion=False
            bot.extra_cover_waits=0
            self.clear()
            logging.info('fusion-secondary: picker-exited %s 已交齐素材，等待实际结算',key)
            return False
        if (not v.turn_ok(frame,reader,t) or ui.large_card(frame)
                or not picker_layout(frame)):
            return fail('panel_not_stable')
        if self.pending:
            pick=self.pending
            slot=pick.slot
            extra=slot.zone=='extra'
            if self._selected(frame,reader,pick):
                self.pending=None
                self.previous=Pick(slot,pick.art,now)
                self.at=now
                if not extra:
                    self.done.append(slot.key)
                    bot.materials=list(self.done)
                bot.action_time=now
                logging.info('fusion-secondary: submit-confirm %s %s:%s at=%s,%s materials=%d/%d',
                             key,slot.zone,slot.key,slot.x,slot.y,len(self.done),len(RECIPES[key]))
                return ui.px(811,901),'确认融合选择 · '+slot.key
            if now-pick.sent>=1.3 and not pick.retried and now-self.at<5:
                candidates=self.picker.options(frame,reader,s,None if extra else key)
                if (ui.blue_ratio(frame,(681,876,944,926))<.2 and slot in candidates
                        and np.abs(pick.art-ui._fusion_art(frame,slot.x,slot.y)).mean()<=4):
                    pick.retried=True
                    return ui.px(slot.x,slot.y),'复核后重选同一融合实体 · '+slot.key
            why='unverified_selection'
            if now-self.at>=5:
                why=self.picker.diagnose(frame,reader,s,key,slot) or why
            return self._fail(bot,frame,reader,why,now,recover=True)
        # The previous confirmation was an intention, not proof the next
        # stage opened. One retry may only confirm the very same selection.
        if self.previous and self._selected(frame,reader,self.previous):
            if not self.previous.retried and 1.3<=now-self.at<5:
                self.previous.retried=True
                return ui.px(811,901),'复核后确认同一融合实体'
            return fail('still_selected')
        if final:return fail('last_material_pending')
        if self.picker.previous(frame,reader)!=(self.done[-1] if self.done else key):
            return self._fail(bot,frame,reader,'wrong_prior_card',now,recover=True)
        options=[slt for slt in self.picker.options(frame,reader,s,key) if self.legal(slt,False)]
        # The game may filter a three-material menu in a different order.
        # Use only currently offered members of this exact recipe. Siblings
        # are not interchangeable when one is on the field or in the GY.
        ranked=[]
        for i,(card,zone) in enumerate(self.intent.preferred):
            for slot in options:
                if slot.key!=card:continue
                score=(i,slot.zone=='field',slot.zone!=zone,slot.y,slot.x)
                ranked.append((score,slot))
        if not ranked:
            return self._fail(bot,frame,reader,'no_verified_material',now,recover=True)
        slot=min(ranked,key=lambda m:m[0])[1]
        self.pending=self._pick(slot,frame)
        bot.action_time=now
        logging.info('fusion-secondary: select-material turn=%s %s %s:%s slot=%s,%s',
                     t,key,slot.zone,slot.key,slot.x,slot.y)
        return ui.px(slot.x,slot.y),'选择融合素材 · '+slot.key+' · '+slot.zone
