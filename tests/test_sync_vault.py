import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'sync_vault.sh'

# One log line per rsync call; output mimics rsync --stats counts only.
FAKE_RSYNC = (
    '#!/bin/bash\n'
    'printf "%s " "$@" >> "$FAKE_RSYNC_LOG"\n'
    'printf "\\n" >> "$FAKE_RSYNC_LOG"\n'
    'echo "Number of regular files transferred: 2"\n'
    'echo "Number of deleted files: 0"\n'
)


class TestSyncVault(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.bin = self.tmp / 'bin'
        self.bin.mkdir()
        (self.bin / 'rsync').write_text(FAKE_RSYNC, encoding='utf-8')
        (self.bin / 'rsync').chmod(0o755)
        self.log = self.tmp / 'rsync.log'
        self.vault = self.tmp / 'vault'
        (self.vault / 'LinkCollect' / 'curated').mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def run_script(self, *args, script=SCRIPT):
        env = {'PATH': str(self.bin) + os.pathsep + os.environ.get('PATH', ''),
               'FAKE_RSYNC_LOG': str(self.log), 'HOME': os.environ.get('HOME', '')}
        return subprocess.run(['bash', str(script)] + list(args), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)

    def invocations(self):
        if not self.log.exists():
            return []
        return [line.split() for line in self.log.read_text(encoding='utf-8').splitlines() if line.strip()]

    def test_bash_syntax_is_valid(self):
        self.assertEqual(subprocess.run(['bash', '-n', str(SCRIPT)]).returncode, 0)

    def test_requires_vault_argument(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 2)
        self.assertIn('usage: sync_vault.sh', result.stderr)
        self.assertEqual(self.invocations(), [])

    def test_refuses_path_under_code_tree_without_touching_disk(self):
        result = self.run_script('/Users/user/CODE/does-not-exist')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('refusing a vault under /Users/user/CODE', result.stderr)
        self.assertEqual(self.invocations(), [])

    def test_refuses_vault_inside_this_repository(self):
        repo = self.tmp / 'repo'
        (repo / 'scripts').mkdir(parents=True)
        (repo / 'vault' / 'LinkCollect').mkdir(parents=True)
        subprocess.run(['git', 'init', '-q', str(repo)], check=True)
        copied = repo / 'scripts' / 'sync_vault.sh'
        shutil.copy(str(SCRIPT), str(copied))
        result = self.run_script(str(repo / 'vault'), script=copied)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('inside this repository', result.stderr)
        self.assertEqual(self.invocations(), [])

    def test_refuses_missing_linkcollect_folder(self):
        empty = self.tmp / 'empty-vault'
        empty.mkdir()
        result = self.run_script(str(empty))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('no LinkCollect/ folder', result.stderr)

    def test_dry_run_flags_and_direction_rules(self):
        result = self.run_script('--dry-run', str(self.vault))
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.invocations()
        self.assertEqual(len(calls), 4)
        for call in calls:
            self.assertIn('--dry-run', call)
            self.assertIn('BatchMode=yes', call)
        generated, linkcollect, curated_push, curated_pull = calls
        self.assertIn('--delete', generated)
        self.assertIn('oracleserver:/home/opc/My_Archive/linkcollect-vault/LinkCollect/generated/', generated)
        self.assertIn('--delete', linkcollect)
        self.assertIn('oracleserver:/home/opc/My_Archive/linkcollect-vault/LinkCollect/.linkcollect/', linkcollect)
        for call in (curated_push, curated_pull):
            self.assertIn('-u', call)
            self.assertNotIn('--delete', call)
        self.assertEqual(curated_push[-1], 'oracleserver:/home/opc/My_Archive/linkcollect-vault/LinkCollect/curated/')
        self.assertEqual(curated_pull[-2], 'oracleserver:/home/opc/My_Archive/linkcollect-vault/LinkCollect/curated/')
        self.assertIn('dry-run: nothing was written', result.stdout)

    def test_real_run_passes_no_dry_run_flag_and_prints_counts_only(self):
        result = self.run_script(str(self.vault))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.invocations()), 4)
        for call in self.invocations():
            self.assertNotIn('--dry-run', call)
        self.assertIn('Number of regular files transferred: 2', result.stdout)
        self.assertIn('sync complete', result.stdout)

    def test_rsync_failure_stops_the_run(self):
        (self.bin / 'rsync').write_text('#!/bin/bash\necho "boom" >&2\nexit 23\n', encoding='utf-8')
        result = self.run_script(str(self.vault))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('rsync failed: pull generated/', result.stderr)


if __name__ == '__main__':
    unittest.main()
