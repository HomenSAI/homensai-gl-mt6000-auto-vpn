# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module: desired state -> EXACT command plan (argv lists; nothing is executed here). Lua twin: lua/ov_plan.lua.

build(desired, observed) -> {'code', 'steps', 'texts'}
  desired:  ov_model.desired(model).
  observed: what we applied last (recorded by the journal; checked against the kernel by the executor - stage 2):
            {'links': [{dev, identity, address, mtu}], 'peers': [{dev, server, pub, host, port, keepalive, psk, allowed}],
             'routes': [{table, dev}], 'blackholes': [table], 'rules': [{prio, table, iif | mark+mask}], 'nft': text|None}
  step:     {'n', 'phase', 'kind': 'cmd', 'argv', 'stdin'?: reference, 'undo': {'argv', 'stdin'?} | None}
            or {'n', 'phase', 'kind': 'wait', 'wait': 'handshake', 'dev', 'peer', 'seconds', 'required'}: a required wait
            (the carrier of a channel) that times out fails the step -> rollback; a hot reserve's wait is recorded only.
  texts:    the non-secret stdin texts by reference ('nft:union', 'nft:final', 'nft:old'); secret references ('key:i1',
            'psk:s3') are resolved by the executor from import secrets and NEVER appear in argv (check_secrets).

Order = make-before-break and never a leak window (lessons 1.2, 2):
  1 killswitch  nft (one atomic `nft -f`): LAN forward only to the tunnels of desired+observed (configuration, not «up now»)
  2 links       new interfaces (ip link add type wireguard; key via stdin; address; mtu up); new address in place
  3 peers       new peer WITHOUT allowed-ips -> (identity change: private key now) -> wait for its handshake -> move
                allowed-ips 0.0.0.0/0 (one command). Same identity = make-before-break with no break; another identity =
                a break of one handshake (the old sessions die with the old key; a second interface is a Ф2 option)
  4 routes      per channel table: blackhole first, then `ip route replace default dev` (ONE command per change)
  5 rules       ip rule add (lanes by mark first, then the pair by iif br-lan)
  6 cleanup     old rules, old peers, old addresses, old routes, old links - only after the traffic moved
  7 killswitch  nft with exactly the desired tunnels
Full teardown (desired empty): the nft table goes FIRST (the tables still end in a blackhole, so no leak), then rules,
routes, links. No ifdown/ifup, no firewall reload, no dnsmasq restart, no conntrack flush (lessons 1.2, 5/H1).

gl_backup / gl_off_steps / gl_restore_steps: hand-off to and from GL with GL's own settings only (auto flag of its clients,
the vpn-client init links; a12-72e: GL's route policy by its own switch route_policy.global.enabled + rtp2.sh, the marker
vpn-client-booted); restore = GL first, then ours is removed. gl_taken / gl_drift / gl_heal_steps / gl_take_state / gl_diff: a12-72e
takeover (VPN-OWN-156), the healer (157), the observer, the check «GL before == after» (158)."""
import json
import re

import ov_codes
import ov_import
import ov_kernel
import ov_lanes
import ov_stops as S

LINK = re.compile(r'[SK][0-9]{2}vpn-client\Z')

NFT_TABLE = 'homensai_ov'
# stage A (T2/R2): TWO thresholds - the traffic moves on the first handshake within the fast window HANDSHAKE_WAIT; the
# «server dead» verdict (block) needs >= DEAD_WAIT s without a handshake (3 initiations at 0, ~5.2, ~10.5 s): the wait
# step carries both, the controller adds up the silent seconds of a server (ov_ctl.after 'silent')
HANDSHAKE_WAIT = S.val('handshake_wait')
DEAD_WAIT = S.val('dead_wait')
KEEPALIVE_PROOF = 25  # stage A (T1): a new peer without allowed-ips starts its handshake only through keepalive 0 -> k
RT_PROTO = '199'  # stage A (lesson №13, keen-pbr): our routes carry `proto 199`; a foreign route in our table = error
MARK_MASK = '0x00ff0000'
# a12-72e FIX (stage V 24.11 08:45 / 08:53, «Вернуть управление GL» rolled back twice): 30 s for EVERY client that was up was shorter
# than one attempt of GL's own WireGuard client (GL's wgclient is «up» only after its handshake; its connect watcher waits 30 s before
# tunnel-switch.sh tries the next server, 15 s each): OpenVPN came up in 3 s, wgclient1/2 not in 30 s -> VPN-OWN-038 -> 139. Now: every
# client up = ready at once; after GL_ROUTE_ALL s ONE client up that was up at the copy = ready (GL has a working VPN tunnel; the late ones
# are reported, VPN-OWN-162, and GL's own failover - its hotplug is put back right after the wait - keeps bringing them up); nothing up
# by GL_ROUTE_WAIT s = the wait fails, the return rolls back to the own VPN (VPN-OWN-038 -> 139, the LAN never left our tunnels)
GL_ROUTE_WAIT = S.val('restore_rollback')
GL_ROUTE_ALL = S.val('gl_route_all')
BLACKHOLE_METRIC = '65535'
LANE_KEEP_MASK = '0xff00ffff'


def C(key):
    return ov_codes.code(key)


def _q(name):
    return '"' + name + '"'


def _ext(peers, links):
    """Stage A: what the kill switch text needs from the tunnels - candidate endpoints for the handshake counters (T3,
    IPv4 hosts only) and tunnel addresses with the devices that own them for the anti-spoof drop (R9 / №12)."""
    hosts, spoof = [], {}
    for p in peers or []:
        h = p.get('host')
        if ov_import.ipv4(h) is not None and isinstance(p.get('port'), int) and [h, p['port']] not in hosts:
            hosts.append([h, p['port']])
    for l in links or []:
        for a in l.get('address') or []:
            ip = a.split('/')[0]
            if ov_import.ipv4(ip) is not None:
                devs = spoof.setdefault(ip, [])
                if l['dev'] not in devs:
                    devs.append(l['dev'])
    return {'hosts': sorted(hosts), 'spoof': [[ip, sorted(spoof[ip])] for ip in sorted(spoof)]}


def nft_text(owned, lanes, local=None, dns=None, ext=None, direct=None, deny=False, noct=False, carry=None):
    """One nft transaction. `add` keeps existing sets (a lane set is never emptied by a re-apply - lesson 3), the chains are
    flushed and rewritten inside the same transaction (atomic).
    Ф2: local = LAN-side devices the LAN may reach directly (user setting, rule commented "hv_ov_local", default none);
    dns = port of the module DNS instance: every DNS query from the LAN (to ANY address, IPv4 and IPv6) is redirected to it,
    so no client resolver can bypass the tunnels (N2); the instance itself sends only through the pair tunnels (K12).
    The dstnat chain always exists (flushed), so switching the redirect off removes its rules in the same transaction.
    Stage A: ext = _ext(...): chain `raw` (prerouting -300, before conntrack) with the anti-spoof drop (CVE-2019-14899:
    a packet to a tunnel address that did not come through a tunnel owning it and not from a local source) and per
    candidate endpoint the inbound UDP counters by length (72 = cookie, 100 = response, other); the lane mark rules
    first check that no other mark is in the lane mask (pbr guard, №14); a TCP SYN into our tunnels gets its MSS
    clamped to the route MTU (R10).
    A81-02 (owner 26.11 «защищать все сети»): every network of the router is protected, not only br-lan: hv_ov_out drops a forwarded
    packet of ANY source whose output is not one of our tunnels, br-lan, a LAN-side device the owner allowed (local) or a network the
    owner left to GL (direct); the guest network, the clients of the router's own VPN server and any other LAN-side zone therefore never
    reach the WAN outside the VPN (blocked: only br-lan is routed into the tunnels). direct = devices the owner set to «напрямую»: they
    are exempt from hv_ov_out, the IPv6 drop and the DNS deny (GL's firewall decides for them, as without the module).
    a12-83 R82-02: deny = the IPv4 DNS deny also without the module DNS (the hold until GL's VPN: GL's dnsmasq would answer through the WAN).
    a12-86 (Nano n85dnsct X1): noct = this firmware's nft refuses the conntrack match of the original-port deny (ov_exec.detect_ct): the
    hv_ov_dns53o / hv_ov_dns6o rules are left out, the post-NAT denies (53, 853 in the guard, 3053) stay - the mode is never refused for it.
    a12-107 (stand -106, 29.11: the guest Wi-Fi had no internet): carry = the other LAN-side networks routed into the tunnels like br-lan
    (ov_model.net_plan): each gets its accept into our tunnels (comment hv_ov_carry - the iptables part reads it), a place among the allowed
    exits of hv_ov_out (the answers from the tunnels), the lane marks and the DNS redirect to the module DNS; the IPv6 drop and the DNS
    deny cover it as before. Anything else from such a network (the WAN) is still dropped by hv_ov_out: the kill switch covers it."""
    ext = ext if isinstance(ext, dict) else {}
    carry = [x for x in (carry or []) if isinstance(x, str)]
    direct = [x for x in (direct or []) if isinstance(x, str)]
    exempt = ('iifname != { %s } ' % ', '.join(_q(d) for d in direct)) if direct else ''
    # a12-83 R82-08: the IPv6 drop leaves a «direct» network alone both ways - its own packets (iifname) and the answers to it (oifname):
    # GL decides for it as without the module (before, the answers from the WAN were dropped: IPv6 broken one way)
    exempt6 = (exempt + 'oifname != { %s } ' % ', '.join(_q(d) for d in direct)) if direct else ''
    t = 'inet ' + NFT_TABLE
    lines = ['add table ' + t]
    for l in lanes:
        lines.append('add set %s lane_%s { type ipv4_addr; flags timeout; }' % (t, l['set']))
        lines.append('add set %s lane_%s_n { type ipv4_addr; flags interval; }' % (t, l['set']))  # Ф3: list networks
    sports = [l for l in lanes if l.get('sport')]
    lines.append('add chain %s forward { type filter hook forward priority -5; policy accept; }' % t)
    lines.append('add chain %s prerouting { type filter hook prerouting priority -150; policy accept; }' % t)
    lines.append('add chain %s postrouting { type nat hook postrouting priority 100; policy accept; }' % t)
    lines.append('add chain %s dstnat { type nat hook prerouting priority -100; policy accept; }' % t)
    # Ф3: the lane resolver's own upstream queries (router output) - marked into the lane, never the WAN. Nano F3 p4-X1:
    # the chains always exist (and are flushed), so a configuration without lanes removes their rules in the same way
    lines.append('add chain %s output { type route hook output priority -150; policy accept; }' % t)
    # Ф3 kernel-lab finding: at the OUTPUT hook every chain sees the device chosen BEFORE the route chain re-routed the
    # marked query (state->out is fixed when the hook starts) - the leak check must sit at POSTROUTING
    lines.append('add chain %s outfilter { type filter hook postrouting priority 0; policy accept; }' % t)
    lines.append('add chain %s raw { type filter hook prerouting priority -300; policy accept; }' % t)
    # A81-01: the deny UNDER the DNS redirect. A query the redirect took arrives here on the module port; one that still has port 53 at
    # the router's input went past the redirect (the iptables jump flushed by a firewall reload of GL, IPv6 under the iptables backend,
    # any network but br-lan) and would be answered by GL's dnsmasq through the WAN - dropped, counted. The router's own lookups come
    # over lo. With the module DNS off (owner: GL's DNS) only IPv6 is denied (owner 26.11: no IPv6 out of our networks in the mode).
    lines.append('add chain %s input { type filter hook input priority 0; policy accept; }' % t)
    lines.append('flush chain %s forward' % t)
    lines.append('flush chain %s prerouting' % t)
    lines.append('flush chain %s postrouting' % t)
    lines.append('flush chain %s dstnat' % t)
    lines.append('flush chain %s output' % t)
    lines.append('flush chain %s outfilter' % t)
    lines.append('flush chain %s raw' % t)
    lines.append('flush chain %s input' % t)
    for proto in ('udp', 'tcp'):
        lines.append('add rule %s input iifname != %s %s%s dport 53 counter drop comment "%s"'
                     % (t, '{ %s }' % ', '.join(_q(d) for d in ['lo'] + direct) if direct else '"lo"',
                        '' if dns or deny else 'meta nfproto ipv6 ', proto, DENY53 if dns or deny else DENY6))
    # F84-12 (Fable review of -84): GL's AdGuard Home listens on 3053 and GL's DNS dispatcher redirects the LAN's :53 there - after a firewall
    # reload of GL (our iptables redirect gone until the next tick) a query would reach AdGuard, which asks its upstreams through the WAN.
    # With the module DNS on, the AdGuard port of every network is denied like :53 (the router's own lookups come over lo)
    for proto in ('udp', 'tcp') if dns or deny else ():
        lines.append('add rule %s input iifname != %s %s dport %d counter drop comment "%s"'
                     % (t, '{ %s }' % ', '.join(_q(d) for d in ['lo'] + direct) if direct else '"lo"', proto, ADG_PORT, DENY_ADG))
    for proto in ('udp', 'tcp') if not noct else ():  # MT3000 (GL 4.11, nft 0.9.6): one rule per protocol - `meta l4proto { tcp, udp }` / `th` are refused there
        lines.append(deny_orig_rule(t, direct, dns, bool(dns or deny), proto))
    # owner decision 21.11 ~17:20: IPv6 from the LAN never reaches the internet in our mode (IPv6 through the VPN is a
    # later stage) - first rule, counted like the IPv4 leak drop. Owner 26.11 (16): ALL forwarded IPv6, from every network of the
    # router (LAN, guest, the clients of the router's own VPN server, any other LAN-side zone), not only br-lan
    lines.append('add rule %s forward %smeta nfproto ipv6 counter drop comment "hv_ov_leak6"' % (t, exempt6))
    if owned:  # stage A (R10): the TCP MSS of a SYN into our tunnels follows the route MTU (WAN MTU - 80)
        lines.append('add rule %s forward oifname %s tcp flags syn tcp option maxseg size set rt mtu comment "hv_ov_mss"'
                     % (t, '{ ' + ', '.join(_q(d) for d in owned) + ' }'))
    if local:
        lines.append('add rule %s forward iifname "%s" oifname { %s } accept comment "hv_ov_local"'
                     % (t, ov_import.LAN, ', '.join(_q(d) for d in local)))
    if owned:
        devs = '{ ' + ', '.join(_q(d) for d in owned) + ' }'
        lines.append('add rule %s forward iifname "%s" oifname %s accept' % (t, ov_import.LAN, devs))
    lines.append('add rule %s forward iifname "%s" counter drop comment "hv_ov_leak"' % (t, ov_import.LAN))
    for x in carry if owned else ():  # a12-107
        lines.append('add rule %s forward iifname "%s" oifname { %s } accept comment "%s"' % (t, x, ', '.join(_q(d) for d in owned), CARRY))
    out_ok = [ov_import.LAN]
    for d in list(owned) + list(local or []) + direct + carry:  # a12-83 R82-10: one device once (a LAN-side device set local AND direct)
        if d not in out_ok:
            out_ok.append(d)
    lines.append('add rule %s forward %soifname != { %s } counter drop comment "hv_ov_out"'
                 % (t, exempt, ', '.join(_q(d) for d in out_ok)))
    # Ф3 (N4): a LAN / local / private address never gets a lane mark, whatever a list or a DNS answer says
    priv = '{ ' + ', '.join('%s/%d' % p for p in ov_lanes.PRIVATE) + ' }'
    for l in lanes:
        for suffix in ('', '_n'):
            for x in [ov_import.LAN] + carry:  # a12-107: a carried network gets the lane marks too
                lines.append('add rule %s prerouting iifname "%s" meta mark & %s == 0 ip daddr != %s ip daddr @lane_%s%s meta mark set meta mark & %s | %s'
                             % (t, x, MARK_MASK, priv, l['set'], suffix, LANE_KEEP_MASK, l['mark']))
    for l in sports:
        lines.append('add rule %s output udp sport %d meta mark set meta mark & %s | %s'
                     % (t, l['sport'], LANE_KEEP_MASK, l['mark']))
    if sports:  # the resolver's lane query that would leave through anything but our tunnels is dropped (counted)
        lines.append('add rule %s outfilter fib saddr type local udp sport { %s } oifname != { %s } counter drop comment "hv_ov_leak_lanedns"'
                     % (t, ', '.join(str(l['sport']) for l in sports), ', '.join(_q(d) for d in owned) or '"ovw0"'))
        # a12-97 SEC-01 (security review of -96): the resolver's upstream socket listens on 0.0.0.0:<5360+N> and the router had no rule for
        # these ports (rp_filter 0, INPUT accept), so a LAN device could send «answers» with the DNS server's address as the source and
        # race the real one. An answer to a lane resolver port that did not arrive through one of our tunnels is dropped here (counted);
        # the resolver itself also checks a random id and the question (ov_lanedns / ov_lanes.answers)
        lines.append('add rule %s input iifname != { %s } udp dport { %s } counter drop comment "%s"'
                     % (t, ', '.join(_q(d) for d in owned) or '"ovw0"', ', '.join(str(l['sport']) for l in sports), LANEDNS_IN))
    if owned:
        lines.append('add rule %s postrouting oifname %s masquerade' % (t, '{ ' + ', '.join(_q(d) for d in owned) + ' }'))
    if dns:
        for x in [ov_import.LAN] + carry:  # a12-107: the DNS of a carried network goes to the module DNS too (no DNS past the tunnels)
            for proto in ('udp', 'tcp'):
                lines.append('add rule %s dstnat iifname "%s" %s dport 53 counter redirect to :%d' % (t, x, proto, dns))
    for ip, devs in ext.get('spoof') or []:
        lines.append('add rule %s raw ip daddr %s iifname != { %s } fib saddr type != local counter drop comment "hv_ov_spoof"'
                     % (t, ip, ', '.join(_q(d) for d in devs)))
    # stage A kernel-lab finding: a length alone is ambiguous (a WireGuard DATA packet with a <= 32-byte inner packet is
    # also UDP 72) - the WireGuard message type byte (@th,64,8: 2 = response, 3 = cookie reply) makes it exact
    for h, port in ext.get('hosts') or []:
        lines.append('add rule %s raw ip saddr %s udp sport %d udp length 72 @th,64,8 3 counter comment "hv_ov_hs72 %s"'
                     % (t, h, port, h))
        lines.append('add rule %s raw ip saddr %s udp sport %d udp length 100 @th,64,8 2 counter comment "hv_ov_hs100 %s"'
                     % (t, h, port, h))
        lines.append('add rule %s raw ip saddr %s udp sport %d @th,64,8 != { 2, 3 } counter comment "hv_ov_hsx %s"'
                     % (t, h, port, h))
    return '\n'.join(lines) + '\n'


# ---------------------------------------------------------------------------------------------------------------------
# a72c B7: the firewall backend. GL 4.11.0 (OpenWrt 21.02, MT3000) ships kmod-nft-core only: nft knows filter / route / mark /
# sets / @th / maxseg, but NO nat chains (masquerade, redirect) and NO fib; iptables-legacy has the nat table. The CANONICAL
# text (nft_text above, with nat + fib) stays the identity of the state (journal, hints, observer); the backend 'ipt' applies
#   - nft_apply(text): the same table without the nat chains, fib replaced (spoof: `iifname != { devs, "lo" }`; lane DNS
#     leak: `meta iif 0` = a locally generated packet),
#   - ipt_text(text): the nat table part: own chains HV_OV_POST (masquerade into the tunnels) and HV_OV_DNS (LAN DNS -> the
#     module resolver), hooked by ONE jump each from POSTROUTING / PREROUTING (IPT_HOOKS, idempotent, position 1),
#   - IPT_REMOVE: unhook + flush + delete (idempotent; the rollback of every rule this backend added).
# ---------------------------------------------------------------------------------------------------------------------
CARRY = 'hv_ov_carry'  # a12-107: the accept of a carried LAN-side network into our tunnels (nft_text carry)
DENY53, DENY6 = 'hv_ov_dns53', 'hv_ov_dns6'  # A81-01: the input chain's DNS deny (IPv4+IPv6 / IPv6 only)
ADG_PORT, DENY_ADG = 3053, 'hv_ov_dns_adg'  # F84-12: GL's AdGuard Home port, denied from the networks with the module DNS on
DENY53O, DENY6O = 'hv_ov_dns53o', 'hv_ov_dns6o'  # a12-85 R1: the DNS deny by the ORIGINAL destination port (conntrack), before any NAT
LANEDNS_IN = 'hv_ov_lanedns_in'  # a12-97 SEC-01: the lane resolver's upstream ports accept packets only from our tunnels


def deny_orig_rule(t, direct, dns, v4, proto):
    """a12-85 R1 (BOOT-DNS-84): hv_ov_dns53 / hv_ov_dns_adg look at the destination port AFTER NAT. GL's dns_dispatcher (nat PREROUTING:
    AdGuard 3053, GL's secure DNS dnsproxy :5453, Tor, a VPN DNS policy) can send the LAN's :53 to ANOTHER port of the router whenever our
    redirect is missing or stands below GL's (a firewall reload of GL until the next tick) - that resolver asks through the WAN. This rule
    does not depend on the NAT order: a packet of any network (not lo, not a «direct» network) in the ORIGINAL direction of a connection
    whose ORIGINAL destination port was 53 or 853 (plain DNS, DNS over TLS) is dropped unless it is being delivered to the module resolver
    (`th dport` = the port after NAT = dns). Without the module DNS (the hold until GL's VPN: deny) every such packet is dropped. The
    router's own lookups (GL's dnsmasq, the module resolver, the lane resolver upstream) are connections the ROUTER opened: their answers
    are in the reply direction and never match; lookups through lo are exempt; LuCI / SSH / DHCP have other original ports. The lane
    resolver is fed only over lo (server=/<domain>/127.0.0.1#<lane_dns_port>), so a LAN query redirected to it is dropped too.
    v4 False (the owner keeps GL's DNS): IPv6 only, like hv_ov_dns6. proto = 'udp' | 'tcp': ONE rule per protocol - the nft 0.9.6 of the
    MT3000 (GL 4.11) refuses `ct original proto-dst` unless `meta l4proto` names ONE protocol («Can't parse symbolic invalid expressions»
    with a set `{ tcp, udp }` or without l4proto; checked with `nft -c` on the stand 26.11), and the port after NAT is `<proto> dport`."""
    src = '{ %s }' % ', '.join(_q(d) for d in ['lo'] + list(direct)) if direct else '"lo"'
    return ('add rule %s input iifname != %s %smeta l4proto %s ct direction original ct original proto-dst { 53, 853 } %scounter drop '
            'comment "%s"' % (t, src, '' if v4 else 'meta nfproto ipv6 ', proto, ('%s dport != %d ' % (proto, dns)) if v4 and dns else '',
                              DENY53O if v4 else DENY6O))
IPT_DNS = 'HV_OV_DNS'
IPT_POST = 'HV_OV_POST'
# a72d O1/O2: two more own chains. HV_OV_FWD (filter FORWARD): GL's fw3 FORWARD ends in `reject` and ovw*/ovo* have no fw3 zone, so a LAN
# packet toward our tunnel was rejected (stage V 24.11: LAN dead) - our chain accepts br-lan -> tunnel and tunnel -> br-lan
# ESTABLISHED,RELATED. HV_OV_RAW (raw PREROUTING): GL's raw table puts client DNS (udp :53) into conntrack zone 8192
# (pre_dns_deal_conn_zone); the answer of our resolver (sport 5358) leaves in zone 0, stays UNREPLIED and never reaches the client - our
# chain ACCEPTs the LAN DNS in the raw table before GL's zone rule (no CT zone = the redirect's reply is matched).
IPT_FWD = 'HV_OV_FWD'
IPT_RAW = 'HV_OV_RAW'
# a12-107 (critic 107 HIGH-2): HV_OV_IN (filter INPUT, position 1) accepts the DNS of a carried network (guest) at the module resolver's port.
# The redirect of its :53 to <dns> is a DNAT; GL's fw3 accepts a DNAT-ed packet in a zone's input only when that zone has a redirect of its
# own («Accept port redirections», `-m conntrack --ctstate DNAT`) - a guest zone with input REJECT and no redirect rejects the module's DNS
# (its Allow-DNS rule names port 53 only). Only that port, only from the carried devices: br-lan's zone accepts its input anyway.
# Under the nft backend no such rule exists: an accept in one nft table never overrides a reject in another (fw4's own table) - see
# docs/KNOWN-LIMITATIONS (the module supports GL's fw3 firmware; fw4 hooks are «not checked», VPN-OWN-283).
IPT_IN = 'HV_OV_IN'
IPT_CHAINS = (('nat', IPT_DNS), ('nat', IPT_POST), ('filter', IPT_FWD), ('raw', IPT_RAW), ('filter', IPT_IN))
# the hooks: PREROUTING/POSTROUTING/raw PREROUTING at position 1; FORWARD: directly BEFORE GL's last rule (`-j reject`) so that GL's own
# forward checks that stand first (parental_control, the GL_MAC_BLOCK drop, forwarding_rule) still apply to our LAN -> tunnel traffic;
# when GL's FORWARD has no `-j reject` rule (unknown layout) position 1. Every hook is idempotent (`-C ||`).
_IPT_FN = ('f() { iptables -w 5 -t "$1" -C "$2" -j "$3" 2>/dev/null || iptables -w 5 -t "$1" -I "$2" 1 -j "$3"; }; '
           'g() { iptables -w 5 -C FORWARD -j ' + IPT_FWD + ' 2>/dev/null && return 0; o=$(iptables -w 5 -S FORWARD); '
           'r=$(echo "$o" | grep -n -- "-j reject$" | tail -n 1 | cut -d: -f1); '
           'if [ -n "$r" ] && [ "$r" -gt 1 ]; then iptables -w 5 -I FORWARD $((r-1)) -j ' + IPT_FWD + ' || iptables -w 5 -I FORWARD 1 -j ' + IPT_FWD +
           '; else iptables -w 5 -I FORWARD 1 -j ' + IPT_FWD + '; fi; }; ')
IPT_HOOKS = ['sh', '-c', _IPT_FN + 'f nat PREROUTING %s && f nat POSTROUTING %s && g && f raw PREROUTING %s && f filter INPUT %s'
             % (IPT_DNS, IPT_POST, IPT_RAW, IPT_IN)]
_IPT_RM = ('i=0; while [ $i -lt 8 ] && iptables -w 5 -t %(t)s -D %(h)s -j %(c)s 2>/dev/null; do i=$((i+1)); done')
_IPT_UNHOOK = [_IPT_RM % {'t': 'nat', 'h': 'PREROUTING', 'c': IPT_DNS}, _IPT_RM % {'t': 'nat', 'h': 'POSTROUTING', 'c': IPT_POST},
               _IPT_RM % {'t': 'filter', 'h': 'FORWARD', 'c': IPT_FWD}, _IPT_RM % {'t': 'raw', 'h': 'PREROUTING', 'c': IPT_RAW},
               _IPT_RM % {'t': 'filter', 'h': 'INPUT', 'c': IPT_IN}]
_IPT_DELETE = ['; '.join('iptables -w 5 -t %s -F %s 2>/dev/null; iptables -w 5 -t %s -X %s 2>/dev/null' % (t, c, t, c) for t, c in IPT_CHAINS),
               ' && '.join('! iptables -w 5 -t %s -S %s >/dev/null 2>&1' % (t, c) for t, c in IPT_CHAINS)]
IPT_REMOVE = ['sh', '-c', '; '.join(_IPT_UNHOOK + _IPT_DELETE)]
# the same in two steps (a teardown that CAN give everything back: Nano a72c p2 X1): unhook (undo = hook again), then delete the chains
# (undo = write the chains back), so a rollback in reverse order restores chains first, jumps last
IPT_UNHOOK = ['sh', '-c', '; '.join(_IPT_UNHOOK) + '; true']
IPT_DELETE = ['sh', '-c', '; '.join(_IPT_DELETE)]
IPT_RESTORE = ['iptables-restore', '-w', '5', '--noflush']
_NAT_CHAIN = re.compile(r'^(add|flush) chain inet homensai_ov (postrouting|dstnat)\b')
_NAT_RULE = re.compile(r'^add rule inet homensai_ov (postrouting|dstnat) ')
_FIB_LANEDNS = ' fib saddr type local udp sport '
_FIB_SPOOF = re.compile(r'^(add rule inet homensai_ov raw ip daddr [0-9.]+ iifname != \{ )([^}]*)( \}) fib saddr type != local (counter drop comment "hv_ov_spoof")$')


def fw_nft_text(text):
    """The canonical nft text -> the text for the nft side under the iptables backend (no nat chains, no fib). The other lines
    are untouched, so the kernel table keeps exactly the rules the canonical text describes (meta-equal, ov_kernel)."""
    out = []
    for line in text.split('\n'):
        if _NAT_CHAIN.match(line) or _NAT_RULE.match(line):
            continue
        if line.startswith('add rule inet homensai_ov outfilter fib saddr type local udp sport '):
            line = line.replace(_FIB_LANEDNS, ' meta iif 0 udp sport ', 1)
        m = _FIB_SPOOF.match(line)
        if m:
            line = m.group(1) + m.group(2) + ', "lo"' + m.group(3) + ' ' + m.group(4)
        out.append(line)
    return '\n'.join(out)


def ipt_text(text):
    """The canonical nft text -> the iptables-restore text of the iptables part (the three tables are written one after the other;
    every own chain always exists and is rewritten; the masquerade devices, the owned tunnel devices and the DNS redirect port are the
    ones of the canonical text): nat HV_OV_POST / HV_OV_DNS, filter HV_OV_FWD (a72d O1) + HV_OV_IN (a12-107), raw HV_OV_RAW (a72d O2)."""
    mt = ov_kernel.nft_meta_text(text)
    if mt is None:
        return None
    lines = ['*nat', ':%s - [0:0]' % IPT_POST, ':%s - [0:0]' % IPT_DNS, '-F ' + IPT_POST, '-F ' + IPT_DNS]
    for dev in mt['masq']:
        lines.append('-A %s -o %s -j MASQUERADE' % (IPT_POST, dev))
    if mt['dns']:
        for x in [ov_import.LAN] + mt['carry_dns']:  # a12-107: + the carried networks
            for proto in ('udp', 'tcp'):
                lines.append('-A %s -i %s -p %s -m %s --dport 53 -j REDIRECT --to-ports %d'
                             % (IPT_DNS, x, proto, proto, mt['dns']))
    lines += ['COMMIT', '*filter', ':%s - [0:0]' % IPT_FWD, ':%s - [0:0]' % IPT_IN, '-F ' + IPT_FWD, '-F ' + IPT_IN]
    for dev in sorted(set(mt['owned']) | set(mt['local'])):  # the tunnels and the LAN-side devices the owner lets the LAN reach directly (hv_ov_local)
        lines.append('-A %s -i %s -o %s -j ACCEPT' % (IPT_FWD, ov_import.LAN, dev))
        lines.append('-A %s -i %s -o %s -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT' % (IPT_FWD, dev, ov_import.LAN))
    for x in mt['carry']:  # a12-107: a carried network reaches our tunnels only (GL's zone of it would end in its own reject)
        for dev in sorted(set(mt['owned'])):
            lines.append('-A %s -i %s -o %s -j ACCEPT' % (IPT_FWD, x, dev))
            lines.append('-A %s -i %s -o %s -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT' % (IPT_FWD, dev, x))
    for x in mt['carry_dns'] if mt['dns'] else ():  # a12-107 (critic 107 HIGH-2): its redirected DNS is accepted at the resolver's port
        for proto in ('udp', 'tcp'):
            lines.append('-A %s -i %s -p %s -m %s --dport %d -j ACCEPT' % (IPT_IN, x, proto, proto, mt['dns']))
    lines += ['COMMIT', '*raw', ':%s - [0:0]' % IPT_RAW, '-F ' + IPT_RAW]
    if mt['dns']:
        for x in [ov_import.LAN] + mt['carry_dns']:
            lines.append('-A %s -i %s -p udp -m udp --dport 53 -j ACCEPT' % (IPT_RAW, x))
    lines.append('COMMIT')
    return '\n'.join(lines) + '\n'


def _rule_spec(r):
    if r.get('suppress') is not None:  # Ф2 (N4): local subnets follow main, its default route is suppressed
        return ['iif', r['iif'], 'lookup', str(r['table']), 'suppress_prefixlength', str(r['suppress'])]
    if r.get('iif') is not None:
        return ['iif', r['iif'], 'lookup', str(r['table'])]
    return ['fwmark', '%s/%s' % (r['mark'], r['mask']), 'lookup', str(r['table'])]


def _same_rule(a, b):
    return _rule_spec(a) == _rule_spec(b) and a['prio'] == b['prio']


# a12-105 (Nano review of -104, HIGH): a blind removal of our ip rules names the WHOLE rule the module adds (priority + selector + table),
# never `ip rule del priority P` alone - the kernel deletes the first rule at that priority whatever it is, so a foreign rule (GL, another
# package) at the same priority would go instead of ours. Twin: ov_plan.lua M.rule_del / M.channel_rule_del.
def rule_del(r):
    """The `ip rule del` argv of one rule of ours (a dict as ov_model.desired builds it: prio + iif | mark/mask + table [+ suppress])."""
    return ['ip', 'rule', 'del', 'priority', str(r['prio'])] + _rule_spec(r)


def suppress_rule_del():
    """The `ip rule del` of the local-subnet rule (ov_model.desired: iif br-lan lookup main suppress_prefixlength 0)."""
    return rule_del({'prio': ov_import.SUPPRESS_PRIO, 'iif': ov_import.LAN, 'table': 'main', 'suppress': 0})


def channel_rule_del(c):
    """The `ip rule del` of a channel's rule (ov_model.desired rule_of: the pair `iif br-lan lookup T`, a lane `fwmark M/MASK lookup T`).
    A channel without its role / mark (a damaged model): priority + its own table - still never a rule of another table."""
    if c.get('role') == 'pair':
        return rule_del({'prio': c['prio'], 'table': c['table'], 'iif': ov_import.LAN})
    if isinstance(c.get('mark'), str) and c['mark']:
        return rule_del({'prio': c['prio'], 'table': c['table'], 'mark': c['mark'], 'mask': ov_import.MARK_MASK})
    return ['ip', 'rule', 'del', 'priority', str(c['prio']), 'lookup', str(c['table'])]


def _tunnel_dev(dev):
    """a13-137 C3, owner decision 13.12 («мне нужно чтобы инет был всегда»): a tunnel device of ours (ovwN / ovoN). A working route on it in a
    blackhole-only table (desired['holes']) is KEPT: it still goes through the VPN (no leak) and keeps the LAN online while the new carrier
    comes up (desired() makes an OpenVPN carrier's table a hole already on ONE failed probe, verdict 'wait'); the kernel drops it with the
    device. Only a route on a device that is not ours is removed from such a table and reported by routing_missing."""
    return isinstance(dev, str) and (ov_kernel.DEV.match(dev) is not None or ov_kernel.OVPN_DEV.match(dev) is not None)


def routing_missing(desired, observed, live=None):
    """A81-04: the routing kill switch objects of an applied (or wanted) state that a kernel read does not show -> sorted
    ['hole:<table>' | 'route:<table>' | 'rule:<prio>'] ([] = all there): every ip rule of desired['rules'] and a blackhole in every table of
    desired['routes'] / desired['holes'] (the plans put the blackhole under every route). Only MISSING objects count (an extra one
    is the next plan's business). netifd flushes ip rules when it starts / on `network restart`: the tick must see that.
    a13-137 C1 (independent audit 12.12): rule + blackhole there but the working route `default dev ovwN` gone = the LAN of that table
    in the blackhole while the self-check saw nothing. 'route:<table>' = a working route of desired['routes'] is not in its table on its
    device, or the table holds a route on another device (contradicting); a blackhole-only table (desired['holes']) that holds a working
    route on a device that is not one of our tunnels (C3, see _tunnel_dev). Judged only for a device that exists: a link of the read (observed['links']) or one of `live` (the alive OpenVPN devices
    the caller knows) - a device that is gone is the controller's business (ovpn_dev_follow), never a repair onto a dead device."""
    d = desired if isinstance(desired, dict) else {}
    o = observed if isinstance(observed, dict) else {}
    have = [x for x in o.get('rules') or [] if isinstance(x, dict)]
    holes = o.get('blackholes') or []
    out = []
    for r in d.get('rules') or []:
        n = 'rule:%s' % r['prio']
        if n not in out and not any(_same_rule(r, x) for x in have):
            out.append(n)
    for t in [r['table'] for r in d.get('routes') or []] + list(d.get('holes') or []):
        n = 'hole:%s' % t
        if n not in out and t not in holes:
            out.append(n)
    alive = [x['dev'] for x in o.get('links') or [] if isinstance(x, dict) and isinstance(x.get('dev'), str)] + \
        [x for x in (live if isinstance(live, list) else []) if isinstance(x, str)]
    routes = [x for x in o.get('routes') or [] if isinstance(x, dict)]
    route_tables = [r['table'] for r in d.get('routes') or []]
    for r in d.get('routes') or []:
        n = 'route:%s' % r['table']
        if n in out or r.get('dev') not in alive:
            continue
        devs = [x.get('dev') for x in routes if x.get('table') == r['table']]
        if r['dev'] not in devs or any(x != r['dev'] for x in devs):
            out.append(n)
    for h in d.get('holes') or []:
        n = 'route:%s' % h
        if h not in route_tables and n not in out and any(x.get('table') == h and not _tunnel_dev(x.get('dev')) for x in routes):
            out.append(n)
    return sorted(out)


def _cmd(argv, stdin=None, undo=None, undo_stdin=None):
    """A command step. The undo of `ip rule del` (= `ip rule add`) is the only undo that is not idempotent (a second add
    duplicates the rule): it is marked 'blind': False, so a failed step's undo runs only when the executor saw the step
    take effect. A cleanup `ip link del` has no undo and is 'irreversible': a rollback stops there."""
    s = {'kind': 'cmd', 'argv': argv}
    if stdin is not None:
        s['stdin'] = stdin
    if undo is not None:
        s['undo'] = {'argv': undo}
        if undo_stdin is not None:
            s['undo']['stdin'] = undo_stdin
        if argv[:3] == ['ip', 'rule', 'del']:
            s['undo']['blind'] = False
    else:
        s['undo'] = None
        if argv[:3] == ['ip', 'link', 'del']:
            s['irreversible'] = True
    return s


def _ka(v):
    """Stage A (T1): never keepalive 0 on our peers (a new peer without allowed-ips would never start its handshake)."""
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 1 else KEEPALIVE_PROOF


def _peer_add(dev, p):
    argv = ['wg', 'set', dev, 'peer', p['pub']]
    if p.get('psk'):
        argv += ['preshared-key', '/dev/stdin']
    # a kernel peer may show no endpoint; stage A (T8): only an IPv4 literal ever reaches `wg set` (a name would make wg
    # resolve it itself, up to 15 retries >= 72 s)
    if ov_import.ipv4(p.get('host')) is not None and p.get('port') is not None:
        argv += ['endpoint', '%s:%d' % (p['host'], p['port'])]
    argv += ['persistent-keepalive', str(_ka(p.get('keepalive')))]
    return argv, ('psk:' + p['server']) if p.get('psk') else None


def _empty(o):
    o = o if isinstance(o, dict) else {}
    return {'links': list(o.get('links') or []), 'peers': list(o.get('peers') or []), 'routes': list(o.get('routes') or []),
            'blackholes': list(o.get('blackholes') or []), 'rules': list(o.get('rules') or []), 'nft': o.get('nft'),
            'nft_present': o.get('nft_present') is True, 'nft_broken': o.get('nft_broken') is True}


def build(desired, observed=None, fail_closed=False):
    """fail_closed=True while the mode is on and GL's client is off (Nano D1): the step that creates the nft table has
    NO undo, so no rollback (failed boot plan, failed change) can ever open LAN -> WAN; only a teardown after GL is back
    (gl_restore_steps) removes it."""
    o = _empty(observed)
    d = desired
    steps, texts = [], {}

    def add(phase, step):
        step['phase'] = phase
        steps.append(step)

    # d['closed'] (Ф1, ov_exec.closed): the kill-switch-only state - no links/routes/rules but the nft table stays
    teardown = not d['links'] and not d['rules'] and not d.get('closed')
    obs_devs = [l['dev'] for l in o['links']]
    # a72c B7: the nat part through iptables - decided by the state we build (a teardown: by what the kernel shows)
    ipt = (isinstance(observed, dict) and observed.get('ipt_present') is True) if teardown else d.get('fw') == 'ipt'
    if o['nft'] is not None:
        texts['nft:old'] = o['nft']
        if ipt:
            texts['nftx:old'] = fw_nft_text(o['nft'])
            texts['ipt:old'] = ipt_text(o['nft'])
    # 1 kill switch first
    if teardown:
        old_in = 'nftx:old' if ipt else 'nft:old'
        if o['nft'] is not None:
            add('killswitch', _cmd(['nft', 'delete', 'table', 'inet', NFT_TABLE], undo=['nft', '-f', '/dev/stdin'],
                                   undo_stdin=old_in))
        elif o['nft_present']:  # Ф1: the kernel has our table but not a text we know - remove it, nothing to give back
            add('killswitch', _cmd(['nft', 'delete', 'table', 'inet', NFT_TABLE]))
        if ipt and o['nft'] is not None:  # the rules this backend added go too; a rollback gives them back (text known)
            add('killswitch', _cmd(list(IPT_UNHOOK), undo=list(IPT_HOOKS)))
            add('killswitch', _cmd(list(IPT_DELETE), undo=list(IPT_RESTORE), undo_stdin='ipt:old'))
        elif ipt:  # the text is unknown: nothing to give back (idempotent removal)
            add('killswitch', _cmd(list(IPT_REMOVE)))
    else:
        union = list(d['owned']) + [x for x in obs_devs if x not in d['owned']]
        # stage A: the union counts the candidate endpoints of the new AND the old peers (the counters exist before
        # the new peer's first initiation) and guards the addresses of the new and the old tunnels
        texts['nft:union'] = nft_text(union, d['lanes'], d.get('local'), d.get('dns'), direct=d.get('direct'), ext=
                                      _ext(list(d['peers']) + o['peers'], list(d['links']) + o['links']), deny=d.get('deny53') is True,
                                      noct=d.get('noct') is True, carry=d.get('carry'))
        if ipt:
            texts['nftx:union'] = fw_nft_text(texts['nft:union'])
            texts['ipt:union'] = ipt_text(texts['nft:union'])
        st = 'union'
        if o['nft_broken']:
            # a13-137 F1 (review C1): our table is there but lost its LAN-blocking part (a forward chain without its hook ...): `add chain
            # forward { type filter hook forward ... }` on that plain chain is refused by the kernel, so the table is removed and written
            # anew INSIDE the same atomic `nft -f` (no instant without the table's rules; a refused transaction keeps the old one)
            pre = 'add table inet %s\ndelete table inet %s\n' % (NFT_TABLE, NFT_TABLE)
            st = 'rearm'
            texts['nft:rearm'] = pre + texts['nft:union']
            if ipt:
                texts['nftx:rearm'] = pre + texts['nftx:union']
                texts['ipt:rearm'] = texts['ipt:union']
        if texts['nft:union'] != o['nft']:
            if ipt:
                _ipt_steps(add, texts, o, st, fail_closed)
            elif o['nft'] is None:
                add('killswitch', _cmd(['nft', '-f', '/dev/stdin'], 'nft:' + st,
                                       None if fail_closed else ['nft', 'delete', 'table', 'inet', NFT_TABLE]))
            else:
                add('killswitch', _cmd(['nft', '-f', '/dev/stdin'], 'nft:union', ['nft', '-f', '/dev/stdin'], 'nft:old'))
    # 2 links
    late_addr, key_change = [], {}
    for l in d['links']:
        ol = next((x for x in o['links'] if x['dev'] == l['dev']), None)
        dev = l['dev']
        if ol is None:
            add('links', _cmd(['ip', 'link', 'add', 'dev', dev, 'type', 'wireguard'], undo=['ip', 'link', 'del', 'dev', dev]))
            add('links', _cmd(['wg', 'set', dev, 'private-key', '/dev/stdin'], 'key:' + l['identity']))
            for a in l['address']:
                add('links', _cmd(['ip', 'address', 'add', a, 'dev', dev]))
            add('links', _cmd(['ip', 'link', 'set', 'dev', dev, 'mtu', str(l['mtu']), 'up']))
            continue
        if ol.get('up') is False:  # Ф1: read from the kernel (a process killed between `link add` and `up`)
            add('links', _cmd(['ip', 'link', 'set', 'dev', dev, 'up'], undo=['ip', 'link', 'set', 'dev', dev, 'down']))
        if ol['identity'] != l['identity']:  # identity None = the kernel shows no/unknown key: nothing to give back
            key_change[dev] = _cmd(['wg', 'set', dev, 'private-key', '/dev/stdin'], 'key:' + l['identity'],
                                   ['wg', 'set', dev, 'private-key', '/dev/stdin'] if ol['identity'] else None,
                                   ('key:' + ol['identity']) if ol['identity'] else None)
        for a in l['address']:
            if a not in ol['address']:
                add('links', _cmd(['ip', 'address', 'add', a, 'dev', dev], undo=['ip', 'address', 'del', a, 'dev', dev]))
        for a in ol['address']:
            if a not in l['address']:
                late_addr.append((dev, a))
        if ol['mtu'] != l['mtu']:
            add('links', _cmd(['ip', 'link', 'set', 'dev', dev, 'mtu', str(l['mtu'])],
                              undo=['ip', 'link', 'set', 'dev', dev, 'mtu', str(ol['mtu'])]))
    # 3 peers: add without allowed-ips, prove, then move the traffic
    for p in d['peers']:
        dev = p['dev']
        mine = [x for x in o['peers'] if x['dev'] == dev]
        cur = next((x for x in mine if x['pub'] == p['pub']), None)
        old = next((x for x in mine if x.get('allowed') and x['pub'] != p['pub']), None)
        back = ['wg', 'set', dev, 'peer', old['pub'], 'allowed-ips', '0.0.0.0/0'] if old is not None else None
        # 'fresh': the peer is created by this plan - its handshake value counts from 0 (stage A kernel-lab finding: the
        # keepalive 0 -> k transition completes the handshake within milliseconds of `wg set`, BEFORE the wait starts)
        wait = {'kind': 'wait', 'wait': 'handshake', 'dev': dev, 'peer': p['pub'], 'seconds': HANDSHAKE_WAIT,
                'dead': DEAD_WAIT, 'host': p['host'], 'required': p.get('carrier') is True, 'fresh': True}
        if cur is not None and (cur['host'] != p['host'] or not cur.get('allowed')):
            # stage A (T7): another address of the same key = remove + add (an endpoint edit keeps the old session
            # keys and starts no handshake); T5: a peer that exists but does not carry (resume after a kill) is set
            # again too - only a NEW handshake (the value grows) proves it, an old session never does
            if dev in key_change:
                add('peers', key_change.pop(dev))
            old_argv, old_stdin = _peer_add(dev, cur)
            if cur.get('allowed'):
                old_argv = old_argv + ['allowed-ips', '0.0.0.0/0']
            add('peers', _cmd(['wg', 'set', dev, 'peer', p['pub'], 'remove'], undo=old_argv, undo_stdin=old_stdin))
            cur = None
        if cur is None:
            if dev in key_change:  # identity change: the break is only the new handshake (VPN-OWN-031). The key goes
                # FIRST: the new peer's keepalive starts the handshake at once and must already use the new key (Ф1
                # kernel test: key after the peer = first initiation with the old key = WireGuard's 5 s retry gap)
                add('peers', key_change.pop(dev))
            argv, stdin = _peer_add(dev, p)
            add('peers', _cmd(argv, stdin, ['wg', 'set', dev, 'peer', p['pub'], 'remove']))
            add('peers', wait)
            add('peers', _cmd(['wg', 'set', dev, 'peer', p['pub'], 'allowed-ips', '0.0.0.0/0'], undo=back))
            continue
        if cur['port'] != p['port'] or _ka(cur['keepalive']) != _ka(p['keepalive']):
            # the same host (the same physical server): another port / keepalive is an endpoint edit (T7)
            add('peers', _cmd(['wg', 'set', dev, 'peer', p['pub'], 'endpoint', '%s:%d' % (p['host'], p['port']),
                               'persistent-keepalive', str(_ka(p['keepalive']))],
                              undo=['wg', 'set', dev, 'peer', p['pub'], 'endpoint', '%s:%d' % (cur['host'], cur['port']),
                                    'persistent-keepalive', str(_ka(cur['keepalive']))]))
    for p in d['peers']:
        if p['dev'] in key_change:
            add('peers', key_change.pop(p['dev']))
    # 4 routes: blackhole first, then the device route (one replace). d['holes'] (Ф1 closed state, Nano F1-X1): tables
    # that keep ONLY their blackhole, so the routing kill switch (rule + blackhole) stays in the kill-switch-only state
    route_tables = [r['table'] for r in d['routes']]
    moved = {}  # a13-137 C1: table -> the device of the route that `ip route replace` moves onto the wanted device in place
    for h in d.get('holes') or []:
        if h not in o['blackholes'] and h not in route_tables:
            t = str(h)
            add('routes', _cmd(['ip', 'route', 'replace', 'blackhole', 'default', 'metric', BLACKHOLE_METRIC, 'table', t,
                                'proto', RT_PROTO],
                               undo=['ip', 'route', 'del', 'blackhole', 'default', 'metric', BLACKHOLE_METRIC, 'table', t]))
    for r in d['routes']:
        t = str(r['table'])
        if r['table'] not in o['blackholes']:
            add('routes', _cmd(['ip', 'route', 'replace', 'blackhole', 'default', 'metric', BLACKHOLE_METRIC, 'table', t,
                                'proto', RT_PROTO],
                               undo=['ip', 'route', 'del', 'blackhole', 'default', 'metric', BLACKHOLE_METRIC, 'table', t]))
        # a13-137 C1: the route on the wanted device when the table has one (a contradicting other one is removed in the cleanup)
        orr = next((x for x in o['routes'] if x['table'] == r['table'] and x['dev'] == r['dev']), None) or \
            next((x for x in o['routes'] if x['table'] == r['table']), None)
        if orr is not None and orr['dev'] != r['dev']:
            moved[r['table']] = orr['dev']
        if orr is None:
            add('routes', _cmd(['ip', 'route', 'replace', 'default', 'dev', r['dev'], 'table', t, 'proto', RT_PROTO],
                               undo=['ip', 'route', 'del', 'default', 'dev', r['dev'], 'table', t]))
        elif orr['dev'] != r['dev']:
            target = next((p for p in d['peers'] if p['dev'] == r['dev']), None)
            if target is not None:  # Nano D3: never move a channel onto a tunnel without a live session (stage A: a
                # handshake that GROWS within the wait, or the reserve is «ready» - ov_exec.wait_handshake)
                add('routes', {'kind': 'wait', 'wait': 'handshake', 'dev': r['dev'], 'peer': target['pub'],
                               'seconds': HANDSHAKE_WAIT, 'dead': DEAD_WAIT, 'host': target['host'], 'required': True})
            add('routes', _cmd(['ip', 'route', 'replace', 'default', 'dev', r['dev'], 'table', t, 'proto', RT_PROTO],
                               undo=['ip', 'route', 'replace', 'default', 'dev', orr['dev'], 'table', t, 'proto', RT_PROTO]))
            # Ф2, owner decision 21.11 #10: long UDP flows keep the old tunnel's NAT address in conntrack (the entry is
            # refreshed by every packet, so it never expires while the flow lasts). Delete ONLY the entries whose reply
            # goes to an address the old tunnel has and the new one has not (same address = the flows move by themselves),
            # and only when the old tunnel carries no other channel any more. Never a general flush (lesson H1).
            # conntrack -D returns 1 when nothing matched: both 0 and 1 are success.
            old_l = next((x for x in o['links'] if x['dev'] == orr['dev']), None)
            if old_l is None and orr['dev'] in (d.get('ovpn_addr') or {}):
                # stage Б (open item of Г): the pair returns from OpenVPN to WG - the ovoN address (pushed by the server,
                # read by ov_main from `ip -j -4 addr show`) is the old NAT address of the long UDP flows
                old_l = {'dev': orr['dev'], 'address': list(d['ovpn_addr'][orr['dev']])}
            new_l = next((x for x in d['links'] if x['dev'] == r['dev']), None)
            # Ф3 kernel-lab finding: a lane tunnel of the same provider account has the SAME address (NordVPN: one
            # address for every server) - deleting by that address would kill the lane's flows too: skip an address
            # another carrying tunnel still has (masquerade's own oif-change rule moves the pair flows - §11б №3)
            carry = [x for x in d['links'] if x['dev'] in [y['dev'] for y in d['routes']] and x['dev'] != r['dev']]
            if d.get('conntrack') and old_l is not None and orr['dev'] not in [x['dev'] for x in d['routes']]:
                for a in old_l['address']:
                    if (new_l is None or a not in new_l['address']) and not any(a in x['address'] for x in carry):
                        st = _cmd(['conntrack', '-D', '-f', 'ipv4', '--reply-dst', a.split('/')[0]])
                        st['ok_rc'] = [0, 1]
                        add('routes', st)
    # 5 rules
    for r in d['rules']:
        if any(_same_rule(r, x) for x in o['rules']):
            continue
        spec = _rule_spec(r)
        add('rules', _cmd(['ip', 'rule', 'add', 'priority', str(r['prio'])] + spec,
                          undo=['ip', 'rule', 'del', 'priority', str(r['prio'])] + spec))
    # 6 cleanup after the traffic moved
    kept = []
    for x in o['rules']:
        if any(_same_rule(x, r) for r in d['rules']):
            if any(_same_rule(x, y) for y in kept):
                # a13-137 C13: a second instance of a wanted rule (routing_killswitch adds the pair rule blind when the rule read failed): one
                # instance stays, the copy goes (the kernel deletes one of the identical rules); no undo - a copy never carries anything
                add('cleanup', _cmd(rule_del(x)))
            else:
                kept.append(x)
            continue
        spec = _rule_spec(x)
        add('cleanup', _cmd(['ip', 'rule', 'del', 'priority', str(x['prio'])] + spec,
                            undo=['ip', 'rule', 'add', 'priority', str(x['prio'])] + spec))
    want_devs = [l['dev'] for l in d['links']]
    for x in o['peers']:
        if x['dev'] in want_devs and not any(p['dev'] == x['dev'] and p['pub'] == x['pub'] for p in d['peers']):
            argv, stdin = _peer_add(x['dev'], x)
            add('cleanup', _cmd(['wg', 'set', x['dev'], 'peer', x['pub'], 'remove'], undo=argv, undo_stdin=stdin))
    for dev, a in late_addr:
        add('cleanup', _cmd(['ip', 'address', 'del', a, 'dev', dev], undo=['ip', 'address', 'add', a, 'dev', dev]))
    want_tables = [r['table'] for r in d['routes']] + [h for h in d.get('holes') or [] if h not in route_tables]
    for x in o['routes']:
        t = str(x['table'])
        if x['table'] not in route_tables:
            if x['table'] in want_tables and _tunnel_dev(x['dev']):
                continue  # C3, owner 13.12: a route on our tunnel stays in a blackhole-only table (see _tunnel_dev)
            # a gone table loses its route; a13-137 C3: a blackhole-only table loses a route on a device that is not ours - its blackhole
            # was put in the routes phase above (or was there), so that LAN traffic falls on the blackhole
            add('cleanup', _cmd(['ip', 'route', 'del', 'default', 'dev', x['dev'], 'table', t],
                                undo=['ip', 'route', 'replace', 'default', 'dev', x['dev'], 'table', t, 'proto', RT_PROTO]))
        elif x['dev'] != next(r['dev'] for r in d['routes'] if r['table'] == x['table']) and moved.get(x['table']) != x['dev']:
            # a13-137 C1: a contradicting route on another device in a table of ours; rc 2 = gone already (a replace took it); no undo
            st = _cmd(['ip', 'route', 'del', 'default', 'dev', x['dev'], 'table', t])
            st['ok_rc'] = [0, 2]
            add('cleanup', st)
    for b in o['blackholes']:
        if b not in want_tables:
            t = str(b)
            add('cleanup', _cmd(['ip', 'route', 'del', 'blackhole', 'default', 'metric', BLACKHOLE_METRIC, 'table', t],
                                undo=['ip', 'route', 'replace', 'blackhole', 'default', 'metric', BLACKHOLE_METRIC, 'table', t,
                                      'proto', RT_PROTO]))
    for x in o['links']:
        if x['dev'] not in want_devs:
            add('cleanup', _cmd(['ip', 'link', 'del', 'dev', x['dev']]))
    # 7 exact kill switch
    if not teardown:
        texts['nft:final'] = nft_text(d['owned'], d['lanes'], d.get('local'), d.get('dns'), _ext(d['peers'], d['links']), d.get('direct'),
                                      d.get('deny53') is True, d.get('noct') is True, d.get('carry'))
        if ipt:
            texts['nftx:final'] = fw_nft_text(texts['nft:final'])
            texts['ipt:final'] = ipt_text(texts['nft:final'])
        if texts['nft:final'] != texts['nft:union']:
            if ipt:
                _ipt_steps(add, texts, {'nft': texts['nft:union'], 'ipt_present': True}, 'final', False)
            else:
                add('killswitch', _cmd(['nft', '-f', '/dev/stdin'], 'nft:final', ['nft', '-f', '/dev/stdin'], 'nft:union'))
    for i, s in enumerate(steps):
        s['n'] = i + 1
    return {'code': C('OWN-PLAN-READY') if steps else C('OWN-PLAN-NOOP'), 'steps': steps, 'texts': texts}


def _ipt_steps(add, texts, o, which, fail_closed):
    """a72c B7: the kill switch text of one stage (`union` | `final`) under the iptables backend = the nft part, the nat part (one
    atomic table commit) and its two jumps. The undo of each step gives back what `o` (the state before this stage) had."""
    had = o['nft'] is not None
    old_n, old_i = ('nftx:old', 'ipt:old') if which == 'union' else ('nftx:union', 'ipt:union')
    if not had:
        undo, undo_in = (None, None) if fail_closed else (['nft', 'delete', 'table', 'inet', NFT_TABLE], None)
    else:
        undo, undo_in = ['nft', '-f', '/dev/stdin'], old_n
    add('killswitch', _cmd(['nft', '-f', '/dev/stdin'], 'nftx:' + which, undo, undo_in))
    if had:
        add('killswitch', _cmd(list(IPT_RESTORE), 'ipt:' + which, list(IPT_RESTORE), old_i))
    else:
        add('killswitch', _cmd(list(IPT_RESTORE), 'ipt:' + which, list(IPT_REMOVE)))
    add('killswitch', _cmd(list(IPT_HOOKS), undo=None if had else list(IPT_REMOVE)))


def rearm_steps(d, rebuild=False):
    """a12-98 (review ARCH-96 AR-20): the kill switch of the applied state `d` again WITHOUT a kernel read - for a kernel that stays
    unreadable (ov_main.kernel_unread): every channel table's blackhole (`ip route replace`: idempotent, the tunnel route keeps its lower
    metric), the nft table (one atomic `nft -f`: `add table`, the chains flushed and rewritten - idempotent) and, under the iptables
    backend, its nat part + the hooks (iptables-restore --noflush rewrites only our chains; the hooks are added only when missing). The ip
    rules are NOT touched (an `ip rule add` without a read could duplicate one that a later plan removes only once). -> [{'argv', 'stdin'?}]
    ([] for no applied state)."""
    if not isinstance(d, dict) or not isinstance(d.get('owned'), list):
        return []
    tables = []
    for t in [r.get('table') for r in d.get('routes') or [] if isinstance(r, dict)] + list(d.get('holes') or []):
        if isinstance(t, int) and not isinstance(t, bool) and t not in tables:
            tables.append(t)
    out = [{'argv': ['ip', 'route', 'replace', 'blackhole', 'default', 'metric', BLACKHOLE_METRIC, 'table', str(t), 'proto', RT_PROTO]}
           for t in tables]
    text = nft_text(d['owned'], d.get('lanes') or [], d.get('local'), d.get('dns'), _ext(d.get('peers'), d.get('links')), d.get('direct'),
                    d.get('deny53') is True, d.get('noct') is True, d.get('carry'))
    # a13-137 R11 (Codex 6.3 r11 CRITICAL): rebuild = the table was seen BROKEN (a chain lost its hook, a foreign rule): `add chain`
    # over a damaged chain does not restore it - the table is removed and written anew in ONE atomic nft -f (as plan() for nft_broken)
    pre = 'add table inet %s\ndelete table inet %s\n' % (NFT_TABLE, NFT_TABLE) if rebuild else ''
    if d.get('fw') == 'ipt':
        out += [{'argv': ['nft', '-f', '/dev/stdin'], 'stdin': pre + fw_nft_text(text)}, {'argv': list(IPT_RESTORE), 'stdin': ipt_text(text)},
                {'argv': list(IPT_HOOKS)}]
    else:
        out.append({'argv': ['nft', '-f', '/dev/stdin'], 'stdin': pre + text})
    return out


def after(desired):
    """The observed record after a fully applied plan (what the journal stores at COMMITTED)."""
    d = desired
    if not d['links'] and not d['rules']:
        o = _empty(None)
        if d.get('closed'):
            o['nft'] = nft_text(d['owned'], d['lanes'], d.get('local'), d.get('dns'), None, d.get('direct'), d.get('deny53') is True,
                                d.get('noct') is True, d.get('carry'))
            if d.get('fw') == 'ipt':
                o['ipt_present'] = True
        return o
    peers = [dict(p, allowed=True) for p in d['peers']]
    out = {'links': [dict(l, address=list(l['address'])) for l in d['links']], 'peers': peers,
            'routes': [dict(r) for r in d['routes']],
            'blackholes': [r['table'] for r in d['routes']] + [h for h in d.get('holes') or []
                                                                if h not in [r['table'] for r in d['routes']]],
            'rules': [dict(r) for r in d['rules']],
            'nft': nft_text(d['owned'], d['lanes'], d.get('local'), d.get('dns'), _ext(d['peers'], d['links']), d.get('direct'),
                            d.get('deny53') is True, d.get('noct') is True, d.get('carry'))}
    if d.get('fw') == 'ipt':
        out['ipt_present'] = True
    return out


def restart_steps(peer, seconds):
    """Ф2 (wish N8): restart of a stuck tunnel WITHOUT ifdown/ifup (lesson H1) = the same peer is removed and set again on
    the same interface (a fresh handshake, same key, same endpoint) -> wait for its handshake (not required: the
    controller reads the result). peer = a desired peer {dev, server, pub, host, port, keepalive, psk}.
    A failed re-add rolls back to the peer as it was (undo of the remove)."""
    dev = peer['dev']
    argv, stdin = _peer_add(dev, peer)
    full = argv + ['allowed-ips', '0.0.0.0/0']
    steps = [_cmd(['wg', 'set', dev, 'peer', peer['pub'], 'remove'], undo=full, undo_stdin=stdin),
             _cmd(full, stdin),
             {'kind': 'wait', 'wait': 'handshake', 'dev': dev, 'peer': peer['pub'], 'seconds': seconds, 'dead': DEAD_WAIT,
              'host': peer.get('host'), 'required': False, 'fresh': True}]
    for i, s in enumerate(steps):
        s['phase'] = 'restart'
        s['n'] = i + 1
    return {'code': C('OWN-TUNNEL-RESTART'), 'steps': steps, 'texts': {}}


def dev_gone(observed, dev):
    """a12-102: the kernel read (ov_kernel observed) has no link `dev`. An unread kernel (None / no link list) = unknown -> False."""
    if not isinstance(observed, dict) or not isinstance(observed.get('links'), list):
        return False
    return not any(isinstance(l, dict) and l.get('dev') == dev for l in observed['links'])


def restart_plan(peer, seconds, desired=None, observed=None, fail_closed=True):
    """a12-102 (stand -101 c3, uptime 288: the restart's first step `wg set ovw1 peer .. remove` failed rc=1 «No such device» - the full
    rollback of a silent walk step had removed ovw1 - and the tunnel stayed without a device, VPN-OWN-065 all_dead, until ~484 s): the
    restart of a peer whose device is GONE from the kernel is the full build of the desired state (ov_plan.build: a diff - only the
    missing pieces: link add, private key, peer, addresses, MTU, up, routes), code VPN-OWN-376, 'rebuild': True. The device present or
    the kernel unread = the restart steps as before (peer remove + set on the same interface)."""
    if isinstance(desired, dict) and dev_gone(observed, peer['dev']):
        plan = build(desired, observed, fail_closed)
        plan['code'] = C('OWN-TUNNEL-REBUILD')
        plan['rebuild'] = True
        return plan
    return restart_steps(peer, seconds)


WARM_DEV ='ovwp1'  # the background check's throw-away interface: NOT matched by ov_kernel.DEV (ovw[0-9]{1,2}), so the kill
#                     switch, the plans and the status never see it, and it carries no address, route or rule


def warm_steps(dev, server):
    """Owner 23.11, the background check of a spare WireGuard server (lesson: a light probe by handshake): a throw-away
    interface with ONE peer (the spare server, allowed 0.0.0.0/0 so the handshake starts through keepalive) and nothing else -
    no address, no route, no rule, no traffic of ours; ov_main polls its handshake and removes it (warm_down). `server` = a
    model server {id, identity, pub, host, port, keepalive, psk}; the key goes through stdin (never argv)."""
    p = {'dev': dev, 'server': server['id'], 'pub': server['pub'], 'host': server.get('host'), 'port': server.get('port'),
         'keepalive': server.get('keepalive'), 'psk': server.get('psk')}
    argv, stdin = _peer_add(dev, p)
    steps = [_cmd(['ip', 'link', 'add', 'dev', dev, 'type', 'wireguard'], undo=['ip', 'link', 'del', 'dev', dev]),
             _cmd(['wg', 'set', dev, 'private-key', '/dev/stdin'], 'key:' + server['identity']),
             _cmd(argv + ['allowed-ips', '0.0.0.0/0'], stdin),
             _cmd(['ip', 'link', 'set', 'dev', dev, 'up'], undo=['ip', 'link', 'set', 'dev', dev, 'down'])]
    for i, s in enumerate(steps):
        s['phase'] = 'warm'
        s['n'] = i + 1
    return {'code': C('OWN-WARM-OK'), 'steps': steps, 'texts': {}}


TEST_DEV = 'ovwp2'  # a12-110: the continuous test's throw-away interface (like WARM_DEV: never matched by ov_kernel.DEV)


def test_steps(dev, servers):
    """a12-110 (owner 30.11 ~16:30): the continuous test while every member of the pair is dead - ONE throw-away interface with a peer
    for every server of the batch (same identity: one key), nothing else (no address, no route, no rule, no traffic of ours); every peer's
    persistent keepalive starts its handshake when the link comes up and WireGuard repeats the initiation every 5 s. The first peer is
    allowed 0.0.0.0/0 like the background check, each other one its own TEST-NET-1 /32 (192.0.2.n - documentation addresses, never routed;
    the allowed-ips of two peers never overlap). ov_main reads the handshakes and removes it (warm_down). `servers` = model servers
    {id, identity, pub, host, port, keepalive, psk}; the key goes through stdin (never argv)."""
    steps = [_cmd(['ip', 'link', 'add', 'dev', dev, 'type', 'wireguard'], undo=['ip', 'link', 'del', 'dev', dev]),
             _cmd(['wg', 'set', dev, 'private-key', '/dev/stdin'], 'key:' + servers[0]['identity'])]
    for i, server in enumerate(servers):
        p = {'dev': dev, 'server': server['id'], 'pub': server['pub'], 'host': server.get('host'), 'port': server.get('port'),
             'keepalive': server.get('keepalive'), 'psk': server.get('psk')}
        argv, stdin = _peer_add(dev, p)
        steps.append(_cmd(argv + ['allowed-ips', '0.0.0.0/0' if i == 0 else '192.0.2.%d/32' % i], stdin))
    steps.append(_cmd(['ip', 'link', 'set', 'dev', dev, 'up'], undo=['ip', 'link', 'set', 'dev', dev, 'down']))
    for i, s in enumerate(steps):
        s['phase'] = 'test'
        s['n'] = i + 1
    return {'code': C('OWN-TEST-START'), 'steps': steps, 'texts': {}}


def warm_down(dev):
    """argv that removes the background check's interface (no error when it is already gone: the caller ignores rc)."""
    return ['ip', 'link', 'del', 'dev', dev]


def check_secrets(plan, secrets):
    """None, or VPN-OWN-019 when any secret value appears in an argv (or an undo argv) or in a text."""
    values = [v for v in (secrets or {}).values() if isinstance(v, str) and v]
    for s in plan['steps']:
        argvs = [s.get('argv') or []] + ([s['undo']['argv']] if s.get('undo') else [])
        for argv in argvs:
            for a in argv:
                for v in values:
                    if v in a:
                        return C('OWN-SECRET-IN-ARGV')
    for t in plan['texts'].values():
        for v in values:
            if v in t:
                return C('OWN-SECRET-IN-ARGV')
    return None


# --------------------------------------------------------------------------------------------------------------------
# GL hand-off (GL's own settings only; GL files are never patched)
# --------------------------------------------------------------------------------------------------------------------

# owner 23.11 (stage V part A): GL's own failover. /etc/hotplug.d/iface/99-vpn-client-tunnel-switch reacts to an ifdown of wgclient* /
# ovpnclient* and calls vpn-failover-trigger.sh -> tunnel-switch.sh; the module's own hand-off (ifdown of GL's clients) would start it
# and GL would walk the servers next to the module. While the mode is on the file is moved out of the hotplug directory (flash, so a
# power cut keeps it neutral until the return to GL puts it back) - first step of the hand-off, first step of the return.
# a12-106: the iptables / ip6tables fallback of the init's guard (homensai-ov.init ov_guard_ipt, used when nft refuses the guard; its mark
# <ram>/guard-ipt): the module's guard_lift removes its two chains with this text; rc 1 = a chain is still there (the lift is repeated)
GUARD_IPT_MARK = 'guard-ipt'
GUARD_IPT_LIFT = ('for t in iptables ip6tables; do '
                  'while $t -w -D INPUT -j hv_ov_guard 2>/dev/null; do :; done; '
                  'while $t -w -D FORWARD -j hv_ov_guard_fwd 2>/dev/null; do :; done; '
                  'for c in hv_ov_guard hv_ov_guard_fwd; do $t -w -F $c 2>/dev/null; $t -w -X $c 2>/dev/null; done; done; '
                  'for t in iptables ip6tables; do for c in hv_ov_guard hv_ov_guard_fwd; do $t -w -n -L $c >/dev/null 2>&1 && exit 1; done; done; '
                  'exit 0')


GL_HOTPLUG = '/etc/hotplug.d/iface/99-vpn-client-tunnel-switch'
GL_NEUTRAL = '/etc/homensai-ov/gl-neutral/99-vpn-client-tunnel-switch'
# a12-107 (stand -105 E4, 29.11 ~11:02: a power cut right after the hand-off left the UBIFS overlay with a dead directory entry -> the whole
# overlay read-only at every boot): GL's file lives in the firmware's read-only lower layer (squashfs). A RENAME of such a file through
# overlayfs (`mv`) asks the upper filesystem for RENAME_WHITEOUT, and UBIFS of kernel 5.4 writes that whiteout's directory entry before
# its inode (the fix «ubifs: Rename whiteout atomically» came with Linux 5.18): a power cut in between leaves «dead directory entry
# ... error -2» and UBIFS turns read-only. So GL's file is never renamed any more: COPIED into the neutral folder (temporary name ->
# rename inside the module's own folder, every step synced), then UNLINKED (overlayfs makes that whiteout by mknod in its work dir +
# a plain rename - the journalled path that has no such window), synced again. The return renames the module's own copy (never in the
# lower layer: a plain rename over the whiteout) back and syncs. Facts and records are unchanged (GL's path absent = taken, the neutral
# file = the record). The other GL paths on flash the module changes: GL's cron file (never touched any more, FULL_LIB cron_off), the
# init links of rc.d (unlinked / symlinked: no RENAME_WHITEOUT), uci commit of GL's configs (a new temporary file renamed over the config).
# critic 107 L-2: each `sync` is `sync -f <the touched file / folder>` (only the filesystem that holds it: a slow USB stick never stalls the
# hand-off; a BusyBox without it, or a failure, falls back to the plain `sync`). L-1: a `.new` left by a cut is removed by the init's start.
def _fsync(path):
    return '{ sync -f %s 2>/dev/null || sync; }' % path


_HP_OFF = ('mkdir -p /etc/homensai-ov/gl-neutral && if [ -e %s ]; then cp -p %s %s.new && %s && mv -f %s.new %s && %s && rm -f %s && %s; fi'
           % (GL_HOTPLUG, GL_HOTPLUG, GL_NEUTRAL, _fsync(GL_NEUTRAL + '.new'), GL_NEUTRAL, GL_NEUTRAL, _fsync(GL_NEUTRAL), GL_HOTPLUG,
              _fsync(GL_HOTPLUG.rsplit('/', 1)[0])))
_HP_ON = 'if [ -e %s ]; then mv %s %s && %s; fi' % (GL_NEUTRAL, GL_NEUTRAL, GL_HOTPLUG, _fsync(GL_HOTPLUG))


# a12-72e, owner 24.11 08:20 («Если что-то в GL мешает, забирай на себя, а в GL отключай, оптимизируй»;
# private/ownvpn/DECISION-GL-TAKEOVER-20261124.ru.md, inventory private/ownvpn/TAKEOVER-72E.ru.md): GL's route-policy runtime. `vpn-client
# stop` is a no-op on GL 4.11.0 (its init has start/boot only), so after the hand-off GL's /usr/bin/rtp2.sh machinery stayed: the mangle
# chains ROUTE_POLICY / TUNNEL*_ROUTE_POLICY marking every LAN packet, the ip rules 6000/9910/9920, the DNS conntrack zones (stage V O2),
# the nat policy_redirect and one dnsmasq pair per GL client (10 processes on the stand). GL's own switch turns it off: the option
# route_policy.global.enabled='0' + one run of rtp2.sh (its do_clean / process_global path: chains, ip rules, per-client dnsmasq gone).
# Then the RAM marker /tmp/run/vpn-client-booted goes: without it every later rtp2.sh run exits at once (GL UI, a `vpn-client restart`, the
# product's lane_apply) - the state GL is in after a boot with vpn-client disabled anyway. Taken only when the option was '1' (anything
# else: GL's policy was off already, nothing to take). Back: the option as it was, the marker when it was there, then `vpn-client start`
# (= rtp2.sh) of the return rebuilds GL's rules. `not_reload_network`: no `network reload` (rtp2's own boot form).
GL_BOOTED = '/tmp/run/vpn-client-booted'
GL_RTP = '/usr/bin/rtp2.sh'
_RTP_SET = 'uci set route_policy.global.enabled=%s && uci commit route_policy || exit 1; '  # no quote: the Lua executor refuses a ' in argv
# Nano a72e p1 X1: a failing rtp2.sh fails the step (the hand-off rolls back to GL; the healer says ok=false and retries), the marker stays
# a12-97 (A1, the internal design notes §1; stand -95 07:15 / -96 11:26): rtp2.sh runs GL's setup_instance_via.lua
# FIRST, and after a return to GL it set route_policy.global.enabled back to '1' (GL's own fallback kill switch @default[0].enabled=0 asks
# for it) - the run then BUILT GL's chains and jumps instead of cleaning them and the option stayed '1'. Every route_policy `enabled` the
# module had at '0' right before the run (the global switch, each GL VPN rule the item `rules` switched off) is read before (`uci -X show`:
# named sections, no @ forms) and pinned to '0' again right after it; the bodies rtp2.sh built are the hooks item's (FULL_LIB body_off).
_RP_ZERO = r'z=$(uci -q -X show route_policy 2>/dev/null | sed -n "s/^\(route_policy[.][A-Za-z0-9_]*[.]enabled\)=.0.$/\1/p"); '
_RP_PIN = 'for k in route_policy.global.enabled $z; do uci set $k=0 || exit 1; done; uci commit route_policy || exit 1; '
RTP_OFF = (_RTP_SET % '0') + ('if [ -f %s ]; then %s%s not_reload_network || exit 1; %sfi; rm -f %s'
                              % (GL_BOOTED, _RP_ZERO, GL_RTP, _RP_PIN, GL_BOOTED))
# F80-2: the same when the marker may be gone already - the undo of a rolled-back return runs RTP_OFF while GL's rules are still on (GL's
# cleaner then keeps its client instances: network.rt_<client>, the ip rules 6000) and removes the marker, so the RTP_OFF of the second
# hand-off never ran the cleaner again: the leftovers of the stand -79 15:16. A failure keeps the marker (the healer retries).
RTP_OFF_AGAIN = (_RTP_SET % '0') + ('if [ -x %s ]; then mkdir -p /tmp/run && touch %s || exit 1; %s%s not_reload_network || exit 1; %sfi; '
                                    'rm -f %s' % (GL_RTP, GL_BOOTED, _RP_ZERO, GL_RTP, _RP_PIN, GL_BOOTED))
_BOOT_MARK = 'mkdir -p /tmp/resolv.conf.d /tmp/hosts.vpn && touch %s' % GL_BOOTED  # what `vpn-client boot` does before rtp2.sh


# a12-73 stand (24.11 23:40, MT3000 GL 4.11): with GL's route policy off and every GL VPN rule off, GL's VPN rules in uci network stayed
# (novpn_to_main 6000, vpn_leak_block 9910, vpn_block_*_leak 9920, main_static_net 800) and `network reload` kept them in the kernel: a
# GL kill switch under ours (9920 = every LAN packet our routes do not carry is dropped - the user setting «no kill switch» could
# never act) and GL's route copies into table 9910. «Свой VPN» = GL's VPN off ENTIRELY: these sections go to the module's neutral file
# (taken once: a second take keeps the first copy) and come back exactly at the return, before GL's VPN service starts.
GL_NETRULES = '/etc/homensai-ov/gl-neutral/network-rules'
NETRULES_OFF = r'''f=/etc/homensai-ov/gl-neutral/network-rules
mkdir -p /etc/homensai-ov/gl-neutral
uci -q show network | grep -E '^network\.(novpn_to_main|vpn_leak_block|vpn_block_[A-Za-z0-9_]+_leak|main_static_net)[.=]' > "$f.now"
touch "$f" || exit 1
for s in $(sed -n 's/^network\.\([A-Za-z0-9_]*\)=rule$/\1/p' "$f.now"); do
  grep -q "^network\.$s=" "$f" || grep -E "^network\.$s[.=]" "$f.now" >> "$f" || exit 1
  uci -q delete "network.$s"
done
rm -f "$f.now"
uci commit network
'''
NETRULE_SEC = re.compile(r'(?:novpn_to_main|vpn_leak_block|vpn_block_[A-Za-z0-9_]+_leak|main_static_net)\Z')  # = the grep of NETRULES_OFF


def netrule_sec(n):
    """Is `n` a GL uci network VPN rule section the mode takes (= the grep of NETRULES_OFF)?"""
    return isinstance(n, str) and NETRULE_SEC.match(n) is not None


NETRULES_ON = r'''f=/etc/homensai-ov/gl-neutral/network-rules
if [ -s "$f" ]; then
  sed 's/^/set /' "$f" | uci batch && uci commit network && rm -f "$f" && ubus call network reload || exit 1
fi
rm -f "$f"
'''

# Nano a73-netrules X1: the healer takes the sections GL wrote again (the first copy in the neutral file stays) and reloads
NETRULES_HEAL = NETRULES_OFF + 'ubus call network reload\n'


def rtp_on(booted, run):
    """GL's route policy back: the option '1', the marker when GL had it, rtp2.sh only when `run` (the rollback of the hand-off; the
    return to GL leaves the rebuild to its own `vpn-client start`)."""
    tail = (_BOOT_MARK + ((' && %s not_reload_network' % GL_RTP) if run else '')) if booted else 'true'
    return (_RTP_SET % '1') + tail


TAKE_ITEMS = ('hotplug', 'links', 'auto', 'clients', 'rules', 'rtp', 'marker', 'netrules', 'iprules', 'hooks', 'fwrule', 'cron', 'services',
              'leftovers')  # a12-84: the last five = FULL_ITEMS (GL's VPN off COMPLETELY, see FULL_LIB)
# -73 indep (owner 24.11 ~15:15, «забирать всё у GL»): «Свой VPN» switches GL's VPN off ENTIRELY - besides the -72e items every GL VPN rule
# that is on (route_policy.<rule>.enabled='1') is switched off (the GL pages show GL's VPN off; the module's import takes disabled rules as
# data - ov_import._rules). The copy keeps their names ('rules', also when the list is empty: then a rule switched on later in GL is a
# drift the healer takes again); the return switches exactly those on again BEFORE `vpn-client start` rebuilds GL's rules.
RULE_SEC = re.compile(r'(?:@rule\[[0-9]{1,3}\]|[A-Za-z0-9_]{1,40})\Z')


def rules_text(names, value):
    """The `uci batch` text that sets route_policy.<rule>.enabled of `names` to value ('0' / '1'), then commits."""
    return ''.join("set route_policy.%s.enabled='%s'\n" % (n, value) for n in names or [] if RULE_SEC.match(n)) + 'commit route_policy\n'


def rules_on(sections):
    """The route_policy rules GL has switched on now (`uci show route_policy` parsed), sorted; names outside RULE_SEC are skipped. An
    anonymous rule (GL 4.11 prints `route_policy.@rule[n]`, ov_uci names it anon_rule_<n>) goes back to `@rule[n]` - the form `uci set`
    understands (positional: GL's rule list must not be reordered between the hand-off and the return - INDEP-73 risk)."""
    out = []
    for s in sections or []:
        n = s.get('.name') if s.get('.type') == 'rule' and s.get('enabled') == '1' else None
        if isinstance(n, str):
            m = re.match(r'anon_rule_([0-9]{1,3})\Z', n)
            n = '@rule[%d]' % int(m.group(1)) if m else n
            if RULE_SEC.match(n):
                out.append(n)
    return sorted(out)


def rules_via(sections):
    """Nano indep p3 X3: {rule (uci form): its GL client} of the rules GL has switched on now - the return checks that `@rule[n]` still
    names the same rule (GL's anonymous sections are positional) before it switches it on again."""
    out = {}
    for s in sections or []:
        n = s.get('.name') if s.get('.type') == 'rule' and s.get('enabled') == '1' else None
        v = s.get('via')
        if isinstance(n, str) and isinstance(v, str) and (ov_import.GL_WG_CLIENT.match(v) or ov_import.GL_OVPN_CLIENT.match(v)):
            m = re.match(r'anon_rule_([0-9]{1,3})\Z', n)
            n = '@rule[%d]' % int(m.group(1)) if m else n
            if RULE_SEC.match(n):
                out[n] = v
    return out


def rules_lan(sections):
    """F80-1: the GL clients that carry the LAN's main traffic (the rules on now without a source / destination restriction)."""
    out = []
    for s in sections or []:
        v = s.get('via') if s.get('.type') == 'rule' and s.get('enabled') == '1' else None
        if isinstance(v, str) and (ov_import.GL_WG_CLIENT.match(v) or ov_import.GL_OVPN_CLIENT.match(v)) and \
                ov_import._rule_shape(s) == 'pair' and v not in out:
            out.append(v)
    return sorted(out)


def gl_carriers(b):
    """F80-1: the GL clients the LAN goes through after the return: the copy's 'lan' (rules_lan); a copy of an older build: the clients of
    every taken rule."""
    v = b.get('lan') if isinstance(b, dict) else None
    if not isinstance(v, list) or not v:
        rv = b.get('rules_via') if isinstance(b, dict) else None
        v = list(rv.values()) if isinstance(rv, dict) else []
    return sorted({i for i in v if isinstance(i, str) and (ov_import.GL_WG_CLIENT.match(i) or ov_import.GL_OVPN_CLIENT.match(i))})


# F80-1 (stand -79 25.11 12:45, LAN dead 44 s at «Наш VPN» -> GL): «netifd says a client is up» is no proof that the LAN has a way out
# through GL. The client that carries the LAN (GL's wgclient2, still walking its server list) came up 44 s after our tunnels were gone,
# and GL's kill switch (9910 / 9920) held the LAN shut meanwhile. The last step before GL's hotplug and our teardown waits - our tunnels and
# our kill switch stand untouched, the LAN keeps running through them - until every carrier has (1) the default route in its table,
# (2) the ip rule mark -> table, (3) GL's firewall with its device (forward + NAT) and the mark rule of its tunnel, and GL's own scripts
# (rtp2.sh, a firewall reload) are quiet, GL_PATH_HOLD times in a row. fw3 = iptables, fw4 = nft; an unknown firewall (neither tool
# there) is not judged, a tool that is there but fails (xtables lock, rc != 0, no fw4 table) is the miss fwfail, never «ready». After
# GL_PATH_WAIT s the return goes on as before and says what was missing (VPN-OWN-162 / 058 lan_path): the owner's «GL управляет» never
# hangs on a dead GL server. The step only reads; under the iptables backend it puts our own jumps back when a firewall reload of GL drops
# them (the daemon does not tick while the return runs). No ' in the text (the Lua executor refuses it in argv).
GL_PATH_WAIT = 80
GL_PATH_HOLD = 3
_PATH_FILE = re.compile(r'[A-Za-z0-9_./-]+\Z')
_GL_PATH = (
    'u() { cut -d. -f1 /proc/uptime; }; '
    'c() { t=$(ip -4 route show table all 2>/dev/null | sed -n "s/^default .*dev $1 .*table \\([0-9][0-9]*\\).*/\\1/p" | head -n 1); '
    '[ -n "$t" ] || { echo table; return; }; '
    'm=$(ip -4 rule show 2>/dev/null | sed -n "s/^.*fwmark \\(0x[0-9a-f]*\\)\\/0x[0-9a-f]* lookup $t *$/\\1/p" | head -n 1); '
    '[ -n "$m" ] || { echo rule; return; }; '
    'p=; fw=; if command -v iptables >/dev/null 2>&1; then fw=nat; p=$(iptables -w 5 -t nat -S POSTROUTING 2>/dev/null) || fw=fwfail; fi; '
    'case "$p" in *zone_*) '
    'case "$p" in *"-o $1 "*) ;; *) echo nat; return;; esac; '
    'iptables -w 5 -S 2>/dev/null | grep -q -e "_dest_ACCEPT -o $1 .*-j ACCEPT" || { echo forward; return; }; '
    'iptables -w 5 -t mangle -S 2>/dev/null | grep -q -e "_ROUTE_POLICY .*--set-xmark $m/" || { echo mark; return; };; '
    '*) if command -v nft >/dev/null 2>&1; then n=$(nft list table inet fw4 2>/dev/null) || { echo fwfail; return; }; '
    'echo "$n" | grep -q "\\"$1\\"" || { echo nat; return; }; elif [ -n "$fw" ]; then echo $fw; return; fi;; esac; }; '
    'b=$(u); k=0; r=0; while :; do @HOOK@miss=; late=; '
    'for i in @IFS@; do x=$(c $i); [ -z "$x" ] || { miss="$miss,$i:$x"; [ "$x" != table ] || late="$late,$i"; }; done; '
    '[ ! -e /tmp/run/rtp2.lock ] || miss="$miss,rtp2"; '
    'ps w 2>/dev/null | grep -q -e "[f]w3 " -e "[r]tp2[.]sh i" && miss="$miss,firewall"; '
    'if [ -z "$miss" ]; then k=$((k+1)); else k=0; fi; s=$(($(u)-b)); '
    '[ $k -ge @HOLD@ ] && { r=1; break; }; [ $s -ge @WAIT@ ] && break; sleep 1; done; '
    'echo "ready=$r seconds=$s late=${late#,} miss=${miss#,}" >"@FILE@"; [ -x ' + GL_RTP + ' ]; exit 0')


def gl_path_step(b, observed, path_file):
    """F80-1: the step «GL's way for the LAN is built» of the return, or None (no carrier known / no place for the answer)."""
    ifs = gl_carriers(b)
    if gl_rtp(b) is None or not ifs or not isinstance(path_file, str) or not _PATH_FILE.match(path_file):
        return None
    ipt = isinstance(observed, dict) and observed.get('ipt_present') is True
    hook = ('(iptables -w 5 -t nat -S %s && { %s; }) >/dev/null 2>&1; ' % (IPT_POST, IPT_HOOKS[2])) if ipt else ''
    text = _GL_PATH.replace('@HOOK@', hook).replace('@IFS@', ' '.join(ifs)).replace('@HOLD@', str(GL_PATH_HOLD))
    st = _cmd(['sh', '-c', text.replace('@WAIT@', str(GL_PATH_WAIT)).replace('@FILE@', path_file)])
    st['ok_rc'] = [0, 127]  # a wait cut by the command deadline never fails the return
    return st


def gl_path_read(text):
    """The answer of the step -> {'ready': bool, 'seconds': int, 'late': [GL clients], 'miss': str} or None."""
    m = re.match(r'ready=([01]) seconds=([0-9]{1,6}) late=([a-z0-9,]*) miss=([a-z0-9,:]*)\s*\Z', text if isinstance(text, str) else '')
    if not m:
        return None
    return {'ready': m.group(1) == '1', 'seconds': int(m.group(2)), 'late': [x for x in m.group(3).split(',') if x], 'miss': m.group(4)}


# owner 26.11 (14) «держать блокировку до подтверждённого VPN GL» (setting hold_gl, default on): after the return to GL the module's
# block stays until GL's VPN is CONFIRMED for one GL client: the same «GL's way for the LAN» as F80-1 (_GL_PATH c(): the default route
# in its table, the ip rule mark -> table, GL's firewall NAT + forward for its device and the mark rule of its tunnel) AND an answer
# through its tunnel (ping bound to the device, router-originated: our block holds only the LAN). No time limit: checked again until
# it holds or the owner releases the block. One run -> "ready=<client or -> miss=<client:what,...>"; what = table | rule | nat |
# forward | mark | fwfail | probe. No ' in the text (the Lua executor refuses it in argv).
_GL_HOLD = _GL_PATH[:_GL_PATH.index('b=$(u); k=0;')] + (
    'r=; miss=; for i in @IFS@; do x=$(c $i); if [ -z "$x" ]; then for a in @TARGETS@; do '
    'if ping -c 1 -W 1 -I $i $a >/dev/null 2>&1; then r=$i; break; fi; done; [ -n "$r" ] && break; x=probe; fi; '
    'miss="$miss,$i:$x"; done; echo "ready=${r:--} miss=${miss#,}"; exit 0')
_IPV4 = re.compile(r'(?:25[0-5]|2[0-4][0-9]|1?[0-9]?[0-9])(?:\.(?:25[0-5]|2[0-4][0-9]|1?[0-9]?[0-9])){3}\Z')


def gl_hold_devs(b, names=None):
    """(14): the GL clients whose confirmation ends the hold: the carriers of the LAN, the clients up at the copy, the ones GL starts by
    itself; none known (an emergency copy) -> every GL client that exists (names). Valid names only, sorted, unique."""
    ok = lambda i: isinstance(i, str) and (ov_import.GL_WG_CLIENT.match(i) or ov_import.GL_OVPN_CLIENT.match(i))  # noqa: E731
    out = set(i for i in gl_carriers(b) + list(b.get('up') or []) + gl_auto_clients(b) if ok(i)) if gl_backup_ok(b) else set()
    if not out:
        out = set(i for i in names or [] if ok(i))
    return sorted(out)


def gl_hold_none(b, names):
    """a12-83 R82-03: why holding our block until GL's VPN would wait for nothing -> 'none' (GL has no VPN client at all: names = the GL
    clients that exist now), 'off' (the copy: GL brings none up by itself - no GL rule took the LAN through a client, none was up at the
    hand-off, every autostart is '0') or None (hold: GL brings one up, or it is not known - an unreadable list, an emergency copy)."""
    if not isinstance(names, list):
        return None
    ok = lambda i: isinstance(i, str) and (ov_import.GL_WG_CLIENT.match(i) or ov_import.GL_OVPN_CLIENT.match(i))  # noqa: E731
    if not any(ok(n) for n in names):
        return 'none'
    if gl_backup_ok(b) and not gl_hold_devs(b, []):
        return 'off'
    return None


def gl_hold_cmd(devs, targets):
    """(14): the argv of one confirmation check, or None (no GL client or no IPv4 probe target to check with)."""
    ifs = [i for i in devs or [] if isinstance(i, str) and (ov_import.GL_WG_CLIENT.match(i) or ov_import.GL_OVPN_CLIENT.match(i))]
    tg = [a for a in targets or [] if isinstance(a, str) and _IPV4.match(a)][:2]
    if not ifs or not tg:
        return None
    return ['sh', '-c', _GL_HOLD.replace('@IFS@', ' '.join(ifs)).replace('@TARGETS@', ' '.join(tg))]


def gl_hold_budget(devs, targets):
    """Nano n82mode X3: the deadline (s) of one confirmation check. The generic ~10 s command deadline cut the check when two dead GL
    clients came before the live one (2 x 2 pings of -W 3) - never confirmed, the LAN blocked until the button. Now every ping waits
    1 s (-W 1), the first confirmed client ends the run, and the run has its own budget: 5 s of structure checks + 2 s per ping."""
    ifs = [i for i in devs or [] if isinstance(i, str) and (ov_import.GL_WG_CLIENT.match(i) or ov_import.GL_OVPN_CLIENT.match(i))]
    tg = [a for a in targets or [] if isinstance(a, str) and _IPV4.match(a)][:2]
    return 5 + 2 * len(ifs) * len(tg)


def gl_hold_read(text):
    """(14): the answer of the check -> {'ready': GL client or None, 'miss': str} or None (unreadable)."""
    m = re.match(r'ready=([a-z0-9-]{1,20}) miss=([a-z0-9,:]*)\s*\Z', text if isinstance(text, str) else '')
    if not m:
        return None
    return {'ready': None if m.group(1) == '-' else m.group(1), 'miss': m.group(2)}


def rules_on_script(names, via):
    """Nano indep p3 X3: the return switches a rule on only when it still goes through the same GL client (a reordered / recreated
    anonymous rule is left as it is - the check «GL before == after» then names it: VPN-OWN-158 items=rules). No quote of ' (the Lua
    executor refuses it in argv); the uci keys are double-quoted (no glob of @rule[n])."""
    out = []
    for n in names or []:
        v = (via or {}).get(n)
        if RULE_SEC.match(n) and isinstance(v, str) and (ov_import.GL_WG_CLIENT.match(v) or ov_import.GL_OVPN_CLIENT.match(v)):
            out.append('[ "$(uci -q get "route_policy.%s.via")" = "%s" ] && uci set "route_policy.%s.enabled=1"; ' % (n, v, n))
    return ''.join(out) + 'uci commit route_policy'


def gl_backup(network_sections, links, up, hotplug=False, rtp=None, rules=None, via=None, init=True, lan=None, full=False):
    """What the hand-off changes, recorded before the first change. clients = GL VPN client interfaces with their `auto`
    value (None = the option is absent); links = /etc/rc.d/[SK]??vpn-client names; up = GL clients up now.
    a12-72e: rtp = {'enabled': route_policy.global.enabled as read, 'booted': the marker exists} when the module takes GL's route
    policy (the setting gl_takeover 'on'); kept in the copy as 'rtp' only when the option was '1' (else nothing to take).
    -73 indep: rules = the GL VPN rules switched on now (rules_on) when the module takes GL's VPN entirely (gl_takeover 'on'); None = not
    taken (setting off / route_policy unreadable).
    a12-84: full = the rest of GL's VPN family is taken too (FULL_ITEMS: hooks, fwrule, cron, services, leftovers; the exact state before
    lies in the module's neutral folder on flash, see FULL_LIB) - kept in the copy as 'full': True."""
    clients = []
    for s in network_sections or []:
        name = s.get('.name')
        if s.get('.type') == 'interface' and isinstance(name, str) and s.get('proto') in ('wgclient', 'ovpnclient') and (
                ov_import.GL_WG_CLIENT.match(name) or ov_import.GL_OVPN_CLIENT.match(name)):
            auto = s.get('auto')
            clients.append({'iface': name, 'auto': auto if auto in ('0', '1') else None})
    clients.sort(key=lambda c: c['iface'])
    names = [c['iface'] for c in clients]
    b = {'schema': 1, 'clients': clients,
         'links': sorted(l for l in links or [] if isinstance(l, str) and LINK.match(l)),
         'up': sorted(i for i in up or [] if i in names), 'hotplug': hotplug is True}
    if isinstance(rtp, dict) and rtp.get('enabled') == '1':
        b['rtp'] = {'enabled': '1', 'booted': rtp.get('booted') is True}
    if init is False:  # -73 indep (full replacement of GL's VPN): GL's VPN service script is gone - nothing to stop / start
        b['init'] = False
        b['links'] = []
    if isinstance(rules, list):
        b['rules'] = sorted(n for n in rules if isinstance(n, str) and RULE_SEC.match(n))
        if isinstance(via, dict):  # Nano indep p3 X3: the client of every taken rule, checked by the return
            b['rules_via'] = {n: via[n] for n in b['rules'] if isinstance(via.get(n), str)}
        if isinstance(lan, list) and lan:  # F80-1: the clients that carry the LAN (the return waits for their way out)
            b['lan'] = sorted(lan)
    if full is True:
        b['full'] = True
    return b


def gl_rules(b):
    """-73 indep: the GL VPN rules the copy switched off ([] = none were on, the item is still watched) or None (not taken)."""
    r = b.get('rules') if isinstance(b, dict) else None
    return [n for n in r if isinstance(n, str) and RULE_SEC.match(n)] if isinstance(r, list) else None


def gl_rtp(b):
    """The route-policy item of a copy: {'enabled': '1', 'booted': bool} or None (not taken: older copy, setting off, policy off)."""
    r = b.get('rtp') if isinstance(b, dict) else None
    if isinstance(r, dict) and r.get('enabled') == '1' and isinstance(r.get('booted'), bool):
        return r
    return None


def gl_backup_ok(b):
    return (isinstance(b, dict) and b.get('schema') == 1 and isinstance(b.get('clients'), list)
            and isinstance(b.get('links'), list) and isinstance(b.get('up'), list))


def gl_backup_emergency(init):
    """A81-08 (Fable review of -81): the copy of the EMERGENCY return to GL - only by the owner's button «Вернуть управление GL» when
    neither copy of GL reads (VPN-OWN-225). What the hand-off changed is unknown, so it gives GL back what does not need the copy:
    GL's failover hotplug and its uci network VPN rules (both parked in /etc/homensai-ov/gl-neutral: put back only when there), GL's VPN
    service enabled and started (init = /etc/init.d/vpn-client exists; `enable` makes GL's own rc.d links); the clients' `auto` values
    and GL's route-policy rules are NOT touched (unknown: the owner checks the GL VPN page). No client was «up» -> the route wait takes
    the default route (as for a copy with no GL client up)."""
    b = {'schema': 1, 'clients': [], 'links': ['S95vpn-client'] if init else [], 'up': [], 'hotplug': True, 'rules': [],
         'emergency': True}
    if not init:
        b['init'] = False
    return b


def gl_ovpn_returns(b):
    """a12-73 stand (25.11 00:10: the return to GL rolled back - GL's ovpnclient3 got AUTH_FAILED at 187.13.8.104 while OUR OpenVPN
    process was still logged in at the same host; NordVPN refuses a second OpenVPN session of the account there): does the return start
    a GL OpenVPN client (one was up at the copy, or one GL brings up by itself)? Then our OpenVPN processes stop BEFORE GL's start."""
    return any(ov_import.GL_OVPN_CLIENT.match(i) for i in list(b['up']) + gl_auto_clients(b))


# a12-97 (C1, ANALYSIS-95-RETURN-REENABLE §3; stand -95 07:11, -96 11:26): the enable stops GL's OpenVPN client (gl_off_steps) and the
# provider keeps its session a while (no exit notification arrives) - our first login 4 s later at the SAME host was refused
# (AUTH_FAILED -> the account pause 300 s -> VPN-OWN-126, no OpenVPN for 5 min). The hosts GL's running OpenVPN clients use are read right
# before the hand-off (sh -s, read-only): the --remote of the process, the remote lines of its --config and of the profile uci names for
# it (network.<client>.config -> ovpnclient.<section>.path; GL's store /etc/openvpn, /var/etc, /tmp only). One line per fact: `D <client>`,
# `R <host>`, `E` = complete. ov_main.gl_cool_write keeps them for ov_ovpn (glcool).
GL_OVPN_READ = r'''R=${HV_ROOT:-}
for p in $(pidof openvpn 2>/dev/null); do
  a=$(tr '\0' '\n' <"$R/proc/$p/cmdline" 2>/dev/null) || continue
  d=$(printf '%s\n' "$a" | awk 'p { print; exit } $0 == "--dev" { p = 1 }')
  case "$d" in ovpnclient[1-9]*) ;; *) continue ;; esac
  case "$d" in *[!a-z0-9]*) continue ;; esac
  echo "D $d"
  printf '%s\n' "$a" | awk 'p { print "R " $0; p = 0; next } $0 == "--remote" { p = 1 }'
  c=$(printf '%s\n' "$a" | awk 'p { print; exit } $0 == "--config" { p = 1 }')
  s=$(uci -q get "network.$d.config")
  u=
  [ -z "$s" ] || u=$(uci -q get "ovpnclient.$s.path")
  for f in "$c" "$u"; do
    case "$f" in /etc/openvpn/*|/var/etc/*|/tmp/*) ;; *) continue ;; esac
    case "$f" in *..*) continue ;; esac
    [ -f "$R$f" ] || continue
    sed -n 's/^[[:space:]]*remote[[:space:]][[:space:]]*\([^[:space:]#;]*\).*/R \1/p' "$R$f" | head -n 64
  done
done
echo E
'''
GL_HOSTS_MAX = 64
# a12-104 (stand -103 toggle82 «own off -> GL -> own on»: one GL OpenVPN process was still running when the enable reported «on» - the
# hand-off's `vpn-client stop` sent it SIGTERM at the very end of the gl-off plan and it sent its exit notification for ~5 s more): after
# the hand-off the enable looks for GL OpenVPN processes (any GL client, also one started after the copy was read - e.g. by a raise of the
# watch after a return, netifd brings a client up asynchronously) and waits for them to end; one still there after GL_GONE_WAIT s is
# killed (`sh -s kill`: each pid's command line is checked again right before its SIGKILL). One line per process `P <pid> <client>`,
# `E` = complete. No single quote in the text (ov_exec refuses one in an argv; this is stdin, kept clean anyway).
GL_OVPN_PIDS = r'''R=${HV_ROOT:-}
for p in $(pidof openvpn 2>/dev/null); do
  a=$(tr "\0" "\n" <"$R/proc/$p/cmdline" 2>/dev/null) || continue
  d=$(printf "%s\n" "$a" | awk "p { print; exit } \$0 == \"--dev\" { p = 1 }")
  case "$d" in ovpnclient[1-9]*) ;; *) continue ;; esac
  case "$d" in *[!a-z0-9]*) continue ;; esac
  echo "P $p $d"
  [ "$1" != kill ] || kill -9 "$p" 2>/dev/null
done
echo E
'''
GL_GONE_WAIT = 12  # s: GL's OpenVPN sends its exit notification after the SIGTERM of `vpn-client stop` (~5 s on the MT3000)
GL_GONE_POLL = 0.5


def gl_ovpn_pids(text):
    """The output of GL_OVPN_PIDS -> {'pids': [...], 'devs': [...]} (sorted, each once) or None (the read did not complete)."""
    lines = (text if isinstance(text, str) else '').split('\n')
    if 'E' not in lines:
        return None
    pids, devs = [], []
    for line in lines:
        m = re.match(r'P ([1-9][0-9]{0,6}) (\S+)\Z', line)
        if m and ov_import.GL_OVPN_CLIENT.match(m.group(2)):
            if m.group(1) not in pids:
                pids.append(m.group(1))
            if m.group(2) not in devs:
                devs.append(m.group(2))
    return {'pids': sorted(pids, key=int), 'devs': sorted(devs)}


def _gl_host_ok(h):
    """A host name / IPv4 text as GL's profile writes it: 1..253 of [A-Za-z0-9.-], first and last a letter or a digit."""
    return isinstance(h, str) and 1 <= len(h) <= 253 and re.match(r'[A-Za-z0-9.-]+\Z', h) is not None and h[0].isalnum() and \
        h[-1].isalnum() and h.isascii()


def gl_ovpn_hosts(text):
    """The output of GL_OVPN_READ -> {'devs': [GL OpenVPN clients running], 'hosts': [their hosts]} (sorted, each once, at most
    GL_HOSTS_MAX hosts) or None (the read did not complete)."""
    lines = (text if isinstance(text, str) else '').split('\n')
    if 'E' not in lines:
        return None
    devs, hosts = [], []
    for line in lines:
        v = line[2:].strip()
        if line[:2] == 'D ' and ov_import.GL_OVPN_CLIENT.match(v) and v not in devs:
            devs.append(v)
        elif line[:2] == 'R ' and _gl_host_ok(v) and v not in hosts and len(hosts) < GL_HOSTS_MAX:
            hosts.append(v)
    return {'devs': sorted(devs), 'hosts': sorted(hosts)}


def gl_auto_clients(b):
    """Fable F-M2: the GL clients that GL brings up by itself after the return (uci auto not '0'), copy order, not up."""
    return [c['iface'] for c in b['clients'] if c.get('auto') != '0' and c['iface'] not in b['up']]


def _uci_off(b):
    return ''.join("set network.%s.auto='0'\n" % c['iface'] for c in b['clients']) + 'commit network\n'


def _uci_on(b):
    out = []
    for c in b['clients']:
        if c.get('auto') is None:
            out.append('delete network.%s.auto\n' % c['iface'])
        else:
            out.append("set network.%s.auto='%s'\n" % (c['iface'], c['auto']))
    return ''.join(out) + 'commit network\n'


def gl_off_steps(b, again=False):
    """-> {'code', 'steps', 'texts'}: GL's client off by its own settings (run AFTER our tunnels carry the LAN). again (F80-2) = after a
    return to GL that rolled back: GL brought its autostart clients up too and its cleaner must run with every rule off, marker or not."""
    if not gl_backup_ok(b):
        return {'code': C('OWN-GL-BACKUP-BAD'), 'steps': [], 'texts': {}}
    steps, texts = [], {'uci:off': _uci_off(b), 'uci:on': _uci_on(b)}
    if b.get('hotplug') is not False:  # (Nano a72-5 X3: a copy without the key from an earlier build too: the step is idempotent) GL's failover trigger goes first: the ifdowns below must not start it
        steps.append(_cmd(['sh', '-c', _HP_OFF], undo=['sh', '-c', _HP_ON]))
    steps.append(_cmd(['uci', 'batch'], 'uci:off', ['uci', 'batch'], 'uci:on'))
    if b['links']:
        steps.append(_cmd(['/etc/init.d/vpn-client', 'disable'], undo=['/etc/init.d/vpn-client', 'enable']))
    if b.get('init') is not False:
        steps.append(_cmd(['/etc/init.d/vpn-client', 'stop'], undo=['/etc/init.d/vpn-client', 'start']))
    for i in b['up']:
        steps.append(_cmd(['ubus', 'call', 'network.interface.' + i, 'down'],
                          undo=['ubus', 'call', 'network.interface.' + i, 'up']))
    for i in gl_auto_clients(b) if again else []:
        st = _cmd(['ubus', 'call', 'network.interface.' + i, 'down'])
        st['ok_rc'] = [0, 4]
        steps.append(st)
    rl = gl_rules(b)
    if rl:  # -73 indep: every GL VPN rule that is on goes off (before GL's own switch: rtp2.sh then cleans with every rule off)
        texts.update({'uci:rules-off': rules_text(rl, '0'), 'uci:rules-on': rules_text(rl, '1')})
        steps.append(_cmd(['uci', 'batch'], 'uci:rules-off', ['uci', 'batch'], 'uci:rules-on'))
    r = gl_rtp(b)
    if r is not None:  # a12-72e: last - GL's clients are down, its route policy goes by its own switch (the undo rebuilds it)
        steps.append(_cmd(['sh', '-c', RTP_OFF_AGAIN if again else RTP_OFF], undo=['sh', '-c', rtp_on(r['booted'], True)]))
    if rl is not None or r is not None:  # a12-73 stand: GL's VPN rules in uci network go too (NETRULES_OFF; the undo puts them back)
        texts.update({'sh:netrules-off': NETRULES_OFF, 'sh:netrules-on': NETRULES_ON})
        steps.append(_cmd(['sh', '-s'], 'sh:netrules-off', ['sh', '-s'], 'sh:netrules-on'))
    if rl is not None or r is not None:
        # -73 indep (stage V -72e: in the mode GL's ip rules 800 / 6000 / 9910 / 9920 survived and 12-13 dnsmasq kept running): with every
        # GL VPN rule off, GL's own setup_instance_via.lua (run by rtp2.sh) stops its client instances in uci (network.rt_<client> rules
        # 6000, the dhcp dnsmasq instance of each client) and the global switch 0 removes its leak rules (800 / 9920) from uci - but
        # `rtp2.sh not_reload_network` never applies that to the kernel. One `network reload` (what GL's own rtp2.sh does without the
        # argument) makes the kernel follow GL's config. No undo: a failure here returns control to GL (cmd_enable -> restore, whose
        # `vpn-client start` = rtp2.sh rebuilds everything with its own network reload)
        steps.append(_cmd(['ubus', 'call', 'network', 'reload']))
    for i, s in enumerate(steps):
        s['phase'] = 'gl-off'
        s['n'] = i + 1
    return {'code': C('OWN-PLAN-READY'), 'steps': steps, 'texts': texts}


# a12-106 (stand -105, power cuts during transitions; flash journal trans-log.json): an interrupted return found by the boot ran the route
# wait to its full GL_ROUTE_WAIT (R1: the hold began 130 s after the boot's return, D1g 147 s), and only then the hold looked at GL's VPN
# every 10 s. Nothing of ours carried the LAN meanwhile (no tunnel of ours exists after a boot: the init's guard and our kill switch held
# it closed), so the wait only delayed the hold. With the hold (keep) and no link of ours in the kernel the wait step is left out: GL's
# steps run, our kill-switch-only state stands, and the hold's confirmation check (the full GL path + an answer through the client) ends
# the block as soon as GL's VPN really carries. Never a direct way out: the guard and our kill switch stay until that confirmation. A
# return in the same boot whose tunnels still carry (the watchdog's recover) keeps the wait (make before break).
def gl_hold_nowait(observed, interrupted, keep):
    """True when the route wait of the return is left out (see above)."""
    links = observed.get('links') if isinstance(observed, dict) else None
    return interrupted is True and keep is not None and isinstance(links, list) and not links


# a12-106 (stand -105 E1: the power cut 0.7 s after «enable», before the hand-off switched anything of GL off): the boot ran the whole return -
# GL's settings «back», `vpn-client start` and `ubus up` while GL's own boot was starting the very same clients - and that return failed after
# 202 s (VPN-OWN-038, rolled back); the second one at 240 s passed in 34 s, the LAN was back at 265 s. When every item the hand-off takes is
# still exactly as the copy recorded it (nothing of GL was taken), there is nothing to give back: GL brings its VPN up by itself at the boot.
GL_UNTOUCHED_MARKS = ('gl-neutral/99-vpn-client-tunnel-switch', 'gl-neutral/network-rules')


def gl_untouched(b, facts, marks=None, records=None):
    """Is GL exactly as the copy recorded it (the hand-off took nothing)? facts = gl_facts(auto) read now; marks = the neutral takeover marks
    present (GL_UNTOUCHED_MARKS); records = the family records on flash (full_records). Anything unread, any mark, any item that differs
    from the copy = False (the full return runs as before)."""
    if not gl_backup_ok(b) or b.get('emergency') or marks or records:
        return False
    f = facts if isinstance(facts, dict) else {}
    auto, links, names = f.get('auto'), f.get('links'), f.get('names')
    if not isinstance(auto, dict) or not isinstance(links, list) or not isinstance(names, list):
        return False
    if b.get('hotplug') is True and f.get('hotplug') is not True:
        return False
    if b['links'] and sorted(links) != sorted(b['links']):
        return False
    for c in b['clients']:
        if c['iface'] not in names or auto.get(c['iface']) != c.get('auto'):
            return False
    rl = gl_rules(b)
    if rl:
        on = f.get('rules_on')
        if not isinstance(on, list) or any(n not in on for n in rl):
            return False
    if gl_rtp(b) is not None and f.get('rp') != '1':
        return False
    return True


# a12-107 (critic 107 HIGH-1): the RAM-only end of a return on a read-only flash (ov_main.flash_ro_release) lifts the module's block only when
# nothing of GL is provably left taken - a GL fw3 kill-switch rule (explict_vpn_drop_wan_leaked / *_drop_leaked_dns) the hand-off switched
# off, GL's failover hotplug parked, a client's autostart, its route policy or its rules still off (a power cut inside the hand-off, or a
# return cut before gl_full_give) can never be given back on that flash: with the module's block gone the LAN would go direct the moment
# GL's VPN drops. Such a state keeps the block (VPN-OWN-389 gl=<items>) until the flash is repaired.
def gl_ro_taken(b, facts, marks=None, records=None, glvpn=False):
    """-> the items of GL that may still be taken by the module ([] = GL is whole: the block may go). b = the copy (None = none readable);
    facts = gl_facts(auto) now; marks = the neutral marks present (GL_UNTOUCHED_MARKS); records = the family records on flash
    (full_records); glvpn = GL's VPN machinery is on this firmware (without a copy its failover hotplug must be in place)."""
    ok = gl_backup_ok(b)
    if ok and gl_untouched(b, facts, marks, records):
        return []
    f = facts if isinstance(facts, dict) else {}
    out = []
    if records:
        out.append('records')
    if marks:
        out.append('marks')
    if ok:  # every item the copy recorded is back as it was (the marker of GL's boot is RAM: not a flash item)
        out += [i for i in gl_diff(b, dict(f, full_records=None)) if i != 'marker']
    elif glvpn is True and f.get('hotplug') is not True:
        out.append('hotplug')
    return out


def gl_untouched_steps(b, observed, keep):
    """-> {'code', 'steps', 'texts'}: the return of an enable the power cut interrupted before GL was touched (gl_untouched): no step of
    GL's (GL's own boot starts its clients); with the hold (keep) only our objects go to the kill-switch-only state; without it the route
    wait of an interrupted return first (the default route at its end, as before), then our objects go."""
    if not gl_backup_ok(b):
        return {'code': C('OWN-GL-BACKUP-BAD'), 'steps': [], 'texts': {}}
    steps, texts = [], {}
    if keep is None:
        steps.append({'kind': 'wait', 'wait': 'gl-route', 'seconds': GL_ROUTE_WAIT, 'all': GL_ROUTE_ALL, 'ifaces': list(b['up']),
                      'any_of': gl_auto_clients(b), 'late_default': True, 'phase': 'gl-restore'})
    tear = build(keep if keep is not None else {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []}, observed)
    texts.update(tear['texts'])
    steps += tear['steps']
    for i, s in enumerate(steps):
        s['n'] = i + 1
    return {'code': C('OWN-GL-RESTORE'), 'steps': steps, 'texts': texts}


# a12-107 ret (stand -106, toggle82 29.11 14:47, the owner's return of 17 steps): step 10 = the gl-route wait for ovpnclient3 + wgclient2 ran
# its full 120 s - neither client was up in netifd yet -> VPN-OWN-023 at 148 s, rollback, GL off again, the mode back «on» (VPN-OWN-139):
# the return never happened. With the hold (keep, setting hold_gl) our kill switch stays after the return until GL's VPN is CONFIRMED
# (VPN-OWN-229 -> 230; the hold raises GL again itself, no time limit) - so a GL that is merely slow is the hold's business: the steps of
# GL's readiness carry GL_SLOW_HOLD and the executor (ov_exec.apply) lets them pass with VPN-OWN-460 - the route wait that runs out
# (gl_route 'hold', the late clients named) and `vpn-client start` / `ubus ... up` cut by their deadline (rc 127 + timeout). Everything
# else still fails and rolls back as before: a uci / settings step, a refused command, a real error rc (rc 4 of a client uci knows, G-01),
# the teardown, and every step of a return WITHOUT the hold (no kill switch would be left: GL must carry before our tunnels go). Never
# direct: a held return ends in the kill-switch-only state (ov_exec.closed) whatever GL does.
GL_SLOW_HOLD = 'hold'


def gl_restore_steps(b, observed, interrupted=False, path_file=None, keep=None, names=None):
    """-> {'code', 'steps', 'texts'}: GL back FIRST (settings, links, service, clients), wait for its route, THEN our
    objects go (build with an empty desired state: nft first, then rules, routes, links). names (a12-98 G-01) = the GL VPN clients uci
    knows now (gl_facts 'names'; None / empty = not read): `ubus ... up` of such a client must answer 0 - its rc 4 (netifd does not know
    it: the return ran before netifd, the power cut of G-01) fails the step instead of passing silently; a client uci no longer knows
    keeps rc 4 allowed (a12-73: deleted in GL)."""
    if not gl_backup_ok(b):
        return {'code': C('OWN-GL-BACKUP-BAD'), 'steps': [], 'texts': {}}
    steps, texts = [], {'uci:on': _uci_on(b)}
    steps.append(_cmd(['uci', 'batch'], 'uci:on'))
    if gl_full(b):
        # a12-98 G-05: GL's fw3 VPN rules enabled in uci again BEFORE anything of GL reloads the firewall (rtp2.sh of the route policy,
        # `vpn-client start`): fw3 then builds them in the kernel itself (FULL_ON later only adds what is still missing: ipt_on -C)
        texts['sh:fwrules-on'] = FW_UCI_ON
        steps.append(_cmd(['sh', '-s'], 'sh:fwrules-on'))
    rl = gl_rules(b)
    via = b.get('rules_via') if isinstance(b.get('rules_via'), dict) else None
    if rl and via is not None:  # Nano indep p3 X3: each rule only when it still goes through the same GL client
        steps.append(_cmd(['sh', '-c', rules_on_script(rl, via)]))
    elif rl:  # -73 indep: exactly the GL VPN rules that were on, BEFORE `vpn-client start` (= rtp2.sh) builds GL's rules again
        texts['uci:rules-on'] = rules_text(rl, '1')
        steps.append(_cmd(['uci', 'batch'], 'uci:rules-on'))
    r = gl_rtp(b)
    if r is not None:  # a12-72e: the option and the marker back BEFORE `vpn-client start` (= rtp2.sh, it exits without the marker)
        steps.append(_cmd(['sh', '-c', rtp_on(r['booted'], False)], undo=['sh', '-c', RTP_OFF]))
    if rl is not None or r is not None:  # a12-73 stand: GL's VPN rules of uci network back exactly (none taken = nothing to do)
        texts['sh:netrules-on'] = NETRULES_ON
        steps.append(_cmd(['sh', '-s'], 'sh:netrules-on'))
    if b['links']:
        steps.append(_cmd(['/etc/init.d/vpn-client', 'enable']))
    # a12-107 ret (stand -106 toggle82 14:47): with the hold (keep) GL's slow readiness belongs to the hold, never to a failed step - see
    # GL_SLOW_HOLD: `vpn-client start` / `ubus ... up` cut by their deadline and the route wait running out go on into the hold
    hold = keep is not None
    if b.get('init') is not False:
        st = _cmd(['/etc/init.d/vpn-client', 'start'])
        if hold:
            st[GL_SLOW_HOLD] = True
        steps.append(st)
    known = names if isinstance(names, list) and names else None
    for i in b['up']:
        st = _cmd(['ubus', 'call', 'network.interface.' + i, 'up'])
        # a12-73 stand: a client netifd no longer knows (ubus rc 4 Not found) never blocks the return; a12-98 G-01: only one uci no longer
        # knows either - a known client with rc 4 = netifd is not ready (the module waits for it first: ov_main.net_wait) = a failure
        st['ok_rc'] = [0] if known is not None and i in known else [0, 4]
        if hold:
            st[GL_SLOW_HOLD] = True
        steps.append(st)
    # Ф1: the clients to see up. Fable F-M2: none was up at the copy -> one of the clients GL starts by itself (auto not
    # '0') must come up; no such client = no proven GL VPN route = the wait fails and our kill switch stays.
    # Opus 22.11 OP-H1: nothing was up at the copy (or the autostart clients do not come up either) = the original state is
    # «no GL VPN client up»: the default route in main is the proof. interrupted (enabling/restoring found after a power
    # cut / the watchdog): the default route is accepted at the end in any case (late_default).
    # a12-72e FIX: 'all' = the s the wait gives EVERY client before one up client is enough (see GL_ROUTE_ALL)
    if gl_hold_nowait(observed, interrupted, keep):
        pass  # a12-106: no route wait - nothing of ours carries the LAN and the hold confirms GL's VPN (see gl_hold_nowait)
    else:
        st = {'kind': 'wait', 'wait': 'gl-route', 'seconds': GL_ROUTE_WAIT, 'all': GL_ROUTE_ALL, 'ifaces': list(b['up']),
              'any_of': gl_auto_clients(b)}
        if hold:
            st[GL_SLOW_HOLD] = True  # a12-107 ret: the wait running out goes on into the hold
        steps.append(st)
    if interrupted:
        if steps[-1].get('wait') == 'gl-route':
            steps[-1]['late_default'] = True
    else:  # F80-1: make before break (an interrupted return has no carrier of ours to keep the LAN on)
        st = gl_path_step(b, observed, path_file)
        if st is not None:
            steps.append(st)
    if b.get('hotplug') is not False:
        # a12-72e FIX (stage V 24.11 08:47: GL's tunnel-switch.sh walked lane 676 during the return, VPN-OWN-152): GL's ifdown failover
        # trigger comes back AFTER its clients had their first chance and BEFORE our tunnels go - while the wait runs our tunnels still
        # carry the LAN and a failover walk of GL (ifdown/ifup of the client we wait for, a firewall reload per ifdown) only makes the
        # wait longer; from here on GL's own failover brings the late clients up (as after any GL start)
        steps.append(_cmd(['sh', '-c', _HP_ON], undo=['sh', '-c', _HP_OFF]))
    for s in steps:
        s['phase'] = 'gl-restore'
    # owner 26.11 (14): keep = the kill-switch-only state (ov_exec.closed) when the module holds its block until GL's VPN is confirmed:
    # our tunnels, peers and routes go (GL owns the tunnels), our nft kill switch, rules and blackholes stay (gl-hold, ov_main.hold_check)
    tear = build(keep if keep is not None else {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []}, observed)
    texts.update(tear['texts'])
    steps += tear['steps']
    for i, s in enumerate(steps):
        s['n'] = i + 1
    return {'code': C('OWN-GL-RESTORE'), 'steps': steps, 'texts': texts}


# a12-72e: what was taken from GL (VPN-OWN-156), what GL brought back while the mode is on (the healer: VPN-OWN-157), and whether the
# return gave GL back exactly as the copy says (VPN-OWN-158). facts (ov_main.gl_facts, None = could not be read):
#   {'hotplug': GL's failover hotplug is in /etc/hotplug.d/iface, 'links': [rc.d vpn-client links], 'rp': route_policy.global.enabled
#    ('0' / '1' / other / None), 'booted': the marker /tmp/run/vpn-client-booted exists, 'auto': {GL client: its `auto` or None}}
def gl_taken(b):
    """The items the hand-off of this copy takes from GL (the order of the event line)."""
    out = []
    if b.get('hotplug') is True:
        out.append('hotplug')
    if b['clients']:
        out.append('auto')
    if b['links']:
        out.append('links')
    if b['up']:
        out.append('clients')
    if gl_rules(b):
        out.append('rules')
    if gl_rtp(b) is not None:
        out += ['rtp', 'marker']
    if gl_rules(b) is not None or gl_rtp(b) is not None:
        out.append('netrules')  # a12-73 stand: GL's uci network VPN rules (NETRULES_OFF) are taken with GL's VPN
    if gl_full(b):
        out += list(FULL_ITEMS)  # a12-84: the rest of GL's VPN family
    return out


def gl_drift(b, facts):
    """-> the taken items GL brought back while the mode is on (TAKE_ITEMS order); an unread fact is never a drift."""
    f = facts if isinstance(facts, dict) else {}
    r = gl_rtp(b)
    out = []
    if b.get('hotplug') is not False and f.get('hotplug') is True:  # a copy without the key (older build): the step is built anyway
        out.append('hotplug')
    if isinstance(f.get('links'), list) and f['links']:  # any vpn-client link arms GL's failover trigger and its iface hotplug again
        out.append('links')
    # -73 indep (owner 24.11 18:45: GL's VPN subsystem stays OFF while the mode runs): a GL VPN client that starts by itself again (its
    # autostart back) or is up (GL's pages / the button brought it up) is a part of GL's VPN back to life
    auto, names = f.get('auto'), f.get('names')  # names = the GL VPN clients that exist now (an absent auto = autostart on)
    if b['clients'] and isinstance(auto, dict) and isinstance(names, list) and any(
            c['iface'] in names and auto.get(c['iface']) != '0' for c in b['clients']):
        out.append('auto')
    if isinstance(f.get('up'), list) and any(ov_import.GL_WG_CLIENT.match(i) or ov_import.GL_OVPN_CLIENT.match(i) for i in f['up']):
        out.append('clients')
    if gl_rules(b) is not None and isinstance(f.get('rules_on'), list) and f['rules_on']:  # -73 indep: a GL VPN rule is on again
        out.append('rules')
    if r is not None and f.get('rp') == '1':
        out.append('rtp')
    elif r is not None and f.get('booted') is True:  # RTP_OFF removes the marker as well
        out.append('marker')
    if (gl_rules(b) is not None or r is not None) and isinstance(f.get('netrules'), list) and f['netrules']:
        out.append('netrules')  # Nano a73-netrules X1: GL wrote its uci network VPN rules again while the mode runs
    if (gl_rules(b) is not None or r is not None) and isinstance(f.get('iprules'), list) and any(_left_rule(x) for x in f['iprules']):
        out.append('iprules')  # F80-2: GL's client rules (fwmark -> its table) left in the kernel
    fl = f.get('full')
    if gl_full(b) and isinstance(fl, dict):  # a12-84: a piece of GL's VPN family is back (hooks, the fw3 rule, cron, init links, leftovers)
        out += [i for i in FULL_ITEMS if _count(fl.get(i)) > 0]
    return out


# F80-2 (stand -79 15:16: 6000 fwmark 0x2000 -> 1002 and 0xc000 -> 1013 stayed after a rolled-back return): GL's own client rules only -
# priority 6000, mask 0xf000, and a table that uci names as the ip4table of a GL VPN client (never ours: 5201.. / 5301.., never main)
_LEFT = re.compile(r'6000:\s+from all fwmark (0x[0-9a-f]{1,8})/0xf000 lookup ([0-9]{4})\s*\Z')
_LEFT_REF = re.compile(r'0x[0-9a-f]{1,8} [1-4][0-9]{3}\Z')


def _left_rule(x):
    return isinstance(x, str) and _LEFT_REF.match(x) is not None


def gl_client_tables(sections):
    """The routing tables uci names for the GL VPN clients (option ip4table), as text, sorted."""
    out = []
    for s in sections or []:
        n, t = s.get('.name'), s.get('ip4table')
        if s.get('proto') in ('wgclient', 'ovpnclient') and isinstance(n, str) and isinstance(t, str) and re.match(r'[1-4][0-9]{3}\Z', t) and \
                (ov_import.GL_WG_CLIENT.match(n) or ov_import.GL_OVPN_CLIENT.match(n)) and t not in out:
            out.append(t)
    return sorted(out)


def gl_rules_left(text, tables):
    """`ip -4 rule show` -> ['<mark> <table>'] of GL's client rules (sorted, each once)."""
    out = []
    for line in (text if isinstance(text, str) else '').split('\n'):
        m = _LEFT.match(line)
        if m and m.group(2) in (tables or []):
            x = m.group(1) + ' ' + m.group(2)
            if x not in out:
                out.append(x)
    return sorted(out)


HEAL_MAX = S.val('heal_backoff')
HEAL_EARLY = 0.5  # a12-93: an item due within 0.5 s counts as due (the uptime clock steps 0.01 s; float sums never cost a period)


def gl_heal_wait(n, every, cfg=None, item=None):
    """Nano a72e p2 X3: after the n-th taking of the same item the healer leaves it alone every*2^n s (at most HEAL_MAX): a GL part
    that keeps bringing an item back never makes the module run rtp2.sh (a firewall reload of GL) every minute.
    a12-73: the rule heal_backoff of ov_stops (switched off = every check, `every` s).
    a12-84: the cheap family items (an iptables jump, the fw3 rule, a cron line, a leftover file: no rtp2.sh, no reload) are taken at every
    check - GL's firewall include hooks its DNS chain again at each firewall reload, a back-off would leave it hooked up to 30 min."""
    if item in FULL_NO_BACKOFF or not S.active('heal_backoff', cfg):
        return every
    return min(HEAL_MAX, every * (2 ** min(n, 5)))


def gl_heal_steps(drift):
    """-> the commands that take the drifted items again (each idempotent, run best-effort by the daemon)."""
    cmds = {'hotplug': ['sh', '-c', _HP_OFF], 'links': ['/etc/init.d/vpn-client', 'disable'], 'rtp': ['sh', '-c', RTP_OFF],
            'rules': ['uci', 'batch'],  # -73 indep: stdin = rules_text(facts rules_on, '0') (ov_main.gl_heal)
            'auto': ['uci', 'batch'], 'clients': ['sh', '-c', 'true'],  # -73 indep: the real commands - gl_heal_cmd (from the facts)
            'iprules': ['sh', '-c', 'true'],  # F80-2: the real command - gl_heal_cmd (from the facts)
            'netrules': ['sh', '-s'],  # Nano a73-netrules X1: stdin = NETRULES_HEAL (gl_heal_cmd)
            'marker': ['sh', '-c', RTP_OFF]}  # the marker came back: GL's cleanup runs again with the option 0 (idempotent), then it goes
    for i in FULL_ITEMS:
        cmds[i] = ['sh', '-s']  # a12-84: stdin = full_off_text([item], True) (gl_heal_cmd)
    return [cmds[i] for i in TAKE_ITEMS if i in (drift or [])]


def gl_heal_cmd(item, b, facts):
    """-73 indep: the command that takes `item` again -> (argv, stdin text | None); 'auto' / 'clients' / 'rules' are built from the facts
    just read (the clients of the copy that still exist / the GL clients up now / the GL VPN rules on now)."""
    f = facts if isinstance(facts, dict) else {}
    if item == 'rules':
        return ['uci', 'batch'], rules_text(f.get('rules_on'), '0')
    if item == 'netrules':
        return ['sh', '-s'], NETRULES_HEAL
    if item in FULL_ITEMS:
        return ['sh', '-s'], full_off_text([item], True)
    if item == 'auto':
        names = f.get('names') if isinstance(f.get('names'), list) else []
        return ['uci', 'batch'], ''.join("set network.%s.auto='0'\n" % c['iface'] for c in b['clients'] if c['iface'] in names) + \
            'commit network\n'
    if item == 'clients':
        up = [i for i in f.get('up') or [] if ov_import.GL_WG_CLIENT.match(i) or ov_import.GL_OVPN_CLIENT.match(i)]
        # F79-4: netifd's down, then a kernel link that outlived it goes too (a GL client left by a rolled-back return to GL). F80-2: only a
        # WireGuard / AmneziaWG / OpenVPN device (never another device that happens to bear the name; ours are ovw* / ovo*), and the
        # answer is «the link is gone» (the `[ -e ] && ip link del` of F79-4 answered 1 whenever netifd's down had been enough)
        one = ('ubus call network.interface.@I@ down; d=/sys/class/net/@I@; if [ -e $d ]; then '
               'if grep -q -e DEVTYPE=wireguard -e DEVTYPE=amneziawg -e DEVTYPE=ovpn $d/uevent || [ -e $d/tun_flags ]; then ip link del dev @I@; fi; fi; '
               '[ ! -e $d ] || r=1; ')
        return ['sh', '-c', ('r=0; ' + ''.join(one.replace('@I@', i) for i in up) + 'exit $r') if up else 'true'], None
    if item == 'iprules':
        left = [x.split(' ') for x in f.get('iprules') or [] if _left_rule(x)]
        if not left:
            return ['sh', '-c', 'true'], None
        # while uci still has the rule GL's own cleaner runs first (every rule is off by now), else the next network reload brings it back
        one = ('i=0; while [ $i -lt 4 ] && ip -4 rule del priority 6000 fwmark @M@/0xf000 lookup @T@ 2>/dev/null; do i=$((i+1)); done; '
               'ip -4 rule show | grep -q -e "fwmark @M@/0xf000 lookup @T@ *$" && r=1; ')
        return ['sh', '-c', 'r=0; if uci -q show network | grep -q ' + ' '.join('-e "[.]lookup=.%s.$"' % x[1] for x in left) +
                '; then ( ' + RTP_OFF_AGAIN + '; ubus call network reload ) || r=1; fi; ' +
                ''.join(one.replace('@M@', x[0]).replace('@T@', x[1]) for x in left) + 'exit $r'], None
    return gl_heal_steps([item])[0], None


def gl_backup_unfinished(b, facts):
    """a12-72e FIX Н6 (stage V 24.11 08:18: the enable kept a copy of 02:39, «gl_backup=kept»): is GL still in the state OUR hand-off left
    (a return to GL never finished)? Only then the old copy is the original GL state and must be kept (Codex 22.11 H5). Signs of our
    hand-off: GL's failover hotplug lies in the module's neutral folder; a client the copy knows with autostart now has auto '0'; the
    copy had vpn-client links and there are none; the copy took the route policy and its option is '0'. No sign (or an unread fact
    only) = GL runs as GL: the copy is stale - GL may have been changed by the owner since (clients, autostart, route policy) and a
    return from it would undo those changes - a fresh copy is taken. facts = gl_facts(auto) + 'neutral' (the neutral file exists)."""
    f = facts if isinstance(facts, dict) else {}
    if f.get('neutral') is True:
        return True
    auto = f.get('auto')
    links = f.get('links')
    if not isinstance(auto, dict) and not isinstance(links, list) and f.get('rp') is None:
        return True  # Nano fix72e2 p2 X2: nothing readable = unknown: the safe side, the old copy stays (the rule before -72e FIX)
    # Nano fix72e2 p2 X1: our uci:off sets EVERY client of the copy to auto '0' - one client the owner switched off is no sign
    on = [c['iface'] for c in b['clients'] if c.get('auto') != '0']
    if isinstance(auto, dict) and on and all(auto.get(i) == '0' for i in on):
        return True
    if b['links'] and isinstance(links, list) and not links:
        return True
    r = gl_rtp(b)  # RTP_OFF sets the option '0' AND removes the marker; the owner's GL switch leaves the marker
    return r is not None and f.get('rp') == '0' and (not r['booted'] or f.get('booted') is False)


def gl_take_state(b, facts):
    """The observer's view: {item: 'off' (taken, still off) | 'gl' (GL has it back) | '?' (unread) | '-' (not taken)}."""
    f = facts if isinstance(facts, dict) else {}
    r = gl_rtp(b)

    def st(taken, val):
        if not taken:
            return '-'
        return '?' if val is None else ('gl' if val else 'off')
    links = f.get('links')
    out = {'hotplug': st(b.get('hotplug') is True, f.get('hotplug')),
           'links': st(bool(b['links']), None if not isinstance(links, list) else bool(links)),
           'rtp': st(r is not None, None if f.get('rp') is None else f.get('rp') == '1'),
           'marker': st(r is not None, f.get('booted'))}
    if gl_rules(b) is not None:  # -73 indep: shown only for a copy that took GL's VPN rules ('gl' = a GL VPN rule is on again)
        out['rules'] = st(True, None if not isinstance(f.get('rules_on'), list) else bool(f['rules_on']))
    if (gl_rules(b) is not None or r is not None) and 'netrules' in f:  # a12-73 stand: 'gl' = GL's uci network VPN rules are back
        out['netrules'] = st(True, None if not isinstance(f.get('netrules'), list) else bool(f['netrules']))
    if gl_full(b) and 'full' in f:  # a12-84: shown only when the family was read ('gl' = a piece of it is back)
        fl = f['full'] if isinstance(f['full'], dict) else None
        for i in FULL_ITEMS:
            out[i] = st(True, None if fl is None or fl.get(i) is None else _count(fl.get(i)) > 0)  # F84-08: unread = '?' 
    return out


def gl_diff(b, facts):
    """After the return: the items whose GL state differs from the copy (the check «GL before == after»); [] = exactly as before."""
    f = facts if isinstance(facts, dict) else {}
    out = []
    auto = f.get('auto')
    if not isinstance(auto, dict) or any(auto.get(c['iface']) != c.get('auto') for c in b['clients']):
        out.append('auto')
    if not isinstance(f.get('links'), list) or sorted(f['links']) != b['links']:
        out.append('links')
    if isinstance(b.get('hotplug'), bool) and f.get('hotplug') is not b['hotplug']:
        out.append('hotplug')
    rl = gl_rules(b)
    if rl is not None and (not isinstance(f.get('rules_on'), list) or sorted(f['rules_on']) != sorted(rl)):
        out.append('rules')  # -73 indep: exactly the GL VPN rules that were on are on again
    r = gl_rtp(b)
    if r is not None and f.get('rp') != '1':
        out.append('rtp')
    if r is not None and f.get('booted') is not r['booted']:
        out.append('marker')
    rec = f.get('full_records')
    if gl_full(b) and isinstance(rec, list):  # a12-84: a record of the family still on flash = not given back exactly (FULL_ON)
        out += [i for i in FULL_ITEMS if any(n in rec for n in FULL_RECORDS.get(i, ()))]
    return out


# a12-84 (owner 26.11 18:12, THE MAIN GOAL: with the mode on GL's VPN subsystem is off COMPLETELY and never comes back by itself; stand -83
# inventory private/ownvpn/ovtest-83/results/gl-inventory-20261126T181859.txt): besides the items above, the rest of GL's VPN family -
#   hooks      GL's iptables hooks of its VPN: mangle PREROUTING -> VPN_PREROUTING_HOOK, OUTPUT -> LOCAL_POLICY (-> TUNNEL*_LOCAL_POLICY:
#              the gid 10000 / 20000 MARK / DROP), POSTROUTING -> POST_ROUTE_POLICY + its TCPMSS clamp of VPN marks, nat OUTPUT -> policy_output,
#              raw -> *_dns_deal_conn_zone (rtp2.sh builds them with -C || -A and its cleaner never removes them; GL's firewall include
#              firewall.dns_order hooks policy_output again at every firewall reload). Only the JUMPS from the kernel's own chains go: GL's
#              chains stay as GL left them (unreachable = inert), the return puts back exactly the jumps that were there, at their place.
#              a12-97 (A2, ANALYSIS-95-RETURN-REENABLE §1): when no jump is left, the marker of rtp2.sh is gone and the mode is on (or
#              enabling), the BODIES rtp2.sh builds and its own cleaner empties (BODYRE: POST_ROUTE_POLICY, vpn_in_new_mark,
#              TUNNEL*_ROUTE_POLICY, policy_redirect, the DNS zone chains, the TUNNEL jumps of ROUTE_POLICY - its 2 base rules stay) are
#              flushed too (-F, never -X: the chains stay for the jumps of the return) - what GL's cleaner leaves when rtp2.sh BUILT instead
#              of cleaning (A1); no record: the return's `vpn-client start` (= rtp2.sh with the marker) builds them again. The healer sees
#              them in FULL_READ (B lines = item hooks); the summary hooks=N counts the jumps and the body rules.
#   fwrule     GL's fw3 VPN rules (explict_vpn_drop_wan_leaked: drop of gid 20000 to the WAN; <zone>_drop_leaked_dns / _adgdns: GL's DNS kill
#              switch that drops a network's DNS without GL's VPN mark): uci enabled='0' (commit, no firewall reload) + their kernel rules.
#   cron       GL's mptun / AstroWarp line `get_arp_scan_ret` of its own crond (/tmp/gl_crontabs/root, built from crontabs.d by gl_timer
#              from the flash copy /etc/gl_crontabs/crontabs.d): the RAM file is parked, the line leaves root. a12-107: GL's flash file
#              (/etc/gl_crontabs/crontabs.d/aw_arp_scan, in the firmware's read-only lower layer) is NEVER touched any more - its rename
#              through overlayfs (RENAME_WHITEOUT on UBIFS of kernel 5.4) cut by the power left a dead directory entry and the whole overlay
#              read-only at every boot (stand -105 E4). After a boot gl_timer copies it to RAM again and the healer parks that copy (FULL_READ
#              names only the RAM file and the line). A record etc.<file> of an older build is still given back (cron_on, the init's boot).
#              Known window (critic 107 M-5, accepted): after a boot with the mode on - and after GL rebuilds its crontab - GL's ARP-scan job
#              (mptun / AstroWarp, no part of the routing) runs until the healer's next pass (the daemon's start, then every gl_watch s,
#              60); that return stays visible: FULL_READ reports the RAM copy and the line (C tmp.<file> / C root) and the healer's take
#              is said (VPN-OWN-157 item=cron). Parking it before cron starts would need an edit of GL's flash file or of its init order.
#   services   the init links of GL's VPN-family services (openvpn - it starts /etc/openvpn/*.conf and uci openvpn instances at boot,
#              openvpn_init_tap_s2s, gl_s2s, tor, zerotier, tailscale, mptun); a running one is stopped (procd: ubus service list). NOT
#              taken: edgerouter (GL's drop-in gateway: a network mode, its stop rewrites the firewall), kmwan (WAN failover), the rest of GL.
#   leftovers  the per-client DNS files of GL clients that are down (/tmp/dnsmasq.d.<client>, /tmp/resolv.conf.d/resolv.conf.<client>),
#              never one a running dnsmasq names; nothing to give back (GL writes them again when its client comes up).
# The state before lies in the neutral folder on flash (FULL_RECORDS; the first take records, a later take of the healer keeps that record;
# the services list is a union) - copy-independent, so a copy of an older build is covered too: the return (FULL_ON, after GL is back)
# puts back what the records say and removes each record it could give back (one left = VPN-OWN-158 names its item). Only where GL's VPN
# machinery exists (/usr/bin/rtp2.sh): a plain OpenWrt's own openvpn service is never touched. No ' in an argv (stdin texts only).
FULL_ITEMS = ('hooks', 'fwrule', 'cron', 'services', 'leftovers')
FULL_NO_BACKOFF = ('hooks', 'fwrule', 'cron', 'leftovers')
# a12-86 (Nano n86left X1): the leftovers are the healer's only (mode on): never at the hand-off or the rollback of a return, when GL
# may be starting its clients (left_ok also checks the mode file, the age > 5 min, autostart 0, no running dnsmasq naming it)
FULL_TAKE = ('hooks', 'fwrule', 'cron', 'services')
# F84-01 (Fable review of -84): the family runs inside the daemon's tick - bounded so the watchdog (OV_STALE 90 s) never sees a silent daemon:
# the read <= FULL_READ_TIMEOUT s, one family command per tick <= FULL_ITEM_TIMEOUT s (the cheap items together, services alone), a
# heartbeat after each (ov_main.gl_heal)
FULL_READ_TIMEOUT = 15
FULL_ITEM_TIMEOUT = 20
GL_FULL_DIR = '/etc/homensai-ov/gl-neutral'
FULL_RECORDS = {'hooks': ('ipt-hooks',), 'fwrule': ('fw-rules', 'ipt-fw'), 'cron': ('cron/.taken',), 'services': ('services',)}
FULL_RECORD_NAMES = ('ipt-hooks', 'fw-rules', 'ipt-fw', 'cron/.taken', 'services')
# nanohigh (Nano A-hunt H29): a record of what was taken from GL (rec_add / the first ipt_off copy: fw-rules, ipt-fw, ipt-hooks, services)
# is synced before and after its rename (rec_put) - a power cut right after the rename never leaves an empty record the return then
# reads as «nothing to give back» (GL's kill-switch rules would stay off, silently)
FULL_LIB = r'''R=${HV_ROOT:-}
G=$R/etc/homensai-ov/gl-neutral
T=$R/tmp/hv-gl-full.$$
r=0
NH=0; NF=0; NC=0; NL=; NS=; NK=; NX=0; NB=0
FWRE='explict_vpn_drop_wan_leaked|[A-Za-z0-9_]+_drop_leaked_(adg)?dns'
FWK="--comment \"!fw3: ($FWRE)\""
HOOKRE=' -A (PREROUTING|INPUT|OUTPUT|POSTROUTING|FORWARD) (.* )?-j (VPN_PREROUTING_HOOK|LOCAL_POLICY|POST_ROUTE_POLICY|ROUTE_POLICY|policy_output|policy_redirect|pre_dns_deal_conn_zone|out_dns_deal_conn_zone)$| -A POSTROUTING .*-m mark ! --mark 0x0/0xf000 .*-j TCPMSS --clamp-mss-to-pmtu$'
BODYRE=' -A (POST_ROUTE_POLICY|vpn_in_new_mark|TUNNEL[0-9]+_ROUTE_POLICY|policy_redirect|pre_dns_deal_conn_zone|out_dns_deal_conn_zone) | -A ROUTE_POLICY (.* )?-j TUNNEL[0-9]+_ROUTE_POLICY$'
SVC='openvpn openvpn_init_tap_s2s gl_s2s tor zerotier tailscale mptun'
REMOTE='tailscale zerotier'
CRON='aw_arp_scan'
CRONRE='get_arp_scan_ret'
CE=$R/etc/gl_crontabs/crontabs.d
CT=$R/tmp/gl_crontabs
fw4() { [ -e "$R/sbin/fw4" ]; }
fw_busy() { pgrep -x fw3 >/dev/null 2>&1; }
rec_put() {
  { sync -f "$1.new" 2>/dev/null || sync; } && mv "$1.new" "$1" && { sync -f "$1" 2>/dev/null || sync; }
}
rec_add() {
  { [ ! -e "$1" ] || cat "$1"; printf '%s\n' "$2"; } >"$1.new" && rec_put "$1" || r=1
}
ipt_scan() {
  if [ ! -e "$T" ]; then
    for c in iptables ip6tables; do
      command -v $c >/dev/null 2>&1 || continue
      for t in mangle nat raw filter; do
        $c -w 2 -t $t -S 2>/dev/null | awk -v c=$c -v t=$t '/^-A /{n[$2]++; print c " " t " " n[$2] " " $0}'
      done
    done >"$T"
  fi
  grep -E -- "$1" "$T"
}
ipt_off() {
  ipt_scan "$2" >"$T.cur"
  if [ ! -e "$1" ]; then cp "$T.cur" "$1.new" && rec_put "$1" || r=1
  elif [ -n "$3" ]; then
    while read -r c t i x; do cut -d' ' -f1,2,4- "$1" | grep -qxF -e "$c $t $x" || rec_add "$1" "$c $t $i $x"; done <"$T.cur"
  fi
  n=0
  while read -r c t i x; do
    n=$((n + 1))
    eval "$c -w 5 -t $t -D ${x#-A }" 2>/dev/null || r=1
  done <"$T.cur"
  rm -f "$T.cur"
}
body_idle() {
  grep -qE '"mode": *"(on|enabling)"' "$R/etc/homensai-ov/mode.json" 2>/dev/null || return 1
  [ ! -e "$R/tmp/run/vpn-client-booted" ] || return 1
  rm -f "$T"
  [ -z "$(ipt_scan "$HOOKRE")" ]
}
body_off() {
  NB=0
  body_idle || return 0
  ipt_scan "$BODYRE" >"$T.body"
  fl=
  while read -r c t i x; do
    ch=${x#-A }; ch=${ch%% *}
    case "$ch" in ''|*[!A-Za-z0-9_-]*) continue ;; esac
    NB=$((NB + 1))
    if [ "$ch" = ROUTE_POLICY ]; then
      eval "$c -w 5 -t $t -D ${x#-A }" 2>/dev/null || r=1
      continue
    fi
    case " $fl " in *" $c:$t:$ch "*) continue ;; esac
    fl="$fl $c:$t:$ch"
    $c -w 5 -t $t -F "$ch" 2>/dev/null || r=1
  done <"$T.body"
  rm -f "$T.body" "$T"
}
ipt_on() {
  [ -e "$1" ] || return 0
  b=0
  : >"$T.skip"
  while read -r c t i x; do
    case "$c" in iptables|ip6tables) ;; *) continue ;; esac
    case "$t" in mangle|nat|raw|filter) ;; *) continue ;; esac
    case "$i" in ''|*[!0-9]*) continue ;; esac
    command -v $c >/dev/null 2>&1 || continue
    ch=${x#-A }; ch=${ch%% *}; s=${x#-A $ch}
    case "$ch" in ''|*[!A-Za-z0-9_-]*) continue ;; esac
    eval "$c -w 5 -t $t -C $ch $s" 2>/dev/null && continue
    j=$(printf '%s\n' "$x" | sed -n 's/.* -j \([A-Za-z0-9_]*\).*/\1/p')
    case "$j" in ''|ACCEPT|DROP|REJECT|RETURN|MARK|CONNMARK|TCPMSS|REDIRECT|DNAT|SNAT|MASQUERADE|LOG|CT|NOTRACK) ;;
      *) if ! $c -w 5 -t $t -S "$j" >/dev/null 2>&1; then echo "$c $t $ch" >>"$T.skip"; continue; fi ;; esac
    k=$(grep -c -x -F -e "$c $t $ch" "$T.skip")
    i=$((i - k)); [ "$i" -ge 1 ] || i=1
    n=$($c -w 5 -t $t -S $ch 2>/dev/null | grep -c '^-A ')
    [ "$i" -le $((n + 1)) ] || i=$((n + 1))
    eval "$c -w 5 -t $t -I $ch $i $s" 2>/dev/null || b=1
  done <"$1"
  rm -f "$T.skip"
  [ "$b" = 1 ] && r=1 || rm -f "$1"
}
fw_secs() {
  uci -q show firewall 2>/dev/null | sed -n 's/^firewall\.\([A-Za-z0-9_]*\)=rule$/\1/p' | grep -E "^($FWRE)\$"
}
fw_off() {
  f=$G/fw-rules
  s0=$(fw_secs)
  for s in $s0; do
    grep -q "^$s " "$f" 2>/dev/null && continue
    v=$(uci -q get "firewall.$s.enabled") || v=-
    rec_add "$f" "$s ${v:--}"
  done
  ch=
  for s in $s0; do
    [ "$(uci -q get "firewall.$s.enabled")" = 0 ] && continue
    NF=$((NF + 1))
    uci set "firewall.$s.enabled=0" && ch=1 || r=1
  done
  [ -z "$ch" ] || uci commit firewall || r=1
  ipt_off "$G/ipt-fw" "$FWK" merge
  NF=$((NF + n))
}
fw_on() {
  f=$G/fw-rules
  [ -e "$f" ] || return 0
  ch=
  while read -r s v; do
    case "$s" in ''|*[!A-Za-z0-9_]*) continue ;; esac
    case "$v" in 0|1|-) ;; *) continue ;; esac
    uci -q get "firewall.$s" >/dev/null 2>&1 || continue
    if [ "$v" = - ]; then uci -q delete "firewall.$s.enabled"; else uci set "firewall.$s.enabled=$v" || r=1; fi
    ch=1
  done <"$f"
  if [ -n "$ch" ] && ! uci commit firewall; then r=1; return 0; fi
  rm -f "$f"
}
cron_off() {
  d=$G/cron
  [ -d "$d" ] || mkdir -p "$d" || { r=1; return 0; }
  first=
  if [ ! -e "$d/.taken" ]; then first=1; touch "$d/.taken" || { r=1; return 0; }; fi
  for m in $CRON; do
    p=$CT/crontabs.d/$m
    [ -e "$p" ] || continue
    NC=$((NC + 1))
    if [ -e "$d/tmp.$m" ]; then rm -f "$p" || r=1; else mv "$p" "$d/tmp.$m" || r=1; fi
  done
  if [ -f "$CT/root" ] && grep -q -e "$CRONRE" "$CT/root"; then
    NC=$((NC + 1))
    if [ -n "$first" ]; then grep -e "$CRONRE" "$CT/root" >"$d/root.lines.new" && mv "$d/root.lines.new" "$d/root.lines" || r=1; fi
    grep -v -e "$CRONRE" "$CT/root" >"$CT/root.hv"
    mv "$CT/root.hv" "$CT/root" || r=1
  fi
}
cron_on() {
  d=$G/cron
  [ -d "$d" ] || return 0
  b=0
  for m in $CRON; do
    if [ -e "$d/etc.$m" ]; then
      mkdir -p "$CE"
      if [ -e "$CE/$m" ]; then rm -f "$d/etc.$m"; else mv "$d/etc.$m" "$CE/$m" && { sync -f "$CE/$m" 2>/dev/null || sync; } || b=1; fi
    fi
    if [ -e "$d/tmp.$m" ]; then
      if [ -d "$CT/crontabs.d" ] && [ ! -e "$CT/crontabs.d/$m" ]; then mv "$d/tmp.$m" "$CT/crontabs.d/$m" || b=1; else rm -f "$d/tmp.$m"; fi
    fi
  done
  if [ -s "$d/root.lines" ] && [ -d "$CT" ]; then
    {
      [ ! -f "$CT/root" ] || cat "$CT/root"
      while IFS= read -r l; do grep -qxF -e "$l" "$CT/root" 2>/dev/null || printf '%s\n' "$l"; done <"$d/root.lines"
    } >"$CT/root.hv" && mv "$CT/root.hv" "$CT/root" || b=1
  fi
  [ "$b" = 1 ] && r=1 || rm -rf "$d"
}
svc_running() {
  ubus call service list "{\"name\":\"$1\"}" 2>/dev/null | grep -q '"running": *true'
}
svc_links() {
  ls "$R/etc/rc.d" 2>/dev/null | grep -E "^[SK][0-9]{1,3}$1\$"
}
svc_kept() {
  case " $REMOTE " in *" $1 "*) uci -q show "$1" 2>/dev/null | grep -qE "^$1\.[^.=]+\.enabled?='?1'?\$" ;; *) return 1 ;; esac
}
svc_stop() {
  if [ "$1" = openvpn ]; then
    ubus call service delete "{\"name\":\"openvpn\"}" >/dev/null 2>&1
  else
    "$R/etc/init.d/$1" stop </dev/null >/dev/null 2>&1
  fi
}
svc_off() {
  f=$G/services
  [ -e "$f" ] || : >"$f" || { r=1; return 0; }
  for s in $SVC; do
    if svc_kept "$s"; then NK="$NK$s,"; continue; fi
    if [ -e "$R/etc/init.d/$s" ] && svc_running "$s"; then
      [ "${strict:-0}" = 1 ] || grep -qx "run $s" "$f" || rec_add "$f" "run $s"
      svc_stop "$s"
      ! svc_running "$s" || r=1
      NS="$NS$s,"
    fi
    for l in $(svc_links "$s"); do
      grep -qx "link $l" "$f" || rec_add "$f" "link $l"
      rm -f "$R/etc/rc.d/$l" || r=1
      NL="$NL$l,"
    done
  done
}
svc_on() {
  f=$G/services
  [ -e "$f" ] || return 0
  b=0
  while read -r k v; do
    case "$v" in ''|*[!A-Za-z0-9_]*) continue ;; esac
    s=$(echo "$v" | sed 's/^[SK][0-9]*//')
    [ "$k" = link ] && [ "$s" != "$v" ] && [ -e "$R/etc/init.d/$s" ] || continue
    [ -e "$R/etc/rc.d/$v" ] || ln -s "../init.d/$s" "$R/etc/rc.d/$v" || b=1
  done <"$f"
  while read -r k v; do
    case "$v" in ''|*[!A-Za-z0-9_]*) continue ;; esac
    [ "$k" = run ] && [ -e "$R/etc/init.d/$v" ] || continue
    svc_running "$v" || "$R/etc/init.d/$v" start </dev/null >/dev/null 2>&1 || b=1
  done <"$f"
  [ "$b" = 1 ] && r=1 || rm -f "$f"
}
dns_confs() {
  for q in $(pidof dnsmasq 2>/dev/null); do
    tr '\0' '\n' <"$R/proc/$q/cmdline" 2>/dev/null |
      awk 'p { print; p = 0 } /^-C$/ { p = 1 } /^--conf-file=/ { sub(/^--conf-file=/, ""); print }'
  done
}
left_ok() {
  grep -qE '"mode": *"on"' "$R/etc/homensai-ov/mode.json" 2>/dev/null || return 1
  m=${1##*/}; m=${m#dnsmasq.d.}; m=${m#resolv.conf.}; m=${m#dnsmasq.conf.}
  case "$m" in wgclient[0-9]*|ovpnclient[0-9]*) ;; *) return 1 ;; esac
  case "$m" in *[!a-z0-9]*) return 1 ;; esac
  [ -n "$(find "$1" -maxdepth 0 -mmin +5 2>/dev/null)" ] || return 1
  if uci -q get "network.$m" >/dev/null 2>&1; then [ "$(uci -q get "network.$m.auto")" = 0 ] || return 1; fi
  [ ! -e "$R/sys/class/net/$m" ] || return 1
  [ "$(ubus call "network.interface.$m" status 2>/dev/null | jsonfilter -e @.up 2>/dev/null)" != true ] || return 1
  for c in $(dns_confs); do
    [ "$c" != "${1#$R}" ] || return 1
    ! grep -qsF -e "${1#$R}" "$R$c" || return 1
  done
  return 0
}
left_list() {
  for p in "$R"/tmp/dnsmasq.d.* "$R"/tmp/resolv.conf.d/resolv.conf.* "$R"/var/etc/dnsmasq.conf.*; do
    [ -e "$p" ] && left_ok "$p" && echo "$p"
  done
}
left_off() {
  for p in $(left_list); do
    left_ok "$p" || continue
    NX=$((NX + 1)); rm -rf "$p" || r=1
  done
}
'''
FULL_OFF_MAIN = r'''rm -f "$T"
mkdir -p "$G" "$R/tmp" || exit 1
k=0
while fw_busy && [ $k -lt 10 ]; do sleep 1; k=$((k + 1)); done
for it in $items; do
  case "$it" in
    hooks) if fw4; then NH=unread; else ipt_off "$G/ipt-hooks" "$HOOKRE"; NH=$n; body_off; NH=$((NH + NB)); fi ;;
    fwrule) fw_off ;;
    cron) cron_off ;;
    services) svc_off ;;
    leftovers) left_off ;;
  esac
done
rm -f "$T"
NL=${NL%,}; NS=${NS%,}; NK=${NK%,}
echo "hooks=$NH fwrule=$NF cron=$NC links=${NL:--} stopped=${NS:--} kept=${NK:--} leftovers=$NX"
[ "$strict" = 1 ] || exit 0
exit $r
'''
FULL_ON_MAIN = r'''rm -f "$T"
for it in $items; do
  case "$it" in
    services) svc_on ;;
    fwrule) fw_on; ipt_on "$G/ipt-fw" ;;
    cron) cron_on ;;
    hooks) ipt_on "$G/ipt-hooks" ;;
  esac
done
rm -f "$T"
left=
for k in ipt-hooks fw-rules ipt-fw cron/.taken services; do [ ! -e "$G/$k" ] || left="$left$k,"; done
left=${left%,}
echo "left=${left:--}"
exit 0
'''
FULL_READ = FULL_LIB + r'''rm -f "$T"
if fw_busy; then echo busy; exit 0; fi
if fw4; then echo "N hooks"; else
  ipt_scan "$HOOKRE" | sed 's/^/H /'
  if body_idle; then ipt_scan "$BODYRE" | sed 's/^/B /'; fi
fi
ipt_scan "$FWK" | sed 's/^/F /'
for s in $(fw_secs); do [ "$(uci -q get "firewall.$s.enabled")" = 0 ] || echo "U $s"; done
for m in $CRON; do
  [ ! -e "$CT/crontabs.d/$m" ] || echo "C tmp.$m"
done
! grep -q -e "$CRONRE" "$CT/root" 2>/dev/null || echo "C root"
for s in $SVC; do
  if svc_kept "$s"; then echo "K $s"; continue; fi
  svc_links "$s" | sed 's/^/L /'
  [ ! -e "$R/etc/init.d/$s" ] || ! svc_running "$s" || echo "R $s"
done
left_list | sed 's/^/X /'
rm -f "$T"
echo E
'''
_FULL_KIND = {'H': 'hooks', 'B': 'hooks', 'F': 'fwrule', 'U': 'fwrule', 'C': 'cron', 'L': 'services', 'R': 'services', 'X': 'leftovers'}
_FULL_SUM = re.compile(r'hooks=([0-9]{1,6}|unread) fwrule=([0-9]{1,6}) cron=([0-9]{1,6}) links=([A-Za-z0-9_,-]{1,400}) '
                       r'stopped=([A-Za-z0-9_,-]{1,200}) kept=([A-Za-z0-9_,-]{1,200}) leftovers=([0-9]{1,6})\Z')
_FULL_LEFT = re.compile(r'left=([A-Za-z0-9_.,/-]{1,200})\Z')


def _count(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


def gl_full(b):
    """a12-84: does the copy (as the daemon uses it, ov_main._full) take the rest of GL's VPN family?"""
    return isinstance(b, dict) and b.get('full') is True


def _items(items):
    return ' '.join(i for i in FULL_ITEMS if i in (items or []))


def full_off_text(items, strict):
    """The `sh -s` text that takes the family items (FULL_ITEMS order) off GL; strict = the healer (rc 1 when a piece stays), else the
    hand-off (rc 0: a piece that stays is the healer's next check, never a reason to give the router back to GL). One summary line out."""
    return 'items="%s"\nstrict=%d\n' % (_items(items), 1 if strict else 0) + FULL_LIB + FULL_OFF_MAIN


def full_on_text(items=FULL_ITEMS):
    """The `sh -s` text of the return: what the records say goes back (services, the fw3 rules, cron, the hooks); rc 0 always, one line
    `left=<records left>` out."""
    return 'items="%s"\n' % _items(items) + FULL_LIB + FULL_ON_MAIN


def full_facts(text):
    """The output of FULL_READ -> {item: count of GL pieces of the family found} or None (unread: the read did not complete)."""
    lines = (text if isinstance(text, str) else '').split('\n')
    if 'E' not in lines:
        return None
    out = dict((i, 0) for i in FULL_ITEMS)
    kept = []
    for line in lines:
        k = _FULL_KIND.get(line[:1]) if line[1:2] == ' ' else None
        if k:
            out[k] += 1
        elif line[:2] == 'K ' and line[2:] in ('tailscale', 'zerotier'):
            kept.append(line[2:])  # F84-03: a remote-access service the owner has on (uci enable 1): left running by design
    if 'N hooks' in lines:
        out['hooks'] = None  # F84-08: fw4 (nft) firmware - GL's hooks are in nft, not read here: «not checked», never 0
    out['kept'] = sorted(kept)
    out['unread'] = ['hooks'] if out['hooks'] is None else []
    return out


def full_summary(text):
    """The last line of full_off_text -> [[key, value]] for the event line or None."""
    for line in reversed((text if isinstance(text, str) else '').split('\n')):
        m = _FULL_SUM.match(line.strip())
        if m:
            return [['hooks', m.group(1) if m.group(1) == 'unread' else int(m.group(1))], ['fwrule', int(m.group(2))],
                    ['cron', int(m.group(3))], ['links', m.group(4)], ['stopped', m.group(5)], ['kept', m.group(6)],
                    ['leftovers', int(m.group(7))]]
    return None


def full_left(text):
    """The last line of full_on_text -> the records still on flash ([] = all given back) or None."""
    for line in reversed((text if isinstance(text, str) else '').split('\n')):
        m = _FULL_LEFT.match(line.strip())
        if m:
            return [] if m.group(1) == '-' else [x for x in m.group(1).split(',') if x]
    return None


# a12-98 G-06: the services record names a GL service as «run» only at the hand-off / a rolled-back return (strict=0): one GL started while the
# mode ran (the healer stops it again, strict=1) was not running before the takeover - the return never starts it (only the links stay a union).
# a12-98 G-05: the fw3 part of the family alone, as the first step of the return (gl_restore_steps): the uci values back before any reload of GL.
# rc 0 always (a GL fw3 rule is never the LAN's way out: a value that stays is named by FULL_ON / VPN-OWN-281 as before).
FW_UCI_ON = FULL_LIB + 'rm -f "$T"\nfw_on\nrm -f "$T"\nexit 0\n'

# a12-98 G-02 (owner 28.11 ~14:05, ONE rule: never a direct way out): while the hold waits for GL's VPN the module itself raises GL's VPN again
# every ov_main.HOLD_RAISE_EVERY s (only once netifd answers): GL's vpn-client start (its route policy, rtp2.sh), then each GL client the hold
# waits for that uci still knows - one that netifd shows up but that carries nothing is taken down first (a WireGuard / OpenVPN client
# stuck without its server comes up anew). One line out: raise=<clients raised> fail=<rc>.
GL_RAISE_TIMEOUT = 60
_RAISE_MAIN = r'''r=0; n=0
[ ! -x /etc/init.d/vpn-client ] || /etc/init.d/vpn-client start </dev/null >/dev/null 2>&1 || r=1
for d in $devs; do
  uci -q get "network.$d" >/dev/null 2>&1 || continue
  if ubus call "network.interface.$d" status 2>/dev/null | grep -q '"up": *true'; then
    ubus call "network.interface.$d" down >/dev/null 2>&1
    sleep 1
  fi
  ubus call "network.interface.$d" up >/dev/null 2>&1 || r=1
  n=$((n + 1))
done
echo "raise=$n fail=$r"
exit $r
'''


# a12-103: the raise of the watch after the return (ov_main.cmd_gl_lan_watch) skips a client GL has disabled (network.<client>.disabled=1)
_RAISE_SKIP = '  uci -q get "network.$d" >/dev/null 2>&1 || continue\n'
_RAISE_ENABLED = _RAISE_MAIN.replace(_RAISE_SKIP, _RAISE_SKIP + '  [ "$(uci -q get "network.$d.disabled")" != 1 ] || continue\n')


def gl_raise_text(devs, enabled=False):
    """The `sh -s` text that raises GL's VPN again (G-02); only GL client names (ov_import) reach it. a12-103: enabled = only the clients
    GL has not disabled (the watch after the return)."""
    ok = [d for d in devs or [] if isinstance(d, str) and (ov_import.GL_WG_CLIENT.match(d) or ov_import.GL_OVPN_CLIENT.match(d))]
    return 'devs="%s"\n' % ' '.join(ok) + (_RAISE_ENABLED if enabled is True else _RAISE_MAIN)


# a12-101 G-02 (stand -99, a power cut during the hold: «370 n=1» at 192 s of uptime while GL's ovpnclient3 had gone table -> nat by
# itself, then «232 miss=ovpnclient3:table» 0.7 s later; again at 305 s after it had reached probe - GL confirmed only at 359 s instead of
# ~150 s on -97, the LAN back after 476 s): the raise restarted a GL client that was making progress. Now every check notes the stage of
# each GL client from its miss (table < rule < nat = fwfail < forward < mark < probe; the confirmed one ends the hold) and when it last
# went UP. The raise is due only when (1) GL_RAISE_FIRST s passed since the first unconfirmed check of this boot (netifd + GL had a fair
# chance), (2) GL_RAISE_EVERY s since the last raise, (3) no GL client went up a stage during the last GL_RAISE_EVERY s, (4) before the
# first raise no client that reached nat or later went up during the last GL_RAISE_LATE s (GL builds its firewall / its tunnel answers:
# never cut that, but a client stuck there is still raised, the block never waits for nothing). A stage that only went down (GL's own
# reconnect) is no progress. A client the check said nothing about (unread) keeps what was known. The record lives in RAM
# (<ram>/gl-hold-raise.json {t0, at, n, prog: {client: {r, t}}}); a record of another boot (a time ahead of now) starts again.
HOLD_STAGE = {'table': 1, 'rule': 2, 'nat': 3, 'fwfail': 3, 'forward': 4, 'mark': 5, 'probe': 6}
HOLD_STAGE_FAR = 3
GL_RAISE_EVERY = 120
GL_RAISE_FIRST = 180
GL_RAISE_LATE = 300
# a12-106 (stand -105 R2: the hold after the boot was confirmed through one GL client at ~155 s, the LAN rule's client ovpnclient3 came up
# only at ~267 s; the watch after the hold kept the hold's timers: the first raise not before 180 s of the hold and 300 s after a client
# reached nat): the watch after a return (the LAN is released already, GL carries through another client or GL's own kill switch holds it)
# raises a client still not up GL_LAN_RAISE_FIRST s after it began (or at once when the hold's record is older) when no client went up a
# stage during the last GL_LAN_RAISE_QUIET s - the rule «never reset a client that makes progress» with the window GL needs between two
# stages (stand -105 K2: table -> nat 1 s, nat -> mark 10 s, mark -> confirmed 22 s); later raises every GL_RAISE_EVERY s as before.
GL_LAN_RAISE_FIRST = 30
GL_LAN_RAISE_QUIET = 60


def gl_hold_stages(miss):
    """The miss of a confirmation check -> {GL client: stage} (only valid GL client names and known words)."""
    out = {}
    for part in miss.split(',') if isinstance(miss, str) else []:
        dev, _, what = part.partition(':')
        if what in HOLD_STAGE and (ov_import.GL_WG_CLIENT.match(dev) or ov_import.GL_OVPN_CLIENT.match(dev)):
            out[dev] = HOLD_STAGE[what]
    return out


def _raise_num(v, default):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 else default


def gl_raise_step(st, devs, miss, now, first=None, quiet=None):
    """One unconfirmed check of the hold -> (the new raise record, the raise is due). The caller adds the raise itself (n + 1, at = now).
    a12-106: first / quiet (the watch after a return: GL_LAN_RAISE_FIRST / GL_LAN_RAISE_QUIET) replace GL_RAISE_FIRST and the progress
    windows (GL_RAISE_EVERY / GL_RAISE_LATE) of the first raise; None = the hold's values."""
    st = st if isinstance(st, dict) else {}
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and v <= now  # noqa: E731
    n = st.get('n')
    n = n if isinstance(n, int) and not isinstance(n, bool) and n >= 0 else 0
    t0, at, old = st.get('t0'), st.get('at'), st.get('prog')
    if not num(t0):
        if st.get('t0') is None and num(at):  # a record of -98 .. -100 ({at, n}): its timer start
            t0 = at
        else:  # the first check of this boot, or a clock of another boot
            t0, at, old = now, now, None
    if not num(at) or at < t0:
        at = t0
    old = old if isinstance(old, dict) else {}
    stages = gl_hold_stages(miss)
    prog = {}
    for d in devs or []:
        if not isinstance(d, str) or not (ov_import.GL_WG_CLIENT.match(d) or ov_import.GL_OVPN_CLIENT.match(d)):
            continue
        p = old.get(d)
        r0, t = (p.get('r'), p.get('t')) if isinstance(p, dict) else (None, None)
        known = isinstance(r0, int) and not isinstance(r0, bool) and num(t)
        r = stages.get(d)
        if r is None:
            if known:
                prog[d] = {'r': r0, 't': t}
            continue
        if not known or r > r0:
            t = now
        prog[d] = {'r': r, 't': t}
    win = _raise_num(quiet, GL_RAISE_EVERY)
    busy = any(now - p['t'] < win for p in prog.values())
    far = n == 0 and any(p['r'] >= HOLD_STAGE_FAR and now - p['t'] < _raise_num(quiet, GL_RAISE_LATE) for p in prog.values())
    # a12-106: the watch's first raise needs no gap after t0
    gap = now - at >= GL_RAISE_EVERY or (n == 0 and _raise_num(quiet, None) is not None)
    due = bool(prog or devs) and now - t0 >= _raise_num(first, GL_RAISE_FIRST) and gap and not busy and not far
    return {'t0': t0, 'at': at, 'n': n, 'prog': prog}, due


def net_dump_names(text):
    """a12-98 G-01: `ubus call network.interface dump` -> the interface names netifd has (sorted) or None (no answer / not JSON)."""
    try:
        x = json.loads(text) if isinstance(text, str) and text.strip() else None
    except ValueError:
        return None
    if not isinstance(x, dict) or not isinstance(x.get('interface'), list):
        return None
    return sorted({i['interface'] for i in x['interface'] if isinstance(i, dict) and isinstance(i.get('interface'), str)})


# a12-98 G-04 (owner 28.11 13:40: «всё, что мы выключили, должно сразу полностью подняться и работать как было»): the check «GL before = after»
# (VPN-OWN-158) also compares the parts of GL that live only in the kernel / RAM / processes. The snapshot «before» is read at the enable
# (<conf>/gl-before.json, before the first change of GL, only with a fresh copy) with GL_SNAP_READ (+ the uci network VPN rules and the client
# tables of gl_facts), and again at every end of a return: right after GL's part (deep=False: uci rules, the fw3 VPN rules in the kernel, GL's
# cron line in RAM, the running GL VPN-family services) and at the end of the hold (deep=True when GL's VPN was confirmed: also the kernel ip
# rules of every GL client up now and the per-client dnsmasq of those clients). Only what GL had before counts (a later piece GL adds is no
# difference, except the services: the same set); an unread side compares nothing.
GL_SNAP_READ = FULL_LIB + r'''rm -f "$T"
ip -4 rule show 2>/dev/null | sed 's/^/I /'
ipt_scan "$FWK" | sed -n 's/.*--comment "!fw3: \([A-Za-z0-9_]*\)".*/F \1/p' | sort -u
! grep -q -e "$CRONRE" "$CT/root" 2>/dev/null || echo C
for s in $SVC; do [ ! -e "$R/etc/init.d/$s" ] || ! svc_running "$s" || echo "S $s"; done
for c in $(dns_confs); do echo "D ${c##*/}"; done
rm -f "$T"
echo E
'''
GL_SNAP_TIMEOUT = 15
_SNAP_RULE = re.compile(r'[0-9]{1,5}: (?:.* )?lookup ([0-9]{4})(?: .*)?\Z')  # the last `lookup <table>` (Lua twin: snap_rule)
_SNAP_DNS = re.compile(r'dnsmasq\.conf\.((?:wgclient|ovpnclient)[1-9][0-9]{0,3})\Z')


def gl_snap_read(text, tables):
    """GL_SNAP_READ output + the GL client tables ({client: table}) -> the snapshot {'iprules': ['<line>'] (rules naming a GL client table),
    'fw': [fw3 VPN rule names in the kernel], 'cron': bool, 'svc': [running services], 'dns': [clients with their own dnsmasq]} or None."""
    lines = (text if isinstance(text, str) else '').split('\n')
    if 'E' not in lines:
        return None
    tabs = set(v for v in tables.values() if isinstance(v, str)) if isinstance(tables, dict) else set()
    out = {'iprules': [], 'fw': [], 'cron': False, 'svc': [], 'dns': []}
    for line in lines:
        k, v = line[:2], ' '.join(line[2:].split())
        if k == 'I ':
            m = _SNAP_RULE.match(v)
            if m and m.group(1) in tabs and v not in out['iprules']:
                out['iprules'].append(v)
        elif k == 'F ':
            if re.match(r'[A-Za-z0-9_]{1,64}\Z', v) and v not in out['fw']:
                out['fw'].append(v)
        elif line == 'C':
            out['cron'] = True
        elif k == 'S ':
            if re.match(r'[A-Za-z0-9_]{1,40}\Z', v) and v not in out['svc']:
                out['svc'].append(v)
        elif k == 'D ':
            m = _SNAP_DNS.match(v)
            if m and m.group(1) not in out['dns']:
                out['dns'].append(m.group(1))
    for key in ('iprules', 'fw', 'svc', 'dns'):
        out[key].sort()
    return out


def _strs(x, k):
    v = x.get(k)
    return [i for i in v if isinstance(i, str)] if isinstance(v, list) else None


def gl_snap_diff(before, after, deep=False):
    """The snapshot items that differ (VPN-OWN-158 names them): netrules (uci network VPN rules), fwkernel (a fw3 VPN rule GL had in the
    kernel is missing), cronram (GL's cron line in RAM), svcrun (the running GL VPN-family services); deep only: iprules (a kernel rule of a
    GL client up now is missing), dnsmasq (the own dnsmasq of a GL client up now is missing). after['up'] / after['tables'] = the GL clients
    up now / their tables."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return []
    out = []
    bn, an = _strs(before, 'netrules'), _strs(after, 'netrules')
    if bn is not None and an is not None and sorted(bn) != sorted(an):
        out.append('netrules')
    bf, af = _strs(before, 'fw'), _strs(after, 'fw')
    if bf is not None and af is not None and any(i not in af for i in bf):
        out.append('fwkernel')
    if before.get('cron') is True and after.get('cron') is False:
        out.append('cronram')
    bs, as_ = _strs(before, 'svc'), _strs(after, 'svc')
    if bs is not None and as_ is not None and sorted(bs) != sorted(as_):
        out.append('svcrun')
    up = _strs(after, 'up')
    if deep and up:
        tabs = after.get('tables') if isinstance(after.get('tables'), dict) else {}
        want = [tabs[c] for c in up if isinstance(tabs.get(c), str)]
        bi, ai = _strs(before, 'iprules'), _strs(after, 'iprules')
        if bi is not None and ai is not None:
            for r in bi:
                m = _SNAP_RULE.match(r)
                if m and m.group(1) in want and r not in ai:
                    out.append('iprules')
                    break
        bd, ad = _strs(before, 'dns'), _strs(after, 'dns')
        if bd is not None and ad is not None and any(c in up and c not in ad for c in bd):
            out.append('dnsmasq')
    return out


# a12-98 G-06: the family records a finished return left go aside (<conf>/gl-neutral.stale, the last episode only): $1 = the records folder,
# $2 = the folder aside, the rest = the top names (ov_main.records_stale). One line out: moved=<names>.
RECORDS_STALE_SH = ('g=$1; d=$2; shift 2; rm -rf "$d" && mkdir -p "$d" || exit 1; m=; '
                    'for n in "$@"; do [ ! -e "$g/$n" ] || { mv "$g/$n" "$d/" && m="$m$n,"; }; done; echo "moved=${m%,}"')


def records_moved(text):
    """The line of RECORDS_STALE_SH -> the names moved ([] = none / not run)."""
    for line in reversed((text if isinstance(text, str) else '').split('\n')):
        m = re.match(r'moved=([A-Za-z0-9_.,-]{0,200})\Z', line.strip())
        if m:
            return [x for x in m.group(1).split(',') if x]
    return []


# a12-100 (stand -99: a new WireGuard server for the pair member that does not carry the LAN - the bridge carried - made its first
# handshake ~195 s later, uptime 814 -> 1009 with no event in between, so the way back to WireGuard took 411 s): right after such a server
# change the module kicks the handshake of the new peer in the background - after 6 s and then every 20 s (at most 7 kicks, ~126 s) while
# the peer is still there and has no handshake yet, its persistent keepalive goes 0 -> k (the kernel sends a keepalive at once = a new
# handshake initiation, and WireGuard's own retries start anew). Only WireGuard's own packets to the server's endpoint: nothing of the LAN
# or the router goes anywhere else (no route, no rule, no probe address changes). $1 = the device, $2 = the peer key, $3 = its keepalive.
# a12-104 (stand -102, bridge on: the Lua daemon crashed at every kick with «ov_exec: unsafe command argument» -> procd crash loop -> the
# watchdog returned to GL): the text is an argv element of `sh -c` and the Lua executor refuses any argument with a single quote (it
# single-quotes every argument), so the awk program is in double quotes with escaped $ - the text has no single quote (test_ov_fix104).
WG_KICK_LOOP = ('n=0; sleep 6; while :; do wg show "$1" peers 2>/dev/null | grep -qxF -e "$2" || exit 0; '
                'wg show "$1" latest-handshakes 2>/dev/null | awk -v k="$2" "\\$1==k && \\$2>0 {f=1} END {exit !f}" && exit 0; '
                'wg set "$1" peer "$2" persistent-keepalive 0; wg set "$1" peer "$2" persistent-keepalive "$3"; '
                'n=$((n+1)); [ "$n" -lt 7 ] || exit 0; sleep 20; done')
WG_KICK_SH = '( ' + WG_KICK_LOOP + ' ) </dev/null >/dev/null 2>&1 &'
_WG_PUB = re.compile(r'[A-Za-z0-9+/]{43}=\Z')


def wg_kick_argv(dev, pub, keepalive):
    """The background kick of a new peer's handshake (WG_KICK_SH) or None (not our WireGuard device / not a WireGuard key)."""
    if not isinstance(dev, str) or not ov_kernel.DEV.match(dev) or not isinstance(pub, str) or not _WG_PUB.match(pub):
        return None
    return ['sh', '-c', WG_KICK_SH, 'sh', dev, pub, str(_ka(keepalive))]


def gl_client_table_map(sections):
    """{GL VPN client: its routing table (uci ip4table)} (see gl_client_tables)."""
    out = {}
    for s in sections or []:
        n, t = s.get('.name'), s.get('ip4table')
        if s.get('proto') in ('wgclient', 'ovpnclient') and isinstance(n, str) and isinstance(t, str) and re.match(r'[1-4][0-9]{3}\Z', t) and \
                (ov_import.GL_WG_CLIENT.match(n) or ov_import.GL_OVPN_CLIENT.match(n)):
            out[n] = t
    return out


def gl_heal_batch(due):
    """F84-01: the family items one tick of the healer takes (the rest stay due for the next ticks): services alone (a GL service stop may
    be slow; first, so a cheap item GL brings back every minute never starves it - its own back-off spaces it), else the cheap items
    together (one shell)."""
    if 'services' in (due or []):
        return ['services']
    return [i for i in FULL_NO_BACKOFF if i in (due or [])]
