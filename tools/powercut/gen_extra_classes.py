#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Power-cut matrix, extra classes of 10.11.2026 (MT3000 plug test P3, 2.1.0-alpha12-3). NEW rows in a separate file; the
old matrix (private/powercut-matrix-20261109/matrix-5000.jsonl) is not touched.

  reserve_renumbered  Auto on the reserve (primary dead, COMMITTED), power cut, and after the boot the GL firmware renumbers the
                      RESERVE profile id (renumber_reserve_s after the boot); the primary comes back primary_back_s after the boot
                      (-1: never).
  restoring           Auto on the reserve, the primary is healthy again and the return to it starts: the cut tears the RESTORING
                      journal write. After the boot the primary is not verifiable for primary_unverified_s (its tunnel is down).
                      Only return_policy healthy_primary (under hold_reserve there is no return to the primary, the cut would
                      never hit a RESTORING write).

Each class: all-pairs coverage of its dimensions (greedy, deterministic), then seeded random rows up to --per-class (default 150).

  python3 tools/powercut/gen_extra_classes.py --out extra-classes.jsonl [--order extra-order.txt] [--per-class 150] [--seed 1011]
  # run (container, /app = product tree, /work = a folder with extra-classes.jsonl and extra-order.txt; old results untouched):
  python3 -I /app/tools/powercut/pc_runner.py --matrix /work/extra-classes.jsonl --order /work/extra-order.txt --shard 0 --nshards 1 \\
          --batch 10 --out /work/results-extra.jsonl
"""
import argparse
import itertools
import json
import random

COMMON = {
    'off_s': [1, 3, 5, 10, 30, 60, 120],
    'wan_late_s': [0, 30, 120, 300],
    'clock': ['ok', 'ntp_late_10min', 'back_1h', 'forward_1h', 'back_during_off'],
}
CLASSES = {
    'reserve_renumbered': dict(COMMON, **{
        'return_policy': ['healthy_primary', 'hold_reserve'],
        'renumber_reserve_s': [1, 5, 20, 60, 100, 200],       # before / around the modules (60 s) / after the vendor settling (150 s)
        'primary_back_s': [-1, 0, 30, 120, 300, 800, 1500],   # -1: the primary stays dead
    }),
    'restoring': dict(COMMON, **{
        'return_policy': ['healthy_primary'],
        'primary_unverified_s': [0, 30, 120, 300, 600, 1200, 2400],
    }),
}
PREFIX = {'reserve_renumbered': 'PCX-RN', 'restoring': 'PCX-RS'}


def pairwise(dims, rng):
    """Greedy all-pairs covering array: every value pair of every two dimensions appears in at least one row."""
    names = list(dims)
    need = {(a, va, b, vb) for a, b in itertools.combinations(names, 2) for va in dims[a] for vb in dims[b]}
    rows = []
    while need:
        best, best_gain = None, -1
        for _ in range(60):          # candidates seeded from an uncovered pair, the rest random
            a, va, b, vb = rng.choice(sorted(need, key=repr))
            row = {n: rng.choice(dims[n]) for n in names}
            row[a], row[b] = va, vb
            # improve each free dimension greedily
            for n in names:
                if n in (a, b):
                    continue
                cur = max(dims[n], key=lambda v: sum(1 for x in names if x != n and
                                                     ((n, v, x, row[x]) in need or (x, row[x], n, v) in need)) + rng.random() * 0.1)
                row[n] = cur
            gain = sum(1 for x, y in itertools.combinations(names, 2) if (x, row[x], y, row[y]) in need)
            if gain > best_gain:
                best, best_gain = row, gain
        rows.append(best)
        for x, y in itertools.combinations(names, 2):
            need.discard((x, best[x], y, best[y]))
    return rows


def case(cls, n, dim):
    row = {'id': '%s-%04d' % (PREFIX[cls], n), 'source': 'extra-pairwise', 'pattern': 'single', 'burst_n': 1, 'burst_gap_s': 2,
           'owner_before': 'none', 'owner_offset_s': 0, 'auto_at_cut': cls, 'boot_phase_at_recut': 'na',
           'reserve_auth_fail_s': 0, 'peer_renumbered': False, 'renumber_reserve_s': 0, 'primary_back_s': -1, 'primary_unverified_s': 0}
    row.update(dim)
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--order', default='')
    ap.add_argument('--per-class', type=int, default=150)
    ap.add_argument('--seed', type=int, default=1011)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    out = []
    for cls, dims in CLASSES.items():
        rows = pairwise(dims, rng)
        n_pair = len(rows)
        seen = {json.dumps(r, sort_keys=True) for r in rows}
        guard = 0
        while len(rows) < a.per_class and guard < 100000:
            guard += 1
            r = {n: rng.choice(v) for n, v in dims.items()}
            k = json.dumps(r, sort_keys=True)
            if k not in seen:
                seen.add(k)
                rows.append(r)
        rows = rows[:max(a.per_class, n_pair)]        # the pairwise cover is never truncated
        out += [case(cls, i, r) for i, r in enumerate(rows)]
        print('%s: %d rows (%d for all-pairs coverage)' % (cls, len(rows), n_pair))
    with open(a.out, 'w', encoding='utf-8') as f:
        for r in out:
            f.write(json.dumps(r, sort_keys=True) + '\n')
    if a.order:
        with open(a.order, 'w', encoding='utf-8') as f:
            f.write('\n'.join(r['id'] for r in out) + '\n')


if __name__ == '__main__':
    main()
