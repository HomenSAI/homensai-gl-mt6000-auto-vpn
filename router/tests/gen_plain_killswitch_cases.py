# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""R31 plain Linux/OpenWrt lanes: the shared cases of plain_killswitch.py / lua/plain_killswitch.lua
(plain_killswitch_cases.json): KS/SEL/domain-restore texts, fw4 includes, the nft -j snapshot adapter, the two-phase verify
(every mutation of a healthy running table), the add/remove plans, resume after a crash, boot order.
Same format and replay as gen_plain_lanes_cases.py (tests/lua/plain_replay.lua). Developed and verified only in emulation.
Run: python3 router/tests/gen_plain_killswitch_cases.py
"""
import copy
import json
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'));sys.path.insert(0,str(HERE))
import plain_lanes as PL  # noqa: E402
import plain_killswitch as KS  # noqa: E402
import gen_plain_lanes_cases as G  # noqa: E402

OUT=HERE/'plain_killswitch_cases.json'
FULL=G.model([G.ALL,G.DEV,G.DEST,G.DEST_IP,G.VLAN,G.RELAXED])
SMALL=G.model([G.DEV,G.DEST])
RELAXED_ONLY=G.model([G.RELAXED],ctx=G.ctx(doh4=[],doh6=[]))
EMPTY=G.model([])

SNAP_JSON={'nftables':[
    {'metainfo':{'version':'1.0.9'}},
    {'table':{'family':'inet','name':'homensai','handle':1}},
    {'set':{'family':'inet','table':'homensai','name':'L1_src4','type':'ipv4_addr','flags':['interval'],
            'elem':['10.0.0.5',{'prefix':{'addr':'10.1.0.0','len':16}},{'range':['10.2.0.0','10.2.0.255']},{'elem':{'val':'1.1.1.1','timeout':3}},'9.9.9.9/32']}},
    {'set':{'family':'inet','table':'homensai','name':'L3_dst6_dom','type':'ipv6_addr','elem':['2001:DB8::1','2001:db8::1/128']}},
    {'set':{'family':'inet','table':'fw4','name':'foreign_set','type':'ipv4_addr'}},
    {'chain':{'family':'inet','table':'homensai','name':'ks_fwd','type':'filter','hook':'forward','prio':-5,'policy':'accept'}},
    {'chain':{'family':'inet','table':'homensai','name':'pre','type':'filter','hook':'prerouting','prio':-150,'policy':'accept'}},
    {'chain':{'family':'inet','table':'homensai','name':'dns_nat','type':'nat','hook':'prerouting','prio':-105,'policy':'accept'}},
    {'rule':{'family':'inet','table':'homensai','chain':'ks_fwd','expr':[
        {'match':{'op':'==','left':{'meta':{'key':'iifname'}},'right':'@lan_ifs'}},
        {'match':{'op':'!=','left':{'meta':{'key':'oifname'}},'right':'@L1_devs'}},
        {'match':{'op':'==','left':{'payload':{'protocol':'th','field':'dport'}},'right':853}},
        {'counter':{'packets':0,'bytes':0}},{'drop':None}]}},
    {'rule':{'family':'inet','table':'homensai','chain':'ks_fwd','expr':[
        {'match':{'op':'==','left':{'&':[{'meta':{'key':'mark'}},16711680]},'right':65536}},{'return':None}]}},
    {'rule':{'family':'inet','table':'fw4','chain':'fwd','expr':[{'drop':None}]}},
    {'rule':{'family':'inet','table':'homensai','chain':'pre','expr':[
        {'mangle':{'key':{'meta':{'key':'mark'}},'value':{'|':[{'&':[{'meta':{'key':'mark'}},2147549183]},65536]}}}]}},
    {'rule':{'family':'inet','table':'homensai','chain':'dns_nat','expr':[
        {'match':{'op':'==','left':{'meta':{'key':'l4proto'}},'right':{'set':['tcp','udp']}}},
        {'match':{'op':'==','left':{'payload':{'protocol':'th','field':'dport'}},'right':53}},{'redirect':{'port':5301}}]}},
    {'rule':{'family':'inet','table':'homensai','chain':'nope','expr':[{'drop':None}]}}]}


def built(mdl):
    m,err=PL.build(copy.deepcopy(mdl['lanes']),copy.deepcopy(mdl['servers']),copy.deepcopy(mdl['ctx']))
    assert err is None,err
    return m


def snap_of(m):
    """The snapshot (snap_from_json shape) of a healthy running table of the model, both files loaded."""
    sets={}
    for s in KS.ks_sets(m):
        sets[s['name']]={'type':s['type'],'flags':[s['flags']] if s['flags'] else [],'elems':list(s['elems'])}
    chains={}
    for name,rules in KS.ks_rules(m)+KS.sel_rules(m):
        sp=KS.CHAIN_SPEC[name]
        chains[name]={'type':sp[0],'hook':sp[1],'prio':sp[2],'policy':sp[3],'rules':[r[0] for r in rules]}
    return {'table':True,'sets':sets,'chains':chains}


def env_of(m):
    rules=[{'priority':0,'src':'all','table':'local'},{'priority':32766,'src':'all','table':'main'}]
    routes=[{'dst':'default','dev':'eth0','metric':10}]
    for p in m['lanes']:
        rules.append({'priority':p['prio'],'src':'all','fwmark':hex(p['mark']),'fwmask':PL.LANE_MASK_HEX,'table':str(p['table'])})  # ip -j rule (23.05 bench)
        routes.append({'dst':'default','type':'blackhole','table':str(p['table']),'metric':PL.BH_METRIC})
    return rules,routes


def mutated(m,name):
    s=snap_of(m);ch=s['chains'];sets=s['sets'];rules,routes=env_of(m)
    r4,r6,o4,o6=copy.deepcopy(rules),copy.deepcopy(rules),copy.deepcopy(routes),copy.deepcopy(routes)
    if name=='pre_flush':ch['pre']['rules']=[]
    elif name=='pre_delete':del ch['pre']
    elif name=='fwd_delete':del ch['ks_fwd']
    elif name=='both_delete':del ch['ks_fwd'];del ch['pre']
    elif name=='pre_swap':ch['pre']['rules'][1],ch['pre']['rules'][2]=ch['pre']['rules'][2],ch['pre']['rules'][1]
    elif name=='pre_extra':ch['pre']['rules'].append('meta mark set 0x00ff0000')
    elif name=='fwd_drop_missing':ch['ks_fwd']['rules']=[r for r in ch['ks_fwd']['rules'] if 'L2_mac oifname' not in r]
    elif name=='fwd_drop_changed':ch['ks_fwd']['rules']=[r.replace('L2_mac oifname','L2_mac  oifname') for r in ch['ks_fwd']['rules']]
    elif name=='dns_nat_missing':del ch['dns_nat']
    elif name=='out_mark_missing':del ch['out_mark']
    elif name=='fwd_prio':ch['ks_fwd']['prio']=0
    elif name=='no_table':s['table']=False
    elif name=='set_missing':del sets['L2_mac']
    elif name=='set_stale':sets['L2_mac']['elems']=['aa:bb:cc:dd:ee:09']
    elif name=='set_type':sets['L2_src4']['type']='ipv6_addr'
    elif name=='interval_merged':sets['L2_src4']['elems']=['192.168.8.10','192.168.9.0-192.168.9.255']
    elif name=='interval_wrong':sets['L2_src4']['elems']=['192.168.8.10','192.168.9.0-192.168.9.127']
    elif name=='doh_merged':sets['doh4']['elems']=['8.8.8.8','1.1.1.0-1.1.1.255']
    elif name=='v6_spelling':sets['L2_dns6']['elems']=['2620:00fe:0::fe']
    elif name=='dyn_any':sets['L3_dst4_dom']['elems']=['203.0.113.77']
    elif name=='no_rule4':r4=[r for r in r4 if 'fwmark' not in r]
    elif name=='no_bh6':o6=[r for r in o6 if r.get('type')!='blackhole']
    elif name=='foreign_rule':r4.append({'priority':8050,'src':'all','table':'100'})
    elif name=='wan_in_lan_ifs':o4=[{'dst':'default','dev':'br-lan','metric':10}]+o4
    elif name=='lan_default_other_table':o4=[{'dst':'default','dev':'br-lan','table':'20150'}]+o4
    return [s,r4,r6,o4,o6]


MUTATIONS=('none','pre_flush','pre_delete','fwd_delete','both_delete','pre_swap','pre_extra','fwd_drop_missing','fwd_drop_changed',
           'dns_nat_missing','out_mark_missing','fwd_prio','no_table','set_missing','set_stale','set_type','interval_merged',
           'interval_wrong','doh_merged','v6_spelling','dyn_any','no_rule4','no_bh6','foreign_rule','wan_in_lan_ifs')


def calls():
    out=[]
    def add(name,fn,args,m=None):out.append((name,fn,args,m))
    for label,mdl in (('full',FULL),('small',SMALL),('relaxed only',RELAXED_ONLY),('no lanes',EMPTY)):
        for fn in ('render_ks','render_sel','ks_rules','sel_rules','ks_sets'):add('%s %s'%(fn,label),fn,['$M'],mdl)
    add('render_cleanup lanes 3 and 1','render_cleanup',[[3,1]])
    add('render_cleanup none','render_cleanup',[[]])
    dyn={'sets':{'L3_dst4_dom':{'elems':['203.0.113.9','203.0.113.9','198.51.100.1','2001:db8::5','not-an-ip',7]},
                 'L3_dst6_dom':{'elems':['2001:DB8::5','2001:db8::4','10.0.0.1']},'L6_dst4_dom':'broken'}}
    add('render_dom full: kept, deduplicated, family-checked','render_dom',['$M',dyn],FULL)
    add('render_dom without a snapshot','render_dom',['$M',None],FULL)
    add('render_dom no domain lane','render_dom',['$M',dyn],G.model([G.ALL]))
    for fn in ('include_steps','include_remove_steps','flush_steps'):add(fn,fn,[])
    add('check_argv','check_argv',[KS.KS_FILE])
    add('snap_from_json fixture','snap_from_json',[SNAP_JSON])
    add('snap_from_json not a dict','snap_from_json',[[1]])
    add('snap_from_json without nftables','snap_from_json',[{'x':1}])
    for i,it in enumerate(SNAP_JSON['nftables']):
        if 'rule' in it:add('rule_text %d'%i,'rule_text',[it['rule']['expr']])
    add('rule_text not a list','rule_text',[None])
    m=built(SMALL)
    both=('none','pre_flush','pre_delete','fwd_delete','pre_swap','pre_extra','out_mark_missing')
    for name in MUTATIONS:
        for mode in (('ks','full') if name in both else ('full',)):add('verify %s %s'%(name,mode),'verify',mutated(m,name)+['$M',mode],SMALL)
    fm=built(FULL)
    for name,mode in (('none','ks'),('none','full'),('doh_merged','full')):
        add('verify full model %s %s'%(name,mode),'verify',mutated(fm,name)+['$M',mode],FULL)
    add('verify empty snapshot','verify',[{},[],[],[],[],'$M','ks'],SMALL)
    add('lane_add_plan','lane_add_plan',[]);add('lane_remove_plan','lane_remove_plan',[])
    for seq in (['persist','apply_ks','verify_ks','persist_sel','apply_sel','verify_full','flush_ct','persist_dns','apply_dns','done'],
                ['persisted','ks-applied','ks-verified','sel-file','sel-applied','full','ct-flushed','dns-file','dns-applied','done'],
                [],['apply_ks'],['persist','apply_ks','persist_sel'],['persist','apply_ks','verify_ks','apply_sel'],['persist','apply_sel'],
                ['persist','apply_ks','verify_ks','persist_sel','apply_sel','persist_dns'],
                ['persist','apply_ks','verify_ks','persist_sel','apply_sel','verify_full','apply_dns'],[7,None,'persist']):
        add('order_ok %r'%(seq,),'order_ok',[seq])
    for last in [s['step'] for s in KS.REMOVE_PLAN]+[s['journal'] for s in KS.REMOVE_PLAN]+['bogus','sel-o','ks-applied','full',None,'']:
        add('remove_resume %r'%(last,),'remove_resume',[last])
    for last in [s['step'] for s in KS.ADD_PLAN]+[s['journal'] for s in KS.ADD_PLAN]+['bogus',None,'']:
        add('add_resume %r'%(last,),'add_resume',[last])
    for r in ({'ok':True},{'ok':False},{'ok':1},{},None):add('boot_next %r'%(r,),'boot_next',[r])
    for states in ('ADD_STATES','REMOVE_STATES'):
        for up in (True,False):add('leak_free %s up=%s'%(states,up),'leak_free',[[list(x) for x in getattr(KS,states)],up])
    early=[list(x) for x in KS.REMOVE_STATES];early[4]=['dns_off',0,1,0,False]
    add('leak_free: KS removed before the journal says removed','leak_free',[early,True])
    return out


def build():return G.collect(KS,calls())


def text():return json.dumps(build(),ensure_ascii=False,indent=1,sort_keys=True)+'\n'


if __name__=='__main__':
    OUT.write_text(text(),encoding='utf-8',newline='\n')
    print('wrote',OUT)
