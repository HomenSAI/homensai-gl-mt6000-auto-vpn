# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, Fable review 22.11 (private/codex-review/FABLE-REVIEW-20261122.md), both twins:
- F-M2: the return to GL waits for a PROVEN GL VPN route. Clients that were up at the copy must all be up again; none
  was up -> one of the GL clients with autostart (uci auto not '0') must come up; no such client -> the wait never
  passes (a WAN default route in main is NOT a GL VPN route), the restore fails and our kill switch stays.
- F-M3: the gate while on needs GATE_CONFIRM (3) consecutive confirmed refusals before restore('tick-gate'), read
  GATE_CONFIRM_GAP s apart inside one check (the daemon and a one-shot `tick` alike); a good reading ends the check. A refusal resting on a fact that could not be read (uci rc other than 0/1, a file
  read failing other than «no such file», sha256 not read) is VPN-OWN-143 OWN-GATE-UNREADABLE: no restore, the count
  starts again."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_gate  # noqa: E402
import ov_main  # noqa: E402
import ov_plan  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
WAN = json.dumps([{'dst': 'default', 'gateway': '192.0.2.1', 'dev': 'eth0'}])
UP = json.dumps({'up': True})
DOWN = json.dumps({'up': False})
OFF, OFFLOAD, UNREAD = C('OWN-OFF'), C('OWN-GATE-OFFLOAD'), C('OWN-GATE-UNREADABLE')


def fake_run(answers, calls):
    def run(argv, *a, **k):
        calls.append(list(argv))
        for w1, w2, rc, out in answers:
            if argv[0] == w1 and (w2 is None or w2 in (argv[-1], argv[1] if len(argv) > 1 else None,
                                                       argv[2] if len(argv) > 2 else None)):
                return rc, out, ''
        return 0, '', ''
    return run


class Ctx:
    def __init__(self, answers, calls):
        self.run = fake_run(answers, calls)


def run_py(case):
    out = {}
    if case['cmd'] == 'restore_steps':
        r = ov_plan.gl_restore_steps(case['backup'], ov_plan.after({'links': [], 'peers': [], 'routes': [], 'rules': [],
                                                                     'owned': [], 'lanes': []}))
        w = [s for s in r['steps'] if s['kind'] == 'wait']
        out.update({'code': r['code'], 'ifaces': w[0]['ifaces'], 'any_of': w[0]['any_of']})
    elif case['cmd'] == 'route_up':
        calls = []
        out['up'] = ov_exec.gl_route_up(Ctx(case['answers'], calls), case['ifaces'], case['any_of'], bool(case.get('final')),
                                        bool(case.get('late')))
        out['ip_asked'] = any(c[0] == 'ip' for c in calls)
    elif case['cmd'] == 'confirmed':
        out['codes'] = ov_gate.confirmed({'reasons': case['reasons']}, case['unread'])
    else:
        said = []
        app = ov_main.App(case['conf'], case['ram'], out=lambda line: said.append(line.split()[0] if line else None))
        calls = []
        app.ctx.run = fake_run(case.get('answers') or [], calls)
        app.ctx.sleep = lambda s: None
        app.wan_mtu_read = lambda: None
        if case['cmd'] == 'facts':
            f = app.gate_facts()
            out.update({'unread': f['unread'], 'setting': f['setting'], 'offload': f['offload']})
        else:  # tick_seq
            seq = iter(case['gates'])
            state = {'n': 0, 'last': None}

            def gate(boot=False):
                state['n'] += 1
                state['last'] = next(seq, state['last'])
                g = state['last']
                return {'ok': g['ok'], 'code': (g['reasons'] or ['VPN-OWN-050'])[0], 'reasons': g['reasons'],
                        'unread': g['unread']}
            app.gate = gate
            out['restores'] = []
            app.restore = lambda why: out['restores'].append(why) or 'VPN-OWN-058'
            out['codes'] = [app.tick_gate(t) for t in case['times']]
            out.update({'reads': state['n'], 'frozen': app._frozen, 'said': [s for s in said if s]})
    return out


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_fable.lua'), str(PKG / 'lua')], input=json.dumps(case),
                       capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-800:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    for k in ('ifaces', 'any_of', 'codes', 'restores', 'said', 'unread'):
        if out.get(k) == {}:
            out[k] = []  # cjson: an empty table is {}
    return out


def gate(ok, reasons=(), unread=()):
    return {'ok': ok, 'reasons': list(reasons), 'unread': list(unread)}


class Mixin:
    drive = None

    def dirs(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        conf, ram = os.path.join(d.name, 'conf'), os.path.join(d.name, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        with open(os.path.join(conf, 'mode.json'), 'w', encoding='utf-8') as f:
            f.write('{"mode": "on"}')
        return {'conf': conf, 'ram': ram}

    # F-M2 -----------------------------------------------------------------------------------------------------------
    def test_restore_waits_for_autostart_clients_when_none_was_up(self):
        b = {'schema': 1, 'links': [], 'up': [],
             'clients': [{'iface': 'wgclient', 'auto': None}, {'iface': 'ovpnclient', 'auto': '0'},
                         {'iface': 'wgclient2', 'auto': '1'}]}
        r = self.drive({'cmd': 'restore_steps', 'backup': b})
        self.assertEqual((r['code'], r['ifaces'], r['any_of']), (C('OWN-GL-RESTORE'), [], ['wgclient', 'wgclient2']))
        b2 = dict(b, up=['wgclient'])
        r = self.drive({'cmd': 'restore_steps', 'backup': b2})
        self.assertEqual((r['ifaces'], r['any_of']), (['wgclient'], ['wgclient2']))

    def test_wan_default_route_proves_only_when_no_gl_vpn_can_come_up(self):
        # Opus 22.11 OP-H1 (this test pinned the opposite: gl_route_up({}, {}) was always False, so a return to GL without
        # a GL VPN client at the copy could never finish): nothing was up and no autostart client = the original state is
        # «no GL VPN up» and the default route in main proves it
        wan = [['ip', None, 0, WAN]]
        r = self.drive({'cmd': 'route_up', 'answers': wan, 'ifaces': [], 'any_of': []})
        self.assertEqual((r['up'], r['ip_asked']), (True, True))
        r = self.drive({'cmd': 'route_up', 'answers': [['ip', None, 0, '[]']], 'ifaces': [], 'any_of': []})
        self.assertFalse(r['up'])  # no default route: nothing proven
        # an autostart client that is down: wait for it, the default route counts only when the wait is over
        down = wan + [['ubus', 'network.interface.wgclient', 0, DOWN]]
        r = self.drive({'cmd': 'route_up', 'ifaces': [], 'any_of': ['wgclient'], 'answers': down})
        self.assertEqual((r['up'], r['ip_asked']), (False, False))
        r = self.drive({'cmd': 'route_up', 'ifaces': [], 'any_of': ['wgclient'], 'answers': down, 'final': True})
        self.assertTrue(r['up'])
        # clients that WERE up must come up: the default route never replaces them (only in an interrupted transition)
        r = self.drive({'cmd': 'route_up', 'ifaces': ['wgclient'], 'any_of': [], 'answers': down, 'final': True})
        self.assertFalse(r['up'])
        r = self.drive({'cmd': 'route_up', 'ifaces': ['wgclient'], 'any_of': [], 'answers': down, 'final': True,
                        'late': True})
        self.assertTrue(r['up'])
        r = self.drive({'cmd': 'route_up', 'ifaces': ['wgclient'], 'any_of': [], 'answers': down, 'late': True})
        self.assertFalse(r['up'])  # late_default counts only at the end of the wait

    def test_one_autostart_client_up_proves_the_route(self):
        ans = [['ubus', 'network.interface.wgclient', 0, DOWN], ['ubus', 'network.interface.wgclient2', 0, UP]]
        r = self.drive({'cmd': 'route_up', 'answers': ans, 'ifaces': [], 'any_of': ['wgclient', 'wgclient2']})
        self.assertTrue(r['up'])
        bad = [['ubus', 'network.interface.wgclient2', 1, '']]
        self.assertFalse(self.drive({'cmd': 'route_up', 'answers': bad, 'ifaces': [], 'any_of': ['wgclient2']})['up'])

    def test_clients_that_were_up_must_all_be_up(self):
        ans = [['ubus', 'network.interface.a', 0, UP], ['ubus', 'network.interface.b', 0, DOWN],
               ['ubus', 'network.interface.c', 0, UP]]
        self.assertFalse(self.drive({'cmd': 'route_up', 'answers': ans, 'ifaces': ['a', 'b'], 'any_of': ['c']})['up'])
        self.assertTrue(self.drive({'cmd': 'route_up', 'answers': ans, 'ifaces': ['a'], 'any_of': []})['up'])

    # F-M3 -----------------------------------------------------------------------------------------------------------
    def test_confirmed_drops_refusals_on_unread_facts(self):
        r = self.drive({'cmd': 'confirmed', 'reasons': [OFF, OFFLOAD], 'unread': ['setting']})
        self.assertEqual(r['codes'], [OFFLOAD])
        r = self.drive({'cmd': 'confirmed', 'reasons': [OFF], 'unread': ['setting']})
        self.assertEqual(r['codes'], [])
        r = self.drive({'cmd': 'confirmed', 'reasons': [C('OWN-GATE-TOOLS')], 'unread': ['board']})
        self.assertEqual(r['codes'], [C('OWN-GATE-TOOLS')])

    def test_facts_unread_vs_not_set(self):
        # a72c B0/B4: «setting» is the module's own settings.json (no uci read, nothing to be unread) and «auto_on» is the product's
        # real state (ubus / the product's files; no files = Auto is not running) - only the flow offloading keys are uci facts now
        d = self.dirs()
        r = self.drive(dict(d, cmd='facts', answers=[['uci', None, 255, '']]))  # the command did not start
        self.assertEqual(r['setting'], None)
        self.assertEqual(r['unread'], ['offload'])
        r = self.drive(dict(d, cmd='facts', answers=[['uci', None, 1, '']]))  # rc 1 = not set: a read value
        self.assertEqual(r['unread'], [])
        r = self.drive(dict(d, cmd='facts', answers=[['uci', 'firewall.@defaults[0].flow_offloading', 0, '1\n'],
                                                     ['uci', None, 255, '']]))
        self.assertEqual((r['offload'], r['unread']), (True, []))
        with open(os.path.join(d['conf'], 'settings.json'), 'w', encoding='utf-8') as f:
            f.write('{"full_control": true, "full_control_consent": 1}')
        r = self.drive(dict(d, cmd='facts', answers=[]))
        self.assertEqual(r['setting'], 'on')

    def test_a111_mediatek_hnat_is_offload_too(self):
        # a12-111 (MT6000-COMPAT-111 3.2, never direct): GL's «Hardware Acceleration» = mtkhnat.global.enable; a bound PPE flow
        # passes netfilter / ip rule like flow offloading -> the same fact (VPN-OWN-049 at the enable, at boot and every 30 s)
        d = self.dirs()
        HN = 'mtkhnat.global.enable'
        r = self.drive(dict(d, cmd='facts', answers=[['uci', HN, 0, '1\n'], ['uci', None, 1, '']]))
        self.assertEqual((r['offload'], r['unread']), (True, []))  # HNAT on = refused / back to GL
        r = self.drive(dict(d, cmd='facts', answers=[['uci', HN, 1, ''], ['uci', None, 1, '']]))
        self.assertEqual((r['offload'], r['unread']), (False, []))  # no such option (no mtkhnat package) = off
        r = self.drive(dict(d, cmd='facts', answers=[['uci', HN, 0, '0\n'], ['uci', None, 1, '']]))
        self.assertEqual((r['offload'], r['unread']), (False, []))  # the MT3000 / MT6000 as prepared (0)
        r = self.drive(dict(d, cmd='facts', answers=[['uci', HN, 255, ''], ['uci', None, 1, '']]))
        self.assertEqual((r['offload'], r['unread']), (False, ['offload']))  # not read = no confirmed «off»
        r = self.drive(dict(d, cmd='facts', answers=[['uci', HN, 255, ''], ['uci', 'firewall.@defaults[0].flow_offloading', 0, '1\n'],
                                                     ['uci', None, 1, '']]))
        self.assertEqual((r['offload'], r['unread']), (True, []))  # one key read as on = offload confirmed on

    def test_three_confirmed_refusals_before_restore(self):
        d = self.dirs()
        r = self.drive(dict(d, cmd='tick_seq', gates=[gate(False, [OFFLOAD])], times=[0, 2, 30]))
        self.assertEqual(r['codes'], ['VPN-OWN-058', None, 'VPN-OWN-058'])  # GL could not take over: retried in 30 s
        self.assertEqual(r['restores'], ['tick-gate', 'tick-gate'])
        self.assertEqual(r['reads'], 6)  # three readings in each check, none between the checks
        self.assertEqual(r['said'], [OFFLOAD] * 6)
        self.assertTrue(r['frozen'])  # the restore stub leaves the mode on: kill switch kept, kernel frozen

    def test_a_good_reading_ends_the_check(self):
        d = self.dirs()
        gs = [gate(False, [OFFLOAD]), gate(False, [OFFLOAD]), gate(True), gate(False, [OFFLOAD]),
              gate(False, [OFFLOAD]), gate(True)]
        r = self.drive(dict(d, cmd='tick_seq', gates=gs, times=[0, 2, 30]))
        self.assertEqual((r['restores'], r['codes'], r['reads']), ([], [None] * 3, 6))

    def test_unread_fact_is_its_own_state_and_never_restores(self):
        d = self.dirs()
        gs = [gate(False, [OFFLOAD]), gate(False, [OFF], ['setting']), gate(False, [OFFLOAD]), gate(True)]
        r = self.drive(dict(d, cmd='tick_seq', gates=gs, times=[0, 30]))
        self.assertEqual(r['restores'], [])
        self.assertEqual(r['said'], [OFFLOAD, UNREAD, OFFLOAD])
        r = self.drive(dict(d, cmd='tick_seq', gates=[gate(False, [OFF], ['setting'])], times=[0, 2, 30, 60, 90]))
        self.assertEqual((r['restores'], r['reads'], r['frozen']), ([], 4, False))  # 30 s cadence, no restore


class Python(Mixin, unittest.TestCase):
    drive = staticmethod(run_py)

    def test_code_143_is_the_next_free(self):
        self.assertEqual(C('OWN-GATE-UNREADABLE'), 'VPN-OWN-143')
        self.assertEqual(ov_codes.CODES['VPN-OWN-143']['number'], '005-015-143')
        self.assertEqual(ov_main.GATE_CONFIRM, 3)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class Lua(Mixin, unittest.TestCase):
    drive = staticmethod(run_lua)


if __name__ == '__main__':
    unittest.main()
