# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
'''Plain OpenWrt owned lanes (R31, part A): the pure lane model on nftables + ip rules + netifd.

Lua twin: lua/plain_lanes.lua (shared cases router/tests/plain_lanes_cases.json). No I/O. Only integer arithmetic and plain
string scans (no regex, no bit operators, no big integers, no dict iteration order) so the Lua 5.1 twin mirrors byte for byte.
Marks: lane M_L = n*65536 (mask 0x00ff0000), channel M_c = k*16777216 (mask 0x7f000000); bit 31 and bits 15..0 are never ours.
Every refusal is {code, lane, part}: a code, the lane id and the NAME of the offending field, never its value.

Platform mode "plain Linux/OpenWrt" (owner 09.11.2026): off by default, never used on GL.iNet firmware. Developed and
verified only in emulation; not tested on a real router (tested on a customer's request).
Integration fixes (12.11.2026, R31 review parts D/E): the interfaces of an 'all'/'vlan' lane must be inside lan_ifs; lan_ifs
must not hold a WAN device and no lane tunnel device may be a LAN or WAN device (else every drop would exempt it); a domain
lane needs the owner's accept_residual (strict DNS cannot stop an app with its own DoH to an unlisted address); domain sets
keep their addresses until the lane is removed (no timeout: an expired address would leave the lane while in use).
'''
SCHEMA=1
LANE_CAP=32
CHAN_CAP=127
LANE_MASK=16711680
CHAN_MASK=2130706432
LANE_MASK_HEX='0x00ff0000'
CHAN_MASK_HEX='0x7f000000'
KEEP_HEX='0x8000ffff'
TABLE_LANE=20100
TABLE_CHAN=20200
PRIO_LANE=8000
PRIO_CHAN=9000
PORT_BASE=5300
BH_METRIC=65000
RT_METRIC=10
MAX_ITEMS=256
KINDS=('all','devices','dest','vlan')
CLIENT_KINDS=('all','devices','vlan')
CHARACTERS=('stable','normal','fast')
DNS_MODES=('strict','relaxed')
PROTOCOLS=('wireguard','openvpn')
CANARY='use-application-dns.net'
INV='PLAIN-LANE-INVALID'
LIMIT='PLAIN-LANE-LIMIT'
UNAV='PLAIN-DNS-UNAVAILABLE'
NOSRV='PLAIN-LANE-NO-SERVER'
V6='PLAIN-LANE-V6-UNSAFE'
CONFLICT='PLAIN-TABLE-CONFLICT'
PBR_CONFLICT='LANES-PBR-CONFLICT'
PBR_DEFAULT_MASK='0x00ff0000'  # OpenWrt pbr 1.2.2 (stangri) files/etc/config/pbr: option fw_mask
BESTEFFORT='PLAIN-DOH-BESTEFFORT'
FIELDS={'all':('ifaces',),'vlan':('ifaces',),'devices':('macs','ips','cidrs'),'dest':('ips','cidrs','domainsets')}
RULE_KIND={'all':'all','devices':'devices','dest':'targets','vlan':'vlan'}
DIGITS='0123456789'
HEX='0123456789abcdef'
LOWER='abcdefghijklmnopqrstuvwxyz'
UPPER='ABCDEFGHIJKLMNOPQRSTUVWXYZ'
SET_SPECS={'devs':('ifname',''),'if':('ifname',''),'mac':('ether_addr',''),'src4':('ipv4_addr','interval'),
           'src6':('ipv6_addr','interval'),'dst4_net':('ipv4_addr','interval'),'dst6_net':('ipv6_addr','interval'),
           'dst4_dom':('ipv4_addr',''),'dst6_dom':('ipv6_addr',''),'dns4':('ipv4_addr',''),'dns6':('ipv6_addr','')}
DYN_SETS=('dst4_dom','dst6_dom')  # filled by dnsmasq (nftset); never flushed by a render, saved for the boot restore
SET_ORDER=('devs','if','mac','src4','src6','dst4_net','dst6_net','dst4_dom','dst6_dom','dns4','dns6')


# ---- small string helpers (twin-friendly) ----
def _split(s,sep):
    out=[];cur=''
    for ch in s:
        if ch==sep:
            out.append(cur);cur=''
        else:cur+=ch
    out.append(cur)
    return out


def _all_in(s,chars):
    if s=='':return False
    for ch in s:
        if ch not in chars:return False
    return True


def lower(s):
    out=''
    for ch in s:
        o=ord(ch)
        out+=chr(o+32) if 65<=o<=90 else ch
    return out


def uint(s,maxlen):
    '''A decimal without sign and without leading zeros, or None.'''
    if type(s) is not str or not _all_in(s,DIGITS) or len(s)>maxlen:return None
    if len(s)>1 and s[0]=='0':return None
    return int(s)


def parse_hex(s):
    if type(s) is not str:return None
    if s[:2]=='0x' or s[:2]=='0X':s=s[2:]
    s=lower(s)
    if not _all_in(s,HEX) or len(s)>8:return None
    v=0
    for ch in s:v=v*16+HEX.find(ch)
    return v


def num(v):
    if type(v) is int:return v
    if type(v) is str:return uint(v,9)
    return None


def word(s):
    return type(s) is str and 1<=len(s)<=32 and _all_in(s,LOWER+DIGITS+'_-')


def is_ipv4(s):
    if type(s) is not str:return False
    parts=_split(s,'.')
    if len(parts)!=4:return False
    for p in parts:
        v=uint(p,3)
        if v is None or v>255:return False
    return True


def is_ipv6(s):
    if type(s) is not str or len(s)<2 or len(s)>39:return False
    s=lower(s)
    i=s.find('::')
    if i>=0:
        if s.find('::',i+1)>=0:return False
        head=s[:i];tail=s[i+2:]
        groups=(_split(head,':') if head!='' else [])+(_split(tail,':') if tail!='' else [])
        if len(groups)>7:return False
    else:
        groups=_split(s,':')
        if len(groups)!=8:return False
    for g in groups:
        if not (1<=len(g)<=4 and _all_in(g,HEX)):return False
    return True


def ip_family(s):
    if is_ipv4(s):return 4
    if is_ipv6(s):return 6
    return None


def is_mac(s):
    if type(s) is not str:return False
    parts=_split(lower(s),':')
    if len(parts)!=6:return False
    for p in parts:
        if len(p)!=2 or not _all_in(p,HEX):return False
    return True


def is_domain(s):
    if type(s) is not str or len(s)<3 or len(s)>253:return False
    labels=_split(s,'.')
    if len(labels)<2:return False
    for lab in labels:
        if len(lab)<1 or len(lab)>63 or not _all_in(lab,LOWER+DIGITS+'-'):return False
        if lab[0]=='-' or lab[-1]=='-':return False
    return True


def is_ifname(s):
    return type(s) is not None and type(s) is str and 1<=len(s)<=15 and _all_in(s,LOWER+UPPER+DIGITS+'_.-') and s[0]!='-'


def net_family(s):
    if type(s) is not str:return None
    i=s.find('/')
    a=s if i<0 else s[:i]
    if is_ipv4(a):return 4
    if is_ipv6(a):return 6
    return None


# ---- prefixes: 16-bit groups, so IPv6 needs no big integers ----
def _groups(addr,fam):
    if fam==4:
        o=_split(addr,'.')
        return [int(o[0])*256+int(o[1]),int(o[2])*256+int(o[3])]
    i=addr.find('::')
    if i>=0:
        head=_split(addr[:i],':') if addr[:i]!='' else []
        tail=_split(addr[i+2:],':') if addr[i+2:]!='' else []
        parts=head+['0']*(8-len(head)-len(tail))+tail
    else:parts=_split(addr,':')
    out=[]
    for g in parts:out.append(parse_hex(g))
    return out


def _prefix(s,fam):
    '''(groups, length) of an address or CIDR text; None when malformed, length 0 or host bits set.'''
    i=s.find('/')
    bits=32 if fam==4 else 128
    addr=s if i<0 else s[:i]
    n=bits if i<0 else uint(s[i+1:],3)
    if n is None or n<1 or n>bits:return None
    if not (is_ipv4(addr) if fam==4 else is_ipv6(addr)):return None
    g=_groups(lower(addr),fam)
    for x in range(len(g)):
        kept=min(max(n-16*x,0),16)
        if g[x]%(2**(16-kept))!=0:return None
    return (g,n)


def _overlap(a,b):
    m=min(a[1],b[1])
    for x in range(len(a[0])):
        kept=min(max(m-16*x,0),16)
        d=2**(16-kept)
        if a[0][x]//d!=b[0][x]//d:return False
    return True


def norm_nets(items,fam):
    '''Sorted unique element texts of one family (full-length prefixes written as plain addresses), or None when any item
    is malformed, has host bits, two items overlap, or there are more than MAX_ITEMS.'''
    bits=32 if fam==4 else 128
    seen={};pf=[]
    for s in items:
        p=_prefix(s,fam)
        if p is None:return None
        e=s
        if p[1]==bits and '/' in s:e=s[:s.find('/')]
        if e not in seen:
            seen[e]=True;pf.append(p)
    for i in range(len(pf)):
        for j in range(i+1,len(pf)):
            if _overlap(pf[i],pf[j]):return None
    out=sorted(seen)
    if len(out)>MAX_ITEMS:return None
    return out


def split_nets(items):
    v4=[];v6=[]
    for s in items:
        f=net_family(s)
        if f==4:v4.append(s)
        elif f==6:v6.append(s)
        else:return None
    return (v4,v6)


def elem_key(e):
    '''Comparison key of a set element (IPv6 written in nft canonical-insensitive form, so 2001:db8:0::1 equals 2001:db8::1).'''
    if type(e) is not str:return ''
    i=e.find('/')
    a=e if i<0 else e[:i]
    tail='' if i<0 else e[i:]
    if is_ipv6(a):
        parts=[]
        for g in _groups(lower(a),6):parts.append('%x'%g)
        return ':'.join(parts)+tail
    return lower(e)


# ---- marks, tables, priorities: ONE formula (lane 1 = 0x00010000, channel 1 = 0x01000000) ----
def hex8(v):return '0x%08x'%v


def lane_num(lane_id):
    if type(lane_id) is not str or lane_id[:1]!='L':return None
    n=uint(lane_id[1:],3)
    return n if n is not None and 1<=n<=LANE_CAP else None


def lane_mark(n):return n*65536 if type(n) is int and 1<=n<=127 else None


def chan_mark(k):return k*16777216 if type(k) is int and 1<=k<=CHAN_CAP else None


def lane_field(m):return (m//65536)%256


def chan_field(m):return (m//16777216)%128


def low_bits(m):return m%65536


def top_bit(m):return (m//2147483648)%2


def lane_mark_ok(m):
    return type(m) is int and 0<m<4294967296 and top_bit(m)==0 and chan_field(m)==0 and low_bits(m)==0 and 1<=lane_field(m)<=127


def chan_mark_ok(m):
    return type(m) is int and 0<m<4294967296 and top_bit(m)==0 and lane_field(m)==0 and low_bits(m)==0 and 1<=chan_field(m)<=CHAN_CAP


def lane_rule_matches(mark,n):return type(mark) is int and lane_field(mark)==n


def chan_rule_matches(mark,k):return type(mark) is int and chan_field(mark)==k


def alloc_ok(lane_marks,chan_marks):
    '''False for any hand-made allocation whose fields overlap, repeat or leave our bit ranges.'''
    seen={}
    for m in lane_marks:
        if not lane_mark_ok(m) or m in seen:return False
        seen[m]=True
    for m in chan_marks:
        if not chan_mark_ok(m) or m in seen:return False
        seen[m]=True
    return True


def lane_table(n):return TABLE_LANE+n


def lane_prio(n):return PRIO_LANE+n-1


def chan_table(k):return TABLE_CHAN+k


def chan_prio(k):return PRIO_CHAN+k-1


def dns_port(n):return PORT_BASE+n


# ---- conflicts with foreign ip rules / routes / mwan3 / pbr masks ----
def parse_fwmark(s):
    if type(s) is not str:return None
    i=s.find('/')
    v=parse_hex(s if i<0 else s[:i])
    mk=4294967295 if i<0 else parse_hex(s[i+1:])
    if v is None or mk is None:return None
    return (v,mk)


def rule_fwmark(r):
    '''(value, mask) of one `ip -j rule` row: iproute2 prints "fwmark":"0x10000","fwmask":"0xff0000" as two keys (seen on
    the docker OpenWrt 23.05 bench); a combined "0x10000/0xff0000" text is accepted too. None without a mark.'''
    if type(r) is not dict:return None
    s=r.get('fwmark');mk=r.get('fwmask')
    if type(s) is str and type(mk) is str and s.find('/')<0:s=s+'/'+mk
    return parse_fwmark(s)


def in_range(v,lo,hi):return type(v) is int and lo<=v<=hi


def mask_touches(mk):return (mk//65536)%32768!=0


def own_rule(prio,table,mark,mask,specs):
    for s in specs:
        if s[0]==prio and s[1]==table and s[2]==mark and s[3]==mask:return True
    return False


def foreign_rule(r,specs):
    '''Why one ip rule dict (ip -j rule) is foreign inside our ranges: priority | table | mask | None.'''
    if type(r) is not dict:return None
    prio=num(r.get('priority'));tbl=num(r.get('table'))
    mk=rule_fwmark(r)
    if mk is not None and own_rule(prio,tbl,mk[0],mk[1],specs):return None
    if in_range(prio,8000,8099) or in_range(prio,9000,9199):return 'priority'
    if in_range(tbl,TABLE_LANE,TABLE_CHAN+CHAN_CAP):return 'table'
    if mk is not None and mask_touches(mk[1]):
        if mk[1]==4294967295 and not mask_touches(mk[0]):return None
        return 'mask'
    return None


def _conflict(part):return {'code':CONFLICT,'lane':None,'part':part}


def check_conflicts(lanes,chans,rules,routes,masks):
    '''None or {code PLAIN-TABLE-CONFLICT, part}. lanes: built lanes; chans: channel numbers; rules/routes: ip -j lists of both
    families; masks: {name: hex text} (mwan3 mmx_mask, pbr fw_mask).'''
    specs=[];tables={}
    for p in lanes:
        specs.append((p['prio'],p['table'],p['mark'],LANE_MASK));tables[p['table']]=True
    for k in chans:
        specs.append((chan_prio(k),chan_table(k),chan_mark(k),CHAN_MASK));tables[chan_table(k)]=True
    masks=masks if type(masks) is dict else {}
    for key in sorted(masks):
        v=parse_hex(masks[key])
        if v is not None and mask_touches(v):return _conflict('mask:'+key)
    for r in rules if type(rules) is list else []:
        why=foreign_rule(r,specs)
        if why is not None:return _conflict(why)
    for r in routes if type(routes) is list else []:
        tbl=num(r.get('table')) if type(r) is dict else None
        if in_range(tbl,TABLE_LANE,TABLE_CHAN+CHAN_CAP) and tbl not in tables:return _conflict('table')
    return None


UCI_ON=('1','on','yes','true','enabled')
UCI_OFF=('0','off','no','false','disabled')


def pbr_conflict(info):
    '''a12-70 item 10 (private/ownvpn/VPN-CLIENTS-CODE-LESSONS.ru.md 4.1): None or {code LANES-PBR-CONFLICT, lane None,
    part 'mask:pbr', mask}. OpenWrt pbr (stangri) marks its policies inside fw_mask (default 0x00ff0000 = our lane field)
    and every pbr chain starts with the guard `meta mark & fw_mask != 0 -> return`: with both active the first marker wins
    and the other one's traffic goes the wrong way silently. info = {installed: bool, enabled: uci pbr.config.enabled
    text|None, boot: `/etc/init.d/pbr enabled` succeeded, running: pbr is live now (Nano 4e52c176 X1: its `pbr_*` policy rules
    in the kernel or `/etc/init.d/pbr running`), fw_mask: uci pbr.config.fw_mask text|None}. No package = no conflict; pbr
    switched off (enabled 0/off/..., or unset and not started on boot) and not running = no conflict; an unset/empty fw_mask
    is pbr's default; a mask touching our mark bits (lanes 0x00ff0000, channels 0x7f000000) or an unreadable one = conflict.'''
    if type(info) is not dict or info.get('installed') is not True:return None
    en=info.get('enabled')
    en=lower(en.strip()) if type(en) is str else ''
    if info.get('running') is not True:
        if en in UCI_OFF:return None
        if en not in UCI_ON and info.get('boot') is not True:return None
    raw=info.get('fw_mask')
    raw=raw.strip() if type(raw) is str else ''
    if raw=='':raw=PBR_DEFAULT_MASK
    v=parse_hex(raw)
    if v is not None and not mask_touches(v):return None
    return {'code':PBR_CONFLICT,'lane':None,'part':'mask:pbr','mask':hex8(v) if v is not None else None}


# ---- validation and the built lane ----
def _err(code,lane_id,part):return {'code':code,'lane':lane_id,'part':part}


def _strs(v):
    if v is None:return []
    if type(v) is not list or len(v)>MAX_ITEMS:return None
    out=[]
    for x in v:
        if type(x) is not str:return None
        out.append(lower(x))
    return out


def _ifnames(v):
    if v is None:return []
    if type(v) is not list or len(v)>MAX_ITEMS:return None
    for x in v:
        if not is_ifname(x):return None
    return sorted(set(v))


def _selector(sel,kind,lid,nctx):
    '''-> (fields, err). Fields: ifaces macs src4 src6 net4 net6 doms.'''
    for key in ('macs','ips','cidrs','domainsets','ifaces'):
        v=sel.get(key)
        if v is not None and v!=[] and key not in FIELDS[kind]:return None,_err(INV,lid,'selector.'+key)
    fl={'ifaces':[],'macs':[],'src4':[],'src6':[],'net4':[],'net6':[],'doms':[]}
    if kind=='all' or kind=='vlan':
        v=sel.get('ifaces')
        if v is None and kind=='all':
            fl['ifaces']=nctx['lan_ifs'];return fl,None
        ifs=_ifnames(v)
        if not ifs:return None,_err(INV,lid,'selector.ifaces')
        fl['ifaces']=ifs
        return fl,None
    ips=_strs(sel.get('ips'));cidrs=_strs(sel.get('cidrs'))
    if ips is None or cidrs is None:return None,_err(INV,lid,'selector')
    part=split_nets(ips+cidrs)
    if part is None:return None,_err(INV,lid,'selector.ips')
    a=norm_nets(part[0],4);b=norm_nets(part[1],6)
    if a is None or b is None:return None,_err(INV,lid,'selector.cidrs')
    if kind=='devices':
        macs=_strs(sel.get('macs'))
        if macs is None:return None,_err(INV,lid,'selector.macs')
        if not macs:
            # a device named only by an IPv4 or only by an IPv6 literal cannot be tied to its other family
            return None,_err(V6 if (ips or cidrs) else INV,lid,'selector.macs')
        for x in macs:
            if not is_mac(x):return None,_err(INV,lid,'selector.macs')
        fl['macs']=sorted(set(macs));fl['src4']=a;fl['src6']=b
        return fl,None
    doms=_strs(sel.get('domainsets'))
    if doms is None:return None,_err(INV,lid,'selector.domainsets')
    for d in doms:
        if not is_domain(d):return None,_err(INV,lid,'selector.domainsets')
    if not (a or b or doms):return None,_err(INV,lid,'selector')
    fl['net4']=a;fl['net6']=b;fl['doms']=sorted(set(doms))
    return fl,None


def _chain(lane,servers,lid):
    '''-> (chain rows, devices, err).'''
    ch=lane.get('chain')
    if type(ch) is not dict:return None,None,_err(NOSRV,lid,'chain')
    rows=[];devs=[]
    for key in ('p1','p2'):
        part=ch.get(key)
        if part is None:continue
        if type(part) is not dict or part.get('protocol') not in PROTOCOLS or type(part.get('servers')) is not list:
            return None,None,_err(INV,lid,'chain.'+key)
        for sid in part['servers']:
            sv=servers.get(sid) if type(sid) is str else None
            if type(sv) is not dict or sv.get('protocol')!=part['protocol']:return None,None,_err(NOSRV,lid,'chain.'+key)
            d=server_dev(sv)
            if d is None:return None,None,_err(NOSRV,lid,'chain.'+key)
            devs.append(d)
        rows.append({'position':len(rows)+1,'protocol':part['protocol'],'servers':list(part['servers'])})
    if not devs:return None,None,_err(NOSRV,lid,'chain')
    return rows,sorted(set(devs)),None


def server_dev(server):
    '''The device of a server (the oifname of its traffic): 'device' when given (an OpenVPN tun_<name>), else the
    WireGuard interface hw<n> or the OpenVPN instance hso<n> (our own channels name the device after it).'''
    if type(server) is not dict:return None
    d=server.get('device')
    if d is None:d=server.get('iface') if server.get('protocol')=='wireguard' else server.get('instance')
    return d if is_ifname(d) else None


def server_iface(server):
    '''The netifd interface of a server (the interface of its uci routes): 'iface' when given, else its device.'''
    if type(server) is not dict:return None
    d=server.get('iface')
    if d is None:d=server_dev(server)
    return d if is_ifname(d) else None


def build_lane(lane,servers,nctx):
    '''One owner lane record -> (built lane, None) or (None, {code, lane, part}). Pure; nothing is written.'''
    if type(lane) is not dict:return None,_err(INV,None,'lane')
    lid=lane.get('lane_id');n=lane_num(lid)
    if n is None:return None,_err(INV,None,'lane_id')
    character=lane.get('character','normal')
    if character not in CHARACTERS:return None,_err(INV,lid,'character')
    pr=lane.get('priority',n)
    if type(pr) is not int or pr<0 or pr>9999:return None,_err(INV,lid,'priority')
    mode=lane.get('dns_mode','strict')
    if mode not in DNS_MODES:return None,_err(INV,lid,'dns_mode')
    purpose=lane.get('purpose','')
    if type(purpose) is not str or len(purpose)>64:return None,_err(INV,lid,'purpose')
    sel=lane.get('selector')
    if type(sel) is not dict or sel.get('kind') not in KINDS:return None,_err(INV,lid,'selector.kind')
    kind=sel['kind']
    fl,err=_selector(sel,kind,lid,nctx)
    if err is not None:return None,err
    if kind=='all' or kind=='vlan':
        for i in fl['ifaces']:
            if i not in nctx['lan_ifs']:return None,_err(INV,lid,'selector.ifaces')
    if fl['doms'] and lane.get('accept_residual') is not True:return None,_err(BESTEFFORT,lid,'accept_residual')
    dns=lane.get('dns')
    res=_strs(dns.get('resolvers')) if type(dns) is dict else []
    if res is None:return None,_err(INV,lid,'dns.resolvers')
    d4=[];d6=[]
    for r in res:
        f=ip_family(r)
        if f==4:d4.append(r)
        elif f==6:d6.append(r)
        else:return None,_err(INV,lid,'dns.resolvers')
    d4=sorted(set(d4));d6=sorted(set(d6))
    if (kind in CLIENT_KINDS or fl['doms']) and not d4 and not d6:return None,_err(UNAV,lid,'resolvers')
    zone=dns.get('zone','lan') if type(dns) is dict else 'lan'
    if not word(zone):return None,_err(INV,lid,'dns.zone')
    rows,devs,err=_chain(lane,servers,lid)
    if err is not None:return None,err
    for d in devs:
        if d in nctx['lan_ifs'] or d in nctx['wan_ifs']:return None,_err(INV,lid,'chain')
    mk=lane_mark(n)
    return {'id':lid,'n':n,'kind':kind,'priority':pr,'character':character,'purpose':purpose,'dns_mode':mode,'zone':zone,
            'mark':mk,'mark_hex':hex8(mk),'table':lane_table(n),'prio':lane_prio(n),'port':dns_port(n),'devs':devs,
            'ifaces':fl['ifaces'],'macs':fl['macs'],'src4':fl['src4'],'src6':fl['src6'],'net4':fl['net4'],'net6':fl['net6'],
            'doms':fl['doms'],'dns4':d4,'dns6':d6,'chain':rows,'best_effort':kind=='dest' and len(fl['doms'])>0},None


def norm_ctx(ctx):
    '''Router-wide inputs: lan_ifs, wan_ifs (default-route and wan-zone devices), doh4/doh6 (known DoH endpoints), chans
    (channel numbers), caps, main_upstreams.'''
    ctx=ctx if type(ctx) is dict else {}
    ifs=_ifnames(ctx.get('lan_ifs'))
    if not ifs:return None,_err(INV,None,'lan_ifs')
    wan=_ifnames(ctx.get('wan_ifs'))
    if wan is None:return None,_err(INV,None,'wan_ifs')
    for i in ifs:
        if i in wan:return None,_err(INV,None,'lan_ifs')
    out={'lan_ifs':ifs,'wan_ifs':wan,'caps':ctx.get('caps') if type(ctx.get('caps')) is dict else {}}
    for key,fam in (('doh4',4),('doh6',6)):
        v=_strs(ctx.get(key))
        v=norm_nets(v,fam) if v is not None else None
        if v is None:return None,_err(INV,None,key)
        out[key]=v
    ch=ctx.get('chans')
    ch=[] if ch is None else ch
    if type(ch) is not list or len(ch)>CHAN_CAP:return None,_err(INV,None,'chans')
    for k in ch:
        if chan_mark(k) is None:return None,_err(INV,None,'chans')
    out['chans']=sorted(set(ch))
    up=_strs(ctx.get('main_upstreams'))
    if up is None:return None,_err(INV,None,'main_upstreams')
    out['main_upstreams']=up
    return out,None


def strict_doh(ps):
    for p in ps:
        if p['doms'] and p['dns_mode']=='strict':return True
    return False


def check_dns(ps,nctx):
    '''PLAIN-DNS-UNAVAILABLE when a capability is missing or a lane resolver collides with another lane or the main upstream.'''
    caps=nctx['caps'];used={}
    for a in nctx['main_upstreams']:used[a]='main'
    for p in ps:
        need=[]
        if p['kind'] in CLIENT_KINDS:need=['multi_instance','nat_redirect','zone']
        if p['doms']:need=need+['nftset','nat_redirect','zone']
        for c in need:
            if caps.get(c) is not True:return _err(UNAV,p['id'],c)
        for r in p['dns4']+p['dns6']:
            if r in used:return _err(UNAV,p['id'],'resolvers')
            used[r]=p['id']
    if strict_doh(ps) and not nctx['doh4'] and not nctx['doh6']:return _err(UNAV,None,'doh_list')
    return None


def build(lanes,servers,ctx):
    '''Owner lanes -> ({lanes: built, sorted by (priority, n), lan_ifs, doh4, doh6, chans, strict, domain}, None) or (None, err).'''
    nctx,err=norm_ctx(ctx)
    if err is not None:return None,err
    if type(lanes) is not list or len(lanes)>LANE_CAP:return None,_err(LIMIT,None,'lanes')
    servers=servers if type(servers) is dict else {}
    out=[];seen={};dom={}
    for lane in lanes:
        p,err=build_lane(lane,servers,nctx)
        if err is not None:return None,err
        if p['n'] in seen:return None,_err(INV,p['id'],'lane_id')
        seen[p['n']]=True
        for d in p['doms']:
            if d in dom:return None,_err(INV,p['id'],'selector.domainsets')
            dom[d]=True
        out.append(p)
    out.sort(key=lambda p:(p['priority'],p['n']))
    err=check_dns(out,nctx)
    if err is not None:return None,err
    domain=False
    for p in out:
        if p['doms']:domain=True
    return {'lanes':out,'lan_ifs':nctx['lan_ifs'],'wan_ifs':nctx['wan_ifs'],'doh4':nctx['doh4'],'doh6':nctx['doh6'],'chans':nctx['chans'],
            'strict':strict_doh(out),'domain':domain},None


# ---- selector expressions: the ONLY source of mark rules, drops, DNS redirects and verify ----
def sel_exprs(p):
    n=p['n'];k=p['kind'];out=[]
    if k=='all' or k=='vlan':
        out.append('iifname @L%d_if'%n)
    elif k=='devices':
        out.append('ether saddr @L%d_mac'%n)
        if p['src4']:out.append('ip saddr @L%d_src4'%n)
        if p['src6']:out.append('ip6 saddr @L%d_src6'%n)
    else:
        if p['net4']:out.append('ip daddr @L%d_dst4_net'%n)
        if p['net6']:out.append('ip6 daddr @L%d_dst6_net'%n)
        if p['doms']:
            out.append('ip daddr @L%d_dst4_dom'%n)
            out.append('ip6 daddr @L%d_dst6_dom'%n)
    return out


def lane_set_elems(p):
    out={'devs':p['devs']};k=p['kind']
    if k=='all' or k=='vlan':out['if']=p['ifaces']
    if k=='devices':
        out['mac']=p['macs'];out['src4']=p['src4'];out['src6']=p['src6']
    if k=='dest':
        out['dst4_net']=p['net4'];out['dst6_net']=p['net6']
        if p['doms']:
            out['dst4_dom']=[];out['dst6_dom']=[]
    if p['dns4'] or p['dns6']:
        out['dns4']=p['dns4'];out['dns6']=p['dns6']
    return out


def lane_sets(p):
    el=lane_set_elems(p);out=[]
    for suf in SET_ORDER:
        if suf in el:
            out.append({'name':'L%d_%s'%(p['n'],suf),'type':SET_SPECS[suf][0],'flags':SET_SPECS[suf][1],
                        'elems':el[suf],'dyn':suf in DYN_SETS})
    return out


# ---- DNS (dnsmasq via uci): lane instances, domain lines, canary ----
def domain_entries(ps):
    '''server=/dom/resolver lines of every domain lane (also fed to lane instances, so a client of an all/devices/vlan lane
    still resolves a domain lane's names through that lane).'''
    srv=[]
    for p in ps:
        for d in p['doms']:
            for r in p['dns4']+p['dns6']:srv.append('/%s/%s'%(d,r))
    return srv


def ipset_sections(ps):
    '''dnsmasq nftset through OpenWrt `config ipset` sections (the init script writes nftset= lines from them; a raw
    "list nftset" on a dnsmasq section is ignored - docker OpenWrt 23.05 bench): one section per domain lane and family,
    without "instance", so the main and every lane instance fill the sets.'''
    out=[]
    for p in ps:
        if not p['doms']:continue
        for f in (4,6):
            out.append({'section':'hs_L%d_%d'%(p['n'],f),'type':'ipset','options':[['table','homensai'],['table_family','inet'],['family',str(f)]],
                        'lists':[['name',['L%d_dst%d_dom'%(p['n'],f)]],['domain',list(p['doms'])]]})
    return out


def render_dns(m):
    ps=m['lanes'];srv=domain_entries(ps);dom=len(srv)>0
    inst=[]
    for p in ps:
        if p['kind'] not in CLIENT_KINDS:continue
        opts=[['port',str(p['port'])],['noresolv','1'],['nonwildcard','0'],['leasefile','/tmp/hs_L%d.leases'%p['n']],['cachesize','1000']]
        lists=[['server',p['dns4']+p['dns6']+srv]]
        if dom:lists.append(['address',['/'+CANARY+'/']])
        inst.append({'section':'hs_L%d'%p['n'],'type':'dnsmasq','options':opts,'lists':lists})
    main={'lists':[]}
    if dom:main['lists']=[['server',list(srv)],['address',['/'+CANARY+'/']]]
    return {'instances':inst,'ipsets':ipset_sections(ps),'main':main}


def dns_flat(r):
    out=[]
    for i in r['instances']+r['ipsets']:
        for k,v in i['options']:out.append('%s.%s=%s'%(i['section'],k,v))
        for k,vs in i['lists']:
            for v in vs:out.append('%s.%s+=%s'%(i['section'],k,v))
    for k,vs in r['main']['lists']:
        for v in vs:out.append('main.%s+=%s'%(k,v))
    return sorted(out)


def dns_steps(new,old,main_section='@dnsmasq[0]'):
    '''uci argv lists (no secrets): recreate the lane instances and the ipset sections, del_list the old owned main lines,
    add the new ones, commit. The caller reloads dnsmasq at apply time.'''
    olds=[];steps=[]
    if old is not None:
        for i in old['instances']+old['ipsets']:olds.append(i['section'])
    names=sorted(set(olds+[i['section'] for i in new['instances']+new['ipsets']]))
    for sec in names:steps.append(['uci','-q','delete','dhcp.'+sec])
    for i in new['instances']+new['ipsets']:
        x='dhcp.'+i['section']
        steps.append(['uci','set',x+'='+i['type']])
        for k,v in i['options']:steps.append(['uci','set','%s.%s=%s'%(x,k,v)])
        for k,vs in i['lists']:
            for v in vs:steps.append(['uci','add_list','%s.%s=%s'%(x,k,v)])
    mn='dhcp.'+main_section
    if old is not None:
        for k,vs in old['main']['lists']:
            for v in vs:steps.append(['uci','-q','del_list','%s.%s=%s'%(mn,k,v)])
    for k,vs in new['main']['lists']:
        for v in vs:
            steps.append(['uci','-q','del_list','%s.%s=%s'%(mn,k,v)])
            steps.append(['uci','add_list','%s.%s=%s'%(mn,k,v)])
    steps.append(['uci','commit','dhcp'])
    return steps


def dhcp_unpinned(sections):
    '''(main dnsmasq section name, names of the dhcp sections without option instance) from `uci -X show dhcp` sections.
    OpenWrt hands a dhcp section without "instance" to EVERY dnsmasq instance, so a lane instance would also try to serve
    DHCP and die on the busy port 67 (docker OpenWrt 23.05 bench): those sections are pinned to the main instance while lane
    instances exist (nothing else changes for them).'''
    main=None;names=[]
    for x in (sections if type(sections) is list else []):
        if type(x) is not dict or not word_sec(x.get('.name')):continue
        if x.get('.type')=='dnsmasq' and main is None and not x['.name'].startswith('hs_'):main=x['.name']
        if x.get('.type')=='dhcp' and x.get('instance') is None:names.append(x['.name'])
    return main,sorted(names)


def word_sec(s):
    return type(s) is str and 1<=len(s)<=64 and _all_in(s,LOWER+UPPER+DIGITS+'_')


def pin_steps(names,main):
    if not word_sec(main):return []
    s=[['uci','set','dhcp.%s.instance=%s'%(n,main)] for n in names if word_sec(n)]
    return s+[['uci','commit','dhcp']] if s else []


def unpin_steps(names):
    s=[['uci','-q','delete','dhcp.%s.instance'%n] for n in names if word_sec(n)]
    return s+[['uci','commit','dhcp']] if s else []


# ---- uci / runtime steps for routes, rules and the lane DNS port (argv lists, never a shell string) ----
def _sec(name,typ,opts):
    out=[['uci','-q','delete',name],['uci','set',name+'='+typ]]
    for k,v in opts:out.append(['uci','set','%s.%s=%s'%(name,k,v)])
    return out


def route_steps(p):
    '''Persistent fail-closed part of a lane: blackhole v4+v6 in its table and the fwmark rules v4+v6. Never a default route.'''
    n=p['n'];t=str(p['table']);mk=p['mark_hex']+'/'+LANE_MASK_HEX;pr=str(p['prio'])
    s=_sec('network.hs_L%d_bh4'%n,'route',[['interface','loopback'],['type','blackhole'],['target','0.0.0.0/0'],['table',t],['metric',str(BH_METRIC)]])
    s+=_sec('network.hs_L%d_bh6'%n,'route6',[['interface','loopback'],['type','blackhole'],['target','::/0'],['table',t],['metric',str(BH_METRIC)]])
    s+=_sec('network.hs_L%d_r4'%n,'rule',[['mark',mk],['lookup',t],['priority',pr]])
    s+=_sec('network.hs_L%d_r6'%n,'rule6',[['mark',mk],['lookup',t],['priority',pr]])
    s.append(['uci','commit','network'])
    return s


def default_steps(p,iface,v6):
    '''The carrying route of a lane (written only by the switch persist step).'''
    if not is_ifname(iface):return []
    n=p['n'];t=str(p['table'])
    s=_sec('network.hs_L%d_default'%n,'route',[['interface',iface],['target','0.0.0.0/0'],['table',t],['metric',str(RT_METRIC)]])
    if v6:s+=_sec('network.hs_L%d_default6'%n,'route6',[['interface',iface],['target','::/0'],['table',t],['metric',str(RT_METRIC)]])
    else:s.append(['uci','-q','delete','network.hs_L%d_default6'%n])
    s.append(['uci','commit','network'])
    return s


def fw_steps(p):
    '''Lets the lane clients reach the lane dnsmasq port (client lanes only), scoped to the lane zone.'''
    if p['kind'] not in CLIENT_KINDS:return []
    s=_sec('firewall.hs_L%d_dns'%p['n'],'rule',[['name','HomenSAI-lane-L%d-dns'%p['n']],['src',p['zone']],['proto','tcp udp'],
                                              ['dest_port',str(p['port'])],['target','ACCEPT']])
    s.append(['uci','commit','firewall'])
    return s


def remove_steps(n):
    s=[]
    for suf in ('bh4','bh6','r4','r6','default','default6'):s.append(['uci','-q','delete','network.hs_L%d_%s'%(n,suf)])
    s.append(['uci','commit','network'])
    s.append(['uci','-q','delete','firewall.hs_L%d_dns'%n])
    s.append(['uci','commit','firewall'])
    return s


def chan_steps(k,iface):
    '''The probe path of one owned channel k (persistent, uci network): table T_c holds the default route through the tunnel
    (netifd adds it only while the tunnel is up) over a blackhole, and the rule by the channel mark. A probe of a down channel
    meets the blackhole, never the WAN.'''
    if chan_mark(k) is None or not is_ifname(iface):return []
    t=str(chan_table(k));mk=hex8(chan_mark(k))+'/'+CHAN_MASK_HEX;pr=str(chan_prio(k))
    s=_sec('network.hs_c%d_bh4'%k,'route',[['interface','loopback'],['type','blackhole'],['target','0.0.0.0/0'],['table',t],['metric',str(BH_METRIC)]])
    s+=_sec('network.hs_c%d_bh6'%k,'route6',[['interface','loopback'],['type','blackhole'],['target','::/0'],['table',t],['metric',str(BH_METRIC)]])
    s+=_sec('network.hs_c%d_rt4'%k,'route',[['interface',iface],['target','0.0.0.0/0'],['table',t],['metric',str(RT_METRIC)]])
    s+=_sec('network.hs_c%d_rt6'%k,'route6',[['interface',iface],['target','::/0'],['table',t],['metric',str(RT_METRIC)]])
    s+=_sec('network.hs_c%d_r4'%k,'rule',[['mark',mk],['lookup',t],['priority',pr]])
    s+=_sec('network.hs_c%d_r6'%k,'rule6',[['mark',mk],['lookup',t],['priority',pr]])
    s.append(['uci','commit','network'])
    return s


def chan_remove_steps(k):
    if chan_mark(k) is None:return []
    s=[]
    for suf in ('bh4','bh6','rt4','rt6','r4','r6'):s.append(['uci','-q','delete','network.hs_c%d_%s'%(k,suf)])
    s.append(['uci','commit','network'])
    return s


ZONE='hs_vpn'


def zone_nets(m,servers,zoned):
    '''The netifd interfaces of every lane server that sit in no firewall zone yet. fw4 forwards LAN traffic only to a zone
    with a forwarding from lan (docker OpenWrt 23.05 bench: a lane routed into a tunnel outside any zone was rejected by
    fw4), so they go into our zone hs_vpn; an interface the owner already put into a zone (often wan) stays there.'''
    zoned=zoned if type(zoned) is list else []
    servers=servers if type(servers) is dict else {}
    out=[]
    for p in m['lanes']:
        for row in p['chain']:
            for sid in row['servers']:
                i=server_iface(servers.get(sid))
                if i is not None and i not in zoned and i not in out:out.append(i)
    return sorted(out)


def zone_src(m):
    out=[]
    for p in m['lanes']:
        if p['zone'] not in out:out.append(p['zone'])
    return sorted(out)


def zone_steps(nets,srcs,old_fwds):
    '''uci firewall: zone hs_vpn (masquerade, input/forward REJECT, output ACCEPT) with `nets`, one forwarding
    hs_vpn_f_<zone> from each lane zone; old forwardings removed first; no nets -> the zone and its forwardings go.'''
    s=[['uci','-q','delete','firewall.'+ZONE]]
    for f in (old_fwds if type(old_fwds) is list else []):
        if type(f) is str and f[:9]=='hs_vpn_f_':s.append(['uci','-q','delete','firewall.'+f])
    if nets:
        s+=_sec('firewall.'+ZONE,'zone',[['name',ZONE],['input','REJECT'],['output','ACCEPT'],['forward','REJECT'],['masq','1'],['mtu_fix','1']])[1:]
        for n in nets:s.append(['uci','add_list','firewall.%s.network=%s'%(ZONE,n)])
        for z in srcs:
            if word(z):s+=_sec('firewall.hs_vpn_f_'+z,'forwarding',[['src',z],['dest',ZONE]])
    s.append(['uci','commit','firewall'])
    return s


def runtime_cmds(p):
    '''Runtime twin of route_steps: the blackhole first, then the rule (an empty table with a rule would fall through to main).'''
    t=str(p['table']);mk=p['mark_hex']+'/'+LANE_MASK_HEX;pr=str(p['prio']);out=[]
    for f in ('-4','-6'):
        out.append(['ip',f,'route','replace','blackhole','default','table',t,'metric',str(BH_METRIC)])
        out.append(['ip',f,'rule','del','priority',pr,'fwmark',mk,'lookup',t])
        out.append(['ip',f,'rule','add','priority',pr,'fwmark',mk,'lookup',t])
    return out


def runtime_remove_cmds(p):
    t=str(p['table']);mk=p['mark_hex']+'/'+LANE_MASK_HEX;pr=str(p['prio']);out=[]
    for f in ('-4','-6'):
        out.append(['ip',f,'rule','del','priority',pr,'fwmark',mk,'lookup',t])
        out.append(['ip',f,'route','flush','table',t])
    return out


# ---- ladder helpers and the GL-shape projection ----
def auto_chain(order,servers):
    '''WireGuard servers = protocol 1, OpenVPN servers = protocol 2, both in the owner order (latency never reorders).'''
    wg=[];ov=[]
    for sid in (order if type(order) is list else []):
        sv=servers.get(sid) if type(servers) is dict else None
        if type(sv) is dict and sv.get('protocol')=='wireguard':wg.append(sid)
        elif type(sv) is dict and sv.get('protocol')=='openvpn':ov.append(sid)
    return {'p1':{'protocol':'wireguard','servers':wg},'p2':{'protocol':'openvpn','servers':ov}}


def notices(p):
    return ['PLAIN-DOH-BESTEFFORT'] if p['best_effort'] else []


def project(m):
    '''The same lane shape the GL branch shows (lane_id, purpose, rule in words, chain, character, priority).'''
    out=[]
    for p in m['lanes']:
        k=p['kind'];frm=0;to=0
        if k=='dest':to=len(p['net4'])+len(p['net6'])+len(p['doms'])
        elif k=='devices':frm=len(p['macs'])
        else:frm=len(p['ifaces'])
        out.append({'lane_id':p['id'],'standard':False,'mode':'plain-owned','purpose':p['purpose'],
                    'rule':{'kind':RULE_KIND[k],'from_count':frm,'to_count':to,'signature':'%s:%d:%d'%(RULE_KIND[k],frm,to)},
                    'chain':p['chain'],'character':p['character'],'priority':p['priority'],'dns_mode':p['dns_mode'],
                    'best_effort':p['best_effort'],'notices':notices(p)})
    return out


def egress(sel_on,rt_on,ks_on,tunnel_up):
    '''Effective egress of a selected source: tunnel | blackhole | drop | direct. sel_on: the selector marks it; rt_on: the lane
    rule+blackhole exist; ks_on: the selector-based drop exists.'''
    if sel_on:
        if rt_on:return 'tunnel' if tunnel_up else 'blackhole'
        return 'drop' if ks_on else 'direct'
    return 'drop' if ks_on else 'direct'
