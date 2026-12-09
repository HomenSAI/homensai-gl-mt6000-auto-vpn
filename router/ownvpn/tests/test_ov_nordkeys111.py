# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 nordkeys (F3, MT6000 01.12.2026 16:53): the NordVPN WireGuard servers GL keeps WITHOUT a key (ov_nordkeys).
  NK-1  the unit rules: a NordVPN server name, no key / end_point of its own, the same GL group; the setting (default on) and the
        account (VPN-OWN-682 / 683); the city from GL 'location'; the keepalive; the proof items with the setting off
  NK-2  the hook body: the record or the refusal noted once (wireguard:peer_N), opts['nord_keys'] absent = on
  NK-3  the MT6000 fixtures: 17 peers of 16:53 -> 16 keyless records (peer_2017 ua65 is GL's own); the masked file -> 4 (de1273 has keys)
  NK-4  the twins answer alike (every case above through the Lua twin)
  NK-5  the wiring: the setting nord_keys (default 1, 0..1, saved by the page, re-read by the daemon, shown) and opts['nord_keys'] of the
        import and gl_sync in both twins; the settings row; the module is pure (no I/O, no GL write, no key field)
  NK-6  end to end with the recorded NordVPN answers (UA 225, Berlin): import -> wait.keyless -> ov_proof judge(pub=None) / apply_key /
        join -> all 17 WireGuard servers usable; the request argv bound to a VPN device (`if!<dev>`), never direct. Needs the proof
        pipeline of fix/a12-111-mt6000fit and its hook keyless() calling ov_nordkeys.hook - skipped until both are merged.
Python is the reference; the Lua twin must answer alike."""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = Path(os.environ.get('OV_PKG') or (HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov')).resolve()
LIBLUA = (PKG / 'lua').resolve()
LIBPY = (PKG / 'py').resolve()
FIX = HERE / 'fixtures' / 'nordkeys'
sys.path.insert(0, str(LIBPY))
import ov_nordkeys as NK  # noqa: E402
import ov_uci  # noqa: E402
import ov_codes  # noqa: E402

LUA = shutil.which('lua5.1')
TEST_PRIV = 'VEVTVC1PTkxZIG5vcmRrZXlzIGFjY291bnQga2V5ISE='  # the TEST-ONLY account key of the fixtures


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_nordkeys111.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', timeout=300)
    if r.returncode != 0:
        raise AssertionError('lua failed: %s %s' % (r.stdout[-2000:], r.stderr[-3000:]))
    return json.loads(r.stdout)


def norm(x):
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, (list, tuple)):
        return [norm(v) for v in x] if x else {}
    if isinstance(x, float) and x == int(x):
        return int(x)
    return x


def unit_py(steps):
    out = []
    for s in steps:
        op = s['op']
        if op == 'on':
            r = NK.on(s.get('v'))
        elif op == 'name':
            r = NK.name_of(s.get('sec'))
        elif op == 'city':
            r = NK.city_of(s.get('sec'))
        elif op == 'keepalive':
            r = NK.keepalive_of(s.get('sec'))
        elif op == 'record':
            r = list(NK.record(s['sec'], s.get('group'), s.get('iid'), s['en'] if 'en' in s else NK.DEFAULT))
        elif op == 'wanted':
            r = NK.wanted(s['items'], s['en'] if 'en' in s else NK.DEFAULT)
        elif op == 'hook':
            notes = []
            r = [NK.hook(s['sec'], s.get('group'), s.get('iid'), s.get('opts'), lambda k, src: notes.append([k, src])), notes]
        out.append(r)
    return out


def peer(name='ua66.nordvpn.com', sid='peer_2018', group='5696', **kw):
    sec = {'.name': sid, '.type': 'peers', 'mtu': '1350', 'masq': '1', 'local_access': '0', 'name': name, 'group_id': group,
           'location': 'Ukraine,Kyiv'}
    sec.update(kw)
    return {k: v for k, v in sec.items() if v is not None}


def nopkg(text):
    """The fixture files keep uci's `package` line; ov_uci.parse_file reads the sections only."""
    return '\n'.join(x for x in text.split('\n') if not x.startswith('package '))


def show(cfg, text):
    """A uci file -> the `uci show` text import_gl reads."""
    secs, bad = ov_uci.parse_file(nopkg(text))
    assert bad == 0, (cfg, bad)
    lines = []
    for s in secs:
        lines.append('%s.%s=%s' % (cfg, s['.name'], s['.type']))
        for k, v in s.items():
            if k.startswith('.'):
                continue
            vals = v if isinstance(v, list) else [v]
            lines.append("%s.%s.%s=%s" % (cfg, s['.name'], k, ' '.join("'%s'" % x for x in vals)))
    return '\n'.join(lines) + '\n'


def fixture_peers(name):
    secs, bad = ov_uci.parse_file(nopkg((FIX / name).read_text(encoding='utf-8')))
    assert bad == 0
    return [s for s in secs if s['.type'] == 'peers']


class NordkeysUnit(unittest.TestCase):
    def twin(self, steps):
        py = norm(json.loads(json.dumps(unit_py(steps))))
        if LUA is None:
            self.skipTest('lua5.1 not installed')
        lu = norm(lua({'op': 'unit', 'steps': steps}))
        self.assertEqual(py, lu, 'NK-4: the twins answer alike')
        return py

    def test_nk1_rules(self):
        steps = [{'op': 'on', 'v': v} for v in (1, 0, '0', '1', None, False, True, 2, 'x')]
        steps += [{'op': 'name', 'sec': s} for s in (
            peer(), peer(name='UA66.NordVPN.com'), peer(name='ua66.nordvpn.com.evil.net'), peer(name='ua.nordvpn.com'),
            peer(name='ua123456.nordvpn.com'), peer(name='berlin.de.wg.nordhold.net'), peer(name=['ua66.nordvpn.com', 'x']),
            peer(public_key='AAAA'), peer(end_point='ua66.nordvpn.com:51820'), peer(private_key='AAAA'), peer(presharedkey='A'),
            peer(endpoint='1.2.3.4:51820'), peer(public_key=''), None, 'peer_2018')]
        steps += [{'op': 'city', 'sec': s} for s in (
            peer(), peer(location='Germany,Berlin'), peer(location='United States,New York'), peer(location='Ukraine'),
            peer(location='Ukraine,Kyiv,x'), peer(location='Ukraine,Ky1v'), peer(location=None), peer(location='Ukraine, Kyiv '))]
        steps += [{'op': 'keepalive', 'sec': s} for s in (peer(), peer(persistent_keepalive='15'), peer(persistent_keepalive='70000'),
                                                          peer(persistent_keepalive='-1'), peer(persistent_keepalive='0'))]
        steps += [{'op': 'record', 'sec': peer(), 'group': '5696', 'iid': 'i1'},
                  {'op': 'record', 'sec': peer(), 'group': '5696', 'iid': 'i1', 'en': 0},
                  {'op': 'record', 'sec': peer(), 'group': '5696', 'iid': None},
                  {'op': 'record', 'sec': peer(), 'group': '7477', 'iid': 'i1'},
                  {'op': 'record', 'sec': peer(group=None), 'group': '5696', 'iid': 'i1'},
                  {'op': 'record', 'sec': peer(name='mullvad-se1', group='5696'), 'group': '5696', 'iid': 'i1'},
                  {'op': 'record', 'sec': peer(public_key='AAAA'), 'group': '5696', 'iid': 'i1', 'en': 0},
                  {'op': 'record', 'sec': peer(name='de1550.nordvpn.com', sid='peer_2029', location='Germany,Berlin',
                                              persistent_keepalive='21'), 'group': '5696', 'iid': 'i2'},
                  {'op': 'wanted', 'items': [{'k': 'pool', 'name': 'a'}, {'k': 'key', 'name': 'b'}], 'en': 1},
                  {'op': 'wanted', 'items': [{'k': 'pool', 'name': 'a'}, {'k': 'key', 'name': 'b'}], 'en': 0},
                  {'op': 'wanted', 'items': [], 'en': 0}]
        out = self.twin(steps)
        self.assertEqual(out[:9], [True, False, False, True, True, False, True, True, True], 'NK-1: off only for 0 / "0" / false')
        names = out[9:24]
        self.assertEqual(names[:2], ['ua66.nordvpn.com', 'ua66.nordvpn.com'], 'NK-1: the NordVPN name, lower case')
        self.assertEqual(names[2:12], [None] * 10, 'NK-1: never another name, a pool, a list; never a peer with any key / end_point')
        self.assertEqual(names[12:], ['ua66.nordvpn.com', None, None], 'NK-1: an empty key = no key (like read_peer); no section = None')
        self.assertEqual(out[24:32], ['kyiv', 'berlin', 'new-york', None, None, None, None, 'kyiv'], 'NK-1: the city of GL location')
        self.assertEqual(out[32:37], [25, 15, 25, 25, 0], 'NK-1: the keepalive of the peer, else 25')
        rec, why = out[37]
        self.assertEqual(rec, {'name': 'ua66.nordvpn.com', 'source': 'wireguard:peer_2018', 'identity': 'i1', 'port': 51820,
                               'keepalive': 25, 'country': 'ua', 'city': 'kyiv', 'group': '5696', 'provider': 'nordvpn'})
        self.assertNotIn('private_key', json.dumps(rec), 'NK-1: never a key in the record')
        self.assertEqual(out[38], [None, 'OWN-NORDKEY-OFF'], 'NK-1: the setting off = VPN-OWN-682')
        self.assertEqual(out[39], [None, 'OWN-NORDKEY-NO-ACCOUNT'], 'NK-1: no account identity = VPN-OWN-683')
        self.assertEqual(out[40:43], [[None, None]] * 3, 'NK-1: another GL group / no group / not a NordVPN name = not ours (VPN-OWN-003 only)')
        self.assertEqual(out[43], [None, None], 'NK-1: a peer with a key is never ours, even with the setting off (no 682)')
        self.assertEqual((out[44][0]['country'], out[44][0]['city'], out[44][0]['keepalive'], out[44][0]['identity']),
                         ('de', 'berlin', 21, 'i2'))
        self.assertEqual(out[45], [{'k': 'pool', 'name': 'a'}, {'k': 'key', 'name': 'b'}])
        self.assertEqual(out[46], [{'k': 'pool', 'name': 'a'}], 'NK-1: off = the keyless servers are not asked, the pool ones are')
        self.assertEqual(out[47], {})
        for k in ('OWN-NORDKEY-OFF', 'OWN-NORDKEY-NO-ACCOUNT'):
            self.assertRegex(ov_codes.code(k), r'VPN-OWN-68[23]\Z')

    def test_nk2_hook(self):
        steps = [{'op': 'hook', 'sec': peer(), 'group': '5696', 'iid': 'i1', 'opts': {}},
                 {'op': 'hook', 'sec': peer(), 'group': '5696', 'iid': 'i1', 'opts': None},
                 {'op': 'hook', 'sec': peer(), 'group': '5696', 'iid': 'i1', 'opts': {'nord_keys': 0}},
                 {'op': 'hook', 'sec': peer(), 'group': '5696', 'iid': None, 'opts': {'nord_keys': 1}},
                 {'op': 'hook', 'sec': peer(public_key='AAAA'), 'group': '5696', 'iid': None, 'opts': {'nord_keys': 0}}]
        out = self.twin(steps)
        self.assertEqual(out[0][0]['name'], 'ua66.nordvpn.com')
        self.assertEqual(out[0][1], {}, 'NK-2: a record = no note')
        self.assertEqual(out[1][0]['name'], 'ua66.nordvpn.com', 'NK-2: no opts = the default on')
        self.assertEqual(out[2], [None, [['OWN-NORDKEY-OFF', 'wireguard:peer_2018']]])
        self.assertEqual(out[3], [None, [['OWN-NORDKEY-NO-ACCOUNT', 'wireguard:peer_2018']]])
        self.assertEqual(out[4], [None, {}], 'NK-2: not ours = no note of this module')

    def test_nk3_mt6000_fixtures(self):
        p17 = fixture_peers('mt6000_1653_wireguard.uci')
        self.assertEqual(len(p17), 17)
        steps = [{'op': 'record', 'sec': s, 'group': '5696', 'iid': 'i1'} for s in p17]
        steps += [{'op': 'record', 'sec': s, 'group': '5696', 'iid': 'i1', 'en': 0} for s in p17]
        pm = fixture_peers('mt6000_masked_wireguard.uci')
        steps += [{'op': 'record', 'sec': s, 'group': '5696', 'iid': 'i1'} for s in pm]
        out = self.twin(steps)
        recs = [r[0] for r in out[:17] if r[0] is not None]
        self.assertEqual(len(recs), 16, 'NK-3: 16 of 17 peers are keyless (ua65 = GL\'s chosen peer, its own data)')
        self.assertEqual(sorted(r['name'] for r in recs), sorted(['ua%d.nordvpn.com' % n for n in (66, 67, 68, 69, 70, 71, 72, 73, 74, 77, 78)]
                                                               + ['de%d.nordvpn.com' % n for n in (1550, 1554, 1558, 1562, 1666)]))
        self.assertEqual({(r['country'], r['city']) for r in recs}, {('ua', 'kyiv'), ('de', 'berlin')})
        self.assertEqual(out[0], [None, None], 'NK-3: ua65 with its keys is never completed here')
        self.assertEqual([r[1] for r in out[17:34] if r[1] is not None], ['OWN-NORDKEY-OFF'] * 16, 'NK-3: off = 16 x VPN-OWN-682')
        self.assertEqual(sorted(r[0]['name'] for r in out[34:] if r[0] is not None),
                         ['ua59.nordvpn.com', 'ua60.nordvpn.com', 'ua62.nordvpn.com', 'ua63.nordvpn.com'], 'NK-3: the masked file: 4 keyless')


class NordkeysWiring(unittest.TestCase):
    def test_nk5_wiring(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lu = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        sys.path.insert(0, str(LIBPY))
        import ov_main  # noqa: E402
        self.assertEqual(ov_main.SETTINGS['nord_keys'], 1, 'NK-5: on by default')
        self.assertEqual(ov_main.MAX_SETTING['nord_keys'], 1)
        self.assertIn('nord_keys', ov_main.App.PAGE_SAVE)
        self.assertIn('nord_keys', ov_main.App.RELOAD_KEYS)
        self.assertIn("opts['nord_keys'] = self.settings.get('nord_keys', ov_nordkeys.DEFAULT)", py, 'NK-5: cmd_import passes the setting')
        self.assertIn("'nord_keys': self.settings.get('nord_keys', ov_nordkeys.DEFAULT)})", py, 'NK-5: gl_sync passes the setting')
        self.assertIn("nord_keys=1 if ov_nordkeys.on(self.settings.get('nord_keys')) else 0", py, 'NK-5: the page shows it')
        self.assertIn("local NK=require('ov_nordkeys')", lu)
        self.assertIn("  nord_keys=1,  -- a12-111 nordkeys", lu)
        self.assertIn("gl_ui=1,nord_keys=1,", lu, 'NK-5: Lua MAX_SETTING')
        self.assertIn("App.PAGE_SAVE[#App.PAGE_SAVE+1]='nord_keys'", lu)
        self.assertIn("'gl_ui','nord_keys',", lu, 'NK-5: Lua RELOAD_KEYS')
        self.assertIn("opts.nord_keys=self.settings.nord_keys", lu)
        self.assertIn("nord_keys=self.settings.nord_keys})", lu)
        self.assertIn("nord_keys=NK.on(self.settings.nord_keys) and 1 or 0", lu)
        ui = (HERE.parent.parent / 'ui' / 'settings_table.js')
        if ui.is_file():
            self.assertIn("{id:'nord_keys',sec:7,", ui.read_text(encoding='utf-8'), 'NK-5: the settings row')
        for f in (PKG / 'py' / 'ov_nordkeys.py', PKG / 'lua' / 'ov_nordkeys.lua'):
            src = f.read_text(encoding='utf-8')
            if f.suffix == '.py':
                tree = ast.parse(src)
                self.assertEqual([a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names], ['re'], 'NK-5: pure (re only)')
                self.assertFalse([n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)])
                used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
                self.assertFalse(used & {'open', 'print', 'exec', 'eval', '__import__'}, 'NK-5: no I/O')
            else:
                code = '\n'.join(x.split('--')[0] for x in src.split('\n'))
                for bad in ('io.', 'os.', 'print', 'require', 'loadstring', 'dofile'):
                    self.assertNotIn(bad, code, 'NK-5: pure, no I/O: %s' % bad)
            self.assertNotRegex(src, r"(\.|\[')private_key|get\('private_key", 'NK-5: a key value is never read (only its presence)')


def e2e_py(case):
    import ov_import
    import ov_proof
    model, _ = ov_import.import_gl(case['texts'], case['opts'])
    out = {'wait0': [k['name'] for w in model.get('wait') or [] for k in w.get('keyless') or []]}
    items = NK.wanted(ov_proof.wanted(model), case['opts'].get('nord_keys', NK.DEFAULT))
    lst = {}
    for txt in case['api']:
        l, _ = ov_proof.parse_list(txt)
        lst.update(l or {})
    asked, refused = [], []
    for it in items:
        if it['k'] != 'key':
            continue
        asked.append(it['name'])
        r = ov_proof.judge(lst.get(it['name']), it['name'], None)
        if r['ok']:
            model, _ = ov_proof.apply_key(model, it['iface'], it['name'], r['station'], r['pub'])
        else:
            model = ov_proof.refuse_key(model, it['iface'], it['name'], r['reason'])
            refused.append([it['name'], r['reason']])
    model, _ = ov_proof.join(model)
    out.update({'asked': asked, 'refused': refused, 'wait': len(model.get('wait') or [])})
    out['servers'] = [{k: s.get(k) for k in ('name', 'host', 'port', 'usable', 'identity', 'pub', 'country', 'city', 'keepalive',
                                             'provider', 'source')} for s in model['servers']]
    out['tunnels'] = [{'id': t['id'], 'servers': t['servers'], 'other': t.get('other') or []} for t in model['tunnels']]
    out['codes'] = ['%s %s' % (n['code'], n['source']) for n in model.get('notes') or []]
    b = ov_proof.api_base('https://api.nordvpn.com/v1/servers')
    out['argv'] = ov_proof.fetch_argv('ovw1', ov_proof.servers_url(b, 225), b, '104.16.0.1')
    return out


def pipeline_ready():
    imp = (LIBPY / 'ov_import.py').read_text(encoding='utf-8')
    prf = (LIBPY / 'ov_proof.py').read_text(encoding='utf-8')
    return 'ov_nordkeys.hook(' in imp and 'def apply_key(' in prf


class NordkeysEndToEnd(unittest.TestCase):
    def case(self, wg='mt6000_1653_wireguard.uci', cfg='peer_2017', **opts):
        net = (FIX / 'mt6000_network.uci').read_text(encoding='utf-8').replace("'peer_2017'", "'%s'" % cfg)
        texts = {'network': show('network', net), 'route_policy': show('route_policy', (FIX / 'mt6000_route_policy.uci').read_text(encoding='utf-8')),
                 'wireguard': show('wireguard', (FIX / wg).read_text(encoding='utf-8')), 'ovpnclient': ''}
        o = {'resolved': {'ua65.nordvpn.com': '187.40.16.1'}}
        o.update(opts)
        return {'op': 'e2e', 'texts': texts, 'opts': o,
                'api': [(FIX / 'nord_ua_225.json').read_text(encoding='utf-8'), (FIX / 'nord_de_berlin.json').read_text(encoding='utf-8')]}

    def twin(self, case):
        py = norm(json.loads(json.dumps(e2e_py(case))))
        if LUA is not None:
            self.assertEqual(py, norm(lua(case)), 'NK-4: the twins answer alike (end to end)')
        return py

    @unittest.skipUnless(pipeline_ready(), 'NK-6 needs fix/a12-111-mt6000fit (ov_proof.apply_key, the hook keyless() calling ov_nordkeys.hook)')
    def test_nk6_all_17_usable(self):
        out = self.twin(self.case())
        api = {}
        for f in ('nord_ua_225.json', 'nord_de_berlin.json'):
            for r in json.loads((FIX / f).read_text(encoding='utf-8')):
                api[r['hostname']] = r
        self.assertEqual(len(out['wait0']), 16, 'NK-6: the import makes 16 keyless records')
        self.assertEqual(sorted(out['asked']), sorted(out['wait0']), 'NK-6: every keyless one asked')
        self.assertEqual(out['refused'], {})
        wg = [s for s in out['servers'] if s['name'] and s['name'].endswith('.nordvpn.com')]
        self.assertEqual(len(wg), 17, 'NK-6: 17 NordVPN WireGuard servers in the copy')
        self.assertTrue(all(s['usable'] for s in wg), 'NK-6: all usable')
        self.assertEqual({s['identity'] for s in wg}, {'i1'}, 'NK-6: one account (the chosen peer\'s identity)')
        for s in wg:
            rec = api[s['name']]
            key = [m['value'] for t in rec['technologies'] if t['identifier'] == 'wireguard_udp' for m in t['metadata'] if m['name'] == 'public_key']
            self.assertEqual((s['host'], s['pub'], s['port']), (rec['station'], key[0], 51820), 'NK-6: station + key of the record: ' + s['name'])
        t = out['tunnels'][0]
        self.assertEqual(len(t['servers']), 12, 'NK-6: strict country UA: 12 Kyiv servers in the line')
        self.assertEqual(len(t['other']), 5, 'NK-6: the 5 Berlin servers as the other country (lanes)')
        self.assertEqual(out['wait'], 0, 'NK-6: nothing waits any more')
        self.assertNotIn(TEST_PRIV, json.dumps(out), 'NK-6: the account key never in the model')
        a = out['argv']
        self.assertEqual(a[a.index('--interface') + 1], 'if!ovw1', 'NK-6: the request bound to the VPN device only, never direct')
        self.assertIn('filters[country_id]=225', a[-1])

    @unittest.skipUnless(pipeline_ready(), 'NK-6 needs fix/a12-111-mt6000fit')
    def test_nk6_off_and_missing(self):
        off = self.twin(self.case(nord_keys=0))
        self.assertEqual((off['wait0'], off['asked']), ({}, {}), 'NK-6: the setting off: nothing waits, nothing asked')
        self.assertEqual(len([c for c in off['codes'] if c.startswith(ov_codes.code('OWN-NORDKEY-OFF'))]), 16)
        self.assertEqual(len([s for s in off['servers'] if s['name']]), 1, 'NK-6: off = 1 server as before')
        # a server the list does not carry (offline / retired): stays waiting with its code, never invented
        case = self.case()
        case['api'] = [json.dumps([r for r in json.loads(case['api'][0]) if r['hostname'] != 'ua70.nordvpn.com']), case['api'][1]]
        miss = self.twin(case)
        self.assertEqual(miss['refused'], [['ua70.nordvpn.com', 'no-name']])
        self.assertNotIn('ua70.nordvpn.com', [s['name'] for s in miss['servers']])
        self.assertEqual(len([s for s in miss['servers'] if s['name']]), 16)

    @unittest.skipUnless(pipeline_ready(), 'NK-6 needs fix/a12-111-mt6000fit')
    def test_nk6_masked_mt6000(self):
        out = self.twin(self.case(wg='mt6000_masked_wireguard.uci', cfg='peer_2008'))
        self.assertEqual(sorted(out['wait0']), ['ua59.nordvpn.com', 'ua60.nordvpn.com', 'ua62.nordvpn.com', 'ua63.nordvpn.com'])
        # 01.12 the Kyiv list has ua65..ua78 only: ua59/60/62/63 are not in it (retired / renamed) - they stay out, nothing invented
        self.assertEqual(sorted(x[0] for x in out['refused']), sorted(out['wait0']))
        self.assertFalse(any(re.match(r'ua(59|60|62|63)\.', s['name'] or '') for s in out['servers']))


if __name__ == '__main__':
    unittest.main()
