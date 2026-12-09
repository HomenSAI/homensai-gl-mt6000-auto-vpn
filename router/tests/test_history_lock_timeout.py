"""a12-13 CR-12 (code review 10.11.2026): native-history.lock is waited for at most HISTORY_LOCK_SECONDS; a stuck holder gives the
refusal HISTORY-LOCK-TIMEOUT instead of stopping the writer for ever. Lua twin: tests/lua/test_history_lock_timeout.lua."""
import fcntl
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'files/usr/lib/homensai-vpn'))
import native_history  # noqa: E402


class HistoryLockTimeout(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.history = native_history.History(self.tmp.name)
        self.lock = Path(self.tmp.name) / 'native-history.lock'

    def hold(self):
        fd = os.open(str(self.lock), os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        self.addCleanup(os.close, fd)

    def test_stuck_holder_gives_the_timeout_refusal(self):
        self.hold()
        with mock.patch.object(native_history, 'HISTORY_LOCK_SECONDS', 0.3):
            started = time.monotonic()
            with self.assertRaises(native_history.HistoryError) as caught:
                with self.history.locked():
                    self.fail('entered a lock that another description holds')
            self.assertEqual(caught.exception.args[0], 'HISTORY-LOCK-TIMEOUT')
            self.assertLess(time.monotonic() - started, 5)

    def test_free_lock_is_taken(self):
        entered = []
        with self.history.locked():
            entered.append(True)
        self.assertEqual(entered, [True])

    def test_default_bound_is_ten_seconds(self):
        self.assertEqual(native_history.HISTORY_LOCK_SECONDS, 10)


if __name__ == '__main__':
    unittest.main()
