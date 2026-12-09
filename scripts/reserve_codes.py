#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Code number reservation: FIRST reserve the numbers, THEN write the code (owner rule 01.12.2026).

Why: two parallel branches both took VPN-OWN-664. A number is free only if it is not in the shared ledger, not in the
ov_codes.py of ANY local branch, and not in vendor/errors / errdb_own. This tool allocates under a file lock and records it.

Commands (py -3.14 -B scripts/reserve_codes.py ...):
  --area OWN --count 3 --branch <branch> --purpose "<text>"   reserve the next 3 free numbers (printed as VPN-OWN-NNN)
  --list [--area OWN]                                         show reservations
  --mark-used 670 --key OWN-SOME-KEY [--area OWN]             the code is written: state used + key
  --release 670 [--area OWN]                                  give a reserved number back (it is never reused, only marked)
  --check [--base REF] [--branch B]                           the numbers ADDED to ov_codes.py (against REF, default HEAD)
                                                              must be reserved for this branch; else exit 1
  --seed                                                      (re)build the ledger from all local branches (idempotent)

Правило (RU): «Номера кодов: сначала резерв, потом код». Перед тем как написать новый код VPN-OWN-NNN, выполните
  py -3.14 -B scripts/reserve_codes.py --area OWN --count N --branch <ветка> --purpose "<зачем>"
затем пишите код с выданными номерами, потом  --mark-used NNN --key OWN-...  Коммит с новым номером без резерва
на эту ветку блокируется (pre-commit и router/ownvpn/run_tests.sh вызывают --check). Не писать, а потом проверять.

Ledger: private/codes-ledger.json of the main checkout (outside git, shared by all worktrees of this machine);
override with HOMENSAI_CODES_LEDGER. Exit: 0 ok, 1 check failed / reservation problem, 2 usage or git error."""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time

OV_CODES_PATH = 'router/files/usr/lib/homensai-ov/py/ov_codes.py'
ROW_RE = re.compile(r"\(\s*'VPN-([A-Z0-9]+)-(\d+)'\s*,\s*'([^']*)'")
VENDOR_FILES_GLOB = ('vendor/errors',)
EXTRA_FILES = ('router/ownvpn/errdb_own.py',)
# known collision of 01.12.2026: both branches took VPN-OWN-664; ovprobe owns it, sessgap is parked
KNOWN_OWNERS = {('OWN', '664'): 'feat/a12-111-ovprobe'}
LOCK_TIMEOUT = 30.0
LOCK_STALE = 120.0


def run_git(args, cwd, inp=None):
    p = subprocess.run(['git'] + args, cwd=cwd, input=inp, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise RuntimeError('git %s failed: %s' % (' '.join(args[:3]), p.stderr.decode('utf-8', 'replace').strip()))
    return p.stdout


def repo_top(cwd):
    return run_git(['rev-parse', '--show-toplevel'], cwd).decode().strip()


def default_ledger(cwd):
    env = os.environ.get('HOMENSAI_CODES_LEDGER')
    if env:
        return env
    common = run_git(['rev-parse', '--git-common-dir'], cwd).decode().strip()
    common = os.path.normpath(os.path.join(cwd, common))
    return os.path.join(os.path.dirname(common), 'private', 'codes-ledger.json')


def parse_rows(text):
    """-> {(area, number3): key} from the ROWS of an ov_codes.py text."""
    out = {}
    for m in ROW_RE.finditer(text):
        out[(m.group(1), '%03d' % int(m.group(2)))] = m.group(3)
    return out


def current_branch(cwd):
    try:
        b = run_git(['rev-parse', '--abbrev-ref', 'HEAD'], cwd).decode().strip()
    except RuntimeError:
        return ''
    return '' if b == 'HEAD' else b


class Lock:
    def __init__(self, path):
        self.path = path + '.lock'

    def __enter__(self):
        end = time.time() + LOCK_TIMEOUT
        os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, ('%d\n' % os.getpid()).encode())
                os.close(fd)
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.path) > LOCK_STALE:
                        os.unlink(self.path)  # a crashed holder
                        continue
                except OSError:
                    pass
                if time.time() > end:
                    raise TimeoutError('ledger lock %s busy for %ds' % (self.path, LOCK_TIMEOUT))
                time.sleep(0.05)
            except PermissionError:  # Windows: the file is being deleted right now
                if time.time() > end:
                    raise
                time.sleep(0.05)

    def __exit__(self, *a):
        try:
            os.unlink(self.path)
        except OSError:
            pass


def load_ledger(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def save_ledger(path, data):
    tmp = '%s.tmp.%d' % (path, os.getpid())
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    for i in range(5):  # Windows: a scanner/indexer may hold the file for a moment
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.1)
    # os.replace is denied in some Windows directories (seen in private/): the lock is held, so an in-place rewrite is safe
    # for writers; the temp file is kept until the copy is complete.
    with open(tmp, 'rb') as src, open(path, 'wb') as dst:
        dst.write(src.read())
        dst.flush()
        os.fsync(dst.fileno())
    try:
        os.unlink(tmp)
    except OSError:
        pass


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


def branch_numbers(cwd):
    """{branch: {(area, n): key}} for every local branch (blob sha cache: one parse per distinct file)."""
    refs = run_git(['for-each-ref', '--format=%(refname:short)', 'refs/heads'], cwd).decode().split()
    if not refs:
        return {}
    spec = ''.join('%s:%s\n' % (r, OV_CODES_PATH) for r in refs).encode()
    info = run_git(['cat-file', '--batch-check'], cwd, spec).decode().splitlines()
    sha_of = {}
    for r, line in zip(refs, info):
        parts = line.split()
        if len(parts) >= 3 and parts[1] == 'blob':
            sha_of[r] = parts[0]
    parsed = {}
    uniq = sorted(set(sha_of.values()))
    if uniq:
        p = subprocess.run(['git', 'cat-file', '--batch'], cwd=cwd, input=''.join(s + '\n' for s in uniq).encode(),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if p.returncode != 0:
            raise RuntimeError('git cat-file --batch failed')
        buf, pos = p.stdout, 0
        for s in uniq:
            eol = buf.index(b'\n', pos)
            size = int(buf[pos:eol].split()[2])
            parsed[s] = parse_rows(buf[eol + 1:eol + 1 + size].decode('utf-8', 'replace'))
            pos = eol + 1 + size + 1
    return {r: parsed[s] for r, s in sha_of.items()}


def worktree_vendor_numbers(top):
    """{(area, n)} seen in vendor/errors and errdb_own of the worktree (any VPN-AREA-NNN)."""
    found = set()
    pat = re.compile(r'VPN-([A-Z0-9]+)-(\d{3,})')
    files = []
    vd = os.path.join(top, 'vendor', 'errors')
    if os.path.isdir(vd):
        files += [os.path.join(vd, f) for f in sorted(os.listdir(vd)) if f.endswith('.json')]
    files += [os.path.join(top, f) for f in EXTRA_FILES]
    for fp in files:
        if os.path.isfile(fp):
            with open(fp, encoding='utf-8', errors='replace') as f:
                for m in pat.finditer(f.read()):
                    found.add((m.group(1), '%03d' % int(m.group(2))))
    return found


def used_numbers(area, ledger, bn, vendor):
    s = set(int(n) for n in ledger.get(area, {}))
    for rows in bn.values():
        s.update(int(n) for (a, n) in rows if a == area)
    s.update(int(n) for (a, n) in vendor if a == area)
    return s


def cmd_reserve(a, cwd, lp):
    if not a.branch or not a.purpose or a.count < 1:
        print('reserve needs --area, --count >=1, --branch and --purpose', file=sys.stderr)
        return 2
    bn = branch_numbers(cwd)
    vendor = worktree_vendor_numbers(repo_top(cwd))
    with Lock(lp):
        ledger = load_ledger(lp)
        used = used_numbers(a.area, ledger, bn, vendor)
        start = (max(used) if used else 0) + 1
        out = []
        for i in range(a.count):
            n = '%03d' % (start + i)
            ledger.setdefault(a.area, {})[n] = {'branch': a.branch, 'purpose': a.purpose, 'at': now(), 'state': 'reserved'}
            out.append('VPN-%s-%s' % (a.area, n))
        save_ledger(lp, ledger)
    print('\n'.join(out))
    return 0


def cmd_list(a, lp):
    ledger = load_ledger(lp)
    for area in sorted(ledger):
        if a.area_given and area != a.area:
            continue
        for n in sorted(ledger[area]):
            e = ledger[area][n]
            cf = ' CONFLICT=%s' % ','.join('%s(%s)' % (c['branch'], c.get('key', '')) for c in e['conflicts']) if e.get('conflicts') else ''
            print('VPN-%s-%s  %-9s %-40s %s  %s%s' % (area, n, e['state'], e['branch'], e.get('key', ''), e.get('purpose', ''), cf))
    return 0


def cmd_mark(a, lp, state):
    n = '%03d' % int(a.mark_used if state == 'used' else a.release)
    with Lock(lp):
        ledger = load_ledger(lp)
        e = ledger.get(a.area, {}).get(n)
        if not e:
            print('VPN-%s-%s is not in the ledger' % (a.area, n), file=sys.stderr)
            return 1
        e['state'] = state
        e['at'] = now()
        if state == 'used':
            if not a.key:
                print('--mark-used needs --key', file=sys.stderr)
                return 2
            e['key'] = a.key
        save_ledger(lp, ledger)
    print('VPN-%s-%s -> %s' % (a.area, n, state))
    return 0


def cmd_seed(cwd, lp):
    bn = branch_numbers(cwd)
    dates = {}
    for line in run_git(['for-each-ref', '--format=%(refname:short) %(committerdate:unix)', 'refs/heads'], cwd).decode().splitlines():
        r, d = line.rsplit(' ', 1)
        dates[r] = int(d)

    def rank(b):
        weak = b.startswith(('integ/', 'backup', 'archive/', 'main', 'audit/'))
        return (weak, dates.get(b, 0), b)
    holders = {}
    for b, rows in bn.items():
        for (area, n), key in rows.items():
            holders.setdefault((area, n), {}).setdefault(key, []).append(b)
    with Lock(lp):
        ledger = load_ledger(lp)
        added = conflicts = 0
        for (area, n), bykey in sorted(holders.items()):
            keys = sorted(bykey, key=lambda k: min(rank(b) for b in bykey[k]))
            owner_key = keys[0]
            owner = KNOWN_OWNERS.get((area, n))
            if owner:
                owner_key = next((k for k in bykey if owner in bykey[k]), owner_key)
            else:
                owner = sorted(bykey[owner_key], key=rank)[0]
            e = ledger.setdefault(area, {}).get(n)
            if e is None:
                e = ledger[area][n] = {'branch': owner, 'purpose': 'seeded from existing branches', 'key': owner_key,
                                       'at': now(), 'state': 'used'}
                added += 1
            others = [{'branch': sorted(bykey[k], key=rank)[0], 'key': k} for k in keys if k != owner_key]
            if others:
                e['conflicts'] = others
                conflicts += 1
        save_ledger(lp, ledger)
    print('seed: %d branches, %d numbers added, %d conflicting numbers flagged' % (len(bn), added, conflicts))
    return 0


def cmd_check(a, cwd, lp):
    top = repo_top(cwd)
    fp = os.path.join(top, *OV_CODES_PATH.split('/'))
    if not os.path.isfile(fp):
        print('reserve_codes --check: no %s here, nothing to check' % OV_CODES_PATH)
        return 0
    with open(fp, encoding='utf-8') as f:
        cur = parse_rows(f.read())
    try:
        base_txt = run_git(['show', '%s:%s' % (a.base, OV_CODES_PATH)], cwd).decode('utf-8', 'replace')
        base = parse_rows(base_txt)
    except RuntimeError:
        base = {}
    new = {k: v for k, v in cur.items() if k not in base}
    branch = a.branch or current_branch(cwd)
    if not new:
        print('reserve_codes --check: no new code numbers against %s, OK' % a.base)
        return 0
    if not branch:
        print('reserve_codes --check: detached HEAD, pass --branch', file=sys.stderr)
        return 2
    ledger = load_ledger(lp)
    bn = branch_numbers(cwd)
    bad = []
    for (area, n), key in sorted(new.items()):
        e = ledger.get(area, {}).get(n)
        inherited = any(b != branch and rows.get((area, n)) == key for b, rows in bn.items())
        code = 'VPN-%s-%s' % (area, n)
        if e is None:
            if not inherited:
                bad.append('%s (%s): not reserved' % (code, key))
        elif e['state'] == 'released':
            bad.append('%s (%s): the reservation was released' % (code, key))
        elif e['branch'] != branch and not inherited:
            bad.append('%s (%s): reserved by branch %s, not by %s' % (code, key, e['branch'], branch))
        elif e.get('key') and e['key'] != key:
            bad.append('%s: ledger key %s differs from the code key %s (collision)' % (code, e['key'], key))
    if bad:
        print('reserve_codes --check FAILED: new code numbers without a reservation for branch %s:' % branch, file=sys.stderr)
        for b in bad:
            print('  ' + b, file=sys.stderr)
        print('Reserve FIRST, then write the code:\n  py -3.14 -B scripts/reserve_codes.py --area OWN --count N --branch %s --purpose "<text>"\n'
              'then use the issued numbers (see --list); change the colliding numbers in your code.' % branch, file=sys.stderr)
        return 1
    print('reserve_codes --check: %d new number(s) reserved for %s, OK' % (len(new), branch))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--area', default=None)
    ap.add_argument('--count', type=int, default=0)
    ap.add_argument('--branch', default='')
    ap.add_argument('--purpose', default='')
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--release')
    ap.add_argument('--mark-used', dest='mark_used')
    ap.add_argument('--key', default='')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--base', default='HEAD')
    ap.add_argument('--seed', action='store_true')
    ap.add_argument('--repo', default=os.getcwd())
    ap.add_argument('--ledger', default='')
    a = ap.parse_args(argv)
    a.area_given = a.area is not None
    a.area = a.area or 'OWN'
    cwd = os.path.abspath(a.repo)
    try:
        lp = a.ledger or default_ledger(cwd)
        if a.list:
            return cmd_list(a, lp)
        if a.release:
            return cmd_mark(a, lp, 'released')
        if a.mark_used:
            return cmd_mark(a, lp, 'used')
        if a.seed:
            return cmd_seed(cwd, lp)
        if a.check:
            return cmd_check(a, cwd, lp)
        if a.count:
            return cmd_reserve(a, cwd, lp)
    except (RuntimeError, FileNotFoundError, TimeoutError) as e:
        print('reserve_codes: %s' % e, file=sys.stderr)
        return 2
    ap.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main())
