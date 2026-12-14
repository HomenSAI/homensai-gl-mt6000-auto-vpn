# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-137 stage 5: the site check of a test WORLD. The daemon's judge / readiness map start `sh -s` with a background script that asks the
check sites through one device (ov_judge.web_script, wrapped by App.judge_spawn: `( { SCRIPT } > PATH.tmp ...; mv -f PATH.tmp PATH ) &`).
A test world that emulates tunnels answers it here: every site of the script through `dev` gives its own page when alive(dev), else a
network failure (000) - the result file appears at once (the daemon collects it at its next tick)."""
import re

import ov_judge

PATH = re.compile(r'mv -f (\S+)\.tmp (\S+) \)')
DEV = re.compile(r"--interface 'if!([A-Za-z0-9_.-]+)'")
HOST = re.compile(r'--resolve ([a-z0-9.-]+):')


def answer(stdin, alive):
    """-> (rc, out, err) for `sh -s` with a judge script on stdin; None when stdin is not one (the caller answers it)"""
    text = stdin if isinstance(stdin, str) else ''
    m, d = PATH.search(text), DEV.search(text)
    if m is None or d is None or m.group(1) != m.group(2):
        return None
    want = {s[0]: s[2] for s in ov_judge.SITES}
    ok = bool(alive(d.group(1)))
    lines = ['W %s %s' % (h, want[h] if ok else '000') for h in dict.fromkeys(HOST.findall(text)) if h in want]
    with open(m.group(1), 'w') as f:
        f.write('\n'.join(lines) + '\n')
    return 0, '', ''
