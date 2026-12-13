"""Offline queue transitions with a simulated clock and no game or input hooks."""
import copy
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

import task_queue as queue
from duel_assist import load_config
from session_tools import Checkpoint, checkpoint_summary, readable_status


class QueueResumeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.checkpoint = Checkpoint(self.root)
        self.base = load_config(Path(queue.__file__).with_name('config.json'))
        self.base['progress_file'] = 'progress.json'
        self.plan = copy.deepcopy(queue.DEFAULT_PLAN)
        cleanup, blue, red = self.plan['tasks']
        red.update(duel_limit=5)
        blue.update(duel_limit=1)
        self.plan.update(loop=False, scan_roster_on_start=False, tasks=[red, cleanup, blue])
        self.visits = []
        self.now = 10000

    def simulate(self, steps, saved=None):
        """Steps contain a settlement count, elapsed seconds and optional exit mode."""
        clock = Mock()
        clock.time.side_effect = clock.monotonic.side_effect = lambda: self.now
        steps = list(steps)

        def create(config, **kwargs):
            kind = config['_pve_task_kind']
            a = Mock(duels_completed=0, cleanup_completed_duels=0, task_yield_requested=False,
                     global_training_complete=False, training_finished=False, cleanup_finished=False)
            def run(*, cleanup_once, status_callback, **options):
                self.assertEqual(cleanup_once, kind == 'cleanup')
                self.visits.append((kind, a.duels_completed, runner.current_task_elapsed))
                self.assertTrue(steps, self.visits)
                count, seconds, *modes = steps.pop(0)
                self.now += seconds
                a.duels_completed += count
                if cleanup_once:
                    a.cleanup_completed_duels += count
                    if 'quit' not in modes:
                        a.progress.data['last_cleanup_at'] = self.now
                        a.cleanup_finished = True
                if 'stop' in modes:
                    runner.stop_requested = True
                if 'blocked' in modes:
                    a.progress.data['red_gate_retry_at'] = self.now + 600
                status_callback(a)
                if 'quit' in modes:
                    a.hotkeys.quit_requested = True
                return True
            a._run.side_effect = run
            return a

        with patch.multiple(queue, ROOT=self.root, time=clock, DuelAssistant=create,
                            live_session_lock=lambda path: nullcontext()):
            runner = queue.TaskRunner(self.base, self.plan, Mock(), Mock())
            runner.controls.start = Mock()
            runner.memory_worker = Mock()
            runner.resume_state = saved
            runner.run()
            self.assertFalse(steps)
            return runner

    def test_cleanup_returns_to_original_quota_and_timer(self):
        self.plan['tasks'][0]['duration_minutes'] = 1
        runner = self.simulate([(2, 20), (1, 90), (3, 30), (1, 5)])
        self.assertEqual(self.visits, [('red', 0, 0), ('cleanup', 0, 0),
                                       ('red', 2, 20), ('blue', 0, 0)])
        self.assertEqual(runner.total_duels, 7)
        self.assertEqual(runner.elapsed(), 145)
        self.assertIsNone(self.checkpoint.load())

    def test_restart_inside_cleanup(self):
        self.simulate([(2, 20), (1, 10, 'quit')])
        saved = self.checkpoint.load()
        self.assertIn('刷红门 2/5', checkpoint_summary(saved))
        self.assertEqual(saved['task_cleanup'], 1)
        self.now += 300
        runner = self.simulate([(1, 10), (3, 30), (1, 5)], saved)
        self.assertEqual(self.visits[2:], [('cleanup', 1, 10), ('red', 2, 20), ('blue', 0, 0)])
        self.assertEqual(runner.total_duels, 8)
        self.assertEqual(runner.elapsed(), 75)

    def test_stop_at_cleanup_end_resumes_original_row(self):
        self.simulate([(2, 20), (1, 10, 'stop')])
        saved = self.checkpoint.load()
        self.assertEqual((saved['index'], saved['task_duels'], saved['task_elapsed']), (0, 2, 20))
        self.assertIsNone(saved['suspended_task'])

    def test_end_of_quota_skips_original_row_even_after_restart(self):
        self.simulate([(5, 20), (1, 5, 'quit')])
        saved = self.checkpoint.load()
        self.assertEqual(saved['next_after_cleanup'], 2)
        runner = self.simulate([(1, 10), (1, 5)], saved)
        self.assertEqual(self.visits[-1][0], 'blue')
        self.assertEqual(runner.total_duels, 8)

    def test_expired_or_blocked_row_does_not_restart(self):
        self.plan['tasks'][0]['duration_minutes'] = 1
        for first in [(2, 60), (2, 10, 'blocked')]:
            self.visits.clear()
            self.simulate([first, (1, 4), (1, 5)])
            self.assertEqual([x[0] for x in self.visits], ['red', 'cleanup', 'blue'])

    def test_old_checkpoint_and_manual_stop(self):
        self.plan['tasks'] = self.plan['tasks'][:1]
        self.simulate([(2, 20, 'stop')])
        saved = self.checkpoint.load()
        for key in ('suspended_task', 'next_after_cleanup'):
            saved.pop(key)
        self.checkpoint.save(**saved)
        runner = self.simulate([(3, 20)], self.checkpoint.load())
        self.assertEqual(self.visits[-1], ('red', 2, 20))
        self.assertEqual(runner.total_duels, 5)

    def test_boss_and_cleanup_before_interrupted_row(self):
        red, cleanup, _ = self.plan['tasks']
        red['kind'] = 'boss'
        self.plan['tasks'] = [cleanup, red]
        runner = self.simulate([(1, 5), (2, 1801), (1, 5), (3, 10)])
        self.assertEqual(self.visits[-1], ('boss', 2, 1801))
        self.assertEqual(runner.total_duels, 7)

    def test_global_limit_wins_over_pending_cleanup(self):
        self.plan['session_limits'] = dict(duels=2)
        runner = self.simulate([(2, 30)])
        self.assertTrue(runner.completed_naturally)
        self.assertIsNone(self.checkpoint.load())

    def test_corrupt_return_position_rejected(self):
        self.simulate([(2, 20), (1, 5, 'quit')])
        saved = self.checkpoint.load()
        for patch_data in [dict(index=1), dict(index=99), dict(task_elapsed=-1), dict(task_duels=5)]:
            corrupt = copy.deepcopy(saved)
            corrupt['suspended_task'].update(patch_data)
            self.checkpoint.save(**corrupt)
            self.assertIsNone(self.checkpoint.load())

    def test_readable_pause(self):
        self.assertIn('倍率', readable_status(True, 'unknown', 'reward_multiplier_unavailable'))
        self.assertIn('等级', readable_status(True, 'unknown', 'task_start_level_unreadable'))

    def test_between_rows_still_respects_cleanup_cooldown(self):
        self.simulate([(5, 20, 'stop')])
        saved = self.checkpoint.load()
        self.assertTrue(saved['between_tasks'])
        progress = queue.ProgressStore(self.root / 'progress.json')
        progress.data['last_cleanup_at'] = self.now
        progress.save()
        self.simulate([(1, 5)], saved)
        self.assertEqual(self.visits[-1][0], 'blue')

    def test_first_home_frame_preserves_resumed_cleanup_count(self):
        a = Mock(config={'cleanup': {'fixed_home': True}}, cleanup_active=False,
                 cleanup_once=True, cleanup_completed_duels=3, pending_wanderer=None)
        queue.DuelAssistant.cleanup_wanderers(a, None)
        self.assertEqual(a.cleanup_completed_duels, 3)
        a.cleanup_active = a.cleanup_once = False
        queue.DuelAssistant.cleanup_wanderers(a, None)
        self.assertEqual(a.cleanup_completed_duels, 0)
