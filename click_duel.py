"""One observed click at a time for the calibrated Steam duel layout."""
import re
import cv2
import numpy as np
from game_vision import crop, text_target
from duel_policy import Command


def _field_cards(scene, own):
    """Calibrated main zones. Empty slots also have outlines on some mats."""
    gray = cv2.cvtColor(scene, cv2.COLOR_RGB2GRAY).astype(np.int16)
    y, stat_top, pitch = (49, 79, 103) if own else (65, 9, 97)
    for x in (163 - pitch, 163, 163 + pitch):
        body = gray[y-20:y+20, x-51:x+51]
        edges = np.abs(np.diff(body, axis=1)) >= 29
        rails = cv2.morphologyEx(edges.astype('uint8'), cv2.MORPH_OPEN, np.ones((7, 1), np.uint8)).mean(axis=0)
        upright = min(rails[16:26].max(), rails[77:87].max()) >= .30
        sideways = min(rails[1:11].max(), rails[91:101].max()) >= .30
        if not (upright or sideways):
            continue
        # The ATK/DEF digits have a dark outline even on modified values.
        # Dense card descriptions and modal panels are not stat labels.
        label = gray[stat_top:stat_top+35, x-43:x+43]
        shadow = cv2.dilate((label < 38).astype('uint8'), np.ones((5, 5), np.uint8))
        stats = .12 < (label < 38).mean() < .46 and (shadow & (label > 112)).mean() > .11
        # Opponent sets have no stats. Check both long edges of the back,
        # the horizontal aspect ratio and the dark, textured centre together.
        back = sideways and (body[:, 29:73] < 30).mean() > .62 and all(
            (np.abs(np.diff(gray[a:a+10, x-36:x+36], axis=0)) > 36).mean(axis=1).max() > .52
            for a in (y-34, y+24))
        texture = edges[:, 29:72].mean()
        if (stats and texture > .08) or (back and texture > .04):
            yield x, y


def _hand_cards(scene):
    """Count exposed cards by their long edges, never by the width of the floor."""
    gray = cv2.cvtColor(scene, cv2.COLOR_RGB2GRAY)[:121]
    lines = cv2.createLineSegmentDetector(cv2.LSD_REFINE_NONE).detect(gray)[0]
    if lines is None:
        return
    # Intersect the tilted edges with the click row. Cluster several borders
    # of one card, then check the illustration and the visible text strip.
    rails = sorted(round(x+(60-y)*(xx-x)/(yy-y)) for x, y, xx, yy in lines.reshape(-1, 4)
                   if abs(yy-y) >= 59 and abs(xx-x) < .15*abs(yy-y))
    groups = []
    for x in rails:
        if not groups or x - groups[-1][-1] > 14:
            groups.append([])
        groups[-1].append(x)
    sides = [round(np.median(group)) for group in groups]
    for left, right in zip(sides, sides[1:]):
        if not 36 <= right-left <= 105:
            continue
        face = gray[30:99, left+5:right-5].astype(np.int16)
        text = gray[98:, left+5:right-5].astype(np.int16)
        if ((text > 147).mean() > .08 and (np.abs(np.diff(text, axis=0)) > 40).mean() > .075
                and (np.abs(np.diff(face, axis=1)) > 26).mean() > .08):
            yield (left+right)//2, 60


def _selection_cards(scene):
    """Each target has its own thin red or blue frame, even for touching cards."""
    r, g, b = scene.astype(np.int16).transpose(2, 0, 1)
    for side in (r-b, b-r):
        rail = (side > 86) & (np.maximum(r, b) > g+58)
        for x in range(63, 660, 107):
            rows = rail[:, x-28:x+28].mean(axis=1) > .55
            cols = rail[29:76, x-56:x+56].mean(axis=0) > .70
            upright = rows[:5].any() and rows[104:110].any() and cols[15:22].any() and cols[90:97].any()
            sideways = rows[15:20].any() and rows[89:94].any() and cols[:6].any() and cols[106:].any()
            face = g[26:82, x-28:x+28]
            if (upright or sideways) and rows.sum() < 30 and (np.abs(np.diff(face, axis=1)) > 25).mean() > .05:
                yield x, 54


def cards(image, roi, minimum_height=.035):
    scene=np.asarray(crop(image,roi).convert('RGB'))
    # Only the stock Steam canvas and ROI calibration have these anchors.
    # Do not fall through to the colour heuristic on an unconfirmed slot.
    if image.size == (1626, 971):
        bounds = tuple(round(v*n) for v, n in zip(roi, image.size*2))
        slots = {
            (650, 517, 980, 631): _field_cards(scene, True),
            (650, 311, 980, 430): _field_cards(scene, False),
            (593, 837, 987, 966): _hand_cards(scene),
            (483, 588, 1143, 716): _selection_cards(scene),
        }.get(bounds)
        if slots is not None:
            return sorted({((bounds[0]+x)/image.width, (bounds[1]+y)/image.height) for x, y in slots})
    hsv=cv2.cvtColor(scene,cv2.COLOR_RGB2HSV)
    mask=(((hsv[:,:,0]<38)&(hsv[:,:,1]>65)&(hsv[:,:,2]>90)) |
          ((hsv[:,:,0]>38)&(hsv[:,:,0]<88)&(hsv[:,:,1]>75)&(hsv[:,:,2]>85))).astype('uint8')*255
    mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
    contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    found=[]
    for c in contours:
        x,y,w,h=cv2.boundingRect(c)
        if h<image.height*minimum_height or w<image.width*.018 or not .25<w/h<4:
            continue
        pieces=max(1,round(w/(image.width*.044))) if minimum_height>=.065 else 1
        for i in range(pieces):
            found.append((roi[0]+(x+w*(i+.5)/pieces)/image.width,roi[1]+(y+h/2)/image.height))
    return sorted(found)


def own_equip_target(image, targets, references):
    """Match card artwork saved from our field, never assume popup ordering."""
    matches=[]
    for target in targets:
        x,y=target
        candidate=crop(image,[x-.024,y-.055,x+.024,y+.055]).convert('RGB')
        scene=np.asarray(candidate)
        best=-1
        for reference in references:
            for scale in (.65,.8,1.,1.2,1.4):
                w=max(8,round(image.width*.022*scale))
                h=max(8,round(image.height*.032*scale))
                if w>scene.shape[1] or h>scene.shape[0]:continue
                template=np.asarray(reference.resize((w,h)))
                score=float(cv2.matchTemplate(scene,template,cv2.TM_CCOEFF_NORMED).max())
                best=max(best,score)
        matches.append((best,target))
    matches.sort(reverse=True)
    if matches and matches[0][0]>=.85 and (len(matches)==1 or matches[0][0]-matches[1][0]>=.08):
        return matches[0][1]
    return None


class ClickDuelPolicy:
    def __init__(self, profile):
        self.profile=profile
        self.reset()

    def reset(self):
        self.turn=None
        self.stage='scan'
        self.index=0
        self.attacked=set()
        self.attacker=None
        self.summoned=False
        self.own_count=0
        self.last_hand_count=None
        self.field_before_inspect=[]
        self.hand_pass='summon'
        self.own_references=[]
        self.summon_samples=0
        self.draw_clicks=0

    def next(self,image,boxes,ocr,top=None):
        p=self.profile
        top=ocr.text(crop(image,p['turn_roi'])) if top is None else top
        match=re.search(r'回合\s*(\d+)',top)
        if not match:return None
        turn=match[1]
        if self.turn!=turn:self.reset();self.turn=turn
        # The observed HUD says 你/对手, not 你的回合.
        if '对手' in top or '你' not in top:return None
        if any(word in top for word in ('抽卡', '抽牌', '抽取', 'DRAW')):
            if self.draw_clicks >= 2:return None
            self.draw_clicks += 1
            return Command('click',tuple(p.get('draw_position',p['dismiss_position'])),f'抽卡阶段点击{self.draw_clicks}/2')
        phase='battle' if '战斗' in top or '战步' in top else 'main' if '行动' in top else 'unknown'
        if phase=='unknown':return None
        text=''.join(str(b[1]) for b in boxes)
        def button(words):return text_target(boxes,words,p['controls_roi'],image.size)
        def click(point,label):return Command('click',tuple(point),label)
        own=cards(image,p['own_roi'])
        hand=cards(image,p['hand_roi'],.065)
        if phase=='battle' and '选择' in text and '攻击对象' in text and self.stage not in ('attack_target','attack_confirm','attack_wait'):
            self.stage='attack_target'
        # Hovering fans the hand and changes contour counts without changing
        # the cards. Restart only after a confirmed summon/equip or new turn.
        selecting='选择' in text and ('装备' in text or '怪兽' in text)
        if self.stage=='equip_target':
            if not selecting:return None
            targets=cards(image,p['selection_roi'])
            if not targets:return None
            target=own_equip_target(image,targets,self.own_references)
            if target is None:return None
            self.stage='equip_confirm'
            return click(target,'选择已核对的己方装备对象')
        if self.stage=='equip_confirm':
            point=button(['确认','确定'])
            if not point:return None
            self.stage='equip_wait'
            return click(point,'确认装备对象')
        if self.stage=='equip_wait':
            if selecting:return None
            self.stage='scan';self.index=0
        if self.stage=='summon_wait':
            if button(['召唤','通常召唤','普通召唤']) or len(own)<=self.own_count:
                self.summon_samples=0
                return None
            self.summon_samples+=1
            if self.summon_samples<2:return None
            self.summoned=True;self.hand_pass='equip';self.stage='scan';self.index=0
        if self.stage=='inspect':
            own=self.field_before_inspect
            summon=button(['召唤','通常召唤','普通召唤'])
            if self.hand_pass=='summon' and summon and not self.summoned and len(own)<3:
                self.stage='summon_wait';self.own_count=len(own)
                return click(summon,'通常召唤怪兽')
            activate=button(['发动效果','发动'])
            if self.hand_pass=='equip' and activate and own and self.own_references:
                info=ocr.text(crop(image,p['card_info_roi']))
                if '魔法' in info and '装备' in info:
                    self.stage='equip_target'
                    return click(activate,'发动装备魔法')
            self.stage='scan'
            return click(p['dismiss_position'],'收起手牌菜单')
        if self.stage=='attack_menu':
            point=button(['攻击','直接攻击'])
            if point:
                self.stage='attack_target'
                return click(point,'发动怪兽攻击')
            # No attack option means this monster has already attacked or is
            # unable to attack. Close its menu and inspect the next monster.
            self.stage='scan'
            return click(p['dismiss_position'],'收起怪兽菜单')
        if self.stage=='attack_target':
            if '选择' in text and '攻击对象' in text:
                targets=cards(image,p['selection_roi'])
                if not targets:return None
                self.stage='attack_confirm'
                return click(targets[0],'选择弹窗中的攻击目标')
            enemies=cards(image,p['enemy_roi'])
            if enemies:
                self.stage='attack_wait'
                return click(enemies[0],'选择攻击目标')
            point=button(['直接攻击','确认','确定'])
            if point:
                self.stage='attack_wait'
                return click(point,'确认直接攻击')
            self.stage='scan'
            return None
        if self.stage=='attack_confirm':
            point=button(['确认','确定'])
            if not point:return None
            self.stage='attack_wait'
            return click(point,'确认攻击对象')
        if self.stage=='attack_wait':
            if '选择' in text and ('攻击' in text or '对象' in text):return None
            self.stage='scan'
            return None
        if self.stage=='phase_menu':
            point=button(['战斗','战斗步骤','战斗阶段','进入战斗阶段']) if phase=='main' else None
            # The Steam phase buttons are tilted; straighten the observed
            # battle button before deciding whether battle is available.
            if not point and phase=='main' and int(turn)>1:
                label=ocr.text(crop(image,p.get('battle_button_roi',[.603,.593,.711,.751])).resize((350,300)).rotate(-20,expand=True))
                if '战斗' in label:
                    point=p.get('battle_position',[.666,.678])
            if point:
                self.stage='scan'
                return click(point,'进入战斗步骤')
            if phase=='main' and int(turn)>1:
                return None
            point=button(['回合结束','结束回合'])
            if point:
                self.stage='end_wait'
                return click(point,'结束回合')
            return None
        if self.stage=='end_wait':
            point=button(['确认','确定','是'])
            if point:return click(point,'确认结束回合')
            return None
        if phase=='main':
            # A selected hand card overlays the monster zones. Close it before
            # taking a field snapshot, including when attaching mid-duel.
            if button(['发动效果','放置','通常召唤','普通召唤','召唤']):
                return click(p['dismiss_position'],'收起菜单后核对己方场地')
            if self.index>=len(hand) and self.hand_pass=='summon':
                self.hand_pass='equip';self.index=0
            if self.index<len(hand):
                self.field_before_inspect=own
                self.own_references=[crop(image,[x-.011,y-.016,x+.011,y+.016]).convert('RGB') for x,y in own]
                point=hand[self.index];self.index+=1;self.stage='inspect'
                return click(point,'检查当前手牌')
        else:
            for point in own:
                key=round(point[0]*10)
                if key not in self.attacked:
                    self.attacked.add(key);self.stage='attack_menu'
                    return click(point,'选择攻击怪兽')
        self.stage='phase_menu'
        return click(p['phase_position'],'打开步骤菜单')
