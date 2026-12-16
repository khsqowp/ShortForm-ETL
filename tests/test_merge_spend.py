import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import link_proposals as lp
import merge_drafts as md
from test_merge_drafts import ASYNC_A, ASYNC_B, PASTA_A, PASTA_B, FakeApi, MergeDraftsBase, set_proposal_status

DAY1 = '2026-12-16'
DAY2 = '2026-12-17'
MESSAGES = [{'role': 'system', 'content': 'x' * 300}, {'role': 'user', 'content': 'y' * 600}]


class TestPlanCall(unittest.TestCase):
    def test_clamps_max_tokens_so_reservation_fits_remaining_budget(self):
        for remaining in (0.02, 0.03, 0.05, 0.1):
            plan = md.plan_call(MESSAGES, remaining)
            self.assertIsNotNone(plan, remaining)
            tokens, reserved = plan
            self.assertLessEqual(reserved, remaining + 1e-12)
            self.assertLessEqual(tokens, md.MERGE_MAX_TOKENS)

    def test_large_budget_uses_the_normal_ceiling(self):
        tokens, _ = md.plan_call(MESSAGES, 1.0)
        self.assertEqual(tokens, md.MERGE_MAX_TOKENS)

    def test_budget_too_small_for_a_useful_answer_gives_none(self):
        self.assertIsNone(md.plan_call(MESSAGES, 0.0))
        self.assertIsNone(md.plan_call(MESSAGES, 0.0085))


class TestLedgerLive(MergeDraftsBase):
    def ledger_path(self):
        return self.vault / '.linkcollect' / 'merge_spend.json'

    def ledger(self):
        return json.loads(self.ledger_path().read_text(encoding='utf-8'))

    def test_provider_gets_the_clamped_max_tokens(self):
        api = FakeApi(cost=0.001)
        self.run_live(api, max_cost=0.03)
        fm = lp.read_proposals(self.base)[0][self.pasta_id][1]
        texts = [md.read_original(self.base, fm['a_note']), md.read_original(self.base, fm['b_note'])]
        expected, reserved = md.plan_call(md.build_messages(fm, texts), 0.03)
        self.assertEqual(api.payloads[0]['max_tokens'], expected)
        self.assertLess(expected, md.MERGE_MAX_TOKENS)
        self.assertLessEqual(reserved, 0.03)

    def test_ledger_records_real_cost_in_vault_root_outside_linkcollect(self):
        self.run_live(FakeApi(cost=0.002))
        self.assertTrue(self.ledger_path().is_file())
        self.assertFalse((self.base / '.linkcollect' / 'merge_spend.json').exists())
        day = self.ledger()['days'][DAY1]
        self.assertAlmostEqual(day['cost_usd'], 0.002)
        self.assertEqual((day['calls'], day['drafts']), (1, 1))

    def test_failed_calls_keep_their_reservation_until_usage_is_known(self):
        api = FakeApi(fail_times=99)
        counts, _ = self.run_live(api, max_cost=0.2)
        self.assertEqual(api.calls, md.MAX_ATTEMPTS)
        day = self.ledger()['days'][DAY1]
        self.assertGreater(day['cost_usd'], 0.07)  # two reservations of roughly 0.038 each
        self.assertEqual((day['calls'], day['drafts']), (2, 0))

    def test_daily_cost_cap_holds_across_runs_on_the_same_day(self):
        set_proposal_status(self.vault, ASYNC_A, ASYNC_B, 'approved')
        counts, _ = self.run_live(FakeApi(cost=0.03), max_drafts=1)
        self.assertEqual(counts['drafted'], 1)
        api = FakeApi(cost=0.03)
        counts, _ = self.run_live(api, max_drafts=5, daily_max_cost=0.035)
        self.assertEqual((api.calls, counts['stop']), (0, 'daily_cost'))
        self.assertEqual(len(self.draft_files()), 1)

    def test_daily_cap_resets_on_the_next_utc_day(self):
        set_proposal_status(self.vault, ASYNC_A, ASYNC_B, 'approved')
        self.run_live(FakeApi(cost=0.03), max_drafts=1)
        api = FakeApi(cost=0.03)
        counts, _ = self.run_live(api, max_drafts=5, daily_max_cost=0.035, today=DAY2)
        self.assertEqual((api.calls, counts['drafted']), (1, 1))
        self.assertIn(DAY2, self.ledger()['days'])

    def test_daily_draft_cap_stops_before_the_next_call(self):
        set_proposal_status(self.vault, ASYNC_A, ASYNC_B, 'approved')
        api = FakeApi(cost=0.001)
        counts, _ = self.run_live(api, max_drafts=5, daily_max_drafts=1)
        self.assertEqual((api.calls, counts['drafted'], counts['stop']), (1, 1, 'daily_drafts'))
        api = FakeApi(cost=0.001)
        counts, _ = self.run_live(api, max_drafts=5, daily_max_drafts=1)
        self.assertEqual((api.calls, counts['stop']), (0, 'daily_drafts'))

    def test_overshoot_on_a_truncated_reply_writes_no_draft_and_stops(self):
        set_proposal_status(self.vault, ASYNC_A, ASYNC_B, 'approved')
        api = FakeApi(cost=0.045, finish_reason='length')
        counts, _ = self.run_live(api, max_drafts=5, max_cost=0.2)
        self.assertEqual((api.calls, counts['drafted'], counts['stop']), (1, 0, 'overshoot'))
        self.assertEqual(self.draft_files(), [])
        self.assertAlmostEqual(self.ledger()['days'][DAY1]['cost_usd'], 0.045)

    def test_corrupt_ledger_refuses_to_spend(self):
        self.ledger_path().parent.mkdir(parents=True)
        self.ledger_path().write_text('{"days": [1]}', encoding='utf-8')
        api = FakeApi()
        with self.assertRaises(ValueError):
            self.run_live(api)
        self.assertEqual(api.calls, 0)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(md, '_live_provider', return_value=(FakeApi(), {})), \
                redirect_stdout(out), redirect_stderr(err):
            code = md.main(['--vault', str(self.vault), '--live'])
        self.assertEqual(code, 1)
        self.assertIn('unreadable', err.getvalue())

    def test_dry_run_never_creates_a_ledger(self):
        md.run_generate(str(self.vault), False, 3, 0.05)
        self.assertFalse(self.ledger_path().exists())

    def test_negative_daily_cap_is_refused_by_the_parser(self):
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            md.main(['--vault', str(self.vault), '--daily-max-cost', '-1'])

    def test_ledger_stays_valid_json_after_many_settles(self):
        set_proposal_status(self.vault, ASYNC_A, ASYNC_B, 'approved')
        self.run_live(FakeApi(cost=0.001), max_drafts=5)
        data = self.ledger()
        self.assertEqual(set(data), {'version', 'days'})
        self.assertEqual(data['days'][DAY1]['drafts'], 2)


if __name__ == '__main__':
    unittest.main()
