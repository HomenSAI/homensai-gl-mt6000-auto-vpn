# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""«Внешние причины», group G: other devices on the same VPN account (a12-70, owner 22.11.2026;
the internal design notes G1; contract the internal design notes).

Lua twin: lua/ext_devices.lua (shared cases router/tests/ext_g1_cases.json). Only REPORTS, never switches.
G1 ACCOUNT-BUSY-OTHER-DEVICES: the VPN account refuses OpenVPN logins (server_pick STATE auth_recent, AUTH_FAILED) on
>= HOSTS_MIN different servers, >= REFUSALS_MIN times, for >= SPAN s (first to last refusal of the WINDOW), while by our own
count (server_pick accounts row: our sessions + the setting «занято другими» = used) the account is below its limit, and no
OpenVPN server of server_health accepted a login since the first refusal. Negatives: at / near the limit is the provider
pattern A2 (PROVIDER-ACCOUNT-SESSION-LIMIT); a refused server that accepts again (the login-rate limit, A1) is not G1; a short
burst (< SPAN s) is not G1. State: references to the last pass objects only (constant size).
"""
import re

GROUP='G'
NAME='devices'
BUSY='ACCOUNT-BUSY-OTHER-DEVICES'
PATTERNS=(BUSY,)
AREA='VPN-EXT-';NUMERIC='005-016-'
CODES={BUSY:(AREA+'045',NUMERIC+'045','Вероятно, аккаунт VPN занят другими устройствами','The VPN account is likely busy with other devices')}
TEXTS={BUSY:({'ru':'VPN-аккаунт отказывает во входе {refusals} раз на {hosts} разных серверах уже {span_s} с, хотя по нашему счёту он не заполнен (наших сессий {ours}, в настройке «занято другими» {other}, лимит {limit}). Вероятно, аккаунт сейчас используют другие устройства.',
               'en':'The VPN account refused the login {refusals} times on {hosts} different servers for {span_s} s although by our count it is not full (our sessions {ours}, setting «busy by others» {other}, limit {limit}). Other devices likely use the account now.'},
              {'ru':'Auto ничего не переключает по этой причине. Отключите VPN на других устройствах этого аккаунта или увеличьте в настройках число «занято другими».',
               'en':'Auto switches nothing for this reason. Disconnect the VPN on other devices of this account or raise the «busy by others» number in the settings.'})}
WINDOW=1800;SPAN=600;SPAN_HIGH=1200;HOSTS_MIN=2;HOSTS_HIGH=3;REFUSALS_MIN=3;NEAR=1;AUTH_MAX=32;SERVERS_MAX=8
_HOST=re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,63}')


def _int(v):
    return v if isinstance(v,int) and not isinstance(v,bool) and 0<=v<2**53 else None


def _dict(v):
    return v if isinstance(v,dict) else {}


def _list(v):
    return v if isinstance(v,list) else []


def _fmt(template,ev):
    def one(m):
        v=ev.get(m.group(1))
        return str(v) if _int(v) is not None else (v if isinstance(v,str) else '-')
    return re.sub(r'\{([a-z_]+)\}',one,template)


def new_state():
    return {'t':None,'auth':None,'picked':None,'health':None}


def observe(state,event):
    if not isinstance(event,dict) or event.get('kind')!='pass' or _int(event.get('t')) is None:return
    state['t']=event['t']
    state['auth']=event.get('auth_recent') if isinstance(event.get('auth_recent'),list) else None
    state['picked']=event.get('picked') if isinstance(event.get('picked'),dict) else None
    state['health']=event.get('health') if isinstance(event.get('health'),dict) else None


def _account(picked):
    for a in _list(_dict(picked).get('accounts')):
        if isinstance(a,dict) and _int(a.get('openvpn')) and _int(a.get('used')) is not None and _int(a.get('limit')):return a
    return None


def detect(state,now):
    a=_account(state['picked'])
    if a is None or a['used']>=a['limit']-NEAR:return []
    rows=[]
    for r in _list(state['auth'])[-AUTH_MAX:]:
        if isinstance(r,dict) and _int(r.get('t')) is not None and isinstance(r.get('host'),str) and _HOST.fullmatch(r['host']) \
                and 0<=now-r['t']<=WINDOW:rows.append((r['t'],r['host']))
    rows.sort()
    hosts=sorted({h for _,h in rows})
    if len(rows)<REFUSALS_MIN or len(hosts)<HOSTS_MIN:return []
    first=rows[0][0];span=rows[-1][0]-first
    if span<SPAN:return []
    servers=_dict(_dict(state['health']).get('servers'))
    for name in sorted(k for k in servers if isinstance(k,str)):
        e=servers[name]
        if isinstance(e,dict) and e.get('protocol')=='openvpn' and _int(e.get('last_ok')) is not None and e['last_ok']>=first:return []
    ev={'refusals':len(rows),'hosts':len(hosts),'span_s':span,'ours':_int(a.get('sessions')),'other':_int(a.get('other')),'limit':a['limit']}
    ex,ad=TEXTS[BUSY]
    return [{'group':GROUP,'pattern':BUSY,'code':BUSY,'db':CODES[BUSY][0],'numeric':CODES[BUSY][1],
             'confidence':'high' if span>=SPAN_HIGH and len(hosts)>=HOSTS_HIGH else 'medium','since':first,
             'subject':a.get('account') if isinstance(a.get('account'),str) and _HOST.fullmatch(a['account']) else None,
             'evidence':ev,'servers':hosts[:SERVERS_MAX],
             'explain':{'ru':_fmt(ex['ru'],ev),'en':_fmt(ex['en'],ev)},'advice':{'ru':_fmt(ad['ru'],ev),'en':_fmt(ad['en'],ev)}}]
