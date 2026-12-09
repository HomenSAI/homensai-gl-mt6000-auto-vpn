# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-80: the OpenVPN account bookkeeping of ov_main (logins + login pause) over several members, daemon restarts and
reboots (F79-6, F79-5 review, Nano X1/X2), and OpenVPN without a login of its own (--remap-usr1 SIGTERM).

Every scenario runs ov_main.App.ovpn_probe / ovpn_action with real ov_ovrun.Tunnel objects over the scripted FakeIO (the process starts are
counted), on the module clock = uptime; a step may be another boot (a new boot id, the uptime starts again). The Lua twin (ov_driver_indep.lua,
op ovscen) must answer alike."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
import ov_codes  # noqa: E402
import ov_main  # noqa: E402
import ov_ovnm  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_ovprof  # noqa: E402
import ov_ovrun  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code


def entry(tid, n):
    # a12-111 onesession: these scenarios share ONE account between two RUNNING members (the account's pause, its logins) - a provider whose
    # account may hold more than one session (Proton Plus 10); the one-session rule has its own scenarios (test_ov_onesess111)
    return {'id': tid, 'kind': 'ovpn', 'dev': 'ovo%d' % n, 'active': 0, 'provider_auto': {'id': 'proton', 'plan': 'plus'},
            'servers': [{'host': '192.0.2.%d' % (n * 20 + i), 'port': 1194, 'proto': 'udp'} for i in range(1, 13)]}


def model(*tids):
    return {'channels': [{'id': 'c' + t, 'role': 'pair' if i == 0 else 'lane', 'active': t, 'table': 5201 + i, 'members': [t]}
                         for i, t in enumerate(tids)],
            'openvpn': [entry(t, i + 1) for i, t in enumerate(tids)], 'tunnels': [], 'servers': []}


AUTH, DOWN, UP = ['auth', None], ['down', None], ['up', None]
LIVE = {'poll': [UP], 'probe': [True, True]}


# a12-82: these scenarios count the account's logins and pauses with starts seconds apart; the login gap and the unclean pause are switched
# off here through the product's own settings (ovpn.login_gap / ovpn.unclean_pause = 0) - they have their own scenarios (GAP below and
# tests/test_ov_logins.py)
NO_GAP = {'login_gap': 0, 'unclean_pause': 0}


def scen(tids, steps, users=None, ovpn=None):
    return {'model': model(*tids), 'steps': steps, 'users': users or {t: 'acc' for t in tids}, 'ovpn': NO_GAP if ovpn is None else ovpn}


class Boom(Exception):
    pass


def make_app(case, d, boot, ios, starts, io0=None, said=None):
    app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda l: None)
    app.ctx.boot_id = lambda: boot
    app.ctx.secrets = {'ovpn:' + t: {'user': u, 'tid': t} for t, u in case['users'].items()}
    app.wan_up = lambda: True
    app.ovpn_caps = lambda: {'launch': 'nomgmt'}
    # a12-108: case 'said' = the codes whose lines a step reports ([code, [[k, v]...]]); otherwise nothing is said
    app.say = (lambda c, f=(): said.append([c, [list(x) for x in f]]) if c in case['said'] else None) if case.get('said') else (lambda *a: None)
    app.settings['ovpn'] = dict(app.settings['ovpn'], **(case.get('ovpn') or {}))  # a12-82: the product's own settings

    def real_io(secret, log=None, wan_up=None, launch='mgmt'):
        tid = secret['tid']
        io = ov_ovrun.FakeIO(dict((io0 or {}).get(tid) or {}))  # a12-82: io0 = the script a tunnel of a new daemon starts with
        real = io.start

        def start(entry_, idx, dev, run_dir):
            if io.s.get('boom'):
                raise Boom('start')
            starts[tid] = starts.get(tid, 0) + 1
            return real(entry_, idx, dev, run_dir)
        io.start = start
        ios[tid] = io
        return io
    ov_ovrun.RealIO = real_io
    return app


def run_py(case):
    keep = ov_ovrun.RealIO
    out = []
    try:
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, 'conf'))
            os.makedirs(os.path.join(d, 'ram'))
            for name, text in (case.get('files') or {}).items():
                with open(os.path.join(d, 'conf', name), 'w') as f:
                    json.dump(text, f)
            app, boot, ios, starts, said = None, None, {}, {}, []
            for s in case['steps']:
                del said[:]
                if app is None or s.get('restart') or s.get('boot', boot) != boot:
                    boot, ios = s.get('boot', boot), {}
                    app = make_app(case, d, boot, ios, starts, s.get('io0'), said)
                    if s.get('adopt'):
                        app._ovadopt = dict(s['adopt'])  # a12-82: what ovpn_sweep(adopt=True) found alive (ov_ovrun.live_runs)
                for tid, sc in (s.get('io') or {}).items():
                    if tid in ios:
                        ios[tid].s = sc
                        ios[tid].n = {k: 0 for k in ios[tid].n}
                before = dict(starts)
                err, res = None, None
                try:
                    if s.get('act'):
                        # a12-111 onesession: a step may carry the controller state (st: fails) and its own model (a carrier moved)
                        app.ovpn_action({'do': s['act'], 'tunnel': s['tid'], 'code': 'VPN-OWN-012'}, s.get('st') or {}, s['now'], {},
                                        s.get('model') or case['model'])
                    elif s.get('next'):
                        res = app.ovpn_next(s['now'])
                    else:
                        app.ovpn_probe(s.get('model') or case['model'], s['now'])
                except Boom:
                    err = 'boom'
                for io in ios.values():  # the scripts of a step are used up
                    io.s = {}
                until = {t: x.st['account']['until'] for t, x in app._ov.items() if (x.st.get('account') or {}).get('until')}
                out.append({'new': {t: n - before.get(t, 0) for t, n in starts.items() if n != before.get(t, 0)}, 'err': err, 'next': res,
                            'until': until, 'code': {t: c['code'] for t, c in app._ovcheck.items() if c.get('code')}})
                if case.get('sess'):  # a12-111 onesession: the members holding / opening a session after the step
                    out[-1]['sess'] = sorted(t for t, x in app._ov.items() if x.dev is not None or x.job is not None)
                if said:
                    out[-1]['said'] = [list(x) for x in said]
    finally:
        ov_ovrun.RealIO = keep
    return out


def run_lua(case):
    with tempfile.TemporaryDirectory() as d:
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        for name, text in (case.get('files') or {}).items():
            with open(os.path.join(conf, name), 'w') as f:
                json.dump(text, f)
        r = subprocess.run([LUA, str(HERE / 'ov_driver_indep.lua'), str(LIBLUA), '-'], capture_output=True, text=True, encoding='utf-8',
                           input=json.dumps(dict(case, conf=conf, ram=ram, root='', uci={}, op='ovscen')),
                           env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
        assert r.returncode == 0, r.stderr[-1500:]
        return json.loads(r.stdout)


def walk6(boot, t0):
    """Six logins of v1, one a minute (a first start, five more after a failed host; the last process stays connecting)."""
    st = [{'boot': boot, 'now': t0}]
    for i in range(1, 6):
        st.append({'now': t0 + 60 * i, 'io': {'v1': {'poll': [DOWN]}}})        # the host failed: the poll ends the job
        st.append({'now': t0 + 60 * i + 1})                                     # the next host starts
    return st


SHORT = [30, 95, 160]  # the ticks of one short boot of the reboot loops


def loop(first, n):
    return first + [{'boot': 'b%d' % k, 'now': t} for k in range(2, 2 + n) for t in SHORT]


SCENS = {
    # F79-6: a reboot keeps the pace and never adds hours
    'reboot-pace': scen(['v1'], walk6('b1', 10000) + [{'boot': 'b2', 'now': 50}, {'now': 200}, {'now': 298}, {'now': 300}]),
    'reboot-pause': scen(['v1'], [{'boot': 'b1', 'now': 50000}, {'now': 50001, 'io': {'v1': {'poll': [AUTH]}}}, {'now': 50002},
                                  {'boot': 'b2', 'now': 40}, {'now': 250}, {'now': 302}]),
    'reboot-loop-pause': scen(['v1'], loop([{'boot': 'b1', 'now': 50000}, {'now': 50001, 'io': {'v1': {'poll': [AUTH]}}}], 6)),
    'reboot-loop-pace': scen(['v1'], loop(walk6('b1', 10000), 9)),
    'late-uptime-reboot': scen(['v1'], walk6('b1', 5) + [{'boot': 'b2', 'now': 250}, {'now': 312}]),
    'daemon-restart': scen(['v1'], [{'boot': 'b1', 'now': 50000}, {'now': 50001, 'io': {'v1': {'poll': [AUTH]}}},
                                    {'now': 50100, 'restart': True}, {'now': 50300}, {'now': 50302}]),
    # the files of -79 (no boot, no base)
    'old-files': dict(scen(['v1'], [{'boot': 'b2', 'now': 40}, {'now': 250}, {'now': 341}]),
                      files={'ovpn-logins.json': [49000.5, 49900], 'ovpn-acct.json': {'v1': {'n': 1, 'until': 50300, 'last': 50000, 'hosts': ['h']}}}),
    'old-files-pace': dict(scen(['v1'], [{'boot': 'b2', 'now': 40}, {'now': 590}, {'now': 601}]),
                           files={'ovpn-logins.json': [49400, 49500, 49600, 49700, 49800, 49900]}),
    'bad-files': dict(scen(['v1'], [{'boot': 'b2', 'now': 40}]),
                      files={'ovpn-logins.json': {'boot': 'b2', 't': 'x', 'logins': ['a', None, 7]}, 'ovpn-acct.json': {'t': 3, 'accounts': {'v1': 5}, 'boot': 1}}),
    'bad-until': dict(scen(['v1'], [{'boot': 'b2', 'now': 40}, {'now': 1841}]),
                      files={'ovpn-acct.json': {'boot': 'b2', 't': 30, 'accounts': {'v1': {'n': 1, 'until': 9e9, 'last': 10, 'hosts': []}}}}),
    # AUTH_FAILED pauses the ACCOUNT: the lane (v2) of the same login waits too, another provider's login does not
    'auth-account': scen(['v1', 'v2'], [{'boot': 'b1', 'now': 100}, {'now': 101, 'io': {'v1': {'poll': [AUTH]}, 'v2': {'poll': [DOWN]}}},
                                        {'now': 103}, {'now': 103, 'next': True}, {'now': 402}]),
    'auth-next': scen(['v1', 'v2'], [{'boot': 'b1', 'now': 100}, {'now': 101, 'io': {'v1': {'poll': [DOWN]}, 'v2': {'poll': [AUTH]}}},
                                     {'now': 101, 'next': True}]),
    'auth-other-account': scen(['v1', 'v2'], [{'boot': 'b1', 'now': 100}, {'now': 101, 'io': {'v1': {'poll': [AUTH]}, 'v2': {'poll': [DOWN]}}},
                                              {'now': 103}], users={'v1': 'a', 'v2': 'b'}),
    'auth-action': scen(['v1', 'v2'], [{'boot': 'b1', 'now': 100}, {'now': 101, 'io': {'v1': {'poll': [AUTH]}, 'v2': LIVE}},
                                       {'now': 103, 'io': {'v1': {'poll': [AUTH]}}},
                                       {'now': 104, 'act': 'server', 'tid': 'v2'}, {'now': 105, 'act': 'restart', 'tid': 'v2'}]),
    'auth-restart-other-member': scen(['v1', 'v2'], [{'boot': 'b1', 'now': 100}, {'now': 101, 'io': {'v1': {'poll': [AUTH]}}},
                                                     {'now': 150, 'restart': True}]),
    'stale-success': scen(['v1', 'v2'], [{'boot': 'b1', 'now': 100}, {'now': 101, 'io': {'v1': {'poll': [AUTH]}}},
                                         {'now': 102, 'io': {'v2': LIVE}}, {'now': 103}, {'now': 402}]),
    'two-in-flight': scen(['v1', 'v2'], [{'boot': 'b1', 'now': 100}, {'now': 101, 'io': {'v1': {'poll': [AUTH]}}},
                                         {'now': 102, 'io': {'v2': {'poll': [AUTH]}}}, {'now': 402.5}]),
    'late-refusal': scen(['v1'], [{'boot': 'b1', 'now': 100}, {'now': 101, 'io': {'v1': LIVE}},
                                  {'now': 110, 'io': {'v1': {'refused': [True], 'dead': [True]}}},
                                  {'now': 111, 'io': {'v1': {'dead': [True]}}, 'act': 'server', 'tid': 'v1'}]),
    # Nano X1: an error after the login was spent; Nano X2: no process = no login
    'boom': scen(['v1'], walk6('b1', 1000)[:-1] + [{'now': 1301, 'io': {'v1': {'boom': True}}}, {'now': 1302, 'restart': True}, {'now': 1601}]),
    'nospawn': scen(['v1'], [{'boot': 'b1', 'now': 1000}]
                    + [{'now': 1001, 'io': {'v1': {'poll': [DOWN]}}}]
                    + [{'now': 1002 + 85 * i, 'io': {'v1': {'start': {'ovo1': 'VPN-OWN-120'}, 'nospawn': {'ovo1': True}}}} for i in range(7)]
                    + [{'now': 1598}]),
    # a12-82 (owner rule 1): two members of ONE account never log in back to back - the lane waits for the gap (old: both at 100)
    'gap-two-members': scen(['v1', 'v2'], [{'boot': 'b1', 'now': 100}, {'now': 101, 'io': {'v1': LIVE}}, {'now': 219}, {'now': 221}], ovpn={}),
    # a12-82 (owner rule 3, A81-13): a daemon restart adopts the live process - zero logins; without a live process the new daemon's first
    # login waits for the gap of the earlier run's login (old: a login at once, the stand 26.11 pattern)
    'restart-adopts': scen(['v1'], [{'boot': 'b1', 'now': 100}, {'now': 101, 'io': {'v1': LIVE}},
                                    {'now': 150, 'restart': True, 'adopt': {'ovo1': 4242},
                                     'io0': {'v1': {'adopt': {'ovo1': 0}, 'probe': [True, True], 'tick': [{'alive': True}]}}},
                                    {'now': 151}], ovpn={}),
    'restart-without-process': scen(['v1'], [{'boot': 'b1', 'now': 100}, {'now': 101, 'io': {'v1': LIVE}},
                                             {'now': 150, 'restart': True}, {'now': 219}, {'now': 221}], ovpn={}),
    # a12-108 (stand -106 29.11 restart82: three OpenVPN tunnels alive - the pair v1 and the lanes c2 / c3): a restart adopts the live
    # process of EVERY member, the lane-only ones too, with zero logins; a live process nobody takes is said with its reason (VPN-OWN-246:
    # twin - its member already took the other device, tunnel - no member owns the device) before it is stopped (old: stopped silently)
    'restart-adopts-lanes': dict(scen(['v1', 'v2', 'v3'], [
        {'boot': 'b1', 'now': 100}, {'now': 101, 'io': {'v1': LIVE, 'v2': LIVE, 'v3': LIVE}},
        {'now': 150, 'restart': True, 'adopt': {'ovo1': 11, 'ovo2': 12, 'ovo3': 13, 'ovo51': 14, 'ovo9': 15},
         'io0': {t: {'adopt': {d: 0}, 'probe': [True, True], 'tick': [{'alive': True}]} for t, d in (('v1', 'ovo1'), ('v2', 'ovo2'),
                                                                                                    ('v3', 'ovo3'))}},
        {'now': 151}]), said=['VPN-OWN-245', 'VPN-OWN-246']),
    # a12-108: the lane's process stands on a host the owner took out of its list while the daemon was down - adopted (leave=true), no login
    'restart-adopts-away': dict(scen(['v1', 'v2'], [
        {'boot': 'b1', 'now': 100}, {'now': 101, 'io': {'v1': LIVE, 'v2': LIVE}},
        {'now': 150, 'restart': True, 'adopt': {'ovo1': 11, 'ovo2': 12},
         'io0': {'v1': {'adopt': {'ovo1': 0}, 'probe': [True, True], 'tick': [{'alive': True}]},
                 'v2': {'adopt': {'ovo2': {'argv': ['openvpn', '--dev', 'ovo2', '--remote', '198.51.100.7', '1194', 'udp',
                                                    '--writepid', '{run}/pid']}},
                        'probe': [True, True], 'tick': [{'alive': True}]}}},
        {'now': 151}]), said=['VPN-OWN-245', 'VPN-OWN-246', 'VPN-OWN-244']),
    'busy-counts-once': scen(['v1'], [{'boot': 'b1', 'now': 100}] + [{'now': 101 + i, 'act': 'server', 'tid': 'v1'} for i in range(8)]
                             + [{'now': 120, 'io': {'v1': LIVE}}, {'now': 130, 'act': 'server', 'tid': 'v1'}]),
}


class Scenarios(unittest.TestCase):
    maxDiff = None

    def new(self, name):
        return [s['new'] for s in run_py(SCENS[name])]

    def test_reboot_keeps_the_pace(self):
        n = self.new('reboot-pace')
        self.assertEqual(sum(x.get('v1', 0) for x in n[:-4]), 6)
        self.assertEqual(n[-4:], [{}, {}, {}, {'v1': 1}])  # the old code logged in at once after the reboot (the 7th within 6 min); due: the first login was 301 s old at the last write

    def test_reboot_never_turns_a_pause_into_hours(self):
        self.assertEqual(self.new('reboot-pause'), [{'v1': 1}, {}, {}, {}, {}, {'v1': 1}])  # old: until uptime 50301 s = 14 hours

    def test_repeated_reboots_never_restart_the_wait(self):
        for name, boots, least in (('reboot-loop-pause', 6, 300), ('reboot-loop-pace', 9, 299)):
            later = self.new(name)[-3 * boots:]
            i = next((k for k, x in enumerate(later) if x), None)
            self.assertIsNotNone(i, name)                    # old: the pause is never over, whatever the number of reboots
            ran = i // 3 * SHORT[-1] + SHORT[i % 3]          # the seconds the router ran since the first reboot
            self.assertGreaterEqual(ran, least - 1, name)    # never early
            self.assertLessEqual(ran, least + 4 * ov_ovpn.SAVE_EVERY + 100, name)  # late by less than one SAVE_EVERY step a boot

    def test_a_short_boot_before(self):
        # the last write at 306, the first login 301 s before it: due at uptime 299. old: 5 logins «of this boot» at 250 = the 7th login
        self.assertEqual(self.new('late-uptime-reboot')[-2:], [{}, {'v1': 1}])

    def test_gap_between_members_of_one_account(self):
        self.assertEqual(self.new('gap-two-members'), [{'v1': 1}, {}, {}, {'v2': 1}])  # old: [{'v1': 1, 'v2': 1}, ...]

    def test_a_daemon_restart_costs_no_login(self):
        out = run_py(SCENS['restart-adopts'])
        self.assertEqual([s['new'] for s in out], [{'v1': 1}, {}, {}, {}])  # old: the live process killed and a new login at 150
        self.assertEqual(out[2]['code'], {})                               # adopted and alive: no failure code
        self.assertEqual(self.new('restart-without-process'), [{'v1': 1}, {}, {}, {}, {'v1': 1}])  # the gap of the login at 100

    def test_a_daemon_restart_keeps_the_exact_pause(self):
        self.assertEqual(self.new('daemon-restart'), [{'v1': 1}, {}, {}, {}, {'v1': 1}])

    def test_the_files_of_79(self):
        self.assertEqual(self.new('old-files'), [{}, {}, {'v1': 1}])          # at most the pause itself (300 s) after the start, not 14 h
        self.assertEqual(self.new('old-files-pace'), [{}, {}, {'v1': 1}])     # at most 10 min after the boot
        self.assertEqual(self.new('bad-files'), [{'v1': 1}])
        self.assertEqual(self.new('bad-until'), [{}, {'v1': 1}])

    def test_auth_failed_pauses_the_whole_account(self):
        out = run_py(SCENS['auth-account'])
        self.assertEqual([x['new'] for x in out], [{'v1': 1, 'v2': 1}, {}, {}, {}, {'v1': 1, 'v2': 1}])  # old: v2 logged in at 103
        self.assertEqual(out[2]['until'], {'v1': 401, 'v2': 401})
        self.assertEqual(out[3]['next'], {'v1': False, 'v2': False})
        self.assertEqual(run_py(SCENS['auth-next'])[2]['next'], {'v1': False, 'v2': False})  # the golden rule sees it in the same tick
        self.assertEqual(self.new('auth-other-account'), [{'v1': 1, 'v2': 1}, {}, {'v2': 1}])

    def test_the_pause_holds_a_rotation_a_restart_and_a_daemon_restart(self):
        self.assertEqual(self.new('auth-action'), [{'v1': 1, 'v2': 1}, {}, {}, {}, {}])
        self.assertEqual(self.new('auth-restart-other-member'), [{'v1': 1, 'v2': 1}, {}, {}])

    def test_logins_under_way(self):
        self.assertEqual(self.new('stale-success'), [{'v1': 1, 'v2': 1}, {}, {}, {}, {'v1': 1}])
        out = run_py(SCENS['two-in-flight'])
        self.assertEqual(out[2]['until']['v2'], 402)  # the same refusal: 300 s, not the 600 s step
        self.assertEqual(out[3]['new'], {'v1': 1, 'v2': 1})

    def test_a_session_refused_after_connected(self):
        out = run_py(SCENS['late-refusal'])
        self.assertEqual([x['new'] for x in out], [{'v1': 1}, {}, {}, {}])    # old: the rotation logged in 1 s after the refusal
        self.assertEqual(out[2]['until'], {'v1': 410})

    def test_x1_an_error_never_loses_the_login(self):
        out = run_py(SCENS['boom'])
        self.assertIn('boom', [x['err'] for x in out])
        self.assertEqual([x['new'] for x in out][-2:], [{}, {'v1': 1}])       # 5 logins + the broken start: the next one waits until 1600

    def test_x2_no_process_no_login(self):
        out = run_py(SCENS['nospawn'])
        self.assertEqual(out[-1]['new'], {'v1': 1})                            # old: VPN-OWN-174 until 1600 - 7 logins that never were
        out = run_py(SCENS['busy-counts-once'])
        self.assertEqual([x['new'] for x in out], [{'v1': 1}] + [{}] * 9 + [{'v1': 1}])  # an adopted job is no second login

    def test_a12_108_every_live_process_adopted_or_said(self):
        out = run_py(SCENS['restart-adopts-lanes'])
        self.assertEqual([s['new'] for s in out], [{'v1': 1, 'v2': 1, 'v3': 1}, {}, {}, {}])  # zero logins at the restart
        said = out[2]['said']
        self.assertEqual([f for c, f in said if c == 'VPN-OWN-245'],
                         [[['dev', 'ovo%d' % n], ['host', '192.0.2.%d' % (n * 20 + 1)], ['idx', 0], ['tunnel', 'v%d' % n]] for n in (1, 2, 3)])
        # old: no line - the two left-over processes were stopped without a word
        self.assertEqual([f for c, f in said if c == 'VPN-OWN-246'],
                         [[['dev', 'ovo51'], ['tunnel', 'v1'], ['why', 'twin']], [['dev', 'ovo9'], ['why', 'tunnel']]])

    def test_a12_108_a_host_that_left_the_list_is_adopted(self):
        out = run_py(SCENS['restart-adopts-away'])
        self.assertEqual([s['new'] for s in out], [{'v1': 1, 'v2': 1}, {}, {}, {}])  # old: v2 refused (246 why=host), a new login later
        self.assertIn(['VPN-OWN-245', [['dev', 'ovo2'], ['host', '198.51.100.7'], ['idx', 12], ['leave', True], ['tunnel', 'v2']]],
                      out[2]['said'])
        self.assertEqual([c for c, f in out[2]['said'] + out[3].get('said', []) if c != 'VPN-OWN-245'], [])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_alike(self):
        for name, case in SCENS.items():
            py = json.loads(json.dumps(run_py(case)))
            self.assertEqual(run_lua(case), py, name)


PROBES = [('ovo1', ['1.1.1.1', '9.9.9.9']), ('ovo51', ['1.1.1.1', '9.9.9.9', '8.8.8.8']), ('ovo1', '1.1.1.1'), ('ovo1', ['1.1.1.1']),
          ('ovo1', ['x; reboot', '9.9.9.9']), ('eth0', ['1.1.1.1']), ('ovo1', []), ('ovo1', None), ('ovo1', ['1.1.1.1', '$(id)'])]
LINES = ['2026-11-25 20:00:00 Initialization Sequence Completed', 'Inactivity timeout (--ping-restart), restarting',
         'SIGTERM received, sending exit notification to peer', 'SIGTERM[soft,exit-with-notification] received, process exiting']

LUA_PURE = r'''
package.path=arg[1]..'/?.lua;'..package.path
local json=require('cjson')
local P,N,O=require('ov_ovprof'),require('ov_ovnm'),require('ov_ovpn')
local out={probes={},lines={},argv={}}
for _,p in ipairs(json.decode(arg[2])) do
  local t=p[2]
  if t==json.null then t=nil end
  out.probes[#out.probes+1]=P.probe_argv(p[1],t) or json.null
end
local s=N.session('192.0.2.1',1194)
for _,l in ipairs(json.decode(arg[3])) do
  local v
  s,v=N.line(s,l)
  out.lines[#out.lines+1]=v and {v.code,v.decide==true} or json.null
end
out.argv=N.argv({dev='ovo1',host='192.0.2.1',port=1194,proto='udp',ca='/tmp/ca'},'/tmp/x')
out.un=#O.unstarted(O.started(O.started({},5),9),9).logins
io.write(json.encode(out))
'''


class NoOwnLogin(unittest.TestCase):
    def pure(self):
        s, lines = ov_ovnm.session('192.0.2.1', 1194), []
        for ln in LINES:
            s, v = ov_ovnm.line(s, ln)
            lines.append([v['code'], v.get('decide') is True] if v else None)
        return {'probes': [ov_ovprof.probe_argv(d, t) for d, t in PROBES], 'lines': lines,
                'argv': ov_ovnm.argv({'dev': 'ovo1', 'host': '192.0.2.1', 'port': 1194, 'proto': 'udp', 'ca': '/tmp/ca'}, '/tmp/x')[0],
                'un': len(ov_ovpn.unstarted(ov_ovpn.started(ov_ovpn.started({}, 5), 9), 9)['logins'])}

    def test_a_soft_restart_is_an_exit(self):
        # lab (openvpn 2.6.23 and 2.5.1): a restart pushed by the server -> the process logged in again by itself (1 -> 2 logins); with
        # --remap-usr1 SIGTERM it exits (1 -> 1). The management launch is held by --management-hold and stays as it was
        a = self.pure()['argv']
        self.assertEqual(a[a.index('--remap-usr1') + 1], 'SIGTERM')
        self.assertNotIn('--remap-usr1', ov_ovpn.argv(ov_ovnm.probe_spec(), '/tmp/x')[0])
        self.assertIn('--remap-usr1', ov_ovnm.probe_argv('nomgmt', '/tmp/x'))  # the caps probe proves the binary takes it

    def test_the_end_is_seen_before_the_exit_notice(self):
        self.assertEqual(self.pure()['lines'], [[C('OWN-OVPN-CONNECTED'), False], None, [C('OWN-OVPN-PING-RESTART'), True], None])
        s = ov_ovnm.stopping(ov_ovnm.session('192.0.2.1', 1194))
        self.assertIsNone(ov_ovnm.line(s, LINES[2])[1])  # our own stop is no failure

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_alike(self):
        r = subprocess.run([LUA, '-', str(LIBLUA), json.dumps(PROBES), json.dumps(LINES)], input=LUA_PURE, capture_output=True, text=True,
                           encoding='utf-8', timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertEqual(json.loads(r.stdout), json.loads(json.dumps(self.pure())))


class TwoTargets(unittest.TestCase):
    """One lost packet / one silent target is no failed OpenVPN probe (both targets at once, the first answer wins, like WireGuard)."""

    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        ping = os.path.join(self.d.name, 'ping')
        with open(ping, 'w') as f:
            # a silent target answers nothing for $SILENT s (its ping's own wait); an answering one after 0.05 s
            f.write('#!/bin/sh\nfor a in "$@"; do last=$a; done\ncase " $ANSWERS " in *" $last "*) sleep 0.05; exit 0;; esac\n'
                    'sleep ${SILENT:-1}; exit 1\n')
        os.chmod(ping, os.stat(ping).st_mode | stat.S_IXUSR)

    def tearDown(self):
        self.d.cleanup()

    def probe(self, twin, answers, shell=None, silent=1):
        env = dict(os.environ, PATH=self.d.name + os.pathsep + os.environ['PATH'], ANSWERS=answers, SILENT=str(silent))
        if twin == 'py':
            keep = dict(os.environ)
            os.environ.update(env)
            try:
                t0 = time.monotonic()
                ok = ov_ovrun.RealIO({}).probe('ovo1', ['1.1.1.1', '9.9.9.9'], 1)
                return ok, time.monotonic() - t0
            finally:
                os.environ.clear()
                os.environ.update(keep)
        t0 = time.monotonic()
        if twin == 'sh':
            argv = ov_ovprof.probe_argv('ovo1', ['1.1.1.1', '9.9.9.9'])
            return subprocess.run([shell] + argv[1:], env=env, timeout=20).returncode == 0, time.monotonic() - t0
        r = subprocess.run([LUA, '-e', "package.path='%s/?.lua;'..package.path;local R=require('ov_ovrun');"
                            "os.exit(R.RealIO({}):probe('ovo1',{'1.1.1.1','9.9.9.9'},1) and 0 or 3)" % LIBLUA], env=env, timeout=20)
        self.assertIn(r.returncode, (0, 3))
        return r.returncode == 0, time.monotonic() - t0

    # a12-110 (the gate blocker of every branch, 30.11: test_lua took 1.2-2.1 s against `< 0.9` on the loaded laptop - the bound measured the
    # host's process start, not the probe): what the test guards is ORDER, not speed - (1) one answer is enough: the probe returns when the
    # first target answers and never waits for the silent one; (2) the two pings run at once: with both silent the probe waits ONE ping
    # wait, not two. The silent ping's wait is now long (WAIT_SILENT s) and each bound sits in the middle between the right and the wrong
    # behaviour: (1) right = 0.05 s + the start of the twin, wrong >= WAIT_SILENT; (2) right = WAIT_BOTH + start, wrong >= 2 x WAIT_BOTH.
    # The margin (>= 1.5 s over the right answer) absorbs a loaded host; the meaning of the test is unchanged.
    WAIT_SILENT = 6.0
    WAIT_BOTH = 3.0

    def check(self, *twin):
        for answers, want in (('1.1.1.1 9.9.9.9', True), ('1.1.1.1', True), ('9.9.9.9', True), ('', False)):
            for _ in range(3 if want else 1):
                silent = self.WAIT_SILENT if want else self.WAIT_BOTH
                ok, took = self.probe(twin[0], answers, *twin[1:], silent=silent)
                self.assertEqual(ok, want, (twin, answers))
                if want:
                    self.assertLess(took, self.WAIT_SILENT - 1.5, (twin, answers, 'waited for the silent target'))
                else:
                    self.assertLess(took, 2 * self.WAIT_BOTH - 1.5, (twin, answers, 'the two pings ran one after the other'))
                    self.assertGreaterEqual(took, self.WAIT_BOTH - 0.1, (twin, answers, 'did not wait for the ping'))

    def test_py(self):
        self.check('py')

    def test_every_shell(self):
        for sh in [x for x in (shutil.which('dash'), shutil.which('bash')) if x]:
            self.check('sh', sh)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua(self):
        self.check('lua')

    def test_the_module_gives_both_targets(self):
        got = []
        keep = ov_ovrun.Tunnel

        class T(keep):
            def __init__(self, e, table, secret, base, target, **k):
                got.append(target)
                super().__init__(e, table, secret, base, target, **k)
        ov_ovrun.Tunnel = T
        try:
            run_py(scen(['v1'], [{'boot': 'b1', 'now': 1}]))
        finally:
            ov_ovrun.Tunnel = keep
        self.assertEqual(got, [['1.1.1.1', '9.9.9.9']])


if __name__ == '__main__':
    unittest.main()
