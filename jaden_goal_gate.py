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


def probe(frame,reader,turn,spell,hand,previous):
    """Exactly one extra frame for a positive hypothesis, no repeated waits."""
    if spell not in ('instant','poly','fusion') or not any(k==spell for k,_ in hand):
        return 'fallback',None,'候选术式不在手牌'
    lanes=empty_lanes(frame)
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
    reason=advice.reason
    now=perf_counter()
    if previous is None:return 'verify',Sample(key,frame,now),reason
    if previous.frame is frame or previous.key!=key or not .08<=now-previous.at<=4:
        return 'fallback',None,'两帧实体、打点、LP或时效不一致'
    return 'preserve',None,reason
