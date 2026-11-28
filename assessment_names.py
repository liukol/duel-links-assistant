"""First named-stat integration, pending user settlement/mission confirmation.

Damage branches: native DamageType 0=effect,1=battle; cumulative IDs 0/1,
maximum IDs 12/13. Positive LP delta accumulates in numeric ID7 at
d6dc2c..d6dc43. User testing rejected summon candidates c10 and c9;
both are suspended. Effect/recovery semantics await user live testing.
"""
CARD_ACTIVATION_NAMES=('魔法发动次数', '陷阱发动次数', '永续陷阱发动次数', '永续魔法发动次数', '速攻魔法发动次数', '反击陷阱发动次数')
NAMED_FIELDS={
    '累计战斗伤害':'n1',
    '累计效果伤害':'n0',
    '单次最大战斗伤害':'n13',
    '单次最大效果伤害':'n12',
    '回复生命值':'n7',
    '仪式召唤次数':'r1',
    '融合召唤次数':'r2',
    '同调召唤次数':'r3',
    '超量召唤次数':'r4',
    '灵摆召唤次数':'r5',
    '连接召唤次数':'r6',
    '特殊召唤次数':None,
    '上级召唤次数':None,
}
NAMED_FIELDS.update({name:None for name in CARD_ACTIVATION_NAMES})
SUSPENDED_NAMES={'特殊召唤次数','上级召唤次数'}
BASE_NAMED_FIELDS=dict(NAMED_FIELDS)
CONFIRMED_FIELDS={}
_mapping_stamp=None


def mapping_path():
    from pathlib import Path
    return Path(__file__).resolve().parent/'assessment_verified_mappings.json'


def refresh_verified():
    from pathlib import Path
    import json
    global _mapping_stamp
    paths=(mapping_path().parent/'assets/assessment_mappings.json',mapping_path())
    def stamp(path):
        try:return path.stat().st_mtime_ns
        except OSError:return 0
    stamps=tuple(stamp(path) for path in paths)
    if stamps==_mapping_stamp:return
    mapping={};build=None
    for path in paths:
        try:
            data=json.loads(path.read_text(encoding='utf-8'))
            if data.get('schema_version')!=1:raise ValueError('schema')
            from pve_memory import ENGINE_BUILDS
            from assessment_probe import CALIBRATION_NAMES
            candidate_build=data.get('engine_build')
            if candidate_build not in ENGINE_BUILDS:raise ValueError('build')
            candidate={}
            for name,index in data['verified'].items():
                if name not in CALIBRATION_NAMES or type(index) is not int or not 0<=index<75:raise ValueError('mapping')
                candidate[name]=f'c{index}'
            if build!=candidate_build:mapping={}
            mapping.update(candidate);build=candidate_build
        except (OSError,ValueError,KeyError,TypeError):continue
    NAMED_FIELDS.update(BASE_NAMED_FIELDS);NAMED_FIELDS.update(mapping)
    CONFIRMED_FIELDS.clear();CONFIRMED_FIELDS.update(mapping)
    refresh_verified.build=build;_mapping_stamp=stamps


def register_verified(report):
    from assessment_probe import infer
    from assessment_custom import _save_json
    from pathlib import Path
    from pve_memory import ENGINE_BUILDS
    candidates=infer(report['records'])
    if not candidates or candidates!=report.get('verified') or report.get('engine_build') not in ENGINE_BUILDS:
        raise ValueError('校准与逐项复验未全部通过，未保存映射')
    for name,index in candidates.items():
        check=report.get('verification_records',{}).get(name,{})
        if check.get('present')!=[name] or check.get('values',{}).get(f'c{index}')!=1:
            raise ValueError('缺少逐项单字段复验记录，未保存映射')
    refresh_verified()
    verified={name:int(slot[1:]) for name,slot in CONFIRMED_FIELDS.items()} if refresh_verified.build==report['engine_build'] else {}
    verified.update(report['verified'])
    if len(verified)!=len(set(verified.values())):raise ValueError('新增映射与已有词条冲突，原映射未修改')
    _save_json(mapping_path(),{'schema_version':1,'engine_build':report['engine_build'],'verified':verified})
    refresh_verified()


def resolve_pending(profile):
    """Activate previously requested drafts when their named integration exists."""
    import copy
    refresh_verified()
    profile=copy.deepcopy(profile)
    if not isinstance(profile,dict):return profile
    rows=profile.get('rows')
    if not isinstance(rows,list):return profile
    changed=False
    suspended=False
    for row in rows:
        if not isinstance(row,dict) or type(row.get('name')) is not str:continue
        if row['name'] in SUSPENDED_NAMES and row['name'] not in CONFIRMED_FIELDS:
            row.update(slot=None,enabled=False);suspended=True
            continue
        slot=NAMED_FIELDS.get(row['name'])
        if row['name'] in CONFIRMED_FIELDS:
            was_pending=row.get('slot') is None
            row['slot']=slot
            profile['assessment_mapping_build']=refresh_verified.build
            if was_pending and profile.get('requested_enabled') is True:
                row['enabled']=True;changed=True
        if slot and row.get('slot') is None and profile.get('requested_enabled') is True:
            row.update(slot=slot,enabled=True);changed=True
    if changed and any(isinstance(r,dict) and r.get('enabled') is True for r in rows):profile['enabled']=True
    if suspended and not any(isinstance(r,dict) and r.get('enabled') is True for r in rows):profile['enabled']=False
    return profile


def default_card_counters(current_build):
    """Only verified, build-matched activation counters enter the default recipe."""
    refresh_verified()
    if refresh_verified.build != current_build:return {}
    return {int(CONFIRMED_FIELDS[name][1:]):5 for name in CARD_ACTIVATION_NAMES if name in CONFIRMED_FIELDS}
