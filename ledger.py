#!/usr/bin/env python3
"""Private runtime state -> strict public projection -> one daily Git commit."""
import argparse
import fcntl
import json
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
TZ = timezone(timedelta(hours=8))
SUCCESS = {'CLAIMED', 'ALREADY', 'INACTIVE'}
ALIAS = re.compile(r'account-[0-9]{3,6}\Z')
DAY = re.compile(r'\d{4}-\d{2}-\d{2}\Z')

def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    tmp.chmod(0o600)
    tmp.replace(path)

def load_accounts(path):
    accounts = json.loads(path.read_text())['accounts']
    seen = set()
    for account in accounts:
        alias = account['alias']
        if not ALIAS.fullmatch(alias) or alias in seen:
            raise ValueError('Invalid or duplicate account alias')
        seen.add(alias)
        if not Path(account['auth_file']).is_absolute():
            raise ValueError('Absolute auth_file required')
    return [a for a in accounts if a.get('enabled', True)]

def worker(account):
    env = dict(os.environ, WORKBUDDY_AUTH_FILE=account['auth_file'])
    try:
        p = subprocess.run(['python3', str(BASE / 'worker.py')], env=env,
                           capture_output=True, text=True, timeout=180)
        from worker import clean
        return clean(0, json.loads(p.stdout)) if p.returncode == 0 else {'result': 'ERROR'}
    except subprocess.TimeoutExpired:
        return {'result': 'TIMEOUT'}
    except Exception:
        return {'result': 'ERROR'}

def duplicate_accounts(accounts):
    """Compare local identities in memory only; never export or log identifiers."""
    seen, duplicates = set(), set()
    for account in accounts:
        try:
            session = json.loads(Path(account['auth_file']).read_text())
            uid = session['account']['uid']
            if not isinstance(uid, str) or not uid:
                continue
            if uid in seen:
                duplicates.add(account['alias'])
            seen.add(uid)
        except Exception:
            pass  # The isolated worker reports the actual authorization failure.
    return duplicates

def merge(previous, attempt):
    """A later status check cannot erase an observed claim or its timestamp."""
    previous = dict(previous or {})
    previous['last_check'] = attempt
    if attempt['result'] in SUCCESS:
        if 'success' not in previous or (attempt['result'] == 'CLAIMED' and previous['success']['result'] != 'CLAIMED'):
            previous['success'] = attempt
    return previous

def public_row(alias, record):
    from worker import clean
    event = record.get('success') or record['last_check']
    safe = clean(0, event)
    result = safe['result']
    return {'account': alias, 'checked_at': event['checked_at'], 'result': result,
            'claimed_at': event['checked_at'] if result == 'CLAIMED' else None,
            'reward_type': '积分',
            'new_credit': safe.get('credit') if result == 'CLAIMED' else 0 if result == 'ALREADY' else None,
            'today_credit': safe.get('credit') if result == 'CLAIMED' else safe.get('today_credit'),
            'streak_days': safe.get('streak_days'),
            'total_credits': safe.get('total_credits')}

def report(day, records):
    if not DAY.fullmatch(day):
        raise ValueError('Invalid date')
    rows = [public_row(alias, record) for alias, record in sorted(records.items()) if ALIAS.fullmatch(alias)]
    total = sum(r['new_credit'] or 0 for r in rows)
    unknown = sum(r['result'] == 'CLAIMED' and r['new_credit'] is None for r in rows)
    data = {'date': day, 'timezone': 'Asia/Shanghai', 'accounts': rows,
            'observed_new_credit': total, 'unknown_claim_count': unknown}
    lines = [f'# {day} WorkBuddy 签到日报', '',
             '时间为北京时间。ALREADY 表示本次未领取；其领取时间未知。失败时奖励未知，不算作零领取。', '',
             '| 账号别名 | 查询/领取时间 | 状态 | 本次新领取积分 | 当日积分（接口） | 连签天数 | 累计积分 |',
             '| --- | --- | --- | ---: | ---: | ---: | ---: |']
    def fmt(x):
        return '未知' if x is None else str(x)
    for r in rows:
        lines.append('| ' + ' | '.join(fmt(r[k]) for k in ('account','checked_at','result','new_credit','today_credit','streak_days','total_credits')) + ' |')
    lines += ['', f'本程序当日实际观测到的新领取：{total} 积分。未知领取金额：{unknown} 项。', '']
    return data, '\n'.join(lines)

def render(day, records):
    data, markdown = report(day, records)
    directory = BASE / 'reports' / day[:7]
    directory.mkdir(parents=True, exist_ok=True)
    save(directory / (day + '.json'), data)
    (directory / (day + '.md')).write_text(markdown)
    days = sorted((BASE / 'reports').glob('*/*.md'), reverse=True)
    index = ['# 每日统计', '', '| 日期 | 日报 |', '| --- | --- |']
    for path in days:
        index.append(f'| {path.stem} | [查看]({path.relative_to(BASE / "reports").as_posix()}) |')
    (BASE / 'reports' / 'README.md').write_text('\n'.join(index) + '\n')

def git(*args):
    p = subprocess.run(['git', '-C', str(BASE), *args], capture_output=True, text=True, timeout=60)
    if p.returncode:
        raise RuntimeError('Git operation failed')
    return p.stdout

def publish(day, records):
    # Push an existing local commit first; a failed push never creates a second daily commit.
    git('push', 'origin', 'HEAD:main')
    marker = f'daily: {day}'
    if git('log', '--format=%s', '--fixed-strings', '--grep=' + marker).splitlines().count(marker):
        return
    render(day, records)
    paths = [f'reports/{day[:7]}/{day}.json', f'reports/{day[:7]}/{day}.md', 'reports/README.md']
    git('add', '--', *paths)
    # Refuse to include any unrelated staged file, even if a maintainer staged it.
    staged = set(git('diff', '--cached', '--name-only').splitlines())
    if not staged <= set(paths):
        raise RuntimeError('Unexpected staged files')
    if staged:
        git('commit', '-m', marker)
        git('push', 'origin', 'HEAD:main')

def notify(config, state, alias, event, day):
    if event['result'] not in {'CLAIMED', 'ALREADY'} or not config:
        return
    try:
        payload = dict(event, account=alias, day=day, source='N1')
        p = subprocess.run(['python3', str(BASE / 'notify.py'), str(config), str(state)],
                           input=json.dumps(payload), capture_output=True, text=True, timeout=45)
        if p.returncode:
            print(json.dumps({'account': alias, 'notification': 'pending'}))
    except Exception:
        print(json.dumps({'account': alias, 'notification': 'pending'}))

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--state-dir', type=Path, required=True)
    parser.add_argument('--notify-config', type=Path)
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    args.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (args.state_dir / 'run.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        accounts = load_accounts(args.config)
        duplicates = duplicate_accounts(accounts)
        path = args.state_dir / 'ledger.json'
        ledger = json.loads(path.read_text()) if path.exists() else {}
        for account in accounts:
            now = datetime.now(TZ)
            day = now.date().isoformat()
            result = {'result': 'DUPLICATE_ACCOUNT'} if account['alias'] in duplicates else worker(account)
            event = dict(result, checked_at=datetime.now(TZ).isoformat(timespec='seconds'))
            # Assign to completion day if a request crossed midnight.
            day = event['checked_at'][:10]
            records = ledger.setdefault(day, {})
            alias = account['alias']
            records[alias] = merge(records.get(alias), event)
            save(path, ledger)
            print(json.dumps({'account': alias, **event}, ensure_ascii=False))
            notify(args.notify_config, args.state_dir, alias, records[alias].get('success') or event, day)
        now = datetime.now(TZ)
        today = now.date().isoformat()
        publishing_error = False
        if args.publish:
            for day, records in sorted(ledger.items()):
                done = all(a['alias'] in records and records[a['alias']].get('success') for a in accounts)
                due = day < today or (day == today and (done or now.hour >= 20))
                if due:
                    try:
                        publish(day, records)
                    except Exception:
                        publishing_error = True
                        print(json.dumps({'publication': 'pending', 'date': day}))
        records = ledger.get(today, {})
        failed = any(not records.get(a['alias'], {}).get('success') for a in accounts)
        return 1 if failed or publishing_error else 0

if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception:
        print('{"result":"CONFIG_OR_STATE_ERROR"}')
        raise SystemExit(2)
