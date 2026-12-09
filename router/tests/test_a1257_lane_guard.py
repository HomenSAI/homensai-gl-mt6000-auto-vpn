# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-57 W1 / W3 (MT3000 plug F1A, 18.11.2026), Python twin of lua/test_a1257_lane_guard.lua.

W1: with lane rules above the pair stock rtp2.sh needs a firewall reload per VPN tunnel and GL restarts the failed source meanwhile:
the post-dispatch waits grow with the lane tunnels (native_switch.lane_budget / Linux.lane_budget), and a restart of the FAILED SOURCE
alone (generation, kernel binding) does not abort a switch away from it (assert_selection leave_source). W3: our VPN-only guard always
allows the active pair profile (Linux.active_pair_device / guard / guard_repair); the invariant 'OBSERVING on X => no guard of ours
drops LAN traffic to X' holds. Without lane rules nothing changes.
"""
import copy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'files/usr/lib/homensai-vpn'))
sys.path.insert(0, str(HERE))
import native_switch as n  # noqa: E402

LUA = shutil.which('lua5.1')


def rule(via, tunnel, mark, lane=False, **extra):
    row = {'.type': 'rule', 'enabled': '1', 'killswitch': '1', 'via': via, 'tunnel_id': tunnel, 'mark': mark, 'options_in_used': '0'}
    if lane:
        row.update({'from_type': 'ip', 'from': '192.168.8.50'})
    row.update(extra)
    return row


def policy(lanes, reserve_first=False):
    wg = rule('wgclient1', '5841', '0x1000', peer_id='2002', via_type='wireguard')
    ovpn = rule('ovpnclient1', '4192', '0xb000', group_id='40354', client_id='2020', via_type='openvpn')
    lane = rule('wgclient2', '5999', '0x2000', lane=True, peer_id='2003', via_type='wireguard')
    rows = [{'.name': 'global', '.type': 'policy', 'enabled': '1'}, {'.name': 'default', '.type': 'default', 'enabled': '0'}]
    if lanes:
        rows.append(lane)
    rows += [ovpn, wg] if reserve_first else [wg, ovpn]
    for i, r in enumerate(rows):
        r.setdefault('.name', 'cfg%02d' % i)
    return {'sections': rows, 'ipv6': '0', 'lan': 'br-lan', 'firewall_defaults': [],
            'settings': {'plan_source': 'wireguard:peer_2002', 'plan_target': 'openvpn:40354_2020', 'native_order_direction': 'first',
                         'interval': '10'}}


PROFILES = [
    {'id': 'wireguard:peer_2002', 'section': 'peer_2002', 'protocol': 'wireguard', 'name': 'WG', 'interface': 'wgclient1',
     'vendor_tunnel_id': 'wireguard:wgclient1', 'administrative_state': 'enabled'},
    {'id': 'openvpn:40354_2020', 'section': '40354_2020', 'protocol': 'openvpn', 'name': 'OV', 'interface': 'ovpnclient1',
     'vendor_tunnel_id': 'openvpn:ovpnclient1', 'administrative_state': 'enabled'},
    {'id': 'wireguard:peer_2003', 'section': 'peer_2003', 'protocol': 'wireguard', 'name': 'WG2', 'interface': 'wgclient2',
     'vendor_tunnel_id': 'wireguard:wgclient2', 'administrative_state': 'enabled'}]


class Router:
    """The router as the backend sees it: policy, inventory, ubus status and our guard table (the nft rules written to a file)."""

    def __init__(self, lanes, reserve_first=False, wg_up=True, installed=None, lane_up=True):
        self.data = policy(lanes, reserve_first)
        self.up = {'wgclient1': wg_up, 'ovpnclient1': True, 'wgclient2': lane_up}
        self.rules = installed  # [(oifs or None, ipv6)] of the guard that stands, None = no table
        self.dir = tempfile.mkdtemp(prefix='a1257-')

    def command(self, argv, timeout=5, **kw):
        if argv[:2] == ['ubus', 'call'] and argv[3] == 'status':
            iface = argv[2].split('.')[-1]
            up = self.up[iface]
            return json.dumps({'up': up, 'l3_device': iface} if up else {'up': False}).encode()
        raise AssertionError(argv)

    def run(self, argv, **kw):
        if argv[:3] == ['nft', 'list', 'table']:
            if self.rules is None:
                return subprocess.CompletedProcess(argv, 1, b'', b'')
            lines = ['table inet homensai_vpn_guard {', '\tchain forward {']
            for oifs, six in self.rules:
                if oifs is None and six:
                    lines.append('\t\tiifname "br-lan" meta nfproto ipv6 drop comment "homensai-owned-guard"')
                else:
                    lines.append('\t\tiifname "br-lan" oifname != { %s } drop comment "homensai-owned-guard"' % ', '.join('"%s"' % d for d in oifs))
            lines += ['\t}', '}']
            return subprocess.CompletedProcess(argv, 0, ('\n'.join(lines) + '\n').encode(), b'')
        if argv[:2] == ['nft', '-c']:
            return subprocess.CompletedProcess(argv, 0, b'', b'')
        if argv[:2] == ['nft', '-f']:
            text = Path(argv[2]).read_text()
            found = re.findall(r'oifname != \{([^}]*)\}', text)
            self.rules = [(None, True)] + [(re.findall(r'"([^"]+)"', f), False) for f in found]
            return subprocess.CompletedProcess(argv, 0, b'', b'')
        raise AssertionError(argv)

    def drops_lan_to(self, device):
        for oifs, six in self.rules or []:
            if oifs is not None and device not in oifs:
                return True
        return False

    def backend(self):
        backend = n.Linux()
        stack = [mock.patch.object(n.Linux, 'policy', lambda s: copy.deepcopy(self.data)),
                 mock.patch.object(n, 'inventory', lambda: {'profiles': copy.deepcopy(PROFILES)}),
                 mock.patch.object(n, 'command', self.command),
                 mock.patch.object(n.subprocess, 'run', self.run),
                 mock.patch.object(n, 'RUNTIME', Path(self.dir)),
                 mock.patch.object(n.takeover_journal, 'event', lambda *a, **k: None),
                 mock.patch.object(n.Linux, 'guard_exists', lambda s: self.rules is not None)]
        for patcher in stack:
            patcher.start()
        self.stack = stack
        return backend

    def stop(self):
        for patcher in self.stack:
            patcher.stop()
        shutil.rmtree(self.dir, ignore_errors=True)


class LaneBudget(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(n.lane_budget(0), (45, 20, 20, 0), 'no lane tunnel: the budgets of the two-tunnel pair')
        self.assertEqual(n.lane_budget(1), (55, 30, 40, 40))
        self.assertEqual(n.lane_budget(2), (65, 40, 60, 80))
        self.assertEqual(n.lane_budget(3), (75, 50, 60, 100))
        self.assertEqual(n.lane_budget(9), n.lane_budget(3), 'at most three lane tunnels count')
        self.assertLessEqual(n.lane_budget(3)[3], n.LANE_EXTRA_MAX)
        self.assertEqual(n.lane_budget(-1), (45, 20, 20, 0))

    def test_budget_of_a_backend_without_lane_view(self):
        self.assertEqual(n.budget_of(object()), (45, 20, 20, 0))

    def test_backend_counts_the_lane_tunnels(self):
        for lanes, want in ((False, (45, 20, 20, 0)), (True, (55, 30, 40, 40))):
            router = Router(lanes)
            try:
                self.assertEqual(router.backend().lane_budget(), want)
            finally:
                router.stop()

    def test_transaction_deadline_grows_only_with_lanes(self):
        """The deadline of the journal is TRANSACTION_SECONDS + extra: the child's RTP reserve check uses the same extra."""
        self.assertEqual(n.TRANSACTION_SECONDS + n.lane_budget(0)[3], 120)
        self.assertEqual(n.TRANSACTION_SECONDS + n.lane_budget(1)[3], 160)
        self.assertGreaterEqual(n.TRANSACTION_SECONDS + n.lane_budget(1)[3] - 45,
                                n.RTP_DISPATCH_RESERVE + n.lane_budget(1)[3], 'the dispatch reserve fits after the pre-RTP stage')


class SourceRestarted(unittest.TestCase):
    @staticmethod
    def row(pid, iface, generation, ifindex):
        proto = pid.split(':')[0]
        return {'id': pid, 'protocol': proto, 'interface': iface, 'vendor_tunnel_id': proto + ':' + iface, 'vendor_generation': generation,
                'kernel_binding': {'code': None, 'device': iface, 'mark': '0x1000', 'table': '1', 'ifindex': ifindex}}

    def selection(self, sgen='a' * 32, sidx=4, tgen='c' * 32, iface='wgclient1'):
        from failure_diagnosis import profile_identity
        s = {'source': self.row('wireguard:peer_2002', iface, sgen, sidx), 'target': self.row('openvpn:40354_2020', 'ovpnclient1', tgen, 9)}
        s['vendor_identity'] = n.digest({role: {'profile': profile_identity(s[role]), 'kernel': s[role]['kernel_binding']} for role in ('source', 'target')})
        return s

    def test_only_the_source_generation_and_binding(self):
        old = self.selection()
        self.assertIs(n._source_restarted_only(self.selection('b' * 32, 11), old), True)
        self.assertIs(n._source_restarted_only(self.selection('b' * 32, 11, 'd' * 32), old), False, 'a changed target')
        self.assertIs(n._source_restarted_only(self.selection('b' * 32, 11, iface='wgclient9'), old), False, 'another interface')
        self.assertIs(n._source_restarted_only({}, old), False, 'never raises')

    def test_assert_selection_relaxes_only_when_asked(self):
        old = self.selection()
        current = dict(self.selection('b' * 32, 11), hash='h', proof_scope='external-lan')
        old.update(hash='h', proof_scope='external-lan')

        class Backend:
            leave_source = False

            def diagnostic(self):
                return [], current

        with self.assertRaises(n.Refused) as strict:
            n.assert_selection(Backend(), old)
        self.assertEqual(str(strict.exception), 'PROFILE-IDENTITY-CHANGED', 'every other path is as before')
        self.assertIs(n.assert_selection(Backend(), old, True), current)
        changed_target = dict(self.selection('b' * 32, 11, 'd' * 32), hash='h', proof_scope='external-lan')

        class Other(Backend):
            def diagnostic(self):
                return [], changed_target

        with self.assertRaises(n.Refused):
            n.assert_selection(Other(), old, True)


class LaneGuard(unittest.TestCase):
    def test_guard_built_while_the_source_is_down_allows_it(self):
        router = Router(True, wg_up=False)
        try:
            backend = router.backend()
            self.assertEqual(backend.devices(), ['ovpnclient1', 'wgclient2'], 'the failed source is not among the up devices')
            self.assertEqual(backend.active_pair_device(), 'wgclient1')
            backend.guard(backend.devices())
            self.assertFalse(router.drops_lan_to('wgclient1'), 'the active profile is allowed')
            self.assertFalse(router.drops_lan_to('ovpnclient1') or router.drops_lan_to('wgclient2'))
            self.assertTrue(router.drops_lan_to('eth1'), 'LAN to WAN stays dropped')
        finally:
            router.stop()

    def test_invariant_observing_on_x_no_guard_drops_x(self):
        """The W3 state: guard {ovpnclient1, ovpnclient2} stands, the pair is OBSERVING on wgclient1 (kernel verified)."""
        router = Router(True, installed=[(None, True), (['ovpnclient1', 'ovpnclient2'], False)])
        try:
            backend = router.backend()
            self.assertTrue(router.drops_lan_to('wgclient1'), 'the dead LAN of W3')
            self.assertTrue(backend.guard_repair())
            self.assertFalse(router.drops_lan_to('wgclient1'))
            self.assertFalse(router.drops_lan_to('ovpnclient2'), 'the former devices stay')
            self.assertTrue(router.drops_lan_to('eth1'))
            self.assertIs(backend.guard_repair(), False, 'nothing to do the second time')
        finally:
            router.stop()

    def test_active_profile_follows_the_order(self):
        router = Router(True, reserve_first=True)
        try:
            self.assertEqual(router.backend().active_pair_device(), 'ovpnclient1')
        finally:
            router.stop()

    def test_without_lane_rules_nothing_changes(self):
        router = Router(False, wg_up=False)
        try:
            backend = router.backend()
            self.assertIsNone(backend.active_pair_device())
            backend.guard(backend.devices())
            self.assertTrue(router.drops_lan_to('wgclient1'), 'the pair without lanes: exactly the up devices as before')
            self.assertIs(backend.guard_repair(), False)
        finally:
            router.stop()

    def test_w3b_guard_built_while_the_lane_is_down_allows_it(self):
        """MT3000 -56 (19.11): wgclient1 AND the lane wgclient2 down together; the guard built then must still allow wgclient2."""
        router = Router(True, wg_up=False, lane_up=False)
        try:
            backend = router.backend()
            self.assertEqual(backend.devices(), ['ovpnclient1'], 'only the target is up')
            self.assertEqual(backend.lane_devices(), ['wgclient2'])
            backend.guard(backend.devices())
            self.assertFalse(router.drops_lan_to('wgclient2'), 'the lane tunnel is allowed although it was down')
            self.assertFalse(router.drops_lan_to('wgclient1') or router.drops_lan_to('ovpnclient1'))
            self.assertTrue(router.drops_lan_to('eth1'), 'still a VPN-only guard: WAN dropped')
        finally:
            router.stop()

    def test_w3b_repair_adds_a_missing_lane_interface(self):
        router = Router(True, installed=[(None, True), (['wgclient1', 'ovpnclient1', 'ovpnclient2'], False)])
        try:
            backend = router.backend()
            self.assertTrue(router.drops_lan_to('wgclient2'), 'the dead lane sites of W3b')
            self.assertTrue(backend.guard_repair())
            self.assertFalse(router.drops_lan_to('wgclient2'))
            self.assertFalse(router.drops_lan_to('ovpnclient2'), 'the former devices stay')
            self.assertTrue(router.drops_lan_to('eth1'))
            self.assertIs(backend.guard_repair(), False, 'nothing to do the second time')
        finally:
            router.stop()

    def test_w3b_no_lane_rules_unchanged(self):
        router = Router(False, wg_up=False, lane_up=False)
        try:
            backend = router.backend()
            self.assertEqual(backend.lane_devices(), [])
            self.assertEqual(backend.guard_extras(), [])
            backend.guard(backend.devices())
            self.assertTrue(router.drops_lan_to('wgclient1') and router.drops_lan_to('wgclient2'), 'exactly the up devices as before')
        finally:
            router.stop()

    def test_w3b_disabled_or_non_tunnel_lane_rule_is_not_added(self):
        """a12-65 F3: a DISABLED lane rule is now part of the configuration (a lane apply enables the second rule of a lane later), so
        its tunnel is allowed; a non-tunnel via is never added (the guard never opens LAN -> WAN)."""
        router = Router(True, lane_up=False)
        try:
            lane = next(r for r in router.data['sections'] if r.get('via') == 'wgclient2')
            backend = router.backend()
            lane['enabled'] = '0'
            self.assertEqual(backend.lane_devices(), ['wgclient2'])
            lane['enabled'] = '1'
            lane['via'] = 'wan'
            self.assertEqual(backend.lane_devices(), [])
        finally:
            router.stop()

    def test_a1265_lane_below_the_pair_and_non_vpn_device_name(self):
        """a12-65 F3 (C5: guard {wgclient2, ovpnclient3} in ROLLBACK-GIVEN-UP): a lane rule BELOW the pair still counts (from the
        configuration, not from the order now); an l3 device that is not a VPN tunnel device falls back to the interface name."""
        import native_switch
        router = Router(True, lane_up=False)
        try:
            sections = router.data['sections']
            lane = next(r for r in sections if r.get('via') == 'wgclient2')
            sections.remove(lane);sections.append(lane)  # the pair rules now stand first
            backend = router.backend()
            self.assertEqual(backend.lane_devices(), ['wgclient2'])
            self.assertEqual(native_switch.vpn_device('br-lan', 'wgclient2'), 'wgclient2')
            self.assertEqual(native_switch.vpn_device('eth0', 'ovpnclient1'), 'ovpnclient1')
            self.assertEqual([native_switch.vpn_device(d, 'x') for d in ('wgclient3', 'ovpnclient12', 'tun0', 'wg1', None)], ['wgclient3', 'ovpnclient12', 'tun0', 'wg1', 'x'])
        finally:
            router.stop()

    def test_a1265_guard_repair_paced(self):
        """a12-65 F3: the paced repair runs at most every GUARD_REPAIR_SECONDS and never raises."""
        import native_switch
        backend = native_switch.Linux()
        calls = []
        backend.guard_repair = lambda: calls.append(1) or ['wgclient1']
        with mock.patch.object(native_switch, 'safe_log'), mock.patch.object(native_switch.time, 'monotonic', side_effect=[100.0, 110.0, 131.0]):
            self.assertEqual(backend.guard_repair_paced(), ['wgclient1'])
            self.assertFalse(backend.guard_repair_paced())
            self.assertEqual(backend.guard_repair_paced(), ['wgclient1'])
        self.assertEqual(len(calls), 2)
        def boom():raise OSError('nft')
        backend.guard_repair = boom
        backend.guard_repaired_at = None
        self.assertFalse(backend.guard_repair_paced())

    def test_w3b_active_pair_device_kept_when_no_lane_device_and_lanes_without_pair_rule(self):
        """Nano X1/X3: a lane rule on a non-tunnel via still keeps the active pair device in the guard; a disabled pair rule does not hide lanes."""
        router = Router(True, wg_up=False, lane_up=False)
        try:
            backend = router.backend()
            lane = next(r for r in router.data['sections'] if r.get('via') == 'wgclient2')
            lane['via'] = 'wan'
            self.assertEqual(backend.lane_devices(), [])
            self.assertEqual(backend.guard_extras(), ['wgclient1'], 'W3 behaviour kept')
            lane['via'] = 'wgclient2'
            for r in router.data['sections']:
                if r.get('via') in ('wgclient1', 'ovpnclient1'):
                    r['enabled'] = '0'
            self.assertEqual(backend.lane_devices(), ['wgclient2'], 'no enabled pair rule: the lane still counts')
        finally:
            router.stop()

    def test_no_guard_is_not_installed_by_the_repair(self):
        router = Router(True, installed=None)
        try:
            self.assertIs(router.backend().guard_repair(), False)
            self.assertIsNone(router.rules)
        finally:
            router.stop()


class SourceReresolved(unittest.TestCase):
    """a12-57 W1 (pair-only, MT3000 18.11 23:05): GL re-resolves / restarts the FAILED source while our switch runs. Shared with the Lua
    twin (source_leaving_cases.json): the strict reading refuses, the leaving reading (a switch away from the source) keeps the pair
    READY with the source row; a settling TARGET is never tolerated."""
    DATA = json.loads((HERE / 'source_leaving_cases.json').read_text(encoding='utf-8'))

    @staticmethod
    def shape(pair):
        c = pair['coordination']
        return [c['code'], c['state'], pair['source']['id'] if pair['source'] else None]

    def test_cases(self):
        import failure_diagnosis as fd
        for case in self.DATA['cases']:
            with self.subTest(case['name']):
                args = (case['status'], self.DATA['settings'], self.DATA['now'], 30, 30)
                self.assertEqual(self.shape(fd.resolve_pair(*args)), case['strict'])
                self.assertEqual(self.shape(fd.resolve_pair(*args, None, True)), case['leaving'])


class LuaTwin(unittest.TestCase):
    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        result = subprocess.run([LUA, str(HERE / 'lua/test_a1257_lane_guard.lua')], capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
