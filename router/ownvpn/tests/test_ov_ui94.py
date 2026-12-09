# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-94: the backend part of the UI review of -93 (private/fix-a1270/UI-REVIEW-93-A.ru.md, UI-REVIEW-93-B.ru.md).
Both twins on the same files (the Twins harness of test_ov_a82m):
- B1 (B-01) the product's UCI server_bridge touches `bridge` only when it is a real string: the owner's `set:bridge 0` survives
  product_apply (the minute tick, the one-shot status, the mode start), settings_reload and the status answer.
- B2 (A-01 / B-02) the page's off with the mode not off = a background return to GL; the consent goes only after it succeeded.
- B3 (B-07) the Lua RPC marks hold_release / refresh / replace too, the Python fallback never runs them twice; a failing status after a
  saved setting still answers.
- B4 (A-17) the enable over a held block says VPN-OWN-324.   B5 (A-13) status.settings.stops_now + the unit of every rule.
- B6 (A-03) switching an account guard off says VPN-OWN-326 (and the rpc answer carries it as 'note').
- B7 (B-11) the read-ACL method ownvpn_view serves only servers_get / lane_get.
- B9 (B-04 / A-12) OV_BOUNDS = what cmd_setting accepts.   B10 (A-15) no cut or journal-word title.   B11 (A-06) the mode's one name."""
import json
import os
from pathlib import Path
import re
import sys
import unittest

import test_ov_a82m as T

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import ui_build  # noqa: E402
import ov_main  # noqa: E402
import ov_mode  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_stops as S  # noqa: E402

C = ov_main.C
WV = ov_mode.WARNING_VERSION
UI = HERE.parent.parent / 'ui'
SKIP = unittest.skipUnless(T.LUA, 'lua5.1 not installed')


def js_var(path, name):
    m = re.search(r'^var %s=(.*);$' % name, Path(path).read_text(encoding='utf-8'), re.M)
    return json.loads(m.group(1))


class Base(T.Twins):
    def on(self, conf, ram, root, mode='on', hold=False, marker=None):
        self.put(conf, 'mode.json', {'mode': mode})
        self.put(conf, 'settings.json', {'full_control': True, 'full_control_consent': WV})
        if hold:
            self.put(conf, 'gl-hold.json', {'t': 1, 'reason': 'owner', 'devs': ['wgclient1']})
        if marker is not None:
            self.put(conf, 'off-pending.json', marker)


class BridgeSetting(Base):
    def test_off_survives_every_product_read(self):
        """B1: `set:bridge 0` (rpc and cmd_setting) -> 'off' after product_apply, the next process, the reload, the status."""
        for how in ('rpc', 'setting'):
            save = ['rpc', {'action': 'set:bridge', 'version': 0}] if how == 'rpc' else ['setting', 'set:bridge', '0']
            calls = [save, ['reinit'], ['get', 'bridge'], ['product'], ['get', 'bridge'],       # the mode start / the minute tick
                     ['rpcfull', 'ownvpn_status', {}],                                          # the one-shot status (a new process)
                     ['reinit'], ['put_settings', {'bridge': 'off'}], ['reload'], ['get', 'bridge'],  # the running daemon
                     ['reinit'], ['setting', 'set:bridge', '1'], ['reinit'], ['product'], ['get', 'bridge']]
            for twin, a, _, _, _ in self.both(lambda c, r, o: None, calls):
                r = a['results']
                self.assertEqual((r[2], r[4]), (['off'], ['off']), (twin, how, 'the saved off stays through product_apply'))
                self.assertEqual(r[5][0]['settings']['bridge'], 'off', (twin, how, 'the status answer'))
                self.assertEqual(r[9], ['off'], (twin, how, 'settings_reload'))
                self.assertEqual(r[14], ['on'], (twin, how, 'on again'))


class OffInTheBackground(Base):
    def test_off_with_the_mode_on_returns_to_gl_in_the_background(self):
        calls = [['rpcfull', 'ownvpn', {'action': 'off', 'version': 0}], ['filej', 'settings.json'], ['filej', 'off-pending.json'],
                 ['filej', 'ram:restore.json'], ['rpcfull', 'ownvpn_status', {}]]
        for twin, a, conf, ram, root in self.both(self.on, calls):
            r = a['results']
            self.assertEqual((r[0][0]['code'], r[0][0]['done']), (C('OWN-RESTORE-STARTED'), True), twin)
            self.assertTrue(r[0][0]['status']['full_control']['off_pending'], twin)
            self.assertEqual((r[1][0]['full_control'], r[1][0]['full_control_consent']), (True, WV), (twin, 'the consent is still there'))
            self.assertIn('t', r[2][0], twin)
            self.assertEqual(r[3][0]['code'], C('OWN-RESTORE-STARTED'), twin)
            self.assertTrue(r[4][0]['full_control']['off_pending'], twin)
            argv = json.loads(Path(root, 'spawned.json').read_text())
            self.assertEqual(argv[-2], 'restore-bg', twin)
            self.assertIn('VPN-OWN-325', Path(ram, 'events.log').read_text(encoding='utf-8'), twin)

    def test_the_return_that_succeeded_clears_the_consent_and_the_marker(self):
        calls = [['rpcfull', 'ownvpn', {'action': 'off', 'version': 0}], ['set_mode', 'off'], ['call', 'cmd_restore_bg', '$op'],
                 ['filej', 'settings.json'], ['filej', 'off-pending.json'], ['call', 'off_finish']]
        for twin, a, conf, ram, root in self.both(self.on, calls):
            r = a['results']
            self.assertEqual((r[3][0]['full_control'], r[3][0]['full_control_consent']), (False, 0), twin)
            self.assertEqual(r[4], [None], (twin, 'the marker is gone'))
            self.assertEqual(r[5], [None], (twin, 'nothing pending: nothing done twice'))
            self.assertIn(C('OWN-MODE-OFF-SAVED'), Path(ram, 'events.log').read_text(encoding='utf-8'), twin)

    def test_a_return_that_did_not_succeed_keeps_the_consent(self):
        calls = [['rpcfull', 'ownvpn', {'action': 'off', 'version': 0}], ['call', 'off_finish'], ['filej', 'settings.json'],
                 ['filej', 'off-pending.json']]
        for twin, a, _, _, _ in self.both(self.on, calls):
            r = a['results']
            self.assertEqual(r[1], [None], twin)
            self.assertEqual(r[2][0]['full_control_consent'], WV, twin)
            self.assertIn('t', r[3][0], twin)

    def test_in_the_daemon_the_service_waits_for_the_next_call(self):
        calls = [['rpcfull', 'ownvpn', {'action': 'off', 'version': 0}], ['set_mode', 'off'], ['daemon'], ['call', 'off_finish'],
                 ['filej', 'settings.json'], ['filej', 'off-pending.json'],
                 ['reinit'], ['rpcfull', 'ownvpn_status', {}], ['filej', 'off-pending.json']]
        for twin, a, _, _, _ in self.both(self.on, calls):
            r = a['results']
            self.assertEqual(r[3], [C('OWN-MODE-OFF-SAVED')], twin)
            self.assertEqual(r[4][0]['full_control_consent'], 0, (twin, 'cleared at once'))
            self.assertEqual(r[5][0].get('consent_cleared'), True, (twin, 'the marker stays: the service goes with the next non-daemon call'))
            self.assertEqual(r[8], [None], (twin, 'the next RPC process finished it'))

    def test_with_the_mode_off_it_is_immediate_as_before(self):
        calls = [['rpcfull', 'ownvpn', {'action': 'off', 'version': 0}], ['filej', 'settings.json'], ['filej', 'off-pending.json']]
        for twin, a, _, _, root in self.both(lambda c, r, o: self.on(c, r, o, mode='off'), calls):
            r = a['results']
            self.assertEqual((r[0][0]['code'], r[0][0]['done']), (C('OWN-MODE-OFF-SAVED'), True), twin)
            self.assertEqual(r[1][0]['full_control_consent'], 0, twin)
            self.assertEqual(r[2], [None], twin)
            self.assertFalse(os.path.exists(os.path.join(root, 'spawned.json')), twin)

    def test_a_new_confirmation_or_enable_drops_the_marker_not_the_consent(self):
        calls = [['rpcfull', 'ownvpn', {'action': 'off', 'version': 0}],
                 ['rpcfull', 'ownvpn', {'action': 'confirm', 'version': WV}], ['filej', 'off-pending.json'], ['filej', 'settings.json']]
        for twin, a, _, _, _ in self.both(self.on, calls):
            r = a['results']
            self.assertEqual(r[1][0]['code'], C('OWN-MODE-CONFIRMED'), twin)
            self.assertEqual(r[2], [None], twin)
            self.assertEqual(r[3][0]['full_control_consent'], WV, twin)
        calls = [['call', 'enable_check'], ['filej', 'off-pending.json'], ['filej', 'settings.json']]
        for twin, a, _, _, _ in self.both(lambda c, r, o: self.on(c, r, o, mode='off', marker={'t': 1}), calls):
            r = a['results']
            self.assertEqual(r[0], [None, True], (twin, 'the enable is reserved'))
            self.assertEqual(r[1], [None], twin)
            self.assertEqual(r[2][0]['full_control_consent'], WV, twin)

    def test_a_finished_return_with_a_marker_is_closed_by_the_next_status(self):
        calls = [['rpcfull', 'ownvpn_status', {}], ['filej', 'off-pending.json'], ['filej', 'settings.json']]
        for twin, a, _, _, _ in self.both(lambda c, r, o: self.on(c, r, o, mode='off', marker={'t': 1}), calls):
            r = a['results']
            self.assertEqual(r[1], [None], twin)
            self.assertEqual(r[2][0]['full_control_consent'], 0, twin)


class EnableOverAHeldBlock(Base):
    def test_the_hold_has_its_own_code(self):
        self.assertEqual(C('OWN-ENABLE-HOLD'), 'VPN-OWN-324')
        calls = [['call', 'enable_check'], ['rpcfull', 'ownvpn', {'action': 'enable', 'version': 0}]]
        for twin, a, _, _, _ in self.both(lambda c, r, o: self.on(c, r, o, mode='restoring', hold=True), calls):
            self.assertEqual(a['results'][0], [C('OWN-ENABLE-HOLD'), False], twin)
            self.assertEqual((a['results'][1][0]['code'], a['results'][1][0]['done']), (C('OWN-ENABLE-HOLD'), False), twin)
        for twin, a, _, _, _ in self.both(lambda c, r, o: self.on(c, r, o, mode='on'), [['call', 'enable_check']]):
            self.assertEqual(a['results'][0], [C('OWN-PLAN-NOOP'), False], (twin, 'no hold: the generic answer'))


class RpcMarks(Base):
    def hold_prep(self, conf, ram, root):
        self.on(conf, ram, root, mode='restoring', hold=True)

    def test_python_never_runs_a_marked_action_twice(self):
        for action, extra in (('hold_release', {}), ('refresh', {}), ('replace', {'base': 0})):
            def prep(conf, ram, root, action=action):
                self.hold_prep(conf, ram, root)
                self.put(ram, 'rpc-lua.json', {'action': action, 't': 5000})  # the clock of the harness is 5000.25
            a = self.both(prep, [['rpcfull', 'ownvpn', dict({'action': action}, **extra)], ['mode']])[0][1]
            r = a['results'][0][0]
            self.assertEqual((r['code'], r['done']), (C('OWN-PLAN-NOOP'), False), action)
            self.assertIsNotNone(r['status'], action)
            self.assertEqual(a['results'][1], ['restoring'], (action, 'nothing ran'))

    @SKIP
    def test_lua_writes_the_mark_before_hold_release_refresh_and_replace(self):
        for action, extra in (('hold_release', {}), ('refresh', {}), ('replace', {'base': 0})):
            a = self.both(self.hold_prep, [['rpcfull', 'ownvpn', dict({'action': action}, **extra)], ['filej', 'ram:rpc-lua.json']])[1][1]
            self.assertEqual(a['results'][1][0]['action'], action)

    @SKIP
    def test_lua_set_answers_when_the_status_fails(self):
        calls = [['break_status'], ['rpcfull', 'ownvpn', {'action': 'set:bridge', 'version': 0}], ['filej', 'settings.json']]
        a = self.both(lambda c, r, o: None, calls)[1][1]
        r = a['results'][1][0]
        self.assertEqual((r['done'], r['code']), (True, C('OWN-SETTING-SAVED')))
        self.assertIsNone(r['status'])
        self.assertEqual(a['results'][2][0]['bridge'], 'off')


class StopsNow(Base):
    def test_the_values_the_rules_act_with(self):
        calls = [['rpc', {'action': 'set:bridge_confirm', 'version': 90}], ['rpc', {'action': 'set:ovpn_login_pace', 'version': 4}],
                 ['reinit'], ['rpcfull', 'ownvpn_status', {}]]
        out = []
        for twin, a, _, _, _ in self.both(lambda c, r, o: None, calls):
            now = a['results'][3][0]['settings']['stops_now']
            out.append(now)
            self.assertLessEqual(set(now), set(S.ids()), twin)
            self.assertEqual((now['bridge_confirm'], now['ovpn_login_pace']), (90, 4), twin)
            # 10 sessions, 2 used by other devices (a12-98 AR-07, owner 28.11: the one default ov_stops.knob('sessions_others'))
            self.assertEqual(now['session_budget'], 10 - S.knob('sessions_others'), twin)
            self.assertEqual(now['storm'], S.val('storm'), twin)
            self.assertEqual(now['block_steps'], S.val('block_steps'), twin)
            self.assertEqual(now['ovpn_auth_pause'], S.val('ovpn_auth_pause'), twin)
            self.assertNotIn('kill_switch', now, twin)  # a rule with only its fixed default has no key
        if len(out) == 2:
            self.assertEqual(out[0], out[1], 'the twins agree on every value')

    def test_unit_and_the_account_guard_flag_are_exported(self):
        rows = js_var_text(ui_build.stops(), 'OV_STOPS')
        self.assertEqual(len(rows), len(S.RULES))
        for row, rule in zip(rows, S.RULES):
            self.assertEqual(row[:10], [rule['id'], row[1], rule['kind'], rule['value'], row[4], row[5], rule['ru'], rule['en'],
                                        rule['switchable'], rule['safety']])
            self.assertIn(row[10], ('s', ''))
            self.assertEqual(row[10], rule['unit'])
            self.assertEqual(row[11], rule['id'] in S.ACCOUNT_GUARDS)
        self.assertEqual({r[0] for r in rows if r[11]}, set(S.ACCOUNT_GUARDS))
        self.assertEqual(len(S.ACCOUNT_GUARDS), 8)
        secs = {r['id'] for r in S.RULES if r['unit'] == 's'}
        self.assertTrue({'failed_memory', 'heal_backoff', 'enable_wait', 'account_pause', 'handshake_wait'} <= secs)
        self.assertFalse({'storm', 'session_budget', 'fails_needed', 'bridge_flap', 'kill_switch'} & secs)


def js_var_text(text, name):
    return json.loads(re.search(r'^var %s=(.*);$' % name, text, re.M).group(1))


class AccountGuards(Base):
    def test_switching_a_guard_off_is_saved_and_said(self):
        self.assertEqual(C('OWN-ACCOUNT-GUARD-OFF'), 'VPN-OWN-326')
        other = [r for r in S.switchable() if r not in S.ACCOUNT_GUARDS][0]
        reqs = [('stop:' + g, 0) for g in S.ACCOUNT_GUARDS] + [('stop:master', 0), ('stop:storm', 1), ('stop:master', 1), ('stop:' + other, 0)]
        calls = [['rpcfull', 'ownvpn', {'action': a, 'version': v, 'ack': 'risk'}] for a, v in reqs]  # a95 F94-06: the page's confirmation
        for twin, a, _, ram, _ in self.both(lambda c, r, o: None, calls):
            for (action, v), res in zip(reqs, a['results']):
                r = res[0]
                self.assertTrue(r['done'], (twin, action))
                want = C('OWN-ACCOUNT-GUARD-OFF') if v == 0 and (action in ['stop:' + g for g in S.ACCOUNT_GUARDS] or action == 'stop:master') else None
                self.assertEqual(r['note'], want, (twin, action, v))
            events = Path(ram, 'events.log').read_text(encoding='utf-8')
            self.assertEqual(events.count('VPN-OWN-326'), len(S.ACCOUNT_GUARDS) + 1, twin)
            self.assertIn('rule=storm', events, twin)

    def test_a_refused_save_has_no_note(self):
        for twin, a, _, _, _ in self.both(lambda c, r, o: None, [['rpcfull', 'ownvpn', {'action': 'stop:kill_switch', 'version': 0}]]):
            self.assertEqual((a['results'][0][0]['done'], a['results'][0][0]['note']), (False, None), twin)


class ReadMethod(Base):
    def test_ownvpn_view_serves_only_the_two_reads(self):
        refused = ['', 'off', 'confirm', 'enable', 'set:bridge', 'stop:storm', 'edit', 'refresh', 'restore', 'hold_release', 'lane_put:x']
        calls = [['rpcfull', 'ownvpn_view', {'action': 'servers_get'}], ['rpcfull', 'ownvpn_view', {'action': 'lane_get:nope'}]] + \
               [['rpcfull', 'ownvpn_view', {'action': x, 'version': 0}] for x in refused] + [['filej', 'settings.json'], ['filej', 'off-pending.json']]
        for twin, a, _, _, _ in self.both(lambda c, r, o: self.on(c, r, o, mode='on'), calls):
            r = a['results']
            self.assertEqual((r[0][0]['code'], r[0][0]['why']), (C('OWN-EDIT-REFUSED'), 'no_copy'), (twin, 'the same read as through ownvpn'))
            self.assertEqual(r[1][0]['code'], C('OWN-LANE-LIST-REFUSED'), twin)
            for x, res in zip(refused, r[2:2 + len(refused)]):
                self.assertEqual((res[0]['done'], res[0]['code']), (False, C('OWN-VIEW-REFUSED')), (twin, x))
            self.assertEqual(r[-2][0], {'full_control': True, 'full_control_consent': WV}, (twin, 'nothing was changed'))
            self.assertEqual(r[-1], [None], twin)
        self.assertEqual(C('OWN-VIEW-REFUSED'), 'VPN-OWN-327')

    def test_the_command_line_of_both_twins_serves_the_method(self):
        """Nano a94 X1: `ov_main rpc ownvpn_view` (what the rpcd dispatcher runs) is not refused by the CLI gate of either twin."""
        import subprocess
        import tempfile
        for twin, argv in (('py', [sys.executable, str(T.PKG / 'py' / 'ov_main.py')]),
                           ('lua', [T.LUA, str(T.LIBLUA / 'ov_main.lua')] if T.LUA else None)):
            if argv is None:
                continue
            with tempfile.TemporaryDirectory() as d:
                conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
                os.makedirs(conf)
                r = subprocess.run(argv + ['--conf', conf, '--ram', ram, '--root', d, 'rpc', 'ownvpn_view'], input='{"action":"set:bridge"}',
                                   capture_output=True, text=True, encoding='utf-8', timeout=60)
                self.assertEqual(r.returncode, 0, (twin, r.stderr[-300:]))
                self.assertEqual(json.loads(r.stdout.strip().splitlines()[-1])['code'], C('OWN-VIEW-REFUSED'), twin)

    def test_the_old_pages_still_read_through_ownvpn(self):
        for twin, a, _, _, _ in self.both(lambda c, r, o: None, [['rpcfull', 'ownvpn', {'action': 'servers_get'}]]):
            self.assertEqual(a['results'][0][0]['code'], C('OWN-EDIT-REFUSED'), twin)


class Bounds(Base):
    def test_the_exported_range_is_what_cmd_setting_accepts(self):
        b = ui_build.bounds()
        self.assertEqual(set(b), set(ov_main.App.PAGE_SAVE) | set(ov_ovpn.PAGE) | {'hold_gl', 'bridge'})
        self.assertEqual(b['bridge_confirm'], [1, 3600])
        self.assertEqual((b['bridge_flap'], b['bridge_flap_window'], b['bridge_budget'], b['bridge_window'], b['bridge_stable'],
                          b['walk_fresh'], b['fails_needed'], b['warm_best']),
                         ([1, 100], [60, 86400], [1, 100], [60, 86400], [1, 86400], [1, 86400], [2, 10], [1, 2]))
        calls, want = [], []
        for k, (lo, hi) in sorted(b.items()):
            for v, ok in ((lo, True), (hi, True), (lo - 1, False), (hi + 1, False)):
                if v < 0:
                    continue
                calls.append(['setting', 'set:' + k, str(v)])
                want.append((k, v, C('OWN-SETTING-SAVED') if ok else C('OWN-SETTING-REFUSED')))
        for twin, a, _, _, _ in self.both(lambda c, r, o: None, calls):
            got = [(k, v, res[0]) for (k, v, _), res in zip(want, a['results'])]
            self.assertEqual(got, want, twin)

    def test_the_generated_files_carry_the_same_ranges(self):
        for name, var in (('ownvpn_data.js', 'OV_BOUNDS'), ('stops_data.js', 'OV_BOUNDS')):
            self.assertEqual(js_var(UI / name, var), ui_build.bounds(), name)


class Guard(Base):
    def test_the_status_says_what_the_firewall_holds(self):
        """a12-94 B-06: status.guard = None without a kernel read, {nft, ipt} from the observed state (ipt only under the iptables backend);
        the page claims «LAN always through VPN» / «IPv6 closed» only with the mode on and nft or ipt true. Both twins."""
        ks = [{'observed': None}, {'observed': {'nft_present': True}}, {'observed': {'nft_present': False}},
              {'observed': {'nft_present': False, 'ipt_hooked': True}}, {'leak_packets': None}]
        calls = [['call', 'status_guard_of', k] for k in ks]
        want = [[None], [{'nft': True, 'ipt': None, 'ok': True}], [{'nft': False, 'ipt': None, 'ok': False}],  # a95 F94-05: + ok
                [{'nft': False, 'ipt': True, 'ok': False}], [None]]
        for twin, a, _, _, _ in self.both(lambda c, r, o: None, calls):
            got = [[None if x == {} else ({k: (None if v == {} else v) for k, v in x.items()} if isinstance(x, dict) else x) for x in r]
                   for r in a['results']]
            self.assertEqual(got, want, twin)


class Titles(unittest.TestCase):
    def test_no_title_is_cut_or_holds_a_journal_word(self):
        codes = js_var(UI / 'ownvpn_data.js', 'OV_CODES')
        self.assertGreaterEqual(len(codes), 240)
        for code, row in codes.items():
            for t in (row[2], row[3]):
                self.assertFalse(t.endswith('…'), (code, t))
                self.assertNotIn('=', t, code)
                self.assertTrue(t.strip() and len(t) <= 90, (code, t))
        for c in ('VPN-OWN-324', 'VPN-OWN-325', 'VPN-OWN-326', 'VPN-OWN-327'):
            self.assertIn(c, codes)

    def test_the_mode_has_one_name(self):
        import ov_codes
        import errdb_own
        old = ('Полное управление VPN', 'Наш VPN', 'Full VPN control', 'Our VPN', 'Настройки → Детектор', 'Settings → Detector')
        texts = [t for row in ov_codes.ROWS for t in row[3:5]] + [errdb_own.AREA_TITLE] + [x for v in errdb_own.ACTION.values() for x in v] + \
                [x for v in errdb_own.ACTION_OVERRIDE.values() for x in v]
        for t in texts:
            for o in old:
                self.assertNotIn(o, t)
        lua = (T.LIBLUA / 'ov_codes.lua').read_text(encoding='utf-8')
        for o in old:
            self.assertNotIn(o, lua)


if __name__ == '__main__':
    unittest.main()
