# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Self-check: the serial module list of run_tests.sh and MODULES of the parallel gate (ov_parallel.py) are the same set, and every
tests/test_ov_*.py file is in them (a module can never silently drop out of either gate)."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import ov_parallel  # noqa: E402



class GateLists(unittest.TestCase):
    def test_serial_and_parallel_lists_equal(self):
        self.assertEqual(ov_parallel.list_mismatch(), [])

    def test_every_test_file_is_in_the_gate(self):
        files = {p.stem for p in HERE.glob('test_ov_*.py')}
        self.assertEqual(sorted(files - set(ov_parallel.MODULES)), [])
        self.assertEqual(sorted(set(ov_parallel.MODULES) - files), [])


if __name__ == '__main__':
    unittest.main()
