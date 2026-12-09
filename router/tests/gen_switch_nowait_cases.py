# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Shared cases of switch_nowait.py / lua/switch_nowait.lua (a12-66, private/fix-a1266/SWITCH-FIX.ru.md: the pair switch that never
waits for GL). Run: python3 router/tests/gen_switch_nowait_cases.py; tests/test_a1266_switch.py checks the file is current and
tests/lua/test_a1266_switch.lua that the Lua twin gives the same."""
import json
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'))
import switch_nowait as S  # noqa: E402

OUT=HERE/'switch_nowait_cases.json'
J='-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL%s_ROUTE_POLICY'
HEAD=['*mangle','-A ROUTE_POLICY -m connmark ! --mark 0x0/0xf000 -j CONNMARK --restore-mark --nfmask 0xf000 --ctmask 0xf000',
      '-A ROUTE_POLICY -p udp -m addrtype --dst-type LOCAL -m udp --dport 53 -j RETURN']


def mangle(*ids,tail=('COMMIT',)):
    return '\n'.join(HEAD+[J%i for i in ids]+list(tail))+'\n'


def lane_chain(i,mark):
    return ['-A TUNNEL%s_ROUTE_POLICY -m comment --comment "TUNNEL%s rule for set mark" -m mark --mark 0x0/0xf000 -m set --match-set dst_net%s dst -j MARK --set-xmark %s/0xf000'%(i,i,i,mark),
            '-A TUNNEL%s_ROUTE_POLICY -m mark --mark 0x0/0xf000 -m set --match-set dst_net%s dst -j DROP'%(i,i)]


def full(first,second,lanes=(('676','0x1000'),('9231','0xb000'))):
    """GL's live lane layout (MT3000 stand 21.11): lanes above the pair 5841 (WG, 0x2000) / 4192 (OpenVPN, 0xc000)."""
    heads=['*mangle',':PREROUTING ACCEPT [0:0]',':ROUTE_POLICY - [0:0]']+[':TUNNEL%s_ROUTE_POLICY - [0:0]'%i for i,_ in lanes]+[
        ':TUNNEL4192_ROUTE_POLICY - [0:0]',':TUNNEL5841_ROUTE_POLICY - [0:0]']
    body=HEAD[1:]+[J%i for i,_ in lanes]+[J%first,J%second]+[
        '-A TUNNEL4192_ROUTE_POLICY -m comment --comment "TUNNEL4192 rule for set mark" -m mark --mark 0x0/0xf000 -j MARK --set-xmark 0xc000/0xf000',
        '-A TUNNEL4192_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j DROP',
        '-A TUNNEL5841_ROUTE_POLICY -m comment --comment "TUNNEL5841 rule for set mark" -m mark --mark 0x0/0xf000 -j MARK --set-xmark 0x2000/0xf000',
        '-A TUNNEL5841_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j DROP']
    for i,m in lanes:body+=lane_chain(i,m)
    return '\n'.join(heads+body+['COMMIT'])+'\n'


def shapes():
    good=full('5841','4192')
    rows=[(good,['5841','4192']),(good,['4192','5841']),(full('4192','5841'),['4192','5841']),(full('5841','4192',()),['5841','4192']),
          (good.replace(' -m set --match-set dst_net676 dst -j DROP',' -j DROP'),['5841','4192']),
          (good.replace('-A TUNNEL4192_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j DROP\n',''),['5841','4192']),
          (good.replace('--set-xmark 0x1000/0xf000','--set-xmark 0x2000/0xf000'),['5841','4192']),
          (good.replace('--set-xmark 0xb000/0xf000','--set-xmark 0x1000/0xf000'),['5841','4192']),
          (good.replace('--set-xmark 0x1000/0xf000','--set-xmark 0x1001/0xf000'),['5841','4192']),
          (good.replace(J%'9231'+'\n',J%'9231'+'\n'+J%'9231'+'\n'),['5841','4192']),
          (good.replace(J%'4192'+'\n',J%'4192'+'\n'+J%'9231'+'\n'),['5841','4192']),
          (good.replace('dst_net9231 dst -j DROP','dst_net676 dst -j DROP'),['5841','4192']),
          (good.replace('COMMIT\n',''),['5841','4192']),(good,['5841']),(good,['5841','4192','676']),(good,['58a1','4192']),('',['5841','4192'])]
    return [{'mangle':m,'order':o,'expect':S.shape_ok(m,o)} for m,o in rows]


def holds():
    rows=[(True,100,90,None,None),(True,100,40,None,None),(True,100,40.5,None,None),(True,100,90,None,10),(True,100,90,None,11),
          (False,100,90,None,None),(None,100,90,None,None),(True,None,90,None,None),(True,100,None,None,None),(True,100,90,5,None),
          (True,100,90,'60',None),(True,100.5,90.25,None,50.5)]
    return [{'args':list(r),'expect':S.hold(*r)} for r in rows]


def build():
    settings=[{},None,{'switch_nowait':True},{'switch_nowait':False},{'switch_nowait':'0'},{'switch_nowait':None},{'other':1}]
    blockers=[[],None,['VENDOR-WORKER-BUSY'],['VENDOR-WORKER-QUIET-UNVERIFIED'],['VENDOR-WORKER-BUSY','VENDOR-WORKER-QUIET-UNVERIFIED'],
              ['VENDOR-SETTLING'],['VENDOR-WORKER-BUSY','PROFILE-IDENTITY-CHANGED'],['KERNEL-POLICY-UNVERIFIED'],[1],['vendor-worker-busy']]
    gate=[{'blockers':b,'has_current':h,'expect':S.gate(b,h)} for b in blockers for h in (True,False,None)]
    base={'pair':True,'reapply':False,'setting':True,'fast':True,'ready':True}
    actives=[dict(base)]
    for key in base:
        for value in (False,True,None,1):
            row=dict(base);row[key]=value;actives.append(row)
    actives+=[{},None]
    active=[{'facts':f,'expect':S.active(f)} for f in actives]
    rbase={'pair':True,'reapply':False,'setting':True,'fast':True}
    rlanes=[dict(rbase)]
    for key in rbase:
        for value in (False,True,None,1):
            row=dict(rbase);row[key]=value;rlanes.append(row)
    rlanes+=[{},None]
    restore_lanes=[{'facts':f,'expect':S.restore_lanes(f)} for f in rlanes]
    restore_tolerated=[{'blockers':b,'has_current':h,'fast_used':u,'expect':S.restore_tolerated(b,h,u)} for b in blockers for h in (True,False,None) for u in (True,False,None)]
    states=[None,{},{'count':0},{'count':1,'last':10},{'count':2,'last':10},{'count':3,'last':10},{'count':'2','last':'10'},{'count':True}]
    facts=[{'drift':True,'now':11},{'drift':True,'now':12},{'drift':True,'now':30},{'drift':False,'now':30},{'drift':None,'now':30},
           {'drift':'yes','now':30},{'drift':True},{'drift':True,'now':30,'limit':1},{'drift':True,'now':10.5,'spacing':0},{'drift':True,'now':30,'limit':'5'}]
    reassert=[]
    for st in states:
        for fa in facts:
            action,new=S.reassert(st,fa)
            reassert.append({'state':st,'facts':fa,'expect':{'action':action,'count':new['count'],'last':new['last']}})
    mangles=[(mangle('676','9231','5841','4192'),['676','9231']),(mangle('676','9231','5841','4192'),['676']),
             (mangle('676','9231','5841','4192'),[]),(mangle('5841','4192'),['676']),(mangle('676','5841','4192','9231'),['676','9231']),
             (mangle('5841','676','4192'),['676']),(mangle('676','676','5841','4192'),['676']),(mangle('676','5841'),['676']),
             (mangle('676','5841','4192','7'),['676']),(mangle('676','5841','4192').replace(J%'4192',J%'4192'+' '),['676']),
             (mangle('676','5841','4192').replace(J%'4192','-A ROUTE_POLICY -j TUNNEL4192_ROUTE_POLICY'),['676']),
             (mangle('676','5841','4192').replace('\n','\r\n'),['676']),(mangle('676','5841','4192').replace('\n',' '),['676']),
             (mangle('123456789','5841','4192'),['123456789']),(mangle('676','5841','4192'),[676]),(None,['676']),(mangle('676','5841','4192'),None)]
    lanes=[{'mangle':m,'skip':k,'expect':S.lanes_above(m,k)} for m,k in mangles]
    enabled=[{'settings':s,'expect':S.enabled(s)} for s in settings]
    return {'_comment':'generated by router/tests/gen_switch_nowait_cases.py from switch_nowait.py','limit':S.REASSERT_LIMIT,
            'spacing':S.REASSERT_SPACING,'enabled':enabled,'gate':gate,'active':active,'restore_lanes':restore_lanes,'restore_tolerated':restore_tolerated,'reassert':reassert,'lanes_above':lanes,'shape':shapes(),
            'commit_hold':S.COMMIT_HOLD,'hold':holds()}


def text():
    return json.dumps(build(),ensure_ascii=False,indent=1,sort_keys=True)+'\n'


if __name__=='__main__':
    OUT.write_text(text(),encoding='utf-8',newline='\n')
    print('wrote',OUT)
