"""Grade replay decisions from evidence available before the action.

No UI input. A replay can reveal hidden cards, but that does not make an
alternative a verified option at the earlier decision. Route steps count
meaningful plays (including attacks), not animations or confirmation clicks.
"""
from dataclasses import dataclass
from enum import Enum


class Tier(Enum):
    SELF_LETHAL = 0
    NO_GAIN = 1
    PRESSURE = 2
    REMOVE_THREAT = 3
    POSSIBLE_LETHAL = 4
    STAY_ALIVE = 5
    VERIFIED_LETHAL = 6


@dataclass(frozen=True)
class Route:
    name: str
    legal: bool | None
    plays: int
    now: bool = True
    damage_low: int = 0
    damage_high: int = 0
    # A certified fatal opponent attack is disqualifying, even if a route
    # would grant long-term advantage. Unseen responses never become False.
    loses_to_known_threat: bool = False
    stops_known_lethal: bool = False
    removes_relevant_threat: int = 0
    interruption_spent: int = 0
    useful_cards_spent: int = 0
    reads_hidden_as_empty: bool = False

    def __post_init__(self):
        if (min(self.plays,self.damage_low,self.removes_relevant_threat,
                self.interruption_spent,self.useful_cards_spent)<0
                or self.damage_high<self.damage_low):
            raise ValueError('Invalid route evidence')


def grade(route, opposing_lp):
    """Return an ordinal tier and tie-break key; unverified is not a zero."""
    if route.legal is not True or route.reads_hidden_as_empty:
        return None
    lethal=route.now and opposing_lp is not None and opposing_lp>0
    if route.loses_to_known_threat:
        tier=Tier.SELF_LETHAL
    elif lethal and route.damage_low>=opposing_lp:
        tier=Tier.VERIFIED_LETHAL
    elif route.stops_known_lethal:
        tier=Tier.STAY_ALIVE
    elif lethal and route.damage_high>=opposing_lp:
        tier=Tier.POSSIBLE_LETHAL
    elif route.removes_relevant_threat:
        tier=Tier.REMOVE_THREAT
    elif route.damage_low or route.damage_high:
        tier=Tier.PRESSURE
    else:
        tier=Tier.NO_GAIN
    # Known survival outranks theoretical lethal; the supported damage floor
    # must not reward burning a resource merely to inflate an overkill number.
    weight=tier.value
    thrift=(-route.interruption_spent,-route.useful_cards_spent)
    if tier is Tier.VERIFIED_LETHAL:
        order=(weight,-route.plays,*thrift,0)
    else:
        order=(weight,route.damage_low,route.removes_relevant_threat,*thrift,-route.plays)
    return tier,order


def rank(routes, opposing_lp):
    """Rank each supplied legal branch; unproven options remain visible last."""
    def key(route):
        mark=grade(route,opposing_lp)
        return (True,mark[1]) if mark else (False,())
    return tuple(sorted(routes,key=key,reverse=True))


def faster_finish(chosen, alternatives, opposing_lp):
    """Return a strictly shorter verified lethal line, not a retrospective guess."""
    mark=grade(chosen,opposing_lp)
    if not mark or mark[0] is not Tier.VERIFIED_LETHAL:
        return None
    for route in rank(alternatives,opposing_lp):
        other=grade(route,opposing_lp)
        if other and other[0] is Tier.VERIFIED_LETHAL and route.plays<chosen.plays:
            return route
    return None


def include_replay(result, reason, assisted=False):
    """Only played-out outcomes enter strategic reviews; keep assists separate."""
    if result not in ('win','loss') or reason!='lp_zero':
        return None
    return ('assisted-' if assisted else '')+result
