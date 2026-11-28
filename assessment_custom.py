"""Editable assessment profiles; raw slot labels never imply mission semantics."""
import copy
import struct
import json
import math
from pathlib import Path
from summon_records import CLIENT_SLOTS
from assessment_probe import PROBE_SLOT,PROBE_SPEC

SLOTS = {
    **{f'n{i}': {'label': f'数值字段 {i:02d}', 'offset': 0x128+i*4,
                'stride': 0x44, 'format': '<I', 'min': 0, 'max': 2147483647}
       for i in range(17)},
    **{f'c{i}': {'label': f'次数字段 {i:02d}', 'offset': 0x1b0+i*2,
                'stride': 0x96, 'format': '<H', 'min': 0, 'max': 65535}
       for i in range(75)},
}
COMMON_NAMES = ('累计战斗伤害', '累计效果伤害', '单次最大战斗伤害', '单次最大效果伤害',
                '通常召唤次数', '上级召唤次数', '特殊召唤次数', '融合召唤次数',
                '仪式召唤次数', '同调召唤次数', '超量召唤次数', '灵摆召唤次数',
                '连接召唤次数', '极限召唤次数', '魔法发动次数', '陷阱发动次数',
                '永续陷阱发动次数', '永续魔法发动次数', '速攻魔法发动次数', '反击陷阱发动次数',
                '怪兽效果发动次数', '战斗破坏怪兽数', '效果破坏怪兽数', '回复生命值')


def default_profile():
    return {'enabled': False, 'rows': []}


def validate_profile(profile):
    from assessment_names import resolve_pending
    profile=resolve_pending(profile)
    if not isinstance(profile, dict) or type(profile.get('enabled')) is not bool:
        raise ValueError('自定义结算配置或开关无效')
    if type(profile.get('schema_version',1)) is not int or profile.get('schema_version',1)!=1:
        raise ValueError('不支持此结算配置版本')
    rows = profile.get('rows')
    if not isinstance(rows, list) or len(rows) > len(SLOTS)+len(CLIENT_SLOTS)+1:
        raise ValueError('自定义结算最多99项')
    used = set()
    for row in rows:
        if not isinstance(row, dict) or type(row.get('enabled')) is not bool:
            raise ValueError('每项结算词条必须设置启用开关')
        if not isinstance(row.get('name'), str) or not 1 <= len(row['name'].strip()) <= 80:
            raise ValueError('词条名称长度应为1～80字')
        if row.get('operation','set') not in ('set','min'):
            raise ValueError('写入方式只能是固定值或至少达到')
        slot = row.get('slot')
        if slot is None and not row['enabled']:
            if type(row.get('value')) is not int or not 0 <= row['value'] <= 2147483647:
                raise ValueError('未映射词条请输入0～2147483647的整数')
            continue
        if type(slot) is not str or slot not in SLOTS and slot not in CLIENT_SLOTS and slot!=PROBE_SLOT:
            raise ValueError(f'{row["name"]}尚未选择统计字段，请完成映射或取消勾选')
        spec = PROBE_SPEC if slot==PROBE_SLOT else SLOTS.get(slot,CLIENT_SLOTS.get(slot)); value = row.get('value')
        if type(value) is not int or not spec['min'] <= value <= spec['max']:
            raise ValueError(f'{row["name"]}范围为{spec["min"]}～{spec["max"]}，必须为整数')
        if row['enabled']:
            if slot in used:
                raise ValueError('不能对同一字段启用多个词条')
            used.add(slot)
    if profile['enabled'] and not used:
        raise ValueError('请至少启用一个已映射的结算词条')
    if PROBE_SLOT in used and len(used)>1:raise ValueError('结算校准不能与其他词条同时写入')
    return copy.deepcopy(profile)


def decode_values(numbers,counters):
    if len(numbers)!=68 or len(counters)!=150:
        raise ValueError('结算统计快照长度不正确')
    return {**{f'n{i}':v for i,v in enumerate(struct.unpack('<17I',numbers))},
            **{f'c{i}':v for i,v in enumerate(struct.unpack('<75H',counters))}}


def custom_payloads(profile, stats, own, current_values=None):
    profile = validate_profile(profile)
    if type(own) is not int or own not in (0, 1):
        raise ValueError('玩家编号无效')
    if not profile['enabled']:
        return []
    payloads=[]
    for row in profile['rows']:
        if not row['enabled']:continue
        if row['slot']==PROBE_SLOT:
            from assessment_probe import probe_payload
            payloads.append(probe_payload(stats,own,row['value']));continue
        if row['slot'] in CLIENT_SLOTS:continue
        slot=row['slot'];spec=SLOTS[slot]
        if row.get('operation','set')=='min':
            if current_values is None or type(current_values.get(slot)) is not int:
                raise ValueError('至少达到模式需要读取当前战斗值')
            if current_values[slot]>=row['value']:continue
        payloads.append((stats+spec['offset']+own*spec['stride'],struct.pack(spec['format'],row['value'])))
    return payloads


def score_recipe():
    """Previously tested score recipe, without inventing individual field names."""
    return validate_profile({'enabled':False,'schema_version':1,'rows':[
        *[{'name':f'高分配方·数值{i:02d}','slot':f'n{i}','value':10000,'enabled':True,'operation':'set'} for i in (0,4,5,12)],
        *[{'name':f'高分配方·次数{i:02d}','slot':f'c{i}','value':1,'enabled':True,'operation':'min'} for i in range(75)]]})


def preview_profile(profile,values):
    profile=validate_profile(profile)
    return [{'name':r['name'],'slot':r['slot'],'before':values.get(r['slot']),
             'target':r['value'],'after':max(values.get(r['slot'],0),r['value']) if r.get('operation','set')=='min' else r['value']}
            for r in profile['rows'] if r['enabled']]


def load_profile(path):
    path=Path(path)
    if path.stat().st_size>262144:raise ValueError('配置文件过大')
    return validate_profile(json.loads(path.read_text(encoding='utf-8-sig')))


def save_profile(path,profile):
    _save_json(path,validate_profile(profile))


def validate_snapshot(snapshot):
    if not isinstance(snapshot,dict) or snapshot.get('status')!='assessment_snapshot':
        raise ValueError('不是结算统计快照')
    values=snapshot.get('values')
    if not isinstance(values,dict) or set(values)!=set(SLOTS):raise ValueError('快照字段不完整')
    for slot,value in values.items():
        maximum=4294967295 if slot.startswith('n') else 65535
        if type(value) is not int or not 0<=value<=maximum:raise ValueError('快照数值无效')
    stamp=snapshot.get('captured_at')
    if type(stamp) not in (int,float) or not math.isfinite(stamp) or not 0<=stamp<=4102444800:
        raise ValueError('快照时间无效')
    if type(snapshot.get('finished')) is not bool:raise ValueError('快照结束状态无效')
    return copy.deepcopy(snapshot)


def load_snapshot(path):
    path=Path(path)
    if path.stat().st_size>262144:raise ValueError('快照文件过大')
    return validate_snapshot(json.loads(path.read_text(encoding='utf-8-sig')))


def save_snapshot(path,snapshot):
    _save_json(path,validate_snapshot(snapshot))


def _save_json(path,data):
    import os,tempfile
    path=Path(path)
    fd,name=tempfile.mkstemp(prefix=path.name+'.',suffix='.tmp',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as out:
            json.dump(data,out,ensure_ascii=False,indent=2);out.write('\n')
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)
