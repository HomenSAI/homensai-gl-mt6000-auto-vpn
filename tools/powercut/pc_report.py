#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Power-cut matrix 09.11.2026: merge results-shard*.jsonl -> results.jsonl (order of order.txt) and print the summary
numbers (JSON) the report is written from.  python pc_report.py <matrix folder>"""
import collections
import glob
import json
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pc_check as C  # noqa: E402

RULES = ('R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7', 'R8', 'R9')


def sig(msg):
    return re.sub(r'\d+(\.\d+)?', 'N', msg.split(':')[0] if msg.startswith(('expected', 'reserve AUTH')) else msg)[:110]


def main(folder):
    d = Path(folder)
    order = [x.strip() for x in open(d / 'order.txt', encoding='utf-8') if x.strip()]
    rows = {}
    for fn in sorted(glob.glob(str(d / 'results-shard*.jsonl'))):
        for line in open(fn, encoding='utf-8', errors='replace'):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            rows[r['id']] = r
    with open(d / 'results.jsonl', 'w', encoding='utf-8') as f:
        for cid in order:
            if cid in rows:
                f.write(json.dumps(rows[cid], sort_keys=True, separators=(',', ':')) + '\n')
    dis = set(json.load(open(d / 'oracle-compare.json'))['disagree_auto_final'])
    S = {'cases': len(order), 'done': len(rows), 'by_kind': collections.Counter(r['kind'] for r in rows.values())}
    S['skipped'] = collections.Counter(r['skipped'] for r in rows.values() if 'skipped' in r)
    S['harness_error'] = sum(1 for r in rows.values() if 'harness_error' in r)
    S['driver_error'] = {rt: sum(1 for r in rows.values() if 'driver_error' in r.get(rt, {})) for rt in ('py', 'lua')}
    fixes = collections.Counter()
    normalised = 0
    for r in rows.values():
        if r['kind'] == 'timeline' and r.get('fixes'):
            normalised += 1
            for x in r['fixes']:
                fixes[x.split(':')[0]] += 1
    S['timelines_normalised'] = normalised
    S['timeline_fixes'] = fixes
    per_rule = {rt: collections.Counter() for rt in ('py', 'lua')}
    sigs = collections.defaultdict(list)
    for r in rows.values():
        for rt in ('py', 'lua'):
            for rule, msgs in (C.merged(r, rt) or {}).items():
                per_rule[rt][rule] += 1
                for m in msgs[:1]:
                    sigs[(rule, sig(m))].append((r['id'], rt))
    S['fail_cases_per_rule'] = {rt: {k: per_rule[rt].get(k, 0) for k in RULES} for rt in per_rule}
    S['any_fail'] = {rt: sum(1 for r in rows.values() if C.merged(r, rt)) for rt in ('py', 'lua')}
    S['signatures'] = sorted(((k[0], k[1], len(v), sorted({i for i, _ in v})[:8], collections.Counter(rt for _, rt in v)) for k, v in sigs.items()),
                             key=lambda x: (x[0], -x[2]))
    S['div'] = sorted(r['id'] for r in rows.values() if r.get('div'))
    S['div_n'] = len(S['div'])
    info = collections.Counter()
    for r in rows.values():
        i = r.get('py', {}).get('info', {})
        if i.get('refused'):
            info['refused_click_cases'] += 1
        if i.get('R3_resumed_without_traffic'):
            info['R3b_resumed_without_traffic'] += 1
        if i.get('R4_window'):
            info['R4_short_window'] += 1
        if i.get('torn'):
            info['torn_write_cases'] += 1
        if i.get('last') != r.get('expect_world'):
            info['last_accepted_differs_from_matrix_intent'] += 1
    S['info'] = info
    acc = {}
    for scope, ids in (('all', None), ('disagree136', dis)):
        for o in ('ds', 'haiku'):
            c = collections.Counter()
            n = collections.Counter()
            for r in rows.values():
                if ids is not None and r['id'] not in ids:
                    continue
                ag = (r.get('oracle') or {}).get(o, {}).get('agree')
                if not ag:
                    if 'oracle' in r:
                        n['unparsed'] += 1
                    continue
                for k, v in ag.items():
                    n[k] += 1
                    c[k] += bool(v)
            acc['%s/%s' % (scope, o)] = {k: '%d/%d = %.1f%%' % (c[k], n[k], 100.0 * c[k] / n[k]) for k in ('auto_final', 'traffic', 'resumed_shown', 'within_hour') if n[k]}
            acc['%s/%s' % (scope, o)]['unparsed'] = n['unparsed']
    S['oracle_accuracy'] = acc
    print(json.dumps(S, indent=1, default=lambda x: dict(x) if isinstance(x, collections.Counter) else str(x)))


if __name__ == '__main__':
    main(sys.argv[1])
