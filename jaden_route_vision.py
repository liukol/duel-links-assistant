"""Visible evidence for experimental Neos routes. No capture, input or storage."""
from dataclasses import dataclass
import hashlib

import numpy as np

import orb_duel as ui
from jaden_fusion_goals import Fighter, Foe
from jaden_lane_evidence import empty_at
from jaden_shadow_replay import _identity, _transition, board_exposed, empty_lanes


# All 20 main and 9 extra art tiles from the approved, fixed character deck.
# This is a starting-list check, NOT an assertion that anything remains.
_DECK='ca9191e009483be5d2abb298e4de65087f7d407adb46e4f0a36c961e48e08d69'


def approved(frame):
    if not valid(frame):return False
    digest=hashlib.sha256()
    for n in range(29):
        i=n if n<20 else n-20
        x=1193+round(54.3*(i%8))
        y=(268 if n<20 else 681)+91*(i//8)
        digest.update(frame.crop((x-17,y-16,x+17,y+16)).tobytes())
    return digest.hexdigest()==_DECK


def valid(frame):
    return frame is not None and frame.size==(1626,971) and frame.mode=='RGB'


def _match(frame,x,y,w,h,reference,limit=14):
    """128 pairwise contrasts. Always paired with a second, non-art check."""
    tile=frame.crop((x-w,y-h,x+w,y+h)).resize((9,9)).convert('L')
    a=np.asarray(tile)
    bits=np.packbits(np.vstack((a[:8,1:]>a[:8,:-1],a[1:,:8]>a[:-1,:8])))
    return (int.from_bytes(bits.tobytes(),'big')^int(reference,16)).bit_count()<=limit


def _same(frame,reader,rect,*expected,confidence=.82):
    return ui.line(frame,reader,rect,confidence) in expected


def _back(frame,x,y):
    a=np.asarray(frame.crop((x-40,y-24,x+40,y+24)),dtype=np.int16)
    r,g,b=a.transpose(2,0,1)
    dark=a.max(axis=2)<70
    return (dark.mean()>.57 and dark[16:33,25:56].mean()>.88
            and ((r>g+32)&(g>b+8)).mean()>.10)


def brave_art(frame,pos):
    x,y=pos
    art={(714,508):'e6a4ccb2daea863ac4a4cc3ff243847c',
         (714,607):'f6c6a6999be9ce976286c43c33e18114',
         (813,607):'e6a6c41b9b6ace96448e842c33e08114',
         (912,607):'e4aecc1a92cace9644ae8c3c33c18114'}.get(pos)
    return bool(art and _match(frame,{714:709,813:813,912:917}[x] if y==607 else x,
                               564 if y==607 else 468,28,26,art))


def _own_brave(frame,reader,pos):
    x,y=pos
    if brave_art(frame,pos):
        return (_same(frame,reader,(x-42,y+9,x+42,y+33),'2000',confidence=.75)
                or _same(frame,reader,(x-49,y+8,x+51,y+33),'2000','-2000',confidence=.74)
                or _same(frame,reader,(x-49,y+8,x+51,y+34),'2000',confidence=.9))
    return _identity(frame,reader,x,y)=='brave'


def _defense(frame,reader,x,value):
    # A dash before DEF is a printed separator. In particular the first 800
    # has no readable bare ATK in some layouts. Require the face art as well.
    return _same(frame,reader,(x-49,337,x+49,361),
                 'DEF'+str(value),'DEF-'+str(value),confidence=.73)


def two_blockers(frame,reader):
    # Independent of the shared-zone fix: these are the two *main* positions.
    return (_match(frame,714,377,40,26,'32301c1e9a9a0c38fee3fc0c239bde00')
            and _match(frame,813,377,40,26,'2e0c0c0c0e0a0c0ceecf400075ff7208')
            and _defense(frame,reader,714,800) and _defense(frame,reader,813,1400))


def knight_field(frame,reader,pos,power):
    return (pos==(912,607) and power==2500
            and _match(frame,917,564,28,26,'c9c8cae9c9d692d2ffc03e7f49d8b500')
            and _same(frame,reader,(864,617,958,640),'1000'))


def turn_ok(frame,reader,turn):
    return (valid(frame) and _same(frame,reader,(973,61,1050,103),f'回合{turn}')
            and _same(frame,reader,(921,101,1067,127),'你行动步骤',confidence=.90))


def _gardna_runway(frame):
    """All five opposing monster lanes and three back slots, not an OCR miss."""
    lanes=empty_lanes(frame)
    if all(lanes):return True
    # On the night rooftop only the left shared and right back *interiors*
    # fail the daylight black-level check. Require those actual mat details
    # and repeat all rail, texture and obstruction checks under a local lift.
    if (not all(lanes[i] for i in (0,1,2,4,5,6))
            or not _match(frame,714,468,28,38,'4000000c0c44a480fe832706ff00e0bf',10)
            or not _match(frame,906,283,26,35,'9f0308089908080980be1f3da0f3f770',10)):
        return False
    return all(empty_lanes(frame.point(lambda p:p+12 if p<80 else p)))


def gardna_finish(frame,reader,turn,previous=None):
    """Pre-spell witness, then fresh corroboration on the second Brave grid.

    Six grave cards + Neos + field Gardna give Brave at MOST 3200. With
    deck Alius, credit only the visible Scarab, Neos and Alius (2800);
    the one upright Gardna adds 600. No credit for the set card, unseen
    grave cards or a future flip. This is not authorization to attack.
    """
    if not turn_ok(frame,reader,turn) or turn<2 or ui.large_card(frame):return None
    life=ui.opponent_lp(frame,reader)
    lp_box=(1256,212,1327,249) if previous else (1256,312,1327,347)
    if (not life or not 3200<life<=3400 or not _same(frame,reader,lp_box,str(life),confidence=.93)
            or not _gardna_runway(frame) or ui.enemy_backrow_visible(frame)
            or any(ui.field_stats(frame,reader,True))):return None
    # Only these strips remain visible above the material picker. Never
    # infer 600 ATK or a card name from a covered stat line.
    strips=tuple(np.asarray(frame.crop(box),dtype=np.int16)
                 for box in ((680,521,738,535),(977,504,1035,536)))
    if previous:
        if ((turn,life)!=previous[:2] or len(previous[2])!=len(strips) or any(np.abs(a-b).mean()>4
                for a,b in zip(strips,previous[2]))):return None
        return previous
    if (not ui.phase_visible(frame) or not board_exposed(frame,.50) or _transition(frame)
            or list(ui.field_stats(frame,reader))!=[(600,(714,607))]
            or _identity(frame,reader,714,607)!='gardna'
            or not _back(frame,813,565)
            or not _same(frame,reader,(767,616,866,641),'DEF1300',confidence=.90)
            or not (empty_at(frame,912,521) or (
                _match(frame,912,564,24,41,'f77d3c32363cefef000f18036070ffff',10)
                and empty_at(frame.point(lambda p:p+12 if p<80 else p),912,521)))
            or count(frame,reader,'grave')!=6
            or not _match(frame,1005,548,29,40,'6a72517852b5a4f60004f7ff5373ffff',10)):
        return None
    return turn,life,strips


@dataclass(frozen=True)
class Scene:
    goal: str
    life: int | None  # Unknown LP is allowed only for a negative armor veto.
    allies: tuple
    foes: tuple
    free: bool
    clear_back: bool=False


def scout(frame,reader,turn):
    """Narrow, pre-spell board classifications. Missing actors are not zero."""
    if (turn<2 or not valid(frame) or not ui.phase_visible(frame)
            or ui.large_card(frame) or _transition(frame)
            or not board_exposed(frame,.50)):return None
    # Check a local illustration first; no full-board OCR in the usual case.
    wall=(_match(frame,714,468,29,28,'8d27d6aaaaa2ce9c197fff9800e76efc')
          and _match(frame,625,390,29,35,'db8987dbdb86e2cc00007f97dbff0000'))
    twin=_match(frame,714,468,29,28,'29c54a484a46447268ffc6013bdeff00')
    armor=_match(frame,714,468,29,28,'8d8b96e6daa3b3b11dbf370458980637')
    gates=_match(frame,912,468,29,26,'815252560b4944c60d3fc1c43efbf11e')
    if not (wall or twin or armor or gates) or not turn_ok(frame,reader,turn):return None
    life=ui.opponent_lp(frame,reader)
    if not life and not armor:return None
    enemy=dict((pos,power) for power,pos in ui.field_stats(frame,reader,True))
    blade=armor and enemy.get((714,425),0)>=2800 and _same(frame,reader,(665,433,759,454),'2400')
    if not life:
        # Red-Eyes Slash Dragon and a face-up Black Metal Dragon in the
        # opposing middle back row (+600 ATK) are independent of the LP
        # banner. Only demote a targeting bounce; never infer damage here.
        if (blade and enemy[714,425]==3400
                and _match(frame,813,286,25,24,'dad2d6ec0e5ae93bff80168d0c7e01e3')):
            return Scene('armor',None,(),(),False)
        return None
    own=list(ui.field_stats(frame,reader))
    if blade:
        # Even a possible equipment negate is enough to veto a projected bounce.
        mole=any(p==900 and _identity(frame,reader,*pos)=='mole' for p,pos in own)
        enough=any(p>=life and _own_brave(frame,reader,pos) for p,pos in own)
        lanes=empty_lanes(frame)
        clear=all(lanes[:3]) and lanes[4]
        return Scene('mole' if mole and enough and len(enemy)==1 and clear
                     else 'armor',life,(),(),False)
    if not all(_own_brave(frame,reader,pos) for _,pos in own):return None
    allies=tuple(Fighter('brave',p) for p,_ in own)
    if (wall and len(enemy)==1 and enemy.get((714,425),0)>=2500
            and _same(frame,reader,(665,433,759,454),'2000')
            and _back(frame,813,377) and all(empty_at(frame,x,334) for x in (714,912))
            and (empty_at(frame,912,424) or (912,508) in {slot for _,slot in own})):
        # An opposing Neos Fusion on top of the GY can protect the wall.
        # Do not rely on its destruction or count the unknown set monster.
        foes=(Foe(enemy[714,425],False,False,True),Foe(None,None,True))
        # A set animation can wash out one rail on both adjacent main
        # zones. Do not call either empty; the opponent holds left shared,
        # so a positively empty right shared zone is a legal alternative.
        free=(empty_at(frame,714,521) or empty_at(frame,912,424))
        return Scene('brave',life,allies,foes,free)
    if (twin and _same(frame,reader,(665,433,759,454),'DEF2500','DEF-2500')
            and _same(frame,reader,(729,451,764,477),'10')):
        lanes=empty_lanes(frame)
        if not lanes[0] or not lanes[2]:return None
        if not lanes[1] and not _back(frame,813,377) and (813,329) not in enemy:return None
        foes=[Foe(2500,False,True,True)]
        if not lanes[1]:
            # A synchro can still leave the field in response; no certain lethal.
            foes.append(Foe(enemy.get((813,329)),None,not enemy))
        if any(pos!=(813,329) for pos in enemy):return None
        free=lanes[4] or ((912,607) not in [pos for _,pos in own]
             and empty_at(frame,912,521))
        return Scene('twin',life,allies,tuple(foes),free,all(lanes[5:]))
    if (gates and enemy=={(912,425):2300} and two_blockers(frame,reader)
            and _same(frame,reader,(865,433,959,454),'1300')
            and all(p>=2500 for p,_ in own) and (912,607) not in dict((pos,p) for p,pos in own)):
        # No ATK reading is not a free lane; require visible side rails.
        free=empty_at(frame,912,521)
        return Scene('gates',life,allies,(Foe(800,True,True),Foe(1400,True,True),
                     Foe(2300,True)),free)
    return None


def count(frame,reader,zone):
    rect={'deck':(1006,681,1044,710),'extra':(591,684,623,712),
          'grave':(997,537,1022,561),'banished':(1060,511,1100,547)}[zone]
    s=ui.line(frame,reader,rect,.84)
    if not s and zone=='extra':
        # A two-digit "11" underneath the blue selection shade is noisy.
        # Trust the actual printed glyph only, not an OCR fallback to "1".
        a=np.asarray(frame.crop(rect)).min(axis=2)
        if (a.max()==85 and hashlib.sha256(np.packbits(a>80)).hexdigest()[:16]=='0b09224b1c9c6088'
                and ui.line(frame,reader,rect,.60)=='11'):return 11
    return int(s) if s.isascii() and s.isdigit() and len(s)<=2 else None


def guard_spent(frame,reader):
    return (_same(frame,reader,(1244,305,1490,338),'[死灵守卫者]的效果发动',confidence=.93)
            and _match(frame,1082,527,27,34,'b5a115159194c4b618e3e80e3033ffff'))


def twin_target(frame,reader,slot):
    x,y=slot
    return (y==639 and ui.card_side(frame,x,y)=='enemy'
            and _match(frame,x,637,40,25,'17d9f9d9cdedeb99ff1c663811fdce05',9)
            and _same(frame,reader,(x+3,583,x+24,606),'10',confidence=.90))


def horizontal_selected(frame,x,y):
    if ui.card_side(frame,x,y)!='enemy':return False
    for dx in (-52,52):
        a=np.asarray(frame.crop((x+dx-2,y-22,x+dx+3,y+22)),dtype=np.int16)
        r,g,b=a.transpose(2,0,1)
        if ((r>145)&(g>18)&(g<125)&(b<35)).mean(axis=0).max()<.77:return False
    return True


def opening(frame,reader,turn,hand):
    # Only the current local T2, after the automatic exchange and the set.
    # 20 - 15 = 4 identified hand cards + the verified set Gardna. The
    # additional six skill cards in the grave are NOT deck withdrawals.
    return (turn==2 and len(hand)==4 and 'fusion' in hand
            and 'mole' not in hand and hand.count('neos')<3
            and count(frame,reader,'deck')==15 and count(frame,reader,'extra')==13
            and count(frame,reader,'grave')==6
            and _same(frame,reader,(1244,425,1455,449),'你发动了[新宇结合触发]。')
            and _same(frame,reader,(1244,614,1500,643),'将[元素一英雄新宇侠]移回卡组')
            and _same(frame,reader,(1244,711,1427,737),'将[新宇结合]加入手卡')
            and _same(frame,reader,(1244,810,1385,836),'放置[死灵守卫者]')
            and _same(frame,reader,(767,598,866,619),'600')
            and _same(frame,reader,(767,616,866,641),'DEF1300')
            and _back(frame,813,565))
