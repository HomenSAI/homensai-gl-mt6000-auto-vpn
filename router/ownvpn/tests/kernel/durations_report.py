#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, kernel lab: the measured transition times (owner decision 26.11: a transition has no speed limit, its duration is
collected as statistics). Reads the `durations` records of kernel_suite.py result files and prints one table per transition kind:
count, never happened, min / median / p90 / max seconds, split by twin (py/lua) and bridge (on/off).
  python3 durations_report.py <result.json> [<result.json> ...]"""
import json
import math
import sys


def pct(xs, q):
    """The q-quantile (0..1) of the sorted list xs, nearest rank (the same on every Python, no numpy)."""
    if not xs:
        return None
    k = max(0, min(len(xs) - 1, int(math.ceil(q * len(xs))) - 1))
    return xs[k]


def fmt(v):
    return '-' if v is None else ('%.1f' % v)


def main(paths):
    recs = []
    for p in paths:
        try:
            d = json.load(open(p, encoding='utf-8'))
        except (OSError, ValueError) as e:
            print('skip %s: %s' % (p, type(e).__name__), file=sys.stderr)
            continue
        for r in d.get('durations') or []:
            if isinstance(r, dict) and isinstance(r.get('kind'), str):
                recs.append(dict(r, impl=r.get('impl') or d.get('impl'), file=p))
    if not recs:
        print('no durations in %d file(s)' % len(paths))
        return 1
    groups = {}
    for r in recs:
        key = (r['kind'], r.get('proto') or '-', r.get('impl') or '?', r.get('bridge') or '-')
        groups.setdefault(key, []).append(r)
    head = '%-20s %-10s %-4s %-6s %5s %5s %7s %7s %7s %7s' % ('kind', 'proto', 'twin', 'bridge', 'n', 'never', 'min', 'median',
                                                            'p90', 'max')
    print('%d records from %d file(s)' % (len(recs), len(paths)))
    print(head)
    print('-' * len(head))
    for key in sorted(groups):
        rs = groups[key]
        xs = sorted(float(r['seconds']) for r in rs if isinstance(r.get('seconds'), (int, float)))
        never = sum(1 for r in rs if r.get('seconds') is None)
        print('%-20s %-10s %-4s %-6s %5d %5d %7s %7s %7s %7s' % (key[0], key[1], key[2], key[3], len(rs), never,
                                                                fmt(xs[0] if xs else None), fmt(pct(xs, 0.5)), fmt(pct(xs, 0.9)),
                                                                fmt(xs[-1] if xs else None)))
    return 0


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1:]))
