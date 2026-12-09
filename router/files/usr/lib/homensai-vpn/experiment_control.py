"""HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/
experiment_control.py: the Experiment page's RPCs and the experiment runner (2.1.0-alpha11; R8 alpha12: all 20 methods). Engine: experiment.py.

RPC (agent.rpc -> reply):
  experiment        read: the catalogue (every method with its state and the hours an experiment needs), the
                    science curve table, the current / last experiment, its report (ours vs science, advantage with
                    interval, per reporting bucket), the guards that would refuse a start now
  experiment_start  {'method': id} or {'curve': t}, 'duration' (s: 3600 or whole days 1..14), 'report' (3600 | 21600 |
                    86400), 'telegram' (0 = off | 3600 | 21600 | 86400; a final message is sent at the end or stop)
  experiment_stop   {}: ends the experiment now ('interrupted'), restores the owner's settings exactly, keeps every
                    collected number (the runner's RAM aggregates are merged) and sends the final Telegram message
CLI: experiment_control.py run | boot | stop-finish | telegram-final   (the runner, the boot resume of init.d, the slow
     half of Stop, the final message)

Single Python helper (like advisor_control.py): the runner is its own low-rate process (one tick per TICK s, reading
the monitor's status.json), so neither monitor runtime (Lua or Python) carries experiment code and no Lua twin is
needed; the settings are written through the product's validated paths (setup_config.save: setup_detector /
setup_recovery), Auto is stopped before an option of the Auto loop changes and started again ONLY when it was on
right before that stop (the owner's own state, never a new start), terms are never accepted. Refused when unsafe:
maintenance marker, integrity no-auto/stopped (live designs), outside-change hold, monitor down, a speed test or a
switch in progress, unsafe combinations (catalogue 'conflicts'), any validation code of the product's save path.
"""
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import experiment as X

PYTHON='/usr/bin/python3'
APPLY_LOCK='experiment-apply.lock'   # RAM: one settings change at a time (the runner's period switch, Stop's restore, boot)
CODE=re.compile(r'[A-Z][A-Z0-9_-]{0,95}')


def code_of(error,default):
    text=str(error)
    return text if CODE.fullmatch(text) else default


# ---------------------------------------------------------------- the router behind small seams (tests replace it)
class Router:
    def paths(self):
        from agent import RUNTIME,PERSIST
        return Path(RUNTIME),Path(PERSIST)

    def read(self,path,default=None):
        try:
            path=Path(path)
            if path.is_symlink() or path.stat().st_size>4*1024*1024:return default
            return json.loads(path.read_text(encoding='utf-8'))
        except (OSError,ValueError):return default

    def write(self,path,value):
        from agent import atomic_json
        atomic_json(Path(path),value)

    def remove(self,path):
        try:Path(path).unlink()
        except OSError:pass

    def settings(self):
        from agent import inventory
        data=inventory()
        settings=data.get('settings') if isinstance(data,dict) else None
        if not isinstance(settings,dict):raise ValueError('EXPERIMENT-SETTINGS-UNAVAILABLE')
        return settings

    def status(self):
        runtime,_=self.paths()
        return self.read(runtime/'status.json',{}) or {}

    def save(self,kind,arguments):
        """kind: a setup_config.save kind (detector / recovery / response), 'advisor' (advisor_settings: mode + window) or
        'slider' (a position through advisor_control.apply, or the owner's raw slider values back)."""
        try:
            if kind=='advisor':
                from advisor_control import settings_reply
                return settings_reply(arguments)
            if kind=='slider':
                import advisor_control as AC
                if set(arguments)=={'slider_t'}:return AC.apply(arguments['slider_t'],'experiment')
                return AC.restore_raw(arguments)
            from setup_config import save
            return save(arguments,kind)
        except (OSError,ValueError) as error:return {'saved':False,'code':code_of(error,'SETUP-INVALID')}

    def validate(self,kind,arguments):
        try:
            if kind=='detector':
                from setup_config import detector_payload
                detector_payload(arguments)
            elif kind=='response':
                from setup_config import response_payload
                response_payload(arguments)
            elif kind=='advisor':
                import advisor as A
                if arguments.get('mode') not in A.MODES or arguments.get('window') not in A.WINDOWS:return 'ADVISOR-RANGE'
            elif kind=='slider':
                import advisor_control as AC
                return AC.position_code(arguments['slider_t'],self.settings()) if set(arguments)=={'slider_t'} else AC.raw_code(arguments)
            else:
                from recovery_settings import payload
                payload(arguments)
        except ValueError as error:return code_of(error,'SETUP-INVALID')
        return None

    def auto_on(self):
        runtime,_=self.paths()
        intent=self.read(runtime/'auto-control.json',{}) or {}
        pair=self.read(runtime/'pair-auto-control.json',{}) or {}
        return intent.get('mode')=='on' or pair.get('mode')=='on'

    def config_blocked(self):
        from configuration_guard import blocked
        try:return blocked(self.settings())
        except (OSError,ValueError):return 'CONFIG-RECOVERY-UNVERIFIED'

    def auto_stop(self):
        from auto_control import stop
        return stop(request_source='manual')

    def auto_start(self):
        revision=((self.status().get('auto_control') or {}).get('control_revision'))
        from auto_control import start
        return start(revision,request_source='manual')

    def maintenance(self):
        from maintenance import blocker
        _,persist=self.paths()
        code=blocker(persist)
        if code:return code
        try:
            from restore_point import control_blocker   # N1 (alpha12-25)
            return control_blocker()
        except Exception:return None

    def journal(self):
        try:
            import advisor as A
            import netjournal as J
            runtime,persist=self.paths();now=time.time()
            journal=J.load(A.read_text(str(runtime/J.DAYS_NAME)),A.read_text(str(runtime/J.TODAY_NAME)),A.read_text(str(persist/J.FLASH_NAME)))
            return A.summary(journal['days'],journal['cur'],J.day_index(now,time.localtime(now).tm_gmtoff),7)
        except Exception:  # no journal yet is no error: the priors are used and marked
            return None

    def route(self,status,now):
        from route_history import observed_route
        try:return observed_route(status,now)
        except (TypeError,ValueError,KeyError):return 'unknown'

    def calm(self,status,now):
        """None when a period may switch now, else the reason (advisor.calm_codes on fresh files)."""
        try:
            import advisor as A
            from advisor_control import calm_now
            runtime,_=self.paths()
            busy=A.calm_codes(calm_now(str(runtime),now))
            if busy:return busy[0]
        except Exception:return 'EXPERIMENT-CALM-UNKNOWN'
        from speed_pause import public as pause_status
        if pause_status().get('active'):return 'SPEED-BUSY'
        return None

    def telegram(self,text):
        from telegram_report import config_snapshot,send_message,DeliveryError
        try:config=config_snapshot()
        except (OSError,ValueError,subprocess.SubprocessError):return 'TELEGRAM-CONFIG',3600
        if config.get('telegram_enabled') not in (True,'1',1):return 'TELEGRAM-DISABLED',3600
        try:send_message(config,text)
        except DeliveryError as error:return error.code,error.retry_after
        return None,0

    def spawn(self,*args):
        subprocess.Popen([PYTHON,str(Path(__file__).resolve()),*args],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL,start_new_session=True,close_fds=True)

    def log(self,line):
        try:subprocess.run(['logger','-t','homensai-vpn',line],timeout=5,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except (OSError,subprocess.SubprocessError):pass

    def allow(self,name,seconds):
        from rpc_throttle import allow
        return allow(name,seconds)


@contextmanager
def file_lock(path,blocking=True):
    Path(path).parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    fd=os.open(str(path),os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600)
    try:
        try:fcntl.flock(fd,fcntl.LOCK_EX|(0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False;return
        yield True
    finally:os.close(fd)


def state_path(router):
    return router.paths()[1]/X.STATE_NAME


def live_path(router):
    return router.paths()[0]/X.LIVE_NAME


def load_state(router):
    state=router.read(state_path(router))
    return state if X.valid_state(state) else None


def save_state(router,state,now):
    state['saved']=now
    X.compact(state)
    router.write(state_path(router),state)


def runner_alive(router):
    with file_lock(router.paths()[0]/X.LOCK_NAME,blocking=False) as got:
        return not got


# ---------------------------------------------------------------- settings: validate, apply, verify
def payloads(values,settings):
    """The owner-visible options -> [(kind, arguments)] of the product's save paths (setup_detector / setup_recovery /
    setup_response / advisor_settings / the advisor's slider writer), grouped by experiment.groups."""
    from recovery_settings import normalized,DEFAULTS,FLAP_FIELDS
    out=[]
    for kind,part in X.groups(values):
        if kind=='recovery':
            current=normalized(settings)
            args={k:current[k] for k in DEFAULTS if k not in ('attempt_limit','attempt_window','rescue_stable') and k not in FLAP_FIELDS}
            if 'flap_model' in part:
                for k in FLAP_FIELDS:args[k]=current[k]
                args['flap_model']=part['flap_model']
            if 'failure_model' in part:args['failure_model']=part['failure_model']
            for k in ('primary_stable','return_policy'):
                if 'recovery_'+k in part:args[k]=part['recovery_'+k]
            out.append(('recovery',args))
        elif kind=='response':
            # the whole response group as the page sends it (the owner's current values), with the method's options
            args={'metric':settings.get('response_metric') or 'icmp-1.1.1.1','compare':settings.get('response_compare') is True,
                  'fast_switch':settings.get('fast_switch') is not False,'server_pick':settings.get('server_pick') is True,
                  'server_pick_model':settings.get('server_pick_model') or 'simple'}
            args.update(part)
            out.append(('response',args))
        elif kind=='advisor':
            window=settings.get('advisor_window')
            out.append(('advisor',{'mode':part['advisor_mode'],'window':window if window in (1,7,30) else 7}))
        else:out.append((kind,part))
    return out


def validate(router,values,settings):
    for kind,arguments in payloads(values,settings):
        code=router.validate(kind,arguments)
        if code:return code
    return None


def apply(router,values,wait=time.sleep):
    """Write values through the product's save paths. An option of the Auto loop needs Auto off: Stop -> save ->
    Start, and Start only when Auto was on right before this Stop. Returns (code or None, auto_restarted)."""
    if not values:return None,False
    settings=router.settings()
    if all(X.effective(settings,k)==v for k,v in values.items()):return None,False
    jobs=payloads(values,settings)
    needs_stop=X.needs_stop(values)
    was_on=needs_stop and router.auto_on()
    if was_on:
        result=router.auto_stop()
        if not isinstance(result,dict) or result.get('code') in ('STOP-UNCONFIRMED',):return 'EXPERIMENT-STOP-UNCONFIRMED',False
        for _ in range(30):
            if router.config_blocked() is None:break
            wait(1)
    code=None
    for kind,arguments in jobs:
        result=router.save(kind,arguments)
        if not isinstance(result,dict) or result.get('saved') is not True:
            code=(result or {}).get('code') if isinstance(result,dict) else None
            code=code or 'SETUP-SAVE-FAILED';break
    restarted=False
    if was_on:
        for _ in range(10):
            result=router.auto_start()
            if isinstance(result,dict) and result.get('accepted') is True:restarted=True;break
            wait(2)
        if not restarted:code=code or 'EXPERIMENT-AUTO-RESTART-FAILED'
    if code:return code,restarted
    after=router.settings()
    if any(X.effective(after,k)!=v for k,v in values.items()):return 'EXPERIMENT-VERIFY-MISMATCH',restarted
    return None,restarted


def restore(router,state,wait=time.sleep):
    """The owner's settings back exactly (the effective values recorded at the start), verified."""
    code,_=apply(router,state['ours'],wait)
    if code=='EXPERIMENT-VERIFY-MISMATCH':code='EXPERIMENT-RESTORE-MISMATCH'
    state['restored']=None if code else time.time()
    if code:state['notes']=(state['notes']+[code])[-8:]
    return code


# ---------------------------------------------------------------- guards
def guards(router,live,status=None,now=None):
    """Codes that refuse a start now (the page shows them before the button)."""
    now=time.time() if now is None else now
    status=router.status() if status is None else status
    codes=[]
    try:
        code=router.maintenance()
        if code:codes.append(code)
    except (OSError,ValueError):codes.append('EXPERIMENT-GUARD-UNVERIFIED')
    t=status.get('time') if isinstance(status,dict) else None
    if not X.finite(t) or now-t>X.FRESH_S*2:codes.append('EXPERIMENT-MONITOR-DOWN')
    mode=((status.get('integrity') or {}).get('mode')) if isinstance(status,dict) else None
    if live and mode in ('no-auto','stopped'):codes.append('EXPERIMENT-INTEGRITY-NO-AUTO')
    if live and 'PAIR-OUTSIDE-CHANGE-HELD' in json.dumps(status.get('auto_control') or {},ensure_ascii=True):codes.append('PAIR-OUTSIDE-CHANGE-HELD')
    if live:
        calm=router.calm(status,now)
        if calm:codes.append(calm)
    return codes


def refuse(code,**extra):
    return dict({'started':False,'code':code},**extra)


# ---------------------------------------------------------------- RPC
def start_reply(arguments,router=None,now=None):
    router=router or Router();now=time.time() if now is None else now
    keys={'method','methods','curve','duration','report','telegram'}
    if not isinstance(arguments,dict) or not set(arguments)<=keys or sum(k in arguments for k in ('method','methods','curve'))!=1:
        return refuse('EXPERIMENT-FIELDS')
    duration=arguments.get('duration');report=arguments.get('report',3600);telegram=arguments.get('telegram',0)
    if type(duration) is not int or duration not in X.DURATIONS:return refuse('EXPERIMENT-DURATION')
    if type(report) is not int or report not in X.REPORTS or report>duration:return refuse('EXPERIMENT-REPORT')
    if type(telegram) is not int or telegram not in X.TELEGRAM:return refuse('EXPERIMENT-TELEGRAM')
    if 'method' in arguments:
        if not isinstance(arguments['method'],str) or not re.fullmatch(r'[a-z0-9-]{1,40}',arguments['method']):return refuse('EXPERIMENT-METHOD-UNKNOWN')
        spec={'method':arguments['method']}
    elif 'methods' in arguments:
        # a12-71 (owner after-install rule: hmm-fast, consecutive, hmm-or-2 at once): ONE shadow experiment, 2..MULTI_MAX
        # distinct detector methods, all fed the same probes, each with its own report; shadow designs only (a live
        # design switches settings: two at once could not be told apart)
        ids=arguments['methods']
        if not isinstance(ids,list) or not 2<=len(ids)<=X.MULTI_MAX or len(set(map(str,ids)))!=len(ids):return refuse('EXPERIMENT-FIELDS')
        if not all(isinstance(i,str) and re.fullmatch(r'[a-z0-9-]{1,40}',i) for i in ids):return refuse('EXPERIMENT-METHOD-UNKNOWN')
        spec={'method':ids[0],'methods':list(ids)}
    else:
        c=arguments['curve']
        if type(c) not in (int,float) or isinstance(c,bool) or not X.finite(c) or not 0<c<=1:return refuse('EXPERIMENT-CURVE-RANGE')
        spec={'curve':round(float(c),2)}
    cat=X.load_catalogue()
    runtime,_=router.paths()
    with file_lock(runtime/X.STATE_LOCK) as _:
        old=load_state(router)
        if old and old['status'] in X.ACTIVE:return refuse('EXPERIMENT-ACTIVE')
        if not router.allow('experiment',2):return refuse('RPC-RATE-LIMIT')
        try:
            settings=router.settings();arm=X.arms(cat,{'method':spec['method']} if 'method' in spec else spec,settings)
            for other in spec.get('methods',[])[1:]:
                if X.arms(cat,{'method':other},settings)['design']!='shadow':raise ValueError('EXPERIMENT-FIELDS')
        except ValueError as error:return refuse(code_of(error,'EXPERIMENT-FIELDS'))
        if 'methods' in spec:
            if arm['design']!='shadow':return refuse('EXPERIMENT-FIELDS')
            arm=dict(arm,methods=list(spec['methods']))
        live=arm['design']!='shadow'
        if live:
            code=X.conflicts(cat,arm['science'],settings) or validate(router,arm['science'],settings) or validate(router,arm['ours'],settings)
            if code:return refuse(code)
        blockers=guards(router,live,now=now)
        if blockers:return refuse(blockers[0],blockers=blockers)
        identifier=uuid.uuid4().hex
        state=X.new_state(identifier,spec,arm,cat,duration,report,telegram,router.auto_on(),now,settings)
        save_state(router,state,now)
        router.remove(live_path(router))
    router.log('EXPERIMENT-STARTED: %s %s %d s design %s'%(identifier[:8],'+'.join(spec['methods']) if 'methods' in spec else spec.get('method') or 'curve %.2f'%spec['curve'],duration,arm['design']))
    router.spawn('run')
    return {'started':True,'code':None,'id':identifier,'design':arm['design'],'ends':state['ends']}


def merge_live(router,state):
    """The runner's newest RAM aggregates (at most one tick old) replace the flash ones of the same experiment."""
    mem=router.read(live_path(router))
    if isinstance(mem,dict) and isinstance(mem.get('state'),dict) and mem['state'].get('id')==state['id'] and X.valid_state(mem['state']):
        for key in ('buckets','periods','gaps','notes','arm'):state[key]=mem['state'][key]
        if isinstance(mem['state'].get('extra'),list):state['extra']=mem['state']['extra']   # a12-71 multi-method shadow
    return state


def stop_reply(arguments,router=None,now=None,wait=time.sleep):
    router=router or Router();now=time.time() if now is None else now
    if arguments:return {'stopped':False,'code':'EXPERIMENT-FIELDS'}
    runtime,_=router.paths()
    quick=False;code=None
    with file_lock(runtime/X.STATE_LOCK) as _:
        state=load_state(router)
        if not state or state['status'] not in X.ACTIVE:return {'stopped':False,'code':'EXPERIMENT-NONE'}
        if state['status']!='stopping':
            # a12-5 power-cut order: 1. the owner's Stop on flash ('stopping', temp+fsync+rename) before any step that can
            # fail (a failed write raises: nothing acknowledged), 2. the RAM hint for the runner, 3. the fast finish only
            # when no settings change is in flight. A cut after 1 is finished at boot (restore, interrupted), never resumed.
            merge_live(router,state)
            state['status']='stopping';state['stop_requested']=now
            save_state(router,state,now)
            try:router.write(runtime/'experiment-cmd.json',{'id':state['id'],'cmd':'stop','time':now})
            except (OSError,ValueError):pass   # the flash 'stopping' is the truth; the runner re-reads it before a change
            # the runner's in-flight apply holds APPLY_LOCK: never restore beside it (the detached step waits for it). Any failure
            # here (also opening the lock: review a12-5) leaves 'stopping' on flash and the detached step (or boot) ends it
            try:
                with file_lock(runtime/APPLY_LOCK,blocking=False) as free:
                    if free and (state['design']=='shadow' or all(X.effective(router.settings(),k)==v for k,v in state['ours'].items())):
                        code=finish(router,state,'interrupted',now,wait);quick=True
            except (OSError,ValueError):quick=False
    if not quick:
        # Auto may have to stop and start again (up to ~50 s): never inside the rpcd call, whose timeout could cut it
        # half-way; a detached step finishes it and the page reads the outcome at its next poll. A repeated Stop while
        # 'stopping' starts the step again (it may have been lost with a service restart; the step is idempotent).
        router.spawn('stop-finish')
        return {'stopped':True,'pending':True,'code':None,'id':state['id'],'restored':False}
    router.spawn('telegram-final')
    return {'stopped':True,'code':code,'id':state['id'],'restored':state['restored'] is not None}


def stop_finish(router=None,now=None,wait=time.sleep):
    """The detached second half of Stop: restore, verify, mark interrupted, then the final Telegram message."""
    router=router or Router();now=time.time() if now is None else now
    runtime,_=router.paths()
    # lock order APPLY -> STATE (boot the same): waits for the runner's in-flight change, then restores after it
    with file_lock(runtime/APPLY_LOCK) as _,file_lock(runtime/X.STATE_LOCK) as _:
        state=load_state(router)
        if not state or state['status']!='stopping':return 'EXPERIMENT-NONE'
        code=finish(router,state,'interrupted',state.get('stop_requested') or now,wait)
    router.spawn('telegram-final')
    return code


def finish(router,state,status,now,wait=time.sleep):
    code=restore(router,state,wait) if state['design']!='shadow' else None
    state['status']=status;state['ended']=now;state['end_code']=code
    state['telegram_final']=bool(state.get('telegram'))
    save_state(router,state,now)
    router.log('EXPERIMENT-%s: %s%s'%(status.upper(),state['id'][:8],' '+code if code else ''))
    return code


def public_state(state):
    if not state:return None
    keep=('id','spec','methods','design','primary','secondary','effect','ours','science','inverted','stop_needed','auto_was_on','started',
          'ends','duration','report','telegram','plan','status','arm','gaps','notes','telegram_last','telegram_code','restored',
          'ended','end_code','shadow')
    out={k:state.get(k) for k in keep}
    # a12-71: the extra detector methods of a multi-method shadow (their numbers are in read_reply 'reports')
    out['extra']=[{'method':e.get('method'),'detector':e.get('detector')} for e in state.get('extra') or []]
    return out


def read_reply(router=None,now=None):
    router=router or Router();now=time.time() if now is None else now
    cat=X.load_catalogue()
    base=X.baseline(cat,router.journal())
    try:settings=router.settings()
    except ValueError:settings={}
    methods=[]
    for m in cat['methods']:
        row={k:m.get(k) for k in ('id','kind','design','state','title','what','primary','secondary','effect','settings','stop','save')}
        row['needed']=X.hours_needed(cat,m,base)
        # R8: a method no product setting switches, or one that needs the owner's own typed consent first (turbo)
        off=X.availability(m,settings)
        row['available']=off is None;row['unavailable']=off
        if off is None and m['design']!='shadow' and m.get('settings'):
            try:arm=X.arms(cat,{'method':m['id']},settings)
            except ValueError as error:row['note']=code_of(error,'EXPERIMENT-FIELDS')   # e.g. EXPERIMENT-NO-DIFFERENCE
            else:row['note']=X.conflicts(cat,arm['science'],settings);row['inverted']=arm['inverted']   # a12-65: inverse arm
        methods.append(row)
    state=load_state(router)
    rep=None;live=None;reps=None
    if state:
        mem=router.read(live_path(router))
        if isinstance(mem,dict) and isinstance(mem.get('report'),dict) and (mem.get('state') or {}).get('id')==state['id'] and state['status'] in X.ACTIVE:
            rep=mem['report'];live={'runner':mem.get('time'),'raw':mem.get('raw',[])[-60:]}
            reps=mem.get('reports') if isinstance(mem.get('reports'),dict) else None
            state=dict(state,**{k:mem['state'][k] for k in ('arm','gaps','notes','telegram_last','telegram_code') if k in mem['state']})
        else:rep=X.report(state,now);reps=X.reports(state,now)
    curve=X.curve_table(cat)
    for row in curve:row['ours']={k:X.effective(settings,k) for k in row['values']}
    return {'v':1,'now':now,'catalogue':{'methods':methods,'metrics':cat['metrics'],'alpha':cat['alpha'],'power':cat['power'],
            'baseline':base,'curve':curve,'curve_about':cat['curve']['about'],'durations':list(X.DURATIONS),'reports':list(X.REPORTS),
            'telegram':list(X.TELEGRAM)},
            'experiment':public_state(state),'report':rep,'reports':reps,'live':live,'runner':bool(state and state['status'] in X.ACTIVE and runner_alive(router)),
            'blockers':{'shadow':guards(router,False,now=now),'live':guards(router,True,now=now)}}


def reply(method,arguments):
    if method=='experiment':
        if arguments:raise ValueError('RPC-UNEXPECTED-ARGS')
        return read_reply()
    if method=='experiment_start':return start_reply(arguments)
    if method=='experiment_stop':return stop_reply(arguments)
    raise ValueError('RPC-UNKNOWN-METHOD')


# ---------------------------------------------------------------- the runner
class Runner:
    def __init__(self,router,state,clock=time.time,wait=time.sleep):
        self.r=router;self.state=state;self.clock=clock;self.wait=wait
        self.cursor={};self.raw=[];self.pending_since=None;self.last_flash=clock();self.last_live=0.0;self.last_report=0.0
        self.report=None;self.last_tick=None;self.failures=0;self.hold_until=0.0;self.fail=False
        self.live=X.Live();self.shadow=None;self.halt=False;self.extra=[];self.reports=None
        if state['shadow']:
            # ours = the owner's settings as recorded at the start (also when a method period happens to be open)
            settings=dict(router.settings(),**{X.OPTION_INVENTORY.get(k,k):v for k,v in state['ours'].items()})
            spec_o=X.detector_spec(settings)
            spec_s=X.detector_spec(settings,state['detector'] or self.method_detector())
            self.shadow=X.Shadow(spec_o,spec_s)
            # a12-71: one more Shadow per extra method (its own 'ours' copy: paired delays stay per method); <= MULTI_MAX-1
            self.extra=[X.Shadow(spec_o,X.detector_spec(settings,e.get('detector') or {'type':'hmm'})) for e in state.get('extra') or []]
        self.period=state['periods'][-1] if state['periods'] and state['periods'][-1].get('open') else None

    def method_detector(self):
        cat=X.load_catalogue();m=X.method(cat,self.state['spec'].get('method',''))
        return (m or {}).get('detector') or {'type':'hmm'}

    def note(self,code):
        if code and code not in self.state['notes'][-3:]:self.state['notes']=(self.state['notes']+[code])[-8:]
        self.raw=(self.raw+[[round(self.clock()),code]])[-X.RAW_MAX:]

    def stopped(self):
        if self.halt:return True
        runtime,_=self.r.paths()
        cmd=self.r.read(runtime/'experiment-cmd.json')
        return isinstance(cmd,dict) and cmd.get('id')==self.state['id'] and cmd.get('cmd')=='stop'

    def halted(self,fail_closed=True):
        """The RAM hint OR the flash state says this experiment is no longer the runner's to drive (the owner's Stop on
        flash, ended, another id). fail_closed: an unreadable state also skips the step (a settings change, a write)."""
        if self.stopped():return True
        disk=load_state(self.r)
        if disk is None:return fail_closed
        if disk['id']!=self.state['id'] or disk['status']=='stopping' or disk['status'] not in X.ACTIVE:
            self.halt=True;return True
        return False

    def new_samples(self,status):
        rows=[s for s in (status.get('samples') or []) if isinstance(s,dict) and isinstance(s.get('id'),str) and X.finite(s.get('time'))]
        rows.sort(key=lambda s:s['time']);out=[]
        for s in rows:
            if s['time']>self.cursor.get(s['id'],-1):out.append(s);self.cursor[s['id']]=s['time']
        return out

    def switch(self,arm,now,status,k):
        """Open planned period k of arm: apply its values (B = the method, A = the owner's); a washout only follows a real
        change of the settings (two periods of the same arm in a row, AB|BA, continue without one)."""
        if self.state['design']=='shadow':return True
        if arm==self.state['arm']:
            if self.period is not None:self.period.pop('open',None)
            self.period=X.new_period(len(self.state['periods']),arm,now,k,0.0);self.period['open']=True
            self.state['periods'].append(self.period);self.flash(now)
            return True
        calm=self.r.calm(status,now)
        if calm:
            if self.pending_since is None:self.pending_since=now
            if now-self.pending_since<X.CALM_WAIT_MAX:return False
            self.note('EXPERIMENT-SWITCH-SKIPPED');self.pending_since=None;return False
        values=self.state['science'] if arm=='s' else self.state['ours']
        with file_lock(self.r.paths()[0]/APPLY_LOCK) as _:
            # a12-5: the owner's Stop wins an in-flight change: re-checked under the lock its restore takes after us
            if self.halted():
                self.pending_since=None;return False
            code,_=apply(self.r,values,self.wait)
            if code and arm=='s':restore(self.r,self.state,self.wait)
        self.pending_since=None
        if code:
            # never a stop/start loop: the owner's settings back, a 10 min pause, the experiment fails after 3 refusals
            self.note(code);self.failures+=1;self.hold_until=now+600
            if arm=='s':self.state['arm']='o'
            if self.failures>=3:self.state['notes']=(self.state['notes']+['EXPERIMENT-APPLY-FAILED'])[-8:];self.fail=True
            return False
        self.failures=0
        if self.period is not None:self.period.pop('open',None)
        self.period=X.new_period(len(self.state['periods']),arm,now,k,self.state['plan']['washout']);self.period['open']=True
        self.state['periods'].append(self.period);self.state['arm']=arm
        self.note('EXPERIMENT-PERIOD-'+('B' if arm=='s' else 'A'))
        self.flash(now)
        return True

    def flash(self,now):
        with file_lock(self.r.paths()[0]/X.STATE_LOCK) as _:
            if self.halted():return
            save_state(self.r,self.state,now)
        self.last_flash=now

    def write_live(self,now,force=False):
        if not force and now-self.last_report>=60:
            self.report=X.report(self.state,now);self.reports=X.reports(self.state,now);self.last_report=now
        self.r.write(live_path(self.r),{'time':now,'state':self.state,'report':self.report,'reports':self.reports,'raw':self.raw[-X.RAW_MAX:]})
        self.last_live=now

    def tick(self):
        now=self.clock();st=self.state
        if self.halted(fail_closed=False):return False
        status=self.r.status();t=status.get('time') if isinstance(status,dict) else None
        fresh=X.finite(t) and now-t<=X.FRESH_S
        dt=0.0 if self.last_tick is None else min(max(now-self.last_tick,0.0),3*X.TICK)
        self.last_tick=now
        if now>=st['ends']:
            if self.shadow:self.shadow.finish(now,X.bucket_for(st,st['ends']-1))
            for e,sh in zip(st.get('extra') or [],self.extra):sh.finish(now,X.bucket_for(st,st['ends']-1,e['buckets']))
            with file_lock(self.r.paths()[0]/X.STATE_LOCK) as _:
                if self.halted():return False
                finish(self.r,st,'completed',now,self.wait)
            self.write_live(now)
            self.r.spawn('telegram-final')
            return False
        planned=X.scheduled_arm(st,now);k=X.scheduled_index(st,now)
        if st['design']!='shadow' and fresh and now>=self.hold_until and (planned!=st['arm'] or self.period is None or self.period.get('k')!=k):
            self.switch(planned,now,status,k)
        if self.fail:
            with file_lock(self.r.paths()[0]/X.STATE_LOCK) as _:
                if self.halted():return False
                finish(self.r,st,'failed',now,self.wait)
            self.write_live(now);self.r.spawn('telegram-final')
            return False
        if fresh:
            samples=self.new_samples(status)
            bucket=X.bucket_for(st,now);bucket['exp']+=dt
            if self.shadow:
                for s in samples:self.shadow.feed(s,bucket)
            for e,sh in zip(st.get('extra') or [],self.extra):  # a12-71: the same probes to every extra detector
                b=X.bucket_for(st,now,e['buckets']);b['exp']+=dt
                for s in samples:sh.feed(s,b)
            if self.period is not None:
                counting=now>=self.period['s']+self.period.get('w',st['plan']['washout'])
                primary=(status.get('native_failover') or {}).get('source')
                self.live.tick(self.r.route(status,now),primary,samples,now,dt,self.period,counting)
        elif dt:
            gaps=st['gaps']
            if gaps and gaps[-1][1]>=now-3*X.TICK:gaps[-1][1]=round(now)
            else:gaps.append([round(now-dt),round(now)]);st['gaps']=gaps[-50:]
        if X.telegram_due(st,now):self.send(now,False)
        if now-self.last_live>=30:self.write_live(now)
        if now-self.last_flash>=X.FLASH_EVERY:self.flash(now)
        return True

    def send(self,now,final):
        rep=X.report(self.state,now)
        code,retry=self.r.telegram(X.telegram_text(self.state,rep,now,final=final))
        self.state['telegram_code']=code
        self.state['telegram_last']=now if code is None else now-self.state['telegram']+max(300,min(3600,retry or 300))
        if code:self.note(code)

    def run(self,max_ticks=None):
        n=0
        while self.tick():
            n+=1
            if max_ticks is not None and n>=max_ticks:break
            self.wait(X.TICK)


def run(router=None,clock=time.time,wait=time.sleep,max_ticks=None):
    router=router or Router()
    runtime,_=router.paths()
    with file_lock(runtime/X.LOCK_NAME,blocking=False) as got:
        if not got:return 'EXPERIMENT-RUNNER-BUSY'
        state=load_state(router)
        if not state or state['status'] not in X.ACTIVE:return 'EXPERIMENT-NONE'
        merge_live(router,state)
        Runner(router,state,clock,wait).run(max_ticks)
    return None


def boot(router=None,now=None,wait=time.sleep):
    """init.d after a boot or a service restart: a running experiment resumes (gap recorded; the owner's settings are
    put back first when the method's period was open, the scheduler re-applies it with a fresh washout) or, past its
    end, ends cleanly. Never starts Auto by itself: apply() starts it only when it was on right before its own Stop."""
    router=router or Router();now=time.time() if now is None else now
    runtime,_=router.paths()
    # a12-5: the owner's Stop reached the flash before the power (or the service) went: finish it (restore, interrupted
    # at the Stop time), never resume it. Lock order APPLY -> STATE as stop_finish; idempotent after another cut.
    with file_lock(runtime/APPLY_LOCK) as _,file_lock(runtime/X.STATE_LOCK) as _:
        state=load_state(router)
        stopped=bool(state and state['status']=='stopping')
        if stopped:finish(router,state,'interrupted',state.get('stop_requested') or now,wait)
    if stopped:
        router.spawn('telegram-final')
        return 'EXPERIMENT-STOPPED-AT-BOOT'
    if runner_alive(router):return 'EXPERIMENT-RUNNER-BUSY'
    with file_lock(runtime/X.STATE_LOCK) as _:
        state=load_state(router)
        if not state or state['status'] not in X.ACTIVE:return 'EXPERIMENT-NONE'
        rebooted=router.read(live_path(router)) is None
        merge_live(router,state)
        if rebooted:
            state['gaps']=(state['gaps']+[[round(state['saved']),round(now)]])[-50:]
            state['notes']=(state['notes']+['EXPERIMENT-REBOOT-GAP'])[-8:]
        if state['periods'] and state['periods'][-1].get('open'):state['periods'][-1].pop('open',None)
        if state['design']!='shadow' and state.get('arm')=='s':restore(router,state,wait)
        state['arm']='S' if state['design']=='shadow' else None
        if now>=state['ends']:
            finish(router,state,'completed',now,wait)
            router.spawn('telegram-final')
            return 'EXPERIMENT-ENDED-OFFLINE'
        save_state(router,state,now)
    router.spawn('run')
    return None


def telegram_final(router=None,now=None):
    router=router or Router();now=time.time() if now is None else now
    runtime,_=router.paths()
    with file_lock(runtime/X.STATE_LOCK) as _:
        state=load_state(router)
        if not state or state['status'] not in X.ENDED or not state.get('telegram_final'):return 'EXPERIMENT-NONE'
        state['telegram_final']=False
        save_state(router,state,now)
    code,_=router.telegram(X.telegram_text(state,X.report(state,now),now,final=True))
    with file_lock(runtime/X.STATE_LOCK) as _:
        fresh=load_state(router)
        if fresh and fresh['id']==state['id']:
            fresh['telegram_code']=code;fresh['telegram_last']=now
            save_state(router,fresh,now)
    return code


def main(argv):
    if len(argv)==2 and argv[1]=='run':
        print(run() or 'OK');return 0
    if len(argv)==2 and argv[1]=='boot':
        print(boot() or 'OK');return 0
    if len(argv)==2 and argv[1]=='stop-finish':
        print(stop_finish() or 'OK');return 0
    if len(argv)==2 and argv[1]=='telegram-final':
        print(telegram_final() or 'OK');return 0
    raise SystemExit('usage: experiment_control.py run | boot | stop-finish | telegram-final')


if __name__=='__main__':
    sys.exit(main(sys.argv))
