# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Lanes, mode 1 step 3: the shared dispatcher for ONE extra lane beside the pair (docs/architecture/LANES-GL-2026-11-09.ru.md).

Python counterpart of lua/lane_dispatch.lua (shared cases router/tests/lane_dispatch_cases.json). Pure logic, no I/O:
decide() reads status.lanes (lanes.view: states, advice, kill switches), the owner settings and what the monitor pass
knows about the pair, the firmware and the lane journal, and returns the dispatcher's decision for the lane the owner
chose (option lanes_auto, expert opt-in option lanes). Step 3b part 2 (owner 09.11.2026): a server move, a protocol
jump or a return that passed every guard below is executable (execute True); the monitor hands it to the Auto
supervisor (lane_apply.REQUEST), which applies it inside its control lock with the pair session re-bound (pair_auto.
lane_start), verifies the lane through its tunnel and rolls back on any failure. A jump or a return changes only the
order and the enable flag of the two route_policy rules of that lane, never their filter (needs_rule_order marks it).
With option lanes off nothing here runs and the pair is unchanged.

Order of the checks (architecture 3.1, 5, 7):
  off / not-found / standard   no lane chosen, unknown, or the pair's own lane (the pair supervisor manages it);
  no-killswitch                a protocol of the lane has no GL kill switch: a lane without a working server could send
                               its traffic around the VPN, so the dispatcher never manages it;
  wan                          every lane is down (or a WAN-* event is fresh) and no server answers: mass failure = the
                               internet (WAN-001), nothing is switched;
  healthy                      the carrying protocol works (and no return is due);
  server                       the carrying protocol fails and the server_pick rule names a better server: move inside
                               the same tunnel first (cheap);
  protocol                     no server of the carrying protocol answers, >= 2 did not (advice protocol-blocked) or it
                               fails while the other protocol works, the internet works: jump to the other protocol;
  return                       on protocol 2 while protocol 1 works for RETURN_STABLE s (hysteresis): back to protocol 1;
  blocked                      nothing works and nothing better is known: the lane stays blocked by its kill switch;
  apply-pending                a wanted apply waits: a lane apply record is still open or FAILED (lane_apply.pending);
  backoff                      a wanted apply waits: the last one could not be checked (lane_apply.UNKNOWN, the lane profile
                               is not in Auto's list) - 300 s, doubled up to 3600 s, never an endless retry loop;
  pair-busy / vendor-busy      a wanted apply waits (queued): one apply at a time - the pair supervisor is switching or the
                               GL switch holds its lock;
  budget                       a wanted apply waits: the lane budget (BUDGET per WINDOW s): the applies of ALL lanes in
                               the lane journal only (a12-58, W4: the pair's own transitions never starve a lane; one apply at a
                               time and the pair-busy guard stay).
Every other wanted action is executable (execute True).

Free route (a12-19, owner 12.11.2026; lane_free.py): for a lane whose settings.lanes_config holds free_route >= 1, a
decision that ends in 'blocked' (or 'country' for a Stable lane, which can hold a level only after the owner's confirmation)
becomes a server move inside the lane's own carrying tunnel to the first alive server of free_route.plan's order (own chain
first, then the any-country pool of the same protocol): reason 'free-route', with country_change {from, to} and the lane's
check_url; it passes the same guards (one apply at a time, budget). A country whose check address was found blocked
(ctx lane_check_blocked) is skipped. Level 2 is decided only (decide_all 'borrow', applied FREE-ROUTE-L2-PENDING).

Step 4 (owner 09.11.2026): Auto for ALL lanes, opt-in per lane - option lanes_auto lists the lane ids ('6010 6020', at
most MAX_LANES), option lanes_character gives each its character ('6010:stable 6020:fast'; absent = normal). A character
is a combination of the rules above, nothing new:
  normal   as above (return after RETURN_STABLE s);
  stable   (bank, government) the same exit country: a server move only to an answering server of the same country as
           the current one, a protocol jump only when the other protocol's current server is in the same country
           (country = the location text before its first comma, ASCII case folded; unknown = not the same); a failure
           confirmed on CONFIRM passes in a row (confirming); return after 900 s;
  fast     (video, games) leaves a server for a >= 20 % faster one even while it works (server_pick's own 'faster'
           advice); return after 120 s.
decide_all() decides every chosen lane and keeps ONE apply at a time across them: the first executable by priority
(stable, normal, fast, then the order of lanes_auto) keeps execute, every other one waits (lane-queued).

a12-65 (owner 21.11.2026, A-DESIGN §1-§4; marathon 19-21.11: a dead lane server was never replaced, the lane was down for the
whole 176-197 s failure although 5 live servers of Ukraine were in its GL list): the DEAD-SERVER REPAIR of a lane, option
lane_server_repair (absent = on), only with option lanes, independent of lanes_auto and of server_pick. decide_repair():
for every non-standard lane (decide_all; for a chosen lane only when its own rules end in 'blocked'/'country') a server
move inside the carrying tunnel, reason 'repair', when
  D1 the lane is no pair lane (no pair role, rule kind not 'all') and every protocol has the GL kill switch;
  D2 the carrying protocol's own check (status.lane_checks / the monitor row) is down on REPAIR_CONFIRM passes in a row and
     for at least REPAIR_MIN_DOWN s (the handshake of the current WireGuard server is not looked at: root A3);
  D3 no mass failure (every lane down and nothing answers, a fresh WAN-* event, or every pair channel down): 'wan';
  D4 the server round measured this tunnel after the failure began (ctx repair measured_at >= down_since): else 'measuring';
  D5 the tunnel's last change is REPAIR_DWELL s old ('dwell'), (a12-71: neither the hourly limit of server_pick nor its exhaustion stops the repair of a failed server:
     the walk goes through the whole list of the channel).
The target: an answering server of the tunnel's own list, not the current one, not rejected, switchable, on another host
than the current one; the same country first; another country only when the lane is not 'stable' (owner question 1:
default). None: 'no-spare' (one server in the list) or 'no-server'. Then the guards of every apply (apply-pending,
backoff, pair-busy, vendor-busy, budget). The Auto supervisor applies it in its lock and verifies it WITHOUT holding the
lock (lane_apply.verify_verdict, pair.lane_verify_step); a failed one is rolled back and rejected (server_pick.reject).
"""
import re

import server_pick
BUDGET=3
WINDOW=900
RETURN_STABLE=300
WAN_FRESH=120
PAIR_BUSY=('ARMED','APPLYING','WAIT-CLIENT','RESTORING')
ACTIONS=('none','wait','server','protocol','return')
MAX_LANES=8
CHARACTERS={'stable':{'return_stable':900,'confirm':2,'faster':False,'same_country':True,'priority':0},
            'normal':{'return_stable':RETURN_STABLE,'confirm':1,'faster':False,'same_country':False,'priority':1},
            'fast':{'return_stable':120,'confirm':1,'faster':True,'same_country':False,'priority':2}}
_ID=re.compile('[0-9]{1,9}')
REPAIR_CONFIRM=2    # D2: down passes in a row
REPAIR_MIN_DOWN=20  # D2: s since the first failed check
REPAIR_DWELL=120    # D5: s since the last change of the tunnel
REPAIR_RECOVER=60   # s up in a row that lift an exhausted tunnel
REPAIR_KEYS=('lane_id','down_since','down_passes','up_since','recovered_at')
DATA_SILENT_FRESH=300  # a12-70: s a TUNNEL-DATA-SILENT verdict of the server round on the lane's current server counts (server_pick.TXRX_STALE)
# a12-71 (owner 23.11.2026, the golden rule: first EVERY server inside the channel, only then another channel/protocol):
# VERIFIED_FRESH s - a WireGuard server that answered the background check of a round this young is applied without a probe of its
# own; CODE_NO_LIVE / CODE_EXHAUSTED - the honest codes of an empty channel; CHANNEL_EMPTY - the waits that open the second stage
# (another protocol of the lane, only when the lane's own rules allow it); CODE_STALE - a lanes_auto id that is no lane any more
VERIFIED_FRESH=180
CODE_NO_LIVE='SERVER-DEAD-NO-ALTERNATIVE'
CODE_EXHAUSTED='LANE-SERVER-REPAIR-EXHAUSTED'
CODE_STALE='LANE-AUTO-NOT-FOUND'
CHANNEL_EMPTY=('no-server','no-spare','exhausted','limit')


def chosen(settings):
    """The lane ids of option lanes_auto, in order, unique, at most MAX_LANES ('6010 6020' or '6010,6020')."""
    value=settings.get('lanes_auto') if isinstance(settings,dict) else None
    out=[]
    for part in (value.replace(',',' ').split() if isinstance(value,str) else []):
        if _ID.fullmatch(part) and part not in out:out.append(part)
    return out[:MAX_LANES]


def character(settings,lane_id):
    """The character of a lane from option lanes_character ('6010:stable 6020:fast'); normal when absent or unknown."""
    value=settings.get('lanes_character') if isinstance(settings,dict) else None
    for part in (value.replace(',',' ').split() if isinstance(value,str) else []):
        lid,_,name=part.partition(':')
        if lid==str(lane_id) and name in CHARACTERS:return name
    return 'normal'


def country(location):
    """The country key of a server location: the text before its first comma, trimmed, ASCII case folded; None unknown."""
    if not isinstance(location,str):return None
    key=''.join(c.lower() if 'A'<=c<='Z' else c for c in location.split(',')[0].strip(' \t'))
    return key or None


def _int(value):return value if isinstance(value,int) and not isinstance(value,bool) else None


def _dict(value):return value if isinstance(value,dict) else {}


def _num(value):return value if isinstance(value,(int,float)) and not isinstance(value,bool) and value==value and abs(value)<1e15 else None


def _floor(value):
    v=_num(value)
    return int(v//1) if v is not None else None


def budget_used(times,now):
    """How many switches in times fall into the last WINDOW seconds (a12-58: times are the lane applies only)."""
    return sum(1 for t in times if isinstance(t,(int,float)) and not isinstance(t,bool) and 0<=now-t<WINDOW)


def _result(action,reason,lane_id=None,**extra):
    out={'action':action,'reason':reason,'lane_id':lane_id,'tunnel_id':None,'from':None,'to':None,'to_tunnel_id':None,
         'needs_rule_order':False,'execute':False,'queued':None}
    out.update(extra)
    return out


def context(status,vendor_busy=False):
    """The dispatcher's view of the pass from the status alone: the pair state, the times of the pair transitions
    (native_history events), the newest WAN-* event; vendor_busy is the GL switch lock of the chosen lane's tunnels."""
    status=status if isinstance(status,dict) else {}
    native=status.get('native_failover') if isinstance(status.get('native_failover'),dict) else {}
    history=status.get('native_history') if isinstance(status.get('native_history'),dict) else {}
    times=[e['time'] for e in history.get('events') or [] if isinstance(e,dict) and _num(e.get('time')) is not None]
    wan=None
    for e in status.get('events') or []:
        if isinstance(e,dict) and isinstance(e.get('code'),str) and e['code'].startswith('WAN-') and _num(e.get('time')) is not None:
            if wan is None or e['time']>wan:wan=e['time']
    return {'pair_state':native.get('state') if isinstance(native.get('state'),str) else None,'vendor_busy':vendor_busy is True,
            'switch_times':times,'wan_event':wan}


def decide(view,settings,ctx,now,memory=None,lane_id=None):
    """The decision for one chosen lane (lane_id; None: the first of lanes_auto) and the dispatcher memory
    {'lane_id','carrying','p1_up_since','down_passes'} for the next pass.
    ctx: {'pair_state': native state, 'vendor_busy': bool, 'switch_times': [time], 'wan_event': time | None} and, from the
    lane journal (lane_apply.journal_context): 'apply_pending', 'lane_times' [time], 'lane_carrying' 1 | 2 | None,
    'lane_retry_after' time | None."""
    settings=settings if isinstance(settings,dict) else {};ctx=ctx if isinstance(ctx,dict) else {}
    memory=memory if isinstance(memory,dict) else {}
    now=_num(now) or 0
    # a12-58 (W4): the budget counts lane applies only (all lanes, the lane journal); the pair transitions (switch_times) do not
    used=budget_used(ctx.get('lane_times') if isinstance(ctx.get('lane_times'),list) else [],now)
    budget={'used':used,'limit':BUDGET,'window':WINDOW}
    ids=chosen(settings)
    target=str(lane_id) if lane_id is not None else (ids[0] if ids else '')
    name=character(settings,target) if target in ids else None
    rules=CHARACTERS[name] if name else CHARACTERS['normal']
    def done(result,keep=None):
        result['budget']=budget;result['time']=_floor(now);result['character']=name
        return result,(keep if keep is not None else {'lane_id':None,'carrying':None,'p1_up_since':None,'down_passes':None})
    if settings.get('lanes') is not True or target=='' or target not in ids:return done(_result('none','off'))
    lanes=view.get('lanes') if isinstance(view,dict) and isinstance(view.get('lanes'),list) else []
    lane=next((l for l in lanes if isinstance(l,dict) and str(l.get('lane_id'))==target),None)
    lane_id=int(target)
    if lane is None:return done(_result('none','not-found',lane_id))
    if lane.get('standard') is True:return done(_result('none','standard',lane_id))
    protocols=[p for p in lane.get('protocols') or [] if isinstance(p,dict)]
    if not protocols:return done(_result('none','not-found',lane_id))
    if any(p.get('killswitch') is not True for p in protocols):return done(_result('none','no-killswitch',lane_id))
    first=protocols[0];other=protocols[1] if len(protocols)>1 else None
    # carrying protocol: protocol 2 once it carried (memory, until a return) or while protocol 1 is not connected and
    # protocol 2 works (GL then routes the lane by protocol 2); otherwise protocol 1
    mine=memory.get('lane_id')==lane_id
    # after a verified jump or return the lane journal names the carrying protocol (the live rule order)
    known=_int(ctx.get('lane_carrying')) if _int(ctx.get('lane_carrying')) in (1,2) else None
    on_second=other is not None and (known==2 if known is not None else
                                     ((mine and memory.get('carrying')==2) or (first.get('state')=='idle' and other.get('state')=='up')))
    carrying=other if on_second else first
    since=memory.get('p1_up_since') if mine else None
    since=(_floor(now) if since is None else since) if first.get('state')=='up' else None
    passes=memory.get('down_passes') if mine and _int(memory.get('down_passes')) is not None else 0
    passes=min(passes+1,99) if carrying.get('state')=='down' else 0
    keep={'lane_id':lane_id,'carrying':2 if on_second else 1,'p1_up_since':since,'down_passes':passes}
    def answering(p):return any(isinstance(s,dict) and s.get('alive') is True for s in p.get('servers') or [])
    every_lane_down=bool(lanes) and all(isinstance(l,dict) and l.get('lamp')=='r' for l in lanes)
    nothing_answers=not any(answering(p) for l in lanes if isinstance(l,dict) for p in l.get('protocols') or [] if isinstance(p,dict))
    wan_at=_num(ctx.get('wan_event'))
    if (every_lane_down and nothing_answers) or (wan_at is not None and 0<=now-wan_at<=WAN_FRESH):
        return done(_result('wait','wan',lane_id),keep)
    advice=[a for a in lane.get('advice') or [] if isinstance(a,dict)]
    def current(p):
        return next((s for s in p.get('servers') or [] if isinstance(s,dict) and s.get('current') is True),None) if isinstance(p,dict) else None
    # a12-65: a server that did not come up after a change is not chosen again (ctx repair: server_pick.rejected)
    skip=set(_dict(_dict(ctx.get('repair')).get(str(carrying.get('tunnel_id')))).get('rejected') or [])
    def same_country_target(p):
        """stable: the best answering server of the same country as the current one (the list is in rank order)."""
        cur=current(p);home=country(cur.get('location')) if cur else None
        if home is None:return None
        return next((s for s in p.get('servers') or [] if isinstance(s,dict) and s.get('current') is not True and s.get('alive') is True
                     and country(s.get('location'))==home and s.get('profile') not in skip),None)
    import lane_free
    fr=lane_free.free_settings(settings,lane_id)
    free_open=fr['free_route']>=1  # a Stable lane stores a level only after the owner's confirmation (stable_confirmed)
    def want():
        if carrying is other and first.get('state')=='up' and since is not None and _floor(now)-since>=rules['return_stable']:
            return _result('return','return',lane_id,tunnel_id=other.get('tunnel_id'),to_tunnel_id=first.get('tunnel_id'),needs_rule_order=True)
        if carrying.get('state')!='down':
            faster=next((a for a in advice if a.get('level')=='server' and a.get('reason')=='faster' and a.get('tunnel_id')==carrying.get('tunnel_id')
                         and a.get('to') not in skip),None)  # a12-65 (Nano D5): never a rejected server
            if rules['faster'] and faster is not None:
                return _result('server','faster',lane_id,tunnel_id=carrying.get('tunnel_id'),**{'from':faster.get('from')},to=faster.get('to'))
            return _result('none','healthy',lane_id,tunnel_id=carrying.get('tunnel_id'))
        if passes<rules['confirm']:return _result('wait','confirming',lane_id,tunnel_id=carrying.get('tunnel_id'))
        if rules['same_country']:
            target=same_country_target(carrying);cur=current(carrying)
            if target is not None:
                return _result('server','server',lane_id,tunnel_id=carrying.get('tunnel_id'),**{'from':cur.get('profile')},to=target.get('profile'))
        else:
            move=next((a for a in advice if a.get('level')=='server' and a.get('tunnel_id')==carrying.get('tunnel_id') and a.get('to') not in skip),None)
            if move is not None:
                return _result('server','server',lane_id,tunnel_id=carrying.get('tunnel_id'),**{'from':move.get('from')},to=move.get('to'))
        jump=next((a for a in advice if a.get('level')=='protocol' and a.get('tunnel_id')==carrying.get('tunnel_id')),None)
        if jump is not None and carrying is first:
            if rules['same_country'] and not free_open:  # owner 12.11.2026: a confirmed free route lifts the country rule
                to=next((p for p in protocols if p.get('tunnel_id')==jump.get('to_tunnel_id')),None)
                a,b=current(first),current(to)
                if a is None or b is None or country(a.get('location')) is None or country(a.get('location'))!=country(b.get('location')):
                    return _result('wait','country',lane_id,tunnel_id=carrying.get('tunnel_id'))
            return _result('protocol','protocol',lane_id,tunnel_id=first.get('tunnel_id'),to_tunnel_id=jump.get('to_tunnel_id'),needs_rule_order=True)
        return _result('wait','blocked',lane_id,tunnel_id=carrying.get('tunnel_id'))
    result=want()
    if result['reason'] in ('blocked','country'):
        move=lane_free.free_move(lane,lanes,fr,carrying,now,ctx.get('lane_check_blocked')) if free_open else None
        if move is not None:
            result=_result('server','free-route',lane_id,tunnel_id=carrying.get('tunnel_id'),**{'from':move['from']},to=move['to'],
                           country_change=move['country_change'],free_route=move['free_route'],check_url=fr['check_url'],purpose=fr['purpose'])
    # a12-70 (Nano f632590d X2): a server move inside an OpenVPN tunnel opens a new session - while ACCOUNT-SESSION-LIMIT-SUSPECTED
    # holds (repair_context account_until, OpenVPN tunnels only) the chosen lane waits like the repair does (no login storm)
    if result['action']=='server':
        hold=_num(_dict(_dict(ctx.get('repair')).get(str(result.get('tunnel_id')))).get('account_until'))
        if hold is not None and now<hold:return done(_result('wait','account',lane_id,tunnel_id=result.get('tunnel_id'),queued='server',until=hold),keep)
    if result['action'] in ('server','protocol','return'):
        # one apply at a time (the pair supervisor or the GL switch is applying), then the shared budget
        if ctx.get('apply_pending') is True:return done(_result('wait','apply-pending',lane_id,queued=result['action']),keep)
        retry=_num(ctx.get('lane_retry_after'))
        if retry is not None and now<retry:return done(_result('wait','backoff',lane_id,queued=result['action']),keep)
        if ctx.get('pair_state') in PAIR_BUSY:return done(_result('wait','pair-busy',lane_id,queued=result['action']),keep)
        if ctx.get('vendor_busy') is True:return done(_result('wait','vendor-busy',lane_id,queued=result['action']),keep)
        if used>=BUDGET:return done(_result('wait','budget',lane_id,queued=result['action']),keep)
        result['execute']=True
    return done(result,keep)


def repair_on(settings):
    """a12-65 (owner 21.11.2026): the dead-server repair of a lane - option lane_server_repair, absent = on - only while
    option lanes is on (the lane checks run only then)."""
    return isinstance(settings,dict) and settings.get('lanes') is True and settings.get('lane_server_repair') not in (False,'0')


def repair_context(picked,state,now):
    """a12-65: what decide_repair needs per tunnel (key: the tunnel id as text) from the server block (status.server_pick:
    measured_at) and the server change memory (server-pick-state.json): {'measured_at', 'left' (server_pick.changes_left),
    'last_change' (the newest change time or None), 'rejected' [profile], 'exhausted_until' (time or None), 'list' [profile] (GL's list order)}."""
    out={};now=_num(now) or 0
    state=state if isinstance(state,dict) else {}
    history=state.get('changes') if isinstance(state.get('changes'),dict) else {}
    for t in (picked.get('tunnels') if isinstance(picked,dict) and isinstance(picked.get('tunnels'),list) else []):
        tid=_int(t.get('tunnel_id')) if isinstance(t,dict) else None
        if tid is None:continue
        left,times=server_pick.changes_left(history,tid,now)
        stamps=[_num(x) for x in times if _num(x) is not None]
        out[str(tid)]={'measured_at':_num(t.get('measured_at')),'left':left,'last_change':max(stamps) if stamps else None,
                       'rejected':server_pick.rejected(state,tid,now),'exhausted_until':server_pick.exhausted(state,tid,now)}
        # a12-71 (owner 23.11.2026, golden rule): GL's own list of this tunnel in file order (the candidates of the block are not ranked): the lane
        # repair walks it №1, №2, №3 ... (decide_repair); the view's servers are ranked by latency and carry no list position
        names=[c['profile'] for c in t.get('candidates') or [] if isinstance(c,dict) and isinstance(c.get('profile'),str)]
        if names:out[str(tid)]['list']=names
        # a12-70 (stand 22.11 12:07: lane 8065 cycled through servers during an AUTH_FAILED storm, VENDOR-WORKER-BUSY): while
        # ACCOUNT-SESSION-LIMIT-SUSPECTED holds no new OpenVPN session is opened - an OpenVPN lane's repair waits it out
        until=server_pick.account_until(state,now) if t.get('protocol')=='openvpn' else None
        if until is not None:out[str(tid)]['account_until']=until
        # a12-71: the time of the newest failed move of this tunnel (a rejection): a failed move does not start the dwell of the next try
        failed=[v for k,v in server_pick.rejections(state,now).items() if k.startswith('%d:'%tid) and _num(v) is not None]
        if failed:out[str(tid)]['rejected_at']=max(failed)
        silent=t.get('data_silent')  # a12-70: the round found the current server sending without receiving (TUNNEL-DATA-SILENT)
        if isinstance(silent,dict) and isinstance(silent.get('profile'),str) and _num(silent.get('time')) is not None:
            out[str(tid)]['data_silent']={'profile':silent['profile'],'time':_num(silent['time'])}
    return out


ORDERS=('fastest','list')


def server_order(settings):
    """The owner's setting server_order: 'list' (the next server of GL's own list after the failed one, wrapping) or 'fastest' (DEFAULT: the next live
    server with the lowest latency). Everything else is 'fastest'. Lua: lane_dispatch.server_order; server_pick.order_name is the same reading."""
    return 'list' if isinstance(settings,dict) and settings.get('server_order')=='list' else 'fastest'


NO_LIVE_NUMERIC='VPN-SRV-059, 005-010-059'
NO_LIVE_TEXT={'no-server':'every other server of the channel list is dead, rejected, or on the host of a failed channel',
              'no-spare':'the channel list holds no other server'}


def no_live_lines(decisions,seen):
    """a12-71 (stand -71d P4: SERVER-DEAD-NO-ALTERNATIVE was only in status.lanes.dispatches[].code, never in the log): ONE log line per lane
    episode of an empty channel - (lines, seen'): seen = {lane id text: True} of the lanes that carried the code on the previous pass; a lane
    that keeps the code logs nothing again, a lane that lost it and gets it again is a new episode. Lua: lane_dispatch.no_live_lines."""
    seen=seen if isinstance(seen,dict) else {}
    lines=[];now={}
    for d in decisions if isinstance(decisions,list) else []:
        if not isinstance(d,dict) or d.get('code')!=CODE_NO_LIVE or not isinstance(d.get('lane_id'),int) or isinstance(d.get('lane_id'),bool):continue
        key=str(d['lane_id']);now[key]=True
        if key in seen:continue
        lines.append('%s (%s): lane %s tunnel %s: no live server is left in the channel (%s); the lane waits and looks again'
                     %(CODE_NO_LIVE,NO_LIVE_NUMERIC,d['lane_id'],d.get('tunnel_id'),NO_LIVE_TEXT.get(d.get('reason'),NO_LIVE_TEXT['no-server'])))
    return lines,now


def _quiet(on):
    """a12-70: the signal that failed the lane, in the decision (only when it was the data-plane one)."""
    return {'signal':server_pick.DATA_SILENT} if on else {}


def decide_repair(view,settings,ctx,now,memory=None,lane_id=None,standby=False):
    """a12-65: the dead-server repair decision of ONE lane (lane_id) and its memory {'lane_id', 'down_since', 'down_passes',
    'up_since', 'recovered_at'} (the module text: D1-D5, the target, the guards). ctx: the decide() context plus 'repair'
    (repair_context) and the lane journal's part (apply_pending, lane_times, lane_carrying, lane_retry_after).
    a12-72 (stand 71e, lane 676 'Ukraine': WG wgclient1 carried, its OpenVPN member ovpnclient2 lost its server and was never repaired: only the
    CARRYING member was looked at): standby=True decides the member that does NOT carry the lane, with its own memory (decide_all keeps it under
    'repair:<lane id>:standby') and the very same rules - D1-D5, the target walk, the guards; the decision then names member 'standby'."""
    settings=settings if isinstance(settings,dict) else {};ctx=ctx if isinstance(ctx,dict) else {}
    memory=memory if isinstance(memory,dict) else {}
    now=_num(now) or 0
    used=budget_used(ctx.get('lane_times') if isinstance(ctx.get('lane_times'),list) else [],now)
    budget={'used':used,'limit':BUDGET,'window':WINDOW}
    target=str(lane_id) if lane_id is not None and _ID.fullmatch(str(lane_id)) else ''
    name=character(settings,target)
    def done(result,keep=None):
        result['budget']=budget;result['time']=_floor(now);result['character']=name
        if standby:result['member']='standby'
        return result,(keep if keep is not None else {k:None for k in REPAIR_KEYS})
    if not repair_on(settings) or target=='':return done(_result('none','repair-off',int(target) if target else None))
    lanes=view.get('lanes') if isinstance(view,dict) and isinstance(view.get('lanes'),list) else []
    lane=next((l for l in lanes if isinstance(l,dict) and str(l.get('lane_id'))==target),None)
    lid=int(target)
    if lane is None:return done(_result('none','not-found',lid))
    protocols=[p for p in lane.get('protocols') or [] if isinstance(p,dict)]
    rule=lane.get('rule') if isinstance(lane.get('rule'),dict) else {}
    # D1: never a pair lane, never an all-traffic rule (it may carry everything), never without the GL kill switch
    if lane.get('standard') is True or rule.get('kind')=='all' or any(p.get('role') is not None for p in protocols):return done(_result('none','standard',lid))
    if not protocols:return done(_result('none','not-found',lid))
    if any(p.get('killswitch') is not True for p in protocols):return done(_result('none','no-killswitch',lid))
    first=protocols[0];other=protocols[1] if len(protocols)>1 else None
    known=_int(ctx.get('lane_carrying')) if _int(ctx.get('lane_carrying')) in (1,2) else None
    # Nano D4: protocol 1 idle and protocol 2 up OR down -> GL routes the lane by protocol 2 (its failure is the one to repair)
    on_second=other is not None and (known==2 if known is not None else (first.get('state')=='idle' and other.get('state') in ('up','down')))
    carrying=other if on_second else first
    if standby:
        # a12-72: the member the lane does NOT run on (a lane of one protocol has none); everything below reads it as "the tunnel under repair"
        carrying=first if on_second else other
        if carrying is None:return done(_result('none','healthy',lid))
    mine=memory.get('lane_id')==lid
    state=carrying.get('state')
    # a12-70 (MT3000 -69 m69-ovlane: an OpenVPN lane interface stays «up» under a full block of its server): the server round's
    # TUNNEL-DATA-SILENT verdict on the carrying tunnel's CURRENT server (sends, receives nothing >= 15 s, DATA_SILENT_FRESH s
    # old at most) is a failed lane like a failed check; a move to another server ends it (another current profile)
    silent=_dict(_dict(_dict(ctx.get('repair')).get(str(carrying.get('tunnel_id')))).get('data_silent'))
    head=next((s for s in carrying.get('servers') or [] if isinstance(s,dict) and s.get('current') is True),None)
    mark=head.get('profile') if head else carrying.get('current')
    quiet=(state!='down' and isinstance(mark,str) and silent.get('profile')==mark and _num(silent.get('time')) is not None
           and 0<=now-silent['time']<=DATA_SILENT_FRESH)
    if quiet:state='down'
    recovered=_num(memory.get('recovered_at')) if mine else None
    if state=='down':
        before=_num(memory.get('down_since')) if mine else None
        up=_num(memory.get('up_since')) if mine else None
        if before is None and up is not None and _floor(now)-up>=REPAIR_RECOVER:recovered=_floor(now)  # it was up long enough
        since=before if before is not None else _floor(now)
        passes=min(((_int(memory.get('down_passes')) or 0) if mine else 0)+1,99)
        up=None
    else:
        since=None;passes=0
        up=((_num(memory.get('up_since')) if mine and _num(memory.get('up_since')) is not None else _floor(now)) if state=='up' else None)
    keep={'lane_id':lid,'down_since':since,'down_passes':passes,'up_since':up,'recovered_at':recovered}
    tid=carrying.get('tunnel_id')
    if state!='down':return done(_result('none','healthy',lid,tunnel_id=tid),keep)
    # D3: a mass failure is the internet, never a server
    def answering(p):return any(isinstance(s,dict) and s.get('alive') is True for s in p.get('servers') or [])
    every_lane_down=bool(lanes) and all(isinstance(l,dict) and l.get('lamp')=='r' for l in lanes)
    nothing_answers=not any(answering(p) for l in lanes if isinstance(l,dict) for p in l.get('protocols') or [] if isinstance(p,dict))
    wan_at=_num(ctx.get('wan_event'))
    pair=next((l for l in lanes if isinstance(l,dict) and l.get('standard') is True),None)
    pair_states=[p.get('state') for p in (pair or {}).get('protocols') or [] if isinstance(p,dict)]
    pair_down=bool(pair_states) and 'down' in pair_states and 'up' not in pair_states
    if (every_lane_down and nothing_answers) or (wan_at is not None and 0<=now-wan_at<=WAN_FRESH) or pair_down:
        return done(_result('wait','wan',lid,tunnel_id=tid),keep)
    if passes<REPAIR_CONFIRM or _floor(now)-since<REPAIR_MIN_DOWN:return done(_result('wait','confirming',lid,tunnel_id=tid,**_quiet(quiet)),keep)
    rep=_dict(_dict(ctx.get('repair')).get(str(tid)))
    # a12-70: the VPN account is suspected busy (ACCOUNT-SESSION-LIMIT-SUSPECTED): another server would fail the same way and
    # every try costs a GL vendor worker - the OpenVPN lane waits for the account pause, no server is tried
    hold=_num(rep.get('account_until'))
    if hold is not None and now<hold:return done(_result('wait','account',lid,tunnel_id=tid,until=hold,**_quiet(quiet)),keep)
    measured=_num(rep.get('measured_at'))
    # a12-71 (stand -70 B4 ovpn: the lane was never asked): TUNNEL-DATA-SILENT is found by the very round that measures the lane's servers
    # (the same time), so that round is never later than the failure it opened (`since` = the pass that read it): the repair waited for a
    # SECOND round, longer than a block of 105 s. The round of the verdict is the measurement.
    stime=_num(silent.get('time'))
    if measured is None or not (measured>=since or (quiet and stime is not None and measured>=stime)):
        return done(_result('wait','measuring',lid,tunnel_id=tid),keep)
    # a12-71 (owner 23.11.2026, golden rule): the repair of a failed lane answers a FAILED server - it walks through every server of the channel
    # and is never stopped by the exhaustion ('exhausted_until': 3 failed servers within an hour) or by the hourly limit; both belong to the change
    # to a better server only. The walk ends when the channel has no candidate left ('no-server' / 'no-spare').
    servers=[s for s in carrying.get('servers') or [] if isinstance(s,dict)]
    cur=next((s for s in servers if s.get('current') is True),None)
    home=country(cur.get('location')) if cur else None;host=server_pick.host_of(cur)
    skip=set(x for x in rep.get('rejected') or [] if isinstance(x,str))
    # A-DESIGN §7.7 (coordinator 21.11: one host serves several protocols): the hosts of the current servers of every failed
    # protocol of the view (any lane, the pair too) are never a target
    dead=set()
    for l in lanes:
        for p in (l.get('protocols') or [] if isinstance(l,dict) else []):
            if isinstance(p,dict) and p.get('state')=='down':
                h=server_pick.host_of(next((s for s in p.get('servers') or [] if isinstance(s,dict) and s.get('current') is True),None))
                if h is not None:dead.add(h)
    # a12-71 (owner 23.11.2026, golden rule; stand -71d P4 WG-1 skipped GL's №2): EVERY server of the lane's channel in the order of GL's own
    # list (№1, №2, №3 ... the file of the tunnel's profiles, `list` of repair_context): the server AFTER the failed one first, wrapping round
    # the end of the list; the latency order of the view (rank) never jumps over an earlier entry. A fresh live server (answered the background
    # check of a round <= VERIFIED_FRESH s ago) is applied without a probe, an unchecked one (alive unknown) is probed by the apply: the
    # liveness only decides whether a probe is needed, never the order. A known-dead one (alive False), a rejected one and a host of a failed
    # channel are skipped.
    # The owner's setting server_order (23.11.2026, 15:42): 'fastest' (default) - the view's own order: live servers first, by latency, then the
    # unchecked ones; 'list' - GL's own list, the server after the failed one, wrapping (stand -71d P4 WG-1: fastest took No.3 before No.2).
    def eligible(s):
        h=server_pick.host_of(s)
        return (s.get('current') is not True and s.get('alive') is not False and s.get('switchable') is not False and s.get('profile') not in skip
                and (host is None or h is None or h!=host) and h not in dead)
    def first_of(items):  # the owner's country first; a Stable lane never leaves it
        same=[s for s in items if home is not None and country(s.get('location'))==home]
        return same[0] if same else (items[0] if items and name!='stable' else None)
    if server_order(settings)=='list':
        order={}
        for x in rep.get('list') or []:
            if isinstance(x,str) and x not in order:order[x]=len(order)
        def at(item):return order.get(item[1].get('profile'),len(order)+item[0])  # a server outside the list keeps the view's order after it
        ranked=sorted(enumerate(servers),key=at)
        here=next((i for i,item in enumerate(ranked) if item[1].get('current') is True),None)
        walk=[item[1] for item in (ranked[here+1:]+ranked[:here] if here is not None else ranked)]
        goal=first_of([s for s in walk if eligible(s)])
    else:
        live=[s for s in servers if eligible(s) and s.get('alive') is True]
        unchecked=[s for s in servers if eligible(s) and s.get('alive') is not True]
        goal=first_of(live) or first_of(unchecked)
    # WireGuard only: an OpenVPN move has no probe session at all (Help, a12-69: one session per host per ~60 s), its light checks stay.
    # a12-72 (stand 71e, lane 676: the product showed ALL 10 WireGuard servers alive 52-66 ms, a direct handshake test gave NO-HANDSHAKE for 5 of 7):
    # the `alive` of a WireGuard CANDIDATE is the answer to a ping (server_pick._measure_raw), never a handshake - only the CURRENT server's alive
    # reads the handshake / tx-rx (server_pick.measure); a fresh `alive` is therefore NOT a proof and never skips the probe. Only a server row that
    # carries a real handshake proof (`proven` True: the view gets it from a probe or a verified change, VERIFIED_FRESH s old at most) is applied
    # without a probe; every other server, alive or not, is probed before the move (the apply's probe: 12 s, no traffic) = 'unchecked'.
    verified=(goal is not None and goal.get('proven') is True and carrying.get('protocol')=='wireguard' and measured is not None
              and 0<=now-measured<=VERIFIED_FRESH)
    origin=cur.get('profile') if cur else carrying.get('current')
    if goal is None or not isinstance(origin,str):
        spare=[s for s in servers if s.get('current') is not True]
        return done(_result('wait','no-spare' if not spare else 'no-server',lid,tunnel_id=tid,code=CODE_NO_LIVE),keep)
    result=_result('server','repair',lid,tunnel_id=tid,**{'from':origin},to=goal.get('profile'),verified=verified,**_quiet(quiet))
    queued={'queued':'server','tunnel_id':tid}
    if ctx.get('apply_pending') is True:return done(_result('wait','apply-pending',lid,**queued),keep)
    retry=_num(ctx.get('lane_retry_after'))
    if retry is not None and now<retry:return done(_result('wait','backoff',lid,**queued),keep)
    if ctx.get('pair_state') in PAIR_BUSY:return done(_result('wait','pair-busy',lid,**queued),keep)
    if ctx.get('vendor_busy') is True:return done(_result('wait','vendor-busy',lid,**queued),keep)
    last=_num(rep.get('last_change'))
    failed=_num(rep.get('rejected_at'))  # a12-71: the dwell protects a move that worked; after a failed one (rejected after it) the next server goes at once
    if last is not None and 0<=now-last<REPAIR_DWELL and not (failed is not None and failed>=last):return done(_result('wait','dwell',lid,**queued),keep)
    if used>=BUDGET:return done(_result('wait','budget',lid,**queued),keep)
    result['execute']=True
    return done(result,keep)


def decide_all(view,settings,ctx,now,memories=None,contexts=None):
    """Every lane of lanes_auto decided (contexts: per lane id the lane journal's part of the context and its vendor_busy),
    then ONE apply at a time: the first executable decision by priority (stable, normal, fast; then the order of
    lanes_auto) keeps execute, every other executable one waits (lane-queued, queued = its action).
    a12-65: with the repair on (repair_on) every other non-standard lane of the view gets decide_repair (its memory under
    'repair:<lane id>'), appended after the chosen lanes in the view's order; a chosen lane whose own rules end in 'blocked'
    or 'country' takes its repair move instead. The one apply at a time covers them too (priority: character, then the
    chosen lanes in lanes_auto order, then the repair lanes by the longest failure).
    -> ({'decisions': [...], 'primary': the executable decision or the first one (an 'off' decision without lanes)},
        {lane id: memory})"""
    ids=chosen(settings);memories=memories if isinstance(memories,dict) else {};contexts=contexts if isinstance(contexts,dict) else {}
    ctx=ctx if isinstance(ctx,dict) else {}
    out=[];keep={};since={}
    for lid in ids:
        local=dict(ctx);local.update(contexts.get(lid) if isinstance(contexts.get(lid),dict) else {})
        decision,memory=decide(view,settings,local,now,memories.get(lid),lid)
        out.append(decision);keep[lid]=memory
    if repair_on(settings):
        for lane in (view.get('lanes') if isinstance(view,dict) and isinstance(view.get('lanes'),list) else []):
            if not isinstance(lane,dict) or lane.get('standard') is True or _int(lane.get('lane_id')) is None:continue
            lid=str(lane['lane_id'])
            local=dict(ctx);local.update(contexts.get(lid) if isinstance(contexts.get(lid),dict) else {})
            decision,memory=decide_repair(view,settings,local,now,memories.get('repair:'+lid),lid)
            keep['repair:'+lid]=memory;since[lid]=memory.get('down_since')
            # a12-72 (stand 71e, lane 676): the carrying member is healthy - the member that does NOT carry the lane is looked at too (its own memory):
            # a dead standby is repaired inside its own tunnel by the same rules, the carrying member and the pair stay as they are. The carrying
            # member always comes first: a lane that fails on the carrying member is repaired there, the standby waits for the next pass.
            if decision['reason']=='healthy':
                standby,smemory=decide_repair(view,settings,local,now,memories.get('repair:'+lid+':standby'),lid,True)
                if smemory.get('down_since') is not None or (smemory.get('down_passes') or 0)>0:keep['repair:'+lid+':standby']=smemory  # kept only while it fails
                if standby['reason'] not in ('healthy','wan','standard','repair-off','no-killswitch','not-found'):
                    decision=standby;since[lid]=smemory.get('down_since')
            if lid in ids:
                at=ids.index(lid);own=out[at]
                if own['reason'] in ('blocked','country') and decision['action']=='server':out[at]=decision
                elif own['reason']=='blocked' and decision['reason'] in CHANNEL_EMPTY:out[at]=decision  # a12-71: the honest reason (no live server in the channel)
                elif (server_order(settings)=='list' and own['action']=='server' and own['reason']=='server'
                        and decision['reason'] not in ('wan','repair-off','standard','no-killswitch','not-found','healthy')):
                    # a12-71 laneorder (owner 23.11.2026 15:42, server_order 'list'): a FAILED server of a lanes_auto lane is replaced like any lane's: the
                    # next server of GL's list after the failed one (decide_repair), not the latency advice of the lane's own rules; the waits of the
                    # repair (measuring round, confirming, dwell, queue) and an empty channel are the honest answer too (Nano laneorder X3)
                    out[at]=decision
                elif own['reason']=='healthy' and decision['action']=='server' and decision.get('signal')==server_pick.DATA_SILENT:
                    out[at]=decision  # a12-70 TUNNEL-DATA-SILENT: the own rules know nothing of it, the lane sends into a black hole (Nano laneorder X4)
                elif own['reason']=='healthy' and decision.get('member')=='standby':
                    out[at]=decision  # a12-72: the own rules look at the carrying member only; the standby member of the lane failed (its repair or its honest wait)
                elif own['action']=='protocol' and (decision['action']=='server' or (decision['action']=='wait' and decision['reason'] not in CHANNEL_EMPTY
                        and decision['reason'] not in ('wan','repair-off','standard','no-killswitch','not-found'))):
                    out[at]=decision  # a12-71 (owner 23.11.2026, golden rule): another protocol only after EVERY server of this channel was tried
            else:out.append(decision)
    order={str(d['lane_id']):i for i,d in enumerate(out)}
    def rank(d):
        lid=str(d['lane_id'])
        return (CHARACTERS[d['character']]['priority'],0 if lid in ids else 1,
                ids.index(lid) if lid in ids else (since.get(lid) if since.get(lid) is not None else 0),order[lid])
    ready=sorted((d for d in out if d['execute'] is True),key=rank)
    for d in ready[1:]:
        queued=dict(_result('wait','lane-queued',d['lane_id'],queued=d['action'],tunnel_id=d['tunnel_id']),budget=d['budget'],time=d['time'],
                    character=d['character'])
        out[out.index(d)]=queued
    # a12-71: a lanes_auto id that is no lane any more (GL renumbered it, the lane was deleted) is named honestly (LANE-AUTO-NOT-FOUND) and
    # never takes the main decision: the primary is the executable one, else the first decision of a lane that exists
    present={str(l.get('lane_id')) for l in (view.get('lanes') if isinstance(view,dict) and isinstance(view.get('lanes'),list) else []) if isinstance(l,dict)}
    stale=[lid for lid in ids if lid not in present]
    for lid in stale:out[ids.index(lid)].update(code=CODE_STALE,stale=True)
    if ready:primary=ready[0]
    else:primary=next((d for d in out if d.get('stale') is not True),out[0] if out else None) or decide(view,settings,ctx,now,None)[0]
    result={'decisions':out,'primary':primary}
    if stale:result['stale']=stale
    # free route level 2 (a12-19): the donor DECISION for the chosen lanes with free_route 2, never applied here
    import lane_free
    borrowed=lane_free.borrow(view,settings,now)
    if borrowed is not None:result['borrow']=borrowed
    return result,keep
