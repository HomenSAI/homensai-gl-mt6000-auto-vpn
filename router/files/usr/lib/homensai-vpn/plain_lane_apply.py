# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
'''Plain Linux/OpenWrt mode, R31: the executor of the owned lanes (add, remove, resume after a crash, one ladder move, the
Auto pass). The pure planners are twins (plain_lanes, plain_killswitch, plain_owned); this module only runs their steps
through an injected `io`, in the order the plans prove leak-free, with a journal written before every step result.

OFF by default and refused on GL.iNet firmware (plain_owned.gate); the GL mode never imports it.
DEVELOPED, VERIFIED ONLY IN EMULATION (tests/test_plain_lane_apply.py runs it against an emulated router: nft ruleset,
uci, ip rules/routes, power cuts at every step and the boot that follows); NOT TESTED ON A REAL ROUTER; tested on a
customer's request.

io (duck-typed): exec(argv) -> exit code; read(path) -> text|None; write(path, text) -> bool (atomic: temp file, fsync,
rename); snapshot() -> (snap, rules4, rules6, routes4, routes6) of the running router (snap: plain_killswitch.snap_from_json
shape); optional lock() -> bool / unlock(): the RPC lock, taken by the monitor pass. RealIO below is the router's.

Safety rules kept here:
  * the lane record enters the providers file (state 'pending') BEFORE anything is written, so every later render keeps its
    kill switch; a failed or interrupted create leaves the lane 'blocked' (its clients are dropped, never sent to the WAN)
    until the owner removes it;
  * removal needs the owner's confirmation (confirm=True) and is journaled; an unknown journal marker blocks;
  * every nft file is checked (`nft -c -f`) before it replaces the persisted one; a refused check writes nothing;
  * the owner's Stop wins in the Auto pass: nothing is switched.
'''
import json
import os
import re
import subprocess
import time

import plain_killswitch as KS
import plain_lanes as PL
import plain_owned as PO

DOC=KS.DIR+'/providers.json'
JOURNAL=KS.DIR+'/journal.json'
STATE=KS.DIR+'/state.json'
TMP=KS.DIR+'/.check.nft'
CLEAN=KS.DIR+'/.cleanup.nft'
DNSMASQ_RELOAD=['/etc/init.d/dnsmasq','reload']
FIREWALL_RELOAD=['/etc/init.d/firewall','reload']
NET_RELOAD=['ubus','call','network','reload']  # netifd must know the committed hs_L* routes/rules (re-added on ifup)
FAILED='PLAIN-APPLY-FAILED'
CHECK='PLAIN-NFT-CHECK-FAILED'
CONFIRM='PLAIN-LANE-CONFIRM'
UNKNOWN='PLAIN-LANE-UNKNOWN'
NOCT='PLAIN-LANE-NO-CONNTRACK'
CT_PROBE=['conntrack','-V']
# a12-98 (owner decision 27.11.2026, review CRITIC-96 B-05): Auto is off in this release - while the package ships this flag file
# (the same one as auto_control.AUTO_RETIRED_FLAG, VPN-INST-187 / 005-003-187) the plain lanes' Start is refused with AUTO-RETIRED and
# an Auto flag stored earlier does not switch anything (the lanes hold, the kill switch stays). Stop is untouched. Lua twin: M.auto_retired.
AUTO_RETIRED_FLAG='/usr/share/homensai-vpn/auto-retired'
AUTO_RETIRED='AUTO-RETIRED'
def auto_retired(io):
    try:return io.read(AUTO_RETIRED_FLAG) is not None
    except Exception:return False
BUSY_STATES=('pending','blocked','removing')
DOM_EVERY=600


class Failed(Exception):
    def __init__(self,code,part):
        Exception.__init__(self,code)
        self.code=code;self.part=part


def _tolerant(argv):
    '''Steps whose non-zero exit is expected when there is nothing to do: uci -q (delete/del_list of a missing entry),
    ip ... del / flush (iproute2 has no -q: docker OpenWrt 23.05 bench), conntrack (an empty table).'''
    if len(argv)>1 and argv[0]=='uci' and argv[1]=='-q':return True
    if argv[0]=='ip' and ('del' in argv or 'flush' in argv):return True
    return argv[0]=='conntrack'


def _missing(rc):
    '''exec could not start the program (RealIO -1, a shell's 127). Review 12.11.2026 finding 1: never tolerated for conntrack
    - without the flush the offloaded WAN flows of the lane clients (fw4 flow offload forwards them before any hook, also
    before ks_fwd) would live on although the kill switch is loaded.'''
    return rc is None or rc==-1 or rc==127


def run(io,argv):
    rc=io.exec(list(argv))
    if rc!=0 and argv[0]=='conntrack' and _missing(rc):raise Failed(NOCT,'conntrack')
    if rc!=0 and not _tolerant(argv):raise Failed(FAILED,argv[0]+' '+argv[-1])


def run_all(io,steps):
    for argv in steps:run(io,argv)


def write_nft(io,path,text):
    '''Check the text with nft -c, then replace the persisted file (atomic). Nothing is written when the check fails.'''
    if not io.write(TMP,text):raise Failed(FAILED,'write')
    if io.exec(KS.check_argv(TMP))!=0:raise Failed(CHECK,path)
    if not io.write(path,text):raise Failed(FAILED,'write')


def load_doc(io):
    try:
        doc=json.loads(io.read(DOC) or '')
    except ValueError:
        doc=None
    if type(doc) is not dict or doc.get('schema')!=1 or type(doc.get('lanes')) is not list:doc={'schema':1,'lanes':[]}
    return doc


def save_doc(io,doc):
    if not io.write(DOC,json.dumps(doc,ensure_ascii=False,sort_keys=True,indent=1)+'\n'):raise Failed(FAILED,'providers')


def journal(io,op,lane_id,last):
    rec={'op':op,'lane':lane_id,'last':last,'time':int(io.now())}
    if not io.write(JOURNAL,json.dumps(rec,sort_keys=True)+'\n'):raise Failed(FAILED,'journal')


def read_journal(io):
    try:
        rec=json.loads(io.read(JOURNAL) or '')
    except ValueError:
        return None
    return rec if type(rec) is dict else None


def records(doc):
    '''The owner lane records without our state field (the model input).'''
    out=[]
    for r in doc['lanes']:
        r=dict(r);r.pop('state',None);r.pop('servers_seen',None);out.append(r)
    return out


def known_servers(doc,servers):
    '''Live servers over the ones each lane used when added: a disabled/missing channel must not make the whole model
    (and so every remove, keep_ks and boot) fail.'''
    out={}
    for r in doc['lanes']:
        s=r.get('servers_seen') if isinstance(r,dict) else None
        if isinstance(s,dict):
            for k in sorted(s):
                if isinstance(k,str) and isinstance(s[k],dict):out[k]=s[k]
    out.update(servers if isinstance(servers,dict) else {})
    return out


def _set_state(doc,lane_id,state):
    for r in doc['lanes']:
        if r.get('lane_id')==lane_id:r['state']=state


def _state(doc,lane_id):
    for r in doc['lanes']:
        if r.get('lane_id')==lane_id:return r.get('state','active')
    return None


def _dns(m,doc,extra=None):
    '''The DNS render of the ACTIVE lanes (plus `extra`, the lane being added or removed): a pending or blocked lane never
    gets its resolver lines (its clients stay dropped by the kill switch).'''
    return PL.render_dns(dict(m,lanes=[p for p in m['lanes'] if _state(doc,p['id'])=='active' or p['id']==extra]))


def _pins(io,doc,ctx,render):
    '''While lane dnsmasq instances exist, the dhcp sections without option instance are pinned to the main instance (else
    every lane instance would also serve DHCP and fail on port 67 - docker OpenWrt 23.05 bench); unpinned when the last
    lane instance goes. The record is saved before the change.'''
    pins=doc.get('dhcp_pinned')
    if render['instances'] and not isinstance(pins,dict):
        names=[n for n in (ctx.get('dhcp_unpinned') or []) if PL.word_sec(n)]
        doc['dhcp_pinned']={'main':ctx.get('dhcp_main'),'names':names};save_doc(io,doc)
        run_all(io,PL.pin_steps(names,ctx.get('dhcp_main')))
    elif not render['instances'] and isinstance(pins,dict):
        run_all(io,PL.unpin_steps(pins.get('names') or []))
        doc.pop('dhcp_pinned',None);save_doc(io,doc)


def zone_of(m,servers,ctx):
    '''uci argv of our firewall zone for the lane tunnels outside any zone (plain_lanes.zone_steps).'''
    return PL.zone_steps(PL.zone_nets(m,servers,ctx.get('zoned') or []),PL.zone_src(m),ctx.get('fw_fwds') or [])


def _revert_dns(io,doc,servers,ctx,lane_id):
    m,err=model(doc,servers,ctx)
    if err is None:
        new=_dns(m,doc)
        run_all(io,PL.dns_steps(new,_dns(m,doc,lane_id)));_pins(io,doc,ctx,new);run(io,DNSMASQ_RELOAD)


def model(doc,servers,ctx,skip=None):
    lanes=[r for r in records(doc) if r.get('lane_id')!=skip]
    return PL.build(lanes,known_servers(doc,servers),ctx)


def _lane(m,lane_id):
    for p in m['lanes']:
        if p['id']==lane_id:return p
    return None


def _verify(io,m,mode):
    snap,r4,r6,o4,o6=io.snapshot()
    v=KS.verify(snap,r4,r6,o4,o6,m,mode)
    if not v['ok']:raise Failed(v['code'],v['part'])
    return snap


def _sel_off(io,m):
    snap=io.snapshot()[0]
    chains=snap.get('chains') if type(snap.get('chains')) is dict else {}
    for name,rules in KS.sel_rules(m):
        bad=KS._check_chain(name,rules,chains)
        if bad is not None:raise Failed(bad['code'],bad['part'])


def preview(doc,lane,servers,ctx):
    '''What adding `lane` would write, without writing: {ok, error, lane (GL shape), ks, sel, dns, routes} or a refusal.'''
    if type(lane) is dict and any(r.get('lane_id')==lane.get('lane_id') for r in doc['lanes']):
        return {'ok':False,'error':{'code':PL.INV,'lane':lane.get('lane_id'),'part':'lane_id'}}
    # review finding 7: the lanes on file resolve their servers also from servers_seen (a channel disabled later does not
    # refuse every new lane); the new lane only from the live channels
    m,err=PL.build(records(doc)+[lane],known_servers(doc,servers),ctx)
    if err is None:err=PL.build([lane],servers,ctx)[1]
    if err is not None:return {'ok':False,'error':err}
    p=_lane(m,lane.get('lane_id'))
    return {'ok':True,'error':None,'lane':[x for x in PL.project(m) if x['lane_id']==p['id']][0],'ks':KS.render_ks(m),
            'sel':KS.render_sel(m),'dns':PL.dns_flat(PL.render_dns(m)),'routes':PL.route_steps(p)+PL.fw_steps(p)}


def pbr_check(io):
    '''a12-70 item 10: LANES-PBR-CONFLICT or None from io.pbr() (an io without it - an old emulator - has no pbr).'''
    f=getattr(io,'pbr',None)
    return PL.pbr_conflict(f()) if f is not None else None


def add(io,lane,servers,ctx):
    '''Create one lane (ADD_PLAN). -> {done, code, part, lane, step}.'''
    doc=load_doc(io)
    pv=preview(doc,lane,servers,ctx)
    if not pv['ok']:return dict(pv['error'],done=False,step=None)
    pc=pbr_check(io)
    if pc is not None:return dict(pc,done=False,step=None)  # a12-70 item 10: refused before anything is read or written
    lid=lane['lane_id']
    snap,r4,r6,o4,o6=io.snapshot()
    m_old,_=model(doc,servers,ctx)
    m,_=PL.build(records(doc)+[lane],known_servers(doc,servers),ctx)
    clash=PL.check_conflicts(m['lanes'],m['chans'],(r4 or [])+(r6 or []),(o4 or [])+(o6 or []),io.masks())
    if clash is not None:return dict(clash,done=False,step=None)
    p=_lane(m,lid)
    # review finding 1: the conntrack flush right after the kill switch load is what ends the offloaded WAN flows of the
    # lane clients; without the program the lane is refused before anything is written (never a blocked half lane)
    if _missing(io.exec(list(CT_PROBE))):return {'done':False,'code':NOCT,'part':'conntrack','lane':lid,'step':None}
    journal(io,'add',lid,'intent')  # first the journal, then the record: a cut between them leaves nothing to undo
    # review finding 7: the servers this lane resolved now, so a channel disabled or deleted later cannot make the model of
    # every lane fail (remove, keep_ks, boot, tick); moves still use only the live servers
    seen={sid:servers[sid] for row in p['chain'] for sid in row['servers'] if isinstance(servers.get(sid),dict)}
    doc['lanes'].append(dict(lane,state='pending',servers_seen=seen))
    save_doc(io,doc)
    step=None
    try:
        for s in KS.ADD_PLAN:
            step=s['step']
            if step=='persist':
                write_nft(io,KS.KS_FILE,KS.render_ks(m))
                write_nft(io,KS.DOM_FILE,KS.render_dom(m,snap))
                run_all(io,KS.include_steps()+PL.route_steps(p)+PL.fw_steps(p)+zone_of(m,servers,ctx))
            elif step=='apply_ks':
                # review finding 1: the flush comes right after the kill switch load (offloaded WAN flows of the lane
                # clients end here), not only after the selector - a later failed step must not leave them alive
                run(io,['nft','-f',KS.KS_FILE]);run_all(io,KS.flush_steps())
                # review finding 2: netifd learns the committed hs_L* rules/routes - only after the KS is loaded, a
                # failing reload must not leave a 'blocked' lane outside the running kill switch
                run_all(io,[NET_RELOAD]+PL.runtime_cmds(p));run(io,FIREWALL_RELOAD)
            elif step=='verify_ks':_verify(io,m,'ks')
            elif step=='persist_sel':write_nft(io,KS.SEL_FILE,KS.render_sel(m))
            elif step=='apply_sel':run(io,['nft','-f',KS.SEL_FILE])
            elif step=='verify_full':_verify(io,m,'full')
            elif step=='flush_ct':run_all(io,KS.flush_steps())
            elif step=='persist_dns':
                new=_dns(m,doc,lid);run_all(io,PL.dns_steps(new,_dns(m_old,doc) if m_old else None));_pins(io,doc,ctx,new)
            elif step=='apply_dns':run(io,DNSMASQ_RELOAD)
            elif step=='done':
                _set_state(doc,lid,'active');save_doc(io,doc)
            journal(io,'add',lid,s['journal'])
    except Failed as e:
        _set_state(doc,lid,'blocked')
        try:
            save_doc(io,doc)
            if step in ('persist_dns','apply_dns','done'):_revert_dns(io,doc,servers,ctx,lid)
        except Failed:
            pass
        return {'done':False,'code':e.code,'part':e.part,'lane':lid,'step':step,'blocked':True}
    return {'done':True,'code':None,'part':None,'lane':lid,'step':'done'}


def _remove_steps(io,doc,lane_id,servers,ctx,start):
    '''REMOVE_PLAN from step `start` on (the first step after the last journaled one).'''
    m_old,err=model(doc,servers,ctx)
    m_new,err2=model(doc,servers,ctx,skip=lane_id)
    if err is not None or err2 is not None:raise Failed((err or err2)['code'],(err or err2)['part'])
    p=_lane(m_old,lane_id)
    n=PL.lane_num(lane_id)
    names=[s['step'] for s in KS.REMOVE_PLAN]
    for s in KS.REMOVE_PLAN[names.index(start):]:
        step=s['step']
        if step=='persist_sel':write_nft(io,KS.SEL_FILE,KS.render_sel(m_new))
        elif step=='apply_sel':run(io,['nft','-f',KS.SEL_FILE])
        elif step=='verify_sel_off':_sel_off(io,m_new)
        elif step=='dns_off':
            new=_dns(m_new,doc);run_all(io,PL.dns_steps(new,_dns(m_old,doc,lane_id)));_pins(io,doc,ctx,new);run(io,DNSMASQ_RELOAD)
        elif step=='rt_off':
            if p is not None:run_all(io,PL.runtime_remove_cmds(p))
            run_all(io,PL.remove_steps(n)+[NET_RELOAD])
        elif step=='removed':
            doc['lanes']=[r for r in doc['lanes'] if r.get('lane_id')!=lane_id];save_doc(io,doc)
        elif step=='persist_ks':
            write_nft(io,KS.KS_FILE,KS.render_ks(m_new));write_nft(io,KS.DOM_FILE,KS.render_dom(m_new,io.snapshot()[0]))
        elif step=='apply_ks':
            run_all(io,zone_of(m_new,servers,ctx));run(io,['nft','-f',KS.KS_FILE]);run(io,FIREWALL_RELOAD)
            if io.write(CLEAN,KS.render_cleanup([n])):io.exec(['nft','-f',CLEAN])
        journal(io,'remove',lane_id,s['journal'])
        if step=='removed':
            # after 'removed' the lane is gone from the providers file: the rest builds from what is left
            m_old=m_new


def remove(io,lane_id,servers,ctx,confirm):
    '''Remove one lane (REMOVE_PLAN) after the owner's confirmation. -> {done, code, part, lane, step}.'''
    if confirm is not True:return {'done':False,'code':CONFIRM,'part':'confirm','lane':lane_id,'step':None}
    doc=load_doc(io)
    if not any(r.get('lane_id')==lane_id for r in doc['lanes']):
        # review finding 6: a removal that failed after 'removed' (record gone, the KS still holding the lane) is finished
        # from its journal instead of PLAIN-LANE-UNKNOWN until the next boot
        rec=read_journal(io)
        steps=KS.remove_resume(rec.get('last')) if rec is not None and rec.get('op')=='remove' and rec.get('lane')==lane_id else []
        if steps and steps!=list(KS.BLOCKED) and 'removed' not in steps:
            try:
                _remove_steps(io,doc,lane_id,servers,ctx,steps[0])
            except Failed as e:
                return {'done':False,'code':e.code,'part':e.part,'lane':lane_id,'step':None,'blocked':True}
            return {'done':True,'code':None,'part':None,'lane':lane_id,'step':'cleaned'}
        return {'done':False,'code':UNKNOWN,'part':'lane_id','lane':lane_id,'step':None}
    try:
        journal(io,'remove',lane_id,'remove-intent')  # the owner's confirmation, before any change
        _set_state(doc,lane_id,'removing');save_doc(io,doc)
        _remove_steps(io,doc,lane_id,servers,ctx,'persist_sel')
    except Failed as e:
        return {'done':False,'code':e.code,'part':e.part,'lane':lane_id,'step':None,'blocked':True}
    return {'done':True,'code':None,'part':None,'lane':lane_id,'step':'cleaned'}


def _keep_ks(io,doc,servers,ctx,lid):
    '''Block one lane: its DNS lines are taken back and the kill switch of every lane on file (this one included) is
    persisted, included and loaded again - a cut before the include or the first load would leave nothing to keep.'''
    _set_state(doc,lid,'blocked');save_doc(io,doc)
    _revert_dns(io,doc,servers,ctx,lid)
    m,err=model(doc,servers,ctx)
    if err is not None:return
    snap=io.snapshot()[0]
    write_nft(io,KS.KS_FILE,KS.render_ks(m))
    # fail-closed first: the lane is in the running kill switch and its old (offloaded) WAN flows are gone BEFORE any
    # uci/netifd step that can fail - a failed resume is given up after RESUME_TRIES passes
    run(io,['nft','-f',KS.KS_FILE]);run_all(io,KS.flush_steps())
    write_nft(io,KS.DOM_FILE,KS.render_dom(m,snap))
    run_all(io,KS.include_steps()+zone_of(m,servers,ctx))
    p=_lane(m,lid)
    if p is not None:run_all(io,PL.route_steps(p)+PL.fw_steps(p)+[NET_RELOAD]+PL.runtime_cmds(p))


def resume(io,servers,ctx):
    '''At start-up: finish or block what a crash interrupted. -> {action, lane, steps}. A lane left 'pending' or
    'removing' without a journal for it is blocked as well (fail-closed).'''
    rec=read_journal(io)
    out={'action':'none','lane':None,'steps':[]}
    doc=load_doc(io)
    if rec is not None and rec.get('last') not in ('done','cleaned','blocked'):
        lid=rec.get('lane')
        if rec.get('op')=='remove':
            steps=KS.remove_resume(rec.get('last'))
            if steps and steps!=list(KS.BLOCKED) and 'removed' in steps:
                # before 'removed' every step is idempotent: after a boot the selector file is loaded again from the start
                # of the plan (the boot loads only the kill switch), so verify_sel_off sees what it checks
                steps=[x['step'] for x in KS.REMOVE_PLAN][1:]
            if steps==list(KS.BLOCKED):
                if _state(doc,lid) is not None:_keep_ks(io,doc,servers,ctx,lid)
                journal(io,'remove',lid,'blocked')
                out={'action':'blocked','lane':lid,'steps':steps}
            else:
                if steps:_remove_steps(io,doc,lid,servers,ctx,steps[0])
                out={'action':'removed','lane':lid,'steps':steps}
        else:
            steps=KS.add_resume(rec.get('last'))
            if steps:
                if _state(doc,lid) is not None:_keep_ks(io,doc,servers,ctx,lid)
                journal(io,'add',lid,'blocked')
                out={'action':'blocked','lane':lid,'steps':steps}
    doc=load_doc(io)
    for r in list(doc['lanes']):
        if r.get('state') in ('pending','removing'):
            _keep_ks(io,doc,servers,ctx,r.get('lane_id'))
            out={'action':'blocked','lane':r.get('lane_id'),'steps':list(KS.BLOCKED)}
    return out


def _pending(doc,lane_id):
    return _state(doc,lane_id) in ('pending','blocked','removing')


def boot(io,servers,ctx):
    '''After the firewall loaded the KS include at boot: the selector only after verify(ks) passed (boot_next).'''
    doc=load_doc(io)
    m,err=model(doc,servers,ctx)
    if err is not None:return {'steps':['keep_blocked','alarm','auto_paused'],'code':err['code']}
    snap,r4,r6,o4,o6=io.snapshot()
    v=KS.verify(snap,r4,r6,o4,o6,m,'ks')
    steps=KS.boot_next(v)
    if steps[0]!='load_sel':return {'steps':steps,'code':v['code']}
    try:
        run(io,['nft','-f',KS.SEL_FILE])
        _verify(io,m,'full')
        run_all(io,KS.flush_steps())
    except Failed as e:
        # stage 'full': the selector is loaded already (the KS verify passed); the monitor does not load it again
        return {'steps':['keep_blocked','alarm','auto_paused'],'code':e.code,'stage':'full'}
    return {'steps':steps,'code':None}


def move(io,p,server,v6):
    '''One ladder move of lane p to `server`; the blackhole stays under the route all the time.'''
    st=PO.move_steps(p,server,v6)
    if st is None:return {'done':False,'code':PL.NOSRV}
    try:
        run_all(io,st['up']);run_all(io,st['route']);run_all(io,st['persist'])
        # review finding 2: netifd learns hs_L<n>_default, so it re-adds the route after the next ifup of the tunnel (the
        # kernel deletes it with the device); not fatal: the runtime route is already switched
        io.exec(list(NET_RELOAD))
    except Failed as e:
        return {'done':False,'code':e.code,'part':e.part}
    return {'done':True,'code':None}


def tick(io,health,servers,ctx,stopped):
    '''One Auto pass over the active lanes: ladder decision per lane, moves done. Stop wins (nothing is switched).'''
    doc=load_doc(io)
    try:
        state=json.loads(io.read(STATE) or '{}')
    except ValueError:
        state={}
    state=state if type(state) is dict else {}
    m,err=model(doc,servers,ctx)
    if err is not None:return {'code':err['code'],'lanes':[]}
    out=[]
    for p in m['lanes']:
        if _pending(doc,p['id']):continue
        st=state.get(p['id']) if type(state.get(p['id'])) is dict else {}
        d,mem=PO.pick(p,health,st.get('memory'),st.get('current'),stopped is True)
        cur=st.get('current')
        if d['action']=='switch':
            r=move(io,p,servers.get(d['to']),bool(servers.get(d['to'],{}).get('v6')))
            if r['done']:cur=d['to']
            d=dict(d,done=r['done'],code=r['code'])
        state[p['id']]={'memory':mem,'current':cur}
        out.append(dict(d,lane=p['id']))
    # part E 4: the addresses dnsmasq learnt for domain lanes are saved for the boot restore, at most every DOM_EVERY s and
    # only when they changed (flash wear); the file is checked like every nft file
    now=int(io.now())
    if m['domain'] and now-int(state.get('_dom_time',0) or 0)>=DOM_EVERY:
        text=KS.render_dom(m,io.snapshot()[0])
        if text!=io.read(KS.DOM_FILE):
            try:
                write_nft(io,KS.DOM_FILE,text)
            except Failed:
                pass
        state['_dom_time']=now
    io.write(STATE,json.dumps(state,sort_keys=True)+'\n')
    return {'code':None,'lanes':out}


BOOT_MARK='/var/run/homensai-vpn/plain-lanes.boot'


def monitor_pass(io,rows,marker=BOOT_MARK):
    """One pass of the plain-lanes Auto inside the monitor (both runtimes, like the GL lanes): nothing unless the owner
    turned the mode on; once per boot (RAM marker) resume() then boot(); then the Auto pass over the lanes from this pass's
    check rows. The owner's Start/Stop (providers.json 'auto', OFF until Start, never started silently) decides: stopped
    = hold, nothing switched, the kill switch stays."""
    doc=load_doc(io)
    if doc.get('enabled') is not True:return {'enabled':False}
    # review finding 3: the pass takes the RPC lock (plain-lanes.lock) - a pass between the RPC's load and its writes could
    # re-persist the route of a lane being removed or race on the files; busy = skipped, the next pass runs
    lk=getattr(io,'lock',None)
    if lk is not None and not lk():return {'enabled':True,'busy':True}
    try:
        t=io.texts();ctx=ctx_from(t);servers=PO.servers_from_rows(rows,_sections(t.get('network')))
        out={'enabled':True,'auto':doc.get('auto') is True}
        hold=False
        mk=io.read(marker)
        if mk!='1\n':
            # review finding 4: a failed resume no longer stops boot() and the Auto pass of every lane; the RAM marker
            # keeps what is still to do (resume retried up to RESUME_TRIES passes, the selector until it is loaded) and
            # Auto holds while the kill switch is unverified
            resumed,loaded,tries=_marker(mk)
            if not resumed:
                try:
                    out['resume']=resume(io,servers,ctx);resumed=True
                except Failed as e:
                    tries+=1;resumed=tries>=RESUME_TRIES  # then given up until the next boot: the lanes stay fail-closed
                    out['resume']={'action':'failed','code':e.code,'part':e.part,'lane':None,'steps':[],'tries':tries}
            if not loaded:
                out['boot']=boot(io,servers,ctx)
                loaded=out['boot'].get('code') is None or out['boot'].get('stage')=='full'
            new='1\n' if resumed and loaded else 'boot\n' if resumed else '%s %d\n'%('sel' if loaded else 'try',tries)
            if new!=mk:io.write(marker,new)
            hold=not loaded
        # a12-70 item 10: pbr turned on over our mark bits after the lanes were made -> no new change at all (no switch,
        # no domain-set rewrite); the kill switch and the boot restore above stay (fail-closed), pbr's rules untouched
        pc=pbr_check(io)
        if pc is not None:
            out['conflict']=pc;out['tick']={'code':pc['code'],'lanes':[]}
            return out
        out['tick']=tick(io,PO.health(rows),servers,ctx,hold or load_doc(io).get('auto') is not True or auto_retired(io))
        return out
    finally:
        if lk is not None:io.unlock()


RESUME_TRIES=5


def _marker(mk):
    '''The RAM boot marker -> (resumed, selector loaded, failed resume passes): absent = nothing done yet; 'try N' = resume
    failed N times; 'sel N' = the selector loaded, resume failed N times; 'boot' = resumed, the selector not loaded yet;
    '1' = both done (once per boot).'''
    if mk=='1\n':return True,True,0
    if mk=='boot\n':return True,False,0
    x=re.match(r'(try|sel) ([0-9]{1,3})\n\Z',mk if isinstance(mk,str) else '')
    if x is None:return False,False,0
    return False,x.group(1)=='sel',int(x.group(2))


DOH_FILE='/usr/share/homensai-vpn/doh-endpoints.json'
LOCK='/var/run/homensai-vpn/plain-lanes.lock'
BUSY='PLAIN-LANE-BUSY'
ACTIONS=('view','enable','disable','start','stop','preview','add','remove')


def _sections(text):
    import plain_openwrt
    return plain_openwrt.parse_uci_show(text or '')


def _list(v):
    if isinstance(v,list):return [x for x in v if isinstance(x,str)]
    return v.split() if isinstance(v,str) else []


def ctx_from(t):
    """The router-wide model inputs from read texts: t = {firewall, network (uci show), route4, route6 (ip -j route show
    default), resolv (resolv.conf.auto), dnsmasq (dnsmasq --version), doh (doh-endpoints.json), nft (bool)}."""
    fw=_sections(t.get('firewall'));net=_sections(t.get('network'))
    dev={s['.name']:s.get('device') for s in net if s.get('.type')=='interface' and isinstance(s.get('device'),str)}
    def zone_devs(name):
        out=[]
        for s in fw:
            if s.get('.type')=='zone' and s.get('name')==name:
                for n in _list(s.get('network')):
                    if dev.get(n) and dev[n] not in out:out.append(dev[n])
        return out
    lan=zone_devs('lan')
    wan=zone_devs('wan')
    for key in ('route4','route6'):
        try:
            rows=json.loads(t.get(key) or '[]')
        except ValueError:
            rows=[]
        for r in rows if isinstance(rows,list) else []:
            if isinstance(r,dict) and r.get('dst')=='default' and isinstance(r.get('dev'),str) and r['dev'] not in wan:wan.append(r['dev'])
    try:
        doh=json.loads(t.get('doh') or '{}')
    except ValueError:
        doh={}
    doh=doh if isinstance(doh,dict) else {}
    ups=[]
    for line in (t.get('resolv') or '').split(chr(10)):
        parts=line.split()
        if len(parts)==2 and parts[0]=='nameserver' and PL.ip_family(parts[1]) and parts[1] not in ups:ups.append(parts[1])
    zone=any(s.get('.type')=='zone' and s.get('name')=='lan' for s in fw)
    zoned=[]
    for s in fw:
        if s.get('.type')=='zone' and s.get('name')!=PL.ZONE:
            for n in _list(s.get('network')):
                if n not in zoned:zoned.append(n)
    fwds=[s['.name'] for s in fw if isinstance(s.get('.name'),str) and s['.name'].startswith('hs_vpn_f_')]
    caps={'multi_instance':True,'nat_redirect':t.get('nft') is True,'zone':zone,'nftset':'nftset' in (t.get('dnsmasq') or '').lower()}
    main,unpinned=PL.dhcp_unpinned(_sections(t.get('dhcp')))
    return {'lan_ifs':lan,'wan_ifs':wan,'doh4':doh.get('v4') or [],'doh6':doh.get('v6') or [],'chans':[],'caps':caps,'main_upstreams':ups,
            'dhcp_main':main,'dhcp_unpinned':unpinned,'zoned':zoned,'fw_fwds':fwds}


def view(io,platform,rows,network,texts):
    """What the page shows: the mode (enabled, gate), the emulation label, the lanes with their state, the servers."""
    doc=load_doc(io)
    servers=PO.servers_from_rows(rows,network)
    ctx=ctx_from(texts)
    m,err=model(doc,servers,ctx)
    lanes=[]
    if m is not None:
        for x in PL.project(m):lanes.append(dict(x,state=_state(doc,x['lane_id'])))
    return {'done':True,'code':None,'platform':platform,'enabled':doc.get('enabled') is True,'auto':doc.get('auto') is True,
            'gate':PO.gate(platform,{'plain_owned':doc.get('enabled') is True}),'label':[PO.LABEL_RU,PO.LABEL_EN],
            'lanes':lanes,'records':doc['lanes'],'error':err,
            'servers':[{'id':k,'name':v['name'],'protocol':v['protocol']} for k,v in sorted(servers.items())],
            'lan_ifs':ctx['lan_ifs'],'caps':ctx['caps'],'conflict':pbr_check(io)}


def _lock(path=LOCK):
    try:
        os.makedirs(os.path.dirname(path),mode=0o700,exist_ok=True)
        os.mkdir(path,0o700)
        return True
    except OSError:
        try:
            if time.time()-os.stat(path).st_mtime>300:
                os.rmdir(path);os.mkdir(path,0o700);return True
        except OSError:
            pass
        return False


def _unlock(path=LOCK):
    try:
        os.rmdir(path)
    except OSError:
        pass


def rpc(body,io=None,platform=None,rows=None,network=None,texts=None,lock=_lock,unlock=_unlock):
    """The page request plain_lanes {action, lane, lane_id, confirm}. Refused on GL.iNet firmware for every action; on
    plain OpenWrt 'view' always answers, a change needs confirm=True, and preview/add/remove need the owned mode on."""
    import plain_openwrt
    io=io or RealIO()
    body=body if isinstance(body,dict) else {}
    action=body.get('action')
    if action not in ACTIONS:return {'done':False,'code':PL.INV,'part':'action'}
    if platform is None or rows is None:
        platform,rows=plain_openwrt.current_rows()
    if platform!=plain_openwrt.PLAIN:return {'done':False,'code':PO.gate(platform,{'plain_owned':True})}
    texts=texts if texts is not None else io.texts()
    network=network if network is not None else _sections(texts.get('network'))
    if action=='view':return view(io,platform,rows,network,texts)
    if action=='start' and auto_retired(io):return {'done':False,'code':AUTO_RETIRED,'part':'auto'}  # a12-98: before anything is read, locked or written
    if body.get('confirm') is not True:return {'done':False,'code':CONFIRM,'part':'confirm'}
    if not lock():return {'done':False,'code':BUSY,'part':None}
    try:
        doc=load_doc(io)
        if action in ('enable','start'):
            pc=pbr_check(io)  # a12-70 item 10: the mode / Auto are not turned on over pbr's marks
            if pc is not None:return dict(pc,done=False)
        if action in ('enable','disable'):
            if action=='disable' and doc['lanes']:return {'done':False,'code':PL.INV,'part':'lanes'}
            doc['enabled']=action=='enable'
            if action=='disable':doc['auto']=False
            save_doc(io,doc)
            return {'done':True,'code':None,'enabled':doc['enabled']}
        if action=='stop':
            doc['auto']=False;save_doc(io,doc)  # the owner's Stop wins: the next pass holds every lane
            return {'done':True,'code':None,'auto':False}
        g=PO.gate(platform,{'plain_owned':doc.get('enabled') is True})
        if g is not None:return {'done':False,'code':g}
        if action=='start':
            doc['auto']=True;save_doc(io,doc)  # only by the owner's own confirmed press, never silently
            return {'done':True,'code':None,'auto':True}
        servers=PO.servers_from_rows(rows,network);ctx=ctx_from(texts)
        if action=='preview':
            pv=preview(doc,body.get('lane'),servers,ctx)
            return dict(pv,done=pv['ok'],code=None if pv['ok'] else pv['error']['code'])
        if action=='add':return add(io,body.get('lane'),servers,ctx)
        return remove(io,body.get('lane_id'),servers,ctx,True)
    except Failed as e:
        return {'done':False,'code':e.code,'part':e.part}
    finally:
        unlock()


class RealIO(object):  # pragma: no cover - the router side; emulated in tests
    def exec(self,argv):
        try:
            return subprocess.run(argv,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30,check=False).returncode
        except (OSError,subprocess.SubprocessError):
            return -1

    def read(self,path):
        try:
            with open(path,'r',encoding='utf-8') as f:return f.read(1<<20)
        except OSError:
            return None

    def write(self,path,text):
        try:
            os.makedirs(os.path.dirname(path),mode=0o700,exist_ok=True)
            tmp=path+'.tmp'
            with open(tmp,'w',encoding='utf-8') as f:
                f.write(text);f.flush();os.fsync(f.fileno())
            os.rename(tmp,path)
            try:  # review finding 8: the rename itself on flash (a power cut must not bring back the old providers/journal)
                fd=os.open(os.path.dirname(path),os.O_RDONLY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            except OSError:
                pass
            return True
        except OSError:
            return False

    def now(self):return time.time()

    def lock(self):return _lock()  # review finding 3: the same directory lock as rpc()

    def unlock(self):_unlock()

    def _json(self,argv):
        try:
            out=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10,check=False)
            return json.loads(out.stdout.decode('utf-8','replace') or 'null') if out.returncode==0 else None
        except (OSError,subprocess.SubprocessError,ValueError):
            return None

    def snapshot(self):
        snap=KS.snap_from_json(self._json(['nft','-j','list','table','inet',KS.T]))
        return (snap,self._json(['ip','-4','-j','rule']) or [],self._json(['ip','-6','-j','rule']) or [],
                self._json(['ip','-4','-j','route','show','table','all']) or [],self._json(['ip','-6','-j','route','show','table','all']) or [])

    def _out(self,argv):
        try:
            r=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=10,check=False)
            return r.stdout.decode('utf-8','replace')
        except (OSError,subprocess.SubprocessError):
            return ''

    def texts(self):
        import plain_openwrt
        return {'firewall':plain_openwrt._uci_show('firewall'),'network':plain_openwrt._uci_show('network'),
                'route4':self._out(['ip','-4','-j','route','show','default']),'route6':self._out(['ip','-6','-j','route','show','default']),
                'resolv':self.read('/tmp/resolv.conf.d/resolv.conf.auto') or self.read('/tmp/resolv.conf.auto') or '',
                'dnsmasq':self._out(['dnsmasq','--version']),'doh':self.read(DOH_FILE) or '{}','nft':os.path.exists('/usr/sbin/nft'),
                'dhcp':self._out(['uci','-q','-X','show','dhcp'])}

    def masks(self):
        out={}
        for name,argv in (('mwan3',['uci','-q','get','mwan3.globals.mmx_mask']),):  # pbr: pbr() (only when it is on)
            v=self._uci(argv)
            if v:out[name]=v
        return out

    def _uci(self,argv):
        try:
            r=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=5,check=False)
            if r.returncode==0 and r.stdout.strip():return r.stdout.decode('ascii','replace').strip()
        except (OSError,subprocess.SubprocessError):
            pass
        return None

    def _run(self,argv):
        try:
            r=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=10,check=False)
            return r.returncode,r.stdout.decode('utf-8','replace')
        except (OSError,subprocess.SubprocessError):
            return -1,''

    def _pbr_running(self,init,enabled=None):
        '''pbr is live. `/etc/init.d/pbr running` == 0 is the authority (also pbr started by hand with enabled=0).
        a12-71 (Nano 81a241ef X1): stale `lookup pbr_` rules alone prove nothing. If the init script does not know `running`
        (rc 1 + usage/unknown: an old pbr, no procd instance) the fallback is `lookup pbr_` in `ip rule` AND pbr.config.enabled=1;
        enabled=0 with a non-zero `running` = dead pbr with leftover rules = not running.'''
        if not init:return False
        rc,out=self._run(['/etc/init.d/pbr','running'])
        if rc==0:return True
        low=(out or '').lower()
        if rc==1 and ('usage' in low or 'unknown' in low):
            return enabled=='1' and 'lookup pbr_' in self._out(['ip','rule'])
        return False

    def pbr(self):
        '''a12-70 item 10: what OpenWrt pbr (stangri) has here, for plain_lanes.pbr_conflict.'''
        init=os.path.exists('/etc/init.d/pbr')
        if not init and not os.path.exists('/etc/config/pbr'):return {'installed':False}
        enabled=self._uci(['uci','-q','get','pbr.config.enabled'])
        return {'installed':True,'enabled':enabled,
                'boot':init and self.exec(['/etc/init.d/pbr','enabled'])==0,
                # Nano 4e52c176 X1: started by hand / still live after enabled=0 counts too
                'running':self._pbr_running(init,enabled),
                'fw_mask':self._uci(['uci','-q','get','pbr.config.fw_mask'])}
