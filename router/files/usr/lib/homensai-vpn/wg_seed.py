"""HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE

a12-22 WG ENDPOINT SEED (T_lan; plug alpha12-20 P10). GL's wgclient proto resolves its endpoint NAME inside `wg setconf`
(wireguard-tools' getaddrinfo loop). Before the WAN exists every try ends in musl's 5 s timeout (dnsmasq without an upstream answers
REFUSED, which musl ignores) plus wg's sleep: P10 'Try again' ~61.9 and ~67.9 s, WAN ~67.2 s, wgclient1 up ~69.9 s, carry 70.x s.
The seed answers that one resolution from a VERIFIED cached IPv4, for the boot window only.

a12-26 B: SHIPS ENABLED (WG_SEED_ENABLED=True; was shipped off since a12-22 pending the router checks N1-N7 of
private/wg-seed-router-checks-20261113.md). Plug alpha12-23/-24 (84 boots): in 17 % wgclient1 came up ~64 s after wwan instead of ~2 s,
netifd 'wgclient1: Try again: <host>:51820' at 58-66 s (wireguard-tools' resolution loop before the uplink DNS works). With the flag off
nothing here reads, writes, resolves or logs anything (every entry point returns 'OFF' first).

- seed_boot (pair_own.own_boot_start, before tunnel_start, only with the own carry gate open; a12-27: also with the WAN already up, which
  is the real boot: the early watcher starts at the first WAN ifup): ONE
  dnsmasq addn-hosts line in /tmp/hosts (RAM) + SIGHUP to dnsmasq. No UCI, no GL profile change, nothing the GL UI shows. The
  entry's use count goes up on flash FIRST (WG_CACHE_MAX_USES seeded boots without a refresh).
- seed_wan_up (hotplug 15-homensai-wgseed on the WAN ifup, own detached process; seed_tick is the backstop): a12-27: the seed is HELD
  (right after the WAN ifup the upstream DNS is not usable yet and the proto's resolution still fails until ~129 s); it goes with the
  handshake of every seeded member, or WG_SEED_HOLD s after the WAN (or the seeding, if the WAN was already up), then every later
  resolution is the stock one (before a12-27 the seed went first at the WAN ifup). A peer still on the cached IP with no handshake is re-created at runtime from its own
  live config (backend.wg_kick: `wg showconf | wg setconf`, checked to hold exactly this one peer), so its first initiation leaves
  now, not on the 5 s retransmit timer armed while there was no WAN. Then the real DNS answer: a cached IP it excludes, or no
  handshake WG_HANDSHAKE_SECONDS after the WAN, restarts the interface through netifd ONCE per boot (the stock path, now with the
  WAN and the real DNS). A wrong cached IP so costs at most about what the stock resolution costs today.
- refresh (pair_own.wg_side from the supervisor's idle loop, Auto wanted): the cache is written ONLY from a verified resolution (the
  live endpoint in a fresh real DNS answer AND a fresh handshake of the profile's peer key and port), at most once per
  WG_CACHE_REWRITE s (and when the use count must go back to 0). Expiry: WG_CACHE_MAX_AGE (wall clock; at boot sysfixtime gives a
  lower bound of the real age) and WG_CACHE_MAX_USES.
- stop (pair_own.wg_side when the own carry gate says Stop / Auto off / another boot mode): a seeded peer still on the cached IP
  without a handshake is given back to the stock path (netifd restart once), then the seed, the state, the claims and the cache go.
- a12-36 (plug a1235 on -35, P4 43284 / 43288; VPN-FLT-046 / 005-011-046): the early seed of a12-34/-35 (seed_early, boot script
  /etc/init.d/homensai-wgseed START=18, WG-SEED-EARLY / VPN-SET-103) is REMOVED: with it GL's `wg setconf` succeeded before the uplink
  worked, GL's vpn-failover-watcher (30 s, wall clock, chronyd steps the clock at ~70-76 s) fired before the first handshake and
  tunnel-switch.sh cycled the servers - late P4 (finished Stop): 0 of 8 on -30..-33 without it, 6 of 6 on -34/-35 with it (Fisher
  p = 0.0003). A boot after a finished Stop is again the -33 one: GL alone, nothing of ours before our service. KEPT-STOP stays.
Leak-neutral: no firewall, route or LAN rule is touched, only WHEN the router's own tunnel learns its endpoint; the own carry stays
fail-closed (pair_own). The private key of `wg showconf` stays in memory inside backend.wg_kick: never logged, never stored.
- a12-41 (plug a1239, WG-SEED-NO-REKICK): under Stop the seeded member that is down, has no handshake and sees the WAN up is restarted
  through netifd ONCE per boot (_stop_rekick, WG-SEED-STOP-REKICK; seed kept) - at the seeding when the WAN is up, else from the first
  decision pass after the WAN; never after gl_nudge's claim, a handshake, netifd up or WG_STOP_REKICK_LATEST s of uptime.
- a12-43 (plug -41 P4 43497: the re-kick at 67.9 s cut the setup that our early stock reload, PREP-STOCK-NETWORK-APPLIED, had started
  3 s before; GL's watcher fired at ~110 s, tunnel-switch tried all 4 profiles: 207 s without internet): under Stop nothing here restarts
  the tunnel any more. The early stock reload of the boot pass is the ONE boot action; WG-SEED-STOP-REKICK only logs, once per boot,
  that the old re-kick condition held. The KEPT-STOP seed (one hosts line: the profile's NAME -> one server's IP) is never written from
  QUIET_FROM s of uptime or while GL's tunnel-switch runs ('LATE' / 'SWITCHING' in WG-SEED-KEPT-STOP-SKIP), and a held seed is released
  at once when GL's rotation starts ('released (SWITCHING)'): the other profiles share that name (plug -41 43497: profile 2006 started
  at 86 s with the seed of 2007's server still in place; a second seed 'use 2' came at 138 s in the middle of the rotation), so GL's
  rotation sees only the stock DNS.
Lua twin: lua/wg_seed.lua (same names, constants, statuses and log lines)."""
import json
import os
import re
import time

import pair_auto as p

WG_SEED_ENABLED=True
WG_CACHE_PATH='/etc/homensai-vpn/wg-endpoint.json'  # ours, on flash (must survive the power cut)
WG_SEED_HOSTS='/tmp/hosts/homensai-wg-seed'          # dnsmasq addn-hosts directory (RAM); the hotplug's trigger
WG_SEED_TMP='/tmp/homensai-wg-seed.hosts.tmp'        # NOT in /tmp/hosts: dnsmasq reads every file there
WG_SEED_STATE='/tmp/homensai-wg-seed.json'           # RAM: what was seeded this boot, the WAN-up time, the refresh tries
WG_SEED_CLAIMS='/tmp/homensai-wg-seed.claims'        # RAM: mkdir claims 'wan' and 'restart-<key>' (atomic in both twins)
WG_SEED_WINDOW=600                                    # = pair_auto.FAST_CARRY_WINDOW: the seed never outlives the boot window
WG_CACHE_MAX_AGE=7*86400
WG_CACHE_MAX_USES=3
WG_CACHE_REWRITE=86400
WG_RESOLVE_SECONDS=2
WG_FILE_MAX=65536                                     # a12-27: no file of ours (cache, state) is read beyond this many bytes
WG_SEED_HOLD=20                                       # a12-27: the seed is held until the handshake, at most this long after the WAN
# a12-30 (plug alpha12-28 P1 02:07, uptime 78.6 s): the HANDSHAKE (our kick) came while netifd's wgclient1 proto was still inside its
# own `wg setconf` name loop; the seed went with the handshake, the loop then met the failing real DNS and netifd reported the
# interface up only at ~133 s (55 s later; the carry sat on OpenVPN, which died at 126 s: a 25.5 s HTTPS gap). The seed now stays until
# netifd says the member is UP (the proto consumed it), at most this long after the WAN (then the old rule: the handshake decides).
WG_SEED_UP_HOLD=60
WG_HANDSHAKE_FRESH=180
# a12-41 (plug a1239 P4/P8, 3 of 8 cycles: WG-SEED-NO-REKICK; owner Stop, Auto off): GL's wgclient1 failed 6 times to resolve its endpoint
# name before the uplink was up; our seed hint came at 72-74 s but nobody re-ran the proto, GL's vpn-failover-watcher hit its 46 s
# startup timeout, tunnel-switch.sh rotated the profiles and then went back: a 9-13 s outage after the internet was there. Under Stop
# the seeded member that is not up and has no handshake while the WAN is up is restarted through netifd ONCE per boot (backend.tunnel_restart,
# the seed stays so the proto's resolution is answered), not later than this uptime.
WG_STOP_REKICK_LATEST=120
GL_NUDGE_CLAIM='/tmp/homensai-gl-nudge.claim'  # gl_nudge.py's RAM claim: its handler already ran, never kick after it
GL_QUIET_FROM=75                               # a12-43 = gl_nudge.QUIET_FROM: GL's own start window, no new KEPT-STOP seed from then on
WG_REFRESH_AFTER=90
WG_REFRESH_EVERY=60
WG_REFRESH_TRIES=5
_LABEL=r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
_HOST=re.compile(r'(?=.{1,253}\Z)%s(?:\.%s)+\Z'%(_LABEL,_LABEL))
_PUB=re.compile(r'[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=\Z')
_OCTET=re.compile(r'(?:0|[1-9][0-9]{0,2})\Z')
_DEV=re.compile(r'[A-Za-z0-9_.-]{1,15}\Z')
_NEEDS=('wg_profile','wg_peer','wg_kick','resolve','dns_reload','seed_contract','tunnel_restart','tunnel_up','tunnel_device','carry_pair',
        'wan_up')
_LEARN=('wg_profile','wg_peer','resolve','tunnel_up','tunnel_device','carry_pair')


def _wall():
    return time.time()


def _now():
    return float(p._uptime())


def _num(value):
    return value if type(value) in (int,float) else None


def _int(value):
    return value if type(value) is int else None


def _log(text):
    try:p.carry_log(text)
    except Exception:pass  # noqa: BLE001 -- observation-grade


# ---------------------------------------------------------------------------------------------------------------------------
# pure parsers (shared cases with the Lua twin; the backends of both twins call them)
# ---------------------------------------------------------------------------------------------------------------------------
def ipv4(text):
    """The canonical dotted IPv4 an endpoint may use, else None (0/8, 127/8, 169.254/16, 224/3 refused). Lua: ipv4."""
    if not isinstance(text,str):return None
    parts=text.split('.')
    if len(parts)!=4 or not all(_OCTET.match(part) for part in parts):return None
    octets=[int(part) for part in parts]
    if max(octets)>255 or octets[0] in (0,127) or octets[0]>=224 or octets[:2]==[169,254]:return None
    return '.'.join(str(octet) for octet in octets)


def valid_host(host):
    """A lower-case DNS name of at least two labels (never an IP literal, a space, a newline or a wildcard). Lua: valid_host."""
    return isinstance(host,str) and _HOST.match(host) is not None and not re.fullmatch(r'[0-9.]+',host)


def valid_pub(pub):
    return isinstance(pub,str) and _PUB.match(pub) is not None


def valid_dev(dev):
    return isinstance(dev,str) and _DEV.match(dev) is not None


def endpoint(text):
    """GL's uci end_point 'host:port' -> (lower-case host, port) for a DNS name, else None. Lua: endpoint."""
    if not isinstance(text,str):return None
    match=re.fullmatch(r'([A-Za-z0-9][A-Za-z0-9.-]{0,252}):([0-9]{1,5})',text.strip())
    if not match:return None
    host=match.group(1).lower();port=int(match.group(2))
    return (host,port) if valid_host(host) and 0<port<65536 else None


def parse_peer(endpoints,handshakes):
    """`wg show <dev> endpoints` + `wg show <dev> latest-handshakes` (no private key in either) -> {'pub','ip','port','handshake'}
    of the device's ONE peer with an IPv4 endpoint (handshake 0 = none yet), else None. Lua: parse_peer."""
    def rows(text):
        out=[]
        for line in (text.split('\n') if isinstance(text,str) else []):
            if line.strip():out.append(line.strip().split('\t'))
        return out
    first,second=rows(endpoints),rows(handshakes)
    if len(first)!=1 or len(second)!=1 or len(first[0])!=2 or len(second[0])!=2:return None
    pub,where=first[0]
    if not valid_pub(pub) or second[0][0]!=pub or not re.fullmatch(r'0|[1-9][0-9]{0,11}',second[0][1]):return None
    match=re.fullmatch(r'([0-9.]{7,15}):([0-9]{1,5})',where)
    ip=ipv4(match.group(1)) if match else None
    if ip is None or not 0<int(match.group(2))<65536:return None
    return {'pub':pub,'ip':ip,'port':int(match.group(2)),'handshake':int(second[0][1])}


def parse_nslookup(text):
    """BusyBox `nslookup <host> 127.0.0.1` -> the IPv4 answers ([] for NXDOMAIN or no A), None when nothing usable. Lua: parse_nslookup."""
    if not isinstance(text,str):return None
    if re.search(r"can't find [^\n]*NXDOMAIN",text):return []
    out=[];named=False
    for line in text.split('\n'):
        line=line.strip()
        if line.startswith('Name:'):named=True;continue
        if named and line.startswith('Address'):
            value=line.split(':',1)[1].strip() if ':' in line else ''
            ip=ipv4(value.split(' ')[0]) if value else None
            if ip is not None and ip not in out:out.append(ip)
    if out or named:return out
    return None


def conf_ok(conf,pub):
    """`wg showconf` text safe to give back to `wg setconf`: one [Interface] with a PrivateKey, exactly ONE [Peer] whose PublicKey is
    pub and that has an Endpoint. Anything else is never written (setconf replaces the whole device). Lua: conf_ok."""
    if not isinstance(conf,str) or not valid_pub(pub) or len(conf)>8192:return False
    lines=[line.strip() for line in conf.split('\n')]
    if lines.count('[Interface]')!=1 or lines.count('[Peer]')!=1 or lines.index('[Interface]')>lines.index('[Peer]'):return False
    peer=lines[lines.index('[Peer]')+1:]
    head=lines[:lines.index('[Peer]')]
    return (any(re.fullmatch(r'PrivateKey = [A-Za-z0-9+/]{43}=',line) for line in head) and 'PublicKey = %s'%pub in peer
            and any(line.startswith('Endpoint = ') for line in peer))


def contract_ok(resolv,configs):
    """The seed reaches the resolver the proto asks: resolv.conf's first nameserver 127.0.0.1 and a dnsmasq config with the line
    addn-hosts=/tmp/hosts (OpenWrt's dnsmasq init). resolv: text, configs: list of texts. Lua: contract_ok."""
    if not isinstance(resolv,str) or not isinstance(configs,(list,tuple)):return False
    servers=[line.split()[1] for line in resolv.split('\n') if len(line.split())>=2 and line.split()[0]=='nameserver']
    if not servers or servers[0]!='127.0.0.1':return False
    return any(isinstance(text,str) and 'addn-hosts=/tmp/hosts' in [line.strip() for line in text.split('\n')] for text in configs)


# ---------------------------------------------------------------------------------------------------------------------------
# files (all ours: RAM except the cache)
# ---------------------------------------------------------------------------------------------------------------------------
def _wireguard(member):
    return isinstance(member,dict) and isinstance(member.get('id'),str) and isinstance(member.get('interface'),str) \
        and member['interface'].startswith('wgclient')


def _members(backend):
    try:pair=backend.carry_pair()
    except Exception:return {}  # noqa: BLE001
    if not isinstance(pair,(list,tuple)):return {}
    return {m['id']:m for m in pair if isinstance(m,dict) and isinstance(m.get('id'),str)}


def _dev(backend,member):
    try:dev=backend.tunnel_device(member)
    except Exception:dev=None  # noqa: BLE001
    return dev if valid_dev(dev) else member.get('interface')


def _profile(backend,member):
    """The profile's endpoint {'host','port','pub'} when the host is a NAME (a literal needs no seed); read-only. Lua: profile."""
    try:prof=backend.wg_profile(member)
    except Exception:return None  # noqa: BLE001
    if not isinstance(prof,dict) or not isinstance(prof.get('host'),str):return None
    host=prof['host'].lower();port=prof.get('port');pub=prof.get('pub')
    if not valid_host(host) or type(port) is not int or not 0<port<65536 or not valid_pub(pub):return None
    return {'host':host,'port':port,'pub':pub}


def _peer(backend,dev):
    if not valid_dev(dev):return None
    try:peer=backend.wg_peer(dev)
    except Exception:return None  # noqa: BLE001
    if not isinstance(peer,dict):return None
    ip=ipv4(peer.get('ip'));port=peer.get('port');shake=peer.get('handshake')
    if ip is None or type(port) is not int or type(shake) is not int or shake<0 or not valid_pub(peer.get('pub')):return None
    return {'pub':peer['pub'],'ip':ip,'port':port,'handshake':shake}


def _resolve(backend,host):
    try:answer=backend.resolve(host,WG_RESOLVE_SECONDS)
    except Exception:return None  # noqa: BLE001
    if not isinstance(answer,(list,tuple)):return None
    return [ip for ip in (ipv4(a) for a in answer) if ip is not None]


def _load():
    try:
        with open(WG_CACHE_PATH,'rb') as handle:raw=handle.read(WG_FILE_MAX+1)
        if len(raw)>WG_FILE_MAX:return {}  # a12-27: bounded read; an oversized file is no cache
        data=json.loads(raw.decode('utf-8'))
    except Exception:return {}  # noqa: BLE001
    entries=data.get('entries') if isinstance(data,dict) and data.get('v')==1 else None
    return {k:v for k,v in entries.items() if isinstance(k,str) and isinstance(v,dict)} if isinstance(entries,dict) else {}


def _save(entries):
    """Atomic write of our own cache (temp + fsync + rename + directory fsync); no entries -> no file. True when done. Lua: save."""
    tmp=WG_CACHE_PATH+'.tmp'
    folder=os.path.dirname(WG_CACHE_PATH) or '.'
    try:
        if not entries:
            try:os.remove(WG_CACHE_PATH)
            except FileNotFoundError:pass
            return True
        os.makedirs(folder,exist_ok=True)
        with open(tmp,'w') as handle:
            json.dump({'v':1,'entries':entries},handle,sort_keys=True,separators=(',',':'));handle.flush();os.fsync(handle.fileno())
        os.replace(tmp,WG_CACHE_PATH)
        try:
            fd=os.open(folder,os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)
        except OSError:pass
        return True
    except Exception:  # noqa: BLE001
        try:os.remove(tmp)
        except Exception:pass  # noqa: BLE001
        return False


def _state():
    try:
        with open(WG_SEED_STATE,'rb') as handle:raw=handle.read(WG_FILE_MAX+1)
        state=json.loads(raw.decode('utf-8')) if len(raw)<=WG_FILE_MAX else None
        return state if isinstance(state,dict) else {}
    except Exception:return {}  # noqa: BLE001


def _state_store(state):
    # a12-41 (Nano round 9, P3 wgseed-fixed-tmp): the hotplug's detached writer and the monitor's seed_tick write this state; a
    # per-process temporary name keeps one from truncating or renaming the other's half-written file (RAM). Lua: state_store
    tmp='%s.tmp.%d'%(WG_SEED_STATE,os.getpid())
    try:
        with open(tmp,'w') as handle:json.dump(state,handle,sort_keys=True,separators=(',',':'))
        os.replace(tmp,WG_SEED_STATE);return True
    except Exception:return False  # noqa: BLE001


def _claim(name):
    """One mkdir claim per boot (RAM). True only for the first caller. Lua: claim."""
    try:os.makedirs(WG_SEED_CLAIMS,exist_ok=True)
    except Exception:return False  # noqa: BLE001
    try:os.mkdir(os.path.join(WG_SEED_CLAIMS,name));return True
    except Exception:return False  # noqa: BLE001 -- exists or unwritable: not ours


def _reload(backend):
    try:backend.dns_reload()
    except Exception:pass  # noqa: BLE001


def _seed_clear(backend):
    """No seed left (dnsmasq re-reads only when one was removed). Lua: seed_clear."""
    try:os.remove(WG_SEED_HOSTS)
    except FileNotFoundError:return True
    except Exception:return False  # noqa: BLE001
    _reload(backend);return True


def _valid(entry,prof,interface,wall):
    """The cached IP when the entry matches this profile and has not expired, else None. Lua: valid."""
    if not isinstance(entry,dict) or not isinstance(prof,dict):return None
    ip=ipv4(entry.get('ip'));at=_num(entry.get('verified_at'));uses=_int(entry.get('uses'))
    if ip is None or ip!=entry.get('ip') or at is None or uses is None or not 0<=uses<WG_CACHE_MAX_USES:return None
    if any(entry.get(k)!=prof[k] for k in ('host','port','pub')) or entry.get('interface')!=interface:return None
    return ip if 0<=wall-at<=WG_CACHE_MAX_AGE else None


def _forget(key,ip):
    entries=_load()
    if isinstance(entries.get(key),dict) and entries[key].get('ip')==ip:
        entries.pop(key);_save(entries)


def _safe(key):
    return re.sub(r'[^A-Za-z0-9_.-]','_',key)[:64]


def _restart_once(backend,key,member,why):
    """The stock path, once per member and boot: the seed cleared again, then netifd restarts the interface. Lua: restart_once."""
    if not _claim('restart-'+_safe(key)):return False
    _seed_clear(backend)
    try:ok=backend.tunnel_restart(member) is True
    except Exception:ok=False  # noqa: BLE001
    _log('WG-SEED-RESTART: %s %s; netifd restart (stock resolution) %s at %.1f s'%(key,why,'done' if ok else 'FAILED',_now()))
    return ok


# ---------------------------------------------------------------------------------------------------------------------------
# entry points
# ---------------------------------------------------------------------------------------------------------------------------
def _why(entry,prof,interface,wall):
    """a12-33: why _valid gave no IP (the WG-SEED-KEPT-STOP-SKIP reasons): missing, uses, expired, profile, invalid. Lua: why."""
    if not isinstance(prof,dict):return 'profile'
    if not isinstance(entry,dict):return 'missing'
    uses=_int(entry.get('uses'))
    if uses is not None and uses>=WG_CACHE_MAX_USES:return 'uses'
    if ipv4(entry.get('ip')) is None or ipv4(entry.get('ip'))!=entry.get('ip') or _num(entry.get('verified_at')) is None or uses is None or uses<0:return 'invalid'
    if any(entry.get(k)!=prof[k] for k in ('host','port','pub')) or entry.get('interface')!=interface:return 'profile'
    return 'expired'


def seed_boot(backend,members,stop=False):
    """own_boot_start, before tunnel_start: seed the pair's WireGuard members that are not up. Short status, never raises. a12-31: stop=True (own_boot_start under Stop):
    the state says 'stop' (released like the normal seed, never kicked or restarted). a12-33: under Stop every outcome but SEEDED (and
    OFF: switched off, silent) leaves ONE log line WG-SEED-KEPT-STOP-SKIP: <status> [(<member> <reason>, ...)] (reasons: missing, uses,
    expired, profile, invalid, UP = netifd already reports the member up; a12-35 ALREADY: '<member> seeded <N> s held|released|gone').
    Lua: seed_boot."""
    skipped=[]
    status=_seed_boot(backend,members,stop,skipped)
    if stop and status not in ('SEEDED','OFF'):
        try:
            detail=' (%s)'%', '.join('%s %s'%row for row in skipped) if skipped else ''
            _log('WG-SEED-KEPT-STOP-SKIP: %s%s at %d s'%(status,detail,int(_now())))
        except Exception:pass  # noqa: BLE001 -- observation-grade
    return status


def _seed_boot(backend,members,stop,skipped):
    try:
        if WG_SEED_ENABLED is not True:return 'OFF'
        if not all(callable(getattr(backend,name,None)) for name in _NEEDS):return 'NONE'
        now=_now()
        if now>WG_SEED_WINDOW:return 'WINDOW'
        old=_state()
        # a12-27: a 'seeded' state is only real while its line exists (a kill between the state and the hosts write left a state alone)
        if old.get('seeded') and (os.path.exists(WG_SEED_HOSTS) or old.get('done') is True or old.get('wan_up_at') is not None):
            # a12-35 (plug a1233 43201: the seed line of 51 s was lost from the log ring, the bare ALREADY at 73 s read as a use count
            # problem): name this boot's seed - member, second, held (line there) / released (done) / gone (line missing, not released)
            gone='released' if old.get('done') is True else 'held' if os.path.exists(WG_SEED_HOSTS) else 'gone'
            at=_num(old.get('seeded_at'))
            for key in sorted(k for k in old['seeded'] if isinstance(k,str)):
                skipped.append((key[:64],'seeded %s %s'%('%d s'%int(at) if at is not None else '?',gone)))
            return 'ALREADY'
        # a12-27: the WAN being up is no reason to refuse: right after the WAN ifup the proto's resolution still fails (upstream DNS not
        # usable yet, 'Try again' until ~129 s on the router); the seed is HELD until the handshake (seed_tick / seed_wan_up)
        if stop and now>=GL_QUIET_FROM:return 'LATE'  # a12-43: GL's own start window - its rotation sees only the stock DNS
        if stop and _gl_switching():return 'SWITCHING'
        wan=backend.wan_up() is True
        if backend.seed_contract() is not True:return 'CONTRACT'
        entries=_load();wall=_wall();seeded={};hosts={}
        for member in members if isinstance(members,(list,tuple)) else []:
            if not _wireguard(member):continue
            if backend.tunnel_up(member) is True:
                skipped.append((member['id'],'UP'));continue
            key=member['id']
            prof=_profile(backend,member)
            ip=_valid(entries.get(key),prof,member['interface'],wall) if prof is not None else None
            if ip is None:
                skipped.append((key,_why(entries.get(key),prof,member['interface'],wall)));continue
            if hosts.get(prof['host'],ip)!=ip:return 'AMBIGUOUS'
            hosts[prof['host']]=ip
            seeded[key]=dict(prof,ip=ip,interface=member['interface'])
        if not seeded:return 'WG-SEED-NO-CACHE'
        for key in seeded:entries[key]=dict(entries[key],uses=entries[key]['uses']+1)  # the use is counted before it is used
        if not _save(entries):return 'WG-SEED-CACHE-WRITE'
        fresh={'seeded':seeded,'seeded_at':now}
        if stop:fresh['stop']=True
        if wan:fresh['wan_up_at']=now  # the hold starts now; the hotplug of this WAN ifup is long past
        if not _state_store(fresh):return 'WG-SEED-STATE-WRITE'
        if wan:_claim('wan')
        try:
            with open(WG_SEED_TMP,'w') as handle:handle.write(''.join('%s %s\n'%(ip,host) for host,ip in sorted(hosts.items())))
            os.replace(WG_SEED_TMP,WG_SEED_HOSTS)
        except Exception:  # noqa: BLE001
            _seed_clear(backend);_state_store({})
            return 'WG-SEED-HOSTS-WRITE'
        _reload(backend)
        for key in sorted(seeded):
            _log('%s: %s %s -> %s (use %d) at %d s'%('WG-SEED-KEPT-STOP' if stop else 'WG-SEED-SEEDED',key,seeded[key]['host'],seeded[key]['ip'],entries[key]['uses'],int(now)))
        if stop:
            have=_members(backend)
            for key in sorted(seeded):
                if key in have:_stop_rekick(backend,key,have[key])  # a12-41; a12-43: only the log line, never a restart
        return 'SEEDED'
    except Exception:return 'ERROR'  # noqa: BLE001


def _shaken(backend,member,grace):
    """a12-30: a handshake counts only once netifd reports the member up (the proto has consumed the seed) or the grace is over. Lua: shaken."""
    if grace:return 'HANDSHAKE'
    try:up=backend.tunnel_up(member) is True
    except Exception:up=False  # noqa: BLE001
    return 'HANDSHAKE' if up else 'WAIT'


def _proved(backend,key,member,seed):
    """a12-33 (plug P4 a1231: the cache stood at uses=3 from 10:22 on although Auto ran): the peer on the SEEDED address with the seeded key
    and port has a handshake, so that address serves this key; the use count of the matching cache entry goes back to 0. refresh cannot do
    it in a seeded boot: the peer stays on the cached address while the provider's DNS pool answers others (NordVPN rotates its answers),
    so 'the live endpoint in a fresh DNS answer' fails every try. The age limit (WG_CACHE_MAX_AGE from verified_at) is unchanged. True only
    when a count above 0 was written back to 0. Never raises. Lua: proved."""
    try:
        peer=_peer(backend,_dev(backend,member))
        if peer is None or peer['pub']!=seed.get('pub') or peer['port']!=seed.get('port') or peer['ip']!=seed.get('ip') or not peer['handshake']>0:
            return False
        entries=_load();entry=entries.get(key)
        if not isinstance(entry,dict) or any(entry.get(k)!=seed.get(k) for k in ('ip','host','port','pub','interface')):return False
        if _int(entry.get('uses'))==0:return False
        entries[key]=dict(entry,uses=0)
        return _save(entries)
    except Exception:return False  # noqa: BLE001


def _gl_switching():
    """a12-43: GL's tunnel-switch.sh runs or holds a lock (gl_nudge.switching; any doubt: True). Lua: gl_switching."""
    try:
        import gl_nudge
        return gl_nudge.switching() is not False
    except Exception:return True  # noqa: BLE001


def _stop_rekick(backend,key,member):
    """a12-41 (WG-SEED-STOP-REKICK, plug a1239 P4/P8) restarted the seeded member through netifd once per boot under Stop. a12-43 (plug -41
    P4 43497: that restart cut the setup our early stock reload had started 3 s before; GL then rotated all 4 profiles, 207 s without
    internet): NO restart any more - the early stock reload (PREP-STOCK-NETWORK-APPLIED) is the one boot action and GL finishes its own
    start. When the old condition holds (netifd says down, the WAN is up, no handshake, inside the hold after the WAN) ONE line per boot
    and member says so. -> 'LOGGED' | a skip reason ('UP','NOWAN','LATE','SHAKEN','CLAIMED'). Never raises. Lua: stop_rekick."""
    try:
        since=_num(_state().get('wan_up_at'))
        if _now()>WG_SEED_WINDOW or (since is None and _now()>WG_STOP_REKICK_LATEST) or (since is not None and _now()>since+WG_SEED_UP_HOLD):
            return 'LATE'
        if backend.tunnel_up(member) is True:return 'UP'
        if backend.wan_up() is not True:return 'NOWAN'
        peer=_peer(backend,_dev(backend,member))
        if peer is not None and peer['handshake']>0:return 'SHAKEN'
        if not _claim('rekick-'+_safe(key)):return 'CLAIMED'
        _log('WG-SEED-STOP-REKICK: %s not up and no handshake with the seed in place at %.1f s; no netifd restart (the early stock reload '
             'is the one boot action, GL finishes its own start)'%(key,_now()))
        return 'LOGGED'
    except Exception:return 'ERROR'  # noqa: BLE001


def _stop_pass(backend,member,grace):
    """a12-31: under Stop the held seed goes when netifd reports the member up ('UP') or WG_SEED_UP_HOLD s after the WAN
    ('RELEASED'), else 'WAIT'. a12-43: at once when GL's tunnel-switch runs ('SWITCHING': the rotation's other profiles share the seeded
    name). Nothing is kicked or restarted. Lua: stop_pass."""
    try:up=backend.tunnel_up(member) is True
    except Exception:up=False  # noqa: BLE001
    if up:return 'UP'
    if grace:return 'RELEASED'
    return 'SWITCHING' if _gl_switching() else 'WAIT'


def _member_pass(backend,key,member,seed,final,grace=True):
    """One seeded member while the seed is HELD (the WAN is up or comes). 'HANDSHAKE' / 'STOCK' (resolved: the peer is not on the
    seeded address any more), 'WAIT' (no handshake yet; the peer is kicked once, from its own live config), at the deadline (final)
    'NOSHAKE' or 'NONE' (no peer at all). The seed is NOT cleared here. Lua: member_pass."""
    dev=_dev(backend,member)
    peer=_peer(backend,dev)
    if peer is None:return 'NONE' if final else 'WAIT'
    if peer['pub']!=seed['pub'] or peer['port']!=seed['port'] or peer['ip']!=seed['ip']:return 'STOCK'
    if peer['handshake']>0:return _shaken(backend,member,grace)
    if _claim('kick-'+_safe(key)):
        try:kicked=backend.wg_kick(dev,seed['pub']) is True
        except Exception:kicked=False  # noqa: BLE001
        if not kicked:_log('WG-SEED-KICK-FAILED: %s handshake kick failed on %s'%(key,dev))
        peer=_peer(backend,dev)
        if peer is not None and peer['ip']==seed['ip'] and peer['handshake']>0:return _shaken(backend,member,grace)
    return 'NOSHAKE' if final else 'WAIT'


def _decide(backend,seeded,final,sleep):
    """a12-27: the HELD seed's one decision step. The seed stays until every seeded member has its handshake (or is no longer on
    the seeded address), or until the deadline (final): then the seed goes, a cached IP the real DNS answer excludes is forgotten and
    the interface restarts ONCE through netifd (the stock path). Returns the joined statuses ('WAIT' while undecided). Lua: decide."""
    members=_members(backend);results=[];state=_state();stopped=state.get('stop') is True
    since=_num(state.get('wan_up_at'))
    grace=since is None or _now()>=since+WG_SEED_UP_HOLD or _now()>WG_SEED_WINDOW  # a12-30
    for key in sorted(seeded):
        if key in members and isinstance(seeded[key],dict):
            if stopped:
                if not grace:_stop_rekick(backend,key,members[key])  # a12-41; a12-43: only the log line
                results.append((key,_stop_pass(backend,members[key],grace)))  # a12-31: Stop never kicks or restarts
            else:results.append((key,_member_pass(backend,key,members[key],seeded[key],final,grace)))
    if any(status=='WAIT' for _,status in results):return 'WAIT'
    if not _seed_clear(backend):_log('WG-SEED-CLEAR-FAILED: seed removal FAILED at %.1f s'%_now())
    out=[]
    if stopped:
        for key,status in results:
            # a12-33: UP with the handshake on the seeded address resets the use count; RELEASED (no proof) never does
            reset=status=='UP' and _proved(backend,key,members[key],seeded[key])
            _log('WG-SEED-KEPT-STOP: %s released (%s) at %.1f s%s'%(key,status,_now(),', uses reset' if reset else ''));out.append(status)
        state=_state();state['done']=True;_state_store(state)
        return ','.join(out) or 'NONE'
    if any(status=='NOSHAKE' for _,status in results):sleep(0.1)  # dnsmasq handles the SIGHUP before our own question
    for key,status in results:
        if status=='NOSHAKE':
            seed=seeded[key];answer=_resolve(backend,seed['host'])
            if answer and seed['ip'] not in answer:
                _forget(key,seed['ip'])
                _restart_once(backend,key,_members(backend)[key],'cached %s not in the DNS answer %s'%(seed['ip'],','.join(answer[:4])))
                status='WRONG'
            else:
                _restart_once(backend,key,_members(backend)[key],'no handshake %d s after the seed was held'%WG_SEED_HOLD)
                status='WG-SEED-NO-HANDSHAKE'
        reset=status=='HANDSHAKE' and key in members and _proved(backend,key,members[key],seeded[key])  # a12-33
        _log('WG-SEED-RESULT: %s %s at %.1f s%s'%(key,status,_now(),', uses reset' if reset else ''))
        out.append(status)
    state=_state();state['done']=True;_state_store(state)
    return ','.join(out) or 'NONE'


def _sleeper(backend):
    sleep=getattr(backend,'sleep',None)
    return sleep if callable(sleep) else time.sleep


def seed_wan_up(backend,wait=True):
    """A WAN interface is up (hotplug, own process: wait=True; seed_tick: wait=False). Once per boot. a12-27: the seed is NOT removed
    here (right after the WAN ifup the proto's resolutions still fail, the upstream DNS is not usable yet: 'Try again' until ~129 s
    on the router); the hold starts, a peer on the cached IP without a handshake is kicked, the seed goes with the handshake or after
    WG_SEED_HOLD s. Never raises. Lua: seed_wan_up."""
    try:
        if WG_SEED_ENABLED is not True:return 'OFF'
        state=_state();seeded=state.get('seeded')
        if not isinstance(seeded,dict) or not seeded:return 'NONE'  # not ours: a leftover line goes by seed_tick after the window
        if state.get('done') is True:return 'DONE'
        if not _claim('wan'):return 'CLAIMED'
        since=_now()
        state['wan_up_at']=since;_state_store(state)
        sleep=_sleeper(backend)
        status=_decide(backend,seeded,False,sleep)
        if not wait or status!='WAIT':return status
        while _now()<since+WG_SEED_HOLD:
            sleep(0.2)
            status=_decide(backend,seeded,False,sleep)
            if status!='WAIT':return status
        # a12-34: under Stop (the kept boot seed, KEPT-STOP) the hotplug's own process waits for netifd's UP or the
        # bounded hold (WG_SEED_UP_HOLD s after the WAN) in 1 s steps: the release never depends on the supervisor's tick alone
        while _state().get('stop') is True and _now()<since+WG_SEED_UP_HOLD+1:
            sleep(1.0)
            status=_decide(backend,seeded,False,sleep)
            if status!='WAIT':return status
        return _decide(backend,seeded,True,sleep)
    except Exception:return 'ERROR'  # noqa: BLE001


def seed_tick(backend):
    """The supervisor's backstop (pair_own.wg_side), non-blocking: a missed WAN-up hotplug, the handshake, the hold deadline, the
    window end. Never raises. Lua: seed_tick."""
    try:
        if WG_SEED_ENABLED is not True:return 'OFF'
        state=_state();seeded=state.get('seeded');now=_now()
        if not isinstance(seeded,dict) or not seeded:
            if now>WG_SEED_WINDOW and os.path.exists(WG_SEED_HOSTS):_seed_clear(backend)
            return 'NONE'
        if state.get('done') is True:return 'DONE'
        since=_num(state.get('wan_up_at'))
        if since is None:
            try:up=backend.wan_up() is True
            except Exception:up=False  # noqa: BLE001
            if up:
                status=seed_wan_up(backend,False)
                if status=='CLAIMED':
                    # the hotplug's process holds the claim; the deadline below then also counts from now (it may have died)
                    state=_state()
                    if _num(state.get('wan_up_at')) is None:state['wan_up_at']=now;_state_store(state)
                return status
            if now>WG_SEED_WINDOW:
                _seed_clear(backend);state['done']=True;_state_store(state)
                return 'WINDOW'
            return 'WAIT'
        final=now>=since+WG_SEED_HOLD+1 or now>WG_SEED_WINDOW  # the hotplug's process normally decides first
        return _decide(backend,seeded,final,_sleeper(backend))
    except Exception:return 'ERROR'  # noqa: BLE001


def refresh(backend,allowed=None):
    """The cache from a verified resolution only (allowed: the Auto gate, asked only before acting). At most WG_REFRESH_TRIES tries
    WG_REFRESH_EVERY s apart per WG_CACHE_REWRITE s of uptime, after WG_REFRESH_AFTER s. Never raises. Lua: refresh."""
    try:
        if WG_SEED_ENABLED is not True:return 'OFF'
        if not all(callable(getattr(backend,n,None)) for n in _LEARN):return 'NONE'
        now=_now()
        if now<WG_REFRESH_AFTER:return 'EARLY'
        if os.path.exists(WG_SEED_HOSTS):return 'SEED'  # an answer could be our own seed
        state=_state()
        period=int(now//WG_CACHE_REWRITE)
        if state.get('refresh_period')!=period:
            state.update(refresh_period=period,refresh_tries=0,refreshed=False);state.pop('refresh_at',None)
        if state.get('refreshed') is True:return 'DONE'
        tries=_int(state.get('refresh_tries')) or 0
        last=_num(state.get('refresh_at'))
        if tries>=WG_REFRESH_TRIES or (last is not None and 0<=now-last<WG_REFRESH_EVERY):return 'SKIP'
        if allowed is not None and allowed() is not True:return 'GATE'
        state.update(refresh_tries=tries+1,refresh_at=now);_state_store(state)
        entries=_load();wall=_wall();written=[];result='NONE';members=_members(backend)
        for key in sorted(members):
            member=members[key]
            if not _wireguard(member) or backend.tunnel_up(member) is not True:continue
            prof=_profile(backend,member)
            peer=_peer(backend,_dev(backend,member)) if prof is not None else None
            if peer is None or peer['pub']!=prof['pub'] or peer['port']!=prof['port']:continue
            if peer['handshake']<=0 or abs(wall-peer['handshake'])>WG_HANDSHAKE_FRESH:continue
            answer=_resolve(backend,prof['host'])
            if not answer or peer['ip'] not in answer:continue
            row={'interface':member['interface'],'host':prof['host'],'port':prof['port'],'pub':prof['pub'],'ip':peer['ip'],'uses':0}
            old=entries.get(key);at=_num(old.get('verified_at')) if isinstance(old,dict) else None
            if isinstance(old,dict) and all(old.get(k)==v for k,v in row.items()) and at is not None and 0<=wall-at<WG_CACHE_REWRITE:
                result='FRESH';continue
            row['verified_at']=int(wall);entries[key]=row;written.append(key)
        if written:
            if not _save(entries):return 'WG-SEED-CACHE-WRITE'
            for key in written:
                _log('WG-SEED-CACHE: %s %s -> %s verified (DNS answer + handshake) at %d s'%(key,entries[key]['host'],entries[key]['ip'],int(now)))
            result='REFRESHED'
        if result!='NONE':
            state=_state();state['refreshed']=True;_state_store(state)
        return result
    except Exception:return 'ERROR'  # noqa: BLE001


def present(owner=False):
    """Anything of ours exists (seed, state, cache, claims; owner=True: not the cache, Stop keeps it). Read-only. Lua: present."""
    return any(os.path.exists(path) for path in ((WG_SEED_HOSTS,WG_SEED_STATE,WG_SEED_CLAIMS)+(() if owner else (WG_CACHE_PATH,))))


def stop(backend,owner=False):
    """Stop / Auto off: a seeded peer still on the cached IP without a handshake goes back to the stock path (netifd restart once),
    then the seed (RAM), the state, the claims and the cache (ours) go. Never raises. Lua: stop.
    a12-31 owner=True (the owner's Stop / Auto not wanted, pair_own.wg_side): the verified cache STAYS on flash (the next boot under Stop
    seeds from it), and a seed still held inside the boot window STAYS until its normal release (netifd up, at most WG_SEED_UP_HOLD s
    after the WAN: 'HELD', state 'stop': no kick, no restart); any later Stop removes it as before."""
    try:
        if WG_SEED_ENABLED is not True:return 'OFF'
        if owner:
            state=_state();held=state.get('seeded')
            if isinstance(held,dict) and held and state.get('done') is not True and _now()<=WG_SEED_WINDOW and os.path.exists(WG_SEED_HOSTS):
                if state.get('stop') is not True:
                    state['stop']=True;_state_store(state);_log('WG-SEED-KEPT-STOP: Stop in the boot window, seed held until netifd up at %.1f s'%_now())
                return 'HELD'
        ok=_seed_clear(backend)
        st=_state();seeded=st.get('seeded')
        if isinstance(seeded,dict) and seeded and not (owner and st.get('stop') is True):
            members=_members(backend)
            for key in sorted(seeded):
                seed=seeded[key];member=members.get(key)
                if member is None or not isinstance(seed,dict):continue
                peer=_peer(backend,_dev(backend,member))
                if peer is not None and peer['ip']==seed.get('ip') and peer['pub']==seed.get('pub') and peer['handshake']==0:
                    _restart_once(backend,key,member,'Stop with the seeded endpoint and no handshake')
        for path in (()if owner else(WG_CACHE_PATH,WG_CACHE_PATH+'.tmp'))+(WG_SEED_STATE,WG_SEED_STATE+'.tmp','%s.tmp.%d'%(WG_SEED_STATE,os.getpid()),WG_SEED_TMP):
            try:os.remove(path)
            except FileNotFoundError:pass
            except Exception:ok=False  # noqa: BLE001
        try:names=os.listdir(WG_SEED_CLAIMS)
        except FileNotFoundError:names=[]
        except Exception:names=[];ok=False  # noqa: BLE001
        for name in names:
            try:os.rmdir(os.path.join(WG_SEED_CLAIMS,name))
            except Exception:ok=False  # noqa: BLE001
        try:os.rmdir(WG_SEED_CLAIMS)
        except FileNotFoundError:pass
        except Exception:ok=False  # noqa: BLE001
        _log('WG-SEED-REMOVED: seed, state%s removed (%s)'%('' if owner else ' and cache','Stop' if ok else 'Stop, partly'))
        return 'STOPPED' if ok else 'WG-SEED-STOP-PARTIAL'
    except Exception:return 'ERROR'  # noqa: BLE001
