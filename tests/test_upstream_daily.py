"""Contract tests for the exact upstream daily-only entry used in production."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import ledger
import mailer
from worker import api, clean

class UpstreamDailyTests(unittest.TestCase):
    def setUp(self):
        api._start_budget()

    def invoke(self, replies):
        with patch.object(api, 'post', side_effect=replies) as post, patch.object(api.time, 'sleep'):
            code, out = api.run_auto({}, api.DEFAULT_ENDPOINT)
        for call in post.call_args_list:
            self.assertIn(call.args[0], [api.DEFAULT_ENDPOINT + '/v2/billing/meter/checkin-activity-status',
                                       api.DEFAULT_ENDPOINT + '/v2/billing/meter/daily-checkin'])
        return code, out, post.call_count

    def test_checked_in_queries_only_once_and_never_growth(self):
        code, out, calls = self.invoke([(200, {'today_checked_in': True, 'today_credit': 100})])
        self.assertEqual((code, out['result'], calls), (0, 'ALREADY', 1))

    def test_missing_status_never_sends_a_claim(self):
        code, out, calls = self.invoke([(200, {'active': True})])
        self.assertEqual((code, out['result'], calls), (1, 'UNKNOWN', 1))

    def test_credit_field_does_not_override_http_or_business_failure(self):
        for status, body in [(500, {'credit': 100}), (200, {'code': 10002, 'credit': 100})]:
            code, out, _ = self.invoke([(200, {'today_checked_in': False}), (status, body)])
            self.assertEqual(code, 1)
            self.assertNotEqual(out['result'], 'CLAIMED')

    def test_in_flight_rechecks_without_repeating_claim(self):
        for checked, expected in [(True, 'ALREADY'), (False, 'DEFERRED')]:
            code, out, calls = self.invoke([(200, {'today_checked_in': False}),
                (429, {'code': 10001, 'msg': '请求处理中，请勿重复操作'}),
                (200, {'today_checked_in': checked})])
            self.assertEqual((code, clean(code, out)['result'], calls), (0, expected, 3))

    def test_forbidden_is_distinct_from_expired_login(self):
        code, out, _ = self.invoke([(403, {})])
        self.assertEqual(clean(code, out)['result'], 'FORBIDDEN')

    def test_processing_is_not_success_or_failure_email(self):
        event = {'result': 'DEFERRED', 'checked_at': '2026-12-12T16:00:00+08:00'}
        self.assertNotIn('success', ledger.merge(None, event))
        with tempfile.TemporaryDirectory() as directory, patch.object(mailer, 'send') as send:
            self.assertEqual(mailer.alert(None, Path(directory), 'account-001', '扉页', event), 'deferred')
            send.assert_not_called()

    def test_latest_check_does_not_erase_original_claim(self):
        first = {'result': 'CLAIMED', 'credit': 100, 'checked_at': '2026-12-12T15:51:43+08:00'}
        last = {'result': 'ALREADY', 'today_credit': 100, 'checked_at': '2026-12-12T16:05:04+08:00'}
        record = ledger.merge(ledger.merge(None, first), last)
        row = ledger.public_row('account-002', record, '皮皮')
        self.assertEqual(row['claimed_at'], '2026/12/12 15:51:43')
        self.assertEqual(row['last_checked_at'], '2026/12/12 16:05:04')
        self.assertEqual(row['new_credit'], 100)
        self.assertEqual(row['last_status'], '今日已签到')

if __name__ == '__main__':
    unittest.main()
