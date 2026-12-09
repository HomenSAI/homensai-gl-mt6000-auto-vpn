# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Ф2 (the pair controller) - offline contracts + the Lua twin on the shared cases.

- ov_cases_f2.json is exactly what the Python reference produces now (gen_ov_cases_f2.build());
- controller: WAN down never counts failures / blocks / rotates (ROADMAP 11, owner decision #11); blocks grow 60 -> 120 ->
  300 s per server (#11); a restart of the carrier's peer comes before any server change (N8); the return to the primary
  waits for the hysteresis, a flapping primary doubles it, 'cost' returns only from the expensive tunnel, 'never' never
  (W3/W4/W13); optional maintenance is limited by the budget (VPN-OWN-064) while an emergency switch never is; a fresh
  handshake with a failing probe is «tunnel up, no traffic» (VPN-OWN-062); RTT EWMA and probe timeout (C-3);
- plans: suppress rule first (N4); conntrack deletion only for an old address the new tunnel has not, only after the
  route replace, never a flush, setting off = none (#10); restart = peer remove + re-add on the same interface (no ifdown);
  nft local devices + DNS redirect; the kernel reader recognises all of it;
- proof: name + key + IPv4 station, never a pool; apply/revert keep the old address;
- the Lua twins answer every shared case like Python (ov_driver_f2.lua; skipped without lua5.1 + cjson)."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_f2 as F  # noqa: E402
import ov_codes  # noqa: E402

CASES_PATH = HERE / 'ov_cases_f2.json'
CASES = json.loads(CASES_PATH.read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
norm = __import__('test_ov_core').norm
C = ov_codes.code


def roundtrip(v):
    return json.loads(json.dumps(v))


def trail(name):
    s = next(x for x in CASES['ctl'] if x['name'] == name)
    return [(t[1], o['act'], o['st']) for t, o in zip(s['ticks'], s['out'])]


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(roundtrip(F.build())), norm(CASES),
                         'ov_cases_f2.json is stale: run python router/ownvpn/tests/gen_ov_cases_f2.py')


class Controller(unittest.TestCase):
    def test_wan_down_never_penalises(self):
        tr = trail('wan-down-never-penalises')
        for now, act, st in tr[:4]:
            self.assertEqual(act['code'], C('OWN-WAN-DOWN'))
            self.assertEqual(act['do'], 'none')
            self.assertEqual(st['fails'], {})
            self.assertEqual(st['blocked'], {})
        self.assertEqual(tr[4][1]['code'], C('OWN-WAN-BACK'))
        self.assertEqual(tr[5][1]['do'], 'none')  # counting starts anew after the WAN is back

    def test_blocks_grow_1_2_5_minutes(self):
        blocks = {}
        for now, act, st in trail('growing-blocks-1-2-5'):
            if act['do'] == 'server':
                blocks.setdefault(act['server'], []).append(round(st['blocked'][act['server']] - now))
        self.assertEqual(blocks['s2'][:4], [60, 120, 300, 300])

    def test_restart_before_server_change(self):
        tr = trail('restart-first-then-server')
        self.assertEqual([a['do'] for _, a, _ in tr[1:3]], ['restart', 'server'])
        self.assertEqual(tr[1][1]['tunnel'], 't1')

    def test_return_hysteresis_and_flap_doubling(self):
        tr = trail('return-primary-hysteresis-and-flap')
        returns = [(now, st['ret']['after']) for now, a, st in tr if a['code'] == C('OWN-RETURN-PRIMARY')]
        self.assertEqual(returns[0][0], 63)  # t1 good since 3 + 60 s hysteresis
        flap = next((now, st) for now, a, st in tr if now == 91)
        self.assertEqual(flap[1]['ret']['after'], 120)  # failed 28 s after the return: hysteresis doubled
        self.assertEqual(returns[1][0], 212)  # good since 92 + 120 s

    def test_cost_and_never(self):
        self.assertFalse(any(a['code'] == C('OWN-RETURN-PRIMARY') for _, a, _ in trail('cost-mode-no-return-at-equal-cost')))
        self.assertTrue(any(a['code'] == C('OWN-RETURN-PRIMARY')
                            for _, a, _ in trail('cost-mode-returns-from-the-expensive')))
        self.assertFalse(any(a['code'] == C('OWN-RETURN-PRIMARY') for _, a, _ in trail('never-return')))

    def test_hold_after_switch(self):
        tr = trail('hold-after-switch')
        first = next(now for now, a, _ in tr if a['code'] == C('OWN-RETURN-PRIMARY'))
        self.assertGreaterEqual(first, 2 + 30)

    def test_budget_limits_only_optional_actions(self):
        tr = trail('budget-of-optional-maintenance')
        acts = [a['do'] for _, a, _ in tr]
        self.assertEqual(acts.count('restart') + acts.count('server'), 3)  # 2 in the window, 1 after it
        self.assertEqual(tr[-1][1]['do'], 'restart')
        self.assertTrue(all(a.get('optional') for _, a, _ in tr if a['do'] != 'none'))
        for name in ('restart-first-then-server', 'return-primary-hysteresis-and-flap'):
            for _, a, _ in trail(name):
                if a['code'] in (C('OWN-CHANNEL-SWITCH'), C('OWN-ALL-DEAD')) or a.get('all_dead') is True:  # Н5: 012 + all_dead
                    self.assertFalse(a.get('optional'))  # emergencies are never budgeted

    def test_nano_x2_bad_settings_fall_back(self):
        tr = trail('bad-settings-fall-back (Nano F2-X2)')
        self.assertEqual([a['do'] for _, a, _ in tr], ['none', 'restart', 'server', 'none'])
        self.assertEqual(round(tr[2][2]['blocked']['s8'] - 11), 1800)  # block_steps [0] refused -> default 1800 s (owner 23.11: 30 min like the product)

    def test_nano_x3_failed_switch_backs_off(self):
        tr = trail('failed-switch-backoff (Nano F2-X3)')
        self.assertEqual([a['do'] for _, a, _ in tr], ['none', 'switch', 'server', 'server', 'switch'])

    def test_handshake_fresh_no_traffic_code(self):
        tr = trail('handshake-fresh-no-traffic')
        self.assertEqual(tr[1][1]['dead_now'], [{'tunnel': 't1', 'code': C('OWN-HANDSHAKE-NO-TRAFFIC')}])

    def test_no_judgement_no_strike(self):
        for _, a, st in trail('wan-down-during-action-no-judgement'):
            self.assertEqual(st['strikes'], {})
            self.assertEqual(st['blocked'], {})

    def test_rtt_statistics(self):
        s = next(x for x in CASES['ctl'] if x['name'] == 'rtt-stats-and-garbage')
        self.assertEqual(s['out'][1]['st']['stats']['t1']['rtt'], 13)  # EWMA 0.7*10 + 0.3*21
        self.assertEqual(s['out'][1]['timeout']['t2'], 2)  # 3 x 570 + 200 ms -> 2 s
        self.assertEqual(s['out'][3]['loss']['t1'], 25)
        self.assertEqual(len(s['out'][-1]['st']['stats']['t1']['ring']), 5)


class Plans(unittest.TestCase):
    def plan(self, name):
        return next(p for p in CASES['plans'] if p['name'] == name)['out']

    def test_suppress_rule_first(self):
        rules = [s['argv'] for s in self.plan('boot-opts')['steps']
                 if s['kind'] == 'cmd' and s['argv'][:3] == ['ip', 'rule', 'add']]
        self.assertEqual(rules[0], ['ip', 'rule', 'add', 'priority', '5200', 'iif', 'br-lan', 'lookup', 'main',
                                    'suppress_prefixlength', '0'])

    def test_conntrack_only_targeted_after_the_route(self):
        steps = [s for s in self.plan('switch-different-address')['steps'] if s['kind'] == 'cmd']
        self.assertEqual([s['argv'] for s in steps], [['ip', 'route', 'replace', 'default', 'dev', 'ovw2', 'table', '5201', 'proto', '199'],
                                                      ['conntrack', '-D', '-f', 'ipv4', '--reply-dst', '10.5.0.2']])
        self.assertEqual(steps[1]['ok_rc'], [0, 1])
        self.assertEqual([s['argv'][0] for s in self.plan('switch-conntrack-off')['steps'] if s['kind'] == 'cmd'], ['ip'])
        # (stage A: the fixture's observed nft text was built for different addresses, so the anti-spoof grouping of
        # the shared address re-applies nft once - not a conntrack step)
        self.assertEqual([s['argv'][0] for s in self.plan('switch-same-address')['steps'] if s['kind'] == 'cmd'
                          and s['argv'][0] != 'nft'], ['ip'])
        for p in CASES['plans']:
            for s in p['out']['steps']:
                if s['kind'] == 'cmd' and s['argv'][0] == 'conntrack':
                    self.assertNotIn('-F', s['argv'])

    def test_local_and_dns_in_the_kill_switch(self):
        d = CASES['desired_opts']
        self.assertEqual(d['local'], ['br-guest'])  # ovwN, br-lan and bad names refused
        text = self.plan('boot-opts')['texts']['nft:union']
        self.assertIn('oifname { "br-guest" } accept comment "hv_ov_local"', text)
        self.assertIn('udp dport 53 counter redirect to :5358', text)
        self.assertIn('tcp dport 53 counter redirect to :5358', text)
        off = self.plan('dns-off-again')
        self.assertNotIn('redirect', off['texts']['nft:union'])
        self.assertIn('flush chain inet homensai_ov dstnat', off['texts']['nft:union'])
        self.assertEqual(CASES['closed_opts']['dns'], 5358)

    def test_restart_without_ifdown(self):
        for r in CASES['restarts']:
            argvs = [s['argv'] for s in r['out']['steps'] if s['kind'] == 'cmd']
            self.assertEqual(argvs[0][-1], 'remove')
            self.assertEqual(argvs[1][-2:], ['allowed-ips', '0.0.0.0/0'])
            for a in argvs:
                self.assertEqual(a[:2], ['wg', 'set'])
            self.assertFalse(r['out']['steps'][2]['required'])
        self.assertEqual(CASES['restarts'][1]['out']['steps'][1]['stdin'], 'psk:' + CASES['restarts'][1]['peer']['server'])


class KernelProofDns(unittest.TestCase):
    def test_kernel_reads_suppress_local_dns(self):
        self.assertEqual(CASES['rules']['out'][0], {'prio': 5200, 'table': 'main', 'iif': 'br-lan', 'suppress': 0})
        k = CASES['kernel']
        self.assertEqual(k[0]['out']['observed']['nft'], F.T_FULL)
        self.assertEqual(k[1]['out']['observed']['nft'], F.T_NODNS)
        self.assertIsNone(k[2]['out']['observed']['nft'])  # no candidate text matches (no local, no dns)
        self.assertIsNone(k[3]['out']['observed']['nft'])  # no counted drop = not our closed kill switch

    def test_proof(self):
        codes = [c['out']['code'] for c in CASES['proof']]
        self.assertEqual(codes[:2], [C('OWN-PROOF-OK')] * 2)
        self.assertEqual([c['out']['reason'] for c in CASES['proof'][2:6]], ['key', 'no-name', 'station', 'no-wg'])  # A: no WG = unsuitable
        self.assertEqual(codes[6:11], [C('OWN-PROOF-UNAVAILABLE'), C('OWN-PROOF-MISMATCH'), C('OWN-PROOF-MISMATCH'),
                                       C('OWN-PROOF-UNAVAILABLE'), C('OWN-PROOF-UNAVAILABLE')])
        self.assertEqual(CASES['proof'][11]['out']['reason'], 'name')  # a pool is never a server name
        pm = CASES['proof_model']
        self.assertEqual(pm['candidates'], ['s4'])
        self.assertEqual(pm['candidates_after'], [])
        s4 = next(s for s in pm['applied']['servers'] if s['id'] == 's4')
        self.assertEqual((s4['host'], s4['usable'], s4['proof']['old_host']), ('203.0.113.59', True,
                                                                               'berlin.de.wg.nordhold.net'))
        r4 = next(s for s in pm['reverted']['servers'] if s['id'] == 's4')
        self.assertEqual((r4['host'], r4['usable'], r4['code']), ('berlin.de.wg.nordhold.net', False,
                                                                  C('OWN-WG-ENDPOINT-POOL')))
        self.assertIn('filters%5Bhostname%5D=de1559.nordvpn.com', pm['url'])
        self.assertIsNone(pm['url_bad'])

    def test_dns_through_both_pair_tunnels_only(self):
        d = CASES['dns']
        self.assertEqual(d['devs'], ['ovw1', 'ovw2'])
        self.assertEqual(d['text'].split('\n')[:2], ['server=103.86.96.100@ovw1', 'server=103.86.99.100@ovw1'])
        self.assertIn('server=9.9.9.9@ovw2', d['text_default'])
        self.assertNotIn('bad', d['text_default'])
        self.assertIn('all-servers', d['conf'])
        # a13-129: never root (Nano a129 X1); the upstream lines server=<ip>@<dev> live in the configuration, read while still root -
        # a servers-file line is read after the drop to nobody and cannot bind to the tunnel device (REFUSED on TXT / TCP)
        self.assertNotIn('user=', d['conf'])
        up, rest = d['split']
        self.assertTrue(up and all(x.startswith('server=') and '@' in x and not x.startswith('server=/') for x in up), up)
        self.assertNotIn('@', rest)
        self.assertIn('server=/a.example.com/127.0.0.1#5357', rest)
        self.assertIn('server=/use-application-dns.net/', rest)
        for x in up:
            self.assertIn('\n' + x + '\n', d['conf_up'])
        self.assertNotIn('bad', d['conf_up'])
        self.assertLess(d['conf_up'].index(up[0]), d['conf_up'].index('servers-file='))
        self.assertNotIn('user=', d['conf_up'])
        self.assertEqual([p['out'] for p in CASES['providers']], ['nordvpn', 'nordvpn', 'wg', 'wg', 'nordvpn', 'wg'])


@unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
class LuaTwin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        res = subprocess.run([LUA, str(HERE / 'ov_driver_f2.lua'), str(ROOT), str(CASES_PATH)], capture_output=True,
                             text=True, encoding='utf-8')
        if res.returncode != 0:
            raise AssertionError('ov_driver_f2.lua failed: ' + res.stderr[-2000:])
        cls.out = json.loads(res.stdout)

    def test_ctl(self):
        for i, s in enumerate(CASES['ctl']):
            for k, o in enumerate(s['out']):
                self.assertEqual(norm(self.out['ctl'][i][k]), norm(o), '%s tick %d' % (s['name'], k))

    def test_plans(self):
        for i, p in enumerate(CASES['plans']):
            self.assertEqual(norm(self.out['plans'][i]), norm(p['out']), p['name'])
        for i, r in enumerate(CASES['restarts']):
            self.assertEqual(norm(self.out['restarts'][i]), norm(r['out']))
        self.assertEqual(self.out['nft'], [n['out'] for n in CASES['nft']])
        self.assertEqual(norm(self.out['desired_opts']), norm(CASES['desired_opts']))
        self.assertEqual(norm(self.out['closed_opts']), norm(CASES['closed_opts']))

    def test_kernel(self):
        for i, k in enumerate(CASES['kernel']):
            self.assertEqual(norm(self.out['kernel'][i]), norm(k['out']), i)
        self.assertEqual(norm(self.out['meta_text']), norm([c['out'] for c in CASES['meta_text']]))
        self.assertEqual(norm(self.out['rules']), norm(CASES['rules']['out']))

    def test_proof_dns_provider(self):
        for i, c in enumerate(CASES['proof']):
            self.assertEqual(norm(self.out['proof'][i]), norm(c['out']), i)
        pm = dict(CASES['proof_model'])
        pm.pop('duplicate')
        self.assertEqual(norm(self.out['proof_model']), norm(pm))
        self.assertEqual(norm(self.out['dns']), norm(CASES['dns']))
        self.assertEqual(self.out['providers'], [p['out'] for p in CASES['providers']])


if __name__ == '__main__':
    unittest.main()
