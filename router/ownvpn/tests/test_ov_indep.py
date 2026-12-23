# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, -73 indep (owner 24.11 ~15:15: «если я в GL вообще выключу VPN, мы сможем полностью, чтобы наш VPN работал без GL?»;
private/ownvpn/INDEP-73.ru.md). The module runs from its OWN copy of the GL data:
  - «enabled» in GL never decides what the module may use (disabled rules are data, VPN-OWN-172);
  - the copy (model.json, secrets.json 0600, lists/<set>.list) is written once and survives GL's VPN switched off / deleted (VPN-OWN-171);
  - «Обновить из GL»: mode off = the copy replaced, mode on = additions only (VPN-OWN-170), the rest named (VPN-OWN-169);
  - the daemon's comparison (gl_sync) says a difference once;
  - the hand-off switches GL's VPN off entirely (the taken item «rules») and the return restores exactly those rules;
  - the return to the primary has its own budget (budget_return, STOPS-73 §6.3).
Python is the reference; the Lua twin replays the shared cases (ov_driver_indep.lua) and the App steps under strict_fmt (LUA_INIT)."""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_f6 as F  # noqa: E402
import gen_ov_cases_indep as G  # noqa: E402
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_import  # noqa: E402
import ov_main  # noqa: E402
import ov_plan  # noqa: E402
import ov_stops as S  # noqa: E402
import test_ov_core as core  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code
norm = core.norm
CASES = json.loads((HERE / 'ov_cases_indep.json').read_text(encoding='utf-8'))


def outs(name):
    return [c['out'] for c in CASES['fns'] if c['fn'] == name]


class SharedCases(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(json.loads(json.dumps(G.build()))), norm(CASES),
                         'ov_cases_indep.json is stale: run python router/ownvpn/tests/gen_ov_cases_indep.py and review the diff')

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_functions(self):
        r = subprocess.run([LUA, str(HERE / 'ov_driver_indep.lua'), str(ROOT), str(HERE / 'ov_cases_indep.json')], capture_output=True,
                           text=True, encoding='utf-8', timeout=120)
        if r.returncode != 0:
            raise AssertionError(r.stderr[-1500:])
        got = json.loads(r.stdout)
        self.assertEqual(len(got), len(CASES['fns']))
        for i, (g, c) in enumerate(zip(got, CASES['fns'])):
            with self.subTest('%d %s' % (i, c['fn'])):
                self.assertEqual(g['fn'], c['fn'])
                self.assertEqual(norm(g['out']), norm(c['out']))


def chans(model):
    return [(c['role'], c['members']) for c in model['channels']]


class EnabledNeverDecides(unittest.TestCase):
    def test_gl_vpn_off_entirely_gives_the_same_channels(self):
        on, off, wg_off, deleted, no_rules = [o[0] for o in outs('import.gl')]
        self.assertEqual(chans(off), chans(on))
        self.assertEqual(off['servers'], on['servers'])
        self.assertEqual([n['source'] for n in off['notes'] if n['code'] == C('OWN-GL-RULE-OFF')],
                         ['route_policy:anon_rule_%d' % i for i in range(5)])
        self.assertFalse([n for n in on['notes'] if n['code'] == C('OWN-GL-RULE-OFF')])
        # only the WireGuard pair rule off: the enabled OpenVPN pair rule is the primary now, WG the second member - nothing lost
        self.assertEqual(chans(wg_off)[0], ('pair', ['v3', 't2']))
        self.assertEqual(wg_off['channels'][0]['primary'], 'v3')
        self.assertEqual((deleted['channels'], no_rules['channels']), ([], []))

    def test_the_paths_of_disabled_rules_are_read(self):
        self.assertEqual(sorted(outs('import.list_paths')[0]), ['anon_rule_1', 'anon_rule_2', 'anon_rule_4'])
        self.assertEqual(len(outs('import.lane_paths')[0]), 3)
        self.assertEqual(outs('import.wg_list_paths')[0], {'anon_rule_0': '/etc/vpn_profiles.d/profile676',
                                                            'anon_rule_3': '/etc/vpn_profiles.d/profile5841'})


class TheCopy(unittest.TestCase):
    def test_own_lists(self):
        (m, lists), (m2, lists2), (_m3, lists3), (m4, lists4) = outs('import.own_lists')
        lane = [c for c in m['channels'] if c['role'] == 'lane']
        self.assertEqual(sorted(lists), ['/etc/homensai-ov/lists/dst_net676.list', '/etc/homensai-ov/lists/dst_net8065.list'])
        self.assertTrue(all(c['targets']['list'].startswith('/etc/homensai-ov/lists/') and
                            c['targets']['gl_list'].startswith('/etc/domain_mac_list/') for c in lane))
        self.assertEqual(lists2, {} if isinstance(lists2, dict) else [])
        self.assertTrue(all('gl_list' not in c['targets'] for c in m2['channels'] if c['role'] == 'lane'))
        self.assertTrue(all(p.startswith('/tmp/x/lists/') for p in lists3))
        self.assertEqual(lists4['/etc/homensai-ov/lists/dst_net8065.list'], 'caixabank.es\nsantander.es\n')

    def test_compare_and_merge(self):
        cmp, mrg = outs('import.compare'), outs('import.merge_new')
        names = sorted(G.VARIANTS)
        by = {n: (cmp[i], mrg[i]) for i, n in enumerate(names)}
        self.assertFalse(ov_import.diff_any(by['same'][0]))
        self.assertFalse(ov_import.diff_any(by['off'][0]))  # switched off in GL = the same data
        self.assertEqual(by['empty'][0]['tunnels_gone'], ['ovpnclient1', 'ovpnclient2', 'ovpnclient3', 'wgclient1', 'wgclient2'])
        self.assertEqual(by['empty'][1][2], [])                        # an empty GL never removes anything
        self.assertEqual((by['more'][0]['new'], by['more'][0]['usable']), (2, 2))  # the same group feeds two tunnels
        self.assertEqual(len(by['more'][1][2]), 2)
        self.assertEqual(by['less'][0]['gone'], 2)
        self.assertEqual(by['less'][1][2], [])                         # gone in GL: never removed from the copy
        self.assertEqual(by['list_new'][0]['lists'], ['dst_net8065'])
        self.assertEqual(by['new_client'][0]['tunnels_new'], ['wgclient3'])
        self.assertEqual(len(by['ov_more'][1][2]), 4)                  # 1 host x 4 ports
        # another key: a new identity of the copy (its private key only in the secrets, never in the model)
        m, sec, added = by['other_key'][1]
        self.assertEqual(len(added), 2)
        new_ids = {s['identity'] for s in m['servers'] if s['id'] in added}
        self.assertEqual(len(new_ids), 1)
        iid = new_ids.pop()
        self.assertIn('key:' + iid, sec)
        self.assertNotIn(sec['key:' + iid], json.dumps(m))
        # merge never changes the input copy, never renames an existing server
        m2, _s, _a = by['more'][1]
        self.assertEqual(m2['servers'][:len(G.STORED['servers'])], G.STORED['servers'])

    def test_known_names_and_keys(self):
        self.assertEqual(outs('import.known_names')[1], {'de1402.nordvpn.com': '198.51.100.12'})
        self.assertEqual(outs('import.diff_key')[0], '2|1|3|wgclient3||dst_net8065|')
        self.assertEqual(outs('import.diff_any'), [True, False])


class GlVpnOffEntirely(unittest.TestCase):
    def test_rules_item(self):
        # GL 4.11 prints anonymous rules (@rule[n]); ov_uci names them anon_rule_<n>; the batch needs the uci form back
        self.assertEqual(outs('plan.rules_on')[:2], [['@rule[%d]' % i for i in range(5)], ['@rule[0]']])
        self.assertEqual(outs('plan.rules_text')[0], "set route_policy.@rule[0].enabled='0'\nset route_policy.anon_rule_3.enabled='0'\n"
                                                     'commit route_policy\n')
        b, b0, bn, bv = outs('plan.gl_backup')[:4]
        self.assertEqual(bv['rules_via'], {'@rule[0]': 'wgclient1', '@rule[1]': 'ovpnclient2', '@rule[2]': 'ovpnclient1',
                                           '@rule[3]': 'wgclient2', '@rule[4]': 'ovpnclient3'})
        # Nano indep p3 X3: the return switches a rule on only when @rule[n] still goes through the same GL client
        rv = outs('plan.gl_restore_steps')[3]
        sc = [s['argv'][2] for s in rv['steps'] if (s.get('argv') or [])[:2] == ['sh', '-c'] and 'route_policy.@rule[0].via' in s['argv'][2]]
        self.assertEqual(len(sc), 1)
        self.assertIn('[ "$(uci -q get "route_policy.@rule[0].via")" = "wgclient1" ] && uci set "route_policy.@rule[0].enabled=1"; ', sc[0])
        self.assertNotIn("'", sc[0])
        self.assertEqual(outs('plan.rules_on_script')[1], 'uci commit route_policy')  # unsafe client / name: nothing switched on
        self.assertEqual(b['rules'], ['@rule[%d]' % i for i in range(5)])
        self.assertEqual((b0['rules'], 'rules' in bn), ([], False))
        off, off0, offn = outs('plan.gl_off_steps')[:3]
        argv = [s['argv'] for s in off['steps']]
        i_rules = argv.index(['uci', 'batch'], 2)  # the second uci batch: the rules, before GL's own switch (rtp2.sh)
        self.assertEqual(off['steps'][i_rules]['stdin'], 'uci:rules-off')
        self.assertEqual(off['steps'][i_rules]['undo'], {'argv': ['uci', 'batch'], 'stdin': 'uci:rules-on'})
        self.assertEqual(argv[i_rules + 1][:2], ['sh', '-c'])
        self.assertIn('route_policy.global.enabled=0', argv[i_rules + 1][2])
        self.assertNotIn('uci:rules-off', off0['texts'])
        self.assertEqual(len(off0['steps']), len(offn['steps']))
        rs = outs('plan.gl_restore_steps')[0]
        names = [s.get('stdin') for s in rs['steps']]
        self.assertLess(names.index('uci:rules-on'), [s.get('argv') for s in rs['steps']].index(['/etc/init.d/vpn-client', 'start']))
        self.assertEqual(outs('plan.gl_taken')[0], ['hotplug', 'auto', 'links', 'clients', 'rules', 'rtp', 'marker', 'netrules'])

    def test_drift_state_diff(self):
        d, st, df = outs('plan.gl_drift'), outs('plan.gl_take_state'), outs('plan.gl_diff')
        # backup with rules: facts [none on, one on, unread, all back]
        self.assertEqual([('rules' in x) for x in d[:4]], [False, True, False, True])
        self.assertEqual([x.get('rules') for x in st[:4]], ['off', 'gl', '?', 'gl'])
        self.assertNotIn('rules', df[3])                                   # exactly the rules that were on (any order)
        self.assertIn('rules', df[0])
        # GL's VPN back to life: a client's autostart back / a client up (owner 24.11 18:45: the subsystem stays off)
        self.assertEqual(d[3], ['hotplug', 'links', 'auto', 'rules', 'rtp'])
        self.assertEqual(d[4], ['auto', 'clients'])
        # an empty list is still watched: a rule switched on in GL later is a drift
        self.assertEqual([('rules' in x) for x in d[7:11]], [False, True, False, False])  # 7 facts per copy (a12-73: + 2 netrules)
        # no rules taken (older copy / setting off): never a drift, no state, no difference
        self.assertTrue(all('rules' not in x for x in d[14:] + df[14:]) and all('rules' not in x for x in st[14:]))
        # Nano a73-netrules X1: GL wrote its uci network VPN rules again = the drift 'netrules' (every copy that took GL's VPN), none = none
        self.assertEqual([('netrules' in d[i]) for i in (5, 6, 12, 13, 19, 20)], [True, False, True, False, True, False])
        hc = outs('plan.gl_heal_cmd')
        self.assertEqual(hc[0], [['uci', 'batch'], "set network.wgclient1.auto='0'" + chr(10) + "set network.wgclient2.auto='0'" + chr(10) +
                                 'commit network' + chr(10)])
        self.assertEqual(hc[1], [['sh', '-c', 'r=0; ubus call network.interface.wgclient1 down; d=/sys/class/net/wgclient1; if [ -e $d ]; then if grep -q '
                                 '-e DEVTYPE=wireguard -e DEVTYPE=amneziawg -e DEVTYPE=ovpn $d/uevent || [ -e $d/tun_flags ]; then '
                                 'ip link del dev wgclient1; fi; fi; [ ! -e $d ] || r=1; exit $r'], None])  # an unsafe name never reaches sh; F79-4 / F80-2: a leftover VPN link goes too
        self.assertEqual(hc[5], [['sh', '-s'], ov_plan.NETRULES_HEAL])
        self.assertEqual(hc[6], [['sh', '-c', 'true'], None])
        self.assertTrue(ov_plan.NETRULES_HEAL.endswith('ubus call network reload' + chr(10)))
        ns = outs('plan.netrule_sec')
        self.assertEqual(ns, [True, True, True, True, True, False, False, False])
        # a12-73 stand: our OpenVPN stops before the return only when GL starts an OpenVPN client (up at the copy / autostart)
        self.assertEqual(outs('plan.gl_ovpn_returns')[1:], [False, True])
        self.assertEqual(outs('plan.gl_heal_steps')[1], [['uci', 'batch']])


def write_root(root, texts):
    """GL's files under the test root (the server lists, profiles, auth file, lane lists of the stand fixture)."""
    files = {}
    for rule, path in ov_import.ovpn_list_paths(texts).items():
        files[path] = texts['ovpn_lists'][rule]
    for sec, host, _ip in F.ALL_OV:
        if sec in texts.get('ovpn_profiles', {}):
            files[F.PATH % host] = texts['ovpn_profiles'][sec]
    if '40354_2099' in texts.get('ovpn_profiles', {}):
        files[F.PATH % 'de1099.nordvpn.com'] = texts['ovpn_profiles']['40354_2099']
    files[F.AUTH] = F.AUTH_TEXT
    files.update(texts.get('lane_lists') or {})
    if os.path.isdir(root + '/etc'):
        shutil.rmtree(root + '/etc')
    for p, t in files.items():
        os.makedirs(os.path.dirname(root + p), exist_ok=True)
        with open(root + p, 'w', encoding='utf-8', newline='\n') as f:
            f.write(t)


def uci_of(texts):
    return {k: texts[k] for k in ('network', 'wireguard', 'ovpnclient', 'route_policy') if texts.get(k)}


class AppSteps(unittest.TestCase):
    """The owner's question at the App level (both twins): import -> GL's VPN deleted -> the copy stays; mode on -> «Обновить из GL» adds
    the new servers only; the daemon's comparison names a difference once and an empty GL once."""

    def step_py(self, conf, ram, root, texts, op):
        lines = []
        app = ov_main.App(conf, ram, out=lines.append)
        app.root = root
        uci = uci_of(texts)
        def run(args, *a, **k):
            if args[:3] == ['uci', '-q', 'show'] and args[3] in uci:
                return 0, uci[args[3]], ''
            if str(args[0]).endswith('openvpn'):  # a12-73 merge: answer like GL 4.11 openvpn 2.6.12 (no management interface)
                if '--management' in args:
                    return 1, 'Options error: Unrecognized option or missing or extra parameter(s) in [CMD-LINE]:1: management (2.6.12)', ''
                if '--version' in args:
                    return 0, 'OpenVPN 2.6.12 fake-linux-gnu [SSL (OpenSSL)]', ''
            return 1, '', ''
        app.ctx.run = run
        app.ctx.clock = lambda: 0
        code = {'import': app.cmd_import, 'refresh': app.cmd_refresh, 'sync': lambda: app.gl_sync(True)}[op]()
        return code, lines

    def step_lua(self, conf, ram, root, texts, op):
        r = subprocess.run([LUA, str(HERE / 'ov_driver_indep.lua'), str(LIBLUA), '-'], capture_output=True, text=True, encoding='utf-8',
                           input=json.dumps({'conf': conf, 'ram': ram, 'root': root, 'uci': uci_of(texts), 'op': op}),
                           env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
        if r.returncode != 0:
            raise AssertionError(r.stderr[-1500:])
        got = json.loads(r.stdout)
        return got['code'], got['said']

    def model(self, conf):
        with open(os.path.join(conf, 'model.json'), encoding='utf-8') as f:
            m = json.loads(json.dumps(json.load(f)).replace(conf, '<conf>'))  # the twins run in different temporary dirs
        m.pop('store', None)
        return m

    def scenario(self, step):
        out = []
        with tempfile.TemporaryDirectory() as d:
            conf, ram, root = (os.path.join(d, x) for x in ('c', 'r', 'root'))
            for x in (conf, ram, root):
                os.makedirs(x)

            def go(texts, op, mode=None):
                if op == 'sync':  # coordinator 24.11 19:20: the comparison is off by default - the opt-in gl_sync=add is tested here
                    with open(os.path.join(conf, 'settings.json'), 'w') as f:
                        json.dump({'gl_sync': 'add'}, f)
                if mode:
                    with open(os.path.join(conf, 'mode.json'), 'w') as f:
                        json.dump({'mode': mode}, f)
                write_root(root, texts)
                code, said = step(conf, ram, root, texts, op)
                out.append({'op': op, 'code': code, 'said': [l.split(' ')[0] for l in said], 'model': self.model(conf),
                            'lines': sorted(os.listdir(os.path.join(conf, 'lists'))) if os.path.isdir(os.path.join(conf, 'lists'))
                            else []})
                return said
            said = go(G.STAND, 'import')                             # 1 the first import: the copy
            self.assertFalse(any('fake-pass-word' in l or 'example-user' in l for l in said))
            go(G.DELETED, 'import')                                  # 2 GL's VPN config deleted: the copy stays
            go(G.OFF, 'import', 'on')                                # 3 mode on, GL's VPN off entirely: nothing new
            go(G.MORE, 'refresh')                                    # 4 a12-81: «Обновить из GL» with the mode on: additions only
            go(G.LESS, 'sync')                                       # 5 the daemon: servers gone in GL -> 169 once
            go(G.LESS, 'sync')                                       # 6 ... not again
            go(G.DELETED, 'sync')                                    # 7 GL empty -> 171 once
            go(G.DELETED, 'sync')                                    # 8 ... not again
            go(G.LIST_NEW, 'sync')                                   # 9 a lane list changed in GL: taken (gl_sync=add)
            with open(os.path.join(ram, 'refresh.json')) as f:
                out.append({'refresh': json.load(f)['code']})
            with open(os.path.join(conf, 'lists', 'dst_net8065.list'), encoding='utf-8') as f:
                out.append({'list': f.read()})
        return out

    def check(self, got):
        # a12-73 merge: an import that sees GL OpenVPN clients also names the openvpn launch mode (VPN-OWN-168) - checked, then left out
        self.assertIn(C('OWN-OVPN-LAUNCH'), got[0]['said'])
        codes = [[c for c in x['said'] if c != C('OWN-OVPN-LAUNCH')] for x in got[:9]]
        self.assertEqual(codes[0], [C('OWN-STORE-SAVED'), C('OWN-PLAN-READY')])
        self.assertEqual(got[0]['lines'], ['dst_net676.list', 'dst_net8065.list'])
        self.assertEqual(codes[1], [C('OWN-GL-EMPTY')])
        self.assertEqual(got[1]['model'], got[0]['model'])                    # GL deleted: the copy untouched
        self.assertEqual(codes[2], [C('OWN-PLAN-NOOP')])                       # off entirely = the same data
        self.assertEqual(got[2]['model'], got[0]['model'])
        self.assertEqual(codes[3][0], C('OWN-STORE-SAVED'))                    # a12-81: with the mode on «Обновить из GL» only adds
        self.assertEqual([s['id'] for s in got[3]['model']['servers']][:len(got[0]['model']['servers'])],
                         [s['id'] for s in got[0]['model']['servers']])
        self.assertEqual(len(got[3]['model']['servers']), len(got[0]['model']['servers']) + 1)  # one record for the two tunnels of the group
        self.assertEqual((got[0]['model']['own']['rev'], got[3]['model']['own']['rev']), (1, 2))
        self.assertEqual(codes[4], [C('OWN-GL-DIFF')])
        self.assertEqual(codes[5], [])
        self.assertEqual(got[5]['model'], got[3]['model'])                     # gone in GL: never removed
        self.assertEqual(codes[6], [C('OWN-GL-EMPTY')])
        self.assertEqual(codes[7], [])
        self.assertIn(C('OWN-STORE-SAVED'), codes[8])
        self.assertEqual(got[9], {'refresh': C('OWN-STORE-SAVED')})
        self.assertEqual(got[10], {'list': 'caixabank.es\nsantander.es\n'})

    def test_python(self):
        self.check(self.scenario(self.step_py))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        got_lua = self.scenario(self.step_lua)
        self.check(got_lua)
        got_py = self.scenario(self.step_py)
        self.assertEqual(norm(got_lua), norm(got_py))


NL = chr(10)
AB = 'a.example' + NL + 'b.example' + NL


class LaneListFollowsGlThenCopy(unittest.TestCase):
    """A lane follows GL's list while GL has one with entries (the owner edits the sites in GL; the copy is kept current); GL's list
    deleted or emptied -> the module's copy (both twins)."""

    def run_twin(self, twin, d, gl_text, own_text):
        conf, ram = os.path.join(d, 'c'), os.path.join(d, 'r')
        os.makedirs(os.path.join(conf, 'lists'), exist_ok=True)
        os.makedirs(ram, exist_ok=True)
        gl, own = os.path.join(d, 'gl.list'), os.path.join(conf, 'lists', 'dst_net7.list')
        for path, text in ((gl, gl_text), (own, own_text)):
            if text is None:
                if os.path.exists(path):
                    os.remove(path)
            else:
                with open(path, 'w', encoding='utf-8', newline=NL) as f:
                    f.write(text)
        model = {'channels': [{'id': 'c2', 'role': 'lane', 'targets': {'set': 'dst_net7', 'list': own, 'gl_list': gl},
                               'members': ['t1'], 'active': 't1'}], 'tunnels': [], 'servers': []}
        if twin == 'py':
            app = ov_main.App(conf, ram, out=lambda l: None)
            x = app.lanes_read(model)['dst_net7']
            got = {'domains': x['domains'], 'nets': x['nets'], 'error': x['error']}
        else:
            r = subprocess.run([LUA, str(HERE / 'ov_driver_indep.lua'), str(LIBLUA), '-'], capture_output=True, text=True,
                               encoding='utf-8', input=json.dumps({'conf': conf, 'ram': ram, 'root': '', 'uci': {}, 'op': 'lanes',
                                                                    'model': model}), env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
            if r.returncode != 0:
                raise AssertionError(r.stderr[-1500:])
            got = json.loads(r.stdout)['dst_net7']
        if not os.path.exists(own):
            return got, None
        with open(own, encoding='utf-8') as f:
            return got, f.read()

    def check(self, twin):
        with tempfile.TemporaryDirectory() as d:
            got, own = self.run_twin(twin, d, AB, 'a.example' + NL)
            self.assertEqual(sorted(got['domains']), ['a.example', 'b.example'])    # GL's list: followed live
            self.assertEqual(own, AB)                                                # ... and the copy kept current
            got, own = self.run_twin(twin, d, None, own)
            self.assertEqual(sorted(got['domains']), ['a.example', 'b.example'])    # GL's list deleted: the copy
            got, _own = self.run_twin(twin, d, '# empty' + NL, own)
            self.assertEqual(sorted(got['domains']), ['a.example', 'b.example'])    # GL's list emptied: the copy
            got, _own = self.run_twin(twin, d, None, None)
            self.assertEqual((norm(got['domains']), got['error']), ([], 'unreadable'))

    def test_python(self):
        self.check('py')

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        self.check('lua')


class StandV72eN4(unittest.TestCase):
    """Stage V -72e Н4: (a) a copy of an older build is refreshed from GL at the enable (an empty GL keeps it); (b) a silent LANE
    server never rolls the enable back - its tunnel is not waited for (the lane walks on), only the pair decides."""

    def test_pure(self):
        self.assertEqual(outs('model.lane_devs')[0], ['ovw1'])  # wgclient1 carries only the lane 676 (+ OpenVPN v1)
        self.assertEqual(outs('import.store_stale'), [True, False, True, True])

    def test_boot_all_never_waits_for_a_lane(self):
        src = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        self.assertIn("r2 = self.converge(model, full, 'boot-all', async_devs=ov_model.lane_devs(model))", src)
        lsrc = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn("local r2=self:converge(model,full,'boot-all',nil,Mo.lane_devs(model))", lsrc)

    def test_start_refreshes_an_old_copy(self):
        for texts, code in ((G.MORE, C('OWN-STORE-SAVED')), (G.DELETED, C('OWN-GL-EMPTY'))):
            with tempfile.TemporaryDirectory() as d:
                conf, ram, root = (os.path.join(d, x) for x in ('c', 'r', 'root'))
                for x in (conf, ram, root):
                    os.makedirs(x)
                old = copy.deepcopy(G.STORED)  # a copy of an older build: no 'store' record
                with open(os.path.join(conf, 'model.json'), 'w') as f:
                    json.dump(old, f)
                with open(os.path.join(conf, 'secrets.json'), 'w') as f:
                    json.dump(G.SSEC, f)
                write_root(root, texts)
                lines = []
                app = ov_main.App(conf, ram, out=lines.append)
                app.root = root
                uci = uci_of(texts)
                app.ctx.run = lambda args, *a, **k: ((0, uci[args[3]], '') if args[:3] == ['uci', '-q', 'show'] and args[3] in uci
                                                     else (1, '', ''))
                app.cmd_enable = lambda: 'ENABLED'
                with open(os.path.join(ram, 'enable-op.json'), 'w') as f:
                    json.dump({'id': 'x', 't': 0}, f)
                self.assertEqual(app.cmd_start('x'), 'ENABLED')  # the enable goes on in both cases
                said = [l.split(' ')[0] for l in lines]
                self.assertIn(code, said)
                with open(os.path.join(conf, 'model.json')) as f:
                    m = json.load(f)
                if texts is G.MORE:
                    self.assertEqual(m['store']['how'], 'upgrade')
                    self.assertEqual(len(m['servers']), len(ov_import.import_gl(G.MORE)[0]['servers']))  # replaced from GL (mode off)
                else:
                    self.assertNotIn('store', m)  # GL empty: the old copy used as it is


class GlVpnScriptRemoved(unittest.TestCase):
    """Owner 24.11 18:45 (full replacement): GL's VPN service script removed entirely is no gate refusal (the hand-off never calls
    it); a changed script still is (VPN-OWN-045); the board / firmware check stays."""

    def test_gate(self):
        import ov_gate
        allow = ov_gate.SHIPPED_ALLOW
        b = next(iter(allow['boards']))
        fw = allow['boards'][b]['firmware'][0]
        base = {'setting': 'on', 'mark': True, 'board': b, 'firmware': fw, 'tools': {'wg': True, 'nft': True, 'proto': True}}
        for init, refused in ((ov_gate.ABSENT, False), ('0' * 64, True), (None, True)):
            r = ov_gate.check(dict(base, init_sha256=init), allow)
            self.assertEqual(C('OWN-GATE-INIT-HASH') in r['reasons'], refused, init)
        self.assertIn(C('OWN-GATE-BOARD'), ov_gate.check(dict(base, init_sha256=ov_gate.ABSENT, firmware='0.0'), allow)['reasons'])


STALE = '999999 other-boot'  # the mark of a cut store_write


class TornCopy(unittest.TestCase):
    """Nano indep p2 X2: a power cut between the new secrets.json and the new model.json -> the previous pair back at the next start."""

    def run_twin(self, twin, torn, mark=None):
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'c'), os.path.join(d, 'r')
            os.makedirs(conf)
            os.makedirs(ram)
            files = {'model.json': '{"m":1}', 'model.prev.json': '{"m":1}' if torn else '{"m":0}',
                     'secrets.json': '{"key:i1":"NEW"}', 'secrets.prev.json': '{"key:i1":"OLD"}'}
            if mark is not None:  # Fable FR73 #3 / Nano a73-fable X1: the writer's mark '<pid> <boot id>'
                files['store.writing'] = mark
            for n, t in files.items():
                with open(os.path.join(conf, n), 'w') as f:
                    f.write(t)
            if twin == 'py':
                ov_main.App(conf, ram, out=lambda l: None)
            else:
                r = subprocess.run([LUA, str(HERE / 'ov_driver_indep.lua'), str(LIBLUA), '-'], capture_output=True, text=True,
                                   encoding='utf-8', input=json.dumps({'conf': conf, 'ram': ram, 'root': '', 'uci': {}, 'op': 'lanes',
                                                                        'model': {'channels': []}}), env=dict(os.environ, OV_MAIN_LIB='1'),
                                   timeout=60)
                if r.returncode != 0:
                    raise AssertionError(r.stderr[-1500:])
            with open(os.path.join(conf, 'secrets.json')) as f:
                v = json.load(f)['key:i1']
            return v if mark is None else (v, os.path.exists(os.path.join(conf, 'store.writing')))

    def marks(self, twin):
        """A live writer of this boot holds the recovery (the mark stays); a mark of another boot (a power cut mid-write) or of a dead
        pid is stale: removed, the torn pair is recovered."""
        live = '%d %s' % (os.getpid(), ov_main.boot_id())
        return (self.run_twin(twin, True, live), self.run_twin(twin, True, '%d other-boot' % os.getpid()),
                self.run_twin(twin, True, '999999 %s' % ov_main.boot_id()))

    def test_python(self):
        self.assertEqual((self.run_twin('py', True, STALE)[0], self.run_twin('py', False, STALE)[0]), ('OLD', 'NEW'))
        # a13-149 (Codex 149 #2): without the mark of a cut store_write (a model saved alone), or with the previous pair not whole yet: kept
        self.assertEqual((self.run_twin('py', True), self.run_twin('py', True, STALE + ' prev')), ('NEW', ('NEW', False)))

    @unittest.skipUnless(os.path.exists('/proc/sys/kernel/random/boot_id'), 'Linux only')
    def test_python_mark(self):
        self.assertEqual(self.marks('py'), (('NEW', True), ('OLD', False), ('OLD', False)))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        self.assertEqual((self.run_twin('lua', True, STALE)[0], self.run_twin('lua', False, STALE)[0]), ('OLD', 'NEW'))
        self.assertEqual((self.run_twin('lua', True), self.run_twin('lua', True, STALE + ' prev')), ('NEW', ('NEW', False)))

    @unittest.skipUnless(LUA and os.path.exists('/proc/sys/kernel/random/boot_id'), 'lua5.1 / Linux')
    def test_lua_twin_mark(self):
        self.assertEqual(self.marks('lua'), (('NEW', True), ('OLD', False), ('OLD', False)))


class ReturnFromRpcStopsDaemonOpenvpn(unittest.TestCase):
    """a12-73 stand 25.11 04:30: the return to GL ran in the RPC process (the button / `mode off`); the sweep refused while the daemon
    lived, our OpenVPN stayed logged in and GL's ovpnclient got AUTH_FAILED at the same host. force=True sweeps anyway."""

    def test_force_sweeps_while_the_daemon_lives(self):
        import ov_ovrun
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'c'), os.path.join(d, 'r')
            os.makedirs(conf)
            os.makedirs(os.path.join(ram, 'ovpn'))
            app = ov_main.App(conf, ram, out=lambda l: None)
            app.other_daemon = lambda: True
            calls = []
            orig = ov_ovrun.sweep
            ov_ovrun.sweep = lambda base, *a, **k: calls.append(base) or []
            try:
                self.assertEqual(app.ovpn_sweep(), [])
                self.assertEqual(calls, [])  # never another daemon's processes on a plain sweep
                app.ovpn_down(force=True)
                self.assertEqual(calls, [app.r('ovpn')])  # the return: swept although the daemon lives
            finally:
                ov_ovrun.sweep = orig

    def test_both_twins_force_the_return(self):
        src = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        self.assertIn('self.ovpn_down(force=True)', src)
        lsrc = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn('if P.gl_ovpn_returns(b) then self:ovpn_down(true) end', lsrc)
        # Nano a77 X1: before the blind branch (an unreadable kernel) too - right after the mode goes 'restoring'
        self.assertLess(src.index('self.ovpn_down(force=True)'), src.index("return self._restore_blind(b, model, reason, interrupted)"))
        self.assertLess(lsrc.index('then self:ovpn_down(true) end'), lsrc.index('return self:restore_blind(b,model,reason,interrupted)'))
        self.assertIn('(self:other_daemon() and not force)', lsrc)


class ReturnOwnBudget(unittest.TestCase):
    """STOPS-73 §6.3: the repairs of the dead primary use up budget_optional; the return comes from budget_return."""

    def test_the_return_is_not_starved(self):
        cases = json.loads((HERE / 'ov_cases_f2.json').read_text(encoding='utf-8'))['ctl']
        c = next(x for x in cases if x['name'].startswith('return-own-budget-not-starved-by-repairs'))
        acts = [(t[1], o['act']['code'], o['act'].get('rule')) for t, o in zip(c['ticks'], c['out'])]
        self.assertIn((11, C('OWN-BUDGET'), 'budget_optional'), acts)           # the repairs are held by their budget
        self.assertIn((60, C('OWN-RETURN-PRIMARY'), None), acts)               # ... the return is not (return_after 20 s from 40)
        f = next(x for x in cases if x['name'].startswith('return-budget-anti-flap'))
        acts = [(t[1], o['act']['code'], o['act'].get('rule')) for t, o in zip(f['ticks'], f['out'])]
        self.assertIn((28, C('OWN-BUDGET'), 'budget_return'), acts)            # anti-flap: the second return in the window waits

    def test_the_rule(self):
        r = S.rule('budget_return')
        self.assertTrue(r['switchable'] and r['golden_exempt'] and not r['safety'])
        self.assertEqual((r['value'], r['code']), (3, 'OWN-BUDGET'))
        self.assertIn('budget_return', ov_ctl.CFG)
        self.assertIn('budget_return', ov_main.CTL_KEYS)


class Codes(unittest.TestCase):
    def test_new_codes_after_166(self):
        self.assertEqual([C(k) for k in ('OWN-GL-DIFF', 'OWN-STORE-SAVED', 'OWN-GL-EMPTY', 'OWN-GL-RULE-OFF', 'OWN-REFRESH-STARTED')],
                         ['VPN-OWN-169', 'VPN-OWN-170', 'VPN-OWN-171', 'VPN-OWN-172', 'VPN-OWN-173'])
        # a12-73 merge: 167/168 are the OpenVPN launch codes of fix/a12-73-ovpn-nomgmt (reserved for it, now merged)
        self.assertEqual([C('OWN-OVPN-UNRUNNABLE'), C('OWN-OVPN-LAUNCH')], ['VPN-OWN-167', 'VPN-OWN-168'])
        for c in ('VPN-OWN-169', 'VPN-OWN-170', 'VPN-OWN-171', 'VPN-OWN-172', 'VPN-OWN-173'):
            self.assertEqual(ov_codes.CODES[c]['number'], '005-015-' + c[-3:])

    def test_the_secrets_never_in_a_line(self):
        for c in ('VPN-OWN-170', 'VPN-OWN-171'):
            self.assertIn('Ключи лежат отдельно, в закрытом файле', ov_codes.CODES['VPN-OWN-170']['ru'])
            self.assertTrue(ov_codes.CODES[c]['ru'] and ov_codes.CODES[c]['en'])


if __name__ == '__main__':
    unittest.main()
