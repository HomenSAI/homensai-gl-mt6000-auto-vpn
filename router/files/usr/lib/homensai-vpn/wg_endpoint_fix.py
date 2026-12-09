"""HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE

a12-59 WG ENDPOINT POOL -> SERVER ADDRESS AUTO-CORRECTION (owner request 19.11.2026 11:25, stand evidence the same day).
GL.iNet's built-in NordVPN WireGuard integration writes, for every peer, the public_key of ONE specific server (peer option `name`,
e.g. de1554.nordvpn.com / ua70.nordvpn.com) but `end_point` = a CITY POOL host (berlin.de.wg.nordhold.net:51820,
kyiv.ua.wg.nordhold.net:51820). The pool resolves to some other server: the key does not match, that server silently drops the
handshake initiations (tx grows, rx 0) and GL's failover cycles the servers every ~8-15 s. By hand `end_point = <name>:51820` gave a
handshake at once (stand 19.11: de1554 right after the fix). GL writes the pool address again whenever the owner re-adds or refreshes
the NordVPN servers in the GL UI, so the product checks this on its own.

What it does (all in this module; the table PROVIDERS says which hosts are a pool and which are a specific server, other providers can
be added there):
1. DETECT every uci `wireguard` peer whose end_point host is a provider pool while `name` is a specific server host (classify).
   Other providers, peers already on their server name and everything else are never touched. Log + notice WG-ENDPOINT-POOL-KEY-MISMATCH.
2. VERIFY before any change, through a WORKING channel (a wg tunnel with a fresh handshake, a connected OpenVPN client, else the
   plain WAN; curl bound to that interface; router-own traffic only): (a) the provider's public server database
   (country list https://api.nordvpn.com/v1/servers/countries -> id of the hostname's country code; then ONE request per country
   https://api.nordvpn.com/v1/servers?limit=0&filters[country_id]=<id>&filters[servers_technologies][identifier]=wireguard_udp
   &fields[servers.hostname]&fields[servers.station]&fields[servers.technologies.identifier]&fields[servers.technologies.metadata];
   the `filters[hostname]` filter is IGNORED by the API, so the whole country list is read, at most MAX_BODY bytes) finds the server
   with hostname == name; its technologies[].identifier == wireguard_udp, metadata public_key must EQUAL the peer's public_key (the
   station IP is taken from it). VERIFIED LIVE 19.11.2026 (de1554.nordvpn.com station 187.13.8.108, key equal to the stand's peer; DE
   = 281 servers, 186 KB). The needed records are cached on flash with their wall time (/etc/homensai-vpn/wg-endpoint-proof.json:
   public data only; the country map too, 30 days) so the API is not asked again for a week; (b) the router's DNS answer
   for <name> must not contradict the station IP (an answer without it contradicts; no answer does not). No proof (database
   unreachable, key mismatch, DNS contradicts) -> NOTHING is changed, WG-ENDPOINT-UNVERIFIED is reported (retry with a growing back-off).
   The parser accepts only that shape and refuses anything else, so a changed API means UNVERIFIED, never a wrong correction.
3. CORRECT: the original options (name, end_point, end_point_ip, public_key; no secret) go to /etc/homensai-vpn/wg-endpoint-backup.json
   (last BACKUP_KEEP), then `uci set wireguard.<peer>.end_point=<name>:<port>` (the port stays), end_point_ip (only when present) =
   <station>:<port>, `uci commit wireguard`. No GL provider script is called (W5 lesson), no interface is deleted or created.
   THIS MODULE NEVER RESTARTS AN INTERFACE (no ubus down/up, no netifd call; review 19.11): GL's own watcher restarts a failing
   WireGuard every 8-15 s and re-reads uci, so the corrected end_point takes effect without us; an active peer WITH a handshake keeps
   running until its next natural restart. A peer that is the active peer of an UP interface WITHOUT a fresh handshake is recorded as
   PENDING on flash (/etc/homensai-vpn/wg-endpoint-pending.json, durable write: it survives a power cut). The pending record is
   judged on the monotonic clock: a handshake on that interface within HANDSHAKE_WAIT s clears it; none -> the backup is restored in
   uci ONLY (GL's next restart picks it up), WG-ENDPOINT-ROLLBACK, and the peer is left alone for BLOCK_SECONDS (24 h; a12-60: a small list with
   the wall time on flash, wg-endpoint-blocked.json, durable write - it survives a reboot and expires by itself). A record from a
   previous boot is judged HANDSHAKE_WAIT s after this boot's first look.
   No correction (no uci write, no rollback) runs while the caller says busy (a pair transaction or journal, GL's tunnel switch):
   tick returns 'BUSY' and the next pass retries.
4. WHEN: from the supervisor's idle loop (pair_own.wg_side -> tick). Cheap path: the (mtime, size) of /etc/config/wireguard; a full
   verify only while pool peers exist and at most every MIN_EVERY s. Timers are monotonic (uptime); only the proof cache age uses the
   wall clock (it must survive a reboot, like the wg_seed cache).
5. SETTING `homensai_vpn.main.wg_endpoint_fix` (absent or '1' = allow, '0' = forbid; default ON): forbidden -> detect + report only.
6. Codes (database VPN-SRV-044..047): WG-ENDPOINT-POOL-KEY-MISMATCH, WG-ENDPOINT-CORRECTED, WG-ENDPOINT-UNVERIFIED,
   WG-ENDPOINT-ROLLBACK; notices go to a RAM ring (NOTICES) that the Telegram round sends (telegram_report.wg_endpoint_notice).
Coexistence: wg_seed keeps its cache per profile host: after the correction the host differs, the old entry is invalid
(wg_seed._valid) and refresh learns the name endpoint again; server_pin / server_pick read end_point as a plain host:port (a name).
Leak-neutral: no firewall, route or LAN rule is touched; the verification traffic is the router's own.
Lua twin: lua/wg_endpoint_fix.lua (same names, codes, files, limits; wired in pair_own.lua wg_side and telegram.lua wg_endpoint_notice;
shared pure cases tests/wg_endpoint_fix_cases.json). Setting switch on the page: settings.js 'wgfix'."""
import hashlib
import json
import os
import re
import subprocess
import time

import pair_auto as p

ENABLED=True
SETTING_OPTION='wg_endpoint_fix'
PROOF_PATH='/etc/homensai-vpn/wg-endpoint-proof.json'
BACKUP_PATH='/etc/homensai-vpn/wg-endpoint-backup.json'
PENDING_PATH='/etc/homensai-vpn/wg-endpoint-pending.json'  # survives a power cut
BLOCKED_PATH='/etc/homensai-vpn/wg-endpoint-blocked.json'  # a12-60: peers whose correction was rolled back, with the time; survives a reboot
BLOCK_SECONDS=24*3600  # a rolled-back peer is not corrected again for this long (wall clock: it must survive a reboot)
BLOCK_KEEP=32
STATE_PATH='/tmp/homensai-wg-endpoint-fix.json'
NOTICES_PATH='/tmp/homensai-wg-endpoint-notices.json'
WIREGUARD_CONFIG='/etc/config/wireguard'
FILE_MAX=65536
PROOF_MAX_AGE=7*86400
BACKUP_KEEP=5
MIN_EVERY=180            # full verify at most this often while pool peers exist
IDLE_EVERY=900           # nothing pool-like in an unchanged config: look again after this
BACKOFF_FIRST=60
BACKOFF_MAX=1800
HANDSHAKE_WAIT=120       # a handshake with the corrected address is expected within this many monotonic seconds (GL restarts every 8-15 s)
HANDSHAKE_FRESH=180
MAX_FIX_PER_BOOT=8
NOTICE_KEEP=8
FETCH_SECONDS=15
COUNTRIES_URL='https://api.nordvpn.com/v1/servers/countries'
SERVERS_URL=('https://api.nordvpn.com/v1/servers?limit=0&filters[country_id]=%d&filters[servers_technologies][identifier]=wireguard_udp'
             '&fields[servers.hostname]&fields[servers.station]&fields[servers.technologies.identifier]&fields[servers.technologies.metadata]')
COUNTRIES_MAX_AGE=30*86400
MAX_BODY=2097152          # curl --max-filesize; the largest country list seen is ~190 KB
HOST_COUNTRY_ALIAS={'UK':'GB'}  # nordvpn hostnames say uk, the country code is GB

_LABEL=r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
_HOST=re.compile(r'(?=.{1,253}\Z)%s(?:\.%s)+\Z'%(_LABEL,_LABEL))
_PUB=re.compile(r'[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=\Z')
_OCTET=re.compile(r'(?:0|[1-9][0-9]{0,2})\Z')
_SECTION=re.compile(r'[A-Za-z0-9_]{1,64}\Z')
_IFACE=re.compile(r'wgclient[1-9][0-9]{0,3}\Z')
_OVPN=re.compile(r'ovpnclient[1-9][0-9]{0,3}\Z')

# The provider table. pool: a provider pool host; server: a specific server host name; proof: the verifier below.
PROVIDERS=(
    {'id':'nordvpn',
     'pool':re.compile(r'(?:[a-z0-9-]+\.)+wg\.nordhold\.net\Z'),
     'server':re.compile(r'[a-z]{2}[0-9]{1,5}\.nordvpn\.com\Z'),
     'proof':'nordvpn'},
)


def _now():
    return float(p._uptime())


def _wall():
    return time.time()


def _log(text):
    try:p.carry_log(text)
    except Exception:pass  # noqa: BLE001 -- observation-grade


# ---------------------------------------------------------------------------------------------------------------------------
# pure parsers
# ---------------------------------------------------------------------------------------------------------------------------
def ipv4(text):
    if not isinstance(text,str):return None
    parts=text.split('.')
    if len(parts)!=4 or not all(_OCTET.match(x) for x in parts):return None
    octets=[int(x) for x in parts]
    if max(octets)>255 or octets[0] in (0,127) or octets[0]>=224 or octets[:2]==[169,254]:return None
    return '.'.join(str(o) for o in octets)


def valid_pub(pub):
    return isinstance(pub,str) and _PUB.match(pub) is not None


def parse_endpoint(text):
    """'host:port' -> (lower-case host, port) or None (IPv6 literals, IPs and anything odd are no pool). """
    if not isinstance(text,str) or text.count(':')!=1:return None
    host,port=text.strip().split(':')
    host=host.lower()
    if not _HOST.match(host) or re.fullmatch(r'[0-9.]+',host) or not re.fullmatch(r'[0-9]{1,5}',port) or not 0<int(port)<65536:return None
    return host,int(port)


def parse_uci_show(text):
    """`uci -q show wireguard` -> {section: {option: value}} (lists joined by a space; types under '.type')."""
    sections={}
    for line in text.splitlines():
        m=re.fullmatch(r"wireguard\.([A-Za-z0-9_]+)(?:\.([A-Za-z0-9_]+))?=(.*)",line.strip())
        if not m:continue
        name,opt,raw=m.groups()
        if opt is None:
            sections.setdefault(name,{})['.type']=raw.strip("'");continue
        vals=re.findall(r"'([^']*)'",raw)
        sections.setdefault(name,{})[opt]=' '.join(vals) if vals else raw.strip("'")
    return sections


def classify(section):
    """A peer section (dict of options) -> None, or {'provider','name','host','port','pub'} when its end_point is a provider pool while
    `name` is a specific server host of the SAME provider. Never raises."""
    try:
        if not isinstance(section,dict):return None
        name=section.get('name');pub=section.get('public_key')
        parts=parse_endpoint(section.get('end_point'))
        if parts is None or not isinstance(name,str) or not valid_pub(pub):return None
        name=name.strip().lower()
        for prov in PROVIDERS:
            if prov['pool'].match(parts[0]) and prov['server'].match(name) and _HOST.match(name):
                return {'provider':prov['id'],'name':name,'host':parts[0],'port':parts[1],'pub':pub,'proof':prov['proof']}
        return None
    except Exception:return None  # noqa: BLE001


def country_code(name):
    """'de1554.nordvpn.com' -> 'DE' (uk -> GB), else None."""
    m=re.match(r'([a-z]{2})[0-9]{1,5}\.nordvpn\.com\Z',name) if isinstance(name,str) else None
    return HOST_COUNTRY_ALIAS.get(m.group(1).upper(),m.group(1).upper()) if m else None


def parse_nordvpn_countries(text):
    """GET /v1/servers/countries -> {'DE':81,...} or None."""
    try:
        data=json.loads(text)
        if not isinstance(data,list):return None
        out={}
        for row in data:
            if isinstance(row,dict) and type(row.get('id')) is int and isinstance(row.get('code'),str) and re.fullmatch(r'[A-Za-z]{2}',row['code']):
                out[row['code'].upper()]=row['id']
        return out or None
    except Exception:return None  # noqa: BLE001


def parse_nordvpn_servers(text):
    """A country's server list (the shape of SERVERS_URL) -> {hostname: {'pub','station'}} of the wireguard_udp technology, or None."""
    try:
        data=json.loads(text)
        if not isinstance(data,list):return None
        out={}
        for server in data:
            if not isinstance(server,dict) or not isinstance(server.get('hostname'),str):continue
            for tech in server.get('technologies') or []:
                if not isinstance(tech,dict) or tech.get('identifier')!='wireguard_udp':continue
                for meta in tech.get('metadata') or []:
                    if isinstance(meta,dict) and meta.get('name')=='public_key' and valid_pub(meta.get('value')):
                        out[server['hostname'].lower()]={'pub':meta['value'],'station':ipv4(server.get('station'))}
        return out
    except Exception:return None  # noqa: BLE001


def proof_verdict(proof,pub,dns_answer):
    """('MATCH'|'MISMATCH'|'NOPROOF', station). DNS: a non-empty answer without the station IP contradicts (-> 'DNS')."""
    if not isinstance(proof,dict) or not valid_pub(proof.get('pub')):return 'NOPROOF',None
    if proof['pub']!=pub:return 'MISMATCH',proof.get('station')
    station=ipv4(proof.get('station'))
    if station is None:return 'NOPROOF',None
    if isinstance(dns_answer,(list,tuple)) and dns_answer and station not in dns_answer:return 'DNS',station
    return 'MATCH',station


# ---------------------------------------------------------------------------------------------------------------------------
# files (ours)
# ---------------------------------------------------------------------------------------------------------------------------
def _read(path):
    try:
        with open(path,'rb') as handle:raw=handle.read(FILE_MAX+1)
        if len(raw)>FILE_MAX:return None
        data=json.loads(raw.decode('utf-8'))
        return data if isinstance(data,dict) else None
    except Exception:return None  # noqa: BLE001


def _write(path,data):
    tmp='%s.tmp.%d'%(path,os.getpid())
    try:
        folder=os.path.dirname(path)
        if folder:os.makedirs(folder,exist_ok=True)
        with open(tmp,'w') as handle:
            json.dump(data,handle,sort_keys=True,separators=(',',':'));handle.flush()
            if path.startswith('/etc/'):os.fsync(handle.fileno())
        os.replace(tmp,path)
        if path.startswith('/etc/'):
            try:
                fd=os.open(folder or '.',os.O_RDONLY)
                try:os.fsync(fd)
                finally:os.close(fd)
            except OSError:pass
        return True
    except Exception:
        try:os.remove(tmp)
        except Exception:pass  # noqa: BLE001
        return False


def _state():
    s=_read(STATE_PATH) or {}
    s.setdefault('unv',{});s.setdefault('pending',{});s.setdefault('blocked',[]);s.setdefault('told',[]);s.setdefault('pdl',{})
    s.setdefault('fixes',0)
    return s


def _notice(code,state,key,**fields):
    """One RAM notice per (code, key) and boot for the Telegram round (the ring is bounded)."""
    mark='%s|%s'%(code,key)
    if mark in state['told']:return False
    state['told']=(state['told']+[mark])[-64:]
    ring=(_read(NOTICES_PATH) or {}).get('items')
    ring=ring if isinstance(ring,list) else []
    ring.append(dict(fields,code=code,key=key,at=int(_wall())))
    _write(NOTICES_PATH,{'v':1,'items':ring[-NOTICE_KEEP:]})
    return True


# ---------------------------------------------------------------------------------------------------------------------------
# the system (every command bounded; read-only unless named otherwise). Tests inject a fake with the same methods.
# ---------------------------------------------------------------------------------------------------------------------------
def _run(argv,seconds=8):
    result=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=seconds,check=True)
    return result.stdout[:262144].decode('utf8','replace')


class System:
    def allowed(self):
        """The user's setting: absent or '1' = on (default), '0' = off."""
        try:return _run(['uci','-q','get','homensai_vpn.main.'+SETTING_OPTION],5).strip()!='0'
        except subprocess.CalledProcessError:return True  # option absent
        except Exception:return False  # noqa: BLE001 -- unknown: change nothing
    def config_sig(self):
        try:
            st=os.stat(WIREGUARD_CONFIG);return (int(st.st_mtime_ns),int(st.st_size))
        except Exception:return None  # noqa: BLE001
    def peers(self):
        try:return parse_uci_show(_run(['uci','-q','show','wireguard'],8))
        except Exception:return None  # noqa: BLE001
    def peer_interface(self,section):
        """{'interface','up'} of the wgclient interface whose network.<if>.config is this peer, else None."""
        try:
            out=_run(['uci','-q','show','network'],8)
            for m in re.finditer(r"network\.(wgclient[1-9][0-9]{0,3})\.config='([^']*)'",out):
                if m.group(2)==section:
                    iface=m.group(1)
                    try:up=json.loads(_run(['ubus','-t','3','call','network.interface.'+iface,'status'],5)).get('up') is True
                    except Exception:up=False  # noqa: BLE001
                    return {'interface':iface,'up':up}
            return None
        except Exception:return None  # noqa: BLE001
    def handshake_fresh(self,interface):
        try:
            for line in _run(['wg','show',interface,'latest-handshakes'],5).splitlines():
                parts=line.split()
                if len(parts)==2 and parts[1].isdigit() and int(parts[1])>0 and abs(_wall()-int(parts[1]))<=HANDSHAKE_FRESH:return True
            return False
        except Exception:return False  # noqa: BLE001
    def channels(self):
        """Interfaces to try for the verification, best first: wg tunnels with a fresh handshake, connected OpenVPN clients, then None
        (the plain WAN, curl without --interface)."""
        out=[]
        try:
            for line in _run(['wg','show','all','latest-handshakes'],5).splitlines():
                parts=line.split()
                if len(parts)==3 and _IFACE.match(parts[0]) and parts[2].isdigit() and 0<int(parts[2]) and abs(_wall()-int(parts[2]))<=HANDSHAKE_FRESH \
                        and parts[0] not in out:out.append(parts[0])
        except Exception:pass  # noqa: BLE001
        try:
            for name in _run(['ubus','list','network.interface.ovpnclient*'],5).split():
                iface=name.rsplit('.',1)[-1]
                if _OVPN.match(iface):
                    st=json.loads(_run(['ubus','-t','3','call',name,'status'],5))
                    dev=st.get('l3_device') or st.get('device')
                    if st.get('up') is True and isinstance(dev,str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,15}',dev) and dev not in out:out.append(dev)
        except Exception:pass  # noqa: BLE001
        out.append(None)
        return out
    def fetch(self,url,interface):
        """HTTPS GET with curl into a RAM file (never a big string in the pipe), bound to the interface (None = default route);
        the body (at most MAX_BODY bytes) or None."""
        import tempfile
        fd,path=tempfile.mkstemp(prefix='homensai-wg-endpoint.',dir='/tmp' if os.path.isdir('/tmp') else None);os.close(fd)
        argv=['curl','-g','-sS','--fail','--proto','=https','--max-time',str(FETCH_SECONDS),'--max-filesize',str(MAX_BODY),'-o',path]
        if interface is not None:argv+=['--interface',interface]
        try:
            subprocess.run(argv+[url],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=FETCH_SECONDS+3,check=True)
            with open(path,'rb') as handle:raw=handle.read(MAX_BODY+1)
            return raw.decode('utf8','replace') if len(raw)<=MAX_BODY else None
        except Exception:return None  # noqa: BLE001
        finally:
            try:os.remove(path)
            except Exception:pass  # noqa: BLE001
    def resolve(self,host):
        """The router resolver's IPv4 answer (list, [] = none) or None = no answer."""
        try:
            out=_run(['nslookup',host,'127.0.0.1'],5)
            after=out.split('Name:',1)[-1] if 'Name:' in out else ''
            return [ip for ip in (ipv4(x) for x in re.findall(r'Address(?: [0-9]+)?: ([0-9.]+)',after)) if ip]
        except Exception:return None  # noqa: BLE001
    def uci_set(self,section,option,value):
        try:_run(['uci','set','wireguard.%s.%s=%s'%(section,option,value)],5);return True
        except Exception:return False  # noqa: BLE001
    def uci_commit(self):
        try:_run(['uci','commit','wireguard'],8);return True
        except Exception:return False  # noqa: BLE001



# ---------------------------------------------------------------------------------------------------------------------------
# verification and correction
# ---------------------------------------------------------------------------------------------------------------------------
def _proofs(system,cands):
    """{name: {'pub','station'} or None} for the candidates: the flash cache first, else ONE country list per country (one bounded query
    through the first channel that answers; the country map is cached 30 days). Never raises."""
    cache=_read(PROOF_PATH) or {}
    ok=cache.get('v')==1
    entries=cache.get('entries') if ok and isinstance(cache.get('entries'),dict) else {}
    cmap=cache.get('countries') if ok and isinstance(cache.get('countries'),dict) else {}
    wall=_wall();out={};need={};dirty=False
    for cand in cands:
        name=cand['name'];hit=entries.get(name)
        if isinstance(hit,dict) and valid_pub(hit.get('pub')) and type(hit.get('at')) is int and 0<=wall-hit['at']<=PROOF_MAX_AGE:
            out[name]={'pub':hit['pub'],'station':hit.get('station')}
        elif cand['proof']=='nordvpn' and country_code(name):need.setdefault(country_code(name),[]).append(name)
        else:out[name]=None
    channels=system.channels() if need else []
    def get(url):
        for channel in channels:
            body=system.fetch(url,channel)
            if body is not None:return body
        return None
    mapping=cmap.get('map') if type(cmap.get('at')) is int and 0<=wall-cmap['at']<=COUNTRIES_MAX_AGE and isinstance(cmap.get('map'),dict) else None
    for code in sorted(need):
        if mapping is None or code not in mapping:
            body=get(COUNTRIES_URL);fresh=parse_nordvpn_countries(body) if body is not None else None
            if fresh is not None:mapping=fresh;cmap={'at':int(wall),'map':fresh};dirty=True
        cid=mapping.get(code) if mapping else None
        body=get(SERVERS_URL%cid) if type(cid) is int else None
        found=parse_nordvpn_servers(body) if body is not None else None
        for name in need[code]:
            rec=found.get(name) if found else None
            out[name]=rec
            if rec is not None:
                entries[name]={'pub':rec['pub'],'station':rec['station'],'at':int(wall)};dirty=True
    if dirty:
        keep=dict(sorted(entries.items(),key=lambda kv:kv[1].get('at',0))[-32:])
        _write(PROOF_PATH,{'v':1,'entries':keep,'countries':cmap})
    return out


def _backup(section,options):
    data=_read(BACKUP_PATH) or {}
    items=data.get('items') if isinstance(data.get('items'),list) else []
    items.append({'peer':section,'wall':int(_wall()),'options':options})
    return _write(BACKUP_PATH,{'v':1,'items':items[-BACKUP_KEEP:]})


def _last_backup(section):
    items=(_read(BACKUP_PATH) or {}).get('items')
    for item in reversed(items if isinstance(items,list) else []):
        if isinstance(item,dict) and item.get('peer')==section and isinstance(item.get('options'),dict):return item['options']
    return None


def _restore(system,section,options):
    ok=True
    for opt,value in options.items():
        if opt not in ('end_point','end_point_ip'):continue
        ok=(system.uci_set(section,opt,value) if value else True) and ok
    return system.uci_commit() and ok


def _correct(system,state,section,cand,station,opts,now):
    """Backup, uci set, commit; then the activity rule. Returns the status string."""
    if state['fixes']>=MAX_FIX_PER_BOOT:return 'LIMIT'
    saved={k:opts[k] for k in ('name','end_point','end_point_ip','public_key') if k in opts}
    if not _backup(section,saved):return 'BACKUP_FAILED'
    new_ep='%s:%d'%(cand['name'],cand['port'])
    ok=system.uci_set(section,'end_point',new_ep)
    if ok and opts.get('end_point_ip'):ok=system.uci_set(section,'end_point_ip','%s:%d'%(station,cand['port']))
    if not (ok and system.uci_commit()):
        _restore(system,section,saved);return 'UCI_FAILED'
    state['fixes']+=1
    _log('WG-ENDPOINT-CORRECTED: %s %s -> %s (key proven by the provider database)'%(section,cand['host'],new_ep))
    _notice('WG-ENDPOINT-CORRECTED',state,section+'|'+new_ep,peer=section,name=cand['name'],old=cand['host'],new=new_ep)
    act=system.peer_interface(section)
    if act and act.get('up') is True and not system.handshake_fresh(act['interface']):
        items=_pending_items();items[section]={'interface':act['interface'],'wall':int(_wall())}
        if _pending_store(items):
            state['pdl'][section]=now+HANDSHAKE_WAIT
            _log('WG-ENDPOINT-CORRECTED: %s waits for a handshake with the new address (%d s); no restart by us'%(act['interface'],HANDSHAKE_WAIT))
            return 'CORRECTED_PENDING'
    return 'CORRECTED'


def _pending_items():
    items=(_read(PENDING_PATH) or {}).get('items')
    out={}
    if isinstance(items,dict):
        for k,v in items.items():
            if isinstance(k,str) and _SECTION.match(k) and isinstance(v,dict) and isinstance(v.get('interface'),str) and _IFACE.match(v['interface']):
                out[k]={'interface':v['interface'],'wall':v.get('wall') if type(v.get('wall')) is int else 0}
    return out


def _pending_store(items):
    if not items:
        try:os.remove(PENDING_PATH)
        except FileNotFoundError:pass
        except Exception:return False  # noqa: BLE001
        return True
    return _write(PENDING_PATH,{'v':1,'items':items})


def _blocked_items(wall=None):
    """a12-60: {section: wall time} of the peers whose correction was rolled back, still inside BLOCK_SECONDS (a record from the
    future by more than BLOCK_SECONDS - a clock that was reset - is dropped as well)."""
    wall=_wall() if wall is None else wall
    items=(_read(BLOCKED_PATH) or {}).get('items')
    out={}
    if isinstance(items,dict):
        for k,v in items.items():
            if isinstance(k,str) and _SECTION.match(k) and type(v) is int and -BLOCK_SECONDS<wall-v<BLOCK_SECONDS:out[k]=v
    return out


def _blocked_store(items):
    if len(items)>BLOCK_KEEP:items=dict(sorted(items.items(),key=lambda kv:kv[1])[-BLOCK_KEEP:])
    if not items:
        try:os.remove(BLOCKED_PATH)
        except FileNotFoundError:pass
        except Exception:return False  # noqa: BLE001
        return True
    return _write(BLOCKED_PATH,{'v':1,'items':items})


def _check_pending(system,state,now):
    """The pending records on flash (this boot's and a previous boot's): handshake -> clear; none after HANDSHAKE_WAIT -> uci rollback."""
    items=_pending_items();changed=False
    for section in sorted(items):
        rec=items[section]
        deadline=state['pdl'].setdefault(section,now+HANDSHAKE_WAIT)  # a record of a previous boot: the wait starts at the first look
        if system.handshake_fresh(rec['interface']):
            _log('WG-ENDPOINT-CORRECTED: %s has a handshake after the correction'%rec['interface'])
            del items[section];state['pdl'].pop(section,None);changed=True;continue
        if now<deadline:continue
        old=_last_backup(section)
        del items[section];state['pdl'].pop(section,None);changed=True
        state['blocked']=(state['blocked']+[section])[-32:]
        stamp=int(_wall());held=_blocked_items(stamp);held[section]=stamp;_blocked_store(held)  # a12-60: durable, 24 h
        if old is not None and _restore(system,section,old):
            _log('WG-ENDPOINT-ROLLBACK: %s no handshake within %d s, the previous address is back in uci (GL picks it at its next restart)'%(rec['interface'],HANDSHAKE_WAIT))
            _notice('WG-ENDPOINT-ROLLBACK',state,section,peer=section,interface=rec['interface'])
        else:
            _log('WG-ENDPOINT-ROLLBACK: %s no handshake and the backup could not be restored'%rec['interface'])
            _notice('WG-ENDPOINT-ROLLBACK',state,section,peer=section,interface=rec['interface'],failed=True)
    if changed:_pending_store(items)
    return items


def tick(system=None,busy=None):
    """One pass from the supervisor's idle loop. Returns a short status. Never raises.
    busy: a callable returning False when nothing else changes the tunnels (no pair transaction or journal, no GL tunnel switch); True or
    an error -> 'BUSY' and nothing is written (the next pass retries).
    OFF | BUSY | SKIP | NONE | WAIT | DONE (an action or a report happened) | ERROR"""
    try:
        if ENABLED is not True:return 'OFF'
        system=system or System()
        now=_now()
        state=_state()
        sig=system.config_sig()
        sig_list=list(sig) if sig is not None else None
        same=state.get('sig')==sig_list  # no config file (None == None) is throttled by 'next' too
        had=bool(_pending_items())
        if same and now<state.get('next',0) and not had:return 'SKIP'  # the cheap path: nothing to do, no busy check
        if busy is not None:
            try:
                if busy() is not False:return 'BUSY'
            except Exception:return 'BUSY'  # noqa: BLE001
        pending=_check_pending(system,state,now)
        if had or pending:_write(STATE_PATH,state)
        if same and now<state.get('next',0):return 'SKIP'
        peers=system.peers()
        if peers is None:
            state['sig']=sig_list;state['next']=now+IDLE_EVERY;_write(STATE_PATH,state);return 'ERROR'
        held=_blocked_items()
        cands=[(s,c) for s,o in sorted(peers.items()) for c in [classify(o)] if c and s not in state['blocked'] and s not in held and s not in pending]
        state['sig']=sig_list
        if not cands:
            state['next']=now+IDLE_EVERY;_write(STATE_PATH,state);return 'NONE'
        allowed=system.allowed() is True
        result='WAIT';wait=[]
        proofs=_proofs(system,[c for _,c in cands]) if allowed else {}
        for section,cand in cands:
            opts=peers[section]
            key=section+'|'+cand['host']
            _notice('WG-ENDPOINT-POOL-KEY-MISMATCH',state,key,peer=section,name=cand['name'],host=cand['host'])
            _log('WG-ENDPOINT-POOL-KEY-MISMATCH: %s name %s but end_point is the pool %s'%(section,cand['name'],cand['host']))
            if not allowed:continue
            rec=proofs.get(cand['name'])
            verdict,station=proof_verdict(rec,cand['pub'],system.resolve(cand['name']) if rec else None)
            if verdict!='MATCH':
                back=state['unv'].get(section,{}).get('back',BACKOFF_FIRST)
                state['unv'][section]={'back':min(BACKOFF_MAX,back*2)}
                wait.append(back)
                _log('WG-ENDPOINT-UNVERIFIED: %s %s not changed (%s)'%(section,cand['name'],verdict))
                _notice('WG-ENDPOINT-UNVERIFIED',state,key,peer=section,name=cand['name'],reason=verdict)
                result='DONE';continue
            state['unv'].pop(section,None)
            status=_correct(system,state,section,cand,station,opts,now)
            result='DONE'
            if status in ('LIMIT','BACKUP_FAILED','UCI_FAILED'):
                _log('WG-ENDPOINT-UNVERIFIED: %s %s not changed (%s)'%(section,cand['name'],status))
                _notice('WG-ENDPOINT-UNVERIFIED',state,key,peer=section,name=cand['name'],reason=status)
            fresh=system.config_sig();state['sig']=list(fresh) if fresh is not None else None  # our own commit changed it
        state['next']=now+(max(MIN_EVERY,min(wait)) if wait else MIN_EVERY if allowed else IDLE_EVERY)
        _write(STATE_PATH,state)
        return result
    except Exception:return 'ERROR'  # noqa: BLE001


# ---------------------------------------------------------------------------------------------------------------------------
# Telegram: the notices of the RAM ring (items without 'sent'), one message per round; telegram_report.wg_endpoint_notice sends them
# ---------------------------------------------------------------------------------------------------------------------------
TEXT={
    'WG-ENDPOINT-POOL-KEY-MISMATCH':(
        'The WireGuard server %(name)s in GL has a pool address (%(host)s) but the key of that one server: the handshake can fail.',
        'WireGuard-сервер %(name)s в GL записан с адресом пула (%(host)s), а ключ у него от одного сервера: рукопожатие может не проходить.'),
    'WG-ENDPOINT-CORRECTED':(
        'The address of %(name)s was corrected from %(old)s to %(new)s (the key was proven by the provider database). Nothing to do.',
        'Адрес %(name)s исправлен с %(old)s на %(new)s (ключ подтверждён базой провайдера). Делать ничего не нужно.'),
    'WG-ENDPOINT-UNVERIFIED':(
        'The address of %(name)s was NOT changed: no proof (%(reason)s). Allow the correction in the settings or fix the address by hand.',
        'Адрес %(name)s НЕ изменён: нет подтверждения (%(reason)s). Разрешите исправление в настройках или поправьте адрес вручную.'),
    'WG-ENDPOINT-ROLLBACK':(
        'The correction was rolled back: %(interface)s got no handshake, the previous address is back. Check the server in GL.',
        'Исправление отменено: у %(interface)s нет рукопожатия, прежний адрес возвращён. Проверьте сервер в GL.'),
    # a12-63 (F2): the notices of fw_zone_restore travel in this same RAM ring
    'FW3-TUNNEL-ZONE-MISSING':(
        'GL firewall settings have no zone for the tunnel %(interface)s. Recreate the line in GL (GL panel -> VPN: delete the tunnel and add it again), or turn on «Restore a missing GL firewall zone» in the product settings.',  # a12-103: no Auto advice (Auto is off, VPN-INST-187)
        'В настройках брандмауэра GL нет зоны для туннеля %(interface)s. Пересоздайте линию в GL (панель GL -> VPN: удалите туннель и добавьте заново) или включите в настройках продукта «Восстанавливать недостающую зону брандмауэра GL».'),
    'FW3-TUNNEL-ZONE-RESTORED':(
        'The firewall zone of the tunnel %(interface)s was recreated from %(name)s (backup on flash). Nothing to do.',
        'Зона брандмауэра для туннеля %(interface)s создана заново по образцу %(name)s (резервная копия на флеш). Делать ничего не нужно.')}


def _line(code,lang):
    try:
        import errdb
        return errdb.code_line(code,lang)
    except Exception:return code


def _safe(item,key):
    value=item.get(key)
    return value if isinstance(value,str) and re.fullmatch(r'[A-Za-z0-9._:-]{1,80}',value) else '?'


# a12-103 (owner 28.11.2026 «Telegram по режиму»): in «Свой VPN» the module runs the VPN and GL's own VPN client is off - a GL-config notice
# says so: FW3-TUNNEL-ZONE-MISSING has its own text (the current internet does not use the zone; it matters for the return to GL), the
# other codes get OWN_NOTE after their text. In a transition (enabling / returning / the block waits for GL's VPN / unknown) the sender
# (telegram_report.wg_endpoint_notice) sends none of them. Lua twin: the same tables.
OWN_TEXT={
    'FW3-TUNNEL-ZONE-MISSING':(
        'GL firewall settings have no zone for the tunnel %(interface)s. Now «Own VPN» runs the VPN: the current internet does not use this zone. It matters for the return to GL: before «Give control back to GL» recreate the line in GL (GL panel -> VPN) or turn on «Restore a missing GL firewall zone» in the product settings.',
        'В настройках брандмауэра GL нет зоны для туннеля %(interface)s. Сейчас VPN ведёт «Свой VPN»: текущий интернет эту зону не использует. Она нужна для возврата на GL: перед «Вернуть управление GL» пересоздайте линию в GL (панель GL -> VPN) или включите в настройках продукта «Восстанавливать недостающую зону брандмауэра GL».')}
OWN_NOTE=(' Now «Own VPN» runs the VPN: this concerns only the GL settings and matters after the return to GL.',
          ' Сейчас VPN ведёт «Свой VPN»: это касается только настроек GL и важно после возврата на GL.')


def telegram_text(item,lang,mode=None):
    """One message of one notice: lang 'ru' / 'en', else EN, a blank line, RU. Only validated names go into the text. mode (a12-103,
    tg_mode.mode_class): 'own' -> the «Свой VPN» wording (OWN_TEXT / OWN_NOTE), anything else -> TEXT."""
    code=item.get('code')
    if code not in TEXT:return None
    fields={k:_safe(item,k) for k in ('name','host','old','new','reason','interface')}
    def block(l):
        i=0 if l=='en' else 1
        if mode=='own':
            body=OWN_TEXT[code][i]%fields if code in OWN_TEXT else TEXT[code][i]%fields+OWN_NOTE[i]
        else:body=TEXT[code][i]%fields
        return '%s\n%s'%(_line(code,l),body)
    if lang in ('ru','en'):return block(lang)
    return block('en')+'\n\n'+block('ru')


def pending_notice():
    """The oldest notice not yet sent: (index, item) or None. Read-only."""
    items=(_read(NOTICES_PATH) or {}).get('items')
    for index,item in enumerate(items if isinstance(items,list) else []):
        if isinstance(item,dict) and item.get('sent') is not True and item.get('code') in TEXT:return index,item
    return None


def _same(a,b):
    """a12-103 (review X1): the identity of a ring entry = code + key + creation second (every producer writes all three)."""
    return isinstance(a,dict) and isinstance(b,dict) and all(a.get(k)==b.get(k) for k in ('code','key','at'))


def mark_sent(index,item=None):
    """Marks the notice sent. With item (a12-103, review X1): the ring is read again and the entry is found by its identity (_same),
    because another process appends and trims the ring (NOTICE_KEEP) during the send - the index may name another notice by then;
    an entry that is gone is a no-op (False). Without item: the former index form. Lua twin: mark_sent(index, item)."""
    data=_read(NOTICES_PATH) or {}
    items=data.get('items')
    if not isinstance(items,list):return False
    if item is not None:
        index=next((i for i,x in enumerate(items) if _same(x,item)),None)
        if index is None:return False
    if not 0<=index<len(items) or not isinstance(items[index],dict):return False
    items[index]['sent']=True
    return _write(NOTICES_PATH,{'v':1,'items':items})
