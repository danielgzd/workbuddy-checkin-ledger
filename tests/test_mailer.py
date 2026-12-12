import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
import ledger
import mailer

class DisplayAndEmailTests(unittest.TestCase):
    def test_required_display_name_and_uniqueness(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'accounts.json'
            for names in [(None, '皮皮'), ('', '皮皮'), ('扉页', '扉页')]:
                accounts = [{'alias': f'account-{i:03}', 'display_name': name, 'auth_file': '/private/auth'}
                            for i, name in enumerate(names, 1)]
                path.write_text(json.dumps({'accounts': accounts}))
                with self.assertRaises(ValueError):
                    ledger.load_accounts(path)

    def test_public_names_chinese_status_and_beijing_time(self):
        record = {'last_check': {'result': 'ALREADY', 'checked_at': '2026-12-12T07:51:38+00:00'}}
        data, table = ledger.report('2026-12-12', {'account-001': record}, {'account-001': '扉页'})
        row = data['accounts'][0]
        self.assertEqual(row['account'], '扉页')
        self.assertEqual(row['account_id'], 'account-001')
        self.assertEqual(row['status'], '今日已签到')
        self.assertEqual(row['checked_at'], '2026/12/12 15:51:38')
        self.assertIn('| 扉页 | 2026/12/12 15:51:38 | 今日已签到 |', table)
        self.assertNotIn('ALREADY |', table)

    def test_mail_only_on_failure_retry_dedup_and_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg = root / 'smtp.json'
            cfg.write_text('{}')
            failure = {'result': 'AUTH_REJECTED', 'checked_at': '2026-12-12T16:00:00+08:00'}
            ok = dict(failure, result='ALREADY')
            with patch.object(mailer, 'send') as send:
                self.assertEqual(mailer.alert(cfg, root, 'account-001', '扉页', ok), 'healthy')
                send.assert_not_called()
                send.side_effect = RuntimeError('synthetic-private-password')
                self.assertEqual(mailer.alert(cfg, root, 'account-001', '扉页', failure), 'pending')
                send.side_effect = None
                self.assertEqual(mailer.alert(cfg, root, 'account-001', '扉页', failure), 'sent')
                self.assertEqual(mailer.alert(cfg, root, 'account-001', '扉页', failure), 'already_sent')
                self.assertEqual(send.call_count, 2)
                mailer.alert(cfg, root, 'account-001', '扉页', ok)
                self.assertEqual(mailer.alert(cfg, root, 'account-001', '扉页', failure), 'sent')
                self.assertEqual(send.call_count, 3)
            self.assertNotIn('synthetic-private-password', (root / 'email-delivery.json').read_text())

    def test_email_contains_only_alias_time_and_chinese_reason(self):
        client = MagicMock()
        client.send_message.return_value = {}
        cfg = {'from_addr': 'sender@example.invalid', 'to_addr': 'receiver@example.invalid'}
        event = {'result': 'NETWORK', 'checked_at': '2026-12-12T16:00:00+08:00', 'token': 'PRIVATE'}
        with patch.object(mailer, 'connection') as connect:
            connect.return_value.__enter__.return_value = client
            mailer.send(cfg, '皮皮', event)
        message = client.send_message.call_args.args[0]
        self.assertIn('网络异常', message.get_content())
        self.assertIn('2026/12/12 16:00:00', message.get_content())
        self.assertNotIn('PRIVATE', message.get_content())

    def test_header_injection_is_rejected(self):
        with self.assertRaises(ValueError):
            mailer.address('sender@example.invalid\nBcc: other@example.invalid')

    def test_unsent_failure_is_not_lost_when_signup_recovers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg = root / 'smtp.json'
            cfg.write_text('{}')
            event = {'result': 'NETWORK', 'checked_at': '2026-12-12T16:00:00+08:00'}
            with patch.object(mailer, 'send') as send:
                send.side_effect = RuntimeError('unavailable')
                self.assertEqual(mailer.alert(cfg, root, 'account-002', '皮皮', event), 'pending')
                send.side_effect = None
                self.assertEqual(mailer.alert(cfg, root, 'account-002', '皮皮', dict(event, result='ALREADY')), 'healthy')
                retried = send.call_args.args[2]
                self.assertEqual(retried['result'], 'NETWORK')
                self.assertTrue(retried['recovered'])
                self.assertEqual(json.loads((root / 'email-delivery.json').read_text()), {})

if __name__ == '__main__':
    unittest.main()
