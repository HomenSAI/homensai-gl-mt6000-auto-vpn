"""a12-33 R12 (review 15.11): auto-control.lock is waited for at most CONTROL_LOCK_SECONDS in both twins (auto_control.control_lock,
lua/control.lock); a holder that never lets go gives CONTROL-LOCK-TIMEOUT instead of a writer that waits for ever.
Lua twin: tests/lua/test_control_lock_timeout.lua (driven here against a real Python flock holder)."""
import fcntl
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'files/usr/lib/homensai-vpn'))
import auto_control  # noqa: E402

LUA = shutil.which('lua5.1') or shutil.which('lua')
SUITE = HERE / 'lua/test_control_lock_timeout.lua'


class ControlLockTimeout(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)

    def hold(self):
        fd = os.open(str(self.directory / 'auto-control.lock'), os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        self.addCleanup(os.close, fd)

    def test_bound_is_the_owner_request_staleness(self):
        self.assertEqual(auto_control.CONTROL_LOCK_SECONDS, 120)
        self.assertEqual(auto_control.CONTROL_LOCK_SECONDS, auto_control.OWNER_WAITING_SECONDS)

    def test_stuck_holder_gives_the_timeout_refusal(self):
        self.hold()
        with mock.patch.object(auto_control, 'CONTROL_LOCK_SECONDS', 0.3):
            started = time.monotonic()
            with self.assertRaises(ValueError) as caught:
                with auto_control.control_lock(self.directory):
                    self.fail('entered a lock that another description holds')
            self.assertEqual(caught.exception.args[0], 'CONTROL-LOCK-TIMEOUT')
            self.assertLess(time.monotonic() - started, 5)

    def test_free_lock_is_taken_and_excludes(self):
        with auto_control.control_lock(self.directory):
            other = os.open(str(self.directory / 'auto-control.lock'), os.O_RDWR)
            try:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                os.close(other)

    @unittest.skipUnless(LUA and shutil.which('flock'), 'lua5.1 and flock(1) are needed')
    def test_lua_twin_times_out_against_a_real_holder(self):
        self.hold()
        started = time.monotonic()
        out = subprocess.run([LUA, str(SUITE), '--real', str(self.directory), '2'], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, timeout=60, check=False).stdout.decode()
        self.assertEqual(out.strip().splitlines()[-1], 'CONTROL-LOCK-TIMEOUT', out)
        self.assertLess(time.monotonic() - started, 30)

    # a12-34: ONE poll step in both twins; the order holder -> waiter: a waiter enters within one step after the holder lets go
    # (real time, a real holder process; nothing patched process-wide)
    def release_later(self, seconds):
        code = ('import fcntl,os,sys,time\nfd=os.open(sys.argv[1],os.O_CREAT|os.O_RDWR,0o600)\nfcntl.flock(fd,fcntl.LOCK_EX)\n'
                'print("held",flush=True)\ntime.sleep(float(sys.argv[2]))\nprint("%.3f"%time.monotonic(),flush=True)\n')
        holder = subprocess.Popen([sys.executable, '-c', code, str(self.directory / 'auto-control.lock'), str(seconds)],
                                  stdout=subprocess.PIPE)
        self.addCleanup(holder.wait)
        self.assertEqual(holder.stdout.readline().strip(), b'held')
        return holder

    def test_one_poll_step_in_both_twins(self):
        self.assertEqual(auto_control.CONTROL_LOCK_STEP, 1)
        lua = (HERE.parent / 'files/usr/lib/homensai-vpn/lua/control.lua').read_text(encoding='utf8')
        self.assertIn('M.CONTROL_LOCK_STEP=1\n', lua)

    def test_python_waiter_enters_within_one_step_after_the_release(self):
        holder = self.release_later(1.2)
        with auto_control.control_lock(self.directory):
            entered = time.monotonic()
            released = float(holder.stdout.readline())
        self.assertGreaterEqual(entered, released)
        self.assertLess(entered - released, auto_control.CONTROL_LOCK_STEP + 0.5)

    @unittest.skipUnless(LUA and shutil.which('flock'), 'lua5.1 and flock(1) are needed')
    def test_lua_waiter_enters_within_one_step_after_the_release(self):
        holder = self.release_later(1.2)
        out = subprocess.run([LUA, str(SUITE), '--real', str(self.directory), '10'], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, timeout=60, check=False).stdout.decode()
        entered = time.monotonic()
        released = float(holder.stdout.readline())
        self.assertEqual(out.strip().splitlines()[-1], 'ENTERED RAN', out)
        self.assertLess(entered - released, auto_control.CONTROL_LOCK_STEP + 1.0)

    @unittest.skipUnless(LUA and shutil.which('flock'), 'lua5.1 and flock(1) are needed')
    def test_lua_suite(self):
        result = subprocess.run([LUA, str(SUITE)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60, check=False)
        self.assertEqual(result.returncode, 0, result.stdout.decode())


if __name__ == '__main__':
    unittest.main()
