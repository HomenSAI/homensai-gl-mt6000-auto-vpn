#!/usr/bin/env python3
"""Exhaustive check of the lanes dispatcher (lanes step 3) against the invariants of LANES-ARCHITECTURE section 7.

Not an abstraction: every state is built as real input (a server_pick block and a status), passed through the real
lanes.view() and lane_dispatch.decide() of the product, and the decision is checked. Lanes 1-3 extra lanes beside the
pair lane, simultaneous failures of k lanes, every protocol state, server answers, kill switch, WAN, the pair supervisor
and the GL switch busy, the shared budget. With --write-cases a deterministic subset (every STRIDE-th state plus the
first state of every reason) becomes router/tests/lane_dispatch_cases.json for the Lua twin.

Invariants (a violation prints the state and exits 1):
  I1 mass failure: every lane down and no server answering, or a fresh WAN event -> no apply;
  I2 one apply at a time: an apply never while the pair supervisor or the GL switch is applying;
  I3 no leak: a lane with a protocol without the GL kill switch is never managed;
  I4 rules: execute is true exactly for a guarded apply (step 3b part 2: the supervisor executes it inside its lock); a
     server move names a server of the carrying tunnel's own list; protocol jump and return carry needs_rule_order
     (only the order / enable flag of the lane's two rules, never their filter: lane_apply, lanes_apply_check.py);
  I5 lane budget (a12-58, W4): an apply only while the lane applies of the lane journal leave room; the pair's own transitions
     (native_history) never fill it - a lane is never starved by the pair (wait 'budget' only with lane applies at the limit);
  I6 server first: no protocol jump while the carrying protocol has a better answering server;
  I7 the pair's lane is never managed by the dispatcher; option lanes off -> 'off' (the pair is unchanged);
  I8 the lane journal's carrying protocol (after a verified jump: protocol 2) is respected: no second jump from it;
  I9 back-off: no apply before the journal's retry_after (a lane that could not be checked is not retried in a loop).

Step 4 (all lanes, characters; run_all): 1-3 extra lanes, every non-empty set of them chosen in option lanes_auto, every
character combination, the shapes of the chosen lanes, the countries of the servers, the dispatcher memory of a failure
seen once or twice, through the real decide_all():
  I10 one apply at a time across lanes: at most one decision executes;
  I11 priority: the executing lane has the best character priority (stable, normal, fast) of every wanted apply;
  I12 stable keeps the exit country: a server move goes to a server of the same (known) country, a protocol jump only
      when the other protocol's current server is in the same country; a stable failure is confirmed on 2 passes;
  I13 hysteresis per character: a return only after 900 / 300 / 120 s of protocol 1 up (stable / normal / fast);
  I14 only a fast lane leaves a working server (for a faster one); the other characters never act on a healthy lane;
  and every decision still holds I1-I9 (check()).
"""
import argparse
import itertools
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'router/files/usr/lib/homensai-vpn'))
import lane_dispatch as D  # noqa: E402
import lanes as L  # noqa: E402
import server_pick as S  # noqa: E402

NOW=500000
APPLY=('server','protocol','return')
ALL={'enabled':'1','killswitch':'1'}
STRIDE=503


def rule(index,killswitch=True):
    section=dict(ALL,to_type='domain',to=['lane%d.example'%index]) if index else dict(ALL)
    if not killswitch:section['killswitch']='0'
    return S.rule_of(section)


COUNTRIES={'same':('Germany, Berlin','Germany, Frankfurt'),'diff':('Germany, Berlin','France, Paris'),'unknown':(None,None)}


def candidates(base,pattern,loc='unknown'):
    """'better': the current server is dead, another answers; 'dead2': two servers do not answer; 'unknown': not measured;
    'fine': the current server answers best."""
    first,second='%d_1'%base,'%d_2'%base
    rows={'better':[(first,None,False),(second,30,True)],'dead2':[(first,None,False),(second,None,False)],
          'unknown':[(first,None,None),(second,None,None)],'fine':[(first,20,True),(second,40,True)]}[pattern]
    a,b=COUNTRIES[loc]
    return [{'profile':p,'location':l,'latency_ms':ms,'alive':alive,'endpoint':None} for (p,ms,alive),l in zip(rows,(a,b))],first


def tunnel(tid,protocol,iface,pattern,rule_,loc='unknown'):
    cands,current=candidates(tid,pattern,loc)
    return {'tunnel_id':tid,'protocol':protocol,'interface':iface,'current':current,'best':None,'ordered':False,'code':None,
            'last_change':None,'candidates':cands,'rule':rule_,'provider':None}


def row(iface,state):
    if state=='idle':return {'interface':'','code':None,'time':NOW-5}
    return {'interface':iface,'code':None if state=='up' else 'VPN-001','time':NOW-5}


MEMORIES=(None,{'lane_id':6010,'carrying':2,'p1_up_since':NOW-400})  # fresh, and protocol 2 carrying for 400 s
LANE_SHAPES=[  # (p1 state, p1 servers, p2 state or None, p2 servers)
    (s1,c1,s2,c2) for s1 in ('up','down','idle') for c1 in ('better','dead2','unknown','fine')
    for s2,c2 in ((None,None),('up','fine'),('down','dead2'),('down','better'))]


def build(n_extra,chosen_shape,others_down,killswitch,pair_down,globals_):
    tunnels=[tunnel(5841,'wireguard','wgclient1','fine',rule(0)),tunnel(4192,'openvpn','ovpnclient2','fine',rule(0))]
    rows=[row('wgclient1','down' if pair_down else 'up'),row('ovpnclient2','down' if pair_down else 'up')]
    for index in range(1,n_extra+1):
        shape=chosen_shape if index==1 else (('down','dead2','down','dead2') if others_down else ('up','fine',None,None))
        s1,c1,s2,c2=shape
        r=rule(index,killswitch or index!=1)
        tid=6000+index*10;wg='wgclient%d'%(index+1);ov='ovpnclient%d'%(index+2)
        tunnels.append(tunnel(tid,'wireguard',wg,c1,r));rows.append(row(wg,s1))
        if s2:tunnels.append(tunnel(tid+1,'openvpn',ov,c2,r));rows.append(row(ov,s2))
    pair_state,vendor,used,wan=globals_
    status={'profiles':rows,'events':[{'time':NOW-30,'code':'WAN-DOWN'}] if wan else [],
            'native_history':{'events':[{'time':NOW-60}]*used},'native_failover':{'state':pair_state}}
    settings={'plan_source_tunnel':'wireguard:wgclient1','plan_target_tunnel':'openvpn:ovpnclient2','lanes':True,'lanes_auto':'6010'}
    picked={'time':NOW-60,'enabled':True,'tunnels':tunnels}
    return picked,settings,status,vendor


def check(view,settings,ctx,decision):
    lanes=view['lanes'];lane=next((l for l in lanes if str(l['lane_id'])==settings.get('lanes_auto')),None)
    act=decision['action']
    def bad(name):return name
    if decision['execute'] is not (act in APPLY and settings.get('lanes') is True):return bad('I4 execute')
    if settings.get('lanes') is not True:return None if decision['reason']=='off' else bad('I7 off')
    if lane is None:return None if act=='none' else bad('I7 not found')
    if lane['standard'] and act!='none':return bad('I7 pair lane managed')
    if any(p['killswitch'] is not True for p in lane['protocols']) and act!='none':return bad('I3 no kill switch')
    answering=any(s.get('alive') is True for l in lanes for p in l['protocols'] for s in p['servers'])
    mass=(all(l['lamp']=='r' for l in lanes) and not answering) or (ctx['wan_event'] is not None and NOW-ctx['wan_event']<=D.WAN_FRESH)
    if mass and act in APPLY:return bad('I1 mass failure')
    if act in APPLY and (ctx['pair_state'] in D.PAIR_BUSY or ctx['vendor_busy'] or ctx.get('apply_pending')):return bad('I2 one apply')
    if act in APPLY and D.budget_used(ctx.get('lane_times',[]),NOW)>=D.BUDGET:return bad('I5 budget')
    if decision['reason']=='budget' and D.budget_used(ctx.get('lane_times',[]),NOW)<D.BUDGET:return bad('I5 budget from the pair')
    if ctx.get('lane_carrying')==2 and act=='protocol':return bad('I8 second jump')
    if act in APPLY and ctx.get('lane_retry_after') is not None and NOW<ctx['lane_retry_after']:return bad('I9 back-off')
    if act=='server':
        tunnel_=next(p for p in lane['protocols'] if p['tunnel_id']==decision['tunnel_id'])
        if decision['to'] not in [s['profile'] for s in tunnel_['servers']]:return bad('I4 foreign server')
    if act in ('protocol','return') and decision['needs_rule_order'] is not True:return bad('I4 rule order')
    if act=='protocol' and any(a['level']=='server' and a['tunnel_id']==decision['tunnel_id'] for a in lane['advice']):return bad('I6 server first')
    return None


def states():
    for n_extra in (1,2,3):
        for shape in LANE_SHAPES:
            for others_down in ((False,True) if n_extra>1 else (False,)):
                for killswitch,pair_down in itertools.product((True,False),(False,True)):
                    for globals_ in itertools.product(('OBSERVING','APPLYING'),(False,True),(0,3),(False,True)):
                        for memory in MEMORIES:yield (n_extra,shape,others_down,killswitch,pair_down,globals_),memory


def run(write=None):
    count=0;reasons={};cases=[];violations=[]
    for index,(state,before) in enumerate(states()):
        picked,settings,status,vendor=build(*state)
        view=L.view(picked,settings,status,NOW)
        ctx=D.context(status,vendor)
        if index%3==1:ctx['apply_pending']=True  # an open lane apply record (step 3b) on every third state
        if index%5==2:ctx['lane_times']=[NOW-100]*3  # the lane journal's applies fill the lane budget
        if index%7==3:ctx['lane_carrying']=2  # the lane journal: protocol 2 carries after a verified jump
        if index%11==4:ctx['lane_retry_after']=NOW+100  # the lane journal: back-off after an unknown lane profile
        decision,memory=D.decide(view,settings,ctx,NOW,before)
        problem=check(view,settings,ctx,decision)
        if problem:violations.append((problem,state,decision))
        count+=1
        first=decision['reason'] not in reasons
        reasons[decision['reason']]=reasons.get(decision['reason'],0)+1
        if write is not None and (first or index%STRIDE==0):
            cases.append({'name':'state %d %s'%(index,decision['reason']),'view':view,'settings':settings,'ctx':ctx,'now':NOW,
                          'memory':before,'expect':decision,'expect_memory':memory})
    # the pair's lane, option off and the return hysteresis (memory) by hand
    picked,settings,status,vendor=build(1,('up','fine','up','fine'),False,True,False,('OBSERVING',False,0,False))
    view=L.view(picked,settings,status,NOW);ctx=D.context(status,vendor)
    extra=[('option lanes off',dict(settings,lanes=False),None),('the pair lane chosen',dict(settings,lanes_auto='5841'),None),
           ('unknown lane',dict(settings,lanes_auto='9'),None)]
    for name,s,mem in extra:
        decision,memory=D.decide(view,s,ctx,NOW,mem)
        if check(view,s,ctx,decision):violations.append((name,s,decision))
        cases.append({'name':name,'view':view,'settings':s,'ctx':ctx,'now':NOW,'memory':mem,'expect':decision,'expect_memory':memory})
    # a12-58 (W4): the pair switched 5 times in the window -> the lane still acts; 3 lane applies in the window -> budget
    for name,used,lane_times in (('W4 the pair switched 5 times in the window: the lane still acts',5,None),
                                 ('W4 the lane applied 3 times in the window: budget',0,[NOW-100,NOW-200,NOW-300]),
                                 ('W4 the lane applied 2 times and the pair 5 times: the lane acts',5,[NOW-100,NOW-200]),
                                 ('W4 the lane applied 3 times, the oldest 900 s ago: the lane acts',0,[NOW-900,NOW-200,NOW-300])):
        picked,settings,status,vendor=build(1,('down','better','up','fine'),False,True,False,('OBSERVING',False,used,False))
        view=L.view(picked,settings,status,NOW);ctx=D.context(status,vendor)
        if lane_times is not None:ctx['lane_times']=lane_times
        decision,memory=D.decide(view,settings,ctx,NOW,None)
        if check(view,settings,ctx,decision):violations.append((name,settings,decision))
        cases.append({'name':name,'view':view,'settings':settings,'ctx':ctx,'now':NOW,'memory':None,'expect':decision,'expect_memory':memory})
    picked,settings,status,vendor=build(1,('up','fine','up','fine'),False,True,False,('OBSERVING',False,0,False))
    view=L.view(picked,settings,status,NOW)  # protocol 2 carries (memory) while protocol 1 is back up
    for name,mem,now in (('return: protocol 1 up 299 s - wait',{'lane_id':6010,'carrying':2,'p1_up_since':NOW-299},NOW),
                         ('return: protocol 1 up 300 s - back',{'lane_id':6010,'carrying':2,'p1_up_since':NOW-300},NOW),
                         ('protocol 2 carries, protocol 1 just came back: wait',{'lane_id':6010,'carrying':2,'p1_up_since':None},NOW)):
        cases.append({'name':name,'view':view,'settings':settings,'ctx':ctx,'now':now,'memory':mem,
                      'expect':D.decide(view,settings,ctx,now,mem)[0],'expect_memory':D.decide(view,settings,ctx,now,mem)[1]})
    if write is not None:
        Path(write).write_text(json.dumps({'note':'Generated by tools/formal/lanes_check.py --write-cases (real lanes.view + '
            'lane_dispatch.decide); shared by tests/test_lane_dispatch.py and tests/lua/test_lane_dispatch.lua.','cases':cases},
            ensure_ascii=True,indent=1,sort_keys=True)+'\n',encoding='utf-8',newline='\n')
    return count,reasons,violations,len(cases)


ALL_SHAPES=(('down','better','up','fine'),('down','dead2','up','fine'),('down','dead2','down','dead2'),('up','fine','up','fine'),
            ('up','faster','up','fine'),('down','better',None,None))
CHARS=('stable','normal','fast')
PRIORITY={'stable':0,'normal':1,'fast':2}  # the owner's order (stated here, not read from the code under test)
RETURN={'stable':900,'normal':300,'fast':120}


def build_all(n_extra,shapes,locs,globals_):
    """n_extra lanes; lane i has shapes[i] (p1 state, p1 servers, p2 state, p2 servers) and locs[i] (server countries)."""
    tunnels=[tunnel(5841,'wireguard','wgclient1','fine',rule(0)),tunnel(4192,'openvpn','ovpnclient2','fine',rule(0))]
    rows=[row('wgclient1','up'),row('ovpnclient2','up')]
    for index in range(1,n_extra+1):
        s1,c1,s2,c2=shapes[index-1];loc=locs[index-1]
        tid=6000+index*10;wg='wgclient%d'%(index+1);ov='ovpnclient%d'%(index+2);r=rule(index)
        if c1=='faster':
            t=tunnel(tid,'wireguard',wg,'fine',r,loc);t['candidates'][1]['latency_ms']=5  # the second server >= 20 % faster
        else:t=tunnel(tid,'wireguard',wg,c1,r,loc)
        tunnels.append(t);rows.append(row(wg,s1))
        if s2:
            t2=tunnel(tid+1,'openvpn',ov,c2,r,'same' if loc=='same' else 'diff' if loc=='diff' else 'unknown')
            if loc=='diff':  # protocol 2's current server in another country than protocol 1's
                t2['candidates'][0]['location']='France, Lyon'
            tunnels.append(t2);rows.append(row(ov,s2))
    pair_state,vendor,used,wan=globals_
    status={'profiles':rows,'events':[{'time':NOW-30,'code':'WAN-DOWN'}] if wan else [],
            'native_history':{'events':[{'time':NOW-60}]*used},'native_failover':{'state':pair_state}}
    picked={'time':NOW-60,'enabled':True,'tunnels':tunnels}
    return picked,status,vendor


def check_all(view,settings,ctx,dispatch,memories_in):
    ids=D.chosen(settings);out=dispatch['decisions']
    execs=[d for d in out if d['execute'] is True]
    if len(execs)>1:return 'I10 two applies'
    wanted=[d for d in out if d['execute'] is True or d['reason']=='lane-queued']
    if execs and any(PRIORITY[d['character']]<PRIORITY[execs[0]['character']] for d in wanted):return 'I11 priority'
    lanes={str(l['lane_id']):l for l in view['lanes']}
    for d in out:
        problem=check(view,dict(settings,lanes_auto=str(d['lane_id'])) if d['lane_id'] is not None else settings,ctx,
                      dict(d,execute=d['execute'] if d['reason']!='lane-queued' else False))
        if problem and not problem.startswith('I4'):return problem
        lane=lanes.get(str(d['lane_id']))
        if lane is None:continue
        ch=d['character'];rules=D.CHARACTERS[ch]
        carrying=next((p for p in lane['protocols'] if p['tunnel_id']==d.get('tunnel_id')),None)
        cur=lambda p:next((x for x in p['servers'] if x['current']),None) if p else None
        if d['action']=='server' and ch=='stable':
            a=cur(carrying);b=next((x for x in carrying['servers'] if x['profile']==d['to']),None)
            if a is None or b is None or D.country(a['location']) is None or D.country(a['location'])!=D.country(b['location']):return 'I12 country (server)'
        if d['action']=='protocol' and ch=='stable':
            to=next((p for p in lane['protocols'] if p['tunnel_id']==d['to_tunnel_id']),None)
            if D.country((cur(carrying) or {}).get('location')) is None or D.country((cur(carrying) or {}).get('location'))!=D.country((cur(to) or {}).get('location')):
                return 'I12 country (protocol)'
        mem=(memories_in or {}).get(str(d['lane_id'])) or {}
        if d['action'] in APPLY and d['action']!='return' and ch=='stable' and (mem.get('lane_id')!=d['lane_id'] or (mem.get('down_passes') or 0)<1):
            return 'I12 stable not confirmed'
        if d['action']=='return':
            since=mem.get('p1_up_since') if mem.get('lane_id')==d['lane_id'] else None
            if since is None or NOW-since<RETURN[ch]:return 'I13 hysteresis'
        if d['action']=='server' and carrying is not None and carrying['state']!='down' and not (ch=='fast' and d['reason']=='faster'):return 'I14 healthy lane moved'
    return None


def run_all(write=None):
    count=0;violations=[];reasons={};cases=[]
    for n_extra in (1,2,3):
        for mask in range(1,2**n_extra):
            chosen=[str(6000+10*i) for i in range(1,n_extra+1) if mask>>(i-1)&1]
            for chars in itertools.product(CHARS,repeat=len(chosen)):
                for shapes in itertools.product(ALL_SHAPES,repeat=n_extra) if n_extra<3 else ((x,x,y) for x in ALL_SHAPES for y in ALL_SHAPES[:2]):
                    for locs in (('same',)*n_extra,('diff',)*n_extra,('unknown',)*n_extra):
                        for globals_ in (('OBSERVING',False,0,False),('OBSERVING',False,3,False),('OBSERVING',False,'lane3',False)):  # 3: pair transitions only; lane3: 3 lane applies
                            picked,status,vendor=build_all(n_extra,shapes,locs,globals_[:2]+(0 if globals_[2]=='lane3' else globals_[2],)+globals_[3:])
                            settings={'plan_source_tunnel':'wireguard:wgclient1','plan_target_tunnel':'openvpn:ovpnclient2','lanes':True,
                                      'lanes_auto':' '.join(chosen),'lanes_character':' '.join('%s:%s'%(c,h) for c,h in zip(chosen,chars))}
                            view=L.view(picked,settings,status,NOW);ctx=D.context(status,vendor)
                            if globals_[2]=='lane3':ctx['lane_times']=[NOW-100]*3
                            for memo in ('fresh','seen',1000,200,100):  # protocol 2 carrying with protocol 1 up for 1000 / 200 / 100 s
                                if memo=='fresh':memories=None
                                elif memo=='seen':memories={c:{'lane_id':int(c),'carrying':1,'p1_up_since':None,'down_passes':1} for c in chosen}
                                else:memories={c:{'lane_id':int(c),'carrying':2,'p1_up_since':NOW-memo,'down_passes':1} for c in chosen}
                                dispatch,_=D.decide_all(view,settings,ctx,NOW,memories)
                                problem=check_all(view,settings,ctx,dispatch,memories)
                                if problem:violations.append((problem,n_extra,chosen,chars,shapes,locs,memo,dispatch['decisions']))
                                count+=1
                                for d in dispatch['decisions']:
                                    key=d['character']+'/'+d['reason'];first=key not in reasons;reasons[key]=reasons.get(key,0)+1
                                    if write is not None and (first or count%2999==0):
                                        cases.append({'name':'all %d %s'%(count,key),'view':view,'settings':settings,'ctx':ctx,'now':NOW,
                                                      'memories':memories,'expect':dispatch})
    return count,reasons,violations,cases


# ---- a12-65: the dead-server repair of the lanes not chosen in lanes_auto (lane_dispatch.decide_repair) ------------------
# Every state is real input through lanes.view() and decide_all() (repair on, lanes_auto empty or one other lane):
#   R1 never a pair lane, never an all-traffic lane, never a lane without the kill switch (always 'none');
#   R2 option lane_server_repair off: no repair decision at all;
#   R3 an executed repair only for a carrying protocol down on 2 passes in a row and >= 20 s, measured after the failure
#      began, without a mass failure, with every guard open (pair, firmware, open record, budget, dwell; a12-71: the hourly limit and the exhaustion are NOT guards of a repair);
#   R4 the target: a server of the carrying tunnel's own list, answering, not the current one, not rejected, switchable,
#      on another host; a Stable lane keeps the country;
#   R5 one apply at a time across every lane;
#   R6 teeth: with everything open and a valid target the repair IS executed (no silent wait).
R_SERVERS={  # (profile suffix, alive, host, country, switchable)
    'dead-other':[('1',False,'10.0.0.1','Ukraine, Kyiv',True),('2',True,'10.0.0.2','Ukraine, Lviv',True),('3',True,'10.0.0.3','Romania, Bucharest',True)],
    'samehost':[('1',False,'10.0.0.1','Ukraine, Kyiv',True),('2',True,'10.0.0.1','Ukraine, Kyiv',True),('3',True,'10.0.0.3','Ukraine, Odesa',True)],
    'abroad':[('1',False,'10.0.0.1','Ukraine, Kyiv',True),('2',True,'10.0.0.3','Romania, Bucharest',True)],
    'noswitch':[('1',False,'10.0.0.1','Ukraine, Kyiv',True),('2',True,'10.0.0.2','Ukraine, Lviv',False)],
    'single':[('1',False,'10.0.0.1','Ukraine, Kyiv',True)],
    'unchecked':[('1',False,'10.0.0.1','Ukraine, Kyiv',True),('2',None,'10.0.0.2','Ukraine, Lviv',True)],  # a12-71: alive unknown = probed by the apply
    'dead-first':[('1',False,'10.0.0.1','Ukraine, Kyiv',True),('2',False,'10.0.0.2','Ukraine, Lviv',True),('3',True,'10.0.0.3','Ukraine, Odesa',True)],
    'alldead':[('1',False,'10.0.0.1','Ukraine, Kyiv',True),('2',False,'10.0.0.2','Ukraine, Lviv',True)]}


def r_tunnel(tid,protocol,iface,shape,rule_):
    cands=[{'profile':'%d_%s'%(tid,p),'location':loc,'latency_ms':20+int(p) if alive else None,'alive':alive,'endpoint':host,'endpoint_ip':host,
            **({} if ok else {'switchable':False})} for p,alive,host,loc,ok in R_SERVERS[shape]]
    return {'tunnel_id':tid,'protocol':protocol,'interface':iface,'current':'%d_1'%tid,'best':None,'ordered':False,'code':None,
            'last_change':None,'candidates':cands,'rule':rule_,'provider':None}


def r_build(n_extra,shape,state,killswitch,kind_all,pair_down,wan):
    tunnels=[tunnel(5841,'wireguard','wgclient1','fine',rule(0)),tunnel(4192,'openvpn','ovpnclient2','fine',rule(0))]
    rows=[row('wgclient1','down' if pair_down else 'up'),row('ovpnclient2','down' if pair_down else 'up')]
    for index in range(1,n_extra+1):
        tid=6000+index*10;wg='wgclient%d'%(index+1)
        r=rule(index,killswitch or index!=1) if not (kind_all and index==1) else S.rule_of(dict(ALL,killswitch='1'))
        tunnels.append(r_tunnel(tid,'wireguard',wg,shape if index==1 else 'dead-other',r));rows.append(row(wg,state if index==1 else 'up'))
    status={'profiles':rows,'events':[{'time':NOW-30,'code':'WAN-DOWN'}] if wan else [],'native_history':{'events':[]},'native_failover':{'state':'OBSERVING'}}
    settings={'plan_source_tunnel':'wireguard:wgclient1','plan_target_tunnel':'openvpn:ovpnclient2','lanes':True,'lanes_auto':''}
    return {'time':NOW-60,'enabled':True,'tunnels':tunnels},settings,status


def check_repair(view,settings,ctx,dispatch,memories,facts):
    out=dispatch['decisions'];lanes={str(l['lane_id']):l for l in view['lanes']}
    if len([d for d in out if d['execute'] is True])>1:return 'R5 two applies'
    if not D.repair_on(settings):return 'R2 repair off' if any(d['reason']=='repair' or d['reason'] in ('confirming','measuring') for d in out) else None
    for d in out:
        lane=lanes.get(str(d['lane_id']))
        if lane is None:continue
        if (lane['standard'] or (lane['rule'] or {}).get('kind')=='all' or any(p['killswitch'] is not True for p in lane['protocols'])) and d['action']!='none':return 'R1 managed'
        if d['reason']!='repair':continue
        carrying=next((p for p in lane['protocols'] if p['tunnel_id']==d['tunnel_id']),None)
        mem=(memories or {}).get('repair:'+str(d['lane_id'])) or {}
        rep=ctx['repair'].get(str(d['tunnel_id']),{})
        # a12-70: a lane is failed by its check (down) or by TUNNEL-DATA-SILENT of the round on its CURRENT server (fresh)
        cur0=next((s['profile'] for s in (carrying or {}).get('servers') or [] if s['current']),None)
        silent=rep.get('data_silent') or {}
        quiet=(carrying is not None and cur0 is not None and silent.get('profile')==cur0 and silent.get('time') is not None
               and 0<=NOW-silent['time']<=D.DATA_SILENT_FRESH)
        if carrying is None or (carrying['state']!='down' and not quiet):return 'R3 not down'
        if carrying['state']!='down' and d.get('signal')!=S.DATA_SILENT:return 'R3 silent signal not named'
        since=mem.get('down_since') if mem.get('lane_id')==d['lane_id'] else None
        if d['execute']:
            if (mem.get('down_passes') or 0)<1 or since is None or NOW-since<D.REPAIR_MIN_DOWN:return 'R3 not confirmed'
            if rep.get('measured_at') is None or (rep['measured_at']<since and not (quiet and rep['measured_at']>=silent['time'])):return 'R3 not measured'  # a12-71: the round of the verdict is the measurement
            if ctx['pair_state'] in D.PAIR_BUSY or ctx['vendor_busy'] or ctx.get('apply_pending') or D.budget_used(ctx.get('lane_times',[]),NOW)>=D.BUDGET:return 'R3 guard'
            if rep.get('last_change') is not None and NOW-rep['last_change']<D.REPAIR_DWELL:return 'R3 dwell'  # a12-71 (owner 23.11.2026): the hourly limit and the exhaustion never stop a failed server's repair
            if rep.get('account_until') is not None and NOW<rep['account_until']:return 'R3 account suspected'  # a12-70
            if facts['wan'] or facts['pair_down']:return 'R3 mass failure'
        servers={s['profile']:s for s in carrying['servers']};cur=next((s for s in carrying['servers'] if s['current']),None)
        goal=servers.get(d['to'])
        if goal is None or goal['alive'] is False or goal['current'] or goal.get('switchable') is False or d['to'] in (rep.get('rejected') or []):return 'R4 target'
        if cur is not None and S.host_of(goal)==S.host_of(cur):return 'R4 same host'
        if d['character']=='stable' and D.country(goal['location'])!=D.country((cur or {}).get('location')):return 'R4 stable country'
    if facts['open'] and not any(d['execute'] for d in out):return 'R6 a valid repair waited'
    return None


def run_repair(write=None):
    count=0;violations=[];reasons={};cases=[]
    for n_extra in (1,2):
        for shape in R_SERVERS:
            for state in ('down','up'):
                for killswitch,kind_all in ((True,False),(False,False)):  # an all-traffic rule groups into the pair lane (one signature)
                    for pair_down,wan in ((False,False),(True,False),(False,True)):
                        picked,settings,status=r_build(n_extra,shape,state,killswitch,kind_all,pair_down,wan)
                        for char in ('normal','stable'):
                            for repair_opt in (None,False):
                                s=dict(settings,lanes_character='6010:%s'%char)
                                if repair_opt is False:s['lane_server_repair']=False
                                view=L.view(picked,s,status,NOW)
                                for memo in ('fresh','seen-old','seen-young'):
                                    mem={'fresh':None,'seen-old':{'lane_id':6010,'down_since':NOW-30,'down_passes':1,'up_since':None,'recovered_at':None},
                                         'seen-young':{'lane_id':6010,'down_since':NOW-5,'down_passes':1,'up_since':None,'recovered_at':None}}[memo]
                                    for measured in (None,NOW-60,NOW-10):
                                        for guard in ('open','pair-busy','vendor','pending','budget','limit','dwell','exhausted','rejected'):
                                            ctx=D.context(status,guard=='vendor')
                                            if guard=='pair-busy':ctx['pair_state']='APPLYING'
                                            if guard=='pending':ctx['apply_pending']=True
                                            if guard=='budget':ctx['lane_times']=[NOW-100]*3
                                            rep={'measured_at':measured,'left':0 if guard=='limit' else 4,'last_change':NOW-60 if guard=='dwell' else None,
                                                 'rejected':['6010_2','6010_3'] if guard=='rejected' else [],'exhausted_until':NOW+600 if guard=='exhausted' else None}
                                            ctx['repair']={'6010':rep}
                                            memories={'repair:6010':mem} if mem else None
                                            dispatch,keep=D.decide_all(view,s,ctx,NOW,memories)
                                            valid=shape in ('dead-other','samehost','unchecked','dead-first') or (shape=='abroad' and char!='stable')
                                            facts={'wan':wan,'pair_down':pair_down,
                                                   'open':(repair_opt is None and state=='down' and killswitch and not kind_all and not pair_down and not wan
                                                           and memo=='seen-old' and measured==NOW-10 and guard in ('open','limit','exhausted') and valid)}
                                            problem=check_repair(view,s,ctx,dispatch,memories,facts)
                                            if problem:violations.append((problem,n_extra,shape,state,killswitch,kind_all,pair_down,wan,char,repair_opt,memo,measured,guard,dispatch['decisions']))
                                            count+=1
                                            for d in dispatch['decisions']:
                                                key=d['character']+'/'+d['reason'];first=key not in reasons;reasons[key]=reasons.get(key,0)+1
                                                if write is not None and (first or count%1499==0):
                                                    cases.append({'name':'repair %d %s'%(count,key),'view':view,'settings':s,'ctx':ctx,'now':NOW,
                                                                  'memories':memories,'expect':dispatch,'expect_memories':keep})
    # a12-70 (MT3000 -69 m69-ovlane: the OpenVPN lane interface stayed «up» under a block of its server): TUNNEL-DATA-SILENT
    # of the round on the lane's current server fails the lane like a down check; stale, another profile or none does not
    # a12-70 (stand 22.11 12:07): while ACCOUNT-SESSION-LIMIT-SUSPECTED holds (account_until in the future) no server is tried
    for state in ('up','unknown','down'):
        for silent,account in [(x,None) for x in ('fresh','stale','other','none')]+[('none','active'),('none','over')]:
            for memo in ('fresh','seen-old'):
                for measured in (None,NOW-10):
                    picked,settings,status=r_build(1,'dead-other',state if state!='unknown' else 'up',True,False,False,False)
                    if state=='unknown':status['profiles'][-1]['time']=NOW-3600  # an old check row: unknown
                    s=dict(settings,lanes_character='6010:normal');view=L.view(picked,s,status,NOW)
                    mem=None if memo=='fresh' else {'lane_id':6010,'down_since':NOW-30,'down_passes':1,'up_since':None,'recovered_at':None}
                    ctx=D.context(status,False)
                    rep={'measured_at':measured,'left':4,'last_change':None,'rejected':[],'exhausted_until':None}
                    if account is not None:rep['account_until']=NOW+600 if account=='active' else NOW-1
                    if silent!='none':rep['data_silent']={'profile':'6010_2' if silent=='other' else '6010_1','time':NOW-(400 if silent=='stale' else 20)}
                    ctx['repair']={'6010':rep}
                    memories={'repair:6010':mem} if mem else None
                    dispatch,keep=D.decide_all(view,s,ctx,NOW,memories)
                    facts={'wan':False,'pair_down':False,'open':(state=='down' or silent=='fresh') and memo=='seen-old' and measured==NOW-10 and account!='active'}
                    problem=check_repair(view,s,ctx,dispatch,memories,facts)
                    if problem:violations.append((problem,1,'silent:'+silent,state,True,False,False,False,'normal',None,memo,measured,'open',dispatch['decisions']))
                    count+=1
                    for d in dispatch['decisions']:
                        key=d['character']+'/'+d['reason'];reasons[key]=reasons.get(key,0)+1
                    if write is not None and memo=='seen-old' and measured==NOW-10:
                        cases.append({'name':'repair a12-70 data-silent %s, check %s%s'%(silent,state,', account '+account if account else ''),'view':view,'settings':s,'ctx':ctx,'now':NOW,
                                      'memories':memories,'expect':dispatch,'expect_memories':keep})
    return count,reasons,violations,cases


def main():
    parser=argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--write-cases',metavar='PATH')
    args=parser.parse_args()
    count,reasons,violations,cases=run(args.write_cases)
    for problem,state,decision in violations[:20]:print('LANES-CHECK violation',problem,state,decision)
    print('LANES-CHECK summary: states=%d reasons=%s violations=%d cases=%d'%(count,json.dumps(reasons,sort_keys=True),len(violations),cases))
    count2,reasons2,violations2,cases2=run_all('all' if args.write_cases else None)
    for v in violations2[:20]:print('LANES-CHECK-ALL violation',v[:7])
    print('LANES-CHECK-ALL summary: states=%d reasons=%s violations=%d cases=%d'%(count2,json.dumps(reasons2,sort_keys=True),len(violations2),len(cases2)))
    count3,reasons3,violations3,cases3=run_repair('repair' if args.write_cases else None)
    for v in violations3[:20]:print('LANES-CHECK-REPAIR violation',v[:13])
    print('LANES-CHECK-REPAIR summary: states=%d reasons=%s violations=%d cases=%d'%(count3,json.dumps(reasons3,sort_keys=True),len(violations3),len(cases3)))
    if args.write_cases:
        data=json.loads(Path(args.write_cases).read_text(encoding='utf-8'));data['all']=cases2;data['repair']=cases3
        picked={'time':NOW-60,'enabled':False,'tunnels':[{'tunnel_id':676,'measured_at':NOW-30,'data_silent':{'profile':'10004_2056','time':NOW-30}},
                                                         {'tunnel_id':9231,'data_silent':{'profile':7}},{'tunnel_id':8065,'protocol':'openvpn'},{'tunnel_id':'x'}]}
        state={'changes':{'676':[NOW-4000,NOW-500.5,NOW-100.5],'9231':[NOW-10.5]*4},
               'rejected':{'676:10004_2056':NOW-100.5,'676:10004_2057':NOW-2000.5,'9231:40354_2038':NOW-10.5},'exhausted':{'9231':NOW-10.5},
               'account':{'since':NOW-60,'until':NOW+1740,'hosts':['203.0.113.12','203.0.113.16']}}
        data['repair_context']=[{'name':n,'picked':p,'state':s,'now':NOW,'expect':D.repair_context(p,s,NOW)} for n,p,s in (
            ('measured lane tunnel, recent changes, one rejected server (the older one is free again)',picked,state),
            ('no memory yet',picked,{}),('no server block',None,state))]
        with open(args.write_cases,'w',encoding='utf-8',newline='\n') as stream:stream.write(json.dumps(data,ensure_ascii=True,indent=1,sort_keys=True)+'\n')
    return 1 if violations or violations2 or violations3 else 0


if __name__=='__main__':
    sys.exit(main())
