"""a12-29 capability detection (capabilities.py; Lua twin lua/capabilities.lua, tests/lua/test_capabilities.lua) against the shared
cases router/tests/capabilities_cases.json: every probe branch with a fake executor, the file format both twins read, the argv helpers."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / 'files/usr/lib/homensai-vpn'))
import capabilities  # noqa: E402

CASES = json.loads((TESTS / 'capabilities_cases.json').read_text())['cases']
LUA = shutil.which('lua5.1')


def fake(case):
    clock = [0.0]
    calls = []

    def x(argv):
        line = ' '.join(argv)
        calls.append(line)
        if argv[0] == 'sleep':
            clock[0] += case['sleep_elapsed']
        for needle, rc, out in case['answers']:
            if needle in line:
                return rc, out
        return (0, '') if argv[0] == 'sleep' else (127, '')
    return x, (lambda: clock[0]), calls


class Probe(unittest.TestCase):
    def test_every_shared_case(self):
        for case in CASES:
            with self.subTest(case['name']):
                x, clock, calls = fake(case)
                caps = capabilities.probe(x, clock)
                self.assertEqual(caps, case['expect'])
                if case['nslookup_calls']:
                    self.assertEqual([c for c in calls if 'nslookup' in c], case['nslookup_calls'])

    def test_probe_is_local_and_cheap(self):
        for case in CASES:
            x, clock, calls = fake(case)
            capabilities.probe(x, clock)
            self.assertLessEqual(len(calls), 10)
            for line in calls:
                self.assertNotRegex(line, r'\b(?:1\.1\.1\.1|9\.9\.9\.9|wget|curl|ping)\b')
                if 'nslookup' in line:
                    self.assertIn('127.0.0.1', line)

    def test_version_is_informational_only(self):
        self.assertEqual(capabilities._version('BusyBox v1.35.0 (2022) multi-call'), '1.35.0')
        self.assertEqual(capabilities._version('busybox: applet not found'), '')
        self.assertEqual(capabilities._version(None), '')
        self.assertEqual(len(capabilities._version('BusyBox v1' + '9' * 80)), 32)

    def test_parse_errors_vs_connection_errors(self):
        for text in ("nslookup: Invalid NS server address '127.0.0.1:53'", 'nslookup: invalid number', 'bad port',
                     "nslookup: invalid option -- 'p'", 'Usage: nslookup'):
            self.assertTrue(capabilities._refused(text), text)
        for text in ('', ';; connection timed out; no servers could be reached', "nslookup: can't connect to server: Connection refused", None):
            self.assertFalse(capabilities._refused(text), text)

    def test_argv_helpers(self):
        for form, want in (('p', ['nslookup', '-p', '5354', 'n.test', '192.168.8.1']), ('port_eq', ['nslookup', '-port=5354', 'n.test', '192.168.8.1']),
                           ('server_port', ['nslookup', 'n.test', '192.168.8.1:5354']), ('none', None)):
            self.assertEqual(capabilities.nslookup_argv({'nslookup_port': form}, '5354', 'n.test', '192.168.8.1'), want)
        self.assertEqual(capabilities.timeout_argv({'timeout': 'plain'}, 3, ['a']), ['timeout', '3', 'a'])
        self.assertEqual(capabilities.timeout_argv({'timeout': 'dash_t'}, 3, ['a']), ['timeout', '-t', '3', 'a'])
        self.assertEqual(capabilities.timeout_argv({'timeout': 'none'}, 3, ['a']), ['a'])
        self.assertEqual(capabilities.timeout_argv(None, 3, ['a']), ['a'])


class Cache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        capabilities.forget()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(capabilities.forget)

    def test_probe_once_then_cached_in_the_runtime_directory(self):
        x, clock, calls = fake(CASES[1])
        first = capabilities.ensure(self.dir, x, clock)
        n = len(calls)
        self.assertGreater(n, 5)
        capabilities.forget()
        self.assertEqual(capabilities.ensure(self.dir, x, clock), first)
        self.assertEqual(len(calls), n, 'the second call reads the file, runs nothing')
        text = (Path(self.dir) / 'capabilities.json').read_text()
        self.assertEqual(text, capabilities.encode(first) + '\n')
        self.assertEqual(text, '{"busybox":"1.36.1","flock":true,"gzip_t":true,"known":true,"nslookup_p":false,"nslookup_port":"port_eq",'
                               '"nslookup_port_eq":true,"nslookup_server_port":true,"schema":1,"sha256sum":true,"sleep_fractional":true,"timeout":"plain"}\n')
        capabilities.ensure(self.dir, x, clock, force=True)
        self.assertEqual(len(calls), 2 * n, 'force probes again')

    def test_current_never_runs_a_command_and_defaults_are_unknown(self):
        self.assertEqual(capabilities.current(self.dir), capabilities.defaults())
        self.assertEqual(capabilities.summary(capabilities.defaults()), {'known': False})
        self.assertEqual(capabilities.defaults()['nslookup_port'], 'p', 'the a12-28 behaviour before any probe')

    def test_damaged_cache_is_ignored(self):
        for text in ('', '{', '[]', '{"schema":2}', '{"schema":1,"timeout":"x"}'):
            Path(self.dir, 'capabilities.json').write_text(text)
            capabilities.forget()
            self.assertIsNone(capabilities.load(self.dir), text)

    def test_unwritable_runtime_still_answers(self):
        x, clock, _ = fake(CASES[1])
        blocked = os.path.join(self.dir, 'file')
        Path(blocked).write_text('x')
        self.assertEqual(capabilities.ensure(os.path.join(blocked, 'sub'), x, clock)['busybox'], '1.36.1')

    def test_install_lines_are_ascii(self):
        x, clock, _ = fake(CASES[0])
        out = capabilities.lines(capabilities.probe(x, clock))
        self.assertIn('CAPABILITY nslookup_port=p', out)
        self.assertIn('CAPABILITY busybox=unknown', out)
        self.assertTrue(all(line.isascii() for line in out))

    def test_system_readiness_carries_the_map(self):
        import system_readiness
        capabilities.forget()
        self.assertEqual(system_readiness.snapshot(now=1)['capabilities'], {'known': False})


@unittest.skipIf(LUA is None, 'lua5.1 is not installed')
class LuaTwin(unittest.TestCase):
    def test_lua_twin_same_cases_same_file_bytes(self):
        done = subprocess.run([LUA, str(TESTS / 'lua/test_capabilities.lua')], capture_output=True, text=True, cwd=str(TESTS))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn('test_capabilities.lua:', done.stdout)


if __name__ == '__main__':
    unittest.main()
