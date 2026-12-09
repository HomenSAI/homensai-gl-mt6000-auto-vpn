# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""R31 plain Linux/OpenWrt lanes: the shared cases of plain_lanes.py / lua/plain_lanes.lua (plain_lanes_cases.json).

Every case is one call of a twin function; the Python twin computes 'expect', tests/lua/test_plain_lanes.lua replays the
same call in Lua and compares the canonical JSON. Argument placeholders: "$M" = the model built from the case 'model'
({lanes, servers, ctx}), "$ML" = its lanes, "$P0".."$P5" = its built lanes in order. A case names its model (top-level "models").
Developed and verified only in emulation (owner 09.11.2026): no real router took part.
Run: python3 router/tests/gen_plain_lanes_cases.py
"""
import copy
import json
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import plain_lanes as PL  # noqa: E402

OUT=HERE/'plain_lanes_cases.json'

SERVERS={'s1':{'protocol':'wireguard','iface':'hw1'},'s2':{'protocol':'wireguard','iface':'hw2'},
         's3':{'protocol':'openvpn','instance':'hso1'},'s4':{'protocol':'openvpn','instance':'nl1','iface':'nl1','device':'tun_nl1'},'bad':{'protocol':'wireguard','iface':'-x'},
         'wan':{'protocol':'wireguard','iface':'eth0'},'lan':{'protocol':'wireguard','iface':'br-lan'}}
CAPS={'multi_instance':True,'nat_redirect':True,'zone':True,'nftset':True}
CTX={'lan_ifs':['br-lan','br-guest'],'wan_ifs':['eth0','pppoe-wan'],'doh4':['8.8.8.8','1.1.1.0/24'],'doh6':['2606:4700::/32'],
     'chans':[1,2,3],'caps':CAPS,'main_upstreams':['192.168.1.1']}
WG={'p1':{'protocol':'wireguard','servers':['s1','s2']}}
LADDER={'p1':{'protocol':'wireguard','servers':['s1','s2']},'p2':{'protocol':'openvpn','servers':['s3']}}


def lane(n,sel,res=None,**kw):
    out={'lane_id':'L%d'%n,'selector':sel,'chain':kw.pop('chain',WG)}
    if res is not None:out['dns']={'resolvers':res}
    out.update(kw)
    return out


ALL=lane(1,{'kind':'all'},['10.9.0.1'],purpose='Дом',character='stable')
DEV=lane(2,{'kind':'devices','macs':['AA:BB:CC:DD:EE:01','aa:bb:cc:dd:ee:02'],'ips':['192.168.8.10','fd00::10'],'cidrs':['192.168.9.0/24']},
         ['10.9.0.2','2620:fe::fe'],chain=LADDER,priority=5)
DEST=lane(3,{'kind':'dest','cidrs':['203.0.113.0/24','2001:db8::/32'],'ips':['198.51.100.7'],'domainsets':['Video.Example.com','cdn.example.net']},
          ['10.9.0.3'],accept_residual=True,dns_mode='strict')
DEST_IP=lane(4,{'kind':'dest','cidrs':['203.0.114.0/24']},None,dns_mode='relaxed')
VLAN=lane(5,{'kind':'vlan','ifaces':['br-guest']},['10.9.0.5'],character='fast')
RELAXED=lane(6,{'kind':'dest','domainsets':['bank.example.org']},['10.9.0.6'],accept_residual=True,dns_mode='relaxed')


def model(lanes,ctx=None,servers=None):
    return {'lanes':lanes,'servers':SERVERS if servers is None else servers,'ctx':CTX if ctx is None else ctx}


def ctx(**kw):
    c=copy.deepcopy(CTX);c.update(kw)
    for k in [k for k,v in kw.items() if v is None]:c.pop(k)
    return c


def calls():
    """(name, fn, args, model or None)."""
    out=[]
    def add(name,fn,args,m=None):out.append((name,fn,args,m))
    # helpers
    for v in ['192.168.1.1','256.1.1.1','01.2.3.4','1.2.3','a.b.c.d',7,'']:add('is_ipv4 %r'%(v,),'is_ipv4',[v])
    for v in ['2001:db8::1','::','::1','1::2::3','2001:db8:0:0:0:0:0:1','2001:db8:0:0:0:0:0:0:1','fe80::%1','G::1','2001:DB8::A']:
        add('is_ipv6 %r'%(v,),'is_ipv6',[v])
    for v in ['aa:bb:cc:dd:ee:ff','AA:BB:CC:DD:EE:FF','aa:bb:cc:dd:ee','aa-bb-cc-dd-ee-ff','gg:bb:cc:dd:ee:ff']:add('is_mac %r'%v,'is_mac',[v])
    for v in ['example.com','a.b','-a.com','a-.com','localhost','x'*64+'.com','Video.com']:add('is_domain %r'%v,'is_domain',[v])
    for v in ['br-lan','eth0.10','-x','toolonginterface1','wg_0','']:add('is_ifname %r'%v,'is_ifname',[v])
    for v in ['10.0.0.0/8','2001:db8::/32','x/8',None]:add('net_family %r'%(v,),'net_family',[v])
    for v in ['2001:DB8:0::1','2001:db8::1/64','10.0.0.1','AA:BB:CC:DD:EE:FF']:add('elem_key %r'%v,'elem_key',[v])
    add('norm_nets v4 sorted/dedup','norm_nets',[['10.0.0.0/8','192.168.1.1/32','192.168.1.1','172.16.0.0/12'],4])
    add('norm_nets v4 overlap','norm_nets',[['10.0.0.0/8','10.1.0.0/16'],4])
    add('norm_nets v4 host bits','norm_nets',[['10.0.0.1/8'],4])
    add('norm_nets v4 adjacent kept','norm_nets',[['10.0.0.0/25','10.0.0.128/25'],4])
    add('norm_nets v6','norm_nets',[['2001:db8::/32','fd00::1','fd00::1/128'],6])
    add('norm_nets v6 overlap','norm_nets',[['2001:db8::/32','2001:db8:1::/48'],6])
    add('norm_nets zero length','norm_nets',[['0.0.0.0/0'],4])
    for v in [0,1,32,127,128]:add('lane_mark %d'%v,'lane_mark',[v])
    for v in [0,1,15,127,128]:add('chan_mark %d'%v,'chan_mark',[v])
    for v in [65536,251658240,0,16777216+65536,2147483648+65536,65537]:
        add('lane_mark_ok %d'%v,'lane_mark_ok',[v]);add('chan_mark_ok %d'%v,'chan_mark_ok',[v])
    for v in [65536,251658240,4294967295,0]:add('hex8 %d'%v,'hex8',[v])
    add('alloc_ok disjoint','alloc_ok',[[65536,131072],[16777216,33554432]])
    add('alloc_ok repeat','alloc_ok',[[65536,65536],[]])
    add('alloc_ok lane in chan field','alloc_ok',[[16777216],[]])
    for v in ['L1','L32','L33','L0','L01','X1',None]:add('lane_num %r'%(v,),'lane_num',[v])
    for v in ['0x10000/0xff0000','0x10000','0xzz',None]:add('parse_fwmark %r'%(v,),'parse_fwmark',[v])
    # build: the good models
    add('build all+devices+dest+vlan+dest_ip+relaxed','build',[[ALL,DEV,DEST,DEST_IP,VLAN,RELAXED],SERVERS,CTX])
    add('build relaxed only: empty DoH list is fine','build',[[RELAXED],SERVERS,ctx(doh4=[],doh6=[])])
    add('build strict domain with empty DoH list','build',[[DEST],SERVERS,ctx(doh4=[],doh6=[])])
    add('build without wan_ifs (allowed, empty)','build',[[ALL],SERVERS,ctx(wan_ifs=None)])
    # build: refusals (code, lane, part - never a value)
    bad=[('lane not a dict',['L1']),
         ('lane_id L0',[lane(0,{'kind':'all'},['10.9.0.1'])]),
         ('character',[dict(ALL,character='turbo')]),
         ('priority',[dict(ALL,priority=-1)]),
         ('priority bool',[dict(ALL,priority=True)]),
         ('dns_mode',[dict(ALL,dns_mode='off')]),
         ('purpose too long',[dict(ALL,purpose='x'*65)]),
         ('selector kind',[lane(1,{'kind':'country'},['10.9.0.1'])]),
         ('selector field of another kind',[lane(1,{'kind':'all','macs':['aa:bb:cc:dd:ee:ff']},['10.9.0.1'])]),
         ('vlan without ifaces',[lane(1,{'kind':'vlan'},['10.9.0.1'])]),
         ('vlan iface outside lan_ifs (part D fix)',[lane(1,{'kind':'vlan','ifaces':['eth1.20']},['10.9.0.1'])]),
         ('all with explicit iface outside lan_ifs',[lane(1,{'kind':'all','ifaces':['br-lan','wlan9']},['10.9.0.1'])]),
         ('devices without macs, only an IPv6 literal',[lane(1,{'kind':'devices','ips':['fd00::1']},['10.9.0.1'])]),
         ('devices without anything',[lane(1,{'kind':'devices'},['10.9.0.1'])]),
         ('devices bad mac',[lane(1,{'kind':'devices','macs':['zz']},['10.9.0.1'])]),
         ('devices bad ip',[lane(1,{'kind':'devices','macs':['aa:bb:cc:dd:ee:ff'],'ips':['300.1.1.1']},['10.9.0.1'])]),
         ('dest overlapping cidrs',[lane(1,{'kind':'dest','cidrs':['10.0.0.0/8','10.2.0.0/16']})]),
         ('dest empty',[lane(1,{'kind':'dest'})]),
         ('dest bad domain',[lane(1,{'kind':'dest','domainsets':['bad_domain']},['10.9.0.1'],accept_residual=True)]),
         ('domain lane without accept_residual (part E)',[lane(1,{'kind':'dest','domainsets':['a.example.com']},['10.9.0.1'])]),
         ('domain lane without resolvers',[lane(1,{'kind':'dest','domainsets':['a.example.com']},accept_residual=True)]),
         ('client lane without resolvers',[lane(1,{'kind':'all'})]),
         ('bad resolver',[lane(1,{'kind':'all'},['dns.google'])]),
         ('bad zone',[dict(ALL,dns={'resolvers':['10.9.0.1'],'zone':'LAN!'})]),
         ('no chain',[{'lane_id':'L1','selector':{'kind':'all'},'dns':{'resolvers':['10.9.0.1']}}]),
         ('chain bad protocol',[dict(ALL,chain={'p1':{'protocol':'ipsec','servers':['s1']}})]),
         ('chain protocol mismatch',[dict(ALL,chain={'p1':{'protocol':'openvpn','servers':['s1']}})]),
         ('chain unknown server',[dict(ALL,chain={'p1':{'protocol':'wireguard','servers':['nope']}})]),
         ('chain bad device',[dict(ALL,chain={'p1':{'protocol':'wireguard','servers':['bad']}})]),
         ('chain empty',[dict(ALL,chain={'p1':{'protocol':'wireguard','servers':[]}})]),
         ('tunnel device is the WAN (part E)',[dict(ALL,chain={'p1':{'protocol':'wireguard','servers':['wan']}})]),
         ('tunnel device is a LAN bridge (part E)',[dict(ALL,chain={'p1':{'protocol':'wireguard','servers':['lan']}})]),
         ('duplicate lane id',[ALL,dict(VLAN,lane_id='L1')]),
         ('duplicate domain over two lanes',[DEST,dict(RELAXED,selector={'kind':'dest','domainsets':['video.example.com']})]),
         ('resolver shared by two lanes',[ALL,dict(VLAN,dns={'resolvers':['10.9.0.1']})]),
         ('resolver equal to the main upstream',[dict(ALL,dns={'resolvers':['192.168.1.1']})]),
         ('33 lanes',[lane(1,{'kind':'all'},['10.9.0.1'])]*33)]
    for name,lanes in bad:add('build refused: '+name,'build',[lanes,SERVERS,CTX])
    for name,c in [('lan_ifs empty',ctx(lan_ifs=[])),('lan_ifs holds a WAN device (part E)',ctx(lan_ifs=['br-lan','eth0'])),
                   ('wan_ifs bad',ctx(wan_ifs=['-bad'])),('doh4 bad',ctx(doh4=['x'])),('chans 0',ctx(chans=[0])),
                   ('main_upstreams bad',ctx(main_upstreams=[1])),('missing nftset cap',ctx(caps={'multi_instance':True,'nat_redirect':True,'zone':True})),
                   ('missing multi_instance cap',ctx(caps={'nat_redirect':True,'zone':True,'nftset':True}))]:
        add('build refused ctx: '+name,'build',[[ALL,DEST],SERVERS,c])
    # per-lane texts of the built model
    full=model([ALL,DEV,DEST,DEST_IP,VLAN,RELAXED])
    for fn in ('render_dns','project'):add(fn,fn,['$M'],full)
    add('dns_flat','dns_flat',[{'$call':'render_dns','args':['$M']}],full)
    add('dns_steps new only','dns_steps',[{'$call':'render_dns','args':['$M']},None],full)
    add('dns_steps against an old render','dns_steps',[{'$call':'render_dns','args':['$M']},{'$call':'render_dns','args':['$M']},'cfg01'],full)
    for i in range(6):
        p='$P%d'%i
        for fn in ('sel_exprs','lane_sets','route_steps','fw_steps','runtime_cmds','runtime_remove_cmds','notices'):add('%s lane %d'%(fn,i),fn,[p],full)
        add('default_steps v4 lane %d'%i,'default_steps',[p,'hw1',False],full)
        add('default_steps v6 lane %d'%i,'default_steps',[p,'hso1',True],full)
    add('default_steps bad iface','default_steps',['$P0','-x',True],full)
    add('ipset_sections','ipset_sections',['$ML'],full)
    add('zone_nets (23.05 bench: fw4 rejects a lane into a tunnel outside any zone)','zone_nets',['$M',SERVERS,['hw2']],full)
    add('zone_src','zone_src',['$M'],full)
    add('zone_steps','zone_steps',[['hso1','hw1','nl1'],['guest','lan'],['hs_vpn_f_lan','hs_vpn_f_old','lan_wan']])
    add('zone_steps nothing left','zone_steps',[[],['lan'],['hs_vpn_f_lan']])
    dhcp=[{'.name':'cfg01411c','.type':'dnsmasq'},{'.name':'hs_L1','.type':'dnsmasq'},{'.name':'lan','.type':'dhcp','interface':'lan'},
          {'.name':'wan','.type':'dhcp','interface':'wan','ignore':'1'},{'.name':'guest','.type':'dhcp','instance':'other'},
          {'.name':'bad name','.type':'dhcp'},{'.name':'odhcpd','.type':'odhcpd'}]
    add('dhcp_unpinned (23.05 bench: a dhcp section without instance goes to every instance)','dhcp_unpinned',[dhcp])
    add('dhcp_unpinned nothing','dhcp_unpinned',[None])
    add('pin_steps','pin_steps',[['lan','wan'],'cfg01411c'])
    add('pin_steps no main','pin_steps',[['lan'],None])
    add('unpin_steps','unpin_steps',[['lan','wan','bad name']])
    add('unpin_steps none','unpin_steps',[[]])
    for n in (1,32):add('remove_steps %d'%n,'remove_steps',[n])
    for k,i in ((1,'hw1'),(127,'hso1'),(128,'hw1'),(2,'bad iface!')):add('chan_steps %d %s'%(k,i),'chan_steps',[k,i])
    for k in (1,127,0):add('chan_remove_steps %d'%k,'chan_remove_steps',[k])
    add('auto_chain owner order','auto_chain',[['s3','s2','nope','s1'],SERVERS])
    for sid in ('s1','s3','s4','bad'):
        add('server_dev %s'%sid,'server_dev',[SERVERS[sid]]);add('server_iface %s'%sid,'server_iface',[SERVERS[sid]])
    add('build: an OpenVPN channel imported by "Add a VPN channel" (device tun_<name>)','build',[[dict(ALL,chain={'p2':{'protocol':'openvpn','servers':['s4','s3']}})],SERVERS,CTX])
    for a in [(True,True,True,True),(True,True,True,False),(True,False,True,True),(True,False,False,True),(False,False,True,False),(False,False,False,False)]:
        add('egress %r'%(a,),'egress',list(a))
    # conflicts (foreign ip rules/routes/masks): own rules are never foreign
    rules=[{'priority':8000,'fwmark':'0x10000/0xff0000','table':'20101'},{'priority':9000,'fwmark':'0x1000000/0x7f000000','table':'20201'}]
    add('check_conflicts own only','check_conflicts',['$ML',[1],rules,[{'table':'20101'},{'table':'20201'}],{}],model([ALL]))
    for name,extra,routes,masks in [('foreign priority',[{'priority':8050,'table':'100'}],[],{}),
                                    ('foreign table',[{'priority':100,'table':'20150'}],[],{}),
                                    ('foreign mask',[{'priority':100,'fwmark':'0x10000/0x10000','table':'100'}],[],{}),
                                    ('full mask, low value is fine',[{'priority':100,'fwmark':'0x100','table':'100'}],[],{}),
                                    ('foreign route table',[],[{'table':'20130'}],{}),
                                    ('mwan3 mask',[],[],{'mwan3':'0x3f00','pbr':'0xff0000'}),
                                    ('ip -j rule prints fwmark and fwmask apart: own rule',[{'priority':8000,'src':'all','fwmark':'0x10000','fwmask':'0xff0000','table':'20101'}],[],{}),
                                    ('ip -j rule prints fwmark and fwmask apart: foreign mask',[{'priority':100,'fwmark':'0x10000','fwmask':'0x10000','table':'100'}],[],{})]:
        add('check_conflicts '+name,'check_conflicts',['$ML',[1],rules+extra,routes,masks],model([ALL]))
    # a12-70 item 10: OpenWrt pbr (stangri) with a fw_mask over our mark bits -> LANES-PBR-CONFLICT
    for name,info in [('no package',{'installed':False,'enabled':'1','fw_mask':'0x00ff0000'}),
                      ('no info',None),
                      ('enabled, default mask (option unset)',{'installed':True,'enabled':'1','boot':False,'fw_mask':None}),
                      ('enabled, empty mask',{'installed':True,'enabled':'1','boot':False,'fw_mask':'  '}),
                      ('enabled, mask without 0x',{'installed':True,'enabled':'1','boot':True,'fw_mask':'00ff0000'}),
                      ('enabled, partial overlap',{'installed':True,'enabled':'yes','boot':True,'fw_mask':'0x000f0000'}),
                      ('enabled, channel bits',{'installed':True,'enabled':'on','fw_mask':'0x0f000000'}),
                      ('enabled, disjoint mask',{'installed':True,'enabled':'1','boot':True,'fw_mask':'0x0000ff00'}),
                      ('enabled, bit 31 only',{'installed':True,'enabled':'1','boot':True,'fw_mask':'0x80000000'}),
                      ('enabled, unreadable mask',{'installed':True,'enabled':'1','boot':True,'fw_mask':'zz'}),
                      ('switched off in uci, on boot',{'installed':True,'enabled':'0','boot':True,'fw_mask':'0x00ff0000'}),
                      ('switched off "Off"',{'installed':True,'enabled':' Off ','boot':True,'fw_mask':None}),
                      ('enabled unset, on boot',{'installed':True,'enabled':None,'boot':True,'fw_mask':None}),
                      ('enabled unset, not on boot',{'installed':True,'enabled':None,'boot':False,'fw_mask':None}),
                      ('enabled odd text, on boot',{'installed':True,'enabled':'maybe','boot':True,'fw_mask':'0xff0000'}),
                      # Nano 4e52c176 X1: a live pbr counts whatever enabled/boot say; its mask still decides
                      ('started by hand, enabled unset, not on boot',{'installed':True,'enabled':None,'boot':False,'running':True,'fw_mask':None}),
                      ('still running after enabled=0',{'installed':True,'enabled':'0','boot':False,'running':True,'fw_mask':'0x00ff0000'}),
                      ('running, disjoint mask',{'installed':True,'enabled':'0','boot':False,'running':True,'fw_mask':'0x0000ff00'}),
                      ('not running, switched off',{'installed':True,'enabled':'0','boot':False,'running':False,'fw_mask':None})]:
        add('pbr_conflict '+name,'pbr_conflict',[info])
    return out


def resolve(v,m):
    if isinstance(v,str):
        if v=='$M':return m
        if v=='$ML':return m['lanes']
        if v.startswith('$P'):return m['lanes'][int(v[2:])]
        return v
    if isinstance(v,dict):
        if '$call' in v:return FUNCS[v['$call']](*[resolve(a,m) for a in v['args']])
        return {k:resolve(x,m) for k,x in v.items()}
    if isinstance(v,list):return [resolve(x,m) for x in v]
    return v


def plain(v):
    """Python result -> JSON shape (tuples as lists)."""
    return json.loads(json.dumps(v,ensure_ascii=False))


FUNCS={}


def run(mod,fn,args,mdl):
    FUNCS.clear()
    for name in dir(mod):
        if not name.startswith('__'):FUNCS[name]=getattr(mod,name)
    m=None
    if mdl is not None:
        m,err=PL.build(copy.deepcopy(mdl['lanes']),copy.deepcopy(mdl['servers']),copy.deepcopy(mdl['ctx']))
        assert err is None,err
    return plain(FUNCS[fn](*resolve(copy.deepcopy(args),m)))


def collect(mod,items):
    """Cases + the models they use, stored once each (a case names its model)."""
    models={};cases=[]
    for n,f,a,mdl in items:
        key=None
        if mdl is not None:
            text=json.dumps(mdl,sort_keys=True,ensure_ascii=False)
            for k,v in models.items():
                if json.dumps(v,sort_keys=True,ensure_ascii=False)==text:key=k
            if key is None:
                key='m%d'%(len(models)+1);models[key]=mdl
        cases.append({'name':n,'fn':f,'args':a,'model':key,'expect':run(mod,f,a,mdl)})
    return {'models':models,'cases':cases}


def build():return collect(PL,calls())


def text():return json.dumps(build(),ensure_ascii=False,indent=1,sort_keys=True)+'\n'


if __name__=='__main__':
    OUT.write_text(text(),encoding='utf-8',newline='\n')
    print('wrote',OUT)
