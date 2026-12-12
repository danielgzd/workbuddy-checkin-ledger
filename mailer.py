#!/usr/bin/env python3
"""TLS SMTP failure alerts. Passwords and recipients live outside the repository."""
import argparse
import json
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path
from ledger import SUCCESS, STATUS_LABELS, display_time, save, validate_display_name

def connection(cfg):
    context = ssl.create_default_context()
    if cfg.get('security') == 'ssl':
        client = smtplib.SMTP_SSL(cfg['host'], int(cfg.get('port', 465)), timeout=12, context=context)
    elif cfg.get('security') == 'starttls':
        client = smtplib.SMTP(cfg['host'], int(cfg.get('port', 587)), timeout=12)
        try:
            client.ehlo()
            client.starttls(context=context)
            client.ehlo()
        except Exception:
            client.close()
            raise
    else:
        raise ValueError('TLS is required')
    try:
        password = Path(cfg['password_file']).read_text().strip()
        client.login(cfg['username'], password)
        return client
    except Exception:
        client.close()
        raise

def address(value):
    if not isinstance(value, str) or '\r' in value or '\n' in value or parseaddr(value)[1] != value or '@' not in value:
        raise ValueError('Invalid email address')
    return value

def send(cfg, alias, event):
    name = validate_display_name(alias)
    message = EmailMessage()
    message['From'] = address(cfg['from_addr'])
    message['To'] = address(cfg['to_addr'])
    message['Subject'] = 'WorkBuddy 签到失败：' + name
    followup = '该故障随后已恢复；这是一封先前投递失败后补发的故障通知。' if event.get('recovered') else '系统会在下次计划检查时重试。'
    message.set_content('账号别名：' + name + '\n检查时间：' + display_time(event['checked_at'])
                        + '\n状态：' + STATUS_LABELS.get(event['result'], '签到异常')
                        + '\n\n' + followup + '此邮件不包含账号身份、凭据或原始接口响应。\n')
    with connection(cfg) as client:
        refused = client.send_message(message)
    if refused:
        raise RuntimeError('Recipient refused')

def alert(config_path, state_dir, account_id, name, event):
    """Alert immediately per failure incident; retry failed delivery, reset on recovery."""
    path = state_dir / 'email-delivery.json'
    state = json.loads(path.read_text()) if path.exists() else {}
    prior = state.get(account_id, {})
    if event['result'] == 'DEFERRED':
        return 'deferred'  # Pending server processing is neither failure nor recovery.
    if event['result'] in SUCCESS:
        if prior and not prior.get('sent'):
            if not config_path:
                return 'not_configured'
            try:
                cfg = json.loads(Path(config_path).read_text())
                send(cfg, name, dict(prior, recovered=True))
            except Exception:
                return 'pending'
        if prior:
            state.pop(account_id, None)
            save(path, state)
        return 'healthy'
    if not config_path:
        return 'not_configured'
    if prior.get('sent') and prior.get('result') == event['result']:
        return 'already_sent'
    try:
        cfg = json.loads(Path(config_path).read_text())
        send(cfg, name, event)
        state[account_id] = {'result': event['result'], 'sent': True, 'checked_at': event['checked_at']}
        save(path, state)
        return 'sent'
    except Exception:
        state[account_id] = {'result': event['result'], 'sent': False, 'checked_at': event['checked_at']}
        save(path, state)
        return 'pending'

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', type=Path, required=True)
    args = parser.parse_args()
    try:
        cfg = json.loads(args.check.read_text())
        address(cfg['from_addr'])
        address(cfg['to_addr'])
        with connection(cfg) as client:
            code, _ = client.noop()
            if code != 250:
                raise RuntimeError('SMTP check failed')
        print('SMTP_AUTH_OK_NO_EMAIL_SENT')
    except Exception:
        print('SMTP_CHECK_FAILED')
        raise SystemExit(1)
