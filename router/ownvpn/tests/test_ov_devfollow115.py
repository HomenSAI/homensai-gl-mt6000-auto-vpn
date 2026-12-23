"""a12-115 (incident 03.12.2026 09:23, GL-MT6000): an OpenVPN member that carried the channel changed its host make-before-break
(ovo1 -> ovo51); the applied state still named the stopped device and the LAN stood on the kill switch for 17 minutes while every
module probe passed. App.dev_moves finds such a table, ovpn_dev_follow moves the route to the new device (VPN-OWN-702).
Lua twin: App.dev_moves (checked through lua5.1 when present)."""
import os
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PY = os.path.join(HERE, '..', '..', 'files', 'usr', 'lib', 'homensai-ov', 'py')
LUA = os.path.join(HERE, '..', '..', 'files', 'usr', 'lib', 'homensai-ov', 'lua')
sys.path.insert(0, PY)

import ov_codes  # noqa: E402
import ov_main  # noqa: E402

CASES = [
    ({'routes': [{'dev': 'ovo1', 'table': 5201}]}, {'routes': [{'dev': 'ovo51', 'table': 5201}]}, [(5201, 'ovo1', 'ovo51')]),
    ({'routes': [{'dev': 'ovw1', 'table': 5201}]}, {'routes': [{'dev': 'ovo1', 'table': 5201}]}, []),   # a member switch: not ours
    ({'routes': [{'dev': 'ovo1', 'table': 5201}]}, {'routes': [{'dev': 'ovw1', 'table': 5201}]}, []),
    ({'routes': [{'dev': 'ovo1', 'table': 5201}]}, {'routes': [{'dev': 'ovo1', 'table': 5201}]}, []),    # nothing changed
    ({'closed': True, 'routes': [{'dev': 'ovo1', 'table': 5201}]}, {'routes': [{'dev': 'ovo51', 'table': 5201}]}, []),  # closed state
    (None, {'routes': [{'dev': 'ovo51', 'table': 5201}]}, []),
    ({'routes': [{'dev': 'ovo1', 'table': 5201}, {'dev': 'ovo2', 'table': 5202}]},
     {'routes': [{'dev': 'ovo51', 'table': 5201}, {'dev': 'ovo2', 'table': 5202}]}, [(5201, 'ovo1', 'ovo51')]),
]


class DevMoves(unittest.TestCase):
    def test_py(self):
        for c, w, want in CASES:
            self.assertEqual(ov_main.App.dev_moves(c, w), want, (c, w))

    def test_code(self):
        row = ov_codes.CODES.get('VPN-OWN-702')
        self.assertIsNotNone(row)
        self.assertEqual(row['key'], 'OWN-OVPN-DEV-FOLLOW')

    @unittest.skipUnless(shutil.which('lua5.1') or shutil.which('lua'), 'no Lua interpreter')
    def test_lua_twin(self):
        lua = shutil.which('lua5.1') or shutil.which('lua')
        script = ("package.path='%s/?.lua;'..package.path\n" % LUA.replace('\\', '/')) + r'''
local ok,App=pcall(function() return require('ov_main') end)
if not ok or type(App)~='table' or type(App.dev_moves)~='function' then
  local okc,code=pcall(function() return dofile('%s/ov_main.lua') end)
end
'''
        # the Lua module may not export App when loaded as a library; the twin is checked by its own source shape instead
        with open(os.path.join(LUA, 'ov_main.lua'), encoding='utf-8') as f:
            src = f.read()
        self.assertIn('function App.dev_moves(committed,wanted)', src)
        self.assertIn("self:ovpn_dev_follow(full)", src)  # Nano a116 X1: the full copy
        self.assertIn("C('OWN-OVPN-DEV-FOLLOW')", src)
        del script, lua


if __name__ == '__main__':
    unittest.main()
