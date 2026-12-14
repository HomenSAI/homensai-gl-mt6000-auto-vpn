# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""The best server inside a channel (2.1.0, docs/architecture/SERVER-PICK-DESIGN-2026-11-02.ru.md).

Python counterpart of lua/server_pick.lua - the same reading, ranking, file order, switch steps and published block
(shared cases: router/tests/server_pick_cases.json). Pure logic over an injected `io`; the monitor runs job() off its
loop (agent.py: a thread, Lua: a child process) at most every MEASURE_EVERY seconds and right after a channel failure.

GL firmware facts (MT3000, GL 4.x, read 02.11.2026): every VPN tunnel is a route_policy rule (tunnel_id, via_type, via,
group_id, peer_id | client_id, profiles='/etc/vpn_profiles.d/profile<tunnel_id>'). The profiles file holds one candidate
per line, `[proto:]<group>_<id>`. /usr/bin/tunnel-switch.sh takes the NEXT line after the current one, round robin,
without looking at ping. So:
  * measure  OpenVPN: TCP connect time to the first reachable `remote` (ICMP is closed on some servers);
             WireGuard: busybox ping of `end_point` (a name may move to another machine; ping resolves it); CR-10:
             a server may drop ICMP, so the CURRENT peer whose ping fails is still alive while its interface shook
             hands less than HANDSHAKE_FRESH s ago (`wg show <iface> latest-handshakes`; alive, latency unknown);
             from the router itself through the WAN, without raising a tunnel. Not LAN traffic: no leak rule applies;
  * order    the best live server is put right after the current line, so the firmware's own round robin takes it
             next (no switch of ours); written atomically and only when the text changes;
  * switch   an IDLE (not carrying) failed tunnel gets the best server the way tunnel-switch.sh does it (uci + ifdown/
             ifup of that interface only). Refused while the tunnel carries traffic, while the firmware's own switch
             holds its lock, with Auto off or with the owner switch `server_pick` off (default off until the router
             check). Hysteresis: a working server is replaced only by one >= 20 % faster; <= CHANGES per hour per tunnel.
  * stage 2  (MT3000 02.11.2026: a change made outside the pair cost the working channel a 7 s LAN stall and a pair
             readopt) the job never switches itself any more: it writes the hand-off CHANGE and the Auto supervisor
             (pair_auto.server_* / lua/pair.lua) changes the idle reserve inside its own lock, re-binds its session
             (rebind()), waits for the tunnel (CONNECT_WAIT), verifies it through the tunnel and rolls back on failure.
  * stage 3  the same for the FAILED PRIMARY while the traffic is on the reserve after an automatic switch (journal
             COMMITTED): rebind(role='source') re-binds the open journal too, so the normal return brings the traffic
             back to the primary on its new server; WireGuard mirrors GL's update_provider_config (PROVIDER_SCRIPT).
Every measurement and switch is gated by the owner switch; with it off the block lists the candidates only.
"""
import json
import math
import re

import server_place

PICKED='SERVER-PICKED'
FAILED='SERVER-PICK-FAILED'
WAITING='SERVER-PICK-WAITING-VENDOR'
LIMIT='SERVER-PICK-LIMIT'
CARRYING='SERVER-PICK-CARRYING'
OFF='SERVER-PICK-OFF'
REQUESTED='SERVER-PICK-REQUESTED'
DEFERRED='SERVER-PICK-DEFERRED'
CHANGING='SERVER-CHANGING'  # the Auto status reason while its own server change waits for the tunnel (stage 2)
# a12-65 (A-DESIGN P3): a new WireGuard server without a handshake within WG_HANDSHAKE_WAIT s is rolled back at once, and a
# server that did not come up is not picked again for REJECT_HOLD s; EXHAUST_COUNT different failed servers of one tunnel
# within EXHAUST_WINDOW s stop its changes for EXHAUST_WINDOW s (pair stage 2/3 and the lane repair share this memory)
NO_HANDSHAKE='WG-SERVER-NO-HANDSHAKE'
EXHAUSTED='SERVER-PICK-EXHAUSTED'
# a12-66 (SRV-NOHS, stand 21.11.2026: de684/de688 never answered after the change, de1556 in 3 s; key and address were right
# by the provider list): before the tunnel is touched, the WireGuard candidate must answer a probe handshake from a temporary
# interface within PROBE_WAIT s (PROBE_SCRIPT). No answer -> nothing written, the candidate rejected like NO_HANDSHAKE.
# a12-70 (PROTOCOL-CODE-LESSONS T2/T3, PROTOCOL-DOCS-LESSONS R2): 5 s was ONE initiation (WireGuard retries every 5 s + up to
# 333 ms; a server under load answers the first one with a cookie, the handshake can finish only with the second one, >= 5 s).
# The probe now waits PROBE_WAIT = 12 s (3 initiations: 0, ~5.2, ~10.5 s); the first handshake ends it at once (the traffic
# moves on the first handshake); no handshake in 12 s is told apart by an nft counter of the UDP packets from the server to
# the probe's port: none at all -> SILENT (key unknown / old timestamp / server off / blocked), cookie replies (UDP length
# 72) without a handshake response (100) -> LOADED. The old 5 s code (VPN-SRV-052) is superseded by VPN-SRV-063 and never
# emitted. The endpoint given to `wg set` is an IPv4 literal only (T8: `wg` resolves a name itself, up to 15 retries,
# >= 72 s); a candidate with a host name is not probed (exit 14: no verdict, the change goes on with its check).
SILENT='WG-SERVER-SILENT'
LOADED='WG-SERVER-LOADED'
PROBE_WAIT=12
PROBE_LOCK_WAIT=15  # Codex 22.11: Auto waits <= 15 s for a provider-check probe of the same hvp<N> (12 s window + setup)
PROBE_SECONDS=30  # a12-70: 12 s + setup (QEMU emulator: up to 23 s in all); the exec bound, never the window
# a12-70 (T4/R4, PROTOCOL-DOCS-LESSONS 4.6): a failed check before the wall clock is synced after a boot is no evidence
# (WireGuard handshakes carry a wall-clock timestamp, latest-handshake is wall time, OpenVPN TLS checks dates): the clock is
# trusted once NTP reported a sync (CLOCK_FILE, written by /etc/hotplug.d/ntp/25-homensai-vpn) or CLOCK_GRACE s of uptime passed
CLOCK_UNSYNCED='SERVER-CHECK-CLOCK-UNSYNCED'
CLOCK_FILE='ntp-synced'
CLOCK_GRACE=600
# a12-71 (Nano ac50b097 X1): a candidate whose check failed before the clock sync (no evidence) is not picked again for
# CLOCK_HOLD s (state 'clock_hold' in the RAM runtime file, never an evidence, never counted for exhaustion): no tight re-probe loop
CLOCK_HOLD=120
# a12-70 (owner 22.11 09:50: the NordVPN account is also used on his other devices; VPN-CLIENTS-CODE-LESSONS 1.5/6.2): AUTH_FAILED
# like the NordVPN client - a server is excluded only at the AUTH_K-th failure in a row (setting server_auth_fails, default 3),
# before that it pauses AUTH_PAUSE s (OVPN-AUTH-RETRY-PAUSED); AUTH_FAILED from >= 2 different hosts within ACCOUNT_WINDOW s is an
# ACCOUNT problem (ACCOUNT-SESSION-LIMIT-SUSPECTED): no server is penalised and no new OpenVPN session is opened for ACCOUNT_HOLD s
ACCOUNT_LIMIT='ACCOUNT-SESSION-LIMIT-SUSPECTED'
AUTH_PAUSED='OVPN-AUTH-RETRY-PAUSED'
AUTH_K_DEFAULT=3
AUTH_K_MIN=1
AUTH_K_MAX=10
AUTH_PAUSE=120
AUTH_WINDOW=1800
ACCOUNT_WINDOW=600
ACCOUNT_HOLD=1800
# a12-70 NANO-A (Nano ac50b097 X4; owner X2: the provider's refusals are a RATE limit, not a session limit): the suspicion is shown
# for ACCOUNT_HOLD s, but a new OpenVPN session (a server change = the recovery of a failed channel, the lane move) waits only
# ACCOUNT_RETRY s after the last account refusal, doubling with each refusal of the same hold (300, 600, 1200, 1800 s at most)
ACCOUNT_RETRY=300
AUTH_RECENT_MAX=16
# a12-70 (coordinator 22.11: the owner's MT6000 and phone share the NordVPN account): the session budget of an account -
# used = our tunnels + account_sessions_other (owner setting, default 2 since a12-102), limit = account_sessions_limit (default 10). The
# WireGuard probe is the only EXTRA session the product opens (a server change is a replacement: GL closes the old one
# first): at the limit it is skipped (ACCOUNT-SESSION-BUDGET-FULL), the change goes on with its check; an AUTH_FAILED with
# used >= limit - BUDGET_NEAR is the account (ACCOUNT-SESSION-LIMIT-SUSPECTED), never a host exclusion
BUDGET_FULL='ACCOUNT-SESSION-BUDGET-FULL'
BUDGET_OTHER_DEFAULT=2  # a12-102 (owner decision sessions_others=2: the MT6000 and the phone share the account)
BUDGET_LIMIT_DEFAULT=10
BUDGET_MAX=50
BUDGET_NEAR=1
# a12-70 (WireGuard whitepaper §6.5, PROTOCOL-DOCS-LESSONS R1; stand -69 m69-ovlane: ovpnclient2 stayed «up» under a full block):
# the second dead-tunnel signal - the tunnel's sent bytes grow while its received bytes do not for >= TXRX_WINDOW s (keepalives
# allowed: TXRX_IDLE bytes per 10 s + 2) - replaces «handshake younger than 180 s by the wall clock» (CR-10) for the current server
DATA_SILENT='TUNNEL-DATA-SILENT'
TXRX_WINDOW=15
TXRX_STALE=300
TXRX_IDLE=32
TXRX_FILE='tunnel-txrx.json'
# a12-67 (owner 21.11.2026 ~22:05): OpenVPN candidates got a connect test of a temporary openvpn instance; a12-69: no session
# before the change any more (OVPN_PROBE_SCRIPT: the stand evidence) - the change itself is the test, AUTH_FAILED / TLS / no
# connect / connected without traffic are read after it (server_health.change_evidence); one session per host per
# OVPN_PROBE_EVERY s (NordVPN's fresh-session limit) and the account-busy wait stay; a host that is the
# current server of another channel is refused for both protocols (WG-SERVER-HOST-SHARED / OVPN-SERVER-HOST-SHARED). The names and
# numbers of 053..056 are the ones of branch fix/a12-66-dead (its evidence codes): VPN-SRV-053 WG-SERVER-HOST-SHARED, 054
# OVPN-SERVER-AUTH-FAILED, 055 OVPN-SERVER-TLS-FAILED, 056 OVPN-SERVER-NO-CONNECT; 061 OVPN-SERVER-HOST-SHARED is this branch's own
WG_HOST_SHARED='WG-SERVER-HOST-SHARED'
OVPN_AUTH_FAILED='OVPN-SERVER-AUTH-FAILED'
OVPN_TLS_FAILED='OVPN-SERVER-TLS-FAILED'
OVPN_NO_CONNECT='OVPN-SERVER-NO-CONNECT'
OVPN_HOST_SHARED='OVPN-SERVER-HOST-SHARED'
OVPN_PROBE_WAIT=20
OVPN_PROBE_SECONDS=10
OVPN_PROBE_EVERY=60
PROBE_REJECT=('silent','loaded','neighbour','auth-failed','tls-error')
# a12-71 (Nano a1270 X1): the verdicts of a probe that are no evidence against the server while the uplink is down or the clock is
# not synced (a connect timeout without an uplink; OpenVPN says 'silent' too, 'no-answer' is the old name of the same rc 1)
PROBE_NO_EVIDENCE=('silent','loaded','auth-failed','tls-error','no-answer')
# a12-71 (Nano a1270 X2): at the account budget limit the WireGuard probe session is not opened; the change then needs a probe verdict
# 'ok' of that very server younger than this (server_health.fresh_ok), else it waits
BUDGET_DEFER='account-budget-full-no-fresh-probe'
CODES=(PICKED,FAILED,WAITING,LIMIT,CARRYING,OFF,REQUESTED,DEFERRED)
EVENT_CODES=(PICKED,FAILED,WAITING,LIMIT)
# a12-60: the supervisor's refusals of a hand-off (CARRYING, DEFERRED) are shown too, once per tunnel and reason per NOTE_EVERY s
NOTE_CODES=(CARRYING,DEFERRED)
OUTCOME_CODES=(PICKED,FAILED,WAITING,LIMIT,CARRYING,DEFERRED,NO_HANDSHAKE,EXHAUSTED,SILENT,LOADED,CLOCK_UNSYNCED,ACCOUNT_LIMIT,AUTH_PAUSED,DATA_SILENT,BUDGET_FULL,WG_HOST_SHARED,OVPN_AUTH_FAILED,OVPN_TLS_FAILED,OVPN_NO_CONNECT,OVPN_HOST_SHARED)
WG_HANDSHAKE_WAIT=20
REJECT_HOLD=1800
EXHAUST_COUNT=3
EXHAUST_WINDOW=3600
NOTE_EVERY=600;NOTE_KEEP=86400
MEASURE_EVERY=600
RETRY_AGAIN=60  # s: a channel that keeps carrying is looked at again (a12-61)
RETRY_CARRYING=20  # s between rounds while a failed channel still carries the traffic
CHANGES=4
WINDOW=3600
TCP_TIMEOUT=1.5
TCP_ATTEMPTS=4
TCP_SAMPLES=3
PING=['ping','-c','3','-W','1','-w','5']
PING_SECONDS=8
HANDSHAKE_FRESH=180  # s (CR-10): the same 3 minutes as plain_openwrt.HANDSHAKE_STALE (WireGuard re-handshakes every 2 min)
HANDSHAKE_SECONDS=5  # bound of one `wg show <iface> latest-handshakes`
EXEC_SECONDS=20
MAX_TUNNELS=8
MAX_CANDIDATES=32
MAX_MEASURED=12
MAX_ENDPOINTS=8
MAX_TEXT=262144
RESULT='server-pick.json'
STATE='server-pick-state.json'
CHANGE='server-pick-change.json'  # the monitor job's hand-off to the Auto supervisor (stage 2)
EVENT='server-pick-event.json'    # the supervisor's last outcome, read by both monitors as history events
REQUEST_AGE=900
CONNECT_WAIT=60
SETTLE_WAIT=90
LOCKS=('/var/run/tunnel-switch-tid-%d.lock','/var/run/tunnel-switch-network-switch.lock')
TEXT={PICKED:'server of the channel changed',FAILED:'server change of the channel failed',
      WAITING:'the firmware is switching this channel itself; waiting',LIMIT:'server change limit reached (4 per hour)',
      CARRYING:'the channel carries traffic; its server is never changed',OFF:'server pick is off',
      REQUESTED:'server change handed to Auto',DEFERRED:'Auto is not ready for a server change; waiting',
      NO_HANDSHAKE:'the new WireGuard server did not answer (no handshake in 20 s); the previous one is back',
      EXHAUSTED:'three different servers of the channel did not come up within an hour; its server changes stop for 1 h',
      SILENT:'the new WireGuard server sent no packet to a test handshake (12 s); the tunnel was not touched',
      LOADED:'the new WireGuard server answered a test handshake with cookie replies only (under load, 12 s); the tunnel was not touched',
      CLOCK_UNSYNCED:'a failed server check before the clock sync is no evidence; the check repeats after the sync',
      ACCOUNT_LIMIT:'AUTH_FAILED from two different hosts: login limited by the account or the login rate (session limit or rate limit); no server is penalised, no new OpenVPN session at once, stepped retry 5/10/20/30 min',
      AUTH_PAUSED:'AUTH_FAILED below the threshold in a row: the server is kept, retry after a pause',
      DATA_SILENT:'the tunnel sends but receives nothing for 15 s: its current server is dead',
      BUDGET_FULL:'the VPN account has no free session: no test session is opened, the change replaces the old session',
      OVPN_AUTH_FAILED:'the new OpenVPN server refused the login (AUTH_FAILED) after the change; the previous server is back',
      OVPN_TLS_FAILED:'the new OpenVPN server failed the TLS handshake after the change; the previous server is back',
      OVPN_NO_CONNECT:'the new OpenVPN server did not connect within 60 s after the change; the previous server is back',
      WG_HOST_SHARED:'the new WireGuard server is the current server of another tunnel (one key, one server); the tunnel was not touched',
      OVPN_HOST_SHARED:'the new OpenVPN server is the current server of another channel; the tunnel was not touched'}

_CONFIG=re.compile(r'[a-z_]{1,32}')
_SECTION=re.compile(r'[A-Za-z0-9_@\[\]-]{1,64}')
_OPTION=re.compile(r'[A-Za-z0-9_]{1,64}')
_NAME=re.compile(r'[A-Za-z0-9_]{1,32}')
_DIGITS=re.compile(r'[0-9]{1,9}')
_LINE=re.compile(r'(?:([a-z]{1,16}):)?([0-9]{1,9})_([0-9]{1,9})')
_PROFILES=re.compile(r'/etc/vpn_profiles\.d/profile[0-9]{1,9}')
_IFACE={'openvpn':re.compile(r'ovpnclient[0-9]{1,4}'),'wireguard':re.compile(r'wgclient[0-9]{1,4}')}
_HOST=re.compile(r'[A-Za-z0-9][A-Za-z0-9.-]{0,252}')
_ENDPOINT=re.compile(r'([A-Za-z0-9][A-Za-z0-9.-]{0,252})[: ]([0-9]{1,5})')
# a12-13 CR-08 (review 10.11.2026): a WireGuard end_point with an IPv6 literal '[2001:db8::1]:51820' (Lua: endpoint_parts)
_ENDPOINT6=re.compile(r'\[([0-9A-Fa-f.:]{2,45})\]:([0-9]{1,5})')


def _endpoint(value):
    """(host, port) of 'host:port' / 'host port' / '[v6]:port', or None. Lua: endpoint_parts."""
    if not isinstance(value,str):return None
    match=_ENDPOINT.fullmatch(value)
    if match is None:
        match=_ENDPOINT6.fullmatch(value)
        if match is None or match.group(1).count(':')<2:return None
    port=int(match.group(2))
    return (match.group(1),port) if 1<=port<=65535 else None


_HOSTNAME=re.compile(r'(?=.{3,253}$)[A-Za-z0-9][A-Za-z0-9-]{0,62}(\.[A-Za-z0-9][A-Za-z0-9-]{0,62}){1,6}')
_LOCATION=re.compile(r'[^\x00-\x1f\x7f\ufffd]+')
_PING_HEAD=re.compile(r'PING [^ ]+ \(([0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3})\)')
_PING_RTT=re.compile(r'= ([0-9]{1,6}(?:\.[0-9]{1,6})?)/([0-9]{1,6}(?:\.[0-9]{1,6})?)/')
_MARK=re.compile(r'0[xX]([0-9a-fA-F]{1,8})')
_HANDSHAKE=re.compile(r'[^\s]{1,64}\t([0-9]{1,12})')


def location(value):
    """A shown server location: printable, at most 64 bytes of UTF-8 (the same byte rule in Lua), else None."""
    return value if isinstance(value,str) and _LOCATION.fullmatch(value) and len(value.encode('utf-8'))<=64 else None


def digits(value):return value if isinstance(value,str) and _DIGITS.fullmatch(value) else None


def whole_ms(value):
    """Milliseconds as a whole number (the same rounding in Lua), None when not a sane reading."""
    if isinstance(value,bool) or not isinstance(value,(int,float)) or value!=value or not 0<=value<=60000:return None
    return int(math.floor(value+0.5))


def uci_values(raw):
    """The value part of a `uci show` line -> list of strings ('a' 'b', 'it'\\''s', bare words), None when broken."""
    out=[];token=None;i=0;n=len(raw)
    while i<n:
        c=raw[i]
        if c=="'":
            end=raw.find("'",i+1)
            if end<0:return None
            token=(token or '')+raw[i+1:end];i=end+1
        elif raw[i:i+2]=="\\'":token=(token or '')+"'";i+=2
        elif c in ' \t':
            if token is not None:out.append(token);token=None
            i+=1
        else:token=(token or '')+c;i+=1
    if token is not None:out.append(token)
    return out


def parse_uci(text):
    """`uci show` text (several configs) -> {config: {section: {'.type': type, option: str | [str]}}}."""
    out={}
    if not isinstance(text,str) or len(text)>MAX_TEXT:return out
    for line in text.split('\n'):
        key,eq,raw=line.partition('=')
        if not eq:continue
        parts=key.split('.')
        if not 2<=len(parts)<=3 or not _CONFIG.fullmatch(parts[0]) or not _SECTION.fullmatch(parts[1]):continue
        values=uci_values(raw)
        if not values:continue
        section=out.setdefault(parts[0],{}).setdefault(parts[1],{})
        if len(parts)==2:section['.type']=values[0]
        elif _OPTION.fullmatch(parts[2]):section[parts[2]]=values[0] if len(values)==1 else values
    return out


def parse_mark(value):
    match=_MARK.fullmatch(value) if isinstance(value,str) else None
    return int(match.group(1),16) if match else None


def tunnels(uci):
    """route_policy rules with a tunnel id, a protocol and a profiles file, by tunnel id."""
    rows=[]
    for name,s in (uci.get('route_policy') or {}).items():
        protocol=s.get('via_type');tunnel=digits(s.get('tunnel_id'));path=s.get('profiles')
        if protocol not in _IFACE or tunnel is None or not isinstance(path,str) or not _PROFILES.fullmatch(path):continue
        via=s.get('via')
        rows.append({'section':name,'tunnel_id':int(tunnel),'protocol':protocol,
                     'interface':via if isinstance(via,str) and _IFACE[protocol].fullmatch(via) else None,
                     'group_id':digits(s.get('group_id')),'current_id':digits(s.get('client_id' if protocol=='openvpn' else 'peer_id')),
                     'profiles':path,'mark':parse_mark(s.get('mark'))})
    rows.sort(key=lambda row:(row['tunnel_id'],row['section']))
    return rows[:MAX_TUNNELS]


def parse_profiles(text):
    """Candidate lines of a profiles file -> [{'profile','group_id','profile_id'}]; blank, # and foreign lines skipped."""
    out=[];seen=set()
    if not isinstance(text,str) or len(text)>MAX_TEXT:return out
    for line in text.split('\n'):
        s=line.strip(' \t\r')
        match=_LINE.fullmatch(s)
        if not match or s in seen:continue
        seen.add(s);out.append({'profile':s,'group_id':match.group(2),'profile_id':match.group(3)})
        if len(out)>=MAX_CANDIDATES:break
    return out


def endpoints(protocol,section):
    raw=section.get('remote' if protocol=='openvpn' else 'end_point') if isinstance(section,dict) else None
    out=[]
    for value in ([raw] if isinstance(raw,str) else raw if isinstance(raw,list) else []):
        parts=_endpoint(value)
        if parts and len(out)<MAX_ENDPOINTS:out.append({'host':parts[0],'port':parts[1]})
    # Provider peers (NordVPN via GL) keep no end_point in uci; their name is the server host name (MT3000, 02.11.2026).
    name=section.get('name') if isinstance(section,dict) and protocol=='wireguard' and not out else None
    if isinstance(name,str) and _HOSTNAME.fullmatch(name):out.append({'host':name,'port':51820})
    return out


def _filled(value):
    return isinstance(value,str) and value.strip(' \t')!='' or isinstance(value,list) and any(_filled(x) for x in value)


def switchable(protocol,section,uci):
    """A candidate this supervisor may change to. OpenVPN: yes (its client section is the whole config). WireGuard: only
    a peer whose uci holds what GL's netifd wgclient.sh builds the tunnel from: a host:port end_point, the public key
    and allowed_ips on the peer, the private key and an address on the peer or its group_<group_id> (the fallback
    wgclient.sh reads). MT3000 02.11.2026: NordVPN peer_2000 held metadata only (GL's gen_nordvpn_peer_config writes
    just name/host_id/location); GL's update_provider_config fills such a peer from api.nordvpn.com at switch time
    (firmware audit: update_nordvpn_config -> set_nord_peer_config when private_key is empty), but that needs the
    provider API and a token at that moment and its result is not reported - so such a peer is measured (its name is
    the server host) and shown, never handed over as the best."""
    if protocol=='openvpn':return True
    if not isinstance(section,dict):return False
    raw=section.get('end_point')
    if not any(_endpoint(v) is not None
               for v in ([raw] if isinstance(raw,str) else raw if isinstance(raw,list) else [])):return False
    gid=digits(section.get('group_id'))
    group=(uci.get('wireguard') or {}).get('group_'+gid) if gid and isinstance(uci,dict) else None
    group=group if isinstance(group,dict) else {}
    def either(key):return _filled(section.get(key)) or _filled(group.get(key))
    return (_filled(section.get('public_key')) and _filled(section.get('allowed_ips')) and either('private_key')
            and (either('address_v4') or either('address_v6')))


def candidates(tunnel,profiles_text,uci):
    """The tunnel's candidates with their server data: profile, config name, location, endpoints, current, switchable."""
    rows=[]
    for entry in parse_profiles(profiles_text):
        if tunnel['protocol']=='openvpn':
            config=entry['group_id']+'_'+entry['profile_id'];section=(uci.get('ovpnclient') or {}).get(config)
        else:
            config='peer_'+entry['profile_id'];section=(uci.get('wireguard') or {}).get(config)
        rows.append(dict(entry,config=config,location=location(section.get('location')) if isinstance(section,dict) else None,
                         endpoints=endpoints(tunnel['protocol'],section),switchable=switchable(tunnel['protocol'],section,uci),
                         current=entry['profile_id']==tunnel['current_id'] and (tunnel['group_id'] is None or entry['group_id']==tunnel['group_id'])))
    return rows


# ---- lanes discovery (docs/architecture/LANES-GL-2026-11-09.ru.md, step 1 "only watch": read, never write) --------
RULE_KINDS=('all','targets','devices','vlan','mixed')
_PROVIDER=re.compile(r'[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,31}')
_SIGNATURE=re.compile(r'[0-9a-f]{8}')


def _selector(value):
    """One route_policy selector option -> its sorted non-blank strings (a single value or a list)."""
    rows=[value] if isinstance(value,str) else value if isinstance(value,list) else []
    return sorted(v for v in rows if isinstance(v,str) and v.strip(' \t')!='')


def djb2(text):
    """djb2 of the UTF-8 bytes modulo 2**32 as 8 hex digits (lua/server_pick.lua: the same digits)."""
    h=5381
    for byte in text.encode('utf-8'):h=(h*33+byte)%4294967296
    return '%04x%04x'%(h//65536,h%65536)


_LIST_PATH=re.compile(r'/etc/domain_mac_list/(dst_net[0-9]{1,12})')
LIST_MAX_LINES=100000
LIST_STATES=('ok','unreadable')  # rule.list: GL's per-tunnel target list was read / could not be read
_RULE_NAME=re.compile(r'route_policy\.([A-Za-z0-9_@\[\]-]{1,64})=([a-z_]{1,32})')


def _single(value):
    """One string option (a single value or a one-item list), else None."""
    if isinstance(value,list) and len(value)==1:value=value[0]
    return value.strip(' \t') if isinstance(value,str) else None


def list_path(section):
    """The path of GL's per-tunnel target list of a rule (to_list_external = /etc/domain_mac_list/dst_net<id> and `to` =
    dst_net<id>, the same name), else None: such a rule's targets are the list's content, not these names."""
    if not isinstance(section,dict):return None
    path=_single(section.get('to_list_external'));match=_LIST_PATH.fullmatch(path) if path else None
    return path if match and _single(section.get('to'))==match.group(1) else None


def list_digest(text):
    """The targets of a list file text as (digest, count): non-empty stripped lines, sorted, de-duplicated; None when
    the text is unreadable or holds no line (the caller then keeps the raw values: fail closed)."""
    if not isinstance(text,str):return None
    rows=sorted({line.strip(' \t\r') for line in text.split('\n')}-{''})
    if not rows or len(rows)>LIST_MAX_LINES:return None
    return djb2('L:'+'\n'.join(rows)),len(rows)


def read_lists(uci_or_text,read):
    """{path: text} of every GL per-tunnel target list the live route_policy rules name; `read(path)` is the backend's file
    reader. An unreadable file is simply absent (never raises)."""
    rules=parse_uci(uci_or_text) if isinstance(uci_or_text,str) else uci_or_text
    policy=rules.get('route_policy') if isinstance(rules,dict) else None
    out={}
    for section in (policy.values() if isinstance(policy,dict) else []):
        path=list_path(section)
        if path is None or path in out:continue
        try:text=read(path)
        except Exception:continue
        if isinstance(text,str):out[path]=text
    return out


def route_order(text):
    """The route_policy VPN rule names (section type 'rule') in the order `uci show` lists them (GL's priority order), 1 = the first."""
    out=[]
    for line in text.split(chr(10)) if isinstance(text,str) else []:
        match=_RULE_NAME.fullmatch(line.strip())
        # a12-54 (Nano D3): only the VPN rules (type 'rule') take a slot; rule_process (gl_process*) etc. do not
        if match and match.group(2)=='rule' and match.group(1) not in out:out.append(match.group(1))
    return out


def targets_of(section,lists):
    """(digest, count) of the content of the rule's GL per-tunnel list found in `lists`, else None (raw values)."""
    path=list_path(section)
    return list_digest(lists.get(path)) if path and isinstance(lists,dict) else None


def rule_of(section,lists=None):
    """What the tunnel's route_policy rule sends into it, read only: kind (all traffic / target domains or addresses /
    client devices / VLAN / devices and targets), how many sources and targets, a signature of the selectors (tunnels
    with the same signature share one routing rule: one lane), the rule's own on/off and kill switch. The selectors
    themselves (device addresses, domains) are never published; the program never changes a rule. `lists` ({path: text},
    read_lists): a rule on GL's per-tunnel target list is signed by the list's content (two tunnels, same targets, one lane)."""
    if not isinstance(section,dict):return None
    def text(key):
        value=section.get(key);return value.strip(' \t') if isinstance(value,str) else ''
    from_type=text('from_type');to_type=text('to_type')
    froms=_selector(section.get('from'));parts=[_selector(section.get(k)) for k in ('to','to_manual','to_list_external')]
    has_from=bool(froms) or from_type!='';has_to=any(parts) or to_type!=''
    if not has_from and not has_to:kind='all'
    elif has_from and has_to:kind='mixed'
    elif has_to:kind='targets'
    elif re.search('[Vv][Ll][Aa][Nn]',from_type) or from_type in ('interface','network'):kind='vlan'
    else:kind='devices'
    targets=targets_of(section,lists)
    if targets is not None:parts=[['list:'+targets[0]],[],[]];to_count=targets[1]
    else:to_count=sum(len(x) for x in parts)
    signed='|'.join([from_type,','.join(froms),to_type]+[','.join(x) for x in parts])
    out={'kind':kind,'from_count':len(froms),'to_count':to_count,'signature':djb2(signed),
         'enabled':section.get('enabled')=='1','killswitch':section.get('killswitch')=='1'}
    if list_path(section) is not None:out['list']='ok' if targets is not None else 'unreadable'  # L2: GL's per-tunnel list read or not
    if targets is not None:out['targets']=targets[0];out['from_key']=djb2('|'.join([from_type,','.join(froms)]))  # a12-54 D5: who / what, apart
    return out


def with_slot(rule,section,order):
    """A rule on GL's per-tunnel list also tells its place in GL's priority order (the lane audit: neighbours)."""
    if isinstance(rule,dict) and 'list' in rule and section in order:rule['slot']=order.index(section)+1
    return rule


def provider(uci,protocol,group_id):
    """The GL group name of the tunnel's servers (wireguard|ovpnclient group_<id>.group_name), or None."""
    if not isinstance(uci,dict) or not isinstance(group_id,str) or not _DIGITS.fullmatch(group_id):return None
    section=(uci.get('wireguard' if protocol=='wireguard' else 'ovpnclient') or {}).get('group_'+group_id)
    name=section.get('group_name') if isinstance(section,dict) else None
    return name if isinstance(name,str) and _PROVIDER.fullmatch(name) else None


def project_rule(rule):
    """A published rule checked field by field, or None (absent in a block of an older version, or malformed)."""
    if not isinstance(rule,dict) or rule.get('kind') not in RULE_KINDS:return None
    if not isinstance(rule.get('signature'),str) or not _SIGNATURE.fullmatch(rule['signature']):return None
    counts=[rule.get(k) for k in ('from_count','to_count')]
    if any(isinstance(v,bool) or not isinstance(v,int) or not 0<=v<=100000 for v in counts):return None
    if type(rule.get('enabled')) is not bool or type(rule.get('killswitch')) is not bool:return None
    out={'kind':rule['kind'],'from_count':counts[0],'to_count':counts[1],'signature':rule['signature'],
         'enabled':rule['enabled'],'killswitch':rule['killswitch']}
    if rule.get('list') in LIST_STATES:out['list']=rule['list']
    for key in ('targets','from_key'):
        if isinstance(rule.get(key),str) and _SIGNATURE.fullmatch(rule[key]):out[key]=rule[key]
    slot=rule.get('slot')
    if not isinstance(slot,bool) and isinstance(slot,int) and 1<=slot<=100000:out['slot']=slot
    return out


def parse_ping(text):
    """busybox/iputils ping output -> {'address','avg_ms'} (avg None when nothing came back)."""
    out={'address':None,'avg_ms':None}
    if not isinstance(text,str) or len(text)>65536:return out
    for line in text.split('\n'):
        head=_PING_HEAD.match(line)
        if head and out['address'] is None:out['address']=head.group(1)
        rtt=_PING_RTT.search(line)
        if rtt and ('round-trip' in line or 'rtt' in line):out['avg_ms']=whole_ms(float(rtt.group(2)))
    return out


def handshake_fresh(text,now):
    """`wg show <iface> latest-handshakes` text (one `<public key>TAB<unix time>` line per peer, 0 = never) -> True when
    the newest handshake is younger than HANDSHAKE_FRESH s (CR-10). A clock a little behind the handshake (an NTP step)
    still counts; one HANDSHAKE_FRESH s or more in the future is not believed."""
    if not isinstance(text,str) or len(text)>65536:return False
    latest=0
    for line in text.split('\n'):
        found=_HANDSHAKE.fullmatch(line.rstrip('\r'))
        if found:latest=max(latest,int(found.group(1)))
    return latest>0 and -HANDSHAKE_FRESH<now-latest<HANDSHAKE_FRESH


def handshake_alive(io,interface,now):
    """CR-10: True when the WireGuard interface's peer shook hands within HANDSHAKE_FRESH s; False on any doubt."""
    if not isinstance(interface,str) or not _IFACE['wireguard'].fullmatch(interface):return False
    try:rc,text=io['exec'](['wg','show',interface,'latest-handshakes'],HANDSHAKE_SECONDS)
    except Exception:return False
    return rc==0 and handshake_fresh(text,now)


def handshake_after(text,since):
    """a12-65 (A-DESIGN P3): `wg show <iface> latest-handshakes` text -> True when the newest handshake is at or after the
    whole second of `since` (the time of a server change): the NEW server answered. 0 (never) or an older one -> False."""
    if not isinstance(text,str) or len(text)>65536 or not _stamp(since):return False
    latest=0
    for line in text.split('\n'):
        found=_HANDSHAKE.fullmatch(line.rstrip('\r'))
        if found:latest=max(latest,int(found.group(1)))
    return latest>0 and latest>=math.floor(since)


def handshake_since(io,interface,since):
    """True when the WireGuard interface shook hands at or after `since`; False on any doubt (Lua: the same)."""
    if not isinstance(interface,str) or not _IFACE['wireguard'].fullmatch(interface):return False
    try:rc,text=io['exec'](['wg','show',interface,'latest-handshakes'],HANDSHAKE_SECONDS)
    except Exception:return False
    return rc==0 and handshake_after(text,since)


def interface_up(io,interface):
    """a12-62: True when the OpenVPN interface is up (netifd `ubus call network.interface.<iface> status` says "up": true); False on any doubt."""
    if not isinstance(interface,str) or not _IFACE['openvpn'].fullmatch(interface):return False
    try:rc,text=io['exec'](['ubus','-t','3','call','network.interface.'+interface,'status'],HANDSHAKE_SECONDS)
    except Exception:return False
    return rc==0 and isinstance(text,str) and len(text)<=65536 and re.search(r'"up"\s*:\s*true',text) is not None


def ping_argv(host,device=None):
    return PING+(['-I',device] if device else [])+[host]


def measure(protocol,row,io,device=None,interface=None,now=None,cache=None,failed=False):
    """-> {'alive','latency_ms','address'}; OpenVPN the fastest of TCP_SAMPLES connects (at most TCP_ATTEMPTS tries),
    WireGuard one ping run. One connect varied 59-191 ms on the MT3000 (02.11.2026), too noisy for a 20 % margin.
    a12-62: the raw reading (ping / TCP) is cached by server in `cache` (one measurement per server per round, whatever the
    tunnels); the verdict on the CURRENT server of a tunnel is applied AFTER the lookup, per interface: WireGuard alive only
    with a fresh handshake (CR-10: ping fail + fresh handshake = alive, latency unknown), OpenVPN only while its interface is up.
    a12-65 (A-DESIGN P6, marathon 19-21.11: a dead current WireGuard server of a failed tunnel stayed "alive" up to 180 s and no
    target was chosen): `failed` - the check THROUGH this tunnel failed - the CR-10 rule is not applied, a current server
    whose ping fails is dead."""
    eps=row['endpoints']
    if not eps:return {'alive':False,'latency_ms':None,'address':None,'samples':[]}
    own=row.get('current') is True and now is not None
    dead={'alive':False,'latency_ms':None,'address':None,'samples':[]}
    if own and protocol=='openvpn' and not interface_up(io,interface):return dead
    # a12-70 (TXRX; stand -69 m69-ovlane): an OpenVPN interface stays «up» under a full block of its server; the check through the
    # tunnel failed and the tunnel sends without receiving for >= TXRX_WINDOW s -> the current server is dead, whatever the WAN TCP says
    if own and protocol=='openvpn' and failed is True and txrx_state(io,interface,wait=True)=='broken':return dict(dead,data_silent=True)
    # a13-137 C11 (Codex 12.12): the raw reading belongs to the FULL ordered endpoint list - an OpenVPN profile measures all of them
    # (the first address alone gave profile A+C the result of B from profile A+B)
    key=(protocol,)+tuple('%s:%s'%(ep['host'],ep['port']) for ep in eps)
    if cache is not None and key in cache:raw=cache[key]
    else:
        raw=_measure_raw(protocol,eps,io,device)
        if cache is not None:cache[key]=raw
    if own and protocol=='wireguard':
        # a12-70 (whitepaper §6.5, T4/T5): the tx/rx signal comes first - sends without receiving >= 15 s = dead, received bytes
        # grew = the session answers (whatever the wall clock says); only without a tx/rx verdict «handshake younger than 180 s»
        # (CR-10) is asked, and only with a synced clock - before it any handshake ever seen counts (latest-handshake is wall time)
        state=txrx_state(io,interface,wait=failed is True)
        if state=='broken':return dict(dead,address=raw['address'],data_silent=True)
        if state!='alive':
            shook=handshake_alive(io,interface,now) if clock_ok(io) else handshake_ever(io,interface)
            if not shook:return dict(dead,address=raw['address'])
        if raw['latency_ms'] is None:
            if failed is True:return dict(dead,address=raw['address'])  # a12-65 P6: a failed tunnel whose ping fails is dead
            return {'alive':True,'latency_ms':None,'address':raw['address'],'samples':[]}
    return raw


def handshake_ever(io,interface):
    """a12-70: True when the WireGuard interface ever shook hands (latest-handshake != 0); no wall-clock comparison."""
    if not isinstance(interface,str) or not _IFACE['wireguard'].fullmatch(interface):return False
    try:rc,text=io['exec'](['wg','show',interface,'latest-handshakes'],HANDSHAKE_SECONDS)
    except Exception:return False
    return rc==0 and handshake_after(text,1)


def txrx_verdict(before,after):
    """a12-70 (whitepaper §6.5; shared cases server_pick_cases.json 'txrx'): two samples {'rx','tx','t'} of a tunnel's
    byte counters (t: monotonic s) -> 'broken' (>= TXRX_WINDOW s apart, rx did not grow, tx grew by more than the keepalive
    allowance TXRX_IDLE*(dt//10+2)), 'alive' (>= TXRX_WINDOW s apart and rx grew) or 'unknown' (too close, a counter reset,
    idle, malformed). WireGuard answers every data packet within 10 s (passive keepalive); 15 s of silence is a broken session."""
    def ok(s):return isinstance(s,dict) and all(isinstance(s.get(k),(int,float)) and not isinstance(s.get(k),bool) and s[k]>=0 for k in ('rx','tx','t'))
    if not ok(before) or not ok(after):return 'unknown'
    dt=after['t']-before['t']
    if dt<TXRX_WINDOW or after['rx']<before['rx'] or after['tx']<before['tx']:return 'unknown'
    if after['rx']>before['rx']:return 'alive'
    if after['tx']-before['tx']>TXRX_IDLE*(int(dt//10)+2):return 'broken'
    return 'unknown'


def txrx_read(io,interface):
    """{'rx','tx','t'} of an interface (/sys/class/net/<iface>/statistics, io clock = monotonic) or None."""
    if not isinstance(interface,str) or not (_IFACE['wireguard'].fullmatch(interface) or _IFACE['openvpn'].fullmatch(interface)):return None
    try:
        out={}
        for key in ('rx','tx'):
            text=io['read']('/sys/class/net/%s/statistics/%s_bytes'%(interface,key))
            if not isinstance(text,str) or not text.strip().isdigit():return None
            out[key]=int(text.strip())
        out['t']=io['clock']()
        return out if isinstance(out['t'],(int,float)) and not isinstance(out['t'],bool) else None
    except Exception:return None


def txrx_state(io,interface,wait=False):
    """a12-70: the tx/rx verdict of an interface against the sample kept from the last round (TXRX_FILE, RAM; used when it is
    TXRX_WINDOW..TXRX_STALE s old); none usable and wait -> a fresh pair of samples TXRX_WINDOW s apart (io sleep). The newest
    sample is kept. -> 'broken' | 'alive' | 'unknown' (Lua: the same)."""
    now=txrx_read(io,interface)
    if now is None:return 'unknown'
    path=io['runtime']+'/'+TXRX_FILE
    try:memory=json.loads(io['read'](path) or '{}')
    except Exception:memory={}
    if not isinstance(memory,dict):memory={}
    before=memory.get(interface)
    verdict='unknown'
    if isinstance(before,dict) and isinstance(before.get('t'),(int,float)) and TXRX_WINDOW<=now['t']-before['t']<=TXRX_STALE:verdict=txrx_verdict(before,now)
    elif wait and callable(io.get('sleep')):
        try:io['sleep'](TXRX_WINDOW)
        except Exception:pass
        later=txrx_read(io,interface)
        if later is not None:verdict,now=txrx_verdict(now,later),later
    memory={k:v for k,v in memory.items() if isinstance(k,str) and isinstance(v,dict) and isinstance(v.get('t'),(int,float)) and 0<=now['t']-v['t']<=TXRX_STALE}
    memory[interface]=now
    try:io['write'](path,json.dumps(memory,sort_keys=True,separators=(',',':')))
    except Exception:pass
    return verdict


def _measure_raw(protocol,eps,io,device):
    if protocol=='openvpn':
        best=None;samples=[]
        for attempt in range(TCP_ATTEMPTS):
            ep=eps[attempt%len(eps)]
            try:ms=whole_ms(io['tcp'](ep['host'],ep['port'],TCP_TIMEOUT,device))
            except Exception:ms=None
            if ms is not None:
                samples.append(ms)
                if best is None or ms<best[0]:best=(ms,ep['host'])
                if len(samples)>=TCP_SAMPLES:break
        if best:return {'alive':True,'latency_ms':best[0],'address':best[1],'samples':samples}
        return {'alive':False,'latency_ms':None,'address':None,'samples':[]}
    try:_,text=io['exec'](ping_argv(eps[0]['host'],device),PING_SECONDS)
    except Exception:text=None
    parsed=parse_ping(text)
    return {'alive':parsed['avg_ms'] is not None,'latency_ms':parsed['avg_ms'],'address':parsed['address'],
            'samples':[parsed['avg_ms']] if parsed['avg_ms'] is not None else []}


def rank(rows):
    """Live first, then by latency, then the file order (stable); not measured rows (alive None) after dead ones."""
    def key(item):
        index,row=item
        alive=row.get('alive')
        return (0 if alive is True else 1 if alive is False else 2,row['latency_ms'] if row.get('latency_ms') is not None else 60001,index)
    return [row for _,row in sorted(enumerate(rows),key=key)]


def decide_list(rows,avoid=None):
    """server_order 'list' (the failure walk of a pair tunnel; the current server is dead or unknown): the live candidate AFTER the current server
    in the order of GL's own list (`rows` = the candidates in file order), wrapping round at the end. Same exclusions and host preferences as
    decide(): rejected and not switchable ones never; a server on the current server's host or on a host in `avoid` after the others; a same_host
    row (the host the other pair tunnel holds) only as the last reserve. Lua: decide_list."""
    at=next((i for i,r in enumerate(rows) if r.get('current')),None)
    walk=rows[at+1:]+rows[:at] if at is not None else list(rows)
    usable=[r for r in walk if r.get('alive') is True and r.get('switchable') is not False and r.get('rejected') is not True]
    live=[r for r in usable if r.get('same_host') is not True]
    home=host_of(rows[at]) if at is not None else None;avoid=set(avoid or ())
    tiers=[[r for r in live if host_of(r) not in avoid and host_of(r)!=home and (host_of(r) is not None or home is None)],
           [r for r in live if host_of(r) not in (None,home)],live,usable]
    return next((t[0] for t in tiers if t),None)


def host_of(row):
    """a12-65 (P5): the host a server answers on, for "another host": the real IP of the server display standard
    (endpoint_ip), else the measured address, else its first endpoint host (job rows) or the published endpoint; None unknown."""
    if not isinstance(row,dict):return None
    for key in ('endpoint_ip','address'):
        if isinstance(row.get(key),str) and row[key]:return row[key]
    eps=row.get('endpoints')
    if isinstance(eps,list) and eps and isinstance(eps[0],dict) and isinstance(eps[0].get('host'),str) and eps[0]['host']:return eps[0]['host']
    return row['endpoint'] if isinstance(row.get('endpoint'),str) and row['endpoint'] else None


def hosts_of(row):
    """a12-68 (OVPN-FAST-FIX F3): every host a row may answer on - endpoint_ip, the measured address, the published endpoint and
    every endpoint host of its profile (an OpenVPN profile may list several remotes). Lua: hosts_of."""
    if not isinstance(row,dict):return set()
    out={row.get(k) for k in ('endpoint_ip','address','endpoint')}
    for e in row.get('endpoints') if isinstance(row.get('endpoints'),list) else []:
        if isinstance(e,dict):out.add(e.get('host'))
    return {h for h in out if isinstance(h,str) and h}


def reject_hosts(rows):
    """a12-69 (private/fix-a1269/OVPN-CHANGE-FIX.ru.md; Lua: reject_hosts): a row that is not the current server and shares a host
    (hosts_of: endpoint_ip, address, endpoint, every profile remote) with a REJECTED non-current row is rejected too, for as long
    as that rejection holds. MT3000 22.11.2026 (-68): 40354_2040 failed and the next pass took 40354_2041 - the same host
    187.13.7.92 - so the hour's three tries (EXHAUST_COUNT) covered two hosts. Returns the number of rows newly rejected."""
    bad=set()
    for row in rows:
        if row.get('rejected') is True and not row.get('current'):bad|=hosts_of(row)
    n=0
    for row in rows:
        if row.get('rejected') is not True and not row.get('current') and hosts_of(row)&bad:row['rejected']=True;n+=1
    return n


def pair_hosts(io,uci,pair,old_rows=None):
    """a12-68 (F3): {interface: hosts_of(current server)} of the pair's tunnels, from the configuration (the profile and the last
    round's place), whether the tunnel is up or not. Lua: pair_hosts."""
    out={}
    for tunnel in tunnels(uci):
        if tunnel.get('interface') not in pair:continue
        try:profiles=io['read'](tunnel['profiles'])
        except Exception:profiles=None
        rows=candidates(tunnel,profiles,uci)
        server_place.carry(rows,(old_rows or {}).get(tunnel['tunnel_id']))
        cur=next((row for row in rows if row['current']),None)
        if cur is not None:out[tunnel['interface']]=hosts_of(cur)
    return out


PAIR_SAME_HOST='PAIR-SAME-HOST'


def decide(ranked,avoid=None):
    """The candidate to change to, or None: the best live one when the current one is dead or unknown, otherwise only
    when it is >= 20 % faster (best*5 <= current*4: whole numbers, the same in Lua). A row with switchable False (a
    WireGuard peer without its connection data) is never the one to change to.
    a12-65 (A-DESIGN P3/P5): a row marked rejected (it did not come up after a change, REJECT_HOLD s) is never chosen; with a
    dead or unknown current server a live server on ANOTHER host comes first (OpenVPN client ids of one group often share one
    host: 40354_2040 and _2041 = 187.13.7.92), then the rest. avoid (coordinator 21.11, live srv-single: OpenVPN 2036/2037 and
    WireGuard 2066 = one host 187.13.8.112): the hosts of the current servers of every failed tunnel, any protocol - a server
    on one of them comes after the others."""
    # a12-68 (F3): a row on the host of the other pair tunnel's current server (same_host, any protocol) is not chosen while another
    # live one exists; a12-71 (Nano core-pick X1): with a dead or unknown current server and no other live candidate it is the last reserve
    # (like avoid): the WireGuard probe still refuses a host the other channel really holds (verdict neighbour)
    usable=[row for row in ranked if row.get('alive') is True and row.get('switchable') is not False and row.get('rejected') is not True]
    live=[row for row in usable if row.get('same_host') is not True]
    best=live[0] if live else None
    current=next((row for row in ranked if row.get('current')),None)
    if best is None and (current is None or current.get('alive') is not True):
        home=host_of(current)
        return next((row for row in usable if row is not current and (home is None or host_of(row)!=home)),None)
    if best is None or best is current:return None
    if current is None or current.get('alive') is not True:
        home=host_of(current);avoid=set(avoid or ())
        if home is not None or avoid:
            other=next((row for row in live if row is not current and host_of(row)!=home and host_of(row) not in avoid
                        and (host_of(row) is not None or home is None)),None)
            if other is None and home is not None:
                other=next((row for row in live if row is not current and host_of(row) not in (None,home)),None)
            if other is not None:return other
        return best
    if current.get('latency_ms') is None:return None  # CR-10: alive by its handshake only - no latency to beat
    return best if best['latency_ms']*5<=current['latency_ms']*4 else None


def plan_profiles_order(text,current,ranked):
    """The profiles file text with the best live non-current candidate right after the current line (the firmware's
    round robin then takes it next); the other lines keep their order. Unchanged text when nothing is to move."""
    if not isinstance(text,str):return text
    target=next((row['profile'] for row in ranked if row.get('alive') is True and row['profile']!=current),None)
    if target is None or current is None:return text
    lines=text.split('\n')
    stripped=[line.strip(' \t\r') for line in lines]
    order=[i for i,s in enumerate(stripped) if _LINE.fullmatch(s)]
    at=[i for i in order if stripped[i]==current];to=[i for i in order if stripped[i]==target]
    if len(at)!=1 or len(to)!=1:return text
    if order[(order.index(at[0])+1)%len(order)]==to[0]:return text
    moved=lines[to[0]]
    rest=[line for i,line in enumerate(lines) if i!=to[0]]
    place=at[0] if to[0]<at[0] else at[0]+1
    return '\n'.join(rest[:place]+[moved]+rest[place:])


def changes_left(history,tunnel_id,now):
    times=(history or {}).get(str(tunnel_id))
    times=[t for t in (times if isinstance(times,list) else []) if isinstance(t,(int,float)) and not isinstance(t,bool) and now-WINDOW<t<=now+5]
    return CHANGES-len(times),times


def vendor_busy(tunnel_id,io):
    """The firmware's own tunnel-switch.sh holds its lock (a live pid inside one of its lock files)."""
    for pattern in LOCKS:
        path=pattern%tunnel_id if '%d' in pattern else pattern
        try:text=io['read'](path)
        except Exception:text=None
        pid=digits(text.strip()) if isinstance(text,str) else None
        if pid and int(pid)>1:
            try:
                if io['alive'](int(pid)):return True
            except Exception:return True
    return False


# Stage 3 (WireGuard): GL's tunnel-switch.sh switch_tunnel() calls update_provider_config <group> <peer> <iface> after
# `uci commit network` and before ifdown/ifup (read 12.10.2026 in the MT3000 firmware audit, usr/bin/tunnel-switch.sh
# lines 499-518 and 593-597). What the gl-session RPC rewrites is not documented; the step is mirrored exactly (the
# same case list, the same JSON, its result ignored like the script ignores it) and the supervisor re-records the
# protected `wireguard` digest after it (pair_auto.server_rebind). Not mirrored: the script's removal of its own
# connection state file (<state_dir>/<iface>_state); it only feeds the firmware's own failover confirmation, which a
# prepared router does not run, and the stage-2 router check passed without it. $1 group, $2 peer, $3 interface:
# digits and an interface name checked by switch_plan(), never interpolated into the script text.
# a12-59 (W5, MT3000 19.11.2026 03:54): for the providers WITHOUT an instance parameter the call is made only when ONE WireGuard
# route_policy rule holds the group. With two tunnels in one group (the pair's primary and a lane, both NordVPN 10004) GL's
# update_provider_config acted on the wrong tunnel: it rewrote the pair's rule (via wgclient1 -> wgclient2, mark) and DELETED
# the network interface wgclient1. Then the step is skipped: the uci/network writes of the plan are the whole change.
# No single quote in it (the JSON in double quotes, as tunnel-switch.sh writes it): the Lua runtime's sys.exec quotes
# every argument in single quotes and refuses one that holds a quote - MT3000 02.11.2026 23:36 (alpha5): the step
# raised there, the change of wgclient1 stopped after the uci commits, and its rollback stopped at the same step.
PROVIDER_SCRIPT=(r'n=$(uci -q get wireguard.group_$1.group_name);case "$n" in '
                 r'Hideme|ExpressVPN) [ -n "$3" ] && ubus call gl-session call "{\"module\":\"wg_client\",\"func\":\"update_provider_config\",'
                 r'\"params\":{\"group_id\":$1,\"peer_id\":$2,\"instance\":\"$3\",\"update_all\":false}}";; '
                 r'PIA|IPVanish|NordVPN|PureVPN|XVPN) k=0;for s in $(uci -q show route_policy|sed -n "s/^route_policy\.\([^.=]*\)\.group_id=.$1.$/\1/p");'
                 r'do [ "$(uci -q get route_policy.$s.via_type)" = wireguard ] && k=$((k+1));done;'
                 r'[ "$k" -gt 1 ] || ubus call gl-session call "{\"module\":\"wg_client\",\"func\":\"update_provider_config\",'
                 r'\"params\":{\"group_id\":$1,\"peer_id\":$2,\"update_all\":false}}";; '
                 r'esac;exit 0')

# a12-66 (SRV-NOHS): the probe handshake. $1 peer_<id>, $2 wgclient<N> (checked by probe_step, never interpolated). The peer is
# built from the same uci data GL's wgclient.sh builds the tunnel from: private key of the peer or of group_<group_id>, the
# peer's public key, end_point_ip before end_point; fwmark 0x8000 like wgclient.sh (GL's no-VPN mark: the UDP leaves by the
# WAN, never into a tunnel). The temporary interface hvp<N> has no address and no route: nothing but the handshake leaves.
# The key goes through a 0600 file in /tmp that is removed at once (never on the command line). exit 0: a handshake within
# 5 s; 1: none; 6: the candidate's host is the live endpoint of ANOTHER WireGuard interface (one key on one server from two
# tunnels breaks both - OWN-VPN-MODULE-LESSONS 21.11); 3/4/5: could not probe (data missing, no link, wg refused); 7: killed
# by the exec bound (its EXIT trap removes hvp<N>; the key file is gone before the link is up).
# Codex 22.11 (provider check vs Auto): hvp<N> is named after the tunnel, so the one-shot provider check (ext_detect, its own
# process / thread, no control lock) and Auto (pair: inside the control lock) could probe the same wgclient<N> at once - the
# second `ip link del hvp<N>` removed the first probe's interface, its EXIT trap the other's, and either read the other peer's
# handshake. Now one flock per hvp<N> (/tmp/.hvp<N>.lock, kernel-released when the probe ends or is killed) BEFORE the first
# `ip link del`: $4 = seconds to wait for it (Auto: PROBE_LOCK_WAIT, the exec bound grows by it; the check: 0 = defer at once);
# still held -> exit 15 = 'wait' (no verdict, nothing touched: Auto drops the row and retries, the check skips the step).
# Without flock(1) (capabilities.flock false) the probe runs unlocked as before.
# No single quote in it (the Lua runtime's sys.exec quotes every argument in single quotes, see PROVIDER_SCRIPT).
PROBE_SCRIPT=('p=$1;i=$2;w=$3;case "$w" in [1-9]|[1-5][0-9]|60);;*) w=12;;esac;d=hvp${i#wgclient};g=$(uci -q get wireguard.$p.group_i'
              'd);k=$(uci -q get wireguard.$p.private_key);[ -n "$k" ] || k=$(uci -q get wireguard.group_$g.private_key);u=$(uci -q g'
              'et wireguard.$p.public_key);e=$(uci -q get wireguard.$p.end_point_ip);[ -n "$e" ] || e=$(uci -q get wireguard.$p.end_p'
              'oint);[ -n "$k" ] && [ -n "$u" ] && [ -n "$e" ] || exit 3;h=${e%:*};o=${e##*:};echo "$h" | grep -qE "^(25[0-5]|2[0-4]['
              '0-9]|1?[0-9]?[0-9])(\\.(25[0-5]|2[0-4][0-9]|1?[0-9]?[0-9])){3}$" || exit 14;case "$o" in ""|*[!0-9]*) exit 14;;esac;wg '
              'show all endpoints 2>/dev/null | while read -r n x y;do if [ "$n" != "$i" ] && [ "$n" != "$d" ] && [ "${y%:*}" = "$h" '
              '];then exit 6;fi;done || exit 6;for f in /tmp/run/ovpn_resolved_ip/*;do [ -f "$f" ] && [ "$(cat $f 2>/dev/null)" = "$h'
              '" ] && exit 6;done;case "$4" in [0-9]|1[0-9]) l=$4;;*) l=0;;esac;if command -v flock >/dev/null 2>&1;then exec 9>>/tmp'
              '/.$d.lock || exit 15;j=0;while ! flock -xn 9;do [ $j -ge $l ] && exit 15;j=$((j+1));sleep 1;done;fi;t=hvp$$;trap "ip l'
              'ink del $d 2>/dev/null;nft delete table inet $t 2>/dev/null" EXIT;trap "exit 7" TERM INT;ip link del $d 2>/dev/null;ip'
              ' link add $d type wireguard || exit 4;f=/tmp/.hvp$$;(umask 077;echo "$k" >$f);wg set $d fwmark 0x8000 private-key $f p'
              'eer "$u" endpoint "$h:$o" persistent-keepalive 1;r=$?;rm -f $f;[ $r = 0 ] || exit 5;m=0;nft add table inet $t 2>/dev/n'
              'ull && nft add chain inet $t c "{ type filter hook input priority -150; }" && nft add rule inet $t c ip saddr $h udp s'
              'port $o udp length 72 counter && nft add rule inet $t c ip saddr $h udp sport $o udp length 100 counter && nft add rul'
              'e inet $t c ip saddr $h udp sport $o counter && m=1;ip link set $d up || exit 4;s=$(cut -d. -f1 /proc/uptime);v=1;y=0;'
              'while :;do wg show $d latest-handshakes | while read -r x z;do [ "${z:-0}" != 0 ] && exit 9;done;[ $? = 9 ] && { v=0;b'
              'reak;};e=$(($(cut -d. -f1 /proc/uptime)-s));[ $e -ge $w ] && break;if [ $m = 1 ] && [ $y = 0 ] && [ $e -ge 6 ];then y='
              '1;[ "$(nft list table inet $t 2>/dev/null | sed -n "/length/!s/.*counter packets \\([0-9]*\\).*/\\1/p")" = 0 ] && break;f'
              'i;sleep 0.2 2>/dev/null || sleep 1;done;c=-;a=-;b=-;if [ $m = 1 ];then q=$(nft list table inet $t 2>/dev/null);c=$(ech'
              'o "$q" | sed -n "s/.*udp length 72 counter packets \\([0-9]*\\).*/\\1/p");b=$(echo "$q" | sed -n "s/.*udp length 100 coun'
              'ter packets \\([0-9]*\\).*/\\1/p");a=$(echo "$q" | sed -n "/length/!s/.*counter packets \\([0-9]*\\).*/\\1/p");fi;echo "hvp '
              'w=$w cookie=${c:--} reply=${b:--} all=${a:--} s=$(($(cut -d. -f1 /proc/uptime)-s))";[ $v = 0 ] && exit 0;[ "$a" = 0 ] '
              '&& exit 12;[ -n "$c" ] && [ "$c" != - ] && [ "$c" -gt 0 ] && [ "${b:-0}" = 0 ] && exit 13;exit 1')


# a12-67 -> a12-69 (private/fix-a1269/OVPN-CHANGE-FIX.ru.md): the OpenVPN pre-switch check. $1 <group>_<client>, $2 ovpnclient<N>
# (checked by probe_step, never interpolated). a12-67 ran a full connect test here (a temporary openvpn instance with the same
# NordVPN account to the candidate host); the real tunnel then connected to the SAME host 1-3 s later. MT3000 22.11.2026 06:41-06:49
# (-68, srv-s68-ovpair): all three changes (2040, 2041, 2042) were executed and none passed the pair's check (DNS + HTTPS through
# the tunnel) within CONNECT_WAIT - 2040 needed 55 s just to come up - while a12-64 (no connect test) changed the same servers
# 2040->2042->2037 in 5-23 s (20.11 04:59/05:03). The test itself broke the fresh-session limit it was written around
# (OVPN_PROBE_EVERY: one session per host per 60 s). Now NO session is opened before the change: the real change is the test, its
# check and rollback decide, the system log classifies a failure (server_health.change_evidence). What stays (no network): exit 3
# no profile / no remote; 6 the profile's first `remote` host is the current server of another channel (GL's ovpn_resolved_ip /
# wg_resolved_ip, wg endpoints); 8 another tunnel of the same account (group) is reconnecting (fresh «connecting», < 30 s; the
# changed tunnel itself is not counted - its dead reconnect loop is what the change ends) or a session to this host was started
# < 60 s ago (/tmp/homensai-vpn-probe/<host>, stamped here: the change that follows is that session); 0 go.
OVPN_PROBE_SCRIPT=('umask 077;c=$1;i=$2;p=$(uci -q get ovpnclient.$c.path);[ -f "$p" ] || exit 3;h=$(sed -n -E "s/^[[:space:]]*remot'
              'e[[:space:]]+([^[:space:]]+).*/\\1/p" "$p" | head -n 1);[ -n "$h" ] || exit 3;for f in /tmp/run/ovpn_resolved_i'
              'p/* /tmp/run/wg_resolved_ip/*;do [ -f "$f" ] || continue;[ "${f##*/}" = "$i" ] && continue;[ "$(cat $f 2>/dev/nu'
              'll)" = "$h" ] && exit 6;done;g=${c%_*};t=$(date +%s);for f in /tmp/ovpnclient/*_state;do [ -f "$f" ] || continue'
              ';n=${f##*/};n=${n%_state};[ "$n" = "$i" ] && continue;case "$(uci -q get network.$n.config)" in ${g}_*);;*) cont'
              'inue;;esac;[ "$(cat $f 2>/dev/null)" = connecting ] && [ $((t-$(date -r $f +%s 2>/dev/null || echo 0))) -lt 30 ]'
              ' && exit 8;done;wg show all endpoints 2>/dev/null | while read -r n x y;do if [ "${y%:*}" = "$h" ];then exit 6;f'
              'i;done || exit 6;r=/tmp/homensai-vpn-probe;mkdir -p $r;n=$(date +%s);l=$(cat $r/$h 2>/dev/null);[ -n "$l" ] && ['
              ' $((n-l)) -ge 0 ] && [ $((n-l)) -lt 60 ] && exit 8;echo $n > $r/$h;exit 0')


def lock_wait_of(lock_wait):
    """Codex 22.11: the seconds a WireGuard probe waits for hvp<N> (None -> PROBE_LOCK_WAIT, Auto; 0 -> the provider check)."""
    return PROBE_LOCK_WAIT if lock_wait is None else max(0,min(19,int(lock_wait)))


def probe_step(tunnel,target,lock_wait=None):
    """argv of the probe of a target (WireGuard: handshake; OpenVPN: connect test), or None (names that fail the checks)."""
    if not isinstance(tunnel,dict):return None
    iface,group,profile=tunnel.get('interface'),(target or {}).get('group_id'),(target or {}).get('profile_id')
    proto=tunnel.get('protocol')
    if proto not in _IFACE or not (isinstance(iface,str) and _IFACE[proto].fullmatch(iface) and digits(profile)):return None
    if proto=='wireguard':return ['sh','-c',PROBE_SCRIPT,'wg_probe','peer_'+profile,iface,'%d'%PROBE_WAIT,'%d'%lock_wait_of(lock_wait)]
    if not digits(group):return None
    return ['sh','-c',OVPN_PROBE_SCRIPT,'ovpn_probe',group+'_'+profile,iface]


# a12-70: 1 no handshake (no counter, or packets that were neither) and 12 no packet at all are 'silent', 13 cookie replies only
# 'loaded'; 14 the endpoint is a host name (never given to `wg set`): no verdict
_PROBE_RC={0:'ok',1:'silent',12:'silent',13:'loaded',6:'neighbour',8:'wait',10:'auth-failed',11:'tls-error',15:'wait'}  # 15: hvp<N> busy (Codex 22.11)
_PROBE_OUT=re.compile(r'hvp w=([0-9]{1,2}) cookie=([0-9]{1,6}|-) reply=([0-9]{1,6}|-) all=([0-9]{1,6}|-) s=([0-9]{1,3})')


def probe_detail(text):
    """a12-70: the probe's counter line -> a short evidence detail ('cookie 3, reply 0, all 3 in 12 s'; 'no counter in 12 s'), or ''."""
    found=_PROBE_OUT.search(text) if isinstance(text,str) and len(text)<=4096 else None
    if not found:return ''
    _,c,r,a,s=found.groups()
    if '-' in (c,r,a):return 'no counter in %s s'%s
    return 'cookie %s, reply %s, all %s in %s s'%(c,r,a,s)


def probe_full(io,tunnel,target,lock_wait=None):
    """-> (verdict, detail): verdict 'ok' | 'silent' | 'loaded' | 'neighbour' | 'auth-failed' | 'tls-error' | 'wait' (this host
    was tested < OVPN_PROBE_EVERY s ago: try later, no verdict) | None (the probe could not run: the change goes on as before,
    with its check after it); detail the WireGuard counter text (probe_detail)."""
    step=probe_step(tunnel,target,lock_wait)
    if step is None:return None,''
    try:rc,out=io['exec'](step,OVPN_PROBE_SECONDS if tunnel.get('protocol')=='openvpn' else PROBE_SECONDS+lock_wait_of(lock_wait))
    except Exception:return None,''
    verdict=_PROBE_RC.get(rc) if isinstance(rc,int) and not isinstance(rc,bool) else None
    return verdict,(probe_detail(out) if tunnel.get('protocol')=='wireguard' else '')


def probe(io,tunnel,target,lock_wait=None):
    """The verdict of probe_full."""
    return probe_full(io,tunnel,target,lock_wait)[0]


def probe_code(verdict,protocol):
    if verdict=='neighbour':return OVPN_HOST_SHARED if protocol=='openvpn' else WG_HOST_SHARED
    if verdict=='auth-failed':return OVPN_AUTH_FAILED
    if verdict=='tls-error':return OVPN_TLS_FAILED
    if verdict=='loaded':return LOADED
    return OVPN_NO_CONNECT if protocol=='openvpn' else SILENT


def probe_note(verdict,protocol=None,detail=''):
    if verdict=='neighbour':return NOT_CHANGED+'; the server is the current server of another channel (one key, one server)'
    if verdict=='auth-failed':return NOT_CHANGED+'; AUTH_FAILED in a test connection'
    if verdict=='tls-error':return NOT_CHANGED+'; TLS error in a test connection'
    if protocol=='openvpn':return NOT_CHANGED+'; no completed test connection in %d s'%OVPN_PROBE_WAIT
    tail=('; '+detail) if isinstance(detail,str) and detail else ''
    if verdict=='loaded':return NOT_CHANGED+'; cookie replies only, no handshake in %d s from a test interface (server under load)'%PROBE_WAIT+tail
    return NOT_CHANGED+'; no handshake in %d s from a test interface'%PROBE_WAIT+tail


def clock_trusted(synced,uptime):
    """a12-70 (T4): the wall clock may be used for server evidence: NTP reported a sync, or CLOCK_GRACE s of uptime passed
    (no NTP hotplug on this firmware). An unknown uptime is trusted (never block the evidence on a missing clock)."""
    if synced is True:return True
    if not isinstance(uptime,(int,float)) or isinstance(uptime,bool):return True
    return uptime>=CLOCK_GRACE


def wan_ok(io):
    """a12-70 (Nano ac50b097 X1): False only when the io can tell and no uplink holds the default route (io['wan']() is None):
    a failed probe or change then is no evidence against the server (a WAN outage never counts). Unknown -> True."""
    try:return io['wan']() is not None if callable(io.get('wan')) else True
    except Exception:return True


def clock_ok(io):
    """clock_trusted on the router: CLOCK_FILE in the runtime directory and the io clock (monotonic uptime)."""
    try:synced=io['read'](io['runtime']+'/'+CLOCK_FILE) is not None
    except Exception:synced=False
    try:uptime=io['clock']() if callable(io.get('clock')) else None
    except Exception:uptime=None
    return clock_trusted(synced,uptime)


def clock_holds(state,now):
    """a12-71: {'<tunnel_id>:<profile>': time} of the candidates whose check failed before the clock sync less than CLOCK_HOLD s
    ago (a clock jump forward ends the hold, a stamp in the future is dropped)."""
    raw=state.get('clock_hold') if isinstance(state,dict) and isinstance(state.get('clock_hold'),dict) else {}
    return {k:v for k,v in sorted(raw.items()) if isinstance(k,str) and _stamp(v) and now-CLOCK_HOLD<v<=now+5}


def clock_hold(io,tunnel_id,profile,now):
    """a12-71 (Nano ac50b097 X1): this candidate's check failed before the clock sync - no evidence, but it is not picked again
    for CLOCK_HOLD s (rejected()), so the same candidate is not re-probed every round. -> True when written; never raises."""
    if isinstance(tunnel_id,bool) or not isinstance(tunnel_id,int) or not isinstance(profile,str) or not _LINE.fullmatch(profile) or not _stamp(now):return False
    try:state=json.loads(io['read'](io['runtime']+'/'+STATE) or '{}')
    except Exception:state={}
    if not isinstance(state,dict):state={}
    rows=clock_holds(state,now);rows['%d:%s'%(tunnel_id,profile)]=now
    state['clock_hold']=rows
    try:return io['write'](io['runtime']+'/'+STATE,json.dumps(state,sort_keys=True,separators=(',',':'))) is not False
    except Exception:return False


def switch_plan(tunnel,target,enabled,auto_on,carrying,busy,left=CHANGES,fail=False):
    """-> {'code': None | refusal, 'steps': [argv]}: tunnel-switch.sh's own writes for one idle interface.
    a12-71 (owner 23.11.2026): fail=True - the change answers a FAILED server (the walk through the channel's list, as GL does): the hourly
    limit (CHANGES) does not apply to it; it is the limit of the change to a better server only."""
    def refuse(code):return {'code':code,'steps':[]}
    if enabled is not True or auto_on is not True:return refuse(OFF)
    if carrying is not False:return refuse(CARRYING)
    if busy:return refuse(WAITING)
    if left<=0 and fail is not True:return refuse(LIMIT)
    section,iface,group,profile=tunnel.get('section'),tunnel.get('interface'),(target or {}).get('group_id'),(target or {}).get('profile_id')
    if not (isinstance(section,str) and _NAME.fullmatch(section) and isinstance(iface,str) and _IFACE[tunnel['protocol']].fullmatch(iface)
            and digits(group) and digits(profile)):return refuse(FAILED)
    rule='route_policy.'+section
    own,other,config=('client_id','peer_id',group+'_'+profile) if tunnel['protocol']=='openvpn' else ('peer_id','client_id','peer_'+profile)
    steps=[['uci','set',rule+'.'+own+'='+profile],['uci','-q','delete',rule+'.'+other],
           ['uci','set',rule+'.group_id='+group],['uci','set','network.'+iface+'.config='+config],
           ['uci','set','network.'+iface+'.disabled=0'],['uci','commit','route_policy'],['uci','commit','network']]
    if tunnel['protocol']=='wireguard':steps.append(['sh','-c',PROVIDER_SCRIPT,'update_provider_config',group,profile,iface])
    return {'code':None,'steps':steps+[['ifdown',iface],['ifup',iface]]}


def run_plan(plan,io,enabled):
    """Runs the steps of a switch_plan -> {'code', 'changed', 'committed', 'touched'}. Only behind the owner switch:
    refuses (OFF) unless enabled is exactly True. changed: a step may have written something (one that succeeded, or a
    failed one other than a uci command - uci writes nothing when it fails); committed: `uci commit network` succeeded;
    touched: ifdown/ifup of the interface was started. A failure with changed False left the router as it was."""
    out={'code':None,'changed':False,'committed':False,'touched':False}
    if enabled is not True:return dict(out,code=OFF)
    if plan.get('code') is not None or not plan.get('steps'):return dict(out,code=plan.get('code') or FAILED)
    for argv in plan['steps']:
        if argv[0] in ('ifdown','ifup'):out['touched']=True
        try:rc,_=io['exec'](argv,EXEC_SECONDS)
        except Exception:rc=None
        if rc is None or rc!=0 and '-q' not in argv:  # `uci -q delete` of an absent option is not a failure
            if argv[0]!='uci':out['changed']=True
            return dict(out,code=FAILED)
        out['changed']=True
        if argv==['uci','commit','network']:out['committed']=True
    return dict(out,code=PICKED)


def execute(plan,io,enabled):
    """run_plan's code only."""
    return run_plan(plan,io,enabled)['code']


NOT_CHANGED='not changed'


def rollback_note(undone,first,back):
    """The log note of a failed change that wrote something (first) and was rolled back (back: the outcome of the
    rollback's server_apply). 'rolled back': every rollback step ran and the session follows; or the previous server
    is back in uci (both commits) with the session re-bound while the failed change never restarted the interface, so
    the tunnel still runs the previous server. 'rollback failed' only when the previous server could not be restored."""
    if undone is True:return 'rolled back'
    if (isinstance(first,dict) and first.get('touched') is False and isinstance(back,dict) and back.get('committed') is True
            and back.get('rebound') is True):return 'rolled back (the tunnel was not restarted)'
    return 'rollback failed'


FIRST_EXTEND=25  # a12-71 pairret: s a connected in-channel OpenVPN attempt may go on once past its window (pair_auto.server_first_extend)


def ovpn_change_note(up,window=None):
    """a12-69 (Lua: ovpn_change_note): the tail of the log note of a timed out OpenVPN change - whether its tunnel came up (the
    server connected but the pair's check, DNS + HTTPS through the tunnel, never passed) or never came up. up: None = not
    OpenVPN / not asked -> ''."""
    # a12-71 pairret: the window really given (an in-channel attempt has server_first_wait, not CONNECT_WAIT); stand 71e logged "60 s" for 25-50 s
    window=int(round(window)) if type(window) in (int,float) and not isinstance(window,bool) and math.isfinite(window) and 0<window<=3600 else CONNECT_WAIT
    if up is True:return '; the tunnel connected, but DNS/HTTPS did not pass through it within %d s'%window
    if up is False:return '; the tunnel did not connect within %d s'%window
    return ''


def health_note(last):
    """a12-69 (Lua: health_note): the last answer of the pair's check of the new server (backend.last_health[id]: code, dns_ok,
    https) as a log note tail - which part failed (MT3000 22.11.2026: three OpenVPN changes timed out with no reason recorded).
    Anything else -> ''."""
    if not isinstance(last,dict):return ''
    code=last.get('code');https=last.get('https')
    code=code if isinstance(code,str) and code and len(code)<=40 and code.isascii() and code.isprintable() else 'no code'
    https=https if type(https) is int and 0<=https<=9 else 0
    return '; last check %s, DNS %s, HTTPS %d'%(code,'ok' if last.get('dns_ok') is True else 'failed',https)


# ---- stage 2: the Auto supervisor's side (pair_auto.py / lua/pair.lua) -------------------------------------------
def profile_id(protocol,group,profile):
    """The pair profile id of a server line (inventory.lua): openvpn:<group>_<id>, wireguard:peer_<id>."""
    if not digits(group) or not digits(profile) or protocol not in _IFACE:return None
    return 'openvpn:'+group+'_'+profile if protocol=='openvpn' else 'wireguard:peer_'+profile


def _stamp(value):
    return not isinstance(value,bool) and isinstance(value,(int,float)) and math.isfinite(value)


def request_valid(row,now):
    """A hand-off of the monitor job that the supervisor may act on: complete, consistent and at most REQUEST_AGE old."""
    if not isinstance(row,dict) or not _stamp(row.get('time')) or not _stamp(now) or not 0<=now-row['time']<=REQUEST_AGE:return False
    protocol=row.get('protocol');iface=row.get('interface');section=row.get('section');tunnel=row.get('tunnel_id')
    if protocol not in _IFACE or not isinstance(iface,str) or not _IFACE[protocol].fullmatch(iface):return False
    if not isinstance(section,str) or not _NAME.fullmatch(section) or isinstance(tunnel,bool) or not isinstance(tunnel,int):return False
    if not digits(row.get('group_id')) or not digits(row.get('profile_id')):return False
    for key in ('from','to'):
        if not isinstance(row.get(key),str) or not _LINE.fullmatch(row[key]):return False
    match=_LINE.fullmatch(row['to'])
    return match.group(2)==row['group_id'] and match.group(3)==row['profile_id'] and row['from']!=row['to']


def claim(io,row,now):
    """The live tunnel of a valid hand-off: {'tunnel','target','previous'} or None (stale: its server or rule moved).
    Read again from uci here: the supervisor never trusts the RAM file for what it writes."""
    if not request_valid(row,now):return None
    try:rc,out=io['exec'](['uci','-q','-X','show','route_policy'],EXEC_SECONDS)
    except Exception:return None
    if rc!=0 or not isinstance(out,str):return None
    return claim_text(out,row)


def stale_row(io,row,now):
    """a12-72d (A3, stand -72c 24.11 04:42-04:45: "no change could be started within 25 s (6 passes, hand-off in the file: yes) [saw: round 117 s old;
    wan up; the hand-off row was not claimed]" - the walk of one dead WireGuard server ended on the other protocol): True only when the live
    route_policy IS read and the row can no longer be claimed (its `from` is not the server the tunnel has now, the tunnel/rule moved, the row is
    invalid or too old). Such a row is no hand-off: the walk builds its own from the last round (first_next) and replaces it. An unreadable uci
    is not known: False (the row counts as before). Lua: stale_row."""
    try:rc,out=io['exec'](['uci','-q','-X','show','route_policy'],EXEC_SECONDS)
    except Exception:return False
    if rc!=0 or not isinstance(out,str):return False
    if _stamp(row.get('time')) and _stamp(now):now=max(now,row['time'])  # a row the monitor wrote after the pass took `now` is no future row
    return not request_valid(row,now) or claim_text(out,row) is None


def claim_text(out,row):
    """claim() on the text of `uci show route_policy` (the row is valid)."""
    for tunnel in tunnels(parse_uci(out)):
        if (tunnel['tunnel_id']!=row['tunnel_id'] or tunnel['section']!=row['section'] or tunnel['protocol']!=row['protocol']
                or tunnel['interface']!=row['interface']):continue
        group,current=tunnel['group_id'],tunnel['current_id']
        match=_LINE.fullmatch(row['from'])
        if group is None or current is None or match.group(2)!=group or match.group(3)!=current:return None
        return {'tunnel':tunnel,'target':{'group_id':row['group_id'],'profile_id':row['profile_id']},
                'previous':{'group_id':group,'profile_id':current}}
    return None


def network_config(protocol,group,profile):
    """network.<iface>.config of a server (tunnel-switch.sh build_config_name): <group>_<id> for OpenVPN, peer_<id>."""
    if not digits(group) or not digits(profile) or protocol not in _IFACE:return None
    return group+'_'+profile if protocol=='openvpn' else 'peer_'+profile


def live_server(io,tunnel):
    """(group_id, profile_id) the route_policy rule of this tunnel names now, or None (unreadable, gone or moved).
    The crash/power-cut recovery of a server change compares it with the recorded `from` and `to`."""
    try:rc,out=io['exec'](['uci','-q','-X','show','route_policy'],EXEC_SECONDS)
    except Exception:return None
    if rc!=0 or not isinstance(out,str) or not isinstance(tunnel,dict):return None
    for row in tunnels(parse_uci(out)):
        if (row['tunnel_id']==tunnel.get('tunnel_id') and row['section']==tunnel.get('section') and row['protocol']==tunnel.get('protocol')
                and row['interface']==tunnel.get('interface')):
            return (row['group_id'],row['current_id']) if row['group_id'] is not None and row['current_id'] is not None else None
    return None


def gate(c):
    """The supervisor's refusal of one hand-off, or None. Keys of c: enabled, phase (session), journal_phase,
    journal_manual, kernel_verified, kernel_role, interface (requested), source_interface, target_interface,
    manual_hold, pending, anchored (the requested tunnel bound by its tunnel id, not by a profile id), busy, left.
    Never the carrying tunnel. Stage 2: the idle reserve while the kernel proves the traffic on the primary and the pair
    rests (journal empty or ROLLED-BACK). Stage 3: the failed primary while the kernel proves the traffic on the reserve
    after a completed automatic switch (journal COMMITTED, not a manual one). Never during a transition, a manual hold
    or another pending change. The role of the tunnel a passed gate changes: role_of(c)."""
    if c.get('enabled') is not True:return OFF
    role=c.get('kernel_role') if c.get('kernel_verified') is True and c.get('kernel_role') in ('source','target') else None
    # a12-71 (owner 22.11.2026 21:00): c['first'] - the supervisor's own failed-server decision (pair_auto.server_first_step: the pair's
    # failure rule says this channel failed, no other server of it is known dead) arms the change of the CARRYING tunnel itself
    first=c.get('first') is True
    if role is None or (c.get('interface')==c.get(role+'_interface') and not first):return CARRYING  # an unknown route is carrying (stage 1)
    if (c.get('phase')!='RUNNING' or role_of(c) is None or (c.get('manual_hold') is not None and not first) or c.get('pending') is True
            or c.get('anchored') is not True):return DEFERRED
    if c.get('busy') is True:return WAITING
    left=c.get('left')
    # a12-71 (owner 23.11.2026, golden rule): a change that answers a FAILED server ('first': the pair's own walk; 'fail': a hand-off of a failed
    # server) is never refused by the hourly limit - the walk goes through the whole list of the channel; the limit is for the better-server change
    if c.get('first') is not True and c.get('fail') is not True and (isinstance(left,bool) or not isinstance(left,int) or left<=0):return LIMIT
    return None


def role_of(c):
    """The pair role of the requested idle tunnel the gate may change, or None: 'target' (stage 2, the traffic on the
    primary, the pair at rest) or 'source' (stage 3, the traffic on the reserve after a COMMITTED automatic switch)."""
    if c.get('kernel_verified') is not True:return None
    # a12-71: the CARRYING tunnel, armed (first): the traffic stays on it while its server is replaced. role = the tunnel's own role.
    # The primary at rest (no journal / ROLLED-BACK); the reserve at rest (an owner-chosen reserve, hold_reserve) or under a COMMITTED
    # automatic switch (not a manual journal; the journal's current order is the reserve's).
    if c.get('first') is True and c.get('kernel_role') in ('source','target') and c.get('interface')==c.get(c['kernel_role']+'_interface'):
        carrier=c['kernel_role'];phase=c.get('journal_phase')
        if phase in (None,'ROLLED-BACK'):return carrier
        # F3 (review LOGIC-71): a manual journal too (the owner's reserve choice; rebind keeps manual_request_id, the channel stays, only
        # the server changes) - the owner's goal: the failed OpenVPN server of a manually chosen reserve gives a new OpenVPN server
        # a12-71 held-reserve (owner 23.11.2026, golden rule; stand -71 P1: OpenVPN 2 of 2 left for WG with 9 live servers): the owner's hold
        # of the reserve (journal HELD-ON-RESERVE, the instant manual switch) keeps the CHANNEL, not the server - the failed server of the
        # held channel is changed inside it (the journal is re-bound like COMMITTED's); the other protocol only when none is left
        if carrier=='target' and phase in ('COMMITTED','HELD-ON-RESERVE') and c.get('journal_current_role') in (None,'target'):return 'target'
        return None
    # a12-65 (coordinator 21.11, live srv-single a2/b1-b3): the role follows the route evidence - the kernel's proof AND the
    # role the journal's own current order carries (journal_current_role, pair_policy.current_role) - not the phase name:
    # a COMMITTED return to the primary (B1 closes it ROLLED-BACK) is the primary carrying, so its idle reserve may change
    current=c.get('journal_current_role')
    manual=c.get('journal_manual') is True
    if (c.get('kernel_role')=='source' and c.get('interface')==c.get('target_interface')
            and (c.get('journal_phase') in (None,'ROLLED-BACK') or c.get('journal_phase')=='COMMITTED' and current=='source' and not manual)):return 'target'
    if (c.get('kernel_role')=='target' and c.get('interface')==c.get('source_interface')
            and (c.get('journal_phase')=='COMMITTED' and not manual and current in (None,'target')
                 or c.get('journal_phase') in (None,'ROLLED-BACK'))):return 'source'
    # a12-63 (F5, stand 19.11.2026): the same stage-3 change for an IDLE source while the traffic is on the reserve without any switch
    # journal (owner policy hold_reserve after a Stop/Start): the kernel proves the carrier, the pair rests, rebind() works at rest.
    # a12-65 (A-DESIGN P1, marathon 19-21.11: 75 x "role-not-allowed (journal ROLLED-BACK)", the dead primary was never changed):
    # the same rest with the previous transaction's journal closed ROLLED-BACK.
    return None


def defer_reason(c):
    """a12-64 (F6a): which check of the gate made DEFERRED (the stand shows why); Lua: server_pick.defer_reason."""
    if c.get('phase')!='RUNNING':return 'session-not-running'
    # a12-65 (A-DESIGN P2): the reserve after a return to the primary while the journal still says COMMITTED (B1 closes it)
    if (role_of(c) is None and c.get('kernel_verified') is True and c.get('kernel_role')=='source'
            and c.get('interface')==c.get('target_interface') and c.get('journal_phase')=='COMMITTED'):
        return 'journal-open-after-return' if c.get('journal_current_role') is None else 'journal-role-differs (journal %s)'%c.get('journal_current_role')
    if role_of(c) is None:return 'role-not-allowed (journal %s)'%(c.get('journal_phase') or 'none')
    if c.get('manual_hold') is not None:return 'manual-hold'
    if c.get('pending') is True:return 'server-change-pending'
    if c.get('anchored') is not True:return 'tunnel-not-bound-by-id'
    return 'gate'


_RENAMED=('before','after','restored_order','restore_target_order','restore_before_order','restore_order_origin')
SERVER_FIELDS=('client_id','peer_id','group_id')  # the route_policy fields of one rule a switch_plan writes


def policy_delta_only(before,after,section):
    """F-27: True when the route_policy sections after this supervisor's own server change differ from the ones before
    it only in the rule `section`, and there only in SERVER_FIELDS (client_id/peer_id/group_id). Every other section
    and option must be identical, in the same order: a foreign edit made meanwhile is never adopted as our own."""
    if not isinstance(before,list) or not isinstance(after,list) or len(before)!=len(after) or not isinstance(section,str):return False
    for old,new in zip(before,after):
        if not isinstance(old,dict) or not isinstance(new,dict):return False
        if old.get('.name')!=new.get('.name'):return False
        if old==new:continue
        if old.get('.name')!=section:return False
        if {k:v for k,v in old.items() if k not in SERVER_FIELDS}!={k:v for k,v in new.items() if k not in SERVER_FIELDS}:return False
    return True


def rebind(state,journal,order,hash_,profile,role='target',carrying=False):
    """The session after its own server change of one idle tunnel: (state, journal or None). An anonymous rule's id is
    the digest of its options (client_id/peer_id/group_id among them), so the changed tunnel's rule gets a new id and
    the policy hash changes. Only that rule may have moved in the live order, compared with the order the session
    expects live: the session order (role 'target', stage 2: the traffic on the primary) or the session order with the
    two pair rules swapped (role 'source', stage 3: the traffic on the reserve, the COMMITTED journal's `after`). The
    session order, policy hash, roles (<role>_rule, generic_rules, <role>_id = profile) and the remembered selected
    policy follow it.
    Stage 2: a finished ROLLED-BACK journal is renamed the same way so the cleanup's session check holds; its profile
    ids stay (they name the servers of that finished transaction).
    Stage 3: the open COMMITTED journal is the one the return to the primary restores, so everything the return and
    its rollback compare follows: before/after (and any restore order), the pair context (source_rule, generic_rules,
    session_order, primary_order, source_id), the journal's source id, vendor_profiles.source.id (its vendor generation
    stays until the monitor observes the new profile: pair_auto.server_settled) and the hash. The result must satisfy
    the session check (pair_policy.state_order_matches: the live order is the journal's after, the same hash, session
    order and roles). Idempotent: a journal already re-bound (a crash between the journal and the session write - the
    journal is written first) is accepted as it is.
    ValueError(FAILED) for anything else - the change is then not explainable and the normal checks treat it as external."""
    import copy
    old=state.get('order') if isinstance(state,dict) else None
    roles=state.get('policy_roles') if isinstance(state,dict) else None
    if (role not in ('source','target') or not isinstance(old,list) or not isinstance(order,list) or len(old)!=len(order)
            or len(set(order))!=len(order) or any(not isinstance(x,str) for x in old+order) or not isinstance(roles,dict)
            or not isinstance(profile,str) or not isinstance(hash_,str) or not re.fullmatch('[a-f0-9]{64}',hash_)):raise ValueError(FAILED)
    expected=list(old)
    # a12-63 F5: idle source, no journal; a12-65 P1: or a closed ROLLED-BACK one (renamed below like stage 2's)
    rest=role=='source' and (not isinstance(journal,dict) or journal.get('phase') in (None,'ROLLED-BACK'))
    # a12-65: the idle reserve while a COMMITTED journal puts the traffic on the primary (a return): the live order is that
    # journal's after; the journal is re-bound like stage 3's (orders, pair context, target id, hash)
    # a12-71: carrying=True (the supervisor's own change of the CARRYING reserve, server_first, E2) also re-binds a COMMITTED switch to the
    # reserve (destination 'target'); without it a switch to the reserve is not touched, as before
    # a12-71 held-reserve: the owner's hold (HELD-ON-RESERVE, destination target) is re-bound the same way - only for the carrying reserve
    back=(role=='target' and isinstance(journal,dict) and isinstance(journal.get('pair_transition'),dict)
          and (journal.get('phase')=='COMMITTED' and (journal['pair_transition'].get('destination_role')=='source'
                                                       or carrying is True and journal['pair_transition'].get('destination_role')=='target')
               or journal.get('phase')=='HELD-ON-RESERVE' and carrying is True and journal['pair_transition'].get('destination_role')=='target'))
    if back:
        after=journal.get('after');context=journal.get('pair_transition')
        if (not isinstance(after,list) or sorted(after)!=sorted(old) or not isinstance(context,dict)
                or journal.get('target') not in (roles.get('target_id'),profile) or context.get('target_id') not in (roles.get('target_id'),profile)):
            raise ValueError(FAILED)
        expected=list(after)
    if rest:
        # the live order may stand with the two pair rules swapped (the reserve rule first); the reserve rule's id does not change here
        pair=(roles.get('source_rule'),roles.get('target_rule'))
        if pair[0]!=pair[1] and all(x in old for x in pair) and pair[1] in order and old[order.index(pair[1])]!=pair[1]:
            a,b=old.index(pair[0]),old.index(pair[1]);expected[a],expected[b]=expected[b],expected[a]
    # a12-68 (OVPN-FAST-FIX F1): the idle reserve at rest (no journal / ROLLED-BACK) may stand with the two pair rules swapped
    # (GL put the reserve rule first; the dead reserve lets the kernel fall through to the primary) - the gate accepts it
    # (rest_order_matches), so the re-bind does too; the source rule's id does not change here. The session order keeps its layout.
    if role=='target' and not back and (not isinstance(journal,dict) or journal.get('phase') in (None,'ROLLED-BACK')):
        pair=(roles.get('source_rule'),roles.get('target_rule'))
        if pair[0]!=pair[1] and all(x in old for x in pair) and pair[0] in order and old[order.index(pair[0])]!=pair[0]:
            a,b=old.index(pair[0]),old.index(pair[1]);expected[a],expected[b]=expected[b],expected[a]
    if role=='source' and not rest:
        context=journal.get('pair_transition') if isinstance(journal,dict) else None
        pair=(roles.get('source_rule'),roles.get('target_rule'))
        if (not isinstance(context,dict) or journal.get('phase')!='COMMITTED' or any(x not in old for x in pair)
                or journal.get('source') not in (roles.get('source_id'),profile) or context.get('source_id') not in (roles.get('source_id'),profile)
                or pair[1] not in order):
            raise ValueError(FAILED)
        # the two pair rules stand live as the reserve rule (its id does not change in stage 3) says: the session order
        # is the order at Start and may already be the reserve-first one (MT3000 02.11.2026, OpenVPN primary: the
        # always-swapped expectation refused a correct change - SERVER-PICK-FAILED, rollback failed)
        a,b=old.index(pair[0]),old.index(pair[1])
        if old[order.index(pair[1])]!=pair[1]:expected[a],expected[b]=expected[b],expected[a]
    moved=[i for i in range(len(expected)) if expected[i]!=order[i]]
    if len(moved)>1 or moved and expected[moved[0]]!=roles.get(role+'_rule'):raise ValueError(FAILED)
    names={expected[i]:order[i] for i in moved}
    def name(x):return names.get(x,x)
    def rename(values):return [name(x) for x in values]
    value=copy.deepcopy(state);previous_hash=value.get('policy_hash')
    value['order']=rename(old);value['policy_hash']=hash_
    value['policy_roles']=dict(roles,**{role+'_rule':name(roles[role+'_rule']),'generic_rules':sorted(rename(roles.get('generic_rules') or [])),
                                        role+'_id':profile})
    if isinstance(value.get('selected_policy'),dict) and isinstance(value['selected_policy'].get('order'),list):
        value['selected_policy']=dict(value['selected_policy'],order=rename(value['selected_policy']['order']),hash=hash_)
    # a12-71 held-reserve: the owner's manual selection (the hold) follows the renamed rule and the new server id of the changed role;
    # without it the saved session fails its own check (manual_selection.hash == policy_hash) and the hold sees another profile
    chosen=value.get('manual_selection')
    if isinstance(chosen,dict) and isinstance(chosen.get('order'),list):
        chosen=dict(chosen,order=rename(chosen['order']),hash=hash_)
        if isinstance(chosen.get('profiles'),dict) and isinstance(chosen['profiles'].get(role),dict):
            chosen['profiles']=dict(chosen['profiles'],**{role:dict(chosen['profiles'][role],id=profile)})
        value['manual_selection']=chosen
    if not isinstance(journal,dict) or journal.get('phase')!=('COMMITTED' if role=='source' and not rest or back and journal.get('phase')=='COMMITTED'
                                                              else 'HELD-ON-RESERVE' if back else 'ROLLED-BACK'):return value,None
    renamed=copy.deepcopy(journal)
    for key in _RENAMED:
        if isinstance(renamed.get(key),list):renamed[key]=rename(renamed[key])
    step=renamed.get('restore_order_step')
    if isinstance(step,dict):
        for key in ('before','after'):
            if isinstance(step.get(key),list):step[key]=rename(step[key])
    context=renamed.get('pair_transition')
    if isinstance(context,dict):
        for key in ('source_rule','target_rule'):
            if isinstance(context.get(key),str):context[key]=name(context[key])
        if isinstance(context.get('generic_rules'),list):context['generic_rules']=sorted(rename(context['generic_rules']))
        for key in ('session_order','primary_order'):
            if isinstance(context.get(key),list):context[key]=rename(context[key])
    if renamed.get('hash')==previous_hash:renamed['hash']=hash_
    if back:
        context['target_id']=profile;renamed['target']=profile
        proofs=renamed.get('vendor_profiles')
        if isinstance(proofs,dict) and isinstance(proofs.get('target'),dict):proofs['target']['id']=profile
        if (renamed.get('after')!=order or renamed.get('hash')!=hash_ or context.get('session_order')!=value['order']
                or any(context.get(key)!=item for key,item in value['policy_roles'].items())):raise ValueError(FAILED)
    if role=='source' and not rest:
        context['source_id']=profile;renamed['source']=profile
        proofs=renamed.get('vendor_profiles')
        if isinstance(proofs,dict) and isinstance(proofs.get('source'),dict):proofs['source']['id']=profile
        if (renamed.get('after')!=order or renamed.get('hash')!=hash_ or context.get('session_order')!=value['order']
                or any(context.get(key)!=item for key,item in value['policy_roles'].items())):raise ValueError(FAILED)
    return value,renamed


def record(io,tunnel_id,now,change=None,count=True,taken=None):
    """The supervisor's change of one tunnel: counted in the rate-limit history (count), shown (change), and the time of
    the hand-off it took (taken: a hand-off is acted on once, also after a rollback) (STATE). a12-60: taken is kept PER
    TUNNEL (taken_by); the old single stamp is only carried on, never advanced."""
    try:state=json.loads(io['read'](io['runtime']+'/'+STATE) or '{}')
    except Exception:state={}
    if not isinstance(state,dict):state={}
    history=state.get('changes') if isinstance(state.get('changes'),dict) else {}
    last=state.get('last') if isinstance(state.get('last'),dict) else {}
    _,times=changes_left(history,tunnel_id,now)
    history[str(tunnel_id)]=times+[now] if count else times
    if change is not None:last[str(tunnel_id)]=change
    value={'changes':history,'last':last}
    taken_by=state.get('taken_by') if isinstance(state.get('taken_by'),dict) else {}
    if taken is not None:taken_by[str(tunnel_id)]=taken
    if taken_by:value['taken_by']=taken_by
    if _stamp(state.get('taken')):value['taken']=state['taken']
    if isinstance(state.get('noted'),dict):value['noted']=state['noted']
    for key in ('rejected','exhausted','nocount','auth','auth_recent','account'):  # a12-65 reject(); a12-70 auth_decide() (auth_recent: a list)
        if isinstance(state.get(key),(dict,list)) and state[key]:value[key]=state[key]
    try:return io['write'](io['runtime']+'/'+STATE,json.dumps(value,sort_keys=True,separators=(',',':'))) is True
    except Exception:return False


def rejections(state,now):
    """a12-65: {'<tunnel_id>:<profile>': time} of the servers that did not come up after a change, kept EXHAUST_WINDOW s."""
    raw=state.get('rejected') if isinstance(state,dict) and isinstance(state.get('rejected'),dict) else {}
    return {k:v for k,v in sorted(raw.items()) if isinstance(k,str) and _stamp(v) and now-EXHAUST_WINDOW<v<=now+5}


def rejected(state,tunnel_id,now):
    """The profiles of this tunnel that are not picked now (their change failed less than REJECT_HOLD s ago; a12-70: or an
    AUTH_FAILED below the threshold less than AUTH_PAUSE s ago; a12-71: or their check failed before the clock sync less than
    CLOCK_HOLD s ago), sorted."""
    prefix='%s:'%tunnel_id
    out={k[len(prefix):] for k,v in rejections(state,now).items() if k.startswith(prefix) and now-v<REJECT_HOLD}
    out|={k[len(prefix):] for k,v in _auth_rows(state,now).items() if k.startswith(prefix) and now-v['t']<AUTH_PAUSE}
    out|={k[len(prefix):] for k in clock_holds(state,now) if k.startswith(prefix)}  # a12-71: a check failed before the clock sync
    return sorted(out)


def hold_of(v):
    """a12-72e (A5): the owner's server_first_fresh as sent in a round request (whole seconds, channel_model.SERVER_FIRST_FRESH range),
    else None (the old REJECT_HOLD applies). Lua twin: hold_of."""
    if isinstance(v,str) and v.isdigit() and len(v)<=4:v=int(v)
    if isinstance(v,bool) or not isinstance(v,int) or not 120<=v<=900:return None
    return v


def rejected_walk(state,tunnel_id,now,hold,since=None):
    """a12-72e (A5, stand -72d 24.11 S5: the second failure of the pair went to OpenVPN with "no live or unverified server left" while live
    WireGuard servers existed - every one of them had failed 10-15 min earlier in S3 and stayed excluded for REJECT_HOLD = 30 min; owner's
    golden rule: ALL live servers of the protocol first). The profiles of this tunnel a FAILURE walk does not take now: a failed change
    younger than `hold` s (the owner's server_first_fresh) or made inside the current failure episode (at or after `since`: the walk never
    loops back to a server it tried in this episode), an AUTH_FAILED pause and a clock hold as in rejected(). An older failure is no
    exclusion any more: the server is unverified again and the walk re-verifies it (a probe before the change). Sorted. Lua twin: rejected_walk."""
    if isinstance(hold,bool) or not isinstance(hold,(int,float)):hold=REJECT_HOLD
    prefix='%s:'%tunnel_id
    out=set()
    for k,v in rejections(state,now).items():
        if not k.startswith(prefix):continue
        # Nano a72e D2: a failure of THIS episode holds as long as the episode, also past REJECT_HOLD (rejections() keeps it EXHAUST_WINDOW s)
        if (now-v<hold and now-v<REJECT_HOLD) or (_stamp(since) and v>=since):out.add(k[len(prefix):])
    out|={k[len(prefix):] for k,v in _auth_rows(state,now).items() if k.startswith(prefix) and now-v['t']<AUTH_PAUSE}
    out|={k[len(prefix):] for k in clock_holds(state,now) if k.startswith(prefix)}
    return sorted(out)


def auth_k(v):
    """a12-70: the setting server_auth_fails (AUTH_FAILED in a row before a server is excluded) -> AUTH_K_MIN..AUTH_K_MAX, else AUTH_K_DEFAULT."""
    if isinstance(v,str) and v.isdigit() and len(v)<=2:v=int(v)
    if isinstance(v,bool) or not isinstance(v,int) or not AUTH_K_MIN<=v<=AUTH_K_MAX:return AUTH_K_DEFAULT
    return v


def _auth_rows(state,now):
    raw=state.get('auth') if isinstance(state,dict) and isinstance(state.get('auth'),dict) else {}
    return {k:{'n':v['n'],'t':v['t']} for k,v in sorted(raw.items()) if isinstance(k,str) and isinstance(v,dict) and isinstance(v.get('n'),int)
            and not isinstance(v.get('n'),bool) and 1<=v['n']<=AUTH_K_MAX and _stamp(v.get('t')) and 0<=now-v['t']<AUTH_WINDOW}


def account_until(state,now):
    """a12-70: the time until which ACCOUNT-SESSION-LIMIT-SUSPECTED holds (no new OpenVPN session), or None."""
    a=state.get('account') if isinstance(state,dict) else None
    if not isinstance(a,dict) or not _stamp(a.get('until')) or not _stamp(a.get('since')):return None
    return a['until'] if a['since']<=now+5 and now<a['until'] else None


def auth_decide(state,tunnel_id,profile,host,now,k=AUTH_K_DEFAULT,near=False):
    """a12-70 (shared cases server_pick_cases.json 'auth'; Lua: the same): one AUTH_FAILED of an OpenVPN server change (state:
    STATE, changed in place) -> (action, n, hosts): 'account' (a 2nd different host with AUTH_FAILED within ACCOUNT_WINDOW s:
    the account is suspected, no server penalised, n 0), 'reject' (the k-th failure in a row of this server within
    AUTH_WINDOW s: exclude it like any failed server), 'pause' (below k: the server is kept and paused AUTH_PAUSE s).
    host: the server's address (the profile line when unknown)."""
    k=auth_k(k)
    key='%d:%s'%(tunnel_id,profile)
    where=host if isinstance(host,str) and host else profile
    raw=state.get('auth_recent') if isinstance(state.get('auth_recent'),list) else []
    recent=[{'t':r['t'],'host':r['host']} for r in raw if isinstance(r,dict) and _stamp(r.get('t')) and 0<=now-r['t']<ACCOUNT_WINDOW
            and isinstance(r.get('host'),str)]
    recent.append({'t':now,'host':where})
    state['auth_recent']=recent[-AUTH_RECENT_MAX:]
    hosts=sorted({r['host'] for r in state['auth_recent']})
    rows=_auth_rows(state,now)
    # a12-70 (coordinator 22.11): at / near the session budget an AUTH_FAILED is the account, never this host
    if len(hosts)>=2 or near is True:
        was=account_until(state,now)
        events=state['account'].get('events') if was is not None else 0
        events=events if type(events) is int and 0<=events<100 else 1
        state['account']={'since':state['account']['since'] if was is not None else now,'until':now+ACCOUNT_HOLD,'hosts':hosts[:8],
                          'last':now,'events':events+1}
        state['auth']=rows
        return 'account',0,hosts
    n=(rows[key]['n'] if key in rows else 0)+1
    if n>=k:
        rows.pop(key,None);state['auth']=rows
        return 'reject',n,hosts
    rows[key]={'n':n,'t':now};state['auth']=rows
    return 'pause',n,hosts


def auth_failed(io,tunnel_id,profile,host,now,k=AUTH_K_DEFAULT,near=False):
    """auth_decide over STATE -> (action, n, hosts); ('reject', 0, []) on any doubt (the old behaviour)."""
    if isinstance(tunnel_id,bool) or not isinstance(tunnel_id,int) or not isinstance(profile,str) or not _LINE.fullmatch(profile) or not _stamp(now):
        return 'reject',0,[]
    try:state=json.loads(io['read'](io['runtime']+'/'+STATE) or '{}')
    except Exception:state={}
    if not isinstance(state,dict):state={}
    out=auth_decide(state,tunnel_id,profile,host,now,k,near)
    try:io['write'](io['runtime']+'/'+STATE,json.dumps(state,sort_keys=True,separators=(',',':')))
    except Exception:return 'reject',0,[]
    return out


def auth_clear(io,tunnel_id,profile):
    """a12-70: a server that took a change resets its AUTH_FAILED count (the in-a-row memory)."""
    try:
        state=json.loads(io['read'](io['runtime']+'/'+STATE) or '{}')
        rows=state.get('auth') if isinstance(state,dict) else None
        if isinstance(rows,dict) and rows.pop('%s:%s'%(tunnel_id,profile),None) is not None:
            io['write'](io['runtime']+'/'+STATE,json.dumps(state,sort_keys=True,separators=(',',':')))
    except Exception:pass


def account_view(state,now):
    """a12-70: the published account block {'code','since','until','hosts'} while the account is suspected, else None."""
    until=account_until(state,now) if isinstance(state,dict) else None
    if until is None:return None
    a=state['account']
    return {'code':ACCOUNT_LIMIT,'since':a['since'],'until':until,'hosts':[h for h in a.get('hosts',[]) if isinstance(h,str)][:8]}


def budget_of(v,default):
    """a12-70: an owner budget setting (account_sessions_other / account_sessions_limit) -> 0..BUDGET_MAX, else the default."""
    if isinstance(v,str) and v.isdigit() and len(v)<=2:v=int(v)
    if isinstance(v,bool) or not isinstance(v,int) or not 0<=v<=BUDGET_MAX:return default
    return v


def with_budget(accounts,other=None,limit=None):
    """a12-70: the accounts rows with 'other' (sessions of the owner's other devices, setting), 'used' (ours + other) and
    'limit' (setting; at least 1). One budget for every account (the product holds one provider account in practice)."""
    o=budget_of(other,BUDGET_OTHER_DEFAULT);l=max(1,budget_of(limit,BUDGET_LIMIT_DEFAULT))
    return [dict(a,other=o,used=a['sessions']+o,limit=l) for a in accounts]


def budget_for(io,tunnel_id):
    """a12-70: the published budget row of this tunnel's account (RESULT: tunnels[].provider/protocol -> accounts[]), or None."""
    try:value=json.loads(io['read'](io['runtime']+'/'+RESULT) or 'null')
    except Exception:return None
    if not isinstance(value,dict):return None
    for row in value.get('tunnels') or []:
        if isinstance(row,dict) and row.get('tunnel_id')==tunnel_id:
            name=row.get('provider')
            account=name.lower() if isinstance(name,str) and name else None
            for a in value.get('accounts') or []:
                if not isinstance(a,dict) or not isinstance(a.get('used'),int) or not isinstance(a.get('limit'),int):continue
                if a.get('account')==account or (account is None and str(a.get('account','')).startswith(str(row.get('protocol'))+':')):return a
    return None


def budget_full(budget,extra=1):
    """a12-70: True when `extra` more sessions would pass the account limit (no budget known: False)."""
    return isinstance(budget,dict) and isinstance(budget.get('used'),int) and isinstance(budget.get('limit'),int) and budget['used']+extra>budget['limit']


def budget_near(budget):
    """a12-70: used >= limit - BUDGET_NEAR: an AUTH_FAILED is the account."""
    return isinstance(budget,dict) and isinstance(budget.get('used'),int) and isinstance(budget.get('limit'),int) and budget['used']>=budget['limit']-BUDGET_NEAR


def account_sessions(uci,tunnels_):
    """a12-70 (owner 22.11): our own sessions per VPN account: every enabled tunnel rule (WireGuard and OpenVPN; probes never
    count). The account is the GL provider group name (lower case) when known, else '<protocol>:<group>'. -> [{'account',
    'wireguard','openvpn','sessions'}] sorted by account."""
    rows={}
    rules=uci.get('route_policy') if isinstance(uci,dict) and isinstance(uci.get('route_policy'),dict) else {}
    for t in tunnels_:
        rule=rules.get(t.get('section'))
        if isinstance(rule,dict) and rule.get('enabled')=='0':continue
        name=provider(uci,t['protocol'],t.get('group_id'))
        account=name.lower() if name else '%s:%s'%(t['protocol'],t.get('group_id') or '?')
        row=rows.setdefault(account,{'account':account,'wireguard':0,'openvpn':0,'sessions':0})
        row[t['protocol']]+=1;row['sessions']+=1
    return [rows[k] for k in sorted(rows)]


def account_retry_until(state,now):
    """a12-70 NANO-A: the time until which no new OpenVPN session is opened, or None: the last account refusal ('last', else
    'since') + ACCOUNT_RETRY * 2^(events-1), at most ACCOUNT_HOLD s and never past account_until (a bounded, rate-limit hold)."""
    until=account_until(state,now)
    if until is None:return None
    a=state['account']
    last=a['last'] if _stamp(a.get('last')) else a['since']
    events=a.get('events') if type(a.get('events')) is int and a.get('events')>=1 else 1
    t=min(until,last+min(ACCOUNT_HOLD,ACCOUNT_RETRY*2**(min(events,8)-1)))
    return t if now<t else None


def account_clear(io):
    """a12-71 (Nano a1270 X4; Lua: account_clear): the suspicion of ACCOUNT-SESSION-LIMIT-SUSPECTED (and the two-host AUTH_FAILED
    memory behind it) ends when the owner makes a manual switch, a WireGuard probe handshake was answered or a server change
    came up: the account demonstrably accepts sessions. The per-server in-a-row counts stay. True when something was dropped."""
    try:state=json.loads(io['read'](io['runtime']+'/'+STATE) or '{}')
    except Exception:return False
    if not isinstance(state,dict) or not ('account' in state or 'auth_recent' in state):return False
    state.pop('account',None);state.pop('auth_recent',None)
    try:return io['write'](io['runtime']+'/'+STATE,json.dumps(state,sort_keys=True,separators=(',',':'))) is not False
    except Exception:return False


def account_blocked(io,now):
    """a12-70: the time until which no new OpenVPN session is opened (ACCOUNT-SESSION-LIMIT-SUSPECTED), or None (STATE).
    a12-70 NANO-A: account_retry_until - bounded, never the whole ACCOUNT_HOLD for the first refusal."""
    try:state=json.loads(io['read'](io['runtime']+'/'+STATE) or '{}')
    except Exception:return None
    return account_retry_until(state,now) if isinstance(state,dict) else None


def account_text(limit,accounts,lang=None,code_line=None):
    """a12-70 (owner 22.11; shared cases 'account_text'): the Telegram message of ACCOUNT-SESSION-LIMIT-SUSPECTED: the code
    line (code + numeric code + decoding: errdb.code_line when given), the hosts, our sessions per account. lang 'ru' / 'en',
    else both (en first)."""
    def block(l):
        ru=l=='ru'
        head=code_line(ACCOUNT_LIMIT,l) if callable(code_line) else 'VPN-SRV-066 (005-010-066) '+ACCOUNT_LIMIT
        hosts=', '.join(h for h in (limit or {}).get('hosts') or [] if isinstance(h,str)) or '?'
        lines=[head,
               ('AUTH_FAILED от разных хостов OpenVPN за 10 мин: %s. Похоже, аккаунт VPN занят сессиями других ваших устройств.'%hosts if ru
                else 'AUTH_FAILED from different OpenVPN hosts within 10 min: %s. The VPN account looks busy with sessions of your other devices.'%hosts),
               ('Серверы не наказываются; Auto не открывает новых сессий OpenVPN сразу и повторяет ступенчато: через 5, 10, 20, затем 30 мин после последнего отказа (смены сервера OpenVPN ждут).' if ru
                else 'No server is penalised; Auto opens no new OpenVPN session at once and retries stepwise: 5, 10, 20, then 30 min after the last refusal (OpenVPN server changes wait).')]
        for a in accounts or []:
            if isinstance(a,dict) and isinstance(a.get('account'),str):
                lines.append(('Наших сессий аккаунта %s: %d (WireGuard %d, OpenVPN %d).' if ru else 'Our sessions of account %s: %d (WireGuard %d, OpenVPN %d).')
                             %(a['account'],a.get('sessions',0),a.get('wireguard',0),a.get('openvpn',0)))
        lines.append('Отключите VPN на других устройствах этого аккаунта или проверьте лимит устройств у поставщика.' if ru
                     else 'Disconnect the VPN on other devices of this account or check the device limit at the provider.')
        return '\n'.join(lines)
    if lang in ('ru','en'):return block(lang)
    return block('en')+'\n\n'+block('ru')


def exhausted(state,tunnel_id,now):
    """The time until which the server changes of this tunnel stop (EXHAUST_COUNT different servers failed within
    EXHAUST_WINDOW s), or None."""
    raw=state.get('exhausted') if isinstance(state,dict) and isinstance(state.get('exhausted'),dict) else {}
    since=raw.get(str(tunnel_id))
    return since+EXHAUST_WINDOW if _stamp(since) and now-EXHAUST_WINDOW<since<=now+5 else None


def reject(io,tunnel_id,profile,now,count=True):
    """a12-65 (A-DESIGN §3, P3): a server that did not come up after a change of this tunnel (a lane repair or a pair stage
    2/3 change) is not picked for REJECT_HOLD s - neither by the lane dispatcher nor by the job. -> True when this made the
    tunnel exhausted now (EXHAUST_COUNT different servers within EXHAUST_WINDOW s: its changes stop for EXHAUST_WINDOW s);
    False otherwise or on any doubt (STATE).
    a12-71 (owner 23.11.2026): count=False - the server failed in the walk that answers a failed server: it is skipped for REJECT_HOLD s (the
    walk never returns to it) but does NOT count towards the exhaustion (the stop of changes belongs to the better-server change only)."""
    if isinstance(tunnel_id,bool) or not isinstance(tunnel_id,int) or not isinstance(profile,str) or not _LINE.fullmatch(profile) or not _stamp(now):return False
    try:state=json.loads(io['read'](io['runtime']+'/'+STATE) or '{}')
    except Exception:state={}
    if not isinstance(state,dict):state={}
    rows=rejections(state,now);rows['%d:%s'%(tunnel_id,profile)]=now
    free=state.get('nocount') if isinstance(state.get('nocount'),dict) else {}
    free={k:v for k,v in free.items() if k in rows}
    if count:free.pop('%d:%s'%(tunnel_id,profile),None)
    else:free['%d:%s'%(tunnel_id,profile)]=now
    raw=state.get('exhausted') if isinstance(state.get('exhausted'),dict) else {}
    stop={k:v for k,v in sorted(raw.items()) if isinstance(k,str) and _stamp(v) and now-EXHAUST_WINDOW<v<=now+5}
    newly=count and exhausted(state,tunnel_id,now) is None and sum(1 for k in rows if k.startswith('%d:'%tunnel_id) and k not in free)>=EXHAUST_COUNT
    if newly:stop[str(tunnel_id)]=now
    state['rejected']=rows
    if free:state['nocount']=free
    else:state.pop('nocount',None)
    if stop:state['exhausted']=stop
    else:state.pop('exhausted',None)
    try:io['write'](io['runtime']+'/'+STATE,json.dumps(state,sort_keys=True,separators=(',',':')))
    except Exception:return False
    return newly


def taken_for(state,tunnel_id):
    """The time of the hand-off this tunnel's change took last (per tunnel; the old single stamp when there is no per-tunnel one), or None."""
    if not isinstance(state,dict):return None
    by=state.get('taken_by')
    by=by.get(str(tunnel_id)) if isinstance(by,dict) else None
    if _stamp(by):return by
    return state['taken'] if _stamp(state.get('taken')) else None


def first_evidence(text,interface,now,max_age=2*MEASURE_EVERY):
    """a12-71 (server_first): what the last published round says about the servers of `interface`'s channel: 'dead' when it measured
    other servers (current excluded) recently and none is alive, 'alive' otherwise (a live neighbour, or nothing measured yet: the
    monitor's next round decides - the channel is not called dead without a measurement). text: the RESULT file."""
    try:value=json.loads(text or 'null')
    except (ValueError,TypeError):return 'alive'
    if not isinstance(value,dict) or not _stamp(value.get('time')) or not 0<=now-value['time']<=max_age:return 'alive'
    for row in value.get('tunnels') or []:
        if not isinstance(row,dict) or row.get('interface')!=interface:continue
        others=[c for c in row.get('candidates') or [] if isinstance(c,dict) and c.get('profile')!=row.get('current')]
        # F2 (review LOGIC-71): a neighbour the monitor itself excluded (rejected after a failed change, the host of the other pair tunnel)
        # is no live server: it is measured as dead whatever its last reading says
        def reading(c):return False if c.get('rejected') is True or c.get('same_host') is True else c.get('alive')
        measured=[c for c in others if reading(c) is not None]
        if measured and not any(reading(c) is True for c in measured) and len(measured)==len(others):return 'dead'
        return 'alive'
    return 'alive'


def monitor_failed(io,interface,now):
    """a12-71 ovwalk (stand -71 test71-P1d d3: TUNNEL-DATA-SILENT on the held reserve, but the plain hand-off was refused SERVER-PICK-CARRYING and
    nothing walked): the monitor itself says the carrying tunnel `interface` failed on its server - an untaken fresh hand-off row of that interface
    (the monitor writes it only for a tunnel whose check failed) or a fresh round that marks the current server data-silent. This is evidence of
    a failure where the committed decision cannot be sure (RESERVE-IDENTITY-UNKNOWN after a quick change of the server). Lua twin: monitor_failed."""
    try:rows=hand_rows(io['read'](io['runtime']+'/'+CHANGE))
    except Exception:rows=[]
    try:record=json.loads(io['read'](io['runtime']+'/'+STATE) or '{}')
    except Exception:record={}
    if not isinstance(record,dict):record={}
    for r in rows:
        if r.get('interface')!=interface or not _stamp(r.get('time')) or not 0<=now-r['time']<=REQUEST_AGE:continue
        taken=taken_for(record,r.get('tunnel_id'))
        if not (_stamp(taken) and r['time']<=taken):return True
    try:value=json.loads(io['read'](io['runtime']+'/'+RESULT) or 'null')
    except Exception:return False
    if not isinstance(value,dict) or not _stamp(value.get('time')) or not 0<=now-value['time']<=2*MEASURE_EVERY:return False
    for row in value.get('tunnels') or []:
        if isinstance(row,dict) and row.get('interface')==interface:
            silent=row.get('data_silent')
            if not (isinstance(silent,dict) and row.get('current') is not None and silent.get('profile')==row.get('current')):return False
            # Nano ovwalk4 X1: a round taken BEFORE the last change of this tunnel's server speaks about the old server
            last=record.get('last') if isinstance(record.get('last'),dict) else {}
            changed=(last.get(str(row.get('tunnel_id'))) or {}).get('time') if isinstance(last.get(str(row.get('tunnel_id'))),dict) else None
            return not (_stamp(changed) and changed>value['time'])
    return False


def probe_bound(protocol):
    """F1 (review LOGIC-71): the longest the probe of a candidate takes (a dead candidate takes it whole), s. OpenVPN: since a12-69 its
    pre-check opens no session and is local (OVPN_PROBE_SCRIPT), so the bound is the exec limit, not the old 20 s connect test (owner 23.11:
    25 s limit - an honest OpenVPN change must fit into it)."""
    return OVPN_PROBE_SECONDS if protocol=='openvpn' else PROBE_WAIT


FAILED_ROUND_SLACK=120  # s a round may be younger than the caller's `now` (taken at the start of a pass: probes of earlier rows take up to PROBE_WAIT each)


def failed_server(io,interface,now):
    """a12-71 (owner 23.11.2026): the last published round says the current server of `interface` is not known alive (dead or not answering):
    a change of it answers a FAILED server (no hourly limit, no exhaustion count). A current server that answers is a change for quality.
    No round / a stale round / no such tunnel: False (the limit stays). Nano review 71b (MEDIUM): the round must be as young as first_next
    asks (2*MEASURE_EVERY; a round published after the pass took `now` is no "future": FAILED_ROUND_SLACK s, a clock step back is): an old
    server-pick.json is no evidence of a failure and must not lift the hourly limit of a change for quality. Lua twin: failed_server."""
    try:value=json.loads(io['read'](io['runtime']+'/'+RESULT) or 'null')
    except Exception:return False
    if not isinstance(value,dict) or not _stamp(value.get('time')) or not _stamp(now) or not -FAILED_ROUND_SLACK<=now-value['time']<=2*MEASURE_EVERY:return False
    row=next((r for r in value.get('tunnels') or [] if isinstance(r,dict) and r.get('interface')==interface),None) if isinstance(value,dict) else None
    if row is None:return False
    cur=next((c for c in row.get('candidates') or [] if isinstance(c,dict) and c.get('profile')==row.get('current')),None)
    return not (cur is not None and cur.get('alive') is True)


def first_next(io,interface,now,fresh=900,order='fastest',since=None):
    """Owner 23.11.2026 (second decision: "first ALL servers of the protocol, then the other protocol"): the next candidate of the failed
    carrying channel `interface`, built by the supervisor itself from the last published round, so the walk through the servers does not wait
    for a new round of the monitor. -> {'known','hand','refusal','candidates'}: known False (no fresh round / the tunnel not found: the
    caller falls back to the monitor's hand-off); refusal = None (kept in the result; a12-71: no limit stops the walk, only an empty list does);
    hand = a hand-off row (or None when no live or unverified server is left: the channel failed as a whole). Candidates: not the current
    server, not rejected (state, published), not the host of the other channel, not measured dead, not switchable False, not known dead by
    the health record (a failure younger than `fresh` s without a success after it); live first (by latency), then not measured.
    server_order (owner 23.11.2026 15:42): 'fastest' (default) the live one with the lowest latency, then the not measured; 'list' the first one AFTER
    the current server in the order of GL's list, wrapping round (an unverified one is probed by the walk, a known-dead one is not in the rows).
    a12-72e (A5): an exclusion expires - a server whose failed change is older than `fresh` s and not of this failure episode (`since`, its start),
    or that an old round (>= `fresh` s) measured dead, is UNVERIFIED again: it is a candidate after the live and the unverified ones ('recheck',
    never 'proven': the walk probes it before any change). out['recheck'] = how many such candidates. Lua twin: first_next."""
    out={'known':False,'hand':None,'refusal':None,'candidates':0,'recheck':0}
    try:value=json.loads(io['read'](io['runtime']+'/'+RESULT) or 'null')
    except Exception:return out
    if not isinstance(value,dict) or not _stamp(value.get('time')) or not 0<=now-value['time']<=2*MEASURE_EVERY:return out
    row=next((r for r in value.get('tunnels') or [] if isinstance(r,dict) and r.get('interface')==interface),None)
    if row is None or type(row.get('tunnel_id')) is not int or row.get('protocol') not in _IFACE:return out
    try:rc,text=io['exec'](['uci','-q','-X','show','route_policy'],EXEC_SECONDS)
    except Exception:return out
    if rc!=0 or not isinstance(text,str):return out
    live=next((t for t in tunnels(parse_uci(text)) if t['tunnel_id']==row['tunnel_id'] and t['interface']==interface),None)
    if live is None or live['group_id'] is None or live['current_id'] is None:return out
    out['known']=True
    try:state=json.loads(io['read'](io['runtime']+'/'+STATE) or '{}')
    except Exception:state={}
    if not isinstance(state,dict):state={}
    # a12-71 (owner 23.11.2026, golden rule): the walk through the servers of a FAILED channel has no hourly limit and no exhaustion stop (those
    # belong to the change to a better server only); it ends when no candidate is left. 'refusal' stays in the result for the callers (always None)
    # a12-72e (A5): the 30 min skip of a failed server holds a failure walk only for `fresh` s or inside this episode (rejected_walk); `expired` =
    # the servers whose skip the state shows and the walk no longer honours
    skip=set(rejected_walk(state,live['tunnel_id'],now,fresh,since))
    expired=set(rejected(state,live['tunnel_id'],now))-skip
    old_round=now-value['time']>=fresh  # a dead reading of a round this old is no exclusion of a failure walk
    import server_health
    cur=None;rows=[];cut=None
    for c in row.get('candidates') or []:
        m=_LINE.fullmatch(c['profile']) if isinstance(c,dict) and isinstance(c.get('profile'),str) else None
        if m is None:continue
        if m.group(2)==live['group_id'] and m.group(3)==live['current_id']:cur=c['profile'];cut=len(rows);continue
        if (c.get('same_host') is True or c.get('switchable') is False or c['profile'] in skip
                or server_health.fresh_fail(io,live['tunnel_id'],c['profile'],now,fresh)):continue
        # the round's own exclusion flag was written with the 30 min skip: re-verified only when the state shows that skip expired for the walk;
        # a flag the state does not explain (unread state, the host of a rejected server) still excludes
        recheck=c['profile'] in expired
        if c.get('rejected') is True and not recheck:continue
        if c.get('alive') is False:
            if not old_round:continue
            recheck=True
        rows.append({'profile':c['profile'],'alive':c.get('alive') if c.get('alive') is True and not recheck else None,'latency_ms':None if recheck else c.get('latency_ms'),
                     'group_id':m.group(2),'profile_id':m.group(3),'recheck':recheck,
                     # a12-72c E5: a WireGuard server that answered a probe handshake lately (server_health.fresh_ok) is proven; the others go last
                     'proven':not recheck and live['protocol']=='wireguard' and server_health.fresh_ok(io,live['tunnel_id'],c['profile'],now,fresh)})
    out['candidates']=len(rows);out['recheck']=sum(1 for r in rows if r['recheck'])
    if not rows:return out
    ordered=proven_first((rows[cut:]+rows[:cut]) if order=='list' and cut is not None else rank(rows))
    best=([r for r in ordered if not r['recheck']]+[r for r in ordered if r['recheck']])[0]  # a12-72e: the re-verified ones last
    out['hand']={'time':now,'tunnel_id':live['tunnel_id'],'protocol':live['protocol'],'interface':interface,'section':live['section'],
                 'from':cur or '%s_%s'%(live['group_id'],live['current_id']),'to':best['profile'],'group_id':best['group_id'],'profile_id':best['profile_id'],
                 'from_ms':None,'to_ms':best['latency_ms'],'from_location':None,'to_location':None}
    return out


def proven_first(rows):
    """a12-72c E5 (stand -72 23.11.2026, the walk of a blocked WireGuard server): WireGuard candidates WITHOUT a recent handshake/probe answer
    (server_health.fresh_ok false) go after the proven ones, each group keeping its order (rank / list order). A walk that meets a server that does not answer
    a handshake spends its whole window on it; a proven one is changed to without a probe. OpenVPN rows (proven never set) keep their order.
    Lua twin: proven_first."""
    return [r for r in rows if r.get('proven') is True]+[r for r in rows if r.get('proven') is not True]


def hand_rows(text):
    """a12-60: the monitor job's hand-offs: ONE file, a row per failed tunnel ({'rows':{'<tunnel_id>':row}}; the old single
    row is still read). The rows (dicts with an int tunnel_id), oldest first."""
    try:value=json.loads(text or 'null')
    except (ValueError,TypeError):return []
    if not isinstance(value,dict):return []
    def ident(r):return isinstance(r,dict) and isinstance(r.get('tunnel_id'),int) and not isinstance(r.get('tunnel_id'),bool)
    if isinstance(value.get('rows'),dict):rows=[r for r in value['rows'].values() if ident(r)]
    elif ident(value):rows=[value]
    else:rows=[]
    return sorted(rows,key=lambda r:(r['time'] if _stamp(r.get('time')) else 0,r['tunnel_id']))


def hand_put(io,tunnel_id,hand,now):
    """Read-merge-write of one tunnel's row (hand None drops it); rows older than REQUEST_AGE go. True when the file is as wanted."""
    read_failed=False
    try:text=io['read'](io['runtime']+'/'+CHANGE)
    except Exception:text=None;read_failed=True
    if read_failed:return False  # a12-61: an unreadable file may still hold other tunnels' rows: never overwritten or dropped, retried
    rows={}
    for row in hand_rows(text):
        if _stamp(row.get('time')) and now-row['time']<=REQUEST_AGE and row['tunnel_id']!=tunnel_id:rows[str(row['tunnel_id'])]=row
    if hand is not None:rows[str(tunnel_id)]=hand
    out=json.dumps({'rows':rows},sort_keys=True,separators=(',',':'))
    if text==out:return True
    if hand is None and not text:return True
    try:return io['write'](io['runtime']+'/'+CHANGE,out) is True
    except Exception:return False


def note(io,code,tunnel,now,request=None,reason=None):
    """A refusal shown as an event, once per tunnel and reason per NOTE_EVERY s (STATE.noted). True when it was published.
    a12-64 (F6a): reason names the check that refused (appended to the line; the rate limit is per tunnel, code and reason)."""
    try:state=json.loads(io['read'](io['runtime']+'/'+STATE) or '{}')
    except Exception:state={}
    if not isinstance(state,dict):state={}
    noted=state.get('noted') if isinstance(state.get('noted'),dict) else {}
    key='%s:%s'%(tunnel['tunnel_id'],code)+(':'+str(reason) if reason else '')
    before=noted.get(key)
    if _stamp(before) and 0<=now-before<NOTE_EVERY:return False
    for k in [k for k,v in noted.items() if not _stamp(v) or now-v>NOTE_KEEP]:del noted[k]
    noted[key]=now;state['noted']=noted
    try:io['write'](io['runtime']+'/'+STATE,json.dumps(state,sort_keys=True,separators=(',',':')))
    except Exception:pass
    return event(io,code,tunnel,now,None,None,reason)  # no request: the rate limit above is the dedupe


def event(io,code,tunnel,now,change=None,request=None,note=None):
    """One outcome of the supervisor: the history event file (EVENT, both monitors read it) and the system log line.
    The same refusal of the same hand-off is published once."""
    try:previous=json.loads(io['read'](io['runtime']+'/'+EVENT) or 'null')
    except Exception:previous=None
    rows=previous.get('tunnels') if isinstance(previous,dict) else None
    if (request is not None and isinstance(previous,dict) and previous.get('request')==request and isinstance(rows,list) and len(rows)==1
            and isinstance(rows[0],dict) and rows[0].get('code')==code):return False
    value={'time':now,'request':request,'tunnels':[{'tunnel_id':tunnel['tunnel_id'],'code':code}]}
    try:io['write'](io['runtime']+'/'+EVENT,json.dumps(value,sort_keys=True,separators=(',',':')))
    except Exception:pass
    if io.get('log'):
        try:io['log'](log_line(code,tunnel,change,published_rows(io,tunnel) if change else None)+('; '+note if note else ''))
        except Exception:pass
    return True


def published_rows(io,tunnel):
    """The candidates of this tunnel in the last published block (RESULT, with the place fields of server_place), or None."""
    try:value=json.loads(io['read'](io['runtime']+'/'+RESULT) or 'null')
    except Exception:return None
    for row in value.get('tunnels') or [] if isinstance(value,dict) else []:
        if isinstance(row,dict) and row.get('tunnel_id')==tunnel.get('tunnel_id') and isinstance(row.get('candidates'),list):return row['candidates']
    return None


def public_row(row):
    eps=row.get('endpoints')
    out={'profile':row['profile'],'location':row['location'],'latency_ms':row.get('latency_ms'),'alive':row.get('alive'),
         'endpoint':eps[0]['host'] if eps else None}
    # server display standard (server_place.py): country, city, real IP and the source of the place
    for key in server_place.FIELDS:out[key]=row.get(key)
    if row.get('switchable') is False:out['switchable']=False  # a12-65: the lane repair never picks a peer without its data
    # a12-71 (F2): the monitor's own exclusions are published, first_evidence does not count such a server as alive
    if row.get('rejected') is True:out['rejected']=True
    if row.get('same_host') is True:out['same_host']=True
    return out


# ---- the Bayesian pick (owner setting server_pick_model 'bayes'; 'simple' = the 20 % rule above) ------------------
# Offline study: private/math/bayes-pick (simulator + REPORT.ru.md). With lognormal measurement noise sigma~0.39 (one
# TCP connect 59-191 ms, MT3000 02.11.2026) the 20 % rule on one round's reading changes between equal servers ~39
# times a day while a channel stays failed. Here every server keeps a posterior instead of one round's reading:
#   latency      log RTT ~ Normal(mu, s^2), conjugate Normal-Inverse-Gamma on every sample (each TCP connect, or the
#                WireGuard ping average), prior s^2 ~ IG(PRIOR_A, PRIOR_B) (prior noise sigma 0.4); the marginal
#                posterior of mu is a Student t, used through its mean and variance (PRIOR_B + SS/2) / (n (PRIOR_A + n/2 - 1));
#   availability Beta(ok + 1, bad + 1) of the rounds the server answered / did not answer;
#   decay        all evidence (n, SS, ok, bad) fades with HALF_LIFE, so a server that changed is re-learned (1 h:
#                chosen on separate tuning seeds; 6 h needed ~6 h to leave a degrading server);
#   decision     a working current server is replaced only when z = (mu_cur - mu_cand - ln(1/(1-MARGIN))) /
#                sqrt(var_cur + var_cand) >= Z_CHANGE (P(candidate at least MARGIN % faster) >= 0.95 under the normal
#                approximation; MARGIN 0: the 95 % test itself is the hysteresis - a 5 % margin halved the useless
#                changes again but doubled the time to find a 10 % better server), the candidate answered this round, is switchable and its availability mean is
#                >= AVAILABLE. A dead current server is replaced at once by the best live one, exactly as the simple rule.
#                The rate limit, the carrying-tunnel refusal and the hand-off to the Auto supervisor are unchanged;
#   probes       a deterministic UCB bandit: every round measures the current server, servers never measured or not
#                measured for STALE seconds, and those that could plausibly be the best (mu - Z_PLAUSIBLE sd <= the
#                lowest mu + Z_PLAUSIBLE sd of the servers alive last time). A dead current server measures all the rest
#                in the same round. Never more probes than the simple rule (the same TCP_SAMPLES per measured server).
# The model is a RAM file (MODEL) of whole numbers (fixed point, the same text in Lua), written by the monitor job only.
MODEL='server-pick-model.json'
MODELS=('simple','bayes')
HALF_LIFE=3600
PRIOR_A=2
PRIOR_B_E4=1600   # PRIOR_B=0.16: the prior mean of the noise variance, sigma 0.4
MARGIN_PCT=0
Z_CHANGE_E3=1645
Z_PLAUSIBLE_E3=2000
STALE=3600
AVAILABLE_PCT=80
MODEL_MAX=64
MODEL_AGE=604800
LN2=0.6931471805599453
_MODEL_KEY=re.compile(r'[0-9]{1,9}:(?:[a-z]{1,16}:)?[0-9]{1,9}_[0-9]{1,9}')
_MODEL_LIMITS=(2**31-1,10**8,200000,10**9,10**8,10**8,1)  # t, n*1000, mu*1e4, SS*1e4, ok*1000, bad*1000, alive


def model_name(value):
    """The owner setting server_pick_model: 'bayes' or 'simple' (anything else is the simple rule)."""
    return 'bayes' if value=='bayes' else 'simple'


def order_name(value):
    """The owner setting server_order (23.11.2026, 15:42): 'list' - after a failed server the next one of GL's own list, wrapping round at the
    end; anything else is 'fastest' (DEFAULT): the next live server with the lowest latency. Lua: order_name; lane_dispatch.server_order is the
    same reading for the lanes."""
    return 'list' if value=='list' else 'fastest'


def _q(value,scale):return int(math.floor(value*scale+0.5))


def model_key(tunnel_id,profile):return '%d:%s'%(tunnel_id,profile)


def model_entry(raw):
    """A stored entry [t, n*1000, mu*1e4, SS*1e4, ok*1000, bad*1000, alive] checked, else None."""
    if not isinstance(raw,list) or len(raw)!=7:return None
    for value,high in zip(raw,_MODEL_LIMITS):
        if isinstance(value,bool) or not isinstance(value,int) or not 0<=value<=high:return None
    return raw


def model_read(io):
    """{key: entry} of the MODEL file; broken entries (and a broken file) are left out."""
    try:value=json.loads(io['read'](io['runtime']+'/'+MODEL) or '{}')
    except Exception:value={}
    rows=value.get('servers') if isinstance(value,dict) else None
    out={}
    for key,raw in (rows.items() if isinstance(rows,dict) else []):
        entry=model_entry(raw)
        if isinstance(key,str) and _MODEL_KEY.fullmatch(key) and entry is not None:out[key]=entry
    return out


def model_text(model,now):
    """The MODEL file text: entries not older than MODEL_AGE, at most MODEL_MAX (the newest; ties by key)."""
    keep=sorted(((-e[0],k) for k,e in model.items() if now-e[0]<=MODEL_AGE))[:MODEL_MAX]
    return json.dumps({'servers':{k:model[k] for _,k in keep},'version':1},sort_keys=True,separators=(',',':'))


def model_state(entry,now):
    """The decayed evidence of an entry at `now` (floats), or None."""
    if entry is None:return None
    t,n,mu,ss,ok,bad,alive=entry
    f=math.exp(-max(0,now-t)*LN2/HALF_LIFE)
    return {'t':t,'n':n/1000*f,'mu':mu/10000,'ss':ss/10000*f,'ok':ok/1000*f,'bad':bad/1000*f,'alive':alive==1}


def model_update(entry,now,samples,alive_only=None):
    """The entry after one round: samples (ms) of a server that answered, or None/[] for one that did not. CR-10:
    alive_only True with no samples (a WireGuard server alive by its handshake) counts as answered without a latency."""
    s=model_state(entry,now) or {'n':0.0,'mu':0.0,'ss':0.0,'ok':0.0,'bad':0.0}
    n,mu,ss,ok,bad=s['n'],s['mu'],s['ss'],s['ok'],s['bad']
    xs=[math.log(max(1,x)) for x in samples or []]
    if xs:
        k=len(xs);total=0.0
        for x in xs:total+=x
        mean=total/k;inner=0.0
        for x in xs:inner+=(x-mean)*(x-mean)
        m=n+k;d=mean-mu
        mu=mu+k*d/m;ss=ss+inner+n*k*d*d/m;n=m;ok+=1;alive=1
    elif alive_only is True:ok+=1;alive=1
    else:bad+=1;alive=0
    return [int(now),min(_q(n,1000),10**8),min(max(_q(mu,10000),0),200000),min(_q(ss,10000),10**9),min(_q(ok,1000),10**8),min(_q(bad,1000),10**8),alive]


def posterior(state):
    """(mu, variance of mu) of a decayed state, None with less than one sample of evidence."""
    if state is None or state['n']<1:return None
    n=state['n']
    return state['mu'],(PRIOR_B_E4/10000+state['ss']/2)/(n*(PRIOR_A+n/2-1))


def availability(state):
    """Beta(ok+1, bad+1) mean, percent (float)."""
    return 100*((state['ok'] if state else 0)+1)/((state['ok']+state['bad'] if state else 0)+2)


ROUND_MAX=2**31-1


def probe_window(rows,round_=0):
    """Which rows (by index) the bounded probing may touch in round `round_` (R3-07): all of them with at most
    MAX_MEASURED candidates; otherwise always the current server plus MAX_MEASURED-1 of the others, a window that moves
    by its own size every round, so every candidate is measured within ceil(others / (MAX_MEASURED-1)) rounds. Round 0
    is the old prefix (the first MAX_MEASURED lines) whenever the current server is inside it."""
    n=len(rows)
    if n<=MAX_MEASURED:return [True]*n
    cur=next((i for i,row in enumerate(rows) if row.get('current')),None)
    others=[i for i in range(n) if i!=cur]
    k=MAX_MEASURED-(1 if cur is not None else 0)
    start=(round_*k)%len(others)
    window=[False]*n
    if cur is not None:window[cur]=True
    for j in range(k):window[others[(start+j)%len(others)]]=True
    return window


def next_round(previous):
    """The round number of this job from the previous published block (its `round`), 0 without a sane one."""
    value=previous.get('round') if isinstance(previous,dict) else None
    if isinstance(value,bool) or not isinstance(value,int) or not 0<=value<ROUND_MAX:return 0
    return value+1


def probe_plan(rows,states,now,round_=0):
    """Which rows (by index, inside probe_window) this round measures: the current one, unknown and stale ones, and
    the plausible best (mu - z sd <= the lowest mu + z sd among the servers alive last time). states: per row."""
    z=Z_PLAUSIBLE_E3/1000;posts=[posterior(s) for s in states];window=probe_window(rows,round_)
    upper=None
    for s,p in zip(states,posts):
        if p is not None and s['alive']:
            u=p[0]+z*math.sqrt(p[1])
            if upper is None or u<upper:upper=u
    plan=[]
    for i,row in enumerate(rows):
        if not window[i]:plan.append(False);continue
        s,p=states[i],posts[i]
        plan.append(bool(row.get('current') or p is None or now-s['t']>=STALE or upper is None or p[0]-z*math.sqrt(p[1])<=upper))
    return plan


def decide_bayes(rows,states):
    """The candidate to change to, or None. rows: this round (alive True/False measured, None not measured);
    states: the decayed model per row after this round's update. Dead/unknown current: the live switchable candidate
    with the lowest posterior mu (as the simple rule's 'best live one'). Working current: the candidate with the
    lowest posterior mu among those with z >= Z_CHANGE (ties: file order): measured this round, live, switchable, with
    availability >= AVAILABLE_PCT."""
    current=None;eligible=[]
    for i,row in enumerate(rows):
        p=posterior(states[i])
        if row.get('current'):current=(row,p)
        elif row.get('alive') is True and row.get('switchable') is not False and p is not None:eligible.append((row,p,states[i]))
    if not eligible:return None
    if current is not None and current[0].get('alive') is True and current[1] is None:return None  # CR-10: no latency
    if current is None or current[0].get('alive') is not True:
        best=None
        for row,p,_ in eligible:
            if best is None or p[0]<best[1][0]:best=(row,p)
        return best[0]
    margin=-math.log(1-MARGIN_PCT/100);mu,var=current[1];best=None
    for row,p,s in eligible:
        if availability(s)<AVAILABLE_PCT:continue
        z=(mu-p[0]-margin)/math.sqrt(var+p[1])
        if z>=Z_CHANGE_E3/1000 and (best is None or p[0]<best[1]):best=(row,p[0])
    return best[0] if best else None


def bayes_round(tunnel,rows,model,io,device,now,round_=0,failed=False):
    """Measure the rows the bandit picks (and all of this round's window when the current server does not answer),
    update the model (in place) and give every row its published reading: alive (this round, else the last known),
    latency_ms (the posterior median exp(mu), whole ms). -> (target or None, probes) - probes: the measured servers."""
    keys=[model_key(tunnel['tunnel_id'],row['profile']) for row in rows]
    states=[model_state(model.get(k),now) for k in keys]
    plan=probe_plan(rows,states,now,round_);window=probe_window(rows,round_)
    measured=[False]*len(rows)
    def run(i):
        m=measure(tunnel['protocol'],rows[i],io,device,tunnel.get('interface'),now,None,failed)  # a12-65 (Nano D3): P6 in the Bayesian round too
        rows[i].update(alive=m['alive'],latency_ms=m['latency_ms'],address=m['address'])
        model[keys[i]]=model_update(model.get(keys[i]),now,m.get('samples') if m['alive'] else None,m['alive'])
        states[i]=model_state(model[keys[i]],now);measured[i]=True
    for i in range(len(rows)):
        if plan[i]:run(i)
        else:rows[i].update(alive=None,latency_ms=None,address=None)
    if any(row.get('current') and measured[i] and rows[i]['alive'] is not True for i,row in enumerate(rows)):
        for i in range(len(rows)):
            if window[i] and not measured[i]:run(i)
    target=decide_bayes(rows,states)
    for i,row in enumerate(rows):
        p=posterior(states[i])
        if not measured[i] and states[i] is not None:row['alive']=states[i]['alive']
        if row.get('alive') is True and p is not None:row['latency_ms']=whole_ms(math.exp(p[0]))
    return target,sum(measured)


def jump_marks(chains,fields):
    """chains: kernel_policy.parse_mangle(); the marks (ints, None when unreadable) of the TUNNEL<id>_ROUTE_POLICY jumps of
    ROUTE_POLICY in the kernel's order, or None when the chain cannot be read (twin of server_pick.lua jump_marks)."""
    if not isinstance(chains,dict) or not isinstance(chains.get('ROUTE_POLICY'),list):return None
    out=[]
    for tokens in chains['ROUTE_POLICY']:
        try:entry=fields(tokens)
        except (ValueError,TypeError,KeyError,IndexError):return None
        target=entry.get('-j')
        if isinstance(target,str) and re.fullmatch(r'TUNNEL[0-9]+_ROUTE_POLICY',target):
            mark=None
            for rule in chains.get(target) or []:
                try:found=fields(rule)
                except (ValueError,TypeError,KeyError,IndexError):return None
                if found.get('-j')=='MARK' and isinstance(found.get('--set-xmark'),str):
                    match=re.fullmatch(r'([0-9]+)/[0-9]+',found['--set-xmark'])
                    mark=int(match.group(1)) if match else None
                    break
            out.append(mark)
    return out


def active_of(io,uci,lists):
    """a12-60 (MT3000 19.11.2026: the carrying source of the pair was handed off as not carrying): with lanes the FIRST
    jump of ROUTE_POLICY belongs to a lane (a target-list rule), not to the channel that carries the everything-rule
    traffic. The carrying mark is the first jump that belongs to a rule of kind 'all'; nothing found: None (unknown is
    carrying). Without io['active_marks'] the single mark of io['active_mark'] is used as before."""
    if callable(io.get('active_marks')):
        try:marks=io['active_marks']()
        except Exception:return None
        if not isinstance(marks,list):return None
        alls=set()
        for t in tunnels(uci):
            rule=rule_of((uci.get('route_policy') or {}).get(t['section']),lists)
            if t.get('mark') is not None and isinstance(rule,dict) and rule.get('kind')=='all':alls.add(t['mark'])
        return next((m for m in marks if isinstance(m,int) and m in alls),None)
    try:return io['active_mark']()
    except Exception:return None


# ---- a12-71 (owner 23.11.2026 ~01:20): the background check of the candidates ----------------------------------------------------
# "the candidates are checked beforehand, in the background": every `every` s (request 'every', channel_model.server_warm_every) the best
# WARM_MAX alive candidates of every carrying (pair) WireGuard channel get the same probe handshake a server change makes (probe_full from
# a temporary interface, it ends at the first handshake: 1-3 s for a live server); a success is recorded in server_health (record_ok), so
# server_health.fresh_ok lets the change that follows skip the probe. Only successes are recorded (a missed probe of a candidate is no
# proof of death). OpenVPN is not probed: since a12-69 a connect test opens a session of the account (MT3000 22.11: it broke the fresh
# session limit), its fresh success comes from the verified changes only. Account budget: no probe when the account has fewer than
# WARM_SPARE free sessions (one for the probe, one stays for the change itself; the change's own rule is 1), none while the account block
# (account_blocked) is up, no WAN, no synced clock, or a channel is failing (the supervisor's business; the monitor does not ask then).
WARM_MAX=2
WARM_SPARE=2
WARM_ROUND_AGE=2*MEASURE_EVERY  # the published round must be this young: the candidates' readings
WARM_STAMP='server-warm.json'    # the last pass: {'time', 'probed': [...], 'skip'}


def warm_targets(published,tunnel,rows,state,now):
    """The candidates of `tunnel` worth a background probe (best first, at most WARM_MAX): alive in the published round, not the current
    server, not rejected / same host, switchable. rows: candidates() of the tunnel (they carry group_id / profile_id)."""
    pub={}
    for t in published.get('tunnels') or [] if isinstance(published,dict) else []:
        if isinstance(t,dict) and t.get('tunnel_id')==tunnel['tunnel_id']:
            pub={c.get('profile'):c for c in t.get('candidates') or [] if isinstance(c,dict)}
    skip=set(rejected(state,tunnel['tunnel_id'],now)) if isinstance(state,dict) else set()
    live=[]
    for row in rows:
        c=pub.get(row['profile'])
        if row.get('current') or c is None or c.get('alive') is not True or c.get('rejected') is True or c.get('same_host') is True:continue
        if row['profile'] in skip or row.get('switchable') is False or c.get('switchable') is False:continue
        live.append(dict(row,alive=True,latency_ms=c.get('latency_ms')))
    return rank(live)[:WARM_MAX]


def warm_note(io,tunnel,profile,verdict,now):
    """a12-71 (Nano review M3; Lua twin warm_note): server-health.json is read-modified-written by the Auto supervisor under the control lock;
    the background check writes it under the SAME lock (io['lock']: a context manager factory). No lock in the io (a lab): written as before.
    The lock not obtained in time: the evidence is dropped (the next pace asks again), never a write outside the lock."""
    import server_health
    lock=io.get('lock')
    try:
        if lock is None:return server_health.note_probe(io,tunnel,profile,verdict,now)
        with lock():return server_health.note_probe(io,tunnel,profile,verdict,now)
    except Exception:return None


def warm_job(io,request,now):
    """One background pass (request: warm, enabled, pair, every; the monitor asks it only while no channel fails). -> {'time','probed','skip'}.
    Lua twin: server_pick.warm_job (shared cases router/tests/server_warm_cases.json)."""
    import server_health
    request=request if isinstance(request,dict) else {}
    out={'time':now,'probed':[],'skip':None}
    pair=[x for x in request['pair'] if isinstance(x,str)] if isinstance(request.get('pair'),list) else []
    every=request['every'] if type(request.get('every')) is int and request['every']>0 else 240
    if request.get('warm') is not True or request.get('enabled') is not True or not pair:out['skip']='off'
    elif request.get('failed'):out['skip']='failing'
    elif not wan_ok(io):out['skip']='wan'
    elif not clock_ok(io):out['skip']='clock'
    elif account_blocked(io,now) is not None:out['skip']='account-blocked'
    if out['skip'] is None:
        try:published=json.loads(io['read'](io['runtime']+'/'+RESULT) or 'null')
        except Exception:published=None
        stamp=published.get('time') if isinstance(published,dict) else None
        if not _stamp(stamp) or not 0<=now-stamp<=WARM_ROUND_AGE:out['skip']='no-fresh-round'
    if out['skip'] is None:
        text=''
        for config in ('route_policy','ovpnclient','wireguard'):
            try:rc,got=io['exec'](['uci','-q','-X','show',config],EXEC_SECONDS)
            except Exception:rc,got=1,''
            if rc==0 and isinstance(got,str):text+=got+'\n'
        uci=parse_uci(text)
        try:state=json.loads(io['read'](io['runtime']+'/'+STATE) or '{}')
        except Exception:state={}
        for tunnel in tunnels(uci):
            if tunnel.get('interface') not in pair or tunnel.get('protocol')!='wireguard':continue
            if budget_full(budget_for(io,tunnel['tunnel_id']),WARM_SPARE):
                out['probed'].append({'tunnel_id':tunnel['tunnel_id'],'skip':'budget'});continue
            try:profiles=io['read'](tunnel['profiles'])
            except Exception:profiles=None
            for row in warm_targets(published,tunnel,candidates(tunnel,profiles,uci),state,now):
                if server_health.fresh_ok(io,tunnel['tunnel_id'],row['profile'],now,every):continue  # a success younger than one pace
                if not wan_ok(io):break
                verdict,_=probe_full(io,tunnel,{'group_id':row['group_id'],'profile_id':row['profile_id']},0)  # lock_wait 0: busy -> 'wait', never waits
                if verdict=='ok' or (verdict in ('silent','loaded') and wan_ok(io) and clock_ok(io)):warm_note(io,tunnel,row['profile'],verdict,now)  # a failure counts like a change's probe
                out['probed'].append({'tunnel_id':tunnel['tunnel_id'],'profile':row['profile'],'verdict':verdict})
    try:io['write'](io['runtime']+'/'+WARM_STAMP,json.dumps(out,sort_keys=True,separators=(',',':')))
    except Exception:pass
    return out


def job(io,request,now):
    """One round: read, (measure, order, switch when enabled), write the published block; returns it.
    request: {'enabled': bool, 'auto_on': bool, 'failed': [interface], 'model': 'simple' | 'bayes' (absent: simple)}.
    The Bayesian model (bayes_round) only changes which servers are measured, the published readings and the choice
    of the target; everything after the choice (carrying, limit, vendor lock, hand-off) is the same.
    a12-65 (A-DESIGN §4.1, marathon 19-21.11: a lane failure never reached the pick - 0 SERVER-PICK rows about lane tunnels):
    'measure': [interface] - the lane tunnels whose own check failed (lanes.failed_lane_interfaces) are measured in this round
    even with the owner switch off (their block gets measured_at = this round's time); their profiles file is never
    reordered and they never get a hand-off; 'pair': [interface] - when given, only these tunnels (the pair's) may get a
    hand-off to the Auto supervisor (a lane tunnel's request was only DEFERRED noise). A current WireGuard server of a
    failed or measured tunnel is dead when its ping fails (measure(failed=True), P6); rejected servers are skipped (reject())."""
    request=request if isinstance(request,dict) else {}
    if request.get('warm_only') is True:return warm_job(io,request,now)  # the background check of the candidates, no round
    enabled=request.get('enabled') is True;auto_on=request.get('auto_on') is True
    bayes=enabled and model_name(request.get('model'))=='bayes'
    model=model_read(io) if bayes else None
    failed=[x for x in request.get('failed') or [] if isinstance(x,str)]
    extra=[x for x in request.get('measure') or [] if isinstance(x,str)] if isinstance(request.get('measure'),list) else []
    pair=[x for x in request['pair'] if isinstance(x,str)] if isinstance(request.get('pair'),list) else None
    text=''
    for config in ('route_policy','ovpnclient','wireguard'):
        try:rc,out=io['exec'](['uci','-q','-X','show',config],EXEC_SECONDS)
        except Exception:rc,out=1,''
        if rc==0 and isinstance(out,str):text+=out+'\n'
    uci=parse_uci(text)
    order=route_order(text)
    lists=read_lists(uci,io['read'])  # L2: GL's per-tunnel target lists (the lane signature compares their content)
    try:state=json.loads(io['read'](io['runtime']+'/'+STATE) or '{}')
    except Exception:state={}
    if not isinstance(state,dict):state={}
    history=state.get('changes') if isinstance(state.get('changes'),dict) else {}
    last=state.get('last') if isinstance(state.get('last'),dict) else {}
    device=io['wan']() if (enabled or extra) and io.get('wan') else None
    active=None;active_read=False
    try:previous=json.loads(io['read'](io['runtime']+'/'+RESULT) or '{}')
    except Exception:previous=None
    round_=next_round(previous)  # R3-07: the probe window of a long list moves every round
    result={'time':now,'round':round_,'enabled':enabled,'tunnels':[]}
    measured={}  # lanes step 3: one measurement per server per round - the same address in two tunnels is measured once
    old_rows={row.get('tunnel_id'):row.get('candidates') for row in (previous.get('tunnels') or [] if isinstance(previous,dict) else []) if isinstance(row,dict)}
    # a12-70 (TXRX for lanes): the current server the last round found sending without receiving, per tunnel
    old_silent={row.get('tunnel_id'):row['data_silent'].get('profile') for row in (previous.get('tunnels') or [] if isinstance(previous,dict) else [])
                if isinstance(row,dict) and isinstance(row.get('data_silent'),dict)}
    avoid=failed_hosts(io,uci,set(failed)|set(extra),old_rows)  # a12-65: the hosts of the failed tunnels' current servers, any protocol
    # a12-68 (OVPN-FAST-FIX F3; MT3000 22.11 01:32: the pair's WG 2066 and OpenVPN 2037 = one host 187.13.8.112 failed together, no
    # channel left): the other pair tunnel's current host is never a target (any protocol, up or down), and two pair tunnels on one
    # host are a published risk (pair_risk, PAIR-SAME-HOST, logged when it appears or changes)
    partner_hosts={};risk=None
    if pair:
        ph=pair_hosts(io,uci,set(pair),old_rows);names=sorted(ph)
        partner_hosts={a:set().union(*[ph[b] for b in names if b!=a]) for a in names}
        for i,a in enumerate(names):
            for b in names[i+1:]:
                shared=sorted(ph[a]&ph[b])
                if shared and risk is None:risk={'code':PAIR_SAME_HOST,'interfaces':[a,b],'hosts':shared}
    kept=[]
    for tunnel in tunnels(uci):
        try:profiles=io['read'](tunnel['profiles'])
        except Exception:profiles=None
        rows=candidates(tunnel,profiles,uci)
        server_place.carry(rows,old_rows.get(tunnel['tunnel_id']))  # the last round's place until this round's is known
        current=next((row['profile'] for row in rows if row['current']),None)
        code=None;ordered=False;target=None
        full=tunnel.get('interface') in extra  # a12-65: a failed lane tunnel, measured even with the owner switch off
        # a12-70: a tunnel whose current server was data-silent in the last round stays failed and fully measured (the lane
        # repair needs a reading taken after its failure began: lane_dispatch D4) until its current server changes
        full=full or (current is not None and old_silent.get(tunnel['tunnel_id'])==current)
        bad=tunnel.get('interface') in failed or full  # P6: the check through this tunnel failed
        # a12-72e (A5/E7, stand -72d 24.11 10:03-10:07: the dead primary under the OpenVPN reserve kept its blocked server for minutes - every other
        # WireGuard server had failed in S3 10-15 min before and stayed skipped 30 min): for a FAILED tunnel the skip of a failed server lasts the
        # owner's server_first_fresh s (request 'fresh'); the server is then re-verified (the supervisor probes it before the change)
        hold=hold_of(request.get('fresh')) if tunnel.get('interface') in failed else None
        skip=set(rejected(state,tunnel['tunnel_id'],now) if hold is None else rejected_walk(state,tunnel['tunnel_id'],now,hold))
        for row in rows:
            if row['profile'] in skip:row['rejected']=True
        reject_hosts(rows)  # a12-69: a rejected server's host is not tried again under another profile
        if bayes and not full:target,_=bayes_round(tunnel,rows,model,io,device,now,round_,bad)
        else:
            window=probe_window(rows,round_)
            for index,row in enumerate(rows):
                if (enabled or full) and window[index]:
                    # lanes step 3: one measurement per server per round (the raw reading is shared, the current-server verdict is per tunnel)
                    row.update(measure(tunnel['protocol'],row,io,device,tunnel.get('interface'),now,measured,bad))
                else:row.update(alive=None,latency_ms=None,address=None)
        # a12-70 (TXRX): the current server of this tunnel was found dead by the data-plane signal (sends, receives nothing >= 15 s)
        silent=any(row.get('current') and row.pop('data_silent',None) for row in rows)
        if silent and io.get('log'):
            try:io['log']('%s: tunnel %s %s: %s'%(DATA_SILENT,tunnel['tunnel_id'],tunnel.get('interface'),TEXT[DATA_SILENT]))
            except Exception:pass
        for row in rows:row.pop('data_silent',None)
        ranked=rank(rows)
        best=next((row['profile'] for row in ranked if row.get('alive') is True),None)
        # owner 23.11.2026 15:42, setting server_order: with 'list' GL's own list is the walk order (No.1, No.2, No.3, as GL does) and is never
        # re-sorted by latency (the sort puts the best live server right after the current one: it would turn No.3 into No.2 behind the owner's back);
        # with 'fastest' (default) the sort stays as it was
        if enabled and profiles is not None and order_name(request.get('server_order'))!='list':
            planned=plan_profiles_order(profiles,current,ranked)
            if planned!=profiles:
                try:ordered=io['write'](tunnel['profiles'],planned) is True
                except Exception:ordered=False
        partner=partner_hosts.get(tunnel.get('interface'))
        if partner:  # a12-68 (F3): after the measurement (the measured address counts too)
            for row in rows:
                if not row['current'] and hosts_of(row)&partner:row['same_host']=True
        if not bayes or full:target=decide(ranked,avoid)
        # server_order 'list': a dead or unknown current server is followed by the next live server of GL's list (decide() above would take the fastest)
        if order_name(request.get('server_order'))=='list' and not any(row['current'] and row.get('alive') is True for row in rows):
            target=decide_list(rows,avoid)
        # the Bayesian choice too (a12-65, a12-68); a12-71: decide() itself returns a same_host row only as the last reserve
        if target is not None and (target.get('rejected') is True or (target.get('same_host') is True and not (not bayes or full))):target=None
        # a12-71 (owner 23.11.2026, golden rule): fail - the channel failed and its current server is not known alive: the change answers a
        # FAILED server (walk through the list, as GL does) and is never stopped by the hourly limit or the exhaustion; a failed channel whose
        # current server still answers is a change for quality: both limits stay
        fail=tunnel['interface'] in failed and not any(row['current'] and row.get('alive') is True for row in rows)
        if (enabled and target is not None and tunnel['interface'] in failed and (pair is None or tunnel['interface'] in pair)
                and (fail or exhausted(state,tunnel['tunnel_id'],now) is None)):
            if not active_read:
                active_read=True
                active=active_of(io,uci,lists)
            carrying=active is None or tunnel['mark'] is None or tunnel['mark']==active
            # a12-71: with the owner's server_first the hand-off of a failed CARRYING pair tunnel is written too; the supervisor decides
            # (its gate refuses it unless the pair's own failure rule armed the change: SERVER-PICK-CARRYING otherwise)
            if request.get('server_first') is True and pair is not None and tunnel['interface'] in pair:carrying=False
            left,times=changes_left(history,tunnel['tunnel_id'],now)
            plan=switch_plan(tunnel,target,enabled,auto_on,carrying,vendor_busy(tunnel['tunnel_id'],io),left,fail)
            code=plan['code']
            if code is None:
                # Stage 2: only the Auto supervisor changes a server (inside its lock, without a pair readopt).
                old=next((row for row in rows if row['current']),None)
                hand={'time':now,'tunnel_id':tunnel['tunnel_id'],'protocol':tunnel['protocol'],'interface':tunnel['interface'],
                         'section':tunnel['section'],'from':current,'to':target['profile'],'group_id':target['group_id'],
                         'profile_id':target['profile_id'],'from_ms':old.get('latency_ms') if old else None,
                         'to_ms':target.get('latency_ms'),'from_location':old['location'] if old else None,'to_location':target['location']}
                # a12-60: one row per tunnel (read-merge-write): the last failed tunnel never overwrites another one's request
                try:wrote=hand_put(io,tunnel['tunnel_id'],hand,now) is True
                except Exception:wrote=False
                code=REQUESTED if wrote else FAILED
            if code!=REQUESTED:
                try:hand_put(io,tunnel['tunnel_id'],None,now)  # no request for this tunnel (carrying, limit, ...)
                except Exception:pass
            if code in EVENT_CODES and io.get('log'):
                try:io['log'](log_line(code,tunnel,None))
                except Exception:pass
        result['tunnels'].append({'tunnel_id':tunnel['tunnel_id'],'protocol':tunnel['protocol'],'interface':tunnel['interface'],
            'current':current,'best':best,'ordered':ordered,'code':code,'last_change':last.get(str(tunnel['tunnel_id'])),
            'candidates':[public_row(row) for row in rows],
            # lanes discovery (read only): the rule of this tunnel and the GL group name of its servers
            'rule':with_slot(rule_of((uci.get('route_policy') or {}).get(tunnel['section']),lists),tunnel['section'],order),
            'provider':provider(uci,tunnel['protocol'],tunnel['group_id'] or (rows[0]['group_id'] if rows else None))})
        # a12-65 (A-DESIGN D4; Nano X1): this lane tunnel was measured in this round - every candidate marked alive in the block
        # was measured now (an unmeasured row of a long list is alive None and never a target); the lane repair acts only on
        # a reading taken after its failure began
        if full:result['tunnels'][-1]['measured_at']=now
        # a12-70: the published data-plane verdict on the current server (lane_dispatch.decide_repair: a failed lane)
        if silent and current is not None:result['tunnels'][-1]['data_silent']={'profile':current,'time':now}
        kept.append(rows)
    if bayes:
        try:io['write'](io['runtime']+'/'+MODEL,model_text(model,now))
        except Exception:pass
    # a12-70 (owner 22.11): our own sessions per VPN account and the account block while the session limit is suspected
    result['accounts']=with_budget(account_sessions(uci,tunnels(uci)),request.get('account_other'),request.get('account_limit'))
    view=account_view(state,now)
    if view is not None:result['account_limit']=view
    if risk is not None:
        result['pair_risk']=risk
        if io.get('log') and (previous.get('pair_risk') if isinstance(previous,dict) else None)!=risk:
            try:io['log']('%s: both tunnels of the pair (%s) use servers on one host (%s): an outage or block of that host takes both channels '
                          'down at once; the next server change avoids it'%(PAIR_SAME_HOST,', '.join(risk['interfaces']),', '.join(risk['hosts'])))
            except Exception:pass
    first=json.dumps(result,sort_keys=True,separators=(',',':'))
    try:io['write'](io['runtime']+'/'+RESULT,first)
    except Exception:pass
    # Server display standard (server_place.py): resolve the hosts, place them (host name, GL location, registry with
    # the owner switch on), then publish again. After the first write: a slow resolver never delays the round's block.
    try:
        server_place.enrich([row for rows in kept for row in rows],io,request,now)
        for entry,rows in zip(result['tunnels'],kept):entry['candidates']=[public_row(row) for row in rows]
        second=json.dumps(result,sort_keys=True,separators=(',',':'))
        if second!=first:io['write'](io['runtime']+'/'+RESULT,second)
    except Exception:pass
    return result


def failed_hosts(io,uci,failed,old_rows=None):
    """a12-65 (coordinator 21.11, P5 across protocols): the hosts (host_of) of the current servers of the tunnels whose
    interface is in `failed` - a candidate of any tunnel on one of them is chosen only when nothing else answers. Sorted."""
    out=set()
    for tunnel in tunnels(uci):
        if tunnel.get('interface') not in failed:continue
        try:profiles=io['read'](tunnel['profiles'])
        except Exception:profiles=None
        rows=candidates(tunnel,profiles,uci)
        server_place.carry(rows,(old_rows or {}).get(tunnel['tunnel_id']))
        host=host_of(next((row for row in rows if row['current']),None))
        if host is not None:out.add(host)
    return sorted(out)


# a12-71 pairret (owner rule: every code with its numeric code): the log line of a failed change names VPN-SRV-017 (005-010-017) - stand 71e
# had SERVER-PICK-FAILED lines with no number. Lua: server_pick.LOG_NUMERIC.
# a12-72c (E11): SERVER-PICKED VPN-SRV-022 and WG-SERVER-NO-HANDSHAKE VPN-SRV-050 carry their numeric code too (stand 72: S1 lines had none)
LOG_NUMERIC={FAILED:' VPN-SRV-017 (005-010-017)',PICKED:' VPN-SRV-022 (005-010-022)',NO_HANDSHAKE:' VPN-SRV-050 (005-010-050)'}


def log_line(code,tunnel,change,rows=None):
    """The system log line of an outcome. A server the published block knows (rows: its candidates) is named by the
    standard line (server_place.text, owner standard 12.11.2026: "OpenVPN · Germany, Frankfurt · 185.12.34.56 (40354_2034)")."""
    line='%s%s: %s (tunnel %d %s)'%(code,LOG_NUMERIC.get(code,''),TEXT[code],tunnel['tunnel_id'],tunnel['protocol'])
    if change:
        def name(profile,loc):
            for c in rows if isinstance(rows,list) else []:
                if isinstance(c,dict) and isinstance(profile,str) and c.get('profile')==profile:
                    return server_place.text(server_place.places(),c,'en',tunnel.get('protocol'))
            return loc or profile or '?'
        line+=': %s -> %s, %s -> %s ms'%(name(change.get('from'),change.get('from_location')),name(change.get('to'),change.get('to_location')),
                                         '?' if change.get('from_ms') is None else change['from_ms'],'?' if change.get('to_ms') is None else change['to_ms'])
    return line


# ---- the monitor's side ------------------------------------------------------------------------------------------
def failed_interfaces(profiles):
    """Interfaces of channels whose last check failed (not inactive, not skipped by the check limit)."""
    out=[]
    for row in profiles if isinstance(profiles,list) else []:
        if not isinstance(row,dict):continue
        code=row.get('code');iface=row.get('interface')
        # a12-61: an idle channel whose failure model already says failed counts too
        model=row.get('failure_model')
        model_failed=isinstance(model,dict) and model.get('failed') is True and code not in ('PROFILE-INACTIVE','CHECK-LIMIT')
        if (isinstance(code,str) and code not in ('PROFILE-INACTIVE','CHECK-LIMIT') or model_failed) and isinstance(iface,str) and iface not in out:out.append(iface)
    return sorted(out)


def due(last_start,previous_failed,failed,clock):
    """A new round is due: never ran, MEASURE_EVERY seconds passed, or a channel failed that was not failed before."""
    if last_start is None or clock-last_start>=MEASURE_EVERY:return True
    return any(iface not in (previous_failed or []) for iface in failed)


def carrying_retry(picked,previous_failed,retried,last_start,clock):
    """{'failed','retried'}: previous_failed without the channels the last round skipped because they still carried the
    traffic, once RETRY_CARRYING seconds passed, and at most once per failure (retried; the caller drops a channel from it
    when the channel recovers). The round a failure starts often runs before Auto has moved the traffic to the reserve
    (MT3000 02.11.2026, SERVER-PICK-CARRYING and no server change); a channel that keeps carrying (reserve down, hold)
    is looked at again every RETRY_AGAIN seconds (a12-61), not once per failure. a12-62: so is any failed channel the last
    round did not hand off (code other than REQUESTED, e.g. none: no live better server yet)."""
    failed=list(previous_failed or []);done=list(retried or [])
    if last_start is None or clock-last_start<RETRY_CARRYING or not isinstance(picked,dict):return {'failed':failed,'retried':done}
    skipped={row.get('interface') for row in picked.get('tunnels') or [] if isinstance(row,dict) and row.get('code')!=REQUESTED}
    again=[iface for iface in failed if iface in skipped and iface not in done]
    # a12-61: a channel that keeps carrying is looked at again every RETRY_AGAIN s (the carrying tunnel changes with a Stop/Start or a switch)
    later=[iface for iface in failed if iface in skipped and iface in done and clock-last_start>=RETRY_AGAIN]
    return {'failed':[iface for iface in failed if iface not in again and iface not in later],'retried':done+again}


def project(value):
    """The checked copy of server-pick.json for the status (both monitors), or None."""
    if not isinstance(value,dict) or type(value.get('enabled')) is not bool or not isinstance(value.get('tunnels'),list):return None
    stamp=value.get('time')
    if isinstance(stamp,bool) or not isinstance(stamp,(int,float)) or stamp!=stamp or stamp<0:return None
    out=[]
    for row in value['tunnels'][:MAX_TUNNELS]:
        if not isinstance(row,dict) or row.get('protocol') not in _IFACE or not isinstance(row.get('candidates'),list):return None
        candidates_out=[]
        for c in row['candidates'][:MAX_CANDIDATES]:
            if not isinstance(c,dict) or not isinstance(c.get('profile'),str) or not _LINE.fullmatch(c['profile']):return None
            ms=c.get('latency_ms');alive=c.get('alive')
            if ms is not None and whole_ms(ms)!=ms or alive is not None and type(alive) is not bool:return None
            host=c.get('endpoint')
            candidates_out.append(dict({'profile':c['profile'],'location':location(c.get('location')),
                                   'latency_ms':ms,'alive':alive,
                                   'endpoint':host if isinstance(host,str) and _HOST.fullmatch(host) else None},
                                   **server_place.project_fields(c)))
            if c.get('switchable') is False:candidates_out[-1]['switchable']=False  # a12-65
        iface=row.get('interface')
        change=project_change(row.get('last_change'))
        if change is False:return None
        measured=row.get('measured_at')  # a12-65 (D4): only when the job measured every server of the tunnel
        out.append({'measured_at':measured} if _stamp(measured) and measured>=0 else {})
        silent=row.get('data_silent')  # a12-70: TUNNEL-DATA-SILENT on the current server in this round
        if (isinstance(silent,dict) and isinstance(silent.get('profile'),str) and _LINE.fullmatch(silent['profile'])
                and _stamp(silent.get('time')) and silent['time']>=0):out[-1]['data_silent']={'profile':silent['profile'],'time':silent['time']}
        out[-1].update({'tunnel_id':row.get('tunnel_id') if isinstance(row.get('tunnel_id'),int) and not isinstance(row.get('tunnel_id'),bool) else None,
                    'protocol':row['protocol'],'interface':iface if isinstance(iface,str) and _IFACE[row['protocol']].fullmatch(iface) else None,
                    'current':row.get('current') if isinstance(row.get('current'),str) and _LINE.fullmatch(row['current']) else None,
                    'best':row.get('best') if isinstance(row.get('best'),str) and _LINE.fullmatch(row['best']) else None,
                    'ordered':row.get('ordered') is True,'code':row.get('code') if row.get('code') in CODES else None,
                    'last_change':change,
                    'candidates':candidates_out,'rule':project_rule(row.get('rule')),
                    'provider':row.get('provider') if isinstance(row.get('provider'),str) and _PROVIDER.fullmatch(row['provider']) else None})
    result={'time':stamp,'enabled':value['enabled'],'tunnels':out}
    # a12-68 (OVPN-FAST-FIX F3): the pair's two tunnels on one host, shown in the status (only a well-formed row). Lua: project
    risk=value.get('pair_risk')
    if (isinstance(risk,dict) and risk.get('code')==PAIR_SAME_HOST and isinstance(risk.get('interfaces'),list) and len(risk['interfaces'])==2
            and isinstance(risk.get('hosts'),list) and 1<=len(risk['hosts'])<=8
            and all(isinstance(x,str) and (_IFACE['wireguard'].fullmatch(x) or _IFACE['openvpn'].fullmatch(x)) for x in risk['interfaces'])
            and all(isinstance(h,str) and 1<=len(h)<=253 and _RISK_HOST.fullmatch(h) for h in risk['hosts'])):
        result['pair_risk']={'code':risk['code'],'interfaces':list(risk['interfaces']),'hosts':list(risk['hosts'])}
    # a12-70: the sessions per account and the suspected account session limit (only well-formed rows). Lua: project
    accounts=value.get('accounts')
    if isinstance(accounts,list):
        good=[]
        for a in accounts[:MAX_TUNNELS]:
            if not (isinstance(a,dict) and isinstance(a.get('account'),str) and _ACCOUNT.fullmatch(a['account'])):continue
            nums=[a.get(k) for k in ('wireguard','openvpn','sessions')]
            if all(isinstance(x,int) and not isinstance(x,bool) and 0<=x<=MAX_TUNNELS for x in nums):
                row={'account':a['account'],'wireguard':nums[0],'openvpn':nums[1],'sessions':nums[2]}
                budget=[a.get(k) for k in ('other','used','limit')]
                if all(isinstance(x,int) and not isinstance(x,bool) and 0<=x<=BUDGET_MAX+MAX_TUNNELS for x in budget):
                    row.update(other=budget[0],used=budget[1],limit=budget[2])
                good.append(row)
        result['accounts']=good
    limit=value.get('account_limit')
    if (isinstance(limit,dict) and limit.get('code')==ACCOUNT_LIMIT and _stamp(limit.get('since')) and _stamp(limit.get('until'))
            and isinstance(limit.get('hosts'),list) and len(limit['hosts'])<=8
            and all(isinstance(h,str) and 1<=len(h)<=253 and _RISK_HOST.fullmatch(h) for h in limit['hosts'])):
        result['account_limit']={'code':ACCOUNT_LIMIT,'since':limit['since'],'until':limit['until'],'hosts':list(limit['hosts'])}
    return result


_ACCOUNT=re.compile('[a-z0-9][a-z0-9 ._()+:?-]{0,40}')


_RISK_HOST=re.compile('[A-Za-z0-9][A-Za-z0-9.:-]*')


def project_change(change):
    """A last_change record checked field by field: None (no change yet), False (malformed) or the copy."""
    if change is None:return None
    if not isinstance(change,dict) or isinstance(change.get('time'),bool) or not isinstance(change.get('time'),(int,float)):return False
    out={'time':change['time']}
    for key in ('from','to'):
        value=change.get(key)
        if value is not None and not (isinstance(value,str) and _LINE.fullmatch(value)):return False
        out[key]=value
    for key in ('from_ms','to_ms'):
        value=change.get(key)
        if value is not None and whole_ms(value)!=value:return False
        out[key]=value
    for key in ('from_location','to_location'):out[key]=location(change.get(key))
    return out


def events(result,seen,codes=EVENT_CODES):
    """History events of a finished round newer than `seen` (one per tunnel with an event code)."""
    if not isinstance(result,dict) or not isinstance(result.get('time'),(int,float)) or (seen is not None and result['time']<=seen):return []
    return [{'time':result['time'],'code':row['code'],'tunnel_id':row.get('tunnel_id')}
            for row in result.get('tunnels') or [] if isinstance(row,dict) and row.get('code') in codes]


# ---- the router's io (Python runtime) ----------------------------------------------------------------------------
def pick_uplink(rows):
    """`network.interface dump` rows -> the device of the up non-VPN interface with the lowest-metric default route."""
    best=None
    for row in rows if isinstance(rows,list) else []:
        if not isinstance(row,dict) or row.get('up') is not True:continue
        name,device=row.get('interface'),row.get('l3_device')
        if not isinstance(name,str) or re.match(r'(wgclient|ovpnclient|wgserver|ovpnserver|lan|loopback)',name):continue
        if not isinstance(device,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,15}',device):continue
        for route in row.get('route') if isinstance(row.get('route'),list) else []:
            if isinstance(route,dict) and route.get('target')=='0.0.0.0' and route.get('mask')==0:
                metric=route.get('metric') if type(route.get('metric')) is int else 0
                if best is None or metric<best[0]:best=(metric,device)
    return best[1] if best else None


def router_io(runtime='/var/run/homensai-vpn'):
    import os
    import socket
    import subprocess
    import time
    def read(path):
        try:
            with open(path,'rb') as stream:return stream.read(MAX_TEXT).decode('utf-8','replace')
        except OSError:return None
    def write(path,text):
        directory,name=os.path.split(path)
        pending=os.path.join(directory,'.'+name+'.pending')
        try:
            with open(pending,'w',encoding='utf-8') as stream:stream.write(text);stream.flush();os.fsync(stream.fileno())
            os.chmod(pending,0o644 if path.startswith('/etc/vpn_profiles.d/') else 0o600)
            os.replace(pending,path);return True
        except OSError:
            try:os.unlink(pending)
            except OSError:pass
            return False
    def run(argv,seconds):
        try:
            done=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=seconds)
            return done.returncode,done.stdout[:MAX_TEXT].decode('utf-8','replace')
        except (OSError,subprocess.SubprocessError):return 255,''
    def tcp(host,port,timeout,device):
        sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        try:
            if device:sock.setsockopt(socket.SOL_SOCKET,25,device.encode()+b'\0')  # SO_BINDTODEVICE
            sock.settimeout(timeout);started=time.monotonic()
            sock.connect((host,port))
            return (time.monotonic()-started)*1000
        except OSError:return None
        finally:sock.close()
    def alive(pid):return os.path.exists('/proc/%d'%pid)
    def wan():
        # The uplink that holds the default route: wan, or wwan when the router is a Wi-Fi repeater (MT3000, 02.11.2026).
        rc,out=run(['ubus','call','network.interface','dump'],5)
        try:rows=json.loads(out).get('interface') if rc==0 else None
        except (ValueError,AttributeError):rows=None
        return pick_uplink(rows)
    def active_mark():
        from kernel_policy import parse_mangle,fields
        from dns_mark import active_from_chains
        rc,out=run(['iptables-save','-t','mangle'],10)
        mark=active_from_chains(parse_mangle(out),fields) if rc==0 else None
        return parse_mark(mark)
    def active_marks():
        from kernel_policy import parse_mangle,fields
        rc,out=run(['iptables-save','-t','mangle'],10)
        return jump_marks(parse_mangle(out),fields) if rc==0 else None
    def log(line):run(['logger','-t','homensai-vpn',line],5)
    def resolve(host):
        # the router's resolver (getaddrinfo, the same path as the measurement's ping and connect): IPv4 first, else IPv6
        for family in (socket.AF_INET,socket.AF_INET6):
            try:found=socket.getaddrinfo(host,None,family,socket.SOCK_DGRAM)
            except (OSError,UnicodeError):found=[]
            out=[]
            for item in found:
                text=item[4][0]
                if text not in out:out.append(text)
            if out:return out
        return []
    def clock():return time.monotonic()
    def lock():
        from auto_control import control_lock  # a12-71: the background check writes the health file under the supervisor's lock
        return control_lock()
    return {'lock':lock,'runtime':runtime,'read':read,'write':write,'exec':run,'tcp':tcp,'alive':alive,'wan':wan,'active_mark':active_mark,'active_marks':active_marks,'log':log,
            'resolve':resolve,'clock':clock,'sleep':time.sleep}  # a12-70: sleep for the tx/rx window (txrx_state)
