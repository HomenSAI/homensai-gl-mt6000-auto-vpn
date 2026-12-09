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
    'fw-changed':('The router firmware was updated and the new firmware is in the compatibility list of this HomenS.AI version: «Own VPN» works as usual. When «Own VPN» was on before the upgrade, control went back to GL before the flash - turn it on again on the page when you want.',
        'Прошивка роутера обновлена, и новая прошивка есть в списке совместимости этой версии HomenS.AI: «Свой VPN» работает как обычно. Если «Свой VPN» был включён до обновления, управление перед перепрошивкой вернулось GL - включите его снова на странице, когда захотите.'),  # a12-108 fw
    'fw-incompatible':('This router firmware is not verified for this HomenS.AI version (%(reason)s): «Own VPN» does not work on it and stays off; GL runs VPN with its own settings and its own Kill Switch, nothing goes directly past the VPN, the enable is refused. What to do: install a HomenS.AI version whose list has this firmware, or go back to the previous GL firmware keeping the settings; then press «Check again» on the page.',
        'Эта прошивка роутера не проверена для этой версии HomenS.AI (%(reason)s): «Свой VPN» на ней не работает и остаётся выключенным; VPN ведёт GL своими настройками и своим Kill Switch, напрямую мимо VPN ничего не идёт, включение отклоняется. Что делать: установить версию HomenS.AI, в списке которой есть эта прошивка, или вернуть прежнюю прошивку GL с сохранением настроек; затем нажать «Проверить снова» на странице.'),  # a12-108 fw
    'fw-upgrade':('The router firmware was upgraded. Before the flash: %(reason)s. A firmware upgrade removes the HomenS.AI program (its settings stay on the router); this message comes from the package installed again.',
        'Прошивка роутера обновлена. Перед перепрошивкой: %(reason)s. Обновление прошивки удаляет программу HomenS.AI (её настройки остаются на роутере); это сообщение - от снова установленного пакета.'),  # a12-108 fw
    'enabled':('«Own VPN» is ON: the GL VPN client is off by its own settings, the module runs the tunnels. «Give control back to GL» is on the page.',
        '«Свой VPN» включён: VPN-клиент GL выключен его же настройками, туннелями управляет модуль. «Вернуть управление GL» — на странице.'),
    'gl-returned':("Control of VPN is back with GL (the owner's command). The GL VPN client runs with its own settings again.",
        'Управление VPN возвращено GL (команда владельца). VPN-клиент GL снова работает со своими настройками.'),
    'auto-return':('The module handed VPN back to GL by itself after a failure (reason: %(reason)s). GL runs VPN as before; turn «Own VPN» on again on the page after a check.',
        'Модуль сам вернул управление VPN GL после сбоя (причина: %(reason)s). VPN снова ведёт GL; включить «Свой VPN» снова — на странице, после проверки.'),
    'account-suspect':('Even the last working VPN server is silent. If the router is not being checked right now: the VPN account, the key or the WAN is the likely cause, not the servers. Check the subscription and the keys with the provider.',  # a12-100: softened (a stand test blocks every server on purpose)
        'Молчит и последний рабочий VPN-сервер. Если сейчас не идёт проверка роутера: вероятно, причина в аккаунте VPN, ключе или WAN, а не в серверах. Проверьте подписку и ключи у провайдера.'),
    'hold-wait':('Holding the country (%(reason)s): no VPN server of the held country answers in this line. Its traffic waits without internet - the Kill Switch holds it, never outside the VPN, never through another country - and the servers of that country are tried again calmly. Leaving to other countries only if «after N minutes allow leaving per the list» is on.',
        'Держим страну (%(reason)s): ни один VPN-сервер этой страны в линии не отвечает. Трафик линии ждёт без интернета — Kill Switch держит его, мимо VPN и через другую страну он не идёт, — а серверы страны пробуются снова, спокойно. Уход в другие страны — только если включено «через N минут разрешить уход по списку».'),
    'hold-left':('Held country (%(reason)s): after the set minutes of waiting the line left to other countries in the order of its list, per the owner setting. It comes back when a server of the held country answers.',
        'Держим страну (%(reason)s): после заданных минут ожидания линия ушла в другие страны по порядку своего списка — по настройке владельца. Вернётся, когда ответит сервер своей страны.'),
    'hold-back':('Back in the held country (%(reason)s): a server of the held country carries the line again.',
        'Снова в своей стране (%(reason)s): линию опять везёт сервер своей страны.'),
    'needs-owner':('The automatic return of VPN to GL did not run: no copy of the GL settings reads. The module keeps the Kill Switch and goes on steering the tunnels; for the emergency return press «Give control back to GL» on the page.',
        'Автоматический возврат VPN в GL не выполнен: ни одна копия настроек GL не читается. Модуль держит Kill Switch и продолжает вести туннели; для аварийного возврата нажмите «Вернуть управление GL» на странице.'),
    'gl-hold':("VPN is handed back to GL (reason: %(reason)s), but the module keeps its network block until GL's own VPN is confirmed (setting «Hold the block until GL's VPN»): until then the network has no internet, nothing goes out directly. If GL's VPN does not come up, check the GL VPN page or press «Remove the block» on the page.",
        'VPN возвращён GL (причина: %(reason)s), но блокировка сети модуля остаётся до подтверждения собственного VPN GL (настройка «Держать блокировку до VPN GL»): до тех пор у сети нет интернета, напрямую ничего не идёт. Если VPN GL не поднимается — проверьте страницу VPN в GL или нажмите «Снять блокировку» на странице.'),
    'all-dead':('What is happening:\n• If the other protocol answers, the pair moves to it by itself.\n• If nobody answers, there is no internet: the Kill Switch holds the network (nothing goes around the VPN) and the module keeps trying the servers by itself.\nThis message is late: Telegram works only through the VPN and waited until a server answered again.',
        'Что происходит:\n• Если отвечает другой протокол — пара сама перейдёт на него.\n• Если не отвечает никто — интернета нет: Kill Switch держит сеть (мимо VPN ничего не идёт), а модуль сам продолжает перебор серверов.\nСообщение пришло с задержкой: Telegram работает только через VPN и дождался, пока сервер снова ответит.'),
    'all-dead-end':('A VPN server answers again: the tunnel carries the traffic, the network has internet through the VPN again.',
        'VPN-сервер снова отвечает: туннель везёт трафик, у сети снова есть интернет через VPN.'),
    'return-failed':('The automatic return of VPN to GL did not finish (reason: %(reason)s): GL did not confirm its VPN route in time, the module took the tunnels back and keeps the Kill Switch. After three failed returns in a row the automatic returns pause for 30 minutes. To hand VPN to GL now press «Give control back to GL» on the page.',
        'Автоматический возврат VPN в GL не завершился (причина: %(reason)s): GL не подтвердил маршрут своего VPN вовремя, модуль снова ведёт туннели и держит Kill Switch. После трёх неудачных возвратов подряд автоматические возвраты приостанавливаются на 30 минут. Чтобы отдать VPN GL сейчас — «Вернуть управление GL» на странице.'),
    'crash-loop':('The «Own VPN» daemon kept crashing right after its start and the system stopped restarting it: the watchdog hands VPN back to GL. If that return does not finish, the watchdog starts the daemon again (at most 3 times per hour) so the tunnels under the Kill Switch are not left without control. Please pass the journal to the developer.',
        'Демон «Свой VPN» падал сразу после запуска, и система перестала его перезапускать: сторож возвращает VPN в GL. Если возврат не завершится, сторож снова запускает демон (не чаще 3 раз в час), чтобы туннели под Kill Switch не остались без управления. Передайте журнал разработчику.'),
    'rearm':('The return to GL did not finish and the «Own VPN» daemon was not running: the watchdog started the module service again (start %(reason)s of at most 3 per hour). The Kill Switch stayed in place all the time.',
        'Возврат в GL не завершился, а демон «Свой VPN» не работал: сторож снова запустил службу модуля (запуск %(reason)s, не больше 3 в час). Kill Switch всё это время оставался на месте.'),
    'flash':('The walk memory on the router flash is %(reason)s. The work goes on from RAM, nothing is lost now; after a reboot the walk may start anew. If this repeats, check the free space and the flash of the router.',
        'Память перебора на флеше роутера %(reason)s. Работа продолжается из RAM, сейчас ничего не потеряно; после перезагрузки перебор может начаться заново. Если повторяется — проверьте свободное место и флеш роутера.'),
    'gl-retaken-fail':('GL took back a part of its VPN machinery (%(reason)s) and the module could not switch it off again; it retries every minute. If you switched VPN on in the GL pages yourself, press «Give control back to GL».',
        'GL вернул себе часть своей VPN-механики (%(reason)s), и модуль не смог снова её выключить; повторяет раз в минуту. Если вы сами включили VPN на страницах GL — нажмите «Вернуть управление GL».'),
    'safety-stop':('A safety rule stopped an action (%(reason)s): the network stays protected, nothing goes around the VPN. Details are on the page «Stops».',
        'Правило безопасности остановило действие (%(reason)s): сеть остаётся защищённой, мимо VPN ничего не идёт. Подробности — на странице «Остановки».'),
    'gl-hold-end':('The network block of the module is removed (%(reason)s). The return of control to GL is complete.',
        'Блокировка сети модуля снята (%(reason)s). Возврат управления GL завершён.'),
    'enable-failed':("Enabling «Own VPN» was cancelled: no WireGuard server of the pair answered, and the pair's OpenVPN (when the pair has one) did not connect within the enable window either (what was tried is in the journal, code VPN-OWN-366). VPN stays with GL or is given back to it; nothing went out directly. Press «Enable» again later or check the servers.",  # a12-98 (stand -97: the enable gave up silently); a12-102: + the OpenVPN try
        'Включение «Свой VPN» отменено: ни один сервер WireGuard пары не ответил, а OpenVPN пары (если он есть) тоже не подключился за время включения (что пробовалось - в журнале, код VPN-OWN-366). VPN остаётся у GL или возвращён ему; напрямую ничего не выходило. Нажмите «Включить» позже или проверьте серверы.'),
    'gl-hold-raise':("The return to GL is waiting: the module's network block stays (no direct internet) until GL's own VPN answers. The module raises GL's VPN again by itself every 2 minutes; there is no time limit. If GL's VPN does not come up, check the GL VPN page or press «Remove the block» on the page.",  # a12-98 G-02 (VPN-OWN-370)
        'Возврат в GL ждёт: блокировка сети модуля остаётся (напрямую в интернет сеть не выходит), пока не ответит собственный VPN GL. Модуль сам снова поднимает VPN GL каждые 2 минуты, ограничения по времени нет. Если VPN GL не поднимается — проверьте страницу VPN в GL или нажмите «Снять блокировку» на странице.'),
    'boot':('The internet through «Own VPN» is back after the router boot (the first probe through the carrier of the pair answered).',  # a12-108 tg (VPN-OWN-491)
        'Интернет через «Свой VPN» после загрузки роутера восстановлен (первая проверка через канал-носитель пары прошла).'),
    'power-cut':('A power loss (or a reboot) cut a transition of «Own VPN» (the transition journal on the router flash kept its start); after the power came back the module %(reason)s. The record stays in the transition journal on the page, marked «cut by a power loss».',  # a12-103 flash (VPN-OWN-380)
        'Отключение питания (или перезагрузка) прервало переход «Свой VPN» (журнал переходов на флеше роутера сохранил его начало); после включения модуль %(reason)s. Запись осталась в журнале переходов на странице с отметкой «прервано отключением питания».'),
    'flash-ro':('The router flash became read-only (%(reason)s): the filesystem of the router is damaged. «Own VPN» keeps running from memory and nothing goes direct past the VPN: with the mode on the Kill Switch and the tunnels stay and the servers are still walked; after a power cut during an enable or a return the network waits without internet until the VPN of GL answers, then the module lifts its block in memory if it took nothing of GL (else the block stays until the flash is repaired). Settings cannot be saved, the return of control to GL and the enable are refused until the flash is repaired (code VPN-OWN-389). Repair: reflash the same firmware keeping the settings (no factory reset); the steps are in the error database (VPN-OWN-388).',  # a12-107 (VPN-OWN-388)
        'Флеш роутера стал доступен только для чтения (%(reason)s): файловая система роутера повреждена. «Свой VPN» продолжает работать из памяти, напрямую мимо VPN ничего не идёт: при включённом режиме Kill Switch и туннели остаются и перебор серверов идёт; после обрыва питания во время включения или возврата сеть ждёт без интернета, пока не ответит VPN GL, затем модуль снимает свою блокировку в памяти, если ничего не забрал у GL (иначе блокировка остаётся до ремонта флеша). Сохранить настройки нельзя, возврат управления GL и включение отклоняются, пока флеш не исправлен (код VPN-OWN-389). Ремонт: перезаписать ту же прошивку с сохранением настроек (без сброса к заводским); шаги - в базе ошибок (VPN-OWN-388).'),
    'usb-absent':('The «Logs on a USB stick» of «Own VPN» are switched on, but no USB stick has worked for more than 6 hours (VPN-OWN-409 (005-015-409): the chosen stick is missing, full or failing). The logs are written to the router only, VPN works as usual. Plug a stick in or replace it, or switch «Logs on a USB stick» off; the reason is in the line «Logs» of the settings. This reminder comes at most once a day.',
        '«Журналы на USB-флешку» модуля «Свой VPN» включены, но ни одна флешка не работает уже больше 6 часов (VPN-OWN-409 (005-015-409): выбранной флешки нет, она заполнена или сбоит). Журналы пишутся только в роутер, VPN работает как обычно. Вставьте или замените флешку либо выключите «Журналы на USB-флешку»; причина видна в строке «Журналы» в настройках. Напоминание приходит не чаще раза в сутки.'),
    'usb-lost':('The USB stick with the «Own VPN» logs stopped working (%(reason)s). The logs go to the router at once, VPN works as usual. The module checks the stick again by itself (after 15 s, 60 s, then every 5 minutes, and at once when it is plugged in again) and tells when it works again. Check the stick, the USB port and the power.',  # a12-109 (VPN-OWN-397 / VPN-OWN-494)
        'USB-флешка с журналами «Свой VPN» перестала работать (%(reason)s). Журналы сразу пишутся в роутер, VPN работает как обычно. Модуль сам проверяет флешку снова (через 15 с, 60 с, затем каждые 5 минут и сразу после повторной вставки) и сообщит, когда она снова заработает. Проверьте флешку, USB-порт и питание.'),
    "flash-wear":("The router flash wear reached %(reason)s of its estimated endurance: the most worn block of the flash (the UBI erase counters) against the erase cycles set on the page (30 000 by default, an estimate); UBI spreads the wear over all blocks. The router works as before. Keep the logs on a USB stick (fewer writes to the router) and plan a spare router when it reaches 90 %.",
        "Износ флеш-памяти роутера достиг %(reason)s от оценочного ресурса: самый изношенный блок флеш-памяти (счётчики стираний UBI) против числа циклов стирания из настроек (по умолчанию 30 000, оценка); UBI распределяет износ по всем блокам. Роутер работает как раньше. Держите журналы на USB-флешке (меньше записей в роутер) и подготовьте запасной роутер, когда износ дойдёт до 90 %."),  # a12-111 wear
    "provider":("The network moved to the reserve VPN provider (%(reason)s). The kill switch was never lifted: nothing went around the VPN. The main provider is tested all the time; the network goes back to it by itself once its server answers steadily (2 minutes by default).",
        "Сеть перешла на резервного VPN-провайдера (%(reason)s). Kill Switch не снимался ни на миг: мимо VPN ничего не шло. Основной провайдер проверяется постоянно; сеть вернётся на него сама, когда его сервер стабильно ответит (по умолчанию 2 минуты)."),  # a12-111 item 31
    "provider-bridge":("There was no internet for 3 minutes while every server of the main VPN provider was still being tried: the network goes through the kept-up reserve provider for now (the reserve as a bridge). The walk of the main provider goes on behind it; a live server found - the network goes back at once.",
        "Интернета не было 3 минуты, а перебор серверов основного VPN-провайдера ещё шёл: сеть пока идёт через поднятый резервный провайдер (резерв как мост). Перебор основного продолжается за ним; нашёлся живой сервер - сеть сразу вернётся."),  # a12-111 item 31
    "provider-return":("The network is back on the main VPN provider (%(reason)s). The reserve provider stays up without your traffic, ready again.",
        "Сеть вернулась на основного VPN-провайдера (%(reason)s). Резервный провайдер остаётся поднятым без вашего трафика и снова готов."),  # a12-111 item 31
    "provider-flap":("The main VPN provider failed again right after the return: the network is on the reserve provider again at once. The next way back waits twice as long for steady answers.",
        "Основной VPN-провайдер снова упал сразу после возврата: сеть сразу снова на резервном провайдере. Следующий возврат ждёт устойчивых ответов вдвое дольше."),  # a12-111 item 31
    "provider-dead":("Neither the main nor the reserve VPN provider answers: the network waits without internet - never directly, the kill switch holds it. Both are tested all the time; the first one to answer takes the network at once.",
        "Не отвечает ни основной, ни резервный VPN-провайдер: сеть ждёт без интернета - никогда напрямую, её держит Kill Switch. Оба проверяются постоянно; первый ответивший сразу возьмёт сеть."),  # a12-111 item 31
    "ovpn-sessions":('«Own VPN»: an OpenVPN account needs more simultaneous sessions than allowed (%(reason)s): the pair carries first, the other lines wait without internet (the kill switch). Raise the account\'s «Simultaneous OpenVPN sessions» on the page «Servers and lines» if the provider plan allows it, or move the line to WireGuard.',
        '«Свой VPN»: аккаунту OpenVPN нужно больше одновременных сессий, чем разрешено (%(reason)s): сначала несёт пара, остальные линии ждут без интернета (Kill Switch). Увеличьте у аккаунта «Одновременных сессий OpenVPN» на странице «Серверы и линии», если тариф поставщика позволяет, или переведите линию на WireGuard.'),  # a12-111 onesession (VPN-OWN-587)
    "provider-limit":("The reserve VPN provider refused the connection: the account's connection limit is reached (it is connected elsewhere, for example from a phone). The reserve's logins pause. Do not use this account on other devices: the reserve needs its one connection.",
        "Резервный VPN-провайдер отказал в подключении: достигнут предел подключений аккаунта (он подключён где-то ещё, например с телефона). Входы резерва на паузе. Не используйте этот аккаунт на других устройствах: резерву нужно его единственное подключение."),  # a12-111 item 31
    "provider-off":("You switched the reserve VPN provider off while it carried the network: it was released at once. The network is on the main provider, or waits for it without internet (the kill switch).",
        "Вы выключили резервного VPN-провайдера, пока он нёс сеть: он отпущен сразу. Сеть на основном провайдере или ждёт его без интернета (Kill Switch)."),  # a12-111 item 31
    "dns-restart":("DNS watchdog: the router DNS server (dnsmasq) did not answer for about 1.5 minutes while the VPN worked - the module restarted it. Sites should open again in a few seconds. Nothing to do.",
        "DNS-сторож: DNS-сервер роутера (dnsmasq) не отвечал около 1,5 минуты, хотя VPN работал, - модуль перезапустил его. Сайты должны снова открываться через несколько секунд. Делать ничего не нужно."),  # a12-111 rc4 DNS watchdog (VPN-OWN-694)
    "dns-no-help":("DNS watchdog: the restart of the router DNS did not help - it still does not answer. It is not restarted again until it answers once. If sites do not open, reboot the router.",
        "DNS-сторож: перезапуск DNS роутера не помог - он по-прежнему не отвечает. Больше он не перезапускается, пока не ответит хотя бы раз. Если сайты не открываются, перезагрузите роутер."),  # a12-111 rc4 DNS watchdog (VPN-OWN-695)
    "dns-paused":("DNS watchdog paused: the router DNS still does not answer after 3 restarts in an hour; no more restarts this hour. Reboot the router; if it repeats, switch «DNS watchdog» off in the settings and write to support.",
        "DNS-сторож на паузе: DNS роутера не отвечает и после 3 перезапусков за час; в этот час перезапусков больше не будет. Перезагрузите роутер; если повторяется - выключите «DNS-сторож» в настройках и напишите в поддержку."),  # a12-111 rc4 DNS watchdog (VPN-OWN-696)
    "autopool":("Provider auto-pool: the module refreshed its NordVPN servers of the cities and protocols you use (%(reason)s: added / removed - dead or retired by NordVPN). They are walked after your servers; GL is not changed. Nothing to do.",
        "Автопул провайдера: модуль обновил свои серверы NordVPN для городов и протоколов, которыми вы пользуетесь (%(reason)s: добавлено / убрано - мёртвые или выведенные NordVPN). Они идут в перебор после ваших серверов; GL не меняется. Делать ничего не нужно."),  # a12-111 nordpool (VPN-OWN-684)
    "provider-hold":("The reserve VPN provider is not used: «hold the country» is on (%(reason)s) and the reserve has no server there. The network waits for a server of that country.",
        "Резервный VPN-провайдер не используется: включено «Держать страну» (%(reason)s), а у резерва там нет сервера. Сеть ждёт сервер этой страны."),  # a12-111 item 31
    "flash-bad":("The router flash has more bad blocks: UBI took replacement blocks from its reserve. The router works as before; if it repeats, the flash is getting old - keep the logs on a USB stick and plan a spare router.",
        "На флеш-памяти роутера стало больше плохих блоков: UBI взял замену из резерва. Роутер работает как раньше; если это повторяется, флеш-память стареет — держите журналы на USB-флешке и подготовьте запасной роутер."),  # a12-111 wear
    'usb-back':('The USB stick with the «Own VPN» logs works again: the write test passed, the logs go to it again.',  # a12-109 (VPN-OWN-492)
        'USB-флешка с журналами «Свой VPN» снова работает: проверка записи прошла, журналы снова пишутся на неё.'),
    'usb-unknown':('An unknown USB stick is plugged into the router: «Own VPN» does not write its logs to it until you choose on the page «Settings» («Use this stick» or «Do not use»). The logs go to the router meanwhile, VPN works as usual.',  # 30.11 a12-110 (VPN-OWN-413)
        'В роутер вставлена неизвестная USB-флешка: «Свой VPN» не пишет на неё журналы, пока вы не выберете на странице «Настройки» («Использовать эту флешку» или «Не использовать»). Журналы пока пишутся в роутер, VPN работает как обычно.'),
    'quality':('The «Own VPN» tunnel %(reason)s is alive, but its quality is bad: the losses or the latency are above the threshold. With the setting «Change the server on bad quality» on, the module walks to another server by the golden rule (never outside the VPN); otherwise it only reports. The details are in the journal.',
        'Туннель «Свой VPN» %(reason)s жив, но качество плохое: потери или задержка выше порога. При включённой настройке «Менять сервер при плохом качестве» модуль переходит на другой сервер по золотому правилу (никогда мимо VPN); иначе только сообщает. Подробности — в журнале.'),  # a12-110
    'slow':('The «Own VPN» tunnel %(reason)s answers the ping, but almost no traffic passes (the speed check through the tunnel, twice in a row). This counts as a server failure: the module moves this tunnel to its next server by the golden rule when one is left to try (never outside the VPN). The details are in the journal.',
        'Туннель «Свой VPN» %(reason)s отвечает на пинг, но трафик почти не идёт (проверка скорости через туннель, дважды подряд). Это засчитано как отказ сервера: модуль переводит туннель на следующий сервер по золотому правилу, если есть ещё не проверенный (никогда мимо VPN). Подробности — в журнале.'),  # a12-110; critic -110 M-3: no promise beyond the golden rule
    'slow-held':('The «Own VPN» tunnel %(reason)s answers the ping, but almost no traffic passes (the speed check through the tunnel, twice in a row). The server was NOT changed: the hourly limit of server changes by quality / speed signals is spent (setting «Quality and speed failure signals per hour», VPN-OWN-525). The tunnel keeps carrying; the next check decides again.',
        'Туннель «Свой VPN» %(reason)s отвечает на пинг, но трафик почти не идёт (проверка скорости через туннель, дважды подряд). Сервер НЕ менялся: часовой лимит смен сервера по сигналам качества и скорости исчерпан (настройка «Сигналов отказа по качеству и скорости в час», VPN-OWN-525). Туннель продолжает работать; следующая проверка решит заново.'),  # critic -110 M-3: the signal was held (signal=held)
    'alert-sum':('The Telegram limit folded %(reason)s «Own VPN» notices of the last hour (setting «Telegram notices per hour»; the safety notices are never held). The journal keeps every event. Codes and counts:',
        'Лимит Telegram свернул %(reason)s уведомлений «Свой VPN» за последний час (настройка «Уведомлений Telegram в час»; уведомления безопасности не задерживаются). Журнал хранит каждое событие. Коды и число повторов:'),  # a12-110: + quality, slow, alert-sum  # a12-107 usb (matrix M-001, VPN-OWN-409)
    "usb-ask":("A new or another USB stick is plugged into the router: %(stick)s. «Own VPN» does not write to it until you decide. Use it? REPLY to THIS message (Reply) with your stick PIN (4 digits) to use it, or «no» to refuse it. Only a reply to this message counts, within one hour; every message with a PIN is deleted from the chat. You can also decide on the page «Settings › USB stick».",
        "В роутер вставлена новая или другая USB-флешка: %(stick)s. «Свой VPN» не пишет на неё, пока вы не решите. Использовать её? ОТВЕТЬТЕ на ЭТО сообщение (Ответить) PIN-кодом флешки (4 цифры) - использовать, или «нет» - не использовать. Принимается только ответ на это сообщение, в течение часа; каждое сообщение с PIN-кодом удаляется из чата. Решить можно и на странице «Настройки › Флешка»."),  # a12-111 stick
    "usb-answer":("Your answer about the USB stick: %(reason)s.",
        "Ваш ответ о USB-флешке: %(reason)s."),  # a12-111 stick
    "pin-reset":("The one-time code to reset the stick PIN: %(code)s. Type it on the page «Settings › USB stick» together with the new PIN within 15 minutes; it works once. If you did not ask for it, ignore this message: the PIN stays as it is.",
        "Одноразовый код сброса PIN-кода флешки: %(code)s. Введите его на странице «Настройки › Флешка» вместе с новым PIN-кодом в течение 15 минут; код действует один раз. Если вы его не запрашивали - не обращайте внимания: PIN-код не изменится."),  # a12-111 stick
    "pin-set":("The stick PIN on the router was %(reason)s. If it was not you, set a new PIN on the page «Settings › USB stick» and check who has access to the router page.",
        "PIN-код флешки на роутере %(reason)s. Если это были не вы - задайте новый PIN-код на странице «Настройки › Флешка» и проверьте, у кого есть доступ к странице роутера."),  # a12-111 stick
    "pin-locked":("Too many wrong stick PINs (%(reason)s): the stick actions are paused for 15 minutes, every next pause twice as long, up to 6 hours. VPN works as usual. If it was not you, check who has access to the router page.",
        "Слишком много неверных PIN-кодов флешки (%(reason)s): действия с флешкой на паузе 15 минут, каждая следующая пауза вдвое дольше, до 6 часов. VPN работает как обычно. Если это были не вы - проверьте, у кого есть доступ к странице роутера."),  # a12-111 stick
    "usb-swapped":("The USB stick in use was replaced while the router worked: «Own VPN» stopped writing to it at once; the logs go to the router, VPN and the network are not touched. The new stick waits for your decision.",
        "USB-флешку заменили во время работы роутера: «Свой VPN» сразу перестал на неё писать; журналы пишутся в роутер, VPN и сеть не затронуты. Новая флешка ждёт вашего решения."),  # a12-111 stick
    "trust-mode":("The stick trust mode is now %(reason)s.",
        "Режим доверия к флешкам теперь: %(reason)s."),  # a12-111 stick
    "tg-foreign":("Someone wrote to your bot from another chat: the message was not taken as a command (the module listens only to your own chat).",
        "Вашему боту написали из чужого чата: сообщение не принято как команда (модуль слушает только ваш чат)."),  # a12-111 stick
    "usb-trust-auto":("A USB stick with the trust mark of this router was plugged in again and is used (trust mode A).",
        "Снова вставлена USB-флешка с меткой доверия этого роутера - она используется (режим доверия A)."),  # a12-111 stick
    'update':('A new version of HomenS.AI Auto VPN is available: %(version)s (channel: %(reason)s). Nothing is installed by itself: on the page the news line shows «Update to …» - a window with the changes, the SHA-256, the signature state and the link; installing needs your own confirmation.',  # a12-110 news (VPN-OWN-497; version = the item's ver)
        'Доступна новая версия HomenS.AI Auto VPN: %(version)s (канал: %(reason)s). Сама ничего не устанавливается: на странице в строке новостей кнопка «Обновить до …» открывает окно с изменениями, SHA-256, состоянием подписи и ссылкой; установка только после вашего подтверждения.')}  # a12-107 usb (matrix M-001, VPN-OWN-409)
# a12-111 rc2 (owner 01.12.2026 «ТОЛЬКО когда исчезает интернет»): the internet-loss notice of the module. The real text is built by
# tg_own.netloss_lines (ownvpn_netloss_text); this short text is only the fallback when that cannot be built. Lua twin: the same entry.
OWNVPN_TEXT['net-loss']=('The internet was lost and came back. The details of this loss could not be read now; the journal on the page and on the stick holds them (VPN-OWN-669, VPN-OWN-670).',
                         'Интернет пропадал и вернулся. Подробности этой пропажи сейчас не прочитать; они есть в журнале на странице и на флешке (VPN-OWN-669, VPN-OWN-670).')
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
            'watchdog':('the watchdog found the module daemon silent or gone','сторож нашёл демон модуля молчащим или пропавшим'),
            'watchdog-crashloop':('the module daemon kept crashing right after its start','демон модуля падал сразу после запуска'),
            'watchdog-enabling':('the watchdog found an interrupted enable','сторож нашёл прерванное включение'),
            'watchdog-restoring':('the watchdog found an interrupted return','сторож нашёл прерванный возврат'),
            'watchdog-unknown':('the watchdog found an unreadable mode','сторож нашёл нечитаемый режим'),
            'boot-enabling':('a reboot interrupted the enable','перезагрузка прервала включение'),
            'boot-restoring':('a reboot interrupted the return','перезагрузка прервала возврат'),
            'boot-unknown':('the mode could not be read after a reboot','после перезагрузки режим не читается'),
            'all-dead-setting':('all servers were silent and the setting hands VPN to GL then','все серверы молчали, а настройка велит тогда отдать VPN GL'),
            'boot-gate':('the board, firmware or readiness check failed at the boot','при загрузке не пройдена проверка платы, прошивки или готовности'),
            'tick-gate':('the board, firmware or readiness check failed','не пройдена проверка платы, прошивки или готовности'),
            'boot-no-model':('the module tunnel settings could not be read at the boot','при загрузке не читаются настройки туннелей модуля'),
            'tick-no-model':('the module tunnel settings could not be read','не читаются настройки туннелей модуля'),
            'enable-daemon-dead':('the module daemon did not start at the enable','демон модуля не запустился при включении'),
            'enable-gl-off-failed':('the GL VPN could not be switched off at the enable','VPN GL не удалось выключить при включении')}
OWNVPN_WHY_ELSE=('a failure of the module','сбой модуля')
OWNVPN_WORDS={"provider:walk":("every live server of both protocols of the main provider was tried","у основного испробованы все живые серверы обоих протоколов"),"provider:test":("both providers were dead and the reserve answered first","оба провайдера не отвечали, резерв ответил первым"),"provider:from-bridge":("the bridge became a full move: the main provider is tried through","мост стал полным переходом: основной перебран весь"),"provider:owner":("your choice","ваш выбор"),"provider:flap":("the main provider failed right after the return","основной упал сразу после возврата"),"provider-return:steady":("its server answered steadily","его сервер стабильно отвечал"),"provider-return:bridge":("a live server of it was found behind the bridge","за мостом нашёлся его живой сервер"),"provider-return:reserve-dead":("the reserve stopped answering and the main one already answered","резерв перестал отвечать, а основной уже отвечал"),"provider-return:dark":("the main one answered first","основной ответил первым"),"provider-return:owner":("your choice","ваш выбор"),"provider-return:hold":("«hold the country» was switched on","включено «Держать страну»"),'fw-incompatible:board':('the router board is not in the list','платы роутера нет в списке'),
              'fw-incompatible:firmware':('this GL firmware version is not in the list','этой версии прошивки GL нет в списке'),
              'fw-incompatible:vpn-client':('the GL VPN client script differs from the verified one','скрипт VPN-клиента GL отличается от проверенного'),
              'fw-incompatible:tools':('wg, nft or the WireGuard protocol is missing','нет wg, nft или протокола WireGuard'),
              'fw-incompatible:unread':('a firmware fact could not be read','не удалось прочитать данные прошивки'),
              'fw-upgrade:module':('«Own VPN» gave VPN control back to GL; the new firmware booted with the GL VPN','«Свой VPN» вернул управление VPN GL; новая прошивка загрузилась с VPN GL'),
              'fw-upgrade:hold':('«Own VPN» gave VPN control back to GL and kept its block until the GL VPN answered','«Свой VPN» вернул управление VPN GL и держал блокировку до ответа VPN GL'),
              'fw-upgrade:shell':('the GL VPN settings were written back from the kept copy; the new firmware booted with the GL VPN','настройки VPN GL записаны обратно из сохранённой копии; новая прошивка загрузилась с VPN GL'),
              'fw-upgrade:off':('«Own VPN» was off, GL ran VPN as before','«Свой VPN» был выключен, VPN вёл GL как раньше'),
              'fw-upgrade:failed-timeout':('the return to GL did not finish in time; at the first boot the kept service gave the GL VPN settings back from the kept copy or kept the network without internet','возврат в GL не уложился во время; при первой загрузке сохранённая служба вернула настройки VPN GL из копии или держала сеть без интернета'),
              'fw-upgrade:failed-failed':('the return to GL failed; at the first boot the kept service gave the GL VPN settings back from the kept copy or kept the network without internet','возврат в GL не удался; при первой загрузке сохранённая служба вернула настройки VPN GL из копии или держала сеть без интернета'),
              'flash:damaged':('damaged (it cannot be read)','повреждена (не читается)'),
              'flash:write-failed':('not written (the flash refused the write)','не записана (флеш не принял запись)'),
              'gl-hold-end:confirmed':("GL's own VPN answered",'VPN GL ответил'),
              'gl-hold-end:released':('removed by the owner without a confirmed GL VPN','снята владельцем без подтверждённого VPN GL'),
              'gl-retaken-fail:hotplug':('the GL VPN switching script','скрипт переключения VPN GL'),
              'gl-retaken-fail:links':('the GL VPN client autostart','автозапуск VPN-клиента GL'),
              'gl-retaken-fail:auto':('the autostart of a GL client','автозапуск клиента GL'),
              'gl-retaken-fail:clients':('a GL client that came up','поднятый клиент GL'),
              'gl-retaken-fail:rules':('the GL VPN rules','правила VPN GL'),
              'gl-retaken-fail:rtp':('the GL routing rules','правила маршрутизации GL'),
              'gl-retaken-fail:marker':('the GL boot marker','метка запуска GL'),
              'gl-retaken-fail:hooks':('the GL VPN firewall hooks','перехваты VPN GL в сетевом экране'),
              'gl-retaken-fail:fwrule':('a GL VPN firewall rule','правило сетевого экрана VPN GL'),
              'gl-retaken-fail:cron':('a GL scheduled job','задание GL по расписанию'),
              'gl-retaken-fail:services':('a GL VPN service','служба VPN GL'),
              'gl-retaken-fail:leftovers':('DNS leftovers of a GL client','остатки DNS клиента GL'),
              'safety-stop:no-leak':('no traffic around the VPN','нет трафика мимо VPN'),
              'safety-stop:restore-rollback':('the rollback of a return to GL that GL did not confirm','откат возврата в GL, который GL не подтвердил'),
              'safety-stop:gate-confirm':('the board, firmware and readiness check','проверка платы, прошивки и готовности'),
              'power-cut:return-gl':('finished the return of control to GL (an interrupted enable or return goes back to GL)','довёл возврат управления GL (прерванное включение или возврат откатываются к GL)'),
              'power-cut:continue':('brought «Own VPN» up again from the state kept on flash and goes on from where it stopped','снова поднял «Свой VPN» из состояния на флеше и продолжает с того места, где остановился'),
              'power-cut:none':('found the mode off: GL works as before','нашёл режим выключенным: GL работает как раньше'),
              'power-cut:unknown':('could not read the mode and keeps its network block','не смог прочитать режим и держит блокировку сети'),
              'power-cut:later':('found it later, not at the boot','нашёл его позже, не при загрузке'),  # a12-103 flash: + power-cut
              'flash-ro:mount':('the mount table shows /overlay read-only','таблица монтирования показывает /overlay только для чтения'),
              'flash-ro:marker':('another process of the module found it','обнаружил другой процесс модуля'),
              'flash-ro:write':('a write was refused with error 30','запись отклонена с ошибкой 30'),
              'flash-ro:rename':('a rename was refused with error 30','переименование отклонено с ошибкой 30'),
              'flash-ro:remove':('a removal was refused with error 30','удаление отклонено с ошибкой 30'),
              'flash-ro:tick':('the daemon met error 30 while working','демон получил ошибку 30 в работе'),
              'flash-ro:boot':('the daemon met error 30 at its start','демон получил ошибку 30 при запуске'),  # a12-107
              'usb-lost:gone':('the stick left the system: pulled out, a loose contact or not enough power','флешка пропала из системы: вынута, отошёл контакт или не хватило питания'),
              'usb-lost:offline':('the kernel took the stick offline','ядро отключило флешку'),
              'usb-lost:io':('the test write or read of the watchdog failed','проверочная запись или чтение сторожа не прошли'),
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
