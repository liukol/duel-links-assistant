"""Character Deck Duel. Only visual input, never uses PvE helpers."""
import json
import logging
import os
import re
import time
import unicodedata
from functools import lru_cache
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from game_vision import crop, text_target


LIMIT = 30


def day_key(now=None):
    # Local scheduling boundary only. The reward screen remains authoritative.
    local = datetime.fromtimestamp(now,timezone(timedelta(hours=8))) if now is not None else datetime.now(timezone(timedelta(hours=8)))
    return (local-timedelta(hours=13)).date().isoformat()


def daily(root):
    try:
        data=json.loads((Path(root)/'orb_daily.json').read_text('utf8'))
        if isinstance(data,dict) and data.get('day')==day_key() and type(data.get('remaining')) is int and 0<=data['remaining']<=LIMIT:
            return data
    except (OSError,ValueError):
        pass
    return {}


def save_daily(root, remaining):
    if type(remaining) is not int or not 0<=remaining<=LIMIT:
        raise ValueError('敬意宝珠额度无效')
    path=Path(root)/'orb_daily.json'
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(day=day_key(),remaining=remaining,at=time.time())),encoding='utf8')
    tmp.replace(path)


def compact(text):
    return ''.join(unicodedata.normalize('NFKC',text).split())


def parse_remaining(text):
    label=compact(text)
    if '兑换' in label or '每日最多' in label:return None
    values=re.findall(r'(?:今日|今天|当日)(?:还可(?:以)?获得|剩余可获得|剩余)(?:最多)?[:：]?(\d{1,2})个?敬意宝珠',label)
    if len(values)==1 and int(values[0])<=LIMIT:return int(values[0])
    if re.search(r'今日(?:已获得|获得的)敬意宝珠(?:数量)?已达(?:到)?上限',label):return 0
    return None


def read_remaining(frame,reader):
    footer=crop(frame,(.38,.83,.62,.92))
    for scale in (2,3):
        value=parse_remaining(reader.text(footer.resize((footer.width*scale,footer.height*scale))))
        if value is not None:return value
    return None


def line(frame,reader,rect,minimum=.82):
    # Rectangles are on the existing normalized 1626 x 971 client canvas.
    result=reader.recognize(frame.crop(rect),line=True)
    if result and len(result)==1 and result[0][1]>=minimum:
        return compact(result[0][0])
    return ''


def region(frame,reader,rect):
    offset=np.array(rect[:2])
    return [(np.array(box)+offset,compact(s),score) for box,s,score in reader.boxes(frame.crop(rect)) if score>=.63]


def location(box,frame):
    return tuple(np.mean(box,axis=0)/np.array(frame.size))


def navigation(frame,reader):
    if '角色卡组对战详情' in line(frame,reader,(562,900,818,949)):
        if ('游城十代' not in line(frame,reader,(534,588,757,660))
                and '十代卡组' not in line(frame,reader,(978,233,1069,270),.76)):
            return 'character',None
        if line(frame,reader,(775,757,851,796),.6)=='决斗' and '敬意宝珠' in line(frame,reader,(932,774,1141,822)):
            return 'match',(.5,.801)
        return 'wait',None
    if '卡组编辑器' in line(frame,reader,(694,899,927,950)) and 'PVP' in line(frame,reader,(476,89,533,128)).upper():
        for box,s,conf in region(frame,reader,(480,135,885,871)):
            if re.search(r'角[色巴]?卡[组细組]对',s):
                x,y=location(box,frame)
                if .178<y<.85:return 'banner',(x,y)
        return 'scroll',(.49,.72)
    if '竞技场' in line(frame,reader,(652,932,805,958),.68):
        return 'arena',(.447,.959)
    return 'wait',None


def px(x,y):
    return (x/1626,y/971)


def blue_ratio(frame,rect):
    a=np.asarray(frame.crop(rect),dtype=np.int16)
    return ((a[:,:,2]-a[:,:,0])>39).mean()


def hand_card_surface(frame,x,y):
    """A recognised hand illustration must sit above the bright card text panel."""
    # In a fanned hand the text panel is ~40 px below the matched art
    # and tilts back towards the centre of the hand ROI (x=774). The
    # outermost cards may expose only the last four rows above y=958.
    panel_x=x+round((774-x)/20)
    top=max(925,y+30)
    if top+4>958:return False
    tile=np.asarray(frame.crop((panel_x-12,top,panel_x+13,958)),dtype=np.int16)
    r,g,b=tile.transpose(2,0,1)
    light=(r>=142)&(g>=139)&(b>=118)&(r+28>=b)
    rows=light.mean(axis=1)>.24
    if rows.sum()>=4:return True
    # A tilted corner can clip the fourth row. Require four consecutive
    # rows in the inner strip AND three across the full strip at the edge.
    return (abs(panel_x-x)>=5 and rows[-3:].all() and
            (light[-4:,5:-5].mean(axis=1)>.24).all())


def _frame_color(frame,name,rect):
    # The title and side frame are outside the illustration we matched.
    r,g,b=np.asarray(frame.crop(rect),dtype=np.int16).transpose(2,0,1)
    if name=='trap':return ((r>g+45)&(b>g+25)).mean()
    if name in ('neos','gardna','alias','mole'):return ((r>b+45)&(g>b+20)).mean()
    return ((g>r+45)&(b>r+25)).mean()


def _spell_header_surface(frame,name,x,y):
    # The pale pavement can match Contact's artwork AND pass the pale lower
    # text-panel check. The teal printed header is a second physical cue,
    # outside the art score and at the matched card's own tilt/height.
    return _frame_color(frame,name,(x-13,y-60,x+14,y-42))>=.28


def _complete_six_card_fan(frame,view,patterns,picks):
    """Only fill gaps in a six-slot fan confirmed by ordinary panel-checked hits."""
    import cv2
    if len(patterns)<2 or not 3<=len(picks)<6:return picks
    # The visible left artwork centres follow a 47 px pitch on a shallow arc.
    slots=[(774+47*i,902+round(1.7*i*i)) for i in range(-3,3)]
    placed={}
    for name,x,y in picks:
        if x>880:x-=20  # Uncovered last card can match at its full-art centre.
        i=round((x-slots[0][0])/47)
        if not 0<=i<6 or i in placed:return picks
        sx,sy=slots[i]
        if abs(x-sx)>5 or abs(y-sy)>7:return picks
        if _frame_color(frame,name,(x-12,y-60,x+12,y-47))<.50:return picks
        placed[i]=(name,x,y)
    if max(placed)-min(placed)<3:return picks

    independent=[]
    for i,(sx,sy) in enumerate(slots):
        if i in placed:continue
        # Use complementary strips: one may be occluded or nearly featureless.
        # Search only +/-5 px horizontally, +/-7 vertically in the empty slot.
        ranked=[]
        for name,pattern in patterns.items():
            best=(-1,0,0)
            for a,b in ((4,23),(22,39)):
                x0,y0=sx-589-19+a-5,sy-852-27-7
                roi=view[y0:y0+55+14,x0:x0+b-a+10]
                scores=cv2.matchTemplate(roi,pattern[12:67,a:b],cv2.TM_CCOEFF_NORMED)
                _,score,_,(dx,dy)=cv2.minMaxLoc(scores)
                best=max(best,(score,sx+dx-5,sy+dy-7))
            ranked.append((*best,name))
        ranked.sort(reverse=True)
        score,x,y,name=ranked[0]
        margin=score-ranked[1][0]
        if score<.75 or margin<.06:continue
        title=_frame_color(frame,name,(x-12,y-60,x+12,y-47))
        if title<.50:continue
        panel=hand_card_surface(frame,x,y)
        # Only the outer left text box can fall entirely below the viewport.
        side=_frame_color(frame,name,(x-27,y-20,x-21,y+20)) if not panel and i==0 else 0
        if panel or (y>=915 and side>=.30):
            placed[i]=(name,x,y)
        # A blurred neighbour must not veto an independently verified card.
        # Count only the original full-panel anchors; never bootstrap from strips.
        if (len(picks)>=4 and score>=.85 and margin>=.15 and title>=.75
                and abs(x-sx)<=4 and abs(y-sy)<=4 and (panel or side>=.45)):
            independent.append((name,x,y))
    if len(placed)==6:return list(placed.values())
    return picks+independent if independent else picks


def card_matches(frame,hand=False,*,extra=False):
    import cv2
    from jaden_features import FEATURES
    if extra:
        from jaden_extra import BASE, EXTRA_ART
        # Only named base portraits have independent client detail captures.
        # A legacy generic match must not mask a verified portrait in this grid.
        FEATURES={k:v for k,v in {**FEATURES,**EXTRA_ART}.items() if k in BASE}
    x0,y0,x1,y1=(589,852,959,958) if hand else (505,590,1120,813)
    view=cv2.GaussianBlur(np.asarray(frame.crop((x0,y0,x1,y1))),(7,7),2)
    size=79 if hand else 54
    found=[]
    patterns={}
    for name,colors in FEATURES.items():
        if hand and name not in ('fusion','gardna','alias','mole','neos','trap','cyclone','book','instant','poly'):continue
        pattern=cv2.resize(np.asarray(colors,dtype=np.uint8),(size,size),interpolation=cv2.INTER_CUBIC)
        sample=pattern[size//6:-size//6,size//6:-size//6]
        scores=cv2.matchTemplate(view,sample,cv2.TM_CCOEFF_NORMED)
        for _ in range(4):
            _,score,_,(x,y)=cv2.minMaxLoc(scores)
            if score<(.64 if hand else .73):break
            scores[max(0,y-43):y+44,max(0,x-43):x+44]=-1
            x+=x0+sample.shape[1]//2
            y+=y0+sample.shape[0]//2
            if hand:
                if not 889<=y<=929:continue
            elif (abs(y-638)>9 and abs(y-757)>9) or min(abs(x-mid) for mid in (545,652,759,866,973,1080))>14:continue
            found.append((score,name,x,y))
        if hand:
            patterns[name]=pattern
            # With six cards only the left portion of each illustration is visible.
            # On the right of a five-card fan the adjacent card covers
            # the last two columns of Raigeki Break's visible artwork.
            left=pattern[12:-12,5:37] if name=='trap' else pattern[12:-12,4:39]
            scores=cv2.matchTemplate(view,left,cv2.TM_CCOEFF_NORMED)
            for _ in range(3):
                _,score,_,(x,y)=cv2.minMaxLoc(scores)
                if score<.75:break
                scores[:,max(0,x-42):x+43]=-1
                if 889<=y+y0+27<=929:found.append((score-.09,name,x+x0+15,y+y0+27))
    picks=[]
    for _,name,x,y in sorted(found,reverse=True):
        if hand and not hand_card_surface(frame,x,y):continue
        if hand and name=='instant' and not _spell_header_surface(frame,name,x,y):continue
        if not any(abs(x-u)<(40 if hand else 51) and abs(y-v)<50 for _,u,v in picks):
            picks.append((name,x,y))
    if hand:picks=_complete_six_card_fan(frame,view,patterns,picks)
    return [(k,px(x,y)) for k,x,y in sorted(picks,key=lambda v:v[1])]


def _level_seven_slot(frame,reader,pos):
    # Snap descriptor jitter to this portrait's own level digit. Several level
    # nine additions can precede base cards; never infer identity by column.
    x,y=round(pos[0]*1626),round(pos[1]*971)
    sx=545+107*round((x-545)/107)
    sy=638 if y<698 else 757
    return (545<=sx<=1080 and abs(x-sx)<=3 and abs(y-sy)<=3
            and line(frame,reader,(sx+3,sy-55,sx+20,sy-32),.90)=='7')


# Artwork sample from the verified Miracle Fusion choice; scoped to this modal,
# never added to the general card/hand recognition rules.
_DIVINE_SAMPLE = 'c-jrmSyK`L007`$(OWM))YLRJHBIAm*x`X?*)f(HAt?fJtRSqd3!>ataxBXREU>_`-1jAH3>1hRW>%w_HNExFQ$Hf#zn5=KGcIPG6HJ|1m5rzc7lP<~{k2195ILN}&?||Qd3sGd2|mBhpEzY!-hH_`LFor=^8Q8Omg4zEiD1|O-BALA5;@PTe(KSWLBf86>OL$UQ1Sa>#$f~+D%B91o=u>fEcyV^KU|zUw=jKna+W{GJ~StB>!XtAi4M35i$}<$F5gYpc4(8Cd;Hju;k%<NR+~<GIf>kX;29ls8&h3YDS0Nh_xOpU0xo0oX9xfGHBZUoA=xbRk`Q?2&$SEop#siDt*n?I+>B1yEub_0dKr2|`b4?-Qjk!DJoE8@%&cL0Dcpz`{2qx$Dxem44&iKx<b_g6SG*|}Jtk0*MZ<cjoz^Z-si5&?aLkA}%)yGzB2^oVJyXPO^_q+`c*KYJ5Ql026f*!m!>nNgyqlaSeMMJ4oz)>OjSmxAUT`pQ)d0^sZCr<CZau==iZMX$c@ckrGkt^i?5a#W;#Ob(vt<f+<x8?rEj-5OT!SS;I^_d}d~_rKq8MN;01P(s3J8o%KfZA24-4If!-sIIloSw*q@r>qJcXK=xggK~3QR?m2Gu<QyU%7~5zbkcm6MMtf_~YLk4Pabg;$|WQf+bBF+{fA)aRp%;edk9DT*nXn*cj4Z@X^KQmRa1DMLuA1>+hXUc(R#8V$$1rPvaIiBbvm8`{3na`#&3?sm9ach;&%C96)6Fp&(o6YE%_=AtTStl-5K%PA$@^mJ(Fm-qfo)AjBx_NIXqvzl~NfxDqZy;JV(!FnfIY}Y<~vDsIuDQ%8gri+fxoBpky|KMA`SwpB0oGJOT?;FV`oon?>9um*gN^hI#PB}s+8f~&svVY%6fBHcF{<Xfn*J|%}iLEZRQOJL+r7PudzFwxwc!ezNbppNW&cDB(_cspqiwD2j{{gp!o~!'
def divine_fusion_slot(frame):
    if frame.size!=(1626,971):
        return None
    import base64,zlib
    from PIL import Image
    ref=np.frombuffer(zlib.decompress(base64.b85decode(_DIVINE_SAMPLE)),dtype=np.uint8).astype(float)
    sample=np.asarray(frame.crop((523,614,572,660)).resize((16,16),Image.Resampling.LANCZOS),dtype=float).ravel()
    score=float(np.dot(ref-ref.mean(),sample-sample.mean())/
                max(1.,np.linalg.norm(ref-ref.mean())*np.linalg.norm(sample-sample.mean())))
    if score<.975 or np.abs(ref-sample).mean()>11:
        return None
    # Adjacent options show bright monster stars on their card top. Don't use
    # the exception with an ambiguous multi-card menu.
    for x in (652,759,866,973,1080):
        a=np.asarray(frame.crop((x-25,589,x+23,608)),dtype=np.int16)
        red,green,blue=a[:,:,:3].transpose(2,0,1)
        if ((red>190)&(green>135)&(red-blue>80)&(green-blue>65)).sum()>55:
            return None
    return px(545,639)


def phase_visible(frame):
    a=np.array(frame.crop((1087,603,1130,645)),dtype=float)
    r,g,b=a.transpose(2,0,1)
    # Attack flashes can be blue and white but lack the dark arrow outline.
    return (((b-r>44)&(g>85)).mean()>.24 and (np.minimum(r,g)>190).mean()>.06
            and (a.max(axis=2)<180).mean()>.10)


def phase_button(frame, turn, battle):
    def magenta_button(y):
        arr=np.asarray(frame.crop((981,y-40,1148,y+40)),dtype=float)
        r,g,b=arr[:,:,:3].transpose(2,0,1)
        return ((r>97)&(r>1.6*g)&(b>1.4*g)).mean()>.105 and (r>225).mean()>.019
    if magenta_button(470):
        return ((.658,.49),'结束回合') if battle or turn==1 else ((.666,.668),'进入战斗阶段')
    if magenta_button(611):return (.658,.64),'结束回合'
    if phase_visible(frame):return (.682,.647),'打开阶段菜单'
    return None


def _sloped_slot(gold,x,y):
    # Perspective smears a thick rail across several columns. Require BOTH
    # rails on the same rows, a clear interior and two horizontal end caps.
    rows=gold[y-40:y+40]
    left=rows[:,x-47:x-22].sum(axis=1)
    right=rows[:,x+22:x+47].sum(axis=1)
    clear=rows[:,x-19:x+19].mean(axis=1)<.15
    if ((left>=4)&(right>=4)&clear).mean()<.75:return False
    for cap in (gold[y-63:y-41,x-24:x+24],gold[y+41:y+63,x-24:x+24]):
        if (cap.mean(axis=1)>.75).sum()<3:return False
    return True


def placement(frame,reader):
    # Search for both actual highlight rails in one fixed slot. A bright or
    # warm mat changes the total gold area; it does not choose a destination.
    pixels=np.asarray(frame.crop((640,398,986,751)),dtype=np.int16)
    r,g,b=pixels.transpose(2,0,1)
    board=(r>203)&(g>188)&(b<r-31)
    gold=board[447-398:742-398,652-640:976-640]  # original straight-rail ROI
    choices=[]
    for y in (566,680,466):
        for x in (813,709,917):
            if y==466 and x==813:continue
            row=gold[max(0,y-447-40):y-447+40]
            lx=x-652-45;rx=x-652+26
            left=row[:,lx:x-652-26]
            right=row[:,rx:x-652+45]
            l=left.mean(axis=0).argmax()
            rc=right.mean(axis=0).argmax()
            pair=left[:,l]&right[:,rc]
            if (pair.mean()>.68 and abs((rx+rc)-(lx+l)-78)<=12
                    and min(np.abs(np.diff(left.astype(np.int8),axis=1)).mean(axis=0).max(),
                            np.abs(np.diff(right.astype(np.int8),axis=1)).mean(axis=0).max())>.60):
                choices.append((x,y))
    # Keep the existing destination if a straight slot was verified. An
    # outlined slot needs at least 60*8 side pixels and 6*37 cap pixels.
    sloped=not choices
    if sloped:
        if frame.size!=(1626,971) or board.sum()<702:return False
        choices=[(x,y) for y in (566,680,466) for x in (813,709,917)
                 if (x,y)!=(813,466) and _sloped_slot(board,x-640,y-398)]
        if not choices:return False
    msg=line(frame,reader,(625,300,1000,339),.55)
    if '选择' not in msg or '状态' not in msg:return False
    if sloped and not re.fullmatch('选择.{1,35}的状态[。.]?',msg):return False
    return px(*choices[0]),'选择高亮空位'


def field_stats(frame,reader,enemy=False):
    # Enemy ATK appears above a card, including in the two shared zones.
    lanes=[(714,329),(813,329),(912,329),(714,425),(912,425)] if enemy else [
        (x,y) for y in (508,607) for x in (714,813,912)]
    for x,y in lanes:
        text=line(frame,reader,(x-48,y-12,x+48,y+12),.60)
        text=re.sub(r'(?<=\d)[.:·](?=\d)','',text)
        value=re.fullmatch(r'[AR]TK-?([0-9SO]{1,5})',text)
        if value and any(d.isdigit() for d in value[1]):
            yield int(value[1].replace('O','0').replace('S','5')),(x,y)
            continue
        # Sharp Shark's shared-slot ATK reads ATK.2800 in the normal crop.
        # Do not relax DEF, unlabeled readings, own zones or the normal crop:
        # require high confidence and the *same* digits in a shifted crop.
        if enemy and y==425 and reader is not None:
            dotted=re.fullmatch(r'ATK[.:·]([0-9]{1,5})',text)
            if (dotted and line(frame,reader,(x-48,413,x+48,437),.85)==text
                    and line(frame,reader,(x-49,409,x+48,433),.93)==f'ATK{dotted[1]}'):
                yield int(dotted[1]),(x,y)


def _shared_attack_art(frame,pos):
    # The attack detail window hides the numbers, but ends above this card
    # strip. This fingerprint can keep a veto alive, never pick a target.
    x,y=pos
    return np.asarray(frame.crop((x-21,y+61,x+24,y+86)).convert('L'),dtype=np.float32)


def _remember_shared_attacks(frame,stats,memory):
    for atk,pos in stats:
        if pos[1]==425:
            art=_shared_attack_art(frame,pos)
            if art.std()>22:
                memory[pos]=(atk,art)


def _lost_shared_attack(frame,power,preferred,stats,memory):
    """A fresh read supersedes the same-slot veto from this turn."""
    if frame is None or power<=0:return False
    if preferred is not None and preferred[1]!=425:return False
    visible={pos:atk for atk,pos in stats}
    for pos,(atk,old) in memory.items():
        if pos in visible:continue
        art=_shared_attack_art(frame,pos)
        if art.std()>22 and np.corrcoef(old.ravel(),art.ravel())[0,1]>=.985:
            visible[pos]=atk
    if preferred is not None:return visible.get(preferred,-1)>=power
    return any(pos[1]==425 for pos in visible) and all(atk>=power for atk in visible.values())


def enemy_defenders(frame,reader,attackers):
    """Face-up defense has an explicit DEF label; the upper ATK is bare digits."""
    if frame is None or reader is None:return
    attack_lanes={pos for _,pos in attackers}
    for x,y in ((714,329),(813,329),(912,329),(714,425),(912,425)):
        if (x,y) in attack_lanes:continue
        shown=line(frame,reader,(x-47,y-10,x+47,y+10),.68)
        if not re.fullmatch(r'[0-9SO]{1,5}',shown) or not any(d.isdigit() for d in shown):
            continue
        defense=line(frame,reader,(x-47,y+10,x+47,y+30),.65)
        value=re.fullmatch(r'DEF-?([0-9SO]{1,5})',defense)
        if value and any(d.isdigit() for d in value[1]):
            yield int(value[1].replace('O','0').replace('S','5')),(x,y)


def opponent_lp(frame,reader):
    # The upper left LP counter is printed on a sloping banner.
    panel=frame.crop((474,112,621,206)).rotate(-16,expand=True).crop((28,38,153,90))
    value=line(panel,reader,(0,0,125,52),.93)
    if re.fullmatch(r'[1-9][0-9]{0,4}',value):
        return int(value)


def verified_duel_outcome(frame,reader,text=''):
    """Interpret the result title, not the presence of a replay button."""
    outcomes=('你赢了','你输了','平局结束')
    hits=[outcome for outcome in outcomes if outcome in text]
    if len(hits)==1:return hits[0]
    if hits or frame is None or reader is None or frame.size!=(1626,971):return ''
    # The headline animates high above the old (452:593) crop. Run only
    # after the caller found a result footer; avoid generic '好' on dialogs.
    headline=line(frame,reader,(646,306,982,437),.90)
    return headline if headline in outcomes else ''


def board_load(frame):
    """Legacy potential blocker count, not proof of either empty or occupied."""
    import cv2
    from jaden_lane_evidence import empty_at

    def may_be_occupied(x,y,top):
        # A noisy printed floor can look like card art. Only geometry that
        # positively establishes an empty slot can rule out that false alarm.
        if empty_at(frame,x,top):return False
        tile=np.asarray(frame.crop((x-27,y-28,x+27,y+28)))
        return cv2.Canny(tile,60,130).mean()>27
    return (sum(may_be_occupied(x,379,334) for x in (714,813,912)),
            any(may_be_occupied(x,278,243) for x in (719,813,906)))


def _empty_monster_outline(frame,x,top):
    """Require the pale top and both rails of an empty zone, not just low texture."""
    from jaden_lane_evidence import empty_at
    if empty_at(frame,x,top):return True
    # The old neutral outline remains an independent positive signal; a bare
    # color patch, or merely not seeing a card, cannot pass either version.
    # Broken pavement behind an empty zone can have more edges than a card.
    # A horizontal set card leaves the top intact, but covers the rails and centre.
    tile=np.asarray(frame.crop((x-38,top-5,x+38,top+76)),dtype=np.int16)
    light=tile.mean(axis=2)
    pale=(np.ptp(tile,axis=2)<28)&(light>110)&(light<225)
    rim=pale[2:-2]&(light[2:-2]>np.maximum(light[4:],light[:-4])+15)
    if rim[2:5,14:62].mean(axis=1).max()<.75:return False
    rails=pale[:,2:-2]&(light[:,2:-2]>(light[:,4:]+light[:,:-4])/2+15)
    for side in (rails[12:76,2:11],rails[12:76,-11:-2]):
        if side.any(axis=1).mean()<.30:return False
    centre=tile[23:73,14:62]
    peak=centre.max(axis=2)
    ink=(peak<45)|(peak>230)|(peak-centre.min(axis=2)>75)
    return bool(ink.mean()<.25 and (peak<45).mean()<.06)


def _clear_except(frame,occupied):
    # Check the three main zones AND both shared zones. Never infer from
    # monster-zone outlines that the backrow is empty or a lethal is safe.
    zones=((714,329),(813,329),(912,329),(714,425),(912,425))
    if occupied is not None and occupied not in zones:return False
    return all(_empty_monster_outline(frame,x,334 if label==329 else 424)
               for x,label in zones if (x,label)!=occupied)


def _half_mole(frame,reader,own,enemies):
    """Inspect one halved Grand Mole only with a single, fully visible blocker."""
    if frame is None or reader is None or len(enemies)!=1 or enemies[0][0]<1900:return None
    candidates=[unit for unit in own if unit[0]==450 and unit[1][1]==607]
    if len(candidates)!=1:return None
    _,(x,y)=candidates[0]
    if line(frame,reader,(x-48,y+10,x+48,y+32),.80)!='150':return None
    import cv2
    from jaden_features import FEATURES
    # A 450/150 readout alone is not an identity. Require centred, distinctive
    # field artwork at the same lane before even opening the attack menu.
    view=cv2.GaussianBlur(np.asarray(frame.crop((x-31,y-76,x+31,y-12))),(5,5),1.5)
    scores={}
    for name,colors in FEATURES.items():
        art=cv2.resize(np.asarray(colors,dtype=np.uint8),(52,52),interpolation=cv2.INTER_CUBIC)
        result=cv2.matchTemplate(view,art[7:-7,7:-7],cv2.TM_CCOEFF_NORMED)
        _,score,_,(dx,dy)=cv2.minMaxLoc(result)
        if name=='mole' and (abs(dx-12)>5 or abs(dy-14)>5):return None
        scores[name]=score
    mole=scores.pop('mole')
    if mole<.80 or mole-max(scores.values())<.12:return None
    if any(enemy_defenders(frame,reader,enemies)):return None
    if _clear_except(frame,enemies[0][1]):return candidates[0]
    return None


def _half_mole_menu(frame,reader):
    # The on-device OCR can omit 鼹. Never accept a fuzzy name alone:
    # verify both current stats and the actual return-to-hand effect.
    return (line(frame,reader,(584,232,980,268),.80) in ('新空间人大地鼹鼠','新空间人大地鼠')
            and line(frame,reader,(752,266,882,306),.80)=='ATK/450'
            and line(frame,reader,(899,266,1022,306),.80)=='DEF/150'
            and '对手怪兽和此卡放回持有者的手牌' in line(frame,reader,(584,355,1036,382),.80))


def enough_damage(powers,life,blockers,backrow):
    if not life or not powers:return False
    # Budget the strongest attacks for blockers, plus one for a possible trap.
    free=sorted(powers,reverse=True)[blockers+int(backrow):]
    return sum(free)>=life


def attack_plan(allies,enemies,life=None):
    """First attack and best visible outcome: removed monsters, LP damage.

    Only face-up attack-position observations belong in enemies. A strict
    power edge avoids mutual destruction. Replan after every actual attack.
    """
    allies=tuple(sorted(allies))
    enemies=tuple(sorted(enemies))

    def rank(result):
        removed,damage,win_at=result
        return (bool(win_at),-win_at if win_at else removed,damage)

    @lru_cache(None)
    def search(ours,theirs,left):
        if not ours:return (0,0,0),None
        if not theirs:
            direct=0
            for attacks,(p,_) in enumerate(reversed(ours),1):
                direct+=p
                if left is not None and direct>=left:
                    return (0,direct,attacks),(ours[-1],None)
            return (0,direct,0),(ours[-1],None)
        best,move=(0,0,0),None
        for i,ally in enumerate(ours):
            for j,enemy in enumerate(theirs):
                if ally[0]<=enemy[0]:continue
                dealt=ally[0]-enemy[0]
                if left is not None and dealt>=left:
                    candidate=(1,dealt,1)
                else:
                    rem=None if left is None else left-dealt
                    (removed,damage,win_at),_=search(ours[:i]+ours[i+1:],theirs[:j]+theirs[j+1:],rem)
                    candidate=(removed+1,damage+dealt,win_at+1 if win_at else 0)
                if rank(candidate)>rank(best):
                    best,move=candidate,(ally,enemy[1])
        return best,move

    (removed,damage,_),move=search(allies,enemies,life)
    return (removed,damage),move


def named_response_order(prompt):
    # Recognise an explicitly named threat, never a hidden card or a player name.
    prompt=compact(prompt).casefold()
    multi=('嵌合狂暴龙','嵌合狂暴龍','嵌合暴走龙','嵌合暴走龍',
           '电子双生龙','電子雙生龍','电子双头龙','電子雙頭龍',
           'chimeratechrampagedragon','cybertwindragon')
    if any(name in prompt for name in multi):
        return ('trap','gardna')  # one negated attack doesn't remove the threat
    return ('gardna','trap')


def setup_backrow(hand,tried,trap_set,*,opening,slots_left=2,save_book=False):
    """Return set candidates in order, budgeting a card for a live Raigeki Break."""
    counts={name:hand.count(name) for name in set(hand)}
    total=len(hand)
    reserve=min(2,int(trap_set))
    order=[]
    if 'trap' not in tried and not trap_set and counts.get('trap',0) and total>=2:
        # If the only cost is a one-card response or our sole starter, keep it.
        other=[name for name in hand]
        other.remove('trap')
        expendable=any(name not in ('book','cyclone','fusion','instant','poly') for name in other)
        mixed=not opening or expendable or (len(other)>1 and len(set(other))<len(other))
        if mixed and slots_left>0:
            order.append(('set','trap'))
            total-=1
            reserve=1
            slots_left-=1
    elif ('trap' not in tried and reserve==1 and counts.get('trap',0)
          and slots_left>0 and safe_break_costs(hand)>=2):
        order.append(('set','trap'))
        total-=1
        reserve=2
        slots_left-=1
    if opening or save_book:
        for name in (('book','cyclone') if opening else ('book',)):
            if slots_left>0 and name not in tried and counts.get(name,0) and total>reserve:
                order.append(('set',name))
                slots_left-=1
                total-=1
    return order


def safe_break_costs(hand):
    # Gardna gains a graveyard use; only spare copies of starters count.
    protected={'fusion','instant','poly','book','cyclone','mole','trap','neos'}
    return (sum(1 for name in hand if name in {'gardna','alias'})
            +sum(max(0, hand.count(name)-1) for name in protected-{'trap','mole'}))


def _bright_backrow_slot(frame,occupied):
    """Bloom can turn yellow caps nearly white, but not the whole outline."""
    candidates=[]
    for x in (813,709,917):
        if x in occupied:continue
        tile=np.asarray(frame.crop((x-47,617,x+47,743)),dtype=np.int16)
        r,g,b=tile.transpose(2,0,1)
        bright=(r>231)&(g>226)&(b<=r)&(b<=g+2)
        # A white dialogue box, text, or glare alone is never a highlight.
        yellow=(bright&(b+10<np.minimum(r,g)))[23:103]
        paired=(yellow[:,:25].sum(axis=1)>=6)&(yellow[:,-25:].sum(axis=1)>=6)
        if paired.mean()<.85:continue
        caps=min((part[:,23:71].mean(axis=1)>.75).sum()
                 for part in (bright[:22],bright[-22:]))
        if caps<8:continue  # ATK/DEF lettering can cover the middle cap.
        # Reject card backs, face-up artwork, lettering and filled white tiles.
        core=tile[25:101,27:67]
        edges=(np.abs(np.diff(core.mean(axis=2),axis=1))>25).mean()
        if (edges>.04 or (np.ptp(core,axis=2)>65).mean()>.08
                or (core.max(axis=2)<75).mean()>.04
                or bright[25:101,27:67].mean()>.10):continue
        candidates.append((caps,paired.mean(),-edges,x))
    if candidates:return max(candidates)[-1]


def _neos_floor(frame,x,y):
    return np.asarray(frame.crop((x-18,y-35,x+18,y+35)),dtype=np.int16)


def _raised_portrait(frame,name,point,*,rear_pair=False):
    # Same card, same column and a genuine rise after its command.
    matches=[key for key,(u,v) in card_matches(frame,True)
             if abs(u-point[0])*1626<=10 and 8<=(point[1]-v)*971<=26]
    if name=='poly':return (not matches or matches==[name]) and _raised_poly(frame,point)
    if matches:return matches==[name]
    if (name=='instant' or (name=='book' and rear_pair)) and frame.size==(1626,971):
        # A raised print can cross the ordinary hand ROI's top cutoff.
        # Reuse the artwork, printed header and text-panel checks
        # at two heights. Both must identify the same lifted print in the
        # bound column after mapping back to the original canvas.
        bound_x,bound_y=round(point[0]*1626),round(point[1]*971)
        seen=[]
        for pad in (12,16):
            lifted=frame.crop((0,-pad,1626,971-pad))
            hit=[(k,round(u*1626),round(v*971)-pad)
                 for k,(u,v) in card_matches(lifted,True)
                 if abs(round(u*1626)-bound_x)<=6 and 12<=bound_y-round(v*971)+pad<=24]
            if len(hit)!=1 or hit[0][0]!=name:return False
            seen.append(hit[0][1:])
        (x,y),(u,v)=seen
        return max(abs(x-u),abs(y-v))<=2 and _spell_header_surface(frame,name,x,y)
    if name!='gardna':return False
    # On a five-card fan only the enlarged left strip of Gardna is exposed.
    # Limit this re-read to the already bound card, not the hand matcher.
    import cv2
    from jaden_features import FEATURES
    x,y=round(point[0]*1626),round(point[1]*971)
    view=cv2.GaussianBlur(np.asarray(frame.crop((x-38,y-60,x+38,y+27))),(7,7),2)
    art=cv2.resize(np.asarray(FEATURES[name],np.uint8),(89,89),interpolation=cv2.INTER_CUBIC)
    scores=cv2.matchTemplate(view,art[12:-12,4:39],cv2.TM_CCOEFF_NORMED)
    _,score,_,(u,v)=cv2.minMaxLoc(scores)
    return score>=.75 and abs(u-23)<=10 and 8<=28-v<=26


def _raised_poly(frame,point):
    # The normal fan finds the visible left strip 25 pixels off centre.
    # Keep the original artwork and bound column; the lifted print is larger.
    import cv2
    from jaden_features import FEATURES
    x,y=round(point[0]*1626),round(point[1]*971)
    left,top=x-45,y-85
    view=cv2.GaussianBlur(np.asarray(frame.crop((left,top,x+45,y+48))),(7,7),2)
    seen=[]
    for size in (93,98):
        art=cv2.resize(np.asarray(FEATURES['poly'],np.uint8),(size,size),interpolation=cv2.INTER_CUBIC)
        edge=size//6
        sample=art[edge:-edge,edge:-edge]
        scores=cv2.matchTemplate(view,sample,cv2.TM_CCOEFF_NORMED)
        _,score,_,(u,v)=cv2.minMaxLoc(scores)
        u+=left+sample.shape[1]//2
        v+=top+sample.shape[0]//2
        if (score<.91 or abs(u-x)>5 or not 11<=y-v<=20
                or not _spell_header_surface(frame,'poly',u,v) or not hand_card_surface(frame,u,v)):
            return False
        seen.append((u,v))
    (x0,y0),(x1,y1)=seen
    return max(abs(x0-x1),abs(y0-y1))<=2


def _neos_rear(frame):
    return {x:_neos_floor(frame,x,680) for x in (709,813,917)}


def _neos_dark_pair(frame,reader,rear):
    # Inspect the neutral outlines BEFORE the activation hides them. A dark
    # patch on the night mat is not itself proof of either vacancy.
    from jaden_lane_evidence import empty_at
    return (all((rear[x].max(axis=2)<75).mean()>.60 for x in (709,917))
            and _backrow_backs(frame)=={813}
            and all(empty_at(frame,x,635) for x in (704,922))
            and bool(re.fullmatch('ATK[0-9]{3,4}',line(frame,reader,(666,595,762,619),.90)))
            and bool(re.fullmatch('DEF[0-9]{3,4}',line(frame,reader,(765,615,861,639),.90))))


def _neos_pair_glow(frame,rear):
    # Both previously empty slots must now glow, with the same card back
    # between them. The left monster's DEF number overlaps the left cap.
    if np.abs(_neos_floor(frame,813,680)-rear[813]).mean()>3:return False
    for x in (709,917):
        if np.abs(_neos_floor(frame,x,680)-rear[x]).mean()>3:return False
        tile=np.asarray(frame.crop((x-47,617,x+47,743)),dtype=np.int16)
        r,g,b=tile.transpose(2,0,1)
        gold=(r>203)&(g>188)&(b<r-31)
        top=gold[:22,9:33] if x==709 else gold[:22,23:71]
        if min((cap.mean(axis=1)>.75).sum() for cap in (top,gold[-22:,23:71]))<7:return False
        rails=gold[23:103]
        if (((rails[:,:25].sum(1)>=8)&(rails[:,-25:].sum(1)>=8)).mean()<.90
                or gold[28:98,29:65].mean()>.02):return False
    return True


def _neos_open_row(frame,before):
    # The yellow curb crosses two interiors. Only count luminous yellow,
    # require THREE separate outlines and recheck every exposed floor patch.
    row=np.asarray(frame.crop((640,617,986,743)),dtype=np.int16)
    r,g,b=row.transpose(2,0,1)
    lit=(r>231)&(g>226)&(b<r-31)
    for x,now in _neos_rear(frame).items():
        if not _sloped_slot(lit,x-640,63):return False
        gray=now.mean(axis=2)
        if (np.abs(now-before[x]).mean()>3 or gray.std()<10
                or (now.max(axis=2)<65).mean()>.04
                or (np.abs(np.diff(gray,axis=1))>25).mean()>.04):return False
    return True


def _neos_glow(frame,x,y,before):
    """Require the same exposed floor, both side rails and both ends."""
    tile=np.asarray(frame.crop((x-47,y-63,x+47,y+63)),dtype=np.int16)
    r,g,b=tile.transpose(2,0,1)
    gold=(r>203)&(g>188)&(b<r-31)
    # Rear row: DEF text above the slot obscures all but the left cap.
    # Front row: the crossing washes out the side rails, not the gold caps.
    rear=y==680
    cap=gold[:22,9:33] if rear else gold[:22,23:71]
    if ((cap.mean(axis=1)>.75).sum()<7
            or (gold[-22:,23:71].mean(axis=1)>.75).sum()<7):return False
    rails=gold if rear else gold|((r>231)&(g>226)&(b<=r)&(b<=g+2))
    paired=(rails[23:103,:25].sum(axis=1)>=6)&(rails[23:103,-25:].sum(axis=1)>=6)
    if paired.mean()<.85 or rails[28:98,29:65].mean()>.06:return False
    now=_neos_floor(frame,x,y)
    if ((now.max(axis=2)<75).mean()>.03 or np.abs(now-before).mean()>12
            or (np.abs(np.diff(now.mean(axis=2),axis=1))>25).mean()>.11):return False
    a,b=before.mean(axis=2).ravel(),now.mean(axis=2).ravel()
    return a.std()>10 and b.std()>10 and np.corrcoef(a,b)[0,1]>.93


def _backrow_backs(frame):
    """Visible upright card backs in our three spell/trap zones, not menu portraits."""
    if frame is None:return set()
    slots=set()
    for x in (709,813,917):
        tile=np.asarray(frame.crop((x-29,641,x+29,719)),dtype=np.int16)
        r,g,b=tile.transpose(2,0,1)
        dark=tile.max(axis=2)<70
        if (dark.mean()>.55 and dark[25:54,16:42].mean()>.85
                and ((r>g+16)&(g>b+6)).mean()>.12):
            slots.add(x)
    return slots


_MOLE_NAMES=('新空间人大地鼹鼠','新空间人大地鼠','新空間人大地鼴鼠','新空間人大地鼠')
_BREAK_THREATS=(('嵌合狂暴龙','嵌合狂暴龍','嵌合暴走龙','嵌合暴走龍'),
                ('电子双生龙','電子雙生龍','电子双头龙','電子雙頭龍'),
                ('青眼双爆裂龙','青眼雙爆裂龍'))


class _DelayedBreakSet:
    """Observe an already issued Set after its existing short hold releases."""
    _NAME='放置[雷破]'
    _TAIL=(1242,806,1373,840)
    _FRESH=(1243,811,1355,838)
    _OWNER=(1188,804,1216,828)

    @classmethod
    def remember(cls,frame,reader,turn,count,before):
        if (frame is None or frame.size!=(1626,971) or reader is None
                or count not in (1,2)
                or line(frame,reader,(973,61,1050,103),.90)!=f'回合{turn}'
                or line(frame,reader,(921,101,1067,127),.90)!='你行动步骤'
                or any(line(frame,reader,box,.80)==cls._NAME for box in (cls._TAIL,cls._FRESH))):
            return None
        return cls(frame,turn,count,before)

    def __init__(self,frame,turn,count,before):
        self.turn,self.count,self.before=turn,count,frozenset(before)
        self.sent=time.monotonic()
        self.tail=np.asarray(frame.crop(self._TAIL),dtype=np.int16)
        self.seen=False

    def check(self,frame,reader,top):
        """False: contradiction. None: no receipt yet. int: real new lane."""
        if (not top.startswith('你') or frame is None or frame.size!=(1626,971)
                or reader is None or not phase_visible(frame) or large_card(frame)
                or line(frame,reader,(973,61,1050,103),.90)!=f'回合{self.turn}'
                or line(frame,reader,(921,101,1067,127),.90) not in ('你行动步骤','你战斗步骤')):
            return None
        tail=line(frame,reader,self._TAIL,.85)
        wide=line(frame,reader,(1243,808,1497,842),.85)
        own=line(frame,reader,self._OWNER,.95)=='你'
        if re.fullmatch(r'放置\[[^]]+\]',wide) and wide not in (self._NAME,'放置[死灵守卫者]'):
            return False
        if not own:return None
        direct=(tail==self._NAME and line(frame,reader,self._FRESH,.88)==self._NAME
                and np.abs(self.tail-np.asarray(frame.crop(self._TAIL),dtype=np.int16)).mean()>5)
        # A known MONSTER set cannot consume a new back-row slot. Allow
        # the same positively seen Break row to advance by exactly one.
        after_gardna=(self.seen and tail=='放置[死灵守卫者]'
                      and line(frame,reader,(1188,708,1216,733),.95)=='你'
                      and line(frame,reader,(1243,713,1355,743),.95)==self._NAME
                      and line(frame,reader,(1247,714,1350,741),.90)==self._NAME)
        if not (direct or after_gardna):return None
        hand=card_matches(frame,True)
        if not hand or sum(k=='trap' for k,_ in hand)!=self.count-1:return None
        if direct:self.seen=True
        backs=_backrow_backs(frame)
        new=backs-self.before
        if len(new)>1:return False
        if len(new)==1 and self.before.issubset(backs):return new.pop()
        return None


def break_summon_threat(text):
    text=compact(text)
    if not text.startswith('对手') or '特殊召唤' not in text or '无效' in text:
        return ()
    names=[group for group in _BREAK_THREATS if any(n in text for n in group)]
    return names[0] if len(names)==1 else ()


def mole_defense_prompt(frame,reader,prompt):
    prompt=compact(prompt)
    if not ('效果' in prompt and any(x in prompt for x in ('发动','使用'))):
        return False
    top=line(frame,reader,(921,101,1067,127),.76)
    if not ('对手' in top and any(x in top for x in ('战斗','伤害','傷害'))):
        return False
    if any(x in prompt for x in ('对手发动','对手的效果','是否无效','无效对手')):
        return False
    # A named offer or exact card plus return-both description, never a
    # generic yes/no prompt under an opponent's optional activation.
    if any(name in prompt for name in _MOLE_NAMES):return True
    left=line(frame,reader,(23,550,340,589),.88)
    return left in _MOLE_NAMES and '手牌' in prompt and any(x in prompt for x in ('两只','双方','这两张'))


def visible_connection_retry(frame,reader):
    if frame.size!=(1626,971) or line(frame,reader,(777,414,854,445),.84)!='错误':
        return False
    text=''.join(t for _,t,c in region(frame,reader,(675,456,948,512)) if c>=.85)
    return ('连接错误' in text and '请在信号强力的环境下重试' in text
            and line(frame,reader,(781,545,851,581),.84)=='确认')


def named_quick_spell(key,title):
    title=compact(title)
    if key=='book':return any(name in title for name in ('月之书','月之書'))
    if key=='cyclone':return '宇宙' not in title and any(name in title for name in ('旋风','旋風','气旋','氣旋'))
    return False


def is_circle(name):
    name=compact(name).casefold()
    return any(x in name for x in ('黑之魔导阵','黑之魔導陣','黑魔导阵','黑魔導陣','黑魔术之阵','黑魔術之陣','darkmagicalcircle'))


def quick_window(title,attack,end,board,opposing_power,own_power):
    if '对手' not in title:return None
    if is_circle(title) and any(x in title for x in ('发动','效果','召唤')):
        return 'circle'
    if end and board[1]:return 'backrow'
    if attack and opposing_power>=2500 and opposing_power>=own_power:
        return 'dangerous_attack'
    return None


def known_battle_wall(name):
    name=compact(name).casefold().replace('-','').replace('－','')
    if name in {'黑羽铠翼鸦','黑羽鎧翼鴉','黑羽铠翼之鸦','黑羽鎧翼之鴉','blackwingarmormaster'}:
        return 'armor'
    if name in {'青眼双爆裂龙','青眼雙爆裂龍','青眼双爆裂龍','blueeyestwinburstdragon'}:
        return 'twin'
    return None


def _dragon_art(frame,x,y,key,*,field=False):
    """Compare to separately named client details, not a shared ATK value."""
    from PIL import Image
    from jaden_features import BLUE_EYES_ART
    ref=np.frombuffer(BLUE_EYES_ART[key],dtype=np.uint8).reshape(8,8,3)
    if field:
        tile=frame.crop((x-25,y+25,x+25,y+75)).transpose(Image.Transpose.ROTATE_180)
    else:
        tile=frame.crop((x-25,y-26,x+26,y+25))
    sample=np.asarray(tile.resize((8,8),Image.Resampling.BOX),dtype=float)
    mask=np.ones((8,8),dtype=bool)
    if field:mask[3:,:5]=False  # ATK and level icons after rotation
    a,b=sample[mask].ravel(),ref[mask].astype(float).ravel()
    if a.std()<15 or np.abs(a-b).mean()>(36 if key=='alternative' else 18):return False
    return np.corrcoef(a,b)[0,1]>(.88 if field or key=='alternative' else .79)


_JUNK_SUMMON='对手成功地特殊召唤了一个怪兽。'


def _junk_landing(frame,reader,turn):
    """Only the latest opponent DEF revival, not a name in old log text."""
    from duel_layout_evidence import wrapped_picker_rails
    if not (wrapped_picker_rails(frame)
            and line(frame,reader,(482,529,881,553),.90)==_JUNK_SUMMON
            and line(frame,reader,(482,554,665,582),.90)=='要发动卡的效果吗?'
            and line(frame,reader,(921,101,1067,127),.90)=='对手行动步骤'
            and line(frame,reader,(973,61,1050,103),.88)==f'回合{turn}'
            and line(frame,reader,(1230,93,1380,137),.94)=='不动游星'
            and line(frame,reader,(1273,810,1309,833),.90)=='对手'
            and line(frame,reader,(1188,580,1218,598),.90)=='对手'
            and line(frame,reader,(1245,576,1430,606),.90)=='[废品同步士]的效果发动'):
        return False
    # The international client's Chinese log repeats 状态 and wraps the name.
    return (line(frame,reader,(1333,809,1610,835),.90) in
            ('以面朝上守备状态状态特殊召唤[废品转','以面朝上守备状态特殊召唤[废品转')
            and line(frame,reader,(1333,831,1390,856),.82)=='换者]')


# Lower-left 6x6 colour signature of Quickdraw's separately named log portrait.
# The level badge obscures the opposite corner of each monster on the board.
_QUICKDRAW_DEF=bytes.fromhex(
    '7077778d819c3e4b7e3269a3554e6f974b525d606a6e4e734b2c4536374b2c3c5e80455f'
    '916b569366629a67545f3a3f37517373527aa8875cad826c7149525f434e48666e647373'
    '897b66a6847d8965976e19366e4b5d7c6d66acb4ae909b9a86779d812d556f0c23955169')


def _junk_field_art(frame,lane,portrait,*,defending=True):
    import cv2
    x,y=lane
    left=x+2*((813-x)//99)-(17 if defending else 23)
    top=y+(44 if defending else 50)
    tile=np.asarray(frame.crop((left,top,left+28,top+25)))
    sample=cv2.resize(tile,(6,6),interpolation=cv2.INTER_AREA).astype(float).ravel()
    if portrait is _QUICKDRAW_DEF:
        ref=np.frombuffer(portrait,dtype=np.uint8)
    else:
        # The log and the picker share orientation; the mat is upside down.
        lower=cv2.resize(portrait[::-1,::-1],(45,45))[20:,:28]
        ref=cv2.resize(lower,(6,6),interpolation=cv2.INTER_AREA).ravel()
    return (sample.std()>16 and ref.std()>16 and np.abs(sample-ref).mean()<24
            and np.corrcoef(sample,ref)[0,1]>.83)


def _junk_material(frame,reader):
    """Lock the one shared non-tuner, not whichever tuner has more ATK."""
    attack=list(field_stats(frame,reader,True))
    defense=sorted(enemy_defenders(frame,reader,attack))
    if ([n for n,_ in attack]!=[1300] or [n for n,_ in defense]!=[200,1400]
            or {lane for _,lane in attack+defense}!={(714,329),(813,329),(912,329)}):
        return None
    tuner=attack[0][1]
    target,quick=(lane for _,lane in defense)
    x,y=tuner
    portrait=np.asarray(frame.crop((1266,836,1304,874)))
    if (line(frame,reader,(x-3,y+9,x+51,y+31),.85)!='500'
            or line(frame,reader,(x+30,y+31,x+54,y+56),.86)!='3'
            or line(frame,reader,(quick[0]-48,317,quick[0]+48,341),.87)!='700'
            or line(frame,reader,(target[0]-48,317,target[0]+48,341),.87)!='400'
            or line(frame,reader,(target[0]+30,360,target[0]+54,385),.88)!='2'
            or not _junk_field_art(frame,tuner,np.asarray(frame.crop((1184,598,1222,636))),defending=False)
            or not _junk_field_art(frame,quick,_QUICKDRAW_DEF)
            or not _junk_field_art(frame,target,portrait)):
        return None
    return target,portrait


def _converter_slot(frame,reader,portrait):
    """A horizontal enemy portrait must be unique, even among friendly cards."""
    import cv2
    sample=cv2.GaussianBlur(cv2.resize(portrait,(51,51)),(5,5),1)
    scores=[]
    for y in (639,757):
        for x in (545,652,759,866,973,1080):
            tile=np.asarray(frame.crop((x-35,y-35,x+35,y+35)))
            score=cv2.matchTemplate(cv2.GaussianBlur(tile,(5,5),1),sample,cv2.TM_CCOEFF_NORMED)
            scores.append((float(score.max()),(x,y)))
    scores.sort(reverse=True)
    best,(x,y)=scores[0]
    if (best>.80 and scores[1][0]<.68 and y==639 and card_side(frame,x,y)=='enemy'
            and line(frame,reader,(x+3,583,x+20,606),.90)=='2'):
        return x,y


def _visible_twin(frame,reader):
    if frame is None or reader is None:return False
    for x,y in ((714,329),(813,329),(912,329),(714,425),(912,425)):
        if (_dragon_art(frame,x,y,'twin',field=True)
                and line(frame,reader,(x-48,y-12,x+48,y+12),.90)=='ATK3000'
                and line(frame,reader,(x-48,y+7,x+48,y+34),.90)=='2500'
                and line(frame,reader,(x+19,y+29,x+60,y+56),.90)=='10'):
            return True
    return False


def _dragon_slot(frame,reader,slot,key):
    x,y=slot
    level,width=('10',24) if key=='twin' else ('8',20)
    return (y==639 and card_side(frame,x,y)=='enemy'
            and _dragon_art(frame,x,y,key)
            and line(frame,reader,(x+3,y-56,x+width,y-33),.90)==level)


def _settled_twin_detail(frame,reader,turn):
    # The log and the left sidebar persist after closing this detail. Neither
    # is an action prompt. Require the matching open panel and no legal menu.
    if (blue_ratio(frame,(500,540,1140,566))>.50 or blue_ratio(frame,(681,876,944,926))>.61
            or blue_ratio(frame,(768,687,859,773))>.10):return False
    name=line(frame,reader,(584,232,772,268),.90)
    if known_battle_wall(name)!='twin' or line(frame,reader,(25,550,204,589),.90)!=name:return False
    if (line(frame,reader,(973,61,1050,103),.88)!=f'回合{turn}'
            or line(frame,reader,(921,101,1067,127),.90)!='你战斗步骤'
            or line(frame,reader,(747,266,884,306),.90)!='ATK/3000'
            or line(frame,reader,(894,266,1033,306),.90)!='DEF/2500'
            or '不会因战斗被破坏' not in line(frame,reader,(586,425,1019,454),.90)
            or '攻击' in line(frame,reader,(755,732,871,778),.55)):return False
    return (line(frame,reader,(1256,762,1309,795),.90)=='攻击'
            and bool(re.fullmatch(r'对手受到了[1-9][0-9]{0,4}LP伤害',
                                  line(frame,reader,(1216,805,1420,839),.90))))


def can_finish(frame,reader):
    if frame is None:return False
    life=opponent_lp(frame,reader)
    if not life:return False
    blockers,backrow=board_load(frame)
    # Canny's lack of edges does not establish a clear path to lethal.
    from jaden_lane_evidence import empty_at
    if backrow or not all(empty_at(frame,x,243) for x in (719,813,906)):return False
    own=list(field_stats(frame,reader))
    enemies=list(field_stats(frame,reader,True))
    # Don't count a shared zone twice or assume an unread main zone is empty.
    if blockers>sum(y==329 for _,(_,y) in enemies):return False
    extra=set(x for _,(x,y) in enemies if y==425)
    occupied={pos for _,pos in enemies}
    own_shared={x for _,(x,y) in own if y==508}
    for x,y in ((714,329),(813,329),(912,329),(714,425),(912,425)):
        if (x,y) in occupied or (y==425 and x in own_shared):continue
        if not _empty_monster_outline(frame,x,334 if y==329 else 424):return False
    own=[(p,(x,y)) for p,(x,y) in own if y!=508 or x not in extra]
    (_,damage),_=attack_plan(own,enemies,life)
    return damage>=life


def attack_arrow(frame,x,y):
    """Count a narrow red trail leaving a face-up card, outside its art."""
    a=np.asarray(frame.crop((x-44,y+96,x+44,y+111)),dtype=np.int16)
    red,g,b=a.transpose(2,0,1)
    widths=((red>100)&(red>g+42)&(red>b+42)).sum(axis=1)
    return np.count_nonzero((widths>=6)&(widths<=26))>=9


def _attack_strip(frame,lane):
    x,y=lane
    return np.asarray(frame.crop((x-17,y+50,x+17,y+72)),dtype=np.int16)


def _logged_direct_attacker(frame,reader,turn,enemies):
    """Dim arrows can disappear behind the chain menu. Cross-check THIS attack."""
    import cv2
    if (not turn or frame is None or frame.size!=(1626,971) or reader is None
            or _picker_ready(frame) is not False
            or line(frame,reader,(973,61,1050,103),.90)!=f'回合{turn}'
            or line(frame,reader,(921,101,1067,127),.90)!='对手战斗步骤'
            or line(frame,reader,(483,531,690,553),.90)!='对手宣告了战斗。'
            or line(frame,reader,(482,554,881,582),.90)!='要发动卡的效果吗?'
            or line(frame,reader,(1189,817,1218,834),.90)!='对手'
            or line(frame,reader,(1250,866,1304,892),.90)!='攻击'):return None
    # The bottom log row must end at our portrait, not another card.
    avatar=np.asarray(frame.crop((1520,115,1598,192)))
    victim=np.asarray(frame.crop((1462,832,1509,884)))
    if victim.std()<22 or cv2.matchTemplate(avatar,victim,cv2.TM_CCOEFF_NORMED).max()<.90:return None
    # Match the printed attacker to ONE field portrait, including the two
    # shared lanes. An unread ATK or a duplicate portrait cannot break a tie.
    logged=np.asarray(frame.crop((1178,827,1229,879)))
    scores=[]
    for lane in ((714,329),(813,329),(912,329),(714,425),(912,425)):
        tile=_attack_strip(frame,lane)[::-1,::-1].astype(np.uint8)
        score=max(cv2.matchTemplate(logged,cv2.resize(tile,(w,round(w*22/34))),
                                    cv2.TM_CCOEFF_NORMED).max() for w in (25,27,29)) if tile.std()>22 else 0
        scores.append((score,lane))
    scores.sort(reverse=True)
    score,lane=scores[0]
    if score<.80 or score-scores[1][0]<.14:return None
    # Reject stale log rows: a narrow tinted trail must still connect this
    # exact lane to our side through the translucent picker. Compare both
    # shoulders locally; never lower the normal field-wide red threshold.
    x,y=lane
    rows=np.arange(585,765)
    cols=np.rint(813+(x-813)*(815-rows)/(815-y-58)).astype(int)
    pixels=np.asarray(frame.crop((680,585,946,765)),dtype=np.int16)
    red=pixels[:,:,0]-pixels[:,:,1:].max(axis=2)
    trail=red[(rows-585)[:,None],(cols-680)[:,None]+np.arange(-15,16)]
    middle=np.median(trail[:,11:20],axis=1)
    sides=np.maximum(np.median(trail[:,:6],axis=1),np.median(trail[:,-6:],axis=1))
    if ((middle>9)&(middle>sides+9)).mean()<.60:return None
    return next((unit for unit in enemies if unit[1]==lane),None)


def target_slot(frame,reader,power,*,strongest=False,intercept=False,preferred=None,strict=False,
                defending=False,seen_attackers=None):
    """Match a face-up attacker to its portrait; injected stats must be verified in this frame."""
    import cv2
    if not power:return None
    seen=list(field_stats(frame,reader,True) if seen_attackers is None else seen_attackers)
    enemies=sorted(enemy_defenders(frame,reader,seen) if defending else seen,reverse=strongest)
    if intercept and len(enemies)>1:
        enemies.sort(key=lambda item:attack_arrow(frame,*item[1]),reverse=True)
    if preferred is not None:
        enemies=[unit for unit in enemies if unit[1]==preferred] if strict else sorted(enemies,key=lambda item:item[1]!=preferred)
    similar_pairs={}
    allow_pair=not (strongest or intercept or strict or defending) and 1800<=power<=9999
    for strength,(x,y) in enemies:
        if strength>=power:continue
        # Opposing cards are upside down on the mat and upright in the grid.
        # Use the centre of the artwork to avoid highlight borders and labels.
        tile=np.asarray(frame.crop((x-17,y+27,x+17,y+61)))
        if tile.std()<20:continue
        slots=[]
        reverse=np.asarray(frame.crop((x-17,y+44,x+17,y+72)))[::-1,::-1]
        # Level and Xyz material icons can occlude the upper artwork.
        # Compare a second strip below the icons at the observed scales.
        strip=reverse[2:-6]
        probes=[cv2.resize(strip,(n,round(n*20/34))) for n in (34,36,38)] if strip.std()>25 else []
        for mid in (545,652,759,866,973,1080):
            box=np.asarray(frame.crop((mid-36,600,mid+36,673)))
            score=max(float(cv2.matchTemplate(box,cv2.resize(tile,(n,n)),cv2.TM_CCOEFF_NORMED).max())
                      for n in (32,36,40,44))
            if defending:
                # Enemy defense artwork is sideways on the table.
                for spin in (1,3):
                    oriented=np.ascontiguousarray(np.rot90(tile,spin))
                    score=max(score,max(float(cv2.matchTemplate(box,cv2.resize(oriented,(n,n)),
                                      cv2.TM_CCOEFF_NORMED).max()) for n in (32,36,40)))
            if reverse.std()>20:
                rotated=max(float(cv2.matchTemplate(box,cv2.resize(reverse,(n,round(n*.84))),cv2.TM_CCOEFF_NORMED).max()) for n in (36,37,38))
                if rotated>.70:score=max(score,rotated+.08)
            for probe in probes:
                score=max(score,float(cv2.matchTemplate(box,probe,cv2.TM_CCOEFF_NORMED).max()))
            slots.append((score,mid))
        score,mid=max(slots)
        ordered=sorted(slots,reverse=True)
        if score>.78 and score-ordered[1][0]>.07:return px(mid,639)
        # In the mirror, two distinct field monsters and target slots can
        # genuinely be identical. Keep the strict matcher for all other cases.
        if (allow_pair and ordered[1][0]>.82 and ordered[2][0]<.62
                and abs(ordered[0][0]-ordered[1][0])<.07):
            pair=tuple(sorted((ordered[0][1],ordered[1][1])))
            similar_pairs.setdefault((strength,pair),set()).add((x,y))
    if allow_pair:
        legal=set(legal_enemy_slots(frame))
        matching_aliases={min((545,652,759,866,973,1080),key=lambda x:abs(x-pos[0]*1626))
                          for k,pos in card_matches(frame) if k=='alias' and abs(pos[1]*971-639)<=9}
        valid=[(strength,pair) for (strength,pair),lanes in similar_pairs.items()
               if len(lanes)==2 and set(pair).issubset(matching_aliases)
               and all((x,639) in legal for x in pair)]
        if len(valid)==1:
            return px(valid[0][1][0],639)
    return None


def card_side(frame,x,y):
    # Red and blue frames indicate ownership, including face-down cards.
    for radius in (37,53):
        edges=[]
        for dx in (-radius,radius):
            strip=np.asarray(frame.crop((x+dx-3,y-27,x+dx+4,y+27)),dtype=np.int16)
            red,green,blue=strip.transpose(2,0,1)
            edges.append(((red>95)&(red>green+63)&(red>blue+65),
                          (blue>95)&(blue>red+65)&(blue>green+48)))
        for k,side in enumerate(('enemy','own')):
            if all(pair[k].mean(axis=0).max()>.69 for pair in edges):return side
    return None


def legal_enemy_slots(frame):
    return [(x,y) for y in (639,757) for x in (545,652,759,866,973,1080)
            if card_side(frame,x,y)=='enemy']


def _horizontal_back(frame,x):
    # The two red portraits are landscape, with a dark centre and gold swirls.
    import cv2
    tile=np.asarray(frame.crop((x-46,611,x+48,673)))
    r,g,b=tile.astype(np.int16).transpose(2,0,1)
    dark=tile.max(axis=2)<65
    if (not .55<dark.mean()<.80 or dark[22:40,29:65].mean()<.90
            or not .15<((r>g+40)&(g>b+14)).mean()<.30):return None
    return cv2.GaussianBlur(cv2.cvtColor(tile,cv2.COLOR_RGB2GRAY),(5,5),1.)


def _attacking_sword(frame,x,y):
    icon=np.asarray(frame.crop((x-42,y-97,x-14,y-71)),dtype=np.int16)
    r,g,b=icon.transpose(2,0,1)
    return ((icon.min(axis=2)>185).mean()>=.12
            and ((b-r>35)&(r<90)&(g<115)&(b>55)).mean()>=.13)


def _paired_set_targets(frame,reader,attacker,power,turn,menu=None):
    import cv2
    x,y=attacker
    if (line(frame,reader,(482,538,703,570),.90)!='选择怪兽为攻击对象。'
            or line(frame,reader,(921,101,1067,127),.90)!='你战斗步骤'
            or line(frame,reader,(973,61,1050,103),.88)!=f'回合{turn}'):return False
    shown=line(frame,reader,(x-49,y-12,x+51,y+14),.85)
    if shown!=f'ATK{power}':
        # The second horizontal target covers the ATK prefix in the lower
        # left lane. Do not borrow a neighbour's power, even if identical.
        if (shown or attacker!=(714,607) or not menu or menu[:3]!=(turn,attacker,power)
                or _picker_ready(frame) is not False
                or line(frame,reader,(704,598,760,618),.93)!=str(power)
                or line(frame,reader,(708,595,761,619),.90)!=str(power)):return False
        visible=np.asarray(frame.crop((707,596,758,617)).convert('L'),dtype=float)
        if (visible.std()<8 or menu[3].std()<20
                or np.corrcoef(visible.ravel(),menu[3].ravel())[0,1]<.95):return False
    # Bind the attack to the same lane; two allies can have identical ATK.
    if not _attacking_sword(frame,x,y):return False
    if any(field_stats(frame,reader,True)) or any(enemy_defenders(frame,reader,())):return False
    a,b=(_horizontal_back(frame,mid) for mid in (545,652))
    if a is None or b is None or cv2.matchTemplate(a,b,cv2.TM_CCOEFF_NORMED)[0,0]<.95:return False
    # Match the same card backs on the enemy mat, not just two similar
    # portraits. A third ambiguous lane is not an excuse to pick blindly.
    probe=cv2.resize(a,(90,54))[5:-5,8:-8]
    scores=[]
    for mid in (716,813,910):
        zone=np.asarray(frame.crop((mid-49,344,mid+49,408)).convert('L'))
        zone=cv2.GaussianBlur(zone,(5,5),1.)[::-1,::-1]
        scores.append(cv2.matchTemplate(zone,probe,cv2.TM_CCOEFF_NORMED).max())
    low,middle,high=sorted(scores)
    return low<.65 and middle>.88


def enemy_backrow_visible(frame):
    """Positive evidence, not board_load's conservative 'may interfere' flag."""
    if frame is None or frame.size!=(1626,971):return False
    for x in (719,813,906):
        tile=np.asarray(frame.crop((x-26,245,x+26,320)),dtype=np.int16)
        r,g,b=tile.transpose(2,0,1)
        dark=tile.max(axis=2)<67
        gold=(r>g+34)&(g>b+8)
        if dark.mean()>.55 and dark[22:53,17:36].mean()>.85 and gold.mean()>.12:
            return True
        # Opponent cards are upside down: pale printed text at the top,
        # a coloured frame at the bottom (including a monster used as Equip).
        edge=gold|((g>r+40)&(b>r+25))|((r>g+50)&(b>g+25))
        if (edge[-8:].mean()>.52 and (tile[:15].min(axis=2)>155).mean()>.34
                and np.abs(np.diff(tile[:15].mean(axis=2),axis=0)).mean()>21):
            return True
    return False


def _selected_enemy(frame,x,y):
    # A selected red frame gains an orange glow on both rails. The disabled
    # red frames of neighbouring targets and highlighted blue cards do not.
    if card_side(frame,x,y)!='enemy':return False
    for dx in (-37,37):
        a=np.asarray(frame.crop((x+dx-2,y-24,x+dx+3,y+24)),dtype=np.int16)
        r,g,b=a.transpose(2,0,1)
        if ((r>145)&(g>18)&(g<125)&(b<35)).mean(axis=0).max()<.75:return False
    return True


# Preferences do not define legality. These are priorities *after* the client
# has opened the compulsory Brave Neos grid, never advice to start a spell.
_BRAVE_MATERIAL_RANK={'instant':{'alias':0,'mole':1,'gardna':2},
                      'fusion':{'gardna':0,'mole':1,'alias':2}}
_BRAVE_LEVELS={'neos':'7','alias':'4','mole':'3','gardna':'3'}
_FUSION_TITLES={
    'instant':('选择怪兽移回其拥有者的牌组。',751,r'选择怪兽移回其?拥有者的?牌组'),
    'fusion':('选择卡送去墓地。',642,r'选择卡送去墓地'),
    'poly':('选择2个怪兽用作融合素材。',716,r'选择2个怪兽用作融合素材'),
    'extra':('选择一个融合怪兽特殊召唤。',724,r'选择一个融合怪兽特殊召唤'),
}
_FUSION_NAMES={'neos':('元素一英雄新宇侠','元素英雄新宇侠'),
              'gardna':('死灵守卫者',),'mole':('新空间人大地鼹鼠','新空间人大地鼠'),
              'alias':('元素一英雄次新宇侠','元素英雄次新宇侠'),
              'brave':('元素一英雄勇猛新宇侠','元素英雄勇猛新宇侠'),
              'earth':('元素一英雄大地新宇侠','元素英雄大地新宇侠'),
              'knight':('元素一英雄新宇侠骑士','元素英雄新宇侠骑士')}
_SECOND_DECK_BRAVE=('deck-alius-pair','deck-alius-set-gardna')

_BRAVE_RIGHT_SHARED=(912,508)
_BRAVE_RIGHT_ART='c6868c9b6bedd69b44c4cc3f5a6184be'


def _fusion_name(frame,reader,key):
    # Selected-card headings can pick up the background on the right. An
    # explicit conflicting name is never overridden by the shorter reading.
    names=_FUSION_NAMES[key]
    if line(frame,reader,(25,550,352,588),.90) not in names:return False
    middle=line(frame,reader,(584,232,980,268),.90)
    if not middle or (key=='mole' and middle=='新空间人大地鼠中'):
        end={'neos':802,'gardna':724,'mole':788,'alias':826}.get(key,854)
        middle=line(frame,reader,(584,232,end,268),.90)
    return middle in names


def _fusion_art(frame,x,y):
    # The interior of the illustration does not include the changing border,
    # level badge or zone icon. Compare only this slot, never another copy.
    return np.asarray(frame.crop((x-23,y-26,x+23,y+14)),dtype=np.int16)


def _same_shaded_art(before,after,maximum,minimum):
    """Bounded color shift with the same luminance pattern in this slot."""
    if np.abs(before-after).mean()>maximum:return False
    a,b=(tile.mean(axis=2).ravel() for tile in (before,after))
    return min(a.std(),b.std())>10 and np.corrcoef(a,b)[0,1]>minimum


def _extra_icon(frame,x,y):
    # Include the EX lettering, not just the deck-coloured centre.
    return np.asarray(frame.crop((x-43,y+30,x-13,y+59)),dtype=np.int16)


def _fusion_prompt(frame,reader,source,*,confirming=False):
    """Read the prompt, not the ATK numbers behind its translucent right end."""
    expected,end,cues=_FUSION_TITLES[source]
    wide=compact(line(frame,reader,(482,538,881,570),.59))
    if source in ('instant','extra') and line(frame,reader,(482,538,881,570),.90)==expected:
        return True
    # On the selected field portrait, the translucent panel can expose only
    # part of its underlying ATK label. Never use this to begin a choice:
    # _confirm_fusion_pick must still verify the exact recorded slot and art.
    if (confirming and source=='fusion'
            and re.fullmatch(cues+r'。?(?:K|TK|ATK)',wide)):
        return all(line(frame,reader,(482,538,bound,570),.90)==expected
                   for bound in (end,724))
    # The zoomed field also exposes two attackers (e.g. 1900TK900). Both
    # old crops include part of the first value. Read just the full command
    # twice, including the stop on the shifted crop, only for a bound pick.
    if (confirming and source=='fusion'
            and re.fullmatch(cues+r'。?[0-9]{3,5}A?TK[0-9]{3,5}',wide)):
        return (line(frame,reader,(482,538,624,570),.95)==cues
                and line(frame,reader,(485,540,626,569),.90)==expected)
    # Both readings must agree on the action, object and destination. Historic
    # wide crops include a stray # or TK45 / ATK90 beyond the sentence.
    if not re.fullmatch(cues+r'(?:[^\w]{0,5}|。A?TK[0-9]{1,5})',wide):return False
    short=compact(line(frame,reader,(482,538,end,570),.90))
    return bool(re.fullmatch(cues+r'[^\w]{0,5}',short))


def rank_brave_materials(source,materials,offered,*,zone_of=None):
    """Sort already verified UI slots. Preserve physical copies and ties."""
    if source not in _BRAVE_MATERIAL_RANK or tuple(materials) not in ((),('neos',)):return []
    required={'alias','mole','gardna'} if materials else {'neos'}
    eligible=[slot for slot in offered if slot[0] in required]
    priority=_BRAVE_MATERIAL_RANK[source]
    ranked=sorted(eligible,key=lambda slot:priority.get(slot[0],len(priority)))
    if source=='fusion' and materials and zone_of and ranked and ranked[0][0]=='mole':
        # Both yield +100 to each Brave. Prefer to keep an actual attacker.
        # Ignore unoffered stock, and never move a hand Alius ahead of Mole.
        field=[s for s in ranked if s[0]=='mole' and zone_of(s[1])=='field']
        deck=[s for s in ranked if s[0]=='alias' and zone_of(s[1])=='deck']
        if field:
            other=[s for s in ranked if s[0]=='mole' and s not in field]
            return other+deck+field+[s for s in ranked if s[0]=='alias' and s not in deck]
    return ranked


_BRAVE_BADGES={
    'grave':'fffcfffefcfff05ee02ec02ec04480c687068806c806c80ee81e7c3efffefffe',
    'deck':'000002000f803fe0f8fce01ff00ff807bf0feffffbfefef8ffa0ffc03fc00fc0',
    'hand':'8e7386338731833183b1c3b3e7d7fd177bc777e76f380cfc1ffc1fce1fff0fff',
    'field':'f3e73366322632266626e7e7e7e3000000000000e7e3e7e36663642244224623'}


def _material_zone(frame,x,y):
    # Client badges are offset by up to one pixel across the six slots.
    a=np.asarray(frame.crop((x-39,y+34,x-21,y+52)),dtype=np.int16)
    r,g,b=a.transpose(2,0,1)
    light=a.min(axis=2)>153
    gold=(r>75)&(r>b+35)
    matches=[]
    for name,mask in _BRAVE_BADGES.items():
        t=light if name=='grave' else gold
        expected=np.unpackbits(np.frombuffer(bytes.fromhex(mask),np.uint8)).reshape(16,16)
        if min(np.count_nonzero(t[i:i+16,j:j+16]!=expected)
               for i in range(3) for j in range(3))<=42:matches.append(name)
    return matches[0] if len(matches)==1 else None


def _grave_badge(frame):
    # Core of the first slot's GY icon from an independently identified
    # Neos. A white block, a hand, or an Extra/Deck badge is not equivalent.
    bits=np.asarray(frame.crop((507,673,523,689))).min(axis=2)>153
    expected=bytes.fromhex(_BRAVE_BADGES['grave'])
    return np.count_nonzero(bits.ravel()!=np.unpackbits(np.frombuffer(expected,np.uint8)))<=8


def _selected_own_slot(frame,cx,cy):
    for x in (cx-37,cx+37):
        a=np.asarray(frame.crop((x-2,cy-23,x+3,cy+25)),dtype=np.int16)
        r,g,b=a.transpose(2,0,1)
        if ((g>100)&(r>72)&(g>r+10)&(b>65)&(b<165)).mean(axis=0).max()<.85:return False
    return True


def _selected_own_first(frame):
    return _selected_own_slot(frame,545,638)


def _only_own_set_card(frame,reader,turn,enabled):
    """Recovery only: prove a single own set card on this live destruction menu."""
    if frame is None or frame.size!=(1626,971) or turn is None:return None
    # An unread control is not evidence of a forced choice. Require an empty
    # return-button area and no other populated or obscured option in the grid.
    if np.asarray(frame.crop((482,903,542,945))).max()>105:return None
    for y in (639,757):
        for x in (545,652,759,866,973,1080):
            if (x,y)==(545,639):continue
            if np.asarray(frame.crop((x-37,y-50,x+38,y+50))).max()>90:return None
    if card_side(frame,545,639)=='enemy':return None
    badge=np.asarray(frame.crop((498,667,531,698)),dtype=np.int16)
    r,g,b=badge.transpose(2,0,1)
    if ((b>150)&(g>115)&(r<125)&(b>r+60)).sum()<110:return None
    if not enabled:
        if card_side(frame,545,639)!='own':return None
    else:
        # The yellow selection glow masks the normal blue outline. Require
        # the cyan owner badge above AND both highlighted blue rails below.
        if not _selected_own_first(frame):return None
    cards=card_matches(frame)
    if len(cards)!=1:return None
    key,(u,v)=cards[0]
    expected={'trap':'雷破','book':'月之书','cyclone':'气旋'}.get(key)
    if not expected or abs(u*1626-545)>3 or abs(v*971-639)>3:return None
    if (line(frame,reader,(973,61,1050,103),.90)!=f'回合{turn}'
            or line(frame,reader,(921,101,1067,127),.90)!='你行动步骤'
            or line(frame,reader,(482,538,642,570),.90)!='选择卡并将其破坏。'
            or line(frame,reader,(1244,715,1357,742),.90)!=f'放置[{expected}]'
            or line(frame,reader,(1243,811,1390,844),.90)!='发动[气旋]'):
        return None
    if enabled and (line(frame,reader,(584,232,728,268),.90)!=expected
                    or line(frame,reader,(25,550,204,589),.90)!=expected
                    or line(frame,reader,(745,882,883,927),.90)!='确认'):
        return None
    return key


def support_choice(frame,reader,hand,turn,*,spent=()):
    if turn==1:return None
    if 'cyclone' in hand and enemy_backrow_visible(frame):return 'cyclone'
    if 'book' in hand:
        # Only a single known blocker: never borrow another monster's low DEF
        # while the targeting menu actually selects the strongest attacker.
        enemies=list(field_stats(frame,reader,True))
        if len(enemies)!=1:return None
        attack,(x,y)=enemies[0]
        own=max((v for v,pos in field_stats(frame,reader) if pos not in spent
                 and not (y==425 and pos==(x,508))),default=0)
        if not own or own>attack or reader is None:return None
        if board_load(frame)[0]>int(y==329) or any(enemy_defenders(frame,reader,enemies)):return None
        # An attacker shows bare, right-aligned DEF immediately below ATK.
        defense=line(frame,reader,(x-14,y+9,x+48,y+31),.85)
        if re.fullmatch(r'[0-9]{1,5}',defense) and own>int(defense):
            return 'book'
    return None


def verified_large_wall(enemies, own=()):
    """A unique face-up wall we cannot win against by current ATK."""
    values=sorted(enemies,reverse=True)
    if not values:return None
    own_atk=max((power for power,_ in own),default=0)
    power,lane=values[0]
    if power<3400 or power<=own_atk:
        return None
    if len(values)>1 and (values[1][0]==power or values[1][0]>=max(3400,own_atk)):
        return None
    return power,lane


def defensive_attackers(frame,reader):
    # Our horizontal (including face-down) monsters show bare ATK and DEF.
    for x,y in ((714,508),(912,508),(714,607),(813,607),(912,607)):
        value=line(frame,reader,(x-48,y-12,x+48,y+12),.71).replace('S','5')
        if not re.fullmatch(r'[1-9]\d{3,4}',value) or int(value)<1800:continue
        defense=line(frame,reader,(x-48,y+9,x+48,y+31),.63).replace('S','5')
        if not re.fullmatch(r'DEF-?[0-9O]+',defense):
            defense=line(frame,reader,(x-48,y+13,x+48,y+33),.65).replace('S','5')
        if re.fullmatch(r'DEF-?[0-9O]+',defense):yield int(value),(x,y)


def improves_battle(unit,own,enemies,defenders,unread):
    """Only turn a set monster up when the visible fight gains something."""
    power,_=unit
    if not enemies and not defenders:return not unread
    old,_=attack_plan(own,enemies)
    new,_=attack_plan([*own,unit],enemies)
    if new>old:return True
    return any(p<power for p,_ in defenders) and not any(p>power for p,_ in enemies)


def large_card(frame):
    # A full-size drawn card has two long edges and a bottom border.
    import cv2
    gray=np.asarray(frame.crop((605,300,1020,810)).convert('L'))
    edges=cv2.Canny(gray,30,90)
    return (edges[:395,:54].mean(axis=0).max()>128 and
            edges[:395,-54:].mean(axis=0).max()>128 and
            edges[446:,65:345].mean(axis=1).max()>145)


def turn_dialogue(frame):
    return (np.asarray(frame.crop((966,655,1102,730)).convert('L'))>220).mean()>.62


def _picker_ready(frame):
    """The footer is a control, not part of the translucent title artwork."""
    if blue_ratio(frame,(681,876,944,926))>.80:return True
    a=np.asarray(frame.crop((692,883,931,919)),dtype=np.int16)
    gray=(np.ptp(a,axis=2)<12)&(a[:,:,1]>25)&(a[:,:,1]<135)
    return False if gray.mean()>.75 else None


def _picker_marked(frame,x,y,side):
    # Ordinary grid cards retain a tinted owner border when selected, unlike
    # the solid gold glow on a fusion pick. DEF portraits are horizontal.
    if card_side(frame,x,y)!=side:return False
    for radius in (37,53):
        for dx in (-radius,radius):
            a=np.asarray(frame.crop((x+dx-2,y-23,x+dx+3,y+23)),dtype=np.int16)
            red,green,blue=a.transpose(2,0,1)
            mask=((red>145)&(green>18)&(green<125)&(blue<35) if side=='enemy'
                  else (red>30)&(green>72)&(green>red+14)&(blue>97)&(blue<169)&(blue>green+35))
            if mask.mean(axis=0).max()<.85:break
        else:return True
    return False


def _picker_slot(point):
    u,v=point[0]*1626,point[1]*971
    x=545+107*round((u-545)/107)
    y=639 if v<698 else 757
    if 545<=x<=1080 and abs(u-x)<=3 and abs(v-y)<=3:return x,y


def _picker_identity(frame,reader,key):
    if key in _FUSION_NAMES:return _fusion_name(frame,reader,key)
    names={'trap':('雷破',),'book':('月之书','月之書'),'cyclone':('气旋','旋风'),
           'instant':('奇迹接触',),'fusion':('新宇结合',),'poly':('奇迹结合','奇迹融合')}
    return (key in names and line(frame,reader,(25,550,152,588),.90) in names[key]
            and line(frame,reader,(584,232,728,268),.90) in names[key])


def _picker_heading(frame,reader):
    """Ordinary grid: exact verb and object in a compact, independent crop."""
    wide=line(frame,reader,(482,538,881,570),.59)
    for label,end,kind in (
            ('选择怪兽为攻击对象。',685,'attack'),('请选择要发动的任意效果。',734,'optional'),
            ('选择卡从你的牌组加入手卡。',751,'search'),('选择卡并将其破坏。',642,'destroy'),
            ('选择卡移回手卡。',642,'earth'),('选择1张手卡丢弃。',660,'discard'),
            ('选择要丢弃的手卡。',666,'discard'),('选择怪兽变为里侧守备表示。',757,'book')):
        if wide and not wide.startswith(label[:4]):continue
        if line(frame,reader,(482,538,end,570),.90)!=label:continue
        if re.fullmatch(re.escape(label[:-1])+r'(?:[。#@?]{0,4}|##人|。月?TK[0-9扫]{1,5})',wide):
            return kind,label
        # The right edge of the Earth menu overlapped another name. The
        # selected Break menu misread a single verb; corroborate both crops.
        if (not wide or (kind=='destroy' and wide=='选择卡并得其破坏。')):
            if line(frame,reader,(482,538,end+22,570),.90)==label:return kind,label
    return None


_CYCLONE_PAIR=((545,639),(652,639))


def _cyclone_set_pair(frame,ready=False):
    """Two enemy set-card portraits and no own or unknown third option."""
    if legal_enemy_slots(frame)!=list(_CYCLONE_PAIR):return False
    for y in (639,757):
        for x in (545,652,759,866,973,1080):
            if (x,y) not in _CYCLONE_PAIR:
                # A dark translucent floor is normal. Do not infer vacancy
                # from failure to detect a red or blue ownership border.
                if np.asarray(frame.crop((x-39,y-51,x+40,y+53))).max()>90:return False
                continue
            a=np.asarray(frame.crop((x-26,y-42,x+26,y+48)),dtype=np.int16)
            r,g,b=a.transpose(2,0,1)
            dark=a.max(axis=2)<67
            if (dark.mean()<=.55 or dark[28:61,16:36].mean()<=.85
                    or ((r>g+34)&(g>b+8)).mean()<=.12):return False
            badge=np.asarray(frame.crop((x-39,y+28,x-18,y+59)),dtype=np.int16)
            r,g,b=badge.transpose(2,0,1)
            if ((r>160)&(r>g+25)&(b<135)).sum()<170:return False
    marked=sum(_selected_enemy(frame,*s) for s in _CYCLONE_PAIR)
    return marked==int(ready)


def _cyclone_pair_field(frame):
    """Two visible, independently highlighted opponent backrow slots."""
    from jaden_goal_gate import _backs
    from jaden_lane_evidence import empty_at
    rear=(719,813,906)
    hidden=_backs(frame,tuple(empty_at(frame,x,243) for x in rear))
    if hidden is None or len(hidden)!=2:return False
    for i in hidden:
        x=rear[i]
        for dx in (-31,31):
            a=np.asarray(frame.crop((x+dx-5,241,x+dx+6,314)),dtype=np.int16)
            r,g,b=a.transpose(2,0,1)
            glow=(g>145)&(g>r+25)&(g>b+30)
            if glow.any(1).mean()<.60:return False
    return True


class _FusionRetry:
    """A short-lived receipt, not a second pick or a second material commit."""

    @classmethod
    def arm(cls,bot,frame,reader,confirm):
        from duel_layout_evidence import opaque_picker_rails
        pick=bot.fusion_pick
        if (not pick or bot.resume_grid or (bot.routes and bot.routes.active)
                or not opaque_picker_rails(frame) or _picker_ready(frame) is not confirm):
            return None
        turn,source,key,x,y,_,_,target=pick
        if (target not in ('brave','earth','knight') or turn!=bot.observed_turn
                or not _fusion_prompt(frame,reader,'extra' if key==target else source,
                                      confirming=confirm and key!=target)):
            return None
        if not confirm and not cls._previous(frame,reader,source,key,target):return None
        return cls(pick,confirm,frame)

    @staticmethod
    def _previous(frame,reader,source,key,target):
        if key==target:
            names={'fusion':('新宇结合','新宇融合'),'instant':('奇迹接触',),'poly':('奇迹结合','奇迹融合')}
            return line(frame,reader,(25,550,152,588),.90) in names[source]
        previous=target if key=='neos' else 'neos'
        return line(frame,reader,(25,550,352,588),.90) in _FUSION_NAMES[previous]

    @staticmethod
    def _grid(frame):
        # Keep occupied slots, not a hash of the animated mat. A shifted row
        # of identical copies must not revive the previous grid's receipt.
        slots={}
        for y in (638,757):
            for x in (545,652,759,866,973,1080):
                side=card_side(frame,x,y)
                if side or _selected_own_slot(frame,x,y):
                    slots[x,y]=(side,_material_zone(frame,x,y),_fusion_art(frame,x,y))
        return slots

    def __init__(self,pick,confirm,frame):
        self.pick=pick
        self.confirm=confirm
        self.grid=self._grid(frame)
        self.sent=time.monotonic()
        self.seen=self.resent=None
        self.reverted=False

    def _same(self,frame,reader):
        turn,source,key,x,y,zone,art,target=self.pick
        extra=key==target
        if (large_card(frame) or line(frame,reader,(921,101,1067,127),.90)!='你行动步骤'
                or line(frame,reader,(973,61,1050,103),.80)!=f'回合{turn}'
                or not _fusion_prompt(frame,reader,'extra' if extra else source,
                                      confirming=self.confirm and not extra)
                or (line(frame,reader,(745,882,883,927),.75)!='确认'
                    and line(frame,reader,(758,884,868,925),.75)!='确认')
                or _material_zone(frame,x,y)!=zone or np.abs(_fusion_art(frame,x,y)-art).mean()>4):
            return False
        level=line(frame,reader,(x+3,y-55,x+20,y-32),.90)
        if not level and zone=='hand':level=line(frame,reader,(x+3,y-56,x+20,y-33),.90)
        if level!=('7' if extra else _BRAVE_LEVELS[key]):return False
        grid=self._grid(frame)
        if grid.keys()!=self.grid.keys() or (x,y) not in grid:return False
        for slot,(side,origin,portrait) in grid.items():
            old_side,old_zone,old_art=self.grid[slot]
            if side!=old_side or origin!=old_zone or np.abs(portrait-old_art).mean()>4:return False
        marked=[slot for slot in grid if _selected_own_slot(frame,*slot)]
        if self.confirm:
            if (marked!=[(x,y)] or grid[x,y][0]=='enemy' or not _fusion_name(frame,reader,key)):
                return False
        elif marked or grid[x,y][0]!='own' or not self._previous(frame,reader,source,key,target):
            return False
        return [k for k,(u,v) in card_matches(frame,extra=extra)
                if abs(u*1626-x)<=3 and abs(v*971-y)<=3]==[key]

    def tick(self,bot,frame,reader):
        from duel_layout_evidence import opaque_picker_rails
        turn,source,key,x,y,_,_,target=self.pick
        expected=[] if key==target else ['neos'] if key=='neos' else ['neos',key]
        if (not turn or bot.turn!=turn or bot.observed_turn!=turn or bot.state!='scan'
                or bot.fusion_type!=target or bot.fusion_source!=source or bot.materials!=expected
                or bot.contact!=(source=='instant') or (bot.fusion_turn==turn)!=(source=='fusion')
                or bot.effect or bot.chain_choice or bot.discard or bot.search_retry or bot.resume_grid
                or (bot.routes and bot.routes.active) or bot.waiting==self.confirm
                or bot.fusion_pick is not (None if self.confirm else self.pick)
                or not opaque_picker_rails(frame)):
            bot.fusion_retry=None
            return False  # The next step belongs to the normal state machine.
        ready=_picker_ready(frame)
        if (self.confirm and ready is False
                and _fusion_prompt(frame,reader,'extra' if key==target else source)
                and self._previous(frame,reader,source,key,target)):
            # A delayed pre-selection frame is not permission to start over.
            # The real next material has a different previous-card heading.
            if not self.reverted:
                logging.warning('fusion-retry: 确认后重现旧灰底，禁止重选，请复核 turn=%s key=%s',turn,key)
                self.reverted=True
            return None
        if ready is not self.confirm:
            bot.fusion_retry=None
            return False
        if not self._same(frame,reader):
            bot.fusion_retry=None
            return None  # A conflict cancels retry eligibility, never the original pick.
        if self.reverted:return None
        now=time.monotonic()
        if now-self.sent>7 or (self.resent is not None and now-self.resent>=2):
            logging.warning('fusion-retry: 请接手，原界面未变化 turn=%s key=%s confirm=%s',turn,key,self.confirm)
            bot.fusion_retry=None
            return None
        if self.seen is None:self.seen=now
        if self.resent is not None or now-self.sent<1.5 or now-self.seen<.20:return None
        self.resent=now
        logging.info('fusion-retry: 同格复核后仅补发一次 turn=%s key=%s confirm=%s',turn,key,self.confirm)
        if self.confirm:return px(811,901),'复核后重试确认 · '+key
        return px(x,y),'复核后重选同一实体 · '+key


class _ClosedContact:
    """One scan only: the raised Contact can briefly match Neos Fusion."""
    @classmethod
    def capture(cls,bot,frame,reader,turn,title,label):
        if (not bot.routes or not bot.routes.approved or bot.observed_turn!=turn
                or bot.target!=('fusion','instant') or bot.fusion_turn==turn
                or not bot.hand_point or bot.waiting or bot.effect or bot.chain_choice or bot.discard
                or not 0<=time.monotonic()-bot.action_time<5 or reader is None
                or frame is None or frame.size!=(1626,971) or phase_visible(frame)
                or title!='奇迹接触' or label not in ('放','#放')):return None
        # Only the witnessed two-card fan. The other copy must already have
        # been inspected, not merely look like the card we just opened.
        x=round(bot.hand_point[0]*1626)
        old=bot.rejected_hand.get('instant',())
        if len(old)!=1:return None
        other=round(old[0][0]*1626)
        if (abs(min(x,other)-727)>3 or abs(max(x,other)-815)>3
                or any(abs(p[1]*971-903)>3 for p in (bot.hand_point,old[0]))
                or line(frame,reader,(973,61,1050,103),.90)!=f'回合{turn}'
                or line(frame,reader,(921,101,1067,127),.90)!='你行动步骤'
                or line(frame,reader,(25,550,152,588),.95)!='奇迹接触'
                or line(frame,reader,(584,232,728,268),.95)!='奇迹接触'
                or line(frame,reader,(770,732,858,778),.95)!='放置'
                or line(frame,reader,(766,735,854,768),.95)!='放置'
                or line(frame,reader,(844,733,928,778),.55)):return None
        seen=card_matches(frame,True)
        if (len(seen)!=1 or seen[0][0]!='instant' or abs(seen[0][1][0]*1626-other)>3
                or abs(seen[0][1][1]*971-903)>3):return None
        return cls(frame,turn,x,other)

    def __init__(self,frame,turn,x,other):
        self.turn,self.sent,self.x,self.other=turn,time.monotonic(),x,other
        self.art=np.asarray(frame.crop((780,547,847,614)))
        self.neighbour=np.asarray(frame.crop((other-13,889,other+16,916)),dtype=np.int16)
        self.log=np.asarray(frame.crop((1161,678,1585,898)))

    def duplicate(self,frame,reader,turn,hand):
        if (turn!=self.turn or not 0<=time.monotonic()-self.sent<4
                or frame is None or frame.size!=(1626,971) or reader is None
                or len(hand)!=2 or sorted(k for k,_ in hand)!=['fusion','instant']
                or not phase_visible(frame) or line(frame,reader,(25,550,152,588),.95)!='奇迹接触'
                or line(frame,reader,(973,61,1050,103),.90)!=f'回合{turn}'):return None
        x,other=self.x,self.other
        alias,neighbour=dict(hand)['fusion'],dict(hand)['instant']
        if (abs(alias[0]*1626-x)>9 or abs(alias[1]*971-912)>4
                or abs(neighbour[0]*1626-other)>3 or abs(neighbour[1]*971-903)>3
                or self.log.std()<30 or not np.array_equal(self.log,np.asarray(frame.crop((1161,678,1585,898))))
                or self.neighbour.std()<20 or np.abs(self.neighbour-np.asarray(
                    frame.crop((other-13,889,other+16,916)))).mean()>2):return None
        # Independently read the raised fan and match the exact menu portrait.
        lifted=card_matches(frame.crop((0,-16,1626,955)),True)
        if (len(lifted)!=2 or any(k!='instant' for k,_ in lifted)
                or not any(abs(u*1626-x)<=3 and abs(v*971-901)<=3 for _,(u,v) in lifted)
                or not any(abs(u*1626-other)<=3 and abs(v*971-919)<=3 for _,(u,v) in lifted)):return None
        import cv2
        roi=np.asarray(frame.crop((x-40,845,x+40,926)))
        if self.art.std()>25 and cv2.matchTemplate(roi,self.art,cv2.TM_CCOEFF_NORMED).max()>.90:
            logging.info('fusion-probe: turn=%s 奇迹接触同格回弹，仅本次跳过误标 fusion x=%s',turn,x)
            return alias


class Jaden:
    """Prioritise mandatory choices over hand actions, including after a restart."""
    def __init__(self,profile,*,production_routes=False):
        self.p=profile
        default='1' if production_routes else '0'
        self.goal_live=os.environ.get('JADEN_FUSION_GOAL_LIVE',default)=='1'
        self.closed_contact=None
        self.routes=None
        if self.goal_live and os.environ.get('JADEN_FUSION_ROUTES',default)=='1':
            from jaden_routes import Routes
            self.routes=Routes(default_enabled=production_routes)
        self.goal_sample=None
        self.goal_preserved=False
        self.direct_clear_sample=self.direct_clear_offer=None
        self.right_direct_sample=self.right_direct_reference=None
        self.panel_pick=None
        self.effect=None
        self.chain_choice=None
        self.discard=False
        self.turn=None
        self.left_attack_menu=None
        self.state='idle'
        self.target=None
        self.tried=set()
        self.attacked=set()
        self.materials=[]
        self.fusion_type=None
        self.fusion_turn=None
        self.extra_cover_waits=0
        self.warm_fusion=False
        self.twin_bounce=False
        self.alt_retry=None
        self.contact=False
        self.brave_proof=None
        self.brave_right_bridge=None
        self.gardna_finish=None
        self.fusion_pick=None
        self.fusion_retry=None
        self.brave_fade=None
        self.poly_knight_fade=None
        self.contact_earth_fade=None
        self.resume_grid=()
        self.waiting=False
        self.search_retry=None
        self.fusion_source=None
        self.chain_context=None
        self.chain_target=None
        self.direct_break=None
        self.converter_proof=None
        self.observed_turn=None
        self.disruption_context=None
        self.disruption_tried=set()
        self.cyclone_ready=False
        self.cyclone_target=None
        self.cyclone_cast=None
        self.cyclone_pair=False
        self.set_turn={}
        self.trap_set=False
        self.trap_count=0
        self.traps_this_turn=0
        self.pending_trap_hand_count=None
        self.delayed_break_set=None
        self.pending_set_slot=None
        self.open_zones=self.landing=self.neos_front=self.rear_pair_back=None
        self.knight_floor=None
        self.brave_center=None
        self.neos_floor=self.pending_neos_slot=None
        self.selected_trap=None
        self.interrupt_aliases=()
        self.verified_discard_budget=0

    def observe_deck(self,frame):
        """Call on the same approved lobby image, once per new duel."""
        return bool(self.routes and self.routes.observe_deck(frame))

    def begin(self,turn):
        if self.routes:self.routes.begin()
        if self.chain_context in ('junk_converter','lethal_attack'):
            self.chain_choice=self.chain_context=self.chain_target=None
        if self.disruption_context in ('junk_converter','lethal_attack'):
            self.effect=self.disruption_context=self.chain_target=None
        self.turn=turn
        if self.direct_break:
            self.chain_choice=self.chain_context=self.chain_target=None
            self.effect=self.disruption_context=self.direct_break=None
            self.discard=False
        self.panel_pick=None
        self.converter_proof=None
        self.goal_sample=None
        self.goal_preserved=False
        self.direct_clear_sample=self.direct_clear_offer=None
        self.right_direct_sample=self.right_direct_reference=None
        self.observed_turn=turn
        self.contact=False
        self.brave_proof=None
        self.brave_right_bridge=None
        self.gardna_finish=None
        self.fusion_pick=None
        self.fusion_retry=None
        self.brave_fade=None
        self.poly_knight_fade=None
        self.contact_earth_fade=None
        self.resume_grid=()
        self.twin_bounce=False
        self.alt_retry=None
        self.extra_cover_waits=0
        self.warm_fusion=False
        self.draw_clicks={}
        self.cyclone_ready=False
        self.cyclone_target=None
        self.cyclone_cast=None
        self.cyclone_pair=False
        self.last_animation=None
        self.state='scan'
        self.tried.clear()
        self.hand_point=None
        self.rejected_hand={}
        self.closed_contact=None
        self.traps_this_turn=0
        self.pending_trap_hand_count=None
        self.delayed_break_set=None
        self.pending_set_slot=None
        self.open_zones=self.landing=self.neos_front=self.rear_pair_back=None
        self.knight_floor=None
        self.brave_center=None
        self.neos_floor=self.pending_neos_slot=None
        self.selected_trap=None
        self.attacked.clear()
        self.menu_attempts={}
        self.pending_attacker=None
        self.left_attack_menu=None
        self.shared_attack_memory={}
        self.auto_target=False
        self.closed_wall_detail=False
        self.planned_defender=None
        self.planned_defense=False
        self.summoned=False
        self.attack_power=0
        self.bounce=False
        self.empty_checks=0
        self.phase_time=None
        self.battle_entry_time=None
        self.earth_checked=False
        self.position_checked=False
        self.position_tried=set()
        self.target=None
        self.action_time=0
        self.waiting=False
        self.search_retry=None

    def _check_brave_search(self,frame,reader):
        # The first click may land while cards are sliding in. Correct only
        # our own selection on the settled battle-search confirmation panel.
        pending=self.search_retry is not None
        if (line(frame,reader,(482,538,751,570),.90)!='选择卡从你的牌组加入手卡。'
                or line(frame,reader,(921,101,1067,127),.90)!='你战斗步骤'):
            return None if pending else False
        selected=line(frame,reader,(584,232,728,268),.90)
        if not pending and selected!='奇迹接触':return False
        if selected not in ('奇迹接触','新宇结合') or line(frame,reader,(25,550,144,589),.90)!=selected:
            return None if pending else False
        slots={}
        for name,pos in card_matches(frame):
            if name not in ('instant','fusion'):continue
            x,y=round(pos[0]*1626),round(pos[1]*971)
            mid=545+107*round((x-545)/107)
            if 545<=mid<=1080 and abs(mid-x)<=3 and abs(y-639)<=3:
                slots[mid]=name,pos
        has_contact=any(name=='instant' for name,_ in slots.values())
        if pending:
            # The selected slot loses its blue border. Verify its artwork and
            # both title copies; an unchanged selection is safer than a loop.
            if selected=='新宇结合':
                return False if slots.get(self.search_retry,(None,))[0]=='fusion' else None
            if time.monotonic()-self.action_time<1.5 or not has_contact:return None
            return False
        if not has_contact:return False
        for mid,(name,pos) in slots.items():
            if name=='fusion' and card_side(frame,mid,639)=='own':
                self.search_retry=mid
                self.action_time=time.monotonic()
                return pos,'改选检索 · 新宇结合'
        return False

    def _remember_zones(self,frame,reader):
        self.open_zones=self.landing=self.neos_front=self.rear_pair_back=None
        self.knight_floor=None
        self.brave_center=None
        if (self.target not in (('set','gardna'),('set','book'),('fusion','instant'),('fusion','fusion'),
                                ('fusion','poly'),
                                ('summon','alias'),('summon','mole'),('summon','gardna'))
                or self.observed_turn!=self.turn or reader is None
                or getattr(frame,'size',None)!=(1626,971)):return
        from jaden_lane_evidence import vacant_tiles
        monster=self.target[1] in ('alias','mole','gardna')
        front=vacant_tiles(frame,521) if monster or self.target==('fusion','fusion') else {}
        rear={} if monster else vacant_tiles(frame,635)
        if self.target in (('fusion','poly'),('set','book')):
            if rear.keys()=={704,813} and _backrow_backs(frame)=={917}:
                self.rear_pair_back=_neos_floor(frame,917,680)
            elif self.target==('fusion','poly'):return
        if front or rear:
            self.open_zones=(self.turn,self.target,self.hand_point,front,rear)
        if self.target==('fusion','fusion') and not front:
            from jaden_knight_landing import KnightLanding
            self.knight_floor=KnightLanding.remember(self,frame,reader)

    def _arm_landing(self,frame,reader):
        if not self.open_zones or self.open_zones[:3]!=(self.turn,self.target,self.hand_point):return
        if (not 0<=time.monotonic()-self.action_time<=8 or self.observed_turn!=self.turn
                or (self.neos_floor and self.neos_floor[4])):return  # dedicated dark pair proof
        action,name=self.target
        labels={'fusion':('新宇结合',),'instant':('奇迹接触',),'book':('月之书',),'poly':('奇迹结合',)}
        label=line(frame,reader,(25,550,352,588),.90)
        button=(844,733,928,778) if action=='set' else (683,732,813,778)
        expected={'set':'放置','summon':'通常召唤','fusion':'发动效果'}[action]
        end=858 if name in ('alias','mole') else 728
        if (label in labels.get(name,_FUSION_NAMES.get(name,()))
                and line(frame,reader,(584,232,end,268),.90)==label
                and line(frame,reader,button,.90)==expected):
            self.landing=(name,label,time.monotonic())

    def _paired_rear_landing(self,name):
        return name=='poly' or (name=='book' and self.rear_pair_back is not None)

    def _lit_landing(self,frame,reader):
        if not self.landing or not self.open_zones:return False
        turn,target,point,front,rear=self.open_zones
        name,label,sent=self.landing
        if (self.turn!=turn or self.observed_turn!=turn or self.target!=target or self.hand_point!=point
                or self.state!='scan' or self.waiting or self.effect or self.chain_choice or self.discard
                or self.fusion_pick or self.pending_trap_hand_count is not None or self.panel_pick
                or not 0<=time.monotonic()-sent<=15):
            self.landing=None
            return False
        if getattr(frame,'size',None)!=(1626,971) or large_card(frame):return False
        monster=name in ('alias','mole','gardna','brave')
        top=521 if monster else 635
        tiles=front if monster else rear
        from jaden_lane_evidence import lit_vacancy
        pair=self._paired_rear_landing(name)
        if pair:
            # Confirm the same third slot remains covered. Both other
            # slots must now glow, but choose the clearer left vacancy.
            if (self.rear_pair_back is None or rear.keys()!={704,813} or _backrow_backs(frame)!={917}
                    or np.abs(_neos_floor(frame,917,680)-self.rear_pair_back).mean()>2
                    or not all(lit_vacancy(frame,x,635,old,rear_spill=True) for x,old in rear.items())):
                return False
            slot=704
        else:
            xs=(912,813,714) if monster else (813,704,922)
            slot=next((x for x in xs if x in tiles and lit_vacancy(frame,x,top,tiles[x])),None)
        if slot is None:return False
        if name=='brave' and (self.fusion_type!='brave' or self.materials!=['neos','mole']):return False
        if target[0]=='fusion':
            if (self.fusion_source!=target[1] or self.contact!=(target[1]=='instant')
                    or (target[1]=='fusion' and self.fusion_turn!=turn)
                    or (name=='poly' and self.fusion_turn==turn)
                    or (name!='brave' and (self.fusion_type or self.materials))):return False
        elif monster and not self.summoned:return False
        elif name=='book':
            pending=self.pending_set_slot
            if not pending or (pair and (pending[:4]!=(turn,'book',point,{917})
                                         or self.set_turn.get('book')!=turn
                                         or not 0<=sent-pending[4]<=2)):
                return False
        title=(650,307,970,337) if name in ('alias','mole','brave','book') and not pair else (715,307,920,339)
        turn_box=(973,61,1050,103)
        turn_label=line(frame,reader,turn_box,.90)
        expected_turn=f'回合{turn}'
        if (not turn_label and pair and name=='book'
                and line(frame,reader,turn_box,.76)==expected_turn
                and all(line(frame,reader,rect,.94)==expected_turn
                        for rect in ((979,63,1043,99),(984,69,1043,97)))):
            turn_label=expected_turn
        if (line(frame,reader,title,.90)!=f'选择“{label}”的状态。'
                or line(frame,reader,(25,550,352,588),.90)!=label
                or line(frame,reader,(921,101,1067,127),.90)!='你行动步骤'
                or turn_label!=expected_turn
                or (name!='brave' and not _raised_portrait(frame,name,point,rear_pair=pair))):return None
        x=709 if slot<813 else 917 if slot>813 else 813
        return px(x,566 if monster else 680),'选择高亮空位'

    def _bright_set_placement(self,frame,reader):
        # Only the exact Set command can arm this fallback. Never use it for
        # an activation, summon, effect target or an unbound landing screen.
        if self.pending_set_slot is None:return False
        turn,name,point,previous,sent=self.pending_set_slot
        if (self.target!=('set',name) or self.state!='scan' or self.turn!=turn
                or self.observed_turn!=turn or self.hand_point!=point
                or self.effect or self.chain_choice or self.waiting or time.monotonic()-sent>15):
            self.pending_set_slot=None
            return False
        if frame is None or frame.size!=(1626,971) or large_card(frame):return False
        x=_bright_backrow_slot(frame,previous|_backrow_backs(frame))
        if x is None:return False
        names={'book':('月之书','月之書'),'cyclone':('气旋','氣旋','旋风','旋風'),'trap':('雷破',)}
        label=line(frame,reader,(25,550,152,588),.90)
        if (label not in names[name] or line(frame,reader,(921,101,1067,127),.90)!='你行动步骤'
                or line(frame,reader,(973,61,1050,103),.90)!=f'回合{turn}'
                or line(frame,reader,(625,300,1000,339),.90)!=f'选择“{label}”的状态。'):
            return None
        # The selected hand portrait rises a few pixels while the grid opens.
        hand=[key for key,(u,v) in card_matches(frame,True)
              if abs(u-point[0])*1626<=12 and abs(v-point[1])*971<=32]
        if hand!=[name]:return None
        return px(x,680),'选择高亮空位'

    def _bound_neos_slot(self,frame,reader):
        # A failed generic placement may only be recovered immediately after
        # this particular spell activation or its confirmed Brave position.
        if not self.pending_neos_slot or not self.neos_floor:return False
        kind,sent=self.pending_neos_slot
        turn,point,rear,front,dark_pair=self.neos_floor
        if (self.turn!=turn or self.observed_turn!=turn or self.fusion_turn!=turn
                or self.fusion_source!='fusion' or self.target!=('fusion','fusion')
                or self.hand_point!=point or self.state!='scan' or self.contact
                or self.effect or self.chain_choice or self.discard or self.waiting
                or self.fusion_pick or self.pending_trap_hand_count is not None
                or self.pending_set_slot or time.monotonic()-sent>15):
            self.pending_neos_slot=None
            return False
        if frame is None or frame.size!=(1626,971) or large_card(frame):return False
        backs=_backrow_backs(frame)
        open_row=False
        shaded=kind=='spell' and dark_pair
        if kind=='spell':
            if self.fusion_type or self.materials:return False
            if shaded:
                if (backs!={813} or not _neos_pair_glow(frame,rear)
                        or not re.fullmatch('DEF[0-9]{3,4}',line(frame,reader,(765,615,861,639),.90))):return False
            else:
                open_row=not backs and _neos_open_row(frame,rear)
                if not open_row and not _neos_glow(frame,709,680,rear[709]):return False
            if (line(frame,reader,(25,550,152,588),.90)!='新宇结合'
                    or line(frame,reader,(715,307,920,339),.90)!='选择“新宇结合”的状态。'):return None
            if not open_row and not re.fullmatch('[0-9]{3,4}',line(frame,reader,(694,615,760,638),.90)):return None
            hand=[key for key,(u,v) in card_matches(frame,True)
                  if abs(u-point[0])*1626<=12 and abs(v-point[1])*971<=32]
            if shaded and not hand:
                # The selected centre card rises above the ordinary fan ROI.
                # Move only this re-read; keep the original matcher and x.
                lifted=frame.crop((0,-16,1626,955))
                hand=[key for key,(u,v) in card_matches(lifted,True)
                      if abs(u-point[0])*1626<=6 and abs(v-point[1])*971<=6]
            if hand!=['fusion']:return None
            slot=(813,680) if open_row else (709,680)
        elif kind=='brave':
            if self.fusion_type!='brave' or self.materials!=['neos','gardna']:return False
            if self.brave_center and (self.brave_center.turn,self.brave_center.point)==(turn,point):
                if self.panel_pick or self.fusion_retry:return None
                choice=self.brave_center.place(frame,reader)
                if choice:self.last_animation=None  # the next summon has its own dialogue
                return choice
            if not _neos_glow(frame,813,566,front):return False
            name=line(frame,reader,(25,550,352,588),.90)
            if (name not in _FUSION_NAMES['brave']
                    or line(frame,reader,(650,307,970,337),.90)!=f'选择“{name}”的状态。'):return None
            slot=(813,566)
        else:return False
        if (line(frame,reader,(921,101,1067,127),.90)!='你行动步骤'
                or line(frame,reader,(973,61,1050,103),.90)!=f'回合{turn}'):return None
        if not open_row and (backs!={813}
                or {pos for _,pos in field_stats(frame,reader)}!=(
                    {(714,607)} if shaded else {(714,607),(912,607)})):return None
        return px(*slot),'选择高亮空位'

    def _settle_break(self,frame,hand):
        # Called only on our action screen. The hand fan may expose a previously
        # hidden card, so compare copies of Break, not the total number of matches.
        count=sum(name=='trap' for name,_ in hand)
        confirmed=False
        if hand and count==self.pending_trap_hand_count-1:
            new=_backrow_backs(frame)-self.trap_before
            x=self.trap_zone
            confirmed=(len(new)==1 if x is None else x in new)
            if x==813 and frame is not None and x not in self.trap_before and not confirmed:
                # The manually selected centre flashes bottom-up before the back
                # appears. Side lanes can instead be white from a speech bubble.
                tile=np.asarray(frame.crop((x-29,641,x+29,719)))
                bright=tile.min(axis=2)>220
                confirmed=bright.mean()>.50 and bright[-18:].mean()>.93
        if confirmed:
            self.delayed_break_set=None
            self._credit_break_set()
        elif self.trap_checks<2:
            self.trap_checks+=1
            return False
        else:
            # Keep a cancelled attempt blocked, without reserving a discard.
            logging.info('雷破盖放未核实 · 不记账，不重复尝试')
        self.pending_trap_hand_count=None
        return True

    def _credit_break_set(self,late_lane=None):
        self.trap_count=min(2,self.trap_count+1)
        self.trap_set=True
        self.traps_this_turn+=1
        self.set_turn['trap']=self.turn
        if late_lane is None:
            self.tried.discard('trap')
            logging.info('雷破盖放已核实 · 本回合第 %d 张',self.traps_this_turn)
        else:
            # The old short hold released already. Credit the proven card,
            # but never re-open the action or authorize a retry.
            logging.info('雷破盖放延迟核实 · 本回合第 %d 张 槽 %d',self.traps_this_turn,late_lane)

    def _observe_delayed_break(self,frame,reader,top,turn):
        saved=self.delayed_break_set
        if saved is None:return
        if (turn!=self.turn or self.observed_turn!=turn or saved.turn!=turn
                or not 0<=time.monotonic()-saved.sent<=8 or self.trap_count>=2):
            self.delayed_break_set=None
            return
        lane=saved.check(frame,reader,top)
        if lane is False or (lane is not None and self.trap_zone not in (None,lane)):
            self.delayed_break_set=None
        elif lane is not None and self.pending_trap_hand_count is None:
            self.delayed_break_set=None
            self._credit_break_set(lane)

    def _cancel_panel(self,label,point=None):
        # Retain proof while waiting for the next frame, never after the
        # controller commits to leave the window or begins a new turn.
        self.panel_pick=None
        return (point or px(515,927)),label

    def _direct_break_choice(self,frame,reader,guarded):
        # Cost is already paid. Neither the strongest monster nor the first
        # legal card is a substitute for the attack that armed this receipt.
        turn,lane,art=self.direct_break
        if (turn!=self.observed_turn or turn==self.turn
                or line(frame,reader,(973,61,1050,103),.90)!=f'回合{turn}'
                or line(frame,reader,(921,101,1067,127),.90)!='对手战斗步骤'
                or _picker_heading(frame,reader)!=('destroy','选择卡并将其破坏。')):return None
        ready=_picker_ready(frame)
        if ready is None:return None
        if ready:
            # A blue button alone may refer to an old or preselected slot.
            if self._same_panel_pick(frame,reader,'destroy'):
                self.effect=self.direct_break=self.disruption_context=self.panel_pick=None
                self.state='scan'
                return px(811,901),'确认干扰目标'
        elif np.abs(_attack_strip(frame,lane)-art).mean()<8:
            pos=target_slot(frame,reader,100000,preferred=lane,strict=True)
            if pos and _picker_slot(pos) in legal_enemy_slots(frame):
                if not self.panel_pick:
                    self.action_time=time.monotonic()
                    return self._remember_panel(frame,pos,'destroy','雷破 · 拦截直击怪兽',guarded)
                if (self.panel_pick[:3]==('destroy',turn,_picker_slot(pos))
                        and time.monotonic()-self.action_time<1.5):return None
        if line(frame,reader,(482,903,542,945),.90)=='取消':
            self.effect=self.direct_break=self.disruption_context=None
            return self._cancel_panel('取消未核实的雷破直击目标')
        if lane not in self.disruption_tried:
            self.disruption_tried.add(lane)
            logging.warning('direct-break: 请接手，直击目标未核实且不能取消 turn=%s lane=%s',turn,lane)
        return None

    def _cyclone_cast_current(self):
        return bool(self.cyclone_cast and self.cyclone_cast[0]==self.turn==self.observed_turn
                    and 0<=time.monotonic()-self.cyclone_cast[1]<=18)

    def _cyclone_warm_heading(self,frame,reader,ready):
        """Only retry the exact Shark-frame OCR error on our bound spell."""
        if (self.effect!='cyclone' or not self._cyclone_cast_current() or self.state!='scan'
                or self.target!=('support','cyclone') or self.disruption_context
                or self.discard or self.waiting or self.panel_pick or self.fusion_pick
                or self.chain_choice or 'cyclone' not in self.tried
                or (ready and not self.cyclone_pair)
                or (not ready and (self.cyclone_target or self.disruption_tried))
                or line(frame,reader,(1245,812,1398,833),.90) not in ('发动[气旋]','发动[氣旋]')
                or (not ready and line(frame,reader,(25,550,152,588),.90) not in ('气旋','氣旋'))):
            return None
        expected='选择卡并将其破坏。'
        wide=line(frame,reader,(482,538,881,570),.80)
        if (wide not in (expected,'选择卡并得其破坏。')
                or any(line(frame,reader,box,.90)!=expected
                       for box in ((482,538,651,570),(488,538,645,568)))
                or (not ready and not _cyclone_pair_field(frame))
                or not _cyclone_set_pair(frame,ready)):return None
        return expected

    def _cyclone_zoom_proof(self,frame,reader,slot,ready):
        """The live single-enemy destruction picker can zoom after selection."""
        from duel_layout_evidence import opaque_picker_rails
        if (reader is None or self.effect!='cyclone' or not self._cyclone_cast_current()
                or self.state!='scan' or self.target!=('support','cyclone')
                or self.cyclone_pair or self.disruption_context or self.discard or self.waiting
                or self.panel_pick or self.fusion_pick or self.chain_choice
                or 'cyclone' not in self.tried or not opaque_picker_rails(frame)
                or large_card(frame) or _picker_ready(frame) is not ready
                or _picker_heading(frame,reader)!=('destroy','选择卡并将其破坏。')
                or line(frame,reader,(973,61,1050,103),.88)!=f'回合{self.turn}'
                or line(frame,reader,(921,101,1067,127),.90)!='你行动步骤'
                or line(frame,reader,(1243,811,1360,837),.90) not in ('发动[气旋]','发动[氣旋]')
                or line(frame,reader,(25,550,152,588),.90) not in ('气旋','氣旋')
                or line(frame,reader,(745,882,883,927),.75)!='确认'
                or legal_enemy_slots(frame)!=[slot] or _selected_enemy(frame,*slot)!=ready):return None
        x,y=slot
        art=np.asarray(frame.crop((x-26,y-42,x+26,y+48)),dtype=np.int16)
        badge=np.asarray(frame.crop((x-39,y+28,x-18,y+59)),dtype=np.int16)
        r,g,b=art.transpose(2,0,1)
        br,bg,bb=badge.transpose(2,0,1)
        if ((art.max(axis=2)<67).mean()<=.55 or ((r>g+34)&(g>b+8)).mean()<=.12
                or ((br>160)&(br>bg+25)&(bb<135)).sum()<170):return None
        own={}
        for cy in (639,757):
            for cx in (545,652,759,866,973,1080):
                if (cx,cy)==slot:continue
                if (_selected_own_slot(frame,cx,cy-1)
                        or _picker_marked(frame,cx,cy,'own')):return None
                if card_side(frame,cx,cy)=='own':
                    own[cx,cy]=_fusion_art(frame,cx,cy)
        # Do not borrow an anchor from the newly zoomed playing field.
        return (art,badge,own) if own else None

    def _same_cyclone_zoom(self,frame,reader,slot,proof):
        if proof is None:return False
        now=self._cyclone_zoom_proof(frame,reader,slot,True)
        if not now:return False
        art,badge,own=proof
        return (_same_shaded_art(art,now[0],16,.935)
                and _same_shaded_art(badge,now[1],6,.97) and own.keys()==now[2].keys()
                and all(np.abs(tile-now[2][p]).mean()<=4 for p,tile in own.items()))

    def _cyclone_choice(self,frame,reader,title):
        # Only Cyclone's own destruction prompt restricts the grid to spells
        # and traps. Never treat an arbitrary highlighted footer as permission.
        if not title.startswith(('选择卡并将其破坏','选择要破坏的卡','选择要破坏的魔法')):return None
        slots=legal_enemy_slots(frame)
        enabled=bool(blue_ratio(frame,(681,876,944,926))>.61)
        circle=self.disruption_context=='circle'
        # The camera can zoom in on the selected card. Never reuse fixed mat
        # coordinates then. The same menu and the actual picked red portrait
        # remain mandatory; never drift to the generic forced-own recovery.
        if self.cyclone_pair and (not self._cyclone_cast_current()
                or line(frame,reader,(921,101,1067,127),.90)!='你行动步骤'
                or _picker_ready(frame) is not enabled
                or not _cyclone_set_pair(frame,ready=enabled)):return None
        if not slots:
            cancel=line(frame,reader,(482,903,542,945),.90)
            if cancel=='取消':
                self.effect=self.cyclone_target=self.disruption_context=None
                return self._cancel_panel('取消未核实的气旋目标')
            if (cancel or self.effect!='cyclone' or self.cyclone_target is not None or circle
                    or self.turn!=self.observed_turn or self.discard):return None
            own=_only_own_set_card(frame,reader,self.turn,enabled)
            if not own:return None
            if not enabled:
                if (545,639) in self.disruption_tried:return None
                self.disruption_tried.add((545,639))
                return px(545,639),'气旋已发动无可取消 · 选择唯一己方盖牌'
            self.effect=self.disruption_context=None
            self.state='scan'
            if own=='trap':
                self.trap_count=max(0,self.trap_count-1)
                self.trap_set=bool(self.trap_count)
            return px(811,901),'气旋已发动无可取消 · 确认唯一己方盖牌'
        if enabled and self.cyclone_target is None:
            # If the client has preselected our card but also offers an enemy,
            # only move the highlight. Never confirm an untracked enemy pick.
            if any(_selected_enemy(frame,*s) for s in slots):return None
        elif enabled:
            slot,portrait,zoom=self.cyclone_target
            if slot not in slots or not _selected_enemy(frame,*slot):return None
            x,y=slot
            current=np.asarray(frame.crop((x-19,y-19,x+19,y+19)),dtype=np.int16)
            if np.abs(current-portrait).mean()>10 and not self._same_cyclone_zoom(frame,reader,slot,zoom):return None
            if not circle or is_circle(line(frame,reader,(584,232,980,268),.74)):
                self.effect=self.cyclone_target=self.disruption_context=self.cyclone_cast=None
                self.cyclone_pair=False
                self.state='scan'
                return px(811,901),'确认干扰目标'
            if time.monotonic()-self.action_time<.45:return None
        elif self.cyclone_target is not None:
            return None
        remaining=[slot for slot in slots if slot not in self.disruption_tried]
        if remaining:
            x,y=slot=remaining[0]
            zoom=self._cyclone_zoom_proof(frame,reader,slot,False) if not enabled and len(slots)==1 else None
            self.cyclone_target=(slot,np.asarray(frame.crop((x-19,y-19,x+19,y+19)),dtype=np.int16),zoom)
            self.disruption_tried.add(slot)
            self.action_time=time.monotonic()
            return px(x,y),'查找黑魔导阵' if circle else '选择对手卡片'
        if line(frame,reader,(482,903,542,945),.90)=='取消':
            self.effect=self.cyclone_target=self.disruption_context=None
            return self._cancel_panel('取消未核实的气旋目标')
        return None

    def _retarget_twin(self,frame,reader):
        if (self.state not in ('battle','attack_target') or self.observed_turn!=self.turn
                or self.pending_attacker not in self.attacked or self.attack_power<=3000
                or self.planned_defense or self.bounce):return None
        slots=legal_enemy_slots(frame)
        if len(slots)!=2:return None
        selected=[s for s in slots if _selected_enemy(frame,*s)]
        if len(selected)!=1 or not _dragon_slot(frame,reader,selected[0],'twin'):return None
        other=next(s for s in slots if s!=selected[0])
        if (not _dragon_slot(frame,reader,other,'alternative')
                or known_battle_wall(line(frame,reader,(25,550,204,589),.90))!='twin'
                or '不会因战斗被破坏' not in line(frame,reader,(586,425,1019,454),.90)):
            return None
        # This only selects the candidate. The next frame must independently
        # show its current name, attack and highlighted enemy portrait.
        self.alt_retry=other
        self.action_time=time.monotonic()
        return px(*other),'改选攻击对象 · 核实青眼亚白龙'

    def _brave_contact_page(self,frame,reader):
        return (self.contact and self.fusion_source=='instant' and self.fusion_type=='brave'
                and self.turn and self.observed_turn==self.turn and self.state=='scan'
                and not self.effect and not self.chain_choice and frame is not None
                and frame.size==(1626,971) and not phase_visible(frame) and not large_card(frame)
                and line(frame,reader,(973,61,1050,103),.90)==f'回合{self.turn}'
                and line(frame,reader,(921,101,1067,127),.90)=='你行动步骤'
                and line(frame,reader,(1243,811,1360,837),.90)=='发动[奇迹接触]'
                and _fusion_prompt(frame,reader,'instant')
                and line(frame,reader,(745,882,883,927),.90)=='确认')

    def _brave_fusion_page(self,frame,reader,*,second_footer=False):
        # A sixth selectable portrait can cover the phase-button ROI, so
        # verify the written step, not the underlying phase-button colour.
        return (self.fusion_source=='fusion' and self.fusion_type=='brave' and not self.contact
                and self.turn and self.turn==self.fusion_turn==self.observed_turn
                and self.state=='scan' and not self.effect and not self.chain_choice
                and frame is not None and frame.size==(1626,971) and not large_card(frame)
                and line(frame,reader,(973,61,1050,103),.90)==f'回合{self.turn}'
                and line(frame,reader,(921,101,1067,127),.90)=='你行动步骤'
                and _fusion_prompt(frame,reader,'fusion',
                                   confirming=self.waiting and self.fusion_pick is not None)
                and (line(frame,reader,(745,882,883,927),.90)=='确认'
                     or (second_footer and _picker_ready(frame) is False
                         and line(frame,reader,(745,882,883,927),.72)=='确认'
                         and all(line(frame,reader,rect,.98)=='确认'
                                 for rect in ((784,886,842,915),(792,885,847,918)))))
                and any(line(frame,reader,rect,.90)=='发动[新宇结合]'
                        for rect in ((1243,811,1360,837),(1243,596,1360,622))))

    def _verified_brave_slots(self,frame,reader,title,cards):
        contact=self.fusion_source=='instant'
        prompt='选择怪兽移回其拥有者的牌组' if contact else '选择卡送去墓地'
        if (title.rstrip('。')!=prompt or self.contact!=contact or self.waiting
                or self.state!='scan' or self.effect or self.chain_choice
                or not self.turn or self.turn!=self.observed_turn
                or (not contact and self.fusion_turn!=self.turn)
                or frame is None or frame.size!=(1626,971) or large_card(frame)
                or line(frame,reader,(921,101,1067,127),.90)!='你行动步骤'
                or line(frame,reader,(973,61,1050,103),.80)!=f'回合{self.turn}'):return []
        previous='neos' if self.materials else 'brave'
        if line(frame,reader,(25,550,352,588),.90) not in _FUSION_NAMES[previous]:return []
        a=np.asarray(frame.crop((692,883,931,919)),dtype=np.int16)
        if ((np.ptp(a,axis=2)<12)&(a[:,:,1]>25)&(a[:,:,1]<135)).mean()<.75:return []
        allowed={'hand','field','grave' if contact else 'deck'}
        verified=[]
        for key,pos in cards:
            if key not in _BRAVE_LEVELS or (key=='neos')==bool(self.materials):continue
            u,v=pos[0]*1626,pos[1]*971
            x=545+107*round((u-545)/107)
            y=638 if v<698 else 757
            if (545<=x<=1080 and abs(u-x)<=3 and abs(v-y)<=3
                    and card_side(frame,x,y)=='own' and _material_zone(frame,x,y) in allowed
                    and line(frame,reader,(x+3,y-55,x+20,y-32),.90)==_BRAVE_LEVELS[key]):
                verified.append((key,pos))
        return verified

    def _remember_fusion_pick(self,frame,reader,name,pos,extra):
        source=self.fusion_source
        x=545+107*round((pos[0]*1626-545)/107)
        y=638 if pos[1]*971<698 else 757
        if (source not in ('fusion','instant','poly') or self.contact!=(source=='instant')
                or not 545<=x<=1080 or abs(pos[0]*1626-x)>3 or abs(pos[1]*971-y)>3
                or card_side(frame,x,y)!='own'):return False
        zone=_material_zone(frame,x,y)
        if not extra:
            # Extra-deck labels are not material-zone evidence. Conversely
            # every material must have a legal zone for this specific spell.
            zones={'poly':('grave','field'),'instant':('grave','hand','field'),
                   'fusion':('deck','hand','field')}
            if (self.materials not in ([],['neos']) or (name=='neos')==bool(self.materials)
                    or zone not in zones[source] or name not in _BRAVE_LEVELS
                    or line(frame,reader,(x+3,y-55,x+20,y-32),.90)!=_BRAVE_LEVELS[name]):return False
        self.fusion_pick=(self.turn,source,name,x,y,zone,_fusion_art(frame,x,y),name if extra else self.fusion_type)
        return True

    def _same_faded_brave(self,frame):
        # The Neos Fusion overlay or the pulsing highlight can be faint.
        # Keep the original receipt, never an interchangeable copy.
        from duel_layout_evidence import opaque_picker_rails
        if not self.brave_fade or self.target!=('fusion','fusion'):return False
        receipt,icon=self.brave_fade
        if (receipt.pick is not self.fusion_pick or time.monotonic()-receipt.sent>15
                or self.discard or self.resume_grid or (self.routes and self.routes.active)
                or not opaque_picker_rails(frame) or _picker_ready(frame) is not True):return False
        _,source,key,x,y,zone,_,target=receipt.pick
        if (source,key,target)!=('fusion','brave','brave') or zone not in (None,'deck'):return False
        def matches(a,b,threshold):
            return (min(a.std(),b.std())>10 and np.abs(a-b).mean()<24
                    and np.corrcoef(a.ravel(),b.ravel())[0,1]>threshold)
        if not matches(icon,_extra_icon(frame,x,y),.98):return False
        grid=_FusionRetry._grid(frame)
        if grid.keys()!=receipt.grid.keys() or (x,y) not in grid:return False
        marked=[]
        for p,(side,origin,portrait) in grid.items():
            old_side,old_origin,art=receipt.grid[p]
            if (old_side!='own' or side=='enemy' or origin!='deck'
                    or not matches(art,portrait,.97)):return False
            # A clear initial EX badge is not evidence of a fading overlay.
            # Keep the ordinary art tolerance on *every* slot in this case.
            if zone=='deck' and (old_origin!='deck' or np.abs(art-portrait).mean()>4):return False
            if _selected_own_slot(frame,*p) or _picker_marked(frame,*p,'own'):marked.append(p)
        return (marked==[(x,y)] and [name for name,(u,v) in card_matches(frame,extra=True)
                if abs(u*1626-x)<=3 and abs(v*971-y)<=3]==['brave'])

    def _same_brave_preview(self,frame,reader):
        """A preview can relight both Brave copies, not change the chosen slot."""
        from duel_layout_evidence import opaque_picker_rails
        if not self.brave_fade or self.target!=('fusion','fusion'):return False
        receipt,icon=self.brave_fade
        if (receipt.pick is not self.fusion_pick or not 0<=time.monotonic()-receipt.sent<=15
                or self.discard or self.resume_grid or (self.routes and self.routes.active)
                or not opaque_picker_rails(frame) or _picker_ready(frame) is not True
                or line(frame,reader,(1243,811,1360,837),.90)!='发动[新宇结合]'
                or line(frame,reader,(584,232,980,268),.90) not in _FUSION_NAMES['brave']):
            return False
        _,source,key,x,y,zone,_,target=receipt.pick
        if (source,key,target,zone)!=('fusion','brave','brave','deck'):return False
        picked=(x,y)
        grid=_FusionRetry._grid(frame)
        if grid.keys()!=receipt.grid.keys() or len(grid)!=3 or picked not in grid:return False
        anchor,*copies=sorted(grid)
        if picked not in copies or not all(p[1]==y for p in grid):return False
        if [p for p in grid if _selected_own_slot(frame,*p) or _picker_marked(frame,*p,'own')]!=[picked]:
            return False
        old_glyph=icon[4:24,2:22]
        glyph=_extra_icon(frame,*picked)[4:24,2:22]
        if old_glyph.std()<10 or np.abs(glyph-old_glyph).mean()>4:return False
        for p,(side,origin,art) in grid.items():
            old_side,old_origin,old=receipt.grid[p]
            if (old_side!='own' or (side!='own' and not (p==picked and side is None))
                    or origin!='deck' or old_origin not in (None,'deck')):return False
            if p==anchor:
                if old_origin!='deck' or np.abs(art-old).mean()>4:return False
            elif not _same_shaded_art(old,art,18,.975):return False
        known={_picker_slot(pos):name for name,pos in card_matches(frame,extra=True)}
        return (known.get(_picker_slot(px(*anchor)))=='knight'
                and all(known.get(_picker_slot(px(*p)))=='brave' for p in copies))

    def _remember_poly_knight_fade(self,frame,reader):
        receipt=self.fusion_retry
        slots=((545,638),(652,638),(759,638),(866,638))
        if (not receipt or receipt.pick[1:6]!=('poly','knight',652,638,'deck')
                or self.target!=('fusion','poly') or receipt.grid.keys()!=set(slots)
                or tuple(receipt.grid[p][:2] for p in slots)!=(
                    ('own','deck'),('own','deck'),('own',None),('own',None))
                or line(frame,reader,(1243,811,1360,837),.90)!='发动[奇迹结合]'):
            return
        self.poly_knight_fade=(receipt,{p:_extra_icon(frame,*p) for p in slots})

    def _same_poly_knight_fade(self,frame,reader):
        from duel_layout_evidence import opaque_picker_rails
        receipt,icons=self.poly_knight_fade
        if (receipt.pick is not self.fusion_pick or not 0<=time.monotonic()-receipt.sent<=15
                or self.target!=('fusion','poly') or self.discard or self.resume_grid
                or (self.routes and self.routes.active)
                or not opaque_picker_rails(frame) or _picker_ready(frame) is not True
                or line(frame,reader,(1243,811,1360,837),.90)!='发动[奇迹结合]'
                or line(frame,reader,(584,232,826,268),.95) not in _FUSION_NAMES['knight']):
            return False
        # Gold is visible early; the later pulse keeps a marked blue frame.
        # Either is evidence only on the original, uniquely marked slot.
        grid=_FusionRetry._grid(frame)
        if grid.keys()!=receipt.grid.keys():return False
        picked=(652,638)
        marked=[p for p in grid if _selected_own_slot(frame,*p) or _picker_marked(frame,*p,'own')]
        if marked!=[picked]:return False
        for p,(side,zone,art) in grid.items():
            if (side!='own' and (p!=picked or side is not None)) or zone!='deck':return False
            old=receipt.grid[p][2]
            badge=_extra_icon(frame,*p)
            old_badge=icons[p]
            if p==(545,638):
                # The left anchor is untouched by the fading preview.
                if np.abs(art-old).mean()>4 or np.abs(badge-old_badge).mean()>4:return False
                continue
            # Raw card pixels change in the preview; contrast structure and
            # the EX glyph must survive in this exact physical card slot.
            chosen=p==picked
            for a,b,maximum,minimum in ((old,art,22 if chosen else 20,.975 if chosen else .963),
                                        (old_badge,badge,10 if chosen else 28,.975 if chosen else .99)):
                if (min(a.std(),b.std())<10 or np.abs(a-b).mean()>maximum
                        or np.corrcoef(a.ravel(),b.ravel())[0,1]<minimum):return False
        known={_picker_slot(pos):k for k,pos in card_matches(frame,extra=True)}
        return (known.get((652,639))=='knight'
                and sum(k=='knight' for k in known.values())==1
                and all(known.get((x,639))=='brave' for x in (759,866)))

    def _same_contact_earth(self,frame,reader):
        """Miracle Contact: the original EX portrait can pulse green or blue."""
        from duel_layout_evidence import opaque_picker_rails
        receipt,badge=self.contact_earth_fade
        if (receipt.pick is not self.fusion_pick or not 0<=time.monotonic()-receipt.sent<=15
                or self.target!=('fusion','instant') or self.fusion_turn==self.turn
                or self.discard or self.resume_grid or (self.routes and self.routes.active)
                or not opaque_picker_rails(frame) or _picker_ready(frame) is not True
                or line(frame,reader,(1243,811,1360,837),.90)!='发动[奇迹接触]'):return False
        slot=receipt.pick[3:5]
        grid=_FusionRetry._grid(frame)
        if grid.keys()!=receipt.grid.keys() or slot not in grid:return False
        marked=[p for p in grid if _selected_own_slot(frame,*p) or _picker_marked(frame,*p,'own')]
        if marked!=[slot]:return False
        shaded=anchor=False
        for p,(side,zone,art) in grid.items():
            old_side,old_zone,old_art=receipt.grid[p]
            if (old_side!='own' or (side!='own' and not (p==slot and side is None))
                    or zone!=old_zone):return False
            if np.abs(art-old_art).mean()>4:
                if not _same_shaded_art(old_art,art,10,.985):return False
                shaded=True
            elif p!=slot:anchor=True
        if shaded and (not anchor or line(frame,reader,(584,232,980,268),.90) not in _FUSION_NAMES['earth']):
            return False
        # Check the EX glyph inside the animated frame; it may not classify
        # as a regular deck-zone icon even on the unselected portrait.
        icon=_extra_icon(frame,*slot)[4:24,2:22]
        if badge.std()<10 or np.abs(icon-badge).mean()>4:return False
        known=[_picker_slot(pos) for name,pos in card_matches(frame,extra=True) if name=='earth']
        return known==[_picker_slot(px(*slot))]

    def _confirm_fusion_pick(self,frame,reader):
        turn,source,key,x,y,zone,art,target=self.fusion_pick
        extra=target==key
        contact=source=='instant'
        if (not self.waiting or self.fusion_type!=target or self.fusion_source!=source
                or self.materials!=([] if extra else ['neos'] if key=='neos' else ['neos',key])
                or self.contact!=contact or self.state!='scan' or self.effect or self.chain_choice
                or not turn or turn!=self.turn or turn!=self.observed_turn
                or (source=='fusion' and self.fusion_turn!=turn)
                or frame is None or frame.size!=(1626,971) or large_card(frame)
                or blue_ratio(frame,(681,876,944,926))<=.61
                or line(frame,reader,(921,101,1067,127),.90)!='你行动步骤'
                or not _fusion_prompt(frame,reader,'extra' if extra else source,confirming=not extra)
                or (line(frame,reader,(745,882,883,927),.58)!='确认'
                    and line(frame,reader,(758,884,868,925),.55)!='确认')):return None
        earth_pick=bool(contact and target=='earth' and extra and self.contact_earth_fade)
        turn_box=(973,61,1050,103)
        if line(frame,reader,turn_box,.80)!=f'回合{turn}':
            # The wide T8 label reads correctly but just below .80. Require
            # agreement with BOTH compact crops, also on the ensuing materials.
            if (not contact or target!='earth' or self.target!=('fusion','instant')
                    or self.fusion_turn==turn or (extra and not earth_pick)
                    or line(frame,reader,turn_box,.76)!=f'回合{turn}'
                    or not all(line(frame,reader,box,.94)==f'回合{turn}'
                               for box in ((979,63,1043,99),(984,69,1043,97)))):return None
        selected=[(cx,cy) for cy in (638,757) for cx in (545,652,759,866,973,1080)
                  if _selected_own_slot(frame,cx,cy)]
        same=(selected==[(x,y)] and card_side(frame,x,y)!='enemy'
              and _material_zone(frame,x,y)==zone and np.abs(_fusion_art(frame,x,y)-art).mean()<=4)
        named=_fusion_name(frame,reader,key)
        poly_knight=bool(self.poly_knight_fade and self.poly_knight_fade[0].pick is self.fusion_pick)
        preview_brave=False
        if earth_pick:
            if not named or not self._same_contact_earth(frame,reader):return None
        elif poly_knight:
            if not named or not self._same_poly_knight_fade(frame,reader):return None
        elif not (same and named):
            if not self._same_faded_brave(frame):
                if not named or not self._same_brave_preview(frame,reader):return None
                preview_brave=True
            if not named:
                # The translucent wide heading picked up a trailing horizontal
                # stroke. Only a bound, unchanged EX grid permits this re-read.
                left=line(frame,reader,(25,550,352,588),.95)
                if (zone!='deck' or left not in _FUSION_NAMES['brave']
                        or line(frame,reader,(584,232,980,268),.90)!=left+'一'
                        or not all(line(frame,reader,(584,232,end,268),.95)==left
                                   for end in (826,854))):return None
        if self.resume_grid:
            # Two different duels can have a deck Neos in the same first
            # slot. A handoff receipt must still be the SAME material grid.
            if self._early_fusion_window(frame,reader) is not True:return None
            for a,b,origin,image in self.resume_grid:
                if _material_zone(frame,a,b)!=origin:return None
                if origin is None:
                    if card_side(frame,a,b) is not None:return None
                elif ((a,b)!=(x,y) and card_side(frame,a,b)!='own'
                      or np.abs(_fusion_art(frame,a,b)-image).mean()>4):return None
        # The selected hand copy's star outline sometimes moves up a pixel.
        level=line(frame,reader,(x+3,y-55,x+20,y-32),.90)
        if not level and zone=='hand':
            level=line(frame,reader,(x+3,y-56,x+20,y-33),.90)
        if level!=('7' if extra else _BRAVE_LEVELS[key]):return None
        strict=target=='brave' and source in _BRAVE_MATERIAL_RANK
        second_deck=bool(strict and source=='fusion' and key=='alias' and self.brave_proof
                         and self.brave_proof[0] in _SECOND_DECK_BRAVE)
        if strict and key==('gardna' if contact else 'alias'):
            if source=='fusion' and self.brave_proof in (('spare-field-mole',turn,source),
                                                         ('spare-field-gardna',turn,source)):
                # The alternative was verified before the click. The selected
                # Alius must still be that exact deck copy, not hand or field.
                if zone!='deck' or not self._brave_fusion_page(frame,reader):return None
            elif second_deck:
                bound=self._brave_second_deck(frame,reader,card_matches(frame),confirming=True)
                if not bound or self.brave_proof!=(bound,turn,source):return None
            elif not self._last_brave_material(frame,reader,card_matches(frame),True):return None
        self.brave_proof=None
        if key=='neos' and zone!='deck':self.gardna_finish=None
        if strict and key=='neos' and (self._brave_contact_page if contact else self._brave_fusion_page)(frame,reader):
            self.brave_proof=('neos',turn,source)
        self.fusion_retry=(None if poly_knight or second_deck or earth_pick or preview_brave
                           else _FusionRetry.arm(self,frame,reader,True))
        if self.routes:self.routes.receipt(self.fusion_pick)
        self.fusion_pick=None
        self.brave_fade=self.poly_knight_fade=self.contact_earth_fade=None
        self.resume_grid=()
        self.waiting=False
        if extra:self.extra_cover_waits=0
        if len(self.materials)==2:self.warm_fusion=False
        return px(811,901),'确认选择'

    def _last_brave_material(self,frame,reader,cards,enabled):
        contact=self.fusion_source=='instant'
        key='gardna' if contact else 'alias'
        if (self.brave_proof!=(key if enabled else 'neos',self.turn,self.fusion_source)
                or self.waiting!=enabled or self.materials!=(['neos',key] if enabled else ['neos'])
                or not (self._brave_contact_page if contact else self._brave_fusion_page)(frame,reader)):
            return False
        if contact:
            # A dim background portrait can match between cells (x=961
            # instead of 973). Both its footprint and the entire unused
            # grid below must be empty. An aligned unknown never qualifies.
            def dark_miss(pos):
                x,y=round(pos[0]*1626),round(pos[1]*971)
                cx=545+107*round((x-545)/107)
                return (545<=cx<=1080 and 3<abs(x-cx)<=15 and min(abs(y-639),abs(y-757))<=3
                        and np.asarray(frame.crop((x-37,y-50,x+38,y+50))).max()<=90)
            cards=[(name,pos) for name,pos in cards if not dark_miss(pos)]
        if not cards or len(cards)>(2 if contact else 3):return False
        for i,(name,(u,v)) in enumerate(cards):
            x=545+107*i
            if (name!=key or abs(u*1626-x)>3 or abs(v*971-638)>3
                    or line(frame,reader,(x+3,583,x+20,606),.90)!=_BRAVE_LEVELS[key]
                    or ((not enabled or i) and card_side(frame,x,638)!='own')):return False
            if contact:
                zone=_material_zone(frame,x,638)
                if zone=='grave':
                    if not _grave_badge(frame):return False
                elif zone!='hand' or len(cards)!=1:return False
            elif _material_zone(frame,x,638) not in ('deck','hand','field'):return False
        # Do not demote an unreadable or obscured alternative to "no choice".
        for cy in (639,757):
            for cx in (545,652,759,866,973,1080):
                if cy==639 and cx<545+107*len(cards):continue
                if np.asarray(frame.crop((cx-37,cy-50,cx+38,cy+50))).max()>90:return False
        if enabled:
            return (_selected_own_first(frame) and blue_ratio(frame,(681,876,944,926))>.80
                    and _fusion_name(frame,reader,key))
        a=np.asarray(frame.crop((692,883,931,919)),dtype=np.int16)
        gray=(np.ptp(a,axis=2)<12)&(a[:,:,1]>25)&(a[:,:,1]<135)
        return (gray.mean()>.80 and card_side(frame,545,638)=='own'
                and line(frame,reader,(25,550,352,588),.90)=='元素一英雄新宇侠')

    def _brave_second_deck(self,frame,reader,cards,*,confirming=False):
        """Recover a bound Neos Fusion second material, never a free-form pick."""
        from duel_layout_evidence import opaque_picker_rails
        turn=self.turn
        if (not turn or turn<3 or self.target!=('fusion','fusion')
                or self.waiting!=confirming or self.materials!=(['neos','alias'] if confirming else ['neos'])
                or not self.routes or not self.routes.approved or self.routes.active
                or self.discard or self.resume_grid or self.panel_pick
                or not self.brave_proof or self.brave_proof[1:]!=(turn,'fusion')
                or not self._brave_fusion_page(frame,reader,second_footer=not confirming)
                or not opaque_picker_rails(frame) or _picker_ready(frame) is not confirming):
            return None
        first=(545,638)
        if confirming:
            if (not self.fusion_pick or self.fusion_pick[:6]!=(turn,'fusion','alias',*first,'deck')
                    or self.fusion_pick[7]!='brave' or not _fusion_name(frame,reader,'alias')):return None
        elif (self.brave_proof[0]!='neos' or self.fusion_pick
                or line(frame,reader,(25,550,352,588),.90) not in _FUSION_NAMES['neos']):
            return None
        slots=tuple((x,y) for y in (638,757) for x in (545,652,759,866,973,1080))
        if [p for p in slots if _selected_own_slot(frame,*p)]!=([first] if confirming else []):
            return None

        def dark(x,y):
            return np.asarray(frame.crop((x-37,y-50,x+38,y+50))).max()<=90

        aliases=[]
        for name,p in cards:
            slot=_picker_slot(p)
            if slot is None:
                # A dim mat patch around x961–963 looked like Flare. Reject
                # aligned or bright unrecognised cards; the WHOLE unused grid
                # and this shifted portrait footprint must still be dark.
                x,y=round(p[0]*1626),round(p[1]*971)
                if name!='flare' or not 3<abs(x-973)<=14 or abs(y-639)>3 or not dark(x,y):
                    return None
                continue
            x,y=slot
            side=card_side(frame,x,638)
            if (name!='alias' or y!=639 or _material_zone(frame,x,638)!='deck'
                    or line(frame,reader,(x+3,583,x+20,606),.90)!='4'
                    or (side!='own' and not (confirming and x==545 and side is None))):
                return None
            aliases.append((x,638))

        if aliases==list(slots[:2]):
            kind='deck-alius-pair'
            occupied=set(aliases)
        elif aliases==list(slots[:3]):
            if not self._brave_horizontal_gardna(frame,reader):return None
            kind='deck-alius-set-gardna'
            occupied=set(slots[:4])
        else:return None
        if any(card_side(frame,x,y) is not None or _material_zone(frame,x,y) is not None
               or not dark(x,y) or (y==638 and not dark(x,y+1))
               for x,y in slots if (x,y) not in occupied):
            return None
        return kind

    @staticmethod
    def _brave_horizontal_gardna(frame,reader):
        # Preserve the verified field copy rather than spending it as a
        # substitute for a deck Alius. Rotation aligns the field picker art
        # with the known upright Necro Gardna art, not with the board behind.
        from jaden_route_vision import _match
        x=866
        if (card_side(frame,x,638)!='own' or _material_zone(frame,x,638)!='field'
                or line(frame,reader,(869,583,886,606),.90)!='3'):
            return False
        for dx in (-53,53):
            a=np.asarray(frame.crop((x+dx-3,611,x+dx+4,665)),dtype=np.int16)
            r,g,b=a.transpose(2,0,1)
            if ((b>95)&(b>r+65)&(b>g+48)).mean(axis=0).max()<=.69:return False
        art=frame.crop((x-51,605,x+53,678)).rotate(-90,expand=True)
        return _match(art,33,45,17,17,'7970df5a151632332143fde0dd017eec',22)

    def _brave_first_footer(self,frame,reader):
        # The grey T2 footer can pad "确认" with spaces. This is only a
        # reread of a disabled control on the actual first-material grid,
        # never permission to confirm or to adopt an external selection.
        if (self.turn!=2 or self.target!=('fusion','fusion') or not self.warm_fusion
                or self.fusion_type!='brave' or self.materials or self.waiting
                or self.fusion_pick or self.brave_proof or self.resume_grid
                or _picker_ready(frame) is not False
                or line(frame,reader,(745,882,883,927),.75)!='确认'
                or not _fusion_prompt(frame,reader,'fusion')
                or line(frame,reader,(25,550,352,588),.90) not in _FUSION_NAMES['brave']
                or not all(line(frame,reader,rect,.98)=='确认'
                           for rect in ((784,886,842,915),(792,885,847,918)))):
            return False
        if any(_selected_own_slot(frame,x,y) for y in (638,757)
               for x in (545,652,759,866,973,1080)):
            return False
        first=[(key,p) for key,p in card_matches(frame) if _picker_slot(p)==(545,639)]
        return (len(first)==1 and first[0][0]=='neos'
                and _material_zone(frame,545,638)=='deck'
                and bool(self._verified_brave_slots(frame,reader,_FUSION_TITLES['fusion'][0],first)))

    def _early_fusion_window(self,frame,reader):
        # The translucent title loses blue over orange brick. Its two opaque
        # rules survive, but not through the inactivity countdown. Restrict
        # this to the first own turn (T1 or T2), not generic popups.
        if (self.turn not in (1,2) or self.observed_turn!=self.turn or self.fusion_turn!=self.turn
                or self.fusion_source!='fusion' or self.state!='scan'
                or self.effect or self.chain_choice or self.contact or self.discard or self.search_retry is not None
                or frame is None or frame.size!=(1626,971)):
            return False
        from duel_layout_evidence import opaque_picker_rails
        if not opaque_picker_rails(frame):return False
        if (large_card(frame)
                or line(frame,reader,(973,61,1050,103),.90)!=f'回合{self.turn}'
                or line(frame,reader,(921,101,1067,127),.90)!='你行动步骤'):
            return None
        # Early in T1 the current log has not reached the bottom of its
        # column yet. A contradictory bottom entry must never be overridden.
        log=line(frame,reader,(1243,811,1360,837),.90)
        if not log and self.turn==1:log=line(frame,reader,(1243,596,1360,622),.90)
        if log!='发动[新宇结合]':return None
        if phase_visible(frame):
            # 182247/01-006..007: the blue-white sixth portrait covers the
            # phase icon. Require a verified fourth-level deck Alius there;
            # this is not an exception for a bare board or an orphaned pick.
            if (self.fusion_type!='brave' or not _fusion_prompt(frame,reader,'fusion')
                    or card_side(frame,1080,638)!='own' or _material_zone(frame,1080,638)!='deck'
                    or line(frame,reader,(1083,583,1100,606),.90)!='4'
                    or not any(name=='alias' and _picker_slot(pos)==(1080,639)
                               for name,pos in card_matches(frame))):return None
        ok=line(frame,reader,(745,882,883,927),.80)
        if ok!='确认' and (ok or not self._brave_first_footer(frame,reader)):return None
        return True

    def _resume_brave_first(self,frame,reader):
        """A different input already chose Brave. Never adopt a highlighted
        card or infer a previous material; only bind a NEW pick on a grey grid.
        """
        if (self._early_fusion_window(frame,reader) is not True
                or self.waiting or self.fusion_pick or self.materials or self.fusion_type
                or self.brave_proof or (self.routes and self.routes.active)
                or not _fusion_prompt(frame,reader,'fusion')
                or line(frame,reader,(58,587,91,625),.90)!='7'
                or line(frame,reader,(25,550,352,588),.90) not in _FUSION_NAMES['brave']):
            return None
        from jaden_route_vision import _match
        if not _match(frame,245,255,102,101,'e6a6664d39db4985c0aea48c7792cb00',8):return None
        cards=card_matches(frame)
        verified=self._verified_brave_slots(frame,reader,_FUSION_TITLES['fusion'][0],cards)
        if not verified:return None
        # Verify every occupied blue slot, not off-grid labels showing through
        # the panel. Demand both original Neos and a recognized low-level card.
        partner=False
        original=None
        grid=[]
        for y in (638,757):
            for x in (545,652,759,866,973,1080):
                side=card_side(frame,x,y)
                if side=='enemy' or _selected_own_slot(frame,x,y):return None
                zone=_material_zone(frame,x,y)
                grid.append((x,y,zone,_fusion_art(frame,x,y) if zone else None))
                if not side and zone is None:continue
                if side!='own' or zone not in ('deck','hand','field'):return None
                found=[(k,p) for k,p in cards if abs(p[0]*1626-x)<=3 and abs(p[1]*971-y)<=3]
                if len(found)!=1:return None
                key,pos=found[0]
                if key not in _BRAVE_LEVELS or line(frame,reader,(x+3,y-55,x+20,y-32),.90)!=_BRAVE_LEVELS[key]:
                    return None
                if key!='neos':partner=True
                elif zone=='deck' and original is None and found[0] in verified:original=pos
        if not original or not partner:return None
        self.fusion_type='brave'
        if not self._remember_fusion_pick(frame,reader,'neos',original,False):
            self.fusion_type=None
            return None
        self.warm_fusion=True
        self.resume_grid=tuple(grid)
        self.materials=['neos']
        self.waiting=True
        self.action_time=time.monotonic()
        logging.info('fusion-resume: turn=%s 复核勇猛首材页，重绑原版新宇侠，待同格确认',self.turn)
        return original,'选择融合素材 · neos'

    def _warm_fusion_panel(self,frame,reader):
        window=self._early_fusion_window(frame,reader)
        if window is not True:return window
        title=line(frame,reader,(482,538,881,570),.90)
        extra=title=='选择一个融合怪兽特殊召唤。' or _fusion_prompt(frame,reader,'extra')
        if not extra and title!='选择卡送去墓地。' and not _fusion_prompt(frame,reader,'fusion'):return None
        if self.waiting:
            if (not self.fusion_pick or self.fusion_type!='brave'
                    or extra==bool(self.materials)
                    or blue_ratio(frame,(681,876,944,926))<.80):
                return None
            key='brave' if extra else self.materials[-1]
            return True if key in _FUSION_NAMES and _fusion_name(frame,reader,key) else None
        footer=np.asarray(frame.crop((692,883,931,919)),dtype=np.int16)
        gray=(np.ptp(footer,axis=2)<12)&(footer[:,:,1]>25)&(footer[:,:,1]<135)
        if gray.mean()<.75:return None
        if not extra:
            if self.fusion_type!='brave' or self.materials not in ([],['neos']):
                return None
            previous=_FUSION_NAMES['neos' if self.materials else 'brave']
            return True if line(frame,reader,(25,550,352,588),.90) in previous else None
        if (self.warm_fusion or self.fusion_type or self.materials
                or line(frame,reader,(25,550,152,588),.90)!='新宇结合'):return None
        cards=card_matches(frame,extra=True)
        if [name for name,_ in cards]!=['earth','knight','brave','brave','brave']:return None
        for i,(_,pos) in enumerate(cards):
            x,y=round(pos[0]*1626),round(pos[1]*971)
            if (abs(x-545-i*107)>3 or abs(y-638)>3 or card_side(frame,x,y)!='own'
                    or not _level_seven_slot(frame,reader,pos)):return None
        return True

    def _weak_fusion(self,frame,reader,ready):
        """Identify a dimmed title without authenticating a pick by title."""
        source=self.fusion_source
        if (source not in ('instant','fusion','poly') or self.contact!=(source=='instant')
                or self.state!='scan' or self.turn!=self.observed_turn
                or self.effect or self.chain_choice or self.discard or self.search_retry is not None
                or (source=='fusion' and self.fusion_turn!=self.turn)
                or (source!='fusion' and self.fusion_turn==self.turn)):
            return None
        if ready:
            if not self.waiting or self.fusion_pick is None:return None
            if (source=='fusion' and self.turn in (1,2) and self.fusion_type=='brave'
                    and not self._warm_fusion_panel(frame,reader)):return None
            # The normal confirmation verifies turn, action step, title,
            # both headings, level, physical slot, owner, zone and artwork.
            return 'bound'
        if self.waiting or self.fusion_pick:
            # Only Routes.retry can reissue a bound tap. Its own checks include
            # the untouched grey state, art, normal ownership, slot and level.
            if self.waiting and self.fusion_pick and self.routes and self.routes.active:return 'bound'
            return None
        if source=='fusion' and self.turn in (1,2) and self.fusion_type in (None,'brave'):
            if self._warm_fusion_panel(frame,reader) is not True:return None
            return _FUSION_TITLES['extra' if not self.fusion_type else source][0]
        if self.fusion_type is None:
            labels={'fusion':('新宇结合',),'instant':('奇迹接触',),'poly':('奇迹结合','奇迹融合')}
            if (self.materials or line(frame,reader,(25,550,152,588),.90) not in labels[source]
                    or not _fusion_prompt(frame,reader,'extra')):return None
            return _FUSION_TITLES['extra'][0]
        if (self.fusion_type not in ('earth','knight','brave') or self.materials not in ([],['neos'])
                or not _fusion_prompt(frame,reader,source)):return None
        previous='neos' if self.materials else self.fusion_type
        if line(frame,reader,(25,550,352,588),.90) not in _FUSION_NAMES[previous]:return None
        return _FUSION_TITLES[source][0]

    def _remember_panel(self,frame,point,kind,label,guarded,key=None):
        """Retain the exact physical choice across changes of background."""
        slot=_picker_slot(point)
        if slot and frame is not None and frame.size==(1626,971):
            x,y=slot
            side=card_side(frame,x,y)
            zone=_material_zone(frame,x,y-1) if side=='own' else None
            if guarded:
                owner='own' if kind in ('chain','search','optional','discard') else 'enemy'
                if side!=owner:return None
                if owner=='own' and zone!={'chain':'grave' if key=='gardna' else 'field',
                                            'search':'deck','optional':'field','discard':'hand'}[kind]:
                    return None
            self.panel_pick=(kind,self.observed_turn,slot,side,zone,key,_fusion_art(frame,x,y),guarded)
        elif guarded:return None
        return point,label

    def _same_panel_pick(self,frame,reader,kind):
        pending=self.panel_pick
        if not pending:return False
        what,turn,slot,side,origin,key,art,_=pending
        x,y=slot
        if (kind!=what or not turn or self.observed_turn!=turn
                or side!=('own' if kind in ('chain','optional','search','discard') else 'enemy')
                or not _picker_marked(frame,x,y,side) or np.abs(_fusion_art(frame,x,y)-art).mean()>4):
            return False
        for cy in (639,757):
            for cx in (545,652,759,866,973,1080):
                if (cx,cy)==slot:continue
                owner=card_side(frame,cx,cy)
                if (owner and _picker_marked(frame,cx,cy,owner)) or _selected_own_slot(frame,cx,cy-1):return False
        if side=='own':
            expected={'chain':'grave' if key=='gardna' else 'field',
                      'search':'deck','optional':'field','discard':'hand'}[kind]
            if not key or origin!=expected or _material_zone(frame,x,y-1)!=origin:return False
            if kind=='chain' and (not self.chain_choice or self.chain_choice[0]!=key):return False
            if not _picker_identity(frame,reader,key):return False
        return True

    def _choose_converter_book(self,frame,reader):
        if (not self.turn or self.observed_turn!=self.turn+1 or self.effect or self.discard
                or self.panel_pick or self.chain_choice or self.waiting
                or not 0<self.set_turn.get('book',0)<=self.turn
                or not _junk_landing(frame,reader,self.observed_turn)
                or _picker_ready(frame) is not False):
            return None
        books=[pos for name,pos in card_matches(frame) if name=='book']
        if len(books)!=1:return None
        proof=_junk_material(frame,reader)
        if proof is None:return None
        choice=self._remember_panel(frame,books[0],'chain','选择月之书',True,'book')
        if not choice:return None
        self.chain_choice=('book','月之书')
        self.chain_context='junk_converter'
        self.chain_target=proof[0]
        self.converter_proof=(self.observed_turn,*proof)
        self.action_time=time.monotonic()
        return choice

    def _target_converter(self,frame,reader):
        from duel_layout_evidence import opaque_picker_rails
        if (not self.converter_proof or self.converter_proof[:2]!=(self.observed_turn,self.chain_target)
                or self.discard or not opaque_picker_rails(frame)
                or line(frame,reader,(921,101,1067,127),.90)!='对手行动步骤'
                or line(frame,reader,(973,61,1050,103),.88)!=f'回合{self.observed_turn}'
                or line(frame,reader,(482,538,757,570),.90)!='选择怪兽变为里侧守备表示。'):
            return None
        _,lane,portrait=self.converter_proof
        ready=_picker_ready(frame)
        slot=_converter_slot(frame,reader,portrait)
        if (ready is False and slot and not self.panel_pick
                and _junk_field_art(frame,lane,portrait)
                and (200,lane) in enemy_defenders(frame,reader,())
                and len(legal_enemy_slots(frame))==3):
            # Card details zoom the mat after selection, so bind the visible
            # lane to a legal portrait now and recheck that portrait at OK.
            self.action_time=time.monotonic()
            return self._remember_panel(frame,px(*slot),'book','月之书 · 盖废品转换者',True)
        if (ready and slot and self.panel_pick and self.panel_pick[2]==slot
                and self._same_panel_pick(frame,reader,'book')
                and line(frame,reader,(584,232,728,268),.90)=='废品转换者'
                and line(frame,reader,(25,550,152,588),.90)=='废品转换者'):
            self.effect=self.disruption_context=self.panel_pick=None
            self.converter_proof=self.chain_target=None
            self.state='scan'
            return px(811,901),'确认干扰目标'
        # Never fall through to highest ATK or the first legal opponent card.
        if time.monotonic()-self.action_time>2.5 and line(frame,reader,(482,903,542,945),.90)=='取消':
            self.effect=self.disruption_context=self.chain_target=self.converter_proof=None
            return self._cancel_panel('取消未核实的同调素材')
        return None

    def _weak_picker(self,frame,reader):
        """Read layout, step, action and control independently of the board.
        False: no picker. None: a picker exists, but is not safe to operate.
        """
        from duel_layout_evidence import opaque_picker_rails,wrapped_picker_rails
        wrapped=wrapped_picker_rails(frame)
        if not wrapped and not opaque_picker_rails(frame):return False
        if (not self.observed_turn or large_card(frame)
                or line(frame,reader,(973,61,1050,103),.80)!=f'回合{self.observed_turn}'):return None
        step=line(frame,reader,(921,101,1067,127),.90)
        if not re.fullmatch('(你|对手)(行动|战斗|结束|抽卡|准备)步骤',step):return None
        ready=_picker_ready(frame)
        if ready is None:return None
        ok=line(frame,reader,(745,882,883,927),.75)
        if ok not in ('确认','发动效果'):ok=line(frame,reader,(758,884,868,925),.75)
        if ok=='发动效果':
            if wrapped:
                if (line(frame,reader,(482,554,881,582),.90)!='要发动卡的效果吗?'
                        and not (step=='对手行动步骤' and self.turn and self.observed_turn==self.turn+1
                                 and line(frame,reader,(482,529,881,553),.90)==_JUNK_SUMMON
                                 and line(frame,reader,(482,554,665,582),.90)=='要发动卡的效果吗?')):
                    return None
                title=line(frame,reader,(483,531,690,553),.90)
                if (not title and step=='你战斗步骤' and not ready
                        and self.turn==self.observed_turn and self.pending_attacker in self.attacked):
                    first=region(frame,reader,(476,533,657,552))
                    if len(first)==1 and first[0][1]=='你宣告了战斗。' and first[0][2]>=.96:
                        title=first[0][1]
                if title=='你宣告了战斗。':
                    # Only let the existing decline path close this prompt.
                    # The deck exposes an optional Book after our own attack;
                    # a selected card or an unbound dialog needs no fallback.
                    if (step!='你战斗步骤' or ready or self.effect or self.chain_choice
                            or self.panel_pick or self.turn!=self.observed_turn
                            or self.state not in ('attack_target','battle','scan')
                            or not self.pending_attacker or self.pending_attacker not in self.attacked
                            or blue_ratio(frame,(482,903,542,945))<=.54):
                        return None
                    options=[(key,(round(x*1626),round(y*971))) for key,(x,y) in card_matches(frame)
                             if 636<=round(y*971)<=641]
                    if len(options)!=1 or options[0][0]!='book' or card_side(frame,*options[0][1])!='own':
                        return None
                    return title,ok
                if not re.fullmatch('对手宣告了战斗。#?',title):
                    title=line(frame,reader,(482,529,881,553),.85)
                if not title or '对手' not in title and '战斗步骤' not in title:return None
                if '宣告' in title and step!='对手战斗步骤':return None
            else:
                title=line(frame,reader,(482,538,881,570),.80)
                if '连锁' not in title or '效果' not in title:return None
            if ready:
                if not self._same_panel_pick(frame,reader,'chain'):return None
            elif self.chain_choice:return None
            return title,ok
        if wrapped or ok!='确认' or self.chain_choice:return None
        if step=='你行动步骤' and self.fusion_source and not self.effect:
            title=self._weak_fusion(frame,reader,ready)
            if title:return title,ok
        command=_picker_heading(frame,reader)
        if not command:
            fallback=(self._cyclone_warm_heading(frame,reader,ready)
                      if step=='你行动步骤' and self.effect=='cyclone' else None)
            if not fallback:return None
            if not ready:self.cyclone_pair=True
            return fallback,ok
        kind,title=command
        if self.effect:
            if self.effect=='cyclone' and kind=='destroy':
                return title,ok  # _cyclone_choice has its own mandatory ownership receipt.
            if (kind=='discard' and (self.effect!='trap' or not self.discard)
                    or kind!='discard' and (kind,self.effect) not in (
                        ('destroy','trap'),('earth','earth'),('book','book'))):return None
            if kind=='earth' and (self.turn!=self.observed_turn or step!='你行动步骤'):return None
            if self.effect=='earth' and self.routes and self.routes.active:
                return title,ok  # the route validates its own slot
        elif (self.turn!=self.observed_turn or step!='你战斗步骤'
              or kind not in ('attack','optional','search')):return None
        if kind=='attack':
            if (self.state not in ('attack_target','battle') or not self.pending_attacker
                    or self.pending_attacker not in self.attacked):return None
            if self.routes and self.routes.knight.targeting:return title,ok
        if ready and not self._same_panel_pick(frame,reader,kind):return None
        return title,ok

    def _ambiguous_attack_back(self,frame,reader,legal):
        # Called only after target_slot failed. Two identical portraits can
        # represent a winning and a losing battle. Never guess their order.
        from duel_layout_evidence import opaque_picker_rails
        if (not self.turn or self.turn!=self.observed_turn or reader is None
                or self.state not in ('attack_target','battle') or not self.pending_attacker
                or self.pending_attacker not in self.attacked or not self.menu_attempts.get(self.pending_attacker)
                or self.waiting or self.panel_pick or self.effect or self.chain_choice or self.discard
                or self.auto_target or self.alt_retry or self.bounce or self.planned_defense
                or self.fusion_pick or self.search_retry or not self.planned_defender
                or not 1.5<=time.monotonic()-self.action_time<15
                or legal!=[(545,639),(652,639)] or not opaque_picker_rails(frame)
                or _picker_ready(frame) is not False or large_card(frame)):return False
        x,y=self.pending_attacker
        if (blue_ratio(frame,(482,903,542,945))<.75
                or line(frame,reader,(487,904,539,944),.90)!='←'
                or _picker_heading(frame,reader)!=('attack','选择怪兽为攻击对象。')
                or line(frame,reader,(745,882,883,927),.90)!='确认'
                or line(frame,reader,(921,101,1067,127),.90)!='你战斗步骤'
                or line(frame,reader,(973,61,1050,103),.90)!=f'回合{self.turn}'
                or line(frame,reader,(x-48,y-12,x+48,y+12),.90)!=f'ATK{self.attack_power}'
                or not _attacking_sword(frame,x,y)
                or any(_selected_enemy(frame,*p) or _picker_marked(frame,*p,'enemy') for p in legal)):
            return False
        foes=sorted(field_stats(frame,reader,True))
        if (len(foes)!=2 or foes[0][1]!=self.planned_defender
                or not foes[0][0]<self.attack_power<=foes[1][0]):return False
        a,b=(_fusion_art(frame,*p) for p in legal)
        return min(a.std(),b.std())>20 and np.corrcoef(a.ravel(),b.ravel())[0,1]>.97

    def _blocked_defense_replay(self,frame,reader):
        """Veto only our already-declared attack after a fresh defense summon."""
        if (frame is None or frame.size!=(1626,971) or reader is None
                or not self.turn or self.turn!=self.observed_turn
                or self.state not in ('scan','attack_target','battle')
                or self.waiting or self.panel_pick or self.effect or self.chain_choice or self.discard
                or self.bounce or self.attack_power<=900 or not self.pending_attacker
                or self.pending_attacker not in self.attacked):return False
        x,y=self.pending_attacker
        power=self.attack_power
        if (line(frame,reader,(973,61,1050,103),.90)!=f'回合{self.turn}'
                or line(frame,reader,(921,101,1067,127),.90)!='你战斗步骤'
                or line(frame,reader,(645,463,980,502),.90)!='发生倒回。要继续攻击吗?'
                or line(frame,reader,(662,523,750,575),.90)!='取消'
                or line(frame,reader,(x-48,y-12,x+48,y+12),.90)!=f'ATK{power}'
                or line(frame,reader,(1270,814,1309,836),.90)!='对手'):return False
        # Only the bottom history row. A scrolled or older summon is not a
        # reason to give up a direct attack after the last monster has left.
        latest=line(frame,reader,(1325,805,1593,841),.90)
        if not re.fullmatch(r'以(?:面朝上)?守备状态(?:状态)?(?:融合|特殊|同调|超量)召唤\[[^][]+\]',latest):
            return False
        defenders=list(enemy_defenders(frame,reader,()))
        if defenders:
            return all(value>=power and line(frame,reader,(u-47,v+10,u+47,v+30),.90)
                       in (f'DEF{value}',f'DEF-{value}') for value,(u,v) in defenders)

        # A very narrow exception: Cyberload replaced both main monsters
        # with a defense-position Twin. 2800 is its exposed ATK, NOT its DEF.
        # Never infer a DEF value or apply this veto to a stronger attacker.
        if (power!=1900 or y!=607 or self.planned_defender not in ((714,329),(813,329))
                or latest not in ('以守备状态状态融合召唤[电子双头龙]','以守备状态融合召唤[电子双头龙]')
                or line(frame,reader,(x-47,616,x+45,641),.90)!='1300'
                or line(frame,reader,(1252,469,1296,499),.90)!='攻击'
                or line(frame,reader,(1188,520,1220,539),.90)!='对手'
                or line(frame,reader,(1243,510,1487,541),.90)!='发动[电子负载结合]'
                or line(frame,reader,(1329,614,1500,646),.90)!='将[原始电子龙]移回卡组'
                or line(frame,reader,(1325,705,1499,739),.90)!='将[电子龙核]移回卡组'
                or line(frame,reader,(664,407,764,426),.90)!='2800'
                or line(frame,reader,(866,407,962,426),.75)):return False
        header=np.asarray(frame.crop((667,435,759,450)),dtype=np.int16)
        if (np.abs(header-(17,34,51)).max(axis=2)<16).mean()<.96:return False
        # The replay shade leaves ~42% brightness. Check the actual main
        # lane outlines and interiors; failure to read an ATK isn't vacancy.
        from jaden_lane_evidence import empty_at
        exposed=frame.point(lambda channel:min(255,channel*2.38))
        return all(empty_at(exposed,u,334) for u in (714,813,912))

    def _stale_brave_material(self):
        return (self.observed_turn==self.turn==self.fusion_turn
                and self.brave_proof==('neos',self.turn,'fusion')
                and self.fusion_source=='fusion' and self.fusion_type=='brave'
                and self.materials==['neos'] and not self.contact
                and not (self.waiting or self.fusion_pick or self.effect or self.discard
                         or self.chain_choice or self.panel_pick or (self.routes and self.routes.active)))

    def _remember_brave_pose(self,frame,reader,confirm):
        stage='pose' if confirm else 'cast'
        if (self.brave_right_bridge!=(stage,self.turn,self.hand_point)
                or not self._stale_brave_material() or self.target!=('fusion','fusion')
                or line(frame,reader,(728,340,900,381),.90)!='战斗状态'):
            return
        if not confirm:
            self.brave_right_bridge=('pose',self.turn,self.hand_point)
        elif (line(frame,reader,(25,550,352,588),.95) in _FUSION_NAMES['brave']
                and line(frame,reader,(1326,713,1603,734),.93)=='将[元素一英雄新宇侠]送去墓地'):
            self.brave_right_bridge=('confirmed',self.turn,self.hand_point)

    def _brave_attack_completed(self,frame,reader):
        # A later, independently verified attack proves the game completed the
        # fusion, not that we know or selected the missing second material.
        # This bridge is limited to the observed right shared lane.
        power=self.attack_power
        if (self.brave_right_bridge!=('issued',self.turn,power) or not self._stale_brave_material()
                or self.state!='attack_target' or self.pending_attacker!=_BRAVE_RIGHT_SHARED
                or self.pending_attacker not in self.attacked or self.set_turn.get('book')!=self.turn):
            return False
        from duel_layout_evidence import opaque_picker_rails
        from jaden_route_vision import _match,valid
        return (reader is not None and valid(frame) and not phase_visible(frame)
                and _picker_heading(frame,reader)==('attack','选择怪兽为攻击对象。')
                and opaque_picker_rails(frame) and _picker_ready(frame) is False
                and line(frame,reader,(745,882,883,927),.88)=='确认'
                and legal_enemy_slots(frame)==[(545,639),(652,639)]
                and line(frame,reader,(973,61,1050,103),.90)==f'回合{self.turn}'
                and line(frame,reader,(921,101,1067,127),.90)=='你战斗步骤'
                and _attacking_sword(frame,*_BRAVE_RIGHT_SHARED)
                and _match(frame,912,468,28,26,_BRAVE_RIGHT_ART,8)
                and line(frame,reader,(25,550,352,588),.95) in _FUSION_NAMES['brave']
                and line(frame,reader,(864,496,960,520),.90) in (f'ATK{power}',f'RTK{power}')
                and line(frame,reader,(866,517,958,540),.88) in ('2000','DEF2000')
                # These exact wrapped rows identify the current summon, not
                # an unanchored word seen elsewhere in the scrolled history.
                and line(frame,reader,(1326,713,1603,734),.96)=='以面朝上攻击状态状态特殊召唤[元素一'
                and line(frame,reader,(1324,731,1498,752),.93) in ('英雄勇猛新宇侠】','英雄勇猛新宇侠]')
                and line(frame,reader,(1243,811,1360,837),.95)=='放置[月之书]')

    def _expire_fusion_on_opponent_turn(self,frame,reader):
        """Forget only the previous turn's bound pick, without crediting it."""
        pick=self.fusion_pick
        if (not pick or not self.waiting or self.state!='scan'
                or self.turn is None or pick[0]!=self.turn
                or self.observed_turn!=self.turn+1
                or self.effect or self.chain_choice or self.discard
                or frame is None or frame.size!=(1626,971) or reader is None):
            return
        number=f'回合{self.observed_turn}'
        if not all(line(frame,reader,box,.88)==number
                   for box in ((973,61,1050,103),(979,63,1043,99))):
            return
        top=line(frame,reader,(921,101,1067,127),.88)
        if (top not in ('对手抽卡步骤','对手准备步骤','对手行动步骤','对手战斗步骤','对手结束步骤')
                or line(frame,reader,(918,99,1070,129),.88)!=top):
            return
        # A transition header does not override visible fusion UI.
        if any(_fusion_prompt(frame,reader,kind,confirming=confirming)
               for kind,confirming in (('extra',False),(pick[1],False),(pick[1],True))):
            return
        self.fusion_pick=self.fusion_retry=self.fusion_type=self.fusion_source=None
        self.brave_fade=self.poly_knight_fade=self.contact_earth_fade=None
        self.brave_proof=self.brave_right_bridge=self.gardna_finish=None
        self.neos_front=self.brave_center=self.neos_floor=self.pending_neos_slot=None
        self.open_zones=self.landing=self.rear_pair_back=self.knight_floor=None
        self.resume_grid=()
        self.materials=[]
        self.contact=self.waiting=self.warm_fusion=False
        self.extra_cover_waits=0
        self.target=None
        if self.routes:self.routes.begin()
        logging.info('fusion-pending: turn=%s expired receipt from turn=%s on verified opponent turn',
                     self.observed_turn,pick[0])

    def modal(self,frame,reader):
        if self.delayed_break_set and self.delayed_break_set.turn!=self.observed_turn:
            self.delayed_break_set=None
        if ((self.chain_context=='lethal_attack' or self.disruption_context=='lethal_attack')
                and self.turn and self.observed_turn and self.observed_turn>self.turn+1
                and line(frame,reader,(973,61,1050,103),.90)==f'回合{self.observed_turn}'):
            # A verified later turn cannot still be resolving this attack.
            if self.chain_context=='lethal_attack':self.chain_choice=self.chain_context=None
            if self.disruption_context=='lethal_attack':self.effect=self.disruption_context=None
            self.chain_target=self.panel_pick=None
        self._expire_fusion_on_opponent_turn(frame,reader)
        secondary=self.routes.secondary if self.routes else None
        if secondary and secondary.busy:
            result=secondary.tick(self,frame,reader)
            if result is not False:return result
        if secondary and secondary.guard_grid(self,frame,reader):return None
        if self.fusion_retry is not None:
            retry=self.fusion_retry.tick(self,frame,reader)
            if retry is not False:return retry
        if self.goal_sample is not None and (self.fusion_pick or self.waiting or not phase_visible(frame)
                or blue_ratio(frame,(500,540,1140,566))>.50):
            self.goal_sample=None
        if self.fusion_pick is not None:
            if (blue_ratio(frame,(500,540,1140,566))<.58
                    and self._weak_picker(frame,reader)!=('bound','确认')):return None
            if (self.routes and self.routes.active and self.waiting and self.state=='scan'
                    and not self.effect and not self.chain_choice and self.turn==self.observed_turn
                    and self.fusion_source==self.fusion_pick[1] and self.fusion_type==self.fusion_pick[7]):
                retry=self.routes.retry(frame,reader,self.turn,self.fusion_pick,time.monotonic()-self.action_time)
                if retry:return retry
            return self._confirm_fusion_pick(frame,reader)
        if (self.fusion_source=='fusion' and self.fusion_type is None
                and self.turn in (1,2) and self.fusion_turn==self.turn
                and frame is not None and frame.size==(1626,971)
                and _fusion_prompt(frame,reader,'fusion')):
            return self._resume_brave_first(frame,reader)
        if not phase_visible(frame):
            if blue_ratio(frame,(839,530,1000,568))>.70 and line(frame,reader,(842,524,998,575),.65)=='确认':
                prompt=line(frame,reader,(645,463,980,502),.60)
                if mole_defense_prompt(frame,reader,prompt):
                    return px(922,548),'大地鼹鼠 · 防守时回手'
                if '效果' in prompt and ('使用' in prompt or '发动' in prompt):
                    if getattr(self,'bounce',False) and '新空间人大地鼠' in prompt:
                        return px(922,548),'大地鼹鼠退回手牌'
                    if re.search('新[宇字]结合|(?:勇猛|英勇)新[宇字]侠|大地鼹鼠',prompt):
                        return px(922,548),'确认新宇侠效果'
                if '继续攻击' in prompt and '倒回' in prompt:
                    if getattr(self,'bounce',False) and self.attack_power==450:
                        self.state='battle'
                        self.bounce=False
                        return self._cancel_panel('倒回取消攻击',px(706,548))
                    enemies=list(field_stats(frame,reader,True))
                    if ((enemies and min(enemies)[0]>=getattr(self,'attack_power',0)
                            and not getattr(self,'bounce',False))
                            or (not enemies and self._blocked_defense_replay(frame,reader))):
                        self.state='battle'
                        return self._cancel_panel('倒回取消攻击',px(706,548))
                    self.state='attack_target'
                    return px(922,548),'倒回继续攻击'
            # Two-button optional effects use a different panel to the chain list.
            if blue_ratio(frame,(839,558,1000,592))>.51 and line(frame,reader,(856,555,987,600),.67)=='确认':
                prompt=line(frame,reader,(625,436,1004,471),.57)
                if mole_defense_prompt(frame,reader,prompt):
                    return px(919,576),'大地鼹鼠 · 防守时回手'
                if '发动' in prompt and ('大地' in prompt and '新空间' in prompt):
                    return px(919,576),'大地鼹鼠退回手牌'
                if '发动' in prompt and re.search('(?:勇猛|英勇)新[宇字]侠|新[宇字]结合',prompt):
                    return px(919,576),'发动新宇侠效果'
            if blue_ratio(frame,(594,395,1035,570))>.39 and line(frame,reader,(728,340,900,381),.65)=='战斗状态':
                if line(frame,reader,(730,604,896,652),.6)!='确认':return None
                if blue_ratio(frame,(718,609,907,650))>.6:
                    self._remember_brave_pose(frame,reader,True)
                    self.state='scan'
                    self.position_checked=False
                    if self.knight_floor and self.fusion_type=='knight':
                        self.knight_floor.arm(self,frame,reader)
                    if (self.neos_front and self.target==('fusion','fusion') and self.fusion_source=='fusion'
                            and self.fusion_type=='brave' and self.materials==['neos','mole']
                            and not self.waiting and not self.fusion_pick):
                        label=line(frame,reader,(25,550,352,588),.90)
                        if label in _FUSION_NAMES['brave']:
                            self.open_zones,self.neos_front=self.neos_front,None
                            self.landing=('brave',label,time.monotonic())
                    if (self.neos_floor and self.fusion_source=='fusion' and self.fusion_type=='brave'
                            and self.materials==['neos','gardna'] and not self.waiting and not self.fusion_pick
                            and line(frame,reader,(25,550,352,588),.90) in _FUSION_NAMES['brave']):
                        self.pending_neos_slot=('brave',time.monotonic())
                        if self.brave_center:
                            self.brave_center.arm(frame,reader,line(frame,reader,(25,550,352,588),.90))
                    return px(813,631),'确认攻击表示'
                self._remember_brave_pose(frame,reader,False)
                return px(705,484),'选择攻击表示'
            if self.knight_floor:
                shared=self.knight_floor.pick(self,frame,reader)
                if shared is not False:return shared
            centre=self.brave_center
            scoped_centre=(centre and centre.turn==self.turn==self.observed_turn
                           and centre.point==self.hand_point and self.state=='scan'
                           and self.target==('fusion','fusion') and self.fusion_source=='fusion'
                           and self.fusion_type=='brave')
            # Do not let an unrelated yellow outline win during this bound
            # centre-placement receipt. The old paths for other boards stay.
            centre_prompt=(scoped_centre and
                           ((self.pending_neos_slot and self.pending_neos_slot[0]=='brave')
                            or centre.caption(frame,reader)))
            if centre_prompt and centre.used:return None
            zone=False if centre_prompt else placement(frame,reader)
            pair=bool(self.landing and self._paired_rear_landing(self.landing[0]))
            # A straight pair alone must not win on a corrupted wide title.
            # The command-bound re-read uses the narrower, exact title.
            if zone and self.landing:
                wide=line(frame,reader,(625,300,1000,339),.55)
                expected=680 if self.landing[0] in ('book','instant','fusion','poly') else 566
                # The bound pair must also recheck its occupied right.
                if (pair or zone[0][1]!=px(813,expected)[1] or wide.startswith('#')
                        or (self.landing[0]=='brave' and wide!=f'选择“{self.landing[1]}”的状态。')):
                    zone=False
            # A stray pair of vertical gold lines can win the generic scan.
            # Until a fusion monster is picked, this spell cannot land there.
            # A bound dark pair must also veto spurious lines on the centre back.
            if (zone and self.neos_floor and self.fusion_source=='fusion'
                    and self.fusion_turn==self.observed_turn and not self.fusion_type
                    and self.target==('fusion','fusion')
                    and (zone[0][1]!=px(813,680)[1] or self.neos_floor[4])):
                zone=False
            if zone is False:zone=self._lit_landing(frame,reader)
            if zone is False and not pair:zone=self._bright_set_placement(frame,reader)
            if zone is False and not pair:zone=self._bound_neos_slot(frame,reader)
            if zone:
                if (self.open_zones and self.landing and self.landing[0]=='fusion'
                        and zone[0][1]==px(813,680)[1]):
                    self.neos_front=self.open_zones
                    if (self.open_zones[:3]==(self.turn,('fusion','fusion'),self.hand_point)
                            and self.target==('fusion','fusion') and self.fusion_source=='fusion'
                            and self.turn==self.observed_turn==self.fusion_turn):
                        from jaden_brave_center import BraveCenter
                        self.brave_center=BraveCenter.remember(frame,reader,self.turn,self.hand_point,self.open_zones[3])
                self.open_zones=self.landing=self.rear_pair_back=None
                if self.pending_neos_slot and self.pending_neos_slot[0]=='brave':self.neos_floor=None
                self.pending_set_slot=self.pending_neos_slot=None
            if zone and self.pending_trap_hand_count is not None and zone[0][1]==px(813,680)[1]:
                self.trap_zone=round(zone[0][0]*1626)
            if zone is not False:return zone
        warm=blue_ratio(frame,(500,540,1140,566))<.58
        pending=self.panel_pick
        guarded=warm or bool(pending and pending[1]==self.observed_turn and pending[-1])
        if guarded:
            evidence=self._weak_picker(frame,reader)
            if not evidence:return evidence
            title,ok=evidence
        else:
            title=line(frame,reader,(482,538,881,570),.59)
            ok=line(frame,reader,(745,882,883,927),.58)
        if (self.fusion_type=='brave' and self.fusion_source in _BRAVE_MATERIAL_RANK
                and ('移回' in title or '拥有者' in title or '送去' in title
                     or ('选择怪兽' in title and '牌组' in title))
                and not self.effect and not self.chain_choice):
            expected=_FUSION_TITLES[self.fusion_source][0]
            if title not in (expected,expected[:-1]):
                # The log may have scrolled after a response. Use the active
                # spell and actual grid; keep the stronger last-resort guards.
                if (self.contact!=(self.fusion_source=='instant') or self.state!='scan'
                        or not self.turn or self.turn!=self.observed_turn
                        or (not self.contact and self.fusion_turn!=self.turn)
                        or not _fusion_prompt(frame,reader,self.fusion_source)):return None
                title=expected
        if self.brave_proof and self.brave_proof[0]=='neos':
            expected='选择怪兽移回其拥有者的牌组' if self.brave_proof[2]=='instant' else '选择卡送去墓地'
            if title.rstrip('。')!=expected:
                if not self._brave_attack_completed(frame,reader):return None
                self.brave_proof=self.brave_right_bridge=None
                logging.info('fusion-material: turn=%s 勇猛已实证出场并发起攻击，关闭过时素材等待',self.turn)
        if ok not in ('确定','确认','决定','发动效果') and '选择' in title:
            ok=line(frame,reader,(758,884,868,925),.55)
        if '连锁' in title or ok=='发动效果':
            if (self.disruption_context=='junk_converter' and self.effect=='book'
                    and ok=='发动效果' and _picker_ready(frame) is True):
                return None  # the activation detail has not closed yet
            if self.routes and self.routes.approved and ok=='发动效果' and self.observed_turn!=self.turn:
                self.routes.witness_guards(frame,reader,self.observed_turn,card_matches(frame))
            if self.chain_choice and ok=='发动效果':
                key,label=self.chain_choice
                if blue_ratio(frame,(681,876,944,926))>.61:
                    title_card=line(frame,reader,(584,232,980,268),.6)
                    correct=(named_quick_spell(key,title_card) if key in ('book','cyclone') else label in title_card)
                    # The wide OCR crop may clip the initial 月 and include a
                    # trailing icon. This is NOT a fuzzy card-name match:
                    # guarded _weak_picker has already required a blue footer,
                    # the same unique marked own field slot/art and exact
                    # 月之书 in BOTH the compact detail and left title crops.
                    if (not correct and key=='book' and guarded and self.panel_pick
                            and self.panel_pick[-1] and self.chain_context in ('dangerous_attack','lethal_attack')
                            and self.chain_target is not None and self.observed_turn!=self.turn
                            and self.set_turn.get('book')!=self.observed_turn
                            and not self.effect and not self.discard
                            and re.fullmatch('对手宣告了战斗。#?',title)
                            and re.fullmatch('之[书書].?',title_card)):
                        correct=True
                    if self.chain_context=='junk_converter':
                        correct=(key=='book' and guarded and self.converter_proof
                                 and self.converter_proof[:2]==(self.observed_turn,self.chain_target)
                                 and not self.effect and not self.discard and self.turn
                                 and self.observed_turn==self.turn+1 and 0<self.set_turn.get('book',0)<=self.turn
                                 and (correct or re.fullmatch('之[书書].?',title_card))
                                 and _junk_landing(frame,reader,self.observed_turn))
                    if correct:
                        self.panel_pick=None
                        self.chain_choice=None
                        if key in ('trap','book','cyclone'):
                            if key=='trap':
                                self.trap_count=max(0,self.trap_count-1)
                                self.trap_set=bool(self.trap_count)
                            self.effect=key
                            self.discard=key=='trap'
                            self.disruption_context=self.chain_context
                            self.disruption_tried.clear()
                        self.chain_context=None
                        return px(811,901),'发动'+label
                if time.monotonic()-self.action_time<2.5:return None
                self.chain_choice=None
                if self.chain_context=='lethal_attack':self.chain_target=None
                self.chain_context=None
                self.direct_break=None
                self.converter_proof=None
                return self._cancel_panel('放弃未确认的连锁')
            # The chain question wraps to two lines. Reading both as a
            # single line can merge the attacking player with the footer.
            if ok=='发动效果' and ('宣告' not in title and '召唤' not in title):
                extra=line(frame,reader,(483,531,690,553),.65)
                if extra and extra not in title:title+=extra
            if self.effect and ok=='发动效果' and blue_ratio(frame,(482,903,542,945))>.54:
                return px(515,927),'不追加连锁'
            attack=bool(re.search(r'宣告了?攻击|攻击宣言|宣告了?战斗|进行攻击',title))
            end=bool(re.search(r'结束回合|回合.{0,7}结束(?!战斗)|进入结束阶段',title)) and '结束战斗阶段' not in title
            # Overlapping OCR crops can concatenate the clipped tail of one
            # reading with the next reading of the same prompt. The legacy
            # regex would then enable MST without validating this new wording.
            # Keep that form read-only until its true target flow is verified.
            if '结束其回合' in title:end=False
            circle=is_circle(title) and any(x in title for x in ('发动','效果','召唤'))
            if ok=='发动效果' and not (attack or circle or end):
                choice=self._choose_converter_book(frame,reader)
                if choice:return choice
            interrupt=break_summon_threat(title)
            if '对手' in title and (attack or end or circle or interrupt) and ok=='发动效果':
                cards=card_matches(frame)
                candidates=named_response_order(title) if attack else ()
                labels={'gardna':'死灵守卫者','trap':'雷破','book':'月之书','cyclone':'旋风'}
                context=None
                responding_to=None
                if interrupt and not attack and self.verified_discard_budget>0:
                    candidates=('trap',)
                    context='named_break'
                if circle:
                    context='circle'
                    candidates=('cyclone',)+candidates
                if end and not circle and any(name=='cyclone' for name,_ in cards) and enemy_backrow_visible(frame):
                    context='backrow'
                    candidates=('cyclone',)
                direct=None
                witness=self.turn and self.observed_turn==self.turn+1 and reader is not None
                if attack and not circle and any(name=='book' or (witness and name=='trap') for name,_ in cards):
                    enemies=list(field_stats(frame,reader,True))
                    marked=enemies if len(enemies)==1 else [unit for unit in enemies if attack_arrow(frame,*unit[1])]
                    if witness and not marked and len(enemies)>1:
                        direct=_logged_direct_attacker(frame,reader,self.observed_turn,enemies)
                        if direct:marked=[direct]
                    if len(marked)==1 and any(name=='book' for name,_ in cards):
                        power,responding_to=marked[0]
                        allies=list(field_stats(frame,reader))
                        context=quick_window(title,True,False,(0,False),power,
                                             max((p for p,_ in allies),default=0))
                    if (context is None and witness and not self.panel_pick
                            and 0<self.set_turn.get('book',0)<=self.turn
                            and sum(name=='book' for name,_ in cards)==1):
                        from jaden_battle_evidence import lethal_book_attacker
                        attacker=lethal_book_attacker(frame,reader,self.observed_turn)
                        if attacker:
                            context='lethal_attack'
                            responding_to=attacker
                    if context in ('dangerous_attack','lethal_attack'):
                        # Don't discard a card to stop an attack Book can stop for free.
                        candidates=('book',)+candidates
                for key in candidates:
                    label=labels[key]
                    for name,pos in cards:
                        if name!=key:continue
                        if key!='gardna' and card_side(frame,round(pos[0]*1626),round(pos[1]*971))!='own':continue
                        if key in ('book','cyclone') and self.observed_turn is not None and self.set_turn.get(key)==self.observed_turn:
                            continue
                        choice=self._remember_panel(frame,pos,'chain','选择'+label,
                                                    guarded or (key=='book' and context=='lethal_attack'),key)
                        if not choice:continue
                        self.chain_choice=key,label
                        if key=='cyclone':self.cyclone_target=None
                        self.direct_break=((self.observed_turn,direct[1],_attack_strip(frame,direct[1]))
                                           if direct and key=='trap' else None)
                        self.chain_target=responding_to if key=='book' else None
                        self.chain_context=context if key=='book' or (key in ('cyclone','trap')
                                                                    and context!='lethal_attack') else None
                        self.interrupt_aliases=interrupt if key=='trap' and context=='named_break' else ()
                        self.action_time=time.monotonic()
                        return choice
            if blue_ratio(frame,(482,903,542,945))>.54:
                if self.state not in ('attack_menu','attack_target'):self.state='scan'
                return px(515,927),'不追加连锁'
            return None
        if self.effect=='cyclone':
            if ok not in ('确定','确认','决定'):return None
            return self._cyclone_choice(frame,reader,title)
        if self.effect=='trap' and self.direct_break and not self.discard:
            if ok not in ('确定','确认','决定'):return None
            return self._direct_break_choice(frame,reader,guarded)
        if self.effect=='book' and self.disruption_context=='junk_converter':
            if ok!='确认':return None
            return self._target_converter(frame,reader)
        lethal_book=self.effect=='book' and self.disruption_context=='lethal_attack'
        if lethal_book:
            from duel_layout_evidence import opaque_picker_rails
            ready=_picker_ready(frame)
            if (not self.turn or self.observed_turn!=self.turn+1 or not self.chain_target
                    or not opaque_picker_rails(frame) or ready is None or ok!='确认'
                    or line(frame,reader,(921,101,1067,127),.90)!='对手战斗步骤'
                    or _picker_heading(frame,reader)!=('book','选择怪兽变为里侧守备表示。')
                    or (ready and not self._same_panel_pick(frame,reader,'book'))
                    or (not ready and self.panel_pick)):return None
        if self.effect!='book' and title.startswith('选择怪兽变为里侧守备表示'):
            return None  # do not re-confirm a stale Book target as a generic OK
        if (title.startswith(('选择卡并将其破坏','选择要破坏的卡','选择要破坏的魔法'))
                and (self.effect!='trap' or not legal_enemy_slots(frame))):
            return None
        if self.effect and ok in ('确定','确认','决定'):
            if self.effect=='earth' and self.routes and self.routes.active:
                command=self.routes.bounce(frame,reader,self.observed_turn)
                if command and not self.routes.active:
                    self.effect=None
                    self.twin_bounce=False
                    self.state='scan'
                return command
            if self.discard:title+=line(frame,reader,(708,515,923,542),.55)
            discarding=self.discard and any(k in title for k in ('丢弃','弃掉','舍弃','手牌','手卡','扔掉','送去墓地'))
            if self.direct_break and self.discard and not discarding:return None
            if self.effect=='earth' and self.twin_bounce:
                twins=[s for s in legal_enemy_slots(frame) if _dragon_slot(frame,reader,s,'twin')]
                if len(twins)!=1:return None
                if blue_ratio(frame,(681,876,944,926))<=.61:
                    if twins[0] in self.disruption_tried:return None
                    self.disruption_tried.add(twins[0])
                    return self._remember_panel(frame,px(*twins[0]),'earth','大地新宇侠 · 选择双爆裂龙',guarded)
                if (twins[0] not in self.disruption_tried or not _selected_enemy(frame,*twins[0])
                        or known_battle_wall(line(frame,reader,(584,232,772,268),.90))!='twin'):
                    return None
                self.twin_bounce=False
            if blue_ratio(frame,(681,876,944,926))>.61:
                if self.disruption_context=='named_break' and not discarding:
                    selected=line(frame,reader,(584,232,980,268),.78)
                    if not any(name in selected for name in self.interrupt_aliases):
                        remaining=[slot for slot in legal_enemy_slots(frame) if slot not in self.disruption_tried]
                        if time.monotonic()-self.action_time<.45:return None
                        if remaining:
                            self.disruption_tried.add(remaining[0])
                            self.action_time=time.monotonic()
                            return self._remember_panel(frame,px(*remaining[0]),'destroy','核对雷破打断目标',guarded)
                        if line(frame,reader,(482,903,542,945),.68)=='取消':
                            self.effect=None
                            self.disruption_context=None
                            return self._cancel_panel('取消未确认的雷破目标')
                        return None
                if discarding:
                    if self.disruption_context=='named_break' and not getattr(self,'break_cost_verified',False):
                        return None
                    self.break_cost_verified=False
                    self.verified_discard_budget=max(0,self.verified_discard_budget-1)
                    self.discard=False
                else:
                    self.effect=None
                    self.disruption_context=None
                    self.direct_break=None
                    if lethal_book:self.chain_target=None
                self.state='scan'
                self.panel_pick=None
                return px(811,901),'确认弃牌' if discarding else '确认干扰目标'
            if discarding:
                cards=card_matches(frame)
                named_break=self.disruption_context=='named_break'
                for key in (('gardna','alias') if named_break else ('gardna','neos','trap','alias','cyclone','book','poly','instant','mole','fusion')):
                    for name,pos in cards:
                        if name==key and card_side(frame,round(pos[0]*1626),round(pos[1]*971))=='own':
                            choice=self._remember_panel(frame,pos,'discard','雷破弃牌 · '+key,guarded,key)
                            if not choice:continue
                            self.break_cost_verified=True
                            return choice
                if guarded:return None
                if not named_break and card_side(frame,545,639)=='own':return px(545,639),'雷破弃牌'
                return None
            slots=legal_enemy_slots(frame)
            if slots:
                if self.disruption_context=='named_break':
                    remaining=[slot for slot in slots if slot not in self.disruption_tried]
                    if remaining:
                        self.disruption_tried.add(remaining[0])
                        self.action_time=time.monotonic()
                        return self._remember_panel(frame,px(*remaining[0]),'destroy','核对雷破打断目标',guarded)
                    return None
                bound_attack=self.disruption_context in ('dangerous_attack','lethal_attack')
                pos=target_slot(frame,reader,100000,strongest=True,
                                intercept=self.effect=='trap',
                                preferred=self.chain_target if bound_attack else None,
                                strict=bound_attack)
                group={'trap':'destroy','book':'book','earth':'earth'}.get(self.effect)
                if pos and any(abs(px(x,y)[0]-pos[0])<.02 and y==639 for x,y in slots):
                    return self._remember_panel(frame,pos,group,'干扰对手怪兽',guarded or lethal_book)
                if lethal_book or (bound_attack and len(slots)>1):
                    if line(frame,reader,(482,903,542,945),.62)=='取消':
                        self.effect=None
                        self.disruption_context=None
                        if lethal_book:self.chain_target=None
                        return self._cancel_panel('取消未核实的攻击怪兽')
                    return None
                return self._remember_panel(frame,px(*slots[0]),group,'选择对手卡片',guarded)
            if blue_ratio(frame,(482,903,542,945))>.54:
                self.effect=None
                return self._cancel_panel('取消未核实目标')
            return None
        if not any(k in title for k in ('选择','素材','墓地','召唤','攻击对象','送去','返回卡组','放回卡组','回到卡组','返回牌组','展示','出示','加入手牌')):
            return False
        if '攻击对象' in title and getattr(self,'bounce',False) and self.attack_power==450:
            # A lone blocker is auto-targeted. A new choice means the board changed.
            if line(frame,reader,(482,903,542,945),.62)=='取消':
                self.state='battle'
                self.bounce=False
                return self._cancel_panel('取消未核实的攻击目标')
            return None
        search='加入手卡' in title or '牌组加' in title or (self.search_retry is not None and title.startswith('选择卡从'))
        choosing_extra='融合怪兽' in title or '额外卡组' in title
        if '攻击对象' in title and self.routes and self.routes.knight.targeting:
            blade=self.routes.knight
            if (self.pending_attacker!=blade.lane or self.attack_power!=2500
                    or self.observed_turn!=self.turn or ok not in ('确认','确定')):return None
            action=blade.panel(frame,reader,self.turn)
            if action:
                self.action_time=time.monotonic()
                if not blade.targeting:self.state='battle'
                return action
            if time.monotonic()-self.action_time>=1.5 and line(frame,reader,(482,903,542,945),.90)=='取消':
                blade.targeting=False
                self.state='battle'
                return self._cancel_panel('骑士 · 取消未核实攻击目标')
            return None
        if self.alt_retry is not None and '攻击对象' not in title:return None
        if ok in ('确定','确认','决定') and blue_ratio(frame,(681,876,944,926))>.61:
            if (self.fusion_type!='god' and (choosing_extra or '融合素材' in title
                    or (self.fusion_type in ('brave','knight','earth')
                        and any(s in title for s in ('移回其拥有者','选择卡送去墓地'))))):
                return None  # no matching recorded pick: never accept a highlighted default
            if '移回其拥有者' in title:
                if not self.waiting or self.fusion_type=='brave':return None
                self.brave_proof=None
            if choosing_extra:
                # A highlighted footer after the animation is not proof that
                # this run selected anything. Never confirm a skipped frame.
                if not self.waiting or self.fusion_type not in ('brave','earth','knight','god') or self.materials:
                    return None
                self.extra_cover_waits=0
            if self.waiting and search:
                correction=self._check_brave_search(frame,reader)
                if correction:
                    return self._remember_panel(frame,correction[0],'search',correction[1],guarded,'fusion')
                if correction is None:return None
            self.search_retry=None
            if '攻击对象' in title and not getattr(self,'bounce',False):
                name=line(frame,reader,(584,232,980,268),.76)
                wall=known_battle_wall(name)
                if not wall and self.alt_retry is None and self.attack_power>=3000 and any(
                        _selected_enemy(frame,*s) and _dragon_slot(frame,reader,s,'twin')
                        for s in legal_enemy_slots(frame)):
                    return None
                if self.alt_retry is not None:
                    slot=self.alt_retry
                    if (name not in ('青眼亚白龙','青眼亞白龍')
                            or line(frame,reader,(25,550,204,589),.90)!=name
                            or not _selected_enemy(frame,*slot)
                            or not _dragon_slot(frame,reader,slot,'alternative')):
                        return None
                    attack=line(frame,reader,(747,266,884,306),.90)
                    if not re.fullmatch(r'ATK/[0-9]{3,4}',attack) or int(attack[4:])>=self.attack_power:
                        return None
                    self.alt_retry=None
                if wall:
                    life=opponent_lp(frame,reader) if wall=='twin' else None
                    attack=line(frame,reader,(747,266,884,306),.90) if life else ''
                    can_hit=(life and self.fusion_type!='knight' and re.fullmatch(r'ATK/[0-9]{3,4}',attack)
                             and self.attack_power-int(attack[4:])>=life)
                    if not can_hit:
                        retry=self._retarget_twin(frame,reader) if wall=='twin' else None
                        if retry:return self._remember_panel(frame,retry[0],'attack',retry[1],guarded)
                        if line(frame,reader,(482,903,542,945),.62)=='取消':
                            self.state='battle'
                            self.waiting=False
                            return self._cancel_panel('取消攻击 · 已确认战斗抗性')
                        return None
            self.state='scan'
            self.waiting=False
            self.panel_pick=None
            if self.warm_fusion and len(self.materials)==2:self.warm_fusion=False
            return px(811,901),'确认选择'
        # The title slides in before the grid. Until the footer appears the
        # artwork below it can still belong to a card on the field.
        if ok not in ('确定','确认','决定'):return None
        if self.search_retry is not None and search:return None  # never click the replacement twice
        if self.waiting and time.monotonic()-self.action_time<1.5:return None
        if '任意效果' in title and card_side(frame,545,639)=='own':
            key=next((name for name,pos in card_matches(frame) if _picker_slot(pos)==(545,639)),None) if frame is not None else None
            if guarded and key!='brave':return None
            return self._remember_panel(frame,px(545,639),'optional','选择可发动效果',guarded,key)
        if '攻击对象' in title:
            if self.alt_retry is not None:return None
            bounce=getattr(self,'bounce',False)
            defending=getattr(self,'planned_defense',False)
            target=target_slot(frame,reader,100000 if bounce else getattr(self,'attack_power',0),
                               preferred=getattr(self,'planned_defender',None),
                               defending=defending,strict=defending or (bounce and self.planned_defender is not None))
            if target:return self._remember_panel(frame,target,'attack','选择已核实攻击目标',guarded)
            # The first populated portrait is not necessarily a safe target.
            legal=legal_enemy_slots(frame)
            if legal and any(card_side(frame,x,y)=='own' for y in (639,757)
                             for x in (545,652,759,866,973,1080)):return None
            from jaden_battle_evidence import zero_atk_target
            zero=zero_atk_target(self,frame,reader,legal)
            if zero:
                choice=self._remember_panel(frame,zero,'attack','选择已核实攻击目标 · 0 ATK',True)
                if choice:
                    self.waiting=True
                    self.action_time=time.monotonic()
                    return choice
            if (legal==[(545,639),(652,639)] and ok=='确认' and not self.waiting
                    and self.state in ('attack_target','battle') and not bounce and not defending
                    and self.planned_defender is None and self.pending_attacker in self.attacked
                    and self.observed_turn==self.turn and 3000<=self.attack_power<=9999 and reader is not None
                    and _paired_set_targets(frame,reader,self.pending_attacker,self.attack_power,
                                            self.turn,self.left_attack_menu)):
                strict=guarded or self.left_attack_menu is not None
                self.left_attack_menu=None
                self.waiting=True
                self.action_time=time.monotonic()
                return self._remember_panel(frame,px(*legal[0]),'attack','选择已核实里守目标',strict)
            if len(legal)==1 and not any(field_stats(frame,reader,True)):
                # A damaged red edge must not turn either half of a pair into
                # the legacy single-target fallback.
                if all(_horizontal_back(frame,x) is not None for x in (545,652)):return None
                if bounce or getattr(self,'attack_power',0)>=1800:
                    return self._remember_panel(frame,px(*legal[0]),'attack','攻击唯一可选暗牌',guarded)
            if time.monotonic()-getattr(self,'action_time',0)>=1.5:
                back=line(frame,reader,(482,903,542,945),.62)
                if back=='取消':
                    self.state='battle'
                    return self._cancel_panel('取消未核实的攻击目标')
                if back=='←' and self._ambiguous_attack_back(frame,reader,legal):
                    # Consume this declaration only. A delayed picker cannot
                    # send another Back; other attackers remain available.
                    self.state='battle'
                    self.pending_attacker=self.planned_defender=self.left_attack_menu=None
                    self.attack_power=0
                    return self._cancel_panel('取消攻击 · 同图目标无法区分')
            return None
        # Neos Fusion can still obscure the centre of an otherwise ready grid.
        # Give the overlay at most two reads; never relax the portrait, level
        # or material checks if it remains visible.
        if choosing_extra and self.extra_cover_waits<2 and large_card(frame):
            self.extra_cover_waits+=1
            return None
        options=card_matches(frame,extra=True) if choosing_extra else card_matches(frame)
        spare_field=None
        if choosing_extra:
            from jaden_extra import ExtraBoard, order_extra
            context=self.extra_board if hasattr(self,'extra_board') else ExtraBoard(turn=self.turn or 1)
            twin=(self.fusion_source in ('instant','fusion') and context.turn>1
                  and _visible_twin(frame,reader))
            # The generic picker knows three reliable recipes. Additional
            # cards require their own opt-in, proof-bound transaction below.
            order=[k for k in order_extra(self.fusion_source,context,twin or getattr(self,'prefer_earth',False))
                   if k in ('brave','earth','knight')]
            if secondary and secondary.guard_grid(self,frame,reader,extra=True):return None
            if self.routes and self.turn==self.observed_turn:
                order=self.routes.extra_order(frame,reader,self.turn,self.fusion_source,order,options)
                if secondary and secondary.busy:return secondary.open(self)
            if self.fusion_source=='poly' and not guarded:
                # Miracle Fusion cannot substitute contact-only Neos. Divine
                # Neos is a regular Fusion Summon when the game offers it.
                if (not any(name in order for name,_ in options)
                        and title=='选择一个融合怪兽特殊召唤。'
                        and ok=='确认'
                        and line(frame,reader,(25,550,152,588),.89) in ('奇迹结合','奇迹融合')):
                    pos=divine_fusion_slot(frame)
                    if pos is not None:
                        self.fusion_type='god'
                        self.materials=[]
                        self.action_time=time.monotonic()
                        self.waiting=True
                        return pos,'选择融合怪兽 · god'
            self.materials=[]
            self.brave_proof=None
            label='选择融合怪兽'
        elif (self.fusion_type=='brave' and self.fusion_source in _BRAVE_MATERIAL_RANK
                and any(t in title for t in ('移回其拥有者','素材','送去','放回卡组','回到卡组','返回牌组'))):
            verified=self._verified_brave_slots(frame,reader,title,options)
            ranked=rank_brave_materials(self.fusion_source,self.materials,verified)
            if not ranked:return None
            if (self.fusion_source=='fusion' and (ranked[0][0]=='mole'
                    or (ranked[0][0]=='gardna' and self.gardna_finish))
                    and self.brave_proof==('neos',self.turn,'fusion')
                    and self._brave_fusion_page(frame,reader)):
                def zone_at(point):
                    x=545+107*round((point[0]*1626-545)/107)
                    return _material_zone(frame,x,638 if point[1]*971<698 else 757)
                if ranked[0][0]=='mole':
                    ranked=rank_brave_materials('fusion',self.materials,verified,zone_of=zone_at)
                    if ranked[0][0]=='alias' and zone_at(ranked[0][1])=='deck':
                        spare_field='spare-field-mole'
                elif (self.routes and self.routes.approved and not self.routes.active
                        and self.target==('fusion','fusion') and not self.attacked
                        and zone_at(ranked[0][1])=='field'
                        and sum(k=='gardna' for k,_ in ranked)==1):
                    # A compulsory menu, not an instruction to cast. Bind one
                    # real deck copy and preserve both Gardna and the sole Mole.
                    from jaden_route_vision import gardna_finish
                    deck=[(k,p) for k,p in verified if k=='alias' and zone_at(p)=='deck']
                    if deck and gardna_finish(frame,reader,self.turn,self.gardna_finish):
                        ranked=deck[:1]
                        spare_field='spare-field-gardna'
                        logging.info('fusion-route: 保留场上死灵600补刀，改用牌组次新宇侠 turn=%s',self.turn)
            last=('gardna' if self.fusion_source=='instant' else 'alias')
            if ranked[0][0]==last and not spare_field and not self._last_brave_material(frame,reader,options,False):
                if self.fusion_source!='fusion':return None
                spare_field=self._brave_second_deck(frame,reader,options)
                if not spare_field:return None
            order=[ranked[0][0]]
            options=ranked
            label='选择融合素材'
        elif '移回其拥有者' in title or (self.contact and any(k in title for k in ('素材','返回卡组','放回卡组','回到卡组','返回牌组'))):
            # Contact shuffles away GY resources rather than feeding the GY.
            if not self.contact or self.fusion_type not in ('earth','knight'):return None
            order={'earth':['neos','mole'],
                   'knight':['neos','alias','gardna']}[self.fusion_type]
            order=[k for k in order if k not in self.materials]
            label='选择融合素材'
        elif '墓地' in title and any(k in title for k in ('放置','场上','特殊召唤')):
            order=['brave','neos','gardna','alias','mole']
            label='从墓地返回场上'
        elif any(k in title for k in ('墓地','素材','送去')):
            if self.fusion_type=='god':
                if self.fusion_source!='poly' or len(self.materials)>=5:
                    return None
                # Respond only to identified HERO/Neos/Neo-Spacian entries the
                # game currently offers. A second physical copy is legal.
                order=['neos','mole','alias','brave','earth','knight']
            elif self.fusion_type=='earth':
                order=['neos','mole']
            elif self.fusion_type=='knight':
                order=['neos','gardna','alias']
            elif self.fusion_type=='brave' and self.fusion_source=='poly':
                order=['neos','mole','gardna']
            else:
                return None
            if self.fusion_type!='god':
                order=[k for k in order if k not in self.materials]
            label='选择融合素材'
        elif '加入手' in title or '牌组加' in title:
            order=['fusion','instant','neos','alias']
            label='检索补牌'
        elif '攻击' in title or '怪兽' in title and '对象' in title:
            order=['gardna','mole','alias','neos','brave']
            label='选择攻击目标'
        else:
            order=['neos','alias','fusion','instant','gardna','mole']
            label='选择技能卡片'
        if label=='选择融合素材' and self.routes:
            chosen=self.routes.material(frame,reader,self.observed_turn,self.fusion_source,
                                        self.fusion_type,self.materials,options)
            if chosen is not None:options=chosen
        for key in order:
            for name,pos in options:
                if name!=key:continue
                if pos[1]>.72 and card_side(frame,round(pos[0]*1626),round(pos[1]*971))!='own':continue
                if label=='选择融合怪兽':
                    if not _level_seven_slot(frame,reader,pos):continue
                    if not self._remember_fusion_pick(frame,reader,name,pos,True):continue
                    if secondary:secondary.bound()
                    self.warm_fusion=warm
                    self.fusion_type=name
                    self.twin_bounce=twin and name=='earth'
                if label=='选择融合素材':
                    if warm and ((not self.materials and name!='neos')
                                 or card_side(frame,round(pos[0]*1626),round(pos[1]*971))!='own'):continue
                    if self.fusion_type in ('brave','earth','knight'):
                        if self.fusion_source not in ('instant','fusion','poly'):continue
                        if (self.fusion_source=='poly' or self.fusion_type!='brave') and not _fusion_prompt(
                                frame,reader,self.fusion_source):continue
                        if not self._remember_fusion_pick(frame,reader,name,pos,False):continue
                    if spare_field:
                        self.brave_proof=(spare_field,self.turn,self.fusion_source)
                    elif self.brave_proof:
                        last='gardna' if self.fusion_source=='instant' else 'alias'
                        self.brave_proof=(name,self.turn,self.fusion_source) if name==last else None
                    self.materials.append(name)
                self.action_time=time.monotonic()
                if label=='检索补牌':
                    choice=self._remember_panel(frame,pos,'search',label+' · '+name,guarded,key)
                    if not choice:continue
                    self.waiting=True
                    return choice
                self.waiting=True
                if self.fusion_pick:
                    # Recovery was proved on the complete grid, not just
                    # the chosen portrait. Do not let the older generic
                    # retry re-send it on a partly obscured grid.
                    self.fusion_retry=(None if spare_field in _SECOND_DECK_BRAVE
                                       else _FusionRetry.arm(self,frame,reader,False))
                    self.brave_fade=self.poly_knight_fade=self.contact_earth_fade=None
                    if (self.fusion_retry and label=='选择融合怪兽' and name=='brave'
                            and self.fusion_source=='fusion' and self.fusion_pick[5] in (None,'deck')
                            and self.target==('fusion','fusion')):
                        self.brave_fade=(self.fusion_retry,_extra_icon(frame,*self.fusion_pick[3:5]))
                    elif label=='选择融合怪兽' and name=='knight':
                        self._remember_poly_knight_fade(frame,reader)
                    elif (self.fusion_retry and label=='选择融合怪兽' and name=='earth'
                          and self.fusion_source=='instant' and self.target==('fusion','instant')
                          and line(frame,reader,(1243,811,1360,837),.90)=='发动[奇迹接触]'):
                        badge=_extra_icon(frame,*self.fusion_pick[3:5])[4:24,2:22]
                        self.contact_earth_fade=(self.fusion_retry,badge)
                return pos,label+' · '+name
        # First occupied cell of a required choice, restricted to the duel overlay.
        if label in ('选择融合怪兽','选择融合素材'):
            return None  # an occupied first cell is not an identified option
        if not guarded and ok in ('确定','确认') and np.asarray(frame.crop((516,600,577,687))).std()>40:
            return px(545,639),label
        return None

    def _after_earth(self,turn):
        # Only a completed, locally issued Contact. In particular, never
        # interrupt the picker of an already activated Miracle Fusion.
        routes=self.routes
        return bool(routes and routes.approved and turn==self.turn==self.observed_turn
                    and self.target==('fusion','instant') and 'instant' in self.tried
                    and not self.tried.intersection(('poly','fusion')) and self.fusion_turn!=turn
                    and self.fusion_source=='instant' and self.fusion_type=='earth'
                    and self.materials==['neos','mole'] and self.earth_checked
                    and not (self.attacked or self.menu_attempts or self.pending_attacker
                             or self.effect or self.chain_choice or self.waiting or self.panel_pick
                             or self.fusion_pick or self.fusion_retry or self.resume_grid
                             or self.discard or self.search_retry or self.pending_set_slot
                             or self.landing or self.pending_neos_slot or routes.offer or routes.active)
                    and not (routes.secondary and (routes.secondary.armed or routes.secondary.busy
                                                   or routes.secondary.grid_since is not None)))

    def _direct_clear_scope(self,turn,spell):
        routes=self.routes
        if (not self.goal_live or not routes or not routes.approved or turn!=self.turn
                or turn!=self.observed_turn or self.fusion_turn==turn
                or self.attacked or self.menu_attempts or self.pending_attacker
                or self.effect or self.chain_choice or self.waiting or self.panel_pick or self.discard
                or self.fusion_pick or self.fusion_retry or self.pending_set_slot or self.search_retry
                or self.pending_trap_hand_count is not None or self.landing or self.pending_neos_slot
                or routes.offer or routes.active
                or (routes.secondary and (routes.secondary.armed or routes.secondary.busy
                                           or routes.secondary.grid_since is not None))):
            return False
        return (spell=='right-brave'
                or (spell=='instant' and self.summoned and self.target==('summon','mole'))
                or (spell=='fusion' and self.target==('fusion','instant') and 'instant' in self.tried
                    and self.fusion_source=='instant' and self.fusion_type=='brave'
                    and self.materials==['neos','mole']))

    def step(self,frame,reader,top,turn):
        if self.turn!=turn:self.begin(turn)
        if self.delayed_break_set:self._observe_delayed_break(frame,reader,top,turn)
        closed,self.closed_contact=self.closed_contact,None
        previous,self.goal_sample=self.goal_sample,None
        prev_direct,self.direct_clear_sample=self.direct_clear_sample,None
        prev_right,self.right_direct_sample=self.right_direct_sample,None
        if '抽' in top:
            if phase_visible(frame):return None
            if large_card(frame):
                label,point='跳过抽卡展示',(.50,.49)
            elif turn_dialogue(frame):
                label,point='跳过回合对白',(.68,.72)
            elif '抽卡' in line(frame,reader,(748,616,878,685),.60):
                label,point='抽牌',(.50,.66)
            else:
                return None
            now=time.monotonic()
            count,last=self.draw_clicks.get(label,(0,0))
            if count>=2 or (count and now-last<.85):return None
            self.draw_clicks[label]=count+1,now
            return point,label
        battle='战斗' in top or '战步' in top
        if battle and self.goal_preserved:
            logging.info('fusion-goal: battle turn=%s 已进入战斗步骤，按现有攻击菜单逐次复核',turn)
            self.goal_preserved=False
            if self.state in ('pressure_phase','direct_clear_phase'):self.state='phase'
            self.direct_clear_offer=self.right_direct_reference=None
        if not battle and '行动' not in top:return None
        # The session has already handled any modal. Only advance a visible
        # speech bubble or full card while the normal action menu is hidden.
        if self.state in ('scan','battle','attack_target','phase','end') and frame is not None and not phase_visible(frame):
            label=None
            if turn_dialogue(frame):
                label,point='跳过决斗对白',(.68,.72)
            elif large_card(frame):
                label,point='跳过卡片展示',(.5,.49)
            if label:
                if self.last_animation==label:return None
                self.last_animation=label
                return point,label
            if (battle and top.startswith('你') and self.state in ('scan','battle','attack_target')
                    and not self.closed_wall_detail and not self.waiting and not self.bounce
                    and not self.effect and not self.chain_choice and reader is not None
                    and _settled_twin_detail(frame,reader,turn)):
                self.closed_wall_detail=True
                self.state='battle'
                return (.69,.5),'收起已结算的双爆详情'
        self.last_animation=None
        def button(choices,rect=(475,553,1150,932)):
            boxes=region(frame,reader,rect)
            return text_target(boxes,choices,[.29,.2,.712,.99],frame.size,.65)
        # During the slide into battle the previous phase buttons can
        # remain visible after the heading changes. Let that menu close.
        # The phase menu can outlast the first click and then appear as
        # the new Battle menu. Do not retry or hit its End option mid-slide.
        if self.battle_entry_time is not None:
            if battle and phase_visible(frame):
                self.battle_entry_time=None
            elif time.monotonic()-self.battle_entry_time<4.0:
                return None
            else:
                self.battle_entry_time=None
        if self.phase_time is not None:
            if not phase_visible(frame) and time.monotonic()-self.phase_time<1.45:
                return None
            self.phase_time=None
        if self.state=='earth_menu':
            title=line(frame,reader,(584,232,980,268),.55)
            if re.search('大地新[宇字]侠',title):
                point=button(['发动效果','发动'],(626,681,1002,796))
                if point:
                    self.state='scan'
                    self.effect='earth'
                    self.disruption_tried.clear()
                    self.discard=False
                    return point,'发动大地新宇侠'
            if time.monotonic()-self.action_time<.95:return None
            self.state='scan'
            return (.69,.5),'收起未核实的怪兽菜单'
        if self.state=='end':
            yes=button(['是','确定','确认'],(565,465,1070,795))
            if yes:return yes,'确认结束回合'
            return phase_button(frame,turn,True)
        if self.state=='position':
            flip=button(['反转召唤','反轉召喚','翻转召唤','翻轉召喚'],(556,634,1071,806)) if frame is not None else None
            if flip:
                self.state='scan'
                return flip,'反转召唤 · 恢复战斗'
            if line(frame,reader,(754,743,872,772),.63)=='攻击状态' and line(frame,reader,(754,725,872,752),.6)=='改为':
                self.state='scan'
                return px(813,700),'转为攻击表示'
            target=button(['攻击状态','攻击表示','变更为攻击表示','变为攻击表示','攻击形式'],(562,655,1063,807))
            if target:
                self.state='scan'
                return target,'转为攻击表示'
            if time.monotonic()-self.action_time<1.25:return None
            self.state='scan'
            return (.69,.5),'取消表示变更'
        if self.state=='hand':
            action,name=self.target
            if self.routes and self.routes.offer and action=='fusion':
                import jaden_route_vision as proof
                route=self.routes.offer
                if ((turn,name)!=(route.turn,route.source) or self.observed_turn!=turn
                        or self.effect or self.chain_choice or self.waiting
                        or not proof.turn_ok(frame,reader,turn)):return None
            label=line(frame,reader,(683,732,813,778),.56)
            center=line(frame,reader,(759,730,870,780),.56) if action=='set' else ''
            right=line(frame,reader,(844,733,928,778),.56) if action=='set' else ''
            title=line(frame,reader,(584,232,980,268),.5) if action in ('fusion','support') or name in ('book','cyclone') else ''
            if name=='book':
                # The wide crop can drop the leading 月 and include background.
                # A clipped suffix only permits a reread, not a click.
                if not title or title.startswith(('之书','之書')):
                    title=line(frame,reader,(584,232,720,268),.90)
                if title not in ('月之书','月之書'):title=''
            self.state='scan'
            if action=='summon' and '召唤' in label and '上级' not in label:
                self.summoned=True
                self._arm_landing(frame,reader)
                return px(754,715),'通常召唤 · '+name
            if action=='fusion' and name in ('instant','poly') and self.fusion_turn!=turn and '发动' in label:
                # The international client uses 奇迹结合 for Miracle Fusion (CID 6432).
                expected='奇迹接触' if name=='instant' else '奇迹融合'
                if name=='poly' and title=='奇迹结合':expected=title
                if name=='instant':
                    # Only the two observed wide-crop errors permit a reread.
                    # The short title alone also appears in the search grid.
                    if (title in ('奇迹接','奇迹接触品') and label=='发动效果'
                            and line(frame,reader,(584,232,728,268),.90)==expected
                            and line(frame,reader,(25,550,144,589),.90)==expected
                            and line(frame,reader,(683,732,813,778),.90)=='发动效果'):
                        title=expected
                    matched=(top.startswith('你') and '行动' in top and title==expected
                             and label in ('发动','发动效果'))
                else:
                    matched=expected in title
                if matched:
                    self.fusion_type=None
                    self.brave_proof=None
                    self.materials=[]
                    self.contact=name=='instant'
                    self.fusion_source=name
                    self.earth_checked=False
                    self._arm_landing(frame,reader)
                    if self.routes:self.routes.activate(turn,name)
                    return px(754,715),'发动'+expected
            if action=='fusion' and name=='fusion' and self.fusion_turn!=turn and '发动' in label and ('新宇结合' in title or '新宇融合' in title):
                self.fusion_type=None
                self.brave_proof=None
                self.materials=[]
                self.contact=False
                self.fusion_source='fusion'
                self.earth_checked=False
                self.fusion_turn=turn
                exact=(title=='新宇结合' and label=='发动效果'
                       and line(frame,reader,(584,232,728,268),.90)=='新宇结合')
                if exact and self.brave_right_bridge==('vacant',turn,self.hand_point):
                    self.brave_right_bridge=('cast',turn,self.hand_point)
                else:self.brave_right_bridge=None
                if self.neos_floor and exact:
                    self.pending_neos_slot=('spell',time.monotonic())
                else:self.neos_floor=self.pending_neos_slot=None
                self._arm_landing(frame,reader)
                if self.routes:self.routes.activate(turn,name)
                return px(754,715),'发动新宇结合'
            if (action=='support' and '发动' in label and named_quick_spell(name,title)
                    and (name!='cyclone' or (self.cyclone_ready and time.monotonic()-self.action_time<4))):
                self.effect=name
                self.discard=False
                self.disruption_context=None
                self.disruption_tried.clear()
                self.cyclone_ready=False
                self.cyclone_target=None
                self.cyclone_cast=(turn,time.monotonic()) if name=='cyclone' else None
                self.cyclone_pair=False
                return px(754,715),'发动'+('月之书' if name=='book' else '旋风')
            if action=='set':
                set_terms=('放置','盖放','覆盖','覆蓋','放盖','放蓋')
                matched=lambda value:any(term in value for term in set_terms)
                named=name not in ('book','cyclone') or named_quick_spell(name,title)
                if name=='trap':
                    named=(self.selected_trap is not None
                           and line(frame,reader,(584,232,728,268),.90)=='雷破')
                if name=='book' and turn>1:
                    # No Set button means no legal placement; never fall back
                    # to the left Activate button or a partial negative label.
                    if right=='放置,':
                        # The wide crop caught a comma beside Set. Re-read
                        # only that button, never strip arbitrary suffixes.
                        named=(title=='月之书' and label=='发动效果' and center in ('','效果放')
                               and self.hand_point is not None and 'book' in self.tried
                               and self.observed_turn==turn and top=='你行动步骤'
                               and not (self.waiting or self.effect or self.chain_choice or self.discard
                                        or self.pending_set_slot or self.pending_trap_hand_count is not None)
                               and 0<=time.monotonic()-self.action_time<6
                               and frame is not None and frame.size==(1626,971)
                               and line(frame,reader,(973,61,1050,103),.90)==f'回合{turn}'
                               and line(frame,reader,(584,232,720,268),.90)=='月之书'
                               and line(frame,reader,(25,550,152,588),.90)=='月之书'
                               and line(frame,reader,(831,730,917,778),.90)=='放置'
                               and line(frame,reader,(844,735,908,768),.90)=='放置')
                        if named:right='放置'
                    named=named and (right in set_terms or center in set_terms)
                    if right not in set_terms:right=''
                if named and (matched(right) or matched(center) or matched(label)):
                    if name=='gardna':self.summoned=True
                    if name=='trap':
                        self.pending_trap_hand_count,self.trap_before=self.selected_trap
                        self.selected_trap=None
                        self.trap_zone=None
                        self.trap_checks=0
                        self.delayed_break_set=_DelayedBreakSet.remember(
                            frame,reader,turn,self.pending_trap_hand_count,self.trap_before)
                    if name in ('book','cyclone'):
                        self.delayed_break_set=None
                        self.set_turn[name]=turn
                    if self.hand_point and name in ('book','cyclone','trap'):
                        self.pending_set_slot=(turn,name,self.hand_point,_backrow_backs(frame),time.monotonic())
                    x=874 if matched(right) else 811 if matched(center) else 754
                    if x==874:self._arm_landing(frame,reader)
                    return px(x,715),'盖放 · '+name
            if not (label or center or right) and time.monotonic()-self.action_time<1.65:
                self.state='hand'
                return None
            self.selected_trap=None
            if self.routes and action=='fusion':self.routes.offer=None
            if self.hand_point is not None:
                if action=='fusion' and name=='instant' and top=='你行动步骤':
                    self.closed_contact=_ClosedContact.capture(self,frame,reader,turn,title,label)
                self.rejected_hand.setdefault(name,[]).append(self.hand_point)
                self.tried.discard(name)
                self.hand_point=None
            return (.69,.5),'收起卡片'
        if self.state=='direct_clear_phase' and not battle:
            from jaden_goal_gate import battle_offered,clear_direct_key
            key,sent,issued=self.direct_clear_offer
            if time.monotonic()-sent>=5:
                raise RuntimeError('请接手当前回合：未核实直击的战斗入口，未点击结束回合')
            spell=key[1]
            if issued or not self._direct_clear_scope(turn,spell):return None
            cmd=phase_button(frame,turn,False)
            if not cmd or cmd[1]!='进入战斗阶段':return None
            if spell=='right-brave':
                from jaden_right_lethal import battle_ready
                if not battle_ready(self.right_direct_reference,frame,reader,key):return None
            elif not battle_offered(frame,reader,turn) or clear_direct_key(frame,reader,turn,spell)!=key:
                return None
            self.direct_clear_offer=(key,sent,True)
            self.phase_time=self.battle_entry_time=time.monotonic()
            return cmd
        if self.state=='pressure_phase' and not battle:
            from jaden_goal_gate import battle_offered
            if not self._after_earth(turn):
                self.state='scan'
                self.goal_preserved=False
                return None
            if time.monotonic()-self.action_time>=5:
                raise RuntimeError('请接手当前回合：未核实战斗阶段，已保留融合，未点击结束回合')
            cmd=phase_button(frame,turn,False)
            if not cmd or cmd[1]!='进入战斗阶段' or not battle_offered(frame,reader,turn):return None
            self.phase_time=self.battle_entry_time=time.monotonic()
            return cmd
        if self.state=='phase' and not battle:
            cmd=phase_button(frame,turn,False)
            if self.goal_preserved and cmd and cmd[1]=='结束回合':
                logging.info('fusion-goal: unavailable turn=%s 未提供战斗选项，未代点结束',turn)
                self.goal_preserved=False
                return None
            if cmd and cmd[1] in ('进入战斗阶段','结束回合'):
                self.phase_time=time.monotonic()
                if cmd[1]=='进入战斗阶段':self.battle_entry_time=self.phase_time
                if cmd[1]=='结束回合':self.state='end'
            return cmd
        if battle:
            if self.state=='attack_menu':
                if self.routes and self.routes.knight.pending:
                    blade=self.routes.knight
                    if (self.pending_attacker==blade.lane and self.observed_turn==turn
                            and blade.arm(frame,reader,turn)):
                        self.attacked.add(blade.lane)
                        self.state='attack_target'
                        self.action_time=time.monotonic()
                        return px(813,716),f'骑士开路 · 第{blade.issued}击'
                    if time.monotonic()-self.action_time<.95:return None
                    blade.pending=False
                    self.menu_attempts[blade.lane]=2
                    self.state='battle'
                    return (.69,.5),'收起未核实骑士攻击菜单'
                halved=self.bounce and self.attack_power==450
                if self.bounce:
                    verified=(_half_mole_menu(frame,reader) if halved else
                              re.search('新空间[人侠]大地.?鼠',line(frame,reader,(584,232,980,268),.55)))
                    if not verified:
                        if time.monotonic()-self.action_time<.85:return None
                        self.state='battle'
                        self.menu_attempts[self.pending_attacker]=2
                        self.bounce=False
                        return (.69,.5),'取消未核实的大地鼹鼠攻击'
                if halved:
                    # A narrow crop may clip 直接攻击 down to 攻击.
                    attack=line(frame,reader,(755,732,871,778),.80)
                    point=px(813,716) if attack=='攻击' else None
                else:
                    attack=line(frame,reader,(778,736,845,769),.56)
                    if attack!='攻击':
                        attack=line(frame,reader,(755,732,871,778),.58)
                    point=px(813,716) if attack in ('攻击','直接攻击') else button(['攻击','直接攻击'],(694,718,937,793))
                if point:
                    self.left_attack_menu=None
                    # The previous attacker or chain may have changed the board
                    # between opening this menu and pressing Attack. Re-read the
                    # shared target and our current ATK rather than reusing damage.
                    if (self.pending_attacker and not self.bounce and not self.planned_defense
                            and (self.planned_defender is None or self.planned_defender[1]==425)
                            and top.startswith('你') and reader is not None):
                        x,y=self.pending_attacker
                        shown=line(frame,reader,(x-48,y-12,x+48,y+12),.85)
                        current=int(shown[3:]) if re.fullmatch(r'ATK[0-9]{1,5}',shown) else self.attack_power
                        fresh=list(field_stats(frame,reader,True))
                        _remember_shared_attacks(frame,fresh,self.shared_attack_memory)
                        if _lost_shared_attack(frame,current,self.planned_defender,fresh,self.shared_attack_memory):
                            self.state='battle'
                            self.menu_attempts[self.pending_attacker]=2
                            return (.69,.5),'收起怪兽菜单 · 共享区攻击不利'
                        if ((x,y)==(714,607) and self.planned_defender is None and attack=='攻击'
                                and 3000<=self.attack_power<=9999 and shown==f'ATK{self.attack_power}'
                                and self.observed_turn==turn and top=='你战斗步骤'
                                and line(frame,reader,(747,266,884,306),.93)==f'ATK/{self.attack_power}'):
                            digits=np.asarray(frame.crop((707,596,758,617)).convert('L'),dtype=float)
                            self.left_attack_menu=(turn,(x,y),self.attack_power,digits)
                    if self.pending_attacker:
                        self.attacked.add(self.pending_attacker)
                    if (self.brave_right_bridge and self.brave_right_bridge[:2]==('confirmed',turn)
                            and self._stale_brave_material() and attack=='攻击'
                            and self.pending_attacker==_BRAVE_RIGHT_SHARED
                            and self.attack_power in (3400,3600) and top=='你战斗步骤'
                            and _fusion_name(frame,reader,'brave')
                            and line(frame,reader,(747,266,884,306),.94)==f'ATK/{self.attack_power}'):
                        self.brave_right_bridge=('issued',turn,self.attack_power)
                    self.state='attack_target'
                    self.action_time=time.monotonic()
                    return point,'发动攻击'
                if not attack and time.monotonic()-self.action_time<.85:
                    return None
                if halved:
                    self.menu_attempts[self.pending_attacker]=2
                    self.bounce=False
                self.state='battle'
                return (.69,.5),'收起怪兽菜单'
            if self.state=='attack_target':
                # modal() owns the legal target grid, attack replay and
                # confirmation. During automatic resolution the same ATK is
                # still visible; clicking it merely opens the enemy's detail.
                self.state='battle'
                return None
            if not phase_visible(frame):
                cmd=phase_button(frame,turn,True)
                if cmd and cmd[1]=='结束回合':
                    self.phase_time=time.monotonic()
                    self.state='end'
                return cmd
            own=list(field_stats(frame,reader))
            if not own and self.empty_checks<2:
                self.empty_checks+=1
                return None
            if (self.routes and self.fusion_type=='knight' and self.observed_turn==turn
                    and not self.waiting and not self.effect and not self.chain_choice):
                blade=self.routes.knight
                attempts=self.menu_attempts.get(blade.lane,0)
                probe_attack=blade.observe(frame,reader,turn,own,self.attacked,attempts)
                if probe_attack is not None:
                    # Never count a verified Knight as direct-attack damage.
                    own=[unit for unit in own if unit[1]!=blade.lane]
                if probe_attack:
                    self.pending_attacker=blade.lane
                    self.menu_attempts[blade.lane]=attempts+1
                    self.attack_power=2500
                    self.bounce=self.auto_target=False
                    self.planned_defense=bool(blade.issued)
                    self.planned_defender=(813,329) if blade.issued else (912,425)
                    self.state='attack_menu'
                    self.action_time=time.monotonic()
                    return px(blade.lane[0],blade.lane[1]-47),'核实骑士攻击权限'
            own=[(p,pos) for p,pos in own if p>0 and pos not in self.attacked
                 and self.menu_attempts.get(pos,0)<2]
            enemies=list(field_stats(frame,reader,True)) if own else []
            if enemies:_remember_shared_attacks(frame,enemies,self.shared_attack_memory)
            main_count,_=board_load(frame) if own else (0,False)
            unread=max(0,main_count-sum(y==329 for _,(_,y) in enemies))
            life=opponent_lp(frame,reader) if enemies and reader is not None and not unread else None
            (removed,damage),move=attack_plan(own,enemies,life)
            if own and not enemies:
                attacker=min(own,key=lambda unit:(self.menu_attempts.get(unit[1],0),-unit[0],unit[1]))
                move=(attacker,None)
            # Grand Mole can clear the last visible blocker without consuming
            # a larger monster's strike. Still verify the name in its menu.
            bounce=False
            if len(enemies)==1 and enemies[0][0]>=1900:
                mole=next((unit for unit in sorted(own) if unit[0]==900 and not unread),None)
                if mole is None:mole=_half_mole(frame,reader,own,enemies)
                if mole and not (life and damage>=life) and (not removed or sum(p for p,pos in own if pos!=mole[1])>damage):
                    move=(mole,enemies[0][1])
                    bounce=True
                    unread=0  # Normal clear count or the stronger five-zone proof above.
            if not bounce and not unread and not (life and damage>=life):
                wall=verified_large_wall(enemies,own)
                mole=next((unit for unit in own if unit[0]==900),None)
                if wall and mole:
                    # Menu opening later must read Grand Mole's name. Ties and
                    # an unreconciled column never get this targeted exception.
                    move=(mole,wall[1])
                    bounce=True
            self.planned_defense=False
            if (move is None or not enemies and unread) and own and unread:
                defense_line=list(enemy_defenders(frame,reader,enemies))
                safe=[(unit,(p,pos)) for unit in sorted(own) for p,pos in defense_line
                      if unit[0]>p]
                if safe:
                    unit,(_,pos)=safe[0]
                    move=(unit,pos)
                    self.planned_defense=True
            if move and not enemies and unread and not self.planned_defense and move[0][0]<1800:
                move=None
            if move and not bounce and not self.planned_defense and _lost_shared_attack(
                    frame,move[0][0],move[1],enemies,self.shared_attack_memory):
                move=None
            if move:
                (power,(x,y)),self.planned_defender=move
                self.alt_retry=None
                self.bounce=bounce
                self.pending_attacker=(x,y)
                self.left_attack_menu=None
                self.auto_target=len(enemies)+unread<=1
                self.menu_attempts[x,y]=self.menu_attempts.get((x,y),0)+1
                self.action_time=time.monotonic()
                self.attack_power=power
                self.state='attack_menu'
                return px(x,y-47),f'选择己方怪兽 · ATK {power}'
            cmd=phase_button(frame,turn,True)
            if cmd and cmd[1]=='结束回合':self.state='end'
            return cmd
        if not phase_visible(frame):
            phase=phase_button(frame,turn,False)
            if phase:self.state='phase'
            return phase
        hand=None
        if self.pending_trap_hand_count is not None:
            hand=card_matches(frame,True)
            if not self._settle_break(frame,hand):return None
        if turn>1 and not self.position_checked and frame is not None and reader is not None:
            defenders=list(defensive_attackers(frame,reader))
            if defenders:
                enemy=list(field_stats(frame,reader,True))
                own=list(field_stats(frame,reader))
                enemy_def=list(enemy_defenders(frame,reader,enemy))
                count,_=board_load(frame)
                unread=count>sum(y==329 for _,(_,y) in enemy+enemy_def)
                for power,(x,y) in sorted(defenders,reverse=True):
                    if (x,y) not in self.position_tried and improves_battle((power,(x,y)),own,enemy,enemy_def,unread):
                        self.position_tried.add((x,y))
                        self.state='position'
                        self.action_time=time.monotonic()
                        return px(x,y-47),'检查守备怪兽'
            self.position_checked=True
        goal_ready=(self.goal_live and turn>1 and top=='你行动步骤' and self.state=='scan'
                    and not self.effect and not self.chain_choice and not self.waiting
                    and not self.discard and not self.attacked and not self.fusion_pick
                    and not self.search_retry and not self.pending_attacker
                    and not (self.contact and len(self.materials)<2)
                    and not (self.fusion_source and len(self.materials)==1)
                    and reader is not None and frame is not None and frame.size==(1626,971))
        if goal_ready and self._direct_clear_scope(turn,'right-brave'):
            from jaden_right_lethal import probe
            opened=phase_button(frame,turn,False)
            if opened and opened[1]=='打开阶段菜单':
                status,self.right_direct_sample=probe(frame,reader,turn,prev_right)
                if status=='verify':return None
                if status=='direct':
                    self.direct_clear_offer=(prev_right.key[1:],time.monotonic(),False)
                    self.right_direct_reference=frame
                    self.goal_preserved=True
                    self.state='direct_clear_phase'
                    logging.info('fusion-goal: direct turn=%s 已核实右共享勇猛足够尝试直击，保留普召与融合',turn)
                    return opened
        self.effect=None
        self.chain_choice=None
        self.contact=False
        # Probe Grand Neos only after its fusion, with an opposing monster.
        # The menu title and the effect button must both match before use.
        if self.fusion_type=='earth' and self.routes and self.routes.veto:self.earth_checked=True
        if self.fusion_type=='earth' and not self.earth_checked and turn>1:
            allies=[pos for power,pos in field_stats(frame,reader) if power==2500]
            if allies:
                self.earth_checked=True
                x,y=allies[0]
                shared=(x,425) if y==508 else None
                if (any(field_stats(frame,reader,True)) or
                        (board_load(frame)[0] and not _clear_except(frame,shared))):
                    self.state='earth_menu'
                    self.action_time=time.monotonic()
                    return px(x,y-47),'检查大地新宇侠效果'
        if hand is None:hand=card_matches(frame,True)
        duplicate=None
        if closed and goal_ready and self.target==('fusion','instant') and self.hand_point is None:
            duplicate=closed.duplicate(frame,reader,turn,hand)
        def untried_copy(name,point):
            if name=='fusion' and point==duplicate:return False
            return all(abs(point[0]-old[0])>.016 for old in self.rejected_hand.get(name,()))
        # The fixed character skill triggers automatically at the start of Main.
        # Neos Fusion restricts further special summons. Normal summon first.
        order=[]
        large_wall=None
        if turn>1 and frame is not None and reader is not None and any(name in ('mole','book','instant','fusion','poly') for name,_ in hand):
            seen=list(field_stats(frame,reader,True))
            large_wall=verified_large_wall(seen,list(field_stats(frame,reader)))
        if not self.summoned:
            if large_wall and any(k=='mole' for k,_ in hand):
                order.append(('summon','mole'))
            order.append(('summon','alias'))
            if not large_wall and (turn>1 or not any(k in ('fusion','instant','poly') for k,_ in hand)):
                order.append(('summon','mole'))
            # Preserve Gardna as discard fuel for Raigeki Break. If it
            # must defend alone, avoid exposing its 600 ATK to a big board.
            names={k for k,_ in hand}-self.tried
            if 'gardna' in names and not names.intersection({'alias','mole','trap'}) and not getattr(self,'trap_set',False):
                defend=turn==1 or any(power>=600 for power,_ in field_stats(frame,reader,True))
                order.append(('set' if defend else 'summon','gardna'))
        # Miracle Contact can recycle a previous turn's materials. Check its
        # actual activation menu before committing to Neos Fusion's lock.
        names={name for name,_ in hand}
        if self.fusion_turn!=turn:
            if turn>1 or 'neos' in names:
                order.append(('fusion','instant'))
            # First turn: don't trade the only likely follow-up for an
            # uncertain GY Fusion when the deck-to-GY starter is already live.
            if turn>1 or 'fusion' not in names:
                order.append(('fusion','poly'))
            order.append(('fusion','fusion'))
        observed=[name for name,_ in hand]
        self.verified_discard_budget=sum(name in ('gardna','alias') for name in observed)
        available={name for name,point in hand if untried_copy(name,point)}-self.tried
        # Defer Book until the board after summoning is known.
        pending=any(k in available for _,k in order)
        trap_set=max(self.trap_count,int(getattr(self,'trap_set',False)))
        book_ready='book' in available and (not pending or large_wall is not None) and len(hand)>trap_set
        support=None
        if 'cyclone' in available or book_ready:
            support=support_choice(frame,reader,available if book_ready else available-{'book'},
                                   turn,spent=self.attacked)
            if support=='cyclone':order.insert(0,('support',support))
            elif support and large_wall:
                order.insert(0,('support',support))
            elif support:order.append(('support',support))
        order.extend(setup_backrow([k for k,_ in hand],self.tried,trap_set,opening=turn==1,
                                   save_book=turn>1 and book_ready and not support,
                                   slots_left=2-self.traps_this_turn-sum(t==turn for k,t in self.set_turn.items() if k!='trap')))
        checked=False
        for action,name in order:
            if name in self.tried:continue
            point=next((p for k,p in hand if k==name and untried_copy(k,p)),None)
            if point:
                # Existing direct-attack preservation has first refusal.
                # The separate route switch can then bind a verified spell.
                if action=='fusion' and goal_ready:
                    if self._direct_clear_scope(turn,name):
                        from jaden_goal_gate import clear_direct_probe
                        cmd=phase_button(frame,turn,False)
                        if cmd and cmd[1]=='打开阶段菜单':
                            status,self.direct_clear_sample,reason=clear_direct_probe(
                                frame,reader,turn,name,prev_direct)
                            if status=='verify':return None
                            if status=='direct':
                                self.direct_clear_offer=(prev_direct.key[1:],time.monotonic(),False)
                                self.goal_preserved=True
                                self.state='direct_clear_phase'
                                logging.info('fusion-goal: direct turn=%s spell=%s %s',turn,name,reason)
                                return cmd
                    try:
                        from jaden_goal_gate import probe
                        result,self.goal_sample,reason=probe(frame,reader,turn,name,hand,previous,
                            after_earth=name=='poly' and self._after_earth(turn))
                    except Exception:
                        logging.exception('fusion-goal: fallback turn=%s 预检不可用，保留原策略',turn)
                    else:
                        if result in ('preserve','pressure'):
                            cmd=phase_button(frame,turn,False)
                            if cmd and cmd[1]=='打开阶段菜单':
                                logging.info('fusion-goal: %s turn=%s spell=%s %s',result,turn,name,reason)
                                self.goal_preserved=True
                                self.state='pressure_phase' if result=='pressure' else 'phase'
                                if result=='pressure':self.action_time=time.monotonic()
                                return cmd
                            result,reason='fallback','未见阶段入口'
                        logging.info('fusion-goal: %s turn=%s spell=%s %s',result,turn,name,reason)
                        if result=='verify':return None
                    if self.routes and self.observed_turn==turn:
                        route=self.routes.inspect(frame,reader,turn,name,hand,available)
                        if route=='verify':return None
                        if route=='battle':
                            cmd=phase_button(frame,turn,False)
                            if cmd and cmd[1]=='打开阶段菜单':
                                self.goal_preserved=True
                                self.state='phase'
                                logging.info('fusion-route: mole turn=%s 取对象风险，先核鼹鼠开路',turn)
                                return cmd
                        elif route!=name and route in available:
                            point=next(p for k,p in hand if k==route and untried_copy(k,p))
                            name=route
                if turn>1 and not checked:
                    checked=True
                    if self.fusion_type!='knight' and name!='cyclone' and can_finish(frame,reader):
                        self.state='phase'
                        logging.info('已有足够攻击力，保留手牌进入战斗')
                        return phase_button(frame,turn,False)
                if action=='fusion':
                    from jaden_extra import ExtraBoard
                    self.prefer_earth=False
                    self.extra_board=ExtraBoard(turn=turn)
                    if turn>1 and frame is not None and reader is not None:
                        visible=list(field_stats(frame,reader,True))
                        allies=tuple(v for v,_ in field_stats(frame,reader))
                        own=max(allies,default=0)
                        self.prefer_earth=name!='poly' and (
                            (len(visible)==1 and visible[0][0]>=max(3200,own))
                            or verified_large_wall(visible,list(field_stats(frame,reader))) is not None)
                        back=int(board_load(frame)[1])
                        self.extra_board=ExtraBoard(turn,tuple(v for v,_ in visible),allies,back,
                                                    confirmed_attack=bool(visible) and not back)
                if action=='set' and name=='trap':
                    self.selected_trap=(observed.count('trap'),_backrow_backs(frame))
                self.cyclone_ready=action=='support' and name=='cyclone' and enemy_backrow_visible(frame)
                if action=='support' and name=='cyclone' and not self.cyclone_ready:continue
                self.target=action,name
                self.hand_point=point
                if action=='fusion':
                    self.brave_right_bridge=None
                    if (name=='fusion' and self.observed_turn==turn and turn>1 and frame is not None
                            and frame.size==(1626,971) and reader is not None):
                        from jaden_lane_evidence import empty_at
                        if empty_at(frame,912,424):
                            self.brave_right_bridge=('vacant',turn,point)
                self._remember_zones(frame,reader)
                self.gardna_finish=None
                self.neos_floor=self.pending_neos_slot=None
                if (self.target==('fusion','fusion') and turn>1 and self.observed_turn==turn
                        and frame is not None and frame.size==(1626,971) and reader is not None):
                    rear=_neos_rear(frame)
                    self.neos_floor=(turn,point,rear,_neos_floor(frame,813,566),
                                     _neos_dark_pair(frame,reader,rear))
                    if (goal_ready and self.routes and self.routes.approved and not self.routes.offer
                            and not self.extra_board.enemies and self.extra_board.allies==(600,)):
                        from jaden_route_vision import gardna_finish
                        self.gardna_finish=gardna_finish(frame,reader,turn)
                self.state='hand'
                self.action_time=time.monotonic()
                self.tried.add(name)
                return point,'选择手牌 · '+name
        self.state='phase'
        return phase_button(frame,turn,False)


class OrbSession:
    def __init__(self,root,config,runner,index,trace=None):
        self.root,self.config,self.runner,self.index=root,config,runner,index
        self.trace=trace
        self.duels_completed=self.cleanup_completed_duels=0
        self.stage='navigate'
        self.status=''
        self.stale=0
        self.pending_outcome=''
        self.last_read=None
        self.read_count=0
        self.scrolls=0
        self.character_misses=0
        self.start_at=time.monotonic()
        self.last_action=None
        self.repeats=0
        self.end_after=False
        self.pending_balance=None
        self.finished=False
        self.practice=False
        self.maintenance_paused=False
        self.connection_retry_count=0
        self.connection_wait_until=0.

    def show(self,label):
        if self.status!=label:
            self.status=label
            self.runner.on_task(self.index,label)
            logging.info('角色对战 · %s',label)

    def navigate(self,frame,r):
        action,point=navigation(frame,r)
        if action=='match':
            if self.end_after or self.runner.stop_requested or daily(self.root).get('remaining')==0:
                self.stage='home'
                return (.681,.95),'回到主界面'
            self.turns=Jaden(self.config['deck']['manual_profile'],production_routes=True)
            self.turns.observe_deck(frame)
            self.pending_balance=None
            self.stage='match'
            self.pending_outcome=''
            self.last_read=None
            self.read_count=0
            return point,'十代 · 开始匹配'
        if action=='character':
            self.character_misses+=1
            if self.character_misses<5:return None
            raise RuntimeError('请在角色卡组对战的「选择使用角色」中选择游城十代，再继续')
        if action=='scroll':
            self.scrolls+=1
            if self.scrolls>6:raise RuntimeError('竞技场未找到角色卡组对战，已停止查找')
            return point,'向下查找角色对战'
        if action=='arena':return point,'进入 PvP 竞技场'
        if action=='banner':
            self.scrolls=0
            return point,'打开角色卡组对战'
        return None

    def settle(self,frame,r):
        n=read_remaining(frame,r)
        if n is None:
            self.read_count=0
            self.show('等待敬意宝珠剩余额度')
            return None
        self.read_count=self.read_count+1 if n==self.last_read else 1
        self.last_read=n
        if self.read_count<2:return None
        if '下一步' not in line(frame,r,(751,881,880,941),.75):return None
        prev=daily(self.root).get('remaining')
        if prev is not None and n>prev:
            raise RuntimeError('宝珠额度与上次记录冲突，已停在结算页')
        if self.pending_balance is None:
            self.stale=self.stale+1 if prev==n else 0
            m=self.runner.metrics
            m.remaining=n
            m.read_rewards(frame,r,'score')
            if prev is not None:m.record('orbs',prev-n)
            save_daily(self.root,n)
            self.pending_balance=n
            self.runner.persist_session(force=True)
        self.end_after=n==0 or self.runner.stop_requested
        if n and self.stale>=3:
            raise RuntimeError('连续三场宝珠额度未减少，已停止匹配')
        self.stage='return'
        return (.5,.94),f'本日还可获得 {n} 颗敬意宝珠'

    def step(self,frame,r):
        if not self.practice and self.stage in ('navigate','return'):
            now=time.monotonic()
            if now<self.connection_wait_until:return None
            if visible_connection_retry(frame,r):
                if self.connection_retry_count>=3:
                    raise RuntimeError('连接错误连续触发，停止重试')
                self.connection_retry_count+=1
                self.connection_wait_until=now+8
                return px(813,560),'确认连接错误，稍后重试'
        if self.practice and self.stage!='match':
            self.finished=True
            return None
        if self.stage=='navigate':
            if '下一步' in line(frame,r,(751,881,880,941),.75) and read_remaining(frame,r) is not None:
                self.stage='reward'
                self.start_at=time.monotonic()
                return None
            return self.navigate(frame,r)
        if self.stage=='home':
            if '竞技场' in line(frame,r,(652,932,805,958),.68):
                self.finished=True
            return None
        if self.stage=='reward':return self.settle(frame,r)
        if self.stage=='return':
            if '竞技场' in line(frame,r,(652,932,805,958),.68):
                self.finished=self.end_after
                self.stage='navigate'
                return None
            if '角色卡组对战详情' in line(frame,r,(562,900,818,949)):
                self.stage='navigate'
                self.pending_balance=None
                return None
            if '卡组编辑器' in line(frame,r,(694,899,927,950)):
                if self.end_after:
                    self.stage='home'
                    return (.681,.95),'回到主界面'
                self.stage='navigate'
                return None
            boxes=region(frame,r,(476,354,1152,956))
            text=''.join(b[1] for b in boxes)
            if any(w in text for w in ('购买','兑换','消费','使用宝石')):return None
            for name in ('返回角色卡组对战','返回竞技场','下一步','关闭','好','确定'):
                target=text_target(boxes,[name],[.29,.45,.71,.99],frame.size,.72)
                if target:return target,'返回角色对战'
            return None
        if self.stage=='match':
            number=line(frame,r,(973,61,1050,103),.65)
            turn=re.search(r'回合(\d+)',number)
            route=getattr(self.turns,'routes',None)
            secondary=getattr(route,'secondary',None)
            # Missing OCR must not send a bound fusion page to generic OK.
            if not turn:
                from duel_layout_evidence import picker_rails
                if getattr(self.turns,'fusion_retry',None):self.turns.fusion_retry=None
                if secondary and secondary.busy:
                    modal=self.turns.modal(frame,r)
                    if modal is not False:return modal
                if secondary and (secondary.armed or secondary.grid_since is not None):
                    # Guard can latch an exact Extra picker without issuing an
                    # action. Keep its deadline even if the title also vanishes.
                    secondary.guard_grid(self.turns,frame,r)
                    if secondary.grid_since is not None:return None
                # With the round temporarily unreadable, layout is enough
                # to stop generic result/OK routing, not to start an action.
                # An unbound blue floor is not a picker.
                if picker_rails(frame):return None
            if turn:
                self.turns.observed_turn=int(turn[1])
                modal=self.turns.modal(frame,r)
                if modal is not False:return modal
                top=line(frame,r,(921,101,1067,127),.65)
                if '对手' in top:
                    if self.status!='对手回合':self.start_at=time.monotonic()
                    self.show('对手回合')
                    return None
                if '你' in top:
                    if self.status=='对手回合':self.start_at=time.monotonic()
                    self.show(f'十代 · 第 {turn[1]} 回合')
                    return self.turns.step(frame,r,top,int(turn[1]))
                return None
        if self.stage=='match' and line(frame,r,(760,887,868,946),.6)=='好':
            result=verified_duel_outcome(frame,r,line(frame,r,(638,452,986,593),.55))
            if result:return self.finish_match(result,px(813,913))
        boxes=region(frame,r,(475,196,1154,958))
        text=''.join(b[1] for b in boxes)
        if any(w in text for w in ('购买','充值','兑换','进入商店')):return None
        if self.stage=='match' and ('保存重放' in text or any(k in text for k in ('你赢了','你输了','平局结束'))):
            ok=text_target(boxes,['好'],[.38,.78,.62,.98],frame.size,.67)
            if ok:
                outcome=verified_duel_outcome(frame,r,text)
                if outcome:return self.finish_match(outcome,ok)
                return None  # fade/animation: the replay button alone does not settle a match
        if self.stage=='results':
            if '决斗评价' in text or '敬意宝珠' in text or ('分数' in text and '奖励' in text):
                self.stage='reward'
                self.start_at=time.monotonic()
                return None
            if '角色等级' in text or '角色升级奖励' in text:
                self.runner.metrics.read_rewards(frame,r,'level_reward')
                nxt=text_target(boxes,['下一步'],[.38,.82,.62,.99],frame.size,.72)
                if nxt:return nxt,'角色经验结算'
        return None

    def finish_match(self,text,ok):
        self.pending_outcome=text
        self.connection_retry_count=0
        if self.practice:
            self.finished=True
            self.show('练习结束 · '+text[:24])
            return None
        self.stage='results'
        self.runner.metrics.result('orb',text)
        self.duels_completed+=1
        self.runner.total_duels+=1
        self.runner._observed_duels=self.duels_completed
        self.runner.check_limits()
        self.runner.persist_session(force=True)
        return ok,'确认决斗结果'

    def practice_once(self):
        """Attach only to an already started NPC game. Never opens a lobby."""
        self.practice=True
        self.stage='match'
        self.turns=Jaden(self.config['deck']['manual_profile'])
        self.run()
        return self.pending_outcome

    def idle_limit(self):
        if self.stage=='reward':return 35
        # A player can spend their full clock without opening any response
        # window for us. Keep a finite deadline if the connection stalls.
        if self.stage=='match' and self.status=='对手回合':return 360
        return 150

    def register_action(self,frame,point,label):
        signature=(label,tuple(round(float(v),3) for v in point),
                   self.turns.turn if hasattr(self,'turns') else None)
        passive=label.startswith('跳过')
        if passive:
            # Different cards can share a click position on the same turn.
            # Include the visible panel, not just the command coordinates.
            box=(605,300,1020,810) if '卡' in label else (966,655,1102,730)
            panel=frame.crop(box).convert('RGB').resize((8,8))
            signature+=(bytes(v//48 for v in panel.tobytes()),)
        self.repeats=self.repeats+1 if signature==self.last_action else 1
        self.last_action=signature
        if self.repeats>4:
            if passive:return False
            raise RuntimeError('角色对战操作未响应，请检查当前页面')
        return True

    def pause_for_maintenance(self, frame, reader):
        from duel_assist import ScreenState, classify_text
        # A single-line OCR pass avoids a full-frame scan on each duel tick.
        # Check the exact title band verified from a maintenance capture.
        text = line(frame,reader,(670,334,972,370),.75)
        if '维护' in text and '正在维护' not in text:
            text = reader.text(frame.crop((480,285,1160,660)))
        if classify_text(text) != ScreenState.MAINTENANCE:
            if self.maintenance_paused:
                self.maintenance_paused = False
                self.start_at = time.monotonic()
                self.runner.pause_detail = ''
            return False
        self.runner.controls.paused = True
        self.runner.pause_detail = 'game_maintenance'
        self.show('游戏正在维护，进度已保留；维护结束后点击继续')
        if not self.maintenance_paused:
            self.runner.persist_session(force=True)
        self.maintenance_paused = True
        return True

    def run(self):
        from duel_assist import find_game_window, GameWindow, InputController, ScreenGrabber, OCRReader
        runner=self.runner
        w=self.config['window']
        hwnd=find_game_window(w['title_contains'])
        if not hwnd:raise RuntimeError('请先打开游戏')
        game=GameWindow(hwnd,w.get('client_layout'))
        grab=ScreenGrabber(game)
        controls=InputController(game,False,False)
        reader=runner.ocr or OCRReader()
        runner.ocr=reader
        while not runner.controls.quit_requested:
            if runner.controls.paused:
                time.sleep(.2)
                self.start_at=time.monotonic()
                continue
            runner.check_limits()
            if runner.stop_requested and self.stage=='navigate' and not self.end_after:return False
            if not game.is_valid(w['title_contains']):raise RuntimeError('游戏窗口已关闭')
            frame=grab.grab()
            reader.begin_frame()
            if frame.size!=(1626,971):raise RuntimeError('请先将游戏窗口设为 16:9')
            if self.pause_for_maintenance(frame,reader):
                continue
            if self.practice and not getattr(self,'verified_npc',False):
                npc=line(frame,reader,(977,144,1077,189),.55)
                if '自动' not in npc and time.monotonic()-self.start_at<30:
                    time.sleep(.25)
                    continue
                if '自动' not in npc:
                    raise RuntimeError('未识别到 NPC 自动控制按钮，停止练习')
                self.verified_npc=True
            cmd=self.step(frame,reader)
            if self.trace:self.trace(self,frame,cmd)
            if self.finished:return daily(self.root).get('remaining')==0
            if runner.controls.quit_requested or runner.controls.paused:continue
            if cmd:
                point,label=cmd
                if not self.register_action(frame,point,label):
                    if time.monotonic()-self.start_at>self.idle_limit():
                        raise RuntimeError('角色对战展示长时间未变化，请检查游戏')
                    time.sleep(.2)
                    continue
                if label=='向下查找角色对战':controls.scroll(point,-4,label)
                else:controls.click(point,label)
                logging.info('出牌 %s %s',label,point)
                self.show(label)
                self.start_at=time.monotonic()
                delay=.32 if label.startswith(('选择融合','选择攻击表示','检索补牌')) else .58
                if label.startswith(('选择手牌','选择己方','打开阶段','检查大地')):delay=.20
                if label in ('不追加连锁','确认选择','确认攻击表示'):delay=.40
                if label=='抽牌' or label.startswith('跳过'):delay=.12
                time.sleep(delay if self.stage=='match' else 1.4)
            elif time.monotonic()-self.start_at > self.idle_limit():
                raise RuntimeError('未能核实今日剩余额度，请检查结算页' if self.stage=='reward' else '角色对战页面长时间未变化，请检查游戏')
            else:
                if self.stage=='match' and self.last_action and self.last_action[0]=='不追加连锁':
                    from duel_layout_evidence import picker_rails
                    if (not picker_rails(frame)
                            and '连锁' not in line(frame,reader,(482,526,912,575),.75)
                            and line(frame,reader,(745,881,883,927),.78)!='发动效果'):
                        self.last_action=None
                time.sleep(.10 if self.stage=='match' else .32)
            runner.persist_session()
        return False
