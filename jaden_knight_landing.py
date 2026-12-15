"""Evidence for the full-main-row New Neos Knight shared-zone placement."""
from dataclasses import dataclass
import time

import numpy as np

from jaden_lane_evidence import _LAYOUT, _slot_tile, empty_at


_MAIN_ART=((678,521,744,585),(768,535,858,596),(880,521,946,585))
_BOARD_XS=(714,912)


def _read_art(frame,rect):
    return np.asarray(frame.crop(rect),dtype=np.int16)


def _same_core(now,old):
    return now.shape==old.shape and np.abs(now-old).mean()<=3


def _shared_core(frame,x):
    return _slot_tile(frame,x,424)[20:-20,35:61]


def _new_light(frame,x,previous):
    """Require the old vacancy and newly lit caps and rails, not a mat color."""
    now=_slot_tile(frame,x,424)
    if now.shape!=previous.shape or not _same_core(now[20:-20,35:61],previous[20:-20,35:61]):
        return False
    dr,dg,db=(now-previous).transpose(2,0,1)
    r,g,b=now.transpose(2,0,1)
    gain=np.minimum(dr,dg)
    # This gray/blue mat makes the yellow outline pale. Pure white light
    # and a generic bright strip still do not prove a legal destination.
    glow=(gain>6)&(gain-db>7)&(r>178)&(g>173)
    yellow=glow&(r>b+8)&(g>b+6)
    if (glow[:19,27:69].mean(1)>.75).sum()<4:return False
    if (glow[-20:,27:69].mean(1)>.75).sum()<2:return False
    _,_,l0,l1,r0,r1=_LAYOUT[x,424]
    rows=np.arange(18,len(now)-18)[:,None,None]
    rails=np.linspace((l0,r0),(l1,r1),len(rows)).round().astype(np.intp)
    ix=rails[:,:,None]+(48-x)+np.arange(-8,9)
    return bool((glow[rows,ix].sum(2).min(1)>=5).mean()>=.90
                and yellow[rows,ix].any(2).mean(0).min()>=.80
                and not glow[20:-20,35:61].any())


def _main_full(frame,reader):
    import orb_duel as ui
    from jaden_route_vision import _back,brave_art

    # The two upright HEROes are read as cards in their own slots, not as
    # isolated digits. The face-down middle is a body, NOT a guessed name.
    attack={pos for _,pos in ui.field_stats(frame,reader) if pos[1]==607}
    return (attack=={(x,607) for x in _BOARD_XS}
            and all(brave_art(frame,(x,607)) for x in _BOARD_XS)
            and _back(frame,813,565)
            and any(pos==(813,607) for _,pos in ui.defensive_attackers(frame,reader)))


def _selected_attack(frame):
    def cyan(box):
        r,g,b=_read_art(frame,box).transpose(2,0,1)
        return ((b-r>120)&(g-r>70)&(g>110)).mean()
    return cyan((601,389,817,583))>.42 and cyan((826,397,1022,577))<.10


@dataclass
class KnightLanding:
    turn:int
    point:tuple
    tiles:dict
    main:tuple
    at:float
    name:str=''
    ready_at:float|None=None
    committed:bool=False

    @classmethod
    def remember(cls,bot,frame,reader):
        import orb_duel as ui
        from jaden_route_vision import turn_ok

        if (bot.target!=('fusion','fusion') or not bot.hand_point or bot.observed_turn!=bot.turn
                or not ui.phase_visible(frame) or not turn_ok(frame,reader,bot.turn)
                or not all(empty_at(frame,x,424) for x in _BOARD_XS)
                or not _main_full(frame,reader)):return None
        return cls(bot.turn,bot.hand_point,{x:_slot_tile(frame,x,424) for x in _BOARD_XS},
                   tuple(_read_art(frame,box) for box in _MAIN_ART),time.monotonic())

    def _bound(self,bot):
        return (self.turn==bot.turn==bot.observed_turn==bot.fusion_turn
                and bot.target==('fusion','fusion') and bot.hand_point==self.point
                and bot.fusion_source=='fusion' and bot.fusion_type=='knight'
                and bot.materials==['neos','alias'] and bot.state=='scan'
                and not (bot.waiting or bot.fusion_pick or bot.fusion_retry or bot.effect
                         or bot.chain_choice or bot.discard or bot.panel_pick or bot.contact))

    def arm(self,bot,frame,reader):
        import orb_duel as ui
        from jaden_route_vision import turn_ok
        if (self.ready_at is not None or not 0<=time.monotonic()-self.at<=40
                or not self._bound(bot) or not turn_ok(frame,reader,self.turn)
                or not _selected_attack(frame)
                or ui.blue_ratio(frame,(718,609,907,650))<=.80
                or ui.line(frame,reader,(768,341,862,373),.90)!='战斗状态'
                or ui.line(frame,reader,(709,605,921,654),.90)!='确认'):
            return
        name=ui.line(frame,reader,(25,550,352,588),.90)
        if name not in ui._FUSION_NAMES['knight']:return
        self.name,self.ready_at=name,time.monotonic()

    def pick(self,bot,frame,reader):
        """False: unrelated frame; None: bound placement, but no safe click."""
        import orb_duel as ui
        from duel_layout_evidence import picker_rails
        from jaden_route_vision import turn_ok
        if (not self._bound(bot) or frame.size!=(1626,971) or ui.large_card(frame)
                or picker_rails(frame)):return False
        wide=ui.line(frame,reader,(625,300,1000,339),.55)
        if '状态' not in wide or '选择' not in wide:return False
        if (self.committed or self.ready_at is None or not 0<=time.monotonic()-self.ready_at<=15
                or not turn_ok(frame,reader,self.turn)):
            return None
        expected=f'选择“{self.name}”的状态。'
        if (ui.line(frame,reader,(25,550,352,588),.90)!=self.name
                or any(ui.line(frame,reader,box,.90)!=expected
                       for box in ((650,307,970,337),(655,306,968,337)))
                or not all(_same_core(_read_art(frame,box),old) for box,old in zip(_MAIN_ART,self.main))
                or not all(_same_core(_shared_core(frame,x),old[20:-20,35:61]) for x,old in self.tiles.items())
                or not _main_full(frame,reader)):
            return None
        for x in (912,714):
            if _new_light(frame,x,self.tiles[x]):
                self.committed=True
                return ui.px(917 if x==912 else 709,466),'选择高亮空位'
        return None
