"""A lower-bound field census for one observed Black Blade position."""
from dataclasses import dataclass

import orb_duel as ui
import jaden_route_vision as v
from jaden_lane_evidence import empty_at
from jaden_shadow_replay import _identity


_BLADE=(714,425)
_BRAVE=(912,508)
_MOLE=(813,607)
_BLADE_ART='8d8b96e6daa3b3b11dbf370458980637'
_BRAVE_ART='e6868c9b6aedd69b4084ccbf5a6184fe'
_METAL='dad2d6ec0e5ae93bff80168d0c7e01e3'
_GILFORD='3a2c3a3626267f19d3092ffefa05ccf9'
_EQUIP=((719,_METAL,'黑钢龙'),(813,_METAL,'黑钢龙'),(906,_GILFORD,'闪电战神 吉尔福德'))


@dataclass(frozen=True)
class Lane:
    location: str
    state: str
    card: str | None=None
    attack: int | None=None
    defense: int | None=None


@dataclass(frozen=True)
class Census:
    opening_cards: int
    retained_cards: int
    wall_attack: int
    front: tuple[Lane,...]
    rear: tuple[Lane,...]

    @property
    def battle_atk_floor(self):
        # The visible right Brave is not a Magma material. Neither the
        # partially hidden own set nor the possibly spent Mole is credited.
        return 3000+400*(self.retained_cards+1)


def _upper(frame,reader,turn,life,ours=None):
    if (not v.valid(frame) or reader is None
            or not v._match(frame,714,468,29,28,_BLADE_ART)
            or not v._match(frame,912,468,28,26,_BRAVE_ART,10)
            or not v._same(frame,reader,(973,61,1050,103),f'回合{turn}',confidence=.90)
            or not v._same(frame,reader,(921,101,1067,127),'你行动步骤',confidence=.90)
            or ui.opponent_lp(frame,reader)!=life
            or tuple(ui.field_stats(frame,reader,True))!=((4200,_BLADE),)
            or not v._same(frame,reader,(700,433,759,454),'2400',confidence=.92)
            or (3200,_BRAVE) not in (ours if ours is not None else tuple(ui.field_stats(frame,reader)))
            or not v._back(frame,813,377)
            or not all(v._match(frame,x,286,25,24,mark,6) for x,mark,_ in _EQUIP)):
        return None
    # Independently exposed on both pages: Blade, the unknown horizontal
    # monster back, our right Brave, and three enemy face-up equips.
    return 3+len(_EQUIP)


def observe(frame,reader,turn,life,ours,is_set):
    """Record the actual upper board and two more visible own cards."""
    if life!=4000 or ours!=((3200,_BRAVE),(900,_MOLE)):
        return None
    upper=_upper(frame,reader,turn,life,ours)
    if upper is None or _identity(frame,reader,*_MOLE)!='mole' or not is_set(frame,813,683):
        return None
    log=ui.line(frame,reader,(1331,251,1599,276),.90).replace('】',']').replace('【','[')
    if (log!='[真红眼黑刃龙]装备了[闪电战神吉尔福'
            or not v._same(frame,reader,(1332,271,1450,295),'德',confidence=.94)):
        return None
    front=(Lane('左主怪兽区','空' if empty_at(frame,714,334) else '未知'),
           Lane('中主怪兽区','里侧守备'),  # neither card identity nor DEF
           Lane('右主怪兽区','空' if empty_at(frame,912,334) else '未知'),
           Lane('左额外怪兽区','表侧攻击','真红眼黑刃龙',4200,2400),
           Lane('右额外怪兽区','己方占用','元素英雄勇猛新宇侠',3200))
    rear=tuple(Lane(where,'表侧装备',name)
               for where,(_,_,name) in zip(('左','中','右'),_EQUIP))
    return Census(upper+2,upper,4200,front,rear)


def same_picker(frame,reader,turn,life,evidence):
    return (_upper(frame,reader,turn,life)==evidence.retained_cards
            and ui._fusion_prompt(frame,reader,'extra')
            and ui._picker_ready(frame) is False
            and v._same(frame,reader,(25,550,352,588),'奇迹接触',confidence=.90))
