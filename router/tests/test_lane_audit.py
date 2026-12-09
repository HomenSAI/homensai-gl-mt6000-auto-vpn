"""Lanes completeness audit (lane_audit.py / lua/lane_audit.lua), owner spec 12.11.2026.

The cases are shared with tests/lua/test_lane_audit.lua (lane_audit_cases.json): Python and Lua return the same
findings. The hand-written checks below restate the rules and do not rely on the expectations. The audit is
read only: it has no I/O."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import lane_audit as A  # noqa: E402
import lanes as L  # noqa: E402

CASES=json.loads((HERE/'lane_audit_cases.json').read_text(encoding='utf-8'))
LANES=json.loads((HERE/'lanes_cases.json').read_text(encoding='utf-8'))
LUA=shutil.which('lua5.1') or shutil.which('lua')


def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True)


def case(name):return next(c for c in CASES['audit'] if c['name'].startswith(name))


def run(name):
    c=case(name);return A.audit(c['view'],c['places'])


class SharedCases(unittest.TestCase):
    def test_enough_cases(self):
        self.assertGreaterEqual(len(CASES['audit']),14)
        self.assertEqual({f['code'] for c in CASES['audit'] for f in c['expect']},set(A.SEVERITY_OF))

    def test_country_of(self):
        for c in CASES['country_of']:self.assertEqual(A.country_of(c['endpoint'],c['places']),c['expect'],c['name'])

    def test_audit(self):
        for c in CASES['audit']:
            with self.subTest(c['name']):
                self.assertEqual(canonical(A.audit(c['view'],c['places'])),canonical(c['expect']))

    @unittest.skipUnless(LUA,'lua5.1 not installed')
    def test_lua_twin(self):
        result=subprocess.run([LUA,str(HERE/'lua/test_lane_audit.lua')],capture_output=True,text=True,timeout=120)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)


class HandChecked(unittest.TestCase):
    def test_bank_example(self):
        out=run("owner's bank example")
        self.assertEqual([(f['code'],f['severity'],f['country'],f['protocol']) for f in out],
                         [('LANE-COUNTRY-ONE-PROTOCOL','red','UA','openvpn')])
        self.assertIn('серверы Украины на OpenVPN',out[0]['fix_ru']);self.assertIn('лучше несколько',out[0]['fix_ru'])
        self.assertIn('Ukraine servers on OpenVPN',out[0]['fix_en']);self.assertEqual(out[0]['purpose'],'Банк')

    def test_codes_and_severity(self):
        got=lambda name:[(f['code'],f['severity']) for f in run(name)]  # noqa: E731
        self.assertEqual(got('complete lane'),[])
        self.assertEqual(got('different countries'),[('LANE-PROTOCOLS-DIFFERENT-COUNTRIES','red')])
        self.assertEqual(got('one protocol only'),[('LANE-SECOND-PROTOCOL-MISSING','red')])
        self.assertEqual(got('one server in a protocol'),[('LANE-NO-SPARE-SERVER','yellow')])

    def test_unknown_country_is_never_a_finding(self):
        lane={'lane_id':1,'purpose':None,'protocols':[{'protocol':'wireguard','servers':[{'endpoint':'a'},{'endpoint':'b'}]},
                                                      {'protocol':'openvpn','servers':[{'endpoint':'c'},{'endpoint':'d'}]}]}
        self.assertEqual(A.audit({'lanes':[lane]},{}),[])
        self.assertEqual(A.audit({'lanes':[lane]},{'a':'DE','b':'DE'}),[])  # the OpenVPN servers may be in Germany too

    def test_order(self):
        for c in CASES['audit']:
            keys=[(A.SEVERITY_RANK[f['severity']],f['lane'],f['code'],f['country'],f['protocol']) for f in c['expect']]
            self.assertEqual(keys,sorted(keys),c['name'])
        self.assertEqual([(f['severity'],f['lane']) for f in run('several lanes')],[('red',5841),('red',6001),('yellow',7001)])
        self.assertEqual([f['country'] for f in run('two countries only on WireGuard')],['NL','UA'])

    def test_every_finding_is_well_formed(self):
        for c in CASES['audit']:
            for f in c['expect']:
                self.assertEqual(sorted(f),sorted(A.KEYS),c['name'])
                self.assertEqual(f['severity'],A.SEVERITY_OF[f['code']],c['name'])
                self.assertIn(f['protocol'],A.PROTOCOLS,c['name'])
                self.assertRegex(f['country'],r'^([A-Z]{2})?$')
                self.assertIn('на '+A.PROTOCOL_NAME[f['protocol']],f['fix_ru'])
                self.assertIn('on '+A.PROTOCOL_NAME[f['protocol']],f['fix_en'])

    def test_junk_never_raises(self):
        junk=[None,5,'x',True,[],{},{'lanes':5},{'lanes':[None,5,{'lane_id':1,'protocols':7}]},
              {'lanes':[{'lane_id':1,'protocols':[{'protocol':'wireguard','servers':[{'endpoint':None},{'endpoint':[]}]}]}]},
              {'lanes':[{'lane_id':float('nan'),'protocols':[]}]},{'lanes':[{'lane_id':10**20}]},
              {'lanes':[{'lane_id':1,'protocols':[{'protocol':['x'],'servers':[{}]}]}]}]
        for view in junk:
            for places in (None,5,'x',['a'],{'x':5},{'a':['UA']}):
                self.assertIsInstance(A.audit(view,places),list)
        self.assertEqual(A.country_of({'a':1},{}),'')

    def test_reads_the_real_lanes_view(self):
        c=next(c for c in LANES['view'] if c['name'].startswith('standard pair only'))
        view=L.view(c['picked'],c['settings'],c['status'],c['now'])
        hosts={'de1550.nordvpn.com':'DE','berlin.de.wg.nordhold.net':'DE','185.1.1.16':'DE','185.1.1.11':'DE','185.1.1.20':'DE'}
        self.assertEqual(A.audit(view,hosts),[])
        split={**hosts,'185.1.1.16':'PL','185.1.1.11':'PL','185.1.1.20':'PL'}
        self.assertEqual([(f['lane'],f['code'],f['country'],f['protocol']) for f in A.audit(view,split)],
                         [(5841,'LANE-PROTOCOLS-DIFFERENT-COUNTRIES','DE','openvpn')])


class NoWrites(unittest.TestCase):
    def test_no_io(self):
        py=(LIB/'lane_audit.py').read_text(encoding='utf-8');lua=(LIB/'lua/lane_audit.lua').read_text(encoding='utf-8')
        import io as _io,tokenize
        names={tok.string for tok in tokenize.generate_tokens(_io.StringIO(py).readline) if tok.type==tokenize.NAME}
        for word in ('open','subprocess','os','uci','write','exec','socket','system','popen'):
            self.assertNotIn(word,names,word)
        self.assertEqual(re.findall(r'(?m)^import (\w+)',py),['re'])
        code_lua='\n'.join(line.split('--')[0] for line in lua.split('\n'))
        for word in ('io.','os.','uci','write','exec','popen'):
            self.assertNotIn(word,code_lua,word)
        self.assertEqual(re.findall(r"require\('([a-z_]+)'\)",lua),['canon','errdb'])  # a12-54: errdb.code_line (read-only table, pcall) names the code in the message

    def test_country_names_twin(self):
        lua=(LIB/'lua/lane_audit.lua').read_text(encoding='utf-8')
        lua=lua[lua.index('M.COUNTRIES={'):]
        lua=lua[:lua.index('}}')+2]  # only the country table (M.PROTOCOLS also has two quoted strings)
        rows={k:(ru,en) for k,ru,en in re.findall(r"([A-Z]{2})=\{'([^']*)','([^']*)'\}",lua)}
        self.assertEqual(rows,A.COUNTRIES)


if __name__=='__main__':
    unittest.main()
