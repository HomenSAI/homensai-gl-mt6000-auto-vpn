# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Independent review of round 3 (Claude, 04.12): the owner chooses a SPECIFIC server of an OpenVPN channel that is not running (the cold reserve).
Found: server_now queued the request and answered «accepted / REQUESTED»; the daemon then DROPS it (owner_pick_take: the tunnel has no executor,
«owner-pick-executor-not-ready») - the owner sees «request accepted» and nothing happens. The module has no safe way to start a cold OpenVPN channel with
a chosen server from an owner command (the executor is made by the daemon for the members it wants up), so the honest answer is a REFUSAL at the
command (why = ovpn-not-running) and a page that does not offer the button. Python only (the daemon is needed); the Lua twin is checked as source."""
import copy
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PKG / 'py'))
import ov_main  # noqa: E402
from test_ov_reserveui111 import two  # noqa: E402

C = ov_main.C
App = ov_main.App


def stub(model):
    s = types.SimpleNamespace(OWNER_PICK_OVPN=True, OWNER_PICK='owner-pick.json', OWNER_PICK_TTL=120, settings={}, calls=[], said=[])
    s.mode = lambda: 'on'
    s.model = lambda: copy.deepcopy(model)
    s.lock = lambda n: True
    s.unlock = lambda: None
    s.say = lambda code, fields=None: (s.said.append((code, fields)), code)[1]
    s.r = lambda name: name
    s.ctx = types.SimpleNamespace(clock=lambda: 100.0)
    s.cmd_server = lambda tid, sid: C('OWN-JOURNAL-COMMITTED')
    s.cmd_switch = lambda cid, tid: C('OWN-JOURNAL-COMMITTED')
    s.set_manual = lambda m, cid, tid: None
    s.owner_walk_end = lambda: None  # a13-131: a new owner command ends an older walk
    s.owner_walk_start = lambda m, tid, sid: False
    s._lan_stage = App._lan_stage
    return s


class ColdOpenVpn(unittest.TestCase):
    def setUp(self):
        self.old_r, self.old_w = ov_main.ov_exec.read_json, ov_main.ov_exec.write_json
        self.writes = []
        self.running = {}
        ov_main.ov_exec.read_json = lambda p, *a, **k: dict(self.running) if str(p).endswith('ovpn.json') else {}
        ov_main.ov_exec.write_json = lambda p, d, *a, **k: self.writes.append((str(p), d))
        self.addCleanup(setattr, ov_main.ov_exec, 'read_json', self.old_r)
        self.addCleanup(setattr, ov_main.ov_exec, 'write_json', self.old_w)

    def host_of(self, m, tid):
        e = next(x for x in m['openvpn'] if x['id'] == tid)
        return e['servers'][0]['id']

    def test_a_cold_channel_is_refused_not_accepted(self):
        m, _sec = two()
        self.running = {'v1': {}}  # only the pair's own OpenVPN member has an executor; v3 (the reserve provider's) is cold
        s = stub(m)
        code = App.server_now(s, 'v3', self.host_of(m, 'v3'))
        self.assertEqual(code, C('OWN-NOT-SUPPORTED'))
        self.assertEqual((s._sn['server'], s._sn['lan'], s._sn['why']), ('REFUSED', 'NONE', 'ovpn-not-running'))
        self.assertEqual(self.writes, [], 'nothing is queued for a channel that nobody runs')

    def test_a_running_channel_takes_the_exact_server(self):
        m, _sec = two()
        self.running = {'v1': {}, 'v3': {}}
        s = stub(m)
        sid = self.host_of(m, 'v3')
        code = App.server_now(s, 'v3', sid)
        self.assertEqual(code, C('OWN-JOURNAL-COMMITTED'))
        self.assertEqual(s._sn['server'], 'REQUESTED')
        self.assertEqual(len(self.writes), 1)
        pick = self.writes[0][1]
        host = next(h for e in m['openvpn'] if e['id'] == 'v3' for h in e['servers'] if h['id'] == sid)
        self.assertEqual((pick['tunnel'], pick['server'], pick['want']), ('v3', sid, {'host': host['host'], 'port': host.get('port'), 'proto': host.get('proto')}))

    def test_no_ovpn_json_at_all_is_cold(self):
        m, _sec = two()
        self.running = None  # the daemon has not written its view yet
        ov_main.ov_exec.read_json = lambda p, *a, **k: None
        s = stub(m)
        self.assertEqual(App.server_now(s, 'v1', self.host_of(m, 'v1')), C('OWN-NOT-SUPPORTED'))
        self.assertEqual(self.writes, [])

    def test_why_the_refusal_is_needed_the_daemon_drops_a_request_without_executor(self):
        # the other half of the finding, with the REAL file helpers: a queued pick for a tunnel that has no executor is deleted and ignored
        ov_main.ov_exec.read_json, ov_main.ov_exec.write_json = self.old_r, self.old_w
        d = tempfile.mkdtemp(prefix='cold123-')
        self.addCleanup(shutil.rmtree, d, True)
        m, _sec = two()
        sid = self.host_of(m, 'v3')
        host = next(h for e in m['openvpn'] if e['id'] == 'v3' for h in e['servers'] if h['id'] == sid)
        path = os.path.join(d, 'owner-pick.json')
        with open(path, 'w') as f:
            json.dump({'tunnel': 'v3', 'server': sid, 't': 100.0, 'want': {'host': host['host'], 'port': host.get('port'), 'proto': host.get('proto')}}, f)
        s = types.SimpleNamespace(OWNER_PICK='owner-pick.json', OWNER_PICK_TTL=120, _ov={}, said=[])
        s.r = lambda name: os.path.join(d, name)
        s.say = lambda code, fields=None: (s.said.append((code, fields)), code)[1]
        self.assertIsNone(App.owner_pick_take(s, m, 101.0))
        self.assertFalse(os.path.exists(path), 'the request was consumed and thrown away')
        self.assertEqual(s.said[0][0], C('OWN-OVPN-NO-CANDIDATE'))  # a journal line, but the page was already told «accepted» before this change

    def test_lua_twin_refuses_the_same_way(self):
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        for frag in ("local ovj=E.read_json(self:r('ovpn.json'))", "if type(ovj)~='table' or ovj[tid]==nil then", "self._sn.why='ovpn-not-running'",
                     "{'why','ovpn-not-running'}", '"why":"'):
            self.assertIn(frag, lua)


if __name__ == '__main__':
    unittest.main()
