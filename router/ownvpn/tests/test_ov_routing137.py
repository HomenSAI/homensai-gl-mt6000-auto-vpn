# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-137 stage 1: routing and kill-switch safety (independent audit 12.12). Each class reproduces the original failure and checks the fix in
the Python reference; the Lua twin (ov_driver_routing137.lua) must give the same answers.
  C1  routing_missing saw only rules + blackholes: rule + blackhole there, the working route `default dev ovwN` of table 5201 gone (or a
      contradicting route on another device) -> nothing to repair, the LAN sat in the blackhole. Now 'route:<table>' (only for a device
      that exists: a link of the read or an alive OpenVPN device), the plan puts the route back / removes the contradicting one.
  C2  an EMPTY `table inet homensai_ov { }` counted as our table -> guard ok, status green. Now ov_kernel.nft_guard (forward hook + the
      drops hv_ov_leak / hv_ov_out / hv_ov_leak6): observed nft_broken -> tick_guard repairs, status_guard nft false, the RO guard rearms.
  C3  owner decision 13.12 («мне нужно чтобы инет был всегда»): a table that moves from a working route to desired holes KEEPS its
      route on one of our tunnels (ovwN / ovoN) - still through the VPN, no leak, the LAN stays online while the new carrier comes up; the
      kernel drops it with the device. Only a route on a device that is not ours is removed, AFTER the blackhole is in (no step leaves a
      ruled table without its blackhole - emulator check after every step), and only such a route is reported by routing_missing.
  C6  any rule in 5200..5299 was ours and deleted (`priority 5221 iif guest lookup 100`). Now ownership by the full rule shape and the
      module's tables; a foreign rule is never deleted and is said once per change (VPN-OWN-711).
  C7  a foreign rule with an unsupported selector (`from 10.0.0.0/8 lookup 5220`) crashed the plan (Lua: nil concat, Python: KeyError
      'mark'). Now it is classified foreign and kept out of the plan.
  C13 an unread rule list makes routing_killswitch add the pair rule blind; the copy stayed for ever (both counted as correct), and a rule
      of another table at the same priority/device counted as ours. Now the table is compared and the plan removes the extra copy."""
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
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_emu  # noqa: E402
import ov_exec  # noqa: E402
import ov_kernel  # noqa: E402
import ov_main  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402
import test_ov_core as core  # noqa: E402
import test_ov_srv as srv  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code
CODE = re.compile(r'VPN-OWN-\d+')
FULL = (HERE / 'fixtures' / 'nft_list_full.txt').read_text(encoding='utf-8')
IPT = (HERE / 'fixtures' / 'nft_list_ipt.txt').read_text(encoding='utf-8')
EMPTY = 'table inet homensai_ov {\n}\n'


def model():
    """A WireGuard pair (t1 ovw1, table 5201, prio 5290) and a WireGuard lane (t2 ovw2, table 5202, prio 5212); fictitious data only."""
    m = srv.base()
    m.pop('openvpn')
    m['channels'][0]['members'] = ['t1']
    m['channels'][1]['members'] = ['t2']
    return m


def desired(only=None):
    return ov_model.desired(model(), only, {'dns': 5358, 'local': [], 'conntrack': True})


def rules_json(rules):
    """ov_plan rule dicts -> the `ip -j -4 rule show` text (iproute2 5.x shapes)."""
    out = []
    for r in rules:
        x = {'priority': r['prio'], 'src': 'all', 'table': str(r['table'])}
        if r.get('iif'):
            x['iif'] = r['iif']
            if r.get('suppress') is not None:
                x['suppress_prefixlen'] = r['suppress']
        else:
            x['fwmark'], x['fwmask'] = hex(int(r['mark'], 16)), hex(int(r['mask'], 16))
        out.append(x)
    return out


FOREIGN_GUEST = {'priority': 5221, 'src': 'all', 'iif': 'guest', 'table': '100'}           # C6: GL / another package
FOREIGN_FROM = {'priority': 5220, 'src': '10.0.0.0', 'srclen': 8, 'table': '5220'}       # C7: unsupported selector
FOREIGN_NOT = {'priority': 5290, 'src': 'all', 'not': None, 'iif': 'br-lan', 'table': '5201'}  # an inverted rule is never «ours»


def py_steps(plan):
    return [[s['phase'], ' '.join(s['argv']) if s['kind'] == 'cmd' else 'wait %s' % s.get('wait'), s.get('undo') is not None,
             ','.join(str(x) for x in s.get('ok_rc') or [])] for s in plan['steps']]


def norm(v):
    """JSON round trip; cjson writes an empty table as {}; a None value is an absent key in Lua."""
    if isinstance(v, dict):
        if not v:
            return []
        return {k: norm(x) for k, x in v.items() if x is not None}
    if isinstance(v, list):
        return [norm(x) for x in v]
    return v


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_routing137.lua'), str(PKG / 'lua')], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def emu_obs(k):
    """The emulator's kernel in the observed form, its rules as the kernel reader gives them (dicts)."""
    rules = []
    for prio, spec in k.rules:
        t = spec[spec.index('lookup') + 1]
        r = {'prio': prio, 'table': int(t) if t.isdigit() else t}
        if spec[0] == 'iif':
            r['iif'] = spec[1]
            if 'suppress_prefixlength' in spec:
                r['suppress'] = int(spec[-1])
        else:
            r['mark'], r['mask'] = spec[1].split('/')
        rules.append(r)
    return dict(k.observed(), rules=rules)


def emulate(d, o):
    """The plan of d against o on the kernel emulator: the safety invariants after EVERY step; -> the emulator."""
    k = ov_emu.Kernel.from_observed(o)
    plan = ov_plan.build(d, o)
    for s in plan['steps']:
        core._run_step(k, plan, s)
        bad = k.check()
        if bad:
            raise AssertionError('%s after %s' % (bad, s.get('argv')))
    return k


# C1 ----------------------------------------------------------------------------------------------------------------------------------
def c1_pairs():
    d = desired()
    o = ov_plan.after(d)
    gone = dict(o, routes=[r for r in o['routes'] if r['table'] != 5201])
    contra = dict(o, routes=o['routes'] + [{'table': 5201, 'dev': 'ovw2'}])
    other = dict(o, routes=[{'table': 5201, 'dev': 'ovw2'} if r['table'] == 5201 else r for r in o['routes']])
    nolink = dict(gone, links=[x for x in o['links'] if x['dev'] != 'ovw1'])
    dov = copy.deepcopy(d)
    dov['routes'][0]['dev'] = 'ovo1'  # an OpenVPN carrier: no link in the read, alive by the executor's check
    hole = ov_exec.closed(d)          # every table blackhole-only (C3): only a route on a device that is not ours is reported
    return [('all-there', d, o, None, []), ('route-gone', d, gone, None, ['route:5201']),
            ('contradicting', d, contra, None, ['route:5201']), ('other-device', d, other, None, ['route:5201']),
            ('device-gone', d, nolink, None, []),
            ('ovpn-dead', dov, dict(o, routes=[r for r in o['routes'] if r['table'] != 5201]), None, []),
            ('ovpn-alive', dov, dict(o, routes=[r for r in o['routes'] if r['table'] != 5201]), ['ovo1'], ['route:5201']),
            ('ovpn-alive-there', dov, dict(o, routes=[{'table': 5201, 'dev': 'ovo1'} if r['table'] == 5201 else r for r in o['routes']]),
             ['ovo1'], []),
            # C3 (owner 13.12): a route on our tunnel (ovwN / ovoN) stays in a blackhole-only table and is not reported
            ('holes-with-route', hole, o, None, []),
            ('holes-clean', hole, dict(o, routes=[]), None, []),
            ('holes-ovpn-route', hole, dict(o, routes=[{'table': 5201, 'dev': 'ovo1'}]), ['ovo1'], []),
            ('holes-foreign-route', hole, dict(o, routes=[{'table': 5201, 'dev': 'ovo1'}, {'table': 5202, 'dev': 'eth9'}]), None,
             ['route:5202']),
            ('rules-and-route', d, dict(gone, rules=[]), None, ['route:5201', 'rule:5200', 'rule:5212', 'rule:5290'])]


class C1RouteMissing(unittest.TestCase):
    def test_python(self):
        for name, d, o, live, want in c1_pairs():
            self.assertEqual(ov_plan.routing_missing(d, o, live), want, name)

    def test_the_plan_puts_the_route_back(self):
        d = desired()
        _n, _d, gone, _l, _w = c1_pairs()[1]
        k = emulate(d, gone)
        self.assertEqual(k.routes.get(5201), 'ovw1')
        self.assertEqual(ov_plan.routing_missing(d, emu_obs(k)), [])  # the re-read after the repair: nothing left

    def test_a_contradicting_route_is_removed(self):
        d = desired()
        contra = c1_pairs()[2][2]
        steps = py_steps(ov_plan.build(d, contra))
        self.assertIn(['cleanup', 'ip route del default dev ovw2 table 5201', False, '0,2'], steps)
        self.assertFalse([s for s in steps if s[1].startswith('ip route replace default dev') and 'table 5201' in s[1]], steps)
        # the only route of the table on another device is moved in place by `replace` - never deleted afterwards
        other = c1_pairs()[3][2]
        steps = py_steps(ov_plan.build(d, other))
        self.assertIn('ip route replace default dev ovw1 table 5201 proto 199', [s[1] for s in steps])
        self.assertFalse([s for s in steps if s[1].startswith('ip route del default')], steps)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        pairs = [[d, o, live] for _n, d, o, live, _w in c1_pairs()]
        self.assertEqual(run_lua({'op': 'missing', 'pairs': pairs}), [' '.join(ov_plan.routing_missing(*p)) for p in pairs])


# C2 ----------------------------------------------------------------------------------------------------------------------------------
def c2_texts():
    no_out = '\n'.join(l for l in FULL.split('\n') if 'hv_ov_out' not in l)
    no_hook = '\n'.join(l for l in FULL.split('\n') if 'hook forward' not in l)
    no_leak = '\n'.join(l for l in FULL.split('\n') if '"hv_ov_leak"' not in l)
    no_fwd = FULL.replace('chain forward {', 'chain forward2 {')
    return [('full', FULL, True), ('ipt', IPT, True), ('empty', EMPTY, False), ('no-out', no_out, False), ('no-hook', no_hook, False),
            ('no-leak', no_leak, False), ('no-forward', no_fwd, False), ('json', '{"nftables": []}', None), ('none', None, None),
            ('other-table', 'table inet fw4 {\n}\n', None)]


RAW_BASE = {'wg': '', 'addr': '[]', 'routes': '[]'}


class C2NftGuard(unittest.TestCase):
    def test_python(self):
        for name, text, want in c2_texts():
            self.assertIs(ov_kernel.nft_guard(text), want, name)

    def test_observe_marks_the_empty_table(self):
        m = model()
        rules = json.dumps(rules_json(desired()['rules']))
        o = ov_kernel.observe(dict(RAW_BASE, rules=rules, nft=EMPTY), m)['observed']
        self.assertTrue(o['nft_present'])
        self.assertIs(o.get('nft_broken'), True)
        o = ov_kernel.observe(dict(RAW_BASE, rules=rules, nft=FULL), m)['observed']
        self.assertNotIn('nft_broken', o)  # a whole table: the observed form is unchanged
        g = ov_main.status_guard({'observed': {'nft_present': True, 'nft_broken': True}}, 'nft')
        self.assertEqual(g, {'nft': False, 'ipt': None, 'ok': False})
        self.assertEqual(ov_main.status_guard({'observed': {'nft_present': True}}, 'nft'), {'nft': True, 'ipt': None, 'ok': True})

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        texts = [t for _n, t, _w in c2_texts() if t is not None]
        want = ['nil' if w is None else str(w).lower() for _n, t, w in c2_texts() if t is not None]
        self.assertEqual(run_lua({'op': 'guard', 'texts': texts}), want)
        with tempfile.TemporaryDirectory() as dd:
            reads = [{'observed': {'nft_present': True, 'nft_broken': True}}, {'observed': {'nft_present': True}}]
            lua = run_lua({'op': 'status_guard', 'conf': dd, 'ram': dd, 'reads': reads})
            self.assertEqual(norm(lua), norm([ov_main.status_guard(k, 'nft') for k in reads]))


# C3 ----------------------------------------------------------------------------------------------------------------------------------
def c3_plans():
    full, down = desired(), desired(['c1'])  # down: the lane table 5202 keeps only its blackhole
    a_full = ov_plan.after(full)
    no_hole = dict(a_full, blackholes=[t for t in a_full['blackholes'] if t != 5202])
    return [('down', down, a_full), ('down-no-blackhole', down, no_hole), ('closed', ov_exec.closed(full), a_full)]


class C3HoleKeepsOurRoute(unittest.TestCase):
    def test_python(self):
        for name, d, o in c3_plans():
            argv = [s[1] for s in py_steps(ov_plan.build(d, o))]
            self.assertNotIn('ip route del default dev ovw2 table 5202', argv, name)  # kept: through the VPN, the LAN stays online
            k = emulate(d, o)  # k.check(): never a ruled table without its blackhole, after every step
            self.assertIn(5202, k.blackholes, name)
            self.assertEqual(k.routes.get(5202), 'ovw2' if 'ovw2' in k.links else None, name)  # the kernel drops it with the device
            self.assertEqual(ov_plan.routing_missing(d, emu_obs(k)), [], name)

    def test_only_a_route_on_a_device_not_ours_is_removed(self):
        d = desired()
        o = dict(ov_plan.after(d), routes=[{'table': 5201, 'dev': 'ovo1'}, {'table': 5202, 'dev': 'eth9'}])
        argv = [s[1] for s in py_steps(ov_plan.build(ov_exec.closed(d), o))]
        self.assertNotIn('ip route del default dev ovo1 table 5201', argv)
        self.assertIn('ip route del default dev eth9 table 5202', argv)
        hole = 'ip route replace blackhole default metric 65535 table 5202 proto 199'
        if hole in argv:
            self.assertLess(argv.index(hole), argv.index('ip route del default dev eth9 table 5202'))  # the blackhole first
        o2 = dict(o, routes=[{'table': 5201, 'dev': 'ovo1'}, {'table': 5202, 'dev': 'ovw2'}])
        argv = [s[1] for s in py_steps(ov_plan.build(ov_exec.closed(d), o2))]
        self.assertFalse([a for a in argv if a.startswith('ip route del default dev')], argv)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        d = desired()
        a = ov_plan.after(d)
        extra = [[ov_exec.closed(d), dict(a, routes=r), False]
                 for r in ([{'table': 5201, 'dev': 'ovo1'}, {'table': 5202, 'dev': 'ovw2'}],
                           [{'table': 5201, 'dev': 'ovo1'}, {'table': 5202, 'dev': 'eth9'}],
                           [{'table': 5201, 'dev': 'ovw11'}, {'table': 5202, 'dev': 'ovo12'}])]
        plans = [[d, o, False] for _n, d, o in c3_plans()] + extra
        self.assertEqual(run_lua({'op': 'build', 'plans': plans}), [py_steps(ov_plan.build(d, o)) for d, o, _f in plans])


# C6 / C7 -----------------------------------------------------------------------------------------------------------------------------
MARKS = ['0x00020000']
# the real `ip -j -4 rule show` of iproute2 5.9 (lab image homensai-ownvpn-lab:local and :gl411, own network namespace, 12.12.2026)
LAB_RULES = ('[{"priority":0,"src":"all","table":"local"},{"priority":5200,"src":"all","iif":"br-lan","table":"main","suppress_prefixlen":0},'
             '{"priority":5212,"src":"all","fwmark":"0x20000","fwmask":"0xff0000","table":"5202"},{"priority":5220,"src":"10.0.0.0",'
             '"srclen":8,"table":"5220"},{"priority":5221,"src":"all","iif":"guest","table":"100"},{"priority":5290,"src":"all",'
             '"iif":"br-lan","table":"5201"},{"priority":5291,"src":"all","iif":"ghost","iif_detached":null,"table":"5201"},'
             '{"priority":32766,"src":"all","table":"main"},{"priority":32767,"src":"all","table":"default"}]')


def c67_texts():
    ours = rules_json(desired()['rules'])
    return [json.dumps(ours), json.dumps(ours + [FOREIGN_GUEST]), json.dumps(ours + [FOREIGN_FROM]), json.dumps(ours + [FOREIGN_NOT]),
            json.dumps([FOREIGN_FROM, FOREIGN_GUEST, {'priority': 5230, 'src': 'all', 'action': 'blackhole'},
                        {'priority': 5231, 'src': 'all', 'iif': 'br-lan', 'fwmark': '0x20000', 'table': '5231'},
                        {'priority': 5232, 'src': 'all', 'iif': 'br-lan', 'table': 'main'},
                        {'priority': 5233, 'src': 'all', 'fwmark': 'zz', 'table': '5233'},
                        {'priority': 100, 'src': '10.0.0.0', 'srclen': 8, 'table': '100'}]),
            '[]', 'not json', LAB_RULES]


class C67ForeignRules(unittest.TestCase):
    def test_python_split(self):
        ours = desired()['rules']
        texts = c67_texts()
        self.assertEqual(ov_kernel.split_rules(texts[0], MARKS), (sorted(ours, key=ov_kernel._rule_key), []))
        _o, f = ov_kernel.split_rules(texts[1], MARKS)
        self.assertEqual(f, [{'prio': 5221, 'table': '100', 'keys': 'iif,priority,src,table'}])
        _o, f = ov_kernel.split_rules(texts[2], MARKS)
        self.assertEqual(f, [{'prio': 5220, 'table': '5220', 'keys': 'priority,src,srclen,table'}])
        o, f = ov_kernel.split_rules(texts[3], MARKS)
        self.assertEqual(len(o), len(ours))  # the inverted copy of the pair rule is NOT the pair rule
        self.assertEqual([x['keys'] for x in f], ['iif,not,priority,src,table'])
        o, f = ov_kernel.split_rules(texts[4], MARKS)
        self.assertEqual(o, [])
        self.assertEqual([x['prio'] for x in f], [5220, 5221, 5230, 5231, 5232, 5233])
        self.assertIsNone(ov_kernel.split_rules(texts[6], MARKS))
        o, f = ov_kernel.split_rules(LAB_RULES, MARKS)  # the real kernel print: ours (a detached device too) and the two foreign
        self.assertEqual([(x['prio'], x['table']) for x in o], [(5200, 'main'), (5212, 5202), (5290, 5201), (5291, 5201)])
        self.assertEqual([(x['prio'], x['table']) for x in f], [(5220, '5220'), (5221, '100')])
        for t in texts:  # parse_rules = the first list (C7: never a KeyError)
            s = ov_kernel.split_rules(t, MARKS)
            self.assertEqual(ov_kernel.parse_rules(t, MARKS), None if s is None else s[0])

    def test_foreign_rule_is_never_deleted_and_never_crashes_the_plan(self):
        d = desired()
        m = model()
        for t in c67_texts()[1:4]:
            k = ov_kernel.observe(dict(RAW_BASE, rules=t, nft=FULL), m)
            self.assertTrue(k['foreign_rules'])
            plan = ov_plan.build(d, dict(ov_plan.after(d), rules=k['observed']['rules']))  # C7: the old code raised KeyError 'mark'
            self.assertFalse([s for s in plan['steps'] if s['kind'] == 'cmd' and s['argv'][:3] == ['ip', 'rule', 'del']], t)
            self.assertFalse([s for s in plan['steps'] if s['kind'] == 'cmd' and s['argv'][:3] == ['ip', 'rule', 'add']], t)
        k = ov_kernel.observe(dict(RAW_BASE, rules=c67_texts()[0], nft=FULL), m)
        self.assertNotIn('foreign_rules', k)  # nothing foreign: the read result is unchanged

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        texts = c67_texts()
        lua = run_lua({'op': 'split', 'texts': texts, 'marks': MARKS})
        py = []
        for t in texts:
            s = ov_kernel.split_rules(t, MARKS)
            py.append({'ours': s[0] if s else False, 'foreign': s[1] if s else False})
        self.assertEqual(norm(lua), norm(py))
        m = model()
        raws = [dict(RAW_BASE, rules=t, nft=FULL) for t in texts[:5]]
        lua = run_lua({'op': 'observe', 'raws': raws, 'model': m})
        py = []
        for raw in raws:
            r = ov_kernel.observe(raw, m)
            o = r['observed']
            py.append({'code': r['code'], 'rules': o['rules'], 'foreign_rules': r.get('foreign_rules') or False,
                       'nft_present': o['nft_present'], 'nft_broken': o.get('nft_broken') or False})
        self.assertEqual(norm(lua), norm(py))


# C13 ---------------------------------------------------------------------------------------------------------------------------------
class C13DuplicateRules(unittest.TestCase):
    def reads(self):
        pair = {'priority': 5290, 'src': 'all', 'iif': 'br-lan', 'table': '5201'}
        return [[1, ''], [0, json.dumps([pair])], [0, json.dumps([dict(pair, table='5299')])], [0, json.dumps([dict(pair, table='100')])]]

    def py_killswitch(self, rc, out):
        calls = []

        class Ctx:
            def run(self, argv, stdin=None):
                if argv[:2] == ['ip', '-j']:
                    return rc, out, ''
                calls.append(' '.join(argv))
                return 0, '', ''
        return {'ok': ov_exec.routing_killswitch(Ctx(), model()), 'calls': calls}

    def test_python_killswitch(self):
        add = 'ip rule add priority 5290 iif br-lan lookup 5201'
        got = [self.py_killswitch(rc, out) for rc, out in self.reads()]
        self.assertIn(add, got[0]['calls'])      # unread: blind add (fail closed)
        self.assertNotIn(add, got[1]['calls'])   # there: never a copy
        self.assertIn(add, got[2]['calls'])      # C13: a rule of ANOTHER table at the same priority/device is not the pair rule
        self.assertIn(add, got[3]['calls'])      # a foreign table (C6) neither

    def test_the_plan_removes_the_copy(self):
        d = desired()
        o = ov_plan.after(d)
        pair = next(r for r in d['rules'] if r.get('iif') == 'br-lan' and r['table'] == 5201)
        dup = dict(o, rules=o['rules'] + [dict(pair)])
        steps = py_steps(ov_plan.build(d, dup))
        self.assertEqual(steps, [['cleanup', 'ip rule del priority 5290 iif br-lan lookup 5201', False, '']])
        # read back through the kernel parser (the copy listed twice), then the emulator: one rule left, nothing else touched
        rules = ov_kernel.parse_rules(json.dumps(rules_json(dup['rules'])), MARKS)
        self.assertEqual(sum(1 for r in rules if r == pair), 2)
        k = emulate(d, dict(o, rules=rules))
        self.assertEqual(sorted(k.rules), sorted(ov_emu.Kernel.from_observed(o).rules))  # exactly the applied set, one instance each

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        lua = run_lua({'op': 'killswitch', 'model': model(), 'reads': self.reads()})
        self.assertEqual(norm(lua), norm([self.py_killswitch(rc, out) for rc, out in self.reads()]))
        d = desired()
        o = ov_plan.after(d)
        pair = next(r for r in d['rules'] if r.get('iif') == 'br-lan' and r['table'] == 5201)
        plans = [[d, dict(o, rules=o['rules'] + [dict(pair)]), False], [d, dict(o, rules=o['rules'] + [dict(pair), dict(pair)]), False]]
        self.assertEqual(run_lua({'op': 'build', 'plans': plans}), [py_steps(ov_plan.build(a, b)) for a, b, _f in plans])


# the tick: tick_guard (C1 C2) and the foreign rule note (C6) ------------------------------------------------------------------------
class Steer(Exception):
    pass


def py_tick(case):
    ev = []
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: ev.append('say:' + ((CODE.search(line or '') or [''])[0])))
    app.root = ''
    def run(argv, *a, **k):  # a13-137 R2-1: the guard's own `ip route del` of a foreign route is an event
        if list(argv[:3]) == ['ip', 'route', 'del']:
            ev.append('run:' + ' '.join(argv))
        return (0, '', '')
    app.ctx.run = run
    app.killswitch_rearm = lambda *a: ev.append('rearm!' if a and a[0] is True else 'rearm')  # R11: '!' = rebuilt
    app.ctx.sleep = lambda s: None
    app.mode = lambda: 'on'
    app.mode_allowed = lambda: {'ok': True, 'bad': False}
    app.model = lambda: copy.deepcopy(case['model'])
    app.own_sync = lambda m: None
    app.own_purge = lambda m: m
    app.fw_backend = lambda: 'nft'
    app.committed = lambda: copy.deepcopy(case.get('committed'))
    app.want = lambda m, only=None: copy.deepcopy(case.get('committed') or {})
    app.settings_changed = lambda m: False
    app.killswitch_routes = lambda m: ev.append('killswitch')
    app.converge = lambda m, d, kind='apply', *a, **k: (ev.append('converge:' + kind), {'phase': 'COMMITTED', 'code': None})[1]
    app._ovcheck = copy.deepcopy(case.get('ovcheck') or {})

    forced = []

    def lanes_sync(*_a, **_k):
        forced.append(bool(_k.get('force')))  # R13: the forced lane refill (py only: case 'probe_force')
        raise Steer()
    app.lanes_sync = lanes_sync
    out = []
    for t in case['ticks']:
        if t.get('refill'):
            app._lanes_refill = True
        reads = list(t['kernel'])

        def kernel(_m, reads=reads):
            ev.append('kernel')
            r = copy.deepcopy(reads.pop(0) if len(reads) > 1 else reads[0])
            return {'code': C('OWN-PLAN-NOOP'), 'observed': r['observed'], 'foreign_rules': r.get('foreign_rules'),
                    'foreign_routes': r.get('foreign_routes'), 'handshakes': {}}
        app.kernel = kernel
        app.tick_gate = lambda now: None
        app._frozen = False
        del ev[:]
        try:
            ret = app.cmd_tick()
        except Steer:
            ret = 'steer'
        out.append(dict({'ret': ret, 'ev': list(ev)}, **({'force': forced[-1] if forced else None} if case.get('probe_force') else {})))
    return out


def tick_case(dd):
    d = desired()
    good = dict(ov_plan.after(d), nft_present=True)
    gone = dict(good, routes=[r for r in good['routes'] if r['table'] != 5201])
    broken = dict(good, nft_broken=True)
    f1 = [{'prio': 5221, 'table': '100', 'keys': 'iif,priority,src,table'}]
    f2 = f1 + [{'prio': 5220, 'table': '5220', 'keys': 'priority,src,srclen,table'}]
    conf, ram = os.path.join(dd, 'conf'), os.path.join(dd, 'ram')
    os.makedirs(conf, exist_ok=True)
    os.makedirs(ram, exist_ok=True)
    return {'conf': conf, 'ram': ram, 'model': model(), 'committed': d, 'ticks': [
        {'kernel': [{'observed': good}]},                                       # all there: nothing
        {'kernel': [{'observed': gone}, {'observed': good}]},                   # C1: the working route gone -> repair, said ok
        {'kernel': [{'observed': broken}, {'observed': good}]},                 # C2: an empty / broken table -> the kill switch repair
        {'kernel': [{'observed': good, 'foreign_rules': f1}]},                  # C6: said once
        {'kernel': [{'observed': good, 'foreign_rules': f1}]},                  # the same: not again
        {'kernel': [{'observed': good, 'foreign_rules': f2}]},                  # changed: said
        {'kernel': [{'observed': good}]},                                       # gone: nothing said, the next one is said again
        {'kernel': [{'observed': good, 'foreign_rules': f1}]},
        {'kernel': [{'observed': broken}]}]}                                    # R11: still broken after converge -> rearm REBUILT


class TickGuard(unittest.TestCase):
    def test_python(self):
        with tempfile.TemporaryDirectory() as dd:
            r = py_tick(tick_case(dd))
        rep = ['kernel', 'killswitch', 'converge:repair', 'kernel', 'say:' + C('OWN-ROUTING-REPAIRED')]
        foreign = ['kernel', 'say:' + C('OWN-RULE-FOREIGN')]
        self.assertEqual([t['ev'] for t in r], [['kernel'], rep, ['kernel', 'say:' + C('OWN-BOOT-KILLSWITCH'), 'killswitch',
                                                                     'converge:repair', 'kernel'],
                                                 foreign, ['kernel'], foreign, ['kernel'], foreign,
                                                 # R11 (Codex 6.3 r11 CRITICAL): converge did not repair -> the table REBUILT ('!')
                                                 ['kernel', 'say:' + C('OWN-BOOT-KILLSWITCH'), 'killswitch', 'converge:repair', 'kernel',
                                                  'rearm!', 'kernel', 'say:' + C('OWN-BOOT-KILLSWITCH')]])
        self.assertEqual(C('OWN-RULE-FOREIGN'), 'VPN-OWN-711')

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        with tempfile.TemporaryDirectory() as dd:
            py = py_tick(tick_case(dd))
        with tempfile.TemporaryDirectory() as dd:
            lua = run_lua(dict(tick_case(dd), op='tick'))
        self.assertEqual(norm(lua), norm(py))


if __name__ == '__main__':
    unittest.main()
