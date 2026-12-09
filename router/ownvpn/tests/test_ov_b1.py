# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Б part 1 (phase Ф4): the mode gate, the OpenVPN members of the controller, the ovoN conntrack
cleanup, the executor as a hot reserve.

- ov_cases_b1.json is exactly what the Python reference produces now (gen_ov_cases_b1.build());
- the mode is OFF by default: no setting / setting off -> VPN-OWN-129; on without the CURRENT warning version -> 130;
- only an OpenVPN member whose last check was 'alive' on an ovoN device feeds desired 'ovpn_dev'; a pair switch to an
  OpenVPN member that is not alive is refused (VPN-OWN-131), a WG member is never refused by this rule;
- the pair OpenVPN -> WG deletes the conntrack entries of the ovoN address (not when the WG address is the same, not
  when the user setting conntrack_old is off, not when the address is unknown);
- a hot reserve (Tunnel table None) connects and probes through its own device but never touches a channel route;
- the Lua twin answers every shared case like Python (ov_driver_b1.lua; skipped without lua5.1 + cjson)."""
import json
from pathlib import Path
import os
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_b1 as G  # noqa: E402
import ov_codes  # noqa: E402
import ov_main  # noqa: E402

R = G.R
CASES_PATH = HERE / 'ov_cases_b1.json'
CASES = json.loads(CASES_PATH.read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
norm = __import__('test_ov_core').norm
C = ov_codes.code


def named(key, name):
    return next(x for x in CASES[key] if x['name'] == name)['out']


def conntrack(plan):
    return [s['argv'][-1] for s in plan['steps'] if s['kind'] == 'cmd' and s['argv'][0] == 'conntrack']


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(json.loads(json.dumps(G.build()))), norm(CASES),
                         'ov_cases_b1.json is stale: run python router/ownvpn/tests/gen_ov_cases_b1.py')


class ModeGate(unittest.TestCase):
    def test_off_by_default(self):
        self.assertIs(ov_main.SETTINGS['full_control'], False)
        self.assertEqual(ov_main.SETTINGS['full_control_consent'], 0)
        a = CASES['allowed']
        self.assertEqual([x['code'] for x in a[:3]], [C('OWN-MODE-NOT-ALLOWED')] * 3)
        self.assertEqual([x['code'] for x in a[3:8]], [C('OWN-CONSENT-MISSING')] * 5)
        self.assertEqual(a[8]['code'], C('OWN-MODE-NOT-ALLOWED'))
        self.assertEqual(a[9], {'ok': True, 'code': None})
        self.assertEqual([x['ok'] for x in a].count(True), 1)

    def test_warning_text(self):
        for lang, words in (('ru', ('GL', 'облако', 'возвращает', 'IPv6')), ('en', ('GL', 'cloud', 'back', 'IPv6'))):
            for w in words:
                self.assertIn(w, CASES['warning'][lang])


class OpenVPNMembers(unittest.TestCase):
    def test_members_alive_refused(self):
        self.assertEqual(CASES['members'], {'pair': ['v1'], 'pair-ov': ['v1']})
        self.assertEqual(CASES['is_ovpn'], [False, True, False, False])
        self.assertEqual(CASES['alive'], [{}, {'v1': 'ovo1'}, {}, {}, {}, {'v1': 'ovo51', 'v2': 'ovo2'}])
        n = len(CASES['checks_in'])
        r = CASES['refused']
        self.assertEqual(r[:n], [C('OWN-OVPN-RESERVE-NOT-ALIVE'), None] + [C('OWN-OVPN-RESERVE-NOT-ALIVE')] * 3 + [None])
        self.assertEqual(r[n:], [None] * n)

    def test_addr(self):
        self.assertEqual(CASES['addr'][0], {'ovo1': ['10.8.0.6/24'], 'ovo2': ['10.9.0.2/32']})
        self.assertEqual(CASES['addr'][1:], [{}, {}, {}, {}])


class Conntrack(unittest.TestCase):
    def test_ovpn_to_wg(self):
        self.assertEqual(named('desired', 'ovpn-active-addr')['ovpn_addr'], {'ovo1': ['10.8.0.6/24']})
        self.assertEqual(conntrack(named('plans', 'ovpn-to-wg-conntrack')), ['10.8.0.6'])
        self.assertEqual(conntrack(named('plans', 'ovpn-to-wg-same-address-kept')), [])
        self.assertEqual(conntrack(named('plans', 'ovpn-to-wg-setting-off')), [])
        self.assertEqual(conntrack(named('plans', 'ovpn-to-wg-no-address-known')), [])
        p = named('plans', 'ovpn-to-wg-conntrack')['steps']
        i_rt = next(i for i, s in enumerate(p) if s['kind'] == 'cmd' and s['argv'][:3] == ['ip', 'route', 'replace']
                    and 'ovw1' in s['argv'])
        i_ct = next(i for i, s in enumerate(p) if s['kind'] == 'cmd' and s['argv'][0] == 'conntrack')
        self.assertLess(i_rt, i_ct)  # the traffic moved first, then the old NAT entries go


class HotReserve(unittest.TestCase):
    def test_no_channel_route(self):
        for c in CASES['reserve']:
            for x in c['out']['trace']:
                if x[0] == 'cmd':
                    self.assertFalse(x[1][:3] == ['ip', 'route', 'replace'] and 'table' in x[1]
                                     and x[1][x[1].index('table') + 1] == str(G.G3.TABLE), (c['name'], x))
                    self.assertFalse(x[1][:3] == ['ip', 'route', 'del'] and str(G.G3.TABLE) in x[1], (c['name'], x))
        o = named('reserve', 'reserve-connect-check-down')
        self.assertEqual((o['out'][0]['ok'], o['out'][1][0], o['procs']), (True, 'alive', []))
        o = named('reserve', 'reserve-switch-mbb')
        self.assertEqual((o['dev'], o['procs'], o['out'][1]['code']), ('ovo51', ['ovo51'], C('OWN-OVPN-SWITCH')))
        o = named('reserve', 'reserve-probe-fail-hold')
        self.assertEqual((o['out'][0]['ok'], o['out'][0]['hold']['code']), (False, C('OWN-OVPN-HOST-PAUSE')))


class AsyncJob(unittest.TestCase):
    """Stage Б part 2: the controller tick never waits for CONNECTED (ov_ovrun POLL_WAIT, not CONNECT_WAIT)."""

    def test_no_blocking_wait(self):
        for c in CASES['async']:
            if c['name'] != 'async-mbb-switch':  # its first connect is the synchronous tool path on purpose
                self.assertFalse([x for x in c['out']['trace'] if x[0] == 'wait'], c['name'])

    def test_results(self):
        o = named('async', 'async-first-start-ok')
        self.assertEqual([x and x.get('pending') for x in o['out'][:2]], [True, True])
        self.assertEqual((o['out'][2]['ok'], o['out'][2]['gen'], o['out'][3][0], o['out'][4], o['job']),
                         (True, 1, 'alive', None, False))
        o = named('async', 'async-timeout-hold')
        self.assertTrue(o['out'][2]['pending'])  # 29 s: still connecting
        self.assertEqual((o['out'][3]['code'], o['out'][3]['hold']['code']),
                         (C('OWN-OVPN-TLS-ERROR'), C('OWN-OVPN-HOST-PAUSE')))
        self.assertEqual(o['out'][4]['code'], C('OWN-OVPN-HOST-PAUSE'))
        self.assertEqual(o['procs'], [])  # the silent process was stopped
        o = named('async', 'async-busy')
        self.assertEqual([x.get('busy') for x in o['out']], [None, True, True])
        self.assertEqual([x for x in o['trace'] if x[0] == 'start'], [['start', 'ovo1', 0]])
        o = named('async', 'async-down-cancels')
        self.assertEqual((o['out'][2], o['out'][3]['gen'], o['gen']), (None, 3, 3))
        o = named('async', 'async-mbb-switch')
        self.assertEqual(o['out'][2], ['wait', None])  # a12-73 break-before-make: the old process is stopped, the new one connects
        self.assertEqual((o['out'][4]['code'], o['dev'], o['procs']), (C('OWN-OVPN-SWITCH'), 'ovo51', ['ovo51']))
        self.assertFalse(named('async', 'async-start-fail')['out'][0]['ok'])
        self.assertIsNone(named('async', 'async-start-fail')['out'][1])

    def test_pending_held_and_resolved(self):
        o = named('pending', 'hold-then-ok')
        self.assertEqual(o['out'][3]['v1'][2], 1020)
        self.assertEqual((o['out'][4]['ok'], o['out'][5]), (True, {}))
        self.assertEqual(named('pending', 'hold-then-fail')['out'][4]['ok'], False)
        self.assertEqual(named('pending', 'no-pending')['out'], [None, {}, None, {}])
        self.assertEqual(named('pending', 'other-tunnel')['out'][4], None)


@unittest.skipUnless(sys.platform.startswith('linux'), 'needs /proc')
class OrphanSweep(unittest.TestCase):
    """Nano 5199b7f6 X1: openvpn processes of an earlier run are stopped by their pid files; others never signalled."""

    def _lab(self, base):
        # ours: argv names openvpn AND `--writepid <this run dir>/pid`; the other one names openvpn too (GL's own
        # ovpnclient behind a recycled pid, Nano 404c3e26 X2) but not our run directory - never signalled
        sh = 'sleep 30; :'
        fake = subprocess.Popen(['openvpn', '-c', sh, '--writepid', os.path.join(base, 'ovo1', 'pid')], executable='sh')
        other = subprocess.Popen(['openvpn', '-c', sh, '--writepid', '/var/run/gl-ovpnclient/pid'], executable='sh')
        for name, p in (('ovo1', fake), ('ovo51', other)):
            os.makedirs(os.path.join(base, name))
            with open(os.path.join(base, name, 'pid'), 'w') as f:
                f.write('%d\n' % p.pid)
        os.makedirs(os.path.join(base, 'empty'))
        return fake, other

    def _check(self, impl):
        import tempfile
        with tempfile.TemporaryDirectory() as base:
            fake, other = self._lab(base)
            try:
                if impl == 'py':
                    pids = R.sweep(base, wait=2)
                else:
                    code = ("package.path=%r..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path;local R=require('ov_ovrun');"
                            "io.write(table.concat(R.sweep(%r,2),','))" % (str(ROOT), base))
                    pids = [int(x) for x in subprocess.run([LUA, '-e', code], capture_output=True, text=True,
                                                           check=True).stdout.split(',') if x]
                fake.wait(timeout=5)
                self.assertEqual(pids, [fake.pid], impl)
                self.assertIsNone(other.poll(), impl)  # not openvpn: never signalled
                self.assertEqual(os.listdir(base), [], impl)  # the run directories (key files) are gone
            finally:
                for p in (fake, other):
                    if p.poll() is None:
                        p.kill()
                        p.wait()

    def test_python(self):
        self._check('py')

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua(self):
        self._check('lua')


class PageSection(unittest.TestCase):
    """Stage Б part 2: the page section «Полное управление VPN» (ui/ownvpn.js + generated ui/ownvpn_data.js)."""

    def test_data_is_current(self):
        sys.path.insert(0, str(ROOT))
        import ui_build
        self.assertEqual(ui_build.build(), (ROOT.parent / 'ui' / 'ownvpn_data.js').read_text(encoding='utf-8'),
                         'ui/ownvpn_data.js is stale: run python router/ownvpn/ui_build.py')

    @unittest.skipUnless(shutil.which('node'), 'node not installed (the PC runs it)')
    def test_section_in_node(self):
        r = subprocess.run(['node', str(HERE / 'test_ownvpn_ui.js'), str(ROOT.parent), str(CASES_PATH)], capture_output=True,
                           text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])


VENDOR = ROOT.parent.parent / 'vendor' / 'errors' / 'errors.VPN.json'


@unittest.skipUnless(VENDOR.exists(), 'vendor/errors not in this tree')
class ErrorDatabase(unittest.TestCase):
    def test_every_module_code_is_in_the_product_database(self):
        d = json.loads(VENDOR.read_text(encoding='utf-8'))
        self.assertEqual(d['namespaces']['VPN']['area_numbers']['OWN'], '015')
        self.assertEqual([a for a, n in d['namespaces']['VPN']['area_numbers'].items() if n == '015'], ['OWN'])
        rec = {x['code']: x for x in d['codes'] if x['code'].startswith(ov_codes.PREFIX)}
        self.assertEqual(sorted(rec), sorted(ov_codes.CODES), 'run python router/ownvpn/errdb_own.py')
        for code, row in ov_codes.CODES.items():
            r = rec[code]
            self.assertEqual((r['number'], r['aliases'], r['cause']['ru'], r['cause']['en']),
                             (row['number'], [row['key']], row['ru'], row['en']), code)
            self.assertTrue(r['title']['ru'] and r['title']['en'] and r['action']['ru'] and r['action']['en'], code)


@unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
class LuaTwin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        res = subprocess.run([LUA, str(HERE / 'ov_driver_b1.lua'), str(ROOT), str(CASES_PATH)], capture_output=True,
                             text=True, encoding='utf-8')
        if res.returncode != 0:
            raise AssertionError('ov_driver_b1.lua failed: ' + res.stderr[-2000:])
        cls.out = json.loads(res.stdout)

    def test_simple(self):
        for k in ('allowed', 'warning_version', 'warning', 'members', 'is_ovpn', 'alive', 'refused', 'addr'):
            self.assertEqual(norm(self.out[k]), norm(CASES[k]), k)

    def test_desired_plans_reserve(self):
        for k in ('desired', 'plans', 'reserve', 'async', 'pending'):
            for i, c in enumerate(CASES[k]):
                self.assertEqual(norm(self.out[k][i]), norm(c['out']), k + ':' + c['name'])


if __name__ == '__main__':
    unittest.main()
