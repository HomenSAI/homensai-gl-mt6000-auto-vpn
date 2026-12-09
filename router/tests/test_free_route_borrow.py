# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""free_route_borrow.py against the shared cases (router/tests/free_route_borrow_cases.json, exact) plus invariants,
a fixture fuzz and junk."""
import json
import os
import random
import sys
import unittest

HERE=os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0,os.path.join(HERE,'..','files','usr','lib','homensai-vpn'))

import free_route  # noqa: E402
import free_route_borrow  # noqa: E402

CASES=os.path.join(HERE,'free_route_borrow_cases.json')
NOW=1000000


def load():
    with open(CASES,encoding='utf-8') as stream:return json.load(stream)['cases']


def lane_list(raw):
    if isinstance(raw,dict):raw=raw.get('lanes')
    return [lane for lane in raw if isinstance(lane,dict)] if isinstance(raw,list) else []


def tunnels_of(lanes,ident):
    """Tunnel ids of the WireGuard/OpenVPN protocols of the first lane with this id."""
    for lane in lanes:
        if lane.get('lane_id')==ident and not isinstance(lane.get('lane_id'),bool):
            protocols=lane.get('protocols') if isinstance(lane.get('protocols'),list) else []
            return {p.get('tunnel_id') for p in protocols if isinstance(p,dict) and p.get('protocol') in free_route.PROTOCOLS}
    return set()


class FreeRouteBorrowCases(unittest.TestCase):
    def check(self,lanes_raw,got):
        self.assertEqual(set(got),set(free_route_borrow.RESULT_KEYS))
        self.assertEqual(got['return'] is None,got['return_reason'] is None)
        if got['return_reason'] is not None:self.assertIn(got['return_reason'],free_route_borrow.RETURN_CODES)
        self.assertFalse(got['borrow'] is not None and got['return'] is not None)  # one change a round
        lanes=lane_list(lanes_raw)
        ids=[row['lane'] for row in got['blocked']]
        self.assertEqual(len(ids),len(set(ids)))
        self.assertEqual(ids,sorted(ids))
        for row in got['blocked']:
            self.assertEqual(set(row),{'lane','code'})
            self.assertIn(row['code'],free_route_borrow.BLOCK_CODES)
        b=got['borrow']
        if b is not None:
            self.assertEqual(set(b),set(free_route_borrow.BORROW_KEYS))
            self.assertEqual(b['reason'],free_route_borrow.BORROWED)
            self.assertNotEqual(b['lane'],b['donor'])
            self.assertNotIn(b['lane'],ids)
            self.assertIn(b['donor_tunnel'],tunnels_of(lanes,b['donor']))  # never WAN: a protocol tunnel of the donor
            self.assertNotIn(b['donor_tunnel'],tunnels_of(lanes,b['lane']))
            self.assertNotIn(free_route_borrow.ALL_DOWN,[row['code'] for row in got['blocked']])
        json.dumps(got)

    def test_cases_exact(self):
        cases=load()
        self.assertGreaterEqual(len(cases),14)
        for case in cases:
            with self.subTest(case['name']):
                got=free_route_borrow.borrow(case['lanes'],case['health'],case['settings'],case['now'])
                self.assertEqual(json.dumps(got,sort_keys=True,ensure_ascii=False),
                                 json.dumps(case['expect'],sort_keys=True,ensure_ascii=False))

    def test_invariants(self):
        for case in load():
            with self.subTest(case['name']):
                self.check(case['lanes'],free_route_borrow.borrow(case['lanes'],case['health'],case['settings'],case['now']))

    def test_return_hold(self):
        hold=free_route_borrow.return_hold
        self.assertEqual(hold({}),free_route_borrow.RETURN_HOLD)
        self.assertEqual(hold({'return_hold':'30'}),30)
        self.assertEqual(hold({'return_hold':30.0}),30)
        self.assertEqual(hold({'return_hold':0}),0)
        for junk in ('99999','-1','x','',-1,1.5,True,None,[],86401):
            self.assertEqual(hold({'return_hold':junk}),free_route_borrow.RETURN_HOLD)

    def test_fixture_fuzz(self):
        base=next(case for case in load() if case['name']=='return-before-borrow')
        lanes=base['lanes'];ids=[11,21,31,41]
        pids=[]
        for lane in lanes:
            for p in lane['protocols']:pids.extend(s['profile_id'] for s in p['servers'])
            pids.extend(row['profile_id'] for row in lane.get('pool',{}).get('wireguard',[]))
        states=[None,{'alive':False},{'alive':True,'latency_ms':20},{'alive':True,'latency_ms':300},
                {'handshake_alive':True},{'alive':False,'time':0}]
        rnd=random.Random(20261112)
        for _ in range(1500):
            measured={}
            for pid in pids:
                state=rnd.choice(states)
                if state is not None:measured[pid]=dict(state)
            settings={'return_hold':rnd.choice([None,0,'30',120]),
                      'lanes':{str(i):{'free_route':rnd.choice([0,1,2,'2']),'character':rnd.choice(['normal','stable','fast']),
                                       'stable_confirmed':rnd.choice([True,False,'1'])} for i in ids}}
            rows=[{'lane':i,'borrowing':rnd.choice(ids),'tunnel':rnd.choice([11,21,22,31,32,41,None]),
                   'alive_since':rnd.choice([None,999000,999990])} for i in ids if rnd.random()<0.3]
            got=free_route_borrow.borrow(lanes,{'measured':measured,'rows':rows},settings,NOW)
            self.check(lanes,got)
            b=got['borrow']
            if b is not None:
                own=settings['lanes'][str(b['lane'])]
                self.assertEqual(free_route.requested_level(own,{}),2)
                # a self-borrow row (lane == borrowing) is junk the module ignores (review 12.11.2026); only valid rows count
                self.assertNotIn(b['lane'],{lane for lane,row in {r['lane']:r for r in reversed(rows)}.items() if row['lane']!=row['borrowing']})
                first={}
                for row in rows:first.setdefault(row['lane'],row)  # the module: the first row of a lane wins
                self.assertNotIn(b['donor'],{row['borrowing'] for row in first.values() if row['lane']!=row['borrowing']})  # one borrower per donor

    def test_junk_never_raises(self):
        atoms=[None,True,False,0,1,2,-1,1.5,float('nan'),float('inf'),'','0','1','2','x','DE','wan','wireguard',
               'openvpn','stable','wireguard:peer_3','openvpn:4_5',11,21,[],{}]
        keys=['lanes','lane_id','protocols','servers','pool','protocol','profile','profile_id','country','current',
              'alive','latency_ms','handshake_alive','time','measured','rows','lane','borrowing','tunnel','alive_since',
              'free_route','character','stable_confirmed','return_hold','tunnel_id']
        rnd=random.Random(20261113)

        def junk(depth):
            if depth<=0 or rnd.random()<0.3:return rnd.choice(atoms)
            if rnd.random()<0.5:return [junk(depth-1) for _ in range(rnd.randint(0,4))]
            return {rnd.choice(keys):junk(depth-1) for _ in range(rnd.randint(0,5))}
        for _ in range(3000):
            got=free_route_borrow.borrow(junk(5),junk(4),junk(3),rnd.choice(atoms))
            self.assertIsInstance(got,dict)
            self.assertEqual(set(got),set(free_route_borrow.RESULT_KEYS))
            json.dumps(got)


if __name__=='__main__':
    unittest.main()
