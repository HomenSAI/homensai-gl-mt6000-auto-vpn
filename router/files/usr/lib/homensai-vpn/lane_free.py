# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Lanes: the free route BEHAVIOUR glue (a12-19, owner spec 12.11.2026 «Свободный маршрут»).

Python counterpart of lua/lane_free.lua (shared cases router/tests/lane_free_cases.json). Pure logic, no I/O. It connects
the decision modules free_route (level 1 plan) and free_route_borrow (level 2 donor choice) to the lanes dispatcher and the
apply engine, which stay the only path of a change (lane_dispatch -> lane_apply.REQUEST -> the Auto supervisor's lock,
journal, backup, verification through the tunnel, rollback, resume, the shared budget; the owner's Stop wins there):

  free_settings  a lane's free route of settings.lanes_config (setup_lanes): 0/1/2 and its check address. A Stable lane can
                 hold a level > 0 only after the owner confirmed the warning (setup_config.lanes_payload refuses it
                 otherwise), so a stored level > 0 counts as stable_confirmed;
  pool_of        the any-country pool of a lane: every server of the SAME protocol in the other GL tunnels of the lanes view
                 (each tunnel lists its GL profiles), with its country; never WAN, never another protocol;
  free_move      level 1: when the dispatcher has nothing better than 'blocked' (or 'country' for a confirmed Stable lane),
                 the first alive server of the carrying protocol in free_route.plan's order (own chain first, then the
                 pool) becomes a server move inside the lane's own tunnel (reason 'free-route'), with country_change
                 {from, to} when its country differs from the lane's; a country whose check address was found blocked is
                 skipped (one next country per round: the shared budget and one apply at a time keep it at one);
  borrow         level 2: free_route_borrow.borrow for the lanes the owner chose with free_route 2 - the DECISION only
                 ('would borrow donor X'); applied state FREE-ROUTE-L2-PENDING: no route rule destination is changed;
  check          the optional check address after a country change: curl through the lane's tunnel device, the
                 verdict from the HTTP status, the body size and the words of common block pages (documented below);
  texts          the journal line (LANE-COUNTRY-CHANGED / LANE-CHECK-BLOCKED) and the one Telegram message.
"""
import re

import free_route
import free_route_borrow

L2_PENDING=free_route.L2_PENDING
COUNTRY_CHANGED='LANE-COUNTRY-CHANGED'
CHECK_BLOCKED='LANE-CHECK-BLOCKED'
LEVELS=(0,1,2)
URL_MAX=200
CHECK_SECONDS=8
CHECK_MAX_BYTES=65536
# The check verdict (owner 12.11.2026: "в новой стране сайт закрыт (блок-страница/ошибка)"):
#   blocked  HTTP 403 / 451, or HTTP 2xx whose body has a block-page phrase below, or HTTP 2xx shorter than SMALL_BODY bytes
#            (a geo-block answer is a short notice; a real page is longer);
#   ok       any other HTTP 2xx or 3xx (a redirect is an answer of the site itself);
#   unknown  no HTTP answer (timeout, DNS, TLS) or another status: the tunnel may be at fault, not the country - nothing is
#            concluded and the lane stays where it is.
SMALL_BODY=256
BLOCK_WORDS=('not available in your country','not available in your region','unavailable in your country',
             'unavailable in your region','not available in your location','blocked in your country','geo-restricted',
             'geoblocked','access denied','недоступен в вашей стране','недоступно в вашей стране','доступ ограничен')
_URL=re.compile(r'https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[!-~]*)?')
_DEVICE=re.compile(r'[A-Za-z0-9_.-]{1,15}')
TELEGRAM={'ru':('HomenSAI Auto VPN: полоса {n}: страна выхода сменилась {a} → {b} (свой сервер недоступен)','Сервер: {s}','Код {k}.'),
          'en':('HomenSAI Auto VPN: lane {n}: the exit country changed {a} → {b} (own server unavailable)','Server: {s}','Code {k}.')}


def _dict(value):return value if isinstance(value,dict) else {}


def _list(value):return value if isinstance(value,list) else []


def _int(value):return value if isinstance(value,int) and not isinstance(value,bool) else None


def free_settings(settings,lane_id):
    """{'free_route','stable_confirmed','character','check_url'} of one lane (settings: the owner settings of inventory)."""
    import lane_dispatch
    settings=_dict(settings);level=0;url='';purpose=''
    for row in _list(settings.get('lanes_config'))[:64]:
        if isinstance(row,dict) and _int(row.get('lane_id')) is not None and str(row['lane_id'])==str(lane_id):
            if _int(row.get('free_route')) in LEVELS:level=row['free_route']
            value=row.get('check_url')
            url=value if isinstance(value,str) and len(value)<=URL_MAX and _URL.fullmatch(value) else ''
            purpose=_purpose(row.get('purpose'))
            break
    return {'free_route':level,'stable_confirmed':level>0,'character':lane_dispatch.character(settings,lane_id),'check_url':url,'purpose':purpose}


def _purpose(value):
    """The owner's lane name of the wizard (setup_lanes: at most 40 characters, no control characters), else ''."""
    if not isinstance(value,str) or len(value.encode('utf-8'))>160 or any(ord(c)<32 or ord(c)==127 for c in value):return ''
    return value


def name_purposes(view,settings):
    """The lanes view with each lane's purpose from settings.lanes_config (owner 12.11.2026: the wizard's name everywhere a
    lane is named - the journal, Telegram, the completeness findings, «Многополосный режим»). Changes the view in place."""
    names={}
    for row in _list(_dict(settings).get('lanes_config'))[:64]:
        if isinstance(row,dict) and _int(row.get('lane_id')) is not None and _purpose(row.get('purpose')):
            names.setdefault(row['lane_id'],_purpose(row['purpose']))
    for lane in _list(_dict(view).get('lanes')):
        if isinstance(lane,dict) and _int(lane.get('lane_id')) in names:lane['purpose']=names[lane['lane_id']]
    return view


def pool_of(lanes,lane_id):
    """{protocol: [server rows]} of the other tunnels of the lanes view (the same protocol only)."""
    out={'wireguard':[],'openvpn':[]}
    for lane in _list(lanes):
        if not isinstance(lane,dict) or str(lane.get('lane_id'))==str(lane_id):continue
        for p in _list(lane.get('protocols')):
            if isinstance(p,dict) and p.get('protocol') in out:
                out[p['protocol']].extend(s for s in _list(p.get('servers')) if isinstance(s,dict))
    return out


def free_move(lane,lanes,fr,carrying,now,skip_country=None):
    """The level-1 server move of a lane, or None: {'from','to','country_change','free_route'} inside the carrying tunnel."""
    if not isinstance(lane,dict) or not isinstance(carrying,dict) or _dict(fr).get('free_route',0)<1:return None
    plan=free_route.plan(dict(lane,pool=pool_of(lanes,lane.get('lane_id'))),None,fr,now)
    if plan['level']<1:return None
    cur=next((s for s in _list(carrying.get('servers')) if isinstance(s,dict) and s.get('current') is True),None)
    if cur is None or not isinstance(cur.get('profile'),str):return None
    home=free_route.lane_country(fr,lane,[r for r in plan['order'] if r['source']=='chain'])
    for r in plan['order']:
        if r['alive'] is not True or r['protocol']!=carrying.get('protocol') or not r['profile'] or r['profile']==cur['profile']:continue
        if skip_country and r['country']==skip_country:continue
        change={'from':home,'to':r['country']} if home and r['country'] and r['country']!=home else None
        return {'from':cur['profile'],'to':r['profile'],'country_change':change,'free_route':plan['level']}
    return None


def borrow(view,settings,now):
    """The level-2 decision for the chosen lanes with free_route 2, or None when no chosen lane asks for level 2.
    -> free_route_borrow.borrow(...) plus 'applied': FREE-ROUTE-L2-PENDING (nothing is applied in this version)."""
    import lane_dispatch
    lanes=[l for l in _list(_dict(view).get('lanes')) if isinstance(l,dict)]
    chosen=lane_dispatch.chosen(settings)
    own={}
    for lid in chosen:
        fr=free_settings(settings,lid)
        own[lid]={'free_route':fr['free_route'],'stable_confirmed':fr['stable_confirmed'],'character':fr['character']}
    if not any(own[lid]['free_route']==2 for lid in own):return None
    # only the chosen lanes may borrow; every lane may lend (its free_route 0 keeps it from borrowing)
    for l in lanes:
        lid=str(l.get('lane_id'))
        if lid not in own:own[lid]={'free_route':0,'character':lane_dispatch.character(settings,lid)}
    out=free_route_borrow.borrow(lanes,{'measured':None,'rows':[]},{'lanes':own},now)
    out['applied']=L2_PENDING
    return out


def check_argv(url,device):
    """curl through the lane's tunnel device: the body (at most CHECK_MAX_BYTES) then a last line '<http code> <bytes>'.
    None for an invalid address or device (nothing is run)."""
    if not isinstance(url,str) or len(url)>URL_MAX or not _URL.fullmatch(url):return None
    if not isinstance(device,str) or not _DEVICE.fullmatch(device):return None
    return ['curl','-q','-s','--proto','=http,https','--max-redirs','0','--interface',device,'--connect-timeout','4',
            '-m',str(CHECK_SECONDS),'-r','0-%d'%(CHECK_MAX_BYTES-1),'-A','HomenSAI-AutoVPN-check','-w','\\n%{http_code} %{size_download}',url]


def check_verdict(text):
    """curl output of check_argv -> {'state': 'ok' | 'blocked' | 'unknown', 'http': code | None, 'bytes': n | None}."""
    if not isinstance(text,str):return {'state':'unknown','http':None,'bytes':None}
    at=text.rfind('\n')
    body,tail=(text[:at],text[at+1:]) if at>=0 else ('',text)
    match=re.fullmatch(r'([0-9]{3}) ([0-9]{1,10})',tail.strip())
    if not match:return {'state':'unknown','http':None,'bytes':None}
    code=int(match.group(1));size=int(match.group(2))
    low=''.join(c.lower() if 'A'<=c<='Z' else c for c in body)  # ASCII only, the same bytes as Lua string.lower
    if code in (403,451):state='blocked'
    elif 200<=code<300:state='blocked' if size<SMALL_BODY or any(w in low for w in BLOCK_WORDS) else 'ok'
    elif 300<=code<400:state='ok'
    else:state='unknown'
    return {'state':state,'http':code,'bytes':size}


def _name(lane_id,purpose):
    return '«%s»'%purpose if isinstance(purpose,str) and purpose else str(lane_id)


def log_line(lane_id,change,server_line,check=None,purpose=''):
    """The journal line of a country change (and of a blocked check address)."""
    change=_dict(change)
    line='%s: lane %s%s: exit country %s -> %s (own servers unavailable), server %s'%(COUNTRY_CHANGED,lane_id,' «%s»'%purpose if _purpose(purpose) else '',change.get('from') or '?',
                                                                                change.get('to') or '?',server_line or '?')
    if isinstance(check,dict) and check.get('state')=='blocked':
        line+='; %s: the check address is blocked in %s (HTTP %s, %s bytes)'%(CHECK_BLOCKED,change.get('to') or '?',check.get('http'),check.get('bytes'))
    return line


def _code_line(code,lang):
    """a12-54: the code as the database line (errdb.code_line); the bare code when the table is not on this machine."""
    try:
        import errdb
        return errdb.code_line(code,lang)
    except Exception:
        return code


def telegram_text(lane_id,purpose,change,server_line,lang):
    """The one Telegram message of a country change; lang ru / en, else EN, a blank line, RU."""
    change=_dict(change)
    def block(l):
        t=TELEGRAM[l]
        return '\n'.join((t[0].format(n=_name(lane_id,purpose),a=change.get('from') or '?',b=change.get('to') or '?'),
                          t[1].format(s=server_line or '?'),t[2].format(k=_code_line(COUNTRY_CHANGED,l))))
    if lang in ('ru','en'):return block(lang)
    return block('en')+'\n\n'+block('ru')


def server_line(io,protocol,line):
    """The server display line (server_place.id_line, EN) of a server profile line of the lane's protocol, from the RAM
    server_pick block of io['runtime'] (else protocol + GL id)."""
    import json
    import server_place
    match=free_route._LINE.fullmatch(line) if isinstance(line,str) else None
    if match is None or match.group(1) is not None or protocol not in ('openvpn','wireguard'):return ''
    pid='openvpn:%s_%s'%(match.group(2),match.group(3)) if protocol=='openvpn' else 'wireguard:peer_'+match.group(3)
    try:pick=json.loads(io['read'](io['runtime']+'/server-pick.json') or 'null')
    except Exception:pick=None
    try:places=server_place.places()
    except Exception:places=None
    return server_place.id_line(places,pick,pid,'en')


def after_apply(io,done,row,verify):
    """After a verified (DONE) free-route server move with a country change: the check address once through the lane's
    tunnel device (verify['interface']) and the journal line. -> (the record to keep, the log line) or (done, None)."""
    change=row.get('country_change') if isinstance(row,dict) else None
    if not isinstance(done,dict) or done.get('phase')!='DONE' or not isinstance(change,dict):return done,None
    verify=_dict(verify)
    line=server_line(io,verify.get('protocol'),row.get('to'))
    check=None
    argv=check_argv(row.get('check_url'),verify.get('interface')) if row.get('check_url') else None
    if argv is not None:
        try:_,out=io['exec'](argv,CHECK_SECONDS+4)
        except Exception:out=None
        check=dict(check_verdict(out),country=change.get('to') if isinstance(change.get('to'),str) else '')
    purpose=_purpose(row.get('purpose'))
    rec=dict(done,country_change=change,server_line=line,purpose=purpose)
    if check is not None:rec['check']=check
    return rec,log_line(row.get('lane_id'),change,line,check,purpose)
