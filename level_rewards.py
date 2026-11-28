"""Configurable level-up rewards; never counts wallet/event/login rewards."""
from __future__ import annotations

import math
import uuid
import numpy as np


COMMON = {2:10, 6:15, 9:25, 12:35, 15:50, 17:60, 19:75, 22:100,
          24:120, 26:150, 28:200, 29:250, 30:300, 32:200, 34:250,
          37:200, 39:250}
DEFAULT_RULES = {
    'DM': {'cap':45, 'rewards':{2:5,4:10,5:15,9:20,12:35,15:50,17:60,19:75,
           22:100,24:120,26:150,28:200,29:250,32:200,34:250,37:200,39:250,
           42:100,43:200,44:250}},
    # The supplied GX screenshots show level 45; GX is not capped at 40.
    'GX': {'cap':45, 'rewards':dict(COMMON, **{'42':100,'43':200,'44':250})},
    **{w:{'cap':40, 'rewards':dict(COMMON)} for w in ('DSOD','5DS','Z4','A5','V6')},
    **{w:{'cap':35, 'rewards':{2:10,4:20,9:50,15:50,17:60,19:80,22:100,
              24:120,26:150,28:200,29:250,32:100,33:150,34:200}} for w in ('S7','G8')},
}
WORLD_ORDER = ('DM','DSOD','GX','5DS','Z4','A5','V6','S7','G8')
WORLD_ALIASES = {
    'DM':('DM',), 'DSOD':('DSOD','THEDARKSIDEOFDIMENSIONS'), 'GX':('GX',),
    '5DS':('5DS',"5D'S"), 'Z4':('Z4','ZEXAL'), 'A5':('A5','ARCV','ARC-V'),
    'V6':('V6','VRAINS'), 'S7':('S7','SEVENS'), 'G8':('G8','GORUSH','GO RUSH'),
}


def reward_rules(config=None):
    rules = (config or {}).get('worlds', DEFAULT_RULES)
    return {w:{'cap':int(rule['cap']), 'rewards':{int(k):int(v) for k,v in rule['rewards'].items()}}
            for w,rule in rules.items()}


def validate_rules(config):
    if not isinstance(config, dict) or type(config.get('enabled',True)) is not bool:
        raise ValueError('升级钻石统计配置无效')
    rules = reward_rules(config)
    if set(rules) != set(WORLD_ORDER):
        raise ValueError('升级奖励表必须包含九个世界')
    for rule in rules.values():
        if not 1 <= rule['cap'] <= 60 or any(not 1 <= k <= rule['cap'] or v < 0 for k,v in rule['rewards'].items()):
            raise ValueError('升级奖励等级、钻石数或满级上限无效')


def gems_between(world, start, end, rules=None):
    """A reward at level L belongs to (start, end], including multi-level jumps."""
    rule = (rules or reward_rules()).get(world)
    if not rule or not 1 <= start <= end <= rule['cap']:
        return None
    return sum(value for level,value in rule['rewards'].items() if start < int(level) <= end)


def target_reached(level, target, maxed=False, world=None, rules=None):
    rule = (rules or reward_rules()).get(world)
    return bool(maxed or (target and level >= target) or (rule and level >= rule['cap']))


def portrait_score(left, right):
    """Compare the face interior, allowing small OCR-label/scroll offsets."""
    if not left or not right:
        return -1.0
    try:
        a=np.frombuffer(bytes.fromhex(left),dtype=np.uint8).reshape(32,24).astype(float)
        b=np.frombuffer(bytes.fromhex(right),dtype=np.uint8).reshape(32,24).astype(float)
    except (ValueError,TypeError):
        return -1.0
    scores=[]
    for dy in (-2,-1,0,1,2):
        for dx in (-1,0,1):
            x=a[2:30,1:23].flatten(); y=b[2+dy:30+dy,1+dx:23+dx].flatten()
            x=x-x.mean();y=y-y.mean()
            denom=math.sqrt(float(x@x)*float(y@y))
            scores.append(float(x@y)/denom if denom else -1.0)
    return max(scores)


class RewardLedger:
    """Session baseline plus monotonic confirmed levels, keyed by world+face."""
    def __init__(self, config=None):
        self.rules=reward_rules(config)
        self.records=[]
        self.active_id=None
        self.start_complete=False
        self.end_complete=False
        self.phase='等待开始扫描'
        self.warnings=[]

    def match(self, row, world=None, records=None):
        candidates=[]
        for record in self.records if records is None else records:
            if world is not None and record['world'] != world:
                continue
            score=portrait_score(row.get('portrait'),record.get('portrait'))
            if score >= .86:
                candidates.append((score,record))
        candidates.sort(key=lambda pair:pair[0],reverse=True)
        if candidates and (len(candidates)==1 or candidates[0][0]-candidates[1][0]>=.045):
            return candidates[0][1]
        return None

    def add_baseline(self, row, world):
        match=self.match(row,world)
        if match:
            if match['level'] != row['level']:
                self.warn('开始扫描同一角色等级不一致')
            return match
        record={'id':uuid.uuid4().hex, 'world':world, 'portrait':row.get('portrait'),
                'start_level':row['level'],'level':row['level'],'maxed':row['maxed']}
        self.records.append(record)
        return record

    def warn(self, text):
        if text not in self.warnings:self.warnings.append(text)

    def update(self, record, level, maxed=False):
        if not record or level < record['level'] or level > self.rules[record['world']]['cap']:
            if record:self.warn('等级异常，未计入升级钻石')
            return False
        record.update(level=level,maxed=bool(maxed or record['maxed']))
        return True

    def confirm_active(self, level):
        record=next((r for r in self.records if r['id']==self.active_id),None)
        return self.update(record,level)

    @property
    def active_world(self):
        return next((r['world'] for r in self.records if r['id']==self.active_id),None)

    def summary(self):
        valid=[r for r in self.records if gems_between(r['world'],r['start_level'],r['level'],self.rules) is not None]
        earned=sum(gems_between(r['world'],r['start_level'],r['level'],self.rules) for r in valid)
        remaining=sum(gems_between(r['world'],r['level'],self.rules[r['world']]['cap'],self.rules) for r in valid)
        return {'earned_level_gems':earned,'remaining_level_gems':remaining,'characters':len(valid),
                'start_complete':self.start_complete,'end_complete':self.end_complete,
                'phase':self.phase,'warnings':list(self.warnings), 'scope':'角色升级奖励（按奖励表估算）'}

    def report(self):
        return dict(self.summary(),active_id=self.active_id,records=self.records)
