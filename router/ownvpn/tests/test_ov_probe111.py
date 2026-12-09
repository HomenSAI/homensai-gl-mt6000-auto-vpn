# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 OpenVPN pre-auth liveness probe, part D (tests only; design private/fix-a1270/ovprobe/DESIGN.ru.md, the contract
and the fake helper: ov_probe111.py) - the NAMED pair scenarios. A test that needs a product part not in this tree yet is an expectedFailure
with its reason (ov_probe111.pending: A = helper/facts/codes, R = the controller asks, B = the walk skips, C = the guard); the merge of the
product branches turns it into a normal test by itself. The harness self-checks, the drops, the lanes and the walk rule: test_ov_probe111c;
the seeded runs and the Lua twin: test_ov_probe111b; the provider level with the reserve: test_ov_probe111d.
  PB-3  the safety invariants with the probe on (I-PROBE-NOT-TRY, I-PROBE-SKIP, I-OV, G1-PROBE, I-ONCE, I-NODIRECT, I-GUARD-FRESH,
        I-PROBE-RATE / -REQ, trace_conform) on: half the hosts dead, a host that answers the probe but whose login is refused, a power
        cut in the middle of the walk, every host dead then one back - each with the bridge off and on
  PB-4  LIVENESS: the probe never spends more OpenVPN logins than the same scenario without it, the first working OpenVPN carrier is not
        later (+ the probe's own round trip)
  PB-5  (R+B) half the hosts dead: a real login ONLY on answering hosts - strictly fewer logins than without the probe
  PB-6  (R) the controller asks: ovprobe_req names only OpenVPN host IPv4s of the model
  PB-7  (R+B) every host dead, one comes back: probe rounds, the login only on the first answering host, the carrier within a probe round
  PB-8  an AUTH host answers the probe: its refused login stays a normal failure (290 ok=false), never hidden by the probe
  PB-9  (A) codes VPN-OWN-664..667 (key, class, RU/EN, the Lua twin of the table) and the setting ovpn_probe_fresh = 600 s
  PB-10 (A+B) VPN-OWN-203 carries `probed`; a probe skip (665) is never counted in tried / tried_ovpn
  PB-11 (C+R) bridge on, the LAN dark with an OpenVPN host probed alive (<= 900 s, really alive): the LAN carried within the guard's slack"""
import json
import unittest

import ov_probe111 as X
import ov_stateful110 as S
import ov_codes

C = ov_codes.code
_MEMO = {}


def cmp(name, sp, **opt):
    key = (name, json.dumps(opt, sort_keys=True))
    if key not in _MEMO:
        _MEMO[key] = X.compare(sp, **opt)
    return _MEMO[key]


NAMED = [('half', X.scn_half_dead), ('auth', X.scn_auth), ('cut', X.scn_powercut), ('alldead', X.scn_all_dead)]


def fmt(found):
    return [(x['rule'], x['t'], x['msg'][:150]) for x in found][:5]


class Named(unittest.TestCase):
    maxDiff = None

    def test_pb3_safety_invariants_with_the_probe_on(self):
        bad = []
        for name, mk in NAMED:
            for bridge in ('off', 'on'):
                _b, on, _off = cmp(name + bridge, mk(bridge))
                f = X.judge_probe(on)
                if f:
                    bad.append((name, bridge, fmt(f)))
        self.assertEqual(bad, [])

    def test_pb4_liveness_never_more_logins_never_later(self):
        bad = []
        for name, mk in NAMED:
            for bridge in ('off', 'on'):
                b, _on, _off = cmp(name + bridge, mk(bridge))
                if b:
                    bad.append((name, bridge, b))
        self.assertEqual(bad, [])

    def test_pb5_half_dead_logins_only_on_answering_hosts(self):
        for bridge in ('off', 'on'):
            _b, on, off = cmp('half' + bridge, X.scn_half_dead(bridge))
            dead = {'10.8.0.%d' % i for i in (1, 2, 3)}
            self.assertEqual([x for x in X.ov_logins(on) if x[2] in dead], [], bridge)
            self.assertLess(len(X.ov_logins(on)), len(X.ov_logins(off)), bridge)
            self.assertNotIn('I-PROBE-SKIP', [x['rule'] for x in X.judge_probe(on)])

    def test_pb6_the_controller_asks_for_openvpn_hosts_only(self):
        _b, on, _off = cmp('halfoff', X.scn_half_dead('off'))
        asked = {ip for _t, ips in on.world.reqs for ip in ips}
        self.assertTrue(asked, 'no ovprobe_req in the whole run')
        self.assertLessEqual(asked, {h['host'] for h in on.ent['servers']})
        self.assertEqual(on.world.bad, [])

    def test_pb7_all_dead_probe_rounds_login_only_on_the_answering_host(self):
        for bridge in ('off', 'on'):
            sp = X.scn_all_dead(bridge)
            _b, on, off = cmp('alldead' + bridge, sp)
            back = [e[0] for e in sp['events'] if e[1] == 'ov_alive'][0]
            after = [x for x in X.ov_logins(on) if x[0] >= back]
            self.assertTrue(after, bridge)
            self.assertEqual(after[0][2], '10.8.0.4', bridge)  # the first login after the return is the answering host
            t = X.first_ov_ok(on, back)
            self.assertIsNotNone(t, bridge)
            self.assertLessEqual(t - back, X.RATE_GAP + X.PROBE_SLACK + S.ATTEMPT + 5, bridge)
            self.assertLess(len(X.ov_logins(on)), len(X.ov_logins(off)), bridge)

    def test_pb8_an_auth_host_answers_the_probe_its_refusal_stays_a_failure(self):
        for bridge in ('off', 'on'):
            _b, on, off = cmp('auth' + bridge, X.scn_auth(bridge))
            h2 = [ln for ln in on.journal if ' VPN-OWN-290 ' in ln and 'server=h2' in ln]
            self.assertTrue(h2 and 'ok=false' in h2[0], (bridge, on.journal))
            self.assertEqual(len(X.ov_logins(on)), len(X.ov_logins(off)), bridge)
            self.assertNotIn(('v1', '10.8.0.2'), [(x[1], x[2]) for x in X.ov_logins(on)][1:2])  # never twice in a row

    def test_pb9_codes_and_setting(self):
        want = {'VPN-OWN-664': ('OWN-OVPN-PROBE', 'info'), 'VPN-OWN-665': ('OWN-OVPN-PROBE-SKIP', 'info'),
                'VPN-OWN-666': ('OWN-OVPN-PROBE-CAL-BAD', 'temp'), 'VPN-OWN-667': ('OWN-OVPN-PROBE-HELPER', 'temp')}
        for c, (key, cls) in want.items():
            self.assertEqual(ov_codes.CODES[c]['key'], key)
            self.assertEqual(ov_codes.CODES[c]['class'], cls, c)
            self.assertTrue(ov_codes.CODES[c]['ru'] and ov_codes.CODES[c]['en'])
        with open(str(S.LIBLUA / 'ov_codes.lua'), encoding='utf-8') as f:
            lua = f.read()
        for c, (key, _cls) in want.items():
            self.assertIn(c, lua)
            self.assertIn(key, lua)
        import ov_stops
        v = ov_stops.val('ovpn_probe_fresh') if 'ovpn_probe_fresh' in ov_stops.BY_ID else S.ov_main.SETTINGS.get('ovpn_probe_fresh')
        self.assertEqual(v, X.PROBE_FRESH)

    def test_pb10_203_probed_and_skips_never_tries(self):
        # R2: its own scenario - with M-1 (no «dead» from before the failure) and M-2 (two silences in a row) a skip needs answers that land
        # after the failure began (scn_half_late); the field `probed` is written only when > 0 (part C, ov_trans.fields)
        _b, on, _off = cmp('lateoff', X.scn_half_late('off'))
        r203 = [ln for ln in on.journal if ' %s ' % C('OWN-TRANSITION') in ln]
        self.assertTrue(r203)
        self.assertTrue(any(' %s ' % C('OWN-OVPN-PROBE-SKIP') in ln for ln in on.journal))
        self.assertTrue(any(int(dict(x.split('=', 1) for x in ln.split()[2:] if '=' in x).get('probed') or 0) > 0 for ln in r203), r203)
        self.assertEqual([x for x in X.judge_probe(on) if x['rule'] == 'I-PROBE-NOT-TRY'], [])

    def test_pb11_dark_lan_with_an_openvpn_host_probed_alive(self):
        sp = {'seed': 'guard', 'n': 3, 'm': 6, 'ticks': 900, 'bridge': 'on', 'carrier': 't1', 'test': 'off',
              'events': [[40, 'ov_all', 'dead'], [40, 'wg_all', 'dead'], [250, 'ov_alive', 5]]}
        r = X.run_probe(X.with_probe(sp))
        # reconcile -111: `seen` = when the returned host was first probed alive (the real producer, RealWorld, logs the job's why 'req' /
        # 'bg', the model World 'walk'); before, any later alive probe made `seen` the first tick >= 250 - 53 s before the host answered
        seen = min((x[0] for x in r.world.log if x[2] == '10.8.0.5' and x[3] and x[4] in ('walk', 'req', 'bg') and x[0] >= 250), default=None)
        cok, t = False, None
        for (t, carrier, cok, _wg, _ov) in r.timeline:
            if seen is not None and t >= seen and cok:
                break
        self.assertIsNotNone(seen, 'the returned host was never probed alive')
        self.assertTrue(cok, 'the LAN never carried after the host answered')
        self.assertLessEqual(t - seen, X.S.OUTAGE_SLACK + S.ATTEMPT, (seen, t))
        self.assertEqual([x for x in X.judge_probe(r) if x['rule'] in ('I-GUARD-FRESH', 'I-PROBE-SKIP')], [])


if __name__ == '__main__':
    unittest.main()
