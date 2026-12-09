"""a12-67: the cached 'status' answer (private/fix-a1266/STATUS-CACHE.ru.md).

- status_cache.py against the shared cases (router/tests/status_cache_cases.json; the Lua twin runs the same cases in
  tests/lua/test_status_cache.lua, run here too when lua5.1 is present);
- the rpcd plugin (router/files/usr/libexec/rpcd/homensai-vpn) prints exactly status_cache.serve()/busy() for the
  files it finds, never calls ubus/Lua/Python while a snapshot exists, waits at most ~1 s for a newer one, and lets only
  ONE call take the slow path while no snapshot exists (20 concurrent calls: 1 bridge call, 19 immediate answers).
"""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parents[0]/'files/usr/lib/homensai-vpn'
PLUGIN = TESTS.parents[0]/'files/usr/libexec/rpcd/homensai-vpn'
sys.path.insert(0, str(ROOT))
import status_cache as sc  # noqa: E402

CASES = json.loads((TESTS/'status_cache_cases.json').read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')


class SharedCases(unittest.TestCase):
    def test_part(self):
        for c in CASES['part']:
            self.assertEqual(sc.part(c['text']), c['part'], c['text'])

    def test_file(self):
        for c in CASES['file']:
            self.assertEqual(sc.file(c['part'], c['uptime'], c['wall']), c['out'])

    def test_due(self):
        for c in CASES['due']:
            self.assertEqual(sc.due(c['now'], c['last'], c['want'], c['has_part'], c['published']), c['due'], c['why'])

    def test_code(self):
        for c in CASES['code']:
            self.assertEqual(sc.code(c['age']), c['code'])

    def test_serve_and_busy(self):
        for c in CASES['serve']:
            out = sc.serve(c['part'], c['server_time'], c['age'])
            self.assertEqual(out, c['out'])
            json.loads(out)
        for c in CASES['busy']:
            out = sc.busy(c['published'], c['server_time'])
            self.assertEqual(out, c['out'])
            json.loads(out)

    def test_snapshot(self):
        for c in CASES['snapshot']:
            self.assertEqual(sc.snapshot(c['reply'], c['cost_ms']), c['part'])
            self.assertIn('server_time', c['reply'], 'the caller\'s reply is not changed')

    def test_constants_match_the_lua_twin_and_the_plugin(self):
        lua = (ROOT/'lua/status_cache.lua').read_text(encoding='utf-8')
        for name in ('PART', 'WANT', 'LOCK', 'CODE_OLD', 'CODE_BUSY'):
            self.assertIn("M.%s='%s'" % (name, getattr(sc, name)), lua, name)
        for name in ('REFRESH_EVERY', 'WANT_AGE', 'WAIT_AGE', 'WAIT_LIMIT', 'OLD_AGE', 'LOCK_STALE'):
            self.assertIn('M.%s=%d' % (name, getattr(sc, name)), lua, name)
        plugin = PLUGIN.read_text(encoding='utf-8')
        self.assertIn('part=$sdir/%s' % sc.PART, plugin)
        self.assertIn('"$sdir/%s"' % sc.WANT, plugin)
        self.assertIn('lock=$sdir/%s' % sc.LOCK, plugin)
        self.assertIn('[ "$age" -ge %d ]; then : >"$sdir/%s"' % (sc.WANT_AGE, sc.WANT), plugin)
        self.assertIn('if [ "$age" -ge %d ]; then\n            # wait at most %d s' % (sc.WAIT_AGE, sc.WAIT_LIMIT), plugin)
        self.assertIn('[ "$age" -lt %d ] || code=\'"%s"\'' % (sc.OLD_AGE, sc.CODE_OLD), plugin)
        self.assertIn('[ $((lock_now-lock_at)) -ge %d ] || return 1' % sc.LOCK_STALE, plugin)
        self.assertIn('[ "$age" -ge %d ] && take_lock; then age=; fi' % sc.OLD_AGE, plugin)

    @unittest.skipUnless(LUA, 'Lua 5.1 runtime absent; use homensai-vpn-python39:local')
    def test_lua_twin_runs_the_same_cases(self):
        result = subprocess.run([LUA, str(TESTS/'lua/test_status_cache.lua')], capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout.decode()+result.stderr.decode())


@unittest.skipUnless(os.name == 'posix' and shutil.which('sh') and shutil.which('date'), 'POSIX shell required')
class Plugin(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.runtime = self.root/'run'; self.runtime.mkdir()
        self.bin = self.root/'bin'; self.bin.mkdir()
        (self.runtime/'lua-monitor.ready').write_text('{}')
        self.log = self.root/'ubus.log'
        agent = self.bin/'agent.py'
        agent.write_text('import json,sys\nprint(json.dumps({"agent":sys.argv[1:]}))\n')
        ubus = self.bin/'ubus'
        # fake bridge: logs, sleeps $QA_SLOW s (a busy monitor), then answers like the Lua monitor
        ubus.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$QA_LOG"\nsleep "${QA_SLOW:-0}"\nmsg=$6\n'
                        'out=$(printf "%s" "$msg" | sed -n \'s/.*"reply_file":"\\([^"]*\\)".*/\\1/p\')\n'
                        'printf \'{"lua":true}\' > "$out"; printf \'{"ok": true}\\n\'\n')
        ubus.chmod(ubus.stat().st_mode | stat.S_IEXEC)
        if not os.access(str(ubus), os.X_OK):
            self.skipTest('temporary directory is mounted noexec')
        self.plugin = self.root/'plugin'
        self.plugin.write_text(PLUGIN.read_text().replace('\r\n', '\n')
                               .replace('/var/run/homensai-vpn', str(self.runtime))
                               .replace('/usr/lib/homensai-vpn/agent.py', str(agent))
                               .replace('/usr/bin/python3', sys.executable))
        self.part = self.runtime/sc.PART

    def env(self, slow=0):
        return dict(os.environ, PATH=str(self.bin)+':'+os.environ.get('PATH', ''), QA_LOG=str(self.log), QA_SLOW=str(slow))

    def call(self, slow=0):
        result = subprocess.run(['sh', str(self.plugin), 'call', 'status'], input=b'{}', capture_output=True, timeout=40,
                                env=self.env(slow))
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.decode()

    def ubus_calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def write_part(self, age=0, text='{"native_failover":{"state":"OBSERVING"},"time":1.5,"version":"v",'):
        uptime = float(Path('/proc/uptime').read_text().split()[0])
        self.part.write_text(sc.file(text, uptime-age, time.time()-age))
        return text

    def test_a_fresh_snapshot_is_printed_byte_exact_without_ubus(self):
        text = self.write_part(0)
        out = self.call()
        reply = json.loads(out)
        self.assertEqual(out.rstrip('\n'), sc.serve(text, reply['server_time'], reply['served_age']))
        self.assertLessEqual(reply['served_age'], 1)
        self.assertIsNone(reply['served_code'])
        self.assertEqual(reply['native_failover'], {'state': 'OBSERVING'})
        self.assertAlmostEqual(reply['server_time'], time.time(), delta=3)
        self.assertEqual(self.ubus_calls(), [], 'no bridge call')
        self.assertFalse((self.runtime/'status-slow.lock').exists())

    def test_an_old_snapshot_asks_for_a_new_one_waits_at_most_a_second_and_says_old(self):
        self.write_part(100)
        (self.runtime/'status-slow.lock').mkdir()  # another caller is already checking the monitor
        started = time.monotonic()
        reply = json.loads(self.call())
        took = time.monotonic()-started
        self.assertLess(took, 2.0, 'bounded wait')
        self.assertGreaterEqual(reply['served_age'], 100)
        self.assertEqual(reply['served_code'], sc.CODE_OLD)
        self.assertTrue((self.runtime/sc.WANT).exists(), 'the monitor is asked for a newer snapshot')
        self.assertEqual(self.ubus_calls(), [])

    def test_an_old_snapshot_lets_one_caller_check_the_monitor_the_old_way(self):
        # Nano X1: a dead Lua monitor leaves its ready marker and a frozen snapshot; one caller at a time asks the
        # bridge (agent.py when the object is gone), so a living Python fallback is still heard
        self.write_part(100)
        self.assertEqual(json.loads(self.call()), {'lua': True})
        self.assertEqual(len(self.ubus_calls()), 1)
        self.assertFalse((self.runtime/'status-slow.lock').exists(), 'lock released')

    def test_a_snapshot_written_during_the_wait_is_served(self):
        self.write_part(10)
        timer = threading.Timer(0.3, lambda: self.write_part(0, '{"fresh":true,'))
        timer.start()
        reply = json.loads(self.call())
        timer.join()
        self.assertTrue(reply.get('fresh'), reply)
        self.assertLessEqual(reply['served_age'], 1)

    def test_without_a_snapshot_one_call_takes_the_bridge_and_frees_the_lock(self):
        reply = json.loads(self.call())
        self.assertEqual(reply, {'lua': True})
        self.assertEqual(len(self.ubus_calls()), 1)
        self.assertFalse((self.runtime/'status-slow.lock').exists(), 'lock released')
        self.assertTrue((self.runtime/sc.WANT).exists(), 'the monitor is asked for the first snapshot')

    def test_a_held_lock_answers_the_last_published_pass_at_once(self):
        published = '{"native_failover":{"state":"OBSERVING"},"time":3,"version":"v"}'
        (self.runtime/'status.json').write_text(published)
        (self.runtime/'status-slow.lock').mkdir()
        out = self.call()
        reply = json.loads(out)
        self.assertEqual(out.rstrip('\n'), sc.busy(published, reply['server_time']))
        self.assertEqual(reply['served_code'], sc.CODE_BUSY)
        self.assertEqual(self.ubus_calls(), [])
        (self.runtime/'status.json').unlink()
        out = self.call()
        self.assertEqual(out.rstrip('\n'), sc.busy(None, json.loads(out)['server_time']))

    def test_a_lock_of_a_killed_call_is_taken_over_after_40_s(self):
        lock = self.runtime/'status-slow.lock'
        lock.mkdir()
        stamp = time.time()-100
        os.utime(str(lock), (stamp, stamp))
        self.assertEqual(json.loads(self.call()), {'lua': True})
        self.assertFalse(lock.exists())

    def concurrent(self, count, slow):
        results, threads = [None]*count, []
        def one(i):
            started = time.monotonic()
            out = self.call(slow)
            results[i] = (time.monotonic()-started, json.loads(out))
        for i in range(count):
            threads.append(threading.Thread(target=one, args=(i,)))
        for thread in threads: thread.start()
        for thread in threads: thread.join(60)
        return results

    def test_20_concurrent_calls_without_a_snapshot_make_one_slow_call(self):
        (self.runtime/'status.json').write_text('{"time":3,"version":"v"}')
        results = self.concurrent(20, slow=3)
        self.assertEqual(len(self.ubus_calls()), 1, 'exactly one call reached the monitor')
        slow = [r for r in results if r[1] == {'lua': True}]
        busy = [r for r in results if r[1].get('served_code') == sc.CODE_BUSY]
        self.assertEqual((len(slow), len(busy)), (1, 19))
        self.assertTrue(all(took < 2.5 for took, _ in busy), [round(t, 2) for t, _ in busy])

    def test_20_concurrent_calls_with_a_snapshot_never_touch_the_monitor(self):
        self.write_part(0)
        results = self.concurrent(20, slow=3)
        self.assertEqual(self.ubus_calls(), [])
        self.assertTrue(all(r[1]['served_from'] == 'snapshot' for r in results))
        self.assertTrue(all(took < 2.5 for took, _ in results), [round(t, 2) for t, _ in results])

    def test_without_the_lua_monitor_the_old_paths_stay(self):
        (self.runtime/'lua-monitor.ready').unlink()
        self.write_part(0)
        self.assertEqual(json.loads(self.call()), {'agent': ['call', 'status']})


if __name__ == '__main__':
    unittest.main()
