"""The power-cut regressions of the PC simulator (tools/powercut/regressions/*.json, power-cut matrix 09-10.11.2026) in the CI:
HOR-1a, HOR-1b (Auto on the reserve after a cut: the boot handover for the whole resume window, under hold_reserve too), RN (a
renumbered peer re-adopted on the reserve), R3b (RESUMED only with traffic) and the green control - every case on BOTH supervisors
(the real Python and Lua code on the fake router of the trace drivers), checked by pc_check. Needs Linux (SIGALRM), lua5.1 and a
process that is not PID 1; skipped otherwise (the Windows host)."""
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

RUNNER = Path(__file__).resolve().parents[1] / 'powercut' / 'test_regressions.py'


@unittest.skipUnless(sys.platform.startswith('linux') and shutil.which('lua5.1') and os.getpid() != 1,
                     'the simulator needs Linux, lua5.1 and a parent process')
class PowerCutRegressions(unittest.TestCase):
    def test_every_regression_case_is_green_on_both_runtimes(self):
        result = subprocess.run([sys.executable, '-I', str(RUNNER)], capture_output=True, text=True, timeout=900)
        self.assertEqual(result.returncode, 0, result.stdout[-4000:] + result.stderr[-2000:])
        expected = len(list((RUNNER.parent / 'regressions').glob('*.json')))
        self.assertGreater(expected, 0, 'no regression cases found')
        self.assertIn('POWERCUT-REGRESSIONS: %d cases x 2 runtimes, 0 red' % expected, result.stdout)


if __name__ == '__main__':
    unittest.main()
