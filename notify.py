#!/usr/bin/env python3
"""Telegram/Bark delivery, independently deduplicated per day and account."""
import fcntl
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from ledger import ALIAS, TZ, save, display_time, validate_display_name

def send(name, cfg, text, day):
    try:
        if name == 'telegram':
            private = json.loads(Path(cfg['telegram_file']).read_text())
            if not private.get('token') or not private.get('chat') or private.get('chat') != private.get('owner'):
                return False
            url = 'https://api.telegram.org/bot' + private['token'] + '/sendMessage'
            payload = {'chat_id': private['chat'], 'text': text}
        else:
            private = json.loads(Path(cfg['bark_file']).read_text())
            url = 'https://api.day.app/push'
            payload = {'device_key': private['device_key'], 'title': 'WorkBuddy 签到 ' + day,
                       'body': text, 'group': private.get('group', 'WorkBuddy'), 'ttl': private.get('ttl', 600)}
        proxy = cfg.get(name + '_proxy')
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({'https': proxy} if proxy else {}))
        request = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                        headers={'Content-Type': 'application/json'}, method='POST')
        with opener.open(request, timeout=12) as response:
            receipt = json.load(response)
        return receipt.get('ok') is True if name == 'telegram' else receipt.get('code') == 200
    except Exception:
        return False

def main():
    cfg = json.loads(Path(sys.argv[1]).read_text())
    state = Path(sys.argv[2])
    event = json.loads(sys.stdin.read(4096))
    alias, day = event['account'], event['day']
    display_name = validate_display_name(event.get('display_name'))
    if not ALIAS.fullmatch(alias) or event['result'] not in {'CLAIMED', 'ALREADY'}:
        return 2
    if datetime.fromisoformat(day).date() != datetime.now(TZ).date():
        return 2
    ledger_file = Path(cfg.get('delivery_file', str(state / 'notifications.json')))
    lock_file = Path(cfg.get('lock_file', str(state / 'notifications.lock')))
    with lock_file.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ledger = json.loads(ledger_file.read_text()) if ledger_file.exists() else {}
        # account-001 shares the legacy key with the existing Mac notifier.
        key = day if alias == 'account-001' else day + '|' + alias
        entry = ledger.setdefault(key, {})
        channels = entry.setdefault('channels', {})
        if entry.get('sent') and not channels:
            channels['telegram'] = {'sent': True}
        enabled = [n for n in ('telegram', 'bark') if cfg.get(n + '_file')]
        needed = [n for n in enabled if not channels.get(n, {}).get('sent')]
        text = f'WorkBuddy {day}\n账号：{display_name}\n'
        if event['result'] == 'CLAIMED':
            credit = event.get('credit')
            text += f'本次签到领取 {credit if credit is not None else "未知数量"} 积分。'
        else:
            text += '今日已签到，本次未重复领取；实际领取时间未知。'
        text += '\n检查时间：' + display_time(event['checked_at'])
        with ThreadPoolExecutor(max_workers=2) as pool:
            receipts = list(pool.map(lambda n: send(n, cfg, text, day), needed))
        for name, sent in zip(needed, receipts):
            channels[name] = {'sent': sent, 'time': datetime.now(TZ).isoformat()}
        entry.update(sent=all(channels.get(n, {}).get('sent') for n in enabled), result=event['result'], source='N1')
        if 'credit' in event:
            entry['credit'] = event['credit']
        save(ledger_file, ledger)
        return 0 if entry['sent'] else 1

if __name__ == '__main__':
    os.umask(0o077)
    try:
        raise SystemExit(main())
    except Exception:
        raise SystemExit(1)
