# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 item 31: the P0 scenarios of the Nano matrix (private/fix-a1270/failover111/matrix-merged.json: 183 scenarios,
P0 104 - glm53 + dsflash, merged) as NAMED stateful runs of ov_stateful111. The matrix's P0 list is frozen into failover111_p0.json next
to this file (id, title, events) so the gate needs nothing outside the repository; convert() turns its event words into the harness's
events (time(+N) moves the clock; words the harness has no world for - lanes, boot (the power cut already boots), wan_cold, late_tick,
ovpn_pace - are skipped and counted). The world of every scenario = the owner's defaults (bridge on, the reserve as a bridge on, Proton
Free = one connection), the main provider w1..w3 + 2 OpenVPN hosts, the reserve p1..p2 + 1 OpenVPN host; the scenario's events start at 60 s
(the steady state) and the run goes on 900 s after its last event (the way back included). Every invariant of ov_stateful111 is judged.
The expected texts of the matrix are prose for the reviewer; the judge is the invariants (G10-G24)."""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
P0 = HERE / 'failover111_p0.json'
SKIP = ('boot', 'wan_cold', 'late_tick', 'ovpn_pace', 'lane_on', 'lane_reserve', 'lane_character', 'owner_add', 'owner_disable', 'wan_up')


def _args(e):
    m = re.match(r'\s*([a-z_0-9]+)\s*(?:\((.*)\))?\s*\Z', e)
    if not m:
        return None, []
    return m.group(1), [x.strip().lower() for x in (m.group(2) or '').split(',') if x.strip()]


def _idx(tok):
    m = re.search(r'([0-9]+)\Z', tok or '')
    return int(m.group(1)) if m else 1


def convert(sc):
    """-> (harness spec, skipped words)."""
    t, evs, skipped = 60, [], []
    words = list(sc.get('events') or [])
    for i, e in enumerate(words):
        k, a = _args(e)
        prov = 'nord' if (a and a[0] in ('nord', 'nordvpn')) else ('proton' if a and a[0] == 'proton' else 'nord')
        if k == 'time':
            n = re.search(r'([0-9]+)', a[0] if a else '')
            t += int(n.group(1)) if n else 1
            continue
        if k is None or k in SKIP:
            skipped.append(e)
            continue
        if k in ('provider_dead', 'provider_alive', 'ovpn_accept'):
            evs.append([t, k, prov])
        elif k in ('proto_dead', 'proto_alive'):
            evs.append([t, k, [prov, 'ovpn' if 'ovpn' in a else 'wg']])
        elif k in ('srv_dead', 'srv_alive', 'test_answer'):
            last = a[-1] if a else ''
            if any(x.startswith(('v', 'o', 'q', 'host')) for x in a[1:]) and not last.startswith(('w', 'p', 's', 't')):
                evs.append([t, 'host_dead' if k == 'srv_dead' else 'host_alive', [prov, _idx(last)]])
            elif last == 'all':
                skipped.append(e)
            else:
                evs.append([t, 'srv_alive' if k == 'test_answer' else k, [prov, _idx(last)]])
        elif k in ('ovpn_refuse', 'account_pause'):
            if 'session_limit' in a:
                evs.append([t, 'proton_session_taken', None])
            else:
                evs.append([t, 'ovpn_refuse', prov])
        elif k == 'wan_down':
            dur = 60
            for j in range(i + 1, len(words)):
                k2, a2 = _args(words[j])
                if k2 == 'wan_up':
                    break
                if k2 == 'time':
                    n = re.search(r'([0-9]+)', a2[0] if a2 else '')
                    dur = (dur if j > i + 1 else 0) + (int(n.group(1)) if n else 1)
            evs.append([t, 'wan_down', max(5, dur)])
        elif k == 'owner_failover':
            evs.append([t, k, 'off' if 'off' in a else 'on'])
        elif k == 'provider_bridge':
            evs.append([t, k, 'off' if 'off' in a else 'on'])
        elif k == 'hold_country':
            cc = next((x for x in a if re.match(r'[a-z]{2}\Z', x) and x not in ('on',)), 'de')
            evs.append([t, k, 'off' if 'off' in a else cc])
        elif k == 'owner_remove':
            evs.append([t, k, [prov, _idx(a[-1] if a else 'w2')]])
        elif k == 'owner_plan':
            evs.append([t, k, 2 if 'plus' in a else 1])
        elif k in ('power_cut', 'reserve_down', 'reserve_up', 'proton_session_taken', 'proton_session_free', 'owner_reserve_remove',
                   'bridge_on', 'bridge_off'):
            evs.append([t, k, None])
        elif k == 'manual':
            evs.append([t, k, 'reserve' if 'reserve' in a or 'proton' in a else 'primary'])
        else:
            skipped.append(e)
        t += 1
    return ({'seed': sc['id'], 'n': 3, 'm': 2, 'r': 2, 'q': 1, 'ticks': t + 600, 'bridge': 'on', 'provider_bridge': 1, 'events': evs},
            skipped)


def scenarios():
    return json.loads(P0.read_text(encoding='utf-8'))
