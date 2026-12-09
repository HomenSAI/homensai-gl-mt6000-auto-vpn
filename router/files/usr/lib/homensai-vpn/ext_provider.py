# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""«Внешние причины», group A «VPN-провайдер» A1-A5 (owner 22.11.2026 ~14:05: «когда работа продукта показывает проблемы на
стороне провайдера, как сегодня на стенде, записывать их как ошибки и показывать пользователю: у вашего VPN-провайдера такая-то
проблема, что это и почему»). Lua twin: lua/ext_provider.lua (the same names, arithmetic and texts; shared cases
router/tests/ext_provider_cases.json). Contract: the internal design notes (new_state / observe / detect).

The module NEVER detects anything itself and never switches anything: it aggregates what the product already records -
server_pick STATE 'auth_recent' (every AUTH_FAILED: time + host; server_pick.auth_decide), the account session budget at that
moment (server_pick.with_budget used / limit: VPN-SRV-066 / 069), server_health evidence per server (VPN-SRV-063
WG-SERVER-SILENT, 064 WG-SERVER-LOADED, 054 AUTH_FAILED, last_ok / last_fail) and the WAN link - into five patterns:
  A1 PROVIDER-LOGIN-RATE-LIMIT   AUTH_FAILED on >= hosts_min different hosts within WINDOW s while the account is below its
       limit, two refusals <= CLUSTER s apart (no cluster rule in the one-shot check: its logins are spaced on purpose); a
       refused server that worked again within REACCEPT s raises the confidence (stand 22.11 «X2 при 1 туннеле»);
  A2 PROVIDER-ACCOUNT-SESSION-LIMIT  >= SESSION_MIN refusals within WINDOW s, ALL at / near the limit (used >= limit - NEAR);
  A3 PROVIDER-SERVER-SILENT-TO-KEY   a WireGuard server with >= SILENT_MIN silent probes and no success since, while another
       server of the same provider answered within ANSWER_FRESH s (stand 22.11 X1: de684 / de688 silent, de1554 0.17 s);
  A4 PROVIDER-SERVER-OVERLOADED      >= LOADED_MIN cookie-only probes and no success since;
  A5 PROVIDER-WIDE-OUTAGE            >= OUTAGE_MIN servers of one provider failed within OUTAGE_WINDOW s, >= OUTAGE_SHARE % of
       its servers seen then, none worked since, and the WAN link is up (a WAN outage is never A5).
State: fixed-size - the refusal ring (AUTH_MAX), the one-shot check servers (CHECK_MAX) and REFERENCES to the last pass objects.
"""
GROUP='A';NAME='provider'
WINDOW=600;CLUSTER=10;REACCEPT=600;AUTH_KEEP=1800;AUTH_MAX=32;NEAR=1;SESSION_MIN=2;SILENT_MIN=2;LOADED_MIN=2
FRESH=3600;ANSWER_FRESH=7*3600;OUTAGE_WINDOW=600;OUTAGE_MIN=3;OUTAGE_SHARE=60;CHECK_MAX=6
HOSTS_DEFAULT=2;HOSTS_MIN=2;HOSTS_MAX=5
SILENT='WG-SERVER-SILENT';LOADED='WG-SERVER-LOADED'
LOGIN_RATE='PROVIDER-LOGIN-RATE-LIMIT';SESSION_LIMIT='PROVIDER-ACCOUNT-SESSION-LIMIT';SILENT_KEY='PROVIDER-SERVER-SILENT-TO-KEY'
OVERLOADED='PROVIDER-SERVER-OVERLOADED';OUTAGE='PROVIDER-WIDE-OUTAGE'
PATTERNS=(LOGIN_RATE,SESSION_LIMIT,SILENT_KEY,OVERLOADED,OUTAGE)
LETTER={LOGIN_RATE:'A1',SESSION_LIMIT:'A2',SILENT_KEY:'A3',OVERLOADED:'A4',OUTAGE:'A5'}
AREA='VPN-EXT-';NUMERIC='005-016-'
_CODES={
    LOGIN_RATE:('001','Вероятно, VPN-провайдер ограничивает частоту входов','The VPN provider likely limits the login rate'),
    SESSION_LIMIT:('002','Вероятно, исчерпан лимит подключений аккаунта VPN','The VPN account connection limit is likely reached'),
    SILENT_KEY:('003','Вероятно, сервер провайдера не отвечает на наш ключ','A provider server likely ignores our key'),
    OVERLOADED:('004','Вероятно, сервер провайдера перегружен','A provider server is likely overloaded'),
    OUTAGE:('005','Вероятно, сбой у VPN-провайдера: не отвечают многие серверы','Likely a VPN provider outage: many servers fail'),
}
CODES={code:(AREA+n,NUMERIC+n,ru,en) for code,(n,ru,en) in _CODES.items()}
CONFIDENCE=('low','medium','high')
CHECK_VERDICTS=('ok','silent','loaded','auth_failed','no_connect')
import re
_HOST=re.compile(r'[A-Za-z0-9][A-Za-z0-9.:_-]{0,252}')
_NAME=re.compile(r'[A-Za-z0-9][A-Za-z0-9 ._:+-]{0,39}')

def _int(v):
    return v if isinstance(v,int) and not isinstance(v,bool) and 0<=v<2**53 else None


def hosts_of(v):
    """The setting provider_diag_hosts (P1: different refused hosts within 10 min): HOSTS_MIN..HOSTS_MAX, else HOSTS_DEFAULT."""
    if isinstance(v,str) and v.isdigit() and len(v)<=2:v=int(v)
    if isinstance(v,bool) or not isinstance(v,int) or not HOSTS_MIN<=v<=HOSTS_MAX:return HOSTS_DEFAULT
    return v


def name_of(v):
    return v if isinstance(v,str) and _NAME.fullmatch(v) else None


def _near(r):
    return r['used'] is not None and r['limit'] is not None and r['used']>=r['limit']-NEAR


def _servers(health):
    servers=health.get('servers') if isinstance(health,dict) and isinstance(health.get('servers'),dict) else {}
    return [servers[k] for k in sorted(servers) if isinstance(servers[k],dict)]


def _providers(picked):
    """tunnel_id -> provider name from the published server_pick block."""
    out={}
    for row in (picked or {}).get('tunnels') or [] if isinstance(picked,dict) else []:
        if isinstance(row,dict) and _int(row.get('tunnel_id')) is not None:out[row['tunnel_id']]=name_of(row.get('provider'))
    return out


def _ev(e,code,now):
    ev=(e.get('evidence') or {}).get(code)
    if not isinstance(ev,dict) or _int(ev.get('count')) is None or _int(ev.get('last')) is None or not 0<=now-ev['last']<FRESH:return None
    return ev


def _ok_since(e,t):
    return _int(e.get('last_ok')) is not None and e['last_ok']>=t


def _login(ctx):
    """A1 (P1) + A2 (P2) from the refusals of the window."""
    state,health,now,hosts_min=ctx['state'],ctx['health'],ctx['now'],ctx['hosts_min']
    rows=[r for r in state['auth'] if 0<=now-r['t']<WINDOW]
    if not rows:return []
    out=[]
    below=[r for r in rows if not _near(r)]
    hosts=sorted({r['host'] for r in below})
    gaps=[b['t']-a['t'] for a,b in zip(below,below[1:])]
    # the one-shot check spaces its logins CHECK_GAP s apart (the rate limit itself): no cluster rule there (ctx 'cluster' None)
    if len(hosts)>=hosts_min and gaps and (ctx['cluster'] is None or min(gaps)<=ctx['cluster']):
        back=0
        for e in _servers(health):
            ev=(e.get('evidence') or {}).get('OVPN-SERVER-AUTH-FAILED')
            if (e.get('protocol')=='openvpn' and isinstance(ev,dict) and _int(ev.get('last')) is not None and 0<=now-ev['last']<WINDOW+REACCEPT
                    and _int(e.get('last_ok')) is not None and 0<e['last_ok']-ev['last']<=REACCEPT):back+=1
        used=[r['used'] for r in below if r['used'] is not None];limit=[r['limit'] for r in below if r['limit'] is not None]
        conf=2 if back>=1 and len(hosts)>=3 else 1 if back>=1 or len(hosts)>=3 else 0
        out.append((LOGIN_RATE,below[0]['provider'],below[0]['t'],conf,
                    {'refusals':len(below),'hosts':len(hosts),'gap_s':min(gaps),'accepted_again':back,
                     'used':max(used) if used else None,'limit':max(limit) if limit else None},hosts[:8]))
    if len(rows)>=SESSION_MIN and not below:
        full=all(r['used']>=r['limit'] for r in rows)
        out.append((SESSION_LIMIT,rows[0]['provider'],rows[0]['t'],2 if full else 1,
                    {'refusals':len(rows),'hosts':len({r['host'] for r in rows}),'used':max(r['used'] for r in rows),'limit':max(r['limit'] for r in rows)},
                    sorted({r['host'] for r in rows})[:8]))
    return out


def _wireguard(ctx):
    """A3 (P3) + A4 (P4) from the WireGuard probe evidence."""
    health,picked,now=ctx['health'],ctx['picked'],ctx['now']
    names=_providers(picked);groups={}
    for e in _servers(health):
        if e.get('protocol')!='wireguard' or _int(e.get('tunnel_id')) is None:continue
        g=groups.setdefault(names.get(e['tunnel_id']) or '',{'silent':[],'loaded':[],'answer':0})
        s,c=_ev(e,SILENT,now),_ev(e,LOADED,now)
        if s and s['count']>=SILENT_MIN and not _ok_since(e,s['last']):g['silent'].append((e,s))
        elif c and c['count']>=LOADED_MIN and not _ok_since(e,c['last']):g['loaded'].append((e,c))
        elif _int(e.get('last_ok')) is not None and 0<=now-e['last_ok']<ANSWER_FRESH:g['answer']+=1
    out=[]
    for name in sorted(groups):
        g=groups[name]
        if g['silent'] and g['answer']>=1:
            probes=sum(ev['count'] for _,ev in g['silent'])
            out.append((SILENT_KEY,name or None,min(ev['first'] for _,ev in g['silent']),2 if probes>=4 and g['answer']>=2 else 1,
                        {'servers':len(g['silent']),'probes':probes,'answering':g['answer']},sorted(e['profile'] for e,_ in g['silent'])[:8]))
        if g['loaded']:
            probes=sum(ev['count'] for _,ev in g['loaded'])
            out.append((OVERLOADED,name or None,min(ev['first'] for _,ev in g['loaded']),2 if probes>=4 else 1,
                        {'servers':len(g['loaded']),'probes':probes},sorted(e['profile'] for e,_ in g['loaded'])[:8]))
    return out


def _outage(ctx):
    """A5 (P5): most servers of one provider failed together while the WAN link is up."""
    health,picked,now,wan_ok=ctx['health'],ctx['picked'],ctx['now'],ctx['wan_ok']
    if wan_ok is not True:return []
    names=_providers(picked);groups={}
    for e in _servers(health):
        if _int(e.get('tunnel_id')) is None:continue
        f,o=_int(e.get('last_fail')),_int(e.get('last_ok'))
        fresh_f=f is not None and 0<=now-f<OUTAGE_WINDOW;fresh_o=o is not None and 0<=now-o<OUTAGE_WINDOW
        if not fresh_f and not fresh_o:continue
        g=groups.setdefault(names.get(e['tunnel_id']) or '',{'seen':0,'failed':[],'ok':0})
        g['seen']+=1
        if fresh_f and (o is None or o<f):g['failed'].append(e)
        else:g['ok']+=1
    out=[]
    for name in sorted(groups):
        g=groups[name];n=len(g['failed'])
        if n>=OUTAGE_MIN and n*100>=OUTAGE_SHARE*g['seen'] and g['ok']==0:
            out.append((OUTAGE,name or None,min(e['last_fail'] for e in g['failed']),2 if n>=5 else 1,
                        {'failed':n,'seen':g['seen']},sorted(e['profile'] for e in g['failed'])[:8]))
    return out


# Pattern groups plug in here (the internal design notes: A VPN provider, later B ISP / WAN, C uplink
# Wi-Fi, D GL firmware, E router): (group, detector); a detector takes the context {'state', 'health', 'picked', 'now', 'wan_ok',
# 'hosts_min'} and returns findings (pattern, provider, since, confidence 0..2, evidence {name: int}, servers). A new pattern
# also needs its code in _CODES, its letter in LETTER, its place in PATTERNS and its TEXTS.

def new_state():
    """The empty state: 'auth' the refusal ring, 'check' the one-shot servers (None outside a check), 'last' the last pass."""
    return {'auth':[],'check':None,'last':None}


def _account(picked):
    for a in (picked or {}).get('accounts') or [] if isinstance(picked,dict) else []:
        if isinstance(a,dict) and _int(a.get('openvpn')) and a['openvpn']>0:return a
    return None


def observe(state,event):
    """'pass': the refusals of auth_recent not seen yet go into the ring with the budget of this moment; the last pass is
    remembered (references). 'check_result': one result of the one-shot check (a fresh state per check). Others: ignored."""
    if not isinstance(event,dict) or _int(event.get('t')) is None:return
    now=event['t']
    if event.get('kind')=='pass':
        picked=event.get('picked') if isinstance(event.get('picked'),dict) else None
        acc=_account(picked);settings=event.get('settings') if isinstance(event.get('settings'),dict) else {}
        used=_int(acc.get('used')) if acc else None;limit=_int(acc.get('limit')) if acc else None
        provider=name_of(acc.get('account')) if acc else None
        seen={(r['t'],r['host']) for r in state['auth']}
        for r in event.get('auth_recent') if isinstance(event.get('auth_recent'),list) else []:
            if not isinstance(r,dict) or _int(r.get('t')) is None or not isinstance(r.get('host'),str) or not _HOST.fullmatch(r['host']):continue
            if (r['t'],r['host']) in seen or not 0<=now-r['t']<AUTH_KEEP:continue
            state['auth'].append({'t':r['t'],'host':r['host'],'provider':provider,'used':used,'limit':limit});seen.add((r['t'],r['host']))
        state['auth']=sorted([r for r in state['auth'] if 0<=now-r['t']<AUTH_KEEP],key=lambda r:(r['t'],r['host']))[-AUTH_MAX:]
        state['last']={'health':event.get('health') if isinstance(event.get('health'),dict) else None,'picked':picked,
                       'wan_ok':event.get('wan_ok'),'hosts_min':hosts_of(settings.get('provider_check_hosts')),'cluster':CLUSTER}
        return
    if event.get('kind')=='check_result':
        step=event.get('step');v=event.get('verdict')
        if not isinstance(step,dict) or step.get('kind') not in ('wireguard','openvpn') or _int(step.get('tunnel_id')) is None or v not in CHECK_VERDICTS:return
        if not isinstance(step.get('profile'),str) or not _HOST.fullmatch(step['profile']):return
        if state['check'] is None:state['check']={'servers':{},'tunnels':{},'budget':event.get('budget') if isinstance(event.get('budget'),dict) else None,'wan_ok':True}
        c=state['check']
        if event.get('wan_ok') is False:c['wan_ok']=False  # Nano 06bfd8c3 X2: the WAN fell during the check: never A5
        name='%d:%s'%(step['tunnel_id'],step['profile'])
        if name not in c['servers'] and len(c['servers'])>=CHECK_MAX:return
        c['tunnels'][step['tunnel_id']]=name_of(step.get('provider'))
        e=c['servers'].setdefault(name,{'tunnel_id':step['tunnel_id'],'protocol':step['kind'],'profile':step['profile'],'last_ok':None,'last_fail':None,'evidence':{}})
        if v=='ok':
            e['last_ok']=now;return
        e['last_fail']=now
        code={'silent':SILENT,'loaded':LOADED,'auth_failed':'OVPN-SERVER-AUTH-FAILED'}.get(v,'OVPN-SERVER-NO-CONNECT')
        # one silent / cookie-only probe already holds >= 2 initiations (stand X1): it counts as SILENT_MIN / LOADED_MIN
        e['evidence'][code]={'count':SILENT_MIN if v=='silent' else LOADED_MIN if v=='loaded' else 1,'first':now,'last':now}
        if v=='auth_failed':
            b=c['budget'] or {}
            state['auth']=(state['auth']+[{'t':now,'host':step['host'] if isinstance(step.get('host'),str) and _HOST.fullmatch(step['host']) else step['profile'],
                                           'provider':name_of(step.get('provider')),'used':_int(b.get('used')),'limit':_int(b.get('limit'))}])[-AUTH_MAX:]


def detect(state,now):
    """The findings of the contract (shared cases 'detect'): [{group, pattern, code, db, numeric, confidence, since, subject,
    evidence, servers, explain {ru,en}, advice {ru,en}}] in the order of PATTERNS."""
    if state['check'] is not None:
        c=state['check']
        ctx={'state':state,'health':{'servers':c['servers']},'picked':{'tunnels':[{'tunnel_id':k,'provider':c['tunnels'][k]} for k in sorted(c['tunnels'])]},
             'now':now,'wan_ok':c.get('wan_ok') is not False,'hosts_min':HOSTS_DEFAULT,'cluster':None}
    elif state['last'] is not None:
        ctx=dict(state['last'],state=state,now=now)
    else:
        ctx={'state':state,'health':None,'picked':None,'now':now,'wan_ok':None,'hosts_min':HOSTS_DEFAULT,'cluster':CLUSTER}
    found=_login(ctx)+_wireguard(ctx)+_outage(ctx)
    first={}
    for f in found:first.setdefault(f[0],f)
    out=[]
    for p in PATTERNS:
        if p not in first:continue
        _,name,since,conf,evidence,servers=first[p]
        db,numeric,ru,en=CODES[p];t=TEXTS[p]
        out.append({'group':GROUP,'pattern':p,'code':p,'db':db,'numeric':numeric,'confidence':CONFIDENCE[conf],'since':min(since,now),
                    'subject':name,'evidence':evidence,'servers':servers,
                    'explain':{'ru':t[0][0]+' '+t[0][1],'en':t[1][0]+' '+t[1][1]},
                    'advice':{'ru':'Что делает Auto: '+t[0][2]+' Что можете сделать вы: '+t[0][3],'en':'What Auto does: '+t[1][2]+' What you can do: '+t[1][3]}})
    return out


# ---- texts (every one says «вероятно» / «likely»: never a certainty) ------------------------------------------------
TEXTS={
    LOGIN_RATE:(('Сервер VPN отказал во входе (AUTH_FAILED) на нескольких разных серверах за короткое время, хотя подключений аккаунта меньше лимита. Отказы идут кучками, а тот же сервер через несколько минут снова пускает.',
                 'Вероятно, VPN-провайдер ограничивает частоту или серию входов (по аккаунту, серверу или IP — со стороны роутера не видно). Пароль верный: иначе отказывали бы все серверы всегда.',
                 'Auto делает паузу 2 мин после отказа, не наказывает серверы при отказах на разных хостах, не перебирает серверы подряд и останавливает клиент полосы на паузу, чтобы прошивка не повторяла вход каждые 7 с.',
                 'Предпочитайте WireGuard (у него этой проблемы нет); держите в пулах OpenVPN серверы, которые реже отказывают; не подключайте один аккаунт на много устройств одновременно.'),
                ('The VPN refused the login (AUTH_FAILED) on several different servers within a short time although the account has fewer connections than its limit. The refusals come in clusters and the same server accepts again a few minutes later.',
                 'Most likely the VPN provider limits the login rate or burst (per account, server or IP - the router cannot see which). The password is right: otherwise every server would refuse every time.',
                 'Auto pauses 2 min after a refusal, penalises no server when different hosts refuse, never cycles servers in a row and holds the lane client so that the firmware stops retrying every 7 s.',
                 'Prefer WireGuard (it has no such problem); keep OpenVPN servers that refuse less often; avoid many simultaneous devices on one account.')),
    SESSION_LIMIT:(('Отказы во входе (AUTH_FAILED) приходят только тогда, когда подключений аккаунта столько же, сколько разрешает лимит, или на одно меньше.',
                    'Вероятно, у аккаунта VPN заняты все подключения: наши туннели и ваши другие устройства (телефон, другой роутер).',
                    'Auto не открывает пробных подключений сверх лимита и 30 мин не открывает новых сессий OpenVPN; серверы не наказываются.',
                    'Отключите VPN на других устройствах этого аккаунта или поправьте «Лимит подключений аккаунта» и «Занято другими устройствами».'),
                   ('Login refusals (AUTH_FAILED) come only while the account has as many connections as its limit allows, or one fewer.',
                    'Most likely every connection of the VPN account is taken: our tunnels plus your other devices (a phone, another router).',
                    'Auto opens no test connection beyond the limit and no new OpenVPN session for 30 min; no server is penalised.',
                    'Disconnect the VPN on other devices of this account or correct «Account connection limit» and «Used by other devices».')),
    SILENT_KEY:(('Сервер WireGuard не прислал ни одного пакета на несколько пробных рукопожатий, а другие серверы того же провайдера с тем же ключом отвечают.',
                 'Вероятно, этот сервер провайдера не принимает наш ключ (ключ не разослан на сервер, сервер в обслуживании или отбрасывает трафик). Со стороны роутера причину не видно.',
                 'Auto не выбирает этот сервер, пока он молчит, и показывает его в «Серверы, которые не проходят проверку».',
                 'Замените сервер в панели GL.iNet → VPN на другой этого провайдера; если молчат многие — обновите конфигурацию WireGuard у провайдера.'),
                ('A WireGuard server sent not a single packet to several test handshakes while other servers of the same provider answer the same key.',
                 'Most likely this provider server does not accept our key (the key is not on that server, the server is in maintenance or drops the traffic). The router cannot see the cause.',
                 'Auto does not pick this server while it is silent and lists it under «Servers failing their checks».',
                 'Replace the server in the GL.iNet panel → VPN with another one of this provider; if many are silent, renew the WireGuard configuration at the provider.')),
    OVERLOADED:(('Сервер WireGuard на пробные рукопожатия отвечает только cookie (просьбой повторить позже) и не завершает рукопожатие.',
                 'Вероятно, сервер провайдера перегружен: WireGuard отвечает cookie, когда сервер под нагрузкой.',
                 'Auto не выбирает этот сервер, пока он отвечает только cookie; через время он может снова работать.',
                 'Обычно ничего делать не нужно. Если это повторяется днями — замените сервер в панели GL.iNet → VPN.'),
                ('A WireGuard server answers test handshakes only with a cookie (a request to retry later) and never completes the handshake.',
                 'Most likely the provider server is overloaded: WireGuard answers with a cookie when the server is under load.',
                 'Auto does not pick this server while it answers only with a cookie; it may work again later.',
                 'Usually nothing to do. If it repeats for days, replace the server in the GL.iNet panel → VPN.')),
    OUTAGE:(('Большинство серверов одного провайдера не прошли проверку в одни и те же минуты, а подключение роутера к интернету (WAN) при этом есть.',
             'Вероятно, сбой на стороне VPN-провайдера (авария, обслуживание или блокировка его сети).',
             'Auto держит рабочий канал, если он есть, и не наказывает серверы за общий сбой сверх обычных правил.',
             'Проверьте страницу состояния провайдера; если сбой долгий — добавьте канал другого провайдера.'),
            ('Most servers of one provider failed their checks in the same minutes while this router\'s Internet connection (WAN) is up.',
             'Most likely an outage on the VPN provider side (an incident, maintenance or a block of its network).',
             'Auto holds a working channel if there is one and penalises no server for a common outage beyond the usual rules.',
             'Check the provider\'s status page; if the outage lasts, add a channel of another provider.')),
}
