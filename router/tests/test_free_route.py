# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""free_route.py against the shared cases (router/tests/free_route_cases.json, exact) plus invariants and junk."""
import json
import os
import random
import sys
import unittest

HERE=os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0,os.path.join(HERE,'..','files','usr','lib','homensai-vpn'))

import free_route  # noqa: E402

CASES=os.path.join(HERE,'free_route_cases.json')


def load():
    with open(CASES,encoding='utf-8') as stream:return json.load(stream)['cases']


def lane_protocols(lane):
    if not isinstance(lane,dict) or not isinstance(lane.get('protocols'),list):return set()
    return {p.get('protocol') for p in lane['protocols'] if isinstance(p,dict) and p.get('protocol') in free_route.PROTOCOLS}


class FreeRouteCases(unittest.TestCase):
    def test_cases_exact(self):
        cases=load()
        self.assertGreaterEqual(len(cases),14)
        for case in cases:
            with self.subTest(case['name']):
                got=free_route.plan(case['lane'],case['measured'],case['settings'],case['now'])
                self.assertEqual(json.dumps(got,sort_keys=True,ensure_ascii=False),
                                 json.dumps(case['expect'],sort_keys=True,ensure_ascii=False))

    def test_invariants(self):
        for case in load():
            with self.subTest(case['name']):
                got=free_route.plan(case['lane'],case['measured'],case['settings'],case['now'])
                self.assertEqual(set(got),{'level','order','reason','country_change'})
                self.assertIn(got['reason'],free_route.REASONS)
                self.assertIn(got['level'],(0,1))
                self.assertLessEqual(len(got['order']),free_route.MAX_ROWS)
                ids=[row['profile_id'] for row in got['order']]
                self.assertEqual(len(ids),len(set(ids)))
                allowed=lane_protocols(case['lane'])
                for row in got['order']:
                    self.assertEqual(tuple(sorted(row)),tuple(sorted(free_route.ROW_KEYS)))
                    self.assertIn(row['protocol'],allowed)  # never WAN, never another protocol
                    self.assertTrue(row['profile_id'].startswith(row['protocol']+':'))
                if got['level']==0:self.assertTrue(all(row['source']=='chain' for row in got['order']))

    def test_max_rows_is_server_pick_max_candidates(self):
        try:import server_pick
        except Exception as error:self.skipTest('server_pick not importable: %s'%error)
        self.assertEqual(free_route.MAX_ROWS,server_pick.MAX_CANDIDATES)

    def test_junk_never_raises(self):
        atoms=[None,True,False,0,1,2,-1,1.5,float('nan'),float('inf'),'','0','1','2','x','DE','de','wan',
               'wireguard','openvpn','stable','1_1','wg:1_2','wireguard:peer_3','openvpn:4_5',[],{}]
        keys=['protocols','servers','pool','protocol','profile','profile_id','country','current','alive','latency_ms',
              'handshake_alive','failures','time','free_route','character','stable_confirmed','country','tunnel_id']
        rnd=random.Random(20261112)

        def junk(depth):
            if depth<=0 or rnd.random()<0.3:return rnd.choice(atoms)
            if rnd.random()<0.5:return [junk(depth-1) for _ in range(rnd.randint(0,4))]
            return {rnd.choice(keys):junk(depth-1) for _ in range(rnd.randint(0,5))}
        for _ in range(3000):
            got=free_route.plan(junk(5),junk(4),junk(3),rnd.choice(atoms))
            self.assertIsInstance(got,dict)
            self.assertIn(got['reason'],free_route.REASONS)
            self.assertLessEqual(len(got['order']),free_route.MAX_ROWS)
            json.dumps(got)


if __name__=='__main__':
    unittest.main()
