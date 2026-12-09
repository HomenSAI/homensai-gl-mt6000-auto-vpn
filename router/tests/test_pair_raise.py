"""a12-63 F3: pair_raise.py - the owner's Start brings the stopped pair tunnels up (netifd ifup, bounded wait); a non-owner Start never does."""
import os
import sys
import unittest

sys.path.insert(0,os.environ.get('HOMENSAI_PY',os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','files','usr','lib','homensai-vpn')))
import pair_raise as P  # noqa: E402

SETTINGS={'plan_source_tunnel':'wireguard:wgclient2','plan_target_tunnel':'openvpn:ovpnclient3'}


class Net:
    def __init__(self,states,disabled=None,up_after=0):
        self.states=dict(states);self.dis=disabled or {};self.calls=[];self.polls=0;self.up_after=up_after
    def disabled(self,n):return self.dis.get(n,'0')
    def state(self,n):
        if self.calls and self.states.get(n)=='down' and ('ifup',n) in self.calls:
            self.polls+=1
            return 'up' if self.polls>=self.up_after else 'pending'
        return self.states.get(n)
    def ifup(self,n,revision):self.calls.append(('ifup',n))


class Case(unittest.TestCase):
    def setUp(self):
        self.logs=[];P._log=self.logs.append
        self.t=[0.0]
    def clock(self):return self.t[0]
    def sleep(self,s):self.t[0]+=s

    def raise_(self,net,source):return P.raise_pair_tunnels(SETTINGS,source,'r'*32,net=net,clock=self.clock,sleep=self.sleep)

    def test_owner_start_with_tunnels_down_raises_both_and_logs(self):
        net=Net({'wgclient2':'down','ovpnclient3':'down'},up_after=3)
        r=self.raise_(net,'manual')
        self.assertEqual(net.calls,[('ifup','ovpnclient3'),('ifup','wgclient2')])
        self.assertEqual(r['raised'],['ovpnclient3','wgclient2'])
        self.assertTrue(any(l.startswith('START-PAIR-TUNNELS-RAISED') for l in self.logs))

    def test_non_owner_start_never_ifups(self):
        for source in ('programmatic','test','unknown',None):
            net=Net({'wgclient2':'down','ovpnclient3':'down'})
            self.assertEqual(self.raise_(net,source),{'raised':[],'up':[]})
            self.assertEqual(net.calls,[],source)

    def test_only_a_stopped_enabled_pair_interface_is_touched(self):
        net=Net({'wgclient2':'up','ovpnclient3':'down'},disabled={'ovpnclient3':'1'})
        self.assertEqual(self.raise_(net,'manual')['raised'],[],'up stays up, an operator-disabled client is never touched')
        net=Net({'wgclient2':'pending','ovpnclient3':None})
        self.assertEqual(self.raise_(net,'manual')['raised'],[],'connecting / unknown: not touched')
        self.assertEqual(net.calls,[])

    def test_wait_is_bounded(self):
        net=Net({'wgclient2':'down','ovpnclient3':'up'},up_after=10**9)
        r=self.raise_(net,'manual')
        self.assertEqual(r['raised'],['wgclient2']);self.assertEqual(r['up'],[])
        self.assertLessEqual(self.t[0],P.WAIT_SECONDS+P.POLL_SECONDS)

    def test_auto_control_start_calls_it_for_the_owner_only(self):
        src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','files','usr','lib','homensai-vpn','auto_control.py'),encoding='utf-8').read()
        self.assertIn('raise_pair_tunnels(settings,source,control_revision)',src)
        self.assertLess(src.index('raise_pair_tunnels(settings,source,control_revision)'),src.index('reply=pair_request(control_revision,request_source=source)'))


if __name__=='__main__':unittest.main()
