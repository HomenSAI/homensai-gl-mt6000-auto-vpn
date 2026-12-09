#!/usr/bin/env python3
"""a12-72 (stand 71e, 23.11.2026, lane 676 'Ukraine'): the shared hand-written cases of the STANDBY member of a lane and of the WireGuard `alive` flag.
1. WG wgclient1 carries lane 676, its OpenVPN member ovpnclient2 (tunnel 9231) lost its server host: TUNNEL-DATA-SILENT every ~65 s, the member was
   never moved to another live server - the dispatcher read only the CARRYING member (reason healthy, action none). Now the member that does not carry
   the lane is decided by the very same repair rules (decide_repair(standby=True), memory 'repair:<lane id>:standby'), the carrying member first.
2. The `alive` of a WireGuard candidate is a ping (server_pick._measure_raw), never a handshake (the stand: 10 of 10 alive, 5 of 7 without handshake):
   it never skips the probe of the apply (`verified`); only a row with a real handshake proof (`proven`) does.
The EXPECTATIONS are written here by hand (a subset of the decision, never produced by the code under test). Writes a1272_lanes_cases.json (read by
test_a1272_lanestandby.py and lua/test_a1272_lanestandby.lua)."""
import json
from pathlib import Path

from gen_a1271_lanes_cases import NOW, lane, pair, protocol, server

HERE=Path(__file__).resolve().parent


def rep(measured=NOW-10,**more):
    base={'measured_at':measured,'left':4,'last_change':None,'rejected':[],'exhausted_until':None}
    base.update(more)
    return base


def context(repairs,**more):
    out={'pair_state':'OBSERVING','repair':{str(k):v for k,v in repairs.items()},'switch_times':[],'vendor_busy':False,'wan_event':None}
    out.update(more)
    return out


def mem(lane_id,key,since=NOW-30,passes=1):
    return {key:{'lane_id':lane_id,'down_since':since,'down_passes':passes,'up_since':None,'recovered_at':None}}


def case(name,lanes,settings,ctx,memories,expect,contexts=None):
    s={'lanes':True,'lanes_auto':'','lanes_character':'','plan_source_tunnel':'wireguard:wgclient2','plan_target_tunnel':'openvpn:ovpnclient3','server_order':'fastest'}
    s.update(settings)
    return {'name':name,'view':{'advice':0,'enabled':True,'internet_events':0,'lanes':[pair()]+lanes},'settings':s,'ctx':ctx,'now':NOW,'memories':memories,
            'contexts':contexts or {},'expect':expect}


def wg(servers,state='up',tid=676):return protocol(tid,'wireguard','wgclient1',state,servers)


def ov(servers,state='down',tid=9231):return protocol(tid,'openvpn','ovpnclient2',state,servers)


def build():
    out=[]
    W_UP=[server('676_1',True,'10.0.0.1','Ukraine, Kyiv',True),server('676_2',True,'10.0.0.2')]
    O_DEAD=[server('9231_1',False,'10.1.0.1','Ukraine, Kyiv',True),server('9231_2',True,'10.1.0.2'),server('9231_3',True,'10.1.0.3')]
    L=lambda w=None,o=None,**k:lane(676,[w or wg(W_UP),o or ov(O_DEAD)])
    SB='repair:676:standby'
    # --- bug 1: the standby member is repaired inside its own tunnel -------------------------------------------------------------------------
    out.append(case('standby OpenVPN member down 30 s on 2 passes: the move goes to the next live server of ITS tunnel, the carrying WG is untouched',
        [L()],{},context({676:rep(),9231:rep()}),mem(676,SB),
        {'decision':{'lane_id':676,'tunnel_id':9231,'action':'server','reason':'repair','member':'standby','from':'9231_1','to':'9231_2','verified':False,'execute':True},
         'primary_lane':676,'memory_keys':['repair:676','repair:676:standby']}))
    out.append(case('standby member: first pass of the failure only confirms (no move yet), the memory starts',
        [L()],{},context({676:rep(),9231:rep()}),None,
        {'decision':{'lane_id':676,'tunnel_id':9231,'action':'wait','reason':'confirming','member':'standby','execute':False},'primary_lane':676,
         'memory_keys':['repair:676','repair:676:standby']}))
    out.append(case('standby member: the measuring round of its tunnel is not there yet',
        [L()],{},context({676:rep(),9231:rep(measured=NOW-100)}),mem(676,SB),
        {'decision':{'lane_id':676,'tunnel_id':9231,'action':'wait','reason':'measuring','member':'standby','execute':False},'primary_lane':676}))
    # TUNNEL-DATA-SILENT only (the check row is not 'down': the ping-restart moment), the verdict of the round on its CURRENT server
    out.append(case('standby member: TUNNEL-DATA-SILENT on its current server (the check row says up) fails it like a down check',
        [L(o=ov(O_DEAD,'up'))],{},context({676:rep(),9231:rep(data_silent={'profile':'9231_1','time':NOW-20})}),mem(676,SB),
        {'decision':{'lane_id':676,'tunnel_id':9231,'action':'server','reason':'repair','member':'standby','to':'9231_2','signal':'TUNNEL-DATA-SILENT','execute':True},
         'primary_lane':676}))
    out.append(case('standby member: a stale TUNNEL-DATA-SILENT verdict (older than 300 s) and a good check: healthy, nothing',
        [L(o=ov(O_DEAD,'up'))],{},context({676:rep(),9231:rep(data_silent={'profile':'9231_1','time':NOW-400})}),mem(676,SB),
        {'decision':{'lane_id':676,'action':'none','reason':'healthy','execute':False},'primary_lane':676,'memory_keys':['repair:676']}))
    out.append(case('both members healthy: healthy, no standby memory is kept',
        [L(o=ov(O_DEAD,'up'))],{},context({676:rep(),9231:rep()}),None,
        {'decision':{'lane_id':676,'action':'none','reason':'healthy','execute':False},'primary_lane':676,'memory_keys':['repair:676']}))
    out.append(case('a standby member without a check (rule off: idle) is no failure',
        [L(o=ov(O_DEAD,'idle'))],{},context({676:rep(),9231:rep()}),None,
        {'decision':{'lane_id':676,'action':'none','reason':'healthy','execute':False},'primary_lane':676}))
    # the carrying member first
    down_wg=[server('676_1',False,'10.0.0.1','Ukraine, Kyiv',True),server('676_2',True,'10.0.0.2')]
    out.append(case('the carrying member fails too: it is repaired first (tunnel 676), the standby waits for the next pass',
        [L(w=wg(down_wg,'down'))],{},context({676:rep(),9231:rep()}),dict(mem(676,'repair:676'),**mem(676,SB)),
        {'decision':{'lane_id':676,'tunnel_id':676,'action':'server','reason':'repair','to':'676_2','execute':True},'primary_lane':676,
         'no_member':True,'memory_keys':['repair:676']}))
    # OpenVPN carries (lane journal), the WireGuard member is the standby
    out.append(case('OpenVPN carries the lane (lane journal): the dead WireGuard member is the standby and is repaired (its own tunnel 676)',
        [L(w=wg(down_wg,'down'),o=ov(O_DEAD,'up'))],{},context({676:rep(),9231:rep()}),mem(676,SB),
        {'decision':{'lane_id':676,'tunnel_id':676,'action':'server','reason':'repair','member':'standby','from':'676_1','to':'676_2','verified':False,'execute':True},
         'primary_lane':676},contexts={'676':{'lane_carrying':2}}))
    # the channel of the standby is empty: the honest wait with the code, the lane itself keeps carrying
    out.append(case('every other server of the standby tunnel is dead: honest wait with the code, nothing executed',
        [L(o=ov([server('9231_1',False,'10.1.0.1','Ukraine, Kyiv',True),server('9231_2',False,'10.1.0.2')]))],{},context({676:rep(),9231:rep()}),mem(676,SB),
        {'decision':{'lane_id':676,'tunnel_id':9231,'action':'wait','reason':'no-server','member':'standby','code':'SERVER-DEAD-NO-ALTERNATIVE','execute':False},'primary_lane':676}))
    # the guards of every apply keep working for the standby
    out.append(case('standby move waits for the pair (pair-busy), queued as a server move',
        [L()],{},context({676:rep(),9231:rep()},pair_state='APPLYING'),mem(676,SB),
        {'decision':{'lane_id':676,'tunnel_id':9231,'action':'wait','reason':'pair-busy','queued':'server','execute':False},'primary_lane':676}))
    out.append(case('standby move: the golden rule - a rejected server is skipped, the next one goes (same protocol, other host)',
        [L()],{},context({676:rep(),9231:rep(rejected=['9231_2'])}),mem(676,SB),
        {'decision':{'lane_id':676,'tunnel_id':9231,'action':'server','reason':'repair','to':'9231_3','execute':True},'primary_lane':676}))
    out.append(case('standby move: no 4/h limit and no exhaustion stop a failure repair (same as the carrying member)',
        [L()],{},context({676:rep(),9231:rep(left=0,exhausted_until=NOW+600)}),mem(676,SB),
        {'decision':{'lane_id':676,'tunnel_id':9231,'action':'server','reason':'repair','to':'9231_2','execute':True},'primary_lane':676}))
    out.append(case('standby move: a mass failure (WAN event) is the internet, not the server',
        [L()],{},context({676:rep(),9231:rep()},wan_event=NOW-30),mem(676,SB),
        {'decision':{'lane_id':676,'action':'none','reason':'healthy','execute':False},'primary_lane':676}))
    # a lane of lanes_auto: its own rules say healthy, the standby decision replaces it
    out.append(case('lanes_auto lane: the own rules say healthy, the standby repair is the decision',
        [L()],{'lanes_auto':'676'},context({676:rep(),9231:rep()}),dict(mem(676,SB),**{'676':{'lane_id':676,'carrying':1,'p1_up_since':None,'down_passes':0}}),
        {'decision':{'lane_id':676,'tunnel_id':9231,'action':'server','reason':'repair','member':'standby','to':'9231_2','execute':True},'primary_lane':676}))
    # the repair switch off: nothing
    out.append(case('lane_server_repair off: the standby is not repaired',
        [L()],{'lanes_auto':'676','lane_server_repair':False},context({676:rep(),9231:rep()}),dict(mem(676,SB),**{'676':{'lane_id':676,'carrying':1,'p1_up_since':None,'down_passes':0}}),
        {'decision':{'lane_id':676,'action':'none','reason':'healthy','execute':False},'primary_lane':676,'no_member':True}))
    # one apply at a time across lanes
    second=lane(8065,[protocol(8065,'openvpn','ovpnclient1','up',[server('8065_1',True,'10.2.0.1','Spain, Madrid',True)]),
                      protocol(8066,'wireguard','wgclient3','down',[server('8066_1',False,'10.3.0.1','Spain, Madrid',True),server('8066_2',True,'10.3.0.2','Spain, Madrid')])])
    out.append(case('one apply at a time: the standby moves of two lanes - one executes, the other is queued',
        [L(),second],{},context({676:rep(),9231:rep(),8066:rep()}),dict(mem(676,SB),**mem(8065,'repair:8065:standby')),
        {'decision':{'lane_id':8065,'action':'wait','reason':'lane-queued','queued':'server','execute':False},'primary_lane':676}))
    # --- bug 2: the WireGuard `alive` is a ping, the probe stays ------------------------------------------------------------------------------
    ping_only=[server('676_1',False,'10.0.0.1','Ukraine, Kyiv',True),server('676_2',True,'10.0.0.2'),server('676_3',True,'10.0.0.3')]
    out.append(case('WireGuard candidates alive by ping only: never verified (the apply probes the handshake)',
        [lane(676,[wg(ping_only,'down')])],{},context({676:rep()}),mem(676,'repair:676'),
        {'decision':{'lane_id':676,'tunnel_id':676,'action':'server','reason':'repair','to':'676_2','verified':False,'execute':True},'primary_lane':676}))
    proven=[server('676_1',False,'10.0.0.1','Ukraine, Kyiv',True),dict(server('676_2',True,'10.0.0.2'),proven=True),server('676_3',True,'10.0.0.3')]
    out.append(case('a WireGuard server with a real handshake proof of a fresh round: applied without a probe (verified)',
        [lane(676,[wg(proven,'down')])],{},context({676:rep()}),mem(676,'repair:676'),
        {'decision':{'lane_id':676,'tunnel_id':676,'action':'server','reason':'repair','to':'676_2','verified':True,'execute':True},'primary_lane':676}))
    out.append(case('a handshake proof of an OLD round (older than 180 s) is not fresh: probed',
        [lane(676,[wg(proven,'down')])],{},context({676:rep(measured=NOW-200)}),mem(676,'repair:676',since=NOW-250),
        {'decision':{'lane_id':676,'tunnel_id':676,'action':'server','reason':'repair','to':'676_2','verified':False,'execute':True},'primary_lane':676}))
    ov_proven=[server('9231_1',False,'10.1.0.1','Ukraine, Kyiv',True),dict(server('9231_2',True,'10.1.0.2'),proven=True)]
    out.append(case('an OpenVPN move has no probe session: never verified, whatever the row says',
        [L(o=ov(ov_proven))],{},context({676:rep(),9231:rep()}),mem(676,SB),
        {'decision':{'lane_id':676,'tunnel_id':9231,'action':'server','reason':'repair','member':'standby','to':'9231_2','verified':False,'execute':True},'primary_lane':676}))
    return out


if __name__=='__main__':
    data={'note':'Hand-written expectations (gen_a1272_lanes_cases.py); a subset of the decision is compared.','cases':build()}
    (HERE/'a1272_lanes_cases.json').write_text(json.dumps(data,ensure_ascii=True,indent=1,sort_keys=True)+'\n',encoding='utf-8',newline='\n')
    print('cases',len(data['cases']))
