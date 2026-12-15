"""Offline board census and conditional Contact comparison.

The current sample binds Armades in the left shared slot. Missing art, stats,
or lane rims leave that evidence unknown. Nothing here issues a command,
changes a live policy, or treats a hypothetical battle as a completed attack.
"""
from dataclasses import dataclass

import orb_duel as ui
import jaden_route_vision as v
import jaden_secondary_picker as picker
from jaden_lane_evidence import empty_at
from jaden_secondary_goal import _set
from jaden_secondary_red_eyes import Lane
from jaden_shadow_replay import _transition, board_exposed, empty_lanes


_ARMADES='814146c2e2898c85107fff1ce6e30c00'
_BRAVE='c6868c9b6bedd69b44c4cc3f5a6184be'
_ALIAS='ebe6f4dcecdcb099ffef3ff68188c430'
_ALIAS_TOP='6d0c94919587c8c8ff6d00d0fffeff00'
_HAND_BACK='2c478c0f1f3e9d442840811fff2238df'
_ALIAS_SUMMON='通常召唤[元素一英雄次新宇侠]'
_MATERIALS={'neos','scarab','mole'}


@dataclass(frozen=True)
class Census:
    turn: int
    life: int | None
    enemy_front: tuple[Lane,...]
    enemy_rear: tuple[Lane,...]
    own_main: tuple[Lane,...]
    own_rear: tuple[Lane,...]
    visible_other_hand: bool

    def armades_only(self):
        return (tuple(lane.state for lane in self.enemy_front)==('空','空','空','表侧攻击','己方占用')
                and self.enemy_front[3].card=='幻层保卫者阿尔玛迪斯'
                and all(lane.state=='空' for lane in self.enemy_rear))


@dataclass(frozen=True)
class Comparison:
    magma_atk_with_alias: int
    magma_atk_without_alias: int
    magma_two_hits_magma_first: int
    magma_two_hits_brave_first: int
    magma_two_hits_no_alias_magma_first: int
    magma_two_hits_no_alias_brave_first: int
    brave_gardna_two_hits: int
    brave_mole_two_hits: int
    current_planner_first: str
    grave_inventory: tuple[str,...]


def _same_turn(frame,reader,turn):
    return (reader is not None and v.valid(frame)
            and v._same(frame,reader,(973,61,1050,103),f'回合{turn}',confidence=.90)
            and v._same(frame,reader,(921,101,1067,127),'你行动步骤',confidence=.90))


def _upper(frame,reader):
    clear=empty_lanes(frame)
    theirs={pos:power for power,pos in ui.field_stats(frame,reader,True)}
    ours={pos:power for power,pos in ui.field_stats(frame,reader)}
    front=[]
    for i,((x,y),label) in enumerate(zip(((714,329),(813,329),(912,329),(714,425),(912,425)),
                     ('左主','中主','右主','左额外','右额外'))):
        power=theirs.get((x,y))
        if power is not None and not clear[i]:
            if ((x,y)==(714,425) and power==2300 and v._match(frame,714,468,29,28,_ARMADES,8)
                    and v._same(frame,reader,(700,433,759,454),'1500',confidence=.92)):
                front.append(Lane(label,'表侧攻击','幻层保卫者阿尔玛迪斯',power,1500))
            else:
                front.append(Lane(label,'表侧攻击',attack=power))
        elif (i==4 and not clear[i] and ours.get((912,508))==3300
              and v._match(frame,912,468,28,26,_BRAVE,8)):
            front.append(Lane(label,'己方占用','元素英雄勇猛新宇侠',3300))
        elif clear[i] and power is None:
            front.append(Lane(label,'空'))
        elif i<3 and power is None and v._back(frame,x,377):
            front.append(Lane(label,'里侧守备'))
        else:
            front.append(Lane(label,'未知'))
    rs=tuple(Lane(label,'空' if clear[i+5] and not _set(frame,x,283)
                  else '里侧' if not clear[i+5] and _set(frame,x,283) else '未知')
             for i,(x,label) in enumerate(zip((719,813,906),('左后','中后','右后'))))
    return tuple(front),rs,ours,v._match(frame,870,111,26,40,_HAND_BACK,5)


def observe(frame,reader,turn):
    if (not _same_turn(frame,reader,turn) or ui.large_card(frame) or _transition(frame)
            or not ui.phase_visible(frame) or not board_exposed(frame,.50)):
        return None
    front,rear,ours,visible_other_hand=_upper(frame,reader)
    own=[]
    for x,label in zip((714,813,912),('己左主','己中主','己右主')):
        power=ours.get((x,607))
        if (x==813 and power==1900 and v._match(frame,813,562,24,24,_ALIAS,8)
                and v._same(frame,reader,(770,615,861,640),'1300',confidence=.93)
                and v._same(frame,reader,(1243,811,1526,837),_ALIAS_SUMMON,confidence=.93)):
            own.append(Lane(label,'表侧攻击','元素英雄次新宇侠',power,1300))
        elif power is not None:
            own.append(Lane(label,'表侧攻击',attack=power))
        elif empty_at(frame,x,521):
            own.append(Lane(label,'空'))
        else:
            own.append(Lane(label,'未知'))
    own_rear=tuple(Lane(name,'空' if empty_at(frame,x,635) and not _set(frame,x,683)
                       else '里侧' if _set(frame,x,683) else '未知') for x,name in
                   zip((704,813,922),('己左后','己中后','己右后')))
    return Census(turn,ui.opponent_lp(frame,reader),front,rear,tuple(own),own_rear,visible_other_hand)


def _same_upper(frame,reader,scene):
    if not _same_turn(frame,reader,scene.turn):return False
    front,rear,_,visible_hand=_upper(frame,reader)
    return (front==scene.enemy_front and rear==scene.enemy_rear and ui.opponent_lp(frame,reader)==scene.life
            and visible_hand==scene.visible_other_hand)


def _shows_alias_through_panel(frame,reader):
    # Only the thin exposed card top and the current summon log, not a
    # statistic read from the opaque grid or a remembered body by itself.
    return (v._match(frame,813,528,24,8,_ALIAS_TOP,8)
            and v._same(frame,reader,(1243,713,1516,738),_ALIAS_SUMMON,confidence=.92))


def offers(frame,reader,scene):
    if (not scene.armades_only() or scene.own_main[1].card!='元素英雄次新宇侠'
            or not _same_upper(frame,reader,scene) or not _shows_alias_through_panel(frame,reader)
            or not any(name=='brave' and ui._level_seven_slot(frame,reader,pos)
                       and ui.card_side(frame,round(pos[0]*1626),round(pos[1]*971))=='own'
                       for name,pos in ui.card_matches(frame,extra=True))):
        return ()
    return picker.options(frame,reader,'instant')


def inventory(frame,reader,scene,prior):
    # These are visible entities on the **actual Brave** material pages.
    # They cannot be carried as positions into a counterfactual Magma menu.
    turn,issue=picker._panel(frame,reader,'instant',False,False)
    if (issue or turn!=scene.turn or not _shows_alias_through_panel(frame,reader)
            or not v._same(frame,reader,(25,550,352,588),*ui._FUSION_NAMES[prior],confidence=.93)):
        return frozenset()
    front,rear,_,_=_upper(frame,reader)
    # A later material panel shades a main rim. This is only an inventory
    # witness, not a chance to credit a second field-census observation.
    if (front[3:]!=scene.enemy_front[3:] or rear!=scene.enemy_rear
            or ui.opponent_lp(frame,reader)!=scene.life):
        return frozenset()
    names=set()
    grid=ui.card_matches(frame)
    for x,y in picker._GRID:
        if picker._rails(frame,x,y)!='own' or ui._material_zone(frame,x,y)!='grave':continue
        key=picker._identify(frame,x,y)
        if key in _MATERIALS and not picker._tile(frame,reader,key,x,y):
            names.add(key)
        if (any(k=='gardna' and abs(pos[0]*1626-x)<=3 and abs(pos[1]*971-y)<=3 for k,pos in grid)
                and v._same(frame,reader,(x+3,y-55,x+20,y-32),ui._BRAVE_LEVELS['gardna'],confidence=.90)):
            names.add('gardna')
    return frozenset(names)


def compare(scene,visible_offers,first_materials,second_materials):
    """Conservative ARITHMETIC only; no suggestion to issue an attack."""
    if (not scene.armades_only() or scene.life!=4000 or scene.own_main[1].attack!=1900
            or sum(s.key=='magma' and bool(s.proof) and s.zone=='extra' and s.turn==scene.turn
                   for s in visible_offers)!=1
            or not _MATERIALS<=first_materials or 'gardna' not in second_materials):
        return None
    wall=scene.enemy_front[3].attack
    brave=scene.enemy_front[4].attack
    alias=scene.own_main[1].attack
    # Counts are lower bounds, omit any unknown own space. If every cited
    # material is used from GY, existing Brave loses 300. Magma loses 400
    # of this pressure once the defeated opponent's body leaves.
    magma=3000+400*4
    no_alias=magma-400
    post_brave=brave-300
    # Symbolic attackers only. The unaltered planner does not account for
    # the 400-point board change and sends the weaker body against Armades.
    _,move=ui.attack_plan(((alias,'alias'),(post_brave,'brave'),(magma,'magma')),
                          ((wall,'armades'),),scene.life)
    return Comparison(magma,no_alias,magma-wall+post_brave,post_brave-wall+magma-400,
                      no_alias-wall+post_brave,post_brave-wall+no_alias-400,
                      2*(brave-100)-wall,2*(brave-200)-wall,move[0][1],
                      tuple(sorted(first_materials|second_materials)))
