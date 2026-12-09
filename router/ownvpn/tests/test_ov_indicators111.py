# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 rc2 indicators (owner 01.12 ~17:15: «Главная» shows every mode / setting as an indicator, ui/indicators.js).
The status field the card «Режимы и настройки» reads for «Сессии OpenVPN: нужно N / разрешено M» (VPN-OWN-587): status.ovpn_need = the
daemon's <ram>/ovpn-need.json {member: {need, allowed, wait: [lines]}} verbatim (written by App.ovpn_need, onesession), None while it was
never written. Both twins (rpc ownvpn_status of a new process); read only - the status never writes the file."""
import json
import os
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_exec  # noqa: E402
import test_ov_reserveui111 as R  # noqa: E402  (the model with two providers; a module, so its tests are not collected here)
from test_ov_lanes86 import TWINS, Box  # noqa: E402

NEED = {'v1': {'need': 3, 'allowed': 2, 'wait': ['c4']}, 'v2': {'need': 3, 'allowed': 2, 'wait': ['c4']}, 'v3': {'need': 1, 'allowed': 1, 'wait': []}}


def norm(v):
    """The Lua cjson of the router (2.1.0, no empty_array) writes an empty list as {}: the page reads «wait» only when it is a list."""
    if isinstance(v, dict):
        return {k: ([] if k == 'wait' and x == {} else norm(x)) for k, x in v.items()}
    return v


class StatusOvpnNeed(unittest.TestCase):
    def test_status_carries_the_sessions_need(self):
        m, sec = R.two()
        for twin in TWINS:
            box = Box(self, m, sec, 'on')
            path = os.path.join(box.ram, 'ovpn-need.json')
            ov_exec.write_json(path, NEED)
            _s, st = box.run(twin, 'rpc', method='ownvpn_status', text='{}')
            self.assertEqual(norm(st['ovpn_need']), NEED, twin)
            self.assertEqual(norm(ov_exec.read_json(path)), NEED, twin)  # read only

    def test_status_without_the_file_says_none(self):
        m, sec = R.two()
        for twin in TWINS:
            box = Box(self, m, sec, 'on')
            _s, st = box.run(twin, 'rpc', method='ownvpn_status', text='{}')
            self.assertIn('ovpn_need', st, twin)
            self.assertIsNone(st['ovpn_need'], twin)
            self.assertFalse(os.path.exists(os.path.join(box.ram, 'ovpn-need.json')), twin)

    def test_a_damaged_or_wrong_file_says_none(self):
        m, sec = R.two()
        for raw in ('{"v1": {"need": 2', '[1, 2]', '"x"'):
            for twin in TWINS:
                box = Box(self, m, sec, 'on')
                with open(os.path.join(box.ram, 'ovpn-need.json'), 'w') as f:
                    f.write(raw)
                _s, st = box.run(twin, 'rpc', method='ownvpn_status', text='{}')
                self.assertIsNone(st['ovpn_need'], (twin, raw))

    def test_an_empty_map_stays_a_map(self):
        m, sec = R.two()
        for twin in TWINS:
            box = Box(self, m, sec, 'on')
            ov_exec.write_json(os.path.join(box.ram, 'ovpn-need.json'), {})
            _s, st = box.run(twin, 'rpc', method='ownvpn_status', text='{}')
            self.assertEqual(json.dumps(st['ovpn_need']), '{}', twin)  # «OpenVPN carries no line» on the page, never «no data»


if __name__ == '__main__':
    unittest.main()
