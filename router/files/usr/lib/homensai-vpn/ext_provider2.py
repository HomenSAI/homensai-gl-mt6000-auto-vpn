# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""«Внешние причины», group A (A6-A10, the rest of the VPN provider; A1-A5 are ext_provider of the framework branch) (a12-70,
owner 22.11.2026; contract the internal design notes). Lua twin: lua/ext_provider2.lua (shared cases
router/tests/ext2_cases.json). Only REPORTS, never switches.

  A6  PROVIDER-API-BAD          the provider's server-list API fails (ext_inputs.api {t, ok, why}) API_MIN times in a row over
                                >= API_SPAN s, or answers garbage (why 'garbage' / 'rejected': the list was refused whole)
                                GARBAGE_MIN times; a fetch while the WAN is down (wan_ok false) is not counted;
  A7  PROVIDER-SERVER-RETIRED   a configured server is missing from the provider list, its technology is switched off or it is
                                marked offline (ext_inputs.servers [{host, listed, tech, online}] of the list ext_inputs.api.t);
  A8  PROVIDER-KEY-REJECTED     >= KEY_MIN WireGuard servers silent to our key (server_health evidence WG-SERVER-SILENT of the
                                last KEY_FRESH s), NONE of the WireGuard servers answered in that time, the WAN is up; in the
                                one-shot check: >= CHECK_KEY_MIN WireGuard steps 'silent' and none 'ok' => the key or the account
                                is likely revoked / expired (a single silent server is A3 of ext_provider);
  A9  PROVIDER-TUNNEL-DNS       the provider DNS inside a working tunnel does not answer (ext_inputs.tunnel_dns {t, ok,
                                tunnel_ok}) DNS_MIN checks in a row; a check with the tunnel down is not counted;
  A10 PROVIDER-ENDPOINT-MOVED   a server answers from another address than configured (ext_inputs.endpoints [{host, expected,
                                seen}] of the stamp ext_inputs.endpoints_t), counted once per stamp."""
import ext2_lib as L

GROUP='A';NAME='provider2'
API_MIN=3;API_SPAN=1800;API_HIGH=6;GARBAGE_MIN=2;GARBAGE_WHY=('garbage','rejected')
GONE_MAX=8;SERVERS_MAX=8
KEY_MIN=4;KEY_HIGH=6;KEY_FRESH=3600;SILENT='WG-SERVER-SILENT';CHECK_KEY_MIN=3;CHECK_MAX=8
REACH=('ok','auth_failed','loaded')
DNS_MIN=3;DNS_HIGH=6
EP_MAX=8;EP_MEDIUM=2
API='PROVIDER-API-BAD';RETIRED='PROVIDER-SERVER-RETIRED';KEY='PROVIDER-KEY-REJECTED';DNS='PROVIDER-TUNNEL-DNS'
ENDPOINT='PROVIDER-ENDPOINT-MOVED'
PATTERNS=(API,RETIRED,KEY,DNS,ENDPOINT)
CODES=L.make_codes({
    API:('100','Вероятно, сервис списка серверов VPN-провайдера не работает','The VPN provider server-list service is likely down'),
    RETIRED:('101','Вероятно, сервер выведен провайдером из работы','A server was likely taken out of service by the provider'),
    KEY:('102','Вероятно, ключ или аккаунт VPN больше не принимается','The VPN key or account is likely no longer accepted'),
    DNS:('103','Вероятно, DNS провайдера внутри туннеля не отвечает','The provider DNS inside the tunnel likely does not answer'),
    ENDPOINT:('104','Вероятно, сервер провайдера сменил адрес','A provider server likely changed its address'),
})
TEXTS={
    API:('Сервис списка серверов провайдера не ответил или ответил неправильно {fails} раз подряд за {hours} ч (ответов-мусора: {garbage}). Интернет при этом работает, значит, вероятно, сбой на стороне провайдера.',
         'The provider server-list service failed or answered wrongly {fails} times in a row over {hours} h (garbage answers: {garbage}). The internet works meanwhile, so the fault is likely on the provider side.',
         'Auto продолжает работать по последнему хорошему списку серверов. Проверьте статус сервиса на сайте провайдера; если долго, напишите в его поддержку.',
         'Auto keeps working with the last good server list. Check the service status on the provider website; if it lasts, contact its support.'),
    RETIRED:('Серверов из ваших настроек нет в списке провайдера или они отключены: {count} (нет в списке: {missing}, технология выключена: {tech_off}, не в сети: {offline}). Вероятно, провайдер вывел их на обслуживание или убрал.',
             'Servers of your settings are missing from the provider list or switched off: {count} (not listed: {missing}, technology off: {tech_off}, offline: {offline}). The provider likely put them into maintenance or removed them.',
             'Auto выбирает другие серверы. Замените эти серверы в настройках или включите автоматический выбор сервера.',
             'Auto picks other servers. Replace these servers in the settings or turn on automatic server choice.'),
    KEY:('Ни один сервер WireGuard не отвечает на наш ключ: молчат {silent}, ответили {answered}, интернет при этом работает. Вероятно, ключ отозван или срок аккаунта у провайдера истёк.',
         'No WireGuard server answers our key: {silent} silent, {answered} answered, while the internet works. The key was likely revoked or the provider account expired.',
         'Auto переходит на другие протоколы, если они есть. Проверьте оплату аккаунта на сайте провайдера и создайте новый ключ WireGuard, затем импортируйте его.',
         'Auto moves to other protocols if there are any. Check the account payment on the provider website and create a new WireGuard key, then import it.'),
    DNS:('Туннель работает, но DNS провайдера внутри него не ответил {fails} раз подряд: сайты не открываются по именам. Вероятно, сбой DNS у провайдера.',
         'The tunnel works, but the provider DNS inside it did not answer {fails} times in a row: sites do not open by name. A provider DNS fault is likely.',
         'Auto ничего не переключает из-за этого. Включите в настройках другой DNS для VPN или сообщите провайдеру.',
         'Auto switches nothing because of it. Set another DNS for the VPN in the settings or tell the provider.'),
    ENDPOINT:('Сервер отвечает не с того адреса, что в настройках: {count} сервер(ов). Вероятно, провайдер сменил адрес сервера.',
              'A server answers from another address than configured: {count} server(s). The provider likely changed the server address.',
              'Обновите конфигурацию этого сервера у провайдера и импортируйте её заново.',
              'Download this server configuration from the provider again and re-import it.'),
}


def new_state():
    return {'wan_ok':None,'health':None,'api_t':None,'api_fails':0,'api_first':None,'api_garbage':0,'gone':[],
            'dns_t':None,'dns_fails':0,'dns_first':None,'ep_t':None,'eps':[],'checks':[],'reach':None}


def _find(ring,host):
    for r in ring:
        if r[0]==host:return r
    return None


def _drop(ring,host):
    ring[:]=[r for r in ring if r[0]!=host]


def _pass(s,t,e):
    status=L.obj(e.get('status'));inp=L.obj(status.get('ext_inputs'))
    s['wan_ok']=e.get('wan_ok') if isinstance(e.get('wan_ok'),bool) else None
    s['health']=e.get('health') if isinstance(e.get('health'),dict) else None
    api=L.obj(inp.get('api'));at=L.num(api.get('t'))
    if at is not None and at!=s['api_t'] and isinstance(api.get('ok'),bool):
        s['api_t']=at
        if api['ok']:s['api_fails']=0;s['api_first']=None;s['api_garbage']=0
        elif s['wan_ok'] is not False:
            s['api_fails']+=1
            if s['api_first'] is None:s['api_first']=at
            if api.get('why') in GARBAGE_WHY:s['api_garbage']+=1
        srv=inp.get('servers')
        for row in (srv if isinstance(srv,list) else [])[:SERVERS_MAX]:
            row=L.obj(row);host=row.get('host')
            if not isinstance(host,str) or not host:continue
            why='missing' if row.get('listed') is False else ('tech_off' if row.get('tech') is False else
                                                              ('offline' if row.get('online') is False else None))
            r=_find(s['gone'],host)
            if why is None:_drop(s['gone'],host)
            elif r is not None:r[1]=why;r[3]+=1
            else:L.push(s['gone'],[host,why,at,1],GONE_MAX)
    dns=L.obj(inp.get('tunnel_dns'));dt=L.num(dns.get('t'))
    if dt is not None and dt!=s['dns_t'] and dns.get('tunnel_ok') is True and isinstance(dns.get('ok'),bool):
        s['dns_t']=dt
        if dns['ok']:s['dns_fails']=0;s['dns_first']=None
        else:
            s['dns_fails']+=1
            if s['dns_first'] is None:s['dns_first']=dt
    et=L.num(inp.get('endpoints_t'));eps=inp.get('endpoints')
    if et is not None and et!=s['ep_t'] and isinstance(eps,list):
        s['ep_t']=et
        for row in eps[:SERVERS_MAX]:
            row=L.obj(row);host=row.get('host');exp=row.get('expected');seen=row.get('seen')
            if not all(isinstance(x,str) and x for x in (host,exp,seen)):continue
            r=_find(s['eps'],host)
            if exp==seen:_drop(s['eps'],host)
            elif r is not None:r[1]+=1
            else:L.push(s['eps'],[host,1,et],EP_MAX)


def observe(state,event):
    e=L.obj(event);t=L.num(e.get('t'))
    if t is None:return
    if e.get('kind')=='pass':_pass(state,t,e)
    elif e.get('kind')=='check_result':
        step=L.obj(e.get('step'))
        if e.get('verdict') in REACH:state['reach']=t  # a server answered (even a refusal): the internet works
        if step.get('kind')=='wireguard' and e.get('verdict') in ('ok','silent'):
            host=step.get('host') if isinstance(step.get('host'),str) else ''
            L.push(state['checks'],[t,1 if e['verdict']=='ok' else 0,host],CHECK_MAX)


def _wg(health,now):
    """(silent servers [(first silent time, name)], answered count) of server_health, WireGuard servers only."""
    servers=L.obj(L.obj(health).get('servers'));silent=[];answered=0
    for k in sorted(servers):
        e=L.obj(servers[k]);ev=L.obj(L.obj(e.get('evidence')).get(SILENT))
        last=L.num(ev.get('last'));ok=L.num(e.get('last_ok'))
        # an unknown protocol counts as WireGuard: its answer then vetoes A8 (no false «key revoked»)
        wg=last is not None or not str(e.get('profile') or k).startswith(('openvpn','ovpn'))
        if not wg:continue
        if ok is not None and 0<=now-ok<KEY_FRESH:answered+=1;continue
        if last is not None and 0<=now-last<KEY_FRESH:
            name=e.get('profile') if isinstance(e.get('profile'),str) else str(k)
            silent.append((L.num(ev.get('first')) or last,name))
    return silent,answered


def detect(state,now):
    s=state;out=[]
    def add(alias,conf,since,ev,servers=()):
        out.append(L.finding(GROUP,CODES,alias,conf,since,None,ev,servers,TEXTS))
    # A6
    f=s['api_fails']
    if s['api_first'] is not None and ((f>=API_MIN and now-s['api_first']>=API_SPAN) or s['api_garbage']>=GARBAGE_MIN):
        add(API,2 if f>=API_HIGH else 1,s['api_first'],{'fails':f,'garbage':s['api_garbage'],'hours':(now-s['api_first'])//3600})
    # A7
    if s['gone']:
        g=s['gone']
        add(RETIRED,2 if any(r[3]>=2 for r in g) else 1,min(r[2] for r in g),
            {'count':len(g),'missing':len([r for r in g if r[1]=='missing']),'tech_off':len([r for r in g if r[1]=='tech_off']),
             'offline':len([r for r in g if r[1]=='offline'])},sorted(r[0] for r in g))
    # A8
    if s['wan_ok'] is True and s['health'] is not None:
        silent,answered=_wg(s['health'],now)
        if answered==0 and len(silent)>=KEY_MIN:
            add(KEY,2 if len(silent)>=KEY_HIGH else 1,min(x[0] for x in silent),{'silent':len(silent),'answered':0},
                sorted(x[1] for x in silent))
    # Nano X1/X2: only fresh steps, and only while the internet is proven (wan_ok or another server answered in the check)
    c=[x for x in s['checks'] if 0<=now-x[0]<KEY_FRESH]
    reach=s['wan_ok'] is True or (s['reach'] is not None and 0<=now-s['reach']<KEY_FRESH)
    if reach and c and sum(x[1] for x in c)==0 and len(c)>=CHECK_KEY_MIN and not any(r['pattern']==KEY for r in out):
        add(KEY,1,c[0][0],{'silent':len(c),'answered':0},sorted(set(x[2] for x in c if x[2])))
    # A9
    if s['dns_fails']>=DNS_MIN:add(DNS,2 if s['dns_fails']>=DNS_HIGH else 1,s['dns_first'],{'fails':s['dns_fails']})
    # A10
    if s['eps']:
        e=s['eps']
        add(ENDPOINT,1 if any(r[1]>=EP_MEDIUM for r in e) else 0,min(r[2] for r in e),{'count':len(e)},sorted(r[0] for r in e))
    return out
