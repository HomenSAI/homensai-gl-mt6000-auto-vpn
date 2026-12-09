# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Why the service is starting: one code per start (owner request 01.11.2026).

Python counterpart of lua/interruption.lua - the same files, the same decision, the same log lines (shared cases:
router/tests/interruption_cases.json). The supervisor (native_switch.serve) calls start() once before its recovery
changes anything and mark_running() when its recovery is finished; the monitor (agent.monitor_loop) calls
monitor_start() once.

  <persist>/service-run.json     {"state":"starting|running|stopped","time":..}: 'stopped' from the init script's
                                 stop_service (one small write per stop), 'starting' at a start, 'running' when the
                                 recovery finished; written only when the state changes (a crash loop writes nothing)
  <runtime>/supervisor-run.json  RAM: absent = the first supervisor start of this boot
  <runtime>/monitor-run.json     RAM: the same for the monitor process
  <runtime>/service-stop.flag    mtime: touched by every stop_service
"""
import json
import math
import time

MARKER='service-run.json'
SUPERVISOR='supervisor-run.json'
MONITOR='monitor-run.json'
STOP_FLAG='service-stop.flag'
# a12-65 B2/B3 (private/fix-a1265/B-FIX.ru.md): written by the supervisor right before it ends ITSELF to recover an interrupted switch
# (native_switch.exit_note / auto.exit_note); a real Lua error names itself through lua-auto-crashes.json. Lua: interruption.SELF_EXIT
SELF_EXIT='supervisor-exit.json'
CRASHES='lua-auto-crashes.json'
LIMIT=3
WINDOW=600
SWITCH=('ARMED','APPLYING','WAIT-CLIENT','RESTORING')
HOLD=('HELD-ON-RESERVE','COMMITTED')
TEXT={
    'RESTART-CLEAN':'clean reboot or service stop and start, not an interruption',
    'RESTART-FIRST-START':'no record of the previous run (first start after install or upgrade), not an interruption',
    'RESTART-PROCESS':'the process ended without a service stop and procd restarted it (crash or kill)',
    'RESTART-SELF-RECOVERY':'the supervisor ended itself to recover a switch it could not finish or undo in place, and procd restarted it (not a crash or kill)',
    'RESTART-INTERRUPTED-BOOT':'power lost or the router hung while booting: the previous start never finished its recovery',
    'RESTART-INTERRUPTED-SWITCH':'power lost during a channel switch; the recovery rolls the switch back',
    'RESTART-INTERRUPTED-RESERVE-HOLD':'power lost while the reserve channel was held',
    'RESTART-INTERRUPTED-OPERATION':'power lost during normal operation with Auto on',
    'RESTART-INTERRUPTED-AUTO-OFF':'power lost while Auto was off',
    # GL-SENSORS-2026-11-04 item 5 (boot_cause.py): a reboot by the GL timer and a kernel crash are no power cut
    'RESTART-PLANNED-REBOOT':'planned reboot by the router timer (gl_timer), not an interruption',
    'RESTART-KERNEL-CRASH':'the router kernel crashed (a new record in the GL crash log): not a power cut',
}
REASONS=('reboot','planned-reboot')


def _decode(text):
    if not isinstance(text,str):return None
    try:row=json.loads(text)
    except ValueError:return None
    return row if isinstance(row,dict) else None


def _number(value):
    if type(value) in (int,float) and math.isfinite(value):return value
    return None


def _int(value):
    value=_number(value)
    return None if value is None else int(math.floor(value))


def previous(text):
    if text is None:return None
    row=_decode(text)
    state=row.get('state') if row else None
    return state if state in ('stopped','starting','running') else 'invalid'


def previous_reason(text):
    '''The shutdown reason the init script stored with 'stopped' (system shutdown only), else None.'''
    row=_decode(text)
    if not row or row.get('state')!='stopped':return None
    reason=row.get('reason')
    return reason if reason in REASONS else None


def auto_on(read,runtime,persist):
    """The Auto intent of the run that ended (boot_resume.wanted's marker/stop-latch decision after a boot)."""
    intent=_decode(read(runtime+'/pair-auto-control.json'))
    if intent and intent.get('mode')=='on':return True
    marker=_decode(read(persist+'/auto-resume.json'))
    at=_number(marker.get('time')) if marker and marker.get('enabled') is True else None
    if at is None:return False
    text=read(persist+'/native-stop.json')
    if text is not None:
        latch=_decode(text)
        stopped=_number(latch.get('requested')) if latch else None
        if stopped is None or stopped>=at:return False
    return True


def classify(f):
    if not f['fresh']:
        if f['previous']=='stopped' or f['stopped_since']:return 'RESTART-CLEAN'
        return 'RESTART-SELF-RECOVERY' if f.get('self_exit') else 'RESTART-PROCESS'
    if f['previous']=='stopped':return 'RESTART-PLANNED-REBOOT' if f.get('reason')=='planned-reboot' else 'RESTART-CLEAN'
    if f['previous'] is None:return 'RESTART-FIRST-START'
    if f.get('crash'):return 'RESTART-KERNEL-CRASH'
    if f['phase'] in SWITCH:return 'RESTART-INTERRUPTED-SWITCH'
    if f['previous']=='starting':return 'RESTART-INTERRUPTED-BOOT'
    # a12-65 B1: a held phase whose current role is the primary (an open journal of a confirmed return) is no reserve hold
    if f['phase'] in HOLD and f.get('role')!='source':return 'RESTART-INTERRUPTED-RESERVE-HOLD'
    if f['auto_on']:return 'RESTART-INTERRUPTED-OPERATION'
    return 'RESTART-INTERRUPTED-AUTO-OFF'


def _uptime_text(up):
    return 'unknown' if up is None else '%.0f'%up


def _ram_marker(ctx,path,restart_code_of):
    text=ctx['read'](path)
    row=_decode(text) or {}
    stop=_int(ctx['mtime'](ctx['runtime']+'/'+STOP_FLAG))
    fresh=text is None
    stopped_since=not fresh and stop!=_int(row.get('stop'))
    code=restart_code_of(fresh,stopped_since,row)
    up=ctx['uptime']()
    kept=[]
    for t in row.get('restarts') if isinstance(row.get('restarts'),list) else []:
        n=_number(t)
        if n is not None and up is not None and up-n<WINDOW and n<=up:kept.append(float(n))
    recorded=True
    if code in ('RESTART-PROCESS','RESTART-SELF-RECOVERY'):
        if len(kept)>=LIMIT:recorded=False
        elif up is not None:kept.append(float(up))
    try:ctx['write_ram'](path,json.dumps({'restarts':kept,'stop':stop,'time':float(ctx['now']())},separators=(',',':'),sort_keys=True))
    except Exception:pass
    return code,fresh,stopped_since,recorded,up


def _emit(ctx,code,line,recorded):
    if not recorded:line+='; not saved to the history (restart limit)'
    try:ctx['log'](line)
    except Exception:pass
    if recorded and ctx.get('record'):
        try:ctx['record'](code)
        except Exception:pass


def _since_row(ctx,name,since):
    '''a12-65: the RAM row of a file written at or after `since` (the ended process's start), else None. Lua: since_row'''
    row=_decode(ctx['read'](ctx['runtime']+'/'+name))
    if not row:return None
    t=_number(row.get('time'))
    if t is None and isinstance(row.get('times'),list) and row['times']:t=_number(row['times'][-1])
    if t is None or (since is not None and t<since):return None
    return row


def _short(value):
    return ''.join(' ' if ord(c)<32 or ord(c)==127 else c for c in str(value))[:120]


def start(ctx,phase,role=None):
    persist_path=ctx['persist']+'/'+MARKER
    prior_text=ctx['read'](persist_path)
    prior=previous(prior_text)
    facts={'previous':prior,'phase':phase if isinstance(phase,str) else None,'reason':previous_reason(prior_text),'crash':False,
           'role':role if isinstance(role,str) else None}
    detail=['']
    try:facts['auto_on']=auto_on(ctx['read'],ctx['runtime'],ctx['persist']) is True
    except Exception:facts['auto_on']=False
    def code_of(fresh,since,row):
        facts['fresh']=fresh;facts['stopped_since']=since
        if not fresh and not since:
            # a12-65: the ended supervisor's own last words (written after its start: newer than its RAM marker)
            started=_number(row.get('time')) if isinstance(row,dict) else None
            exit_row=_since_row(ctx,SELF_EXIT,started)
            if exit_row:
                facts['self_exit']=True
                detail[0]=', exit '+_short(exit_row.get('code') or 'UNKNOWN')+(' in '+_short(exit_row['phase']) if isinstance(exit_row.get('phase'),str) else '')
            else:
                crash=_since_row(ctx,CRASHES,started)
                if crash and crash.get('last_error') is not None:detail[0]=', last error: '+_short(crash['last_error'])
        # the first start of a boot only: the crash verdict of the boot that ended (boot_cause.evaluate)
        if fresh and ctx.get('crash'):
            try:verdict=ctx['crash']()
            except Exception:verdict=None
            facts['crash']=verdict=='crash'
            # a12-9: the kind of THIS boot (power-cut / reboot / crash / unknown) for the Telegram boot message, once per boot (RAM)
            if ctx.get('boot_kind'):
                try:ctx['boot_kind'](verdict,facts['reason'])
                except Exception:pass
        return classify(facts)
    code,fresh,_,recorded,up=_ram_marker(ctx,ctx['runtime']+'/'+SUPERVISOR,code_of)
    facts['uptime']=up
    persisted=prior
    if not (prior=='starting' or (not fresh and prior=='running')):
        try:
            ctx['write_persist'](persist_path,json.dumps({'state':'starting','time':float(ctx['now']())},separators=(',',':'),sort_keys=True))
            persisted='starting'
        except Exception:pass
        # a12-41 (Nano round 9, P1 interruption-start-race): the init script's stop wrote 'stopped' meanwhile: put it back (as
        # mark_running), so the next boot does not read a clean stop as RESTART-INTERRUPTED. Lua: start
        stopping=ctx.get('stopping')
        if persisted=='starting' and stopping and stopping():
            try:
                ctx['write_persist'](persist_path,json.dumps({'state':'stopped','time':float(ctx['now']())},separators=(',',':'),sort_keys=True))
                persisted='stopped'
            except Exception:pass
    _emit(ctx,code,'%s: %s (journal %s, Auto %s, uptime %s s%s)'%(code,TEXT[code],facts['phase'] or 'none','on' if facts['auto_on'] else 'off',
                                                               _uptime_text(up),detail[0]),recorded)
    return {'code':code,'persisted':persisted,'facts':facts}


def mark_running(ctx,handle):
    if not isinstance(handle,dict) or handle.get('persisted')=='running':return False
    stopping=ctx.get('stopping')
    if stopping and stopping():return False
    path=ctx['persist']+'/'+MARKER
    try:
        ctx['write_persist'](path,json.dumps({'state':'running','time':float(ctx['now']())},separators=(',',':'),sort_keys=True))
        ok=True
    except Exception:ok=False
    if ok:handle['persisted']='running'
    if ok and stopping and stopping():
        try:ctx['write_persist'](path,json.dumps({'state':'stopped','time':float(ctx['now']())},separators=(',',':'),sort_keys=True))
        except Exception:pass
        handle['persisted']='stopped'
    return ok


def monitor_start(ctx):
    code,_,_,recorded,up=_ram_marker(ctx,ctx['runtime']+'/'+MONITOR,
                                     lambda fresh,since,row:'RESTART-PROCESS' if not fresh and not since else None)
    if code is None:return None
    _emit(ctx,code,'%s: the monitor process ended without a service stop and procd restarted it (uptime %s s)'%(code,_uptime_text(up)),recorded)
    return code if recorded else None


def context(runtime,persist,record=None,stopping=None,log=None):
    """The router functions: files, stat, agent.atomic_json (fsync on flash), /proc/uptime, logger."""
    import os
    from pathlib import Path
    def read(path):
        try:
            with open(path,'rb') as handle:return handle.read().decode('utf-8','replace')
        except OSError:return None
    def mtime(path):
        try:return os.stat(path).st_mtime
        except OSError:return None
    def write(path,text):
        from agent import atomic_json
        atomic_json(Path(path),json.loads(text))
    def uptime():
        text=read('/proc/uptime')
        try:return float(text.split()[0]) if text else None
        except (ValueError,IndexError):return None
    if log is None:
        from pair_auto import _log as log
    def crash():
        import boot_cause
        return boot_cause.evaluate(persist,write=lambda path,value:write(path,json.dumps(value)))
    def boot_kind(verdict,reason):
        import boot_cause
        return boot_cause.record_kind(runtime,verdict,reason,write=lambda path,value:write(path,json.dumps(value)))
    return {'runtime':str(runtime),'persist':str(persist),'read':read,'mtime':mtime,'write_ram':write,'write_persist':write,
            'now':time.time,'uptime':uptime,'log':log,'record':record,'stopping':stopping,'crash':crash,'boot_kind':boot_kind}
