# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Auto that the owner switched on comes back by itself after a power cut or reboot.

Owner decision 31.10.2026 (soak trial: after sysrq-b Auto stayed off, the tunnels down and the LAN without
internet until somebody pressed Start). The owner's own Start leaves a durable marker on flash
(auto-resume.json); Stop and every give-up leave the stop latch native-stop.json, which is newer and wins.
After a boot the monitor presses Start once for the owner, with the same request and every check Start has
(journal, preparation, pair state): nothing else is bypassed. Programmatic and test starts leave no marker.

Owner decision extension 31.10.2026 (soak: kill -9 of the idle supervisor; procd restarted it, its recovery
revoked the intent and Auto stayed off until somebody pressed Start): an unintended supervisor restart without a
reboot is treated like a power cut. Every supervisor start that finished its recovery writes a fresh token (RAM
supervisor-start.json); a token this monitor has not handled yet starts the same resume once more - the same
marker/stop-latch decision (a deliberate Stop or give-up is newer and wins), every Start check, the monotonic
window - bounded to RESTART_LIMIT resumes per RESTART_WINDOW against a crash loop.

01.11.2026 (BOOT-RECOVERY-2026-11-01.ru.md, power-cut soak alpha21/alpha24): attempts every EVERY=5 s (15 s
before; a refused Start is a read under the lock), the marker and the stop latch are read again before every attempt
(a Stop during the boot window wins at once), and an accepted Start is watched for START_WATCH s: when the pair start
it queued fails (intent failed_request_id = that request) the same Start is pressed again, at most START_RETRIES
times, inside the same window and with every check. Before, Auto stayed off after such a failure.

Lua counterpart: lua/boot_resume.lua (same marker, same decision, same state file).
"""
import json
import math
import threading
import time

MARKER='auto-resume.json'
STATE='boot-resume.json'
WINDOW=600        # at least this many seconds after the first attempt
UNTIL_UPTIME=900  # and never before 15 min of uptime (the supervisor settles a held journal after the tunnels are up)
EVERY=5           # seconds between attempts (15 before 01.11.2026)
START_WATCH=240   # an accepted Start is watched this long (pair begin: ifup -w + vendor quiet, bounded)
START_RETRIES=2   # (kept for the record; the boot resume no longer counts failed pair starts, see HOUR)
# Fix P5 (plug-cut test on the MT3000 alpha12, 09.11.2026): RESUMED only on proof - the pair session of the current request on
# flash, begun (ran) and not ended (session_running); until then WAITING / AUTO-RESUME-STARTING. The Start is watched until
# the end of the window: an intent that goes off while wanted() is a failed (failure_code of a request seen while on) or lost
# (AUTO-RESUME-START-LOST) Start - also after a re-adoption (new id) and after an earlier proof - pressed again after BACKOFF;
# the owner's Stop wins at once; the off row a queued Start has not replaced yet is waited for QUEUE_GRACE s; a Start still on
# without proof at the end of the window is FAILED / AUTO-RESUME-UNCONFIRMED, never pressed twice. Lua: boot_resume.lua.
QUEUE_GRACE=60
PAIR_STATE='pair-auto-state.json'
# Owner decision 10.11.2026 ("RESUMED only with traffic"; PC power-cut matrix: 2072 cases said RESUMED about 65 s after the
# boot while the WAN came up only at 300 s). The begun session is not enough: RESUMED also needs the supervisor's proof that
# the channel of that session carries traffic - the RAM record TRAFFIC (pair_auto.traffic_proof: the kernel policy verified
# on the channel of that session and a successful health probe through it, DNS + HTTPS) naming the same session id. A begun
# session without it is WAITING / CHANNEL_WAIT ("starting, waiting for the channel"); without a begun session WAITING /
# AUTO-RESUME-STARTING as before. Lua: boot_resume.TRAFFIC / boot_resume.proof_level.
TRAFFIC='pair-traffic.json'
CHANNEL_WAIT='AUTO-RESUME-CHANNEL-WAIT'
# Owner decision 09.11.2026 (plug-cut test on the MT3000 alpha12: the reserve's provider refused it ~3 min after the boot, three
# Starts failed VENDOR-WORKER-QUIET-UNVERIFIED within ~4 min and Auto stayed off for good). After a boot with the owner's Auto on
# the resume keeps trying CONTINUOUSLY for HOUR s: a failed pair start is pressed again after BACKOFF s (15, 30, 60, 90, then
# every 120 s), a refused Start every EVERY s during the first CHEAP s, then every REFUSED_EVERY s. After HOUR: FAILED with the
# code of the last attempt (page, Help, Telegram brief) and further attempts every SLOW_EVERY s (the boot thread only; run()
# returns at the hour). An owner Stop ends it at any time. RAM state: a new boot starts a new hour. Lua twin: boot_resume.lua.
HOUR=3600
BACKOFF=(15,30,60,90,120)
CHEAP=600
REFUSED_EVERY=60
SLOW_EVERY=600
BOOT_AGE=900
SUPERVISOR='supervisor-start.json'  # runtime: {"id":<hex32>,"time":} written by each supervisor start after recovery
RESTART_LIMIT=3     # resumes after supervisor restarts within RESTART_WINDOW (monotonic seconds)
RESTART_WINDOW=900
# Refusals that cannot clear within this service run end the resume at once (FAILED with that code). IR-03 (integration
# review 07.11.2026): INTEGRITY-AUTO-BLOCKED (BH-04) reads RUNTIME/integrity.json, rewritten only at a service start, so
# pressing Start every EVERY s for the whole window only churned the status and the log. MAINTENANCE-IN-PROGRESS stays
# a waiting code on purpose: a package operation ends within the window. Lua: boot_resume.RETRY (false = final).
FINAL={'JOURNAL-INTEGRITY-FAILED','INTEGRITY-AUTO-BLOCKED'}


# F-155-5 (fault matrix 09.11.2026): how much newer than a stop latch ahead of the wall clock the owner's Start is stamped
LATCH_STEP=0.001


def start_time(persist=None,now=None):
    """F-155-5 (fault matrix 09.11.2026): the stamp of the owner's Start in the resume marker. The router has no RTC: after
    a backward wall clock step the stop latch native-stop.json (at least the marker time of the Start before it, T1) stands
    ahead of the clock, and a marker with the plain wall time lost against it (wanted(): stopped>=at) - Auto stayed off after
    the next power cut although the owner's last action was Start. The Start is the later action: just after such a latch.
    A missing latch or a damaged stamp keeps the wall time (wanted() decides as before). Lua: boot_resume.start_time."""
    from agent import PERSIST,read_json
    now=float(time.time() if now is None else now)
    try:latch=read_json((persist or PERSIST)/'native-stop.json',None)
    except (OSError,ValueError):return now
    stopped=latch.get('requested') if isinstance(latch,dict) else None
    if type(stopped) in (int,float) and math.isfinite(stopped) and stopped>=now:return float(stopped)+LATCH_STEP
    return now


def remember(persist=None,now=None):
    from agent import PERSIST,atomic_json
    persist=persist or PERSIST
    atomic_json(persist/MARKER,{'enabled':True,'time':start_time(persist,now),'request_source':'manual'})


def wanted(persist=None):
    from agent import PERSIST,read_json
    persist=persist or PERSIST
    try:marker=read_json(persist/MARKER,None)
    except (OSError,ValueError):return False,'AUTO-RESUME-MARKER-INVALID'
    if marker is None:return False,'AUTO-RESUME-NOT-REQUESTED'
    at=marker.get('time') if isinstance(marker,dict) and marker.get('enabled') is True else None
    if type(at) not in (int,float):return False,'AUTO-RESUME-MARKER-INVALID'
    try:latch=read_json(persist/'native-stop.json',None)
    except (OSError,ValueError):return False,'AUTO-RESUME-STOP-UNREADABLE'
    if latch is not None:
        stopped=latch.get('requested') if isinstance(latch,dict) else None
        if type(stopped) not in (int,float) or stopped>=at:return False,'AUTO-RESUME-STOPPED'
    return True,None


# a12-46 (Nano review of -45, X7 confirmed): give_up's own stop latch (native_switch.stop_latch origin GIVE_UP_ORIGIN) is stamped
# no lower than the owner's resume marker, so wanted() was false whenever ROLLBACK-GIVEN-UP was published and the -45 boot resume
# never pressed Start: after a power cut with an interrupted journal the LAN stayed under the VPN-only guard until the owner acted.
# That latch is not the owner's word: while the alarm is published it does not cancel his resume marker. The owner's Stop always
# rewrites the latch without the mark (auto_control.stop), and a give-up never marks a latch that already stopped the marker.
GIVE_UP_ORIGIN='give-up'
RECOVERED='give-up-recovered.json'  # persist: {time, latch=<requested of the give-up latch it ended>, how} (native_switch.give_up_recovered)


def give_up_resume(persist=None,runtime=None):
    """True when only give_up's own latch stands against a valid owner resume marker and ROLLBACK-GIVEN-UP is published (RAM
    status). Never raises. Lua: boot_resume.give_up_resume."""
    from agent import PERSIST,RUNTIME,read_json
    persist=persist or PERSIST
    try:
        marker=read_json(persist/MARKER,None)
        latch=read_json(persist/'native-stop.json',None)
        row=read_json((runtime or RUNTIME)/'native-status.json',None)
    except (OSError,ValueError,TypeError,RecursionError):return False
    at=marker.get('time') if isinstance(marker,dict) and marker.get('enabled') is True else None
    if type(at) not in (int,float) or not math.isfinite(at):return False
    if not isinstance(latch,dict) or latch.get('origin')!=GIVE_UP_ORIGIN:return False
    # a12-68 (OVPN-FAST-FIX F4; native_switch.give_up_recovered): the give-up of that latch ended by itself - Auto comes back like
    # after a power cut; never a permanent STOPPED from that path
    try:done=read_json(persist/RECOVERED,None)
    except (OSError,ValueError,TypeError,RecursionError):done=None
    requested=latch.get('requested');ended=done.get('latch') if isinstance(done,dict) else None
    if (all(type(x) in (int,float) and math.isfinite(x) for x in (requested,ended))) and ended>=requested:return True
    return isinstance(row,dict) and row.get('state')=='BLOCKED' and row.get('alarm')=='ROLLBACK-GIVEN-UP'


def resume_wanted(persist=None,runtime=None):
    """wanted(), or give_up_resume(): the boot/restart resume presses the owner's Start, which ends ROLLBACK-GIVEN-UP
    (auto_control.start). -> (ok, reason) as wanted(). Lua: boot_resume.resume_wanted."""
    ok,reason=wanted(persist)
    if not ok and reason=='AUTO-RESUME-STOPPED' and give_up_resume(persist,runtime):return True,None
    return ok,reason


def keep_after_give_up(persist=None):
    """The resume's Start ended ROLLBACK-GIVEN-UP: the owner's Auto intent outlives give_up's latch (the marker is stamped after
    it, remember()), so the new session, the resume watch and the next power cut see it. Under the control lock (Stop writes
    its latch under it) and only while that latch is still give_up's own: an owner Stop in between always wins. -> True when
    renewed. Never raises. Python only (Lua hands these Starts to agent.py)."""
    from agent import PERSIST,read_json
    from auto_control import control_lock
    persist=persist or PERSIST
    try:
        with control_lock():
            latch=read_json(persist/'native-stop.json',None)
            marker=read_json(persist/MARKER,None)
            if not isinstance(latch,dict) or latch.get('origin')!=GIVE_UP_ORIGIN:return False
            at=marker.get('time') if isinstance(marker,dict) and marker.get('enabled') is True else None
            if type(at) not in (int,float) or not math.isfinite(at):return False
            remember(persist)
            return True
    except (OSError,ValueError,TypeError,RecursionError):return False


def marker_time(persist=None):
    """T1 (trace conformance 04.11.2026): the moment of the owner's last Start as this file tells it, for every writer of
    the stop latch: 0 without a marker, inf for a marker that cannot be read (a Stop then always writes). A Stop must be
    newer than this, or wanted() stays true and Auto comes back after the next power cut against the owner's last Stop.
    Lua: boot_resume.marker_time."""
    from agent import PERSIST,read_json
    try:marker=read_json((persist or PERSIST)/MARKER,None)
    except (OSError,ValueError):return float('inf')
    if marker is None:return 0
    at=marker.get('time') if isinstance(marker,dict) else None
    return at if type(at) in (int,float) and math.isfinite(at) else float('inf')


def session_running(persist,request):
    """P5: positive evidence that the pair session of request has begun and not ended: the flash record (checksum valid) of
    that id, ran=True, phase RUNNING or HELD. Any doubt: False (it only delays RESUMED, never presses a second Start while the
    intent is on). Lua: boot_resume.session_running."""
    if not isinstance(request,str) or not request:return False
    from agent import PERSIST,read_json,checksum
    try:row=read_json((persist or PERSIST)/PAIR_STATE,None)
    except (OSError,ValueError):return False
    data=row.get('data') if isinstance(row,dict) else None
    if not isinstance(data,dict):return False
    try:
        if row.get('sha256')!=checksum(data):return False
    except (TypeError,ValueError):return False
    return data.get('id')==request and data.get('ran') is True and data.get('phase') in ('RUNNING','HELD')


def channel_carrying(runtime,request,started=None):
    """Owner decision 10.11.2026: the supervisor's RAM proof that the channel of the session request carries traffic (TRAFFIC,
    written by pair_auto.traffic_proof once the kernel policy is verified and a health probe through that channel passed). Review
    a12-3 v007: the proof names the session instance too (its begin stamp 'started'): a session begun again under the same
    request needs its own proof. Any doubt: False. Lua: boot_resume.channel_carrying."""
    if not isinstance(request,str) or not request:return False
    if type(started) not in (int,float) or not math.isfinite(started):return False
    from agent import RUNTIME,read_json
    try:row=read_json((runtime or RUNTIME)/TRAFFIC,None)
    except (OSError,ValueError):return False
    return (isinstance(row,dict) and row.get('session')==request and row.get('role') in ('source','target')
            and type(row.get('started')) in (int,float) and row['started']==started)


def session_started(persist,request):
    """The begin stamp of the running session of request (the flash record, as session_running), or None."""
    if not session_running(persist,request):return None
    from agent import PERSIST,read_json
    try:row=read_json((persist or PERSIST)/PAIR_STATE,None)
    except (OSError,ValueError):return None
    data=row.get('data') if isinstance(row,dict) else None
    started=data.get('started') if isinstance(data,dict) else None
    return started if type(started) in (int,float) and math.isfinite(started) else None


def proof_level(persist,runtime,request):
    """-> 'carrying' (begun, not ended, its channel proven: RESUMED), 'running' (begun, the channel not proven yet:
    CHANNEL_WAIT) or None (not begun: AUTO-RESUME-STARTING). Lua: boot_resume.proof_level."""
    if not session_running(persist,request):return None
    return 'carrying' if channel_carrying(runtime,request,session_started(persist,request)) else 'running'


def _key(row):
    return json.dumps(row,sort_keys=True,separators=(',',':')) if isinstance(row,dict) else ''


def stop_label(persist=None,runtime=None):
    """P5: the label of a stop latch after a power cut (the RAM record of the owner's Start died, the flash latch stayed): a
    latch older than the owner's resume marker is not his last word. -> (reason, resume row or None); the decision is
    unchanged. Lua: boot_resume.stop_label."""
    from agent import RUNTIME,read_json
    try:ok,_=wanted(persist)
    except (OSError,ValueError,TypeError):ok=False
    if not ok:return 'CLIENT-STOP',None
    try:row=read_json((runtime or RUNTIME)/STATE,None)
    except (OSError,ValueError):row=None
    row=row if isinstance(row,dict) else None
    if row is not None and row.get('state')=='FAILED':return 'AUTO-RESUME-FAILED',row
    return 'AUTO-RESUME-PENDING',row


def token(runtime=None):
    """The id of the supervisor start that finished its recovery, or None."""
    from agent import RUNTIME,read_json
    try:row=read_json((runtime or RUNTIME)/SUPERVISOR,None)
    except (OSError,ValueError):return None
    value=row.get('id') if isinstance(row,dict) else None
    return value if isinstance(value,str) and len(value)==32 and all(c in '0123456789abcdef' for c in value) else None


def write_token(runtime=None):
    """Called by the supervisor once its recovery is done (the intent fence is behind it)."""
    import uuid
    from agent import RUNTIME,atomic_json
    try:atomic_json((runtime or RUNTIME)/SUPERVISOR,{'id':uuid.uuid4().hex,'time':time.time()})
    except (OSError,ValueError):pass


def new_id():
    """ROADMAP 21: the id (hex32) of a give-up episode, told once by the Telegram sender. Lua: boot_resume.new's new_id."""
    import uuid
    return uuid.uuid4().hex


def _publish(runtime,state,code,attempts,trigger='boot',supervisor=None,notice=None):
    from agent import atomic_json
    row={'state':state,'code':code,'attempts':attempts,'time':time.time(),'trigger':trigger,'supervisor':supervisor}
    if notice is not None:row['notice']=notice  # only inside an episode: every other row stays byte-identical
    try:atomic_json(runtime/STATE,row)
    except (OSError,ValueError):pass


def _resume(runtime,persist,sleep,clock,deadline_after,trigger,slow=False):
    """The resume itself: marker/latch decision, then Start with every check until RESUMED or the window ends.

    slow (the boot thread): after the window FAILED is published and the attempts go on every SLOW_EVERY s until RESUMED,
    an owner Stop or a final code; without it (run(), tests) the call returns FAILED at the end of the window."""
    handled=[token(runtime)]
    notice=[None]  # ROADMAP 21: the id of the give-up episode (boot thread only); None when none can be made = nothing is told
    def give():
        if slow and notice[0] is None:
            try:value=new_id()
            except Exception:value=None
            if isinstance(value,str) and len(value)==32 and all(c in '0123456789abcdef' for c in value):notice[0]=value
    def publish(state,code,attempts,refresh=True):
        current=token(runtime) if refresh else None
        if current is not None:handled[0]=current  # a supervisor restart during this run is served by this run
        _publish(runtime,state,code,attempts,trigger,handled[0],notice[0])
    def give_up(code):
        """The window is over without a running session: FAILED with the last code. In the boot thread this is the give-up of
        the hour - the one place where the episode id is made (once; the 10-min retries publish the same id, the sender tells
        it once). Reached after refused Starts, after failed or lost Starts at the end of the hour (P5) and when a Start stays
        on without proof to the end of the hour (AUTO-RESUME-UNCONFIRMED). Only a final state ends the episode: RUNNING, the
        returned RESUMED (proof at the end of the window) and SKIPPED (the owner's Stop); a transient RESUMED row of a slow
        retry whose session ends again keeps the same id (never a second notice for the same give-up)."""
        give();publish('FAILED',code,attempts)
    ok,reason=resume_wanted(persist,runtime)  # a12-46: give_up's own latch does not cancel the owner's marker
    if not ok:publish('SKIPPED',reason,0);return 'SKIPPED',handled[0]
    from auto_control import start,current_revision
    from pair_auto import intent
    first=clock();attempts=0;code=None;failed_starts=0;gave_up=False
    deadline=first+deadline_after
    slept=[0.0]
    def nap(seconds):
        slept[0]+=seconds;sleep(seconds)
    def expired():
        # without the boot thread (run(), a supervisor restart) the window is also bounded by the time slept: a clock that does
        # not advance (a test, a failing monotonic source) can never keep the call for ever
        return clock()>deadline or (not slow and slept[0]>deadline_after)
    def read_intent():
        try:row=intent()
        except (OSError,ValueError):return None
        return row if isinstance(row,dict) else None
    def watch_start(row):
        """P5: watched until the end of the window. -> ('RESUMED',None) proven at the end of the window | ('STOPPED',why) the
        owner's Stop | ('FAILED',code) a failed or lost Start (pressed again) | ('UNCONFIRMED',code) on without proof (run())."""
        nonlocal gave_up,code
        seen=set();request=None;queued=None;proven=False
        if isinstance(row,dict) and row.get('mode')=='on' and isinstance(row.get('id'),str):request=row['id'];seen.add(request)
        else:queued=_key(row)  # the off row the queued Start has not replaced yet
        level=proof_level(persist,runtime,request) if request is not None else None
        def waiting(level):
            # owner decision 10.11.2026: a begun session whose channel is not proven yet says so (CHANNEL_WAIT)
            return 'FAILED' if gave_up else 'WAITING',code if gave_up else CHANNEL_WAIT if level=='running' else 'AUTO-RESUME-STARTING'
        if level=='carrying':proven=True;publish('RESUMED',None,attempts)  # already begun, its channel proven
        else:publish(*waiting(level),attempts)
        shown=None if proven else waiting(level)
        accepted=clock()
        while True:
            nap(EVERY)
            over=expired()
            current=read_intent()
            if current is None or current.get('mode')=='on':
                if current is not None and isinstance(current.get('id'),str):request=current['id'];seen.add(request);queued=None  # a re-adoption: new id
                level=proof_level(persist,runtime,request) if current is not None else None
                if current is not None and level=='carrying':
                    if not proven:proven=True;shown=None;publish('RESUMED',None,attempts)  # inside a give-up episode: the same id
                elif current is not None and (proven or waiting(level)!=shown):
                    proven=False;shown=waiting(level);publish(*shown,attempts)
                if over:
                    if proven:return 'RESUMED',None
                    if not gave_up:
                        code='AUTO-RESUME-UNCONFIRMED'
                        # review a12-3 v008: a supervisor-restart resume (not slow) whose session has begun keeps watching for
                        # its channel proof another window (FAILED shown meanwhile); one that has not begun ends as before
                        if not slow and level!='running':return 'UNCONFIRMED',code
                        gave_up=True;give_up(code);shown=waiting(level)  # still watched: no second Start while on
                    elif not slow and (clock()>deadline+deadline_after or slept[0]>2*deadline_after):return 'UNCONFIRMED',code
                continue
            if queued is not None and _key(current)==queued and clock()-accepted<QUEUE_GRACE:continue
            ok,why=resume_wanted(persist,runtime)
            if not ok:return 'STOPPED',why
            failed=current.get('failed_request_id')
            if current.get('request_source')=='manual' and not isinstance(failed,str) and _key(current)!=queued:
                return 'STOPPED','AUTO-RESUME-STOPPED'
            failure=current.get('failure_code') if isinstance(failed,str) and failed in seen else None
            return 'FAILED',failure if isinstance(failure,str) else 'AUTO-RESUME-START-LOST'
    def settle(result):
        """-> the final (state, token), or None: Start is pressed again (after BACKOFF / SLOW_EVERY)."""
        nonlocal failed_starts,code,gave_up
        outcome,detail=result
        if outcome=='RESUMED':notice[0]=None;publish('RESUMED',None,attempts,refresh=False);return 'RESUMED',handled[0]
        if outcome=='STOPPED':notice[0]=None;publish('SKIPPED',detail,attempts);return 'SKIPPED',handled[0]
        if outcome=='UNCONFIRMED':publish('FAILED',detail,attempts);return 'FAILED',handled[0]
        failed_starts+=1;code=detail
        if gave_up or expired():
            give_up(code)  # P5 path: failed / lost Starts up to the end of the hour (the id is made once, then kept)
            if not slow:return 'FAILED',handled[0]
            gave_up=True;nap(SLOW_EVERY);return None
        publish('WAITING',code,attempts);nap(BACKOFF[min(failed_starts,len(BACKOFF))-1]);return None
    while True:
        row=read_intent()
        if row is not None and row.get('mode')=='on':
            if not attempts:notice[0]=None;publish('RUNNING',None,attempts);return 'RUNNING',handled[0]
            final=settle(watch_start(row))
            if final:return final
            continue
        if expired() and not gave_up:
            give_up(code or 'AUTO-RESUME-TIMEOUT')
            if not slow:return 'FAILED',handled[0]
            gave_up=True
        # the owner's Stop (or a give-up) during the window is newer than the marker and wins before every attempt
        ok,reason=resume_wanted(persist,runtime)
        if not ok:notice[0]=None;publish('SKIPPED',reason,attempts);return 'SKIPPED',handled[0]
        attempts+=1
        try:reply=start(control_revision=current_revision(),request_source='programmatic')
        except Exception:reply={'accepted':False,'blockers':['AUTO-RESUME-UNCONFIRMED']}
        if isinstance(reply,dict) and reply.get('accepted'):
            final=settle(watch_start(read_intent()))
            if final:return final
            continue
        code=(reply.get('blockers') or ['AUTO-RESUME-UNCONFIRMED'])[0] if isinstance(reply,dict) else 'AUTO-RESUME-UNCONFIRMED'
        if code in FINAL:publish('FAILED',code,attempts);return 'FAILED',handled[0]
        publish('FAILED' if gave_up else 'WAITING',code,attempts)
        nap(SLOW_EVERY if gave_up else EVERY if trigger!='boot' or clock()-first<CHEAP else REFUSED_EVERY)


def run(runtime=None,persist=None,sleep=time.sleep,uptime=None,clock=time.monotonic):
    """Once per boot (the RAM state file marks it); returns the final state.

    The window and the pacing use the monotonic clock: the router has no RTC and NTP steps the wall clock
    forward right after the boot. time.time() is only the published time.
    """
    return _boot(runtime,persist,sleep,uptime,clock)[0]


def _boot(runtime,persist,sleep,uptime,clock,slow=False):
    """-> (state or None, the supervisor token already handled)."""
    from agent import RUNTIME,read_json
    runtime=runtime or RUNTIME
    if uptime is None:
        try:uptime=float(open('/proc/uptime').read().split()[0])
        except (OSError,ValueError,IndexError):uptime=float('inf')
    if (runtime/STATE).exists():
        try:row=read_json(runtime/STATE,{})
        except (OSError,ValueError):row={}
        # a12-41 (Nano round 9, P3 boot-resume-state-exists): a boot episode still WAITING was cut by a monitor restart. The restarted
        # boot thread still only watches (test_boot_notice Kill: never a second boot resume here, so never a second notice), but
        # it hands watch() no handled supervisor start: watch() then resumes once with the current start as a supervisor-restart
        # resume (WINDOW, RESTART_LIMIT, the durable marker's wanted() decides). A decided row is served as before. Lua: tick.
        if isinstance(row,dict) and row.get('state')=='WAITING' and row.get('trigger')=='boot':return None,None
        return None,row.get('supervisor') if isinstance(row,dict) else None
    if uptime>BOOT_AGE:return None,token(runtime)
    return _resume(runtime,persist,sleep,clock,max(HOUR,UNTIL_UPTIME-uptime),'boot',slow)


def watch(runtime=None,persist=None,sleep=time.sleep,clock=time.monotonic,handled=None,rounds=None):
    """Resume once for every supervisor start not handled yet (bounded); rounds limits the loop in tests."""
    from agent import RUNTIME
    runtime=runtime or RUNTIME
    restarts=[];count=0
    while rounds is None or count<rounds:
        count+=1
        sleep(EVERY)
        current=token(runtime)
        if current is None or current==handled:continue
        handled=current
        now=clock();restarts=[t for t in restarts if now-t<RESTART_WINDOW]
        if len(restarts)>=RESTART_LIMIT:
            _publish(runtime,'FAILED','AUTO-RESUME-RESTART-LIMIT',0,'supervisor-restart',handled);continue
        restarts.append(now)
        _,handled=_resume(runtime,persist,sleep,clock,WINDOW,'supervisor-restart')


def _thread_main():
    _,handled=_boot(None,None,time.sleep,None,time.monotonic,slow=True)
    watch(handled=handled)


def start_thread():
    thread=threading.Thread(target=_thread_main,name='boot-resume',daemon=True);thread.start();return thread
