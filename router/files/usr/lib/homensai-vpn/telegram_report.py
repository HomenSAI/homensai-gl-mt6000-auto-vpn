"""Telegram delivery; credentials never appear in inventory, status or logs."""
import json
import hashlib
import math
import socket
import ssl
import threading
import uuid
import urllib.error
import re
import subprocess
import time
import urllib.request
from datetime import datetime, timedelta


def option(name):
    try:
        result = subprocess.run(['/sbin/uci', '-q', 'get', 'homensai_vpn.main.'+name],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return ''
    return result.stdout.decode().strip() if result.returncode == 0 else ''


def report_language():
    """a12-32: the UI language for the code meanings of a report; asked only when the error table is on the router (no table:
    the codes stay bare and nothing is run). Lua twin: telegram.deliver (d.language under the same condition)."""
    import errdb
    if not errdb.available():return None  # a12-111: one short read, the table is never kept in memory
    try:
        lang=option('appearance_language')
    except Exception:
        return None
    return lang if lang in ('en','ru') else None


def format_report(status, minutes, now=None, items=None, lang=None, own=None):
    # a12-32: a code is told with its short meaning (UI language) and the numeric code of the error database (errdb.py);
    # without the table on the router the former code stays alone. Lua twin: telegram.format_report(..., lang).
    import errdb
    def tell(code):return errdb.label(code,lang)
    from telegram_items import ITEMS
    items=ITEMS if items is None else items
    now=time.time() if now is None else now
    if tuple(items)==('brief',):
        from telegram_brief import format_brief
        return format_brief(status,now-minutes*60,now,now)
    lines = ['HomenSAI Auto VPN · monitoring', datetime.fromtimestamp(now).strftime('%d.%m.%Y %H:%M Europe/Berlin'),
             'Report interval: %s min' % minutes,
             'Code: '+_code_line('TELEGRAM-REPORT-PERIOD','ru' if lang=='ru' else 'en')]
    if 'servers' in items and own is not None:
        # a12-108 tg (owner 29.11.2026 22:00): in «Свой VPN» mode the module's channels, codes and transitions (tg_own) - the GL channel
        # lines stay only in GL mode (they do not describe the current VPN)
        lines.append('«Свой VPN»:' if lang == 'ru' else '«Own VPN»:')
        lines.extend(own)
    elif 'servers' in items:
        lines.append('Currently connected servers:')
        active = [p for p in status.get('profiles', []) if p.get('interface')]
        for p in active:
            role='Primary channel' if p.get('role')=='source' else 'Reserve channel' if p.get('role')=='target' else 'Profile outside the confirmed pair'
            # server display standard: the server the channel uses now, "Country · City · IP (host)" (server_place.py)
            try:
                import server_place
                where=server_place.profile_line(server_place.places(),status,p,'en')
            except Exception:where=''
            lines.append('%s · %s · %s · %s · HTTPS %s ms%s' %
                         (role,p['name'], p['protocol'], tell(p['code']) if p.get('code') else 'OK', p.get('rtt_ms', '—'),' · '+where if where else ''))
        if not active:
            lines.append('No connected profiles found.')
    cutoff = now-minutes*60
    if 'events' in items:
        events = [e for e in status.get('events', []) if e.get('time', 0) >= cutoff]
        lines.append('State changes during the interval: %s' % len(events))
        for event in events[-20:]:
            role='Primary channel' if event.get('role')=='source' else 'Reserve channel' if event.get('role')=='target' else 'Channel not saved in event' if event.get('profile') else 'Service'
            lines.append('%s · %s · %s · %s' % (datetime.fromtimestamp(event['time']).strftime('%H:%M:%S'),
                                          role,event.get('profile', 'service'), tell(event.get('code', 'OK'))))
    accounting = status.get('accounting', {})
    month = datetime.fromtimestamp(now).strftime('%Y-%m')
    if 'traffic' in items:
        traffic = accounting.get('months', {}).get(month)
        if traffic:
            lines.append('VPN traffic %s: %.3f GB (since monitoring started)' %
                         (month, (traffic.get('rx', 0)+traffic.get('tx', 0))/1e9))
        else:
            lines.append('Traffic: no accumulated measurements yet.')
    native=status.get('native_failover',{})
    if 'controller' in items:
        state=native.get('state','UNKNOWN')
        if not isinstance(state,str) or not re.fullmatch(r'[A-Z0-9_-]{1,96}',state):state='UNKNOWN'
        lines.append('Native controller: %s (not proof of LAN availability).' % state)
    # An alarm is never optional: it says that automatic switching has stopped.
    alarm=native.get('alarm')
    if isinstance(alarm,str) and re.fullmatch(r'[A-Z0-9_-]{1,96}',alarm):lines.append('ALARM: %s. Automatic switching is stopped; see the Events page and Help.' % tell(alarm))
    history=status.get('native_history',{})
    if 'controller_events' in items:
        if history.get('error'):lines.append('Controller history unavailable: %s.' % tell('HISTORY-001'))
        native_events=[e for e in history.get('events',[]) if isinstance(e.get('time'),(int,float)) and e['time']>=cutoff]
        lines.append('Controller events during the interval: %s' % len(native_events))
        for event in native_events[-10:]:
            event_state=event.get('state','UNKNOWN')
            if not isinstance(event_state,str) or not re.fullmatch(r'[A-Z0-9_-]{1,96}',event_state):event_state='UNKNOWN'
            codes=[c for c in event.get('codes',[]) if isinstance(c,str) and re.fullmatch(r'[A-Z0-9_-]{1,96}',c)]
            lines.append('%s · %s%s · %s' % (datetime.fromtimestamp(event['time']).strftime('%H:%M:%S'),event_state,' · trial' if event.get('trial') else '',', '.join(tell(c) for c in codes)))
    totals=history.get('months',{}).get(month)
    if totals and 'controller_totals' in items:
        lines.append('Controller %s, accumulated: attempts %s; trials passed %s; automatic commits %s; rollbacks %s. This is a partial month.' % (month,totals.get('attempts',0),totals.get('trials_passed',0),totals.get('committed',0),totals.get('rollbacks',0)))
    if 'gaps' in items:
        lines.extend(['Observation gaps: %s' % accounting.get('gaps', 0),
                      'Router-originated IPv4 checks. A failure cause is stated only when supported by evidence.'])
    return '\n'.join(lines)[:4000]


class DeliveryError(Exception):
    def __init__(self,code,uncertain=False,retry_after=300):
        self.code=code;self.uncertain=uncertain;self.retry_after=retry_after
        super().__init__(code)


# Owner decision 10.11.2026 (Telegram egress): a message goes ONLY through a working VPN tunnel. With no carrying tunnel
# nothing is connected or looked up and the sender fails with TELEGRAM-VPN-WAIT: a retryable wait, not a failed delivery
# (no counter moves, nothing is uncertain); the item stays queued and the usual backoff (WAIT_RETRY s) tries again.
# Twin: telegram.vpn_wait / failure_counter.
VPN_WAIT='TELEGRAM-VPN-WAIT'
WAIT_RETRY=60
API_HOST='api.telegram.org'
DOH_HOST='dns.google'
DOH_ADDRESS='8.8.8.8'


def vpn_wait():
    error=DeliveryError(VPN_WAIT,False,WAIT_RETRY)
    error.wait=True
    return error


def failure_count(state,error):
    """The state counter a failed delivery moves, as a dict to merge: nothing for the VPN wait."""
    if getattr(error,'wait',False):return {}
    counter='unknown_deliveries' if error.uncertain else 'known_failures'
    return {counter:state.get(counter,0)+1}


def config_snapshot():
    result=subprocess.run(['/usr/bin/lua','/usr/lib/homensai-vpn/telegram_private.lua'],
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=3)
    if result.returncode or len(result.stdout)>16384:raise ValueError('TELEGRAM-CONFIG')
    data=json.loads(result.stdout)
    if not isinstance(data,dict):raise ValueError('TELEGRAM-CONFIG')
    return data


def rejection(code,retry_after=300):
    known={400:'TELEGRAM-REQUEST-REJECTED',401:'TELEGRAM-TOKEN-REJECTED',403:'TELEGRAM-PERMISSION',429:'TELEGRAM-RATE-LIMIT'}
    return DeliveryError(known.get(code,'TELEGRAM-DELIVERY-UNKNOWN'),code not in known,max(300,min(3600,retry_after)))


CONTEXT={'status':None}  # the status of this delivery round (carrier picks the tunnel from its profiles)


def kernel_role():
    """selected_policy.role of the pair state: only the PREFERENCE of the carrying tunnel; None when unknown."""
    from agent import PERSIST,read_json
    try:
        data=read_json(PERSIST/'pair-auto-state.json',{}).get('data')
        role=data['selected_policy']['role']
    except (OSError,ValueError,AttributeError,KeyError,TypeError):return None
    return role if role in ('source','target') else None


# a12-97 T1 (owner rule 10.11 stays: only through a VPN tunnel, never the WAN): in «Свой VPN» the GL profiles are down and the module's
# devices are unknown to netifd, so carrier() found nothing and every message waited (TELEGRAM-VPN-WAIT) until a return to GL. The
# module writes <ram>/egress.json every tick ({v, up, devs: [{dev, tunnel, role, ok}]}, up/ok = /proc/uptime): a device is used only
# when its name is a module tunnel (ovwN WireGuard, ovoN OpenVPN), the file and its ok stamp are at most EGRESS_FRESH s old by this
# router's uptime (a stamp from the future by more than 5 s is refused). Lua twin: telegram.egress_carrier.
OWNVPN_EGRESS='/var/run/homensai-ov/egress.json'
EGRESS_FRESH=90


def egress_dev(dev):
    return isinstance(dev,str) and re.fullmatch(r'ov[wo][0-9]{1,2}',dev) is not None


def egress_carrier(text,now):
    """The module's live tunnel {'device','mark':0,'profile':'own:<tunnel>'} or None (see above). Lua twin: egress_carrier."""
    def fresh(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and v==v and v<=now+5 and now-v<=EGRESS_FRESH
    if not isinstance(text,(str,bytes)) or len(text)>16384 or not isinstance(now,(int,float)):return None
    try:data=json.loads(text)
    except ValueError:return None
    if not isinstance(data,dict) or not isinstance(data.get('devs'),list) or not fresh(data.get('up')):return None
    for e in data['devs']:
        if isinstance(e,dict) and egress_dev(e.get('dev')) and fresh(e.get('ok')):
            tunnel=e.get('tunnel') if isinstance(e.get('tunnel'),str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,31}',e.get('tunnel')) else '?'
            return {'device':e['dev'],'mark':0,'profile':'own:'+tunnel}
    return None


def own_egress(path=None):
    try:
        with open(path or OWNVPN_EGRESS,'rb') as f:text=f.read(16385)
        with open('/proc/uptime') as f:now=float(f.read().split()[0])
    except (OSError,ValueError,IndexError):return None
    return egress_carrier(text,now)


def carrier(status=None):
    """The carrying tunnel {'device','mark'} or None. The pair's kernel role is only the preference; a profile must be active,
    without a probe code, and agent.route_binding must return a valid device (+fwmark) right now. Lua twin: pick_carrier."""
    own=own_egress()  # a12-97 T1: «Свой VPN» carries -> its tunnel (GL's profiles are down then)
    if own:return own
    from agent import RUNTIME,read_json,route_binding
    status=status if isinstance(status,dict) else CONTEXT['status']
    if not isinstance(status,dict):
        try:status=read_json(RUNTIME/'status.json',{})
        except (OSError,ValueError):status={}
    profiles=status.get('profiles') if isinstance(status,dict) else None
    if not isinstance(profiles,list):return None
    role=kernel_role()
    usable=[p for p in profiles if isinstance(p,dict) and p.get('interface') and not p.get('code')]
    ordered=[p for p in usable if role is not None and p.get('role')==role]+[p for p in usable if not (role is not None and p.get('role')==role)]
    for profile in ordered:
        try:binding=route_binding(profile['interface'])
        except Exception:continue
        device=binding.get('device') if isinstance(binding,dict) else None
        if isinstance(binding,dict) and binding.get('code') is None and isinstance(device,str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,15}',device):
            mark=binding.get('mark')
            return {'device':device,'mark':mark if isinstance(mark,int) and not isinstance(mark,bool) else 0,'profile':profile.get('id')}
    return None


def public_ipv4(text):
    import ipaddress
    if not isinstance(text,str):return False
    try:address=ipaddress.IPv4Address(text)
    except (ValueError,TypeError):return False
    return address.is_global and not address.is_multicast and not address.is_reserved


def doh_address(body):
    """The first usable A record of a dns.google JSON answer, or None. Lua twin: doh_address."""
    if not isinstance(body,(bytes,str)) or len(body)>32768:return None
    try:result=json.loads(body)
    except ValueError:return None
    if not isinstance(result,dict) or result.get('Status')!=0 or not isinstance(result.get('Answer'),list):return None
    for answer in result['Answer']:
        if isinstance(answer,dict) and answer.get('type')==1 and public_ipv4(answer.get('data')):return answer['data']
    return None


def _bound_tls(binding,address,hostname,seconds):
    """A TLS connection to the fixed address through the tunnel device: SO_BINDTODEVICE (+SO_MARK) is set before connect,
    the certificate is checked for the hostname, the system resolver is never asked."""
    from agent import SO_BINDTODEVICE,bound_socket
    if str(binding.get('profile') or '').startswith('own:') and egress_dev(binding.get('device')):
        # a12-97 T1: a module tunnel (ovwN / ovoN) carries without a GL fwmark: bound to the device only, like the module's own probes
        raw=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        try:raw.setsockopt(socket.SOL_SOCKET,SO_BINDTODEVICE,binding['device'].encode('ascii')+b'\0')
        except BaseException:
            raw.close()
            raise
    else:raw=bound_socket(binding['device'],binding['mark'])
    try:
        raw.settimeout(seconds)
        raw.connect((address,443))
        return ssl.create_default_context().wrap_socket(raw,server_hostname=hostname)
    except BaseException:
        raw.close()
        raise


def _http(sock,request,limit):
    import http.client
    sock.sendall(request)
    response=http.client.HTTPResponse(sock)
    response.begin()
    return response.status,response.read(limit)


def resolve_through(binding):
    """api.telegram.org through the tunnel: DNS over HTTPS to dns.google (8.8.8.8) bound to the device. Lua twin: resolve_through."""
    request=('GET /resolve?name=%s&type=A HTTP/1.1\r\nHost: %s\r\nAccept: application/dns-json\r\nConnection: close\r\n\r\n'%(API_HOST,DOH_HOST)).encode('ascii')
    try:
        with _bound_tls(binding,DOH_ADDRESS,DOH_HOST,5) as sock:
            sock.settimeout(8)
            status,body=_http(sock,request,32769)
        address=doh_address(body) if status==200 else None
        if address is None:raise ValueError('doh')
        return address
    except ssl.SSLCertVerificationError:raise DeliveryError('TELEGRAM-TLS')
    except Exception:raise DeliveryError('TELEGRAM-DNS')


def exchange(binding,address,path,payload):
    """One HTTPS POST to api.telegram.org through the tunnel -> (status, body). Raises ssl.SSLCertVerificationError / OSError."""
    request=('POST %s HTTP/1.1\r\nHost: %s\r\nContent-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n'%(path,API_HOST,len(payload))).encode('ascii')+payload
    with _bound_tls(binding,address,API_HOST,10) as sock:
        sock.settimeout(15)
        return _http(sock,request,65537)


# a12-103 (owner 28.11.2026 23:00 «Telegram по режиму»): every message names the mode that runs now (tg_mode: «Свой VPN» with its protocol,
# server, internet and lines / GL with its VPN client and Auto / a transition), right after its code line; a text that already carries a
# mode line (a report framed in deliver) is left as it is. Never fails the send. Lua twin: telegram.mode_framed.
def mode_facts(status=None):
    try:
        import tg_mode
        return tg_mode.current(status if isinstance(status,dict) else CONTEXT['status'])
    except Exception:  # noqa: BLE001
        return None


def mode_framed(text,facts=None,report=False):
    try:
        import tg_mode
        return tg_mode.frame(text,facts if facts is not None else mode_facts(),report)
    except Exception:  # noqa: BLE001
        return text


def _mode_class(facts):
    try:
        import tg_mode
        return tg_mode.mode_class(facts)
    except Exception:  # noqa: BLE001
        return None


def gl_only(facts):
    """a12-103: a notice about GL's own VPN machinery (its lanes, servers, account, Auto) is sent only in GL mode; unknown facts send."""
    return _mode_class(facts) in ('gl',None)


def auto_advice(facts):
    """a12-103: a notice that advises Auto (Start, the Auto page) is sent only in GL mode and while Auto is not retired (VPN-INST-187)."""
    return gl_only(facts) and not (isinstance(facts,dict) and facts.get('auto')=='off')


_MUTE=threading.local()


def send_message(config,text):
    from report_calendar import limited_text
    if getattr(_MUTE,'on',False):return None  # a12-111 rc2: a round in «telegram_what = loss» lets the other notices run silently (see deliver)
    token=config.get('telegram_token','');chat=config.get('telegram_chat','')
    if not isinstance(token,str) or not isinstance(chat,str) or not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+',token) or not re.fullmatch(r'(?:-?[0-9]{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31})',chat):
        raise DeliveryError('TELEGRAM-CONFIG')
    # no carrying tunnel: not one socket, not one lookup
    try:binding=carrier()
    except Exception:binding=None
    if not binding:raise vpn_wait()
    payload=json.dumps({'chat_id':chat,'text':limited_text(mode_framed(text))}).encode()
    try:
        address=resolve_through(binding)
        status,raw=exchange(binding,address,'/bot'+token+'/sendMessage',payload)
        if status<200 or status>=300:raise rejection(status)
        if len(raw)>65536:raise DeliveryError('TELEGRAM-DELIVERY-UNKNOWN',True)
        result=json.loads(raw)
        if not isinstance(result,dict):raise DeliveryError('TELEGRAM-DELIVERY-UNKNOWN',True)
        if result.get('ok') is not True:
            delay=(result.get('parameters') or {}).get('retry_after',300)
            raise rejection(result.get('error_code'),delay if type(delay) is int else 300)
        mid=(result.get('result') or {}).get('message_id') if isinstance(result.get('result'),dict) else None
        return mid if isinstance(mid,int) and not isinstance(mid,bool) and 0<mid<2**52 else None  # security review 111 L-1: the sent message id
    except ssl.SSLCertVerificationError:raise DeliveryError('TELEGRAM-TLS')
    except socket.gaierror:raise DeliveryError('TELEGRAM-DNS')
    except DeliveryError:raise
    except Exception:raise DeliveryError('TELEGRAM-DELIVERY-UNKNOWN',True)


def traffic_snapshot(status,now):
    accounting=status.get('accounting',{})
    def totals(data):return {key:row.get('rx',0)+row.get('tx',0) for key,row in data.get('months',{}).items()}
    return {'time':status.get('time',now),'vpn':totals(accounting),'wan':totals(accounting.get('wan') or {})}


def delta_lines(status,saved,now):
    old=saved.get('snapshot');current=traffic_snapshot(status,now)
    if not isinstance(old,dict):return ['Traffic delta: unavailable until the first confirmed report snapshot.']
    lines=['Traffic delta since last confirmed report (%s):' % datetime.fromtimestamp(old.get('time',now)).strftime('%Y-%m-%d %H:%M')]
    for key,label in (('wan','WAN'),('vpn','VPN interfaces')):
        threshold=(datetime.fromtimestamp(old.get('time',now)).date().replace(day=1)-timedelta(days=1)).strftime('%Y-%m')
        before={month:value for month,value in old.get(key,{}).items() if month>=threshold}
        if not before or not current[key]:lines.append(label+': no comparable counters.');continue
        if any(month not in current[key] or current[key][month]<value for month,value in before.items()):
            lines.append(label+': counter discontinuity; delta is unknown.');continue
        delta=sum(value-before.get(month,0) for month,value in current[key].items() if month>=min(before))
        lines.append('%s: %.3f GB (available interface counters).' % (label,delta/1e9))
    return lines


# A long VENDOR-WORKER-BUSY (pair_auto.busy_fields) is told at once, apart from the schedule: no report is moved, the sender state
# and flash are not touched. RAM key: one notice per cause and pid until the state ends; a failed send is tried again after the
# usual backoff. The text says what was observed, not that GL is idle. Lua: telegram.vendor_notice (the same text and file).
NOTICE_FILE='telegram-vendor-notice.json'
NOTICE_MAX_AGE=60
NOTICE_TEXT={
    'VENDOR-BUSY-RTP-LOCK-DEAD':'The GL.iNet rtp2 lock file names a process that is no longer running. This does not prove GL.iNet has finished: a killed rtp2 can leave its child commands running. A router reboot clears the file.',
    'VENDOR-BUSY-RTP-LOCK-LIVE':'An rtp2 process named in the GL.iNet lock file is running.',
    'VENDOR-BUSY-TUNNEL-SWITCH':'A GL.iNet tunnel-switch lock file is present.',
    'VENDOR-BUSY-WORKERS':'No GL.iNet lock file is visible, but GL.iNet workers or service queues are running.',
    'VENDOR-BUSY-UNIDENTIFIED':'The router reports GL.iNet busy and the cause could not be identified. A missing file does not prove GL.iNet is idle.'}


def vendor_notice_key(native,now):
    if not isinstance(native,dict) or native.get('state')!='BLOCKED' or native.get('reason') not in NOTICE_TEXT:return None
    stamp=native.get('time')
    if isinstance(stamp,bool) or not isinstance(stamp,(int,float)) or now-stamp>NOTICE_MAX_AGE:return None
    pid=native.get('vendor_lock_pid')
    return '%s:%d'%(native['reason'],pid if isinstance(pid,int) and not isinstance(pid,bool) else 0)


def _code_line(code,lang):
    """a12-54 (owner 18.11.2026): the code of a message as the database line (errdb.code_line); the bare code when the table is not
    on this machine. Lua twin: errdb.code_line."""
    try:
        import errdb
        return errdb.code_line(code,lang)
    except Exception:
        return code


def vendor_notice_text(native):
    pid=native.get('vendor_lock_pid');workers=native.get('vendor_workers')
    return ('HomenSAI Auto VPN notice: %s\nObserved: Auto has been blocked by %s for %d s. %s'%(_code_line(native['reason'],'en'),_code_line('VENDOR-WORKER-BUSY','en'),native.get('busy_seconds') or 0,NOTICE_TEXT[native['reason']])
            +('\nLock pid: %d'%pid if isinstance(pid,int) else '')+'\nVendor workers seen: '+(str(workers) if isinstance(workers,int) else 'not read')
            +'\nAuto stays blocked and makes no switch attempt. It does not remove any lock.')


def vendor_notice(config,status,state,now):
    """-> state"""
    from agent import RUNTIME,atomic_json,read_json
    from auto_control import control_lock
    native=status.get('native_failover');path=RUNTIME/NOTICE_FILE
    key=vendor_notice_key(native,now)
    try:known=read_json(path,{}).get('key')
    except (OSError,ValueError,AttributeError):known=None
    if key is None:
        if known is not None:
            try:path.unlink()
            except OSError:pass
        return state
    if known==key:return state
    with control_lock(RUNTIME/'telegram-control'):
        try:send_message(config,vendor_notice_text(native))
        except DeliveryError as error:
            return dict(state,attempt=now,last_code=error.code,retry_after=error.retry_after,**failure_count(state,error))
        atomic_json(path,{'key':key})
    return dict(state,last_code='TELEGRAM-DELIVERED')


# R3 (2.1.0-alpha12): a long WRITER-UNRESOLVED (status.writer_alarm, writer_alarm.py) is told once per recorded writer
# (key: the record time), gated like the VENDOR-BUSY notice (only from deliver: Telegram on, valid chat and token, the usual
# backoff). RAM key file; removed when the alarm ends. Text EN then RU. Lua: telegram.writer_notice.
WRITER_NOTICE_FILE='telegram-writer-notice.json'


def writer_notice_key(alarm):
    if not isinstance(alarm,dict) or alarm.get('code')!='WRITER-UNRESOLVED-ALARM':return None
    since=alarm.get('since')
    return 'WRITER:%d'%int(since) if type(since) in (int,float) and math.isfinite(since) else 'WRITER:damaged'


def writer_notice_text(alarm):
    command=alarm.get('command') if isinstance(alarm.get('command'),str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,32}',alarm['command']) else 'unknown'
    age=alarm.get('age') if type(alarm.get('age')) is int else None
    return ('HomenSAI Auto VPN notice: '+_code_line('WRITER-UNRESOLVED-ALARM','en')+'\n'
            +('A policy writer (%s) has not confirmed its end for %s s. '%(command,age if age is not None else '?'))
            +('Its ownership record cannot be read back. ' if alarm.get('damaged') else '')
            +'Recovery waits and changes nothing. What to do: reboot the router, or on the Overview check that no uci or rtp2 command runs and press "Clear the stuck writer record".\n'
            +_code_line('WRITER-UNRESOLVED-ALARM','ru')+'\n'
            +('Программа записи политики (%s) не подтвердила завершение уже %s с. '%(command,age if age is not None else '?'))
            +('Её запись владения не читается. ' if alarm.get('damaged') else '')
            +'Восстановление ждёт и ничего не меняет. Что сделать: перезагрузите роутер или на «Обзоре» убедитесь, что не идёт команда uci или rtp2, и нажмите «Снять зависшую запись».')


def writer_notice(config,status,state,now):
    """-> state"""
    from agent import RUNTIME,atomic_json,read_json
    from auto_control import control_lock
    alarm=status.get('writer_alarm');path=RUNTIME/WRITER_NOTICE_FILE
    key=writer_notice_key(alarm)
    try:known=read_json(path,{}).get('key')
    except (OSError,ValueError,AttributeError):known=None
    if key is None:
        if known is not None:
            try:path.unlink()
            except OSError:pass
        return state
    if known==key:return state
    with control_lock(RUNTIME/'telegram-control'):
        try:send_message(config,writer_notice_text(alarm))
        except DeliveryError as error:
            return dict(state,attempt=now,last_code=error.code,retry_after=error.retry_after,**failure_count(state,error))
        atomic_json(path,{'key':key})
    return dict(state,last_code='TELEGRAM-DELIVERED')


# ROADMAP 21 (owner decision 09.11.2026): the boot resume gave up after 1 hour -> ONE notice per give-up episode.
# boot_resume only RECORDS: RAM boot-resume.json {state:FAILED,trigger:boot,code,notice:<hex32 episode id>}; the id lives for the
# whole episode (the slow 10-min retries re-publish it) and is gone after RUNNING / RESUMED / SKIPPED (owner Stop). Told-ness is
# a RAM file {key:id} written (atomically) after a confirmed send and removed when the row has no id; RAM like the boot-resume
# row itself, so a power cut starts a new hour, a new episode and a new notice (no flash writes). A send that succeeded but
# whose key was not written is told again on the next round (at-least-once, never lost). The owner's Stop wins:
# boot_resume.wanted is read again right before the send. The sender never touches the resume: no Start, no terms.
# Text: the UI language (appearance_language en|ru), unknown or unset: EN, a blank line, RU; only the validated code word.
# Lua: telegram.boot_notice (same file, same text).
BOOT_NOTICE_FILE='telegram-boot-notice.json'
BOOT_STATE='boot-resume.json'
BOOT_TEXT={
    'en':('HomenSAI Auto VPN: Auto did not resume','The router restarted and Auto did not come back within 1 hour. Last code: ',
          'The router keeps trying every 10 minutes; the working tunnels stay up. This notice is sent once.',
          'What to do: open the Auto page and Help for the code, then press Start when you want Auto on.'),
    'ru':('HomenSAI Auto VPN: Auto не вернулся','Роутер перезагрузился, и Auto не вернулся за 1 час. Последний код: ',
          'Роутер продолжает пробовать каждые 10 минут; работающие туннели остаются поднятыми. Это уведомление отправляется один раз.',
          'Что сделать: откройте страницу Auto и Справку по этому коду, затем нажмите «Старт», когда Auto нужен.')}


def _hex32(value):
    return isinstance(value,str) and re.fullmatch(r'[0-9a-f]{32}',value) is not None


def boot_notice_key(row):
    if not isinstance(row,dict) or row.get('state')!='FAILED' or row.get('trigger')!='boot' or not _hex32(row.get('notice')):return None
    code=row.get('code')
    return row['notice'] if isinstance(code,str) and re.fullmatch(r'[A-Z0-9_-]{1,96}',code) else None


def boot_notice_text(code,lang):
    def block(l):
        t=BOOT_TEXT[l]
        return '\n'.join((t[0],t[1]+_code_line(code,l),t[2],t[3]))
    if lang=='en':return block('en')
    if lang=='ru':return block('ru')
    return block('en')+'\n\n'+block('ru')


def boot_notice(config,state,now):
    """-> state. ORDER (the kill points, see telegram.lua boot_notice): the told key is written ONLY AFTER a confirmed send =
    AT-LEAST-ONCE. A kill before the send sends it on the next round; a kill between the send and the key write sends it a
    second time (at most once more), never lost; a kill after the key write sends nothing more. RAM files: a power cut
    starts a new episode. The owner's Stop is checked right before the send (inside the lock)."""
    from agent import RUNTIME,PERSIST,atomic_json,read_json
    from auto_control import control_lock
    from boot_resume import wanted
    from report_calendar import limited_text
    path=RUNTIME/BOOT_NOTICE_FILE
    try:row=read_json(RUNTIME/BOOT_STATE,None)
    except (OSError,ValueError):return state  # unreadable: decide nothing
    try:known=read_json(path,{}).get('key')
    except (OSError,ValueError,AttributeError):known=None
    if not (isinstance(row,dict) and _hex32(row.get('notice'))):  # no episode (reset, Stop, a new boot): forget the told key
        if known is not None:
            try:path.unlink()
            except OSError:pass
        return state
    key=boot_notice_key(row)
    if key is None or known==key:return state
    lang=option('appearance_language');lang=lang if lang in ('en','ru') else None
    text=limited_text(boot_notice_text(row['code'],lang))
    with control_lock(RUNTIME/'telegram-control'):
        # the owner's Stop (a newer latch), a missing or a damaged marker: nothing is sent
        try:ok,_=wanted(PERSIST)
        except Exception:ok=False
        if not ok:return state
        try:send_message(config,text)
        except Exception as error:  # Lua twin: a failure that is no delivery error is an uncertain delivery
            if not isinstance(error,DeliveryError):error=DeliveryError('TELEGRAM-DELIVERY-UNKNOWN',True)
            return dict(state,attempt=now,last_code=error.code,retry_after=error.retry_after,**failure_count(state,error))
        try:atomic_json(path,{'key':key})
        except (OSError,ValueError):pass
    return dict(state,last_code='TELEGRAM-DELIVERED')


# alpha12-8 fast boot (owner decision 11.11.2026): ONE message per boot that followed a POWER CUT, when the first carrier was proven.
# The fast-boot code writes RAM boot-carry.json {profile,name,primary,uptime_proven,boot_id}; the cause comes from boot_cause
# (RAM boot-kind.json, the first start of the boot wins). Missing / corrupt marker or a cause other than power-cut = not yet, nothing sent.
# Told-ness = state.boot_carry_id (the sender ledger, flash, one small write per boot) saved AT ONCE after a confirmed send;
# inside the control lock the persisted ledger is read again, so a second cron/notifier run never repeats it. ORDER: confirmed
# send -> ledger write = AT-LEAST-ONCE (a kill between them repeats it once, never loses it). Sent only through send_message
# (VPN binding; no tunnel = TELEGRAM-VPN-WAIT, retried after WAIT_RETRY s). The later return to the primary is NOT reported.
# Text: appearance_language en|ru, unset: EN, a blank line, RU. Lua: telegram.boot_carry_notice (same file, same text).
BOOT_CARRY_FILE='boot-carry.json'
BOOT_CARRY_MAX_UPTIME=86400
BOOT_CARRY_TEXT={
    'en':('HomenSAI Auto VPN: internet is back after a power cut',
          'Time from power-on to internet through a VPN: %d s',
          'Carrier channel (primary): %s','Carrier channel (not the primary): %s',
          'A later return to the primary channel is not reported. This notice is sent once per boot.'),
    'ru':('HomenSAI Auto VPN: интернет восстановлен после отключения питания',
          'Время от включения питания до интернета через VPN: %d с',
          'Канал-носитель (основной): %s','Канал-носитель (не основной): %s',
          'Последующий возврат на основной канал не сообщается. Это уведомление отправляется один раз за загрузку.')}


def _carry_id(value):
    return isinstance(value,str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,64}',value) is not None


def _carry_name(value):
    if not isinstance(value,str):return None
    cleaned=''.join(' ' if ord(c)<32 or ord(c)==127 else c for c in value).strip(' ')
    return cleaned[:64] if cleaned else None


def boot_carry_marker(runtime=None):
    # The proven fast-boot carrier {'name','primary','uptime','boot_id'}, or None (missing or corrupt = not yet). Lua twin: boot_carry_marker.
    from agent import RUNTIME,read_json
    try:row=read_json((runtime or RUNTIME)/BOOT_CARRY_FILE,None)
    except Exception:return None
    if not isinstance(row,dict):return None
    profile=row.get('profile');name=_carry_name(row.get('name'));primary=row.get('primary');up=row.get('uptime_proven')
    if isinstance(profile,bool) or not (isinstance(profile,int) or _carry_id(profile)):return None
    if name is None or not isinstance(primary,bool) or not _carry_id(row.get('boot_id')):return None
    if isinstance(up,bool) or not isinstance(up,(int,float)) or not 0<=up<=BOOT_CARRY_MAX_UPTIME:return None
    return {'name':name,'primary':primary,'uptime':float(up),'boot_id':row['boot_id'],'profile':profile}


def boot_carry_lines(marker,runtime=None):
    # The carrier by the server display standard (owner 12.11.2026), per language: "OpenVPN · Германия, Франкфурт ·
    # 185.12.34.56 (40354_2034) · host" from the RAM server_pick block, else "OpenVPN (40354_2034)"; None when the
    # profile is no pair profile id (the marker name is shown as before). Never raises. Lua twin: boot_carry_lines.
    try:
        from agent import RUNTIME,read_json
        import server_place
        try:pick=read_json((runtime or RUNTIME)/'server-pick.json',None)
        except Exception:pick=None
        places=server_place.places()
        lines={lang:server_place.id_line(places,pick,marker.get('profile'),lang,True) for lang in ('en','ru')}
        return lines if lines['en'] and lines['ru'] else None
    except Exception:  # noqa: BLE001 - the notice never fails on a name
        return None


def boot_carry_text(marker,lang):
    seconds=int(math.floor(marker['uptime']+0.5))
    def block(t):
        name=((marker.get('lines') or {}).get(t[5]) or marker['name'])
        return '\n'.join((t[0],('Код: ' if t[5]=='ru' else 'Code: ')+_code_line('TELEGRAM-BOOT-CARRY',t[5]),t[1]%seconds,(t[2] if marker['primary'] else t[3])%name,t[4]))
    if lang=='en':return block(BOOT_CARRY_TEXT['en']+('en',))
    if lang=='ru':return block(BOOT_CARRY_TEXT['ru']+('ru',))
    return block(BOOT_CARRY_TEXT['en']+('en',))+'\n\n'+block(BOOT_CARRY_TEXT['ru']+('ru',))


def boot_carry_notice(config,state,now,runtime=None,persist=None):
    # -> state. Gated by deliver() (Telegram on, valid chat and token, the usual backoff). runtime/persist: test hooks.
    from agent import RUNTIME
    from auto_control import control_lock
    from report_calendar import limited_text
    import boot_cause,telegram_state
    runtime=runtime or RUNTIME
    if boot_cause.read_kind(runtime)!=boot_cause.KIND_POWER_CUT:return state
    marker=boot_carry_marker(runtime)
    if marker is None or state.get('boot_carry_id')==marker['boot_id']:return state
    lang=option('appearance_language');lang=lang if lang in ('en','ru') else None
    marker=dict(marker,lines=boot_carry_lines(marker,runtime))
    text=limited_text(boot_carry_text(marker,lang))
    with control_lock(runtime/'telegram-control'):
        fresh,_=telegram_state.load(persist)  # a second runner may have told it while this one waited
        if fresh.get('boot_carry_id')==marker['boot_id'] and fresh.get('config_fingerprint')==state.get('config_fingerprint'):
            return dict(state,boot_carry_id=marker['boot_id'])
        try:send_message(config,text)
        except Exception as error:  # Lua twin: a failure that is no delivery error is an uncertain delivery
            if not isinstance(error,DeliveryError):error=DeliveryError('TELEGRAM-DELIVERY-UNKNOWN',True)
            return dict(state,attempt=now,last_code=error.code,retry_after=error.retry_after,**failure_count(state,error))
        state=dict(state,boot_carry_id=marker['boot_id'],last_code='TELEGRAM-DELIVERED')
        try:telegram_state.save(state,persist)  # at once: a kill later in the round must not repeat the message
        except (OSError,ValueError):pass
    return state


# a12-18 part D (owner spec 12.11.2026 «Загрузка по секундам»): ONE short message per boot, "internet for the devices N s after
# power-on", when the boot timeline is frozen (uptime >= 900 s) and knows that moment (boot_timeline.devices_online). Not sent
# when the power-cut carry notice of the same boot was told (owner 11.11.2026: one message per power-cut boot). Ledger
# state.boot_online_id = the kernel boot id, saved at once after a confirmed send (at-least-once). Lua: telegram.boot_online_notice.
BOOT_ONLINE_AFTER=900
def online_text(seconds,lang):
    """a12-54 E1: the boot-online line with its code («Code: DB-CODE (numeric) TELEGRAM-BOOT-ONLINE — text»); lang ru / en, else EN, a blank
    line, RU. Lua twin: telegram.online_text."""
    import boot_timeline
    def block(l):return boot_timeline.ONLINE_TEXT[l]%seconds+'\n'+('Код: ' if l=='ru' else 'Code: ')+_code_line('TELEGRAM-BOOT-ONLINE',l)
    if lang in ('ru','en'):return block(lang)
    return block('en')+'\n\n'+block('ru')


def boot_online_notice(config,state,now,runtime=None,persist=None,io=None):
    from agent import RUNTIME
    from auto_control import control_lock
    from report_calendar import limited_text
    import boot_timeline,boot_timeline_rpc,telegram_state
    try:
        io=io or boot_timeline_rpc.router_io()
        boot_id=(io['read']('/proc/sys/kernel/random/boot_id') or '').strip()
        uptime=boot_timeline_rpc.uptime_of(io['read']('/proc/uptime'))
    except Exception:return state
    if not _carry_id(boot_id) or boot_id in (state.get('boot_online_id'),state.get('boot_carry_id')):return state
    if uptime is None or uptime<BOOT_ONLINE_AFTER:return state
    # CI 12.11.2026 (test_telegram_egress, test_lua_speed_telegram): the Telegram round runs NO command (no logread): only the
    # timeline the RPC already built and froze for this boot is read; none yet -> nothing now (Lua twin the same)
    try:cache=boot_timeline_rpc.cache_load(io['read'](io['runtime']+'/'+boot_timeline_rpc.CACHE))
    except Exception:cache=None
    if not isinstance(cache,dict) or cache.get('frozen') is not True:return state
    seconds=boot_timeline.devices_online(cache.get('rows'))
    if seconds is None:return dict(state,boot_online_id=boot_id)  # nothing to tell for this boot
    lang=option('appearance_language');lang=lang if lang in ('en','ru') else None
    text=limited_text(online_text(seconds,lang))
    with control_lock((runtime or RUNTIME)/'telegram-control'):
        fresh,_=telegram_state.load(persist)
        if fresh.get('boot_online_id')==boot_id and fresh.get('config_fingerprint')==state.get('config_fingerprint'):return dict(state,boot_online_id=boot_id)
        try:send_message(config,text)
        except Exception as error:  # Lua twin: a failure that is no delivery error is an uncertain delivery
            if not isinstance(error,DeliveryError):error=DeliveryError('TELEGRAM-DELIVERY-UNKNOWN',True)
            return dict(state,attempt=now,last_code=error.code,retry_after=error.retry_after,**failure_count(state,error))
        state=dict(state,boot_online_id=boot_id,last_code='TELEGRAM-DELIVERED')
        try:telegram_state.save(state,persist)
        except (OSError,ValueError):pass
    return state


# a12-19 free route (owner 12.11.2026): ONE Telegram message per lane country change - the verified free-route move that
# lane_free.after_apply journaled (status.lanes.apply: phase DONE with country_change and server_line). Ledger
# state.lane_country_told = '<lane id>:<apply time>', saved at once after a confirmed send. Lua: telegram.lane_country_notice.
OWNVPN_NOTICES='/var/run/homensai-ov/notices.json'
OWNVPN_MAX_AGE=21600  # an older notice (Telegram was off, or the round did not run) is not sent any more
OWNVPN_TEXT={
    'fw-changed':('The router firmware was updated and fits this version of HomenS.AI. If «Own VPN» was on before the update, turn it on again on the page when you want.',
        'Прошивка роутера обновлена и подходит для этой версии HomenS.AI. Если «Свой VPN» был включён до обновления, включите его снова на странице, когда захотите.'),  # a12-108 fw
    'fw-incompatible':('«Own VPN» cannot work with this router firmware (%(reason)s). VPN is run by GL now, nothing goes outside the VPN because of the module.\nWhat to do: install a HomenS.AI version for this firmware, or go back to the previous GL firmware keeping the settings, then press «Check again» on the page.',
        '«Свой VPN» не может работать с этой прошивкой роутера (%(reason)s). VPN сейчас ведёт GL, из-за модуля ничего мимо VPN не идёт.\nЧто сделать: установите версию HomenS.AI для этой прошивки или верните прежнюю прошивку GL с сохранением настроек, затем нажмите «Проверить снова» на странице.'),  # a12-108 fw
    'fw-upgrade':('The router firmware was updated. Before that: %(reason)s. An update removes the HomenS.AI program but keeps its settings; it is installed again now.',
        'Прошивка роутера обновлена. Перед этим: %(reason)s. Обновление удаляет программу HomenS.AI, но её настройки остаются; сейчас она снова установлена.'),  # a12-108 fw
    'enabled':('The home network now goes through the module tunnels, the GL VPN is off. You can hand control back with «Give control back to GL» on the page.',
        'Домашняя сеть теперь идёт через туннели модуля, VPN в GL выключен. Вернуть всё обратно можно кнопкой «Вернуть управление GL» на странице.'),
    'gl-returned':('Control of VPN is back with GL, as you asked. The GL VPN works with its own settings again.',
        'Управление VPN возвращено GL по вашей команде. VPN в GL снова работает со своими настройками.'),
    'auto-return':('The module handed VPN back to GL by itself after a failure (reason: %(reason)s). GL runs VPN now. You can turn «Own VPN» on again on the page.',
        'Модуль сам вернул VPN в GL после сбоя (причина: %(reason)s). Сейчас VPN ведёт GL. Включить «Свой VPN» снова можно на странице.'),
    'account-suspect':('No server answers, not even the last working one. Most likely the reason is the VPN account, the key or the internet of the router, not the servers.\nWhat to do: check the subscription and the number of connected devices at the VPN provider.',  # a12-100: softened (a stand test blocks every server on purpose)
        'Не отвечает ни один сервер, даже последний рабочий. Скорее всего, дело в аккаунте VPN, ключе или интернете роутера, а не в серверах.\nЧто сделать: проверьте подписку и число подключённых устройств у VPN-провайдера.'),
    'hold-wait':('No server answers here: %(reason)s. The setting «Hold the country» is on, so the line waits without internet: it goes neither to another country nor outside the VPN. The module keeps checking the servers of this country.\nTo let the line leave for other countries, turn on «after N minutes allow leaving per the list».',
        'Здесь не отвечает ни один сервер: %(reason)s. Включена настройка «Держать страну», поэтому линия ждёт без интернета: ни в другую страну, ни мимо VPN она не идёт. Модуль продолжает проверять серверы этой страны.\nЧтобы разрешить линии уходить в другие страны, включите «через N минут разрешить уход по списку».'),
    'hold-left':('The line had no working server in its own country for too long (%(reason)s) and moved to another one, as your setting allows. It comes back when a server of its own country answers.',
        'У линии слишком долго не было рабочего сервера в своей стране (%(reason)s), и она перешла в другую, как разрешено вашей настройкой. Она вернётся, когда ответит сервер своей страны.'),
    'hold-back':('The line works through a server of its own country again (%(reason)s).',
        'Линия снова работает через сервер своей страны (%(reason)s).'),
    'needs-owner':('The module could not give VPN back to GL: the saved copies of the GL settings cannot be read. «Own VPN» goes on working, nothing leaves outside the VPN.\nWhat to do: press «Give control back to GL» on the page.',
        'Модуль не смог вернуть VPN в GL: сохранённые копии настроек GL не читаются. «Свой VPN» продолжает работать, мимо VPN ничего не выходит.\nЧто сделать: нажмите «Вернуть управление GL» на странице.'),
    'gl-hold':('VPN is handed back to GL (reason: %(reason)s), but the GL VPN has not answered yet. Until it does, the home network has no internet, so that nothing goes outside the VPN.\nIf it lasts, check the VPN page of GL or press «Remove the block» on the page.',
        'VPN возвращён GL (причина: %(reason)s), но VPN в GL ещё не ответил. До его ответа домашняя сеть без интернета, чтобы ничего не пошло мимо VPN.\nЕсли это долго, проверьте страницу VPN в GL или нажмите «Снять блокировку» на странице.'),
    'all-dead':('What is happening:\n• If the other protocol answers, the network moves to it by itself.\n• If nobody answers, there is no internet for now, but nothing goes outside the VPN either. The module keeps looking for a working server.\nThis message is late: Telegram works only through the VPN and waited until a server answered again.',
        'Что происходит:\n• Если ответит другой протокол, сеть перейдёт на него сама.\n• Если не отвечает никто, интернета пока нет, но и мимо VPN ничего не идёт. Модуль продолжает искать рабочий сервер.\nСообщение пришло с задержкой: Telegram работает только через VPN и дождался, пока сервер снова ответит.'),
    'all-dead-end':('A VPN server answers again, the home network has internet.',
        'VPN-сервер снова отвечает, в домашней сети есть интернет.'),
    'return-failed':('The module could not give VPN back to GL (reason: %(reason)s): the GL VPN did not come up in time. «Own VPN» goes on working, nothing leaves outside the VPN. After three failures in a row the module waits 30 minutes.\nTo hand VPN over now, press «Give control back to GL» on the page.',
        'Модуль не смог вернуть VPN в GL (причина: %(reason)s): VPN в GL не поднялся вовремя. «Свой VPN» продолжает работать, мимо VPN ничего не выходит. После трёх неудач подряд модуль ждёт 30 минут.\nЧтобы отдать VPN сейчас, нажмите «Вернуть управление GL» на странице.'),
    'crash-loop':('The «Own VPN» program stopped right after its start several times. The router gives VPN back to GL; if that does not work out, it starts the program again. Nothing goes outside the VPN.\nPlease send the log to the developer.',
        'Программа «Свой VPN» несколько раз остановилась сразу после запуска. Роутер возвращает VPN в GL; если не получится, он запустит программу снова. Мимо VPN ничего не идёт.\nПередайте журнал разработчику.'),
    'rearm':('VPN could not be given back to GL and the «Own VPN» program was not running, so the router started it again (start %(reason)s of at most 3 per hour). Nothing went outside the VPN.',
        'VPN не удалось вернуть в GL, а программа «Свой VPN» не работала, поэтому роутер запустил её снова (запуск %(reason)s, не больше 3 в час). Мимо VPN ничего не шло.'),
    'flash':('The memory of the checked servers in the router is %(reason)s. VPN works as usual; after a reboot the search for a server may start anew.\nIf it repeats, check the free space on the router.',
        'Память о проверенных серверах в роутере %(reason)s. VPN работает как обычно; после перезагрузки поиск сервера может начаться заново.\nЕсли повторяется, проверьте свободное место на роутере.'),
    'gl-retaken-fail':('GL turned a part of its VPN on again (%(reason)s), and the module could not turn it off. It tries every minute.\nIf you turned VPN on in the GL pages yourself, press «Give control back to GL».',
        'GL снова включил часть своего VPN (%(reason)s), а модуль не смог её выключить. Он пробует каждую минуту.\nЕсли вы сами включили VPN на страницах GL, нажмите «Вернуть управление GL».'),
    'safety-stop':('The module stopped one of its own actions to be safe (%(reason)s). The network stays protected, nothing goes outside the VPN. Details are on the page «Stops».',
        'Модуль остановил одно своё действие ради безопасности (%(reason)s). Сеть остаётся под защитой, мимо VPN ничего не идёт. Подробности на странице «Остановки».'),
    'gl-hold-end':('The internet is open again (%(reason)s). VPN is fully back with GL.',
        'Интернет снова открыт (%(reason)s). VPN полностью возвращён GL.'),
    'enable-failed':('No server answered, neither WireGuard nor OpenVPN (if you have it). VPN stays with GL, nothing went outside the VPN.\nWhat to do: press «Enable» again later or check the servers and the VPN account.',  # a12-98 (stand -97: the enable gave up silently); a12-102: + the OpenVPN try
        'Не ответил ни один сервер, ни WireGuard, ни OpenVPN (если он есть). VPN остаётся в GL, мимо VPN ничего не выходило.\nЧто сделать: нажмите «Включить» позже или проверьте серверы и аккаунт VPN.'),
    'gl-hold-raise':('The home network has no internet until the GL VPN answers. The module starts it again every 2 minutes.\nIf it lasts, check the VPN page of GL or press «Remove the block» on the page.',  # a12-98 G-02 (VPN-OWN-370)
        'Домашняя сеть без интернета, пока не ответит VPN в GL. Модуль снова запускает его каждые 2 минуты.\nЕсли это долго, проверьте страницу VPN в GL или нажмите «Снять блокировку» на странице.'),
    'boot':('The router has started and the internet through «Own VPN» works again.',  # a12-108 tg (VPN-OWN-491)
        'Роутер загрузился, интернет через «Свой VPN» снова работает.'),
    'power-cut':('A power loss or a reboot cut a VPN switch. After the start the module %(reason)s. If this happens often, check the power of the router.',  # a12-103 flash (VPN-OWN-380)
        'Отключение питания или перезагрузка прервали переключение VPN. После загрузки модуль %(reason)s. Если так бывает часто, проверьте питание роутера.'),
    'flash-ro':('The router memory is damaged and can only be read (%(reason)s). Nothing goes outside the VPN. But settings are not saved, and «Own VPN» can be neither turned on nor turned off.\nWhat to do: install the same router firmware again keeping the settings (no factory reset). The steps are in the error database, code VPN-OWN-388.',  # a12-107 (VPN-OWN-388)
        'Память роутера повреждена и доступна только для чтения (%(reason)s). Мимо VPN ничего не идёт. Но настройки не сохраняются, а «Свой VPN» нельзя ни включить, ни выключить.\nЧто сделать: установите ту же прошивку роутера заново с сохранением настроек (сброс к заводским не нужен). Шаги есть в базе ошибок, код VPN-OWN-388.'),
    'usb-absent':('Writing logs to a USB stick is on, but no stick has worked for more than 6 hours: it is missing, full or faulty. The logs go only to the router, VPN works as usual.\nWhat to do: plug in or replace the stick, or turn off «Logs on a USB stick». This reminder comes at most once a day.',
        'Запись журналов на USB-флешку включена, но ни одна флешка не работает больше 6 часов: её нет, она заполнена или неисправна. Журналы пишутся только в роутер, VPN работает как обычно.\nЧто сделать: вставьте или замените флешку либо выключите «Журналы на USB-флешку». Напоминание приходит не чаще раза в сутки.'),
    'usb-lost':('The USB stick with the logs stopped working (%(reason)s). The logs go to the router, VPN works as usual. The module checks the stick by itself and tells you when it works again.\nWhat to do: check the stick, the USB port and the power supply of the router.',  # a12-109 (VPN-OWN-397 / VPN-OWN-494)
        'USB-флешка с журналами перестала работать (%(reason)s). Журналы пишутся в роутер, VPN работает как обычно. Модуль сам проверяет флешку и сообщит, когда она заработает.\nЧто сделать: проверьте флешку, USB-порт и блок питания роутера.'),
    "flash-wear":('The router memory is worn to %(reason)s; this is an estimate. The router works as before.\nWhat to do: keep the logs on a USB stick and prepare a spare router in time.',
        'Память роутера изношена до %(reason)s, это оценка. Роутер работает как раньше.\nЧто сделать: держите журналы на USB-флешке и заранее подготовьте запасной роутер.'),  # a12-111 wear
    "provider":('The network moved to the reserve VPN provider (%(reason)s). Nothing went outside the VPN. When the main provider works steadily again (usually 2 minutes), the network goes back by itself.',
        'Сеть перешла на резервного VPN-провайдера (%(reason)s). Мимо VPN ничего не шло. Когда основной провайдер снова заработает устойчиво (обычно 2 минуты), сеть вернётся сама.'),  # a12-111 item 31
    "provider-bridge":('The main VPN provider does not answer, so the network goes through the reserve one for a while (the bridge). The module looks for a working server of the main provider and then moves the network back by itself.',
        'Основной VPN-провайдер не отвечает, поэтому сеть временно идёт через резервного (мост). Модуль ищет рабочий сервер основного и затем сам вернёт сеть.'),  # a12-111 item 31
    "provider-return":('The network is back on the main VPN provider (%(reason)s). The reserve one is ready again.',
        'Сеть вернулась на основного VPN-провайдера (%(reason)s). Резервный снова наготове.'),  # a12-111 item 31
    "provider-flap":('The main VPN provider failed again right after the return, the network is on the reserve one again. The next return comes later, when the main one has worked twice as long.',
        'Основной VPN-провайдер снова пропал сразу после возврата, сеть опять на резервном. Следующий возврат будет позже, когда основной проработает вдвое дольше.'),  # a12-111 item 31
    "provider-dead":('Neither the main nor the reserve VPN provider answers. There is no internet for now, but nothing goes outside the VPN. The network moves to the first one that answers.\nIf it lasts, check the router internet and the VPN subscriptions.',
        'Не отвечает ни основной, ни резервный VPN-провайдер. Интернета пока нет, но мимо VPN ничего не идёт. Сеть перейдёт на первого, кто ответит.\nЕсли это долго, проверьте интернет роутера и подписки VPN.'),  # a12-111 item 31
    "ovpn-sessions":('An OpenVPN account needs more connections at once than allowed. The main VPN comes first, the other lines wait without internet.\nWhat to do: raise «Simultaneous OpenVPN sessions» of the account on the page «Servers and lines» if your plan allows it, or move a line to WireGuard.',
        'Аккаунту OpenVPN нужно больше одновременных подключений, чем разрешено. Сначала работает основной VPN, остальные линии ждут без интернета.\nЧто сделать: увеличьте у аккаунта «Одновременных сессий OpenVPN» на странице «Серверы и линии», если тариф это позволяет, или переведите линию на WireGuard.'),  # a12-111 onesession (VPN-OWN-587)
    "provider-limit":('The reserve VPN provider refuses: the account is connected on too many devices, for example on a phone. The module tries later.\nWhat to do: do not use this account on other devices.',
        'Резервный VPN-провайдер не пускает: аккаунт подключён на слишком многих устройствах, например на телефоне. Модуль попробует позже.\nЧто сделать: не используйте этот аккаунт на других устройствах.'),  # a12-111 item 31
    "provider-off":('You turned the reserve VPN provider off while the network went through it. The network is on the main provider now; if that one does not answer, there is no internet until it does.',
        'Вы выключили резервного VPN-провайдера, когда сеть шла через него. Теперь сеть на основном; если он не отвечает, интернета не будет до его ответа.'),  # a12-111 item 31
    "dns-restart":('The router DNS did not answer for about 1.5 minutes while the VPN worked, so sites could not open. The module restarted it. Nothing to do.',
        'DNS роутера не отвечал около 1,5 минуты, хотя VPN работал, поэтому сайты могли не открываться. Модуль перезапустил его. Ничего делать не нужно.'),  # a12-111 rc4 DNS watchdog (VPN-OWN-694)
    "dns-no-help":('The router DNS still does not answer after the restart, sites may not open.\nWhat to do: reboot the router.',
        'DNS роутера не отвечает и после перезапуска, сайты могут не открываться.\nЧто сделать: перезагрузите роутер.'),  # a12-111 rc4 DNS watchdog (VPN-OWN-695)
    "dns-paused":('The router DNS does not answer even after 3 restarts in an hour, sites may not open. There are no more restarts this hour.\nWhat to do: reboot the router. If it repeats, turn off «DNS watchdog» in the settings and write to support.',
        'DNS роутера не отвечает и после 3 перезапусков за час, сайты могут не открываться. В этот час перезапусков больше не будет.\nЧто сделать: перезагрузите роутер. Если повторяется, выключите «DNS-сторож» в настройках и напишите в поддержку.'),  # a12-111 rc4 DNS watchdog (VPN-OWN-696)
    "autopool":('The module refreshed its extra NordVPN servers for the cities you use. They are used after your own servers. Nothing to do.',
        'Модуль обновил дополнительные серверы NordVPN для городов, которыми вы пользуетесь. Они используются после ваших серверов. Ничего делать не нужно.'),  # a12-111 nordpool (VPN-OWN-684)
    "provider-hold":('The setting «Hold the country» is on, and the reserve VPN provider has no server in the chosen country. The network waits for a server of this country.',
        'Включена настройка «Держать страну», а у резервного VPN-провайдера нет сервера в этой стране. Сеть ждёт сервер этой страны.'),  # a12-111 item 31
    "flash-bad":('The router memory has more bad blocks, spare ones are used instead. The router works as before. If it repeats, keep the logs on a USB stick and prepare a spare router.',
        'В памяти роутера стало больше испорченных участков, вместо них работают запасные. Роутер работает как раньше. Если повторяется, держите журналы на USB-флешке и подготовьте запасной роутер.'),  # a12-111 wear
    'usb-back':('The USB stick works again, the logs are written to it.',  # a12-109 (VPN-OWN-492)
        'USB-флешка снова работает, журналы пишутся на неё.'),
    'usb-unknown':('An unknown USB stick was plugged into the router. Nothing is written to it until you choose «Use this stick» or «Do not use» on the page «Settings». The logs go to the router, VPN works as usual.',  # 30.11 a12-110 (VPN-OWN-413)
        'В роутер вставлена незнакомая USB-флешка. На неё ничего не пишется, пока вы не выберете на странице «Настройки» «Использовать эту флешку» или «Не использовать». Журналы пишутся в роутер, VPN работает как обычно.'),
    'quality':('The tunnel %(reason)s works, but the connection is poor: many losses or a long delay. The module changes the server only if «Change the server on bad quality» is on in the settings.',
        'Туннель %(reason)s работает, но связь плохая: много потерь или большая задержка. Модуль сменит сервер, только если в настройках включено «Менять сервер при плохом качестве».'),  # a12-110
    'slow':('The tunnel %(reason)s answers, but almost no data passes through it. The module moves it to the next server if there is one.',
        'Туннель %(reason)s отвечает, но данные через него почти не идут. Модуль переводит его на следующий сервер, если он есть.'),  # a12-110; critic -110 M-3: no promise beyond the golden rule
    'slow-held':('The tunnel %(reason)s answers, but almost no data passes through it. The server was not changed: there were enough such changes in the last hour. The next check decides again.',
        'Туннель %(reason)s отвечает, но данные через него почти не идут. Сервер не сменён: за последний час таких смен уже было достаточно. Следующая проверка решит заново.'),  # critic -110 M-3: the signal was held (signal=held)
    'alert-sum':('In the last hour %(reason)s notifications were gathered here so as not to flood you with messages. The log holds every event. Codes and how often they came:',
        'За последний час %(reason)s уведомлений собраны здесь, чтобы не засыпать вас сообщениями. В журнале есть каждое событие. Коды и сколько раз они были:'),  # a12-110: + quality, slow, alert-sum  # a12-107 usb (matrix M-001, VPN-OWN-409)
    "usb-ask":('A new or another USB stick was plugged into the router: %(stick)s. Nothing is written to it until you decide.\nUse it? REPLY to THIS message (Reply): the PIN of the stick (4 digits) means yes, «no» means no. The answer is taken for an hour, a message with a PIN is deleted from the chat. You can also decide on the page «Settings › USB stick».',
        'В роутер вставлена новая или другая USB-флешка: %(stick)s. На неё ничего не пишется, пока вы не решите.\nИспользовать её? ОТВЕТЬТЕ на ЭТО сообщение (Ответить): PIN-код флешки (4 цифры) означает «да», слово «нет» означает «нет». Ответ принимается в течение часа, сообщение с PIN-кодом удаляется из чата. Решить можно и на странице «Настройки › Флешка».'),  # a12-111 stick
    "usb-answer":("Your answer about the USB stick: %(reason)s.",
        "Ваш ответ о USB-флешке: %(reason)s."),  # a12-111 stick
    "pin-reset":("The one-time code to reset the stick PIN: %(code)s. Type it on the page «Settings › USB stick» together with the new PIN within 15 minutes; it works once. If you did not ask for it, ignore this message: the PIN stays as it is.",
        "Одноразовый код сброса PIN-кода флешки: %(code)s. Введите его на странице «Настройки › Флешка» вместе с новым PIN-кодом в течение 15 минут; код действует один раз. Если вы его не запрашивали - не обращайте внимания: PIN-код не изменится."),  # a12-111 stick
    "pin-set":("The stick PIN on the router was %(reason)s. If it was not you, set a new PIN on the page «Settings › USB stick» and check who has access to the router page.",
        "PIN-код флешки на роутере %(reason)s. Если это были не вы - задайте новый PIN-код на странице «Настройки › Флешка» и проверьте, у кого есть доступ к странице роутера."),  # a12-111 stick
    "pin-locked":("Too many wrong stick PINs (%(reason)s): the stick actions are paused for 15 minutes, every next pause twice as long, up to 6 hours. VPN works as usual. If it was not you, check who has access to the router page.",
        "Слишком много неверных PIN-кодов флешки (%(reason)s): действия с флешкой на паузе 15 минут, каждая следующая пауза вдвое дольше, до 6 часов. VPN работает как обычно. Если это были не вы - проверьте, у кого есть доступ к странице роутера."),  # a12-111 stick
    "usb-swapped":('The USB stick was swapped while the router was running. Nothing is written to the new one until you decide; the logs go to the router, VPN is not affected.',
        'USB-флешку заменили во время работы роутера. На новую ничего не пишется, пока вы не решите; журналы пишутся в роутер, VPN не затронут.'),  # a12-111 stick
    "trust-mode":('How the router treats USB sticks now: %(reason)s.',
        'Как роутер теперь принимает флешки: %(reason)s.'),  # a12-111 stick
    "tg-foreign":('Somebody else wrote to your bot. The message was not carried out: only your own chat can give commands.',
        'Вашему боту написал кто-то чужой. Сообщение не выполнено: команды принимаются только из вашего чата.'),  # a12-111 stick
    "usb-trust-auto":('A USB stick that this router already knows was plugged in again, it is used.',
        'Снова вставлена USB-флешка, которую этот роутер уже знает, она используется.'),  # a12-111 stick
    'update':('A new version of HomenS.AI Auto VPN is available: %(version)s (channel: %(reason)s). Nothing is installed by itself. Press «Update to …» in the news line of the page to see the changes and confirm.',  # a12-110 news (VPN-OWN-497; version = the item's ver)
        'Доступна новая версия HomenS.AI Auto VPN: %(version)s (канал: %(reason)s). Сама она не установится. Нажмите на странице в строке новостей «Обновить до …», чтобы посмотреть изменения и подтвердить.')}  # a12-107 usb (matrix M-001, VPN-OWN-409)
# a12-111 rc2 (owner 01.12.2026 «ТОЛЬКО когда исчезает интернет»): the internet-loss notice of the module. The real text is built by
# tg_own.netloss_lines (ownvpn_netloss_text); this short text is only the fallback when that cannot be built. Lua twin: the same entry.
OWNVPN_TEXT['net-loss']=('The internet was lost and came back. The details of this loss could not be read now; they are in the log on the page and on the stick.',
                         'Интернет пропадал и вернулся. Подробности сейчас не прочитать, они есть в журнале на странице и на флешке.')
# a12-111 rc2: the setting homensai_vpn.main.telegram_what: 'all' (no option: every notice as before + the net-loss ones) | 'loss' (only the
# net-loss notices; the periodic reports and every other notice stay silent - they are in the journal / on the page / on the stick, and their
# ledgers advance so they are never sent later in a burst). The kinds below are ALWAYS sent in 'loss' mode: the answers to what the owner did
# himself - the PIN reset code (VPN-OWN-627), the stick question (VPN-OWN-621), the answer to his reply, the confirmations of his own PIN /
# trust-mode actions - and the two security alarms about the access (too many wrong PINs, a foreign chat wrote to the bot).
TELEGRAM_WHAT=('all','normal','reliability','errors','loss')
OWNVPN_LOSS_KINDS=frozenset(('net-loss','pin-reset','usb-ask','usb-answer','pin-set','pin-locked','trust-mode','tg-foreign'))
# a12-112 (owner 02.12.2026 13:35 «Нужно добавить несколько вариантов, что человек может выбрать, чтобы ему приходило в Telegram … штук 5»):
# telegram_what has FIVE levels. a12-113 (review 112 A LOW-2): the DEFAULT of a new install is 'reliability' = «Надёжность (кратко)»
# (etc/config/homensai_vpn); a router without the option (an update) keeps 'all' = «Подробно» (nothing changes silently there).
#   loss        «Только пропажи интернета» - one message per loss (the rc2 option, unchanged);
#   errors      «Только ошибки» - what needs the owner's action or means the protection failed (no loss messages, no reports);
#   reliability «Надёжность (кратко)» - losses + errors + the power cuts / boots / automatic returns + the daily, weekly and monthly
#               summaries (the reports «every N minutes» stay silent);
#   normal      «Обычный» - reliability + the provider / protocol switches and returns, the DNS restarts, the mode changes, all reports;
#   all         «Подробно» - everything, also each quality / speed signal of a tunnel, the country waits, the server pool changes.
# Each notice kind of the module has exactly ONE class (TG_KIND_CLASS; an unknown kind = 'detail', sent only in 'all'), each notice of deliver
# too (TG_NOTICE_CLASS); a level = the set of the classes it sends (TG_LEVELS). The owner's own interactive kinds ('always') go in every level.
# A passed-over notice advances its ledger (never told later in a burst) and stays in the journal / on the page / on the stick.
# Every sent message keeps its code + numeric code + plain decoding. Lua twin: telegram.TG_KIND_CLASS / TG_NOTICE_CLASS / TG_LEVELS / tg_class.
TG_KIND_CLASS={
    'pin-reset':'always','usb-ask':'always','usb-answer':'always','pin-set':'always','pin-locked':'always','trust-mode':'always','tg-foreign':'always',
    'net-loss':'loss',
    'all-dead':'error','return-failed':'error','crash-loop':'error','enable-failed':'error','flash':'error','flash-ro':'error',
    'fw-incompatible':'error','needs-owner':'error','gl-retaken-fail':'error','account-suspect':'error','safety-stop':'error',
    'dns-no-help':'error','dns-paused':'error','provider-dead':'error','provider-limit':'error','ovpn-sessions':'error',
    'flash-wear':'error','flash-bad':'error','usb-lost':'error','usb-absent':'error',
    'all-dead-end':'rel','power-cut':'rel','boot':'rel','auto-return':'rel',
    'enabled':'normal','gl-returned':'normal','gl-hold':'normal','gl-hold-end':'normal','gl-hold-raise':'normal',
    'provider':'normal','provider-bridge':'normal','provider-return':'normal','provider-flap':'normal','provider-off':'normal',
    'provider-hold':'normal','dns-restart':'normal','update':'normal','usb-back':'normal','usb-unknown':'normal','usb-swapped':'normal',
    'usb-trust-auto':'normal','fw-changed':'normal','fw-upgrade':'normal','rearm':'normal','alert-sum':'normal','hold-left':'normal',
    'hold-back':'normal',
    'quality':'detail','slow':'detail','slow-held':'detail','hold-wait':'detail','autopool':'detail'}
TG_NOTICE_CLASS={'vendor_notice':'error','writer_notice':'error','boot_notice':'error','boot_carry_notice':'rel','lane_audit_notice':'normal',
                 'wg_endpoint_notice':'normal','lane_country_notice':'normal','dead_server_notice':'error','account_notice':'error',
                 'ext_notice':'error','boot_online_notice':'rel','outside_notice':'normal'}
TG_LEVELS={'loss':frozenset(('always','loss')),'errors':frozenset(('always','error')),
           'reliability':frozenset(('always','loss','error','rel')),'normal':frozenset(('always','loss','error','rel','normal')),
           'all':frozenset(('always','loss','error','rel','normal','detail'))}
# a12-112: which periodic reports a level keeps silent: loss / errors - all of them; reliability - the reports «every N minutes» (the daily,
# weekly and monthly summaries are sent); normal / all - none (the owner's schedule as before)
TG_REPORT_QUIET={'loss':lambda job:True,'errors':lambda job:True,'reliability':lambda job:job.get('kind')=='interval',
                 'normal':lambda job:False,'all':lambda job:False}


def tg_class(kind,reason=None):
    """a12-112: the class of a module notice kind (a failed firmware upgrade preparation is an error, a prepared one is normal).
    Lua twin: telegram.tg_class."""
    if kind=='fw-upgrade':return 'error' if isinstance(reason,str) and reason.startswith('failed') else 'normal'
    return TG_KIND_CLASS.get(kind,'detail')


TG_CLASS_ORDER=('always','loss','error','rel','normal','detail')


def tg_item_class(item):
    """a12-112: the class of a queued module notice; the summary of old important notices (kind 'summary') takes the most important class
    of the notices it folds. Lua twin: telegram.tg_item_class."""
    if not isinstance(item,dict):return 'detail'
    if item.get('kind')=='summary':
        got=[tg_item_class(x) for x in item.get('items') or () if isinstance(x,dict) and x.get('kind')!='summary']
        return min(got,key=TG_CLASS_ORDER.index) if got else 'detail'
    return tg_class(item.get('kind'),item.get('reason'))


def tg_sends(config,cls):
    """a12-112: True when the owner's level (telegram_what) sends a notice of this class. Lua twin: telegram.tg_sends."""
    return cls in TG_LEVELS[telegram_what(config)]
# a12-97 E-25 (review ERRDB-96): the reason keys of the module become plain words in both languages, never the raw key: the return
# reasons (OWNVPN_WHY, else OWNVPN_WHY_ELSE), the other kinds' values (OWNVPN_WORDS «kind:value», else OWNVPN_ELSE[kind]), the held
# country «<country>-<line>» -> OWNVPN_HOLD (a missing country or line = OWNVPN_ELSE["hold"]). Lua twin: the same tables.
OWNVPN_WHY={'fw-upgrade':('the router firmware upgrade','обновление прошивки роутера'),
            'owner':("the owner's command «Give control back to GL»",'команда владельца «Вернуть управление GL»'),
            'setting-off':('the «Own VPN» setting was turned off','настройка «Свой VPN» выключена'),
            'watchdog':('«Own VPN» stopped answering','«Свой VPN» перестал отвечать'),
            'watchdog-crashloop':('the program stopped right after its start several times','программа несколько раз остановилась сразу после запуска'),
            'watchdog-enabling':('turning «Own VPN» on was interrupted','включение «Своего VPN» прервалось'),
            'watchdog-restoring':('the return to GL was interrupted','возврат к GL прервался'),
            'watchdog-unknown':('the state of «Own VPN» could not be read','не удалось прочитать состояние «Своего VPN»'),
            'boot-enabling':('a reboot interrupted turning «Own VPN» on','перезагрузка прервала включение «Своего VPN»'),
            'boot-restoring':('a reboot interrupted the return to GL','перезагрузка прервала возврат к GL'),
            'boot-unknown':('the state of «Own VPN» could not be read after a reboot','после перезагрузки не удалось прочитать состояние «Своего VPN»'),
            'all-dead-setting':('no server answered, and your setting hands VPN to GL then','не отвечал ни один сервер, а ваша настройка велит тогда отдать VPN в GL'),
            'boot-gate':('at the start the router did not pass the check for «Own VPN»','при загрузке роутер не прошёл проверку для «Своего VPN»'),
            'tick-gate':('the router did not pass the check for «Own VPN»','роутер не прошёл проверку для «Своего VPN»'),
            'boot-no-model':('the tunnel settings could not be read at the start','при загрузке не удалось прочитать настройки туннелей'),
            'tick-no-model':('the tunnel settings could not be read','не удалось прочитать настройки туннелей'),
            'enable-daemon-dead':('the program did not start when «Own VPN» was turned on','программа не запустилась при включении «Своего VPN»'),
            'enable-gl-off-failed':('the GL VPN could not be turned off','не удалось выключить VPN в GL')}
OWNVPN_WHY_ELSE=('a failure of the module','сбой модуля')
OWNVPN_WORDS={"provider:walk":('no server of the main provider answered','у основного не ответил ни один сервер'),"provider:test":('both providers did not answer, the reserve one was the first to answer','не отвечали оба провайдера, резервный ответил первым'),"provider:from-bridge":('the main provider did not answer even after a full check','основной не ответил и после полной проверки'),"provider:owner":("your choice","ваш выбор"),"provider:flap":('the main provider failed right after the return','основной пропал сразу после возврата'),"provider-return:steady":("its server answered steadily","его сервер стабильно отвечал"),"provider-return:bridge":('a working server of it was found','нашёлся его рабочий сервер'),"provider-return:reserve-dead":("the reserve stopped answering and the main one already answered","резерв перестал отвечать, а основной уже отвечал"),"provider-return:dark":("the main one answered first","основной ответил первым"),"provider-return:owner":("your choice","ваш выбор"),"provider-return:hold":("«hold the country» was switched on","включено «Держать страну»"),'fw-incompatible:board':('the router board is not in the list','платы роутера нет в списке'),
              'fw-incompatible:firmware':('this GL firmware version is not in the list','этой версии прошивки GL нет в списке'),
              'fw-incompatible:vpn-client':('GL changed its VPN script in this firmware','в этой прошивке GL изменил свой сценарий VPN'),
              'fw-incompatible:tools':('the firmware lacks parts needed for VPN','в прошивке нет нужных частей для VPN'),
              'fw-incompatible:unread':('a firmware fact could not be read','не удалось прочитать данные прошивки'),
              'fw-upgrade:module':('«Own VPN» gave control back to GL','«Свой VPN» вернул управление GL'),
              'fw-upgrade:hold':('«Own VPN» gave control back to GL, the internet was closed until the GL VPN answered','«Свой VPN» вернул управление GL, интернет был закрыт до ответа VPN в GL'),
              'fw-upgrade:shell':('the VPN settings of GL were restored from the saved copy','настройки VPN в GL восстановлены из сохранённой копии'),
              'fw-upgrade:off':('«Own VPN» was off, GL ran VPN as before','«Свой VPN» был выключен, VPN вёл GL как раньше'),
              'fw-upgrade:failed-timeout':('control could not be given back to GL in time; at the start the GL settings came back from the copy, or the internet stayed closed','управление не успели вернуть GL; при загрузке настройки GL вернулись из копии или интернет остался закрыт'),
              'fw-upgrade:failed-failed':('control could not be given back to GL; at the start the GL settings came back from the copy, or the internet stayed closed','управление не удалось вернуть GL; при загрузке настройки GL вернулись из копии или интернет остался закрыт'),
              'flash:damaged':('damaged','повреждена'),
              'flash:write-failed':('not saved','не сохранилась'),
              'gl-hold-end:confirmed':('the GL VPN answered','VPN в GL ответил'),
              'gl-hold-end:released':('you removed the block without waiting for the GL VPN','вы сняли блокировку, не дождавшись VPN в GL'),
              'gl-retaken-fail:hotplug':('the GL VPN switching script','скрипт переключения VPN GL'),
              'gl-retaken-fail:links':('the GL VPN client autostart','автозапуск VPN-клиента GL'),
              'gl-retaken-fail:auto':('the autostart of a GL client','автозапуск клиента GL'),
              'gl-retaken-fail:clients':('a GL client that came up','поднятый клиент GL'),
              'gl-retaken-fail:rules':('the GL VPN rules','правила VPN GL'),
              'gl-retaken-fail:rtp':('the GL routing rules','правила маршрутизации GL'),
              'gl-retaken-fail:marker':('the GL VPN start mark','отметка запуска VPN в GL'),
              'gl-retaken-fail:hooks':('the GL VPN firewall hooks','перехваты VPN GL в сетевом экране'),
              'gl-retaken-fail:fwrule':('a GL VPN firewall rule','правило сетевого экрана VPN GL'),
              'gl-retaken-fail:cron':('a GL scheduled job','задание GL по расписанию'),
              'gl-retaken-fail:services':('a GL VPN service','служба VPN GL'),
              'gl-retaken-fail:leftovers':('DNS leftovers of a GL client','остатки DNS клиента GL'),
              'safety-stop:no-leak':('no traffic around the VPN','нет трафика мимо VPN'),
              'safety-stop:restore-rollback':('GL did not confirm the return, so it was undone','GL не подтвердил возврат, поэтому он отменён'),
              'safety-stop:gate-confirm':('the check of the router and its firmware','проверка роутера и прошивки'),
              'power-cut:return-gl':('gave control of VPN back to GL','вернул управление VPN в GL'),
              'power-cut:continue':('started «Own VPN» again and goes on from the same place','снова запустил «Свой VPN» и продолжает с того же места'),
              'power-cut:none':('found «Own VPN» off, GL works as before','нашёл «Свой VPN» выключенным, GL работает как раньше'),
              'power-cut:unknown':('could not read the state and keeps the internet closed','не смог прочитать состояние и держит интернет закрытым'),
              'power-cut:later':('noticed this only later','заметил это не сразу'),  # a12-103 flash: + power-cut
              'flash-ro:mount':('found by a check','обнаружено проверкой'),
              'flash-ro:marker':('found by another part of the module','обнаружено другой частью модуля'),
              'flash-ro:write':('a file could not be written','не удалось записать файл'),
              'flash-ro:rename':('a file could not be replaced','не удалось заменить файл'),
              'flash-ro:remove':('a file could not be deleted','не удалось удалить файл'),
              'flash-ro:tick':('found while working','обнаружено во время работы'),
              'flash-ro:boot':('found at the start','обнаружено при запуске'),  # a12-107
              'usb-lost:gone':('the stick left the system: pulled out, a loose contact or not enough power','флешка пропала из системы: вынута, отошёл контакт или не хватило питания'),
              'usb-lost:offline':('the router disconnected the stick','роутер отключил флешку'),
              'usb-lost:io':('a test write or read failed','проверочная запись или чтение не удались'),
              'usb-lost:look':('the stick refused the write test','флешка не прошла проверку записи'),
              'usb-lost:write':('a write of the logs failed','запись журналов не прошла'),
              'update:stable':('stable','стабильный'),'update:alpha':('alpha, the test versions','альфа, тестовые версии'),  # a12-110 news  # a12-109
              "usb-answer:accept":("the PIN is right - the stick is used now","PIN-код верный - флешка используется"),
              "usb-answer:refuse":("the stick is not used until it is removed","флешка не используется, пока её не вынут"),
              "usb-answer:wrong":("the PIN is wrong - nothing changed, you may answer again","PIN-код неверный - ничего не изменено, можно ответить ещё раз"),
              "usb-answer:stale":("no stick waits for this answer any more - nothing changed","этого ответа уже не ждёт ни одна флешка - ничего не изменено"),
              "usb-answer:locked":("too many wrong PINs - the stick actions are paused, try later","слишком много неверных PIN-кодов - действия с флешкой на паузе, попробуйте позже"),
              "usb-answer:busy":("the router was checking another PIN at that moment - your answer was not counted, answer again","роутер в этот момент проверял другой PIN-код - ваш ответ не засчитан, ответьте ещё раз"),  # security review 111 M-1
              "usb-answer:unbound":("your message was not a reply to the open question of the bot - nothing changed; reply (Reply) to the question message itself; a message with a PIN is deleted anyway","ваше сообщение не было ответом на открытый вопрос бота - ничего не изменено; ответьте (Ответить) именно на сообщение с вопросом; сообщение с PIN-кодом всё равно удалено"),  # security review 111 L-1
              "pin-set:set":("set","задан"),
              "pin-set:change":("changed","изменён"),
              "pin-set:reset":("set again with the reset code","задан заново по коду сброса"),
              "pin-set:clear":("removed","снят"),
              "pin-locked:page":("on the router page","на странице роутера"),
              "pin-locked:telegram":("in Telegram","в Telegram"),
              "trust-mode:a":("A - a stick with the mark of this router is taken by itself, the others wait for you","A - флешка с меткой этого роутера принимается сама, остальные ждут вашего решения"),
              "trust-mode:c":("C - every new or other stick waits for your decision","C - каждая новая или другая флешка ждёт вашего решения"),
              "flash-wear:70":("70 % (a warning)","70 % (предупреждение)"),
              "flash-wear:90":("90 % (critical)","90 % (критично)")}  # a12-111 wear
OWNVPN_ELSE={"ovpn-sessions":("more lines carry over OpenVPN than the account may hold","линий через OpenVPN больше, чем может держать аккаунт"),"provider":("the main provider did not answer","основной провайдер не отвечал"),"provider-return":("it answers again","он снова отвечает"),"provider-hold":("the held country","удерживаемая страна"),'fw-incompatible':('not in the list','нет в списке'),
             'quality':('one of the tunnels', 'один из туннелей'),'slow':('one of the tunnels', 'один из туннелей'),'slow-held':('one of the tunnels', 'один из туннелей'),'alert-sum':('several', 'несколько'),  # a12-110
             'fw-upgrade':('handled by the module','обработано модулем'),
             'flash':('damaged or not written','повреждена или не записана'),
             'gl-hold-end':('the block ended','блокировка закончена'),
             'gl-retaken-fail':('a part of the GL VPN','часть VPN GL'),
             'safety-stop':('a safety rule','правило безопасности'),
             'rearm':('another','очередной'),
             'hold':('one of the lines','одна из линий'),
             'power-cut':('handled it','обработал его'),  # a12-103 flash
             'flash-ro':('found by the module','обнаружено модулем'),
             'usb-lost':('the stick is gone or refuses writes','флешка пропала или не принимает запись'),
             "usb-answer":("taken","принят"),
             "pin-set":("changed","изменён"),
             "pin-locked":("somewhere","где-то"),
             "trust-mode":("changed","изменён"),
             'update':('unknown','неизвестен'),  # a12-107; a12-109; a12-110 news
             'flash-wear':("the warning level","уровня предупреждения")}  # a12-111 wear
OWNVPN_HOLD=('country %(country)s, line %(line)s','страна %(country)s, линия %(line)s')
OWNVPN_RESET_TTL=900  # a12-111: a pin-reset item older than its code (15 min) is never sent
# a12-97 T4: the important kinds older than OWNVPN_MAX_AGE are no longer dropped - they go as ONE summary message (the ledger then
# stands on the newest of them); the others (enabled, gl-returned, hold-back, all-dead-end, gl-hold-end) are dropped as before
OWNVPN_IMPORTANT=frozenset(('auto-return','account-suspect','needs-owner','gl-hold','hold-wait','hold-left','all-dead','return-failed',
                           'crash-loop','rearm','flash','gl-retaken-fail','safety-stop','enable-failed','power-cut','flash-ro','usb-absent','fw-incompatible','fw-upgrade','boot','usb-lost','flash-wear','flash-bad','provider','provider-flap','provider-dead','provider-limit'))  # a12-103 flash: + power-cut; a12-107: + flash-ro, usb-absent; a12-108: + fw-incompatible, fw-upgrade, boot
OWNVPN_SUMMARY=('Summary of %d important «Own VPN» events older than 6 hours (Telegram could not send them earlier: it goes only through the VPN):',
                'Сводка: %d важных событий «Свой VPN» старше 6 часов (Telegram не мог отправить их раньше: он идёт только через VPN):')


def _ownvpn_told(state):
    told=state.get('ownvpn_told')
    found=re.fullmatch(r'([0-9]{1,12}):([0-9]{1,10})',told) if isinstance(told,str) else None
    return (int(found.group(1)),int(found.group(2))) if found else (-1,-1)


def ownvpn_pending(state,now,path=None):
    """Own VPN module (stage Б part 5): the oldest notice of its RAM ring <ram>/notices.json that is newer than
    state.ownvpn_told ('<t>:<n>') and not older than OWNVPN_MAX_AGE -> item or None. Read-only; the module writes the ring
    (at most one notice per kind per hour), this side never writes it. Lua twin: telegram.ownvpn_pending."""
    try:
        with open(path or OWNVPN_NOTICES,'rb') as f:data=json.loads(f.read().decode('utf-8'))
    except (OSError,ValueError):return None
    items=data.get('items') if isinstance(data,dict) else None
    told=_ownvpn_told(state)
    old=[]
    def summary():return {'kind':'summary','t':old[-1]['t'],'n':old[-1]['n'],'key':old[-1]['key'],'items':old}
    for item in items if isinstance(items,list) else []:
        if not isinstance(item,dict) or item.get('kind') not in OWNVPN_TEXT:continue
        t,n,key=item.get('t'),item.get('n'),item.get('key')
        if any(isinstance(x,bool) or not isinstance(x,int) for x in (t,n)) or not 0<=t<1e12 or not 0<n<1e10:continue
        if not isinstance(key,str) or not re.fullmatch(r'OWN-[A-Z0-9-]{1,60}',key):continue
        if (t,n)<=told or t>now+300:continue
        if item['kind']=='pin-reset' and now-t>OWNVPN_RESET_TTL:continue  # a12-111: an expired reset code is never sent
        if now-t>OWNVPN_MAX_AGE and item['kind']!='net-loss':  # a12-111 rc2: a loss is queued only after the recovery - never dropped for its age
            if item['kind'] in OWNVPN_IMPORTANT:old.append(item)  # a12-97 T4: told later as one summary
            continue
        return summary() if old else item  # the old important ones first, as one message
    return summary() if old else None


_OWNVPN_RETURN=frozenset(('auto-return','gl-hold','needs-owner','return-failed'))
_OWNVPN_HOLDS=frozenset(('hold-wait','hold-left','hold-back'))


def ownvpn_ver(item):
    """a12-110 news: the version an update notice names (item 'ver'), '?' when missing or not a plain version. Lua twin: ownvpn_ver."""
    v=item.get('ver') if isinstance(item,dict) else None
    return v if isinstance(v,str) and re.fullmatch(r'[0-9A-Za-z.-]{1,40}',v) else '?'


def ownvpn_stick(item):
    """a12-111: which stick a question names (item 'stick': plain characters only), '?' when missing. Lua twin: ownvpn_stick."""
    v=item.get('stick') if isinstance(item,dict) else None
    return v if isinstance(v,str) and re.fullmatch(r'[A-Za-z0-9 ._-]{1,60}',v) else '?'


def ownvpn_rc(item):
    """a12-111: the one-time PIN reset code of a pin-reset item (XXXX-XXXX), '?' when missing. Lua twin: ownvpn_rc."""
    v=item.get('rc') if isinstance(item,dict) else None
    return v if isinstance(v,str) and re.fullmatch(r'[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}',v) else '?'


def _ownvpn_fill(item,l):
    return {'reason':ownvpn_words(item['kind'],item.get('reason'),l),'version':ownvpn_ver(item),'stick':ownvpn_stick(item),'code':ownvpn_rc(item)}


def ownvpn_words(kind,reason,lang):
    """a12-97 E-25: the plain words of a notice reason in the message language ('' = the kind names no reason). Lua twin: ownvpn_words."""
    i=0 if lang=='en' else 1
    r=reason if isinstance(reason,str) and re.fullmatch(r'[a-z0-9-]{1,40}',reason) else ''
    if kind in _OWNVPN_RETURN:return (OWNVPN_WHY.get(r) or OWNVPN_WHY_ELSE)[i]
    if kind in _OWNVPN_HOLDS:
        found=re.fullmatch(r'([a-z]{2})-([a-z0-9][a-z0-9-]{0,30})',r)
        if found and found.group(1) not in ('no','ni') and found.group(2) not in ('none','nil'):
            return OWNVPN_HOLD[i]%{'country':found.group(1).upper(),'line':found.group(2)}
        return OWNVPN_ELSE['hold'][i]
    if kind=='rearm':return r if re.fullmatch(r'[1-9]',r) else OWNVPN_ELSE['rearm'][i]
    if kind in ('quality','slow','slow-held'):return r or OWNVPN_ELSE[kind][i]  # a12-110: the tunnel
    if kind=='alert-sum':return r if re.fullmatch(r'[1-9][0-9]{0,5}',r) else OWNVPN_ELSE[kind][i]  # a12-110: the folded count
    if kind+':'+r in OWNVPN_WORDS:return OWNVPN_WORDS[kind+':'+r][i]
    return OWNVPN_ELSE[kind][i] if kind in OWNVPN_ELSE else ''


# a12-100: a notice the module told while the stand's test marker existed (item test: true) starts with this mark. Lua twin: OWNVPN_TEST.
OWNVPN_TEST=('[test] ','[тест] ')


def _ownvpn_test(x,l):
    return OWNVPN_TEST[0 if l=='en' else 1] if isinstance(x,dict) and x.get('test') is True else ''


def _ownvpn_line(key,l):
    try:
        import errdb
        return errdb.code_line(key,l)
    except Exception:return key


def ownvpn_held(item):
    """a12-110: the folded codes of a summary item [[key, count]] (valid rows only, at most 32). Lua twin: telegram.ownvpn_held."""
    held=item.get('held') if isinstance(item,dict) else None
    return [[x[0],x[1]] for x in held if isinstance(x,list) and len(x)==2 and isinstance(x[0],str) and re.fullmatch(r'OWN-[A-Z0-9-]{1,60}',x[0])
            and isinstance(x[1],int) and not isinstance(x[1],bool) and 0<x[1]<1e9][:32] if isinstance(held,list) else []


def ownvpn_text(item,lang):
    """code line (VPN-OWN-NNN (005-015-NNN) OWN-KEY — title, errdb.code_line) + the event text; lang ru / en, else EN + RU.
    a12-97 T4: a summary item = the header + one line per old event (local time, code line, reason)."""
    def block(l):
        if item['kind']=='summary':
            lines=[OWNVPN_SUMMARY[0 if l=='en' else 1]%len(item['items'])]
            for x in item['items']:
                why=ownvpn_words(x['kind'],x.get('reason'),l)
                lines.append('%s %s%s%s'%(datetime.fromtimestamp(x['t']).strftime('%d.%m %H:%M'),_ownvpn_test(x,l),_ownvpn_line(x['key'],l),' (%s)'%why if why else ''))
            return '\n'.join(lines)
        text='%s%s\n%s'%(_ownvpn_test(item,l),_ownvpn_line(item['key'],l),OWNVPN_TEXT[item['kind']][0 if l=='en' else 1]%_ownvpn_fill(item,l))
        if item['kind']=='alert-sum':  # a12-110: one line per folded code: code + numeric code + title, the count
            for x in ownvpn_held(item):text+='\n%s ×%d'%(_ownvpn_line(x[0],l),x[1])
        return text
    if lang in ('ru','en'):return block(lang)
    return block('en')+'\n\n'+block('ru')


def telegram_what(config):
    """a12-111 rc2: 'loss' = only the internet-loss notices (and the owner's own interactive ones, OWNVPN_LOSS_KINDS); a12-112: one of the five
    levels of TELEGRAM_WHAT; anything else (missing, damaged, another case) = 'all'. Lua twin: telegram.telegram_what."""
    v=config.get('telegram_what') if isinstance(config,dict) else None
    return v if isinstance(v,str) and v in TELEGRAM_WHAT else 'all'


def _read_small(path):
    try:
        with open(path,'rb') as handle:return handle.read(1048577).decode('utf-8','replace')
    except OSError:return None


def own_context(now,facts=None,runtime=None,read=None):
    """a12-108 tg: the facts tg_own needs - the wall clock, /proc/uptime, the kernel boot id, the local offset, the boot cause (boot_cause:
    power-cut / reboot / crash) and the internet through the VPN of the mode line. Lua twin: telegram.own_context."""
    read=read or _read_small
    try:up=float((read('/proc/uptime') or '').split()[0])
    except (ValueError,IndexError):up=None
    boot=(read('/proc/sys/kernel/random/boot_id') or '').strip() or None
    try:tz=int(time.localtime(int(now)).tm_gmtoff)
    except (OverflowError,ValueError,AttributeError):tz=0
    try:
        import boot_cause
        from agent import RUNTIME
        kind=boot_cause.read_kind(runtime or RUNTIME)
    except Exception:kind=None  # noqa: BLE001
    return {'now':now,'up':up,'boot':boot,'tz':tz,'kind':kind,'internet':facts.get('internet') if isinstance(facts,dict) else None}


def ownvpn_timeline_text(item,lang,d,layout,facts=None,read=None):
    """a12-108 tg: a power-cut / boot notice (and a return notice told during the boot) in the owner's layout (tg_own): every channel - when,
    which, how fast after the power-on; the codes; the rest; the mode line last. The event's own explanation follows for a return notice,
    the boot's action for a power cut. Lua twin: telegram.ownvpn_timeline_text."""
    import tg_own,tg_mode
    read=read or _read_small
    def block(l):
        extra=[]
        if item['kind']=='power-cut':
            extra.append(('Загрузка: ' if l=='ru' else 'The boot: ')+ownvpn_words('power-cut',item.get('reason'),l))
        elif item['kind']!='boot':
            extra.append(OWNVPN_TEXT[item['kind']][0 if l=='en' else 1]%_ownvpn_fill(item,l))
        lines=tg_own.notice_lines(read,d,l,layout,_ownvpn_line,item['key'],extra)
        if lines:lines[0]=_ownvpn_test(item,l)+lines[0]
        return '\n'.join(lines+[tg_mode.mode_line(facts,l)])
    if lang in ('ru','en'):return block(lang)
    return block('en')+'\n\n'+block('ru')


def ownvpn_netloss_text(item,lang,d,read=None):
    """a12-111 rc2: the `net-loss` notice: the code line of its key, then tg_own.netloss_lines (the counters, the time, the duration, the cause,
    the steps, the final channel, the short drops; a fold = one block per episode). The mode line is added by send_message (mode_framed), like
    for every notice. Lua twin: telegram.ownvpn_netloss_text."""
    import tg_own
    read=read or _read_small
    fit=tg_own.NL_FIT if lang in ('ru','en') else tg_own.NL_FIT//2  # both languages in one message: each block gets half of the room
    def block(l):
        lines=tg_own.netloss_lines(read,d,l,item.get('reason'),_ownvpn_line,item['key'],fit)
        if lines:lines[0]=_ownvpn_test(item,l)+lines[0]
        return '\n'.join(lines)
    if lang in ('ru','en'):return block(lang)
    return block('en')+'\n\n'+block('ru')


# a12-111 (owner 30.11 «Telegram: read commands + actions with PIN and confirmation»; 29.11 «PIN ... recovery only via Telegram»): the
# owner's answers to the module's question about a waiting USB stick. Only while the module asks (<ram>/tg-ask.json open), only through the
# VPN carrier like every message, only from the OWNER chat (a numeric chat id: a channel name never answers; another chat is only counted);
# getUpdates from the stored offset, the message with the PIN deleted from the chat after reading; the answers go to <ram>/tg-in.json
# (0600) for the daemon. This side never checks a PIN and never logs a message text. Lua twin: telegram.ownvpn_inbox.
OWNVPN_ASK='/var/run/homensai-ov/tg-ask.json'
OWNVPN_INBOX='/var/run/homensai-ov/tg-in.json'
OWNVPN_INSTATE='/var/run/homensai-ov/tg-in-state.json'
# Security review 111: L-1 an answer is taken only as a REPLY to the question message itself (its message id, bound to the question token
# when the question was sent: <ram>/tg-ask-q.json {v, k, mid}); the open window is the module's monotonic clock (tg-ask.json c / e against
# /proc/uptime), never the wall clock (before NTP it may be far behind). L-2 only the owner: the sender id must equal the configured chat id
# (the owner's private chat; a group never answers). L-3 every PIN-like message of the owner is deleted, also outside a question: while a
# stick PIN is set the chat is read every INBOX_IDLE s even with no question open.
OWNVPN_ASKQ='/var/run/homensai-ov/tg-ask-q.json'
OWNVPN_PIN='/etc/homensai-ov/usb-pin.json'
INBOX_EVERY=20  # s between two reads
INBOX_IDLE=300  # s between two reads while no question is open (a stick PIN set): the PIN messages sent outside a question are deleted
INBOX_NO=('no','нет','не','refuse','отказ','не использовать')


def inbox_text(text):
    """One message text of the owner -> ['pin', '1234'] | ['no', None] | None (anything else is ignored). Lua twin: inbox_text."""
    if not isinstance(text,str) or len(text)>64:return None
    s=re.sub(r'^/?(?:stick|флешка|pin|пин)(?:@[a-z0-9_]{1,40})?[ :_-]*','',text.strip().lower()).strip()
    if s.startswith('/'):s=s[1:]
    if re.fullmatch(r'[0-9]{4}',s):return ['pin',s]
    return ['no',None] if s in INBOX_NO else None


def _intid(v):
    return v if isinstance(v,int) and not isinstance(v,bool) and -2**52<v<2**52 else None


def inbox_parse(body,chat,qmid):
    """A getUpdates answer -> (answers [{u, t, cmd, pin}] that REPLY to the question message qmid, the next offset or None, the ids of
    every PIN-like message of the owner to delete, the foreign messages, the unbound ones). Security review 111: L-1 only a reply to the
    question message counts (no date filter: the router's wall clock is never trusted); L-2 a message counts only when its chat AND its
    sender are the owner (sender id == chat id); L-3 a PIN-like message is deleted whether or not it answered. Lua twin: inbox_parse."""
    items,dels,foreign,unbound,off=[],[],0,0,None
    res=body.get('result') if isinstance(body,dict) and body.get('ok') is True else None
    for u in res if isinstance(res,list) else []:
        uid=u.get('update_id') if isinstance(u,dict) else None
        if not isinstance(uid,int) or isinstance(uid,bool) or not 0<=uid<2**52:continue
        off=uid+1 if off is None or uid+1>off else off
        m=u.get('message')
        if not isinstance(m,dict):continue
        cid=_intid((m.get('chat') if isinstance(m.get('chat'),dict) else {}).get('id'))
        fid=_intid((m.get('from') if isinstance(m.get('from'),dict) else {}).get('id'))
        if cid is None or str(cid)!=chat or fid is None or str(fid)!=chat:
            foreign+=1
            continue
        p=inbox_text(m.get('text'))
        if p is None:continue
        mid=_intid(m.get('message_id'))
        if p[1] is not None and mid is not None and mid>0:dels.append(mid)
        rt=m.get('reply_to_message')
        rid=_intid(rt.get('message_id')) if isinstance(rt,dict) else None
        if qmid is None or rid!=qmid:
            unbound+=1
            continue
        t=m.get('date')
        it={'u':uid,'t':t if isinstance(t,int) and not isinstance(t,bool) and 0<=t<10**12 else 0,'cmd':p[0]}
        if p[1] is not None:it['pin']=p[1]
        items.append(it)
    return items[-8:],off,dels[-10:],foreign,unbound


def _inbox_read(path):
    try:
        with open(path,'rb') as f:data=f.read(65537)
        return json.loads(data.decode('utf-8')) if len(data)<=65536 else None
    except (OSError,ValueError):return None


def _inbox_write(path,obj):
    import os
    old=os.umask(0o077)
    try:
        with open(path+'.tmp','w') as f:f.write(json.dumps(obj,separators=(',',':')))
        os.replace(path+'.tmp',path)
    finally:os.umask(old)


def find_chat_in(body):
    """a12-112 (owner 02.12.2026: the router could not find the chat id by itself): the newest PRIVATE chat of a person (not a bot) that
    wrote to the bot, from a getUpdates answer -> {'found':True,'chat':'123456789','masked':'12…89','name':first name or ''} or
    {'found':False}; critic B4 T-1 (security): anyone who knows the bot name can write to it, so the router never picks among several
    people - more than ONE distinct private chat id -> {'found':False,'multiple':N} (the page asks to type the chat id by hand).
    Lua twin: telegram.find_chat_in."""
    from agent import masked_destination
    res=body.get('result') if isinstance(body,dict) and body.get('ok') is True else None
    best=None;ids=set()
    for u in res if isinstance(res,list) else ():
        m=u.get('message') if isinstance(u,dict) else None
        chat=m.get('chat') if isinstance(m,dict) else None
        frm=m.get('from') if isinstance(m,dict) else None
        if not isinstance(chat,dict) or chat.get('type')!='private' or (isinstance(frm,dict) and frm.get('is_bot') is True):continue
        cid=chat.get('id');uid=u.get('update_id')
        if isinstance(cid,bool) or not isinstance(cid,int) or not 0<cid<10**20 or isinstance(uid,bool) or not isinstance(uid,int):continue
        ids.add(cid)
        if best is None or uid>best[0]:
            name=chat.get('first_name')
            name=name if isinstance(name,str) and re.fullmatch(r'[^\x00-\x1f<>&"\']{1,64}',name) else ''
            best=(uid,str(cid),name)
    if best is None:return {'found':False}
    if len(ids)>1:return {'found':False,'multiple':len(ids)}
    return {'found':True,'chat':best[1],'masked':masked_destination(best[1]),'name':best[2]}


def find_chat(config=None,call=None):
    """a12-112: «Найти мой чат» - after the owner pressed Start in his bot, one getUpdates with the SAVED token through the VPN carrier
    (like the other Bot API calls; no offset is confirmed, so nothing is taken away from the stick answers) -> find_chat_in. The page shows
    the masked id and saves it only on the owner's confirmation (setup_telegram). Lua twin: telegram.find_chat."""
    from rpc_throttle import allow
    if call is None and not allow('telegram_find_chat',5):return {'found':False,'code':'RPC-RATE-LIMIT'}
    try:config=config if isinstance(config,dict) else config_snapshot()
    except (OSError,ValueError,subprocess.SubprocessError):return {'found':False,'code':'TELEGRAM-CONFIG'}
    if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+',config.get('telegram_token') or ''):return {'found':False,'code':'TELEGRAM-TOKEN-REQUIRED'}
    try:body=(call or tg_call)(config,'getUpdates',{'timeout':0,'limit':100,'allowed_updates':['message']})
    except DeliveryError as error:return {'found':False,'code':error.code}
    except Exception:return {'found':False,'code':'TELEGRAM-DELIVERY-UNKNOWN'}  # noqa: BLE001
    return find_chat_in(body)


def tg_call(config,method,payload):
    """One Bot API call (getUpdates / deleteMessage) through the VPN carrier, like send_message -> the decoded answer. Lua twin: tg_call."""
    token=config.get('telegram_token','')
    if not isinstance(token,str) or not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+',token) or not re.fullmatch(r'[A-Za-z]{1,32}',method):raise DeliveryError('TELEGRAM-CONFIG')
    try:binding=carrier()
    except Exception:binding=None
    if not binding:raise vpn_wait()
    try:
        address=resolve_through(binding)
        status,raw=exchange(binding,address,'/bot'+token+'/'+method,json.dumps(payload).encode())
    except DeliveryError:raise
    except Exception:raise DeliveryError('TELEGRAM-DELIVERY-UNKNOWN',True)
    if status<200 or status>=300 or len(raw)>65536:raise rejection(status)
    try:return json.loads(raw)
    except ValueError:raise DeliveryError('TELEGRAM-DELIVERY-UNKNOWN',True)


def _token_ok(v):
    return isinstance(v,str) and re.fullmatch(r'[A-Za-z0-9]{1,24}',v) is not None


def _uptime():
    try:
        with open('/proc/uptime','rb') as f:return float(f.read(64).split()[0])
    except (OSError,ValueError,IndexError):return None


def ownvpn_ask_open(ask,up):
    """Security review 111 L-1: the module's question (tg-ask.json) is open: a token and its monotonic window e (uptime s) not passed;
    the uptime unknown -> open (the module's daemon closes it by its own clock). Never the wall clock. Lua twin: ownvpn_ask_open."""
    if not isinstance(ask,dict) or ask.get('v')!=1 or not _token_ok(ask.get('token')):return False
    e=ask.get('e')
    if not isinstance(e,int) or isinstance(e,bool) or e<1:return False
    return up is None or up<=e


def ownvpn_ask_bind(item,mid,path=None,ask_path=None):
    """Security review 111 L-1: the usb-ask notice was sent as message mid: <ram>/tg-ask-q.json {v, k: the question token, mid} - only
    a reply to this message answers that question. Written only for the question that is open now. Never raises. Lua twin."""
    try:
        k=item.get('q') if isinstance(item,dict) else None
        if not _token_ok(k) or not isinstance(mid,int) or isinstance(mid,bool) or not 0<mid<2**52:return False
        ask=_inbox_read(ask_path or OWNVPN_ASK)
        if not isinstance(ask,dict) or ask.get('token')!=k:return False
        _inbox_write(path or OWNVPN_ASKQ,{'v':1,'k':k,'mid':mid})
        return True
    except Exception:return False  # noqa: BLE001


def ownvpn_inbox(config,now,call=None,ask_path=None,in_path=None,state_path=None,q_path=None,up=False,pin_path=None):
    """-> None (nothing asked / not due) | 'error' | 'read'. Never raises (deliver goes on). up = the uptime (tests; False = read
    /proc/uptime)."""
    import os
    up=_uptime() if up is False else up
    ask=_inbox_read(ask_path or OWNVPN_ASK)
    asking=ownvpn_ask_open(ask,up)
    if not asking and not os.path.exists(pin_path or OWNVPN_PIN):return None  # L-3: no question and no PIN - nothing to read
    chat=config.get('telegram_chat')
    if not isinstance(chat,str) or not re.fullmatch(r'[1-9][0-9]{0,19}',chat):return None  # L-2: the owner's private chat only
    sp=state_path or OWNVPN_INSTATE
    st=_inbox_read(sp)
    st=st if isinstance(st,dict) else {}
    last=st.get('t')
    if isinstance(last,int) and not isinstance(last,bool) and 0<=now-last<(INBOX_EVERY if asking else INBOX_IDLE):return None
    off=st.get('off') if isinstance(st.get('off'),int) and not isinstance(st.get('off'),bool) and st.get('off')>=0 else 0
    qmid=None
    if asking:
        q=_inbox_read(q_path or OWNVPN_ASKQ)
        if isinstance(q,dict) and q.get('v')==1 and q.get('k')==ask['token'] and isinstance(q.get('mid'),int) and not isinstance(q.get('mid'),bool):
            qmid=q['mid']
    try:
        _inbox_write(sp,{'v':1,'off':off,'t':int(now)})
        body=(call or tg_call)(config,'getUpdates',{'offset':off,'timeout':0,'limit':10,'allowed_updates':['message']})
    except Exception:return 'error'  # noqa: BLE001
    items,noff,dels,foreign,unbound=inbox_parse(body,chat,qmid)
    for it in items:it['k']=ask['token']  # bound to the question it replied to
    try:
        if items or foreign or unbound:
            ip=in_path or OWNVPN_INBOX
            cur=_inbox_read(ip)
            prev=[x for x in cur.get('items') if isinstance(x,dict)] if isinstance(cur,dict) and isinstance(cur.get('items'),list) else []
            def num(k):
                v=cur.get(k) if isinstance(cur,dict) else None
                return v if isinstance(v,int) and not isinstance(v,bool) and v>=0 else 0
            _inbox_write(ip,{'v':1,'items':(prev+items)[-8:],'foreign':num('foreign')+foreign,'unbound':num('unbound')+unbound})
        if noff is not None:_inbox_write(sp,{'v':1,'off':noff,'t':int(now)})
    except OSError:return 'error'
    for mid in dels:
        try:(call or tg_call)(config,'deleteMessage',{'chat_id':chat,'message_id':mid})
        except Exception:pass  # noqa: BLE001 - best effort: the PIN message stays in the chat
    return 'read'


def ownvpn_notice(config,state,now,runtime=None,persist=None,path=None,facts=None,read=None):
    """Stage Б part 5 (coordinator 22.11): the key events of «Own VPN» («Свой VPN») (enabled, back to GL by the owner, back to GL
    after a failure, account suspicion), ONE message per round, only inside the owner's Telegram settings (this round runs
    only when Telegram is configured and enabled); ledger state.ownvpn_told, saved at once after a confirmed send.
    Lua twin: telegram.ownvpn_notice."""
    from agent import RUNTIME
    from auto_control import control_lock
    from report_calendar import limited_text
    import telegram_state
    item=ownvpn_pending(state,now,path)
    skipped=0
    # a12-111 rc2 (telegram_what = loss) / a12-112 (the five levels): every notice whose class the owner's level does not send is passed over -
    # its ledger advances, nothing is sent now and nothing later in a burst when the owner switches back to «all»; it stays in the journal
    while item is not None and not tg_sends(config,tg_item_class(item)) and skipped<512:
        state=dict(state,ownvpn_told='%d:%d'%(item['t'],item['n']))
        item=ownvpn_pending(state,now,path);skipped+=1
    if item is None:return state
    key='%d:%d'%(item['t'],item['n'])
    lang=option('appearance_language');lang=lang if lang in ('en','ru') else None
    text=None
    try:  # a12-108 tg: the timeline notices (tg_own); any failure there falls back to the plain text below
        import tg_own
        facts=facts if isinstance(facts,dict) else mode_facts()
        d=own_context(now,facts,runtime,read)
        if tg_own.waits(read or _read_small,d,item):return state  # this boot's internet milestone is not known yet (<= BOOT_WAIT s)
        if tg_own.timeline_item(item,d):
            text=limited_text(ownvpn_timeline_text(item,lang,d,tg_own.layout_of(config.get('telegram_layout')),facts,read))
        elif item['kind']=='net-loss':  # a12-111 rc2: the internet-loss message (counters, time, cause, steps, final channel, short drops)
            text=limited_text(ownvpn_netloss_text(item,lang,d,read))
    except Exception:text=None  # noqa: BLE001
    if text is None:text=limited_text(ownvpn_text(item,lang))
    with control_lock((runtime or RUNTIME)/'telegram-control'):
        fresh,_=telegram_state.load(persist)
        if _ownvpn_told(fresh)>=(item['t'],item['n']) and fresh.get('config_fingerprint')==state.get('config_fingerprint'):return dict(state,ownvpn_told=fresh['ownvpn_told'])
        try:mid=send_message(config,text)
        except Exception as error:
            if not isinstance(error,DeliveryError):error=DeliveryError('TELEGRAM-DELIVERY-UNKNOWN',True)
            return dict(state,attempt=now,last_code=error.code,retry_after=error.retry_after,**failure_count(state,error))
        if item.get('kind')=='usb-ask':ownvpn_ask_bind(item,mid)  # security review 111 L-1: the answer must reply to THIS message
        state=dict(state,ownvpn_told=key,last_code='TELEGRAM-DELIVERED')
        try:telegram_state.save(state,persist)
        except (OSError,ValueError):pass
    return state


def lane_country_notice(config,status,state,now,runtime=None,persist=None):
    from agent import RUNTIME
    from auto_control import control_lock
    from report_calendar import limited_text
    import lane_free,telegram_state
    lanes=status.get('lanes') if isinstance(status,dict) else None
    apply=lanes.get('apply') if isinstance(lanes,dict) else None
    if not isinstance(apply,dict) or apply.get('phase')!='DONE' or not isinstance(apply.get('country_change'),dict):return state
    lane=apply.get('lane_id');stamp=apply.get('time')
    if isinstance(lane,bool) or not isinstance(lane,int) or isinstance(stamp,bool) or not isinstance(stamp,(int,float)) or not 0<=stamp<1e12:return state
    key='%d:%d'%(lane,int(stamp))
    if state.get('lane_country_told')==key:return state
    lang=option('appearance_language');lang=lang if lang in ('en','ru') else None
    line=apply.get('server_line') if isinstance(apply.get('server_line'),str) else ''
    purpose=apply.get('purpose') if isinstance(apply.get('purpose'),str) else ''  # the wizard's lane name (owner 12.11.2026)
    text=limited_text(lane_free.telegram_text(lane,purpose,apply['country_change'],line,lang))
    with control_lock((runtime or RUNTIME)/'telegram-control'):
        fresh,_=telegram_state.load(persist)
        if fresh.get('lane_country_told')==key and fresh.get('config_fingerprint')==state.get('config_fingerprint'):return dict(state,lane_country_told=key)
        try:send_message(config,text)
        except Exception as error:  # Lua twin: a failure that is no delivery error is an uncertain delivery
            if not isinstance(error,DeliveryError):error=DeliveryError('TELEGRAM-DELIVERY-UNKNOWN',True)
            return dict(state,attempt=now,last_code=error.code,retry_after=error.retry_after,**failure_count(state,error))
        state=dict(state,lane_country_told=key,last_code='TELEGRAM-DELIVERED')
        try:telegram_state.save(state,persist)
        except (OSError,ValueError):pass
    return state


# a12-18 part A (owner 12.11.2026): ONE Telegram message per NEW lanes completeness finding (lane_audit, status.lanes.audit).
# Told-ness = state.lane_audit_told (the keys of the findings already told that still exist): a finding that goes away is
# forgotten and told again when it comes back. One message per round (the next new one in the next round), saved AT ONCE
# after a confirmed send inside the control lock, like boot_carry_notice (AT-LEAST-ONCE). Lua: telegram.lane_audit_notice.
LANE_AUDIT_TOLD_MAX=64
def wg_endpoint_notice(config,state,now,facts=None):
    """a12-59 (owner 19.11.2026): the notices of wg_endpoint_fix (pool address with one server's key found / corrected / not proven /
    rolled back), ONE message per round, marked sent in the RAM ring of that module after a confirmed send (at-least-once). Lua twin:
    telegram.wg_endpoint_notice. a12-103 (owner 28.11.2026: VPN-SRV-048 with Auto advice arrived while «Свой VPN» returned to GL): the
    text follows the mode (wg_endpoint_fix OWN_TEXT / OWN_NOTE in «Свой VPN»); in a transition (enabling, returning, the block waiting
    for GL's VPN, unknown) nothing is sent: FW3-TUNNEL-ZONE-MISSING is dropped (GL rebuilds its zones then; fw_zone_restore checks again
    after GL settles), the other notices wait for the mode to settle."""
    from agent import RUNTIME
    from auto_control import control_lock
    from report_calendar import limited_text
    import wg_endpoint_fix
    found=wg_endpoint_fix.pending_notice()
    if found is None:return state
    index,item=found
    mode=_mode_class(facts)
    if mode=='transition':
        if item.get('code')=='FW3-TUNNEL-ZONE-MISSING':wg_endpoint_fix.mark_sent(index,item)
        return state
    lang=option('appearance_language');lang=lang if lang in ('en','ru') else None
    text=wg_endpoint_fix.telegram_text(item,lang,mode)
    if not text:return state
    with control_lock(RUNTIME/'telegram-control'):
        try:send_message(config,limited_text(text))
        except Exception as error:
            if not isinstance(error,DeliveryError):error=DeliveryError('TELEGRAM-DELIVERY-UNKNOWN',True)
            return dict(state,attempt=now,last_code=error.code,retry_after=error.retry_after,**failure_count(state,error))
        wg_endpoint_fix.mark_sent(index,item)
    return dict(state,last_code='TELEGRAM-DELIVERED')


ACCOUNT_MARK='account-notified'


def account_notice(config,status,state,now):
    """a12-70 (owner 22.11: the NordVPN account is shared with his other devices): ONE message per ACCOUNT-SESSION-LIMIT-SUSPECTED
    (status['server_pick']['account_limit'], its 'since' remembered in RAM after a confirmed send). Every line: code + numeric
    code + decoding (errdb.code_line). Lua twin: telegram.account_notice."""
    from pathlib import Path
    from agent import RUNTIME
    from auto_control import control_lock
    from report_calendar import limited_text
    import errdb
    import server_pick as S
    picked=status.get('server_pick') if isinstance(status,dict) else None
    limit=picked.get('account_limit') if isinstance(picked,dict) else None
    if not isinstance(limit,dict) or not S._stamp(limit.get('since')):return state
    mark=Path(RUNTIME)/ACCOUNT_MARK
    try:
        if mark.read_text(encoding='utf-8').strip()=='%d'%int(limit['since']):return state
    except (OSError,ValueError):pass
    lang=option('appearance_language');lang=lang if lang in ('en','ru') else None
    text=S.account_text(limit,picked.get('accounts'),lang,errdb.code_line)
    with control_lock(RUNTIME/'telegram-control'):
        try:send_message(config,limited_text(text))
        except Exception as error:
            if not isinstance(error,DeliveryError):error=DeliveryError('TELEGRAM-DELIVERY-UNKNOWN',True)
            return dict(state,attempt=now,last_code=error.code,retry_after=error.retry_after,**failure_count(state,error))
        try:mark.write_text('%d\n'%int(limit['since']),encoding='utf-8')
        except OSError:pass
    return dict(state,last_code='TELEGRAM-DELIVERED')


EXT_MARK='ext-notified.json'


def ext_notice(config,status,state,now):
    """a12-70/-71 «Внешние причины» (owner 22.11; ext_detect.py): ONE message per active finding of status['external_causes'],
    at most once a day per pattern (stamps in RAM EXT_MARK, written after a confirmed send). code + numeric code + decoding."""
    import json as _json
    from pathlib import Path
    from agent import RUNTIME
    from auto_control import control_lock
    from report_calendar import limited_text
    import ext_detect as X
    block=status.get('external_causes') if isinstance(status,dict) else None
    if not isinstance(block,dict):return state
    mark=Path(RUNTIME)/EXT_MARK
    def due():
        try:stamps=_json.loads(mark.read_text(encoding='utf-8'))
        except (OSError,ValueError):stamps={}
        if not isinstance(stamps,dict):stamps={}
        return stamps,next((f for f in block.get('active') or [] if isinstance(f,dict) and isinstance(f.get('pattern'),str)
                            and X.notice_due({'notified':{k:v for k,v in stamps.items() if isinstance(v,int)}},f,now)),None)
    # Nano a17bf2d4 #2: no stamp read outside the lock; the cheap pre-check looks only at status (any active pattern at all)
    if not any(isinstance(f,dict) and isinstance(f.get('pattern'),str) for f in block.get('active') or []):return state
    lang=option('appearance_language');lang=lang if lang in ('en','ru') else None
    with control_lock(RUNTIME/'telegram-control'):
        stamps,found=due()  # Nano 06bfd8c3 X1 + a17bf2d4 #2: the stamps are read only here, under the lock
        if found is None:return state
        try:send_message(config,limited_text(X.telegram_text(found,lang)))
        except Exception as error:
            if not isinstance(error,DeliveryError):error=DeliveryError('TELEGRAM-DELIVERY-UNKNOWN',True)
            return dict(state,attempt=now,last_code=error.code,retry_after=error.retry_after,**failure_count(state,error))
        stamps[found['pattern']]=int(now)
        try:mark.write_text(_json.dumps(stamps,sort_keys=True),encoding='utf-8')
        except OSError:pass
    return dict(state,last_code='TELEGRAM-DELIVERED')


def dead_server_notice(config,status,state,now):
    """a12-66 (owner 21.11.2026 «мёртвые серверы … и коды ошибок»): ONE message per dead server, at most once a day per server
    (server_health.notice on status['server_health']; the stamp 'notified' lives in server-health.json, written only after a
    confirmed send; the file is re-read before the send). Every line: code + numeric code + decoding. Lua twin:
    telegram.dead_server_notice."""
    from pathlib import Path
    from agent import PERSIST,RUNTIME
    from auto_control import control_lock
    from report_calendar import limited_text
    import server_health as H
    found=H.notice(status.get('server_health') if isinstance(status,dict) else None,now)
    if found is None:return state
    tunnel,item=found
    def _read(path):
        try:return Path(path).read_text(encoding='utf-8')
        except OSError:return None
    def _write(path,text):
        from agent import atomic_json
        atomic_json(Path(path),json.loads(text));return True
    io={'runtime':str(RUNTIME),'persist':str(PERSIST),'read':_read,'write':_write}
    if not H.still_due(io,tunnel.get('tunnel_id'),item.get('profile'),now):return state
    lang=option('appearance_language');lang=lang if lang in ('en','ru') else None
    text=H.telegram_text(tunnel,item,lang)
    with control_lock(RUNTIME/'telegram-control'):
        try:send_message(config,limited_text(text))
        except Exception as error:
            if not isinstance(error,DeliveryError):error=DeliveryError('TELEGRAM-DELIVERY-UNKNOWN',True)
            return dict(state,attempt=now,last_code=error.code,retry_after=error.retry_after,**failure_count(state,error))
        try:H.mark_notified(io,tunnel.get('tunnel_id'),item.get('profile'),now)
        except Exception:pass
    return dict(state,last_code='TELEGRAM-DELIVERED')


def lane_audit_notice(config,status,state,now,runtime=None,persist=None):
    from agent import RUNTIME
    from auto_control import control_lock
    from report_calendar import limited_text
    import lane_audit,telegram_state
    lanes=status.get('lanes') if isinstance(status,dict) else None
    audit=lanes.get('audit') if isinstance(lanes,dict) else None
    if not isinstance(audit,list):return state
    told=[k for k in state.get('lane_audit_told') or [] if isinstance(k,str)]
    new,keys=lane_audit.news(audit,told)
    kept=[k for k in told if k in keys][:LANE_AUDIT_TOLD_MAX]
    if not new:return dict(state,lane_audit_told=kept) if kept!=told else state
    finding=new[0];key=lane_audit.key(finding)
    lang=option('appearance_language');lang=lang if lang in ('en','ru') else None
    text=limited_text(lane_audit.telegram_text(finding,lang))
    with control_lock((runtime or RUNTIME)/'telegram-control'):
        fresh,_=telegram_state.load(persist)  # a second runner may have told it while this one waited
        if key in (fresh.get('lane_audit_told') or []) and fresh.get('config_fingerprint')==state.get('config_fingerprint'):
            return dict(state,lane_audit_told=(kept+[key])[-LANE_AUDIT_TOLD_MAX:])
        try:send_message(config,text)
        except Exception as error:  # Lua twin: a failure that is no delivery error is an uncertain delivery
            if not isinstance(error,DeliveryError):error=DeliveryError('TELEGRAM-DELIVERY-UNKNOWN',True)
            return dict(state,attempt=now,last_code=error.code,retry_after=error.retry_after,**failure_count(state,error))
        state=dict(state,lane_audit_told=(kept+[key])[-LANE_AUDIT_TOLD_MAX:],last_code='TELEGRAM-DELIVERED')
        try:telegram_state.save(state,persist)  # at once: a kill later in the round must not repeat the message
        except (OSError,ValueError):pass
    return state


# Owner decision 07.11.2026: a HOLD or an automatic ADOPT of a change made outside the app is told (telegram_state's RAM
# ring, written by the pair when it decides, so a seconds-long ADOPT is not lost before this round). Gated exactly like
# the VENDOR-BUSY notice: only from deliver(), i.e. Telegram on with a valid chat and token; the usual backoff holds it.
# At most one message per class (HOLD, ADOPT, RELEASE) every OUTSIDE_INTERVAL s: decisions within the window are not dropped,
# the next message tells the newest one and how many came before it. Older than OUTSIDE_MAX_AGE: marked, not sent.
# Text: class, trigger, reason and package NAMES only (validated codes and names), EN then RU. The told keys and the
# last message time per class live in RUNTIME (OUTSIDE_SEEN, bounded by the ring). Lua: telegram.outside_notice.
OUTSIDE_INTERVAL=600
OUTSIDE_MAX_AGE=21600
OUTSIDE_HEAD={
    'HOLD':('Auto found a configuration change made outside the app and HOLDS it: the change was not adopted, Auto is blocked and makes no switch.',
            'Auto обнаружил изменение настроек, сделанное вне приложения, и УДЕРЖИВАЕТ его: изменение не принято, Auto заблокирован и не переключает каналы.'),
    'ADOPT':('Auto found a configuration change made outside the app and adopted it by itself: only Wi-Fi, DHCP, the GL DNS page or the network interface class changed. Auto continues.',
             'Auto обнаружил изменение настроек, сделанное вне приложения, и принял его сам: изменились только Wi-Fi, DHCP, страница GL DNS или класс сетевых интерфейсов. Auto продолжает работу.'),
    # owner decision 07.11.2026: the hold ended by the owner (class RELEASE; the variant is item['release'], see outside_variant)
    'RELEASE_STOP':('The outside-change hold ended: owner Stop. The change was not adopted and Auto is stopped.',
                    'Удержание изменения, сделанного вне приложения, завершено: «Стоп» владельца. Изменение не принято, Auto остановлен.'),
    'RELEASE_START':('The outside-change hold ended: owner Start, new configuration accepted. Auto starts a new session with it, after the usual start checks.',
                     'Удержание изменения, сделанного вне приложения, завершено: «Старт» владельца, новая конфигурация принята. Auto начинает новую сессию с ней, после обычных проверок запуска.')}
OUTSIDE_TODO={
    'HOLD':('What to do: check the change. If it is yours, press Stop, then Start: Start adopts the current configuration. Until then Auto stays blocked.',
            'Что сделать: проверьте изменение. Если оно ваше, нажмите «Стоп», затем «Старт»: «Старт» примет текущую конфигурацию. До этого Auto остаётся заблокированным.'),
    'ADOPT':('Nothing to do.','Ничего делать не нужно.'),
    'RELEASE_STOP':('What to do: press Start when you want Auto to run again; Start takes the current configuration.',
                    'Что сделать: когда нужно снова запустить Auto, нажмите «Старт»: «Старт» примет текущую конфигурацию.'),
    'RELEASE_START':('Nothing to do.','Ничего делать не нужно.')}
OUTSIDE_CODE={'HOLD':'PAIR-OUTSIDE-CHANGE-HELD','ADOPT':'PAIR-OUTSIDE-CHANGE-ADOPTED','RELEASE':'PAIR-OUTSIDE-CHANGE-RELEASED'}


def outside_variant(item):
    return 'RELEASE_'+item['release'] if item['decision']=='RELEASE' else item['decision']


def outside_text(item,more=0,since=None):
    code=OUTSIDE_CODE[item['decision']]
    when=datetime.fromtimestamp(item['time']).strftime('%d.%m.%Y %H:%M')
    first=datetime.fromtimestamp(since if since is not None else item['time']).strftime('%d.%m.%Y %H:%M')
    names=' '.join(item['packages']) or '-'
    head=OUTSIDE_HEAD[outside_variant(item)];todo=OUTSIDE_TODO[outside_variant(item)]
    en=['HomenSAI Auto VPN notice: '+_code_line(code,'en'),head[0],'Time: '+when,'Trigger: '+item['trigger'],'Changed packages: '+names,'Class: '+item['why'],todo[0]]
    ru=['Уведомление HomenSAI Auto VPN: '+_code_line(code,'ru'),head[1],'Время: '+when,'Причина: '+item['trigger'],'Изменённые пакеты: '+names,'Класс: '+item['why'],todo[1]]
    if more:
        en.append('%d earlier decision(s) of this class since %s were not sent separately (at most one message per class every 10 min).'%(more,first))
        ru.append('Ещё решений этого класса с %s, не отправленных отдельно: %d (не чаще одного сообщения на класс в 10 минут).'%(first,more))
    return '\n'.join(en)+'\n\n'+'\n'.join(ru)


def _mono_now():
    import telegram_state
    try:return telegram_state._mono()
    except (OSError,ValueError):return None


def outside_notice(config,state,now):
    """-> state"""
    from agent import RUNTIME,atomic_json,read_json
    from auto_control import control_lock
    from telegram_state import OUTSIDE_FILE,OUTSIDE_SEEN,OUTSIDE_CLASSES,outside_items,outside_mono
    try:items=outside_items(read_json(RUNTIME/OUTSIDE_FILE,{}))
    except (OSError,ValueError):items=[]
    try:seen=read_json(RUNTIME/OUTSIDE_SEEN,{})
    except (OSError,ValueError):seen={}
    if not isinstance(seen,dict):seen={}
    keys={x['key'] for x in items}
    told=seen.get('done') if isinstance(seen.get('done'),list) else []
    old_done=[k for k in told if isinstance(k,str) and k in keys]  # bounded by the ring
    last=seen.get('last') if isinstance(seen.get('last'),dict) else {}
    old_last={c:float(last[c]) for c in OUTSIDE_CLASSES if isinstance(last.get(c),(int,float)) and not isinstance(last.get(c),bool) and math.isfinite(last[c])}
    done=list(old_done);stamps=dict(old_last);sent=False
    pending=[x for x in items if x['key'] not in old_done]
    # BH-05: the age by the monotonic clock when the item has it (same boot: the ring is RAM), else by the wall clock
    mono_now=outside_mono(_mono_now())
    def age(x):
        if mono_now is not None and 'mono' in x and mono_now>=x['mono']:return mono_now-x['mono']
        return now-x['time']
    done+=[x['key'] for x in pending if age(x)>OUTSIDE_MAX_AGE]
    def store():
        if (done,stamps)!=(told,old_last):
            try:atomic_json(RUNTIME/OUTSIDE_SEEN,{'done':done,'last':stamps})
            except (OSError,ValueError):pass
    for cls in OUTSIDE_CLASSES:
        # BH2-05: sorted() is stable, so equal times keep the ring (insertion) order; lua/telegram.lua compares the ring index
        group=sorted((x for x in pending if x['decision']==cls and x['key'] not in done),key=lambda x:x['time'])
        if not group:continue
        previous=stamps.get(cls)
        if previous is not None and 0<=now-previous<OUTSIDE_INTERVAL:continue  # told together after the window
        if sent:time.sleep(1.05)
        with control_lock(RUNTIME/'telegram-control'):
            try:send_message(config,outside_text(group[-1],len(group)-1,group[0]['time']))
            except DeliveryError as error:
                store()
                return dict(state,attempt=now,last_code=error.code,retry_after=error.retry_after,**failure_count(state,error))
        done+=[x['key'] for x in group];stamps[cls]=float(now);sent=True
        state=dict(state,last_code='TELEGRAM-DELIVERED')
    store()
    return state

def _loss_round(config,status,state,now,facts):
    """a12-111 rc2 (owner 01.12.2026 «ТОЛЬКО когда исчезает интернет. Когда всё работает - тишина»; telegram_what = loss) and a12-112 (every
    level but «all»): the notices of deliver whose class (TG_NOTICE_CLASS) the level does not send run SILENTLY - each one builds its text,
    its send returns at once (send_message: _MUTE) and its ledger advances exactly as after a sent one, so nothing of this time is told later
    in a burst; they stay in the journal, on the page and on the stick; last_code is put back (nothing was delivered). The ones the level
    sends run as in the `all` branch (not right after a failed send). Then the owner's interactive replies (ownvpn_inbox) and the module
    notices of the level. Keep the list in step with the `all` branch of deliver (a test compares the two). Lua twin: telegram.loss_round."""
    box={'s':state}
    def step(name,fn):
        if tg_sends(config,TG_NOTICE_CLASS[name]):
            if box['s'].get('attempt')!=now:box['s']=fn(box['s'])
            return
        before=box['s'].get('last_code')
        _MUTE.on=True
        try:out=dict(fn(box['s']))
        finally:_MUTE.on=False
        if before is None:out.pop('last_code',None)
        else:out['last_code']=before
        box['s']=out
    if auto_advice(facts):step('vendor_notice',lambda st:vendor_notice(config,status,st,now))
    step('writer_notice',lambda st:writer_notice(config,status,st,now))
    if auto_advice(facts):step('boot_notice',lambda st:boot_notice(config,st,now))
    step('boot_carry_notice',lambda st:boot_carry_notice(config,st,now))
    if gl_only(facts):step('lane_audit_notice',lambda st:lane_audit_notice(config,status,st,now))
    step('wg_endpoint_notice',lambda st:wg_endpoint_notice(config,st,now,facts))
    if gl_only(facts):step('lane_country_notice',lambda st:lane_country_notice(config,status,st,now))
    if gl_only(facts):step('dead_server_notice',lambda st:dead_server_notice(config,status,st,now))
    if gl_only(facts):step('account_notice',lambda st:account_notice(config,status,st,now))
    step('ext_notice',lambda st:ext_notice(config,status,st,now))
    step('boot_online_notice',lambda st:boot_online_notice(config,st,now))
    if auto_advice(facts):step('outside_notice',lambda st:outside_notice(config,st,now))
    state=dict(box['s'])
    if state.get('attempt')==now:return state  # a sent notice failed: the rest waits for the next round (as in the `all` branch)
    try:ownvpn_inbox(config,now)
    except Exception:pass  # noqa: BLE001
    return ownvpn_notice(config,state,now,facts=facts)


def deliver(status,saved,now):
    CONTEXT['status']=status  # the carrying tunnel is chosen from this round's profiles (carrier)
    from agent import RUNTIME, read_json
    from auto_control import control_lock
    from report_calendar import prepare,format_period,limited_text
    from telegram_state import valid
    if not valid(saved):return {'enabled':True,'code':'TELEGRAM-STATE-CORRUPT'},saved,False
    try:config=config_snapshot()
    except (OSError,ValueError,subprocess.SubprocessError):return {'enabled':True,'code':'TELEGRAM-CONFIG'},saved,False
    if config.get('telegram_enabled')!='1':return {'enabled':False},saved,False
    if not isinstance(config.get('telegram_chat'),str) or not isinstance(config.get('telegram_token'),str) or not re.fullmatch(r'-?[0-9]{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31}',config['telegram_chat']) or not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+',config['telegram_token']):
        return {'enabled':True,'code':'TELEGRAM-CONFIG'},saved,False
    fingerprint=hashlib.sha256(config['telegram_chat'].encode()).hexdigest()
    state=dict(saved)
    if state.get('config_fingerprint') not in (None,fingerprint):state={}
    state['config_fingerprint']=fingerprint
    request=read_json(RUNTIME/'telegram-retry.json',{})
    if request.get('id') and request['id']!=state.get('retry_nonce'):
        state['uncertain']={};state['retry_nonce']=request['id'];state['retry_handled']=now
    try:jobs,state,public=prepare(config,state,now)
    except (ValueError,TypeError):return {'enabled':True,'code':'TELEGRAM-CONFIG'},state,False
    public.update(enabled=True,last_sent=state.get('confirmed_at',state.get('sent',0)),uncertain_reports=len(state.get('uncertain',{})))
    if state.get('sent',0)>now+5:return dict(public,code='TELEGRAM-CLOCK-BACKWARD'),state,False
    remaining=state.get('retry_after',300)-(now-state.get('attempt',0))
    if remaining>0 and state.get('attempt',0):return dict(public,code=state.get('last_code','TELEGRAM-RETRY'),retry_in=math.ceil(remaining)),state,False
    # a12-103 (owner 28.11.2026 «Telegram по режиму»): the mode of this round decides which notices fit it (tg_mode; the GL-machinery
    # notices only in GL mode, the Auto advice only while Auto is not retired; a skipped notice keeps its ledger and waits). Lua twin: deliver.
    facts=mode_facts(status)
    level=telegram_what(config)
    loss=level!='all'
    if loss:state=_loss_round(config,status,state,now,facts)  # a12-111 rc2 / a12-112: the owner's level sends only its classes
    else:
        if auto_advice(facts):state=vendor_notice(config,status,state,now)
        if state.get('attempt')!=now:state=writer_notice(config,status,state,now)  # R3; not right after a failed notice
        if state.get('attempt')!=now and auto_advice(facts):state=boot_notice(config,state,now)  # ROADMAP 21; not right after a failed notice
        if state.get('attempt')!=now:state=boot_carry_notice(config,state,now)  # alpha12-8: ONE message per power-cut boot; not right after a failed notice
        if state.get('attempt')!=now and gl_only(facts):state=lane_audit_notice(config,status,state,now)  # a12-18: one message per new lanes finding
        if state.get('attempt')!=now:state=wg_endpoint_notice(config,state,now,facts)  # a12-59: pool end_point of a GL WireGuard peer
        if state.get('attempt')!=now and gl_only(facts):state=lane_country_notice(config,status,state,now)  # a12-19: one message per lane country change
        if state.get('attempt')!=now and gl_only(facts):state=dead_server_notice(config,status,state,now)  # a12-66: one message per dead server, once a day
        if state.get('attempt')!=now and gl_only(facts):state=account_notice(config,status,state,now)  # a12-70: one message per account session limit suspicion
        if state.get('attempt')!=now:state=ext_notice(config,status,state,now)  # a12-70/-71: external causes, once a day per pattern
        if state.get('attempt')!=now:
            try:ownvpn_inbox(config,now)  # a12-111: the owner's answers about a waiting USB stick (only while the module asks)
            except Exception:pass  # noqa: BLE001
        if state.get('attempt')!=now:state=ownvpn_notice(config,state,now,facts=facts)  # own VPN stage Б part 5: key events of «Own VPN» («Свой VPN»)
        if state.get('attempt')!=now:state=boot_online_notice(config,state,now)  # a12-18: «internet for the devices N s after power-on», once per boot
        if state.get('attempt')!=now and auto_advice(facts):state=outside_notice(config,state,now)  # not right after a failed VENDOR-BUSY notice
    quiet=[job for job in jobs if TG_REPORT_QUIET[level](job)]
    if quiet:  # a12-111 rc2 / a12-112: the reports the level does not send stay silent - their schedule advances (no burst after a switch back)
        keys=dict(state.get('period_keys',{}))
        for job in quiet:
            keys[job['kind']]=job['key']
            if job['kind']=='interval':state['sent']=float(now)
        state['period_keys']=keys
        jobs=[job for job in jobs if not TG_REPORT_QUIET[level](job)]
    if not jobs:
        if state.get('uncertain'):public['code']='TELEGRAM-DELIVERY-UNKNOWN'
        return public,state,False
    sent=False
    from telegram_items import parse
    items=parse(config.get('telegram_items'))
    own_lines=None
    if _mode_class(facts)=='own':  # a12-108 tg: the «Own VPN» section of the periodic report (tg_own, the owner's layout)
        try:
            import tg_own
            own_lines=lambda minutes,lang:tg_own.report_lines(_read_small,own_context(now,facts),lang or 'en',  # noqa: E731
                                                          tg_own.layout_of(config.get('telegram_layout')),_ownvpn_line,minutes)
        except Exception:own_lines=None  # noqa: BLE001
    with control_lock(RUNTIME/'telegram-control'):
        for index,job in enumerate(jobs):
            if index:time.sleep(1.05)
            state=dict(state,attempt=now)
            try:
                lang=report_language()
                text=(format_report(status,job['minutes'],now,items,lang,own_lines(job['minutes'],lang) if own_lines else None)+('\n'+'\n'.join(delta_lines(status,state,now)) if 'delta' in items else '')) if job['kind']=='interval' else format_period(status,job,now,items)
                if job['kind']=='interval':text='Report id: '+job['key']+'\n'+text
                text=mode_framed(text,facts,True)  # a12-103: the mode line + the note that the GL lines are not the current VPN
            except Exception:
                state['last_code']='TELEGRAM-FORMAT-FAILED'
                return dict(public,code='TELEGRAM-FORMAT-FAILED'),state,sent
            try:send_message(config,limited_text(text))
            except DeliveryError as error:
                state['last_code']=error.code;state['retry_after']=error.retry_after
                state.update(failure_count(state,error))
                if error.uncertain:
                    uncertain=dict(state.get('uncertain',{}));uncertain[job['key']]=now
                    state['uncertain']=dict(sorted(uncertain.items(),key=lambda pair:pair[1])[-16:])
                return dict(public,code=error.code,last_sent=state.get('sent',0),uncertain_reports=len(state.get('uncertain',{}))),state,sent
            keys=dict(state.get('period_keys',{}));keys[job['kind']]=job['key'];state['period_keys']=keys
            confirmed=time.time()
            state.update(sent=confirmed,confirmed_at=confirmed,last_code='TELEGRAM-DELIVERED',retry_after=300,snapshot=traffic_snapshot(status,now))
            state['confirmed_reports']=state.get('confirmed_reports',0)+1;sent=True
    return dict(public,last_sent=state.get('confirmed_at',now),uncertain_reports=len(state.get('uncertain',{}))),state,sent


def retry_unknown():
    from agent import RUNTIME,atomic_json
    from auto_control import control_lock
    from rpc_throttle import allow
    if not allow('telegram_retry',10):return {'queued':False,'code':'RPC-RATE-LIMIT'}
    with control_lock(RUNTIME):atomic_json(RUNTIME/'telegram-retry.json',{'id':uuid.uuid4().hex,'time':time.time()})
    return {'queued':True,'may_duplicate_uncertain_delivery':True}


TEST_TEXT='HomenSAI Auto VPN: delivery test. This is not router measurement data.'
# a12-112 (owner 02.12.2026 14:02 «Telegram — ровно на языке интерфейса, который выбран»): the test message in the page language
# (appearance_language, saved by the page on a switch and on open); unset = EN as before. Lua twin: telegram.TEST_TEXTS / test_text.
TEST_TEXTS={'en':TEST_TEXT,'ru':'HomenSAI Auto VPN: проверка доставки. Это не данные измерений роутера.'}


def test_text(lang):
    lang=lang if lang in TEST_TEXTS else 'en'
    return TEST_TEXTS[lang]+'\n'+_code_line('TELEGRAM-TEST-DELIVERED',lang)


def send_test():
    from agent import RUNTIME,read_json,atomic_json
    from auto_control import control_lock
    with control_lock(RUNTIME/'telegram-control'):
        now=time.time();path=RUNTIME/'telegram-test.json';old=read_json(path,{})
        CONTEXT['status']=None  # the test has no round: the monitor's status.json
        if now-old.get('attempt',0)<60:return {'delivered':False,'code':'TELEGRAM-TEST-RATE-LIMIT'}
        try:config=config_snapshot()
        except (OSError,ValueError,subprocess.SubprocessError):return {'delivered':False,'code':'TELEGRAM-CONFIG'}
        atomic_json(path,{'attempt':now})
        try:send_message(config,test_text(config.get('appearance_language')))  # a12-112: the page language (the config snapshot)
        except DeliveryError as error:return {'delivered':False,'code':error.code,'uncertain':error.uncertain}
        atomic_json(path,{'attempt':now,'confirmed':time.time()})
        return {'delivered':True,'code':'TELEGRAM-TEST-DELIVERED'}
