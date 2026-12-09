# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-70 (private/fix-a1270/A70-FAST-RULES.ru.md): the manual instant switch with lane rules above the pair. Python twin of
tests/lua/test_a1270_instant_lanes.lua: the shared stand cases (tests/instant_lanes_cases.json: 3 lanes above the pair of the MT3000 stand of
22.11 -> READY with the skip), native_switch.instant_tunnels (was FAST-RULES on the stand) and the lane list of the Lua request."""
import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import fast_policy  # noqa: E402
import native_switch as n  # noqa: E402
import switch_nowait as S  # noqa: E402

C=json.loads((HERE/'instant_lanes_cases.json').read_text(encoding='utf8'))


def replace(text,pairs):
    for old,new in pairs or []:
        if old not in text:raise AssertionError('replace: not found: '+old)
        text=text.replace(old,new,1)
    return text


def restored(mangle,payload):
    """The kernel after iptables-restore --noflush of payload: the chains it names are replaced in place."""
    chains={}
    for line in payload.splitlines():
        if line.startswith(':'):chains[line[1:].split()[0]]=[]
        elif line.startswith('-A '):chains[line.split()[1]].append(line)
    out=[];done=set()
    for line in mangle.splitlines():
        owner=line.split()[1] if line.startswith('-A ') else None
        if owner in chains:
            if owner not in done:done.add(owner);out.extend(chains[owner])
        else:out.append(line)
    return '\n'.join(out)+'\n'


def route_lines(text):return [line for line in text.splitlines() if line.startswith('-A ROUTE_POLICY ')]


class SharedStandCases(unittest.TestCase):
    def test_every_shared_case(self):
        for case in C['cases']:
            with self.subTest(case['name']):
                uci,mangle=replace(C['uci'],case['uci']),replace(C['mangle'],case['mangle'])
                skip=frozenset(case['skip']) if case['skip'] is not None else ()
                try:
                    order,local_tunnel,local_mark=fast_policy.uci_rules(uci,skip)
                    payload,old_first,changed=n.Linux()._fast_plan(mangle,order,local_tunnel,local_mark,skip)
                except fast_policy.Unsupported as error:
                    self.assertEqual(str(error),case['expect'].get('code'));continue
                expect=case['expect']
                self.assertNotIn('code',expect,'Python planned what Lua refuses')
                self.assertEqual((list(order),local_tunnel,local_mark,changed),(expect['order'],expect['local_tunnel'],expect['local_mark'],expect['changed']))
                if 'old_first' in expect:
                    self.assertEqual((old_first,fast_policy.mark_of(mangle,old_first)),(expect['old_first'],expect['old_mark']))
                if 'route' in expect:self.assertEqual(route_lines(payload),expect['route'])
                if expect.get('after'):
                    after=restored(mangle,payload)
                    # Linux.apply_fast's own check after the write
                    self.assertFalse(fast_policy.plan(after,order,local_tunnel,local_mark,skip)[2])
                    self.assertTrue(S.lanes_above(after,sorted(skip)) and S.shape_ok(after,list(order)))
                    for line in mangle.splitlines():
                        if line.startswith('-A TUNNEL') or line.startswith('-A LOCAL_POLICY '):self.assertIn(line,after)


class Stand(n.Linux):
    def policy(self):return {'sections':copy.deepcopy(C['sections']),'settings':{}}


PAIR={'source':{'interface':'wgclient2','id':'wireguard:peer_2064'},'target':{'interface':'ovpnclient3','id':'openvpn:40354_2037'}}


class InstantTunnels(unittest.TestCase):
    def setUp(self):
        self.patches=[patch.object(n,'choose',lambda data,profiles:PAIR),patch.object(n,'inventory',lambda:{'profiles':[]})]
        for p in self.patches:p.start()
    def tearDown(self):
        for p in self.patches:p.stop()

    def ids(self,backend):
        rows=backend.policy()['sections'];ids=[n.section_id(s,backend.process_bindings) for s in rows]
        return ids,{s['.name']:i for i,s in enumerate(rows)}

    def test_stand_gives_the_pair_and_the_lanes_apart(self):
        backend=Stand();ids,pos=self.ids(backend)
        after=list(ids);after[pos['cfgrule3']],after[pos['cfgrule4']]=ids[pos['cfgrule4']],ids[pos['cfgrule3']]
        names,order,lanes=n.instant_tunnels(backend,after)
        self.assertEqual((order,lanes,names[ids[pos['cfgrule4']]]),(['5841','4192'],['676','8065','9231'],'cfgrule4'))
        self.assertEqual(n.instant_tunnels(backend,ids)[1:],(['4192','5841'],['676','8065','9231']))

    def test_no_lane_view_keeps_the_two_tunnel_rule(self):
        backend=Stand();ids,_=self.ids(backend)
        backend._lane_tunnels=lambda data=None:(_ for _ in ()).throw(n.Refused('SOURCE-RESERVE-NOT-CONFIGURED'))
        with self.assertRaises(n.Refused) as caught:n.instant_tunnels(backend,ids)
        self.assertEqual(str(caught.exception),'FAST-RULES')
        # a double without the lane method (older twin): as before
        double=SimpleNamespace(policy=backend.policy,process_bindings=None)
        with self.assertRaises(n.Refused):n.instant_tunnels(double,ids)

    def test_the_lua_request_carries_the_lane_list(self):
        backend=Stand();ids,pos=self.ids(backend)
        after=list(ids);after[pos['cfgrule3']],after[pos['cfgrule4']]=ids[pos['cfgrule4']],ids[pos['cfgrule3']]
        seen={}
        def run(args,**_):return SimpleNamespace(returncode=0,stdout=b'{"ok": true, "stages": []}\n')
        with patch.object(n,'atomic_json',lambda path,value:seen.setdefault('request',value)),patch.object(subprocess,'run',run):
            n.lua_instant_switch(backend,{},{'control_revision':'c'*32},'source',after)
        request=seen['request']
        self.assertEqual((request['direction'],request['tunnel_order'],request['lane_tunnels']),('primary',['5841','4192'],['676','8065','9231']))
        # without lanes the request is exactly the old one (no lane_tunnels key)
        two=[s for s in C['sections'] if s['.name'] not in ('cfgrule0','cfgrule1','cfgrule2')]
        plain=SimpleNamespace(policy=lambda:{'sections':two},process_bindings=None)
        ids2=[n.section_id(s,None) for s in two]
        with patch.object(n,'atomic_json',lambda path,value:seen.__setitem__('request',value)),patch.object(subprocess,'run',run):
            n.lua_instant_switch(plain,{},{'control_revision':'c'*32},'target',ids2)
        self.assertNotIn('lane_tunnels',seen['request']);self.assertEqual(seen['request']['tunnel_order'],['4192','5841'])


if __name__=='__main__':
    unittest.main()
