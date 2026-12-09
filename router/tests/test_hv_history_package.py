"""The optional C history journal in the package (owner decision 08.11.2026; 2.1.0-alpha12): the recorded aarch64 build
of c/tools/hv-history.c ships byte for byte as an executable, OFF by default (no `option c_history '1'` in the shipped
config), wired only through lua/c_journal.lua; Lua and Python stay the writers otherwise. The parity of the program
itself: test_c_history.py (Python = Lua = C, and Lua alone = Lua + C journal)."""
import hashlib
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build_ipk  # noqa: E402

PROGRAM = ROOT/'files/usr/lib/homensai-vpn/bin/hv-history'
RECORD = ROOT.parent/'c/hv-history.aarch64.sha256'
LUA = ROOT/'files/usr/lib/homensai-vpn/lua'


class HvHistoryPackage(unittest.TestCase):
    def test_package_file_is_the_recorded_reproducible_aarch64_build(self):
        data = PROGRAM.read_bytes()
        digest, name = RECORD.read_text(encoding='ascii').split()
        self.assertEqual(name, 'hv-history')
        self.assertEqual(hashlib.sha256(data).hexdigest(), digest)
        self.assertEqual(data[:5], b'\x7fELF\x02')                      # ELF64
        self.assertEqual(int.from_bytes(data[16:18], 'little'), 2)      # ET_EXEC: static, no loader needed
        self.assertEqual(int.from_bytes(data[18:20], 'little'), 183)    # EM_AARCH64
        self.assertNotIn(b'/lib/ld-musl', data)                         # no dynamic interpreter
        self.assertLess(len(data), 512*1024)

    def test_ipk_ships_it_executable_and_byte_for_byte(self):
        files = {name: (payload, mode) for name, payload, mode in build_ipk.selected_files()}
        self.assertEqual(files['usr/lib/homensai-vpn/bin/hv-history'], (PROGRAM.read_bytes(), 0o755))
        manifest = files[build_ipk.MANIFEST_PATH][0].decode()
        self.assertIn('%s 0755 /usr/lib/homensai-vpn/bin/hv-history' % hashlib.sha256(PROGRAM.read_bytes()).hexdigest(), manifest)

    def test_off_by_default(self):
        config = (ROOT/'files/etc/config/homensai_vpn').read_text(encoding='utf8')
        self.assertIsNone(re.search(r"^\s*option\s+c_history\s+'?1'?\s*$", config, re.M))
        text = (LUA/'c_journal.lua').read_text(encoding='utf8')
        self.assertIn("return value=='1'", text)
        self.assertIn("M.PROGRAM='/usr/lib/homensai-vpn/bin/hv-history'", text)

    def test_only_the_lua_supervisor_envs_wire_it(self):
        wired = sorted(path.name for path in LUA.glob('*.lua') if "require('c_journal')" in path.read_text(encoding='utf8'))
        self.assertEqual(wired, ['auto.lua', 'hv_core.lua'])
        self.assertNotIn('c_journal', (ROOT/'files/usr/lib/homensai-vpn/native_history.py').read_text(encoding='utf8'))


if __name__ == '__main__':
    unittest.main()
