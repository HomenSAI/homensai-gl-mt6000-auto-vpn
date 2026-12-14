# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module: the transaction journal and its rollback plan (pure). Lua twin: lua/ov_journal.lua.

A journal is one plan being applied: {'schema', 'boot', 't0' (monotonic s), 'phase', 'total', 'done', 'failed', 'kind'}.
phase: APPLYING -> COMMITTED | ROLLING-BACK -> ROLLED-BACK | ROLLBACK-INCOMPLETE. Steps are recorded strictly in order
(step n only after n-1); anything else is VPN-OWN-026 and the way out is the GL restore.
rollback(plan, j) = the undo commands of the done steps in REVERSE order; the failed step's own undo first, marked
'may_fail' (a half-done command); wait steps and steps without an undo are skipped.
on_boot(j, boot) after a reboot/power cut: our kernel objects (links, routes, rules, nft) live in RAM and are gone, so
nothing of an APPLYING plan has to be undone in the kernel; only a GL hand-off ('gl-off') changed flash (uci, init links)
and is reverted (VPN-OWN-032). Times are monotonic (CLOCK_BOOTTIME), never the wall clock (lesson 1.3).
line(code, fields): one journal/log line, the code from the table FIRST, then named key=value fields (never positional -
lesson D-DIAG 21.11); an unknown code raises."""
import re

import ov_codes

SCHEMA = 1
SAFE = re.compile(r'[^A-Za-z0-9_.:/@+=,-]')


def C(key):
    return ov_codes.code(key)


def begin(plan, boot, t0, kind='apply'):
    return {'schema': SCHEMA, 'boot': boot, 't0': t0, 'phase': 'APPLYING', 'total': len(plan['steps']), 'done': 0,
            'failed': None, 'kind': kind}


def _copy(j):
    return dict(j)


def valid(j):
    return (isinstance(j, dict) and j.get('schema') == SCHEMA and isinstance(j.get('total'), int)
            and isinstance(j.get('done'), int) and 0 <= j['done'] <= j['total']
            and j.get('phase') in ('APPLYING', 'COMMITTED', 'ROLLING-BACK', 'ROLLED-BACK', 'ROLLBACK-INCOMPLETE')
            and (j.get('failed') is None or (isinstance(j['failed'], int) and not isinstance(j['failed'], bool)
                                             and j['done'] + 1 <= j['failed'] <= j['total'])))  # Nano D6


def step_done(j, n):
    """-> (journal, code)."""
    if not valid(j) or j['phase'] != 'APPLYING' or n != j['done'] + 1 or n > j['total']:
        return j, C('OWN-JOURNAL-BAD')
    k = _copy(j)
    k['done'] = n
    return k, C('OWN-JOURNAL-STEP')


def step_failed(j, n):
    if not valid(j) or j['phase'] != 'APPLYING' or n != j['done'] + 1:
        return j, C('OWN-JOURNAL-BAD')
    k = _copy(j)
    k['phase'] = 'ROLLING-BACK'
    k['failed'] = n
    return k, C('OWN-JOURNAL-FAILED')


def commit(j):
    if not valid(j) or j['phase'] != 'APPLYING' or j['done'] != j['total']:
        return j, C('OWN-JOURNAL-BAD')
    k = _copy(j)
    k['phase'] = 'COMMITTED'
    return k, C('OWN-JOURNAL-COMMITTED')


def rolled_back(j, ok):
    if not valid(j) or j['phase'] != 'ROLLING-BACK':
        return j, C('OWN-JOURNAL-BAD')
    k = _copy(j)
    k['phase'] = 'ROLLED-BACK' if ok else 'ROLLBACK-INCOMPLETE'
    if j.get('kind') == 'gl-restore':  # Nano D2: GL flash already changed; our path still carries the LAN - never «clean»
        return k, C('OWN-GL-RESTORE-STUCK')
    return k, C('OWN-JOURNAL-ROLLED-BACK') if ok else C('OWN-JOURNAL-ROLLBACK-INCOMPLETE')


def rollback(plan, j):
    """-> list of {'n' (the step undone), 'argv', 'stdin'?, 'may_fail', 'only_if_applied'?}. Reverse order; the failed
    step's own undo first (may_fail: the command may not have taken effect; only_if_applied: its undo is not idempotent,
    the executor runs it only when it saw the effect). The walk stops at an irreversible done or failed step (a deleted
    link cannot be recreated): rollback_complete() is then False and the way out is the GL restore."""
    out = []
    if not valid(j):
        return out
    steps = plan['steps']
    order = []
    if j.get('failed') is not None and 1 <= j['failed'] <= len(steps):
        order.append((j['failed'], True))
    for n in range(min(j['done'], len(steps)), 0, -1):
        order.append((n, False))
    for n, may_fail in order:
        s = steps[n - 1]
        if s.get('irreversible'):  # done, or failed after a possible effect: nothing before it can be undone safely
            break
        if s.get('kind') != 'cmd' or not s.get('undo'):
            continue
        u = {'n': n, 'argv': list(s['undo']['argv']), 'may_fail': may_fail}
        if s['undo'].get('stdin') is not None:
            u['stdin'] = s['undo']['stdin']
        if may_fail and s['undo'].get('blind') is False:
            u['only_if_applied'] = True
        out.append(u)
    return out


def rollback_complete(plan, j):
    """False when a done step was irreversible (the rollback cannot give back the state before the plan)."""
    if not valid(j):
        return False
    upto = min(j['done'], len(plan['steps']))
    if j.get('failed') is not None and 1 <= j['failed'] <= len(plan['steps']):
        upto = max(upto, j['failed'])
    return not any(s.get('irreversible') for s in plan['steps'][:upto])


def on_boot(j, boot):
    """-> {'code', 'action'}: 'none' | 'resume' (same boot, the process died mid-plan: the executor reads the LIVE kernel
    as observed and builds the plan again - a diff plan finishes in either direction, never «give up»; lessons B/A-DIAG
    21.11) | 'replan' (start from an empty observed state) | 'gl-revert' (undo a GL hand-off that changed flash) |
    'gl-restore' (journal damaged)."""
    if j is None:
        return {'code': C('OWN-PLAN-NOOP'), 'action': 'none'}
    if not valid(j):
        return {'code': C('OWN-JOURNAL-BAD'), 'action': 'gl-restore'}
    if j.get('boot') == boot:
        if j['phase'] in ('APPLYING', 'ROLLING-BACK'):  # the process died mid-plan in this boot: read the kernel and finish
            return {'code': C('OWN-PROCESS-RESTART'), 'action': 'resume'}
        return {'code': C('OWN-PLAN-NOOP'), 'action': 'none'}
    if j['phase'] in ('APPLYING', 'ROLLING-BACK'):
        return {'code': C('OWN-INTERRUPTED'), 'action': 'gl-revert' if j.get('kind') == 'gl-off' else 'replan'}
    if j['phase'] == 'ROLLBACK-INCOMPLETE':
        return {'code': C('OWN-JOURNAL-ROLLBACK-INCOMPLETE'), 'action': 'gl-restore'}
    return {'code': C('OWN-PLAN-NOOP'), 'action': 'replan'}


def line(code, fields):
    """fields: list of [name, value] pairs (order kept). Values: spaces and unsafe characters -> '_', at most 96."""
    if code not in ov_codes.CODES:
        raise KeyError(code)
    parts = [code]
    for name, value in fields:
        if not re.match(r'[a-z_]{1,24}\Z', name):
            raise ValueError(name)
        if value is None:
            v = '-'
        elif value is True:
            v = 'true'
        elif value is False:
            v = 'false'
        elif isinstance(value, int):
            v = str(value)
        elif isinstance(value, float) and value.is_integer():  # Nano D5: 123.0 -> '123' like the Lua twin
            v = '%d' % value
        elif isinstance(value, float):  # O21 (136 review): the Lua twin's tostring = '%.14g' (repr would give 17 digits); nan never '-nan'
            v = 'nan' if value != value else '%.14g' % value
        else:
            v = SAFE.sub('_', str(value))[:96]
        parts.append('%s=%s' % (name, v))
    return ' '.join(parts)
