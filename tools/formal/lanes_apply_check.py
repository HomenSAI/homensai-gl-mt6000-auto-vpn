#!/usr/bin/env python3
"""Fault matrix of the lane apply engine (lanes step 3b, lane_apply.py): crash and power cut at every step.

A fake GL router keeps route_policy as uci does (an ordered list of sections, staged changes, `uci commit`, the rules GL
applies after rtp2.sh). For 1-3 extra lanes beside the pair, the protocol jump, the return and the server move of one lane, and a failure, a
failed verification, a crash (the process dies, staged uci changes survive in /tmp until a power cut) or a power cut
(staged changes lost) after every single step - also inside the rollback - followed by resume() at the next start:

  A1 the filter of every rule is never changed and no other rule is touched (filter_guard on every committed state; a
     server move changes only the server fields of the lane's carrying rule and the network config of its interface);
  A2 after resume the committed rules are exactly the state before the apply, or (only after a verified DONE) the planned
     state - never a mixed one;
  A3 at most one apply at a time: while a record is open, lane_apply.pending() is true (the dispatcher waits);
  A4 every lane keeps its kill switch (enabled rules keep killswitch='1': nothing goes around the VPN).

Step 3b part 2 adds the pure supervisor helpers to the shared cases (hand-off, plan on the live rules, the order delta
and the pair session re-bind: lane_apply.request/request_valid/plan_for/delta/transform/rebind/journal_context); the
supervisor wiring itself (pair_auto.lane_start, lua pair.lane_start) has its own fault matrix in
router/tests/test_pair_lanes.py (crash and power cut at every step, the pair session checked after the resume).

With --write-cases the scripted runs become router/tests/lane_apply_cases.json for the Lua twin.
"""
import argparse
import copy
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'router/files/usr/lib/homensai-vpn'))
import lane_apply as A  # noqa: E402


def sections(lanes):
    def wg(tid,iface,peer):return {'via':iface,'via_type':'wireguard','tunnel_id':str(tid),'group_id':'10004','peer_id':peer,
                                   'profiles':'/etc/vpn_profiles.d/profile%d'%tid}
    def ov(tid,iface,client):return {'via':iface,'via_type':'openvpn','tunnel_id':str(tid),'group_id':'1','client_id':client,
                                     'profiles':'/etc/vpn_profiles.d/profile%d'%tid}
    rows=[('gl_process_vpn','rule_process',{'enabled':'1','from_type':'process_gid','via':'wgclient1'})]
    lane_rows=[]
    for i in range(1,lanes+1):
        filt={'to_type':'domain','to':['lane%d.example'%i,'b%d.example'%i]} if i%2 else {'from_type':'mac','from':['aa:bb:cc:dd:ee:0%d'%i]}
        lane_rows.append(('lane%d_wg'%i,'rule',dict(filt,enabled='1',killswitch='1',**wg(6000+10*i,'wgclient%d'%(i+1),str(100+i)))))
        lane_rows.append(('lane%d_ov'%i,'rule',dict(filt,enabled='0' if i==2 else '1',killswitch='1',**ov(6001+10*i,'ovpnclient%d'%(i+2),str(200+i)))))
    # GL applies the rules in order; the pair's two generic rules stand after every special (lane) rule (native_switch.choose)
    rows+=lane_rows
    rows+=[('pair_wg','rule',dict(enabled='1',killswitch='1',**wg(5841,'wgclient1','3'))),
           ('pair_ov','rule',dict(enabled='1',killswitch='1',**ov(4192,'ovpnclient2','2')))]
    return [[n,t,o] for n,t,o in rows]


def show(rows):
    out=[]
    for name,kind,opts in rows:
        out.append('route_policy.%s=%s'%(name,kind))
        for key in sorted(opts):
            v=opts[key];out.append("route_policy.%s.%s=%s"%(name,key," ".join("'%s'"%x for x in v) if isinstance(v,list) else "'%s'"%v))
    return '\n'.join(out)+'\n'


class Router:
    """committed + staged route_policy and network; fail / die: the exec call number that fails / at which the process dies."""
    def __init__(self,rows):
        self.committed=copy.deepcopy(rows);self.staged=None;self.applied=copy.deepcopy(rows);self.calls=0;self.die=None;self.fail=None
        self.net={};self.net_staged=None
    def rows(self):return self.staged if self.staged is not None else self.committed
    def nets(self):return self.net_staged if self.net_staged is not None else self.net
    def exec(self,argv,seconds):
        self.calls+=1
        if self.die is not None and self.calls>=self.die:raise SystemExit('died')
        if self.fail is not None and self.calls==self.fail:return 1,''
        if argv==['uci','-q','-X','show','route_policy']:return 0,show(self.committed)
        if argv[:2]==['uci','reorder']:
            name,index=argv[2][len('route_policy.'):].split('=');rows=copy.deepcopy(self.rows())
            row=next(r for r in rows if r[0]==name);rows.remove(row);rows.insert(int(index),row);self.staged=rows;return 0,''
        if argv[:2]==['uci','set'] and argv[2].startswith('network.'):
            path,value=argv[2].split('=',1);_,name,key=path.split('.');net=copy.deepcopy(self.nets())
            net.setdefault(name,{})[key]=value;self.net_staged=net;return 0,''
        if argv[:2]==['uci','set']:
            path,value=argv[2].split('=',1);_,name,key=path.split('.');rows=copy.deepcopy(self.rows())
            next(r for r in rows if r[0]==name)[2][key]=value;self.staged=rows;return 0,''
        if argv[:3]==['uci','-q','delete']:
            _,name,key=argv[3].split('.');rows=copy.deepcopy(self.rows());next(r for r in rows if r[0]==name)[2].pop(key,None)
            self.staged=rows;return 0,''
        if argv==['uci','commit','route_policy']:
            if self.staged is not None:self.committed=self.staged;self.staged=None
            return 0,''
        if argv==['uci','commit','network']:
            if self.net_staged is not None:self.net=self.net_staged;self.net_staged=None
            return 0,''
        if argv==A.APPLY:self.applied=copy.deepcopy(self.committed);return 0,''
        if argv[:2]==['sh','-c'] or argv[0] in ('ifdown','ifup'):return 0,''
        return 1,''


def io_of(router,files):
    return {'runtime':'/run','exec':router.exec,'read':files.get,'write':lambda p,t:files.__setitem__(p,t) is None}


def row_of(kind,lane):
    """The dispatcher's hand-off for lane `lane` of the fixture: jump (protocol), return (protocol 2 carries, back to
    protocol 1) or a server move inside protocol 1."""
    wg,ov=6000+10*lane,6001+10*lane
    if kind=='protocol':return {'time':1000,'lane_id':wg,'action':'protocol','tunnel_id':wg,'to_tunnel_id':ov,'from':None,'to':None}
    if kind=='return':return {'time':1000,'lane_id':wg,'action':'return','tunnel_id':ov,'to_tunnel_id':wg,'from':None,'to':None}
    return {'time':1000,'lane_id':wg,'action':'server','tunnel_id':wg,'to_tunnel_id':None,'from':'10004_%d'%(100+lane),'to':'10004_999'}


def start_rows(lanes,lane,kind):
    rows=sections(lanes)
    if kind=='return':  # protocol 2 stands first after a verified jump
        rows=copy.deepcopy(rows);names=[r[0] for r in rows]
        ov=rows.pop(names.index('lane%d_ov'%lane));ov[2]['enabled']='1';rows.insert(names.index('lane%d_wg'%lane),ov)
    return rows


def server_only(before,after,section):
    """A server move: only client_id/peer_id/group_id of the one rule differ; every filter and every other rule is unchanged."""
    b={r[0]:r for r in before};a={r[0]:r for r in after}
    if [r[0] for r in before]!=[r[0] for r in after]:return False
    for name in b:
        if A.filter_of(b[name][2])!=A.filter_of(a[name][2]):return False
        old={k:v for k,v in b[name][2].items() if name!=section or k not in ('client_id','peer_id','group_id')}
        new={k:v for k,v in a[name][2].items() if name!=section or k not in ('client_id','peer_id','group_id')}
        if old!=new or b[name][1]!=a[name][1]:return False
    return True


def scenario(lanes,lane,kind,mode,at):
    """kind: protocol | return | server; mode: ok | fail | verify-fail | crash | cut; at: the exec call number of the fault."""
    rows=start_rows(lanes,lane,kind);before=show(rows)
    router=Router(rows);files={}
    plan=A.plan_for(before,row_of(kind,lane))
    if plan['code'] is not None:return before,before,plan,None,router,{}
    rec=A.record(plan['kind'],6000+10*lane,plan['plan'],1000)
    router.calls=0
    if mode=='fail':router.fail=at
    if mode in ('crash','cut'):router.die=at
    try:A.run(io_of(router,files),rec,lambda:mode!='verify-fail')
    except SystemExit:
        if mode=='cut':router.staged=None;router.net_staged=None  # a power cut loses the staged (uncommitted) uci changes
        router.die=None
        journal=json.loads(files.get('/run/'+A.JOURNAL,'null'))
        A.resume(io_of(router,files),journal)
    final=json.loads(files.get('/run/'+A.JOURNAL,'null'))
    return before,show(router.committed),plan,final,router,router.net


def check(lanes_max=3):
    problems=[];runs=0
    for lanes in range(1,lanes_max+1):
        for lane in range(1,lanes+1):
            for kind in ('protocol','return','server'):
                planned=None
                for mode in ('ok','fail','verify-fail','crash','cut'):
                    for at in (range(1,22) if mode in ('fail','crash','cut') else (0,)):
                        before,after,plan,final,router,net=scenario(lanes,lane,kind,mode,at);runs+=1
                        if plan['code'] is not None:problems.append(('plan refused',lanes,lane,kind,plan['code']));break
                        if kind=='server':
                            if not server_only(start_rows(lanes,lane,kind),router.committed,plan['lane'][0]):problems.append(('A1 server move touched more',lanes,lane,mode,at))
                        elif not A.filter_guard(before,after,plan['lane']):problems.append(('A1 filter/other rule',lanes,lane,kind,mode,at))
                        if mode=='ok':planned=after
                        done=isinstance(final,dict) and final.get('phase')=='DONE'
                        if after!=before and not (done and after==planned):problems.append(('A2 mixed or unverified state',lanes,lane,kind,mode,at,final and final.get('phase')))
                        if kind=='server' and not done and net and any(v.get('config') not in (None,'peer_%d'%(100+lane)) for v in net.values()):
                            problems.append(('A2 network not restored',lanes,lane,mode,at,net))
                        if isinstance(final,dict) and A.pending(final) and final.get('phase')!='FAILED':problems.append(('A3 record left open',lanes,lane,kind,mode,at))
                        for name,kind_,opts in router.committed:
                            if kind_=='rule' and opts.get('enabled')=='1' and opts.get('killswitch')!='1':problems.append(('A4 kill switch',name))
                if planned is None or planned==show(start_rows(lanes,lane,kind)):problems.append(('plan did nothing',lanes,lane,kind))
    return runs,problems


def session(order,roles_extra=None):
    roles={'source_rule':'s','target_rule':'t','generic_rules':['s','t'],'direction':'first','source_id':'wireguard:peer_3','target_id':'openvpn:1_2'}
    roles.update(roles_extra or {})
    return {'id':'x','order':list(order),'policy_hash':'a'*64,'policy_roles':roles,
            'selected_policy':{'role':'source','order':list(order),'hash':'a'*64,'since':5}}


def cases():
    out={'note':'Generated by tools/formal/lanes_apply_check.py --write-cases; shared by tests/test_lane_apply.py and tests/lua/test_lane_apply.lua.',
         'order':[],'plan':[],'guard':[],'run':[],'request':[],'plan_for':[],'delta':[],'rebind':[],'journal_context':[],'backoff':[],'fold':[]}
    for lanes in (1,2,3):
        text=show(sections(lanes))
        out['order'].append({'text':text,'expect':A.rule_order(text)})
        for lane in range(1,lanes+1):
            out['plan'].append({'text':text,'first':'lane%d_wg'%lane,'second':'lane%d_ov'%lane,'expect':A.jump_plan(text,'lane%d_wg'%lane,'lane%d_ov'%lane)})
    text=show(sections(2))
    out['plan'].append({'text':text,'first':'lane1_ov','second':'lane1_wg','expect':A.jump_plan(text,'lane1_ov','lane1_wg')})
    out['plan'].append({'text':text,'first':'lane1_wg','second':'nope','expect':A.jump_plan(text,'lane1_wg','nope')})
    rows=sections(2)
    def edited(fn):
        r=copy.deepcopy(rows);fn(r);return show(r)
    moved=['lane1_wg','lane1_ov']
    for name,after in (('only the order of the two lane rules',edited(lambda r:r.insert(r.index(r[1]),r.pop(2)))),
                       ('enable flag of a moved rule',edited(lambda r:r[2][2].__setitem__('enabled','0'))),
                       ('a filter changed',edited(lambda r:r[1][2].__setitem__('to',['other.example']))),
                       ('another rule touched',edited(lambda r:r[5][2].__setitem__('enabled','0'))),
                       ('another rule moved',edited(lambda r:r.insert(5,r.pop(6)))),
                       ('a rule removed',edited(lambda r:r.pop(4)))):
        out['guard'].append({'name':name,'before':show(rows),'after':after,'moved':moved,'expect':A.filter_guard(show(rows),after,moved)})
    for mode,rcs,verified in (('ok',[],True),('step fails',[0,1],True),('verify fails',[],False),('rollback fails too',[0,1,0,1],True),
                              ('owner request aborts the verification',[],A.ABORTED),('lane profile unknown',[],A.UNKNOWN)):
        plan=A.jump_plan(text,'lane1_wg','lane1_ov');rec=A.record('jump',6010,plan,1000)
        log=[];files={};queue=list(rcs)
        def ex(argv,seconds,log=log,queue=queue):log.append(argv);return (queue.pop(0) if queue else 0),''
        res=A.run({'runtime':'/run','exec':ex,'read':files.get,'write':lambda p,t,files=files:files.__setitem__(p,t) is None},rec,lambda v=verified:v)
        out['run'].append({'name':mode,'record':rec,'rcs':rcs,'verified':verified,'expect':res,'expect_exec':log})
    for phase in ('PLANNED','APPLYING','VERIFYING','ROLLING-BACK','DONE','ROLLED-BACK','FAILED','REFUSED'):
        plan=A.jump_plan(text,'lane1_wg','lane1_ov');rec=dict(A.record('jump',6010,plan,1000),phase=phase)
        log=[];files={}
        res=A.resume({'runtime':'/run','exec':lambda a,s,log=log:(log.append(a),(0,''))[1],'read':files.get,
                      'write':lambda p,t,files=files:files.__setitem__(p,t) is None},rec)
        out['run'].append({'name':'resume '+phase,'resume':True,'record':rec,'expect':res,'expect_exec':log,'pending':A.pending(rec)})
    # step 3b part 2: the hand-off
    on={'lanes':True,'lanes_auto':'6010'}
    decisions=[('protocol',{'action':'protocol','reason':'protocol','lane_id':6010,'tunnel_id':6010,'to_tunnel_id':6011,'from':None,'to':None,'execute':True}),
               ('server',{'action':'server','reason':'server','lane_id':6010,'tunnel_id':6010,'to_tunnel_id':None,'from':'10004_101','to':'10004_999','execute':True}),
               ('dry decision',{'action':'server','reason':'server','lane_id':6010,'tunnel_id':6010,'to_tunnel_id':None,'from':'10004_101','to':'10004_999','execute':False}),
               ('wait',{'action':'wait','reason':'budget','lane_id':6010,'execute':False})]
    for name,d in decisions:
        out['request'].append({'name':name,'decision':d,'now':1000.5,'expect':A.request(d,1000.5)})
    good=A.request(decisions[0][1],1000.5);server=A.request(decisions[1][1],1000.5)
    for name,row,now,settings in (('fresh jump',good,1050,on),('fresh server move',server,1050,on),('too old',good,1000.5+A.REQUEST_AGE+1,on),
                                  ('from the future',good,999,on),('lanes off',good,1050,dict(on,lanes=False)),('another lane',good,1050,dict(on,lanes_auto='6020')),
                                  ('no lane chosen',good,1050,dict(on,lanes_auto='')),('same tunnel',dict(good,to_tunnel_id=6010),1050,on),
                                  ('server without from',dict(server,**{'from':None}),1050,on),('unknown action',dict(good,action='jump'),1050,on),
                                  ('not a row',None,1050,on)):
        out['request'].append({'name':name,'row':row,'now':now,'settings':settings,'valid':A.request_valid(row,now,settings)})
    # the plan on the live rules
    for lanes,lane,kind in ((1,1,'protocol'),(2,2,'protocol'),(2,1,'return'),(3,3,'server'),(2,1,'server')):
        text=show(start_rows(lanes,lane,kind));row=row_of(kind,lane)
        out['plan_for'].append({'name':'%s lane %d of %d'%(kind,lane,lanes),'text':text,'row':row,'expect':A.plan_for(text,row)})
    text=show(sections(2))
    for name,row in (('stale server',dict(row_of('server',1),**{'from':'10004_555'})),('gone tunnel',dict(row_of('protocol',1),to_tunnel_id=7777)),
                     ('not one lane (another filter)',dict(row_of('protocol',1),to_tunnel_id=6021)),
                     ('already first',row_of('protocol',1))):
        t=show(start_rows(2,1,'return')) if name=='already first' else text
        out['plan_for'].append({'name':name,'text':t,'row':row,'expect':A.plan_for(t,row)})
    # L2: GL's per-tunnel target lists (two tunnels of one lane keep the same targets in their own list files)
    def glist(n):return {'to':'dst_net%d'%n,'to_type':'ipset','to_manual':'1','to_list_external':'/etc/domain_mac_list/dst_net%d'%n}
    gl_rows=[[n,k,dict({kk:v for kk,v in o.items() if kk not in ('to','to_type')},**glist(o['tunnel_id'] if isinstance(o.get('tunnel_id'),int) else int(o['tunnel_id'])))
              if n in ('lane1_wg','lane1_ov') else o] for n,k,o in sections(1)]
    gl_text=show(gl_rows);gl_row=row_of('protocol',1)
    same_a='10.0.0.1\n10.0.0.2\n10.0.0.3\n';same_b='  10.0.0.3 \n\n10.0.0.1\r\n10.0.0.2\n10.0.0.2\n'
    for name,lists in (('GL lists: same content, one lane',{'/etc/domain_mac_list/dst_net6010':same_a,'/etc/domain_mac_list/dst_net6011':same_b}),
                       ('GL lists: different content, two lanes',{'/etc/domain_mac_list/dst_net6010':same_a,'/etc/domain_mac_list/dst_net6011':same_a+'10.0.0.4\n'}),
                       ('GL lists: one unreadable, fail closed',{'/etc/domain_mac_list/dst_net6010':same_a}),
                       ('GL lists: both empty, fail closed',{'/etc/domain_mac_list/dst_net6010':'\n','/etc/domain_mac_list/dst_net6011':' \n'}),
                       ('GL lists: not given, fail closed',None)):
        out['plan_for'].append({'name':name,'text':gl_text,'row':gl_row,'lists':lists,'expect':A.plan_for(gl_text,gl_row,lists)})
    # the order delta and the session re-bind
    base=[['global','global'],['cfg1','a_lane1wg'],['cfg2','a_lane1ov'],['cfg5','s'],['cfg6','t']]
    jumped=[['global','global'],['cfg2','a_lane1ov_on'],['cfg1','a_lane1wg'],['cfg5','s'],['cfg6','t']]
    moved=[['global','global'],['cfg1','a_lane1wg_new'],['cfg2','a_lane1ov'],['cfg5','s'],['cfg6','t']]
    for name,before,after,lane,kind in (('jump: protocol 2 first and enabled (renamed)',base,jumped,['cfg1','cfg2'],'protocol'),
                                        ('return of the jump',jumped,[['global','global'],['cfg1','a_lane1wg'],['cfg2','a_lane1ov_on'],['cfg5','s'],['cfg6','t']],['cfg2','cfg1'],'return'),
                                        ('server move renames in place',base,moved,['cfg1'],'server'),
                                        ('a pair rule moved too',base,[['global','global'],['cfg2','a_lane1ov'],['cfg1','a_lane1wg'],['cfg6','t'],['cfg5','s']],['cfg1','cfg2'],'protocol'),
                                        ('another rule renamed',base,[['global','global'],['cfg2','a_lane1ov'],['cfg1','a_lane1wg'],['cfg5','s2'],['cfg6','t']],['cfg1','cfg2'],'protocol'),
                                        ('server move that also moved',base,[['global','global'],['cfg2','a_lane1ov'],['cfg1','a_lane1wg_new'],['cfg5','s'],['cfg6','t']],['cfg1'],'server'),
                                        ('a section removed',base,base[:-1]+[['cfg7','u']],['cfg1','cfg2'],'protocol')):
        d=A.delta(before,after,lane,kind)
        out['delta'].append({'name':name,'before':before,'after':after,'lane':lane,'kind':kind,'expect':d,
                             'transform':A.transform([x[1] for x in before],d) if d else None})
    order=[x[1] for x in base];live=[x[1] for x in jumped]
    d=A.delta(base,jumped,['cfg1','cfg2'],'protocol')
    rolled={'phase':'ROLLED-BACK','tx':'1'*32,'hash':'a'*64,'before':list(order),'after':['global','a_lane1wg','a_lane1ov','t','s'],
            'restored_order':list(order),'restore_order_step':{'before':['global','a_lane1wg','a_lane1ov','t','s'],'after':list(order)},
            'pair_transition':{'session_order':list(order),'primary_order':list(order),'source_rule':'s','target_rule':'t'}}
    def attempt(state,journal,live_order,live_hash,dd):
        try:value,renamed=A.rebind(state,journal,live_order,live_hash,dd);return {'state':value,'journal':renamed,'error':None}
        except ValueError as error:return {'state':None,'journal':None,'error':str(error)}
    for name,state,journal,live_order,dd in (('rest, no journal',session(order),{},live,d),('rest, finished journal',session(order),rolled,live,d),
                                             ('open journal refused',session(order),dict(rolled,phase='COMMITTED'),live,d),
                                             ('live order not explained',session(order),{},list(reversed(live)),d),
                                             ('a lane id is a pair rule',session(order,{'generic_rules':['s','t','a_lane1ov_on']}),{},live,d),
                                             ('server move',session(order),rolled,[x[1] for x in moved],A.delta(base,moved,['cfg1'],'server'))):
        out['rebind'].append({'name':name,'state':state,'journal':journal,'live_order':live_order,'live_hash':'b'*64,'delta':dd,
                              'expect':attempt(state,journal,live_order,'b'*64,dd)})
    # a12-65 (A-DESIGN §4.3): a server move is re-bound also on the reserve (COMMITTED / HELD-ON-RESERVE) and at rest with
    # the two pair rules swapped (hold_reserve); the session order stays its own (renamed), never the live one (Nano F1)
    sd=A.delta(base,moved,['cfg1'],'server');swapped_live=['global','a_lane1wg_new','a_lane1ov','t','s']
    committed={'phase':'COMMITTED','tx':'2'*32,'hash':'a'*64,'before':list(order),'after':['global','a_lane1wg','a_lane1ov','t','s'],
               'pair_transition':{'session_order':list(order),'primary_order':list(order),'source_rule':'s','target_rule':'t'}}
    for name,state,journal,live_order,dd in (('a12-65 server move on the reserve, journal COMMITTED',session(order),committed,swapped_live,sd),
                                             ('a12-65 server move on the reserve, journal HELD-ON-RESERVE',session(order),dict(committed,phase='HELD-ON-RESERVE'),swapped_live,sd),
                                             ('a12-65 server move at rest, the pair rules swapped (hold_reserve)',session(order),{},swapped_live,sd),
                                             ('a12-65 server move at rest, a closed journal, the pair rules swapped',session(order),rolled,swapped_live,sd),
                                             ('a12-65 server move on the reserve, the live order not explained',session(order),committed,list(reversed(swapped_live)),sd),
                                             ('a12-65 a protocol jump on the reserve is still refused',session(order),committed,live,d),
                                             ('a12-65 server move, journal APPLYING: refused',session(order),dict(committed,phase='APPLYING'),swapped_live,sd)):
        out['rebind'].append({'name':name,'state':state,'journal':journal,'live_order':live_order,'live_hash':'b'*64,'delta':dd,
                              'expect':attempt(state,journal,live_order,'b'*64,dd)})
    # a12-65: the repair hand-off (any lane while the repair is on), its plan on the live rules, the verification verdict
    rd=dict(decisions[1][1],reason='repair',lane_id=6030,tunnel_id=6030,**{'from':'10004_103'})
    out['request'].append({'name':'a12-65 repair decision: the reason travels','decision':rd,'now':1000.5,'expect':A.request(rd,1000.5)})
    rrow=A.request(rd,1000.5)
    for name,settings in (('a12-65 repair of a lane not chosen, repair on',on),('a12-65 repair, lanes_auto empty',dict(on,lanes_auto='')),
                          ('a12-65 repair, lanes_auto out of date (7749)',dict(on,lanes_auto='7749')),
                          ('a12-65 repair, option lane_server_repair off',dict(on,lane_server_repair=False)),
                          ('a12-65 repair, option lanes off',dict(on,lanes=False))):
        out['request'].append({'name':name,'row':rrow,'now':1050,'settings':settings,'valid':A.request_valid(rrow,1050,settings)})
    out['request'].append({'name':'a12-65 a plain server move of a lane not chosen stays invalid','row':dict(rrow,reason='server'),'now':1050,'settings':on,
                           'valid':A.request_valid(dict(rrow,reason='server'),1050,on)})
    text3=show(sections(3));rp=dict(row_of('server',3),reason='repair')
    killed=[[n,k,dict(o,killswitch='0') if n=='lane3_wg' else o] for n,k,o in sections(3)]
    for name,t,row,pair in (('a12-65 repair move of lane 3',text3,rp,['wgclient1','ovpnclient2']),
                            ('a12-65 repair move on a pair interface: refused',text3,rp,['wgclient4','ovpnclient2']),
                            ('a12-65 repair move of a rule without the kill switch: refused',show(killed),rp,['wgclient1','ovpnclient2']),
                            ('a12-65 repair move of the all-traffic pair rule: refused',text3,dict(rp,tunnel_id=5841,lane_id=5841,**{'from':'10004_3'}),[])):
        out['plan_for'].append({'name':name,'text':t,'row':row,'pair':pair,'expect':A.plan_for(t,row,None,pair)})
    rec=dict(A.record('server',6030,{'steps':[],'undo':[]},1000),phase='VERIFYING',verify_async=True,changed_at=1000.5,
             verify_deadline=1060.5,handshake_deadline=1020.5,interface='wgclient4',protocol='wireguard')
    ok_row={'interface':'wgclient4','time':1010,'code':None};old_row={'interface':'wgclient4','time':1004,'code':None}
    bad_row={'interface':'wgclient4','time':1030,'code':'VPN-001'};other={'interface':'wgclient2','time':1030,'code':None}
    out['verify']=[]
    for name,r,rows,hs,now in (('a good check row after the change: done',rec,[ok_row],True,1012),
                               ('a good row inside the settle time does not count',rec,[old_row],True,1012),
                               ('a failing row: wait',rec,[bad_row],True,1031),('another interface: wait',rec,[other],True,1031),
                               ('wireguard without a handshake at the deadline: no-handshake',rec,[bad_row],False,1020.5),
                               ('wireguard with a handshake: wait past the handshake deadline',rec,[bad_row],True,1030),
                               ('no good row at the deadline: timeout',rec,[bad_row],True,1060.5),
                               ('openvpn has no handshake deadline',dict(rec,protocol='openvpn',interface='ovpnclient5',handshake_deadline=None),[],None,1030),
                               ('Nano X2: openvpn without any fresh check row waits past 60 s (slow monitor cadence)',dict(rec,protocol='openvpn',interface='ovpnclient5',handshake_deadline=None),[],None,1061),
                               ('Nano X2: openvpn with a fresh failing row at the deadline: timeout',dict(rec,protocol='openvpn',interface='ovpnclient5',handshake_deadline=None),
                                [{'interface':'ovpnclient5','time':1040,'code':'VPN-001'}],None,1061),
                               ('Nano X2: no row at all until the hard limit: timeout',dict(rec,protocol='openvpn',interface='ovpnclient5',handshake_deadline=None),[],None,1000.5+A.VERIFY_MAX),
                               ('not an async record',dict(rec,verify_async=False),[ok_row],True,1012),
                               ('rolling back already',dict(rec,phase='ROLLING-BACK'),[ok_row],True,1012)):
        verdict=A.verify_verdict(r,rows,hs,now)
        out['verify'].append({'name':name,'record':r,'rows':rows,'handshake':hs,'now':now,'expect':verdict,'finish':A.verify_finish(r,verdict,now)})
    for mode,rcs in (('a12-65 async apply ok',[]),('a12-65 async apply: the first step fails',[1])):
        plan=A.plan_for(text3,rp,None,['wgclient1','ovpnclient2'])['plan'];rec=A.record('server',6030,plan,1000,{'verify_async':False})
        log=[];files={};queue=list(rcs)
        def ex(argv,seconds,log=log,queue=queue):log.append(argv);return (queue.pop(0) if queue else 0),''
        res=A.apply_async({'runtime':'/run','exec':ex,'read':files.get,'write':lambda p,t,files=files:files.__setitem__(p,t) is None},rec,1000.5,True)
        out['run'].append({'name':mode,'async':True,'record':rec,'rcs':rcs,'now':1000.5,'expect':res,'expect_exec':log})
    for name,rec,lane_id,now in (('no journal',None,6010,2000),
                                 ('done jump',{'phase':'DONE','lane_id':6010,'kind':'protocol','times':[1500,1990,900],'carrying':None,'carrying_after':2},6010,2000),
                                 ('done return',{'phase':'DONE','lane_id':6010,'kind':'return','times':[1999],'carrying':2,'carrying_after':1},6010,2000),
                                 ('rolled back after a jump',{'phase':'ROLLED-BACK','lane_id':6010,'kind':'return','times':[1999],'carrying':2,'carrying_after':1},6010,2000),
                                 ('another lane',{'phase':'DONE','lane_id':6020,'kind':'protocol','times':[],'carrying':None,'carrying_after':2},6010,2000),
                                 ('open record',{'phase':'VERIFYING','lane_id':6010,'kind':'server','times':[1999.5],'carrying':1,'carrying_after':1},6010,2000),
                                 ('failed record',{'phase':'FAILED','lane_id':6010,'kind':'server','times':[],'carrying':None,'carrying_after':None},6010,2000),
                                 ('back-off after an unknown profile',{'phase':'REFUSED','lane_id':6010,'kind':'protocol','times':[1990],'carrying':None,'carrying_after':None,
                                                                       'note':A.UNKNOWN,'backoff':300,'retry_after':2290},6010,2000)):
        out['journal_context'].append({'name':name,'record':rec,'lane_id':lane_id,'now':now,'expect':A.journal_context(rec,lane_id,now),
                                       'times_after':A.times_after(rec,now)})
    for name,previous,note,now in (('first unknown',None,A.UNKNOWN,1000),('doubled',{'lane_id':6010,'note':A.UNKNOWN,'backoff':300},A.UNKNOWN,1000),
                                   ('bounded',{'lane_id':6010,'note':A.UNKNOWN,'backoff':3600},A.UNKNOWN,1000),
                                   ('another lane starts again',{'lane_id':6020,'note':A.UNKNOWN,'backoff':1200},A.UNKNOWN,1000),
                                   ('owner abort: no pause',None,A.ABORTED,1000),
                                   # a12-54: a failed verification pauses the lane too (it flapped apply -> rollback up to the shared budget)
                                   ('first failed verification',None,A.VERIFY,1000),
                                   ('failed verification doubled',{'lane_id':6010,'note':A.VERIFY,'backoff':300,'backoff_note':A.VERIFY},A.VERIFY,1000),
                                   ('failed verification bounded',{'lane_id':6010,'note':A.VERIFY,'backoff':3600,'backoff_note':A.VERIFY},A.VERIFY,1000),
                                   ('another reason starts again',{'lane_id':6010,'note':A.UNKNOWN,'backoff':1200},A.VERIFY,1000),
                                   ('a verified DONE clears the pause',{'lane_id':6010,'note':A.VERIFY,'backoff':600,'backoff_note':A.VERIFY},None,1000),
                                   ('owner abort after a pause: no pause',{'lane_id':6010,'note':A.VERIFY,'backoff':600,'backoff_note':A.VERIFY},A.ABORTED,1000),
                                   # a12-54 (Nano D1, kept in the generator since a12-65): a named PAIR-LANE-* verification failure pauses too
                                   ('a12-54 named verification failure pauses',None,'PAIR-LANE-VERIFY-TIMEOUT',1000),
                                   ('a12-54 named failure doubles for the same reason',{'backoff':300,'lane_id':6010,'note':'PAIR-LANE-VERIFY-TIMEOUT'},'PAIR-LANE-VERIFY-TIMEOUT',1000),
                                   ('a12-54 owner Stop does not pause',None,A.ABORTED,1000),
                                   ('a12-54 planning refusal does not pause',None,'PAIR-LANE-STALE',1000),
                                   # a12-65: a failed repair is not paused (the next server is tried; rejected + exhausted bound it)
                                   ('a12-65 failed repair: no pause',None,'LANE-SERVER-REPAIR-FAILED',1000),
                                   ('a12-65 new WireGuard server without handshake: no pause',None,'WG-SERVER-NO-HANDSHAKE',1000)):
        out['backoff'].append({'name':name,'previous':previous,'lane_id':6010,'note':note,'now':now,'expect':A.backoff(previous,6010,note,now)})
    # step 4: one journal record at a time, the memory of every lane carried along
    two={'phase':'DONE','lane_id':6020,'kind':'protocol','carrying':1,'carrying_after':2,'note':None,
         'lanes':{'6010':{'carrying':2,'retry_after':5000,'backoff':600},'6030':{'carrying':1}}}
    for name,rec in (('no record',None),('the last record folds in',two),('a refusal with back-off',dict(two,phase='REFUSED',note=A.UNKNOWN,backoff=300,retry_after=4000)),
                     ('a failed verification with back-off',dict(two,phase='ROLLED-BACK',note=A.VERIFY,backoff=300,retry_after=4000)),
                     ('a damaged map',dict(two,lanes={'6010':'x','bad':{'carrying':2}}))):
        out['fold'].append({'name':name,'record':rec,'expect':A.fold(rec),'memory':{str(l):A.lane_memory(rec,l) for l in (6010,6020,6030,6040)},
                            'context':{str(l):A.journal_context(rec,l,4500) for l in (6010,6020)}})
    return out


def main():
    parser=argparse.ArgumentParser(description=__doc__.split('\n')[0]);parser.add_argument('--write-cases',metavar='PATH')
    args=parser.parse_args()
    runs,problems=check()
    for p in problems[:20]:print('LANES-APPLY violation',p)
    if args.write_cases:
        Path(args.write_cases).write_text(json.dumps(cases(),ensure_ascii=True,indent=1,sort_keys=True)+'\n',encoding='utf-8',newline='\n')
    print('LANES-APPLY summary: runs=%d violations=%d'%(runs,len(problems)))
    return 1 if problems else 0


if __name__=='__main__':
    sys.exit(main())
