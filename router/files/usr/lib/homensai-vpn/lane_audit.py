# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Lanes completeness audit (owner spec 12.11.2026: "Проверка полноты лестниц", "Ошибки неполной лестницы").

Python counterpart of lua/lane_audit.lua (shared cases: router/tests/lane_audit_cases.json). Pure logic, no I/O.
audit(view,places) reads the lanes view (lanes.view(): lanes -> protocols -> servers with `endpoint`) and a mapping
endpoint host/IP -> ISO2 country (the caller builds it from server_place). It returns the findings that the wizard
shows red or yellow and that the monitor logs. An unknown country is never a finding by itself.

A protocol is every tunnel of that protocol in the lane that has at least one server. Per lane:
  LANE-SECOND-PROTOCOL-MISSING       red     only one protocol;
  LANE-PROTOCOLS-DIFFERENT-COUNTRIES red     both protocols fully located and no country in common (one finding,
                                             replacing the per-country ones it implies);
  LANE-COUNTRY-ONE-PROTOCOL          red     a country on one protocol only, the other protocol fully located;
  LANE-NO-SPARE-SERVER               yellow  a protocol with exactly one server;
  LANE-PROTOCOLS-DIFFERENT-TARGETS   yellow  two single-protocol lanes (WireGuard + OpenVPN) of one rule kind that stand next to each other
                                             in GL's order, both on GL's per-tunnel target list, the lists differ by content: two lanes;
  LANE-TARGETS-UNREADABLE            yellow  a rule's GL per-tunnel target list cannot be read: the names are compared (two lanes).
`protocol` is the protocol to add servers to. `country` is the country to add ('' = unknown, and the texts then
say "the same country"). Findings are sorted: red first, then lane id, code, country, protocol, order found.
"""
import re

ONE='LANE-COUNTRY-ONE-PROTOCOL'
DIFFERENT='LANE-PROTOCOLS-DIFFERENT-COUNTRIES'
MISSING='LANE-SECOND-PROTOCOL-MISSING'
NO_SPARE='LANE-NO-SPARE-SERVER'
DIFFERENT_TARGETS='LANE-PROTOCOLS-DIFFERENT-TARGETS'  # L2 (a12-54)
TARGETS_UNREADABLE='LANE-TARGETS-UNREADABLE'  # L2 (a12-54)
SEVERITY_OF={ONE:'red',DIFFERENT:'red',MISSING:'red',NO_SPARE:'yellow',DIFFERENT_TARGETS:'yellow',TARGETS_UNREADABLE:'yellow'}
SEVERITY_RANK={'red':0,'yellow':1}
PROTOCOLS=('wireguard','openvpn')
PROTOCOL_NAME={'wireguard':'WireGuard','openvpn':'OpenVPN'}
KEYS=('lane','purpose','code','severity','country','protocol','detail_ru','detail_en','fix_ru','fix_en')
# ISO2 -> (Russian genitive for "серверы <...>", English); lua/lane_audit.lua lists the same rows
COUNTRIES={'UA':('Украины','Ukraine'),'DE':('Германии','Germany'),'NL':('Нидерландов','Netherlands'),
           'PL':('Польши','Poland'),'FR':('Франции','France'),'GB':('Великобритании','United Kingdom'),
           'US':('США','United States'),'SE':('Швеции','Sweden'),'FI':('Финляндии','Finland'),
           'NO':('Норвегии','Norway'),'DK':('Дании','Denmark'),'CH':('Швейцарии','Switzerland'),
           'AT':('Австрии','Austria'),'BE':('Бельгии','Belgium'),'IE':('Ирландии','Ireland'),
           'IT':('Италии','Italy'),'ES':('Испании','Spain'),'PT':('Португалии','Portugal'),
           'CZ':('Чехии','Czechia'),'SK':('Словакии','Slovakia'),'HU':('Венгрии','Hungary'),
           'RO':('Румынии','Romania'),'BG':('Болгарии','Bulgaria'),'MD':('Молдовы','Moldova'),
           'LT':('Литвы','Lithuania'),'LV':('Латвии','Latvia'),'EE':('Эстонии','Estonia'),
           'GE':('Грузии','Georgia'),'TR':('Турции','Turkey'),'IL':('Израиля','Israel'),
           'CA':('Канады','Canada'),'JP':('Японии','Japan'),'SG':('Сингапура','Singapore')}
UNKNOWN=('той же страны','same-country')
ONE_RU='Серверы {c} есть только на {p}: при отказе {p} выход уйдёт в другую страну.'
ONE_EN='{c} servers exist only on {p}: if {p} fails, the exit moves to another country.'
DIFFERENT_RU='У протоколов нет общей страны ({p}: {a}; {q}: {b}): при отказе {p} выход уйдёт в другую страну.'
DIFFERENT_EN='The protocols share no country ({p}: {a}; {q}: {b}): if {p} fails, the exit moves to another country.'
MISSING_RU='У полосы только один протокол ({p}): при его отказе запасного протокола нет.'
MISSING_EN='The lane has only one protocol ({p}): if it fails there is no spare protocol.'
NO_SPARE_RU='На {p} только один сервер: при его отказе запаса внутри протокола нет.'
NO_SPARE_EN='{p} has only one server: if it fails there is no spare inside the protocol.'
DIFFERENT_TARGETS_RU='Полосы {a} и {b} (WireGuard и OpenVPN) стоят рядом, но списки целей отличаются: это две полосы, переключения протокола между ними нет.'
DIFFERENT_TARGETS_EN='Lanes {a} and {b} (WireGuard and OpenVPN) stand next to each other but their target lists differ: they are two lanes, there is no protocol switch between them.'
TARGETS_UNREADABLE_RU='Список целей правила GL не читается: цели сравниваются по именам, туннели считаются разными полосами.'
TARGETS_UNREADABLE_EN="GL's target list of the rule cannot be read: the targets are compared by name and the tunnels count as separate lanes."
TARGETS_FIX_RU='В панели GL сделайте цели туннеля на {q} такими же, как у другого туннеля полосы (один и тот же список адресов), убедитесь, что список читается, затем «Проверить снова».'
TARGETS_FIX_EN="In the GL panel give the tunnel on {q} the same targets as the other tunnel of the lane (the same address list), make sure the list is readable, then press 'Check again'."
FIX_RU='В панели GL добавьте серверы {c} на {q}, лучше несколько, затем «Проверить снова».'
FIX_EN="In the GL panel add {c} servers on {q}, preferably several, then press 'Check again'."
_ISO2=re.compile(r'[A-Za-z]{2}')
_HOST_PORT=re.compile(r'([^:\[\]]+):[0-9]{1,5}')
_BRACKETS=re.compile(r'\[([^\[\]]+)\](?::[0-9]{1,5})?')


def _int(value):
    return value if isinstance(value,int) and not isinstance(value,bool) and -1e15<value<1e15 else None


def _dict(value):return value if isinstance(value,dict) else {}


def _list(value):return value if isinstance(value,list) else []


def _names(country):
    """(Russian genitive, English) name for the texts; '' = the same (unknown) country, unlisted ISO2 = the code."""
    if country=='':return UNKNOWN
    return COUNTRIES.get(country,('страны '+country,country))


def country_of(endpoint,places):
    """Upper-case ISO2 of a server endpoint, or '' when unknown. Tries the exact key, then the host of host:port or [v6]:port."""
    if not isinstance(endpoint,str) or endpoint=='':return ''
    places=_dict(places)
    keys=[endpoint]
    parts=_HOST_PORT.fullmatch(endpoint) or _BRACKETS.fullmatch(endpoint)
    if parts:keys.append(parts.group(1))
    for key in keys:
        value=places.get(key)
        if isinstance(value,str) and _ISO2.fullmatch(value):return value.upper()
    return ''


def _finding(lane,purpose,code,country,protocol,detail_ru,detail_en):
    ru,en=_names(country);q=PROTOCOL_NAME[protocol]
    return {'lane':lane,'purpose':purpose,'code':code,'severity':SEVERITY_OF[code],'country':country,'protocol':protocol,
            'detail_ru':detail_ru,'detail_en':detail_en,'fix_ru':FIX_RU.format(c=ru,q=q),'fix_en':FIX_EN.format(c=en,q=q)}


def _target_finding(lane,purpose,code,protocol,detail_ru,detail_en):
    return {'lane':lane,'purpose':purpose,'code':code,'severity':SEVERITY_OF[code],'country':'','protocol':protocol,
            'detail_ru':detail_ru,'detail_en':detail_en,'fix_ru':TARGETS_FIX_RU.format(q=PROTOCOL_NAME[protocol]),
            'fix_en':TARGETS_FIX_EN.format(q=PROTOCOL_NAME[protocol])}


def _target_findings(view):
    """L2: findings about the targets of the lanes' rules (never the addresses themselves, only lane ids)."""
    found=[];single=[]
    for lane in _list(_dict(view).get('lanes')):
        if not isinstance(lane,dict) or _int(lane.get('lane_id')) is None:continue
        rule=_dict(lane.get('rule'));purpose=lane['purpose'] if isinstance(lane.get('purpose'),str) else ''
        names=[]
        for p in _list(lane.get('protocols')):
            if isinstance(p,dict) and p.get('protocol') in PROTOCOLS and any(isinstance(s,dict) for s in _list(p.get('servers'))) and p['protocol'] not in names:
                names.append(p['protocol'])
        if not names:continue
        if rule.get('list')=='unreadable':
            found.append(_target_finding(lane['lane_id'],purpose,TARGETS_UNREADABLE,names[0],TARGETS_UNREADABLE_RU,TARGETS_UNREADABLE_EN))
        if len(names)==1 and rule.get('list')=='ok' and _int(rule.get('slot')) is not None and isinstance(rule.get('signature'),str):
            single.append((lane['lane_id'],purpose,names[0],rule['kind'] if isinstance(rule.get('kind'),str) else '',rule['signature'],rule['slot'],
                           rule.get('targets'),rule.get('from_key')))
    for i,x in enumerate(single):
        for y in single[i+1:]:
            first,second=(x,y) if x[5]<y[5] else (y,x)
            # a12-54 D5: different TARGETS on the same from-side (a device difference alone is no finding)
            if (first[2]!=second[2] and first[3]==second[3] and abs(x[5]-y[5])==1 and isinstance(first[6],str) and isinstance(second[6],str)
                    and first[6]!=second[6] and isinstance(first[7],str) and first[7]==second[7]):
                found.append(_target_finding(first[0],first[1],DIFFERENT_TARGETS,second[2],
                    DIFFERENT_TARGETS_RU.format(a=first[0],b=second[0]),DIFFERENT_TARGETS_EN.format(a=first[0],b=second[0])))
    return found


def audit(view,places):
    """Return the completeness findings of every lane of a lanes view, sorted (never raises on junk input)."""
    places=_dict(places)
    found=[]
    for lane in _list(_dict(view).get('lanes')):
        if not isinstance(lane,dict) or _int(lane.get('lane_id')) is None:continue
        lane_id=lane['lane_id'];purpose=lane['purpose'] if isinstance(lane.get('purpose'),str) else ''
        order=[];servers={}
        for p in _list(lane.get('protocols')):
            if not isinstance(p,dict) or not isinstance(p.get('protocol'),str) or p['protocol'] not in PROTOCOLS:continue
            rows=[s for s in _list(p.get('servers')) if isinstance(s,dict)]
            if not rows:continue
            if p['protocol'] not in servers:servers[p['protocol']]=[];order.append(p['protocol'])
            servers[p['protocol']].extend(rows)
        countries={};known={};complete={};main={}
        for name in order:
            located=[(country_of(s.get('endpoint'),places),s.get('current') is True) for s in servers[name]]
            countries[name]=[c for c,_ in located]
            known[name]={c for c,_ in located if c}
            complete[name]=all(c for c,_ in located)
            # the protocol's own country: the current server's, else the first located one
            main[name]=next((c for c,current in located if c and current),next((c for c,_ in located if c),''))

        def add(code,country,protocol,detail_ru,detail_en):
            found.append(_finding(lane_id,purpose,code,country,protocol,detail_ru,detail_en))
        for name in order:
            if len(servers[name])==1:
                p=PROTOCOL_NAME[name]
                add(NO_SPARE,countries[name][0],name,NO_SPARE_RU.format(p=p),NO_SPARE_EN.format(p=p))
        if len(order)==1:
            name=order[0];other='openvpn' if name=='wireguard' else 'wireguard';p=PROTOCOL_NAME[name]
            add(MISSING,main[name],other,MISSING_RU.format(p=p),MISSING_EN.format(p=p))
        elif len(order)==2:
            a,b=order
            if complete[a] and complete[b] and not known[a]&known[b]:
                fields={'p':PROTOCOL_NAME[a],'q':PROTOCOL_NAME[b],'a':', '.join(sorted(known[a])),'b':', '.join(sorted(known[b]))}
                add(DIFFERENT,main[a],b,DIFFERENT_RU.format(**fields),DIFFERENT_EN.format(**fields))
            else:
                for x,y in ((a,b),(b,a)):
                    if not complete[y]:continue
                    for c in sorted(known[x]-known[y]):
                        ru,en=_names(c);p=PROTOCOL_NAME[x]
                        add(ONE,c,y,ONE_RU.format(c=ru,p=p),ONE_EN.format(c=en,p=p))
    found.extend(_target_findings(view))
    keyed=sorted(enumerate(found),key=lambda item:(SEVERITY_RANK[item[1]['severity']],item[1]['lane'],item[1]['code'],
                                                   item[1]['country'],item[1]['protocol'],item[0]))
    return [f for _,f in keyed]


# ---- the monitor's side (a12-18 part A): log once, events, Telegram, the wizard invitation ------------------------
SEEN='lane-audit-seen.json'   # RAM: the keys of the findings already written to the journal this boot
STATE_OF={'red':'LANE-AUDIT-ERROR','yellow':'LANE-AUDIT-UNAVAILABLE'}  # the page journal colours ERROR red, UNAVAILABLE yellow
SOURCES=('host','provider','rdap')
TELEGRAM={'ru':('HomenSAI Auto VPN: полоса {n} — {s}','Код {k}. {d}','Как устранить: {f}'),
          'en':('HomenSAI Auto VPN: lane {n} — {s}','Code {k}. {d}','How to fix: {f}')}
SEVERITY_WORD={'ru':{'red':'красный: смена страны при отказе','yellow':'жёлтый: нет запаса'},
               'en':{'red':'red: the country changes on a failure','yellow':'yellow: no spare'}}


def places_of(view):
    """endpoint -> upper-case ISO2 from the place fields the lanes view carries (server display standard: server_place
    sets country with its source host/provider/rdap). The audit's places for the monitor and the wizard."""
    out={}
    for lane in _list(_dict(view).get('lanes')):
        for p in _list(_dict(lane).get('protocols')):
            for s in _list(_dict(p).get('servers')):
                if not isinstance(s,dict) or not isinstance(s.get('endpoint'),str) or s['endpoint']=='':continue
                c=s.get('country')
                if isinstance(c,str) and _ISO2.fullmatch(c) and s.get('place') in SOURCES:out[s['endpoint']]=c.upper()
    return out


def key(f):
    """The identity of a finding: lane, code, country, protocol (the texts may change with the language)."""
    return '%s:%s:%s:%s'%(f.get('lane'),f.get('code'),f.get('country'),f.get('protocol'))


def news(findings,seen):
    """(the findings not in seen, the keys to remember). seen becomes exactly the current keys: a finding that went
    away and comes back is written again; one that stays is written once."""
    old={k for k in seen if isinstance(k,str)} if isinstance(seen,list) else set()
    new,keys=[],[]
    for f in _list(findings):
        if not isinstance(f,dict):continue
        k=key(f)
        if k in keys:continue
        keys.append(k)
        if k not in old:new.append(f)
    return new,sorted(keys)


def _lane_name(f):
    purpose=f.get('purpose') if isinstance(f.get('purpose'),str) else ''
    return str(f.get('lane'))+(' "'+purpose+'"' if purpose else '')


def log_line(f):
    """One system log line of a finding: code, lane, severity, country and protocol, the reason and the fix (EN)."""
    return '%s: lane %s %s, country %s, protocol %s: %s Fix: %s'%(f.get('code'),_lane_name(f),f.get('severity'),
        f.get('country') or '?',PROTOCOL_NAME.get(f.get('protocol'),'?'),f.get('detail_en'),f.get('fix_en'))


def events(new,now):
    """The page journal rows of new findings (status.events): the code links to the error table, the state colours it."""
    return [{'time':now,'code':f.get('code'),'state':STATE_OF.get(f.get('severity'),'LANE-AUDIT-UNAVAILABLE'),'lane_id':f.get('lane')}
            for f in _list(new) if isinstance(f,dict)]


def _code_line(code,lang):
    """a12-54: the code as the database line (errdb.code_line); the bare code when the table is not on this machine."""
    try:
        import errdb
        return errdb.code_line(code,lang)
    except Exception:
        return code


def telegram_text(f,lang):
    """One Telegram message of one finding: lang 'ru' / 'en', else EN, a blank line, RU."""
    def block(l):
        t=TELEGRAM[l];sev=SEVERITY_WORD[l].get(f.get('severity'),'')
        if isinstance(f.get('state_'+l),str) and f['state_'+l]:sev=f['state_'+l]  # a12-65 F1: lane_identity's own words
        return '\n'.join((t[0].format(n=_lane_name(f),s=sev),t[1].format(k=_code_line(f.get('code'),l),d=f.get('detail_'+l)),t[2].format(f=f.get('fix_'+l))))
    if lang in ('ru','en'):return block(lang)
    return block('en')+'\n\n'+block('ru')


def invite(view):
    """The wizard invitation: more than one lane (GL tunnels with different routing rules) -> {'lanes': n, 'signature':
    the sorted tunnel ids}; the page shows it until postponed for this signature (it comes back when the set changes)."""
    ids=[];n=0
    for lane in _list(_dict(view).get('lanes')):
        if not isinstance(lane,dict) or _int(lane.get('lane_id')) is None:continue
        n+=1
        for p in _list(lane.get('protocols')):
            tid=_int(_dict(p).get('tunnel_id'))
            if tid is not None:ids.append(tid)
    if n<2:return None
    return {'lanes':n,'signature':','.join(str(i) for i in sorted(set(ids)))}
