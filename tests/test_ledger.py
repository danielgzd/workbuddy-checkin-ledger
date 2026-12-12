import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import ledger
from worker import clean

class LedgerTests(unittest.TestCase):
    def test_private_fields_and_error_messages_never_exported(self):
        body = {'result': 'CLAIMED', 'credit': 10, 'uid': 'PRIVATE',
                'report': 'PRIVATE', 'accessToken': 'PRIVATE', 'status_body': {'secret': 'PRIVATE'}}
        event = dict(clean(0, body), checked_at='2026-12-12T00:05:00+08:00')
        data, md = ledger.report('2026-12-12', {'account-001': ledger.merge(None, event)})
        self.assertNotIn('PRIVATE', json.dumps(data) + md)
        self.assertEqual(data['observed_new_credit'], 10)

    def test_already_is_not_an_observed_claim(self):
        event = {'result': 'ALREADY', 'today_credit': 100, 'checked_at': '2026-12-12T12:00:00+08:00'}
        row = ledger.public_row('account-001', ledger.merge(None, event))
        self.assertEqual(row['new_credit'], 0)
        self.assertEqual(row['today_credit'], 100)
        self.assertIsNone(row['claimed_at'])

    def test_success_and_claim_time_survive_later_checks_and_errors(self):
        first = {'result': 'CLAIMED', 'credit': 100, 'checked_at': '2026-12-12T00:05:00+08:00'}
        state = ledger.merge(None, first)
        state = ledger.merge(state, {'result': 'ALREADY', 'checked_at': '2026-12-12T04:05:00+08:00'})
        state = ledger.merge(state, {'result': 'AUTH_REJECTED', 'checked_at': '2026-12-12T08:05:00+08:00'})
        self.assertEqual(ledger.public_row('account-001', state)['claimed_at'], first['checked_at'])
        self.assertEqual(state['last_check']['result'], 'AUTH_REJECTED')

    def test_account_aliases_cannot_contain_personal_information(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'accounts.json'
            path.write_text(json.dumps({'accounts': [{'alias': 'someone@example.com', 'auth_file': '/private/auth'}]}))
            with self.assertRaises(ValueError):
                ledger.load_accounts(path)

    def test_auth_does_not_fall_back_and_errors_are_redacted(self):
        with patch.dict('os.environ', {'WORKBUDDY_AUTH_FILE': '/nonexistent/private'}):
            from worker import run
            self.assertEqual(run(), {'result': 'NO_AUTH'})
        self.assertEqual(clean(1, {'result': 'PRIVATE_TOKEN', 'error': 'PRIVATE_TOKEN'}), {'result': 'ERROR'})

    def test_non_numeric_or_non_finite_rewards_excluded(self):
        for value in ['PRIVATE', True, float('nan'), float('inf'), -1]:
            self.assertNotIn('credit', clean(0, {'result': 'CLAIMED', 'credit': value}))

    def test_existing_daily_commit_is_pushed_without_another_commit(self):
        calls = []
        def fake(*args):
            calls.append(args)
            return 'daily: 2026-12-12\n' if args[0] == 'log' else ''
        with patch.object(ledger, 'git', side_effect=fake), patch.object(ledger, 'render') as render:
            ledger.publish('2026-12-12', {})
            render.assert_not_called()
        self.assertEqual(calls[0], ('push', 'origin', 'HEAD:main'))
        self.assertFalse(any(c[0] == 'commit' for c in calls))

    def test_no_unrelated_staged_file_can_be_published(self):
        def fake(*args):
            return 'secrets/token.json\n' if args[0] == 'diff' else ''
        with patch.object(ledger, 'git', side_effect=fake), patch.object(ledger, 'render'):
            with self.assertRaises(RuntimeError):
                ledger.publish('2026-12-12', {})

if __name__ == '__main__':
    unittest.main()
