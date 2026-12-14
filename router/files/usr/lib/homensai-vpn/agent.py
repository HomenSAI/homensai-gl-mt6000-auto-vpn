#!/usr/bin/python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""OpenWrt monitor alpha. No route/firewall/VPN write commands exist here."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import fcntl
import hashlib
import http.client
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import signal
import socket
import ssl
import struct
import subprocess
import sys
import time
from threading import Thread, local
from probe_deadline import DeadlineSocket, HTTP_SECONDS, DENSE_HTTP_SECONDS, remaining
import plain_openwrt
import takeover_journal
MONITOR_HTTP_SECONDS = HTTP_SECONDS  # DENSE_HTTP_SECONDS during a dense confirmation (set per pass)

VERSION = '2.1.0-alpha13'
RUNTIME = Path('/var/run/homensai-vpn')
PERSIST = Path('/etc/homensai-vpn')
OWN_MODE_FILE = '/etc/homensai-ov/mode.json'


def own_vpn_owns_tunnels():
    """Owner 23.11 (stage V part A): while the own VPN module runs the tunnels (mode on / enabling / restoring) the product must not
    rewrite GL's /etc/vpn_profiles.d/profile* (server_pick's re-sort and hand-off): the module is the only owner. Lua twin: monitor.lua."""
    # A81-10 + the open item: a damaged / unknown mode file, or a missing one next to a takeover mark, is the module's side too (never
    # «not ours»): the one truth table auto_control.own_vpn_state (= the module's ov_mode.owner)
    from auto_control import own_vpn_state
    return own_vpn_state(OWN_MODE_FILE)!='off'
INVENTORY = '/usr/lib/homensai-vpn/inventory.lua'
SAFE = re.compile(r'^[A-Za-z0-9_.:-]{1,96}$')
SO_MARK = getattr(socket, 'SO_MARK', 36)
SO_BINDTODEVICE = getattr(socket, 'SO_BINDTODEVICE', 25)
TERMS_VERSION = '2'  # operational terms v2; regenerate immutable LuCI assets before packaging
STOP = False
EXIT_SEEN = {}
EXIT_CONTEXT = local()


PACKAGE_CONTROL = Path('/usr/lib/opkg/info/homensai-auto-vpn.control')


def package_version(control=None):
    """Installed package version from opkg's control file; None when unknown (never guessed)."""
    try:
        control = control or PACKAGE_CONTROL
        if control.is_symlink() or control.stat().st_size > 8192:
            return None
        for line in control.read_text(encoding='utf-8', errors='replace').splitlines():
            if line.startswith('Version: '):
                value = line[9:].strip()
                return value if re.fullmatch(r'[0-9A-Za-z.+~_-]{1,48}', value) else None
    except OSError:
        return None
    return None


def remember_exit(device, body):
    """Cloudflare trace reports the address the destination sees; keep a global IPv4 only."""
    for line in body.decode('ascii', 'replace').splitlines():
        if line.startswith('ip='):
            try:
                address = ipaddress.IPv4Address(line[3:].strip())
            except ValueError:
                return
            if address.is_global:
                getattr(EXIT_CONTEXT,'sink',EXIT_SEEN)[device] = str(address)
            return


def command(args, timeout=5):
    result = takeover_journal.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  timeout=timeout, check=True)  # a12-41: journaled only with the gate on
    if len(result.stdout) > 2 * 1024 * 1024:
        raise ValueError('oversize command response')
    return result.stdout


TELEGRAM_MASK = '…'
MASK_SHAPE = r'(?:[A-Za-z0-9_@-]{2}…[A-Za-z0-9_@-]{2}|…)?'  # what masked_destination can return


def masked_destination(chat):
    """The Telegram destination as the read-ACL inventory shows it (review F-14; owner decision 07.11.2026): from
    eight characters on its first two and last two characters around '…' ('12…89', '@e…el'), shorter or unusual
    values only '…'. The same rule as inventory.lua; setup_config accepts the mask back as "keep the stored
    destination". Never a valid destination itself (telegram_payload rejects the mask character). The full value
    only through the write-ACL method telegram_destination, after an explicit "show" click on the settings page."""
    if not isinstance(chat, str) or not chat:
        return ''
    head, tail = (chat[:2], chat[-2:]) if len(chat) >= 8 else ('', '')
    if not re.fullmatch(r'[A-Za-z0-9_@-]*', head + tail):
        head = tail = ''
    return head + TELEGRAM_MASK + tail


def inventory():
    data = json.loads(command(['/usr/bin/lua', INVENTORY]))
    # The full Telegram destination never leaves this process through the read ACL, whichever inventory.lua answered.
    settings = data.get('settings')
    if isinstance(settings, dict) and 'telegram_destination' in settings:
        chat = settings['telegram_destination']
        # inventory.lua's mask ('12…89' or '…') stays; an unmasked value is masked here, anything else becomes '…'
        if not isinstance(chat, str) or not re.fullmatch(MASK_SHAPE, chat):
            settings['telegram_destination'] = (masked_destination(chat) if isinstance(chat, str) and TELEGRAM_MASK not in chat
                                                else TELEGRAM_MASK if chat else '')
    # Lua cjson represents an empty table as {}, including empty array fields.
    for key in ('profiles','servers','native_candidates','wan_interfaces'):
        value=data.get(key,[])
        if value=={}:value=[]
        if not isinstance(value,list):raise ValueError('invalid inventory array')
        data[key]=value
    if any(not isinstance(p,dict) for p in data['profiles']):raise ValueError('invalid profile row')
    data['profiles'] = [p for p in data.get('profiles', [])
                        if SAFE.fullmatch(p.get('id', '')) and SAFE.fullmatch(p.get('section', ''))]
    # Inventory is already allowlisted by Lua; this guard also bounds names/amounts.
    for p in data['profiles']:
        p['name'] = str(p.get('name', p['id']))[:64]
        if p.get('interface') and not SAFE.fullmatch(p['interface']):
            p['interface'] = None
    data['profiles'] = data['profiles'][:400]
    return data


def atomic_json(path, value):
    created = not path.parent.exists()  # a12-42 (atomic-json-grandparent): a new directory entry is durable only after its parent is synced
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError('symlink storage refused')
    # A unique, exclusively created temporary file per writer (mode 0600): concurrent writers of the same
    # file cannot truncate each other's data, and a planted symlink is never followed.
    import tempfile
    fd, pending = tempfile.mkstemp(dir=str(path.parent), prefix='.' + path.name + '.', suffix='.pending')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=True, allow_nan=False, separators=(',', ':'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending, str(path))
    except BaseException:
        try:
            os.unlink(pending)
        except OSError:
            pass
        raise
    directory = os.open(str(path.parent), os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    if created:
        try:
            grand = os.open(str(path.parent.parent), os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(grand)
            finally:
                os.close(grand)
        except OSError:
            pass


PENDING_NAME = re.compile(r'\.[A-Za-z0-9_.-]+\.pending')


def sweep_pending(directory, max_age=120, now=None):
    """Remove leftover '.<name>.<x>.pending' files of a write a power cut interrupted (atomic_json and the Lua
    durable.write use this pattern). Only files whose mtime is more than max_age away from now in either
    direction (the router has no battery clock), so a writer running right now keeps its file. Never raises."""
    import stat as file_mode
    now = time.time() if now is None else now
    removed = 0
    try:
        names = os.listdir(str(directory))
    except OSError:
        return 0
    for name in names:
        if not PENDING_NAME.fullmatch(name):
            continue
        path = os.path.join(str(directory), name)
        try:
            info = os.lstat(path)
            if file_mode.S_ISREG(info.st_mode) and abs(now - info.st_mtime) > max_age:
                os.unlink(path)
                removed += 1
        except OSError:
            pass
    if removed:
        try:
            fd = os.open(str(directory), os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        except OSError:
            pass
    return removed


FLOAT_EDGE = 2 ** 1023  # integers above this are checked against the float range


def read_json(path, default=None):
    if path.is_symlink():
        raise ValueError('symlink storage refused')
    try:
        if path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError('oversize state')
        def number(raw):
            value = float(raw)
            if value in (math.inf, -math.inf):
                raise ValueError('nonfinite state number')
            return value
        def pairs(items):
            row = {}
            for key, value in items:
                if key in row:
                    raise ValueError('duplicate state field')
                row[key] = value
            return row
        def constant(raw):
            raise ValueError('nonfinite state number')
        # parse_int=int keeps the C scanner's fast path (an integer is always finite); floats are checked.
        value = json.loads(path.read_text(encoding='utf-8'), parse_int=int,
                           parse_float=number, parse_constant=constant, object_pairs_hook=pairs)
        # Existing schemas use only a few levels. Bound recursive consumers too,
        # including checksums, after decoding without recursively walking here.
        pending = [(iter((value,)), 0)]
        while pending:
            items, depth = pending[-1]
            try:row = next(items)
            except StopIteration:
                pending.pop();continue
            if depth > 64:
                raise ValueError('state nesting limit')
            if isinstance(row, (dict, list)):
                pending.append((iter(row.values() if isinstance(row, dict) else row), depth + 1))
            elif type(row) is int and (row > FLOAT_EDGE or row < -FLOAT_EDGE):
                float(row)  # an integer beyond the float range: OverflowError -> invalid state, as before
        return value
    except FileNotFoundError:
        return default
    except (RecursionError, OverflowError):
        raise ValueError('invalid state JSON') from None


def checksum(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


class Accounting:

    def __init__(self, data=None, _nested=False):
        self.months = data.get('months', {}) if data else {}
        self.days = data.get('days', {}) if data else {}
        self.retention = data.get('retention', {}) if data else {}
        self.wan=Accounting(data['wan'],_nested=True) if not _nested and data and isinstance(data.get('wan'),dict) else None
        self.previous = {}  # Never carry kernel counter baselines across reboot.
        self.gaps = int(data.get('gaps', 0)) if data else 0
        self.quality = data.get('quality', {}) if data else {}
        self.activity = data.get('activity', {}) if data else {}
        self.activity_previous = {}
        from reliability import Reliability
        self.reliability=Reliability(data.get('reliability') if data else None)

    def track_activity(self, rows, now, max_gap=90):
        for item in rows:
            key = item['id']
            profile = self.activity.setdefault(key, {'days': {}, 'last_seen': now})
            profile.update(name=item.get('name', key), protocol=item.get('protocol', 'unknown'))
            code = item.get('code')
            state = ('idle' if not item.get('interface') else 'up' if not code else
                     'down' if code in ('VPN-001', 'VPN-003', 'DNS-001', 'VPN-MTU') else 'unknown')
            previous = self.activity_previous.get(key)
            if previous and now<=previous[0]:
                if now<previous[0]:self.gaps+=1
                continue  # Never move a baseline backwards or double-count time.
            beginning = previous[0] if previous else profile.get('last_seen', now)
            interval_state = previous[1] if previous and 0 < now-beginning <= max_gap else 'unknown'
            cursor = max(beginning, now-self.reliability.detail_days*86400)
            while cursor < now:
                local = datetime.fromtimestamp(cursor)
                tomorrow = local.date()+timedelta(days=1)
                end = min(now, time.mktime((tomorrow.year,tomorrow.month,tomorrow.day,0,0,0,0,0,-1)))
                day = local.strftime('%Y-%m-%d')
                bucket = profile['days'].setdefault(day, {'up':0,'down':0,'idle':0,'unknown':0,'connections':0,'failures':0})
                bucket[interval_state] += end-cursor
                cursor = end
            day = datetime.fromtimestamp(now).strftime('%Y-%m-%d')
            bucket = profile['days'].setdefault(day, {'up':0,'down':0,'idle':0,'unknown':0,'connections':0,'failures':0})
            active = bool(item.get('interface'))
            if previous and 0 < now-previous[0] <= max_gap:
                if active and not previous[2]:
                    bucket['connections'] += 1
                if state == 'down' and previous[1] != 'down':
                    bucket['failures'] += 1
            self.activity_previous[key] = (now, state, active)
            profile['last_seen'] = now
            cutoff = datetime.fromtimestamp(now-self.reliability.detail_days*86400).strftime('%Y-%m-%d')
            profile['days'] = {d:b for d,b in profile['days'].items() if d >= cutoff}
        self.activity = {k:v for k,v in self.activity.items() if v.get('last_seen',0) >= now-self.reliability.detail_days*86400}
        if len(self.activity)>400:
            keep=sorted(self.activity,key=lambda k:self.activity[k]['last_seen'],reverse=True)[:400]
            self.activity={k:self.activity[k] for k in keep}

    def sample(self, device, ifindex, rx, tx, now, max_gap=90):
        if not SAFE.fullmatch(device) or min(rx, tx) < 0:
            raise ValueError('invalid interface counter')
        previous = self.previous.get(device)
        self.previous[device] = (ifindex, rx, tx, now)
        if not previous:
            return
        old_index, old_rx, old_tx, old_time = previous
        if now<=old_time:
            if now==old_time and rx==old_rx and tx==old_tx:
                self.previous[device]=previous;return
            self.previous.pop(device,None);self.gaps+=1;self.note_gap(old_time,now);return
        if old_index != ifindex or rx < old_rx or tx < old_tx or now <= old_time or now-old_time > max_gap:
            self.gaps += 1
            self.note_gap(old_time,now)
            return
        cursor = old_time
        while cursor < now:
            local = datetime.fromtimestamp(cursor)
            year, month = local.year, local.month
            next_year, next_month = (year+1, 1) if month == 12 else (year, month+1)
            boundary = time.mktime((next_year, next_month, 1, 0, 0, 0, 0, 0, -1))
            end = min(now, boundary)
            weight = (end-cursor)/(now-old_time)
            key = '%04d-%02d' % (year, month)
            record = self.months.setdefault(key, {'rx': 0, 'tx': 0, 'seconds': 0, 'boundary_estimated': False})
            record['rx'] += (rx-old_rx)*weight
            record['tx'] += (tx-old_tx)*weight
            record['seconds'] += end-cursor
            if boundary < now:
                record['boundary_estimated'] = True
            cursor = end
        cursor=old_time
        while cursor<now:
            local=datetime.fromtimestamp(cursor);tomorrow=local.date()+timedelta(days=1)
            boundary=time.mktime((tomorrow.year,tomorrow.month,tomorrow.day,0,0,0,0,0,-1))
            end=min(now,boundary);weight=(end-cursor)/(now-old_time);key=local.strftime('%Y-%m-%d')
            record=self.days.setdefault(key,{'rx':0,'tx':0,'seconds':0,'boundary_estimated':False,'gaps':0,'observed':False})
            record.update(observed=True,first_sample=min(record.get('first_sample',cursor),cursor),last_sample=max(record.get('last_sample',end),end))
            record['rx']+=(rx-old_rx)*weight;record['tx']+=(tx-old_tx)*weight;record['seconds']+=end-cursor
            if boundary<now:record['boundary_estimated']=True
            cursor=end
        for key in sorted(self.days)[:-400]:del self.days[key]
        current_month=datetime.fromtimestamp(now).strftime('%Y-%m')
        others=[key for key in sorted(self.months) if key!=current_month]
        keep=17 if current_month in self.months else 18
        for key in others[:-keep]:del self.months[key]

    def note_gap(self,start,end):
        # No traffic is invented for missing intervals; gap-only days are unobserved.
        cursor=min(start,end);finish=max(start,end)
        cursor=max(cursor,finish-400*86400)
        while True:
            local=datetime.fromtimestamp(cursor);key=local.strftime('%Y-%m-%d')
            row=self.days.setdefault(key,{'rx':0,'tx':0,'seconds':0,'boundary_estimated':False,'gaps':0,'observed':False})
            row['gaps']=row.get('gaps',0)+1
            tomorrow=local.date()+timedelta(days=1)
            boundary=time.mktime((tomorrow.year,tomorrow.month,tomorrow.day,0,0,0,0,0,-1))
            if boundary>=finish:break
            cursor=boundary
        for key in sorted(self.days)[:-400]:del self.days[key]

    def compact(self,limit=3*1024*1024):
        while len(json.dumps(self.export(),ensure_ascii=True).encode())>limit:
            buckets=sorted((int(key),profile,key) for profile,value in self.quality.items() for key in value.get('buckets',{}))
            if buckets:
                take=max(1,len(buckets)//2)
                for _,profile,key in buckets[:take]:del self.quality[profile]['buckets'][key]
                self.retention['quality_buckets_dropped']=self.retention.get('quality_buckets_dropped',0)+take
                continue
            days=sorted((key,profile) for profile,value in self.activity.items() for key in value.get('days',{}))
            if not days:raise ValueError('accounting retention budget exceeded')
            take=max(1,len(days)//4)
            for key,profile in days[:take]:del self.activity[profile]['days'][key]
            self.retention['activity_days_dropped']=self.retention.get('activity_days_dropped',0)+take

    def apply_detail_retention(self,days,now):
        self.reliability.detail_days=days;self.reliability.prune(now)
        cutoff=now-days*86400;date_cutoff=datetime.fromtimestamp(cutoff).strftime('%Y-%m-%d')
        self.days={key:row for key,row in self.days.items() if key>=date_cutoff}
        self.quality={key:value for key,value in self.quality.items() if (value.get('last') or {}).get('time',0)>=cutoff}
        for value in self.quality.values():value['buckets']={key:row for key,row in value.get('buckets',{}).items() if int(key)*3600>=cutoff}
        for value in self.activity.values():value['days']={key:row for key,row in value.get('days',{}).items() if key>=date_cutoff}
        self.activity={key:value for key,value in self.activity.items() if value.get('last_seen',0)>=cutoff}
        if self.wan:self.wan.apply_detail_retention(days,now)

    def public_export(self):
        self.compact();data=dict(self.export())
        data['reliability']=self.reliability.public()
        if len(json.dumps(data,ensure_ascii=True).encode())<=500*1024:return data
        quality={}
        for identifier,value in self.quality.items():
            totals={'n':0,'success':0,'rtt_sum':0,'unknown':0}
            for bucket in value.get('buckets',{}).values():
                for key in totals:totals[key]+=bucket.get(key,0)
            quality[identifier]={'last':value.get('last'),'buckets':{'summary':totals}}
        data['quality']=quality;data['rpc_aggregated']=True
        if len(json.dumps(data,ensure_ascii=True).encode())<=500*1024:return data
        today=datetime.now().date();week=(today-timedelta(days=6)).isoformat();month=today.strftime('%Y-%m')
        activity={}
        for identifier,value in self.activity.items():
            periods={}
            for period in ('day','week','month'):
                total={key:0 for key in ('up','down','idle','unknown','connections','failures')}
                for day,bucket in value.get('days',{}).items():
                    included=day==today.isoformat() if period=='day' else week<=day<=today.isoformat() if period=='week' else day[:7]==month and day<=today.isoformat()
                    if included:
                        for key in total:total[key]+=bucket.get(key,0)
                periods[period]=total
            activity[identifier]={'name':value.get('name',identifier),'protocol':value.get('protocol','unknown'),'days':{},'periods':periods}
        data['activity']=activity;return data

    def observe(self, result, max_gap=90, native=None, pair=None):
        self.reliability.observe(result,max_gap=max_gap,native=native,pair=pair)
        identifier, stamp = result['id'], result['time']
        self.quality = {key: value for key, value in self.quality.items() if (value.get('last') or {}).get('time', 0) >= stamp-self.reliability.detail_days*86400}
        bucket = str(int(stamp//3600))
        profile = self.quality.setdefault(identifier, {'buckets': {}, 'last': None})
        profile['last'] = {k: result.get(k) for k in ('time','code','rtt_ms')}
        row = profile['buckets'].setdefault(bucket, {'n': 0, 'success': 0, 'rtt_sum': 0, 'unknown': 0})
        if result.get('code') in ('CHECK-001','SYSTEM-001','ROUTE-001','PROFILE-INACTIVE','CHECK-LIMIT',
                                  'VENDOR-IDENTITY-CHANGED','VENDOR-IDENTITY-UNKNOWN'):
            row['unknown'] += 1
        else:
            row['n'] += 1
            if result.get('code') is None:
                row['success'] += 1
                row['rtt_sum'] += result.get('rtt_ms') or 0
        for key in list(profile['buckets']):
            if int(key)*3600 < stamp-self.reliability.detail_days*86400:
                del profile['buckets'][key]

        if len(self.quality) > 400:
            keep = sorted(self.quality, key=lambda key: (self.quality[key].get('last') or {}).get('time', 0), reverse=True)[:400]
            self.quality = {key: self.quality[key] for key in keep}

    def export(self):
        return {'months':self.months,'days':self.days,'gaps':self.gaps,'quality':self.quality,'activity':self.activity,'retention':self.retention,'reliability':self.reliability.export(),'wan':self.wan.export() if self.wan else None}


def bound_socket(device, mark, udp=False):
    # mark 0: only the device-only binding of plain OpenWrt (plain_openwrt.device_binding); anywhere else (GL.iNet) an
    # unmarked socket stays refused
    if not SAFE.fullmatch(device) or len(device) > 15 or not isinstance(mark, int) or not 0 <= mark <= 0xFFFFFFFF             or (mark == 0 and platform_kind() != plain_openwrt.PLAIN):
        raise ValueError('invalid socket binding')
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM if udp else socket.SOCK_STREAM)
    try:
        sock.settimeout(3)
        sock.setsockopt(socket.SOL_SOCKET, SO_BINDTODEVICE, device.encode('ascii')+b'\0')
        if mark:
            sock.setsockopt(socket.SOL_SOCKET, SO_MARK, mark)
        return sock
    except BaseException:
        sock.close()
        raise


def dns_question():
    token = os.urandom(2)
    name = b'\x07example\x03com\0'
    question = name + struct.pack('!HH', 1, 1)
    return token, struct.pack('!2sHHHHH', token, 0x100, 1, 0, 0, 0) + question, question


def valid_dns(data, token):
    if len(data) < 12:
        return False
    received, flags, questions, answers, _, _ = struct.unpack('!2sHHHHH', data[:12])
    return received == token and bool(flags & 0x8000) and not flags & 0x020F and questions == 1 and answers > 0


def dns_probe(device, mark, seconds=None):
    import probe_trust
    if probe_trust.current_dns_mode() == 'doh':
        # option probe_dns 'doh': the same random question as an RFC 8484 query over pinned TLS (probe_trust.py)
        try:return https_probe(device, mark, probe_trust.DOH_TARGET, seconds) is not None
        except http.client.HTTPException:return False  # a garbled reply is no DNS answer (UDP raises OSError only)
    token, packet, question = dns_question()
    with bound_socket(device, mark, udp=True) as sock:
        if seconds is not None:sock.settimeout(min(seconds,3))  # pair_auto.late_recheck: a shorter wait
        sock.connect(('9.9.9.9', 53))
        sock.send(packet)
        data = sock.recv(4096)
    return valid_dns(data, token) and data[12:12+len(question)] == question


def https_probe(device, mark, target, seconds=None):
    address, hostname, path, kind = target
    ipaddress.IPv4Address(address)
    import probe_trust
    started = time.monotonic()
    wall_started = time.time()
    end = started + (MONITOR_HTTP_SECONDS if seconds is None else seconds)
    token = None
    user_agent = probe_trust.agent()
    if kind == 'dns-wire':
        token, packet, _ = dns_question()
        path += '?dns=' + base64.urlsafe_b64encode(packet).decode().rstrip('=')
    raw = bound_socket(device, mark)
    try:
        raw.settimeout(remaining(end))
        raw.connect((address, 443))
        raw.settimeout(remaining(end))
        # probe_trust.context: the chain must end in this host's own pinned roots, hostname checked
        with probe_trust.context(hostname).wrap_socket(raw, server_hostname=hostname) as sock:
            sock.settimeout(remaining(end))
            sock.sendall(('GET %s HTTP/1.1\r\nHost: %s\r\nUser-Agent: %s\r\nAccept: application/dns-json, application/dns-message, text/plain\r\nConnection: close\r\n\r\n' % (path, hostname, user_agent)).encode('ascii'))
            response = http.client.HTTPResponse(DeadlineSocket(sock,end))
            response.begin()
            detail=getattr(EXIT_CONTEXT,'probe_detail',None)
            if detail is not None:
                detail['http_status']=response.status
                if response.status!=200:detail['result']='http-unsupported'if response.status in(426,505)else'http-error'
                if probe_trust.redirect(response.status):detail['trust']=probe_trust.REDIRECT
            # a12-33 (stand finding 15.11: dns.quad9.net answered HTTP/1.1 with 505 in every check, so «2 of 3» was «2 of 2»): for the
            # quad9 target (dns-wire) a 426/505 answer is reachability - the TLS handshake ended in the host's own pinned roots and the
            # host itself answered over the tunnel; it counts, recorded as result 'ok' with its http_status. Lua: probe.lua, live_probe.lua
            if kind=='dns-wire' and response.status in (426,505):
                if detail is not None:detail['result']='ok'
                return round((time.monotonic()-started)*1000, 1)
            if response.status!=200:return None
            body = response.read(32769)
            remaining(end)
            if response.status != 200 or len(body) > 32768:
                return None
            if kind == 'trace':
                valid = b'\nip=' in b'\n'+body and b'\nhttp=' in b'\n'+body
                if valid and probe_trust.fresh(body, user_agent, wall_started, time.time(), time.monotonic()-started):
                    valid = False  # a replayed or foreign page: not this request's answer
                    if detail is not None:detail['trust']=probe_trust.STALE
                if valid:remember_exit(device, body)
            elif kind == 'dns-json':
                payload = json.loads(body)
                valid = payload.get('Status') == 0 and bool(payload.get('Answer'))
            else:
                valid = valid_dns(body, token)
            return round((time.monotonic()-started)*1000, 1) if valid else None
    finally:
        raw.close()


TARGETS = [('1.1.1.1', 'one.one.one.one', '/cdn-cgi/trace', 'trace'),
           ('8.8.8.8', 'dns.google', '/resolve?name=example.com&type=A', 'dns-json'),
           ('9.9.9.9', 'dns.quad9.net', '/dns-query', 'dns-wire')]


PLATFORM = []


def platform_kind():
    """'gl', 'plain-openwrt' or 'unknown' (plain_openwrt.platform), read once per process."""
    if not PLATFORM:
        PLATFORM.append(plain_openwrt.platform(plain_openwrt._read))
    return PLATFORM[0]


def route_reads():
    """The route and rule tables for route_binding (native_switch.route_reads keeps them as the idle view)."""
    return {'routes': json.loads(command(['ip', '-4', '-j', 'route', 'show', 'table', 'all'])),
            'rules': json.loads(command(['ip', '-4', '-j', 'rule', 'show'])), 'answers': {}}


def route_binding(logical, reads=None):
    """reads: the route and rule tables already read for this diagnostic (route_reads); None = read them now.
    The `ip route get` answers are kept in reads['answers'] (a pure function of those tables)."""
    status = json.loads(command(['ubus', 'call', 'network.interface.'+logical, 'status']))
    if not status.get('up'):
        return {'code': 'VPN-001'}
    device = status.get('l3_device', '')
    if not SAFE.fullmatch(device) or len(device) > 15:
        return {'code': 'ROUTE-001'}
    if reads is None:
        routes = json.loads(command(['ip', '-4', '-j', 'route', 'show', 'table', 'all']))
    else:
        routes = reads['routes']
    tables = {str(r.get('table', 'main')) for r in routes if r.get('dev') == device and r.get('dst') == 'default'}
    rules = json.loads(command(['ip', '-4', '-j', 'rule', 'show'])) if reads is None else reads['rules']
    candidates = []
    for rule in rules:
        if str(rule.get('table')) not in tables or not rule.get('fwmark'):
            continue
        mark = int(str(rule['fwmark']), 0)
        if mark > 0:
            candidates.append((mark, str(rule['table'])))
    candidates = list(set(candidates))
    # plain OpenWrt (ROADMAP item 7): no tunnel has a fwmark rule there; the checks are bound to the device only
    if not candidates and platform_kind() == plain_openwrt.PLAIN:
        answers = [json.loads(command(['ip', '-4', '-j', 'route', 'get', address, 'oif', device])) for address, _, _, _ in TARGETS]
        try:
            ifindex = int((Path('/sys/class/net')/device/'ifindex').read_text())
        except (OSError, ValueError):
            ifindex = None
        return plain_openwrt.device_binding(device, answers, ifindex)
    if len(candidates) != 1:
        return {'code': 'CHECK-001', 'device': device}
    mark, table = candidates[0]
    for address, _, _, _ in TARGETS:
        answers = reads['answers'] if reads is not None else {}
        answer = answers.get((address, mark))
        if answer is None:
            answer = answers[(address, mark)] = json.loads(command(['ip', '-4', '-j', 'route', 'get', address, 'mark', str(mark)]))
        if len(answer) != 1 or answer[0].get('dev') != device or str(answer[0].get('table', 'main')) != table:
            return {'code': 'ROUTE-001', 'device': device}
    ifindex=int((Path('/sys/class/net')/device/'ifindex').read_text())
    if ifindex<=0:return {'code':'CHECK-001','device':device}
    return {'code': None, 'device': device, 'mark': mark, 'table': table,'ifindex':ifindex}


def https_for_probe(device,mark,target,sink,checks=None,seconds=None):
    # The trace belongs to this one probe, even when two logical tunnels share
    # a device or a late worker finishes after another measurement started.
    EXIT_CONTEXT.sink=sink
    detail={'target':target[1],'result':'unknown'};EXIT_CONTEXT.probe_detail=detail;started=time.monotonic()
    try:
        value=https_probe(device,mark,target) if seconds is None else https_probe(device,mark,target,seconds)
        if value is not None:detail['result']='ok'
        elif detail['result']=='unknown':detail['result']='invalid-response'
        return value
    except socket.timeout:
        detail['result']='timeout';raise
    except ssl.SSLCertVerificationError:
        # a certificate outside the host's pinned roots or for another name: a portal, DPI or a foreign CA
        detail['result']='tls-error';detail['trust']='untrusted-certificate';raise
    except ssl.SSLError:
        detail['result']='tls-error';raise
    except ValueError:
        detail['result']='invalid-response';raise
    except (OSError,http.client.HTTPException):
        detail['result']='transport-error';raise
    finally:
        detail['elapsed_ms']=round((time.monotonic()-started)*1000,1)
        if checks is not None:checks[target[1]]=detail
        del EXIT_CONTEXT.sink;del EXIT_CONTEXT.probe_detail


# The monitor's large-packet check schedule (mtu_check.Schedule, set by serve). Auto's live probes run in other
# processes (native_switch, lua_bridge) where it stays None: only the monitor measures it (one shared reading).
MTU_SCHEDULE=None


def probe(profile, seconds=None):
    """seconds: a shorter wait for every HTTPS and the DNS check (pair_auto.late_recheck); None = the usual.
    A short recheck never runs the large-packet check (it stays the monitor's own reading)."""
    if seconds is not None and not (type(seconds) is int and 1<=seconds<HTTP_SECONDS):seconds=None
    result = {'id': profile['id'], 'time': time.time(), 'code': 'CHECK-001',
              'scope': 'router-originated', 'lan_path_verified': False}
    administrative_state=profile.get('administrative_state','unknown')
    if administrative_state in ('enabled','disabled','unknown'):result['administrative_state']=administrative_state
    if not profile.get('interface') or administrative_state=='disabled':
        result['code'] = 'PROFILE-INACTIVE'
        return result
    binding=None
    try:
        binding = route_binding(profile['interface'])
        result.update(binding)
        if binding['code']:
            return result
        exit_seen={};checks={};schedule=MTU_SCHEDULE if seconds is None else None;mtu=mtu_value=None
        with ThreadPoolExecutor(max_workers=5) as pool:
            extra=() if seconds is None else (seconds,)
            futures = [pool.submit(https_for_probe, binding['device'], binding['mark'], t,exit_seen,checks,*extra) for t in TARGETS]
            dns = pool.submit(dns_probe, binding['device'], binding['mark'],*extra)
            if schedule is not None:
                from mtu_check import run as mtu_run
                mtu = pool.submit(mtu_run, schedule, profile['id'], binding)
            times = []
            for future in futures:
                try:
                    value = future.result()
                    if value is not None:
                        times.append(value)
                except (OSError, ValueError, http.client.HTTPException):
                    pass
            try:
                dns_ok = dns.result()
            except (OSError, ValueError):
                dns_ok = False
            if mtu is not None:
                try:mtu_value=mtu.result()
                except (OSError,ValueError,TypeError,KeyError):mtu_value=None
        result.update({'https_success': len(times), 'dns_ok': dns_ok,'probe_checks':[checks[t[1]]for t in TARGETS if t[1]in checks],
                       'rtt_ms': round(sum(times)/len(times), 1) if times else None,
                       'code': 'VPN-003' if len(times) < 2 else 'DNS-001' if not dns_ok else None})
        from probe_trust import untrusted
        # VPN-003 stays the verdict; probe_trust says the missing answers were not authentic (probe_trust.py)
        if result['code'] == 'VPN-003' and untrusted(result['probe_checks']):result['probe_trust'] = 'untrusted'
        if mtu_value is not None:
            from mtu_check import apply as mtu_apply
            mtu_apply(result,mtu_value)
        # A successful socket quorum cannot survive a kernel route/device epoch
        # change during the measurement. Configuration is checked by the scan too.
        after=route_binding(profile['interface'])
        if after.get('code') or any(after.get(key)!=binding.get(key) for key in ('device','mark','table','ifindex')):
            for key in ('https_success','dns_ok','rtt_ms','exit_ip','probe_checks','mtu_check','probe_trust'):result.pop(key,None)
            result['code']='VENDOR-IDENTITY-CHANGED'
            return result
        exit_ip = exit_seen.pop(binding['device'], None)
        if exit_ip and not result['code']:
            result['exit_ip'] = exit_ip  # shown only in the authenticated UI; never in reports or history
        from server_endpoint import observe as endpoint_observe
        endpoint=endpoint_observe(profile,time.time())
        if endpoint:result['server_endpoint']=endpoint
    except (OSError, ValueError, subprocess.SubprocessError):
        result['code'] = 'SYSTEM-001'
        # Item 159 F-10: Down / Bring up during a check removes the device under the sockets; that is a changed route
        # binding (VENDOR-IDENTITY-CHANGED), not "unsupported firmware" (SYSTEM-001). Lua twin: live_probe.measure.
        if binding is not None and not binding.get('code'):
            try:after=route_binding(profile['interface'])
            except (OSError, ValueError, subprocess.SubprocessError):after=None
            if after is not None and (after.get('code') or any(after.get(key)!=binding.get(key) for key in ('device','mark','table','ifindex'))):
                for key in ('https_success','dns_ok','rtt_ms','exit_ip','probe_checks','mtu_check','probe_trust'):result.pop(key,None)
                result['code']='VENDOR-IDENTITY-CHANGED'
    return result


def sample_counters(profiles, accounting, now, max_gap):
    devices = set()
    for p in profiles:
        device = p.get('device')
        if not device or device in devices or not SAFE.fullmatch(device):
            continue
        devices.add(device)
        root = Path('/sys/class/net') / device
        try:
            accounting.sample(device, int((root/'ifindex').read_text()),
                              int((root/'statistics/rx_bytes').read_text()),
                              int((root/'statistics/tx_bytes').read_text()), now, max_gap)
        except (OSError, ValueError):
            accounting.gaps += 1


def sample_wan_counters(data,accounting,now,max_gap=90):
    # WAN firewall-zone interfaces are explicit sources, not guessed default routes.
    devices=[];seen=set();links=[]
    for logical in data.get('wan_interfaces',[]):
        if not isinstance(logical,str) or not SAFE.fullmatch(logical):continue
        try:
            interface=json.loads(command(['ubus','call','network.interface.'+logical,'status']))
            links.append(interface.get('up') if type(interface.get('up')) is bool else None)
            if not interface.get('up') or interface.get('proto') in ('ovpnclient','wgclient','openvpn','wireguard'):continue
            device=interface.get('l3_device','')
            if not SAFE.fullmatch(device) or len(device)>15 or device in seen:continue
            seen.add(device);root=Path('/sys/class/net')/device
            if accounting.wan is None:accounting.wan=Accounting()
            accounting.wan.sample(device,int((root/'ifindex').read_text()),int((root/'statistics/rx_bytes').read_text()),int((root/'statistics/tx_bytes').read_text()),now,max_gap)
            devices.append({'device':device})
        except (OSError,ValueError,subprocess.SubprocessError):
            links.append(None)
            if accounting.wan:accounting.wan.gaps+=1;accounting.wan.note_gap(now,now)
    data['uplink_observation']={'time':now,'state':'DOWN' if links and all(v is False for v in links) else 'LINK-UP' if any(v is True for v in links) else 'UNKNOWN','scope':'configured WAN-zone interface link state; not Internet proof'}
    return devices


def checkpoint(accounting,latency=None,website_response=None,ping_response=None,compare_response=None):
    accounting.compact()
    payload = {'version': 1, 'saved': time.time(), 'accounting': accounting.export()}
    try:old = read_json(PERSIST/'checkpoint.json')
    except (ValueError,TypeError):old=None
    if old:
        from checkpoint_schema import validate
        try:
            validate(old)
            if old.get('sha256') == checksum(old.get('data')):
                previous=Accounting(old['data']['accounting'])
                previous.apply_detail_retention(accounting.reliability.detail_days,time.time())
                old['data']['accounting']=previous.export();old['sha256']=checksum(old['data'])
                atomic_json(PERSIST/'checkpoint.backup.json', old)
        except (ValueError,TypeError,KeyError,OverflowError):pass
    atomic_json(PERSIST/'checkpoint.json', {'data': payload, 'sha256': checksum(payload)})
    if latency is not None:
        try:latency.save(PERSIST/'latency-history.json',atomic_json,time.time())
        except (OSError,ValueError):
            if latency.notice!='LATENCY-HISTORY-UNAVAILABLE':latency.notice='LATENCY-HISTORY-WRITE-FAILED'
    if website_response is not None:
        try:website_response.save(PERSIST/'website-response-history.json',atomic_json,time.time())
        except (OSError,ValueError):
            if website_response.notice!='WEBSITE-HISTORY-UNAVAILABLE':website_response.notice='WEBSITE-HISTORY-WRITE-FAILED'
    if ping_response is not None:
        try:ping_response.save(PERSIST/'ping-response-history.json',atomic_json,time.time())
        except (OSError,ValueError):
            if ping_response.notice!='PING-HISTORY-UNAVAILABLE':ping_response.notice='PING-HISTORY-WRITE-FAILED'
    if compare_response is not None and compare_response.data['rows']:
        try:compare_response.save(PERSIST/'response-compare.json',atomic_json,time.time())
        except (OSError,ValueError):
            if compare_response.notice!='RESPONSE-COMPARE-UNAVAILABLE':compare_response.notice='RESPONSE-COMPARE-WRITE-FAILED'


def restore():
    seen_error = False
    for filename in ('checkpoint.json', 'checkpoint.backup.json'):
        try:
            raw = read_json(PERSIST/filename)
            if raw is None:
                continue
            from checkpoint_schema import validate
            validate(raw)
            if raw.get('sha256') != checksum(raw.get('data')):
                seen_error = True
                continue
            if raw['data'].get('version') != 1:
                seen_error = True
                continue
            acc = Accounting(raw['data']['accounting'])
            acc.gaps += 1
            acc.note_gap(raw['data'].get('saved',time.time()),time.time())
            if acc.wan:
                acc.wan.gaps+=1;acc.wan.note_gap(raw['data'].get('saved',time.time()),time.time())
            return acc, 'STORAGE-RECOVERED' if seen_error else None
        except (OSError, ValueError, KeyError, TypeError, OverflowError):
            seen_error = True
    return Accounting(), 'STORAGE-001' if seen_error else None


def monitoring_profiles(data):
    selected={s['profile']:s for s in data.get('servers',[]) if s.get('enabled')}
    profiles=data.get('profiles',[])
    from vendor_observation import current_bindings
    settings=data.get('settings',{})
    anchors={settings.get('plan_'+side+'_tunnel') for side in ('source','target')
             if isinstance(settings.get('plan_'+side+'_tunnel'),str)}
    disabled={s['profile'] for s in data.get('servers',[]) if s.get('enabled') is False}
    follow={p['id'] for tunnel,p in current_bindings(profiles).items() if tunnel in anchors and p['id'] not in disabled}
    observed=[p for p in profiles if p['id'] in selected or p['id'] in follow] if data.get('servers') else profiles
    return observed,selected


def probe_profiles(profiles, settings):
    """Disabled catalogue entries cannot consume a live measurement slot."""
    anchors = {settings.get('plan_' + role + '_tunnel') for role in ('source', 'target')
               if settings.get('plan_' + role + '_tunnel')}
    eligible = [p for p in profiles if p.get('interface') and p.get('administrative_state') != 'disabled']
    eligible.sort(key=lambda p: (p.get('vendor_tunnel_id') not in anchors,
                                 p.get('administrative_state') != 'enabled'))
    return eligible[:settings['probe_limit']]


def pass_plan(bound,settings,booster,memo):
    """probe_plan.plan for this pass over the previous pass (memo: rows, pair, native); a failure measures everything."""
    import probe_plan
    from observation_freshness import valid_for
    ids=[p['id'] for p in bound]
    try:
        pair=memo.get('pair') or {};rows=memo.get('rows') or {}
        source=pair.get('source');target=pair.get('target')
        context={'interval':booster.interval(settings),'valid_for':valid_for(settings),'now':time.time(),'source':source,
                 'target':target,'native':memo.get('native'),'dense':bool(booster.dense()),'boost':booster.active(),
                 'waiting':booster.waiting(),'source_clean':probe_plan.clean(rows.get(source)),
                 'target_clean':probe_plan.clean(rows.get(target)),'reserve_time':(rows.get(target) or {}).get('time')}
        return probe_plan.plan(ids,context,settings)
    except (ValueError,TypeError,KeyError,AttributeError):
        return {'skip':[],'order':ids,'offsets':[0.0]*len(ids)}


LANE_CHECKS={'rows':{},'job':None}  # a12-57 (W2): the last round of lane check rows (by interface) and the running round
LANE_IDENTITY={'memory':None}  # a12-65 F1: the lane identities of this process (flash copy: PERSIST/lane_identity.FILE)
NET_FREEZE={'saved':None,'enabled':None,'status':None}  # a12-65 F7
NET_FREEZE_SAVED='net-freeze-saved.json'


def net_freeze_step(settings):
    """a12-65 F7 (net_freeze.py; Lua twin: monitor.lua Monitor:net_freeze_step): the owner option net_freeze_reboot (DEFAULT OFF). Off and
    nothing remembered: nothing is read or written. On: kernel.hung_task_panic / hung_task_timeout_secs set once per change (the values
    found before kept in RAM); turned off: those values written back. -> status.net_freeze or None."""
    import net_freeze as nf
    enabled=settings.get('net_freeze_reboot') is True
    path=RUNTIME/NET_FREEZE_SAVED
    if NET_FREEZE['saved'] is None:
        saved=read_json(path,None)
        NET_FREEZE['saved']=saved if isinstance(saved,dict) else False
    saved=NET_FREEZE['saved'] or None
    if not enabled and saved is None:
        NET_FREEZE['status']=None;return None
    if NET_FREEZE['status'] is not None and NET_FREEZE['enabled']==enabled:return NET_FREEZE['status']
    def read(name):
        try:
            with open(name,'r',encoding='ascii') as stream:return stream.read(32)
        except (OSError,UnicodeError):return None
    current={k:read(v) for k,v in nf.FILES.items()}
    plan=nf.plan(enabled,current,saved)
    save_failed=False
    if plan['saved'] is not None:  # the originals are kept BEFORE the first write (a crash mid-way still knows them)
        try:atomic_json(path,plan['saved'])
        except (OSError,ValueError):save_failed=True
        NET_FREEZE['saved']=plan['saved']
    # a12-66 (Nano -65 p4 X1): originals that could not be kept are never overwritten - a monitor restart would otherwise read the
    # armed values as "the originals" and turning the option off would keep the reboot on a hung task. No /proc write, the status is
    # not cached, the next pass tries again.
    failed=save_failed and bool(plan['writes'])
    # Nano round 2 X2: the first failed write stops; what was written is put back (the values found) and the status is not cached,
    # so the next pass tries again (only /proc writes, no flash)
    def put(key,value):
        with open(nf.FILES[key],'w',encoding='ascii') as stream:stream.write(value+'\n')
    done=[]
    for key,value in ([] if failed else plan['writes']):
        try:put(key,value);done.append(key)
        except OSError:failed=True;break
    if failed:
        found=nf._value  # the values read at the start of this step
        for key in reversed(done):
            old=found(current.get(key))
            if old is not None:
                try:put(key,old)
                except OSError:pass
    if plan['saved'] is None and not failed:  # forgotten only after the restore worked
        try:path.unlink()
        except OSError:pass
        NET_FREEZE['saved']=False
    status=plan['status']
    if failed:status['write_failed']=True
    tell=not (failed and NET_FREEZE.get('failed'))  # a repeated failure is logged once
    NET_FREEZE['failed']=failed
    if tell and (plan['writes'] or status['code']):
        try:subprocess.run(['logger','-t','homensai-vpn','NET-FREEZE: option %s code %s writes %d%s'%('on' if enabled else 'off',status['code'] or 'none',
                            len(plan['writes']),(' SAVE-FAILED' if save_failed else ' WRITE-FAILED') if failed else '')],timeout=5,check=False)
        except (OSError,subprocess.SubprocessError):pass
    NET_FREEZE['enabled']=enabled;NET_FREEZE['status']=None if failed else status
    return status if enabled else None


NET_CANARY={'told':False,'status':None,'held':False,'tx':None,'kmsg':None,'tx_held':False,'board':None,'nodev':False,'rf':{},'km':None,'km_held':False,'ash_told':False}  # NETWD: tx = frozen-counter + kernel-line candidate memory, kmsg = last kernel stamp; a12-71: board = the TX watch fits this board (None: unread), nodev = named, rf = record-failed named per kind


def _canary_log(line):
    try:subprocess.run(['logger','-t','homensai-vpn',line],timeout=5,check=False)
    except (OSError,subprocess.SubprocessError):pass


def _canary_read(path):
    try:
        with open(path,'r',encoding='utf-8') as stream:return stream.read(4096)
    except (OSError,UnicodeError):return None


def _canary_uptime():
    try:
        with open('/proc/uptime','r',encoding='ascii') as stream:return float(stream.read(64).split()[0])
    except (OSError,ValueError,IndexError):return None


def _canary_alive(pid):
    try:
        with open('/proc/%d/stat'%pid,'rb'):return True
    except OSError:return False


def _canary_spawn(script):
    try:subprocess.Popen(['sh','-c',script],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    except OSError:pass


def _canary_boot():
    text=_canary_read('/proc/sys/kernel/random/boot_id')
    text=text.strip() if isinstance(text,str) else ''
    return text[:64] if text else None


def _canary_board():
    """a12-71 OPA-2b: the text of /tmp/sysinfo/board_name (None: unreadable)"""
    import net_canary as nc
    try:
        with open(nc.BOARD_FILE,'r',encoding='ascii') as stream:return stream.read(128)
    except (OSError,UnicodeError):return None


def _kmem_probe():
    """a12-71 KMEM: the readings of the kernel memory pressure watch (Lua twin: monitor.lua canary_io.kmem)"""
    import net_canary as nc
    ma,su=nc.parse_meminfo(_canary_read_big('/proc/meminfo'))
    return {'ma_kb':ma,'su_kb':su,'load':nc.parse_loadavg(_canary_read('/proc/loadavg'))}


def protect_oom(path=None,value=None):
    """a12-72: oom_score_adj of this process -> OOM_SCORE_ADJ (-900), so the monitor is not the first victim of the OOM killer (hang-1725: it was
    killed at 17:26:59 and the memory watch lives in it). The children inherit the value. -> True when written. Never raises."""
    import net_canary as nc
    try:
        with open(path or nc.OOM_SCORE_FILE,'w',encoding='ascii') as stream:stream.write(str(nc.OOM_SCORE_ADJ if value is None else value))
        return True
    except (OSError,UnicodeError):return False


def _kmem_episode_read():
    """a12-72: the RAM file of the kernel memory episode (None: absent / unreadable)"""
    import net_canary as nc
    return _canary_read(nc.KMEM_EPISODE_FILE)


def _kmem_episode_write(text):
    """a12-72: write the episode file (tmp + rename in the same RAM directory; a failure is not an error: the episode then just restarts)"""
    import net_canary as nc
    tmp='%s.%d.tmp'%(nc.KMEM_EPISODE_FILE,os.getpid())
    try:
        with open(tmp,'w',encoding='ascii') as stream:stream.write(text)
        os.replace(tmp,nc.KMEM_EPISODE_FILE)
    except (OSError,UnicodeError):
        try:os.unlink(tmp)
        except OSError:pass


def _canary_read_big(path):
    try:
        with open(path,'r',encoding='utf-8') as stream:return stream.read(8192)
    except (OSError,UnicodeError):return None


def _txhang_int(text):
    try:return int((text or '').strip())
    except ValueError:return None


def _txhang_probe():
    """a12-70 NETWD: the cheap readings of the TX-hang watch (Lua twin: monitor.lua canary_io.txprobe). The kernel log is read only
    while the WAN link is up (bounded: the filtered last 8 lines)."""
    import net_canary as nc
    out={'carrier':(_canary_read('/sys/class/net/%s/carrier'%nc.TX_IFACE) or '').strip()=='1',
         'route':nc.has_default_route(_canary_read('/proc/net/route')),'clients':nc.lan_clients(_canary_read('/proc/net/arp')),
         'tx':_txhang_int(_canary_read('/sys/class/net/%s/statistics/tx_packets'%nc.TX_IFACE)),
         'ct':_txhang_int(_canary_read('/proc/sys/net/netfilter/nf_conntrack_count')),'kmsg':None}
    if out['carrier'] and out['route']:
        try:
            done=subprocess.run(['sh','-c',nc.KMSG_COMMAND],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=5,check=False)
            if done.returncode==0:out['kmsg']=done.stdout[-8192:].decode('utf-8','replace')  # a failed command is unknown (None), never an empty log
        except (OSError,subprocess.SubprocessError):pass
    return out


def _canary_record_reboot(record,row,kind,now,extra):
    """a12-71 OP-M1: -> True only when the record is on flash (written, then read back). It is the ONLY memory of the boot-loop guard:
    a reboot without it would leave the guard open for the next boot, so the callers do not reboot when this says False."""
    import net_canary as nc
    data={'time':now['wall'],'uptime':float(now['uptime'] or 0),'boot':now['boot'],'kind':kind,'told':False,
          'history':nc.remember(row,now)}
    data.update(extra)
    try:
        atomic_json(record,data)
        back=read_json(record,None)
    except (OSError,ValueError):return False
    return isinstance(back,dict) and back.get('time')==data['time'] and back.get('kind')==kind and back.get('boot')==data['boot'] \
        and len(back.get('history') or [])==len(data['history'])


def _canary_record_failed(kind,record,why):
    """a12-71 OP-M1: the refusal named once per kind until a write works again (every pass would repeat the line)"""
    import net_canary as nc
    if not NET_CANARY['rf'].get(kind):
        NET_CANARY['rf'][kind]=True
        _canary_log('%s: %s, but the record of the reboot could not be written to %s (flash full or read-only): no reboot - without the '
                    'record the boot loop guard would not know about it (the hardware watchdog or the power decides)'%(nc.RECORD_FAILED,why,record))


def net_txhang_step(enabled,record,row,now,confirm=None,frozen=None):
    """a12-70 NETWD (net_canary.decide_tx; Lua twin: monitor.lua Monitor:net_txhang_step): the MediaTek TX-hang watch of the owner option
    net_freeze_reboot (DEFAULT OFF). A new kernel line «ethN: transmit timed out», or eth0 TX + conntrack frozen FROZEN s with the WAN
    up and LAN clients present: flash record, one line, evidence + reboot -f (sysrq b after REBOOT_WAIT s). -> status part"""
    import net_canary as nc
    if not enabled:
        NET_CANARY.update(tx=None,kmsg=None);return None
    # a12-71 OPA-2b: the board decides whether the eth0 counters mean the WAN path; an unreadable board is not cached (read again next pass)
    board=NET_CANARY.get('board')
    if board is None:
        text=_canary_board()
        if text is not None:NET_CANARY['board']=board=nc.tx_supported(text)
        else:board=False
    if not board:
        NET_CANARY.update(tx=None,kmsg=None)
        if not NET_CANARY.get('nodev'):
            NET_CANARY['nodev']=True
            _canary_log('%s: the TX hang watch (kernel line / eth0 TX counters) is off on this board: eth0 is not the WAN path here (DSA master '
                        'of the LAN ports) or the board is unknown; the option net_freeze_reboot keeps only the checks that fit (hung-task / canary)'%nc.NOT_FOR_DEVICE)
        return {'action':'unsupported','reason':None,'frozen':None,'code':nc.NOT_FOR_DEVICE,'pending':False}
    probe=_txhang_probe()
    hit=None
    if probe.get('kmsg') is not None:hit,NET_CANARY['kmsg']=nc.parse_tx_timeout(probe['kmsg'],NET_CANARY.get('kmsg'))
    held=nc.guard_held({'history':nc.history(row),'uptime':now['uptime'],'wall':now['wall'],'boot':now['boot']})
    d,NET_CANARY['tx']=nc.decide_tx({'enabled':True,'tx_supported':True,'uptime':now['uptime'],'carrier':probe.get('carrier'),'route':probe.get('route'),
                                     'clients':probe.get('clients'),'tx':probe.get('tx'),'ct':probe.get('ct'),'kmsg':hit,'held':held,
                                     'confirm':confirm if confirm is not None else nc.CONFIRM_S,
                                     'frozen_s':frozen if frozen is not None else nc.FROZEN},
                                    NET_CANARY.get('tx'))
    why=('the kernel logged "%s: transmit timed out" again and again while eth0 TX packets did not grow'%hit) if d['reason']=='kmsg' else \
        ('%s TX packets and the conntrack count did not change for %d s with the WAN link up after the path was alive'%(nc.TX_IFACE,int(d['frozen'] or 0)))
    if d['action']=='reboot':
        if not _canary_record_reboot(record,row,'txhang',now,{'reason':d['reason'],'iface':hit,'frozen':d['frozen']}):
            _canary_record_failed('txhang',record,why)
            return {'action':'record-failed','reason':d['reason'],'frozen':d['frozen'],'code':nc.RECORD_FAILED,'pending':False}
        NET_CANARY['rf']={}
        _canary_log('%s: %s (MediaTek frame engine TX hang, the network path is dead): evidence to %s, the router reboots now '
                    '(option net_freeze_reboot)'%(nc.TXHANG,why,PERSIST/nc.TXHANG_DIR))
        _canary_spawn(nc.txhang_script(str(PERSIST/nc.TXHANG_DIR)))
    elif d['action']=='held' and not NET_CANARY.get('tx_held'):
        NET_CANARY['tx_held']=True
        _canary_log('%s: %s, but the watch rebooted the router less than %d s ago or %d times within an hour: no reboot now (boot loop '
                    'guard); the hardware watchdog or the power decides'%(nc.HELD,why,nc.LOOP_GUARD,nc.MAX_PER_HOUR))
    return {'action':d['action'],'reason':d['reason'],'frozen':d['frozen'],'code':d['code'],'pending':bool(d.get('pending'))}


def net_kmem_step(enabled,record,row,now,settings):
    """a12-71 KMEM (net_canary.decide_kmem; Lua twin: monitor.lua Monitor:net_kmem_step): the kernel memory pressure hang of 22.11 20:37
    (GL MediaTek WiFi driver fails, the unreclaimable slab grows ~1 MB/s, OOM, load 44; conntrack alive, no TX timeout line). Same option
    net_freeze_reboot, own switch net_freeze_kmem (default on), thresholds net_freeze_kmem_*. -> status part or None"""
    import net_canary as nc
    if not enabled or settings.get('net_freeze_kmem') is False:
        NET_CANARY['km']=None;return None
    p=_kmem_probe()
    held=nc.guard_held({'history':nc.history(row),'uptime':now['uptime'],'wall':now['wall'],'boot':now['boot'],'loop_guard':nc.KMEM_LOOP_GUARD,'max_per_hour':nc.KMEM_MAX_PER_HOUR})
    if NET_CANARY.get('km') is None:  # a12-72: after a monitor respawn the episode goes on from the RAM file; a stale one (over 120 s) is ignored
        NET_CANARY['km']=nc.episode_decode(_kmem_episode_read(),now['uptime'])
    prev=NET_CANARY.get('km')
    d,NET_CANARY['km']=nc.decide_kmem({'enabled':True,'uptime':now['uptime'],'ma_kb':p.get('ma_kb'),'load':p.get('load'),'su_kb':p.get('su_kb'),
                                       'held':held,'opts':settings},NET_CANARY.get('km'))
    if not isinstance(now['uptime'],(int,float)):  # Nano D3 / 72d D2: an unreadable uptime pass must not wipe a running episode, and nothing below can use it
        NET_CANARY['km']=prev;return {'action':'watch','reason':None,'code':None}
    _kmem_episode_write(nc.episode_encode(NET_CANARY['km']))
    o=nc.kmem_opts(settings)
    mb=lambda kb:'?' if kb is None else '%d'%(kb//1024)
    since=d['since'] if d['since'] is not None else now['uptime']
    why=('kernel memory pressure for %d s: MemAvailable %s MB (below %d MB), load %s (the 1 minute load, limit %d), SUnreclaim %s MB, reason %s'
         %(now['uptime']-since,mb(p.get('ma_kb')),o['ma_mb'],'?' if p.get('load') is None else '%.1f'%p['load'],o['load'],mb(p.get('su_kb')),d['reason']))
    if d['action']=='reboot':
        if not _canary_record_reboot(record,row,'kmem',now,{'reason':d['reason'],'ma_kb':p.get('ma_kb'),'su_kb':p.get('su_kb'),'load':p.get('load')}):
            _canary_record_failed('kmem',record,why)
            return {'action':'record-failed','reason':d['reason'],'code':nc.RECORD_FAILED}
        NET_CANARY['rf']={}
        _canary_log('%s: %s (the kernel / the GL MediaTek driver, not the product; conntrack alive): evidence to %s, the router reboots now '
                    '(option net_freeze_reboot)'%(nc.KMEM,why,PERSIST/nc.KMEM_DIR))
        _canary_spawn(nc.txhang_script(str(PERSIST/nc.KMEM_DIR)))
    elif d['action']=='held' and not NET_CANARY.get('km_held'):
        NET_CANARY['km_held']=True
        _canary_log('%s: %s, but the watch rebooted the router less than %d s ago or %d times within an hour: no reboot now (boot loop '
                    'guard); the hardware watchdog or the power decides'%(nc.HELD,why,nc.KMEM_LOOP_GUARD,nc.KMEM_MAX_PER_HOUR))
    return {'action':d['action'],'reason':d['reason'],'code':d['code']}


def net_canary_step(settings,freeze):
    """a12-70 A70-HANG A (net_canary.py; Lua twin: monitor.lua Monitor:net_canary_step): with net_freeze_reboot ON on a kernel without
    hung_task_panic (net_freeze NET-FREEZE-UNSUPPORTED) the events-workqueue canary (stat_refresh child every EVERY s; stuck STUCK s ->
    flash record, one line, sysrq reboot). After a boot the record is named once. Option off: nothing spawned or written. -> status or None
    a12-70 NETWD: with the option ON (any kernel) also the MediaTek TX-hang watch (net_txhang_step, status.net_canary.tx); both reboot
    paths share one record and one boot-loop guard (boot ID + uptime: Codex M7)."""
    import net_canary as nc
    import net_freeze as nf
    record=PERSIST/nc.RECORD
    if not NET_CANARY['told']:
        NET_CANARY['told']=True
        row=read_json(record,None)
        if isinstance(row,dict) and row.get('told') is not True:
            if row.get('kind')=='kmem':
                _canary_log('%s: the router was rebooted by the network freeze watch: kernel memory pressure (the GL MediaTek driver / the kernel, '
                            'not the product; %s); evidence %s'%(nc.KMEM,row.get('reason'),PERSIST/nc.KMEM_DIR))
            elif row.get('kind')=='txhang':
                _canary_log('%s: the router was rebooted by the network freeze watch: MediaTek frame engine TX hang (%s); evidence %s'
                            %(nc.TXHANG,'kernel line' if row.get('reason')=='kmsg' else 'TX and conntrack frozen',PERSIST/nc.TXHANG_DIR))
            else:
                _canary_log('%s: the router was rebooted by the network freeze canary: the events queue was stuck %d s (H1, mtkhnat); evidence %s'
                            %(nc.REBOOTED,int(row.get('stuck') or 0),record))
            row['told']=True
            try:atomic_json(record,row)
            except (OSError,ValueError):pass
    if not NET_CANARY.get('ash_told'):  # a12-72: the independent ash guard (homensai-vpn-kmemwatch) rebooted the router before this boot: named once
        NET_CANARY['ash_told']=True
        text=_canary_read(str(PERSIST/nc.KMEM_ASH_RECORD))
        if isinstance(text,str) and text.startswith('KMEM-ASH '):
            _canary_log('%s: the router was rebooted by the independent memory guard (homensai-vpn-kmemwatch; the kernel / the GL MediaTek driver, '
                        'not the product): %s; evidence folder net-kmem-ash-evidence (in %s or /overlay/hv-persist)'%(nc.KMEM_ASH,' '.join(text[:300].split()),PERSIST))
            target=str(PERSIST/nc.KMEM_ASH_RECORD);tmp=target+'.tmp'  # Nano D4: tmp + rename, a cut in the middle never leaves a half record
            try:
                with open(tmp,'w',encoding='utf-8') as stream:stream.write('TOLD '+text[:300])
                os.replace(tmp,target)
            except OSError:pass
    if settings.get('net_freeze_reboot') is not True:
        NET_CANARY['status']=None;net_txhang_step(False,record,None,None);net_kmem_step(False,record,None,None,settings);return None
    row=read_json(record,None)
    now={'wall':time.time(),'uptime':_canary_uptime(),'boot':_canary_boot()}
    tx=net_txhang_step(True,record,row,now,nc.confirm_s(settings.get('net_freeze_confirm_s',nc.CONFIRM_S)),nc.frozen_s(settings.get('net_freeze_frozen_s',nc.FROZEN)))
    if tx is not None and tx['action']=='reboot':
        return {'armed':True,'code':nc.TXHANG,'action':'reboot','stuck':None,'tx':tx,'kmem':None}
    km=net_kmem_step(True,record,row,now,settings)
    if km is not None and km['action']=='reboot':
        return {'armed':True,'code':nc.KMEM,'action':'reboot','stuck':None,'tx':tx,'kmem':km}
    if not (isinstance(freeze,dict) and freeze.get('code')==nf.UNSUPPORTED):
        return {'armed':True,'code':nc.ARMED,'action':'tx-only','stuck':None,'tx':tx,'kmem':km} if tx is not None else None
    start,done,pidfile=RUNTIME/nc.START,RUNTIME/nc.DONE,RUNTIME/nc.PID
    pid=nc.parse_pid(_canary_read(pidfile))
    alive=_canary_alive(pid) if pid else None  # a12-70 NANO-A: a killed child (process gone) is lost, not stuck
    d=nc.decide({'enabled':True,'supported':os.path.exists(nc.TRIGGER),'uptime':now['uptime'],'started':nc.parse_stamp(_canary_read(start)),
                 'done':nc.parse_stamp(_canary_read(done)),'alive':alive,'history':nc.history(row),'wall':now['wall'],'boot':now['boot']})
    if d['action']=='spawn':_canary_spawn(nc.child_script(str(start),str(done),str(pidfile)))
    elif d['action']=='reboot':
        stuck=int(d['stuck'])
        if _canary_record_reboot(record,row,'canary',now,{'stuck':stuck}):
            NET_CANARY['rf']={}
            _canary_log('%s: the events queue did not run for %d s (stat_refresh canary stuck; H1, mtkhnat): the router reboots now to end the network '
                        'freeze (option net_freeze_reboot)'%(nc.REBOOT,stuck))
            _canary_spawn(nc.REBOOT_SCRIPT)
        else:  # a12-71 OP-M1: no record, no reboot
            _canary_record_failed('canary',record,'the events queue did not run for %d s'%stuck)
            d={'action':'record-failed','stuck':d['stuck'],'code':nc.RECORD_FAILED}
    elif d['action']=='held' and not NET_CANARY['held']:
        NET_CANARY['held']=True
        _canary_log('%s: the events queue is stuck %d s but the canary rebooted less than %d s ago: no second reboot (boot loop guard); the '
                    'hardware watchdog or the power decides'%(nc.HELD,int(d['stuck']),nc.LOOP_GUARD))
    armed=d['action']!='unsupported'
    status={'armed':armed,'code':nc.RECORD_FAILED if d['action']=='record-failed' else (nc.ARMED if armed else nf.UNSUPPORTED),'action':d['action'],'stuck':d['stuck'],'tx':tx,'kmem':km}
    previous=NET_CANARY['status']
    if previous is None or previous.get('armed')!=armed:
        _canary_log('NET-FREEZE: canary '+('armed (%s, every %d s, stuck %d s)'%(nc.ARMED,nc.EVERY,nc.STUCK) if armed else 'unsupported: no '+nc.TRIGGER))
    NET_CANARY['status']=status
    return status


def lane_identity_pass(view,settings):
    """a12-65 F1 (lane_identity.py; Lua twin: monitor.lua Monitor:lane_identity_pass): the identities of the chosen lanes (flash, written
    only when they change), the re-binding of a renumbered lane (uci through the private change directory RUNTIME/lane-rebind: never
    another writer's staged changes; a failed step reverts the private delta and the lane stays NOT-FOUND), status.lanes.identity.
    -> the lane audit findings of lane_identity. The settings of this pass are updated in place after a commit."""
    import lane_identity as li
    path=PERSIST/li.FILE
    memory=LANE_IDENTITY['memory']
    if memory is None:
        memory=read_json(path,None)
        memory=memory if isinstance(memory,dict) else {}
    now=time.time()
    plan=li.resolve(view,settings,memory,now)
    applied=[]
    lock=None
    if plan['remaps']:
        # Nano X1 (a12-65 review): the commit runs under the control lock the settings writer holds (setup_config.save), taken
        # non-blocking here: a busy lock defers the remap to the next pass (no NOT-FOUND for it), never a lost owner save
        try:
            import fcntl
            RUNTIME.mkdir(mode=0o700,parents=True,exist_ok=True)
            lock=os.open(str(RUNTIME/'auto-control.lock'),os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600)
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except (OSError,ImportError):
            if lock is not None:os.close(lock)
            lock=None
            plan['deferred']=[r['from'] for r in plan['remaps']];plan['remaps']=[]
    # a12-66 (Nano -65 p4 X2): the control lock is released on every path (an unexpected error inside the remap never keeps it)
    try:
        if plan['remaps']:
            delta=RUNTIME/li.DELTA
            try:
                delta.mkdir(mode=0o700,parents=True,exist_ok=True)
                try:(delta/'homensai_vpn').unlink()  # a stale private delta of an earlier failed try is never committed
                except FileNotFoundError:pass
                # Nano round 2 X1: an owner save that ended after this pass read the settings is never overwritten - the words are read
                # again under the lock; changed = defer (the next pass plans from the new settings)
                for key in ('lanes_auto','lanes_character'):
                    got=subprocess.run(['uci','-q','-t',str(delta),'get','homensai_vpn.main.'+key],timeout=5,check=False,stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
                    out=got.stdout.decode('utf-8','replace').strip() if got.returncode==0 and isinstance(got.stdout,bytes) else ''
                    if out!=(settings.get(key) if isinstance(settings.get(key),str) else ''):raise LookupError('LANE-REBIND-STALE')
                for argv in li.uci_steps(plan,settings,str(delta)):
                    if subprocess.run(argv,timeout=10,check=False,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode!=0:
                        raise OSError('uci '+argv[4])
                li.apply(settings,plan)
                for r in plan['remaps']:
                    applied.append(r)
                    try:subprocess.run(['logger','-t','homensai-vpn',li.log_line(r)],timeout=5,check=False)
                    except (OSError,subprocess.SubprocessError):pass
            except LookupError:  # the settings changed meanwhile: defer, nothing was written
                plan['deferred']=[r['from'] for r in plan['remaps']];plan['remaps']=[]
            except (OSError,subprocess.SubprocessError):
                try:subprocess.run(['uci','-q','-t',str(delta),'revert','homensai_vpn'],timeout=5,check=False,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                except (OSError,subprocess.SubprocessError):pass
                plan['missing'].extend(r['from'] for r in plan['remaps']);plan['remaps']=[]
                try:subprocess.run(['logger','-t','homensai-vpn',li.REMAPPED+': uci write failed, the lane stays '+li.NOT_FOUND],timeout=5,check=False)
                except (OSError,subprocess.SubprocessError):pass
    finally:
        if lock is not None:os.close(lock)  # releases the flock
    kept=li.remember(memory,view,settings,now,applied)
    if kept!=memory:
        try:atomic_json(path,kept)
        except (OSError,ValueError):pass
    LANE_IDENTITY['memory']=kept
    view['identity']=li.public(plan)
    return li.findings(plan,kept,settings,now)


def lane_check_rows(rows,settings,state=None):
    """a12-57 (W2): the monitor's own check of every enabled lane protocol that has no pair row (lanes.check_targets; Lua twin:
    monitor.lua Monitor:lane_checks). The same probe and the same codes as the pair rows, one round per pass in its own
    thread (the pass never waits for it); the rows of the previous round are published (channel_state ignores a row older
    than FRESH). Only with option lanes on - otherwise nothing is measured, nothing is kept and status.lane_checks is not published."""
    state=LANE_CHECKS if state is None else state
    if settings.get('lanes') is not True:
        state['rows']={};return []
    import lanes,server_pick
    targets=lanes.check_targets(server_pick.project(read_json(RUNTIME/server_pick.RESULT,None)),settings,rows)
    stored=state['rows']
    out=[stored[iface] for iface in targets if iface in stored]
    state['rows']={iface:stored[iface] for iface in targets if iface in stored}
    job=state['job']
    if targets and (job is None or not job.is_alive()):
        profiles=[{'id':'lane:'+iface,'interface':iface,'administrative_state':'enabled'} for iface in targets]
        def run():
            try:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    results=list(pool.map(probe,profiles))
                if settings.get('lanes') is True:
                    state['rows'].update({p['interface']:lanes.check_row(p['interface'],r) for p,r in zip(profiles,results)})
            except Exception as error:sys.stderr.write('lane checks: %s\n'%error)
        state['job']=Thread(target=run,name='lane-checks',daemon=True);state['job'].start()
    return out


def shared_inventory(ttl):
    """inventory() reused for ttl seconds across sampler threads (bounded staleness, live route checks)."""
    from threading import Lock
    lock=Lock();cache={'at':None,'value':None}
    def read():
        with lock:
            now=time.monotonic()
            if cache['at'] is None or not 0<=now-cache['at']<ttl:
                cache['value']=inventory();cache['at']=now
            return cache['value']
    return read


def config_mtime():
    try:return os.stat('/etc/config/homensai_vpn').st_mtime_ns
    except OSError:return None


def monitor_poll_interval(settings, now=None):
    """Accelerate only a correlated bounded startup; never overlap probe rounds."""
    normal = settings['interval']
    now = time.time() if now is None else now
    try:
        import pair_auto
        state, request = pair_auto.read_state(), pair_auto.intent()
        if (request.get('mode') != 'on' or state.get('id') != request.get('id')
                or state.get('revision') != request.get('revision')):
            return normal
        began = state.get('started')
        if type(began) not in (int, float) or not math.isfinite(began) or not 0 <= now-began <= 180:
            return normal
        preparing = state.get('phase') == 'STARTING'
        if state.get('phase') == 'RUNNING':
            native = read_json(RUNTIME/'native-status.json', {})
            observed = native.get('time')
            preparing = (native.get('state') == 'ARMED' and native.get('mode') == 'continuous-pair'
                         and native.get('reason') in ('PAIR-CONNECTING', 'PAIR-WAITING-PROBES')
                         and type(observed) in (int, float) and math.isfinite(observed)
                         and -5 <= now-observed <= 30)
        return min(normal, 2) if preparing else normal
    except (OSError, ValueError, TypeError, KeyError):
        return normal


CRITICAL_SAVE_SPACING=60
PAGE_SAMPLE_OMIT=('vendor_generation','vendor_tunnel_id','interface')  # not used by the page; ~40% of status


def start_status_server():
    """Resident read-only answers for the page (status_server.py). Never a reason to stop monitoring."""
    try:
        from status_server import StatusServer
        from auto_live import snapshot as live
        return StatusServer(RUNTIME, PERSIST, {'status': status_reply, 'events': events_reply, 'history': history_reply},
                            live, read_json, stopping=lambda: STOP,
                            writers=dict({'pair_manual': pair_manual_reply},
                                         **{name: (lambda arguments, name=name: control_reply(name, arguments)) for name in CONTROL_METHODS})).start()
    except Exception:
        return None


def maintenance_refusal(method):
    """Plan item 54 (F-16): while the package hooks hold the maintenance marker the buttons that could switch or load
    anything are refused with MAINTENANCE-IN-PROGRESS (Stop, cancel and reads never are). None otherwise."""
    from maintenance import blocker
    code=blocker(PERSIST)
    if not code:
        try:
            from restore_point import control_blocker   # N1 (alpha12-25): a living restore / restored settings before the reboot
            code=control_blocker()
        except Exception:code=None
    if not code:return None
    if method in ('fault_start','speed_start','native_return'):return {'accepted':False,'code':code}
    return {'accepted':False,'queued':False,'completed':False,'blockers':[code]}


def control_reply(method, arguments):
    """Start/Stop Auto, the failure test and the probe/response settings: one answer for rpcd/agent.py and the socket."""
    if method=='fault_start':
        refused=maintenance_refusal(method)
        if refused:return refused
    if method in ('fault_start','fault_cancel'):
        from fault_control import start,cancel,FaultError
        try:return start(arguments) if method=='fault_start' else cancel() if not arguments else {'queued':False,'code':'FAULT-FIELDS'}
        except FaultError as error:return {'accepted':False,'code':str(error)}
    if method in ('setup_probe','setup_response','setup_stats'):
        from setup_config import save
        try:return save(arguments,{'setup_probe':'probe','setup_response':'response','setup_stats':'stats'}[method])
        except ValueError as error:
            return {'saved':False,'code':str(error) if re.fullmatch(r'[A-Z][A-Z0-9_-]{0,95}',str(error)) else 'SETUP-INVALID'}
    from auto_control import start, stop
    if method=='native_stop':
        if set(arguments)-{'request_source'}:raise ValueError('RPC-UNEXPECTED-ARGS')
        # A failure-simulation test is cleaned up even when the stop latch itself cannot be written.
        try:result=stop(runtime=RUNTIME,persist=PERSIST,request_source=arguments.get('request_source'))
        except (OSError,ValueError,subprocess.SubprocessError):result={'queued':False,'code':'STOP-UNCONFIRMED'}
        if (RUNTIME/'fault-intent.json').exists():
            from fault_control import cancel,FaultError
            try:result['fault_cleanup']=cancel().get('cleaned',False)
            except (FaultError,OSError,ValueError,subprocess.SubprocessError):result['fault_cleanup']=False
        return result
    if method=='native_start':
        return start(arguments['control_revision'],request_source=arguments.get('request_source')) if 'control_revision' in arguments and set(arguments)<={'control_revision','request_source'} else {'accepted':False,'blockers':['CONTROL-REVISION-STALE']}
    raise ValueError('RPC-UNEXPECTED-METHOD')


CONTROL_METHODS=('native_start','native_stop','fault_start','fault_cancel','setup_probe','setup_response','setup_stats')


def pair_manual_reply(arguments):
    """The owner's manual channel click; the same answer through rpcd/agent.py and the resident socket."""
    from pair_manual import request
    if not {'direction','control_revision'}<=set(arguments)<={'direction','control_revision','request_source','client_request_id'}:
        return {'accepted':False,'blockers':['PAIR-MANUAL-FIELDS']}
    refused=maintenance_refusal('pair_manual')
    if refused:return refused
    return request(arguments['direction'],arguments['control_revision'],request_source=arguments.get('request_source'),
                   client_request_id=arguments.get('client_request_id'))


def serve():
    RUNTIME.mkdir(mode=0o700, parents=True, exist_ok=True)
    for directory in (PERSIST, PERSIST/'session-recovery'):
        sweep_pending(directory)
    lock = os.open(str(RUNTIME/'agent.lock'), os.O_CREAT|os.O_RDWR|getattr(os, 'O_NOFOLLOW', 0), 0o600)
    fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
    server = start_status_server()
    try:
        monitor_loop()
    finally:
        # The socket disappears with the monitor: the plugin then answers through agent.py again.
        if server is not None:
            server.close()


INTERRUPTION=False  # only the daemon takes part (tests run monitor_loop with their own files)


def network_advisor_part():
    """The monitor's part of the network journal and the advisor (advisor.MonitorPart, 2.1.0-alpha13): the journal's
    single writer, the starter of the nightly `advisor.py run` (it lowers its own priority), the status field."""
    import advisor

    class IO:
        job=None

        def read(self,path):
            try:return Path(path).read_text(encoding='utf-8')
            except OSError:return None

        def write_ram(self,path,text):atomic_json(Path(path),json.loads(text))

        def write_flash(self,path,text):atomic_json(Path(path),json.loads(text))

        def spawn(self):
            if self.job is not None and self.job.poll() is None:return False
            try:self.job=subprocess.Popen([sys.executable or '/usr/bin/python3',str(Path(__file__).with_name('advisor.py')),'run'],
                                          stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,close_fds=True)
            except OSError:return False
            return True
    return advisor.MonitorPart(IO(),str(RUNTIME),str(PERSIST),time.time())


def _self_restart():
    """a12-70 A70-LEAK: the memory self-watch ends the monitor loop like a service stop (checkpoint, samplers closed);
    the process exits and procd's respawn starts a fresh monitor. No tunnel, route, firewall or Auto action."""
    global STOP
    STOP = True


def _mem_tick(watch):
    """One memory self-watch check (memwatch.py); True when the monitor ends now for a fresh start by procd."""
    if watch is None:
        return False
    try:
        if watch.tick(time.monotonic()):
            _self_restart()
            return True
    except Exception:
        pass
    return False


def monitor_loop():
    # Owner decision 31.10.2026: Auto the owner switched on comes back after a power cut (boot_resume.py)
    try:
        from boot_resume import start_thread as boot_resume
        boot_resume()
    except Exception:
        pass
    try:
        accounting, storage_error = restore()
    except (OSError, ValueError, KeyError, TypeError):
        accounting, storage_error = Accounting(), 'STORAGE-001'
    events, samples, last_save = [], [], time.monotonic()
    advisor_part=None
    # Interruption codes (owner request 01.11.2026, interruption.py): a monitor restarted by procd without a service
    # stop (crash, kill) is one event and one system log line. Lua: monitor.run.
    if INTERRUPTION:
        try:
            import interruption
            code=interruption.monitor_start(interruption.context(RUNTIME,PERSIST))
            if code:events.append({'time':time.time(),'code':code})
        except Exception:pass
    from stats_mode import diagnostic as stats_diagnostic,public as stats_public,WORK_SAMPLE_SECONDS,WORK_CHECKPOINT_SECONDS
    from latency_history import LatencyHistory
    from website_response_history import WebsiteResponseHistory,technical_history_tail
    from ping_response_history import PingResponseHistory
    from response_compare import ResponseCompare
    def load_histories(diagnosing):
        # Work mode: empty in-memory histories, never saved (the flash copies stay intact); only the ping history
        # is filled, in RAM, for the Channels chart (ping_response_history.work_observe).
        if not diagnosing:return LatencyHistory(),WebsiteResponseHistory(),PingResponseHistory(),ResponseCompare()
        return (LatencyHistory.load(PERSIST/'latency-history.json'),WebsiteResponseHistory.load(PERSIST/'website-response-history.json'),
                PingResponseHistory.load(PERSIST/'ping-response-history.json'),ResponseCompare.load(PERSIST/'response-compare.json'))
    diagnosing=stats_diagnostic()
    latency,website_history,ping_history,compare_history=load_histories(diagnosing);publication_history=website_history if diagnosing else WorkModeHistory(website_history)
    def saved_histories():
        return (latency,website_history,ping_history,compare_history) if diagnosing else (None,None,None,None)
    from telegram_report import deliver
    from failover_plan import plan
    from telegram_state import load as load_telegram_state, save as save_telegram_state
    telegram_saved,telegram_notice=load_telegram_state(PERSIST)
    telegram_job=None;telegram_public=None
    lane_memory=None  # lane_dispatch memory (step 3, dry run)
    lane_no_live=None  # a12-71: the lanes whose empty channel (SERVER-DEAD-NO-ALTERNATIVE) is already logged
    pick_job=None;warm_started=None;pick_started=None;pick_failed=[];pick_retried=[];pick_seen=None;pick_enabled=None;pick_event_seen=None  # server_pick.py rounds (2.1.0)
    last_server_health=None  # a12-66: status.server_health of the last pass (the Telegram snapshot)
    ext_state=None  # a12-70/-71 «Внешние причины» (ext_detect.py): the framework state, fixed size, kept between passes
    pick_lane_failed=[]  # a12-65: the failed lane interfaces the last round was started for
    server_pins=None  # server_pin.py: trust on first use of the servers' keys (option server_key_pin, default warn)
    def telegram_collect(job):
        # Applies a finished delivery: its saved state and its public answer. Runs only in the monitor thread.
        nonlocal telegram_saved,telegram_notice,telegram_public
        thread,holder,enabled=job
        if 'result' not in holder:
            telegram_public={'enabled':enabled,'code':'TELEGRAM-REPORT-UNAVAILABLE'};return
        public,saved,_=holder['result']
        if telegram_notice:public['storage_notice']=telegram_notice
        if saved!=telegram_saved:
            try:save_telegram_state(saved,PERSIST);telegram_notice=None
            except (OSError,ValueError):public['storage_error']='TELEGRAM-STATE-WRITE-FAILED'
        telegram_saved=saved;telegram_public=public
    speed_previous=None;speed_retention_check=0
    from vendor_observation import VendorObserver
    vendor_observer=VendorObserver()
    from icmp_ping import PingSampler, public as ping_public
    sampler_inventory=shared_inventory(3)
    ping_sampler=PingSampler(sampler_inventory,route_binding,paused=lambda:STOP or (RUNTIME/'speed-pause.json').exists())
    # The large-packet check of each probed channel (mtu_check.py): low rate, every probe while a black hole is suspected.
    global MTU_SCHEDULE
    from mtu_check import Schedule as MtuSchedule
    MTU_SCHEDULE=MtuSchedule()
    # Optional SQM (sqm.py): cake on the tunnel egress, off by default; its records live in RAM for the init script.
    import sqm
    sqm_state=read_json(RUNTIME/sqm.STATE_NAME,{})
    compare_samplers={}  # owner option "measure all methods": one extra sampler per other ping target
    from response_compare import enabled as compare_enabled,TARGETS as COMPARE_TARGETS
    from website_response import WebsiteSampler,public as website_public
    website_sampler=WebsiteSampler(sampler_inventory,route_binding,paused=lambda:STOP or (RUNTIME/'speed-pause.json').exists())
    # Owner probe level 1-5 and the optional automatic boost; every decision is recorded.
    from probe_policy import Booster
    booster=Booster(RUNTIME,PERSIST,atomic_json,read_json)
    # Passive suspicion between full checks (sysfs counters, rare `wg show`): only starts dense full checks.
    from suspicion import SuspicionWatcher,channels as suspicion_channels
    watcher=SuspicionWatcher()
    # GL sensors (GL-SENSORS-2026-11-04.ru.md, gl_sensors.py): WAN underlay echo + diagnosis, WireGuard events,
    # crash-log refresh; the same rules as the Lua monitor (gl_sensors.lua).
    from gl_sensors import Sensors as GlSensors
    gl=GlSensors(RUNTIME,PERSIST,repeater=lambda:command(['ubus','call','repeater','status'],timeout=2),
                 write_json=lambda path,value:atomic_json(Path(path),value))
    gl_pass_now=False
    import probe_target_log
    target_writer=probe_target_log.Writer(RUNTIME)  # per-target probe log (option probe_target_log, default on); RAM ring
    target_log_error=None
    # a12-33 trace ring (trace_ring.py, owner decision 15.11.2026 ~15:50): the result of every pass into a RAM ring, to flash only on
    # an event (switch, failure, stop; a ring of the run before at this start). The Python monitor has no per-second pulse.
    import trace_ring
    def _trace_log(text):
        try:command(['logger','-t','homensai-vpn',text],timeout=5)
        except Exception:pass  # noqa: BLE001
    trace=trace_ring.Ring(flash=str(PERSIST/'trace'),log=_trace_log);trace_watch=trace_ring.Watch()
    trace.survived()
    from scan_control import begin as begin_scan, finish as finish_scan
    import probe_plan
    grid_slot=None;plan_memo={'measured':{}}
    try:
        import memwatch
        def _mem_log(text):
            try:command(['logger','-t','homensai-vpn',text],timeout=5)
            except Exception:pass
        def _mem_config():
            try:
                with open('/etc/config/homensai-vpn','r',encoding='utf-8',errors='replace') as f:return f.read()
            except OSError:return None
        mem_watch=memwatch.Watch(RUNTIME,log=_mem_log,wall=time.time,config=_mem_config)
    except Exception:
        mem_watch=None
    while not STOP:
        from speed_pause import gate as speed_gate
        if speed_gate('monitor',quiescent=lambda:website_sampler.idle() and ping_sampler.idle() and all(s.idle() for s in compare_samplers.values())):
            _mem_tick(mem_watch)  # Nano X2: also during the speed test's quiet window (Lua: the 1 s watcher)
            time.sleep(1);continue
        from stats_reset import pending as reset_pending,apply as reset_apply,RESULT as RESET_RESULT
        reset_request=reset_pending(RUNTIME)
        if reset_request:
            # Owner reset of charts/statistics: archived first, then the counters start again from zero.
            # A failing reset never stops monitoring, and the page always gets a coded result.
            # Work mode holds empty histories: a reset works on the real flash copies and saves exactly those.
            reset_histories=(latency,website_history,ping_history,compare_history) if diagnosing else load_histories(True)
            try:
                reset_latency,reset_result=None,None
                accounting,reset_latency,reset_result=reset_apply(reset_request,accounting,reset_histories[0],time.time(),atomic_json,website_response=reset_histories[1],ping_response=reset_histories[2],compare_response=reset_histories[3],samples=samples)
                reset_histories=(reset_latency,)+tuple(reset_histories[1:])
                if diagnosing:latency=reset_latency
            except Exception:
                reset_result={'nonce':reset_request['nonce'],'scope':reset_request['scope'],'time':time.time(),'done':False,'code':'STATS-RESET-FAILED'}
            try:
                if reset_result.get('done'):checkpoint(accounting,*reset_histories);last_save=time.monotonic()
            except (OSError,ValueError):reset_result.update({'done':False,'code':'STORAGE-001'})
            if reset_result.get('done') and not diagnosing:
                from ping_response_history import work_reset
                try:work_reset(ping_history,reset_request['scope'],time.time())
                except (ValueError,TypeError):pass
            try:atomic_json(RUNTIME/RESET_RESULT,reset_result)
            except (OSError,ValueError):pass
        now_diagnosing=stats_diagnostic()
        if now_diagnosing!=diagnosing:
            if diagnosing:
                # The diagnostic window closed: its histories are saved once, then work mode keeps only what switching needs.
                try:checkpoint(accounting,*saved_histories());last_save=time.monotonic()
                except (OSError,ValueError):pass
            diagnosing=now_diagnosing
            latency,website_history,ping_history,compare_history=load_histories(diagnosing);publication_history=website_history if diagnosing else WorkModeHistory(website_history)
        scan_id=begin_scan(RUNTIME,read_json,atomic_json)
        config_stamp=config_mtime()
        started = time.monotonic()
        pass_slot=started
        published_status=None
        try:
            data = inventory()
            settings = data['settings']
            from retention_settings import days as retention_days
            accounting.apply_detail_retention(retention_days(settings),time.time())
            data['profiles']  # required key: KeyError when absent (the value is not used here)
            selected = {s['profile']: s for s in data.get('servers', []) if s.get('enabled')}
            observed = monitoring_profiles(data)[0]
            bound = probe_profiles(observed, settings)
            pass_slot=probe_plan.begin_slot(grid_slot,started)
            planned=pass_plan(bound,settings,booster,plan_memo)
            by_id={p['id']:p for p in bound}
            bound=[by_id[identifier] for identifier in planned['order']]
            global MONITOR_HTTP_SECONDS
            pass_dense = bool(booster.dense())  # published with each sample: the failure model's cadence (channel_model)
            MONITOR_HTTP_SECONDS = DENSE_HTTP_SECONDS if pass_dense else HTTP_SECONDS
            def timed(item):
                # the i-th measurement of the pass starts at its phase (probe_plan: the carrying primary last)
                left=started+item[1]-time.monotonic()
                if left>0:time.sleep(left)
                return probe(item[0])
            with ThreadPoolExecutor(max_workers=2) as pool:
                measured = list(pool.map(timed, zip(bound,planned['offsets'])))
            # Read metadata again after the network observations. Never attach a
            # former configured profile's success to its replacement on a tunnel.
            after_inventory=inventory()
            vendor_observation,measured=vendor_observer.observe(data,after_inventory,measured,time.time())
            mapped = {p['id']: p for p in measured}
            for identifier in planned['skip']:
                kept=probe_plan.carried(plan_memo['measured'].get(identifier),vendor_observation)
                if kept is not None:mapped[identifier]=kept
            rows = []
            for p in observed:
                row = dict(p)
                row.update(mapped.get(p['id'], {'code': 'PROFILE-INACTIVE' if not p.get('interface') or p.get('administrative_state') == 'disabled' else 'CHECK-LIMIT'}))
                custom = selected.get(p['id'], {})
                row['router_name'] = p['name']  # the provider/router profile name; the UI derives the country from it
                row['name'] = custom.get('name') or p['name']
                row['channel'] = custom.get('channel') or 'default'
                row['priority'] = custom.get('priority',100)
                rows.append(row)
            wan_devices=[]
            if time.time() >= 1704067200:
                wan_devices=sample_wan_counters(data,accounting,time.time(),settings['interval']*3)
                sample_counters(measured, accounting, time.time(), settings['interval']*3)
                accounting.track_activity(rows, time.time(), settings['interval']*3)
            else:
                storage_error = 'CLOCK-001'
            from reliability import failure_pair_context
            failure_pair=failure_pair_context(data,after_inventory)
            # Ping cadence is the owner's own setting (ping_interval, default 1 min); the website cadence
            # follows the probe level (shorter while boosting); the owner picks the metric.
            from probe_policy import response_metric,RESPONSE_METRICS,ping_interval,ping_valid_for
            metric=response_metric(settings)
            ping_sampler.configure(ping_interval(settings),RESPONSE_METRICS[metric] if metric!='websites' else None,ping_valid_for(settings))
            website_sampler.configure(booster.measure(settings))
            # Optional ICMP latency is cached by a separate bounded worker. It never enters health/Auto decisions.
            try:ping_sampler.apply(rows,failure_pair,time.time())
            except Exception:
                for row in rows:row['ping']=ping_public(row,'unavailable','PING-UNAVAILABLE')
            compare=compare_enabled(settings)
            primary_target=RESPONSE_METRICS[metric] if metric!='websites' else None
            for target in COMPARE_TARGETS:
                if not compare or target==primary_target:
                    if target in compare_samplers:compare_samplers.pop(target).close()
                    continue
                sampler=compare_samplers.get(target)
                if sampler is None:
                    sampler=compare_samplers[target]=PingSampler(sampler_inventory,route_binding,paused=lambda:STOP or (RUNTIME/'speed-pause.json').exists(),compare=True)
                sampler.configure(ping_interval(settings),target,ping_valid_for(settings))
                try:sampler.apply(rows,failure_pair,time.time())
                except Exception:pass
            if metric!='websites' and not compare:
                # Ping was chosen: no TLS handshakes to three sites at all.
                for row in rows:row['website_response']=website_public(row,'inactive','WEBSITE-NOT-SELECTED')
            else:
                try:website_sampler.apply(rows,failure_pair,time.time())
                except Exception:
                    for row in rows:row['website_response']=website_public(row,'unavailable','WEBSITE-UNAVAILABLE')
            for row in rows:
                row['role']='source' if row['id']==failure_pair.get('source') else 'target' if row['id']==failure_pair.get('target') else 'unknown'
            try:watcher.configure(suspicion_channels(rows))
            except Exception:watcher.configure([])
            # stall_sensor (GL-SENSORS-2026-11-04 item 3, stall.py): rx flat 3 s instead of 6 s while tx grows
            from stall import enabled as stall_enabled,STALL_SECONDS as GL_STALL_SECONDS
            from suspicion import STALL_SECONDS as OLD_STALL_SECONDS
            watcher.stall_seconds=GL_STALL_SECONDS if stall_enabled(settings) else OLD_STALL_SECONDS
            failure_context=read_json(RUNTIME/'native-status.json', {})
            pass_samples=[]
            for row in measured:
                accounting.observe(row,max_gap=settings['interval']*3,native=failure_context,pair=failure_pair)
                samples.append(dict({k: row.get(k) for k in ('id','time','code','rtt_ms','https_success','dns_ok',
                    'interface','vendor_tunnel_id','vendor_generation')},dense=pass_dense))
                pass_samples.append(samples[-1])
            if probe_target_log.enabled(settings):
                # what every target answered in this pass, for the two Auto channels; reads the pass, measures nothing
                try:
                    target_writer.record([row for row in measured if row.get('id') in (failure_pair.get('source'),failure_pair.get('target'))],
                                         None,pass_dense,time.time())
                    target_log_error=None
                except (OSError,ValueError,TypeError,KeyError) as error:
                    if target_log_error!=str(error):
                        target_log_error=str(error);sys.stderr.write('probe target log: %s\n'%error)
            try:
                trace.record('pass',[{'id':row.get('id'),'code':row.get('code'),'rtt':row.get('rtt_ms'),'https':row.get('https_success')}
                                     for row in measured if isinstance(row,dict)])
                active=failure_context.get('active') if isinstance(failure_context,dict) else None
                intent=read_json(RUNTIME/'pair-auto-control.json',{})
                for reason in trace_watch.observe(active,{row.get('id'):row.get('code') for row in measured if isinstance(row,dict)},
                                                  intent.get('mode') if isinstance(intent,dict) else None):
                    trace.event(reason,detail=trace_watch.detail if reason=='failure' else None)  # a12-34: failed channels in the line
            except Exception:pass  # noqa: BLE001 -- observation-grade
            kept=86400*retention_days(settings) if diagnosing else WORK_SAMPLE_SECONDS  # work mode: decisions need minutes
            samples = [s for s in samples if (s.get('time') or 0) >= time.time()-kept][-10000:]
            # The failure model's view of the pair channels (channel_model; one source for the page, the history and
            # the dense confirmation below). Auto decides with the same function over the same samples.
            failure_models={}
            try:
                from channel_model import row_view
                from observation_freshness import valid_for as observation_valid_for
                for row in rows:
                    if row.get('id') is not None and row['id'] in (failure_pair.get('source'),failure_pair.get('target')):
                        view=row_view(samples,row,time.time(),observation_valid_for(settings),settings)
                        if view is not None:row['failure_model']=failure_models[row['id']]=view
            except (ValueError,TypeError,KeyError,AttributeError):failure_models={}
            try:
                from speed_test import observe_traffic, automatic_new, active_job, cancel as cancel_speed
                observe_traffic(wan_devices or measured,scope='wan' if wan_devices else 'vpn')
                if active_job() and any(p.get('code') in ('VPN-001','VPN-003','DNS-001','VPN-MTU') for p in measured):cancel_speed()
                speed_previous=automatic_new(rows,speed_previous)
                if time.monotonic()-speed_retention_check>=60:
                    from speed_test import prune_history
                    prune_history();speed_retention_check=time.monotonic()
            except Exception:events.append({'time':time.time(),'code':'SPEED-MONITOR-UNAVAILABLE'})
            if settings.get('platform')=='plain-openwrt':  # item 159 F-09: a dead WireGuard server is VPN-001, not VPN-003
                try:
                    from plain_openwrt import mark_dead_peers
                    mark_dead_peers(rows,time.time())
                except Exception as error:sys.stderr.write('dead peer check: %s\n'%error)
            plain_lanes_pass=None
            if settings.get('platform')=='plain-openwrt':
                # R31 (owner 12.11.2026): Auto of the plain OpenWrt lanes, like the GL lanes, in both monitors (Lua twin:
                # monitor.lua). Nothing unless the owner turned the mode on; the owner's Start/Stop decides.
                try:
                    import plain_lane_apply
                    plain_lanes_pass=plain_lane_apply.monitor_pass(plain_lane_apply.RealIO(),rows)
                except Exception as error:
                    sys.stderr.write('plain lanes: %s\n'%error);events.append({'time':time.time(),'code':'PLAIN-APPLY-FAILED'})
            lane_checks=[]
            try:lane_checks=lane_check_rows(rows,settings)
            except Exception as error:sys.stderr.write('lane checks: %s\n'%error)
            current = {p['id']: p.get('code') for p in rows}
            previous = read_json(RUNTIME/'status.json', {}).get('profiles', [])
            old = {p['id']: p.get('code') for p in previous}
            for key, code in current.items():
                if key not in old or old[key] != code:
                    role='source' if key==failure_pair.get('source') else 'target' if key==failure_pair.get('target') else 'unknown'
                    measured_row=next((p for p in rows if p['id']==key),{})
                    events.append(dict({'time':time.time(),'profile':key,'role':role,'code':code or 'OK'},
                        **{k:measured_row[k]for k in('https_success','dns_ok','probe_checks')if k in measured_row},
                        measurement_time=measured_row.get('time'),website_response=measured_row.get('website_response')))
            if storage_error:
                events.append({'time': time.time(), 'code': storage_error})
            status = {'version': VERSION, 'mode': 'monitor', 'time': time.time(), 'profiles': rows,
                      'accounting': accounting.public_export(), 'samples': samples[-1000:], 'events': events[-300:],
                      'capabilities': {'native_apply': False, 'reason': 'GL.iNet worker/firewall transaction is not device-validated'},
                      'scope': 'IPv4 router-originated HTTPS/DNS, not LAN/IPv6 validation',
                      'storage_error': storage_error}
            from observation_freshness import attach as attach_observation_freshness
            attach_observation_freshness(status,settings)
            if lane_checks:status['lane_checks']=lane_checks  # a12-57 (W2), only with option lanes
            status['uplink_observation']=data.get('uplink_observation',{'state':'UNKNOWN'})
            # WAN down versus tunnel down (wan_diag.py): Auto reads its hold through failure_diagnosis.diagnose
            try:
                from observation_freshness import valid_for as gl_valid_for
                gl.configure(settings,wan_devices,rows,failure_pair)
                status['wan_diagnosis']=gl.pass_(rows,failure_pair,time.time(),gl_valid_for(settings),settings,status['uplink_observation'])
            except Exception:pass
            status['vendor_observation']=vendor_observation
            status['package']=package_version()
            if sqm.active(settings,sqm_state):
                try:
                    new_state,status['sqm']=sqm.sync(settings,measured,sqm_state,sqm.execute,time.monotonic())
                    if new_state!=sqm_state:atomic_json(RUNTIME/sqm.STATE_NAME,new_state);sqm_state=new_state
                except (OSError,ValueError,TypeError,KeyError):
                    status['sqm']={'enabled':settings.get('sqm_enabled') is True,'kbit':None,'code':'SQM-APPLY-FAILED','devices':{}}
            from failure_diagnosis import explain
            status['decision_explanation']=explain(status,settings,time.time())
            status['failover_plan']=plan(status,settings,time.time())
            from candidate_hierarchy import rank_candidates
            status['candidate_recommendations']=rank_candidates(rows,data.get('servers',[]),samples,status['failover_plan'].get('source',settings.get('plan_source','')),time.time(),max_age=settings.get('interval',10)*3,observation=vendor_observation,settings=settings)
            status['native_failover']=native_public(read_json(RUNTIME/'native-status.json', {'state':'SERVICE-STOPPED'}),
                                                    settings.get('monitor_only') is True,monitor_only_code(settings),time.time())
            try:  # a12-54 (U1): remember how long Auto took to come back after this boot (once per boot; Lua: monitor tick)
                import boot_return
                from auto_control import public_status as auto_public_status
                boot_return.note(status['native_failover'].get('state'),fast_boot_uptime(),auto_public_status())
            except Exception:pass  # noqa: BLE001 -- observation only
            try:
                booster.note_wait(settings,status.get('vendor_observation'),failure_pair,status['native_failover'],time.time())
                booster.observe(settings,measured,failure_pair,status['native_failover'].get('state'),time.time(),models=failure_models or None)
                plan_memo.update(rows={row['id']:row for row in rows},pair=failure_pair,native=status['native_failover'].get('state'))
                plan_memo['measured'].update((row['id'],row) for row in measured)
                status['probe_plan']={'order':planned['order'],'skip':planned['skip'],'offsets':planned['offsets']}
                # the WAN is proven up and only the primary fails: its dense confirmation starts now (never a switch)
                if gl.hasten and failure_pair.get('source'):
                    booster.suspect(settings,[{'profile':failure_pair['source'],'reason':'wan-ok-tunnel-down','evidence':{}}],
                                    failure_pair,status['native_failover'].get('state'),time.time())
                if gl.restored:gl_pass_now=True  # the WAN came back: check both channels at once
                status['probe_policy']=booster.public(settings,time.time())
                from probe_policy import response_metric
                status['response_metric']=response_metric(settings)
            except (OSError,ValueError,TypeError,KeyError):status['probe_policy']={'code':'PROBE-POLICY-UNAVAILABLE'}
            from stats_mode import storage as stats_storage
            from retention_settings import public as retention_public,capacity as retention_capacity,resolve as retention_resolve
            # the owner's retention (time or size) with its size model, and the room the page warns about
            status['stats_mode']=dict(stats_public(),storage=stats_storage(RUNTIME,PERSIST),retention=retention_public(settings),capacity=retention_capacity(PERSIST))
            budgets=retention_resolve(settings)  # size mode: the minute-row files keep to their share when saved
            latency.byte_budget=budgets['latency_bytes'];website_history.byte_budget=budgets['response_bytes'];ping_history.byte_budget=budgets['response_bytes']
            if diagnosing:latency.observe(status,settings,time.time())
            status['latency_history']=technical_history_tail(latency.public(),time.time())
            try:
                from probe_policy import response_metric
                if response_metric(settings)=='websites':
                    if diagnosing:website_history.observe(status,settings,time.time())
                    status['website_response_history']=website_history.public(time.time())
                else:
                    # Work mode: RAM-only rows of the last day for the Channels chart, never saved (ping_response_history)
                    if diagnosing:ping_history.observe(status,settings,time.time())
                    else:
                        from ping_response_history import work_observe
                        work_observe(ping_history,status,settings,time.time())
                    status['website_response_history']=ping_history.public(time.time())
                if compare_enabled(settings):
                    if diagnosing:compare_history.observe(status,failure_pair,time.time())
                    status['response_compare']=compare_history.public(time.time())
            except Exception:
                from website_response import METRIC,TARGET_SET
                status['website_response_history']={'metric':METRIC,'target_set':TARGET_SET,'rows':[],'coverage_rows':[],'notice':'WEBSITE-HISTORY-UNAVAILABLE'}
            native=status['native_failover']
            from reliability import active_controller
            from pair_auto import read_state as pair_state, intent as pair_intent
            try:active=active_controller(native,pair_state(),pair_intent(),time.time())
            except (OSError,ValueError,TypeError):active=False
            accounting.reliability.controller(active,time.time(),max_gap=settings['interval']*3)
            from route_history import observed_route
            route_kind=observed_route(status,time.time())
            if accounting.reliability.routes.observe(route_kind,time.time(),max_gap=settings['interval']*3):accounting.reliability.critical=True
            # the network journal (single writer) and the advisor's status field (advisor.MonitorPart; Lua: monitor.lua)
            # R7: the history is read first, so the journal can tell the owner's switches from Auto's (netjournal.owner_time)
            native_history=native_history_public()
            try:
                from netjournal import owner_time
                if advisor_part is None:advisor_part=network_advisor_part()
                status['network_advisor']=advisor_part.pass_(pass_samples,failure_pair,route_kind,(status.get('native_failover') or {}).get('state'),
                                                              settings,time.time(),time.localtime().tm_gmtoff,time.monotonic(),
                                                              owner_time((native_history or {}).get('events') if isinstance(native_history,dict) else None))
            except Exception:status['network_advisor']={'code':'ADVISOR-UNAVAILABLE'}
            status['accounting']['reliability']=accounting.reliability.public()
            status['native_history']=native_history
            status['stats_reset']=read_json(RUNTIME/'stats-reset-result.json',None)
            status['writer_alarm']=writer_alarm_field()  # R3: a long WRITER-UNRESOLVED (Telegram notice, page warning)
            try:
                freeze=net_freeze_step(settings)  # a12-65 F7 (default off; Lua: monitor.net_freeze_step)
                if freeze is not None:status['net_freeze']=freeze
            except Exception:freeze=None  # noqa: BLE001 - an option step never stops the pass
            try:
                canary=net_canary_step(settings,freeze)  # a12-70 A70-HANG A (default off; Lua: monitor.net_canary_step)
                if canary is not None:status['net_canary']=canary
            except Exception:pass  # noqa: BLE001 - an option step never stops the pass
            from auto_control import public_status
            status['auto_control']=public_status()
            from system_readiness import snapshot as readiness_snapshot
            status['system_readiness']=readiness_snapshot(settings=settings)
            try:
                from speed_test import public_status as speed_status
                status['speed_tests']=speed_status()
            except (OSError,ValueError,KeyError):status['speed_tests']={'code':'SPEED-STATUS-UNAVAILABLE','results':[]}
            if telegram_notice=='TELEGRAM-STATE-CORRUPT':
                status['telegram']={'enabled':bool(settings.get('telegram_enabled')),'code':telegram_notice}
            else:
                # A slow Telegram send (up to 15 s per report) must not delay the next channel check: one delivery
                # runs at a time in its own thread on a copy of this pass, and its result is applied here next pass.
                if telegram_job is not None and not telegram_job[0].is_alive():
                    telegram_collect(telegram_job);telegram_job=None
                if telegram_job is None and not settings.get('telegram_enabled'):
                    telegram_public={'enabled':False}
                elif telegram_job is None:
                    try:
                        # a12-66: the dead servers of the last pass (this pass computes them after the Telegram start)
                        holder={};snapshot=json.loads(json.dumps(dict(status,accounting=accounting.export(),server_health=last_server_health)))
                        saved_copy=json.loads(json.dumps(telegram_saved))
                        def telegram_run(snapshot=snapshot,saved=saved_copy,holder=holder):
                            try:holder['result']=deliver(snapshot,saved,time.time())
                            except Exception:pass
                        thread=Thread(target=telegram_run,name='telegram',daemon=True)
                        telegram_job=(thread,holder,bool(settings.get('telegram_enabled')));thread.start()
                    except Exception:
                        telegram_job=None;telegram_public={'enabled':bool(settings.get('telegram_enabled')),'code':'TELEGRAM-REPORT-UNAVAILABLE'}
                status['telegram']=dict(telegram_public) if telegram_public else {'enabled':bool(settings.get('telegram_enabled'))}
            # Best server inside a channel (server_pick.py, 2.1.0, off by default): one round at a time in its own thread,
            # at most every 10 min and right after a channel newly failed; the published block is its RAM file.
            try:
                import server_pick
                picked=server_pick.project(read_json(RUNTIME/server_pick.RESULT,None))
                # server display standard: the live kernel peer of a channel is the address in use of its current server
                import server_place;picked=server_place.live(picked,rows)
                if pick_seen is None:pick_seen=picked['time'] if picked else False
                elif picked:
                    fresh=server_pick.events(picked,pick_seen if pick_seen is not False else None)
                    events.extend(fresh);status['events']=(status['events']+fresh)[-300:];pick_seen=picked['time']
                # stage 2: the Auto supervisor's own server changes (SERVER-PICKED / SERVER-PICK-FAILED ...) are history events too
                outcome=read_json(RUNTIME/server_pick.EVENT,None)
                if pick_event_seen is None:pick_event_seen=outcome.get('time') if isinstance(outcome,dict) else False
                elif isinstance(outcome,dict):
                    fresh=server_pick.events(outcome,pick_event_seen if pick_event_seen is not False else None,server_pick.OUTCOME_CODES)
                    events.extend(fresh);status['events']=(status['events']+fresh)[-300:]
                    if fresh:pick_event_seen=outcome['time']
                failed=server_pick.failed_interfaces(rows)
                # a channel that recovered and fails again is a new failure (MT3000 02.11.2026: the second failure of the
                # reserve within 10 min started no round)
                pick_failed=[iface for iface in pick_failed if iface in failed]
                pick_retried=[iface for iface in pick_retried if iface in failed]
                if pick_job is None or not pick_job.is_alive():
                    retry=server_pick.carrying_retry(picked,pick_failed,pick_retried,pick_started,time.monotonic());pick_failed,pick_retried=retry['failed'],retry['retried']
                if pick_enabled is not (settings.get('server_pick') is True and not own_vpn_owns_tunnels()):pick_started=None  # the owner switch changed (or the own VPN module took the tunnels): a round now, NOT on every pass while it owns them (a12-72d, Nano kmemfull-B)
                # a12-65 (A-DESIGN §4.1, root A1; lua/monitor.lua: the same): a failed lane check starts a round too (measured even
                # with the owner switch off, never a hand-off); only the pair's tunnels may get a hand-off (request pair)
                import lane_dispatch as _ld
                import lanes as _lanes
                lane_failed=_lanes.failed_lane_interfaces(status.get('lane_checks')) if _ld.repair_on(settings) else []
                pick_lane_failed=[iface for iface in pick_lane_failed if iface in lane_failed]
                # a12-65 (Nano X1): while a lane stays failed a new round every RETRY_AGAIN s (the probe window of a long list moves)
                lane_again=bool(lane_failed) and pick_started is not None and time.monotonic()-pick_started>=server_pick.RETRY_AGAIN
                if (pick_job is None or not pick_job.is_alive()) and (server_pick.due(pick_started,pick_failed+pick_lane_failed,failed+lane_failed,time.monotonic()) or lane_again):
                    request={'enabled':settings.get('server_pick') is True and not own_vpn_owns_tunnels(),'auto_on':(status.get('auto_control') or {}).get('requested')=='on','failed':failed,
                             'model':server_pick.model_name(settings.get('server_pick_model')),
                             'server_first':settings.get('server_first') not in (False,'0'),  # a12-71 (LOGIC-71): hand-offs of a failed CARRYING pair tunnel too
                             'server_order':server_pick.order_name(settings.get('server_order')),  # owner 23.11.2026: 'fastest' (default) | 'list' (GL's list order)
                             # registry lookup of server countries (server_place.py): owner switch, default on
                             'country_lookup':settings.get('server_country_lookup') is not False}
                    if lane_failed:request['measure']=lane_failed
                    request['account_other']=settings.get('account_sessions_other');request['account_limit']=settings.get('account_sessions_limit')  # a12-70
                    import channel_model as _cmr
                    request['fresh']=_cmr.server_first_fresh(settings)  # a12-72e (A5): the skip of a failed server of a failed tunnel lasts this long
                    pair_ifaces=[v.split(':',1)[1] for v in (settings.get('plan_source_tunnel'),settings.get('plan_target_tunnel'))
                                 if isinstance(v,str) and ':' in v and v.split(':',1)[1]]
                    if pair_ifaces:request['pair']=pair_ifaces
                    pick_job=Thread(target=server_pick.job,args=(server_pick.router_io(str(RUNTIME)),request,time.time()),name='server-pick',daemon=True)
                    pick_started=time.monotonic();pick_failed=failed;pick_enabled=request['enabled'];pick_lane_failed=lane_failed;pick_job.start()
                elif pick_job is None or not pick_job.is_alive():
                    # owner 23.11.2026: the background check of the candidates (server_pick.warm_job): while no channel fails and no round
                    # runs, every server_warm_every s; the same slot as the round (never next to it). lua/monitor.lua: the same
                    import channel_model as _cm
                    warm_every=_cm.server_warm_every(settings);now_m=time.monotonic()
                    if (settings.get('server_pick') is True and not own_vpn_owns_tunnels() and _cm.server_warm_on(settings) and _cm.server_first_on(settings) and not failed and not lane_failed
                            and (warm_started is None or now_m-warm_started>=warm_every)):
                        pair_w=[v.split(':',1)[1] for v in (settings.get('plan_source_tunnel'),settings.get('plan_target_tunnel')) if isinstance(v,str) and ':' in v and v.split(':',1)[1]]
                        if pair_w:
                            wreq={'enabled':True,'warm':True,'warm_only':True,'every':warm_every,'failed':[],'pair':pair_w}
                            pick_job=Thread(target=server_pick.job,args=(server_pick.router_io(str(RUNTIME)),wreq,time.time()),name='server-warm',daemon=True)
                            warm_started=now_m;pick_job.start()
                status['server_pick']=picked
            except Exception:status['server_pick']=None
            # a12-66 (owner 21.11.2026, server_health.py; lua/monitor.lua: the same): dead servers of every channel with the evidence
            # and the replacement advice; the current server of a channel whose check passed is stamped «works» (at most every 6 h)
            try:
                import server_health
                def _health_read(path):
                    try:return Path(path).read_text(encoding='utf-8')
                    except OSError:return None
                def _health_write(path,text):
                    atomic_json(Path(path),json.loads(text));return True
                health_io={'runtime':str(RUNTIME),'persist':str(PERSIST),'read':_health_read,'write':_health_write}
                health_now=time.time()
                server_health.remember_k(health_io,settings.get('dead_server_after'),settings.get('server_auth_fails'))  # Nano d2 D4: written only when it changes; a12-70: + AUTH_FAILED threshold
                if status.get('server_pick'):server_health.monitor_ok(health_io,status['server_pick'],rows,health_now)
                status['server_health']=server_health.view(server_health.read(health_io),status.get('server_pick'),health_now,
                                                           settings.get('dead_server_after'),server_health.allow_other_of(settings.get('lanes_config')))
            except Exception:status['server_health']=None
            last_server_health=status.get('server_health')
            # a12-70/-71 «Внешние причины» (owner 22.11 14:05-14:30; ext_detect.py, EXT-CONTRACT.md): the slider provider_check, the
            # button request, the scheduled one-shot check in a daemon thread (nothing stays after it), the passive watch on «∞».
            # Only reports: nothing here switches anything.
            try:
                import ext_detect,server_pick as _ext_sp
                ext_io=_ext_sp.router_io(str(RUNTIME))
                ext_io.update(remove=lambda path:Path(path).unlink(),now=time.time,sleep=time.sleep)
                if ext_state is None:
                    ext_state=ext_detect.load(ext_io['read'](str(RUNTIME)+'/'+ext_detect.FILE))
                    try:ext_detect.load_persist(ext_state,(PERSIST/ext_detect.PERSIST_FILE).read_text(encoding='utf-8'))
                    except OSError:pass
                def _ext_revert():
                    # the 1h -> day revert into uci (private change directory; only while the stored step is still 1h)
                    delta=RUNTIME/ext_detect.DELTA;delta.mkdir(mode=0o700,parents=True,exist_ok=True)
                    try:(delta/'homensai_vpn').unlink()
                    except FileNotFoundError:pass
                    got=subprocess.run(['uci','-q','-t',str(delta),'get','homensai_vpn.main.provider_check'],timeout=5,check=False,
                                       stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
                    if got.returncode!=0 or got.stdout.decode('utf-8','replace').strip()!='1h':return False
                    for argv in ext_detect.revert_steps(str(delta)):
                        if subprocess.run(argv,timeout=10,check=False,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode!=0:return False
                    return True
                def _ext_uci():
                    got=subprocess.run(['uci','show','route_policy'],timeout=5,check=False,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL).stdout
                    got+=b'\n'+subprocess.run(['uci','show','network'],timeout=5,check=False,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL).stdout
                    return _ext_sp.parse_uci(got.decode('utf-8','replace'))
                def _ext_run(name):
                    # a12-71 ext_inputs (only on the watch «∞», at most once a minute): two fixed bounded commands, no shell
                    argv={'iwinfo_apcli':['iwinfo','apcli0','info'],'df_overlay':['df','-k','/overlay']}.get(name)
                    if argv is None:return None
                    rc,text=ext_io['run'](argv,5)
                    return text if rc==0 else None
                import glob as _ext_glob
                ext_io['inputs_io']={'read':ext_io['read'],'glob':lambda pattern:sorted(_ext_glob.glob(pattern))[:256],'run':_ext_run,
                                     'runtime':str(RUNTIME),'now':time.time}
                ext_io.update(wan_ok=lambda:_ext_sp.wan_ok(ext_io),uci_revert=_ext_revert,persist_write=lambda text:(PERSIST/ext_detect.PERSIST_FILE).write_text(text,encoding='utf-8'))
                try:ext_health=server_health.read(health_io)
                except Exception:ext_health=None
                ext_pick=status.get('server_pick') if isinstance(status.get('server_pick'),dict) else {}
                ext_tunnels={r.get('tunnel_id'):{'interface':r.get('interface'),'protocol':r.get('protocol')} for r in ext_pick.get('tunnels') or [] if isinstance(r,dict)}
                ext_status=dict(status,_health_state=ext_health)
                status['external_causes']=ext_detect.agent_pass(ext_state,ext_io,ext_status,settings,time.time(),
                    probe=ext_detect.probe_with(_ext_sp,ext_io,ext_tunnels,_ext_uci),
                    start_thread=lambda fn:Thread(target=fn,name='ext-check',daemon=True).start())
                status['provider_diagnosis']=ext_detect.provider_diagnosis(status['external_causes']['active'])
                if isinstance(ext_status.get('ext_inputs'),dict):status['ext_inputs']=ext_status['ext_inputs']
            except Exception:status['external_causes']=None;status['provider_diagnosis']=None
            # Lanes, mode 1 step 1 (lanes.py; Lua: monitor.lua): only watch - the proposal and the ladder statistics from
            # the readings this pass already has; no I/O, nothing is switched
            identity_findings=None  # a12-65 F1
            try:
                import lanes
                status['lanes']=lanes.view(status.get('server_pick'),settings,status,time.time())
                if plain_lanes_pass is not None:status['plain_lanes']=plain_lanes_pass  # R31, plain OpenWrt only
                # a12-65 F1 (lane_identity.py; Lua: monitor.lane_identity_pass): a renumbered chosen lane is re-bound by its rule
                # (owner setting lanes_rebind, on by default), else LANE-AUTO-NOT-FOUND; both become lane audit findings below
                if isinstance(status['lanes'],dict) and settings.get('lanes') is True:
                    try:identity_findings=lane_identity_pass(status['lanes'],settings)
                    except Exception:identity_findings=None  # noqa: BLE001 - observation only, never stops the pass
                # a12-19 (owner 12.11.2026): the wizard's lane name everywhere a lane is named (lane_free.name_purposes)
                import lane_free;lane_free.name_purposes(status['lanes'],settings)
                # step 3 (lane_dispatch.py): the shared dispatcher for the ONE extra lane the owner chose; with option
                # lanes off it only answers 'off' and touches nothing. Step 3b: the lane journal (flash) gives the mutex,
                # the lane applies of the shared budget and the carrying protocol; an executable decision is handed to
                # the Auto supervisor (lane_apply.REQUEST, RAM): pair_auto.lane_start applies it inside its lock
                if isinstance(status['lanes'],dict):
                    import lane_dispatch
                    busy=False
                    # a12-65: the dead-server repair needs the dispatcher with an empty lanes_auto too (lane_server_repair, absent = on)
                    if settings.get('lanes') is True and (settings.get('lanes_auto') or lane_dispatch.repair_on(settings)):
                        import server_pick as _sp
                        import lane_apply as _la
                        _io=_sp.router_io(str(RUNTIME))
                        # step 4: every lane of lanes_auto (decide_all: one apply at a time by character priority)
                        try:rec=json.loads(_io['read'](str(PERSIST/_la.JOURNAL)) or 'null')
                        except (ValueError,TypeError):rec=None
                        rec=rec if isinstance(rec,dict) else None
                        now=time.time();ctx=lane_dispatch.context(status,False);ctx.update(_la.journal_context(rec,None,now))
                        # a12-65: what the repair needs from the server block and the server change memory
                        try:spstate=json.loads(_io['read'](str(RUNTIME/_sp.STATE)) or '{}')
                        except (ValueError,TypeError):spstate=None
                        ctx['repair']=lane_dispatch.repair_context(status.get('server_pick'),spstate,now)
                        contexts={}
                        ids=list(lane_dispatch.chosen(settings))
                        if lane_dispatch.repair_on(settings):
                            ids+=[str(l['lane_id']) for l in status['lanes']['lanes'] if isinstance(l,dict) and l.get('standard') is not True
                                  and isinstance(l.get('lane_id'),int) and str(l['lane_id']) not in ids]
                        for lid in ids:
                            lane=next((l for l in status['lanes']['lanes'] if str(l.get('lane_id'))==lid),None)
                            busy=any(_sp.vendor_busy(p['tunnel_id'],_io) for p in (lane or {}).get('protocols') or [])
                            own=_la.journal_context(rec,int(lid),now)
                            contexts[lid]={'vendor_busy':busy,'lane_carrying':own['lane_carrying'],'lane_retry_after':own['lane_retry_after']}
                        dispatch,lane_memory=lane_dispatch.decide_all(status['lanes'],settings,ctx,now,lane_memory,contexts)
                        status['lanes']['dispatch']=dispatch['primary'];status['lanes']['dispatches']=dispatch['decisions']
                        # a12-71: SERVER-DEAD-NO-ALTERNATIVE reaches the log once per lane episode (it was only in the decision)
                        try:  # the log line never disturbs the dispatch that follows
                            no_live_lines,lane_no_live=lane_dispatch.no_live_lines(dispatch['decisions'],lane_no_live)
                            for line in no_live_lines:
                                try:subprocess.run(['logger','-t','homensai-vpn',line],timeout=5,check=False)
                                except (OSError,subprocess.SubprocessError):pass
                        except Exception:pass  # noqa: BLE001 - observation only (the memory stays as it was: no duplicate line)
                        if dispatch.get('borrow') is not None:status['lanes']['borrow']=dispatch['borrow']  # a12-19: level 2, decision only
                        if rec is not None:
                            status['lanes']['apply']={k:rec.get(k) for k in ('phase','kind','lane_id','time','note','retry_after','country_change','server_line','check','purpose','code')}  # a12-65: code
                        row=_la.request(status['lanes']['dispatch'],time.time())
                        if row is not None:_io['write'](str(RUNTIME/_la.REQUEST),json.dumps(row,sort_keys=True,separators=(',',':')))
                    else:
                        lane_no_live=None  # the dispatcher of the repair did not run: the next episode logs again
                        status['lanes']['dispatch'],lane_memory=lane_dispatch.decide(status['lanes'],settings,
                            lane_dispatch.context(status,busy),time.time(),lane_memory)
            except Exception:status['lanes']=None
            # a12-18 part A (lane_audit.py; Lua: monitor.lua): the completeness findings of the lanes (red / yellow) with the
            # countries of server_place, recomputed with the view; a new finding is written ONCE to the system log and the
            # page journal (status.events); the wizard invitation when the router has material for several lanes
            if isinstance(status.get('lanes'),dict):
                try:
                    import lane_audit
                    status['lanes']['audit']=lane_audit.audit(status['lanes'],lane_audit.places_of(status['lanes']))
                    status['lanes']['audit'].extend(identity_findings or [])  # a12-65 F1
                    status['lanes']['invite']=lane_audit.invite(status['lanes'])
                    seen=read_json(RUNTIME/lane_audit.SEEN,None)
                    new,keys=lane_audit.news(status['lanes']['audit'],seen)
                    if keys!=seen:atomic_json(RUNTIME/lane_audit.SEEN,keys)
                    for finding in new:
                        try:subprocess.run(['logger','-t','homensai-vpn',lane_audit.log_line(finding)],timeout=5,check=False)
                        except (OSError,subprocess.SubprocessError):pass
                    fresh=lane_audit.events(new,time.time())
                    if fresh:events.extend(fresh);status['events']=(status['events']+fresh)[-300:]
                except Exception:pass  # noqa: BLE001 - observation only
            try:
                import server_pin
                if server_pins is None:server_pins=server_pin.Pins(str(RUNTIME),str(PERSIST),server_pin.router_io())
                try:
                    with open(server_pin.CONFIG,'rb') as stream:pin_config=stream.read(65536).decode('latin-1')
                except OSError:pin_config=None
                fresh,status['server_keys']=server_pins.step(rows,server_pin.mode(pin_config),time.time())
                events.extend(fresh);status['events']=(status['events']+fresh)[-300:]
                for event in fresh:
                    if event['code']!=server_pin.PINNED:
                        subprocess.run(['logger','-t','homensai-vpn','%s: %s %s'%(event['code'],event.get('profile',''),event.get('host',''))],
                                       stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5)
            except Exception:status['server_keys']=None
            status['measurement_request_id']=scan_id
            atomic_json(RUNTIME/'status.json', status)
            published_status=status
            try:  # L1: a failed sample of an Auto channel wakes the supervisor's nap (only a hint, probe_policy.wake_row)
                from channel_model import WAKE_NAME
                from probe_policy import wake_row
                wake=wake_row(settings,measured,failure_pair,time.time())
                if wake:atomic_json(RUNTIME/WAKE_NAME,wake)
            except (OSError,ValueError,TypeError):pass
            finish_scan(RUNTIME,read_json,atomic_json,scan_id,snapshot=status)
            since_save=time.monotonic()-last_save
            # Work mode: the accounting reaches flash once a day (and at shutdown), not every checkpoint interval.
            due=(accounting.reliability.critical and since_save>=CRITICAL_SAVE_SPACING or since_save >= settings['checkpoint']) if diagnosing else since_save>=WORK_CHECKPOINT_SECONDS
            if due:
                try:
                    checkpoint(accounting,*saved_histories());storage_error = None;last_save = time.monotonic();accounting.reliability.critical=False
                except (OSError, ValueError):
                    storage_error = 'STORAGE-001'
            events = events[-1000:]
        except Exception:
            # Any failure of one pass is reported and retried; the monitor process itself keeps running.
            published_status=None
            try:
                atomic_json(RUNTIME/'status.json', {'version': VERSION, 'mode': 'monitor', 'error': 'SYSTEM-001', 'time': time.time()})
                finish_scan(RUNTIME,read_json,atomic_json,scan_id,'SCAN-MEASUREMENT-FAILED')
            except Exception:pass
            settings = {'interval': 30}
        # A scan request is bounded metadata, never an arbitrary command/path.
        period=min(monitor_poll_interval(settings),booster.interval(settings))
        wake=started+period
        if probe_plan.spread_enabled(settings):
            grid_slot,_=probe_plan.next_slot(pass_slot,period,time.monotonic())
            wake=min(grid_slot,pass_slot+period)  # a pass that overran its period: the next one now, as before
        while not STOP and time.monotonic()<wake:
            # a12-70 A70-LEAK (Nano X2): the memory self-watch first, whatever the state (no status yet, failing passes)
            if _mem_tick(mem_watch):break
            if (RUNTIME/'speed-pause.json').exists():break
            request = RUNTIME/'scan.request'
            if request.exists() and not request.is_symlink():
                break
            if (RUNTIME/'stats-reset-request.json').exists():break
            if config_mtime()!=config_stamp:break  # new settings: measure now with them
            if published_status is not None:
                try:
                    from website_publication import publish_completed
                    published_status=publish_completed(published_status,failure_pair,settings,
                        website_sampler,publication_history,
                        lambda value:atomic_json(RUNTIME/'status.json',value),
                        lambda:read_json(RUNTIME/'native-status.json',{}),time.time())
                except (OSError,ValueError,TypeError,KeyError):
                    # An optional measurement must not stop health monitoring;
                    # leave the last published snapshot intact and retry later.
                    pass
                if watcher.due(time.monotonic()):
                    try:
                        found=watcher.poll(time.monotonic(),time.time())
                        # A suspicion starts the next full check now; it is never itself a failure.
                        if found and booster.suspect(settings,found,failure_pair,
                                read_json(RUNTIME/'native-status.json',{}).get('state'),time.time()):break
                    except Exception:pass
                # GL sensors: the WAN underlay echo and new WireGuard events (a REKEY of a pair device starts the
                # dense confirmation, never a switch); a WAN that came back starts the next pass now.
                try:
                    items=gl.tick(time.monotonic())
                    if items and booster.suspect(settings,items,failure_pair,
                            read_json(RUNTIME/'native-status.json',{}).get('state'),time.time()):break
                except Exception:pass
                if gl_pass_now:
                    gl_pass_now=False;break
            time.sleep(1)
    # Saved first: in work mode this is the only save besides the daily one, and procd kills after 15 s.
    try:
        checkpoint(accounting,*saved_histories())
    except (OSError, ValueError):
        pass
    ping_sampler.close();website_sampler.close()
    for sampler in compare_samplers.values():sampler.close()
    # SQM back to the kernel default with the monitor (the init script's sqm_release does the same from the file).
    if sqm.records(sqm_state):
        try:
            sqm_state,_=sqm.release(sqm_state,sqm.execute);atomic_json(RUNTIME/sqm.STATE_NAME,sqm_state)
        except (OSError,ValueError):pass
    try:
        from speed_test import cancel as cancel_speed
        cancel_speed()
    except (OSError,ValueError):pass
    # A report being sent at shutdown finishes (bounded by its own timeouts) and its state is saved: no duplicate later.
    if telegram_job is not None:
        telegram_job[0].join(10)
        if not telegram_job[0].is_alive():
            try:telegram_collect(telegram_job)
            except Exception:pass


class WorkModeHistory:
    """Work mode: a finished website measurement still reaches the page, but no history is recorded."""
    def __init__(self,empty):self.empty=empty
    def observe(self,*args,**kwargs):pass
    def public(self,now):return self.empty.public(now)


def native_history_public():
    """The event journal the page shows: the persistent history while diagnosing, else the RAM ring since boot."""
    from native_history import read_public
    from stats_mode import history_target
    directory,_=history_target(RUNTIME,PERSIST)
    return read_public(directory,cache=RUNTIME/('native-history-public.json' if directory==PERSIST else 'native-history-ring-public.json'))


HISTORY_PARTS=(('native_history','events'),('accounting','quality'))


def split_history(status):
    """Move the long event lists out of a status reply; returns them for the separate 'history' call."""
    moved={}
    for parent,key in HISTORY_PARTS:
        value=status.get(parent)
        if isinstance(value,dict) and key in value:moved[parent+'.'+key]=value.pop(key)
    reliability=(status.get('accounting') or {}).get('reliability') if isinstance(status.get('accounting'),dict) else None
    if isinstance(reliability,dict) and 'events' in reliability:moved['accounting.reliability.events']=reliability.pop('events')
    status['history_split']=sorted(moved)
    return moved


def trim_status_reply(status,limit=900000):
    from website_response import METRIC
    if isinstance(status.get('website_response_history'),dict) and status['website_response_history'].get('metric')==METRIC:
        from website_response_history import technical_history_tail
        if isinstance(status.get('latency_history'),dict):status['latency_history']=technical_history_tail(status['latency_history'],time.time())
    if len(json.dumps(status,ensure_ascii=True).encode())<=limit:return status
    for row in status.get('profiles',[]):
        for key in ('section','group_id','profile_id','device','mark','table','scope','lan_path_verified'):row.pop(key,None)
    collections=[(status,'samples'),(status,'events'),(status.get('native_history',{}),'events'),(status.get('speed_tests',{}),'results')]
    while len(json.dumps(status,ensure_ascii=True).encode())>limit:
        changed=False
        for parent,key in collections:
            rows=parent.get(key,[])
            if len(rows)>2:parent[key]=rows[-max(2,len(rows)//2):];changed=True
        if not changed:break
    status['rpc_history_reduced']=True
    return status


STATUS_DEFAULT={'version':VERSION,'mode':'monitor','error':'SERVICE-STOPPED'}


def native_public(native,monitor_only,code,now):
    """Item 159 F-05/F-11/F-14: a monitor-only deployment has no Auto controller (no native-status.json); report it as
    DISABLED, fresh (time=now), monitor_only and why, instead of the timeless SERVICE-STOPPED the page took for a lost
    controller. A published native status always wins. Lua twin: monitor_status.native_public (shared cases)."""
    if isinstance(native,dict) and isinstance(native.get('state'),str) and not (native.get('state')=='SERVICE-STOPPED' and native.get('time') is None):
        return native
    if monitor_only is True:
        return {'state':'DISABLED','monitor_only':True,'time':now,
                'code':code if code=='PLAIN-OPENWRT-MONITOR-ONLY' else 'MONITOR-ONLY-DEPLOYMENT'}
    if isinstance(native,dict) and isinstance(native.get('state'),str):return native
    return {'state':'SERVICE-STOPPED'}


def monitor_only_code(settings):
    return 'PLAIN-OPENWRT-MONITOR-ONLY' if isinstance(settings,dict) and settings.get('platform')=='plain-openwrt' else 'MONITOR-ONLY-DEPLOYMENT'


def fast_boot_uptime():
    """Seconds since power-on (/proc/uptime), None when unreadable. Lua: monitor.fast_boot reads the same file."""
    try:
        with open('/proc/uptime') as stream:return float(stream.read().split()[0])
    except (OSError,ValueError,IndexError):return None


FAST_BOOT_STATES=('waiting-vpn','carrying')


def fast_boot_field():
    """a12-9 (owner decision 5): status.fast_boot - the RAM file fast-boot.json of the supervisor (pair_auto.fast_boot_write)
    {state,since,boot_id,carrier} plus the current uptime in seconds, so the page can say how long the router has waited for a VPN
    since power-on. Missing, corrupt or of an unknown shape -> None. Lua: monitor.fast_boot."""
    try:row=read_json(RUNTIME/'fast-boot.json',None)
    except (OSError,ValueError,TypeError):return None
    if not isinstance(row,dict) or row.get('state') not in FAST_BOOT_STATES:return None
    import math
    since=row.get('since');boot_id=row.get('boot_id');carrier=row.get('carrier')
    if type(since) not in (int,float) or not math.isfinite(since) or since<0:return None
    if not isinstance(boot_id,str) or not boot_id:return None
    if carrier is not None and not isinstance(carrier,str):return None
    return {'state':row['state'],'since':since,'boot_id':boot_id,'carrier':carrier,'uptime':fast_boot_uptime()}


def read_monitor_status(default):
    """The monitor snapshot exactly as the read RPCs read it; the resident status server passes a cached copy."""
    return read_json(RUNTIME/'status.json',default)


def status_reply(load=read_monitor_status):
    """The full 'status' answer. One function for both the per-call RPC and the resident status server."""
    status=load(dict(STATUS_DEFAULT))
    if isinstance(status.get('samples'),list):
        status['samples']=[{key:value for key,value in sample.items() if key not in PAGE_SAMPLE_OMIT}
                           if isinstance(sample,dict) else sample for sample in status['samples']]
    from speed_pause import public as speed_pause_status
    status['speed_pause']=speed_pause_status()
    from scan_control import public as scan_public
    status['scan']=scan_public(RUNTIME,read_json)
    seen=status.get('native_failover') if isinstance(status.get('native_failover'),dict) else {}
    status['native_failover']=native_public(read_json(RUNTIME/'native-status.json', {'state':'SERVICE-STOPPED'}),
                                            seen.get('monitor_only') is True,seen.get('code'),time.time())
    status['native_history']=native_history_public()
    status['stats_reset']=read_json(RUNTIME/'stats-reset-result.json',None)
    status['writer_alarm']=writer_alarm_field()  # R3 (Lua: monitor.page_fields)
    status['boot_resume']=read_json(RUNTIME/'boot-resume.json',None)  # recovery after a power cut (owner 01.11.2026)
    status['pair_handover']=read_json(RUNTIME/'pair-handover.json',None)  # a12-5: the boot handover's state, reason and history
    status['fast_boot']=fast_boot_field()  # a12-9: waiting for a VPN after power-on (missing/corrupt -> None); Lua: monitor.fast_boot
    status['integrity']=read_json(RUNTIME/'integrity.json',None)  # self-check of the installed files (TODO 15)
    status['lua_dependency']=read_json(RUNTIME/'lua-deps.json',None)  # G4: a missing Lua module, Python runs instead
    status['upgrade_result']=read_json(PERSIST/'upgrade-result.json',None)  # rolled-back / refused upgrade (owner 07.11.2026)
    from maintenance import public as maintenance_public
    status['maintenance']=maintenance_public(PERSIST)  # plan item 54: a package operation runs (or was interrupted)
    from switch_timing import read as switch_timing
    status['switch_timing']=switch_timing(PERSIST)
    from auto_control import public_status
    status['auto_control']=public_status()
    try:  # a12-54 (U1): the countdown of Auto's return after a power-on (boot_return.py; Lua: monitor.page_fields)
        import boot_return
        up=fast_boot_uptime()
        status['boot_return']=boot_return.field(up,status.get('native_failover'),status.get('fast_boot'),status.get('auto_control'),
                                                boot_return.history() if up is not None and up<=boot_return.WINDOW else [])
    except Exception:status['boot_return']=None  # noqa: BLE001 -- observation only
    from manual_control import control_status
    from channel_path import public_status as path_status
    from pair_manual import controls as pair_controls,public_for_status
    pair_control=pair_controls()
    use_pair,status['manual_switch']=public_for_status(status['native_failover'],available=pair_control.get('available',False))
    status['manual_switch_control']=pair_control if use_pair else control_status()
    from observation_freshness import attach as attach_observation_freshness
    attach_observation_freshness(status)
    status['channel_path']=path_status(status)
    try:
        from speed_test import public_status as speed_status
        status['speed_tests']=speed_status()
    except (OSError,ValueError,KeyError):status['speed_tests']={'code':'SPEED-STATUS-UNAVAILABLE','results':[]}
    status['server_time']=time.time()
    split_history(status)
    return trim_status_reply(status)


def events_reply(load=read_monitor_status):
    status=load(dict(STATUS_DEFAULT))
    return {'events': status.get('events', [])}


def history_reply(load=read_monitor_status):
    status=load({})
    history=split_history({'accounting':status.get('accounting') if isinstance(status,dict) else None,
                           'native_history':native_history_public()})
    return dict(history,time=time.time())


def writer_alarm_field():
    """R3: the writer-ownership alarm (writer_alarm.py; Lua: writer_alarm.lua) or None; never breaks the status."""
    try:
        from writer_alarm import alarm
        return alarm(time.time(),PERSIST,RUNTIME)
    except Exception:return None


def rpc(method):
    if method == 'list':
        print(json.dumps({'status': {}, 'history': {}, 'speed_live': {}, 'auto_live': {}, 'statistics': {'kind':'','after':0,'until':0}, 'pair_manual':{'direction':'','control_revision':'','request_source':'','client_request_id':''}, 'inventory': {}, 'scan': {}, 'events': {},
                          'native_confirm': {'tx':'','exit_ipv4':'','dns_ok':False,'https_ok':False,'trial':''},
                          'native_trial_start': {'control_revision':'','trial':''},
                          'fault_start':{'profile':'','scope':'','duration':0},'fault_cancel':{},'stats_reset':{'scope':''},'priority_preview':{'ordered':[]},'priority_apply':{'ordered':[],'revision':''},
                          'setup_monitor':{'interval':0,'checkpoint':0,'probe_limit':0,'planning_enabled':False,'live_log_limit':0,'history_days':0},
                          'setup_probe':{'level':0,'boost':False},
                          'setup_response':{'metric':'','compare':False,'fast_switch':False,'ping_interval':0,'server_pick':False,'server_pick_model':'','boot_mode':'','lanes':False,'lanes_auto':'','lanes_character':'','server_country_lookup':False,'wg_endpoint_fix':False,'fw_zone_restore':False,'lane_server_repair':False,'lanes_rebind':False,'net_freeze_reboot':False,'switch_nowait':False,'dead_server_after':0,'server_auth_fails':0,'account_sessions_other':0,'account_sessions_limit':0,'provider_check':''},
                          'setup_stats':{'mode':'','hours':0,'retention':'','days':0,'mb':0},
                          'setup_batch':{'parts':[]},
                          'setup_onboarding':{'system':{},'monitor':{},'recovery':{},'speed':{},'telegram':{},'appearance':{},'probe':{}},'setup_appearance':{'language':''},'setup_onboarding_skip':{},
                          'setup_recovery':{'failures':0,'successes':0,'cooldown':0,'min_dwell':0,'return_policy':'','priority_member':'','primary_successes':0,'primary_stable':0,'attempt_limit':0,'attempt_window':0,'rescue_stable':0,'flap_model':'','flap_limit':0,'flap_window':0,'flap_halflife':0,'flap_suppress':0,'flap_reuse':0,'interval':0,'failure_model':''},
                          'setup_detector':{'server_order':'','retry_backoff':'','probe_spread':False,'reserve_probe_interval':0,'parallel_recheck':False,'auto_event_wake':False,'wan_sensor':False,'wan_recover_grace':0,'wg_events':False,'stall_sensor':False,'stall_veto':False,'heartbeat_quorum':False,'server_key_pin':'','probe_target_log':False,'cusum_trigger':False,'rtt_watch':False,'dataplane_verdict':False,'dataplane_quiet':0,'dataplane_check_timeout':0,'dataplane_prepare':False,'server_first':False,'server_first_wait':0,'server_first_fresh_s':0,'server_first_total':0,'server_warm':False,'server_warm_every':0,'gap_starve':0,'dataplane_target_series':0},
                          'preparation_preview':{'action':''},'preparation_apply':{'action':'','revision':'','control_revision':''},
                          'monitor_control': {'enabled':False}, 'manual_switch': {'direction':'','control_revision':'','request_source':''}, 'native_stop': {'request_source':''}, 'native_start': {'control_revision':'','request_source':''}, 'native_return': {}, 'telegram_forget': {}, 'terms_accept': {'version':''}, 'telegram_test': {}, 'telegram_retry': {}, 'setup_check': {}, 'speed_cancel': {},
                          'speed_start':{'profiles':[],'budget_mib':0,'duration':0,'streams':0},
                          'setup_speed':{'enabled':False,'auto_new':False,'budget_mib':0,'duration':0,'streams':0,'daily_mib':0,'busy_mbps':0},
                          'setup_system':{'source':'','target':'','interval':0,'duration':0,'session_loss':False,'servers':[]},
                          'setup_telegram':{'token':'','chat':'','enabled':False,'interval':0,'schedule':'','hour':0,'weekly':False,'monthly':False,'items':'','layout':'','what':''},
                          'probe_targets':{'after':0,'limit':0},
                          'advisor':{},'advisor_apply':{'t':0.0},'advisor_settings':{'mode':'','window':0,'theta':0.0,'dur_b':0.0,'pg':0.0,'fast':False,'turbo':False,'turbo_ack':''},
                          'server_key_accept':{'profile':'','observed':''},'telegram_destination':{},'telegram_find_chat':{},'ext_check_start':{},
                          'experiment':{},'experiment_start':{'method':'','curve':0.0,'duration':0,'report':0,'telegram':0},'experiment_stop':{},'writer_clear':{'confirm':False},'restore_info':{},'boot_timeline':{},'lane_stats':{},'setup_lanes':{'lane_id':0,'purpose':'','character':'','free_route':0,'check_url':'','priority':0,'confirm_stable':False},'restore_apply':{'confirm':False,'file':'','sha256':'','reconcile':False},'plain_channel':{'profile':'','action':''},'plain_lanes':{'action':'','lane':{},'lane_id':'','confirm':False},'channel_import':{'kind':'','name':'','file':'','username':'','password':'','check_only':False},'ownvpn':{'action':'','version':0,'rev':'','list':'','base':0,'rid':'','ops':[],'name':'','text':'','token':'','ack':'','size':0,'disk':'','tunnel':'','server':''},'ownvpn_status':{},'ownvpn_view':{'action':''},'ownvpn_state':{'part':'','period':'','before':'','limit':0,'until':0}}));return
    limit=65536
    if method=='channel_import':
        # a legal 48 KiB provider file can exceed 64 KiB once JSON-escaped (fuzz finding 08.11.2026): read the whole request
        # up to vpn_import.MAX_REQUEST; longer cannot hold a legal file -> the importer's own size code
        import vpn_import
        limit=vpn_import.MAX_REQUEST
    request = read_request(limit)
    if method=='channel_import' and len(request)>limit:
        print(json.dumps({'saved':False,'code':'VPN-IMPORT-TOO-LARGE','line':0,'detail':''}));return
    from rpc_input import decode_request
    arguments=decode_request(request,limit)
    if method=='statistics':
        from statistics_export import page
        print(json.dumps(page(PERSIST,arguments)));return
    if method=='pair_manual':
        print(json.dumps(pair_manual_reply(arguments)));return
    if method=='native_confirm':
        if set(arguments)!= {'tx','exit_ipv4','dns_ok','https_ok','trial'}:
            raise ValueError('RPC-CONFIRM-FIELDS')
        # The trial number is private (never in status, inventory or history): only the helper that started the trial knows it.
        import hmac
        configured=json.loads(command(['/usr/bin/lua','/usr/lib/homensai-vpn/native_policy.lua'])).get('settings',{}).get('native_trial')
        if (not isinstance(arguments['trial'],str) or not isinstance(configured,str) or not re.fullmatch(r'[a-f0-9]{32}',configured)
                or not hmac.compare_digest(arguments['trial'].encode('ascii','replace'),configured.encode('ascii','replace'))):
            raise ValueError('RPC-CONFIRM-TRIAL')
        if not isinstance(arguments['tx'],str) or not re.fullmatch(r'[a-f0-9]{32}',arguments['tx']):
            raise ValueError('RPC-CONFIRM-TRANSACTION')
        # Only a dotted-quad string: IPv4Address(int) would accept 134744072 as 8.8.8.8.
        if not isinstance(arguments['exit_ipv4'],str) or not re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{1,3}){3}',arguments['exit_ipv4']):
            raise ValueError('RPC-CONFIRM-ADDRESS')
        address=ipaddress.IPv4Address(arguments['exit_ipv4'])
        if not address.is_global or arguments['dns_ok'] is not True or arguments['https_ok'] is not True:
            raise ValueError('RPC-CONFIRM-UNVERIFIED')
        pending=read_json(RUNTIME/'native-status.json',{})
        if pending.get('state')!='WAIT-CLIENT' or pending.get('tx')!=arguments['tx'] or pending.get('expected_exit')!=str(address) or time.time()>pending.get('deadline',0):
            raise ValueError('RPC-CONFIRM-NO-PENDING')
        envelope=read_json(PERSIST/'native-transaction.json',{})
        transaction=envelope.get('data')
        if (envelope.get('schema')!=1 or not isinstance(transaction,dict)
                or envelope.get('sha256')!=checksum(transaction)
                or transaction.get('phase')!='WAIT-CLIENT' or transaction.get('tx')!=arguments['tx']
                or transaction.get('expected_exit')!=str(address) or time.time()>transaction.get('deadline',0)):
            raise ValueError('RPC-CONFIRM-NO-PENDING')
        if transaction.get('monotonic_deadline') is not None and time.monotonic()>=transaction['monotonic_deadline']:
            raise ValueError('RPC-CONFIRM-EXPIRED')
        if transaction.get('proof_scope','external-lan')!='external-lan':raise ValueError('RPC-CONFIRM-UNVERIFIED')
        atomic_json(RUNTIME/'native-confirm.json',dict(arguments,time=time.time()))
        print('{"accepted":true}');return
    if method=='stats_reset':
        from stats_reset import request as reset_request
        print(json.dumps(reset_request(arguments)));return
    if method=='writer_clear':
        # R3 (2.1.0-alpha13): the owner removes a writer ownership record that stays unresolved (writer_alarm.clear)
        from writer_alarm import clear as writer_clear
        print(json.dumps(writer_clear(arguments)));return
    if method=='lane_stats':
        # a12-18 part C (owner 12.11.2026): «Многополосный режим» of the statistics - lane_stats.stats over the lanes view of the
        # monitor's status and the public history (one source of readings), plus the completeness findings; read only
        import lane_stats
        current=read_monitor_status({})
        view=current.get('lanes') if isinstance(current,dict) else None
        reply=lane_stats.stats(view,native_history_public(),time.time())
        reply['audit']=view.get('audit') if isinstance(view,dict) and isinstance(view.get('audit'),list) else []
        print(json.dumps(reply));return
    if method=='boot_timeline':
        # a12-18 (owner 12.11.2026): «Загрузка по секундам» of the Log tab, read only, built once per boot and cached in RAM
        # (boot_timeline_rpc.py; Lua first: lua/boot_timeline_rpc.lua through the rpcd dispatcher)
        import boot_timeline_rpc
        print(json.dumps(boot_timeline_rpc.rpc(arguments)));return
    if method in ('restore_info','restore_apply'):
        # R6 (2.1.0-alpha13): «Вернуть как было» - the pre-install copy kept on the router (restore_point.py; Lua checks:
        # lua/restore_point.lua). restore_apply: control lock, the owner's Stop, journal, Telegram, sysupgrade -r, reboot.
        import restore_point
        print(json.dumps(restore_point.info(arguments) if method=='restore_info' else restore_point.apply(arguments)));return
    if method=='channel_import':
        # R18 «Добавить VPN-канал»: channel_import.lua answers first (rpcd dispatcher); this is its Python fallback with the
        # same rules (vpn_import.run: strict parser, control lock, 0600 files, UCI with revert). Never echoes a secret.
        import vpn_import
        print(json.dumps(vpn_import.run(arguments)));return
    if method=='plain_channel':
        # ROADMAP item 7: Up / Down / Bring up of one channel on plain OpenWrt. plain_channel.lua answers first (rpcd
        # dispatcher); this is its Python fallback with the same rules (plain_openwrt.run). Refused on GL.iNet firmware.
        import plain_openwrt
        print(json.dumps(plain_openwrt.run(arguments)));return
    if method in ('ownvpn','ownvpn_status','ownvpn_view','ownvpn_state'):  # a94 B7: ownvpn_view = the READ ACL method (servers_get / lane_get only)
        # a13-137: ownvpn_state (read ACL) = the ONE read of the page (the state the daemon wrote + its age)
        OWN_MODE_NOT_ALLOWED='VPN-OWN-'+'129'  # OWN-MODE-NOT-ALLOWED (005-015-129): the code belongs to the own VPN table (area VPN-OWN), not to the product catalogue
        # own VPN module («Полное управление VPN», default OFF): the Lua module answers first (rpcd dispatcher ->
        # /usr/lib/homensai-ov/lua/ov_main.lua rpc); this is its Python fallback with the same rules (py/ov_main.App.rpc).
        # The checkbox is never set for the owner: confirm needs the current warning version in the request.
        import subprocess
        py='/usr/lib/homensai-ov/py/ov_main.py'
        if not os.path.exists(py):
            print(json.dumps({'done':False,'code':OWN_MODE_NOT_ALLOWED,'status':None}));return
        try:
            r=subprocess.run(['/usr/bin/python3',py,'rpc',method],input=json.dumps(arguments),capture_output=True,text=True,timeout=60)
        except subprocess.TimeoutExpired:  # Nano a72-3 X3: a module that holds its lock / hangs never leaves the page without an answer
            print(json.dumps({'done':False,'code':'VPN-OWN-'+'048','status':None}));return  # OWN-GATE-BUSY (005-015-048): wait and repeat
        except (OSError,UnicodeDecodeError,ValueError):  # Nano a72b-5: a module that cannot start / answers with bytes that are not text
            print(json.dumps({'done':False,'code':OWN_MODE_NOT_ALLOWED,'status':None}));return
        print(r.stdout.strip() or json.dumps({'done':False,'code':OWN_MODE_NOT_ALLOWED,'status':None}));return
    if method=='plain_lanes':
        # R31: lanes on plain Linux/OpenWrt (owned mode; off by default, refused on GL.iNet firmware; developed and verified
        # only in emulation). view / enable / disable / preview / add / remove; every change needs confirm=True.
        import plain_lane_apply
        print(json.dumps(plain_lane_apply.rpc(arguments),ensure_ascii=False));return
    if method in ('fault_start','fault_cancel','setup_probe','setup_response','setup_stats'):
        print(json.dumps(control_reply(method,arguments)));return
    if method in ('priority_preview','priority_apply'):
        from priority_config import preview,apply
        print(json.dumps(preview(arguments) if method=='priority_preview' else apply(arguments)));return
    if method in ('preparation_preview','preparation_apply'):
        from preparation_control import preview,apply
        print(json.dumps(preview(arguments) if method=='preparation_preview' else apply(arguments)));return
    if method=='monitor_control':
        from monitor_control import change
        print(json.dumps(change(arguments)));return
    if method=='terms_accept':
        from setup_config import save
        try:result=save(arguments,'terms')
        except ValueError as error:
            result={'saved':False,'code':str(error) if re.fullmatch(r'[A-Z][A-Z0-9_-]{0,95}',str(error)) else 'SETUP-INVALID'}
        print(json.dumps(result));return
    if method=='telegram_forget':
        from setup_config import save
        try:result=save(arguments,'forget')
        except ValueError as error:
            result={'saved':False,'code':str(error) if re.fullmatch(r'[A-Z][A-Z0-9_-]{0,95}',str(error)) else 'SETUP-INVALID'}
        print(json.dumps(result));return
    if method=='setup_batch':
        # O8 (settings audit 16.11.2026): one settings card = one call, one uci commit (setup_config.save_batch; Lua twin first:
        # lua/setup.lua save_batch through the rpcd dispatcher)
        from setup_config import save_batch
        try:result=save_batch(arguments)
        except ValueError as error:
            result={'saved':False,'code':str(error) if re.fullmatch(r'[A-Z][A-Z0-9_-]{0,95}',str(error)) else 'SETUP-INVALID'}
        print(json.dumps(result));return
    if method in ('setup_system','setup_telegram','setup_speed','setup_recovery','setup_monitor','setup_onboarding','setup_onboarding_skip','setup_probe','setup_response','setup_detector','setup_lanes','setup_appearance'):
        from setup_config import save
        try:result=save(arguments,{'setup_appearance':'appearance','setup_system':'system','setup_telegram':'telegram','setup_speed':'speed','setup_recovery':'recovery','setup_monitor':'monitor','setup_onboarding':'onboarding','setup_onboarding_skip':'onboarding_skip','setup_lanes':'lanes','setup_probe':'probe','setup_response':'response','setup_detector':'detector'}[method])
        except ValueError as error:
            code=str(error) if re.fullmatch(r'[A-Z][A-Z0-9_-]{0,95}',str(error)) else 'SETUP-INVALID'
            result={'saved':False,'code':code}
        print(json.dumps(result));return
    if method=='speed_start':
        from speed_test import start, SpeedError
        refused=maintenance_refusal(method)
        if refused:print(json.dumps(refused));return
        try:result=start(arguments)
        except SpeedError as error:result={'accepted':False,'code':error.code}
        print(json.dumps(result));return
    if method=='manual_switch':
        refused=maintenance_refusal(method)
        if refused:print(json.dumps(refused));return
        from manual_control import request,refusal
        result=request(arguments['direction'],arguments['control_revision'],request_source=arguments.get('request_source')) if {'direction','control_revision'}<=set(arguments)<={'direction','control_revision','request_source'} else refusal('MANUAL-FIELDS')
        print(json.dumps(result));return
    if method in ('advisor','advisor_apply','advisor_settings'):
        # master slider / network advisor (2.1.0-alpha13): advisor_control.py
        from advisor_control import reply as advisor_reply
        print(json.dumps(advisor_reply(method,arguments),ensure_ascii=True));return
    if method in ('experiment','experiment_start','experiment_stop'):
        # the Experiment page (2.1.0-alpha13): experiment_control.py (engine experiment.py); a start is refused during maintenance
        if method=='experiment_start':
            refused=maintenance_refusal(method)
            if refused:print(json.dumps({'started':False,'code':refused['blockers'][0],'blockers':refused['blockers']}));return
        from experiment_control import reply as experiment_reply
        print(json.dumps(experiment_reply(method,arguments),ensure_ascii=True));return
    if method=='probe_targets':
        # the read-only per-target probe log (probe_target_log.py): the RAM ring the running monitor writes, either runtime
        import probe_target_log
        print(json.dumps(probe_target_log.read(RUNTIME,arguments)));return
    if method=='server_key_accept':
        # the page's button "Accept the new key" (2.1.0-alpha13): the accept request of server_pin.py for the running monitor
        from server_pin import rpc_accept
        print(json.dumps(rpc_accept(arguments,str(RUNTIME),str(PERSIST))));return
    if arguments and method not in('native_start','native_trial_start','native_stop'):
        raise ValueError('RPC-UNEXPECTED-ARGS')
    if method=='ext_check_start':
        # a12-70 (ext_detect): «Проверить провайдера сейчас» - only the request file in RAM; the monitor picks it up
        # a12-71 (Nano 401d17f7 X3): server-side limit, the same as the rpcd case - a pending request is not rewritten; at most one
        # accepted request per ext_detect.REQUEST_GAP s (VPN-EXT-009 EXT-CHECK-TOO-SOON with retry_after); a refusal moves nothing
        import time as _t
        import ext_detect as _ed
        try:
            os.makedirs(str(RUNTIME),exist_ok=True)
            _req=os.path.join(str(RUNTIME),_ed.REQUEST);_stamp=os.path.join(str(RUNTIME),_ed.REQUEST_STAMP)
            try:
                with open(_stamp) as _f:_last=_f.read(32)
            except OSError:_last=None
            _now=int(_t.time())
            _reply,_write=_ed.request_reply(_last,os.path.isfile(_req),_now)
            if _write:
                _tmp=os.path.join(str(RUNTIME),'ext-check.request.part')
                with open(_tmp,'w') as _f:_f.write('%d'%_now)
                os.replace(_tmp,_req)
                with open(_stamp+'.part','w') as _f:_f.write('%d'%_now)
                os.replace(_stamp+'.part',_stamp)
            print(json.dumps(_reply,ensure_ascii=False))
        except OSError:
            print(json.dumps({'ok':False,'code':'EXT-CHECK-REQUEST-FAILED'}))
        return
    if method=='telegram_retry':
        from telegram_report import retry_unknown
        print(json.dumps(retry_unknown()));return
    elif method=='speed_cancel':
        from speed_test import cancel
        print(json.dumps(cancel()));return
    elif method == 'setup_check':
        from setup_config import self_test
        print(json.dumps(self_test()));return
    elif method == 'telegram_test':
        from telegram_report import send_test
        print(json.dumps(send_test()));return
    elif method == 'telegram_find_chat':  # a12-112: «Найти мой чат» (write ACL; the page saves the found id only on confirmation)
        from telegram_report import find_chat
        print(json.dumps(find_chat()));return
    elif method == 'telegram_destination':
        # Review F-14 (06.11.2026): the full stored destination for the settings page only (write ACL); the read-ACL
        # inventory shows its mask. Never the token.
        from telegram_report import option
        stored=option('telegram_chat')
        valid=isinstance(stored,str) and bool(re.fullmatch(r'-?[0-9]{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31}',stored))
        print(json.dumps({'destination':stored if valid else '','configured':valid,'masked':masked_destination(stored) if valid else ''}));return
    elif method == 'inventory':
        print(json.dumps(inventory(), ensure_ascii=True))
    elif method == 'scan':
        from scan_control import enqueue
        print(json.dumps(enqueue(RUNTIME,read_json,atomic_json)))
    elif method in ('native_start','native_trial_start','native_stop','native_return'):
        from auto_control import start, return_request
        if method in ('native_stop','native_start'):
            print(json.dumps(control_reply(method,arguments)));return
        if method=='native_trial_start':
            valid=(set(arguments)=={'control_revision','trial'}and isinstance(arguments['trial'],str)and re.fullmatch('[a-f0-9]{32}',arguments['trial']))
            result=start(arguments['control_revision'],trial_nonce=arguments['trial']) if valid else {'accepted':False,'blockers':['LAN-TRIAL-REQUIRED']}
        else:result=return_request()
        print(json.dumps(result));return
    elif method=='speed_live':
        from speed_test import public_live
        print(json.dumps(public_live()))
    elif method=='auto_live':
        from auto_live import snapshot
        print(json.dumps(snapshot()))
    elif method=='status':
        print(json.dumps(status_reply()))
    elif method=='events':
        print(json.dumps(events_reply()))
    elif method=='history':
        print(json.dumps(history_reply()))
    else:
        raise ValueError('RPC-UNKNOWN-METHOD')


def rpc_error_code(error):
    """Only a deliberate diagnostic code of ours is shown; any other text (paths, library messages) becomes SYSTEM-001."""
    text = str(error) if isinstance(error, ValueError) else ''
    return text if re.fullmatch(r'[A-Z][A-Z0-9_-]{0,95}', text) else 'SYSTEM-001'


class RpcInputInvalid(ValueError):
    """A malformed RPC argument shape found while the caller's input is validated (R3-02 / R4-06)."""


def rpc_input(parse, *args):
    """Run an input parser; a shape it did not foresee (a list where a text was expected, a missing nested field) is
    the caller's problem (RPC-INPUT-INVALID), never a system failure."""
    try:
        return parse(*args)
    except (TypeError, KeyError, AttributeError, IndexError):
        raise RpcInputInvalid('RPC-INPUT-INVALID')


def innermost_frame(error):
    """(file basename, line, function name) where the exception was raised; ('?', 0, '?') without a traceback."""
    tb = error.__traceback__
    where = ('?', 0, '?')
    while tb is not None:
        code = tb.tb_frame.f_code
        where = (os.path.basename(code.co_filename), tb.tb_lineno, code.co_name)
        tb = tb.tb_next
    return where


def raised_by_input_validation(error):
    """True when the exception came out of an input validator: a *_payload function (setup, recovery_settings,
    stats_mode) or the request decoder - the places that look at the caller's argument shapes."""
    name, _, function = innermost_frame(error)
    return name == 'rpc_input.py' or function.endswith('payload')


def internal_diagnostic(error):
    """One sanitized line for the log: the exception class and the frame that raised it, no values, no paths."""
    name, line, function = innermost_frame(error)
    return 'RPC-SYSTEM-FAILURE %s at %s:%d in %s' % (type(error).__name__, name, line, function)


# a12-71 pairret (stand 71e 23.11.2026: `agent.py call status`, parent rpcd -s -t 30, stayed 5.7 h in state S holding 43 MB until MemAvailable fell to
# 55 MB; its stdin/stdout/stderr were pipes): rpcd gives up on a call after 30 s but does not kill the process, and rpc() read the request from stdin
# until EOF - a write end that is never closed (the caller went away mid-call) blocked the read for ever. Two bounds below rpcd's 30 s:
# (1) the request is read with a deadline (read_request: select on stdin; no EOF within RPC_DEADLINE s -> SYSTEM-001, one diagnostic line on stderr,
#     the process ends) - for EVERY method; a request file (the rpcd script's own `<"$req"`) always ends at once;
# (2) the READ methods (HARD_READ_METHODS) also get a SIGALRM deadline that ends the process whatever it waits for (a lock, a child, a file); the
#     methods that legitimately run longer (the wizard's background save runs ~72 s by design, restores, speed tests) are never cut by it.
RPC_DEADLINE = 25
HARD_READ_METHODS = frozenset(('list','status','events','history','inventory','scan','speed_live','auto_live'))


def read_request(limit, seconds=RPC_DEADLINE, stream=None):
    """The request bytes from stdin (at most limit+1), bounded: select() for each chunk with the time left of `seconds`. A caller that never
    closes its end ends the call with OSError (call() answers SYSTEM-001) instead of blocking for ever. Lua twin: none (the Lua RPCs read a file)."""
    import select
    stream = stream if stream is not None else sys.stdin.buffer
    try:fd = stream.fileno()
    except (AttributeError, OSError, ValueError):return stream.read(limit+1)  # an in-memory stream (tests): cannot block
    if not isinstance(fd, int):return stream.read(limit+1)  # a test double
    end = time.monotonic()+seconds;chunks = [];size = 0
    while size < limit+1:
        left = end-time.monotonic()
        if left <= 0 or not select.select([fd], [], [], left)[0]:
            sys.stderr.write('RPC-DEADLINE: no end of the request within %s s (the caller keeps its pipe open); the call ends\n'%seconds)
            raise OSError('RPC-REQUEST-TIMEOUT')
        chunk = os.read(fd, min(65536, limit+1-size))
        if not chunk:break
        chunks.append(chunk);size += len(chunk)
    return b''.join(chunks)


def arm_rpc_deadline(seconds=RPC_DEADLINE, method='?'):
    """Arms the hard deadline of this process (SIGALRM, main thread). Returns the handler (tests). Never raises."""
    def expired(*_):
        try:
            sys.stderr.write('RPC-DEADLINE: %s did not finish within %s s (waiting for its input, a lock or a child); the process ends\n'%(str(method)[:40],seconds))
            sys.stderr.flush()
        except (OSError, ValueError):pass
        try:
            sys.stdout.write(json.dumps({'error': 'SYSTEM-001'})+'\n')
            sys.stdout.flush()
        except (OSError, ValueError):pass
        os._exit(1)
    try:
        signal.signal(signal.SIGALRM, expired)
        signal.alarm(int(seconds))
    except (AttributeError, ValueError, OSError):pass  # no SIGALRM on this platform: as before
    return expired


def call(method):
    """One command-line RPC: always a JSON line on stdout, never a traceback for input problems."""
    try:
        rpc(method)
        return 0
    except RpcInputInvalid:
        print(json.dumps({'error': 'RPC-INPUT-INVALID'}))
        return 1
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({'error': rpc_error_code(error)}))
        return 1
    except (TypeError, KeyError, AttributeError, IndexError) as error:
        # Review R3-02: a malformed argument shape is RPC-INPUT-INVALID - but only when it came out of the input
        # validation (rpc_input, the *_payload validators). R4-06: the same exception out of a handler or stored state
        # (a malformed status snapshot) is a system failure: SYSTEM-001 to the caller, one sanitized diagnostic line on
        # stderr for the log, never a traceback.
        if raised_by_input_validation(error):
            print(json.dumps({'error': 'RPC-INPUT-INVALID'}))
            return 1
        sys.stderr.write(internal_diagnostic(error) + '\n')
        print(json.dumps({'error': 'SYSTEM-001'}))
        return 1


def main():
    global STOP
    from timezone_compat import refresh_timezone,router_tz
    os.environ['TZ'] = router_tz()  # a12-14 CR-04: the router's timezone (Berlin only as the fallback)
    refresh_timezone()
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['daemon','list','call','preflight'])
    parser.add_argument('method', nargs='?')
    args = parser.parse_args()
    if args.action == 'preflight':
        result = {'version': VERSION, 'python': sys.version.split()[0], 'profiles': len(inventory()['profiles']),
                  'mode': 'monitor', 'native_apply': False}
        print(json.dumps(result));return
    if args.action in ('list','call'):
        if args.action == 'list' or args.method in HARD_READ_METHODS:arm_rpc_deadline(RPC_DEADLINE, args.method or args.action)  # a12-71 pairret: never longer than rpcd waits (30 s)
        if args.action == 'list':
            rpc('list');return
        raise SystemExit(call(args.method))

    def stop(*_):
        global STOP
        STOP = True
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    protect_oom()
    global INTERRUPTION
    INTERRUPTION = True
    serve()


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError):
        print('{"error":"SYSTEM-001"}')
        raise SystemExit(1)
