"""a12-72 (stand 71e, 23.11.2026, lane 676 'Ukraine'):
1. the member of a lane that does NOT carry it (here the OpenVPN ovpnclient2 beside the carrying WireGuard wgclient1) is repaired inside its own
   tunnel by the same rules as the carrying one (decide_repair(standby=True)); it was never looked at (decision: healthy / none for 9 min);
2. the `alive` of a WireGuard candidate is a ping, never a handshake: it never skips the probe of the apply (`verified`); only a row with a real
   handshake proof (`proven`) does.
The decision cases are shared with lua/test_a1272_lanestandby.lua (a1272_lanes_cases.json, written by gen_a1272_lanes_cases.py)."""
import json
from pathlib import Path
import sys
import unittest

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'))
import lane_apply as A  # noqa: E402
import lane_dispatch as D  # noqa: E402

DATA=json.loads((HERE/'a1272_lanes_cases.json').read_text(encoding='utf-8'))


def run(c):
    return D.decide_all(c['view'],c['settings'],c['ctx'],c['now'],c['memories'] or None,c.get('contexts') or None)


class SharedCases(unittest.TestCase):
    def test_shared_cases(self):
        self.assertGreaterEqual(len(DATA['cases']),20)
        for c in DATA['cases']:
            with self.subTest(c['name']):
                dispatch,keep=run(c)
                want=c['expect']['decision']
                got=next(d for d in dispatch['decisions'] if d['lane_id']==want['lane_id'])
                for key,value in want.items():self.assertEqual(got.get(key),value,'%s: %s'%(c['name'],key))
                if c['expect'].get('no_member'):self.assertNotIn('member',got,c['name'])
                self.assertEqual(dispatch['primary']['lane_id'],c['expect']['primary_lane'],c['name'])
                if want.get('execute') is True:self.assertEqual(dispatch['primary']['execute'],True)
                if 'memory_keys' in c['expect']:self.assertEqual(sorted(k for k in keep if k.startswith('repair:')),sorted(c['expect']['memory_keys']),c['name'])


class Named(unittest.TestCase):
    def decide(self,prefix):
        c=next(x for x in DATA['cases'] if x['name'].startswith(prefix))
        dispatch,_=run(c)
        return next(d for d in dispatch['decisions'] if d['lane_id']==c['expect']['decision']['lane_id'])

    def test_stand_71e_the_dead_ovpn_member_is_moved_inside_its_own_tunnel(self):
        got=self.decide('standby OpenVPN member down 30 s')
        self.assertEqual((got['tunnel_id'],got['from'],got['to'],got['member'],got['execute']),(9231,'9231_1','9231_2','standby',True))

    def test_the_standby_request_names_its_own_tunnel_and_is_a_repair(self):
        c=next(x for x in DATA['cases'] if x['name'].startswith('standby OpenVPN member down 30 s'))
        dispatch,_=run(c)
        row=A.request(dispatch['primary'],c['now'])
        self.assertEqual((row['tunnel_id'],row['reason'],row['action'],row['from'],row['to']),(9231,'repair','server','9231_1','9231_2'))
        self.assertTrue(A.is_repair(row))

    def test_a_repair_of_the_standby_never_touches_the_carrying_member(self):
        c=next(x for x in DATA['cases'] if x['name'].startswith('standby OpenVPN member down 30 s'))
        dispatch,_=run(c)
        self.assertNotEqual(dispatch['primary']['tunnel_id'],676)

    def test_the_standby_memory_is_kept_only_while_it_fails(self):
        c=next(x for x in DATA['cases'] if x['name'].startswith('both members healthy'))
        _,keep=run(c)
        self.assertNotIn('repair:676:standby',keep)

    def test_a_lane_with_one_protocol_has_no_standby(self):
        c=next(x for x in DATA['cases'] if x['name'].startswith('WireGuard candidates alive by ping only'))
        d,_=D.decide_repair(c['view'],c['settings'],c['ctx'],c['now'],None,676,True)
        self.assertEqual((d['action'],d['reason'],d['member']),('none','healthy','standby'))

    def test_wireguard_alive_by_ping_is_never_verified_proven_is(self):
        self.assertFalse(self.decide('WireGuard candidates alive by ping only')['verified'])
        self.assertTrue(self.decide('a WireGuard server with a real handshake proof')['verified'])
        self.assertFalse(self.decide('a handshake proof of an OLD round')['verified'])
        self.assertFalse(self.decide('an OpenVPN move has no probe session')['verified'])


if __name__=='__main__':
    unittest.main()
