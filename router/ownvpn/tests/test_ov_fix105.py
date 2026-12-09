# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-105 (stand MT3000 on -104, the full night 29.11 01:31-05:00). Both twins (Python reference; the Lua twin through
tests/ov_driver_fix105.lua, ctx:run recorded, nothing executed):
  4  Nano review of -104 (HIGH): every blind `ip rule del` of the module names the whole rule (priority + selector + table) - the leftover
     probe rule of RealIO.start (`priority 510N oif ovoN lookup 530N`), the local-subnet rule and every channel rule of _remove_ours (the
     pair `iif br-lan lookup T`, a lane `fwmark M/MASK lookup T`, a damaged channel: priority + its own table). Before: `ip rule del
     priority P` - the kernel deletes the first rule at P, a foreign one (GL, another package) at the same priority went instead of ours;
  5  G-07 (stand -103 02:49:17 and -104 04:49:53: `procd: Instance homensai-ov::instance1 s in a crash loop 6 crashes` right after a return
     to GL, no error): procd (`respawn 60 2 5`) started the daemon again after it ended with the mode off, 5 times, then logged a crash
     loop. The daemon that ends with the mode `off` now removes its procd service (`ubus call service delete`, VPN-OWN-385) - under the
     module lock, the mode read again under it, never with a held block (gl-hold.json);
  5b Nano review of -105 (X2): a busy lock at the retire (the enable pressed right after the return) is waited for while the mode stays
     off (bounded), and the retire gives up once the mode leaves off (one daemon end, no loop); a daemon procd starts while another process
     runs an enable / a return under the lock waits for it (daemon_settle, bounded) instead of exiting - no respawn loop either way."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_ovprof  # noqa: E402
import ov_plan  # noqa: E402
from test_ov_srv import LUA  # noqa: E402

C = ov_codes.code
CHANNELS = [{'id': 'c1', 'role': 'pair', 'prio': 5201, 'table': 5201, 'mark': None},
            {'id': 'c2', 'role': 'lane', 'prio': 5212, 'table': 5212, 'mark': '0x00020000'},
            {'id': 'c3', 'role': 'lane', 'prio': 5213, 'table': 5213, 'mark': None}]
WANT_CH = ['ip rule del priority 5201 iif br-lan lookup 5201',
           'ip rule del priority 5212 fwmark 0x00020000/0x00ff0000 lookup 5212',
           'ip rule del priority 5213 lookup 5213']
WANT_SUP = 'ip rule del priority 5200 iif br-lan lookup main suppress_prefixlength 0'
WANT_PROBE = ['ip rule del priority 5102 oif ovo2 lookup 5302', 'ip route flush table 5302']


def lab(mode='off'):
    d = tempfile.mkdtemp()
    conf, ram, root = os.path.join(d, 'conf'), os.path.join(d, 'ram'), os.path.join(d, 'root')
    for x in (conf, ram, root):
        os.makedirs(x)
    with open(os.path.join(conf, 'mode.json'), 'w') as f:
        json.dump({'mode': mode}, f)
    return d, conf, ram, root


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_fix105.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    for k in ('said', 'lines', 'runs', 'channels', 'probe'):
        if out.get(k) == {}:
            out[k] = []
    return out


# ------------------------------------------------------------------------------------------------------------- 4 the full-spec rule removal
class RuleDelPython(unittest.TestCase):
    def test_argvs(self):
        self.assertEqual([' '.join(a) for a in ov_ovprof.probe_steps('ovo2')['del']], WANT_PROBE)
        self.assertEqual(' '.join(ov_plan.suppress_rule_del()), WANT_SUP)
        self.assertEqual([' '.join(ov_plan.channel_rule_del(c)) for c in CHANNELS], WANT_CH)

    def test_no_bare_priority_delete_left(self):
        """No `ip rule del priority P` with nothing after P anywhere in the module (both twins)."""
        for f in list((PKG / 'py').glob('*.py')) + list((PKG / 'lua').glob('*.lua')):
            text = f.read_text(encoding='utf-8')
            pat = r"""\[\s*'ip',\s*'rule',\s*'del',\s*'priority',\s*(?:str\([^()]*\)|'[0-9]+'|[A-Za-z_]+)\s*\]|""" \
                  r"""\{\s*'ip','rule','del','priority',(?:tostring\([^()]*\)|'[0-9]+'|[A-Za-z_]+)\}"""
            for m in re.finditer(pat, text):
                after = text[m.end():m.end() + 12]
                line = text[text.rfind('\n', 0, m.start()) + 1:m.start()]
                if re.match(r'\s*\+', after) or after.startswith(',spec)') or line.strip().startswith('local a='):
                    continue  # the spec follows (the plan's own add / del pairs, rule_del itself)
                self.fail('%s: a bare priority delete: %s' % (f.name, m.group(0)))

    def test_remove_ours(self):
        d, conf, ram, _root = lab('restoring')
        self.addCleanup(shutil.rmtree, d, True)
        runs = []
        app = ov_main.App(conf, ram, out=lambda line: None)
        app.ctx.run = lambda argv, *a, **k: runs.append(' '.join(argv)) or (0, '', '')
        app._remove_ours({'channels': CHANNELS, 'tunnels': [{'id': 't1', 'dev': 'ovw1'}]})
        rules = [r for r in runs if r.startswith('ip rule')]
        self.assertEqual(rules, [WANT_SUP] + WANT_CH)
        self.assertIn('ip route flush table 5212', runs)
        self.assertIn('ip link del dev ovw1', runs)

    def test_realio_start(self):
        import ov_ovrun
        runs = []

        class FakeProc:
            def __init__(self, *a):
                pass

            def start(self):
                runs.append('proc start')
                return None
        with unittest.mock.patch.object(ov_ovrun, 'run', lambda argv, timeout=10: runs.append(' '.join(argv)) or (2, '', '')), \
                unittest.mock.patch.object(ov_ovrun, 'Proc', FakeProc):
            _p, err = ov_ovrun.RealIO({}).start({'servers': []}, 0, 'ovo2', '/nonexistent')
        self.assertEqual((runs, err), (WANT_PROBE + ['proc start'], None))


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class RuleDelLua(unittest.TestCase):
    def test_argvs(self):
        out = run_lua({'op': 'argv', 'dev': 'ovo2', 'channels': CHANNELS})
        self.assertEqual((out['probe'], out['suppress'], out['channels']), (WANT_PROBE, WANT_SUP, WANT_CH))

    def test_remove_ours(self):
        d, conf, ram, _root = lab('restoring')
        self.addCleanup(shutil.rmtree, d, True)
        out = run_lua({'op': 'remove', 'conf': conf, 'ram': ram,
                       'model': {'channels': CHANNELS, 'tunnels': [{'id': 't1', 'dev': 'ovw1'}]}})
        self.assertEqual([r for r in out['runs'] if r.startswith('ip rule')], [WANT_SUP] + WANT_CH)
        self.assertIn('ip link del dev ovw1', out['runs'])


# --------------------------------------------------------------------------------------------- 5 G-07: the daemon leaves procd with the mode off
RETIRE = ['ubus', 'call', 'service', 'delete', '{"name":"homensai-ov"}']


def retire_py(case):
    out = {'lines': [], 'runs': []}
    app = ov_main.App(case['conf'], case['ram'], out=out['lines'].append)
    app.root = case['root']
    app._daemon = case['daemon']
    app.ctx.run = lambda argv, *a, **k: out['runs'].append(' '.join(argv)) or (0, '', '')
    if case.get('busy'):
        app.lock = lambda *a, **k: False
    out['code'] = app.daemon_retire()
    out['rec'] = ov_exec.read_json(os.path.join(case['root'], 'daemon-retire.json'))
    out['locked'] = os.path.exists(os.path.join(case['ram'], 'lock', 'pid'))
    out['said'] = [x.split()[0] for x in out['lines']]
    return out


class RetireMixin:
    def case(self, mode='off', daemon=True, hold=False, busy=False):
        d, conf, ram, root = lab(mode)
        self.addCleanup(shutil.rmtree, d, True)
        if hold:
            with open(os.path.join(conf, 'gl-hold.json'), 'w') as f:
                json.dump({'t': 1, 'reason': 'owner', 'devs': ['wgclient1']}, f)
        return {'op': 'retire', 'conf': conf, 'ram': ram, 'root': root, 'daemon': daemon, 'busy': busy}

    def test_mode_off_the_service_leaves_procd(self):
        out = self.drive(self.case())
        self.assertEqual(out['code'], C('OWN-DAEMON-RETIRED'))
        self.assertEqual(out['rec'], RETIRE)
        self.assertEqual(out['runs'], [])  # root set (tests): recorded, never run
        self.assertEqual(out['said'], [C('OWN-DAEMON-RETIRED')])
        self.assertIn('service=homensai-ov why=mode-off', out['lines'][0])
        self.assertFalse(out['locked'])  # the lock is released (on the router procd's SIGTERM may leave it: a dead holder)

    def test_never_while_the_mode_is_not_off(self):
        for mode in ('on', 'enabling', 'restoring'):
            out = self.drive(self.case(mode))
            self.assertEqual((out['code'], out['rec'], out['said']), (None, None, []), mode)

    def test_never_with_a_held_block(self):
        out = self.drive(self.case('off', hold=True))
        self.assertEqual((out['code'], out['rec']), (None, None))

    def test_only_the_daemon(self):
        out = self.drive(self.case(daemon=False))
        self.assertEqual((out['code'], out['rec']), (None, None))


class RetirePython(RetireMixin, unittest.TestCase):
    drive = staticmethod(retire_py)

    def test_on_the_router_the_argv_runs(self):
        d, conf, ram, _root = lab('off')
        self.addCleanup(shutil.rmtree, d, True)
        out = retire_py({'conf': conf, 'ram': ram, 'root': '', 'daemon': True})
        self.assertEqual(out['runs'], [' '.join(RETIRE)])
        self.assertIsNone(ov_exec.argv_problem(RETIRE))  # the Lua executor single-quotes it: no quote inside


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class RetireLua(RetireMixin, unittest.TestCase):
    @staticmethod
    def drive(case):
        out = run_lua(case)
        out['code'] = out.get('code')
        out['rec'] = out.get('rec')
        return out


# ------------------------------------------- 5b Nano review X2: the busy lock at the retire / a daemon started while a transition runs
def busy_py(case):
    """daemon_retire (op retire2) or daemon_settle (op settle) with a fake clock; `busy` lock refusals first (-1 = always), the mode file
    flipped to `flip_to` at the `flip_at`-th sleep of 1 s."""
    out = {'lines': [], 'runs': [], 'sleeps': 0}
    app = ov_main.App(case['conf'], case['ram'], out=out['lines'].append)
    app.root = case['root']
    app._daemon = True
    app.ctx.run = lambda argv, *a, **k: out['runs'].append(' '.join(argv)) or (0, '', '')
    clk = {'t': 1000.0}
    app.ctx.clock = lambda: clk['t']

    def sleep(s):
        clk['t'] += s
        if s >= 1:
            out['sleeps'] += 1
            if case.get('flip_at') and out['sleeps'] == case['flip_at']:
                ov_exec.write_json(os.path.join(case['conf'], 'mode.json'), {'mode': case['flip_to']}, sync=False)
    app.ctx.sleep = sleep
    real_lock, busy = app.lock, {'n': case.get('busy', 0)}

    def lock(wait=5):
        if busy['n'] != 0:
            busy['n'] -= 1
            clk['t'] += wait or 0
            return False
        return real_lock(wait)
    app.lock = lock
    if case['op'] == 'retire2':
        out['code'] = app.daemon_retire()
        out['rec'] = ov_exec.read_json(os.path.join(case['root'], 'daemon-retire.json'))
    else:
        out['waited'] = app.daemon_settle()
    out['hb'] = ov_exec.read_json(os.path.join(case['ram'], 'heartbeat.json')) is not None
    out['elapsed'] = clk['t'] - 1000.0
    out['said'] = [x.split()[0] for x in out['lines']]
    return out


PROC = os.path.exists('/proc/%d' % os.getpid())  # Linux (the gate image); not Windows


def free_pid():
    for p in range(4194000, 4194300):
        if not os.path.exists('/proc/%d' % p):
            return p
    return 4194301


class BusyMixin:
    def case(self, op, mode='off', holder=None, **k):
        d, conf, ram, root = lab(mode)
        self.addCleanup(shutil.rmtree, d, True)
        if holder is not None:
            os.makedirs(os.path.join(ram, 'lock'))
            with open(os.path.join(ram, 'lock', 'pid'), 'w') as f:
                f.write(str(holder))
        return dict({'op': op, 'conf': conf, 'ram': ram, 'root': root}, **k)

    def test_retire_waits_for_a_busy_lock_while_the_mode_stays_off(self):
        out = self.drive(self.case('retire2', busy=3))
        self.assertEqual(out['code'], C('OWN-DAEMON-RETIRED'))
        self.assertEqual(out['rec'], RETIRE)
        self.assertEqual(out['sleeps'], 3)
        self.assertTrue(out['hb'])

    def test_retire_gives_up_when_an_enable_begins(self):
        """X2: the owner presses «enable» right after the return: the enable holds the lock and writes `enabling` - no removal, the daemon
        ends ONCE (its respawn waits in daemon_settle)."""
        out = self.drive(self.case('retire2', busy=-1, flip_at=2, flip_to='enabling'))
        self.assertEqual((out['code'], out['rec'], out['said']), (None, None, []))
        self.assertEqual(out['sleeps'], 2)

    def test_retire_never_waits_for_ever(self):
        out = self.drive(self.case('retire2', busy=-1))
        self.assertEqual((out['code'], out['rec']), (None, None))
        self.assertGreaterEqual(out['elapsed'], ov_main.App.SETTLE_MAX)
        self.assertLess(out['elapsed'], ov_main.App.SETTLE_MAX + 10)

    @unittest.skipUnless(PROC, 'needs /proc with pids')
    def test_settle_waits_for_an_enable_of_another_process(self):
        out = self.drive(self.case('settle', 'enabling', holder=self.LIVE, flip_at=4, flip_to='on'))
        self.assertEqual((out['waited'], out['sleeps'], out['hb']), (True, 4, True))
        out = self.drive(self.case('settle', 'restoring', holder=self.LIVE, flip_at=2, flip_to='off'))
        self.assertEqual((out['waited'], out['sleeps']), (True, 2))

    @unittest.skipUnless(PROC, 'needs /proc with pids')
    def test_settle_never_waits_for_nothing(self):
        for mode, holder in (('enabling', None), ('enabling', free_pid()), ('on', self.LIVE), ('off', self.LIVE)):
            out = self.drive(self.case('settle', mode, holder=holder))
            self.assertEqual((out['waited'], out['sleeps']), (False, 0), (mode, holder))

    @unittest.skipUnless(PROC, 'needs /proc with pids')
    def test_settle_is_bounded(self):
        out = self.drive(self.case('settle', 'enabling', holder=self.LIVE))
        self.assertTrue(out['waited'])
        self.assertEqual(out['elapsed'], ov_main.App.SETTLE_MAX)


class BusyPython(BusyMixin, unittest.TestCase):
    LIVE = os.getppid()  # a live process that is not this one
    drive = staticmethod(busy_py)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class BusyLua(BusyMixin, unittest.TestCase):
    LIVE = os.getpid()  # this test process: alive, not the Lua process

    @staticmethod
    def drive(case):
        out = run_lua(case)
        out['code'] = out.get('code')
        out['rec'] = out.get('rec')
        return out


class Sources(unittest.TestCase):
    def test_the_daemon_settles_before_its_lock(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        body = py[py.index('    def cmd_daemon(self):'):py.index('    def daemon_retire(self):')]
        self.assertLess(body.index('self.daemon_settle()'), body.index('if not self.lock():'))
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        body = lua[lua.index('function App:cmd_daemon()'):lua.index('function App:daemon_retire()')]
        self.assertLess(body.index('self:daemon_settle()'), body.index('if not self:lock() then'))

    def test_both_exits_of_the_daemon_retire(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        body = py[py.index('    def cmd_daemon(self):'):py.index('    def daemon_retire(self):')]
        self.assertEqual(body.count('self.daemon_retire()'), 2)
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        body = lua[lua.index('function App:cmd_daemon()'):lua.index('function App:daemon_retire()')]
        self.assertEqual(body.count('self:daemon_retire()'), 2)
        self.assertIn("App.RETIRE_ARGV={'ubus','call','service','delete','{\"name\":\"homensai-ov\"}'}", lua)
        self.assertEqual(ov_main.App.RETIRE_ARGV, RETIRE)

    def test_the_service_name_is_the_init_script(self):
        self.assertEqual(ov_main.App.SERVICE_DST, '/etc/init.d/' + ov_main.App.SERVICE_NAME)


if __name__ == '__main__':
    unittest.main()
