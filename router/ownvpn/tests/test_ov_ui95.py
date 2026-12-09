# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-95: the backend part of the final review of -94 (private/fix-a1270/FABLE-REVIEW-94-UI.ru.md) and the critics' lows.
Both twins on the same files (the Twins harness of test_ov_a82m):
- F94-01 an off whose return did not end with the mode off (rolled back VPN-OWN-139, broke off) drops the marker, keeps the consent and
  says VPN-OWN-329 with the cause; status.full_control.off_result shows it; a later successful return no longer clears the consent.
- F94-07 a failing finish of a pending off never breaks the status read (VPN-OWN-330, said once per error); restore.json is written first.
- F94-05 status.guard.ok = the rule tick_guard repairs by (nft AND, under iptables, the hooked part).   F94-11 OpenVPN-only copy is read.
- F94-06 an account protection is switched off through the RPC only with the page's risk confirmation (VPN-OWN-332).
- F94-08 the read method ownvpn_view writes no event.   B-10 an unknown action / a broken body has its own code (VPN-OWN-331).
- A-06 the consent text names the mode «Свой VPN», its version stays 1."""
import json
import os
from pathlib import Path
import unittest

import test_ov_a82m as T
import test_ov_ui94 as U

import ov_main  # noqa: E402
import ov_mode  # noqa: E402
import ov_stops as S  # noqa: E402

C = ov_main.C
WV = ov_mode.WARNING_VERSION


def events(ram):
    p = Path(ram, 'events.log')
    return p.read_text(encoding='utf-8') if p.exists() else ''


class OffThatDidNotFinish(U.Base):
    def test_a_rolled_back_return_drops_the_marker_and_keeps_the_consent(self):
        self.assertEqual(C('OWN-OFF-NOT-DONE'), 'VPN-OWN-329')
        calls = [['rpcfull', 'ownvpn', {'action': 'off', 'version': 0}], ['stub_restore', C('OWN-RESTORE-ROLLED-BACK'), 'on'],
                 ['call', 'cmd_restore_bg', '$op'], ['filej', 'off-pending.json'], ['filej', 'settings.json'], ['filej', 'ram:off-result.json'],
                 ['filej', 'ram:restore.json'], ['rpcfull', 'ownvpn_status', {}],
                 # a month later: a successful return of something else (the switch «GL + Авто», the module's own return)
                 ['set_mode', 'off'], ['call', 'off_finish'], ['filej', 'settings.json']]
        for twin, a, conf, ram, root in self.both(self.on, calls):
            r = a['results']
            self.assertEqual(r[2], [C('OWN-RESTORE-ROLLED-BACK')], twin)
            self.assertEqual(r[3], [None], (twin, 'the marker is gone'))
            self.assertEqual((r[4][0]['full_control'], r[4][0]['full_control_consent']), (True, WV), (twin, 'the consent stays'))
            self.assertEqual((r[5][0]['code'], r[5][0]['cause'], r[5][0]['why'], r[5][0]['mode']),
                             (C('OWN-OFF-NOT-DONE'), C('OWN-RESTORE-ROLLED-BACK'), 'rolled-back', 'on'), twin)
            self.assertEqual(r[6][0]['code'], C('OWN-RESTORE-ROLLED-BACK'), (twin, 'the return result is written'))
            f = r[7][0]['full_control']
            self.assertFalse(f['off_pending'], twin)
            self.assertEqual(f['off_result']['code'], C('OWN-OFF-NOT-DONE'), twin)
            self.assertEqual(r[9], [None], (twin, 'nothing pending: the later return does not touch the consent'))
            self.assertEqual(r[10][0]['full_control_consent'], WV, twin)
            ev = events(ram)
            self.assertIn('VPN-OWN-329', ev, twin)
            self.assertIn('cause=VPN-OWN-139', ev, twin)

    def test_the_status_settles_a_marker_left_with_the_mode_on(self):
        def prep(conf, ram, root):
            self.on(conf, ram, root, mode='on', marker={'t': 1})
            self.put(ram, 'restore.json', {'code': C('OWN-RESTORE-ROLLED-BACK'), 't': 1})
        calls = [['rpcfull', 'ownvpn_status', {}], ['filej', 'off-pending.json'], ['filej', 'settings.json']]
        for twin, a, _, _, _ in self.both(prep, calls):
            r = a['results']
            f = r[0][0]['full_control']
            self.assertEqual((f['off_pending'], f['off_result']['cause'], f['off_result']['why']),
                             (False, C('OWN-RESTORE-ROLLED-BACK'), 'rolled-back'), twin)
            self.assertEqual(r[1], [None], twin)
            self.assertEqual(r[2][0]['full_control_consent'], WV, twin)

    def test_a_return_that_broke_off_without_a_result_is_lost(self):
        calls = [['rpcfull', 'ownvpn_status', {}]]
        for twin, a, _, _, _ in self.both(lambda c, r, o: self.on(c, r, o, mode='on', marker={'t': 1}), calls):
            f = a['results'][0][0]['full_control']
            self.assertEqual((f['off_pending'], f['off_result']['why'], f['off_result'].get('cause')), (False, 'lost', None), twin)

    def test_a_running_or_a_held_return_keeps_the_marker(self):
        def running(conf, ram, root):
            self.on(conf, ram, root, mode='on', marker={'t': 1})
            self.put(ram, 'restore-op.json', {'id': 'x', 't': 5000.0})  # the clock of the harness is 5000.25: reserved, not started yet
        for prep in (running, lambda c, r, o: self.on(c, r, o, mode='restoring', hold=True, marker={'t': 1}),
                     lambda c, r, o: self.on(c, r, o, mode='restoring', marker={'t': 1})):
            for twin, a, _, _, _ in self.both(prep, [['rpcfull', 'ownvpn_status', {}], ['filej', 'off-pending.json']]):
                f = a['results'][0][0]['full_control']
                self.assertTrue(f['off_pending'], twin)
                self.assertIsNone(f['off_result'], twin)
                self.assertIn('t', a['results'][1][0], twin)

    def test_a_new_off_or_confirmation_clears_the_old_outcome(self):
        def prep(conf, ram, root):
            self.on(conf, ram, root, mode='on')
            self.put(ram, 'off-result.json', {'code': C('OWN-OFF-NOT-DONE'), 'cause': None, 'why': 'lost', 'mode': 'on', 't': 1})
        for req in ({'action': 'off', 'version': 0}, {'action': 'confirm', 'version': WV}):
            for twin, a, _, _, _ in self.both(prep, [['rpcfull', 'ownvpn', req], ['filej', 'ram:off-result.json']]):
                self.assertIsNone(a['results'][0][0]['status']['full_control']['off_result'], (twin, req))
                self.assertEqual(a['results'][1], [None], (twin, req))


class FinishThatFails(U.Base):
    def test_the_status_is_answered_and_the_failure_said_once(self):
        self.assertEqual(C('OWN-OFF-FINISH-FAILED'), 'VPN-OWN-330')
        calls = [['break_off_finish'], ['rpcfull', 'ownvpn_status', {}], ['rpcfull', 'ownvpn_status', {}], ['filej', 'off-pending.json']]
        for twin, a, _, ram, _ in self.both(lambda c, r, o: self.on(c, r, o, mode='off', marker={'t': 1}), calls):
            r = a['results']
            self.assertEqual((r[1][0]['mode'], r[2][0]['mode']), ('off', 'off'), (twin, 'the status still answers'))
            self.assertTrue(r[2][0]['full_control']['off_pending'], (twin, 'the next call retries'))
            self.assertEqual(events(ram).count('VPN-OWN-330'), 1, twin)
            self.assertIn('no_space', events(ram), twin)  # the journal writes a space as _

    def test_the_background_return_writes_its_result_first(self):
        calls = [['rpcfull', 'ownvpn', {'action': 'off', 'version': 0}], ['set_mode', 'off'], ['break_off_finish'],
                 ['call', 'cmd_restore_bg', '$op'], ['filej', 'ram:restore.json']]
        for twin, a, _, ram, _ in self.both(self.on, calls):
            r = a['results']
            self.assertEqual(r[4][0]['code'], C('OWN-PLAN-NOOP'), (twin, 'never «the return runs» forever'))
            self.assertIn('VPN-OWN-330', events(ram), twin)


class Guard(U.Base):
    def test_ok_is_the_rule_of_the_safety_check(self):
        o = lambda **x: {'observed': dict(x)}  # noqa: E731
        cases = [(o(nft_present=True, ipt_hooked=False), 'ipt', False), (o(nft_present=True, ipt_hooked=True), 'ipt', True),
                 (o(nft_present=True, ipt_hooked=False), 'nft', True), (o(nft_present=True), 'nft', True),
                 (o(nft_present=False, ipt_hooked=True), 'ipt', False), (o(nft_present=True), 'ipt', False)]
        calls = [['call', 'status_guard_of', k, fw] for k, fw, _ in cases]
        for twin, a, _, _, _ in self.both(lambda c, r, o2: None, calls):
            self.assertEqual([x[0]['ok'] for x in a['results']], [w for _, _, w in cases], twin)

    def test_an_openvpn_only_copy_is_read_too(self):
        py = (T.PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (T.LIBLUA / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn("if model.get('tunnels') or model.get('openvpn') else", py)
        self.assertIn("if #(model.tunnels or {})>0 or #(model.openvpn or {})>0 then k=self:kernel(model) end", lua)


class RiskConfirmation(U.Base):
    def test_switching_a_guard_off_needs_the_page_confirmation(self):
        self.assertEqual(C('OWN-RISK-ACK-MISSING'), 'VPN-OWN-332')
        other = [r for r in S.switchable() if r not in S.ACCOUNT_GUARDS][0]
        reqs = [({'action': 'stop:master', 'version': 0}, False), ({'action': 'stop:' + S.ACCOUNT_GUARDS[1], 'version': 0}, False),
                ({'action': 'stop:master', 'version': 0, 'ack': 'yes'}, False),
                ({'action': 'stop:storm', 'version': 1}, True), ({'action': 'stop:' + other, 'version': 0}, True),
                ({'action': 'stop:master', 'version': 0, 'ack': 'risk'}, True)]
        calls = [['rpcfull', 'ownvpn', q] for q, _ in reqs] + [['filej', 'settings.json']]
        for twin, a, _, _, _ in self.both(lambda c, r, o: None, calls):
            for (q, ok), res in zip(reqs, a['results']):
                self.assertEqual(res[0]['done'], ok, (twin, q))
                if not ok:
                    self.assertEqual(res[0]['code'], C('OWN-RISK-ACK-MISSING'), (twin, q))
            st = a['results'][-1][0]['stops']
            self.assertEqual(st['master'], 'off', twin)
            self.assertNotIn(S.ACCOUNT_GUARDS[1], st.get('rules') or {}, (twin, 'the refused rule was not written'))

    def test_every_value_but_on_needs_the_confirmation(self):
        """Nano n95uiM X1: a missing, empty, string, float or 0 value of stop:master / an account guard needs ack:'risk' (VPN-OWN-332, nothing
        saved); with the ack an unreadable value is refused by cmd_setting (VPN-OWN-151); 1 (on) needs nothing. Both twins."""
        g = S.ACCOUNT_GUARDS[1]
        bad = [{'action': 'stop:master'}, {'action': 'stop:master', 'version': ''}, {'action': 'stop:master', 'version': 'off'},
               {'action': 'stop:master', 'version': 'false'}, {'action': 'stop:master', 'version': 0.0}, {'action': 'stop:master', 'version': '0'},
               {'action': 'stop:master', 'version': 0}, {'action': 'stop:master', 'version': 'on'}, {'action': 'stop:' + g, 'version': None}]
        acked = [dict(q, ack='risk') for q in bad[:4]]
        good = [{'action': 'stop:master', 'version': 1}, {'action': 'stop:' + g, 'version': 1}]
        calls = [['rpcfull', 'ownvpn', q] for q in bad + acked] + [['filej', 'settings.json']] + [['rpcfull', 'ownvpn', q] for q in good]
        for twin, a, _, _, _ in self.both(lambda c, r, o: None, calls):
            r = a['results']
            for q, res in zip(bad, r):
                self.assertEqual((res[0]['done'], res[0]['code']), (False, C('OWN-RISK-ACK-MISSING')), (twin, q))
            for q, res in zip(acked, r[len(bad):]):
                self.assertEqual((res[0]['done'], res[0]['code']), (False, C('OWN-SETTING-REFUSED')), (twin, q))
            self.assertEqual(r[len(bad) + len(acked)], [None], (twin, 'nothing was saved'))
            for q, res in zip(good, r[-len(good):]):
                self.assertEqual((res[0]['done'], res[0]['code']), (True, C('OWN-SETTING-SAVED')), (twin, q))

    def test_the_command_line_of_the_owner_is_not_this_path(self):
        for twin, a, _, _, _ in self.both(lambda c, r, o: None, [['setting', 'stop:master', '0']]):
            self.assertEqual(a['results'][0], [C('OWN-SETTING-SAVED')], twin)


class OvpnRiskConfirmation(U.Base):
    def test_the_openvpn_values_that_take_the_protection_off_need_the_page_confirmation(self):
        """a12-108 (owner 29.11 ~19:54; UI audit -107: only the page held it): set:ovpn_login_pace > 6, set:ovpn_login_gap = 0,
        set:ovpn_unclean_pause = 0 (and a missing value of them) through the RPC only with ack:'risk' (VPN-OWN-464, nothing saved); the
        safe values need nothing. Both twins."""
        self.assertEqual(C('OWN-OVPN-RISK-ACK'), 'VPN-OWN-464')
        reqs = [({'action': 'set:ovpn_login_pace', 'version': 7}, False), ({'action': 'set:ovpn_login_gap', 'version': 0}, False),
                ({'action': 'set:ovpn_unclean_pause', 'version': 0}, False), ({'action': 'set:ovpn_login_pace'}, False),
                ({'action': 'set:ovpn_login_pace', 'version': 7, 'ack': 'yes'}, False),
                ({'action': 'set:ovpn_login_pace', 'version': 6}, True), ({'action': 'set:ovpn_login_gap', 'version': 30}, True),
                ({'action': 'set:ovpn_auth_pause', 'version': 60}, True), ({'action': 'set:ovpn_unclean_pause', 'version': 10}, True),
                ({'action': 'set:ovpn_login_gap', 'version': 0, 'ack': 'risk'}, True),
                ({'action': 'set:ovpn_login_pace', 'version': 9, 'ack': 'risk'}, True)]
        calls = [['rpcfull', 'ownvpn', q] for q, _ in reqs] + [['filej', 'settings.json']]
        for twin, a, _, ram, _ in self.both(lambda c, r, o: None, calls):
            for (q, ok), res in zip(reqs, a['results']):
                self.assertEqual(res[0]['done'], ok, (twin, q))
                if not ok:
                    self.assertEqual(res[0]['code'], C('OWN-OVPN-RISK-ACK'), (twin, q))
            ov = a['results'][-1][0]['ovpn']
            self.assertEqual((ov.get('login_gap'), ov.get('login_pace'), ov.get('unclean_pause')), (0, 9, 10), (twin, ov))
            self.assertIn('setting=ovpn_login_pace', events(ram), twin)


class Requests(U.Base):
    def test_an_unknown_action_and_a_broken_body_have_their_own_code(self):
        self.assertEqual(C('OWN-UNKNOWN-ACTION'), 'VPN-OWN-331')
        calls = [['rpcfull', 'ownvpn', {'action': 'bogus'}], ['rpcraw', 'ownvpn', '{"action":"par'], ['rpcraw', 'ownvpn', '"x"'],
                 ['rpcraw', 'ownvpn', ''], ['rpcraw', 'ownvpn', '{}'], ['rpcraw', 'ownvpn', '[1]']]
        for twin, a, _, ram, _ in self.both(lambda c, r, o: None, calls):
            r = a['results']
            self.assertEqual((r[0][0]['done'], r[0][0]['code'], r[0][0]['why']), (False, C('OWN-UNKNOWN-ACTION'), 'action'), twin)
            for x in (r[1][0], r[2][0]):
                self.assertEqual((x['done'], x['code'], x['why']), (False, C('OWN-UNKNOWN-ACTION'), 'parse'), twin)
            self.assertIn('mode', r[3][0], (twin, 'an empty body = the status, as before'))
            self.assertIn('mode', r[4][0], twin)
            self.assertEqual((r[5][0]['code'], r[5][0]['why']), (C('OWN-UNKNOWN-ACTION'), 'parse'), (twin, 'an array is no request'))
            self.assertIn('action=bogus', events(ram), twin)

    def test_the_read_method_writes_no_event(self):
        calls = [['rpcfull', 'ownvpn_view', {'action': 'set:bridge'}], ['rpcfull', 'ownvpn_view', {'action': 'servers_get'}]]
        for twin, a, _, ram, _ in self.both(lambda c, r, o: None, calls):
            self.assertEqual(a['results'][0][0]['code'], C('OWN-VIEW-REFUSED'), twin)
            self.assertNotIn('VPN-OWN-327', events(ram), twin)
            self.assertNotIn('product-settings', events(ram), twin)


class ConsentText(unittest.TestCase):
    def test_the_mode_is_named_and_the_version_kept(self):
        """A-06 (docs/DECISIONS.md): a new version would make a running mode go back to GL at the next tick / boot."""
        self.assertEqual(ov_mode.WARNING_VERSION, 1)
        self.assertTrue(ov_mode.WARNING['ru'].startswith('«Свой VPN»: '))
        self.assertTrue(ov_mode.WARNING['en'].startswith('«Own VPN»: '))
        lua = (T.LIBLUA / 'ov_mode.lua').read_text(encoding='utf-8')
        self.assertIn('M.WARNING_VERSION=1', lua)
        for x in ("ru='«Свой VPN»: ", "en='«Own VPN»: "):
            self.assertIn(x, lua)
        self.assertNotIn('Полное управление VPN:', lua)


if __name__ == '__main__':
    unittest.main()
