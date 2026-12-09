# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Dead servers of every channel (a12-66, owner 21.11.2026 ~22:05: «в статистике работы нашей системы отображать мёртвые
серверы, рекомендовать их заменить и писать, как мы поняли, что они не работают»; ~22:08: «и коды ошибок»).

Lua twin: lua/server_health.lua (the same names, file, arithmetic and texts; shared cases router/tests/server_health_cases.json).

A persistent per-server health record (FILE in the flash directory, bounded: MAX_SERVERS servers, the evidence kinds of
EVIDENCE only) for every server of every channel: WireGuard peers and OpenVPN client configs, keyed '<tunnel_id>:<profile line>':
  last_ok    the last time the server worked (probe handshake answered, a change verified, the current server's channel
             check passed - the monitor writes the last one at most every OK_REFRESH s);
  last_fail, streak (the times of the failures since the last success, at most K_MAX; a gap longer than WINDOW starts a new
             streak), total;
  evidence   per code: count, first, last, detail - HOW we know: WG-SERVER-SILENT / WG-SERVER-LOADED (a12-70: no packet / cookie
             replies only to a 12 s probe handshake from a test interface; ping may answer), WG-SERVER-NO-HANDSHAKE (no handshake within 20 s after a change),
             WG-SERVER-HOST-SHARED (the host is the current server of another channel: one key, one server),
             OVPN-SERVER-AUTH-FAILED, OVPN-SERVER-TLS-FAILED, OVPN-SERVER-NO-CONNECT;
  notified   the time of the last Telegram notice (at most once per NOTICE_EVERY s per server).
«Dead» = at least K failures in a row (K = owner setting dead_server_after, 1..10, default 3); one success (probe handshake,
verified change, passing channel check) recovers it. Nothing here ever deletes a server from the GL config: the page and the
notice only RECOMMEND a replacement (SERVER-DEAD-REPLACE) with alternatives of the same channel that the product has seen
working, same country first; other countries only when the owner allowed them for that channel (lane free_route >= 1).
Every evidence item and every recommendation carries its code, database code, numeric code and the RU/EN decoding (CODES;
router/tests checks them against vendor/errors/errors.VPN.json).
"""
import json
import re

FILE='server-health.json'
PERSIST='/etc/homensai-vpn'
RUNTIME='/var/run/homensai-vpn'
K_DEFAULT=3;K_MIN=1;K_MAX=10
WINDOW=86400            # a failure more than a day after the previous one starts a new streak
KEEP=14*86400           # a server neither seen working nor failing for two weeks is forgotten
EVIDENCE_KEEP=7*86400   # an evidence kind not seen for a week is dropped from a server that is not dead
MAX_SERVERS=128
NOTICE_EVERY=86400
PROBE_FRESH=900          # a12-71 (server_pick.BUDGET_DEFER): a probe 'ok' of a candidate counts this long
OK_REFRESH=21600        # the monitor's «still works» stamp is written at most every 6 h per server (flash wear)
WORKED_FRESH=7*86400    # an alternative «seen working» within a week
ALT_MAX=3
DETAIL_MAX=80
LOG_LINES=300
OVPN_WAIT=60            # server_pick.CONNECT_WAIT: the OpenVPN change is given up after this
OVPN_PROBE_WAIT=20      # server_pick.OVPN_PROBE_WAIT: the OpenVPN connect test before a change (test_lua_twin_constants checks it)

NO_HANDSHAKE='WG-SERVER-NO-HANDSHAKE';HOST_SHARED='WG-SERVER-HOST-SHARED'
NO_ANSWER='WG-SERVER-NO-ANSWER'  # LEGACY: superseded (VPN-SRV-052 -> 063), read from files of older versions only, never recorded
# a12-70 (server_pick.PROBE_SCRIPT: 12 s + nft counter): the probe handshake told apart - no packet at all / cookie replies only
SILENT='WG-SERVER-SILENT';LOADED='WG-SERVER-LOADED'
AUTH_FAILED='OVPN-SERVER-AUTH-FAILED';TLS_FAILED='OVPN-SERVER-TLS-FAILED';NO_CONNECT='OVPN-SERVER-NO-CONNECT'
# a12-70 codes audit: the verdict code is SERVER-FAILED-REPEATEDLY (VPN-SRV-070); the old SERVER-DEAD (VPN-SRV-057) is superseded
# (it claimed a dead server from evidence that proves no death) and never given; the file never stored it, so nothing reads it
DEAD='SERVER-FAILED-REPEATEDLY';REPLACE='SERVER-DEAD-REPLACE';NO_ALTERNATIVE='SERVER-DEAD-NO-ALTERNATIVE';ALIVE='SERVER-ALIVE-AGAIN'
EVIDENCE=(SILENT,LOADED,NO_HANDSHAKE,HOST_SHARED,AUTH_FAILED,TLS_FAILED,NO_CONNECT,NO_ANSWER)  # LEGACY last: old files still load
# a12-70: what fail() accepts now. HOST_SHARED is no failure of the server any more (codes audit: the host is held by our own
# other channel, the server is fine - like the OpenVPN neighbour VPN-SRV-061); old files that carry it still load (EVIDENCE)
RECORDED=(SILENT,LOADED,NO_HANDSHAKE,AUTH_FAILED,TLS_FAILED,NO_CONNECT)
# code -> (number in the area SRV, RU title, EN title); CODES -> (database code VPN-SRV-<n>, numeric code 005-010-<n>, RU, EN).
# The titles are the database titles (router/tests checks it). Built from the numbers: a quoted database code in this file
# would read as a product code to the page coverage test.
AREA='VPN-SRV-';NUMERIC='005-010-'
_CODES={
    NO_HANDSHAKE:('050','Новый сервер WireGuard не ответил','The new WireGuard server did not answer'),
    NO_ANSWER:('052','Новый сервер WireGuard не ответил на пробное рукопожатие','The new WireGuard server did not answer a test handshake'),  # LEGACY
    SILENT:('063','Сервер WireGuard молчит на пробное рукопожатие','The WireGuard server is silent to a test handshake'),
    LOADED:('064','Сервер WireGuard перегружен: отвечает только сигналом перегрузки','The WireGuard server is under load: it answers only with an overload signal'),
    HOST_SHARED:('053','Сервер уже занят другим каналом с тем же ключом','The server is already used by another channel with the same key'),
    AUTH_FAILED:('054','Сервер OpenVPN отклонил вход','The OpenVPN server refused the sign-in'),
    TLS_FAILED:('055','TLS-рукопожатие с сервером OpenVPN не удалось','The TLS handshake with the OpenVPN server failed'),
    NO_CONNECT:('056','Сервер OpenVPN не подключился вовремя','The OpenVPN server did not connect in time'),
    DEAD:('070','Сервер не прошёл проверку несколько раз подряд','The server failed its check several times in a row'),
    REPLACE:('058','Рекомендуем заменить сервер, который не проходит проверку','We recommend replacing a server that fails its check'),
    NO_ALTERNATIVE:('059','Сервер не проходит проверку: проверенной замены в канале нет','A server fails its check: no proven replacement in the channel'),
    ALIVE:('060','Сервер снова работает','The server works again'),
}
CODES={code:(AREA+n,NUMERIC+n,ru,en) for code,(n,ru,en) in _CODES.items()}
PROTOCOLS=('wireguard','openvpn')
_LINE=re.compile(r'(?:[a-z]{1,16}:)?[0-9]{1,9}_[0-9]{1,9}')
_DETAIL=re.compile(r'[A-Za-z0-9 .,:;_()/+%-]{0,80}')
_HOST=re.compile(r'[A-Za-z0-9][A-Za-z0-9.:-]{0,252}')
_COUNTRY=re.compile(r'[A-Za-z]{2}')


def _int(v):
    """A whole non-negative number below 1e12 (a time or a counter) as int, else None (bool is not a number)."""
    if isinstance(v,bool) or not isinstance(v,(int,float)) or v!=v or v<0 or v>=1e12:return None
    return int(v)


def k_of(v):
    """The owner setting dead_server_after: a whole 1..10 (a string from uci too), else K_DEFAULT."""
    if isinstance(v,str) and re.fullmatch(r'[0-9]{1,2}',v):v=int(v)
    if isinstance(v,bool) or not isinstance(v,int) or not K_MIN<=v<=K_MAX:return K_DEFAULT
    return v


def key(tunnel_id,profile):
    if isinstance(tunnel_id,bool) or not isinstance(tunnel_id,int) or not 0<=tunnel_id<1e9:return None
    if not isinstance(profile,str) or not _LINE.fullmatch(profile):return None
    return '%d:%s'%(tunnel_id,profile)


def detail_of(v):
    return v if isinstance(v,str) and _DETAIL.fullmatch(v) else ''


def _entry(raw,name):
    """A checked copy of one stored server, or None."""
    if not isinstance(raw,dict):return None
    tid,profile=raw.get('tunnel_id'),raw.get('profile')
    if key(tid,profile)!=name or raw.get('protocol') not in PROTOCOLS:return None
    streak=raw.get('streak') if isinstance(raw.get('streak'),list) else []
    times=[_int(x) for x in streak[-K_MAX:]]
    evidence={}
    raw_ev=raw.get('evidence') if isinstance(raw.get('evidence'),dict) else {}
    for code in EVIDENCE:
        e=raw_ev.get(code)
        if not isinstance(e,dict):continue
        count,first,last=_int(e.get('count')),_int(e.get('first')),_int(e.get('last'))
        if not count or first is None or last is None or first>last:continue
        evidence[code]={'count':count,'first':first,'last':last,'detail':detail_of(e.get('detail'))}
    times=[x for x in times if x is not None]
    # a12-70 codes audit (Nano 0a233079 X1): a streak built only of WG-SERVER-HOST-SHARED (older versions counted it) is no
    # failure of the server any more: the streak starts again, the evidence stays for the history
    if times and list(evidence)==[HOST_SHARED]:times=[]
    return {'tunnel_id':tid,'protocol':raw['protocol'],'profile':profile,'last_ok':_int(raw.get('last_ok')),
            'last_fail':_int(raw.get('last_fail')),'streak':times,'total':_int(raw.get('total')) or 0,
            'notified':_int(raw.get('notified')),'evidence':evidence}


def load(text):
    """The checked state of the file text (anything damaged reads as empty / is dropped): {'v':1,'servers':{key:entry}}."""
    try:value=json.loads(text) if isinstance(text,str) else None
    except ValueError:value=None
    servers={}
    raw=value.get('servers') if isinstance(value,dict) and isinstance(value.get('servers'),dict) else {}
    for name in sorted(raw):
        if not isinstance(name,str):continue
        e=_entry(raw[name],name)
        if e is not None:servers[name]=e
    out={'v':1,'k':k_of(value.get('k') if isinstance(value,dict) else None),'servers':servers}
    # a12-70: the owner setting server_auth_fails (AUTH_FAILED in a row before an OpenVPN server is excluded), for the supervisor
    if isinstance(value,dict) and 'auth_k' in value:out['auth_k']=k_of(value.get('auth_k'))
    return out


def encode(state):
    return json.dumps(state,sort_keys=True,separators=(',',':'),ensure_ascii=True)


def _recent(e):
    return max(e['last_ok'] or 0,e['last_fail'] or 0)


def prune(state,now):
    """Old servers and old evidence go; at most MAX_SERVERS (failing ones first, then the most recent, then by key)."""
    servers=state['servers']
    for name in sorted(servers):
        e=servers[name]
        if now-_recent(e)>KEEP:
            del servers[name];continue
        if not e['streak']:
            for code in sorted(e['evidence']):
                if now-e['evidence'][code]['last']>EVIDENCE_KEEP:del e['evidence'][code]
    if len(servers)>MAX_SERVERS:
        order=sorted(servers,key=lambda n:(0 if servers[n]['streak'] else 1,-_recent(servers[n]),n))
        for name in order[MAX_SERVERS:]:del servers[name]
    return state


def _new(tunnel_id,protocol,profile):
    return {'tunnel_id':tunnel_id,'protocol':protocol,'profile':profile,'last_ok':None,'last_fail':None,'streak':[],'total':0,
            'notified':None,'evidence':{}}


def fail(state,tunnel_id,protocol,profile,code,now,detail=''):
    """One failure of a server with its evidence code. -> (state, streak length after it) or (state, None) when the input is
    not valid (nothing changed)."""
    name,t=key(tunnel_id,profile),_int(now)
    if name is None or protocol not in PROTOCOLS or code not in RECORDED or t is None:return state,None
    e=state['servers'].get(name) or _new(tunnel_id,protocol,profile)
    e['protocol']=protocol
    if e['last_fail'] is not None and t-e['last_fail']>WINDOW:e['streak']=[]
    e['streak']=(e['streak']+[t])[-K_MAX:]
    e['last_fail']=t;e['total']=e['total']+1
    ev=e['evidence'].get(code) or {'count':0,'first':t,'last':t,'detail':''}
    ev['count']+=1;ev['last']=t
    d=detail_of(detail)
    if d:ev['detail']=d
    e['evidence'][code]=ev
    state['servers'][name]=e
    prune(state,t)
    return state,len(e['streak'])


def ok(state,tunnel_id,protocol,profile,now,refresh=0):
    """One success. -> (state, changed, streak length before it). refresh > 0 (the monitor's periodic stamp): an entry
    without a failure streak whose last_ok is younger than refresh s is left as is (changed False)."""
    name,t=key(tunnel_id,profile),_int(now)
    if name is None or protocol not in PROTOCOLS or t is None:return state,False,0
    e=state['servers'].get(name)
    if e is not None and refresh>0 and not e['streak'] and e['last_ok'] is not None and 0<=t-e['last_ok']<refresh:
        return state,False,0
    e=e or _new(tunnel_id,protocol,profile)
    before=len(e['streak'])
    e['protocol']=protocol;e['last_ok']=t;e['streak']=[]
    state['servers'][name]=e
    prune(state,t)
    return state,True,before


def fresh_ok(io,tunnel_id,profile,now,fresh=PROBE_FRESH):
    """a12-71 (Nano a1270 X2; Lua twin fresh_ok): True when the server's last success is younger than `fresh` s and no failure
    came after it (a candidate that answered a probe handshake lately)."""
    try:
        name,t=key(tunnel_id,profile),_int(now)
        e=read(io)['servers'].get(name) if name is not None else None
        if e is None or t is None or e['last_ok'] is None or not 0<=t-e['last_ok']<=fresh:return False
        return e['last_fail'] is None or e['last_fail']<e['last_ok']
    except Exception:return False


def last_ok(io,tunnel_id,profile):
    """a12-72e (A2; Lua twin last_ok): the time of the server's last success (a probe handshake, a verified change), or None."""
    try:
        name=key(tunnel_id,profile)
        e=read(io)['servers'].get(name) if name is not None else None
        return e['last_ok'] if e is not None else None
    except Exception:return None


def fresh_fail(io,tunnel_id,profile,now,fresh=PROBE_FRESH):
    """owner 23.11 (Lua twin fresh_fail): True when the server's last failure is younger than `fresh` s and no success came after it
    (a candidate known dead: the walk through the servers of a channel skips it).
    """
    try:
        name,t=key(tunnel_id,profile),_int(now)
        e=read(io)['servers'].get(name) if name is not None else None
        if e is None or t is None or e['last_fail'] is None or not 0<=t-e['last_fail']<=fresh:return False
        return e['last_ok'] is None or e['last_ok']<e['last_fail']
    except Exception:return False


def dead(e,k):
    return len(e['streak'])>=k


def since(e,k):
    """The time of the k-th failure of the streak (the moment it became dead; the oldest kept one when the streak was cut to K_MAX)."""
    return e['streak'][k-1] if dead(e,k) else None


def plural_ru(n):
    if n%10 in (2,3,4) and n%100 not in (12,13,14):return 'раза'
    return 'раз'


def times_text(ev,lang):
    """'3 раза за 2 ч' / '3 times in 2 h' (one: '1 раз' / 'once')."""
    n=ev['count']
    if n==1:return '1 раз' if lang=='ru' else 'once'
    hours=max(1,(ev['last']-ev['first']+3599)//3600)
    if lang=='ru':return '%d %s за %d ч'%(n,plural_ru(n),hours)
    return '%d times in %d h'%(n,hours)


def say(code,ev,lang):
    """The plain explanation of one evidence item: what we saw, with its detail and how many times."""
    d=ev.get('detail') or ''
    ping=re.match(r'ping ([0-9]{1,5}) ms(?:;|$)',d)
    wait=re.fullmatch(r'([0-9]{1,4}) s',d)
    text=d if d and not wait and not re.fullmatch(r'ping [0-9]{1,5} ms',d) else ''
    if code in (SILENT,LOADED):
        counts=re.sub(r'^ping [0-9]{1,5} ms(?:; )?','',d)
        if code==SILENT:
            s=('пробное рукопожатие WireGuard (до 12 с): после двух попыток от сервера не пришло ни одного пакета' if lang=='ru'
               else 'test WireGuard handshake (up to 12 s): after two attempts not one packet came from the server')
        else:
            s=('пробное рукопожатие WireGuard 12 с: сервер отвечал только cookie (перегружен), рукопожатия не было' if lang=='ru'
               else 'test WireGuard handshake for 12 s: the server answered only with cookies (under load), no handshake')
        if ping:s+=(', хотя ping отвечает (%s мс)' if lang=='ru' else ', although ping answers (%s ms)')%ping.group(1)
        if counts:s+=' [%s]'%counts
    elif code==NO_ANSWER:
        if lang=='ru':s='пробное рукопожатие WireGuard с временного интерфейса: ответа нет за 5 с'+(', хотя ping отвечает (%s мс)'%ping.group(1) if ping else '')
        else:s='test WireGuard handshake from a temporary interface: no answer within 5 s'+(', although ping answers (%s ms)'%ping.group(1) if ping else '')
    elif code==NO_HANDSHAKE:
        n=wait.group(1) if wait else '20'
        s=('после смены на этот сервер рукопожатие WireGuard не пришло за %s с, прежний сервер возвращён'%n if lang=='ru'
           else 'after a change to this server no WireGuard handshake came within %s s; the previous server is back'%n)
    elif code==HOST_SHARED:
        s=('этот хост уже текущий сервер другого канала с тем же ключом (один ключ — один сервер)' if lang=='ru'
           else 'this host is already the current server of another channel with the same key (one key, one server)')
    elif code==AUTH_FAILED:
        s='сервер OpenVPN ответил AUTH_FAILED: вход с вашим логином не принят' if lang=='ru' else 'the OpenVPN server answered AUTH_FAILED: the sign-in with your login was refused'
        if text:s+=(' (причина: «%s»)' if lang=='ru' else ' (reason: «%s»)')%text  # a12-70: the text of the server / GL log
    elif code==TLS_FAILED:
        s='TLS-рукопожатие с сервером OpenVPN не завершилось' if lang=='ru' else 'the TLS handshake with the OpenVPN server did not complete'
        if text:s+=(' (журнал: «%s»)' if lang=='ru' else ' (log: «%s»)')%text
    else:
        n=wait.group(1) if wait else str(OVPN_WAIT)
        s='OpenVPN не подключился к этому серверу за %s с'%n if lang=='ru' else 'OpenVPN did not connect to this server within %s s'%n
    return s+' — '+times_text(ev,lang)


def coded(code):
    vpn,number,ru,en=CODES[code]
    return {'code':code,'vpn':vpn,'number':number,'title_ru':ru,'title_en':en}


def _country(v):
    return v.lower() if isinstance(v,str) and _COUNTRY.fullmatch(v) else None


def _host(v):
    return v if isinstance(v,str) and _HOST.fullmatch(v) else None


def _ms(v):
    x=_int(v)
    return x if x is not None and x<=60000 else None


def view(state,picked,now,k,allow_other=None):
    """The block of the page (status.server_health): per channel its dead servers with the evidence and the recommendation.
    picked = status.server_pick (candidates with country/endpoint/alive/latency_ms); allow_other = {str(tunnel_id): True} for
    the channels whose owner allowed other countries. Pure, never raises on junk."""
    k=k_of(k);allow_other=allow_other if isinstance(allow_other,dict) else {}
    servers=state['servers'] if isinstance(state,dict) and isinstance(state.get('servers'),dict) else {}
    tunnels={}
    rows=picked.get('tunnels') if isinstance(picked,dict) and isinstance(picked.get('tunnels'),list) else []
    for row in rows:
        tid=row.get('tunnel_id') if isinstance(row,dict) else None
        if isinstance(tid,bool) or not isinstance(tid,int) or tid in tunnels:continue
        cands=[c for c in (row.get('candidates') if isinstance(row.get('candidates'),list) else []) if isinstance(c,dict) and isinstance(c.get('profile'),str)]
        tunnels[tid]={'protocol':row.get('protocol') if row.get('protocol') in PROTOCOLS else None,
                      'interface':row.get('interface') if isinstance(row.get('interface'),str) else None,'candidates':cands}
    by_tunnel={}
    for name in sorted(servers):
        e=servers[name]
        if dead(e,k):by_tunnel.setdefault(e['tunnel_id'],[]).append(e)
    out=[];total=0
    for tid in sorted(by_tunnel):
        info=tunnels.get(tid) or {'protocol':None,'interface':None,'candidates':[]}
        cands=info['candidates']
        def cand(profile):
            for c in cands:
                if c.get('profile')==profile:return c
            return None
        items=[]
        for e in by_tunnel[tid]:
            c=cand(e['profile']) or {}
            country=_country(c.get('country'))
            evidence=[]
            for code in sorted(e['evidence'],key=lambda x:(-e['evidence'][x]['last'],x)):
                ev=e['evidence'][code]
                item=coded(code)
                item.update({'count':ev['count'],'first':ev['first'],'last':ev['last'],'detail':ev['detail'],
                             'say_ru':say(code,ev,'ru'),'say_en':say(code,ev,'en')})
                evidence.append(item)
            alts=[];hidden=0
            for a in cands:
                p=a.get('profile')
                if p==e['profile']:continue
                h=servers.get(key(tid,p) or '')
                if h is not None and dead(h,k):continue
                worked=h['last_ok'] if h is not None and h['last_ok'] is not None and 0<=now-h['last_ok']<=WORKED_FRESH and not h['streak'] else None
                if worked is None and a.get('alive') is not True:continue
                ac=_country(a.get('country'))
                if country is not None and ac!=country and allow_other.get(str(tid)) is not True:
                    hidden+=1;continue
                alts.append({'profile':p,'country':ac,'endpoint':_host(a.get('endpoint')),'latency_ms':_ms(a.get('latency_ms')) if a.get('alive') is True else None,
                             'last_ok':worked,'why':'worked' if worked is not None else 'ping','same_country':country is None or ac==country})
            alts.sort(key=lambda a:(0 if a['same_country'] else 1,0 if a['why']=='worked' else 1,-(a['last_ok'] or 0),
                                    a['latency_ms'] if a['latency_ms'] is not None else 60001,a['profile']))
            alts=alts[:ALT_MAX]
            advice=coded(REPLACE if alts else NO_ALTERNATIVE)
            if alts:
                names=', '.join(a['profile']+(' ('+a['endpoint']+')' if a['endpoint'] else '') for a in alts)
                advice['say_ru']='Замените этот сервер в панели GL.iNet → VPN; работающие замены этого канала: '+names+'. Сами мы серверы не удаляем.'
                advice['say_en']='Replace this server in the GL.iNet panel → VPN; working replacements in this channel: '+names+'. We never delete servers ourselves.'
            else:
                advice['say_ru']='Проверенной замены в этом канале нет: добавьте другой сервер в панели GL.iNet → VPN'+(' или разрешите другие страны в настройках полосы' if hidden else '')+'. Сами мы серверы не удаляем.'
                advice['say_en']='There is no proven replacement in this channel: add another server in the GL.iNet panel → VPN'+(' or allow other countries in the lane settings' if hidden else '')+'. We never delete servers ourselves.'
            advice.update({'alternatives':alts,'hidden_other_countries':hidden})
            items.append(dict(coded(DEAD),profile=e['profile'],protocol=e['protocol'],endpoint=_host(c.get('endpoint')),country=country,
                              since=since(e,k),fails=len(e['streak']),total=e['total'],last_ok=e['last_ok'],last_fail=e['last_fail'],
                              notified=e['notified'],evidence=evidence,advice=advice))
        total+=len(items)
        out.append({'tunnel_id':tid,'protocol':info['protocol'] or items[0]['protocol'],'interface':info['interface'],'dead':items})
    return {'time':_int(now),'k':k,'dead_count':total,'tunnels':out}


def allow_other_of(lanes_config):
    """{str(tunnel_id): True} of the lanes (inventory settings.lanes_config, lane_id = GL tunnel_id) with free_route >= 1."""
    out={}
    for lane in lanes_config if isinstance(lanes_config,list) else []:
        if isinstance(lane,dict) and isinstance(lane.get('lane_id'),int) and not isinstance(lane.get('lane_id'),bool) and not isinstance(lane.get('free_route'),bool) and lane.get('free_route') in (1,2):
            out[str(lane['lane_id'])]=True
    return out


def due(item,now):
    """A dead item of the view whose notice is due (never sent, or NOTICE_EVERY s ago)."""
    n=item.get('notified') if isinstance(item,dict) else None
    n=_int(n)
    return n is None or now-n>=NOTICE_EVERY or n>now+5


def code_line(code,lang):
    vpn,number,ru,en=CODES[code]
    return '%s (%s) %s — %s'%(vpn,number,code,ru if lang=='ru' else en)


def telegram_text(tunnel,item,lang):
    """One Telegram message about one dead server: lang 'ru'/'en', else EN, a blank line, RU. Code + numeric + decoding on
    every coded line (owner rule)."""
    def block(l):
        ru=l=='ru'
        proto={'wireguard':'WireGuard','openvpn':'OpenVPN'}.get(item.get('protocol'),'?')
        where=('Канал (туннель GL) %s, %s, сервер %s' if ru else 'Channel (GL tunnel) %s, %s, server %s')%(tunnel.get('tunnel_id'),proto,item.get('profile'))
        if item.get('endpoint'):where+=' ('+item['endpoint']+')'
        lines=[code_line(DEAD,l),where,('Подряд неудач: %d. Как мы это поняли:' if ru else 'Failures in a row: %d. How we know:')%item.get('fails',0)]
        for ev in item.get('evidence') or []:
            lines.append('• '+code_line(ev['code'],l)+': '+(ev['say_ru'] if ru else ev['say_en']))
        adv=item.get('advice') or {}
        if adv.get('code') in CODES:lines.append(code_line(adv['code'],l)+': '+(adv.get('say_ru') if ru else adv.get('say_en')))
        return '\n'.join(lines)
    if lang in ('ru','en'):return block(lang)
    return block('en')+'\n\n'+block('ru')


def notice(view_block,now):
    """(tunnel row, dead item) of the first dead server whose notice is due, or None."""
    for t in (view_block or {}).get('tunnels') or []:
        for item in t.get('dead') or []:
            if due(item,now):return t,item
    return None


# ---- file I/O over an injected io {'read','write','runtime'[,'persist','log','exec']} ----
def path_of(io):
    p=io.get('persist') if isinstance(io,dict) else None
    if isinstance(p,str) and p:return p+'/'+FILE
    r=io.get('runtime') if isinstance(io,dict) else None
    if not isinstance(r,str) or r.rstrip('/')==RUNTIME:return PERSIST+'/'+FILE
    return r+'/'+FILE


def read(io):
    try:return load(io['read'](path_of(io)))
    except Exception:return load(None)


def _save(io,state):
    try:return io['write'](path_of(io),encode(state)) is not False
    except Exception:return False


def _log(io,line):
    try:
        if callable(io.get('log')):io['log'](line)
    except Exception:pass


def remember_k(io,k,auth_k=None):
    """Nano d2 D4: the owner's K (dead_server_after) in the file, so the hooks of the supervisor log SERVER-FAILED-REPEATEDLY /
    SERVER-ALIVE-AGAIN by the setting; written only when it changes. a12-70: auth_k (server_auth_fails) the same way, for the
    supervisor's AUTH_FAILED threshold (server_pick.auth_decide). -> True when written."""
    state=read(io);k=k_of(k)
    a=k_of(auth_k) if auth_k is not None else state.get('auth_k')
    if state['k']==k and state.get('auth_k')==a:return False
    state['k']=k
    if a is not None:state['auth_k']=a
    return _save(io,state)


def auth_k(io):
    """a12-70: the AUTH_FAILED threshold the monitor remembered (server_auth_fails), default 3."""
    try:return read(io).get('auth_k') or K_DEFAULT
    except Exception:return K_DEFAULT


def record_fail(io,tunnel_id,protocol,profile,code,now,detail='',k=None):
    """Read-change-write of one failure; the log line names the evidence code; SERVER-FAILED-REPEATEDLY logged once when the streak
    reaches k. -> the streak length or None."""
    state=read(io)
    state,n=fail(state,tunnel_id,protocol,profile,code,now,detail)
    if n is None or not _save(io,state):return None
    _log(io,'%s: tunnel %s %s evidence %s (%d in a row)'%(code_line(code,'en').split(' — ')[0],tunnel_id,profile,code,n))
    if n==(state['k'] if k is None else k_of(k)):_log(io,'%s: tunnel %s %s after %d failures in a row; replace it in the GL panel (never deleted by Auto)'%(code_line(DEAD,'en'),tunnel_id,profile,n))
    return n


def record_ok(io,tunnel_id,protocol,profile,now,refresh=0,k=None):
    """Read-change-write of one success (refresh: see ok()). -> True when written."""
    state=read(io)
    state,changed,before=ok(state,tunnel_id,protocol,profile,now,refresh)
    if not changed:return False
    if not _save(io,state):return False
    if before>=(state['k'] if k is None else k_of(k)):_log(io,'%s: tunnel %s %s'%(code_line(ALIVE,'en'),tunnel_id,profile))
    return True


def published_ping(io,tunnel_id,profile):
    """'ping <ms> ms' of the candidate in the last published block (server-pick.json) when it answered ping, else ''."""
    try:
        value=json.loads(io['read'](io['runtime']+'/server-pick.json') or 'null')
        for row in value.get('tunnels') or []:
            if isinstance(row,dict) and row.get('tunnel_id')==tunnel_id:
                for c in row.get('candidates') or []:
                    if isinstance(c,dict) and c.get('profile')==profile and c.get('alive') is True and _ms(c.get('latency_ms')) is not None:
                        return 'ping %d ms'%_ms(c['latency_ms'])
    except Exception:pass
    return ''


def published_host(io,tunnel_id,profile):
    """a12-70: the address of the candidate in the last published block (server-pick.json: endpoint, else the measured address), or None."""
    try:
        value=json.loads(io['read'](io['runtime']+'/server-pick.json') or 'null')
        for row in value.get('tunnels') or []:
            if isinstance(row,dict) and row.get('tunnel_id')==tunnel_id:
                for c in row.get('candidates') or []:
                    if isinstance(c,dict) and c.get('profile')==profile:
                        for k in ('endpoint','address'):
                            if isinstance(c.get(k),str) and _HOST.fullmatch(c[k]):return c[k]
    except Exception:pass
    return None


def probe_effect(protocol,verdict):
    """What the verdict of server_pick.probe means for the health of the probed server (the pure part of note_probe; the Lua twin
    must give the same, router/tests/server_health_cases.json 'probe'): -> ('ok',None,'') | ('fail',code,detail) | None.
    WireGuard (a12-70): silent -> WG-SERVER-SILENT, loaded -> WG-SERVER-LOADED, neighbour -> None (no evidence, codes audit). OpenVPN (connect test of a temporary
    instance, a12-67): silent (rc 1; the old name no-answer too) -> OVPN-SERVER-NO-CONNECT, auth-failed -> OVPN-SERVER-AUTH-FAILED, tls-error ->
    OVPN-SERVER-TLS-FAILED. An OpenVPN neighbour (VPN-SRV-061: the host belongs to another channel) is NOT a failure of the
    server - OpenVPN allows parallel sessions - so it is no evidence. 'wait' (tested < 60 s ago), None (no probe) -> None."""
    if protocol not in ('wireguard','openvpn'):return None
    # a12-69: the OpenVPN check before a change opens no session any more (server_pick.OVPN_PROBE_SCRIPT): its 'ok' proves nothing
    # about the server - the verified change records the success (pair server_health_note)
    if verdict=='ok':return ('ok',None,'') if protocol=='wireguard' else None
    if protocol=='wireguard':
        # a12-70: the 12 s probe with the nft counter (server_pick.PROBE_SCRIPT); the old 5 s code (052) is never recorded any more
        if verdict=='silent':return ('fail',SILENT,'')
        if verdict=='loaded':return ('fail',LOADED,'')
        # codes audit a12-70: a host held by another channel of ours is no failure of the server (VPN-SRV-053 text)
        if verdict=='neighbour':return None
        return None
    detail='%d s'%OVPN_PROBE_WAIT
    # a12-71: since a12-70 rc 1 of the OpenVPN connect test is 'silent' (server_pick._PROBE_RC); the old name stays for old callers.
    # The WAN and clock gates (server_pick.PROBE_NO_EVIDENCE) are the callers' business: they never ask this for a no-evidence verdict
    if verdict in ('silent','no-answer'):return ('fail',NO_CONNECT,detail)
    if verdict=='auth-failed':return ('fail',AUTH_FAILED,detail)
    if verdict=='tls-error':return ('fail',TLS_FAILED,detail)
    return None


def probe_detail(ping,counts):
    """a12-70: the evidence detail of a silent / loaded probe: the published ping and the probe's counter text, '; ' joined,
    cut to DETAIL_MAX (only the characters detail_of keeps)."""
    parts=[x for x in (ping,counts) if isinstance(x,str) and x and _DETAIL.fullmatch(x)]
    return '; '.join(parts)[:DETAIL_MAX]


def note_probe(io,tunnel,profile,verdict,now,detail=''):
    """The verdict of server_pick.probe of a candidate (WireGuard handshake, OpenVPN connect test) as health of that server:
    see probe_effect (the published ping and, a12-70, the probe's counter text go with a WireGuard silent / loaded). Never raises."""
    try:
        tid,protocol=tunnel.get('tunnel_id'),tunnel.get('protocol')
        effect=probe_effect(protocol,verdict)
        if effect is None:return
        if effect[0]=='ok':record_ok(io,tid,protocol,profile,now)
        else:record_fail(io,tid,protocol,profile,effect[1],now,probe_detail(published_ping(io,tid,profile),detail) if effect[1] in (SILENT,LOADED) else effect[2])
    except Exception:pass


def ovpn_code(text,interface=None):
    """The evidence of a failed OpenVPN change from the system log text: AUTH_FAILED, a TLS failure, else no connect. Only
    lines of openvpn (of this interface when any line names it) count; the last matching line wins."""
    return ovpn_scan(text,interface)[0]


def reason_text(line,code):
    """a12-70 (shared cases 'reason'): the text of a failure reason for the evidence: after «AUTH_FAILED» the server's own text
    (OpenVPN «AUTH_FAILED,<reason>»; «AUTH_FAILED» alone when the server sent none); a TLS line its message after the syslog tag.
    Only the characters detail_of keeps (others become spaces), spaces collapsed, at most DETAIL_MAX; '' for no line."""
    if not isinstance(line,str) or not line:return ''
    if code==AUTH_FAILED and 'AUTH_FAILED' in line:
        tail=line.split('AUTH_FAILED',1)[1].lstrip(',: ').strip()
        text='AUTH_FAILED'+((' '+tail) if tail else '')
    else:
        m=re.search(r'\]: (.*)$',line)
        text=m.group(1) if m else line
    text=re.sub(r'[^A-Za-z0-9 .,:;_()/+%-]',' ',text)
    return re.sub(r' +',' ',text).strip()[:DETAIL_MAX].rstrip()


def ovpn_scan(text,interface=None):
    """-> (code, reason text) of ovpn_code: the code and reason_text of the line that decided it ('' for no connect)."""
    # a12-69: GL starts its clients with `--syslog <interface>` - the tag is «ovpnclient3[pid]:», never «openvpn» (MT3000 logread
    # 22.11.2026 «daemon.err ovpnclient1[13955]: TCP: connect to ...»): such a line is an OpenVPN line too (Lua: the same pattern)
    lines=[l for l in (text or '').splitlines() if 'openvpn' in l.lower() or re.search(r'ovpnclient[0-9]+\[[0-9]+\]:',l)]
    if isinstance(interface,str) and interface:
        # a12-69 (Nano a1269 X1; Lua: the same): interface names are whole tokens (ovpnclient1 is not ovpnclient10); a line naming
        # only OTHER interfaces never counts, a line naming none (a generic openvpn line) counts unless this one has own lines
        own=[l for l in lines if interface in re.findall(r'ovpnclient[0-9]+',l)]
        lines=own or [l for l in lines if not re.findall(r'ovpnclient[0-9]+',l)]
    found,line,auth=NO_CONNECT,'',''
    for l in lines[-LOG_LINES:]:
        if 'AUTH_FAILED' in l or 'auth-failure' in l:
            found,line=AUTH_FAILED,l
            if 'AUTH_FAILED' in l:auth=l  # the server's own line (its text after AUTH_FAILED) beats «SIGTERM[soft,auth-failure]»
        elif re.search(r'TLS Error|TLS handshake failed|TLS key negotiation failed',l):found,line=TLS_FAILED,l
    return found,reason_text(auth if found==AUTH_FAILED and auth else line,found)


def ovpn_reason(io,interface):
    return ovpn_reason_full(io,interface)[0]


def ovpn_reason_full(io,interface):
    """a12-70: (code, reason text) from the system log (GL logs its clients' lines, AUTH_FAILED with the server's text)."""
    try:
        rc,out=io['exec'](['logread','-l',str(LOG_LINES)],5)
        return ovpn_scan(out if rc==0 else '',interface)
    except Exception:return NO_CONNECT,''


def change_evidence(protocol,reason=None,shook=False):
    """a12-69 (the pure part of note_change_failed; Lua twin change_evidence; shared cases server_health_cases.json 'change'): the
    evidence code of a rolled back change, or None (no evidence: the server answered, the check failed elsewhere).
    WireGuard: a handshake since the change (shook) -> None, else WG-SERVER-NO-HANDSHAKE. OpenVPN: the tunnel came up -> None (a-70: even
    with an AUTH_FAILED / TLS line in the log - that line is older); else AUTH_FAILED / TLS in the log count; otherwise the tunnel came up (shook = netifd reports the interface up: the server connected) -> None, else
    OVPN-SERVER-NO-CONNECT. MT3000 22.11.2026 (-68): 40354_2041/2042 were up within 15 s, nothing passed in 60 s, and each was
    recorded «did not connect in time» - a false «dead server» count."""
    if protocol=='wireguard':return None if shook is True else NO_HANDSHAKE
    if protocol!='openvpn':return None
    # a12-70 NANO-A (Nano a1269 X1): a tunnel that came up has passed TLS and auth with THIS server - an AUTH_FAILED / TLS line
    # in `logread -l` is then an older line of the same ovpnclientN (the previous failed change): never evidence against this one
    if shook is True:return None
    if reason in (AUTH_FAILED,TLS_FAILED):return reason
    return NO_CONNECT


def change_verdict(io,pending,shook=None):
    """a12-70: (code, detail) of a server change that did not come up, before anything is recorded: the code of
    change_evidence (None: no evidence) and the detail - the reason text of an OpenVPN AUTH_FAILED / TLS line (GL's log of the
    client), else '<wait> s'. The supervisor decides on an AUTH_FAILED (server_pick.auth_decide) before it is recorded."""
    try:
        protocol=pending.get('protocol')
        if protocol=='wireguard':
            code=change_evidence(protocol,None,shook is True)
            return code,'%d s'%pending.get('wait',20)
        if protocol=='openvpn':
            reason,text=ovpn_reason_full(io,pending.get('interface'))
            code=change_evidence(protocol,reason,shook is True)
            return code,(text if code in (AUTH_FAILED,TLS_FAILED) and text else '%d s'%pending.get('wait',OVPN_WAIT))
    except Exception:pass
    return None,''


def note_change_failed(io,pending,now,shook=None,verdict=None):
    """A server change that did not come up (pair rollback or a failed lane verification): the code from change_evidence
    (WireGuard: the handshake; OpenVPN: the system log, and a12-69 whether the tunnel came up), recorded unless None.
    pending: {tunnel_id, protocol, interface, line}; verdict: a change_verdict already taken (a12-70). -> (code, detail).
    Never raises."""
    try:
        code,detail=verdict if isinstance(verdict,tuple) and len(verdict)==2 else change_verdict(io,pending,shook)
        if code:record_fail(io,pending.get('tunnel_id'),pending.get('protocol'),pending.get('line'),code,now,detail)
        return code,detail
    except Exception:return None,''


def changed_since(io,tunnel_id,stamp):
    """Nano d1 X1: the supervisor recorded a server change of this tunnel (server-pick-state.json 'last', written at a verified
    change) at or after the published block's time - its 'current' may be the old server. Unreadable: True (no stamp)."""
    try:
        state=json.loads(io['read'](io['runtime']+'/server-pick-state.json') or '{}')
        last=(state.get('last') or {}).get(str(tunnel_id)) if isinstance(state,dict) and isinstance(state.get('last') or {},dict) else None
        t=_int(last.get('time')) if isinstance(last,dict) else None
        return t is not None and (stamp is None or t>=stamp)
    except Exception:return True


def monitor_ok(io,picked,rows,now):
    """The monitor's periodic «still works» stamp: the current server of every tunnel whose channel check passed in this pass
    (rows = status profiles: a healthy channel has 'code': null), at most every OK_REFRESH s per server. A server with a
    failure recorded after the published block (a change may have happened since) is not stamped. Never raises."""
    try:
        healthy={r.get('interface') for r in rows or [] if isinstance(r,dict) and 'code' in r and r.get('code') is None and isinstance(r.get('interface'),str)}
        if not healthy or not isinstance(picked,dict):return
        state=None;changed=False
        for t in picked.get('tunnels') or []:
            if not isinstance(t,dict) or t.get('interface') not in healthy or not isinstance(t.get('current'),str):continue
            if state is None:state=read(io)
            e=state['servers'].get(key(t.get('tunnel_id'),t['current']) or '')
            stamp=_int(picked.get('time'))
            if e is not None and e['last_fail'] is not None and (stamp is None or e['last_fail']>=stamp):continue
            if changed_since(io,t.get('tunnel_id'),stamp):continue  # Nano d1 X1: a verified change after the block
            state,c,before=ok(state,t.get('tunnel_id'),t.get('protocol'),t['current'],now,OK_REFRESH)
            changed=changed or c
        if changed:_save(io,state)
    except Exception:pass


def still_due(io,tunnel_id,profile,now):
    """The file still says the notice of this server is due (the page view may be one pass old)."""
    e=read(io)['servers'].get(key(tunnel_id,profile) or '')
    return e is not None and due(e,now)


def mark_notified(io,tunnel_id,profile,now):
    """The time of a confirmed Telegram notice of this server (read-change-write). -> True when written."""
    state=read(io);e=state['servers'].get(key(tunnel_id,profile) or '');t=_int(now)
    if e is None or t is None:return False
    e['notified']=t
    return _save(io,state)
