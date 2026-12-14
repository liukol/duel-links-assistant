"""Offline tests: temporary plans, recorded OCR text and diagnostic fixtures."""
import copy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

from PIL import Image
import task_queue as queue
import orb_duel
from export_diagnostics import export


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_preserve_and_restore_corrupt_file(self):
        path = self.root/'plan.json'
        good = copy.deepcopy(queue.DEFAULT_PLAN)
        queue.save_plan(path, good)
        path.write_bytes(b'{broken')
        with self.assertRaisesRegex(queue.PlanReadError, 'JSON'):
            queue.read_saved_plan(path)
        self.assertEqual(path.read_bytes(), b'{broken')
        recovery = queue.recoverable_plan(path)
        self.assertEqual(recovery['tasks'][0]['kind'], 'cleanup')
        kept = queue.restore_plan(path, recovery)
        self.assertEqual(kept.read_bytes(), b'{broken')
        self.assertEqual(queue.read_saved_plan(path), recovery)

    def test_bad_rows_and_invalid_save(self):
        path = self.root/'plan.json'
        good = copy.deepcopy(queue.DEFAULT_PLAN)
        queue.save_plan(path, good)
        before = path.read_bytes()
        with self.assertRaisesRegex(ValueError, '第 1 项'):
            queue.save_plan(path, dict(good, tasks=[None]))
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(queue.plan_backup(path).read_bytes(), before)
        path.write_text('{"loop":true,"fast":true,"tasks":[null]}', encoding='utf-8')
        with self.assertRaisesRegex(queue.PlanReadError, '第 1 项'):
            queue.read_saved_plan(path)

    def test_gui_decline_keeps_original_and_accept_does_not_autostart(self):
        import sys
        import gui
        path = self.root/'task_plan.json'
        path.write_bytes(b'{broken')
        def build(root, config, autostart, cleanup, boss, idle):
            queue.read_saved_plan(path)
            self.assertFalse(autostart)
            self.assertFalse(idle)
        with patch.object(sys, 'argv', ['gui.py','--autostart','--idle-pve']), \
             patch.object(gui, 'ROOT', self.root), patch.object(gui.tk, 'Tk'), \
             patch.object(gui, 'AssistantUI', side_effect=build) as ui, \
             patch.object(gui.messagebox, 'askyesno', side_effect=[False, True]):
            gui.main()
            self.assertEqual(path.read_bytes(), b'{broken')
            self.assertEqual(ui.call_count, 1)
            gui.main()
            self.assertEqual(ui.call_count, 3)
        self.assertEqual(queue.read_saved_plan(path)['tasks'][0]['kind'], 'cleanup')
        self.assertEqual(next(self.root.glob('*.damaged')).read_bytes(), b'{broken')

    def test_maintenance_saves_once_and_does_not_advance(self):
        runner = Mock(controls=SimpleNamespace(paused=False, quit_requested=False))
        session = orb_duel.OrbSession(self.root, {}, runner, 2)
        session.stage = 'match'
        session.duels_completed = 3
        frame = Image.new('RGB',(1626,971))
        reader = Mock()
        reader.recognize.return_value = [('游戏正在维护，请稍后重试',.99)]
        self.assertTrue(session.pause_for_maintenance(frame, reader))
        self.assertTrue(runner.controls.paused)
        self.assertEqual(runner.pause_detail, 'game_maintenance')
        runner.persist_session.assert_called_once_with(force=True)
        runner.controls.paused = False
        self.assertTrue(session.pause_for_maintenance(frame, reader))
        runner.persist_session.assert_called_once()
        self.assertEqual((session.stage, session.duels_completed), ('match',3))
        reader.recognize.return_value = [('通知 维护/更新 问题',.99)]
        reader.text.return_value = '通知 维护/更新 问题'
        self.assertFalse(session.pause_for_maintenance(frame, reader))
        self.assertEqual(runner.pause_detail, '')

    def test_run_never_steps_or_clicks_in_maintenance(self):
        runner = Mock(controls=SimpleNamespace(paused=False,quit_requested=False),stop_requested=False)
        runner.ocr.recognize.return_value = [('维护信息',.99)]
        runner.ocr.text.return_value = '维护信息 游戏无法访问'
        runner.persist_session.side_effect = lambda **_: setattr(runner.controls, 'quit_requested', True)
        session = orb_duel.OrbSession(self.root, {'window': {'title_contains':'DUEL LINKS'}},runner,0)
        session.step=Mock(side_effect=AssertionError('step during maintenance'))
        with patch('duel_assist.find_game_window',return_value=1), patch('duel_assist.GameWindow'), \
             patch('duel_assist.InputController') as controller, patch('duel_assist.ScreenGrabber') as grab:
            grab.return_value.grab.return_value = Image.new('RGB',(1626,971))
            self.assertFalse(session.run())
        session.step.assert_not_called()
        controller.return_value.click.assert_not_called()
        controller.return_value.scroll.assert_not_called()

    def test_export_follows_marker_across_rotation_and_requires_opt_in(self):
        folder = self.root/'diagnostics'
        folder.mkdir()
        shot='20261214_152000_000000_game_maintenance.png'
        unrelated='20261213_070000_000000_unknown_state.png'
        for name in (shot, unrelated):
            (folder/name).write_bytes(b'png fixture')
        (folder/'gui.log').write_text('15:20:03 结算\n',encoding='utf-8')
        (folder/'gui.log.1').write_text(
            'old-run\n15:20:00 DL_DIAGNOSTIC_SESSION_START\n'
            f'15:20:01 password=test-secret\n15:20:02 诊断截图: diagnostics/{shot}\n',encoding='utf-8')
        (folder/'gui.log.2').write_text('older-run\n',encoding='utf-8')
        with ZipFile(export(self.root)) as z:
            self.assertIn('gui.log.1',z.namelist())
            self.assertNotIn('gui.log.2',z.namelist())
            self.assertNotIn('old-run',z.read('gui.log.1').decode())
            self.assertNotIn('test-secret',z.read('gui.log.1').decode())
            self.assertFalse(any(n.startswith('screenshots/') for n in z.namelist()))
        with ZipFile(export(self.root,screenshots=True)) as z:
            self.assertIn('screenshots/'+shot,z.namelist())
            self.assertNotIn('screenshots/'+unrelated,z.namelist())
