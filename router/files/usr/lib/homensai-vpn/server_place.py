# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Where a VPN server is: country (city when the provider encodes it) and its real IP address (owner standard
09.11.2026, docs/architecture/SERVER-DISPLAY-2026-11-09.ru.md).

Python counterpart of lua/server_place.lua (shared cases: router/tests/server_place_cases.json, Lua = Python). Every
place a person sees a server shows "Country · City · IP (provider host name)"; the GL id (peer_2006, 40354_2034) only
small and grey. Sources, strongest first:
  host      the provider's host name (de1234.nordvpn.com, de-fra.prod.surfshark.com, de-fra-wg-001 ...): a pattern
            table of providers whose naming is public and stable (from_host);
  provider  GL's own `location` text of the profile when it names a country (from_location);
  rdap      the registration country of the IP address from the official regional Internet registries (RDAP over
            HTTPS: RIPE NCC first, at most two redirects, only to the five RIRs or registro.br). The owner switch
            `server_country_lookup` (default on) allows it; only the server address is sent. The registration country
            may differ from where the machine stands, so it is shown "by registry" and a host-derived country always wins.
The IP is resolved by the router's own resolver (getaddrinfo: the same libc path the measurement's ping and TCP
connect use), the current value each round; several A records: the one in use (the measured or live kernel peer) or
the first, plus "N more". Registry answers live in a small durable cache (CACHE, schema + sha256 envelope, TTL
30 days, failures 6 hours, at most CACHE_MAX entries, LOOKUPS_PER_HOUR across rounds). All of this runs in the
server_pick job (agent.py thread / Lua child), never in the monitor loop, never through the LAN.
"""
import hashlib
import json
import math

PLACES='/usr/lib/homensai-vpn/places.json'
CACHE='/etc/homensai-vpn/server-place.json'
SCHEMA=1
TTL=30*86400
FAIL_TTL=6*3600
CACHE_MAX=128
LOOKUPS_PER_ROUND=3
LOOKUPS_PER_HOUR=12
RESOLVE_MAX=32
RESOLVE_SECONDS=20
RDAP_SECONDS=25
CURL_SECONDS=12
RDAP_START='https://rdap.db.ripe.net/ip/'
RDAP_HOSTS=('rdap.db.ripe.net','rdap.arin.net','rdap.apnic.net','rdap.lacnic.net','rdap.afrinic.net','rdap.registro.br')
RDAP_REDIRECTS=2
MAX_BODY=262144
SOURCES=('host','provider','rdap')
FIELDS=('endpoint_ip','endpoint_more','country','city','place')

_LOWER='abcdefghijklmnopqrstuvwxyz'
_DIGIT='0123456789'


# ---- small text helpers with the same byte rules in Lua -----------------------------------------------------------
def _only(text,chars):return isinstance(text,str) and text!='' and all(c in chars for c in text)
def _letters(text,n):return isinstance(text,str) and len(text)==n and _only(text,_LOWER)
def _digits(text):return _only(text,_DIGIT)


def word(text):
    """ASCII letters and digits only, lower case (bytes >= 128 and punctuation dropped): the matching key of a name."""
    if not isinstance(text,str):return ''
    return ''.join(chr(b) for b in _ascii_lower(text) if 97<=b<=122 or 48<=b<=57)


def _ascii_lower(text):
    """The UTF-8 bytes with only A-Z lowered (Lua string.lower does the same in the C locale)."""
    return bytes(b+32 if 65<=b<=90 else b for b in text.encode('utf-8'))


def ipv4(text):
    """Dotted quad without leading zeros -> the same text, else None."""
    if not isinstance(text,str) or len(text)>15:return None
    parts=text.split('.')
    if len(parts)!=4:return None
    for p in parts:
        if not _digits(p) or len(p)>3 or (len(p)>1 and p[0]=='0') or int(p)>255:return None
    return text


def ipv6(text):
    """A plain IPv6 text (hex digits and colons, at least two colons, <= 39 bytes) in lower case, else None."""
    if not isinstance(text,str) or not 2<=len(text)<=39:return None
    low=text.lower()
    if not _only(low,'0123456789abcdef:') or low.count(':')<2 or ':::' in low:return None
    return low


def address(text):return ipv4(text) or ipv6(text)


def public(ip):
    """Worth a registry question: not private, loopback, link-local, CGNAT, multicast or reserved."""
    if ipv4(ip):
        a,b=[int(x) for x in ip.split('.')[:2]]
        return not (a in (0,10,127) or a>=224 or (a==169 and b==254) or (a==172 and 16<=b<=31) or (a==192 and b==168)
                    or (a==100 and 64<=b<=127))
    low=ipv6(ip)
    return bool(low) and not (low.startswith('fc') or low.startswith('fd') or low.startswith('fe8') or low.startswith('fe9')
                              or low.startswith('fea') or low.startswith('feb') or low.startswith('ff') or low in ('::','::1'))


# ---- the one text source of names: places.json --------------------------------------------------------------------
def load_places(text):
    """places.json -> {'countries','country_aliases','cities','city_aliases','words'} or None when malformed."""
    try:data=json.loads(text) if isinstance(text,str) else None
    except ValueError:return None
    if not isinstance(data,dict) or data.get('schema')!=1:return None
    countries=data.get('countries');cities=data.get('cities')
    if not isinstance(countries,dict) or not isinstance(cities,dict):return None
    for k,v in countries.items():
        if not _letters(k,2) or not isinstance(v,list) or len(v)!=2 or not all(isinstance(x,str) and x for x in v):return None
    for k,v in cities.items():
        if not _letters(k,3) or not isinstance(v,list) or len(v)!=3 or v[0] not in countries:return None
    ca=data.get('country_aliases') or {};ci=data.get('city_aliases') or {}
    if not isinstance(ca,dict) or not isinstance(ci,dict):return None
    words={}
    for k,v in countries.items():words.setdefault(word(v[0]),k)
    for k,v in ca.items():
        if v in countries:words[k]=v
    city_words={}
    for k,v in cities.items():city_words.setdefault(word(v[1]),k)
    for k,v in ci.items():
        if v in cities:city_words[k]=v
    return {'countries':countries,'cities':cities,'country_aliases':{k:v for k,v in ca.items() if v in countries},
            'city_aliases':{k:v for k,v in ci.items() if v in cities},'words':words,'city_words':city_words}


def country(places,code):
    """An ISO code (or a provider's alias such as uk) -> the ISO code of places, else None."""
    if not places or not isinstance(code,str):return None
    code=code.lower()
    if _letters(code,2) and code in places['countries']:return code
    alias=places['country_aliases'].get(code)
    return alias


def country_word(places,text):
    """A written country (English name, alias or ISO code; spaces and case ignored) -> ISO code or None."""
    w=word(text)
    if not places or w=='':return None
    return country(places,w) if len(w)==2 else places['words'].get(w) or places['country_aliases'].get(w)


def city(places,code,cc=None):
    """A provider city code or city word -> the city id of places (its country must be cc when given), else None."""
    if not places or not isinstance(code,str) or code=='':return None
    w=word(code)
    cid=w if w in places['cities'] else places['city_aliases'].get(w) or places['city_words'].get(w)
    if cid is None or (cc is not None and places['cities'][cid][0]!=cc):return None
    return cid


def _place(cc,cid=None):return {'country':cc,'city':cid} if cc else None


# ---- 1. the provider's host name ----------------------------------------------------------------------------------
def _split(label):return label.split('-')


def from_host(places,host):
    """The country (and city) a provider writes into its server host name, or None. Only public, stable namings:
      NordVPN    de1234.nordvpn.com, double VPN ca-us2.nordvpn.com (the exit is the second code);
      Surfshark  de-fra.prod.surfshark.com, de-fra-st001.prod.surfshark.com (country, city code);
      ProtonVPN  node-de-01.protonvpn.net, de-01 / us-ca-01.protonvpn.com, Secure Core ch-de-01 (entry CH/IS/SE, exit second);
      Mullvad    de-fra-wg-001(.relays.mullvad.net), se-sto-ovpn-001, gb-lon-br-001 (country, city code);
      PIA        de-frankfurt.privacy.network, uk-london.privacy.network (country, city word);
      ExpressVPN germany-frankfurt-1-ca-version-2.expressnetw.com, usa-newyork-ca-version-2.expressnetw.com;
      CyberGhost 87-1-de.cg-dialup.net;   IVPN de1.gw.ivpn.net, us-ca1.wg.ivpn.net;
      Windscribe de-016.whiskergalaxy.com, us-central-005.windscribe.com;   PureVPN de2-ovpn-udp.ptoserver.com;
      IPVanish   fra-a01.ipvanish.com (city code -> country);   hide.me de.hideservers.net."""
    if not places or not isinstance(host,str) or len(host)>253 or address(host):return None
    h=_ascii_lower(host).decode('ascii','replace')
    if h.endswith('.'):h=h[:-1]
    if not _only(h,_LOWER+_DIGIT+'.-'):return None
    labels=h.split('.');first=labels[0];dom='.'.join(labels[1:])
    parts=_split(first)
    def cc(x):return country(places,x) if _letters(x,2) else None
    if dom=='nordvpn.com':
        if len(parts)==2 and _letters(parts[0],2) and len(parts[1])>2 and _letters(parts[1][:2],2) and _digits(parts[1][2:]):
            return _place(cc(parts[1][:2]))
        if len(parts)==1 and len(first)>2 and _letters(first[:2],2) and _digits(first[2:]):return _place(cc(first[:2]))
        return None
    if dom=='prod.surfshark.com':
        if len(parts)>=2 and _letters(parts[0],2) and _letters(parts[1],3):
            c=cc(parts[0]);return _place(c,city(places,parts[1],c))
        return None
    if dom in ('protonvpn.net','protonvpn.com'):
        if len(parts)==3 and parts[0]=='node' and _letters(parts[1],2) and _digits(parts[2]):return _place(cc(parts[1]))
        if len(parts)==3 and parts[0] in ('ch','is','se') and _letters(parts[1],2) and _digits(parts[2]):return _place(cc(parts[1]))
        if len(parts)==3 and _letters(parts[0],2) and _letters(parts[1],2) and _digits(parts[2]):return _place(cc(parts[0]))
        if len(parts)==2 and _letters(parts[0],2) and _digits(parts[1]):return _place(cc(parts[0]))
        return None
    if dom in ('relays.mullvad.net','mullvad.net',''):
        kind='-'.join(parts[2:-1]) if len(parts)>=4 else None
        if kind in ('wg','ovpn','br','wg-socks5') and _letters(parts[0],2) and _letters(parts[1],3) and _digits(parts[-1]):
            c=cc(parts[0]);return _place(c,city(places,parts[1],c))
        return None
    if dom=='privacy.network':
        if len(first)>3 and _letters(first[:2],2) and first[2] in '-_':
            c=cc(first[:2]);return _place(c,city(places,first[3:],c))
        return None
    if dom in ('expressnetw.com','expressprovider.com'):
        name=first[:-len('-ca-version-2')] if first.endswith('-ca-version-2') else first
        tokens=[x for x in _split(name) if x!='' and not _digits(x)]
        for k in (3,2,1):
            if len(tokens)>=k:
                c=country_word(places,''.join(tokens[:k]))
                if c:return _place(c,city(places,''.join(tokens[k:]),c) if len(tokens)>k else None)
        return None
    if dom=='cg-dialup.net':
        if len(parts)==3 and _digits(parts[0]) and _digits(parts[1]) and _letters(parts[2],2):return _place(cc(parts[2]))
        return None
    if dom in ('gw.ivpn.net','wg.ivpn.net'):
        if len(parts)==1 and len(first)>2 and _letters(first[:2],2) and _digits(first[2:]):return _place(cc(first[:2]))
        if len(parts)==2 and _letters(parts[0],2) and len(parts[1])>2 and _letters(parts[1][:2],2) and _digits(parts[1][2:]):return _place(cc(parts[0]))
        return None
    if dom in ('whiskergalaxy.com','windscribe.com'):
        if len(parts)>=2 and _letters(parts[0],2) and (_digits(parts[1]) or len(parts)>=3 and _only(parts[1],_LOWER) and _digits(parts[2])):
            return _place(cc(parts[0]))
        return None
    if dom in ('ptoserver.com','pointtoserver.com'):
        if len(parts)>=2 and len(parts[0])>2 and _letters(parts[0][:2],2) and _digits(parts[0][2:]):return _place(cc(parts[0][:2]))
        return None
    if dom=='ipvanish.com':
        if len(parts)==2 and _letters(parts[0],3) and len(parts[1])>1 and _letters(parts[1][:1],1) and _digits(parts[1][1:]):
            cid=city(places,parts[0])
            return _place(places['cities'][cid][0],cid) if cid else None
        return None
    if dom=='hideservers.net':
        return _place(cc(first)) if _letters(first,2) else None
    return None


# ---- 2. GL's own location text ------------------------------------------------------------------------------------
def from_location(places,text):
    """GL's `location` of the profile ("Germany Frankfurt", "United States - New York", "DE") -> place or None. A
    country written out (1-6 words, longest first) or the whole text being an ISO code; a city word of that country."""
    if not places or not isinstance(text,str) or len(text.encode('utf-8'))>64:return None
    raw=''.join(chr(b) if 97<=b<=122 or 48<=b<=57 else ' ' for b in _ascii_lower(text))
    tokens=[x for x in raw.split(' ') if x!='']
    if len(tokens)==1 and _letters(tokens[0],2):return _place(country(places,tokens[0]))
    found=None
    for n in (6,5,4,3,2,1):
        for i in range(0,len(tokens)-n+1):
            joined=''.join(tokens[i:i+n])
            if len(joined)>=3:
                c=places['words'].get(joined) or places['country_aliases'].get(joined)
                if c:found=(c,i,i+n);break
        if found:break
    cid=None
    for n in (3,2,1):
        for i in range(0,len(tokens)-n+1):
            if found and found[1]<i+n and i<found[2]:continue
            joined=''.join(tokens[i:i+n])
            c=places['city_words'].get(joined) or places['city_aliases'].get(joined) if len(joined)>=4 else None
            if c and (found is None or places['cities'][c][0]==found[0]):cid=c;break
        if cid:break
    if found:return _place(found[0],cid)
    return _place(places['cities'][cid][0],cid) if cid else None


def place(places,host,location):
    """{'country','city','place'}: the host name first, then GL's location; nothing known -> all None."""
    p=from_host(places,host)
    if p:return dict(p,place='host')
    p=from_location(places,location)
    if p:return dict(p,place='provider')
    return {'country':None,'city':None,'place':None}


# ---- 3. the registries (RDAP) -------------------------------------------------------------------------------------
def rdap_argv(url):
    """curl for one RDAP request: HTTPS only, no automatic redirect (rdap_next checks each), strict timeouts; the
    status and the Location header come after the body on a last line."""
    return ['curl','-q','-s','--proto','=https','--max-redirs','0','--connect-timeout','4','-m','8','--max-filesize','262144',
            '-H','Accept: application/rdap+json','-w','\\n%{http_code} %{redirect_url}',url]


def rdap_reply(text):
    """curl output of rdap_argv -> {'status','location','body'} or None."""
    if not isinstance(text,str) or len(text.encode('utf-8'))>MAX_BODY+600:return None
    at=text.rfind('\n')
    if at<0:return None
    body,tail=text[:at],text[at+1:]
    status,_,location=tail.partition(' ')
    if not _digits(status) or len(status)!=3:return None
    return {'status':int(status),'location':location if location!='' else None,'body':body}


def rdap_next(location,ip):
    """A redirect target we follow: https://<one of RDAP_HOSTS>/<path>/ip/<the same address>, else None."""
    if not isinstance(location,str) or len(location)>300 or not location.startswith('https://'):return None
    rest=location[8:];slash=rest.find('/')
    if slash<=0:return None
    host=rest[:slash].lower();path=rest[slash:]
    if host not in RDAP_HOSTS or not path.endswith('/ip/'+ip) or not _only(path,_LOWER+_DIGIT+'/.:-'):return None
    return location


def _adr_country(places,item):
    if not isinstance(item,list) or len(item)<4 or item[0]!='adr':return None
    params=item[1] if isinstance(item[1],dict) else {}
    cc=params.get('cc')
    if isinstance(cc,str) and len(cc)==2 and country(places,cc):return country(places,cc)
    value=item[3]
    if isinstance(value,list) and len(value)>=7 and isinstance(value[6],str) and value[6]!='':
        c=country_word(places,value[6])
        if c:return c
    label=params.get('label')
    if isinstance(label,str) and label!='':
        last=label.replace(',','\n').split('\n')[-1]
        return country_word(places,last) if len(word(last))>2 else None
    return None


def _entity_country(places,entity):
    if not isinstance(entity,dict):return None
    card=entity.get('vcardArray')
    if not isinstance(card,list) or len(card)<2 or not isinstance(card[1],list):return None
    for item in card[1]:
        c=_adr_country(places,item)
        if c:return c
    return None


def parse_rdap(places,body):
    """An RDAP 'ip network' answer -> ISO country or None: the network's `country`, else the address of the
    registrant (then any) entity: jCard cc parameter, country component, or the last line of the label."""
    if not places or not isinstance(body,str) or len(body.encode('utf-8'))>MAX_BODY:return None
    try:data=json.loads(body)
    except ValueError:return None
    if not isinstance(data,dict) or data.get('objectClassName')!='ip network':return None
    cc=data.get('country')
    if isinstance(cc,str) and len(cc)==2 and country(places,cc):return country(places,cc)
    entities=data.get('entities') if isinstance(data.get('entities'),list) else []
    def roles(e):return e.get('roles') if isinstance(e,dict) and isinstance(e.get('roles'),list) else []
    for want in (True,False):
        for e in entities[:16]:
            if want!=('registrant' in roles(e)):continue
            c=_entity_country(places,e)
            if c:return c
    return None


# ---- the cache file -----------------------------------------------------------------------------------------------
def _canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True)


def _stamp(value):return isinstance(value,int) and not isinstance(value,bool) and 0<=value<=2**31-1


def cache_load(text,now):
    """The cache file -> {'ip': {address: {'c': ISO|None, 't': whole seconds}}, 'recent': [times]}; a damaged,
    foreign or outdated file is an empty cache (it is rewritten at the next change). Expired entries are dropped."""
    empty={'ip':{},'recent':[]}
    try:envelope=json.loads(text) if isinstance(text,str) and len(text.encode('utf-8'))<=65536 else None
    except ValueError:return empty
    if not isinstance(envelope,dict) or envelope.get('schema')!=SCHEMA or not isinstance(envelope.get('data'),dict):return empty
    data=envelope['data']
    if hashlib.sha256(_canonical(data).encode('ascii')).hexdigest()!=envelope.get('sha256'):return empty
    out={'ip':{},'recent':[]}
    rows=data.get('ip') if isinstance(data.get('ip'),dict) else {}
    for ip,e in rows.items():
        if not address(ip) or not isinstance(e,dict) or not _stamp(e.get('t')):continue
        c=e.get('c')
        if c is not None and not _letters(c,2):continue
        if fresh(e,now):out['ip'][ip]={'c':c,'t':e['t']}
    recent=data.get('recent') if isinstance(data.get('recent'),list) else []
    out['recent']=sorted(t for t in recent if _stamp(t) and now-3600<t<=now)[-LOOKUPS_PER_HOUR:]
    return out


def fresh(entry,now):
    """A cached answer still valid: a country for TTL, a failure (c None) for FAIL_TTL; never from the future."""
    if not isinstance(entry,dict) or not _stamp(entry.get('t')) or entry['t']>now+300:return False
    return now-entry['t']<(TTL if entry.get('c') is not None else FAIL_TTL)


def cache_text(cache):
    """The envelope text: the newest CACHE_MAX entries (ties by address), schema and sha256 of the canonical data."""
    rows=sorted(cache['ip'].items(),key=lambda kv:(-kv[1]['t'],kv[0]))[:CACHE_MAX]
    data={'ip':{ip:{'c':e['c'],'t':e['t']} for ip,e in rows},'recent':list(cache['recent'])[-LOOKUPS_PER_HOUR:]}
    raw=_canonical(data)
    return _canonical({'data':data,'schema':SCHEMA,'sha256':hashlib.sha256(raw.encode('ascii')).hexdigest()})


def lookup(io,ip,places):
    """One registry question for ip: (country | None, transport_ok). At most 1 + RDAP_REDIRECTS curl runs."""
    url=RDAP_START+ip
    for _ in range(RDAP_REDIRECTS+1):
        try:rc,out=io['exec'](rdap_argv(url),CURL_SECONDS)
        except Exception:return None,False
        reply=rdap_reply(out) if rc==0 else None
        if reply is None:return None,False
        if reply['status'] in (301,302,303,307,308):
            url=rdap_next(reply['location'],ip)
            if url is None:return None,True
            continue
        if reply['status']!=200:return None,True
        return parse_rdap(places,reply['body']),True
    return None,True


# ---- the job's enrichment ------------------------------------------------------------------------------------------
def pick_address(addresses,used=None):
    """{'ip','more'}: the address in use when known (measured / live peer), else the first; more = the others."""
    addresses=[a for a in addresses or [] if address(a)]
    if not addresses:return {'ip':address(used),'more':0 if address(used) else None}
    if address(used):return {'ip':used,'more':len([a for a in addresses if a!=used])}
    return {'ip':addresses[0],'more':len(addresses)-1}


def blank(row):
    for key in FIELDS:row[key]=None
    return row


def carry(rows,previous):
    """The first write of a round keeps the last round's place of the same profile and host (no flicker)."""
    old={}
    for c in previous if isinstance(previous,list) else []:
        if isinstance(c,dict) and isinstance(c.get('profile'),str):old[c['profile']]=c
    for row in rows:
        blank(row);c=old.get(row['profile'])
        eps=row.get('endpoints') or []
        if c and eps and c.get('endpoint')==eps[0]['host']:
            for key in FIELDS:row[key]=c.get(key)


def enrich(rows,io,request,now):
    """Resolve, place and (owner switch on) ask the registries for every candidate row; returns True when the cache
    file was written. rows: the job's rows (endpoints, location, address of the measurement)."""
    now=int(math.floor(now))
    places=load_places(io['read'](PLACES)) if io.get('read') else None
    clock=io.get('clock') or (lambda:0)
    lookup_on=isinstance(request,dict) and request.get('country_lookup') is True
    try:cache=cache_load(io['read'](CACHE),now)
    except Exception:cache={'ip':{},'recent':[]}
    before=cache_text(cache)
    resolved={};start=clock()
    for row in rows:
        blank(row)
        eps=row.get('endpoints') or []
        host=eps[0]['host'] if eps else None
        if host is None:continue
        literal=address(host)
        if literal:addresses=[literal]
        elif host in resolved:addresses=resolved[host]
        elif io.get('resolve') and len(resolved)<RESOLVE_MAX and clock()-start<RESOLVE_SECONDS:
            try:found=io['resolve'](host)
            except Exception:found=None
            addresses=[a for a in found or [] if address(a)][:16];resolved[host]=addresses
        else:addresses=[]
        used=row.get('address') if row.get('address') in addresses else None
        picked=pick_address(addresses,used)
        row['endpoint_ip']=picked['ip'];row['endpoint_more']=picked['more']
        p=place(places,host,row.get('location'))
        row['country'],row['city'],row['place']=p['country'],p['city'],p['place']
    asked=0;start=clock()
    for row in rows:
        ip=row['endpoint_ip']
        if row['place'] is not None or ip is None or not public(ip):continue
        entry=cache['ip'].get(ip)
        if entry is None and lookup_on and places and asked<LOOKUPS_PER_ROUND and len(cache['recent'])<LOOKUPS_PER_HOUR and clock()-start<RDAP_SECONDS:
            asked+=1;cache['recent'].append(now)
            cc,ok=lookup(io,ip,places)
            entry={'c':cc,'t':now};cache['ip'][ip]=entry
            if not ok:asked=LOOKUPS_PER_ROUND  # the registries are unreachable now: no more questions this round
        if entry is not None and entry['c'] is not None and country(places,entry['c']):
            row['country'],row['city'],row['place']=entry['c'],None,'rdap'
    after=cache_text(cache)
    if after!=before and io.get('write'):
        try:return io['write'](CACHE,after) is True
        except Exception:return False
    return False


# ---- the status side -----------------------------------------------------------------------------------------------
def project_fields(c):
    """The place fields of one published candidate, checked one by one (absent in older blocks -> None)."""
    ip=address(c.get('endpoint_ip'));more=c.get('endpoint_more');cc=c.get('country');cid=c.get('city');src=c.get('place')
    ok_more=isinstance(more,int) and not isinstance(more,bool) and 0<=more<=64
    return {'endpoint_ip':ip,'endpoint_more':more if ip and ok_more else None,
            'country':cc if _letters(cc,2) and src in SOURCES else None,
            'city':cid if _letters(cid,3) and _letters(cc,2) and src in SOURCES else None,
            'place':src if _letters(cc,2) and src in SOURCES else None}


def live(picked,profiles):
    """The live kernel peer of a channel (status.profiles[].server_endpoint, the monitor's single reading) is the
    address in use of its tunnel's current server: endpoint_ip becomes that address, endpoint_live true. Pure."""
    if not isinstance(picked,dict):return picked
    peers={}
    for p in profiles if isinstance(profiles,list) else []:
        e=p.get('server_endpoint') if isinstance(p,dict) else None
        if isinstance(e,dict) and e.get('source')=='live-kernel-peer' and isinstance(e.get('interface'),str) and address(e.get('host')):
            peers[e['interface']]=e['host']
    for t in picked.get('tunnels') or []:
        if not isinstance(t,dict):continue
        host=peers.get(t.get('interface'))
        for c in t.get('candidates') or []:
            if not isinstance(c,dict):continue
            mine=host is not None and c.get('profile')==t.get('current')
            if mine and c.get('endpoint_ip')!=host:
                if not isinstance(c.get('endpoint_more'),int) or isinstance(c.get('endpoint_more'),bool):c['endpoint_more']=0
                c['endpoint_ip']=host
            c['endpoint_live']=mine
    return picked


def profile_line(places,status,profile,lang='en',host=True):
    """The standard line of the server a monitored channel uses now (Telegram, reports): the current candidate of the
    channel's tunnel in status.server_pick (the same block the page shows), or '' when the block does not know it."""
    pick=status.get('server_pick') if isinstance(status,dict) else None
    iface=profile.get('interface') if isinstance(profile,dict) else None
    if not isinstance(pick,dict) or not isinstance(iface,str):return ''
    for t in pick.get('tunnels') or []:
        if isinstance(t,dict) and t.get('interface')==iface:
            for c in t.get('candidates') or []:
                if isinstance(c,dict) and c.get('profile')==t.get('current') and isinstance(t.get('current'),str):
                    return text(places,c,lang,t.get('protocol') or profile.get('protocol'),host)
    return ''


def _gl_id(protocol,candidate,gid):
    """Does the server_pick candidate profile ('40354_2034', '10004_2002') stand for the GL id of a pair profile id
    ('openvpn:40354_2034' -> '40354_2034', 'wireguard:peer_2002' -> 'peer_2002')?"""
    if not isinstance(candidate,str) or candidate=='':return False
    if candidate==gid:return True
    return protocol=='wireguard' and gid=='peer_'+candidate.rsplit('_',1)[-1]


def id_line(places,pick,profile_id,lang='en',host=False):
    """The standard line of a pair profile id ('openvpn:40354_2034', the id the journal, the boot carry and the
    timeline name): its candidate in the server_pick block (the current one of a tunnel first), else the protocol and
    the GL id alone ("OpenVPN (40354_2034)"). Never raises; '' only for a value that is no profile id."""
    if not isinstance(profile_id,str) or ':' not in profile_id or len(profile_id)>80:return ''
    protocol,gid=profile_id.split(':',1)
    if protocol not in PROTOCOLS or gid=='':return ''
    found=None
    tunnels=pick.get('tunnels') if isinstance(pick,dict) and isinstance(pick.get('tunnels'),list) else []
    for t in tunnels:
        if not isinstance(t,dict) or t.get('protocol') not in (None,protocol):continue
        for c in t.get('candidates') if isinstance(t.get('candidates'),list) else []:
            if isinstance(c,dict) and _gl_id(protocol,c.get('profile'),gid):
                if found is None or c.get('profile')==t.get('current'):found=c
    if found is None:found={'profile':gid}
    return text(places,found,lang,protocol,host)


_PLACES=[]


def places():
    """places.json next to this file (the router: /usr/lib/homensai-vpn/places.json), read once; None when missing."""
    if not _PLACES:
        from pathlib import Path
        try:_PLACES.append(load_places((Path(__file__).resolve().parent/'places.json').read_text(encoding='utf-8')))
        except (OSError,UnicodeError):_PLACES.append(None)
    return _PLACES[0]


TEXT={'ru':{'rdap':'по реестру','more':'и ещё %d','no_ip':'IP не получен','no_country':'страна не определена'},
      'en':{'rdap':'by registry','more':'and %d more','no_ip':'IP not resolved','no_country':'country unknown'}}
PROTOCOLS={'openvpn':'OpenVPN','wireguard':'WireGuard'}


def text(places,c,lang='en',protocol=None,host=False):
    """The standard line of one server, plain text (owner standard 12.11.2026, one for the page, Telegram, the journal,
    statistics and reports): "OpenVPN · Германия, Франкфурт · 185.12.34.56 (40354_2034)" = protocol · country, city ·
    real IP (GL internal id). host=True appends the provider host name where space allows (" · de1234.nordvpn.com").
    A part that is not known is left out; no country -> GL's location text, else "country unknown"; no IP -> "IP not
    resolved"; nothing known -> the GL id alone. Twins: lua/server_place.lua M.text, ui/srvline.js text()."""
    lang='ru' if lang=='ru' else 'en';T=TEXT[lang];index=1 if lang=='ru' else 0
    c=c if isinstance(c,dict) else {}
    f=project_fields(c);name=c.get('endpoint') if isinstance(c.get('endpoint'),str) and c.get('endpoint')!='' else None
    if not f['endpoint_ip'] and name and address(name):f['endpoint_ip'],f['endpoint_more']=address(name),None  # an older block
    loc=c.get('location') if isinstance(c.get('location'),str) and c.get('location')!='' else None
    gid=c.get('profile') if isinstance(c.get('profile'),str) and c.get('profile')!='' else None
    parts=[PROTOCOLS[protocol]] if protocol in PROTOCOLS else []
    if f['country'] and places and f['country'] in places['countries']:
        where=places['countries'][f['country']][index]
        if f['place']=='rdap':where+=' ('+T['rdap']+')'
        elif f['city'] and f['city'] in places['cities']:where+=', '+places['cities'][f['city']][index+1]
        parts.append(where)
    elif name or f['endpoint_ip']:parts.append(loc or T['no_country'])  # no country known: GL's own text, else unknown
    elif loc:parts.append(loc)
    if f['endpoint_ip']:addr=f['endpoint_ip']+(' '+T['more']%f['endpoint_more'] if f['endpoint_more'] else '')
    else:addr=T['no_ip'] if name else None
    if addr:parts.append(addr+(' ('+gid+')' if gid else ''))
    elif gid:
        if parts:parts[-1]+=' ('+gid+')'
        else:parts.append(gid)
    if host and name and name!=f['endpoint_ip']:parts.append(name)
    return ' · '.join(parts) if parts else '?'
