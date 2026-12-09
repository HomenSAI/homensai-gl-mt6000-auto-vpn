# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-72b (Nano full review of the module, private/ownvpn/NANO-FULL-72.ru.md, fixes before the first stand run):
- 1/2  watchdog: a lock holder is alive only when its pid is a module process (a reused pid is no longer `busy` for ever);
       broken=no-stamp stops the live daemon like silent/future (no restore in parallel with a daemon);
- 3    Lua Ctx:run has the 10 s deadline of the Python twin (code 127, the process is killed, no watcher is left behind);
- 4    Lua Proc:stop of a start that never saw its pid file stops OUR orphan openvpn (by its --writepid run dir), only ours;
- 5    agent.py ownvpn fallback never leaves the page without a JSON answer (timeout / OS error / undecodable bytes);
- 6    rpcd dispatcher: without the Lua module the call reaches agent.py with the unread request (fallback reachable);
- 7    lanedns: a damaged lanedns.json never crashes the resolver (Python), nor stops the Lua twin."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
FILES = HERE.parent.parent / 'files'
PKG = FILES / 'usr' / 'lib' / 'homensai-ov'
LUADIR = PKG / 'lua'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(FILES / 'usr' / 'lib' / 'homensai-vpn'))

LUA = shutil.which('lua5.1')
SH = shutil.which('sh')
DAEMON = b'/usr/bin/lua\0/usr/lib/homensai-ov/lua/ov_main.lua\0--conf\0/etc/homensai-ov\0daemon\0'
POSIX = os.name == 'posix'


def alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:  # a zombie is dead
        with open('/proc/%d/stat' % pid) as f:
            return f.read().split(') ')[-1][0] != 'Z'
    except OSError:
        return True


def reap_until_dead(p, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end:
        if p.poll() is not None:
            return True
        time.sleep(0.05)
    return False


@unittest.skipUnless(SH and POSIX, 'sh not installed')
class Watchdog(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = d.name
        self.conf = os.path.join(d.name, 'conf')
        self.ram = os.path.join(d.name, 'ram')
        self.proc = os.path.join(d.name, 'proc')
        for p in (self.conf, self.ram, self.proc):
            os.makedirs(p)
        with open(os.path.join(self.proc, 'uptime'), 'w') as f:
            f.write('1010.50 100.00\n')

    def fake(self, pid, cmdline):
        os.makedirs(os.path.join(self.proc, str(pid)), exist_ok=True)
        with open(os.path.join(self.proc, str(pid), 'cmdline'), 'wb') as f:
            f.write(cmdline)

    def put(self, path, obj):
        with open(path, 'w') as f:
            f.write(obj if isinstance(obj, str) else json.dumps(obj))

    def wd(self):
        env = dict(os.environ, OV_CONF=self.conf, OV_RAM=self.ram, OV_PROC=self.proc, OV_STALE='90', OV_CMD='echo CMD')
        r = subprocess.run([SH, str(PKG / 'service' / 'homensai-ov-watchdog.sh')], env=env, capture_output=True, text=True,
                           timeout=60)
        return r.stdout

    def lock_holder(self, pid):
        os.makedirs(os.path.join(self.ram, 'lock'))
        self.put(os.path.join(self.ram, 'lock', 'pid'), str(pid))

    def test_reused_lock_pid_is_not_busy(self):
        self.put(os.path.join(self.conf, 'mode.json'), {'mode': 'restoring'})
        self.fake(4242, b'/bin/sh\0-c\0sleep 100\0')  # alive, but not a module process: the holder died, its pid was reused
        self.lock_holder(4242)
        self.assertIn('strike=1 why=interrupted-restoring', self.wd())
        out = self.wd()
        self.assertIn('watchdog=recover why=interrupted-restoring', out)
        self.assertIn('CMD recover watchdog', out)

    def test_module_lock_holder_is_busy(self):
        self.put(os.path.join(self.conf, 'mode.json'), {'mode': 'enabling'})
        for cmd in (b'/usr/bin/lua\0/usr/lib/homensai-ov/lua/ov_main.lua\0--conf\0/etc/homensai-ov\0enable\0',
                    b'/usr/bin/python3\0/usr/lib/homensai-ov/py/ov_main.py\0restore\0'):
            self.fake(4243, cmd)
            self.lock_holder(4243)
            self.assertIn('watchdog=busy mode=enabling', self.wd(), cmd)
            shutil.rmtree(os.path.join(self.ram, 'lock'))

    def test_process_that_only_names_ov_main_is_not_a_lock_holder(self):
        self.put(os.path.join(self.conf, 'mode.json'), {'mode': 'restoring'})
        self.fake(4244, b'tail\0-f\0/var/log/homensai-ov/ov_main.log\0')  # Nano p1-D3: a reused pid that merely mentions ov_main
        self.lock_holder(4244)
        self.assertIn('strike=1 why=interrupted-restoring', self.wd())

    def test_only_the_interpreter_running_the_script_is_a_holder(self):
        self.put(os.path.join(self.conf, 'mode.json'), {'mode': 'restoring'})
        for cmd in (b'grep\x00-n\x00x\x00/usr/lib/homensai-ov/lua/ov_main.lua\x00', b'vi\x00/usr/lib/homensai-ov/py/ov_main.py\x00',
                    b'/bin/sh\x00-c\x00lua ov_main.lua enable\x00'):
            self.fake(4245, cmd)
            self.lock_holder(4245)
            self.assertNotIn('busy', self.wd(), cmd)
            shutil.rmtree(os.path.join(self.ram, 'lock'))
            os.remove(os.path.join(self.ram, 'watchdog.strikes'))
        for cmd in (b'lua\x00ov_main.lua\x00enable\x00', b'/usr/bin/lua5.1\x00/x/ov_main.lua\x00restore\x00',
                    b'/usr/bin/python3\x00-B\x00/x/py/ov_main.py\x00recover\x00'):
            self.fake(4245, cmd)
            self.lock_holder(4245)
            self.assertIn('watchdog=busy', self.wd(), cmd)
            shutil.rmtree(os.path.join(self.ram, 'lock'))

    def test_unreadable_uptime_judges_nothing(self):
        self.put(os.path.join(self.conf, 'mode.json'), {'mode': 'on'})
        victim = subprocess.Popen(['sleep', '100'])
        self.addCleanup(lambda: (victim.poll() is None) and (victim.kill(), victim.wait()))
        self.fake(victim.pid, DAEMON)
        self.put(os.path.join(self.ram, 'heartbeat.json'), {'pid': victim.pid, 'up': 5})
        os.remove(os.path.join(self.proc, 'uptime'))  # Nano p1-D4: the environment is broken, not the daemon
        for _ in range(3):
            self.assertIn('watchdog=skip why=no-uptime', self.wd())
        self.assertIsNone(victim.poll())
        self.assertFalse(os.path.exists(os.path.join(self.ram, 'watchdog.strikes')))

    def test_no_lock_and_unreadable_pid_are_not_busy(self):
        self.put(os.path.join(self.conf, 'mode.json'), {'mode': 'restoring'})
        self.assertIn('strike=1', self.wd())           # no lock at all
        self.lock_holder('')                            # an empty pid file
        self.assertIn('watchdog=recover', self.wd())

    def test_no_stamp_stops_the_live_daemon(self):
        self.put(os.path.join(self.conf, 'mode.json'), {'mode': 'on'})
        victim = subprocess.Popen(['sleep', '100'])
        self.addCleanup(lambda: (victim.poll() is None) and (victim.kill(), victim.wait()))
        self.fake(victim.pid, DAEMON)
        self.put(os.path.join(self.ram, 'heartbeat.json'), {'pid': victim.pid, 'ready': True})  # a daemon, but no `up` stamp
        self.assertIn('strike=1 why=no-stamp', self.wd())
        self.assertIsNone(victim.poll())                # the first strike does not touch it
        out = self.wd()
        self.assertIn('watchdog=restore why=no-stamp', out)
        self.assertIn('CMD restore watchdog', out)
        self.assertTrue(reap_until_dead(victim), 'the live daemon without a stamp must be killed before the restore')

    def test_silent_still_killed_and_no_daemon_never_kills(self):
        self.put(os.path.join(self.conf, 'mode.json'), {'mode': 'on'})
        bystander = subprocess.Popen(['sleep', '100'])  # the pid of a heartbeat whose process is NOT a daemon (reused pid)
        self.addCleanup(lambda: (bystander.poll() is None) and (bystander.kill(), bystander.wait()))
        self.fake(bystander.pid, b'/bin/sh\0-c\0sleep 100\0')
        self.put(os.path.join(self.ram, 'heartbeat.json'), {'pid': bystander.pid, 'up': 1000.2})
        self.wd()
        self.assertIn('why=no-daemon', self.wd())
        self.assertIsNone(bystander.poll(), 'an unrelated process (reused pid) is never killed')


@unittest.skipUnless(LUA and POSIX, 'lua5.1 not installed')
class LuaRun(unittest.TestCase):
    """Lua Ctx:run: the same deadline as py/ov_exec.Ctx.run (CMD_TIMEOUT 10 s -> 127), results as before otherwise."""

    def lua(self, body, timeout=60):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        prog = ("package.path=%r..'/?.lua;'..package.path\n"
                "local E=require('ov_exec')\n"
                "local ctx=E.ctx(%r,%r,{},nil)\n"
                "local json=require('cjson')\n" % (str(LUADIR), os.path.join(d.name, 'c'), os.path.join(d.name, 'r')) + body)
        r = subprocess.run([LUA, '-e', prog], capture_output=True, text=True, timeout=timeout)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1]), d.name

    def test_normal_commands_unchanged(self):
        res, d = self.lua("""
local out={}
local function put(k,rc,o,e) out[k]={rc,o,e} end
put('ok',ctx:run({'sh','-c','echo hi; echo err >&2; exit 0'}))
put('three',ctx:run({'sh','-c','echo x; exit 3'}))
put('stdin',ctx:run({'cat'},'secret\\n'))
put('missing',ctx:run({'/nonexistent/ov-b72-cmd'}))
put('env',ctx:run({'sh','-c','echo $WG_ENDPOINT_RESOLUTION_RETRIES'}))
put('capped',ctx:run({'sh','-c','printf 0123456789'},nil,4))
put('killed',ctx:run({'sh','-c','kill -9 $$'}))
print(json.encode(out))""")
        self.assertEqual(res['ok'], [0, 'hi\n', 'err\n'])
        self.assertEqual(res['three'][:2], [3, 'x\n'])
        self.assertEqual(res['stdin'], [0, 'secret\n', ''])
        self.assertEqual(res['missing'][0], 127)
        self.assertEqual(res['env'][:2], [0, '0\n'])
        self.assertEqual(res['capped'][0], 0)
        self.assertEqual(len(res['capped'][1]), 5)  # max+1 bytes: a longer answer shows as #out > max
        self.assertEqual(res['killed'][0], 137)      # a process that died by a signal is not a timeout
        self.assertEqual(os.listdir(os.path.join(d, 'r')), [], 'no command / marker file is left in the RAM dir')

    def test_hung_command_is_killed_with_127(self):
        t0 = time.time()
        res, d = self.lua("""
E.CMD_TIMEOUT=2
local t=os.time()
local rc,out,err=ctx:run({'sh','-c','exec sleep 31'})
local rc2,_,err2=ctx:run({'cat'},'k\\n')
print(json.encode({rc=rc,out=out,err=err,rc2=rc2,secs=os.time()-t}))""")
        self.assertEqual(res['rc'], 127)
        self.assertEqual(res['out'], '')
        self.assertIn('timeout', res['err'])
        self.assertEqual(res['rc2'], 0)
        self.assertLess(time.time() - t0, 15)
        self.assertEqual(os.listdir(os.path.join(d, 'r')), [])
        self.assertFalse(self.find_cmd(b'sleep\0' + b'31'), 'the hung command must be dead')

    def test_explicit_timeout_argument(self):
        res, _ = self.lua("""
local rc,out,err=ctx:run({'sleep','32'},nil,nil,1)
print(json.encode({rc=rc,err=err}))""")
        self.assertEqual(res['rc'], 127)
        self.assertIn('timeout after 1 s', res['err'])

    def test_no_watcher_left_behind(self):
        self.lua("""
E.CMD_TIMEOUT=37
for i=1,6 do ctx:run({'true'}) end
print('{}')""")
        time.sleep(0.5)
        self.assertFalse(self.find_cmd(b'sleep\0' + b'37'), 'the deadline watcher must end with its command')

    def test_many_quick_commands_leave_no_zombie_and_no_sleeper(self):
        """The first version orphaned a `sleep 1` and a subshell per command (thousands of zombies in a lab whose PID 1 does not reap)."""
        before = self.zombies()
        self.lua("""
for i=1,150 do ctx:run({'true'}) end
print('{}')""")
        time.sleep(1.5)
        self.assertLessEqual(self.zombies() - before, 3)
        self.assertLessEqual(self.count_cmd(b'sleep\x00' + b'1' + bytes([0])), 3)

    @staticmethod
    def zombies():
        n = 0
        for name in os.listdir('/proc'):
            if name.isdigit():
                try:
                    with open('/proc/%s/stat' % name) as f:
                        if f.read().rsplit(') ', 1)[-1][:1] == 'Z':
                            n += 1
                except OSError:
                    pass
        return n

    @staticmethod
    def count_cmd(needle):
        n = 0
        for name in os.listdir('/proc'):
            if name.isdigit():
                try:
                    with open('/proc/%s/cmdline' % name, 'rb') as f:
                        if needle in f.read():
                            n += 1
                except OSError:
                    pass
        return n

    @staticmethod
    def find_cmd(needle):
        for name in os.listdir('/proc'):
            if name.isdigit():
                try:
                    with open('/proc/%s/cmdline' % name, 'rb') as f:
                        if needle in f.read():
                            return True
                except OSError:
                    pass
        return False


@unittest.skipUnless(LUA and POSIX, 'lua5.1 not installed')
class OrphanStop(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = d.name
        os.symlink(shutil.which('sh'), os.path.join(self.d, 'openvpn'))  # a process whose cmdline names openvpn
        self.procs = []
        self.addCleanup(self.kill_all)

    def kill_all(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
                p.wait()

    def fake_openvpn(self, run_dir):
        p = subprocess.Popen([os.path.join(self.d, 'openvpn'), '-c', 'sleep 60; true', 'ov', run_dir + '/pid'])
        self.procs.append(p)
        time.sleep(0.3)
        return p

    def stop(self, run_dir):
        prog = ("package.path=%r..'/?.lua;'..package.path\n"
                "local P=require('ov_ovrun')\n"
                "local json=require('cjson')\n"
                "local proc=P.Proc({servers={{host='192.0.2.1',port=1194}}},0,'ovo1',%r,{},nil)\n"
                "local ok,waited=proc:stop()\n"
                "print(json.encode({ok=ok,waited=waited}))\n" % (str(LUADIR), run_dir))
        r = subprocess.run([LUA, '-e', prog], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_orphan_without_pid_file_is_stopped(self):
        run_dir = os.path.join(self.d, 'run', 'ovo1')
        os.makedirs(run_dir)
        mine = self.fake_openvpn(run_dir)
        other_dir = os.path.join(self.d, 'run', 'ovo2')
        os.makedirs(other_dir)
        other = self.fake_openvpn(other_dir)         # another run: never touched
        self.assertEqual(self.stop(run_dir), {'ok': True, 'waited': 0})
        self.assertTrue(reap_until_dead(mine), 'the orphan of this run dir must be stopped')
        self.assertFalse(os.path.exists(run_dir))
        self.assertIsNone(other.poll(), 'the process of another run dir is not ours')
        self.assertTrue(os.path.isdir(other_dir))

    def test_orphan_found_by_the_pid_file_too(self):
        run_dir = os.path.join(self.d, 'run', 'ovo1')
        os.makedirs(run_dir)
        mine = self.fake_openvpn(run_dir)
        with open(os.path.join(run_dir, 'pid'), 'w') as f:
            f.write(str(mine.pid))
        self.stop(run_dir)
        self.assertTrue(reap_until_dead(mine))

    def test_reused_pid_in_the_pid_file_is_not_killed(self):
        run_dir = os.path.join(self.d, 'run', 'ovo1')
        os.makedirs(run_dir)
        bystander = subprocess.Popen(['sleep', '60'])  # not openvpn, no --writepid of this dir
        self.procs.append(bystander)
        with open(os.path.join(run_dir, 'pid'), 'w') as f:
            f.write(str(bystander.pid))
        self.assertEqual(self.stop(run_dir), {'ok': True, 'waited': 0})
        self.assertIsNone(bystander.poll())
        self.assertFalse(os.path.exists(run_dir))

    def test_nothing_to_stop(self):
        run_dir = os.path.join(self.d, 'run', 'ovo1')
        self.assertEqual(self.stop(run_dir), {'ok': True, 'waited': 0})


class AgentFallback(unittest.TestCase):
    """agent.py `ownvpn` fallback: every failure of the child is a JSON answer with a code, never a traceback."""

    def call(self, effect=None, result=None, exists=True):
        import agent
        out = io.StringIO()
        run = mock.Mock(side_effect=effect, return_value=result)
        with mock.patch.object(agent, 'read_request', return_value=b'{"action":"","version":0}'), \
                mock.patch('os.path.exists', return_value=exists), mock.patch('subprocess.run', run), \
                contextlib.redirect_stdout(out):
            agent.rpc('ownvpn')
        self.assertEqual(run.call_count, 1 if exists else 0)
        return json.loads(out.getvalue())

    def test_timeout_is_gate_busy(self):
        a = self.call(effect=subprocess.TimeoutExpired('x', 60))
        self.assertEqual((a['done'], a['code'], a['status']), (False, 'VPN-OWN-048', None))

    def test_os_error_and_undecodable_output_are_mode_not_allowed(self):
        for e in (OSError('no python'), UnicodeDecodeError('utf-8', b'\xff', 0, 1, 'bad start byte'), ValueError('x')):
            a = self.call(effect=e)
            self.assertEqual((a['done'], a['code'], a['status']), (False, 'VPN-OWN-129', None), repr(e))

    def test_module_absent_is_mode_not_allowed(self):
        a = self.call(exists=False)
        self.assertEqual(a['code'], 'VPN-OWN-129')

    def test_answer_passes_and_empty_answer_is_mode_not_allowed(self):
        r = mock.Mock(stdout='{"done":true,"code":"X"}\n')
        self.assertEqual(self.call(result=r), {'done': True, 'code': 'X'})
        r = mock.Mock(stdout='  ')
        self.assertEqual(self.call(result=r)['code'], 'VPN-OWN-129')


@unittest.skipUnless(SH and POSIX, 'sh not installed')
class RpcdDispatcher(unittest.TestCase):
    """libexec/rpcd/homensai-vpn: no Lua module -> agent.py gets the call and the UNREAD request (code 129 fallback)."""

    def test_fallback_reachable_without_the_lua_module(self):
        if os.path.exists('/usr/lib/homensai-ov/lua/ov_main.lua'):
            self.skipTest('the module is installed on this host')
        with tempfile.TemporaryDirectory() as d:
            stub = os.path.join(d, 'stub.sh')
            with open(stub, 'w') as f:
                f.write('echo "ARGS:$*"; cat\n')
            src = (FILES / 'usr' / 'libexec' / 'rpcd' / 'homensai-vpn').read_text(encoding='utf-8')
            self.assertIn('/usr/bin/python3 /usr/lib/homensai-vpn/agent.py', src)
            script = os.path.join(d, 'rpcd.sh')
            with open(script, 'w') as f:
                f.write(src.replace('/usr/bin/python3 /usr/lib/homensai-vpn/agent.py', SH + ' ' + stub))
            for call in ('ownvpn', 'ownvpn_status'):
                r = subprocess.run([SH, script, 'call', call], input='{"action":"","version":0}', capture_output=True,
                                   text=True, timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout.splitlines(), ['ARGS:call ' + call, '{"action":"","version":0}'])


class LaneDnsDamaged(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.ram = d.name

    def put(self, text):
        with open(os.path.join(self.ram, 'lanedns.json'), 'w') as f:
            f.write(text)

    def resolver(self):
        import ov_lanedns
        r = ov_lanedns.Resolver(self.ram)
        self.addCleanup(r.close)
        return ov_lanedns, r

    def test_damaged_first_file_keeps_no_configuration_and_never_crashes(self):
        mod, r = self.resolver()
        for bad in ('{"port": 5', '[]', 'null', '5', '{"lanes": []}', '{"port": "x"}', '{"port": 0, "lanes": [{"set": "a"}]}',
                    '{"port": 0, "lanes": [3]}', '{"port": 0, "lanes": 7}'):
            self.put(bad)
            self.assertTrue(r.load(), bad)
            self.assertIsNone(r.listen, bad)
            self.assertIsNone(r.conf, bad)
        # the loop waits instead of select([None]) -> TypeError
        slept = []

        def stop(_s):
            slept.append(1)
            raise KeyboardInterrupt

        with mock.patch.object(mod.time, 'sleep', stop):
            with self.assertRaises(KeyboardInterrupt):
                r.run()
        self.assertEqual(slept, [1])

    def test_out_of_range_ports_bad_bytes_and_bad_servers_are_damaged_files(self):
        mod, r = self.resolver()
        for bad in ('{"port": 70000, "lanes": []}', '{"port": -1, "lanes": []}', '{"port": 0, "lanes": [{"set": "a", "sport": 99999}]}',
                    '{"port": 0, "lanes": [{"set": "a", "sport": 0, "servers": "192.0.2.1"}]}',
                    '{"port": 0, "lanes": [{"set": 5, "sport": 0}]}', '{"port": 0, "lanes": [{"set": "a", "sport": 0, "servers": [8888]}]}', '{"port": 0, "lanes": [{"set": "a", "sport": 0, "servers": null}]}'):
            self.put(bad)
            self.assertTrue(r.load(), bad)
            self.assertIsNone(r.listen, bad)
        with open(os.path.join(self.ram, 'lanedns.json'), 'wb') as f:  # a cut multibyte character
            f.write('{"port": 0, "lanes": [{"set": "\u044f'.encode('utf-8')[:-1])
        self.assertTrue(r.load())
        self.assertIsNone(r.listen)
        self.put(json.dumps({'port': 0, 'lanes': [{'set': 'a', 'sport': 0, 'servers': ['192.0.2.1']}]}))
        self.assertTrue(r.load())
        self.assertIsNotNone(r.listen)

    def test_good_file_after_a_damaged_one_and_damage_keeps_the_old_one(self):
        _mod, r = self.resolver()
        self.put('{broken')
        self.assertTrue(r.load())
        self.put(json.dumps({'port': 0, 'lanes': [{'set': 'a', 'sport': 0}]}))
        self.assertTrue(r.load())
        self.assertIsNotNone(r.listen)
        self.assertEqual(sorted(r.ups), ['a'])
        listen = r.listen
        self.put('{"port": 0, "lanes": [{"set": "a"}]}')  # damaged later: the old configuration stays
        self.assertTrue(r.load())
        self.assertIs(r.listen, listen)
        self.assertEqual(sorted(r.ups), ['a'])

    def test_gone_file_ends_the_resolver(self):
        _mod, r = self.resolver()
        self.assertFalse(r.load())

    def test_bind_failure_is_retried(self):
        _mod, r = self.resolver()
        port = 0
        with mock.patch('socket.socket.bind', side_effect=OSError('in use')):
            self.put(json.dumps({'port': port, 'lanes': []}))
            self.assertTrue(r.load())
        self.assertIsNone(r.listen)
        self.assertIsNone(r.text)  # the same file is tried again on the next pass
        self.assertTrue(r.load())
        self.assertIsNotNone(r.listen)


def lua_has_sockets():
    if not (LUA and POSIX):
        return False
    r = subprocess.run([LUA, '-e', "os.exit((pcall(require,'socket') or pcall(require,'nixio')) and 0 or 1)"])
    return r.returncode == 0


@unittest.skipUnless(lua_has_sockets(), 'lua5.1 with luasocket / nixio not installed (the lab image has it)')
class LaneDnsLuaDamaged(unittest.TestCase):
    def test_damaged_file_does_not_stop_the_lua_resolver(self):
        with tempfile.TemporaryDirectory() as ram:
            cfg = os.path.join(ram, 'lanedns.json')
            with open(cfg, 'w') as f:
                f.write('{"port": 5')
            env = dict(os.environ, LUA_PATH=str(LUADIR) + '/?.lua;;')
            p = subprocess.Popen([LUA, str(LUADIR / 'ov_lanedns.lua'), '--ram', ram], env=env, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True)
            try:
                time.sleep(2.5)
                self.assertIsNone(p.poll(), 'the resolver must wait for a good file: ' + str(p.poll()))
                with open(cfg, 'w') as f:
                    f.write('{"port": 0, "lanes": [{"set": "a"}]}')  # a lane without a sport is damaged as well
                time.sleep(1.5)
                self.assertIsNone(p.poll())
                os.remove(cfg)                                          # the configuration is gone: a clean exit
                try:
                    out, err = p.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    self.fail('the resolver did not end when its configuration was removed')
                self.assertEqual(p.returncode, 0, out + err)
            finally:
                if p.poll() is None:
                    p.send_signal(signal.SIGKILL)
                    p.wait()

    def test_taken_port_is_retried_and_odd_values_are_damage(self):
        import socket
        with tempfile.TemporaryDirectory() as ram:
            cfg = os.path.join(ram, 'lanedns.json')
            taken = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)  # no SO_REUSEADDR: the resolver's bind must fail
            taken.bind(('127.0.0.1', 0))
            port = taken.getsockname()[1]
            self.addCleanup(taken.close)
            with open(cfg, 'w') as f:
                json.dump({'port': port, 'lanes': []}, f)
            env = dict(os.environ, LUA_PATH=str(LUADIR) + '/?.lua;;')
            p = subprocess.Popen([LUA, str(LUADIR / 'ov_lanedns.lua'), '--ram', ram], env=env, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True)
            try:
                time.sleep(2.5)
                self.assertIsNone(p.poll(), 'a taken port must not kill the resolver: ' + str(p.poll()))
                taken.close()
                time.sleep(2.5)  # the next pass binds it
                probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self.addCleanup(probe.close)
                with self.assertRaises(OSError):
                    probe.bind(('127.0.0.1', port))
                self.assertIsNone(p.poll())
                with open(cfg, 'w') as f:  # out of range / servers not a list: damaged, the old configuration stays
                    f.write('{"port": 70000, "lanes": []}')
                time.sleep(1.5)
                with open(cfg, 'w') as f:
                    f.write('{"port": %d, "lanes": [{"set": "a", "sport": 0, "servers": "x"}]}' % port)
                time.sleep(1.5)
                good = {'port': port, 'lanes': [{'set': 'a', 'domains': ['example.test'], 'servers': ['192.0.2.1'], 'sport': 0}]}
                with open(cfg, 'w') as f:  # a good file: lane `a` for example.test
                    json.dump(good, f)
                time.sleep(1.5)
                query = bytes.fromhex('123401000001000000000000') + b'\x07example\x04test\x00' + bytes.fromhex('00010001')
                for lanes in ('"x"', '7', 'true', '{"a": 1}',
                              '[{"set": "a", "domains": ["example.test"], "servers": [8888], "sport": 0}]'):  # not a list / not strings
                    with open(cfg, 'w') as f:
                        f.write('{"port": %d, "lanes": %s}' % (port, lanes))
                    time.sleep(1.2)
                    c = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    c.sendto(query, ('127.0.0.1', port))  # a query of the lane: an old (garbage) configuration would crash on it
                    c.close()
                    time.sleep(0.5)
                    self.assertIsNone(p.poll(), lanes)
                self.assertIsNone(p.poll())
            finally:
                if p.poll() is None:
                    p.send_signal(signal.SIGKILL)
                    p.wait()


if __name__ == '__main__':
    unittest.main()
