# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""The boot, second by second, for the Log window (owner spec 12.11.2026, alpha12-18 part 1).

build(logread_text, uptime_now, epoch_now, files) returns rows {t, who, code, text_ru, text_en, detail}, where t is whole
seconds since boot. The module is pure. The caller reads logread, /proc/uptime, time() and the mtimes of
/tmp/run/vpn-client-booted and /var/run/fw3.state ONCE (~10 min after the boot, or when the window opens) and caches the
rows in RAM. Nothing here runs iptables/ip or touches a file.

Time:
- Anchors carry the monotonic second: kernel '[ 65.441703]' and our 'BOOT-RECOVERY-STEP: <text> at <uptime>'.
- Other lines carry only the local wall clock: whole seconds, time zone unknown, and NTP may jump it early in the boot.
- A run of anchors whose wall - mono stays within JUMP_SECONDS of its first anchor is one clock segment. Its offset is
  max(wall - mono): wall stamps are floored, so the max is the tightest bound.
- A line takes the segment of the anchor before it. A line between two segments takes the later segment only when that
  keeps it at or after the last anchor of the earlier segment.
- File mtimes are UTC. They get the local zone offset: boot = epoch_now - uptime_now, rounded to 15 min against the last
  segment. They then get the same segment choice.
- With no anchor at all, the log clock is taken as UTC.

Parity: input bytes are read as Latin-1 (the same as Lua bytes), every free text is cut to printable ASCII, and the double
arithmetic is done in the same order. Lua twin: lua/boot_timeline.lua (shared cases router/tests/boot_timeline_cases.json).
"""
import math
import re

LIMIT=4*1024*1024       # bytes of logread considered
MAX_LINE=2048
MAX_ROWS=60
MAX_T=1000000000        # seconds since boot; larger is junk
EPOCH_MAX=100000000000  # epoch_now / mtimes above this are junk
JUMP_SECONDS=5          # wall - mono moving more than this = the clock jumped
SLACK=2                 # whole-second wall stamps may land a little past uptime_now
TZ_STEP=900             # every time zone is a multiple of 15 min
STEP_TEXT=80
TAIL_TEXT=40
DETAIL_MAX=40
ORDER=('BOOT-TL-NET-IF-UP','BOOT-TL-NET-LINK-UP','BOOT-TL-VPN-OVPN-START','BOOT-TL-VPN-OVPN-UP','BOOT-TL-GL-HNAT-OFF','BOOT-TL-GL-VPN-CLIENT-BOOTED','BOOT-TL-GL-FW-RELOAD',
       'BOOT-TL-GL-FW-STATE','BOOT-TL-GL-ROTATION','BOOT-TL-GL-ROTATION-DONE','BOOT-TL-GL-ROTATION-FAILED','BOOT-TL-AUTO-TUNNELS-STARTED','BOOT-TL-AUTO-CARRY-ON','BOOT-TL-AUTO-CARRY-KEPT','BOOT-TL-AUTO-SESSION-ADOPTED','BOOT-TL-AUTO-HANDOVER',
       'BOOT-TL-AUTO-PAIR-CLEANUP','BOOT-TL-AUTO-CARRY-OFF','BOOT-TL-AUTO-PAIR-REATTESTED','BOOT-TL-AUTO-STEP')
RANK={code:index for index,code in enumerate(ORDER)}
WHO=('GL','Auto','VPN','Net')
FILES=(('vpn_client_booted_mtime','BOOT-TL-GL-VPN-CLIENT-BOOTED'),('fw3_state_mtime','BOOT-TL-GL-FW-STATE'))
DAYS=('Mon','Tue','Wed','Thu','Fri','Sat','Sun')
MONTHS={'Jan':1,'Feb':2,'Mar':3,'Apr':4,'May':5,'Jun':6,'Jul':7,'Aug':8,'Sep':9,'Oct':10,'Nov':11,'Dec':12}
NET_IFACES=('wan','wan6','wwan','wwan6','secondwan','secondwan6','tethering','tethering6')
NET_DEVICES=('eth0','apcli0','apclix0','usb0','wwan0')
REASONS={'SESSION-GL':('сеть ведёт GL','GL carries the network'),
         'SESSION-BOUND':('сеть ведёт сессия Auto','the Auto session carries the network'),
         'JOURNAL':('транзакция пары в журнале','a pair transaction in the journal'),
         'PROBE':('проверка канала','tunnel probe'),
         'STOP':('Auto остановлен','Auto stopped'),
         'TIMEOUT':('время вышло','timed out')}
WORDS={'BOOT-TL-AUTO-PAIR-CLEANUP':('очистка пары','pair cleanup'),'BOOT-TL-AUTO-HANDOVER':('передача сети','handover'),
       'BOOT-TL-AUTO-SESSION-ADOPTED':('сессия пары принята','pair session adopted')}
PREFIXES=(('pair cleanup','BOOT-TL-AUTO-PAIR-CLEANUP'),('handover','BOOT-TL-AUTO-HANDOVER'),('pair session adopted','BOOT-TL-AUTO-SESSION-ADOPTED'))
W=r'[0-9A-Za-z_.:,+\-]'  # detail charset (Lua: [0-9A-Za-z_%.:,%+%-])
STAMP=re.compile(r'^([A-Za-z]{3}) ([A-Za-z]{3}) +([0-9]{1,2}) ([0-9]{2}):([0-9]{2}):([0-9]{2}) ([0-9]{4}) ([^ ]+) (.*)$')
KERNEL=re.compile(r'^\[ *([0-9]+\.[0-9]+)\] ?(.*)$')
AT=re.compile(r'^(.*) at ([0-9]+\.?[0-9]*)$')
IFACE_UP=re.compile(r"^Interface '([^']+)' is now up$")
LINK_UP=re.compile(r"^Network device '([^']+)' link is up$")
IFUP_OF=re.compile(r'ifup of ('+W+'+)')
CARRY_ON=re.compile(r'^own carry on ('+W+'+)')
CARRY_OFF=re.compile(r'own carry removed \(('+W+r'+)\)')
TUNNELS=re.compile(r'tunnels ('+W+'+) started')
TUNNEL=re.compile(r'^(?:wgclient|ovpnclient)[0-9]+$')
MODEM=re.compile(r'^modem_[0-9_]+$')
OVPN=re.compile(r'^ovpnclient[0-9]+$')
GL_TAG=re.compile(r'^tunnel_id_[0-9]{1,9}$')
GL_IFACE=re.compile(r'interface ((?:wgclient|ovpnclient)[0-9]+) still down')
GL_SWITCHED=re.compile(r'Tunnel switched successfully to ([0-9]+)')
BANNER=re.compile(r'^OpenVPN [0-9]')


def _num(value):
    if isinstance(value,bool) or not isinstance(value,(int,float)):return None
    try:value=float(value)
    except OverflowError:return None
    return value if math.isfinite(value) else None


def _text(value):
    # Bytes as Latin-1: one char per byte, the same as the Lua twin.
    if isinstance(value,(bytes,bytearray)):return bytes(value[:LIMIT]).decode('latin-1')
    if isinstance(value,str):return value.encode('utf-8','replace')[:LIMIT].decode('latin-1')
    return ''


def _clean(text):
    return ''.join(c if ' '<=c<='~' else '?' for c in text)


def _days(year,month,day):
    # Days since 1970-01-01 of a civil date (proleptic Gregorian).
    if month<=2:year-=1
    era=year//400
    yoe=year-era*400
    doy=(153*(month-3 if month>2 else month+9)+2)//5+day-1
    doe=yoe*365+yoe//4-yoe//100+doy
    return era*146097+doe-719468


def _paren(ru,en,inner):
    return (ru+' ('+inner+')',en+' ('+inner+')') if inner else (ru,en)


def _colon(ru,en,tail):
    return (ru+': '+tail,en+': '+tail) if tail else (ru,en)


def _row(code,detail,text=''):
    who,d='Auto',detail
    if code in ('BOOT-TL-NET-IF-UP','BOOT-TL-NET-LINK-UP'):
        kind='WireGuard' if d.startswith('wgclient') else 'OpenVPN' if d.startswith('ovpnclient') else ''
        who='VPN' if kind else 'Net'
        if code=='BOOT-TL-NET-LINK-UP':ru,en='устройство '+d+': линк поднят','device '+d+': link up'
        else:
            ru,en='интерфейс '+d+' поднят','interface '+d+' up'
            if kind:ru,en=kind+': '+ru,kind+': '+en
    elif code=='BOOT-TL-VPN-OVPN-START':who='VPN';ru,en=_paren('OpenVPN запущен','OpenVPN started',d)
    elif code=='BOOT-TL-VPN-OVPN-UP':who='VPN';ru,en=_paren('OpenVPN: соединение установлено','OpenVPN: connection established',d)
    elif code=='BOOT-TL-GL-HNAT-OFF':who='GL';ru,en='аппаратное ускорение NAT выключено','hardware NAT offload off'
    elif code=='BOOT-TL-GL-VPN-CLIENT-BOOTED':who='GL';ru,en='VPN-клиент GL загрузился','GL VPN client booted'
    elif code=='BOOT-TL-GL-FW-RELOAD':who='GL';ru,en=_paren('файрвол перезагружен','firewall reloaded','ifup '+d if d else '')
    elif code=='BOOT-TL-GL-FW-STATE':who='GL';ru,en='файрвол GL перестроен (последний раз)','GL firewall rebuilt (last time)'
    elif code=='BOOT-TL-GL-ROTATION':who='GL';ru,en=_paren('GL перебирает серверы VPN — интернета через VPN у устройств нет','GL is rotating the VPN servers — the devices have no VPN internet',d)
    elif code=='BOOT-TL-GL-ROTATION-DONE':who='GL';ru,en='GL переключился на сервер '+d+' — интернет через VPN снова есть','GL switched to server '+d+' — VPN internet is back'
    elif code=='BOOT-TL-GL-ROTATION-FAILED':who='GL';ru,en='GL не нашёл рабочий сервер VPN — интернета через VPN нет','GL found no working VPN server — no VPN internet'
    elif code=='BOOT-TL-AUTO-CARRY-ON':ru,en='клиенты в интернете через '+d,'clients online via '+d
    elif code=='BOOT-TL-AUTO-CARRY-KEPT':ru,en='сессия начала переключение — перенос сохранён','the session started switching — carry kept'
    elif code=='BOOT-TL-AUTO-CARRY-OFF':
        ru,en=REASONS.get(d,(d,d))
        ru,en='перенос снят: '+ru,'carry removed: '+en
    elif code=='BOOT-TL-AUTO-TUNNELS-STARTED':ru,en='туннели запущены: '+d,'tunnels started: '+d
    elif code=='BOOT-TL-AUTO-PAIR-REATTESTED':ru,en='удержанная пара снова подтверждена','held pair re-attested'
    elif code in WORDS:ru,en=_colon(WORDS[code][0],WORDS[code][1],text)
    else:ru,en=text,text
    return {'code':code,'who':who,'detail':d,'text_ru':ru,'text_en':en}


def _tail(rest):
    return _clean(rest).lstrip(' :').rstrip(' ')[:TAIL_TEXT]


def _step(step):
    # One BOOT-RECOVERY-STEP text (the ' at N' already cut) -> row or None.
    core=step[11:] if step.startswith('fast boot: ') else step
    match=CARRY_ON.match(core)
    if match and len(match.group(1))<=DETAIL_MAX:return _row('BOOT-TL-AUTO-CARRY-ON',match.group(1))
    match=CARRY_OFF.search(core)
    if match and len(match.group(1))<=DETAIL_MAX:return _row('BOOT-TL-AUTO-CARRY-OFF',match.group(1))
    if 'kept through the session switch' in core:return _row('BOOT-TL-AUTO-CARRY-KEPT','')
    match=TUNNELS.search(core)
    if match and len(match.group(1))<=DETAIL_MAX:return _row('BOOT-TL-AUTO-TUNNELS-STARTED',match.group(1))
    for prefix,code in PREFIXES:
        if core.startswith(prefix):return _row(code,'',_tail(core[len(prefix):]))
    text=_clean(step)[:STEP_TEXT]
    return _row('BOOT-TL-AUTO-STEP','',text) if text else None


def _net(name,device):
    if len(name)>DETAIL_MAX:return False
    if TUNNEL.match(name):return True
    if device:return name in NET_DEVICES
    return name in NET_IFACES or MODEM.match(name) is not None


def _recognise(name,msg):
    # -> (mono or None, row or None)
    if name=='kernel':
        mono,body=None,msg
        match=KERNEL.match(msg)
        if match:
            value=float(match.group(1))
            if 0<=value<=MAX_T:mono=value
            body=match.group(2)
        return mono,(_row('BOOT-TL-GL-HNAT-OFF','') if 'hook is disabled now' in body else None)
    if name=='homensai-vpn':
        if msg.startswith('BOOT-RECOVERY-STEP: '):
            step,mono=msg[20:],None
            match=AT.match(step)
            if match:
                value=float(match.group(2))
                if 0<=value<=MAX_T:mono,step=value,match.group(1)
            return mono,_step(step)
        if msg.startswith('PAIR-HELD-REATTESTED'):return None,_row('BOOT-TL-AUTO-PAIR-REATTESTED','')
        return None,None
    if name=='netifd':
        match=IFACE_UP.match(msg)
        if match and _net(match.group(1),False):return None,_row('BOOT-TL-NET-IF-UP',match.group(1))
        match=LINK_UP.match(msg)
        if match and _net(match.group(1),True):return None,_row('BOOT-TL-NET-LINK-UP',match.group(1))
        return None,None
    if name=='firewall':
        if not msg.startswith('Reloading firewall'):return None,None
        match=IFUP_OF.search(msg)
        return None,_row('BOOT-TL-GL-FW-RELOAD',match.group(1) if match and len(match.group(1))<=DETAIL_MAX else '')
    if GL_TAG.match(name):
        # GL's own tunnel-switch.sh rotation (a12-43): the devices have no VPN internet while it runs
        if 'proceeding with failover' in msg:
            match=GL_IFACE.search(msg)
            return None,_row('BOOT-TL-GL-ROTATION',match.group(1) if match and len(match.group(1))<=DETAIL_MAX else '')
        match=GL_SWITCHED.search(msg)
        if match and len(match.group(1))<=DETAIL_MAX:return None,_row('BOOT-TL-GL-ROTATION-DONE',match.group(1))
        if 'no working tunnel found' in msg:return None,_row('BOOT-TL-GL-ROTATION-FAILED','')
        return None,None
    ovpn=OVPN.match(name) is not None
    if name=='openvpn' or ovpn:
        detail=name if ovpn and len(name)<=DETAIL_MAX else ''
        if msg.startswith('Initialization Sequence Completed'):return None,_row('BOOT-TL-VPN-OVPN-UP',detail)
        if BANNER.match(msg):return None,_row('BOOT-TL-VPN-OVPN-START',detail)
    return None,None


def _parse(line):
    match=STAMP.match(line)
    if not match:return None
    dow,mon,day,hh,mi,ss,year,_prio,rest=match.groups()
    if dow not in DAYS or mon not in MONTHS:return None
    day,hh,mi,ss,year=int(day),int(hh),int(mi),int(ss),int(year)
    if not (1<=day<=31 and hh<=23 and mi<=59 and ss<=60 and 1970<=year<=2999):return None
    wall=_days(year,MONTHS[mon],day)*86400+hh*3600+mi*60+ss  # naive: local wall clock read as UTC
    index=rest.find(': ')
    if index<0:return None
    mono,row=_recognise(rest[:index].split('[',1)[0],rest[index+2:])
    if mono is None and row is None:return None
    return {'wall':wall,'mono':mono,'row':row}


def _keep(found,row,x,limit,seq):
    if row is None or not 0<=x<=limit:return
    item=dict(row)
    item['t']=int(math.floor(x+0.5))
    item['seq']=seq
    found.append(item)


def _build(logread_text,uptime_now,epoch_now,files):
    text=_text(logread_text)
    uptime=_num(uptime_now)
    if uptime is not None and not 0<=uptime<=MAX_T:uptime=None
    epoch=_num(epoch_now)
    if epoch is not None and not 0<=epoch<=EPOCH_MAX:epoch=None
    boot=epoch-uptime if uptime is not None and epoch is not None else None
    limit=MAX_T if uptime is None else min(MAX_T,uptime+SLACK)
    entries=[]
    for line in text.split('\n'):
        if line.endswith('\r'):line=line[:-1]
        if len(line)<=MAX_LINE:
            entry=_parse(line)
            if entry is not None:entries.append(entry)
    anchors,segments,seg_of=[],[],[]
    for entry in entries:
        if entry['mono'] is None:continue
        anchors.append(entry)
        off=entry['wall']-entry['mono']
        if not segments or abs(off-segments[-1]['first'])>JUMP_SECONDS:
            segments.append({'first':off,'off':off,'hi':entry['mono']})
        else:
            last=segments[-1]
            if off>last['off']:last['off']=off
            last['hi']=entry['mono']
        seg_of.append(len(segments)-1)
    found=[]
    seen=0
    for seq,entry in enumerate(entries):
        if entry['mono'] is not None:
            seen+=1
            x=entry['mono']
        elif segments:
            pick=0
            if seen:
                pick=seg_of[seen-1]
                if seen<len(anchors):
                    nxt=seg_of[seen]
                    if nxt!=pick and entry['wall']-segments[nxt]['off']>=anchors[seen-1]['mono']-1:pick=nxt
            x=entry['wall']-segments[pick]['off']
        elif boot is not None:x=entry['wall']-boot
        else:continue
        _keep(found,entry['row'],x,limit,seq)
    if boot is not None and isinstance(files,dict):
        for index,(key,code) in enumerate(FILES):
            mtime=_num(files.get(key))
            if mtime is None or not 0<mtime<=EPOCH_MAX:continue
            if segments:
                tz=math.floor((segments[-1]['off']-boot)/TZ_STEP+0.5)*TZ_STEP
                wall=mtime+tz
                pick=0
                for i in range(len(segments)-1,0,-1):
                    if wall-segments[i]['off']>=segments[i-1]['hi']-1:
                        pick=i
                        break
                x=wall-segments[pick]['off']
            else:x=mtime-boot
            _keep(found,_row(code,''),x,limit,len(entries)+index)
    found.sort(key=lambda r:(r['t'],RANK[r['code']],r['seq']))
    rows,keys=[],set()
    episode=0
    for r in found:
        # a12-45 (Nano round 12 finding 7): a REPEATED GL rotation is shown again: the rotation rows carry the number of the rotation
        # episode (a kept ROTATION-DONE / ROTATION-FAILED row closes one), so devices_online sees the last rotation; the per-profile
        # lines of ONE rotation and every other row are still shown once. Lua: the same keys
        key=(r['code'],r['detail'],r['text_en'])+((episode,) if r['code'] in ROTATION_CODES else ())
        if key in keys:continue
        keys.add(key)
        rows.append({'t':r['t'],'who':r['who'],'code':r['code'],'text_ru':r['text_ru'],'text_en':r['text_en'],'detail':r['detail']})
        if r['code'] in ROTATION_CODES[1:]:episode+=1
        if len(rows)>=MAX_ROWS:break
    return rows


def build(logread_text,uptime_now,epoch_now,files):
    """Rows of the boot timeline (see the module doc). Never raises: junk lines and values are skipped."""
    try:return _build(logread_text,uptime_now,epoch_now,files)
    except Exception:  # noqa: BLE001 - the window must never break on a log line
        return []


def format_rows(rows,lang):
    """'+070 с  Auto   клиенты в интернете через ...' (lang 'ru') or '+070 s  Auto   clients online via ...' (else).
    Rows that are not well-formed are skipped."""
    out=[]
    if not isinstance(rows,list):return out
    ru=lang=='ru'
    for row in rows:
        if not isinstance(row,dict):continue
        t,who,text=row.get('t'),row.get('who'),row.get('text_ru' if ru else 'text_en')
        if isinstance(t,bool) or not isinstance(t,(int,float)):continue
        if isinstance(t,float) and not math.isfinite(t):continue
        if t!=math.floor(t) or not 0<=t<=MAX_T:continue
        if not isinstance(who,str) or who not in WHO or not isinstance(text,str):continue
        out.append('+%03d %s  %-7s%s'%(int(t),'с' if ru else 's',who,text))
    return out


ONLINE_TEXT={'ru':'HomenSAI Auto VPN: интернет у устройств через %d с после включения (Пульт → Журнал → «Загрузка по секундам»)',
             'en':'HomenSAI Auto VPN: internet for the devices %d s after power-on (Console → Log → "Boot by seconds")'}


ROTATION_CODES=('BOOT-TL-GL-ROTATION','BOOT-TL-GL-ROTATION-DONE','BOOT-TL-GL-ROTATION-FAILED')


def devices_online(rows):
    """The second the clients had internet (owner spec 12.11.2026: the router cannot see the devices, so it is the moment our
    carry put them online, else the moment GL took the network over), or None. a12-43 (P4/P8 after an owner Stop, VPN-FLT-046):
    if GL's own tunnel-switch rotation ran at or after that moment the devices did not keep internet, so the answer is the
    first rotation-done second from the LAST rotation row on, or None when that rotation failed or never ended."""
    online,rot,done=None,None,[]
    for r in rows if isinstance(rows,list) else []:
        if not isinstance(r,dict) or isinstance(r.get('t'),bool) or not isinstance(r.get('t'),int):continue
        code=r.get('code')
        if online is None and (code=='BOOT-TL-AUTO-CARRY-ON' or code=='BOOT-TL-AUTO-CARRY-OFF' and r.get('detail')=='SESSION-GL'):online=r['t']
        elif code=='BOOT-TL-GL-ROTATION':rot=r['t'] if rot is None else max(rot,r['t'])
        elif code=='BOOT-TL-GL-ROTATION-DONE':done.append(r['t'])
    if online is None:return None
    if rot is None or rot<online:return online
    later=[t for t in done if t>=rot]
    return min(later) if later else None


def online_text(seconds,lang):
    """The short Telegram line; lang ru / en, else EN, a blank line, RU."""
    if lang in ('ru','en'):return ONLINE_TEXT[lang]%seconds
    return ONLINE_TEXT['en']%seconds+'\n\n'+ONLINE_TEXT['ru']%seconds
