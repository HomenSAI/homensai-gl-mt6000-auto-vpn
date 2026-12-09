# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""«Внешние причины», group B: the Internet provider / WAN of this router (a12-70, owner 22.11.2026 ~14:10;
the internal design notes B1-B7; contract the internal design notes).

Lua twin: lua/ext_isp.lua (the same names, rings, integer arithmetic and texts; shared cases router/tests/ext_g1_cases.json).
The module only REPORTS: it never switches, never probes, never writes. Inputs are what one monitor pass already has:
  B1 NO-INTERNET   wan_ok (uplink_observation LINK-UP), status.wan_diagnosis (code WAN-DOWN, evidence link / underlay);
  B2 DNS-BROKEN    status.wan_dns.plain (HOOK: the plain WAN resolver answer, 'ok' | 'fail') against the tunnel DNS of the
                   pass (any status.profiles row with dns_ok true);
  B3 BLOCKS-VPN    server_health: WireGuard servers with WG-SERVER-SILENT in the window, none of them worked, while an
                   OpenVPN server worked (last_ok) - or the one-shot check: wireguard 'silent' / 'no_connect' on >= 2 hosts,
                   no wireguard 'ok', an openvpn 'ok';
  B4 LOSS          status.wan_quality (HOOK: {gw:{sent,lost,rtt_ms}, far:{sent,lost,rtt_ms}} of the ISP gateway and of a far
                   target outside the tunnel);
  B5 MTU           status.profiles[].mtu_check.state (mtu_check: 'black-hole' / 'ok') on >= 2 channels at once;
  B6 PORTAL        wan_diagnosis.evidence.portal == 'yes' (GL repeater flag) or a probe check with trust 'portal-redirect';
  B7 NTP           the clock not synced (server_pick code SERVER-CHECK-CLOCK-UNSYNCED, or status.clock_synced == false: HOOK)
                   for >= CLOCK_GRACE s while HTTPS probes of the pass work.
Precedence (negatives): an active B1 hides every other B pattern (a WAN outage is never DPI / DNS / MTU / NTP); an active B6
hides B2-B5 and B7 (a portal page blocks everything). State: fixed-size rings (capped lists) and scalars only.
"""
import re

GROUP='B'
NAME='isp'
NO_INTERNET='ISP-NO-INTERNET';DNS_BROKEN='ISP-DNS-BROKEN';BLOCKS_VPN='ISP-BLOCKS-VPN-PROTOCOLS';LOSS='ISP-LOSS-LATENCY'
MTU='ISP-MTU-BLACK-HOLE';PORTAL='ISP-CAPTIVE-PORTAL';NTP='ISP-NTP-BLOCKED'
PATTERNS=(NO_INTERNET,PORTAL,BLOCKS_VPN,DNS_BROKEN,LOSS,MTU,NTP)
AREA='VPN-EXT-';NUMERIC='005-016-'
_CODES={
    NO_INTERNET:('030','Вероятно, нет интернета у провайдера (WAN)','Likely no Internet from the provider (WAN)'),
    DNS_BROKEN:('031','Вероятно, сломан DNS интернет-провайдера','The Internet provider DNS is likely broken'),
    BLOCKS_VPN:('032','Вероятно, интернет-провайдер блокирует VPN-протоколы','The Internet provider likely blocks VPN protocols'),
    LOSS:('033','Вероятно, потери или задержки у интернет-провайдера','Likely packet loss or delay at the Internet provider'),
    MTU:('034','Вероятно, у провайдера теряются крупные пакеты (MTU)','The provider likely drops large packets (MTU)'),
    PORTAL:('035','Вероятно, сеть требует входа через страницу (портал)','The network likely requires a login page (captive portal)'),
    NTP:('036','Вероятно, время не сверяется: NTP закрыт','The clock likely cannot sync: NTP is blocked'),
}
CODES={k:(AREA+n,NUMERIC+n,ru,en) for k,(n,ru,en) in _CODES.items()}
TEXTS={
    NO_INTERNET:({'ru':'Связь роутера с интернет-провайдером пропала: {bad} проверок подряд без интернета (кабель/линк: {link_down}, шлюз за кабелем: {underlay_fail}). Вероятно, сбой у провайдера или с кабелем/модемом.',
                  'en':'The router lost its Internet provider link: {bad} checks in a row without Internet (cable/link: {link_down}, gateway behind the cable: {underlay_fail}). Likely a provider fault or a cable/modem problem.'},
                 {'ru':'Auto ничего не переключает и не наказывает VPN-серверы, пока нет интернета. Проверьте кабель и модем, перезагрузите модем; если не помогло - позвоните провайдеру.',
                  'en':'Auto switches nothing and does not penalise VPN servers while there is no Internet. Check the cable and the modem, restart the modem; if that does not help, call the provider.'}),
    DNS_BROKEN:({'ru':'Обычный DNS провайдера не отвечает в {split} проверках подряд, а DNS через VPN-туннель работает. Вероятно, сломан DNS-сервер интернет-провайдера.',
                 'en':'The plain provider DNS failed in {split} checks in a row while DNS through the VPN tunnel works. The Internet provider DNS server is likely broken.'},
                {'ru':'Auto ничего не переключает: трафик через VPN не зависит от этого DNS. Можно указать в роутере другой DNS (например 1.1.1.1) или сообщить провайдеру.',
                 'en':'Auto switches nothing: traffic through the VPN does not depend on this DNS. You can set another DNS on the router (e.g. 1.1.1.1) or tell the provider.'}),
    BLOCKS_VPN:({'ru':'WireGuard (UDP) не отвечает на {wg_hosts} разных серверах ({wg_fail} попыток), ни один WireGuard-сервер не ответил, а OpenVPN работает ({ovpn_ok}). Вероятно, интернет-провайдер фильтрует VPN-протоколы (DPI).',
                  'en':'WireGuard (UDP) is silent on {wg_hosts} different servers ({wg_fail} attempts), no WireGuard server answered, while OpenVPN works ({ovpn_ok}). The Internet provider likely filters VPN protocols (DPI).'},
                 {'ru':'Auto ничего не переключает сам по этой причине. Используйте OpenVPN (лучше TCP 443) или обфусцированные серверы; спросите провайдера, не блокирует ли он VPN.',
                  'en':'Auto switches nothing for this reason. Use OpenVPN (preferably TCP 443) or obfuscated servers; ask the provider whether it blocks VPN.'}),
    LOSS:({'ru':'До шлюза провайдера теряется {gw_loss}% пакетов, средняя задержка {gw_rtt} мс ({gw_sent} пакетов); дальше потери {far_loss}%. Вероятно, проблема на линии или у провайдера, а не у VPN.',
           'en':'{gw_loss}% of packets to the provider gateway are lost, average delay {gw_rtt} ms ({gw_sent} packets); further on the loss is {far_loss}%. Likely a line or provider problem, not the VPN.'},
          {'ru':'Auto ничего не переключает: смена VPN-сервера это не исправит. Проверьте кабель/модем, при Wi-Fi - сигнал; сообщите провайдеру о потерях.',
           'en':'Auto switches nothing: another VPN server will not fix this. Check the cable/modem, the signal on Wi-Fi; report the loss to the provider.'}),
    MTU:({'ru':'Крупные пакеты теряются сразу на {bh} VPN-каналах, мелкие проходят ({passes} проверок). Вероятно, «чёрная дыра» MTU на линии провайдера.',
          'en':'Large packets are lost on {bh} VPN channels at once while small ones pass ({passes} checks). Likely an MTU black hole on the provider line.'},
         {'ru':'Auto ничего не переключает по этой причине. Уменьшите MTU WAN/VPN (например 1400) или сообщите провайдеру.',
          'en':'Auto switches nothing for this reason. Lower the WAN/VPN MTU (e.g. 1400) or tell the provider.'}),
    PORTAL:({'ru':'Сеть перенаправляет запросы на страницу входа ({hits} раз). Вероятно, это сеть отеля/кафе с порталом авторизации.',
             'en':'The network redirects requests to a login page ({hits} times). Likely a hotel/cafe network with a captive portal.'},
            {'ru':'Auto ничего не переключает. Откройте любой сайт с устройства в этой сети и пройдите вход на странице портала.',
             'en':'Auto switches nothing. Open any website from a device on this network and complete the portal login.'}),
    NTP:({'ru':'Часы роутера не сверены уже {unsynced_s} с, хотя интернет работает. Вероятно, провайдер или сеть закрывают NTP (UDP 123).',
          'en':'The router clock has not synced for {unsynced_s} s although the Internet works. The provider or the network likely blocks NTP (UDP 123).'},
         {'ru':'Auto ничего не переключает; проверки серверов ждут сверки часов. Разрешите UDP 123 или укажите доступный NTP-сервер в настройках роутера.',
          'en':'Auto switches nothing; server checks wait for the clock sync. Allow UDP 123 or set a reachable NTP server in the router settings.'}),
}
WAN_RING=8;PORTAL_RING=4;DNS_RING=8;MTU_RING=8;QUAL_RING=8;CHECK_RING=8
WAN_FRESH=120          # B1: the newest WAN samples of the last 2 min
WAN_MIN=2              # B1: >= 2 bad samples in a row
PORTAL_FRESH=600
DNS_WINDOW=600;DNS_MIN=3;DNS_HIGH=5
VPN_WINDOW=1800;WG_HOSTS_MIN=2;WG_FAIL_MIN=2;WG_HOSTS_HIGH=3
SILENT='WG-SERVER-SILENT'
QUAL_WINDOW=600;QUAL_SAMPLES=3;LOSS_PCT=10;RTT_MS=200
MTU_WINDOW=1800;MTU_PASSES=2;MTU_HIGH=3
CLOCK_GRACE=600;CLOCK_HIGH=1800;HTTPS_FRESH=120
CLOCK_CODE='SERVER-CHECK-CLOCK-UNSYNCED'
SERVERS_MAX=8
_HOST=re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,63}')


def _int(v):
    return v if isinstance(v,int) and not isinstance(v,bool) and 0<=v<2**53 else None


def _dict(v):
    return v if isinstance(v,dict) else {}


def _list(v):
    return v if isinstance(v,list) else []


def _host(v):
    return v if isinstance(v,str) and _HOST.fullmatch(v) else None


def _push(ring,item,cap):
    ring.append(item)
    while len(ring)>cap:ring.pop(0)


def _fmt(template,ev):
    def one(m):
        v=ev.get(m.group(1))
        return str(v) if _int(v) is not None else (v if isinstance(v,str) else '-')
    return re.sub(r'\{([a-z_]+)\}',one,template)


def _finding(key,conf,since,ev,servers=None,subject=None):
    db,num,_ru,_en=CODES[key];ex,ad=TEXTS[key]
    return {'group':GROUP,'pattern':key,'code':key,'db':db,'numeric':num,'confidence':conf,'since':since,'subject':subject,
            'evidence':ev,'servers':(servers or [])[:SERVERS_MAX],
            'explain':{'ru':_fmt(ex['ru'],ev),'en':_fmt(ex['en'],ev)},'advice':{'ru':_fmt(ad['ru'],ev),'en':_fmt(ad['en'],ev)}}


def new_state():
    return {'wan':[],'portal':[],'dns':[],'mtu':[],'qual':[],'checks':[],'unsynced_since':None,'https_t':None,'health':None,'t':None}


def _rows(status):
    return [r for r in _list(status.get('profiles')) if isinstance(r,dict)]


def _clock_unsynced(status,picked):
    if status.get('clock_synced') is False:return True
    if status.get('clock_synced') is True:return False
    if picked.get('code')==CLOCK_CODE:return True
    return any(isinstance(r,dict) and r.get('code')==CLOCK_CODE for r in _list(picked.get('tunnels')))


def _pass(state,event):
    t=event['t'];status=_dict(event.get('status'));picked=_dict(event.get('picked'))
    diag=_dict(status.get('wan_diagnosis'));ev=_dict(diag.get('evidence'));rows=_rows(status)
    link_down=1 if ev.get('link')=='down' else 0
    under=1 if ev.get('underlay')=='fail' else 0
    no_wan=1 if event.get('wan_ok') is False or diag.get('code')=='WAN-DOWN' else 0
    up=1 if event.get('wan_ok') is True or ev.get('underlay')=='ok' else 0
    _push(state['wan'],{'t':t,'down':1 if link_down or under or no_wan else 0,'up':up,'link_down':link_down,'underlay_fail':under},WAN_RING)
    redirect=1 if ev.get('portal')=='yes' else 0
    for r in rows:
        for c in _list(r.get('probe_checks')):
            if isinstance(c,dict) and c.get('trust')=='portal-redirect':redirect=1
    _push(state['portal'],{'t':t,'on':redirect},PORTAL_RING)
    plain=_dict(status.get('wan_dns')).get('plain')
    if plain in ('ok','fail'):
        tunnel=1 if any(r.get('dns_ok') is True for r in rows) else 0
        _push(state['dns'],{'t':t,'v':'ok' if plain=='ok' else ('split' if tunnel else 'both')},DNS_RING)
    bh=ok=0
    for r in rows:
        s=_dict(r.get('mtu_check')).get('state')
        if s=='black-hole':bh+=1
        elif s=='ok':ok+=1
    if bh or ok:_push(state['mtu'],{'t':t,'bh':bh,'ok':ok},MTU_RING)
    q=_dict(status.get('wan_quality'));gw=_dict(q.get('gw'));far=_dict(q.get('far'))
    if _int(gw.get('sent')) and _int(gw.get('lost')) is not None and gw['lost']<=gw['sent']:
        fs=_int(far.get('sent')) or 0;fl=_int(far.get('lost'))
        _push(state['qual'],{'t':t,'gs':gw['sent'],'gl':gw['lost'],'gr':_int(gw.get('rtt_ms')),
                             'fs':fs if fl is not None and fl<=fs else 0,'fl':fl if fl is not None and fl<=fs else 0},QUAL_RING)
    if any(_int(r.get('https_success')) is not None and r['https_success']>=2 for r in rows):state['https_t']=t
    if _clock_unsynced(status,picked):
        if state['unsynced_since'] is None:state['unsynced_since']=t
    else:state['unsynced_since']=None
    state['health']=event.get('health') if isinstance(event.get('health'),dict) else None
    state['t']=t


def observe(state,event):
    if not isinstance(event,dict) or _int(event.get('t')) is None:return
    if event.get('kind')=='pass':_pass(state,event)
    elif event.get('kind')=='check_result':
        step=_dict(event.get('step'));v=event.get('verdict')
        if step.get('kind') in ('wireguard','openvpn') and v in ('ok','silent','loaded','auth_failed','no_connect'):
            _push(state['checks'],{'t':event['t'],'kind':step['kind'],'host':_host(step.get('host')),'verdict':v},CHECK_RING)


def _fresh(ring,now,window):
    return [x for x in ring if 0<=now-x['t']<=window]


def _no_internet(state,now):
    rows=_fresh(state['wan'],now,WAN_FRESH)
    bad=0
    for x in reversed(rows):
        if not x['down']:break
        bad+=1
    if bad<WAN_MIN:return None
    tail=rows[len(rows)-bad:]
    ld=sum(x['link_down'] for x in tail);uf=sum(x['underlay_fail'] for x in tail)
    return _finding(NO_INTERNET,'high' if ld>0 or bad>=4 else 'medium',tail[0]['t'],{'bad':bad,'link_down':ld,'underlay_fail':uf})


def _portal(state,now):
    rows=_fresh(state['portal'],now,PORTAL_FRESH)
    if not rows or not rows[-1]['on']:return None
    hits=sum(x['on'] for x in rows);first=[x['t'] for x in rows if x['on']][0]
    return _finding(PORTAL,'high' if hits>=2 else 'medium',first,{'hits':hits})


def _dns(state,now):
    rows=_fresh(state['dns'],now,DNS_WINDOW)
    split=0
    for x in reversed(rows):
        if x['v']!='split':break
        split+=1
    if split<DNS_MIN:return None
    return _finding(DNS_BROKEN,'high' if split>=DNS_HIGH else 'medium',rows[len(rows)-split]['t'],{'split':split})


def _blocks(state,now):
    wg_hosts=set();wg_fail=0;wg_ok=0;ovpn_ok=0;first=None
    servers=_dict(_dict(state['health']).get('servers'))
    for name in sorted(k for k in servers if isinstance(k,str)):
        e=servers[name]
        if not isinstance(e,dict):continue
        lo=_int(e.get('last_ok'))
        if e.get('protocol')=='wireguard':
            s=_dict(_dict(e.get('evidence')).get(SILENT));last=_int(s.get('last'));cnt=_int(s.get('count'))
            if last is not None and cnt and 0<=now-last<=VPN_WINDOW and (lo is None or lo<last):
                wg_hosts.add(_host(name) or '?');wg_fail+=cnt;first=last if first is None or last<first else first
            if lo is not None and 0<=now-lo<=VPN_WINDOW:wg_ok+=1
        elif e.get('protocol')=='openvpn' and lo is not None and 0<=now-lo<=VPN_WINDOW:ovpn_ok+=1
    for c in _fresh(state['checks'],now,VPN_WINDOW):
        if c['kind']=='wireguard' and c['verdict'] in ('silent','no_connect'):
            wg_hosts.add(c['host'] or '?');wg_fail+=1;first=c['t'] if first is None or c['t']<first else first
        elif c['kind']=='wireguard' and c['verdict']=='ok':wg_ok+=1
        elif c['kind']=='openvpn' and c['verdict']=='ok':ovpn_ok+=1
    if len(wg_hosts)<WG_HOSTS_MIN or wg_fail<WG_FAIL_MIN or wg_ok>0 or ovpn_ok<1:return None
    hosts=sorted(wg_hosts)
    return _finding(BLOCKS_VPN,'high' if len(hosts)>=WG_HOSTS_HIGH and ovpn_ok>=2 else 'medium',first,
                    {'wg_hosts':len(hosts),'wg_fail':wg_fail,'ovpn_ok':ovpn_ok},hosts)


def _loss(state,now):
    rows=_fresh(state['qual'],now,QUAL_WINDOW)
    if len(rows)<QUAL_SAMPLES:return None
    gs=sum(x['gs'] for x in rows);gl=sum(x['gl'] for x in rows)
    rtts=[x['gr'] for x in rows if x['gr'] is not None]
    rtt=sum(rtts)//len(rtts) if rtts else 0
    loss=gl*100//gs
    if loss<LOSS_PCT and rtt<RTT_MS:return None
    fs=sum(x['fs'] for x in rows);fl=sum(x['fl'] for x in rows)
    far=fl*100//fs if fs else None
    conf='high' if far is not None and far>=LOSS_PCT else 'medium'
    return _finding(LOSS,conf,rows[0]['t'],{'gw_loss':loss,'gw_rtt':rtt,'gw_sent':gs,'far_loss':far})


def _mtu(state,now):
    rows=_fresh(state['mtu'],now,MTU_WINDOW)
    if not rows or not(rows[-1]['bh']>=2 and rows[-1]['ok']==0):return None
    hit=[x for x in rows if x['bh']>=2 and x['ok']==0]
    if len(hit)<MTU_PASSES:return None
    bh=max(x['bh'] for x in hit)
    return _finding(MTU,'high' if bh>=MTU_HIGH else 'medium',hit[0]['t'],{'bh':bh,'passes':len(hit)})


def _ntp(state,now):
    since=state['unsynced_since'];https=state['https_t']
    if since is None or https is None or not 0<=now-https<=HTTPS_FRESH:return None
    span=now-since
    if span<CLOCK_GRACE:return None
    return _finding(NTP,'high' if span>=CLOCK_HIGH else 'medium',since,{'unsynced_s':span})


def detect(state,now):
    """-> [finding] in PATTERNS order. B1 hides all others; B6 hides B2-B5/B7 (never B3 from the check: a check ran)."""
    b1=_no_internet(state,now)
    if b1:return [b1]
    b6=_portal(state,now)
    if b6:return [b6]
    out=[]
    for f in (_blocks(state,now),_dns(state,now),_loss(state,now),_mtu(state,now),_ntp(state,now)):
        if f:out.append(f)
    return out
