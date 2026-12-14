# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 (owner 30.11 ~19:05, BACKLOG-110 item 27): the ESTIMATE of the time without internet at a failure of the pair
for each position of the bridge switch (pure; it only reads, never decides). Lua twin: lua/ov_estim.lua (shared cases
tests/test_ov_estim111.py + tests/ov_driver_estim111.lua). The status exports it as 'bridge_est'; the page shows it right at the bridge
switch («Настройки › Свой VPN › Режим и мост», the window «Свой VPN», the first-run wizard) with the popup «Как считается».

The numbers come from MEASUREMENTS, never from a guess:
  * a step the router measured itself (the transition statistics VPN-OWN-203, ov_trans: the last KEEP records) is used once at least MIN_N
    records of that kind exist - its 95th percentile (nearest rank; «95 % of the transitions were not longer»);
  * otherwise the measured default DEF (the mark «оценка по замерам 26–30.11» on the page):
      br  10 s  the dark time from the verdict to the bridge (stand -80, 26.11: 11 bridges, the LAN worked again after 3.1-10.0 s,
                median 6.6 s)
      wg  13 s  one WireGuard server of a strict walk (stand -80, 26.11: server change ×16+, the LAN again after 3.1-12.9 s; a silent
                server ~12 s)
      ov  26 s  one OpenVPN host attempt (stand -80, 26.11: host change ×9, the LAN again after 9.7-25.2 s, median 18.5 s; NordVPN pace
                experiment 30.11: a login itself takes 0.2-2 s)
  * the account's login rules are the ones the module runs with (ov_ovpn.cfg_now: login_gap, login_pace per login_window; a rule switched
    off on the page «Остановки» does not wait). The NordVPN pace experiment 30.11 (45 logins): one login per 60 s and slower - no refusal,
    one per 30 s - the 6th login within 2.5 min refused; so the walk never goes faster than these rules.

FORMULA (seconds; the worst case of ONE failure of the pair: every server of the failed protocol tried once, then the other one):
  bridge OFF («режим максимальной защиты (строгий перебор)»): off_s = ov_s + wg_s
      ov_s = t[H-1] + ov  with the login starts t[0] = sgap, t[k] = max(t[k-1] + max(gap, ov + sgap), t[k-P] + window (k >= P))  (H = the
             enabled OpenVPN hosts of the pair's OpenVPN members; gap / P / sgap only while their rule is in force; H = 0 -> 0).
             a12-111 sessgap (owner 01.12): sgap = ovpn_session_gap - every login waits sgap s after the exit of the account's last
             session (the failed carrier's at 0, each failed attempt's at its end); 0 (the default) = the formula of before
      wg_s = W * wg  (W = the usable, enabled WireGuard servers of the pair's WireGuard members)
  bridge ON: on_s = br (the internet goes through the live member of the other protocol while the failed one is walked), plus the outage
      guard: never more than `outage` s without internet while a live server exists (settings outage_max as the module runs with it; 0 = off;
      absent = None: no guard in this build, the page says nothing of it).
  hold = the failed-host hold of OpenVPN the module runs with (ov_ovpn soft_backoff, its first step): it delays only the NEXT try of the same
      host, never one walk (each host is tried once) - shown in the popup, not added.
  Owner 30.11 ~22:15: the OpenVPN timing values are the owner's settings - nothing here hardcodes a pace, a gap, a hold or a guard; every
      one is read from the settings the module runs with at every status read.
      Without a member of the other protocol (possible = False) the bridge has nothing to go to: on_s = off_s.

API: estimate(model, settings, summary) -> {'v', 'bridge', 'possible', 'hosts', 'wg', 'gap', 'pace', 'window', 'sgap', 'hold', 'outage', 'min_n',
     'step': {'br'|'wg'|'ov': {'s', 'src' 'live'|'measured', 'n' (live records), 'med_ds', 'p95_ds' (live only, tenths of a second)}},
     'ov_s', 'wg_s', 'off_s', 'on_s'}   counts(model) -> (H, W)   pct(values, p) -> the nearest-rank percentile   steps(summary)"""
import ov_ovpn
import ov_ovprof
import ov_stops as S

V = 1
MIN_N = 5  # live records of a kind before the router's own statistics replace the measured default
DEF = {'br': 10, 'wg': 13, 'ov': 26}  # s, the measured defaults (see the header)
HOSTS_MAX = 1000  # the walk schedule is computed for at most this many hosts (a copy is far smaller)
INT_MAX = 2147483647


def _int(v):
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def pct(values, p):
    """The nearest-rank percentile p (1..100) of whole numbers -> a whole number (None for no values)."""
    xs = sorted(values)
    if not xs:
        return None
    k = (p * len(xs) + 99) // 100  # ceil(p / 100 * n)
    return xs[max(1, k) - 1]


def counts(model):
    """-> (H, W): the enabled OpenVPN hosts (walk list) of the pair's OpenVPN members and the usable, enabled WireGuard servers of its
    WireGuard members (each id once)."""
    m = model if isinstance(model, dict) else {}
    pair = [c for c in m.get('channels') or [] if isinstance(c, dict) and c.get('role') == 'pair']
    members = []
    for c in pair:
        for x in c.get('members') or []:
            if isinstance(x, str) and x not in members:
                members.append(x)
    ents = {e['id']: e for e in m.get('openvpn') or [] if isinstance(e, dict) and e.get('kind') == 'ovpn' and isinstance(e.get('id'), str)}
    tuns = {t['id']: t for t in m.get('tunnels') or [] if isinstance(t, dict) and isinstance(t.get('id'), str)}
    srv = {s['id']: s for s in m.get('servers') or [] if isinstance(s, dict) and isinstance(s.get('id'), str)}
    hosts, wg = set(), set()
    for mid in members:
        if mid in ents:
            for h in ents[mid].get('servers') or []:
                if isinstance(h, dict) and isinstance(h.get('id'), str) and ov_ovprof.on(h):
                    hosts.add(h['id'])
        elif mid in tuns:
            for sid in tuns[mid].get('servers') or []:
                s = srv.get(sid) if isinstance(sid, str) else None
                if s is not None and s.get('usable') is not False and ov_ovprof.on(s):
                    wg.add(sid)
    return len(hosts), len(wg)


def _rec_ds(r, kind):
    """One summary record -> its step in tenths of a second for `kind` ('br' | 'wg' | 'ov'), or None (not a record of that step)."""
    if not isinstance(r, dict):
        return None
    ds = _int(r.get('ds'))
    if ds is None or ds < 0:
        return None
    if kind == 'br':
        return ds if r.get('k') == 'bridge-start' else None
    if r.get('k') != 'server-change':
        return None
    if kind == 'wg' and r.get('tp') == 'wg':
        n = _int(r.get('nw')) or _int(r.get('n')) or 1
        return ds // max(1, n)  # a walk of n WireGuard servers: its time per server (no login pace on WireGuard)
    if kind == 'ov' and r.get('tp') == 'ovpn':
        n = _int(r.get('no')) or _int(r.get('n')) or 1
        return ds if n == 1 else None  # one host attempt only: a longer walk holds the login gaps the formula adds itself
    return None


def steps(summary):
    """The three steps from the router's statistics (ov_trans summary) or the measured defaults."""
    rec = summary.get('recent') if isinstance(summary, dict) and isinstance(summary.get('recent'), list) else []
    out = {}
    for kind in ('br', 'wg', 'ov'):
        xs = [x for x in (_rec_ds(r, kind) for r in rec) if x is not None]
        if len(xs) >= MIN_N:
            p95 = pct(xs, 95)
            out[kind] = {'s': max(1, (p95 + 9) // 10), 'src': 'live', 'n': len(xs), 'med_ds': pct(xs, 50), 'p95_ds': p95}
        else:
            out[kind] = {'s': DEF[kind], 'src': 'measured', 'n': len(xs)}
    return out


def ov_walk(h, step, gap, pace, window, sgap=0):
    """The seconds of a strict walk of h OpenVPN hosts: the greedy login starts under the gap, the pace and (a12-111 sessgap) the pause sgap
    after the exit of the previous session + the last attempt."""
    if h <= 0:
        return 0
    t = []
    for k in range(min(h, HOSTS_MAX)):
        if k == 0:
            x = sgap
        else:
            x = t[k - 1] + max(gap, step + sgap)
            if pace > 0 and k >= pace:
                x = max(x, t[k - pace] + window)
        t.append(x)
    return min(t[-1] + step, INT_MAX)


def estimate(model, settings, summary):
    st = settings if isinstance(settings, dict) else {}
    oc = ov_ovpn.cfg_now(st.get('ovpn'))
    gap = oc['login_gap'] if S.active('ovpn_login_gap', st) else 0
    pace = oc['login_pace'] if S.active('ovpn_login_pace', st) else 0
    window = oc['login_window']
    sgap = oc['session_gap'] if S.active('ovpn_session_gap', st) else 0  # a12-111 sessgap
    out_v = _int(st.get('outage_max'))
    outage = out_v if out_v is not None and out_v >= 0 else None  # BACKLOG-110 item 26: only the setting the module has
    sb = oc.get('soft_backoff')
    hold = _int(sb[0]) if isinstance(sb, list) and sb else None
    h, w = counts(model)
    sp = steps(summary)
    ov_s = ov_walk(h, sp['ov']['s'], gap, pace, window, sgap)
    wg_s = min(w * sp['wg']['s'], INT_MAX)
    off_s = min(ov_s + wg_s, INT_MAX)
    possible = h > 0 and w > 0
    bridge = 'off' if st.get('bridge') == 'off' else 'on'
    on_s = sp['br']['s'] if possible else off_s
    # a13-137 F11/F12 (owner 13.12, review N-4): with the bridge off and online_strict 0 (the default) the LAN moves at once onto the
    # pair member with a fresh site «yes» (ov_ctl.online_now: the bridge rules) - the time without internet is the bridge's, not the walk's;
    # online_strict 1 (or the golden rule off: no walk behind) keeps the strict walk. online = what the bridge OFF position does (the page
    # shows it for the wizard's box too); now_s = the estimate of the position in force
    strict = 1 if _int(st.get('online_strict')) == 1 else 0
    online = strict == 0 and st.get('server_first') != 'off' and possible
    return {'v': V, 'bridge': bridge, 'possible': possible, 'hosts': h, 'wg': w,
            'gap': gap, 'pace': pace, 'window': window, 'sgap': sgap, 'hold': hold, 'outage': outage, 'min_n': MIN_N, 'step': sp,
            'ov_s': ov_s, 'wg_s': wg_s, 'off_s': off_s, 'on_s': on_s, 'strict': strict, 'online': online,
            'now_s': off_s if bridge == 'off' and not online else on_s}
