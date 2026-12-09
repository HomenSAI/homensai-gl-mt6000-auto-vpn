#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Power-cut matrix 09.11.2026: regression cases (tools/powercut/regressions/*.json) found by the PC simulator. Each file
holds one world (pc_world format) and the rule it must satisfy; the case is run on BOTH supervisors (pc_driver.py and
pc_driver.lua) and checked with pc_check. A case that reveals a product bug stays RED until the product is fixed
(status 'open' in the file); the matrix report (private/powercut-matrix-20261109/REPORT.ru.md) describes each one.

  python3 tools/powercut/test_regressions.py            (Linux container: python3.9 + lua5.1, product tree at /app or ../..)
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pc_check as C  # noqa: E402

ROOT = HERE.parent.parent


def _one(runtime, world):
    """One world through one supervisor in its own process: the drivers already treat every world on its own (a fresh fake
    router per world), so splitting the list changes nothing but the wall time."""
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / 'w.json'
        out = Path(tmp) / 'r.json'
        src.write_text(json.dumps([world]), encoding='utf-8')
        if runtime == 'python':
            subprocess.run([sys.executable, '-I', str(HERE / 'pc_driver.py'), str(src), str(out)], check=True, capture_output=True)
        else:
            ram = Path(tmp) / 'rt'
            ram.mkdir()
            subprocess.run(['lua5.1', str(HERE / 'pc_driver.lua'), str(src), str(out)], check=True, capture_output=True,
                           cwd=str(ROOT / 'router/tests/lua'), env=dict(os.environ, HOMENSAI_TEST_RUNTIME=str(ram)))
        return json.loads(out.read_text())


def run(worlds):
    from concurrent.futures import ThreadPoolExecutor
    jobs = [(rt, w) for rt in ('python', 'lua') for w in worlds]
    with ThreadPoolExecutor(max_workers=max(2, min(6, os.cpu_count() or 2))) as pool:
        done = list(pool.map(lambda job: _one(*job), jobs))
    n = len(worlds)
    flat = lambda part: [r for chunk in part for r in chunk]        # noqa: E731  (a driver that wrote nothing leaves a gap the length check reports)
    return flat(done[:n]), flat(done[n:])


def main():
    cases = [json.loads(p.read_text(encoding='utf-8')) for p in sorted((HERE / 'regressions').glob('*.json'))]
    if not cases:
        print('no regression cases')
        return 0
    py, lua = run([c['world'] for c in cases])
    red = 0
    if not (len(py) == len(lua) == len(cases)):      # a driver that wrote fewer results must not leave cases unchecked
        print('FAIL driver results: %d python / %d lua for %d cases' % (len(py), len(lua), len(cases)))
        red += abs(len(cases) - len(py)) + abs(len(cases) - len(lua)) or 1
        py, lua = (list(py) + [{'driver_error': 'missing result'}] * len(cases))[:len(cases)], (list(lua) + [{'driver_error': 'missing result'}] * len(cases))[:len(cases)]
    for c, p, l in zip(cases, py, lua):
        for name, r in (('python', p), ('lua', l)):
            fails, info = C.check(c['world'], r)
            if fails is None:
                bad = info.get('driver_error') or 'check could not evaluate the result'      # never a pass
            elif c['rule'] == 'R3b':      # RESUMED while the active channel carries no traffic (spec R3, 'traffic on a VPN channel')
                bad = ['RESUMED without traffic at t+%s' % info['R3_resumed_without_traffic']] if info.get('R3_resumed_without_traffic') else None
            elif c['rule'] == 'R2c':      # info rule (a12-8 fast boot): no route policy for more than R2C_AFTER s after our modules
                bad = ['no route policy for %(seconds)s s from modules+%(after_modules_s)s s while Auto is wanted' % info['R2c']] if info.get('R2c') else None
            elif c['rule'] == 'R2d':      # info rule (a12-10 early carry): a working tunnel must carry the LAN within R2D_AFTER s
                bad = ['no carry through the working tunnel for %(seconds)s s from boot+%(from_boot_s)s s' % info['R2d']] if info.get('R2d') else None
            elif c['rule'] == 'R2b':      # info rule: a healthy reserve left unused for more than R2B_AFTER s (not one of R1-R9)
                bad = ['no session for %(seconds)s s from boot+%(from_boot_s)s s with a healthy reserve (%(codes)s)' % info['R2b']] if info.get('R2b') else None
            else:
                bad = fails.get(c['rule'])
            flag = 'FAIL' if bad else 'ok'
            if bad:
                red += 1
            print('%-4s %-34s %-6s %s %s' % (flag, c['name'], name, c['rule'], (bad or [''])[0][:160] if isinstance(bad, list) else bad or ''))
    print('POWERCUT-REGRESSIONS: %d cases x 2 runtimes, %d red' % (len(cases), red))
    return 1 if red else 0


if __name__ == '__main__':
    sys.exit(main())
