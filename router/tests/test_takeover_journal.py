"""a12-41 takeover journal (takeover_journal.py; Lua twin lua/takeover_journal.lua driven on the same cases by lua/test_takeover_journal.lua):
gate off = nothing written and nothing changed, gate on = events with both clocks, the window and the sampler bounded, ONE JSON export."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
LIB = HERE.parent / 'files/usr/lib/homensai-vpn'
sys.path.insert(0, str(LIB))
import takeover_journal as tj  # noqa: E402

LUA = shutil.which('lua5.1') or shutil.which('lua')
SUITE = HERE / 'lua/test_takeover_journal.lua'
PARITY = HERE / 'lua/parity_takeover_journal.lua'


class World:
    def __init__(self, test, flag=None):
        self.tmp = tempfile.TemporaryDirectory();test.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, 'j');self.flag = os.path.join(self.tmp.name, 'on')
        self.t = [1000.0];self.spawned = []
        if flag is not None:Path(self.flag).write_text(flag)
        self.j = tj.Journal(self.dir, lambda: self.t[0], lambda: 1794744000.0 + (self.t[0] - 1000.0), [self.flag], self.spawned.append, 'python', 77)

    def read(self, name):
        p = os.path.join(self.dir, name)
        return open(p).read() if os.path.exists(p) else None

    def lines(self, name):
        return [json.loads(l) for l in (self.read(name) or '').split('\n') if l]

    def advance(self, seconds):
        self.t[0] += seconds;self.j._flag_at = None


class Gate(unittest.TestCase):
    def test_off_writes_nothing(self):
        w = World(self)
        self.assertFalse(w.j.enabled());self.assertIsNone(w.j.t0())
        self.assertFalse(w.j.event('x', {'a': 1}));self.assertFalse(w.j.cmd(['ip', '-4', 'rule', 'add'], 0, (1, 1)))
        self.assertFalse(w.j.phase('APPLYING'));self.assertFalse(w.j.window_start('t'));self.assertFalse(w.j.window_commit())
        self.assertFalse(os.path.exists(w.dir));self.assertEqual(w.spawned, [])

    def test_off_run_is_plain_subprocess_run(self):
        w = World(self)
        with mock.patch.object(tj.subprocess, 'run', return_value='R') as run:
            self.assertEqual(w.j.run(['ip', 'rule', 'add'], timeout=3), 'R')
        run.assert_called_once_with(['ip', 'rule', 'add'], timeout=3)
        self.assertFalse(os.path.exists(w.dir))

    def test_flag_modes(self):
        w = World(self, 'on');self.assertEqual(w.j.mode(), 'on')
        Path(w.flag).write_text('full\n');w.advance(2);self.assertEqual(w.j.mode(), 'full')
        os.unlink(w.flag);w.advance(2);self.assertIsNone(w.j.mode())

    def test_flag_cached_one_second(self):
        w = World(self, 'on');self.assertTrue(w.j.enabled());os.unlink(w.flag)
        w.t[0] += 0.5;self.assertTrue(w.j.enabled());w.t[0] += 0.6;self.assertFalse(w.j.enabled())


class Events(unittest.TestCase):
    def test_both_clocks_and_shape(self):
        w = World(self, 'on')
        self.assertTrue(w.j.event('probe', {'n': 3, 's': 'aé"b'}))
        row = w.lines('events.jsonl')[0]
        self.assertEqual(row, {'d': {'n': 3, 's': 'a??"b'}, 'k': 'probe', 'm': 1000000, 'p': 77, 'w': 1794744000000})
        self.assertEqual(w.read('events.jsonl'), '{"d":{"n":3,"s":"a??\\"b"},"k":"probe","m":1000000,"p":77,"w":1794744000000}\n')

    def test_cmd_filter_and_duration(self):
        w = World(self, 'on');s = w.j.t0();w.advance(0.25)
        self.assertTrue(w.j.cmd(['ip', '-4', 'rule', 'del', 'prio', '5000'], 0, s))
        self.assertFalse(w.j.cmd(['ip', '-4', 'rule', 'show'], 0, s))
        self.assertFalse(w.j.cmd(['iptables-save', '-t', 'nat'], 0, s))
        self.assertFalse(w.j.cmd(['nft', 'list', 'table', 'inet', 'x'], 0, s))
        self.assertTrue(w.j.cmd(['killall', '-HUP', 'dnsmasq'], 0, s))
        self.assertTrue(w.j.cmd(['conntrack', '-D', '-m', '0x1000/0xf000'], 1, s))
        self.assertTrue(w.j.cmd(['/etc/init.d/dnsmasq', 'restart'], 0, s))
        self.assertTrue(w.j.cmd(['ubus', '-t', '3', 'call', 'network.interface.wgclient1', 'down'], 0, s))
        self.assertFalse(w.j.cmd(['ubus', 'call', 'network.interface.wgclient1', 'status'], 0, s))
        rows = w.lines('events.jsonl')
        self.assertEqual(rows[0]['d'], {'a': 'ip -4 rule del prio 5000', 'c': 'ip', 'ms': 250, 'rc': 0})
        self.assertEqual((rows[0]['m'], rows[0]['w']), (1000000, 1794744000000))  # the START of the command
        self.assertEqual(len(rows), 5)

    def test_secrets_never_logged(self):
        self.assertEqual(tj.argv_text(['wg', 'set', 'wg0', 'private-key', 'SECRET', 'peer', 'x']), 'wg set wg0 private-key <hidden> peer x')

    def test_events_bounded_and_flagged(self):
        w = World(self, 'on')
        with mock.patch.object(tj, 'EVENTS_MAX_BYTES', 400):
            results = [w.j.event('e', {'i': i}) for i in range(30)]
        self.assertIn(False, results);self.assertLessEqual(os.path.getsize(os.path.join(w.dir, 'events.jsonl')), 400)
        self.assertTrue(json.loads(w.j.export())['events_truncated'])

    def test_long_line_cut(self):
        w = World(self, 'on');w.j.event('e', {'a': 'x' * 180, 'b': 'y' * 180, 'c': 'z' * 180, 'd': 'w' * 180})
        self.assertEqual(w.lines('events.jsonl')[0]['d']['cut'], 1)

    def test_run_wrapper_on(self):
        w = World(self, 'on')
        with mock.patch.object(tj.subprocess, 'run', return_value=mock.Mock(returncode=3)):
            w.j.run(['ip', 'route', 'replace', 'default'], timeout=1)
        with mock.patch.object(tj.subprocess, 'run', side_effect=subprocess.TimeoutExpired('x', 1)):
            with self.assertRaises(subprocess.TimeoutExpired):w.j.run(['nft', '-f', 'x'])
        rows = w.lines('events.jsonl');self.assertEqual([r['d']['rc'] for r in rows], [3, 'timeout'])


class Window(unittest.TestCase):
    def test_phase_opens_once_commit_sets_end_and_spawns_one_sampler(self):
        w = World(self, 'on')
        w.j.phase('SETTLING');self.assertIsNone(w.read('window.json'))
        w.advance(1);w.j.phase('APPLYING')
        self.assertEqual(len(w.spawned), 1);self.assertEqual(w.spawned[0][-1], 'sample')
        win = json.loads(w.read('window.json'));self.assertEqual((win['s_m'], win['e_m'], win['r']), (1001000, None, 'APPLYING'))
        w.advance(1);self.assertFalse(w.j.window_start('again'));self.assertEqual(len(w.spawned), 1)
        w.advance(60);w.j.phase('COMMITTED')
        win = json.loads(w.read('window.json'));self.assertEqual(win['e_m'], 1062000 + 30000);self.assertEqual(win['c_m'], 1062000)
        self.assertFalse(w.j.window_commit())
        kinds = [r['k'] for r in w.lines('events.jsonl')]
        self.assertEqual(kinds, ['phase', 'phase', 'window-start', 'window-again', 'phase', 'window-commit'])

    def test_sampler_stops_at_window_end_and_records_changes_only(self):
        w = World(self, 'on');w.j.window_start('t');w.j.window_commit()
        states = iter([{'a': 1}] * 5 + [{'a': 2}] * 5 + [{'a': 3}] * 1000)
        w.j.pid = 99
        rec = w.j.sample_loop(sleep=lambda s: w.advance(s), state_fn=lambda: next(states))
        self.assertEqual(rec['stop'], 'window');self.assertEqual(rec['ticks'], 300);self.assertEqual(rec['written'], 3)
        self.assertEqual(rec['tick_ms'], 100);self.assertLessEqual(rec['max_gap_ms'], 101)
        self.assertEqual([r['s'] for r in w.lines('samples.jsonl')], [{'a': 1}, {'a': 2}, {'a': 3}])
        self.assertFalse(os.path.exists(os.path.join(w.dir, 'sampler.pid')))

    def test_sampler_full_mode_writes_every_tick(self):
        w = World(self, 'full');w.j.window_start('t');w.j.window_commit()
        rec = w.j.sample_loop(sleep=lambda s: w.advance(s), state_fn=lambda: {'a': 1})
        self.assertEqual(rec['written'], rec['ticks']);self.assertEqual(rec['ticks'], 300)

    def test_sampler_bounds(self):
        w = World(self, 'on');w.j.window_start('t')  # never committed
        rec = w.j.sample_loop(sleep=lambda s: w.advance(s), state_fn=lambda: {'a': 1})
        self.assertIn(rec['stop'], ('max-window', 'max-ticks'));self.assertLessEqual(rec['ticks'], tj.MAX_TICKS)
        w2 = World(self, 'full');w2.j.window_start('t');w2.j.window_commit();n = [0]
        def grow():
            n[0] += 1;return {'a': n[0]}
        with mock.patch.object(tj, 'SAMPLES_MAX_BYTES', 700):
            rec = w2.j.sample_loop(sleep=lambda s: w2.advance(s), state_fn=grow)
        self.assertEqual(rec['stop'], 'max-bytes');self.assertLessEqual(os.path.getsize(os.path.join(w2.dir, 'samples.jsonl')), 700)

    def test_sampler_stops_when_flag_removed(self):
        w = World(self, 'on');w.j.window_start('t');cut = [0]
        def sleep(s):
            w.advance(s);cut[0] += 1
            if cut[0] == 3:os.unlink(w.flag)
        rec = w.j.sample_loop(sleep=sleep, state_fn=lambda: {'a': 1});self.assertEqual(rec['stop'], 'flag-off')

    def test_state_reader_shape(self):
        w = World(self, 'on')
        out = {'ip -4 rule show': '0:\tfrom all lookup local\n5000:\tfrom all iif br-lan lookup 5100\n',
               'ip -4 route show table 5100': 'default dev wgclient1\nblackhole default metric 65535\n',
               'iptables-save -t mangle': '-A R -j MARK --set-mark 0x1000\n-A R -j ACCEPT\n'}
        state = w.j.sample_state(lambda argv: out.get(' '.join(argv), ''))
        self.assertEqual(set(state), {'def', 'rules', 't5100', 'mark', 'dns', 'links'})
        self.assertTrue(state['rules'].startswith('2:'));self.assertTrue(state['mark'].startswith('1:'))
        self.assertEqual(state['t5100'], 'default dev wgclient1 | blackhole default metric 65535')


class Export(unittest.TestCase):
    def test_export_is_one_json_with_everything_sorted(self):
        w = World(self, 'on');w.j.window_start('t');w.advance(1);w.j.event('late');w.j.window_commit()
        w.j.sample_loop(sleep=lambda s: w.advance(s), state_fn=lambda: {'a': 1})
        doc = json.loads(w.j.export())
        self.assertEqual(sorted(doc), ['events', 'events_truncated', 'head', 'sampler', 'samples', 'samples_truncated', 'window'])
        self.assertEqual(doc['head']['v'], 1);self.assertEqual(doc['head']['runtime'], 'python');self.assertEqual(doc['head']['mode'], 'on')
        ms = [e['m'] for e in doc['events']];self.assertEqual(ms, sorted(ms));self.assertGreaterEqual(len(ms), 3)
        self.assertEqual(doc['samples'][0]['s'], {'a': 1});self.assertEqual(doc['sampler']['stop'], 'window')
        self.assertFalse(doc['events_truncated']);self.assertIsNotNone(doc['window']['e_m'])

    def test_export_empty_and_torn_lines(self):
        w = World(self, 'on');doc = json.loads(w.j.export());self.assertEqual((doc['events'], doc['samples'], doc['window']), ([], [], None))
        os.makedirs(w.dir);Path(w.dir, 'events.jsonl').write_text('{"k":"a","m":1}\n{"k":"torn","m"')
        self.assertEqual(len(json.loads(w.j.export())['events']), 1)

    def test_cli_export_to_file(self):
        w = World(self, 'on');w.j.event('x');out = os.path.join(w.tmp.name, 'out.json')
        with mock.patch.object(tj, '_default', w.j):self.assertEqual(tj.main(['export', out]), 0)
        self.assertEqual(json.loads(open(out).read())['events'][0]['k'], 'x')


class Hooks(unittest.TestCase):
    def test_gate_off_hooks_do_nothing(self):
        """The journal calls in the takeover path are inert with the flag off: no directory is created."""
        import own_carry
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        d = tj.Journal(os.path.join(tmp.name, 'j'), flags=[os.path.join(tmp.name, 'none')])
        with mock.patch.object(tj, '_default', d), mock.patch.object(tj.subprocess, 'run', return_value=mock.Mock(returncode=0, stdout=b'x')):
            own_carry.execute(['ip', '-4', 'rule', 'add', 'prio', '5000'])
            tj.phase('APPLYING');tj.window_start('x');tj.event('carry', {'t': 'x'})
        self.assertFalse(os.path.exists(d.dir))

    def test_gate_on_own_carry_execute_is_journaled(self):
        import own_carry
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        flag = os.path.join(tmp.name, 'on');Path(flag).write_text('on')
        d = tj.Journal(os.path.join(tmp.name, 'j'), flags=[flag])
        with mock.patch.object(tj, '_default', d), mock.patch.object(tj.subprocess, 'run', return_value=mock.Mock(returncode=0, stdout=b'x')):
            self.assertEqual(own_carry.execute(['ip', '-4', 'rule', 'del', 'prio', '5000']), (0, 'x'))
        self.assertEqual(json.loads(d.export())['events'][0]['d']['c'], 'ip')


@unittest.skipUnless(LUA, 'lua not available')
class LuaTwin(unittest.TestCase):
    def test_lua_suite(self):
        done = subprocess.run([LUA, str(SUITE)], cwd=str(HERE / 'lua'), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout.decode('utf8', 'replace'))

    def test_same_bytes_as_python(self):
        """Both runtimes write byte-identical events and window files for the same clocks."""
        w = World(self, 'on')
        for _ in range(2):
            w.j.event('probe', {'n': 3, 's': 'a"b'});w.advance(0.5)
        w.t[0] = 1001.0;w.j._flag_at = None  # the Lua driver's clock at the next step
        s = w.j.t0();w.advance(0.25);w.j.cmd(['ip', '-4', 'rule', 'del', 'prio', '5000'], 0, s)
        w.j.window_start('APPLYING');w.advance(1);w.j.window_commit()
        tmp = tempfile.mkdtemp();self.addCleanup(shutil.rmtree, tmp, True)
        done = subprocess.run([LUA, str(PARITY), tmp], cwd=str(HERE / 'lua'), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout.decode('utf8', 'replace'))
        for name in ('events.jsonl', 'window.json'):
            self.assertEqual(open(os.path.join(tmp, name)).read(), w.read(name), name)


if __name__ == '__main__':
    unittest.main()
