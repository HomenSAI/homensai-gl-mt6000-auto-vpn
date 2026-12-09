# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-72: usr/sbin/homensai-vpn-kmemwatch (the tiny ash memory guard) over fake /proc files: tests/kmemwatch_sim.sh (18 cases).
The router shell is busybox ash: the script runs with `busybox sh` when busybox exists, else with the system sh; skipped where there is no POSIX shell
(a plain Windows). On the Linux test host it is also run in an alpine container (busybox ash): see the header of kmemwatch_sim.sh."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE=Path(__file__).resolve().parent
GUARD=HERE.parent/'files'/'usr'/'sbin'/'homensai-vpn-kmemwatch'


class KmemWatchSim(unittest.TestCase):
    def test_simulation(self):
        if sys.platform=='win32' or not shutil.which('sh'):self.skipTest('no POSIX shell')
        busybox=shutil.which('busybox')
        shell=[busybox,'sh'] if busybox else ['sh']
        done=subprocess.run(shell+[str(HERE/'kmemwatch_sim.sh')],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=300,
                            env=dict(os.environ,KMEMWATCH_SH=' '.join(shell)))
        self.assertEqual(done.returncode,0,done.stdout)
        self.assertIn('cases OK',done.stdout)

    def test_script_is_plain_ash(self):
        text=GUARD.read_text(encoding='utf-8')
        body='\n'.join(l for l in text.split('\n') if not l.lstrip().startswith('#'))
        self.assertTrue(text.startswith('#!/bin/sh\n'))
        for banned in ('python3','lua ','jsonfilter','curl ','[[','function ','<<<','declare ','read -'):
            self.assertNotIn(banned,body,banned)
        self.assertIn('NET-FREEZE-KMEM-ASH-REBOOT',text);self.assertIn('echo -1000',text);self.assertIn('echo b > "$SYSRQ"',text)


if __name__=='__main__':
    unittest.main()
