"""Experiment-only pre-spell gate. Does not issue input or select materials."""
from dataclasses import dataclass
from time import perf_counter

import numpy as np

from jaden_shadow import Shadow
from jaden_shadow_replay import empty_lanes, read_view


@dataclass(frozen=True)
class Sample:
    key: tuple
    frame: object
    at: float


def _backs(im,empty):
    """Recognize set card backs, never a face-up spell or an unknown slot."""
    result=[]
    for i,x in enumerate((719,813,906)):
        if empty[i]:continue
        tile=np.asarray(im.crop((x-26,245,x+26,320)),dtype=np.int16)
        r,g,b=tile.transpose(2,0,1)
        dark=tile.max(axis=2)<67
        if (dark.mean()<=.55 or dark[22:53,17:36].mean()<=.85
                or ((r>g+34)&(g>b+8)).mean()<=.12):return None
        result.append(i)
    return tuple(result)


def _pair(frame,key,reason,previous,decision):
    now=perf_counter()
    if previous is None:return 'verify',Sample(key,frame,now),reason
    if previous.frame is frame or previous.key!=key or not .08<=now-previous.at<=4:
        return 'fallback',None,'两帧实体、打点、LP或时效不一致'
    return decision,None,reason


def _pressure(frame,reader,turn,hand,lanes,previous):
    """Spend no further spell just to discover the Extra menu.

    This is a chance to attack, NOT a Shadow lethal line. The set monster
    stays unknown. Neither it nor the uncredited middle body gets a value.
    """
    import jaden_route_vision as v
    import orb_duel as ui
    unavailable='fallback',None,'大地回手后的战斗机会未核实'
    if (turn<2 or len(hand)!=2 or {k for k,_ in hand}!={'poly','fusion'}
            or not all(lanes[3:5]) or sum(lanes[:3])!=2
            or not v.turn_ok(frame,reader,turn)):
        return unavailable
    cmd=ui.phase_button(frame,turn,False)
    if not cmd or cmd[1]!='打开阶段菜单':return unavailable
    # A missing ATK is not a blocker count. Check a horizontal card back,
    # all four remaining monster vacancies, and all three spell/trap slots.
    x=(716,813,910)[lanes[:3].index(False)]
    backs=_backs(frame,lanes[5:])
    if (backs is None or len(backs)>1 or not v._back(frame,x,377)
            or not v._match(frame,x,377,40,24,'b5238f0786064c2b81628041b2befd6a')
            or ui.board_load(frame)[0]!=1):return unavailable
    view=read_view(frame,reader,'current',1,begin=False,hand=hand)
    if (view.phase!='own_main' or view.stamp.turn!=turn or not view.life or view.enemies
            or view.clear_backrow is not (not backs)):return unavailable
    field={c.slot-607*frame.width:c for c in view.cards if c.zone=='field'}
    if set(field)!={714,813,912}:return unavailable
    # read_view checks the feature match, nearest rival, location and DEF.
    # Require independent artwork contrasts at BOTH locations as well.
    if any(field[p].name!='brave' or not v.brave_art(frame,(p,607))
           for p in (714,912)):return unavailable
    power=field[714].power
    counts=tuple(v.count(frame,reader,k) for k in ('grave','deck','extra'))
    if (not power or not all(counts) or power!=field[912].power or power%100
            or not max(3000,view.life)<=power<=2500+100*counts[0]):return unavailable
    # Do not rely on a prior target click: establish resolution in the log.
    event=ui.line(frame,reader,(1248,806,1578,840),.85)
    if (not event.startswith('对手将[') or not event.endswith(']移回手卡')
            or ui.line(frame,reader,(1248,583,1511,609),.90) not in
            ('[元素一英雄大地新宇侠]的效果发动','[元素英雄大地新宇侠]的效果发动')):
        return unavailable
    key=('pressure',turn,view.life,x,backs,event,counts,
         tuple((c.zone,c.slot,c.name,c.power) for c in view.cards))
    result=_pair(frame,key,'双勇猛保留战斗机会；里守与干扰未知，非保证斩杀',previous,'pressure')
    if result[0]=='pressure':
        # Count equality alone misses a changed top card or a fresh event.
        for box in ((979,505,1037,591),(1053,491,1106,565),(1161,681,1594,897),
                    (790,531,836,580),(679,648,945,719),(688,857,856,945)):
            old=np.asarray(previous.frame.crop(box),dtype=np.int16)
            if np.abs(np.asarray(frame.crop(box))-old).mean()>4:return unavailable
    return result


def battle_offered(frame,reader,turn):
    """Positive lower Battle button; the upper magenta End is not enough."""
    import jaden_route_vision as v
    import orb_duel as ui
    if not v.turn_ok(frame,reader,turn) or ui.blue_ratio(frame,(981,602,1148,698))<.58:return False
    menu=frame.crop((980,546,1150,718)).rotate(-20,expand=True)
    return ui.line(menu,reader,(55,102,174,149),.90)=='战斗'


def probe(frame,reader,turn,spell,hand,previous,*,after_earth=False):
    """Exactly one extra frame for a positive hypothesis, no repeated waits."""
    if spell not in ('instant','poly','fusion') or not any(k==spell for k,_ in hand):
        return 'fallback',None,'候选术式不在手牌'
    lanes=empty_lanes(frame)
    if after_earth and spell=='poly' and not all(lanes[:5]):
        return _pressure(frame,reader,turn,hand,lanes,previous)
    if not all(lanes[:5]):return 'fallback',None,'五怪兽格并非确证为空'
    backs=_backs(frame,lanes[5:])
    if backs is None:return 'fallback',None,'后场槽位不明或表侧'
    if backs and any(k=='cyclone' for k,_ in hand):
        return 'fallback',None,'有先处理盖牌的气旋'
    view=read_view(frame,reader,'current',1,begin=False,hand=hand)
    if (view.stamp.turn!=turn or view.phase!='own_main' or view.enemies
            or not view.enemy_lanes_known or view.clear_backrow is not (not backs)):
        return 'fallback',None,'场区、阶段或回合未交叉核实'
    shadow=Shadow()
    shadow.observe(view)
    advice=shadow.advise(view.stamp,verified_set_slots=backs)
    if advice.status!='建议暂留融合':return 'fallback',None,advice.reason
    key=(turn,spell,view.life,backs,tuple((c.zone,c.slot,c.name,c.power) for c in view.cards))
    return _pair(frame,key,advice.reason,previous,'preserve')
