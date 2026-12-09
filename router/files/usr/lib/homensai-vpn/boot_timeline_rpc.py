# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""RPC boot_timeline {} (read ACL): «Загрузка по секундам / Boot by seconds» of the Log tab (owner spec 12.11.2026).

The I/O side of the pure builder boot_timeline.py. Lua twin: lua/boot_timeline_rpc.lua (shared cases
router/tests/boot_timeline_rpc_cases.json). The rpcd dispatcher asks Lua first, agent.py when Lua gives no answer.

Built ONCE per boot: the rows are cached in RAM (RUNTIME/boot-timeline.json). While the uptime is below FREEZE_UPTIME
the cache is rebuilt at most once per REBUILD_SECONDS (a window opened during the boot sees new steps); a build at or
after FREEZE_UPTIME is frozen and never rebuilt. Inputs: the `logread` text, /proc/uptime, time() and the mtimes of
/tmp/run/vpn-client-booted and /var/run/fw3.state (absent = not used). Nothing else runs: no iptables, no ip, no
xtables lock. Every answer names the servers by the standard line (server_place.id_line, owner 12.11.2026) from the
RAM server_pick block of that moment and carries the formatted lines of both languages (boot_timeline.format_rows).
Never raises: a failed read is an empty input, a damaged cache is rebuilt.
"""
import json
import math
import re

CACHE='boot-timeline.json'
SCHEMA=1
REBUILD_SECONDS=60
FREEZE_UPTIME=900
LOGREAD_SECONDS=10
FILES=(('vpn_client_booted_mtime','/tmp/run/vpn-client-booted'),('fw3_state_mtime','/var/run/fw3.state'))
FIELDS_CODE='BOOT-TL-FIELDS'
ROW_KEYS=('t','who','code','text_ru','text_en','detail')
PROFILE=re.compile(r'([0-9A-Za-z_]+):([0-9A-Za-z_]+)')  # UCI section names: letters, digits, _


def _number(value):
    if isinstance(value,bool) or not isinstance(value,(int,float)):return None
    return float(value) if math.isfinite(value) else None


def uptime_of(text):
    """The first field of /proc/uptime -> seconds, or None."""
    if not isinstance(text,str):return None
    head=text.split(' ',1)[0].strip()
    if not re.fullmatch(r'[0-9]{1,10}(\.[0-9]{1,6})?',head):return None
    return float(head)


def _rows_ok(rows):
    if not isinstance(rows,list) or len(rows)>200:return False
    for r in rows:
        if not isinstance(r,dict) or sorted(r)!=sorted(ROW_KEYS):return False
        if isinstance(r['t'],bool) or not isinstance(r['t'],int):return False
        if not all(isinstance(r[k],str) for k in ROW_KEYS[1:]):return False
    return True


def cache_load(text):
    """The cache file -> {'built','frozen','rows'} or None (missing, damaged or foreign)."""
    try:value=json.loads(text) if isinstance(text,str) else None
    except ValueError:return None
    if not isinstance(value,dict) or value.get('schema')!=SCHEMA:return None
    built=value.get('built')
    if isinstance(built,bool) or not isinstance(built,int) or built<0:return None
    if not isinstance(value.get('frozen'),bool) or not _rows_ok(value.get('rows')):return None
    return {'built':built,'frozen':value['frozen'],'rows':value['rows']}


def due(cache,uptime):
    """True when the rows have to be built now: no cache, a cache from the future (another boot), or a cache older than
    REBUILD_SECONDS that is not frozen yet."""
    if cache is None or uptime is None:return True
    if cache['built']>uptime+1:return True
    return not cache['frozen'] and uptime-cache['built']>=REBUILD_SECONDS


def named(rows,places,pick):
    """The rows with every pair profile id of their texts (openvpn:40354_2034) replaced by the standard server line."""
    import server_place
    out=[]
    for r in rows:
        r=dict(r)
        for key,lang in (('text_ru','ru'),('text_en','en')):
            def line(match,lang=lang):
                if match.group(1) not in server_place.PROTOCOLS:return match.group(0)
                return server_place.id_line(places,pick,match.group(0),lang) or match.group(0)
            r[key]=PROFILE.sub(line,r[key])
        out.append(r)
    return out


def answer(arguments,io):
    """io: read(path) -> text|None, logread() -> text|None, mtime(path) -> number|None, wall() -> seconds,
    write(path, text), runtime, places() -> places|None. -> the reply (never raises)."""
    import boot_timeline
    if arguments not in (None,{}):
        return {'rows':[],'lines':{'ru':[],'en':[]},'built':None,'frozen':False,'code':FIELDS_CODE}
    def safe(fn,*a):
        try:return fn(*a)
        except Exception:return None
    uptime=uptime_of(safe(io['read'],'/proc/uptime'))
    path=io['runtime']+'/'+CACHE
    cache=cache_load(safe(io['read'],path))
    if due(cache,uptime):
        wall=_number(safe(io['wall']))
        files={key:_number(safe(io['mtime'],name)) for key,name in FILES}
        rows=boot_timeline.build(safe(io['logread']) or '',uptime,wall,files)
        built=int(math.floor(uptime)) if uptime is not None else 0
        cache={'built':built,'frozen':uptime is not None and uptime>=FREEZE_UPTIME,'rows':rows}
        safe(io['write'],path,json.dumps(dict(cache,schema=SCHEMA),ensure_ascii=True,sort_keys=True,separators=(',',':')))
    places=safe(io['places'])
    try:pick=json.loads(io['read'](io['runtime']+'/server-pick.json') or 'null')
    except Exception:pick=None
    try:rows=named(cache['rows'],places,pick)
    except Exception:rows=cache['rows']
    return {'rows':rows,'lines':{'ru':boot_timeline.format_rows(rows,'ru'),'en':boot_timeline.format_rows(rows,'en')},
            'built':cache['built'],'frozen':cache['frozen']}


def router_io():
    """The router's io for answer(): RAM runtime of agent.py, `logread` with a timeout, stat mtimes."""
    import os
    import subprocess
    import time
    from agent import RUNTIME
    import server_place
    def read(path):
        try:
            with open(path,encoding='utf-8',errors='replace') as stream:return stream.read(65536)
        except OSError:return None
    def logread():
        done=subprocess.run(['logread'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=LOGREAD_SECONDS,check=False)
        return done.stdout[:4*1024*1024]
    def mtime(path):
        try:return int(os.stat(path).st_mtime)  # whole seconds, like busybox stat / nixio in the Lua twin
        except OSError:return None
    def write(path,text):
        os.makedirs(os.path.dirname(path),exist_ok=True)
        tmp=path+'.new'
        with open(tmp,'w',encoding='utf-8') as stream:stream.write(text)
        os.replace(tmp,path)
    return {'read':read,'logread':logread,'mtime':mtime,'wall':time.time,'write':write,'runtime':str(RUNTIME),'places':server_place.places}


def rpc(arguments):
    """RPC boot_timeline {} on the router; never raises."""
    try:return answer(arguments,router_io())
    except Exception:  # noqa: BLE001 - the Log window must never break
        return {'rows':[],'lines':{'ru':[],'en':[]},'built':None,'frozen':False}
