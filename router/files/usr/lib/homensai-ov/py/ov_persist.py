# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-96: the WALK MEMORY ON FLASH (pure functions, no I/O). Lua twin: lua/ov_persist.lua (tests/test_ov_persist96.py
replays the same cases on both). Owner 27.11 ~16:40: «Реши вопрос с сохранением на флеш, чтобы информация сохранялась и не терялась при
прерываниях ... чтобы все статусы по серверам, по всему, мы всегда имели». Design: the internal design notes.

The controller memory (ctl.json) and the OpenVPN executor's host memory (ovpn-hosts.json) live in RAM: a power cut, a reboot or a crash
lost which servers the failure episode had already tried, their strikes / blocks / holds and the bridge - after the boot the golden-rule
walk began from zero. The account's login pace and login pause were on flash already (ovpn-logins.json / ovpn-acct.json, ov_ovpn); this
module keeps the rest the same way (the principles of the Auto product's power-cut work and of those two files):
- ONE flash file <conf>/walk-state.json {v, boot, t, wall?, ctl, hosts}: t = the uptime clock of the boot that wrote it, wall = the wall
  clock of that moment ONLY when the clock was synchronised (NTP), the rest = the persisted part of ctl.json + the host memory;
- what is kept = NEGATIVE evidence and the walk's place (TIMES / PLAIN below): failures per server and episode, strikes, blocks, cooling,
  the account check, the bridge, the held country, the budget clocks, the last good server per tunnel; never positive evidence that could
  look fresh after a boot (probe rings, background «alive», pending attempts: an attempt in flight died with the power);
- the clock (lesson T4/T5, ov_ovpn._base): the same boot = the times as they are; another boot = every time moves by -(t + off), where
  off = the power-off gap = (wall now - uptime now) - wall of the write, known ONLY when both clocks were synchronised; unknown = 0 (the
  write moment becomes the boot moment: a hold is never shorter than it was at the write, a tried server stays tried). When NTP comes
  later in this boot, reage() moves the restored values by the real gap once (a long power-off then ends the holds and the episode);
- validity: off >= MAX_AGE = nothing restored (VPN-OWN-334); off >= failed_memory = the episodes end (the tried set of an old outage
  means nothing), the holds age by the real gap; a short gap = the walk goes on where it stopped (VPN-OWN-333); a damaged / foreign file =
  safe defaults (empty memory, VPN-OWN-335), the file is kept in RAM for the report;
- the cadence (flash wear): a write only when the persisted part changed: an URGENT change (a new failure, the episode / bridge begins or
  ends, a host of the OpenVPN walk) at most every URGENT_GAP s, another change every SAVE_GAP s, entries that only expired every IDLE_GAP s;
  after HOUR_CAP writes within an hour one per CAP_GAP s (<= 72 an hour); nothing at all while nothing changes (a healthy day = 0 writes);
  a12-108 (stand -107 powercut_walk96 21:47, the golden rule across a power cut): a change that makes a server TRIED in the episode (a
  new / changed failed_at entry, an episode start walk_ep, a failure of an OpenVPN host = hosts/<tunnel>/soft) is kind 'fail': it keeps
  URGENT_GAP past HOUR_CAP (the storm guard of a busy hour held it up to CAP_GAP = 300 s, the cut came 6 s after the failure and the boot
  tried that host again); only FAIL_CAP writes within an hour put it on CAP_GAP too (<= FAIL_CAP + 3600 / CAP_GAP = 192 an hour);
- the WAN (ROADMAP 11, Nano a12-95): a failure seen while the WAN was down is no server failure - decide() never judges then; the ones
  marked within WAN_GRACE s BEFORE the WAN-down verdict (an attempt that was running when the WAN went) are withdrawn (VPN-OWN-337); the
  walk memory does not age while the WAN is down (freeze, at most FREEZE_MAX s per outage); after the WAN comes back, after a late tick
  and after a restore, an open episode is kept EP_KEEP s (ep_keep) while its member's failures count again (they start anew then).
     snapshot(st, hosts) change(old, new) gap(kind, writes, now) due(last, kind, writes, now) file(snap, boot, now, wall, synced)
     valid(saved) restore(saved, boot, now, wall, synced, cfg) reage(snap, rec, now, wall, cfg) freeze(raw, d) withdraw(st, t0, t1)
     keep_episodes(st, now) counts(snap, now, cfg)"""
import copy
import json

FILE = 'walk-state.json'  # <conf> (flash)
BAD = 'walk-state.bad.json'  # <ram>: a damaged flash copy kept for the report (VPN-OWN-335)
META = 'walk-meta.json'  # <ram>: the writer's memory in this boot {t, n, reage}
VERSION = 1
URGENT_GAP = 5  # s: a new failure / the episode or the bridge begins or ends
SAVE_GAP = 60  # s: another change of the persisted part (a strike count, the budget, the last good server)
IDLE_GAP = 900  # s: only entries that expired (the restore prunes them anyway)
HOUR_CAP = 60  # writes in the last hour; above it one write per CAP_GAP s (<= HOUR_CAP + 3600 / CAP_GAP = 72 per hour)
CAP_GAP = 300
FAIL_CAP = 180  # a12-108: writes in the last hour before even a 'fail' change (a server newly tried in the episode) waits CAP_GAP
MAX_AGE = 86400  # s: a file older than a day (by the synchronised clocks) restores nothing
EP_KEEP = 300  # s: an open episode survives while its member's failures count again (restore, WAN back, late tick)
WAN_GRACE = 10  # s before the WAN-down verdict: failures marked then are withdrawn (the attempt ran while the WAN went)
FREEZE_MAX = 3600  # s: the walk memory stops aging while the WAN is down, at most this long per outage
FAILED_MEMORY = 1800  # the default of ov_ctl failed_memory (cfg passes the live value)
# the time fields of the persisted ctl keys: 's' a time, 'm' {k: time}, 'm2' {k: {k2: time}}, 'm1' {k: [x, time]}, 'ml' {k: [time ...]},
# 'l' [time ...], 'l0' [[time, ...] ...], ('o', fields) an object with time fields, ('mo', fields) {k: object with time fields}
# a12-111 F7 (Fable stage 4, G9): ovdone {tid: the walk_ep of the episode whose walk end VPN-OWN-159 was said} - on flash with the
# episode it names and moved by the same clock shift (restore / reage / freeze), so the latch still equals its walk_ep after a power cut
# (before: lost with the RAM, 159 why=tried of a dead OpenVPN member was said a second time in the same episode). An old file without it
# restores as before (no latch: at most that one repeat); an ended episode drops its latch (_end_episodes)
TIMES = {'failed_at': 'm2', 'walk_ep': 'm', 'ovdone': 'm', 'ep_keep': 'm', 'blocked': 'm', 'cool': 'm', 'restarts': 'm', 'switch_fail': 'm',
         'strikes': 'm1', 'silent': 'm1', 'opt': 'ml', 'att': 'l', 'brh': 'l0', 'last_switch': 's', 'dead_since': 's', 'bridge_end': 's',
         'check': ('o', ('t', 'next')), 'bridge': ('o', ('since', 'up')), 'ret': ('o', ('back',)),
         'hold': ('mo', ('since', 'wd', 'out', 'away', 'hw')),
         'ttake': 'm', 'tvoid': 'm1'}  # a12-112 F3 / H1: the take on a check's answer and its void survive a power cut
PLAIN = ('good', 'again', 'run', 'prob', 'walk_done')  # no time inside
KEYS = tuple(sorted(TIMES)) + PLAIN
URGENT = ('failed_at', 'walk_ep', 'bridge', 'walk_done', 'ovdone', 'check', 'strikes', 'hosts', 'prov')
# a12-111 item 31 (G20): the provider state st['prov'] on flash - which tier carried (on, mode, pa = the main tier's carrier, up = the reserve
# members kept up, swap = its WireGuard down for its OpenVPN: Nano 098e1467 S3 / c517b95a S14 - after a boot with the reserve's OpenVPN
# carrying, its WireGuard is not brought up beside the old session), the latches of 561 / 566 / 573 (once per outage, F7), the return window,
# and the reserve tier's own walk memory (rwalk = the same persisted ctl keys of prov['rst']). Never 'dark' / 'ready' / the probes.
PROV_KEEP = ('on', 'mode', 'since', 'ep', 'said', 'said566', 'said573', 'pa', 'up', 'swap', 'manual')
PROV_TIMES = ('since', 'ep', 'said', 'said566', 'said573')
PROV_EP = ('ep', 'said', 'said566', 'said573')  # a12-111 (Nano D4): the times that name a walk episode (they move with walk_ep)


def _prov_walk(path):
    """A re-age leaf of the provider state that moves with the WAN freeze: its episode latches or the reserve tier's walk memory."""
    return len(path) >= 3 and path[1] == 'prov' and (path[2] in PROV_EP or (len(path) >= 5 and path[2] == 'rst' and path[3] in WALK))
URGENT_GONE = ('walk_ep', 'bridge')  # the end of an episode / of the bridge is written at once too
FAIL = ('failed_at', 'walk_ep', 'prov')  # a12-108 (a12-111: + the provider move / its latches / the reserve's walk): kind 'fail' (with hosts/<tunnel>/soft): what makes a server tried in the episode
WALK = ('failed_at', 'walk_ep', 'ovdone')  # what freezes while the WAN is down (a12-111 F7: the latch with the episode it names)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _empty(v):
    return v is None or v == {} or v == [] or v == ''


def _clean(v):
    """A deep copy without null values (the Lua twin has no null in a table: {'after': None} is {} there)."""
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items() if x is not None}
    if isinstance(v, list):
        return [_clean(x) for x in v]
    return v


def snapshot(st, hosts):
    """The persisted part of the controller state `st` and of the executor's host memory `hosts` ({member: {'soft', 'held'}}) -> {'ctl',
    'hosts'} (a deep copy; empty containers left out: the Lua writer cannot tell an empty list from an empty object)."""
    st = st if isinstance(st, dict) else {}
    ctl = {}
    for k in KEYS:
        v = _clean(st.get(k))
        if not _empty(v) and (isinstance(v, (dict, list, str)) or _num(v)):
            ctl[k] = v
    h = {}
    for tid in sorted(hosts if isinstance(hosts, dict) else {}):
        rec = hosts[tid]
        r = {k: copy.deepcopy(rec[k]) for k in ('soft', 'held') if isinstance(rec, dict) and isinstance(rec.get(k), dict) and rec[k]}
        if r and isinstance(tid, str):
            h[tid] = r
    pv = st.get('prov')
    if isinstance(pv, dict):
        part = prov_part(pv)
        if part:
            ctl['prov'] = part
    return {'ctl': ctl, 'hosts': h}


def prov_part(pv):
    """a12-111: the persisted part of st['prov'] (PROV_KEEP + ret {after, back} + rwalk = the reserve tier's persisted walk memory)."""
    out = {}
    for k in PROV_KEEP:
        v = _clean(pv.get(k))
        if not _empty(v) and (isinstance(v, (dict, list, str)) or _num(v) or v is True):
            out[k] = v
    ret = pv.get('ret') if isinstance(pv.get('ret'), dict) else {}
    r = {k: ret[k] for k in ('after', 'back') if _num(ret.get(k))}
    if r:
        out['ret'] = r
    rw = snapshot(pv.get('rst'), {})['ctl'] if isinstance(pv.get('rst'), dict) else {}
    if rw:
        out['rwalk'] = rw
    if out.get('on') == 'primary' and len(out) == 1:
        return {}
    return out


def prov_restore(ctl, long_off, now):
    """a12-111 (G20): the provider state of a restored snapshot on THIS boot: the LAN starts on the main provider (the reserve only after its
    verdicts - G11 then holds at once when its walk memory says «all tried»); a long power-off = nothing (a full walk anew). The marker
    'boot' {'was', 'exhausted'} makes ov_provctl say VPN-OWN-577 once."""
    pv = ctl.get('prov')
    if not isinstance(pv, dict):
        return
    if long_off:
        ctl.pop('prov')
        return
    rw = pv.pop('rwalk', None)
    was = pv.get('on') if pv.get('on') in ('primary', 'reserve') else 'primary'
    pv['boot'] = {'was': was, 'exhausted': _num(pv.get('said')) and pv.get('said') == pv.get('ep')}
    for k in ('on', 'mode', 'pa', 'manual'):
        pv.pop(k, None)
    if isinstance(rw, dict):
        if isinstance(rw.get('walk_ep'), dict) and rw['walk_ep']:
            rw['ep_keep'] = {tid: now + EP_KEEP for tid in sorted(rw['walk_ep'])}
        rw.pop('ep_ans', None)
        pv['rst'] = rw


def _flat(x, path, out):
    if isinstance(x, dict):
        for k in x:
            _flat(x[k], path + (str(k),), out)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            _flat(v, path + (str(i),), out)
    else:
        out['/'.join(path)] = x
    return out


def _top(p):
    parts = p.split('/')
    return parts[1] if parts[0] == 'ctl' and len(parts) > 1 else parts[0]


def _fail(p):
    """a12-108: a path whose new / changed value makes a server tried in its failure episode (the golden rule needs it on flash at once)."""
    parts = p.split('/')
    return _top(p) in FAIL or (parts[0] == 'hosts' and len(parts) > 2 and parts[2] == 'soft')


def change(old, new):
    """-> None (nothing to write) | 'fail' | 'urgent' | 'normal' | 'idle' (only entries gone). old None = nothing written in this boot yet.
    a12-108: 'fail' = an urgent change that makes a server tried in the episode (_fail) - the storm guard of gap() never defers it long."""
    if old is None:
        old = {'ctl': {}, 'hosts': {}}
    if old == new:
        return None
    lo, ln = _flat(old, (), {}), _flat(new, (), {})
    added = [p for p in ln if p not in lo or lo[p] != ln[p]]
    gone = [p for p in lo if p not in ln]
    if not added:
        if not gone:
            return None
        return 'urgent' if any(_top(p) in URGENT_GONE for p in gone) else 'idle'
    if any(_fail(p) for p in added):
        return 'fail'
    return 'urgent' if any(_top(p) in URGENT for p in added) else 'normal'


def gap(kind, writes, now):
    """The least gap s before a write of this kind; writes = the times of this boot's writes."""
    g = URGENT_GAP if kind in ('urgent', 'fail') else SAVE_GAP if kind == 'normal' else IDLE_GAP
    n = len([t for t in (writes or []) if _num(t) and 0 <= now - t < 3600])
    return max(g, CAP_GAP) if n >= (FAIL_CAP if kind == 'fail' else HOUR_CAP) else g


def due(last, kind, writes, now):
    """A change of `kind` is written now (last = the time of the last write or attempt in this boot, None = none yet)."""
    if kind is None:
        return False
    return last is None or now < last or now - last >= gap(kind, writes, now)


def used(st, now):
    """a12-97 (critic CRITIC-96-A A-02): {tid: s} the walk time already spent in each open failure episode at `now` - counted from the
    start the OpenVPN cap counts from (ov_ctl ovpn_capped: the episode start, or the member's last answer inside it, ep_ans). Written
    beside the snapshot (never compared by change(): it grows every second), so a power cut never counts its off-time into the cap."""
    st = st if isinstance(st, dict) else {}
    we = st.get('walk_ep') if isinstance(st.get('walk_ep'), dict) else {}
    ea = st.get('ep_ans') if isinstance(st.get('ep_ans'), dict) else {}
    out = {}
    for tid in sorted(we):
        t0 = we[tid]
        if not _num(t0) or not isinstance(tid, str):
            continue
        if _num(ea.get(tid)) and ea[tid] > t0:
            t0 = ea[tid]
        out[tid] = max(0, now - t0)
    return out


def file(snap, boot, now, wall, synced, spent=None, rec=None):
    """spent = used(st, now) (a12-97 A-02; empty / None = no field). rec = the pending re-age record of this boot (restore clock=unknown,
    NTP not yet; None = none).
    a12-98 (critic CRITIC-96-A A-04): a write BEFORE NTP has no wall - with a pending re-age the file keeps its anchor instead: 'reage' =
    {'w': the estimated wall of this write (rec['w'] = the wall of the restored write = the 0 of this boot's restored times, + now),
    'leaves': the restored values not re-aged yet}. A second power cut before NTP then still moves those values by the real gaps (both
    of them) once the clock is known (restore() or reage() of the next boot); before, the anchor was lost and the gaps never counted."""
    out = {'v': VERSION, 'boot': boot if isinstance(boot, str) else '', 't': now, 'ctl': snap['ctl'], 'hosts': snap['hosts']}
    if synced and _num(wall):
        out['wall'] = wall
    elif isinstance(rec, dict) and _num(rec.get('w')) and isinstance(rec.get('leaves'), list) and rec['leaves']:
        out['reage'] = {'w': rec['w'] + now, 'leaves': copy.deepcopy(rec['leaves'])}
    if isinstance(spent, dict) and spent:
        out['used'] = spent
    return out


def _anchor(saved):
    """a12-98 A-04: the 'reage' anchor of a file written before NTP -> {'w', 'leaves'} or None (a file with a wall needs none)."""
    a = saved.get('reage')
    if _num(saved.get('wall')) or not isinstance(a, dict) or not _num(a.get('w')) or not isinstance(a.get('leaves'), list):
        return None
    lv = [x for x in a['leaves'] if isinstance(x, list) and len(x) == 2 and isinstance(x[0], list) and x[0] and _num(x[1])]
    return {'w': a['w'], 'leaves': lv} if lv else None


def valid(saved):
    """-> '' (usable) | why it is not (damaged / version / fields)."""
    if saved is False:
        return 'damaged'
    if not isinstance(saved, dict):
        return 'type'
    if saved.get('v') != VERSION:
        return 'version'
    if not _num(saved.get('t')) or saved['t'] < 0 or not isinstance(saved.get('boot'), str):
        return 'clock'
    if not isinstance(saved.get('ctl'), dict) or not isinstance(saved.get('hosts', {}), dict):
        return 'fields'
    return ''


def _times(snap):
    """-> [(container, key, path)] of every time value of a snapshot (paths: list indexes from 0 in both twins)."""
    ctl = snap.get('ctl') if isinstance(snap.get('ctl'), dict) else {}
    out = _ctl_times(ctl, ['ctl'])
    pv = ctl.get('prov')
    if isinstance(pv, dict):  # a12-111: the provider state and the reserve tier's walk memory
        out += [(pv, f, ['ctl', 'prov', f]) for f in PROV_TIMES if _num(pv.get(f))]
        if isinstance(pv.get('ret'), dict) and _num(pv['ret'].get('back')):
            out.append((pv['ret'], 'back', ['ctl', 'prov', 'ret', 'back']))
        if isinstance(pv.get('rwalk'), dict):
            out += _ctl_times(pv['rwalk'], ['ctl', 'prov', 'rwalk'])
    return out + _host_times(snap)


def _ctl_times(ctl, pre):
    out = []
    for k in sorted(TIMES):
        kind, v = TIMES[k], ctl.get(k)
        if v is None:
            continue
        base = pre + [k]
        if kind == 's':
            if _num(v):
                out.append((ctl, k, base))
        elif not isinstance(v, (dict, list)):
            continue
        elif kind == 'm' and isinstance(v, dict):
            out += [(v, a, base + [a]) for a in sorted(v) if _num(v[a])]
        elif kind == 'm2' and isinstance(v, dict):
            for a in sorted(v):
                if isinstance(v[a], dict):
                    out += [(v[a], b, base + [a, b]) for b in sorted(v[a]) if _num(v[a][b])]
        elif kind == 'm1' and isinstance(v, dict):
            out += [(v[a], 1, base + [a, 1]) for a in sorted(v) if isinstance(v[a], list) and len(v[a]) >= 2 and _num(v[a][1])]
        elif kind == 'ml' and isinstance(v, dict):
            for a in sorted(v):
                if isinstance(v[a], list):
                    out += [(v[a], i, base + [a, i]) for i, x in enumerate(v[a]) if _num(x)]
        elif kind == 'l' and isinstance(v, list):
            out += [(v, i, base + [i]) for i, x in enumerate(v) if _num(x)]
        elif kind == 'l0' and isinstance(v, list):
            out += [(x, 0, base + [i, 0]) for i, x in enumerate(v) if isinstance(x, list) and x and _num(x[0])]
        elif isinstance(kind, tuple) and kind[0] == 'o' and isinstance(v, dict):
            out += [(v, f, base + [f]) for f in kind[1] if _num(v.get(f))]
        elif isinstance(kind, tuple) and kind[0] == 'mo' and isinstance(v, dict):
            for a in sorted(v):
                if isinstance(v[a], dict):
                    out += [(v[a], f, base + [a, f]) for f in kind[1] if _num(v[a].get(f))]
    return out


def _host_times(snap):
    out = []
    hosts = snap.get('hosts') if isinstance(snap.get('hosts'), dict) else {}
    for tid in sorted(hosts):
        rec = hosts[tid] if isinstance(hosts[tid], dict) else {}
        soft, held = rec.get('soft'), rec.get('held')
        if isinstance(soft, dict):
            out += [(soft[h], 1, ['hosts', tid, 'soft', h, 1]) for h in sorted(soft)
                    if isinstance(soft[h], list) and len(soft[h]) >= 2 and _num(soft[h][1])]
        if isinstance(held, dict):
            out += [(held, h, ['hosts', tid, 'held', h]) for h in sorted(held) if _num(held[h])]
    return out


def _fm(cfg):
    v = cfg.get('failed_memory') if isinstance(cfg, dict) else None
    return v if _num(v) and v > 0 else FAILED_MEMORY


def counts(snap, now, cfg=None):
    """{'episodes': open episodes, 'tried': servers failed within failed_memory, 'held': OpenVPN hosts held now, 'blocked': servers
    blocked now} of a (restored) snapshot - the fields of VPN-OWN-333."""
    ctl, fm = snap.get('ctl') or {}, _fm(cfg)
    fa = ctl.get('failed_at') if isinstance(ctl.get('failed_at'), dict) else {}
    tried = sum(1 for x in fa.values() if isinstance(x, dict) for v in x.values() if _num(v) and 0 <= now - v < fm)
    held = sum(1 for r in (snap.get('hosts') or {}).values() if isinstance(r, dict) and isinstance(r.get('held'), dict)
               for v in r['held'].values() if _num(v) and v > now)
    bl = ctl.get('blocked') if isinstance(ctl.get('blocked'), dict) else {}
    ep = ctl.get('walk_ep') if isinstance(ctl.get('walk_ep'), dict) else {}
    return {'episodes': len(ep), 'tried': tried, 'held': held, 'blocked': sum(1 for v in bl.values() if _num(v) and v > now)}


def _end_episodes(ctl, tids=None):
    """A long power-off: the episodes (of `tids`, None = all) are over - the tried set of an old outage means nothing."""
    for k in ('walk_ep', 'ep_keep', 'ovdone'):  # a12-111 F7: the latch of an ended episode goes with it
        x = ctl.get(k)
        if isinstance(x, dict):
            for tid in list(x):
                if tids is None or tid in tids:
                    x.pop(tid)
            if not x:
                ctl.pop(k)
    if tids is None or ctl.get('walk_done') in (tids or ()):
        ctl.pop('walk_done', None)


def restore(saved, boot, now, wall, synced, cfg=None):
    """The flash file -> (snapshot on THIS boot's clock | None, info). info: {'code': key | None, 'why', 'off' s | None, 'clock':
    'same-boot' | 'trusted' | 'unknown', 'reage': {'w', 'leaves'} | None (NTP later), counts...}."""
    if saved is None:
        return None, {'code': None}
    why = valid(saved)
    if why:
        return None, {'code': 'OWN-PERSIST-DAMAGED', 'why': why}
    fm = _fm(cfg)
    snap = {'ctl': copy.deepcopy(saved['ctl']), 'hosts': copy.deepcopy(saved.get('hosts') or {})}
    same = saved['boot'] == boot and boot != '' and saved['t'] <= now
    w = saved.get('wall') if _num(saved.get('wall')) else None
    if same:
        off, clock, delta = 0, 'same-boot', 0
    else:
        if synced and w is not None and _num(wall):
            off, clock = max(0, (wall - now) - w), 'trusted'
        else:
            off, clock = 0, 'unknown'
        if off >= MAX_AGE:
            return None, {'code': 'OWN-PERSIST-STALE', 'why': 'age', 'off': int(off), 'clock': clock}
        delta = -saved['t'] - off
    leaves = []
    for par, key, path in _times(snap):
        par[key] = par[key] + delta
        leaves.append([path, par[key]])
    anc = _anchor(saved)
    if anc is not None:  # a12-98 A-04: the restored values of an earlier boot that were never re-aged keep their anchor
        anc = {'w': anc['w'] - (saved['t'] + delta), 'leaves': [[x[0], x[1] + delta] for x in anc['leaves']]}
        # nanohigh (Nano A-hunt H26): the anchor's age is the age of the EARLIER boot's values, not of this file - in the same boot (a
        # daemon restarted after NTP, before its re-age wrote the wall) the file is fresh: the anchored values move by the real gap below
        # (reage: a long gap ends their episodes), this boot's own walk memory stays; another boot keeps the stale verdict (its write
        # time is unknown)
        if not same and synced and _num(wall) and max(0, (wall - now) - anc['w']) >= MAX_AGE:
            return None, {'code': 'OWN-PERSIST-STALE', 'why': 'age', 'off': int(max(0, (wall - now) - anc['w'])), 'clock': 'anchor'}
    ctl = snap['ctl']
    long_off = clock == 'trusted' and off >= fm
    prov_restore(ctl, long_off and not same, now)  # a12-111 (G20)
    for leaf in leaves:  # a12-111 (Nano D4): the reserve's walk memory lives in prov.rst from now on - its re-age leaves follow it
        if leaf[0][:3] == ['ctl', 'prov', 'rwalk']:
            leaf[0] = ['ctl', 'prov', 'rst'] + leaf[0][3:]
    if not same:
        ctl.pop('ep_keep', None)  # the old boot's keep means nothing on this clock
        if long_off:
            _end_episodes(ctl)
        elif isinstance(ctl.get('walk_ep'), dict) and ctl['walk_ep']:
            ctl['ep_keep'] = {tid: now + EP_KEEP for tid in sorted(ctl['walk_ep'])}
    # a12-97 (critic A-02): the OpenVPN cap counts only the walk time spent in the episode - its start on this clock is now - used (the
    # power-off and the time before the write are not walk time; a later re-age moves walk_ep, never this start)
    sp = saved.get('used') if isinstance(saved.get('used'), dict) else {}
    we = ctl.get('walk_ep') if isinstance(ctl.get('walk_ep'), dict) else {}
    ea = {tid: now - sp[tid] for tid in sorted(we) if _num(sp.get(tid)) and sp[tid] >= 0}
    ctl.pop('ep_ans', None)
    if ea:
        ctl['ep_ans'] = ea
    info = {'code': 'OWN-PERSIST-STALE' if long_off else 'OWN-PERSIST-RESTORED', 'why': 'off' if long_off else '',
            'off': int(off) if clock != 'unknown' else None, 'clock': clock,
            'reage': {'w': w, 'leaves': leaves} if clock == 'unknown' and w is not None and leaves else None}
    if anc is not None and info['reage'] is None:
        if synced and _num(wall):  # a12-98 A-04: the clock is known now - the anchored values move by the real gaps at once
            _, r = reage(snap, anc, now, wall, cfg)
            info.update({'clock': 'anchor', 'off': r['off']})
        else:
            info['reage'] = anc  # NTP later in this boot: walk_reage moves them (VPN-OWN-338), the next write keeps the anchor
    info.update(counts(snap, now, cfg))
    return snap, info


def _at(snap, path):
    """-> (container, key) of a path in snap, or (None, None)."""
    cur = snap
    for i, p in enumerate(path):
        last = i == len(path) - 1
        if isinstance(cur, dict) and isinstance(p, str) and p in cur:
            if last:
                return cur, p
            cur = cur[p]
        elif isinstance(cur, list) and _num(p) and 0 <= int(p) < len(cur):
            if last:
                return cur, int(p)
            cur = cur[int(p)]
        else:
            return None, None
    return None, None


def reage(snap, rec, now, wall, cfg=None):
    """NTP came after a restore with an unknown power-off gap: every restored value still unchanged moves by the real gap once; a gap >=
    failed_memory ends the restored episodes. -> (snap, {'off', 'n' values moved, 'long'}). snap = {'ctl': the live ctl state, 'hosts'}."""
    if not isinstance(rec, dict) or not _num(rec.get('w')) or not _num(wall):
        return snap, {'off': 0, 'n': 0, 'long': False}
    off = max(0, (wall - now) - rec['w'])
    n, eps = 0, []
    for leaf in rec.get('leaves') or []:
        if not (isinstance(leaf, list) and len(leaf) == 2 and isinstance(leaf[0], list) and _num(leaf[1])):
            continue
        par, key = _at(snap, leaf[0])
        if par is not None and _num(par[key]) and abs(par[key] - leaf[1]) < 0.01:
            par[key] = leaf[1] - off
            n += 1
            if len(leaf[0]) == 3 and leaf[0][:2] == ['ctl', 'walk_ep']:
                eps.append(leaf[0][2])
    long_off = off >= _fm(cfg)
    if long_off and eps and isinstance(snap.get('ctl'), dict):
        _end_episodes(snap['ctl'], eps)
    return snap, {'off': int(off), 'n': n, 'long': long_off}


def freeze(raw, d, rec=None):
    """The WAN is down: the walk memory (failed_at, walk_ep) of the raw ctl dict does not age - every time moves d s forward (in place).
    Nano n96persist X1: rec = a pending re-age record (restore clock=unknown, NTP not yet): its leaves of the walk memory that still hold
    their restored value move with them, so the re-age after the WAN + NTP still finds them and still subtracts the real power-off gap.
    a12-97 (critic A-03): its leaves of the OpenVPN host records (hosts/<tid>/soft|held) move d s too - the daemon moves every host
    record d s at the same moment (ov_main _walk_freeze_hosts), so a record still holding its restored value still matches its leaf and
    the holds age by the real power-off gap once NTP comes (VPN-OWN-338). a12-97 (A-02): the cap start of the episode (ep_ans) moves too."""
    if not (_num(d) and d > 0) or not isinstance(raw, dict):
        return raw
    for leaf in (rec.get('leaves') or []) if isinstance(rec, dict) else []:
        if isinstance(leaf, list) and len(leaf) == 2 and isinstance(leaf[0], list) and len(leaf[0]) >= 3 \
                and leaf[0][0] == 'ctl' and (leaf[0][1] in WALK or _prov_walk(leaf[0])) and _num(leaf[1]):
            par, key = _at({'ctl': raw}, leaf[0])
            if par is not None and _num(par[key]) and abs(par[key] - leaf[1]) < 0.01:
                leaf[1] = leaf[1] + d
        elif isinstance(leaf, list) and len(leaf) == 2 and isinstance(leaf[0], list) and len(leaf[0]) >= 4 \
                and leaf[0][0] == 'hosts' and leaf[0][2] in ('soft', 'held') and _num(leaf[1]):
            leaf[1] = leaf[1] + d
    ea = raw.get('ep_ans')
    if isinstance(ea, dict):
        for tid in ea:
            if _num(ea[tid]):
                ea[tid] += d
    pv = raw.get('prov') if isinstance(raw.get('prov'), dict) else None
    if pv is not None:  # a12-111 (Nano D4): the latches of the provider level compare with the walk episode - they move with it
        for k in PROV_EP:
            if _num(pv.get(k)):
                pv[k] += d
        if isinstance(pv.get('rst'), dict):
            freeze(pv['rst'], d)  # the reserve tier's own walk memory
    fa, we = raw.get('failed_at'), raw.get('walk_ep')
    od = raw.get('ovdone')  # a12-111 F7: the walk-end latch keeps naming its (moved) episode
    if isinstance(od, dict):
        for tid in od:
            if _num(od[tid]):
                od[tid] += d
    if isinstance(fa, dict):
        mu = raw.get('mute') if isinstance(raw.get('mute'), dict) else {}
        for tid in fa:
            if isinstance(fa[tid], dict):
                row = mu.get(tid) if isinstance(mu.get(tid), dict) else {}
                for sid in fa[tid]:
                    if _num(fa[tid][sid]):
                        if row.get(sid) == fa[tid][sid]:  # a13-148 (Codex 148 r3 #4): its silence mark moves with that very failure
                            row[sid] += d
                        fa[tid][sid] += d
    if isinstance(we, dict):
        for tid in we:
            if _num(we[tid]):
                we[tid] += d
    return raw


def withdraw(st, t0, t1):
    """The WAN-down verdict at t1: the failures marked in [t0, t1] were of the WAN, not of the servers - out of the walk memory, the
    strikes (a block they made goes), the silent seconds, the silent run and the account check begun then; an episode begun then is no
    episode. Nano -111 R5 (SPEC-FAILOVER G21: every mark of WAN_GRACE goes): the reserve tier's own walk memory prov.rst too (it moves
    with the WAN freeze the same way). -> (st, sorted server ids withdrawn) (st changed in place)."""
    st, sids = _withdraw_tier(st, t0, t1)
    pv = st.get('prov')
    if isinstance(pv, dict) and isinstance(pv.get('rst'), dict):
        _rs, rsids = _withdraw_tier(pv['rst'], t0, t1)
        sids = sorted(set(sids) | set(rsids))
    return st, sids


def _withdraw_tier(st, t0, t1):
    """withdraw on the ov_ctl state of one tier (the main one: st; the reserve: st['prov']['rst'])."""
    def inside(v):
        return _num(v) and t0 <= v <= t1
    sids = set()
    fa = st.get('failed_at') if isinstance(st.get('failed_at'), dict) else {}
    for tid in sorted(fa):
        x = fa[tid] if isinstance(fa[tid], dict) else {}
        for sid in sorted(x):
            if inside(x[sid]):
                x.pop(sid)
                sids.add(sid)
        if not x:
            fa.pop(tid)
    if 'failed_at' in st and not fa:
        st.pop('failed_at')
    sk = st.get('strikes') if isinstance(st.get('strikes'), dict) else {}
    for sid in sorted(sk):
        v = sk[sid]
        if isinstance(v, list) and len(v) == 2 and inside(v[1]):
            if _num(v[0]) and v[0] > 1:
                sk[sid] = [v[0] - 1, v[1]]
            else:
                sk.pop(sid)
                (st.get('prob') or {}).pop(sid, None)
            (st.get('blocked') or {}).pop(sid, None)
            sids.add(sid)
    sl = st.get('silent') if isinstance(st.get('silent'), dict) else {}
    for sid in sorted(sl):
        if isinstance(sl[sid], list) and len(sl[sid]) == 2 and inside(sl[sid][1]):
            sl.pop(sid)
            sids.add(sid)
    if isinstance(st.get('run'), list):
        st['run'] = [x for x in st['run'] if x not in sids]
    ck = st.get('check')
    if isinstance(ck, dict) and not ck.get('suspect') and inside(ck.get('t')):
        st['check'] = None
    we = st.get('walk_ep') if isinstance(st.get('walk_ep'), dict) else {}
    for tid in sorted(we):
        if inside(we[tid]):
            we.pop(tid)
            (st.get('ep_keep') or {}).pop(tid, None)
    if 'walk_ep' in st and not we:
        st.pop('walk_ep')
    if 'ep_keep' in st and not st['ep_keep']:
        st.pop('ep_keep')
    return st, sorted(sids)


def keep_episodes(st, now):
    """The failure counters started anew (WAN back, a late tick): every open episode is kept EP_KEEP s while they count again.
    Nano -111 R5 follow-up (SPEC-FAILOVER G13: the reserve has its own episode and walk memory; G21): the reserve tier's open episodes
    in prov.rst too - the same keep a restore gives them (prov_restore)."""
    _keep_tier(st, now)
    pv = st.get('prov')
    if isinstance(pv, dict) and isinstance(pv.get('rst'), dict):
        _keep_tier(pv['rst'], now)
    return st


def _keep_tier(st, now):
    """keep_episodes on the ov_ctl state of one tier (the main one: st; the reserve: st['prov']['rst'])."""
    we = st.get('walk_ep') if isinstance(st.get('walk_ep'), dict) else {}
    if we:
        ek = st.get('ep_keep') if isinstance(st.get('ep_keep'), dict) else {}
        for tid in sorted(we):
            ek[tid] = max(ek.get(tid) if _num(ek.get(tid)) else now, now + EP_KEEP)
        st['ep_keep'] = ek
    return st


def dumps(x):
    """A stable text of a value (the tests compare the twins by it)."""
    return json.dumps(x, sort_keys=True, separators=(',', ':'))
