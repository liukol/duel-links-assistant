"""Read and change the game's ordinary Settings -> Duel controls by screen."""
from __future__ import annotations

import re
import time
from typing import NamedTuple

import numpy as np

from duel_settings import OPTIONS, SettingsError

WINDOW = (1626, 971)
PANEL = (588, 101, 1041, 888)
RADIOS = {
    'camera': ('镜头', {'玩家视角':'player', '顶部视角':'top'}),
    'placement': ('卡片配置位置', {'自动':'auto', '手动①':'manual1', '手动②':'manual2',
                             '手动1':'manual1','手动2':'manual2'}),
    'self_chain': ('连锁', {'开启自我连锁':'on', '关闭自我连锁':'off'}),
    'activation_order': ('发动顺序', {'自动':'auto', '手动':'manual'}),
    'activation_prompt': ('发动确认', {'自动':'auto','手动':'manual','切换按钮':'toggle'}),
    'card_icons': ('卡片状态图标', {'列表显示':'list','单行显示':'single'}),
    'foil': ('显示特殊加工', {'全部反映':'all','仅自己反映':'own','不反映':'none'}),
}
SWITCHES = {'3d':'3D效果', 'dialogue':'角色台词', 'taunts':'显示对手的嘲讽',
            'dialogue_log':'在日志中显示台词', 'usernames':'显示用户名'}
HEADINGS = {h for h, _ in RADIOS.values()} | set(SWITCHES.values())


class Field(NamedTuple):
    value: str
    points: dict


def compact(text):
    return re.sub(r'\s+', '', str(text)).replace('ＳＰＥＥＤ','SPEED')


def _ocr(image, reader):
    rows = []
    for box, text, confidence in reader.boxes(image):
        if float(confidence) >= .90:
            x, y = np.asarray(box).mean(axis=0)
            rows.append((compact(text), round(x), round(y)))
    return rows


def _radio(a, y):
    if y < 112 or y >= 692:
        return None
    w = a.shape[1]
    part = a[y-14:y+15, int(.840*w):int(.951*w)]
    if part.shape[:2] != (29, int(.951*w)-int(.840*w)):
        return None
    r, g, b = part.transpose(2, 0, 1)
    yes = ((g > 138)&(b > 168)&(r < 174)&(b-r > 54)).mean()
    no = (part.max(2) < 16).mean()
    if yes > .105 and no > .07:
        return True
    if yes < .018 and no > .42:
        return False
    return None


def _switch(a, y, key):
    if y < 122 or y >= 686:
        return None
    w = a.shape[1]
    part = a[y-9:y+10, int(.844*w):int(.904*w)]
    neutral = (part.max(2)-part.min(2)) < 49
    active_on = ((part.min(2) >= 175)&neutral).mean() > .54
    disabled_on = (key == 'taunts' and
                   ((part.min(2) >= 105)&(part.max(2) <= 162)&neutral).mean() > .52)
    right_dark = (part.max(2) < 70).mean() > .65
    left = a[y-12:y+13,int(.736*w):int(.798*w)]
    r,g,b = left.transpose(2,0,1)
    blue_thumb = ((b-r>44)&(b>55)&(g>35)).mean() > .24
    if active_on or disabled_on:
        return 'on'
    disabled_off = (key == 'taunts' and
                    ((b-r>17)&(b>25)&(g>19)).mean() > .40)
    if right_dark and (blue_thumb or disabled_off):
        return 'off'
    return None


def interpret_panel(panel, reader):
    """Returns only fully checked choices in a positively identified Duel pane."""
    a = np.asarray(panel.convert('RGB'), dtype=np.int16)
    h,w,_ = a.shape
    if not (424 <= w <= 470 and 748 <= h <= 808):
        return None, {}
    rows = _ocr(panel.crop((0,0,int(.82*w),h)), reader)
    names_at_top = {s for s,x,y in rows if y < 85}
    if not {'设置','通用','决斗'} <= names_at_top or not any(s=='关闭' and y > .87*h for s,x,y in rows):
        return None, {}
    # Tabs have stable x ranges; the active one must have its actual yellow fill.
    def yellow(p):
        return ((p[:,:,0]>200)&(p[:,:,1]>130)&(p[:,:,2]<75)).mean()
    corners = a[38:73]
    right = yellow(corners[:,int(.55*w):int(.96*w)])
    left = yellow(corners[:,int(.06*w):int(.45*w)])
    if right > .33 and left < .19:
        active='duel'
    elif left > .33 and right < .19:
        return 'general', {}
    else:
        return None, {}
    body = []
    for s,x,y in rows:
        s = s.removesuffix('SPEED')
        if 91 <= y <= 691:
            body.append((s,x,y))
    collection = {}
    for i,(head,_,y) in enumerate(body):
        if head not in HEADINGS:
            continue
        stop = next((ny for s,_,ny in body[i+1:] if s in HEADINGS), min(692,h-98))
        segment = [(s,ny) for s,_,ny in body[i+1:] if ny < stop]
        for key,(heading,choices) in RADIOS.items():
            if head != heading:
                continue
            marks = {}
            for s,ny in segment:
                if s not in choices:
                    continue
                val = choices[s]
                result = _radio(a,ny)
                if val in marks or result is None:
                    marks[val] = (None, ny)
                else:
                    marks[val] = (result, ny)
            if set(marks)!=set(OPTIONS[key]) or any(flag is None for flag,_ in marks.values()):
                continue
            selected = [val for val,(flag,_) in marks.items() if flag]
            if len(selected)==1:
                collection[key]=Field(selected[0],{val:(round(.884*w),ny) for val,(_,ny) in marks.items()})
        for key,heading in SWITCHES.items():
            if head != heading:
                continue
            candidates = [(s,ny) for s,ny in segment if s in ('开','关') and 17 <= ny-y <= 55]
            if len(candidates)!=1:
                continue
            word,ny = candidates[0]
            status = _switch(a,ny,key)
            expected = 'on' if word=='开' else 'off'
            if status == expected:
                collection[key]=Field(status,{'toggle':(round(.823*w),ny)})
    return active,collection


class DuelSettingsScreen:
    """Uses only the same verified window capture and normal inputs as the GUI."""
    def __init__(self, grab, reader, inputs, sleep=time.sleep):
        self.grab,self.reader,self.inputs,self.sleep=grab,reader,inputs,sleep

    @classmethod
    def from_config(cls, config, reader=None):
        from duel_assist import find_game_window, GameWindow, ScreenGrabber, InputController, OCRReader
        w=config['window']
        hwnd=find_game_window(w['title_contains'])
        if not hwnd:
            raise SettingsError('请先打开决斗链接并回到游戏主界面。')
        game=GameWindow(hwnd,w.get('client_layout'))
        grab=ScreenGrabber(game)
        def capture():
            if not game.is_valid(w['title_contains']):
                raise SettingsError('游戏窗口已关闭。')
            return grab.grab()
        return cls(capture,reader or OCRReader(),InputController(game,False,False))

    def _grab(self):
        frame=self.grab()
        if frame.size!=WINDOW:
            raise SettingsError('游戏画面尺寸不符，未更改决斗设置。')
        self.reader.begin_frame()
        return frame

    def _click(self,x,y,label):
        self.inputs.click((x/WINDOW[0],y/WINDOW[1]),label)
        self.sleep(.43)

    def _scroll(self,direction):
        self.inputs.scroll((.507,.547),direction*7,'滚动决斗设置')
        self.sleep(.37)

    def _panel(self,frame):
        return interpret_panel(frame.crop(PANEL),self.reader)

    def _line(self,frame,box):
        result=self.reader.recognize(frame.crop(box),line=True)
        if len(result)==1 and float(result[0][1])>=.83:
            return compact(result[0][0])
        return ''

    def _outer(self,frame):
        # Recheck text drawn by this game, not the window title or one icon alone.
        if (self._line(frame,(473,91,600,128)) in ('帮助/其他','帮助／其他')
                and self._line(frame,(764,300,863,331))=='设置'
                and self._line(frame,(720,375,920,403))=='数据转移设置'):
            return 'help'
        if (self._line(frame,(661,931,801,958)).upper()=='PVP竞技场'
                and self._line(frame,(851,931,929,958))=='商店'
                and self._line(frame,(1006,930,1130,958))=='决斗工作室'):
            # Only clickable from world home with its dedicated settings gear.
            gear=np.asarray(frame.crop((1096,151,1147,188)),dtype=np.int16)
            r,g,b=gear.transpose(2,0,1)
            if ((b-r>42)&(g>93)&(b>148)).mean()>.13:
                return 'world'
        if self._line(frame,(562,900,818,949))=='角色卡组对战详情':
            # The lobby has a Home button; there is no safe forced exit in duel.
            return 'duel_lobby'
        if (self._line(frame,(704,909,920,947))=='卡组编辑器'
                and self._line(frame,(476,89,535,128)).upper()=='PVP'):
            return 'pvp'
        return None

    def open(self):
        visited=set()
        for _ in range(16):
            frame=self._grab()
            mode,_=self._panel(frame)
            if mode=='duel':
                return
            stage=mode or self._outer(frame)
            if not stage or stage in visited:
                self.sleep(.45)
                continue
            visited.add(stage)
            if stage=='general':
                self._click(924,163,'打开游戏「决斗」设置')
            elif stage=='help':
                self._click(813,316,'打开游戏设置')
            elif stage=='world':
                self._click(1120,170,'打开游戏帮助及设置')
            elif stage=='duel_lobby':
                self._click(1110,925,'从角色对战大厅返回主界面')
            elif stage=='pvp':
                self._click(516,924,'从竞技场返回主界面')
        raise SettingsError('未核实游戏主界面或决斗设置，请回到主界面再试。')

    def _seek(self, key=None):
        values={}
        direction=-1
        previous=None
        reversed_once=False
        for index in range(22):
            frame=self._grab()
            mode,fields=self._panel(frame)
            if mode!='duel':
                raise SettingsError('决斗设置页已变化，已停止操作。')
            if key is None:
                for k,result in fields.items():
                    if k in values and values[k]!=result.value:
                        raise SettingsError('读取期间决斗设置发生变化，已停止操作。')
                    values[k]=result.value
                if set(values)==set(OPTIONS):
                    return values
            elif key in fields:
                return fields[key]
            stamp=frame.crop((PANEL[0]+4, PANEL[1]+96, PANEL[2]-7, PANEL[3]-105)).resize((14,24)).tobytes()
            if previous==stamp:
                if reversed_once:
                    break
                reversed_once=True
                direction=-direction
            previous=stamp
            self._scroll(direction)
        raise SettingsError('无法核实全部决斗设置选项，已停止操作。')

    def read_all(self):
        return self._seek()

    def set_value(self,key,value):
        field=self._seek(key)
        if field.value==value:
            return
        if key=='taunts':
            # Disabled controls remain readable for a precise snapshot but are
            # never targeted unless dialogue is positively verified as enabled.
            if self._seek('dialogue').value!='on':
                raise SettingsError('对手嘲讽选项不可更改，已停止。')
            field=self._seek(key)
            if field.value==value:
                return
        point=field.points['toggle' if key in SWITCHES else value]
        self._click(PANEL[0]+point[0],PANEL[1]+point[1],'设置决斗选项：'+key)
        if self._seek(key).value != value:
            raise SettingsError('游戏未确认设置变更，已停止。')

    def reopen_and_check(self,expected):
        self.close(to_world=False)
        self.open()
        if self.read_all()!=expected:
            raise SettingsError('重开后决斗设置校验不一致。')

    def close(self,to_world=True):
        closed_panel=closed_help=False
        for _ in range(13):
            frame=self._grab()
            mode,_=self._panel(frame)
            if mode and not closed_panel:
                closed_panel=True
                self._click(817,842,'关闭游戏设置')
                continue
            kind=self._outer(frame)
            if kind=='world' or (kind=='help' and not to_world):
                return
            if kind=='help' and not closed_help:
                closed_help=True
                self._click(519,923,'关闭游戏帮助页')
                continue
            self.sleep(.45)
        raise SettingsError('未核实游戏设置已关闭。')
