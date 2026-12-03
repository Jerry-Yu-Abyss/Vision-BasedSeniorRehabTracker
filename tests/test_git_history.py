import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from devworkbench.git_history import layout_history, read_history


@unittest.skipUnless(shutil.which('git'), 'Git is required')
class GitHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='git graph 測試 ')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = {**os.environ, 'GIT_AUTHOR_NAME': 'Test', 'GIT_AUTHOR_EMAIL': 'test@example.invalid',
                    'GIT_COMMITTER_NAME': 'Test', 'GIT_COMMITTER_EMAIL': 'test@example.invalid',
                    'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
        self.git('init', '-b', 'master')
        self.git('commit', '--allow-empty', '-m', '初始提交')

    def git(self, *args):
        return subprocess.run(['git', *args], cwd=self.root, env=self.env, check=True,
                              capture_output=True, text=True, encoding='utf-8').stdout.strip()

    def test_real_merge_retains_both_parents_and_separate_lanes(self):
        self.git('switch', '-c', 'feature/10-test')
        self.git('commit', '--allow-empty', '-m', '分支修改\n\n完整說明')
        feature = self.git('rev-parse', 'HEAD')
        self.git('switch', 'master')
        self.git('commit', '--allow-empty', '-m', '主線修改')
        main = self.git('rev-parse', 'HEAD')
        self.git('merge', '--no-ff', 'feature/10-test', '-m', '合併測試')
        data = read_history(self.root)
        rows = layout_history(data['commits'])
        self.assertEqual(rows[0]['parents'], [main, feature])
        self.assertTrue(any('HEAD -> master' in r for r in rows[0]['refs']))
        by_sha = {r['sha']: r for r in rows}
        self.assertNotEqual(by_sha[main]['lane'], by_sha[feature]['lane'])
        for row in rows:
            for parent in row['parents']:
                self.assertGreater(by_sha[parent]['row'], row['row'])
        self.assertIn('完整說明', by_sha[feature]['message'])

    def test_unmerged_branch_and_truncation_are_preserved(self):
        self.git('branch', 'feature/11-other')
        self.git('commit', '--allow-empty', '-m', 'main')
        self.git('switch', 'feature/11-other')
        self.git('commit', '--allow-empty', '-m', 'other')
        rows = layout_history(read_history(self.root)['commits'])
        self.assertEqual(len(rows), 3)
        self.assertNotEqual(rows[0]['lane'], rows[1]['lane'])
        data = read_history(self.root, limit=1)
        self.assertTrue(data['possibly_truncated'])
        self.assertTrue(data['commits'][0]['parents'])

    def test_failed_fetch_keeps_readable_local_graph_without_checkout(self):
        before = self.git('rev-parse', 'HEAD')
        data = read_history(self.root, fetch=True)
        self.assertIsNotNone(data['warning'])
        self.assertFalse(data['fetched'])
        self.assertEqual(data['commits'][0]['sha'], before)
        self.assertEqual(self.git('rev-parse', 'HEAD'), before)
        self.assertEqual(self.git('branch', '--show-current'), 'master')

    def test_successful_fetch_updates_tracking_refs_without_touching_worktree(self):
        remote = self.root / 'remote'
        remote.mkdir()
        subprocess.run(['git', 'init', '--bare', str(remote)], check=True, capture_output=True)
        self.git('remote', 'add', 'origin', str(remote))
        self.git('push', 'origin', 'master')
        work = self.root / 'local.txt'
        work.write_text('尚未提交', encoding='utf-8')
        data = read_history(self.root, fetch=True)
        self.assertTrue(data['fetched'])
        self.assertTrue(any('origin/master' in r for r in data['commits'][0]['refs']))
        self.assertEqual(work.read_text(encoding='utf-8'), '尚未提交')

    def test_non_repository_and_invalid_limit_are_explicit_errors(self):
        with self.assertRaises(ValueError):
            read_history(self.root, limit=0)
        with tempfile.TemporaryDirectory() as other, self.assertRaises(ValueError):
            read_history(Path(other))
