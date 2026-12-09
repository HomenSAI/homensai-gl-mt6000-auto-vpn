# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""R31 lanes on plain Linux/OpenWrt: the pure lane model plain_lanes.py (twin lua/plain_lanes.lua, shared cases
plain_lanes_cases.json replayed by tests/lua/test_plain_lanes.lua). Developed and verified only in emulation."""
import copy
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB));sys.path.insert(0,str(HERE))
import plain_lanes as PL  # noqa: E402
import gen_plain_lanes_cases as G  # noqa: E402

CASES=json.loads((HERE/'plain_lanes_cases.json').read_text(encoding='utf-8'))
LUA=shutil.which('lua5.1') or shutil.which('lua')


def by_name(name):
    return next(c['expect'] for c in CASES['cases'] if c['name']==name)


def build(lanes,ctx=None):
    return PL.build(copy.deepcopy(lanes),copy.deepcopy(G.SERVERS),copy.deepcopy(G.CTX if ctx is None else ctx))


class Shared(unittest.TestCase):
    def test_file_current(self):
        self.assertEqual((HERE/'plain_lanes_cases.json').read_text(encoding='utf-8'),G.text(),'run python3 router/tests/gen_plain_lanes_cases.py')

    def test_replay_python(self):
        for c in CASES['cases']:
            mdl=CASES['models'][c['model']] if c['model'] else None
            self.assertEqual(G.run(PL,c['fn'],c['args'],mdl),c['expect'],c['name'])

    @unittest.skipUnless(LUA,'lua not installed')
    def test_lua_twin(self):
        out=subprocess.run([LUA,str(HERE/'lua/test_plain_lanes.lua')],cwd=str(HERE.parent.parent),stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT,universal_newlines=True)
        self.assertEqual(out.returncode,0,out.stdout)


class Safety(unittest.TestCase):
    def test_review_fixes(self):
        # part D: an 'all'/'vlan' lane interface outside lan_ifs would miss the DoH/DoT drops, the DNS redirect and the
        # mark clear; part E: a WAN device in lan_ifs or as a lane tunnel would be exempt from every drop
        self.assertEqual(by_name('build refused: vlan iface outside lan_ifs (part D fix)')[1]['part'],'selector.ifaces')
        self.assertEqual(by_name('build refused ctx: lan_ifs holds a WAN device (part E)')[1]['part'],'lan_ifs')
        self.assertEqual(by_name('build refused: tunnel device is the WAN (part E)')[1]['part'],'chain')
        self.assertEqual(by_name('build refused: tunnel device is a LAN bridge (part E)')[1]['part'],'chain')
        self.assertEqual(by_name('build refused: domain lane without accept_residual (part E)')[1],
                         {'code':'PLAIN-DOH-BESTEFFORT','lane':'L1','part':'accept_residual'})

    def test_refusals_never_carry_values(self):
        for c in CASES['cases']:
            if c['fn']=='build' and c['expect'][1] is not None:
                err=c['expect'][1]
                self.assertEqual(sorted(err),['code','lane','part'],c['name'])
                for secret in ('10.9.0','aa:bb','eth1','wlan9','dns.google','192.168'):
                    self.assertNotIn(secret,json.dumps(err),c['name'])

    def test_domain_sets_never_expire(self):
        m,err=build([G.DEST]);self.assertIsNone(err)
        sets={s['name']:s for s in PL.lane_sets(m['lanes'][0])}
        for name in ('L3_dst4_dom','L3_dst6_dom'):
            self.assertEqual((sets[name]['flags'],sets[name]['dyn'],sets[name]['elems']),('',True,[]),name)

    def test_marks_disjoint(self):
        lanes=[PL.lane_mark(n) for n in range(1,33)];chans=[PL.chan_mark(k) for k in range(1,128)]
        self.assertTrue(PL.alloc_ok(lanes,chans))
        for m in lanes+chans:self.assertEqual(m&0x8000ffff,0)
        self.assertEqual(int(PL.KEEP_HEX,16),0xffffffff^(PL.LANE_MASK|PL.CHAN_MASK))

    def test_default_off_and_standard_unchanged(self):
        # nothing in this module reads or writes the router: pure functions only (the GL path never imports it)
        src=(LIB/'plain_lanes.py').read_text(encoding='utf-8')
        for word in ('import os','import subprocess','open(','socket'):self.assertNotIn(word,src)
        self.assertIn('verified only in emulation',src)

    def test_route_steps_never_write_a_default_route(self):
        m,_=build([G.ALL])
        steps=PL.route_steps(m['lanes'][0])
        self.assertFalse([s for s in steps if 'network.hs_L1_default' in ' '.join(s)])
        self.assertIn(['uci','set','network.hs_L1_bh4.type=blackhole'],steps)


if __name__=='__main__':
    unittest.main()
