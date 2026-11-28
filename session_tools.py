"""Task presets, readable state and atomic session checkpoints (no game input)."""
import copy
import hashlib
import json
import time
from pathlib import Path

DEFAULT_LIMITS = {'minutes': 0, 'duels': 0, 'on_complete': 'notify'}
DEFAULT_RECOVERY = {'enabled': True, 'attempts': 3}


def validate_options(plan):
    limits = plan.setdefault('session_limits', copy.deepcopy(DEFAULT_LIMITS))
    if not isinstance(limits, dict):
        raise ValueError('结束条件格式错误')
    for key, maximum in (('minutes', 10080), ('duels', 100000)):
        value = limits.setdefault(key, 0)
        if type(value) is not int or not 0 <= value <= maximum:
            raise ValueError(f'结束条件 {key} 请输入 0～{maximum}，0 表示不限')
    if limits.setdefault('on_complete', 'notify') not in ('notify', 'close_game', 'sleep'):
        raise ValueError('完成后操作无效')
    recovery = plan.setdefault('recovery', copy.deepcopy(DEFAULT_RECOVERY))
    if not isinstance(recovery, dict) or type(recovery.setdefault('enabled', True)) is not bool:
        raise ValueError('自动恢复设置无效')
    if type(recovery.setdefault('attempts', 3)) is not int or not 1 <= recovery['attempts'] <= 10:
        raise ValueError('恢复次数请输入 1～10')


def preset(name, current):
    plan = copy.deepcopy(current)
    def row(kind, count=10):
        return dict(kind=kind, interval_minutes=30, target_level=39,
                    switch_characters=False, duel_limit=count, duration_minutes=0,
                    reward_multiplier=3)
    if name == '每日清理':
        plan.update(tasks=[row('cleanup')], loop=False, scan_roster_on_start=False)
    elif name == '活动 Boss':
        plan.update(tasks=[row('boss', 30)], loop=False, scan_roster_on_start=False)
    elif name == '角色练级':
        plan.update(tasks=[row('cleanup'), row('blue'), row('red')], loop=True)
        plan['character_training'].update(target_level=0, switch_characters=True, test_switch_limit=0)
    else:
        raise ValueError('未知预设')
    # Do not opt into memory features or power actions when loading a preset.
    plan['session_limits'] = copy.deepcopy(DEFAULT_LIMITS)
    from task_queue import validate_plan
    return validate_plan(plan)


PAGES = {'home': '正在主界面寻找任务入口', 'duel_running': '战斗进行中，等待结算',
         'duel_ready': '正在准备决斗', 'result': '正在确认战斗结果', 'score': '正在领取结算奖励',
         'title_screen': '正在从标题页重新登录', 'network_retry': '网络中断，等待重连',
         'unknown': '正在识别画面', 'character_select': '正在选择角色',
         'character_page': '正在确认角色等级', 'event_boss': '正在寻找活动 Boss',
         'gate_list': '正在选择传送门', 'login_notice': '正在处理登录通知'}
REASONS = {
    'network_retry_limit': ('网络重试已达上限', '检查网络后点击“暂停 / 恢复”'),
    'recovery_disabled': ('自动恢复已关闭', '处理游戏中的提示后恢复任务'),
    'title_reentry_timeout': ('重新登录超时或达到重试上限', '手动进入游戏主界面后恢复'),
    'home_return_failed': ('未能回到主界面', '手动返回主界面后恢复'),
    'game_maintenance': ('游戏正在维护', '维护结束后再继续'),
    'network_retry_button_unreadable': ('无法识别重连按钮', '手动完成重连后恢复'),
    'error': ('操作发生异常', '查看最近日志，或导出诊断包'),
    'state_timeout': ('页面长时间未变化', '确认游戏画面后恢复'),
    'action_did_not_advance': ('操作后页面没有变化', '确认窗口与后台输入设置'),
    'user_pause': ('已手动暂停', '点击“暂停 / 恢复”继续'),
}


def readable_status(paused, page, reason=''):
    if paused:
        if not reason:
            reason = 'user_pause'
        title, action = REASONS.get(reason, ('需要人工确认', '检查游戏画面后恢复，详情见日志'))
        detail = '' if reason in REASONS else f' [{reason}]'
        return f'已暂停 · {title}；{action}{detail}'
    return PAGES.get(page, '正在处理游戏页面：'+page) + (' · '+reason if reason else '')


def fingerprint(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Checkpoint:
    def __init__(self, root):
        self.path = Path(root)/'session_checkpoint.json'

    def save(self, **state):
        state.update(schema=1, updated_at=time.time())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.replace(self.path)

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if data.get('schema') != 1 or data.get('finished'):
                return None
            from task_queue import validate_plan
            plan = validate_plan(data['plan'])
            if data['fingerprint'] != fingerprint(plan):
                return None
            for key in ('index', 'task_duels', 'total_duels', 'task_cleanup'):
                if type(data[key]) is not int or not 0 <= data[key] <= 1000000:
                    return None
            for key in ('elapsed', 'task_elapsed'):
                value = data[key]
                if type(value) not in (int, float) or not 0 <= value <= 31536000:
                    return None
            training=data.get('training_session', {'switches':[], 'qualified_switches':[]})
            if not isinstance(training,dict) or not all(isinstance(training.get(k),list) for k in ('switches','qualified_switches')):
                return None
            if data['index'] > len(plan['tasks']):
                return None
            if not isinstance(data.get('completed'), list) or any(type(i) is not int or not 0 <= i < len(plan['tasks']) for i in data['completed']):
                return None
            return data
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None


def next_due_text(tasks, completed, progress, now):
    waits = []
    for i, task in enumerate(tasks):
        if i in completed:
            continue
        if task['kind'] == 'cleanup':
            last = progress.get('last_cleanup_at')
            due = now if last is None else last+task['interval_minutes']*60
        else:
            due = progress.get(task['kind']+'_gate_retry_at', now)
        waits.append(max(0, int(due-now)))
    if not waits:
        return '所有任务已完成'
    seconds = min(waits)
    return f'等待刷新 · 距下项任务 {seconds//60:02d}:{seconds%60:02d}'
