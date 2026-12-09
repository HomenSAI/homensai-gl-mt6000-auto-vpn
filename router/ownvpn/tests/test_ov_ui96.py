# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-96: Fable's review of -95 (private/fix-a1270/FABLE-95-B.ru.md). Both twins (the Twins harness of test_ov_a82m):
- B95-02 the daemon start (the boot) resolves a pending off left by a power cut / a restart: mode on -> the marker goes, the consent stays,
  VPN-OWN-329 why=boot is said at once (the off is not resumed unattended); mode off (the boot finished the return) -> the off completes;
  a held block keeps the marker; a failure never breaks the start (VPN-OWN-330).
- B95-03 the outcome of a failed off (off-result.json) goes when the mode becomes off.   B95-04 hold_finish never raises from off_finish.
- B95-05 the page's default of every module number row is the module's own default."""
import json
from pathlib import Path
import re
import unittest

import test_ov_a82m as T
import test_ov_ui94 as U

import ov_main  # noqa: E402
import ov_mode  # noqa: E402

C = ov_main.C
WV = ov_mode.WARNING_VERSION
UI = Path(__file__).resolve().parent.parent.parent / 'ui'


def events(ram):
    p = Path(ram, 'events.log')
    return p.read_text(encoding='utf-8') if p.exists() else ''


class BootWithAPendingOff(U.Base):
    def test_mode_on_keeps_the_consent_and_says_329_at_once(self):
        calls = [['daemon'], ['call', 'off_boot'], ['filej', 'off-pending.json'], ['filej', 'settings.json'], ['filej', 'ram:off-result.json'], ['mode']]
        for twin, a, _, ram, _ in self.both(lambda c, r, o: self.on(c, r, o, mode='on', marker={'t': 1}), calls):
            r = a['results']
            self.assertEqual(r[1], [C('OWN-OFF-NOT-DONE')], twin)
            self.assertEqual(r[2], [None], (twin, 'no marker left for a later automatic return'))
            self.assertEqual(r[3][0]['full_control_consent'], WV, (twin, 'the consent stays'))
            self.assertEqual(r[4][0]['why'], 'boot', twin)
            self.assertEqual(r[5], ['on'], (twin, 'the off is not resumed unattended'))
            self.assertIn('why=boot', events(ram), twin)

    def test_a_return_the_boot_finished_completes_the_off(self):
        calls = [['daemon'], ['call', 'off_boot'], ['filej', 'settings.json'], ['filej', 'off-pending.json']]
        for twin, a, _, _, _ in self.both(lambda c, r, o: self.on(c, r, o, mode='off', marker={'t': 1}), calls):
            r = a['results']
            self.assertEqual(r[1], [C('OWN-MODE-OFF-SAVED')], twin)
            self.assertEqual(r[2][0]['full_control_consent'], 0, (twin, 'the owner asked for the off'))
            self.assertTrue(r[3][0].get('consent_cleared'), (twin, 'the service goes with the next page call (not from the daemon)'))

    def test_a_held_block_keeps_the_marker(self):
        calls = [['daemon'], ['call', 'off_boot'], ['filej', 'off-pending.json']]
        for twin, a, _, _, _ in self.both(lambda c, r, o: self.on(c, r, o, mode='restoring', hold=True, marker={'t': 1}), calls):
            self.assertEqual(a['results'][1], [None], twin)
            self.assertIn('t', a['results'][2][0], twin)

    def test_a_failure_never_breaks_the_start(self):
        calls = [['daemon'], ['break_off_finish'], ['call', 'off_boot']]
        for twin, a, _, ram, _ in self.both(lambda c, r, o: self.on(c, r, o, mode='off', marker={'t': 1}), calls):
            self.assertEqual(a['results'][2], [None], twin)
            self.assertIn('VPN-OWN-330', events(ram), twin)

    def test_the_daemon_start_calls_it_under_the_lock(self):
        py = (T.PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (T.LIBLUA / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertRegex(py, r"code = self\.cmd_boot\(\)\n\s+self\.off_boot\(\)")
        self.assertRegex(lua, r"local c=self:cmd_boot\(\)\n\s+self:off_boot\(\)")


class OutcomeGoesWithTheMode(U.Base):
    def test_set_mode_off_removes_the_outcome(self):
        def prep(conf, ram, root):
            self.on(conf, ram, root, mode='on')
            self.put(ram, 'off-result.json', {'code': C('OWN-OFF-NOT-DONE'), 'cause': None, 'why': 'lost', 'mode': 'on', 't': 1})
        calls = [['set_mode', 'on'], ['filej', 'ram:off-result.json'], ['set_mode', 'off'], ['filej', 'ram:off-result.json']]
        for twin, a, _, _, _ in self.both(prep, calls):
            self.assertEqual(a['results'][1][0]['code'], C('OWN-OFF-NOT-DONE'), twin)
            self.assertEqual(a['results'][3], [None], twin)


class HoldFinishNeverRaises(U.Base):
    def test_a_failing_finish_is_said(self):
        calls = [['break_off_finish'], ['call', 'hold_finish', 'owner'], ['mode']]
        for twin, a, _, ram, _ in self.both(lambda c, r, o: self.on(c, r, o, mode='restoring', hold=True, marker={'t': 1}), calls):
            self.assertEqual(a['results'][1], [C('OWN-GL-HOLD-RELEASED')], twin)
            self.assertIn('VPN-OWN-330', events(ram), twin)


class PageDefaults(unittest.TestCase):
    def test_every_module_number_row_shows_the_module_default(self):
        text = (UI / 'settings_table.js').read_text(encoding='utf-8')
        rows = re.findall(r"\{id:'([a-z_]+)',sec:\d,[^\n]*?ctl:'number'[^\n]*?def:([0-9.]+),[^\n]*?read:'own\.([a-z_]+)'", text)
        self.assertGreater(len(rows), 5)
        for rid, d, key in rows:
            if key in ov_main.SETTINGS and isinstance(ov_main.SETTINGS[key], (int, float)) and not isinstance(ov_main.SETTINGS[key], bool):
                self.assertEqual(float(d), float(ov_main.SETTINGS[key]), (rid, key))
        self.assertIn(('warm_best', '2', 'warm_best'), rows)


if __name__ == '__main__':
    unittest.main()
