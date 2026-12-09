"""HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE

a12-11 OWN early carry: the volatile kernel pieces that carry the LAN by ONE pair tunnel before GL's route policy exists.
Lua twin: lua/own_carry.lua (byte parity of payload / gl_table / own_tables / gl_ready / chain_present on the shared test cases).
  ip -4 rule prio 5000 'iif br-lan lookup 5100'; table 5100 = 'default dev <tunnel>' + 'blackhole default metric 65535'
  (a12-20: never a GL table - GL's rtp2.sh flushes and rebuilds those under the carry; the blackhole keeps the LAN fail-closed
  when the kernel drops 'default dev <tunnel>' at a tunnel restart, never main/WAN)
  filter HOMENSAI_CARRY_FWD at the top of FORWARD, nat HOMENSAI_CARRY_NAT at the top of POSTROUTING, no '!fw3' comment.
Never a route via the WAN, nothing for IPv6, nothing on flash."""
import os
import re
import stat
import subprocess

import capabilities
import lab_switch
import takeover_journal

LAN='br-lan'
PRIO='5000'
TABLE='5100'
FWD='HOMENSAI_CARRY_FWD'
NAT='HOMENSAI_CARRY_NAT'
# a12-15 A3 (plug 12.11.2026 alpha12-14 P1: the LAN had HTTPS by IP at 82 s, but the router's DNS answered only ~36 s later): while the
# own carry is on, LAN DNS (udp/tcp 53) goes to a public resolver THROUGH the carried tunnel (our rule 5000 + MASQUERADE -o dev)
DNS='HOMENSAI_CARRY_DNS'
DNS_SERVER='1.1.1.1'
RULES_FILE='own-carry.rules'
# a12-20 (plug 12.11.2026 alpha12-18 P1 19:33: the carry looked up GL's wgclient1 table while rtp2.sh rebuilt it): our table only,
# with a fail-closed default
BLACKHOLE_METRIC='65535'
# a12-20: the end-to-end proof of GL's LAN path before the SESSION-GL release (ready): a route for GL's mark out of the tunnel and
# the router's LAN resolver answering. The DNS question is bounded (DNS_PROOF_SECONDS) so it never holds the carry lock long.
PROOF_DST='1.1.1.1'
PROOF_NAME='one.one.one.one'
DNS_PROOF_SECONDS=3
DNS_POLL_PROOF_SECONDS=1  # a12-41 (Nano round 10 G2): one polled ask of the router resolver inside the carry lock (pair_own._await_gl)
# a12-26 A (plug alpha12-23/-24, 84 boots: LAN DNS lost 18.8 % of the queries on the WireGuard carrier (35-38 % in the evening), 1.2 %
# on OpenVPN, HTTPS through the same tunnel 0 %: one UDP question to 1.1.1.1, no cache, no retry): while the carry is on, LAN DNS goes
# to OUR small caching dnsmasq (RAM only: conf + pid under the runtime directory) listening on the LAN address, port DNS_PORT, whose
# upstreams are bound to the tunnel devices ('server=IP@dev', SO_BINDTODEVICE as dns_dual: never the WAN). The carry's filter chain
# HOMENSAI_CARRY_IN accepts the redirected port from br-lan. Started before the redirect points to it, restarted when its
# configuration changes (the carrier moves, the other tunnel comes or goes, a device is re-created: its ifindex is in the file),
# stopped after the redirect is removed. Fail-safe: no LAN address, no carrier ifindex or a failed start -> the redirect to
# DNS_SERVER:53 as before and one line OWN-CARRY-DNS-CACHE-FAILED per configuration (not retried by this process until it changes).
# Lua: own_carry.IN / DNS_PORT / DNS_CACHE_* / dns_conf / cache_pid / cache_stop / cache_ensure
IN='HOMENSAI_CARRY_IN'
# a12-48 (H4, stand switch lab.dns_cache_port, read when the module loads: from the next service start / boot): default '5354'
DNS_PORT=lab_switch.text(lab_switch.get('dns_cache_port'))
# a12-48 (H4, stand switch lab.dns_cache_bin): 'dnsmasq' (default: `exec dnsmasq`, as before), 'link' (a symlink DNS_CACHE_BIN beside the
# servers-file to the system dnsmasq: process name hv-dnscache, /proc/<pid>/exe still dnsmasq) or 'copy' (a copy of the binary there:
# name and exe hv-dnscache). Read when the module loads. A failed link/copy = a failed start (OWN-CARRY-DNS-CACHE-FAILED, the fallback).
DNS_CACHE_BIN='hv-dnscache'
DNS_CACHE_MODE=lab_switch.get('dns_cache_bin')
DNS_CACHE_CONF='carry-dns.conf'
DNS_CACHE_SERVERS='carry-dns.servers'  # a12-41 (d): the other tunnels' upstreams, re-read by SIGHUP (dnsmasq --servers-file)
# a12-45 (router 17.11.2026 a1241/a1243 logread: 'dnsmasq[...]: cannot read /var/run/homensai-vpn/carry-dns.servers: Permission denied'):
# dnsmasq reads the conf as root but drops root before it reads the servers-file (at the start and at every SIGHUP), and the runtime
# directory is 0700 root, so the other tunnels were NEVER in the cache (all-servers had the carrier only; the a12-41 SIGHUP path added
# nothing). The servers-file lives in its own directory beside the runtime one (DNS_DIR_SUFFIX, 0755, never a symlink, ours) and is
# written 0644 whatever the umask: it holds only 'server=IP@dev' lines and comments, nothing secret. Conf and pid stay in the runtime
# directory (read / written while dnsmasq is still root). A directory of an older install with another mode is put right at the next
# write; a servers-file left in the runtime directory by an older version goes with the cache (cache_stop). Lua: own_carry.dns_dir
DNS_DIR_SUFFIX='-dns'
DNS_DIR_MODE=0o755
DNS_SERVERS_MODE=0o644
DNS_CACHE_PID='carry-dns.pid'
DNS_CACHE_SIZE='1000'
DNS_CACHE_UPSTREAMS=('1.1.1.1','9.9.9.9')
DNS_CACHE_OTHER='1.1.1.1'
DNS_CACHE_FAILED='OWN-CARRY-DNS-CACHE-FAILED'
DNS_CACHE_WAIT=10  # x 0.1 s for the instance to appear or to exit
DNS_PROBE_NAME='homensai-carry-probe.test'  # a12-27: answered by the cache itself (address=), no upstream needed
# a12-33 (plug P3 a1228..a1232: LAN DNS dead 28-37 s from GL's dnsmasq restart to the carry's removal; p3-snapshots a1231: the DNAT and
# the HOMENSAI_CARRY_IN accept counters grow together, so the questions DO reach our cache): one counting rule for the cache's answers
# to the LAN (filter OUTPUT, udp sport DNS_PORT out of br-lan, before the reverse NAT). Questions counted by the DNAT rule while the
# answers stand still = a stalled cache (OWN-CARRY-DNS-STALL). Lua: own_carry.OUT
OUT='HOMENSAI_CARRY_OUT'
# a12-33: GL's dnsmasq instances (their pid files); a start after the carry was placed = GL restarted its resolver
GL_DNSMASQ_RUN='/var/run/dnsmasq'
CLK_TCK=100
RUNTIME='/var/run/homensai-vpn'
PROC='/proc'
SYS_NET='/sys/class/net'
cache_memo=None  # the configuration whose start failed in this process (not retried until it changes)
# a12-49 (plug -45 one-of-each 17.11.2026, science observer + LAN probes: a 3-6 s LAN DNS gap in every Auto boot, 2-4 s BEFORE GL's
# dnsmasq SIGTERM, while our DNAT, HOMENSAI_CARRY_IN and HOMENSAI_CARRY_OUT counters all kept growing - the cache answered every
# question, the LAN accepted none; private/DNS-GAP-ROOT-CAUSE-20261117.ru.md): when GL builds the DNS policy of a VPN instance, its kernel
# module dns_mark marks every LAN DNS question and raw PREROUTING 'pre_dns_deal_conn_zone' puts a marked question into conntrack zone
# 4096 (0x1000) / 40960 (0xa000); raw OUTPUT 'out_dns_deal_conn_zone' puts only the answers of GL's own instances (sport 2153/4153) into
# that zone. The answer of our cache (sport DNS_PORT) or of DNS_SERVER (through the carrier) stays in zone 0, misses the question's
# entry and leaves WITHOUT the reverse NAT (from :DNS_PORT, not :53): every client drops it. While our DNS divert is in force, LAN udp
# DNS questions are pinned to zone 0 by the FIRST raw PREROUTING rule (xt_CT: the first CT template of a packet wins, GL's later
# 'CT --zone' does nothing), so question and answer meet again. Placed with the divert, removed with it (dns_release / remove).
# A refused raw write is one OWN-CARRY-IPTABLES line per reason and process; the carry itself goes on as before (fail-open = -47).
CTZ='HOMENSAI_CARRY_CTZ'
zone_memo=None  # the reason of the last refused raw write in this process (one log line per reason)
_DEV=re.compile(r'[A-Za-z0-9_.\-]+')
_IPV4=re.compile(r'([0-9]+)\.([0-9]+)\.([0-9]+)\.([0-9]+)')
_INET=re.compile(r' inet ([0-9]+)\.([0-9]+)\.([0-9]+)\.([0-9]+)/')
_OWN=re.compile(r'5000:\s+from all iif br-lan lookup (\S+)')
_TABLE=re.compile(r' table ([0-9]+)')
_LAN_DEST=re.compile(r' -j (zone_[A-Za-z0-9_]+_dest_ACCEPT)$')
_POST_JUMP=re.compile(r' -j (zone_[A-Za-z0-9_]+_postrouting)$')


def valid_dev(dev):
    return isinstance(dev,str) and 1<=len(dev)<=15 and _DEV.fullmatch(dev) is not None and dev!=LAN


def _lines(text):
    if not isinstance(text,str):return []
    return [line.rstrip() for line in text.split('\n') if line]


def gl_table(routes,dev):
    """The GL table holding 'default ... dev <dev>' (never main/local, never our 5100), or None. Lua: own_carry.gl_table."""
    if not valid_dev(dev):return None
    for line in _lines(routes):
        if line.startswith('default ') and (' dev %s '%dev) in ' '+line+' ':
            match=_TABLE.search(line)
            if match and match.group(1)!=TABLE and 1<=int(match.group(1))<=32765:return match.group(1)
    return None


def own_tables(rules):
    return [m.group(1) for m in (_OWN.fullmatch(line) for line in _lines(rules)) if m]


def chain_present(text,chain):
    return any(line.startswith(':%s '%chain) for line in _lines(text))


def _jumped(text,hook,chain):
    want='-A %s -j %s'%(hook,chain)
    return any(line==want for line in _lines(text))


def _first(text,hook,chain):
    """a12-30: our jump is the FIRST rule of the hook ('-A hook -j chain' ahead of every other '-A hook' line). Lua: first."""
    head='-A %s '%hook
    for line in _lines(text):
        if line.startswith(head):return line=='-A %s -j %s'%(hook,chain)
    return False


def _head(text,hook):
    """a12-30: the first rule of the hook, for the log (printable, at most 160 characters), or '-'. Lua: head."""
    head='-A %s '%hook
    for line in _lines(text):
        if line.startswith(head):return re.sub(r'[^ -~]','?',line)[:160]
    return '-'


def _dns_target(cache_lan):
    """a12-26 A: our running DNS cache (cache_lan:DNS_PORT) or DNS_SERVER:53 as before. Lua: dns_target."""
    return '%s:%s'%(cache_lan,DNS_PORT) if cache_lan is not None else DNS_SERVER+':53'


def payload(dev,filter_text,nat_text,cache_lan=None,dns=True,others=None):
    """ONE iptables-restore --noflush input (filter + nat). a12-26 A: cache_lan (the LAN address of our running DNS cache) -> the DNS
    redirect goes to cache_lan:DNS_PORT and HOMENSAI_CARRY_IN accepts that port from br-lan; None -> byte-identical to before.
    a12-33: with the cache also HOMENSAI_CARRY_OUT (the answer counter, filter OUTPUT); dns=False (LAN DNS handed to the router's resolver,
    dns_release) -> no DNS piece at all (the DNS, IN and OUT chains are left as they are). Lua: own_carry.payload."""
    out=['*filter',':%s - [0:0]'%FWD,'-F '+FWD,
         '-A %s -i %s -o %s -j ACCEPT'%(FWD,LAN,dev),
         '-A %s -i %s -o %s -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT'%(FWD,dev,LAN)]
    if not _jumped(filter_text,'FORWARD',FWD):out.append('-I FORWARD 1 -j '+FWD)
    if cache_lan is not None and dns:
        out+=[':%s - [0:0]'%IN,'-F '+IN]+['-A %s -i %s -p %s --dport %s -j ACCEPT'%(IN,LAN,proto,DNS_PORT) for proto in ('udp','tcp')]
        if not _jumped(filter_text,'INPUT',IN):out.append('-I INPUT 1 -j '+IN)
        out+=[':%s - [0:0]'%OUT,'-F '+OUT,'-A %s -o %s -p udp -m udp --sport %s -j RETURN'%(OUT,LAN,DNS_PORT)]
        # a12-41 (a): the cache's upstream questions (router-originated, bound to a tunnel device) are accepted at the head of filter
        # OUTPUT, so a rule GL puts or flushes there while it re-marks (plug a1239: EPERM 'failed to send packet' from -4 s) cannot drop them
        out+=['-A %s -o %s -p %s -m %s --dport 53 -j ACCEPT'%(OUT,d,proto,proto) for d in exempt_devs(dev,others) for proto in ('udp','tcp')]
        if not _jumped(filter_text,'OUTPUT',OUT):out.append('-I OUTPUT 1 -j '+OUT)
        # a12-41 (Nano round 10 G1): a rule GL put ahead of our jump would defeat the exemption silently: whenever the chain is written
        # anyway the jump goes back to the top in the same transaction (as the DNS redirect, a12-30). a12-45: intact() asks for it too.
        elif not _first(filter_text,'OUTPUT',OUT):out+=['-D OUTPUT -j '+OUT,'-I OUTPUT 1 -j '+OUT]
    out+=['COMMIT','*nat',':%s - [0:0]'%NAT,'-F '+NAT,'-A %s -o %s -j MASQUERADE'%(NAT,dev)]
    if not _jumped(nat_text,'POSTROUTING',NAT):out.append('-I POSTROUTING 1 -j '+NAT)
    if not dns:
        out.append('COMMIT')
        return '\n'.join(out)+'\n'
    out+=[':%s - [0:0]'%DNS,'-F '+DNS]+['-A %s -i %s -p %s --dport 53 -j DNAT --to-destination %s'%(DNS,LAN,proto,_dns_target(cache_lan)) for proto in ('udp','tcp')]
    if not _jumped(nat_text,'PREROUTING',DNS):out.append('-I PREROUTING 1 -j '+DNS)
    elif not _first(nat_text,'PREROUTING',DNS):out+=['-D PREROUTING -j '+DNS,'-I PREROUTING 1 -j '+DNS]  # a12-30: back to the top, atomically
    out.append('COMMIT')
    return '\n'.join(out)+'\n'


def zone_rule():
    """a12-49: our raw PREROUTING rule: LAN udp DNS questions in conntrack zone 0. Lua: own_carry.zone_rule."""
    return '-A %s -i %s -p udp -m udp --dport 53 -j CT --zone 0'%(CTZ,LAN)


def zone_payload(raw_text):
    """a12-49: ONE iptables-restore --noflush input for the raw table: our chain refilled, its jump the FIRST rule of raw PREROUTING
    (put back to the top in the same transaction when a rule got ahead of it). Lua: own_carry.zone_payload."""
    out=['*raw',':%s - [0:0]'%CTZ,'-F '+CTZ,zone_rule()]
    if not _jumped(raw_text,'PREROUTING',CTZ):out.append('-I PREROUTING 1 -j '+CTZ)
    elif not _first(raw_text,'PREROUTING',CTZ):out+=['-D PREROUTING -j '+CTZ,'-I PREROUTING 1 -j '+CTZ]
    out.append('COMMIT')
    return '\n'.join(out)+'\n'


def _zone_line(line):
    """iptables-save prints zone 0 as a bare '-j CT' ('--zone 0' is accepted too); any other CT option is not ours."""
    if not line.startswith('-A %s '%CTZ):return False
    text=line+' '
    if not all(needle in text for needle in (' -i %s '%LAN,' -p udp ',' --dport 53 ',' -j CT ')):return False
    return text.split(' -j CT ',1)[1].split() in ([],['--zone','0'])


def zone_placed(raw_text):
    """a12-49: our zone-0 rule is in force: the jump is the FIRST rule of raw PREROUTING and the rule is in our chain. Read-only.
    Lua: own_carry.zone_placed."""
    return _first(raw_text,'PREROUTING',CTZ) and any(_zone_line(line) for line in _lines(raw_text))


def _zone_refused(x,why,dev):
    global zone_memo
    if zone_memo!=why:
        x(['logger','-t','homensai-vpn','OWN-CARRY-IPTABLES: raw DNS zone piece not placed (%s) on %s; LAN DNS of the carry as before'%(why,dev)])
    zone_memo=why
    return False


def zone_ensure(x,runtime,dev):
    """a12-49: our zone-0 rule is in force (read first: nothing is written when it is). A repair (our chain existed) logs
    'OWN-CARRY-REWRITTEN: OWN-DNS-ZONE on <dev>'. True when placed. Never raises. Lua: own_carry.zone_ensure."""
    global zone_memo
    try:
        rc,raw_text=x(['iptables-save','-t','raw'])
        if rc!=0:return _zone_refused(x,'read',dev)
        raw_text=raw_text or ''
        if zone_placed(raw_text):return True
        repair=chain_present(raw_text,CTZ)
        path=os.path.join(str(runtime or '/tmp'),RULES_FILE+'.raw')
        try:
            with open(path,'w') as stream:stream.write(zone_payload(raw_text))
        except OSError:return _zone_refused(x,'write',dev)
        try:rc=x(['iptables-restore','-w','--noflush',path])[0]
        finally:
            try:os.unlink(path)
            except OSError:pass
        if rc!=0:return _zone_refused(x,'iptables-restore rc %s'%rc,dev)
        rc,raw_text=x(['iptables-save','-t','raw'])
        if rc!=0 or not zone_placed(raw_text or ''):return _zone_refused(x,'unverified',dev)
        zone_memo=None
        if repair:x(['logger','-t','homensai-vpn','OWN-CARRY-REWRITTEN: OWN-DNS-ZONE on %s'%dev])
        return True
    except Exception:return False  # noqa: BLE001


def _unpin_undiverted(x,dns):
    """a12-49 (Nano review of -49, D1): a failed install leaves no pin without the divert - with our DNS jump gone, the zone-0 pin
    would split GL's own REDIRECT from its zoned answers (the a12-49 fault the other way round). Never raises. Lua: unpin_undiverted."""
    if not dns:return
    try:
        rc,nat_text=x(['iptables-save','-t','nat'])
        if rc!=0 or not _jumped(nat_text or '','PREROUTING',DNS):zone_clear(x)
    except Exception:pass  # noqa: BLE001


def zone_clear(x):
    """a12-49: our raw jump and chain go (LAN DNS questions in GL's zones again). Never raises. Lua: own_carry.zone_clear."""
    try:
        for _ in range(4):
            if x(['iptables','-w','5','-t','raw','-D','PREROUTING','-j',CTZ])[0]!=0:break
        x(['iptables','-w','5','-t','raw','-F',CTZ])
        x(['iptables','-w','5','-t','raw','-X',CTZ])
    except Exception:pass  # noqa: BLE001


def dns_placed(nat_text,cache_lan=None):
    """a12-46: our LAN DNS divert is in force: the jump is the FIRST rule of nat PREROUTING and both rules point to the target. Lua:
    own_carry.dns_placed."""
    if not _jumped(nat_text,'PREROUTING',DNS) or not _first(nat_text,'PREROUTING',DNS):return False
    n=_lines(nat_text)
    return all(_has(n,DNS,[' -i %s '%LAN,' -p %s '%proto,' --dport 53 ',' --to-destination %s '%_dns_target(cache_lan)]) for proto in ('udp','tcp'))


# a12-46 (router -45, 11 of 11 takeover cycles, 100 ms probe: the LAN DNS gap of 3-8 s was exactly GL's dnsmasq downtime although our
# cache was up the whole time): NAT is decided on the FIRST packet of a conntrack entry only. A LAN client that keeps its source port
# (the probe, many resolvers) keeps the entry it made before our divert existed (GL's dns_dispatcher: REDIRECT to the router's dnsmasq)
# as long as it keeps asking, so our first-position DNAT never applied to it and its DNS followed GL's dnsmasq restart. Whenever our
# divert is placed, re-pointed or removed, the UDP DNS entries (port 53, any address) are deleted: the next question makes a
# new entry through the rules in force (UDP, no connection is broken). Lua: own_carry.dns_flows_reset
def dns_flows_reset(x,lan=None):
    """-> True when conntrack ran (0: entries deleted, 1: none). Never raises. a12-46 (Nano review of -46, X6): our DNAT takes LAN DNS
    to ANY address, so every UDP entry to port 53 goes (GL's own clean_conntrack step: conntrack -D -p udp --dport 53), not only the
    entries to the router's LAN address; lan is kept for the callers and not needed."""
    return x(['conntrack','-D','-f','ipv4','-p','udp','--orig-port-dst','53'])[0] in (0,1)


def exempt_devs(dev,others):
    """a12-41 (a): the carrier first, then the other tunnels (valid, distinct) whose DNS questions the cache's chain accepts. Lua: own_carry.exempt_devs."""
    out=[dev]
    for other in others if isinstance(others,(list,tuple)) else []:
        if valid_dev(other) and other not in out:out.append(other)
    return out


def gl_ready(filter_text,nat_text,rules,routes,dev):
    """(True,None) when GL's own path for dev is complete, else (False,code). Lua: own_carry.gl_ready."""
    if not valid_dev(dev):return False,'GL-DEVICE'
    table=gl_table(routes,dev)
    if table is None:return False,'GL-TABLE'
    if not any(' fwmark ' in line and (' lookup %s '%table) in line+' ' for line in _lines(rules)):return False,'GL-RULE'
    filter_lines=_lines(filter_text);zones=set()
    for line in filter_lines:
        if line.startswith('-A zone_lan_forward '):
            match=_LAN_DEST.search(line)
            if match:zones.add(match.group(1))
    if not any(line.startswith('-A %s -o %s '%(zone,dev)) and line.endswith(' -j ACCEPT') for line in filter_lines for zone in zones):return False,'GL-FORWARD'
    nat_lines=_lines(nat_text);posts=set()
    for line in nat_lines:
        if line.startswith('-A POSTROUTING -o %s '%dev):
            match=_POST_JUMP.search(line)
            if match:posts.add(match.group(1))
    if not any(line.startswith('-A %s '%zone) and line.endswith(' -j MASQUERADE') for line in nat_lines for zone in posts):return False,'GL-MASQ'
    return True,None


def _has(lines,chain,needles):
    head='-A %s '%chain
    return any(line.startswith(head) and all(needle in line+' ' for needle in needles) for line in lines)


def _routes_dev(table_routes,dev):
    return any(line.startswith('default ') and (' dev %s '%dev) in ' '+line+' ' for line in _lines(table_routes))


def intact(dev,filter_text,nat_text,rules,table_routes,cache_lan=None,dns=True,others=None):
    """a12-20: (True,None) when every own piece for dev is in place (rule 5000 -> 5100 only, 'default dev <dev>' and the blackhole
    default in 5100, both FORWARD rules, the MASQUERADE, the DNS redirect and their jumps), else (False,the first missing piece).
    a12-26 A: cache_lan given -> the redirect must go to cache_lan:DNS_PORT and HOMENSAI_CARRY_IN must accept that port
    (OWN-DNS-CACHE) and HOMENSAI_CARRY_OUT must count its answers (a12-33). dns=False (handed to the router's resolver): no DNS piece
    is asked for. Read-only. Lua: own_carry.intact."""
    if not valid_dev(dev):return False,'OWN-DEVICE'
    tables=own_tables(rules)
    if not tables or any(table!=TABLE for table in tables):return False,'OWN-RULE'
    if not _routes_dev(table_routes,dev):return False,'OWN-ROUTE'
    if not any(line.startswith('blackhole default') for line in _lines(table_routes)):return False,'OWN-BLACKHOLE'
    f=_lines(filter_text)
    if (not _jumped(filter_text,'FORWARD',FWD) or not _has(f,FWD,[' -i %s '%LAN,' -o %s '%dev,' -j ACCEPT '])
            or not _has(f,FWD,[' -i %s '%dev,' -o %s '%LAN,' RELATED,ESTABLISHED ',' -j ACCEPT '])):return False,'OWN-FORWARD'
    n=_lines(nat_text)
    if not _jumped(nat_text,'POSTROUTING',NAT) or not _has(n,NAT,[' -o %s '%dev,' -j MASQUERADE ']):return False,'OWN-NAT'
    if not dns:return True,None
    if not _jumped(nat_text,'PREROUTING',DNS):return False,'OWN-DNS'
    # a12-30 (plug alpha12-28/-29 P3: LAN DNS dead 36 s from GL's dnsmasq restart to the carry's removal, no repair line): a rule of GL
    # inserted ahead of our jump makes the redirect dead while every piece is still 'present'
    if not _first(nat_text,'PREROUTING',DNS):return False,'OWN-DNS-ORDER'
    for proto in ('udp','tcp'):
        if not _has(n,DNS,[' -i %s '%LAN,' -p %s '%proto,' --dport 53 ',' --to-destination %s '%_dns_target(cache_lan)]):return False,'OWN-DNS'
    if cache_lan is not None:
        if not _jumped(filter_text,'INPUT',IN):return False,'OWN-DNS-CACHE'
        for proto in ('udp','tcp'):
            if not _has(f,IN,[' -i %s '%LAN,' -p %s '%proto,' --dport %s '%DNS_PORT,' -j ACCEPT ']):return False,'OWN-DNS-CACHE'
        if not _jumped(filter_text,'OUTPUT',OUT) or not _has(f,OUT,[' -o %s '%LAN,' -p udp ',' --sport %s '%DNS_PORT]):return False,'OWN-DNS-CACHE'
        # a12-45 (Nano round 12 finding 1, round 10 G1): a rule GL put ahead of our jump defeats the upstream exemption silently, so the
        # jump must be the FIRST rule of filter OUTPUT (payload puts it back to the top in the same transaction). No ping-pong: GL inserts
        # only at its own reloads, after our rewrite its rule is second.
        if not _first(filter_text,'OUTPUT',OUT):return False,'OWN-DNS-CACHE'
        # a12-41 (a) / a12-45 (Nano round 12 finding 2): the upstream exemption of EVERY up pair tunnel the cache asks through (the carrier
        # and the others of the servers-file, now readable): a missing row is one atomic rewrite of the chain (no LAN effect)
        for d in exempt_devs(dev,others):
            for proto in ('udp','tcp'):
                if not _has(f,OUT,[' -o %s '%d,' -p %s '%proto,' --dport 53 ',' -j ACCEPT ']):return False,'OWN-DNS-CACHE'
    return True,None


def gl_mark(rules,table):
    """The mark of GL's 'fwmark <m>[/<mask>] lookup <table>' rule, or None. Lua: own_carry.gl_mark."""
    if not isinstance(table,str) or re.fullmatch(r'[0-9]+',table) is None:return None
    for line in _lines(rules):
        match=re.search(r' fwmark (\S+) lookup %s '%table,' '+line+' ')
        if match:
            mark=re.fullmatch(r'(0x[0-9a-fA-F]+)(?:/0x[0-9a-fA-F]+)?',match.group(1))
            if mark:return mark.group(1)
    return None


def route_proof(text,dev):
    """'ip route get' answered a unicast route out of dev (a WAN, blackhole or unreachable answer fails). Lua: own_carry.route_proof."""
    if not valid_dev(dev):return False
    first=next(iter(_lines(text)),'')
    if first.startswith(('unreachable','blackhole','prohibit','throw')):return False
    return (' dev %s '%dev) in ' '+first+' '


def _octets(match):
    if match is None or not all(len(octet)<=3 and int(octet)<=255 for octet in match.groups()):return None
    return '.'.join(match.groups())


def lan_address(text):
    """The first IPv4 address of 'ip -4 -o addr show dev br-lan', or None. Lua: own_carry.lan_address."""
    for line in _lines(text):
        address=_octets(_INET.search(' '+line))
        if address is not None:return address
    return None


def dns_proof(out):
    """busybox nslookup answered: an 'Address' line with an IPv4 after the 'Name:' line (both busybox formats). The exit status is
    not used (a missing AAAA answer may set it); a killed or failed query prints no answer. Lua: own_carry.dns_proof."""
    named=False
    for line in _lines(out):
        if line.startswith('Name:'):named=True
        elif named and line.startswith('Address') and _octets(_IPV4.search(line)) is not None:return True
    return False


def execute(argv,proof_seconds=None):
    """argv -> (rc, stdout); never raises. nslookup (the DNS proof) is bounded by DNS_PROOF_SECONDS (a12-41: or proof_seconds, the
    polled asks of pair_own._await_gl), every other command by 10 s."""
    try:done=takeover_journal.run(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                  timeout=(proof_seconds or DNS_PROOF_SECONDS) if argv[:1]==['nslookup'] else 10)  # a12-41: journaled
    except (OSError,subprocess.SubprocessError):return 127,''
    return done.returncode,done.stdout.decode('utf8','replace')


def _rules(x):
    return x(['ip','-4','rule','show'])[1] or ''


_RUNTIME_OK=re.compile(r'/[A-Za-z0-9_./\-]+')
_IFINDEX=re.compile(r'[1-9][0-9]{0,6}')


def _valid_runtime(runtime):
    return isinstance(runtime,str) and len(runtime)<=96 and _RUNTIME_OK.fullmatch(runtime) is not None and '..' not in runtime


def dns_conf(lan,runtime,devs):
    """a12-26 A: the configuration of our DNS cache, or None. lan: the LAN address; runtime: its directory; devs: [{'dev','ifindex'}],
    the carrier first (DNS_CACHE_UPSTREAMS through it), then the other up pair tunnels (DNS_CACHE_OTHER through each). Only
    'server=IP@dev' upstreams (bound to the tunnel device, never the WAN), no resolv file, no hosts. The ifindex lines make a
    re-created device a new configuration (a socket bound to the old device is dead). Lua: own_carry.dns_conf."""
    if not isinstance(lan,str) or _octets(re.fullmatch(r'([0-9]+)\.([0-9]+)\.([0-9]+)\.([0-9]+)',lan))!=lan or not _valid_runtime(runtime):
        return None
    if not isinstance(devs,list) or not devs:return None
    for d in devs:
        if not isinstance(d,dict) or not valid_dev(d.get('dev')) or not isinstance(d.get('ifindex'),str) or _IFINDEX.fullmatch(d['ifindex']) is None:
            return None
    out=['# HomenS.AI Auto VPN: LAN DNS cache of the own carry (RAM only; removed with the carry)']
    out+=['# dev %s ifindex %s'%(devs[0]['dev'],devs[0]['ifindex'])]
    out+=['port='+DNS_PORT,'listen-address='+lan,'bind-interfaces','no-resolv','no-hosts','cache-size='+DNS_CACHE_SIZE,'all-servers',
          'pid-file=%s/%s'%(runtime,DNS_CACHE_PID),'address=/%s/127.0.0.1'%DNS_PROBE_NAME,'servers-file=%s/%s'%(dns_dir(runtime),DNS_CACHE_SERVERS)]
    if lab_switch.get('dns_stale_cache') is True:out.append('use-stale-cache')  # a12-48 H1 (stand switch lab.dns_stale_cache, default off)
    out+=['server=%s@%s'%(ip,devs[0]['dev']) for ip in DNS_CACHE_UPSTREAMS]
    return '\n'.join(out)+'\n'


def dns_dir(runtime):
    """a12-45: the directory of the servers-file, readable by the dnsmasq that dropped root (beside the 0700 runtime directory).
    Lua: own_carry.dns_dir."""
    return runtime.rstrip('/')+DNS_DIR_SUFFIX


def cache_start_argv(conf,runtime,mode=None):
    """a12-48 (H4): the start command of our cache. mode (default DNS_CACHE_MODE) 'dnsmasq' = exactly the command of -47; 'link' /
    'copy' = the binary DNS_CACHE_BIN in dns_dir(runtime) (a symlink to / a copy of the system dnsmasq), so GL's dnsmasq restart cannot
    find our cache by its process name. Lua: own_carry.cache_start_argv."""
    mode=DNS_CACHE_MODE if mode is None else mode
    if mode=='link':
        return ['sh','-c','b=$(command -v dnsmasq) && ln -sfn "$b" "$2" && exec "$2" -C "$1" </dev/null >/dev/null 2>&1','sh',conf,
                '%s/%s'%(dns_dir(runtime),DNS_CACHE_BIN)]
    if mode=='copy':
        return ['sh','-c','b=$(command -v dnsmasq) && { cmp -s "$b" "$2" || { rm -f "$2" && cp "$b" "$2.tmp" && chmod 0755 "$2.tmp" && '
                'mv -f "$2.tmp" "$2"; }; } && exec "$2" -C "$1" </dev/null >/dev/null 2>&1','sh',conf,'%s/%s'%(dns_dir(runtime),DNS_CACHE_BIN)]
    return ['sh','-c','exec dnsmasq -C "$1" </dev/null >/dev/null 2>&1','sh',conf]


def dns_dir_ready(runtime):
    """a12-45: dns_dir(runtime) exists as OUR directory (not a symlink, owned by this process's user) with mode DNS_DIR_MODE (made or
    put right). -> its path | None (the caller treats it as a failed write). Lua: own_carry.dns_dir_ready."""
    if not _valid_runtime(runtime):return None
    path=dns_dir(runtime)
    try:os.mkdir(path,DNS_DIR_MODE)
    except FileExistsError:pass
    except OSError:return None
    try:
        info=os.lstat(path)
        if not stat.S_ISDIR(info.st_mode):return None
        if hasattr(os,'geteuid') and info.st_uid!=os.geteuid():return None
        if stat.S_IMODE(info.st_mode)!=DNS_DIR_MODE:os.chmod(path,DNS_DIR_MODE)
    except OSError:return None
    return path


def dns_servers(devs):
    """a12-41 (d): the servers-file of our cache: the OTHER up pair tunnels (DNS_CACHE_OTHER through each, bound to the device). dnsmasq
    re-reads it on SIGHUP, so a tunnel that comes or goes no longer restarts the cache (a restart = a DNS gap). The ifindex comments
    tell a re-created device (restart needed, the old socket is dead) from a new name (hot reload). Lua: own_carry.dns_servers."""
    out=['# HomenS.AI Auto VPN: other tunnels of the own carry DNS cache (re-read on SIGHUP)']
    out+=['# dev %s ifindex %s'%(d['dev'],d['ifindex']) for d in devs[1:]]
    out+=['server=%s@%s'%(DNS_CACHE_OTHER,d['dev']) for d in devs[1:]]
    return '\n'.join(out)+'\n'


_SERVERS_DEV=re.compile(r'# dev (\S+) ifindex ([0-9]+)')


def hot_reloadable(old_text,devs):
    """a12-41 (d): the cache may keep running (SIGHUP) when the servers-file only gained or lost tunnels: every tunnel in both files has
    the same ifindex. An unreadable old file = no. Lua: own_carry.hot_reloadable."""
    if old_text is None:return False
    old={m.group(1):m.group(2) for m in (_SERVERS_DEV.fullmatch(l) for l in _lines(old_text)) if m}
    return all(old.get(d['dev'],d['ifindex'])==d['ifindex'] for d in devs[1:])


def _read(path):
    try:
        with open(path,'rb') as stream:return stream.read().decode('utf8','replace')
    except OSError:return None


def _ifindex(dev):
    if not valid_dev(dev):return None
    text=_read('%s/%s/ifindex'%(SYS_NET,dev))
    value=text.strip() if text is not None else None
    return value if value is not None and _IFINDEX.fullmatch(value) else None


def cache_pid(runtime):
    """The pid of OUR running cache (its pid file, a live process whose command line names our configuration), or None.
    Lua: own_carry.cache_pid."""
    if not _valid_runtime(runtime):return None
    text=_read('%s/%s'%(runtime,DNS_CACHE_PID))
    pid=text.strip() if text is not None else None
    if pid is None or re.fullmatch(r'[1-9][0-9]{0,6}',pid) is None:return None
    cmdline=_read('%s/%s/cmdline'%(PROC,pid))
    if cmdline is None or ('%s/%s'%(runtime,DNS_CACHE_CONF)) not in cmdline:return None
    return pid


def _caps(x,runtime):
    """a12-29: the capability map of this system. The real executor probes once per boot (cached in the runtime directory); a test's
    fake executor never runs a probe command, it reads the cache or gets the a12-28 assumptions. Lua: own_carry.caps."""
    return capabilities.ensure(runtime) if x is execute else capabilities.current(runtime)


def _settle(x,runtime,want):
    # a12-29: a busybox whose 'sleep 0.1' is not real waits in whole seconds (the same total wait, DNS_CACHE_WAIT x 0.1 s)
    fine=_caps(x,runtime).get('sleep_fractional',True)
    for _ in range(DNS_CACHE_WAIT if fine else max(1,-(-DNS_CACHE_WAIT//10))):
        if (cache_pid(runtime) is not None)==want:return True
        x(['sleep','0.1' if fine else '1'])
    return (cache_pid(runtime) is not None)==want


def _write_atomic(path,text,mode=None):
    """tmp + rename. a12-45: mode -> the file gets exactly that mode (fchmod, whatever the umask)."""
    tmp=path+'.tmp'
    try:
        if mode is None:
            with open(tmp,'w') as stream:stream.write(text)
        else:
            _remove_file(tmp)
            with os.fdopen(os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,mode),'w') as stream:
                if hasattr(os,'fchmod'):os.fchmod(stream.fileno(),mode)
                stream.write(text)
        os.rename(tmp,path)
        return True
    except OSError:
        _remove_file(tmp);return False


def _remove_file(path):
    try:os.unlink(path)
    except OSError:pass


def cache_stop(x,runtime=None):
    """Our cache goes (SIGTERM, bounded wait), then its files. True when no instance of ours is left. Lua: own_carry.cache_stop."""
    runtime=runtime or RUNTIME
    if not _valid_runtime(runtime):return True
    pid=cache_pid(runtime)
    if pid is not None:
        x(['kill',pid])
        _settle(x,runtime,False)
    gone=cache_pid(runtime) is None
    if gone:
        _remove_file('%s/%s'%(runtime,DNS_CACHE_CONF));_remove_file('%s/%s'%(runtime,DNS_CACHE_PID));_remove_file('%s/%s'%(dns_dir(runtime),DNS_CACHE_SERVERS))
        _remove_file('%s/%s'%(runtime,DNS_CACHE_SERVERS))  # a12-45: the unreadable place of a12-41..44
        if DNS_CACHE_MODE!='dnsmasq':_remove_file('%s/%s'%(dns_dir(runtime),DNS_CACHE_BIN))  # a12-48 H4: our link / copy goes with the cache
    return gone


def _dns_fallback(x,runtime):
    """a12-27 finding 5: the DNS redirect back to DNS_SERVER:53 in ONE atomic iptables-restore (only when our DNS chain exists), so
    that LAN DNS never meets a closed :DNS_PORT while the serving instance is replaced. True when done or nothing to do.
    Lua: own_carry.dns_fallback."""
    if not chain_present(x(['iptables-save','-t','nat'])[1],DNS):return True
    lines=['*nat',':%s - [0:0]'%DNS,'-F '+DNS]+['-A %s -i %s -p %s --dport 53 -j DNAT --to-destination %s'%(DNS,LAN,proto,_dns_target(None))
                                               for proto in ('udp','tcp')]+['COMMIT']
    path=os.path.join(str(runtime or '/tmp'),RULES_FILE)
    try:
        with open(path,'w') as stream:stream.write(chr(10).join(lines)+chr(10))
    except OSError:return False
    try:return x(['iptables-restore','-w','--noflush',path])[0]==0
    finally:
        try:os.unlink(path)
        except OSError:pass


def cache_ensure(dev,x,runtime,others):
    """Our cache runs with the configuration for dev (+ the other up tunnels): kept when it already does, else (re)started. -> the LAN
    address it listens on | None (fail-safe: the caller redirects to DNS_SERVER:53; one OWN-CARRY-DNS-CACHE-FAILED line per
    configuration). Lua: own_carry.cache_ensure."""
    global cache_memo
    if not _valid_runtime(runtime) or not valid_dev(dev):return None
    rc,out=x(['ip','-4','-o','addr','show','dev',LAN])
    lan=lan_address(out) if rc==0 else None
    own=_ifindex(dev)
    devs=[{'dev':dev,'ifindex':own}] if own is not None else []
    seen={dev}
    if own is not None and isinstance(others,(list,tuple)):
        for other in others:
            index=_ifindex(other) if isinstance(other,str) and other not in seen else None
            if index is not None:
                seen.add(other);devs.append({'dev':other,'ifindex':index})
    text=dns_conf(lan,runtime,devs) if lan is not None and own is not None else None
    servers=dns_servers(devs) if text is not None else None
    key=(text+servers) if text is not None else 'none %s %s'%(dev,lan)
    conf='%s/%s'%(runtime,DNS_CACHE_CONF)
    sfile='%s/%s'%(dns_dir(runtime),DNS_CACHE_SERVERS)  # a12-45: readable by the dnsmasq that dropped root
    pid=cache_pid(runtime) if text is not None else None  # a12-41 (Nano round 10 G1): read ONCE (it may go between two reads)
    if text is not None and _read(conf)==text and pid is not None:
        have=_read(sfile)
        if have==servers:return lan
        # a12-41 (d): only the other tunnels changed: the servers-file is replaced atomically and dnsmasq re-reads it on SIGHUP (no restart,
        # no DNS gap); a re-created device (new ifindex) or an unreadable old file still restarts below
        if hot_reloadable(have,devs) and dns_dir_ready(runtime) is not None and _write_atomic(sfile,servers,DNS_SERVERS_MODE):
            takeover_journal.event('dns',{'step':'cache_hup','others':len(devs)-1})
            if x(['kill','-HUP',str(pid)])[0]==0:return lan
    if cache_memo==key:return None
    probe_argv=capabilities.nslookup_argv(_caps(x,runtime),DNS_PORT,DNS_PROBE_NAME,lan) if lan is not None else None
    if text is None:why='no LAN address' if lan is None else 'no ifindex of '+dev
    elif probe_argv is None:why='nslookup-port-unsupported'  # a12-29: this busybox takes neither -p nor SERVER:PORT: no way to prove the cache
    elif cache_pid(runtime) is not None and not _dns_fallback(x,runtime):
        # a12-41 (Nano round 9, P3 dns-fallback-unchecked): the redirect could not be moved off the serving instance: it is not killed
        # (LAN DNS would meet a closed port); the install below points the redirect to DNS_SERVER, the old instance goes at the removal
        why='dns-fallback'
    else:
        cache_stop(x,runtime)
        wrote=dns_dir_ready(runtime) is not None and _write_atomic(sfile,servers,DNS_SERVERS_MODE) and _write_atomic(conf,text)
        if not wrote:why='write'
        else:
            rc=x(cache_start_argv(conf,runtime))[0]  # a12-48 H4: exactly the -47 command by default
            if rc==0 and _settle(x,runtime,True):
                # a12-27 finding 4: serviceable = it answers ONE question (its own address= line) on <lan>:DNS_PORT, bounded by execute()
                # a12-28: the MT3000 busybox nslookup rejects SERVER:PORT ('Invalid NS server address'); its port option is -p N
                # a12-29: the form comes from the capability map (-p preferred, SERVER:PORT only when that is the only one)
                if dns_proof(x(probe_argv)[1]):
                    cache_memo=None;return lan
                why='probe failed'
            else:why='start rc %s'%rc
            cache_stop(x,runtime)
    cache_memo=key
    x(['logger','-t','homensai-vpn','%s: %s; LAN DNS to %s through %s'%(DNS_CACHE_FAILED,why,DNS_SERVER,dev)])
    return None


def install(dev,x,runtime,cache=None,dns=True):
    """Install (or move to dev). a12-20: ALWAYS through our own table 5100 ('default dev <dev>' + the fail-closed blackhole default),
    never a GL table. Read first: when every piece is in place (intact) nothing is written, so pair_own calls it at every check as the
    repair after a fw3 flush, a vendor script or a tunnel restart. Chains first, then the routes, then the rule; an old rule goes only
    after the new one exists. A repair of the carry on dev (not a first install, not a move) logs one line
    'OWN-CARRY-REWRITTEN: <first missing piece> on <dev>'. a12-26 A: cache ({'others':[devices]}, from the backend) -> our DNS cache
    is made to run first (cache_ensure) and the redirect points to it; None or a failed cache -> DNS_SERVER:53 as before.
    a12-33: dns=False (LAN DNS handed to the router's resolver by dns_release): neither the cache nor any DNS piece is made or asked for.
    -> (table,None) | (None,code). Lua: own_carry.install."""
    if not valid_dev(dev):return None,'OWN-CARRY-DEVICE'
    cache_lan=cache_ensure(dev,x,runtime,cache.get('others')) if isinstance(cache,dict) and dns else None
    # a12-49: the zone-0 pin goes in before (and stays with) the DNS divert; after the hand-over a left-over pin goes
    if dns:zone_ensure(x,runtime,dev)
    elif chain_present(x(['iptables-save','-t','raw'])[1] or '',CTZ):
        zone_clear(x)
        # a12-49 (Nano review D4): a pin that survives its removal splits GL's own DNS - one line, the next pass tries again
        if chain_present(x(['iptables-save','-t','raw'])[1] or '',CTZ):_zone_refused(x,'removal',dev)
    rc_f,filter_text=x(['iptables-save','-t','filter'])
    rc_n,nat_text=x(['iptables-save','-t','nat'])
    if rc_f!=0 or rc_n!=0:
        _unpin_undiverted(x,dns);return None,'OWN-CARRY-READ'
    filter_text=filter_text or '';nat_text=nat_text or ''
    rules=_rules(x)
    rc_t,table_routes=x(['ip','-4','route','show','table',TABLE])
    table_routes=(table_routes or '') if rc_t==0 else ''
    others=cache.get('others') if isinstance(cache,dict) else None
    whole,why=intact(dev,filter_text,nat_text,rules,table_routes,cache_lan,dns,others)
    if whole:return TABLE,None
    placed=dns and dns_placed(nat_text,cache_lan)
    have=own_tables(rules)
    repair=TABLE in have and (_routes_dev(table_routes,dev) or _has(_lines(nat_text),NAT,[' -o %s '%dev,' -j MASQUERADE ']))
    path=os.path.join(str(runtime or '/tmp'),RULES_FILE)
    try:
        with open(path,'w') as stream:stream.write(payload(dev,filter_text,nat_text,cache_lan,dns,others))
    except OSError:
        _unpin_undiverted(x,dns);return None,'OWN-CARRY-WRITE'
    try:rc=x(['iptables-restore','-w','--noflush',path])[0]
    finally:
        try:os.unlink(path)
        except OSError:pass
    if rc!=0:
        _unpin_undiverted(x,dns);return None,'OWN-CARRY-IPTABLES'
    if x(['ip','-4','route','replace','default','dev',dev,'table',TABLE])[0]!=0:return None,'OWN-CARRY-ROUTE'
    if x(['ip','-4','route','replace','blackhole','default','metric',BLACKHOLE_METRIC,'table',TABLE])[0]!=0:return None,'OWN-CARRY-ROUTE'
    if TABLE not in have and x(['ip','-4','rule','add','prio',PRIO,'iif',LAN,'lookup',TABLE])[0]!=0:return None,'OWN-CARRY-RULE'
    for old in have:
        if old!=TABLE:x(['ip','-4','rule','del','prio',PRIO,'iif',LAN,'lookup',old])
    if TABLE not in own_tables(_rules(x)):return None,'OWN-CARRY-UNVERIFIED'
    if dns and not placed:dns_flows_reset(x,cache_lan)  # a12-46: the divert was just placed / put back first / re-pointed
    if repair:
        x(['logger','-t','homensai-vpn','OWN-CARRY-REWRITTEN: %s on %s'%(why,dev)])
        if why=='OWN-DNS-ORDER':x(['logger','-t','homensai-vpn','OWN-CARRY-DNS-AHEAD: first nat PREROUTING rule was: %s'%_head(nat_text,'PREROUTING')])
    return TABLE,None


def remove(x,runtime=None):
    """Every piece goes (rule first: the LAN falls to GL's path or GL's blackhole 9920, never the WAN). True when nothing is left.
    a12-26 A: the DNS redirect before HOMENSAI_CARRY_IN, our DNS cache (runtime, default RUNTIME) only after both."""
    global cache_memo,zone_memo
    for table in own_tables(_rules(x)):
        x(['ip','-4','rule','del','prio',PRIO,'iif',LAN,'lookup',table])
    for name,chain,hook in (('filter',FWD,'FORWARD'),('nat',NAT,'POSTROUTING'),('nat',DNS,'PREROUTING'),('raw',CTZ,'PREROUTING'),
                            ('filter',IN,'INPUT'),('filter',OUT,'OUTPUT')):
        for _ in range(4):
            if x(['iptables','-w','5','-t',name,'-D',hook,'-j',chain])[0]!=0:break
        x(['iptables','-w','5','-t',name,'-F',chain])
        x(['iptables','-w','5','-t',name,'-X',chain])
    x(['ip','-4','route','flush','table',TABLE])
    dns_flows_reset(x)  # a12-46: before the cache stops, so no LAN entry stays pointed at it
    cache_stop(x,runtime)
    cache_memo=None
    zone_memo=None  # a12-49 (Nano review D3): a new carry logs its own refusals
    return present(x,runtime) is False


def present(x,runtime=None):
    if own_tables(_rules(x)):return True
    nat=x(['iptables-save','-t','nat'])[1]
    filter_text=x(['iptables-save','-t','filter'])[1]
    if (chain_present(filter_text,FWD) or chain_present(nat,NAT) or chain_present(nat,DNS) or chain_present(filter_text,IN)
            or chain_present(filter_text,OUT)):return True
    if chain_present(x(['iptables-save','-t','raw'])[1] or '',CTZ):return True  # a12-49
    runtime=runtime or RUNTIME
    return _valid_runtime(runtime) and (cache_pid(runtime) is not None or _read('%s/%s'%(runtime,DNS_CACHE_CONF)) is not None)


_COUNTED=re.compile(r'\[([0-9]+):[0-9]+\] (-A .*)')


def dns_counters(nat_text,filter_text):
    """a12-33: the packet counters of `iptables-save -c`: {'dnat': LAN udp questions redirected to our cache (HOMENSAI_CARRY_DNS udp
    rule to :DNS_PORT), 'answers': answers of the cache to the LAN (HOMENSAI_CARRY_OUT)} or None when either rule is missing (no cache,
    the redirect to DNS_SERVER, handed). Read-only. Lua: own_carry.dns_counters."""
    found={}
    for text,key,chain,needles in ((nat_text,'dnat',DNS,(' -i %s '%LAN,' -p udp ',' --dport 53 ',':%s '%DNS_PORT)),
                                   (filter_text,'answers',OUT,(' -o %s '%LAN,' -p udp ',' --sport %s '%DNS_PORT))):
        for line in _lines(text):
            match=_COUNTED.fullmatch(line)
            if match and match.group(2).startswith('-A %s '%chain) and all(n in match.group(2)+' ' for n in needles):
                found[key]=int(match.group(1));break
    return found if len(found)==2 else None


def dns_stalled(before,after,span,least):
    """a12-33: (questions, answers) when the cache stalled between two counter samples ({'t','dnat','answers'}, t on the monotonic
    clock): at least `span` s apart, at least `least` new LAN questions and NOT ONE answer; else None. A counter that went back (the
    rules were re-written) is no evidence. Lua: own_carry.dns_stalled."""
    try:
        dt=after['t']-before['t'];dq=after['dnat']-before['dnat'];da=after['answers']-before['answers']
    except (KeyError,TypeError):return None
    if dt<span or dq<0 or da<0:return None
    return (dq,da) if dq>=least and da==0 else None


def gl_dns_started(run_dir=None,proc=None):
    """a12-33: the uptime (s) of the NEWEST start among GL's dnsmasq instances (pid files <run_dir>/dnsmasq.*.pid, field 22 of
    /proc/<pid>/stat in CLK_TCK), or None when none can be read. Read-only. Lua: own_carry.gl_dns_started."""
    run_dir=run_dir or GL_DNSMASQ_RUN;proc=proc or PROC;newest=None
    try:names=sorted(os.listdir(run_dir))
    except OSError:return None
    for name in names:
        if not re.fullmatch(r'dnsmasq\.[A-Za-z0-9_.-]+\.pid',name):continue
        text=_read(os.path.join(run_dir,name))
        pid=text.strip() if text is not None else ''
        if re.fullmatch(r'[1-9][0-9]{0,6}',pid) is None:continue
        stat=_read('%s/%s/stat'%(proc,pid))
        if stat is None or ')' not in stat:continue
        fields=stat[stat.rindex(')')+2:].split()
        if len(fields)<20 or re.fullmatch(r'[0-9]+',fields[19]) is None:continue
        started=int(fields[19])/float(CLK_TCK)
        newest=started if newest is None or started>newest else newest
    return newest


def gl_dns_live(run_dir=None,proc=None):
    """a12-48 (H3, lab.dns_handback): how many of GL's dnsmasq instances run now (pid files <run_dir>/dnsmasq.*.pid whose process
    exists), or None when the directory cannot be read. Read-only. Lua: own_carry.gl_dns_live."""
    run_dir=run_dir or GL_DNSMASQ_RUN;proc=proc or PROC;live=0
    try:names=sorted(os.listdir(run_dir))
    except OSError:return None
    for name in names:
        if not re.fullmatch(r'dnsmasq\.[A-Za-z0-9_.-]+\.pid',name):continue
        text=_read(os.path.join(run_dir,name))
        pid=text.strip() if text is not None else ''
        if re.fullmatch(r'[1-9][0-9]{0,6}',pid) is None:continue
        stat=_read('%s/%s/stat'%(proc,pid))
        if stat is not None and ')' in stat:live+=1
    return live


def gl_dns_proof(x):
    """a12-33: the router's LAN resolver (GL's dnsmasq, what LAN clients use once our redirect is gone) answers PROOF_NAME, bounded
    DNS_PROOF_SECONDS. Lua: own_carry.gl_dns_proof."""
    rc,out=x(['ip','-4','-o','addr','show','dev',LAN])
    lan=lan_address(out) if rc==0 else None
    return lan is not None and dns_proof(x(['nslookup',PROOF_NAME,lan])[1])


def dns_release(x,runtime=None):
    """a12-33: LAN DNS handed to the router's resolver while the carry itself stays: our redirect goes first (LAN DNS falls to GL's
    dns_dispatcher at once), then the cache's accept and answer counter, then the cache. True when no DNS piece of ours is left.
    Lua: own_carry.dns_release."""
    global cache_memo,zone_memo
    # a12-49: the zone-0 pin goes right after the redirect (GL's REDIRECT to its instance needs GL's zone for the reverse NAT)
    for name,chain,hook in (('nat',DNS,'PREROUTING'),('raw',CTZ,'PREROUTING'),('filter',IN,'INPUT'),('filter',OUT,'OUTPUT')):
        for _ in range(4):
            if x(['iptables','-w','5','-t',name,'-D',hook,'-j',chain])[0]!=0:break
        x(['iptables','-w','5','-t',name,'-F',chain])
        x(['iptables','-w','5','-t',name,'-X',chain])
    dns_flows_reset(x)  # a12-46: the LAN's entries follow the router's resolver at once, never the stopping cache
    cache_stop(x,runtime)
    cache_memo=None
    zone_memo=None  # a12-49 (Nano review D3)
    nat=x(['iptables-save','-t','nat'])[1];filter_text=x(['iptables-save','-t','filter'])[1]
    raw=x(['iptables-save','-t','raw'])[1] or ''
    return not (chain_present(nat,DNS) or chain_present(filter_text,IN) or chain_present(filter_text,OUT) or chain_present(raw,CTZ))


def dns_server(x,runtime=None):
    """a12-33: a stalled cache with no proven router resolver: LAN DNS to DNS_SERVER:53 through the carrier (the a12-15 path, one atomic
    restore), then our cache goes. True when the redirect points to DNS_SERVER. Lua: own_carry.dns_server."""
    if not _dns_fallback(x,runtime):return False
    dns_flows_reset(x)  # a12-46: re-pointed to DNS_SERVER before the cache stops
    cache_stop(x,runtime)
    return True


def ready(dev,x):
    """a12-20: GL's path for dev proven for the LAN, not only present: (1) gl_ready; (2) the kernel routes a packet with GL's mark
    for that table out of dev ('ip route get PROOF_DST mark <m>': every rule ahead of GL's honoured, a WAN/blackhole answer fails);
    (3) the router's LAN resolver (what LAN clients use once our DNS redirect is gone) answers PROOF_NAME, bounded DNS_PROOF_SECONDS.
    Our rule 5000 matches only iif br-lan and our DNS redirect only LAN packets, so (2) and (3) see GL's path, never ours.
    -> (bool, code). Lua: own_carry.ready."""
    filter_text=x(['iptables-save','-t','filter'])[1]
    nat_text=x(['iptables-save','-t','nat'])[1]
    rules=_rules(x)
    routes=x(['ip','-4','route','show','table','all'])[1]
    ok,code=gl_ready(filter_text,nat_text,rules,routes,dev)
    if not ok:return ok,code
    mark=gl_mark(rules,gl_table(routes,dev))
    if mark is None:return False,'GL-MARK'
    rc,out=x(['ip','-4','route','get',PROOF_DST,'mark',mark])
    if rc!=0 or not route_proof(out,dev):return False,'GL-ROUTE'
    rc,out=x(['ip','-4','-o','addr','show','dev',LAN])
    lan=lan_address(out) if rc==0 else None
    if lan is None:return False,'GL-LAN'
    if not dns_proof(x(['nslookup',PROOF_NAME,lan])[1]):return False,'GL-DNS'
    return True,None
