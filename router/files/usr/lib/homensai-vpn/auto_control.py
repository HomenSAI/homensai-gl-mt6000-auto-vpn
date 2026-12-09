# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Serialized UI intent; only the supervisor writes network state.

Resume keeps the existing nonce, certified policy and bounded deadline.
Intent lives in RAM: a UI start never enables unattended reboot startup.
"""
from contextlib import contextmanager
import fcntl
import os
import math
import re
import time
import uuid
from agent import RUNTIME, PERSIST, atomic_json, read_json


def normalize_request_source(value):
    return value if isinstance(value,str) and value in ('manual','test','programmatic') else 'unknown'


def action_context(runtime=None,persist=None,now=None):
    """Read-only, allowlisted audit context. Never locks, enables or certifies Auto."""
    runtime=runtime or RUNTIME;persist=persist or PERSIST;now=time.time() if now is None else now
    candidates=[]
    for path,stamp,action in ((runtime/'auto-control.json','time','start'),(runtime/'pair-auto-control.json','time','start'),(persist/'native-stop.json','requested','stop')):
        try:row=read_json(path,{})
        except (OSError,ValueError,TypeError):continue
        if not isinstance(row,dict):continue
        if action=='start' and row.get('mode')!='on':
            if path.name=='pair-auto-control.json' and row.get('mode')=='off':action='stop'
            else:continue
        epoch=row.get(stamp)
        if type(epoch) not in (int,float) or not 0<epoch<=now or not math.isfinite(epoch):continue
        candidates.append({'control_action':action,'control_source':normalize_request_source(row.get('request_source')),'control_time':epoch})
    return max(candidates,key=lambda row:row['control_time']) if candidates else {}


def manual_action_source(runtime,value,now):
    # Audit only: match the active dispatcher request to this transition's pair.
    for filename in ('pair-manual-control.json','manual-control.json'):
        try:row=read_json(runtime/filename,{})
        except (OSError,ValueError,TypeError):continue
        if not isinstance(row,dict) or row.get('state') not in ('CLAIMED','APPLYING','WAIT-CLIENT'):continue
        updated=row.get('updated',row.get('updated_at'))
        if type(updated) not in (int,float) or not now-90<=updated<=now:continue
        pair=row.get('selection') if filename=='pair-manual-control.json' else {'source':row.get('source_id'),'target':row.get('target_id')}
        if isinstance(pair,dict) and all(isinstance(value.get(k),str) and pair.get(k)==value[k] for k in ('source','target')):
            return normalize_request_source(row.get('request_source'))
    return 'unknown'


def valid_stop(record):
    if not isinstance(record,dict):return False
    if not record:return True
    epoch=record.get('requested')
    try:
        if type(epoch) not in (int,float) or not math.isfinite(epoch) or epoch<=0:return False
    except OverflowError:return False
    if 'all_trials' in record and type(record['all_trials']) is not bool:return False
    if 'control_revision_failed' in record and type(record['control_revision_failed']) is not bool:return False
    return record.get('all_trials') is True or isinstance(record.get('trial'),str) and bool(record['trial'])


def revision_locked(directory, rotate=False):
    """Public freshness marker in RAM. Caller owns this directory's control lock."""
    path=directory/'auto-control-revision.json'
    try:record=read_json(path,{})
    except (OSError,ValueError):record={}
    revision=record.get('revision') if isinstance(record,dict) and set(record)=={'revision'} else None
    if rotate or not isinstance(revision,str) or not re.fullmatch(r'[a-f0-9]{32}',revision):
        revision=uuid.uuid4().hex
        atomic_json(path,{'revision':revision})
    return revision


def current_revision(runtime=None, rotate=False):
    runtime=runtime or RUNTIME
    with control_lock(runtime):return revision_locked(runtime,rotate)


def maintenance_blocker(restore=True):
    """Plan item 54: MAINTENANCE-IN-PROGRESS while the package hooks hold the maintenance marker (PERSIST), else None.
    N1 (alpha12-25): also PREINSTALL-RESTORE-ALREADY-RUNNING while «Restore as it was» owns the router and
    PREINSTALL-RESTORE-REBOOT-REQUIRED while its restored settings wait for the reboot (restore_point.control_blocker);
    restore=False for the monitor service start, which the restore does not concern."""
    from maintenance import blocker
    code=blocker(PERSIST)
    if code or not restore:return code
    try:from restore_point import control_blocker
    except Exception:return None   # a broken restore module never breaks Start/the supervisor
    return control_blocker()


# Lanes step 3b (coordinator 09.11.2026): an owner control request (Start, Stop, return, manual selection, fault test)
# announces itself in RAM BEFORE it waits for the control lock, so a cooperative holder - the lane verification of
# pair_auto.lane_start / lua pair.lane_start, up to lane_apply.VERIFY_SECONDS - aborts, rolls the lane change back and
# releases the lock within a few seconds instead of making the owner wait. One file; the newest request's token; the
# request that took the lock removes it only while it still holds its own token; older than OWNER_WAITING_SECONDS it
# is stale (a request that died). Lua reads the same file (pair.owner_waiting).
OWNER_WAITING='owner-control-waiting.json'
OWNER_WAITING_SECONDS=120


def owner_waiting(directory=None, now=None):
    """The kind of an owner control request waiting for the control lock, or None."""
    try:value=read_json((directory or RUNTIME)/OWNER_WAITING,None)
    except (OSError,ValueError):return None
    if not isinstance(value,dict):return None
    stamp=value.get('time');now=time.time() if now is None else now
    if isinstance(stamp,bool) or not isinstance(stamp,(int,float)) or not math.isfinite(stamp) or not -5<=now-stamp<=OWNER_WAITING_SECONDS:return None
    kind=value.get('kind')
    return kind if isinstance(kind,str) and kind else 'control'


def _announce(path,value):
    """The RAM announcement: its own small atomic write (not the state writer atomic_json: no state file changes)."""
    import json
    pending=path.with_name('.'+path.name+'.%d'%os.getpid())
    with open(pending,'w',encoding='utf-8') as stream:stream.write(json.dumps(value,sort_keys=True))
    os.replace(pending,path)


@contextmanager
def owner_lock(directory=None, kind='control', lock=None):
    """control_lock for an owner request: the RAM announcement first (owner_waiting), removed once the lock is held.
    lock: the caller's own control_lock name (a module that imported it), else this module's."""
    given=directory;directory=directory or RUNTIME
    token=uuid.uuid4().hex
    try:_announce(directory/OWNER_WAITING,{'token':token,'time':time.time(),'kind':kind})
    except (OSError,ValueError,TypeError):pass  # never blocks the request: it then only waits as before
    with ((lock or control_lock)(given) if given is not None else (lock or control_lock)()):
        try:
            if read_json(directory/OWNER_WAITING,{}).get('token')==token:(directory/OWNER_WAITING).unlink()
        except (OSError,ValueError,AttributeError):pass
        yield


# a12-33 R12 (review 15.11): the longest wait for auto-control.lock (Lua: control.CONTROL_LOCK_SECONDS) = OWNER_WAITING_SECONDS;
# the longest cooperative holder (the lane verification) is 60 s. A holder that never lets go gives CONTROL-LOCK-TIMEOUT.
CONTROL_LOCK_SECONDS=120
# a12-34: ONE poll step in both twins (was 0.2 s here, 1 s in Lua): busybox sleep is only guaranteed for whole seconds (its float
# sleep is a build option), so both poll once per second; a waiter enters at most one step after the holder lets go.
CONTROL_LOCK_STEP=1


@contextmanager
def control_lock(directory=None):
    directory = directory or RUNTIME
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink():
        raise ValueError('invalid control directory')
    fd = os.open(str(directory/'auto-control.lock'), os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0), 0o600)
    try:
        deadline = time.monotonic()+CONTROL_LOCK_SECONDS
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX|fcntl.LOCK_NB);break
            except (BlockingIOError, InterruptedError):
                if time.monotonic() >= deadline:raise ValueError('CONTROL-LOCK-TIMEOUT')
                time.sleep(CONTROL_LOCK_STEP)
        yield
    finally:
        os.close(fd)


def readiness(settings, certificate, consumed, selection, blockers, now):
    from native_switch import deadline, Refused
    reasons = list(blockers)
    if any(not isinstance(row,dict) for row in (settings,certificate,consumed)):
        return sorted(set(reasons+['START-STATE-UNVERIFIED']))
    try:until = deadline(settings.get('native_until'))
    except Refused as error:
        until=0;reasons.append(str(error))
    if not now < until <= now + 14400:
        reasons.append('BOUNDED-DEADLINE-REQUIRED')
    if settings.get('native_session_loss') != '1':
        reasons.append('SESSION-LOSS-NOT-ACCEPTED')
    if not settings.get('native_trial') or consumed.get('trial') != settings['native_trial']:
        reasons.append('LAN-TRIAL-REQUIRED')
    count=consumed.get('count',0)
    if type(count) is not int or not 0<=count<3:
        reasons.append('TRIAL-ATTEMPT-LIMIT')
    certified_until=certificate.get('until',0)
    from native_proof import matches
    if not isinstance(selection,dict) or not all(isinstance(selection.get(k),dict) for k in ('source','target')) or not all((
        certificate.get('hash') == selection.get('hash'),
        certificate.get('source') == selection.get('source', {}).get('id'),
        certificate.get('target') == selection.get('target', {}).get('id'),
        certificate.get('direction') == selection.get('direction'),
        type(certified_until) in (int,float) and math.isfinite(certified_until) and certified_until >= until,
        certificate.get('settings_hash') == selection.get('settings_hash'),
        matches(certificate,selection),
    )):
        reasons.append('LAN-TRIAL-REQUIRED')
    return sorted(set(reasons))


def request_horizon(stopped, now):
    """F-155-5 (fault matrix 09.11.2026): the latest valid stamp of a legacy Start request. Normally the wall clock. The
    router has no RTC: after a backward clock step start() stamps the request just after a stop latch that stands ahead of
    the clock (boot_resume.start_time), so such a stamp is valid up to 2*LATCH_STEP after that latch. Every Stop floors its
    latch at the request stamp (stop, native_switch.stop_latch: stop_floor), so a later Stop still wins. Lua:
    auto_control.request_horizon."""
    from boot_resume import LATCH_STEP
    epoch=stopped.get('requested') if isinstance(stopped,dict) else None
    if type(epoch) in (int,float) and math.isfinite(epoch) and epoch>now:return max(now,epoch+2*LATCH_STEP)
    return now


def stop_floor(request):
    """F-155-5: the stamp of the legacy Start request (auto-control.json) a new stop latch must reach; 0 without one.
    Lua: auto_control.stop_floor."""
    stamp=request.get('time') if isinstance(request,dict) else None
    return stamp if type(stamp) in (int,float) and math.isfinite(stamp) and stamp>0 else 0


def effective_intent(settings, stopped, request, now):
    """Malformed, stale/future or different-trial intents cannot enable anything."""
    from native_switch import deadline, Refused
    if any(not isinstance(row, dict) for row in (settings, stopped, request)):
        return False, True
    if not valid_stop(stopped):return False, True
    if stopped.get('control_revision_failed') is True:return False, True
    enabled = settings.get('native_enabled') == '1'
    # An emergency Stop with unknown settings stops the current config-enabled
    # trial too. Only a later explicit UI Start can supersede its durable epoch.
    epoch = stopped.get('requested', 0)
    if stopped.get('all_trials') is True:
        stamp = request.get('time')
        # Only a well-formed later Start for this exact bounded trial can
        # override a global Stop. Malformed records never bypass the latch.
        if not (type(epoch) in (int, float) and math.isfinite(epoch) and epoch > 0
                and request.get('mode') == 'on' and type(stamp) in (int, float)
                and math.isfinite(stamp) and epoch < stamp <= request_horizon(stopped, now)
                and isinstance(request.get('trial'), str) and request['trial']
                and request['trial'] == settings.get('native_trial')):
            return False, True
    stop_latched = bool(stopped and stopped.get('trial') == settings.get('native_trial'))
    if stop_latched and not (type(epoch) in (int,float) and math.isfinite(epoch) and epoch>0):
        return False, True
    if not request or request.get('trial') != settings.get('native_trial'):
        return enabled, stop_latched
    try:until=deadline(settings.get('native_until'))
    except Refused:return False, True
    valid = (request.get('trial') == settings.get('native_trial')
             and type(request.get('until')) in (int,float) and math.isfinite(request['until'])
             and request['until'] == until
             and type(request.get('time')) in (int, float)
             and math.isfinite(request['time'])
             and 0 < request['time'] <= request_horizon(stopped, now)
             and request.get('mode') in ('on','off'))
    if not valid:
        return False, True
    if request['mode'] == 'off' or now >= request['until']:
        return False, True
    if stopped.get('trial') == request['trial'] and stopped.get('requested',0) >= request['time']:
        return False, True
    return True, False


def trial_readiness(settings,consumed,selection,blockers,trial,now):
    """A private explicit calibration intent, never a certificate or Auto resume."""
    import hmac,ipaddress
    from native_switch import deadline,Refused
    reasons=list(blockers)
    if (not isinstance(settings,dict)or not isinstance(consumed,dict)or not isinstance(selection,dict)
            or any(not isinstance(selection.get(k),dict)for k in('source','target'))):return sorted(set(reasons+['START-STATE-UNVERIFIED']))
    configured=settings.get('native_trial')
    if (not isinstance(trial,str)or not re.fullmatch('[a-f0-9]{32}',trial)
            or not isinstance(configured,str)or not re.fullmatch('[a-f0-9]{32}',configured)or not hmac.compare_digest(trial,configured)):
        reasons.append('LAN-TRIAL-REQUIRED')
    if consumed.get('trial')==trial:reasons.append('LAN-TRIAL-REQUIRED')
    try:until=deadline(settings.get('native_until'))
    except Refused:until=0
    count=consumed.get('count',0)
    if 'until'in consumed and type(consumed['until'])in(int,float)and math.isfinite(consumed['until'])and consumed['until']!=until and now<until<=now+14400:count=0
    if type(count)is not int or not 0<=count<3:reasons.append('TRIAL-ATTEMPT-LIMIT')
    if not now<until<=now+14400:reasons.append('BOUNDED-DEADLINE-REQUIRED')
    if settings.get('native_session_loss')!='1':reasons.append('SESSION-LOSS-NOT-ACCEPTED')
    if settings.get('native_enabled')!='0':reasons.append('START-STATE-UNVERIFIED')
    try:
        value=settings.get('native_baseline_exit')
        if type(value)is not str or not ipaddress.IPv4Address(value).is_global:raise ValueError()
    except (ValueError,TypeError):reasons.append('LAN-TRIAL-REQUIRED')
    return sorted(set(reasons))


def _owner_resume_wanted():
    try:
        from boot_resume import wanted
        return wanted()[0] is True
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return False


def _give_up_resume_wanted():
    """a12-46: only give_up's own latch stands against the owner's resume marker while ROLLBACK-GIVEN-UP is published."""
    try:
        from boot_resume import give_up_resume
        return give_up_resume() is True
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return False


# BH-04 (bug hunt 07.11.2026): the init's self-check gate (homensai-vpn-integrity boot) may decide that Auto must not
# run: mode no-auto (the self-check tool is missing or not verifiable) starts no native/pair supervisor, mode stopped
# starts no service at all. A Start accepted then would only queue an intent nobody consumes, and that stale intent
# would start Auto later, after a reinstall. Start is refused instead while RUNTIME/integrity.json (RAM, rewritten at
# every service start) names one of these modes. No report / another mode / an unreadable report: the gate decides.
INTEGRITY_NO_AUTO=('no-auto','stopped')


def integrity_blocker(runtime=None):
    try:record=read_json((runtime or RUNTIME)/'integrity.json',None)
    except (OSError,ValueError,TypeError,RecursionError):return None
    if isinstance(record,dict) and record.get('mode') in INTEGRITY_NO_AUTO:return 'INTEGRITY-AUTO-BLOCKED'
    return None


# Owner decision 07.11.2026 15:10 (MONITOR-BOOT-NOTE.md): the init always starts the monitor, but with option enabled
# other than 1 it starts no Auto supervisor and writes RUNTIME/service-auto.json {"code":"SERVICE-AUTO-OFF"} (RAM,
# removed at every service start). As with BH-04, a Start accepted then would queue an intent nobody consumes that
# starts Auto later: it is refused instead. No record / another code / an unreadable record: the init gate decides.
def service_auto_blocker(runtime=None):
    try:record=read_json((runtime or RUNTIME)/'service-auto.json',None)
    except (OSError,ValueError,TypeError,RecursionError):return None
    if isinstance(record,dict) and record.get('code')=='SERVICE-AUTO-OFF':return 'SERVICE-AUTO-OFF'
    return None


# Fable a1279 H2 (owner rule «Auto и наш VPN никогда вместе»): while the own VPN module runs VPN (/etc/homensai-ov/mode.json mode on,
# enabling or restoring) a Start is refused (OWN-AUTO-REFUSED = VPN-OWN-176), never queued: the page switch is not the only lock.
# Fable a1280 M1: closed until proven open - only no file or mode "off" is no blocker; a damaged file / an unknown mode is what the module
# itself calls `unknown` (its kill switch stays), so Auto must not start on it either.
OWN_MODE='/etc/homensai-ov/mode.json'


# A81-10 (Fable review of -81) + the open item «own_vpn_owns_tunnels on a damaged mode.json»: who owns the tunnels - the ONE truth table
# of the module (py/ov_mode.owner: read the table there). A missing mode.json is `off` only when no takeover mark of the module is next to
# it (a copy of GL, a GL file parked by the hand-off); only `off` means GL owns. agent.own_vpn_owns_tunnels asks this too.
OWN_MARKS=('gl-backup.json','gl-backup.2.json','gl-neutral/99-vpn-client-tunnel-switch','gl-neutral/network-rules')


def own_vpn_state(path=None):
    """-> 'off' | 'on' | 'enabling' | 'restoring' | 'unknown' (the module's ov_mode.owner)."""
    from pathlib import Path
    p=Path(path or OWN_MODE)
    missing=object()
    try:record=read_json(p,missing)
    except (OSError,ValueError,TypeError,RecursionError):return 'unknown'
    if record is missing:
        return 'unknown' if any(os.path.exists(str(p.parent/m)) for m in OWN_MARKS) else 'off'
    mode=record.get('mode') if isinstance(record,dict) else None
    return mode if mode in ('off','on','enabling','restoring') else 'unknown'


def own_vpn_blocker(path=None):
    return None if own_vpn_state(path)=='off' else 'OWN-AUTO-REFUSED'


# a12-97 (owner decision 27.11.2026 «модуль Авто задействовать не будем — отключи заглушкой»; review CRITIC-96 B-05): Auto is OFF in this
# release. The package ships the flag file below; while it exists every Start is refused with AUTO-RETIRED (VPN-INST-187, 005-003-187) before
# anything is read or written - the page, native_start / native_trial_start over RPC or the socket, the boot / restart resume and the
# experiment restart all pass here, so Auto is never started silently. Stop is untouched (an Auto left running by an older version can be
# stopped). The flag is a file of the package, not a uci option: /etc/config is a conffile and an upgrade would keep the old one. Without the
# file (a developer removed it over SSH, the unit tests) the former behaviour is unchanged. Lua twin: control_request.auto_retired_blocker.
AUTO_RETIRED_FLAG='/usr/share/homensai-vpn/auto-retired'


def auto_retired_blocker(path=None):
    return 'AUTO-RETIRED' if os.path.exists(path or AUTO_RETIRED_FLAG) else None


# A81-09 (Fable review of -81, the race «M2»): the product checked mode.json and then wrote its intent, the module checked the intent and
# then wrote 'enabling' - both could pass. Now the product writes its claim RAM/auto-claim.json {pid, t} FIRST, then reads mode.json, then
# writes its intent, then removes the claim; the module writes 'enabling' FIRST and then reads the intent and the claim
# (ov_main.auto_claimed). Whoever sees the other backs off - never both. Lua twin: control_request.lua (claim {t} without a pid).
OWN_CLAIM='auto-claim.json'


def own_claim_write(path,value):
    """-> None (the intent `value` is written to `path`) or the blocker (nothing written). Called under the control lock."""
    from pathlib import Path
    claim=Path(path).parent/OWN_CLAIM
    atomic_json(claim,{'pid':os.getpid(),'t':time.time()})
    try:
        own=own_vpn_blocker()
        if own:return own
        atomic_json(path,value)
        return None
    finally:
        try:claim.unlink()
        except OSError:pass


def start(control_revision=None,trial_nonce=None,request_source=None):
    from native_switch import Linux, journal_read, deadline, Refused, key_blockers
    if auto_retired_blocker():return {'accepted':False,'blockers':['AUTO-RETIRED']}  # a12-97 B-05: Auto is off in this release
    arrived=time.time()
    source='test' if trial_nonce is not None else normalize_request_source(request_source)
    if not isinstance(control_revision,str) or not re.fullmatch(r'[a-f0-9]{32}',control_revision):
        return {'accepted':False,'blockers':['CONTROL-REVISION-STALE']}
    with owner_lock(kind='start'):
        if control_revision!=revision_locked(RUNTIME):
            return {'accepted':False,'blockers':['CONTROL-REVISION-STALE']}
        # Plan item 54 (F-16): a package install/upgrade/removal is running (maintenance.py): nothing starts meanwhile.
        maintenance=maintenance_blocker()
        if maintenance:return {'accepted':False,'blockers':[maintenance]}
        from speed_pause import public as pause_status
        if pause_status().get('active'):return {'accepted':False,'blockers':['SPEED-BUSY']}
        integrity=integrity_blocker() or service_auto_blocker() or own_vpn_blocker()
        if integrity:return {'accepted':False,'blockers':[integrity]}
    # Read-only diagnostics may be slow. They must not hold the lock needed by
    # Stop; a Stop received during preflight invalidates this pending Start.
    backend = Linux()
    try:
        policy = backend.policy()
        settings = policy['settings']
        if not isinstance(settings,dict):raise ValueError('invalid settings')
        phase=journal_read().get('phase')
    except Refused:return {'accepted':False,'blockers':['JOURNAL-INTEGRITY-FAILED']}
    except (OSError,ValueError,TypeError,KeyError):return {'accepted':False,'blockers':['START-STATE-UNVERIFIED']}
    if phase in ('ARMED','APPLYING','WAIT-CLIENT','COMMITTED','HELD-ON-RESERVE','RESTORING','RELEASE-PENDING'):
        # Owner decision 01.11.2026 (variant D): a boot handover on the reserve is the one held journal Start accepts;
        # the new session checks it again and adopts it (pair_auto.boot_handover / pair_auto.begin)
        try:
            from pair_auto import read_state as pair_state,handover_matches
            handed=handover_matches(pair_state(),journal_read())
        except (Refused,OSError,ValueError,TypeError,KeyError):handed=False
        if not handed:
            # a12-44: the owner's Start ends ROLLBACK-GIVEN-UP (owner_recovery_request); refused only when it did not end in time.
            # a12-45 (Nano round 12 finding 6, confirmed: after a power cut with the owner's Auto on, the boot resume's programmatic
            # Start was refused and the router waited for the slow give-up retries, up to ~40 min): the boot/restart resume of the
            # owner's own Auto (boot_resume.wanted: the owner's resume marker, no newer Stop latch) is the owner's Start here too
            # a12-46 (Nano review of -45, X7 confirmed): give_up's own stop latch is stamped no lower than that marker, so
            # wanted() was false whenever ROLLBACK-GIVEN-UP was published and this branch was dead. give_up's own latch (origin
            # give-up, boot_resume.give_up_resume) no longer cancels the marker; an owner Stop rewrites the latch and wins.
            resumed=trial_nonce is None and source=='programmatic' and given_up() and not _owner_resume_wanted() and _give_up_resume_wanted()
            owner=trial_nonce is None and (source=='manual' or source=='programmatic' and given_up() and (_owner_resume_wanted() or resumed))
            if not (owner and owner_recovery_request('start') and wait_journal_closed()):
                return {'accepted':False,'blockers':[GIVEN_UP if given_up() and owner else 'TRANSACTION-IN-PROGRESS']}
            if resumed:
                # the journal is closed: the owner's Auto intent is renewed after give_up's latch (under the control lock, only
                # while that latch is still give_up's own), so the session below and the next power cut keep it
                from boot_resume import keep_after_give_up
                keep_after_give_up()
    from preparation_control import auto_blocker,auto_prepare
    preparation_reason=auto_blocker()
    if preparation_reason:return {'accepted':False,'blockers':[preparation_reason]}
    # R25 (fault matrix 08.11.2026): firewall flow offloading is not repaired by Start (auto_prepare: restart-only), and the
    # pair session's preflight refuses it; a Start accepted now was withdrawn at the next pass. Refused here with its code,
    # before any hand-over or preparation changes anything. Lua: control_request.start (same place).
    from pair_auto import MODE as PAIR_MODE
    if trial_nonce is None and settings.get('pair_auto_mode')==PAIR_MODE:
        from native_switch import flow_offload_blocker
        try:flow=flow_offload_blocker(policy)
        except (AttributeError,TypeError):flow=None  # an unreadable list: begin()'s choose() decides, as before
        if flow:return {'accepted':False,'blockers':[flow]}
    # 03.11.2026: the owner's Start first hands over a session HELD only by a change made outside the app,
    # otherwise preparation (which refuses while a session is HELD) would block that hand-over for good.
    # K1 tail (formal model 03.11.2026): also the boot/restart resume's programmatic Start of the owner's Auto (the
    # owner's resume marker, no newer Stop latch: boot_resume.wanted); release_for_start keeps every other check.
    handover=False
    if trial_nonce is None and (source=='manual' or source=='programmatic' and _owner_resume_wanted()):
        from pair_auto import release_for_start
        refused=release_for_start(control_revision,settings,arrived)
        if refused:return {'accepted':False,'blockers':[refused]}
        handover=True
    # Review 04.11.2026 (finding 4): a Start refused after the hand-over leaves no session for the K9 VPN-only guard
    # (pair_auto.release_orphan_guard: only the guard of a handed-over record nobody took over).
    def orphan_guard():
        if handover:
            from pair_auto import _orphan_guard_safe
            _orphan_guard_safe(backend,start_refused=True)
    # The Auto button sets up what it needs by itself; the owner does nothing else.
    if trial_nonce is None:
        prepared=auto_prepare(settings,control_revision)
        if prepared.get('code'):
            orphan_guard()
            return {'accepted':False,'blockers':[prepared['code']],'prepared':prepared.get('repaired',[])}
    from pair_auto import MODE, request as pair_request
    if trial_nonce is None and settings.get('pair_auto_mode')==MODE:
        # a12-63 (F3): the owner's Start (and only it) brings the pair tunnels up itself (netifd ifup, bounded wait, logged
        # START-PAIR-TUNNELS-RAISED); after a reboot with Auto stopped they carry auto='0' and stay down. Lua: control_request.start hands over here.
        from pair_raise import raise_pair_tunnels
        raise_pair_tunnels(settings,source,control_revision)
        reply=pair_request(control_revision,request_source=source)
        if not (isinstance(reply,dict) and reply.get('accepted')):orphan_guard()
        return reply
    blockers, selection = backend.diagnostic()
    # A Start only arms the watch: the owner's rule of 05.11.2026 asks for the carrying channel. A trial moves onto the other one.
    blockers = key_blockers(blockers, selection, backend if trial_nonce is None else None)
    try:
        consumed=read_json(PERSIST/'native-attempts.json',{})
        reasons = (readiness(settings, read_json(PERSIST/'native-certificate.json',{}),consumed,selection,blockers,time.time())
                   if trial_nonce is None else trial_readiness(settings,consumed,selection,blockers,trial_nonce,time.time()))
    except (OSError,ValueError,TypeError):return {'accepted':False,'blockers':['START-STATE-UNVERIFIED']}
    if reasons:return {'accepted':False,'blockers':reasons}
    with owner_lock(kind='start'):
        if control_revision!=revision_locked(RUNTIME):
            return {'accepted':False,'blockers':['CONTROL-REVISION-STALE']}
        # F-16: the guard writes its marker under this same lock before it assesses; checked again right before the write
        maintenance=maintenance_blocker()
        if maintenance:return {'accepted':False,'blockers':[maintenance]}
        # A damaged journal is a refusal with a code, never a traceback.
        try:phase=journal_read().get('phase')
        except Refused:return {'accepted':False,'blockers':['JOURNAL-INTEGRITY-FAILED']}
        if phase in ('ARMED','APPLYING','WAIT-CLIENT','COMMITTED','HELD-ON-RESERVE','RESTORING','RELEASE-PENDING'):
            return {'accepted':False,'blockers':['TRANSACTION-IN-PROGRESS']}
        try:
            old = read_json(RUNTIME/'auto-control.json',{})
            stopped = read_json(PERSIST/'native-stop.json',{})
            if not isinstance(old,dict) or not isinstance(stopped,dict):raise ValueError('invalid intent')
            current_policy=backend.policy()
            current=current_policy['settings']
            if not isinstance(current,dict):raise ValueError('invalid settings')
        except (OSError,ValueError,TypeError,KeyError):return {'accepted':False,'blockers':['START-STATE-UNVERIFIED']}
        epoch=stopped.get('requested',0)
        if not valid_stop(stopped):
            return {'accepted':False,'blockers':['START-STATE-UNVERIFIED']}
        if stopped.get('control_revision_failed') is True:
            return {'accepted':False,'blockers':['CONTROL-REVISION-STALE']}
        # F-155-5 (fault matrix 09.11.2026): only a latch the wall clock has passed tells the order of this Start. A latch
        # ahead of a stepped-back clock (no RTC) says nothing about it: a Stop after this Start arrived rotated the revision
        # (checked above). The request is then stamped just after that latch (boot_resume.start_time, request_horizon).
        if epoch>=arrived and epoch<=time.time():
            return {'accepted':False,'blockers':['STOP-SUPERSEDED-START']}
        if current_policy!=policy:
            return {'accepted':False,'blockers':['START-CONFIG-CHANGED']}
        now = time.time()
        if not arrived<=now<deadline(settings.get('native_until')):
            return {'accepted':False,'blockers':['BOUNDED-DEADLINE-REQUIRED']}
        if old.get('mode') == 'on' and old.get('trial')==settings.get('native_trial') and effective_intent(settings,stopped,old,now) == (True,False):
            return {'accepted':True,'queued':True,'already_requested':True}
        if type(old.get('time')) in (int,float) and arrived<old['time']<=now:
            return {'accepted':False,'blockers':['STOP-SUPERSEDED-START']}
        own=own_vpn_blocker()  # Fable a1280 M2: «Наш VPN» may have been switched on during the preflight above
        if own:return {'accepted':False,'blockers':[own]}
        from boot_resume import start_time
        own=own_claim_write(RUNTIME/'auto-control.json',{'mode':'on','time':start_time(PERSIST,now),'request_source':source,
                            'trial':settings['native_trial'],'until':deadline(settings.get('native_until'))})  # A81-09
        if own:return {'accepted':False,'blockers':[own]}
        return {'accepted':True,'queued':True}


# a12-44 (MT3000 plug -43 cycle 8960, 17.11.2026): after ROLLBACK-GIVEN-UP every owner Start was refused TRANSACTION-IN-PROGRESS (6 of
# 6) and Stop changed nothing: the owner was trapped (a power cut did not help either: the spent budget is on flash). Now the
# owner's explicit Start or Stop while the supervisor publishes ROLLBACK-GIVEN-UP is the recovery: it leaves RUNTIME/owner-recovery.json
# for the give-up loop (native_switch.give_up -> owner_release: the order before the switch back in UCI, vendor rebuild, VPN-only
# guard, journal ROLLED-BACK, Auto off). Start then waits (bounded, 12 s) for the closed journal and goes on with its normal checks.
OWNER_RECOVERY_NAME='owner-recovery.json'
OWNER_RECOVERY_WAIT=12  # the whole Start stays inside the rpcd call timeout (30 s): never an accepted Start the page saw as failed
GIVEN_UP='ROLLBACK-GIVEN-UP'


def given_up(runtime=None):
    """The supervisor publishes ROLLBACK-GIVEN-UP (RAM status). Never raises."""
    try:row=read_json((runtime or RUNTIME)/'native-status.json',{})
    except (OSError,ValueError,TypeError,RecursionError):return False
    return isinstance(row,dict) and row.get('state')=='BLOCKED' and row.get('alarm')==GIVEN_UP


def owner_recovery_request(source,runtime=None):
    """Leave the owner's recovery request when ROLLBACK-GIVEN-UP is published. -> True when written. Never raises. Lua: control_request
    hands these cases to agent.py (FALLBACK)."""
    runtime=runtime or RUNTIME
    if source not in ('start','stop') or not given_up(runtime):return False
    try:atomic_json(runtime/OWNER_RECOVERY_NAME,{'source':source,'time':time.time()})
    except (OSError,ValueError):return False
    return True


def wait_journal_closed(limit=OWNER_RECOVERY_WAIT,sleep=time.sleep,clock=time.monotonic):
    """Bounded wait for the give-up loop to close the journal (phase None or ROLLED-BACK). -> True when closed."""
    from native_switch import journal_read, Refused
    until=clock()+limit
    while True:
        try:
            if journal_read().get('phase') in (None,'ROLLED-BACK'):return True
        except (Refused,OSError,ValueError):pass
        if clock()>=until:return False
        sleep(0.5)


def stop(runtime=None,persist=None,request_source=None):
    """The owner's Stop (see _stop); a12-44: while ROLLBACK-GIVEN-UP is published it is also the owner's recovery request."""
    requested=normalize_request_source(request_source)=='manual' and owner_recovery_request('stop',runtime)
    result=_stop(runtime=runtime,persist=persist,request_source=request_source)
    if requested and isinstance(result,dict):result=dict(result,owner_recovery=True)
    return result


def _stop(runtime=None,persist=None,request_source=None):
    runtime=runtime or RUNTIME
    persist=persist or PERSIST
    from agent import command
    import json
    import subprocess
    # Stop must never depend on reading the router settings: if they cannot be read, the trial named by
    # the current start request is latched (an in-flight switch stops on any newer stop latch anyway).
    unverified=False
    try:
        internal=json.loads(command(['/usr/bin/lua','/usr/lib/homensai-vpn/native_policy.lua']))
        trial=internal.get('settings',{}).get('native_trial')
        if trial is not None and not isinstance(trial,str):raise ValueError('invalid trial')
    except (OSError,ValueError,AttributeError,RecursionError,subprocess.SubprocessError):
        trial=None;unverified=True
    with owner_lock(runtime,'stop'):
        revision_error=None
        try:revision_locked(runtime,rotate=True)
        except (OSError,ValueError) as error:revision_error=error
        volatile_error=None
        if (runtime/'pair-auto-control.json').exists():
            # Same serialized Stop cancels preparation and all later hops. Review F-26 (06.11.2026): a failed RAM write
            # never skips the durable latch below (the rotated revision already fences the pair); the reply says so.
            try:
                marker=read_json(runtime/'auto-control-revision.json',{}).get('revision','unverified')
                atomic_json(runtime/'pair-auto-control.json',{'mode':'off','revision':marker,'time':time.time(),'request_source':normalize_request_source(request_source)})
            except (OSError,ValueError,TypeError,AttributeError) as error:volatile_error=error
        # The stopped pair no longer consumes its queue. Cancel the exact
        # pending command now; a corrupt result file must never prevent Stop.
        try:
            from pair_manual import terminalize_pending_locked
            terminalize_pending_locked('CANCELLED','CONTROL-REVISION-STALE',runtime=runtime)
        except (OSError,ValueError,TypeError,KeyError):
            pass
        try:request=read_json(runtime/'auto-control.json',{})
        except (OSError,ValueError):request={}
        if not isinstance(request,dict):request={}
        if unverified:trial=request.get('trial')
        # The settings were read before the lock; a start request for another trial since then gets the global latch.
        changed=not unverified and request.get('trial') is not None and request.get('trial')!=trial
        # One durable write targets the current trial, including an in-flight worker.
        try:old=read_json(persist/'native-stop.json',{})
        except (OSError,ValueError):old={}
        if not isinstance(old,dict):old={}
        extra={'settings_unverified':True} if unverified else {}
        if volatile_error is not None:extra['pair_intent_unverified']=True
        previous = old.get('requested')
        requested = request.get('time',0)
        if type(requested) not in (int,float) or not math.isfinite(requested):requested=float('inf')
        # T1 (trace conformance 04.11.2026): pair mode never writes the legacy auto-control.json (time 0), so a Stop after
        # Start, Stop, Start answered already_requested with the older latch: the Start's marker stayed newer and Auto came
        # back after the next power cut. The owner's Start is the later of the request and the resume marker.
        from boot_resume import marker_time
        started=marker_time(persist)
        requested=max(requested,started)
        needs_global = unverified or not trial or changed
        if (revision_error is None and not old.get('control_revision_failed')
                and old and type(previous) in (int, float) and math.isfinite(previous) and previous > 0
                and (old.get('all_trials') is True or not needs_global and old.get('trial') == trial)
                and previous >= requested
                # a12-46: give_up's own latch (boot_resume.GIVE_UP_ORIGIN) is not the owner's word: his Stop always writes his own
                and old.get('origin') != 'give-up'):
            return dict({'queued':True,'already_requested':True},**extra)
        floor=previous if type(previous) in (int,float) and math.isfinite(previous) else 0
        # The router has no RTC: after a boot the wall clock can stand behind a marker written before the power cut. The
        # Stop is still the newer one (boot_resume.wanted: stopped>=at).
        if math.isfinite(started):floor=max(floor,started)
        # F-155-5: and newer than a legacy Start request stamped just after a latch ahead of the clock (start())
        floor=max(floor,stop_floor(request))
        record = {'requested':max(time.time(),floor),'trial':trial,'request_source':normalize_request_source(request_source)}
        if revision_error is not None:record['control_revision_failed']=True
        # a refreshed latch never narrows a global one (a give-up, a Stop with unverified settings)
        if needs_global or revision_error is not None or old.get('all_trials') is True:
            record['all_trials'] = True
        try:atomic_json(persist/'native-stop.json',record)
        except OSError:
            # F-155-4 (fault matrix 08.11.2026): the latch cannot be written (flash full or read-only). The resume marker
            # goes instead (an unlink usually still works on a full flash), so a later boot never starts Auto against this
            # Stop; the reply stays STOP-UNCONFIRMED (agent.control_reply). Lua: control_request.stop.
            from boot_resume import MARKER
            try:(persist/MARKER).unlink()
            except OSError:pass
            raise
        if revision_error is not None:raise revision_error
        return dict({'queued':True},**extra)


def return_request(runtime=None):
    """Operator asks to leave a held/committed reserve; the supervisor answers with the source health check."""
    runtime=runtime or RUNTIME
    from native_switch import journal_read, Refused
    with owner_lock(runtime,'return'):
        maintenance=maintenance_blocker()
        if maintenance:return {'accepted':False,'code':maintenance}
        try:journal=journal_read()
        except (Refused,OSError,ValueError):return {'accepted':False,'code':'JOURNAL-UNVERIFIED'}
        if journal.get('phase') not in ('HELD-ON-RESERVE','COMMITTED'):
            return {'accepted':False,'code':'RETURN-NOT-APPLICABLE'}
        atomic_json(runtime/'native-return.json',{'time':time.time(),'tx':journal.get('tx')})
        return {'accepted':True,'queued':True}


def public_status():
    valid=True
    def record(path):
        nonlocal valid
        try:row=read_json(path,{})
        except (OSError,ValueError):row=None
        if not isinstance(row,dict):valid=False;return {}
        return row
    def stamp(row,key):
        nonlocal valid
        value=row.get(key,0)
        if type(value) not in (int,float) or not math.isfinite(value) or value<0:
            valid=False;return 0
        return value
    request=record(RUNTIME/'auto-control.json')
    stopped=record(PERSIST/'native-stop.json')
    requested=stamp(request,'time');stop=stamp(stopped,'requested');until=stamp(request,'until')
    mode=request.get('mode','off')
    if mode not in ('on','off'):valid=False
    if stop>=requested:mode='off'
    result=record(RUNTIME/'native-return-result.json')
    return_result=None
    if result:
        request_stamp=stamp(result,'request');result_stamp=stamp(result,'time');code=result.get('code')
        if type(result.get('ok')) is not bool or code is not None and (not isinstance(code,str) or not re.fullmatch(r'[A-Z][A-Z0-9_-]{0,95}',code)):
            valid=False
        else:return_result={'request':request_stamp,'ok':result['ok'],'code':code,'time':result_stamp}
    try:revision=current_revision()
    except (OSError,ValueError):revision=None
    if stopped.get('control_revision_failed') is True:revision=None
    from pair_auto import intent as pair_intent, public_phase
    try:pair=pair_intent()
    except (OSError,ValueError):pair=None
    if pair and valid and pair.get('revision')==revision and pair.get('time',0)>stop:
        mode=pair['mode'];requested=max(requested,pair['time']);until=0
    # Why the last Start did not take effect: the refusal code, so the page can always name it.
    failure=None
    code_rx=re.compile(r'[A-Z][A-Z0-9_-]{0,95}')
    try:
        if pair and valid and pair.get('mode')=='off' and pair.get('revision')==revision and isinstance(pair.get('failure_code'),str) and code_rx.fullmatch(pair['failure_code']):
            failure={'code':pair['failure_code'],'time':pair['time'] if type(pair.get('time')) in (int,float) and math.isfinite(pair['time']) else 0}
        else:
            from pair_auto import read_state as pair_state
            held=pair_state()
            if valid and held.get('phase')=='HELD' and isinstance(held.get('recovery_error'),str) and code_rx.fullmatch(held['recovery_error']):
                failure={'code':held['recovery_error'],'time':held.get('started',0) if type(held.get('started')) in (int,float) and math.isfinite(held['started']) else 0}
    except (OSError,ValueError,KeyError,TypeError):failure=None
    context=action_context()
    origin=context.get('control_source','unknown') if valid and context.get('control_time')==max(requested,stop) else 'unknown'
    return {'requested':mode if valid else 'unknown','requested_at':max(requested,stop),
            'request_source':origin,'request_action':('start' if mode=='on' else 'stop' if mode=='off' else None) if valid else None,
            'activation_source':origin if mode=='on' else 'unknown',
            'pair_phase':public_phase(),'failure':failure,
            'control_revision':revision,
            'until':until,'reboot_autostart':False,'return_result':return_result}
