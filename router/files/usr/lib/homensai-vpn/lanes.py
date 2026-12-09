# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Lanes, mode 1 "GL auto-built ladders", step 1 "only watch" (docs/architecture/LANES-GL-2026-11-09.ru.md).

Python counterpart of lua/lanes.lua - the same proposal and the same ladder statistics (shared cases:
router/tests/lanes_cases.json). Pure logic, no I/O and no writes of any kind: both monitors call view() once per pass
with what the pass already has, and publish the result as status.lanes (read-only, the existing status RPC).

Single source of readings:
  * tunnels, their routing rules, servers, providers, addresses and server latency: the server_pick monitor job's block
    (status.server_pick; server_pick.py reads route_policy/ovpnclient/wireguard and the profiles files once a round);
  * channel state now: the monitor's check rows (status.profiles), classified exactly as accounting.track_activity;
  * per server up/down time and failures: accounting activity (status.accounting.activity);
  * time on the reserve and without VPN of the standard lane: reliability.route_history (status.accounting.reliability);
  * switches of the standard lane: native_history weekly counters; server changes and the last event: status.events.

Ladder: lane -> protocol -> server. Tunnels whose rule has the same signature form one lane; WireGuard is protocol 1,
OpenVPN protocol 2 (swappable later); in the lane of today's pair the pair's own order (source, target) is kept. The
lane id is the tunnel_id of protocol 1, never a name. Servers inside a protocol are ordered by server_pick.rank (live
first, then latency, then the GL list order). The standard mode is unchanged: the pair's lane is managed by the pair
(mode 'pair'); every other lane is only shown (mode 'observe'), also with the expert setting `lanes` on: this step never
switches anything (switching False). Step 2 adds advice per lane (advise(): shown, never done). All numbers are whole numbers (Lua and Python give the same text).
"""
import math

import server_pick

PLACE_KEYS=('endpoint_ip','endpoint_more','country','city','place','endpoint_live')

SCHEMA=1
STEP=2
MAX_LANES=8
DOWN_CODES=('VPN-001','VPN-003','DNS-001','VPN-MTU')  # accounting.track_activity: the same down rule
FRESH=90
KIND_ORDER={'all':0,'targets':1,'devices':2,'vlan':3,'mixed':4}
PROTOCOL_ORDER={'wireguard':1,'openvpn':2}
ROUTE_DAY=86400
WEEK_DAYS=7


def _int(value):
    return value if isinstance(value,int) and not isinstance(value,bool) else None


def _num(value):
    return value if isinstance(value,(int,float)) and not isinstance(value,bool) and value==value and abs(value)<1e15 else None


def _whole(value):
    """A finite non-negative number -> its whole part, otherwise 0 (counters and seconds from the stored history)."""
    v=_num(value)
    return int(math.floor(v)) if v is not None and v>0 else 0


def _dict(value):return value if isinstance(value,dict) else {}


def _list(value):return value if isinstance(value,list) else []


def permille(part,total):
    """Whole per mille part/total rounded half up, or None without observed time."""
    return None if total<=0 else (part*1000+total//2)//total


def channel_state(row,now):
    """up / down / idle / unknown of one monitor check row (accounting.track_activity), unknown when older than FRESH."""
    if not isinstance(row,dict):return 'unknown'
    stamp=_num(row.get('time'))
    if stamp is None or not 0<=now-stamp<=FRESH:return 'unknown'
    if not isinstance(row.get('interface'),str) or row['interface']=='':return 'idle'
    code=row.get('code')
    if code is None or code=='' or code is False:return 'up'
    return 'down' if code in DOWN_CODES else 'unknown'


def server_activity(activity,identifier):
    """Whole seconds up/down/unknown and failures/connections of one server over its stored days (sorted, per day)."""
    out={'up_s':0,'down_s':0,'unknown_s':0,'failures':0,'connections':0}
    days=_dict(_dict(_dict(activity).get(identifier)).get('days'))
    for day in sorted(k for k in days if isinstance(k,str)):
        row=_dict(days[day])
        out['up_s']+=_whole(row.get('up'));out['down_s']+=_whole(row.get('down'));out['unknown_s']+=_whole(row.get('unknown'))
        out['failures']+=_whole(row.get('failures'));out['connections']+=_whole(row.get('connections'))
    out['availability_pm']=permille(out['up_s'],out['up_s']+out['down_s'])
    return out


def route_seconds(reliability,now):
    """Whole seconds per route kind of the last 24 h (reliability.route_history) and the number of 'down' episodes."""
    out={'source':0,'target':0,'switching':0,'down':0,'blocked':0,'off':0,'unknown':0}
    episodes=0;seen=False
    for row in _list(_dict(_dict(reliability).get('route_history')).get('segments')):
        if not isinstance(row,dict) or row.get('kind') not in out:continue
        start=_num(row.get('start'));end=_num(row.get('end'))
        if start is None or end is None or end<start or end<now-ROUTE_DAY:continue
        seen=True
        out[row['kind']]+=_whole(end-max(start,now-ROUTE_DAY))
        if row['kind']=='down':episodes+=1
    return out,episodes,seen


def _profile_id(protocol,line):
    parts=server_pick._LINE.fullmatch(line) if isinstance(line,str) else None
    return server_pick.profile_id(protocol,parts.group(2),parts.group(3)) if parts else None


def proposal(picked,settings):
    """The auto-built ladders (a PROPOSAL: the operator confirms in a later step), or None without the server block."""
    if not isinstance(picked,dict) or not isinstance(picked.get('tunnels'),list):return None
    settings=_dict(settings)
    anchors={}
    for role in ('source','target'):
        value=settings.get('plan_'+role+'_tunnel')
        if isinstance(value,str) and value:anchors[value]=role
    groups={};order=[]
    for t in picked['tunnels']:
        if not isinstance(t,dict) or t.get('protocol') not in PROTOCOL_ORDER or _int(t.get('tunnel_id')) is None:continue
        rule=t.get('rule') if isinstance(t.get('rule'),dict) else None
        key=('rule:'+rule['signature']) if rule else ('tunnel:%d'%t['tunnel_id'])
        if key not in groups:groups[key]=[];order.append(key)
        groups[key].append(t)
    lanes=[]
    for group,key in enumerate(order):
        rows=groups[key]
        def role(t):
            iface=t.get('interface')
            return anchors.get(t['protocol']+':'+iface) if isinstance(iface,str) else None
        roles=[role(t) for t in rows]
        standard=any(r is not None for r in roles)
        def sort_key(item):
            index,t=item;r=role(t)
            return (0 if r=='source' else 1 if r=='target' else 2,PROTOCOL_ORDER[t['protocol']],t['tunnel_id'],index)
        rows=[t for _,t in sorted(enumerate(rows),key=sort_key)]
        protocols=[]
        for position,t in enumerate(rows,1):
            servers=[]
            for index,c in enumerate(server_pick.rank([dict(c) for c in _list(t.get('candidates')) if isinstance(c,dict)]),1):
                servers.append({'order':index,'profile':c.get('profile'),'profile_id':_profile_id(t['protocol'],c.get('profile')),
                                'location':c.get('location'),'endpoint':c.get('endpoint'),'latency_ms':c.get('latency_ms'),
                                'alive':c.get('alive'),'current':c.get('profile')==t.get('current')})
                # server display standard (server_place.py): the place fields of the published candidate, as they are
                servers[-1].update({key:c.get(key) for key in PLACE_KEYS})
                if c.get('switchable') is False:servers[-1]['switchable']=False  # a12-65: never a lane repair target
            rule=t.get('rule') if isinstance(t.get('rule'),dict) else None
            protocols.append({'position':position,'protocol':t['protocol'],'tunnel_id':t['tunnel_id'],'interface':t.get('interface'),
                              'role':role(t),'current':t.get('current'),'provider':t.get('provider'),
                              'rule_enabled':rule['enabled'] if rule else None,'killswitch':rule['killswitch'] if rule else None,
                              'servers':servers})
        first=rows[0];rule=first.get('rule') if isinstance(first.get('rule'),dict) else None
        lanes.append({'group':group,'lane_id':first['tunnel_id'],'standard':standard,'mode':'pair' if standard else 'observe',
                      'rule':dict({'kind':rule['kind'],'from_count':rule['from_count'],'to_count':rule['to_count'],'signature':rule['signature']},
                                  **{k:rule[k] for k in ('list','slot','targets','from_key') if k in rule}) if rule else None,
                      'purpose':None,'character':'normal','swappable':len({p['protocol'] for p in protocols})>=2,
                      'protocols':protocols})
    if not any(lane['standard'] for lane in lanes):
        # no pair chosen yet: the first all-traffic lane is the standard one (today's pair once chosen)
        for lane in lanes:
            if lane['rule'] and lane['rule']['kind']=='all':
                lane['standard']=True;lane['mode']='pair';break
    lanes.sort(key=lambda lane:(0 if lane['standard'] else 1,KIND_ORDER.get((lane['rule'] or {}).get('kind'),9),lane['lane_id'],lane['group']))
    for lane in lanes:del lane['group']
    return lanes[:MAX_LANES]


ADVICE_KEYS=('level','reason','position','protocol','tunnel_id','from','to','to_location','from_ms','to_ms',
             'to_position','to_protocol','to_tunnel_id','dead')


def _item(level,reason,**fields):
    out={key:None for key in ADVICE_KEYS}
    out.update(fields,level=level,reason=reason)
    return out


def advise(lane):
    """Step 2 "only advise": what would help this lane, computed and shown, never done (no action, no write).

    server   per protocol, the server_pick rule itself (server_pick.decide on the ranked servers): the best answering
             server when the current one does not answer / was not measured / is not in the list, otherwise only a
             server >= 20 % faster. Reasons: current-dead, current-unmeasured, no-current, faster;
    protocol protocol 1 is failing now, none of its servers answers and another protocol works (or answers): protocol-
             blocked when >= 2 of its servers did not answer (typical of a provider blocking the protocol), otherwise
             protocol-failing;
    lane     every protocol failing and no server answering: all-down - most likely the internet (WAN-001): change
             nothing, wait."""
    out=[]
    protocols=lane['protocols']
    for p in protocols:
        target=server_pick.decide(p['servers'])
        if target is None:continue
        current=next((s for s in p['servers'] if s['current']),None)
        reason=('no-current' if current is None else 'current-dead' if current.get('alive') is False else
                'current-unmeasured' if current.get('alive') is not True else 'faster')
        out.append(_item('server',reason,position=p['position'],protocol=p['protocol'],tunnel_id=p['tunnel_id'],
                         **{'from':current['profile'] if current else None},to=target['profile'],to_location=target.get('location'),
                         from_ms=current.get('latency_ms') if current else None,to_ms=target.get('latency_ms')))
    def answering(p):return any(s.get('alive') is True for s in p['servers'])
    if len(protocols)>=2:
        first=protocols[0]
        others=[p for p in protocols[1:] if p['state']=='up' or answering(p)]
        if first['state']=='down' and others and not answering(first):
            dead=sum(1 for s in first['servers'] if s.get('alive') is False);to=others[0]
            out.append(_item('protocol','protocol-blocked' if dead>=2 else 'protocol-failing',position=first['position'],
                             protocol=first['protocol'],tunnel_id=first['tunnel_id'],to_position=to['position'],
                             to_protocol=to['protocol'],to_tunnel_id=to['tunnel_id'],dead=dead))
    if protocols and all(p['state']=='down' for p in protocols) and not any(answering(p) for p in protocols):
        out.append(_item('lane','all-down'))
    return out


CHECK_LIMIT=4  # lane interfaces checked per pass
_IFACE_CHARS=frozenset('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-')


def failed_lane_interfaces(lane_checks):
    """a12-65 (A-DESIGN §4.1, marathon 19-21.11: a lane's own check failed, yet no server round started - its failure never
    reached server_pick): the interfaces of the lane check rows (status.lane_checks) whose code is a down code (DOWN_CODES),
    sorted and unique; CHECK-LIMIT, an empty code or any other code is not a failure (lua/lanes.lua: the twin)."""
    out=set()
    for row in _list(lane_checks):
        if isinstance(row,dict) and isinstance(row.get('interface'),str) and row['interface'] and row.get('code') in DOWN_CODES:out.add(row['interface'])
    return sorted(out)


def check_targets(picked,settings,rows):
    """a12-57 (W2, MT3000 18.11.2026: a lane on wgclient2/ovpnclient2 had no check row, so its state stayed 'unknown' and the
    dispatcher said 'healthy' while the lane was dead): the interfaces of the enabled lane protocols that no monitor row
    covers (the pair has its rows), for the monitor's own cheap check - the same probe as the pair rows. Only with option
    lanes on; otherwise nothing (lua/lanes.lua check_targets is the twin)."""
    if _dict(settings).get('lanes') is not True or not isinstance(picked,dict):return []
    have={r['interface'] for r in _list(rows) if isinstance(r,dict) and isinstance(r.get('interface'),str)}
    out=[]
    for t in _list(picked.get('tunnels')):
        if not isinstance(t,dict) or t.get('protocol') not in PROTOCOL_ORDER:continue
        iface=t.get('interface');rule=t.get('rule')
        if not isinstance(iface,str) or not 1<=len(iface)<=15 or not set(iface)<=_IFACE_CHARS or iface in have or iface in out:continue
        if isinstance(rule,dict) and rule.get('enabled') is False:continue
        out.append(iface)
    return out[:CHECK_LIMIT]


def check_row(interface,result):
    """The published lane check row: only what channel_state reads (and the numbers for the page); no route or exit data."""
    result=_dict(result)
    row={'interface':interface,'time':result.get('time'),'code':result.get('code')}
    if result.get('rtt_ms') is not None:row['rtt_ms']=result['rtt_ms']
    return row


def view(picked,settings,status,now):
    """status.lanes: the proposal with each step's state and the ladder statistics, or None (no server block yet)."""
    lanes=proposal(picked,settings)
    if lanes is None:return None
    status=_dict(status);settings=_dict(settings)
    now=_num(now) or 0
    rows={}
    for row in _list(status.get('profiles')):
        if isinstance(row,dict) and isinstance(row.get('interface'),str) and row['interface'] not in rows:rows[row['interface']]=row
    # a12-57 (W2): the own check rows of the lane protocols that have no pair row (status.lane_checks, only with option lanes)
    for row in _list(status.get('lane_checks')):
        if isinstance(row,dict) and isinstance(row.get('interface'),str) and row['interface'] not in rows:rows[row['interface']]=row
    accounting=_dict(status.get('accounting'));activity=_dict(accounting.get('activity'))
    seconds,down_episodes,routed=route_seconds(accounting.get('reliability'),now)
    history=_dict(status.get('native_history'));weekly=history.get('weekly') if isinstance(history.get('weekly'),dict) else None
    events=[e for e in _list(status.get('events')) if isinstance(e,dict) and _num(e.get('time')) is not None and isinstance(e.get('code'),str)]
    picks={}
    for e in events:
        if e['code']==server_pick.PICKED and _int(e.get('tunnel_id')) is not None:picks[e['tunnel_id']]=picks.get(e['tunnel_id'],0)+1
    internet=sum(1 for e in events if e['code'].startswith('WAN-'))
    for lane in lanes:
        ids=set();tunnels=set();states=[]
        for p in lane['protocols']:
            tunnels.add(p['tunnel_id'])
            totals={'up_s':0,'down_s':0,'unknown_s':0,'failures':0}
            for s in p['servers']:
                if s['profile_id']:ids.add(s['profile_id'])
                s['stats']=server_activity(activity,s['profile_id']) if s['profile_id'] else None
                for k in totals:totals[k]+=(s['stats'] or {}).get(k,0)
            p['state']=channel_state(rows.get(p['interface']),now) if isinstance(p['interface'],str) else 'unknown'
            if p['rule_enabled'] is False:p['state']='idle'
            states.append(p['state'])
            p['stats']=dict(totals,availability_pm=permille(totals['up_s'],totals['up_s']+totals['down_s']),server_changes=picks.get(p['tunnel_id'],0))
        lane['lamp']=('n' if not states or all(s in ('idle','unknown') for s in states) else
                      'g' if states[0]=='up' else 'y' if 'up' in states else 'r' if all(s in ('down','idle') for s in states) else 'y')
        up=sum(p['stats']['up_s'] for p in lane['protocols']);down=sum(p['stats']['down_s'] for p in lane['protocols'])
        stats={'availability_pm':permille(up,up+down),
               'server_changes':sum(p['stats']['server_changes'] for p in lane['protocols']),
               'errors':{'server':sum(p['stats']['failures'] for p in lane['protocols']),'protocol':None,'lane':None},
               'switches':None,'minutes_without_vpn':None,'minutes_on_reserve':None}
        if lane['standard']:
            if weekly is not None:
                stats['switches']={'server':_whole(weekly.get('server_switches'))+_whole(weekly.get('channel_switches')),
                                   'protocol':_whole(weekly.get('protocol_switches')),'days':WEEK_DAYS}
                stats['errors']['protocol']=stats['switches']['protocol']
            if routed:
                stats['minutes_without_vpn']=(seconds['down']+seconds['blocked'])//60
                stats['minutes_on_reserve']=seconds['target']//60
                stats['errors']['lane']=down_episodes
        lane['stats']=stats
        last=None
        for e in events:
            if (isinstance(e.get('profile'),str) and e['profile'] in ids) or (_int(e.get('tunnel_id')) is not None and e['tunnel_id'] in tunnels):
                if last is None or _whole(e['time'])>=last['time']:last={'time':_whole(e['time']),'code':e['code']}
        lane['last_event']=last
        lane['advice']=advise(lane)
    return {'schema':SCHEMA,'step':STEP,'time':_whole(now),'enabled':settings.get('lanes') is True,'switching':False,
            'observed':sum(1 for lane in lanes if not lane['standard']),'internet_events':internet,
            'advice':sum(len(lane['advice']) for lane in lanes),
            'windows':{'activity_days':_whole(settings.get('history_days')) or None,'route_hours':24,'switch_days':WEEK_DAYS},
            'lanes':lanes}
