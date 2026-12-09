# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""«Внешние причины», group F: websites and probe targets (a12-70, owner 22.11.2026;
the internal design notes F1-F2; contract the internal design notes).

Lua twin: lua/ext_sites.lua (shared cases router/tests/ext_g1_cases.json). Only REPORTS, never switches.
  F1 SITE-BLOCKS-VPN     a site answers without VPN (the newest 'direct' check ok) but through the VPN it failed on >= 2
                         different servers and never answered, while another site answered through the VPN in the window.
                         Input: status.site_checks = [{site, via:'vpn'|'direct', server, ok}] (HOOK, <= SITE_PER_PASS rows).
                         Negatives: one server failing (another server opens it) is a server matter; every site failing
                         through the VPN is a tunnel matter, not the site.
  F2 PROBE-TARGET-NOISY  one probe target (status.profiles[].probe_checks: target + result) failed >= FAIL_MIN times and
                         >= FAIL_PCT % of its checks in the window while >= 2 other targets answered >= OK_PCT % of >= 3
                         checks: the target is noisy, not a reason to switch. Negatives: all targets failing (the tunnel /
                         WAN) and a single blip are not F2.
State: fixed-size rings (capped lists): PROBE_RING per-pass summaries (<= TARGETS_PER_PASS targets each), SITE_RING rows.
"""
import re

GROUP='F'
NAME='sites'
SITE_BLOCKS='SITE-BLOCKS-VPN';TARGET_NOISY='PROBE-TARGET-NOISY'
PATTERNS=(SITE_BLOCKS,TARGET_NOISY)
AREA='VPN-EXT-';NUMERIC='005-016-'
_CODES={
    SITE_BLOCKS:('055','Вероятно, сайт блокирует адреса VPN','The website likely blocks VPN addresses'),
    TARGET_NOISY:('056','Цель проверки шумит: одна цель не отвечает, остальные отвечают','A probe target is noisy: one target fails, the others answer'),
}
CODES={k:(AREA+n,NUMERIC+n,ru,en) for k,(n,ru,en) in _CODES.items()}
TEXTS={
    SITE_BLOCKS:({'ru':'Сайт {site} открывается без VPN, но через VPN не открылся ни разу на {servers} разных серверах ({fails} попыток), а другие сайты через VPN открываются. Вероятно, сайт блокирует адреса VPN.',
                  'en':'The website {site} opens without the VPN but never opened through the VPN on {servers} different servers ({fails} attempts), while other websites open through the VPN. The website likely blocks VPN addresses.'},
                 {'ru':'Auto ничего не переключает: другой VPN-сервер обычно не помогает. Откройте этот сайт без VPN (исключение/маршрут мимо VPN) или обратитесь к владельцу сайта.',
                  'en':'Auto switches nothing: another VPN server usually does not help. Open this website without the VPN (an exception / a route past the VPN) or contact the website owner.'}),
    TARGET_NOISY:({'ru':'Цель проверки {target} не ответила {fails} раз из {total} ({pct}%), а {healthy} других целей отвечают. Вероятно, шумит сама цель, а не VPN.',
                   'en':'The probe target {target} failed {fails} of {total} times ({pct}%) while {healthy} other targets answer. The target itself is likely noisy, not the VPN.'},
                  {'ru':'Auto не переключается из-за одной шумной цели: решение принимается по всем целям. Делать ничего не нужно; если повторяется часто - выберите другие цели проверки.',
                   'en':'Auto does not switch because of one noisy target: the decision uses all targets. Nothing to do; if it repeats often, choose other probe targets.'}),
}
PROBE_RING=24;TARGETS_PER_PASS=4;SITE_RING=32;SITE_PER_PASS=16
PROBE_WINDOW=600;FAIL_MIN=3;FAIL_HIGH=6;FAIL_PCT=60;OK_PCT=80;OK_TOTAL=3;HEALTHY_MIN=2
SITE_WINDOW=1800;SERVERS_MIN=2;SERVERS_HIGH=3
SERVERS_MAX=8
_NAME=re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,63}')


def _int(v):
    return v if isinstance(v,int) and not isinstance(v,bool) and 0<=v<2**53 else None


def _dict(v):
    return v if isinstance(v,dict) else {}


def _list(v):
    return v if isinstance(v,list) else []


def _name(v):
    return v if isinstance(v,str) and _NAME.fullmatch(v) else None


def _push(ring,item,cap):
    ring.append(item)
    while len(ring)>cap:ring.pop(0)


def _fmt(template,ev):
    def one(m):
        v=ev.get(m.group(1))
        return str(v) if _int(v) is not None else (v if isinstance(v,str) else '-')
    return re.sub(r'\{([a-z_]+)\}',one,template)


def _finding(key,conf,since,ev,servers,subject):
    db,num,_ru,_en=CODES[key];ex,ad=TEXTS[key]
    return {'group':GROUP,'pattern':key,'code':key,'db':db,'numeric':num,'confidence':conf,'since':since,'subject':subject,
            'evidence':ev,'servers':servers[:SERVERS_MAX],
            'explain':{'ru':_fmt(ex['ru'],ev),'en':_fmt(ex['en'],ev)},'advice':{'ru':_fmt(ad['ru'],ev),'en':_fmt(ad['en'],ev)}}


def new_state():
    return {'probe':[],'sites':[]}


def observe(state,event):
    if not isinstance(event,dict) or event.get('kind')!='pass' or _int(event.get('t')) is None:return
    t=event['t'];status=_dict(event.get('status'))
    names=[];ok={};fail={}
    for r in _list(status.get('profiles')):
        for c in _list(_dict(r).get('probe_checks')):
            if not isinstance(c,dict):continue
            n=_name(c.get('target'));res=c.get('result')
            if n is None or not isinstance(res,str) or res=='unknown':continue
            if n not in ok:
                if len(names)>=TARGETS_PER_PASS:continue
                names.append(n);ok[n]=0;fail[n]=0
            if res=='ok':ok[n]+=1
            else:fail[n]+=1
    if names:_push(state['probe'],{'t':t,'items':[[n,ok[n],fail[n]] for n in names]},PROBE_RING)
    for s in _list(status.get('site_checks'))[:SITE_PER_PASS]:
        if not isinstance(s,dict):continue
        site=_name(s.get('site'));via=s.get('via')
        if site is None or via not in ('vpn','direct') or not isinstance(s.get('ok'),bool):continue
        _push(state['sites'],{'t':t,'site':site,'via':via,'server':_name(s.get('server')),'ok':1 if s['ok'] else 0},SITE_RING)


def _noisy(state,now):
    rows=[x for x in state['probe'] if 0<=now-x['t']<=PROBE_WINDOW]
    tot={};first={}
    for x in rows:
        for n,o,f in x['items']:
            a=tot.setdefault(n,[0,0]);a[0]+=o;a[1]+=f
            if f>0 and n not in first:first[n]=x['t']
    names=sorted(tot)
    out=[]
    for n in names:
        o,f=tot[n];total=o+f
        if f<FAIL_MIN or f*100//total<FAIL_PCT:continue
        healthy=0
        for m in names:
            if m==n:continue
            mo,mf=tot[m]
            if mo+mf>=OK_TOTAL and mo*100//(mo+mf)>=OK_PCT:healthy+=1
        if healthy<HEALTHY_MIN:continue
        out.append(_finding(TARGET_NOISY,'high' if f>=FAIL_HIGH else 'medium',first[n],
                            {'target':n,'fails':f,'total':total,'pct':f*100//total,'healthy':healthy},[],n))
    return out


def _blocks(state,now):
    rows=[x for x in state['sites'] if 0<=now-x['t']<=SITE_WINDOW]
    sites=sorted({x['site'] for x in rows})
    out=[]
    for s in sites:
        mine=[x for x in rows if x['site']==s]
        direct=[x for x in mine if x['via']=='direct']
        vpn=[x for x in mine if x['via']=='vpn']
        if not direct or not direct[-1]['ok'] or any(x['ok'] for x in vpn):continue
        servers=sorted({x['server'] or '?' for x in vpn})
        if len(servers)<SERVERS_MIN:continue
        if not any(x['ok'] and x['via']=='vpn' and x['site']!=s for x in rows):continue
        out.append(_finding(SITE_BLOCKS,'high' if len(servers)>=SERVERS_HIGH else 'medium',vpn[0]['t'],
                            {'site':s,'servers':len(servers),'fails':len(vpn)},servers,s))
    return out


def detect(state,now):
    return _blocks(state,now)+_noisy(state,now)
