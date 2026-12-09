"""Writer-ownership alarm and the owner's manual clear (R3, 2.1.0-alpha12). Lua twin: lua/writer_alarm.lua.

A policy writer (uci reorder/commit, rtp2.sh) dispatched by the Lua backend leaves an ownership record on flash
(PERSIST/writer-pending.json, backend.lua record_writer) before it starts and, when its exit could not be established,
a RAM marker (RUNTIME/writer-unresolved) naming its status file. While either stays, recovery waits (WRITER-UNRESOLVED:
pending, never a rollback failure); a reboot ends it (the record names its boot). The wait is normally seconds.

alarm(): a wait older than ALARM_AFTER seconds in the same boot, or a record that cannot be read back, is an alarm:
the status field writer_alarm (page warning, one Telegram notice). A finished writer (its status file exists) and a
record of another boot are not: backend.writer_unresolved drops them at its next look.

clear(): the owner's manual clear (RPC writer_clear, a button with a confirmation). Under the control lock, refused
while the recorded writer process still runs (WRITER-STILL-RUNNING); otherwise both files are removed and one
system log line WRITER-CLEARED-BY-OWNER is written. Nothing else is changed: recovery then resumes by itself.
"""
import json,math,os,re,time
from pathlib import Path

RUNTIME=Path('/var/run/homensai-vpn')
PERSIST=Path('/etc/homensai-vpn')
RECORD='writer-pending.json'
MARKER='writer-unresolved'
BOOT_ID='/proc/sys/kernel/random/boot_id'
ALARM_AFTER=300
CODE='WRITER-UNRESOLVED-ALARM'
STATUS_NAME=re.compile(r'\.spawn-[A-Za-z0-9_-]{1,64}\.status')
COMMAND=re.compile(r'[A-Za-z0-9_.-]{1,32}')


def _read(path,limit):
    """-> (readable, text or None for a missing file)."""
    try:
        with open(str(path),'rb') as handle:return True,handle.read(limit).decode('utf-8','replace')
    except FileNotFoundError:return True,None
    except OSError:return False,None


def _mtime(path):
    try:return os.stat(str(path)).st_mtime
    except OSError:return None


def _status_path(handle,runtime):
    """The writer's status file, only when it is one of ours in RUNTIME (never an arbitrary path)."""
    if not isinstance(handle,str):return None
    path=Path(handle)
    if path.parent!=Path(runtime) or not STATUS_NAME.fullmatch(path.name):return None
    return path


def inspect(persist=None,runtime=None,boot_id_path=BOOT_ID):
    """-> None (no recorded writer, or a record of another boot) or {since, command, damaged, status} of the recorded
    writer. boot_id_path None: the boot is not compared (the manual clear takes any record)."""
    persist=PERSIST if persist is None else Path(persist);runtime=RUNTIME if runtime is None else Path(runtime)
    record_ok,record=_read(persist/RECORD,65536)
    marker_ok,marker=_read(runtime/MARKER,4096)
    handle=marker.strip() if marker_ok and marker else ''
    if record_ok and marker_ok and record is None and not handle:return None
    damaged=not record_ok or not marker_ok
    since=command=None
    if record is not None:
        try:value=json.loads(record)
        except ValueError:value=None
        if not isinstance(value,dict):damaged=True
        else:
            recorded_boot=value.get('boot_id')
            if boot_id_path is not None and isinstance(recorded_boot,str) and recorded_boot:
                ok,now_boot=_read(boot_id_path,256)
                if ok and now_boot and now_boot.strip() and now_boot.strip()!=recorded_boot:return None
            stamp=value.get('time')
            if type(stamp) in (int,float) and math.isfinite(stamp) and stamp>0:since=float(stamp)
            argv=value.get('argv')
            if isinstance(argv,list) and argv and isinstance(argv[0],str):
                name=argv[0].rsplit('/',1)[-1]
                if name=='timeout' and len(argv)>2 and isinstance(argv[2],str):name=argv[2].rsplit('/',1)[-1]
                if COMMAND.fullmatch(name):command=name
            if not handle and isinstance(value.get('status'),str):handle=value['status']
    if since is None:since=_mtime(persist/RECORD) or _mtime(runtime/MARKER)
    return {'since':since,'command':command,'damaged':damaged,'status':_status_path(handle,runtime)}


def alarm(now=None,persist=None,runtime=None,boot_id_path=BOOT_ID):
    """-> the status field writer_alarm, or None."""
    now=time.time() if now is None else now
    found=inspect(persist,runtime,boot_id_path)
    if found is None:return None
    status=found['status']
    if status is not None and not found['damaged'] and os.path.lexists(str(status)):return None
    since=found['since']
    age=max(0,int(now-since)) if since is not None else None
    if not found['damaged'] and age is not None and age<ALARM_AFTER:return None
    return {'code':CODE,'since':since,'age':age,'command':found['command'],'damaged':found['damaged']}


def _running(status):
    """True while the process recorded in <status>.pid (pid and start time, sys.spawn) is alive."""
    if status is None:return False
    ok,text=_read(str(status)+'.pid',128)
    if not ok:return True
    match=re.fullmatch(r'\s*(\d+)\s*(\d*)\s*',text or '')
    if not match:return False
    ok,stat=_read('/proc/%s/stat'%match.group(1),4096)
    if not ok:return True
    if stat is None:return False
    rest=stat.rsplit(')',1)[-1].split()
    return not match.group(2) or (len(rest)>19 and rest[19]==match.group(2))


def log(line):
    import subprocess
    try:subprocess.run(['logger','-t','homensai-vpn',line],timeout=5,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    except (OSError,subprocess.SubprocessError):pass


def clear(arguments,persist=None,runtime=None,lock=None):
    """RPC writer_clear {confirm:true} -> {cleared, code}."""
    persist=PERSIST if persist is None else Path(persist);runtime=RUNTIME if runtime is None else Path(runtime)
    if not isinstance(arguments,dict) or set(arguments)!={'confirm'} or arguments['confirm'] is not True:
        return {'cleared':False,'code':'WRITER-CLEAR-FIELDS'}
    if lock is None:
        from auto_control import control_lock
        lock=control_lock(runtime)
    with lock:
        found=inspect(persist,runtime,None)  # any record, of this boot or not, may be cleared
        if found is None:return {'cleared':False,'code':'WRITER-NOT-PENDING'}
        if _running(found['status']):return {'cleared':False,'code':'WRITER-STILL-RUNNING'}
        for path in (persist/RECORD,runtime/MARKER):
            try:path.unlink()
            except FileNotFoundError:pass
            except OSError:return {'cleared':False,'code':'WRITER-CLEAR-FAILED'}
    log('WRITER-CLEARED-BY-OWNER: writer ownership record removed by the owner (%s)'%(found['command'] or 'unknown command'))
    return {'cleared':True,'code':'WRITER-CLEARED-BY-OWNER'}
