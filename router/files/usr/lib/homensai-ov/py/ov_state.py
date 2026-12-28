# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-137 «ЕДИНОЕ ЯДРО ДАННЫХ» (owner 12.12.2026, schema the approved core state schema 137): the ONE snapshot
`state` of the module. Pure (no file, no clock): the daemon gathers the inputs once per state tick (App.state_inputs) and calls build(); the
rpc method ownvpn_state gives the written file back through serve() (+ age_s, the freshness). Lua twin: lua/ov_state.lua (line by line; the
shared fixtures: tests/test_ov_core137.py).

  build(inp) -> state {meta, headline, mode, internet, protection, pair, lanes, servers, ovpn_hosts, ready, stats24, journal, news, detail}
    ready (a13-137 stage 5) = the readiness map: every tunnel's last site check (yes / unsure / no / unchecked, when, fresh)
  serve(state, now_up, boot, alive, mode) -> the same object with meta.age_s / fresh / stale_reason; a stale one says headline nodata ONCE
  verdict_of(st, tid, need, ready) -> (state, why) of one tunnel: the controller's threshold, never a raw ping (a13-143: or the judge's fresh
    site «yes» for a WireGuard tunnel the controller does not probe, why 'sites')

The vocabulary of every server / tunnel / lane (one for the whole page): alive | checking | wait_sites | dead | unchecked | paused | off | empty.
  alive      a fresh confirmation for THIS tunnel and server: the answer window of the controller (ok_since) and no failure, its last good server
             is the active one; an OpenVPN member: the executor's verdict alive; a host: a fresh answer of the OpenVPN probe
  checking   failures below fails_needed, an attempt in flight, an OpenVPN member connecting, one silent probe (the walk needs DEAD_N)
  wait_sites the judge waits for the check of the sites (ctl.wsite)
  dead       fails >= fails_needed, the executor's verdict dead, DEAD_N silent probes / a refusal in the probe freshness
  unchecked  no check yet (start, server changed, a stale result)            paused  a held server / host        off  switched off
  empty      a lane without domains and networks; a pair member that does not exist
The facts (icmp / tunnel probe / OpenVPN probe) carry their own time and never decide the colour."""
import math
import re

import ov_ovprof

V = 1
TICK_S = 10  # the state tick: the daemon writes every TICK_S s, sooner only when its change signature moved (F15), never within MIN_GAP s
STALE_TICKS = 3
MIN_GAP = 3
DEAD_N = 2  # = ov_ovprobe.DEAD_N: one silent probe is no verdict
TAIL = 40
GAP_SLACK = 30  # s: a13-152 - how much longer than the timeline's whole time without internet the recorder's longest break may be (its sample is up to 10 s, twice)
SILENT_NAMES = 20
OV_META = ('held', 'soft', 'next', 'now')
PROV_TITLE = {'nordvpn': 'NordVPN', 'proton': 'Proton', 'mullvad': 'Mullvad'}
RET = ('VPN-OWN-001', 'VPN-OWN-058', 'VPN-OWN-139', 'VPN-OWN-144', 'VPN-OWN-145', 'VPN-OWN-163', 'VPN-OWN-325')
TIER = {'alive': 0, 'checking': 1, 'wait_sites': 1, 'unchecked': 2, 'paused': 3, 'dead': 4, 'off': 5, 'empty': 6}
# headline key -> (level, code, ru, en); the page draws it, nothing else decides the top line
HEAD = {
    'gl-hold': ('warn', 'VPN-OWN-232', 'Возврат к GL: ждём VPN GL', "Back to GL: waiting for GL's VPN"),
    'restoring': ('warn', 'VPN-OWN-163', 'Управление возвращается к GL', 'Control is going back to GL'),
    'enabling': ('warn', 'VPN-OWN-135', 'Модуль берёт VPN на себя', 'The module is taking VPN over'),
    'enable-ovpn': ('warn', 'VPN-OWN-374', 'WireGuard молчит: пробуем OpenVPN', 'WireGuard is silent: trying OpenVPN'),
    'mode-unknown': ('bad', 'VPN-OWN-147', 'Режим модуля неизвестен', 'The module mode is unknown'),
    'gl': ('ok', None, 'VPN ведёт GL', 'GL runs VPN'),
    'wan': ('bad', 'VPN-OWN-060', 'Нет интернета у провайдера', 'No internet from the provider'),
    'hold-wait': ('bad', 'VPN-OWN-194', 'Держим страну: ждём сервер', 'Holding the country: waiting for a server'),
    'bridge': ('ok', 'VPN-OWN-175', 'Мост: трафик идёт через резерв', 'Bridge: traffic goes through the reserve'),
    'bridge-wait': ('warn', 'VPN-OWN-175', 'Мост: ждём ответ резерва', 'Bridge: waiting for the reserve to answer'),
    'all-dead': ('bad', 'VPN-OWN-055', 'Основной и резервный каналы не отвечают', 'Primary and reserve channels are not responding'),
    'connecting': ('warn', None, 'VPN подключается', 'VPN is connecting'),
    'sites': ('warn', None, 'Проверяем сайты через туннель', 'Checking the sites through the tunnel'),
    'carrier-down': ('warn', None, 'Основной канал не отвечает', 'The carrying channel does not answer'),
    'ok': ('ok', None, 'VPN работает', 'VPN works'),
    'unchecked': ('nodata', None, 'Канал ещё не проверен', 'The channel is not checked yet'),
    'none': ('nodata', None, 'Канал ещё не поднят', 'No channel up yet'),
}
OFF_RU, OFF_EN = ' · серверы WireGuard основного выключены в настройках', ' · the primary WireGuard servers are switched off in the settings'  # a13-144 E
NET = {'ok': 'up', 'bridge': 'up', 'all-dead': 'down', 'hold-wait': 'down', 'gl-hold': 'down', 'wan': 'down', 'mode-unknown': 'down'}
STALE_TEXT = {'no-state': ('служба ещё не записала состояние', 'the service has not written the state yet'),
              'restart': ('служба перезапускается', 'the service is starting again'),
              'daemon': ('служба модуля не работает', 'the module service is not running'),
              'boot': ('состояние от прошлой загрузки роутера', 'the state is from the previous boot of the router'),
              'age': ('служба не обновляла состояние %d с', 'the service has not updated the state for %d s')}
CODE_RE = re.compile(r'^VPN-OWN-\d{3}$')


def _d(x):
    return x if isinstance(x, dict) else {}


def _l(x):
    return x if isinstance(x, list) else []


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and x not in (float('inf'), float('-inf'))


def _s(x):
    return x if isinstance(x, str) and x != '' else None


def _r(x):
    """round half up to an integer (the same in the Lua twin: math.floor(x + 0.5))"""
    return int(math.floor(x + 0.5))


def numeric(code):
    return '005-015-' + code[-3:] if isinstance(code, str) and CODE_RE.match(code) else None


def stale_after_s(tick_s=TICK_S):
    return STALE_TICKS * tick_s


def _wall(inp, t):
    """a clock time of the daemon (uptime s) -> the wall second (None without a synced clock)"""
    if not _num(t) or not _num(inp.get('wall')) or not _num(inp.get('now')) or inp.get('synced') is not True:
        return None
    return _r(inp['wall'] - (inp['now'] - t))


def _ip(h):
    return h.split(':')[0] if isinstance(h, str) and h else None


def _ring_loss(ring):
    if not isinstance(ring, str) or ring == '' or re.search(r'[^01]', ring):
        return None
    return (len(ring) - ring.count('1')) * 100 // len(ring)


def _icmp(inp, host):
    """the background loss probe of a server address (ov_loss raw row [pct, rtt, t, ...]) -> {ms, loss, at, old} | None"""
    r = _d(inp.get('loss')).get(_ip(host)) if _ip(host) else None
    if not isinstance(r, list) or len(r) < 3 or not _num(r[0]) or not _num(r[2]):
        return None
    ms = _r(r[1]) if _num(r[1]) and r[1] >= 0 else None
    stale = _num(inp.get('loss_stale')) and _num(inp.get('now')) and inp['now'] - r[2] > inp['loss_stale']
    return {'ms': ms, 'loss': _r(r[0]), 'at': _wall(inp, r[2]), 'old': bool(stale)}


def _tunnels(st):
    return {x['tunnel']: x for x in _l(st.get('tunnels')) if isinstance(x, dict) and isinstance(x.get('tunnel'), str)}


def _members(st):
    if st.get('mode') == 'off':
        return {}  # a13-152 (Codex r2 10): the module runs no OpenVPN then - the executor's last file kept its servers «answering»
    ov = _d(st.get('ovpn'))
    return {k: v for k, v in ov.items() if k not in OV_META and isinstance(v, dict)}


def _need(st):
    n = _d(st.get('settings')).get('fails_needed')
    return int(n) if _num(n) and n >= 1 else 2


def _judged_yes(ready, tid, sid):
    """a13-143 A: a fresh ACTIVE site «yes» of the readiness map for THIS tunnel and THIS server (the items of _ready)"""
    if not isinstance(tid, str) or not isinstance(sid, str):
        return False
    for x in _l(ready):
        if isinstance(x, dict) and x.get('key') == tid and x.get('tunnel') == tid and x.get('server') == sid and x.get('fresh') is True:
            return True
    return False


def verdict_of(st, tid, need=None, ready=None):
    """one tunnel -> (state, why) by the controller's own rule (ov_ctl: fails vs fails_needed, the judge's wait, ok_since + good).
    ready = the readiness map items (_ready): a WireGuard tunnel the controller does not probe (a13-143 A, MT3000 19.12 -142: the reserve
    provider's member t5 carried the LAN ~7 h with no ctl.stats, the page said «Канал ещё не проверен» while the judge confirmed 6/6 sites
    every 5 s) is alive by a fresh site «yes» of the judge for this tunnel and server - never against a failure or an attempt"""
    need = _need(st) if need is None else need
    ctl = _d(st.get('ctl'))
    pend = _d(st.get('pending')).get(tid) if isinstance(tid, str) else None
    t = _tunnels(st).get(tid) if isinstance(tid, str) else None
    m = _members(st).get(tid) if isinstance(tid, str) else None
    if t is not None:
        fails = int(t['fails']) if _num(t.get('fails')) else 0
        if fails >= need:
            return 'dead', 'fails %d/%d' % (fails, need)
        if fails > 0:
            if tid in _d(ctl.get('wsite')):
                return 'wait_sites', 'sites'
            return 'checking', 'fails %d/%d' % (fails, need)
        if isinstance(pend, list) and pend:
            return 'checking', 'attempt'
        if tid not in _d(ctl.get('stats')):
            # a13-143 A (review): a tunnel the main controller does not probe (the reserve provider's member) is counted by the reserve
            # tier (ctl.prov.rst) - its failures / attempt come first, the judge's «yes» never hides them
            rst = _d(_d(ctl.get('prov')).get('rst'))
            rf = _d(rst.get('fails')).get(tid)
            rf = int(rf) if _num(rf) else 0
            if rf >= need:
                return 'dead', 'fails %d/%d' % (rf, need)
            if rf > 0:
                return 'checking', 'fails %d/%d' % (rf, need)
            if isinstance(_d(rst.get('pending')).get(tid), list) and _d(rst.get('pending')).get(tid):
                return 'checking', 'attempt'
            # a13-144 A2 (MT3000 matrix 19.12 -143: loss 30/70 % and a 20-s ISP drop on the reserve carrier t5 - the page said «Канал ещё не
            # проверен», nodata, the LAN lamp unknown, while the reserve tier had t5's answer window): the reserve tier's own answer window
            # (rst.stats ok_since) = alive by the same rule as the main tier's (its good server, else the judge's fresh «yes»)
            rs = _d(_d(rst.get('stats')).get(tid))
            if _num(rs.get('ok_since')):
                rg = rst.get('good')
                good = rg.get(tid) if isinstance(rg, dict) else None
                if good is None or good == t.get('server') or t.get('sites_confirmed') is True:
                    return 'alive', 'reserve'
                if _judged_yes(ready, tid, t.get('server')):
                    return 'alive', 'sites'
                return 'unchecked', 'server-changed'
        if _num(t.get('ok_since')):
            good = _d(ctl.get('good')).get(tid)
            if good is None or good == t.get('server') or t.get('sites_confirmed') is True:
                return 'alive', None
            if _judged_yes(ready, tid, t.get('server')):
                return 'alive', 'sites'
            return 'unchecked', 'server-changed'
        if _judged_yes(ready, tid, t.get('server')):
            return 'alive', 'sites'
        return 'unchecked', 'no-check'
    if m is not None:
        rst = _d(_d(ctl.get('prov')).get('rst'))
        if tid not in _d(ctl.get('stats')) and tid in _d(rst.get('stats')):  # a13-153: the reserve provider's member is judged by its own tier
            ctl, pend = rst, _d(rst.get('pending')).get(tid)
        fails = int(_d(ctl.get('fails')).get(tid)) if _num(_d(ctl.get('fails')).get(tid)) else 0
        if m.get('connecting') is True:
            return 'checking', 'connecting'
        if m.get('verdict') == 'dead' or fails >= need:
            return 'dead', _s(m.get('code')) or ('fails %d/%d' % (fails, need))
        if fails > 0:
            if tid in _d(ctl.get('wsite')):
                return 'wait_sites', 'sites'
            return 'checking', 'fails %d/%d' % (fails, need)
        if isinstance(pend, list) and pend:
            return 'checking', 'attempt'
        if m.get('verdict') == 'alive':
            return 'alive', None
        return 'unchecked', 'no-check'
    if isinstance(tid, str) and tid.startswith('v'):
        return 'unchecked', 'not-up'
    return 'unchecked', 'unknown'


def _proto(st, tid):
    if tid in _tunnels(st):
        return 'wg'
    if tid in _members(st) or (isinstance(tid, str) and tid.startswith('v')):
        return 'ovpn'
    return None


def _prov_title(inp, tid):
    name = _d(inp.get('prov')).get(tid)
    if not isinstance(name, str) or name == '' or name == 'other':
        return None
    for p in _l(_d(_d(inp.get('st')).get('providers')).get('list')):
        if isinstance(p, dict) and p.get('name') == name and _s(p.get('title')):
            return p['title']
    return PROV_TITLE.get(name, name)


def _tstats(st, tid):
    """the controller's window of tunnel `tid`: the main tier's, else the reserve provider's own tier (a13-149, Codex r6 #14: the card of the
    reserve fell back to an old background ping)"""
    ctl = _d(st.get('ctl'))
    x = _d(_d(ctl.get('stats')).get(tid))
    return x if x else _d(_d(_d(_d(ctl.get('prov')).get('rst')).get('stats')).get(tid))


def _ok_since(st, tid):
    t = _tunnels(st).get(tid)
    if t is not None and _num(t.get('ok_since')):
        return t['ok_since']
    x = _tstats(st, tid)
    return x.get('ok_since') if _num(x.get('ok_since')) else None


def _tunnel_fact(st, tid):
    """the controller's probe through the tunnel (rtt, loss of its ring) - a fact, not a verdict"""
    t = _tunnels(st).get(tid)
    x = _tstats(st, tid)
    ms = t.get('rtt') if t is not None and _num(t.get('rtt')) else (x.get('rtt') if _num(x.get('rtt')) else None)
    loss = t.get('loss') if t is not None and _num(t.get('loss')) else _ring_loss(x.get('ring'))
    if ms is None and loss is None:
        return None
    return {'ms': _r(ms) if ms is not None else None, 'loss': int(loss) if loss is not None else None}


# ---- a13-137 stage 5: the readiness map (ov_online.view, written by the daemon to <ram>/ready.json) ------------------------------------
READY_STATES = ('unchecked', 'yes', 'unsure', 'no')


def _ready(inp):
    """-> {carrier_s, reserve_s, sweep_s, fresh_s, items: [{key, tunnel, server, state, why, kind, at (wall), age (s, now), ok, asked,
    fresh}]} | None (no map yet). The age and «fresh» are counted at THIS state tick (the file keeps the clock of each check's start)."""
    rv = inp.get('ready')
    if not isinstance(rv, dict):
        return None
    now = inp.get('now')
    fs = rv.get('fresh_s') if _num(rv.get('fresh_s')) else None
    rows = []
    for x in _l(rv.get('items')):
        if not isinstance(x, dict) or not isinstance(x.get('key'), str):
            continue
        at = x.get('at') if _num(x.get('at')) else None
        age = _r(now - at) if at is not None and _num(now) else None
        state = x.get('state') if x.get('state') in READY_STATES else 'unchecked'
        rows.append({'key': x['key'], 'tunnel': _s(x.get('tunnel')), 'server': _s(x.get('server')), 'state': state, 'why': _s(x.get('why')),
                     'kind': _s(x.get('kind')), 'at': _wall(inp, at), 'age': age,
                     'ok': int(x['ok']) if _num(x.get('ok')) else None, 'asked': int(x['asked']) if _num(x.get('asked')) else None,
                     'remaining_s': max(0, math.floor(fs - (now - at))) if age is not None and fs is not None else None,
                     'fresh': state == 'yes' and age is not None and fs is not None and 0 <= now - at <= fs})
    return {'carrier_s': rv.get('carrier_s') if _num(rv.get('carrier_s')) else None,
            'reserve_s': rv.get('reserve_s') if _num(rv.get('reserve_s')) else None,
            'sweep_s': rv.get('sweep_s') if _num(rv.get('sweep_s')) else None, 'fresh_s': fs, 'items': rows}


def _sites_fact(inp, sid=None, tid=None):
    """the newest map entry of a server (`sid`: any tunnel or the sweep) or of a tunnel (`tid`: its own entry) -> servers[].facts.sites
    {state, ok, asked, kind, at, age, fresh} | None (a fact with its time: it never decides the colour)"""
    best = None
    for x in _l(_d(inp.get('_ready')).get('items')):
        if (sid is not None and x['server'] == sid) or (tid is not None and x['key'] == tid):
            if x['age'] is not None and (best is None or best['age'] is None or x['age'] < best['age']):
                best = x
            elif best is None:
                best = x
    if best is None:
        return None
    return {'state': best['state'], 'ok': best['ok'], 'asked': best['asked'], 'kind': best['kind'], 'at': best['at'], 'age': best['age'],
            'fresh': best['fresh']}


# ---- servers -----------------------------------------------------------------------------------------------------------------------------
def _probe(inp, h):
    """the OpenVPN probe of THIS endpoint (ip + port + proto) -> {result, endpoint, at, ms, age} | None. a13-137 F14 (review N-5): the
    endpoint of the host row is ov_ovprof.probe_ep (no port = 1194, no protocol = udp) - the controller's own identity, so the page never
    calls a host alive by a probe of another port / protocol the controller does not count (Lua twin: the same M.probe_ep)"""
    p = _d(_d(inp.get('probe')).get('hosts')).get(h.get('host'))
    if not isinstance(p, dict) or not isinstance(p.get('state'), str):
        return None
    port, proto = ov_ovprof.probe_ep(h)
    if p.get('port') is not None and not (_num(p['port']) and p['port'] == port):
        return None  # another port of the same address was checked: this endpoint stays unchecked
    if p.get('proto') is not None and not (isinstance(p['proto'], str) and ('tcp' if p['proto'].startswith('tcp') else 'udp') == proto):
        return None
    st = p['state']
    res = {'alive': 'answer', 'unverified': 'unverified', 'dead': 'silent', 'refused': 'refused'}.get(st, 'error')
    age = _r(inp['now'] - p['at']) if _num(p.get('at')) and _num(inp.get('now')) else None
    return {'result': res, 'endpoint': '%s:%d/%s' % (h.get('host'), port, proto),
            'at': _wall(inp, p.get('at')), 'ms': _r(p['rtt_ms']) if _num(p.get('rtt_ms')) else None, 'age': age,
            'dead_n': int(p['dead_n']) if _num(p.get('dead_n')) else (1 if st == 'dead' else 0)}


def _probe_state(inp, pr):
    fresh = _d(_d(inp.get('st')).get('settings')).get('ovpn_probe_fresh')
    fresh = fresh if _num(fresh) else 600
    if pr is None or pr['age'] is None or pr['age'] > fresh:
        return 'unchecked', 'probe-old' if pr is not None else 'no-check'
    if pr['result'] in ('answer', 'unverified'):
        return 'alive', 'probe'
    if pr['result'] == 'refused':
        return 'dead', 'probe-refused'
    if pr['result'] == 'silent':
        return ('dead', 'probe-silent') if pr['dead_n'] >= DEAD_N else ('checking', 'probe-silent-1')
    return 'unchecked', 'probe-error'


def _roles(inp, pair):
    """tunnel id -> role of the tunnel (carrier / reserve / lane)"""
    out = {}
    for ln in _l(_d(inp.get('st')).get('lanes')):
        if isinstance(ln, dict) and isinstance(ln.get('tunnel'), str):
            out[ln['tunnel']] = 'lane'
    if pair['reserve_tid']:
        out[pair['reserve_tid']] = 'reserve'
    if pair['carrier_tid']:
        out[pair['carrier_tid']] = 'carrier'
    return out


ROLE_RANK = {'carrier': 0, 'reserve': 1, 'lane': 2}  # a13-152: a server on several tunnels is judged by the most important one


def _count(servers, tid):
    """a13-152: the ONE count of a tunnel's servers (the pair's cards and the lines' alike; the browser counted a line's by itself and saw
    only the servers whose FIRST tunnel it was: «1 of 1» instead of «3 of 6»). n = the switched-on ones, off = the others"""
    mine = [r for r in servers if r['tunnel'] == tid or tid in (r.get('tunnels') or [])] if isinstance(tid, str) else []
    out = {'n': 0, 'alive': 0, 'unchecked': 0, 'dead': 0, 'off': 0}
    for r in mine:
        if r['state'] == 'off':
            out['off'] += 1
        else:
            out['n'] += 1
            if r['state'] in out:
                out[r['state']] += 1
    return out


def _connected(m, h):
    """the OpenVPN member `m` is connected to THIS endpoint: the address and, when the executor names them, the port and the protocol too
    (a13-152, Codex r2 12: one address on two ports read as two answering servers)"""
    m = _d(m)
    if not isinstance(m.get('host'), str) or _ip(m['host']) != h.get('host'):
        return False
    now = m.get('now')
    if not (isinstance(now, list) and len(now) == 3 and _num(now[1]) and isinstance(now[2], str)):
        return True
    return ov_ovprof.probe_ep({'host': h.get('host'), 'port': now[1], 'proto': now[2]}) == ov_ovprof.probe_ep(h)


def main_wg_off(inp, pair):
    """a13-144 E (MT3000 matrix 19.12 -143: every WireGuard server of the pair's main member t1 was switched off in the settings; t1 kept
    the LAN only as the active one (ov_model.effective), after the move to the reserve provider it left the channel - its tunnel went
    down, no way back for 3 h and no rescue when the reserve died, while the page showed those servers as «не проверен»): True when the
    pair has a WireGuard member with server rows and every such row is switched off (enabled / usable False)."""
    st = _d(inp.get('st'))
    ch = next((c for c in _l(inp.get('chans')) if isinstance(c, dict) and c.get('id') == pair['channel']), None)
    if ch is None:
        return False
    rows = [s for s in _l(st.get('servers')) if isinstance(s, dict) and s.get('tunnel') in _l(ch.get('members'))]
    return bool(rows) and all(s.get('usable') is False or s.get('enabled') is False for s in rows)


def _servers(inp, pair):
    st = _d(inp.get('st'))
    need = _need(st)
    clock = st.get('clock') if _num(st.get('clock')) else inp.get('now')
    tun = _tunnels(st)
    roles = _roles(inp, pair)
    warm, blocked = _d(st.get('warm')), _d(st.get('blocked'))
    rows = []
    for s in _l(st.get('servers')):
        if not isinstance(s, dict) or not isinstance(s.get('id'), str):
            continue
        sid = s['id']
        act = sorted((k for k, t in tun.items() if t.get('server') == sid), key=lambda k: (ROLE_RANK.get(roles.get(k), 3), k))
        tid = act[0] if act else s.get('tunnel')
        off = s.get('usable') is False or s.get('enabled') is False
        if off and act:
            # a13-144 E: switched off by the owner but it still holds the tunnel (VPN-OWN-179 semantics: until the move) - its real verdict
            state, why = verdict_of(st, act[0], need, _d(inp.get('_ready')).get('items'))[0], 'disabled'
        elif off:
            state, why = 'off', 'disabled'
        elif act:  # a13-152: a server that STANDS on a tunnel has the verdict of that tunnel - a pause of its past never hides it
            state, why = verdict_of(st, act[0], need, _d(inp.get('_ready')).get('items'))
        elif _num(blocked.get(sid)) and (not _num(clock) or blocked[sid] > clock):
            state, why = 'paused', 'held'
        else:
            w = _d(warm.get(sid))
            if w.get('fresh') is False or not w:
                state, why = 'unchecked', 'warm-old' if w else 'no-check'
            elif w.get('state') == 'alive':
                state, why = 'alive', 'warm'
            elif w.get('state') == 'dead':
                state, why = 'dead', 'warm'
            else:
                state, why = 'unchecked', 'no-check'
        since = _wall(inp, _ok_since(st, act[0])) if act and state == 'alive' else None
        rows.append({'id': sid, 'name': _s(s.get('name')) or _s(s.get('host')) or sid, 'host': _s(s.get('host')), 'proto': 'wg',
                     'provider': _prov_title(inp, tid) if isinstance(tid, str) else None, 'country': _s(s.get('country')),
                     'tunnel': tid if isinstance(tid, str) else None, 'tunnels': [x for x in _l(s.get('tunnels')) if isinstance(x, str)] or None,
                     'role': (roles.get(act[0]) if act else None) or 'spare', 'stands': bool(act),
                     'state': state, 'why': why, 'since': since,
                     'facts': {'icmp': _icmp(inp, s.get('host')), 'tunnel': _tunnel_fact(st, act[0]) if act else None, 'probe': None,
                               'sites': _sites_fact(inp, sid=sid)}})
    mem = _members(st)
    held = _d(_d(st.get('ovpn')).get('held'))
    for h in _l(inp.get('ovh')):
        if not isinstance(h, dict) or not isinstance(h.get('id'), str):
            continue
        # a13-152 (Codex r1 4): one address in two profiles is one server - the profile that is connected to it now
        ents = [x for x in _l(h.get('entries')) if isinstance(x, str)] or [h.get('entry')]
        on = [x for x in ents if _connected(mem.get(x), h)]
        on.sort(key=lambda x: (0 if mem[x].get('verdict') == 'alive' else 1, ROLE_RANK.get(roles.get(x), 3)))
        tid = on[0] if on else h.get('entry')
        m = _d(mem.get(tid))
        cur = bool(on)
        hd, mh = held.get(h.get('host')), _d(m.get('held')).get(h.get('host'))
        pr = _probe(inp, h)
        if h.get('enabled') is False:
            state, why = 'off', 'disabled'
        elif cur and (m.get('verdict') in ('alive', 'dead') or m.get('connecting') is True):
            state, why = verdict_of(st, tid, need)
        elif (isinstance(hd, list) and hd and _num(hd[0]) and (not _num(clock) or hd[0] > clock)) or \
                (_num(mh) and (not _num(clock) or mh > clock)):
            state, why = 'paused', 'held'
        else:
            state, why = _probe_state(inp, pr)
        since = _wall(inp, _ok_since(st, tid)) if cur and state == 'alive' else None
        rows.append({'id': h['id'], 'name': _s(h.get('name')) or _s(h.get('host')) or h['id'], 'host': _s(h.get('host')), 'proto': 'ovpn',
                     'provider': _prov_title(inp, tid) if isinstance(tid, str) else None, 'country': _s(h.get('country')),
                     'tunnel': tid if isinstance(tid, str) else None, 'role': (roles.get(tid) if cur else None) or 'spare', 'stands': cur,
                     'tunnels': ents if len(ents) > 1 else None,
                     'state': state, 'why': why, 'since': since,
                     'facts': {'icmp': _icmp(inp, h.get('host')), 'tunnel': _tunnel_fact(st, tid) if cur else None, 'probe': pr,
                               'sites': _sites_fact(inp, tid=tid) if cur and isinstance(tid, str) else None}})
    for i, r in enumerate(rows):
        r['_i'] = i
    rows.sort(key=lambda r: (TIER.get(r['state'], 9), 0 if r['role'] == 'carrier' else 1,
                             (r['facts']['icmp'] or {}).get('ms') if (r['facts']['icmp'] or {}).get('ms') is not None else 10 ** 9, r['_i']))
    for r in rows:
        del r['_i']
    return rows


def _ovpn_hosts(inp, servers):
    """The OpenVPN servers the module may use, each ONE once (a13-149: the pair and every line list the same hosts - 156 «servers» were 48): a
    host answers when it answered for any of them, is silent when every check of it said so, else it is not checked."""
    total = answer = silent = unchecked = 0
    names = []
    at = None
    best = {}
    for r in servers:
        if r['proto'] == 'ovpn' and r['state'] != 'off':
            k = r.get('host') or r['name']
            o = best.get(k)
            if o is None or (o['state'] != 'alive' and (r['state'] == 'alive' or (o['state'] == 'dead' and r['state'] != 'dead'))):
                best[k] = r
            pr = r['facts']['probe']
            if pr is not None and pr.get('at') is not None and (at is None or pr['at'] > at):
                at = pr['at']
    for r in servers:
        if r['proto'] != 'ovpn' or r['state'] == 'off' or best.get(r.get('host') or r['name']) is not r:
            continue
        total += 1
        if r['state'] == 'alive':
            answer += 1
        elif r['state'] == 'dead':
            silent += 1
            if len(names) < SILENT_NAMES:
                names.append(r['name'])
        else:
            unchecked += 1
    return {'total': total, 'answer': answer, 'silent': silent, 'unchecked': unchecked, 'silent_names': names,
            'none_answered': total > 0 and answer == 0 and silent > 0, 'checked_at': at}


# ---- the pair, the lanes -------------------------------------------------------------------------------------------------------------
def _pair_ids(inp):
    """the pair channel of the model: carrier = its active tunnel, reserve = its other member (the other protocol first)"""
    pc = None
    for c in _l(inp.get('chans')):
        if isinstance(c, dict) and c.get('role') == 'pair':
            pc = c
            break
    if pc is None:
        return {'channel': None, 'carrier_tid': None, 'reserve_tid': None}
    st = _d(inp.get('st'))
    car = pc.get('active') if isinstance(pc.get('active'), str) and pc['active'] != '' else None
    others = [m for m in _l(pc.get('members')) if isinstance(m, str) and m != car]
    cp = _proto(st, car) if car else None
    res = next((m for m in others if m[:1] != (car or ' ')[:1] and (cp is None or _proto(st, m) != cp)), None)
    if res is None and others:
        res = others[0]
    if _d(st.get('providers')).get('state') == 'carrying' and car is not None:
        # a13-152: the reserve PROVIDER carries - «the other one» is the main provider, and it is available when ANY of its tunnels answers
        # (its WireGuard answered for 68 s while the page judged it by its dead OpenVPN: «the main one is unavailable»)
        pv = _d(inp.get('prov'))
        main = [m for m in others if pv.get(m) != pv.get(car)] or others
        for want in (('alive',), ('checking', 'wait_sites', 'unchecked')):
            hit = next((m for m in main if verdict_of(st, m, None, _d(inp.get('_ready')).get('items'))[0] in want), None)
            if hit is not None:
                res = hit
                break
    return {'channel': pc.get('id'), 'carrier_tid': car, 'reserve_tid': res}


def _auth_wait(st, tid, state):
    row = _d(_members(st).get(tid))
    wait = row.get('auth_wait_s')
    if state == 'dead' and _num(wait) and wait > 0:
        return wait
    return None


def _route(inp, tid, servers, lanes_in):
    st = _d(inp.get('st'))
    if not isinstance(tid, str):
        return {'tunnel': None, 'proto': None, 'state': 'empty', 'why': 'no-member', 'server': None, 'name': None, 'host': None, 'port': None,
                'country': None, 'provider': None, 'since': None, 'facts': {'tunnel': None, 'icmp': None},
                'servers': _count(servers, None), 'lane': None}
    proto = _proto(st, tid)
    state, why = verdict_of(st, tid, None, _d(inp.get('_ready')).get('items'))
    t = _tunnels(st).get(tid)
    m = _members(st).get(tid)
    sid = host = port = None
    if t is not None:
        sid = t.get('server') if isinstance(t.get('server'), str) else None
        for c in _l(st.get('channels')):
            if isinstance(c, dict) and c.get('tunnel') == tid and c.get('server') == sid and sid is not None:
                port = c.get('port') if _num(c.get('port')) else None
    elif m is not None:
        host = _ip(m.get('host'))
        port = m['now'][1] if isinstance(m.get('now'), list) and len(m['now']) > 1 and _num(m['now'][1]) else None
    row = None
    for r in servers:
        if r['tunnel'] == tid and ((sid is not None and r['id'] == sid) or (host is not None and r['host'] == host)):
            if row is None or (r.get('stands') is True and row.get('stands') is not True):
                row = r  # the endpoint it is connected to, not another port of the address
    lane = None
    for i, ln in enumerate(lanes_in):
        if isinstance(ln, dict) and ln.get('tunnel') == tid:
            lane = i + 1
            break
    return {'tunnel': tid, 'proto': proto, 'state': state, 'why': why, 'server': sid if sid is not None else (row or {}).get('id'),
            'name': (row or {}).get('name'), 'host': host if host is not None else (row or {}).get('host'), 'port': port,
            'country': (row or {}).get('country'), 'provider': _prov_title(inp, tid),
            'since': _wall(inp, _ok_since(st, tid)) if state == 'alive' else None,
            'facts': {'tunnel': _tunnel_fact(st, tid), 'icmp': (row or {}).get('facts', {}).get('icmp')},
            'servers': _count(servers, tid), 'lane': lane}


def _lanes(inp, servers):
    st = _d(inp.get('st'))
    on = st.get('mode') == 'on'
    hold = _d(_d(st.get('ctl')).get('hold'))
    tun, mem = _tunnels(st), _members(st)
    out = []
    n = 0
    for ln in _l(st.get('lanes')):
        if not isinstance(ln, dict) or not isinstance(ln.get('channel'), str):
            continue
        n += 1
        tid = ln.get('tunnel') if isinstance(ln.get('tunnel'), str) else None
        fo = _d(ln.get('follow'))
        via = fo['via'] if isinstance(fo.get('via'), str) else tid
        dom = int(ln['domains']) if _num(ln.get('domains')) else 0
        nets = int(ln['nets']) if _num(ln.get('nets')) else 0
        if ln.get('enabled') is False:
            state, why = 'off', 'owner'
        elif not on:
            state, why = 'unchecked', 'mode'
        elif dom == 0 and nets == 0:
            state, why = 'empty', 'no-targets'
        elif via is None:
            state, why = 'unchecked', 'no-tunnel'
        else:
            state, why = verdict_of(st, via, None, _d(inp.get('_ready')).get('items'))
            pq = _d(st.get('pending')).get(tid) if tid is not None else None
            if state in ('alive', 'unchecked') and tid is not None and isinstance(pq, list) and pq:
                state, why = 'checking', 'attempt'
        server = None
        if via in tun:
            server = tun[via].get('server')
        elif via in mem:
            server = _ip(mem[via].get('host'))
        name = None
        for r in servers:
            if r['tunnel'] == via and server is not None and (r['id'] == server or (r['host'] == server and r.get('stands') is True)):
                name = r['name']
                server = r['id']  # a13-137 R3 (Codex 6.3 r3 new №2): the server id like the pair's carrier (an OpenVPN host row id, never its IP)
                break
        h = _d(hold.get(ln['channel']))
        out.append({'id': ln['channel'], 'n': n, 'set': _s(ln.get('set')), 'name': _s(ln.get('name')), 'enabled': ln.get('enabled') is not False,
                    'state': state, 'why': why,
                    'auth_wait_s': _auth_wait(st, via, state),
                    'via': {'tunnel': via, 'server': server, 'name': name, 'proto': _proto(st, via) if via else None, 'follow': bool(fo.get('via'))},
                    'country': _s(ln.get('country')) or (_l(ln.get('home'))[0] if _l(ln.get('home')) and isinstance(_l(ln.get('home'))[0], str) else None),
                    'targets': {'domains': dom, 'nets': nets},
                    'hold': {'country': _s(h.get('cc')), 'since': _wall(inp, h.get('since')), 'out': _num(h.get('out'))} if _num(h.get('since')) else None,
                    'since': _wall(inp, _ok_since(st, via)) if state == 'alive' and via else None,
                    'servers': _count(servers, tid),  # a13-152: of the line's OWN tunnel, also while it rides the pair's
                    'facts': {'tunnel': _tunnel_fact(st, via) if via else None}})
    out.sort(key=lambda x: (TIER.get(x['state'], 9), x['n']))
    return out


# ---- the top line --------------------------------------------------------------------------------------------------------------------
def _budget(st):
    """the bridge budget is spent for THIS bridge episode (VPN-OWN-255 at or after its start)"""
    br = _d(st.get('bridge'))
    t0 = br.get('since') if _num(br.get('since')) else None
    for e in reversed(_l(st.get('events'))):
        if isinstance(e, list) and len(e) > 1 and e[1] == 'VPN-OWN-255':
            return t0 is None or not _num(e[0]) or e[0] >= t0 - 1
    return False


def _bypass(inp, st):
    """VPN-OWN-049 said in the last 120 s: the gate still sees GL's acceleration and the mode could not end (the page's own rule)"""
    now = inp.get('wall')
    return _num(now) and any(isinstance(e, list) and len(e) > 1 and e[1] == 'VPN-OWN-049' and _num(e[0]) and 0 <= now - e[0] <= 120
                             for e in _l(st.get('events')))


def _headline(inp, pair, carrier, reserve):
    st = _d(inp.get('st'))
    mode = st.get('mode')
    hold = _d(_d(st.get('ctl')).get('hold'))
    ph = _d(hold.get(pair['channel'])) if pair['channel'] else {}
    br = isinstance(st.get('bridge'), dict)
    code = None
    if mode == 'restoring' and isinstance(st.get('hold'), dict):
        key = 'gl-hold'
    elif mode == 'restoring':
        key = 'restoring'
    elif mode == 'enabling':
        key = 'enabling'
    elif mode not in ('on', 'off'):
        key = 'mode-unknown'
        code = st.get('code') if st.get('code') in ('VPN-OWN-147', 'VPN-OWN-227') else 'VPN-OWN-147'
    elif mode == 'off':
        key = 'gl'
        for e in _l(st.get('events')):
            if isinstance(e, list) and len(e) > 1 and e[1] in RET:
                code = e[1]
    elif _d(st.get('enable')).get('code') == 'VPN-OWN-374':
        key = 'enable-ovpn'
    elif st.get('wan') == 'down':
        key = 'wan'
    elif _num(ph.get('since')) and not _num(ph.get('out')):
        key = 'hold-wait'
    elif br:
        key = 'bridge' if carrier['state'] == 'alive' else 'bridge-wait'
        if _d(st.get('bridge')).get('online') is True:
            code = 'VPN-OWN-712'  # a13-137 F11: the move onto a fresh «yes» (the bridge setting off) has its own code
        if _budget(st):
            code = 'VPN-OWN-255'  # a13-153: only the way BACK waits - the bridge itself carries (the page said «waiting», the LAN lamp grey)
    elif pair['carrier_tid'] is None:
        key = 'none'
    elif carrier['state'] == 'dead' and reserve['state'] in ('dead', 'empty', 'off'):
        key = 'all-dead'
    elif carrier['state'] == 'wait_sites':
        key = 'sites'
    elif carrier['state'] == 'checking':
        key = 'connecting'
    elif carrier['state'] == 'dead':
        key = 'carrier-down'
    elif carrier['state'] == 'alive':
        key = 'ok'
    else:
        key = 'unchecked'
    lv, c0, ru, en = HEAD[key]
    guard_ok = _d(st.get('guard')).get('ok') is True and not _bypass(inp, st)  # a13-159 (Codex): acceleration goes past the firewall
    if st.get('mode') == 'on' and not guard_ok:
        lv = 'bad' if isinstance(st.get('guard'), dict) or lv == 'bad' else 'warn'
        if key in ('ok', 'bridge'):
            ru, en = 'Защита VPN не подтверждена', 'VPN protection unconfirmed'
    code = code or c0
    if key == 'hold-wait' and _s(ph.get('cc')):
        ru, en = ru + ' ' + ph['cc'].upper(), en + ' ' + ph['cc'].upper()
    icons = []
    sets = _d(st.get('settings'))
    if br:
        icons.append('bridge')
    elif sets.get('bridge') in ('off', 0, '0'):
        icons.append('nobridge')
    if _d(st.get('providers')).get('state') == 'carrying':
        icons.append('reserve')
    if carrier['proto'] and key in ('ok', 'bridge', 'bridge-wait', 'connecting', 'sites', 'carrier-down'):
        icons.append(carrier['proto'])
    if key in ('connecting', 'sites', 'carrier-down', 'enabling', 'restoring', 'enable-ovpn') or \
            (carrier['state'] == 'alive' and ((isinstance(_d(st.get('pending')).get(carrier['tunnel']), list) and _d(st.get('pending')).get(carrier['tunnel']))
                                            or reserve['state'] == 'checking')):
        icons.append('switch')
    if guard_ok and key in ('all-dead', 'hold-wait', 'gl-hold', 'mode-unknown'):
        icons.append('lock')
    return {'level': lv, 'key': key, 'code': code, 'numeric': numeric(code), 'text': ru, 'text_en': en, 'icons': icons}


def _internet(inp, head, carrier):
    st = _d(inp.get('st'))
    w = st.get('wan')
    lan = NET.get(head['key'], 'unknown')
    if head['key'] == 'gl':
        lan = 'unknown'
    return {'lan': lan, 'wan': 'down' if w == 'down' else ('up' if w in ('up', 'ok') else 'unknown'),
            'via': {'tunnel': carrier['tunnel'], 'server': carrier['server'], 'name': carrier['name'], 'host': carrier['host'],
                    'proto': carrier['proto']} if lan == 'up' else None,
            'down_since': _d(inp.get('_s24')).get('gaps', {}).get('now_down_since')}


def _protection(st):
    mode = st.get('mode')
    g = st.get('guard') if isinstance(st.get('guard'), dict) else None
    nets = [{'name': n.get('name'), 'dev': n.get('dev'), 'mode': n.get('mode'), 'lan': bool(n.get('fixed') or n.get('dev') == 'br-lan')}
            for n in _l(st.get('nets')) if isinstance(n, dict)]
    if mode == 'on' and g is not None and g.get('ok') is True:
        state, why = 'ok', None
    elif mode == 'on' and g is not None:
        state, why = 'broken', 'nft' if not g.get('nft') else 'ipt'
    elif mode in ('enabling', 'restoring'):
        state, why = 'unknown', 'hold' if isinstance(st.get('hold'), dict) else 'switching'
    else:
        state, why = 'unknown', 'no-firewall-data' if mode == 'on' else 'mode'
    b = _d(st.get('settings')).get('bridge')
    return {'state': state, 'why': why, 'nft': g.get('nft') if g else None, 'routes': None, 'lan_block': isinstance(st.get('hold'), dict),
            'guests': nets, 'ipv6': 'blocked' if state == 'ok' else 'unknown', 'bridge': b not in ('off', 0, '0'),
            'direct': [x for x in _l(_d(st.get('settings')).get('direct_ifaces')) if isinstance(x, str)]}


# ---- statistics --------------------------------------------------------------------------------------------------------------------------
def _stats24(inp):
    st = _d(inp.get('st'))
    tl = _d(st.get('timeline'))
    B = int(tl['bucket']) if _num(tl.get('bucket')) and tl['bucket'] > 0 else 300
    out = {'window': None, 'observed_s': 0, 'vpn_s': 0, 'down_s': 0, 'vpn_pct': None,
           'gaps': {'n': 0, 'longest_s': 0, 'now_down_since': None}, 'transitions': None, 'hours': [], 'traffic': None}
    if _num(tl.get('now')) and tl['now'] > 0:
        to = (int(tl['now']) + 1) * B
        start = to - 86400
        h0 = (to - 1) // 3600 * 3600 - 23 * 3600
        hours = [{'from': h0 + i * 3600, 'to': h0 + (i + 1) * 3600, 'observed_s': 0, 'down_s': 0, 'by_path': {}} for i in range(24)]
        longest = 0
        for r in _l(tl.get('b')):
            if not isinstance(r, list) or len(r) < 5 or not _num(r[0]) or r[0] > tl['now']:
                continue
            t0 = int(r[0]) * B
            if t0 < start:
                continue
            if t0 < h0:  # oldest partial clock hour
                h0 -= 3600
                hours.insert(0, {'from': h0, 'to': h0 + 3600, 'observed_s': 0, 'down_s': 0, 'by_path': {}})
            hr = hours[(t0 - h0) // 3600]
            d = int(r[1]) if _num(r[1]) and r[1] > 0 else 0
            hr['down_s'] += d
            hr['observed_s'] += d
            out['down_s'] += d
            out['gaps']['n'] += int(r[2]) if _num(r[2]) and r[2] > 0 else 0
            if _num(r[3]) and r[3] > longest:
                longest = int(r[3])
            for k in sorted(_d(r[4])):
                v = r[4][k]
                if _num(v) and v > 0:
                    hr['by_path'][k] = hr['by_path'].get(k, 0) + int(v)
                    hr['observed_s'] += int(v)
                    out['vpn_s'] += int(v)
        out['gaps']['longest_s'] = min(longest, 86400)
        out['observed_s'] = out['vpn_s'] + out['down_s']
        out['window'] = {'from': start, 'to': to}
        out['hours'] = hours
        if out['observed_s'] > 0:
            out['vpn_pct'] = math.floor(out['vpn_s'] * 1000 / out['observed_s'] + 0.5) / 10
        dn = tl.get('dn')
        if _num(dn) and dn > 0 and _num(inp.get('wall')) and inp.get('synced'):
            out['gaps']['now_down_since'] = _r(inp['wall'] - dn)
    out['switch_kinds'] = [dict({'kind': r['kind'], 'n': int(r['n'])},
                                **{k: r[k] for k in ('avg_ds', 'max_ds', 'last_ds', 'last_wall') if _num(r.get(k))}) for r in _l(_d(st.get('transitions')).get('kinds'))
                           if isinstance(r, dict) and isinstance(r.get('kind'), str) and _num(r.get('n')) and r['n'] > 0]
    # a13-149 (owner 22.12 «всю статистику верно»): the losses are counted in ONE place (the loss recorder, status.netloss): the statistics page,
    # the status panel and the lamp show the same number; the timeline gives the seconds
    nl = _d(st.get('netloss'))
    if _num(nl.get('day')) and _num(nl.get('longest_ds')):
        # a13-152: «the longest» and «in all» are ONE account. The recorder counted a restart of the module as one break of 10 hours, longer than
        # the whole time without internet: a value longer than all the time without internet the timeline saw (a missed sample aside) is not a break anybody watched
        top = out['gaps']['longest_s']
        longest = int(math.floor(nl['longest_ds'] / 10 + 0.5))
        if out['window'] is not None and longest > max(top, out['down_s']) + GAP_SLACK:
            longest = top
        out['gaps'].update({'n': int(nl['day']), 'longest_s': longest,
                            'short': int(nl['short']) if _num(nl.get('short')) else 0, 'min_s': int(nl['min_s']) if _num(nl.get('min_s')) else 10,
                            'lanes': int(nl['lanes']) if _num(nl.get('lanes')) else 0})
    if out['window'] is not None and out['gaps']['longest_s'] > out['down_s']:
        more = out['gaps']['longest_s'] - out['down_s']  # a break shorter than one sample of the timeline
        at = max(range(len(out['hours'])), key=lambda i: (out['hours'][i]['down_s'], i)) if out['hours'] else None
        if at is not None:  # a13-153: the bars show the same seconds as the total
            out['hours'][at]['down_s'] += more
            out['hours'][at]['observed_s'] += more
        out['down_s'] = out['gaps']['longest_s']
        out['observed_s'] = out['vpn_s'] + out['down_s']
        out['vpn_pct'] = math.floor(out['vpn_s'] * 1000 / out['observed_s'] + 0.5) / 10
    out['unobserved_s'] = max(0, 86400 - out['observed_s']) if out['window'] is not None else None
    day = _d(_d(st.get('transitions')).get('day'))
    if _num(day.get('n')):
        n = int(day['n'])
        out['transitions'] = {'n': n, 'avg_s': (math.floor(day['sum_ds'] / n + 0.5) / 10) if n and _num(day.get('sum_ds')) else None,
                              'max_s': math.floor(day['max_ds'] + 0.5) / 10 if _num(day.get('max_ds')) else None, 'gap_s': math.floor(day['gap_ds'] + 0.5) / 10 if _num(day.get('gap_ds')) else 0,
                              'complete': day.get('partial') is not True, 'lanes': int(day['lanes']) if _num(day.get('lanes')) else 0,
                              'kinds': [{'kind': r['kind'], 'n': int(r['n']), 'avg_s': math.floor((r.get('avg_ds') or 0) + 0.5) / 10,
                                         'max_s': math.floor((r.get('max_ds') or 0) + 0.5) / 10} for r in _l(day.get('kinds'))
                                        if isinstance(r, dict) and isinstance(r.get('kind'), str) and _num(r.get('n')) and r['n'] > 0]}
    out['switch_since'] = int(st['transitions']['since']) if _num(_d(st.get('transitions')).get('since')) else None
    tr = _d(st.get('traffic'))
    bins = _l(tr.get('bins'))
    if _num(tr.get('now')) and bins:
        nb = len(bins)
        per = 1440 // nb if nb else 10
        first = int(tr['now']) - nb * per + 1
        out['traffic'] = {'dl': int(tr['dl']) if _num(tr.get('dl')) else 0, 'ul': int(tr['ul']) if _num(tr.get('ul')) else 0,
                          'avg': [tr.get('avg_dl') if _num(tr.get('avg_dl')) else 0, tr.get('avg_ul') if _num(tr.get('avg_ul')) else 0],
                          'max': [tr.get('max_dl') if _num(tr.get('max_dl')) else 0, tr.get('max_ul') if _num(tr.get('max_ul')) else 0],
                          'observed_min': int(tr['minutes']) if _num(tr.get('minutes')) else 0,
                          'bins': [{'from': (first + i * per) * 60, 'to': (first + (i + 1) * per) * 60,
                                    'dl': b[0] if isinstance(b, list) and len(b) > 1 and _num(b[0]) else 0,
                                    'ul': b[1] if isinstance(b, list) and len(b) > 1 and _num(b[1]) else 0} for i, b in enumerate(bins)]}
    return out


# ---- journal, news -----------------------------------------------------------------------------------------------------------------------
def _journal(inp):
    rows = _l(inp.get('jtail'))
    cls = _d(inp.get('cls'))
    blip = set()
    for r in rows:
        if isinstance(r, list) and len(r) > 2 and r[1] == 'VPN-OWN-676':
            m = re.search(r'(?:^| )id=(\d+)', r[2] if isinstance(r[2], str) else '')
            if m:
                blip.add(m.group(1))
    tail = []
    for r in rows:
        if not isinstance(r, list) or len(r) < 5:
            continue
        f = r[2] if isinstance(r[2], str) else ''
        m = re.search(r'(?:^| )id=(\d+)', f) if r[1] == 'VPN-OWN-669' else None
        tail.append({'id': r[4], 't': r[0], 'code': r[1], 'numeric': numeric(r[1]), 'fields': f, 'n': r[3],
                     'level': cls.get(r[1]) or 'info', 'short': bool(m and m.group(1) in blip)})
    return {'rev': tail[0]['id'] if tail else None, 'tail': tail}


def _news(nv):
    n = _d(nv)
    if not n:
        return None
    return {'rev': n.get('n') if _num(n.get('n')) else 0, 'on': n.get('on') is True, 'channel': n.get('channel'), 'checked_at': n.get('t'),
            'via': n.get('via'), 'tried_at': n.get('try'), 'why': n.get('why'), 'where': n.get('where'), 'items': _l(n.get('items')),
            'update': n.get('update'), 'installed': n.get('installed'), 'due': n.get('due') is True, 'running': n.get('running') is True,
            'wait': n.get('wait') if _num(n.get('wait')) else 0, 'src': n.get('src')}


def _mode(st):
    m = st.get('mode')
    now = {'on': 'own', 'off': 'gl', 'enabling': 'gl', 'restoring': 'own'}.get(m, 'unknown')
    sw = None
    if m == 'enabling':
        sw = {'to': 'own', 'step': _d(st.get('enable')).get('code'), 'since': None}
    elif m == 'restoring':
        sw = {'to': 'gl', 'step': 'hold' if isinstance(st.get('hold'), dict) else 'return',
              'since': _d(st.get('hold')).get('since') if _num(_d(st.get('hold')).get('since')) else None}
    return {'now': now, 'raw': m if isinstance(m, str) else None, 'switching': sw, 'full_control': st.get('full_control')}


def build(inp):
    """the inputs of one state tick -> the state (see the module header). inp: st (the status object of the same tick), chans [{id, role,
    active, members}], ovh [{id, entry, name, host, port, proto, country, enabled}], probe {hosts}, loss {ip: [pct, rtt, t, ...]}, loss_stale,
    prov {tid: provider}, jtail (ov_jview rows with ids), cls {code: class}, news (news_view), now (uptime), wall, synced, meta {seq, boot, pid}"""
    inp = _d(inp)
    st = _d(inp.get('st'))
    ready = inp['_ready'] = _ready(inp)  # before the pair: its verdicts read the readiness map
    pair = _pair_ids(inp)
    servers = _servers(inp, pair)
    lanes_in = [x for x in _l(st.get('lanes')) if isinstance(x, dict)]
    carrier = _route(inp, pair['carrier_tid'], servers, lanes_in)
    reserve = _route(inp, pair['reserve_tid'], servers, lanes_in)
    for member in (carrier, reserve):
        member['auth_wait_s'] = _auth_wait(st, member['tunnel'], member['state'])
    # Only a recent site check of this exact member can confirm the standby.
    reserve['ready_for_s'] = None
    for item in _l(_d(ready).get('items')):
        if (reserve['state'] == 'alive' and item['key'] == reserve['tunnel'] and item['fresh']
                and (reserve['proto'] == 'ovpn' or (reserve['server'] and item['server'] == reserve['server']))):
            reserve['ready_for_s'] = item['remaining_s']
            break
    s24 = _stats24(inp)
    inp['_s24'] = s24
    head = _headline(inp, pair, carrier, reserve)
    meta = _d(inp.get('meta'))
    br = _d(st.get('bridge'))
    tick = meta.get('tick_s') if _num(meta.get('tick_s')) else TICK_S
    out = {
        'meta': {'v': V, 'seq': meta.get('seq'), 'boot': meta.get('boot'), 'made_at': _r(inp['wall']) if _num(inp.get('wall')) else None,
                 'up': math.floor(inp['now'] * 10 + 0.5) / 10 if _num(inp.get('now')) else None,
                 'daemon': {'alive': meta.get('source') != 'rpc', 'pid_ok': meta.get('source') != 'rpc', 'pid': meta.get('pid')},
                 'clock_synced': inp.get('synced') is True, 'fresh': True, 'stale_reason': None, 'tick_s': tick,
                 'stale_after_s': stale_after_s(tick), 'source': meta.get('source') or 'daemon'},
        'headline': head,
        'mode': _mode(st),
        'internet': _internet(inp, head, carrier),
        'protection': _protection(st),
        'pair': {'channel': pair['channel'], 'carrier': carrier, 'reserve': reserve,
                 'bridge': {'on': _d(st.get('settings')).get('bridge') not in ('off', 0, '0'), 'active': isinstance(st.get('bridge'), dict),
                            'via': carrier['tunnel'] if br else None, 'from': br.get('from') if isinstance(br.get('from'), str) else None,
                            'since': _wall(inp, br.get('since')) if br else None, 'budget_spent': bool(br) and _budget(st)}},
        'lanes': _lanes(inp, servers),
        'servers': servers,
        'ovpn_hosts': _ovpn_hosts(inp, servers),
        'ready': ready,  # a13-137 stage 5: the readiness map («интернет всегда»)
        'stats24': s24,
        'journal': _journal(inp),
        'news': _news(inp.get('news')),
        'detail': st,
    }
    # A working primary does not imply a functioning standby or every policy lane.
    off = main_wg_off(inp, pair)
    if head['key'] == 'all-dead' and off:
        head.update(text=head['text'] + OFF_RU, text_en=head['text_en'] + OFF_EN)
    names = {'wg': 'WireGuard', 'ovpn': 'OpenVPN'}
    if head['key'] == 'bridge' and head['level'] == 'ok' and carrier['proto'] in names:  # a13-159 (owner 27.12): say WHAT carries and WHAT is silent
        ru = 'Мост: трафик идёт через ' + names[carrier['proto']]
        en = 'Bridge: traffic goes through ' + names[carrier['proto']]
        if reserve['state'] == 'dead' and reserve['proto'] in names and reserve['proto'] != carrier['proto']:
            ru, en = ru + ', ' + names[reserve['proto']] + ' не отвечает', en + ', ' + names[reserve['proto']] + ' does not answer'
        head.update(text=ru, text_en=en)
    # a13-159 (Codex): ONE missed check under the threshold, no move under way, the channel answered before: the internet is not lost = green
    if head['key'] == 'connecting' and head['level'] == 'warn' and carrier['state'] == 'checking' and str(carrier['why']).startswith('fails ') \
            and st.get('mode') == 'on' and _d(st.get('guard')).get('ok') is True and not _bypass(inp, st) \
            and _num(_ok_since(st, carrier['tunnel'])):
        head.update(level='ok', text='VPN работает · идёт перепроверка', text_en='VPN works · checking again')
    if head['key'] == 'ok' and head['level'] == 'ok':
        lost = sum(1 for lane in out['lanes'] if lane['state'] == 'dead')
        prov = _d(st.get('providers')).get('state') == 'carrying'
        if reserve['state'] == 'dead' or lost or prov or off:
            ru, en = 'Основной VPN работает', 'Primary VPN is up'
            if prov:  # a13-143 A (review): the reserve PROVIDER carries - the pair's other member is the main provider's
                ru, en = 'VPN работает через резервного провайдера', 'VPN works via the backup provider'
                if reserve['state'] == 'dead':
                    ru, en = ru + ' · основной недоступен', en + ' · primary unavailable'
            elif reserve['state'] == 'dead':
                ru, en = ru + ' · резерв недоступен', en + ' · backup unavailable'
                w = reserve.get('auth_wait_s')
                if isinstance(w, (int, float)) and not isinstance(w, bool) and w > 0:  # a13-157: the login waits - said when it comes
                    m = str(int(-(-w // 60)))
                    ru, en = ru + ', вход через ' + m + ' мин', en + ', next login in ' + m + ' min'
            if lost:
                ru, en = ru + ' · недоступно линий: ' + str(lost), en + ' · lines down: ' + str(lost)
            if off:
                ru, en = ru + OFF_RU, en + OFF_EN
            # a13-159 (owner 27.12 «когда есть инет - лампа зеленая»): the internet works = green, whatever else is down; the text and the
            # card of the dead part say what is wrong
            head.update(level='ok', text=ru, text_en=en)
    tail = out['journal']['tail']
    out['last_event'] = {'code': tail[0]['code'], 'numeric': tail[0]['numeric'], 't': tail[0]['t'], 'id': tail[0]['id']} if tail else None
    bad = audit(out)
    out['meta']['check'] = {'ok': not bad, 'bad': bad}
    del inp['_s24']
    del inp['_ready']
    return out


def audit(s):
    """a13-152 (owner 23.12 «чтобы интерфейс соответствовал реальности ... чтобы это отслеживалось»): the state checks ITSELF before it is
    written: two of its fields that a person reads side by side never say opposite things. -> [id of a broken rule], [] = agreed. The daemon
    says a new list with OWN-CORE-CHECK, the page shows it under «Ядро данных»."""
    bad = []
    rows = {r['id']: r for r in _l(s.get('servers')) if isinstance(r, dict)}
    car = _d(_d(s.get('pair')).get('carrier'))
    head = _d(s.get('headline')).get('key')
    if head in ('ok', 'bridge') and car.get('state') != 'alive':
        bad.append('headline')
    if _d(s.get('internet')).get('lan') == 'up' and car.get('state') != 'alive':
        bad.append('internet')
    places = [('carrier', car, car.get('tunnel'), car.get('server')), ('reserve', _d(_d(s.get('pair')).get('reserve')),) + tuple(
        _d(_d(s.get('pair')).get('reserve')).get(k) for k in ('tunnel', 'server'))]
    for ln in _l(s.get('lanes')):
        places.append(('lane:' + str(ln.get('id')), ln, _d(ln.get('via')).get('tunnel'), _d(ln.get('via')).get('server')))
    for name, x, tid, sid in places:
        r = rows.get(sid) if isinstance(sid, str) else None
        if x.get('state') == 'alive' and r is not None and r.get('tunnel') == tid and r.get('state') != 'alive':
            bad.append('server:' + name)  # the line works, its server is called paused / dead
        c = _d(x.get('servers'))
        if c and (c['alive'] + c['dead'] + c['unchecked'] > c['n'] or (x.get('state') == 'alive' and r is not None and r.get('tunnel') == tid
                                                                      and r.get('why') != 'disabled' and c['alive'] < 1
                                                                      and _d(x.get('via')).get('follow') is not True)):
            bad.append('count:' + name)
    d24 = _d(s.get('stats24'))
    if d24.get('window') is not None and _d(d24.get('gaps')).get('longest_s', 0) > d24.get('down_s', 0):
        bad.append('gaps')
    return bad


LAMP_OF = {'dead': 'dead', 'paused': 'pause', 'checking': 'checking', 'wait_sites': 'checking', 'off': 'off', 'unchecked': 'unknown'}


def overlay(view, state):
    """a13-152 «единое ядро»: «Серверы и линии» edits the MODEL (ov_servers.view: what is switched on, the order, the draft's base), but what
    WORKS it takes from here only: the state of every server and line of the answer is the one of the served state `state`, so this page never
    says other than «Главная», the panel and Telegram. A state that is not fresh = nothing is called working (unknown). A server the state does
    not see on its tunnel yet (the seconds after a change) = checking, never green. Changes and returns `view`."""
    if not isinstance(view, dict) or not isinstance(view.get('servers'), list):
        return view
    s = _d(state)
    m = _d(s.get('meta'))
    fresh = m.get('fresh') is True
    view['core'] = {'fresh': fresh, 'seq': m.get('seq'), 'made_at': m.get('made_at'), 'age_s': m.get('age_s'), 'why': m.get('stale_reason'),
                    'stale_after_s': m.get('stale_after_s')}
    rows = {r['id']: r for r in _l(s.get('servers')) if isinstance(r, dict) and isinstance(r.get('id'), str)}
    for r in view['servers']:
        c = rows.get(r.get('id'))
        stands = 'carrier' if _l(r.get('carries')) else 'reserve' if _l(r.get('reserves')) else None
        if not fresh:
            r['state'] = 'off' if r.get('state') == 'off' else 'unknown'
        elif c is None:
            r['state'] = 'checking' if stands else r.get('state')
        elif stands and c.get('stands') is not True:
            r['state'] = 'checking'
        elif c.get('state') == 'alive':
            r['state'] = stands or 'alive'
        else:
            r['state'] = LAMP_OF.get(c.get('state'), 'unknown')
    lanes = {x['id']: x for x in _l(s.get('lanes')) if isinstance(x, dict) and isinstance(x.get('id'), str)}
    for ln in _l(view.get('lines')):
        if ln.get('role') == 'lane':
            x = _d(lanes.get(ln.get('line')))
            via = _d(x.get('via'))
        else:
            x = via = _d(_d(s.get('pair')).get('carrier'))
        ln['core'] = {'state': (x.get('state') or 'unchecked') if fresh else 'unchecked', 'why': x.get('why') if fresh else 'stale',
                      'tunnel': via.get('tunnel'), 'server': via.get('server'), 'follow': via.get('follow') is True,
                      'servers': x.get('servers') if isinstance(x.get('servers'), dict) else None}
    return view


def serve(state, now_up, boot, alive, mode=None, pid=None):
    """the rpc side: the written state + age_s and the freshness rule (age > STALE_TICKS ticks, the daemon not alive while the mode needs it,
    another boot) -> the state to answer; a stale one: headline nodata with the reason ONCE, the current lamps unknown (the page greys them),
    the history (stats24, journal) stays with its made_at («по состоянию на ЧЧ:ММ»)."""
    s = state if isinstance(state, dict) else None
    meta = _d(s.get('meta')) if s else {}
    reason = None
    age = None
    if s is None or not _num(meta.get('up')):
        reason = 'no-state'
    elif boot is not None and meta.get('boot') != boot:
        reason = 'boot'
    else:
        age = max(0, _r(now_up - meta['up'])) if _num(now_up) else None
        if meta.get('source') != 'rpc' and alive is False:
            # a13-137 F6 (review P2): a state the daemon wrote is never fresh without the daemon - whatever the mode (the mode off builds its
            # own state in state_rpc; this is the fallback when that build failed)
            reason = 'daemon'
        elif meta.get('source') != 'rpc' and _num(pid) and _num(_d(meta.get('daemon')).get('pid')) and meta['daemon']['pid'] != pid:
            reason = 'restart'  # a13-153: written by the PREVIOUS daemon
        elif age is not None and age > (meta.get('stale_after_s') if _num(meta.get('stale_after_s')) else stale_after_s()):
            reason = 'age'
    if s is None:
        s = {'meta': {'v': V, 'seq': None, 'boot': boot, 'made_at': None, 'up': None, 'daemon': {'alive': alive is True, 'pid_ok': False, 'pid': None},
                      'clock_synced': False, 'tick_s': TICK_S, 'stale_after_s': stale_after_s(), 'source': None},
             'headline': None, 'mode': {'now': 'unknown', 'raw': mode, 'switching': None, 'full_control': None},
             'internet': {'lan': 'unknown', 'wan': 'unknown', 'via': None, 'down_since': None}, 'protection': {'state': 'unknown'},
             'pair': None, 'lanes': [], 'servers': [], 'ovpn_hosts': None, 'ready': None, 'stats24': None, 'journal': None, 'news': None, 'detail': None}
        meta = s['meta']
    out = dict(s)
    out['meta'] = dict(meta, age_s=age, fresh=reason is None, stale_reason=reason)
    if isinstance(out['meta'].get('daemon'), dict):
        out['meta']['daemon'] = dict(out['meta']['daemon'], alive=alive is True if meta.get('source') != 'rpc' else False)
    if reason is not None:
        ru, en = STALE_TEXT[reason]
        if reason == 'age':
            ru, en = ru % (age or 0), en % (age or 0)
        out['headline'] = {'level': 'nodata', 'key': 'stale', 'code': None, 'numeric': None, 'text': 'Нет свежих данных: ' + ru,
                           'text_en': 'No fresh data: ' + en, 'icons': [], 'was': _d(s.get('headline')).get('key')}
        out['internet'] = dict(_d(s.get('internet')), lan='unknown', wan='unknown', via=None, down_since=None)
        if isinstance(s.get('stats24'), dict):  # a13-153: «no internet now» is no history - an old state never says it
            out['stats24'] = dict(s['stats24'], gaps=dict(_d(s['stats24'].get('gaps')), now_down_since=None))
        out['protection'] = dict(_d(s.get('protection')), state='unknown')
        # a13-152: ... and so does every line, tunnel and server: no reader (the page, a tile, Telegram) can paint an old state green
        out['lanes'] = [_quiet(x) for x in _l(s.get('lanes'))]
        out['servers'] = [_quiet(x) for x in _l(s.get('servers'))]
        if isinstance(s.get('pair'), dict):
            out['pair'] = dict(s['pair'], **{k: _quiet(s['pair'].get(k)) for k in ('carrier', 'reserve') if isinstance(s['pair'].get(k), dict)})
    return out


def _quiet(x):
    """a row of a state that is not fresh: its verdict is unknown now (was = the last one); switched off / empty are settings, they stay"""
    if not isinstance(x, dict) or x.get('state') in ('off', 'empty'):
        return x
    return dict(x, state='unchecked', why='stale', was=x.get('state'))
