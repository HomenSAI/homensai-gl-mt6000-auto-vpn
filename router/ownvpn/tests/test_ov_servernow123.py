# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, round 2 of the Codex audit (04.12) A02: the two STAGES of the owner command server_now are recorded (self._sn): the server change of
the channel and the move of the LAN onto it - so a half done command (the server was changed, the move was refused) is told as it is, the same
server again is a NOOP. Python only: the command needs the daemon (lock, kernel, the converge machinery), so it is driven with a stub of the app; the
pure function that turns the stages into the answer (ov_servers.server_now_phase) is twin-tested in test_ov_review123.py; the Lua twin of this method
(ov_main.lua App:server_now) is the same code line by line and is checked by the source test below."""
import copy
from pathlib import Path
import sys
import types
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PKG / 'py'))
import ov_main  # noqa: E402
import ov_ovrun  # noqa: E402
from test_ov_reserveui111 import two  # noqa: E402

C = ov_main.C
App = ov_main.App


def stub(model, cmd_server, cmd_switch, walk=False):
    s = types.SimpleNamespace(OWNER_PICK_OVPN=True, OWNER_PICK='owner-pick.json', OWNER_PICK_TTL=120, settings={}, calls=[])
    s.mode = lambda: 'on'
    s.model = lambda: copy.deepcopy(model)
    s.lock = lambda n: True
    s.unlock = lambda: None
    s.say = lambda code, fields=None: code
    s.r = lambda name: name
    s.ctx = types.SimpleNamespace(clock=lambda: 100.0)
    s.cmd_server = lambda tid, sid: (s.calls.append(('server', tid, sid)), cmd_server)[1]
    s.cmd_switch = lambda cid, tid: (s.calls.append(('switch', cid, tid)), cmd_switch)[1]
    s.set_manual = lambda m, cid, tid: s.calls.append(('hold', cid, tid))
    s.owner_walk_start = lambda m, tid, sid: (s.calls.append(('walk', tid, sid)), walk)[1]  # a13-131: not a walkable tunnel by default
    s.owner_walk_end = lambda: None  # (a13-131: a new command ends an older walk - not counted here)
    s.owner_pick_end = lambda: None  # (a13-153: ... and an OpenVPN host that still waits)
    s._lan_stage = App._lan_stage
    return s


class ServerNowStages(unittest.TestCase):
    def setUp(self):
        self.old_read = ov_main.ov_exec.read_json
        # round 4: the daemon's view of the running OpenVPN executors (ovpn.json: one key per member that has a process); the other files are empty
        ov_main.ov_exec.read_json = lambda p, *a, **k: {'v1': {}, 'v3': {}} if str(p).endswith('ovpn.json') else {}
        self.addCleanup(setattr, ov_main.ov_exec, 'read_json', self.old_read)
        self.old = ov_main.ov_exec.write_json
        ov_main.ov_exec.write_json = lambda *a, **k: None
        self.addCleanup(setattr, ov_main.ov_exec, 'write_json', self.old)

    def run_now(self, model, tid, sid, cmd_server, cmd_switch, walk=False):
        s = stub(model, cmd_server, cmd_switch, walk)
        code = App.server_now(s, tid, sid)
        return code, s._sn, s.calls

    def other_server(self, m, tid):
        t = next(x for x in m['tunnels'] if x['id'] == tid)
        return next(sid for sid in t['servers'] if sid != t['active'])

    def test_wg_pair_member_server_changed_then_lan_move_refused(self):
        m, _sec = two()
        pair = next(c for c in m['channels'] if c.get('role') == 'pair')
        pair['active'] = 'v1' if 't1' in pair['members'] else pair['members'][0]  # t1 is a member but does not carry
        sid = self.other_server(m, 't1')
        code, sn, calls = self.run_now(m, 't1', sid, C('OWN-JOURNAL-COMMITTED'), C('OWN-OVPN-RESERVE-NOT-ALIVE'))
        self.assertEqual(code, C('OWN-OVPN-RESERVE-NOT-ALIVE'))
        self.assertEqual(sn, {'server': 'COMMITTED', 'lan': 'REFUSED'})  # the server WAS changed, the LAN was not moved - both told
        self.assertEqual([c[0] for c in calls], ['server', 'switch', 'walk'])  # a13-131: the walk is asked (not walkable here)

    def test_wg_pair_member_both_stages_done(self):
        m, _sec = two()
        pair = next(c for c in m['channels'] if c.get('role') == 'pair')
        pair['active'] = 'v1'
        sid = self.other_server(m, 't1')
        code, sn, _calls = self.run_now(m, 't1', sid, C('OWN-JOURNAL-COMMITTED'), C('OWN-JOURNAL-COMMITTED'))
        self.assertEqual((code, sn), (C('OWN-JOURNAL-COMMITTED'), {'server': 'COMMITTED', 'lan': 'COMMITTED'}))

    def test_the_same_server_on_the_carrier_is_a_noop(self):
        m, _sec = two()
        pair = next(c for c in m['channels'] if c.get('role') == 'pair')
        t1 = next(x for x in m['tunnels'] if x['id'] == 't1')
        pair['active'] = 't1'
        code, sn, calls = self.run_now(m, 't1', t1['active'], None, None)
        self.assertEqual(code, C('OWN-SERVER-SAME'))
        self.assertEqual(sn, {'server': 'NOOP', 'lan': 'CARRIER'})
        self.assertEqual([c[0] for c in calls], ['hold'])  # only the hold of the channel, no server change, no switch

    def test_a_refused_server_change_stops_before_the_lan(self):
        m, _sec = two()
        sid = self.other_server(m, 't1')
        code, sn, calls = self.run_now(m, 't1', sid, C('OWN-STATE-UNKNOWN'), C('OWN-JOURNAL-COMMITTED'))
        self.assertEqual((code, sn), (C('OWN-STATE-UNKNOWN'), {'server': 'REFUSED', 'lan': 'NONE'}))
        self.assertEqual([c[0] for c in calls], ['server', 'walk'])

    def test_a131_a_failed_server_starts_the_owner_walk(self):
        """a13-131 (owner 07.12): «Переключиться сюда» is a command - a server that did not answer starts the walk over the others"""
        m, _sec = two()
        sid = self.other_server(m, 't1')
        code, sn, calls = self.run_now(m, 't1', sid, C('OWN-JOURNAL-ROLLED-BACK'), C('OWN-JOURNAL-COMMITTED'), walk=True)
        self.assertEqual((code, sn), (C('OWN-OWNER-WALK'), {'server': 'REQUESTED', 'lan': 'REQUESTED'}))
        self.assertEqual([c[0] for c in calls], ['server', 'walk'])

    def test_openvpn_member_is_only_requested(self):
        m, _sec = two()
        v1 = next(e for e in m['openvpn'] if e['id'] == 'v1')
        pair = next(c for c in m['channels'] if c.get('role') == 'pair')
        pair['active'] = 't1'
        hid = v1['servers'][0]['id']
        code, sn, calls = self.run_now(m, 'v1', hid, None, C('OWN-JOURNAL-COMMITTED'))
        self.assertEqual(sn['server'], 'REQUESTED')  # the daemon does the host change
        self.assertEqual(sn['lan'], 'COMMITTED')    # and the move onto the member went through cmd_switch

    def test_r3_blocked_wg_is_refused_before_any_mutation(self):
        m, _sec = two()
        sid = self.other_server(m, 't1')
        ov_main.ov_exec.read_json = lambda *a, **k: {'blocked': {sid: 200.0}}
        code, sn, calls = self.run_now(m, 't1', sid, C('OWN-JOURNAL-COMMITTED'), C('OWN-JOURNAL-COMMITTED'))
        self.assertEqual(code, C('OWN-SERVER-EXHAUSTED'))
        self.assertEqual(sn, {'server': 'REFUSED', 'lan': 'NONE'})
        self.assertEqual(calls, [('walk', 't1', sid)])  # a13-131: a paused server is never changed to; the walk is asked (not walkable here)

    def test_r3_disabled_ovpn_host_is_not_queued(self):
        m, _sec = two()
        e = next(e for e in m['openvpn'] if e['id'] == 'v1')
        h = e['servers'][0]
        h['enabled'] = False
        code, sn, calls = self.run_now(m, 'v1', h['id'], None, C('OWN-JOURNAL-COMMITTED'))
        self.assertEqual(code, C('OWN-SERVER-EXHAUSTED'))
        self.assertEqual(sn, {'server': 'REFUSED', 'lan': 'NONE'})
        self.assertEqual(calls, [])

    def test_r3_manual_ovpn_exact_row_and_no_substitution(self):
        srv = [{'id': 'h1', 'host': '192.0.2.1', 'port': 1194, 'proto': 'udp'}, {'id': 'h2', 'host': '192.0.2.1', 'port': 443, 'proto': 'tcp'}]
        calls = []
        t = types.SimpleNamespace(job=None, entry={'servers': srv}, st={}, again=0)
        t.begin = lambda *a: (calls.append(a), {'pending': True})[1]
        want = {'host': srv[1]['host'], 'port': 443, 'proto': 'tcp'}
        self.assertTrue(ov_ovrun.Tunnel.switch_owner(t, 'h2', want, 100)['pending'])
        self.assertEqual(calls, [(1, 100, False)])
        t.job = {'idx': 0}
        self.assertEqual(ov_ovrun.Tunnel.switch_owner(t, 'h2', want, 100)['code'], C('OWN-GATE-BUSY'))
        t.job = None
        t.st = {'held': {want['host']: 200}}
        self.assertEqual(ov_ovrun.Tunnel.switch_owner(t, 'h2', want, 100)['code'], C('OWN-OVPN-HOST-PAUSE'))
        t.st = {}
        self.assertEqual(ov_ovrun.Tunnel.switch_owner(t, 'h1', want, 100)['code'], C('OWN-OVPN-NO-CANDIDATE'))
        self.assertEqual(len(calls), 1)

    def test_r3_pending_owner_request_is_not_overwritten(self):
        m, _sec = two()
        e = next(e for e in m['openvpn'] if e['id'] == 'v1')
        h = e['servers'][0]
        ov_main.ov_exec.read_json = lambda *a, **k: {'t': 90.0, 'v1': {}}  # round 4: v1 has an executor (ovpn.json) AND a pending pick (t=90)
        code, sn, calls = self.run_now(m, 'v1', h['id'], None, C('OWN-JOURNAL-COMMITTED'))
        self.assertEqual(code, C('OWN-GATE-BUSY'))
        self.assertEqual(sn, {'server': 'REFUSED', 'lan': 'NONE'})
        self.assertEqual(calls, [])

    def test_lua_twin_records_the_same_stages(self):
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        for frag in ("self._sn={server=nil,lan='NONE'}", "self._sn.server='REFUSED'", "self._sn.server=(code==C('OWN-SERVER-SAME')) and 'NOOP' or 'COMMITTED'",
                     "self._sn.server='REQUESTED'", "self._sn.lan=lan_stage(c2)", "self._sn.lan='CARRIER'",
                     'Srv.server_now_phase(self:model() or {},code,req.tunnel,self._sn)'):
            self.assertIn(frag, lua)


if __name__ == '__main__':
    unittest.main()
