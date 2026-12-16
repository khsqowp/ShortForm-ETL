import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
UNIT_DIR = REPO / 'scripts' / 'systemd'
SERVICE = UNIT_DIR / 'linkcollect-vault.service'
TIMER = UNIT_DIR / 'linkcollect-vault.timer'
ENV_VARS = {'LINKCOLLECT_PYTHON', 'LINKCOLLECT_REPO_DIR', 'LINKCOLLECT_DB_PATH', 'LINKCOLLECT_VAULT_DIR'}
FORBIDDEN = ('--live', 'merge_drafts', '--accept', '--apply')


def parse_unit(text):
    """Minimal systemd unit parser: {section: [(key, value), ...]}. Repeated keys are kept in order."""
    sections, current = {}, None
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith(('#', ';')):
            continue
        if line.startswith('[') and line.endswith(']'):
            current = line[1:-1]
            sections.setdefault(current, [])
            continue
        if current is None or '=' not in line:
            raise ValueError('line {} is not a section or key=value: {!r}'.format(number, raw))
        key, _, value = line.partition('=')
        sections[current].append((key.strip(), value.strip()))
    return sections


class UnitFiles(unittest.TestCase):
    def setUp(self):
        self.service_text = SERVICE.read_text(encoding='utf-8')
        self.timer_text = TIMER.read_text(encoding='utf-8')
        self.service = parse_unit(self.service_text)
        self.timer = parse_unit(self.timer_text)

    def entries(self, units, section, key):
        return [value for name, value in units.get(section, []) if name == key]

    def test_both_units_parse_into_expected_sections(self):
        self.assertEqual(set(self.service), {'Unit', 'Service'})
        self.assertEqual(set(self.timer), {'Unit', 'Timer', 'Install'})

    def test_service_is_oneshot_and_reads_its_paths_from_an_env_file(self):
        self.assertEqual(self.entries(self.service, 'Service', 'Type'), ['oneshot'])
        self.assertEqual(self.entries(self.service, 'Service', 'EnvironmentFile'),
                         ['%h/.config/linkcollect/vault.env'])

    def test_exec_starts_run_only_export_then_link_proposals_at_min_score_0_3(self):
        execs = self.entries(self.service, 'Service', 'ExecStart')
        self.assertEqual(len(execs), 2)
        self.assertRegex(execs[0], r'^/bin/sh -c \'exec "\$LINKCOLLECT_PYTHON" "\$LINKCOLLECT_REPO_DIR/obsidian_export\.py" ')
        self.assertRegex(execs[1], r'^/bin/sh -c \'exec "\$LINKCOLLECT_PYTHON" "\$LINKCOLLECT_REPO_DIR/link_proposals\.py" ')
        self.assertIn('--min-score 0.3', execs[1])
        for script in ('obsidian_export.py', 'link_proposals.py'):
            self.assertTrue((REPO / script).is_file(), script)

    def test_unit_files_never_mention_live_merge_or_accept_or_apply(self):
        for text in (self.service_text, self.timer_text):
            for word in FORBIDDEN:
                self.assertNotIn(word, text)

    def test_only_documented_environment_variables_are_referenced(self):
        used = set(re.findall(r'\$\{?(LINKCOLLECT_[A-Z_]+)\}?', self.service_text))
        self.assertEqual(used, ENV_VARS)

    def test_timer_is_daily_persistent_and_targets_the_service(self):
        self.assertTrue(re.fullmatch(r'\*-\*-\* \d{2}:\d{2}:\d{2}', self.entries(self.timer, 'Timer', 'OnCalendar')[0]))
        self.assertEqual(self.entries(self.timer, 'Timer', 'Persistent'), ['true'])
        self.assertEqual(self.entries(self.timer, 'Timer', 'Unit'), ['linkcollect-vault.service'])
        self.assertEqual(self.entries(self.timer, 'Install', 'WantedBy'), ['timers.target'])

    def test_parser_rejects_a_malformed_line(self):
        with self.assertRaises(ValueError):
            parse_unit('[Service]\nthis is not a setting\n')


if __name__ == '__main__':
    unittest.main()
