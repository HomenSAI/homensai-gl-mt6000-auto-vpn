"""HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE. Experimental, deadline-limited switching of existing GL.iNet rules.

Separate procd supervisor; does not start profiles, edit keys, or disable Kill Switch.
Only two adjacent, unrestricted, already connected VPN rules may exchange order.
No automatic use before an externally confirmed trial. Unknown prerequisites block.
"""
import copy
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
import socket  # noqa: F401  (tests patch native_switch.socket)
import ssl  # noqa: F401  (tests patch native_switch.ssl)
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime
import retry_policy

# The daemon/apply CLI and imported helpers must share exception classes,
# Stop and proof scope. A second module instance can turn a coded refusal into
# an uncaught daemon crash and make procd roll an otherwise owned session back.
if __name__=='__main__':
    sys.modules['native_switch']=sys.modules[__name__]

import takeover_journal
from agent import RUNTIME, PERSIST, TERMS_VERSION, atomic_json, read_json, command, inventory, probe, bound_socket,route_binding
from failover_plan import streak
from native_history import History
from probe_deadline import DeadlineSocket, HTTP_SECONDS, remaining

HELPER='/usr/lib/homensai-vpn/native_policy.lua'
TABLE='homensai_vpn_guard'
JOURNAL=PERSIST/'native-transaction.json'
STATE=RUNTIME/'native-status.json'
CERT=PERSIST/'native-certificate.json'
ATTEMPTS=PERSIST/'native-attempts.json'
PREPARE=PERSIST/'acceleration-prepare.json'
SAFE=re.compile(r'^[A-Za-z0-9_]{1,64}$')
LANE_VIA=re.compile(r'^(wgclient|ovpnclient)[0-9]{1,3}$')  # a12-57 W3b: tunnel interfaces of lane rules
_VPN_DEVICE=re.compile(r'(wgclient|ovpnclient|tun|wg)[0-9]+')  # a12-65 F3: vpn_device
STOP=False
PROOF_SCOPE='external-lan'
RECOVERY_PHASES={'ARMED','APPLYING','WAIT-CLIENT','RESTORING','RELEASE-PENDING'}


class Refused(Exception):
    pass


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def key_unaccepted(*profiles):
    """server_pin.py (option server_key_pin 'enforce'): SERVER-KEY-UNACCEPTED when one of these profiles has a changed, not
    yet accepted server key, else None. Review 04.11.2026 (findings 1, 2): this is no blocker of diagnostic() any more.
    diagnostic() answers whether the route and the vendor can be proven; a key is a question of trust in one channel and says
    nothing about either. As a blocker it failed the proof of a finished rollback (Stop on the reserve: ROLLBACK-UNVERIFIED,
    journal RESTORING, 90 s wait) and stopped every decision of a working pair (a changed key on the primary, the primary
    dies, a clean reserve stays unused). The gate is directional now: only a move ONTO the channel is refused
    (attempt, instant_manual, operator_return, committed_recovery_decision, forward_resume, pair_auto.tick); leaving it, the
    emergency return to a clean channel and every rollback stay free. A Start: carrying_unaccepted. Lua: backend.key_unaccepted,
    transaction.key_unaccepted."""
    from server_pin import gate
    def read(path):
        try:
            with (Path(path) if isinstance(path,str) else path).open('rb') as stream:return stream.read(2*1024*1024).decode('latin-1')
        except OSError:return None
    return gate(read,RUNTIME,PERSIST,[x for x in profiles if isinstance(x,str)])


def carrying_unaccepted(backend,selection):
    """The rule of a Start (owner 05.11.2026): only the channel that carries the traffic after the Start must be clean. The live
    policy order names it, so it is the source on a fresh Start, the reserve on a boot handover, and the reserve too when the
    router already has it first (RESERVE-ALREADY-FIRST). A key on the other channel lets the Start go: the directional gate
    (key_unaccepted) still refuses every move onto it. An order that proves no role counts both channels, as before.
    Lua: transaction.carrying_unaccepted."""
    from pair_policy import proof,role
    try:carrying=selection[role(proof(selection),backend.order()[0])]['id']
    except (Refused,OSError,ValueError,KeyError,TypeError,AttributeError,IndexError,subprocess.SubprocessError):
        return key_unaccepted(*[(selection.get(name) or {}).get('id') for name in ('source','target')])
    return key_unaccepted(carrying)


def key_blockers(blockers,selection,backend=None):
    """blockers of a whole pair outside a running session (the legacy one-shot buttons, a fault test, a trial): either channel
    counts, they move onto the other one at once. With backend (a legacy Start, which only arms the watch): the rule of a
    Start, carrying_unaccepted."""
    if not isinstance(selection,dict):return blockers
    ids=[(selection.get(role) or {}).get('id') for role in ('source','target')]
    pinned=carrying_unaccepted(backend,selection) if backend is not None else key_unaccepted(*ids)
    return blockers+[pinned] if pinned and pinned not in blockers else blockers


def bind_policy_context(backend,record):
    setter=getattr(backend,'use_process_bindings',None)
    if callable(setter):setter(record.get('process_bindings'))


def pair_event_fields(journal,completed=False,outcome=None,restoring=False,restore_order=None):
    from pair_policy import metadata,role
    context=metadata(journal)
    if context is None:return {}
    before=journal.get('restore_before_order',journal['after']) if restoring else journal['before']
    after=(restore_order or journal.get('restored_order',journal.get('restore_target_order',context['primary_order']))) if restoring else journal['after']
    # Refusal names what was requested; after/restored_order remain the actual unchanged order.
    destination=context['destination_role'] if outcome=='refused' else role(context,after)
    result={'before_policy_role':role(context,before),'destination_role':destination,'destination_profile_id':journal[destination],
            'before_order':list(before),'after_order':list(after),'session_order':list(context['session_order']),
            'route_changed':before!=after and outcome!='refused','transition_completed':completed,
            'activation_reapply':journal.get('activation_reapply') is True and not restoring}
    result['transition_metadata_present']=True
    verified=journal.get('restore_before_verified') if restoring else journal.get('kernel_before_verified')
    if verified is True:
        origin=role(context,before);result.update(from_role=origin,from_profile_id=journal[origin])
        profiles=journal.get('vendor_profiles',{})
        if origin!=destination and profiles.get(origin) and profiles.get(destination):result['transition_kind']=transition_kind(profiles[origin],profiles[destination])
    if restoring and journal.get('restored_order') is not None:result['restored_order']=list(journal['restored_order'])
    if outcome is not None:result['transition_outcome']=outcome
    return result


def publish(value):
    value=dict(value,time=time.time())
    if value.get('proof_scope',PROOF_SCOPE)=='router-probed-ipv4' or value.get('mode')=='continuous-pair':
        from channel_path import from_kernel
        value['mode']='continuous-pair'
        value['transition_metadata_present']=True
        value.setdefault('route_changed',False)
        kernel=value.pop('kernel_proof',None)
        value['channel_path']=from_kernel(kernel,value.get('source'),value.get('target'),value['time'])
        if value.get('state') in ('BLOCKED','ARMED','APPLYING','WAIT-CLIENT','RESTORING') or value.get('blockers'):
            value['channel_path']=from_kernel(None,value.get('source'),value.get('target'),value['time'])
            value['channel_path']['transitioning']=value.get('state') in ('ARMED','APPLYING','WAIT-CLIENT','RESTORING')
        if not value['channel_path']['confirmed']:
            value['kernel_policy_verified']=False
            if value.get('kernel_policy_verified') is not True:value['readiness_verified']=False
    # This is observation-only: missing/corrupt evidence cannot affect Stop or routing.
    value.pop('latency',None);value.pop('website_response',None)
    from native_history import capture_transition_latency,transition_destination,capture_website_response
    role,identifier=transition_destination(value)
    if identifier:
        try:
            journal=journal_read()
            if journal.get('source')==value.get('source') and journal.get('target')==value.get('target'):
                snapshot=read_json(RUNTIME/'status.json',{});binding=(journal.get('vendor_profiles') or {}).get(role)
                latency=capture_transition_latency(value,snapshot,binding,value['time'])
                if latency is not None:value['latency']=latency
                response=capture_website_response(value,snapshot,binding,value['time'])
                if response is not None:value['website_response']=response
        except (Refused,OSError,ValueError,TypeError,KeyError,OverflowError):pass
    from auto_control import action_context,manual_action_source
    value.update(action_context(RUNTIME,PERSIST,value['time']))
    if value.get('reason')=='PAIR-STOPPED' and value.get('control_action')=='stop':value.setdefault('transition_source',value.get('control_source','unknown'))
    if value.get('manual') is True or value.get('reason') in ('OPERATOR-MANUAL','OPERATOR-RETURN'):
        if 'transition_source' not in value:value['transition_source']=manual_action_source(RUNTIME,value,value['time'])
    elif value.get('trial') is True or value.get('reason') in ('OPERATOR-TRIAL','TRIAL-PASSED'):value.setdefault('transition_source','test')
    elif value.get('reason') in ('SOURCE-FAILED','PRIMARY-STABLY-RECOVERED','RESERVE-FAILED-PRIMARY-VERIFIED'):
        from fault_control import testing_profile
        tested=value.get('source') if value.get('reason')=='SOURCE-FAILED' else value.get('target')
        value.setdefault('transition_source','test' if tested and testing_profile(tested) else 'automatic')
    value.setdefault('proof_scope',PROOF_SCOPE)
    if value['proof_scope']=='router-probed-ipv4':
        value.setdefault('mode','continuous-pair')
        value['external_lan_verified']=False
    from stats_mode import history_target
    directory,limit=history_target(RUNTIME,PERSIST)  # always the flash history: switch events are rare
    try:History(directory,limit=limit).record(value)
    except (OSError,ValueError,KeyError,TypeError):
        atomic_json(STATE,{'state':'BLOCKED','blockers':['HISTORY-001']})
        raise Refused('HISTORY-001')
    if isinstance(value.get('channel_path'),dict):
        # The last LAN DNS follow of this process (dns_mark.py), status only: not part of the history record.
        from dns_mark import view
        dns=view()
        if dns is not None:value=dict(value,channel_path=dict(value['channel_path'],dns_mark=dns))
    atomic_json(STATE,value)


RETURN_CHECKS=6
# Owner decision (18 Oct 2026): a full LAN block for an unreadable journal happens once; a rollback that failed twice is not retried.
ROLLBACK_FAILURE_LIMIT=2
# a12-70 NETWD (ROOT-CAUSE §7 P3): the hook_toggle read printks a line into the kernel ring every time; it was re-read every 60 s.
# Now once per process and again only on a change (the loaded acceleration modules or the hook file appear/vanish; the writers
# clear the cache themselves) - a 6 h safety re-read. Lua twin: platform.acceleration (M.ACCELERATION_TTL).
# a12-71 OPA-2d (Opus review 22.11): the cached hnat_runtime is the input of the HARDWARE-ACCELERATOR-UNVERIFIED / PAIR-PREPARATION-REQUIRED
# safety checks, so a hook switched without a module change must not stay hidden for 6 h: the key also holds the text of the GL setting file
# /etc/config/mtkhnat (a changed hnat setting reads again at once) and the safety re-read is 15 min (was 6 h).
ACCELERATION_TTL=900;ACCELERATION_CACHE={};ACCELERATION_CONFIG='/etc/config/mtkhnat'  # per process: hnat runtime state read
# Switch transaction budget (seconds), sized from the dedicated MT3000
# (alpha57 native history, 28 Oct 2026, seconds from ARMED): successful
# switches reached rtp-dispatch at about +35 and WAIT-CLIENT at +47.5..+52.1;
# three failures were the old 50 s parent cap killing the worker mid-RTP
# (incident: dispatch +34.9, killed +56.7, only 21.8 s after dispatch).
# The stock rtp2.sh first flushes its mangle chains and deletes every
# gl_vpn_rules firewall section, then rebuilds them; a SIGKILL in between
# leaves a partial vendor state and a stale /tmp/run/rtp2.lock (its EXIT trap
# never runs). Budget: pre-RTP <=45 (measured ~35 before one redundant
# selection proof was removed), RTP <=RTP_TIMEOUT, post-RTP <=30 (vendor
# quiet wait 20 + diagnostic/attestation). The child refuses an RTP that cannot
# finish inside the transaction; the parent waits for the whole transaction.
TRANSACTION_SECONDS=120
RTP_TIMEOUT=45
POST_RTP_SECONDS=30
RTP_DISPATCH_RESERVE=RTP_TIMEOUT+POST_RTP_SECONDS
# Review F-30 (06.11.2026): every waiting stage after the vendor apply (wait_quiet, the transient-blocker wait of the
# verify step) is cut to what the journal's one monotonic deadline leaves after this reserve for the final diagnostic and
# attestation, so the child ends inside the parent's wait (deadline + WORKER_WAIT_GRACE) instead of being killed mid-verify.
POST_APPLY_RESERVE=10
WAIT_QUIET_SECONDS=20
WORKER_WAIT_GRACE=5
# a12-57 W1 (MT3000 plug F1A, 18.11.2026): the budgets above are sized for the two pair tunnels. With lane rules above the pair
# stock rtp2.sh runs gl_block_wan_access_exit + fw3 reload (~8 s) once per VPN tunnel and GL restarts the failed tunnel at the
# same time: rtp-returned came at ~31 s, the 20 s quiet wait ended VENDOR-WORKER-BUSY and every switch rolled back. With lane
# tunnels every post-dispatch stage grows (+LANE_TUNNEL_SECONDS per lane tunnel, at most LANE_TUNNEL_CAP of them); without lane
# tunnels the numbers are exactly the ones above. Lua: transaction.lane_budget.
LANE_TUNNEL_SECONDS=10
LANE_TUNNEL_CAP=3
LANE_VERIFY_MAX=60
LANE_EXTRA_MAX=2*LANE_TUNNEL_CAP*LANE_TUNNEL_SECONDS+2*LANE_TUNNEL_CAP*LANE_TUNNEL_SECONDS  # transaction deadline growth bound (rtp + quiet + verify)


def budget_of(backend):
    """lane_budget of a backend; a backend without lane view (a test double, an older twin) gets the plain pair numbers."""
    method=getattr(backend,'lane_budget',None)
    try:found=method() if method is not None else None
    except Exception:found=None  # noqa: BLE001 - no lane view: the plain pair numbers
    ok=isinstance(found,tuple) and len(found)==4 and all(type(v) in (int,float) for v in found)
    return found if ok else lane_budget(0)


def lane_budget(count):
    """(rtp timeout, quiet wait, verify wait, extra transaction seconds) for count lane tunnels; (45, 20, 20, 0) for none."""
    extra=LANE_TUNNEL_SECONDS*min(LANE_TUNNEL_CAP,max(0,count))
    if not extra:return RTP_TIMEOUT,WAIT_QUIET_SECONDS,VERIFY_VENDOR_WAIT,0
    verify=min(LANE_VERIFY_MAX,VERIFY_VENDOR_WAIT+2*extra)
    return RTP_TIMEOUT+extra,WAIT_QUIET_SECONDS+extra,verify,2*extra+(verify-VERIFY_VENDOR_WAIT)


def stage_budget(journal,want,reserve=POST_APPLY_RESERVE,now=None):
    """Seconds a waiting stage may take: `want`, cut to what the journal's monotonic deadline leaves after `reserve`."""
    deadline=journal.get('monotonic_deadline') if isinstance(journal,dict) else None
    if type(deadline) not in (int,float) or not math.isfinite(deadline):return want
    now=time.monotonic() if now is None else now
    return max(0,min(want,deadline-reserve-now))
RTP_TERM_GRACE=5
JOURNAL_ALARM=PERSIST/'native-journal-alarm.json'
RETURN_PAUSE=10
GUARD_RELEASE_SECONDS=90


def return_request_path():return RUNTIME/'native-return.json'
def return_result_path():return RUNTIME/'native-return-result.json'


def progress_read(path,kind):
    """Missing progress is initial state; corrupt progress never resets a budget.

    This is not the recovery journal. Refuse new work while still allowing the
    trusted journal's recovery, Stop, expiry and an explicit Return to proceed.
    """
    missing=object()
    try:record=read_json(path,missing)
    except (OSError,ValueError):raise Refused('NATIVE-PROGRESS-UNVERIFIED') from None
    if record is missing:return {}
    def stamp(value):
        try:return type(value) in (int,float) and math.isfinite(value) and value>=0
        except OverflowError:return False
    valid=isinstance(record,dict)
    if valid and kind=='attempts':
        trial=record.get('trial')
        valid=({'until','count','trial','time'}<=set(record)
            and type(record['count']) is int and 0<=record['count']<=3
            and stamp(record['until']) and stamp(record['time'])
            and (trial is None and record['count']==0 or isinstance(trial,str)
                 and re.fullmatch(r'[A-Za-z0-9_:.\-]{1,96}',trial) is not None))
    elif valid and kind=='return':
        valid=({'request','ok','code','time'}<=set(record)
            and stamp(record['request']) and record['request']>0 and stamp(record['time'])
            and type(record['ok']) is bool and isinstance(record['code'],str)
            and re.fullmatch(r'[A-Z][A-Z0-9_-]{0,95}',record['code']) is not None)
    else:valid=False
    if not valid:raise Refused('NATIVE-PROGRESS-UNVERIFIED')
    return record


def clear_native_options():
    """Close the test window in the own config; skipped when unrelated changes are pending."""
    try:
        pending=subprocess.run(['uci','-q','changes','homensai_vpn'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10)
        if pending.returncode or pending.stdout.strip():return False
        batch=b"set homensai_vpn.main.native_enabled='0'\nset homensai_vpn.main.native_until='0'\nset homensai_vpn.main.native_trial=''\ncommit homensai_vpn\n"
        return subprocess.run(['uci','-q','batch'],input=batch,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10).returncode==0
    except (OSError,subprocess.SubprocessError):return False


def stop_latch(trial,origin=None):
    """Terminal recovery stops every trial until a later explicit Start.

    a12-46: origin 'give-up' (give_up only, boot_resume.GIVE_UP_ORIGIN) marks give_up's own latch, which does not cancel the
    owner's resume marker while ROLLBACK-GIVEN-UP is published (boot_resume.give_up_resume). Never on a latch that already
    stopped that marker without the mark (an owner Stop, any other latch): that one keeps winning.

    Use the UI lock too: otherwise its atomic writer and the supervisor can
    truncate/rename the same .pending file concurrently.
    """
    from auto_control import control_lock, revision_locked
    with control_lock(RUNTIME):
        revision_error=None
        try:revision_locked(RUNTIME,rotate=True)
        except (OSError,ValueError) as error:revision_error=error
        try:old=read_json(PERSIST/'native-stop.json',{})
        except (OSError,ValueError):old={}
        previous=old.get('requested',0) if isinstance(old,dict) else 0
        now=time.time()
        if type(previous) in (int,float) and math.isfinite(previous):now=max(now,previous)
        # T1: no RTC on the router: the latch is newer than the owner's marker also with a wall clock behind it
        from boot_resume import marker_time
        started=marker_time(PERSIST)
        if math.isfinite(started):now=max(now,started)
        # F-155-5: and newer than a legacy Start request stamped just after a latch ahead of the clock (auto_control.start)
        from auto_control import stop_floor
        try:request=read_json(RUNTIME/'auto-control.json',{})
        except (OSError,ValueError):request={}
        now=max(now,stop_floor(request))
        record={'requested':now,'trial':trial,'all_trials':True}
        if revision_error is not None:record['control_revision_failed']=True
        if origin=='give-up':
            previous=old.get('requested') if isinstance(old,dict) else None
            stopped_marker=(type(previous) in (int,float) and math.isfinite(previous) and previous>=started
                            and old.get('origin')!='give-up')
            if not stopped_marker:record['origin']='give-up'
        atomic_json(PERSIST/'native-stop.json',record)
        if revision_error is not None:raise revision_error


def abandon(backend,journal,code):
    """The router policy was changed by someone else: stop, release our traffic guard, never hold the LAN."""
    try:backend.unguard()
    except (Refused,OSError,subprocess.SubprocessError):
        # Preserve recovery work across restart; never publish released/STOPPED
        # when removal of our guard has not been confirmed.
        journal.update(phase='RELEASE-PENDING',reason=code,abandoned=True)
        journal_write(journal)
        stop_latch(journal.get('trial_nonce'))
        clear_native_options()
        publish({'state':'BLOCKED','reason':'GUARD-RELEASE-UNCONFIRMED',
                 'blockers':['GUARD-RELEASE-UNCONFIRMED'],'guard':'unverified',
                 'original_restored':False,'source':journal.get('source'),'target':journal.get('target')})
        raise Refused('GUARD-RELEASE-UNCONFIRMED') from None
    journal.update(phase='ROLLED-BACK',reason=code,abandoned=True,finished=time.time())
    # a12-41 (Nano round 9, P2 abandon-latch-order): the Stop latch first - a cut between the two writes then leaves a latch with a
    # non-terminal journal (abandon runs again, Auto stays off), never a terminal journal without the latch (a resume). Lua: rollback.abandon
    try:stop_latch(journal.get('trial_nonce'))
    except (OSError,ValueError):pass
    try:journal_write(journal)
    except (OSError,ValueError):pass
    clear_native_options()
    try:publish({'state':'STOPPED','reason':code,'original_restored':False,'source':journal.get('source'),'target':journal.get('target'),'trial':journal.get('trial',False)})
    except Refused:pass


def settle_return(value,reason='PRIMARY-STABLY-RECOVERED',at=None):
    """a12-65 B1 (private/fix-a1265/B-DIAG.ru.md B1b): a CONFIRMED return to the primary (pair_return) closes the journal: ROLLED-BACK
    with restored_order = the return's order (the primary's), never COMMITTED. A COMMITTED journal whose destination is the primary was
    read after a power cut as a held reserve (RESTART-INTERRUPTED-RESERVE-HOLD), the fast boot did not start the pair tunnels and the
    boot cleanup waited for the reserve without end. Lua: transaction.settle_return"""
    value['phase']='ROLLED-BACK';value['reason']=reason or 'PRIMARY-STABLY-RECOVERED'
    value['restored_order']=list(value['after'])
    if at is not None:value['finished']=at
    elif value.get('confirmed') is not None:value['finished']=value['confirmed']
    return value


def note_phase(value,phase):
    rows=value.get('phase_evidence',[])
    rows=rows if isinstance(rows,list) else []
    rows=[r for r in rows[-31:] if isinstance(r,dict) and set(r)=={'phase','time'} and isinstance(r['phase'],str) and re.fullmatch(r'[A-Z0-9_-]{1,96}',r['phase']) and type(r['time']) in (int,float) and math.isfinite(r['time'])]
    if not rows or rows[-1]['phase']!=phase:rows.append({'phase':phase,'time':time.time()})
    value['phase_evidence']=rows


APPLY_STAGES={'reorder','apply','rtp-dispatch','rtp-returned','verify-diagnostic','verify-kernel','done'}


def apply_progress(tx,stage):
    if not isinstance(tx,str) or not re.fullmatch('[a-f0-9]{32}',tx) or stage not in APPLY_STAGES:return
    try:atomic_json(RUNTIME/'native-apply-progress.json',{'tx':tx,'stage':stage,'time':time.time()})
    except (OSError,ValueError):pass  # Diagnostics cannot prevent a guarded write or recovery.


def record_attempt_failure(tx,stage,error,started):
    """Safe parent-side diagnostics: no command, argv, stderr or exception text."""
    code=str(error) if isinstance(error,Refused) and re.fullmatch('[A-Z0-9_-]{1,96}',str(error)) else 'NATIVE-SYSTEM-001'
    name=type(error).__name__;frames=[];cursor=error.__traceback__
    while cursor:
        file=Path(cursor.tb_frame.f_code.co_filename).name
        frames.append({'file':file if re.fullmatch('[A-Za-z0-9_.-]{1,96}',file) else 'unknown','line':cursor.tb_lineno})
        cursor=cursor.tb_next
    elapsed=time.monotonic()-started
    result={'tx':tx,'stage':stage,'code':code,'error_type':name if re.fullmatch('[A-Za-z0-9_]{1,64}',name) else 'Exception',
            'time':time.time(),'elapsed_ms':round(max(0,elapsed)*1000,1) if math.isfinite(elapsed) else None,'error_at':frames[-5:]}
    try:
        progress=read_json(RUNTIME/'native-apply-progress.json',{})
        if (isinstance(progress,dict) and progress.get('tx')==tx and progress.get('stage') in APPLY_STAGES
                and type(progress.get('time')) in (int,float) and math.isfinite(progress['time']) and 0<=progress['time']<=result['time']+5):
            result.update(worker_stage=progress['stage'],worker_stage_time=progress['time'])
    except (OSError,ValueError,TypeError):pass
    try:atomic_json(RUNTIME/'native-attempt-result.json',result)
    except (OSError,ValueError):pass
    return result


def journal_write(value):
    validate_journal(value)  # Never replace the last readable journal with our own invalid state.
    if isinstance(value.get('phase'),str):takeover_journal.phase(value['phase'])  # a12-41: gated, observation only
    if isinstance(value.get('phase'),str) and re.fullmatch(r'[A-Z0-9_-]{1,96}',value['phase']):note_phase(value,value['phase'])
    atomic_json(JOURNAL,{'schema':1,'data':value,'sha256':digest(value)})
    try:(RUNTIME/RAM_JOURNAL).unlink()  # OP-M2: the flash has the newest journal, a RAM copy is stale
    except OSError:pass


# a12-71 OP-M2 (Opus review 22.11; Lua: transaction.journal_read / journal_ram_keep): the journal of a proven hold fallback that the flash
# refuses (full, read-only) is kept in RAM (RAM_JOURNAL beside the runtime files, the code PAIR-STATE-FLASH-UNWRITABLE, as the session
# record: pair_auto.save) instead of undoing the proven move. journal_read prefers it for the SAME transaction while the flash still holds
# the HELD-ON-RESERVE record it ends; every successful journal_write removes it; journal_read tries to put it on the flash at most every
# RAM_FLUSH_EVERY s. A reboot loses it (the flash record is read again and ended the same way).
RAM_JOURNAL='native-transaction.ram.json'
RAM_STORAGE_CODE='PAIR-STATE-FLASH-UNWRITABLE'
RAM_FLUSH_EVERY=30
_ram_flush={'last':None}


def storage_error(error):
    import errno
    return isinstance(error,OSError) and error.errno in (errno.ENOSPC,errno.EROFS,errno.EIO,errno.EDQUOT)


def journal_ram_keep(value):
    """The proven journal copy into RAM when its flash write failed with a storage error. -> True when kept (never raises)."""
    try:
        copy=json.loads(json.dumps(value))
        validate_journal(copy)
        atomic_json(RUNTIME/RAM_JOURNAL,{'schema':1,'data':copy,'sha256':digest(copy)})
        return True
    except Exception:return False  # noqa: BLE001


def _journal_ram_overlay(flash):
    if not (isinstance(flash,dict) and flash.get('phase')=='HELD-ON-RESERVE'):return flash
    try:
        envelope=read_json(RUNTIME/RAM_JOURNAL,None)
        ram=envelope.get('data') if isinstance(envelope,dict) else None
        if (type(envelope.get('schema')) is not int or envelope['schema']!=1 or not isinstance(ram,dict) or envelope.get('sha256')!=digest(ram)):return flash
        ram=validate_journal(ram)
    except Exception:return flash  # noqa: BLE001
    if not (ram.get('tx')==flash.get('tx') and ram.get('phase') in ('HELD-ON-RESERVE','ROLLED-BACK') and ram.get('hash')==flash.get('hash')):return flash
    now=time.monotonic();last=_ram_flush['last']
    if last is None or last>now or now-last>=RAM_FLUSH_EVERY:
        _ram_flush['last']=now
        copy=json.loads(json.dumps(ram))
        try:journal_write(copy);return copy  # the flash took it: the RAM copy is gone (journal_write)
        except Exception:pass  # noqa: BLE001
    return ram


def journal_read():
    return _journal_ram_overlay(_journal_read_flash())


def _journal_read_flash():
    # A truncated or non-JSON journal is an integrity failure with a code, never an uncaught error.
    missing=object()
    try:
        if JOURNAL.is_symlink() or JOURNAL.exists() and (not JOURNAL.is_file() or JOURNAL.stat().st_size>1024*1024):
            raise Refused('JOURNAL-INTEGRITY-FAILED')
        envelope=read_json(JOURNAL,missing)
    except (ValueError,UnicodeDecodeError,OSError):raise Refused('JOURNAL-INTEGRITY-FAILED') from None
    if envelope is missing:return {}
    if not isinstance(envelope,dict):raise Refused('JOURNAL-INTEGRITY-FAILED')
    value=envelope.get('data')
    if type(envelope.get('schema')) is not int or envelope['schema']!=1 or not isinstance(value,dict) or envelope.get('sha256')!=digest(value):
        raise Refused('JOURNAL-INTEGRITY-FAILED')
    return validate_journal(value)


def validate_journal(value):
    """Pure structural validation shared by the reader and every durable writer."""
    if not isinstance(value,dict):raise Refused('JOURNAL-INTEGRITY-FAILED')
    before=value.get('before',[]);after=value.get('after',[])
    if (not isinstance(before,list) or not isinstance(after,list) or not 2<=len(before)<=400
            or len(before)!=len(after)):
        raise Refused('JOURNAL-ORDER-INVALID')
    if any(not isinstance(s,str) or not SAFE.fullmatch(s) for s in before+after):raise Refused('JOURNAL-SECTION-INVALID')
    if len(before)!=len(set(before)) or len(after)!=len(set(after)) or set(before)!=set(after):
        raise Refused('JOURNAL-ORDER-INVALID')
    if value.get('phase') not in ('ARMED','APPLYING','WAIT-CLIENT','COMMITTED','HELD-ON-RESERVE','RESTORING','ROLLED-BACK','RELEASE-PENDING'):
        raise Refused('JOURNAL-PHASE-INVALID')
    from native_proof import matches
    if not matches(value,value):raise Refused('JOURNAL-INTEGRITY-FAILED')
    from process_policy import validate
    try:validate(value.get('process_bindings'))
    except ValueError:raise Refused('JOURNAL-INTEGRITY-FAILED') from None
    if not isinstance(value.get('hash'),str) or not re.fullmatch(r'[a-f0-9]{64}',value['hash']):
        raise Refused('JOURNAL-INTEGRITY-FAILED')
    if 'vendor_identity' in value and (not isinstance(value['vendor_identity'],str) or not re.fullmatch(r'[a-f0-9]{64}',value['vendor_identity'])):
        raise Refused('JOURNAL-INTEGRITY-FAILED')
    if 'control_revision' in value and (not isinstance(value['control_revision'],str) or not re.fullmatch(r'[a-f0-9]{32}',value['control_revision'])):
        raise Refused('JOURNAL-INTEGRITY-FAILED')
    if 'vendor_profiles' in value:
        from failure_diagnosis import profile_identity
        proofs=value['vendor_profiles']
        if (not isinstance(proofs,dict) or set(proofs)!={'source','target'}
                or any(not isinstance(proofs[role],dict) or profile_identity(proofs[role])!=proofs[role]
                       or proofs[role].get('id')!=value.get(role) for role in ('source','target'))):
            raise Refused('JOURNAL-INTEGRITY-FAILED')
    for name in ('started','deadline','monotonic_deadline','lease_monotonic_until','confirmed','kernel_confirmed','finished'):
        if name=='monotonic_deadline' and value.get(name) is None:continue  # legacy bounded journals
        if name in value and (type(value[name]) not in (int,float) or not math.isfinite(value[name]) or value[name]<0):
            raise Refused('JOURNAL-INTEGRITY-FAILED')
    if 'pid' in value and value['pid'] is not None and (type(value['pid']) is not int or value['pid']<=1):
        raise Refused('JOURNAL-INTEGRITY-FAILED')
    if 'rollback_failures' in value and (type(value['rollback_failures']) is not int or not 0<=value['rollback_failures']<=ROLLBACK_FAILURE_LIMIT):
        raise Refused('JOURNAL-INTEGRITY-FAILED')
    if 'rollback_package' in value and (not isinstance(value['rollback_package'],str) or not re.fullmatch(r'[0-9A-Za-z.+~-]{1,64}',value['rollback_package'])):
        raise Refused('JOURNAL-INTEGRITY-FAILED')
    if 'trial' in value and type(value['trial']) is not bool:raise Refused('JOURNAL-INTEGRITY-FAILED')
    if 'manual_request_id' in value and (not isinstance(value['manual_request_id'],str) or not re.fullmatch(r'[a-f0-9]{32}',value['manual_request_id'])):raise Refused('JOURNAL-INTEGRITY-FAILED')
    if 'pair_transition' in value:
        from pair_policy import metadata
        try:metadata(value)
        except (ValueError,TypeError,KeyError):raise Refused('JOURNAL-INTEGRITY-FAILED') from None
    if 'kernel_before_fingerprint' in value and (not isinstance(value['kernel_before_fingerprint'],str) or not re.fullmatch('[a-f0-9]{64}',value['kernel_before_fingerprint'])):raise Refused('JOURNAL-INTEGRITY-FAILED')
    if 'restore_kernel_fingerprint' in value and (not isinstance(value['restore_kernel_fingerprint'],str)
            or not re.fullmatch('[a-f0-9]{64}',value['restore_kernel_fingerprint'])
            or value.get('pair_transition') is None or 'restore_before_order' not in value or 'restore_target_order' not in value):
        raise Refused('JOURNAL-INTEGRITY-FAILED')
    for key in ('forward_policy_touched','rtp_dispatched','kernel_before_verified','restore_before_verified'):
        if key in value and type(value[key]) is not bool:raise Refused('JOURNAL-INTEGRITY-FAILED')
    if 'restore_before_order' in value:
        order=value['restore_before_order']
        if not isinstance(order,list) or len(order)!=len(before) or any(not isinstance(x,str) for x in order) or set(order)!=set(before):raise Refused('JOURNAL-INTEGRITY-FAILED')
    if any(key in value for key in ('restore_order_step','restore_proof_source','restore_order_origin')):
        from rollback_recovery import validate_step
        try:validate_step(value)
        except (ValueError,TypeError,KeyError):raise Refused('JOURNAL-INTEGRITY-FAILED') from None
    if 'activation_reapply' in value and (value['activation_reapply'] is not True or value.get('pair_transition') is None
            or value.get('manual_request_id') is not None or before!=after):raise Refused('JOURNAL-INTEGRITY-FAILED')
    if value['phase'] not in ('ROLLED-BACK','RELEASE-PENDING'):
        for name in ('tx','source','target','trial_nonce'):
            if not isinstance(value.get(name),str) or not re.fullmatch(r'[A-Za-z0-9_:.\-]{1,96}',value[name]):
                raise Refused('JOURNAL-INTEGRITY-FAILED')
        if value['source']==value['target'] or any(name not in value for name in ('started','deadline')):
            raise Refused('JOURNAL-INTEGRITY-FAILED')
        if value['deadline']<value['started']:raise Refused('JOURNAL-INTEGRITY-FAILED')
    return value


def deadline(value):
    if value is None or value=='':return 0
    if type(value) not in (int,float,str):raise Refused('BOUNDED-DEADLINE-REQUIRED')
    try:result=float(value)
    except (ValueError,OverflowError):
        if not isinstance(value,str):raise Refused('BOUNDED-DEADLINE-REQUIRED') from None
        try:
            normal=value.replace('Z','+00:00')
            # F-42: one grammar on Python 3.9 and 3.11 and in lua/transaction.lua deadline(): the offsets +HHMM and
            # +HH are written as +HH:MM before fromisoformat (3.11 accepts the short forms itself, 3.9 does not).
            normal=re.sub(r'([+-]\d{2})(\d{2})$',r'\1:\2',normal);normal=re.sub(r'([+-]\d{2})$',r'\1:00',normal)
            normal=re.sub(r'(\.\d{6})\d+(?=[+-]\d{2}:\d{2}$)',r'\1',normal)
            parsed=datetime.fromisoformat(normal)
            if parsed.tzinfo is None:raise Refused('DEADLINE-TIMEZONE-REQUIRED')
            result=parsed.timestamp()
        except (ValueError,OverflowError,OSError):raise Refused('BOUNDED-DEADLINE-REQUIRED') from None
    if not math.isfinite(result) or result<0:raise Refused('BOUNDED-DEADLINE-REQUIRED')
    return result


def fresh_hook_state(lines,after):
    """Some vendor debugfs reads print status to the kernel ring, returning no bytes."""
    for line in reversed(lines.splitlines()):
        match=re.match(r'^\[\s*(\d+(?:\.\d+)?)\]\s*(.*)$',line)
        if not match or float(match[1])<after:continue
        message=match[2].lower()
        if 'going to' in message:continue  # An action request is not proof of resulting state.
        actual=re.fullmatch(r'value=([01]), hook is (disabled|enabled) now!',message)
        if actual and actual[2]==('disabled' if actual[1]=='0' else 'enabled'):
            return actual[2]
        match=re.fullmatch(r'(?:hnat[ _]*)?hook(?:_toggle)?\s*(?:(?:is|state|status|currently|:|=)\s*)*(enabled|disabled)[ !.]*',message)
        if match:return match[1]
    return 'unknown'


def appended_hook_state(before,after):
    if not before:return 'unknown'
    marker=before.splitlines()[-1]
    lines=after.splitlines()
    if lines.count(marker)!=1:return 'unknown'
    return fresh_hook_state('\n'.join(lines[lines.index(marker)+1:]),0)


def semantic_section(section,process_bindings=None):
    anonymous=section.get('.anonymous') in (True,'1')
    from process_policy import recognizes
    derived=recognizes(section,process_bindings)
    from stock_derived import no_override_options
    options=no_override_options(section,process_bindings)
    return {k:v for k,v in section.items() if k not in ('.index','name') and not (anonymous and k=='.name')
            and not (derived and k in ('via','mark')) and not (options and k=='options_in_used')}


def section_id(section,process_bindings=None):
    return 'a_'+digest(semantic_section(section,process_bindings))[:60] if section.get('.anonymous') in (True,'1') else section['.name']


def policy_order(sections,process_bindings=None):
    values=[section_id(s,process_bindings) for s in sections]
    if len(values)!=len(set(values)):raise Refused('POLICY-DUPLICATE-IDENTITY')
    return values


def policy_hash(sections,process_bindings=None):
    policy_order(sections,process_bindings)
    from process_policy import validate
    bindings=validate(process_bindings)
    value=sorted([semantic_section(s,bindings) for s in sections],key=digest)
    return digest(value if bindings is None else {'sections':value,'process_bindings':bindings})


def flow_offload_blocker(data):
    """FLOW-OFFLOAD-ENABLED while firewall flow offloading (software or hardware) is on: choose() refuses it, and the pair
    Start refuses it before accepting (R25, fault matrix 08.11.2026: auto_prepare cannot repair it without a restart, so an
    accepted Start was withdrawn at the next pass). Lua: control_request.flow_offload_blocker / identity.choose."""
    for s in data.get('firewall_defaults',[]):
        if any(s.get(k,'0') not in ('0',None) for k in ('flow_offloading','flow_offloading_hw')):
            return 'FLOW-OFFLOAD-ENABLED'
    return None


def choose(data,profiles):
    """Fail closed on policy layouts outside the explicitly supported small subset."""
    sections=data['sections']; settings=data['settings']
    from native_proof import requested
    try:proof_scope=requested(settings)
    except ValueError as error:raise Refused(str(error)) from None
    defaults=[s for s in sections if s.get('.type')=='default']
    global_policy=[s for s in sections if s.get('.name')=='global']
    if len(defaults)!=1 or defaults[0].get('enabled')!='0':raise Refused('DIRECT-WAN-FALLBACK')
    if len(global_policy)!=1 or global_policy[0].get('enabled')!='1':raise Refused('VPN-POLICY-DISABLED')
    if data.get('ipv6')!='0':raise Refused('IPV6-NOT-EXPLICITLY-DISABLED')
    flow=flow_offload_blocker(data)
    if flow:raise Refused(flow)
    generic=[];special=[]
    for index,s in enumerate(sections):
        if s.get('.type')!='rule' or s.get('enabled')!='1':continue
        if s.get('killswitch')!='1':raise Refused('KILLSWITCH-NOT-ENABLED')
        # Empty selectors only. A malformed/unknown selector is never treated as catch-all.
        constrained=any(s.get(k) not in (None,'',[]) for k in ('from_type','from','to_type','to','to_manual','to_list_external'))
        (special if constrained else generic).append((index,s))
    if not 2<=len(generic)<=16:raise Refused('TWO-TO-SIXTEEN-GENERIC-RULES-REQUIRED')
    if [index for index,_ in generic]!=list(range(generic[0][0],generic[-1][0]+1)):raise Refused('GENERIC-RULES-NOT-ADJACENT')
    if len({row.get('via') for _,row in generic})!=len(generic):raise Refused('GENERIC-DUPLICATE-INTERFACE')
    if any(i>generic[0][0] for i,_ in special):raise Refused('SPECIAL-RULES-MUST-PRECEDE-GENERIC')
    from failure_diagnosis import tunnel_identity,TUNNEL
    pmap={p['id']:p for p in profiles}
    if len(pmap)!=len(profiles):raise Refused('VENDOR-IDENTITY-UNKNOWN')
    selected=[]
    for role in ('source','target'):
        anchor=settings.get('plan_'+role+'_tunnel')
        if anchor in (None,''):profile=pmap.get(settings.get('plan_'+role))
        else:
            if not isinstance(anchor,str) or not TUNNEL.fullmatch(anchor):raise Refused('VENDOR-IDENTITY-UNKNOWN')
            matches=[p for p in profiles if tunnel_identity(p)==anchor]
            if len(matches)!=1:raise Refused('VENDOR-IDENTITY-UNKNOWN')
            profile=matches[0]
        selected.append(profile)
    source,target=selected
    if not source or not target or source['id']==target['id']:raise Refused('SOURCE-RESERVE-NOT-CONFIGURED')
    if not source.get('interface') or not target.get('interface'):raise Refused('PROFILE-INACTIVE')
    source_tunnel=tunnel_identity(source);target_tunnel=tunnel_identity(target)
    if not source_tunnel or not target_tunnel:raise Refused('VENDOR-IDENTITY-UNKNOWN')
    if source_tunnel==target_tunnel:raise Refused('VENDOR-SAME-TUNNEL')
    byvia={s.get('via'):(i,s) for i,s in generic}
    if source['interface'] not in byvia or target['interface'] not in byvia:raise Refused('PROFILES-NOT-GENERIC-RULES')
    if source['interface']==target['interface']:raise Refused('SAME-INTERFACE')
    direction=settings.get('native_order_direction')
    if direction not in ('first','last'):raise Refused('POLICY-ORDER-DIRECTION-UNVERIFIED')
    from process_policy import selected_bindings
    try:process_bindings=selected_bindings(sections,(source['interface'],target['interface']))
    except ValueError as error:raise Refused(str(error)) from None
    from failure_diagnosis import profile_identity
    identities={role:profile_identity(row) for role,row in (('source',source),('target',target))}
    return {'source':source,'target':target,'source_rule':section_id(byvia[source['interface']][1],process_bindings),
            'target_rule':section_id(byvia[target['interface']][1],process_bindings),
            'order':policy_order(sections,process_bindings),'hash':policy_hash(sections,process_bindings),'direction':direction,
            'generic_rules':[section_id(row,process_bindings) for _,row in generic],
            'process_bindings':process_bindings,
            'proof_scope':proof_scope,
            'vendor_identity':digest(identities) if all(identities.values()) else None}


def trace(profile):
    result=probe(profile)
    if result.get('code') or not result.get('dns_ok') or result.get('https_success',0)<2:
        raise Refused('TARGET-HTTPS-DNS-FAILED')
    import probe_trust
    raw=bound_socket(result['device'],result['mark'])
    started=time.monotonic();wall_started=time.time();user_agent=probe_trust.agent()
    end=started+HTTP_SECONDS
    try:
        raw.settimeout(remaining(end))
        raw.connect(('1.1.1.1',443))
        raw.settimeout(remaining(end))
        # pinned roots of one.one.one.one and a per-request nonce echoed as uag= (probe_trust.py)
        with probe_trust.context('one.one.one.one').wrap_socket(raw,server_hostname='one.one.one.one') as sock:
            sock.settimeout(remaining(end))
            sock.sendall(('GET /cdn-cgi/trace HTTP/1.1\r\nHost: one.one.one.one\r\nUser-Agent: %s\r\nConnection: close\r\n\r\n'%user_agent).encode('ascii'))
            # A cut, garbled or non-IPv4 reply is a coded refusal, never an uncaught error that ends the supervisor.
            try:
                response=http.client.HTTPResponse(DeadlineSocket(sock,end));response.begin();body=response.read(32769)
                remaining(end)
                if response.status!=200 or len(body)>32768:raise Refused('EXIT-TRACE-FAILED')
                if probe_trust.fresh(body,user_agent,wall_started,time.time(),time.monotonic()-started):raise Refused('EXIT-TRACE-FAILED')
                rows=dict(line.split('=',1) for line in body.decode('ascii').splitlines() if '=' in line)
                value=str(ipaddress.IPv4Address(rows['ip'].strip()))
            except (http.client.HTTPException,KeyError,ValueError):raise Refused('EXIT-TRACE-FAILED') from None
            if not ipaddress.ip_address(value).is_global:raise Refused('EXIT-IP-NOT-GLOBAL')
            return value
    finally:raw.close()


def slot_contract_verified():
    """The offline slot formula is valid only for these exact stock programs."""
    try:
        pins=json.loads(Path(__file__).with_name('native-audit-hashes.json').read_text())
        return all(hashlib.sha256(Path(name).read_bytes()).hexdigest()==pins[name]
                   for name in ('/usr/bin/rtp2.sh','/usr/bin/setup_instance'))
    except (OSError,ValueError,KeyError):return False


FAST_SWITCH_CONFIG=Path('/etc/config/homensai_vpn')
VERIFY_VENDOR_WAIT=20
VERIFY_POLL=0.5  # C-2 (a12-16): s between the verify diagnostics while only the vendor worker is busy (was 2; same budget)
VERIFY_TRANSIENT={'VENDOR-WORKER-BUSY','VENDOR-SETTLING','VENDOR-WORKER-QUIET-UNVERIFIED'}


LUA_CORE=Path('/usr/lib/homensai-vpn/lua/instant_switch.lua')
LUA_REQUEST=RUNTIME/'instant-request.json'


def lua_core_enabled():
    """2.0.0-lua-alpha1: the write stage of the instant manual switch runs in Lua when the owner set
    `option lua_core '1'` and the Lua core is installed. Off by default; the Python path is unchanged."""
    try:text=FAST_SWITCH_CONFIG.read_text(encoding='utf8')
    except (OSError,UnicodeError):return False
    import uci_text  # a12-13 CR-07: '1', "1" or a bare 1 in the main section
    return uci_text.on(text,'lua_core') and LUA_CORE.is_file()


def instant_tunnels(backend,after):
    """(names, the pair's two tunnel ids in `after` order, the lane tunnel ids sorted or None) of the instant manual switch. a12-70
    (the internal design notes; stand 22.11 06:05: 3 lane rules above the pair -> 5 tunnels -> FAST-RULES, every manual switch
    refused): with lane rules above the pair (Linux._lane_tunnels, the set the Auto no-wait switch skips) the lane tunnels are named apart and
    instant_switch.lua plans the pair-only write of the lane layout (kernel.prepare_lanes); anything but two pair tunnels: FAST-RULES.
    Read-only. Lua: backend.instant_request."""
    sections=backend.policy()['sections']
    names={};tunnels={}
    for s in sections:
        identity=section_id(s,backend.process_bindings);names[identity]=s['.name']
        if s.get('.type')=='rule' and s.get('enabled','1')!='0' and s.get('tunnel_id'):tunnels[identity]=str(s['tunnel_id'])
    found=[tunnels[identity] for identity in after if identity in tunnels]
    lanes=None
    if len(found)!=2:
        method=getattr(backend,'_lane_tunnels',None)
        try:skip=method() if callable(method) else frozenset()
        except Exception:skip=frozenset()  # noqa: BLE001 - no lane view: the two-tunnel rule decides (FAST-RULES)
        if skip:lanes=sorted(skip)
    order=[tunnel for tunnel in found if not (lanes and tunnel in lanes)]
    if len(order)!=2:raise Refused('FAST-RULES')
    return names,order,lanes


def lua_instant_switch(backend,selection,journal,pair_destination,after,tunnels=None):
    """Run lua/instant_switch.lua for the reorder/apply/verify/journal stage. Returns the result dict;
    raises Refused with the Lua code. `rollback_required` in a Refused result means a write happened.
    tunnels: instant_tunnels(backend,after) already read by the caller (a12-70), else read here."""
    names,order,lanes=tunnels if tunnels is not None else instant_tunnels(backend,after)
    request={'direction':'primary' if pair_destination=='source' else 'reserve','control_revision':journal['control_revision'],
             'journal':journal,'names':names,'tunnel_order':order}
    if lanes:request['lane_tunnels']=list(lanes)
    atomic_json(LUA_REQUEST,request)
    try:
        process=subprocess.run(['/usr/bin/lua',str(LUA_CORE),request['direction'],str(LUA_REQUEST)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=30)
    except (OSError,subprocess.SubprocessError):raise Refused('LUA-CORE-UNAVAILABLE') from None
    finally:
        try:LUA_REQUEST.unlink()
        except OSError:pass
    try:result=json.loads(process.stdout.decode('utf8','replace').strip().splitlines()[-1])
    except (ValueError,IndexError):raise Refused('LUA-CORE-UNAVAILABLE') from None
    if not isinstance(result,dict):raise Refused('LUA-CORE-UNAVAILABLE')
    if isinstance(result.get('dns_mark'),dict):
        import dns_mark
        dns_mark.LAST=result['dns_mark']  # the Lua switch's LAN DNS follow, published by this supervisor
    if process.returncode==0 and result.get('ok') is True:return result
    code=result.get('code') if isinstance(result.get('code'),str) and re.fullmatch(r'[A-Z0-9_-]{1,96}',result['code']) else 'LUA-CORE-UNAVAILABLE'
    error=Refused(code);error.lua_result=result;raise error


def lua_rollback_required(error,saved,tx):
    """After a failed Lua write stage (review F-20, 06.11.2026): does this transaction need the guarded rollback?

    A parsed Lua answer decides by its rollback_required. A lost answer (timeout, killed helper, unparseable output:
    no lua_result on the error) after the dispatch is an uncertain operation: when the durable journal of this very
    transaction is still APPLYING, the helper got past its fenced journal write and may have changed UCI or the
    kernel, so the journal stays APPLYING and the guarded recovery runs. Only a missing or settled journal of this
    transaction is positive evidence that nothing was written.
    """
    result=getattr(error,'lua_result',None)
    if isinstance(result,dict):return bool(result.get('rollback_required'))
    return isinstance(saved,dict) and saved.get('tx')==tx and saved.get('phase')=='APPLYING'


def drops_view(fn):
    """Own writes drop the idle views (native_platform.forget_view) before and after the call (Lua: backend.invalidate
    in run_write/await_writer): an idle diagnostic never answers from a view read before an own write."""
    import functools
    @functools.wraps(fn)
    def wrapper(*args,**kwargs):
        from native_platform import forget_view
        forget_view()
        try:return fn(*args,**kwargs)
        finally:forget_view()
    return wrapper


def route_reads(mode):
    """(tables, computed): the route and rule tables of route_binding as the idle view (native_platform.view; Lua
    backend route_reads). mode 'idle' may reuse it; 'fresh' reads now and refreshes it."""
    from native_platform import view
    import agent
    return view('routes',mode,agent.route_reads)


def fast_switch_enabled():
    """On the installed router unless the owner set `option fast_switch '0'` (then every switch uses the vendor
    rebuild). Read from the config file itself: no process, and never on a host without the package config."""
    try:text=FAST_SWITCH_CONFIG.read_text(encoding='utf8')
    except (OSError,UnicodeError):return False
    import uci_text  # a12-13 CR-07: '0', "0" or a bare 0 (any uci false word) in the main section turns it off
    return not uci_text.off(text,'fast_switch')


def acceleration_key():
    """a12-70 NETWD: what invalidates the hook_toggle cache, read without a printk (Lua twin: platform.acceleration_key)"""
    try:config=Path(ACCELERATION_CONFIG).read_text(encoding='utf-8',errors='replace')[:4096]
    except OSError:config=''
    return ','.join(m for m in ('mtkhnat','mtk_hnat','shortcut_fe','fast_classifier') if Path('/sys/module',m).exists())+        '|'+('1' if Path('/sys/kernel/debug/hnat/hook_toggle').exists() else '0')+'|'+config


class Linux:
    leave_source=False  # a12-57 W1c: set by assert_selection / the verify step while a switch away from the source runs under lane tunnels
    def __init__(self):self.process_bindings=None
    def use_process_bindings(self,bindings):
        from process_policy import validate
        try:self.process_bindings=validate(bindings)
        except ValueError:raise Refused('POLICY-IDENTITY-CHANGED') from None
    def policy(self):return json.loads(command(['/usr/bin/lua',HELPER]))
    def candidates(self):
        data=self.policy();profiles={p.get('interface'):p for p in inventory()['profiles'] if p.get('interface')}
        values=[]
        for index,s in enumerate(data['sections']):
            constrained=any(s.get(k) not in (None,'',[]) for k in ('from_type','from','to_type','to','to_manual','to_list_external'))
            profile=profiles.get(s.get('via'))
            if s.get('.type')=='rule' and s.get('enabled')=='1' and s.get('killswitch')=='1' and not constrained and profile:
                values.append({'id':profile['id'],'order':index,'protocol':profile.get('protocol')})
        return values
    def acceleration(self):
        # The hook_toggle read printks ("hook is disabled now!") and costs two
        # dmesg runs; every switch used to repeat it 5-10 times. The vendor
        # hnat_enable setting itself is still read live by diagnostic().
        key=acceleration_key()  # a12-70 NETWD: no printk; a change of modules or of the hook file reads again
        cached=ACCELERATION_CACHE.get('value')
        if cached is not None and ACCELERATION_CACHE.get('key',key)==key and 0<=time.monotonic()-ACCELERATION_CACHE['time']<ACCELERATION_TTL:
            return copy.deepcopy(cached)
        value=self._acceleration()
        ACCELERATION_CACHE.update(value=copy.deepcopy(value),time=time.monotonic(),key=key)
        return value
    def _acceleration(self):
        loaded=[m for m in ('mtkhnat','mtk_hnat','shortcut_fe','fast_classifier') if Path('/sys/module',m).exists()]
        try:kernel_before=command(['dmesg']).decode(errors='replace')
        except (OSError,ValueError,subprocess.SubprocessError):kernel_before=None
        try:
            with Path('/sys/kernel/debug/hnat/hook_toggle').open() as stream:runtime=stream.read(257).strip()
        except OSError:runtime='unknown'
        hook_log=[]
        if runtime=='':
            try:
                kernel=command(['dmesg']).decode(errors='replace')
                # printk and Python monotonic clocks differ on this vendor kernel.
                # Accept only text appended by this read, never an older ring entry.
                runtime=appended_hook_state(kernel_before,kernel)
                hook_log=[line[-200:] for line in kernel.splitlines() if 'hook' in line.lower() and ('hnat' in line.lower() or 'toggle' in line.lower())][-3:]
            except (OSError,ValueError,subprocess.SubprocessError):pass
        return {'loaded':loaded,'hnat_runtime':runtime if runtime in ('enabled','disabled') else 'unknown',
                'hnat_state_text':runtime[:256],
                'hook_log':hook_log,
                'debugfs_mounted':Path('/sys/kernel/debug').is_mount(),'hook_exists':Path('/sys/kernel/debug/hnat/hook_toggle').exists()}
    def diagnostic_idle(self):
        """The idle pass and the page (never followed by a write without a fresh diagnostic()). Lua: backend.diagnostic_idle."""
        return self.diagnostic('idle')
    def view_reused(self):
        """The last diagnostic answered a part (route view or /proc walk) from the idle view (pair_auto.tick)."""
        return getattr(self,'_view_reused',False)
    def diagnostic(self,view_mode='fresh'):
        """view_mode 'fresh' (every caller that may write next): live route/rule tables and a full /proc walk. mode 'idle'
        (owner decision 08.11.2026, TODO-PERF 4.2/4.3): both may come from the idle view (native_platform.view); a cached
        route view may only confirm a binding - any negative finding is read again before it becomes a blocker."""
        from native_platform import view_hit_count
        view_mode='idle' if view_mode=='idle' else 'fresh';hits=view_hit_count()
        blockers=[];board={}
        from preparation_control import auto_blocker
        preparation_reason=auto_blocker()
        if preparation_reason:blockers.append(preparation_reason)
        try:
            board=json.loads(command(['ubus','call','system','board']))
            if board.get('board_name')not in('glinet,gl-mt6000','glinet,mt3000-snand'):blockers.append('UNSUPPORTED-BOARD')
            if Path('/etc/glversion').read_text().strip()!='4.11.0':blockers.append('UNSUPPORTED-FIRMWARE')
        except (OSError,ValueError,subprocess.SubprocessError):blockers.append('FIRMWARE-UNKNOWN')
        acceleration=self.acceleration()
        # Loaded is not the same as enabled. Require both vendor config and runtime proof.
        if any(m in acceleration['loaded'] for m in ('shortcut_fe','fast_classifier')):
            blockers.append('SOFTWARE-ACCELERATOR-UNVERIFIED')
        try:command(['nft','--version'])
        except (OSError,subprocess.SubprocessError):blockers.append('NFT-GUARD-UNAVAILABLE')
        try:
            # TODO-PERF 4.1: the pin list and each pinned file's hash are reused while the file's fingerprint is
            # unchanged (native_platform.cached_file; the same rules as the Lua backend).
            from native_platform import cached_file,sha_file
            audit=Path(__file__).with_name('native-audit-hashes.json')
            expected=cached_file('audit-order',audit,lambda:json.loads(audit.read_text()))[0]
            for name,sha in expected.items():
                if sha_file(Path(name))!=sha:blockers.append('VENDOR-CODE-CHANGED')
        except (OSError,ValueError):blockers.append('VENDOR-CODE-UNVERIFIED')
        try:
            data=self.policy(); lan=data.get('lan')
            from native_platform import assess
            blockers.extend(assess(board,data,view_mode) if view_mode=='idle' else assess(board,data))
            from device_profile import detect, validate
            try:validate(data.get('settings',{}).get('router_model','auto'), detect())
            except ValueError as error:blockers.append(str(error))
            mode=data.get('settings',{}).get('monitor_only')
            if mode not in (None,'0'):
                blockers.append('MONITOR-ONLY-DEPLOYMENT' if mode=='1' else 'MONITOR-ONLY-INVALID')
            if data.get('settings',{}).get('terms_version')!=TERMS_VERSION:blockers.append('TERMS-NOT-ACCEPTED')
            if any(m in acceleration['loaded'] for m in ('mtkhnat','mtk_hnat')) and (data.get('hnat_enable')!='0' or acceleration['hnat_runtime']!='disabled'):
                blockers.append('HARDWARE-ACCELERATOR-UNVERIFIED')
            if lan!='br-lan':blockers.append('LAN-LAYOUT-UNSUPPORTED')
            metadata=inventory();selection=choose(data,metadata['profiles'])
            if board.get('board_name')=='glinet,mt3000-snand':
                from pair_interfaces import selection as selected_interfaces
                try:selected_interfaces(selection)
                except ValueError:blockers.append('EXISTING-TUNNEL-BINDING-UNVERIFIED')
            self.use_process_bindings(selection.get('process_bindings'))
            from failure_diagnosis import resolve_pair,profile_identity,flap_window,SOURCE_UNSTABLE
            interval=data.get('settings',{}).get('interval','10')
            try:interval=int(interval)
            except (ValueError,TypeError,OverflowError):raise Refused('OBSERVATION-STALE')
            observed=read_json(RUNTIME/'status.json',{})
            # observation_freshness.settle_for (at most SETTLE_MAX, owner decision 01.11.2026, variant B)
            from observation_freshness import SETTLE_MAX
            settle=max(30,min(SETTLE_MAX,interval*2))
            pair=resolve_pair(observed,data.get('settings',{}),time.time(),max(30,min(900,interval*3)),settle,flap_window(settle),**({'leaving':True} if self.leave_source else {}))
            if pair['coordination']['state']!='READY':raise Refused(pair['coordination']['code'])
            unstable=pair['coordination']['code']==SOURCE_UNSTABLE
            reads=[];reused=[False]
            def reads_of():
                # idle: the route view (route_reads); fresh: route_binding reads the tables itself, as before
                if not reads:
                    view,computed=route_reads(view_mode);reused[0]=not computed;reads.append(view)
                return reads[0]
            def bind_roles(fresh_view):
              for role in ('source','target'):
                current=selection[role];measured=pair[role]
                if any(current.get(key)!=measured.get(key) for key in ('id','protocol','interface','vendor_tunnel_id')):
                    raise Refused('PROFILE-IDENTITY-CHANGED')
                selection[role]=dict(current,**{key:measured.get(key) for key in ('vendor_generation','vendor_state','vendor_changed_at')})
                if view_mode=='idle':live=route_binding(current['interface'],fresh_view() if fresh_view else reads_of())
                else:live=route_binding(current['interface'])
                # A reserve that is simply not connected is not a changed profile.
                if role=='target' and live.get('code')=='VPN-001' and measured.get('code')=='VPN-001':raise Refused('RESERVE-NOT-CONNECTED')
                # An unstable source (it keeps being rebuilt) is only left, never used: its live binding is down or
                # bound now (its older measurement may be of a former device); a half-built one is still settling.
                if role=='source' and (unstable or self.leave_source):  # leave_source (a12-57 W1c): GL restarts the failed source meanwhile
                    if live.get('code') not in (None,'VPN-001') and not self.leave_source:raise Refused('VENDOR-SETTLING')
                elif (live.get('code') is not None and not (role=='source' and live.get('code')=='VPN-001' and measured.get('code')=='VPN-001')
                        or any(live.get(key)!=measured.get(key) for key in ('device','mark','table','ifindex'))):
                    raise Refused('PROFILE-IDENTITY-CHANGED')
                selection[role]['kernel_binding']={key:live.get(key) for key in ('code','device','mark','table','ifindex')}
            try:bind_roles(None)
            except (Refused,OSError,ValueError,subprocess.SubprocessError):
                if not reused[0]:raise
                fresh=[]
                def fresh_view():
                    if not fresh:fresh.append(route_reads('fresh')[0])
                    return fresh[0]
                bind_roles(fresh_view)  # the cached view only confirms: read the kernel again
            selection['vendor_identity']=digest({role:{'profile':profile_identity(selection[role]),
                'kernel':selection[role]['kernel_binding']} for role in ('source','target')})
            selection['coordination']=pair['coordination']
            from recovery_settings import fingerprint
            selection['settings_hash']=fingerprint(data.get('settings',{}))
            groups={s.get('profile'):s.get('channel','default') for s in metadata.get('servers',[])}
            for profile in (selection['source'],selection['target']):profile['channel']=groups.get(profile['id'],profile.get('group_id','default'))
            disabled={s.get('profile') for s in metadata.get('servers',[]) if s.get('enabled') is False}
            if selection['source']['id'] in disabled or selection['target']['id'] in disabled:blockers.append('PROFILE-NOT-MONITORED')
        except (Refused,OSError,ValueError,subprocess.SubprocessError) as e:
            blockers.append(str(e) if isinstance(e,Refused) else 'POLICY-READ-FAILED');selection=None
        from rollback_recovery import rtp_lock_busy
        if list(Path('/var/run').glob('tunnel-switch*.lock')) or rtp_lock_busy():blockers.append('VENDOR-WORKER-BUSY')
        self._view_reused=view_mode=='idle' and view_hit_count()>hits
        return list(dict.fromkeys(blockers)),selection
    def vendor_busy_seen(self,scan=False):
        from rollback_recovery import vendor_busy_seen
        return vendor_busy_seen(scan)
    def order(self):
        data=self.policy();return policy_order(data['sections'],self.process_bindings),policy_hash(data['sections'],self.process_bindings)
    def kernel_fingerprint(self):
        from kernel_policy import parse_mangle
        try:
            before=parse_mangle(command(['iptables-save','-t','mangle']).decode('utf8'))
            rules=json.loads(command(['ip','-4','-j','rule','show']))
            after=parse_mangle(command(['iptables-save','-t','mangle']).decode('utf8'))
            if before!=after or rules!=json.loads(command(['ip','-4','-j','rule','show'])):return None
            return digest({'mangle':before,'rules':rules})
        except (OSError,ValueError,UnicodeError,subprocess.SubprocessError):return None
    def attest_policy(self,selection=None,tolerate_busy=False):
        """Read back the actual FW3 packet-mark graph; tunnel health is not this proof.

        a12-71 (boot): tolerate_busy - GL's busy worker is no diagnostic blocker (the restore of rollback() with the direct write plannable:
        switch_nowait.diag_foreign); the kernel graph is read and compared as always. Lua: backend.attest_policy."""
        from kernel_policy import attest,parse_mangle,missing_only,skeleton_only,static_bindings
        self.attested_mangle=None
        failed={'verified':False,'repairable_missing':False,'code':'KERNEL-POLICY-UNVERIFIED','time':time.time()}
        # a12-6 (MT3000 plug P3, 10.11.2026): every failure names its check in 'site' (kernel_policy.Unverified or the stage
        # below); the code stays KERNEL-POLICY-UNVERIFIED. The boot handover keeps it in its refusal reason. Lua: backend.lua.
        stage=['diagnostic']
        def fail(site=None):
            failed['site']=str(site or stage[0])[:80];return failed
        try:
            if selection is None:
                blockers,selection=self.diagnostic()
                if blockers or not selection:
                    import switch_nowait
                    foreign=switch_nowait.diag_foreign(blockers,tolerate_busy)
                    if foreign:return fail('diag:'+','.join(foreign))
                    stage[0]='choose'
                    selection=choose(self.policy(),inventory()['profiles'])
                    for key in ('source','target'):selection[key]['kernel_binding']=route_binding(selection[key]['interface'])
            # The new static formula is usable only with its exact audited stock implementation.
            if not slot_contract_verified():return fail('slot')
            from pair_auto import network
            stage[0]='static'
            network_before=network()
            selection=static_bindings(selection,network_before)
            expected=(selection['order'],selection['hash'])
            stage[0]='order'
            self.use_process_bindings(selection.get('process_bindings'))
            policy=self.policy()
            if (policy_order(policy['sections'],self.process_bindings),policy_hash(policy['sections'],self.process_bindings))!=expected:return fail()
            stage[0]='read'
            before=command(['iptables-save','-t','mangle']).decode('utf8')
            rules=json.loads(command(['ip','-4','-j','rule','show']))
            after=command(['iptables-save','-t','mangle']).decode('utf8')
            if (parse_mangle(before)!=parse_mangle(after) or rules!=json.loads(command(['ip','-4','-j','rule','show']))
                    or self.order()!=expected or network()!=network_before):return fail('unstable-read')
            fingerprint=digest({'mangle':parse_mangle(before),'rules':rules})
            failed['kernel_fingerprint']=fingerprint
            stage[0]='attest'
            # boot-B/P2: the own carry of this boot's rollback (pair_own.rollback_carry_table) is our rule, not a foreign one
            from pair_auto import rollback_carry_table
            carry=rollback_carry_table(self)
            try:result=attest(policy,selection,before,rules,carry)
            except (ValueError,TypeError,KeyError) as error:
                site=getattr(error,'site',None) or 'attest'
                try:failed['repairable_missing']=missing_only(policy,selection,before,rules,carry)
                except (Refused,ValueError,KeyError,TypeError):failed['repairable_missing']=False  # as before: not repairable
                # a12-49 (9561): GL's skeleton is named (gl_skeleton) for the session's paced stock rebuild only; not repairable
                if failed['repairable_missing'] is not True:
                    try:
                        if skeleton_only(policy,selection,before,rules,carry) is True:failed['gl_skeleton']=True
                    except (Refused,ValueError,KeyError,TypeError):pass
                return fail(site)
            self.attested_mangle=before  # dns_mark_follow(): the verified graph of this attestation
            return dict(result,time=time.time(),kernel_fingerprint=fingerprint)
        except (Refused,OSError,ValueError,KeyError,TypeError,UnicodeError,subprocess.SubprocessError) as error:
            site=getattr(error,'site',None)
            if site is None:site=stage[0]+':'+(str(error) if isinstance(error,Refused) else type(error).__name__)
            return fail(site)
    @drops_view
    def dns_mark_sync(self,mangle=None):
        """The GL dns_mark rules follow the first ROUTE_POLICY jump of the live kernel graph (dns_mark.py). Never
        raises; DNS-MARK-UNVERIFIED is logged and never rolls a traffic switch back. Without /proc/dns_mark (other
        firmware) nothing is read: DNS-MARK-UNAVAILABLE."""
        import dns_mark
        try:
            if not dns_mark.available():return dns_mark.sync(None)
            from kernel_policy import parse_mangle,fields
            if mangle is None:mangle=command(['iptables-save','-t','mangle']).decode('utf8')
            lanes=self.lane_dns_ids()  # a12-65 F2: the mark follows the pair, never a lane (None: the old first jump)
            result=dns_mark.sync(dns_mark.active_from_chains(parse_mangle(mangle),fields,lanes),
                                 lanes={'rule'+x for x in lanes} if lanes is not None else None)
        except Exception:result=dns_mark.failed()
        warning=result.get('warning') if isinstance(result.get('warning'),str) else None
        if result.get('code')==dns_mark.UNVERIFIED or result.get('written') or warning!=getattr(self,'dns_mark_warning',None):
            extra=' kept %d warning %s'%(len(result['kept']),warning or 'none') if 'kept' in result else ''
            try:subprocess.run(['logger','-t','homensai-vpn','DNS-MARK-SYNC: active %s written %s code %s%s'%(result.get('active'),result.get('written'),result.get('code') or 'none',extra)],
                               timeout=5,check=False,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            except (OSError,subprocess.SubprocessError):pass
        self.dns_mark_warning=warning  # a12-65 F2: DNS-MARK-ON-LANE is logged once per change, not on every pass
        return result
    def lane_dns_ids(self):
        """a12-65 F2 (C3 of the 19-21.11 marathon): the tunnel ids (str) of every lane rule - a constrained rule with a tunnel_id whose via
        is not the pair's (every constrained tunnel rule when the pair cannot be told), at any place, enabled or not - or None when there is none
        or the policy cannot be read (the old behaviour). Lua: backend.lane_dns_ids."""
        try:
            from process_policy import _constrained
            data=self.policy()
            # a12-66 (Nano -65 p3 X3): a pair that cannot be told (choose refused) no longer brings back the old first jump - which may be
            # a lane's - for every dns_mark rule: every constrained tunnel rule counts as a lane then (the mark follows the first
            # unconstrained jump, or stays DNS-MARK-UNVERIFIED with nothing written). Lua: backend.lane_dns_ids.
            # Nano round m2 X1: only while an enabled UNconstrained tunnel rule exists (the jump the mark then follows); a constrained pair
            # without such a rule cannot be told from a lane -> None (the old first jump), never every pair jump skipped.
            try:
                selection=choose(data,inventory()['profiles'])
                vias={selection[role]['interface'] for role in ('source','target')};told=True
            except Exception:vias=set();told=False  # noqa: BLE001
            tunnel=[s for s in data['sections'] if s.get('.type')=='rule' and isinstance(s.get('via'),str)
                    and s.get('tunnel_id') is not None and re.fullmatch(r'[0-9]+',str(s['tunnel_id']))]
            if not told and not any(s.get('enabled')!='0' and not _constrained(s) for s in tunnel):return None
            ids={str(s['tunnel_id']) for s in tunnel if s['via'] not in vias and _constrained(s)}
            return ids or None
        except Exception:return None  # noqa: BLE001 - the pair cannot be told: the old first jump
    def dns_mark_follow(self):
        """The Auto supervisor's pass: only after a verified attestation of this very pass (its graph, no new read)."""
        mangle=getattr(self,'attested_mangle',None)
        if mangle is None:return None
        result=self.dns_mark_sync(mangle)
        self.dns_dual=self.dns_dual_follow(mangle,result)
        return result
    @drops_view
    def dns_dual_follow(self,mangle,mark=None):
        """LAN DNS through both tunnels (dns_dual.py, owner option dns_dual, default off). Each GL per-tunnel dnsmasq of
        the pair also asks the other tunnel (server=<ip>@<device>); option off: every snippet removed. Never raises;
        DNS-DUAL-UNVERIFIED is logged and never touches the traffic route."""
        import dns_dual
        try:
            from kernel_policy import parse_mangle,fields
            active=mark.get('active') if isinstance(mark,dict) and isinstance(mark.get('active'),str) else None
            result=dns_dual.follow(parse_mangle(mangle),fields,active)
        except Exception:result=dns_dual.failed()
        self._dns_dual_log(result)
        return result
    @drops_view
    def dns_dual_off(self):
        """Auto released the pair (unguard): GL's own per-tunnel dnsmasq configuration again."""
        import dns_dual
        try:result=dns_dual.off()
        except Exception:result=dns_dual.failed()
        self._dns_dual_log(result)
        self.dns_dual=result
        return result
    def _dns_dual_log(self,result):
        import dns_dual
        if result.get('code')==dns_dual.UNVERIFIED or result.get('changed'):
            try:subprocess.run(['logger','-t','homensai-vpn',dns_dual.summary(result)],
                               timeout=5,check=False,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            except (OSError,subprocess.SubprocessError):pass
    @drops_view
    def reorder(self,order,before_write=None,write_command=None):
        sections=self.policy()['sections']
        current=policy_order(sections,self.process_bindings)
        if len(order)!=len(current) or set(order)!=set(current):raise Refused('POLICY-IDENTITY-CHANGED')
        fingerprint=policy_hash(sections,self.process_bindings)
        expected=list(current);moved=False
        for index,identifier in enumerate(order):
            if expected[index]==identifier:continue
            live=self.policy()['sections']
            if (policy_hash(live,self.process_bindings)!=fingerprint
                    or policy_order(live,self.process_bindings)!=expected):raise Refused('POLICY-IDENTITY-CHANGED')
            names={section_id(s,self.process_bindings):s['.name'] for s in live}
            section=names[identifier]
            if not SAFE.fullmatch(section):raise Refused('UNSAFE-SECTION')
            if before_write:before_write()
            (write_command or command)(['uci','reorder','route_policy.'+section+'='+str(index)])
            expected.remove(identifier);expected.insert(index,identifier);moved=True
            if self.order()!=(expected,fingerprint):raise Refused('POLICY-REORDER-UNVERIFIED')
        if moved:
            if self.order()!=(order,fingerprint):raise Refused('POLICY-IDENTITY-CHANGED')
            if before_write:before_write()
            (write_command or command)(['uci','commit','route_policy'])
        if self.order()!=(order,fingerprint):raise Refused('POLICY-REORDER-UNVERIFIED')
    @drops_view
    def apply(self,write_command=None):
        from device_profile import detect
        detected=detect()
        if detected=='mt3000':
            from rtp_boot import ready
            try:ready()
            except (OSError,ValueError):raise Refused('RTP-BOOT-PRECONDITION-UNVERIFIED') from None
        from process_policy import synchronization_script
        with tempfile.TemporaryDirectory(prefix='homensai-process-')as stage:
            first_view=self.policy()  # a12-57: the same read gives the lane tunnels (one policy read, as before)
            try:script=synchronization_script(first_view['sections'],self.process_bindings,stage)
            except ValueError:raise Refused('POLICY-IDENTITY-CHANGED')from None
            if script is not None:
                # One UCI transaction; the same Stop/revision fence used for
                # rule ordering protects this already-modelled derived state.
                (write_command or command)(['lua','-e',script],timeout=8)
        self.fast_path=None
        if detected=='mt3000' and fast_switch_enabled():
            # Measured fast path: the committed UCI order applied to the kernel in one atomic restore (8-33 ms),
            # no firewall reload and no dnsmasq restart. Any unexpected chain falls back to the vendor rebuild.
            from fast_policy import Unsupported
            try:self.fast_path=self.apply_fast(write_command or command,lanes=self.fast_lanes is True)
            except Unsupported as error:self.fast_path={'used':False,'reason':str(error)}
        # a12-41 (Nano round 10 F2/F3): which writer rewrote the kernel graph (fast restore, or rtp2.sh with its dnsmasq restart). Lua: apply
        takeover_journal.event('apply',{'fast':1 if (self.fast_path or {}).get('used') else 0,'reason':str((self.fast_path or {}).get('reason') or '-'),
                                        'lanes':(self.fast_path or {}).get('lanes',0)})
        lane=None if (self.fast_path or {}).get('used') else self.lane_budget(first_view)
        if not (self.fast_path or {}).get('used'):
            (write_command or command)(['/usr/bin/rtp2.sh','not_reload_network'],timeout=lane[0])
        if detected=='mt3000' and not (self.fast_path or {}).get('used'):
            from native_platform import wait_quiet
            # the transaction's worker sets stage_budget (F-30): the quiet wait ends inside its monotonic deadline
            budget=getattr(self,'stage_budget',None)
            try:wait_quiet(budget(lane[1]) if budget else lane[1])
            except (OSError,ValueError) as error:raise Refused(str(error)if str(error)in('VENDOR-WORKER-BUSY','VENDOR-WORKER-QUIET-UNVERIFIED')else'VENDOR-WORKER-QUIET-UNVERIFIED') from None
        from process_policy import applied
        try:verified=applied(self.policy()['sections'],self.process_bindings)
        except (ValueError,KeyError,TypeError):verified=False
        if not verified:raise Refused('POLICY-IDENTITY-CHANGED')
        self.dns_mark=self.dns_mark_sync()  # LAN DNS follows the route just applied (switch, rollback, boot restore)
    def boot_kernel_unrouted(self):
        """a12-6 (MT3000 plug P3): after a cold boot of the prepared router the stock route-policy graph is missing (rtp2.sh
        exits without the stock vpn-client boot marker). True only on the MT3000 with a wholly unrouted kernel (no TUNNEL
        chain, no LAN mark: nothing to overwrite) and a free vendor lock. Read-only. Lua: backend.boot_kernel_unrouted."""
        from device_profile import detect
        if detect()!='mt3000':return False
        from rollback_recovery import rtp_lock_busy,unrouted_kernel
        return unrouted_kernel() is True and not rtp_lock_busy()
    def boot_rebuild(self):
        """The stock rebuild of the committed order: the stock boot prefix again, then apply() (rtp2.sh on a missing graph)."""
        from rtp_boot import recovery_prefix
        recovery_prefix()
        self.apply()
    def _carry_read(self):
        """a12-9 (read-only): the saved order of the two VPN rules and the kernel's two tunnel jumps. Lua: backend.carry_view."""
        from device_profile import detect
        if detect()!='mt3000':raise Refused('BOOT-CARRY-PLATFORM')
        import fast_policy
        try:
            uci=command(['uci','show','route_policy']).decode('utf8','replace')
            mangle=command(['iptables-save','-t','mangle']).decode('utf8','replace')
            try:
                order,local_tunnel,local_mark=fast_policy.uci_rules(uci)
                kernel_first=fast_policy.plan(mangle,order,local_tunnel,local_mark)[1]
            except fast_policy.Unsupported:
                # a12-56 O1: lane rules above the pair add jumps / rules of their own; only they are left out, the pair stays exact
                skip=self._lane_tunnels()
                if not skip:raise
                order,local_tunnel,local_mark=fast_policy.uci_rules(uci,skip)
                kernel_first=fast_policy.plan(mangle,order,local_tunnel,local_mark,skip)[1]
        except fast_policy.Unsupported:raise Refused('BOOT-CARRY-GRAPH') from None
        # review a12-9: the profile of each tunnel by its rule (via = the profile's interface), never by position in the policy order
        # (self.order() lists every policy section id): the pair's two enabled rules in UCI order must be exactly the saved tunnel order
        data=self.policy();selection=choose(data,inventory()['profiles'])
        by_via={selection[role]['interface']:selection[role]['id'] for role in ('source','target')}
        rules=[s for s in data['sections'] if s.get('.type')=='rule' and s.get('enabled')=='1' and s.get('via') in by_via]
        if len(rules)!=2 or [str(s.get('tunnel_id')) for s in rules]!=list(order):raise Refused('BOOT-CARRY-ORDER')
        identifiers=[by_via[s['via']] for s in rules]
        if len(set(identifiers))!=2:raise Refused('BOOT-CARRY-ORDER')
        return identifiers,order,local_tunnel,local_mark,mangle,kernel_first
    def _lane_tunnels(self,data=None):
        """a12-56 (O1): tunnel ids (str) of the lane rules above the pair: enabled, constrained rules that stand before the first
        enabled rule of the pair's interfaces and are not the pair's (process_policy.lane_bindings' rule). Read-only. Lua: backend.lane_tunnels."""
        from process_policy import _constrained
        data=data if data is not None else self.policy();selection=choose(data,inventory()['profiles'])
        vias={selection[role]['interface'] for role in ('source','target')}
        rows=[s for s in data['sections'] if s.get('.type')=='rule']
        first=next((i for i,s in enumerate(rows) if s.get('enabled')=='1' and s.get('via') in vias),None)
        if first is None:return frozenset()
        return frozenset(str(s['tunnel_id']) for s in rows[:first]
                         if s.get('enabled')=='1' and s.get('via') not in vias and s.get('tunnel_id') is not None and _constrained(s))
    def active_pair_device(self):
        """a12-57 W3 (plug F1A, 18.11.2026): the l3 device of the pair profile whose rule stands first (the active one), but ONLY while
        lane rules stand above the pair; None otherwise (the pair without lanes is unchanged). Its interface name when netifd shows
        no l3 device (the profile is down). A VPN-only guard built from devices() (the up tunnels) missed the failed source, and after
        a rollback onto it the LAN was dead until the owner's Stop. Read-only, never raises. Lua: backend.active_pair_device."""
        try:
            if not self._lane_tunnels():return None
            data=self.policy();selection=choose(data,inventory()['profiles'])
            vias={selection[role]['interface'] for role in ('source','target')}
            first=next((s for s in data['sections'] if s.get('.type')=='rule' and s.get('enabled')=='1' and s.get('via') in vias),None)
            if first is None:return None
            name=first['via']
            try:
                status=json.loads(command(['ubus','call','network.interface.'+name,'status']))
                device=status.get('l3_device') if isinstance(status,dict) else None
            except (OSError,ValueError,subprocess.SubprocessError):device=None
            device=device if isinstance(device,str) and device else name
            return device if SAFE.fullmatch(device) and len(device)<=15 else None
        except Exception:return None  # noqa: BLE001 - observation-grade: no extra device
    def lane_devices(self):
        """a12-57 W3b (MT3000 -56, 19.11.2026): the l3 devices (interface name when netifd shows none, i.e. the lane is down) of every
        ENABLED lane rule above the pair (constrained, tunnel interface via, not the pair's). A VPN-only guard must allow them whether
        or not they are up at install time: wgclient2 was down while the pair switched, the guard missed it and every lane site stayed
        dead after wgclient2 came back. [] without lane rules. Read-only, never raises. Lua: backend.lane_devices."""
        try:
            from process_policy import _constrained
            data=self.policy()
            try:
                selection=choose(data,inventory()['profiles'])
                vias={selection[role]['interface'] for role in ('source','target')}
            except Exception:vias=set()  # noqa: BLE001 - the pair is not selectable (stopped): every enabled constrained tunnel rule is a lane
            # a12-65 F3 (C5 of the 19-21.11 marathon: in BLOCKED ROLLBACK-GIVEN-UP the guard was {wgclient2, ovpnclient3}): the lane
            # tunnels come from the CONFIGURATION - every lane rule at ANY place, enabled or not - never from "up now" or "above the
            # pair now"; only VPN tunnel devices (vpn_device), so the guard never opens LAN -> WAN. Lua: backend.lane_devices
            out=[]
            for s in data['sections']:
                name=s.get('via')
                if (s.get('.type')!='rule' or not isinstance(name,str) or name in vias or not LANE_VIA.fullmatch(name)
                        or s.get('tunnel_id') is None or not _constrained(s)):continue
                try:
                    status=json.loads(command(['ubus','call','network.interface.'+name,'status']))
                    device=status.get('l3_device') if isinstance(status,dict) else None
                except (OSError,ValueError,subprocess.SubprocessError):device=None
                device=vpn_device(device,name)
                if SAFE.fullmatch(device) and len(device)<=15 and device not in out:out.append(device)
            return out
        except Exception:return []  # noqa: BLE001 - observation-grade: no extra devices
    GUARD_REPAIR_SECONDS=30
    def guard_repair_paced(self):
        """a12-65 F3: guard_repair at most every GUARD_REPAIR_SECONDS from the supervisor loop and the give-up loop (every state, not only
        a verified pass). Never raises. -> the written list or False. Lua: backend.guard_repair_paced."""
        now=time.monotonic();last=getattr(self,'guard_repaired_at',None)
        if last is not None and 0<=now-last<self.GUARD_REPAIR_SECONDS:return False
        self.guard_repaired_at=now
        try:written=self.guard_repair()
        except Exception:return False  # noqa: BLE001 - a repair that cannot run keeps the guard as it is
        if written:safe_log('GUARD-LANES-REPAIRED: the VPN-only guard now allows '+','.join(written))
        return written or False
    def guard_extras(self):
        """a12-57 W3/W3b: the devices a VPN-only guard of ours must always allow while lane rules stand: the active pair profile and
        every lane tunnel. [] without lane rules (the pair without lanes is unchanged). Lua: backend.guard_extras."""
        out=[]
        for device in [self.active_pair_device()]+self.lane_devices():  # active_pair_device is None without lane tunnels
            if device and device not in out:out.append(device)
        return out
    def guard_repair(self,control_revision=None):
        """a12-57 W3/W3b: an existing VPN-only guard of ours that does not allow the active pair profile's device or a lane tunnel
        (lane rules above the pair only) is extended by the missing ones (guard_narrow: a permanent guard stays permanent). A full
        block or no guard: nothing to do. -> the written list or False. Lua: backend.guard_repair."""
        extras=self.guard_extras()
        if not extras:return False
        kind,have,_=self._guard_read()
        if kind!='vpn':return False
        missing=[d for d in extras if d not in have]
        if not missing:return False
        return self.guard_narrow(missing,control_revision)
    def lane_budget(self,data=None):
        """a12-57 W1: module lane_budget for this router's lane tunnels (no lane rule above the pair: the plain numbers). Lua: backend.lane_budget."""
        try:count=len(self._lane_tunnels(data))
        except Exception:count=0  # noqa: BLE001 - unreadable lane view: the budgets of the plain pair
        return lane_budget(count)
    def _carry_plan(self,mangle,want,local_tunnel,local_mark):
        """fast_policy.plan for the carry; with lane rules above the pair their jumps are left out (a12-56 O1)."""
        import fast_policy
        try:return fast_policy.plan(mangle,want,local_tunnel,local_mark)
        except fast_policy.Unsupported:
            skip=self._lane_tunnels()
            if not skip:raise
            return fast_policy.plan(mangle,want,local_tunnel,local_mark,skip)
    def carry_view(self):
        """a12-9 (read-only): {'profiles':[saved first, other],'tunnels':[ids],'kernel_first':id}. Refused unless the kernel is the stock graph of the saved order. Lua: backend.carry_view."""
        identifiers,order,_,_,_,kernel_first=self._carry_read()
        return {'profiles':identifiers,'tunnels':list(order),'kernel_first':kernel_first}
    @drops_view
    def carry_swap(self,first):
        """a12-9: ONE atomic iptables-restore --noflush that puts the tunnel of profile first in mangle ROUTE_POLICY (fast_policy.plan with that order). Volatile: no UCI, no journal, no rtp2.sh. Lua: backend.carry_swap."""
        import fast_policy
        from rollback_recovery import rtp_lock_busy
        identifiers,order,local_tunnel,local_mark,mangle,_=self._carry_read()
        if first not in identifiers:raise Refused('BOOT-CARRY-PROFILE')
        if rtp_lock_busy():raise Refused('VENDOR-WORKER-BUSY')
        index=identifiers.index(first);want=[order[index],order[1-index]]
        try:
            payload,old_first,changed=self._carry_plan(mangle,want,local_tunnel,local_mark)
            if not changed:return {'changed':False,'first':want[0]}
            old_mark=fast_policy.mark_of(mangle,old_first)
        except fast_policy.Unsupported:raise Refused('BOOT-CARRY-GRAPH') from None
        fd,path=tempfile.mkstemp(prefix='fast-carry-',suffix='.rules',dir=str(RUNTIME))
        try:
            with os.fdopen(fd,'w') as stream:stream.write(payload)
            command(['iptables-restore','--noflush',path],timeout=5)
        finally:
            try:os.unlink(path)
            except OSError:pass
        try:
            if self._carry_plan(command(['iptables-save','-t','mangle']).decode('utf8','replace'),want,local_tunnel,local_mark)[2]:raise Refused('BOOT-CARRY-UNVERIFIED')
        except fast_policy.Unsupported:raise Refused('BOOT-CARRY-UNVERIFIED') from None
        if old_first!=want[0]:
            try:command(['conntrack','-D','-m',old_mark+'/0xf000'],timeout=5)
            except (OSError,subprocess.SubprocessError,ValueError):pass  # nothing to delete is not a failure
        self.dns_mark=self.dns_mark_sync()  # review a12-9: LAN DNS follows the new first jump (as apply does); never raises
        return {'changed':True,'first':want[0]}
    def carry_platform(self):
        """a12-10 (read-only): the MT3000, the only platform of the early carry. Lua: backend.carry_platform."""
        try:
            from device_profile import detect
            return detect()=='mt3000'
        except Exception:return False  # noqa: BLE001
    def carry_pair(self):
        """a12-10 (read-only, no kernel read): the pair's two profiles in the saved (UCI rule) order [{'id','interface'},{'id','interface'}]. Lua: backend.carry_pair."""
        data=self.policy();selection=choose(data,inventory()['profiles'])
        by_via={selection[role]['interface']:selection[role]['id'] for role in ('source','target')}
        rules=[s for s in data['sections'] if s.get('.type')=='rule' and s.get('enabled')=='1' and s.get('via') in by_via]
        if len(rules)!=2 or len({s['via'] for s in rules})!=2:raise Refused('BOOT-CARRY-ORDER')
        return [{'id':by_via[s['via']],'interface':s['via']} for s in rules]
    def tunnel_up(self,profile):
        """a12-10 (read-only): netifd says the interface of the profile is up (`ubus call network.interface.<interface> status` -> up==true); False on any error. Lua: backend.tunnel_up."""
        import json,re
        try:
            interface=profile.get('interface')
            if not isinstance(interface,str) or not re.fullmatch(r'[A-Za-z0-9_]+',interface):return False
            status=json.loads(command(['ubus','-t','3','call','network.interface.'+interface,'status'],timeout=5).decode('utf8','replace'))
            return isinstance(status,dict) and status.get('up') is True
        except Exception:return False  # noqa: BLE001
    def tunnel_uptime(self,profile):
        """a12-19 C (read-only): seconds netifd reports the profile's interface up (status 'uptime'), or None. Lua: backend.tunnel_uptime."""
        import json,re
        try:
            interface=profile.get('interface')
            if not isinstance(interface,str) or not re.fullmatch(r'[A-Za-z0-9_]+',interface):return None
            status=json.loads(command(['ubus','-t','3','call','network.interface.'+interface,'status'],timeout=5).decode('utf8','replace'))
            if not isinstance(status,dict) or status.get('up') is not True:return None
            value=status.get('uptime')
            return value if type(value) is int and value>=0 else None
        except Exception:return None  # noqa: BLE001
    @drops_view
    def carry_build(self):
        """a12-10: the stock graph of the committed order on a WHOLLY unrouted kernel: recovery_prefix + ONE rtp2.sh, no wait_quiet, no process_policy synchronization, no attestation, no dns_mark_sync wait. False = nothing to build (kernel not unrouted); Refused VENDOR-WORKER-BUSY when the vendor lock is busy at this instant. Lua: backend.carry_build."""
        from device_profile import detect
        if detect()!='mt3000':raise Refused('BOOT-CARRY-PLATFORM')
        from rollback_recovery import rtp_lock_busy,unrouted_kernel
        if unrouted_kernel() is not True:return False
        if rtp_lock_busy():raise Refused('VENDOR-WORKER-BUSY')
        from rtp_boot import recovery_prefix
        try:recovery_prefix()
        except (OSError,ValueError):raise Refused('RTP-BOOT-PRECONDITION-UNVERIFIED') from None
        command(['/usr/bin/rtp2.sh','not_reload_network'],timeout=RTP_TIMEOUT)
        return True
    def tunnel_device(self,profile):
        """a12-11 (read-only): the l3 device netifd reports for the profile's interface, or None. Lua: backend.tunnel_device."""
        import json,re
        import own_carry
        try:
            interface=profile.get('interface')
            if not isinstance(interface,str) or not re.fullmatch(r'[A-Za-z0-9_]+',interface):return None
            status=json.loads(command(['ubus','-t','3','call','network.interface.'+interface,'status'],timeout=5).decode('utf8','replace'))
            dev=status.get('l3_device') if isinstance(status,dict) else None
        except Exception:return None  # noqa: BLE001
        return dev if own_carry.valid_dev(dev) else None
    def tunnel_start(self,profile):
        """boot-B: start ONE pair client that netifd reports stopped (`ubus call network.interface.<if> up`: never the down+up of
        ifup, so a client already up or connecting is never restarted) and that the owner has enabled (network.<if>.disabled '0').
        No UCI or flash write. True when dispatched; False when not allowed or on any error. Lua: backend.tunnel_start."""
        import re
        try:
            interface=profile.get('interface') if isinstance(profile,dict) else None
            if not isinstance(interface,str) or len(interface)>14 or not re.fullmatch(r'(?:wgclient|ovpnclient)[1-9][0-9]{0,3}',interface):return False
            if command(['uci','-q','get','network.%s.disabled'%interface],timeout=5).decode('utf8','replace').strip()!='0':return False
            status=json.loads(command(['ubus','-t','3','call','network.interface.'+interface,'status'],timeout=5).decode('utf8','replace'))
            if not (isinstance(status,dict) and status.get('up') is False and not status.get('pending')
                    and status.get('available',True) is not False):return False
            command(['ubus','-t','3','call','network.interface.'+interface,'up'],timeout=5)
            return True
        except Exception:return False  # noqa: BLE001
    # a12-22 WireGuard endpoint seed (module wg_seed; Lua: backend.wg_profile / wg_peer / wg_kick / resolve / dns_reload / seed_contract /
    # tunnel_restart / wan_up). Read-only except wg_kick (runtime peer re-create from the device's own live config), dns_reload (SIGHUP)
    # and tunnel_restart (netifd down+up of a wgclient interface). No UCI write, no flash write, never a key in a log.
    def wg_profile(self,profile):
        """The pair member's GL WireGuard endpoint {'host','port','pub'} (uci wireguard.<peer>.end_point 'host:port' + public_key, the
        interface's network.<if>.config naming that peer), or None. Read-only. Lua: backend.wg_profile."""
        import wg_seed
        try:
            interface=profile.get('interface') if isinstance(profile,dict) else None
            ident=profile.get('id') if isinstance(profile,dict) else None
            if not isinstance(interface,str) or not re.fullmatch(r'wgclient[1-9][0-9]{0,3}',interface):return None
            if not isinstance(ident,str) or not re.fullmatch(r'wireguard:peer_[0-9]{1,9}',ident):return None
            section=ident.split(':',1)[1]
            if command(['uci','-q','get','network.%s.config'%interface],timeout=5).decode('utf8','replace').strip()!=section:return None
            raw=command(['uci','-q','get','wireguard.%s.end_point'%section],timeout=5).decode('utf8','replace').strip()
            pub=command(['uci','-q','get','wireguard.%s.public_key'%section],timeout=5).decode('utf8','replace').strip()
            parts=wg_seed.endpoint(raw)
            if parts is None or not wg_seed.valid_pub(pub):return None
            return {'host':parts[0],'port':parts[1],'pub':pub}
        except Exception:return None  # noqa: BLE001
    def wg_peer(self,dev):
        """The device's one peer {'pub','ip','port','handshake'} from 'wg show <dev> endpoints' and '... latest-handshakes' (neither
        prints a private key), or None. Read-only. Lua: backend.wg_peer."""
        import wg_seed
        try:
            if not wg_seed.valid_dev(dev):return None
            endpoints=command(['wg','show',dev,'endpoints'],timeout=5).decode('utf8','replace')
            handshakes=command(['wg','show',dev,'latest-handshakes'],timeout=5).decode('utf8','replace')
            return wg_seed.parse_peer(endpoints,handshakes)
        except Exception:return None  # noqa: BLE001
    def wg_kick(self,dev,pub):
        """Re-create the device's peer at runtime from its own live config ('wg showconf <dev>' given back to 'wg setconf <dev>
        /dev/stdin'), so its handshake initiation leaves now. Only a config with exactly one [Peer] of public key pub is written back.
        The config holds the private key: kept in memory, never logged or stored. True when written. Lua: backend.wg_kick."""
        import wg_seed
        try:
            if not wg_seed.valid_dev(dev) or not wg_seed.valid_pub(pub):return False
            conf=subprocess.run(['wg','showconf',dev],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=5,check=True).stdout
            if not wg_seed.conf_ok(conf.decode('utf8','replace'),pub):return False
            subprocess.run(['wg','setconf',dev,'/dev/stdin'],input=conf,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5,check=True)
            return True
        except Exception:return False  # noqa: BLE001
    def resolve(self,host,seconds):
        """The router's resolver's IPv4 answer for host (BusyBox 'nslookup <host> 127.0.0.1', bounded): a list ([] = NXDOMAIN / no A),
        None = no answer. Read-only. Lua: backend.resolve."""
        import wg_seed
        try:
            if not wg_seed.valid_host(host):return None
            result=subprocess.run(['nslookup',host,'127.0.0.1'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=max(1,int(seconds)))
            return wg_seed.parse_nslookup(result.stdout[:65536].decode('utf8','replace'))
        except Exception:return None  # noqa: BLE001
    def dns_reload(self):
        """SIGHUP to dnsmasq: it re-reads /tmp/hosts (our seed line) and drops its cache. Lua: backend.dns_reload."""
        try:
            takeover_journal.run(['killall','-HUP','dnsmasq'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5,check=True)
            return True
        except Exception:return False  # noqa: BLE001
    def seed_contract(self):
        """The seed reaches the proto's resolver: /tmp/hosts a directory, /etc/resolv.conf's first nameserver 127.0.0.1, a dnsmasq
        config with addn-hosts=/tmp/hosts (wg_seed.contract_ok). Read-only. Lua: backend.seed_contract."""
        import wg_seed
        try:
            if not os.path.isdir('/tmp/hosts'):return False
            resolv=Path('/etc/resolv.conf').read_text(errors='replace')[:65536]
            names=sorted(name for name in os.listdir('/var/etc') if name.startswith('dnsmasq.conf'))[:8]
            configs=[Path('/var/etc',name).read_text(errors='replace')[:262144] for name in names]
            return wg_seed.contract_ok(resolv,configs)
        except Exception:return False  # noqa: BLE001
    def tunnel_restart(self,profile):
        """The stock re-resolution of a wgclient interface: 'ubus call network.interface.<if> down' then 'up' (the up tried twice).
        No UCI write. True when the up was dispatched. Lua: backend.tunnel_restart."""
        try:
            interface=profile.get('interface') if isinstance(profile,dict) else None
            if not isinstance(interface,str) or not re.fullmatch(r'wgclient[1-9][0-9]{0,3}',interface):return False
            try:command(['ubus','-t','3','call','network.interface.'+interface,'down'],timeout=5)
            except Exception:pass  # noqa: BLE001 -- the up below is what matters
            for _ in range(2):
                try:
                    command(['ubus','-t','3','call','network.interface.'+interface,'up'],timeout=5);return True
                except Exception:continue  # noqa: BLE001
            return False
        except Exception:return False  # noqa: BLE001
    def wan_up(self):
        """netifd reports a WAN interface (wan, wwan, wanN; never wan6) up. Read-only, False on any error. Lua: backend.wan_up."""
        try:
            dump=json.loads(command(['ubus','-t','3','call','network.interface','dump'],timeout=5).decode('utf8','replace'))
            rows=dump.get('interface') if isinstance(dump,dict) else None
            return any(isinstance(row,dict) and isinstance(row.get('interface'),str) and re.fullmatch(r'wan|wwan|wan[0-9]+',row['interface'])
                       and row.get('up') is True for row in (rows if isinstance(rows,list) else []))
        except Exception:return False  # noqa: BLE001
    @drops_view
    def own_install(self,dev):
        """a12-11: the OWN volatile early carry on dev (own_carry.install). Returns the routing table used. Lua: backend.own_install."""
        from device_profile import detect
        import own_carry
        if detect()!='mt3000':raise Refused('BOOT-CARRY-PLATFORM')
        # a12-33: pair_own sets own_dns_mode from the carry marker: 'off' = LAN DNS handed to the router's resolver (no DNS piece),
        # 'server' = a stalled cache with no proven router resolver (the redirect to own_carry.DNS_SERVER, no cache), else the cache
        mode=getattr(self,'own_dns_mode',None)
        cache=None if mode=='server' else {'others':self._carry_others(dev)}
        if not getattr(Linux,'_own_window',False):
            # a12-46 (router -45: the window opened only at session-starting, 195 s, and missed the 170 s DNS gap): the gated takeover
            # journal window opens at the first own-carry step (once per process; window_start itself is once per boot and never raises)
            Linux._own_window=True
            try:takeover_journal.window_start('own-carry')
            except Exception:pass  # noqa: BLE001  (gated observation only; Lua: pcall)
        table,code=own_carry.install(dev,own_carry.execute,str(RUNTIME),cache,mode!='off')
        if table is None:raise Refused(code or 'OWN-CARRY-FAILED')
        return table
    def _carry_others(self,dev):
        """a12-26 A: the devices of the OTHER pair tunnels netifd reports up (own_carry's DNS cache asks through them too); [] on any
        error. Lua: backend carry_others."""
        import own_carry
        out=[]
        try:
            for member in self.carry_pair():
                if self.tunnel_up(member) is True:
                    found=self.tunnel_device(member)
                    if own_carry.valid_dev(found) and found!=dev:out.append(found)
        except Exception:return []  # noqa: BLE001
        return out
    @drops_view
    def own_remove(self):
        """a12-11: remove every piece of the own carry; True when nothing is left. Never raises. Lua: backend.own_remove."""
        import own_carry
        try:return own_carry.remove(own_carry.execute,str(RUNTIME)) is True
        except Exception:return False  # noqa: BLE001
    def own_dns_counters(self):
        """a12-33 (read-only): own_carry.dns_counters of `iptables-save -c` (nat, filter), or None. Lua: backend.own_dns_counters."""
        import own_carry
        try:
            rc_n,nat=own_carry.execute(['iptables-save','-c','-t','nat'])
            rc_f,filt=own_carry.execute(['iptables-save','-c','-t','filter'])
            return own_carry.dns_counters(nat,filt) if rc_n==0 and rc_f==0 else None
        except Exception:return None  # noqa: BLE001
    def gl_dns_started(self):
        """a12-33 (read-only): the uptime of the newest start of GL's dnsmasq instances, or None. Lua: backend.gl_dns_started."""
        import own_carry
        try:return own_carry.gl_dns_started()
        except Exception:return None  # noqa: BLE001
    def gl_dns_live(self):
        """a12-48 (H3, read-only): how many of GL's dnsmasq instances run now, or None. Lua: backend.gl_dns_live."""
        import own_carry
        try:return own_carry.gl_dns_live()
        except Exception:return None  # noqa: BLE001
    def gl_dns_proof(self,quick=False):
        """a12-33 (read-only): the router's LAN resolver answers (own_carry.gl_dns_proof). a12-41: quick = one ask bounded by
        own_carry.DNS_POLL_PROOF_SECONDS (the polled asks inside the carry lock). Lua: backend.gl_dns_proof."""
        import own_carry
        x=(lambda argv:own_carry.execute(argv,own_carry.DNS_POLL_PROOF_SECONDS)) if quick else own_carry.execute
        try:return own_carry.gl_dns_proof(x) is True
        except Exception:return False  # noqa: BLE001
    @drops_view
    def own_dns_release(self):
        """a12-33: LAN DNS handed to the router's resolver, the carry stays (own_carry.dns_release). Lua: backend.own_dns_release."""
        import own_carry
        try:return own_carry.dns_release(own_carry.execute,str(RUNTIME)) is True
        except Exception:return False  # noqa: BLE001
    @drops_view
    def own_dns_server(self):
        """a12-33: LAN DNS to own_carry.DNS_SERVER through the carrier, the cache stops (own_carry.dns_server). Lua: backend.own_dns_server."""
        import own_carry
        try:return own_carry.dns_server(own_carry.execute,str(RUNTIME)) is True
        except Exception:return False  # noqa: BLE001
    def own_present(self):
        """a12-11 (read-only): any piece of the own carry exists. Lua: backend.own_present."""
        import own_carry
        try:return own_carry.present(own_carry.execute,str(RUNTIME)) is True
        except Exception:return False  # noqa: BLE001
    def own_ready(self,dev):
        """a12-11 (read-only): GL's own path for dev is complete and the vendor worker idle; a12-20: and proven for the LAN (GL's mark
        routed out of dev, the router's LAN resolver answers: own_carry.ready). Lua: backend.own_ready."""
        import own_carry
        from rollback_recovery import rtp_lock_busy
        try:
            if rtp_lock_busy():return False
            return own_carry.ready(dev,own_carry.execute)[0] is True
        except Exception:return False  # noqa: BLE001
    # a12-66 (private/fix-a1266/SWITCH-FIX.ru.md): set by child() only around the apply() of a no-wait pair switch; every other apply()
    # (rollback, rescue, kernel repair, boot) keeps the two-tunnel fast path or the vendor rebuild exactly as before. Lua: backend.fast_lanes
    fast_lanes=False
    def apply_lanes(self,write_command=None,lanes=False):
        """a12-71 (B2): apply() with the direct write of the lane layout allowed or not, the flag never outliving the call (the restore of a
        pair; native_switch.pair_apply decides by switch_nowait.restore_lanes). Lua: backend.apply_lanes"""
        previous=self.fast_lanes
        self.fast_lanes=lanes is True
        try:self.apply(write_command=write_command)
        finally:self.fast_lanes=previous is True
    def switch_nowait_enabled(self):
        """a12-66: the owner setting «быстрый переход без ожидания GL» (option switch_nowait, default on); no config file: off."""
        try:text=FAST_SWITCH_CONFIG.read_text(encoding='utf8')
        except (OSError,UnicodeError):return False
        import uci_text
        return not uci_text.off(text,'switch_nowait')
    def fast_switch_enabled(self):return fast_switch_enabled()
    def vendor_busy(self):
        """a12-66 (Nano X1): GL's worker busy right now (a tunnel switch lock or the rtp2 lock); read-only. Lua: backend.vendor_busy"""
        from rollback_recovery import rtp_lock_busy
        try:return bool(list(Path('/var/run').glob('tunnel-switch*.lock')) or rtp_lock_busy())
        except OSError:return True
    def _fast_rules(self,lanes):
        """(order, local tunnel, local mark, skip): the two-tunnel rules as before; lanes=True and only the lane rules above the pair in
        the way (FAST-RULES): the same rules with those lanes left out (skip). Lua: backend fast_rules."""
        import fast_policy
        uci=command(['uci','show','route_policy']).decode('utf8','replace')
        try:return fast_policy.uci_rules(uci)+((),)
        except fast_policy.Unsupported as error:
            if lanes is not True or str(error)!='FAST-RULES':raise
            try:skip=self._lane_tunnels()
            except Exception:skip=frozenset()  # noqa: BLE001
            if not skip:raise
            return fast_policy.uci_rules(uci,skip)+(skip,)
    def _fast_plan(self,mangle,order,local_tunnel,local_mark,skip):
        import fast_policy,switch_nowait
        if skip and not switch_nowait.lanes_above(mangle,sorted(skip)):raise fast_policy.Unsupported('FAST-GRAPH-SHAPE')
        planned=fast_policy.plan(mangle,order,local_tunnel,local_mark,skip)
        if skip:
            # Codex R3: the full GL shape in the order the kernel has now (Lua kernel.prepare_lanes); a half-built graph (GL mid-rebuild)
            # is never written - fast_drift reports it as unknown
            other=order[1] if planned[1]==order[0] else order[0]
            if not switch_nowait.shape_ok(mangle,[planned[1],other]):raise fast_policy.Unsupported('FAST-GRAPH-SHAPE')
        return planned
    def fast_ready(self,lanes=False):
        """a12-66: read-only - would apply() take the direct kernel write now? (True, None) or (False, code)."""
        from device_profile import detect
        if detect()!='mt3000':return False,'FAST-PLATFORM'
        if not fast_switch_enabled():return False,'FAST-SWITCH-OFF'
        try:
            order,local_tunnel,local_mark,skip=self._fast_rules(lanes)
            self._fast_plan(command(['iptables-save','-t','mangle']).decode('utf8','replace'),order,local_tunnel,local_mark,skip)
        except (Refused,ValueError,OSError,subprocess.SubprocessError) as error:return False,str(error) or 'FAST-PATH-UNVERIFIED'
        return True,None
    def fast_drift(self,lanes=False):
        """a12-66: True when the kernel left the committed UCI order of the pair, False when not, None when it cannot be planned now."""
        try:
            order,local_tunnel,local_mark,skip=self._fast_rules(lanes)
            return self._fast_plan(command(['iptables-save','-t','mangle']).decode('utf8','replace'),order,local_tunnel,local_mark,skip)[2] is True
        except (Refused,ValueError,OSError,subprocess.SubprocessError):return None
    def fast_reassert(self,write,lanes=False):
        """a12-66: the pair's jumps back in the committed order (the same direct write); the LAN DNS mark follows."""
        return self.apply_fast(write,lanes=lanes)  # the LAN DNS mark follows in fast_watch, under the control fence (Codex R2)
    @drops_view
    def apply_fast(self,write,lanes=False):
        import fast_policy
        order,local_tunnel,local_mark,skip=self._fast_rules(lanes)
        mangle=command(['iptables-save','-t','mangle']).decode('utf8','replace')
        payload,old_first,changed=self._fast_plan(mangle,order,local_tunnel,local_mark,skip)
        if not changed:return {'used':True,'changed':False,'lanes':len(skip)}
        old_mark=fast_policy.mark_of(mangle,old_first)
        fd,path=tempfile.mkstemp(prefix='fast-policy-',suffix='.rules',dir=str(RUNTIME))
        try:
            with os.fdopen(fd,'w') as stream:stream.write(payload)
            started=time.monotonic()
            write(['iptables-restore','--noflush',path],timeout=5)
            swap_ms=round((time.monotonic()-started)*1000,1)
        finally:
            try:os.unlink(path)
            except OSError:pass
        after=command(['iptables-save','-t','mangle']).decode('utf8','replace')
        if fast_policy.plan(after,order,local_tunnel,local_mark,skip)[2]:raise Refused('FAST-PATH-UNVERIFIED')
        import switch_nowait
        if skip and not (switch_nowait.lanes_above(after,sorted(skip)) and switch_nowait.shape_ok(after,list(order))):raise Refused('FAST-PATH-UNVERIFIED')
        # Flows already marked for the channel we leave keep their connmark: drop them so they re-route now.
        # Not through the fenced writer: it compares the kernel graph with the pre-write fingerprint, which our own
        # restore has just changed (beta3 failed exactly here). conntrack -D changes no policy, only flow state.
        try:command(['conntrack','-D','-m',old_mark+'/0xf000'],timeout=5)
        except (OSError,subprocess.SubprocessError,ValueError):pass  # nothing to delete is not a failure
        return {'used':True,'changed':True,'swap_ms':swap_ms,'lanes':len(skip)}
    def guard_exists(self):
        result=subprocess.run(['nft','list','table','inet',TABLE],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=5)
        if result.returncode==0:
            if b'homensai-owned-guard' not in result.stdout:raise Refused('FOREIGN-GUARD-TABLE')
            return True
        if result.returncode!=1:raise Refused('GUARD-QUERY-FAILED')
        return False
    def _guard_read(self):
        """a12-23 F1 (plug alpha12-21 P6): our guard as (kind, devices, seconds left). kind None: no table, or an inert one (the
        self-releasing element of a full or narrowed block expired); 'full': the LAN-wide block blocked_lan_<gen>; 'vpn': VPN-only
        on devices, seconds None when permanent (begin / hold / handover guards), else the narrowed block's time left (narrowed_lan_<gen>).
        nft prints a one-element set without braces. An element with no readable expiry counts GUARD_RELEASE_SECONDS (the most
        it can have). Read-only. Lua: backend.guard_read."""
        result=subprocess.run(['nft','list','table','inet',TABLE],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=5)
        if result.returncode==1:return None,None,None
        if result.returncode!=0:raise Refused('GUARD-QUERY-FAILED')
        out=result.stdout.decode('utf8','replace')
        if 'homensai-owned-guard' not in out:raise Refused('FOREIGN-GUARD-TABLE')
        timed='blocked_lan_' in out or 'narrowed_lan_' in out
        left=None
        if timed:
            if not re.search(r'elements = \{[^}]*"br-lan"',out):return None,None,None  # the element expired: inert, nothing blocks
            match=re.search(r'"br-lan"(?: timeout \S+)? expires ((?:\d+(?:ms|d|h|m|s))+)',out)
            left=(sum(int(v)*{'d':86400,'h':3600,'m':60,'s':1,'ms':0.001}[u] for v,u in re.findall(r'(\d+)(ms|d|h|m|s)',match.group(1)))
                  if match else GUARD_RELEASE_SECONDS)
            if left<1:return None,None,None
        if 'blocked_lan_' in out:return 'full',None,left
        match=re.search(r'oifname != (?:\{([^}]*)\}|("[^"]+"))',out)
        if match is None:raise Refused('GUARD-QUERY-FAILED')
        return 'vpn',frozenset(re.findall(r'"([^"]+)"',match.group(1) or match.group(2))),left
    def guard_state(self):
        """a12-23 F1: None (no guard, or an inert one), 'full' (LAN-wide block) or the frozenset of VPN-only devices. Lua: backend.guard_state."""
        kind,devices,_=self._guard_read()
        return devices if kind=='vpn' else kind
    def guard_narrow(self,devices,control_revision=None):
        """a12-23 F1: an existing LAN-wide block becomes VPN-only on devices, and an existing VPN-only guard is extended by devices
        (pair tunnel devices only: LAN -> these tunnels allowed, LAN -> WAN and IPv6 dropped). The end stays: a narrowed full block
        keeps exactly the time its full block had left (narrowed_lan_<gen>, kernel timeout; the full block's release job deletes only
        its own blocked_lan_<gen> element, a no-op after the swap), a permanent guard stays permanent; Start/Stop end it as before.
        Never installs a guard where none stands: one nft transaction deletes the old table first (gone meanwhile = aborted), and with
        control_revision it is dispatched under the control lock (a Stop since the caller read it refuses it). -> the sorted device
        list written, or False (nothing to do). Lua: backend.guard_narrow."""
        if not devices:return False
        kind,have,left=self._guard_read()
        if kind is None:return False
        want=set(devices) if kind=='full' else set(have)|set(devices)
        if kind=='vpn' and want==set(have):return False
        want=sorted(want)
        self.guard(want,control_revision,replace=True,expires=left)
        return want
    def _guard_same(self,devices):
        """a12-41 (plug a1239 stage B, 8143: the guard table was re-created twice within 4 s while GL reloaded its firewall): True
        when our permanent VPN-only guard on exactly these devices already stands (both rules, no timed set) - the write would give
        the same table. Read-only; any doubt (no table, a foreign or timed table, unreadable) is False = written as before.
        Lua: backend.guard_same."""
        try:result=subprocess.run(['nft','list','table','inet',TABLE],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=5)
        except (OSError,subprocess.SubprocessError,ValueError):return False
        if result.returncode!=0 or not isinstance(result.stdout,bytes):return False
        out=result.stdout.decode('utf8','replace')
        if 'homensai-owned-guard' not in out or 'blocked_lan_' in out or 'narrowed_lan_' in out:return False
        if 'iifname "br-lan" meta nfproto ipv6 drop' not in out:return False
        match=re.search(r'iifname "br-lan" oifname != (?:\{([^}]*)\}|("[^"]+"))',out)
        if match is None:return False
        return set(re.findall(r'"([^"]+)"',match.group(1) or match.group(2)))==set(devices)
    @drops_view
    def guard(self,devices=None,control_revision=None,replace=False,expires=None):
        exists=self.guard_exists()
        if replace and (not exists or devices is None):raise Refused('GUARD-INSTALL-FAILED')
        narrowed=None
        if devices is not None:
            if devices:  # a12-57 W3/W3b: the active pair profile and every lane tunnel are always allowed (lane rules only)
                extra=[d for d in self.guard_extras() if d not in devices]
                if extra:devices=list(devices)+extra
            if not devices or any(not SAFE.fullmatch(d) or len(d)>15 for d in devices):raise Refused('UNSAFE-GUARD-DEVICE')
            if exists and expires is None and self._guard_same(devices):
                # a12-41: the same permanent VPN-only guard stands: no rewrite (nothing changes for the LAN; one nft write less)
                takeover_journal.event('guard',{'step':'same','devices':','.join(sorted(set(devices)))})
                return
            elements=', '.join('"'+d+'"' for d in sorted(set(devices)))
            lan='"br-lan"'
            if expires is not None:
                # a12-23 F1: a narrowed block keeps its end (never the name blocked_lan_: guard_read would take it for the full block)
                narrowed=(uuid.uuid4().hex[:8],max(1,int(math.ceil(expires))));lan='@narrowed_lan_'+narrowed[0]
            rules=('iifname '+lan+' meta nfproto ipv6 drop comment "homensai-owned-guard"; iifname '+lan+' oifname != { '+elements
                   +' } drop comment "homensai-owned-guard";')
        else:
            generation=uuid.uuid4().hex[:8]
            # The kernel expires the match even if both Python and the cleanup
            # process die. No unbounded full-block rule is ever installed.
            rules='iifname @blocked_lan_'+generation+' drop comment "homensai-owned-guard-'+generation+'";'
        # One nft transaction: never delete/recreate the table in separate invocations.
        # Vendor nft opens /dev/stdin for '-', but that node is absent here.
        fd,path=tempfile.mkstemp(prefix='guard-',suffix='.nft',dir=str(RUNTIME))
        try:
            with os.fdopen(fd,'w') as stream:
                if exists:stream.write('delete table inet '+TABLE+';\n')  # replace: always (exists checked above)
                stream.write('table inet '+TABLE+' {\n')
                if devices is None:
                    stream.write('  set blocked_lan_%s { type ifname; flags timeout; timeout %ds; elements = { "br-lan" timeout %ds }; }\n' % (generation,GUARD_RELEASE_SECONDS,GUARD_RELEASE_SECONDS))
                elif narrowed is not None:
                    stream.write('  set narrowed_lan_%s { type ifname; flags timeout; elements = { "br-lan" timeout %ds }; }\n' % narrowed)
                stream.write('  chain forward {\n    type filter hook forward priority -310; policy accept;\n')
                for rule in rules.split(';'):
                    if rule.strip():stream.write('    '+rule.strip()+';\n')
                stream.write('  }\n}\n')
            checked=subprocess.run(['nft','-c','-f',path],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5)
            if checked.returncode:raise Refused('GUARD-CHECK-FAILED')
            if devices is None:self.schedule_release(generation)
            if control_revision is None:
                result=takeover_journal.run(['nft','-f',path],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5)
            else:
                forward_dispatch(['nft','-f',path],control_revision,timeout=5)
                result=subprocess.CompletedProcess(['nft','-f',path],0)
        finally:os.unlink(path)
        if result.returncode or not self.guard_exists():raise Refused('GUARD-INSTALL-FAILED')
    def schedule_release(self,generation):
        """Release only this generation's element; never delete a later replacement table."""
        # A read/check followed by table deletion races with guard replacement.
        # Unique set identity makes this single nft mutation harmless after any
        # replacement. The kernel timeout still works if this process is lost.
        script=('sleep %d; nft delete element inet %s blocked_lan_%s \'{ "br-lan" }\' 2>/dev/null || :'
                %(GUARD_RELEASE_SECONDS,TABLE,generation))
        try:subprocess.Popen(['sh','-c',script],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        except OSError:raise Refused('GUARD-RELEASE-ARM-FAILED') from None
    def rst_off(self):
        """The optional active TCP reset table (flow_reset.py) goes away when the pair is released; best effort, never raises."""
        try:
            import flow_reset
            def execute(argv):
                try:
                    done=subprocess.run(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=flow_reset.RST_TIMEOUT)
                except subprocess.TimeoutExpired:return 124,'',True
                except FileNotFoundError:return 127,'',False
                return done.returncode,done.stdout.decode('utf8','replace'),False
            def log(line):
                subprocess.run(['logger','-t','homensai-vpn',line[:400]],timeout=5,check=False,
                               stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            return flow_reset.remove({'exec':execute,'log':log})
        except Exception:return 'failed'
    @drops_view
    def unguard(self):
        if self.guard_exists():command(['nft','delete','table','inet',TABLE])
        if self.guard_exists():raise Refused('GUARD-RELEASE-UNCONFIRMED')
        self.rst_off()
        self.dns_dual_off()  # the pair is released: no DNS-through-both-tunnels snippet stays behind
    def writer_unresolved(self):
        """a12-40 (R2-01 parity with lua/backend.lua B.writer_unresolved): True while a policy writer recorded by the Lua backend
        (PERSIST/writer-pending.json, RUNTIME/writer-unresolved) of this boot may still run. A record or marker that cannot be read
        back is never read as 'no writer'; a finished writer (its status file exists) and a record of another boot are not unresolved."""
        import writer_alarm
        try:found=writer_alarm.inspect(PERSIST,RUNTIME)
        except Exception:return True
        if found is None:return False
        status=found['status']
        return bool(found['damaged']) or status is None or not os.path.lexists(str(status))
    def devices(self):
        devices=[]
        for p in inventory()['profiles']:
            if not p.get('interface') or p.get('administrative_state')=='disabled':continue
            try:
                s=json.loads(command(['ubus','call','network.interface.'+p['interface'],'status']))
                if not isinstance(s,dict):raise ValueError('status')
            except (OSError,ValueError,subprocess.SubprocessError):
                raise Refused('GUARD-DEVICE-UNVERIFIED') from None
            if s.get('up') and s.get('l3_device'):devices.append(s['l3_device'])
        return devices
    def flow_reset(self,old_id,new_id):
        """Drop the LAN flows still NATed to the channel left (flow_reset.py); bounded, never a switch failure."""
        import flow_reset
        config=flow_reset.read_config()
        if not flow_reset.enabled(config):return {'code':flow_reset.OFF,'deleted':0}
        profiles=inventory()['profiles']
        def status(identifier):
            profile=next((p for p in profiles if p.get('id')==identifier and p.get('interface')),None)
            if profile is None:return None
            try:value=json.loads(command(['ubus','call','network.interface.'+profile['interface'],'status']))
            except (OSError,ValueError,subprocess.SubprocessError):return None
            return value if isinstance(value,dict) else None
        def log(line):
            subprocess.run(['logger','-t','homensai-vpn',line[:400]],timeout=5,check=False,
                           stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        return flow_reset.run({'config':config,'old_status':status(old_id),'new_status':status(new_id),
                               'exec':flow_reset.execute,'log':log,
                               # expert opt-in active reset (option flow_reset_rst '1'); one bounded nft batch
                               'rst':lambda script:flow_reset.execute_rst(script,RUNTIME)})
    def recovery_ready(self,identifier,settings):
        from recovery_settings import normalized,stable_success,stable_seconds
        from failure_diagnosis import resolve_pair,scoped_samples
        from observation_freshness import valid_for,settle_for
        policy=normalized(settings)
        status=read_json(RUNTIME/'status.json',{})
        age=valid_for(settings)
        pair=resolve_pair(status,settings,time.time(),age,settle_for(settings))
        row=next((pair[role] for role in ('source','target') if pair[role] and pair[role]['id']==identifier),None)
        return (pair['coordination']['state']=='READY' and row is not None
                and stable_success(scoped_samples(status.get('samples',[]),row),identifier,policy['primary_successes'],stable_seconds(settings,policy),time.time(),age)
                and self.health(identifier) is True)
    def recheck(self,identifier,seconds):
        """The late-switch recheck (pair_auto.late_recheck): one probe with a short wait. True only when the source
        passes DNS + 2 of 3 HTTPS now; False otherwise (a timeout or error never stops a failover)."""
        profile=next((p for p in inventory()['profiles'] if p['id']==identifier),None)
        if not profile or not profile.get('interface'):return False
        result=probe(profile,seconds)
        return result.get('code') is None and result.get('dns_ok') is True and type(result.get('https_success')) is int and result['https_success']>=2
    def profile_known(self,identifier):
        """Lanes step 3b: the lane check needs the profile in Auto's list (inventory) with an interface."""
        return any(p.get('id')==identifier and p.get('interface') for p in inventory()['profiles'])
    def health(self,identifier):
        last=self.__dict__.setdefault('last_health',{})  # a12-69 (Lua backend.health): the last answer, for a timed out server change's note
        profile=next((p for p in inventory()['profiles'] if p['id']==identifier),None)
        if not profile or not profile.get('interface'):
            last[identifier]={'code':'PROFILE-INACTIVE'};return False
        result=probe(profile)
        hs=result.get('https_success',0)
        last[identifier]={'code':result.get('code'),'dns_ok':result.get('dns_ok') is True,'https':hs if type(hs) is int else 0}
        if result.get('code') is None and result.get('dns_ok') is True and result.get('https_success',0)>=2:return True
        if result.get('code') in ('VPN-001','VPN-003','DNS-001','PROFILE-INACTIVE'):return False
        return None


def reset_old_flows(backend,journal,new_role):
    """After a verified move to journal[new_role] (COMMITTED, or ROLLED-BACK after a restore): drop the LAN flows still
    NATed to the other channel (flow_reset.py). A backend without flow_reset (tests) or any failure only returns a code;
    the switch itself is already complete and is never failed or undone by this step. Twin: transaction.reset_old_flows."""
    try:
        reset=getattr(backend,'flow_reset',None)
        if not callable(reset) or new_role not in ('source','target'):return None
        old_role='target' if new_role=='source' else 'source'
        # a12-19 B: the LAN flows of an own boot carry on the channel just left are live: never cut them (pair_own.flow_reset_carried)
        from pair_own import flow_reset_carried
        if flow_reset_carried(journal.get(old_role)) is True:return 'FLOW-RESET-CARRIED'
        result=reset(journal.get(old_role),journal.get(new_role))
        return result.get('code') if isinstance(result,dict) else None
    except Exception:  # noqa: BLE001 - a completed switch must never fail here
        return 'FLOW-RESET-FAILED'


def guard_if_devices(backend):
    """a12-40 (Nano round 9, finish-held-guard-empty / boot-committed-guard-empty): the VPN-only guard on the tunnels that are up. With
    no tunnel device (guard() refuses an empty list: UNSAFE-GUARD-DEVICE) there is nothing to guard: logged, no guard, no raise (the
    HELD-ON-RESERVE journal of the boot recovery does the same). Lua: transaction.guard_if_devices."""
    try:devices=backend.devices()
    except (Refused,OSError,ValueError,subprocess.SubprocessError):devices=None
    if devices:backend.guard(devices);return True
    from pair_auto import _log
    _log('GUARD-DEVICE-UNAVAILABLE: the held journal is written without the VPN-only guard (no tunnel device is up)')
    return False


LIVE_CLOSE_REASON='ROLLBACK-CLOSED-ON-LIVE-CHANNEL'


def _list_text(values):
    if not isinstance(values,list):return str(values)
    return (','.join(str(x) for x in values[:12])+(',...' if len(values)>12 else ''))[:200]


def identity_close(backend,journal,context,restore_order,reason,live_order,live_hash):
    """a12-65 B2 (private/fix-a1265/B-DIAG.ru.md B2): the rollback of an interrupted switch refused POLICY-IDENTITY-CHANGED (GL rebuilt
    the route policy: a new policy hash) on every try, then ROLLBACK-GIVEN-UP for hours, while the kernel already carried the LAN on a
    pair member. That refusal first asks the kernel: attested on the channel the rollback restores (the role of restore_order), or - for
    a RETURN (destination 'source') - on the primary with a healthy live probe, the journal is closed there (ROLLED-BACK, reason
    ROLLBACK-CLOSED-ON-LIVE-CHANNEL, restored_order = that channel's order); nothing is written to UCI or the kernel, the VPN-only guard
    follows the up tunnels (never released). One line ROLLBACK-IDENTITY-DIFF names what differed. True when closed. Lua: rollback.identity_close"""
    try:
        from pair_policy import role
        safe_log('ROLLBACK-IDENTITY-DIFF: %s of %s in %s: journal hash %s live %s; live order [%s]; before [%s]; after [%s]'
                 %(reason,journal.get('tx'),journal.get('phase'),str(journal.get('hash'))[:12],str(live_hash)[:12],
                   _list_text(live_order),_list_text(journal.get('before')),_list_text(journal.get('after'))))
        if journal.get('phase') not in ('ARMED','APPLYING','WAIT-CLIENT','RESTORING') or context is None:return False
        try:proof=restore_attest(backend,restore_ready(backend,journal))  # Nano 71b: GL busy is no blocker where the direct write is plannable
        except Exception:return False  # noqa: BLE001
        if not isinstance(proof,dict) or proof.get('verified') is not True or proof.get('role') not in ('source','target'):return False
        # Nano 71b X2: GL's busy worker may still be rewriting the policy - the proof counts only when the live order is the one the refusal read
        try:
            order_now,hash_now=backend.order()
            if hash_now!=live_hash or list(order_now)!=list(live_order):return False
        except Exception:return False  # noqa: BLE001
        wanted=role(context,restore_order)
        order=None
        # Nano X1 (review of -65 B): the channel the journal is closed on must pass its live probe too, else the refusal stays (give_up
        # and its live_rescue then move the LAN onto the proven other channel)
        if proof['role']==wanted and backend.health(journal[proof['role']]) is True:order=restore_order
        elif proof['role']=='source' and context.get('destination_role')=='source' and backend.health(journal['source']) is True:order=context['primary_order']
        if order is None:return False
        journal.update(phase='ROLLED-BACK',reason=LIVE_CLOSE_REASON,finished=time.time(),restored_order=list(order),kernel_policy_verified=True,
                       rollback_failures=0,rollback_package=recovery_package())
        journal_write(journal)
        try:guard_if_devices(backend)
        except Exception:pass  # noqa: BLE001
        # Nano X4 (review of -65, fixed in -66): the LAN flows still NATed to the channel left end now, as after a rollback and a live
        # rescue (a code, never a failure). Lua: rollback.identity_close
        try:reset_old_flows(backend,journal,proof['role'])
        except Exception:pass  # noqa: BLE001
        safe_log('%s: %s of %s: the route policy changed (POLICY-IDENTITY-CHANGED) but the kernel is attested on the %s %s; journal closed '
                 'ROLLED-BACK there, nothing written, VPN-only guard kept'%(LIVE_CLOSE_REASON,reason,journal.get('tx'),
                                                                          'primary' if proof['role']=='source' else 'reserve',journal.get(proof['role'])))
        try:
            fields=pair_event_fields(journal,completed=True,outcome='restored',restoring=True)
            publish(dict(fields,state='ROLLED-BACK',reason=LIVE_CLOSE_REASON,source=journal['source'],target=journal['target'],
                         proof_scope=journal.get('proof_scope','router-probed-ipv4'),kernel_proof=proof,original_restored=False,blockers=['POLICY-IDENTITY-CHANGED']))
        except Exception:pass  # noqa: BLE001
        return True
    except Exception:return False  # noqa: BLE001


@drops_view
def rollback(backend,journal,reason,restore_order=None):
    restore_started=time.time()  # page countdown: a planned return is a switch too
    # R2-01 (a12-40, parity with lua/rollback.lua): never restore while a dispatched policy writer may still run
    writer_unresolved=getattr(backend,'writer_unresolved',None)
    if callable(writer_unresolved) and writer_unresolved() is True:raise Refused('WRITER-UNRESOLVED')
    bind_policy_context(backend,journal)
    if (journal.get('activation_reapply') is True and journal.get('before')==journal.get('after')
            and journal.get('phase') in ('ARMED','APPLYING','RESTORING')
            and journal.get('confirmed') is None and journal.get('kernel_confirmed') is None
            and journal.get('kernel_before_verified') is False):
        from pair_auto import intent,read_state
        if intent().get('mode')=='off':
            from activation_recovery import finalize
            finalize(backend,read_state(),journal,allow_stopping=True)
            return
    restore_fingerprint=None;resume_check=None;recovery_revision=None
    if (journal.get('pair_transition') is not None and journal.get('rtp_dispatched') is False
            and journal.get('phase') in ('ARMED','APPLYING','WAIT-CLIENT','RESTORING')):
        # The kernel may now be foreign. Undo only our UCI ordering; never invoke RTP when
        # this transaction did not dispatch it. Restore the bounded own guard, not the foreign graph.
        order,fingerprint=backend.order()
        if fingerprint!=journal['hash'] or order not in (journal['before'],journal['after']):
            abandon(backend,journal,'EXTERNAL-POLICY-CHANGE')
            raise Refused('EXTERNAL-POLICY-CHANGE-RELEASED')
        if order!=journal['before']:backend.reorder(journal['before'])
        # Power cut (POWER-CUT-INTEGRITY-2026-10-31.ru.md; T2, trace conformance 04.11.2026: the Python twin had not got
        # it): the vendor rebuilt the kernel at boot from the MOVED UCI order, so undoing UCI alone would leave the traffic
        # on the reserve while UCI and this journal say primary. When the kernel is no longer the one recorded before our
        # move, the vendor's own reload from the restored UCI makes it follow again. Best effort: a failure keeps the
        # journal ROLLED-BACK with kernel_policy_verified=False and the loop's attestation blocks. Only in the recovery
        # (a power cut is where the boot rebuilt it): inside a running pass this transaction wrote no kernel, a changed
        # graph there is foreign and stays (test_pair_review_regressions). Lua: rollback.lua.
        before_fingerprint=journal.get('kernel_before_fingerprint')
        if (reason=='SUPERVISOR-RECOVERY' and isinstance(before_fingerprint,str) and re.fullmatch('[a-f0-9]{64}',before_fingerprint)
                and backend.kernel_fingerprint()!=before_fingerprint):
            try:backend.apply()
            except (Refused,OSError,ValueError,subprocess.SubprocessError):pass
        devices=backend.devices()
        if devices:backend.guard(devices)
        journal.update(phase='ROLLED-BACK',reason=reason,finished=time.time(),restore_before_order=list(order),restore_before_verified=False,
                       restored_order=list(journal['before']),kernel_policy_verified=False)
        journal_write(journal)
        fields=pair_event_fields(journal,completed=True,outcome='refused',restoring=True)
        publish(dict(fields,state='ROLLED-BACK',reason=reason,source=journal['source'],target=journal['target'],
                     proof_scope=journal.get('proof_scope','router-probed-ipv4'),blockers=[journal['failure_code']] if journal.get('failure_code') else [],
                     original_restored=False,transition_source=journal.get('transition_source','unknown')))
        return
    if journal.get('pair_transition') is not None:
        from pair_policy import metadata
        try:pair_context=metadata(journal)
        except (ValueError,TypeError,KeyError):raise Refused('JOURNAL-INTEGRITY-FAILED') from None
        from rollback_recovery import vendor_rebuild_applies,rebuild
        if vendor_rebuild_applies(backend,journal):
            # Our own worker died inside the vendor rebuild: finish it or refuse.
            return rebuild(backend,journal,reason,restore_order or journal.get('restore_target_order') or journal['before'])
        restore_order=restore_order or journal.get('restore_target_order') or journal['before']
        if restore_order not in (journal['before'],pair_context['primary_order'],pair_context['session_order']):
            raise Refused('POLICY-IDENTITY-CHANGED')
        live_order,live_hash=backend.order()
        if live_hash!=journal['hash']:
            if identity_close(backend,journal,pair_context,restore_order,reason,live_order,live_hash):return  # a12-65 B2
            raise Refused('POLICY-IDENTITY-CHANGED')
        known_order=live_order in (journal['before'],journal['after'],journal.get('restored_order'),journal.get('restore_target_order'))
        from rollback_recovery import vendor_settled
        ready=direct_ready(backend,journal)
        if not ready:vendor_settled(backend)  # a moving vendor graph is a transient, not a reason to give up (a12-71: no wait when the direct write is plannable)
        kernel_before=restore_attest(backend,ready)
        pending_step=journal.get('phase')=='RESTORING' and 'restore_order_step' in journal
        if pending_step:
            from rollback_recovery import order_allowed
            if not order_allowed(journal,live_order):raise Refused('POLICY-IDENTITY-CHANGED')
            same_graph=kernel_before.get('kernel_fingerprint')==journal.get('restore_kernel_fingerprint')
            # The graph may have moved because our own kernel writer ran (rtp2, or the fast iptables-restore during the
            # forward step or the restore). It is accepted only when it already proves the recorded restore target.
            if not same_graph and not (kernel_before.get('verified') is True and live_order==journal.get('restore_target_order')
                                       and (journal.get('restore_rtp_dispatched') is True or journal.get('rtp_dispatched') is True)):raise Refused('KERNEL-POLICY-UNVERIFIED')
        if (pending_step and same_graph or not known_order
                or not (kernel_before.get('verified') is True or kernel_before.get('repairable_missing') is True)):
            from rollback_recovery import authorize,promote_forward
            if journal.get('phase') in ('APPLYING','WAIT-CLIENT'):
                resume_check,recovery_revision=promote_forward(backend,journal,restore_order)
            else:resume_check,recovery_revision=authorize(backend,journal)
        restore_fingerprint=kernel_before.get('kernel_fingerprint')
        if not isinstance(restore_fingerprint,str) or not re.fullmatch('[a-f0-9]{64}',restore_fingerprint):raise Refused('KERNEL-POLICY-UNVERIFIED')
        if resume_check is not None and restore_fingerprint!=journal['restore_kernel_fingerprint']:raise Refused('KERNEL-POLICY-UNVERIFIED')
        if backend.kernel_fingerprint()!=restore_fingerprint:raise Refused('KERNEL-POLICY-UNVERIFIED')
        if backend.order()!=(live_order,live_hash):raise Refused('POLICY-IDENTITY-CHANGED')
        if resume_check is None:
            journal.update(restore_before_order=list(live_order),restore_before_verified=kernel_before.get('verified') is True)
            for key in ('restore_order_step','restore_proof_source','restore_order_origin','restore_rtp_dispatched'):journal.pop(key,None)
        if journal.get('phase')=='ARMED' and not journal.get('pid') and restore_order==journal['before'] and backend.order()==(journal['before'],journal['hash']):
            journal.update(phase='ROLLED-BACK',reason=reason,finished=time.time(),restored_order=list(restore_order))
            journal_write(journal);return
        journal.update(restore_target_order=list(restore_order),phase='RESTORING',restore_kernel_fingerprint=restore_fingerprint)
        journal_write(journal)  # Recovery resumes the recorded target, never an invented historical before.
        fields=pair_event_fields(journal,restoring=True,restore_order=restore_order)
        publish(dict(fields,state='RESTORING',reason=reason,source=journal['source'],target=journal['target'],proof_scope=journal.get('proof_scope','router-probed-ipv4')))
    elif restore_order is not None and restore_order!=journal['before']:
        raise Refused('POLICY-IDENTITY-CHANGED')
    restore_order=restore_order or journal['before']
    note_phase(journal,'RESTORING')
    if journal.get('phase')=='ARMED' and not journal.get('pid') and backend.order()==(journal['before'],journal['hash']):
        journal.update(phase='ROLLED-BACK',reason=reason,finished=time.time());journal_write(journal);return
    rollback_guard(backend,reason)
    def restore_check():
        if restore_fingerprint is None:return
        if resume_check is not None:resume_check()
        if backend.order()[1]!=journal['hash'] or backend.kernel_fingerprint()!=restore_fingerprint:
            raise Refused('KERNEL-POLICY-UNVERIFIED')
    def restore_command(args,timeout=5):
        restore_check()
        if restore_fingerprint is not None:
            from rollback_recovery import record_step
            record_step(backend,journal,args)
            restore_check()
        if args[0] in ('/usr/bin/rtp2.sh','iptables-restore'):  # both write the kernel graph (fast path: iptables-restore)
            journal['restore_rtp_dispatched']=True;journal_write(journal)
        return (forward_dispatch(args,recovery_revision,timeout=timeout) if recovery_revision is not None
                else command(args,timeout=timeout))
    order,fingerprint=backend.order()
    if fingerprint!=journal['hash'] or resume_check is None and order not in (journal['before'],journal['after'],journal.get('restored_order'),journal.get('restore_target_order')):
        abandon(backend,journal,'EXTERNAL-POLICY-CHANGE')
        raise Refused('EXTERNAL-POLICY-CHANGE-RELEASED')
    if restore_fingerprint is not None:
        restore_check()
        if order!=restore_order:backend.reorder(restore_order,before_write=restore_check,write_command=restore_command)
        elif resume_check is not None and journal.get('restore_order_step') is not None:
            # A killed writer may have finished its last UCI move but not the
            # commit. Only a new recorded step authorizes this repeat commit.
            restore_command(['uci','commit','route_policy'])
        restore_check()
        pair_apply(backend,journal,restore_command)
    else:
        if order!=restore_order:backend.reorder(restore_order)
        pair_apply(backend,journal)
    order,fingerprint=backend.order()
    if order!=restore_order or fingerprint!=journal['hash']:
        # Never keep LAN traffic closed: fall back to the VPN-only guard and report the unverified state.
        try:backend.guard(backend.devices())
        except (Refused,OSError,subprocess.SubprocessError):pass
        raise Refused('ROLLBACK-UNVERIFIED')
    if journal.get('pair_transition') is not None:
        from pair_policy import role
        from rollback_recovery import settled
        # T3 (trace conformance 04.11.2026): a reserve that is simply not connected says nothing about the route back to
        # the primary. diagnostic() answers RESERVE-NOT-CONNECTED without a selection, so the proof of a return was refused
        # with the kernel already on the primary: the journal stayed RESTORING, ROLLBACK-UNVERIFIED, then ROLLBACK-GIVEN-UP
        # (and settled() kept the LAN blocked for its whole wait). attest_policy() without a selection tolerates exactly
        # this blocker, as it does for the proof before the return. Lua: rollback.lua.
        tolerated='RESERVE-NOT-CONNECTED' if role(pair_context,restore_order)=='source' else None
        blockers,current=settled(backend,tolerated=tolerated,fast_used=fast_used(backend))  # after a reboot/restart the pair needs ~30 s to settle
        if blockers and current:
            import switch_nowait
            if switch_nowait.restore_tolerated(blockers,True,fast_used(backend)):blockers=[]  # a12-71 (B2): GL busy after the direct write
        proof=backend.attest_policy(current) if not blockers and current else backend.attest_policy() if blockers==[tolerated] else {}
        if proof.get('verified') is not True or proof.get('role')!=role(pair_context,restore_order):
            backend.guard(backend.devices())
            raise Refused('ROLLBACK-UNVERIFIED')
    journal.update(phase='ROLLED-BACK',reason=reason,finished=time.time())
    if journal.get('pair_transition') is not None:journal['restored_order']=list(restore_order)
    journal_write(journal)
    if reason=='PRIMARY-STABLY-RECOVERED' or journal.get('manual_request_id'):
        from switch_timing import record as record_switch_time
        record_switch_time(PERSIST,journal['finished']-restore_started)
    # Retain the VPN-only guard during the experiment. INPUT/LAN management is unaffected.
    backend.guard(backend.devices())
    # The traffic is back on the restored channel: end the LAN flows still NATed to the channel just left.
    try:restored_role=role(pair_context,restore_order) if journal.get('pair_transition') is not None else 'source'
    except Exception:restored_role=None  # noqa: BLE001 - verified above; no guess, no reset
    reset_old_flows(backend,journal,restored_role)
    if journal.get('pair_transition') is not None:
        fields=pair_event_fields(journal,completed=True,outcome='restored',restoring=True)
        value=dict(fields,state='RESTORING' if reason in ('PAIR-STOPPED','SERVICE-STOPPED','SUPERVISOR-RECOVERY') else 'ROLLED-BACK',reason=reason,source=journal['source'],target=journal['target'],
                   proof_scope=journal.get('proof_scope','router-probed-ipv4'),kernel_proof=proof,
                   original_restored=restore_order==pair_context['session_order'])
        if reason=='TRANSACTION-FAILED':
            value.update(transition_source=journal.get('transition_source','unknown'),manual=journal.get('manual_request_id') is not None,
                         blockers=[journal['failure_code']] if journal.get('failure_code') else [])
        publish(value)


def rollback_guard(backend,reason=None):
    """The guard of the restore step. boot-B/P2 (plug data alpha12-10 P2a/P2b): with an own carry of this boot on an up pair tunnel
    (pair.own_vpn_guard: the LAN carried by our rule over that tunnel) the guard is VPN-only on the up tunnels - the self-releasing
    full block (nft forward hook, priority -310, before our iptables chains) dropped the carried LAN for the whole restore and
    settle wait. Otherwise (and with no device) the full block as before. a12-47 (d) (owner decision 17.11.2026: internet before
    fail-closed here): the restore of the owner's Stop with Auto off (reason PAIR-STOPPED, pair_auto.stop_quick on the session
    record) keeps no full LAN block: VPN-only on the up tunnels, with none no new block. Lua: rollback.lua."""
    from pair_auto import own_vpn_guard,stop_quick,read_state
    stop=False
    if reason=='PAIR-STOPPED':
        try:stop=stop_quick(read_state()) is True
        except Exception:stop=False  # noqa: BLE001 - any doubt: the guard as before
    if stop or own_vpn_guard(backend):
        try:devices=backend.devices()
        except (Refused,OSError,ValueError,subprocess.SubprocessError):devices=None
        if devices:
            backend.guard(devices);return
        if stop:return
    backend.guard()


def recovery_package():
    from agent import VERSION
    return VERSION


def count_failure(journal):
    journal['rollback_failures']=int(journal.get('rollback_failures',0) or 0)+1
    journal['rollback_package']=recovery_package()
    try:journal_write(journal)
    except (OSError,ValueError):pass


def rollback_counted(backend,journal,reason):
    """rollback() that remembers each failure in the journal, so repeated failures end in give_up() instead of a loop."""
    try:return rollback(backend,journal,reason)
    except Exception:
        count_failure(journal)
        raise


# A power cut during a switch: right after boot the vendor still rebuilds the firewall and the tunnels, so the kernel
# graph changes under the recovery rollback. Within the first BOOT_SETTLE_UPTIME seconds of uptime these failures are
# not counted: wait and retry (ROLLBACK-BOOT-RETRY in the log). Same as auto.lua boot_rollback.
# 01.11.2026 (BOOT-RECOVERY-2026-11-01.ru.md): the wait was 20 s; every retry begins with the rollback's own
# vendor_settled() (quiet GL workers, two equal kernel fingerprints, bounded), so the fixed pause only added time.
BOOT_SETTLE_UPTIME=600
BOOT_RETRY_WAIT=5
BOOT_RETRY_CODES=('KERNEL-POLICY-UNVERIFIED','ROLLBACK-UNVERIFIED')


QUEUED_SEEN=[None]  # the queued owner click this supervisor last woke for


def queued_click():
    """A QUEUED owner click that has not ended a pause yet, or None. Each row ends one pause (review 04.11.2026, finding 4):
    a pass that fails before pair_manual.consume leaves the row QUEUED, and a pause cut short by it every time was no pause
    at all, a pass right after the other (Python) or five a second (Lua) until the click was gone. Lua: auto.queued_click."""
    try:row=read_json(RUNTIME/'pair-manual-control.json',{})
    except (OSError,ValueError):return None
    if not isinstance(row,dict) or row.get('state')!='QUEUED':return None
    key=(row.get('id'),row.get('requested'))
    if key==QUEUED_SEEN[0]:return None
    QUEUED_SEEN[0]=key
    return row


def failed_pass_rest(seconds):
    """The pause after a failed pass: up to 15 s, so Stop and a new queued owner click end it (Lua: auto.nap)."""
    end=time.monotonic()+seconds
    while not STOP:
        left=end-time.monotonic()
        if left<=0:return
        if queued_click() is not None:return
        time.sleep(min(.2,left))


# a12-44 (MT3000 plug -43, cycle 8960 P2.3, 17.11.2026): a command of the boot rollback that timed out or failed at the OS level
# (subprocess.TimeoutExpired under load, OSError) was not a retry code: counted at once, 'rollback failed at 208 s', the supervisor
# raised and died (RESTART-PROCESS at 214 s), and the respawn spent the second failure at the end of the window: ROLLBACK-GIVEN-UP.
# Inside the boot window such a failure is a transient like the moving vendor graph: ROLLBACK-BOOT-RETRY: ROLLBACK-TRANSIENT.
BOOT_TRANSIENT_CODE='ROLLBACK-TRANSIENT'


def boot_code(error):
    """The code of a failed boot rollback, for the log and the retry decision (Lua: auto.boot_code)."""
    if isinstance(error,(Refused,ValueError)) and error.args:return str(error.args[0])
    if isinstance(error,(OSError,subprocess.SubprocessError)):return BOOT_TRANSIENT_CODE
    return 'NATIVE-SYSTEM-001'


def boot_rollback(backend,journal,uptime=time.monotonic,sleep=time.sleep):
    while True:
        try:return rollback(backend,journal,'SUPERVISOR-RECOVERY')
        except Exception as error:
            code=boot_code(error)
            if code not in BOOT_RETRY_CODES+(BOOT_TRANSIENT_CODE,) or STOP or uptime()+BOOT_RETRY_WAIT>=BOOT_SETTLE_UPTIME:
                count_failure(journal)
                raise
            from pair_auto import _log
            _log('ROLLBACK-BOOT-RETRY: '+code)
            sleep(BOOT_RETRY_WAIT)


# a12-44: a failed boot rollback no longer ends the process (procd respawn). The supervisor waits RESPAWN_RETRY_WAIT s (Stop ends
# the wait) and runs the boot rollback again in this process, until the bounded budget (ROLLBACK_FAILURE_LIMIT) is spent; then
# give_up() holds the safe state (VPN-only guard, Auto off) with its own slow retries and the owner's Start/Stop as the way out.
RESPAWN_RETRY_WAIT=15
# give_up(): bounded slow retries of the rollback with backoff (~35 min in all), then only the owner's command or the operator.
GIVE_UP_RETRY_WAITS=(60,120,240,480,600,600)
# a12-65 B2: after those retries the give-up no longer goes quiet for ever: the rollback (with identity_close) is tried again every
# GIVE_UP_SLOW_EVERY s while the journal stays interrupted; one line ROLLBACK-GIVE-UP-SLOW when that phase begins. Guard kept, Auto off,
# the owner's Start or Stop ends it at once. A safety recovery, so no owner setting. Lua: rollback.GIVE_UP_SLOW_EVERY
GIVE_UP_SLOW_EVERY=600
GIVE_UP_SLOW_CODE='ROLLBACK-GIVE-UP-SLOW'
# The owner's Start or Stop while ROLLBACK-GIVEN-UP is published (auto_control.owner_recovery_request writes it, RAM).
OWNER_RECOVERY=RUNTIME/'owner-recovery.json'
OWNER_RECOVERY_REASON='OWNER-RECOVERY'
GIVE_UP_RETRIES_FIELD='give_up_retries'  # a12-45: slow retries of give_up() already spent on this journal (survives a restart)


def vpn_device(device,name):
    """a12-65 F3: a lane's l3 device only when it is a VPN tunnel device (wgclientN / ovpnclientN / tunN / wgN), else the interface
    name: the VPN-only guard never allows a non-tunnel device. Lua: backend.vpn_device."""
    return device if isinstance(device,str) and _VPN_DEVICE.fullmatch(device) else name


def safe_log(line):
    """pair_auto._log that never raises (a12-44: the recovery logs its codes; the log never ends the recovery)."""
    try:
        from pair_auto import _log
        _log(line)
    except Exception:pass  # noqa: BLE001


def stop_wait(seconds,poll=None):
    """Sleep up to `seconds`; Stop ends it at once. poll() -> True ends it early. Never raises."""
    end=time.monotonic()+seconds
    while not STOP:
        left=end-time.monotonic()
        if left<=0:return False
        try:
            if poll is not None and poll():return True
        except Exception:pass  # noqa: BLE001
        time.sleep(min(1,left))
    return False


def owner_recovery_request(since):
    """The owner's request (dict) written at or after `since` (wall), or None. Lua: rollback.owner_request."""
    try:row=read_json(OWNER_RECOVERY,None)
    except (OSError,ValueError):return None
    if (not isinstance(row,dict) or row.get('source') not in ('start','stop')
            or type(row.get('time')) not in (int,float) or not math.isfinite(row['time']) or row['time']<since-5):return None
    return row


def owner_release(backend,journal,source):
    """a12-44 (plug -43 cycle 8960): the owner's Start or Stop ends ROLLBACK-GIVEN-UP. The recorded restore could not be proven
    (the graph moved under a pending restore step), so nothing of it is resumed: the owner's own route order of this journal
    (journal['before'], the order before the switch) goes back to UCI, the vendor rebuilds the kernel from it (as at every boot),
    the VPN-only guard stays on the up tunnels, and the journal is closed ROLLED-BACK (reason OWNER-RECOVERY,
    kernel_policy_verified False: the loop's attestation decides as after any unverified rollback). A policy changed by someone
    else is released as before (abandon). Auto stays off; a Start then runs every check of a fresh session. Lua: rollback.owner_release"""
    order,fingerprint=backend.order()
    known=(journal.get('before'),journal.get('after'),journal.get('restored_order'),journal.get('restore_target_order'))
    if fingerprint!=journal.get('hash') or order not in known:
        safe_log('ROLLBACK-OWNER-RECOVERY: owner %s; the route policy was changed outside the app: released (EXTERNAL-POLICY-CHANGE)'%source)
        abandon(backend,journal,'EXTERNAL-POLICY-CHANGE')
        return
    target=list(journal['before'])
    if order!=target:backend.reorder(target)
    applied=True
    try:pair_apply(backend,journal)
    except (Refused,OSError,ValueError,subprocess.SubprocessError):applied=False
    try:devices=backend.devices()
    except (Refused,OSError,ValueError,subprocess.SubprocessError):devices=None
    if devices:
        try:backend.guard(devices)
        except (Refused,OSError,ValueError,subprocess.SubprocessError):pass
    for key in ('restore_order_step','restore_proof_source','restore_order_origin','restore_rtp_dispatched'):journal.pop(key,None)
    journal.update(phase='ROLLED-BACK',reason=OWNER_RECOVERY_REASON,finished=time.time(),restored_order=target,kernel_policy_verified=False,
                   rollback_failures=0,rollback_package=recovery_package())
    journal_write(journal)
    safe_log('ROLLBACK-OWNER-RECOVERY: owner %s ended ROLLBACK-GIVEN-UP: the order before the switch is back in UCI, vendor rebuild %s, '
         'journal ROLLED-BACK, Auto stays off'%(source,'done' if applied else 'failed (the loop attests the kernel)'))
    try:publish({'state':'STOPPED','reason':OWNER_RECOVERY_REASON,'original_restored':False,'source':journal.get('source'),
                 'target':journal.get('target'),'trial':journal.get('trial',False)})
    except Refused:pass


CLEANUP_BOUND_REASON='PAIR-CLEANUP-BOUND'
# a12-53 (X1): the journal field a source-carrier bound close writes (the carrier's id). Lua: rollback.BOUND_CARRY_FIELD
BOUND_CARRY_FIELD='bound_carry'


def release_unready_reserve(backend,journal,restore_order,age=None,carrier='source'):
    """a12-50 (plug -48 P1.1/P10.1, private/AUTO-400S-A1248-20261117.ru.md: LAN back at ~90 s on the own carry over the healthy
    primary, Auto RESUMED only at ~380-430 s: the boot cleanup of a HELD-ON-RESERVE journal waited PAIR-CLEANUP-WAIT
    RESERVE-NOT-CONNECTED ~250 s for the OpenVPN reserve). Called by pair_auto.cleanup only when cleanup_bound_due holds (the own
    carry on the journal's healthy source for CLEANUP_RESERVE_BOUND s, the reserve still not ready). Closes the journal like
    owner_release: the session order goes back to UCI (restore_order: the session's or the primary order of this journal), the vendor
    rebuilds the kernel from it, the VPN-only guard stays on the up tunnels, the journal ROLLED-BACK (reason PAIR-CLEANUP-BOUND,
    kernel_policy_verified False: the next session attests and checks the reserve). A failed apply leaves the journal HELD (False; the
    cleanup retries later). A policy changed by someone else is released as before (abandon). No rollback counter, no abandon on the
    normal path. True = closed.
    a12-53 (X1, private/A1252-X1-REVIEW.ru.md): with carrier='source' GL's order DOES move onto the reserve: the cleanup reaches the bound
    only with reason RESERVE-NOT-CONNECTED, i.e. a session order of the reserve (role target), while the live order is the primary's;
    the reorder + apply rebuild GL's graph reserve-first, onto the reserve that is not connected. The LAN stays on the own carry, which
    is kept until GL's path is proven: the journal names the carrier (bound_carry = the source id) and pair_own keeps the carry against
    the gate and ceiling releases (pair_auto.bound_keeps_carry) and lets it go only onto GL's proven first tunnel (own_release_to_gl).
    a12-52: carrier='target' (pair_auto.cleanup_bound_due CARRY-ON-TARGET): the own carry is on the healthy session target that GL's view
    calls not connected; the restore order (the session order, role target by the same reason; a12-53: checked here) routes to that
    target, so the LAN stays where it is and no bound_carry is written; one line PAIR-CLEANUP-BOUND-TARGET names it. Lua: rollback.release_unready_reserve"""
    writer=getattr(backend,'writer_unresolved',None)
    if callable(writer) and writer() is True:raise Refused('WRITER-UNRESOLVED')
    from pair_policy import metadata
    context=metadata(journal)
    if context is None or journal.get('phase')!='HELD-ON-RESERVE':return False
    target=list(restore_order) if isinstance(restore_order,(list,tuple)) else None
    if target is None or target not in (list(context['session_order']),list(context['primary_order'])):return False
    if carrier=='target':
        # a12-53 (Nano on -53, the role check moved here from pair_auto.cleanup_bound_check): the writer's own precondition, independent
        # of how the journal's reason was written - the order it writes must route to the target carrier, never away from it
        from pair_policy import role
        try:wanted=role(context,target)
        except (ValueError,TypeError,KeyError,AttributeError):wanted=None
        if wanted!='target':
            safe_log('PAIR-CLEANUP-BOUND-RETRY: CARRY-ON-TARGET restore order role=%s does not route to the carrier; the journal stays '
                     'HELD-ON-RESERVE'%wanted)
            return False
    order,fingerprint=backend.order()
    known=(journal.get('before'),journal.get('after'),journal.get('restore_target_order'),journal.get('restored_order'))
    if fingerprint!=journal.get('hash') or order not in known:
        abandon(backend,journal,'EXTERNAL-POLICY-CHANGE')
        raise Refused('EXTERNAL-POLICY-CHANGE-RELEASED')
    try:
        if order!=target:backend.reorder(target)
        pair_apply(backend,journal)
        applied=True
    except (Refused,OSError,ValueError,subprocess.SubprocessError):applied=False
    try:devices=backend.devices()
    except (Refused,OSError,ValueError,subprocess.SubprocessError):devices=None
    if devices:
        try:backend.guard(devices)
        except (Refused,OSError,ValueError,subprocess.SubprocessError):pass
    if not applied:
        safe_log('PAIR-CLEANUP-BOUND-RETRY: the vendor rebuild of the session order failed; the journal stays HELD-ON-RESERVE')
        return False
    for key in ('restore_order_step','restore_proof_source','restore_order_origin','restore_rtp_dispatched'):journal.pop(key,None)
    journal.update(phase='ROLLED-BACK',reason=CLEANUP_BOUND_REASON,finished=time.time(),restored_order=target,kernel_policy_verified=False,
                   rollback_failures=0,rollback_package=recovery_package())
    # a12-53 (X1): the explicit mark of a close that moved GL off the carrier (pair_auto.bound_keeps_carry); never inferred from reason
    if carrier=='target' or not isinstance(journal.get('source'),str) or not journal.get('source'):journal.pop(BOUND_CARRY_FIELD,None)
    else:journal[BOUND_CARRY_FIELD]=journal['source']
    journal_write(journal)
    seconds=int(age) if type(age) in (int,float) and math.isfinite(age) and age>=0 else 0
    if carrier=='target':
        safe_log('PAIR-CLEANUP-BOUND-TARGET: CARRY-ON-TARGET reserve not connected in the vendor view after %d s of own carry on the '
                 'healthy reserve %s; journal closed ROLLED-BACK, the order stays on that live channel, the next session checks it'
                 %(seconds,journal.get('target')))
    else:
        safe_log('PAIR-CLEANUP-BOUND: reserve not ready after %d s of own carry on the healthy primary %s; journal closed ROLLED-BACK, '
                 'the reserve is checked by the next session'%(seconds,journal.get('source')))
    return True


def give_up(backend,journal,code):
    """No more automatic recovery: VPN-only guard (no full block), Auto stopped and not restartable by itself, alarm published."""
    guard='VPN-only; IPv6 forwarded traffic blocked'
    try:backend.guard(backend.devices())
    except (Refused,OSError,ValueError,subprocess.SubprocessError):guard='VPN-only guard could not be confirmed'
    # The stop latch must name the trial that is configured now (the journal may be empty or unreadable), otherwise it would not hold.
    try:trial=backend.policy().get('settings',{}).get('native_trial')
    except (Refused,OSError,ValueError,KeyError,AttributeError,TypeError,subprocess.SubprocessError):trial=None
    trial=trial or journal.get('trial_nonce')
    blockers=[code]
    state={'state':'BLOCKED','blockers':blockers,'alarm':code,'original_restored':False,'source':journal.get('source'),'target':journal.get('target'),'guard':guard}
    # a12-46 (Nano review of -45, X7): the alarm is published before give_up's own latch, so a reader never sees that latch without
    # ROLLBACK-GIVEN-UP (boot_resume.give_up_resume: the owner's resume then ends the give-up instead of being skipped)
    try:publish(dict(state,recovery='owner-start-or-stop'))
    except Refused:pass
    try:stop_latch(trial,origin='give-up')
    except (OSError,ValueError):pass
    if not clear_native_options():blockers.append('AUTO-OPTIONS-NOT-CLEARED')
    # a12-44 (plug -43 cycle 8960): the give-up is no longer for ever. A held interrupted journal gets bounded slow retries of the
    # rollback (GIVE_UP_RETRY_WAITS) and the owner's Start or Stop (OWNER_RECOVERY) ends it at once (owner_release). -> 'RECOVERED'
    # when the journal is closed (by a retry, the owner or the operator), 'STOPPED' on a service stop. Lua: rollback.give_up
    since=time.time()
    # a12-45 (Nano round 12 finding 4, confirmed): the retries already spent on this journal (GIVE_UP_RETRIES_FIELD, written before
    # each try) are not given again by a supervisor restart; a missing or odd value counts 0
    spent=journal.get(GIVE_UP_RETRIES_FIELD)
    spent=spent if type(spent) is int and 0<=spent<=len(GIVE_UP_RETRY_WAITS) else 0
    retries=list(GIVE_UP_RETRY_WAITS[spent:]) if journal.get('phase') in ('ARMED','APPLYING','WAIT-CLIENT','RESTORING') else []
    next_retry=time.monotonic()+retries.pop(0) if retries else None
    interrupted=journal.get('phase') in ('ARMED','APPLYING','WAIT-CLIENT','RESTORING')
    slow=[False]
    def slow_next():  # a12-65 B2: the slow phase after the bounded retries
        if not interrupted:return None
        if not slow[0]:
            slow[0]=True
            safe_log('%s: the %d retries of ROLLBACK-GIVEN-UP are spent; the rollback is tried again every %d s (the journal is closed as soon '
                     'as the kernel is proven on a channel); VPN-only guard kept, Auto off, your Start or Stop ends it at once'
                     %(GIVE_UP_SLOW_CODE,len(GIVE_UP_RETRY_WAITS),GIVE_UP_SLOW_EVERY))
        return time.monotonic()+GIVE_UP_SLOW_EVERY
    if next_retry is None:next_retry=slow_next()
    next_live=time.monotonic()  # a12-65 P0: the live-channel check runs at once, then every GIVE_UP_LIVE_EVERY s
    released=None
    while True:
        row=dict(state,recovery='owner-start-or-stop',retries_left=0 if slow[0] else len(retries)+(1 if next_retry is not None else 0))
        if slow[0] and next_retry is not None:row['slow_retry']=GIVE_UP_SLOW_EVERY
        try:publish(released or row)
        except Refused:atomic_json(STATE,dict(released or state,history_error='HISTORY-001',time=time.time()))
        if STOP:return 'STOPPED'
        # An operator who restored the rules and closed the journal ends the alarm; the supervisor then goes on normally.
        try:
            current=journal_read()
            if not current or current.get('phase')=='ROLLED-BACK':
                give_up_recovered('closed')  # a12-68 (Nano a1268 X2): closed from outside - the record too (the owner's Stop rewrites the latch and wins)
                return 'RECOVERED'
            unreadable=False
        except Refused:current=None;unreadable=True
        if unreadable and released is None and owner_recovery_request(since) is not None:
            # a12-45 (Nano round 12 finding 5, confirmed): the journal became unreadable while ROLLBACK-GIVEN-UP was held; the owner's
            # request was ignored and the owner stayed locked until a manual repair. Without a readable journal nothing of it can be
            # restored, so the request does what the owner's Stop does: our guard goes (GL routes the LAN), Auto stays off (stop latch,
            # options cleared above), the journal stays for the operator (JOURNAL-INTEGRITY-FAILED), the process holds (no respawn
            # that would guard the LAN again).
            try:OWNER_RECOVERY.unlink()
            except OSError:pass
            # a12-46 (Nano review of -45, X10 confirmed): STOPPED only after a confirmed release. A failed unguard keeps
            # ROLLBACK-GIVEN-UP published, so the owner's next Start or Stop leaves a new request and the release is tried again
            # (before, STOPPED with 'release unconfirmed' ended the requests and the guard stayed until a power cycle).
            try:
                backend.unguard()
                released={'state':'STOPPED','reason':OWNER_RECOVERY_REASON,'blockers':['JOURNAL-INTEGRITY-FAILED'],'original_restored':False,
                          'source':journal.get('source'),'target':journal.get('target'),'guard':'released'}
                safe_log('ROLLBACK-OWNER-RECOVERY: owner request with an unreadable journal (JOURNAL-INTEGRITY-FAILED): our guard released, '
                         'Auto stays off, the journal is kept for the operator')
            except (Refused,OSError,ValueError,subprocess.SubprocessError) as error:
                safe_log('ROLLBACK-OWNER-RECOVERY-FAILED: unreadable journal, our guard could not be released (%s); ROLLBACK-GIVEN-UP '
                         'stays, the owner may try again'%boot_code(error))
        request=owner_recovery_request(since) if current else None
        if request is not None:
            try:OWNER_RECOVERY.unlink()
            except OSError:pass
            try:
                owner_release(backend,current,request['source'])
                return 'RECOVERED'
            except Exception as error:  # noqa: BLE001 -- a failed owner recovery keeps the safe state; the owner may try again
                safe_log('ROLLBACK-OWNER-RECOVERY-FAILED: '+boot_code(error))
        elif current and next_retry is not None and time.monotonic()>=next_retry and not maintenance_live():
            if not slow[0]:
                spent+=1;current[GIVE_UP_RETRIES_FIELD]=spent  # a12-45: counted before the try (a12-65: the slow phase adds no count)
                try:journal_write(current)
                except (Refused,OSError,ValueError):pass
            try:
                rollback(backend,current,'SUPERVISOR-RECOVERY')
                safe_log('ROLLBACK-GIVE-UP-RETRY: rollback done; ROLLBACK-GIVEN-UP ended (Auto stays off)')
                give_up_recovered('retry')
                return 'RECOVERED'
            except Exception as error:  # noqa: BLE001 -- not counted: the budget is already spent
                safe_log('ROLLBACK-GIVE-UP-RETRY: '+boot_code(error)+(' (slow phase, next try in %d s)'%GIVE_UP_SLOW_EVERY if slow[0] else ''))
            next_retry=time.monotonic()+retries.pop(0) if retries else slow_next()
        if current and request is None and interrupted and time.monotonic()>=next_live and not maintenance_live():
            next_live=time.monotonic()+GIVE_UP_LIVE_EVERY
            if live_rescue(backend,current):
                give_up_recovered('rescue')
                return 'RECOVERED'  # a12-65 P0: never a dead LAN while a channel is proven
        # a12-65 F3 (C5): the give-up guard keeps the lane tunnels of the configuration (paced, never raises). Lua: rollback.give_up
        repair=getattr(backend,'guard_repair_paced',None)
        if released is None and repair is not None:repair()
        stop_wait(10,lambda:owner_recovery_request(since) is not None)


GIVE_UP_CODE='ROLLBACK-GIVEN-UP'
# a12-65 P0 (private/fix-a1265/SRV-SINGLE-TEST.ru.md a3/a5): the give-up never keeps the LAN dead while a pair channel is proven working
# (kernel attestation + live probe). Lua: rollback.live_rescue (same rule, same lines).
GIVE_UP_LIVE_EVERY=30
# a12-68 (OVPN-FAST-FIX F4; MT3000 22.11 01:32/02:05: the rescue closed the journal, Auto stayed STOPPED until the owner pressed Start):
# a give-up that ends by itself (retry or live rescue) records the latch it ends; the boot/restart resume then presses the owner's
# Start (boot_resume.give_up_resume). Lua: rollback.give_up_recovered (same file, same line).
RECOVERED_MARKER='give-up-recovered.json'
AUTO_RESUME_CODE='ROLLBACK-GIVE-UP-AUTO-RESUME'


def give_up_recovered(how):
    """Never raises."""
    try:
        latch=read_json(PERSIST/'native-stop.json',None)
        at=latch.get('requested') if isinstance(latch,dict) and latch.get('origin')=='give-up' else None
        if isinstance(at,bool) or not isinstance(at,(int,float)) or not math.isfinite(at):return
        atomic_json(PERSIST/RECOVERED_MARKER,{'time':time.time(),'latch':float(at),'how':how})
        safe_log('%s: the give-up ended by itself (%s): a channel works again; Auto comes back on its own when your last word was Start '
                 '(your Stop wins)'%(AUTO_RESUME_CODE,how))
    except Exception:  # noqa: BLE001 -- a record that cannot be written only leaves Auto off (as before)
        pass


LIVE_RESCUE_CODE='ROLLBACK-GIVE-UP-RESCUED'
NO_ROUTE_CODE='ROLLBACK-GIVE-UP-NO-ROUTE'
NO_ROUTE_EVERY=600
_no_route_last={}


def _no_route(journal,why):
    try:
        now=time.monotonic()
        last=_no_route_last
        if last.get('why')==why and last.get('tx')==journal.get('tx') and type(last.get('at')) in (int,float) and now-last['at']<NO_ROUTE_EVERY:return
        last.clear();last.update(why=why,tx=journal.get('tx'),at=now)
        safe_log('%s: %s - no pair channel is proven working for the LAN (journal %s); VPN-only guard kept, the check repeats every %d s; '
                 'your Start or Stop ends the state'%(NO_ROUTE_CODE,why,journal.get('phase'),GIVE_UP_LIVE_EVERY))
    except Exception:pass  # noqa: BLE001


def revive_pair_clients(backend,journal):
    """a12-72c (E3): the pair clients (journal target, then source) that netifd reports stopped are started once per call through
    backend.tunnel_start (no restart of a client that is up or connecting, no UCI write); one log line per started client.
    -> the interfaces started. Never raises. Lua: rollback.revive_pair_clients"""
    started=[]
    try:
        starter=getattr(backend,'tunnel_start',None)
        if not callable(starter):return started
        profiles=inventory()['profiles']
        for role in ('target','source'):
            profile=next((p for p in profiles if isinstance(p,dict) and p.get('id')==journal.get(role)),None)
            if profile is None:continue
            try:done=starter(profile) is True
            except Exception:done=False  # noqa: BLE001
            if done:
                started.append(profile.get('interface'))
                safe_log('PAIR-RECOVERY-REVIVE: client %s started (ROLLBACK-GIVEN-UP: no channel is proven working and this pair client was down)'%profile.get('interface'))
    except Exception:pass  # noqa: BLE001
    return started


def live_rescue(backend,journal):
    """a12-65 P0: in ROLLBACK-GIVEN-UP, when the kernel does not carry the LAN on a channel whose live probe passes, give the first pair
    channel with a passing live probe the known order that routes to it (the journal's before or after, same policy hash), one vendor
    rebuild, and require the kernel attestation; then close the journal there (ROLLED-BACK on a closed order, else HELD-ON-RESERVE
    SOURCE-NOT-VERIFIED). Auto stays off, the VPN-only guard stays. True when closed. Never raises. Lua: rollback.live_rescue"""
    try:
        from pair_policy import metadata,role as policy_role
        if not isinstance(journal,dict) or journal.get('phase') not in ('ARMED','APPLYING','WAIT-CLIENT','RESTORING'):return False
        try:ctx=metadata(journal)
        except (ValueError,TypeError,KeyError):return False
        if ctx is None:return False
        writer=getattr(backend,'writer_unresolved',None)
        if callable(writer) and writer() is True:return False
        ready=restore_ready(backend,journal)  # Nano 71b: the direct write is plannable: GL's busy worker is no blocker of the attestations below
        try:proof=restore_attest(backend,ready)
        except Exception:proof=None  # noqa: BLE001
        carrying=proof.get('role') if isinstance(proof,dict) and proof.get('verified') is True and proof.get('role') in ('source','target') else None
        if carrying is not None and backend.health(journal[carrying]) is True:return False  # the LAN has a proven route
        order,fingerprint=backend.order()
        if fingerprint!=journal['hash'] or order not in (journal['before'],journal['after'],journal.get('restored_order'),journal.get('restore_target_order')):
            _no_route(journal,'POLICY-IDENTITY-CHANGED');return False
        roles=['target'] if carrying=='source' else ['source'] if carrying=='target' else ['source','target']
        for role in roles:
            target=journal['before'] if policy_role(ctx,journal['before'])==role else journal['after'] if policy_role(ctx,journal['after'])==role else None
            if target is None or backend.health(journal[role]) is not True:continue
            try:
                if order!=target:backend.reorder(target)
                pair_apply(backend,journal);applied=True
            except Exception:applied=False  # noqa: BLE001
            try:guard_if_devices(backend)
            except Exception:pass  # noqa: BLE001
            try:after=restore_attest(backend,ready and fast_used(backend))  # Nano 71b X1: GL busy is tolerated after OUR move only when the direct write was used
            except Exception:after=None  # noqa: BLE001
            if not (applied and isinstance(after,dict) and after.get('verified') is True and after.get('role')==role):
                _no_route(journal,'RESCUE-UNPROVEN onto %s%s'%(journal[role],'' if applied else ' (vendor rebuild failed)'));return False
            now=time.time()
            for key in ('restore_order_step','restore_proof_source','restore_order_origin','restore_rtp_dispatched','restore_kernel_fingerprint',
                        'restore_target_order','restore_before_order'):journal.pop(key,None)
            journal.update(kernel_policy_verified=True,rollback_failures=0,rollback_package=recovery_package(),finished=now)
            if target in (journal['before'],ctx['primary_order'],ctx['session_order']):
                journal.update(phase='ROLLED-BACK',reason=LIVE_RESCUE_CODE,restored_order=list(target))
            else:
                journal.update(phase='HELD-ON-RESERVE',reason='SOURCE-NOT-VERIFIED',reserve_healthy=True)
                if journal.get('confirmed') is None:journal['confirmed']=now
            journal_write(journal)
            reset_old_flows(backend,journal,role)  # Nano round 2: the flows NATed to the dead channel go now, as after a rollback
            safe_log('%s: the LAN goes through the working %s %s again (kernel attested, live probe passed); journal %s; Auto stays off, VPN-only guard kept'
                     %(LIVE_RESCUE_CODE,'primary' if role=='source' else 'reserve',journal[role],journal['phase']))
            try:publish({'state':'STOPPED' if role=='source' else 'STOPPED-ON-RESERVE','reason':LIVE_RESCUE_CODE,'source':journal['source'],'target':journal['target'],
                         'original_restored':False,'reserve_healthy':True if role=='target' else None,'trial':journal.get('trial',False),'kernel_proof':after})
            except Exception:pass  # noqa: BLE001
            return True
        # a12-72c (E3, stand 23.11 -72 22:06: the failed switch's rollback left the OpenVPN reserve DOWN and the primary's only server was dead: no
        # channel was proven for 8 min, the LAN stayed dead until the owner's Stop). A pair client that netifd reports stopped is started (the
        # same bounded `ubus ... up` of backend.tunnel_start); the next live check, GIVE_UP_LIVE_EVERY s later, can prove it and move the LAN onto it.
        revive_pair_clients(backend,journal)
        _no_route(journal,'NO-HEALTHY-CHANNEL')
        return False
    except Exception:return False  # noqa: BLE001


# a12-70 (MT3000 22.11.2026 11:06-11:34, the internal design notes): after a hard hang the boot cleanup held the journal on the
# reserve (HELD-ON-RESERVE SOURCE-NOT-VERIFIED) for 28+ min: neither pair tunnel was up (the fast boot does not start them under a
# COMMITTED journal, ensure_devices saw the lane tunnels up, the a12-65 safety net covered RESERVE-NOT-CONNECTED only), the owner's Stop
# could not return to a primary that was never started, the Start was refused NOT-SETTLED and the LAN had no internet. The bounded end of
# such a hold (pair_auto.recovery_fallback, after HOLD_FALLBACK_BOUND s): the first pair channel the kernel can be proven on with a passing
# live probe - the channel the kernel already carries first (no move), then the primary, then the reserve - gets the known order that
# routes to it (the session's, the primary's, the journal's before or after; same policy hash), one vendor rebuild only when the order or
# the carrier differs, and the kernel must attest it. An order of the journal's own policy (before, primary, session) closes the journal
# ROLLED-BACK there (reason PAIR-RECOVERY-FALLBACK, restored_order, recovery_fallback = the role) and the session ends by the usual cleanup
# (clients kept); the reserve order of a primary-first session cannot be a closed order (pair_policy.metadata), so that journal stays
# HELD-ON-RESERVE (recovery_fallback='target') and the session hands it over (the next Start adopts the proven reserve). Nothing proven:
# nothing is written and the VPN-only guard stays. -> (role, closed) or (None, False). Never raises. Lua: rollback.hold_fallback
HOLD_FALLBACK_CODE='PAIR-RECOVERY-FALLBACK'


# a12-70 Codex H1 (review 22.11; Lua: rollback.hold_fallback): every path after a kernel change ends through one journaled completion -
# the proven move is written as a copy of the journal (the caller's dict changes only after the write succeeded); a failed journal write,
# an unproven move or any error after the first kernel change restores the confirmed held state (hold_fallback_restore: the held UCI
# order, the vendor rebuild and the VPN-only guard, and the kernel attested even when the UCI order already matches). a12-71 OP-M2: a failed
# journal write after a PROVEN move is the exception - the kernel stays on the proven channel (RAM journal: journal_ram_keep)
def hold_fallback(backend,journal,session_order=None):
    st={'touched':False,'journaled':False,'proven':False,'start':None,'start_role':None}
    try:
        return _hold_fallback(backend,journal,session_order,st)
    except Exception as err:  # noqa: BLE001
        if st['journaled']:return st['result']  # written: the journal on flash is the truth, never undone here
        safe_log('%s: the fallback stopped on an error (%s)%s'%(HOLD_FALLBACK_CODE,err,'; the confirmed held state is restored' if st['touched'] else ''))
        if st['touched'] and not st['proven'] and st['start'] is not None:hold_fallback_restore(backend,journal,st['start'],st['start_role'])
        return None,False


def _hold_fallback(backend,journal,session_order,st):
    from pair_policy import metadata,role as policy_role
    if not isinstance(journal,dict) or journal.get('phase')!='HELD-ON-RESERVE':return None,False
    try:ctx=metadata(journal)
    except (ValueError,TypeError,KeyError):return None,False
    if ctx is None:return None,False
    writer=getattr(backend,'writer_unresolved',None)
    if callable(writer) and writer() is True:return None,False
    order,fingerprint=backend.order()
    if fingerprint!=journal['hash'] or order not in (journal['before'],journal['after'],journal.get('restored_order'),journal.get('restore_target_order')):
        return None,False
    ready=restore_ready(backend,journal)  # Nano 71b: the direct write is plannable: GL's busy worker is no blocker of the attestations here
    try:proof=restore_attest(backend,ready)
    except Exception:proof=None  # noqa: BLE001
    carrying=proof.get('role') if isinstance(proof,dict) and proof.get('verified') is True and proof.get('role') in ('source','target') else None
    roles=([carrying] if carrying else [])+[r for r in ('source','target') if r!=carrying]
    candidates=[session_order,ctx['primary_order'],ctx['session_order'],journal['before'],journal['after']]
    st.update(start=list(order),start_role=carrying)  # a12-70 NANO-A (hang 102bbace X2): an unproven move is rolled back to the held order
    for role in roles:
        if backend.health(journal[role]) is not True:continue
        target=None
        for item in candidates:
            try:
                if isinstance(item,list) and policy_role(ctx,item)==role:target=item;break
            except (ValueError,TypeError,KeyError):continue
        if target is None:continue
        moved=not (carrying==role and order==target)
        after=proof
        if moved:
            st['touched']=True
            try:
                if order!=target:backend.reorder(target)
                pair_apply(backend,journal);applied=True
            except Exception:applied=False  # noqa: BLE001
            try:guard_if_devices(backend)
            except Exception:pass  # noqa: BLE001
            try:after=restore_attest(backend,ready and fast_used(backend))  # Nano 71b X1: GL busy is tolerated after OUR move only when the direct write was used
            except Exception:after=None  # noqa: BLE001
            if not (applied and isinstance(after,dict) and after.get('verified') is True and after.get('role')==role):
                safe_log('%s: the move onto the working %s %s was not proven by the kernel%s; the next try follows'
                         %(HOLD_FALLBACK_CODE,'primary' if role=='source' else 'reserve',journal[role],'' if applied else ' (vendor rebuild failed)'))
                order,fingerprint=backend.order()  # a12-71 Nano X2: an error here reaches hold_fallback, which restores the held state (Lua twin: no pcall)
                if fingerprint!=journal['hash']:return None,False
                carrying=None
                continue
        else:
            # Nano 71b (round 2): no move - the journal is closed on the proof read before the health probe; GL's busy worker may have rewritten the
            # policy since: the live order must still be the one the proof was read on, else the next try follows
            try:order_now,hash_now=backend.order()
            except Exception:order_now,hash_now=None,None  # noqa: BLE001
            if hash_now!=journal['hash'] or order_now!=order:
                safe_log('%s: the policy changed while the carrying channel was proven; the next try follows'%HOLD_FALLBACK_CODE)
                return None,False
        now=time.time()
        # a closed journal may only name an order of its own policy (pair_policy.metadata: before, primary or session order); the
        # reserve order of a primary-first session stays HELD-ON-RESERVE and the session hands it over (pair_auto.recovery_fallback)
        closed=target in (journal['before'],ctx['primary_order'],ctx['session_order'])
        nv=json.loads(json.dumps(journal))  # Codex H1: the caller's journal changes only after the write succeeded
        for key in ('restore_order_step','restore_proof_source','restore_order_origin','restore_rtp_dispatched','restore_kernel_fingerprint',
                    'restore_target_order','restore_before_order'):nv.pop(key,None)
        nv.update(kernel_policy_verified=True,rollback_failures=0,rollback_package=recovery_package(),recovery_fallback=role)
        if closed:nv.update(phase='ROLLED-BACK',reason=HOLD_FALLBACK_CODE,restored_order=list(target),finished=now)
        else:nv.update(reserve_healthy=True)
        who='primary' if role=='source' else 'reserve'
        try:journal_write(nv)
        except Exception as err:  # noqa: BLE001
            # a12-71 OP-M2 (Opus review 22.11): the move is proven (kernel attested, live probe passed) - an undone move would put the LAN back on
            # the unhealthy carrier every HOLD_FALLBACK_EVERY s (two vendor rebuilds per try). The kernel STAYS on the proven channel. A flash
            # that is full or read-only keeps the journal in RAM (PAIR-STATE-FLASH-UNWRITABLE, journal_ram_keep) and the hold ends as usual;
            # any other write error leaves the journal as it is (the next try is a no-move try: no rebuild).
            if storage_error(err) and journal_ram_keep(nv):
                safe_log('%s: the journal of the proven %s %s is kept in RAM, the flash cannot be written (%s); the LAN stays on it'
                         %(RAM_STORAGE_CODE,who,journal[role],getattr(err,'strerror',None) or type(err).__name__))
            else:
                safe_log('%s: the journal write of the proven %s %s failed (%s); the LAN stays on it, the journal stays HELD-ON-RESERVE'
                         %(HOLD_FALLBACK_CODE,who,journal[role],err))
                st['proven']=True  # the kernel stays on the proven channel: no restore
                return None,False
        st.update(journaled=True,result=(role,closed))
        journal.clear();journal.update(nv)
        if moved:
            try:reset_old_flows(backend,journal,role)
            except Exception:pass  # noqa: BLE001
        safe_log('%s: the held recovery did not finish in time; the LAN goes through the working %s %s (kernel attested, live probe passed%s); %s'
                 %(HOLD_FALLBACK_CODE,'primary' if role=='source' else 'reserve',journal[role],', one vendor rebuild' if moved else ', no move',
                   'journal ROLLED-BACK, the session ends with the clients kept' if closed else
                   'journal kept HELD-ON-RESERVE, the session hands it over (the next Start adopts the reserve)'))
        try:publish({'state':'STOPPED' if role=='source' else 'STOPPED-ON-RESERVE','reason':HOLD_FALLBACK_CODE,'source':journal['source'],'target':journal['target'],
                     'original_restored':False,'reserve_healthy':True if role=='target' else None,'trial':journal.get('trial',False),'kernel_proof':after})
        except Exception:pass  # noqa: BLE001
        return role,closed
    if st['touched']:hold_fallback_restore(backend,journal,st['start'],st['start_role'])
    return None,False


def hold_fallback_restore(backend,journal,start,start_role=None):
    """a12-70 NANO-A (hang 102bbace X2): no channel proven after a move - the UCI order goes back to the order the hold was held on
    (one reorder + vendor rebuild + guard), so the next try starts from an order of the journal (hold_fallback's entry check) and
    the hold is not left on an unverified order. Same policy hash only. Never raises. Lua: rollback.hold_fallback_restore
    Codex H1: the kernel is attested even when the UCI order already matches (an interrupted rebuild on the held order leaves broken
    rules behind): a verified kernel of the held carrier (start_role, any role when the hold was unproven) needs nothing, otherwise
    the vendor rebuild runs again; the VPN-only guard follows every rebuild."""
    try:
        order,fingerprint=backend.order()
        if fingerprint!=journal['hash']:return
        same=order==start
        if same:
            try:a=backend.attest_policy()
            except Exception:a=None  # noqa: BLE001
            if isinstance(a,dict) and a.get('verified') is True and (start_role is None or a.get('role')==start_role):return
        try:
            if not same:backend.reorder(start)
            pair_apply(backend,journal);applied=True
        except Exception:applied=False  # noqa: BLE001
        try:guard_if_devices(backend)
        except Exception:pass  # noqa: BLE001
        try:a=backend.attest_policy()
        except Exception:a=None  # noqa: BLE001
        proven=isinstance(a,dict) and a.get('verified') is True
        safe_log('%s: no pair channel was proven after the move; the held order is restored (%s)%s%s; kernel %s, the VPN-only guard stays'
                 %(HOLD_FALLBACK_CODE,','.join(str(x) for x in start),' (the UCI order matched, the kernel rules were rebuilt)' if same else '',
                   '' if applied else ' (vendor rebuild failed)','attested' if proven else 'not attested'))
    except Exception:pass  # noqa: BLE001


def held_give_up(backend,journal):
    """give_up(ROLLBACK-GIVEN-UP) of the boot recovery. a12-44 (plug -43 cycle 8960): ended by a service stop it leaves its last word for
    the package guard (shutdown_record: the safe state is held, the journal stays for the next supervisor; lifecycle_guard then
    decides on the journal itself) - the -43 give_up wrote none, so prerm 'upgrade-stopped' refused LIFECYCLE-RECOVERY-UNFINISHED."""
    result=give_up(backend,journal,GIVE_UP_CODE)
    if result=='STOPPED':shutdown_record(True,GIVE_UP_CODE)
    return result


def maintenance_live():
    """A package operation holds its maintenance marker: give_up() makes no retry meanwhile (the guard reads this journal)."""
    try:
        from maintenance import blocker
        return blocker() is not None
    except Exception:return False  # noqa: BLE001


def source_ready(backend,journal,settings,reason):
    """A passed trial returns on a fresh bound check (with retries); later returns need stable history.
    The return of a reserve that failed while carrying (RESCUE_REASON) is proven with rescue_stable, exactly as
    committed_recovery_decision decided it (else finish_committed would hold on the failed reserve)."""
    if reason!='TRIAL-PASSED':
        from recovery_settings import RESCUE_REASON,PRIORITY_REASON,rescue_settings
        # a12-38: the move onto the priority primary is proven with the same short check (rescue_stable) as it was decided
        if reason in (RESCUE_REASON,PRIORITY_REASON):settings=rescue_settings(settings)
        return backend.recovery_ready(journal['source'],settings) is True
    for index in range(RETURN_CHECKS):
        if backend.health(journal['source']) is True:return True
        if index+1<RETURN_CHECKS:time.sleep(RETURN_PAUSE)
    return False


def operator_return(backend,journal,reason='OPERATOR-RETURN',control_revision=None):
    """Leave a held or committed reserve and restore the original order; needs the source freshly healthy."""
    if journal.get('phase') not in ('HELD-ON-RESERVE','COMMITTED'):return 'RETURN-NOT-APPLICABLE'
    # the owner's request to move; not the 'PRIMARY-RECOVERED' end of a Stop that waited on the reserve (key_unaccepted)
    if reason=='OPERATOR-RETURN':
        pinned=key_unaccepted(journal.get('source'))
        if pinned:return pinned
    if backend.health(journal['source']) is not True:return 'SOURCE-NOT-HEALTHY'
    if control_revision is not None:require_control_revision(control_revision)
    from pair_policy import metadata
    context=metadata(journal)
    if context is None:rollback(backend,journal,reason)
    else:rollback(backend,journal,reason,restore_order=context['primary_order'])
    return None


def handle_return(backend,journal,request,last_time,control_revision=None):
    """Answer each operator return request exactly once with a public result. Returns (handled,last_time)."""
    stamp=request.get('time') if isinstance(request,dict) else None
    if type(stamp) not in (int,float) or not math.isfinite(stamp) or stamp<=0:return False,last_time
    if stamp==last_time:return False,last_time
    now=time.time()
    # A rejected future request must not suppress a later real request. Keep
    # equality deduplication, but distrust a watermark ahead of the clock.
    if type(last_time) not in (int,float) or not math.isfinite(last_time) or not 0<=last_time<=now:last_time=0
    if stamp<=last_time:return False,last_time
    if (not isinstance(request.get('tx'),str) or not request['tx']
            or request['tx']!=journal.get('tx')):code='RETURN-TRANSACTION-MISMATCH'
    elif not journal.get('started',0)<=stamp<=now or now-stamp>60:code='RETURN-REQUEST-EXPIRED'
    else:
        try:code=operator_return(backend,journal,control_revision=control_revision)
        except Refused as error:code=str(error)
    if code is None:
        try:backend.unguard()
        except (Refused,OSError,subprocess.SubprocessError):code='GUARD-RELEASE-UNCONFIRMED'
        if code is None:
            clear_native_options()
            try:publish({'state':'STOPPED','reason':'OPERATOR-RETURN','original_restored':backend.order()==(journal.get('before'),journal.get('hash')),'source':journal.get('source'),'target':journal.get('target'),'trial':journal.get('trial',False)})
            except Refused:pass
    atomic_json(return_result_path(),{'request':stamp,'ok':code is None,'code':code or 'RETURNED','time':time.time()})
    return True,stamp


def pair_hold_reason(backend,journal,order,context,reason,desired,settings,recovery,owner_stop=False):
    """finish_committed of a pair journal: the reason to stay on the reserve, or None for the return. Lua: transaction.lua.

    owner_stop (fix 09.11.2026, MT3000 alpha11): the cleanup of a session the owner stopped (pair_auto.cleanup: stop_revision
    or pair_auto.owner_stopped). hold_reserve is a rule of the RUNNING automation and never keeps a stopped session on the
    reserve: the Stop returns as under healthy_primary, to a primary proven ready (recovery_ready), verified by the rollback;
    a primary not ready keeps the reserve under VPN-only until it is (K8). Before, the session stayed HELD for ever."""
    from pair_policy import role
    if desired not in (journal['before'],context['primary_order'],context['session_order']):raise Refused('POLICY-IDENTITY-CHANGED')
    wanted=role(context,desired)
    ready=source_ready(backend,journal,settings,reason) if wanted=='source' else backend.recovery_ready(journal[wanted],settings) is True
    # Owner decision 07.11.2026 (F-80): hold_reserve keeps a WORKING reserve only. The rescue from a reserve that
    # committed_recovery_decision proved failed (RESCUE_REASON, a fresh negative probe) goes through under any policy.
    # a12-38: keeps_reserve = hold_reserve or priority_channel on the reserve (the primary as the priority channel returns)
    from recovery_settings import RESCUE_REASON,keeps_reserve
    pinned=wanted=='source' and keeps_reserve(recovery) and reason!=RESCUE_REASON and owner_stop is not True
    if order!=desired and (not ready or pinned):
        return 'SOURCE-NOT-VERIFIED' if wanted=='source' else 'RESERVE-NOT-CONNECTED'
    return None


def hold_unchanged(backend,journal,reason,restore_order=None,hold=None,owner_stop=False,quick=False):
    """T4 (trace conformance 04.11.2026), read-only: True when finish_committed would only write the same HELD-ON-RESERVE
    again (pair_auto.reserve_waits). Any doubt is False: finish_committed then decides as before. Lua: T.hold_unchanged."""
    from pair_policy import metadata
    from recovery_settings import normalized
    context=metadata(journal)
    if context is None or journal.get('phase')!='HELD-ON-RESERVE':return False
    order,fingerprint=backend.order()
    if fingerprint!=journal['hash'] or order not in (journal['before'],journal['after'],journal.get('restore_target_order'),journal.get('restored_order')):return False
    settings=backend.policy().get('settings',{})
    recovery=normalized(settings)
    if hold is not None:settings=dict(settings,recovery_primary_stable=hold)
    if quick is True:
        from recovery_settings import rescue_settings
        settings=rescue_settings(settings)  # a12-47: the owner's Stop returns at once
    held=pair_hold_reason(backend,journal,order,context,reason,restore_order or context['primary_order'],settings,recovery,owner_stop)
    return held is not None and held==journal.get('reason')


def finish_committed(backend,journal,reason,restore_order=None,hold=None,owner_stop=False,quick=False):
    bind_policy_context(backend,journal)
    """A completed, client-confirmed switch must not expire back onto a failed source.

    hold (K2, pair_auto.cleanup_hold): seconds of primary stability required for the return instead of primary_stable.
    owner_stop (pair_auto.cleanup, fix 09.11.2026): the owner stopped this session - hold_reserve does not keep it on the reserve.
    quick (a12-47, owner decision 17.11.2026, plug -45 P8 83610: after a power cut under the owner's Stop the held reserve waited 84 s
    for primary_stable 120 s behind our guard): the cleanup of a session the owner stopped with Auto off (pair_auto.stop_quick)
    proves the primary with the short check of the rescue (rescue_stable) and returns at once; the rollback still verifies the
    restored route. Lua: transaction.finish_committed."""
    order,fingerprint=backend.order()
    if fingerprint!=journal['hash'] or order not in (journal['before'],journal['after'],journal.get('restore_target_order'),journal.get('restored_order')):
        abandon(backend,journal,'EXTERNAL-POLICY-CHANGE')
        raise Refused('EXTERNAL-POLICY-CHANGE-RELEASED')
    from recovery_settings import normalized
    settings=backend.policy().get('settings',{})
    recovery=normalized(settings)
    if hold is not None:settings=dict(settings,recovery_primary_stable=hold)
    if quick is True:
        from recovery_settings import rescue_settings
        settings=rescue_settings(settings)
    from pair_policy import metadata
    context=metadata(journal)
    if context is not None:
        desired=restore_order or context['primary_order']
        held=pair_hold_reason(backend,journal,order,context,reason,desired,settings,recovery,owner_stop)
        if held is not None:
            guard_if_devices(backend)
            journal.update(phase='HELD-ON-RESERVE',reason=held,finished=time.time())
            journal_write(journal)
            return False
        _quick_prep(quick)
        rollback(backend,journal,reason,restore_order=desired)
        return True
    if order==journal['after']:
        # Owner decision 07.11.2026 (F-80): hold_reserve holds a WORKING reserve (or one whose fresh probe is unknown);
        # a reserve a fresh probe proves failed is rescued to a verified primary (source_ready) like under healthy_primary.
        from recovery_settings import keeps_reserve
        hold_policy=keeps_reserve(recovery) and owner_stop is not True  # fix 09.11.2026: not after the owner's Stop; a12-38 keeps_reserve
        healthy=backend.health(journal['target']) if hold_policy else None
        pinned=hold_policy and healthy is not False
        if pinned or not source_ready(backend,journal,settings,reason):
            if not hold_policy:healthy=backend.health(journal['target'])
            healthy=healthy is True
            guard_if_devices(backend)
            journal.update(phase='HELD-ON-RESERVE',reason='OPERATOR-HOLD-RESERVE' if pinned else 'SOURCE-NOT-VERIFIED',finished=time.time(),reserve_healthy=healthy)
            journal_write(journal)
            publish({'state':'STOPPED-ON-RESERVE','reason':journal['reason'],'source':journal['source'],
                     'target':journal['target'],'expected_exit':journal.get('expected_exit'),
                     'reserve_healthy':healthy,'original_restored':False,'trial':journal.get('trial',False)})
            return False
    _quick_prep(quick)
    journal.update(phase='RESTORING');journal_write(journal)
    rollback(backend,journal,reason)
    return True


def _quick_prep(quick):
    """a12-47 (b): the return of the owner's Stop with Auto off gives GL its autostart back right before the rollback (pair_auto.
    prep_before_rollback; never raises). Only when the return really follows (Nano review of -47 X1: never on a pass that stays HELD).
    Lua: transaction.quick_prep."""
    if quick is not True:return
    try:
        from pair_auto import prep_before_rollback
        prep_before_rollback()
    except Exception:pass  # noqa: BLE001


RESERVE_STABLE=('id','protocol','interface','vendor_tunnel_id')  # the identity of a reserve without the monitor's epoch


def committed_recovery_decision(backend,journal,settings,samples,now,status=None,hold=None,priority_open=True,reserve_dead=False):
    """Observe a confirmed reserve without inventing permission for another hop.

    Returning to the certified original route requires stable primary samples
    plus recovery_ready's fresh bound DNS/HTTPS check. A reserve failure is
    never hidden behind the historical COMMITTED status.

    hold (continuous pair, pair_auto.return_hold): seconds of primary stability
    required while the reserve is healthy; the planned return then also waits
    max(cooldown, min_dwell), so the next failover is never inside the cooldown.
    A failing reserve is left without the damped hold, after rescue_stable seconds of primary stability
    (recovery_settings.rescue_settings; rescue_stable 0 = the full primary_stable, the rule before 03.11.2026)
    and without the failure model's return gate (recovery_settings.return_rule).

    a12-38 priority_channel with the primary chosen: the return from a working reserve too, as soon as the primary passes the short
    check (return_rule 'priority': rescue_stable s, no damping hold, no model gate; min_dwell kept), reason PRIORITY_REASON; while
    priority_open is False (attempt_limit switches inside attempt_window, pair_auto.priority_room) it waits with PRIORITY_LIMIT -
    the rescue of a failed reserve never waits. With the reserve chosen a working reserve is kept (as hold_reserve).
    """
    from recovery_settings import normalized,return_rule,returns_primary,priority_role,PRIORITY_REASON,PRIORITY_LIMIT
    from failure_diagnosis import resolve_pair,profile_identity,flap_window
    from observation_freshness import valid_for,settle_for
    recovery=normalized(settings)
    priority=priority_role(recovery)=='source'
    if priority:hold=None  # a12-38: no damping hold before the move onto the priority primary
    limited=priority and priority_open is not True
    planned_kind='priority' if priority else 'planned'
    age=valid_for(settings)
    pinned=key_unaccepted(journal['source'])  # no return onto a primary with an unaccepted key; the decision to leave a failed reserve waits for the owner
    selection_settings=dict(settings)
    for role in ('source','target'):
        if not selection_settings.get('plan_'+role):selection_settings['plan_'+role]=journal[role]
    # A primary the vendor keeps rebuilding does not make the held reserve's identity unknown.
    pair=resolve_pair(status,selection_settings,now,age,settle_for(settings),flap_window(settle_for(settings)))
    proofs=journal.get('vendor_profiles',{})
    target=pair['target'];expected=proofs.get('target') if isinstance(proofs,dict) else None
    # Finding 7 (MT3000, 04.11.2026 14:06-15:33): the vendor rebuilt the reserve while it carried the traffic. Only its
    # vendor_generation (the monitor's observation epoch) changed; every pass held RESERVE-IDENTITY-UNKNOWN for over an hour
    # with both tunnels healthy, until the owner's Stop + Start. The vendor is quiet (READY: settled, stable samples) and
    # the rule is now: the same id, protocol, interface and tunnel with a healthy streak OF THE NEW GENERATION is the same
    # reserve (the decision goes on, the pair tick rebinds the journal proof: rebind). Anything else stays unknown, but
    # an unknown reserve is no reason to stay on it: with the planned rule (min_dwell, max(primary_stable, hold), the
    # model gate, the guarded finish_committed) the traffic returns to a stably healthy primary. Lua: transaction.lua.
    ready=pair['coordination']['state']=='READY'
    known=ready and target is not None and target['id']==journal['target']
    live=profile_identity(target) if known and expected is not None else None
    proven=(live is not None and live!=expected and all(live.get(key)==expected.get(key) for key in RESERVE_STABLE)
            and streak(samples,target['id'],recovery['successes'],now,age,True,target))
    dwell=now-journal.get('confirmed',journal.get('started',now))
    need=recovery['min_dwell'] if hold is None else max(recovery['cooldown'],recovery['min_dwell'])
    if not known or expected is not None and live!=expected and not proven:
        if ready and returns_primary(recovery) and not limited and dwell>=need and not pinned:
            from channel_model import return_ready as primary_ready
            ready_settings,model_gate=return_rule(settings,planned_kind,hold)
            if ((not model_gate or primary_ready(samples,journal['source'],recovery['primary_successes'],now,age,settings,pair['source']))
                    and backend.recovery_ready(journal['source'],ready_settings) is True):
                return {'action':'RESTORE-PRIMARY','reason':PRIORITY_REASON if priority else 'PRIMARY-STABLY-RECOVERED'}
        # a12-71 pairret (stand -71 test71e T3, 23.11.2026 15:27-15:35: every OpenVPN server blocked, the WireGuard primary alive again, the pair
        # stayed on the dead OpenVPN reserve 8 minutes, LAN dead): an UNKNOWN identity of the carrying reserve says nothing about its failure,
        # but a reserve the detector (or the live data-plane verdict) calls failed AND a fresh negative probe confirms is failed whatever its
        # identity - and under hold_reserve (the stand's policy, the default) this branch had NO rescue at all (the known branch below has
        # one). The rescue is the one of the known branch: rescue_stable, no model gate, a fresh verified primary; no verified primary
        # yet: HOLD with reserve_healthy False, so that pair_auto.committed_reserve_walk walks the servers of the reserve's channel first
        # (owner 23.11.2026, golden rule). Observation only until the probe is negative; bounded by the probe, no loop. Lua: transaction.lua.
        from channel_model import channel_failed as unknown_failed
        try:unknown_dead=(reserve_dead is True or unknown_failed(samples,journal['target'],recovery['failures'],now,age,settings,target) is True)
        except Exception:unknown_dead=reserve_dead is True  # noqa: BLE001 - the twin's pcall: any error of the detector is no verdict (Nano pairret D1)
        if unknown_dead and backend.health(journal['target']) is False:
            ready_settings,_gate=return_rule(settings,'failed',hold)
            if not pinned and backend.recovery_ready(journal['source'],ready_settings) is True:
                return {'action':'RESTORE-PRIMARY','reason':'RESERVE-FAILED-PRIMARY-VERIFIED'}
            return {'action':'HOLD','reason':pinned or 'RESERVE-IDENTITY-UNKNOWN','reserve_healthy':False}
        return {'action':'HOLD','reason':'RESERVE-IDENTITY-UNKNOWN','reserve_healthy':None}
    rebind={'rebind':True} if proven else {}
    # The reserve carrying traffic failed: the owner's failure model (channel_model, 'consecutive' = the streak).
    from channel_model import channel_failed,return_ready,name as failure_model
    failed=(streak(samples,target['id'],recovery['failures'],now,age,False,target) if failure_model(settings)=='consecutive'
            else channel_failed(samples,target['id'],recovery['failures'],now,age,settings,target))
    # a12-71 (E3, stand 22.11 A1-2): the live data-plane verdict "the carrying reserve carries nothing" is the failure of the reserve too
    # (channel_model.plane_dead_target); a monitor sample history that has not caught up never holds it back. Lua: transaction.lua
    failed=failed or reserve_dead is True
    from fault_control import testing_profile
    fault_test=failed and testing_profile(journal['target'])
    damped=hold is not None and not failed and hold>recovery['primary_stable']
    refused=None
    health=None;probed=False  # the one fresh probe of a reserve the detector calls failed
    deciding=(returns_primary(recovery) and not (limited and not failed)) or fault_test
    if failed and not deciding:
        # Owner decision 07.11.2026 (F-80): hold_reserve means "do not return from a WORKING reserve". A reserve the
        # detector calls failed AND a fresh negative probe confirms is rescued to a verified primary (rescue_stable, no
        # model gate) under any return policy; an unknown or stale probe (RESERVE-HEALTH-UNKNOWN) stays a hold.
        health=backend.health(journal['target']);probed=True
        deciding=health is False
    if deciding:
        # The one return rule of both deciders (recovery_settings.return_rule; Lua pair.return_rule): from a FAILED
        # reserve the rescue stability min(primary_stable, rescue_stable) and no model gate (the HMM return gate never
        # delays leaving a dead reserve); a planned return wants max(primary_stable, hold) AND, in the HMM modes,
        # channel_model.return_ready of the primary.
        ready_settings,model_gate=return_rule(settings,'failed' if failed else planned_kind,hold)
        if ((failed or dwell>=need)
                and (not model_gate or return_ready(samples,journal['source'],recovery['primary_successes'],now,age,settings,pair['source']))
                and backend.recovery_ready(journal['source'],ready_settings) is True):
            if not pinned:return {'action':'RESTORE-PRIMARY','reason':'RESERVE-FAILED-PRIMARY-VERIFIED' if failed else
                                  PRIORITY_REASON if priority else 'PRIMARY-STABLY-RECOVERED'}
            refused=pinned  # the return was due: the page names what it waits for
    if failed:
        # A fresh negative check avoids acting on stale monitor failure history.
        if not probed:health=backend.health(journal['target'])
        if health is False:return dict({'action':'HOLD','reason':refused or 'RESERVE-FAILED','reserve_healthy':False},**rebind)
        if health is None:return dict({'action':'HOLD','reason':refused or 'RESERVE-HEALTH-UNKNOWN','reserve_healthy':None},**rebind)
    return dict({'action':'OBSERVE','reason':refused or (PRIORITY_LIMIT if limited else 'PAIR-RATE-LIMIT' if damped and recovery['return_policy']=='healthy_primary' else 'CLIENT-CONFIRMED')},**rebind)


def disable_acceleration(backend,request):
    """Explicit authenticated own-config request only; never runs on default install. Lua twin: backend.disable_acceleration
    (F-44, 08.11.2026): same steps, record and codes. Every check reads the kernel fresh (the per-process ACCELERATION_CACHE would
    still show a module that is already gone, and the hook check would then fall through to stopping mtkhnat). A required
    step that fails is ACCELERATION-PREPARE-STEP-FAILED, one over its bound ACCELERATION-PREPARE-TIMEOUT (the record names
    the step); optional steps (stopping/reloading a stock service) are checked by the kernel state afterwards."""
    if not isinstance(request,str) or not re.fullmatch(r'off-[a-f0-9]{32}',request):raise Refused('INVALID-ACCELERATION-REQUEST')
    saved=read_json(PREPARE,{})
    if not isinstance(saved,dict):saved={}
    if saved.get('request')==request and saved.get('phase')=='DONE':return saved
    attempts=saved.get('attempts',0) if saved.get('request')==request else 0
    if not isinstance(attempts,(int,float)) or isinstance(attempts,bool):attempts=0
    if attempts>=3:raise Refused('ACCELERATION-PREPARE-ATTEMPT-LIMIT')
    def fresh():
        ACCELERATION_CACHE.clear();return backend.acceleration()
    def run(args,timeout=5,optional=False):
        try:command(args,timeout=timeout)
        except subprocess.TimeoutExpired:raise Refused('ACCELERATION-PREPARE-TIMEOUT') from None
        except (OSError,subprocess.CalledProcessError):
            if not optional:raise Refused('ACCELERATION-PREPARE-STEP-FAILED') from None
    data=backend.policy()
    if not saved.get('before'):
        saved['before']={'hnat_enable':data.get('hnat_enable'),'acceleration':fresh(),
                         'firewall_defaults':[{k:s.get(k) for k in ('.name','flow_offloading','flow_offloading_hw')} for s in data.get('firewall_defaults',[])]}
    saved.update(request=request,phase='STARTED',time=time.time(),attempts=attempts+1);atomic_json(PREPARE,saved)
    def step(name):
        saved['step']=name;atomic_json(PREPARE,saved)
    step('vendor-config')
    if data.get('hnat_enable')!='0':
        run(['uci','set','mtkhnat.global.enable=0']);run(['uci','commit','mtkhnat'])
    changed=False
    for section in data.get('firewall_defaults',[]):
        if not SAFE.fullmatch(section.get('.name','')):raise Refused('UNSAFE-FIREWALL-SECTION')
        for key in ('flow_offloading','flow_offloading_hw'):
            if section.get(key)=='1':
                run(['uci','set','firewall.'+section['.name']+'.'+key+'=0']);changed=True
    if changed:run(['uci','commit','firewall']);run(['/etc/init.d/firewall','reload'],timeout=30)
    step('stop-shortcut-fe')
    # Already stopped can return nonzero; kernel state is checked below.
    if Path('/etc/init.d/shortcut-fe').exists():run(['/etc/init.d/shortcut-fe','stop'],timeout=20,optional=True)
    # Normal rmmod refuses modules with users/dependants. Never force or remove Ethernet/Wi-Fi drivers.
    for module in ('fast_classifier','shortcut_fe'):
        if module in fresh()['loaded']:
            step('unload-unused-'+module);run(['rmmod',module])
    step('reload-mtkhnat')
    if Path('/etc/init.d/mtkhnat').exists():run(['/etc/init.d/mtkhnat','reload'],timeout=20,optional=True)
    step('read-runtime-hook')
    debug=Path('/sys/kernel/debug')
    if debug.is_symlink():raise Refused('UNEXPECTED-DEBUGFS-PATH')
    hook=debug/'hnat/hook_toggle'
    hook_verified=False
    if hook.exists():
        if hook.is_symlink():raise Refused('UNEXPECTED-HNAT-PATH')
        try:hook.write_text('0\n',encoding='ascii')
        except OSError:raise Refused('ACCELERATION-PREPARE-STEP-FAILED') from None
        hook_verified=fresh()['hnat_runtime']=='disabled'
    if not hook_verified and any(m in fresh()['loaded'] for m in ('mtkhnat','mtk_hnat')):
        step('stop-mtkhnat-service')
        if Path('/etc/init.d/mtkhnat').exists():run(['/etc/init.d/mtkhnat','stop'],timeout=20,optional=True)
        for module in ('mtkhnat','mtk_hnat'):
            if module in fresh()['loaded']:
                step('unload-unused-'+module);run(['rmmod',module])
    acceleration=fresh()
    if any(m in acceleration['loaded'] for m in ('shortcut_fe','fast_classifier')):raise Refused('SFE-DISABLE-UNVERIFIED')
    if any(m in acceleration['loaded'] for m in ('mtkhnat','mtk_hnat')) and acceleration['hnat_runtime']!='disabled':raise Refused('HNAT-DISABLE-UNVERIFIED')
    saved.update(phase='DONE',after=acceleration,finished=time.time());atomic_json(PREPARE,saved)
    return saved


# a12-66 (private/fix-a1266/SWITCH-FIX.ru.md): the pair switch without waiting for GL (pure rules: switch_nowait.py). Lua: transaction.lua.
NOWAIT_CODE='PAIR-FAST-SWITCH-NOWAIT'
NOWAIT_BUSY_CODE='PAIR-FAST-VENDOR-BUSY-IGNORED'
NOWAIT_FALLBACK_CODE='PAIR-FAST-FALLBACK'
REASSERT_CODE='PAIR-FAST-REASSERT'
REASSERT_LIMIT_CODE='PAIR-FAST-REASSERT-LIMIT'
FAST_CONTEXT=RUNTIME/'native-fast-nowait.json'  # the child's no-wait context for the parent's WAIT-CLIENT (RAM; one transaction)


def _flog(line):
    try:subprocess.run(['logger','-t','homensai-vpn',line[:400]],timeout=5,check=False,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    except (OSError,subprocess.SubprocessError):pass


def pair_apply(backend,journal,write_command=None):
    """a12-71 (B2, MT3000 22.11.2026, stand -70 with 3 lanes, the internal design notes): the restore of a pair (rollback, rescue, held
    fallback, recovery) takes the direct kernel write of the lane layout first; with lanes above the pair the two-tunnel fast path refused, the
    stock rtp2.sh ran behind a 60 s vendor_settled wait and did not finish (COMMAND-FAILED -> SUPERVISOR-EXIT-RECOVERY -> KERNEL-POLICY-UNVERIFIED
    x2 -> ROLLBACK-GIVEN-UP, LAN dead 4-7 min, 3 of 3). An unplannable graph falls back to the vendor rebuild as before. Lua: rollback.pair_apply"""
    import switch_nowait
    lanes=False
    if callable(getattr(backend,'apply_lanes',None)) and callable(getattr(backend,'switch_nowait_enabled',None)) and callable(getattr(backend,'fast_switch_enabled',None)):
        try:
            setting=backend.switch_nowait_enabled() is True
            fast=backend.fast_switch_enabled() is True
            lanes=switch_nowait.restore_lanes({'pair':journal.get('pair_transition') is not None,'reapply':journal.get('activation_reapply') is True,
                                               'setting':setting,'fast':fast})
        except (Refused,OSError,ValueError,subprocess.SubprocessError):lanes=False
    if lanes:return backend.apply_lanes(write_command=write_command,lanes=True)
    return backend.apply(write_command=write_command) if write_command is not None else backend.apply()


def direct_ready(backend,journal):
    """a12-71 (B2): the direct write of a restore is plannable now (no vendor_settled wait, GL busy is no blocker). Never raises. Lua: rollback.direct_ready"""
    try:return nowait_on(backend,journal) is True
    except (Refused,OSError,ValueError,subprocess.SubprocessError):return False


def restore_ready(backend,journal):
    """Nano 71b: direct_ready for the rescue paths (identity_close, live_rescue, hold_fallback), which must never raise on it: any error is
    "not plannable" (the strict attestation as before). Lua: rollback.direct_ready (pcall inside)"""
    try:return direct_ready(backend,journal) is True
    except Exception:return False  # noqa: BLE001


def restore_attest(backend,ready):
    """a12-71 (boot, C11-1): the first attestation of a pair restore. With the direct write plannable (ready) GL's busy worker is no blocker of it
    (attest_policy tolerate_busy: a held journal after a power cut was refused KERNEL-POLICY-UNVERIFIED site diag:VENDOR-WORKER-BUSY for 13 min and
    the LAN stayed on the reserve); a backend without the parameter answers as before. Lua: rollback.restore_attest"""
    if ready is True:
        try:return backend.attest_policy(None,True)
        except TypeError:pass
    return backend.attest_policy()


def fast_used(backend):
    return (getattr(backend,'fast_path',None) or {}).get('used') is True


def nowait_on(backend,journal):
    """The setting, fast_switch and a plannable live graph (read-only); a backend without the methods: False. Lua: transaction.nowait_on."""
    import switch_nowait
    if journal.get('pair_transition') is None or journal.get('activation_reapply') is True:return False
    if not all(callable(getattr(backend,name,None)) for name in ('switch_nowait_enabled','fast_ready','fast_switch_enabled')):return False
    setting=backend.switch_nowait_enabled() is True
    fast=setting and backend.fast_switch_enabled() is True
    ready,why=(backend.fast_ready(True) if fast else (False,None))
    ready=ready is True
    if setting and fast and not ready:
        _flog('%s: the direct kernel write cannot take this switch (%s); GL rebuild with its waits as before'%(NOWAIT_FALLBACK_CODE,why or '-'))
    on=switch_nowait.active({'pair':True,'reapply':False,'setting':setting,'fast':fast,'ready':ready})
    fast_decision(journal,setting,fast,ready,why,on)
    return on


# a12-68 (OVPN-FAST-FIX F2): every pair switch writes its no-wait decision to RAM (the stand saw no PAIR-FAST-* code: the decision lived only
# in the durable log, and switch_nowait/fast_switch off left no trace). Lua: transaction.fast_decision (same file, same fields).
FAST_DECISION='pair-fast.json'


def fast_decision(journal,setting,fast,ready,why,on):
    """Never raises."""
    try:
        reason='FAST-NOWAIT-OFF' if not setting else 'FAST-SWITCH-OFF' if not fast else str(why or 'FAST-PATH-UNVERIFIED') if not ready else 'READY'
        atomic_json(RUNTIME/FAST_DECISION,{'time':time.time(),'tx':journal.get('tx'),'on':on is True,'setting':setting is True,'fast':fast is True,
                                           'ready':ready is True,'reason':reason})
    except Exception:  # noqa: BLE001 -- a RAM record only
        pass


def nowait_gate(fctx,blockers,current):
    """Refuses blockers[0] unless this is a no-wait switch and they only say "GL busy" (one line per transaction)."""
    import switch_nowait
    if not (isinstance(fctx,dict) and fctx.get('nowait') is True and switch_nowait.gate(list(blockers),current is not None)=='tolerated'):
        raise Refused(blockers[0])
    if not fctx.get('busy_logged'):
        fctx['busy_logged']=True
        _flog('%s: GL busy (%s) - the pair switch does not wait; proof by kernel attestation and live probe'%(NOWAIT_BUSY_CODE,','.join(blockers)))


def fast_watch(backend,fctx,journal,write):
    """'none' | 'wait' | 'reasserted'; raises PAIR-FAST-REASSERT-LIMIT. After the direct write only: the kernel left the committed UCI order
    -> the pair's jumps are written again through `write` (fenced), at most switch_nowait.REASSERT_LIMIT times. Lua: transaction.fast_watch."""
    import switch_nowait
    if not (isinstance(fctx,dict) and fctx.get('fast') is True) or not callable(getattr(backend,'fast_drift',None)):return 'none'
    if backend.order()!=(journal['after'],journal['hash']):return 'none'
    action,state=switch_nowait.reassert(fctx.get('reassert'),{'drift':backend.fast_drift(True),'now':time.monotonic()})
    if action=='limit':
        _flog('%s: GL rewrote the pair rule %d times during the switch; the switch is undone the normal way'%(REASSERT_LIMIT_CODE,switch_nowait.REASSERT_LIMIT))
        raise Refused(REASSERT_LIMIT_CODE)
    if action!='reassert':return action
    fctx['reassert']=state
    # Codex R1 (high): the first direct write may have changed nothing (GL had already built the new order): rtp_dispatched journaled before
    # the re-assert write, else a later failure would undo only UCI and leave the kernel on the destination
    if journal.get('rtp_dispatched') is not True:
        require_control_revision(journal['control_revision'])
        journal['rtp_dispatched']=True;journal_write(journal)
    backend.fast_reassert(write,True)
    # Codex R2: the LAN DNS mark follows under the same revision fence as the write (a Stop in between: nothing more is written)
    from auto_control import control_lock
    with control_lock(RUNTIME):
        require_control_revision(journal['control_revision'])
        try:backend.dns_mark=backend.dns_mark_sync()
        except Exception:pass  # noqa: BLE001  (never a failure of the traffic switch, as in apply)
    _flog('%s: GL rewrote the pair rule during the switch; written again (%d of %d)'%(REASSERT_CODE,state['count'],switch_nowait.REASSERT_LIMIT))
    return 'reasserted'


@drops_view
def child(tx):
    for _ in range(100):
        journal=journal_read()
        if journal.get('tx')==tx and journal.get('pid')==os.getpid() and journal.get('phase')=='APPLYING':break
        time.sleep(.1)
    else:raise Refused('WATCHDOG-DID-NOT-ARM')
    if transaction_expired(journal):raise Refused('TRANSACTION-EXPIRED')
    require_control_revision(journal.get('control_revision'))
    backend=Linux()
    fctx={'nowait':False,'fast':False,'reassert':None}
    if journal.get('pair_transition') is not None:
        try:fctx['nowait']=nowait_on(backend,journal) is True
        except Exception:fctx['nowait']=False  # noqa: BLE001  (read-only probe; off = the old path)
    blockers,selection=backend.diagnostic()
    if blockers:nowait_gate(fctx,blockers,selection)
    lane=budget_of(backend)  # a12-57 W1: reserve and verify wait grow with the lane tunnels (the journal deadline grew with them)
    if not selection or selection.get('vendor_identity')!=journal.get('vendor_identity') or not journal.get('vendor_identity'):
        raise Refused('PROFILE-IDENTITY-CHANGED')
    if selection.get('process_bindings')!=journal.get('process_bindings'):raise Refused('POLICY-IDENTITY-CHANGED')
    bind_policy_context(backend,journal)
    if backend.order()!=(journal['before'],journal['hash']):raise Refused('POLICY-GENERATION-CHANGED')
    if journal.get('pair_transition') is not None:
        proof=backend.attest_policy(selection)
        if (not (proof.get('verified') is True or proof.get('repairable_missing') is True)
                or proof.get('kernel_fingerprint')!=journal.get('kernel_before_fingerprint')):
            raise Refused('KERNEL-POLICY-UNVERIFIED')
        from rtp_boot import prepare
        prepare(journal['control_revision'])
    require_control_revision(journal.get('control_revision'))
    backend.guard(control_revision=journal['control_revision'])
    leave=(journal.get('pair_transition') or {}).get('destination_role')=='target'  # a12-57 W1c
    def check_selection():
        # fctx only when the no-wait path is on: the old call (and its test doubles) stay exactly as before
        extra={'fctx':fctx} if fctx and fctx.get('nowait') else {}
        return assert_selection(backend,selection,True,**extra) if leave else assert_selection(backend,selection,**extra)
    def before_write():
        require_control_revision(journal.get('control_revision'))
        check_selection()
        require_control_revision(journal.get('control_revision'))
        if transaction_expired(journal):raise Refused('TRANSACTION-EXPIRED')
        if journal.get('pair_transition') is not None and backend.kernel_fingerprint()!=journal.get('kernel_before_fingerprint'):
            raise Refused('KERNEL-POLICY-UNVERIFIED')
    def write_command(args,timeout=5):
        before_write()
        if args[0]=='/usr/bin/rtp2.sh':
            # Refuse before dispatch: an unfinished vendor rebuild is worse than none.
            if (journal.get('monotonic_deadline') is None
                    or journal['monotonic_deadline']-time.monotonic()<RTP_DISPATCH_RESERVE+lane[3]):
                raise Refused('TRANSACTION-EXPIRED')
            from rtp_boot import ready
            try:ready()
            except (OSError,ValueError):raise Refused('RTP-BOOT-PRECONDITION-UNVERIFIED') from None
        if journal.get('pair_transition') is not None:
            flag='rtp_dispatched' if args[0] in ('/usr/bin/rtp2.sh','iptables-restore') else 'forward_policy_touched'  # rtp2/restore: the kernel graph
            # Recovery distinguishes UCI-only work from a dispatched kernel writer. C-3 (a12-16): written when the flag turns
            # true; one more UCI command of the same kind would write the very same journal again (lua/transaction.lua).
            if journal.get(flag) is not True:journal[flag]=True;journal_write(journal)
        if args[0]=='/usr/bin/rtp2.sh':apply_progress(tx,'rtp-dispatch')
        output=forward_dispatch(args,journal['control_revision'],timeout)
        if args[0]=='/usr/bin/rtp2.sh':apply_progress(tx,'rtp-returned')
        return output
    # Every write (reorder, commit, UCI sync and the vendor rtp2 dispatch) runs
    # before_write() itself inside write_command, so a foreign graph after our
    # UCI moves still refuses before the vendor rebuild without a separate
    # proof here (one full diagnostic, ~6 s on the MT3000, less pre-RTP).
    apply_progress(tx,'reorder')
    backend.reorder(journal['after'],write_command=write_command)
    apply_progress(tx,'apply')
    backend.stage_budget=lambda want:stage_budget(journal,want)  # F-30: one monotonic deadline for every stage
    apply_started=time.monotonic()
    backend.fast_lanes=fctx['nowait'] is True  # a12-66: only this apply() may take the direct write of the lane layout
    try:backend.apply(write_command=write_command)
    finally:backend.stage_budget=None;backend.fast_lanes=False
    fast_path=backend.fast_path if isinstance(getattr(backend,'fast_path',None),dict) else {}
    fctx['fast']=fctx['nowait'] is True and fast_path.get('used') is True
    fctx['written_at']=time.monotonic()
    if fctx['nowait'] and not fctx['fast']:
        _flog('%s: the direct kernel write was not taken (%s); GL rebuild with its waits as before'%(NOWAIT_FALLBACK_CODE,fast_path.get('reason') or '-'))
    if journal.get('pair_transition') is not None:
        apply_progress(tx,'verify-diagnostic')
        def verify_diagnostic():
            backend.leave_source=leave
            try:return backend.diagnostic()
            finally:backend.leave_source=False
        blockers,current=verify_diagnostic()
        if fctx['fast']:
            # a12-66: the direct write is proven by the kernel below, not by GL going quiet (no transient wait)
            if blockers:nowait_gate(fctx,blockers,current)
        else:
            # GL often restarts the failed tunnel at this very moment (seen on the MT3000: VENDOR-WORKER-BUSY right
            # after a fast switch). A busy or settling vendor worker is transient: wait for it, bounded, then judge.
            waited_until=time.monotonic()+stage_budget(journal,lane[2])
            while blockers and set(blockers)<=VERIFY_TRANSIENT and time.monotonic()<waited_until:
                time.sleep(VERIFY_POLL);blockers,current=verify_diagnostic()
            if blockers:raise Refused(blockers[0])
        apply_progress(tx,'verify-kernel')
        destination=journal['pair_transition']['destination_role']
        proof=backend.attest_policy(current)
        # a12-66 (formal model NO-GIVE-UP): GL's stale rebuilds may land again right after a re-assert: retried inside a short bound while
        # fast_watch re-asserts or waits for its spacing (fenced writer without before_write: the pre-write fingerprint is no longer the kernel)
        import switch_nowait
        bound_until=time.monotonic()+(switch_nowait.REASSERT_LIMIT+1)*switch_nowait.REASSERT_SPACING
        while ((proof.get('verified') is not True or proof.get('role')!=destination) and fctx['fast']
               and time.monotonic()<bound_until and not transaction_expired(journal)):
            watch=fast_watch(backend,fctx,journal,lambda args,timeout=5:forward_dispatch(args,journal['control_revision'],timeout))
            if watch=='none':break
            if watch=='wait':time.sleep(VERIFY_POLL)
            proof=backend.attest_policy(current)
        if proof.get('verified') is not True or proof.get('role')!=destination:
            raise Refused('KERNEL-POLICY-UNVERIFIED')
        if fctx['fast']:
            _flog('%s: pair %s -> %s written directly to the kernel in %.1f s (swap %s ms, lanes %s); GL not awaited, kernel attested'%(
                NOWAIT_CODE,journal.get('source'),journal.get(destination,destination),time.monotonic()-apply_started,
                fast_path.get('swap_ms',0),fast_path.get('lanes',0)))
    try:atomic_json(FAST_CONTEXT,{'tx':tx,'nowait':fctx['nowait'],'fast':fctx['fast'],'reassert':fctx['reassert'],'written_at':fctx.get('written_at')})
    except OSError:pass  # the parent then keeps the old rule (no tolerance, no re-assert)
    apply_progress(tx,'done')


def transition_kind(source,target):
    source_protocol=source.get('protocol') or source['id'].split(':',1)[0]
    target_protocol=target.get('protocol') or target['id'].split(':',1)[0]
    if source_protocol!=target_protocol:return 'protocol'
    if source.get('vendor_tunnel_id')!=target.get('vendor_tunnel_id'):return 'channel'
    return 'server'


def _source_restarted_only(current,selection):
    """a12-57 W1c: True when the measured pair differs from the selection ONLY in the source's vendor generation / kernel binding
    (GL restarted the failed source: new generation, new ifindex) - same id, protocol, interface and vendor tunnel - and the
    target and the digest otherwise match the selection's vendor_identity. Lua: backend.source_restarted_only."""
    try:
        old,new=selection['source'],current['source']
        if any(new.get(key)!=old.get(key) for key in ('id','protocol','interface','vendor_tunnel_id')):return False
        from failure_diagnosis import profile_identity
        rows={'source':{'profile':profile_identity(old),'kernel':old['kernel_binding']},
              'target':{'profile':profile_identity(current['target']),'kernel':current['target']['kernel_binding']}}
        return rows['source']['profile'] is not None and digest(rows)==selection.get('vendor_identity')
    except (KeyError,TypeError,AttributeError):return False


def assert_selection(backend,selection,leave_source=False,fctx=None):
    """Fresh configured binding/epoch proof immediately before a forward write.

    Recovery rollback deliberately does not use this gate: it must remain
    possible after a vendor change invalidates the forward-action evidence.
    leave_source (a12-57 W1c; only a switch AWAY from the source, with or without lanes): GL restarting the
    failed source during the switch changes only its generation and kernel binding - that alone is not a changed profile.
    """
    backend.leave_source=bool(leave_source)
    try:blockers,current=backend.diagnostic()
    finally:backend.leave_source=False
    if blockers:nowait_gate(fctx,blockers,current)  # a12-66: GL-busy blockers alone do not refuse a no-wait pair switch
    identity=selection.get('vendor_identity')
    if (not isinstance(identity,str) or not re.fullmatch(r'[a-f0-9]{64}',identity)
            or not current or (current.get('vendor_identity')!=identity and not (leave_source and _source_restarted_only(current,selection)))
            or current.get('proof_scope','external-lan')!=selection.get('proof_scope','external-lan')
            or current.get('hash')!=selection.get('hash')
            or any(current[role]['id']!=selection[role]['id'] for role in ('source','target'))):
        raise Refused('PROFILE-IDENTITY-CHANGED')
    return current


def require_control_revision(expected):
    """Stop rotates this RAM marker even when its flash latch is deduplicated."""
    if not isinstance(expected,str) or not re.fullmatch(r'[a-f0-9]{32}',expected):raise Refused('CLIENT-STOP')
    try:record=read_json(RUNTIME/'auto-control-revision.json',{})
    except (OSError,ValueError):raise Refused('CLIENT-STOP') from None
    if not isinstance(record,dict) or set(record)!={'revision'} or record['revision']!=expected:
        raise Refused('CLIENT-STOP')


def stop_after(stopped,started,now=None):
    """F-155-5 (fault matrix 09.11.2026): the stop latch was written after a transaction began. Only a stamp the wall clock
    has passed is compared: the router has no RTC, after a backward clock step a latch (floored at the owner's marker, T1)
    stands ahead of the clock and aborted every failover CLIENT-STOP until the clock caught up. A Stop or give-up during
    the transaction is still caught: it also rotates the control revision (require_control_revision, checked right before).
    Lua: transaction.stop_after."""
    requested=stopped.get('requested',0) if isinstance(stopped,dict) else 0
    now=time.time() if now is None else now
    return requested>=started and (requested<=now or not math.isfinite(requested))


def stop_vendor(process,args):
    """Stop a dispatched command; rtp2.sh first gets SIGTERM so its trap removes its lock.

    The result stays a failure either way (fail closed); the wait is bounded.
    """
    if args and args[0]=='/usr/bin/rtp2.sh':
        try:process.terminate()
        except ProcessLookupError:return
        for _ in range(int(RTP_TERM_GRACE*10)):  # bounded by count, not by a clock
            if process.poll() is not None:return
            time.sleep(.1)
    try:process.kill()
    except ProcessLookupError:pass


@drops_view
def forward_dispatch(args,control_revision,timeout=5):
    """a12-41: the takeover journal times the dispatched command (nothing extra with the gate off); the work is _forward_dispatch."""
    stamp=takeover_journal.t0()
    if stamp is None:return _forward_dispatch(args,control_revision,timeout)
    try:output=_forward_dispatch(args,control_revision,timeout)
    except subprocess.CalledProcessError as error:
        takeover_journal.cmd(args,error.returncode,stamp);raise
    except BaseException:
        takeover_journal.cmd(args,'error',stamp);raise
    takeover_journal.cmd(args,0,stamp)
    return output


def _forward_dispatch(args,control_revision,timeout=5):
    """Fence dispatch against Stop; never wait on a command under the UI lock.

    An already dispatched vendor command can remain in flight after Stop.
    Inherit the owning apply child's process group for its existing cleanup.
    """
    from auto_control import control_lock
    with control_lock(RUNTIME):
        require_control_revision(control_revision)
        process=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    try:output,_=process.communicate(timeout=timeout)
    except BaseException:
        stop_vendor(process,args)
        # A vendor grandchild can retain stdout after its parent is killed.
        # The enclosing apply group owns descendant cleanup; never wait here
        # without a bound and prevent a delayed pipe EOF from blocking Stop.
        try:process.communicate(timeout=1)
        except subprocess.TimeoutExpired:
            if process.stdout:process.stdout.close()
            if process.stderr:process.stderr.close()
        raise
    if process.returncode:raise subprocess.CalledProcessError(process.returncode,args)
    if len(output)>2*1024*1024:raise Refused('NATIVE-SYSTEM-001')
    return output


def monotonic_lease(settings,until,wall=None,mono=None):
    """Freeze the elapsed-time lease on first observation; NTP cannot extend it."""
    wall=time.time() if wall is None else wall
    mono=time.monotonic() if mono is None else mono
    trial=settings.get('native_trial')
    if not isinstance(trial,str) or not trial or not wall<until<=wall+14400:
        return 0,'BOUNDED-DEADLINE-REQUIRED'
    identity=digest({'trial':trial,'until':until})
    path=RUNTIME/'native-lease.json'
    missing=object()
    try:record=read_json(path,missing)
    except (OSError,ValueError):return 0,'LEASE-INTEGRITY-FAILED'
    if record is not missing:
        if not isinstance(record,dict):return 0,'LEASE-INTEGRITY-FAILED'
        data=record.get('data')
        if not isinstance(data,dict) or record.get('sha256')!=digest(data):return 0,'LEASE-INTEGRITY-FAILED'
        end=data.get('monotonic_until');start=data.get('monotonic_start')
        if (not isinstance(data.get('identity'),str) or not re.fullmatch(r'[a-f0-9]{64}',data['identity'])
                or type(end) not in (int,float) or type(start) not in (int,float)
                or not math.isfinite(end) or not math.isfinite(start)
                or not 0<=start<=mono or not start<=end<=start+14400):
            return 0,'LEASE-INTEGRITY-FAILED'
        if data.get('identity')==identity:
            return end,None
    data={'identity':identity,'monotonic_start':mono,'monotonic_until':mono+until-wall}
    try:atomic_json(path,{'data':data,'sha256':digest(data)})
    except (OSError,ValueError):return 0,'LEASE-STORAGE-FAILED'
    return data['monotonic_until'],None


def transaction_expired(journal,wall=None,mono=None):
    wall=time.time() if wall is None else wall
    mono=time.monotonic() if mono is None else mono
    return wall>=journal['deadline'] or (journal.get('monotonic_deadline') is not None and mono>=journal['monotonic_deadline'])


def _return_check_settings(backend,rescue):
    """a12-40: settings of the pair_return late recheck - fresh policy settings, with the rescue marker when the decider used the
    short check (rescue / priority return). Lua: transaction.return_check_settings."""
    settings=backend.policy()['settings']
    if rescue is True:
        from recovery_settings import rescue_settings
        return rescue_settings(settings)
    return settings


def attempt(backend,selection,until,trial,probe_evidence=None,control_revision=None,manual_request_id=None,request_source=None,pair_destination=None,pair_session_order=None,on_dispatch=None,pair_reapply=False,pair_return=False,pair_rescue_check=False):
    global PROOF_SCOPE
    PROOF_SCOPE=selection.get('proof_scope','external-lan')
    if manual_request_id is not None and (trial or not isinstance(manual_request_id,str) or not re.fullmatch(r'[a-f0-9]{32}',manual_request_id)):
        raise Refused('MANUAL-REQUEST-INVALID')
    if type(pair_reapply) is not bool or pair_reapply and (manual_request_id is not None or pair_destination is None):raise Refused('MANUAL-REQUEST-INVALID')
    if type(pair_return) is not bool or pair_return and (manual_request_id is not None or pair_destination!='source' or pair_reapply):raise Refused('MANUAL-REQUEST-INVALID')
    # a12-40 (Nano round 9, attempt-pair-return-full-stable): the return's late recheck uses the SAME stability rule as the decider
    # (rescue/priority: min(primary_stable, rescue_stable) s, recovery_settings.rescue_settings over FRESH settings), not always the full
    # primary_stable (which refused or delayed a priority/rescue return the decider had proven). Lua: transaction.attempt opts.pair_rescue_check
    if type(pair_rescue_check) is not bool or pair_rescue_check and not pair_return:raise Refused('MANUAL-REQUEST-INVALID')
    if pair_destination is not None and (manual_request_id is None and not pair_reapply and not pair_return or pair_destination not in ('source','target') or PROOF_SCOPE!='router-probed-ipv4'):
        raise Refused('MANUAL-REQUEST-INVALID')
    if pair_session_order is not None and (trial or PROOF_SCOPE!='router-probed-ipv4'):raise Refused('MANUAL-REQUEST-INVALID')
    if not pair_reapply:  # a repair of the rules of the carrying channel moves nothing
        pinned=key_unaccepted(selection[pair_destination or 'target']['id'])
        if pinned:raise Refused(pinned)
    if control_revision is None:
        from auto_control import current_revision
        control_revision=current_revision(RUNTIME)
    bind_policy_context(backend,selection)
    require_control_revision(control_revision)
    assert_selection(backend,selection)
    from auto_control import normalize_request_source
    def publish_transition(value):
        if pair_context is not None:
            fields=pair_event_fields(journal)
            value=dict(fields,**value)
            if 'from_role' not in value:value.pop('transition_kind',None)
        value=dict(value,transition_source=normalize_request_source(request_source) if manual_request_id is not None else 'test' if trial else 'automatic')
        if pair_context is not None:value.update(destination_role=destination,destination_profile_id=selection[destination]['id'])
        publish(value)
    def publish_committed(value):
        # After the journal says COMMITTED the switch is done: a history write failure (full flash, corrupt
        # history) is reported as history_error and must never roll traffic back onto the failed channel.
        if pair_context is not None:
            value=dict(pair_event_fields(journal,completed=True,outcome='policy-verified' if pair_reapply else 'committed'),**value)
            value.update(readiness_verified=True,kernel_policy_verified=True,kernel_proof=kernel)
        try:publish_transition(value)
        except (Refused,OSError,ValueError,KeyError,TypeError):
            atomic_json(STATE,dict(value,time=time.time(),history_error='HISTORY-001'))
    cause='OPERATOR-TRIAL' if trial else 'SOURCE-FAILED' if probe_evidence and probe_evidence.get('source_streak_met') is True else 'SOURCE-HEALTH-UNKNOWN'
    if manual_request_id is not None:cause='OPERATOR-MANUAL'
    if pair_reapply:cause='KERNEL-POLICY-UNVERIFIED'
    if pair_return:cause='PRIMARY-STABLY-RECOVERED'

    before=selection['order'];after=list(before)
    i=after.index(selection['source_rule']);j=after.index(selection['target_rule'])
    if pair_destination is None and ((i>j and selection['direction']=='first') or (i<j and selection['direction']=='last')):
        raise Refused('SOURCE-ORDER-MISMATCH')
    pair_context=None
    kernel_before=None
    destination=pair_destination or 'target'
    if pair_session_order is not None:
        from pair_policy import transition,desired_order
        try:
            pair_context=transition(selection,pair_session_order,destination)
            after=desired_order(pair_context,before,destination)
        except (ValueError,TypeError,KeyError):raise Refused('POLICY-IDENTITY-CHANGED') from None
    elif pair_destination is not None:raise Refused('MANUAL-REQUEST-INVALID')
    if pair_reapply and after!=before:raise Refused('POLICY-IDENTITY-CHANGED')
    if pair_context is not None:
        kernel_before=backend.attest_policy(selection)
        fingerprint=kernel_before.get('kernel_fingerprint')
        if (not (kernel_before.get('verified') is True or kernel_before.get('repairable_missing') is True)
                or not isinstance(fingerprint,str) or not re.fullmatch('[a-f0-9]{64}',fingerprint)):
            raise Refused('KERNEL-POLICY-UNVERIFIED')
        if pair_return and (kernel_before.get('verified') is not True or kernel_before.get('role')!='target'
                            or backend.recovery_ready(selection['source']['id'],_return_check_settings(backend,pair_rescue_check)) is not True):
            raise Refused('SOURCE-NOT-HEALTHY')
        from rtp_boot import assess,prepare
        try:assess()
        except (OSError,ValueError):raise Refused('RTP-BOOT-PRECONDITION-UNVERIFIED') from None
        prepare(control_revision)  # Read-only pins/paths and foreign graph passed before any dispatch charge.
    if trial:
        require_control_revision(control_revision)
        baseline=backend.policy()['settings'].get('native_baseline_exit')
        if not baseline or trace(selection['source'])!=baseline:raise Refused('LAN-BASELINE-NOT-SOURCE')
        require_control_revision(control_revision)
        if trace(selection['target'])==baseline:raise Refused('RESERVE-EXIT-NOT-DISTINCT')
        require_control_revision(control_revision)
    assert_selection(backend,selection)
    require_control_revision(control_revision)
    if pair_context is None:after[i],after[j]=after[j],after[i]
    tx=uuid.uuid4().hex
    wall=time.time();mono=time.monotonic()
    lease_end,lease_error=monotonic_lease(backend.policy()['settings'],until,wall,mono)
    if lease_error:raise Refused(lease_error)
    lane_extra=budget_of(backend)[3]  # a12-57 W1: 0 without lane tunnels above the pair
    leave=pair_context is not None and destination=='target' and not pair_return and not pair_reapply  # W1c
    fctx=None  # a12-66: the child's no-wait context (FAST_CONTEXT), read after the worker
    def check_selection():
        # fctx only when the no-wait path is on: the old call (and its test doubles) stay exactly as before
        extra={'fctx':fctx} if fctx and fctx.get('nowait') else {}
        return assert_selection(backend,selection,True,**extra) if leave else assert_selection(backend,selection,**extra)
    def fenced_write(args,timeout=5):return forward_dispatch(args,control_revision,timeout)
    def attest_destination(with_watch=False):
        """The destination's kernel proof (and the fast_watch result: 'wait' = GL drifted again inside the re-assert spacing, Codex R4)."""
        proof=backend.attest_policy(dict(selection,order=list(after)));watch='none'
        if proof.get('verified') is not True or proof.get('role')!=destination:
            watch=fast_watch(backend,fctx,journal,fenced_write)
            if watch=='reasserted':proof=backend.attest_policy(dict(selection,order=list(after)))
        return (proof,watch) if with_watch else proof
    journal={'tx':tx,'phase':'ARMED','before':before,'after':after,'hash':selection['hash'],
             'source':selection['source']['id'],'target':selection['target']['id'],
             'deadline':min(until,wall+TRANSACTION_SECONDS+lane_extra),'monotonic_deadline':min(lease_end,mono+TRANSACTION_SECONDS+lane_extra),'lease_monotonic_until':lease_end,'trial':trial,'trial_nonce':backend.policy()['settings'].get('native_trial'),
             'pid':None,'started':time.time(),'vendor_identity':selection['vendor_identity'],
             'process_bindings':selection.get('process_bindings'),
             'proof_scope':PROOF_SCOPE,
             'control_revision':control_revision,
             'vendor_profiles':{role:{key:selection[role].get(key) for key in ('id','protocol','interface','vendor_tunnel_id','vendor_generation')} for role in ('source','target')}}
    if manual_request_id is not None:journal['manual_request_id']=manual_request_id
    if pair_context is not None:journal['pair_transition']=pair_context
    if pair_context is not None:
        journal.update(kernel_before_fingerprint=kernel_before['kernel_fingerprint'],kernel_before_verified=kernel_before.get('verified') is True,
                       forward_policy_touched=False,rtp_dispatched=False)
    journal['transition_source']=normalize_request_source(request_source) if manual_request_id is not None else 'test' if trial else 'automatic'
    if pair_reapply:journal['activation_reapply']=True
    publish_transition({'state':'ARMED','source':journal['source'],'target':journal['target'],'trial':trial,'reason':cause,'phase_evidence':journal.get('phase_evidence',[]),'probe_evidence':probe_evidence,'transition_kind':transition_kind(selection['source'],selection['target'])})
    require_control_revision(control_revision)
    journal_write(journal)
    from auto_control import control_lock
    process=None
    try:
        # A Stop after the durable ARMED write belongs to the same cleanup as
        # a refused spawn. Otherwise no child exists, yet the journal stays
        # open forever and blocks every later manual/automatic transition.
        require_control_revision(control_revision)
        with control_lock(RUNTIME):
            require_control_revision(control_revision)
            process=subprocess.Popen([sys.executable,__file__,'apply',tx],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
            # The child cannot write until its PID/APPLYING journal is released below.
            # Charge the shared attempt budget only for an actual dispatched worker.
            if on_dispatch is not None:on_dispatch()
    except BaseException as error:
        if process is not None:
            try:os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            process.wait()
        journal['failure_detail']=record_attempt_failure(tx,'dispatch',error,mono)
        journal.update(phase='ROLLED-BACK',reason='FAILED-BEFORE-APPLY',finished=time.time())
        if pair_context is not None:journal['restored_order']=list(before)
        journal_write(journal)
        if pair_context is not None:
            journal.update(restore_before_order=list(before),restore_before_verified=False)
            fields=pair_event_fields(journal,completed=True,outcome='refused',restoring=True)
            code=str(error) if isinstance(error,Refused) else 'NATIVE-SYSTEM-001'
            publish_transition(dict(fields,state='ROLLED-BACK',reason='TRANSACTION-FAILED',source=journal['source'],target=journal['target'],blockers=[code]))
        raise
    journal.update(pid=process.pid,phase='APPLYING')
    released=False;stage='arming'
    settled=False  # a12-65 B1: the confirmed return already closed the journal (ROLLED-BACK on the primary)
    try:
        publish_transition({'state':'APPLYING','source':journal['source'],'target':journal['target'],'trial':trial,'reason':cause,'phase_evidence':journal.get('phase_evidence',[]),'probe_evidence':probe_evidence,'transition_kind':transition_kind(selection['source'],selection['target'])})
        journal_write(journal);released=True
        stage='worker-wait'
        # Bounded by the declared transaction, never shorter than the child's
        # own RTP/quiet budget: the parent must not SIGKILL a running rtp2.sh.
        process.wait(timeout=max(1,journal['monotonic_deadline']-time.monotonic()+WORKER_WAIT_GRACE))
        stage='post-apply'
        if pair_context is not None:
            saved=journal_read()
            if saved.get('tx')!=tx or saved.get('pid')!=process.pid:raise Refused('JOURNAL-INTEGRITY-FAILED')
            journal=saved  # Keep the apply child's precise dispatch/ownership evidence.
        if process.returncode:
            result=read_json(RUNTIME/'native-apply-result.json',{})
            code=result.get('code')if isinstance(result,dict)and result.get('tx')==tx else None
            raise Refused(code if isinstance(code,str)and re.fullmatch('[A-Z][A-Z0-9_-]{0,95}',code)else'VENDOR-APPLY-FAILED')
        if pair_context is not None:
            saved_ctx=read_json(FAST_CONTEXT,{})
            if isinstance(saved_ctx,dict) and saved_ctx.get('tx')==tx:
                fctx={'nowait':saved_ctx.get('nowait') is True,'fast':saved_ctx.get('fast') is True,'reassert':saved_ctx.get('reassert'),
                      'written_at':saved_ctx.get('written_at')}  # time.monotonic() is system-wide: the child's stamp holds here too
        if backend.order()!=(after,selection['hash']):raise Refused('POLICY-CHANGED-DURING-APPLY')
        if pair_context is not None:
            kernel=attest_destination()
            if kernel.get('verified') is not True or kernel.get('role')!=destination:raise Refused('KERNEL-POLICY-UNVERIFIED')
        if pair_reapply:
            # No rule order changed. The repair proves compiled marking, not Internet success on
            # a possibly failed selected VPN. Normal failover still evaluates the router probes.
            check_selection();require_control_revision(control_revision)
            backend.guard(backend.devices(),control_revision=control_revision)
            with control_lock(RUNTIME):
                require_control_revision(control_revision)
                journal.update(phase='ROLLED-BACK',restored_order=list(before),kernel_confirmed=time.time(),
                               finished=time.time(),reason='KERNEL-POLICY-VERIFIED')
                journal_write(journal)
            publish_committed({'state':'OBSERVING','source':journal['source'],'target':journal['target'],
                               'reason':'KERNEL-POLICY-VERIFIED','policy_reapplied':True,'proof_scope':PROOF_SCOPE})
            return
        stage='trace'
        if pair_context is not None:
            # C-1 (a12-16, fastest operator switch): the destination's kernel policy is attested just above, so the LAN
            # blackout of guard() ends here: the VPN-only guard (the same checks first), then the exit trace (DNS, two
            # HTTPS, the TLS exit lookup through the tunnel) with LAN traffic already on the destination. Its failure is
            # refused and rolled back as before. Lua: transaction.attempt.
            check_selection()
            require_control_revision(control_revision)
            backend.guard(backend.devices(),control_revision=control_revision)
        target_exit=trace(selection[destination])
        check_selection()
        require_control_revision(control_revision)
        if pair_context is None:backend.guard(backend.devices(),control_revision=control_revision)
        journal.update(phase='WAIT-CLIENT',expected_exit=target_exit);journal_write(journal)
        publish_transition({'state':'WAIT-CLIENT','tx':tx,'expected_exit':target_exit,'deadline':journal['deadline'],'source':journal['source'],'target':journal['target'],'trial':trial,'phase_evidence':journal.get('phase_evidence',[]),
                          'requires':'LAN client DNS/HTTPS and exit IP confirmation; no confirmation means rollback'})
        stage='confirmation'
        while not transaction_expired(journal) and not STOP:
            require_control_revision(control_revision)
            stopped=read_json(PERSIST/'native-stop.json',{})
            if stop_after(stopped,journal['started']):raise Refused('CLIENT-STOP')
            if fctx and fctx.get('fast'):fast_watch(backend,fctx,journal,fenced_write)  # a12-66: GL rewrote the pair's jumps -> written again (bounded)
            confirmation=read_json(RUNTIME/'native-confirm.json',{})
            if PROOF_SCOPE=='router-probed-ipv4':
                # Explicit router-only mode: these are bound tunnel probes,
                # never an external-LAN or hosted-forwarding acknowledgement.
                measured=probe(selection[destination])
                require_control_revision(control_revision)
                if (measured.get('code') is None and measured.get('dns_ok') is True
                        and measured.get('https_success',0)>=2 and trace(selection[destination])==target_exit):
                    confirmation={'tx':tx,'exit_ipv4':target_exit,'dns_ok':True,'https_ok':True,
                                  'time':time.time(),'proof_scope':PROOF_SCOPE}
            from native_proof import matches
            if (confirmation.get('tx')==tx and confirmation.get('exit_ipv4')==target_exit
                    and matches(confirmation,journal)
                    and confirmation.get('dns_ok') is True and confirmation.get('https_ok') is True
                    and journal['started']<=confirmation.get('time',0)<=time.time()
                    and time.time()-confirmation.get('time',0)<=30):
                if backend.order()!=(after,selection['hash']):raise Refused('EXTERNAL-POLICY-CHANGE')
                deferred=False
                if pair_context is not None:
                    kernel,watch=attest_destination(True)
                    bad_kernel=kernel.get('verified') is not True or kernel.get('role')!=destination
                    if bad_kernel and watch=='wait':deferred=True  # a12-66: confirm again on the next pass, re-asserts left
                    elif bad_kernel:raise Refused('KERNEL-POLICY-UNVERIFIED')
                    # Nano X1 (a12-66): GL's worker still busy -> COMMITTED waits (bounded), the LAN already runs on the destination
                    if (not deferred and fctx and fctx.get('fast') and PROOF_SCOPE=='router-probed-ipv4'
                            and callable(getattr(backend,'vendor_busy',None))):  # router-probed: a fresh confirmation every pass (Nano r2 X2)
                        import switch_nowait
                        left=journal['monotonic_deadline']-time.monotonic() if journal.get('monotonic_deadline') is not None else None
                        if switch_nowait.hold(backend.vendor_busy() is True,time.monotonic(),fctx.get('written_at'),None,left):
                            if not fctx.get('hold_logged'):
                                fctx['hold_logged']=True
                                _flog(NOWAIT_BUSY_CODE+': GL still busy - COMMITTED waits for it (bounded), the LAN already runs on the destination')
                            deferred=True
                if deferred:
                    time.sleep(1);continue
                if trace(selection[destination])!=target_exit:raise Refused('EXIT-CHANGED')
                check_selection()
                require_control_revision(control_revision)
                if backend.order()!=(after,selection['hash']):raise Refused('EXTERNAL-POLICY-CHANGE')
                # K5 (formal model 03.11.2026): the revision check and the COMMITTED write under the control lock, as
                # the manual hold below: a Stop (it rotates the revision under this lock) is before or after, never between
                with control_lock(RUNTIME):
                    require_control_revision(control_revision)
                    # Review F-29 (06.11.2026): the loop checked the deadline before the probe; a probe that crossed it cannot commit.
                    if STOP:raise Refused('CLIENT-STOP')
                    if transaction_expired(journal):raise Refused('TRANSACTION-EXPIRED')
                    journal.update(phase='COMMITTED',confirmed=time.time())
                    if pair_return:
                        # a12-65 B1: the confirmed return closes the journal in the same write (COMMITTED noted in the phase evidence)
                        note_phase(journal,'COMMITTED');settle_return(journal,cause);settled=True
                    journal_write(journal)
                from switch_timing import record as record_switch_time
                record_switch_time(PERSIST,journal['confirmed']-journal['started'])  # page countdown only
                # The move is confirmed: end the LAN flows still NATed to the channel just left (a code, never a failure).
                reset_old_flows(backend,journal,destination)
                if manual_request_id is not None:
                    with control_lock(RUNTIME):
                        require_control_revision(control_revision)
                        journal.update(phase='HELD-ON-RESERVE',reason='OPERATOR-MANUAL',reserve_healthy=True);journal_write(journal)
                    publish_committed({'state':'OBSERVING' if destination=='source' else'STOPPED-ON-RESERVE','reason':'OPERATOR-MANUAL','source':journal['source'],'target':journal['target'],
                             'original_restored':False,'reserve_healthy':True,'trial':False,'tx':tx})
                    return
                if trial and not finish_committed(backend,journal,'TRIAL-PASSED'):return
                require_control_revision(control_revision)
                try:
                    if not pair_return:atomic_json(CERT,{'hash':selection['hash'],'source':selection['source']['id'],
                                     'target':selection['target']['id'],'direction':selection['direction'],'settings_hash':selection.get('settings_hash'),
                                     'vendor_identity':selection['vendor_identity'],'proof_scope':PROOF_SCOPE,'time':time.time(),'until':until})
                except (OSError,ValueError):pass  # without the certificate the next start runs a new trial; traffic stays switched
                publish_committed({'state':'ARMED' if trial else 'OBSERVING' if pair_context is not None and destination=='source' else 'COMMITTED','tx':tx,'source':journal['source'],'target':journal['target'],
                                  'until':until,'trial':trial,'phase_evidence':journal.get('phase_evidence',[]),'transition_kind':transition_kind(selection['source'],selection['target']),'reason':'TRIAL-PASSED' if trial else 'CLIENT-CONFIRMED','guard':'VPN-only; IPv6 forwarded traffic blocked'})
                return
            time.sleep(1)
        raise Refused('CLIENT-CONFIRMATION-TIMEOUT')
    except BaseException as error:
        failure_code=str(error) if isinstance(error,Refused) and re.fullmatch(r'[A-Z0-9_-]{1,96}',str(error)) else 'NATIVE-SYSTEM-001'
        failure_detail=record_attempt_failure(tx,stage,error,mono)
        # A failed shell may already have exited while its children still run.
        # SIGTERM first lets a still-running rtp2.sh remove its lock; bounded.
        try:os.killpg(process.pid,signal.SIGTERM)
        except ProcessLookupError:pass
        else:
            for _ in range(int(RTP_TERM_GRACE*10)):  # bounded by count, not by a clock
                if process.poll() is not None:break
                time.sleep(.1)
        try:os.killpg(process.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        process.wait()
        # a12-65 B1: a refusal after the return was confirmed and closed never rolls the closed return back onto the reserve
        if settled:raise
        if pair_context is not None:
            saved=journal_read()
            if saved.get('tx')==tx and saved.get('pid')==process.pid:journal=saved
            journal['failure_code']=failure_code;journal['failure_detail']=failure_detail;journal_write(journal)
        if not released and backend.order()==(before,selection['hash']):
            journal.update(phase='ROLLED-BACK',reason='FAILED-BEFORE-APPLY');journal_write(journal)
        else:rollback_counted(backend,journal,'TRANSACTION-FAILED')
        if pair_context is None:publish_transition(dict(state='ROLLED-BACK',reason='TRANSACTION-FAILED',source=journal['source'],target=journal['target'],trial=trial,phase_evidence=journal.get('phase_evidence',[]),blockers=[failure_code]))
        raise


@drops_view
def instant_manual(backend,selection,until,control_revision,manual_request_id,request_source,pair_destination,pair_session_order,kernel_before=None):
    """Owner button with Auto running: switch at once to a channel the monitor has just seen alive.

    Measured on the MT3000 (30 Oct 2026, beta7): the full guarded transaction took 42 s for a manual return,
    yet the traffic itself moves in one atomic kernel write. Here the switch runs in this supervisor without an
    apply child, without a proof per write, without the exit trace and the confirmation wait: one kernel
    attestation before, the committed UCI order, the atomic fast path, one attestation after. The journal and its
    dispatch markers are the same as in attempt(), so a crash or a refused step still rolls back the usual way.
    Auto keeps watching the chosen channel afterwards; a failure there is handled by the normal rules.
    """
    global PROOF_SCOPE
    PROOF_SCOPE=selection.get('proof_scope','external-lan')
    if (not isinstance(manual_request_id,str) or not re.fullmatch(r'[a-f0-9]{32}',manual_request_id)
            or pair_destination not in ('source','target') or PROOF_SCOPE!='router-probed-ipv4' or pair_session_order is None):
        raise Refused('MANUAL-REQUEST-INVALID')
    pinned=key_unaccepted(selection[pair_destination]['id'])
    if pinned:raise Refused(pinned)
    from auto_control import normalize_request_source,control_lock
    from pair_policy import transition,desired_order
    bind_policy_context(backend,selection)
    require_control_revision(control_revision)
    before=selection['order']
    try:
        pair_context=transition(selection,pair_session_order,pair_destination)
        after=desired_order(pair_context,before,pair_destination)
    except (ValueError,TypeError,KeyError):raise Refused('POLICY-IDENTITY-CHANGED') from None
    if kernel_before is None:kernel_before=backend.attest_policy(selection)  # the caller's attestation of this very selection is reused
    fingerprint=kernel_before.get('kernel_fingerprint')
    if (not (kernel_before.get('verified') is True or kernel_before.get('repairable_missing') is True)
            or not isinstance(fingerprint,str) or not re.fullmatch('[a-f0-9]{64}',fingerprint)):
        raise Refused('KERNEL-POLICY-UNVERIFIED')
    from rtp_boot import assess,prepare
    try:assess()
    except (OSError,ValueError):raise Refused('RTP-BOOT-PRECONDITION-UNVERIFIED') from None
    prepare(control_revision)
    tx=uuid.uuid4().hex;wall=time.time();mono=time.monotonic()
    settings=backend.policy()['settings']
    lease_end,lease_error=monotonic_lease(settings,until,wall,mono)
    if lease_error:raise Refused(lease_error)
    lane_extra=budget_of(backend)[3]  # a12-57 W1: 0 without lane tunnels above the pair
    source=normalize_request_source(request_source)
    journal={'tx':tx,'phase':'APPLYING','before':before,'after':after,'hash':selection['hash'],
             'source':selection['source']['id'],'target':selection['target']['id'],
             'deadline':min(until,wall+TRANSACTION_SECONDS+lane_extra),'monotonic_deadline':min(lease_end,mono+TRANSACTION_SECONDS+lane_extra),'lease_monotonic_until':lease_end,
             'trial':False,'trial_nonce':settings.get('native_trial'),'pid':None,'started':wall,
             'vendor_identity':selection['vendor_identity'],'process_bindings':selection.get('process_bindings'),'proof_scope':PROOF_SCOPE,
             'control_revision':control_revision,'manual_request_id':manual_request_id,'pair_transition':pair_context,
             'vendor_profiles':{role:{key:selection[role].get(key) for key in ('id','protocol','interface','vendor_tunnel_id','vendor_generation')} for role in ('source','target')},
             'kernel_before_fingerprint':fingerprint,'kernel_before_verified':kernel_before.get('verified') is True,
             # Both writers are marked as dispatched in this single durable write (one flash write instead of three):
             # recovery then treats the kernel as possibly changed, the conservative reading. Which writer really
             # ran is kept in memory for this process's own error handling.
             'forward_policy_touched':True,'rtp_dispatched':True,'transition_source':source,'manual_instant':True}
    def publish_pair(value):
        publish(dict(value,transition_source=source,destination_role=pair_destination,destination_profile_id=selection[pair_destination]['id']))
    # a12-70: read before the APPLYING event - a refusal here (FAST-RULES) wrote nothing and publishes nothing (Lua: manual.instant_manual).
    # Nano dfd43452 X1: the native path too - without it a layout the instant write cannot take (not two pair tunnels after the lane
    # skip) committed the UCI order and fell to the vendor rebuild without the confirmation wait; the Lua core refuses it here
    tunnels=instant_tunnels(backend,after)
    if lua_core_enabled():
        # The Lua core writes the APPLYING journal itself (fenced) and refuses when the current journal is not settled.
        publish_pair(dict(pair_event_fields(journal),state='APPLYING',source=journal['source'],target=journal['target'],trial=False,reason='OPERATOR-MANUAL',
                          manual_instant=True,lua_core=True,transition_kind=transition_kind(selection['source'],selection['target'])))
        try:
            result=lua_instant_switch(backend,selection,journal,pair_destination,after,tunnels)
            for name,seconds in result.get('stages') or []:manual_stamp('lua-'+str(name)[:24])
            journal=journal_read()
            if journal.get('tx')!=tx or journal.get('phase')!='HELD-ON-RESERVE':raise Refused('MANUAL-COMPLETION-UNVERIFIED')
            kernel=backend.attest_policy(dict(selection,order=list(after)))
            if kernel.get('verified') is not True or kernel.get('role')!=pair_destination:raise Refused('KERNEL-POLICY-UNVERIFIED')
            if not backend.guard_exists():backend.guard(backend.devices(),control_revision=control_revision)
            return kernel
        except BaseException as error:
            code=str(error) if isinstance(error,Refused) and re.fullmatch(r'[A-Z0-9_-]{1,96}',str(error)) else 'NATIVE-SYSTEM-001'
            saved=journal_read()
            if saved.get('tx')==tx:journal=saved
            journal['failure_code']=code;journal['failure_detail']=record_attempt_failure(tx,'lua-instant',error,mono)
            # A lost helper answer with the durable journal still APPLYING is no proof of "nothing written" (F-20).
            if lua_rollback_required(error,saved,tx) or journal.get('phase')=='HELD-ON-RESERVE':
                journal_write(journal);rollback_counted(backend,journal,'TRANSACTION-FAILED')
            elif journal.get('phase')!='ROLLED-BACK':
                journal.update(phase='ROLLED-BACK',reason='FAILED-BEFORE-APPLY',restored_order=list(before),finished=time.time());journal_write(journal)
                publish_pair(dict(pair_event_fields(journal,completed=True,outcome='refused',restoring=True),state='ROLLED-BACK',reason='TRANSACTION-FAILED',
                                  source=journal['source'],target=journal['target'],blockers=[code]))
            raise
    with control_lock(RUNTIME):
        require_control_revision(control_revision)
        journal_write(journal)
    manual_stamp('journal')
    publish_pair(dict(pair_event_fields(journal),state='APPLYING',source=journal['source'],target=journal['target'],trial=False,reason='OPERATOR-MANUAL',
                      manual_instant=True,transition_kind=transition_kind(selection['source'],selection['target'])))  # starts the history attempt
    wrote=[]
    def write_command(args,timeout=5):
        require_control_revision(control_revision)
        wrote.append(args[0])
        return forward_dispatch(args,control_revision,timeout)
    try:
        backend.reorder(after,write_command=write_command)
        manual_stamp('reordered')
        # a12-70: the manual switch takes the pair-only direct write of the lane layout too (Lua: instant_switch with lane_tunnels);
        # every other apply() keeps fast_lanes False (rollback, rescue, kernel repair, boot)
        backend.fast_lanes=True
        try:backend.apply(write_command=write_command)
        finally:backend.fast_lanes=False
        switched=time.time();manual_stamp('switched')
        if backend.order()!=(after,selection['hash']):raise Refused('POLICY-CHANGED-DURING-APPLY')
        kernel=backend.attest_policy(dict(selection,order=list(after)))
        if kernel.get('verified') is not True or kernel.get('role')!=pair_destination:raise Refused('KERNEL-POLICY-UNVERIFIED')
        if not backend.guard_exists():backend.guard(backend.devices(),control_revision=control_revision)
        manual_stamp('verified')
        with control_lock(RUNTIME):
            require_control_revision(control_revision)
            journal.update(phase='HELD-ON-RESERVE',reason='OPERATOR-MANUAL',confirmed=time.time(),reserve_healthy=True,
                           instant_seconds=round(switched-wall,3))
            journal_write(journal)
        manual_stamp('held')
    except BaseException as error:
        code=str(error) if isinstance(error,Refused) and re.fullmatch(r'[A-Z0-9_-]{1,96}',str(error)) else 'NATIVE-SYSTEM-001'
        journal['failure_detail']=record_attempt_failure(tx,'instant',error,mono);journal['failure_code']=code
        if not wrote:
            journal.update(phase='ROLLED-BACK',reason='FAILED-BEFORE-APPLY',restored_order=list(before),finished=time.time());journal_write(journal)
            publish_pair(dict(pair_event_fields(journal,completed=True,outcome='refused',restoring=True),state='ROLLED-BACK',reason='TRANSACTION-FAILED',
                              source=journal['source'],target=journal['target'],blockers=[code]))
        else:
            journal_write(journal);rollback_counted(backend,journal,'TRANSACTION-FAILED')
        raise
    return kernel  # the caller saves the hold and publishes the one completed event (one history write)


def manual_stamp(name,request_id=None):
    """Stage times of the current owner click in RAM (pair-manual-timing.json): measurement only, never fails."""
    try:
        path=RUNTIME/'pair-manual-timing.json'
        row=read_json(path,{})
        if request_id is not None and (not isinstance(row,dict) or row.get('request_id')!=request_id):row={'request_id':request_id,'stages':[]}
        if not isinstance(row,dict) or not isinstance(row.get('stages'),list) or len(row['stages'])>=32:return
        row['stages'].append([name,round(time.time(),3)]);atomic_json(path,row)
    except (OSError,ValueError,TypeError):pass


WAKE_SEEN=[None]  # the newest wake row this supervisor reacted to (each row ends one nap)


def wake_due():
    """L1: the monitor left a new row in RAM (a failed sample of an Auto channel, probe_policy.wake_row). A hint only:
    the tick that follows reads and proves everything itself. Lua: auto.wake_due."""
    from channel_model import WAKE_NAME
    try:row=read_json(RUNTIME/WAKE_NAME,{})
    except (OSError,ValueError):return False
    stamp=row.get('since',row.get('time')) if isinstance(row,dict) else None  # a heartbeat row: one wake per run of lost beats
    if type(stamp) not in (int,float) or stamp==WAKE_SEEN[0]:return False
    WAKE_SEEN[0]=stamp
    return True


def nap(seconds):
    """The supervisor's pause between pair ticks; a queued owner click or a wake row ends it at once."""
    end=time.monotonic()+seconds
    while not STOP:
        left=end-time.monotonic()
        if left<=0:return
        row=queued_click()
        if row is not None:
            manual_stamp('woke',row.get('id'));return
        if wake_due():return
        time.sleep(min(.2,left))


# Interruption codes (owner request 01.11.2026, interruption.py): why this supervisor is starting - one code per start
# in the system log and the history, decided before the recovery changes the journal or the intent. Lua: auto.start_cause.
def _interruption_context():
    import interruption
    from stats_mode import history_target
    def record(code):
        directory,limit=history_target(RUNTIME,PERSIST)
        History(directory,limit=limit).record({'state':code,'reason':code})
    return interruption,interruption.context(RUNTIME,PERSIST,record=record,stopping=lambda:STOP)


INTERRUPTION=False  # only the daemon takes part (tests call serve() with their own files)


def start_cause(phase,role=None):
    if not INTERRUPTION:return None
    try:
        interruption,ctx=_interruption_context()
        return interruption.start(ctx,phase,role)
    except Exception:return None


EXIT_CODE='SUPERVISOR-EXIT-RECOVERY'


def exit_note(code,journal):
    """a12-65 B2/B3 (private/fix-a1265/B-FIX.ru.md item 3): the supervisor ends itself on purpose when a failed switch's rollback refused
    in place (journal still ARMED/APPLYING/WAIT-CLIENT/RESTORING): one line SUPERVISOR-EXIT-RECOVERY and the RAM file
    interruption.SELF_EXIT, so the next start reads RESTART-SELF-RECOVERY with the code instead of 'crash or kill'. Never raises.
    Lua: auto.exit_note"""
    try:
        import interruption
        j=journal if isinstance(journal,dict) else {}
        phase=j.get('phase') if isinstance(j.get('phase'),str) else 'none'
        failure=j.get('failure_code') if isinstance(j.get('failure_code'),str) else 'none'
        try:up=float(Path('/proc/uptime').read_text().split()[0])
        except (OSError,ValueError,IndexError):up=None
        atomic_json(RUNTIME/interruption.SELF_EXIT,{'code':str(code or 'UNKNOWN'),'phase':phase,'tx':j.get('tx') if isinstance(j.get('tx'),str) else None,
                                                   'failure':failure,'time':time.time(),'uptime':up})
        safe_log('%s: %s (journal %s, switch failure %s, rollback failures %s); the supervisor ends itself, procd restarts it and the recovery '
                 'finishes the journal'%(EXIT_CODE,code or 'UNKNOWN',phase,failure,j.get('rollback_failures',0)))
    except Exception:pass  # noqa: BLE001


def mark_running(handle):
    if handle is None:return
    try:
        interruption,ctx=_interruption_context()
        interruption.mark_running(ctx,handle)
    except Exception:pass


def serve():
    global PROOF_SCOPE
    RUNTIME.mkdir(parents=True,exist_ok=True);PERSIST.mkdir(mode=0o700,parents=True,exist_ok=True)
    with open(RUNTIME/'native.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        from agent import sweep_pending
        for directory in (PERSIST,PERSIST/'session-recovery'):sweep_pending(directory)
        from auto_control import current_revision
        revision_error=False
        try:current_revision(runtime=RUNTIME,rotate=True)
        except (OSError,ValueError):revision_error=True
        backend=Linux()
        try:journal=journal_read()
        except Refused:
            start_cause(None)
            # Block the LAN once (timed release); on every later start only the VPN-only guard is used, never another full block.
            missing_alarm=object()
            try:first=read_json(JOURNAL_ALARM,missing_alarm) is missing_alarm
            except (OSError,ValueError):first=False  # an unreadable marker means we already blocked once
            if first:
                try:backend.guard()
                except (Refused,OSError,ValueError,subprocess.SubprocessError):pass
                try:atomic_json(JOURNAL_ALARM,{'first_block':time.time(),'code':'JOURNAL-INTEGRITY-FAILED'})
                except (OSError,ValueError):pass
            give_up(backend,{},'JOURNAL-INTEGRITY-FAILED');return
        # a12-65 B1: the journal's current role goes with the phase (an open journal of a confirmed return is no reserve hold)
        try:
            from pair_policy import current_role
            role=current_role(journal)
        except Exception:role=None  # noqa: BLE001
        cause=start_cause(journal.get('phase'),role)
        try:JOURNAL_ALARM.unlink()
        except OSError:pass
        bind_policy_context(backend,journal)
        PROOF_SCOPE=journal.get('proof_scope','external-lan')
        if PROOF_SCOPE not in('external-lan','router-hosted-ipv4','router-probed-ipv4'):raise Refused('JOURNAL-INTEGRITY-FAILED')
        # Revoke volatile intent before any recovery can fail or retry. The
        # independent supervisor restores owned work; it never resumes Auto.
        from pair_auto import fence_recovery
        fence_recovery()
        # Server pick (stage 3): a server change cut short by a power cut or a crash (between its uci commits and the
        # session write) is this supervisor's own write; re-bind the session and the journal to it before the COMMITTED
        # journal is compared with the live order below (else abandon(EXTERNAL-POLICY-CHANGE)). The journal is read again
        # whatever it returns: a re-bound journal whose session write failed must not be compared as the stale one.
        from pair_auto import server_resume_boot
        try:
            server_resume_boot(backend);journal=journal_read()
        except (Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):pass
        # Lanes step 3b: a lane apply cut short (lane journal open on flash) is rolled back and the pair session follows
        # the live router again, before the pair journal is compared with the live order below. Nothing to do without one.
        from pair_auto import lane_resume_boot
        try:
            if lane_resume_boot(backend):journal=journal_read()
        except (Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):pass
        # a12-65 B1: an open journal of a confirmed return (COMMITTED by alpha12-64 and older) on its live primary order is closed first, so
        # the fast boot, the own carry and the cleanup below see a settled journal (never raises). Lua: auto.recover
        from pair_auto import settle_return_boot
        if settle_return_boot(backend):
            try:journal=journal_read()
            except Refused:pass
        if journal.get('phase') not in (None,'ROLLED-BACK'):
            # A power cut removes the stock boot prefix (tmpfs); recovery may write the kernel through rtp2.sh.
            from rtp_boot import recovery_prefix
            try:recovery_prefix()
            except (OSError,ValueError):pass  # the rollback below then refuses with its own code
        # a12-10 early carry (owner 11.11.2026): BOTH journal paths (settled and held) - ONE early_carry under carry.lock (pair_auto.early_carry_once;
        # Lua: auto.recover). The a12-8 rebuild is now its carry_build. Never raises, never starts Auto.
        # a12-11: leftovers of an own carry of an earlier start of this boot (no live own marker) are removed first
        from pair_auto import own_cleanup_start
        try:own_cleanup_start(backend)
        except Exception:pass  # noqa: BLE001 -- observation-grade
        # boot-B (owner 11.11.2026 18:41): a type B boot (no tunnel; Auto on before the cut) brings up the first tunnel of the saved
        # pair now instead of at the resume's Start (~140 s); never raises, never starts Auto, no UCI. Lua: auto.recover
        from pair_auto import own_boot_start
        try:own_boot_start(backend)
        except Exception:pass  # noqa: BLE001 -- observation-grade
        from pair_auto import early_carry_once
        try:early_carry_once(backend)
        except Exception:pass  # noqa: BLE001 -- observation-grade: never blocks the recovery
        if journal.get('phase')=='RELEASE-PENDING':
            # a12-42 (serve-abandon-crashloop): an unconfirmed guard release must not end the supervisor (procd would respawn it every 5 s,
            # each time writing the journal and the stop latch to flash); the main loop retries abandon every 2 s. Lua: auto.recover
            try:abandon(backend,journal,journal.get('reason','EXTERNAL-POLICY-CHANGE'))
            except Refused:pass
        # Supervisor is independently respawned by procd. Reboot/pending work rolls back, except an automatic switch to
        # the reserve cut short in this boot that forward_resume proves and finishes (03.11.2026).
        if journal.get('phase') in ('ARMED','APPLYING','WAIT-CLIENT','RESTORING'):
            if journal.get('phase')=='APPLYING' and journal.get('pid'):
                # Kill only a process group whose command line proves this exact child identity.
                cmd=Path('/proc',str(journal['pid']),'cmdline')
                if cmd.exists() and ('native_switch.py\x00apply\x00'+journal['tx']) in cmd.read_bytes().decode(errors='replace'):
                    try:os.killpg(journal['pid'],signal.SIGKILL)
                    except ProcessLookupError:pass
            if journal.get('rollback_failures') and journal.get('rollback_package')!=recovery_package():
                # Failures counted by other package code (older or newer) do not
                # exhaust this version's own recovery: one fresh bounded budget.
                journal.update(rollback_failures=0,rollback_package=recovery_package());journal_write(journal)
            spent=int(journal.get('rollback_failures',0) or 0)>=ROLLBACK_FAILURE_LIMIT
            if spent and held_give_up(backend,journal)!='RECOVERED':return
            # the rollback ends with guard(devices()): a prepared router starts no VPN client by itself
            from pair_auto import boot_devices,boot_step
            if not spent:boot_step('recovery %s'%journal.get('phase'))
            if not spent:
                boot_devices(backend)
                boot_step('tunnel devices')
            # 03.11.2026 (forward_resume.py): an automatic switch to the reserve cut short in this boot, with the primary
            # still failing and the reserve healthy, is finished instead of rolled back; anything unproven rolls back
            resumed=spent  # a give-up that ended (RECOVERED): nothing more to roll back
            if not spent and journal.get('phase') in ('APPLYING','WAIT-CLIENT'):
                from forward_resume import attempt as forward_attempt
                resumed,_=forward_attempt(backend,journal)
                boot_step('forward resumed' if resumed else 'forward refused')
                if not resumed:journal=journal_read()
            if not resumed:
                # boot-B/P2 (plug data alpha12-10 P2a/P2b): the LAN first - mark this boot's rollback of journal['tx'] (RAM) and run ONE
                # own early carry (the first pair tunnel up that passes one quick probe; the hotplug watcher does it when it holds
                # the lock); kernel_policy accepts exactly that carry rule until the rollback ends. Never raises. Lua: auto.recover
                from pair_auto import carry_rollback_mark,early_carry_once as rollback_carry
                carry_rollback_mark(journal)
                try:boot_step('rollback carry %s'%rollback_carry(backend))
                except Exception:pass  # noqa: BLE001 -- observation-grade: never blocks the rollback
                # a12-44 (plug -43 cycle 8960): a failed boot rollback never ends this process (it raised: procd respawn at 214 s).
                # The failure code is logged; the rollback runs again here after RESPAWN_RETRY_WAIT s until the budget is spent,
                # then give_up() (bounded slow retries, the owner's Start/Stop ends it). Lua: auto.recover
                tries=0  # bounded in this process too: a failure count that could not be written never loops for ever
                while True:
                    try:
                        boot_rollback(backend,journal)
                        boot_step('rollback done');break
                    except Exception as error:  # noqa: BLE001 -- every failure is counted by boot_rollback
                        boot_step('rollback failed')
                        safe_log('ROLLBACK-BOOT-FAILED: %s (failure %s of %d)'%(boot_code(error),journal.get('rollback_failures'),ROLLBACK_FAILURE_LIMIT))
                    tries+=1
                    if int(journal.get('rollback_failures',0) or 0)>=ROLLBACK_FAILURE_LIMIT or tries>=ROLLBACK_FAILURE_LIMIT:
                        if held_give_up(backend,journal)!='RECOVERED':return
                        break
                    if STOP:return
                    stop_wait(RESPAWN_RETRY_WAIT)
                    if STOP:return
                    try:journal=journal_read()
                    except Refused:continue
                    if journal.get('phase') not in ('ARMED','APPLYING','WAIT-CLIENT','RESTORING'):break
        elif journal.get('phase')=='COMMITTED':
            if backend.order()!=(journal['after'],journal['hash']):abandon(backend,journal,'EXTERNAL-POLICY-CHANGE')
            else:
                from pair_auto import boot_devices
                boot_devices(backend)  # the pair's own clients first (bounded); the guard refuses an empty list
                guard_if_devices(backend)  # a12-40: no tunnel yet = no guard, never UNSAFE-GUARD-DEVICE (a respawn loop that wrote flash)
                if journal.get('manual_request_id') and journal.get('confirmed'):
                    journal.update(phase='HELD-ON-RESERVE',reason='OPERATOR-MANUAL');journal_write(journal)
        elif journal.get('phase')=='HELD-ON-RESERVE' and backend.order()==(journal['after'],journal['hash']):
            # K3 (formal model 03.11.2026): a power cut drops the nft guard (RAM) while the route stays on the reserve
            # (a session handed over, a Stop with a dead primary, an operator hold): the VPN-only guard the held journal
            # had comes back here, not only after the handover is released (up to KEEP_SECONDS). Lua: auto.recover.
            from pair_auto import boot_devices,_log
            boot_devices(backend)
            try:devices=backend.devices()
            except (Refused,OSError,ValueError,subprocess.SubprocessError):devices=None
            if devices:backend.guard(devices)
            else:_log('GUARD-DEVICE-UNAVAILABLE: HELD-ON-RESERVE journal recovered without the VPN-only guard')
        from manual_dispatch import recover_pending
        recover_pending(backend,runtime=RUNTIME,persist=PERSIST)
        from pair_auto import recover as pair_recover,boot_step
        boot_step('pair recovery')
        pair_recover(backend)
        boot_step('recovery finished')
        mark_running(cause)
        if revision_error:
            # A UI freshness marker failure alone does not authorize a traffic
            # guard on a monitor-only installation. Preserve the durable stop
            # while leaving network state to the journal recovery above.
            try:stop_latch(journal.get('trial_nonce'))
            except (OSError,ValueError):pass
            publish({'state':'BLOCKED','blockers':['CONTROL-REVISION-STALE'],
                     'alarm':'CONTROL-REVISION-STALE','original_restored':False})
            return
        # Owner decision extension 31.10.2026 (boot_resume.py): recovery (and its intent fence) is done; a fresh
        # token lets the monitor resume the owner's Auto after an unintended restart (crash, kill)
        from boot_resume import write_token
        write_token(RUNTIME)
        last_return=0;consumed={};last_trial=None;last_attempt=0
        failed_passes=0;failed_at=None;settings={}
        while not STOP:
            # before anything that can fail: a pass that never reaches consume must not keep a click queued for ever
            from pair_manual import expire_queued
            expire_queued()
            try:
                from speed_pause import gate as speed_gate
                if speed_gate('auto'):
                    time.sleep(1);continue
                from auto_control import current_revision
                decision_revision=current_revision(RUNTIME)
                progress_error=None
                try:
                    returned=progress_read(return_result_path(),'return')
                    attempts=progress_read(ATTEMPTS,'attempts')
                except Refused:progress_error='NATIVE-PROGRESS-UNVERIFIED'
                else:
                    last_return=returned.get('request',0);consumed=attempts
                    last_trial=consumed.get('trial');last_attempt=consumed.get('time',0)
                data=backend.policy(); settings=data['settings']
                from pair_auto import tick as pair_tick,fast_carry_tick
                fast_carry_tick(backend)  # a12-9 early carry on the first proven tunnel (boot window only, rate-limited, never raises)
                ticked=pair_tick(backend,settings,decision_revision)
                # a12-65 F3: in every state a VPN-only guard of ours gets the lane tunnels of the configuration it misses (paced,
                # never raises). Lua: auto.iteration
                repair=getattr(backend,'guard_repair_paced',None)
                if repair is not None:repair()
                # 03.11.2026: after the owner's Stop the GL VPN dashboard manages the pair's tunnels again (the autostart
                # flags preparation set to 0 go back to their before-records); a no-op unless a deciding file changed
                from preparation_control import autostart_after_stop
                autostart_after_stop()
                if ticked:
                    # tick() is synchronous: a transaction still open after it
                    # returns has no active owner in this supervisor. Do not
                    # swallow it in the pair HELD loop. procd restarts this
                    # process and the bounded, guarded recovery above runs.
                    pending=journal_read()
                    if pending.get('phase') in RECOVERY_PHASES:
                        fence_recovery()
                        from pair_auto import publish_failure
                        publish_failure('PAIR-RECOVERY-REQUIRED')
                        exit_note('PAIR-RECOVERY-REQUIRED',pending)  # a12-65
                        return
                    nap(2);continue
                until=deadline(settings.get('native_until'))
                from native_proof import requested,matches
                try:PROOF_SCOPE=requested(settings)
                except ValueError:raise Refused('LAN-TRIAL-REQUIRED') from None
                active=journal_read()
                if active.get('phase')=='RELEASE-PENDING':
                    abandon(backend,active,active.get('reason','EXTERNAL-POLICY-CHANGE'))
                    time.sleep(2);continue
                enabled=settings.get('native_enabled')=='1'
                stopped=read_json(PERSIST/'native-stop.json',{})
                from auto_control import effective_intent
                enabled,stop_latched=effective_intent(settings,stopped,read_json(RUNTIME/'auto-control.json',{}),time.time())
                from manual_dispatch import consume as consume_manual
                if consume_manual(backend,settings,decision_revision,stopped,runtime=RUNTIME,persist=PERSIST):
                    time.sleep(1);continue
                lease_error=None;lease_end=0
                if enabled or active.get('phase')=='COMMITTED':lease_end,lease_error=monotonic_lease(settings,until)
                if active.get('phase')=='COMMITTED':
                    if not active.get('lease_monotonic_until'):lease_error='LEGACY-LEASE-RECOVERY'
                    else:lease_end=min(lease_end,active['lease_monotonic_until'])
                lease_expired=time.time()>=until or (lease_end>0 and time.monotonic()>=lease_end) or (active.get('phase')=='COMMITTED' and lease_error is not None)
                request=read_json(return_request_path(),{})
                if request:
                    handled,last_return=handle_return(backend,active,request,last_return)
                    if handled:time.sleep(2);continue
                if active.get('phase')=='HELD-ON-RESERVE' and (not enabled or stop_latched or settings.get('native_trial')==active.get('trial_nonce')):
                    if backend.order()!=(active['after'],active['hash']):
                        abandon(backend,active,'EXTERNAL-POLICY-CHANGE');time.sleep(5);continue
                    from recovery_settings import normalized as recovery_normalized
                    from recovery_settings import returns_primary
                    if not active.get('manual_request_id') and returns_primary(recovery_normalized(settings)) and backend.recovery_ready(active['source'],settings) is True:
                        if operator_return(backend,active,'PRIMARY-RECOVERED') is None:
                            publish({'state':'ROLLED-BACK','reason':'PRIMARY-RECOVERED','source':active['source'],'target':active['target'],'original_restored':True,'trial':active.get('trial',False)})
                            time.sleep(2);continue
                    publish({'state':'STOPPED-ON-RESERVE','reason':active.get('reason','SOURCE-NOT-VERIFIED'),'source':active['source'],
                             'target':active['target'],'expected_exit':active.get('expected_exit'),'original_restored':False,
                             'reserve_healthy':active.get('reserve_healthy',False),'trial':active.get('trial',False)})
                    time.sleep(5);continue
                preparation=settings.get('native_prepare_acceleration') or ''
                if preparation:
                    if active.get('phase') in ('ARMED','APPLYING','WAIT-CLIENT','COMMITTED'):raise Refused('ACCELERATION-PREPARE-DURING-TRANSACTION')
                    disable_acceleration(backend,preparation)
                if active.get('phase')=='COMMITTED' and (lease_expired or not enabled or stop_latched):
                    if not finish_committed(backend,active,'TRIAL-ENDED'):time.sleep(5);continue
                    publish({'state':'ROLLED-BACK','reason':'TRIAL-ENDED'})
                    active=journal_read()
                    last_trial=settings.get('native_trial')
                blockers,selection=backend.diagnostic()
                if stop_latched:
                    if progress_error:blockers.append(progress_error)
                    if active.get('phase')=='ROLLED-BACK' and backend.order()==(active.get('restored_order',active['before']),active['hash']):backend.unguard()
                    # P5: a latch older than the owner's resume marker is not his last word (boot_resume.stop_label): only the label
                    import boot_resume
                    label,resume=boot_resume.stop_label()
                    value={'state':'STOPPED','reason':label,'original_restored':active.get('phase')=='ROLLED-BACK' and backend.order()==(active.get('restored_order',active.get('before')),active.get('hash')),'blockers':blockers,'candidates':backend.candidates()}
                    if label!='CLIENT-STOP':value['auto_resume']=resume
                    publish(value);time.sleep(5);continue
                if not enabled:
                    if progress_error:blockers.append(progress_error)
                    if active.get('phase')=='ROLLED-BACK' and backend.order()==(active.get('restored_order',active['before']),active['hash']):backend.unguard()
                    publish({'state':'DISABLED','original_restored':active.get('phase')=='ROLLED-BACK' and backend.order()==(active.get('restored_order',active.get('before')),active.get('hash')),'blockers':blockers,'acceleration':backend.acceleration(),'candidates':backend.candidates(),'adapter':'experimental-existing-rule-order'});time.sleep(5);continue
                if until>0 and lease_expired:
                    if active.get('phase')=='ROLLED-BACK' and backend.order()==(active.get('restored_order',active['before']),active['hash']):backend.unguard()
                    clear_native_options()
                    publish({'state':'EXPIRED','reason':'TRIAL-ENDED'});time.sleep(5);continue
                if lease_error:blockers.append(lease_error)
                if settings.get('native_session_loss')!='1':blockers.append('SESSION-LOSS-NOT-ACCEPTED')
                if not time.time()<until<=time.time()+14400:blockers.append('BOUNDED-DEADLINE-REQUIRED')
                if blockers:
                    if time.time()>=until and active.get('phase')=='ROLLED-BACK' and backend.order()==(active.get('restored_order',active['before']),active['hash']):backend.unguard()
                    publish({'state':'BLOCKED','blockers':blockers});time.sleep(5);continue
                if active.get('phase')=='COMMITTED':
                    status=read_json(RUNTIME/'status.json',{})
                    decision=committed_recovery_decision(backend,active,settings,status.get('samples',[]),time.time(),status)
                    if decision['action']=='RESTORE-PRIMARY':
                        if finish_committed(backend,active,decision['reason']):
                            publish({'state':'ROLLED-BACK','reason':decision['reason'],'source':active['source'],'target':active['target'],'original_restored':True})
                    else:
                        previous=read_json(STATE,{})
                        publish(dict(previous,state='COMMITTED' if decision['action']=='OBSERVE' else 'DEGRADED-ON-RESERVE',
                                     source=active['source'],target=active['target'],reason=decision['reason'],
                                     blockers=[],reserve_healthy=decision.get('reserve_healthy'),candidates=backend.candidates()))
                    time.sleep(5);continue
                if progress_error:
                    publish({'state':'BLOCKED','blockers':[progress_error]})
                    time.sleep(5);continue
                trial=settings.get('native_trial') or ''
                forced=bool(trial and trial!=last_trial)
                if consumed.get('until')!=until:consumed={'until':until,'count':0,'trial':last_trial,'time':last_attempt}
                if consumed.get('count',0)>=3:
                    publish({'state':'BLOCKED','blockers':['TRIAL-ATTEMPT-LIMIT']});time.sleep(5);continue
                status=read_json(RUNTIME/'status.json',{})
                from failure_diagnosis import diagnose
                diagnosis=diagnose(status,selection['source']['id'],time.time(),settings)
                if diagnosis.get('suppress_switch'):
                    publish({'state':'BLOCKED','blockers':[diagnosis['code']],'reason':diagnosis['code'],'source':selection['source']['id'],'target':selection['target']['id'],'certified':False,'next_action':diagnosis.get('next_action')});time.sleep(5);continue
                from recovery_settings import normalized
                from observation_freshness import valid_for
                recovery=normalized(settings)
                age=valid_for(settings)
                failures=streak(status.get('samples',[]),selection['source']['id'],recovery['failures'],time.time(),age,False,selection['source'])
                healthy=streak(status.get('samples',[]),selection['target']['id'],recovery['successes'],time.time(),age,True,selection['target'])
                certificate=read_json(CERT,{})
                certified=certificate.get('hash')==selection['hash'] and certificate.get('source')==selection['source']['id'] and certificate.get('target')==selection['target']['id'] and certificate.get('direction')==selection['direction'] and certificate.get('until',0)>=until and certificate.get('settings_hash')==selection.get('settings_hash') and certificate.get('vendor_identity')==selection.get('vendor_identity') and matches(certificate,selection)
                if time.time()-last_attempt>=max(recovery['cooldown'],recovery['min_dwell']) and (forced or (certified and failures and healthy)):
                    last_attempt=time.time();last_trial=trial
                    consumed.update(trial=trial,time=last_attempt,count=consumed.get('count',0)+1)
                    atomic_json(ATTEMPTS,consumed)
                    attempt(backend,selection,until,forced,probe_evidence={'source_streak_met':failures,'reserve_streak_met':healthy,'required_failures':recovery['failures'],'required_successes':recovery['successes']},control_revision=decision_revision)
                else:publish({'state':'OBSERVING' if certified else 'TRIAL-REQUIRED','certified':certified,
                    'source':selection['source']['id'],'target':selection['target']['id'],
                    'source_generation':selection['source'].get('vendor_generation'),
                    'target_generation':selection['target'].get('vendor_generation'),
                    'vendor_identity':selection.get('vendor_identity'),'source_failures':failures,'reserve_healthy':healthy})
            except (Refused,OSError,ValueError,KeyError,subprocess.SubprocessError,http.client.HTTPException) as e:
                # Never log configuration, stderr, credentials or arbitrary exception values.
                reason=str(e) if isinstance(e,Refused) else 'NATIVE-SYSTEM-001'
                preparation=read_json(PREPARE,{})
                failure={'state':'BLOCKED','blockers':[reason],'error_type':type(e).__name__,'acceleration':backend.acceleration(),
                         'preparation':{k:preparation.get(k) for k in ('phase','step','attempts')}}
                try:publish(failure)
                except Refused:atomic_json(STATE,dict(failure,history_error='HISTORY-001'))
                pending=journal_read()
                if 'GUARD-RETAINED' in reason or pending.get('phase') in RECOVERY_PHASES:
                    fence_recovery()
                    exit_note(reason,pending)  # a12-65: the end is ours, not a crash or kill
                    return
                # A failed pass is retried (ifup, a refused step): Fibonacci 2..15 s with full jitter (retry_policy.py).
                failed_passes,failed_at=retry_policy.count(failed_passes,failed_at,time.monotonic())
                failed_pass_rest(retry_policy.pause(failed_passes,settings))
                continue
            time.sleep(5)
        active=journal_read()
        if active.get('phase')=='COMMITTED':
            if finish_committed(backend,active,'SERVICE-STOPPED') and backend.order()==(active.get('restored_order',active['before']),active['hash']):backend.unguard()
        from pair_auto import recover as pair_shutdown
        shutdown_record(pair_shutdown(backend))


def shutdown_record(ok,code=None):
    """Audit F-17 (plan item 54): the supervisor's last word on its shutdown recovery, for the package prerm guard that
    runs after the service stop (lifecycle_guard.shutdown_refusal: ok must be true). RAM only. Lua: auto.shutdown."""
    try:atomic_json(RUNTIME/'supervisor-shutdown.json',{'ok':ok is True,'code':code if ok is True else 'PAIR-RECOVERY-REQUIRED','time':time.time()})
    except OSError:pass


def configure_timezone():
    from timezone_compat import router_tz
    os.environ['TZ']=router_tz()  # a12-14 CR-04: the router's timezone (Berlin only as the fallback)
    if callable(getattr(time,'tzset',None)):
        time.tzset()
    else:
        import ctypes
        ctypes.CDLL(None).tzset()


if __name__=='__main__':
    configure_timezone()
    def stop(*_):
        global STOP
        STOP=True
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    if len(sys.argv)==3 and sys.argv[1]=='apply':
        try:child(sys.argv[2])
        except (Refused,OSError,ValueError,subprocess.SubprocessError)as error:
            code=str(error)if isinstance(error,Refused)and re.fullmatch('[A-Z][A-Z0-9_-]{0,95}',str(error))else'NATIVE-SYSTEM-001'
            frames=[];cursor=error.__traceback__
            while cursor:
                frames.append({'file':Path(cursor.tb_frame.f_code.co_filename).name,'line':cursor.tb_lineno})
                cursor=cursor.tb_next
            result={'tx':sys.argv[2],'code':code,'time':time.time(),'error_type':type(error).__name__,'error_at':frames[-5:]}
            if code=='POLICY-IDENTITY-CHANGED':
                try:
                    sections=Linux().policy()['sections']
                    system=next((s for s in sections if s.get('.name')=='gl_process_vpn'),{})
                    first=next((s for s in sections if s.get('.type')=='rule'and s.get('enabled')=='1'and s.get('via')!='novpn'),{})
                    result['derived_context']={name:{k:row.get(k)for k in('.type','via','mark','enabled','from_type')}for name,row in(('system',system),('first_rule',first))}
                except (Refused,OSError,ValueError,subprocess.SubprocessError):result['context_unavailable']=True
            atomic_json(RUNTIME/'native-apply-result.json',result)
            raise SystemExit(1)
    elif len(sys.argv)==2 and sys.argv[1]=='daemon':
        INTERRUPTION=True
        serve()
    elif len(sys.argv) in (2,3) and sys.argv[1]=='carry-watch':
        # a12-10 early watcher (Python line; the hotplug script starts the Lua twin auto.lua carry-watch)
        from pair_auto import carry_watch_main
        raise SystemExit(carry_watch_main(sys.argv[2:]))
    elif len(sys.argv) in (2,3) and sys.argv[1]=='wg-seed-wan':
        # a12-22 WAN-up of the WireGuard endpoint seed (Python line; the hotplug 15-homensai-wgseed starts the Lua twin auto.lua wg-seed-wan)
        import wg_seed
        print(wg_seed.seed_wan_up(Linux(),True))
        raise SystemExit(0)
    elif len(sys.argv) in (2,3) and sys.argv[1]=='lab-seed-stop':
        # a12-48 H6 (stand switch lab.stop_seed early; the hotplug 61-homensai-carry starts the Lua twin auto.lua lab-seed-stop)
        import pair_own
        print(pair_own.lab_seed_early(Linux(),sys.argv[2] if len(sys.argv)==3 else None))
        raise SystemExit(0)
    else:raise SystemExit('fixed daemon/apply/carry-watch/wg-seed-wan/lab-seed-stop actions only')
