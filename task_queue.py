"""Editable task plans and settlement-boundary scheduling."""
from __future__ import annotations

import copy
import json
import logging
import math
import os
import tempfile
import time
from pathlib import Path

from duel_assist import (GATE_LEVELS, ROOT, DuelAssistant, HotkeyListener, ProgressStore,
                         blue_training_config, live_session_lock, validate_config)
from character_names import GATE_WORLDS, gate_characters
from training_schedule import cleanup_due
from level_rewards import RewardLedger
from earnings import Earnings
from roster_audit import RosterAudit

KINDS = {"blue": "刷蓝门", "red": "刷红门", "cleanup": "清路人", "boss": "活动boss", "orb": "角色对战"}
DEFAULT_PLAN = {"loop": True, "fast": True, "tasks": [
    {"kind": "cleanup", "interval_minutes": 30, "target_level": 39, "switch_characters": False,
     "duel_limit": 0, "duration_minutes": 0},
    {"kind": "blue", "interval_minutes": 30, "target_level": 39, "switch_characters": True,
     "duel_limit": 10, "duration_minutes": 0},
    {"kind": "red", "interval_minutes": 30, "target_level": 39, "switch_characters": True,
     "duel_limit": 10, "duration_minutes": 0},
]}


def validate_plan(plan):
    if not isinstance(plan, dict) or not isinstance(plan.get("loop"), bool) or not isinstance(plan.get("fast"), bool):
        raise ValueError("任务计划需要循环和加速开关")
    if not isinstance(plan.get("tasks"), list) or not plan["tasks"]:
        raise ValueError("请至少添加一项任务")
    for index, task in enumerate(plan['tasks'], 1):
        if not isinstance(task, dict):
            raise ValueError(f'第 {index} 项任务必须是对象')
    if type(plan.setdefault('background_input', False)) is not bool:
        raise ValueError('后台输入开关必须为布尔值')
    if type(plan.setdefault('duel_settings_preset', False)) is not bool:
        raise ValueError('临时决斗预设开关必须为布尔值')
    if type(plan.setdefault('scan_roster_on_start', True)) is not bool:
        raise ValueError('全角色扫描开关必须为布尔值')
    if type(plan.setdefault('pve_memory_win', False)) is not bool:
        raise ValueError('PvE快速胜利开关必须为布尔值')
    if type(plan.setdefault('pve_score_10000', False)) is not bool:
        raise ValueError('PvE一万评分开关必须为布尔值')
    if plan.setdefault('victory_mode','normal') not in ('normal','comeback'):
        raise ValueError('胜利方式只能是普通或逆转试验')
    from assessment_custom import default_profile,validate_profile
    plan['custom_assessment']=validate_profile(plan.setdefault('custom_assessment',default_profile()))
    from animation_speed import valid_rate
    if type(plan.setdefault('animation_speed_enabled',False)) is not bool:
        raise ValueError('动画加速开关必须为布尔值')
    plan['animation_speed_multiplier']=valid_rate(plan.setdefault('animation_speed_multiplier',1.5))
    legacy = next((task for task in plan['tasks'] if task.get('kind') in ('blue', 'red')), {})
    training = plan.setdefault('character_training', {'target_level': legacy.get('target_level', 39),
                                                      'switch_characters': legacy.get('switch_characters', True),
                                                      'test_switch_limit': 0})
    if not isinstance(training, dict):
        raise ValueError('请设置全局角色训练参数')
    target = training.get('target_level')
    if type(target) is not int or not 0 <= target <= 60:
        raise ValueError('全局切换等级请输入1～60，或0表示游戏满级')
    if type(training.get('switch_characters')) is not bool:
        raise ValueError('请设置全局自动切换角色开关')
    limit = training.setdefault('test_switch_limit', 0)
    if type(limit) is not int or not 0 <= limit <= 1000 or (limit and not training['switch_characters']):
        raise ValueError('测试切换次数请输入0～1000；0不限，测试需要开启自动切换')
    for task in plan["tasks"]:
        if task.get('kind') == 'orb':
            task.update(target_level=0,switch_characters=False,duel_limit=0,
                        duration_minutes=0,interval_minutes=0,reward_multiplier=1)
            continue
        if task.get('kind') == 'boss':
            task.update(target_level=39, switch_characters=False, duration_minutes=0,
                        interval_minutes=0, reward_multiplier=1)
        task.setdefault('reward_multiplier',3)
        if type(task['reward_multiplier']) is not int or task['reward_multiplier'] not in (1,2,3):
            raise ValueError('奖励倍率只能是1、2或3')
        if task.get("kind") not in KINDS:
            raise ValueError("任务类型只能是刷蓝门、刷红门、清路人或活动boss")
        if task['kind'] in ('blue', 'red') and 'challenge_level' in task:
            level = task['challenge_level']
            if type(level) is not int or level not in GATE_LEVELS:
                raise ValueError('挑战等级只能选择 10、20、30 或 40')
        if task['kind'] == 'blue' and 'gate_target' in task:
            gate_target = task['gate_target']
            if (not isinstance(gate_target, dict) or not isinstance(gate_target.get('world'), str)
                    or gate_target['world'] not in GATE_WORLDS
                    or gate_target.get('character') not in gate_characters(gate_target['world'])):
                raise ValueError('请选择所选世界中的蓝门对手')
        cleanup = task['kind'] == 'cleanup'
        if cleanup:
            task.update(target_level=39, switch_characters=False, duel_limit=0, duration_minutes=0)
        elif task['kind'] != 'boss':
            task['interval_minutes'] = 30
        target = task.get("target_level")
        if isinstance(target, bool) or not isinstance(target, int) or not 0 <= target <= 60:
            raise ValueError("目标等级请输入1～60，或0表示练到满级")
        if not isinstance(task.get("switch_characters"), bool):
            raise ValueError("请设置是否自动切换角色")
        limit = task.get("duel_limit")
        if not cleanup and (isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 10000):
            raise ValueError("每轮场数请输入1～10000")
        for name, low, high in ([("interval_minutes", 0.1, 10080)] if cleanup else [("duration_minutes", 0, 10080)]):
            value = task.get(name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError("间隔和时长必须是有效的分钟数；时长0表示不限制")
    from session_tools import validate_options
    validate_options(plan)
    return plan


def load_plan(path):
    if not path.exists():
        return validate_plan(copy.deepcopy(DEFAULT_PLAN))
    plan=json.loads(path.read_text(encoding="utf-8-sig"))
    custom=plan.get('custom_assessment',{}) if isinstance(plan,dict) else {}
    if isinstance(custom,dict) and 'calibration_restore' in custom:
        from assessment_custom import default_profile, validate_profile
        restored=validate_profile(custom['calibration_restore'])
        if any(row['enabled'] and row.get('slot')=='probe' for row in restored['rows']):
            restored=default_profile()
        plan['custom_assessment']=restored
    return validate_plan(plan)


class PlanReadError(ValueError):
    """Unreadable plan; callers must not silently overwrite the original."""


def plan_backup(path):
    return path.with_name(path.name + '.last-good')


def recoverable_plan(path):
    try:
        return read_saved_plan(plan_backup(path))
    except PlanReadError:
        return None


def read_saved_plan(path):
    try:
        if not path.is_file():
            raise FileNotFoundError(path.name)
        return load_plan(path)
    except json.JSONDecodeError as exc:
        raise PlanReadError(f'{path.name} 第 {exc.lineno} 行第 {exc.colno} 列 JSON 无效') from exc
    except (OSError, ValueError, AttributeError, TypeError, KeyError) as exc:
        raise PlanReadError(f'{path.name}：{exc}') from exc


def atomic_plan_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name+'.',
                                     suffix='.tmp', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def save_plan(path, plan):
    checked = validate_plan(copy.deepcopy(plan))
    data = (json.dumps(checked, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    # Save the valid candidate before promoting it. Invalid inputs change neither file.
    atomic_plan_write(plan_backup(path), data)
    atomic_plan_write(path, data)


def restore_plan(path, plan):
    checked = validate_plan(copy.deepcopy(plan))
    # Keep corrupt bytes separate, never replace an older preserved file.
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name+'.',
                                     suffix='.damaged', delete=False) as preserved:
        preserved.write(path.read_bytes())
        backup_path = Path(preserved.name)
    save_plan(path, checked)
    return backup_path


def task_config(base, task, fast=True, character_training=None):
    if task['kind']=='orb':
        return dict(window=copy.deepcopy(base['window']),deck=copy.deepcopy(base['deck']),
                    animation_speed_enabled=False, pve_memory_win=False, pve_score_10000=False,
                    background_input=False, custom_assessment={'enabled':False,'rows':[]})
    task = copy.deepcopy(task)
    if character_training is not None:
        task.update(target_level=character_training['target_level'],
                    switch_characters=character_training['switch_characters'])
    if task['kind'] == 'boss':
        config = copy.deepcopy(base)
        for key in ('blue_training', 'task_training', 'red_level_goal'):
            config.pop(key, None)
        config['_pve_task_kind'] = 'boss'
        config['event_boss'] = {'duel_limit': task['duel_limit']}
        config['features'].update(gate_farming=False, wanderer_cleanup=False,
                                  character_switching=False, equip_cards=False)
        config['deck'].update(mode='native', enabled=True)
        config.setdefault('reward_multiplier', {})['enabled'] = False
        for colour in ('blue', 'red'):
            config['gates'][colour]['enabled'] = False
        config['fast_mode'] = fast
        config['window']['ocr_scale'] = 0.75 if fast else 1.0
        config['timers'].update(action_cooldown_seconds=.3 if fast else .8,
                                poll_seconds=.12 if fast else .25,
                                state_confirm_samples=1 if fast else 2)
        if character_training is not None:
            config['character_training'] = copy.deepcopy(character_training)
        validate_config(config)
        return config
    # Reuse the verified identity/roster workflow for either colour and cleanup.
    config = blue_training_config(base, task["target_level"] or 60)
    config['deck']['mode'] = base.get('deck',{}).get('mode','native')
    config.setdefault('reward_multiplier',{})['value'] = task.get('reward_multiplier',3)
    config.pop("blue_training")
    kind = task["kind"]
    config['_pve_task_kind'] = kind
    if kind in ('blue', 'red') and 'challenge_level' in task:
        config['gates'][kind]['challenge_level'] = task['challenge_level']
    if kind == 'blue' and 'gate_target' in task:
        if not config.get('gate_menu') or not config.get('actions', {}).get('gate_next_opponent', {}).get('position'):
            raise ValueError('当前配置缺少蓝门选择菜单或下一位对手的坐标')
        config['gates']['blue']['target'] = task['gate_target']
    config["task_training"] = {"target_level": task["target_level"] or 60, "gate_kind": kind,
                              "gate_retry_seconds": 600, "switch_characters": task["switch_characters"],
                              "duel_limit": task["duel_limit"], "until_max": task["target_level"] == 0}
    config["features"].update(gate_farming=kind != "cleanup", wanderer_cleanup=kind == "cleanup")
    if kind == "cleanup":
        # A cleanup row is always one full scan, independently of training goals.
        config["features"]["character_switching"] = False
        config['task_training'].pop('duel_limit')
    config["gates"]["priority"] = "red" if kind == "red" else "blue"
    for colour in ("blue", "red"):
        config["gates"][colour]["enabled"] = kind == colour
    if kind == 'cleanup':
        config["timers"]["wanderer_cleanup_minutes"] = task["interval_minutes"]
    config["fast_mode"] = fast
    config["window"]["ocr_scale"] = 0.75 if fast else 1.0
    config["timers"].update(action_cooldown_seconds=0.30 if fast else 0.8,
                           poll_seconds=0.12 if fast else 0.25, state_confirm_samples=1 if fast else 2)
    if character_training is not None:
        config['character_training'] = copy.deepcopy(character_training)
    validate_config(config)
    return config


def task_due(task, progress, now):
    if task['kind'] in ('boss','orb'):
        return True
    if task["kind"] == "cleanup":
        return cleanup_due(progress.get("last_cleanup_at"), now, task["interval_minutes"] * 60)
    return now >= progress.get(f"{task['kind']}_gate_retry_at", 0)


class TaskRunner:
    def __init__(self, base, plan, on_status, on_task, force_cleanup=False):
        self.plan = copy.deepcopy(validate_plan(plan))
        self.has_orb = any(t['kind']=='orb' for t in self.plan['tasks'])
        self.metrics = Earnings()
        self.orb_session = None
        self.reload_base(base)
        self.controls = HotkeyListener()
        from idle_pve import IdlePve
        self.memory_worker = IdlePve()
        self.base['_continuous_memory'] = True
        self.on_status, self.on_task = on_status, on_task
        from session_tools import Checkpoint
        self.checkpoint = Checkpoint(ROOT)
        self.resume_state = None
        self.suspended_task = None
        self.next_after_cleanup = None
        self.pending_task = None
        self.session_started = 0
        self.session_elapsed = 0
        self.total_duels = 0
        self.current_index = 0
        self.current_task_started = 0
        self.current_task_elapsed = 0
        self._observed_duels = 0
        self._checkpoint_at = 0
        self.completed_naturally = False
        self.pause_detail = ''
        self.assistant = None
        self.ocr = None
        self.completed = set()
        self.force_cleanup = force_cleanup
        self.last_task = None
        self.last_wait_notice = 0
        self.training_session = {'switches': [], 'qualified_switches': []}
        self.reward_ledger = RewardLedger(base.get('level_rewards'))
        self.stop_requested = False
        self.stop_reason = ''
        self.roster_filter_restored = True
        self.reward_report_path = ROOT/'diagnostics/level_rewards_latest.json'

    def reload_base(self, base):
        """Keep session switches authoritative when disk config is reloaded."""
        updated = copy.deepcopy(base)
        updated['background_input'] = self.plan['background_input']
        updated['pve_score_10000'] = self.plan['pve_score_10000']
        updated['pve_memory_win'] = self.plan['pve_memory_win']
        updated['custom_assessment'] = copy.deepcopy(self.plan['custom_assessment'])
        updated['victory_mode']='normal'
        updated['recovery'] = copy.deepcopy(self.plan['recovery'])
        updated.setdefault('navigation', {})['max_recovery_attempts'] = self.plan['recovery']['attempts'] if self.plan['recovery']['enabled'] else 0
        updated['_continuous_memory'] = True
        if self.has_orb:
            updated.update(pve_memory_win=False,pve_score_10000=False,animation_speed_enabled=False)
            updated['custom_assessment']['enabled']=False
        validate_config(updated)
        self.base = updated

    def configure_memory(self, quick, score):
        if self.has_orb:return
        self.plan['pve_memory_win'] = self.base['pve_memory_win'] = bool(quick)
        self.plan['pve_score_10000'] = self.base['pve_score_10000'] = bool(score)
        self.memory_worker.configure(quick, score)

    def save_reward_report(self):
        self.reward_report_path.parent.mkdir(parents=True,exist_ok=True)
        temporary=self.reward_report_path.with_suffix('.tmp')
        temporary.write_text(json.dumps(self.reward_ledger.report(),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        temporary.replace(self.reward_report_path)

    def audit_roster(self, stage):
        if self.controls.quit_requested:return False
        config=task_config(self.base,self.plan['tasks'][0],self.plan['fast'],self.plan['character_training'])
        config.pop('event_boss',None)
        assistant=DuelAssistant(config,dry_run=False,ocr=self.ocr)
        self.assistant=assistant;self.ocr=assistant.ocr
        assistant.hotkeys=self.controls;assistant.navigation_enabled=True
        assistant.training_session=self.training_session
        assistant.reward_ledger=self.reward_ledger
        audit=RosterAudit(self.reward_ledger,stage)
        assistant.roster_audit=audit
        assistant.request_home_entry('开始角色升级奖励统计')
        self.on_task(None,'扫描角色等级与升级奖励，请稍候；F9立即停止')
        paused_at=None
        try:
            while not self.controls.quit_requested and not audit.done:
                if self.controls.paused:
                    if paused_at is None:paused_at=time.monotonic()
                    self.on_status(assistant)
                    time.sleep(.2)
                    continue
                if paused_at is not None:
                    elapsed=time.monotonic()-paused_at
                    audit.changed_at+=elapsed; audit.started_at+=elapsed
                    paused_at=None
                assistant.process_once()
                self.on_status(assistant)
                time.sleep(config['timers']['poll_seconds'])
        finally:
            self.save_reward_report()
            self.roster_filter_restored=audit.restored_all
        return audit.done and audit.success

    def elapsed(self):
        return self.session_elapsed + (time.monotonic()-self.session_started if self.session_started else 0)

    def task_position(self):
        if self.pending_task is not None:
            return self.pending_task.copy()
        if self.orb_session is not None:
            return dict(index=self.current_index,task_duels=self.orb_session.duels_completed,task_cleanup=0,
                        task_elapsed=self.current_task_elapsed+time.monotonic()-self.current_task_started)
        a = self.assistant
        elapsed = self.current_task_elapsed
        if self.current_task_started:
            elapsed += time.monotonic() - self.current_task_started
        return dict(index=self.current_index, task_duels=int(a.duels_completed) if a else 0,
                    task_cleanup=int(a.cleanup_completed_duels) if a else 0, task_elapsed=elapsed)

    def check_limits(self):
        limits = self.plan['session_limits']
        if limits['duels'] and self.total_duels >= limits['duels']:
            self.stop_reason = f"已完成设定的 {limits['duels']} 场战斗"
        elif limits['minutes'] and self.elapsed() >= limits['minutes']*60:
            self.stop_reason = f"已达到设定的 {limits['minutes']} 分钟总耗时"
        if self.stop_reason:
            self.stop_requested = True

    def persist_session(self, finished=False, force=False):
        if not self.session_started:return
        now = time.monotonic()
        if not force and now-self._checkpoint_at < 2: return
        from session_tools import fingerprint
        if self.resume_state and not finished:return
        self.checkpoint.save(plan=self.plan, fingerprint=fingerprint(self.plan),
            **self.task_position(), suspended_task=self.suspended_task, next_after_cleanup=self.next_after_cleanup,
            earnings=self.metrics.snapshot(),
            between_tasks=(self.assistant is None and self.orb_session is None and self.pending_task is None
                           and self.suspended_task is None and self.next_after_cleanup is None),
            total_duels=self.total_duels, elapsed=self.elapsed(),
            completed=sorted(self.completed), training_session=self.training_session, finished=finished)
        self._checkpoint_at = now
        if finished or force or now-getattr(self,'_last_report',0)>15:
            self.metrics.save(ROOT,self.elapsed(),self.reward_ledger.summary())
            self._last_report=now

    def run(self):
        with live_session_lock(ROOT / ".live-session.lock"):
            self.controls.start()
            self.session_started = time.monotonic()
            if self.resume_state:
                saved = self.resume_state
                self.metrics=Earnings(saved)
                self.session_elapsed = saved['elapsed']
                self.total_duels = saved['total_duels']
                self.current_index = saved['index']
                self.suspended_task = copy.deepcopy(saved.get('suspended_task'))
                self.next_after_cleanup = saved.get('next_after_cleanup')
                self.completed = set(saved['completed'])
                self.training_session = copy.deepcopy(saved.get('training_session',self.training_session))
                self.force_cleanup = False
            try:
                if not self.resume_state:self.persist_session(force=True)
                from duel_settings import JOURNAL_NAME
                if (ROOT / JOURNAL_NAME).exists():
                    self.on_task(None,'正在恢复上一次玩家决斗设置…')
                    self._duel_settings_lease().recover()
                result = self._run_with_duel_settings()
                self.completed_naturally = bool(result and (not self.stop_requested or self.stop_reason) and not self.controls.quit_requested)
                return result
            finally:
                self.controls.quit_requested = True
                if self.assistant:
                    self.total_duels += max(0, self.assistant.duels_completed-self._observed_duels)
                    self._observed_duels = self.assistant.duels_completed
                self.persist_session(finished=self.completed_naturally, force=True)
                self.session_elapsed = self.elapsed()
                self.session_started = 0
                if not self.plan.get('scan_roster_on_start', True):
                    self.reward_ledger.phase='全角色扫描已关闭，统计不完整'
                elif not self.reward_ledger.end_complete:
                    self.reward_ledger.phase='已停止，未完成结束扫描'
                self.save_reward_report()
                summary=self.reward_ledger.summary()
                logging.info('升级奖励统计：预计本次获得%s钻石，剩余%s钻石；%s',
                             summary['earned_level_gems'],summary['remaining_level_gems'],summary['phase'])
                self.controls.quit_requested = True

    def _duel_settings_lease(self):
        from duel_settings import JOURNAL_NAME, SettingsLease
        from duel_settings_screen import DuelSettingsScreen
        return SettingsLease(ROOT / JOURNAL_NAME, DuelSettingsScreen.from_config(self.base,self.ocr),
                             lambda: self.controls.quit_requested or self.stop_requested)

    def _run_with_duel_settings(self):
        def execute():
            try:
                if not self.has_orb:
                    self.memory_worker.start(self.base, self.base['pve_memory_win'], self.base['pve_score_10000'],
                        self.memory_status, acquire_lock=False,
                        blocked=lambda:self.controls.paused or self.controls.quit_requested)
                return self._run()
            finally:
                # Stop other game input before attempting to restore the menu.
                self.memory_worker.stop()

        if not self.plan.get('duel_settings_preset',False):
            return execute()
        self.on_task(None,'正在记录玩家设置并切换临时决斗预设…')
        return self._duel_settings_lease().run(execute)

    def memory_status(self, message):
        logging.info('任务内存模式：%s', message)
        if message.startswith('独立PvE已停止：'):
            self.pause_detail = message
            self.controls.paused = True

    def _run(self):
        if self.controls.quit_requested:return False
        enabled=self.base.get('level_rewards',{}).get('enabled',False) and not self.has_orb
        if not self.plan.get('scan_roster_on_start', True):
            enabled=False
            self.reward_ledger.phase='已跳过全角色扫描'
            self.reward_ledger.warn('用户关闭全角色扫描，本轮不计算全角色可获得钻石；当前角色识别仍正常执行')
            logging.info('已跳过全角色开始和结束扫描，直接执行任务；全角色钻石统计不可用')
        resuming = bool(self.resume_state or getattr(self, 'resume_boss_duels', 0))
        if enabled and resuming:
            self.reward_ledger.warn('中断续跑未重新执行开始扫描，升级钻石统计不完整')
            self.reward_ledger.phase = '中断续跑，未重新扫描'
            logging.info('中断续跑：直接继续当前任务，不重复全角色开始扫描')
        if enabled and not resuming and not self.audit_roster('start'):
            if self.controls.quit_requested or self.controls.paused:return False
            if not self.roster_filter_restored:
                self.stop_reason='已停止：角色列表未能恢复全系列，请恢复筛选后重试'
                logging.error('无法确认角色列表已恢复全系列，停止任务以免漏选角色')
                return False
            logging.warning('开始扫描不完整，继续任务；升级钻石仅报告已确认记录')
        result=self._run_tasks()
        if enabled and result and not self.controls.quit_requested and not self.controls.paused:
            # The final audit uses its own assistant. Keep the queue position
            # intact for a manual stop or an interrupted end-of-run scan.
            active = self.assistant
            try:
                if not self.audit_roster('end'):
                    logging.warning('结束扫描不完整，升级钻石仅报告已确认记录')
            finally:
                self.assistant = active
        return result

    def _run_tasks(self):
        progress = ProgressStore(ROOT / self.base.get("progress_file", "progress.json"))
        if self.force_cleanup:
            progress.data["last_cleanup_at"] = None
        cursor = self.current_index if self.resume_state else 0
        if self.resume_state and (self.resume_state.get('between_tasks') or cursor in self.completed):
            # A cursor alone does not imply that a cooldown has expired.
            self.resume_state = None
        first_pass = True
        daily_rows={i for i,t in enumerate(self.plan['tasks']) if t['kind']=='orb'}
        if daily_rows:
            from orb_duel import day_key, daily
            schedule_day=day_key()
            if daily(ROOT).get('remaining')!=0:
                self.completed.difference_update(daily_rows)
        while not self.controls.quit_requested:
            if daily_rows and self.plan['loop'] and day_key()!=schedule_day:
                schedule_day=day_key()
                self.completed.difference_update(daily_rows)
                self.metrics.remaining=daily(ROOT).get('remaining')
            if len(self.completed)==len(self.plan['tasks']):
                if not daily_rows or not self.plan['loop']:return True
                self.check_limits()
                if self.stop_requested:return True
                if time.time()-self.last_wait_notice>=30:
                    self.on_task(None,'已暂停' if self.controls.paused else '今日宝珠已满 · 下次检查 13:00（北京时间）')
                    self.last_wait_notice=time.time()
                    self.persist_session()
                time.sleep(.5)
                continue
            self.check_limits()
            self.persist_session()
            if self.stop_requested:return True
            if self.controls.paused:
                self.on_task(None, "已暂停 · "+(self.pause_detail or "使用暂停 / 恢复按钮继续"))
                time.sleep(0.2)
                continue
            tasks = self.plan["tasks"]
            if cursor >= len(tasks):
                if not self.plan["loop"]:
                    return True
                cursor, first_pass = 0, False
                if self.resume_state and self.resume_state['index'] >= len(tasks):self.resume_state=None
            index = cursor
            cursor += 1
            task = tasks[index]
            now = time.time()
            saved = self.pending_task or self.resume_state
            resuming_task = saved is not None and saved['index'] == index
            inserted = self.suspended_task is not None or self.next_after_cleanup is not None
            if index in self.completed or (not resuming_task and not inserted and not task_due(task, progress.data, now)):
                if cursor >= len(tasks) and not first_pass:
                    if time.time() - self.last_wait_notice >= 1:
                        from session_tools import next_due_text
                        self.on_task(None, next_due_text(tasks, self.completed, progress.data, time.time()))
                        self.last_wait_notice = time.time()
                    time.sleep(0.5)
                continue
            self.last_task = task
            self.current_index = index
            verb = '继续' if resuming_task else '执行'
            self.on_task(index, f"{verb}第{index+1}项：{KINDS[task['kind']]}")
            logging.info("开始任务 %s：%s", index+1, task)
            config = task_config(self.base, task, self.plan["fast"], self.plan['character_training'])
            if task['kind']=='orb':
                from orb_duel import OrbSession
                self.assistant=None
                self.resume_state=None
                self.current_task_elapsed=saved['task_elapsed'] if resuming_task else 0
                self.current_task_started=time.monotonic()
                self.orb_session=OrbSession(ROOT,config,self,index)
                self.metrics.remaining=daily(ROOT).get('remaining')
                self.orb_session.duels_completed=saved['task_duels'] if resuming_task else 0
                self.persist_session(force=True)
                if daily(ROOT).get('remaining')==0:
                    self.metrics.remaining=0
                    self.on_task(index,'今日敬意宝珠已满，跳过匹配')
                elif not self.orb_session.run():
                    return bool(self.stop_requested)
                self.completed.add(index)
                self.orb_session=None
                self.current_task_started=self.current_task_elapsed=0
                self.current_index=cursor
                self._observed_duels=0
                self.persist_session(force=True)
                continue
            assistant = DuelAssistant(config, dry_run=False, ocr=self.ocr)
            assistant.metrics=self.metrics
            if task['kind'] == 'boss' and getattr(self, 'resume_boss_duels', 0):
                assistant.duels_completed = self.resume_boss_duels
                self.resume_boss_duels = 0
                if assistant.duels_completed >= task['duel_limit']:
                    assistant.task_yield_requested = True
                logging.info('恢复当前活动boss任务已结算%s场', assistant.duels_completed)
            self.current_task_elapsed = 0
            if resuming_task:
                assistant.duels_completed = saved['task_duels']
                assistant.cleanup_completed_duels = saved['task_cleanup']
                self.current_task_elapsed = saved['task_elapsed']
                if task['kind'] != 'cleanup' and assistant.duels_completed >= task['duel_limit']:
                    assistant.task_yield_requested = True
                self.resume_state = None
                self.pending_task = None
            self._observed_duels = assistant.duels_completed
            self.ocr = assistant.ocr
            self.assistant = assistant
            assistant.memory_feature_warning = getattr(self, 'memory_feature_warning', '')
            assistant.hotkeys = self.controls
            # Share the session's verified progress without losing a forced scan.
            assistant.progress = progress
            assistant.training_session = self.training_session
            assistant.reward_ledger = self.reward_ledger
            assistant.training_start_level = self.training_session.get('active_start_level')
            # Every task reads its current character afresh before entering.
            assistant.confirmed_character = None
            self.current_task_started = time.monotonic()
            started = self.current_task_started-self.current_task_elapsed
            self.persist_session(force=True)
            due_cleanup = None

            def status(a):
                nonlocal due_cleanup
                if getattr(a, 'memory_feature_warning', ''):
                    self.memory_feature_warning = a.memory_feature_warning
                    self.base['pve_memory_win'] = False
                    self.base['pve_score_10000'] = False
                delta = max(0, a.duels_completed-self._observed_duels)
                self.total_duels += delta
                self._observed_duels = a.duels_completed
                self.check_limits()
                self.persist_session(force=bool(delta))
                self.on_status(a)
                if self.stop_requested:
                    a.task_yield_requested=True
                if task["kind"] != "cleanup":
                    if task["duration_minutes"] and time.monotonic() - started >= task["duration_minutes"] * 60:
                        a.task_yield_requested = True
                    for j, candidate in enumerate(tasks):
                        if (candidate["kind"] == "cleanup" and j not in self.completed
                                and task_due(candidate, progress.data, time.time())):
                            if due_cleanup is None and not self.stop_requested:
                                self.on_task(index, '清理到期 · 本场结束后切换')
                            due_cleanup = j
                            a.task_yield_requested = True
                            break

            try:
                result = assistant._run(cleanup_once=task["kind"] == "cleanup", keep_paused=True, status_callback=status)
            finally:
                # Final scans and shutdown are outside this row's time budget.
                self.current_task_elapsed = time.monotonic() - started
                self.current_task_started = 0
            if self.controls.quit_requested:
                return False
            if not result:
                return False
            if assistant.global_training_complete is True:
                return True
            if assistant.training_finished and task["kind"] != "cleanup":
                self.completed.add(index)
                logging.info("第%s项的角色等级目标已完成", index+1)
            if self.stop_requested:
                # A boundary stop can also coincide with finishing a whole row.
                # Only retain the current position if there is still work left.
                if self.stop_reason:
                    return True
                if task['kind'] == 'cleanup':
                    if not assistant.cleanup_finished:
                        return True
                elif (index not in self.completed and assistant.duels_completed < task['duel_limit']
                      and (not task['duration_minutes'] or self.current_task_elapsed < task['duration_minutes']*60)):
                    return True
                due_cleanup = None
            if task['kind'] == 'cleanup' and self.suspended_task:
                self.pending_task = self.suspended_task
                self.suspended_task = None
                cursor = self.pending_task['index']
                logging.info('清理完成，返回第%s项，已结算%s场',cursor+1,self.pending_task['task_duels'])
            elif task['kind'] == 'cleanup' and self.next_after_cleanup is not None:
                cursor = self.next_after_cleanup
                self.next_after_cleanup = None
            elif due_cleanup is not None:
                position = self.task_position()
                duration = task['duration_minutes'] * 60
                if (index not in self.completed and position['task_duels'] < task['duel_limit']
                        and (not duration or position['task_elapsed'] < duration)
                        and task_due(task, progress.data, time.time())):
                    self.suspended_task = position
                    logging.info('暂存第%s项 %s/%s 场，先清路人',index+1,position['task_duels'],task['duel_limit'])
                else:
                    self.next_after_cleanup = cursor + int(cursor == due_cleanup)
                cursor = due_cleanup
            self.assistant = None
            self.current_index = cursor
            self.current_task_started = 0
            self.current_task_elapsed = 0
            self._observed_duels = 0
            self.persist_session(force=True)
        return False


def main():
    """Run the same queue as the GUI, with a reviewable training test report."""
    import argparse
    from datetime import datetime
    from duel_assist import load_config
    parser = argparse.ArgumentParser(description='DL助手任务列表与角色训练测试')
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--plan', type=Path, default=ROOT/'task_plan.json')
    parser.add_argument('--config', type=Path, default=ROOT/'config.json')
    parser.add_argument('--report', type=Path, default=ROOT/'diagnostics/global_training_report.json')
    parser.add_argument('--resume-test', action='store_true')
    parser.add_argument('--audit-only', action='store_true', help='只扫描角色升级奖励，不开始战斗')
    args = parser.parse_args()
    plan = load_plan(args.plan)
    base = load_config(args.config)
    if not args.live:
        for task in plan['tasks']:
            task_config(base, task, plan['fast'], plan['character_training'])
        print('全局训练配置和任务列表验证通过；--live 才实际执行')
        return 0
    args.report.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s', handlers=[
        logging.FileHandler(args.report.with_suffix('.log'), encoding='utf-8'), logging.StreamHandler()])
    runner = TaskRunner(base, plan, lambda a: status(a), lambda i, label: logging.info(label))
    previous = None
    if args.resume_test and args.report.exists():
        previous = json.loads(args.report.read_text(encoding='utf-8'))
        if previous['character_training'] != plan['character_training']:
            raise ValueError('恢复测试的全局参数与报告不一致')
        runner.training_session = previous['session']
    started = previous['started_at'] if previous else datetime.now().isoformat(timespec='seconds')
    last_write = 0
    def report(a=None, completed=False):
        data = {'started_at': started, 'updated_at': datetime.now().isoformat(timespec='seconds'),
                'character_training': plan['character_training'], 'session': runner.training_session,
                'completed': completed, 'paused': runner.controls.paused,
                'page': a.last_state.value if a else None,
                'character': a.confirmed_character if a else None,
                'levels': a.progress.data['levels'] if a else {},
                'reason': a.pause_reason if a else '',
                'level_rewards':runner.reward_ledger.summary(),
                'duels_in_task': a.duels_completed if a else 0}
        temporary = args.report.with_suffix('.tmp')
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        temporary.replace(args.report)
    def status(a):
        nonlocal last_write
        if time.monotonic()-last_write >= 3:
            report(a)
            last_write = time.monotonic()
    try:
        if args.audit_only:
            with live_session_lock(ROOT/'.live-session.lock'):
                runner.controls.start()
                result=runner.audit_roster('start')
                runner.save_reward_report()
                return 0 if result else 2
        result = runner.run()
        report(runner.assistant, completed=result)
        return 0 if result else 2
    finally:
        runner.controls.quit_requested = True


if __name__ == '__main__':
    raise SystemExit(main())
