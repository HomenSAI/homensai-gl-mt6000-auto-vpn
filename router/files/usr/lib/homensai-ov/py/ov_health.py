# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage A (22.11 research): tunnel health from the KERNEL counters and the clocks (pure). Lua twin:
lua/ov_health.lua (shared cases tests/ov_cases_a.json).

track(h, now, wall, synced, peers, tick=1.0) -> (h2, info)
  h      the health memory (RAM file health.json): {'end': monotonic end of the last tick, 'off': wall - monotonic of the
         last tick, 'nopen': monotonic time until no server is penalised (clock jump), 'peers': {tid: {...}}}
  now    monotonic seconds; wall = wall seconds; synced = the clock was synchronised by NTP (T4/R4)
  peers  {tid: {'pub', 'hs' (kernel latest-handshake, unix seconds, 0 = never), 'rx', 'tx'}} of every tunnel up now
  info   {'late': the tick came >= LATE s after the end of the last one (Mullvad SUSPEND_TIMEOUT, lesson №2: counters reset,
          no verdict), 'jump': seconds the wall clock went BACK (> JUMP) or None, 'synced', 'no_penalty' (not synced or
          inside a jump window: a failed handshake is no evidence, R4), 'tunnels': {tid: {'hs_age', 'rx_grew',
          'txnorx', 'standby'}}}
  hs_age is MONOTONIC (T5: «the value changed», never «wall now minus the handshake»): the time the kernel value was
  seen to change; the first sight of a peer converts the wall age once, and only while the clock is synchronised and
  no jump window is open (otherwise None = unknown). rx_grew = the rx counter grew since the last tick (lesson №1:
  the tunnel receives -> alive even when the probe failed). txnorx = seconds tx keeps growing while rx does not (R1:
  >= TXNORX = the second sign of a dead tunnel). standby = 'ok' | 'aging' (> 150 s) | 'stale' (> 180 s) | None (T11).
tick_end(h, now) -> h2      the end of a tick (the next tick's lateness is measured from here, so a synchronous plan
                            inside a tick never looks like a stall)
adjust(probes, info) -> probes for ov_ctl.decide: a failed probe with rx_grew counts as ok ('passive': True); a
                            failed probe with txnorx >= TXNORX gets 'txnorx': True; 'hs_age' = the monotonic age
hsdiag_counts(nft_json, host) / hsdiag_code(before, after) -> the inbound UDP counters of a candidate endpoint by
                            length (T3: 72 = cookie, 100 = response) and the code of a failed handshake wait
jitter(sid, n, now, pct) -> int percent in [-pct, pct] (lesson №19; deterministic so both twins agree)
tunnel_mtu(wan_mtu, mtu) -> min(mtu, WAN MTU - 80), at least 1280 (R10)"""
import json
import math
import re

import ov_codes
import ov_stops as S

# a12-73: the stop / limit values come from ov_stops (the ONE table)
LATE = S.val('late_tick')
JUMP = S.val('clock_jump')
JUMP_MAX = S.val('clock_jump_max')
DEAD = S.val('dead_wait')
TXNORX = S.val('txnorx')
AGING = S.val('hs_aging')
STALE = S.val('hs_stale')
MTU_MIN = 1280
# a72d O3: the stock GL firmware runs chrony, not sysntpd - the NTP hotplug event (the old clock-synced flag) never comes. The clock is
# synchronised when chrony says so (`chronyc tracking`: stratum 1..15 and a leap status that is not «Not synchronised»); without
# chronyc at all (another NTP daemon, no daemon) a wall clock at or after PLAUSIBLE_WALL (2026-11-24 00:00 UTC, the date of this code)
# is taken as plausible - a router without an RTC starts at its firmware date, which is earlier.
PLAUSIBLE_WALL = 1795478400
_CH_STRATUM = re.compile(r'^\s*Stratum\s*:\s*([0-9]+)', re.M)
_CH_LEAP = re.compile(r'^\s*Leap status\s*:\s*(.*?)\s*$', re.M)


def chrony_synced(text):
    """`chronyc tracking` text -> True (synchronised) | False (not) | None (not a chrony answer)."""
    if not isinstance(text, str):
        return None
    st, lp = _CH_STRATUM.search(text), _CH_LEAP.search(text)
    if st is None or lp is None:
        return None
    return 1 <= int(st.group(1)) <= 15 and not lp.group(1).lower().startswith('not')


def wall_plausible(wall):
    return _num(wall) and wall >= PLAUSIBLE_WALL


def C(key):
    return ov_codes.code(key)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _h(h):
    h = h if isinstance(h, dict) else {}
    peers = {}
    for tid, p in (h.get('peers') or {}).items() if isinstance(h.get('peers'), dict) else []:
        if isinstance(p, dict) and isinstance(p.get('pub'), str):
            peers[tid] = {k: (p.get(k) if _num(p.get(k)) else None) for k in ('hs', 'seen', 'rx', 'tx', 'txt')}
            peers[tid]['pub'] = p['pub']
    return {'end': h.get('end') if _num(h.get('end')) else None, 'off': h.get('off') if _num(h.get('off')) else None,
            'nopen': h.get('nopen') if _num(h.get('nopen')) else None, 'peers': peers}


def standby(age):
    if age is None:
        return None
    if age > STALE:
        return 'stale'
    if age > AGING:
        return 'aging'
    return 'ok'


def track(h, now, wall, synced, peers, tick=1.0, wan_reset=False):
    """wan_reset=True (the WAN was down in the last tick - kernel-lab finding): the rx/tx baselines start anew, so a WAN
    outage never counts as «tx without rx» of a tunnel."""
    h = _h(h)
    peers = peers if isinstance(peers, dict) else {}
    late = h['end'] is not None and (now - h['end'] >= LATE or now < h['end'])
    off = wall - now
    jump = None
    if h['off'] is not None and h['off'] - off > JUMP:
        jump = int(h['off'] - off)
        h['nopen'] = now + min(jump, JUMP_MAX) + DEAD
    h['off'] = off
    if h['nopen'] is not None and now >= h['nopen']:
        h['nopen'] = None
    no_penalty = synced is not True or h['nopen'] is not None
    info = {'late': late, 'jump': jump, 'synced': synced is True, 'no_penalty': no_penalty, 'tunnels': {}}
    out = {}
    for tid in sorted(peers):
        p = peers[tid]
        if not isinstance(p, dict) or not isinstance(p.get('pub'), str):
            continue
        hs = p.get('hs') if _num(p.get('hs')) and p['hs'] >= 0 else 0
        rx = p.get('rx') if _num(p.get('rx')) else None
        tx = p.get('tx') if _num(p.get('tx')) else None
        old = h['peers'].get(tid)
        fresh = old is None or old['pub'] != p['pub']
        reset = fresh or late or wan_reset is True or rx is None or tx is None or old['rx'] is None or old['tx'] is None \
            or rx < old['rx'] or tx < old['tx']
        seen = None if fresh else old['seen']
        if not fresh and old['hs'] is not None and hs != old['hs'] and hs > 0:
            # the handshake happened since the last tick (at most one tick of error). CHANGED, not «grew»: after the
            # wall clock jumped back a new handshake carries a SMALLER wall stamp
            seen = now
        elif hs == 0:
            seen = None
        elif seen is None and not no_penalty and wall - hs >= 0:
            seen = now - (wall - hs)  # first sight: the wall age converted ONCE (clock synchronised, no jump window)
        # stage A kernel-lab finding: a server that cannot hear us keeps sending ITS handshake initiations (148 bytes)
        # - they grow rx too. A WireGuard transport packet is always 32 + 16k bytes, a handshake message (148 / 92) is
        # not a multiple of 16: only a growth made of transport packets proves a live session
        # Nano 1aa6c0ee X1 (HIGH): a cookie reply is 64 B (= 32 + 2 x 16) - only a peer with a completed, fresh
        # handshake (monotonic age known and <= 180 s: a live session rekeys every ~120 s) can be alive by its rx
        rx_grew = not reset and rx > old['rx'] and (rx - old['rx']) % 16 == 0 and hs > 0 and seen is not None \
            and now - seen <= STALE
        txt = None if reset else old['txt']
        if rx_grew:
            txt = None
        elif not reset and tx > old['tx'] and txt is None:
            txt = now - tick  # tx grew during the last tick without any rx
        age = (now - seen) if seen is not None else None
        out[tid] = {'pub': p['pub'], 'hs': hs, 'seen': seen, 'rx': rx, 'tx': tx, 'txt': txt}
        info['tunnels'][tid] = {'hs_age': round(age, 1) if age is not None else None, 'rx_grew': rx_grew,
                                'txnorx': round(now - txt, 1) if txt is not None else None, 'standby': standby(age)}
    h['peers'] = out
    return h, info


def tick_end(h, now):
    h = _h(h)
    h['end'] = now
    return h


def rx_window(before, after):
    """Stage A (emergency path, lane-repair-never-delays-pair): rx of a tunnel read before and after its failed probe ->
    True (something arrived during the probe), False (nothing), None (unknown). Any growth counts: the tick's growth was
    already proven transport-only with a fresh handshake (track), and a rekey message (92 / 148 B) inside the short probe
    window must not turn a live tunnel into a failure (kernel rerun 48ad28aa: a-passive-liveness switched on py)."""
    if not _num(before) or not _num(after):
        return None
    return after > before


def adjust(probes, info, window=None):
    """window = {tid: rx_window(..)} of the failed probes: the tick's rx growth may be traffic from BEFORE the tunnel
    died (the counters of the previous tick) - a failed probe with no rx DURING the probe is a failure at once (the
    emergency switch never waits one more tick for the passive liveness)."""
    out = {}
    tun = (info or {}).get('tunnels') or {}
    win = window if isinstance(window, dict) else {}
    for tid in sorted(probes or {}):
        p = dict(probes[tid]) if isinstance(probes[tid], dict) else {'ok': probes[tid] is True}
        t = tun.get(tid) or {}
        p['hs_age'] = t.get('hs_age')
        if p.get('ok') is not True and t.get('rx_grew') and win.get(tid) is not False:
            p['ok'] = True
            p['passive'] = True
        elif p.get('ok') is not True and _num(t.get('txnorx')) and t['txnorx'] >= TXNORX:
            p['txnorx'] = True
        out[tid] = p
    return out


HS_TEXT = re.compile(r'counter packets ([0-9]+) bytes [0-9]+ comment "(hv_ov_hs72|hv_ov_hs100|hv_ov_hsx) ([0-9.]+)"\s*$')


def hsdiag_counts(text, host):
    """`nft list chain inet homensai_ov raw` (a72c B5: the plain text; the JSON of `nft -j` is read as before) -> {'c72', 'c100',
    'cx'} packets of the candidate endpoint `host` (rules commented «hv_ov_hs72 <host>» / «hv_ov_hs100 <host>» /
    «hv_ov_hsx <host>»), None when unreadable or absent."""
    if isinstance(text, str) and not text.lstrip().startswith('{'):
        out, seen = {'c72': 0, 'c100': 0, 'cx': 0}, False
        keys = {'hv_ov_hs72': 'c72', 'hv_ov_hs100': 'c100', 'hv_ov_hsx': 'cx'}
        for line in text.split('\n'):
            m = HS_TEXT.search(line)
            if m and m.group(3) == host:
                out[keys[m.group(2)]] += int(m.group(1))
                seen = True
        return out if seen else None
    try:
        v = json.loads(text) if isinstance(text, str) else None
    except ValueError:
        v = None
    if not isinstance(v, dict) or not isinstance(v.get('nftables'), list):
        return None
    out, seen = {'c72': 0, 'c100': 0, 'cx': 0}, False
    keys = {'hv_ov_hs72': 'c72', 'hv_ov_hs100': 'c100', 'hv_ov_hsx': 'cx'}
    for item in v['nftables']:
        r = item.get('rule') if isinstance(item, dict) else None
        if not isinstance(r, dict) or not isinstance(r.get('comment'), str) or not isinstance(r.get('expr'), list):
            continue
        f = r['comment'].split(' ')
        if len(f) != 2 or f[0] not in keys or f[1] != host:
            continue
        for e in r['expr']:
            if isinstance(e, dict) and isinstance(e.get('counter'), dict) and _num(e['counter'].get('packets')):
                out[keys[f[0]]] += int(e['counter']['packets'])
                seen = True
    return out if seen else None


def hsdiag_code(before, after):
    """The code of a FAILED handshake wait from the counters at its start and end (None = no counters)."""
    if not isinstance(after, dict):
        return None
    b = before if isinstance(before, dict) else {'c72': 0, 'c100': 0, 'cx': 0}
    d = {k: max(0, int(after.get(k) or 0) - int(b.get(k) or 0)) for k in ('c72', 'c100', 'cx')}
    if d['c100'] > 0:
        return C('OWN-HS-NOT-US')
    if d['c72'] > 0:
        return C('OWN-HS-COOKIE')
    if d['cx'] > 0:
        return C('OWN-HS-OTHER')
    return C('OWN-HS-SILENT')


def jitter(sid, n, now, pct):
    if not _num(pct) or pct <= 0:
        return 0
    pct = int(pct)
    s = sum(ord(ch) for ch in str(sid)) if sid is not None else 0
    return (s + 7 * int(n) + int(now)) % (2 * pct + 1) - pct


def _flag(v):
    return '-' if v is None else ('1' if v is True else '0')


def trace_word(text, n=60):
    """a12-107 probe: a text as ONE word of the trace (no spaces / control characters, at most n characters)."""
    return re.sub(r'[^A-Za-z0-9_.:/=+-]', '_', text if isinstance(text, str) else '')[:n] or '-'


def trace_probe(tid, dev, tmo, ms, targets, p, win, rx_grew):
    """a12-107 probe (stand -106 29.11: the module's own probe lost single answers about every 62 s while the LAN pinged through the same
    tunnel without a loss - the cause is not provable from the code): one line of the router-side trace (ov_main.ptrace) of one probed
    tunnel: the ping wait (s), the duration of the whole probe group (ms), every target [ip, exit code | None, rtt ms | None, why] (why =
    the ping's own error line of a failed target), and the verdict after adjust: ok, passive (VPN-OWN-091), txnorx, the rx window of the
    probe (rx_window), the tick's transport rx growth (track), the monotonic handshake age."""
    out = ['probe', trace_word(tid, 31), 'dev=' + trace_word(dev, 15), 'tmo=%d' % int(tmo or 0), 'ms=%d' % int(ms or 0)]
    for t in targets or []:
        ip, rc, rtt = t[0], t[1], t[2]
        why = t[3] if len(t) > 3 else None
        x = '%s=%s/%s' % (trace_word(ip, 15), '-' if not _num(rc) else int(rc), '-' if not _num(rtt) else '%.1f' % rtt)
        out.append(x + ('/' + trace_word(why) if why else ''))
    p = p if isinstance(p, dict) else {}
    hs = p.get('hs_age')
    out += ['ok=' + _flag(p.get('ok') is True), 'passive=' + _flag(p.get('passive') is True), 'txnorx=' + _flag(p.get('txnorx') is True),
            'win=' + _flag(win if isinstance(win, bool) else None), 'rxg=' + _flag(rx_grew if isinstance(rx_grew, bool) else None),
            'hs=' + ('-' if not _num(hs) else '%.1f' % hs)]
    return ' '.join(out)


def tunnel_mtu(wan_mtu, mtu):
    if not _num(wan_mtu) or wan_mtu < MTU_MIN + 80:
        return mtu
    return max(MTU_MIN, min(mtu, int(wan_mtu) - 80))


# a12-110 (analogs research 107, idea 1 - mwan3track check_quality / dpinger): the QUALITY of a probed tunnel over the probe window, with
# separate fail and recover thresholds (the gap = hysteresis). It never changes the dead verdict (fails_needed misses in a row stays the
# fast path, ov_ctl.decide): it adds the state «bad but alive» (degraded, VPN-OWN-520) and its end (VPN-OWN-521). Only with the setting
# q_switch = 1 (default 0) a carrier degraded for q_hold s gives ONE failure signal per degraded episode (VPN-OWN-522) - decide() then
# walks it by the golden rule like any failed tunnel. Integer arithmetic only (both twins agree to the unit).
QDEF = {'q_fail_loss': 40, 'q_fail_rtt': 1000, 'q_rec_loss': 10, 'q_rec_rtt': 500, 'q_min': 10, 'q_switch': 0, 'q_hold': 60, 'window': 20}


def _qcfg(cfg):
    c = dict(QDEF)
    for k in QDEF:
        v = cfg.get(k) if isinstance(cfg, dict) else None
        if _num(v) and v >= 0:
            c[k] = int(v)
    c['window'] = max(1, c['window'])
    # the gap is kept whatever the settings say: the recover threshold always stays below the fail threshold (no flapping)
    c['q_rec_loss'] = min(c['q_rec_loss'], max(0, c['q_fail_loss'] - 1))
    c['q_rec_rtt'] = min(c['q_rec_rtt'], max(0, c['q_fail_rtt'] - 1))
    return c


def _qrec(r, sid):
    """A valid quality record of server `sid` or a fresh one (another server = a new window)."""
    if isinstance(r, dict) and r.get('s') == sid and isinstance(r.get('ring'), str) and isinstance(r.get('rt'), list) \
            and all(_num(x) for x in r['rt']):
        return {'s': sid, 'ring': r['ring'], 'rt': [int(x) for x in r['rt']], 'bad': r.get('bad') if _num(r.get('bad')) else None,
                'sig': r.get('sig') is True}
    return {'s': sid, 'ring': '', 'rt': [], 'bad': None, 'sig': False}


def quality(q, tid, sid, ok, rtt, now, cfg=None, dead=False, carrier=False):
    """q = {tid: record} (RAM, health.json 'q'); one probe of tunnel `tid` on server `sid` -> (q2, out): out = {'ev': None | 'degraded' |
    'recovered', 'loss' %, 'rtt' ms (the integer mean of the answered probes in the window) | None, 'n' probes in the window, 'force'}.
    dead = the controller's dead verdict holds (fails_needed misses in a row): the window starts anew, no event (the dead codes speak).
    A verdict needs q_min probes in the window; degraded when loss >= q_fail_loss or rtt >= q_fail_rtt; back when loss <= q_rec_loss
    and rtt <= q_rec_rtt. force = True once per degraded episode of a CARRIER after q_hold s, only with q_switch = 1, on a probe that
    answered (a lost one is the dead path's business)."""
    c = _qcfg(cfg)
    q = {k: v for k, v in q.items() if isinstance(k, str)} if isinstance(q, dict) else {}
    r = _qrec(q.get(tid), sid)
    out = {'ev': None, 'loss': None, 'rtt': None, 'n': 0, 'force': False}
    if dead is True:
        q[tid] = _qrec(None, sid)
        return q, out
    r['ring'] = (r['ring'] + ('1' if ok is True else '0'))[-c['window']:]
    if ok is True and _num(rtt) and rtt >= 0:
        r['rt'] = (r['rt'] + [int(math.floor(rtt + 0.5))])[-c['window']:]
    n = len(r['ring'])
    loss = r['ring'].count('0') * 100 // n
    avg = sum(r['rt']) // len(r['rt']) if r['rt'] else None
    out.update(loss=loss, rtt=avg, n=n)
    if n >= max(1, c['q_min']):
        if r['bad'] is None and (loss >= c['q_fail_loss'] or (avg is not None and avg >= c['q_fail_rtt'])):
            r['bad'], r['sig'], out['ev'] = now, False, 'degraded'
        elif r['bad'] is not None and loss <= c['q_rec_loss'] and (avg is None or avg <= c['q_rec_rtt']):
            r['bad'], r['sig'], out['ev'] = None, False, 'recovered'
    if r['bad'] is not None and c['q_switch'] == 1 and carrier is True and not r['sig'] and ok is True and now - r['bad'] >= c['q_hold']:
        r['sig'] = True
        out['force'] = True
    q[tid] = r
    return q, out


# a13-145 (owner 20.12.2026 «Да, разрешаю, делай уход при потерях 70 %»; MT3000 night matrix 144: loss70 kept the LAN 123-181 s without
# sites, the tunnel alive by the odd ping / its traffic, so neither the dead path nor the loss window above ever fired): a CARRIER whose
# readiness map (ov_online) has opened no site for Q_SITE s - every check of the run failed and the last one failed on the network
# (ov_online.stamp 'noyes') - gives ONE failure signal per such run, whatever q_switch says: VPN-OWN-522 why=sites -> ov_ctl.signal_target
# -> the normal server change to the next live server of the same protocol (never a dead verdict, a bridge or «all dead»; signal_max/h).
Q_SITE = 30


SITE_RETRY = 60  # s: Codex 145 H2 - the same run signals again after this long (the controller may have refused the change: a gate)
SITE_TRIES = 3  # at most this many signals per run (each one also spends the hourly signal_max budget)


def _fin(v):
    return _num(v) and math.isfinite(v)


def site_due(memo, tid, carrier, ok, noyes, now):
    """a13-145: memo = {tid: [the start of the run, the time of its last signal, signals]} (health.json 'qs') -> (memo2, fire).
    fire = a carrier whose probe answered on this tick (a failed one is the dead path's business), noyes >= Q_SITE, and this run (now -
    noyes, to 1 s) not signalled yet - or (Codex 145 H2: the controller may have refused the change) signalled SITE_RETRY s ago and fewer
    than SITE_TRIES times. A missing noyes never clears the memo. Only finite numbers count (Codex 145 L1: the same in Lua)."""
    m = {}
    if isinstance(memo, dict):
        for k, v in memo.items():
            if isinstance(k, str) and isinstance(v, list) and len(v) == 3 and all(_fin(x) for x in v):
                m[k] = [v[0], v[1], int(v[2])]
    if not (_fin(noyes) and noyes >= 0 and _fin(now)):
        return m, False
    if carrier is not True or ok is not True or noyes < Q_SITE:
        return m, False
    start = now - noyes
    r = m.get(tid)
    if r is not None and (abs(r[0] - start) < 1.0 or r[0] <= now and start <= r[1] <= now):  # a13-153: the start of a row moves (ov_online._nos)
        if r[2] >= SITE_TRIES or now - r[1] < SITE_RETRY:
            return m, False
        m[tid] = [r[0], now, r[2] + 1]
        return m, True
    m[tid] = [start, now, 1]
    return m, True


def site_uncount(memo, tid):
    """a13-145 (Codex 145 r2 H2): a site signal that was NOT issued (nothing to change to, the hourly budget held, the probe failed) gives
    its try back - it stays paced by SITE_RETRY (the time is kept) but never uses up the run's SITE_TRIES"""
    m = dict(memo) if isinstance(memo, dict) else {}
    r = m.get(tid)
    if isinstance(r, list) and len(r) == 3 and _fin(r[2]):
        m[tid] = [r[0], r[1], max(0, int(r[2]) - 1)]
    return m


AGAIN_MAX = 30  # s
AGAIN_TRIES = 5  # rolled back changes an hour that cost nothing (Codex 151 r1 #1: a list where nobody answers was walked for ever)


def signal_back(hf, tid, sid, now):
    """a13-151 (matrix 150, 70 % loss: the change after the signal found two dead servers, the router went back and waited, and both attempts
    had used up signal_max of the hour - 104 and 177 s without the internet): a site signal whose server change was rolled back is no switch.
    It gives its place in the hourly budget back and asks for the next server at once (site_again). The servers that failed are skipped by
    the walk's own memory; after AGAIN_TRIES within the hour the budget is spent as before. sid = the server the tunnel stays on. hf =
    health.json, changed in place"""
    back = [x for x in hf['back'] if _fin(x) and 0 <= now - x < 3600] if isinstance(hf.get('back'), list) else []
    if len(back) >= AGAIN_TRIES:
        return
    hf['back'] = back + [now]
    signal_unused(hf, tid)
    hf['again'] = [tid, sid, now]


SPENT_GAP = 300  # s


def spent_ok(sp, now):
    """a13-158 (Opus review): may the LAN leave a lossy server over the hourly limit now? sp = [the last such move, how many in a row]: 5 minutes
    after it, then 10, 20, 40 - when the loss follows the LAN from server to server (a bad uplink), moving helps nobody and breaks connections"""
    if not (isinstance(sp, list) and len(sp) == 2 and _fin(sp[0]) and _fin(sp[1])):
        return True
    return not 0 <= now - sp[0] < SPENT_GAP * 2 ** min(3, max(0, int(sp[1]) - 1))


def spent_note(sp, now):
    row = isinstance(sp, list) and len(sp) == 2 and _fin(sp[0]) and _fin(sp[1]) and 0 <= now - sp[0] < 3600
    return [now, int(sp[1]) + 1 if row else 1]


def signal_unused(hf, tid):
    """a13-151 (Codex 151 r2 #5): a site signal of this tick whose server change never ran (the pair's action came first) costs nothing"""
    if isinstance(hf.get('sig'), list) and hf['sig']:
        hf['sig'] = hf['sig'][:-1]
    hf['qs'] = site_uncount(hf.get('qs'), tid)


def site_again(hf, tid, sid, carrier, ok, ready, now):
    """-> the signal at once: the last change of this carrier was rolled back at most AGAIN_MAX s ago and still no site is confirmed (ready
    False). Asked once; a confirmed site, another server or the time ends it (Codex 151 r1 #3)."""
    a = hf.get('again')
    if not isinstance(a, list) or len(a) != 3 or a[0] != tid:
        return False
    if a[1] != sid or not _fin(a[2]) or not 0 <= now - a[2] <= AGAIN_MAX or carrier is not True or (ready is not False and ready is not None):
        hf.pop('again', None)
        return False
    if ok is not True or ready is not False:
        return False
    hf.pop('again', None)
    return True


def quality_keep(q, tids):
    """Only the records of the tunnels that still exist."""
    return {k: v for k, v in q.items() if k in tids} if isinstance(q, dict) else {}


# a12-110 (analogs research 107, idea 2 - Martineau VPN-Failover curlrate): a small HTTPS download THROUGH a tunnel (curl --interface <our
# device>; never the WAN), one tunnel at a time, at most every tput_every s; a confirmed «slow» (TPUT_CONFIRM results in a row on the same
# server, TPUT_RETRY s apart) is ONE failure signal into ov_ctl.decide (VPN-OWN-523, the same golden-rule machinery). A result that blames
# the test address rather than the tunnel (no name, an HTTP error, a tiny answer, curl missing) is «unknown» (VPN-OWN-524) and never a
# signal; a slow download while the tunnel received the threshold's bytes anyway (the LAN's own traffic passes) is «busy» - no signal.
TPUT_RETRY = 30
TPUT_CONFIRM = 2
TPUT_MIN_BYTES = 16384
# critic -110 H-1: a failed name lookup (6), connection (7), TLS handshake (35) or certificate (60) blames the test address (or a DNS / block
# on the path), never the tunnel: «unknown» (VPN-OWN-524), never «slow». Slow = the transfer itself stalls: partial (18), the timeout (28),
# an empty reply (52), a send / receive failure (55 / 56).
TPUT_SLOW_RC = (18, 28, 52, 55, 56)
TPUT_DNS_RC = 6  # cmd_tput_fetch writes ` rc=6` when the DNS over the tunnel gave no address (no curl run at all)
TDEF = {'tput_rate': 64, 'tput_every': 900, 'tput_bytes': 262144, 'tput_timeout': 15}
TPUT_OUT = re.compile(r'^([0-9]{3}) ([0-9]+)(?:\.[0-9]*)? ([0-9]+(?:\.[0-9]*)?) ([0-9]+(?:\.[0-9]*)?)\s*rc=([0-9]+)\s*$')
TPUT_RC = re.compile(r'rc=([0-9]+)\s*$')


_TURL = re.compile(r'https://([A-Za-z0-9.-]{1,100})(?::([0-9]{1,5}))?(?:/[A-Za-z0-9._~/?=&%-]{0,150})?\Z')
_IPV4 = re.compile(r'(?:(?:25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])\.){3}(?:25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])\Z')


def tput_target(url):
    """Critic -110 H-1: the host and port of the probe's HTTPS address -> (host, port, literal) | None (literal = an IPv4 address: no
    name to look up). The address must be resolved THROUGH the tunnel (ov_news.doh_argv), never by the router's resolver."""
    m = _TURL.match(url) if isinstance(url, str) else None
    if m is None:
        return None
    port = int(m.group(2)) if m.group(2) else 443
    if not 1 <= port <= 65535:
        return None
    return m.group(1), port, _IPV4.match(m.group(1)) is not None


def tput_argv(dev, url, ip, cfg=None):
    """Critic -110 H-1 / L-1: the probe's curl: bound to OUR WireGuard device (`if!<dev>`: a vanished device is an error, never a host
    name), IPv4, HTTPS only, no redirect, the name pinned (--resolve) to the address found through the same tunnel (ip None = the host is an
    IPv4 address), the size cap and the timeout of the settings; stdout = `<http> <bytes> <total s> <starttransfer s>` -> argv | None."""
    t = tput_target(url)
    if t is None or not isinstance(dev, str) or (not t[2] and not isinstance(ip, str)):
        return None
    c = _tcfg(cfg)
    argv = ['curl', '-q', '-4', '-s', '-o', '/dev/null', '--proto', '=https', '--max-redirs', '0', '--interface', 'if!' + dev,
            '--max-time', str(c['tput_timeout']), '--max-filesize', str(c['tput_bytes'])]
    if not t[2]:
        argv += ['--resolve', '%s:%d:%s' % (t[0], t[1], ip)]
    return argv + ['-w', '%{http_code} %{size_download} %{time_total} %{time_starttransfer}', url]


def _tcfg(cfg):
    c = dict(TDEF)
    for k in TDEF:
        v = cfg.get(k) if isinstance(cfg, dict) else None
        if _num(v) and v >= 0:
            c[k] = int(v)
    return c


def tput_parse(text):
    """The result file of one throughput probe (`<http> <bytes> <total s> <starttransfer s> rc=<n>`) -> {'rc', 'http', 'bytes',
    'ms', 'st'} (ms / st = milliseconds) | {'rc'} (curl wrote no line: missing, refused) | None (no result yet)."""
    if not isinstance(text, str):
        return None
    t = text.strip()
    m = TPUT_OUT.match(t)
    if m:
        return {'rc': int(m.group(5)), 'http': int(m.group(1)), 'bytes': int(m.group(2)),
                'ms': int(math.floor(float(m.group(3)) * 1000 + 0.5)), 'st': int(math.floor(float(m.group(4)) * 1000 + 0.5))}
    m = TPUT_RC.search(t)
    return {'rc': int(m.group(1))} if m else None


def tput_judge(res, cfg=None, rx=None):
    """One parsed result (tput_parse) + rx = the bytes the tunnel received during the probe (None = unknown) -> {'v': 'ok' | 'slow' |
    'busy' | 'unknown', 'rate': KB/s | None, 'why'}. The rate of a finished download counts from the first byte (the TLS setup and a far
    server's round trips are no slowness); a download cut by an error or the timeout counts over its whole time."""
    c = _tcfg(cfg)
    lim = c['tput_rate']
    if not isinstance(res, dict) or not _num(res.get('rc')):
        return {'v': 'unknown', 'rate': None, 'why': 'none'}
    rc = int(res['rc'])
    if 'bytes' not in res:
        return {'v': 'unknown', 'rate': None, 'why': 'rc%d' % rc}
    b, ms, st = int(res['bytes']), int(res['ms']), int(res['st'])
    if rc == 0:
        if not 200 <= int(res['http']) <= 299:
            return {'v': 'unknown', 'rate': None, 'why': 'http%d' % int(res['http'])}
        if b < TPUT_MIN_BYTES:
            return {'v': 'unknown', 'rate': None, 'why': 'small'}
        rate = b * 1000 // max(50, ms - st) // 1024
        if rate >= lim:
            return {'v': 'ok', 'rate': rate, 'why': 'rate'}
        why = 'rate'
    elif rc in TPUT_SLOW_RC:
        rate = b * 1000 // max(50, ms) // 1024
        if rate >= lim:  # a timeout of a fast download = the file is too big for the timeout, not a slow tunnel
            return {'v': 'unknown', 'rate': rate, 'why': 'rc%d' % rc}
        why = 'rc%d' % rc
    else:
        return {'v': 'unknown', 'rate': None, 'why': 'rc%d' % rc}
    if _num(rx) and rx >= lim * 1024 * max(1, ms // 1000):
        return {'v': 'busy', 'rate': rate, 'why': why}
    return {'v': 'slow', 'rate': rate, 'why': why}


def tput_due(tp, now, cfg, cands):
    """tp = the throughput memory (health.json 'tp'); cands = [[tid, sid, dev]] of the carriers that answered this tick (sorted by tid)
    -> the candidate to probe now | None: never while a probe runs, a confirmation re-probe of the same tunnel and server TPUT_RETRY s
    after a first slow result, otherwise at most every tput_every s, round robin over the carriers (one tunnel at a time)."""
    c = _tcfg(cfg)
    tp = tp if isinstance(tp, dict) else {}
    if c['tput_rate'] <= 0 or tp.get('run') is not None or not cands:
        return None
    cf = tp.get('conf')
    if isinstance(cf, list) and len(cf) >= 3:
        hit = next((x for x in cands if x[0] == cf[0] and x[1] == cf[1]), None)
        if hit is not None:
            return hit if _num(cf[2]) and now - cf[2] >= TPUT_RETRY else None
    last = tp.get('last')
    if _num(last) and 0 <= now - last < max(60, c['tput_every']):
        return None
    rr = tp.get('rr')
    later = [x for x in cands if isinstance(rr, str) and x[0] > rr]
    return later[0] if later else cands[0]


def tput_after(tp, cand, verdict, now):
    """The memory after a judged result of `cand` [tid, sid, dev] -> (tp2, confirmed): a slow result starts a confirmation (conf) or,
    the TPUT_CONFIRM-th in a row on the same server, confirms it (the signal); ok / busy / unknown end a confirmation."""
    tp = dict(tp) if isinstance(tp, dict) else {}
    tp['run'] = None
    v = verdict.get('v') if isinstance(verdict, dict) else None
    cf = tp.get('conf') if isinstance(tp.get('conf'), list) and len(tp['conf']) >= 3 else None
    if v != 'slow':
        tp['conf'] = None
        return tp, False
    same = cf is not None and cf[0] == cand[0] and cf[1] == cand[1]
    n = (int(cf[3]) if len(cf) > 3 and _num(cf[3]) else 1) + 1 if same else 1
    if n >= TPUT_CONFIRM:
        tp['conf'] = None
        return tp, True
    tp['conf'] = [cand[0], cand[1], now, n]
    return tp, False


def signal_take(sig, now, limit):
    """a12-110: the hourly budget of the quality / throughput failure signals (sig = their monotonic times) -> (sig2, allowed): at most
    `limit` signals within 3600 s (0 = none at all); a held signal is no switch (VPN-OWN-525)."""
    sig = [x for x in sig if _num(x) and 0 <= now - x < 3600] if isinstance(sig, list) else []
    if not _num(limit) or len(sig) >= int(limit):
        return sig, False
    return sig + [now], True
