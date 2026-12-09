# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Lane statistics for the statistics page "Многополосный режим" (owner spec "Статистика полос", 12.11.2026).

Python counterpart of lua/lane_stats.lua. Both build the same answer from the same shared cases
(router/tests/lane_stats_cases.json). Pure logic: no I/O, no writes, never raises on junk input.

stats(view, history, now) -> {'schema','time','window','events','events_truncated','summary':[...],'lanes':{<id>:{...}}}
  view     status.lanes (lanes.view): lane_id, purpose, character, mode, rule kind and counts, lamp, ladder
           protocol -> servers (profile_id, current; 'country' when the server display standard publishes it),
           each protocol's state and interface.
  history  the public history (native_history.History.public / lua history_public): 'events' (the retained tail:
           time, sequence, state, codes, source / target / from_profile_id / destination_profile_id, counted_metrics,
           latency = the saved event-time https-rtt-ms reading with its interface, website_response), 'detail_days',
           'event_history_truncated'.

Single source of readings: every number below is a count or a sum of whole seconds of the given events, or one of
the given RTT samples (nearest rank, never interpolated). Nothing is looked up or estimated.
  window    [now - detail_days*86400, now], as History.prune; without a valid detail_days only "not in the future".
  matching  an event belongs to a lane when one of its profile ids (source, target, from/destination profile id,
            the profile of its latency / website reading) is a server of the lane's ladder. When the event carries a
            reading of that profile, the reading's interface must be the lane's tunnel (a server shared by two lanes
            is counted in the lane whose tunnel measured it).
  switches  events whose counted_metrics hold 'committed' (native_history counts every confirmed switch once).
            from = from_profile_id, else the other end of the pair; to = destination_profile_id, else target of a
            COMMITTED event. Reason: country (both ends have a known, different country), protocol (another ladder
            step), server (same step, other server), other (one end outside the lane). The last MAX_SWITCHES listed.
  route     the ladder step after each committed / rolled-back event; before the first one it is unknown.
            reserve_s: whole seconds from such an event to the lane's next event (or now) while that step is >= 2;
            minutes_without_vpn: the same spans of BLOCKED events. An unknown step is never counted.
  latency   the lane's distinct samples (profile, interface, time, generation): count, p50 and p95 (nearest rank,
            whole ms); null without samples.
  failures  codes of the lane's events by family (the part before the first '-'); informational codes skipped.
"""
import math

SCHEMA=1
MAX_SWITCHES=20
DAY=86400
MAX_DAYS=30            # retention_settings.MAX_DAYS: the longest detail window of the history
MAX_LANE_ID=2**31
LIMIT=2**53
REASONS=('server','protocol','country','other')
INFO_CODES=('OPERATOR-MANUAL','OPERATOR-RETURN','PRIMARY-STABLY-RECOVERED','TRIAL-PASSED')
STATES=('up','down','idle','unknown')
ID_CHARS=frozenset('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_:.-')
CODE_CHARS=frozenset('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-')
UPPER=frozenset('ABCDEFGHIJKLMNOPQRSTUVWXYZ')


def _int(value):
    return value if isinstance(value,int) and not isinstance(value,bool) and -LIMIT<value<LIMIT else None


def _num(value):
    return value if isinstance(value,(int,float)) and not isinstance(value,bool) and value==value and abs(value)<1e15 else None


def _whole(value):
    v=_num(value)
    return int(math.floor(v)) if v is not None and v>0 else 0


def _dict(value):return value if isinstance(value,dict) else {}


def _list(value):return value if isinstance(value,list) else []


def _str(value):return value if isinstance(value,str) else None


def _text(value):
    """A profile id / interface / generation: 1..96 ASCII characters of [A-Za-z0-9_:.-]."""
    return value if isinstance(value,str) and 0<len(value)<=96 and all(c in ID_CHARS for c in value) else None


def _code(value):
    return value if isinstance(value,str) and 0<len(value)<=96 and all(c in CODE_CHARS for c in value) else None


def _country(value):
    return value if isinstance(value,str) and len(value)==2 and value[0] in UPPER and value[1] in UPPER else None


def _sample(raw):
    """The saved event-time HTTPS RTT reading (native_history.clean_transition_latency), or None."""
    raw=_dict(raw)
    profile=_text(raw.get('profile'));interface=_text(raw.get('interface'))
    delay=_num(raw.get('rtt_ms'));stamp=_num(raw.get('time'))
    if raw.get('metric')!='https-rtt-ms' or profile is None or interface is None or delay is None or stamp is None:return None
    if not 0<=delay<=600000:return None
    generation=_text(raw.get('generation'))
    return {'profile':profile,'interface':interface,'rtt_ms':delay,'time':stamp,'generation':generation if generation is not None else ''}


def _event(raw,index):
    stamp=_num(raw.get('time'))
    if stamp is None:return None
    state=_code(raw.get('state'))
    codes=[c for c in _list(raw.get('codes')) if _code(c) is not None]
    source=_text(raw.get('source'));target=_text(raw.get('target'))
    origin=_text(raw.get('from_profile_id'));destination=_text(raw.get('destination_profile_id'))
    latency=_sample(raw.get('latency'))
    web=_dict(raw.get('website_response'));web_profile=_text(web.get('profile'));web_interface=_text(web.get('interface'))
    ids=[i for i in (source,target,origin,destination,latency['profile'] if latency else None,web_profile) if i is not None]
    readings={}
    if latency is not None:readings[latency['profile']]=latency['interface']
    if web_profile is not None and web_interface is not None and web_profile not in readings:readings[web_profile]=web_interface
    metrics=[m for m in _list(raw.get('counted_metrics')) if isinstance(m,str)]
    if destination is None:
        destination=target if state=='COMMITTED' else source if state=='ROLLED-BACK' else None
    if origin is None and destination is not None:
        origin=source if destination==target else target if destination==source else None
    return {'index':index,'time':stamp,'sequence':_int(raw.get('sequence')),'state':state,'codes':codes,'ids':ids,
            'readings':readings,'switch':'committed' in metrics,'route':'committed' in metrics or 'rollbacks' in metrics,
            'from':origin,'to':destination,'latency':latency}


def _ladder(lane):
    out=[]
    for p in _list(lane.get('protocols')):
        if not isinstance(p,dict):continue
        position=_int(p.get('position'))
        if position is None or position<1:continue
        servers=[]
        for s in _list(p.get('servers')):
            if isinstance(s,dict) and _text(s.get('profile_id')) is not None:
                servers.append({'profile_id':s['profile_id'],'country':_country(s.get('country')),'current':s.get('current') is True})
        state=p.get('state')
        out.append({'position':position,'protocol':_text(p.get('protocol')),'tunnel_id':_int(p.get('tunnel_id')),
                    'interface':_text(p.get('interface')),'state':state if isinstance(state,str) and state in STATES else 'unknown',
                    'servers':servers})
    return out


def _resolve(ladder,ident,interface):
    """(step, server) of the first ladder step holding the profile; a reading's interface must be that step's tunnel."""
    if ident is None:return None
    for p in ladder:
        if interface is not None and p['interface']!=interface:continue
        for s in p['servers']:
            if s['profile_id']==ident:return p,s
    return None


def _holds(ladder,event):
    return any(_resolve(ladder,i,event['readings'].get(i)) is not None for i in event['ids'])


def _percentile(ordered,share):
    rank=(share*len(ordered)+99)//100
    return _whole(ordered[max(1,rank)-1])


def _card(lane,lane_id,events,now):
    ladder=_ladder(lane)
    mine=[e for e in events if _holds(ladder,e)]
    by_reason={reason:0 for reason in REASONS};switches=[];families={}
    blocked=0;reserve=0;position=None
    for k,e in enumerate(mine):
        if e['route']:
            found=_resolve(ladder,e['to'],e['readings'].get(e['to']))
            position=found[0]['position'] if found else None
        if e['switch']:
            origin=_resolve(ladder,e['from'],e['readings'].get(e['from']))
            target=_resolve(ladder,e['to'],e['readings'].get(e['to']))
            if origin or target:
                reason='other'
                if origin and target:
                    if origin[1]['country'] and target[1]['country'] and origin[1]['country']!=target[1]['country']:reason='country'
                    elif origin[0]['position']!=target[0]['position']:reason='protocol'
                    elif e['from']!=e['to']:reason='server'
                by_reason[reason]+=1
                switches.append({'time':_whole(e['time']),'sequence':e['sequence'],'from':e['from'],'to':e['to'],
                                 'from_position':origin[0]['position'] if origin else None,
                                 'to_position':target[0]['position'] if target else None,
                                 'from_country':origin[1]['country'] if origin else None,
                                 'to_country':target[1]['country'] if target else None,'reason':reason})
        until=mine[k+1]['time'] if k+1<len(mine) else now
        span=_whole(until-e['time'])
        if e['state']=='BLOCKED':blocked+=span
        elif position is not None and position>=2:reserve+=span
        for code in e['codes']:
            if code in INFO_CODES:continue
            family=code.split('-',1)[0]
            if family:families[family]=families.get(family,0)+1
    seen=set();values=[]
    for e in events:
        s=e['latency']
        if s is None or _resolve(ladder,s['profile'],s['interface']) is None:continue
        key=(s['profile'],s['interface'],s['time'],s['generation'])
        if key in seen:continue
        seen.add(key);values.append(s['rtt_ms'])
    values.sort()
    latency={'count':len(values),'p50_ms':_percentile(values,50) if values else None,'p95_ms':_percentile(values,95) if values else None}
    current=None
    for p in ladder:
        if p['state']!='up':continue
        s=next((s for s in p['servers'] if s['current']),None)
        if s is not None:current={'profile_id':s['profile_id'],'position':p['position'],'protocol':p['protocol'],'country':s['country']}
        break
    last=mine[-1] if mine else None
    rule=lane.get('rule')
    rule={'kind':_str(rule.get('kind')),'from_count':_int(rule.get('from_count')),'to_count':_int(rule.get('to_count'))} if isinstance(rule,dict) else None
    free=_int(lane.get('free_route'))
    return {'lane_id':lane_id,'purpose':_str(lane.get('purpose')),'character':_str(lane.get('character')),
            'standard':lane.get('standard') is True,'mode':_str(lane.get('mode')),'rule':rule,
            'free_route':free if free in (0,1,2) else None,'lamp':_str(lane.get('lamp')),
            'ladder':[{'position':p['position'],'protocol':p['protocol'],'tunnel_id':p['tunnel_id'],'state':p['state'],
                       'servers':[dict(s) for s in p['servers']]} for p in ladder],
            'current':current,'events':len(mine),
            'switches':{'count':len(switches),'by_reason':by_reason,'last':switches[-MAX_SWITCHES:]},
            'minutes_without_vpn':blocked//60,'reserve_s':reserve,'latency':latency,'failures':families,
            'last_event':{'time':_whole(last['time']),'sequence':last['sequence'],'state':last['state'],'codes':list(last['codes'])} if last else None}


def stats(view,history,now):
    """The page's multi-lane statistics (module docstring); never raises, never invents a reading."""
    view=_dict(view);history=_dict(history)
    now=_num(now) or 0
    days=_int(history.get('detail_days'))
    if days is not None and not 1<=days<=MAX_DAYS:days=None
    low=now-days*DAY if days is not None else None
    events=[]
    for index,raw in enumerate(_list(history.get('events'))):
        e=_event(raw,index) if isinstance(raw,dict) else None
        if e is not None and (low is None or e['time']>=low) and e['time']<=now:events.append(e)
    events.sort(key=lambda e:(e['time'],-1 if e['sequence'] is None else e['sequence'],e['index']))
    summary=[];cards={}
    for lane in _list(view.get('lanes')):
        if not isinstance(lane,dict):continue
        lane_id=_int(lane.get('lane_id'))
        if lane_id is None or not 0<lane_id<MAX_LANE_ID or str(lane_id) in cards:continue
        card=_card(lane,lane_id,events,now)
        cards[str(lane_id)]=card
        summary.append({'lane_id':lane_id,'purpose':card['purpose'],'character':card['character'],'lamp':card['lamp'],
                        'current':card['current']['profile_id'] if card['current'] else None,
                        'last_event_time':card['last_event']['time'] if card['last_event'] else None,
                        'switches':card['switches']['count'],'minutes_without_vpn':card['minutes_without_vpn']})
    return {'schema':SCHEMA,'time':_whole(now),'window':{'days':days,'from':_whole(low) if low is not None else None,'to':_whole(now)},
            'events':len(events),'events_truncated':history.get('event_history_truncated') is True,
            'summary':summary,'lanes':cards}
