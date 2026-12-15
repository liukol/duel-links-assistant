"""Centre placement evidence after Neos Fusion in the two-Brave formation."""
from dataclasses import dataclass

import numpy as np

from jaden_lane_evidence import empty_at, lit_vacancy


_ALLIES=((714,508),(912,607))
_VISIBLE=((684,438,737,475),(897,543,932,584),(786,648,840,715))


def _formation(frame,reader):
    import orb_duel as ui
    from jaden_route_vision import _own_brave
    if (ui._backrow_backs(frame)!={813}
            or set(pos for _,pos in ui.field_stats(frame,reader))!=set(_ALLIES)
            or not all(_own_brave(frame,reader,pos) for pos in _ALLIES)):
        return None
    return tuple(np.asarray(frame.crop(box),dtype=np.int16) for box in _VISIBLE)


@dataclass
class BraveCenter:
    turn:int
    point:tuple
    vacant:np.ndarray
    formation:tuple
    name:str=''
    used:bool=False

    @classmethod
    def remember(cls,frame,reader,turn,point,front):
        import orb_duel as ui
        from jaden_route_vision import turn_ok
        # The earlier screenshot established only the centre as vacant.
        # Capture the exposed portraits on the bound spell-placement screen:
        # a highlight in the fan frame may conceal the right monster's DEF.
        if (front.keys()!={813} or not empty_at(frame,813,521)
                or not turn_ok(frame,reader,turn)
                or ui.line(frame,reader,(25,550,352,588),.90)!='新宇结合'
                or ui.line(frame,reader,(650,307,970,337),.90)!='选择“新宇结合”的状态。'):
            return None
        seen=_formation(frame,reader)
        if seen is not None:return cls(turn,point,front[813],seen)

    def arm(self,frame,reader,name):
        import orb_duel as ui
        from jaden_knight_landing import _selected_attack
        from jaden_route_vision import turn_ok
        if (name in ui._FUSION_NAMES['brave'] and turn_ok(frame,reader,self.turn)
                and _selected_attack(frame) and ui.blue_ratio(frame,(718,609,907,650))>.80
                and ui.line(frame,reader,(768,341,862,373),.90)=='战斗状态'
                and ui.line(frame,reader,(709,605,921,654),.90)=='确认'):
            self.name=name

    def caption(self,frame,reader):
        import orb_duel as ui
        return bool(self.name and all(ui.line(frame,reader,box,.90)==f'选择“{self.name}”的状态。'
                                      for box in ((650,307,970,337),(655,306,968,337))))

    def place(self,frame,reader):
        import orb_duel as ui
        from jaden_route_vision import turn_ok
        from duel_layout_evidence import picker_rails
        if (self.used or not self.name or not turn_ok(frame,reader,self.turn)
                or picker_rails(frame) or not lit_vacancy(frame,813,521,self.vacant)
                or ui.line(frame,reader,(25,550,352,588),.90)!=self.name
                or not self.caption(frame,reader)):return None
        seen=_formation(frame,reader)
        if seen is None or any(np.abs(a-b).mean()>3 for a,b in zip(seen,self.formation)):return None
        self.used=True
        return ui.px(813,566),'选择高亮空位'
