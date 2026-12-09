# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Lanes step 3b: the apply engine of the ONE extra lane (docs/architecture/LANES-GL-2026-11-09.ru.md, owner 09.11.2026).

Python counterpart of lua/lane_apply.lua (shared cases router/tests/lane_apply_cases.json). Pure logic over an injected
`io` (exec, read, write): the caller runs it INSIDE the pair supervisor's lock and re-binds the pair session in the same
lock (so the pair never sees the change as an outside edit). Owner decision 09.11.2026:
  * server move   inside the lane's carrying tunnel, the tunnel-switch.sh writes of server_pick.switch_plan;
  * protocol jump / return   the program MAY change the ORDER of the two route_policy rules of ONE lane and the ENABLE
                  flag of the rule it moves first (as the GL panel does); NEVER the filter (from/to lists, devices, VLAN,
                  domains) and never any other rule. filter_guard() proves it on the live text before and after;
  * backup and journal  the affected options are saved in the journal BEFORE the first write (phase PLANNED, then
                  APPLYING); a failed step, a failed verification or a timeout rolls back from the backup; a crash or a
                  power cut in APPLYING / VERIFYING / ROLLING-BACK is rolled back by resume() at the next start (the
                  same rule as the pair journal: an unverified change is never kept).
Phases: PLANNED -> APPLYING -> VERIFYING -> DONE | ROLLING-BACK -> ROLLED-BACK (FAILED when even the rollback failed:
the journal stays, nothing more is tried, the owner sees it).
"""
import json
import re

import server_pick

JOURNAL='lane-journal.json'
APPLY=['/usr/bin/rtp2.sh']  # GL rebuilds its route rules after a route_policy change (tunnel-switch.sh does the same)
EXEC_SECONDS=30
VERIFY_SECONDS=60
PHASES=('PLANNED','APPLYING','VERIFYING','DONE','ROLLING-BACK','ROLLED-BACK','FAILED','REFUSED')  # REFUSED: a hand-off the live rules refused, nothing written
OPEN=('PLANNED','APPLYING','VERIFYING','ROLLING-BACK')
FILTER=('from_type','from','to_type','to','to_manual','to_list_external')
_SECTION=re.compile(r'[A-Za-z0-9_]{1,64}')
_RULE_LINE=re.compile(r'route_policy\.([A-Za-z0-9_@\[\]-]{1,64})=([a-z_]{1,32})')


def rule_order(text):
    """The route_policy section names in the order `uci show route_policy` lists them (the order GL applies)."""
    out=[]
    for line in text.split('\n') if isinstance(text,str) else []:
        match=_RULE_LINE.fullmatch(line.strip())
        if match and match.group(1) not in out:out.append(match.group(1))
    return out


def filter_of(section):
    """The filter of one rule exactly as uci holds it (lists sorted are NOT equal: the order is kept as written)."""
    section=section if isinstance(section,dict) else {}
    return [[key,section.get(key)] for key in FILTER]


def identity_of(section,lists=None):
    """Who the rule sends where, for "one lane": the filter, but a rule on GL's per-tunnel target list (to_list_external =
    /etc/domain_mac_list/dst_net<id>) is identified by the digest of the list's content, not by its names (two GL tunnels,
    the same targets, one lane). A list that is not given/unreadable/empty -> the raw filter (fail closed). Never used
    by filter_guard, which proves the raw text unchanged."""
    section=section if isinstance(section,dict) else {}
    targets=server_pick.targets_of(section,lists)
    if targets is None:return filter_of(section)
    return [['from_type',section.get('from_type')],['from',section.get('from')],['to_type',section.get('to_type')],
            ['to_manual',section.get('to_manual')],['targets',targets[0]]]


def filter_guard(before_text,after_text,moved):
    """True when every rule's filter is identical and every rule other than `moved` (two section names) is unchanged in
    all its options; only the order of the two lane rules and the enable flag of the first may differ."""
    before=server_pick.parse_uci(before_text).get('route_policy') or {}
    after=server_pick.parse_uci(after_text).get('route_policy') or {}
    if set(before)!=set(after):return False
    for name in before:
        if filter_of(before[name])!=filter_of(after[name]):return False
        if name not in moved and before[name]!=after[name]:return False
        if name in moved:
            a=dict(before[name]);b=dict(after[name]);a.pop('enabled',None);b.pop('enabled',None)
            if a!=b:return False
    order_b=[n for n in rule_order(before_text) if n not in moved];order_a=[n for n in rule_order(after_text) if n not in moved]
    return order_b==order_a


def jump_plan(text,first,second):
    """Put rule `second` (protocol 2 of the lane) right before rule `first` (protocol 1) and make sure it is enabled.
    -> {'code': None | refusal, 'steps', 'undo', 'backup'}. Refusals: PAIR-LANE-RULE-MISSING, PAIR-LANE-RULE-ORDER (already first)."""
    rules=server_pick.parse_uci(text).get('route_policy') or {}
    order=rule_order(text)
    if not all(isinstance(n,str) and _SECTION.fullmatch(n) for n in (first,second)) or first not in order or second not in order or first==second:
        return {'code':'PAIR-LANE-RULE-MISSING','steps':[],'undo':[],'backup':None}
    i1,i2=order.index(first),order.index(second)
    if i2<i1:return {'code':'PAIR-LANE-RULE-ORDER','steps':[],'undo':[],'backup':None}
    enabled=rules.get(second,{}).get('enabled')
    backup={'order':order,'first':first,'second':second,'index':i2,'enabled':enabled if isinstance(enabled,str) else None}
    steps=[['uci','reorder','route_policy.%s=%d'%(second,i1)]]
    if enabled!='1':steps.append(['uci','set','route_policy.%s.enabled=1'%second])
    steps+=[['uci','commit','route_policy'],list(APPLY)]
    return {'code':None,'steps':steps,'undo':undo_jump(backup),'backup':backup}


def undo_jump(backup):
    steps=[['uci','reorder','route_policy.%s=%d'%(backup['second'],backup['index'])]]
    if backup['enabled'] is None:steps.append(['uci','-q','delete','route_policy.%s.enabled'%backup['second']])
    elif backup['enabled']!='1':steps.append(['uci','set','route_policy.%s.enabled=%s'%(backup['second'],backup['enabled'])])
    return steps+[['uci','commit','route_policy'],list(APPLY)]


def server_undo(tunnel,current):
    """The steps that put the tunnel's current server back (server_pick.switch_plan towards the old server)."""
    plan=server_pick.switch_plan(tunnel,current,True,True,False,False)
    return plan['steps'] if plan['code'] is None else []


def record(kind,lane_id,plan,now,extra=None):
    out={'schema':1,'kind':kind,'lane_id':lane_id,'phase':'PLANNED','time':now,'steps':plan['steps'],'undo':plan['undo'],
         'backup':plan.get('backup'),'verified':False,'note':None}
    out.update(extra or {})
    return out


def _save(io,rec):
    try:return io['write'](io['runtime']+'/'+JOURNAL,json.dumps(rec,sort_keys=True,separators=(',',':'))) is True
    except Exception:return False


def _run(io,steps):
    for argv in steps:
        try:rc,_=io['exec'](argv,EXEC_SECONDS)
        except Exception:rc=None
        if rc is None or rc!=0 and '-q' not in argv:return False
    return True


def rollback(io,rec,note):
    rec=dict(rec,phase='ROLLING-BACK',note=note)
    if not _save(io,rec):return dict(rec,phase='FAILED',note=note+'; journal write failed')
    ok=_run(io,rec['undo'])
    rec=dict(rec,phase='ROLLED-BACK' if ok else 'FAILED',note=note if ok else note+'; rollback failed')
    _save(io,rec)
    return rec


def run(io,rec,verify):
    """Apply a PLANNED record: journal APPLYING, the steps, journal VERIFYING, verify() (the tunnel check through the
    lane, at most VERIFY_SECONDS - the caller's job), journal DONE; any failure rolls back from the backup."""
    if rec.get('phase')!='PLANNED':return dict(rec,note='not planned')
    rec=dict(rec,phase='APPLYING')
    if not _save(io,rec):return dict(rec,phase='PLANNED',note='journal write failed, nothing changed')
    if not _run(io,rec['steps']):return rollback(io,rec,'step failed')
    rec=dict(rec,phase='VERIFYING')
    if not _save(io,rec):return rollback(io,rec,'journal write failed')
    try:ok=verify()
    except Exception:ok=False
    # verify() may name its reason (a catalogued PAIR-LANE-* code: the owner's control request aborted it, the lane
    # profile is unknown, the check timed out); the journal records it as the rollback note
    if ok is not True:return rollback(io,rec,ok if isinstance(ok,str) and ok else 'verification failed or timed out')
    rec=dict(rec,phase='DONE',verified=True)
    _save(io,rec)
    return rec


# ---- a12-65 (A-DESIGN §4.3, root A7): the repair move is verified WITHOUT the supervisor's lock --------------------------
# Phase 1 (apply_async, inside the lock): journal APPLYING, the steps, journal VERIFYING with changed_at and the deadlines
# (verify_async True); the caller re-binds the pair session to the NEW server at once and releases the lock - the pair keeps
# deciding while the lane is checked. Phase 2 (verify_verdict / verify_finish, every supervisor pass, no lock, no probe of
# its own): a good row of the lane's own check (the monitor's probe through the interface, status.lane_checks or the
# profile row) newer than changed_at + VERIFY_SETTLE -> DONE; WireGuard without a handshake after the change by
# handshake_deadline -> ROLLING-BACK (WG-SERVER-NO-HANDSHAKE); no good row by verify_deadline -> ROLLING-BACK
# (LANE-SERVER-REPAIR-FAILED). The rollback itself is the reverse server move with the session re-bound to the CURRENT
# session and pair journal (whatever phase they reached meanwhile; never an old snapshot - Nano F2), done in the lock
# while the pair rests; a power cut in VERIFYING / ROLLING-BACK leaves it to the same path.
REPAIR='repair'
VERIFY_SETTLE=5  # s after the change before a check row counts (a probe started before the change ends on the old server)
REPAIR_OK='LANE-SERVER-REPAIR'
LOG_NUMERIC={REPAIR_OK:' VPN-PAIR-375 (005-001-375)'}  # a12-72c (E8/E11): the syslog line of a verified repair names its numeric code; Lua twin: lane_apply.LOG_NUMERIC
REPAIR_FAILED='LANE-SERVER-REPAIR-FAILED'
REPAIR_EXHAUSTED='LANE-SERVER-REPAIR-EXHAUSTED'
REPAIR_WAIT=300  # s a pending rollback may wait for the pair to rest before it is reported once
VERIFY_MAX=VERIFY_SECONDS+360  # Nano X2: the monitor's pass may be up to 300 s apart - without any fresh check row the verdict waits this long


def is_async(rec):
    """A repair record verified without the lock (phase VERIFYING or ROLLING-BACK of apply_async)."""
    return isinstance(rec,dict) and rec.get('verify_async') is True and rec.get('phase') in ('VERIFYING','ROLLING-BACK')


def apply_async(io,rec,now,wireguard):
    """Phase 1 of a repair move: PLANNED -> APPLYING -> the steps -> VERIFYING (changed_at, verify_deadline,
    handshake_deadline for WireGuard). A failed step or journal write rolls back at once (rollback)."""
    if rec.get('phase')!='PLANNED':return dict(rec,note='not planned')
    rec=dict(rec,phase='APPLYING')
    if not _save(io,rec):return dict(rec,phase='PLANNED',note='journal write failed, nothing changed')
    if not _run(io,rec['steps']):return rollback(io,rec,'step failed')
    rec=dict(rec,phase='VERIFYING',verify_async=True,changed_at=now,verify_deadline=now+VERIFY_SECONDS,
             handshake_deadline=now+server_pick.WG_HANDSHAKE_WAIT if wireguard else None)
    if not _save(io,rec):return rollback(io,rec,'journal write failed')
    return rec


def verify_verdict(rec,rows,handshake,now):
    """Phase 2, pure: 'ok' | 'no-handshake' | 'timeout' | 'wait' for a VERIFYING repair record. rows: the monitor's check
    rows ({interface, time, code}: status.lane_checks and status.profiles); handshake: True when the WireGuard interface
    shook hands at or after changed_at (server_pick.handshake_since), else False/None."""
    if not is_async(rec) or rec.get('phase')!='VERIFYING' or not _stamp(rec.get('changed_at')) or not _stamp(now):return 'wait'
    iface=rec.get('interface');changed=rec['changed_at']
    good=any(isinstance(r,dict) and r.get('interface')==iface and _stamp(r.get('time')) and r['time']>changed+VERIFY_SETTLE
             and r.get('code') in (None,'') for r in rows if isinstance(rows,list))
    if good:return 'ok'
    limit=rec.get('handshake_deadline')
    if rec.get('protocol')=='wireguard' and handshake is not True and _stamp(limit) and now>=limit:return 'no-handshake'
    # Nano X2: the deadline counts only with evidence - a fresh (after the settle time) failing row of the lane's own check;
    # without any fresh row (a slow monitor cadence) the verdict waits up to VERIFY_MAX after the change
    fresh=any(isinstance(r,dict) and r.get('interface')==iface and _stamp(r.get('time')) and r['time']>changed+VERIFY_SETTLE
              for r in rows if isinstance(rows,list))
    if _stamp(rec.get('verify_deadline')) and now>=rec['verify_deadline'] and fresh:return 'timeout'
    if now>=changed+VERIFY_MAX:return 'timeout'
    return 'wait'


def verify_finish(rec,verdict,now):
    """The record after a verdict (the caller writes it): DONE (verified, code LANE-SERVER-REPAIR) or ROLLING-BACK (note
    WG-SERVER-NO-HANDSHAKE / LANE-SERVER-REPAIR-FAILED, rollback_since); 'wait' -> the record unchanged."""
    if verdict=='ok':return dict(rec,phase='DONE',verified=True,verified_at=now,code=REPAIR_OK,note=None)
    if verdict in ('no-handshake','timeout'):
        note=server_pick.NO_HANDSHAKE if verdict=='no-handshake' else REPAIR_FAILED
        return dict(rec,phase='ROLLING-BACK',note=note,code=note,rollback_since=now)
    return rec


def resume(io,rec):
    """At the start after a crash or a power cut: an open record is rolled back (never kept unverified); PLANNED wrote
    nothing yet and is dropped. -> the record after the decision (None: nothing to do)."""
    if not isinstance(rec,dict) or rec.get('phase') not in PHASES:return None
    if rec['phase']=='PLANNED':return dict(rec,phase='ROLLED-BACK',note='dropped before the first write')
    if rec['phase'] in ('APPLYING','VERIFYING','ROLLING-BACK'):return rollback(io,rec,'resumed after a restart')
    return None


def pending(rec):
    """The dispatcher's mutex: an open record (or a FAILED one, which needs the owner) blocks every new lane apply."""
    return isinstance(rec,dict) and rec.get('phase') in OPEN+('FAILED',)


# ---- step 3b part 2: the hand-off, the plan on the live rules and the pair session re-bind (owner 09.11.2026) ------
# The monitor's dispatcher (lane_dispatch.decide, execute True) hands the decision to the Auto supervisor through
# REQUEST in RAM; the supervisor (pair_auto.lane_start / lua pair.lane_start) acts on it once, at most REQUEST_AGE s
# old, inside its control lock, while the pair rests (journal empty or ROLLED-BACK), and re-binds its own session in
# the same lock: the pair never sees a lane apply as an outside edit. The journal JOURNAL lives on flash (a power cut
# must find it). Everything below is pure: the supervisor passes what it read.
REQUEST='lane-request.json'
REQUEST_AGE=120
REBIND='PAIR-LANE-REBIND-FAILED'
KINDS=('server','protocol','return')
TIMES_KEEP=10
CHECK_HOLD=3600  # s a blocked check address keeps its country out of the free route (lane_free)
WINDOW=900  # lane_dispatch.WINDOW: the shared switch budget window
_RENAMED=('before','after','restored_order','restore_target_order','restore_before_order','restore_order_origin')


def _int(value):return value if isinstance(value,int) and not isinstance(value,bool) else None


def _stamp(value):return isinstance(value,(int,float)) and not isinstance(value,bool) and value==value and abs(value)<1e15


def request(decision,now):
    """The hand-off row of an executable dispatcher decision (execute True), or None."""
    if not isinstance(decision,dict) or decision.get('execute') is not True or decision.get('action') not in KINDS or not _stamp(now):return None
    row={'time':now,'lane_id':decision.get('lane_id'),'action':decision['action'],'tunnel_id':decision.get('tunnel_id'),
         'to_tunnel_id':decision.get('to_tunnel_id'),'from':decision.get('from'),'to':decision.get('to')}
    # free route (a12-19): the country change and the lane's check address travel with the hand-off (lane_free.after_apply)
    for key in ('country_change','free_route','check_url','purpose','verified'):  # a12-71: verified = a fresh live WireGuard server, applied without a probe
        if decision.get(key) is not None:row[key]=decision[key]
    if decision.get('reason')==REPAIR:row['reason']=REPAIR  # a12-65: the dead-server repair (any lane, verified without the lock)
    return row


def is_repair(row):
    """a12-65: a hand-off of the dead-server repair (a server move, reason 'repair')."""
    return isinstance(row,dict) and row.get('action')=='server' and row.get('reason')==REPAIR


def request_valid(row,now,settings):
    """A hand-off the supervisor may act on: fresh, for the lane the owner chose (option lanes on, lanes_auto), complete.
    a12-65: a repair move (is_repair) is valid for ANY lane while the repair is on (lane_dispatch.repair_on), also with an
    empty or out-of-date lanes_auto (Nano F5)."""
    import lane_dispatch
    settings=settings if isinstance(settings,dict) else {}
    chosen=lane_dispatch.chosen(settings)  # step 4: every lane of option lanes_auto
    repair=is_repair(row) and lane_dispatch.repair_on(settings)
    if settings.get('lanes') is not True or not (chosen or repair):return False
    if not isinstance(row,dict) or not _stamp(row.get('time')) or not _stamp(now) or not 0<=now-row['time']<=REQUEST_AGE:return False
    if _int(row.get('lane_id')) is None or not (repair or str(row['lane_id']) in chosen) or row.get('action') not in KINDS or _int(row.get('tunnel_id')) is None:return False
    if row['action']=='server':
        return all(isinstance(row.get(k),str) and server_pick._LINE.fullmatch(row[k]) for k in ('from','to')) and row['from']!=row['to']
    return _int(row.get('to_tunnel_id')) is not None and row['to_tunnel_id']!=row['tunnel_id']


def _line(value):
    match=server_pick._LINE.fullmatch(value) if isinstance(value,str) else None
    return {'group_id':match.group(2),'profile_id':match.group(3)} if match else None


def plan_for(text,row,lists=None,pair=None):
    """The plan of a valid hand-off on the live `uci -q -X show route_policy` text:
    {'code': None | refusal, 'kind', 'lane': [section names], 'plan', 'verify': {protocol, interface, group_id,
    profile_id} (the tunnel and the server that must carry the lane afterwards)}.
    server    the carrying tunnel's server row['from'] -> row['to'] (switch_plan; undo = back to the live server);
    protocol / return   the rule of row['to_tunnel_id'] is put right before the rule of row['tunnel_id'] (jump_plan); both
              rules must hold the same filter and a kill switch (one lane), never anything else.
    Refusals: PAIR-LANE-RULE-MISSING (a tunnel is gone), PAIR-LANE-STALE (the live server is not row['from']), PAIR-LANE-NOT-ONE-LANE,
    PAIR-LANE-RULE-ORDER (the rule already stands first).
    `lists` ({path: text}, server_pick.read_lists): the content of GL's per-tunnel target lists (identity_of); None = raw values.
    a12-65 (A-DESIGN §4.3, invariant 2 on the live rules): a repair move (is_repair) is refused PAIR-LANE-RULE-MISSING when its
    tunnel is a pair interface (`pair`: the session's managed interfaces), its rule is of kind 'all' or has no kill switch."""
    def refuse(code):return {'code':code,'kind':None,'lane':[],'plan':None,'verify':None}
    rules=server_pick.parse_uci(text if isinstance(text,str) else '')
    tunnels={t['tunnel_id']:t for t in server_pick.tunnels(rules)}
    carrying=tunnels.get(row.get('tunnel_id')) if isinstance(row,dict) else None
    if carrying is None or carrying['interface'] is None:return refuse('PAIR-LANE-RULE-MISSING')
    if is_repair(row):
        section=(rules.get('route_policy') or {}).get(carrying['section']) or {}
        rule=server_pick.rule_of(section,lists)
        if (carrying['interface'] in (pair or ()) or not isinstance(rule,dict) or rule.get('kind')=='all'
                or section.get('killswitch')!='1'):return refuse('PAIR-LANE-RULE-MISSING')
    if row['action']=='server':
        previous=_line(row['from']);target=_line(row['to'])
        if previous is None or target is None or (carrying['group_id'],carrying['current_id'])!=(previous['group_id'],previous['profile_id']):
            return refuse('PAIR-LANE-STALE')
        plan=server_pick.switch_plan(carrying,target,True,True,False,False,1)
        undo=server_undo(carrying,previous)
        if plan['code'] is not None or not undo:return refuse('PAIR-LANE-RULE-MISSING')
        tunnel={k:carrying[k] for k in ('tunnel_id','section','protocol','interface')}
        return {'code':None,'kind':'server','lane':[carrying['section']],
                'plan':{'steps':plan['steps'],'undo':undo,'backup':{'tunnel':tunnel,'from':previous,'to':target}},
                'verify':dict(protocol=carrying['protocol'],interface=carrying['interface'],**target)}
    other=tunnels.get(row.get('to_tunnel_id'))
    if other is None or other['interface'] is None or other['group_id'] is None or other['current_id'] is None:return refuse('PAIR-LANE-RULE-MISSING')
    first,second=carrying['section'],other['section']
    policy=rules.get('route_policy') or {}
    if identity_of(policy.get(first),lists)!=identity_of(policy.get(second),lists) or any(policy.get(n,{}).get('killswitch')!='1' for n in (first,second)):
        return refuse('PAIR-LANE-NOT-ONE-LANE')
    plan=jump_plan(text,first,second)
    if plan['code'] is not None:return refuse(plan['code'])
    return {'code':None,'kind':row['action'],'lane':[first,second],
            'plan':{'steps':plan['steps'],'undo':plan['undo'],'backup':plan['backup']},
            'verify':{'protocol':other['protocol'],'interface':other['interface'],'group_id':other['group_id'],'profile_id':other['current_id']}}


def delta(before,after,lane,kind):
    """before/after: [[section name, pair section id], ...] in the route_policy order (the policy helper's .name and the
    pair's section_id of each). The lane's own change only: every other section keeps its id and its place; kind
    'server' renames the one lane rule in place; kind 'protocol'/'return' (lane = [first, second]) puts second right
    before first, either may be renamed (the enable flag is part of an anonymous rule's id).
    -> {'map': {old id: new id}, 'move': [new id of second, new id of first] | None} or None (not only the lane's change)."""
    def pairs(v):
        return isinstance(v,list) and all(isinstance(x,list) and len(x)==2 and all(isinstance(y,str) and y for y in x) for x in v)
    if not pairs(before) or not pairs(after) or len(before)!=len(after) or not isinstance(lane,list) or kind not in KINDS:return None
    nb=[x[0] for x in before];na=[x[0] for x in after];ib=dict((x[0],x[1]) for x in before);ia=dict((x[0],x[1]) for x in after)
    if len(set(nb))!=len(nb) or set(nb)!=set(na) or len(set(ib.values()))!=len(nb) or len(set(ia.values()))!=len(na):return None
    if len(lane)!=(1 if kind=='server' else 2) or any(n not in ib for n in lane) or len(set(lane))!=len(lane):return None
    if any(ib[n]!=ia[n] for n in nb if n not in lane):return None
    expected=list(nb)
    if kind!='server':
        expected.remove(lane[1]);expected.insert(expected.index(lane[0]),lane[1])
    if na!=expected:return None
    return {'map':{ib[n]:ia[n] for n in lane if ib[n]!=ia[n]},'move':None if kind=='server' else [ia[lane[1]],ia[lane[0]]]}


def transform(order,d):
    """An order the pair keeps (session, selected policy, a journal) after the lane's change: rename, then the move."""
    if not isinstance(order,list) or any(not isinstance(x,str) for x in order) or not isinstance(d,dict) or not isinstance(d.get('map'),dict):return None
    out=[d['map'].get(x,x) for x in order]
    move=d.get('move')
    if move is not None:
        if not isinstance(move,list) or len(move)!=2 or move[0]==move[1] or any(m not in out for m in move):return None
        out.remove(move[0]);out.insert(out.index(move[1]),move[0])
    return out if len(set(out))==len(out) else None


def rebind(state,journal,live_order,live_hash,d):
    """The pair session (and a finished ROLLED-BACK journal) after the lane's own change: (state, journal or None).
    The session order transformed must be the live order; no id of the lane may be a pair rule; the policy hash, the
    remembered selected policy and every order of the finished journal follow (the journal hash only where it was the
    session's). An open pair journal (any other phase) is refused: the lane waits until the pair rests.
    ValueError(REBIND) for anything else - the change is then not explainable and is rolled back.
    a12-65 (A-DESIGN §4.3, Nano F1): a SERVER move (d['move'] None: only the lane rule renamed in place, the order never
    changes) is explained also while the traffic is on the reserve: journal COMMITTED / HELD-ON-RESERVE (the live order is the
    journal's current order, pair_policy.current_order) or at rest with the two pair rules swapped (owner policy hold_reserve,
    pair_policy.rest_order_matches). The session order is then NOT replaced by the live one: it becomes its own order
    renamed (transform), so the pair's session check (state_order_matches / rest_order_matches) keeps holding; the journal's
    orders follow the rename and its hash follows only where it was the session's."""
    import copy
    if not isinstance(state,dict) or not isinstance(d,dict) or not isinstance(live_hash,str) or not re.fullmatch('[a-f0-9]{64}',live_hash):
        raise ValueError(REBIND)
    roles=state.get('policy_roles') if isinstance(state.get('policy_roles'),dict) else {}
    pair=set(roles.get('generic_rules') or [])|{roles.get('source_rule'),roles.get('target_rule')}
    mapping=d.get('map') if isinstance(d.get('map'),dict) else {}
    ids=set(mapping)|set(mapping.values())|set(d.get('move') or [])
    phase=journal.get('phase') if isinstance(journal,dict) else None
    server=d.get('move') is None
    if ids&pair or not isinstance(live_order,list):raise ValueError(REBIND)
    if phase not in (None,'ROLLED-BACK') and not (server and phase in ('COMMITTED','HELD-ON-RESERVE')):raise ValueError(REBIND)
    own=transform(state.get('order'),d)
    if own!=live_order:
        expected=None
        if server and phase in ('COMMITTED','HELD-ON-RESERVE') and isinstance(journal.get('after'),list):expected=journal['after']
        elif server and phase in (None,'ROLLED-BACK') and isinstance(state.get('order'),list):
            a,b=roles.get('source_rule'),roles.get('target_rule')
            if a!=b and a in state['order'] and b in state['order']:
                expected=list(state['order']);i,j=expected.index(a),expected.index(b);expected[i],expected[j]=expected[j],expected[i]
        if expected is None or own is None or transform(expected,d)!=live_order:raise ValueError(REBIND)
    value=copy.deepcopy(state);previous=value.get('policy_hash')
    value['order']=list(live_order) if own==live_order else list(own);value['policy_hash']=live_hash
    selected=value.get('selected_policy')
    if isinstance(selected,dict) and isinstance(selected.get('order'),list):
        order=transform(selected['order'],d)
        if order is None:raise ValueError(REBIND)
        value['selected_policy']=dict(selected,order=order,hash=live_hash)
    if phase is None:return value,None
    renamed=copy.deepcopy(journal)
    def follow(holder,key):
        if isinstance(holder,dict) and isinstance(holder.get(key),list):
            order=transform(holder[key],d)
            if order is None:raise ValueError(REBIND)
            holder[key]=order
    for key in _RENAMED:follow(renamed,key)
    for key in ('before','after'):follow(renamed.get('restore_order_step'),key)
    for key in ('session_order','primary_order'):follow(renamed.get('pair_transition'),key)
    if renamed.get('hash')==previous:renamed['hash']=live_hash
    return value,renamed


ABORTED='PAIR-LANE-ABORTED-BY-OWNER'   # an owner control request (Stop, Start, ...) waited: the verification gave way
UNKNOWN='PAIR-LANE-PROFILE-UNKNOWN'   # Auto's profile list has no profile of the lane tunnel: it cannot be checked
VERIFY='verification failed or timed out'   # a12-54: the apply was rolled back because the new route did not verify
PAIR_DAMAGED='PAIR-LANE-PAIR-DAMAGED'   # a12-59 (W5): after a lane server change the pair's rule or interface differs: undone at once, the lane paused
REFUSALS=('PAIR-LANE-RULE-MISSING','PAIR-LANE-RULE-ORDER','PAIR-LANE-STALE','PAIR-LANE-NOT-ONE-LANE')   # planning refusals: no pause (REBIND pauses: it fails after a verified write - Nano X3 18.11)
PAUSED=(UNKNOWN,VERIFY)   # the notes that pause the same lane (not ABORTED: the owner's Stop; not a verified DONE)


def paused(note):
    """a12-54 (Nano D1): every verification-failure rollback note pauses the lane: UNKNOWN, the plain VERIFY text and any
    other catalogued PAIR-LANE-* reason verify() names - except ABORTED (the owner's Stop) and the planning refusals."""
    if not isinstance(note,str):return False
    if note in PAUSED:return True
    return note.startswith('PAIR-LANE-') and note!=ABORTED and note not in REFUSALS
BACKOFF_FIRST=300
BACKOFF_MAX=3600


def fold(previous):
    """Step 4 (several lanes, one journal record at a time): the per-lane memory the next record carries - the map of
    the previous record ('lanes') with the previous record's own lane folded in: {lane id: {'carrying', 'retry_after',
    'backoff'}} (only known values)."""
    previous=previous if isinstance(previous,dict) else {}
    out={k:dict(v) for k,v in (previous.get('lanes') or {}).items() if isinstance(k,str) and isinstance(v,dict)}
    lane=previous.get('lane_id')
    if _int(lane) is not None:
        own={}
        carrying=previous.get('carrying_after' if previous.get('phase')=='DONE' else 'carrying')
        if _int(carrying) in (1,2):own['carrying']=carrying
        if _stamp(previous.get('retry_after')):own['retry_after']=previous['retry_after']
        if _int(previous.get('backoff')) is not None and paused(previous.get('note')):
            own['backoff']=previous['backoff'];own['backoff_note']=previous['note']
        out[str(lane)]=own
    return out


def lane_memory(rec,lane_id):
    """The journal's memory of one lane: the record's own when it is that lane's, else its entry in the map."""
    rec=rec if isinstance(rec,dict) else {}
    if _int(lane_id) is None:return {}
    if rec.get('lane_id')==lane_id:
        return fold(rec).get(str(lane_id),{})
    entry=(rec.get('lanes') or {}).get(str(lane_id)) if isinstance(rec.get('lanes'),dict) else None
    return entry if isinstance(entry,dict) else {}


def backoff(previous,lane_id,note,now):
    """The retry pause after a refusal or a rollback that a retry cannot cure soon (UNKNOWN; a12-54 also a failed verification,
    else the dispatcher re-requests the lane next pass and it flaps apply -> rollback): 300 s, doubled while the same lane keeps
    failing for the same reason, at most 3600 s; no pause for ABORTED (the owner's Stop); a verified DONE clears it (fold).
    -> {'backoff': s, 'retry_after': time} or {} (no pause)."""
    if not paused(note) or not _stamp(now):return {}
    previous=previous if isinstance(previous,dict) else {}
    memory=lane_memory(previous,lane_id)
    last=memory.get('backoff') if memory.get('backoff_note',UNKNOWN)==note else None
    seconds=min(BACKOFF_MAX,2*last) if _int(last) is not None and last>0 else BACKOFF_FIRST
    return {'backoff':seconds,'retry_after':now+seconds}


def journal_context(rec,lane_id,now):
    """What the monitor's dispatcher needs from the lane journal: the mutex (an open or FAILED record), the times of the
    lane applies in the shared budget, and the protocol carrying the lane: the record's carrying_after once DONE (2 after a
    verified jump, 1 after a verified return), else the carrying it found (pair_auto.lane_start writes both)."""
    rec=rec if isinstance(rec,dict) else {}
    times=[t for t in rec.get('times') or [] if _stamp(t) and 0<=now-t<WINDOW] if _stamp(now) else []
    memory=lane_memory(rec,lane_id)  # step 4: the lane's own record, or its entry in the record's map
    carrying=memory.get('carrying') if _int(memory.get('carrying')) in (1,2) else None
    retry=memory.get('retry_after') if _stamp(memory.get('retry_after')) else None
    out={'apply_pending':pending(rec),'lane_times':times,'lane_carrying':carrying,'lane_retry_after':retry}
    # free route (a12-19): the country whose check address the lane's last apply found blocked, for CHECK_HOLD s
    check=rec.get('check') if rec.get('lane_id')==lane_id else None
    if (isinstance(check,dict) and check.get('state')=='blocked' and isinstance(check.get('country'),str) and check['country']
            and _stamp(rec.get('time')) and _stamp(now) and 0<=now-rec['time']<CHECK_HOLD):out['lane_check_blocked']=check['country']
    return out


def times_after(rec,now):
    """The apply times the next record carries (the shared budget): the last TIMES_KEEP within WINDOW, plus now."""
    rec=rec if isinstance(rec,dict) else {}
    kept=[t for t in rec.get('times') or [] if _stamp(t) and 0<=now-t<WINDOW]
    return (kept+[now])[-TIMES_KEEP:]
