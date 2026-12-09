# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_g.json: the shared cases of stage G part 1 (phase F6, OpenVPN in the module):
ov_ovpn argv (safety flags, spec checks), the management socket (boot order, auth reply quoting, line parsing, event codes),
the AUTH_FAILED policy (120 s pause, exclusion on the 3rd failure in a row, account suspicion on 2 hosts / at the session
limit, storm guard, session budget), the stop (SIGTERM -> EXITING -> SIGKILL after 3 s) and the bytecount liveness.
The Python module is the reference; tests/ov_driver_g.lua replays every input on the Lua twin and test_ov_g.py compares.
Fictitious hosts (RFC 5737) and fictitious credentials only.
Run: python router/ownvpn/tests/gen_ov_cases_g.py   (rewrites ov_cases_g.json; review the diff)."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
import ov_ovpn as O  # noqa: E402

RUN = '/var/run/homensai-ov/ovo1'
BASE = {'dev': 'ovo1', 'host': '203.0.113.10', 'port': 1194, 'proto': 'udp', 'ca': '/etc/homensai-ov/nord/ca.crt',
        'tls_auth': '/etc/homensai-ov/nord/ta.key', 'key_direction': 1, 'cipher': 'AES-256-CBC', 'auth': 'SHA512',
        'comp_lzo': 'no'}


def spec(**kw):
    s = dict(BASE)
    for k, v in kw.items():
        if v is None:
            s.pop(k, None)
        else:
            s[k] = v
    return s


ARGV = [
    {'name': 'nord-udp', 'spec': spec(), 'run_dir': RUN},
    {'name': 'nord-tcp-no-een', 'spec': spec(proto='tcp', port=443), 'run_dir': RUN + '/'},
    {'name': 'tls-crypt-gcm-mark-mtu', 'spec': spec(tls_auth=None, key_direction=None, cipher=None, comp_lzo=None,
                                                    auth=None, tls_crypt='/etc/homensai-ov/p/tc.key', mark=65536,
                                                    mtu=1420), 'run_dir': RUN},
    {'name': 'key-direction-0-adaptive', 'spec': spec(key_direction=0, comp_lzo='adaptive'), 'run_dir': RUN},
    {'name': 'host-name-refused', 'spec': spec(host='nl123.nordvpn.com'), 'run_dir': RUN},
    {'name': 'host-leading-zero', 'spec': spec(host='203.0.113.010'), 'run_dir': RUN},
    {'name': 'host-octet-256', 'spec': spec(host='203.0.113.256'), 'run_dir': RUN},
    {'name': 'dev-foreign', 'spec': spec(dev='tun0'), 'run_dir': RUN},
    {'name': 'dev-newline', 'spec': spec(dev='ovo1\n'), 'run_dir': RUN},
    {'name': 'port-zero', 'spec': spec(port=0), 'run_dir': RUN},
    {'name': 'port-float', 'spec': spec(port=1194.5), 'run_dir': RUN},
    {'name': 'proto-udp6', 'spec': spec(proto='udp6'), 'run_dir': RUN},
    {'name': 'run-dir-relative', 'spec': spec(), 'run_dir': 'var/run/x'},
    {'name': 'run-dir-dotdot', 'spec': spec(), 'run_dir': '/var/run/../etc'},
    {'name': 'run-dir-space', 'spec': spec(), 'run_dir': '/var/run/a b'},
    {'name': 'ca-missing', 'spec': spec(ca=None), 'run_dir': RUN},
    {'name': 'ca-semicolon', 'spec': spec(ca='/etc/ca;rm'), 'run_dir': RUN},
    {'name': 'tls-both', 'spec': spec(tls_crypt='/etc/homensai-ov/p/tc.key'), 'run_dir': RUN},
    {'name': 'key-direction-2', 'spec': spec(key_direction=2), 'run_dir': RUN},
    {'name': 'comp-lz4-refused', 'spec': spec(comp_lzo='lz4'), 'run_dir': RUN},
    {'name': 'cipher-bf-refused', 'spec': spec(cipher='BF-CBC'), 'run_dir': RUN},
    {'name': 'auth-md5-refused', 'spec': spec(auth='MD5'), 'run_dir': RUN},
    {'name': 'mark-zero', 'spec': spec(mark=0), 'run_dir': RUN},
    {'name': 'mtu-low', 'spec': spec(mtu=1000), 'run_dir': RUN},
    {'name': 'not-a-spec', 'spec': 'x', 'run_dir': RUN},
]

AUTH = [['user@example.test', 'pa"ss\\word'], ['u', 'p w'], ['', 'x'], ['u', ''], ['u', 'a\nb'], ['u\r', 'x'],
        ['u', 'tab\there'], ['u', 'x' * 256], ['u', 'x' * 257], ['u', 'del\x7f'], [None, 'x'], ['пользователь', 'пароль']]

LINES = [
    '>STATE:1763800000,CONNECTED,SUCCESS,10.8.3.7,203.0.113.10,1194,,\r\n',
    '>STATE:1763800001,CONNECTED,ERROR,10.8.3.7,203.0.113.10,1194,,',
    '>STATE:1763800002,EXITING,auth-failure,,,,,',
    '>STATE:1763800003,EXITING,tls-error,,,',
    '>STATE:1763800004,RECONNECTING,server_poll,,,',
    '>STATE:1763800005,RECONNECTING,ping-restart,,,',
    '>STATE:1763800006,RECONNECTING,remote-exit,,,',
    '>STATE:1763800007,EXITING,SIGTERM,,,',
    '>STATE:1763800008,EXITING,exit-with-notification,,,',
    '>STATE:1763800009,RECONNECTING,no-push-reply,,,',
    '>STATE:1763800010,EXITING,something-new,,,',
    '>STATE:1763800011,WAIT,,,,',
    '>STATE:1763800012,AUTH,,',
    '>STATE:x,TCP_CONNECT',
    '>BYTECOUNT:123456,7890',
    '>BYTECOUNT:12,x',
    '>BYTECOUNT:1,2,3',
    ">PASSWORD:Need 'Auth' username/password",
    ">PASSWORD:Verification Failed: 'Auth'",
    ">PASSWORD:Verification Failed: 'Auth' ['AUTH_FAILED']",
    '>PASSWORD:Auth-Token:SECRETTOKENVALUE',
    ">PASSWORD:Need 'Private Key' password",
    '>HOLD:Waiting for hold release:0',
    '>FATAL:Cannot open TUN/TAP dev /dev/net/tun',
    '>LOG:1763800020,W,AUTH: Received control message: AUTH_FAILED',
    '>LOG:1763800021,I,Initialization Sequence Completed',
    '>LOG:1763800022',
    '>INFO:OpenVPN Management Interface Version 3 -- type \'help\' for more info',
    'SUCCESS: hold release succeeded',
    'ERROR: unknown command',
    'END',
    '',
    None,
]

CFG_PAUSE = {'auth_backoff': [30, 90]}  # never below 60 s

# AUTH_FAILED scenarios (lesson 11, stand X2: a refusal = the login rate limit of the account): steps (op, host, now, facts)
A, B, Cc = '203.0.113.10', '203.0.113.11', '203.0.113.12'
SCEN = [
    {'name': 'same-host-stepped-pause', 'cfg': None, 'steps': [
        ['may', A, 0], ['start', A, 0], ['fail', A, 2], ['may', A, 60], ['may', B, 60], ['may', A, 302],
        ['start', A, 302], ['fail', A, 304], ['may', A, 903], ['may', A, 904], ['fail', A, 904], ['fail', A, 2104],
        ['fail', A, 3904], ['may', A, 5703], ['may', A, 5704]]},
    {'name': 'two-hosts-account-no-penalty', 'cfg': None, 'steps': [
        ['fail', A, 0], ['fail', B, 10], ['may', A, 20], ['may', Cc, 609], ['may', Cc, 610], ['fail', Cc, 615],
        ['may', A, 1814], ['may', A, 1815], ['ok', A, 1820], ['may', B, 1821]]},
    {'name': 'account-limit-first-failure', 'cfg': None, 'steps': [
        ['fail', A, 0, {'sessions': 8}], ['may', A, 299], ['may', A, 300]]},
    {'name': 'window-forgets-old-row', 'cfg': None, 'steps': [
        ['fail', A, 0], ['fail', B, 3600], ['may', B, 3650], ['may', A, 3650]]},
    {'name': 'success-breaks-the-row', 'cfg': None, 'steps': [
        ['fail', A, 0], ['ok', A, 400], ['fail', A, 500], ['fail', A, 900], ['may', A, 1499]]},
    {'name': 'storm-and-session-budget', 'cfg': {'stops': {'rules': {'ovpn_login_pace': False, 'ovpn_login_gap': False}}}, 'steps': [  # owner 25.11 / a12-82: the pace and the gap have their own tests
        ['start', A, 0], ['start', B, 5], ['start', Cc, 10], ['start', A, 15], ['start', B, 20], ['start', Cc, 25],
        ['may', A, 30], ['may', A, 60], ['may', A, 61, {'sessions': 8}], ['may', A, 61, {'sessions': 7}]]},
    {'name': 'pause-floor-60-and-clear', 'cfg': CFG_PAUSE, 'steps': [
        ['fail', A, 0], ['may', A, 59], ['may', A, 60], ['fail', A, 70], ['fail', A, 160], ['may', A, 249],
        ['clear', None, 250], ['may', A, 250]]},
    {'name': 'stop-kill-pauses-host', 'cfg': None, 'steps': [
        ['stop', A, 10, {'exited': True, 'waited': 1}], ['stop', B, 10, {'exited': True, 'waited': 3.5}],
        ['stop', Cc, 10, {'exited': False, 'waited': 3}], ['may', B, 69], ['may', B, 70]]},
    {'name': 'bad-cfg-ignored', 'cfg': {'auth_pause': 30, 'auth_window': True, 'auth_backoff': [0, 5],
                                        'unknown': 1}, 'steps': [['fail', A, 0], ['fail', B, 1]]},
    # a state written by the old policy (3rd-refusal exclusion, 120 s pause): the excluded host is forgiven
    {'name': 'old-state-excluded-forgiven', 'cfg': None,
     'st': {'excluded': [A], 'fails': {A: 2}, 'recent': [[A, 40]], 'account': {'n': 1, 'until': 100}},
     'steps': [['may', A, 50], ['may', A, 100], ['fail', A, 110], ['may', B, 409]]},
]


def run_scen(sc):
    st, out = sc.get('st', {}), []
    for step in sc['steps']:
        op, host, now = step[0], step[1], step[2]
        facts = step[3] if len(step) > 3 else None
        if op == 'may':
            res = list(O.may_try(st, host, now, sc['cfg'], facts))
        elif op == 'start':
            st, res = O.started(st, now), None
        elif op == 'fail':
            st, res = O.auth_failed(st, host, now, sc['cfg'], facts)
        elif op == 'ok':
            st, res = O.connected(st, host), None
        elif op == 'clear':
            st, res = O.clear_excluded(st), None
        else:
            st, res = O.stop_result(host, True, facts['exited'], facts['waited'], st, now, sc['cfg'])
        out.append({'st': st, 'res': res})
    return out


BYTES = [
    {'name': 'alive-then-tx-no-rx', 'ticks': [
        [0, '>BYTECOUNT:100,100'], [1, '>BYTECOUNT:200,150'], [2, '>BYTECOUNT:200,180'], [3, '>BYTECOUNT:200,200'],
        [12, '>BYTECOUNT:200,300'], [13, '>BYTECOUNT:200,310'], [14, '>BYTECOUNT:200,320'], [18, '>BYTECOUNT:200,330'],
        [22, '>BYTECOUNT:200,340'], [26, '>BYTECOUNT:200,350'], [30, '>BYTECOUNT:200,360'], [31, '>BYTECOUNT:200,370'],
        [32, '>BYTECOUNT:200,380'], [33, '>BYTECOUNT:250,390']]},
    {'name': 'counter-restart-and-garbage', 'ticks': [
        [0, '>BYTECOUNT:500,500'], [1, '>BYTECOUNT:10,10'], [2, '>BYTECOUNT:10,20'], [3, '>BYTECOUNT:x,1'],
        [4, '>BYTECOUNT:10,30'], [5, '>BYTECOUNT:10,40'], [4, '>BYTECOUNT:10,50']]},
]


def run_bytes(sc):
    h, out = {}, []
    for now, line in sc['ticks']:
        h, info = O.bytes_track(h, now, O.parse(line))
        out.append({'h': h, 'info': info})
    return out

H0 = '>HOLD:Waiting for hold release:0'
NEED = ">PASSWORD:Need 'Auth' username/password"
OKL = '>STATE:1763800100,CONNECTED,SUCCESS,10.8.3.7,192.0.2.2,1194,,'
# real line sequences of the openvpn 2.5.1 lab (tests/ovpn_lab: L3 good, L8 wrong password, L9 dead port) + guards
SESS = [
    {'name': 'lab-good-then-our-stop', 'host': '192.0.2.2', 'port': 1194, 'steps': [
        H0, NEED, '>STATE:1763800098,WAIT,,,,,,', '>STATE:1763800098,AUTH,,,,,,', '>STATE:1763800099,ASSIGN_IP,,10.8.3.7,,,,',
        OKL, '>BYTECOUNT:1200,900', '!stop', '>STATE:1763800110,EXITING,exit-with-notification,,,,,']},
    {'name': 'lab-wrong-password', 'host': '192.0.2.2', 'port': 1194, 'steps': [
        H0, NEED, '>STATE:1763800098,WAIT,,,,,,', '>STATE:1763800098,AUTH,,,,,,',
        '>STATE:1763800099,GET_CONFIG,,,,,,', ">PASSWORD:Verification Failed: 'Auth'",
        '>LOG:1763800100,W,AUTH: Received control message: AUTH_FAILED',
        '>STATE:1763800101,EXITING,exit-with-notification,,,,,']},
    {'name': 'lab-dead-port', 'host': '192.0.2.2', 'port': 1195, 'steps': [
        H0, NEED, '>STATE:1763800098,WAIT,,,,,,', '>STATE:1763800108,RECONNECTING,server_poll,,,,,',
        '>HOLD:Waiting for hold release:1', '!stop', '>STATE:1763800110,EXITING,SIGTERM,,,,,']},
    {'name': 'process-retry-is-stopped', 'host': '192.0.2.2', 'port': 1194, 'steps': [
        H0, NEED, '>STATE:1763800098,WAIT,,,,,,', NEED, NEED]},
    {'name': 'other-server-is-stopped', 'host': '192.0.2.2', 'port': 1194, 'steps': [
        H0, NEED, '>STATE:1763800100,CONNECTED,SUCCESS,10.8.3.7,192.0.2.99,1194,,']},
    {'name': 'renegotiation-after-up', 'host': '192.0.2.2', 'port': 1194, 'steps': [
        H0, NEED, OKL, NEED, OKL]},
    {'name': 'exit-we-did-not-ask', 'host': '192.0.2.2', 'port': 1194, 'steps': [
        H0, NEED, OKL, '>STATE:1763800200,EXITING,SIGTERM,,,,,', '>STATE:1763800201,EXITING,SIGTERM,,,,,']},
    {'name': 'fatal-and-ping-restart', 'host': '192.0.2.2', 'port': 1194, 'steps': [
        H0, NEED, OKL, '>STATE:1763800300,RECONNECTING,ping-restart,,,,,', '>FATAL:Cannot open TUN/TAP dev']},
]


def run_sess(sc):
    s, out = O.session(sc['host'], sc['port']), []
    for k, line in enumerate(sc['steps']):
        if line == '!stop':
            s, acts, verdict = O.stopping(s), [], None
        else:
            s, acts, verdict = O.session_step(s, O.parse(line), k)
        out.append({'s': s, 'acts': acts, 'verdict': verdict})
    return out


def build():
    return {
        'argv': [{'name': a['name'], 'spec': a['spec'], 'run_dir': a['run_dir'], 'out': list(O.argv(a['spec'],
                                                                                                   a['run_dir']))}
                 for a in ARGV],
        'boot': O.boot_lines(),
        'auth': [{'input': a, 'out': list(O.auth_reply(a[0], a[1]))} for a in AUTH],
        'parse': [{'input': ln, 'out': O.parse(ln), 'code': O.event_code(O.parse(ln))} for ln in LINES],
        'scen': [dict({'name': s['name'], 'cfg': s['cfg'], 'steps': s['steps'], 'out': run_scen(s)},
                      **({'st': s['st']} if 'st' in s else {})) for s in SCEN],
        'stop': [{'input': p, 'out': O.stop_steps(p)} for p in (4242, 1, None, 'x', 12.5)],
        'bytes': [{'name': b['name'], 'ticks': b['ticks'], 'out': run_bytes(b)} for b in BYTES],
        'sess': [{'name': c['name'], 'host': c['host'], 'port': c['port'], 'steps': c['steps'], 'out': run_sess(c)}
                 for c in SESS],
    }


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_g.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                          encoding='utf-8', newline='\n')
    print('ov_cases_g.json: %d argv, %d auth, %d parse, %d scenarios, %d bytes, %d sessions' % (
        len(data['argv']), len(data['auth']), len(data['parse']), len(data['scen']), len(data['bytes']),
        len(data['sess'])))
