"""Read archived pre-action frames only. No game, input or runner required.

Example: python jaden_shadow_replay.py 01-082.png 01-084.png 01-092.png
         --road-reference 01-082.png --log run.log
The optional road background is an authenticated earlier empty-zone sample.
No stock or battle permissions are imported from it or from click records.
"""
import argparse
from datetime import datetime
import hashlib
from pathlib import Path
import re

import cv2
import numpy as np
from PIL import Image

import orb_duel as vision
from duel_layout_evidence import opaque_picker_rails, picker_rails, wrapped_picker_rails
from jaden_lane_evidence import empty_at
from jaden_features import FEATURES
from jaden_shadow import Card, Foe, Shadow, Stamp, View


_LANES=((714,334),(813,334),(912,334),(714,424),(912,424),(719,243),(813,243),(906,243))
_ROAD='c5bfd65687a234a4729f69142b86b7ff543aac109f25618c336d30f32ab1ff1a'


def empty_lanes(im,road=None):
    """Evidence for this frame only. Keep optional CLI reference validation.

    The old road argument must still be a trusted reference. No current
    vacancy is inferred from its presence, or from a whole-mat digest.
    """
    if road is not None:
        reference=np.array([np.asarray(road.crop((x-29,y+9,x+29,y+69))) for x,y in _LANES])
        if hashlib.sha256(reference.tobytes()).hexdigest()!=_ROAD:
            raise ValueError('unverified road texture; omit --road-reference')
    return tuple(empty_at(im,x,y) for x,y in _LANES)


def _exposed_rows(im):
    return (any(empty_at(im,x,521) for x in (714,813,912))
            and any(empty_at(im,x,635) for x in (704,813,922)))


def picker_layout(im):
    """Only layout support for an independently read prompt, never a click."""
    return (opaque_picker_rails(im)
            or (vision.blue_ratio(im,(500,540,1140,566))>=.58
                and not wrapped_picker_rails(im) and not _exposed_rows(im)))


def board_exposed(im,threshold=.40):
    """Respect a real menu even on amber. A blue mat alone is not a picker.

    In the ambiguous blue case require actual exposed rails from BOTH rows
    under the panel. An unknown or partially covered frame stays blocked.
    The caller must still verify phase, prompt absence and transition state.
    """
    if picker_rails(im):return False
    return vision.blue_ratio(im,(500,540,1140,566))<threshold or _exposed_rows(im)


def _zero_at_centre(im,reader):
    """A narrow ATK0/ATKO fallback paired with a zero glyph and bare DEF."""
    if any(vision.line(im,reader,box,.81) not in ('ATK0','ATKO')
           for box in [(769,317,861,341),(774,317,859,341)]):return False
    if vision.line(im,reader,(770,338,858,358),.88)!='1500':return False
    mask=np.asarray(im.crop((848,323,859,336))).min(axis=2)>193
    return (mask[:2,2:9].mean()>.72 and mask[-2:,2:9].mean()>.72
            and mask[3:10,:2].mean()>.72 and mask[3:10,-2:].mean()>.72
            and mask[3:10,3:7].mean()<.12)


def _identity(im,reader,x,y):
    """An ATK without co-located artwork and DEF is not a named body."""
    view=cv2.GaussianBlur(np.asarray(im.crop((x-38,y-78,x+34,y-8))),(7,7),2)
    scores=[]
    for name,art in FEATURES.items():
        w=44 if name=='brave' else 54
        sample=cv2.resize(np.asarray(art,dtype=np.uint8),(w,w),interpolation=cv2.INTER_CUBIC)
        match=cv2.matchTemplate(view,sample[9:-9,9:-9],cv2.TM_CCOEFF_NORMED)
        _,score,_,(dx,dy)=cv2.minMaxLoc(match)
        scores.append((score,name,dx,dy))
    scores.sort(reverse=True)
    score,name,dx,dy=scores[0]
    tx,ty=(25,22) if name=='brave' else (20,16)
    if (score<.75 or score-scores[1][0]<.10 or abs(dx-tx-(x-813)//22)>3
            or abs(dy-ty)>3):return None
    defense={'brave':'2000','mole':'300','alias':'1300','gardna':'1300'}
    if name in defense and vision.line(im,reader,(x-42,y+9,x+42,y+33),.8)==defense[name]:
        return name


def _transition(im):
    # Spell trail over the lower field: veto, not evidence of settlement.
    tile=np.asarray(im.crop((875,638,921,651)),dtype=np.int16)
    red,g,b=tile.transpose(2,0,1)
    return (tile.min(axis=2)>208).mean()>.08 and ((b>160)&(g>150)&(b-red>22)).mean()>.10


def read_view(im,reader,duel,revision,road=None,*,begin=True,hand=None):
    """No stitching neighbouring menus, no inventory or ready flag from OCR."""
    if begin:reader.begin_frame()
    if im.size!=(1626,971) or im.mode!='RGB':return View(Stamp(duel,0,revision),'unknown')
    turn=re.fullmatch(r'回合([0-9]+)',vision.line(im,reader,(973,61,1050,103),.80))
    stamp=Stamp(duel,int(turn[1]) if turn else 0,revision)
    title=vision.line(im,reader,(482,538,881,570),.59)
    if '连锁' in title:return View(stamp,'chain')
    if '选择' in title or not board_exposed(im,.58):
        return View(stamp,'selection')
    if (not turn or vision.line(im,reader,(921,101,1067,127),.90)!='你行动步骤'
            or not vision.phase_visible(im) or vision.large_card(im)):
        return View(stamp,'unknown')
    phase='settling' if _transition(im) else 'own_main'
    # Sightings expire each frame unless an upstream ledger supplies a
    # verified match. A repeated name in hand/GY does not confer identity.
    prefix=f'{duel}:{stamp.turn}:{revision}'
    cards=[]
    for power,(x,y) in vision.field_stats(im,reader):
        slot=y*im.width+x
        cards.append(Card(f'{prefix}:field:{slot}','field',slot,_identity(im,reader,x,y),power))
    for name,(u,_) in (vision.card_matches(im,True) if hand is None else hand):
        slot=round(u*im.width)
        cards.append(Card(f'{prefix}:hand:{slot}','hand',slot,name))
    atk=list(vision.field_stats(im,reader,True))
    if (813,329) not in {pos for _,pos in atk} and _zero_at_centre(im,reader):
        atk.append((0,(813,329)))
    defenders=list(vision.enemy_defenders(im,reader,atk))
    enemies=tuple(Foe(power) for power,_ in atk)+tuple(Foe(p,defense=True) for p,_ in defenders)
    empty=empty_lanes(im,road)
    occupied={pos for _,pos in atk+defenders}
    known=all(empty[i] != ((x,329 if i<3 else 425) in occupied)
              for i,(x,y) in enumerate(_LANES[:5]))
    clear=False if vision.enemy_backrow_visible(im) else True if all(empty[5:]) else None
    return View(stamp,phase,tuple(cards),life=vision.opponent_lp(im,reader),enemies=enemies,
                enemy_lanes_known=known,clear_backrow=clear)


def recent_click(log,duel_index,before):
    """Diagnostic context only. A logged click has no authority to commit."""
    latest=None
    in_duel=False
    for line in log:
        try:time=datetime.strptime(line[:23],'%Y-%m-%d %H:%M:%S,%f')
        except ValueError:continue
        if time>=before:break
        game=re.search(r'第\s*(\d+)\s*场：',line)
        if game:
            in_duel=int(game[1])==duel_index
            latest=None
        match=re.search(r' click (.+?) at \(',line)
        if in_duel and match:latest=match[1]
    return latest


def main():
    from duel_assist import OCRReader
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('frames',type=Path,nargs='+')
    p.add_argument('--road-reference',type=Path)
    p.add_argument('--log',type=Path)
    args=p.parse_args()
    road=Image.open(args.road_reference).convert('RGB') if args.road_reference else None
    reader=OCRReader()
    for path in args.frames:
        who=path.name.split('-')[0]
        snapshot=path.stat()
        view=read_view(Image.open(path).convert('RGB'),reader,
                       f'{path.parent.name}/{who}',snapshot.st_mtime_ns,road)
        agent=Shadow()
        agent.observe(view)
        print(f'{path.name} T{view.stamp.turn} {agent.advise(view.stamp)}')
        if args.log and who.isdigit() and args.log.resolve().parent==path.resolve().parent:
            with args.log.open(encoding='utf-8-sig') as log:
                click=recent_click(log,int(who),datetime.fromtimestamp(snapshot.st_mtime))
                if click:print(f'  先前点击（非结算证据）：{click}')


if __name__=='__main__':main()
