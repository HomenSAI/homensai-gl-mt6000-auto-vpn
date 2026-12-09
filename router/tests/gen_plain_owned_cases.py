# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""R31 plain Linux/OpenWrt mode: the shared cases of plain_owned.py / lua/plain_owned.lua (plain_owned_cases.json): gate
(off by default, refused on GL firmware), owned probe binding, servers from the plain channels, the ladder decision
(owner Stop wins, failover, return by character, never the WAN) and the argv of one move.
Same format and replay as gen_plain_lanes_cases.py. Developed and verified only in emulation.
Run: python3 router/tests/gen_plain_owned_cases.py
"""
import json
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'));sys.path.insert(0,str(HERE))
import plain_owned as PO  # noqa: E402
import gen_plain_lanes_cases as G  # noqa: E402

OUT=HERE/'plain_owned_cases.json'
LADDER3=G.model([G.lane(1,{'kind':'all'},['10.9.0.1'],chain=G.LADDER,character='normal')])
FAST=G.model([G.lane(1,{'kind':'all'},['10.9.0.1'],chain=G.LADDER,character='fast')])
STABLE=G.model([G.lane(1,{'kind':'all'},['10.9.0.1'],chain=G.LADDER,character='stable')])
ROWS=[{'id':'wireguard:hw1','protocol':'wireguard','interface':'hw1','name':'Нидерланды','administrative_state':'enabled'},
      {'id':'wireguard:off','protocol':'wireguard','interface':'off','name':'off','administrative_state':'disabled'},
      {'id':'openvpn:nl1','protocol':'openvpn','section':'nl1','interface':'nl1','name':'nl1','administrative_state':'enabled'},
      {'id':'openvpn:lost','protocol':'openvpn','section':'lost','interface':None,'name':'lost','administrative_state':'enabled'},
      {'id':'openvpn:nodev','protocol':'openvpn','section':'nodev','interface':'nodev','administrative_state':'enabled'},
      {'id':'ipsec:x','protocol':'ipsec','interface':'x'},'junk']
NETWORK=[{'.name':'nl1','.type':'interface','proto':'none','device':'tun_nl1'},{'.name':'nodev','.type':'interface','proto':'none'},
         {'.name':'lan','.type':'interface','device':'br-lan'}]
UP={'s1':'up','s2':'up','s3':'up'}


def calls():
    out=[]
    def add(name,fn,args,m=None):out.append((name,fn,args,m))
    for plat,st in (('gl',{'plain_owned':True}),('unknown',{'plain_owned':True}),('plain-openwrt',{}),('plain-openwrt',None),
                    ('plain-openwrt',{'plain_owned':1}),('plain-openwrt',{'plain_owned':True})):
        add('gate %s %r'%(plat,st),'gate',[plat,st])
    add('owned_binding ok','owned_binding',['hw1',['hw1','hw1'],7,1])
    add('owned_binding a target leaves elsewhere','owned_binding',['hw1',['hw1','eth0'],7,1])
    add('owned_binding no answers','owned_binding',['hw1',[],7,1])
    add('owned_binding bad channel','owned_binding',['hw1',['hw1'],7,0])
    add('owned_binding bad ifindex','owned_binding',['hw1',['hw1'],0,1])
    for b in ({'kind':'plain-owned','mark':16777216,'table':20201,'ifindex':7},{'kind':'plain-owned','mark':16777216,'table':20202,'ifindex':7},
              {'kind':'plain-owned','mark':65536,'table':20201,'ifindex':7},{'mark':0,'table':'254'},{'mark':4096},None):
        add('binding_accepted %r'%(b,),'binding_accepted',[b])
    lanes=[G.ALL,G.DEV]
    for sid in ('s3','s1','nope'):add('server_in_lane %s'%sid,'server_in_lane',[lanes,sid])
    add('servers_from_rows','servers_from_rows',[ROWS,NETWORK])
    add('servers_from_rows nothing','servers_from_rows',[None,None])
    add('health from monitor rows','health',[[{'id':'a','code':None},{'id':'b','code':'VPN-001'},{'id':'c','code':'CHECK-LIMIT'},
        {'id':'d','code':'PROFILE-INACTIVE'},{'id':'e'},{'id':'f','code':''},{'id':7},'junk']])
    add('health nothing','health',[None])
    for label,mdl in (('normal',LADDER3),('fast',FAST),('stable',STABLE)):
        add('ladder %s'%label,'ladder',['$P0'],mdl)
        seq=[('start',{},None,None),('stay',{'s1':{'up':4,'down':0}},UP,'s1'),
             ('one miss',{'s1':{'up':4,'down':0}},{'s1':'down','s2':'up','s3':'up'},'s1'),
             ('two misses',{'s1':{'up':0,'down':1},'s2':{'up':3,'down':0}},{'s1':'down','s2':'up','s3':'up'},'s1'),
             ('three misses',{'s1':{'up':0,'down':2},'s2':{'up':3,'down':0}},{'s1':'down','s2':'down','s3':'up'},'s1'),
             ('all down',{'s1':{'up':0,'down':5}},{'s1':'down','s2':'down','s3':'down'},'s1'),
             ('unknown keeps streaks',{'s1':{'up':0,'down':1}},{'s1':'unknown'},'s1'),
             ('return after one good pass',{'s1':{'up':0,'down':0},'s2':{'up':5,'down':0}},{'s1':'up','s2':'up'},'s2'),
             ('return after three good passes',{'s1':{'up':2,'down':0},'s3':{'up':5,'down':0}},{'s1':'up','s3':'up'},'s3'),
             ('owner Stop wins',{'s1':{'up':0,'down':9}},{'s1':'down','s2':'up'},'s1'),
             ('nothing answers at start',{},{'s1':'down'},None),('current not in ladder',{},UP,'gone')]
        for name,mem,health,cur in seq:
            stopped=name=='owner Stop wins'
            h=UP if name=='start' else health
            add('pick %s: %s'%(label,name),'pick',['$P0',h,mem,cur,stopped],mdl)
    add('move_steps wireguard v4','move_steps',['$P0',G.SERVERS['s1'],False],LADDER3)
    add('move_steps openvpn v6','move_steps',['$P0',G.SERVERS['s3'],True],LADDER3)
    add('move_steps imported openvpn','move_steps',['$P0',{'protocol':'openvpn','iface':'nl1','device':'tun_nl1','instance':'nl1'},True],LADDER3)
    add('move_steps openvpn without instance','move_steps',['$P0',{'protocol':'openvpn','iface':'nl1','device':'tun_nl1'},False],LADDER3)
    add('move_steps bad server','move_steps',['$P0',G.SERVERS['bad'],False],LADDER3)
    return out


def build():return G.collect(PO,calls())


def text():return json.dumps(build(),ensure_ascii=False,indent=1,sort_keys=True)+'\n'


if __name__=='__main__':
    OUT.write_text(text(),encoding='utf-8',newline='\n')
    print('wrote',OUT)
