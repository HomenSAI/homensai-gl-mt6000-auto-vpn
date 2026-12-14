# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-137 «единое ядро данных» (owner 12.12), the App side, both twins on the same files (the Twins harness of test_ov_a82m):
- the daemon writes the ONE state (state.json in RAM, meta.seq grows, source daemon); the rpc ownvpn_state answers it with age_s / fresh;
- no daemon alive while the mode is on = the written state is stale (headline nodata, reason daemon), never a green lamp;
- the mode off (no daemon) = a state built now and written nowhere (source rpc, no state.json, no wear file) - the poll writes nothing;
- O15: the request id of the one command entry - a repeated rid answers the stored answer (the action ran once), a rid claimed by a run
  that gave no answer (the Lua crash before the Python fallback) is refused (busy, why rid), a busy answer frees the claim;
- the retiring daemon finishes a pending off (off_finish_retire: consent cleared, the boot service removed without `stop`, marker gone);
- O7: part journal answers the stable cursor;
- Lua = Python: the App of both twins builds the SAME state on the same files (the daemon's written state and the mode-off rpc answer),
  the process fields (pid, boot, made_at, up, the clock-bound ages) and the console detail aside."""
import copy
import json
import os
from pathlib import Path
import unittest

import test_ov_glui111 as G
import test_ov_ui94 as U

import ov_main  # noqa: E402
import ov_mode  # noqa: E402

C = ov_main.C
WV = ov_mode.WARNING_VERSION


def events(ram):
    p = Path(ram, 'events.log')
    return p.read_text(encoding='utf-8') if p.exists() else ''


class StateFile(U.Base):
    def test_the_daemon_writes_the_state_and_the_rpc_serves_it(self):
        calls = [['daemon'], ['call', 'state_publish', True], ['filej', 'ram:core-state.json'], ['call', 'state_publish'],
                 ['call', 'state_publish', True], ['filej', 'ram:core-state.json'], ['reinit'], ['rpcfull', 'ownvpn_state', {}]]
        for twin, a, _, ram, _ in self.both(self.on, calls):
            r = a['results']
            self.assertEqual(r[1], [True], twin)
            s1 = r[2][0]
            self.assertEqual((s1['meta']['seq'], s1['meta']['source'], s1['meta']['v']), (1, 'daemon', 1), twin)
            self.assertEqual(r[3], [None], (twin, 'MIN_GAP: the second write of the same second waits'))
            self.assertEqual(r[5][0]['meta']['seq'], 2, twin)
            for k in ('headline', 'mode', 'pair', 'lanes', 'servers', 'ovpn_hosts', 'stats24', 'journal', 'detail'):
                self.assertIn(k, s1, (twin, k))
            s = r[7][0]
            # the mode is on and no daemon is alive (no daemon.pid of a live module daemon): the state is not fresh
            self.assertEqual((s['meta']['fresh'], s['meta']['stale_reason']), (False, 'daemon'), twin)
            self.assertEqual(s['headline']['level'], 'nodata', twin)
            self.assertEqual(s['meta']['age_s'], 0, twin)

    def test_the_mode_off_answers_a_state_built_now_and_writes_nothing(self):
        calls = [['rpcfull', 'ownvpn_state', {}], ['filej', 'ram:core-state.json'], ['filej', 'ram:rid.json']]
        for twin, a, _, ram, _ in self.both(lambda c, r, o: self.on(c, r, o, mode='off'), calls):
            r = a['results']
            s = r[0][0]
            self.assertEqual((s['meta']['source'], s['meta']['fresh']), ('rpc', True), twin)
            self.assertEqual(s['mode']['raw'], 'off', twin)
            self.assertEqual((r[1], r[2]), ([None], [None]), (twin, 'nothing written'))
            self.assertFalse(os.path.exists(os.path.join(ram, 'flash-wear.json')), (twin, 'the wear read writes nothing'))

    def test_the_parts_are_answered(self):
        calls = [['rpcfull', 'ownvpn_state', {'part': 'journal', 'period': '6h'}], ['rpcfull', 'ownvpn_state', {'part': 'news'}],
                 ['rpcfull', 'ownvpn_state', {'part': 'lane:nope'}]]

        def prep(conf, ram, root):
            self.on(conf, ram, root, mode='off')
            self.put(ram, 'clock-synced', '1')
        for twin, a, _, _, _ in self.both(prep, calls):
            r = a['results']
            j = r[0][0]
            self.assertIn('cursor', j, twin)
            self.assertIn('rows', j, twin)
            self.assertTrue(r[1][0]['done'], twin)
            self.assertEqual((r[2][0]['done'], r[2][0]['code']), (False, C('OWN-LANE-LIST-REFUSED')), twin)


class RequestId(U.Base):
    def test_a_repeated_rid_runs_once(self):
        q = {'action': 'set:bridge', 'version': 0, 'rid': 'r1'}
        calls = [['rpcfull', 'ownvpn', q], ['rpcfull', 'ownvpn', q], ['filej', 'ram:rid.json']]
        for twin, a, _, ram, _ in self.both(self.on, calls):
            r = a['results']
            self.assertEqual((r[0][0]['rid'], r[1][0]['rid']), ('r1', 'r1'), twin)
            self.assertEqual(r[0][0]['code'], r[1][0]['code'], twin)
            self.assertIn('seq', r[0][0], twin)
            self.assertEqual(events(ram).count(r[0][0]['code']), 1, (twin, 'the action ran once'))
            self.assertIsInstance(r[2][0]['r1']['ans'], str, twin)

    def test_a_claimed_rid_without_an_answer_is_refused(self):
        def prep(conf, ram, root):
            self.on(conf, ram, root)
            self.put(ram, 'rid.json', {'r2': {'t': 5000.0, 'ans': None}, 'old': {'t': 1.0, 'ans': None}})
        calls = [['rpcfull', 'ownvpn', {'action': 'set:bridge', 'version': 0, 'rid': 'r2'}],
                 ['rpcfull', 'ownvpn', {'action': 'set:bridge', 'version': 0, 'rid': 'bad rid!'}], ['filej', 'ram:rid.json']]
        for twin, a, _, _, _ in self.both(prep, calls):
            r = a['results']
            self.assertEqual((r[0][0]['done'], r[0][0]['code'], r[0][0]['why']), (False, C('OWN-GATE-BUSY'), 'rid'), twin)
            self.assertNotIn('rid', r[1][0], (twin, 'an invalid rid is no rid: the call runs as before'))
            self.assertEqual(r[2][0]['r2'].get('ans'), None, (twin, 'a refused repeat writes nothing'))


class RetireFinishesTheOff(U.Base):
    def test_off_finish_retire(self):
        calls = [['call', 'off_finish_retire'], ['filej', 'off-pending.json'], ['filej', 'settings.json'], ['call', 'off_finish_retire']]
        for twin, a, _, _, _ in self.both(lambda c, r, o: self.on(c, r, o, mode='off', marker={'t': 1}), calls):
            r = a['results']
            self.assertEqual(r[0], [C('OWN-MODE-OFF-SAVED')], twin)
            self.assertEqual(r[1], [None], twin)
            self.assertNotEqual(r[2][0].get('full_control_consent'), WV, (twin, 'the consent is cleared'))
            self.assertEqual(r[3], [None], (twin, 'nothing pending any more'))


VOLATILE_META = ('pid', 'boot', 'made_at', 'up', 'age_s', 'clock')


def norm(x):
    """cjson writes an empty Lua table as {}: an empty object and an empty array are the same value here; 1.0 == 1; a Lua nil is no key
    (a Python None in an object = the key absent)"""
    if isinstance(x, dict):
        x = {k: v for k, v in x.items() if v is not None}
        return {k: norm(v) for k, v in x.items()} if x else []
    if isinstance(x, list):
        return [norm(v) for v in x] if x else []
    if isinstance(x, float) and x == int(x):
        return int(x)
    return x


def comparable(s):
    s = dict(s)
    s.pop('detail', None)
    s['meta'] = {k: v for k, v in (s.get('meta') or {}).items() if k not in VOLATILE_META}
    if isinstance(s['meta'].get('daemon'), dict):
        s['meta']['daemon'] = {k: v for k, v in s['meta']['daemon'].items() if k != 'pid'}   # the test process id
    return norm(s)


def diff(a, b, path='', out=None):
    """the paths where the twins differ (a readable failure instead of a 40 kB string diff)"""
    out = [] if out is None else out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            diff(a.get(k, '<absent>'), b.get(k, '<absent>'), path + '.' + str(k), out)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            diff(x, y, '%s[%d]' % (path, i), out)
    elif a != b:
        out.append('%s py=%s lua=%s' % (path, json.dumps(a)[:120], json.dumps(b)[:120]))
    return out


def rich_model():
    """the model of test_ov_glui111 (a pair WG + OpenVPN, a lane, a lane off) with the tunnel devices the status needs"""
    m = copy.deepcopy(G.MODEL)
    for i, t in enumerate(m['tunnels']):
        t['dev'] = 'ovw%d' % (i + 1)
    for c in m['channels']:
        if c['role'] == 'lane':
            c['targets'] = {'set': 'set_' + c['id'], 'list': '/etc/homensai-ov/lists/%s.list' % c['id']}
    return m


class TwinEquality(U.Base):
    maxDiff = None

    def check(self, prep, calls, pick):
        got = {twin: [comparable(x) for x in pick(a['results'])] for twin, a, _, _, _ in self.both(prep, calls)}
        if len(got) < 2:
            self.skipTest('lua5.1 not installed')
        self.assertEqual(diff(got['py'], got['lua']), [])

    def test_the_daemon_state_is_the_same_in_both_twins(self):
        calls = [['daemon'], ['call', 'state_publish', True], ['filej', 'ram:core-state.json']]
        self.check(self.on, calls, lambda r: [r[2][0]])

    def test_a_model_with_lanes_and_openvpn_gives_the_same_state(self):
        def prep(conf, ram, root):
            self.on(conf, ram, root)
            self.put(conf, 'model.json', rich_model())
            self.put(ram, 'ovpn.json', G.OVPN)
            self.put(ram, 'clock-synced', '1')
        calls = [['daemon'], ['call', 'state_publish', True], ['filej', 'ram:core-state.json']]

        def pick(r):
            s = r[2][0]
            self.assertGreaterEqual(len(s['lanes']), 2, 'the lanes of the model are in the state')
            return [s]
        self.check(prep, calls, pick)

    def test_the_mode_off_state_is_the_same_in_both_twins(self):
        def prep(conf, ram, root):
            self.on(conf, ram, root, mode='off')
            self.put(ram, 'clock-synced', '1')
        self.check(prep, [['rpcfull', 'ownvpn_state', {}]], lambda r: [r[0][0]])


if __name__ == '__main__':
    unittest.main()
