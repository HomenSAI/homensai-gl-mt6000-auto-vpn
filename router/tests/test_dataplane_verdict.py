"""a12-70 data-plane verdict (private/fix-a1270/A70-DETECT.ru.md): channel_model.plane_failed / leave_rule 'dataplane',
probe_policy.dense_interval and the option plumbing. Lua twin: tests/lua/test_dataplane_verdict.lua over the same
dataplane_verdict_cases.json.
"""
import copy
import json
from pathlib import Path
import sys
import unittest

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(ROOT))
import channel_model as C  # noqa: E402
import probe_policy as P  # noqa: E402

CASES=json.loads((HERE/'dataplane_verdict_cases.json').read_text(encoding='utf-8'))


def build(case):
    row=copy.deepcopy(CASES['row'])
    if 'row' in case:row=case['row']
    for key,value in (case.get('row_patch') or {}).items():
        if value is None:row.pop(key,None)
        else:row[key]=value
    samples=copy.deepcopy(CASES['samples'])+copy.deepcopy(case.get('extra') or [])
    return row,samples,case.get('now',CASES['now'])


class DataPlaneVerdict(unittest.TestCase):
    def test_shared_cases(self):
        for case in CASES['cases']:
            with self.subTest(case['name']):
                row,samples,now=build(case)
                rule=C.leave_rule(samples,CASES['source'],CASES['count'],now,CASES['max_age'],case['settings'],None,CASES['target'],None,row)
                self.assertEqual(rule,case['expect'])
                self.assertEqual(C.plane_failed(row,samples,CASES['source'],CASES['target'],case['settings'],now,CASES['max_age']),
                                 case['expect']=='dataplane')

    def test_dense_interval(self):
        for case in CASES['dense']:
            with self.subTest(case['settings']):
                self.assertEqual(P.dense_interval(case['settings']),case['expect'])

    def test_quiet(self):
        for case in CASES['quiet']:
            with self.subTest(case['settings']):
                self.assertEqual(C.plane_quiet(case['settings']),case['expect'])

    def test_reason_starts_a_suspicion(self):
        self.assertIn('echo-silent',P.SUSPICION_REASONS)

    def test_without_the_row_nothing_changes(self):
        # the old call shape (no plane argument) gives exactly the old answer
        case=CASES['cases'][0];row,samples,now=build(case)
        self.assertIsNone(C.leave_rule(samples,CASES['source'],CASES['count'],now,CASES['max_age'],case['settings'],None,CASES['target'],None))

    def test_plumbing_reaches_auto_and_monitor(self):
        policy=(ROOT/'native_policy.lua').read_text(encoding='utf-8')
        self.assertIn("'dataplane_verdict','dataplane_quiet'",policy)
        inventory=(ROOT/'inventory.lua').read_text(encoding='utf-8')
        self.assertIn("main.dataplane_verdict=s.dataplane_verdict=='1'",inventory)
        for name in ('native_history.py','lua/history.lua'):
            self.assertIn('dataplane',(ROOT/name).read_text(encoding='utf-8'))

    def test_pair_auto_reads_the_row_only_with_the_option(self):
        self.assertFalse(C.plane_on({}))
        self.assertTrue(C.plane_on({'dataplane_verdict':'1'}))
        source=(ROOT/'pair_auto.py').read_text(encoding='utf-8')
        self.assertIn('plane = plane_row() if plane_on(settings) else None',source)


class SecondStep(unittest.TestCase):
    """A70-DETECT §10: the twins of channel_model.plane_timeout / plane_prepare (Lua: test_dataplane_verdict.lua)."""
    def test_defaults_keep_the_old_behaviour(self):
        self.assertIsNone(C.plane_timeout({}));self.assertIsNone(C.plane_timeout({'dataplane_check_timeout':2}))
        self.assertIsNone(C.plane_timeout({'dataplane_verdict':'1'}));self.assertIsNone(C.plane_timeout({'dataplane_verdict':'1','dataplane_check_timeout':3}))
        self.assertEqual(C.plane_timeout({'dataplane_verdict':'1','dataplane_check_timeout':2}),2)
        self.assertEqual(C.plane_timeout({'dataplane_verdict':True,'dataplane_check_timeout':'1'}),1)
        self.assertIsNone(C.plane_timeout({'dataplane_verdict':'1','dataplane_check_timeout':0}))
        self.assertIsNone(C.plane_timeout({'dataplane_verdict':'1','dataplane_check_timeout':2.5}))
        self.assertFalse(C.plane_prepare({}));self.assertFalse(C.plane_prepare({'dataplane_prepare':'1'}))
        self.assertTrue(C.plane_prepare({'dataplane_verdict':'1'}))
        self.assertFalse(C.plane_prepare({'dataplane_verdict':'1','dataplane_prepare':'0'}))
        self.assertFalse(C.plane_prepare({'dataplane_verdict':True,'dataplane_prepare':False}))


if __name__=='__main__':
    unittest.main()
