"""Scoped extra attack permission, based on normal, visible battle UI.

A submitted attack is spent; only a verified first target AND its observed
removal admit a second menu *probe*. Neither hit is direct-attack damage.
"""
import logging
import numpy as np

import orb_duel as ui
import jaden_route_vision as v


def _battle(frame,reader,turn):
    return (v.valid(frame) and v._same(frame,reader,(973,61,1050,103),f'回合{turn}')
            and v._same(frame,reader,(921,101,1067,127),'你战斗步骤',confidence=.90))


def _knight_menu(frame,reader,turn):
    return (_battle(frame,reader,turn) and v.knight_field(frame,reader,(912,607),2500)
            and ui._fusion_name(frame,reader,'knight')
            and v._same(frame,reader,(739,267,876,307),'ATK/2500')
            and v._same(frame,reader,(890,265,1038,306),'DEF/1000')
            and v._same(frame,reader,(755,732,871,778),'攻击',confidence=.90))


class Knight:
    lane=(912,607)

    def __init__(self):
        self.turn=None
        self.issued=0
        self.first_confirmed=False
        self.pending=False
        self.targeting=False
        self.target=None

    def observe(self,frame,reader,turn,own,attacked,attempts):
        """None: not this card. False: exclude from ordinary damage plans."""
        if (2500,self.lane) not in own or not v.knight_field(frame,reader,self.lane,2500):return None
        if (attempts>=2 or self.issued>=2 or self.targeting or self.pending
                or (self.turn is not None and self.turn!=turn)
                or self.issued==0 and self.lane in attacked
                or not _battle(frame,reader,turn) or not ui.phase_visible(frame)
                or not any(pos!=self.lane and pos not in attacked and p>0
                           and v._own_brave(frame,reader,pos) for p,pos in own)
                or not v.two_blockers(frame,reader)):return False
        enemies=list(ui.field_stats(frame,reader,True))
        if self.issued==0:
            if (enemies!=[(2300,(912,425))]
                    or not v._match(frame,912,468,29,26,'815252560b4944c60d3fc1c43efbf11e')
                    or not v._same(frame,reader,(865,433,959,454),'1300')):return False
        elif (not self.first_confirmed or self.lane not in attacked or enemies
              or not v._same(frame,reader,(1243,811,1407,840),'破坏[废品战士]')
              or v._match(frame,912,468,29,26,'815252560b4944c60d3fc1c43efbf11e')):
            return False
        self.turn=turn
        self.pending=True
        return True

    def arm(self,frame,reader,turn):
        if (not self.pending or self.targeting or self.turn!=turn or self.issued>=2
                or not _knight_menu(frame,reader,turn)):return False
        self.pending=False
        self.targeting=True
        self.issued+=1
        logging.info('fusion-route: knight-attack turn=%s number=%s 战伤0，待核攻击对象',turn,self.issued)
        return True

    def panel(self,frame,reader,turn):
        if (self.turn!=turn or not self.targeting or self.issued not in (1,2)
                or not _battle(frame,reader,turn)
                or not v._same(frame,reader,(482,538,703,570),'选择怪兽为攻击对象。')):return None
        # Only the known opposing 2300 attacker / 1400 defender. Re-evaluate
        # their actual art, level, position, selected name, ATK and DEF.
        quick=self.issued==2
        name,attack,defense,mark=(
            ('快枪同步士',700,1400,'4bcfcfaf8f9f97cff7794ec17f3df61f') if quick else
            ('废品战士',2300,1300,'98ccccacb4a68ea603185088717c9c8d'))
        options=ui.legal_enemy_slots(frame)
        matches=[(x,y) for x,y in options if y==639
                 and v._match(frame,x,637,40,25,mark,10)
                 and v._same(frame,reader,(x+3,583,x+21,606),'5',confidence=.88)]
        if len(matches)!=1:return None
        slot=matches[0]
        art=ui._fusion_art(frame,*slot)
        if ui.blue_ratio(frame,(681,876,944,926))<=.61:
            if self.target is not None:return None
            self.target=(slot,art)
            return ui.px(*slot),'骑士开路 · 选择'+name
        selected=v.horizontal_selected if quick else ui._selected_enemy
        if (not self.target or self.target[0]!=slot
                or np.abs(art-self.target[1]).mean()>5
                or [s for s in options if selected(frame,*s)]!=[slot]
                or not v._same(frame,reader,(25,550,352,588),name)
                or not v._same(frame,reader,(584,232,758,268),name)
                or not v._same(frame,reader,(739,267,876,307),f'ATK/{attack}')
                or not v._same(frame,reader,(890,265,1038,306),f'DEF/{defense}')):return None
        self.target=None
        self.targeting=False
        if not quick:self.first_confirmed=True
        return ui.px(811,901),'骑士开路 · 确认'+name
