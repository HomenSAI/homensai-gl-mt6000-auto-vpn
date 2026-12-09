"""a13-127 (owner 05.12 «да»; MT6000 05.12 20:44: the lane c4 rides the pair's OpenVPN v1, v1 died, the pair moved to WireGuard by the bridge
and the lane stayed blocked 603 s through the account login pause VPN-OWN-111): a lane whose active member is a pair member rides the pair's
carrier while its own OpenVPN device is not up and comes back by itself (ov_model.desired 'follow', App.ride_tables / ride_moves, VPN-OWN-705
said once per change by the daemon). The Lua twin of desired answers the golden cases ov_cases_g3.json (ovpn-lane-follows-pair / -off);
App.ride_tables / ride_moves / follow_say twins are checked by their source shape."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PY = os.path.join(HERE, '..', '..', 'files', 'usr', 'lib', 'homensai-ov', 'py')
LUA = os.path.join(HERE, '..', '..', 'files', 'usr', 'lib', 'homensai-ov', 'lua')
sys.path.insert(0, PY)
sys.path.insert(0, HERE)

import ov_codes  # noqa: E402
import ov_main  # noqa: E402
import ov_model as MD  # noqa: E402
import gen_ov_cases_g3 as G3  # noqa: E402

M = G3.MODEL_LANE


class Follow(unittest.TestCase):
    def test_lane_follows_the_pair_carrier(self):
        d = MD.desired(M, None, {})
        lane = next(c for c in M['channels'] if c['role'] == 'lane' and c['active'] == 'v1')
        pair = next(c for c in M['channels'] if c['role'] == 'pair')
        self.assertEqual(d['follow'], [{'channel': lane['id'], 'tunnel': 'v1', 'via': pair['active'], 'dev': 'ovw1'}])
        self.assertIn({'table': lane['table'], 'dev': 'ovw1'}, d['routes'])
        self.assertNotIn(lane['table'], d.get('holes') or [])

    def test_own_device_up_own_route(self):
        d = MD.desired(M, None, {'ovpn_dev': {'v1': 'ovo1'}})
        self.assertNotIn('follow', d)
        self.assertIn('ovo1', [r['dev'] for r in d['routes'] if r.get('ovpn') == 'v1'])

    def test_switched_off_keeps_the_block(self):
        d = MD.desired(M, None, {'lane_follow_pair': False})
        lane = next(c for c in M['channels'] if c['role'] == 'lane' and c['active'] == 'v1')
        self.assertNotIn('follow', d)
        self.assertIn(lane['table'], d['holes'])

    def test_pair_on_the_same_member_never_follows(self):
        m2, _ = MD.switch_member(M, 'c1', 'v1')  # the pair itself on v1, down: its own blackhole, the lane too
        d = MD.desired(m2, None, {})
        self.assertNotIn('follow', d)

    def test_wg_lane_untouched(self):
        d = MD.desired(G3.MODEL, None, {})
        self.assertNotIn('follow', d)

    def test_ride_tables_and_moves(self):
        lane = next(c for c in M['channels'] if c['role'] == 'lane' and c['active'] == 'v1')
        self.assertEqual(ov_main.App.ride_tables(M), [lane['table']])
        self.assertEqual(ov_main.App.ride_tables(G3.MODEL), [])
        tb = lane['table']
        c = {'routes': [{'table': 5201, 'dev': 'ovw1'}, {'table': tb, 'dev': 'ovo1'}]}
        w = {'routes': [{'table': 5201, 'dev': 'ovw1'}, {'table': tb, 'dev': 'ovw1'}]}
        self.assertEqual(ov_main.App.ride_moves(c, w, [tb]), [(tb, 'ovo1', 'ovw1')])
        self.assertEqual(ov_main.App.ride_moves(w, c, [tb]), [(tb, 'ovw1', 'ovo1')])  # back home
        self.assertEqual(ov_main.App.ride_moves({'routes': [{'table': 5201, 'dev': 'ovw1'}]}, w, [tb]), [(tb, None, 'ovw1')])  # from a hole
        self.assertEqual(ov_main.App.ride_moves(c, {'routes': [{'table': 5201, 'dev': 'ovw1'}]}, [tb]), [])  # a wanted hole: not ours
        self.assertEqual(ov_main.App.ride_moves(dict(c, closed=True), w, [tb]), [])
        self.assertEqual(ov_main.App.ride_moves(c, w, []), [])

    def test_follow_say_once_per_change(self):
        said = []
        app = ov_main.App.__new__(ov_main.App)
        app._daemon = True
        app.say = lambda code, kv: said.append((code, dict(kv)))
        f = [{'channel': 'c2', 'tunnel': 'v1', 'via': 't1', 'dev': 'ovw1'}]
        app.follow_say(f)
        app.follow_say(f)
        app.follow_say([])
        app.follow_say([])
        self.assertEqual([(c, x['on']) for c, x in said], [('VPN-OWN-705', 1), ('VPN-OWN-705', 0)])
        app2 = ov_main.App.__new__(ov_main.App)
        app2._daemon = False
        app2.say = lambda code, kv: said.append(code)
        app2.follow_say(f)
        self.assertEqual(len(said), 2, 'only the daemon says it')

    def test_pair_only_plan_says_nothing(self):
        # Nano a127 X1: the boot / bring-up builds a pair-only plan (no lanes) between two full ones - never a false «back» (on=0)
        src = open(os.path.join(PY, 'ov_main.py'), encoding='utf-8').read()
        self.assertIn("        if only is None:  # Nano a127 X1", src)
        self.assertIn("            self.follow_say(d.get('follow') or [])", src)

    def test_follow_file_and_status_flag(self):
        # a13-128: the daemon persists the following lanes (follow.json) for the status; follow_read gives them back only while the daemon lives
        import tempfile
        import ov_exec
        d = tempfile.mkdtemp()
        app = ov_main.App.__new__(ov_main.App)
        app._daemon = True
        app.say = lambda code, kv: None
        app.r = lambda name: os.path.join(d, name)

        class Ctx:
            def clock(self):
                return 123.0
        app.ctx = Ctx()
        app._pid_alive = lambda: True
        f = [{'channel': 'c4', 'tunnel': 'v1', 'via': 't1', 'dev': 'ovw1'}]
        app.follow_say([])  # the first full plan clears a stale file
        self.assertEqual(app.follow_read(), {})
        app.follow_say(f)
        self.assertEqual(app.follow_read(), {'c4': {'tunnel': 'v1', 'via': 't1', 'dev': 'ovw1'}})
        app._pid_alive = lambda: False
        self.assertEqual(app.follow_read(), {}, 'a dead daemon: no stale follow')
        app._pid_alive = lambda: True
        app.follow_say([])
        self.assertEqual(app.follow_read(), {}, 'back on its own tunnel: the file is cleared')
        ov_exec.write_json(app.r('follow.json'), {'rows': 'bad'}, sync=False)
        self.assertEqual(app.follow_read(), {}, 'a damaged file never breaks the status')

    def test_trans_view_measures_a_following_lane_through_the_pair_carrier(self):
        # a13-128 (MT6000 06.12: c4 «lost» 605-731 s while it rode the pair): carrier + ok of such a lane are the pair carrier's
        app = ov_main.App.__new__(ov_main.App)
        app._ov = {}
        model = {'tunnels': [{'id': 't1', 'active': 's1'}], 'openvpn': [], 'channels': [
            {'id': 'c1', 'role': 'pair', 'active': 't1', 'members': ['t1', 'v1']},
            {'id': 'c4', 'role': 'lane', 'active': 'v1', 'members': ['v1']}]}
        probes = {'t1': {'ok': True}, 'v1': {'ok': False}}
        v = app.trans_view(model, probes, {})
        self.assertEqual((v['channels']['c4']['carrier'], v['channels']['c4']['ok']), ('v1', False), 'not following: its own carrier')
        app._follow = {'c4': {'tunnel': 'v1', 'via': 't1', 'dev': 'ovw1'}}
        v = app.trans_view(model, probes, {})
        self.assertEqual((v['channels']['c4']['carrier'], v['channels']['c4']['ok'], v['channels']['c4']['skip']), ('t1', True, False))
        self.assertEqual(v['channels']['c1']['carrier'], 't1')
        src = open(os.path.join(LUA, 'ov_main.lua'), encoding='utf-8').read()
        for x in ("local fl=self.follow_prev or {}", "local car=(fl[c.id] and fl[c.id].via) or c.active", "function App:follow_read()",
                  "function App:follow_write(follow)", "local fol=self:follow_read()", "follow=(fol[c.id] and {via=fol[c.id].via,dev=fol[c.id].dev}) or json.null"):
            self.assertIn(x, src)

    def test_code(self):
        row = ov_codes.CODES.get('VPN-OWN-705')
        self.assertIsNotNone(row)
        self.assertEqual(row['key'], 'OWN-LANE-FOLLOWS-PAIR')

    def test_lua_twin_shape(self):
        src = open(os.path.join(LUA, 'ov_main.lua'), encoding='utf-8').read()
        for x in ('function App.ride_tables(model)', 'function App.ride_moves(committed,wanted,ride)', 'function App:follow_say(follow)',
                  'lane_follow_pair=self.settings.lane_follow_pair~=false', 'if only==nil then self:follow_say(d.follow or {}) end',"App.ride_moves(c,w,App.ride_tables(Mo.effective(model)))"):
            self.assertIn(x, src)
        msrc = open(os.path.join(LUA, 'ov_model.lua'), encoding='utf-8').read()
        self.assertIn('if #follow>0 then d.follow=follow end', msrc)
        csrc = open(os.path.join(LUA, 'ov_codes.lua'), encoding='utf-8').read()
        self.assertIn('"VPN-OWN-705","OWN-LANE-FOLLOWS-PAIR","info"', csrc)


if __name__ == '__main__':
    unittest.main()
