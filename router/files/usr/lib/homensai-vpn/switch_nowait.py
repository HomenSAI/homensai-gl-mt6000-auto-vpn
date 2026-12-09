# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-66 (private/fix-a1266/SWITCH-FIX.ru.md): the pure rules of the pair switch that never waits for GL.

Live 21.11.2026 (private/fix-a1265/SRV-SINGLE-TEST.ru.md a1/a3/a5, a4): every WG->OpenVPN switch ran the stock rtp2.sh; while GL
re-raised the dead WireGuard it did not finish in ~50 s (COMMAND-FAILED at rtp-dispatch) -> KERNEL-POLICY-UNVERIFIED -> give-up; a return
took 221 s. The switch now writes the pair's two ROUTE_POLICY jumps directly after the UCI order is committed, proves the result by the
kernel attestation and the live probe, and does not wait for GL's worker to go quiet; GL rewriting the jumps afterwards is re-asserted at
most REASSERT_LIMIT times. Pure, no I/O. Lua twin: lua/switch_nowait.lua; shared cases: router/tests/switch_nowait_cases.json.
"""
import re

REASSERT_LIMIT=3
REASSERT_SPACING=2
TOLERATED=frozenset({'VENDOR-WORKER-BUSY','VENDOR-WORKER-QUIET-UNVERIFIED'})


COMMIT_HOLD=60


def hold(busy,now,written_at,hold_s=None,deadline_left=None):
    """True while the COMMIT should wait (Nano a12-66 X1): GL's worker busy, less than hold_s since the direct write, > 10 s left."""
    now,written_at,deadline_left=_number(now),_number(written_at),_number(deadline_left)
    hold_s=_number(hold_s);hold_s=COMMIT_HOLD if hold_s is None else hold_s
    if busy is not True or now is None or written_at is None:return False
    if deadline_left is not None and deadline_left<=10:return False
    return now-written_at<hold_s


def _dict(value):
    return value if isinstance(value,dict) else {}


def enabled(settings):
    """The owner setting (inventory: main.switch_nowait = option != '0'); absent = on."""
    return _dict(settings).get('switch_nowait') is not False


def gate(blockers,has_current):
    """'clear' (no blocker) | 'tolerated' (only GL-busy blockers, the pair still resolved) | 'blocked'."""
    if not isinstance(blockers,(list,tuple)) or not blockers:return 'clear'
    if has_current is not True:return 'blocked'
    return 'tolerated' if all(isinstance(b,str) and b in TOLERATED for b in blockers) else 'blocked'


def active(facts):
    """True when this transaction takes the no-wait path (pair, not a kernel repair, setting, fast_switch, direct write possible)."""
    facts=_dict(facts)
    return (facts.get('pair') is True and facts.get('reapply') is not True and facts.get('setting') is True
            and facts.get('fast') is True and facts.get('ready') is True)


def restore_lanes(facts):
    """a12-71 (B2, MT3000 22.11.2026 stand -70 with 3 lanes): True when the restore of a pair (rollback, rescue, held fallback, recovery) may take
    the pair-only direct write of the lane layout - a pair journal, not a kernel repair, the setting and fast_switch on. Whether the live graph
    can be planned decides apply_fast itself (an unplannable graph falls back to the vendor rebuild). Lua twin: switch_nowait.restore_lanes."""
    facts=_dict(facts)
    return facts.get('pair') is True and facts.get('reapply') is not True and facts.get('setting') is True and facts.get('fast') is True


def restore_tolerated(blockers,has_current,fast_used):
    """a12-71 (B2): after the direct write of a restore GL's worker may still be busy: only that blocker (the pair resolved) is tolerated, never a
    wait of SETTLE_SECONDS - the proof is the kernel attestation. Lua twin: switch_nowait.restore_tolerated."""
    return fast_used is True and gate(blockers,has_current)=='tolerated'


# a12-71 (boot, MT3000 23.11.2026 stand -70, the internal design notes C11-1): after a power cut the held journal of the last run was
# refused KERNEL-POLICY-UNVERIFIED for 13 minutes (PAIR-KERNEL-UNVERIFIED: site diag:VENDOR-WORKER-BUSY, not repairable) although the direct write
# of the restore was plannable: the first attestation of rollback() stopped at the GL diagnostic (GL's worker busy), so it had no kernel
# fingerprint and the restore refused. With the direct write plannable (native_switch.direct_ready) GL busy is no blocker of that attestation: the
# proof is the kernel graph itself (read twice, compared). Every other diagnostic blocker still refuses. Lua twin: switch_nowait.diag_foreign.
ALLOWED_DIAGNOSTIC=frozenset({'RESERVE-NOT-CONNECTED','PROFILE-IDENTITY-CHANGED','VENDOR-SETTLING','OBSERVATION-STALE','VENDOR-IDENTITY-UNKNOWN'})


def diag_foreign(blockers,tolerate_busy=False):
    """The diagnostic blockers that make attest_policy() refuse at its diagnostic stage (sorted, no repeats); tolerate_busy adds the GL-busy
    blockers (TOLERATED) to the allowed ones. A non-list is one unknown blocker."""
    if not isinstance(blockers,(list,tuple)):return ['?']
    allowed=ALLOWED_DIAGNOSTIC|TOLERATED if tolerate_busy is True else ALLOWED_DIAGNOSTIC
    return sorted({b if isinstance(b,str) else '?' for b in blockers if not (isinstance(b,str) and b in allowed)})


def _number(value):
    if isinstance(value,bool):return None
    if isinstance(value,(int,float)) and value==value:return value
    return None


def reassert(state,facts):
    """(action, new state): 'none' | 'wait' | 'limit' | 'reassert'; see the Lua twin."""
    state=_dict(state);facts=_dict(facts)
    count=_number(state.get('count')) or 0
    last=_number(state.get('last'))
    limit=_number(facts.get('limit'));limit=REASSERT_LIMIT if limit is None else limit
    spacing=_number(facts.get('spacing'));spacing=REASSERT_SPACING if spacing is None else spacing
    out={'count':count,'last':last}
    if facts.get('drift') is False:return 'none',out
    if facts.get('drift') is not True:return 'wait',out
    if count>=limit:return 'limit',out
    now=_number(facts.get('now'))
    if last is not None and now is not None and now-last<spacing:return 'wait',out
    return 'reassert',{'count':count+1,'last':now}


JUMP=re.compile(r'^-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL([0-9]{1,8})_ROUTE_POLICY$')


def lanes_above(mangle,skip):
    """The lane layout the pair-only direct write accepts: in mangle ROUTE_POLICY every jump of a lane tunnel (skip) stands above the
    pair's exactly two jumps, no tunnel jumps twice, at least one lane. The Lua runtime checks the full shape (kernel.attest_route) too."""
    if not isinstance(mangle,str) or not isinstance(skip,(list,tuple,set,frozenset)):return False
    lanes_set={s for s in skip if isinstance(s,str)}
    if not lanes_set:return False
    ids=[]
    for line in mangle.splitlines():
        if line.startswith('-A ROUTE_POLICY ') and '_ROUTE_POLICY' in line.split(' -j ')[-1]:
            match=JUMP.fullmatch(line)
            if match is None:return False
            ids.append(match.group(1))
    lanes=[i for i,x in enumerate(ids) if x in lanes_set]
    pair=[i for i,x in enumerate(ids) if x not in lanes_set]
    return bool(lanes) and len(pair)==2 and max(lanes)<min(pair) and len(set(ids))==len(ids)


MASK=0xf000


def attest_route(mangle,order):
    """Python twin of lua/kernel.lua attest_route (the GL shape the direct write relies on; Codex R3): ROUTE_POLICY is exactly
    [restore-mark, DNS RETURN, the lane jumps, the pair jumps in `order`], every pair chain is [MARK its own mark, DROP], every lane chain is
    GL's two set-match rules on its own dst_net<id> ipset with its own zero-masked mark; no repeated chain or mark. Raises ValueError
    ('KERNEL-POLICY-UNVERIFIED') otherwise; returns {'first': order[0], 'marks': {tunnel: mark}}."""
    import kernel_policy as kp

    def bad():raise ValueError('KERNEL-POLICY-UNVERIFIED')

    def mark_of(entry):
        raw=entry.get('--set-xmark')
        match=re.fullmatch(r'([0-9]+)/'+mask,raw) if isinstance(raw,str) else None
        return match.group(1) if match else None
    chains=kp.parse_mangle(mangle)
    mask=str(MASK);zero='0/'+mask
    restore={'-m':('connmark',),'! --mark':zero,'-j':'CONNMARK','--restore-mark':True,'--nfmask':mask,'--ctmask':mask}
    dns={'-m':('addrtype','udp'),'--dst-type':'LOCAL','-p':'udp','--dport':'53','-j':'RETURN'}
    expected=[restore,dns];marks={};seen=set()
    for tunnel in order:
        if not isinstance(tunnel,str) or not re.fullmatch(r'[0-9]+',tunnel) or len(tunnel)>12:bad()
        chain='TUNNEL%s_ROUTE_POLICY'%tunnel
        expected.append({'-m':('addrtype',),'! --dst-type':'LOCAL','-j':chain})
        rules=chains.get(chain)
        if not rules or len(rules)!=2:bad()
        st,drop=kp.fields(rules[0]),kp.fields(rules[1])
        value=mark_of(st)
        if (value is None or st!={'-m':('mark',),'--mark':zero,'-j':'MARK','--set-xmark':value+'/'+mask}
                or drop!={'-m':('mark',),'--mark':zero,'-j':'DROP'} or value in seen):bad()
        seen.add(value);marks[tunnel]=int(value)
    route=chains.get('ROUTE_POLICY')
    if not route or len(route)<len(expected) or len(expected)<3:bad()
    pair_chain={e['-j'] for e in expected}
    lanes=[];lane_chain=set();lane_mark=set()
    for i in range(2,len(route)):
        f=kp.fields(route[i])
        if f==expected[2]:break
        target=f.get('-j')
        found=re.fullmatch(r'TUNNEL([0-9]+)_ROUTE_POLICY',target) if isinstance(target,str) else None
        lane=found.group(1) if found else None
        if (lane is None or len(lane)>12 or f!={'-m':('addrtype',),'! --dst-type':'LOCAL','-j':target}
                or target in pair_chain or target in lane_chain):bad()
        rules=chains.get(target)
        if not rules or len(rules)!=2:bad()
        st,drop=kp.fields(rules[0]),kp.fields(rules[1])
        sets='dst_net%s dst'%lane
        value=mark_of(st)
        if (value is None or st!={'-m':('mark','set'),'--mark':zero,'-j':'MARK','--set-xmark':value+'/'+mask,'--match-set':sets}
                or drop!={'-m':('mark','set'),'--mark':zero,'-j':'DROP','--match-set':sets}
                or value in seen or value in lane_mark or int(value)>=0x10000 or int(value)%0x1000!=0):bad()
        lane_chain.add(target);lane_mark.add(value)
        lanes.append({'-m':('addrtype',),'! --dst-type':'LOCAL','-j':target})
    want=[restore,dns]+lanes+expected[2:]
    if len(route)!=len(want):bad()
    for i,entry in enumerate(want):
        if kp.fields(route[i])!=entry:bad()
    return {'first':order[0],'marks':marks}


def shape_ok(mangle,order):
    """attest_route as a boolean (shared cases with the Lua kernel.attest_route)."""
    try:attest_route(mangle,list(order) if isinstance(order,(list,tuple)) else order)
    except (ValueError,TypeError,KeyError,AttributeError):return False
    return True
