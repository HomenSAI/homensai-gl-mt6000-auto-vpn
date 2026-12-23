# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 item 31 stage D: the daemon wiring of the provider level (both twins).
  PD-1  ctl_cfg carries the item-31 settings; ov_ctl._st carries st['prov'] untouched through prune / after (the provider state survives
        every ov_ctl call of the daemon)
  PD-2  prov_attach: no reserve chosen = the model as it is (the -110 path, the same object); a chosen reserve = the pair's reserve tier,
        its WireGuard member only in this first step (the OpenVPN of a new provider comes with item 30 and its executor), the kept-up
        members follow prov.up (after 568 / a boot - Nano S3)
  PD-4  (c) per-provider login lists: ovpn-logins.json v1 (main only) / v2 (another provider logged in), a restart reads both
  PD-3  flush_ev says the reserve tier's events too (tier=reserve) and clears both lists
Python is the reference; the Lua twin must answer alike."""
import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_trans  # noqa: E402
import ov_main  # noqa: E402
import ov_stateful111 as H  # noqa: E402

LUA = shutil.which('lua5.1')


def model(reserve=True):
    m = H.model_two(3, 2, 2, 1)
    m['channels'][0].pop('reserve')
    if not reserve:
        m['providers'] = []
    return m


def case_py(m, st):
    with tempfile.TemporaryDirectory() as d:
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        lines = []
        app = ov_main.App(conf, ram, out=lines.append)
        cfg = app.ctl_cfg()
        full, eff = app.prov_attach(m, m, st)
        s2 = ov_ctl.prune(st, 100, cfg)
        app.flush_ev(s2)
        return {'cfg': {k: cfg[k] for k in ov_main.PROV_KEYS}, 'reserve': full['channels'][0].get('reserve'),
                'eff': eff['channels'][0].get('reserve'), 'prov': s2.get('prov'), 'said': sorted(re.findall(r'VPN-OWN-[0-9]+', x)[0] for x in lines if 'VPN-OWN-' in x)}


def case_lua(m, st):
    with tempfile.TemporaryDirectory() as d:
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        r = subprocess.run([LUA, str(HERE / 'ov_driver_provd111.lua'), str(LIBLUA)], input=json.dumps({'conf': conf, 'ram': ram, 'model': m, 'st': st}),
                           capture_output=True, text=True, encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0:
        raise AssertionError('lua failed: %s %s' % (r.stdout[-2000:], r.stderr[-3000:]))
    return json.loads(r.stdout)


ST = {'prov': {'on': 'primary', 'up': ['t3'], 'rst': {'ev': [{'code': 'VPN-OWN-567', 'tunnel': 't3'}]}},
      'ev': [{'code': 'VPN-OWN-561', 'tried_wg': 3}]}


class PD(unittest.TestCase):
    def test_python(self):
        got = case_py(model(), json.loads(json.dumps(ST)))
        self.assertEqual(got['cfg'], {'provider_failover': 1, 'provider_return_after': 120, 'provider_bridge': 1, 'provider_bridge_after': 180, 'provider_bridge_silent': 1,
                                      'reserve_plan': 1, 'reserve_keep': 0})
        self.assertEqual(got['reserve'], {'provider': 'proton', 'members': ['t3', 'v2'], 'primary': 't3', 'keep': ['t3'], 'sessions': 1,
                                          'up': ['t3']})  # (d): + its OpenVPN member
        self.assertEqual(got['eff'], got['reserve'])
        self.assertEqual(got['prov']['up'], ['t3'])  # PD-1: ov_ctl.prune keeps the provider state
        self.assertEqual(got['said'], ['VPN-OWN-561', 'VPN-OWN-567'])
        m0 = model(False)
        app = ov_main.App(tempfile.mkdtemp(), tempfile.mkdtemp(), out=lambda x: None)
        self.assertIs(app.prov_attach(m0, m0, {})[0], m0)

    @unittest.skipUnless(LUA, 'lua5.1 not installed (the Lua twin is checked in the gate image)')
    def test_lua_twin(self):
        for m in (model(), model(False)):
            a, b = case_py(m, json.loads(json.dumps(ST))), case_lua(m, json.loads(json.dumps(ST)))
            self.assertEqual(H.norm(a), H.norm(b))


C = ov_codes.code
LINES = [[10, C('OWN-PROBE-FAIL'), [['tunnel', 't1']]], [20, C('OWN-SERVER-CHANGE'), [['tunnel', 't1'], ['server', 'w2']]],
         [60, C('OWN-PROVIDER-FAILOVER'), [['channel', 'c1'], ['from', 't1'], ['to', 't3'], ['why', 'walk'], ['phase', 'COMMITTED']]],
         [300, C('OWN-PROVIDER-RETURN'), [['channel', 'c1'], ['from', 't3'], ['to', 't1'], ['why', 'steady'], ['phase', 'COMMITTED']]],
         [400, C('OWN-PROBE-FAIL'), [['tunnel', 't1']]],
         [580, C('OWN-PROVIDER-BRIDGE'), [['channel', 'c1'], ['from', 't1'], ['to', 't3'], ['phase', 'COMMITTED']]],
         [900, C('OWN-PROVIDER-FAILOVER'), [['why', 'from-bridge'], ['to', 't3']]]]
KINDS = [[C('OWN-PROVIDER-FAILOVER'), [['why', 'walk']]], [C('OWN-PROVIDER-RETURN'), [['why', 'reserve_dead']]],
         [C('OWN-PROVIDER-RESERVE-HOLD'), [['country', 'DE']]], [C('OWN-PROVIDER-ALL-DEAD'), []], [C('OWN-PROVIDER-BRIDGE'), []],
         [C('OWN-PROVIDER-RETURN-FLAP'), []], [C('OWN-PROVIDER-SESSION-LIMIT'), []], [C('OWN-PROVIDER-FAILOVER-OFF'), []],
         [C('OWN-PROVIDER-EXHAUSTED'), []],
         # a13-119: the end of the walk of the RESERVE tier is the journal only (MT6000 04.12: 4 «no server answers» messages an hour
         # while the main channel carried); the same line of the main tier / a lane is told as before
         [C('OWN-WALK-DONE'), [['tier', 'reserve'], ['tried', 1], ['tunnel', 't4']]], [C('OWN-WALK-DONE'), [['channel', 'c1'], ['tried', 3]]]]


def trans_py():
    s = ov_trans.new()
    s['chans'] = {'c1': {'carrier': 't1', 'members': ['t1', 'v1'], 'taint': False}}
    out = []
    for t, code, f in LINES:
        out += ov_trans.feed(s, t, t, code, f)
    return out


def lua_op(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_provd111.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0:
        raise AssertionError('lua failed: %s %s' % (r.stdout[-2000:], r.stderr[-3000:]))
    return json.loads(r.stdout)


class PDTelegram(unittest.TestCase):
    """(a) the owner sees the provider level: the Telegram kinds of 560-573 and the 203 kinds provider-failover / -bridge / -return"""
    def test_kinds(self):
        got = [list(ov_main.App.notice_kind(c, f)) for c, f in KINDS]
        self.assertEqual(got, [['provider', 'walk'], ['provider-return', 'reserve-dead'], ['provider-hold', 'de'], ['provider-dead', None],
                               ['provider-bridge', None], ['provider-flap', None], ['provider-limit', None], ['provider-off', None],
                               [None, None],  # 561 goes with 560 (the journal only)
                               [None, None], ['all-dead', 'c1']])  # a13-119: the reserve tier's walk end is the journal only; the main one is told
        self.assertIn('provider-dead', ov_main.App.ALERT_NEVER_HELD)
        sys.path.insert(0, str(HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-vpn'))
        import telegram_report as T
        for k in ('provider', 'provider-bridge', 'provider-return', 'provider-flap', 'provider-dead', 'provider-limit', 'provider-off',
                  'provider-hold'):
            for lang in ('en', 'ru'):
                txt = T.ownvpn_text({'kind': k, 'key': 'OWN-PROVIDER-FAILOVER', 'reason': 'walk', 't': 0}, lang)
                self.assertNotIn('%(', txt)
        ru = T.ownvpn_text({'kind': 'provider', 'key': 'OWN-PROVIDER-FAILOVER', 'reason': 'walk', 't': 0}, 'ru')
        self.assertIn(T.OWNVPN_WORDS['provider:walk'][1], ru)

    def test_trans(self):
        recs = trans_py()
        self.assertEqual([(r['kind'], r['ds'], r['bridge'], r['from'], r['to']) for r in recs],
                         [('provider-failover', 500, 0, 't1', 't3'), ('provider-return', 0, 0, 't3', 't1'), ('provider-bridge', 1800, 1, 't1', 't3'),
                          ('provider-failover', 5000, 1, 't1', 't3')])
        self.assertEqual(recs[0]['tried'], 1)
        sm = [ov_trans._rec({'k': r['kind'], 'ds': r['ds'], 'b': r['bridge']}) for r in recs]
        self.assertEqual([ov_trans.gap_of(r) for r in sm], [True, False, True, False])  # Nano S8: after 562 the LAN flowed

    @unittest.skipUnless(LUA, 'lua5.1 not installed (the Lua twin is checked in the gate image)')
    def test_lua_twin_kinds_and_trans(self):
        self.assertEqual(H.norm(lua_op({'op': 'trans', 'lines': LINES})), H.norm(trans_py()))
        self.assertEqual(H.norm(lua_op({'op': 'kinds', 'calls': KINDS})), H.norm([list(ov_main.App.notice_kind(c, f)) for c, f in KINDS]))


LSTEPS = [{'prov': 'nordvpn', 'now': 1000, 'login': True},    # the main provider logs in: ovpn-logins.json stays v1
          {'prov': 'proton', 'now': 1010, 'login': False},    # Proton has its own (empty) list: nothing of the main one
          {'prov': 'proton', 'now': 1020, 'login': True},     # Proton logs in: v2 with both accounts
          {'prov': 'nordvpn', 'now': 1030, 'login': False},   # the main list has no Proton login
          {'prov': 'other', 'now': 1040, 'login': False},     # an 'other' / unknown provider = the main account
          {'restart': True},                                  # a daemon restart reads both back
          {'prov': 'proton', 'now': 1050, 'login': False},
          {'prov': 'nordvpn', 'now': 1060, 'login': True},
          {'prov': 'proton', 'now': 1070, 'login': False}]


def logins_py(conf, ram, steps, primary='nordvpn'):
    import types
    out, app = [], None
    for s in steps:
        if s.get('restart') or app is None:
            app = ov_main.App(conf, ram, out=lambda x: None)
            app._prov_primary = primary
            if s.get('restart'):
                continue
        t = types.SimpleNamespace(entry={'id': 'v1', 'provider': s['prov']}, st={})
        app._ovlogins_in(t, s['now'])
        seen = list(t.st['logins'])
        if s.get('login'):
            t.st['logins'] = seen + [s['now']]
        app._ovlogins_out(t, s['now'])
        p = os.path.join(conf, 'ovpn-logins.json')
        out.append({'seen': seen, 'file': json.loads(Path(p).read_text()) if os.path.exists(p) else None})
    return out


class PDLogins(unittest.TestCase):
    """(c) per-provider accounts: ONE login list per provider account (the pace / refusal of Proton never pauses NordVPN and back, G23);
    ovpn-logins.json = v1 while only the main account exists, v2 {'accounts': {...}} after another provider logged in."""
    def dirs(self):
        d = tempfile.mkdtemp()
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        self.addCleanup(shutil.rmtree, d, True)
        return conf, ram

    def test_python(self):
        conf, ram = self.dirs()
        got = logins_py(conf, ram, LSTEPS)
        self.assertEqual(got[0]['seen'], [])
        self.assertNotIn('accounts', got[0]['file'])  # v1 while only main
        self.assertEqual(got[0]['file']['logins'], [1000])
        self.assertEqual(got[1]['seen'], [])  # Proton: not the main list
        self.assertEqual(got[1]['file']['logins'], [1000])  # nothing logged in: still v1
        f = got[2]['file']  # Proton logged in: v2
        self.assertEqual((f['v'], sorted(f['accounts'])), (2, ['main', 'proton']))
        self.assertEqual((f['accounts']['main']['logins'], f['accounts']['proton']['logins']), ([1000], [1020]))
        self.assertEqual(got[3]['seen'], [1000])  # the main list never carries the Proton login
        self.assertEqual(got[4]['seen'], [1000])  # 'other' = the main account
        self.assertEqual(got[5]['seen'], [1020])  # after the restart: both read back
        self.assertEqual(got[6]['seen'], [1000])
        self.assertEqual(got[7]['seen'], [1020])
        f = got[7]['file']
        self.assertEqual((f['accounts']['main']['logins'], f['accounts']['proton']['logins']), ([1000, 1060], [1020]))
        # no primary known (no reserve attached): every entry is the main account
        conf2, ram2 = self.dirs()
        g = logins_py(conf2, ram2, [{'prov': 'proton', 'now': 5, 'login': True}, {'prov': 'nordvpn', 'now': 6, 'login': False}], primary=None)
        self.assertEqual((g[1]['seen'], 'accounts' in g[1]['file']), ([5], False))
        # the bare list of -79 is the main account's list (the pace survives the upgrade)
        conf4, ram4 = self.dirs()
        Path(conf4, 'ovpn-logins.json').write_text('[900, 950]')
        g = logins_py(conf4, ram4, [{'prov': 'nordvpn', 'now': 1000, 'login': False}])
        self.assertEqual(g[0]['seen'], [900, 950])
        # a test that preset app._ovlg keeps working (the main list)
        conf3, ram3 = self.dirs()
        app = ov_main.App(conf3, ram3, out=lambda x: None)
        app._ovlg, app._ovlg_t, app._ovmarks = [990], None, {}
        import types
        t = types.SimpleNamespace(entry={'id': 'v1', 'provider': 'nordvpn'}, st={})
        app._ovlogins_in(t, 1000)
        self.assertEqual(t.st['logins'], [990])

    @unittest.skipUnless(LUA, 'lua5.1 not installed (the Lua twin is checked in the gate image)')
    def test_lua_twin(self):
        c1, r1 = self.dirs()
        c2, r2 = self.dirs()
        a = logins_py(c1, r1, LSTEPS)
        b = lua_op({'op': 'ovlogins', 'conf': c2, 'ram': r2, 'steps': LSTEPS, 'primary': 'nordvpn'})
        self.assertEqual(H.norm(a), H.norm(b))
        a = logins_py(c1, r1, [{'prov': 'proton', 'now': 2000, 'login': True}], primary=None)
        b = lua_op({'op': 'ovlogins', 'conf': c2, 'ram': r2, 'steps': [{'prov': 'proton', 'now': 2000, 'login': True}], 'primary': None})
        self.assertEqual(H.norm(a), H.norm(b))


if __name__ == '__main__':
    unittest.main()
