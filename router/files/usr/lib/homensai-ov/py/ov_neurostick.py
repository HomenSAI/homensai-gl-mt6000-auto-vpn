# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-158 neuro: what the net recorded and learned goes to the USB stick (<stick>/HomenSAI/<router>/neuro/), and comes back
from it. Lua twin: lua/ov_neurostick.lua. Only when the owner chose the stick (usb_logs) and its writer uses one now (<ram>/usb.json).
  step(app, now)   the daemon, every tick: one batch at a time (every PUT_EVERY s, or PUT_BYTES waiting) into <ram>/neuro/batch.json and the
                   module's own short process `neuro-put`; its answer <ram>/neuro/ack.json frees the batch, a failed one is sent again. Never
                   waits, never raises, says nothing: a stick that hangs or is pulled only stops these records
  put(app)         the process: the same stick (take, still mounted), FREE_MB left, 8 MB per file and 12 files; every byte written, synced,
                   the size compared. Then the brain: brain-a / brain-b in turn, never over the newest one of the stick; a stick that knows
                   MORE than the daemon (a router reset, a new flash) hands its brain back in the answer
Lines: {"k":"ids"} starts a batch (the servers' short salted hashes: no address, name or key leaves the router), then the records of
ov_neurod with their id. A lost answer = the batch twice: the reader drops an id seen before, and empty or torn lines."""
import hashlib
import json
import os
import subprocess

import ov_exec
import ov_neuro as N
import ov_neurod as D
import ov_usb

PUT_EVERY, PUT_SOON, PUT_BYTES = 600, 60, 32 * 1024
BATCH, ACK, PID = 'neuro/batch.json', 'neuro/ack.json', 'neuro/put.pid'
SUB, FILE, FILE_SIZE, FILES = 'neuro', 'neuro.jsonl', 8 * 1024 * 1024, 12
FREE_MB = 200
SALT = 'neuro-salt'  # <conf>: in ov_usb.MIRROR_DENY


def _spawn(app):
    argv = app.self_argv() + ['neuro-put']
    if getattr(app, 'root', None):
        ov_exec.write_json(os.path.join(app.root, 'neuro-spawned.json'), argv, sync=False)
        return
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, start_new_session=True)


def step(app, now):
    try:
        m = getattr(app, '_neuro', None)
        if m is not None and getattr(app, '_daemon', False):
            D.copy_step(app, m, now)
            _step(app, m, now)
    except Exception:  # noqa: BLE001 - a passenger: nothing of it may reach the tick
        pass


def _step(app, m, now):
    p = m.get('put')
    if p is None:
        p = m['put'] = {'n': 0, 'fly': None, 'wait': False, 'at': now - PUT_EVERY + PUT_SOON, 'ok': None, 'err': None, 'sent': None, 'newer': None}
        b = ov_exec.read_json(app.r(BATCH))  # a batch the last daemon could not hand over goes again (its records carry their id)
        if isinstance(b, dict) and isinstance(b.get('text'), str) and isinstance(b.get('ids'), dict) and N.num(b.get('n')) and isinstance(b.get('boot'), str) \
                and D.unpacked(b.get('brain')) is not None:
            p['fly'], p['wait'] = b, True
        else:  # an answer the last daemon had read but not used: the learning that came back with it
            a = ov_exec.read_json(app.r(ACK))
            p['newer'] = D.unpacked(a.get('newer')) if isinstance(a, dict) and a.get('ok') is True else None
    if p['wait']:
        a = ov_exec.read_json(app.r(ACK))
        if isinstance(a, dict) and a.get('boot') == p['fly']['boot'] and a.get('n') == p['fly']['n']:
            p['wait'] = False
            if a.get('ok') is True:
                b = p['fly']['brain']['brain']
                try:
                    os.remove(app.r(BATCH))
                except OSError:
                    pass
                p.update(n=p['n'] + 1, fly=None, ok=now, err=None, sent=[b['learned'], b['gen']])
                newer = D.unpacked(a.get('newer'))
                if newer is not None:
                    p['newer'] = newer
            else:
                p['err'] = a.get('err')
    if p['newer'] is not None and m['pend'] is None:  # never in the middle of a check: its forecast belongs to the brain that made it
        if N.brain_newest([m['brain'], p['newer']]) is p['newer']:
            D.adopt(app, m, p['newer'], now)
        p['newer'] = None
    gap = now - p['at']
    if gap < PUT_SOON or (gap < PUT_EVERY and (p['fly'] is not None or m['bytes'] < PUT_BYTES)):
        return
    p['at'] = now
    u = ov_exec.read_json(app.r(app.USB_FILE))
    who = ov_exec.read_json(app.r(app.USB_WPID))  # its writer: a new one counts its takes from 1 again
    if not (isinstance(u, dict) and u.get('target') == 'usb' and N.num(u.get('hb')) and now - u['hb'] <= ov_usb.WRITER_STALE):
        p['err'] = 'none'
        return
    if D.alive(app, PID, b'neuro-put') and not (p['fly'] is not None and (p['fly'].get('take') != u.get('take') or p['fly'].get('who') != who)):  # stuck on a former take: it blocks nothing
        p['err'] = 'hung'
        return
    if p['fly'] is None:
        b = m['brain']
        if not m['q'] and p['sent'] == [b['learned'], b['gen']]:
            return
        out, size = [], 0
        if m['lost'] > 0:
            out.append(json.dumps({'k': 'gap', 'lost': m['lost'], 'm': D.r1(now)}))
            m['lost'] = 0
        while m['q'] and size + len(m['q'][0]) < PUT_BYTES:
            line = m['q'].pop(0)
            m['bytes'] -= len(line) + 1
            size += len(line) + 1
            out.append(line)
        p['fly'] = {'boot': m['run'], 'n': p['n'], 'text': ''.join(x + '\n' for x in out), 'brain': D.packed(b),
                    'ids': {k: s['who'] for k, s in m['srv'].items() if s['who'] is not None}}
    p['fly']['take'], p['fly']['who'] = u.get('take'), who
    ov_exec.write_json(app.r(BATCH), p['fly'], sync=False)
    try:
        os.remove(app.r(ACK))
    except OSError:
        pass
    _spawn(app)
    p['wait'] = True


# ------------------------------------------------ the process
class Stop(Exception):
    pass


def mount_of(text, base):
    """The mount point of the stick folder `base` in /proc/mounts, None = no longer mounted."""
    best = None
    for line in (text or '').split('\n'):
        w = line.split()
        if len(w) >= 2 and base.startswith(w[1] + '/') and base[len(w[1]) + 1:].startswith(ov_usb.TOP + '/') and (best is None or len(w[1]) > len(best)):
            best = w[1]
    return best


def salted(app, ids):
    """{server id: 10 signs of its salted hash}: the same server is recognised, its address and key are not readable."""
    path = app.p(SALT)
    salt = ov_exec.read_json(path)
    if not isinstance(salt, str) or len(salt) != 64:
        salt = os.urandom(32).hex()
        ov_exec.write_json(path, salt)
    return {k: hashlib.sha256((salt + '\n' + ids[k]).encode('utf-8')).hexdigest()[:10] for k in sorted(ids)}


def put(app):
    b = ov_exec.read_json(app.r(BATCH))
    if not isinstance(b, dict) or not isinstance(b.get('text'), str) or not isinstance(b.get('ids'), dict):
        return
    a = ov_exec.read_json(app.r(ACK))
    if isinstance(a, dict) and a.get('ok') is True and a.get('boot') == b.get('boot') and a.get('n') == b.get('n'):
        return
    ov_exec.write_json(app.r(PID), os.getpid(), sync=False)
    out = {'boot': b.get('boot'), 'n': b.get('n')}
    try:
        newer = _put(app, b)
        out['ok'] = True
        if newer is not None:
            out['newer'] = D.packed(newer)
    except Stop as e:
        out['err'] = str(e)
    except (OSError, ov_usb.Unsafe) as e:
        out['err'] = ov_usb.fail_kind(app._usb_err(e))
    ov_exec.write_json(app.r(ACK), out, sync=False)


def _put(app, b):
    u, x = ov_exec.read_json(app.r(app.USB_FILE)), ov_exec.read_json(app.r(ov_usb.USB_MIRROR))
    base = x.get('base') if isinstance(x, dict) else None
    if not isinstance(u, dict) or u.get('target') != 'usb' or u.get('take') != b.get('take') or not isinstance(base, str):
        raise Stop('gone')
    with open(app.USB_MOUNTS) as f:
        mount = mount_of(f.read(), base)
    if mount is None:
        raise Stop('gone')
    head = {'k': 'ids', 'v': 1, 'run': b['boot'], 'n': b['n'], 't': int(app.ctx.wall()), 's': salted(app, b['ids'])}
    data = '\n' + json.dumps(head, sort_keys=True) + '\n' + b['text']  # the first \n ends a line torn by a power cut
    free = app.usb_free(mount)
    if free is None or free < FREE_MB:
        raise Stop('gone' if free is None else 'full')
    dfd, dev = app.usb_base(mount, base[len(mount) + 1:] + '/' + SUB)
    try:
        _append(app, dfd, dev, data.encode('utf-8'))
        docs = []
        for n in D.COPIES:
            raw = app._kit_file(dfd, dev, n)
            try:
                docs.append(D.unpacked(json.loads(raw.decode('utf-8'))) if raw else None)
            except ValueError:
                docs.append(None)
        top, mine = N.brain_newest(docs), D.unpacked(b['brain'])
        if mine is None:
            return top
        best = N.brain_newest([top, mine])
        if best is mine:
            slot = 1 if top is not None and top is docs[0] else 0
            app._usb_copy(dfd, dev, D.COPIES[slot], json.dumps(b['brain'], sort_keys=True), ok=lambda n: n in D.COPIES)
        return top if best is top and (top['learned'], top['gen']) != (mine['learned'], mine['gen']) else None
    finally:
        os.close(dfd)


def _append(app, dfd, dev, data):
    st = app._usb_node(dfd, FILE, 'reg', dev)
    cur = st['size'] if st else 0
    if cur > 0 and cur + len(data) > FILE_SIZE:
        plan = ov_usb.rotation(FILE, FILES)
        if app._usb_node(dfd, plan['remove'], 'reg', dev) is not None:
            os.remove(plan['remove'], dir_fd=dfd)
        for a, b in plan['renames']:
            if app._usb_node(dfd, a, 'reg', dev) is not None:
                app._usb_node(dfd, b, 'reg', dev)
                os.replace(a, b, src_dir_fd=dfd, dst_dir_fd=dfd)
        cur = 0
    fd = app._usb_open(dfd, FILE, dev, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
    try:
        left = data
        while left:
            left = left[os.write(fd, left):]
        os.fsync(fd)
        if os.fstat(fd).st_size != cur + len(data):
            raise Stop('io')
    finally:
        os.close(fd)
