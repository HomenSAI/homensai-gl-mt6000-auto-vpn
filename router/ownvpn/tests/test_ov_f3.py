# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Ф3 (lanes) - offline contracts + the Lua twin on the shared cases.

- ov_cases_f3.json is exactly what the Python reference produces now (gen_ov_cases_f3.build());
- lanes controller: a dead lane is repaired on its own tunnel (restart, then the same country host -> port), another
  country only for character normal/fast with the user's permission (never 'stable'), nothing left -> VPN-OWN-073; the
  lane repairs are asynchronous (judged by the next probes, no wait in the tick - A-5) and counted per tunnel
  (VPN-OWN-064 for the lane while the pair keeps its own budget); a WAN outage judges nobody; a lane on a pair tunnel is
  the pair's business; a live lane on a foreign server returns home after return_after;
- lists: private/local networks and broad prefixes refused, overlaps merged, domains validated; the set fill is one
  transaction (flush + add), an answer's address refresh is add + delete + add with the timeout;
- plans: two sets per lane, the LAN/private exclusion in the mark rule, the resolver's output mark + leak drop, the
  conntrack deletion skips an address another carrying tunnel (a lane of the same account) still has;
- DNS packets: query/answer parsing with compression, CNAME chains, loops, truncation; SERVFAIL/REFUSED replies;
- the Lua twins answer every shared case like Python (ov_driver_f3.lua; skipped without lua5.1 + cjson)."""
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
import gen_ov_cases_f3 as F  # noqa: E402
import ov_codes  # noqa: E402

CASES_PATH = HERE / 'ov_cases_f3.json'
CASES = json.loads(CASES_PATH.read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
norm = __import__('test_ov_core').norm
C = ov_codes.code


def roundtrip(v):
    return json.loads(json.dumps(v))


def seq(name):
    s = next(x for x in CASES['ctl'] if x['name'] == name)
    return [(t[1], o) for t, o in zip(s['ticks'], s['out'])]


def lane_codes(name):
    return [(now, (o['lane'] or {}).get('code'), (o['lane'] or {}).get('server')) for now, o in seq(name)
            if o['lane'] and o['lane']['do'] != 'none']


def notes(name):
    return sorted({n['code'] for _now, o in seq(name) for n in ((o['lane'] or {}).get('notes') or [])})


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(roundtrip(F.build())), norm(CASES),
                         'ov_cases_f3.json is stale: run python router/ownvpn/tests/gen_ov_cases_f3.py')


class LanesController(unittest.TestCase):
    def test_same_country_first_then_other_then_home(self):
        acts = lane_codes('lane-restart-same-country-then-other-country-then-home')
        # the golden rule (23.11): every server of the lane's channel first, a restart of the failed one only after them
        self.assertEqual(acts[0][1], C('OWN-SERVER-CHANGE'))
        same = [a for a in acts if a[1] == C('OWN-SERVER-CHANGE')]
        other = [a for a in acts if a[1] == C('OWN-LANE-OTHER-COUNTRY')]
        # a12-92: the server the lane died on (s4) is tried in THIS episode - never again while another is left (before: s5, s4, s6)
        self.assertEqual([a[2] for a in same], ['s5', 's6'])  # host -> port (s5 / s6 = one host, two ports), nl only
        self.assertEqual([a[2] for a in other], ['s7', 's8'])       # fr, be only after every nl server failed
        self.assertLess(same[-1][0], other[0][0])
        restart = [a for a in acts if a[1] == C('OWN-TUNNEL-RESTART')]
        self.assertEqual(len(restart), 1)
        self.assertLess(other[-1][0], restart[0][0])  # nothing left to try: the last resort is the restart
        self.assertEqual(acts[-1][1], C('OWN-LANE-HOME'))
        self.assertIn(C('OWN-LANE-DOWN'), notes('lane-restart-same-country-then-other-country-then-home'))

    def test_stable_and_user_never_other_country(self):
        for name in ('lane-stable-never-other-country', 'lane-other-country-off-by-user'):
            acts = lane_codes(name)
            self.assertFalse([a for a in acts if a[1] == C('OWN-LANE-OTHER-COUNTRY')], name)
            self.assertTrue(all(o['active']['t3'] in ('s4', 's5', 's6') for _n, o in seq(name)), name)
            self.assertIn(C('OWN-LANE-DOWN'), notes(name))
        self.assertEqual(lane_codes('lane-stable-never-other-country')[0][0], 3)  # stable: one more failure to confirm
        self.assertEqual(lane_codes('lane-fast-one-failure')[0][0], 3)            # fast: one less, but at least 2 failures (a12-113 A MED-3, owner 02.12 16:16)

    def test_lane_actions_are_async_and_judged_by_probes(self):
        tr = seq('lane-restart-same-country-then-other-country-then-home')
        for now, o in tr:
            if o['lane'] and o['lane']['do'] in ('server', 'restart') and o['lane']['code'] != C('OWN-LANE-HOME'):
                self.assertTrue(o['lane']['async'])
                self.assertIn('t3', o['st']['pending'])
        res = [r for _n, o in tr for r in (o['act'].get('resolved') or [])]
        self.assertTrue(any(r['ok'] is False and r['do'] == 'server' for r in res))
        blocked = [o['st']['blocked'] for _n, o in tr if o['st']['blocked']]
        self.assertTrue(blocked and 's5' in blocked[0])  # a failed async server change strikes the server

    def test_budget_per_tunnel(self):
        tr = seq('lane-budget-per-tunnel')
        self.assertIn(C('OWN-BUDGET'), notes('lane-budget-per-tunnel'))
        pair = [o['act'] for _n, o in tr if o['act']['do'] == 'restart' and o['act'].get('tunnel') == 't2']
        self.assertTrue(pair, 'the pair reserve keeps its own budget while the lane budget is used up')
        self.assertEqual(sorted(tr[-1][1]['st']['opt']), ['t2', 't3'])

    def test_wan_down_judges_nobody(self):
        tr = seq('pending-wan-down-no-judgement')
        res = [r for _n, o in tr for r in (o['act'].get('resolved') or [])]
        self.assertEqual([(r['tunnel'], r['ok']) for r in res], [('t3', None)])
        self.assertTrue(all(not o['st']['blocked'] and not o['st']['strikes'] for _n, o in tr))

    def test_pair_reserve_maintenance_async(self):
        tr = seq('pair-reserve-maintenance-async')
        self.assertEqual(tr[1][1]['act']['do'], 'restart')
        self.assertIn('t2', tr[1][1]['st']['pending'])
        self.assertEqual([r['ok'] for _n, o in tr for r in (o['act'].get('resolved') or [])], [True])

    def test_lane_on_pair_tunnel_skipped(self):
        self.assertEqual(lane_codes('lane-on-a-pair-tunnel-is-the-pairs'), [])


class ListsSetsDns(unittest.TestCase):
    def test_private_and_broad_refused(self):
        l = {i: c['out'] for i, c in enumerate(CASES['lists'])}
        self.assertEqual(l[1]['nets'], [])
        self.assertEqual(l[1]['refused_n'], 8)
        self.assertEqual(l[0]['domains'], ['example.com'])
        self.assertIn('0.0.0.0/0', l[2]['refused'])
        self.assertIn('1.0.0.0/7', l[2]['refused'])
        self.assertEqual(len(l[2]['nets']), 2)  # 203.0.113.0/24 merged, 8.8.8.8-9 merged
        self.assertEqual(l[3]['domains'], ['ok-1.example.org', 'sub.video.example', 'video.example'])

    def test_fill_texts(self):
        f = CASES['fill']
        self.assertTrue(f['nets'].startswith('flush set inet homensai_ov lane_video_n\nadd element'))
        self.assertIn('203.0.113.0/24', f['nets'])
        self.assertIn('8.8.8.8/31', f['nets'])  # two addresses = one aligned block
        self.assertEqual(f['addr'].count('timeout'), 2)
        self.assertNotIn('192.168.1.1', f['addr'])
        self.assertIn('203.0.113.20 timeout 330s', f['addr'])
        self.assertIn('198.51.100.9 timeout 86400s', f['addr'])
        self.assertEqual(f['addr_none'], '')

    def test_dns_packets(self):
        d = CASES['dns_out']
        self.assertEqual(d['parse']['q_a'], {'id': 0x1234, 'qname': 'www.example.com', 'qtype': 1})
        self.assertIsNone(d['parse']['q_response'])
        self.assertIsNone(d['parse']['q_opcode'])
        self.assertEqual(d['answers']['a_cname']['a'], [['198.51.100.9', 20]])
        self.assertEqual(d['answers']['a_nx']['rcode'], 3)
        self.assertIsNone(d['answers']['a_trunc'])
        self.assertIsNone(d['answers']['a_loop'])
        self.assertEqual(d['answers']['a_bigttl']['a'], [['203.0.113.5', 0]])
        self.assertTrue(d['servfail'].startswith('12348182'))

    def test_plans(self):
        boot = next(p for p in CASES['plans'] if p['name'] == 'lane-boot')
        nft = boot['out']['texts']['nft:final'] if 'nft:final' in boot['out']['texts'] else boot['out']['texts']['nft:union']
        self.assertIn('add set inet homensai_ov lane_video_n { type ipv4_addr; flags interval; }', nft)
        self.assertIn('ip daddr != { 0.0.0.0/8, 10.0.0.0/8', nft)
        self.assertIn('add rule inet homensai_ov output udp sport 5362 meta mark set', nft)
        self.assertIn('counter drop comment "hv_ov_leak_lanedns"', nft)
        sw = next(p for p in CASES['plans'] if p['name'] == 'pair-switch-lane-shares-the-address')
        cmds = [s['argv'] for s in sw['out']['steps'] if s['kind'] == 'cmd']
        self.assertIn(['ip', 'route', 'replace', 'default', 'dev', 'ovw2', 'table', '5201', 'proto', '199'], cmds)
        self.assertFalse([c for c in cmds if c[0] == 'conntrack'], 'the lane still carries 10.5.0.2')

    def test_select_and_import(self):
        s = [c['out'] for c in CASES['selects']]
        self.assertEqual(s[1]['code'], C('OWN-SERVER-EXHAUSTED'))
        self.assertEqual((s[2]['to'], s[2].get('other_country')), ('s7', True))
        self.assertEqual(s[4]['code'], C('OWN-SERVER-EXHAUSTED'))
        self.assertEqual(s[5]['code'], C('OWN-UNKNOWN-ID'))
        self.assertEqual((s[8]['to'], s[8].get('other_country')), ('s2', None))  # a pair tunnel has no 'other'
        lane_t = next(t for t in CASES['imported']['tunnels'] if t['gl_iface'] == 'wgclient3')
        self.assertEqual(lane_t['countries'], ['nl'])
        self.assertEqual(len(lane_t['other']), 2)
        self.assertEqual(CASES['applied_bad']['tunnels'][0]['active'], 's1')

    def test_kernel_sports(self):
        k = CASES['kernel']
        self.assertIsNotNone(k[0]['out']['observed']['nft'])  # sport 5362 matches only the text with the resolver
        self.assertIn('sport 5362', k[0]['out']['observed']['nft'])
        self.assertNotIn('sport', k[1]['out']['observed']['nft'] or 'none')
        self.assertIsNone(k[2]['out']['observed']['nft'])


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class LuaTwin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        res = subprocess.run([LUA, str(HERE / 'ov_driver_f3.lua'), str(ROOT), str(CASES_PATH)], capture_output=True,
                             text=True, encoding='utf-8')
        if res.returncode != 0:
            raise AssertionError('ov_driver_f3.lua failed: ' + res.stderr[-2000:])
        cls.out = json.loads(res.stdout)

    def test_ctl(self):
        for i, s in enumerate(CASES['ctl']):
            for k, o in enumerate(s['out']):
                self.assertEqual(norm(self.out['ctl'][i][k]), norm(o), '%s tick %d' % (s['name'], k))

    def test_lists_sets_dns(self):
        self.assertEqual(norm(self.out['lists']), norm([c['out'] for c in CASES['lists']]))
        self.assertEqual(self.out['ranges'], [c['out'] for c in CASES['ranges']])
        self.assertEqual(norm(self.out['fill']), norm(CASES['fill']))
        self.assertEqual(norm(self.out['lane_cfgs']), norm([c['out'] for c in CASES['lane_cfgs']]))
        self.assertEqual(norm(self.out['matches']), norm(CASES['matches']))
        self.assertEqual(norm(self.out['dns_out']), norm(CASES['dns_out']))
        self.assertEqual(norm(self.out['resolver']), norm(CASES['resolver']))

    def test_model_plans_kernel_dns_import(self):
        self.assertEqual(norm(self.out['selects']), norm([c['out'] for c in CASES['selects']]))
        self.assertEqual(norm(self.out['applied_other']), norm(CASES['applied_other']))
        self.assertEqual(norm(self.out['applied_bad']), norm(CASES['applied_bad']))
        self.assertEqual(norm(self.out['desired_lane']), norm(CASES['desired_lane']))
        for i, p in enumerate(CASES['plans']):
            self.assertEqual(norm(self.out['plans'][i]), norm(p['out']), p['name'])
        for i, k in enumerate(CASES['kernel']):
            self.assertEqual(norm(self.out['kernel'][i]), norm(k['out']), i)
        self.assertEqual(norm(self.out['meta_text']), norm([c['out'] for c in CASES['meta_text']]))
        self.assertEqual(norm(self.out['dns']), norm(CASES['dns']))
        self.assertEqual(norm(self.out['imported']), norm(CASES['imported']))


if __name__ == '__main__':
    unittest.main()
