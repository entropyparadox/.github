import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import no_new_comments as nnc

BASE = 'const a = 1\n// keep the old order\nconst b = 2\n// shared\nconst c = 3\n// shared\nconst d = 4\n'
REWORDED = BASE.replace('// keep the old order\n', '')


def git(cwd, *args):
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *args], cwd=cwd, check=True, capture_output=True)


class Restore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.template = os.path.join(tmp.name, 'template')
        os.makedirs(os.path.join(cls.template, 'lib'))
        git(cls.template, 'init', '-q', '-b', 'main', '--template=')
        with open(os.path.join(cls.template, 'lib', 'a.mjs'), 'w', encoding='utf-8') as f:
            f.write(BASE)
        git(cls.template, 'add', '-A')
        git(cls.template, 'commit', '-qm', 'x')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = os.path.join(tmp.name, 'repo with space')
        shutil.copytree(self.template, self.repo)
        self.path = os.path.join(self.repo, 'lib', 'a.mjs')

    def write(self, text, path=None):
        with open(path or self.path, 'w', encoding='utf-8') as f:
            f.write(text)

    def commit(self, text):
        self.write(text)
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '--allow-empty', '-qm', 'x')

    def hook(self, tool, **ti):
        payload = {'tool_name': tool, 'tool_input': dict({'file_path': self.path}, **ti)}
        err = io.StringIO()
        with mock.patch.object(sys, 'stdin', io.StringIO(json.dumps(payload))), redirect_stderr(err):
            return nnc.cmd_hook([]), err.getvalue()

    def ci_blocks(self, new, base='origin/main'):
        self.commit(new)
        return bool(nnc.check_changes(nnc.parse_diff(nnc.git_diff(base, 'HEAD', cwd=self.repo))))

    def set_origin(self, default):
        git(self.repo, 'update-ref', 'refs/remotes/origin/main', 'HEAD')
        if default:
            git(self.repo, 'symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/main')

    def test_restoring_head_comment_passes(self):
        self.write(REWORDED)
        code, err = self.hook('Edit', old_string='const b = 2\n', new_string='// keep the old order\nconst b = 2\n')
        self.assertEqual((code, err), (0, ''))

    def test_restoring_base_branch_comment_after_commit_passes_and_ci_agrees(self):
        for default in (True, False):
            with self.subTest(origin_head=default):
                self.commit(BASE)
                self.set_origin(default)
                self.commit(BASE.replace('keep the old order', 'order matters here'))
                code, _ = self.hook('Edit', old_string='// order matters here', new_string='// keep the old order')
                self.assertEqual(code, 0)
                self.assertFalse(self.ci_blocks(BASE))

    def test_multiedit_and_write_restore_pass(self):
        self.write(REWORDED)
        code, _ = self.hook('MultiEdit', edits=[{'old_string': 'const b = 2\n', 'new_string': '// keep the old order\nconst b = 2\n'}])
        self.assertEqual(code, 0)
        self.assertEqual(self.hook('Write', content=BASE)[0], 0)

    def test_new_comment_is_blocked_and_ci_agrees(self):
        self.set_origin(True)
        new = BASE + '// brand new\n'
        self.assertEqual(self.hook('Write', content=new)[0], 2)
        self.assertTrue(self.ci_blocks(new))

    def test_changed_letter_is_blocked(self):
        self.write(REWORDED)
        code, _ = self.hook('Edit', old_string='const b = 2\n', new_string='// Keep the old order\nconst b = 2\n')
        self.assertEqual(code, 2)

    def test_extra_copy_is_blocked_and_ci_agrees(self):
        self.set_origin(True)
        new = BASE + '// shared\n'
        self.assertEqual(self.hook('Write', content=new)[0], 2)
        self.assertTrue(self.ci_blocks(new))

    def test_restore_up_to_old_count_passes(self):
        self.write(BASE.replace('// shared\nconst d', 'const d'))
        self.assertEqual(self.hook('Write', content=BASE)[0], 0)

    def test_comment_from_other_file_is_blocked(self):
        other = os.path.join(self.repo, 'lib', 'b.mjs')
        self.write('// lives elsewhere\nconst z = 1\n', other)
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '-qm', 'y')
        self.assertEqual(self.hook('Write', content=BASE + '// lives elsewhere\n')[0], 2)

    def test_mixed_edit_reports_only_the_new_comment(self):
        self.write(REWORDED)
        code, err = self.hook('Write', content=BASE + '// brand new\n')
        self.assertEqual(code, 2)
        self.assertIn('brand new', err)
        self.assertNotIn('keep the old order', err)

    def test_new_comment_beside_a_restored_one_on_the_same_line_is_blocked(self):
        self.commit('const a = f(/* old */ 1)\n')
        self.write('const a = f(1)\n')
        self.assertEqual(self.hook('Write', content='const a = f(/* new */ 1, /* old */ 2)\n')[0], 2)

    def test_outside_a_repository_is_blocked(self):
        with tempfile.TemporaryDirectory() as folder:
            self.path = os.path.join(folder, 'x.mjs')
            self.assertEqual(self.hook('Write', content='// new\nconst a = 1\n')[0], 2)

    def test_git_failure_keeps_the_block(self):
        self.write(REWORDED)
        with mock.patch.object(nnc.subprocess, 'run', side_effect=OSError):
            self.assertEqual(self.hook('Write', content=BASE)[0], 2)

    def test_git_runs_only_before_a_block(self):
        real = subprocess.run
        with mock.patch.object(nnc.subprocess, 'run', side_effect=real) as run:
            self.assertEqual(self.hook('Edit', old_string='const a = 1', new_string='const a = 9')[0], 0)
            self.assertEqual(run.call_count, 0)
            self.assertEqual(self.hook('Write', content=BASE + '// brand new\n')[0], 2)
            self.assertEqual(run.call_count, 1)


if __name__ == '__main__':
    unittest.main()
