"""a12-97 (owner decision 27.11.2026 «модуль Авто задействовать не будем — отключи заглушкой»; review CRITIC-96 B-05): Auto is off in
this release. While the package ships /usr/share/homensai-vpn/auto-retired every Start is refused with AUTO-RETIRED (VPN-INST-187,
005-003-187) before anything is read, locked or written - Python auto_control.start (native_start, native_trial_start, the socket, the boot
resume, the experiment restart) and its Lua twin control_request.start give the same reply. Stop is untouched. Without the flag (the other
unit tests, a developer who removed it) Start behaves as before."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
LIB = HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0, str(LIB))
LUA = shutil.which('lua5.1') or shutil.which('lua')
REV = 'a'*32
REFUSED = {'accepted': False, 'blockers': ['AUTO-RETIRED']}


class AutoRetired(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.flag = self.root/'auto-retired'
        self.flag.write_text('VPN-INST-187\n')

    def test_the_package_ships_the_flag(self):
        shipped = HERE.parent/'files/usr/share/homensai-vpn/auto-retired'
        self.assertTrue(shipped.is_file(), 'the package carries the stub flag')
        self.assertIn('VPN-INST-187', shipped.read_text(encoding='utf-8'))
        import auto_control
        self.assertEqual(auto_control.AUTO_RETIRED_FLAG, '/usr/share/homensai-vpn/auto-retired')
        lua = (LIB/'lua/control_request.lua').read_text(encoding='utf-8')
        self.assertIn("M.AUTO_RETIRED_FLAG='/usr/share/homensai-vpn/auto-retired'", lua, 'the Lua twin reads the same flag')

    def test_python_start_refused_before_anything(self):
        import auto_control
        def boom(*a, **k):
            raise AssertionError('nothing is locked or read when Auto is retired')
        with patch.object(auto_control, 'AUTO_RETIRED_FLAG', str(self.flag)), patch.object(auto_control, 'owner_lock', boom), \
                patch.object(auto_control, 'revision_locked', boom):
            self.assertEqual(auto_control.start(REV, request_source='manual'), REFUSED)
            self.assertEqual(auto_control.start('stale', request_source='manual'), REFUSED, 'even a stale revision gets the stub code')
            self.assertEqual(auto_control.start(REV, trial_nonce='d'*32), REFUSED, 'native_trial_start too')
            self.assertEqual(auto_control.start(REV, request_source='boot'), REFUSED, 'the boot resume too')

    def test_python_without_flag_unchanged(self):
        import auto_control
        with patch.object(auto_control, 'AUTO_RETIRED_FLAG', str(self.root/'absent')):
            self.assertIsNone(auto_control.auto_retired_blocker())
            # the former first refusal still answers (the stub did not take its place)
            self.assertEqual(auto_control.start('stale', request_source='manual'), {'accepted': False, 'blockers': ['CONTROL-REVISION-STALE']})

    def test_python_native_start_rpc(self):
        import agent
        import auto_control
        with patch.object(auto_control, 'AUTO_RETIRED_FLAG', str(self.flag)), \
                patch.object(agent, 'RUNTIME', self.root/'run'), patch.object(auto_control, 'RUNTIME', self.root/'run'):
            (self.root/'run').mkdir()
            reply = agent.control_reply('native_start', {'control_revision': REV, 'request_source': 'manual'})
        self.assertEqual(reply.get('accepted'), False)
        self.assertEqual(reply.get('blockers'), ['AUTO-RETIRED'])
        self.assertFalse((self.root/'run/pair-auto-control.json').exists(), 'no Auto intent written')
        self.assertFalse((self.root/'run/auto-control.json').exists(), 'no Auto intent written')

    def test_stop_untouched(self):
        import auto_control
        import inspect
        self.assertNotIn('auto_retired_blocker', inspect.getsource(auto_control.stop), 'Stop never asks the stub')
        lua = (LIB/'lua/control_request.lua').read_text(encoding='utf-8')
        stop = lua[lua.index('function M.stop('):]
        stop = stop[:stop.index('\nend\n')]
        self.assertNotIn('auto_retired', stop, 'the Lua Stop never asks the stub')

    def test_error_database_has_the_code(self):
        d = json.loads((ROOT/'vendor/errors/errors.VPN.json').read_text(encoding='utf-8'))
        row = [x for x in d['codes'] if x['code'] == 'VPN-INST-187']
        self.assertEqual(len(row), 1)
        row = row[0]
        self.assertEqual(row['number'], '005-003-187')
        self.assertIn('AUTO-RETIRED', row['aliases'])
        for lang in ('ru', 'en'):
            self.assertTrue(row['title'][lang] and row['cause'][lang] and row['action'][lang], lang)
        errdb = (HERE.parent/'files/www/luci-static/resources/homensai-vpn/errdb.txt').read_text(encoding='utf-8')
        inst = [l for l in errdb.splitlines() if l.startswith('a INST 003 ')][0].split(' ', 3)[3].split('|')
        self.assertEqual(inst[186].split(','), ['AUTO-RETIRED'], 'the page table maps AUTO-RETIRED to number 187 of INST')

    @unittest.skipUnless(LUA, 'Lua 5.1 runtime absent; use homensai-vpn-python39:local')
    def test_lua_twin_same_reply(self):
        d = self.root/'lua'
        for sub in ('run', 'etc'):
            (d/sub).mkdir(parents=True)
        (d/'run/auto-control-revision.json').write_text(json.dumps({'revision': REV}))
        def run(action, flag):
            env = dict(os.environ, QA_ARGS=json.dumps({'control_revision': REV, 'request_source': 'manual'} if action == 'start' else
                                                      {'request_source': 'manual'}), QA_NOW=repr(time.time()))
            if flag:
                env['QA_AUTO_RETIRED_FLAG'] = str(flag)
            r = subprocess.run([LUA, str(HERE/'lua/test_control_request.lua'), '--dir', str(d), action], stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, timeout=60, env=env, cwd=str(HERE/'lua'))
            self.assertEqual(r.returncode, 0, r.stderr.decode(errors='replace'))
            return json.loads(r.stdout)
        self.assertEqual(run('start', self.flag), REFUSED)
        self.assertFalse((d/'run/pair-auto-control.json').exists(), 'Lua writes no Auto intent')
        self.assertNotEqual(run('start', self.root/'absent'), REFUSED, 'without the flag the Lua Start goes on as before')


if __name__ == '__main__':
    unittest.main()
