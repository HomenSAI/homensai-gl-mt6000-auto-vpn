#!/usr/bin/env python3
"""a12-71 (owner 23.11.2026, golden rule: first EVERY server inside the lane's channel, only then another channel/protocol):
the shared hand-written cases of the lane repair (stand -70 block B4). The EXPECTATIONS are written here by hand (a subset of the
decision: action, reason, to, verified, execute, code ...), never produced by the code under test; the views and contexts are built
by the helpers below. Writes a1271_lanes_cases.json (read by test_a1271_lanes_repair.py and lua/test_a1271_lanes_repair.lua)."""
import json
from pathlib import Path

NOW=500000
HERE=Path(__file__).resolve().parent


def server(profile,alive,host,location='Ukraine, Kyiv',current=False):
    return {'alive':alive,'city':None,'country':None,'current':current,'endpoint':host,'endpoint_ip':host,'endpoint_live':None,'endpoint_more':None,
            'latency_ms':20 if alive else None,'location':location,'order':1,'place':None,'profile':profile,'profile_id':profile,'stats':None}


def fast(profile,alive,host,latency,location='Ukraine, Kyiv'):
    """a server of the view with its measured latency (the view is ranked by it: live first, then the lowest latency)."""
    row=server(profile,alive,host,location);row['latency_ms']=latency if alive else None
    return row


def protocol(tid,proto,iface,state,servers):
    cur=next((s['profile'] for s in servers if s['current']),None)
    return {'current':cur,'interface':iface,'killswitch':True,'position':1,'protocol':proto,'provider':None,'role':None,'rule_enabled':True,'servers':servers,
            'state':state,'stats':None,'tunnel_id':tid}


def lane(lane_id,protocols,advice=()):
    return {'advice':list(advice),'character':'normal','lamp':'r' if any(p['state']=='down' for p in protocols) else 'g','lane_id':lane_id,'last_event':None,
            'mode':'lane','protocols':protocols,'rule':{'kind':'domains'},'standard':False}


def pair():
    wg=protocol(5841,'wireguard','wgclient2','up',[server('5841_1',True,'10.9.0.1','Germany, Berlin',True)])
    ov=protocol(4192,'openvpn','ovpnclient3','up',[server('4192_1',True,'10.9.0.2','Germany, Berlin',True)])
    wg['role']='source';ov['role']='target'
    return {'advice':[],'character':'normal','lamp':'g','lane_id':5841,'last_event':None,'mode':'pair','protocols':[wg,ov],'rule':{'kind':'all'},'standard':True}


def ctx(tid,**rep):
    base={'measured_at':NOW-10,'left':4,'last_change':None,'rejected':[],'exhausted_until':None}
    base.update(rep)
    return {'pair_state':'OBSERVING','repair':{str(tid):base},'switch_times':[],'vendor_busy':False,'wan_event':None}


def memory(lane_id,since=NOW-30,passes=1,key=None):
    return {key or 'repair:%d'%lane_id:{'lane_id':lane_id,'down_since':since,'down_passes':passes,'up_since':None,'recovered_at':None}}


def case(name,lanes,settings,context,memories,expect):
    s={'lanes':True,'lanes_auto':'','lanes_character':'','plan_source_tunnel':'wireguard:wgclient2','plan_target_tunnel':'openvpn:ovpnclient3'}
    s.update(settings)
    # the owner's setting server_order (23.11.2026 15:42): the cases of the GL list walk run with 'list', every other case with the default 'fastest'
    if name.startswith(('GL list order','lanes_auto lane')) and 'server_order' not in settings:s['server_order']='list'
    return {'name':name,'view':{'advice':0,'enabled':True,'internet_events':0,'lanes':[pair()]+lanes},'settings':s,'ctx':context,'now':NOW,
            'memories':memories,'expect':expect}


def build():
    out=[]
    cur=lambda p='676_1',h='10.0.0.1':server(p,False,h,'Ukraine, Kyiv',True)
    wg=lambda servers,state='down':protocol(676,'wireguard','wgclient1',state,servers)
    # 1. the first alive one is not the only candidate: dead ones skipped, the next live one is probed by the apply (a12-72: `alive` of a WireGuard candidate is a ping, never a handshake: no probe is skipped on it)
    out.append(case('every server in turn: dead skipped, the next live one probed by the apply',
        [lane(676,[wg([cur(),server('676_2',False,'10.0.0.2'),server('676_3',True,'10.0.0.3')])])],{},ctx(676),memory(676),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_3','verified':False,'execute':True},'primary_lane':676}))
    # 2. the rejected live server is skipped, the next one goes
    out.append(case('a rejected server is skipped, the next live one goes',
        [lane(676,[wg([cur(),server('676_2',True,'10.0.0.2'),server('676_3',True,'10.0.0.3')])])],{},ctx(676,rejected=['676_2']),memory(676),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_3','verified':False,'execute':True},'primary_lane':676}))
    # 3. only unchecked ones left: probed (verified false), not 'no server'
    out.append(case('no live server but an unchecked one: it is tried (probe), not given up',
        [lane(676,[wg([cur(),server('676_2',False,'10.0.0.2'),server('676_3',None,'10.0.0.3')])])],{},ctx(676),memory(676),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_3','verified':False,'execute':True},'primary_lane':676}))
    # 4. a live one comes before an unchecked one
    out.append(case('a live server goes before an unchecked one',
        [lane(676,[wg([cur(),server('676_2',None,'10.0.0.2'),server('676_3',True,'10.0.0.3')])])],{},ctx(676),memory(676),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_3','verified':False,'execute':True},'primary_lane':676}))
    # 5. a live server of an old round is probed (not fresh)
    out.append(case('a live server of an old round is probed too',
        [lane(676,[wg([cur(),server('676_2',True,'10.0.0.2')])])],{},ctx(676,measured_at=NOW-200),memory(676,since=NOW-250),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_2','verified':False,'execute':True},'primary_lane':676}))
    # 6. every server dead: the honest wait with the code (lane not in lanes_auto: no second stage)
    out.append(case('every server of the channel dead: honest wait with the code, nothing executed',
        [lane(676,[wg([cur(),server('676_2',False,'10.0.0.2'),server('676_3',False,'10.0.0.3')])])],{},ctx(676),memory(676),
        {'decision':{'lane_id':676,'action':'wait','reason':'no-server','code':'SERVER-DEAD-NO-ALTERNATIVE','execute':False},'primary_lane':676}))
    # 7. second stage: lane in lanes_auto with a protocol 2, every server of protocol 1 dead -> the protocol jump
    two=lambda servers:[wg(servers),protocol(677,'openvpn','ovpnclient1','idle',[server('677_1',True,'10.1.0.1','Ukraine, Kyiv',True)])]
    jump=[{'level':'protocol','tunnel_id':676,'to_tunnel_id':677,'reason':'dead','from':None,'to':None}]
    dead=[cur(),server('676_2',False,'10.0.0.2')]
    out.append(case('second stage: no live server in protocol 1 -> the jump to protocol 2 (lane in lanes_auto)',
        [lane(676,two(dead),jump)],{'lanes_auto':'676'},ctx(676),
        dict(memory(676),**{'676':{'lane_id':676,'carrying':1,'p1_up_since':None,'down_passes':1}}),
        {'decision':{'lane_id':676,'action':'protocol','reason':'protocol','execute':True},'primary_lane':676}))
    # 8. golden rule: an unchecked server of protocol 1 is still there -> NO jump, the server first
    out.append(case('golden rule: an untried server of protocol 1 goes before the jump to protocol 2',
        [lane(676,two([cur(),server('676_2',None,'10.0.0.2')]),jump)],{'lanes_auto':'676'},ctx(676),
        dict(memory(676),**{'676':{'lane_id':676,'carrying':1,'p1_up_since':None,'down_passes':1}}),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_2','execute':True},'primary_lane':676}))
    # 9. OpenVPN lane under TUNNEL-DATA-SILENT: the round of the verdict is the measurement (the lane is asked)
    ov=protocol(9231,'openvpn','ovpnclient2','up',[server('9231_1',True,'10.2.0.1','Ukraine, Kyiv',True),server('9231_2',True,'10.2.0.2','Ukraine, Lviv')])
    out.append(case('OpenVPN lane, TUNNEL-DATA-SILENT: the repair is requested like for WireGuard',
        [lane(9231,[ov])],{},ctx(9231,measured_at=NOW-30,data_silent={'profile':'9231_1','time':NOW-30}),memory(9231,since=NOW-25),
        {'decision':{'lane_id':9231,'action':'server','reason':'repair','to':'9231_2','verified':False,'signal':'TUNNEL-DATA-SILENT','execute':True},'primary_lane':9231}))
    # 10. a failed move does not start the dwell of the next try; a good one does
    live=[cur(),server('676_2',True,'10.0.0.2'),server('676_3',True,'10.0.0.3')]
    out.append(case('after a FAILED move the next server goes at once (no dwell)',
        [lane(676,[wg(live)])],{},ctx(676,last_change=NOW-30,rejected=['676_2'],rejected_at=NOW-30),memory(676),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_3','execute':True},'primary_lane':676}))
    out.append(case('after a GOOD move the dwell still holds',
        [lane(676,[wg(live)])],{},ctx(676,last_change=NOW-30),memory(676),
        {'decision':{'lane_id':676,'action':'wait','reason':'dwell','execute':False},'primary_lane':676}))
    # 11. a stale lanes_auto id: named honestly, never the main decision
    out.append(case('stale lanes_auto 7749: LANE-AUTO-NOT-FOUND in the status, the main decision is the real lane',
        [lane(676,[wg([cur(),server('676_2',True,'10.0.0.2')])])],{'lanes_auto':'7749','lanes_character':'7749:stable'},ctx(676),{},
        {'decision':{'lane_id':7749,'action':'none','reason':'not-found','code':'LANE-AUTO-NOT-FOUND','stale':True,'execute':False},'primary_lane':676,'stale':['7749']}))
    # 12. an OpenVPN lane has no probe session: never 'verified'
    out.append(case('OpenVPN server move is never verified-without-probe',
        [lane(9231,[protocol(9231,'openvpn','ovpnclient2','down',[server('9231_1',False,'10.2.0.1','Ukraine, Kyiv',True),server('9231_2',True,'10.2.0.2')])])],{},ctx(9231),memory(9231),
        {'decision':{'lane_id':9231,'action':'server','reason':'repair','to':'9231_2','verified':False,'execute':True},'primary_lane':9231}))
    # 13. laneorder (stand -71d P4 WG-1): GL's list is 676_1 (failed), 676_2, 676_3; the view is ranked by latency, so 676_3 (10 ms) stands
    # before 676_2 (30 ms): the walk takes GL's No.2 (live by ping: probed too, a12-72), never jumps to the faster No.3
    gl=['676_1','676_2','676_3']
    ranked=[fast('676_3',True,'10.0.0.3',10),fast('676_2',True,'10.0.0.2',30),cur()]
    out.append(case('GL list order: the failed No.1 is followed by No.2, not by the faster No.3 (stand -71d P4 WG-1)',
        [lane(676,[wg(ranked)])],{},ctx(676,list=gl),memory(676),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_2','verified':False,'execute':True},'primary_lane':676}))
    out.append(case('GL list order: a known-dead No.2 is skipped, No.3 goes',
        [lane(676,[wg([fast('676_3',True,'10.0.0.3',10),fast('676_2',False,'10.0.0.2',None),cur()])])],{},ctx(676,list=gl),memory(676),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_3','verified':False,'execute':True},'primary_lane':676}))
    out.append(case('GL list order: a rejected No.2 is skipped, No.3 goes',
        [lane(676,[wg(ranked)])],{},ctx(676,list=gl,rejected=['676_2']),memory(676),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_3','verified':False,'execute':True},'primary_lane':676}))
    out.append(case('GL list order: an unchecked No.2 is tried (probe) before a fresh live No.3 - liveness only saves a probe',
        [lane(676,[wg([fast('676_3',True,'10.0.0.3',10),server('676_2',None,'10.0.0.2'),cur()])])],{},ctx(676,list=gl),memory(676),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_2','verified':False,'execute':True},'primary_lane':676}))
    # the failed server stands in the middle of the list: the next one after it first, the earlier ones only after the end (wrap)
    mid=['676_1','676_2','676_3','676_4']
    out.append(case('GL list order: the failed No.2 of four - No.3 first although No.4 and No.1 are faster',
        [lane(676,[wg([fast('676_4',True,'10.0.0.4',5),fast('676_1',True,'10.0.0.1',8),fast('676_3',True,'10.0.0.3',40),cur('676_2','10.0.0.2')])])],{},
        ctx(676,list=mid),memory(676),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_3','verified':False,'execute':True},'primary_lane':676}))
    out.append(case('GL list order: the failed LAST server wraps round to No.1',
        [lane(676,[wg([fast('676_2',True,'10.0.0.2',5),fast('676_1',True,'10.0.0.1',8),cur('676_3','10.0.0.3')])])],{},ctx(676,list=gl),memory(676),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_1','verified':False,'execute':True},'primary_lane':676}))
    # 13b. the default server_order 'fastest': the same view as the P4 case - the live server with the lowest latency (No.3), GL's list does not matter
    out.append(case('server_order fastest (default): the failed No.1 is followed by the fastest live server (No.3), the list is not used',
        [lane(676,[wg(ranked)])],{},ctx(676,list=gl),memory(676),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_3','verified':False,'execute':True},'primary_lane':676}))
    out.append(case('server_order fastest (explicit) with a dead No.3: the fastest live one left (No.2)',
        [lane(676,[wg([fast('676_3',False,'10.0.0.3',None),fast('676_2',True,'10.0.0.2',30),cur()])])],{'server_order':'fastest'},ctx(676,list=gl),memory(676),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_2','verified':False,'execute':True},'primary_lane':676}))
    # 14. laneorder 2 (owner 23.11.2026, "lanes by GL list"): a lane of lanes_auto - its own rules would take the latency advice (676_3); the failed
    # server is replaced like any lane's, by the next server of GL's list (676_2)
    own_mem=lambda:dict(memory(676),**{'676':{'lane_id':676,'carrying':1,'p1_up_since':None,'down_passes':1}})
    advice=[{'level':'server','tunnel_id':676,'from':'676_1','to':'676_3','reason':'dead'}]
    out.append(case('lanes_auto lane, failed server: the next server of GL list (No.2), not the latency advice (No.3)',
        [lane(676,[wg(ranked)],advice)],{'lanes_auto':'676'},ctx(676,list=gl),own_mem(),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_2','verified':False,'execute':True},'primary_lane':676}))
    out.append(case('lanes_auto lane of the Stable character: the same country, still the next server of GL list',
        [lane(676,[wg(ranked)],advice)],{'lanes_auto':'676','lanes_character':'676:stable'},ctx(676,list=gl),own_mem(),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_2','verified':False,'execute':True},'primary_lane':676}))
    out.append(case('server_order fastest (default), a lanes_auto lane: its own rules keep their latency advice (No.3)',
        [lane(676,[wg(ranked)],advice)],{'lanes_auto':'676'},ctx(676,list=gl),own_mem(),
        {'decision':{'lane_id':676,'action':'server','reason':'server','to':'676_3','execute':True},'primary_lane':676}))
    out.append(case('lanes_auto lane, the repair still confirms the failure (down for 5 s): the honest wait, no latency move',
        [lane(676,[wg(ranked)],advice)],{'lanes_auto':'676'},ctx(676,list=gl),dict(memory(676,since=NOW-5),**{'676':{'lane_id':676,'carrying':1,'p1_up_since':None,'down_passes':1}}),
        {'decision':{'lane_id':676,'action':'wait','reason':'confirming','execute':False},'primary_lane':676}))
    # 15. a lanes_auto lane whose interface is up but whose server is data-silent (TUNNEL-DATA-SILENT): its own rules say 'healthy', the repair acts
    up=protocol(676,'wireguard','wgclient1','up',[server('676_1',True,'10.0.0.1','Ukraine, Kyiv',True),server('676_2',True,'10.0.0.2')])
    out.append(case('lanes_auto lane, TUNNEL-DATA-SILENT on an interface that is up: the repair move is not dropped',
        [lane(676,[up])],{'lanes_auto':'676'},ctx(676,measured_at=NOW-20,data_silent={'profile':'676_1','time':NOW-20}),dict(memory(676,since=NOW-25),**{'676':{'lane_id':676,'carrying':1,'p1_up_since':None,'down_passes':0}}),
        {'decision':{'lane_id':676,'action':'server','reason':'repair','to':'676_2','signal':'TUNNEL-DATA-SILENT','execute':True},'primary_lane':676}))
    out.append(case('lanes_auto lane, the measuring round is not there yet: the honest wait, no latency move',
        [lane(676,[wg(ranked)],advice)],{'lanes_auto':'676'},ctx(676,list=gl,measured_at=NOW-100),own_mem(),
        {'decision':{'lane_id':676,'action':'wait','reason':'measuring','execute':False},'primary_lane':676}))
    return out


if __name__=='__main__':
    data={'note':'Hand-written expectations (gen_a1271_lanes_cases.py); a subset of the decision is compared.','cases':build(),
          'context':[{'name':'rejected_at: the newest failed move of the tunnel','picked':{'tunnels':[{'tunnel_id':676,'measured_at':NOW-30}]},
                      'state':{'changes':{'676':[NOW-100.5]},'rejected':{'676:10004_2056':NOW-100.5,'676:10004_2057':NOW-40.5}},'now':NOW,
                      'expect':{'676':{'rejected_at':NOW-40.5}}},
                     # a12-71 laneorder: GL's own list of the tunnel in FILE order (the block's candidates are not ranked)
                     {'name':'list: the candidates of the block in the order of GL list','picked':{'tunnels':[{'tunnel_id':676,'measured_at':NOW-30,
                      'candidates':[{'profile':'10004_2061'},{'profile':'10004_2057'},{'profile':'10004_2056'},{'profile':'10004_2059'}]}]},
                      'state':{},'now':NOW,
                      'expect':{'676':{'list':['10004_2061','10004_2057','10004_2056','10004_2059']}}}]}
    (HERE/'a1271_lanes_cases.json').write_text(json.dumps(data,ensure_ascii=True,indent=1,sort_keys=True)+'\n',encoding='utf-8',newline='\n')
    print('cases',len(data['cases']))
