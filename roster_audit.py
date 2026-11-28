"""Non-selecting, world-filtered roster census used at queue boundaries."""
import logging
import re
import time
import cv2
import numpy as np
from game_vision import crop, text_target
from level_rewards import WORLD_ORDER, WORLD_ALIASES

LOGGER=logging.getLogger(__name__)


def normalized(text):
    return re.sub(r'[^A-Z0-9]', '', str(text).upper())


def world_in_text(text):
    text=normalized(text)
    # DSOD must precede DM; labels must match a complete menu/header label.
    for world in WORLD_ORDER:
        if text in {normalized(alias) for alias in WORLD_ALIASES[world]}:
            return world
    return None


def header_text(a,image,boxes,settings):
    roi=settings.get('header_roi',[.374,.157,.607,.198])
    labels=[]
    for points,label,score in boxes or []:
        center=np.asarray(points).mean(axis=0)/np.array(image.size)
        if float(score)>=.6 and .365<=center[0]<=.635 and .145<=center[1]<=.207:
            labels.append(str(label))
    if labels:return ''.join(labels)
    return a.ocr.single_line(crop(image,roi))


class RosterAudit:
    def __init__(self, ledger, stage='start'):
        self.ledger=ledger
        self.stage=stage
        self.index=0
        self.phase='navigate'
        self.changed_at=time.monotonic()
        self.started_at=self.changed_at
        self.done=False
        self.success=True
        self.samples=0
        self.signature=None
        self.last_page=None
        self.still_samples=0
        self.scrolls=0
        self.world_records=[]
        self.selected_id=None
        self.end_seen=set()
        self.completed_worlds=set()
        self.resetting=True
        self.restored_all=False
        self.recovering_filter=False
        self.restarts={}
        self.suspended_at=None
        self.ledger.phase='开始扫描角色' if stage=='start' else '结束扫描角色'

    def change(self, phase):
        self.phase=phase
        self.changed_at=time.monotonic()
        self.signature=None
        self.samples=0
        LOGGER.info('角色扫描：%s，%s，%s',self.stage,WORLD_ORDER[self.index] if self.index<len(WORLD_ORDER) else '全系列',phase)

    def owns_unknown_page(self, a, image, boxes, text):
        """Sparse worlds are valid roster pages even with only one level row."""
        if self.phase=='return' or self.done:
            return False
        header=header_text(a,image,boxes,a.config.get('roster_audit',{}))
        return (world_in_text(header) is not None or '全系列' in header) and (
            '等级' in text or self.phase in ('choose_world','restore_all','verify_all','verify_world'))

    def interrupt(self, a):
        if self.done or self.phase in ('navigate','return'):
            return
        world=WORLD_ORDER[self.index] if self.index<len(WORLD_ORDER) else '全系列'
        self.restarts[world]=self.restarts.get(world,0)+1
        if self.restarts[world]>3:
            a.pause_with_diagnostic('audit_recovery_exhausted')
            return
        LOGGER.info('角色扫描被打断：保留已完成世界，重新扫描%s',world)
        self.suspended_at=time.monotonic()
        # Replay verified filter headers from ALL so the next-row logo fallback
        # remains valid. Completed worlds are traversed without rescanning.
        self.index=0
        self.resetting=True
        self.restored_all=False
        self.world_records=[]
        self.last_page=None;self.still_samples=0;self.scrolls=0
        self.change('navigate')

    def resume(self, now):
        if self.suspended_at is not None:
            self.started_at+=max(0,now-self.suspended_at)
            self.suspended_at=None
        self.changed_at=now

    def fail(self, a, reason):
        self.success=False
        self.ledger.warn(reason)
        LOGGER.warning('角色统计扫描未完成：%s',reason)
        if not self.restored_all and not self.recovering_filter and self.phase not in ('navigate','return'):
            self.recovering_filter=True
            menu_open=self.phase in ('choose_world','restore_all') or a.last_state.value=='gate_switch'
            self.index=len(WORLD_ORDER);self.resetting=False
            self.change('restore_all' if menu_open else 'open_filter')
            return
        self.change('return')
        if not a.home_entry_pending:a.request_home_entry('角色统计扫描结束')

    def handle(self, a, image, state, boxes, now):
        if self.done:return False
        s=state.value
        settings=a.config.get('roster_audit',{})
        if s=='home' and self.phase not in ('navigate','return'):
            a.request_home_entry('角色扫描被打断，重新进入当前世界', interrupted=True)
            return True
        if self.phase not in ('navigate','return') and s not in ('character_select','character_page','unknown','gate_switch'):
            a.request_home_entry('角色扫描离开列表，恢复扫描', interrupted=True)
            return True
        if time.monotonic()-self.changed_at > float(settings.get('step_timeout_seconds',35)) and self.phase not in ('return','navigate'):
            self.fail(a,'角色统计步骤超时：'+self.phase)
            return True
        if time.monotonic()-self.started_at > float(settings.get('timeout_seconds',900)) and self.phase!='return' and not self.recovering_filter:
            self.fail(a,'角色全表扫描超时')
            return True
        if self.phase=='return':
            if s=='home' and not a.home_entry_pending:
                self.done=True
                if self.stage=='start':self.ledger.start_complete=self.success
                else:self.ledger.end_complete=self.success
                self.ledger.phase='统计完成' if self.stage=='end' and self.success else '运行中' if self.success else '统计不完整'
            elif not a.home_entry_pending:a.request_home_entry('角色统计扫描返回HOME')
            return True
        if self.phase=='navigate':
            # A slow capture may deliver the destination just after the timeout.
            # Accept the confirmed destination before timing out the old journey.
            if s=='character_select' or (s=='unknown' and self.owns_unknown_page(a,image,boxes,a.observed_text)):
                self.change('open_filter')
                return True
            if time.monotonic()-self.changed_at > float(settings.get('navigation_timeout_seconds',120)):
                self.fail(a,'打开角色列表超时')
                return True
            previous=a.last_action_signature
            if (previous and previous[0]==s and previous[1] in ('打开当前角色','打开角色列表')
                    and now-a.last_action_at<15):
                return True
            if s=='home':a.click_configured('character_open')
            elif s=='character_page':a.click_configured('character_switch')
            elif s!='unknown':
                a.request_home_entry('角色统计前返回HOME')
            return True
        if self.phase=='open_filter':
            # A world containing only one unlocked character may not provide
            # enough level labels for the generic roster classifier.
            if (s not in ('character_select','character_page') and self.index==0
                    and not self.owns_unknown_page(a,image,boxes,a.observed_text)):
                return True
            a.perform_click(settings.get('filter_position',[.619,.175]),'展开角色世界筛选')
            self.change('restore_all' if self.resetting or self.index>=len(WORLD_ORDER) else 'choose_world')
            return True
        if self.phase in ('choose_world','restore_all'):
            world=WORLD_ORDER[self.index] if self.phase=='choose_world' else None
            # Prefer an exact label; avoid selecting a background world logo.
            menu_roi=settings.get('filter_menu_roi',[.29,.53,.71,.92])
            candidates=[]
            for points,label,score in boxes or []:
                clean=normalized(label)
                if float(score)>=.6 and ((world and world_in_text(label)==world) or (world is None and '全系列' in str(label))):
                    point=text_target([(points,label,score)],[str(label)],menu_roi,image.size,min_confidence=.6)
                    if point:candidates.append(point)
            point=candidates[-1] if candidates else settings.get('world_positions',{}).get(world or 'ALL')
            if point is None and world:
                # Unity's menu uses logos, but its selected gold tick is stable.
                # Worlds are selected sequentially, so the next row is exactly
                # one row after the tick. Verify the header before reading any
                # characters; never infer world from roster row numbers.
                roi=settings.get('menu_tick_roi',[.305,.55,.342,.91])
                hsv=cv2.cvtColor(np.asarray(crop(image,roi).convert('RGB')),cv2.COLOR_RGB2HSV)
                mask=cv2.inRange(hsv,np.array([17,95,130]),np.array([40,255,255]))
                counts=(mask>0).sum(axis=1)
                ys=np.flatnonzero(counts>=max(3,mask.shape[1]*.12))
                if len(ys):
                    y=roi[1]+float(np.median(ys))/image.height+float(settings.get('menu_row_height',.0775))
                    if .57<y<.89:point=(.40,y)
            if point is None and world is None:
                self.signature=None;self.samples=0
                a.input.scroll([.55,.75],30,'世界筛选回到全系列')
                a.last_action_at=time.monotonic()
            if point:
                if world is None:
                    stable=(self.signature is not None and
                            max(abs(a-b) for a,b in zip(point,self.signature))<=.006)
                    self.samples=self.samples+1 if stable else 1
                    self.signature=tuple(point)
                    if self.samples<2:return True
                a.perform_click(point,'角色统计筛选-'+(world or '全系列'))
                self.change('verify_world' if world else 'verify_all')
            return True
        if self.phase=='verify_all':
            header=header_text(a,image,boxes,settings)
            menu_all=text_target(boxes or [],['全系列'],settings.get('filter_menu_roi',[.29,.53,.71,.92]),image.size,min_confidence=.6)
            if '全系列' in header and menu_all is None:
                self.restored_all=True
                if self.resetting:
                    self.resetting=False
                    self.change('open_filter')
                else:self.change('close')
            return True
        if self.phase=='verify_world':
            header=header_text(a,image,boxes,settings)
            expected=WORLD_ORDER[self.index]
            verified=world_in_text(header)==expected
            marker=settings.get('header_markers',{}).get(expected)
            if marker:verified=verified or a.visual_match(image,marker)
            if verified:
                self.restored_all=False
                if expected in self.completed_worlds:
                    self.index+=1
                    self.change('open_filter')
                    return True
                a.input.scroll(a.config['character_scan']['scroll_position'],100,'角色统计回到世界列表顶部')
                a.last_action_at=time.monotonic()
                self.world_records=[];self.last_page=None;self.still_samples=0;self.scrolls=0
                self.change('scan')
                self.ledger.phase=('开始扫描 ' if self.stage=='start' else '结束扫描 ')+expected
            return True
        if self.phase=='scan':
            header=header_text(a,image,boxes,settings)
            if world_in_text(header)!=WORLD_ORDER[self.index]:
                # Never read background levels into the interrupted world.
                if s!='unknown' or world_in_text(header) is not None:
                    a.request_home_entry('角色扫描页面变化，重新确认世界', interrupted=True)
                return True
            rows=a.read_roster(image)
            signature=tuple((round(r['position'][0]/.02),round(r['position'][1]/.025),r['level'],r['maxed']) for r in rows)
            self.samples=self.samples+1 if signature==self.signature else 1
            self.signature=signature
            if not rows:
                compact=''.join(str(label) for _,label,_ in boxes or [])
                if any(word in compact for word in ('没有可选择的角色','没有可用角色','暂无角色')):
                    self.completed_worlds.add(WORLD_ORDER[self.index]);self.index+=1;self.change('open_filter')
                return True
            if self.samples<2:return True
            world=WORLD_ORDER[self.index]
            if any(r['level']>self.ledger.rules[world]['cap'] for r in rows):
                self.fail(a,world+'角色等级超出配置上限，请更新世界奖励表')
                return True
            page=[]
            for row in rows:
                record=self.ledger.match(row,world,self.world_records)
                if record is None:
                    record=dict(row,world=world)
                    self.world_records.append(record)
                    if self.stage=='start':record['record']=self.ledger.add_baseline(row,world)
                    else:
                        record['record']=self.ledger.match(row,world)
                        if record['record']:
                            self.ledger.update(record['record'],row['level'],row['maxed'])
                            self.end_seen.add(record['record']['id'])
                        else:self.ledger.warn('结束扫描发现未匹配角色，已排除其收益')
                page.append(id(record))
                if row['selected'] and record.get('record'):
                    self.selected_id=record['record']['id']
                    self.ledger.active_id=self.selected_id
            page=tuple(page)
            self.still_samples=self.still_samples+1 if page==self.last_page else 0
            if self.still_samples>=1:
                self.completed_worlds.add(world)
                self.index+=1
                self.change('open_filter')
                return True
            if self.scrolls>=a.config['character_scan'].get('max_scrolls',60):
                self.fail(a,world+'角色列表滚动达到上限')
                return True
            self.last_page=page;self.scrolls+=1;self.samples=0
            a.input.scroll(a.config['character_scan']['scroll_position'],-int(a.config['character_scan'].get('scroll_ticks',3)),'统计扫描下一页角色')
            a.last_action_at=time.monotonic()
            self.changed_at=time.monotonic()
            return True
        if self.phase=='close':
            if self.stage=='end' and len(self.end_seen)!=len(self.ledger.records):
                self.success=False;self.ledger.warn('结束扫描有角色未匹配，收益仅包含已确认记录')
            if len(self.completed_worlds)!=len(WORLD_ORDER):self.success=False
            a.click_configured('character_close')
            self.change('return')
            a.request_home_entry('角色全表统计完成')
            return True
        return True
