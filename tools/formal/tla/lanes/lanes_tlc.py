#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""TLC cross-check of the lanes model (lanes step 3b part 2): Lanes.tla against model.py --lanes, exactly.

For every configuration here (lanes-1, lanes-1-faults, lanes-2, lanes-2-managed: two managed lanes, step 4) TLC (the image homensai-tlc:local, see ../README.md)
explores Lanes.tla and model.lanes_run explores the Python model; the numbers of distinct states and of transitions
(TLC: states generated - 1 initial state; the spec has no action that
branches twice into the same successor, see EnvTunnel) must be equal, and neither may find a violation.
Without docker or the image: SKIPPED (exit 0), nothing is claimed. Nothing here touches a router.

  python3 tools/formal/tla/lanes/lanes_tlc.py [--only lanes-1]
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import model as M  # noqa: E402

IMAGE = 'homensai-tlc:local'
CONFIGS = {'lanes-1': (1, False, True, 1, True), 'lanes-1-faults': (1, True, True, 1, True), 'lanes-2': (2, False, True, 1, True),
           'lanes-2-managed': (2, False, False, 2, False)}  # (lanes, faults, foreign, managed, owner)
RESULT = re.compile(r'([0-9,]+) states generated, ([0-9,]+) distinct states found, 0 states left on queue')


def tlc(name, timeout):
    argv = ['docker', 'run', '--rm', '--pull=never', '--network=none', '--read-only', '--cap-drop=ALL', '--security-opt=no-new-privileges',
            '--user=65534:65534', '--memory=2g', '--cpus=2', '--tmpfs', '/tmp:rw,nosuid,nodev,size=512m,mode=1777',
            '--mount', 'type=bind,source=%s,target=/spec,readonly' % HERE, '--workdir', '/tmp', IMAGE, 'java', '-XX:+UseParallelGC',
            '-Xmx1500m', '-cp', '/opt/tlc/tla2tools.jar', 'tlc2.TLC', '-workers', '2', '-metadir', '/tmp/meta',
            '-config', '/spec/%s.cfg' % name, '/spec/Lanes.tla']
    out = subprocess.run(argv, capture_output=True, text=True, timeout=timeout).stdout
    if 'Error' in out or 'violated' in out:
        return {'error': out[-1500:]}
    match = RESULT.search(out)
    if not match:
        return {'error': 'no TLC result: ' + out[-800:]}
    generated, distinct = (int(x.replace(',', '')) for x in match.groups())
    return {'states': distinct, 'transitions': generated - 1}  # every generated successor, minus the initial state


def available():
    try:
        p = subprocess.run(['docker', 'image', 'inspect', IMAGE], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return p.returncode == 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--only', nargs='*')
    ap.add_argument('--timeout', type=int, default=1200)
    a = ap.parse_args()
    names = [n for n in CONFIGS if not a.only or n in a.only]
    if not available():
        print('LANES-TLC SKIPPED: docker or the image %s is not available' % IMAGE)
        return 0
    bad = 0
    for name in names:
        lanes, faults, foreign, managed, owner = CONFIGS[name]
        py, _, viol = M.lanes_run(lanes, faults=faults, foreign=foreign, managed=managed, owner=owner)
        got = tlc(name, a.timeout)
        same = 'error' not in got and got == {'states': py['states'], 'transitions': py['transitions']} and not viol
        bad += not same
        print('LANES-TLC %s %s' % ('OK' if same else 'DIFFERENT', json.dumps({'config': name, 'model.py': py, 'tlc': got}, sort_keys=True)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
