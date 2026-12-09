"""External causes, groups B / G / F (ext_isp.py, ext_devices.py, ext_sites.py): the shared cases of ext_g1_cases.json (the
same as lua/test_ext_g1.lua), the generator is fresh, the codes are in vendor/errors with RU/EN titles equal to the module
titles, the state stays bounded under a long stream of passes, findings carry no floats, the contract names exist."""
import importlib
import json
from pathlib import Path
import sys
import unittest

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB));sys.path.insert(0,str(HERE))
import gen_ext_g1_cases as gen  # noqa: E402

CASES=json.loads((HERE/'ext_g1_cases.json').read_text(encoding='utf8'))
MODULES={n:importlib.import_module('ext_'+n) for n in ('isp','devices','sites')}
DB=json.loads((HERE.parent.parent/'vendor/errors/errors.VPN.json').read_text(encoding='utf8'))


class SharedCases(unittest.TestCase):
    def test_fresh(self):
        self.assertEqual(gen.text(),(HERE/'ext_g1_cases.json').read_text(encoding='utf8'),'run gen_ext_g1_cases.py')

    def test_cases(self):
        for c in CASES['cases']:
            with self.subTest(c['name']):
                mod=MODULES[c['module']];state=mod.new_state()
                for e in c['events']:mod.observe(state,e)
                got=mod.detect(state,c['now'])
                self.assertEqual([[f['code'],f['confidence']] for f in got],c['expect'])
                self.assertEqual(json.loads(json.dumps(got)),c['findings'])

    def test_negatives_present(self):
        names={c['name'] for c in CASES['cases'] if not c['expect']}
        for n in ('b1_single_blip_negative','b3_no_openvpn_ok_negative','b3_one_wg_host_noise_negative','f2_all_targets_fail_negative',
                  'f1_one_server_negative','g1_near_limit_is_a2_negative','g1_reaccepted_is_rate_limit_negative'):
            self.assertIn(n,names)


class Contract(unittest.TestCase):
    def test_names_codes_db(self):
        rows={r['code']:r for r in DB['codes']}
        numbers=set()
        for name,mod in MODULES.items():
            self.assertEqual(mod.NAME,name)
            self.assertEqual(set(mod.PATTERNS),set(mod.CODES))
            for key,(db,num,ru,en) in mod.CODES.items():
                n=int(db.rsplit('-',1)[1]);self.assertTrue(30<=n<=69,db)
                self.assertEqual(num.rsplit('-',1)[1],db.rsplit('-',1)[1])
                self.assertNotIn(n,numbers);numbers.add(n)
                self.assertIn(db,rows,db)
                self.assertEqual(rows[db]['number'],num)
                self.assertEqual(rows[db]['title']['ru'],ru);self.assertEqual(rows[db]['title']['en'],en)
                self.assertIn(key,rows[db]['aliases'])
                self.assertIn('external',rows[db]['tags'])
                self.assertTrue(rows[db]['cause']['ru'] and rows[db]['action']['en'])

    def test_garbage_ignored(self):
        for mod in MODULES.values():
            state=mod.new_state()
            for e in (None,1,'x',{},{'kind':'pass'},{'kind':'pass','t':-1},{'kind':'pass','t':True},{'kind':'nope','t':5},
                      {'kind':'pass','t':5,'status':[],'health':'x','picked':7,'auth_recent':{}},
                      {'kind':'check_result','t':5,'step':None,'verdict':'ok'}):
                mod.observe(state,e)
            self.assertEqual(mod.detect(state,10),[])

    def test_bounded_state_and_no_floats(self):
        for c in CASES['cases']:
            mod=MODULES[c['module']];state=mod.new_state()
            for i in range(3000):
                for e in c['events']:mod.observe(state,dict(e,t=e['t']+i))
            for v in state.values():
                if isinstance(v,list):self.assertLessEqual(len(v),32)
            text=json.dumps(mod.detect(state,c['now']+3000))
            self.assertNotIn('.0,',text)


if __name__=='__main__':
    unittest.main()
