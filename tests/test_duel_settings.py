import copy
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from duel_settings import OPTIONS, PRESET, SettingsError, SettingsLease


class FakeSettings:
    def __init__(self, state, path):
        self.values=dict(state)
        self.path=path
        self.calls=[]
        self.unavailable=False
        self.abort_after_write=None
        self.opened=False

    def open(self):
        if self.unavailable:
            raise RuntimeError('not in a safe menu')
        self.opened=True
        self.calls.append('open')

    def close(self):
        self.opened=False
        self.calls.append('close')

    def read_all(self):
        assert self.opened
        return dict(self.values)

    def set_value(self,key,value):
        assert self.opened and self.path.exists()
        if key=='taunts':
            assert self.values['dialogue']=='on'
        self.values[key]=value
        self.calls.append((key,value))
        if self.abort_after_write:
            callback,self.abort_after_write=self.abort_after_write,None
            callback()

    def reopen_and_check(self,settings):
        self.close()
        self.open()
        if self.values!=settings:
            raise AssertionError('wrong readback')


class DuelSettingsLeaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'recovery.json'
        self.human=dict(PRESET,camera='player',placement='manual2',self_chain='on',
                        activation_order='manual',activation_prompt='toggle',
                        card_icons='single',foil='own',dialogue='off',
                        taunts='off',dialogue_log='on',usernames='off',**{'3d':'on'})
        self.ui=FakeSettings(self.human,self.path)
        self.guard=SettingsLease(self.path,self.ui)

    def test_restores_player_not_default_after_completion(self):
        def job():
            self.assertEqual(PRESET,self.ui.values)
            self.assertTrue(self.path.exists())
            self.assertFalse(self.ui.opened)
            return 'done'
        self.assertEqual('done',self.guard.run(job))
        self.assertEqual(self.human,self.ui.values)
        self.assertFalse(self.path.exists())
        self.assertIn(('dialogue','on'),self.ui.calls)
        self.assertFalse(self.ui.opened)

    def test_stop_and_exception_each_restore(self):
        self.assertFalse(self.guard.run(lambda:False))
        def crash():
            raise RuntimeError('injured worker')
        with self.assertRaisesRegex(RuntimeError,'injured worker'):
            self.guard.run(crash)
        self.assertEqual(self.human,self.ui.values)
        self.assertFalse(self.path.exists())

    def test_partial_change_when_stop_requested_is_rolled_back(self):
        quitting=False
        def quit():
            nonlocal quitting
            quitting=True
        self.ui.abort_after_write=quit
        with self.assertRaisesRegex(SettingsError,'已停止'):
            SettingsLease(self.path,self.ui,lambda:quitting).run(lambda:self.fail('never play'))
        self.assertEqual(self.human,self.ui.values)
        self.assertFalse(self.path.exists())

    def test_cannot_restore_active_duel_remembers_then_recovers_exactly(self):
        def interrupted():
            self.ui.unavailable=True
            return False
        with self.assertRaisesRegex(SettingsError,'回到游戏主界面'):
            self.guard.run(interrupted)
        frozen=self.path.read_bytes()
        self.assertTrue(frozen)
        with self.assertRaises(SettingsError):
            self.guard.apply()
        self.assertEqual(frozen,self.path.read_bytes())
        self.ui.unavailable=False
        self.assertTrue(SettingsLease(self.path,self.ui).recover())
        self.assertEqual(self.human,self.ui.values)
        self.assertFalse(self.path.exists())

    def test_unknown_original_never_writes(self):
        del self.ui.values['placement']
        with self.assertRaises(SettingsError):
            self.guard.run(lambda:self.fail('never play'))
        self.assertFalse(self.path.exists())
        self.assertFalse(any(isinstance(x,tuple) for x in self.ui.calls))

    def test_matching_profile_makes_no_writes_and_no_recovery_file(self):
        self.ui.values=dict(PRESET)
        self.assertEqual(25,self.guard.run(lambda:25))
        self.assertFalse(self.path.exists())
        self.assertFalse(any(isinstance(x,tuple) for x in self.ui.calls))

    def test_no_taunts_change_leaves_hidden_setting_alone(self):
        self.ui.values=dict(self.human,taunts='on')
        self.guard.run(lambda:True)
        self.assertNotIn(('dialogue','on'),self.ui.calls)
        self.assertNotIn(('taunts','on'),self.ui.calls)


class TaskQueuePresetTests(unittest.TestCase):
    def test_default_off_and_plan_persists_strict_boolean(self):
        from task_queue import DEFAULT_PLAN, validate_plan
        plan=copy.deepcopy(DEFAULT_PLAN)
        self.assertIs(validate_plan(plan)['duel_settings_preset'],False)
        self.assertIs(validate_plan(dict(plan,duel_settings_preset=True))['duel_settings_preset'],True)
        with self.assertRaises(ValueError):
            validate_plan(dict(plan,duel_settings_preset='on'))

    def test_worker_wraps_whole_task_queue_and_stops_inputs_before_recovery(self):
        from task_queue import TaskRunner
        from unittest.mock import Mock, call
        queue=object.__new__(TaskRunner)
        queue.has_orb=True
        queue.controls=Mock()
        queue.on_task=Mock()
        trace=Mock()
        queue._run=trace.task
        queue.memory_worker=trace.input
        queue._duel_settings_lease=Mock()
        queue.plan={'duel_settings_preset':False}
        queue._run_with_duel_settings()
        self.assertEqual([call.task(), call.input.stop()],trace.mock_calls)
        queue._duel_settings_lease.assert_not_called()
        trace.reset_mock()
        def wrap(job):
            trace.applied()
            job()
            trace.restored()
        queue._duel_settings_lease.return_value.run.side_effect=wrap
        queue.plan={'duel_settings_preset':True}
        queue._run_with_duel_settings()
        self.assertEqual([call.applied(), call.task(), call.input.stop(), call.restored()],trace.mock_calls)


class SettingsNavigationTests(unittest.TestCase):
    def build(self,frames):
        from duel_settings_screen import DuelSettingsScreen
        ui=object.__new__(DuelSettingsScreen)
        seq=iter(frames)
        ui._grab=lambda:next(seq)
        ui._panel=lambda f:(f if f in ('general','duel') else None,{})
        ui._outer=lambda f:f if f in ('world','help','duel_lobby','pvp') else None
        ui.sleep=lambda delay:None
        clicks=[]
        ui._click=lambda x,y,name:clicks.append(name)
        return ui,clicks

    def test_slow_menu_never_repeats_an_old_coordinate_in_transition(self):
        ui,clicks=self.build(['world','world',None,'help','help','general','general','duel'])
        ui.open()
        self.assertEqual(['打开游戏帮助及设置','打开游戏设置','打开游戏「决斗」设置'],clicks)

    def test_close_ignores_stale_panel_frames(self):
        ui,clicks=self.build(['duel','duel','help','help','world'])
        ui.close()
        self.assertEqual(['关闭游戏设置','关闭游戏帮助页'],clicks)


@unittest.skipUnless(os.getenv('DUEL_SETTINGS_REFERENCE_DIR'),'screenshot reference directory not supplied')
class SettingsScreenshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.reader=OCRReader()

    def test_four_user_screenshots_match_all_twelve_target_values(self):
        from PIL import Image
        from duel_settings_screen import interpret_panel
        path=Path(os.environ['DUEL_SETTINGS_REFERENCE_DIR'])
        got={}
        for i in range(1,5):
            self.reader.begin_frame()
            with Image.open(path/f'ref{i}.png') as image:
                page,fields=interpret_panel(image,self.reader)
            self.assertEqual('duel',page)
            for field,value in fields.items():
                self.assertIn(value.value,OPTIONS[field])
                self.assertIn(field,PRESET)
                got[field]=value.value
        self.assertEqual(PRESET,got)

    def test_blank_canvas_and_wrong_tab_refused(self):
        from PIL import Image, ImageDraw
        from duel_settings_screen import interpret_panel
        self.assertEqual((None,{}),interpret_panel(Image.new('RGB',(449,778)),self.reader))
        path=Path(os.environ['DUEL_SETTINGS_REFERENCE_DIR'])
        with Image.open(path/'ref4.png') as source:
            bad=source.convert('RGB')
        # Remove the selected tab's identifying coloured fill; old checkmarks
        # and text below it remain and must never be used on an unknown page.
        area=(227,28,440,82)
        bad.paste((11,24,42),area)
        self.assertEqual((None,{}),interpret_panel(bad,self.reader))
