# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-82: the transition statistics (owner 26.11.2026: «собрать статистику, сколько по факту занимает времени все
переходы по золотому правилу; уменьшать время переходов не надо»).
- the stopwatch (ov_trans.observe / feed) over crafted event sequences: a server change with 3 tried servers, the bridge start and its
  way back, the bridge start and the walk end, a WAN drop in the middle (by the journal lines and by the tick's ctl state), two channels
  at once, a daemon restart in the middle (the unfinished one is dropped, never recorded with a bogus duration), the walk exhausted, the
  return to the primary, the owner's leave;
- the summary: per kind count / sum / max / last, the last 50 records, the Lua JSON quirks (an empty list as {}, null omitted), bounds;
- ov_main: one VPN-OWN-203 line per finished transition, the RAM copy at once, the flash copy at most once per transition and at most
  once per 10 minutes, the status field `transitions`.
Python is the reference; the Lua twin must answer alike."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_main  # noqa: E402
import ov_trans  # noqa: E402
from test_ov_stops import model_owner  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code
WALL = 1764150000


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_trans.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def norm(x):
    """None fields omitted and an empty table == an empty list (cjson), like the page reads them."""
    if isinstance(x, dict):
        if not x:
            return []
        return {k: norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [norm(v) for v in x]
    return x


def view(carrier='t1', ok=True, t1='s1', v1='h1', wan='up', bridge=None, lanes=()):
    chans = {'c1': {'carrier': carrier, 'members': ['t1', 'v1'], 'ok': ok}}
    tun = {'t1': {'server': t1, 'proto': 'wg'}, 'v1': {'server': v1, 'proto': 'ovpn'}}
    for ch, tid, sid, lok in lanes:
        chans[ch] = {'carrier': tid, 'members': [tid], 'ok': lok}
        tun[tid] = {'server': sid, 'proto': 'wg'}
    return {'wan': wan, 'bridge': bridge, 'channels': chans, 'tunnels': tun}


def O(now, **k):
    return {'o': now, 'v': view(**k)}


def E(key, n, t, **f):
    return {'e': C(key), 'n': n, 't': t, 'f': [[k, v] for k, v in sorted(f.items())]}


def A(n, t, tid, server, k, ok, **f):
    """30.11 (a12-110): one OpenVPN host attempt line VPN-OWN-290 (k = its field n, the attempt number of the episode)."""
    return {'e': C('OWN-OVPN-HOST-TRY'), 'n': n, 't': t,
            'f': [[x, v] for x, v in sorted(dict(f, tunnel=tid, server=server, n=k, ok=ok).items())]}


def run_py(steps):
    s, recs = ov_trans.new(), []
    for st in steps:
        if st.get('restart'):
            s = ov_trans.new()
        elif 'o' in st:
            recs += ov_trans.observe(s, st['o'], st['v'])
        else:
            recs += ov_trans.feed(s, st['n'], st['t'], st['e'], st['f'])
    return {'recs': recs, 'open': sorted(s['open'])}


class Twin(unittest.TestCase):
    def seq(self, steps):
        py = run_py(steps)
        if LUA:
            lua = run_lua({'op': 'seq', 'steps': steps})
            self.assertEqual(norm(lua), norm(py), 'the Lua twin differs')
        return py

    def one(self, rec, **want):
        for k, v in want.items():
            self.assertEqual(rec.get(k), v, k)


class Stopwatch(Twin):
    def test_server_change_with_three_tried_servers(self):
        r = self.seq([O(100), O(102, ok=False), O(104, ok=False), E('OWN-PROBE-FAIL', 104, 104.1, tunnel='t1'),
                      E('OWN-SERVER-CHANGE', 104, 114, tunnel='t1', server='s2', phase='ROLLED-BACK'), O(116, ok=False),
                      E('OWN-SERVER-CHANGE', 116, 126, tunnel='t1', server='s3', phase='ROLLED-BACK'),
                      E('OWN-SERVER-CHANGE', 126, 128, tunnel='t1', server='s4', phase='COMMITTED'), O(130, t1='s4')])
        self.assertEqual(len(r['recs']), 1)
        self.one(r['recs'][0], kind='server-change', channel='c1', ds=260, tried=3, bridge=0, wan=0, leave=0, again=0,
                 from_server='s1', to_server='s4', from_proto='wg', to_proto='wg', to='t1')
        self.assertEqual(r['open'], [])

    def test_bridge_start_then_the_way_back(self):
        r = self.seq([O(200), O(202, ok=False), E('OWN-HANDSHAKE-NO-TRAFFIC', 204, 204.2, tunnel='t1'),
                      E('OWN-BRIDGE', 204, 205.5, channel='c1', to='v1', phase='COMMITTED', **{'from': 't1'}),
                      O(206, carrier='v1', bridge='t1'),
                      E('OWN-SERVER-CHANGE', 206, 206.3, tunnel='t1', server='s2', phase='COMMITTED', **{'async': True}),
                      O(208, carrier='v1', bridge='t1', t1='s2'),
                      E('OWN-CHANNEL-SWITCH', 214, 214.4, channel='c1', to='t1', phase='COMMITTED', **{'from': 'v1'}),
                      O(216, t1='s2')])
        self.assertEqual([x['kind'] for x in r['recs']], ['bridge-start', 'bridge-back'])
        self.one(r['recs'][0], ds=15, to='v1', to_server='h1', to_proto='ovpn', bridge=1, tried=0)
        self.one(r['recs'][1], ds=104, to='t1', to_server='s2', from_server='s1', bridge=1, tried=1)

    def test_bridge_start_then_the_walk_end(self):
        r = self.seq([O(300), E('OWN-PROBE-FAIL', 300, 300.1, tunnel='t1'),
                      E('OWN-BRIDGE', 300, 301, channel='c1', to='v1', phase='COMMITTED', **{'from': 't1'}),
                      E('OWN-SERVER-CHANGE', 302, 312, tunnel='t1', server='s2', phase='ROLLED-BACK'),
                      E('OWN-SERVER-CHANGE', 314, 324, tunnel='t1', server='s3', phase='ROLLED-BACK'),
                      E('OWN-WALK-DONE', 330, 330, tunnel='t1', tried=3, bridge='end'), O(332, carrier='v1')])
        self.assertEqual([x['kind'] for x in r['recs']], ['bridge-start', 'bridge-end'])
        self.one(r['recs'][1], ds=300, to='v1', tried=2, bridge=1)

    def test_a_wan_drop_in_the_middle_is_not_counted(self):
        r = self.seq([O(400), E('OWN-PROBE-FAIL', 400, 400.05, tunnel='t1'), E('OWN-WAN-DOWN', 405, 405), E('OWN-WAN-BACK', 425, 425),
                      E('OWN-SERVER-CHANGE', 426, 427, tunnel='t1', server='s2', phase='COMMITTED'), O(430, t1='s2')])
        self.one(r['recs'][0], kind='server-change', ds=100, wan=1, tried=1)
        # the same by the tick's ctl state (the line WAN-BACK may be hidden behind another action code of that tick)
        r = self.seq([O(400), E('OWN-PROBE-FAIL', 400, 400.05, tunnel='t1'), O(404, ok=False, wan='down'), O(414, ok=False),
                      O(420, t1='s2')])
        self.one(r['recs'][0], kind='server-change', ds=100, wan=1)
        # the WAN still down when the channel moves: the pause runs to the end
        r = self.seq([O(400), E('OWN-PROBE-FAIL', 400, 400.05, tunnel='t1'), E('OWN-WAN-DOWN', 405, 405),
                      E('OWN-CHANNEL-SWITCH', 415, 415, channel='c1', to='v1', phase='COMMITTED', **{'from': 't1'})])
        self.one(r['recs'][0], kind='protocol-change', ds=50, wan=1)
        # never pausing = the full time (the test fails without the pause)
        r = self.seq([O(400), E('OWN-PROBE-FAIL', 400, 400.05, tunnel='t1'), O(420, t1='s2')])
        self.one(r['recs'][0], ds=200, wan=0)

    def test_two_channels_at_once(self):
        L = (('c2', 't2', 's7', False),)
        r = self.seq([O(500, lanes=(('c2', 't2', 's7', True),)), O(502, ok=False, lanes=L),
                      E('OWN-PROBE-FAIL', 502, 502.1, tunnel='t1'), E('OWN-PROBE-FAIL', 502, 502.1, tunnel='t2'),
                      E('OWN-SERVER-CHANGE', 502, 503, tunnel='t2', server='s8', lane='c2', phase='COMMITTED', **{'async': True}),
                      E('OWN-SERVER-CHANGE', 502, 506, tunnel='t1', server='s2', phase='ROLLED-BACK'),
                      O(508, ok=False, lanes=(('c2', 't2', 's8', True),)),
                      E('OWN-SERVER-CHANGE', 508, 509, tunnel='t1', server='s3', phase='COMMITTED'),
                      O(512, t1='s3', lanes=(('c2', 't2', 's8', True),))])
        self.assertEqual([(x['channel'], x['kind'], x['tried'], x['ds']) for x in r['recs']],
                         [('c2', 'server-change', 1, 60), ('c1', 'server-change', 2, 100)])

    def test_a_daemon_restart_in_the_middle_drops_the_unfinished_one(self):
        r = self.seq([O(600), E('OWN-PROBE-FAIL', 602, 602, tunnel='t1'),
                      E('OWN-SERVER-CHANGE', 602, 603, tunnel='t1', server='s2', phase='ROLLED-BACK'),
                      {'restart': True}, O(610, ok=False),
                      E('OWN-SERVER-CHANGE', 610, 611, tunnel='t1', server='s3', phase='COMMITTED'), O(615, t1='s3'),
                      E('OWN-PROBE-FAIL', 620, 620, tunnel='t1'), O(625, t1='s3')])
        self.assertEqual([(x['kind'], x['ds']) for x in r['recs']], [('recovered', 50)])
        # a restart behind the bridge: the way back is no record (its start is unknown); later failures count again
        r = self.seq([O(700), E('OWN-PROBE-FAIL', 700, 700, tunnel='t1'),
                      E('OWN-BRIDGE', 700, 701, channel='c1', to='v1', phase='COMMITTED', **{'from': 't1'}),
                      {'restart': True}, O(705, carrier='v1', bridge='t1'),
                      E('OWN-CHANNEL-SWITCH', 712, 712.5, channel='c1', to='t1', phase='COMMITTED', **{'from': 'v1'}),
                      O(714, t1='s2'), E('OWN-TX-NO-RX', 720, 720, tunnel='t1'),
                      E('OWN-CHANNEL-SWITCH', 720, 721, channel='c1', to='v1', phase='COMMITTED', **{'from': 't1'})])
        self.assertEqual([(x['kind'], x['ds']) for x in r['recs']], [('bridge-start', 10), ('protocol-change', 10)])

    def test_the_walk_exhausted_and_the_later_end(self):
        r = self.seq([O(700), E('OWN-PROBE-FAIL', 700, 700, tunnel='t1'),
                      E('OWN-SERVER-CHANGE', 700, 705, tunnel='t1', server='s2', phase='ROLLED-BACK'),
                      E('OWN-WALK-DONE', 712, 712, tunnel='t1', tried=2), O(714, ok=False), O(716, ok=False),
                      E('OWN-WALK-DONE', 730, 730, tunnel='t1', tried=2),
                      E('OWN-SERVER-CHANGE', 739, 740, tunnel='t1', server='s3', phase='COMMITTED'), O(742, t1='s3')])
        self.assertEqual([(x['kind'], x['ds'], x['tried'], x['again']) for x in r['recs']],
                         [('walk-exhausted', 120, 1, 0), ('server-change', 300, 2, 1)])  # owner 30.11: again=1 carries the episode
        # the walk end followed by the switch to the other protocol in the same tick = one protocol change
        r = self.seq([O(800), E('OWN-PROBE-FAIL', 800, 800, tunnel='t1'), E('OWN-WALK-DONE', 810, 810, tunnel='t1', tried=1),
                      E('OWN-CHANNEL-SWITCH', 810, 811, channel='c1', to='v1', phase='COMMITTED', **{'from': 't1'}),
                      O(812, carrier='v1')])
        self.assertEqual([(x['kind'], x['ds'], x['to_proto']) for x in r['recs']], [('protocol-change', 110, 'ovpn')])

    def test_the_return_to_the_primary_and_the_owner_leave(self):
        r = self.seq([O(800, carrier='v1'),
                      E('OWN-RETURN-PRIMARY', 800, 800.5, channel='c1', to='t1', phase='ROLLED-BACK', **{'from': 'v1'}),
                      E('OWN-RETURN-PRIMARY', 802, 803.5, channel='c1', to='t1', phase='COMMITTED', **{'from': 'v1'}), O(804),
                      E('OWN-SERVER-CHANGE', 900, 902, tunnel='t1', server='s2', phase='COMMITTED', leave=True), O(904, t1='s2')])
        self.assertEqual([(x['kind'], x['ds'], x['leave'], x['from'], x['to']) for x in r['recs']],
                         [('return-primary', 15, 0, 'v1', 't1'), ('server-change', 40, 1, 't1', 't1')])

    def test_reserve_maintenance_is_no_transition(self):
        # an optional server change of the pair's reserve (not the carrier) never opens a transition
        r = self.seq([O(100), E('OWN-SERVER-CHANGE', 100, 101, tunnel='v1', server=None, phase='COMMITTED'), O(104)])
        self.assertEqual(r, {'recs': [], 'open': []})

    # 30.11 (a12-110, stand -109): «tried - сколько серверов попробовано» = every real attempt; an OpenVPN attempt is its VPN-OWN-290 line
    def test_an_openvpn_golden_walk_counts_every_host_attempt(self):
        """Stand -109 30.11, the golden walk of the OpenVPN carrier v1 (bridge off): 290 n=2 h13 / n=3 h1 / n=4 h5 all ok=false, then
        159 why=tried and 203 walk-exhausted said tried=2 (only the controller's 012 asks were counted, one of them a wait). Now: 3 host
        attempts = tried 3; the 012 asks of the OpenVPN tunnel (live=pending / wait / the sync result, ovpn=true) never count, so the
        same attempt is never counted twice."""
        V = dict(carrier='v1', v1='h9')
        r = self.seq([O(100, **V), O(102, ok=False, **V), E('OWN-PROBE-FAIL', 102, 102.1, tunnel='v1'),
                      E('OWN-SERVER-CHANGE', 102, 102.2, tunnel='v1', live='pending', ovpn=True, gen=1, **{'async': True}),
                      O(110, ok=False, carrier='v1', v1=None),
                      A(112, 112.1, 'v1', 'h13', 2, False, why='silent', code='VPN-OWN-111'),
                      E('OWN-SERVER-CHANGE', 112, 112.3, tunnel='v1', live='pending', ovpn=True, gen=2, **{'async': True}),
                      A(120, 120.1, 'v1', 'h1', 3, False, why='down'),
                      E('OWN-SERVER-CHANGE', 120, 120.2, tunnel='v1', live='wait', ovpn=True, code='VPN-OWN-243'),
                      A(130, 130.1, 'v1', 'h5', 4, False, why='start'),
                      E('OWN-SERVER-CHANGE', 130, 130.2, tunnel='v1', live=False, ovpn=True),  # the sync result of the same attempt
                      E('OWN-WALK-DONE', 140, 140, tunnel='v1', why='tried', tried=3), O(142, ok=False, carrier='v1', v1=None)])
        self.assertEqual(len(r['recs']), 1)
        self.one(r['recs'][0], kind='walk-exhausted', channel='c1', **{'from': 'v1'}, from_server='h9', from_proto='ovpn', tried=3,
                 ds=380, bridge=0, again=0)
        self.assertEqual(r['open'], ['c1'])  # the outage goes on (again=1 later)

    def test_an_openvpn_attempt_never_opens_and_counts_only_its_channel(self):
        """A 290 opens nothing (a first start / a reserve's host): only an open transition counts it. A 290 of a tunnel that carries
        another channel without a transition is never counted for this channel (ov_trans._owner, both twins)."""
        r = self.seq([O(100, carrier='v1', v1='h9'), A(100, 100.1, 'v1', 'h9', 1, True),
                      A(101, 101.1, 'v1', 'h2', 1, False, why='silent'), O(104, carrier='v1', v1='h9')])
        self.assertEqual(r, {'recs': [], 'open': []})
        # the pair's OpenVPN carrier v1 fails; its OpenVPN member v2 carries a lane c2 with no transition -> a 290 of v1 counts, a 290 of
        # v2 (the lane's carrier) does not and opens nothing for c2
        lane = {'wan': 'up', 'bridge': None, 'channels': {'c1': {'carrier': 'v1', 'members': ['t1', 'v1', 'v2'], 'ok': True},
                                                           'c2': {'carrier': 'v2', 'members': ['v2'], 'ok': True}},
                'tunnels': {'t1': {'server': 's1', 'proto': 'wg'}, 'v1': {'server': 'h9', 'proto': 'ovpn'},
                            'v2': {'server': 'h20', 'proto': 'ovpn'}}}
        bad = json.loads(json.dumps(lane))
        bad['channels']['c1']['ok'] = False
        good = json.loads(json.dumps(lane))
        good['tunnels']['v1']['server'] = 'h3'
        r = self.seq([{'o': 100, 'v': lane}, {'o': 102, 'v': bad}, E('OWN-PROBE-FAIL', 102, 102.1, tunnel='v1'),
                      A(110, 110.1, 'v1', 'h2', 1, False, why='silent'),
                      A(112, 112.1, 'v2', 'h21', 1, False, why='silent'),
                      A(120, 120.1, 'v1', 'h3', 2, True), {'o': 122, 'v': good}])
        self.assertEqual([(x['channel'], x['kind'], x['tried'], x['to_server']) for x in r['recs']], [('c1', 'server-change', 2, 'h3')])
        self.assertEqual(r['open'], [])

    def test_a_background_openvpn_attempt_never_counts_for_another_walk(self):
        """Critic -110 A: a WireGuard walk of the pair's carrier t1 with a background attempt (290) of the spare OpenVPN member v1 -> tried
        counts only the WireGuard 012s; a lane c2 (members t2, v2) walks its failed t2 while its other member v2 makes a warm attempt ->
        not counted either."""
        r = self.seq([O(100), O(102, ok=False), E('OWN-PROBE-FAIL', 102, 102.1, tunnel='t1'),
                      E('OWN-SERVER-CHANGE', 104, 106, tunnel='t1', server='s2', phase='ROLLED-BACK'),
                      A(107, 107.1, 'v1', 'h4', 1, True),
                      E('OWN-SERVER-CHANGE', 108, 110, tunnel='t1', server='s3', phase='COMMITTED'), O(112, t1='s3')])
        self.assertEqual([(x['kind'], x['tried']) for x in r['recs']], [('server-change', 2)])
        lane = {'wan': 'up', 'bridge': None, 'channels': {'c2': {'carrier': 't2', 'members': ['t2', 'v2'], 'ok': True}},
                'tunnels': {'t2': {'server': 's7', 'proto': 'wg'}, 'v2': {'server': 'h20', 'proto': 'ovpn'}}}
        bad = json.loads(json.dumps(lane))
        bad['channels']['c2']['ok'] = False
        good = json.loads(json.dumps(lane))
        good['tunnels']['t2']['server'] = 's8'
        r = self.seq([{'o': 100, 'v': lane}, {'o': 102, 'v': bad}, E('OWN-PROBE-FAIL', 102, 102.1, tunnel='t2'),
                      A(104, 104.1, 'v2', 'h21', 1, False, why='silent'),
                      E('OWN-SERVER-CHANGE', 105, 106, tunnel='t2', server='s8', lane='c2', phase='COMMITTED', **{'async': True}),
                      {'o': 108, 'v': good}])
        self.assertEqual([(x['channel'], x['kind'], x['tried']) for x in r['recs']], [('c2', 'server-change', 1)])

    def test_a_wireguard_then_openvpn_episode_counts_every_real_attempt(self):
        """Owner decision 30.11 ~15:20: an episode that walked every WireGuard server of the failed carrier t1 (3 changes, one of them
        asynchronous) and then OpenVPN v1 (2 host attempts after the walk end VPN-OWN-159) until v1 carried = tried 5 (WG 3 · OpenVPN 2);
        a background attempt of v1 BEFORE the walk end is no attempt of the episode. With a tick between the walk end and the switch
        (walk-exhausted) the continuation (again=1) carries the episode: 3, then 5."""
        head = [O(100), O(102, ok=False), E('OWN-PROBE-FAIL', 102, 102.1, tunnel='t1'), A(103, 103.1, 'v1', 'h1', 1, False, why='silent'),
                E('OWN-SERVER-CHANGE', 104, 106, tunnel='t1', server='s2', phase='ROLLED-BACK'),
                E('OWN-SERVER-CHANGE', 106, 107, tunnel='t1', server='s3', phase='COMMITTED', **{'async': True}),
                E('OWN-SERVER-CHANGE', 108, 110, tunnel='t1', server='s4', phase='ROLLED-BACK'),
                E('OWN-WALK-DONE', 112, 112, tunnel='t1', why='tried', tried=3)]
        tail = [A(113, 113.1, 'v1', 'h2', 2, False, why='silent'), A(118, 118.1, 'v1', 'h3', 3, True),
                E('OWN-CHANNEL-SWITCH', 120, 120.5, channel='c1', to='v1', phase='COMMITTED', **{'from': 't1'}), O(122, carrier='v1', v1='h3')]
        r = self.seq(head + tail)
        self.assertEqual([(x['kind'], x['tried'], x['tried_wg'], x['tried_ovpn'], x['ds'], x['again']) for x in r['recs']],
                         [('protocol-change', 5, 3, 2, 185, 0)])
        self.one(r['recs'][0], to='v1', to_proto='ovpn', from_proto='wg')
        r = self.seq(head + [O(114, ok=False)] + tail)
        self.assertEqual([(x['kind'], x['tried'], x['tried_wg'], x['tried_ovpn'], x['ds'], x['again']) for x in r['recs']],
                         [('walk-exhausted', 3, 3, 0, 100, 0), ('protocol-change', 5, 3, 2, 85, 1)])
        # the journal line and the summary carry the split (both twins: the Summary case compares them)
        f = dict(ov_trans.fields(r['recs'][1]))
        self.assertEqual((f['tried'], f['tried_wg'], f['tried_ovpn']), (5, 3, 2))
        sm = ov_trans.add(ov_trans.summary_new(), r['recs'][1], WALL)
        self.assertEqual({k: sm['recent'][-1][k] for k in ('n', 'nw', 'no')}, {'n': 5, 'nw': 3, 'no': 2})
        self.assertEqual(ov_trans.summary_clean(json.loads(json.dumps(sm))), sm)

    def test_a_wan_outage_after_the_walk_end_is_not_in_the_walk_exhausted_record(self):
        """Mutation test of -110 (a8ea18590): the walk-exhausted record ends at the walk end - a WAN outage that began after it is neither
        its pause nor its wan=1; the continuation (again=1) pauses from the outage on."""
        r = self.seq([O(100), E('OWN-PROBE-FAIL', 100, 100, tunnel='t1'), E('OWN-WALK-DONE', 103, 103, tunnel='t1', tried=1),
                      E('OWN-WAN-DOWN', 105, 105), O(114, ok=False, wan='down'), E('OWN-WAN-BACK', 120, 120), O(125, t1='s2')])
        self.assertEqual([(x['kind'], x['ds'], x['wan'], x['again']) for x in r['recs']],
                         [('walk-exhausted', 30, 0, 0), ('server-change', 70, 1, 1)])  # 103 -> 125 minus the WAN 105 .. 120
        # a WAN window inside the record still pauses it (and says wan=1); a WAN down already at the start counts from the start
        r = self.seq([O(100), E('OWN-WAN-DOWN', 99, 99), E('OWN-PROBE-FAIL', 100, 100, tunnel='t1'), E('OWN-WAN-BACK', 104, 104), O(110, t1='s2')])
        self.assertEqual([(x['ds'], x['wan']) for x in r['recs']], [(60, 1)])

    def test_the_openvpn_walk_behind_the_bridge_counts_its_host_attempts(self):
        """Bridge on: the OpenVPN carrier v1 fails, the LAN goes through the WireGuard member t1 at once (bridge-start), the walk of v1
        goes on behind the bridge - its 290 lines are its tried; the way back (034 COMMITTED to v1) = bridge-back tried=2."""
        r = self.seq([O(200, carrier='v1', v1='h9'), E('OWN-PROBE-FAIL', 202, 202.1, tunnel='v1'),
                      E('OWN-BRIDGE', 202, 202.5, channel='c1', to='t1', phase='COMMITTED', **{'from': 'v1'}),
                      O(204, carrier='t1', bridge='v1', v1=None),
                      E('OWN-SERVER-CHANGE', 204, 204.2, tunnel='v1', live='pending', ovpn=True, gen=3, **{'async': True}),
                      A(210, 210.1, 'v1', 'h13', 1, False, why='silent'),
                      E('OWN-SERVER-CHANGE', 210, 210.2, tunnel='v1', live='pending', ovpn=True, gen=4, **{'async': True}),
                      A(218, 218.1, 'v1', 'h1', 2, True),
                      O(220, carrier='t1', bridge='v1', v1='h1'),
                      E('OWN-CHANNEL-SWITCH', 221, 221.5, channel='c1', to='v1', phase='COMMITTED', **{'from': 't1'}),
                      O(222, carrier='v1', v1='h1')])
        self.assertEqual([(x['kind'], x['tried'], x['bridge'], x['ds']) for x in r['recs']], [('bridge-start', 0, 1, 5), ('bridge-back', 2, 1, 195)])
        self.one(r['recs'][1], from_server='h9', to_server='h1', to='v1', to_proto='ovpn')


def recs(n):
    out = []
    for i in range(n):
        out.append({'kind': ov_trans.KINDS[i % 3], 'channel': 'c1', 'from': 't1', 'from_server': 's%d' % i, 'from_proto': 'wg',
                    'to': 'v1' if i % 3 else 't1', 'to_server': None if i % 2 else 'x' * 40, 'to_proto': 'ovpn',
                    'ds': 10 * i + 3, 'tried': i % 4, 'bridge': i % 2, 'wan': 0, 'leave': 0, 'again': 0})
    return out


class Summary(Twin):
    CASE = {'op': 'sum', 'wall': WALL,
            'clean': [{'v': 1, 'kinds': {}, 'recent': {}}, 'damaged', {'v': 2, 'kinds': {'server-change': {'n': 1}}},
                      {'v': 1, 'kinds': {'server-change': {'n': 2, 'sum': 30, 'max': 20, 'last': 10, 'lw': WALL}, 'bogus': {'n': 1},
                                         'recovered': {'n': 0}, 'bridge-end': {'n': -1}},
                       'recent': [{'k': 'server-change', 'ds': 10, 'f': 't1<b>', 'n': 2, 'b': 1, 'wan': 'yes'}, {'k': 'nope', 'ds': 1},
                                  {'k': 'recovered', 'ds': -4}] + [{'k': 'recovered', 'ds': i} for i in range(60)]}],
            'add': recs(55),
            'due': [[None, 5, True], [None, 5, False], [100, 650, True], [100, 699, True], [100, 700, True], [100, 50, True]]}

    def test_the_summary_is_bounded_and_the_twins_agree(self):
        c = self.CASE
        py = {'clean': [ov_trans.summary_clean(x) for x in c['clean']], 'due': [ov_trans.flash_due(*d) for d in c['due']]}
        sm = ov_trans.summary_new()
        for r in c['add']:
            ov_trans.add(sm, r, WALL)
        py.update(sum=sm, rows=ov_trans.rows(sm), fields=[ov_trans.fields(r) for r in c['add'][:3]],
                  again=ov_trans.summary_clean(json.loads(json.dumps(sm))))
        if LUA:
            self.assertEqual(norm(run_lua(c)), norm(json.loads(json.dumps(py))), 'the Lua twin differs')
        e = ov_trans.summary_new()
        self.assertEqual(py['clean'][:3], [e, e, e])
        k = py['clean'][3]
        self.assertEqual(k['kinds'], {'server-change': {'n': 2, 'sum': 30, 'max': 20, 'last': 10, 'lw': WALL}})
        self.assertEqual(len(k['recent']), 50)
        self.assertEqual(k['recent'][-1], {'k': 'recovered', 'ds': 59})
        self.assertEqual(py['due'], [True, False, False, False, True, True])
        self.assertEqual(len(sm['recent']), ov_trans.KEEP)
        self.assertEqual(sm['recent'][0]['fs'], 's5')  # the oldest 5 dropped
        self.assertNotIn('ts', sm['recent'][-2])  # i=53: to_server None -> omitted
        self.assertEqual(len(sm['recent'][-1]['ts']), 32)  # an id is cut to 32 characters
        sc = sm['kinds']['server-change']  # i = 0, 3, .., 54: 19 records
        self.assertEqual((sc['n'], sc['sum'], sc['max'], sc['last'], sc['lw']), (19, sum(10 * i + 3 for i in range(0, 55, 3)), 543, 543, WALL))
        rows = py['rows']
        self.assertEqual([x['kind'] for x in rows['kinds']], ['server-change', 'protocol-change', 'bridge-start'])
        self.assertEqual(rows['kinds'][0]['avg_ds'], sc['sum'] // 19)
        self.assertEqual(rows['total'], 55)
        self.assertEqual(len(rows['recent']), ov_trans.SHOW)
        self.assertEqual(rows['recent'][0]['ds'], 543)  # newest first
        self.assertEqual(py['again'], sm)  # a written summary reads back the same
        self.assertEqual(py['fields'][1][7], ['seconds', '1.3'])
        self.assertEqual(py['fields'][0][6], ['proto', 'wg/ovpn'])
        self.assertLess(len(json.dumps(sm)), 16000)  # bounded on flash

    def test_a_damaged_summary_reads_alike_in_both_twins(self):
        """Mutation test of -110 (a8ea18590): a flag true is no 1 (Lua drops it), an integral float is the integer (Lua cannot tell 2.0
        from 2), a fractional one is dropped, an id is cut per UTF-8 byte - both twins read a damaged file the same way."""
        bad = {'v': 1, 'kinds': {'server-change': {'n': 2.0, 'sum': 30.0, 'max': 20, 'last': 10.5, 'lw': 5.0}, 'recovered': {'n': True}},
               'recent': [{'k': 'recovered', 'ds': 10.0, 'b': True, 'wan': 1.0, 'lv': 1, 'ag': False, 'n': 2.0, 'nw': 1.5, 'f': 'ч1x', 'w': 7},
                          {'k': 'recovered', 'ds': 1.5}, {'k': 'recovered', 'ds': True}]}
        py = ov_trans.summary_clean(json.loads(json.dumps(bad)))
        self.assertEqual(py['kinds'], {'server-change': {'n': 2, 'sum': 30, 'max': 20, 'last': 0, 'lw': 5}})
        self.assertEqual(py['recent'], [{'k': 'recovered', 'ds': 10, 'wan': 1, 'lv': 1, 'n': 2, 'f': '__1x', 'w': 7}])  # ч = 2 bytes
        self.assertIsInstance(py['recent'][0]['ds'], int)
        if LUA:
            lu = run_lua({'op': 'sum', 'clean': [bad], 'add': [], 'due': [], 'wall': WALL})
            self.assertEqual(norm(lu['clean'][0]), norm(json.loads(json.dumps(py))), 'the Lua twin differs')

    def test_149_the_whole_day_of_the_pair(self):
        """a13-149 (owner 22.12 «всю статистику верно»): 130 transitions of a day are 130 (it was «>= 50»), the lanes apart, per kind; the
        rows survive a save; more than DAY_KEEP = «at least»; the first day after the update too"""
        now, sm = 1764600000, ov_trans.summary_new()
        calls = []
        for i in range(130):
            rec = {'kind': 'server-change' if i % 2 else 'provider-return', 'channel': 'c1' if i % 5 else 'c2', 'ds': 10 + i, 'tried': 1, 'bridge': 0, 'wan': 0, 'leave': 0, 'again': 0}
            calls.append([rec, now - 80000 + i * 600])
            ov_trans.add(sm, *calls[-1])
        sm = ov_trans.summary_clean(json.loads(json.dumps(sm)))
        d = ov_trans.rows(sm, now, 'c1')['day']
        self.assertEqual((d['n'], d['lanes'], d['partial']), (104, 26, False))
        # Codex r6 #7: a walk without an answer / the same server that answered again are records, no switches
        s2 = ov_trans.summary_clean(json.loads(json.dumps(sm)))
        for k in ov_trans.STAY:
            ov_trans.add(s2, dict(calls[1][0], kind=k, ds=5000), now - 5)
        d2 = ov_trans.rows(s2, now, 'c1')['day']
        self.assertEqual((d2['n'], d2['sum_ds'], d2['max_ds'], len(d2['kinds']), d2['gap_ds']), (d['n'], d['sum_ds'], d['max_ds'], 2 + len(ov_trans.STAY), d['gap_ds'] + 5000 * len(ov_trans.STAY)))
        self.assertEqual([(k['kind'], k['n']) for k in d['kinds']], [('server-change', 52), ('provider-return', 52)])
        self.assertEqual(d['gap_ds'], sum(10 + i for i in range(130) if i % 5 and i % 2))  # the ways back never count as «without internet»
        self.assertEqual(len(sm['recent']), ov_trans.KEEP)
        old = {k: v for k, v in sm.items() if k not in ('d', 'dp')}
        self.assertEqual((ov_trans.rows(ov_trans.summary_clean(old), now)['day']['n'], ov_trans.rows(ov_trans.summary_clean(old), now)['day']['partial']), (50, True))
        big = ov_trans.summary_new()
        for i in range(ov_trans.DAY_KEEP + 5):
            ov_trans.add(big, calls[1][0], now - 1000 + i)
        self.assertEqual((ov_trans.day(big, now)['n'], ov_trans.day(big, now)['partial']), (ov_trans.DAY_KEEP, True))
        if LUA:
            src = ("package.path=arg[1]..'/?.lua;'..package.path;local T=require('ov_trans');local j=require('cjson');local c=j.decode(io.read('*a'));"
                   "local sm=T.summary_new();for _,x in ipairs(c.calls) do T.add(sm,x[1],x[2]) end;sm=T.summary_clean(j.decode(j.encode(sm)));"
                   "local d=T.rows(sm,c.now,'c1').day;print(j.encode({d,T.rows(T.summary_clean(c.old),c.now).day}))")
            r = subprocess.run([LUA, '-e', "arg={[1]='%s'} %s" % (LIBLUA.as_posix(), src)], input=json.dumps({'calls': calls, 'now': now, 'old': old}),
                               capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr[-600:])
            got = json.loads(r.stdout)
            self.assertEqual(got[0], json.loads(json.dumps(d)))
            self.assertEqual((got[1]['n'], got[1]['partial']), (50, True))

    def test_the_day_counts_every_kept_record(self):
        """E82-08 (review -82): «За 24 часа» from every kept record (KEEP), not the SHOW listed: 25 of the day -> 25; older than the day and
        without a wall time are not counted; a bridge / a way back is no time without internet; a full store whose oldest record is of
        the same day = partial («>= n»); both twins."""
        now = WALL + 100000
        day_rec = [{'k': 'server-change', 'ds': 40, 'w': now - 60 * i} for i in range(25)]
        old = [{'k': 'server-change', 'ds': 70, 'w': now - 86400 - i} for i in range(3)] + [{'k': 'recovered', 'ds': 9}]
        extra = [{'k': 'bridge-start', 'ds': 11, 'w': now - 5, 'b': 1}, {'k': 'bridge-back', 'ds': 13, 'w': now - 4},
                 {'k': 'return-primary', 'ds': 17, 'w': now - 3}]
        # A wall-clock correction must not pull future switches into the current day.
        extra.append({'k': 'server-change', 'ds': 77, 'w': now + 60})
        sm1 = {'v': 1, 'kinds': {}, 'recent': old + day_rec + extra}
        full = {'v': 1, 'kinds': {}, 'recent': [{'k': 'server-change', 'ds': 10, 'w': now - 10 * i} for i in range(60)][::-1]}
        cases = [{'sm': sm1, 'now': now}, {'sm': full, 'now': now}, {'sm': {'v': 1, 'kinds': {}, 'recent': []}, 'now': now},
                 {'sm': full, 'now': now + 86400 + 600}]
        py = [ov_trans.rows(ov_trans.summary_clean(c['sm']), c['now'])['day'] for c in cases]
        # a12-110 golden3 X5: the bridge-start's ds is the DARK time from the verdict to the bridge - it counts (the way back / return never)
        self.assertEqual(py[0], {'n': 28, 'sum_ds': 25 * 40 + 11 + 13 + 17, 'gap_ds': 25 * 40 + 11, 'partial': False, 'max_ds': 40, 'lanes': 0,
                                 'kinds': [{'kind': 'server-change', 'n': 25, 'avg_ds': 40, 'max_ds': 40}, {'kind': 'bridge-start', 'n': 1, 'avg_ds': 11, 'max_ds': 11},
                                           {'kind': 'bridge-back', 'n': 1, 'avg_ds': 13, 'max_ds': 13}, {'kind': 'return-primary', 'n': 1, 'avg_ds': 17, 'max_ds': 17}]})
        self.assertEqual(len(ov_trans.rows(ov_trans.summary_clean(sm1), now)['recent']), ov_trans.SHOW, 'the status still lists 10')
        self.assertEqual({k: v for k, v in py[1].items() if k != 'kinds'}, {'n': ov_trans.KEEP, 'sum_ds': 500, 'gap_ds': 500, 'partial': True, 'max_ds': 10, 'lanes': 0})
        self.assertEqual(py[2], {'n': 0, 'sum_ds': 0, 'gap_ds': 0, 'partial': False, 'max_ds': 0, 'lanes': 0, 'kinds': []})
        self.assertEqual(py[3], {'n': 0, 'sum_ds': 0, 'gap_ds': 0, 'partial': False, 'max_ds': 0, 'lanes': 0, 'kinds': []})
        self.assertNotIn('day', ov_trans.rows(ov_trans.summary_clean(sm1)), 'no wall clock given: no day (the old callers)')
        if LUA:
            c = dict(self.CASE, day=cases)
            self.assertEqual(norm(run_lua(c)['day']), norm(json.loads(json.dumps(py))), 'the Lua twin differs')

    def test_the_journal_line(self):
        line = ov_main.ov_journal.line(C('OWN-TRANSITION'), ov_trans.fields(recs(2)[1]))
        self.assertEqual(line, 'VPN-OWN-203 kind=protocol-change channel=c1 from=t1 from_server=s1 to=v1 to_server=- proto=wg/ovpn '
                               'seconds=1.3 tried=1 tried_wg=0 tried_ovpn=0 bridge=1 wan=0 leave=0 again=0')  # a12-110: + the split
        self.assertEqual(ov_codes.CODES['VPN-OWN-203']['class'], 'info')


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.conf, self.ram, self.root = (os.path.join(self.d, x) for x in ('conf', 'ram', 'root'))
        for x in (self.conf, self.ram, self.root):
            os.makedirs(x)

    def app(self, clock, out=None):
        app = ov_main.App(self.conf, self.ram, out=out or (lambda _l: None))
        app.root = self.root
        app.ctx.clock = lambda: clock[0]
        app.ctx.wall = lambda: WALL
        app.settings['clock'] = 'trusted'
        app.ctx.run = lambda args, *a, **k: (0, '{"up": false}', '') if args[0] == 'ubus' else (1, '', '')
        return app


def M(active='s1'):
    m = model_owner(4)
    m['tunnels'][0]['active'] = active
    return m


def S(t, ok=True, active='s1'):
    return {'t': t, 'model': M(active), 'probes': {'t1': {'ok': ok}}, 'st': {'wan': 'up'}}


def SAY(t, key, **f):
    return {'t': t, 'e': C(key), 'f': [[k, v] for k, v in sorted(f.items())]}


# a12-103 flash (owner 29.11 «гарантия после обрыва»): every finished transition goes to flash AT ONCE (under the wear cap ov_tlog.HOUR_CAP);
# before, only the first one did and the next ones waited up to FLASH_EVERY s in RAM (a power cut lost them)
STEPS = [S(100), S(102, False), SAY(102.5, 'OWN-PROBE-FAIL', tunnel='t1'), S(110, True, 's2'),  # 1st: flash at once
         S(200, False, 's2'), SAY(200.5, 'OWN-PROBE-FAIL', tunnel='t1'), S(206, True, 's3'),  # 2nd: 96 s later - flash at once too
         S(300, True, 's3'),  # nothing new
         S(710, True, 's3'),  # nothing new in RAM: no write
         S(720, False, 's3'), SAY(720.5, 'OWN-PROBE-FAIL', tunnel='t1'), S(724, True, 's4'),  # 3rd: 14 s after - flash at once
         {'t': 730, 'restart': True}, S(740, True, 's4')]  # a new daemon: the RAM copy newer than flash goes to flash at its first tick


class AppLevel(Base):
    def run_py(self):
        clock = [0]
        app = self.app(clock)
        app._trans = ov_trans.new()
        snaps = []
        for st in STEPS:
            clock[0] = st['t']
            if 'model' in st:
                app.trans_observe(st['model'], st['probes'], st['st'], st['t'])
            elif st.get('restart'):
                app = self.app(clock)
                app._trans = ov_trans.new()
            else:
                app.say(st['e'], st['f'])
            fl = ov_main.ov_exec.read_json(app.p('transitions.json'))
            rm = ov_main.ov_exec.read_json(app.r('transitions.json'))
            snaps.append({'flash': ov_trans.summary_clean(fl)['kinds'] if fl else None,
                          'ram': ov_trans.summary_clean(rm)['kinds'] if rm else None})
        lines = []
        with open(app.r('events.log')) as f:
            for x in f:
                if ' VPN-OWN-203 ' in x:
                    lines.append(x.split(' ', 1)[1].rstrip('\n'))
        return {'lines': lines, 'snaps': snaps}

    def test_lines_ram_at_once_flash_batched(self):
        py = self.run_py()
        n = [(x['flash'] or {}).get('server-change', {}).get('n') for x in py['snaps']]
        r = [(x['ram'] or {}).get('server-change', {}).get('n') for x in py['snaps']]
        self.assertEqual(r, [None, None, None, 1, 1, 1, 2, 2, 2, 2, 2, 3, 3, 3])
        self.assertEqual(n, [None, None, None, 1, 1, 1, 2, 2, 2, 2, 2, 3, 3, 3])  # a12-103 flash: = RAM (each record at once)
        self.assertEqual(py['lines'], [
            'VPN-OWN-203 kind=server-change channel=c1 from=t1 from_server=s1 to=t1 to_server=s2 proto=wg/wg seconds=8.0 tried=0 tried_wg=0 tried_ovpn=0 '
            'bridge=0 wan=0 leave=0 again=0',
            'VPN-OWN-203 kind=server-change channel=c1 from=t1 from_server=s2 to=t1 to_server=s3 proto=wg/wg seconds=6.0 tried=0 tried_wg=0 tried_ovpn=0 '
            'bridge=0 wan=0 leave=0 again=0',
            'VPN-OWN-203 kind=server-change channel=c1 from=t1 from_server=s3 to=t1 to_server=s4 proto=wg/wg seconds=4.0 tried=0 tried_wg=0 tried_ovpn=0 '
            'bridge=0 wan=0 leave=0 again=0'])
        sm = ov_trans.summary_clean(ov_main.ov_exec.read_json(os.path.join(self.ram, 'transitions.json')))
        self.assertEqual(sm['kinds']['server-change'], {'n': 3, 'sum': 180, 'max': 80, 'last': 40, 'lw': WALL})
        if LUA:
            shutil.rmtree(self.conf)
            shutil.rmtree(self.ram)
            os.makedirs(self.conf)
            os.makedirs(self.ram)
            lua = run_lua({'op': 'app', 'conf': self.conf, 'ram': self.ram, 'root': self.root, 'wall': WALL, 'steps': STEPS})
            self.assertEqual(norm(lua), norm(py), 'the Lua twin differs')

    def test_only_the_daemon_times(self):
        clock = [100]
        app = self.app(clock)
        self.assertIsNone(app._trans)  # an owner command / the status never opens a transition
        app.trans_observe(M(), {'t1': {'ok': False}}, {'wan': 'up'}, 100)
        app.say(C('OWN-PROBE-FAIL'), [['tunnel', 't1']])
        app.trans_observe(M('s2'), {'t1': {'ok': True}}, {'wan': 'up'}, 104)
        self.assertFalse(os.path.exists(app.r('transitions.json')))
        src = Path(ov_main.__file__).read_text(encoding='utf-8')
        self.assertIn('self._daemon = True\n        self._trans = ov_trans.new()', src)

    def test_the_tick_observes_after_the_probes_and_before_decide(self):
        # a source check of both twins (cmd_tick needs a kernel to run): the observation sits between ov_health.adjust and ov_ctl.decide
        for path, adj, obs, dec in ((Path(ov_main.__file__), 'probes = ov_health.adjust(probes, info, window)',
                                     'self.trans_observe(model, probes, st, now)', 'act, st = ov_provctl.decide_providers(model, st, probes, now, cfg, wan, facts)'),  # a12-111 D: = ov_ctl.decide without a reserve
                                    (LIBLUA / 'ov_main.lua', 'probes=H.adjust(probes,info,window)', 'self:trans_observe(model,probes,st,now)',
                                     'act,st=PC.decide_providers(model,st,probes,now,cfg,wan,facts)')):
            src = path.read_text(encoding='utf-8')
            self.assertEqual(src.count(obs), 1, path)
            self.assertLess(src.index(adj), src.index(obs), path)
            self.assertLess(src.index(obs), src.index(dec), path)
            # owner 02.12: no source-size limits - only the ORDER is checked (probes adjusted -> observe -> decide); the former distance cap (6000) is gone

    def test_the_status_field(self):
        sm = ov_trans.summary_new()
        for r in recs(4):
            ov_trans.add(sm, r, WALL)
        ov_main.ov_exec.write_json(os.path.join(self.conf, 'transitions.json'), sm, sync=False)
        with open(os.path.join(self.conf, 'model.json'), 'w') as f:
            json.dump(model_owner(3), f)
        out = []
        self.app([5000.25], out.append).cmd_status()
        py = json.loads(out[-1])['transitions']
        self.assertEqual(set(py['day']), {'n', 'sum_ds', 'gap_ds', 'partial', 'max_ds', 'lanes', 'kinds'})  # E82-08: the 24 h summary (test_the_day_counts_every_kept_record)
        self.assertEqual({k: v for k, v in py.items() if k != 'day'}, json.loads(json.dumps(ov_trans.rows(sm))))
        self.assertEqual([x['kind'] for x in py['kinds']], ['server-change', 'protocol-change', 'bridge-start'])
        self.assertEqual(py['kinds'][0], {'kind': 'server-change', 'n': 2, 'avg_ds': 18, 'max_ds': 33, 'last_ds': 33, 'last_wall': WALL})
        if LUA:
            lua = run_lua({'op': 'status', 'conf': self.conf, 'ram': self.ram, 'root': self.root, 'wall': WALL})
            self.assertEqual(norm(lua['transitions']), norm(py), 'the Lua twin differs')
        # nothing recorded yet: an empty table, never a crash
        os.remove(os.path.join(self.conf, 'transitions.json'))
        out = []
        self.app([5000.25], out.append).cmd_status()
        self.assertEqual(json.loads(out[-1])['transitions'], {'kinds': [], 'recent': [], 'total': 0, 'day': {'n': 0, 'sum_ds': 0, 'gap_ds': 0, 'partial': False, 'max_ds': 0, 'lanes': 0, 'kinds': []}})
        if LUA:
            lua = run_lua({'op': 'status', 'conf': self.conf, 'ram': self.ram, 'root': self.root, 'wall': WALL})
            self.assertEqual(norm(lua['transitions']), norm({'kinds': [], 'recent': [], 'total': 0, 'day': {'n': 0, 'sum_ds': 0, 'gap_ds': 0, 'partial': False, 'max_ds': 0, 'lanes': 0, 'kinds': []}}))

    def test_the_page_fields_of_the_information_module(self):
        # a12-82 (the page's ONE information module, owner 26.11 decisions 22-26): read-only status fields - the display name of a server
        # (label, else the GL name), the hold of every channel (ov_model.hold_of), the networks left «direct» (direct_ifaces). Both twins.
        m = model_owner(3)
        m['servers'][0]['label'] = 'Мой сервер'
        m['servers'][1]['name'] = 'de-fra-wg-002'
        m['channels'][0]['hold'] = {'on': True, 'country': 'de', 'leave': True, 'after': 30, 'to': ['pl']}
        m['openvpn'][0]['servers'] = [{'id': 'h1', 'host': '192.0.2.11', 'port': 1194, 'proto': 'udp', 'country': 'de', 'name': 'de-ov-1'},
                                      {'id': 'h2', 'host': '192.0.2.12', 'port': 1194, 'proto': 'udp', 'country': 'nl', 'enabled': False}]
        with open(os.path.join(self.conf, 'model.json'), 'w') as f:
            json.dump(m, f)
        with open(os.path.join(self.conf, 'settings.json'), 'w') as f:
            json.dump({'direct_ifaces': ['br-guest']}, f)
        out = []
        self.app([5000.25], out.append).cmd_status()
        py = json.loads(out[-1])
        self.assertEqual([s.get('name') for s in py['servers']], ['Мой сервер', 'de-fra-wg-002', None])
        self.assertEqual(py['holds'], [{'channel': 'c1', 'role': 'pair', 'on': True, 'country': 'de', 'leave': True, 'after': 30}])
        self.assertEqual(py['settings']['direct_ifaces'], ['br-guest'])
        self.assertEqual(py['hosts'], [{'id': 'h1', 'entry': 'v1', 'name': 'de-ov-1', 'host': '192.0.2.11', 'country': 'de', 'enabled': True},
                                       {'id': 'h2', 'entry': 'v1', 'name': None, 'host': '192.0.2.12', 'country': 'nl', 'enabled': False}])
        if LUA:
            lua = run_lua({'op': 'status', 'conf': self.conf, 'ram': self.ram, 'root': self.root, 'wall': WALL})
            for k in ('servers', 'holds', 'hosts'):
                self.assertEqual(norm(lua[k]), norm(py[k]), k)
            self.assertEqual(norm(lua['settings']['direct_ifaces']), ['br-guest'])
        # a channel without a hold: on=False, never a crash; no direct network = an empty list
        m['channels'][0].pop('hold')
        with open(os.path.join(self.conf, 'model.json'), 'w') as f:
            json.dump(m, f)
        os.remove(os.path.join(self.conf, 'settings.json'))
        out = []
        self.app([5000.25], out.append).cmd_status()
        py = json.loads(out[-1])
        self.assertEqual(py['holds'], [{'channel': 'c1', 'role': 'pair', 'on': False, 'country': None, 'leave': False, 'after': None}])
        self.assertEqual(py['settings']['direct_ifaces'], [])
        if LUA:
            lua = run_lua({'op': 'status', 'conf': self.conf, 'ram': self.ram, 'root': self.root, 'wall': WALL})
            self.assertEqual(norm(lua['holds']), norm(py['holds']))
            self.assertEqual(norm(lua['settings']['direct_ifaces']), [])


if __name__ == '__main__':
    unittest.main()
