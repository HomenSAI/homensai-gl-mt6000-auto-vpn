# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-110 test method #8 (TEST-METHODS-RESEARCH-110: trace validation / conformance checking): the REAL event journals
of the stand (events.log lines «<uptime> VPN-OWN-NNN k=v ...») are replayed against the product's own rules as a specification. Tests and
tools only: nothing here is imported by the product.

Rules (a finding names its rule; the text of the product rule is in ov_codes / the owner's golden rule):
  G-WG     one walk of a WireGuard tunnel (opened by its dead verdict 054/062/092, a bridge start 175 from it, or its first attempt):
           every server at most once, the server it died on not again, until VPN-OWN-159 for that tunnel (later rounds are free) or a
           success (076 / sync 012 COMMITTED / 034 or 203 back to it); a repeat older than FAILED_MEMORY s is no finding (the block ended)
  G-OV     one failure episode of an OpenVPN tunnel (VPN-OWN-290, n counts from 1): every IP at most once until 159 / ok=true
  LOG-N    290 n= is not the previous n + 1 of the episode (a lost or a doubled attempt line)
  P-ORDER  bridge off / no bridge: the channel moves (034, no bridge field) from a failed tunnel to the OTHER protocol before VPN-OWN-159
           of the failed tunnel (exceptions by the rules: leave=true = the owner, the move to the known primary)
  B-OFF    the bridge is off (product-settings "bridge":"off" or a `# hs-trace: bridge=off` line) and a VPN-OWN-175 appears
  B-PAIR   175 bridge=start while a bridge of that channel is open; 034 bridge=back / 159 bridge=end with no open bridge or to another
           tunnel than the bridged one
  S-DEAD   034 / 175 to a tunnel whose dead verdict (054/062/092) is in the same tick (<= TICK s before the switch)
  T-KIND   203: kind unknown, the paired line of its kind missing in the same tick (175 / 034 bridge=back / 159 bridge=end / 063),
           from/to/servers not matching the kind, proto not matching the tunnel kinds (t* = wg, v* = ovpn)
  T-SEC    203 seconds < 0, longer than the boot, or a bridge-back/-end shorter than its bridge
  T-TRIED  203 tried != the attempt lines in its window [t - seconds, t] on the channel's tunnels as ov_trans counts them (012 / 074 lines;
           a -110 record with tried_wg: no 012 / 074 of an OpenVPN tunnel, + its 290 lines)
  T-REAL   203 tried != the REAL attempts in that window (WireGuard 012 with server= + OpenVPN 290) - the meaning the code text promises
  U-ORDER  the USB stick codes: 492 (back) needs an earlier loss (397/400/401) named in was=; a loss followed by 396 with no 492 between
  H-ORDER  hold the country: 195 (left) needs 194 (wait) of the channel before it; 196 (back) needs 194 or 195
Severity: 'product' (the product broke its rule), 'logging' (the journal contradicts itself / the code text), 'info'. The classification of
a finding as a product, a logging or a CHECKER error is the human step after the run (the report keeps the exact lines).
A trace without its beginning (a window, a file cut by rotation) starts every state as unknown: the rules only judge what they saw open.

CLI: python3 trace_conform.py [--json] [--fragments] PATH...  (a directory = every *.log / *.txt / *.jsonl / *.trace below it)."""
import json
import os
import re
import sys

LINE = re.compile(r'^\s*(\d+(?:\.\d+)?)\s+(VPN-OWN-\d{3}|HS-WALK-END)\b(.*)$')
# HS-WALK-END tunnel=<id> = a marker of the stateful harness (ov_stateful110.py), never of the product: the controller ended the walk
# of that tunnel WITHOUT a journal line (the known finding K110-1: an OpenVPN member behind the bridge) - read as VPN-OWN-159 bridge=end
FIELD = re.compile(r'(\w+)=(\S*)')
DIRECTIVE = re.compile(r'^\s*#\s*hs-trace:\s*(.*)$')
SETTINGS = re.compile(r'^\s*(\d+(?:\.\d+)?)\s+product-settings\s+(\{.*)$')
RESET = ('VPN-OWN-135', 'VPN-OWN-163', 'VPN-OWN-385')  # enable started, return to GL started, the daemon retired (mode off)
WALK_END = ('VPN-OWN-159', 'VPN-OWN-073', 'HS-WALK-END')
DEAD = ('VPN-OWN-054', 'VPN-OWN-062', 'VPN-OWN-092')
KINDS = ('server-change', 'protocol-change', 'bridge-start', 'bridge-back', 'bridge-end', 'return-primary', 'walk-exhausted',
         'recovered')
FAILED_MEMORY = 1800.0  # s: a failed server's block / the soft back-off of an OpenVPN host (defaults)
TICK = 1.0  # s: lines of one controller tick
SYNC = 12.0  # s: a synchronous WireGuard attempt (silent 10 s + the plan) is logged this much after the tick that started it
BOOT_LINE = '# power cut'  # a12-111: the boot line of the stateful harness's journal (absolute clock; the boot segment itself: hs-trace boot=)
BOOT_BACK = 2.0  # s: the uptime going back more than this = a new boot
WAN_GRACE = 10.0  # s: a12-112 - ov_persist.WAN_GRACE: the marks made this long before the WAN-down verdict are withdrawn too


def proto_of(tid):
    if not isinstance(tid, str) or not tid:
        return None
    return 'wg' if tid[0] == 't' else ('ovpn' if tid[0] == 'v' else None)


def parse_line(s):
    """-> (t, code, fields, text) or None. A trailing ' # note' (hand annotations in reports) is dropped."""
    m = LINE.match(s)
    if not m:
        return None
    rest = m.group(3)
    if ' #' in rest:
        rest = rest[:rest.index(' #')]
    f = {}
    for k, v in FIELD.findall(rest):
        f.setdefault(k, v)
    return float(m.group(1)), m.group(2), f, s.rstrip('\n')


class Ev:
    __slots__ = ('i', 't', 'code', 'f', 'text', 'seg')

    def __init__(self, i, t, code, f, text, seg):
        self.i, self.t, self.code, self.f, self.text, self.seg = i, t, code, f, text, seg


def load_lines(lines):
    """-> (events, hints). Boot segments split where the uptime goes back."""
    evs, hints, seg, last = [], {}, 0, None
    for n, raw in enumerate(lines, 1):
        if raw.startswith(BOOT_LINE):
            # a12-111 F7: the power-cut line of the stateful harness (ov_stateful110, the ABSOLUTE clock; the next line starts the boot segment).
            # walk_said=<tunnels>: the OpenVPN tunnels whose walk end of the restored (still open) episode was said before the cut - it
            # stays said on flash now (ovdone), so the executor's attempts after the boot (its n counts from 1 again) are later rounds
            ws = re.search(r'walk_said=([\w,]+)', raw)
            if ws:
                hints.setdefault('boot_said', {})[len(evs)] = [x for x in ws.group(1).split(',') if x]
            continue
        d = DIRECTIVE.match(raw)
        if d:
            for k, v in FIELD.findall(d.group(1)):
                if k == 'boot':  # a12-112: `# hs-trace: boot=<id>` = a power cut of a synthetic journal (its clock never goes back)
                    seg += 1
                    continue
                hints[k] = v
            continue
        sm = SETTINGS.match(raw)
        if sm:
            b = re.search(r'"bridge"\s*:\s*"(on|off)"', sm.group(2))
            if b:
                hints.setdefault('bridge_seen', []).append((float(sm.group(1)), b.group(1)))
            continue
        p = parse_line(raw)
        if p is None:
            continue
        t, code, f, text = p
        if last is not None and t < last - BOOT_BACK:
            seg += 1
        last = t
        evs.append(Ev(n, t, code, f, text, seg))
    return evs, hints


class Checker:
    def __init__(self, name, evs, hints=None, fragment=False):
        self.name, self.evs, self.hints, self.fragment = name, evs, hints or {}, fragment
        self.out = []

    def find(self, rule, sev, ev, msg, extra=()):
        lines = [ev.text] + [x.text for x in extra if x is not ev]
        self.out.append({'file': self.name, 'rule': rule, 'sev': sev, 'line': ev.i, 't': ev.t, 'msg': msg, 'lines': lines})

    # -- helpers ------------------------------------------------------------------------------------------------------------
    def tick(self, k):
        """the events of the tick of event k (same segment, |dt| <= TICK)"""
        e = self.evs[k]
        lo = k
        while lo > 0 and self.evs[lo - 1].seg == e.seg and e.t - self.evs[lo - 1].t <= TICK:
            lo -= 1
        hi = k
        while hi + 1 < len(self.evs) and self.evs[hi + 1].seg == e.seg and self.evs[hi + 1].t - e.t <= TICK:
            hi += 1
        return self.evs[lo:hi + 1]

    def bridge_at(self, ev):
        b = self.hints.get('bridge')
        for t, v in self.hints.get('bridge_seen', ()):
            if t <= ev.t:
                b = v
        return b

    # -- the run ---------------------------------------------------------------------------------------------------------------
    def run(self):
        wg, ov, cur, bridge, primary = {}, {}, {}, {}, {}
        self.bknown = set()
        members = {}  # channel -> every tunnel the file ever names for it (034 / 175 / 203 / 063 / 075 from / to)
        self.servers = {}  # tunnel -> every server the file ever names for it (012 server=)
        for x in self.evs:
            if x.f.get('channel'):
                for key in ('to', 'from'):
                    if x.f.get(key):
                        members.setdefault(x.f['channel'], set()).add(x.f[key])
            if x.code == 'VPN-OWN-012' and x.f.get('tunnel') and x.f.get('server'):
                self.servers.setdefault(x.f['tunnel'], set()).add(x.f['server'])
        for key, v in self.hints.items():  # `# hs-trace: members_c1=t1,v1 carrier_c1=v1` (a synthetic journal names its start state)
            if key.startswith('members_') and isinstance(v, str):
                members.setdefault(key[len('members_'):], set()).update(x for x in v.split(',') if x)
        self.members = members
        self.carrier = {key[len('carrier_'):]: v for key, v in self.hints.items() if key.startswith('carrier_') and isinstance(v, str)}
        # channel -> the tunnel that carries it (034 / 175 / 063 to, 203 to); unknown = not in the map
        self.bridge = {}
        lost, hold = {}, {}
        wan_dn = None  # a12-112: the first WAN-down verdict (060) of the current WAN outage
        seg = None
        seg_t0 = None
        self.ov_boot = set()  # a12-112: OpenVPN tunnels whose first state after a BOOT is not opened yet (their walk may be a restored one)
        for k, e in enumerate(self.evs):
            f, c = e.f, e.code
            if e.seg != seg or c in RESET or (c == 'VPN-OWN-052' and f.get('early') == 'true'):
                if e.seg != seg:
                    if seg is not None:
                        self.ov_boot = {'*'}  # a boot (the uptime went back / `# hs-trace: boot=`)
                    seg, seg_t0 = e.seg, e.t
                # a new boot / a new daemon / the mode off or on: open walks and bridges are not followed across it (unknown state;
                # ov_trans drops its open transitions too)
                wg, ov, bridge, hold = {}, {}, {}, {}
                wan_dn = None
                self.bridge = bridge
                self.bknown = set()  # the bridge of a channel is known only after its 175 was seen (the walk memory keeps a bridge
                # across a daemon restart, and a file may begin inside one)
            self._wg = wg
            for x in (self.hints.get('boot_said') or {}).get(k) or []:  # a12-111 F7: the restored episode's walk end was said
                ov[x] = {'tried': {}, 'n': None, 'post': True, 'ok': False, 'ev': e, 'said': True}
            tid = f.get('tunnel')
            # WAN: the product withdraws / forgets the marks of an outage - the walks start anew
            # a12-112 (Fable stage 4: a false G-WG / G-OV / P-ORDER after a WAN flap inside ONE episode): the product keeps the failure
            # episode and the walk memory across a WAN outage (a12-96 O1-01: only the marks made since the WAN-down verdict minus WAN_GRACE
            # are withdrawn, ov_ovpn.wan_restored / ov_ctl._forget_down) - so the walks go on: only the attempts of that window are forgotten
            if c == 'VPN-OWN-060':
                if wan_dn is None:
                    wan_dn = e.t
                continue
            if c == 'VPN-OWN-061':
                since = (wan_dn if wan_dn is not None else e.t) - WAN_GRACE
                for w in list(wg.values()) + list(ov.values()):
                    w['tried'] = {k: v for k, v in w['tried'].items() if v.t < since}
                wan_dn = None
                continue
            if c in DEAD and tid and proto_of(tid) == 'wg':
                if tid not in wg:
                    res = self.reserve(tid)
                    if '*' in self.ov_boot and tid not in self.ov_boot:  # a12-112: the first walk after a boot may be a restored one
                        self.ov_boot.add(tid)
                        res = True
                    wg[tid] = {'tried': {}, 'died': cur.get(tid), 'post': res, 'ev': e, 'by': 'reserve' if res else 'verdict'}
                continue
            if c == 'VPN-OWN-012' and tid and proto_of(tid) == 'wg' and f.get('server'):
                self._wg_try(wg, cur, tid, f, e, k)
                continue
            if c == 'VPN-OWN-076' and tid:
                wg.pop(tid, None)
                if f.get('server'):
                    cur[tid] = f['server']
                continue
            if c == 'VPN-OWN-290' and tid:
                self._ov_try(ov, tid, f, e, k)
                continue
            if c == 'VPN-OWN-073' and tid:  # a lane's walk end (every allowed server dead / blocked): the lane twin of 159
                if tid in wg:
                    wg[tid]['post'] = True
                elif proto_of(tid) == 'wg':
                    wg[tid] = {'tried': {}, 'died': None, 'post': True, 'ev': e, 'by': 'walk-end'}
                if tid in ov:
                    ov[tid]['post'] = True
                continue
            if c == 'HS-WALK-END' and tid:
                c, f = 'VPN-OWN-159', dict(f, bridge='end')
            if c == 'VPN-OWN-159' and tid:
                if tid in wg:
                    wg[tid]['post'] = True
                elif proto_of(tid) == 'wg':
                    wg[tid] = {'tried': {}, 'died': None, 'post': True, 'ev': e, 'by': 'walk-end'}
                if tid in ov:
                    ov[tid]['post'] = True
                    ov[tid]['end'] = True  # a12-112: the next n=1 is the first attempt of the LATER round (the product's n may restart)
                elif proto_of(tid) == 'ovpn':  # a12-112: a walk end before any attempt was seen (a restored walk after a boot)
                    ov[tid] = {'tried': {}, 'n': None, 'post': True, 'ok': False, 'ev': e, 'end': True}
                if f.get('bridge') == 'end':
                    self._bridge_end(bridge, tid, e)
                continue
            if c in ('VPN-OWN-175', 'VPN-OWN-034', 'VPN-OWN-063') and f.get('phase') == 'COMMITTED' and f.get('channel') and f.get('to'):
                self.carrier[f['channel']] = f['to']
            if c == 'VPN-OWN-175' and f.get('phase') == 'COMMITTED':
                self._bridge_start(bridge, wg, cur, k, e)
                continue
            if c == 'VPN-OWN-034' and f.get('phase') == 'COMMITTED':
                self._switch(bridge, wg, ov, primary, cur, k, e)
                continue
            if c == 'VPN-OWN-063' and f.get('phase') == 'COMMITTED':
                if f.get('channel') and f.get('to'):
                    primary[f['channel']] = f['to']
                wg.pop(f.get('to'), None)
                continue
            if c == 'VPN-OWN-203':
                self._t203(k, e, cur, primary, members, seg_t0)
                continue
            if c in ('VPN-OWN-397', 'VPN-OWN-400', 'VPN-OWN-401', 'VPN-OWN-396', 'VPN-OWN-492'):
                self._usb(lost, e)
                continue
            if c in ('VPN-OWN-194', 'VPN-OWN-195', 'VPN-OWN-196'):
                self._hold(hold, e)
        return self.out

    def reserve(self, tid):
        """the tunnel is KNOWN not to carry any channel it belongs to (nor is it the failed carrier behind a bridge): its server changes
        are the reserve's maintenance, not the golden-rule walk of a failed channel"""
        chs = [c for c, m in self.members.items() if tid in m]
        if not chs or any(c not in self.carrier for c in chs):
            return False
        return all(self.carrier[c] != tid for c in chs) and not any(b['from'] == tid for b in self.bridge.values())

    # -- golden rule ---------------------------------------------------------------------------------------------------------------
    def _ends_in_tick(self, k, tid):
        """the walk end of `tid` is logged in the same tick as this attempt: the attempt is the first step of the next round (decide
        emits the walk end and picks the next round's server in one call)"""
        e = self.evs[k]
        return any(x.code in WALK_END and x.f.get('tunnel') == tid and x.t == e.t for x in self.tick(k))

    def _wg_try(self, wg, cur, tid, f, e, k):
        sid = f['server']
        w = wg.get(tid)
        if w is None:
            res = self.reserve(tid)
            w = wg[tid] = {'tried': {}, 'died': None, 'post': res, 'ev': e, 'by': 'reserve' if res else 'attempt'}
        if not w['post'] and self._ends_in_tick(k, tid):
            w['post'] = True
        if not w['post']:
            if sid == w['died'] and e.t - w['ev'].t < FAILED_MEMORY:
                self.find('G-WG', 'product', e, 'tunnel %s: server %s tried again inside the walk it died on (opened by %s at %.1f), '
                          'before VPN-OWN-159' % (tid, sid, w['by'], w['ev'].t), [w['ev']])
            elif sid in w['tried'] and w['by'] == 'attempt' and self.servers.get(tid, set()) <= set(w['tried']):
                w['tried'] = {}  # its start unseen: every known server tried = a round of a walk that ended before the trace
            elif sid in w['tried'] and e.t - w['tried'][sid].t < FAILED_MEMORY:
                p = w['tried'][sid]
                self.find('G-WG', 'product', e, 'tunnel %s: server %s tried twice in one walk (first at %.1f), before VPN-OWN-159'
                          % (tid, sid, p.t), [p])
            w['tried'][sid] = e
        if f.get('phase') == 'COMMITTED':
            cur[tid] = sid
            if f.get('async') != 'true':  # a synchronous change is committed only after its handshake: the walk found a server
                wg.pop(tid, None)

    def _ov_try(self, ov, tid, f, e, k):
        try:
            n = int(f.get('n'))
        except (TypeError, ValueError):
            n = None
        ip = (f.get('addr') or '').split(':')[0] or f.get('server')
        o = ov.get(tid)
        # a12-112 outage: a walk end (159) said after the last attempt of this state (a restored, finished walk after a boot; the walk end of
        # a dead reserve said in its death tick) keeps the state: the n=1 that follows is the first attempt of a LATER round, not a new walk
        if o is not None and o.get('said') and n == 1:
            o['said'] = False  # a12-111 F7: the first attempt after the boot goes on in the restored episode (its later rounds: post)
        elif o is None or (n == 1 and not (o['post'] and o.get('end'))):
            if o is not None and not o['post'] and o['n'] is not None and n == 1 and not o['ok']:
                pass  # a new episode (the product counts anew); the old one simply ended
            o = ov[tid] = {'tried': {}, 'n': None, 'post': False, 'ok': False, 'ev': e}
            if '*' in self.ov_boot and tid not in self.ov_boot:
                # a12-112 (Fable stage 4 G-OV after a power cut): the FIRST OpenVPN state of a tunnel after a boot - the module restores the walk
                # memory from flash, so these attempts may be the later rounds of a walk that ended before the boot (its 159 is not said
                # again: the latch walk_done is restored with it) - unknown, like a trace without its beginning: not judged until it ends
                self.ov_boot.add(tid)
                o['post'] = True
        # a12-112: a walk end said after the last attempt absorbs ONE n=1 (the first attempt of the later round; the product may count anew)
        absorbed = o.pop('end', None) is not None and n == 1
        o['ok'] = False  # a12-112: an attempt after an answer re-opens the walk (the member died again within walk_fresh)
        if n is not None and o['n'] is not None and n != o['n'] + 1 and not absorbed:
            self.find('LOG-N', 'logging', e, 'tunnel %s: attempt n=%d follows n=%d of the same episode' % (tid, n, o['n']), [o['last']])
        if not o['post'] and self._ends_in_tick(k, tid):
            o['post'] = True
        if not o['post'] and ip in o['tried'] and e.t - o['tried'][ip].t < FAILED_MEMORY:
            p = o['tried'][ip]
            self.find('G-OV', 'product', e, 'tunnel %s: OpenVPN IP %s tried twice in one episode (first at %.1f), before VPN-OWN-159'
                      % (tid, ip, p.t), [p])
        o['tried'][ip] = e
        o['n'], o['last'] = n, e
        if f.get('ok') == 'true':
            # a12-112 (Fable stage 4): the answer ends the episode only when the member then works walk_fresh s - the product says which by
            # its n (a new episode counts from 1 again): the state is kept, the next n=1 replaces it; the answering IP is no failure
            o['tried'].pop(ip, None)
            o['ok'] = True

    # -- the bridge and the switches -----------------------------------------------------------------------------------------------
    def _bridge_start(self, bridge, wg, cur, k, e):
        f = e.f
        ch, frm, to = f.get('channel'), f.get('from'), f.get('to')
        if self.bridge_at(e) == 'off':
            self.find('B-OFF', 'product', e, 'VPN-OWN-175 while the bridge setting is off')
        if ch in bridge:
            self.find('B-PAIR', 'product', e, 'channel %s: a bridge starts while the bridge from %s (at %.1f) is open'
                      % (ch, bridge[ch]['from'], bridge[ch]['ev'].t), [bridge[ch]['ev']])
        self._dead_target(k, e, to)
        bridge[ch] = {'from': frm, 'to': to, 'ev': e}
        self.bknown.add(ch)
        if frm and proto_of(frm) == 'wg' and frm not in wg:
            died = cur.get(frm)
            for x in self.tick(k):
                if x.code == 'VPN-OWN-203' and x.f.get('kind') == 'bridge-start' and x.f.get('from') == frm:
                    died = x.f.get('from_server') or died
            wg[frm] = {'tried': {}, 'died': died, 'post': False, 'ev': e, 'by': 'bridge'}

    def _bridge_end(self, bridge, tid, e):
        for ch, b in list(bridge.items()):
            if b['from'] == tid:
                del bridge[ch]
                return
        chs = [c for c, m in self.members.items() if tid in m]
        if not self.fragment and chs and all(c in self.bknown for c in chs):
            self.find('B-PAIR', 'logging', e, 'VPN-OWN-159 bridge=end for %s with no open bridge from it' % tid)
        self.bknown.update(chs)

    def _switch(self, bridge, wg, ov, primary, cur, k, e):
        f = e.f
        ch, frm, to = f.get('channel'), f.get('from'), f.get('to')
        self._dead_target(k, e, to)
        b = bridge.get(ch)
        if f.get('bridge') == 'back':
            if b is None:
                if not self.fragment and ch in self.bknown:
                    self.find('B-PAIR', 'logging', e, 'channel %s: 034 bridge=back with no open bridge' % ch)
                self.bknown.add(ch)
            elif b['from'] != to:
                self.find('B-PAIR', 'product', e, 'channel %s: the bridge from %s goes back to %s' % (ch, b['from'], to), [b['ev']])
            bridge.pop(ch, None)
            # a12-112 (Fable stage 4: G-WG on the reserve's maintenance): the bridge member that died and handed the LAN back is the RESERVE
            # from here on - its repairs are the reserve's maintenance (like reserve()), not the golden walk of a failed carrier
            for st in (wg.get(frm), ov.get(frm)):
                if st is not None:
                    st['post'] = True
        else:
            if b is not None:
                bridge.pop(ch, None)
            w = wg.get(frm) if frm else None
            o = ov.get(frm) if frm else None
            walk = w if w is not None else o
            other = proto_of(frm) != proto_of(to)
            ended = any(x.code in ('VPN-OWN-159', 'VPN-OWN-073') and x.f.get('tunnel') == frm for x in self.tick(k))  # its walk end in this tick
            if (walk is not None and not walk['post'] and not walk.get('ok') and other and f.get('leave') != 'true' and primary.get(ch) != to
                    and b is None and (w is None or w['by'] != 'attempt') and not ended):
                if w is not None and self.servers.get(frm) and self.servers[frm] <= set(w['tried']) | {w['died']}:
                    self.find('P-ORDER', 'logging', e, 'channel %s moves %s -> %s after EVERY server of %s was tried (%d), but no walk end '
                              '(VPN-OWN-159 / 073) was logged' % (ch, frm, to, frm, len(self.servers[frm])), [walk['ev']])
                    wg.pop(to, None)
                    return
                self.find('P-ORDER', 'product', e, 'channel %s moves %s -> %s (other protocol) before VPN-OWN-159 of %s (walk open since '
                          '%.1f, %d tried)' % (ch, frm, to, frm, walk['ev'].t, len(walk['tried'])), [walk['ev']])
        wg.pop(to, None)

    def _dead_target(self, k, e, to):
        if not to:
            return
        e_t = e.t
        for j in range(k - 1, -1, -1):
            x = self.evs[j]
            if x.seg != e.seg or e_t - x.t > 0.5:
                break
            # the target answered after the verdict (a synchronous change committed, an asynchronous one answered, an OpenVPN host up)
            if x.f.get('tunnel') == to and ((x.code == 'VPN-OWN-012' and x.f.get('phase') == 'COMMITTED' and x.f.get('async') != 'true')
                                            or x.code == 'VPN-OWN-076' or (x.code == 'VPN-OWN-290' and x.f.get('ok') == 'true')):
                return
            if x.code in DEAD and x.f.get('tunnel') == to:
                self.find('S-DEAD', 'product', e, '%s moves the channel to %s, dead in the same tick' % (e.code, to), [x])
                return

    # -- the transition records ----------------------------------------------------------------------------------------------------
    def _t203(self, k, e, cur, primary, members, seg_t0):
        f = e.f
        kind, ch, frm, to = f.get('kind'), f.get('channel'), f.get('from'), f.get('to')
        if f.get('to_server') and to:
            cur[to] = f['to_server']
        if ch and to and kind in KINDS:
            self.carrier[ch] = to
        if kind in ('server-change', 'recovered', 'bridge-back', 'protocol-change', 'return-primary'):
            self._wg.pop(to, None)  # the channel carries on `to`: its walk (if any) found a server
        elif kind == 'walk-exhausted' and frm in self._wg:
            self._wg[frm]['post'] = True
        if kind not in KINDS:
            self.find('T-KIND', 'logging', e, 'unknown kind %r' % kind)
            return
        pr = (f.get('proto') or '').split('/')
        if len(pr) == 2 and (proto_of(frm), proto_of(to)) != (pr[0], pr[1]) and None not in (proto_of(frm), proto_of(to)):
            self.find('T-KIND', 'logging', e, 'proto=%s does not match the tunnels %s -> %s' % (f.get('proto'), frm, to))
        tk = self.tick(k)
        same = [x for x in tk if x is not e]

        def has(code, **want):
            return any(x.code == code and all(x.f.get(a) == b for a, b in want.items()) for x in same)
        if kind == 'bridge-start' and not has('VPN-OWN-175', channel=ch, to=to):
            self.find('T-KIND', 'logging', e, 'bridge-start without VPN-OWN-175 channel=%s to=%s in its tick' % (ch, to))
        if kind == 'bridge-back' and not has('VPN-OWN-034', channel=ch, to=to, bridge='back'):
            self.find('T-KIND', 'logging', e, 'bridge-back without VPN-OWN-034 bridge=back to=%s in its tick' % to)
        if kind == 'bridge-end' and not has('VPN-OWN-159', tunnel=frm, bridge='end'):
            self.find('T-KIND', 'logging', e, 'bridge-end without VPN-OWN-159 bridge=end tunnel=%s in its tick' % frm)
        if kind == 'return-primary' and not (has('VPN-OWN-063', channel=ch, to=to) or has('VPN-OWN-034', channel=ch, to=to)
                                             or any(x.code == 'VPN-OWN-075' for x in same)):
            self.find('T-KIND', 'logging', e, 'return-primary without VPN-OWN-063 / 075 / 034 to=%s in its tick' % to)
        if kind == 'server-change' and (frm != to or f.get('from_server') == f.get('to_server')):
            self.find('T-KIND', 'logging', e, 'server-change needs the same tunnel and another server')
        if kind == 'recovered' and (frm != to or f.get('from_server') != f.get('to_server')):
            self.find('T-KIND', 'logging', e, 'recovered needs the same tunnel and the same server')
        if kind == 'protocol-change' and frm == to:
            self.find('T-KIND', 'logging', e, 'protocol-change to the same tunnel')
        if kind == 'return-primary' and ch and to:
            primary[ch] = to
        try:
            sec, tried = float(f.get('seconds')), int(f.get('tried'))
        except (TypeError, ValueError):
            self.find('T-KIND', 'logging', e, 'seconds / tried missing or not numbers')
            return
        up = e.t  # the uptime clock: a transition can never be longer than the boot
        if sec < 0 or sec > up + 1:
            self.find('T-SEC', 'logging', e, 'seconds=%.1f outside 0..uptime %.1f' % (sec, up))
        if kind in ('bridge-back', 'bridge-end'):
            st = None
            for x in reversed(self.evs[:k]):
                if x.seg != e.seg:
                    break
                if x.code == 'VPN-OWN-175' and x.f.get('channel') == ch and x.f.get('phase') == 'COMMITTED':
                    st = x
                    break
            if st is not None and f.get('wan') == '0' and sec + 0.5 < e.t - st.t:
                self.find('T-SEC', 'logging', e, '%s seconds=%.1f shorter than its bridge (175 at %.1f, %.1f s ago)'
                          % (kind, sec, st.t, e.t - st.t), [st])
        if kind in ('bridge-start', 'return-primary') or f.get('wan') != '0' or f.get('again') == '1':
            return  # these count nothing / the window is not [t - seconds, t] (a WAN pause, the continuation of a walk end)
        # the window: the transition starts at the TICK clock of its verdict / first change (a synchronous attempt line is logged up to
        # SYNC s after its tick) and ends at this record - for walk-exhausted the seconds end at the walk end (159 / 073) while the
        # attempts are counted up to the record. tried must lie between the lines of the narrow and of the wide window.
        end = e.t
        if kind == 'walk-exhausted':
            for x in reversed(self.evs[:k]):
                if x.seg != e.seg:
                    break
                if x.code in ('VPN-OWN-159', 'VPN-OWN-073') and x.f.get('tunnel') == frm:
                    end = x.t
                    break
        lo_n, lo_w = end - sec - 0.05, end - sec - SYNC
        if self.fragment and (not self.evs or self.evs[0].t > lo_w):
            return  # the window begins before the fragment
        if lo_w < seg_t0 - 0.5:
            return
        mem = set(members.get(ch, ())) | {frm, to}
        # -110 (fix/a12-110-stats-fsck, integration of -110): a record that carries tried_wg is counted the -110 way by ov_trans - the
        # 012 / 074 of an OpenVPN tunnel (ovpn=true / proto ovpn) is no attempt, an OpenVPN attempt is its 290; a -109 record (no
        # tried_wg: the real stand traces of the fixtures) keeps the -109 model (every 012 / 074 line of the channel)
        v110 = 'tried_wg' in f
        n_ours = w_ours = n_real = w_real = 0
        win = []
        for x in self.evs[:k]:
            if x.seg != e.seg or x.t < lo_w:
                continue
            xt = x.f.get('tunnel')
            if xt not in mem:
                continue
            narrow = x.t >= lo_n
            if x.code in ('VPN-OWN-012', 'VPN-OWN-074') and x.f.get('probe') == 'true':
                continue  # a12-111 F5: a bridge probe (one per OpenVPN gap) is no attempt of the walk - ov_trans does not count it
            if x.code in ('VPN-OWN-012', 'VPN-OWN-074'):
                if not (v110 and (x.f.get('ovpn') == 'true' or proto_of(xt) == 'ovpn')):
                    w_ours += 1
                    n_ours += narrow
                win.append(x)
                if proto_of(xt) == 'wg' and x.f.get('server'):
                    w_real += 1
                    n_real += narrow
            elif x.code == 'VPN-OWN-290' and xt in ((frm,) if kind == 'bridge-end' else (frm, to)):
                # a12-112 (Fable stage 4, K110-2 family: seeds 293 / 897 / 2629 / 2995 / 5283): a bridge end records the walk of the WALKED
                # member (tried_wg / tried_ovpn of frm, ov_trans); the bridge member's own attempt in that tick is no attempt of that walk
                w_real += 1
                n_real += narrow
                if v110:
                    w_ours += 1
                    n_ours += narrow
                win.append(x)
        if not n_ours <= tried <= w_ours:
            self.find('T-TRIED', 'logging', e, 'tried=%d but %d..%d attempt lines (012/074) of the channel %s in its window'
                      % (tried, n_ours, w_ours, sorted(mem)), win[-12:])
        elif not n_real <= tried <= w_real:
            waits = [x for x in win if x.code == 'VPN-OWN-012' and not x.f.get('server')]
            self.find('T-REAL', 'logging', e, 'tried=%d counts attempt LINES; the real attempts (WG 012 server= + OpenVPN 290 of %s/%s) '
                      'are %d..%d%s' % (tried, frm, to, n_real, w_real,
                                        ('; counted non-attempt lines: %d (012 live=wait/pending of OpenVPN)' % len(waits)) if waits else ''),
                      win[-12:])

    # -- USB stick and hold country ------------------------------------------------------------------------------------------------
    def _usb(self, lost, e):
        dev = e.f.get('dev') or '-'
        c = e.code
        if c in ('VPN-OWN-397', 'VPN-OWN-400', 'VPN-OWN-401'):
            lost.setdefault(dev, e)
        elif c == 'VPN-OWN-492':
            p = lost.get(dev)
            if p is None and not self.fragment:
                self.find('U-ORDER', 'logging', e, 'VPN-OWN-492 (stick back) with no loss before it')
            elif p is not None and e.f.get('was') and e.f['was'] != p.code:
                self.find('U-ORDER', 'logging', e, 'VPN-OWN-492 was=%s but the loss was %s' % (e.f['was'], p.code), [p])
            lost.pop(dev, None)
            lost['_back_' + dev] = e
        elif c == 'VPN-OWN-396':
            p = lost.get(dev)
            if p is not None:
                nxt = [x for x in self.evs if x.seg == e.seg and x.code == 'VPN-OWN-492' and abs(x.t - e.t) <= TICK]
                if not nxt:
                    self.find('U-ORDER', 'logging', e, 'the stick is used again (396) after %s with no VPN-OWN-492' % p.code, [p])
                    lost.pop(dev, None)

    def _hold(self, hold, e):
        ch = e.f.get('channel') or '-'
        h = hold.get(ch)
        if e.code == 'VPN-OWN-194':
            hold[ch] = {'state': 'wait', 'ev': e}
        elif e.code == 'VPN-OWN-195':
            if (h is None or h['state'] not in ('wait', 'left')) and not self.fragment:
                self.find('H-ORDER', 'product', e, 'channel %s left its country (195) with no wait (194) before' % ch)
            hold[ch] = {'state': 'left', 'ev': e}
        else:
            if h is None and not self.fragment:
                self.find('H-ORDER', 'product', e, 'channel %s back home (196) with no wait / leave before' % ch)
            hold.pop(ch, None)


def check_lines(name, lines, hints=None, fragment=False):
    evs, h = load_lines(lines)
    h.update(hints or {})
    return Checker(name, evs, h, fragment).run(), len(evs)


_EVSTR = re.compile(r'^\s*\d+(?:\.\d+)?\s+VPN-OWN-\d{3}\b')


def jsonl_windows(path):
    """A harness run file (runs/run-*.jsonl): the event windows it carries. events_tail lists are contiguous windows (all rules,
    fragment mode); other lists are a judge's selection (only the golden-rule attempt rules see them)."""
    out = []

    def walk(x, key):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(v, k)
        elif isinstance(x, list):
            ls = [y for y in x if isinstance(y, str) and _EVSTR.match(y)]
            if ls:
                out.append((key, ls))
            for y in x:
                if not isinstance(y, str):
                    walk(y, key)
    with open(path, encoding='utf-8', errors='replace') as fh:
        for raw in fh:
            try:
                walk(json.loads(raw), None)
            except ValueError:
                continue
    return out


SELECTION_RULES = ('G-WG', 'G-OV', 'LOG-N')


def check_path(path, fragments=True):
    """-> (findings, files, events). A directory = every *.log / *.txt / *.jsonl / *.trace below it (.trace = the fixtures)."""
    files = []
    if os.path.isdir(path):
        for root, _, names in os.walk(path):
            for n in sorted(names):
                if n.endswith(('.log', '.txt', '.jsonl', '.trace')):
                    files.append(os.path.join(root, n))
    else:
        files = [path]
    found, nf, ne = [], 0, 0
    for p in sorted(files):
        if p.endswith('.jsonl'):
            if not fragments:
                continue
            ws = jsonl_windows(p)
            seen = set()
            for i, (key, ls) in enumerate(ws):
                sig = tuple(ls)
                if sig in seen:
                    continue
                seen.add(sig)
                r, n = check_lines('%s#%s%d' % (p, key or 'w', i), ls, fragment=True)
                if key != 'events_tail':
                    r = [x for x in r if x['rule'] in SELECTION_RULES]
                found += r
                ne += n
            nf += 1 if ws else 0
            continue
        with open(p, encoding='utf-8', errors='replace') as fh:
            lines = fh.read().splitlines()
        if not any(_EVSTR.match(x) for x in lines):
            continue
        r, n = check_lines(p, lines)
        found += r
        ne += n
        nf += 1
    return found, nf, ne


def main(argv):
    js = '--json' in argv
    frag = '--no-fragments' not in argv
    paths = [a for a in argv if not a.startswith('--')]
    allf, nf, ne = [], 0, 0
    for p in paths:
        f, a, b = check_path(p, frag)
        allf += f
        nf += a
        ne += b
    if js:
        print(json.dumps({'files': nf, 'events': ne, 'findings': allf}, indent=1, ensure_ascii=False))
    else:
        for x in allf:
            print('%-8s %-8s %s:%d  %s' % (x['rule'], x['sev'], x['file'], x['line'], x['msg']))
            for ln in x['lines']:
                print('           | ' + ln[:220])
        by = {}
        for x in allf:
            by[(x['rule'], x['sev'])] = by.get((x['rule'], x['sev']), 0) + 1
        print('TRACES: %d files, %d events, %d findings %s' % (nf, ne, len(allf), sorted(by.items())))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
