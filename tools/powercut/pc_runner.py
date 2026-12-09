#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Power-cut matrix 09.11.2026: in-container runner. /app = product tree (read-only), /work = the private matrix folder.
Runs the cases of one shard in batches: compile worlds (pc_world), run the Python and the Lua driver, check R1-R9
(pc_check), compare Lua with Python and with the DeepSeek / Haiku predictions; one JSON line per case, appended and
fsynced at once (resumable: done ids are skipped). R6 attribution: a failing case whose clock is not 'ok' is run again
with the clock 'ok'; when that run passes the same rule, the failure is (also) an R6 failure.

  python3 -I /app/tools/powercut/pc_runner.py --order /work/order.txt --shard 0 --nshards 3 --batch 20 [--limit N] [--matrix FILE.jsonl]
"""
import argparse
import collections
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pc_world as W  # noqa: E402
import pc_check as C  # noqa: E402

WORK = Path('/work')
import hashlib  # noqa: E402
DRIVER = hashlib.sha256((HERE / 'pc_driver.py').read_bytes() + (HERE / 'pc_driver.lua').read_bytes() + (HERE / 'pc_world.py').read_bytes()).hexdigest()[:12]


def append_fsync(path, obj):
    data = (json.dumps(obj, separators=(',', ':'), sort_keys=True) + '\n').encode()
    fd = os.open(str(path), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)


def load_inputs(matrix=None):
    """matrix: the jsonl with the matrix cases (default WORK/matrix-5000.jsonl). With another file (e.g. gen_extra_classes.py output)
    the DeepSeek timelines and the oracle files are optional (missing -> none)."""
    cases = {}
    custom = matrix is not None and Path(matrix) != WORK / 'matrix-5000.jsonl'
    for line in open(matrix or WORK / 'matrix-5000.jsonl', encoding='utf-8'):
        if not line.strip():
            continue
        r = json.loads(line)
        cases[r['id']] = ('matrix', r)
    if not custom or (WORK / 'timelines-ds.jsonl').exists():
        for line in open(WORK / 'timelines-ds.jsonl', encoding='utf-8'):
            r = json.loads(line)
            cases[r['id']] = ('timeline', r)
    oracles = {}
    for name, fn in (('ds', 'out_oracle_ds.jsonl'), ('haiku', 'out_oracle_haiku.jsonl')):
        d = {}
        if custom and not (WORK / fn).exists():
            oracles[name] = d
            continue
        for line in open(WORK / fn, encoding='utf-8'):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            d[r['id']] = C.parse_oracle(r.get('text') or '')
        oracles[name] = d
    return cases, oracles


def drivers(worlds, tmp):
    src = Path(tmp) / 'worlds.json'
    src.write_text(json.dumps(worlds), encoding='utf-8')
    py_out, lua_out = Path(tmp) / 'py.json', Path(tmp) / 'lua.json'
    ram = tempfile.mkdtemp(prefix='rt-', dir=tmp)
    t0 = time.time()
    p = subprocess.run([sys.executable, '-I', str(HERE / 'pc_driver.py'), str(src), str(py_out)], capture_output=True, text=True,
                       timeout=60 + 300 * len(worlds), env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
    t1 = time.time()
    q = subprocess.run(['lua5.1', str(HERE / 'pc_driver.lua'), str(src), str(lua_out)], cwd='/app/router/tests/lua', capture_output=True,
                       text=True, timeout=60 + 300 * len(worlds), env=dict(os.environ, HOMENSAI_TEST_RUNTIME=ram))
    t2 = time.time()
    if p.returncode or not py_out.exists():
        raise RuntimeError('python driver exit %d: %s' % (p.returncode, (p.stdout + p.stderr)[-1500:]))
    if q.returncode or not lua_out.exists():
        raise RuntimeError('lua driver exit %d: %s' % (q.returncode, (q.stdout + q.stderr)[-1500:]))
    py = {r['id']: r for r in json.loads(py_out.read_text(encoding='utf-8'))}
    lua = {r['id']: r for r in json.loads(lua_out.read_text(encoding='utf-8'))}
    return py, lua, round(t1 - t0, 2), round(t2 - t1, 2)


def compile_one(kind, row):
    if kind == 'matrix':
        return W.compile_case(row), None, []
    w, reason, fixes = W.compile_timeline(row)
    return w, reason, fixes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--order', default='/work/order.txt')
    ap.add_argument('--shard', type=int, default=0)
    ap.add_argument('--nshards', type=int, default=1)
    ap.add_argument('--batch', type=int, default=20)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--max-batches', type=int, default=0)
    ap.add_argument('--out', default='')
    ap.add_argument('--matrix', default=str(WORK / 'matrix-5000.jsonl'),
                    help='jsonl with the matrix cases (default: the old matrix; extra classes: gen_extra_classes.py output)')
    a = ap.parse_args()
    out = Path(a.out or ('/work/results-shard%d.jsonl' % a.shard))
    order = [x.strip() for x in open(a.order, encoding='utf-8') if x.strip()]
    if a.limit:
        order = order[:a.limit]
    mine = [x for i, x in enumerate(order) if i % a.nshards == a.shard]
    done = set()
    errs = collections.Counter()
    if out.exists():
        for line in open(out, encoding='utf-8', errors='replace'):
            try:
                row = json.loads(line)
                cid = row['id']
            except (ValueError, KeyError):
                continue
            if 'harness_error' in row or 'clockok_error' in row:     # a transient harness failure is not a verdict: retried once on resume
                errs[cid] += 1
                if errs[cid] >= 2:
                    done.add(cid)
            else:
                done.add(cid)
    todo = [x for x in mine if x not in done]
    print('SHARD %d/%d: %d cases, done %d, todo=%d' % (a.shard, a.nshards, len(mine), len(mine) - len(todo), len(todo)), flush=True)
    if not todo:
        return 0
    cases, oracles = load_inputs(a.matrix)
    batches = 0
    singles = set()
    while todo:
        n = 1 if todo[0] in singles else a.batch
        chunk, todo = todo[:n], todo[n:]
        worlds, rows, meta = [], {}, {}
        for cid in chunk:
            kind, row = cases[cid]
            w, reason, fixes = compile_one(kind, row)
            meta[cid] = {'kind': kind, 'fixes': fixes}
            if w is None:
                append_fsync(out, {'id': cid, 'kind': kind, 'skipped': reason, 'fixes': fixes})
                continue
            worlds.append(w)
            rows[cid] = row
        if not worlds:
            continue
        t0 = time.time()
        with tempfile.TemporaryDirectory(prefix='pcm-') as tmp:
            try:
                py, lua, tpy, tlua = drivers(worlds, tmp)
            except (RuntimeError, subprocess.TimeoutExpired) as error:
                if len(worlds) > 1:       # one slow/crashing case must not poison its batch: rerun the members one by one
                    singles.update(w['id'] for w in worlds)
                    todo = [w['id'] for w in worlds] + todo
                    continue
                for w in worlds:
                    append_fsync(out, {'id': w['id'], 'kind': meta[w['id']]['kind'], 'harness_error': str(error)[-800:]})
                continue
            checked = {}
            variants = []
            for w in worlds:
                fp, ip = C.check(w, py.get(w['id'], {'driver_error': 'missing'}))
                fl, il = C.check(w, lua.get(w['id'], {'driver_error': 'missing'}))
                checked[w['id']] = (fp, ip, fl, il)
                failing = any(v for v in (fp or {}).values()) or any(v for v in (fl or {}).values())
                if failing and w['clock'] not in ('ok',):
                    v = dict(w, id=w['id'] + '#clockok', clock='ok')
                    v['pre'] = [e for e in w['pre'] if e['e'] not in ('jump', 'ntp')]
                    v['boot'] = [e for e in w['boot'] if e['e'] not in ('jump', 'ntp')]
                    variants.append(v)
            vres = {}
            verr = None
            if variants:
                try:
                    vpy, vlua, _, _ = drivers(variants, tmp)
                    for v in variants:
                        vres[v['id'][:-8]] = (C.check(v, vpy.get(v['id'], {'driver_error': 'missing'}))[0],
                                              C.check(v, vlua.get(v['id'], {'driver_error': 'missing'}))[0])
                except (RuntimeError, subprocess.TimeoutExpired) as error:
                    verr = str(error)[-300:]
                    print('variant run failed: %s' % verr, flush=True)
        per = (time.time() - t0) / max(1, len(worlds))
        for w in worlds:
            cid = w['id']
            fp, ip, fl, il = checked[cid]
            rec = {'id': cid, 'kind': meta[cid]['kind'], 'fixes': meta[cid]['fixes'], 'clock': w['clock'], 'expect_world': w['expect']['last'],
                   'sec': round(per, 2), 'checker': C.VERSION, 'driver': DRIVER}
            if meta[cid]['kind'] == 'matrix':
                rec['dims'] = {k: v for k, v in rows[cid].items() if k not in ('id',)}
            for name, f, i in (('py', fp, ip), ('lua', fl, il)):
                if f is None:
                    rec[name] = {'driver_error': i.get('driver_error')}
                    continue
                rec[name] = {'fails': {k: v for k, v in f.items() if v}, 'info': i}
            if verr and any(v['id'][:-8] == cid for v in variants):
                rec['clockok_error'] = verr          # R6 attribution could not be made: marked, retried once on resume
            if cid in vres:
                vp, vl = vres[cid]
                for name, f, vf in (('py', fp, vp), ('lua', fl, vl)):
                    if f is not None and vf is None:
                        rec['clockok_error'] = 'clock-ok variant gave no result (%s)' % name
                    if f is None or vf is None:
                        continue
                    for rule in ('R1', 'R2', 'R3', 'R4', 'R7', 'R8', 'R9'):
                        if f.get(rule) and not vf.get(rule):
                            rec[name]['fails'].setdefault('R6', []).append('%s fails only with clock=%s (passes with clock ok)' % (rule, w['clock']))
                rec['clockok'] = {'py': {k: v for k, v in (vp or {}).items() if v}, 'lua': {k: v for k, v in (vl or {}).items() if v}}
            if fp is not None and fl is not None:
                rec['div'] = C.divergence(ip, il)
                ans = ip['answer']
                rec['oracle'] = {}
                for oname in ('ds', 'haiku'):
                    o = oracles[oname].get(cid)
                    rec['oracle'][oname] = {'pred': o and {k: o.get(k) for k in ('auto_final', 'traffic', 'resumed_shown', 'within_hour')},
                                            'agree': C.agree(ans, o)}
            append_fsync(out, rec)
        batches += 1
        print('BATCH shard=%d n=%d py=%.1fs lua=%.1fs per_case=%.2fs left=%d' % (a.shard, len(worlds), tpy, tlua, per, len(todo)), flush=True)
        if a.max_batches and batches >= a.max_batches:
            break
    print('todo=%d' % len(todo), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
