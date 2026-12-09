# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-92: a lane's walk never takes a server tried in THIS episode again while another one is left - also when its
failure struck no block (stand -90 lanes83 c9, private/fix-a1270/LANE-C9-86.ru.md section 7: the pair's key/account check was suspect,
a failure there is only the 10 s `cool` - the lane walked s15, s16, s15, s16 ... for 30 min, each held 300 s by account_pause (095),
never s17-s23 nor its OpenVPN member). Every pure call is replayed on the Lua twin (Twin).
Plus the Nano regression hunt of -88..-90 (private/release-pipeline/runs/nano-review-wt-90-int-n90c9-*/REPORT.md):
  X1 LaneReady   a non-carrying WireGuard lane member on a server the owner took away is no ready reserve
  X2 (not changed: the scope of the suspect pause by the active server's key is F88-04 by design; the stale check is closed by C9-A)
  X3 EnableWait  a live enable worker that has not reached its wait (no first beat) is not «lost»
  X4 ImportKeeps «Обновить из GL» never rewrites the active server of a tunnel another channel uses (the pair's carrier)"""
from pathlib import Path
import sys
import copy
import os
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402,F401 (through the twin)
from test_ov_srv import wg  # noqa: E402
import test_ov_hold as H  # noqa: E402
from test_ov_lane87 import Lanes, ON, OFF, CFG, NOW  # noqa: E402
from test_ov_srv import Twin  # noqa: E402
import test_ov_enable86 as EN  # noqa: E402
import test_ov_lanes86 as L  # noqa: E402

C = ov_codes.code


def big():
    """t2 with five servers of its country (nl): s8 (active) s9 s12 s13 s14; no other country."""
    m = H.model()
    m['servers'] += [wg('s12', '203.0.113.12', 'nl'), wg('s13', '203.0.113.13', 'nl'), wg('s14', '203.0.113.14', 'nl')]
    t = H.tun(m, 't2')
    t['servers'] = ['s8', 's9', 's12', 's13', 's14']
    t['other'] = []
    t.pop('fallback', None)
    return m


def suspect(tried, now=NOW):
    """The lane's episode started at now-200; `tried` failed in it WITHOUT a block or a strike (the account check of the pair is
    suspect: after() gives only `cool`, 10 s, long over)."""
    return {'fails': {'t2': 2}, 'walk_ep': {'t2': now - 200}, 'failed_at': {'t2': {k: now - 100 + i for i, k in enumerate(tried)}},
            'stats': {'t2': {'ring': '00', 'rtt': None, 'ok_since': None}}, 'restarts': {'t2': now - 10},
            'check': {'servers': ['s1', 's2', 's3'], 'tunnel': 't1', 'tried': True, 'suspect': True, 'n': 1, 't': now - 300,
                      'next': now + 250}}


class TriedWithoutBlock(Lanes):
    def test_the_next_untried_server_not_the_failed_one(self):
        act, _s = self.lanes(suspect(['s8', 's9']), {'t2': False, 'v2': False}, nxt=False, model=big(), cfg=dict(CFG, warm='off'))
        self.assertEqual((act['do'], act['tunnel'], act['server']), ('server', 't2', 's12'))  # before: s9 again (held by 095)

    def test_every_server_tried_then_the_other_protocol(self):
        act, _s = self.lanes(suspect(['s8', 's9', 's12', 's13', 's14']), {'t2': False, 'v2': True}, model=big(), cfg=dict(CFG, warm='off'))
        self.assertEqual((act['do'], act['tunnel'], act['code']), ('switch', 'v2', C('OWN-CHANNEL-SWITCH')))  # before: s9 ... again

    def test_every_server_tried_other_protocol_off_is_lane_down(self):
        act, _s = self.lanes(suspect(['s8', 's9', 's12', 's13', 's14']), {'t2': False, 'v2': True}, lanes=OFF, model=big(),
                             cfg=dict(CFG, warm='off'))
        self.assertEqual(act['do'], 'none')  # restart_every not due; nothing untried: VPN-OWN-073, a later round after the episode
        self.assertEqual([n['code'] for n in act['notes']], [C('OWN-LANE-DOWN')])

    def test_an_earlier_episodes_failure_is_still_tried(self):
        st = suspect(['s8'])
        st['failed_at']['t2'].update({'s9': NOW - 600, 's12': NOW - 500, 's13': NOW - 500, 's14': NOW - 500})  # before the episode
        act, _s = self.lanes(st, {'t2': False, 'v2': False}, nxt=False, model=big(), cfg=dict(CFG, warm='off'))
        self.assertEqual((act['do'], act['server']), ('server', 's9'))  # W1: an old failure only orders, never skips


# ---------------------------------------------------------------------------------------------------------------------- Nano n90c9
def two_wg():
    """The lane c2 = WireGuard t2 (carrier) + WireGuard t3 (s9, does not carry)."""
    m = H.model()
    m['tunnels'].append({'id': 't3', 'dev': 'ovw3', 'kind': 'wg', 'identity': 'i1', 'servers': ['s9'], 'other': [], 'active': 's9',
                         'countries': ['nl'], 'cost': 0})
    H.chan(m, 'c2')['members'] = ['t2', 't3']
    return m


class LaneReady(Twin):
    def test_an_answering_spare_is_ready(self):
        self.assertEqual(self.call('ov_ctl.lane_ready', two_wg(), {'t2': {'ok': False}, 't3': {'ok': True}}, []), ['ovw3'])

    def test_a_spare_the_owner_took_away_is_not(self):
        self.assertEqual(self.call('ov_ctl.lane_ready', two_wg(), {'t3': {'ok': True}}, ['t3']), [])  # before: ready (ovw3)
        m = two_wg()
        next(s for s in m['servers'] if s['id'] == 's9')['enabled'] = False  # switched off in the copy (must_leave)
        self.assertEqual(self.call('ov_ctl.lane_ready', m, {'t3': {'ok': True}}, []), [])

    def test_never_the_carrier_a_pair_member_or_a_silent_one(self):
        self.assertEqual(self.call('ov_ctl.lane_ready', two_wg(), {'t1': {'ok': True}, 't2': {'ok': True}, 't3': {'ok': False}}, []), [])


class EnableWaitMixin:
    drive = None

    def test_a_live_worker_before_its_first_beat_is_not_lost(self):
        en = {'code': C('OWN-ENABLE-WAITING'), 't': 7, 'wait': 600}
        lost = {'code': C('OWN-ENABLE-WAIT-LOST'), 't': 7, 'was': C('OWN-ENABLE-WAITING'), 'why': 'beat', 'age': None}
        for pid, want in ((4243, en), (4242, lost)):  # 4243 a live worker (no beat yet: still importing), 4242 gone
            d = tempfile.TemporaryDirectory()
            self.addCleanup(d.cleanup)
            lab = EN.Lab(d.name)
            p = os.path.join(lab.root, 'proc', '4243')
            os.makedirs(p, exist_ok=True)
            with open(os.path.join(p, 'cmdline'), 'wb') as f:
                f.write(b'python3\x00/usr/lib/homensai-ov/py/ov_main.py\x00start\x00op2\x00')
            lab.put('enable-op.json', {'id': 'op2', 't': EN.T0 - 5, 'pid': pid}, ram=True)
            r = self.drive(lab.case('enable_view', args=[en]))
            self.assertEqual(r['code'], want, pid)  # before (4243): «lost», the next press dropped the live worker's reservation


class EnableWaitPy(EnableWaitMixin, unittest.TestCase):
    drive = staticmethod(EN.run_py)


@unittest.skipUnless(EN.LUA, 'lua5.1 not installed (the test image has it)')
class EnableWaitLua(EnableWaitMixin, unittest.TestCase):
    drive = staticmethod(EN.run_lua)


class ImportKeeps(Twin):
    def test_the_pairs_carrier_keeps_its_server(self):
        """GL's lane dst_net676 rides the GL client of the pair's carrier (wgclient2); the copy's carrier stands on s22, which the owner
        switched off (the leave is the walk's business): «Обновить из GL» adds the lane and leaves the carrier where it is (before: its
        active server became s23 - a server change of the pair as a side effect of the import)."""
        old, osec, _ = L.pair_only()
        next(s for s in old['servers'] if s['id'] == 's22')['enabled'] = False
        fresh = copy.deepcopy(L.FRESH)
        next(t for t in fresh['tunnels'] if t['id'] == 't1')['gl_iface'] = 'wgclient2'
        m, _sec, _added = self.call('ov_import.merge_new', old, osec, fresh, L.FSEC)
        self.assertEqual(next(t for t in m['tunnels'] if t['id'] == 't2')['active'], 's22')


if __name__ == '__main__':
    unittest.main()
