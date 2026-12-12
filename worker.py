#!/usr/bin/env python3
"""One account per process; never emit sessions, identifiers or raw API bodies."""
import contextlib
import io
import json
import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'vendor'))
import signin as api

RESULTS = {'CLAIMED', 'ALREADY', 'INACTIVE', 'NO_AUTH', 'AUTH_REJECTED',
           'NETWORK', 'TIMEOUT', 'ERROR', 'UNKNOWN', 'UNSUPPORTED_AUTH_FORMAT',
           'RUNTIME_NOT_FOUND', 'INVALID_SESSION', 'AUTH_EXPIRED', 'DUPLICATE_ACCOUNT',
           'DEFERRED', 'FORBIDDEN', 'AUTH_ERROR'}

def clean(code, body):
    result = body.get('result')
    if result not in RESULTS:
        result = 'ERROR'
    if code != 0 and result in {'CLAIMED', 'ALREADY', 'INACTIVE'}:
        result = 'ERROR'
    out = {'result': result}
    for name in ('credit', 'today_credit', 'streak_days', 'total_credits'):
        value = body.get(name)
        if type(value) in (int, float) and 0 <= value <= 10**12:
            out[name] = value
    return out

def run():
    # Explicit path required: never fall back to another account's desktop login.
    auth = os.environ.get('WORKBUDDY_AUTH_FILE')
    if not auth or not Path(auth).is_file():
        return {'result': 'NO_AUTH'}
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError()))
    signal.alarm(165)
    try:
        os.chmod(auth, 0o600)
        api.REQUEST_TIMEOUT = 15
        api.NETWORK_RETRY_DELAYS = (5, 15)
        api.SERVER_RETRY_DELAYS = (3,)
        api._start_budget()
        api._budget_seconds = 150
        session = api.resolve_session(api.load_session_retry(auth))
        endpoint = ((session.get('auth') or {}).get('endpoint') or api.DEFAULT_ENDPOINT).rstrip('/')
        if endpoint != api.DEFAULT_ENDPOINT:
            return {'result': 'ERROR'}
        code, body = api.run_auto(api.build_headers(session), endpoint)
        return clean(code, body)
    except api.AuthError as exc:
        return clean(1, exc.output())
    except TimeoutError:
        return {'result': 'TIMEOUT'}
    except Exception:
        return {'result': 'ERROR'}
    finally:
        signal.alarm(0)

if __name__ == '__main__':
    os.umask(0o077)
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        result = run()
    print(json.dumps(result, allow_nan=False))
