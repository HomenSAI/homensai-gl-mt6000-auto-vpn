#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-73: the results table of stops_matrix.sh (the experiment «всё выкл -> по одному» of ov_stops).
  python3 stops_matrix.py <out dir>   -> <out dir>/table.md (and stdout): one row per variant + the step tables of default / off.
Reads the newest result JSON of every <out>/<variant>/ (kernel_suite.py, scenario m73-owner-walk)."""
import glob
import json
import os
import sys


def newest(d):
    files = sorted(glob.glob(os.path.join(d, '*.json')))
    return json.load(open(files[-1], encoding='utf-8')) if files else None


def med(xs):
    xs = sorted(x for x in xs if isinstance(x, (int, float)))
    return xs[len(xs) // 2] if xs else None


def row(name, res):
    if res is None:
        return '| %s | нет результата | | | | | | | | | |' % name
    sc = next((s for s in res['scenarios'] if s['name'] == 'm73-owner-walk'), None)
    if sc is None:
        return '| %s | сценарий не запускался | | | | | | | | | |' % name
    m = sc['measured']
    wg = [s for s in m.get('wg_steps') or [] if s.get('to') != 'v1']
    last = (m.get('wg_steps') or [{}])[-1]
    ov = [s for s in m.get('ov_steps') or [] if s.get('seconds') is not None]
    wg_ok = '%d/9' % len([s for s in wg if s.get('seconds') is not None])
    ov_ok = '%d/9' % len(ov)
    sw = last.get('seconds') if last.get('to') == 'v1' else None
    gaps = [s.get('gap_ms') for s in (m.get('wg_steps') or []) + (m.get('ov_steps') or []) if s.get('gap_ms') is not None]
    held = ', '.join('%s×%d' % (k[-3:], v) for k, v in sorted((m.get('held_codes') or {}).items())) or '—'
    failed = [c['check'] for c in sc['checks'] if not c['ok']]
    return '| %s | WG %s, шаг ≈%s с · OVPN %s, шаг ≈%s с | %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (
        name, wg_ok, med([s['seconds'] for s in wg]), ov_ok, med([s['seconds'] for s in ov]),
        sw if sw is not None else '—', max(gaps) if gaps else '—', m.get('attempts_max_per_minute', '—'),
        m.get('killswitch_attempts_45s', '—'), m.get('return_s', '—'), held, m.get('override_165', '—'),
        m.get('cpu_percent', '—'), ('OK' if not failed else 'FAIL: ' + '; '.join(f[:60] for f in failed[:3])))


def steps(name, res):
    sc = next((s for s in (res or {}).get('scenarios') or [] if s['name'] == 'm73-owner-walk'), None)
    if sc is None:
        return []
    m = sc['measured']
    out = ['', '**%s** - шаги (до → после, секунды, провал LAN мс):' % name, '',
           '| Шаг | Протокол | До | После | Секунды | Провал LAN, мс |', '|---|---|---|---|---|---|']
    for s in m.get('wg_steps') or []:
        out.append('| %s | WG | %s | %s | %s | %s |' % (s['step'], s['from'], s['to'], s.get('seconds'), s.get('gap_ms')))
    for s in m.get('ov_steps') or []:
        out.append('| %s | OpenVPN | %s | %s | %s | %s |' % (s['step'], s['from'], s.get('to') or '(все отказали)',
                                                           s.get('seconds', '—'), s.get('gap_ms', '—')))
    out.append('| возврат | → WG | v1 | t1 | %s | %s |' % (m.get('return_s'), (m.get('lan_return') or {}).get('gap_ms')))
    return out


def main(d):
    names = [l.strip() for l in open(os.path.join(d, 'variants.txt'), encoding='utf-8') if l.strip()]
    lines = ['| Вариант | Перебор (новых серверов / медиана шага) | Переход на OpenVPN, с | Макс. провал LAN на шаге, мс | '
             'Попыток в минуту (макс.) | Попыток за 45 с «всё отказало» | Возврат на WG, с | Удержания (код×раз) | Отмен 165 | '
             'CPU модуля, % | Проверки |',
             '|---|---|---|---|---|---|---|---|---|---|---|']
    res = {}
    for n in names:
        res[n] = newest(os.path.join(d, n.replace(':', '_')))
        lines.append(row(n, res[n]))
    for n in ('default', 'off'):
        if n in res:
            lines += steps(n, res[n])
    text = '\n'.join(lines) + '\n'
    open(os.path.join(d, 'table.md'), 'w', encoding='utf-8').write(text)
    sys.stdout.write(text)


if __name__ == '__main__':
    main(sys.argv[1])
