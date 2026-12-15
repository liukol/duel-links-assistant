"""Secondary Neos choices **after** a supported spell has independently opened.

No future menu contents, graveyard top cards or intended effects are credited
to the preceding hand decision. An offered target proves a recipe exists; a
projection about its material zones must be rechecked, slot by slot, later.
"""
from dataclasses import dataclass, replace
import logging

import numpy as np

import orb_duel as ui
import jaden_route_vision as v
import jaden_secondary_courtyard as courtyard
import jaden_secondary_red_eyes as blade
from jaden_extra import LEGAL
from jaden_fusion_goals import Board, Fighter, Foe, _battle, _after_guards
from jaden_secondary_fusion_scores import RECIPES, Facts, score_secondary
from jaden_lane_evidence import empty_at
from jaden_shadow_replay import _identity, _transition, board_exposed, empty_lanes


@dataclass(frozen=True)
class Scene:
    turn: int
    source: str
    board: Board
    own_st: int
    enemy_st: int
    enemy_positions: tuple=()
    possible_guard: bool=False
    # Upper bound only, NOT a count of HERO/Spacians. The warm board lacks
    # an existing Brave from which to read the actual increment.
    grave_ceiling: int | None=None
    # Vacant positions must still be visible from the EX picker. All other
    # enemy rear slots were verified backs, not inferred from missing OCR.
    vacant: tuple=()
    red_eyes: blade.Census | None=None


@dataclass(frozen=True)
class Goal:
    target: str
    preferred: tuple    # (name, zone), not a saved slot or a permission to confirm it
    attack: int
    damage: int
    floor: int
    normal: int
    guard_risk: bool


def _grade(life,hits,guards):
    damage=sum(h.damage for h in hits)
    floor=_after_guards(hits,guards)
    return (floor>=life,damage>=life,sum(h.against is not None for h in hits),
            floor,damage)


def choose(scene,offered,standard):
    """Compare feasible bodies; no effect button, target or toss is assumed.

    Unknown backrow is a risk rather than a universal veto. A known guard
    is charged against the most consequential attack. Ties keep existing AI.
    """
    b=scene.board
    spell=scene.source
    armor=scene.red_eyes
    if armor:
        if (spell!='instant' or 'magma' not in offered
                or armor.battle_atk_floor<=armor.wall_attack):return None
        # An authenticated menu proves an eligible recipe, not the source
        # of each material. The transaction must independently bind them.
        # This is a wall-breaking line only: the set DEF, responses, and
        # even the survival of our other attacker are not assumed.
        materials=tuple((name,None) for name in RECIPES['magma'])
        return Goal('magma',materials,armor.battle_atk_floor,0,0,0,True)
    if (not b.life or b.life<=0 or scene.turn<=1 or spell not in ('instant','fusion')
            or spell not in b.hand or not b.special_allowed or not b.free_zone
            or b.other_cards!=scene.own_st+scene.enemy_st
            or any(foe.power is None for foe in b.enemies)):return None
    def grade(team):
        hits=_battle(team,b.enemies,b.other_cards,b.life,False)
        return _grade(b.life,hits,b.known_guard_count)
    normal=grade(b.allies)
    if normal[0]:return None
    # Keep a separate high side: missing a hand portrait is not proof that
    # Contact must use the grave. A challenger must beat even that ceiling.
    ceiling=normal
    if 'brave' in standard:
        heroes=b.hero_count
        if heroes is None:
            if (spell!='instant' or type(scene.grave_ceiling) is not int
                    or not 0<=scene.grave_ceiling<=30
                    or any(a.card=='brave' for a in b.allies)):return None
            heroes=scene.grave_ceiling
        def brave_grade(delta):
            allies=tuple(replace(a,atk=a.atk+delta) if a.card=='brave' else a for a in b.allies)
            return grade(allies+(Fighter('brave',2500+100*heroes+delta),))
        ceiling=brave_grade(200 if spell=='fusion' else 0)
        # With a measured boost and no visible hand/field Neos, estimate
        # returning that one HERO from the GY, on *every* Brave. Do not
        # bill a second contributor: Gardna may be the legal partner.
        grave_neos=(spell=='instant' and scene.grave_ceiling is None and heroes>0
                    and any(a.card=='brave' for a in b.allies) and 'neos' not in b.hand
                    and not any(a.card in ('neos','facedown') for a in b.allies))
        normal=max(normal,brave_grade(-100) if grave_neos else ceiling)
    if 'knight' in standard:
        normal=max(normal,grade(b.allies+(Fighter('knight',2500),)))
    if 'earth' in standard:
        normal=max(normal,grade(b.allies+(Fighter('earth',2500),)))
    ceiling=max(normal,ceiling)
    if normal[0] and scene.grave_ceiling is None:return None
    comparisons=[]
    best=None
    for key in dict.fromkeys(offered):
        if key not in RECIPES or key not in LEGAL[spell]:continue
        need=RECIPES[key]
        if spell=='fusion' and len(need)!=2:continue
        # Our live census excludes monsters which could be consumed. The
        # caller may instead supply a certified field material in a replay.
        unknown=tuple(k for k in need if k not in b.hand and k not in b.grave
                      and k not in b.deck and not any(a.card==k for a in b.allies))
        projection=replace(b,extra=(key,),
                           grave=b.grave+(unknown if spell=='instant' else ()),
                           deck=b.deck+(unknown if spell=='fusion' else ()))
        # This information comes only from the current, authenticated EX grid,
        # never from the skill/extra *count*. No optional effects are requested.
        facts=Facts(scene.own_st,scene.enemy_st,skill_added=(key,),battle_available=True)
        for score in score_secondary(projection,key,spell,facts).options:
            outcome=_grade(b.life,score.hits,b.known_guard_count)
            if scene.grave_ceiling is not None:
                comparisons.append((key,score.atk,score.raw_damage))
            if normal[0] or outcome<=ceiling:continue
            # Minimize investment on equal outcomes. Never use coin odds,
            # wiping a set, or prospective attacks after a Glow trigger here.
            spent=sum(m.zone=='hand' for m in score.materials)
            risk=bool(scene.enemy_st or scene.possible_guard or b.known_guard_count)
            rank=(outcome,-spent,-len(need),-int(key=='chaos'),score.atk)
            if best is None or rank>best[0]:
                preferred=tuple((m.card,m.zone) for m in score.materials)
                best=rank,Goal(key,preferred,score.atk,score.raw_damage,score.known_interrupt_floor,
                               normal[-1],risk)
    if comparisons:
        logging.info('fusion-secondary: compare turn=%s body_atk_damage=%s '
                     'standard_damage_ceiling=%s grave_size=%s hero_count=unknown decision=%s '
                     '仅比较可见本体，未计未知盖牌、主动效果或实际攻击权',
                     scene.turn,comparisons,normal[-1],scene.grave_ceiling,
                     best[1].target if best else 'standard')
    return best[1] if best else None


_ENEMY_BACK=(719,813,906)
_OWN_BACK=(704,813,922)


def _set(frame,x,y):
    a=np.asarray(frame.crop((x-24,y-35,x+24,y+35)),dtype=np.int16)
    r,g,b=a.transpose(2,0,1)
    dark=a.max(axis=2)<67
    return (dark.mean()>.52 and dark[24:47,15:34].mean()>.86
            and ((r>g+34)&(g>b+8)).mean()>.10)


def spell_counts(frame,empty):
    """Only actual card backs or exposed rims, never a smooth patch."""
    counts=[0,0]
    for i,x in enumerate(_ENEMY_BACK+_OWN_BACK):
        seen=_set(frame,x,283 if i<3 else 683)
        clear=empty[i+5] if i<3 else empty_at(frame,x,635)
        if seen and clear:return None
        if seen:
            counts[int(i<3)]+=1
        elif not clear:
            # The only covered exception is two independently authenticated
            # upper edges and the matching Gardna speech overlay.
            return courtyard.backrow(frame,_set)
    return tuple(counts)


def observe(frame,reader,turn,source,hand):
    if (turn<=1 or source not in ('instant','fusion') or source not in hand
            or not v.turn_ok(frame,reader,turn) or ui.large_card(frame) or _transition(frame)
            or not ui.phase_visible(frame) or not board_exposed(frame,.50)):
        return None
    life=ui.opponent_lp(frame,reader)
    if not life:return None
    ours=tuple(ui.field_stats(frame,reader))
    armor=blade.observe(frame,reader,turn,life,ours,_set) if source=='instant' else None
    if armor:
        def show(lane):
            identity=(lane.card or '身份未知') if lane.state not in ('空','未知') else ''
            stats=(f'ATK{lane.attack}/DEF{lane.defense}' if lane.attack is not None and lane.defense is not None
                   else f'ATK{lane.attack}' if lane.attack is not None
                   else 'DEF未知' if lane.state=='里侧守备' else '')
            return ':'.join(s for s in (lane.location,lane.state,identity,stats) if s)
        logging.info('fusion-secondary: read-field turn=%s [黑刃特例] 前场=%s 后场=%s '
                     '现有场卡下界=%s；选卡窗会遮挡己方盖后/鼹鼠，不把它们计入保留值',
                     turn,tuple(map(show,armor.front)),tuple(map(show,armor.rear)),armor.opening_cards)
        board=Board(life,(Fighter('brave',3200,False),Fighter('mole',900,False)),
                    (Foe(armor.wall_attack),Foe(None,None,True)),tuple(hand),
                    other_cards=4,clear_backrow=False)
        return Scene(turn,source,board,1,3,((armor.wall_attack,(714,425)),),
                     possible_guard=True,red_eyes=armor)
    empty=empty_lanes(frame)
    counts=spell_counts(frame,empty)
    if counts is None:return None
    theirs=tuple(ui.field_stats(frame,reader,True))
    if ui._visible_twin(frame,reader):return None
    if (source=='instant' and tuple(hand)==('instant',) and counts==(1,1)
            and ours==((1900,(813,607)),(600,(912,607)))
            and theirs==((2800,(714,425)),) and courtyard.bodies(frame,reader,_set)):
        ceiling=v.count(frame,reader,'grave')
        if ceiling is None:return None
        # The face-down body contributes to Magma, not an attack, a known
        # card name, or a verified material. Free slot is the right EMZ.
        allies=(Fighter('facedown',1900,False),Fighter('alias',1900),Fighter('gardna',600))
        board=Board(life,allies,(Foe(2800,True),),tuple(hand),other_cards=2,
                    clear_backrow=False,special_allowed=True,free_zone=True)
        return Scene(turn,source,board,*counts,theirs,grave_ceiling=ceiling,vacant=empty)
    # This adapter presently verifies attack-position boards. Unknown sets
    # and cloaked shared defenders belong to the original vision policy.
    enemy_lanes={(714,329):0,(813,329):1,(912,329):2,(714,425):3,(912,425):4}
    for pos,i in enemy_lanes.items():
        enemy_present=any(slot==pos for _,slot in theirs)
        owned=pos[1]==425 and any(slot==(pos[0],508) for _,slot in ours)
        if int(enemy_present)+int(owned)+int(empty[i])!=1:return None
    open_main=0
    for x in (714,813,912):
        present=any(p==(x,607) for _,p in ours)
        clear=empty_at(frame,x,521)
        if present==clear:return None
        if clear:open_main+=1
    if not open_main:return None
    allies=[]
    for power,pos in ours:
        key='brave' if v._own_brave(frame,reader,pos) else _identity(frame,reader,*pos)
        if key not in ('brave','alias','gardna'):return None
        allies.append(Fighter(key,power))
    boosts={a.atk-2500 for a in allies if a.card=='brave'}
    hero=None
    if len(boosts)==1:
        delta=next(iter(boosts))
        if delta>=0 and delta%100==0:hero=delta//100
    # A known opposing Brave and Neos Fusion may resist destruction.
    # Credit attacks on visible Alius, not a hypothetical wall clear.
    protecting=any(v._match(frame,625,390,29,35,mark,15) for mark in
                   ('db8987dbdb86e2cc00007f97dbff0000','a48f8bcd8dd2ee8c00007f8dffff0080'))
    foes=[]
    for power,(x,y) in theirs:
        if power<0:return None
        brave=(power>=2500 and v._same(frame,reader,(x-49,y+8,x+45,y+29),'2000','-2000',confidence=.76))
        foes.append(Foe(power,not (brave and protecting)))
    own,enemy=counts
    board=Board(life,tuple(allies),tuple(foes),tuple(hand),hero_count=hero,
                other_cards=own+enemy,clear_backrow=not enemy,special_allowed=True,free_zone=True)
    return Scene(turn,source,board,own,enemy,theirs,possible_guard=bool(protecting),vacant=empty)


def same_enemy(frame,reader,scene):
    if scene.red_eyes:
        return blade.same_picker(frame,reader,scene.turn,scene.board.life,scene.red_eyes)
    return (v.turn_ok(frame,reader,scene.turn) and ui.opponent_lp(frame,reader)==scene.board.life
            and tuple(ui.field_stats(frame,reader,True))==scene.enemy_positions
            and (not scene.vacant or (empty_lanes(frame)==scene.vacant
                and all(scene.vacant[i+5] or _set(frame,x,283) for i,x in enumerate(_ENEMY_BACK))))
            and (scene.grave_ceiling is None or (
                courtyard.enemy(frame,reader,_set)
                and v.count(frame,reader,'grave')==scene.grave_ceiling
                and v._same(frame,reader,(1244,709,1410,736),'通常召唤[死灵守卫者]',confidence=.92))))
