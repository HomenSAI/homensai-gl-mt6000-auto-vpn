# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""R31 plain Linux/OpenWrt mode: gate, owned binding, servers, the ladder decision and one move (plain_owned.py, twin
lua/plain_owned.lua, shared cases plain_owned_cases.json). Developed and verified only in emulation."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB));sys.path.insert(0,str(HERE))
import plain_owned as PO  # noqa: E402
import gen_plain_lanes_cases as GL  # noqa: E402
import gen_plain_owned_cases as G  # noqa: E402

CASES=json.loads((HERE/'plain_owned_cases.json').read_text(encoding='utf-8'))
LUA=shutil.which('lua5.1') or shutil.which('lua')


def by_name(name):return next(c['expect'] for c in CASES['cases'] if c['name']==name)


class Shared(unittest.TestCase):
    def test_file_current(self):
        self.assertEqual((HERE/'plain_owned_cases.json').read_text(encoding='utf-8'),G.text(),'run python3 router/tests/gen_plain_owned_cases.py')

    def test_replay_python(self):
        for c in CASES['cases']:
            mdl=CASES['models'][c['model']] if c['model'] else None
            self.assertEqual(GL.run(PO,c['fn'],c['args'],mdl),c['expect'],c['name'])

    @unittest.skipUnless(LUA,'lua not installed')
    def test_lua_twin(self):
        out=subprocess.run([LUA,str(HERE/'lua/test_plain_owned.lua')],cwd=str(HERE.parent.parent),stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT,universal_newlines=True)
        self.assertEqual(out.returncode,0,out.stdout)


class OwnerRules(unittest.TestCase):
    def test_off_by_default_and_never_on_gl(self):
        self.assertEqual(by_name('gate plain-openwrt {}'),'PLAIN-OWNED-OFF')
        self.assertEqual(by_name('gate plain-openwrt None'),'PLAIN-OWNED-OFF')
        self.assertEqual(by_name("gate gl {'plain_owned': True}"),'PLAIN-OWNED-GL-FIRMWARE')
        self.assertIsNone(by_name("gate plain-openwrt {'plain_owned': True}"))

    def test_owner_stop_wins(self):
        for label in ('normal','fast','stable'):
            self.assertEqual(by_name('pick %s: owner Stop wins'%label)[0]['action'],'hold')

    def test_never_wan_when_nothing_answers(self):
        for label in ('normal','fast','stable'):
            self.assertEqual(by_name('pick %s: all down'%label)[0]['action'],'wait')
        steps=by_name('move_steps wireguard v4')
        self.assertFalse([s for s in steps['route'] if 'eth0' in s or 'wan' in ' '.join(s)])

    def test_stable_never_returns_by_itself(self):
        self.assertEqual(by_name('pick stable: return after three good passes')[0]['action'],'stay')
        self.assertEqual(by_name('pick normal: return after three good passes')[0]['to'],'s1')
        self.assertEqual(by_name('pick fast: return after one good pass')[0]['to'],'s1')

    def test_label_marks_emulation_only(self):
        self.assertIn('emulation',PO.LABEL_EN)
        self.assertIn('проверено только в эмуляции',PO.LABEL_RU)
        self.assertIn('по запросу клиента',PO.LABEL_RU)

    def test_servers_never_carry_keys(self):
        text=json.dumps(by_name('servers_from_rows'))
        for word in ('key','endpoint','address','password'):self.assertNotIn(word,text)


if __name__=='__main__':
    unittest.main()
