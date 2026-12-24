# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-82: the STOPWATCH of the transitions (pure; it only observes, never decides). Lua twin: lua/ov_trans.lua
(shared cases tests/test_ov_trans.py). Owner 26.11.2026: «собрать статистику, сколько по факту занимает времени все переходы по
золотому правилу; уменьшать время переходов не надо» - real failures are rare (about one a day), so the product collects the
numbers by itself: one journal line per finished transition (VPN-OWN-203) and a small summary that survives a reboot.

A TRANSITION of a channel (the pair or a lane) STARTS when the server/tunnel that carries the channel is judged failed - the first
dead verdict of its carrier (VPN-OWN-054 / 062 / 092: ov_ctl.decide dead_now, logged by ov_main) - or, without a verdict, at the
first change the controller or the owner starts on the carrier (VPN-OWN-012 / 074 / 065 on the carrying tunnel; leave=true = the
owner took the server away, a12-81). The start time is the tick's clock (`now`: the moment the probes were judged).
It ENDS when the channel carries traffic on the new server/tunnel and the first probe through it answered:
  server-change    the carrier's probe answered on another server of the same tunnel (observe(), the tick's probes)
  recovered        the carrier's probe answered on the SAME server (a restart, or it came back by itself)
  protocol-change  VPN-OWN-034 phase=COMMITTED (the channel moved to another tunnel; the switch is made only to a member whose probe
                   answered in that tick) - or observe() sees another carrier answer
  bridge-start     VPN-OWN-175 phase=COMMITTED (the LAN goes through the live member of the other protocol at once). The transition
                   goes on BEHIND the bridge (bridge=1): the walk of the failed channel's servers ...
  bridge-back      ... ends with VPN-OWN-034 COMMITTED back to the failed tunnel (a live server found): from the verdict to that commit
  bridge-end       ... or with VPN-OWN-159 bridge=end (no server of the walked channel answered): from the verdict to the walk end
  walk-exhausted   VPN-OWN-159 without the bridge and no switch in the same tick (nothing alive): from the verdict to the walk end.
                   The outage goes on; its later end is one more record (again=1) measured from the walk end
  return-primary   VPN-OWN-063 (the pair) / the lane's way home phase=COMMITTED (the controller's own decision, judged at `now`):
                   from the decision to the commit
A period without the WAN (VPN-OWN-060 .. 061, or ctl.json wan='down' at a tick) is not a transition: the stopwatch pauses and
the record says wan=1 (only for a WAN window inside the record's own [start, end] - a12-110). tried = the server attempts on the channel's tunnels in between («сколько серверов попробовано»), each counted
once: a WireGuard attempt is a VPN-OWN-012 / 074 line (no 'to') of the failed tunnel or of a member of the channel that carries no other
channel - a synchronous change and an asynchronous one (async=true: the next server is put on, the next probe judges it) alike;
an OpenVPN attempt is a VPN-OWN-290 line of the failed tunnel itself (one per host attempt of the executor). 30.11
(a12-110, stand -109: a golden walk of v1 made 3 host attempts, 203 said tried=2): the 012 of an OpenVPN tunnel (field ovpn=true, or
the tunnel's proto 'ovpn') is the controller's ask (live=pending / wait / the result), never an attempt of its own - it is not counted,
so one attempt is never counted twice. A 290 counts only while the transition is open (the verdict opens it before the walk) and
only for a WALKED member - the failed tunnel of the transition (also behind the bridge), and after its walk ended (VPN-OWN-159) the
channel's other members the walk goes on with (the other protocol); a background / warm attempt of a member not walked (the pair's
spare OpenVPN member during the WireGuard walk, a lane's other member) never counts (critic -110 A).
Owner decision 30.11 ~15:20: tried = ALL real attempts of the episode («сколько серверов модуль реально попробовал, пока не нашёл
рабочий») - the WireGuard ones and the OpenVPN host attempts together, split in tried_wg / tried_ovpn; the continuation after
walk-exhausted (again=1) carries the attempts before it (its tried is the whole episode so far).
a12-111 probeguard (owner 01.12, design ovprobe DESIGN §3): probed = how many DISTINCT OpenVPN hosts of a walked
member the pre-auth probe skipped in the episode without a login (VPN-OWN-665 OWN-OVPN-PROBE-SKIP lines, by their server id; the same
walked-member rule as the 290 lines) - the logins the probe saved. A probe is never an attempt: tried / tried_wg / tried_ovpn stay the real
attempts only. The field is present only when > 0 (the record, the summary key 'p', the 203 line): with the probe off nothing changes.
The clock is the module's monotonic uptime; the wall time is only stored for the display (add()).
A daemon restart loses the open transitions (RAM of the process): a channel that does not answer (or is bridged) at the first
tick after the start is TAINTED - nothing is opened for it until its carrier answered once, so a transition begun before the
restart is dropped, never recorded with a bogus duration.

API: new() observe(s, now, view) -> [rec]   feed(s, now, t, code, fields) -> [rec]   (t = the clock of the journal line)
     view = {'wan': 'up'|'down', 'bridge': tunnel id | None, 'channels': {ch: {'carrier', 'members', 'ok'}},
             'tunnels': {tid: {'server', 'proto'}}}
     rec = {'kind', 'channel', 'from', 'from_server', 'from_proto', 'to', 'to_server', 'to_proto', 'ds' (tenths of a second),
            'tried', 'bridge', 'wan', 'leave', 'again'}
     summary: summary_new() summary_clean(x) add(sm, rec, wall) flash_due(last, now, dirty) rows(sm) fields(rec)"""
import math

import ov_codes

KINDS = ('server-change', 'protocol-change', 'bridge-start', 'bridge-back', 'bridge-end', 'return-primary', 'walk-exhausted',
         'recovered', 'provider-failover', 'provider-bridge', 'provider-return', 'provider-return-dark')  # a12-111 item 31: + the provider level
KEEP = 50  # the last records in the summary
DAY_KEEP = 600  # a13-149: the short rows of the last 24 h (every transition of a day, not only the last KEEP)
SHOW = 10  # the last records in the status
FLASH_EVERY = 600  # s: the flash copy is written at most once per finished transition and at most once per 10 minutes
SCHEMA = 1
DEAD = ('OWN-PROBE-FAIL', 'OWN-HANDSHAKE-NO-TRAFFIC', 'OWN-TX-NO-RX')
TRY = ('OWN-SERVER-CHANGE', 'OWN-LANE-OTHER-COUNTRY')
HOST_TRY = 'OWN-OVPN-HOST-TRY'  # 30.11 (a12-110): one OpenVPN host attempt (VPN-OWN-290) = one tried
PROBE_SKIP = 'OWN-OVPN-PROBE-SKIP'  # a12-111 probeguard: a host skipped by the pre-auth probe (VPN-OWN-665) = one probed, never a tried
START = TRY + ('OWN-TUNNEL-RESTART',)
INT_MAX = 2147483647  # Lua LNUM int32


def C(key):
    return ov_codes.code(key)


def _codes(keys):
    return [C(k) for k in keys]


def new():
    return {'open': {}, 'chans': {}, 'tun': {}, 'wan': None, 'seen': False}


def _str(v):
    return v if isinstance(v, str) and v != '' else None


def _f(fields):
    out = {}
    for p in fields or ():
        if isinstance(p, (list, tuple)) and len(p) >= 1 and isinstance(p[0], str):
            out[p[0]] = p[1] if len(p) > 1 else None
    return out


def _tun(s, tid):
    x = s['tun'].get(tid) if tid is not None else None
    return x if isinstance(x, dict) else {}


def _open(s, now, tid, leave):
    o = {'t0': now, 'from': tid, 'fs': _tun(s, tid).get('server'), 'fp': _tun(s, tid).get('proto'), 'tried': 0, 'wg': 0, 'ov': 0, 'wd': 0,
         'bridge': 0, 'wins': [], 'leave': 1 if leave else 0, 'phase': 'fail', 'walk': None, 'again': 0}
    if s['wan'] is not None:
        o['wins'].append([now, None])
    return o


def _close(s, o, ch, kind, end, to):
    """30.11 (a12-110, mutation test of -110): the WAN windows of the transition ([down, back | None]) count only where they overlap
    [t0, end] - a walk-exhausted record ends at the walk end, a WAN outage after it is neither its pause nor its wan=1."""
    pause, wan = 0, 0
    for a, b in o['wins']:
        lo, hi = max(a, o['t0']), end if b is None else min(b, end)
        if hi > lo:
            pause += hi - lo
        if a < end or a == o['t0']:
            wan = 1
    sec = end - o['t0'] - pause
    ds = int(math.floor(sec * 10 + 0.5)) if sec > 0 else 0
    r = {'kind': kind, 'channel': ch, 'from': o['from'], 'from_server': o['fs'], 'from_proto': o['fp'], 'to': to,
         'to_server': _tun(s, to).get('server'), 'to_proto': _tun(s, to).get('proto'), 'ds': min(ds, INT_MAX),
         'tried': o['tried'], 'tried_wg': o['wg'], 'tried_ovpn': o['ov'], 'bridge': o['bridge'], 'wan': wan, 'leave': o['leave'],
         'again': o['again']}
    if o.get('pb'):
        r['probed'] = len(o['pb'])  # a12-111 probeguard: only when the probe skipped a host
    return r


def _wan(s, t, down):
    if down and s['wan'] is None:
        s['wan'] = t
        for ch in sorted(s['open']):
            s['open'][ch]['wins'].append([t, None])
    elif not down and s['wan'] is not None:
        s['wan'] = None
        for ch in sorted(s['open']):
            w = s['open'][ch]['wins']
            if w and w[-1][1] is None:
                w[-1][1] = max(t, w[-1][0])


def observe(s, now, view):
    """One tick, AFTER the probes and BEFORE decide: the carriers, their servers and whether the probe through each carrier
    answered. -> the transitions that ended now."""
    recs = []
    view = view if isinstance(view, dict) else {}
    s['seen'] = True
    tun = view.get('tunnels') if isinstance(view.get('tunnels'), dict) else {}
    s['tun'] = dict(tun)
    if view.get('wan') in ('up', 'down'):
        _wan(s, now, view['wan'] == 'down')
    br = _str(view.get('bridge'))
    chans = view.get('channels') if isinstance(view.get('channels'), dict) else {}
    seen = {}
    for ch in sorted(chans):
        v = chans[ch]
        if not isinstance(v, dict) or _str(v.get('carrier')) is None:
            continue
        members = [m for m in (v.get('members') or []) if isinstance(m, str)] if isinstance(v.get('members'), list) else []
        ok = v.get('ok') is True
        bridged = br is not None and br in members
        prev = s['chans'].get(ch)
        if prev is None:
            taint = not ok or bridged  # the first tick of this run / a channel that appeared: its history is unknown
        else:
            taint = prev['taint'] and not (ok and not bridged)
        s['chans'][ch] = {'carrier': v['carrier'], 'members': members, 'taint': taint}
        seen[ch] = True
        o = s['open'].get(ch)
        if o is None:
            continue
        if o['phase'] == 'fail' and o['walk'] is not None and not ok:
            r = _close(s, o, ch, 'walk-exhausted', o['walk'], o['from'])
            r['to_server'] = None  # a12-110 golden3 X7: no switch happened - the tunnel's current server (the last tried) is no «to»
            recs.append(r)
            n = _open(s, o['walk'], o['from'], o['leave'])
            n['again'] = 1
            n['fs'], n['fp'] = o['fs'], o['fp']
            n['tried'], n['wg'], n['ov'], n['wd'] = o['tried'], o['wg'], o['ov'], 1  # owner 30.11: the whole episode (a12-110)
            if o.get('pb'):
                n['pb'] = list(o['pb'])  # a12-111 probeguard: the whole episode too (the key only once the probe skipped a host)
            if s['wan'] is not None:
                n['wins'] = [[max(o['walk'], s['wan']), None]]
            s['open'][ch] = n
            continue
        if not ok:
            continue
        if o['phase'] == 'fail':
            if v['carrier'] != o['from']:
                kind = 'protocol-change'
            elif _tun(s, v['carrier']).get('server') != o['fs']:
                kind = 'server-change'
            else:
                kind = 'recovered'
            recs.append(_close(s, o, ch, kind, now, v['carrier']))
            del s['open'][ch]
        elif o['phase'] == 'bridge' and v['carrier'] == o['from']:
            recs.append(_close(s, o, ch, 'bridge-back', now, v['carrier']))
            del s['open'][ch]
    for ch in list(s['chans']):
        if ch not in seen:
            del s['chans'][ch]
    for ch in list(s['open']):
        if ch not in seen:
            del s['open'][ch]
    return recs


def _owner(s, ch, tid):
    """An attempt on tunnel `tid` counts for the open transition of channel `ch`: its failed tunnel, or a member of the channel
    that is not the carrier of another channel without a transition."""
    o = s['open'][ch]
    if tid == o['from']:
        return True
    c = s['chans'].get(ch)
    if c is None or tid not in c['members']:
        return False
    return not any(k != ch and x['carrier'] == tid and k not in s['open'] for k, x in s['chans'].items())


def _ovpn(s, tid, f):
    """30.11 (a12-110): a line about an OpenVPN tunnel - its attempts are counted by their VPN-OWN-290 lines, never by the 012."""
    return f.get('ovpn') is True or _tun(s, tid).get('proto') == 'ovpn'


def feed(s, now, t, code, fields):
    """One journal line of the module (the code first, named fields). -> the transitions that ended now."""
    recs = []
    if code not in ov_codes.CODES:
        return recs
    f = _f(fields)
    tid = _str(f.get('tunnel'))
    if code in _codes(DEAD) and tid is not None:
        for ch in sorted(s['chans']):
            c = s['chans'][ch]
            if c['carrier'] == tid and ch not in s['open'] and not c['taint']:
                s['open'][ch] = _open(s, now, tid, False)
        return recs
    if code in _codes(START) and tid is not None and _str(f.get('to')) is None:
        for ch in sorted(s['chans']):
            c = s['chans'][ch]
            if c['carrier'] == tid and ch not in s['open'] and not c['taint']:
                s['open'][ch] = _open(s, now, tid, f.get('leave') is True)
        if code in _codes(TRY) and not _ovpn(s, tid, f) and f.get('probe') is not True:  # a12-111 F5: a bridge probe is no tried
            for ch in sorted(s['open']):
                if _owner(s, ch, tid):
                    s['open'][ch]['tried'] += 1
                    s['open'][ch]['wg'] += 1
        return recs
    if code == C(HOST_TRY) and tid is not None:  # 30.11 (a12-110): the attempt of the OpenVPN executor itself
        for ch in sorted(s['open']):
            o = s['open'][ch]
            # critic -110 A: only a walked member - the failed one, or after its walk (159) the member the walk goes on with
            if o['from'] == tid or (o['wd'] and _owner(s, ch, tid)):
                o['tried'] += 1
                o['ov'] += 1
        return recs
    if code == ov_codes.BY_KEY.get(PROBE_SKIP) and tid is not None:
        # a12-111 probeguard: a host the pre-auth probe skipped without a login - counted once per host (its module id) for the walked member
        h = _str(f.get('server'))
        for ch in sorted(s['open']):
            o = s['open'][ch]
            if o['from'] == tid or (o['wd'] and _owner(s, ch, tid)):
                pb = o.setdefault('pb', [])
                k = h if h is not None else '#%d' % len(pb)
                if k not in pb:
                    pb.append(k)
        return recs
    if code in (C('OWN-CHANNEL-SWITCH'), C('OWN-BRIDGE'), C('OWN-ONLINE-MOVE'), C('OWN-RETURN-PRIMARY'), C('OWN-LANE-HOME')):
        to, frm = _str(f.get('to')), _str(f.get('from'))
        if f.get('phase') != 'COMMITTED' or to is None:
            return recs
        ch = _str(f.get('channel'))
        if ch is None:
            ch = next((k for k in sorted(s['chans']) if s['chans'][k]['carrier'] == frm), None)
        c = s['chans'].get(ch) if ch is not None else None
        if c is None:
            return recs
        frm = frm or c['carrier']
        o = s['open'].get(ch)
        if code in (C('OWN-RETURN-PRIMARY'), C('OWN-LANE-HOME')) and o is None:
            if not c['taint']:
                recs.append(_close(s, _open(s, now, frm, False), ch, 'return-primary', t, to))
        elif code in (C('OWN-BRIDGE'), C('OWN-ONLINE-MOVE')):  # a13-137 F11: 712 = the bridge start with the bridge off
            if o is None and not c['taint']:
                o = _open(s, now, frm, f.get('leave') is True)
                s['open'][ch] = o
            if o is not None and o['phase'] == 'fail':
                o['phase'], o['bridge'], o['walk'] = 'bridge', 1, None
                recs.append(_close(s, o, ch, 'bridge-start', t, to))
        else:
            if o is not None:
                kind = 'bridge-back' if o['phase'] == 'bridge' and to == o['from'] else 'protocol-change'
                recs.append(_close(s, o, ch, kind, t, to))
                del s['open'][ch]
            elif not c['taint']:
                recs.append(_close(s, _open(s, now, frm, f.get('leave') is True), ch, 'protocol-change', t, to))
        c['carrier'] = to
        return recs
    if code in (C('OWN-PROVIDER-FAILOVER'), C('OWN-PROVIDER-BRIDGE'), C('OWN-PROVIDER-RETURN'), C('OWN-PROVIDER-RETURN-FLAP'),
                C('OWN-PROVIDER-FAILOVER-OFF')):  # Fable P5: + 570 (the carrier follows the release)
        # a12-111 item 31 (spec 4, Nano 098e1467 S8): the provider level. provider-failover = from the main carrier's first verdict to the
        # route on the reserve (560 COMMITTED; the whole main walk is in it); after the reserve's bridge (562 = provider-bridge, the dark
        # time like bridge-start) the bridge's end 560 why=from-bridge closes it as b=1 (no «без интернета»: the LAN flowed through the
        # reserve); provider-return = from the decision to the commit (563 / 564), never «без интернета»
        to, frm = _str(f.get('to')), _str(f.get('from'))
        ch = _str(f.get('channel'))
        if ch is None:
            ch = next((k for k in sorted(s['chans']) if s['chans'][k]['carrier'] in (frm, to)), None)
        c = s['chans'].get(ch) if ch is not None else None
        if c is None:
            return recs
        to = to or c['carrier']
        o = s['open'].get(ch)
        if code == C('OWN-PROVIDER-FAILOVER') and f.get('why') == 'from-bridge':
            if o is not None and o['phase'] == 'bridge':
                recs.append(_close(s, o, ch, 'provider-failover', t, to))
                del s['open'][ch]
            return recs
        if f.get('phase') != 'COMMITTED':
            return recs
        frm = frm or c['carrier']
        if code == C('OWN-PROVIDER-BRIDGE'):
            if o is None and not c['taint']:
                o = _open(s, now, frm, False)
                s['open'][ch] = o
            if o is not None and o['phase'] == 'fail':
                o['phase'], o['bridge'], o['walk'] = 'bridge', 1, None
                recs.append(_close(s, o, ch, 'provider-bridge', t, to))
        elif code in (C('OWN-PROVIDER-FAILOVER'), C('OWN-PROVIDER-RETURN-FLAP')):  # Fable P5: 564 is a move TO the reserve in the dark
            if o is not None:
                recs.append(_close(s, o, ch, 'provider-failover', t, to))
                del s['open'][ch]
            elif not c['taint']:
                recs.append(_close(s, _open(s, now, frm, False), ch, 'provider-failover', t, to))
        else:
            if o is not None and o['phase'] == 'fail':  # Fable P5: the reserve died - its dark time until the main one took the LAN
                recs.append(_close(s, o, ch, 'provider-return-dark', t, to))
                del s['open'][ch]
            else:
                if o is not None:
                    del s['open'][ch]
                if not c['taint']:
                    r = _close(s, _open(s, now, frm, False), ch, 'provider-return', t, to)
                    r['bridge'] = 1 if o is not None and o['phase'] == 'bridge' else 0
                    recs.append(r)
        c['carrier'] = to
        return recs
    if code == C('OWN-WALK-DONE') and tid is not None:
        for ch in sorted(s['open']):
            o = s['open'][ch]
            if o['from'] != tid:
                continue
            if f.get('bridge') == 'end' and o['phase'] == 'bridge':
                c = s['chans'].get(ch) or {}
                recs.append(_close(s, o, ch, 'bridge-end', t, c.get('carrier')))
                del s['open'][ch]
            elif o['phase'] == 'fail':
                o['wd'] = 1  # a12-110: the walk goes on with the channel's other members (their attempts count)
                if not o['again'] and o['walk'] is None:
                    o['walk'] = t
        return recs
    if code == C('OWN-WAN-DOWN'):
        _wan(s, t, True)
    elif code == C('OWN-WAN-BACK'):
        _wan(s, t, False)
    return recs


# the summary (flash copy <conf>/transitions.json, RAM copy <ram>/transitions.json) --------------------------------------------
def summary_new():
    return {'v': SCHEMA, 'kinds': {}, 'recent': [], 'd': []}


def _id(v):
    """An id / proto as stored: at most 32 safe characters (ids of the module: tunnels, servers, channels - never an address)."""
    if not isinstance(v, str) or v == '':
        return None
    # a12-110 (mutation test): per BYTE of the UTF-8 text, like the Lua twin (a non-ASCII character = one '_' per byte)
    out = ''.join(chr(c) if (97 <= c <= 122 or 65 <= c <= 90 or 48 <= c <= 57 or chr(c) in '_.:-') else '_' for c in v.encode('utf-8'))
    return out[:32]


def _n(v):
    """A whole number 0..INT_MAX -> the int (an integral float too: Lua cannot tell 2.0 from 2), else None (never a boolean)."""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= INT_MAX else None


def _rec(x):
    if not isinstance(x, dict) or x.get('k') not in KINDS or _n(x.get('ds')) is None:
        return None
    r = {'k': x['k'], 'ds': _n(x['ds'])}
    for key in ('ch', 'f', 'fs', 'fp', 't', 'ts', 'tp'):
        v = _id(x.get(key))
        if v is not None:
            r[key] = v
    for key in ('n', 'nw', 'no', 'w', 'p'):  # a12-110: + tried_wg / tried_ovpn; a12-111 probeguard: + probed
        if _n(x.get(key)) is not None:
            r[key] = _n(x[key])
    for key in ('b', 'wan', 'lv', 'ag'):
        if x.get(key) == 1 and not isinstance(x.get(key), bool):  # a12-110: true is no 1 (the Lua twin)
            r[key] = 1
    return r


def summary_clean(x):
    """A read summary (Python or Lua wrote it: an empty list may be {}) -> a valid, bounded summary; anything damaged = empty."""
    sm = summary_new()
    if not isinstance(x, dict) or x.get('v') != SCHEMA:
        return sm
    kinds = x.get('kinds') if isinstance(x.get('kinds'), dict) else {}
    for k in KINDS:
        e = kinds.get(k)
        if not isinstance(e, dict) or not _n(e.get('n')):
            continue
        y = {'n': _n(e['n']), 'sum': _n(e.get('sum')) or 0, 'max': _n(e.get('max')) or 0, 'last': _n(e.get('last')) or 0}
        if _n(e.get('lw')) is not None:
            y['lw'] = _n(e['lw'])
        sm['kinds'][k] = y
    rec = x.get('recent') if isinstance(x.get('recent'), list) else []
    sm['recent'] = [r for r in (_rec(z) for z in rec) if r is not None][-KEEP:]
    if _n(x.get('since')) is not None:  # a13-125: the wall time of the owner's «Сбросить»
        sm['since'] = _n(x['since'])
    if x.get('d') == {}:
        x = dict(x, d=[])  # the Lua twin's empty list
    if isinstance(x.get('d'), list):
        sm['d'] = [r[:5] for r in x['d'] if isinstance(r, list) and len(r) == 5 and _n(r[0]) is not None and r[1] in KINDS
                   and _n(r[2]) is not None and r[3] in (0, 1) and isinstance(r[4], str)][-DAY_KEEP:]
        if _n(x.get('dp')) is not None:
            sm['dp'] = _n(x['dp'])
    else:
        _day_rows(sm)
    return sm


def _day_rows(sm):
    """a summary written before a13-149: its last KEEP records are all that is known of the day (in place)"""
    old = [r for r in sm['recent'] if 'w' in r]
    sm['d'] = [_drow(r) for r in old]
    if len(sm['recent']) >= KEEP:
        sm['dp'] = old[0]['w'] if old else INT_MAX


def _drow(r):
    """a record -> its short row [wall, kind, ds, counts as «without internet», channel]"""
    return [r['w'], r['k'], r['ds'], 1 if gap_of(r) else 0, r.get('ch') or '']


def add(sm, rec, wall):
    """One finished transition into the summary (in place) -> sm. wall = the wall clock for the display (or None)."""
    k = rec['kind']
    if k not in KINDS:
        return sm
    ds = min(max(0, int(rec['ds'])), INT_MAX)
    w = wall if isinstance(wall, int) and not isinstance(wall, bool) and 0 <= wall <= INT_MAX else None
    e = sm['kinds'].get(k) or {'n': 0, 'sum': 0, 'max': 0, 'last': 0}
    e['n'] = min(e['n'] + 1, INT_MAX)
    e['sum'] = min(e['sum'] + ds, INT_MAX)
    e['max'] = max(e['max'], ds)
    e['last'] = ds
    if w is not None:
        e['lw'] = w
    else:
        e.pop('lw', None)
    sm['kinds'][k] = e
    r = _rec({'k': k, 'ds': ds, 'ch': rec.get('channel'), 'f': rec.get('from'), 'fs': rec.get('from_server'),
              'fp': rec.get('from_proto'), 't': rec.get('to'), 'ts': rec.get('to_server'), 'tp': rec.get('to_proto'),
              'n': rec.get('tried'), 'nw': rec.get('tried_wg'), 'no': rec.get('tried_ovpn'), 'p': rec.get('probed'), 'w': w, 'b': rec.get('bridge'), 'wan': rec.get('wan'), 'lv': rec.get('leave'),
              'ag': rec.get('again')})
    sm['recent'] = (sm['recent'] + [r])[-KEEP:]
    if w is not None and sm.get('dp') == INT_MAX:
        sm['dp'] = w  # a13-149 (Codex r6 #19): the older records had no time - the day is whole again 24 h from now
    if w is not None:
        d = [x for x in sm.get('d') or [] if x[0] > w - DAY] + [_drow(r)]
        if len(d) > DAY_KEEP:
            d = d[-DAY_KEEP:]
            sm['dp'] = d[0][0]
        sm['d'] = d
    return sm


def flash_due(last, now, dirty):
    """The flash copy is written when something new is in RAM and the last write is FLASH_EVERY s ago (or never in this run)."""
    return bool(dirty) and (last is None or now - last >= FLASH_EVERY or now < last)


DAY = 86400
STAY = ('walk-exhausted', 'recovered', 'bridge-end')  # a13-153: + the end of a bridge (the LAN stayed where it was)  # a13-149 (Codex r6 #7): records of an outage in which the carrier did not change - no switch
NO_GAP = ('bridge-back', 'return-primary', 'provider-return')  # a12-111: + provider-return  # the traffic flowed during these (the page's «без интернета» never counts them)


def gap_of(r):
    """Does record `r` count in «без интернета»? Not a bridge record (the traffic flowed through the bridge) - except a12-110 golden3 X5:
    the bridge-start itself, whose ds is the DARK time from the verdict to the bridge (VPN-OWN-175); never a way back / a return."""
    return (r.get('b') != 1 or r['k'] in ('bridge-start', 'provider-bridge')) and r['k'] not in NO_GAP  # a12-111: + provider-bridge


def _moved(r):
    """a day's row [t, kind, ds, gap, channel]: did the LAN move? The bridge onto the reserve provider that became its carrier (a
    provider-failover without a gap) moved with its provider-bridge already (a13-153: one failure was counted as two switches)"""
    return r[1] not in STAY and not (r[1] == 'provider-failover' and r[3] != 1)


def day(sm, now, pair=None):
    """E82-08 (review -82): «За 24 часа» -> {'n', 'sum_ds', 'gap_ds', 'max_ds', 'partial', 'lanes', 'kinds'}: the transitions with a wall time
    younger than DAY s; max = the longest of them (a13-137 core state); gap = their time without internet (not a bridge, not a way back).
    a13-149 (owner 22.12 «всю статистику верно»): from the rows of the WHOLE day (sm['d']; it was the last KEEP records: «>= 50» on a busy
    day), of the pair channel `pair` alone - the lanes' ones are counted apart ('lanes'; None = every channel); kinds = the day per kind;
    n / sum / max = the real switches (never STAY); kinds = every record, the same rounding as everywhere;
    partial = rows of this day were dropped (more than DAY_KEEP, or the first day after the update)."""
    if 'd' not in sm:
        sm = dict(sm)
        _day_rows(sm)
    rec = [r for r in sm['d'] if 0 <= now - r[0] < DAY]
    mine = [r for r in rec if pair is None or r[4] in ('', pair)]
    own = [r for r in mine if _moved(r)]
    kinds = []
    for k in KINDS:
        x = [r[2] for r in mine if r[1] == k]
        if x:
            kinds.append({'kind': k, 'n': len(x), 'avg_ds': (2 * sum(x) + len(x)) // (2 * len(x)), 'max_ds': max(x)})
    return {'n': len(own), 'sum_ds': min(sum(r[2] for r in own), INT_MAX), 'gap_ds': min(sum(r[2] for r in mine if r[3] == 1), INT_MAX),
            'max_ds': max([r[2] for r in own] or [0]), 'partial': sm.get('dp') is not None and now - sm['dp'] < DAY,
            'lanes': sum(1 for r in rec if pair is not None and r[4] not in ('', pair) and _moved(r)), 'kinds': kinds}


def rows(sm, now=None, pair=None):
    """-> the status: {'kinds': [{'kind', 'n', 'avg_ds', 'max_ds', 'last_ds', 'last_wall'?}] (KINDS order, only seen kinds),
    'recent': the last SHOW records, newest first, 'total': n, 'day' (E82-08, when the wall clock `now` is given): see day}."""
    out, total = [], 0
    for k in KINDS:
        e = sm['kinds'].get(k)
        if not e:
            continue
        total += e['n']
        r = {'kind': k, 'n': e['n'], 'avg_ds': (2 * e['sum'] + e['n']) // (2 * e['n']), 'max_ds': e['max'], 'last_ds': e['last']}
        if 'lw' in e:
            r['last_wall'] = e['lw']
        out.append(r)
    rec = list(reversed(sm['recent'][-SHOW:]))
    res = {'kinds': out, 'recent': rec, 'total': total}
    if isinstance(now, (int, float)) and not isinstance(now, bool):
        res['day'] = day(sm, now, pair)
    if sm.get('since') is not None:
        res['since'] = sm['since']  # a13-149: since when the totals per kind are counted (the owner's «Сбросить»)
    return res


def secs(ds):
    return '%d.%d' % (ds // 10, ds % 10)


def fields(rec):
    """The named fields of the journal line VPN-OWN-203 (no secrets, no addresses: ids of the module only)."""
    fp, tp = rec.get('from_proto') or '-', rec.get('to_proto') or '-'
    pb = [['probed', rec['probed']]] if isinstance(rec.get('probed'), int) and rec['probed'] > 0 else []  # a12-111 probeguard
    return pb_after([['kind', rec['kind']], ['channel', rec['channel']], ['from', rec['from']], ['from_server', rec['from_server']],
            ['to', rec['to']], ['to_server', rec['to_server']], ['proto', fp + '/' + tp], ['seconds', secs(rec['ds'])],
            ['tried', rec['tried']], ['tried_wg', rec.get('tried_wg', 0)], ['tried_ovpn', rec.get('tried_ovpn', 0)], ['bridge', rec['bridge']], ['wan', rec['wan']], ['leave', rec['leave']],
            ['again', rec['again']]], pb)


def pb_after(f, pb):
    """a12-111 probeguard: 'probed' right after tried_ovpn (only when > 0)."""
    i = next(k for k, x in enumerate(f) if x[0] == 'tried_ovpn') + 1
    return f[:i] + pb + f[i:]
