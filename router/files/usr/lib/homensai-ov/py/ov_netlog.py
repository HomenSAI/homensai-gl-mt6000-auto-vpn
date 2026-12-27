# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 stick week (owner 01.12 ~16:05 «через неделю дам флешку на анализ ... особенно потеря интернета»; ~16:15
«В Telegram — вариант: ТОЛЬКО когда исчезает интернет ... сколько раз пропадал, как вела себя система, как переключала, через какое время
он появился и какие шаги были выполнены»): the INTERNET-LOSS RECORDER (pure functions, no I/O; it only observes, never decides).
Lua twin: lua/ov_netlog.lua (shared cases tests/test_ov_netlog111.py + tests/ov_driver_netlog111.lua).

The router-side reachability signal: every daemon tick probes the carrier of every channel (the pair and the lanes; with the bridge the
carrier IS the bridge member) - `ok` = the probe through the channel's current carrier answered in this tick (ov_main.trans_view). An
EPISODE of a channel opens when its carrier gave no answer for >= OPEN_S s (the start = the time of the last answer: what the LAN felt)
and ends at the first answer (end 'answer'), or when the mode leaves «on» (end 'gl': the LAN is handed to GL; 'off': the mode is off or
the channel is gone). A channel with no answer since the daemon started (or since the mode came back on) opens nothing until it answered
once (its history is unknown - like ov_trans' taint). An episode shorter than net_min_s is a BLIP (VPN-OWN-676, counted, never its own
Telegram message); a longer one is a LOSS (VPN-OWN-670 with the duration, the cause class, the steps). While an episode is open the
module's own journal lines of interest are kept as its STEPS (feed(): which servers / protocols were tried, the bridge, the reserve
provider, GL, the WAN), at most STEPS_HEAD first + STEPS_TAIL last, the rest counted ('more').

The cause class (cause()) - by precedence, from the facts of the episode: gl (the LAN was handed to GL) > wan (WAN-down verdicts for at
least half of the episode, a WAN code, a kernel link-down line) > user (the owner changed something meanwhile) > auth (the provider
refused the login / the login pace / the sessions) > provider (the reserve provider stepped in) > all-dead (no server of the channel
answered) > kernel (tx timeout / out of memory / panic / conntrack full / the frame engine) > server (the carrier's server was judged dead)
> dns > restart (the daemon did not observe at least half of the episode, a crash loop) > unknown. `code` = the first code of that class.

Telegram (owner 01.12 ~16:15): a finished loss (and an episode ended by the handover to GL) is told AFTER it ended (during the loss there
is no internet; nothing ever goes past the VPN) - the notice kind 'net-loss' (ov_main.notice_kind), never held by the generic hourly
limiter; the recorder's own budget tell(): at most `cap` (tg_max_hour) notices per hour, the episodes over it stay untold and the next
allowed notice carries ALL untold ones (VPN-OWN-672, a fold) - nothing is lost.

Kernel lines (klog_kind / klog_take): the new kernel lines the network watchdog already reads every tick (/dev/kmsg, ov_netwd.Kmsg) of
the kinds that explain an outage (link, txto, oom, ct, flash, usb, hnat, panic, segv) -> VPN-OWN-673, at most KLOG_MAX per kind per
KLOG_WIN s (the rest counted and said with the next one). Syslog excerpts (syslog_pick / syslog_take): `logread -l SYS_READ` filtered to
the tags that explain an outage, cleaned of anything secret-like, at most SYS_LINES lines, at most SYS_HOUR excerpts an hour (at a loss,
at its end, at a daemon restart) -> VPN-OWN-674 + `syslog <id> <text>` journal lines.

Files: <ram>/netloss.json (state(): the trackers, the open episodes, the last KEEP finished ones, the last BLIPS blips, the Telegram
budget, the day counters - RAM, written when it changes) and <conf>/netloss-hist.json (hist_add(): one row per finished episode / blip
for «№ за сутки / за неделю», the last HIST_DAYS days, at most HIST_MAX rows; written at most HIST_WRITES times an hour).
API: new() clean(x) step(s, now, wall, obs, cfg) -> [ev]  feed(s, now, code, fields)  cause(ep)  tell(s, now, cap)  day_key(wall)
     lost_fields(ep, obs, now) back_fields(ep, tell_id) blip_fields(ep) day_fields(day, ch, d) view(s, obs)  hist_clean(x) hist_add(h, ep, kind, wall)
     klog_kind(line) klog_take(s, kind, now) klog_line(line) syslog_win(s, eid, now, wall) syslog_pick(text, win) syslog_take(s, now) secs(ds) min_s(v)"""
import math
import re
import time

import ov_codes

VERSION = 1
FILE = 'netloss.json'  # <ram>
HIST_FILE = 'netloss-hist.json'  # <conf>
OPEN_S = 3  # s without an answer = an episode (its start is the last answer)
MIN_S = (3, 300, 10)  # net_min_s: min, max, default - shorter episodes are blips
KEEP = 30  # finished episodes kept in netloss.json
BLIPS = 50
STEPS_HEAD, STEPS_TAIL = 12, 12
STEP_TXT = 100  # characters of one step's fields
# a12-111 rc3 (stand -111 rc2 02:29, tgloss111 T3: a 90 s WAN cut said cause 'restart' gap_s 69 wan_s 36): a tick DURING a loss is slow
# (the probes run to their timeout, the WAN check pings and connects outside the VPN: ~5..9 s on the MT3000) - it still observed the
# whole time since the previous tick (its own verdicts cover it). Not observed = only a pause longer than OBS_GAP between two ticks of ONE
# daemon (a stalled tick) or the pause across a daemon restart (obs 'fresh': the first observation of a new daemon process)
OBS_GAP = 30  # s
# a13-143 (MT3000 field log 19.12.2026 03:21, version -142: a 22.5 s WAN drop of the uplink apclix0, VPN-OWN-060 .. 061 in the journal,
# recorded as VPN-OWN-670 cause=unknown wan_s=0): an episode starts at the last answer, but it OPENS only at the tick >= OPEN_S s later
# (with 1 s ticks: the second tick without an answer). The ticks in between (the tracker's flag 'f') saw the outage too - their WAN verdict
# and the journal lines said meanwhile (VPN-OWN-060 is said ONCE per WAN outage, note_once, in the first tick without an answer) belong to
# the episode: kept as PRE facts (the tracker's 'pw' / 'pg' seconds, the recorder's 'pre' lines, at most PRE_MAX) and given to the episode
# when it opens; the opening tick's own WAN verdict counts too (its interval lies inside the episode). Never a new episode, never a decision.
PRE_MAX = 12
# a13-157 (MT6000 field log 22, 24, 26 and 27.12.2026 ~05:45: the uplink was gone for 9..25 s): the line went during a slow tick whose
# channels had answered at its start, so VPN-OWN-060 was said 5..8 s after the last answer while no channel was pending yet - dropped, and
# VPN-OWN-670 said cause=unknown / server. The last line «no WAN» is remembered (s['wl'], wants() lets it through) and belongs to the episode
# whose last answer is not younger than the line. An answer after the line = that outage is over: a later loss never takes it.
TG_WIN = 3600
HIST_DAYS, HIST_MAX, HIST_WRITES = 8, 600, 12
KLOG_WIN, KLOG_MAX = 600, 5
SYS_READ, SYS_LINES, SYS_HOUR, SYS_LEN = 300, 30, 6, 200
DAYS_KEEP = 3  # day counters kept in RAM
INT_MAX = 2147483647
# stick week 2 (owner 01.12): the return to GL in progress / the LAN held until GL's VPN answers - the LAN is still dark: an open episode
# stays open (its duration includes the hold); the mode «off» = GL carries the LAN: the episode ends with end 'gl'
HOLD_MODES = ('restoring', 'hold')
GL_MODES = ('off',)


def C(key):
    return ov_codes.code(key)


def _keys(keys):
    return frozenset(C(k) for k in keys)


# the cause classes: (class, code keys) - the order of this table is NOT the precedence (see PRECEDENCE)
CLASSES = (
    ('wan', ('OWN-WAN-DOWN', 'OWN-WAN-WAIT')),
    ('user', ('OWN-SETTING-SAVED', 'OWN-EDIT-ADDED', 'OWN-EDIT-REMOVED', 'OWN-EDIT-ORDER', 'OWN-STORE-SAVED', 'OWN-LANE-ONOFF',
              'OWN-MODE-OFF-SAVED', 'OWN-STOP-OFF', 'OWN-LANE-REMOVED', 'OWN-ACCOUNT-REMOVED')),
    ('auth', ('OWN-OVPN-AUTH-FAILED', 'OWN-OVPN-AUTH-PAUSE', 'OWN-OVPN-AUTH-EXCLUDED', 'OWN-OVPN-AUTH-ACCOUNT', 'OWN-OVPN-LOGIN-PACE',
              'OWN-OVPN-LOGIN-GAP', 'OWN-OVPN-ACCT-SESSIONS', 'OWN-OVPN-SESSION-GAP', 'OWN-PROVIDER-SESSION-LIMIT')),
    ('provider', ('OWN-PROVIDER-FAILOVER', 'OWN-PROVIDER-EXHAUSTED', 'OWN-PROVIDER-BRIDGE', 'OWN-PROVIDER-RESERVE-DOWN',
                  'OWN-PROVIDER-ALL-DEAD', 'OWN-LANE-RESERVE')),
    ('all-dead', ('OWN-ALL-DEAD', 'OWN-WALK-DONE', 'OWN-SERVER-EXHAUSTED', 'OWN-OVPN-NO-CANDIDATE')),
    ('kernel', ('OWN-NETWD-HANG',)),
    ('server', ('OWN-PROBE-FAIL', 'OWN-HANDSHAKE-NO-TRAFFIC', 'OWN-TX-NO-RX', 'OWN-QUALITY-FAIL', 'OWN-TUNNEL-SLOW', 'OWN-OVPN-PING-RESTART',
                'OWN-OVPN-TLS-ERROR', 'OWN-OVPN-PROBE-FAIL', 'OWN-OVPN-FATAL', 'OWN-OVPN-TX-NO-RX', 'OWN-OVPN-EXT-DEATH', 'OWN-LANE-DOWN')),
    ('dns', ('OWN-DNS-FAIL', 'OWN-LANE-DNS-FAIL', 'OWN-NET-DNS')),
    ('gl', ('OWN-GL-FAILOVER-ACTIVE', 'OWN-GL-RETAKEN', 'OWN-GL-RESTORE', 'OWN-RESTORE-STARTED', 'OWN-GL-HOLD')),
    ('restart', ('OWN-DAEMON-CRASHLOOP', 'OWN-DAEMON-REARM', 'OWN-DAEMON-DEAD')),
)
PRECEDENCE = ('gl', 'wan', 'user', 'auth', 'provider', 'all-dead', 'kernel', 'server', 'dns', 'restart')
CAUSES = PRECEDENCE + ('unknown',)
KLOG_CLASS = {'link': 'wan', 'txto': 'kernel', 'oom': 'kernel', 'ct': 'kernel', 'hnat': 'kernel', 'panic': 'kernel'}
_CLASS_OF = {}
for _cl, _ks in CLASSES:
    for _k in _ks:
        _CLASS_OF[C(_k)] = _cl
# the provider took the server out of service (VPN-OWN-681 OWN-SERVER-RETIRED) / changed its key (VPN-OWN-690 OWN-SERVER-KEY-CHANGED; branch
# fix/a12-111-codes-review): by NUMBER - this table must not fail while the code rows arrive with their own branch
for _c in ('VPN-OWN-681', 'VPN-OWN-690', 'VPN-OWN-692'):  # + 692: the provider changed its address (Nano, autopool-low)
    _CLASS_OF[_c] = 'server'
# the step codes (besides every class code above): the walk, the switches, the bridge, the returns, the WAN back, the kernel lines
STEP_EXTRA = ('OWN-SERVER-CHANGE', 'OWN-LANE-OTHER-COUNTRY', 'OWN-CHANNEL-SWITCH', 'OWN-BRIDGE', 'OWN-ONLINE-MOVE', 'OWN-TRANSITION', 'OWN-RECOVERED',
              'OWN-WAN-BACK', 'OWN-TUNNEL-RESTART', 'OWN-OVPN-CONNECTED', 'OWN-OVPN-SWITCH', 'OWN-OVPN-HOST-PAUSE', 'OWN-OVPN-HOST-TRY',
              'OWN-OVPN-PROBE', 'OWN-OVPN-PROBE-SKIP', 'OWN-OUTAGE-GUARD', 'OWN-RETURN-PRIMARY', 'OWN-RESTORED', 'OWN-PROVIDER-RETURN',
              'OWN-PROVIDER-RETURN-FLAP', 'OWN-PROVIDER-RESERVE-READY', 'OWN-PROVIDER-SESSION-SWAP', 'OWN-PROVIDER-RESTORED',
              'OWN-LANE-RESERVE-BACK', 'OWN-LANE-HOME', 'OWN-KLOG', 'OWN-CLOCK-JUMP', 'OWN-TICK-LATE', 'OWN-HOLD-WAIT', 'OWN-DNS-UP',
              'OWN-WARM-OK', 'OWN-WARM-FAIL', 'OWN-BRIDGE-INACTIVE', 'OWN-BRIDGE-FLAP', 'OWN-BRIDGE-BUDGET', 'OWN-SERVER-BLOCKED',
              'OWN-NET-DNS-BACK', 'OWN-OFFLOAD-STATE')  # a12-111 stick week 2
STEPS = frozenset(_CLASS_OF) | _keys(STEP_EXTRA)
TRY = _keys(('OWN-SERVER-CHANGE', 'OWN-LANE-OTHER-COUNTRY', 'OWN-OVPN-HOST-TRY'))
OWN = _keys(('OWN-NET-LOST', 'OWN-NET-BACK', 'OWN-NET-DAY', 'OWN-NET-FOLDED', 'OWN-SYSLOG', 'OWN-BOOT-PREV', 'OWN-NET-BLIP'))
WAN_SAID = C('OWN-WAN-DOWN')  # a13-157: the module's own verdict «no WAN» (never a kernel line: a LAN port's link is no WAN; never WAN-WAIT)
STEP_FIELDS = ('kind', 'channel', 'tunnel', 'server', 'from', 'to', 'from_server', 'to_server', 'proto', 'seconds', 'tried', 'phase',
               'why', 'reason', 'provider', 'country', 'live', 'async', 'again', 'bridge', 'wan', 'leave', 'n', 'alive', 'dead', 'refused',
               'line')
_SAFE = re.compile(r'[^A-Za-z0-9_.:/,+-]')

# kernel lines: (kind, needles in the lower-case line); the first kind that matches wins
KLOG = (('txto', ('transmit timed out', 'tx timeout', 'fe reset')),
        ('oom', ('out of memory', 'oom-kill', 'invoked oom-killer', 'page allocation failure')),
        ('panic', ('kernel panic', 'oops:', 'call trace', 'soft lockup', 'hard lockup', 'self-detected stall', 'watchdog: bug')),
        ('ct', ('nf_conntrack: table full', 'nf_conntrack: expectation table full')),
        ('hnat', ('hnat', 'mtk_ppe', 'ppe:')),
        ('flash', ('ubifs error', 'ubi error', 'ubifs warning', 'squashfs error', 'jffs2', 'mmcblk0', 'mmc0: error', 'remounting filesystem read-only')),
        ('usb', ('usb disconnect', 'reset high-speed usb', 'reset superspeed usb', 'over-current', 'usb-storage')),
        ('link', ('link is down', 'link is up', 'link down', 'link up', 'carrier lost', 'nic link')),
        ('segv', ('segfault at', 'unhandled page fault', 'killed process')))
LINK_PORTS = ('eth', 'lan', 'wan', 'port', 'dsa', 'mt753', 'switch')
# syslog tags (lower case, in the line) that explain an outage; dnsmasq only with a failure word
SYS_TAGS = ('netifd', 'kernel', 'udhcpc', 'odhcp6c', 'openvpn', 'procd', 'homensai', 'gl_', 'gl-', 'mwan3', 'kmwan', 'firewall', 'fw4',
            'chronyd', 'ntpd', 'sysntpd', 'rtp2', 'tunnel-switch', 'vpn-failover', 'vpn-client', 'wireguard', 'pppd', 'modem')
SYS_FAIL = ('fail', 'error', 'refused', 'timeout', 'timed out', 'unreachable')
SECRET_NAMES = ('password', 'passwd', 'pass', 'token', 'secret', 'private_key', 'private-key', 'privatekey', 'psk', 'preshared_key',
                'presharedkey', 'api_key', 'apikey', 'bearer', 'cookie')
SECRET_EQ = ('key', 'auth', 'pin', 'sig')  # only as NAME=value (an «AUTH: ... AUTH_FAILED» line of OpenVPN stays readable)
_LONG = re.compile(r'[A-Za-z0-9+/=_-]+')
_PRINT = re.compile(r'[^\x20-\x7e]')


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _str(v):
    return v if isinstance(v, str) and v != '' else None


def _id(v):
    """a module id (tunnel / server / channel) for the files: [A-Za-z0-9_.:-], at most 32 characters"""
    if not isinstance(v, str) or v == '':
        return None
    return ''.join(ch if ('a' <= ch <= 'z' or 'A' <= ch <= 'Z' or '0' <= ch <= '9' or ch in '_.:-') else '_' for ch in v)[:32]


def tenths(x):
    """seconds -> tenths of a second (int, rounded half up)"""
    return int(math.floor(x * 10 + 0.5))


def secs(ds):
    """tenths of a second -> '41.3' (the journal and the files: the same text in both twins)"""
    ds = ds if _int(ds) and ds >= 0 else 0
    return '%d.%d' % (ds // 10, ds % 10)


def min_s(v):
    """the setting net_min_s -> an int within MIN_S (anything else = the default)"""
    return v if _int(v) and MIN_S[0] <= v <= MIN_S[1] else MIN_S[2]


def day_key(wall):
    """a synchronised wall time (s) -> 'YYYY-MM-DD' (UTC) | None"""
    if not _num(wall) or wall <= 0:
        return None
    return time.strftime('%Y-%m-%d', time.gmtime(int(wall)))


def new():
    return {'v': VERSION, 'seq': 0, 'told': 0, 'open': {}, 'items': [], 'blips': [], 'trk': {}, 'tg': [], 'days': {}, 'day': None,
            'klog': {}, 'sys': [], 'hw': []}


def _list_of(v, pred):
    return [x for x in v if pred(x)] if isinstance(v, list) else []


def clean(x):
    """A read netloss.json -> a valid state (a damaged / foreign file = a new one; the ids go on from 'seq')."""
    s = new()
    if not isinstance(x, dict) or x.get('v') != VERSION:
        return s
    for k in ('seq', 'told'):
        if _int(x.get(k)) and 0 <= x[k] <= INT_MAX:
            s[k] = x[k]
    if isinstance(x.get('open'), dict):
        for k, v in x['open'].items():
            if _id(k) == k and isinstance(v, dict) and _int(v.get('id')) and _num(v.get('u0')) and isinstance(v.get('from'), dict):
                e = dict(v, ch=k)
                e['steps'] = v['steps'] if isinstance(v.get('steps'), list) else []
                e['cz'] = v['cz'] if isinstance(v.get('cz'), dict) else {}
                for n in ('wan_s', 'gap_s', 'tried', 'bridge', 'more'):
                    e[n] = v[n] if _int(v.get(n)) else 0
                for n in ('mem', 'load', 't203'):
                    e[n] = v[n] if _int(v.get(n)) else None
                s['open'][k] = e
    s['items'] = _list_of(x.get('items'), lambda e: isinstance(e, dict) and _int(e.get('id')))[-KEEP:]
    s['blips'] = _list_of(x.get('blips'), lambda e: isinstance(e, list) and len(e) == 3)[-BLIPS:]
    if isinstance(x.get('trk'), dict):
        s['trk'] = {k: {'ok': v.get('ok') if _num(v.get('ok')) else None, 't': v.get('t') if _num(v.get('t')) else None}
                    for k, v in x['trk'].items() if _id(k) == k and isinstance(v, dict)}
        for k in s['trk']:
            if x['trk'][k].get('f') is True:
                s['trk'][k]['f'] = True  # rc3: a tick without an answer since the last answer
            if _id(x['trk'][k].get('c')) is not None and _id(x['trk'][k]['c']) == x['trk'][k]['c']:
                s['trk'][k]['c'] = x['trk'][k]['c']  # rc3b: the carrier of the last answer
    for k in ('tg', 'sys', 'hw'):
        s[k] = _list_of(x.get(k), _num)
    if isinstance(x.get('days'), dict):
        for d, v in x['days'].items():
            if isinstance(d, str) and re.match(r'[0-9]{4}-[0-9]{2}-[0-9]{2}\Z', d) and isinstance(v, dict):
                s['days'][d] = {c: r for c, r in v.items() if _id(c) == c and isinstance(r, list) and len(r) == 5 and all(_int(y) for y in r)}
    s['day'] = x.get('day') if isinstance(x.get('day'), str) and x.get('day') in s['days'] else None
    if isinstance(x.get('klog'), dict):
        s['klog'] = {k: v for k, v in x['klog'].items() if isinstance(k, str) and isinstance(v, dict)}
    b = x.get('boot_ep')
    if isinstance(b, dict) and _int(b.get('w0')) and b['w0'] > 0:
        s['boot_ep'] = b
    return s


def _tun(c):
    """a channel of the observation -> {'t', 's', 'p'} of its carrier"""
    return {'t': _id(c.get('carrier')), 's': _id(c.get('server')), 'p': c.get('proto') if c.get('proto') in ('wg', 'ovpn') else None}


def _day(s, ch):
    d = s['days'].get(s['day']) if s.get('day') else None
    if d is None:
        return None
    if ch not in d:
        d[ch] = [0, 0, 0, 0, 0]  # observed ds, lost ds, losses, the longest ds, blips
    return d[ch]


def _open(s, ch, c, now, wall, obs):
    t = s['trk'][ch]
    s['seq'] += 1
    u0 = t['ok']
    ep = {'id': s['seq'], 'ch': ch, 'role': 'pair' if c.get('role') == 'pair' else 'lane', 'u0': tenths(u0) / 10.0,
          'w0': int(math.floor(wall - (now - u0))) if _num(wall) and wall > 0 else 0, 'from': _tun(c), 'wan_s': 0, 'gap_s': 0,
          'tried': 0, 'bridge': 1 if obs.get('bridge') else 0, 'steps': [], 'more': 0, 'cz': {}, 't203': None,
          'mem': obs.get('mem') if _int(obs.get('mem')) else None, 'load': obs.get('load') if _int(obs.get('load')) else None,
          'b': (obs.get('boot') or '')[:8] or None}
    s['open'][ch] = ep
    return ep


def _pre(s, ep, t, tw, tg):
    """a13-143: the episode that opens now takes its PRE facts - the WAN / not-observed seconds of the ticks since its start (the last
    answer) and of this tick, the journal lines said since its start"""
    ep['wan_s'] += (t.pop('pw', None) or 0) + tw
    ep['gap_s'] += (t.pop('pg', None) or 0) + tg
    pre = s.get('pre') or []
    w = s.get('wl')
    if isinstance(w, dict) and _num(w.get('u')) and w['u'] > ep['u0'] and not any(x is w for x in pre):  # the same tenth = the answer won
        pre = sorted([w] + [x for x in pre if isinstance(x, dict) and _num(x.get('u'))], key=lambda x: x['u'])
    for x in pre:
        if isinstance(x, dict) and _num(x.get('u')) and x['u'] >= ep['u0']:
            _step_of(ep, x)


def _close(s, ep, now, wall, c, end, min_ds):
    ch = ep['ch']
    s['open'].pop(ch, None)
    u1 = tenths(now) / 10.0
    ep['u1'] = u1
    ep['w1'] = int(math.floor(wall)) if _num(wall) and wall > 0 else 0
    ep['ds'] = max(0, tenths(now) - tenths(ep['u0']))
    ep['end'] = end
    ep['to'] = _tun(c) if c is not None and end == 'answer' else None
    if ep.get('t203') is not None:
        ep['tried'] = max(ep['tried'], ep['t203'])
    d = _day(s, ch)
    if end == 'answer' and ep['ds'] < min_ds * 10:
        s['blips'] = (s['blips'] + [[ep['w0'], ep['ds'], ch]])[-BLIPS:]
        if d is not None:
            d[4] += 1
        return 'blip'
    ep['cause'], ep['code'] = cause(ep)
    out = {k: v for k, v in ep.items() if k not in ('cz', 't203')}
    s['items'] = (s['items'] + [out])[-KEEP:]
    if d is not None:
        d[1] += ep['ds']
        d[2] += 1
        d[3] = max(d[3], ep['ds'])
    return 'back'


def step(s, now, wall, obs, cfg=None):
    """One daemon tick (after the probes were judged). obs = None or {'mode'} without 'chans' (the module does not observe: the mode is
    not «on») | {'mode': 'on', 'chans': {ch: {'role', 'carrier', 'server', 'proto', 'ok'}}, 'wan': True | False | None (this tick's WAN
    verdict, None = not asked: every probe answered), 'bridge', 'route', 'link', 'mem', 'load', 'ct', 'last', 'boot'}.
    cfg = {'min_s'}. -> [ev]: ['lost', ep] | ['back', ep] | ['blip', ep] | ['day', day, {ch: [obs, lost, n, max, blips]}].
    obs 'fresh' True = the first observation of a new daemon process: the pause since the predecessor's last tick was not observed.
    rc3 (stand -111 rc2 02:28, tgloss111 T2: a 6 s cut gave no blip): a short loss may fall into ONE slow tick without an answer (the
    probes to their timeout + the WAN check outside the VPN) - the next tick already answers. An answer after a tick without one, when
    the last answer is >= OPEN_S s old, is the same episode found late: it opens and ends in this tick (a blip or a loss)."""
    cfg = cfg if isinstance(cfg, dict) else {}
    mds = min_s(cfg.get('min_s'))
    obs = obs if isinstance(obs, dict) else {}
    ev = []
    dk = day_key(wall)
    if dk is not None and dk != s.get('day'):
        if s.get('day') and s['days'].get(s['day']):
            ev.append(['day', s['day'], s['days'][s['day']]])
        s['days'][dk] = s['days'].get(dk) or {}
        s['day'] = dk
        for k in sorted(s['days'])[:-DAYS_KEEP]:
            s['days'].pop(k, None)
    chans = obs.get('chans') if obs.get('mode') == 'on' and isinstance(obs.get('chans'), dict) else None
    if chans is None:
        s['trk'] = {}
        s.pop('pre', None)
        if obs.get('mode') in HOLD_MODES:
            return ev  # the LAN is not given to GL yet (the return / the hold): the open episodes go on
        end = 'gl' if obs.get('mode') in GL_MODES else 'off'
        for ch in sorted(s['open']):
            ep = s['open'][ch]
            ev.append([_close(s, ep, now, wall, None, end, mds), ep])
        s['trk'] = {}
        return ev
    for ch in sorted(s['open']):
        if ch not in chans:
            ep = s['open'][ch]
            ev.append([_close(s, ep, now, wall, None, 'off', mds), ep])
    for ch in sorted(chans):
        c = chans[ch] if isinstance(chans[ch], dict) else {}
        if _id(ch) != ch:
            continue
        b = s.get('boot_ep')
        if isinstance(b, dict) and b.get('u1') is None and c.get('ok') is True and c.get('role') == 'pair':
            b['u1'], b['ch'], b['to'] = now, ch, _tun(c)  # the LAN's first answer of this boot: the loss across the reboot ends here
        t = s['trk'].get(ch) or {'ok': None, 't': None}
        s['trk'][ch] = t
        dt = now - t['t'] if _num(t['t']) and now >= t['t'] else None
        fresh = obs.get('fresh') is True
        d = _day(s, ch)
        if d is not None and dt is not None and not fresh:
            d[0] += tenths(min(dt, OBS_GAP))
        ep = s['open'].get(ch)
        tw = tg = 0  # this tick's interval: WAN-down seconds, not observed seconds
        if dt is not None:
            if fresh or dt > OBS_GAP:
                tg = int(math.floor(dt - 1))
            if obs.get('wan') is False and not fresh:
                tw = int(math.floor(min(dt, OBS_GAP) + 0.5))
        if ep is not None:
            ep['gap_s'] += tg
            ep['wan_s'] += tw
            if obs.get('bridge'):
                ep['bridge'] = 1
            if _int(obs.get('mem')) and (ep['mem'] is None or obs['mem'] < ep['mem']):
                ep['mem'] = obs['mem']
            if _int(obs.get('load')) and (ep['load'] is None or obs['load'] > ep['load']):
                ep['load'] = obs['load']
        if c.get('ok') is True:
            # rc3b: never found late across a carrier change - ONE tick without an answer right after a switch (a planned move, the
            # return to the primary, the bridge, a server change) is the new carrier's own start (its time is VPN-OWN-203 seconds=),
            # not a loss; a miss of >= OPEN_S s seen by a tick of its own still opens below like any loss
            if (ep is None and t.get('f') is True and _num(t['ok']) and now - t['ok'] >= OPEN_S
                    and t.get('c') is not None and t.get('c') == c.get('carrier')):
                ep = _open(s, ch, c, now, wall, obs)  # rc3: found late (see the docstring)
                _pre(s, ep, t, tw, tg)
                ev.append(['lost', ep])
            if ep is not None:
                ev.append([_close(s, ep, now, wall, c, 'answer', mds), ep])
            t['ok'] = now
            t.pop('f', None)
            t.pop('pw', None)
            t.pop('pg', None)
            if _id(c.get('carrier')) is not None and _id(c['carrier']) == c['carrier']:
                t['c'] = c['carrier']
            else:
                t.pop('c', None)
        elif ep is None and _num(t['ok']) and now - t['ok'] >= OPEN_S:
            ep = _open(s, ch, c, now, wall, obs)
            _pre(s, ep, t, tw, tg)
            ev.append(['lost', ep])
            t.pop('f', None)
        elif ep is None and _num(t['ok']):
            t['f'] = True
            if tw:  # a13-143: the PRE facts (see PRE_MAX)
                t['pw'] = (t.get('pw') or 0) + tw
            if tg:
                t['pg'] = (t.get('pg') or 0) + tg
        t['t'] = now
    for ch in sorted(s['trk']):
        if ch not in chans:
            s['trk'].pop(ch)
    if not pending(s):
        s.pop('pre', None)
    b = s.get('boot_ep')
    if isinstance(b, dict) and _num(b.get('u1')) and ((_num(wall) and wall > 0) or now - b['u1'] >= BOOT_WAIT):
        ev.append(['back', _boot_close(s, now, wall)])
    return ev


BOOT_WAIT = 900  # s of uptime after the first answer: without a synchronised clock by then the loss is closed by uptime alone


def boot_open(s, prev, stop, boot=None):
    """review B L1 (owner 01.12): the first daemon of a boot - the last sign of life of the previous boot (ov_boottl alive.json {b, u, w,
    net}: written every 10 min and at an internet change) opens the loss of the LAN ACROSS the reboot / the power cut: it ends at the
    first answer of the pair in this boot (closed when the clock is synchronised: its length is wall - w). net 1 = the internet was up
    at the stamp (a power cut: the loss began within 10 min after it), 0 = it was already down (began at most at the stamp).
    -> True when opened."""
    if not isinstance(prev, dict) or not _int(prev.get('w')) or prev['w'] <= 0:
        return False
    s['boot_ep'] = {'w0': prev['w'], 'net0': 1 if prev.get('net') == 1 else 0,
                    'stop': stop if stop in ('clean', 'none', 'unknown') else 'unknown',
                    'pb': prev['b'][:8] if isinstance(prev.get('b'), str) else '', 'b': (boot or '')[:8] if isinstance(boot, str) else ''}
    return True


def _boot_close(s, now, wall):
    b = s.pop('boot_ep')
    s['seq'] += 1
    w_ans = int(math.floor(wall - (now - b['u1']))) if _num(wall) and wall > 0 else 0
    ds = (w_ans - b['w0']) * 10 if w_ans >= b['w0'] > 0 else tenths(b['u1'])
    ep = {'id': s['seq'], 'ch': b.get('ch'), 'role': 'pair', 'u0': 0.0, 'u1': tenths(b['u1']) / 10.0, 'w0': b['w0'], 'w1': w_ans, 'ds': ds,
          'end': 'answer', 'cause': 'reboot' if b['stop'] == 'clean' else 'power', 'code': C('OWN-BOOT-PREV'),
          'from': {'t': None, 's': None, 'p': None}, 'to': b.get('to'), 'wan_s': 0, 'gap_s': ds // 10, 'tried': 0, 'bridge': 0,
          'steps': [[0, C('OWN-BOOT-PREV'), 'stop=%s prev_boot=%s' % (b['stop'], b.get('pb') or '-')]], 'more': 0, 'mem': None, 'load': None,
          'b': b.get('b') or None, 'boot': 1, 'approx': 600 if b['net0'] == 1 else 0}
    s['items'] = (s['items'] + [ep])[-KEEP:]
    d = _day(s, ep['ch']) if isinstance(ep['ch'], str) else None
    if d is not None:
        d[1] += ds
        d[2] += 1
        d[3] = max(d[3], ds)
    return ep


def _txt(fields):
    out = []
    n = 0
    for p in fields or ():
        if isinstance(p, (list, tuple)) and len(p) == 2 and p[0] in STEP_FIELDS and p[1] is not None:
            v = p[1]
            v = 'true' if v is True else 'false' if v is False else '%d' % v if _num(v) and v == math.floor(v) and abs(v) <= INT_MAX \
                else v if isinstance(v, str) else None
            if v is None:
                continue
            item = '%s=%s' % (p[0], _SAFE.sub('_', v)[:32])
            if n + len(item) + 1 > STEP_TXT:
                break
            out.append(item)
            n += len(item) + 1
    return ' '.join(out)


def pending(s):
    """a13-143: a channel without an answer whose episode is not open yet (the tracker's flag 'f') - the journal lines go to feed()"""
    return any(isinstance(t, dict) and t.get('f') is True for t in (s.get('trk') or {}).values())


def wants(s, code):
    """a13-157: does feed() need this journal line now? (the daemon asks before every line)"""
    return bool(s['open']) or code == WAN_SAID or pending(s)


def _line(now, code, fields):
    """a journal line -> the facts of one step (also kept as a PRE line: only the step text, never a secret-like field)"""
    f = {p[0]: p[1] for p in fields or () if isinstance(p, (list, tuple)) and len(p) == 2}
    cl = _CLASS_OF.get(code)
    if code == C('OWN-KLOG'):
        cl = KLOG_CLASS.get(f.get('kind'))
        if f.get('kind') == 'link' and isinstance(f.get('line'), str) and re.search('lan[0-9]', f['line'], re.I):
            cl = None  # a13-157 (Codex round 2): a LAN port is a step, never the cause; an uplink on a LAN port has its VPN-OWN-060
    x = {'u': tenths(now) / 10.0, 'c': code, 'x': _txt(fields)}
    if cl is not None:
        x['cl'] = cl
    if code in TRY and f.get('to') is None and f.get('ovpn') is not True:
        x['try'] = 1
    if code == C('OWN-TRANSITION') and _int(f.get('tried')):
        x['n'] = f['tried']
    # a13-149 (self-audit 22.12 A2): the line names its lane - `channel` or, in the lane notes and lane events, `lane` (True = only a flag)
    ch = _str(f.get('channel')) or _str(f.get('lane'))
    if ch is not None:
        x['ch'] = ch
    return x


def _step_of(ep, x):
    if x.get('ch') not in (None, ep['ch']):
        return  # another channel's line (a13-149: every code - VPN-OWN-113 of lane c2 became the cause of the pair's loss)
    cl = x.get('cl')
    if cl is not None and cl not in ep['cz']:
        ep['cz'][cl] = x['c']
    if x.get('try'):
        ep['tried'] += 1
    if _int(x.get('n')):
        ep['t203'] = (ep['t203'] or 0) + x['n']
    st = [max(0, tenths(x['u']) - tenths(ep['u0'])), x['c'], x['x']]
    if len(ep['steps']) < STEPS_HEAD + STEPS_TAIL:
        ep['steps'].append(st)
    else:
        ep['steps'] = ep['steps'][:STEPS_HEAD] + ep['steps'][STEPS_HEAD + 1:] + [st]
        ep['more'] += 1


def feed(s, now, code, fields):
    """A journal line of the module while episodes are open: a step of each open episode (its code is a step code), the classes seen,
    the attempts. The recorder's own codes are never steps. a13-143: while a channel is pending (pending(): no answer, its episode not
    open yet) the line is kept as a PRE line (at most PRE_MAX) - the episode takes it when it opens (-> False: no step yet)."""
    if code in OWN or code not in STEPS or not _num(now):
        return False
    x = _line(now, code, fields)
    if code == WAN_SAID:
        s['wl'] = x
    if not s['open']:
        if pending(s):
            s['pre'] = (s.get('pre') or [])[-(PRE_MAX - 1):] + [x]
        return False
    for ch in sorted(s['open']):
        _step_of(s['open'][ch], x)
    return True


def cause(ep):
    """-> (class, code | None) of an episode by PRECEDENCE (see the header)."""
    cz = ep.get('cz') if isinstance(ep.get('cz'), dict) else {}
    ds = ep.get('ds') if _int(ep.get('ds')) else 0
    if ep.get('end') == 'gl':
        return 'gl', cz.get('gl')
    # a13-155: 4 s of the line in 776 s name nothing when another cause is known
    short = ds >= 600 and (ep.get('wan_s') or 0) * 100 < ds and (any(k in cz for k in PRECEDENCE[2:]) or (ep.get('gap_s') or 0) * 20 >= ds)
    if ('wan' in cz and not short) or (ds > 0 and (ep.get('wan_s') or 0) * 20 >= ds):
        return 'wan', cz.get('wan') or C('OWN-WAN-DOWN')
    for cl in PRECEDENCE[2:]:
        if cl == 'restart' and ds > 0 and (ep.get('gap_s') or 0) * 20 >= ds:
            return 'restart', cz.get('restart')
        if cl in cz:
            return cl, cz[cl]
    return 'unknown', None


def tell(s, now, cap):
    """-> None | [first, last, n]: the finished episodes not told yet go into ONE notice when the hourly budget (cap) has room."""
    cap = cap if _int(cap) and cap >= 1 else 6
    s['tg'] = [u for u in s['tg'] if 0 <= now - u < TG_WIN]
    ids = [e['id'] for e in s['items'] if e['id'] > s['told'] and e.get('role') == 'pair']  # the LAN's (pair) losses only: a lane's go in the summary
    if not ids or len(s['tg']) >= cap:
        return None
    s['told'] = max(ids)
    s['tg'].append(now)
    return [min(ids), max(ids), len(ids)]


def _w(v):
    return v if isinstance(v, str) and v else '-'


def lost_fields(ep, obs, now):
    obs = obs if isinstance(obs, dict) else {}
    f = ep['from']
    wan = obs.get('wan')
    return [['channel', ep['ch']], ['role', ep['role']], ['id', ep['id']], ['since', secs(max(0, tenths(now) - tenths(ep['u0'])))],
            ['carrier', f.get('t')], ['server', f.get('s')], ['proto', f.get('p')], ['wan', 'down' if wan is False else 'up' if wan is True else '-'],
            ['route', obs.get('route')], ['link', obs.get('link')], ['bridge', _w(obs.get('bridge'))], ['mem', obs.get('mem')],
            ['load', obs.get('load')], ['ct', obs.get('ct')], ['last', _w(obs.get('last'))]]


def back_fields(ep, tell_id=None):
    f, t = ep['from'], ep.get('to') or {}
    return [['channel', ep['ch']], ['id', ep['id']], ['seconds', secs(ep['ds'])], ['cause', ep['cause']], ['code', ep['code']],
            ['end', ep['end']], ['from', f.get('t')], ['from_server', f.get('s')], ['to', t.get('t')], ['to_server', t.get('s')],
            ['proto', '%s/%s' % (f.get('p') or '-', t.get('p') or '-')], ['wan_s', ep['wan_s']], ['gap_s', ep['gap_s']], ['tried', ep['tried']],
            ['bridge', ep['bridge']], ['steps', len(ep['steps']) + ep['more']], ['mem', ep['mem']], ['load', ep['load']],
            ['tell', tell_id]]


def blip_fields(ep):
    f = ep['from']
    r = [['channel', ep['ch']], ['id', ep['id']], ['seconds', secs(ep['ds'])], ['carrier', f.get('t')], ['server', f.get('s')]]
    return r + [['cause', 'wan']] if 'wan' in (ep.get('cz') or {}) else r  # a13-157: the uplink's own short drop is told apart


def day_fields(day, ch, d):
    return [['day', day], ['channel', ch], ['losses', d[2]], ['lost_s', secs(d[1])], ['longest', secs(d[3])], ['blips', d[4]],
            ['observed_s', d[0] // 10]]


def view(s, obs):
    """core.json 'net': {'ok': {ch: 1 | 0} of this tick, 'lost': {ch: episode id} of the open episodes}"""
    chans = (obs or {}).get('chans') if isinstance(obs, dict) and isinstance(obs.get('chans'), dict) else {}
    return {'ok': {ch: 1 if (chans[ch] or {}).get('ok') is True else 0 for ch in sorted(chans) if _id(ch) == ch},
            'lost': {ch: s['open'][ch]['id'] for ch in sorted(s['open'])}}


# ---------------------------------------------------------------------------------------------------------- the flash history
def hist_clean(x):
    rows = x.get('e') if isinstance(x, dict) and x.get('v') == VERSION and isinstance(x.get('e'), list) else []
    return {'v': VERSION, 'e': [r for r in rows if isinstance(r, list) and len(r) == 5 and _int(r[0]) and _int(r[1])
                                and r[2] in ('loss', 'blip') and isinstance(r[3], str) and _int(r[4])][-HIST_MAX:]}


def hist_add(h, ep, kind, wall):
    """one row [w0, ds, kind, ch, id]; rows older than HIST_DAYS (by the synchronised wall clock) go; at most HIST_MAX rows"""
    h = hist_clean(h)
    rows = h['e'] + [[ep['w0'] if _int(ep.get('w0')) else 0, ep['ds'], kind, ep['ch'], ep['id']]]
    if _num(wall) and wall > 0:
        rows = [r for r in rows if r[0] == 0 or wall - r[0] < HIST_DAYS * 86400]
    h['e'] = rows[-HIST_MAX:]
    return h


def hist_due(s, now):
    """the flash write budget: at most HIST_WRITES an hour"""
    s['hw'] = [u for u in s['hw'] if 0 <= now - u < 3600]
    return len(s['hw']) < HIST_WRITES


# ---------------------------------------------------------------------------------------------------------- kernel lines, syslog
def _secret_name(low, sep):
    """the name before a '=' / ':' (its last run of [a-z0-9_-]) is secret-like"""
    i = len(low)
    while i > 0 and (low[i - 1].isalnum() and low[i - 1].isascii() or low[i - 1] in '_-'):
        i -= 1
    name = low[i:]
    if name in SECRET_NAMES or any(name.endswith('_' + n) or name.endswith('-' + n) for n in SECRET_NAMES):
        return True
    return sep == '=' and name in SECRET_EQ


def _clean(t):
    """anything secret-like -> '***' (the twins do it word by word, byte-equal): NAME=value / NAME:value / «NAME: value» of a secret-like
    name, NAME=value of key / auth / pin / sig, any run of >= 32 token characters; the words are joined by one space"""
    words = [w for w in t.split(' ') if w != '']
    out, mask = [], False
    for w in words:
        if mask:
            out.append('***')
            mask = False
            continue
        low = w.lower()
        p = -1
        for k, ch in enumerate(low):
            if ch in '=:':
                p = k
                break
        if p > 0 and _secret_name(low[:p], low[p]):
            if p + 1 < len(w):
                w = w[:p + 1] + '***'
            else:
                mask = True
        out.append(_LONG.sub(lambda m: '***' if len(m.group(0)) >= 32 else m.group(0), w))
    return ' '.join(out)


def klog_kind(line):
    if not isinstance(line, str):
        return None
    low = line.lower()
    for kind, needles in KLOG:
        if any(n in low for n in needles):
            if kind == 'link' and ('wlan' in low or not any(p in low for p in LINK_PORTS)):
                return None  # a Wi-Fi / tunnel link line is no WAN / LAN port
            return kind
    return None


def klog_line(line):
    """a kernel line for the journal field: printable, no secret-like token, spaces as '_' (ov_journal cuts at 96)"""
    t = _PRINT.sub(' ', line if isinstance(line, str) else '')
    return _clean(t)[:160]


def klog_take(s, kind, now):
    """-> None (over the budget: counted) | the number dropped before this one (said with it)"""
    k = s['klog'].get(kind) if isinstance(s['klog'].get(kind), dict) else {'t': [], 'd': 0}
    k['t'] = [u for u in (k.get('t') or []) if _num(u) and 0 <= now - u < KLOG_WIN]
    k['d'] = k.get('d') if _int(k.get('d')) else 0
    s['klog'][kind] = k
    if len(k['t']) >= KLOG_MAX:
        k['d'] += 1
        return None
    k['t'].append(now)
    d, k['d'] = k['d'], 0
    return d


MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')
_STAMP = re.compile(r'[A-Z][a-z][a-z] ([A-Z][a-z][a-z]) +([0-9]+) ([0-9]+):([0-9]+):([0-9]+) ([0-9][0-9][0-9][0-9]) ')


def syslog_win(s, eid, now, wall):
    """a13-149 (self-audit 22.12 B2: a loss at 08:55 carried a kernel line 989 s older): the window of an episode for its excerpt on the clock
    of the log - [start, end, boot] (wall s; the start = the last answer, the end = now while it is open) | None (no episode / no clock).
    Counted back from now by the uptime: a wall clock that jumped since (NTP after the boot) moves the window with it."""
    ep = next((e for e in list(s['open'].values()) + s['items'] if e.get('id') == eid), None) if _int(eid) else None
    if ep is None or not _num(ep.get('u0')) or not _num(now) or not _num(wall) or wall <= 0:
        return None
    u1 = ep['u1'] if _num(ep.get('u1')) else now
    return [int(math.floor(wall - (now - u))) for u in (ep['u0'], u1, 0)]


def _stamp(line):
    """the time of a logread line («Tue Dec  1 16:02:33 2026 ...», the router's local time) -> wall s | None"""
    m = _STAMP.match(line)
    if m is None or m.group(1) not in MONTHS:
        return None
    try:
        return int(time.mktime((int(m.group(6)), MONTHS.index(m.group(1)) + 1, int(m.group(2)), int(m.group(3)), int(m.group(4)),
                                int(m.group(5)), 0, 0, -1)))
    except (ValueError, OverflowError):
        return None


def syslog_pick(text, win=None):
    """`logread` text -> at most SYS_LINES cleaned lines (the newest) of the tags that explain an outage; a13-149: with `win` (syslog_win) only
    the lines of the episode. The log is in order of time: the first line before the start ends the search. A stamp from before the boot
    (the clock not set yet) or none says nothing by itself - such a line counts while no newer line is older than the start."""
    out = []
    lines = (text or '').split('\n')
    if win is not None:
        keep = []
        for line in reversed(lines):
            at = _stamp(line)
            if at is not None and at >= win[2]:
                if at < win[0]:
                    break
                if at > win[1]:
                    continue
            keep.append(line)
        lines = reversed(keep)
    for line in lines:
        low = line.lower()
        if not any(t in low for t in SYS_TAGS):
            if not ('dnsmasq' in low and any(w in low for w in SYS_FAIL)):
                continue
        t = _clean(_PRINT.sub(' ', line))
        if t:
            out.append(t[:SYS_LEN])
    return out[-SYS_LINES:]


def syslog_take(s, now):
    s['sys'] = [u for u in s['sys'] if 0 <= now - u < 3600]
    if len(s['sys']) >= SYS_HOUR:
        return False
    s['sys'].append(now)
    return True


# ---------------------------------------------------------------------------------------------------------- stick week 2 (owner 01.12)
# The DNS probe through the tunnel: a random name (never cached) asked of the router's own resolver (dnsmasq, 127.0.0.1 - the LAN's DNS
# goes the module's way through the tunnel); an NXDOMAIN or an address = DNS works; a timeout / SERVFAIL / REFUSED / no server = it does
# not. It runs in its own short process (`timeout` + busybox nslookup, the result in a RAM file); the tick never waits for it.
DNS_EVERY, DNS_FAST, DNS_FAILS, DNS_WAIT = 60, 15, 2, 5  # s between probes, s while failing, failures in a row = down, s a probe may take
DNS_DOMAIN = 'example.com'  # IANA's reserved name: a random label under it is answered NXDOMAIN by any working resolver
DNS_OK = ('nxdomain', "can't find", 'name:')  # busybox nslookup: an answer (a name with addresses) or «server can't find ...: NXDOMAIN»
DNS_BAD = (('timeout', ('timed out', 'no servers could be reached', 'connection refused')), ('servfail', ('servfail',)),
           ('refused', ('refused',)))
OFF_MODS = (('hnat', ('hnat', 'mtk_ppe', 'mtkhnat', 'hw_nat')), ('sfe', ('shortcut_fe', 'fast_classifier')))


def dns_name(now, pid):
    """a label that is never cached: digits of the clock and the process (no secret, no shell character)"""
    n = int(math.floor((now if _num(now) else 0) * 1000)) % 1000000000
    return 'hs%d-%d.%s' % (n, (pid if _int(pid) else 0) % 100000, DNS_DOMAIN)


def dns_parse(text):
    """the probe's RAM file (nslookup output + a last line «rc=N») -> (True | False | None, why): None = nothing to judge (no tool, an
    empty or foreign file)"""
    if not isinstance(text, str) or 'rc=' not in text:
        return None, None
    low = text.lower()
    rc = low.rsplit('rc=', 1)[1].strip()
    if rc in ('124', '143'):  # `timeout` killed it
        return False, 'timeout'
    if rc == '127':
        return None, 'tool'
    for why, needles in DNS_BAD:
        if any(n in low for n in needles):
            return False, why
    if any(n in low for n in DNS_OK):
        return True, None
    return None, 'unknown'


def dns_due(s, now):
    d = s.get('dns') if isinstance(s.get('dns'), dict) else {}
    t = d.get('t')
    gap = DNS_FAST if d.get('bad') or d.get('down') else DNS_EVERY
    return not _num(t) or now < t or now - t >= gap


def dns_step(s, now, ok, why):
    """one judged probe -> None | ['fail', fields] (DNS_FAILS in a row) | ['back', fields] (the first good one after a fail)"""
    d = s.get('dns') if isinstance(s.get('dns'), dict) else {}
    d = {'t': now, 'bad': d.get('bad') if _int(d.get('bad')) else 0, 'since': d.get('since') if _num(d.get('since')) else None,
         'down': d.get('down') is True}
    s['dns'] = d
    if ok is None:
        return None
    if ok:
        was, since = d['down'], d['since']
        d['bad'], d['since'], d['down'] = 0, None, False
        if was and _num(since):
            return ['back', [['seconds', secs(max(0, tenths(now) - tenths(since)))]]]
        return None
    d['bad'] += 1
    if d['since'] is None:
        d['since'] = now
    if d['bad'] >= DNS_FAILS and not d['down']:
        d['down'] = True
        return ['fail', [['why', why or 'timeout'], ['since', secs(max(0, tenths(now) - tenths(d['since'])))], ['n', d['bad']]]]
    return None


def offload_view(sw, hw, modules):
    """the gate's offload facts (the uci values; not set = off) and /proc/modules (None = unread) -> {sw, hw, hnat, sfe}: 1 / 0 / -1"""
    def v(x):
        return 1 if x == '1' else 0  # rc 1 of `uci -q get` (not set) = off, like the gate
    out = {'sw': v(sw), 'hw': v(hw)}
    low = modules.lower() if isinstance(modules, str) else None
    for k, needles in OFF_MODS:
        out[k] = -1 if low is None else (1 if any(n in low for n in needles) else 0)
    return out


def offload_change(s, view):
    """-> the journal fields when the state differs from the last one said by this daemon (the first reading is said too) | None"""
    key = '%d,%d,%d,%d' % (view['sw'], view['hw'], view['hnat'], view['sfe'])
    if s.get('off') == key:
        return None
    s['off'] = key
    return [[k, '-' if view[k] < 0 else view[k]] for k in ('sw', 'hw', 'hnat', 'sfe')]


# ---------------------------------------------------------------------------------------------------------- the status field
WEEK = 7 * 86400


def status_view(x, h, wall, pair=None, limit=None):
    """integ -111 (the main-page lamp «Пропажи интернета» and the status panel): status.netloss from the RAM file netloss.json `x` and the
    flash history `h`. a13-149 (owner 22.12 «всю статистику верно»): the ONE count of the losses for every place of the page - of the pair's
    channel `pair` (None = every channel), by the synchronised wall clock, the episodes RAM holds and flash does not yet included:
      'day' the losses (>= net_min_s) of the last 24 h (it was the UTC calendar day with the lanes), 'short' the shorter drops of it,
      'longest_ds' the longest of both, 'lanes' the lanes' losses of it, 'min_s' the limit; 'week' the last 7 days, 'week_part' True = the
      history is full and starts later (>= week); 'last' {w0, ds, cause, code} of the newest finished loss (none: no key).
    Without a valid clock: only 'week' (every row). None when netloss.json is missing or not ours (the page then says «нет данных»)."""
    if not isinstance(x, dict) or x.get('v') != VERSION:
        return None
    s = clean(x)
    hist = hist_clean(h)['e']
    seen = {r[4] for r in hist}
    items = [e for e in s['items'] if _int(e.get('id'))]
    rows = hist + [[e['w0'] if _int(e.get('w0')) else 0, e['ds'], 'loss', e.get('ch'), e['id']] for e in items
                   if e['id'] not in seen and _int(e.get('ds'))]
    there = {(r[0], r[1], r[3]) for r in hist if r[2] == 'blip'}
    rows += [[b[0], b[1], 'blip', b[2], 0] for b in s['blips'] if _int(b[0]) and _int(b[1]) and (b[0], b[1], b[2]) not in there]
    out = {'min_s': min_s(limit)}
    # Codex r6 #10: loss / short drop by the limit the page shows, not by the limit of the time it was recorded
    rows = [[r[0], r[1], 'loss' if r[1] >= 10 * out['min_s'] else 'blip', r[3], r[4]] for r in rows]
    own = [r for r in rows if pair is None or r[3] == pair]
    if _num(wall) and wall > 0:
        day = [r for r in rows if r[0] > 0 and 0 <= wall - r[0] < 86400]
        mine = [r for r in day if pair is None or r[3] == pair]
        out['day'] = sum(1 for r in mine if r[2] == 'loss')
        out['short'] = sum(1 for r in mine if r[2] == 'blip')
        out['longest_ds'] = max([r[1] for r in mine] or [0])
        out['lanes'] = sum(1 for r in day if r[2] == 'loss') - out['day']
        own = [r for r in own if r[0] > 0 and 0 <= wall - r[0] < WEEK]
        old = [r[0] for r in hist if r[0] > 0]
        out['week_part'] = len(hist) >= HIST_MAX and bool(old) and wall - min(old) < WEEK
    out['week'] = sum(1 for r in own if r[2] == 'loss')
    items = [e for e in items if pair is None or e.get('ch') == pair]
    if items:
        e = max(items, key=lambda e: e['id'])
        out['last'] = {'w0': e.get('w0') if _int(e.get('w0')) else None, 'ds': e.get('ds') if _int(e.get('ds')) else None,
                       'cause': e.get('cause') if isinstance(e.get('cause'), str) else None,
                       'code': e.get('code') if isinstance(e.get('code'), str) else None}
    old = [r for r in hist if r[2] == 'loss' and (pair is None or r[3] == pair)]
    if old and ('last' not in out or old[-1][4] > max(e['id'] for e in items)):  # Codex r6 #11: RAM lost it (a reboot, many losses of the lines)
        out['last'] = {'w0': old[-1][0] or None, 'ds': old[-1][1], 'cause': None, 'code': None}
    return out
