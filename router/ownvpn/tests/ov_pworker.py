# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""One worker of the parallel gate (router/ownvpn/ov_parallel.py): runs ONE test module and writes a JSON verdict
(every test id with its outcome) to argv[2]. The full unittest output goes to stderr (the parent keeps it as the module log)."""
import json
import sys
import unittest

mod, out = sys.argv[1], sys.argv[2]


class R(unittest.TextTestResult):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.rec = {}

    def _r(self, t, s):
        self.rec[t.id()] = s

    def addSuccess(self, t):
        super().addSuccess(t)
        self._r(t, 'ok')

    def addFailure(self, t, e):
        super().addFailure(t, e)
        self._r(t, 'fail')

    def addError(self, t, e):
        super().addError(t, e)
        self._r(t, 'error')

    def addSkip(self, t, r):
        super().addSkip(t, r)
        self._r(t, 'skip')

    def addExpectedFailure(self, t, e):
        super().addExpectedFailure(t, e)
        self._r(t, 'xfail')

    def addUnexpectedSuccess(self, t):
        super().addUnexpectedSuccess(t)
        self._r(t, 'xpass')

    def addSubTest(self, t, sub, err):
        super().addSubTest(t, sub, err)
        if err is not None:
            self.rec[t.id()] = 'fail'


suite = unittest.defaultTestLoader.loadTestsFromName(mod)
res = unittest.TextTestRunner(stream=sys.stderr, verbosity=2, resultclass=R).run(suite)
with open(out, 'w') as f:
    json.dump({'module': mod, 'ok': res.wasSuccessful(), 'ran': res.testsRun, 'ids': res.rec}, f)
sys.exit(0 if res.wasSuccessful() else 1)
