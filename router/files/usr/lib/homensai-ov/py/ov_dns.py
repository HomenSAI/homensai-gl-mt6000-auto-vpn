# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Ф2: the module's own DNS instance (K12, lesson C-2, wish N2). Pure; Lua twin: lua/ov_dns.lua.

GL's dnsmasq sends the LAN's queries upstream through the router's WAN (a DNS leak while our tunnels carry the traffic) and
GL restarted every dnsmasq on each switch (lesson 1.2). The module therefore runs ONE own dnsmasq instance:
- upstream servers ONLY through the pair tunnels (`server=<ip>@ovw1`, `server=<ip>@ovw2`, never a lane - C-2); with
  `all-servers` every query goes to both tunnels and the first answer wins, so a dead carrier or a pair switch costs no
  DNS answer and the instance is never restarted or reloaded on a switch (the server list names BOTH tunnels);
- a13-129: the upstream lines live in the configuration (dnsmasq reads it while still root; a servers-file line is read after
  the drop to nobody and cannot bind to the tunnel device): a changed TUNNEL SET (a new device name, e.g. an OpenVPN pair
  member's make-before-break) is one restart (dns_ensure waits until the old instance left its port); the lane domains and
  the DoH canary stay in the servers-file: their change is a SIGHUP;
- the kill switch redirects every LAN DNS query (any address, udp/tcp 53) to this instance (ov_plan.nft_text dns=port):
  a client resolver cannot bypass the tunnels; when the instance is down the queries are refused (fail closed).
servers(model, defaults) -> [ip]   the identities' DNS of the pair members (import), else the user setting
servers_text(model, defaults) -> text of the servers-file
conf_text(port, servers_path) -> the instance configuration (static)"""
import ov_import

LAN = ov_import.LAN


def _by_id(items, i):
    for x in items:
        if x.get('id') == i:
            return x
    return None


def _pair_ids(channel):
    members = channel.get('members') or []
    active = channel.get('active')
    return [*members, active] if isinstance(active, str) and active not in members else members


def pair_devs(model, ovdev=None):
    """The devices the module DNS asks through: the WG pair members, and (a12-72e Ф6) the LIVE device of every OpenVPN pair
    member (ovdev {tid: ovoN} = ov_mode.alive_devs: a pair carried by OpenVPN after all its WG servers died keeps DNS; the
    name of the device changes with every make-before-break, so the servers-file changes and dnsmasq rebinds by SIGHUP)."""
    out = []
    ov = ovdev if isinstance(ovdev, dict) else {}
    for c in model.get('channels', []):
        if c.get('role') != 'pair':
            continue
        for tid in _pair_ids(c):
            t = _by_id(model.get('tunnels', []), tid)
            if t and t['dev'] not in out:
                out.append(t['dev'])
            elif t is None and isinstance(ov.get(tid), str) and ov[tid] not in out:
                out.append(ov[tid])
    return out


def servers(model, defaults):
    out, bare = [], False
    for c in model.get('channels', []):
        if c.get('role') != 'pair':
            continue
        for tid in _pair_ids(c):
            t = _by_id(model.get('tunnels', []), tid)
            s = _by_id(model.get('servers', []), t['active']) if t else None
            i = _by_id(model.get('identities', []), s['identity']) if s else None
            for ip in (i.get('dns') if i and isinstance(i.get('dns'), list) else []):
                if ov_import.ipv4(ip) and ip not in out:
                    out.append(ip)
            # a13-153: the reserve provider carries and brings no resolver of its own - the main provider's private one does not answer there
            if tid == c.get('active') and tid not in (c.get('members') or []) and not [x for x in (i or {}).get('dns') or [] if ov_import.ipv4(x)]:
                bare = True
    if bare:
        out += [ip for ip in (defaults if isinstance(defaults, list) else []) if ov_import.ipv4(ip) and ip not in out]
    if not out:
        out = [ip for ip in (defaults if isinstance(defaults, list) else []) if ov_import.ipv4(ip)]
    return out


CANARY = 'use-application-dns.net'  # Firefox: NXDOMAIN here = do not switch DoH on by itself (W7)


def servers_text(model, defaults, lane_domains=None, lane_port=None, ovdev=None):
    """Ф3: lane_domains (every domain of every lane the lane resolver answers) go to the lane resolver on 127.0.0.1#port
    (a domain change = this file + SIGHUP, never a restart); with lanes the DoH canary is answered NXDOMAIN."""
    lines = ['server=%s@%s' % (ip, dev) for dev in pair_devs(model, ovdev) for ip in servers(model, defaults)]
    doms = sorted(d for d in (lane_domains or []) if isinstance(d, str))
    if doms and isinstance(lane_port, int) and not isinstance(lane_port, bool):
        lines += ['server=/%s/127.0.0.1#%d' % (d, lane_port) for d in doms]
        lines.append('server=/%s/' % CANARY)
    return '\n'.join(lines) + '\n' if lines else ''


LOCALHOST = 'address=/localhost/127.0.0.1\naddress=/localhost/::1\n'  # a12-111 rc4: localhost answered locally (see conf_text)


def split_upstream(text):
    """a13-129: servers_text -> ([the upstream lines `server=<ip>@<dev>`], the rest = the servers-file text). The upstream lines go into
    the configuration (conf_text upstream), the lane domains and the canary stay in the servers-file (SIGHUP)."""
    up, rest = [], []
    for ln in (text or '').split('\n'):
        if not ln:
            continue
        (up if ln.startswith('server=') and not ln.startswith('server=/') and '@' in ln else rest).append(ln)
    return up, ('\n'.join(rest) + '\n' if rest else '')


def conf_text(port, servers_path, carry=None, upstream=None):
    """a12-107: carry = the other LAN-side networks carried like br-lan - the instance answers on them too (their DNS is redirected to it;
    bind-dynamic takes an interface that comes up later).
    a13-129: upstream = the `server=<ip>@<dev>` lines (split_upstream) - in the configuration, never in the servers-file."""
    ifs = ''.join('\ninterface=%s' % x for x in (carry or []) if isinstance(x, str))
    # a12-111 rc4 (DNS watchdog, owner 02.12): «localhost» is answered here (127.0.0.1 / ::1, RFC 6761), never asked upstream through the
    # tunnels - the same answer the LAN got before (stand: from upstream, TTL 10800), now local; the watchdog asks it (ov_dnswd.OWN_MARK)
    # a13-129 (MT6000 06.12 LAN-client DNS check): dnsmasq drops root (to nobody, no capabilities) and THEN reads the servers-file (also
    # on SIGHUP); a `server=<ip>@<dev>` read there cannot bind its socket to the tunnel device (SO_BINDTODEVICE needs CAP_NET_RAW) - the
    # queries it could not send came back REFUSED «EDE: network error» (LAN: every TXT, every uncached DNS over TCP). The configuration is
    # read while still root (proven on the router: upstream lines here answer TXT / TCP as nobody, through the tunnels only). So the
    # upstream lines live here: a changed tunnel set = a changed configuration = one restart (dns_ensure); the instance never runs as
    # root (Nano a129 X1: a LAN-facing resolver as root was the first fix, withdrawn).
    up = ''.join('%s\n' % x for x in (upstream or []) if isinstance(x, str) and x.startswith('server=') and '@' in x)
    return ('# homensai-ov module DNS (Ф2, K12): upstreams only through the pair tunnels, never a lane\n'
            'port=%d\ninterface=%s%s\nbind-dynamic\nno-resolv\nno-hosts\nno-poll\nall-servers\ncache-size=1000\n'
            '%s%sservers-file=%s\n' % (int(port), LAN, ifs, LOCALHOST, up, servers_path))
