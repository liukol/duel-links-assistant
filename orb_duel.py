"""Character Deck Duel. Only visual input, never uses PvE helpers."""
import json
import logging
import re
import time
import unicodedata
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


def card_matches(frame,hand=False):
    import cv2
    from jaden_features import FEATURES
    x0,y0,x1,y1=(589,852,959,958) if hand else (505,590,1120,813)
    view=cv2.GaussianBlur(np.asarray(frame.crop((x0,y0,x1,y1))),(7,7),2)
    size=79 if hand else 54
    found=[]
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
        if not any(abs(x-u)<(40 if hand else 51) and abs(y-v)<50 for _,u,v in picks):
            picks.append((name,x,y))
    return [(k,px(x,y)) for k,x,y in sorted(picks,key=lambda v:v[1])]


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


def placement(frame,reader):
    # Manual zone selection can appear for spells as well as monsters.
    pixels=np.asarray(frame.crop((652,447,976,742)),dtype=np.int16)
    r,g,b=pixels.transpose(2,0,1)
    gold=(r>203)&(g>188)&(b<r-31)
    if gold.mean()<.028:return False
    msg=line(frame,reader,(625,300,1000,339),.55)
    if '选择' not in msg or '状态' not in msg:return False
    for y in (566,680,466):
        for x in (813,709,917):
            if y==466 and x==813:continue
            row=gold[max(0,y-447-40):y-447+40]
            left=row[:,x-652-45:x-652-26]
            right=row[:,x-652+26:x-652+45]
            if min(left.mean(axis=0).max(),right.mean(axis=0).max())>.68:
                return px(x,y),'选择高亮空位'
    return None


def field_stats(frame,reader,enemy=False):
    # Enemy ATK appears above a card, including in the two shared zones.
    lanes=[(714,329),(813,329),(912,329),(714,425),(912,425)] if enemy else [
        (x,y) for y in (508,607) for x in (714,813,912)]
    for x,y in lanes:
        text=line(frame,reader,(x-48,y-12,x+48,y+12),.60)
        if enemy and re.fullmatch(r'[AR]TK[0-9SO-]+',text):
            text=text.replace('O','0').replace('TK-','TK')
        value=re.fullmatch(r'[AR]TK(\d{1,5})',text)
        if value:
            yield int(value[1]),(x,y)
        elif re.fullmatch(r'[AR]TK[0-9]*S[0-9]{2}',text) and len(text)<=8:
            # The outlined 5 in 3500 is often read as S on a glowing field.
            yield int(text[3:].replace('S','5')),(x,y)


def opponent_lp(frame,reader):
    # The upper left LP counter is printed on a sloping banner.
    panel=frame.crop((474,112,621,206)).rotate(-16,expand=True).crop((28,38,153,90))
    value=line(panel,reader,(0,0,125,52),.93)
    if re.fullmatch(r'[1-9][0-9]{1,4}',value):
        return int(value)


def board_load(frame):
    """Return occupied main monster zones and whether a back row may interfere."""
    import cv2
    def occupied(x,y):
        tile=np.asarray(frame.crop((x-27,y-28,x+27,y+28)))
        return cv2.Canny(tile,60,130).mean()>27
    lanes=(714,813,912)
    return sum(occupied(x,379) for x in lanes),any(occupied(x,278) for x in lanes)


def enough_damage(powers,life,blockers,backrow):
    if not life or not powers:return False
    # Budget the strongest attacks for blockers, plus one for a possible trap.
    free=sorted(powers,reverse=True)[blockers+int(backrow):]
    return sum(free)>=life


def can_finish(frame,reader):
    if frame is None:return False
    life=opponent_lp(frame,reader)
    if not life:return False
    blockers,backrow=board_load(frame)
    if blockers+int(backrow)>=3:return False
    own=list(field_stats(frame,reader))
    if not enough_damage([v for v,_ in own],life,blockers,backrow):return False
    # Shared extra zones may be occupied by the opponent. Only count
    # friendly ATK labels below a card and exclude visible enemy extra units.
    for x in (714,912):
        if re.search(r'(?:[AR]TK|DEF)\d',line(frame,reader,(x-48,413,x+48,437),.55)):
            return False
    return True


def attack_arrow(frame,x,y):
    """Count a narrow red trail leaving a face-up card, outside its art."""
    a=np.asarray(frame.crop((x-44,y+96,x+44,y+111)),dtype=np.int16)
    red,g,b=a.transpose(2,0,1)
    widths=((red>100)&(red>g+42)&(red>b+42)).sum(axis=1)
    return np.count_nonzero((widths>=6)&(widths<=26))>=9


def target_slot(frame,reader,power,*,strongest=False,intercept=False):
    """Match a face-up attacker to its portrait in the legal target list."""
    import cv2
    if not power:return None
    enemies=sorted(field_stats(frame,reader,True),reverse=strongest)
    if intercept and len(enemies)>1:
        enemies.sort(key=lambda item:attack_arrow(frame,*item[1]),reverse=True)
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
            if reverse.std()>20:
                rotated=max(float(cv2.matchTemplate(box,cv2.resize(reverse,(n,round(n*.84))),cv2.TM_CCOEFF_NORMED).max()) for n in (36,37,38))
                if rotated>.70:score=max(score,rotated+.08)
            for probe in probes:
                score=max(score,float(cv2.matchTemplate(box,probe,cv2.TM_CCOEFF_NORMED).max()))
            slots.append((score,mid))
        score,mid=max(slots)
        if score>.78 and score-sorted(slots)[-2][0]>.07:return px(mid,639)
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


def support_choice(frame,reader,hand,turn):
    if turn==1:return None
    if 'cyclone' in hand and board_load(frame)[1]:return 'cyclone'
    if 'book' in hand:
        enemies=list(field_stats(frame,reader,True))
        if enemies and min(enemies)[0]>=max((v for v,_ in field_stats(frame,reader)),default=0):
            return 'book'
    return None


def defensive_attackers(frame,reader):
    # A horizontal monster has bare attack digits above a DEF label.
    for x,y in ((714,508),(912,508),(714,607),(813,607),(912,607)):
        value=line(frame,reader,(x-48,y-12,x+48,y+12),.71).replace('S','5')
        if not re.fullmatch(r'[1-9]\d{3,4}',value) or int(value)<1800:continue
        defense=line(frame,reader,(x-48,y+8,x+48,y+32),.63)
        if re.fullmatch(r'DEF[0-9S]+',defense):yield int(value),(x,y)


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


class Jaden:
    """Prioritise mandatory choices over hand actions, including after a restart."""
    def __init__(self,profile):
        self.p=profile
        self.effect=None
        self.chain_choice=None
        self.discard=False
        self.turn=None
        self.state='idle'
        self.target=None
        self.tried=set()
        self.attacked=set()
        self.materials=[]
        self.fusion_type=None
        self.fusion_turn=None
        self.contact=False
        self.waiting=False

    def begin(self,turn):
        self.turn=turn
        self.contact=False
        self.draw_clicks={}
        self.last_animation=None
        self.state='scan'
        self.tried.clear()
        self.attacked.clear()
        self.menu_attempts={}
        self.pending_attacker=None
        self.auto_target=False
        self.summoned=False
        self.attack_power=0
        self.bounce=False
        self.empty_checks=0
        self.phase_time=None
        self.earth_checked=False
        self.position_checked=False
        self.position_tried=set()
        self.target=None
        self.action_time=0
        self.waiting=False

    def modal(self,frame,reader):
        if not phase_visible(frame):
            if blue_ratio(frame,(839,530,1000,568))>.70 and line(frame,reader,(842,524,998,575),.65)=='确认':
                prompt=line(frame,reader,(645,463,980,502),.60)
                if '效果' in prompt and ('使用' in prompt or '发动' in prompt) and re.search('新[宇字]结合|勇猛新[宇字]侠|大地鼹鼠',prompt):
                    return px(922,548),'确认新宇侠效果'
                if '继续攻击' in prompt and '倒回' in prompt:
                    enemies=list(field_stats(frame,reader,True))
                    if enemies and min(enemies)[0]>=getattr(self,'attack_power',0) and not getattr(self,'bounce',False):
                        self.state='battle'
                        return px(706,548),'倒回取消攻击'
                    self.state='attack_target'
                    return px(922,548),'倒回继续攻击'
            # Two-button optional effects use a different panel to the chain list.
            if blue_ratio(frame,(839,558,1000,592))>.51 and line(frame,reader,(856,555,987,600),.67)=='确认':
                prompt=line(frame,reader,(625,436,1004,471),.57)
                if '发动' in prompt and ('大地' in prompt and '新空间' in prompt):
                    return px(919,576),'大地鼹鼠退回手牌'
                if '发动' in prompt and re.search('勇猛新[宇字]侠|新[宇字]结合',prompt):
                    return px(919,576),'发动新宇侠效果'
            if blue_ratio(frame,(594,395,1035,570))>.39 and line(frame,reader,(728,340,900,381),.65)=='战斗状态':
                if line(frame,reader,(730,604,896,652),.6)!='确认':return None
                if blue_ratio(frame,(718,609,907,650))>.6:
                    self.state='scan'
                    return px(813,631),'确认攻击表示'
                return px(705,484),'选择攻击表示'
            zone=placement(frame,reader)
            if zone is not False:return zone
        if blue_ratio(frame,(500,540,1140,566))<.58:return False
        title=line(frame,reader,(482,538,881,570),.59)
        ok=line(frame,reader,(745,882,883,927),.58)
        if ok not in ('确定','确认','决定','发动效果') and '选择' in title:
            ok=line(frame,reader,(758,884,868,925),.55)
        if '连锁' in title or ok=='发动效果':
            if self.chain_choice and ok=='发动效果':
                key,label=self.chain_choice
                if blue_ratio(frame,(681,876,944,926))>.61:
                    title_card=line(frame,reader,(584,232,980,268),.6)
                    if label in title_card:
                        self.chain_choice=None
                        if key=='trap':
                            self.trap_set=False
                            self.effect='trap'
                            self.discard=True
                        return px(811,901),'发动'+label
                if time.monotonic()-self.action_time<2.5:return None
                self.chain_choice=None
                return px(515,927),'放弃未确认的连锁'
            # The chain question wraps to two lines. Reading both as a
            # single line can merge the attacking player with the footer.
            if ok=='发动效果' and ('宣告' not in title and '召唤' not in title):
                title=line(frame,reader,(483,531,690,553),.65) or title
            if self.effect and ok=='发动效果' and blue_ratio(frame,(482,903,542,945))>.54:
                return px(515,927),'不追加连锁'
            attack='攻击' in title or '宣告了战斗' in title
            end='结束' in title and '回合' in title
            if '对手' in title and (attack or end) and ok=='发动效果':
                cards=card_matches(frame)
                for key,label in [('gardna','死灵守卫者'),('trap','雷破')]:
                    if end and key=='gardna':continue
                    for name,pos in cards:
                        if name!=key:continue
                        if end and (not board_load(frame)[0] or not any(k!='fusion' for k,_ in card_matches(frame,True))):continue
                        if key=='trap' and card_side(frame,round(pos[0]*1626),round(pos[1]*971))!='own':continue
                        self.chain_choice=key,label
                        self.action_time=time.monotonic()
                        return pos,'选择'+label
            if blue_ratio(frame,(482,903,542,945))>.54:
                if self.state not in ('attack_menu','attack_target'):self.state='scan'
                return px(515,927),'不追加连锁'
            return None
        if self.effect and ok in ('确定','确认','决定'):
            if self.discard:title+=line(frame,reader,(708,515,923,542),.55)
            discarding=self.discard and any(k in title for k in ('丢弃','弃掉','舍弃','手牌','手卡','扔掉','送去墓地'))
            if blue_ratio(frame,(681,876,944,926))>.61:
                if discarding:self.discard=False
                else:self.effect=None
                self.state='scan'
                return px(811,901),'确认弃牌' if discarding else '确认干扰目标'
            if discarding:
                cards=card_matches(frame)
                for key in ('gardna','neos','instant','poly','trap','book','cyclone','alias','mole','fusion'):
                    for name,pos in cards:
                        if name==key and card_side(frame,round(pos[0]*1626),round(pos[1]*971))=='own':
                            return pos,'雷破弃牌 · '+key
                if card_side(frame,545,639)=='own':return px(545,639),'雷破弃牌'
                return None
            slots=legal_enemy_slots(frame)
            if slots:
                pos=target_slot(frame,reader,100000,strongest=True,intercept=self.effect=='trap') if self.effect!='cyclone' else None
                if pos and any(abs(px(x,y)[0]-pos[0])<.02 and y==639 for x,y in slots):
                    return pos,'干扰对手怪兽'
                return px(*slots[0]),'选择对手卡片'
            if blue_ratio(frame,(482,903,542,945))>.54:
                self.effect=None
                return px(515,927),'取消未核实目标'
            return None
        if not any(k in title for k in ('选择','素材','墓地','召唤','攻击对象','送去','返回卡组','放回卡组','回到卡组','返回牌组','展示','出示','加入手牌')):
            return False
        if ok in ('确定','确认','决定') and blue_ratio(frame,(681,876,944,926))>.61:
            self.state='scan'
            self.waiting=False
            return px(811,901),'确认选择'
        # The title slides in before the grid. Until the footer appears the
        # artwork below it can still belong to a card on the field.
        if ok not in ('确定','确认','决定'):return None
        if self.waiting and time.monotonic()-self.action_time<1.5:return None
        if '任意效果' in title and card_side(frame,545,639)=='own':
            return px(545,639),'选择可发动效果'
        if '攻击对象' in title:
            target=target_slot(frame,reader,100000 if getattr(self,'bounce',False) else getattr(self,'attack_power',0))
            if target:return target,'选择低攻击力目标'
            if ok in ('确定','确认') and np.asarray(frame.crop((516,600,577,687))).std()>40:
                return px(545,639),'选择攻击对象'
            return None
        options=card_matches(frame)
        if '融合怪兽' in title or '额外卡组' in title:
            order=['brave','earth','rainbow','storm','magma','chaos','god']
            self.materials=[]
            label='选择融合怪兽'
        elif self.contact and any(k in title for k in ('素材','移回其拥有者','返回卡组','放回卡组','回到卡组','返回牌组')):
            order=['neos','mole','alias','gardna'] if self.fusion_type=='earth' else ['neos','gardna','alias','mole']
            order=[k for k in order if k not in self.materials]+self.materials
            label='选择融合素材'
        elif '墓地' in title and any(k in title for k in ('放置','场上','特殊召唤')):
            order=['brave','neos','gardna','alias','mole']
            label='从墓地返回场上'
        elif any(k in title for k in ('墓地','素材','送去')):
            order=['neos','gardna','alias','mole']
            if self.fusion_type=='earth':order=['neos','mole','gardna','alias']
            order=[k for k in order if k not in self.materials]+self.materials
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
        for key in order:
            for name,pos in options:
                if name!=key:continue
                if pos[1]>.72 and card_side(frame,round(pos[0]*1626),round(pos[1]*971))!='own':continue
                if label=='选择融合怪兽':self.fusion_type=name
                if label=='选择融合素材':self.materials.append(name)
                self.action_time=time.monotonic()
                self.waiting=True
                return pos,label+' · '+name
        # First occupied cell of a required choice, restricted to the duel overlay.
        if ok in ('确定','确认') and np.asarray(frame.crop((516,600,577,687))).std()>40:
            return px(545,639),label
        return None

    def step(self,frame,reader,top,turn):
        if self.turn!=turn:self.begin(turn)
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
        self.last_animation=None
        def button(choices,rect=(475,553,1150,932)):
            boxes=region(frame,reader,rect)
            return text_target(boxes,choices,[.29,.2,.712,.99],frame.size,.65)
        # During the slide into battle the previous phase buttons can
        # remain visible after the heading changes. Let that menu close.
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
            if line(frame,reader,(754,743,872,772),.63)=='攻击状态' and line(frame,reader,(754,725,872,752),.6)=='改为':
                self.state='scan'
                return px(813,700),'转为攻击表示'
            target=button(['攻击状态','攻击表示','变更为攻击表示','变为攻击表示','攻击形式'],(562,655,1063,807))
            self.state='scan'
            if target:return target,'转为攻击表示'
            return (.69,.5),'取消表示变更'
        if self.state=='hand':
            action,name=self.target
            label=line(frame,reader,(683,732,813,778),.56)
            center=line(frame,reader,(759,730,870,780),.56) if action=='set' else ''
            right=line(frame,reader,(844,733,928,778),.56) if action=='set' else ''
            title=line(frame,reader,(584,232,980,268),.5) if action in ('fusion','support') else ''
            self.state='scan'
            if action=='summon' and '召唤' in label and '上级' not in label:
                self.summoned=True
                return px(754,715),'通常召唤 · '+name
            if action=='fusion' and name=='instant' and '发动' in label and '奇迹接触' in title:
                self.fusion_type=None
                self.materials=[]
                self.contact=True
                return px(754,715),'发动奇迹接触'
            if action=='fusion' and name=='fusion' and '发动' in label and ('新宇结合' in title or '新宇融合' in title):
                self.fusion_type=None
                self.contact=False
                self.fusion_turn=turn
                return px(754,715),'发动新宇结合'
            if action=='support' and '发动' in label and (('之书' in title) if name=='book' else any(k in title for k in ('旋风','气旋'))):
                self.effect=name
                self.discard=False
                return px(754,715),'发动'+('月之书' if name=='book' else '旋风')
            if action=='set':
                if '放置' in right or '放置' in center:
                    if name=='gardna':self.summoned=True
                    if name=='trap':self.trap_set=True
                    return px(874 if '放置' in right else 811,715),'盖放 · '+name
            if not (label or center or right) and time.monotonic()-self.action_time<1.65:
                self.state='hand'
                return None
            return (.69,.5),'收起卡片'
        if self.state=='phase' and not battle:
            cmd=phase_button(frame,turn,False)
            if cmd and cmd[1] in ('进入战斗阶段','结束回合'):
                self.phase_time=time.monotonic()
                if cmd[1]=='结束回合':self.state='end'
            return cmd
        if battle:
            if self.state=='attack_menu':
                if self.bounce:
                    title=line(frame,reader,(584,232,980,268),.55)
                    if not re.search('新空间[人侠]大地.?鼠',title):
                        if time.monotonic()-self.action_time<.85:return None
                        self.state='battle'
                        self.menu_attempts[self.pending_attacker]=2
                        self.bounce=False
                        return (.69,.5),'取消未核实的大地鼹鼠攻击'
                attack=line(frame,reader,(778,736,845,769),.56)
                if attack!='攻击':
                    attack=line(frame,reader,(755,732,871,778),.58)
                point=px(813,716) if attack in ('攻击','直接攻击') else button(['攻击','直接攻击'],(694,718,937,793))
                if point:
                    if self.pending_attacker:
                        self.attacked.add(self.pending_attacker)
                    self.state='attack_target'
                    return point,'发动攻击'
                if not attack and time.monotonic()-self.action_time<.85:
                    return None
                self.state='battle'
                return (.69,.5),'收起怪兽菜单'
            if self.state=='attack_target':
                self.state='battle'
                # “直接攻击” across the board is an animation and needs no click.
                if phase_visible(frame) or blue_ratio(frame,(500,540,1140,566))>.50:return None
                # Duel Links auto-targets a lone monster. The legal selection
                # grid, if any, is handled by modal() on the next frame.
                if self.pending_attacker and self.auto_target:return None
                point=button(['确认','确定'],(582,482,1041,685))
                if point:return point,'确认攻击'
                enemies=list(field_stats(frame,reader,True))
                if enemies and (min(enemies)[0]<self.attack_power or self.bounce):
                    x,y=min(enemies)[1]
                    return px(x,y+43),'攻击较弱怪兽'
                return None
            if not phase_visible(frame):
                cmd=phase_button(frame,turn,True)
                if cmd and cmd[1]=='结束回合':
                    self.phase_time=time.monotonic()
                    self.state='end'
                return cmd
            own=sorted(field_stats(frame,reader),reverse=True)
            if not own and self.empty_checks<2:
                self.empty_checks+=1
                return None
            enemies=list(field_stats(frame,reader,True)) if own else []
            # Preserve the stronger attacker for a second blocker. With
            # no visible defenders, lead with maximum direct damage.
            if enemies:own.sort()
            own.sort(key=lambda unit:self.menu_attempts.get(unit[1],0))
            for power,(x,y) in own:
                if self.menu_attempts.get((x,y),0)>=2:continue
                if (x,y) in self.attacked or not power:continue
                # Only probe the 900 ATK card when a lone strong target
                # would stop our other attackers. Verify its title in-menu.
                bounce=(power==900 and len(enemies)==1 and enemies[0][0]>=1900)
                if enemies and min(enemies)[0]>=power and not bounce:continue
                self.bounce=bounce
                self.pending_attacker=(x,y)
                self.auto_target=len(enemies)<=1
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
        if turn>1 and not self.position_checked and frame is not None and reader is not None:
            defenders=list(defensive_attackers(frame,reader))
            if defenders:
                threat=max((v for v,_ in field_stats(frame,reader,True)),default=0)
                for power,(x,y) in sorted(defenders,reverse=True):
                    if power>threat and (x,y) not in self.position_tried:
                        self.position_tried.add((x,y))
                        self.state='position'
                        return px(x,y-47),'检查守备怪兽'
            self.position_checked=True
        self.effect=None
        self.chain_choice=None
        self.contact=False
        # Probe Grand Neos only after its fusion, with an opposing monster.
        # The menu title and the effect button must both match before use.
        if self.fusion_type=='earth' and not self.earth_checked and turn>1:
            allies=[pos for power,pos in field_stats(frame,reader) if power==2500]
            if allies:
                self.earth_checked=True
                if board_load(frame)[0] or any(field_stats(frame,reader,True)):
                    x,y=allies[0]
                    self.state='earth_menu'
                    self.action_time=time.monotonic()
                    return px(x,y-47),'检查大地新宇侠效果'
        hand=card_matches(frame,True)
        # The fixed character skill triggers automatically at the start of Main.
        # Neos Fusion restricts further special summons. Normal summon first.
        order=[]
        if not self.summoned:
            order.extend([('summon','alias'),('summon','mole')])
            # Preserve Gardna as discard fuel for Raigeki Break. If it
            # must defend alone, avoid exposing its 600 ATK to a big board.
            names={k for k,_ in hand}-self.tried
            if 'gardna' in names and not names.intersection({'alias','mole','trap'}) and not getattr(self,'trap_set',False):
                defend=turn==1 or any(power>=600 for power,_ in field_stats(frame,reader,True))
                order.append(('set' if defend else 'summon','gardna'))
        # Miracle Contact can recycle a previous turn's materials. Check its
        # actual activation menu before committing to Neos Fusion's lock.
        if self.fusion_turn is not None and self.fusion_turn<turn:
            order.append(('fusion','instant'))
        order.append(('fusion','fusion'))
        available={name for name,_ in hand}-self.tried
        # Defer Book until the board after summoning is known.
        pending=any(k in available for _,k in order)
        if 'cyclone' in available or ('book' in available and not pending):
            support=support_choice(frame,reader,available-{'book'} if pending else available,turn)
            if support=='cyclone':order.insert(0,('support',support))
            elif support:order.append(('support',support))
        if 'trap' in available and len(hand)>=2 and not getattr(self,'trap_set',False):
            order.append(('set','trap'))
        checked=False
        for action,name in order:
            if name in self.tried:continue
            point=next((p for k,p in hand if k==name),None)
            if point:
                if turn>1 and not checked:
                    checked=True
                    if name!='cyclone' and can_finish(frame,reader):
                        self.state='phase'
                        logging.info('已有足够攻击力，保留手牌进入战斗')
                        return phase_button(frame,turn,False)
                self.target=action,name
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
            self.turns=Jaden(self.config['deck']['manual_profile'])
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
            if not turn and blue_ratio(frame,(500,540,1140,566))>.58:
                modal=self.turns.modal(frame,r)
                if modal is not False:return modal
            if turn:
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
            result=line(frame,r,(638,452,986,593),.55)
            if '你赢了' in result or '你输了' in result:
                return self.finish_match(result,px(813,913))
        boxes=region(frame,r,(475,196,1154,958))
        text=''.join(b[1] for b in boxes)
        if any(w in text for w in ('购买','充值','兑换','进入商店')):return None
        if self.stage=='match' and ('保存重放' in text or any(k in text for k in ('你赢了','你输了','平局结束'))):
            ok=text_target(boxes,['好'],[.38,.78,.62,.98],frame.size,.67)
            if ok:return self.finish_match(text,ok)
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
                # A new chain window may request the same response several
                # times. Count only consecutive attempts on the same screen.
                signature=(label,tuple(round(float(x),3) for x in point),
                           self.turns.turn if hasattr(self,'turns') else None)
                self.repeats=self.repeats+1 if signature==self.last_action else 1
                if self.repeats>4:raise RuntimeError('角色对战操作未响应，请检查当前页面')
                self.last_action=signature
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
                if self.stage=='match' and self.last_action and self.last_action[0]=='不追加连锁' and blue_ratio(frame,(500,540,1140,566))<.45:
                    self.last_action=None
                time.sleep(.10 if self.stage=='match' else .32)
            runner.persist_session()
        return False
