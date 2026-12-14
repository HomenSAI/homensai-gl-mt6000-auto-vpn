"""router-test-kit/03-verify.sh (G7, emulator install run 1, 07.11.2026), against shell fakes.

- the monitor line counts the Lua monitor, hv-core and the Python monitor, and a pid that changes within 10 s is a crash loop;
- a status timeout says "status call timed out", a missing object says "not found" (never "rpcd not reloaded?" for a
  timeout), and nothing tells the user to "Start monitor" (MONITOR-ALWAYS-ON).
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2]/'router-test-kit/03-verify.sh'

FAKES = {
    # ps: QA_PS1 the first call, QA_PS2 every later call (a crash loop changes the pid)
    'ps': '#!/bin/sh\nn=$(cat "$QA_DIR/ps.count" 2>/dev/null || echo 0); echo $((n+1)) > "$QA_DIR/ps.count"\n'
          'if [ "$n" = 0 ]; then printf "%b" "$QA_PS1"; else printf "%b" "$QA_PS2"; fi\n',
    # QA_UBUS late: rpcd registers the object only at the third ubus call (E-3), then the status call answers
    'ubus': '#!/bin/sh\nif [ "$QA_UBUS" = late ]; then n=$(cat "$QA_DIR/ubus.count" 2>/dev/null || echo 0); echo $((n+1)) > "$QA_DIR/ubus.count"\n'
            '  [ "$n" -ge 2 ] || { echo "Command failed: Not found" >&2; exit 4; }; [ "$1" = list ] && exit 0; echo "{}"; exit 0; fi\n'
            'case "$QA_UBUS" in timeout) echo "Command failed: Request timed out" >&2; exit 7;;'
            ' notfound) echo "Command failed: Not found" >&2; exit 4;; esac\nexit 1\n',
    'opkg': '#!/bin/sh\nprintf "Package: homensai-auto-vpn\\nVersion: %s-1\\n" "$QA_VERSION"\n',
    'uci': '#!/bin/sh\nexit 0\n',
    'nft': '#!/bin/sh\nexit 1\n',
    'sleep': '#!/bin/sh\nexit 0\n',
    'jsonfilter': '#!/bin/sh\ncat >/dev/null\n',
}


@unittest.skipUnless(os.name == 'posix' and shutil.which('sh') and shutil.which('awk'), 'POSIX shell and awk required')
class VerifyKitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = self.tmp/'bin'
        self.bin.mkdir()
        for name, body in FAKES.items():
            (self.bin/name).write_text(body)
            (self.bin/name).chmod(0o755)
        if not os.access(str(self.bin/'ps'), os.X_OK):
            self.skipTest('temporary directory is mounted noexec')
        self.version = next(line.split('=', 1)[1] for line in SCRIPT.read_text().splitlines() if line.startswith('EXPECTED_VERSION='))

    def run_verify(self, ps1, ps2=None, ubus='timeout', args=(), rpc_wait='300'):
        env = dict(os.environ, PATH='%s:%s' % (self.bin, os.environ.get('PATH', '/usr/bin:/bin')), QA_DIR=str(self.tmp), QA_PS1=ps1,
                   QA_PS2=ps1 if ps2 is None else ps2, QA_UBUS=ubus, QA_VERSION=self.version, HOMENSAI_RPC_WAIT=rpc_wait,
                   HOMENSAI_KIT=str(self.tmp/'kit'))
        result = subprocess.run(['sh', str(SCRIPT)]+list(args), capture_output=True, text=True, timeout=60, env=env)
        return result.stdout

    LUA = ' 5766 root      2416 S    /usr/bin/lua /usr/lib/homensai-vpn/lua/monitor.lua daemon\\n'
    PY = ' 6001 root     30000 S    /usr/bin/python3 /usr/lib/homensai-vpn/agent.py daemon\\n'
    CORE = ' 7001 root     12000 S    /usr/bin/lua /usr/lib/homensai-vpn/lua/hv_core.lua daemon\\n'
    AUTO = ' 5178 root      6660 S    /usr/bin/lua /usr/lib/homensai-vpn/lua/auto.lua daemon\\n'

    def test_wait_skips_a_stale_status_of_the_previous_installation(self):
        """Item 159 F-18 (VM OpenWrt 21.02.7, 24.10.8): remove + install again without a reboot answered the previous
        installation's status (SERVICE-STOPPED, no time) for ~20 s; 'wait' checked that. It now waits until the status
        answer is a running sample (time within 30 s, no SERVICE-STOPPED), then checks."""
        (self.bin/'ubus').write_text(
            '#!/bin/sh\n[ "$1" = list ] && exit 0\n'
            'n=$(cat "$QA_DIR/call.count" 2>/dev/null || echo 0); echo $((n+1)) > "$QA_DIR/call.count"\n'
            'if [ "$n" -lt 3 ]; then echo \'{"version":"x","error":"SERVICE-STOPPED"}\'; '
            'else printf \'{"version":"%s","time":4995.5}\\n\' "$QA_AGENT"; fi\n')
        (self.bin/'jsonfilter').write_text(
            '#!/bin/sh\nk=$2\ncase "$k" in @.time) sed -n \'s/.*"time": *\\([0-9.]*\\).*/\\1/p\';;\n'
            '@.error) sed -n \'s/.*"error": *"\\([^"]*\\)".*/\\1/p\';;\n'
            '@.version) sed -n \'s/.*"version": *"\\([^"]*\\)".*/\\1/p\';;\n*) cat >/dev/null;;\nesac\n')
        (self.bin/'date').write_text('#!/bin/sh\necho 5000\n')
        for name in ('ubus', 'jsonfilter', 'date'):
            (self.bin/name).chmod(0o755)
        agent = self.version.rsplit('-', 1)[0]
        env = dict(os.environ, PATH='%s:%s' % (self.bin, os.environ.get('PATH', '/usr/bin:/bin')), QA_DIR=str(self.tmp),
                   QA_PS1=self.LUA, QA_PS2=self.LUA, QA_VERSION=self.version, QA_AGENT=agent, HOMENSAI_RPC_WAIT='0',
                   HOMENSAI_KIT=str(self.tmp/'kit'))
        out = subprocess.run(['sh', str(SCRIPT), 'wait'], capture_output=True, text=True, timeout=60, env=env).stdout
        calls = int((self.tmp/'call.count').read_text().split()[0])
        self.assertGreaterEqual(calls, 4, 'the stale answers are waited out')
        self.assertIn('PASS  no service error', out)
        self.assertIn('PASS  status fresh (5 s old)', out)

    def test_the_exact_version_02_install_installed(self):
        """C14 (136 review): opkg returned 0 while the previous package refused its removal and stayed; 03-verify accepted any
        alpha13 revision. After 02-install.sh ($KIT/version.expected) only that exact version passes."""
        out = self.run_verify(self.LUA)  # standalone (no 02-install.sh record): any numeric revision of this version
        self.assertIn('PASS  package %s-1' % self.version, out)
        (self.tmp/'kit').mkdir(exist_ok=True)
        (self.tmp/'kit/version.expected').write_text('%s-137\n' % self.version)
        (self.tmp/'ps.count').unlink()
        out = self.run_verify(self.LUA)
        self.assertIn("FAIL  package '%s-1' (02-install.sh installed %s-137: INSTALLED-VERSION-MISMATCH)" % (self.version, self.version), out)
        self.assertIn('== RESULT: FAIL', out)
        (self.tmp/'kit/version.expected').write_text('%s-1\n' % self.version)
        (self.tmp/'ps.count').unlink()
        out = self.run_verify(self.LUA)
        self.assertIn('PASS  package %s-1 (the one 02-install.sh installed)' % self.version, out)

    def test_each_monitor_kind_counts(self):
        for ps, kind in ((self.LUA+self.AUTO, 'lua/monitor.lua'), (self.PY+self.AUTO, 'agent.py'), (self.CORE, 'lua/hv_core.lua')):
            with self.subTest(kind=kind):
                (self.tmp/'ps.count').unlink(missing_ok=True)
                out = self.run_verify(ps)
                self.assertIn('PASS  one monitor process (%s, pid ' % kind, out)

    def test_crash_loop_and_no_monitor(self):
        out = self.run_verify(self.LUA, self.LUA.replace('5766', '5801'))
        self.assertIn('FAIL  the monitor restarts again and again (pid 5766 -> 5801)', out)
        (self.tmp/'ps.count').unlink()
        out = self.run_verify(self.AUTO)
        self.assertIn('FAIL  no monitor process: monitoring always runs', out)

    def test_status_timeout_and_missing_object_are_told_apart(self):
        out = self.run_verify(self.LUA, ubus='timeout')
        self.assertIn('FAIL  status call timed out', out)
        self.assertNotIn('rpcd not reloaded', out)
        (self.tmp/'ps.count').unlink()
        out = self.run_verify(self.LUA, ubus='notfound')
        self.assertIn('FAIL  status RPC object homensai-vpn not found', out)

    def test_wait_polls_for_the_rpc_object_instead_of_a_reload(self):
        """E-3 (emulator install runs 3-4): the object appears a while after the installation (and after every rpcd reload);
        'wait' polls for it with progress lines, and no message recommends rpcd reload (it restarts the delay)."""
        out = self.run_verify(self.LUA, ubus='late', args=('wait',))
        self.assertIn('INFO  waiting for rpcd to register the RPC object homensai-vpn: 0 s of up to 300 s', out)
        self.assertNotIn('not found', out)
        (self.tmp/'ps.count').unlink()
        out = self.run_verify(self.LUA, ubus='notfound', args=('wait',), rpc_wait='10')
        self.assertIn('FAIL  status RPC object homensai-vpn not found after waiting 10 s', out)
        (self.tmp/'ps.count').unlink()
        out = self.run_verify(self.LUA, ubus='notfound')
        self.assertIn('run sh 03-verify.sh wait (it waits up to 5 minutes); do not reload rpcd', out)
        self.assertNotIn('/etc/init.d/rpcd reload', SCRIPT.read_text())

    def test_no_start_monitor_hint(self):
        text = SCRIPT.read_text()
        self.assertNotIn('Start monitor', text)
        self.assertNotIn('enable in LuCI', text)


if __name__ == '__main__':
    unittest.main()
