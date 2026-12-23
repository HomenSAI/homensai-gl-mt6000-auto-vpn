# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-112 loss (owner 02.12 15:10 «Можем автоматом тестировать ещё на потери? И выбирать лучший?»): the background loss
probe of the servers' endpoints through the WAN and the facts the walk ranks with. Pure functions only (the daemon side lives in
ov_main: loss_step / cmd_loss_probe). Lua twin: lua/ov_loss.lua (the same rules, the same numbers).

Why rate-limited (measured on the owner's MT6000 02.12): 43 endpoints pinged at once showed a FAKE 2-57 % loss growing with the launch order
(ICMP rate limiting on the way); in batches of <= 7 at once, 25 packets each, every one of 41 servers and the gateway showed 0 %. So a round
pings at most BATCH hosts at once, COUNT packets each at ping's own 1 s interval, the batches one after another; the round starts
FIRST_S after the daemon start and then every `loss_every` s (setting; 0 = off), never while a switch / walk is in progress (busy), never
while the WAN is down, never while the previous round still runs. The endpoints are routed outside the tunnels (the tunnels need that),
so the plain ping measures the WAN path to the server.

The round is the module's own short process `loss-probe <token>` (ov_main.cmd_loss_probe): every batch is ONE argv command (sh -c SCRIPT
with the hosts as arguments: no single quote anywhere - ov_exec.argv_problem refuses it), its output lines carry the host in front. The
result file <ram>/loss.json (RAM, never UCI, the only writer is that process):
  {'run': token, 'end': clock | absent, 'hosts': {ip: [loss %, avg rtt ms (-1 = no answer), measured at (clock)]}}
The walk (ov_ctl.rank_order, server_order 'fastest') reads only fresh measurements (<= stale_s(loss_every) old) through st['loss'] =
{server id: [loss %, rtt ms | -1]} that the daemon puts in every tick (rank_facts).
a12-113 (review 112 B MED-1 / LOW-3): COUNT 20 packets (one lost = 5 %, not 10 %); a row is [loss, rtt, t, prev] - prev = the loss of
the host's previous measurement (-1 = none); 100 % with no answer at all = NO DATA (ICMP blocked / rate-limited on the way: the WireGuard
handshake judges that server, the walk ranks it as unmeasured, the page says «no answer»); the bottom tier (>= loss_bad) only when the
previous measurement was >= loss_bad too (2 bad rounds in a row; one bad round counts just below the bar); 0.05 s per lost % (a lost
ping weighs less than the real handshake differences). loss_every: 0 = off, else at least EVERY_MIN; the freshness = max(STALE_S,
3 * loss_every)."""
import math
import re

import ov_import
import ov_ovprof

BATCH = 7  # at most this many endpoints pinged at once (see the header: more = fake loss)
COUNT = 20  # packets per endpoint (ping's own interval 1 s; a12-113: 20 - one lost packet = 5 %)
WAIT_S = 2  # ping -W: the wait for the last answer
DEADLINE_S = 24  # ping -w: the hard end of one endpoint's ping (COUNT s + the last answer's wait)
TIMEOUT_S = 30  # the deadline of the whole batch command (ov_exec ctx.run)
FIRST_S = 60  # the first round this long after the daemon start
STALE_S = 2700  # a measurement older than 45 min is ignored by the walk (the page still shows it, marked old)
MAX_TARGETS = 96  # at most this many endpoints per round (a13-122: every server of the copy is measured, the switched-off ones too - they come last, the cap cuts those)
RUN_MAX = 600  # a round that did not end within this many seconds is over for the daemon (its process died; 14 batches x 30 s = 420)
LOSS_S_PER_PCT = 0.05  # the walk: every lost % adds 0.05 s to the learned handshake score (a12-113: 1 lost of 20 = 5 % = +0.25 s)
RTT_NONE = 1e9  # the walk: no measured rtt sorts after every measured one
SETTINGS = {'loss_every': 300, 'loss_bad': 20}  # a13-122 (owner 04.12: every 5 minutes, was 900; a setting the owner already saved is kept) owner may change both; loss_every 0 = the probe is off
BOUNDS = {'loss_every': (0, 86400), 'loss_bad': (1, 100)}
KEYS = ('loss_every', 'loss_bad')
EVERY_MIN = 300  # a12-113 (review B LOW-3): a non-zero loss_every below this is taken as this (no back-to-back rounds)
FILE = 'loss.json'
STOP = 'loss.stop'  # the daemon's word to the running round: end before the next batch (a walk started / the mode ends)
TOKEN = re.compile(r'[0-9]{1,12}\Z')
SCRIPT = ('for h do (ping -q -c %d -W %d -w %d "$h" 2>&1 | sed -n "s/^/$h /p") & done; wait' % (COUNT, WAIT_S, DEADLINE_S))
_TX = re.compile(r'^(\S+) (\d+) packets transmitted, (\d+) (?:packets )?received')
_RTT = re.compile(r'^(\S+) .*= ([0-9.]+)/([0-9.]+)/')


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def every(v):
    """a12-113: the effective loss_every - 0 (or less / not a number) = off, otherwise at least EVERY_MIN."""
    if not _num(v) or v <= 0:
        return 0
    return max(EVERY_MIN, v)


def stale_s(every_):
    """a12-113: how old a measurement the walk still takes - max(STALE_S, 3 rounds)."""
    return max(STALE_S, 3 * every_) if _num(every_) and every_ > 0 else STALE_S


def nodata(row):
    """a12-113: 100 % lost with no answer at all = no data (ICMP blocked on the way), never «bad»."""
    return isinstance(row, list) and len(row) >= 2 and row[0] >= 100 and row[1] < 0


def bad_twice(row, bad):
    """a12-113: the bottom tier - this measurement AND the previous one lost >= bad % (no-data rows never)."""
    return (isinstance(row, list) and len(row) == 4 and not nodata(row) and row[0] >= bad and _num(row[3]) and row[3] >= bad)


def token_ok(v):
    return isinstance(v, str) and TOKEN.match(v) is not None


def _targets_split(model):
    """-> (the endpoints the walk takes, the others): every IPv4 literal of the copy, first seen first, no cap (review A06)."""
    out = []
    m = model if isinstance(model, dict) else {}
    for s in m.get('servers') or []:
        if isinstance(s, dict) and ov_ovprof.on(s) and s.get('usable') is True:
            h = s.get('host')
            if ov_import.ipv4(h) and h not in out:
                out.append(h)
    for e in ov_import.ov_entries(m):
        for s in ov_import.ov_hosts(e):
            if isinstance(s, dict) and ov_ovprof.host_ok(e, s):
                h = s.get('host')
                if ov_import.ipv4(h) and h not in out:
                    out.append(h)
    elig = list(out)
    # a13-122 (owner 04.12 «всегда измерить, прогнать ВСЕ IP-адреса серверов»): the servers the walk does not take now (switched off by the owner, not
    # usable by the provider's database, away, outside the line's countries) are measured too - after the ones the walk takes (the cap cuts those last);
    # only a removed record ('del') is not a server any more
    for s in m.get('servers') or []:
        if isinstance(s, dict) and s.get('del') is not True and ov_import.ipv4(s.get('host')) and s['host'] not in out:
            out.append(s['host'])
    for e in ov_import.ov_entries(m):
        for s in ov_import.ov_hosts(e):
            if isinstance(s, dict) and s.get('del') is not True and ov_import.ipv4(s.get('host')) and s['host'] not in out:
                out.append(s['host'])
    return elig, out[len(elig):]


def all_targets(model):
    """Every endpoint of the copy (no cap): what the page keeps a value for."""
    e, r = _targets_split(model)
    return e + r


def targets(model, cursor=0):
    """R3 A06: rotate the entire list even under the cap, advancing only after attempted batches.
    Priority ordering is retained at cursor zero; no permanent priority prefix may starve the tail.
    """
    allh = all_targets(model)
    if not allh:
        return []
    c = cursor if isinstance(cursor, int) and not isinstance(cursor, bool) and cursor >= 0 else 0
    st = c % len(allh)
    return (allh + allh)[st:st + min(len(allh), MAX_TARGETS)]


def advance(model, cursor, attempted):
    """Advance over exactly the attempted prefix of the rotating window (including a partial round)."""
    n = len(all_targets(model))
    c = cursor if isinstance(cursor, int) and not isinstance(cursor, bool) and cursor >= 0 else 0
    return (c + attempted) % n if n else 0


def batches(hosts):
    return [hosts[i:i + BATCH] for i in range(0, len(hosts), BATCH)]


def argv(batch):
    """One batch -> the argv (sh -c with the hosts as its arguments) or None (a host that is no IPv4 literal: nothing runs)."""
    if not batch or len(batch) > BATCH or not all(ov_import.ipv4(h) for h in batch):
        return None
    return ['sh', '-c', SCRIPT, 'sh'] + list(batch)


def parse(out, batch):
    """The batch's output -> {ip: [loss %, avg rtt ms | -1]} for every host of the batch whose summary line came (a host without one -
    ping could not even send - says nothing)."""
    tx, rtt = {}, {}
    for ln in (out or '').splitlines():
        m = _TX.match(ln)
        if m and m.group(1) in batch and int(m.group(2)) > 0:
            n, r = int(m.group(2)), int(m.group(3))
            tx[m.group(1)] = int(math.floor(100.0 * (n - min(r, n)) / n + 0.5))
            continue
        m = _RTT.match(ln)
        if m and m.group(1) in batch:
            try:
                rtt[m.group(1)] = math.floor(float(m.group(3)) * 10 + 0.5) / 10.0
            except ValueError:
                pass
    return {h: [tx[h], rtt[h] if h in rtt and tx[h] < 100 else -1] for h in batch if h in tx}


def pair_s(every_, total):
    """a13-149 (audit A7): how old the previous measurement may be to make «two bad rounds in a row» with a new one - the freshness of a
    measurement, for every round a long list needs (MAX_TARGETS endpoints per round)"""
    n = total if _num(total) and total > 0 else 0
    return stale_s(every_) * max(1, int(math.ceil(n / float(MAX_TARGETS))))


def merge(doc, got, now, pair=STALE_S):
    """The result file with one batch's answers added (measured at `now`). a13-149 (audit A7): a previous measurement older than `pair` s
    (pair_s; the probe was off / no WAN meanwhile) is no previous round."""
    d = dict(doc) if isinstance(doc, dict) else {}
    hosts = dict(d['hosts']) if isinstance(d.get('hosts'), dict) else {}
    for h in sorted(got):
        o = hosts.get(h)  # a12-113: the previous measurement's loss rides along (-1 = none / no data)
        pv = o[0] if isinstance(o, list) and len(o) >= 3 and all(_num(v) for v in o[:3]) and not nodata(o) and 0 <= now - o[2] <= pair else -1
        hosts[h] = [got[h][0], got[h][1], now, pv]
    d['hosts'] = hosts
    return d


def table(doc):
    """The result file -> {ip: [loss, rtt, t, prev]} (only well-formed rows; an a12-112 row of 3 gets prev -1)."""
    hosts = doc.get('hosts') if isinstance(doc, dict) and isinstance(doc.get('hosts'), dict) else {}
    return {h: (v if len(v) == 4 else v + [-1]) for h, v in hosts.items()
            if isinstance(h, str) and isinstance(v, list) and len(v) in (3, 4) and all(_num(x) for x in v)}


def fresh(row, now, stale=STALE_S):
    return isinstance(row, list) and len(row) in (3, 4) and 0 <= now - row[2] <= stale


def rank_facts(model, tab, now, stale=STALE_S, bad=None):
    """-> {WireGuard server id: [loss %, rtt ms | -1]} of the FRESH measurements (the walk's input st['loss']). a12-113: a no-data row
    is left out (unmeasured); a loss >= bad that is not the second bad round in a row counts just below the bar (bad - 1)."""
    out = {}
    m = model if isinstance(model, dict) else {}
    bad = bad if _num(bad) else SETTINGS['loss_bad']
    for s in m.get('servers') or []:
        if isinstance(s, dict) and isinstance(s.get('id'), str):
            r = tab.get(s.get('host')) if isinstance(s.get('host'), str) else None
            if fresh(r, now, stale) and not nodata(r):
                out[s['id']] = [r[0] if r[0] < bad or bad_twice(r, bad) else max(0, bad - 1), r[1]]
    # a12-116 (owner 03.12: latency and loss always filled, also for OpenVPN): the OpenVPN hosts under 'h:<host>' - only shown on the
    # page (the WireGuard walk ranks by server id and never reads these keys)
    for e in ov_import.ov_entries(m):
        for s in ov_import.ov_hosts(e):
            h = s.get('host') if isinstance(s, dict) else None
            r = tab.get(h) if isinstance(h, str) else None
            if isinstance(h, str) and 'h:' + h not in out and fresh(r, now, stale) and not nodata(r):
                out['h:' + h] = [r[0], r[1]]
    return out


def busy(st, connecting=False):
    """A switch or a walk is in progress: a change being judged (pending), an open failure episode, the bridge, a member counted
    failing, an OpenVPN member connecting. A round never starts then (and a running one ends before its next batch)."""
    s = st if isinstance(st, dict) else {}
    if connecting is True:
        return True
    for k in ('pending', 'walk_ep'):
        if isinstance(s.get(k), dict) and s[k]:
            return True
    b = s.get('bridge')
    if isinstance(b, dict) and b.get('from') is not None:
        return True
    f = s.get('fails') if isinstance(s.get('fails'), dict) else {}
    return any(_num(v) and v > 0 for v in f.values())


def due(mem, now, every, is_busy, wan):
    """The daemon's memory {'start', 'last', 'run'} -> True when a new round may start now."""
    if not _num(every) or every <= 0 or is_busy or wan is False or mem.get('run') is not None:
        return False
    last = mem.get('last')
    if _num(last):
        return now - last >= every or now < last
    return _num(mem.get('start')) and now - mem['start'] >= FIRST_S


def ended(doc, token, t0, now):
    """The running round (token, started t0) -> None (still running) | 'done' | 'stopped' | 'lost' (no end within RUN_MAX)."""
    if isinstance(doc, dict) and doc.get('run') == token and _num(doc.get('end')):
        return 'stopped' if doc.get('stopped') is True else 'done'
    if now - t0 >= RUN_MAX or now < t0:
        return 'lost'
    return None


def summary(doc, token, bad):
    """The round's line (VPN-OWN-700): n measured, bad (loss >= bad %), the worst loss, the best rtt."""
    tab = table(doc)
    rows = [v for v in tab.values()] if isinstance(doc, dict) and doc.get('run') == token else []
    rows = [v for v in rows if _num(doc.get('t0')) and v[2] >= doc['t0']]
    n = len(rows)
    nb = len([v for v in rows if v[0] >= bad and not nodata(v)])  # a12-113: no answer at all = no data, not bad
    worst = max([v[0] for v in rows]) if rows else None
    rt = [v[1] for v in rows if v[1] >= 0]
    return {'n': n, 'bad': nb, 'worst': worst, 'best_ms': int(math.floor(min(rt) + 0.5)) if rt else None}


def view_row(tab, host, now, bad, stale=STALE_S):
    """The page's fields of one server row: loss_pct, loss_rtt_ms, loss_ago, loss_old (older than the walk takes), loss_bad (a12-113:
    the walk's bottom tier = 2 bad rounds in a row), loss_none (a12-113: no answer at all = no data)."""
    r = tab.get(host) if isinstance(host, str) else None
    if not isinstance(r, list) or len(r) not in (3, 4) or now < r[2]:
        return {'loss_pct': None, 'loss_rtt_ms': None, 'loss_ago': None, 'loss_old': None, 'loss_bad': None, 'loss_none': None}
    r = r if len(r) == 4 else r + [-1]
    return {'loss_pct': r[0], 'loss_rtt_ms': r[1] if r[1] >= 0 else None, 'loss_ago': int(math.floor(now - r[2] + 0.5)),
            'loss_old': not fresh(r, now, stale), 'loss_bad': bad_twice(r, bad), 'loss_none': nodata(r)}
