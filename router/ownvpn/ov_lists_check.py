# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""CI piece ownvpn_lists: the gate of the own-VPN module is one CI piece PER MODULE (ci_chunks.plan reads ov_parallel.MODULES); this cheap piece checks that the
module list of ov_parallel.py and the serial list of run_tests.sh are the same set (no duplicates) and that every listed module has its file."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ov_parallel as P  # noqa: E402

bad = list(P.list_mismatch())
bad += ['missing file: tests/%s.py' % m for m in P.MODULES if not os.path.isfile(os.path.join(HERE, 'tests', m + '.py'))]
if bad:
    print('OWNVPN-LISTS-FAIL')
    for x in bad:
        print('  ' + x)
    sys.exit(1)
print('OWNVPN-LISTS-OK %d modules' % len(P.MODULES))
