"""Temporary, opt-in in-game settings. Never edit game files or memory."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

OPTIONS = {
    'camera': ('top', 'player'),
    'placement': ('auto', 'manual1', 'manual2'),
    'self_chain': ('off', 'on'),
    'activation_order': ('auto', 'manual'),
    'activation_prompt': ('auto', 'manual', 'toggle'),
    'card_icons': ('list', 'single'),
    'foil': ('all', 'own', 'none'),
    '3d': ('off', 'on'),
    'dialogue': ('off', 'on'),
    'taunts': ('on', 'off'),
    'dialogue_log': ('off', 'on'),
    'usernames': ('on', 'off'),
}
PRESET = {key: values[0] for key, values in OPTIONS.items()}
JOURNAL_NAME = 'duel_settings_restore.json'


class SettingsError(RuntimeError):
    pass


def check_values(values):
    if (not isinstance(values, dict) or set(values) != set(OPTIONS)
            or any(v not in OPTIONS[k] for k, v in values.items())):
        raise SettingsError('决斗设置未能完整核实，未更改游戏设置。')
    return dict(values)


class SettingsLease:
    """Snapshot first; retain the original until complete verified readback.

    The caller must own the existing game-session lock. No snapshot is silently
    replaced, including when an old run crashed between a click and readback.
    """
    def __init__(self, path, ui, cancelled=lambda:False):
        self.path = Path(path)
        self.ui = ui
        self.cancelled = cancelled

    def _save(self, value):
        if self.path.exists():
            raise SettingsError('上次决斗设置尚未恢复，不能覆盖原设置。')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix('.tmp')
        with temp.open('w', encoding='utf-8') as out:
            json.dump({'schema': 1, 'original': value}, out, ensure_ascii=False)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, self.path)

    def _original(self):
        try:
            doc = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(doc, dict) or doc.get('schema') != 1:
                raise ValueError()
            return check_values(doc.get('original'))
        except (TypeError, ValueError, OSError, SettingsError) as exc:
            raise SettingsError('决斗设置恢复记录不可读；请保留记录并手动检查。') from exc

    def _check_cancelled(self):
        if self.cancelled():
            raise SettingsError('任务已停止，不再应用脚本决斗预设。')

    def _set_profile(self, original, target, cancellable=False):
        def set_value(key, value):
            if cancellable:
                self._check_cancelled()
            self.ui.set_value(key, value)
        current = dict(original)
        # The game greys out the taunt switch with character dialogue off. It
        # still renders the saved raw value, so snapshot needs no temporary click.
        taunts_change = current['taunts'] != target['taunts']
        if taunts_change and current['dialogue'] == 'off':
            set_value('dialogue', 'on')
            current['dialogue'] = 'on'
        for key, value in target.items():
            if key == 'dialogue' or current[key] == value:
                continue
            set_value(key, value)
            current[key] = value
        if current['dialogue'] != target['dialogue']:
            set_value('dialogue', target['dialogue'])

    def recover(self):
        if not self.path.exists():
            return False
        original = self._original()
        try:
            self.ui.open()
            current = check_values(self.ui.read_all())
            self._set_profile(current, original)
            # Reopen, rather than treating the click or a transient highlight
            # as a save. Always finish outside the settings overlay.
            self.ui.reopen_and_check(original)
            self.ui.close()
        except Exception as exc:
            raise SettingsError('玩家原设置尚未恢复。请回到游戏主界面，再点击「恢复玩家决斗设置」。') from exc
        self.path.unlink()
        logging.info('玩家原决斗设置已逐项恢复并复核')
        return True

    def apply(self):
        if self.path.exists():
            raise SettingsError('请先恢复上次保存的玩家决斗设置。')
        opened = False
        self._check_cancelled()
        try:
            self.ui.open()
            opened = True
            original = check_values(self.ui.read_all())
            self._check_cancelled()
            if original == PRESET:
                self.ui.close()
                logging.info('当前决斗设置已与脚本预设一致，无需写入或恢复')
                return
            # Durable recovery record before the first mutating click.
            self._save(original)
            self._set_profile(original, PRESET, cancellable=True)
            self.ui.reopen_and_check(PRESET)
            self.ui.close()
            self._check_cancelled()
            logging.info('脚本决斗预设已应用并复核')
        except Exception:
            if self.path.exists():
                self.recover()
            elif opened:
                try:
                    self.ui.close()
                except Exception:
                    logging.warning('无法关闭游戏设置页；未更改设置', exc_info=True)
            raise

    def run(self, job):
        self.apply()
        try:
            return job()
        finally:
            self.recover()
