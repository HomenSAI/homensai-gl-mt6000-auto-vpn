# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-153: the MT6000 night of 24.12.2026 (matrix of 152) and the full reading of 152:
  a  70 % loss: one opened site no longer throws the row of failed checks away (the LAN was dark for 144 s)
  b  heavy loss with no other WireGuard server, or on an OpenVPN carrier: the LAN moves to a live other protocol
  c  the owner changed the server: the page never says «not checked» because of the old one
  d  the page: a working bridge is a bridge; an old state says nothing about «now»; one failure is one switch
  e  the kill switch is kept only whole; the return to GL without a kernel read keeps the block
  f  one name = one value: no constant of the daemon is defined twice"""
import ast
import re
import subprocess
import sys
import unittest

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MOD = ROOT / 'files/usr/lib/homensai-ov'
sys.path.insert(0, str(MOD / 'py'))
import ov_ctl  # noqa: E402
import ov_dns  # noqa: E402
import ov_exec  # noqa: E402
import ov_health  # noqa: E402
import ov_main  # noqa: E402
import ov_online  # noqa: E402
import ov_provctl  # noqa: E402
import ov_state  # noqa: E402
import ov_trans  # noqa: E402
import ov_world150 as W  # noqa: E402
from test_ov_fix150 import LUA, lua, norm  # noqa: E402

C = ov_ctl.C


class Row(unittest.TestCase):
    """a: the row of checks through which the sites did not open"""
    def run_row(self, seq):
        """seq = [(at, opened, asked)] -> noyes at the last check"""
        m = {}
        for at, ok, asked in seq:
            ov_online.note(m, 't1', 't1', 's1', 'i1', 'light' if asked == 1 else 'full', {'ok': ok, 'asked': asked, 'net': asked - ok}, None, at)
        return ov_online.noyes(m, 't1', 'i1', seq[-1][0])

    def test_one_opened_site_keeps_the_row(self):
        # the night's shape: a light miss, a check with one site of six, then misses with one more opened site
        seq = [(0, 0, 1), (1, 1, 6)] + [(5 * i, 1 if i == 4 else 0, 6) for i in range(1, 8)]
        self.assertEqual(self.run_row(seq), 35.0)

    def test_a_working_server_with_five_blocked_sites_has_no_row(self):
        seq = [(5 * i, 0 if i % 5 == 4 else 1, 6) for i in range(30)]
        self.assertLess(self.run_row(seq), ov_health.Q_SITE)

    def test_tiny_pages_beside_silent_addresses(self):
        """the journal of the night: one page of six in every second check, no address over HTTPS"""
        def last(addr_ok, opened=1):
            m = {}
            for i in range(9):
                ok = opened if i % 2 else 0
                ov_online.note(m, 't1', 't1', 's1', 'i1', 'full', {'ok': ok, 'asked': 6, 'net': 6 - ok, 'addr': 2, 'addr_net': 2 - addr_ok, 'addr_ok': addr_ok}, 5000, 5 * i)
            return ov_online.noyes(m, 't1', 'i1', 40)
        self.assertEqual(last(0), 40.0)
        self.assertLess(last(1), ov_health.Q_SITE)  # an address replies over HTTPS: the internet is there, the pages are blocked on the way

    def test_a_yes_ends_the_row(self):
        self.assertIsNone(self.run_row([(0, 0, 1), (5, 0, 6), (10, 3, 6)]))

    def test_one_run_is_signalled_once_when_its_start_moves(self):
        memo, fire = ov_health.site_due({}, 't1', True, True, 31.0, 100.0)
        self.assertTrue(fire)
        memo, fire = ov_health.site_due(memo, 't1', True, True, 55.0, 104.0)  # the row now reaches further back: the same run
        self.assertFalse(fire)
        memo, fire = ov_health.site_due(memo, 't1', True, True, 31.0, 140.0)  # began after the last signal: a new run
        self.assertTrue(fire)

    def test_an_old_failure_is_not_made_young(self):
        m, c = {}, ov_online.cfg({})
        no = {'ok': 0, 'asked': 6, 'net': 6}
        for at in (0, 5, 10):
            ov_online.note(m, 't1', 't1', 's1', 'i1', 'full', no, 0, at)
        far = 10 + 3 * max(c['online_fresh'], 2 * c['online_reserve'])
        ov_online.note(m, 't1', 't1', 's1', 'i1', 'full', dict(no, addr=2, addr_net=0, addr_ok=2), 0, far)
        self.assertIs(ov_online.stamp({'t1': {'ok': True}}, m, {'t1': 'i1'}, far + 1, c)['t1']['ok'], True)


class Loss(unittest.TestCase):
    """b: the random world of test_ov_fix150 (both twins: every decision is replayed on Lua)"""
    def one(self, seed, kind, **kw):
        s = W.Sim(q=0, r=1, record=LUA is not None, settings={'provider_failover': 0}, **kw)
        try:
            s.w.busy = 5
            s.w.rnd.seed(seed)
            if kind == 'v':
                s.app.cmd_switch('c1', 'v1')
                s.tick(30)
                ov_exec.write_json(s.app.p('manual.json'), {}, sync=False)
            a = s.on()
            self.assertEqual(a[:1], kind)
            s.w.lossy = {s.hosts[a]: 0.6}
            s.w.lan_bytes = 300
            t = s.tick(400, until=lambda: s.on() not in (a, None))
            self.assertIsNotNone(t, (kind, seed))
            self.assertEqual((s.on() or '')[:1], 'v' if kind == 'w' else 'w', seed)
            back = [x for x in range(120) if s.tick(1) is None and s.on() == a]
            self.assertEqual(back, [], seed)  # never back onto the lossy one
            self.assertEqual(s.probs, [])
            if LUA is not None:
                for c, r in zip(s.calls, lua('replay', s.calls)):
                    self.assertEqual(norm(r['r']), norm(c['out']), c['fn'])
            return bool(s.said('OWN-QUALITY-FAIL')), t
        finally:
            s.end()

    def many(self, kind, **kw):
        got = [self.one(seed, kind, **kw) for seed in range(8)]
        if kind == 'w':
            self.assertTrue(any(x[0] for x in got), got)  # at least one left by the site signal, not by missed answers
        self.assertLessEqual(max(x[1] for x in got), 120, got)

    def test_the_only_wireguard_server_is_left(self):
        self.many('w', n=1, m=1)

    def test_an_openvpn_carrier_is_left(self):
        self.many('v', n=2, m=1)

    def test_the_signal_on_an_openvpn_carrier(self):
        """the ping gets through, the sites do not: the site signal alone moves the LAN (it was never raised for OpenVPN)"""
        s = W.Sim(q=0, r=1, n=2, m=1, settings={'provider_failover': 0})
        try:
            s.app.cmd_switch('c1', 'v1')
            s.tick(60)
            model, st, now = s.app.model(), s.st(), s.w.t
            st.pop('_note', None), st.pop('_lnote', None)
            pr = {'v1': {'ok': True, 'ready': False, 'noyes': 31.0}, 't1': {'ok': True, 'ready': 1.0}}
            hf = {}
            out = s.app.analog_step(model, dict(pr), st, now, hf)
            self.assertEqual(out['v1'].get('force'), 'OWN-QUALITY-FAIL')
            args = [model, st, out, now, {}, None, {'ovpn_untried': {}}]
            act, _st = ov_ctl.decide(*args)
            self.assertEqual((act['do'], act.get('tunnel'), act['code']), ('switch', 't1', C('OWN-CHANNEL-SWITCH')))
            pr['t1']['ready'] = False  # no site confirmed through the other one: nothing moves
            self.assertNotIn('force', s.app.analog_step(model, dict(pr), st, now, {})['v1'])
        finally:
            s.end()

    def test_nothing_else_answers_nothing_moves(self):
        s = W.Sim(q=0, r=1, n=1, m=1, settings={'provider_failover': 0})
        try:
            a = s.on()
            s.kill('v')
            s.tick(60)
            model = s.app.model()
            self.assertFalse(ov_ctl.signal_other(model, s.st(), model['channels'][0]['active'], {'t1': {'ok': True, 'ready': False}, 'v1': {'ok': False}}))
            self.assertEqual(s.on(), a)
        finally:
            s.end()


class Page(unittest.TestCase):
    """c + d"""
    ST = {'settings': {'fails_needed': 2}, 'tunnels': [{'tunnel': 't1', 'server': 's1', 'fails': 0, 'ok_since': 10.0}], 'pending': {}}

    def test_the_server_of_the_owner_becomes_the_good_one(self):
        s = W.Sim(q=0, r=1, n=3, m=1, settings={'provider_failover': 0})
        try:
            s.kill(s.on())  # a change of its own makes a «good» server first
            self.assertIsNotNone(s.tick(300, until=lambda: (s.st().get('good') or {}).get('t1') and (s.on() or '')[:1] == 'w'))
            s.w.dead.clear()
            s.tick(30)
            a = s.on()
            b = next(x for x in ('w1', 'w2', 'w3') if x != a)
            s.app.server_now('t1', b)
            s.tick(40)
            self.assertEqual(s.on(), b)
            self.assertEqual(s.st()['good'].get('t1'), b)
            self.assertNotIn('t1', s.st().get('pending') or {})
        finally:
            s.end()

    def test_a_reserve_openvpn_is_judged_by_its_own_tier(self):
        st = {'settings': {'fails_needed': 2}, 'tunnels': [], 'pending': {}, 'ovpn': {'v2': {'verdict': 'alive'}},
              'ctl': {'stats': {}, 'fails': {}, 'prov': {'rst': {'stats': {'v2': {}}, 'fails': {'v2': 2}}}}}
        self.assertEqual(ov_state.verdict_of(st, 'v2')[0], 'dead')
        st['ctl']['prov']['rst']['fails'] = {}
        self.assertEqual(ov_state.verdict_of(st, 'v2')[0], 'alive')

    def test_an_old_state_says_nothing_about_now(self):
        s = {'meta': {'up': 100, 'boot': 'b', 'source': 'daemon', 'daemon': {'pid': 7}}, 'internet': {'lan': 'down', 'down_since': 5},
             'stats24': {'gaps': {'n': 3, 'now_down_since': 5}}, 'headline': {'key': 'ok'}}
        x = ov_state.serve(s, 101, 'b', False)
        self.assertEqual((x['meta']['stale_reason'], x['internet']['down_since'], x['stats24']['gaps']), ('daemon', None, {'n': 3, 'now_down_since': None}))
        self.assertEqual(ov_state.serve(s, 101, 'b', True, None, 8)['meta']['stale_reason'], 'restart')  # written by the daemon before this one
        self.assertIs(ov_state.serve(s, 101, 'b', True, None, 7)['meta']['fresh'], True)

    def test_one_failure_is_one_switch(self):
        d = [[10, 'bridge-start', 15, 1, 'c1'], [20, 'bridge-end', 600, 0, 'c1'], [30, 'provider-bridge', 20, 1, 'c1'], [40, 'provider-failover', 90, 0, 'c1'],
             [50, 'provider-failover', 70, 1, 'c1'], [60, 'recovered', 5, 1, 'c1']]
        x = ov_trans.day({'d': d}, 100, 'c1')
        self.assertEqual((x['n'], x['max_ds']), (3, 70))
        self.assertEqual(sum(k['n'] for k in x['kinds']), 6)  # every record stays in the list by kind


class Parts(unittest.TestCase):
    MODEL = {'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1'], 'active': 'v2'}], 'tunnels': [{'id': 't1', 'dev': 'ovw1', 'active': 's1'}],
             'servers': [{'id': 's1', 'identity': 'i1', 'country': 'de'}], 'identities': [{'id': 'i1', 'dns': ['10.8.0.1']}],
             'openvpn': [{'id': 'v2', 'servers': [{'id': 'h1', 'host': '9.9.9.1', 'country': 'nl'}]}]}

    def test_the_reserve_brings_public_resolvers(self):
        self.assertEqual(ov_dns.servers(self.MODEL, ['1.1.1.1']), ['10.8.0.1', '1.1.1.1'])
        m = dict(self.MODEL, channels=[dict(self.MODEL['channels'][0], active='t1')])
        self.assertEqual(ov_dns.servers(m, ['1.1.1.1']), ['10.8.0.1'])

    def test_the_country_of_an_openvpn_member(self):
        f = {'ovpn_host': {'v2': '9.9.9.1'}}
        self.assertEqual([ov_provctl._exit_country(self.MODEL, x, f) for x in ('t1', 'v2')], ['de', 'nl'])
        self.assertIsNone(ov_provctl._exit_country(self.MODEL, 'v2', {}))
        self.assertEqual([ov_provctl._lane_need({'character': x}, {'fails_needed': 2}) for x in ('stable', 'fast', None)], [3, 2, 2])

    def app(self, seen):
        """a bare daemon object: the kernel answers `seen` in turn"""
        a = ov_main.App.__new__(ov_main.App)
        a.did = []
        a.kernel = lambda _m: {'observed': seen.pop(0) if seen else None}
        a.fw_backend = lambda: 'nft'
        a.killswitch_rearm = lambda rebuild=False: a.did.append(('rearm', rebuild))
        return a

    def test_a_broken_kill_switch_is_not_kept(self):
        whole = {'links': [1], 'nft_present': True}
        broken = dict(whole, nft_broken=True)
        keep = ov_exec.read_json
        try:
            for guard, seen, want, did in ((None, [], whole, []), (None, [whole], whole, 1), ({}, [broken], None, 1), (None, [broken], broken, 1)):
                a = self.app(list(seen))
                a.r = lambda n: n
                ov_exec.read_json = lambda p, g=guard: g if p == 'guard.json' else None
                self.assertEqual(a.kept_whole({}, whole if did == [] else broken), want)
                self.assertEqual(a.did, [('rearm', True)] if did == 1 else [])
        finally:
            ov_exec.read_json = keep

    def test_the_blind_return_keeps_the_block(self):
        py, lu = (MOD / 'py/ov_main.py').read_text(encoding='utf-8'), (MOD / 'lua/ov_main.lua').read_text(encoding='utf-8')
        for text, start, needles in ((py, 'def _restore_blind', ('self.hold_keep(b, reason) is not None', 'self.killswitch_rearm(True)', 'self._hold_begin(', 'self._remove_ours(model)')),
                                     (lu, 'function App:restore_blind', ('self:hold_keep(b,reason)~=nil', 'self:killswitch_rearm(true)', 'self:hold_begin(', 'self:remove_ours(model)'))):
            body = text[text.index(start):][:2600]
            at = [body.index(x) for x in needles]
            self.assertEqual(at, sorted(at))

    def test_the_blind_return_in_action(self):
        """hold wanted: the tunnels go, the block is written anew, nothing lifts it; no hold: as before"""
        apply = ov_exec.apply
        try:
            ov_exec.apply = lambda *a, **k: {'phase': 'COMMITTED'}
            for keep, want in (({}, ['link ovw1', 'routes', 'rearm', 'hold']), (None, ['remove', 'lift'])):
                a, did = ov_main.App.__new__(ov_main.App), []
                a.ctx = type('X', (), {'run': lambda _s, argv, *x, **k: did.append('link ' + argv[-1]) or (0, '', '')})()
                a.p = a.r = lambda n: '/nonexistent/' + n
                a.hold_keep = lambda b, r, k=keep: k
                a.killswitch_routes = lambda m: did.append('routes')
                a.killswitch_rearm = lambda x=False: did.append('rearm')
                a._hold_begin = lambda b, r, f: did.append('hold')
                a._remove_ours = lambda m: did.append('remove')
                a.guard_lift = lambda by: did.append('lift')
                for n in ('_restore_done', 'dns_stop', 'ovpn_down', 'set_mode', 'gl_backup_retire', '_return_end', '_restore_tries_clear', 'walk_clear',
                          'say', 'gl_settle_start'):
                    setattr(a, n, lambda *x, **k: None)
                a._restore_blind({'up': [], 'links': [], 'rules': []}, {'tunnels': [{'dev': 'ovw1'}]}, 'watchdog-restoring', True)
                self.assertEqual(did, want)
        finally:
            ov_exec.apply = apply

    def test_every_constant_has_one_value(self):
        """f: Lua kept the last App.CLAIM_TTL (30), Python the last CLAIM_TTL (300): one name, two rules, two different routers"""
        for f in sorted((MOD / 'lua').glob('*.lua')):
            names = re.findall(r'^((?:App|M)\.[A-Z][A-Z0-9_]*)=', f.read_text(encoding='utf-8'), re.M)
            self.assertEqual(sorted({x for x in names if names.count(x) > 1}), [], f.name)
        for f in sorted((MOD / 'py').glob('*.py')):
            tree = ast.parse(f.read_text(encoding='utf-8'))
            for body in [tree] + [x for x in tree.body if isinstance(x, ast.ClassDef)]:
                names = [t.id for x in body.body if isinstance(x, ast.Assign) for t in x.targets if isinstance(t, ast.Name) and t.id.isupper()
                         and not any(isinstance(y, ast.Name) and y.id == t.id for y in ast.walk(x.value))]  # A = A + (...) extends one value
                self.assertEqual(sorted({x for x in names if names.count(x) > 1}), [], f.name)

    def test_the_test_ring_reaches_the_second_key(self):
        py, lu = (MOD / 'py/ov_main.py').read_text(encoding='utf-8'), (MOD / 'lua/ov_main.lua').read_text(encoding='utf-8')
        self.assertIn('nxt = other', py)
        self.assertIn('nxt=other', lu)

    @unittest.skipIf(LUA is None, 'no Lua')
    def test_lua_a_failed_sync_is_an_error(self):
        code = ("package.path='%s/lua/?.lua;'..package.path;local E=require('ov_exec');local f='/tmp/ov153.t';os.remove(f);"
                "local ok=pcall(E.write_bytes,f,'x',true);io.write(tostring(ok),' ',io.open(f) and 'there' or 'none')") % MOD
        r = subprocess.run([LUA if isinstance(LUA, str) else 'lua5.1', '-e', code], capture_output=True, text=True)
        self.assertEqual(r.stdout, 'true there', r.stderr)


if __name__ == '__main__':
    unittest.main()
