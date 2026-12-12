#!/usr/bin/env python3
"""Run locally in a real terminal; secrets travel only through encrypted SSH stdin."""
import argparse
import getpass
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

REMOTE = r'''
import json,sys,os,tempfile
from pathlib import Path
sys.path.insert(0, '/opt/workbuddy-checkin-ledger')
from mailer import connection, address
from ledger import save
os.umask(0o077)
data=json.load(sys.stdin)
base=Path('/etc/workbuddy-checkin')
base.mkdir(mode=0o700,exist_ok=True)
cfg={'host':data['host'],'port':data['port'],'security':data['security'],
     'username':data['sender'],'from_addr':address(data['sender']),
     'to_addr':address(data['recipient'])}
try:
    with tempfile.TemporaryDirectory(prefix='.smtp-setup-',dir=base) as temporary:
        secret=Path(temporary)/'password'
        secret.write_text(data['password']);secret.chmod(0o600)
        cfg['password_file']=str(secret)
        with connection(cfg) as client:
            code,_=client.noop()
            if code!=250:raise RuntimeError()
        final=base/'smtp-password'
        secret.replace(final)
        cfg['password_file']=str(final)
        save(base/'smtp.json',cfg)
        notify_path=base/'notify.json'
        notify=json.loads(notify_path.read_text()) if notify_path.exists() else {}
        notify['email_file']=str(base/'smtp.json')
        save(notify_path,notify)
    print('SMTP_AUTH_OK_NO_EMAIL_SENT')
except Exception:
    print('SMTP_SETUP_FAILED')
    sys.exit(1)
'''

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--server', required=True)
    parser.add_argument('--recipient', required=True)
    parser.add_argument('--receipt', type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_.-]+@[A-Za-z0-9_.-]+', args.server):
        raise ValueError('Invalid SSH server')
    print('WorkBuddy 失败邮件设置。密码/授权码输入不回显，不会写入聊天或命令历史。')
    print('请先在 QQ 邮箱设置中开启 SMTP 服务，生成专用授权码。')
    sender = input('发件邮箱 [默认与收件邮箱相同]：').strip() or args.recipient
    host = input('SMTP 服务器 [smtp.qq.com]：').strip() or 'smtp.qq.com'
    password = getpass.getpass('SMTP 专用授权码（隐藏输入，请勿输入邮箱密码）：').strip()
    if not password:
        print('未输入授权码，未修改服务器配置。')
        return 1
    payload = {'sender': sender, 'recipient': args.recipient, 'host': host,
               'port': 465, 'security': 'ssl', 'password': password}
    import shlex
    command = 'python3 -c ' + shlex.quote(REMOTE)
    result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                             '-o', 'ConnectTimeout=10', args.server, command],
                            input=json.dumps(payload), text=True, capture_output=True, timeout=60)
    ok = result.returncode == 0 and result.stdout.strip() == 'SMTP_AUTH_OK_NO_EMAIL_SENT'
    payload.clear()
    password = None
    if args.receipt:
        os.umask(0o077)
        args.receipt.write_text(json.dumps({'smtp_authenticated': ok, 'test_email_sent': False,
                                           'checked_at': datetime.now(timezone.utc).isoformat()}))
        args.receipt.chmod(0o600)
    if ok:
        print('SMTP 认证通过，已启用仅签到失败时的邮件告警。未发送测试邮件。')
        return 0
    print('SMTP 配置未完成。请确认服务已开启、授权码正确、服务器网络可达，然后重试。')
    return 1

if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (KeyboardInterrupt, EOFError):
        print('\n已取消，未完成邮件设置。')
        raise SystemExit(1)
    except Exception:
        print('设置未完成，未输出敏感错误详情。')
        raise SystemExit(1)
