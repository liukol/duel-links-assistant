"""Verify an already visible right-shared Brave's open direct attack.

The rain/night exception is opt-in via Jaden's approved live-goal path. This
is an opportunity to attempt lethal, not evidence about the opponent's hand.
"""
import re

import numpy as np

from jaden_lane_evidence import _LAYOUT, empty_at


_RIGHT=(912,508)
_MAIN_AND_REAR=((714,334),(813,334),(912,334),(719,243),(813,243),(906,243))
_LEFT_MASK='4000000c0c44a480fe832706ff00e0bf'
_RIGHT_REAR_MASK='9f0308089908080980be1f3da0f3f770'
_RIGHT_BRAVE_ART='a726564c39d9cc4c8200268c777b9240'


def _dark_slot(frame,x,y,centre,w,h,reference):
    from jaden_route_vision import _match

    # A specific visible dark mat interior is not a universal relaxation.
    # All the normal rails and inside obstruction checks still have to pass
    # when the shadows alone are lifted, not after painting in any rails.
    return (_match(frame,x,centre,w,h,reference,10)
            and empty_at(frame.point(lambda p:p+12 if p<80 else p),x,y))


def _clear_rain_lanes(frame):
    from orb_duel import board_load, enemy_backrow_visible

    if (board_load(frame)[0]!=0 or enemy_backrow_visible(frame)
            or not all(empty_at(frame,x,y) for x,y in _MAIN_AND_REAR[:-1])
            or empty_at(frame,906,243)
            or not _dark_slot(frame,906,243,283,26,35,_RIGHT_REAR_MASK)):
        return False
    return empty_at(frame,714,424) or _dark_slot(frame,714,424,468,28,38,_LEFT_MASK)


def _present_right_brave(frame,reader,turn):
    import orb_duel as ui
    from jaden_route_vision import _match, turn_ok
    from jaden_shadow_replay import _transition, board_exposed

    if (reader is None or not turn_ok(frame,reader,turn) or ui.large_card(frame)
            or not board_exposed(frame,.58) or _transition(frame)
            or not _match(frame,912,462,21,19,_RIGHT_BRAVE_ART,14)):
        return None
    attack=ui.line(frame,reader,(864,496,960,520),.90)
    atk=re.fullmatch(r'[AR]TK([1-9][0-9]{0,4})',attack)
    if (not atk or ui.line(frame,reader,(900,497,966,517),.95)!=atk[1]
            or ui.line(frame,reader,(868,518,961,539),.90)!='2000'):
        return None  # actual co-located upright stats, not a prior Brave or fusion
    power=int(atk[1])
    life=ui.opponent_lp(frame,reader)
    if not life or life>power:return None
    lp=frame.crop((474,112,621,206)).rotate(-16,expand=True)
    if ui.line(lp,reader,(44,39,142,86),.94)!=str(life):return None
    enemies=list(ui.field_stats(frame,reader,True))
    if enemies or next(ui.enemy_defenders(frame,reader,enemies),None) is not None:return None
    return turn,'right-brave',life,(_RIGHT,power)


def direct_key(frame,reader,turn):
    from orb_duel import phase_visible

    if frame is None or turn<=1 or not phase_visible(frame):return None
    key=_present_right_brave(frame,reader,turn)
    # The right shared zone is OUR known attacker, not an empty enemy slot.
    return key if key and _clear_rain_lanes(frame) else None


def probe(frame,reader,turn,previous):
    from jaden_goal_gate import _pair

    key=direct_key(frame,reader,turn)
    if not key:return 'fallback',None
    status,sample,_=_pair(frame,('right-lethal',*key),'可尝试直击，留普召和融合，非保证',
                          previous,'direct')
    return status,sample


def _same_dimmed_slots(before,menu):
    # Opening the native phase menu is not an in-game action. Verify the six
    # unobscured enemy main/rear tiles remain the same board under its uniform
    # half-brightness layer. A local mark/card cannot hide in the average.
    for x,y in _MAIN_AND_REAR:
        hi,lo,*_=_LAYOUT[x,y]
        box=(x-38,hi-2,x+39,lo+3)
        a=np.asarray(before.crop(box),dtype=np.float32)
        b=np.asarray(menu.crop(box),dtype=np.float32)
        diff=np.abs(b-a*.5)
        if diff.mean()>2 or any(tile.mean()>6 for row in np.array_split(diff,5,axis=0)
                                for tile in np.array_split(row,4,axis=1)):
            return False
    return True


def battle_ready(source,frame,reader,key):
    from jaden_goal_gate import battle_offered

    # The menu button and both numbers must be read again. The left shared
    # zone has a cycling phase light, so don't require its pixels to be stale:
    # re-read its independent geometry and mat after undoing only the dimmer.
    if (source is None or not battle_offered(frame,reader,key[0])
            or _present_right_brave(frame,reader,key[0])!=key
            or not _same_dimmed_slots(source,frame)):
        return False
    undim=frame.point(lambda p:min(255,2*p))
    return _dark_slot(undim,714,424,468,28,38,_LEFT_MASK)
