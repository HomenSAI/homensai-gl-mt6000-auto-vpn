# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Shared cases of lane_identity.py / lua/lane_identity.lua (a12-65 F1: a chosen lane survives GL's renumbering of its tunnel_id)
and of net_freeze.py / lua/net_freeze.lua (a12-65 F7, option default off). Run: python3 router/tests/gen_lane_identity_cases.py."""
import copy
import json
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'))
import lane_identity as L  # noqa: E402
import net_freeze as N  # noqa: E402

OUT=HERE/'lane_identity_cases.json'
OUT_FREEZE=HERE/'net_freeze_cases.json'
NOW=1795244000
SIG_UA='a1b2c3d4'
SIG_ES='0f0e0d0c'


def lane(lane_id,sig,vias,standard=False,kind='targets'):
    return {'lane_id':lane_id,'standard':standard,'mode':'pair' if standard else 'observe',
            'rule':{'kind':kind,'signature':sig,'from_count':0,'to_count':3} if sig else None,
            'protocols':[{'position':i+1,'protocol':'wireguard' if v.startswith('wg') else 'openvpn','tunnel_id':lane_id+i,'interface':v}
                         for i,v in enumerate(vias)]}


def stand_view():
    """The MT3000 stand 21.11.2026 (snap-02-lanes-now.json): pair wgclient2/ovpnclient3, lane «Украина» 676 (wgclient1 + ovpnclient2),
    lane «Банк Испания» 8065 (ovpnclient1); lanes_auto still names the old 7749."""
    return {'lanes':[lane(5841,'99999999',['wgclient2','ovpnclient3'],standard=True,kind='all'),lane(676,SIG_UA,['wgclient1','ovpnclient2']),
                     lane(8065,SIG_ES,['ovpnclient1'])]}


def settings(auto='7749',character='7749:stable',rebind=None,config=None,lanes=True):
    out={'lanes':lanes,'lanes_auto':auto,'lanes_character':character,'lanes_config':config if config is not None else []}
    if rebind is not None:out['lanes_rebind']=rebind
    return out


MEM_UA={'schema':1,'lanes':{'7749':{'signature':SIG_UA,'vias':'ovpnclient2,wgclient1','kind':'targets'}},'remapped':[]}


def resolve_cases():
    twin=stand_view()
    twin['lanes'].append(lane(9100,SIG_UA,['ovpnclient4','wgclient3']))  # a second lane with the same targets, other tunnels
    twin_same=copy.deepcopy(twin);twin_same['lanes'][-1]['protocols']=[{'position':1,'protocol':'wireguard','tunnel_id':9100,'interface':'wgclient1'},
                                                                         {'position':2,'protocol':'openvpn','tunnel_id':9101,'interface':'ovpnclient2'}]
    rows=[
        ('the stand: lanes_auto=7749, nothing remembered -> NOT-FOUND, no guess',stand_view(),settings(),{}),
        ('remembered signature, GL renumbered 7749 -> 676: REMAPPED',stand_view(),settings(),MEM_UA),
        ('owner turned rebinding off: NOT-FOUND even with the identity',stand_view(),settings(rebind=False),MEM_UA),
        ('found: nothing to do',stand_view(),settings('676','676:stable'),MEM_UA),
        ('lanes off: nothing at all',stand_view(),settings(lanes=False),MEM_UA),
        ('two lanes with the signature: the same interfaces decide',twin,settings(),MEM_UA),
        ('two lanes with the signature and the interfaces: no guess',twin_same,settings(),MEM_UA),
        ('the matching lane is the pair: never',{'lanes':[lane(676,SIG_UA,['wgclient1','ovpnclient2'],standard=True,kind='all')]},settings(),MEM_UA),
        ('the matching lane is chosen already: never twice',stand_view(),settings('7749 676','7749:stable 676:fast'),MEM_UA),
        ('two chosen, one renumbered; comma list and characters rewritten',stand_view(),settings('7749,8065','8065:fast 7749:stable'),MEM_UA),
        ('a lane without a rule signature never matches',{'lanes':[lane(676,None,['wgclient1'])]},settings(),MEM_UA),
        ('junk view and memory',None,settings(),'junk'),
    ]
    out=[]
    for name,view,st,mem in rows:
        plan=L.resolve(copy.deepcopy(view),copy.deepcopy(st),copy.deepcopy(mem),NOW)
        out.append({'name':name,'view':view,'settings':st,'memory':mem,'expect':plan})
    return out


def remember_cases():
    rows=[
        ('found lane remembered (not the pair)',stand_view(),settings('676 5841','676:stable'),{},None),
        ('missing lane keeps its earlier identity; unchosen ones are dropped',stand_view(),settings('7749'),
         {'schema':1,'lanes':{'7749':MEM_UA['lanes']['7749'],'1234':{'signature':SIG_ES,'vias':'x','kind':None}},'remapped':[]},None),
        ('a remap of this pass is kept with its time; old ones age out',stand_view(),settings('676','676:stable'),
         {'schema':1,'lanes':{},'remapped':[{'from':'1','to':'2','time':NOW-86400},{'from':'3','to':'4','time':NOW-10}]},[{'from':'7749','to':'676','signature':SIG_UA}]),
        ('junk',None,None,'junk',None),
    ]
    return [{'name':n,'view':v,'settings':s,'memory':m,'applied':a,'expect':L.remember(copy.deepcopy(m),copy.deepcopy(v),copy.deepcopy(s),NOW,copy.deepcopy(a))}
            for n,v,s,m,a in rows]


def steps_cases():
    remap=L.resolve(stand_view(),settings(),MEM_UA,NOW)
    cfg=[{'lane_id':7749,'purpose':'Украина','free_route':0,'check_url':'','priority':5}]
    rows=[
        ('lanes_auto + character + section rename',remap,settings(config=cfg)),
        ('no section: no rename; character unchanged when absent',L.resolve(stand_view(),settings(character=None),MEM_UA,NOW),settings(character=None)),
        ('target section exists already: no rename',remap,settings(config=cfg+[{'lane_id':676,'purpose':'x'}])),
        ('nothing to remap: no steps',L.resolve(stand_view(),settings('676'),MEM_UA,NOW),settings('676')),
    ]
    return [{'name':n,'plan':p,'settings':s,'expect':L.uci_steps(p,s,'/var/run/homensai-vpn/lane-rebind')} for n,p,s in rows]


def apply_cases():
    cfg=[{'lane_id':7749,'purpose':'Украина','free_route':1,'check_url':'https://a.example/','priority':5}]
    plan=L.resolve(stand_view(),settings(config=cfg),MEM_UA,NOW)
    rows=[('the pass settings follow the commit',settings(config=cfg),plan),
          ('no remap: unchanged',settings(config=cfg),L.resolve(stand_view(),settings('676'),MEM_UA,NOW))]
    return [{'name':n,'settings':s,'plan':p,'expect':L.apply(copy.deepcopy(s),p)} for n,s,p in rows]


def findings_cases():
    cfg=[{'lane_id':7749,'purpose':'Украина'},{'lane_id':676,'purpose':'Украина'}]
    rows=[
        ('NOT-FOUND red per missing lane, with the wizard name',L.resolve(stand_view(),settings(config=cfg),{},NOW),{},settings(config=cfg)),
        ('REMAPPED yellow for a day',{'missing':[]},{'remapped':[{'from':'7749','to':'676','time':NOW-100}]},settings('676',config=cfg)),
        ('REMAPPED older than a day: gone',{'missing':[]},{'remapped':[{'from':'7749','to':'676','time':NOW-86400}]},settings('676')),
        ('junk',None,None,None),
    ]
    return [{'name':n,'plan':p,'memory':m,'settings':s,'expect':L.findings(p,m,s,NOW)} for n,p,m,s in rows]


def build():
    remap=L.resolve(stand_view(),settings(),MEM_UA,NOW)
    return {'now':NOW,
            'identity':[{'lane':l,'expect':L.identity(l)} for l in stand_view()['lanes']+[lane(1,None,['wgclient9']),'junk']],
            'rebind_on':[{'settings':s,'expect':L.rebind_on(s)} for s in ({},{'lanes_rebind':True},{'lanes_rebind':False},None)],
            'resolve':resolve_cases(),'remember':remember_cases(),'steps':steps_cases(),'apply':apply_cases(),'findings':findings_cases(),
            'public':[{'plan':p,'expect':L.public(p)} for p in (remap,L.resolve(stand_view(),settings(),{},NOW),None)],
            'log_line':[{'remap':r,'expect':L.log_line(r)} for r in remap['remaps']]}


def freeze_build():
    rows=[
        ('off, nothing remembered: nothing read or written',False,{'panic':'0\n','timeout':'120\n','reboot':'3\n'},None),
        ('on: arm, the found values kept, kernel.panic 3 stays',True,{'panic':'0\n','timeout':'120\n','reboot':'3\n'},None),
        ('on with kernel.panic 0 (no reboot after a panic): set to REBOOT (Nano X2)',True,{'panic':'0\n','timeout':'120\n','reboot':'0\n'},None),
        ('on again: already set, the first originals stay',True,{'panic':'1\n','timeout':'60\n','reboot':'10\n'},{'panic':'0','timeout':'120','reboot':'0'}),
        ('on, a kernel without hung task detection: UNSUPPORTED, nothing written',True,{'panic':None,'timeout':None,'reboot':'3\n'},None),
        ('turned off: the originals written back, nothing kept',False,{'panic':'1\n','timeout':'60\n','reboot':'10\n'},{'panic':'0','timeout':'120','reboot':'0'}),
        ('turned off on a kernel without the files: nothing written, nothing kept',False,{},{'panic':'0','timeout':'120','reboot':'3'}),
        ('junk values are not numbers',True,{'panic':'x','timeout':'60;reboot','reboot':'3'},None),
    ]
    return {'plan':[{'name':n,'enabled':e,'current':c,'saved':s,'expect':N.plan(e,c,s)} for n,e,c,s in rows]}


def text():return json.dumps(build(),ensure_ascii=False,indent=1,sort_keys=True)+'\n'


def freeze_text():return json.dumps(freeze_build(),ensure_ascii=False,indent=1,sort_keys=True)+'\n'


if __name__=='__main__':
    OUT.write_text(text(),encoding='utf-8',newline='\n')
    OUT_FREEZE.write_text(freeze_text(),encoding='utf-8',newline='\n')
    print('wrote',OUT,OUT_FREEZE)
