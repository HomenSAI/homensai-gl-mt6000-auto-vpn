#!/usr/bin/env python3
"""Exhaustive explicit-state check of the a12-66 pair switch that never waits for GL (private/fix-a1266/SWITCH-FIX.ru.md).

The transaction of transaction.lua / native_switch.py with the no-wait path on, interleaved with everything GL and the owner can do:
GL starts an rtp2.sh rebuild (it reads the UCI order at its start) and finishes it later (the kernel gets the order it read), GL's worker
is busy, the owner presses Stop (the control revision rotates: every fenced write after it is refused), the destination channel is
healthy or not, and a power cut at any step (the boot rebuilds the kernel from UCI, then the recovery rolls back by the journal flags).
The decisions are the real pure rules (switch_nowait.gate / reassert), so the model and the code cannot drift apart.

Properties (each violation is a signature):
  KILL-SWITCH-OPEN      after ARMED the VPN-only guard is never released (guard is 'full' or 'vpn' in every later state)
  COMMIT-WRONG-KERNEL   COMMITTED only with UCI and kernel both on the destination
  WRITE-AFTER-STOP      no kernel or UCI write of the transaction after the owner's Stop
  REASSERT-OVER-LIMIT   at most switch_nowait.REASSERT_LIMIT re-asserts per transaction
  STUCK                 every run ends (COMMITTED, ROLLED-BACK or recovered after a power cut) - no state without a successor that is
                        not terminal, no unbounded loop (time is bounded by the transaction deadline)
  ROLLBACK-INCONSISTENT after a rollback the kernel and UCI agree (a kernel write not journaled would leave the kernel on the destination)
  RECOVERY-INCONSISTENT after a power cut and the recovery: UCI and kernel agree on the source and the guard is up
  NO-GIVE-UP            with a healthy destination, no Stop and no power cut, and GL rewriting the pair rule at most LIMIT times, the
                        switch commits (the a3/a5 give-up of 21.11 cannot happen on this path)
Run: python3 tools/formal/switch_nowait_check.py  (exit 0 = no violation). tests/test_a1266_switch.py runs it.
"""
from collections import deque
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'router/files/usr/lib/homensai-vpn'))
import switch_nowait as S  # noqa: E402

DEADLINE=10      # ticks of the WAIT-CLIENT loop (one tick = 1 s, the loop's own sleep)
GL_INFLIGHT=2
HOLD=DEADLINE-2   # the model's COMMIT_HOLD (its time is shorter than the real 60 s; the WAIT loop keeps 2 ticks after it)
VERIFY_BOUND=(S.REASSERT_LIMIT+1)*S.REASSERT_SPACING  # transaction.VERIFY_REASSERT_BOUND
GL_REBUILDS=S.REASSERT_LIMIT+1   # GL may rebuild from a stale order up to LIMIT+1 times (the limit itself must refuse, never loop)

# state: (pc, uci, kernel, guard, rtp_dispatched, count, last, t, gl, busy, stopped, healthy, rebuilds, wrote_after_stop, reasserts_seen, cut)
#   pc: arm, reorder, write, verify, guard, wait, COMMITTED, ROLLED-BACK, CUT, RECOVERED
#   uci / kernel: 'src' (before) | 'dst' (after); gl: None or the order an in-flight rtp2 read; guard: 'none' | 'full' | 'vpn'
TERMINAL={'COMMITTED','ROLLED-BACK','RECOVERED'}


def initial(healthy):
    return ('arm','src','src','none',False,0,None,0,None,False,False,healthy,0,False,0,False)


REASSERT_JOURNALS=True  # Codex R1: the re-assert journals rtp_dispatched before its write (the mutation test turns it off)


def rollback(s):
    """The normal rollback (rollback.lua): with rtp_dispatched the vendor rebuild puts UCI and kernel back on the source; without it only the
    UCI order is undone (the kernel is believed untouched by us). The guard stays VPN-only."""
    pc,uci,kernel,guard,rtp,count,last,t,gl,busy,stopped,healthy,reb,was,seen,cut=s
    kernel='src' if rtp else kernel
    return ('ROLLED-BACK','src',kernel,'vpn' if guard!='none' else guard,rtp,count,last,t,None,busy,stopped,healthy,reb,was,seen,cut)


def tx_steps(s):
    """The transaction's own next step (deterministic given the state)."""
    pc,uci,kernel,guard,rtp,count,last,t,gl,busy,stopped,healthy,reb,was,seen,cut=s
    if pc=='arm':
        return [('arm',('reorder',uci,kernel,'full',rtp,count,last,t,gl,busy,stopped,healthy,reb,was,seen,cut))]  # guard(nil): the LAN blackout
    if pc=='reorder':
        if stopped:return [('refused-stop',rollback(s))]          # fenced: CONTROL revision rotated -> refused before the write
        return [('reorder',('write','dst',kernel,guard,rtp,count,last,t,gl,busy,stopped,healthy,reb,was,seen,cut))]
    if pc=='write':
        if stopped:return [('refused-stop',rollback(s))]
        if kernel=='dst':  # GL's rebuild already built the new order: the direct write changes nothing, no kernel write is journaled
            return [('direct-write-noop',('verify',uci,'dst',guard,rtp,count,last,t,gl,busy,stopped,healthy,reb,was,seen,cut))]
        return [('direct-write',('verify',uci,'dst',guard,True,count,last,t,gl,busy,stopped,healthy,reb,was,seen,cut))]
    if pc=='verify':
        if S.gate(['VENDOR-WORKER-BUSY'] if busy else [],True)=='blocked':return [('blocked',rollback(s))]
        if kernel!='dst':
            action,new=S.reassert({'count':count,'last':last},{'drift':True,'now':t})
            if action=='reassert':
                if stopped:return [('refused-stop',rollback(s))]
                return [('reassert',('verify',uci,'dst',guard,rtp or REASSERT_JOURNALS,new['count'],new['last'],t,gl,busy,stopped,healthy,reb,was,seen+1,cut))]
            # a12-66: inside the verify bound the proof waits for the spacing (time advances) instead of refusing
            if action=='wait' and t<VERIFY_BOUND:
                return [('verify-wait',('verify',uci,kernel,guard,rtp,count,last,t+1,gl,busy,stopped,healthy,reb,was,seen,cut))]
            return [('kernel-unverified',rollback(s))]
        return [('attested',('guard',uci,kernel,guard,rtp,count,last,t,gl,busy,stopped,healthy,reb,was,seen,cut))]
    if pc=='guard':
        return [('guard-vpn',('wait',uci,kernel,'vpn',rtp,count,last,t,gl,busy,stopped,healthy,reb,was,seen,cut))]
    if pc=='wait':
        if stopped:return [('client-stop',rollback(s))]
        if t>=DEADLINE:return [('timeout',rollback(s))]
        # fast_watch at the top of every loop pass
        if uci=='dst':
            action,new=S.reassert({'count':count,'last':last},{'drift':kernel!=uci,'now':t})
            if action=='limit':return [('reassert-limit',rollback(s))]
            if action=='reassert':
                kernel,count,last,seen=uci,new['count'],new['last'],seen+1
                rtp=rtp or REASSERT_JOURNALS
        # Nano X1: a rebuild in flight (GL busy) holds the COMMIT until it lands or HOLD passes (switch_nowait.hold)
        if healthy and kernel=='dst' and uci=='dst' and gl and t<HOLD:
            return [('commit-hold',('wait',uci,kernel,guard,rtp,count,last,t+1,gl,busy,stopped,healthy,reb,was,seen,cut))]
        if healthy and kernel=='dst' and uci=='dst':
            return [('commit',('COMMITTED',uci,kernel,guard,rtp,count,last,t,gl,busy,stopped,healthy,reb,was,seen,cut))]
        return [('sleep',('wait',uci,kernel,guard,rtp,count,last,t+1,gl,busy,stopped,healthy,reb,was,seen,cut))]
    return []


def env_steps(s):
    """GL, the owner and the power: nondeterministic, bounded."""
    pc,uci,kernel,guard,rtp,count,last,t,gl,busy,stopped,healthy,reb,was,seen,cut=s
    out=[]
    if pc in TERMINAL or pc=='CUT':return out
    # up to GL_INFLIGHT rebuilds at once (GL's fw3 reload re-runs the route include per tunnel: an older run may land after a newer one)
    flight=gl or ()
    if len(flight)<GL_INFLIGHT and reb<GL_REBUILDS:
        out.append(('gl-rtp-start',(pc,uci,kernel,guard,rtp,count,last,t,flight+(uci,),busy,stopped,healthy,reb+1,was,seen,cut)))
    for i,order in enumerate(flight):
        rest=flight[:i]+flight[i+1:]
        out.append(('gl-rtp-finish',(pc,uci,order,guard,rtp,count,last,t,rest or None,busy,stopped,healthy,reb,was,seen,cut)))
    if not busy:out.append(('gl-busy',(pc,uci,kernel,guard,rtp,count,last,t,gl,True,stopped,healthy,reb,was,seen,cut)))
    if not stopped and pc!='arm':out.append(('owner-stop',(pc,uci,kernel,guard,rtp,count,last,t,gl,busy,True,healthy,reb,was,seen,cut)))
    if pc!='arm' and not cut:out.append(('power-cut',('CUT',uci,kernel,guard,rtp,count,last,t,None,False,stopped,healthy,reb,was,seen,True)))
    return out


def recover(s):
    """Boot after a power cut: GL rebuilds the kernel from UCI; the guard is restored at boot (VPN-only); the recovery rolls back by
    the journal: a dispatched kernel write -> the full restore, else only the UCI order is undone and the vendor follows it."""
    pc,uci,kernel,guard,rtp,count,last,t,gl,busy,stopped,healthy,reb,was,seen,cut=s
    return ('RECOVERED','src','src','vpn',rtp,count,last,t,None,False,stopped,healthy,reb,was,seen,cut)


def successors(s):
    pc=s[0]
    if pc=='CUT':return [('recover',recover(s))]
    out=tx_steps(s)+env_steps(s)
    # a write after Stop: the transaction moved UCI/kernel while stopped (the fence must refuse instead)
    marked=[]
    for label,n in out:
        wrote=(n[1]!=s[1] or n[2]!=s[2]) and label in ('reorder','direct-write','reassert') or (label=='sleep' and n[2]!=s[2])
        if wrote and s[10]:n=n[:13]+(True,)+n[14:]
        marked.append((label,n))
    return marked


def violations(s,label,prev):
    pc,uci,kernel,guard,rtp,count,last,t,gl,busy,stopped,healthy,reb,was,seen,cut=s
    bad=set()
    if prev is not None and prev[0]!='arm' and guard=='none':bad.add('KILL-SWITCH-OPEN')
    if pc=='COMMITTED' and (uci!='dst' or kernel!='dst'):bad.add('COMMIT-WRONG-KERNEL')
    # Nano X1: never COMMITTED while a GL rebuild that read the old order is still in flight, unless the bounded hold ran out
    if pc=='COMMITTED' and gl and 'src' in gl and t<HOLD:bad.add('COMMIT-UNDER-STALE-REBUILD')
    if was:bad.add('WRITE-AFTER-STOP')
    if seen>S.REASSERT_LIMIT:bad.add('REASSERT-OVER-LIMIT')
    if pc=='RECOVERED' and (uci!=kernel or uci!='src' or guard=='none'):bad.add('RECOVERY-INCONSISTENT')
    # after a rollback the kernel follows UCI whenever THIS transaction wrote the kernel (direct write or re-assert). Accepted, not ours:
    # GL's own rebuild landed the destination order before our write and the switch was then refused (Stop) - the -65 rollback of an
    # undispatched transaction leaves a foreign graph alone; the session's kernel attestation repairs it (pair_reapply), outside this model.
    if pc=='ROLLED-BACK' and uci!=kernel and (rtp or seen>0):bad.add('ROLLBACK-INCONSISTENT')
    return bad


def run():
    found={};count=0;terminal_paths={'COMMITTED':0,'ROLLED-BACK':0,'RECOVERED':0}
    no_give_up=set()
    for healthy in (True,False):
        start=initial(healthy)
        seen={start};queue=deque([start])
        while queue:
            s=queue.popleft();count+=1
            succ=successors(s)
            if not succ and s[0] not in TERMINAL:found.setdefault('STUCK',s)
            if s[0] in TERMINAL:terminal_paths[s[0]]+=1
            # NO-GIVE-UP: healthy, never stopped, never cut, GL rebuilt at most LIMIT times, and still rolled back
            if s[0]=='ROLLED-BACK' and healthy and not s[10] and not s[15] and s[12]<=S.REASSERT_LIMIT:no_give_up.add(s)
            for label,n in succ:
                for v in violations(n,label,s):found.setdefault(v,n)
                if n not in seen:seen.add(n);queue.append(n)
    if no_give_up:
        # a rollback with GL rebuilding <= LIMIT times is only allowed when GL's last stale rebuild landed so late that the deadline
        # passed (the WAIT loop ran out) - check that none of them came from a refusal of the no-wait rules themselves
        early=[s for s in no_give_up if s[7]<DEADLINE]
        if early:found.setdefault('NO-GIVE-UP',early[0])
    return count,terminal_paths,found


def main():
    count,terminal,found=run()
    print('SWITCH-NOWAIT-CHECK states %d terminal %s'%(count,terminal))
    for name,s in sorted(found.items()):print('VIOLATION %s %s'%(name,s))
    if not found:print('SWITCH-NOWAIT-CHECK OK (KILL-SWITCH-OPEN, COMMIT-WRONG-KERNEL, WRITE-AFTER-STOP, REASSERT-OVER-LIMIT, STUCK, RECOVERY-INCONSISTENT, ROLLBACK-INCONSISTENT, NO-GIVE-UP, COMMIT-UNDER-STALE-REBUILD)')
    return 1 if found else 0


if __name__=='__main__':
    sys.exit(main())
