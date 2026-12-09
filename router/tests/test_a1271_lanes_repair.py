"""a12-71 (owner 23.11.2026, golden rule: first EVERY server inside the lane's channel, only then another channel/protocol; stand -70
block B4): the lane repair walks the servers of the lane's list one by one (live by ping: probed too, a12-72; unchecked: probed;
dead / rejected: skipped), the second stage (another protocol) opens only when the channel is empty, an OpenVPN lane under
TUNNEL-DATA-SILENT is asked like a WireGuard one, a stale lanes_auto id never takes the main decision, a failed move is remembered.
The decision cases are shared with lua/test_a1271_lanes_repair.lua (a1271_lanes_cases.json, written by gen_a1271_lanes_cases.py)."""
import json
from pathlib import Path
import sys
import unittest

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB));sys.path.insert(0,str(HERE.parents[1]/'tools/formal'))
import lane_dispatch as D  # noqa: E402
import lane_apply as A  # noqa: E402
import test_pair_lanes as T  # noqa: E402

DATA=json.loads((HERE/'a1271_lanes_cases.json').read_text(encoding='utf-8'))


class DispatchCases(unittest.TestCase):
    def test_shared_cases(self):
        self.assertGreaterEqual(len(DATA['cases']),12)
        for c in DATA['cases']:
            with self.subTest(c['name']):
                dispatch,_=D.decide_all(c['view'],c['settings'],c['ctx'],c['now'],c['memories'] or None)
                want=c['expect']['decision']
                got=next(d for d in dispatch['decisions'] if d['lane_id']==want['lane_id'])
                for key,value in want.items():self.assertEqual(got.get(key),value,'%s: %s'%(c['name'],key))
                self.assertEqual(dispatch['primary']['lane_id'],c['expect']['primary_lane'],c['name'])
                self.assertEqual(dispatch.get('stale'),c['expect'].get('stale'),c['name'])
                if want.get('execute') is True:self.assertEqual(dispatch['primary']['execute'],True)

    def test_repair_context_names_the_newest_failed_move(self):
        for c in DATA['context']:
            got=D.repair_context(c['picked'],c['state'],c['now'])
            for tid,keys in c['expect'].items():
                for key,value in keys.items():self.assertEqual(got[tid].get(key),value,c['name'])

    def test_the_request_carries_verified_false_for_a_ping_only_server(self):
        dispatch,_=D.decide_all(DATA['cases'][0]['view'],DATA['cases'][0]['settings'],DATA['cases'][0]['ctx'],DATA['cases'][0]['now'],DATA['cases'][0]['memories'])
        row=A.request(dispatch['primary'],DATA['cases'][0]['now'])
        self.assertEqual((row['reason'],row['to'],row.get('verified')),('repair','676_3',False),'a12-72: a ping answer is no handshake proof: never verified')


class FailingWorld(T.World):
    """The first command of the failing kind returns rc 1 (a step of the move fails); the undo steps then pass."""
    fail_argv=None
    def exec(self,argv,seconds):
        if self.fail_argv is not None and argv==self.fail_argv:
            self.fail_argv=None;return 1,''
        return T.World.exec(self,argv,seconds)


class PairLevel(T.LaneRepairWithoutTheLock):
    """Inherits the fixtures (start / look); only the new tests run (the inherited ones are not repeated here)."""
    def test_a_verified_wireguard_server_is_applied_without_a_probe(self):
        w=T.World(2);state=w.session('rolled-back')
        row=T.repair_off(w);row['verified']=True;w.files['/run/'+A.REQUEST]=json.dumps(row)
        self.assertTrue(self.start(w,state))
        self.assertEqual(w.probes,[],'a fresh live server: no probe of its own')
        self.assertEqual((w.lane_record()['phase'],w.router.net['wgclient2']['config']),('VERIFYING','peer_999'))

    def test_an_unverified_server_is_still_probed(self):
        w=T.World(2);state=w.session('rolled-back')
        T.repair_off(w);self.assertTrue(self.start(w,state))
        self.assertEqual(len(w.probes),1)

    def test_a_failed_move_is_remembered_so_the_next_server_goes_next(self):
        """Stand -70 B4 wg: the steps failed, the undo restarted the interface on the dead host, nothing was remembered, the same server came
        back every pass. Now: the server rejected (not counted in the hourly limit: nolimit, 23.11) (the next pass takes the next one)."""
        w=FailingWorld(2);state=w.session('rolled-back')
        w.fail_argv=['uci','commit','network']
        T.repair_off(w);self.assertTrue(self.start(w,state))
        rec=w.lane_record()
        self.assertNotEqual(rec['phase'],'VERIFYING')
        memory=json.loads(w.files['/run/server-pick-state.json'])
        self.assertIn('6010:10004_999',memory['rejected'])
        self.assertEqual(len(memory['changes'].get('6010',[])),0,'a12-71 nolimit: the repair of a failed lane never counts in the hourly limit')


for name in [n for n in dir(T.LaneRepairWithoutTheLock) if n.startswith('test_') and n not in ('test_a_verified_wireguard_server_is_applied_without_a_probe',)]:
    if name not in PairLevel.__dict__:setattr(PairLevel,name,None)


if __name__=='__main__':
    unittest.main()
