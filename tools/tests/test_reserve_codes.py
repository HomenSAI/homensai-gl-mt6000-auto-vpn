# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Tests of scripts/reserve_codes.py: temp git repo with two branches, parallel reservations, --check."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'scripts', 'reserve_codes.py')
OV = 'router/files/usr/lib/homensai-ov/py/ov_codes.py'


def rows(*nums):
    return 'ROWS = (\n' + ''.join("    ('VPN-OWN-%03d', 'OWN-K%d', 'info', 'ru', 'en'),\n" % (n, n) for n in nums) + ')\n'


@unittest.skipUnless(shutil.which('git'), 'git is not installed here (the py39 CI image has none): the ledger tool needs a git checkout; the product is not involved')
class T(unittest.TestCase):
    def git(self, *a):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t'] + list(a), cwd=self.repo, check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def put(self, *nums):
        p = os.path.join(self.repo, *OV.split('/'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(rows(*nums))

    def tool(self, *a):
        return subprocess.run([sys.executable, '-B', SCRIPT, '--repo', self.repo, '--ledger', self.ledger] + list(a),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, 'r')
        os.makedirs(self.repo)
        self.ledger = os.path.join(self.tmp.name, 'ledger.json')
        self.git('init', '-q', '-b', 'integ')
        self.put(1, 2)
        self.git('add', '-A')
        self.git('commit', '-qm', 'base')
        self.git('checkout', '-qb', 'feat/a')
        self.put(1, 2, 3)
        self.git('commit', '-qam', 'a')
        self.git('checkout', '-q', 'integ')
        self.git('checkout', '-qb', 'feat/b')

    def tearDown(self):
        self.tmp.cleanup()

    def test_free_skips_other_branch_numbers(self):
        r = self.tool('--area', 'OWN', '--count', '2', '--branch', 'feat/b', '--purpose', 'x')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split(), ['VPN-OWN-004', 'VPN-OWN-005'])  # 3 is taken in feat/a

    def test_parallel_reservations_never_collide(self):
        procs = [subprocess.Popen([sys.executable, '-B', SCRIPT, '--repo', self.repo, '--ledger', self.ledger, '--area', 'OWN',
                                   '--count', '3', '--branch', 'feat/p%d' % i, '--purpose', 'p'],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True) for i in range(6)]
        got = []
        for p in procs:
            out, err = p.communicate()
            self.assertEqual(p.returncode, 0, err)
            got += out.split()
        self.assertEqual(len(got), 18)
        self.assertEqual(len(set(got)), 18)
        with open(self.ledger, encoding='utf-8') as f:
            self.assertEqual(len(json.load(f)['OWN']), 18)

    def test_check_catches_unreserved(self):
        self.put(1, 2, 4)
        r = self.tool('--check')
        self.assertEqual(r.returncode, 1)
        self.assertIn('VPN-OWN-004', r.stderr)
        self.assertIn('reserve_codes.py --area OWN', r.stderr)

    def test_check_passes_after_reserve_and_fails_for_other_branch(self):
        out = self.tool('--area', 'OWN', '--count', '1', '--branch', 'feat/b', '--purpose', 'x').stdout.strip()
        n = int(out.rsplit('-', 1)[1])
        self.put(1, 2, n)
        self.assertEqual(self.tool('--check').returncode, 0)
        r = self.tool('--check', '--branch', 'feat/other')
        self.assertEqual(r.returncode, 1)
        self.assertIn('reserved by branch feat/b', r.stderr)

    def test_release_used_and_seed(self):
        self.assertEqual(self.tool('--seed').returncode, 0)
        led = json.load(open(self.ledger, encoding='utf-8'))
        self.assertEqual(led['OWN']['003']['branch'], 'feat/a')
        n = self.tool('--area', 'OWN', '--count', '1', '--branch', 'feat/b', '--purpose', 'x').stdout.strip().rsplit('-', 1)[1]
        self.assertEqual(self.tool('--mark-used', n, '--key', 'OWN-NEW').returncode, 0)
        self.assertEqual(self.tool('--release', n).returncode, 0)
        led = json.load(open(self.ledger, encoding='utf-8'))
        self.assertEqual(led['OWN'][n]['state'], 'released')
        self.put(1, 2, int(n))
        self.assertEqual(self.tool('--check').returncode, 1)  # released = not valid any more

    def test_inherited_number_from_other_branch_is_ok(self):
        self.tool('--seed')
        self.git('merge', '-q', '--no-commit', '--no-ff', 'feat/a')
        self.assertEqual(self.tool('--check').returncode, 0)


if __name__ == '__main__':
    unittest.main()
