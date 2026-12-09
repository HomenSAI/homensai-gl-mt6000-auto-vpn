# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-72e merge of the two -72e branches (fix/a12-72e-takeover FIX + fix/a12-72e-ovpn Ф6, report
private/ownvpn/MERGE-72E.ru.md).
THE GOLDEN RULE after the merge (owner, ~25 times): on a failure the module walks ALL live servers inside the protocol, each tried
once, never stopped by the storm guard (VPN-OWN-098) or the account pause (VPN-OWN-095) while an untried server is left; only then
(VPN-OWN-159) the other protocol; back per the user setting. ONE walk memory: failed_at (FIX, 30 min); Ф6's gate(..., walk) bypass
applies to an attempt on an UNTRIED server; VPN-OWN-159 marks the end of the walk once.
The combined scenario: a WireGuard carrier with 10 servers + an OpenVPN pair member, the storm guard ON (6 attempts per minute, the
default) - (seq) the carrying WG server is blocked one after another 10 times / (static) all 10 WG servers dead at once: every WG
server is tried once, then OpenVPN, then WG back -> the return per the setting (always: after return_after; never: stays).
s14 (stage V: the module walked 11 servers of the GL group, GL walks the 10 of its tunnel list profile5841): the tunnel's GL list
(route_policy.<rule>.profiles, lines '<group_id>_<peer_id>') is the source of the WireGuard server list; the group only without a list.
Every check runs on Python and on the Lua twin (ov_driver_m72.lua; the App import through ov_driver_f6b.lua)."""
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
PKG = ROOT.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_f6 as G  # noqa: E402
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_import  # noqa: E402
import ov_main  # noqa: E402
import ov_model  # noqa: E402
import test_ov_core as core  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code
norm = core.norm
GUARDS = ('OWN-ATTEMPT-STORM', 'OWN-ACCOUNT-SUSPECT')


def lua(case, driver='ov_driver_m72.lua'):
    r = subprocess.run([LUA, str(HERE / driver), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def model_wg_ovpn(n=10):
    """The pair c1 = t1 (WireGuard, n servers s1..sn, s1 active) + v1 (OpenVPN: its executor walks its own hosts)."""
    servers = [{'id': 's%d' % i, 'host': '10.9.0.%d' % i, 'port': 51820, 'usable': True, 'country': 'de', 'identity': 'i1',
                'pub': 'P%d' % i, 'keepalive': 25} for i in range(1, n + 1)]
    return {'identities': [{'id': 'i1', 'address': ['10.66.0.2/32'], 'mtu': 1420}], 'servers': servers,
            'tunnels': [{'id': 't1', 'dev': 'ovw1', 'kind': 'wg', 'servers': [s['id'] for s in servers], 'active': 's1',
                         'identity': 'i1', 'countries': ['de']}],
            'openvpn': [{'id': 'v1', 'kind': 'ovpn', 'dev': 'ovo1'}],
            'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1', 'v1'], 'active': 't1', 'primary': 't1', 'prio': 5290,
                          'table': 5201}]}


def run(spec):
    """decide -> the action -> after -> prune per tick, like ov_main. mode 'seq': the carrying WG server is blocked after `ok_ticks`
    good ticks on it, `blocks` times (the stand's walk); 'static': every WG server dead from t=0. A failed WG attempt is silent 6 s
    and costs `attempt` s. All WG blocks end at `wg_back` s after the pair moved to OpenVPN. OpenVPN always answers."""
    model = model_wg_ovpn(spec.get('n', 10))
    cfg = dict(spec.get('cfg') or {})
    attempt, ok_ticks = spec.get('attempt', 2), spec.get('ok_ticks', 2)
    dead = set(model['tunnels'][0]['servers']) if spec['mode'] == 'static' else set()
    facts = {'ovpn_next': {'v1': False}}
    st, now, trace, blocks, ok_run, last, moved_at = {}, 0, [], [], 0, None, None
    for _ in range(spec['ticks']):
        t = model['tunnels'][0]
        carrier = model['channels'][0]['active']
        if moved_at is not None and now - moved_at >= spec.get('wg_back', 30):
            dead = set()
        if spec['mode'] == 'seq' and len(blocks) < spec.get('blocks', 10) and ok_run >= ok_ticks and carrier == 't1':
            dead.add(t['active'])
            blocks.append(t['active'])
            ok_run = 0
        alive = t['active'] not in dead
        ok_run = ok_run + 1 if (alive or carrier != 't1') else 0
        act, st = ov_ctl.decide(model, st, {'t1': {'ok': alive}, 'v1': {'ok': True}}, now, cfg, None, facts)
        ev = [e['code'] for e in st['ev']]
        st['ev'] = []
        row = None
        if act['do'] == 'switch':
            st = ov_ctl.after(st, act, True, now, cfg)
            ev += [e['code'] for e in st['ev']]
            st['ev'] = []
            model = ov_model.switch_member(model, act['channel'], act['tunnel'])[0]
            if act['tunnel'] == 'v1' and moved_at is None:
                moved_at = now
            row = [now, 'switch', act['tunnel'], True, act['code'], ev]
            now += 1
        elif act['do'] in ('server', 'restart'):
            sid = act['server'] if act['do'] == 'server' else t['active']
            ok = sid not in dead
            a2 = dict(act)
            if not ok and act['do'] == 'server':
                a2['silent'] = 6
                a2['failed_now'] = True
            st = ov_ctl.after(st, a2, ok, now, cfg)
            ev += [e['code'] for e in st['ev']]
            st['ev'] = []
            if ok and act['do'] == 'server':
                model = ov_model.apply_server(model, 't1', act['server'])
            row = [now, act['do'], sid, ok, act['code'], ev]
            now += attempt
        else:
            if act['code'] != last or ev:
                row = [now, act['do'], None, None, act['code'], ev]
            now += 1
        last = act['code']
        st = ov_ctl.prune(st, now, cfg)
        if row:
            trace.append(row)
    return {'trace': trace, 'blocks': blocks, 'carrier': model['channels'][0]['active'], 'active': model['tunnels'][0]['active']}


SPECS = {
    'seq': {'mode': 'seq', 'ticks': 400, 'cfg': {'return_primary': 'always', 'return_after': 120}},
    'static': {'mode': 'static', 'ticks': 400, 'attempt': 4, 'cfg': {'return_primary': 'always', 'return_after': 120}},
    'seq-never': {'mode': 'seq', 'ticks': 400, 'cfg': {'return_primary': 'never'}},
    'static-never': {'mode': 'static', 'ticks': 400, 'attempt': 4, 'cfg': {'return_primary': 'never'}},
}


class CombinedWalkStormGuardOn(unittest.TestCase):
    """10 WG blocks in a row with the storm guard ON -> all 10 tried -> OpenVPN -> return."""

    def check_walk(self, res):
        tr = res['trace']
        sw = [i for i, r in enumerate(tr) if r[1] == 'switch']
        self.assertTrue(sw, tr[-5:])
        first = tr[sw[0]]
        self.assertEqual((first[2], first[4]), ('v1', C('OWN-CHANNEL-SWITCH')))             # the other protocol ...
        before = tr[:sw[0] + 1]
        tried = [r[2] for r in before if r[1] == 'server']
        self.assertEqual(len(tried), len(set(tried)), tried)                                 # each WG server ONCE
        self.assertEqual(sorted(set(tried) | {'s1'}, key=lambda x: int(x[1:])), ['s%d' % i for i in range(1, 11)])  # ALL 10
        codes = [c for r in before for c in r[5] + [r[4]]]
        for k in GUARDS:                                                                     # never held by a guard
            self.assertNotIn(C(k), codes, k)
        self.assertEqual(codes.count(C('OWN-WALK-DONE')), 1)                                 # ... only after the walk (159)
        self.assertIn(C('OWN-WALK-DONE'), first[5] + [c for r in tr[sw[0] - 1:sw[0]] for c in r[5]])
        # the storm guard really was ON and would have bitten: more than 6 attempts within one minute
        times = [r[0] for r in before if r[1] == 'server']
        self.assertEqual(ov_ctl._cfg({})['attempts_per_min'], 6)
        self.assertTrue(any(sum(1 for x in times if t0 <= x < t0 + 60) > 6 for t0 in times), times)
        return sw

    def test_seq_blocks_one_after_another_then_openvpn_then_return(self):
        res = run(SPECS['seq'])
        self.assertEqual(len(res['blocks']), 10)
        sw = self.check_walk(res)
        tr = res['trace']
        self.assertTrue(all(r[3] for r in tr[:sw[0]] if r[1] == 'server'))                  # every attempt on a live server
        back = tr[sw[1]]
        self.assertEqual((back[2], back[4]), ('t1', C('OWN-RETURN-PRIMARY')))               # WG back -> return (setting always)
        self.assertGreaterEqual(back[0] - tr[sw[0]][0], 30 + 120)                           # not before return_after of health
        self.assertEqual(res['carrier'], 't1')

    def test_static_all_ten_dead_then_openvpn_then_return(self):
        res = run(SPECS['static'])
        sw = self.check_walk(res)
        tr = res['trace']
        self.assertEqual(len([r for r in tr[:sw[0]] if r[1] == 'server' and not r[3]]), 9)  # 9 failed attempts (s1 died first)
        # the key/account check may open only after the LAST untried server failed
        allc = [(i, c) for i, r in enumerate(tr[:sw[0] + 1]) for c in r[5] + [r[4]]]
        last_try = max(i for i, r in enumerate(tr[:sw[0]]) if r[1] == 'server')
        self.assertTrue(all(i >= last_try for i, c in allc if c == C('OWN-ACCOUNT-CHECK')), allc)
        self.assertEqual((tr[sw[1]][2], tr[sw[1]][4]), ('t1', C('OWN-RETURN-PRIMARY')))
        self.assertEqual(res['carrier'], 't1')

    def test_return_per_setting_never_stays_on_openvpn(self):
        for name in ('seq-never', 'static-never'):
            with self.subTest(name=name):
                res = run(SPECS[name])
                self.check_walk(res)
                self.assertEqual([r[2] for r in res['trace'] if r[1] == 'switch'], ['v1'])
                self.assertEqual(res['carrier'], 'v1')

    def test_untried_server_bypasses_the_guards_a_failed_one_does_not(self):
        m = model_wg_ovpn()
        # a12-82 W1: the failures belong to the CURRENT failure episode of t1 (walk_ep) - an older failure would only order the walk
        st = ov_ctl._st({'fails': {'t1': 2}, 'att': [1, 2, 3, 4, 5, 6], 'failed_at': {'t1': {'s1': 5, 's2': 6}}, 'walk_ep': {'t1': 1},
                         'check': {'servers': ['s2'], 'tunnel': 't1', 'tried': True, 'suspect': True, 'next': 999, 'n': 1, 't': 1}})
        act, s = ov_ctl.decide(m, st, {'t1': {'ok': False}, 'v1': {'ok': False}}, 10, {}, None, {'ovpn_next': {'v1': False}})
        self.assertEqual((act['do'], act['server']), ('server', 's3'))                       # untried: no 095 / 098
        fa = {'t1': {'s%d' % i: i for i in range(1, 11)}}
        st2 = dict(st, failed_at=fa)
        act, s = ov_ctl.decide(m, st2, {'t1': {'ok': False}, 'v1': {'ok': False}}, 20, {}, None, {'ovpn_next': {'v1': False}})
        self.assertIn(act['code'], (C('OWN-ACCOUNT-SUSPECT'), C('OWN-ATTEMPT-STORM')))       # the next round is paced
        self.assertEqual([e['code'] for e in s['ev']].count(C('OWN-WALK-DONE')), 1)
        self.assertEqual(s.get('walk_done'), 't1')
        s['ev'] = []  # (ov_main writes the events of a tick and clears them)
        act, s = ov_ctl.decide(m, s, {'t1': {'ok': False}, 'v1': {'ok': False}}, 21, {}, None, {'ovpn_next': {'v1': False}})
        self.assertNotIn(C('OWN-WALK-DONE'), [e['code'] for e in s['ev']])                  # once per walk
        act, s = ov_ctl.decide(m, s, {'t1': {'ok': True}, 'v1': {'ok': False}}, 22, {}, None, {'ovpn_next': {'v1': False}})
        self.assertNotIn('walk_done', s)                                                    # the carrier answers: over

    def test_nothing_answers_the_other_member_walk_is_not_held(self):
        """Nano merge72e p1 X2: the carrier's walk is over (every t1 server failed) and the other member (WG t2 here) is dead too:
        its untried servers are the walk of the other protocol - the storm guard full of the carrier's attempts never holds them."""
        m = model_wg_ovpn()
        m['servers'] += [{'id': 's2%d' % i, 'host': '10.7.0.%d' % i, 'port': 51820, 'usable': True, 'country': 'de',
                          'identity': 'i1', 'pub': 'Q%d' % i, 'keepalive': 25} for i in range(1, 4)]
        m['tunnels'].append({'id': 't2', 'dev': 'ovw2', 'kind': 'wg', 'servers': ['s21', 's22', 's23'], 'active': 's21',
                             'identity': 'i1', 'countries': ['de']})
        m['channels'][0]['members'] = ['t1', 't2']
        st = {'fails': {'t1': 2, 't2': 2}, 'att': [10, 11, 12, 13, 14, 15],
              'failed_at': {'t1': {'s%d' % i: 5 for i in range(1, 11)}, 't2': {'s21': 5}},
              'walk_ep': {'t1': 1}}  # a12-82 W1: every t1 failure is of the current episode
        for impl in ('py', 'lua'):
            if impl == 'lua' and not LUA:
                continue
            act = (ov_ctl.decide(m, st, {'t1': {'ok': False}, 't2': {'ok': False}}, 20, {}, None, {})[0] if impl == 'py' else
                   lua({'op': 'decide', 'model': m, 'st': st, 'probes': {'t1': {'ok': False}, 't2': {'ok': False}}, 'now': 20}))
            self.assertEqual((act['do'], act['tunnel'], act['server']), ('server', 't2', 's22'), impl)
        st['failed_at']['t2'] = {'s21': 5, 's22': 6, 's23': 7}               # every t2 server failed too: paced again
        act = ov_ctl.decide(m, st, {'t1': {'ok': False}, 't2': {'ok': False}}, 20, {}, None, {})[0]
        self.assertEqual(act['code'], C('OWN-ATTEMPT-STORM'))

    def test_one_walk_memory(self):
        st = ov_ctl._st({'walk': {'tunnel': 't1', 'tried': ['s2'], 'done': True, 'round': 1}, 'walk_done': 't1',
                         'failed_at': {'t1': {'s2': 3}}})
        self.assertNotIn('walk', st)                     # Ф6's walk.tried is gone (an old state file is read without it)
        self.assertEqual(st['failed_at'], {'t1': {'s2': 3}})
        self.assertEqual(st['walk_done'], 't1')
        self.assertFalse(hasattr(ov_ctl, 'WALK_SKIP'))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_walks_the_same(self):
        for name, spec in sorted(SPECS.items()):
            with self.subTest(name=name):
                self.assertEqual(norm(lua({'op': 'walk', 'spec': spec})), norm(json.loads(json.dumps(run(spec)))))


# ---- s14: the WireGuard tunnel's server list is its GL list --------------------------------------------------------------
DE_LIST = '\n'.join('10004_' + sec.split('_')[1] for sec, _n, _ip in G.DE_WG if sec != 'peer_2074') + '\n'  # 5 of the 6
WG_LISTS = {'anon_rule_3': DE_LIST}


def import_cases():
    return [dict(G.STAND, wg_lists=WG_LISTS),                                         # the list: 5 servers, 164 names peer_2074
            dict(G.STAND, wg_lists={'anon_rule_3': '10004_2084\n10004_2079\n10004_2077\n'}),  # list order (current peer first)
            dict(G.STAND, wg_lists={'anon_rule_3': 'garbage\n../x\n10004_9999\n'}),   # nothing usable: the group as before
            dict(G.STAND, wg_lists={})]                                               # no list read: the group as before


class S14TunnelList(unittest.TestCase):
    def tunnel(self, model, iface):
        return next(t for t in model['tunnels'] if t['gl_iface'] == iface)

    def hosts(self, model, t):
        return [next(s['name'] for s in model['servers'] if s['id'] == x) for x in t['servers']]

    def test_nano_p2_auth_paths_and_merged_lane_set(self):
        # X1: an auth file outside GL's OpenVPN store is never a path to read (the pure helper too, not only read_ok)
        good = G.nord('de1063.nordvpn.com', '203.0.113.63')
        bad = G.nord('de1064.nordvpn.com', '203.0.113.64', auth='/etc/shadow')
        self.assertEqual(ov_import.ovpn_auth_paths({'a': good, 'b': bad}), [G.AUTH])
        # X2: the merged lane names the target set of the second rule it does not carry
        notes = ov_import.import_gl(G.STAND)[0]['notes']
        self.assertIn({'code': C('OWN-LANE-MERGED'), 'source': 'route_policy:anon_rule_1',
                       'detail': 'lane=anon_rule_0 set_not_used=dst_net9231'}, notes)
        if LUA:
            got = lua({'op': 'import', 'texts': G.STAND})
            self.assertEqual(norm(got[0]['notes']), norm(notes))

    def test_list_lines(self):
        self.assertEqual(ov_import.wg_list_peers('10004_2079\n 10004_2077 \npeer_2081\nx_1\n10004_2079\n\n../a\n'),
                         ['peer_2079', 'peer_2077', 'peer_2081'])
        self.assertEqual(ov_import.wg_list_paths(G.UCI), {'anon_rule_0': '/etc/vpn_profiles.d/profile676',
                                                          'anon_rule_3': '/etc/vpn_profiles.d/profile5841'})

    def test_the_gl_list_is_the_source(self):
        a, b, c, d = (ov_import.import_gl(x)[0] for x in import_cases())
        t = self.tunnel(a, 'wgclient2')
        self.assertEqual(len(t['servers']), 5)                                        # GL walks 5: so does the module
        self.assertNotIn('de1074.nordvpn.com', self.hosts(a, t))
        self.assertIn({'code': C('OWN-WG-GL-LIST'), 'source': 'network:wgclient2',
                       'detail': 'list=/etc/vpn_profiles.d/profile5841 servers=5 skipped=peer_2074'}, a['notes'])
        self.assertEqual(self.hosts(b, self.tunnel(b, 'wgclient2')),
                         ['de1079.nordvpn.com', 'de1084.nordvpn.com', 'de1077.nordvpn.com'])
        for m in (c, d):
            self.assertEqual(len(self.tunnel(m, 'wgclient2')['servers']), 6)          # the group (6 DE peers), no 164
            self.assertFalse(any(n['code'] == C('OWN-WG-GL-LIST') for n in m['notes']))
        self.assertEqual(self.tunnel(a, 'wgclient1')['servers'], self.tunnel(d, 'wgclient1')['servers'])  # 676: no list read

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_imports_the_same(self):
        for i, texts in enumerate(import_cases()):
            with self.subTest(i=i):
                got = lua({'op': 'import', 'texts': texts})
                self.assertEqual(norm(got), norm(json.loads(json.dumps(list(ov_import.import_gl(texts))))))
        got = lua({'op': 'wglist', 'text': '10004_2079\n 10004_2077 \npeer_2081\nx_1\n10004_2079\n\n../a\n', 'texts': G.UCI})
        self.assertEqual(got['peers'], ['peer_2079', 'peer_2077', 'peer_2081'])
        self.assertEqual(got['paths'], ov_import.wg_list_paths(G.UCI))

    def app_root(self, d):
        conf, ram, root = (os.path.join(d, x) for x in ('c', 'r', 'root'))
        os.makedirs(conf)
        os.makedirs(ram)
        files = {'/etc/vpn_profiles.d/profile5841': DE_LIST, '/etc/vpn_profiles.d/profile4192': G.LISTS['anon_rule_4']}
        for p, t in files.items():
            os.makedirs(os.path.dirname(root + p), exist_ok=True)
            with open(root + p, 'w', encoding='utf-8', newline='\n') as f:
                f.write(t)
        return conf, ram, root

    def test_cmd_import_reads_the_wg_list_both_twins(self):
        got = []
        for twin in ('py', 'lua'):
            if twin == 'lua' and not LUA:
                continue
            with tempfile.TemporaryDirectory() as d:
                conf, ram, root = self.app_root(d)
                if twin == 'py':
                    app = ov_main.App(conf, ram, out=lambda l: None)
                    app.root = root
                    # a12-73: the openvpn caps probes answer like the Lua driver (ov_driver_f6b.lua: a management build)
                    app.ctx.run = lambda args, *a, **k: ((0, 'OpenVPN 2.5.1 x86_64-pc-linux-gnu', '') if args[0] == 'openvpn'
                                                         else (0, G.UCI[args[3]], '') if args[:3] == ['uci', '-q', 'show']
                                                         and args[3] in G.UCI else (1, '', ''))
                    self.assertEqual(app.cmd_import(), C('OWN-PLAN-READY'))
                else:
                    r = lua({'conf': conf, 'ram': ram, 'root': root, 'uci': G.UCI}, 'ov_driver_f6b.lua')
                    self.assertEqual(r['code'], C('OWN-PLAN-READY'))
                with open(os.path.join(conf, 'model.json'), encoding='utf-8') as f:
                    model = json.load(f)
                model = json.loads(json.dumps(model).replace(conf, '<conf>'))  # -73 indep: the lane list copies live under <conf>
                model.pop('store', None)
            self.assertEqual(len(self.tunnel(model, 'wgclient2')['servers']), 5)
            self.assertTrue(any(n['code'] == C('OWN-WG-GL-LIST') for n in model['notes']))
            got.append(norm(model))
        if len(got) == 2:
            self.assertEqual(got[0], got[1])


class Codes(unittest.TestCase):
    def test_codes_159_to_164_no_overlap(self):
        keys = {'VPN-OWN-159': 'OWN-WALK-DONE', 'VPN-OWN-160': 'OWN-OVPN-PROFILE-MIXED', 'VPN-OWN-161': 'OWN-LANE-MERGED',
                'VPN-OWN-162': 'OWN-GL-PARTIAL', 'VPN-OWN-163': 'OWN-RESTORE-STARTED', 'VPN-OWN-164': 'OWN-WG-GL-LIST'}
        for code, key in keys.items():
            self.assertEqual(C(key), code)
            self.assertEqual(ov_codes.CODES[code]['number'], '005-015-' + code[-3:])
        codes = [r[0] for r in ov_codes.ROWS]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual(len({r[1] for r in ov_codes.ROWS}), len(codes))
        self.assertEqual(codes, sorted(codes))


if __name__ == '__main__':
    unittest.main()
