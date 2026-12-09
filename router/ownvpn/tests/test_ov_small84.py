# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-84: three product findings of the stand campaign -83 (private/ownvpn/ovtest-83/BATCH1-ANALYSIS.ru.md §4, 2-5).
  2. a server id was given again: «remove s10» then «add» returned s10 (the copy had no own.next 's')  -> IdsNeverReissued
  3. no journal line per OpenVPN host attempt (only VPN-OWN-203 tried=N)                          -> OvpnAttempts (VPN-OWN-290)
  4/5. the old page: warm_best without max=2; fails_needed page 2..10, router 1..10                 -> SettingBounds (+ JS test_a1284_small_ui.js)
Every pure call is replayed on the Lua twin (Twin of test_ov_srv); the executor walk and the store run on both twins (ov_driver_small84.lua)."""
import copy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
UI = HERE.parent.parent / 'ui'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_g3 as G3  # noqa: E402
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_import  # noqa: E402
import ov_main  # noqa: E402
import ov_ovrun  # noqa: E402
from test_ov_srv import Twin, base, wg, SEC, CTX_ON, CTX_OFF, PUB2, PSK2  # noqa: E402
from test_ov_a82m import Twins  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')


def lua_case(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_small84.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1200:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


class Codes(unittest.TestCase):
    def test_new_code(self):
        c = C('OWN-OVPN-HOST-TRY')
        self.assertEqual((c, ov_codes.CODES[c]['number'], ov_codes.CODES[c]['class']), ('VPN-OWN-290', '005-015-290', 'info'))
        self.assertTrue(ov_codes.CODES[c]['ru'] and ov_codes.CODES[c]['en'])


# ---------------------------------------------------------------------------------------------------------------------- finding 2
ADD_WG = {'op': 'add', 'proto': 'wg', 'name': 'Мой', 'host': '203.0.113.90', 'port': 51820, 'pub': PUB2, 'psk': PSK2, 'country': 'de',
          'account': 'i1', 'lines': ['t1'], 'place': 'last', 'ref': 'n1'}
ADD_OV = {'op': 'add', 'proto': 'ovpn', 'host': '198.51.100.78', 'x509': 'CN=de78.nordvpn.com', 'port': 1194, 'transport': 'udp',
          'profile': 'v1', 'lines': ['v1']}


class IdsNeverReissued(Twin):
    """API-CONTRACT §1 «an id is never given again»: the controller's memory (failed_at, rank) is keyed by the id. On the stand (-83,
    chan83 b6) the imported copy had no own.next 's': «remove s10» purged s10 and the next «add» gave s10 again (events 42520-42522)."""

    def ed(self, m, ops, ctx=CTX_ON):
        r = self.call('ov_servers.edit', m, dict(SEC), ops, ctx, raw=True)
        self.assertTrue(r['ok'], r)
        return r

    def test_remove_then_add_never_gives_the_removed_id(self):
        """The stand: the mode on - the edit marks s6 removed, the daemon purges it (own_purge), the next «add»."""
        m0 = base()  # a copy as imported: no own block at all (the stand's copy had only own.next 'h' from the host ids)
        self.assertNotIn('own', m0)
        r = self.ed(m0, [{'op': 'remove', 'server': 's6'}, {'op': 'remove', 'server': 'h4'}])
        self.assertEqual(r['model']['own']['next'], {'s': 7, 'i': 2, 'h': 5})  # every id the copy held is known before the purge
        m, _sec, gone, _ch = self.call('ov_servers.purge', r['model'], dict(SEC), [])
        self.assertEqual(gone, ['s6', 'h4'])
        r = self.ed(m, [ADD_WG, ADD_OV])
        self.assertEqual([x.get('id') for x in r['results']], ['s7', 'h5'])  # 22335d50: s6 (the removed one) again
        self.assertEqual(r['model']['own']['next'], {'s': 8, 'i': 2, 'h': 6})

    def test_mode_off_the_edit_purges_at_once(self):
        r = self.ed(base(), [{'op': 'remove', 'server': 's6'}], CTX_OFF)
        self.assertNotIn('s6', [s['id'] for s in r['model']['servers']])
        self.assertEqual(self.ed(r['model'], [ADD_WG], CTX_OFF)['results'][0]['id'], 's7')

    def test_an_old_copy_purged_by_the_daemon(self):
        """A copy of an older build: s6 already removed ('del'), own.next without 's' - the daemon's purge never frees its id."""
        m0 = base()
        m0['own'] = {'v': 1, 'rev': 4, 'next': {'h': 5}}
        m0['servers'][-1].update({'del': True, 'usable': False})
        m, _sec, gone, _ch = self.call('ov_servers.purge', m0, dict(SEC), [])
        self.assertEqual((gone, m['own']['next']), (['s6'], {'s': 7, 'i': 2, 'h': 5}))
        self.assertEqual(self.ed(m, [ADD_WG])['results'][0]['id'], 's7')
        self.assertEqual(self.call('ov_servers.purge', base(), dict(SEC), [])[0], base())  # nothing purged: the copy is untouched

    def test_seal_ids(self):
        m = self.call('ov_import.upgrade', base())
        self.assertEqual(m['own']['next'], {'s': 7, 'i': 2, 'h': 5})
        self.assertEqual(self.call('ov_import.upgrade', m), m)                # idempotent
        # a full GL refresh replaces the copy: the new one never gives an id the replaced copy gave (its own.next and its records)
        prev = copy.deepcopy(m)
        prev['own']['next']['s'] = 12
        fresh = {'servers': [wg('s1', '203.0.113.1')], 'identities': [], 'tunnels': [], 'openvpn': [], 'channels': []}
        self.assertEqual(self.call('ov_import.seal_ids', copy.deepcopy(fresh), prev)['own']['next'], {'s': 12, 'i': 2, 'h': 5})
        old = base()                                                       # an older copy: records only, no own.next
        old['servers'].append(wg('s14', '203.0.113.14'))
        self.assertEqual(self.call('ov_import.seal_ids', copy.deepcopy(fresh), old)['own']['next'], {'s': 15, 'i': 2, 'h': 1})
        self.assertEqual(self.call('ov_import.seal_ids', copy.deepcopy(fresh), None)['own']['next'], {'s': 2, 'i': 1, 'h': 1})
        bad = dict(copy.deepcopy(fresh), own={'v': 1, 'rev': 3, 'next': {'s': 'x', 'i': -4, 'h': True}})
        self.assertEqual(self.call('ov_import.seal_ids', bad, None)['own'], {'v': 1, 'rev': 3, 'next': {'s': 2, 'i': 1, 'h': 1}})


class StoreKeepsNext(unittest.TestCase):
    """store_write (an import, «Обновить из GL»): the copy it writes keeps own.next of the copy it replaces - both twins."""

    def test_store_write(self):
        m1 = ov_import.upgrade(base())
        m1['servers'].append(wg('s10', '203.0.113.10'))
        fresh = {'schema': 1, 'servers': [wg('s1', '203.0.113.1')], 'identities': [{'id': 'i1', 'address': ['10.5.0.2/32'], 'mtu': 1420}],
                 'tunnels': [], 'openvpn': [], 'channels': [], 'notes': []}
        writes = [[m1, 'import'], [fresh, 'refresh']]
        want = [{'s': 11, 'i': 2, 'h': 5}, {'s': 11, 'i': 2, 'h': 5}]
        for twin in ('py',) + (('lua',) if LUA else ()):
            d = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, d, True)
            conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
            os.makedirs(conf)
            os.makedirs(ram)
            if twin == 'py':
                app = ov_main.App(conf, ram, out=lambda _l: None)
                got = []
                for m, how in copy.deepcopy(writes):
                    app.store_write(m, {}, {}, how)
                    got.append(ov_exec.read_json(os.path.join(conf, 'model.json'))['own']['next'])
            else:
                got = lua_case({'op': 'store', 'conf': conf, 'ram': ram, 'writes': writes})['next']
            self.assertEqual(got, want, twin)


# ---------------------------------------------------------------------------------------------------------------------- finding 3
def walk_entry(n):
    e = copy.deepcopy(G3.ENTRY)
    one = e['servers'][0]
    e['servers'] = [dict(one, host='203.0.113.%d' % (20 + i), id='h%d' % (i + 1)) for i in range(n)]
    if n > 1:
        e['servers'][1].update(proto='tcp', port=443)
    return e


TLS, SILENT, UP, AUTH = G3.TLS, G3.SILENT, G3.UP, G3.AUTH


def walk_py(case):
    logs = []
    io = ov_ovrun.FakeIO(copy.deepcopy(case['script']))
    t = ov_ovrun.Tunnel(copy.deepcopy(case['entry']), case['table'], None, case['run'], case['target'], io=io, cfg=copy.deepcopy(case['cfg']),
                        log=lambda code, fields: logs.append([code, dict(fields)]))
    for now, ep in case['steps']:
        t.ep = ep
        t.switch(now)
    return {'logs': json.loads(json.dumps(logs))}


def walk(case):
    """-> the attempt lines (VPN-OWN-290) of the Python twin, after checking that the Lua twin logged exactly the same lines."""
    py = walk_py(case)
    if LUA:
        lua = lua_case(dict(case, op='walk'))
        a = [x for x in py['logs'] if x[0] == C('OWN-OVPN-HOST-TRY')]
        b = [x for x in lua['logs'] if x[0] == C('OWN-OVPN-HOST-TRY')]
        assert a == b, 'Lua twin differs:\n%s\n%s' % (json.dumps(a), json.dumps(b))
    return [x[1] for x in py['logs'] if x[0] == C('OWN-OVPN-HOST-TRY')]


def case(n, script, steps):
    return {'entry': walk_entry(n), 'table': G3.TABLE, 'run': G3.RUN, 'target': G3.TARGET, 'cfg': G3.eff_cfg({}), 'script': script,
            'steps': steps}


class OvpnAttempts(unittest.TestCase):
    """The owner's golden rule «every host once per failure episode» (R82-06) is provable from the journal: one VPN-OWN-290 line per
    host attempt - tunnel, host id, ip:port/proto, the attempt number in the episode, the result and why it failed."""

    def test_a_walk_over_n_hosts_logs_n_attempts_each_host_once_in_order(self):
        n = 5
        lines = walk(case(n, {'wait': [TLS, SILENT, TLS, TLS, AUTH], 'probe': []}, [[1000 + 10 * i, 1000] for i in range(n)]))
        self.assertEqual(len(lines), n)
        self.assertEqual([x['server'] for x in lines], ['h%d' % (i + 1) for i in range(n)])          # each host once, in the walk order
        self.assertEqual([x['n'] for x in lines], list(range(1, n + 1)))
        self.assertEqual({x['tunnel'] for x in lines}, {'v1'})
        self.assertEqual([x['addr'] for x in lines][:2], ['203.0.113.20:1194/udp', '203.0.113.21:443/tcp'])
        self.assertEqual([x['ok'] for x in lines], [False] * n)
        self.assertEqual([x['why'] for x in lines], ['down'] * 4 + ['auth'])
        self.assertEqual([x['code'] for x in lines][-1], C('OWN-OVPN-AUTH-PAUSE'))  # the policy's code: the account pauses

    def test_success_and_a_new_episode(self):
        lines = walk(case(3, {'wait': [TLS, UP, TLS], 'probe': [True, False], 'stop': [[True, 1.0]]},
                          [[1000, 1000], [1010, 1000], [2000, 2000]]))
        self.assertEqual([(x['server'], x['n'], x['ok'], x.get('why')) for x in lines],
                         [('h1', 1, False, 'down'), ('h2', 2, True, None), ('h3', 1, False, 'down')])  # a new episode counts from 1

    def test_no_attempt_no_line(self):
        """A held host / a login wait is no attempt: only the plans that started a process are counted."""
        c = case(1, {'wait': [TLS], 'probe': []}, [[1000, 1000], [1001, 1000]])
        lines = walk(c)
        self.assertEqual([(x['server'], x['n']) for x in lines], [('h1', 1)])  # the second ask: the only host is held - no attempt
        c = case(2, {'start': {'ovo1': C('OWN-OVPN-RUN-NO-SOCKET')}}, [[1000, 1000]])
        self.assertEqual([(x['server'], x['ok'], x['why']) for x in walk(c)], [('h1', False, 'start')])
        c = case(2, {'wait': [SILENT], 'unreached': {'ovo1': True}}, [[1000, 1000]])  # the host never answered at all
        self.assertEqual([(x['server'], x['ok'], x['why']) for x in walk(c)], [('h1', False, 'silent')])
        c = case(2, {'wait': [UP], 'probe': [False]}, [[1000, 1000]])                # up, but nothing goes through it
        self.assertEqual([(x['server'], x['ok'], x['why'], x['code']) for x in walk(c)], [('h1', False, 'probe', C('OWN-OVPN-PROBE-FAIL'))])

    def test_one_line_per_attempt(self):
        """The journal volume: one attempt = its result line (as before) + ONE VPN-OWN-290 line, never more."""
        logs = walk_py(case(4, {'wait': [TLS] * 4}, [[1000 + i, 1000] for i in range(4)]))['logs']
        self.assertEqual(sum(1 for x in logs if x[0] == C('OWN-OVPN-HOST-TRY')), 4)


# ---------------------------------------------------------------------------------------------------------------------- findings 4/5
class SettingBounds(Twins):
    """The page and the router hold the same range: warm_best 1..2 (old page ui/ownvpn.js), fails_needed 2..10 (settings table, the
    owner's calm default 3 inside) - the router refuses the rest (VPN-OWN-151), both twins."""

    def test_page_and_router_bounds(self):
        # a12-94 (owner decision 5, review A-12 / B-04): the window only SHOWS warm_best; its one place of change is the settings table, with
        # the module's own bounds - every module number row of the table carries MIN_SETTING / MAX_SETTING
        js = (UI / 'ownvpn.js').read_text(encoding='utf-8')
        self.assertNotIn('data-ov-set="set:warm_best"', js)
        table = (UI / 'settings_table.js').read_text(encoding='utf-8')
        rows = re.findall(r"ctl:'number',min:(\d+),max:(\d+),step:\d+,(?:zero:true,)?def:\d+,unit:\[[^\]]*\],read:'own\.([a-z_]+)',save:\{kind:'ownvpn',action:'set:\3'\}", table)
        self.assertGreaterEqual(len(rows), 10)
        for lo, hi, key in rows:
            if key in ov_main.MIN_SETTING:
                self.assertEqual((int(lo), int(hi)), (ov_main.MIN_SETTING[key], ov_main.MAX_SETTING[key]), key)
        self.assertIn('warm_best', [r[2] for r in rows])
        row = re.search(r"\{id:'fails_needed',[^\n]*?min:(\d+),max:(\d+),step:1,def:(\d+)", (UI / 'settings_table.js').read_text(encoding='utf-8'))
        self.assertIsNotNone(row)
        self.assertEqual(tuple(int(x) for x in row.groups()),
                         (ov_main.MIN_SETTING['fails_needed'], ov_main.MAX_SETTING['fails_needed'], ov_main.SETTINGS['fails_needed']))
        self.assertEqual((ov_main.MIN_SETTING['fails_needed'], ov_main.MAX_SETTING['fails_needed'], ov_main.SETTINGS['fails_needed']), (2, 10, 2))  # a12-112 owner 02.12

    def test_router_refuses_outside_the_range(self):
        calls = [['setting', 'set:fails_needed', '1'], ['setting', 'set:fails_needed', '2'], ['setting', 'set:fails_needed', '10'],
                 ['setting', 'set:fails_needed', '11'], ['setting', 'set:warm_best', '3'], ['setting', 'set:warm_best', '2'],
                 ['setting', 'set:warm_best', '0']]
        saved, refused = C('OWN-SETTING-SAVED'), C('OWN-SETTING-REFUSED')
        for twin, a, conf, _, _ in self.both(lambda c, r, o: None, calls):
            self.assertEqual([x[0] for x in a['results']], [refused, saved, saved, refused, refused, saved, refused], twin)
            s = ov_exec.read_json(os.path.join(conf, 'settings.json'))
            self.assertEqual((s['fails_needed'], s['warm_best']), (10, 2), twin)


if __name__ == '__main__':
    unittest.main()
