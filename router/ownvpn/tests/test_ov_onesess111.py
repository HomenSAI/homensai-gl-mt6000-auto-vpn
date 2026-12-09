# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 onesession (owner 01.12 ~11:00, the stand: a second persistent OpenVPN session of the same NordVPN account made
AUTH_FAILED already on the 2nd login): ONE OpenVPN session per account, module-wide.
  OS-1  the provider table: NordVPN 1 (mark 'owner'), an unknown provider 1, Proton Free 1 / Plus 10; the timings untouched (no pace of
        the table: the module's 120 s / 6 per 10 min run)
  OS-2  ov_ovpn.session_plan (both twins): per account the pair's carrier, then the lanes' carriers, then the spares of the pair, then the
        spares of the lanes; a member that holds its session before one that would open a new one; other accounts apart
  OS-3  ov_ovpn.may_try: acct_slot False refuses a NEW session (VPN-OWN-583, the next whole minute); a host change (acct_new False) is not
  OS-4  the stateful scenario over the daemon (ov_main.ovpn_probe / ovpn_action + real ov_ovrun.Tunnel over FakeIO, both twins): the pair
        WireGuard carrier + an OpenVPN spare, a lane with an OpenVPN spare of the SAME NordVPN account, a lane with a Proton spare - never two
        sessions of the NordVPN account at once; the lane spare gets the session when it carries (the pair spare gives its own back first);
        the failover to the pair's OpenVPN spare within the walk (its carrier dead: the claim) takes the session back; Proton apart
  OS-5  a spare without a session is judged by the probe without a login (facts['ovprobe'] of the last tick): alive / dead / not known
  OS-6  the page's count «сессий OpenVPN: n из m» (ov_servers.view sessions_open, both twins)
Python is the reference; the Lua twin must answer alike."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_ovrun  # noqa: E402
import test_ov_ovacct as acct  # noqa: E402
import test_ov_srv as srv  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
S583 = C('OWN-OVPN-ACCT-SESSIONS')


class OS1Table(srv.Twin):
    def test_table(self):
        got = {p: self.call('ov_ovpn.limits', {'id': p, 'plan': pl}) for p, pl in (('nordvpn', None), ('proton', 'free'), ('mullvad', None), ('other', None))}
        self.assertEqual({p: (v['sessions'], v['sessions_mark']) for p, v in got.items()},
                         {'nordvpn': (2, 'owner'), 'proton': (1, 'official'), 'mullvad': (5, 'official'), 'other': (2, 'none')})
        self.assertEqual(self.call('ov_ovpn.limits', {'id': 'proton', 'plan': 'plus'})['sessions'], 10)
        for v in got.values():  # owner: the timings stay the module's (120 s, 6 per 10 min)
            self.assertEqual((v['pace'], v['window'], v['gap']), (None, None, None))
            self.assertEqual(self.call('ov_ovpn.account_cfg', {}, v), {})
        c = ov_ovpn.cfg_now(ov_ovpn.account_cfg({}, got['nordvpn']))
        self.assertEqual((c['login_pace'], c['login_window'], c['login_gap']), (6, 600, 120))


def row(tid, key, mx, rank, holds=False):
    return {'tid': tid, 'key': key, 'max': mx, 'rank': rank, 'holds': holds}


class OS2Plan(srv.Twin):
    def test_ranks(self):
        P, L, PS, LS = ov_ovpn.RANK_PAIR, ov_ovpn.RANK_LANE, ov_ovpn.RANK_PAIR_SPARE, ov_ovpn.RANK_LANE_SPARE
        cases = [
            ([row('v1', 'n', 1, PS), row('v2', 'n', 1, LS)], {'v1': True, 'v2': False}),                       # the pair's spare first
            ([row('v1', 'n', 1, PS, True), row('v2', 'n', 1, L)], {'v1': False, 'v2': True}),                 # a lane carrier beats a spare
            ([row('v1', 'n', 1, P), row('v2', 'n', 1, L, True)], {'v1': True, 'v2': False}),                  # the pair's carrier beats all
            ([row('v2', 'n', 1, LS), row('v3', 'n', 1, LS, True)], {'v2': False, 'v3': True}),                # the holder keeps it
            ([row('v1', 'n', 1, PS), row('v2', 'n', 1, LS), row('v3', 'p', 1, LS)], {'v1': True, 'v2': False, 'v3': True}),  # Proton apart
            ([row('v1', 'p', 10, PS), row('v2', 'p', 10, LS)], {'v1': True, 'v2': True}),                    # Proton Plus 10
            ([row('v1', 'x', None, LS), row('v2', 'x', 0, LS)], {'v1': True, 'v2': True}),                     # no limit known
            ([row('v2', 'n', 1, LS), row('v1', 'n', 1, LS)], {'v1': True, 'v2': False}),                      # then the member id
            ([], {}), ([{'tid': 5}, 'x'], {}),
        ]
        for rows, want in cases:
            self.assertEqual(self.call('ov_ovpn.session_plan', rows), want, rows)

    def test_may_try(self):
        for f, want in (({'acct_slot': False, 'acct_new': True}, [False, S583, 1020]), ({'acct_slot': False, 'acct_new': False}, [True, None, None]),
                        ({'acct_slot': True, 'acct_new': True, 'acct_max': 1, 'acct_open': 0}, [True, None, None]),
                        ({'acct_slot': True, 'acct_new': True, 'acct_max': 1, 'acct_open': 1}, [False, S583, 1020])):
            self.assertEqual(self.call('ov_ovpn.may_try', {}, '198.51.100.1', 1000.5, None, f), want, f)


def nord(tid, n, one=True):
    """rc4 (owner 02.12 ~09:15): NordVPN has 2 sessions by default; the scenarios here check the ONE-session account the owner can
    still set (the page «Сессий…» = 1, entry sessions_max) - one=False = the provider default (2)."""
    e = acct.entry(tid, n)
    e.pop('provider_auto', None)
    for i, s in enumerate(e['servers']):
        s['x509'] = 'CN=de%d.nordvpn.com' % (n * 100 + i)  # NordVPN by its server names (the GL import)
    if one:
        e['sessions_max'] = 1
    return e


def model(active2='t2', active1='t1'):
    """The pair WireGuard t1 + the OpenVPN spare v1, the lane c2 (WireGuard t2 + the OpenVPN spare v2, the SAME NordVPN account), the lane c3
    (WireGuard t3 + the Proton spare v3, its own account)."""
    v3 = acct.entry('v3', 3)
    v3['provider_auto'] = {'id': 'proton', 'plan': 'free'}
    return {'channels': [{'id': 'c1', 'role': 'pair', 'active': active1, 'table': 5201, 'members': ['t1', 'v1']},
                         {'id': 'c2', 'role': 'lane', 'active': active2, 'table': 5202, 'members': ['t2', 'v2']},
                         {'id': 'c3', 'role': 'lane', 'active': 't3', 'table': 5203, 'members': ['t3', 'v3']}],
            'openvpn': [nord('v1', 1), nord('v2', 2), v3], 'tunnels': [], 'servers': []}


LIVE = acct.LIVE
STEPS = [
    {'boot': 'b1', 'now': 100},                                                     # v1 (pair spare) + v3 (Proton) start, v2 waits
    {'now': 101, 'io': {'v1': LIVE, 'v3': LIVE}},
    {'now': 102},
    {'now': 110, 'model': model(active2='v2')},                                     # the lane carries over v2: v1 gives its session back
    {'now': 111, 'model': model(active2='v2'), 'io': {'v2': LIVE}},
    # the pair's WG dead: v1 must carry. walkfix R1 (review A R1 / B H1): this step used to hand the daemon a 'restart' the controller never
    # sent (it sent a switch onto v1, refused 131 for ever); the controller's own action now - ov_ctl._carry_held turns the switch onto the
    # held v1 into a login ('server', the probed host when there is one; test_ov_walkfix111.R1Carry checks decide gives exactly that)
    {'now': 112, 'model': model(active2='v2'), 'act': 'server', 'tid': 'v1', 'st': {'fails': {'t1': 3}}},
    {'now': 113, 'model': model(active2='v2')},
    {'now': 114, 'model': model(active2='v2', active1='v1'), 'io': {'v1': LIVE}},  # the pair carries over v1
    {'now': 115, 'model': model(active2='v2', active1='v1')},
]


def case():
    return {'model': model(), 'steps': STEPS, 'users': {'v1': 'nord-acc', 'v2': 'nord-acc', 'v3': 'proton-acc'}, 'ovpn': acct.NO_GAP,
            'sess': True}


def lists(x):
    """Lua writes an empty list as {}: the same as []."""
    if isinstance(x, dict):
        return {k: lists(v) for k, v in x.items()}
    if isinstance(x, list):
        return [lists(v) for v in x]
    return x


class OS4Scenario(unittest.TestCase):
    def check(self, out):
        sess = [o['sess'] or [] for o in out]
        for i, s in enumerate(sess):
            self.assertLessEqual(len([t for t in s if t in ('v1', 'v2')]), 1, 'two NordVPN sessions after step %d: %s' % (i, s))
        self.assertEqual(sess, [['v1', 'v3'], ['v1', 'v3'], ['v1', 'v3'], ['v2', 'v3'], ['v2', 'v3'], ['v1', 'v3'], ['v1', 'v3'], ['v1', 'v3'],
                                ['v1', 'v3']])
        self.assertEqual([o['new'] or {} for o in out], [{'v1': 1, 'v3': 1}, {}, {}, {'v2': 1}, {}, {'v1': 1}, {}, {}, {}])
        self.assertEqual((out[0]['code'].get('v2'), out[3]['code'].get('v1'), out[5]['code'].get('v2')), (S583, S583, S583))
        self.assertNotIn('v3', [t for o in out for t, c in (o['code'] or {}).items() if c == S583])  # Proton never waits for NordVPN

    def test_python(self):
        self.check(acct.run_py(case()))

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        self.assertEqual(lists(acct.run_lua(case())), lists(acct.run_py(case())))


# integ -111 (lanespare x onesession): the lane c2 carries over its WireGuard t2 (healthy); its dead OpenVPN spare v2 is repaired by the
# controller (ov_ctl._lane_spare_fix -> a restart of v2 while t2 is fine). v2 shares the NordVPN account with the pair spare v1, which holds
# the account's one session: the repair waits (VPN-OWN-583), it never opens a second NordVPN session; no claim (the lane's carrier is alive).
LANE_SPARE_STEPS = [
    {'boot': 'b1', 'now': 100},                                                     # v1 (pair spare) + v3 (Proton) start, v2 waits
    {'now': 101, 'io': {'v1': LIVE, 'v3': LIVE}},
    {'now': 102, 'act': 'restart', 'tid': 'v2', 'st': {'fails': {'v2': 3, 't2': 0}}},   # the lane spare repair of v2
    {'now': 103, 'act': 'server', 'tid': 'v2', 'st': {'fails': {'v2': 4, 't2': 0}}},    # again, by a server change
    {'now': 104},
]


class OS4bLaneSpare(unittest.TestCase):
    def case(self):
        return dict(case(), steps=LANE_SPARE_STEPS)

    def check(self, out):
        for i, o in enumerate(out):
            self.assertLessEqual(len([t for t in o['sess'] or [] if t in ('v1', 'v2')]), 1, 'two NordVPN sessions after step %d: %s' % (i, o['sess']))
            self.assertNotIn('v2', o['new'] or {}, 'the lane spare v2 started a NordVPN session at step %d' % i)
        self.assertEqual([o['sess'] for o in out[1:]], [['v1', 'v3']] * 4)
        self.assertEqual([(o['code'] or {}).get('v2') for o in out[2:4]], [S583, S583])  # the repair waits for the account's session

    def test_python(self):
        self.check(acct.run_py(self.case()))

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        self.assertEqual(lists(acct.run_lua(self.case())), lists(acct.run_py(self.case())))


class OS5Probe(unittest.TestCase):
    def test_held_spare_by_the_probe(self):
        keep = ov_ovrun.RealIO
        try:
            with tempfile.TemporaryDirectory() as d:
                os.makedirs(os.path.join(d, 'conf'))
                os.makedirs(os.path.join(d, 'ram'))
                c = case()
                app = acct.make_app(c, d, 'b1', {}, {})
                m = model()
                app.ovpn_probe(m, 100)
                host = m['openvpn'][1]['servers'][0]['host']
                self.assertEqual(app._ovslot, {'v1': True, 'v2': False, 'v3': True})
                for seen, want in ((None, None), ({host: {'alive': True, 'at': 150}}, True), ({host: {'alive': False, 'at': 150}}, False),
                                   ({host: {'alive': True, 'at': 100 - 601 + 50}}, None)):
                    app._ovprobe_seen = seen
                    out = app.ovpn_probe(m, 150)
                    self.assertEqual(app._ovcheck['v2']['probe'], want, seen)
                    self.assertEqual(out['v2'], {'ok': False, 'rtt': None, 'skip': True} if want is None else {'ok': want, 'rtt': None, 'held': True})
                    self.assertEqual(app._ovcheck['v2']['verdict'], 'held')
                # a held CARRIER is dead for the controller (never «alive» without a device): the pair carries over v1, the lane over v2
                app._ovprobe_seen = {host: {'alive': True, 'at': 200}}
                out = app.ovpn_probe(model(active2='v2', active1='v1'), 200)
                self.assertEqual((app._ovslot['v2'], out['v2']), (False, {'ok': False, 'rtt': None, 'held': True}))
        finally:
            ov_ovrun.RealIO = keep


class OS6View(srv.Twin):
    def test_sessions_open(self):
        m = srv.base()
        ov = {'v1': {'dev': 'ovo1', 'verdict': 'alive'}, 'v2': {'dev': None, 'verdict': 'held'}}
        v = self.call('ov_servers.view', m, {'mode': 'on', 'now': 1000, 'ctl': ov_ctl.prune({}, 1000, None), 'login': ['v1', 'v2'], 'ovpn': ov,
                                             'ovpn_acct': {'v1': 'a1', 'v2': 'a1'}})
        p = {x['id']: x for x in v['profiles']}
        self.assertEqual((p['v1']['sessions_open'], p['v2']['sessions_open'], p['v1']['provider']['sessions']), (1, 1, 2))
        v = self.call('ov_servers.view', m, {'mode': 'on', 'now': 1000, 'ctl': ov_ctl.prune({}, 1000, None), 'login': [], 'ovpn': ov})
        self.assertEqual([x['sessions_open'] for x in v['profiles']], [1, 0])  # no account ids: each profile alone
        self.assertNotIn('nord-acc', json.dumps(v))


# ---------------------------------------------------------------- owner 01.12 ~12:40 / ~12:45: the sessions are configurable 1..20, the need
class OS7Configurable(srv.Twin):
    def test_account_sessions(self):
        n = nord('v1', 1, one=False)
        bare = {k: v for k, v in acct.entry('v9', 9).items() if k != 'provider_auto'}  # an unknown provider
        for e, cfg, want in ((dict(n, sessions_max=2), None, [2, 'account']), (n, None, [2, 'provider']), (dict(n, sessions_max=25), None, [2, 'provider']),
                             (dict(n, sessions_max=0), None, [2, 'provider']), (bare, {'sessions_default': 3}, [3, 'settings']),
                             (bare, None, [2, 'settings']), (bare, {'sessions_default': 1}, [1, 'settings']), (bare, {'sessions_default': 50}, [20, 'settings']),
                             (dict(bare, provider_auto={'id': 'proton', 'plan': 'plus'}), None, [10, 'provider'])):
            self.assertEqual(self.call('ov_ovpn.account_sessions', e, None, cfg), want, (e.get('sessions_max'), cfg))
        v = self.call('ov_ovpn.provider_view', dict(n, sessions_max=2))
        self.assertEqual((v['sessions'], v['sessions_by'], v['sessions_own'], v['sessions_max']), (2, 'account', 2, 20))
        for val, ok in ((1, True), (20, True), (0, False), (21, False)):
            self.assertEqual(self.call('ov_ovpn.page_set', {}, 'ovpn_sessions_default', val) is not None, ok, val)
        self.assertEqual(self.call('ov_ovpn.page_view', {'sessions_default': 4})['ovpn_sessions_default'], 4)
        self.assertEqual(self.call('ov_ovpn.page_view', None)['ovpn_sessions_default'], 2)  # rc4 (owner 02.12): 2 by default

    def test_op_sessions(self):
        m = srv.base()
        r = self.call('ov_servers.edit', m, srv.USEC, [{'op': 'sessions', 'profile': 'v1', 'sessions': 2}], srv.CTX_ON, raw=True)
        self.assertTrue(r['ok'], r)
        self.assertEqual((r['results'][0]['code'], r['model']['openvpn'][0]['sessions_max']), (C('OWN-OVPN-PROVIDER-SET'), 2))
        r2 = self.call('ov_servers.edit', r['model'], srv.USEC, [{'op': 'sessions', 'profile': 'v1', 'sessions': ''}], srv.CTX_ON, raw=True)
        self.assertNotIn('sessions_max', r2['model']['openvpn'][0])
        for v in (0, 21, 'x', 2.5):
            bad = self.call('ov_servers.edit', m, srv.USEC, [{'op': 'sessions', 'profile': 'v1', 'sessions': v}], srv.CTX_ON, raw=True)
            self.assertEqual((bad['ok'], bad['errors'][0]['why']), (False, 'form'), v)
        v = self.call('ov_servers.view', r['model'], {'mode': 'on', 'now': 1000, 'ctl': ov_ctl.prune({}, 1000, None), 'login': [],
                                                       'ovpn_need': {'v1': {'need': 3, 'allowed': 2, 'wait': ['c4']}, 'v2': {'need': 'x'}}})
        p = {x['id']: x for x in v['profiles']}
        self.assertEqual((p['v1']['sessions_need'], p['v2'].get('sessions_need'), p['v1']['provider']['sessions']),
                         ({'need': 3, 'allowed': 2, 'wait': ['c4']}, None, 2))


N587 = C('OWN-OVPN-SESSIONS-NEED')


def model3(mx):
    """The pair carries over v1, the lanes c2 / c4 over v2 / v4 - all three of the SAME NordVPN account, its limit mx (None = 1: nord() sets the one-session account, rc4)."""
    es = [nord('v1', 1), nord('v2', 2), nord('v4', 4)]
    for e in es:
        if mx is not None:
            e['sessions_max'] = mx
    return {'channels': [{'id': 'c1', 'role': 'pair', 'active': 'v1', 'table': 5201, 'members': ['t1', 'v1']},
                         {'id': 'c2', 'role': 'lane', 'active': 'v2', 'table': 5202, 'members': ['t2', 'v2']},
                         {'id': 'c4', 'role': 'lane', 'active': 'v4', 'table': 5204, 'members': ['t4', 'v4']}],
            'openvpn': es, 'tunnels': [], 'servers': []}


def case3(mx):
    return {'model': model3(mx), 'steps': [{'boot': 'b1', 'now': 100}, {'now': 101}, {'now': 102}],
            'users': {'v1': 'nord-acc', 'v2': 'nord-acc', 'v4': 'nord-acc'}, 'ovpn': acct.NO_GAP, 'sess': True, 'said': [N587]}


class OS8Need(unittest.TestCase):
    def check(self, out, mx):
        sess = [o['sess'] or [] for o in out]
        if mx == 2:  # two sessions allowed, the third waits (583); 3 needed > 2 allowed said once
            self.assertEqual(sess, [['v1', 'v2']] * 3)
            self.assertEqual([o['code'].get('v4') for o in out], [S583] * 3)
            self.assertEqual([o.get('said') for o in out], [[[N587, [['need', 3], ['allowed', 2], ['lines', 'c4'], ['tunnels', 'v1,v2,v4'],
                                                                   ['reason', 'need3-allowed2']]]], None, None])
        elif mx == 3:  # enough: no wait, nothing said
            self.assertEqual(sess, [['v1', 'v2', 'v4']] * 3)
            self.assertEqual([o.get('said') for o in out], [None] * 3)
        else:  # the table's 1: the pair only, both lanes wait
            self.assertEqual(sess, [['v1']] * 3)
            self.assertEqual(out[0]['said'][0][1][:3], [['need', 3], ['allowed', 1], ['lines', 'c2,c4']])

    def test_python(self):
        for mx in (2, 3, None):
            self.check(acct.run_py(case3(mx)), mx)

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        for mx in (2, None):
            self.assertEqual(lists(acct.run_lua(case3(mx))), lists(acct.run_py(case3(mx))))


if __name__ == '__main__':
    unittest.main()
