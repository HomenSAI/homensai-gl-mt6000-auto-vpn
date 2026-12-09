# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Б part 1 (phase Ф4): the mode gate of the product setting and the OpenVPN members of the
controller (pure; the effects are in ov_main). Lua twin: lua/ov_mode.lua (shared cases ov_cases_b1.json).

Owner decisions (ARCHITECTURE §12 №8, §9 Ф4): the setting «Full VPN control» is OFF by default; it is enabled only by the
owner, together with the confirmation of the CURRENT warning text (WARNING_VERSION: a new text needs a new confirmation);
the module never enables itself. Turning the setting off while the mode runs hands everything back to GL (ov_main
restore 'setting-off') - the automatic return.
settings.json keys: 'full_control' (bool, default False), 'full_control_consent' (int: the warning version the owner
confirmed, default 0).

OpenVPN members (stage G kind 'ovpn', model['openvpn']): the controller probes them through the executor
(ov_ovrun.Tunnel.check), the plan routes a channel onto a device only when its last check was 'alive'
(alive_devs -> desired opts 'ovpn_dev'); a pair switch to an OpenVPN member whose reserve is not alive is refused
(switch_refused, VPN-OWN-131). ovpn_addr reads the ovoN IPv4 addresses (`ip -j -4 addr show`) for the conntrack cleanup
when the pair returns from OpenVPN to WG (desired opts 'ovpn_addr', ov_plan step 4)."""
import json
import re

import ov_codes

# a95 A-06 (docs/DECISIONS.md): the rename «Полное управление VPN» -> «Свой VPN» keeps the meaning of the consent - the version stays 1
# (a new version would make a running mode go back to GL at the next tick / boot: ov_main stale consent)
WARNING_VERSION = 1
WARNING = {
    'ru': '«Свой VPN»: пока режим включён, VPN этого роутера ведёт модуль HomenS.AI. Приложение GL, облако GL '
          'и страницы VPN в интерфейсе GL больше не управляют VPN (их изменения не применяются). Выключение режима '
          'возвращает всё под управление GL. IPv6 из сети в интернет в этом режиме блокируется.',
    'en': '«Own VPN»: while the mode is on, the VPN of this router is run by the HomenS.AI module. The GL app, the '
          'GL cloud and the VPN pages of the GL interface no longer control VPN (their changes are not applied). Turning '
          'the mode off hands everything back to GL. IPv6 from the network to the internet is blocked in this mode.'}
DEFAULTS = {'full_control': False, 'full_control_consent': 0}
OVO = re.compile(r'ovo[0-9]{1,2}\Z')


def C(key):
    return ov_codes.code(key)


def allowed(settings):
    """-> {'ok': bool, 'code': None | VPN-OWN-129 (setting off) | VPN-OWN-130 (warning not confirmed / an old version)}."""
    s = settings if isinstance(settings, dict) else {}
    if s.get('full_control') is not True:
        return {'ok': False, 'code': C('OWN-MODE-NOT-ALLOWED')}
    v = s.get('full_control_consent')
    if isinstance(v, bool) or not isinstance(v, int) or v != WARNING_VERSION:
        return {'ok': False, 'code': C('OWN-CONSENT-MISSING')}
    return {'ok': True, 'code': None}


def ovpn_members(model):
    """The OpenVPN entries used by the channels, in channel/member order (each once) -> [entry]."""
    ents = {e.get('id'): e for e in (model.get('openvpn') or []) if isinstance(e, dict) and e.get('kind') == 'ovpn'}
    out, seen = [], []
    for c in model.get('channels') or []:
        # a12-111 (d): + the reserve's OpenVPN member only while it is kept up (prov.up: instead of its WireGuard, after 568) - never beside
        r = c.get('reserve') if c.get('role') == 'pair' and isinstance(c.get('reserve'), dict) else {}
        up = [x for x in (r.get('up') if isinstance(r.get('up'), list) else []) if x in (r.get('members') or [])]
        for tid in list(c.get('members') or []) + up:
            if tid in ents and tid not in seen:
                seen.append(tid)
                out.append(ents[tid])
    return out


def is_ovpn(model, tid):
    return any(e.get('id') == tid and e.get('kind') == 'ovpn' for e in (model.get('openvpn') or []) if isinstance(e, dict))


def alive_devs(checks):
    """checks {tid: {'dev': ovoN|None, 'verdict': str}} -> {tid: dev} of the members whose last check was 'alive'."""
    out = {}
    for tid in sorted(checks or {}):
        x = checks[tid]
        if isinstance(x, dict) and x.get('verdict') == 'alive' and isinstance(x.get('dev'), str) and OVO.match(x['dev']):
            out[tid] = x['dev']
    return out


def switch_refused(model, tid, alive):
    """A pair switch to `tid`: None when allowed, VPN-OWN-131 when tid is an OpenVPN member without an alive device."""
    if is_ovpn(model, tid) and not (alive or {}).get(tid):
        return C('OWN-OVPN-RESERVE-NOT-ALIVE')
    return None


def ovpn_addr(text):
    """`ip -j -4 addr show` -> {ovoN: ['a.b.c.d/p']} (only ovoN devices with an IPv4 address); unreadable -> {}."""
    try:
        v = json.loads(text) if isinstance(text, str) and text else None
    except ValueError:
        return {}
    out = {}
    for x in v if isinstance(v, list) else []:
        if not isinstance(x, dict) or not isinstance(x.get('ifname'), str) or not OVO.match(x['ifname']):
            continue
        addrs = []
        for a in x.get('addr_info') or []:
            if isinstance(a, dict) and a.get('family') == 'inet' and isinstance(a.get('local'), str):
                p = a.get('prefixlen')
                p = p if isinstance(p, int) and not isinstance(p, bool) and 0 <= p <= 32 else 32
                addrs.append('%s/%d' % (a['local'], p))
        if addrs:
            out[x['ifname']] = addrs
    return out


# A81-10 (Fable review of -81) + the open item «own_vpn_owns_tunnels on a damaged mode.json»: WHO OWNS THE TUNNELS. One truth table,
# answered alike by this function, its Lua twin (lua/ov_mode.owner), the init script and the watchdog (ov_owner(), the same shell text
# in both), and the Auto side (auto_control.own_vpn_state / agent.own_vpn_owns_tunnels, control_request.own_vpn_state / monitor.lua).
#   mode.json                                  | a takeover mark exists | answer
#   missing                                    | no                     | 'off'        (never enabled: GL owns)
#   missing                                    | yes                    | 'unknown'    (VPN-OWN-227: the module's side - kill switch stays)
#   {"mode": off|on|enabling|restoring}        | any                    | that mode    (an explicit 'off' wins: GL owns)
#   damaged / empty / not an object / other    | any                    | 'unknown'    (VPN-OWN-147)
# Takeover marks = independent flash evidence that GL was switched off by the module and not yet given back (the conf dir):
#   gl-backup.json, gl-backup.2.json (A81-08: the copies exist from before the first change until the return to GL is complete) and
#   gl-neutral/99-vpn-client-tunnel-switch, gl-neutral/network-rules (GL's hotplug / network rules parked by the hand-off, put back by
#   the return). The kernel objects are no evidence here: at S19 (the init) they do not exist yet.
# Only 'off' means «GL owns»; anything else = the module's side (its kill switch stays, Auto is refused, the return to GL is offered).
OWNER_MODES = ('off', 'on', 'enabling', 'restoring')
TAKEOVER_MARKS = ('gl-backup.json', 'gl-backup.2.json', 'gl-neutral/99-vpn-client-tunnel-switch', 'gl-neutral/network-rules')


def takeover_marks(conf):
    """-> the takeover marks present in the conf dir (A81-10), in TAKEOVER_MARKS order."""
    import os
    return [m for m in TAKEOVER_MARKS if os.path.exists(os.path.join(conf, m))]


def owner(m, marks):
    """A81-10: m = the read mode file (None = missing, False = damaged, else the decoded value); marks = a callable -> the takeover
    marks (asked only for a missing file) -> 'off' | 'on' | 'enabling' | 'restoring' | 'unknown' (the table above)."""
    if m is None:
        return 'unknown' if marks() else 'off'
    v = m.get('mode') if isinstance(m, dict) else None
    return v if v in OWNER_MODES else 'unknown'
