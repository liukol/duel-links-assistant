"""Opt-in manual PvE assistance; never generates mouse or keyboard input."""
import logging
import re
import threading
import time
from contextlib import nullcontext

from duel_assist import (ROOT, GameWindow, ScreenGrabber, OCRReader, ScreenState,
                         classify_text, find_game_window, live_session_lock)
from pve_memory import PveWinSession, DuelMemory, EngineNotReady
from game_vision import crop


class ManualPveState:
    def __init__(self):
        self.session = PveWinSession()
        self.kind = None
        self.ready_at = 0
        self.samples = 0

    def observe(self, state, text, now):
        compact = ''.join(text.split())
        # Loading tips describe unrelated modes; they are not current-screen
        # evidence and must not revoke a previously verified NPC entry.
        if re.match(r'^(?:\[提示\]|【提示】|\[TIPS\])', compact, re.I):
            return False
        if any(word in compact.upper() for word in ('PVP', '排名决斗', '决斗房间', '好友决斗', '休闲决斗', '匹配中')):
            self.kind = None
            self.session.reset()
            self.samples = 0
            return False
        if state == ScreenState.DUEL_READY:
            # Require visible NPC level or raid context, not merely a button.
            if any(word in compact.upper() for word in ('RAID', '副本头目')):
                self.kind = 'boss'
            elif re.search(r'等级[:：]?\d{1,2}', compact) and '自动决斗' in compact:
                self.kind = 'cleanup'
            self.ready_at = now
            self.samples = 0
            return False
        if state == ScreenState.RESULT:
            result = self.session.finish('你赢了' in compact)
            if result:
                logging.info('独立PvE结果：%s', result['status'])
            self.kind = None
            self.samples = 0
            return False
        battle_hud = ('决斗记录' in compact and
                      (('回合' in compact and '步骤' in compact) or 'LP' in compact.upper()))
        if (state == ScreenState.DUEL_RUNNING or (state == ScreenState.UNKNOWN and battle_hud)) and self.kind and now-self.ready_at < 600:
            self.samples += 1
            if self.samples >= 2:
                if not self.session.armed_kind:
                    self.session.arm(self.kind, now)
                return True
        elif state not in (ScreenState.UNKNOWN, ScreenState.DUEL_RUNNING, ScreenState.DIALOG):
            self.kind = None
            self.session.reset()
            self.samples = 0
        return False


class IdlePve:
    def __init__(self):
        self.thread = None
        self.cancel = threading.Event()
        self.settings_lock = threading.Lock()
        self.features = (False, False)
        self.victory_mode="normal"
        self.manual_mode=True
        self.last_assessment_snapshot=None
        from assessment_custom import default_profile
        self.assessment_profile=default_profile()
        self.blocked = lambda: False

    def get_assessment_snapshot(self):
        import copy
        with self.settings_lock:return copy.deepcopy(self.last_assessment_snapshot)

    def configure(self, quick, score):
        # Returning from an OFF toggle guarantees any in-flight write ended.
        with self.settings_lock:
            self.features = (bool(quick), bool(score))

    def configure_victory(self,mode):
        if mode not in ('normal','comeback'):raise ValueError('胜利方式无效')
        with self.settings_lock:self.victory_mode=mode

    def configure_assessment(self,profile):
        from assessment_custom import validate_profile
        profile=validate_profile(profile)
        with self.settings_lock:self.assessment_profile=profile

    def tick(self, memory):
        with self.settings_lock:
            quick, score = self.features
            custom=self.assessment_profile['enabled']
            if self.cancel.is_set() or self.blocked() or not (quick or score or custom):
                memory.reset_victory_state()
                return None
            memory.assessment_profile=self.assessment_profile
            mode=self.victory_mode if quick and self.manual_mode else 'normal'
            if memory.victory_mode!=mode:memory.reset_victory_state()
            memory.victory_mode=mode
            return memory.apply_features(quick=quick, score=score or custom)

    def stop(self):
        self.cancel.set()
        if self.thread:
            self.thread.join(timeout=8)
        return not self.thread or not self.thread.is_alive()

    def start(self, config, quick, score, on_status, *, acquire_lock=True, blocked=None):
        if not self.stop():
            raise RuntimeError('独立PvE仍在结束，请稍后重试')
        from assessment_custom import default_profile
        self.configure_assessment(config.get('custom_assessment',default_profile()))
        self.manual_mode=bool(acquire_lock)
        self.configure_victory(config.get('victory_mode','normal') if self.manual_mode else 'normal')
        if acquire_lock and not (quick or score or self.assessment_profile['enabled']):
            raise ValueError('请先开启PvE战斗辅助或自定义结算')
        self.cancel.clear()
        self.configure(quick, score)
        self.blocked = blocked or (lambda: False)
        self.thread = threading.Thread(target=self.run, args=(config, score, on_status, acquire_lock), daemon=True)
        self.thread.start()

    def run(self, config, score, on_status, acquire_lock=True):
        memory=None
        try:
            with (live_session_lock(ROOT/'.live-session.lock') if acquire_lock else nullcontext()):
                hwnd = find_game_window(config['window']['title_contains'])
                if hwnd is None:
                    raise RuntimeError('未找到唯一游戏窗口')
                memory = DuelMemory(hwnd)
                last_token = None
                captured_token=None
                on_status('持续内存模式已开启：秒杀与高分开关即时生效')
                logging.info('持续内存模式开启：不依赖OCR；每0.3秒核对当前战斗')
                while not self.cancel.is_set():
                    try:
                        result = self.tick(memory)
                        if result and result['status'] in ('written','preparing_comeback'):
                            captured_token=None
                        if result and result['status']=='finishing' and result['token']!=captured_token:
                            try:
                                from assessment_custom import save_snapshot
                                snapshot=memory.read_assessment()
                                if snapshot:
                                    with self.settings_lock:self.last_assessment_snapshot=snapshot
                                    path=ROOT/'diagnostics/last_assessment_snapshot.json';path.parent.mkdir(exist_ok=True)
                                    save_snapshot(path,snapshot);captured_token=result['token']
                            except Exception as exc:logging.debug('结算统计快照暂不可读：%s',exc)
                        if result and result['status']=='preparing_comeback':
                            if result.get('own_first') is True:
                                on_status('逆转试验：己方先攻，HP1并空过；等对方回合清零')
                            elif result.get('own_first') is False:
                                on_status('逆转试验：对方先攻，其回合己方HP1；等己方回合清零')
                            else:
                                on_status('逆转试验：等待先后手及主要阶段确认')
                        if result and result['status'] == 'written' and result['token'] != last_token:
                            last_token = result['token']
                            logging.info('持续内存模式：本场已写入；秒杀=%s，高分=%s', *self.features)
                            on_status('持续写入当前战斗；关闭对应开关即停止')
                    except EngineNotReady:
                        pass  # Invalid/loading snapshots never get written.
                    self.cancel.wait(.3)
        except Exception as error:
            logging.exception('独立PvE已停止')
            on_status('独立PvE已停止：'+str(error))
        finally:
            try:
                if memory:memory.reset_victory_state()
            except Exception:logging.exception('恢复原自动出牌状态失败')
            self.cancel.set()
