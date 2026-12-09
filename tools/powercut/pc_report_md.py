#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Power-cut matrix 09.11.2026: REPORT.ru.md tables from results.jsonl (run pc_report.py first). The narrative part
(findings, their meaning) is written by hand under the generated tables.   python pc_report_md.py <folder>"""
import collections
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pc_check as C  # noqa: E402

RULES = ('R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7', 'R8', 'R9')
DEFAULT = {'burst_n': 1, 'clock': 'ok', 'reserve_auth_fail_s': 0, 'peer_renumbered': False, 'wan_late_s': 0, 'owner_offset_s': 0}


def score(r):
    d = r.get('dims')
    if not d:
        return 100 + len(r.get('fixes') or [])
    return d['burst_n'] * 3 + sum(1 for k, v in DEFAULT.items() if d.get(k) != v)


def main(folder):
    d = Path(folder)
    rows = [json.loads(x) for x in open(d / 'results.jsonl', encoding='utf-8')]
    ok = [r for r in rows if 'py' in r and 'fails' in r['py'] and 'fails' in r.get('lua', {})]
    # cases without a result of BOTH runtimes (crashed / timed out / harness error) are counted and listed, never dropped
    missing = [r for r in rows if not ('py' in r and 'fails' in r['py'] and 'fails' in r.get('lua', {}))]
    for r in ok:
        r['py']['fails'] = C.merged(r, 'py')
        r['lua']['fails'] = C.merged(r, 'lua')
    out = []
    w = out.append
    w('| Правило | Python: случаев с нарушением | Lua: случаев с нарушением |')
    w('|---|---|---|')
    for rule in RULES:
        w('| %s | %d | %d |' % (rule, sum(1 for r in ok if r['py']['fails'].get(rule)), sum(1 for r in ok if r['lua']['fails'].get(rule))))
    w('| R3 (трафик) — RESUMED без трафика на активном канале | %d | %d |' % (
        sum(1 for r in ok if r['py']['info'].get('R3_resumed_without_traffic')), sum(1 for r in ok if r['lua']['info'].get('R3_resumed_without_traffic'))))
    w('| хотя бы одно нарушение R1–R9 | %d | %d |' % (sum(1 for r in ok if r['py']['fails']), sum(1 for r in ok if r['lua']['fails'])))
    w('| не выполнено / нет результата py или lua | %d | %d |' % (sum(1 for r in missing if 'fails' not in (r.get('py') or {})), sum(1 for r in missing if 'fails' not in (r.get('lua') or {}))))
    w('')
    if missing:
        w('Без результата (%d): %s' % (len(missing), ', '.join('%s%s' % (r.get('id', '?'), ' [%s]' % str(r['harness_error'])[:60] if r.get('harness_error') else '') for r in missing[:40]) + (' …' if len(missing) > 40 else '')))
        w('')
    # failures grouped by rule + first message, minimal case first
    groups = collections.defaultdict(list)
    for r in ok:
        for rt in ('py', 'lua'):
            for rule, msgs in r[rt]['fails'].items():
                key = (rule, msgs[0].split(':')[0][:90])
                groups[key].append((r, rt, msgs[0]))
    for (rule, head), items in sorted(groups.items()):
        ids = sorted({r['id'] for r, _, _ in items})
        best, best_rt, best_msg = min(items, key=lambda t: score(t[0]))
        rts = collections.Counter(rt for _, rt, _ in items)
        w('### %s — %s (%d случаев; python %d, lua %d)' % (rule, head, len(ids), rts['py'], rts['lua']))
        w('- примеры: %s' % ', '.join(ids[:12]) + (' …' if len(ids) > 12 else ''))
        w('- минимальный: `%s` %s' % (best['id'], json.dumps(best.get('dims') or {'fixes': best.get('fixes')}, ensure_ascii=False)))
        w('- сообщение (%s): %s' % (best_rt, best_msg))
        w('')
    (d / 'REPORT.tables.md').write_text('\n'.join(out) + '\n', encoding='utf-8')
    print('\n'.join(out))


if __name__ == '__main__':
    main(sys.argv[1])
