# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-148: the fixes of the Codex review of 147 (private/proof146/codex147-r1.json) that need the controller / the daemon.
  #5  recover_live: after an outage that struck and BLOCKED every server of a dead WireGuard member (matrix 146/147 all_wireguard_blocked:
      t1 made no attempt for ~3.5 min while the other member carried) a blocked server that answered the background check AFTER its last
      failure is tried again - paced (RECOVER_EVERY per member), never a server voided by a failed take (test_void), never a stale answer
  #1/#4 the executor's silent hosts (ovpn_silent): only network failures, distinct hosts, only of its current episode
  #3  a daemon restart in the same boot keeps the committed carrier (boot_model only on a cold boot) - both twins
The other fixes (#1 / #2 / #4 _silent, #6 the shared key) are tested in test_ov_prov111 / test_ov_a110. Python + the Lua twin (Twin)."""
import copy
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ov_stateful110 as S  # noqa: E402,F401  (first: it puts the module's py/ on the path)
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_import  # noqa: E402
import ov_main  # noqa: E402
import ov_model  # noqa: E402
import ov_ovrun  # noqa: E402
import ov_persist  # noqa: E402,F401
from test_ov_srv import Twin, base, wg  # noqa: E402

C = ov_codes.code
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
NOW = 1000.0
DEAD = {'ok': False, 'gen': 0}
LIVE = {'ok': True, 'rtt': 20, 'gen': 0}
FACTS = {'late': False, 'no_penalty': False, 'sessions': 2}
CFG = {'bridge': 'off', 'return_primary': 'never'}


def pair_wg():
    """The pair c1 = WireGuard t1 (s1 active, s2, s3, s7; primary) + WireGuard t2 (s4 active, s5), carried by t2."""
    m = base()
    m['servers'] += [wg('s7', '203.0.113.7')]
    m['servers'][3]['country'] = m['servers'][4]['country'] = 'de'
    m['tunnels'][0]['servers'] = ['s1', 's2', 's3', 's7']
    m['tunnels'][1].update(countries=['de'], servers=['s4', 's5'])
    m['tunnels'][1].pop('other', None)
    m['openvpn'] = []
    m['channels'] = [{'id': 'c1', 'role': 'pair', 'table': 5201, 'prio': 5290, 'mark': None, 'targets': None, 'members': ['t1', 't2'],
                      'active': 't2', 'primary': 't1'}]
    return ov_model.effective(ov_import.upgrade(m))


def struck(ok_at=990.0):
    """every server of t1 struck and blocked by the outage (900-915), the background check: s3 answered at ok_at"""
    return {'fails': {'t1': 5, 't2': 0}, 'good': {'t2': 's4'},
            'strikes': {'s1': [1, 900.0], 's2': [1, 905.0], 's3': [1, 910.0], 's7': [1, 915.0]},
            'blocked': {'s1': 2700.0, 's2': 2700.0, 's3': 2700.0, 's7': 2700.0},
            'failed_at': {'t1': {'s1': 900.0, 's2': 905.0, 's3': 910.0, 's7': 915.0}},
            'warm': {'ok': {'s3': ok_at}}}


class Recover(Twin):
    maxDiff = None

    def decide(self, st, now=NOW, cfg=None):
        return self.call('ov_ctl.decide', pair_wg(), st, {'t1': DEAD, 't2': LIVE}, now, dict(CFG, **(cfg or {})), True, dict(FACTS))

    def test_a_blocked_server_that_answered_is_tried_again(self):
        a, s = self.decide(struck())
        self.assertEqual((a.get('do'), a.get('tunnel'), a.get('server'), a.get('recover')), ('server', 't1', 's3', True))
        self.assertEqual((s['rcv'], s['ttake']['s3']), ({'t1': NOW}, NOW))
        self.assertEqual(s['blocked']['s3'], 2700.0)  # the block and the strike stay (never cleared here)
        self.assertEqual(s['strikes']['s3'], [1, 910.0])

    def test_paced_per_member(self):
        st = struck()
        st['rcv'] = {'t1': NOW - 30}
        a, _s = self.decide(st)
        self.assertIsNone(a.get('recover'))
        st['rcv'] = {'t1': NOW - ov_ctl.RECOVER_EVERY}
        a, _s = self.decide(st)
        self.assertEqual((a.get('server'), a.get('recover')), ('s3', True))

    def test_never_a_stale_or_voided_answer(self):
        a, _s = self.decide(struck(ok_at=905.0))  # the answer came BEFORE its strike (910): no evidence
        self.assertIsNone(a.get('recover'))
        st = struck()
        st['tvoid'] = {'s3': [1, NOW + 300]}  # a take on its answer failed: void for test_void's step
        a, _s = self.decide(st)
        self.assertIsNone(a.get('recover'))
        a, _s = self.decide(struck(ok_at=NOW - 400))  # older than walk_fresh
        self.assertIsNone(a.get('recover'))
        st = struck()
        st['blocked'].pop('s3')  # not blocked: the ordinary repair walk takes it (no recovery path)
        a, _s = self.decide(st)
        self.assertIsNone(a.get('recover'))


class Probe(Twin):
    """Codex 148 r1 #1: while t2 carries, the dead t1's BLOCKED servers get the background check (warm_pick) - the evidence recover_live
    needs; never the active one, each at most every RECOVER_PROBE_EVERY s, nothing when the carrier itself is dead"""
    maxDiff = None

    def pick(self, st, now=NOW):
        return self.call('ov_ctl.warm_pick', pair_wg(), st, now, {}, {'sessions': 0})

    def test_blocked_servers_of_the_dead_member_are_checked(self):
        st = struck()
        st.pop('warm')
        self.assertEqual(self.pick(st), {'tunnel': 't1', 'server': 's2', 'recover': True})
        st['warm'] = {'try': {'s2': NOW - 10}}
        self.assertEqual(self.pick(st)['server'], 's3')
        st['warm'] = {'try': {'s2': NOW - 10, 's3': NOW - 10, 's7': NOW - 10}}
        # a13-160: no dead server again yet; the ordinary check of the live carrier's spare goes on
        self.assertEqual(self.pick(st), {'tunnel': 't2', 'server': 's5'})
        st['warm'] = {'try': {'s2': NOW - 60, 's3': NOW - 10, 's7': NOW - 10}}
        self.assertEqual(self.pick(st)['server'], 's2')
        # Codex 148 r2 #2: the least recently checked first - a never checked one before all, then the oldest check (no s2/s3 cycle)
        st['warm'] = {'try': {'s2': NOW - 100, 's3': NOW - 70}}
        self.assertEqual(self.pick(st)['server'], 's7')
        st['warm'] = {'try': {'s2': NOW - 70, 's3': NOW - 100, 's7': NOW - 80}}
        self.assertEqual(self.pick(st)['server'], 's3')
        st = struck()
        st['fails']['t2'] = 5  # the carrier is dead too: the continuous test's job, not this one
        self.assertIsNone(self.pick(st))


class Mute(Twin):
    """Codex 148 r1 #3 / #4: only a CONFIRMED silence leaves a mute mark (after the slow verdict, never a fresh handshake, a cookie);
    an answer clears it"""
    maxDiff = None

    def after(self, st, action, ok=False):
        return self.call('ov_ctl.after', st, dict({'do': 'server', 'tunnel': 't1', 'server': 's2'}, **action), ok, NOW, {}, pair_wg())

    def test_marks(self):
        s = self.after({}, {'silent': 5})
        self.assertNotIn('mute', s)  # slow: under dead_wait, no counters
        # Codex 148 r2 #1: the counters prove no answer - the first 10.2-s attempt counts (handshake_wait 10 < dead_wait 11: slow verdict)
        s1 = self.after({}, {'silent': 10.2, 'diag': C('OWN-HS-SILENT')})
        self.assertEqual((s1['mute'], 's2' in s1['blocked']), ({'t1': {'s2': NOW}}, False))
        self.assertEqual(self.after({}, {'silent': 10.2, 'diag': C('OWN-HS-OTHER')})['mute'], {'t1': {'s2': NOW}})
        self.assertNotIn('mute', self.after({}, {'silent': 10.2, 'diag': C('OWN-HS-NOT-US')}))
        s = self.after({}, {'silent': 12})
        self.assertEqual(s['mute'], {'t1': {'s2': NOW}})
        self.assertEqual(s['failed_at']['t1']['s2'], NOW)
        self.assertNotIn('mute', self.after({}, {'hs_fresh': True}))  # a pending timeout after a fresh handshake
        self.assertNotIn('mute', self.after({}, {'diag': C('OWN-HS-COOKIE')}))
        self.assertEqual(self.after({}, {})['mute'], {'t1': {'s2': NOW}})  # a pending timeout without a handshake
        s2 = self.after(s, {}, True)  # it answered
        self.assertNotIn('mute', s2)
        old = {'mute': {'t9': {'x': NOW - 4000}, 't1': {'s3': NOW - 10}}}
        self.assertEqual(self.after(old, {})['mute'], {'t1': {'s2': NOW, 's3': NOW - 10}})  # every row pruned (t9 is gone)


class Freeze(Twin):
    def test_mute_moves_with_its_failure(self):
        """Codex 148 r3 #4: the WAN freeze moves failed_at; the silence mark of that very failure moves with it (an older one stays)"""
        raw = self.call('ov_persist.freeze', {'failed_at': {'t1': {'s2': 100.0, 's3': 120.0}}, 'mute': {'t1': {'s2': 100.0, 's3': 50.0}}}, 2.0)
        self.assertEqual((raw['failed_at'], raw['mute']), ({'t1': {'s2': 102.0, 's3': 122.0}}, {'t1': {'s2': 102.0, 's3': 50.0}}))


class _T:
    def __init__(self):
        self.entry, self.ep, self.att, self.sil = {'id': 'v1', 'servers': [{'id': 'h1', 'port': 1194, 'proto': 'udp'}]}, 500, None, None
        self.lines = []

    def log(self, code, f):
        self.lines.append((code, f))


class SilentHosts(unittest.TestCase):
    def test_only_network_failures_distinct_hosts_current_episode(self):
        t = _T()
        att = ov_ovrun.Tunnel._attempt
        for host, res in (('1.1.1.1', {'ok': False, 'unreached': True}), ('1.1.1.1', {'ok': False, 'unreached': True}),
                          ('2.2.2.2', {'ok': False}), ('3.3.3.3', {'ok': False, 'auth': True}), ('4.4.4.4', {'ok': True})):
            att(t, {'idx': 0, 'host': host}, res)
        self.assertEqual(t.sil, [500, {'1.1.1.1': True, '2.2.2.2': True}])
        app = ov_main.App.__new__(ov_main.App)
        app._ov = {'v1': t}
        self.assertEqual(app.ovpn_silent(), {'v1': [500, 2]})
        t.ep = 600  # a new episode: the old hosts never count, the next failure starts a new set
        self.assertEqual(app.ovpn_silent(), {})
        att(t, {'idx': 0, 'host': '5.5.5.5', 'start_err': True}, {'ok': False})
        att(t, {'idx': 0, 'host': '6.6.6.6'}, {'ok': False, 'unreached': True})
        self.assertEqual(app.ovpn_silent(), {'v1': [600, 1]})

    def test_freeze_moves_the_current_episode_evidence(self):
        """Codex 148 r4 #3: the WAN freeze moves walk_ep by d - the executor's episode and its silent hosts of THAT episode move with it
        (ovpn_silent still counts them on the next tick); an older episode's set stays as it was (it never counts anyway)"""
        t, o = _T(), _T()
        t.st = o.st = {}
        t.sil, o.sil, o.ep = [500, {'1.1.1.1': True}], [400, {'2.2.2.2': True}], 500
        app = ov_main.App.__new__(ov_main.App)
        app._ov = {'v1': t, 'v2': o}
        app._ovhosts = {}
        app._walk_freeze_hosts({}, 2)
        self.assertEqual((t.ep, t.sil[0], o.ep, o.sil[0]), (502, 502, 502, 400))
        self.assertEqual(app.ovpn_silent(), {'v1': [502, 1]})
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn("if type(t.sil)=='table' and t.sil[1]==t.ep then t.sil[1]=t.ep+d end", lua)

    def test_twins_wired(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn("facts['ovpn_silent'] = self.ovpn_silent()", py)
        self.assertIn('facts.ovpn_silent=self:ovpn_silent()', lua)
        self.assertIn("'ovpn_busy', 'ovpn_tried', 'ovpn_silent', 'ovpn_host')", py)
        self.assertIn("'ovpn_busy','ovpn_tried','ovpn_silent','ovpn_host'}", lua)
        lr = (PKG / 'lua' / 'ov_ovrun.lua').read_text(encoding='utf-8')
        self.assertIn("(f.why=='silent' or f.why=='down' or f.why=='probe') and type(job.host)=='string'", lr)


class SameBoot(unittest.TestCase):
    def test_boot_model_only_on_a_cold_boot(self):
        """Codex 147 r1 #3: a daemon restart in the same boot (our links + the kill switch live) keeps the committed carrier - the reserve
        included; boot_model (back to the main provider) only on a cold boot. Both twins check the live state BEFORE boot_model."""
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        i, j = py.index("live0 = self.kernel(model)['observed']"), py.index('model, moved = ov_prov.boot_model(model)')
        self.assertLess(i, j)
        self.assertIn("if not (live0 is not None and live0['links'] and live0.get('nft_present')):", py[i:j])
        i, j = lua.index('local live0=self:kernel(model).observed'), lua.index('model,moved=PV.boot_model(model)')
        self.assertLess(i, j)
        self.assertIn('if not (live0~=nil and #live0.links>0 and live0.nft_present) then', lua[i:j])


if __name__ == '__main__':
    unittest.main()
