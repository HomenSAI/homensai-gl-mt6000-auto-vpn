# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-71 (boot, MT3000 23.11.2026 stand -70, test C11-1, private/fix-a1270/BOOT-71.ru.md): after a power cut the held journal of the last run was
refused KERNEL-POLICY-UNVERIFIED for 13 minutes (PAIR-KERNEL-UNVERIFIED: site diag:VENDOR-WORKER-BUSY, not repairable, PAIR-STUCK-HELD) and the
pair stayed on the reserve: the first attestation of rollback() stopped at the GL diagnostic (GL's worker busy), had no kernel fingerprint and the
restore refused - although the direct write was plannable. With it plannable GL busy is no blocker of that attestation.
Python twin of tests/lua/test_a1271_boot_restore.lua; shared cases: boot_restore_cases.json."""
import json
import sys
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
sys.path.insert(0,str(HERE))
import native_switch as n  # noqa: E402
import switch_nowait as S  # noqa: E402


class SharedCases(unittest.TestCase):
    def test_diag_foreign(self):
        c=json.loads((HERE/'boot_restore_cases.json').read_text(encoding='utf-8'))['diag_foreign']
        self.assertGreater(len(c),10)
        for row in c:self.assertEqual(S.diag_foreign(row['blockers'],row['tolerate_busy']),row['expect'],row)

    def test_default_is_the_old_strict_rule(self):
        self.assertEqual(S.diag_foreign(['VENDOR-WORKER-BUSY']),['VENDOR-WORKER-BUSY'])
        self.assertEqual(S.diag_foreign('x'),['?']);self.assertEqual(S.diag_foreign(None,True),['?'])


class Recorder:
    def __init__(self):self.calls=[]
    def attest_policy(self,selection=None,tolerate_busy=False):
        self.calls.append((selection,tolerate_busy));return {'verified':False}


class Old:
    """A backend whose attest_policy has no tolerate_busy parameter."""
    def __init__(self):self.calls=0
    def attest_policy(self,selection=None):
        self.calls+=1;return {'verified':True}


class RestoreAttest(unittest.TestCase):
    def test_plannable_direct_write_tolerates_a_busy_gl(self):
        b=Recorder();n.restore_attest(b,True);self.assertEqual(b.calls,[(None,True)])

    def test_unplannable_keeps_the_strict_attestation(self):
        for ready in (False,None,'x'):
            b=Recorder();n.restore_attest(b,ready);self.assertEqual(b.calls,[(None,False)],ready)

    def test_backend_without_the_parameter_answers_as_before(self):
        b=Old();self.assertEqual(n.restore_attest(b,True),{'verified':True});self.assertEqual(b.calls,1)


class LinuxAttest(unittest.TestCase):
    """The live backend: the diagnostic stage of attest_policy() refuses GL busy unless tolerate_busy (then it goes on to the kernel checks)."""
    def backend(self):
        b=n.Linux.__new__(n.Linux)
        b.diagnostic=lambda *a,**k:(['VENDOR-WORKER-BUSY'],{'source':{},'target':{}})
        return b

    def test_busy_gl_stops_the_strict_attestation_at_the_diagnostic(self):
        r=self.backend().attest_policy()
        self.assertIs(r['verified'],False);self.assertEqual(r['site'],'diag:VENDOR-WORKER-BUSY');self.assertNotIn('kernel_fingerprint',r)

    def test_tolerated_busy_gl_goes_on_to_the_kernel_checks(self):
        r=self.backend().attest_policy(None,True)
        self.assertIs(r['verified'],False)
        self.assertFalse(str(r.get('site')).startswith('diag:'),r)

    def test_a_real_blocker_still_stops_it(self):
        b=self.backend();b.diagnostic=lambda *a,**k:(['VENDOR-WORKER-BUSY','UNSUPPORTED-FIRMWARE'],{'source':{}})
        self.assertEqual(b.attest_policy(None,True)['site'],'diag:UNSUPPORTED-FIRMWARE')


if __name__=='__main__':
    unittest.main()
