"""a12-11 own early carry: own_carry kernel pieces (byte parity with tests/lua/test_own_carry.lua) and pair_auto.own_step /
own_cleanup_start / hand-off / Stop / probe switch / P3 stay."""
import os
import re
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0,os.environ.get('HOMENSAI_PY',os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','files','usr','lib','homensai-vpn')))
import native_switch as n  # noqa: E402
import capabilities  # noqa: E402
import own_carry  # noqa: E402
import pair_auto  # noqa: E402
import pair_own  # noqa: E402

RULES=('0:\tfrom all lookup local\n1:\tfrom all iif lo lookup 16800\n800:\tfrom all lookup 9910 suppress_prefixlength 0\n'
       '6000:\tfrom all fwmark 0x1000/0xf000 lookup 1001\n6000:\tfrom all fwmark 0xa000/0xf000 lookup 1011\n'
       '6000:\tfrom all fwmark 0x8000/0xf000 lookup main\n9910:\tnot from all fwmark 0/0xf000 blackhole\n'
       '9920:\tfrom all iif br-lan blackhole\n32766:\tfrom all lookup main\n32767:\tfrom all lookup default\n')
ROUTES=('default via 192.168.1.1 dev eth0 proto static src 192.168.1.2 metric 10 \n'
        'default dev wgclient1 table 1001 proto static scope link \ndefault dev ovpnclient1 table 1011 scope link \n')
FILTER_GL=('-A zone_lan_forward -m comment --comment "!fw3: Zone lan to ovpnclient1 forwarding policy" -j zone_ovpnclient1_dest_ACCEPT\n'
           '-A zone_lan_forward -m comment --comment "!fw3: Zone lan to wgclient1 forwarding policy" -j zone_wgclient1_dest_ACCEPT\n'
           '-A zone_wgclient1_dest_ACCEPT -o wgclient1 -m comment --comment "!fw3" -j ACCEPT\n'
           '-A zone_ovpnclient1_dest_ACCEPT -o ovpnclient1 -m comment --comment "!fw3" -j ACCEPT\n')
NAT_GL=('-A POSTROUTING -o wgclient1 -m comment --comment "!fw3" -j zone_wgclient1_postrouting\n'
        '-A POSTROUTING -o ovpnclient1 -m comment --comment "!fw3" -j zone_ovpnclient1_postrouting\n'
        '-A zone_ovpnclient1_postrouting -m comment --comment "!fw3" -j MASQUERADE\n'
        '-A zone_wgclient1_postrouting -m comment --comment "!fw3" -j MASQUERADE\n')
PAYLOAD=('*filter\n:HOMENSAI_CARRY_FWD - [0:0]\n-F HOMENSAI_CARRY_FWD\n-A HOMENSAI_CARRY_FWD -i br-lan -o wgclient1 -j ACCEPT\n'
         '-A HOMENSAI_CARRY_FWD -i wgclient1 -o br-lan -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT\n'
         '-I FORWARD 1 -j HOMENSAI_CARRY_FWD\nCOMMIT\n*nat\n:HOMENSAI_CARRY_NAT - [0:0]\n-F HOMENSAI_CARRY_NAT\n'
         '-A HOMENSAI_CARRY_NAT -o wgclient1 -j MASQUERADE\n-I POSTROUTING 1 -j HOMENSAI_CARRY_NAT\n'
         ':HOMENSAI_CARRY_DNS - [0:0]\n-F HOMENSAI_CARRY_DNS\n'
         '-A HOMENSAI_CARRY_DNS -i br-lan -p udp --dport 53 -j DNAT --to-destination 1.1.1.1:53\n'
         '-A HOMENSAI_CARRY_DNS -i br-lan -p tcp --dport 53 -j DNAT --to-destination 1.1.1.1:53\n'
         '-I PREROUTING 1 -j HOMENSAI_CARRY_DNS\nCOMMIT\n')
PAYLOAD_JUMPED=(PAYLOAD.replace('-I FORWARD 1 -j HOMENSAI_CARRY_FWD\n','').replace('-I POSTROUTING 1 -j HOMENSAI_CARRY_NAT\n','')
                .replace('-I PREROUTING 1 -j HOMENSAI_CARRY_DNS\n',''))


def fw3_reload(text):
    """fw3 reload: every rule with the '!fw3' comment is dropped (and rebuilt later); ours carry none."""
    return ''.join(line+'\n' for line in text.split('\n') if line and '!fw3' not in line)


class Kernel:
    """a12-20: models iptables-restore --noflush (a declared chain is flushed and refilled, '-I HOOK 1 -j X' adds the jump), table 5100
    ('default dev <tunnel>' + the blackhole default), 'ip route get', the LAN address and busybox nslookup. Lua twin: kernel()."""
    def __init__(self,routes=ROUTES):
        self.routes=routes;self.filter='';self.nat='';self.own=[];self.calls=[];self.restored=[];self.t5100=[]
        self.raw='';self.raw_restored=[]  # a12-49: the raw table (our zone-0 pin), kept apart from the filter+nat transactions
        self.get='1.1.1.1 dev wgclient1 table 1001 src 10.0.0.2 mark 0x1000 uid 0 \n    cache \n'
        self.addr='7: br-lan    inet 192.168.8.1/24 brd 192.168.8.255 scope global br-lan\\       valid_lft forever preferred_lft forever\n'
        self.dns='Server:\t\t192.168.8.1\nAddress:\t192.168.8.1#53\n\nNon-authoritative answer:\nName:\tone.one.one.one\nAddress: 1.1.1.1\n'
    def restore(self,text):
        table=None
        for line in text.split('\n'):
            if line.startswith('*'):table=line[1:];continue
            if not line or line=='COMMIT' or line.startswith('-F '):continue
            current=getattr(self,table)
            if line.startswith(':'):
                chain=line[1:].split()[0]
                keep=[x for x in current.split('\n') if x and not x.startswith(':%s '%chain) and not x.startswith('-A %s '%chain)]
                setattr(self,table,''.join(x+'\n' for x in keep)+line+'\n')
            elif line.startswith('-I '):
                hook=line.split()[1];rows=[x for x in current.split('\n') if x]
                at=next((i for i,x in enumerate(rows) if x.startswith('-A %s '%hook)),len(rows))  # a12-30: '-I HOOK 1' is the FIRST rule
                rows.insert(at,'-A %s -j %s'%(hook,line.split()[-1]))
                setattr(self,table,''.join(x+'\n' for x in rows))
            elif line.startswith('-D '):
                want='-A %s -j %s'%(line.split()[1],line.split()[-1]);rows=[x for x in current.split('\n') if x]
                if want not in rows:raise AssertionError('iptables-restore -D of a missing rule: '+want)
                rows.remove(want);setattr(self,table,''.join(x+'\n' for x in rows))
            else:setattr(self,table,current+line+'\n')
    def table(self):return ''.join(x+'\n' for x in self.t5100)
    def __call__(self,argv):
        c=' '.join(argv);self.calls.append(c)
        if c=='iptables-save -t filter':return 0,self.filter
        if c=='iptables-save -t nat':return 0,self.nat
        if c=='iptables-save -t raw':return 0,self.raw
        if c=='ip -4 route show table all':return 0,self.routes+''.join(x+' table 5100\n' for x in self.t5100)
        if c=='ip -4 route show table 5100':return 0,self.table()
        if c=='ip -4 rule show':return 0,RULES+''.join('5000:\tfrom all iif br-lan lookup %s\n'%t for t in self.own)
        m=re.fullmatch(r'ip -4 rule add prio 5000 iif br-lan lookup (\S+)',c)
        if m:self.own.append(m.group(1));return 0,''
        m=re.fullmatch(r'ip -4 rule del prio 5000 iif br-lan lookup (\S+)',c)
        if m:
            if m.group(1) in self.own:self.own.remove(m.group(1));return 0,''
            return 2,''
        m=re.fullmatch(r'ip -4 route replace default dev (\S+) table 5100',c)
        if m:self.t5100=[x for x in self.t5100 if not x.startswith('default dev ')]+['default dev %s scope link'%m.group(1)];return 0,''
        if c=='ip -4 route replace blackhole default metric 65535 table 5100':
            if 'blackhole default metric 65535' not in self.t5100:self.t5100.append('blackhole default metric 65535')
            return 0,''
        if c=='ip -4 route flush table 5100':self.t5100=[];return 0,''
        if c.startswith('ip -4 route get 1.1.1.1 mark '):return 0,self.get
        if c=='ip -4 -o addr show dev br-lan':return 0,self.addr
        if argv[0]=='nslookup':return 0,self.dns
        if argv[0]=='iptables-restore':
            with open(argv[-1]) as stream:text=stream.read()
            (self.raw_restored if text.startswith('*raw') else self.restored).append(text);self.restore(text)
            return 0,''
        for name,chain,hook in (('filter','HOMENSAI_CARRY_FWD','FORWARD'),('nat','HOMENSAI_CARRY_NAT','POSTROUTING'),('nat','HOMENSAI_CARRY_DNS','PREROUTING'),
                                ('raw','HOMENSAI_CARRY_CTZ','PREROUTING'),('filter','HOMENSAI_CARRY_IN','INPUT'),('filter','HOMENSAI_CARRY_OUT','OUTPUT')):
            text=getattr(self,name)
            if c=='iptables -w 5 -t %s -D %s -j %s'%(name,hook,chain):
                line='-A %s -j %s\n'%(hook,chain)
                if line in text:setattr(self,name,text.replace(line,'',1));return 0,''
                return 1,''
            if c=='iptables -w 5 -t %s -F %s'%(name,chain):
                setattr(self,name,''.join(x+'\n' for x in text.split('\n') if x and not x.startswith('-A %s '%chain)));return 0,''
            if c=='iptables -w 5 -t %s -X %s'%(name,chain):
                setattr(self,name,text.replace(':%s - [0:0]\n'%chain,''));return 0,''
        return 0,''
    def writes(self):
        # a12-49: the raw transaction (zone-0 pin) has its own tests (A1249ZoneTests); here the carry's filter+nat/route/rule writes
        return [c for c in self.calls if c.startswith(('iptables-restore','ip -4 route replace','ip -4 rule add','ip -4 rule del'))
                and not c.endswith('.raw')]
    def logged(self):return [c for c in self.calls if c.startswith('logger ')]


class ModuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
    def test_payload_byte_parity_and_no_fw3_comment(self):
        self.assertEqual(own_carry.payload('wgclient1','',''),PAYLOAD)
        self.assertEqual(own_carry.payload('wgclient1','-A FORWARD -j HOMENSAI_CARRY_FWD\n','-A POSTROUTING -j HOMENSAI_CARRY_NAT\n-A PREROUTING -j HOMENSAI_CARRY_DNS\n'),PAYLOAD_JUMPED)
        self.assertNotIn('!fw3',PAYLOAD)
    def test_gl_table_never_the_wan(self):
        self.assertEqual(own_carry.gl_table(ROUTES,'wgclient1'),'1001')
        self.assertEqual(own_carry.gl_table(ROUTES,'ovpnclient1'),'1011')
        self.assertIsNone(own_carry.gl_table(ROUTES,'eth0'))
        self.assertIsNone(own_carry.gl_table(ROUTES,'br-lan'))
        self.assertIsNone(own_carry.gl_table('','wgclient1'))
        self.assertIsNone(own_carry.gl_table('default dev wgclient1 table 5100 scope link \n','wgclient1'))
    def test_own_tables(self):
        self.assertEqual(own_carry.own_tables(RULES+'5000:\tfrom all iif br-lan lookup 1001\n5000:\tfrom all iif br-lan lookup 5100\n'),['1001','5100'])
        self.assertEqual(own_carry.own_tables(RULES),[])
    def test_gl_ready(self):
        self.assertEqual(own_carry.gl_ready(FILTER_GL,NAT_GL,RULES,ROUTES,'wgclient1'),(True,None))
        self.assertEqual(own_carry.gl_ready('',NAT_GL,RULES,ROUTES,'wgclient1')[1],'GL-FORWARD')  # fw3 reload window 75.7-91.8 s
        self.assertEqual(own_carry.gl_ready(FILTER_GL,'',RULES,ROUTES,'wgclient1')[1],'GL-MASQ')
        self.assertEqual(own_carry.gl_ready(FILTER_GL,NAT_GL,RULES,'','wgclient1')[1],'GL-TABLE')
        self.assertEqual(own_carry.gl_ready(FILTER_GL,NAT_GL,'0:\tfrom all lookup local\n',ROUTES,'wgclient1')[1],'GL-RULE')
        self.assertEqual(own_carry.gl_ready(FILTER_GL,NAT_GL,RULES,ROUTES,'br-lan')[1],'GL-DEVICE')
    def test_a1220_install_on_our_table_even_with_a_gl_table_never_via_the_wan(self):
        # a12-20 (plug 12.11.2026 alpha12-18 P1 19:33: the carry on wgclient1 looked up GL's table 1001 while rtp2.sh rebuilt it): always
        # our table 5100 with 'default dev <tunnel>' and the fail-closed blackhole default; chains, then routes, then the rule
        k=Kernel()
        self.assertEqual(own_carry.install('wgclient1',k,self.tmp.name),('5100',None))
        self.assertEqual(k.restored[0],PAYLOAD)
        restore=next(i for i,c in enumerate(k.calls) if c.startswith('iptables-restore'))
        route=k.calls.index('ip -4 route replace default dev wgclient1 table 5100')
        hole=k.calls.index('ip -4 route replace blackhole default metric 65535 table 5100')
        rule=k.calls.index('ip -4 rule add prio 5000 iif br-lan lookup 5100')
        self.assertLess(restore,route);self.assertLess(route,hole);self.assertLess(hole,rule)
        self.assertEqual(k.own,['5100']);self.assertNotIn('ip -4 rule add prio 5000 iif br-lan lookup 1001',k.calls)
        self.assertFalse([c for c in k.calls if 'eth0' in c or ' via ' in c])
        self.assertEqual(k.logged(),[],'a first install is no repair')
        self.assertEqual(own_carry.intact('wgclient1',k.filter,k.nat,RULES+'5000:\tfrom all iif br-lan lookup 5100\n',k.table()),(True,None))
    def test_install_without_a_gl_default_uses_5100_dev_tunnel(self):
        k=Kernel('')
        self.assertEqual(own_carry.install('wgclient1',k,self.tmp.name)[0],'5100')
        self.assertIn('ip -4 route replace default dev wgclient1 table 5100',k.calls)
    def test_switch_adds_the_new_rule_before_the_old_goes(self):
        # an older carry's rule on GL's table goes only after our rule exists; a move keeps the one rule and changes the route
        k=Kernel();k.own=['1001']
        self.assertEqual(own_carry.install('wgclient1',k,self.tmp.name),('5100',None))
        self.assertEqual(k.own,['5100'])
        self.assertLess(k.calls.index('ip -4 rule add prio 5000 iif br-lan lookup 5100'),k.calls.index('ip -4 rule del prio 5000 iif br-lan lookup 1001'))
        k.calls=[]
        self.assertEqual(own_carry.install('ovpnclient1',k,self.tmp.name),('5100',None))
        self.assertEqual(k.own,['5100']);self.assertIn('default dev ovpnclient1 scope link',k.t5100)
        self.assertNotIn('default dev wgclient1 scope link',k.t5100)
        self.assertFalse([c for c in k.calls if c.startswith('ip -4 rule')and c!='ip -4 rule show'],'a move never drops the rule')
        self.assertEqual(k.logged(),[],'a move is no repair')
        self.assertTrue(own_carry.intact('ovpnclient1',k.filter,k.nat,RULES+'5000:\tfrom all iif br-lan lookup 5100\n',k.table())[0])
    def test_a1220_read_first_writes_nothing_while_intact(self):
        k=Kernel();own_carry.install('wgclient1',k,self.tmp.name);k.calls=[]
        self.assertEqual(own_carry.install('wgclient1',k,self.tmp.name),('5100',None))
        self.assertEqual(k.writes(),[]);self.assertEqual(k.logged(),[])
    def test_a1220_repair_after_a_fw3_flush_or_a_tunnel_restart_is_logged(self):
        rules=lambda k:RULES+''.join('5000:\tfrom all iif br-lan lookup %s\n'%t for t in k.own)
        k=Kernel();own_carry.install('wgclient1',k,self.tmp.name)
        k.filter='';k.calls=[]                                            # a full flush of the filter table
        self.assertEqual(own_carry.install('wgclient1',k,self.tmp.name),('5100',None))
        self.assertEqual(k.logged(),['logger -t homensai-vpn OWN-CARRY-REWRITTEN: OWN-FORWARD on wgclient1'])
        self.assertTrue(own_carry.intact('wgclient1',k.filter,k.nat,rules(k),k.table())[0])
        k.t5100=['blackhole default metric 65535'];k.calls=[]             # a tunnel restart drops 'default dev wgclient1'
        self.assertEqual(own_carry.intact('wgclient1',k.filter,k.nat,rules(k),k.table()),(False,'OWN-ROUTE'))
        own_carry.install('wgclient1',k,self.tmp.name)
        self.assertIn('default dev wgclient1 scope link',k.t5100)
        self.assertNotIn('ip -4 rule add prio 5000 iif br-lan lookup 5100',k.calls,'the rule stays, never a moment without it')
        k.t5100=['default dev wgclient1 scope link']
        self.assertEqual(own_carry.intact('wgclient1',k.filter,k.nat,rules(k),k.table()),(False,'OWN-BLACKHOLE'))
        k.nat=k.nat.replace('-A PREROUTING -j HOMENSAI_CARRY_DNS\n','');k.t5100=['default dev wgclient1 scope link','blackhole default metric 65535']
        self.assertEqual(own_carry.intact('wgclient1',k.filter,k.nat,rules(k),k.table()),(False,'OWN-DNS'))
        self.assertEqual(own_carry.intact('wgclient1',k.filter,k.nat,RULES,k.table()),(False,'OWN-RULE'))
        self.assertEqual(own_carry.intact('wgclient1',k.filter,k.nat,rules(k)+'5000:\tfrom all iif br-lan lookup 1001\n',k.table()),(False,'OWN-RULE'))
        self.assertEqual(own_carry.intact('br-lan',k.filter,k.nat,rules(k),k.table()),(False,'OWN-DEVICE'))
    def test_a1220_gl_lan_proof_pieces(self):
        rules=RULES
        self.assertEqual(own_carry.gl_mark(rules,'1001'),'0x1000');self.assertEqual(own_carry.gl_mark(rules,'1011'),'0xa000')
        self.assertIsNone(own_carry.gl_mark(rules,'1002'));self.assertIsNone(own_carry.gl_mark(rules,None))
        self.assertIsNone(own_carry.gl_mark(rules,'1001; reboot'))
        self.assertEqual(own_carry.gl_mark('6000:\tfrom all fwmark 0x1000 lookup 1001\n','1001'),'0x1000')
        dev='wgclient1'
        self.assertTrue(own_carry.route_proof('1.1.1.1 dev wgclient1 table 1001 src 10.0.0.2 mark 0x1000 uid 0 \n    cache \n',dev))
        self.assertFalse(own_carry.route_proof('blackhole 1.1.1.1 table 9920 mark 0x1000 uid 0 \n',dev))
        self.assertFalse(own_carry.route_proof('unreachable 1.1.1.1 mark 0x1000 uid 0 \n',dev))
        self.assertFalse(own_carry.route_proof('1.1.1.1 via 192.168.1.1 dev eth0 src 192.168.1.2 mark 0x1000 uid 0 \n',dev),'the WAN')
        self.assertFalse(own_carry.route_proof('',dev));self.assertFalse(own_carry.route_proof('1.1.1.1 dev br-lan \n','br-lan'))
        self.assertEqual(own_carry.lan_address('7: br-lan    inet 192.168.8.1/24 brd 192.168.8.255 scope global br-lan\n'),'192.168.8.1')
        self.assertIsNone(own_carry.lan_address('7: br-lan    inet 999.1.1.1/24 brd x\n'))
        self.assertIsNone(own_carry.lan_address('7: br-lan    inet6 fe80::1/64 scope link\n'))
        self.assertIsNone(own_carry.lan_address(''))
        new='Server:\t\t192.168.8.1\nAddress:\t192.168.8.1#53\n\nNon-authoritative answer:\nName:\tone.one.one.one\nAddress: 1.1.1.1\n'
        old='Server:    192.168.8.1\nAddress 1: 192.168.8.1 console.gl-inet.com\n\nName:      one.one.one.one\nAddress 1: 1.1.1.1 one.one.one.one\n'
        self.assertTrue(own_carry.dns_proof(new));self.assertTrue(own_carry.dns_proof(old),'the old busybox format')
        self.assertTrue(own_carry.dns_proof(new+"\n*** Can't find one.one.one.one: No answer\n"),'a missing AAAA answer')
        self.assertFalse(own_carry.dns_proof('Server:\t\t192.168.8.1\nAddress:\t192.168.8.1#53\n\n;; connection timed out; no servers could be reached\n'))
        self.assertFalse(own_carry.dns_proof('Server:\t\t192.168.8.1\nAddress:\t192.168.8.1#53\n'),'the server line is no answer')
        self.assertFalse(own_carry.dns_proof('Name:\tone.one.one.one\nAddress: 2606:4700:4700::1111\n'),'IPv6 only')
        self.assertFalse(own_carry.dns_proof(''));self.assertFalse(own_carry.dns_proof(None))
    def test_a1220_ready_needs_the_lan_proof(self):
        k=Kernel();k.filter=FILTER_GL;k.nat=NAT_GL
        self.assertEqual(own_carry.ready('wgclient1',k),(True,None))
        self.assertIn('ip -4 route get 1.1.1.1 mark 0x1000',k.calls);self.assertIn('nslookup one.one.one.one 192.168.8.1',k.calls)
        self.assertEqual(own_carry.ready('ovpnclient1',k),(False,'GL-ROUTE'),"GL's mark for 1011 routes out of wgclient1")
        k.get='blackhole 1.1.1.1 table 9920 mark 0x1000 uid 0 \n'
        self.assertEqual(own_carry.ready('wgclient1',k),(False,'GL-ROUTE'))
        k.get='1.1.1.1 dev wgclient1 table 1001 src 10.0.0.2 mark 0x1000 uid 0 \n';k.dns=';; connection timed out; no servers could be reached\n'
        self.assertEqual(own_carry.ready('wgclient1',k),(False,'GL-DNS'))
        k.addr='';self.assertEqual(own_carry.ready('wgclient1',k),(False,'GL-LAN'))
        k.filter='';calls=len(k.calls)
        self.assertEqual(own_carry.ready('wgclient1',k),(False,'GL-FORWARD'))
        self.assertFalse([c for c in k.calls[calls:] if c.startswith(('ip -4 route get','nslookup'))],'the cheap checks first')
        k.filter=FILTER_GL
        odd=lambda argv:(0,'6000:\tfrom all fwmark 4096 lookup 1001\n') if argv==['ip','-4','rule','show'] else k(argv)
        self.assertEqual(own_carry.ready('wgclient1',odd),(False,'GL-MARK'),'an unparsed mark keeps the carry (safe)')
    def test_a1220_execute_bounds_the_dns_question(self):
        seen=[]
        def run(argv,**kw):
            seen.append((argv[0],kw.get('timeout')));return types.SimpleNamespace(returncode=0,stdout=b'')
        with mock.patch.object(own_carry.subprocess,'run',run):
            own_carry.execute(['nslookup','one.one.one.one','192.168.8.1']);own_carry.execute(['ip','-4','rule','show'])
        self.assertEqual(seen,[('nslookup',own_carry.DNS_PROOF_SECONDS),('ip',10)]);self.assertEqual(own_carry.DNS_PROOF_SECONDS,3)
    def test_a1230_a_gl_rule_ahead_of_the_dns_jump_is_found_and_put_behind(self):
        # plug alpha12-28 P3 30012 / alpha12-29 P3 30006: LAN DNS dead 36 s (PC 22:38:17-:52 / 02:02:06-:41) from GL's dnsmasq restart
        # (SIGTERM x3 23:38:27) to the carry's removal, no OWN-CARRY-REWRITTEN line: the jump was present but no longer first
        k=Kernel();own_carry.install('wgclient1',k,self.tmp.name)
        rules=lambda: RULES+''.join('5000:\tfrom all iif br-lan lookup %s\n'%t for t in k.own)
        k.nat=k.nat.replace('-A PREROUTING -j HOMENSAI_CARRY_DNS\n','-A PREROUTING -j policy_redirect\n-A PREROUTING -j HOMENSAI_CARRY_DNS\n')
        self.assertEqual(own_carry.intact('wgclient1',k.filter,k.nat,rules(),k.table()),(False,'OWN-DNS-ORDER'))
        k.calls=[]
        self.assertEqual(own_carry.install('wgclient1',k,self.tmp.name),('5100',None))
        self.assertEqual(k.logged(),['logger -t homensai-vpn OWN-CARRY-REWRITTEN: OWN-DNS-ORDER on wgclient1',
                                     'logger -t homensai-vpn OWN-CARRY-DNS-AHEAD: first nat PREROUTING rule was: -A PREROUTING -j policy_redirect'])
        text=k.restored[-1]
        self.assertLess(text.index('-D PREROUTING -j HOMENSAI_CARRY_DNS'),text.index('-I PREROUTING 1 -j HOMENSAI_CARRY_DNS'))
        self.assertEqual([x for x in k.nat.split('\n') if x.startswith('-A PREROUTING ')],
                         ['-A PREROUTING -j HOMENSAI_CARRY_DNS','-A PREROUTING -j policy_redirect'])
        self.assertTrue(own_carry.intact('wgclient1',k.filter,k.nat,rules(),k.table())[0])
        k.calls=[]
        self.assertEqual(own_carry.install('wgclient1',k,self.tmp.name),('5100',None));self.assertEqual(k.writes(),[])

    def test_a1230_the_first_install_puts_the_jump_ahead_without_a_delete(self):
        k=Kernel();k.nat='-A PREROUTING -j policy_redirect\n'
        own_carry.install('wgclient1',k,self.tmp.name)
        self.assertNotIn('-D PREROUTING',k.restored[-1])
        self.assertEqual([x for x in k.nat.split('\n') if x.startswith('-A PREROUTING ')][0],'-A PREROUTING -j HOMENSAI_CARRY_DNS')

    def test_a1246_lan_dns_flows_follow_the_divert_when_it_is_placed(self):
        """a12-46 (router -45: the LAN DNS gap was exactly GL's dnsmasq downtime with our cache up; NAT applies to the first packet of
        a conntrack entry only): placing / putting back first / re-pointing the divert deletes the LAN's UDP DNS entries to the router's
        LAN address; an intact or already placed divert deletes nothing; remove / dns_release / dns_server delete them before the cache
        stops. Lua twin: test_own_carry.lua 'a1246 lan dns flows'."""
        reset='conntrack -D -f ipv4 -p udp --orig-port-dst 53'  # X6 (Nano -46): any address, our DNAT takes any
        k=Kernel();k.nat='-A PREROUTING -j policy_redirect\n'
        self.assertFalse(own_carry.dns_placed(k.nat))
        own_carry.install('wgclient1',k,self.tmp.name)
        self.assertEqual(k.calls.count(reset),1,'first placement: the old entries go')
        self.assertTrue(own_carry.dns_placed(k.nat))
        k.calls=[];own_carry.install('wgclient1',k,self.tmp.name)
        self.assertNotIn(reset,k.calls,'intact: nothing deleted')
        k.t5100=[x for x in k.t5100 if not x.startswith('default dev ')]  # another piece repaired, the divert stays placed
        k.calls=[];own_carry.install('wgclient1',k,self.tmp.name)
        self.assertTrue(k.writes());self.assertNotIn(reset,k.calls,'divert already in force: the LAN entries are kept')
        k.nat=k.nat.replace('-A PREROUTING -j HOMENSAI_CARRY_DNS\n','-A PREROUTING -j policy_redirect\n-A PREROUTING -j HOMENSAI_CARRY_DNS\n',1)
        k.calls=[];own_carry.install('wgclient1',k,self.tmp.name)
        self.assertEqual(k.calls.count(reset),1,'put back first: the entries GL made meanwhile go')
        k.calls=[];own_carry.install('wgclient1',k,self.tmp.name,dns=False)
        self.assertNotIn(reset,k.calls,'no DNS piece asked for: nothing deleted')
        k.calls=[];own_carry.remove(k,self.tmp.name)
        self.assertIn(reset,k.calls)
        self.assertFalse(own_carry.dns_placed(k.nat))

    def test_a1246_dns_flows_reset_bounds(self):
        k=Kernel();self.assertTrue(own_carry.dns_flows_reset(k,'192.168.8.1'))
        self.assertEqual(k.calls,['conntrack -D -f ipv4 -p udp --orig-port-dst 53'])
        self.assertTrue(own_carry.dns_flows_reset(lambda argv:(1,'')),'1 = no entry: fine')
        self.assertFalse(own_carry.dns_flows_reset(lambda argv:(127,'')),'conntrack missing')

    def test_a1246_takeover_window_opens_at_the_first_own_carry_step(self):
        """a12-46 (router -45: the window opened at session-starting, 195 s, after the 170 s DNS gap): Linux.own_install opens the gated
        takeover journal window once per process, before the first carry write. Lua twin: test_backend.lua 'a1246 own window'."""
        seen=[]
        b=n.Linux.__new__(n.Linux);b._carry_others=lambda dev:[]
        with mock.patch('device_profile.detect',lambda:'mt3000'),mock.patch.object(n.Linux,'_own_window',False,create=True),\
             mock.patch.object(n.takeover_journal,'window_start',lambda reason:seen.append(('window',reason))),\
             mock.patch.object(own_carry,'install',lambda *a:(seen.append(('install',a[0])),('5100',None))[1]):
            self.assertEqual(b.own_install('wgclient1'),'5100');self.assertEqual(b.own_install('wgclient1'),'5100')
        self.assertEqual(seen,[('window','own-carry'),('install','wgclient1'),('install','wgclient1')])

    def test_fw3_reload_keeps_the_own_rules(self):
        k=Kernel()
        own_carry.install('wgclient1',k,self.tmp.name)
        k.filter=fw3_reload(k.filter+FILTER_GL);k.nat=fw3_reload(k.nat+NAT_GL)
        self.assertTrue(own_carry.chain_present(k.filter,'HOMENSAI_CARRY_FWD'))
        self.assertTrue(own_carry.chain_present(k.nat,'HOMENSAI_CARRY_NAT'))
        self.assertTrue(own_carry.present(k))
    def test_remove_leaves_nothing(self):
        k=Kernel()
        own_carry.install('wgclient1',k,self.tmp.name)
        self.assertTrue(own_carry.present(k))
        self.assertTrue(own_carry.remove(k))
        self.assertFalse(own_carry.present(k));self.assertEqual(k.own,[])


# a12-26 A: our DNS cache of the own carry (byte parity with tests/lua/test_own_carry.lua 'a1226 dns cache ...')
CONF=('# HomenS.AI Auto VPN: LAN DNS cache of the own carry (RAM only; removed with the carry)\n# dev wgclient1 ifindex 12\n'
      'port=5354\nlisten-address=192.168.8.1\nbind-interfaces\nno-resolv\nno-hosts\ncache-size=1000\n'
      'all-servers\npid-file=/var/run/homensai-vpn/carry-dns.pid\naddress=/homensai-carry-probe.test/127.0.0.1\n'
      'servers-file=/var/run/homensai-vpn-dns/carry-dns.servers\nserver=1.1.1.1@wgclient1\nserver=9.9.9.9@wgclient1\n')
# a12-41 (d): the other tunnels live in the servers-file (re-read on SIGHUP, no restart)
SERVERS=('# HomenS.AI Auto VPN: other tunnels of the own carry DNS cache (re-read on SIGHUP)\n# dev ovpnclient1 ifindex 14\n'
         'server=1.1.1.1@ovpnclient1\n')
SERVERS_NONE='# HomenS.AI Auto VPN: other tunnels of the own carry DNS cache (re-read on SIGHUP)\n'
PAYLOAD_CACHE=(PAYLOAD.replace('-I FORWARD 1 -j HOMENSAI_CARRY_FWD\n','-I FORWARD 1 -j HOMENSAI_CARRY_FWD\n:HOMENSAI_CARRY_IN - [0:0]\n'
                               '-F HOMENSAI_CARRY_IN\n-A HOMENSAI_CARRY_IN -i br-lan -p udp --dport 5354 -j ACCEPT\n'
                               '-A HOMENSAI_CARRY_IN -i br-lan -p tcp --dport 5354 -j ACCEPT\n-I INPUT 1 -j HOMENSAI_CARRY_IN\n'
                               ':HOMENSAI_CARRY_OUT - [0:0]\n-F HOMENSAI_CARRY_OUT\n-A HOMENSAI_CARRY_OUT -o br-lan -p udp -m udp --sport 5354 -j RETURN\n'
                               '-A HOMENSAI_CARRY_OUT -o wgclient1 -p udp -m udp --dport 53 -j ACCEPT\n'
                               '-A HOMENSAI_CARRY_OUT -o wgclient1 -p tcp -m tcp --dport 53 -j ACCEPT\n-I OUTPUT 1 -j HOMENSAI_CARRY_OUT\n')
               .replace('--to-destination 1.1.1.1:53','--to-destination 192.168.8.1:5354'))


class CacheKernel(Kernel):
    """Kernel + a fake dnsmasq: 'sh -c exec dnsmasq -C <conf>' writes the pid file named in the conf and /proc/<pid>/cmdline, 'kill'
    removes /proc/<pid>. Lua twin: cache_kernel()."""
    def __init__(self,root):
        super().__init__();self.root=root;self.start_rc=0;self.pid=4000;self.starts=[];self.kills=[];self.hups=[];self.nat_at_kill=[]
        for sub in ('proc','net/wgclient1','net/ovpnclient1'):os.makedirs(os.path.join(root,sub),exist_ok=True)
        self.ifindex('wgclient1','12');self.ifindex('ovpnclient1','14')
    def ifindex(self,dev,value):
        with open(os.path.join(self.root,'net',dev,'ifindex'),'w') as stream:stream.write(value+'\n')
    def __call__(self,argv):
        if argv[:2]==['sh','-c'] and 'dnsmasq' in argv[2]:
            self.calls.append('dnsmasq '+argv[-1]);self.starts.append(argv[-1])
            if self.start_rc!=0:return self.start_rc,''
            with open(argv[-1]) as stream:conf=stream.read()
            pidfile=re.search(r'^pid-file=(.*)$',conf,re.M).group(1)
            self.pid+=1
            with open(pidfile,'w') as stream:stream.write('%d\n'%self.pid)
            os.makedirs(os.path.join(self.root,'proc',str(self.pid)),exist_ok=True)
            with open(os.path.join(self.root,'proc',str(self.pid),'cmdline'),'wb') as stream:stream.write(b'dnsmasq\0-C\0'+argv[-1].encode()+b'\0')
            return 0,''
        if argv[:2]==['kill','-HUP']:
            self.calls.append(' '.join(argv));self.hups.append(argv[2]);return 0,''
        if argv[0]=='kill':
            self.calls.append(' '.join(argv));self.kills.append(argv[1]);self.nat_at_kill.append(self.nat)
            path=os.path.join(self.root,'proc',argv[1],'cmdline')
            if os.path.exists(path):os.unlink(path)
            return 0,''
        if argv[0]=='sleep':return 0,''
        return super().__call__(argv)


class DnsCacheTests(unittest.TestCase):
    """a12-26 A (plug alpha12-23/-24, 84 boots: LAN DNS lost 18.8 % via the WireGuard carrier, 35-38 % in the evening; one UDP question
    to 1.1.1.1, no cache, no retry): while the carry is on, LAN DNS goes to our RAM-only caching dnsmasq bound to the tunnel devices.
    Lua twin: tests/lua/test_own_carry.lua 'a1226 dns cache ...'."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.run_dir=os.path.join(self.tmp.name,'run');os.makedirs(self.run_dir)
        self.k=CacheKernel(self.tmp.name);capabilities.forget();self.addCleanup(capabilities.forget)
        for name,value in (('PROC',os.path.join(self.tmp.name,'proc')),('SYS_NET',os.path.join(self.tmp.name,'net')),('cache_memo',None)):
            patcher=mock.patch.object(own_carry,name,value);patcher.start();self.addCleanup(patcher.stop)
    def rules(self):return RULES+''.join('5000:\tfrom all iif br-lan lookup %s\n'%t for t in self.k.own)
    def conf(self):
        with open(os.path.join(self.run_dir,'carry-dns.conf')) as stream:return stream.read()
    def servers(self):
        with open(os.path.join(self.run_dir+'-dns','carry-dns.servers')) as stream:return stream.read()
    def install(self,dev='wgclient1',others=()):return own_carry.install(dev,self.k,self.run_dir,{'others':list(others)})

    def test_conf_byte_parity_only_tunnel_bound_upstreams(self):
        devs=[{'dev':'wgclient1','ifindex':'12'},{'dev':'ovpnclient1','ifindex':'14'}]
        self.assertEqual(own_carry.dns_conf('192.168.8.1','/var/run/homensai-vpn',devs),CONF)
        self.assertEqual(own_carry.dns_servers(devs),SERVERS);self.assertEqual(own_carry.dns_servers(devs[:1]),SERVERS_NONE)
        servers=[line for line in (CONF+SERVERS).split('\n') if line.startswith('server=')]
        self.assertTrue(servers and all(re.fullmatch(r'server=[0-9.]+@(wgclient1|ovpnclient1)',line) for line in servers),'never the WAN')
        self.assertIn('no-resolv\n',CONF);self.assertNotIn('resolv-file',CONF);self.assertNotIn('eth0',CONF)
        for bad in (('999.1.1.1','/var/run/homensai-vpn',devs),(None,'/var/run/homensai-vpn',devs),('192.168.8.1','/var/run/../x',devs),
                    ('192.168.8.1','relative',devs),('192.168.8.1','/var/run/homensai-vpn',[]),
                    ('192.168.8.1','/var/run/homensai-vpn',[{'dev':'br-lan','ifindex':'3'}]),
                    ('192.168.8.1','/var/run/homensai-vpn',[{'dev':'wgclient1','ifindex':'0'}]),
                    ('192.168.8.1','/var/run/homensai-vpn',[{'dev':'wgclient1 ','ifindex':'12'}])):
            self.assertIsNone(own_carry.dns_conf(*bad),bad)
    def test_payload_with_the_cache_byte_parity(self):
        self.assertEqual(own_carry.payload('wgclient1','','','192.168.8.1'),PAYLOAD_CACHE)
        self.assertEqual(own_carry.payload('wgclient1','','',None),PAYLOAD,'without the cache: as before')
        jumped=own_carry.payload('wgclient1','-A FORWARD -j HOMENSAI_CARRY_FWD\n-A INPUT -j HOMENSAI_CARRY_IN\n','','192.168.8.1')
        self.assertNotIn('-I INPUT 1',jumped)
    def test_install_starts_the_cache_before_the_redirect_points_to_it(self):
        self.assertEqual(self.install(),('5100',None))
        start=self.k.calls.index('dnsmasq '+os.path.join(self.run_dir,'carry-dns.conf'))
        restore=next(i for i,c in enumerate(self.k.calls) if c.startswith('iptables-restore'))
        self.assertLess(start,restore);self.assertEqual(self.k.restored[0],PAYLOAD_CACHE)
        self.assertEqual(self.conf(),CONF.replace('/var/run/homensai-vpn',self.run_dir));self.assertEqual(self.servers(),SERVERS_NONE)
        self.assertEqual(own_carry.intact('wgclient1',self.k.filter,self.k.nat,self.rules(),self.k.table(),'192.168.8.1'),(True,None))
        self.assertEqual(own_carry.intact('wgclient1',self.k.filter,self.k.nat,self.rules(),self.k.table()),(False,'OWN-DNS'),
                         'intact tells which DNS target is in place')
        self.assertEqual(self.k.logged(),[])
        self.k.calls=[]
        self.assertEqual(self.install(),('5100',None))
        self.assertEqual(self.k.writes(),[]);self.assertEqual(self.k.starts,[os.path.join(self.run_dir,'carry-dns.conf')],'no restart while intact')
    def test_a1227_the_cache_is_probed_before_the_redirect_points_to_it(self):
        # finding 4: rc 0 and a live pid are not serviceability; one DNS question to <lan>:5354 through the cache (answered locally)
        self.assertEqual(self.install(),('5100',None))
        probe=self.k.calls.index('nslookup -p 5354 homensai-carry-probe.test 192.168.8.1')
        # a12-28 router fact (MT3000 GL 4.11 busybox): 'nslookup NAME 127.0.0.1:53' -> Invalid NS server address; '-p 53' works
        self.assertFalse([c for c in self.k.calls if c.startswith('nslookup') and re.search(r'\d:\d+$',c)],'no SERVER:PORT form')
        restore=next(i for i,c in enumerate(self.k.calls) if c.startswith('iptables-restore'))
        self.assertLess(probe,restore)
    # a12-29: the probe form, the waits and the timeout come from the capability map (capabilities.py); Lua twin 'a1229 ...'
    def caps(self,**kw):
        value=capabilities.defaults();value.update(known=True,**kw)
        self.assertTrue(capabilities.store(value,self.run_dir));capabilities.forget()
    def probes(self):return [c for c in self.k.calls if c.startswith('nslookup')]
    def test_a1229_default_is_dash_p_without_any_probe_command(self):
        self.assertEqual(self.install(),('5100',None))
        self.assertEqual(self.probes(),['nslookup -p 5354 homensai-carry-probe.test 192.168.8.1'])
        self.assertFalse([c for c in self.k.calls if c.startswith(('timeout','busybox','gzip'))],'a fake executor never runs a capability probe')
    def test_a1229_server_port_form_when_it_is_the_only_one(self):
        self.caps(nslookup_p=False,nslookup_server_port=True,nslookup_port='server_port')
        self.assertEqual(self.install(),('5100',None))
        self.assertEqual(self.probes(),['nslookup homensai-carry-probe.test 192.168.8.1:5354'])
        self.assertEqual(self.k.restored[0],PAYLOAD_CACHE,'the cache serves')
    def test_a1229_dash_port_equals_form_of_busybox_136(self):
        self.caps(nslookup_p=False,nslookup_port_eq=True,nslookup_server_port=True,nslookup_port='port_eq')
        self.assertEqual(self.install(),('5100',None))
        self.assertEqual(self.probes(),['nslookup -port=5354 homensai-carry-probe.test 192.168.8.1'])
    def test_a1229_dash_p_is_preferred_when_both_forms_work(self):
        self.caps(nslookup_p=True,nslookup_server_port=True,nslookup_port='p')
        self.install();self.assertEqual(self.probes(),['nslookup -p 5354 homensai-carry-probe.test 192.168.8.1'])
    def test_a1229_no_port_form_skips_the_cache_and_logs_once(self):
        self.caps(nslookup_p=False,nslookup_server_port=False,nslookup_port='none')
        self.assertEqual(self.install(),('5100',None))
        self.assertEqual(self.k.restored[0],PAYLOAD,'the redirect to 1.1.1.1:53 as before')
        self.assertEqual(self.probes(),[]);self.assertEqual(self.k.starts,[],'no instance started that nobody can prove')
        self.assertEqual(self.k.logged(),['logger -t homensai-vpn OWN-CARRY-DNS-CACHE-FAILED: nslookup-port-unsupported; LAN DNS to 1.1.1.1 through wgclient1'])
        self.k.calls=[];self.install();self.assertEqual(self.k.logged(),[],'once per configuration')
    def test_a1229_waits_are_whole_seconds_when_fractional_sleep_is_not_real(self):
        seen=[];x=lambda argv:seen.append(' '.join(argv)) or self.k(argv)
        self.assertFalse(own_carry._settle(x,self.run_dir,True))
        self.assertEqual(seen,['sleep 0.1']*own_carry.DNS_CACHE_WAIT)
        self.caps(sleep_fractional=False);del seen[:]
        self.assertFalse(own_carry._settle(x,self.run_dir,True))
        self.assertEqual(seen,['sleep 1'],'the same total wait, whole seconds')
    def test_a1229_only_the_real_executor_probes(self):
        with mock.patch.object(own_carry.capabilities,'ensure',return_value=capabilities.defaults()) as ensure:
            own_carry._caps(self.k,self.run_dir);ensure.assert_not_called()
            own_carry._caps(own_carry.execute,self.run_dir);ensure.assert_called_once_with(self.run_dir)
    def test_a1227_a_failed_probe_keeps_the_old_redirect_and_logs_once(self):
        self.k.dns=';; connection timed out; no servers could be reached'+chr(10)
        self.assertEqual(self.install(),('5100',None))
        self.assertEqual(self.k.restored[0],PAYLOAD,'the redirect to 1.1.1.1:53 as before')
        self.assertEqual(self.k.logged(),['logger -t homensai-vpn OWN-CARRY-DNS-CACHE-FAILED: probe failed; LAN DNS to 1.1.1.1 through wgclient1'])
        self.assertIsNone(own_carry.cache_pid(self.run_dir),'the unserviceable instance is stopped')
        self.k.calls=[];self.install()
        self.assertEqual(len(self.k.starts),1,'not retried by this process');self.assertEqual(self.k.logged(),[])
    def test_a1227_reconfiguration_never_leaves_the_redirect_on_a_closed_port(self):
        # finding 5: the serving instance was killed while PREROUTING still sent :53 to :5354; now the redirect goes back to the fallback first
        # (a12-41: a MOVED carrier is the case that still restarts the cache; another tunnel coming or going is a SIGHUP)
        self.install()
        self.install('ovpnclient1')
        self.assertEqual(self.k.kills,['4001'])
        self.assertNotIn(':5354',self.k.nat_at_kill[0]);self.assertIn('--to-destination 1.1.1.1:53',self.k.nat_at_kill[0])
        self.assertIn('--to-destination 192.168.8.1:5354',self.k.nat,'and back to the new instance')
        starts=[i for i,c in enumerate(self.k.calls) if c.startswith('dnsmasq ')]
        self.assertEqual(len(starts),2)
    def test_the_other_up_tunnel_and_a_move_reconfigure_it(self):
        self.install()
        self.install(others=['ovpnclient1'])
        # a12-41 (d): the other tunnel is a servers-file change + SIGHUP: the instance is not restarted, no redirect swap
        self.assertEqual(len(self.k.starts),1);self.assertEqual(self.k.kills,[]);self.assertEqual(self.k.hups,['4001'])
        self.assertEqual(self.servers(),SERVERS);self.assertEqual(self.conf(),CONF.replace('/var/run/homensai-vpn',self.run_dir))
        # a12-45 (Nano round 12 finding 2): the other tunnel's upstream exemption is asked for: ONE atomic rewrite with its row, the
        # redirect stays on the running cache (no fallback swap, no restart)
        self.assertEqual(len(self.k.restored),2);self.assertIn('-A HOMENSAI_CARRY_OUT -o ovpnclient1 -p udp -m udp --dport 53 -j ACCEPT',self.k.restored[1])
        self.assertIn('--to-destination 192.168.8.1:5354',self.k.restored[1]);self.assertNotIn('1.1.1.1:53',self.k.restored[1])
        self.k.calls=[];self.install(others=['ovpnclient1'])
        self.assertEqual(self.k.hups,['4001'],'unchanged: neither HUP nor restart');self.assertEqual(self.k.writes(),[])
        self.install(others=[]);self.assertEqual(self.k.hups,['4001','4001'],'the tunnel going away is a SIGHUP too');self.assertEqual(self.servers(),SERVERS_NONE)
        self.install(others=['ovpnclient1'])
        self.install('ovpnclient1',others=['wgclient1'])
        conf=self.conf()
        self.assertIn('server=1.1.1.1@ovpnclient1\nserver=9.9.9.9@ovpnclient1\n',conf);self.assertIn('server=1.1.1.1@wgclient1\n',self.servers())
        self.assertEqual(self.k.kills,['4001'],'a moved carrier restarts it')
        self.assertTrue(own_carry.intact('ovpnclient1',self.k.filter,self.k.nat,self.rules(),self.k.table(),'192.168.8.1')[0])
        self.k.ifindex('ovpnclient1','21')                                 # a re-created device: a new socket is needed
        self.install('ovpnclient1',others=['wgclient1']);self.assertEqual(len(self.k.starts),3);self.assertIn('ifindex 21',self.conf())
    def test_a1241_a_recreated_other_device_restarts_not_hup(self):
        # a socket bound to the old device is dead: a new ifindex of an OTHER tunnel is a restart, a new name is a SIGHUP
        self.install(others=['ovpnclient1']);self.assertEqual(len(self.k.starts),1)
        self.k.ifindex('ovpnclient1','31');self.k.calls=[]
        self.install(others=['ovpnclient1'])
        self.assertEqual(self.k.hups,[]);self.assertEqual(len(self.k.starts),2);self.assertIn('ifindex 31',self.servers())
    @unittest.skipUnless(hasattr(os,'geteuid'),'POSIX modes')
    def test_a1245_servers_file_is_readable_by_the_dnsmasq_that_dropped_root(self):
        # router 17.11.2026 (a1241/a1243 logread): 'dnsmasq[...]: cannot read /var/run/homensai-vpn/carry-dns.servers: Permission
        # denied' - dnsmasq reads the servers-file after it dropped root and the runtime directory is 0700: the file now lives in its own
        # 0755 directory, mode 0644 whatever the umask; every directory up to it can be searched by others
        os.chmod(self.run_dir,0o700)
        old=os.umask(0o077)
        try:self.install(others=['ovpnclient1'])
        finally:os.umask(old)
        sdir=self.run_dir+'-dns';sfile=os.path.join(sdir,'carry-dns.servers')
        self.assertEqual(stat.S_IMODE(os.stat(sdir).st_mode),0o755);self.assertEqual(stat.S_IMODE(os.stat(sfile).st_mode),0o644)
        self.assertTrue(os.stat(sfile).st_mode&stat.S_IROTH and os.stat(sdir).st_mode&stat.S_IXOTH,'readable by any user (dnsmasq/nobody)')
        self.assertIn('servers-file=%s'%sfile+chr(10),self.conf());self.assertEqual(self.servers(),SERVERS)
        self.assertFalse(os.path.exists(os.path.join(self.run_dir,'carry-dns.servers')),'never in the 0700 runtime directory')
        # a directory of an older install with a private mode is put right at the next write (SIGHUP path)
        os.chmod(sdir,0o700);self.install(others=[])
        self.assertEqual(stat.S_IMODE(os.stat(sdir).st_mode),0o755);self.assertEqual(stat.S_IMODE(os.stat(sfile).st_mode),0o644)
        self.assertEqual(self.k.hups,['4001'])
        # the file of a12-41..44 in the runtime directory goes with the cache
        with open(os.path.join(self.run_dir,'carry-dns.servers'),'w') as stream:stream.write('old')
        self.assertTrue(own_carry.cache_stop(self.k,self.run_dir))
        self.assertFalse(os.path.exists(os.path.join(self.run_dir,'carry-dns.servers')));self.assertFalse(os.path.exists(sfile))
    @unittest.skipUnless(hasattr(os,'symlink') and hasattr(os,'geteuid'),'POSIX')
    def test_a1245_a_symlinked_servers_directory_is_refused(self):
        target=os.path.join(self.tmp.name,'elsewhere');os.makedirs(target)
        os.symlink(target,self.run_dir+'-dns')
        self.assertIsNone(own_carry.dns_dir_ready(self.run_dir))
        self.assertEqual(self.install(),('5100',None))
        self.assertEqual(self.k.restored[0],PAYLOAD,'no cache without its own directory: the redirect to 1.1.1.1:53 as before')
        self.assertEqual(os.listdir(target),[]);self.assertEqual(self.k.starts,[])
    def test_a1245_the_production_servers_directory_is_outside_the_runtime_one(self):
        self.assertEqual(own_carry.dns_dir(own_carry.RUNTIME),'/var/run/homensai-vpn-dns')
        self.assertEqual(own_carry.dns_dir(own_carry.RUNTIME+'/'),'/var/run/homensai-vpn-dns')
        self.assertFalse(own_carry.dns_dir(own_carry.RUNTIME).startswith(own_carry.RUNTIME+'/'))
        self.assertEqual((own_carry.DNS_DIR_MODE,own_carry.DNS_SERVERS_MODE),(0o755,0o644))
    def test_a1241_hot_reloadable_rules(self):
        devs=[{'dev':'wgclient1','ifindex':'12'},{'dev':'ovpnclient1','ifindex':'14'}]
        self.assertTrue(own_carry.hot_reloadable(SERVERS_NONE,devs));self.assertTrue(own_carry.hot_reloadable(SERVERS,devs))
        self.assertFalse(own_carry.hot_reloadable(SERVERS.replace('14','15'),devs))
        self.assertFalse(own_carry.hot_reloadable(None,devs),'an unreadable file restarts')
    def test_a1241_upstream_questions_are_accepted_at_the_head_of_filter_output(self):
        # (a) EPERM 'failed to send packet' of the cache's upstream while GL re-marks: our chain (-I OUTPUT 1) accepts them first
        self.install(others=['ovpnclient1'])
        text=own_carry.payload('wgclient1','','','192.168.8.1',True,['ovpnclient1','br-lan','ovpnclient1','wgclient1'])
        rows=[l for l in text.split('\n') if l.startswith('-A HOMENSAI_CARRY_OUT ')]
        self.assertEqual(rows[0],'-A HOMENSAI_CARRY_OUT -o br-lan -p udp -m udp --sport 5354 -j RETURN')
        self.assertEqual(rows[1:],['-A HOMENSAI_CARRY_OUT -o %s -p %s -m %s --dport 53 -j ACCEPT'%(d,p,p) for d in ('wgclient1','ovpnclient1') for p in ('udp','tcp')])
        self.assertNotIn('HOMENSAI_CARRY_OUT -o br-lan -p udp -m udp --dport',text)
        self.assertEqual(own_carry.payload('wgclient1','','',None,True,['ovpnclient1']),PAYLOAD,'no cache: no exemption')
        self.assertEqual(own_carry.intact('wgclient1',self.k.filter,self.k.nat,self.rules(),self.k.table(),'192.168.8.1'),(True,None))
        # a carry written before a12-41 (no ACCEPT rows) is repaired once
        old=''.join(l+'\n' for l in self.k.filter.split('\n') if l and ' --dport 53 -j ACCEPT' not in l)
        self.assertEqual(own_carry.intact('wgclient1',old,self.k.nat,self.rules(),self.k.table(),'192.168.8.1'),(False,'OWN-DNS-CACHE'))
        # the hand-over (dns=False) asks for no DNS piece at all
        self.assertEqual(own_carry.intact('wgclient1',old,self.k.nat,self.rules(),self.k.table(),None,False),(True,None))
    def test_a1245_intact_asks_for_the_output_jump_on_top_and_every_tunnel_exemption(self):
        # Nano round 12 findings 1-2 (confirmed): a GL rule ahead of our OUTPUT jump, or a missing exemption row of the other tunnel
        # the cache asks through, left the carry 'intact' and the cache's upstream unprotected. Lua twin: 'a1245 dns cache: intact asks ...'
        self.install(others=['ovpnclient1'])
        args=(self.k.nat,self.rules(),self.k.table(),'192.168.8.1')
        self.assertEqual(own_carry.intact('wgclient1',self.k.filter,*args,True,['ovpnclient1']),(True,None))
        behind=self.k.filter.replace('-A OUTPUT -j HOMENSAI_CARRY_OUT\n','-A OUTPUT -j zone_gl_out\n-A OUTPUT -j HOMENSAI_CARRY_OUT\n')
        self.assertNotEqual(behind,self.k.filter)
        self.assertEqual(own_carry.intact('wgclient1',behind,*args,True,['ovpnclient1']),(False,'OWN-DNS-CACHE'))
        repaired=own_carry.payload('wgclient1',behind,self.k.nat,'192.168.8.1',True,['ovpnclient1'])
        self.assertIn('-D OUTPUT -j HOMENSAI_CARRY_OUT\n-I OUTPUT 1 -j HOMENSAI_CARRY_OUT\n',repaired,'the repair puts it back on top')
        lost=''.join(l+'\n' for l in self.k.filter.split('\n') if l and '-o ovpnclient1 -p' not in l)
        self.assertEqual(own_carry.intact('wgclient1',lost,*args,True,['ovpnclient1']),(False,'OWN-DNS-CACHE'))
        self.assertEqual(own_carry.intact('wgclient1',lost,*args,True,[]),(True,None),'a tunnel that went away is not asked for')
    def test_a1241_output_jump_back_to_the_top_failed_fallback_and_refused_hup(self):
        """a12-41: (Nano round 10 G1) a written chain puts its OUTPUT jump back to the top in the same transaction; (Nano round 9 P3
        dns-fallback-unchecked) a failed fallback never kills the serving instance. Lua twin: test_own_carry.lua
        'a1241 dns cache: output jump on top, failed fallback, refused HUP'."""
        behind=own_carry.payload('wgclient1','-A OUTPUT -j zone_x\n-A OUTPUT -j HOMENSAI_CARRY_OUT\n','','192.168.8.1')
        self.assertIn('-D OUTPUT -j HOMENSAI_CARRY_OUT\n-I OUTPUT 1 -j HOMENSAI_CARRY_OUT\n',behind)
        ahead=own_carry.payload('wgclient1','-A OUTPUT -j HOMENSAI_CARRY_OUT\n-A OUTPUT -j zone_x\n','','192.168.8.1')
        self.assertNotIn('-D OUTPUT',ahead);self.assertNotIn('-I OUTPUT 1',ahead)
        self.install()
        with mock.patch.object(own_carry,'_dns_fallback',lambda x,runtime:False):self.install('ovpnclient1')
        self.assertEqual(self.k.kills,[],'never killed while the redirect may point to it')
        self.assertTrue(any('OWN-CARRY-DNS-CACHE-FAILED: dns-fallback;' in line for line in self.k.logged()),self.k.logged())
    def test_a1241_a_refused_hup_restarts_the_cache(self):
        """a12-41 (Nano round 10 G1): the pid is read once; a SIGHUP that is refused (the instance went) restarts the cache."""
        self.install()
        x=lambda argv:(1,'') if argv[:2]==['kill','-HUP'] else self.k(argv)
        own_carry.install('wgclient1',x,self.run_dir,{'others':['ovpnclient1']})
        self.assertEqual(len(self.k.starts),2,'a refused SIGHUP: the instance is restarted');self.assertEqual(self.servers(),SERVERS)
    def test_a_dead_instance_is_restarted_without_an_iptables_write(self):
        self.install();os.unlink(os.path.join(self.tmp.name,'proc','4001','cmdline'));self.k.calls=[]
        self.assertEqual(self.install(),('5100',None))
        self.assertEqual(len(self.k.starts),2);self.assertEqual(self.k.writes(),[])
    def test_fail_safe_keeps_the_old_redirect_and_logs_once(self):
        self.k.start_rc=1
        self.assertEqual(self.install(),('5100',None))
        self.assertEqual(self.k.restored[0],PAYLOAD,'the redirect to 1.1.1.1:53 as before')
        self.assertEqual(self.k.logged(),['logger -t homensai-vpn OWN-CARRY-DNS-CACHE-FAILED: start rc 1; LAN DNS to 1.1.1.1 through wgclient1'])
        self.assertFalse(os.path.exists(os.path.join(self.run_dir,'carry-dns.conf')))
        self.assertEqual(own_carry.intact('wgclient1',self.k.filter,self.k.nat,self.rules(),self.k.table()),(True,None))
        self.k.calls=[];self.install()
        self.assertEqual(len(self.k.starts),1,'not retried by this process');self.assertEqual(self.k.logged(),[]);self.assertEqual(self.k.writes(),[])
        self.k.start_rc=0;self.install(others=['ovpnclient1'])
        self.assertEqual(len(self.k.starts),2,'a new configuration is tried');self.assertIn('--to-destination 192.168.8.1:5354',self.k.nat)
    def test_fail_safe_without_a_lan_address_or_ifindex(self):
        self.k.addr=''
        self.install();self.assertEqual(self.k.starts,[]);self.assertEqual(self.k.restored[0],PAYLOAD)
        self.assertEqual(self.k.logged(),['logger -t homensai-vpn OWN-CARRY-DNS-CACHE-FAILED: no LAN address; LAN DNS to 1.1.1.1 through wgclient1'])
        own_carry.cache_memo=None;self.k.addr=Kernel().addr;os.unlink(os.path.join(self.tmp.name,'net','wgclient1','ifindex'));self.k.calls=[]
        self.install();self.assertEqual(self.k.starts,[])
        self.assertEqual(self.k.logged(),['logger -t homensai-vpn OWN-CARRY-DNS-CACHE-FAILED: no ifindex of wgclient1; LAN DNS to 1.1.1.1 through wgclient1'])
    def test_remove_takes_the_redirect_first_then_the_cache(self):
        self.install();self.assertTrue(own_carry.present(self.k,self.run_dir))
        self.assertTrue(own_carry.remove(self.k,self.run_dir))
        redirect=self.k.calls.index('iptables -w 5 -t nat -D PREROUTING -j HOMENSAI_CARRY_DNS')
        accept=self.k.calls.index('iptables -w 5 -t filter -D INPUT -j HOMENSAI_CARRY_IN')
        kill=self.k.calls.index('kill 4001')
        self.assertLess(redirect,accept);self.assertLess(accept,kill)
        self.assertFalse(own_carry.present(self.k,self.run_dir));self.assertEqual(os.listdir(self.run_dir),[])
        self.assertNotIn('HOMENSAI_CARRY_IN',self.k.filter)
    def test_a_leftover_cache_alone_is_present_and_goes(self):
        self.install();self.k.filter=self.k.nat='';self.k.own=[]
        self.assertTrue(own_carry.present(self.k,self.run_dir),'the instance alone')
        self.assertTrue(own_carry.remove(self.k,self.run_dir));self.assertIn('kill 4001',self.k.calls)
        self.assertFalse(own_carry.present(self.k,self.run_dir))
    def test_a_foreign_pid_is_never_killed(self):
        self.install();os.makedirs(os.path.join(self.tmp.name,'proc','77'))
        with open(os.path.join(self.tmp.name,'proc','77','cmdline'),'wb') as stream:stream.write(b'/usr/sbin/dnsmasq\0-C\0/var/etc/dnsmasq.conf.cfg01411c\0')
        with open(os.path.join(self.run_dir,'carry-dns.pid'),'w') as stream:stream.write('77\n')
        self.assertIsNone(own_carry.cache_pid(self.run_dir))
        own_carry.remove(self.k,self.run_dir);self.assertNotIn('kill 77',self.k.calls)
    def test_backend_others_are_the_other_up_pair_tunnels(self):
        linux=n.Linux.__new__(n.Linux)
        pair=[{'id':'A','interface':'wgclient1'},{'id':'B','interface':'ovpnclient1'},{'id':'C','interface':'wgclient2'}]
        with mock.patch.object(n.Linux,'carry_pair',lambda self:pair,create=True), \
             mock.patch.object(n.Linux,'tunnel_up',lambda self,m:m['id']!='C',create=True), \
             mock.patch.object(n.Linux,'tunnel_device',lambda self,m:m['interface'],create=True):
            self.assertEqual(linux._carry_others('wgclient1'),['ovpnclient1'])
        def broken(self):raise OSError('ubus')
        with mock.patch.object(n.Linux,'carry_pair',broken,create=True):self.assertEqual(linux._carry_others('wgclient1'),[])


def boot_resume_module(holder):
    module=types.ModuleType('boot_resume')
    module.wanted=lambda:holder[0]
    return module


class OwnFake:
    def __init__(self,events,profiles,devs):
        self.events=events;self.profiles=list(profiles);self.devs=dict(zip(profiles,devs))
        self.up={x:True for x in profiles};self.probe={x:True for x in profiles}
        self.graph=False;self.first='t1';self.ready=False;self.present=False
    def carry_platform(self):return True
    def policy(self):return {'settings':{}}
    def carry_pair(self):return [{'id':x,'interface':self.devs[x]} for x in self.profiles]
    def tunnel_up(self,member):return self.up[member['id']]
    def tunnel_device(self,member):return member['interface']
    def recheck(self,ident,seconds):self.events.append(('probe',ident));return self.probe[ident]
    def carry_view(self):
        self.events.append(('view',))
        if not self.graph:raise n.Refused('BOOT-CARRY-GRAPH')
        return {'profiles':list(self.profiles),'tunnels':['t1','t2'],'kernel_first':self.first}
    def carry_build(self):self.events.append(('build',));raise n.Refused('VENDOR-WORKER-BUSY')
    def carry_swap(self,ident):self.events.append(('swap',ident));self.first='t1' if ident==self.profiles[0] else 't2'
    def own_install(self,dev):
        self.events.append(('install',dev))
        if dev in getattr(self,'refuse',()):raise n.Refused('OWN-CARRY-IPTABLES')
        self.present=True;return '1001'
    def own_remove(self):
        self.events.append(('remove',))
        if getattr(self,'stuck',False):return False
        self.present=False;return True
    def own_present(self):return self.present
    def own_ready(self,dev):self.events.append(('ready',dev));return self.ready
    def flow_reset(self,old,new):self.events.append(('reset',old,new));return {'code':'FLOW-RESET-DONE','deleted':3}
    def health(self,ident):raise AssertionError('health is never called by the own carry')


class OwnStepTests(unittest.TestCase):
    def make(self,profiles=('A','B'),devs=('wgclient1','ovpnclient1')):
        self.events=[];self.clock=[74.0];self.marker=None;self.wanted=[True];self.phase=[None]
        self.backend=OwnFake(self.events,profiles,devs)
        def store(row):
            self.marker=dict(row,boot_id='b');return dict(self.marker)
        patches=(mock.patch.object(pair_auto,'_uptime',lambda:self.clock[0]),
                 mock.patch.object(pair_auto,'carry_marker',lambda:dict(self.marker) if self.marker else None),
                 mock.patch.object(pair_auto,'carry_store',store),
                 mock.patch.object(pair_auto,'boot_carry',lambda member,role:None),
                 mock.patch.object(pair_auto,'fast_boot_write',lambda state,carrier=None:None),
                 mock.patch.object(pair_auto,'carry_log',lambda text:self.events.append(('log',text))),
                 mock.patch.object(pair_auto,'boot_step',lambda text:None),
                 mock.patch.object(pair_auto,'read_state',lambda:None),
                 mock.patch.object(pair_auto,'carry_session_live',lambda:False),
                 mock.patch.object(pair_auto,'carry_session_mark',lambda:None),
                 mock.patch.object(n,'journal_read',lambda:{'phase':self.phase[0]}),
                 mock.patch.dict(sys.modules,{'boot_resume':boot_resume_module(self.wanted)}))
        for patcher in patches:
            patcher.start();self.addCleanup(patcher.stop)
        pair_own.own_uptime_reset();self.addCleanup(pair_own.own_uptime_reset)  # a12-24 review E2: the uptime memo is per process
    def names(self):return [e[0] for e in self.events]
    def installs(self):
        """The placements: a12-20 repairs (the read-first own_install of the same carrier at every check) are folded in."""
        out=[]
        for e in self.events:
            if e[0]=='install' and (not out or out[-1]!=e[1]):out.append(e[1])
        return out
    def logs(self,text):return [e[1] for e in self.events if e[0]=='log' and text in e[1]]
    def last(self,name):return max(i for i,e in enumerate(self.events) if e[0]==name)
    def step(self):return pair_auto.own_step(self.backend)

    def test_no_own_support_falls_back_to_the_a1210_path(self):
        self.make();install=OwnFake.own_install;del OwnFake.own_install
        try:self.assertEqual(self.step(),'NONE')
        finally:OwnFake.own_install=install
    def test_carry_at_tunnel_up_while_the_vendor_worker_is_busy(self):
        self.make()
        self.assertEqual(self.step(),'OWN-ON')
        self.assertEqual(self.installs(),['wgclient1'])
        self.assertNotIn('build',self.names())
        self.assertTrue(self.marker['own']);self.assertEqual(self.marker['carrier'],'A');self.assertEqual(self.marker['own_at'],74.0)
        self.assertTrue(any(e[0]=='log' and 'fast boot: own carry on A at 74 s' in e[1] for e in self.events))
    def test_handoff_only_after_gl_is_verified_twice(self):
        # a12-20: before the session of this boot begins (OWN_BEGIN_WAIT from own_at) there is no hand-off at all (OWN-BEGIN-WAIT)
        self.make();self.step();W=74.0+pair_own.OWN_BEGIN_WAIT
        self.clock[0]=W
        self.assertEqual(self.step(),'OWN')
        self.assertNotIn('remove',self.names())
        self.backend.ready=True;self.backend.graph=True;self.clock[0]=W+1
        self.assertEqual(self.step(),'OWN-GL-SEEN')
        self.assertNotIn('remove',self.names())
        self.clock[0]=W+6
        self.assertEqual(self.step(),'HANDED')
        self.assertLess(self.last('ready'),self.last('remove'))
        self.assertLess(self.last('view'),self.last('remove'))
        self.assertFalse(self.marker['own']);self.assertTrue(self.marker['done']);self.assertEqual(self.marker['handed_at'],W+6)
        self.assertTrue(self.logs('fast boot: own carry handed to GL at %d s'%int(W+6)))
    def test_stop_removes(self):
        self.make();self.step()
        self.wanted[0]=False
        self.assertEqual(self.step(),'BOOT-CARRY-NOT-WANTED')
        self.assertIn('remove',self.names());self.assertFalse(self.marker['own']);self.assertTrue(self.marker['done'])
    def test_a1220_the_session_begin_never_releases_the_carry(self):
        # a12-11 / P7-boot: the begin kept the carry while GL's path was not ready and released it once the stock graph routed the LAN
        # by the carrier. a12-20 (plug alpha12-18 P2: gaps right after the carry went before the resumed begin): the begin never
        # releases - begin keeps its guard VPN-only on the carry (own_vpn_guard) and own_step's SESSION-GL releases after the proof.
        self.make();self.step()
        for ready,graph,first in ((False,False,'t1'),(True,False,'t1'),(True,True,'t2'),(True,True,'t1')):
            self.backend.ready=ready;self.backend.graph=graph;self.backend.first=first
            self.assertTrue(pair_auto.fast_carry_release(self.backend))
            self.assertNotIn('remove',self.names());self.assertNotIn('swap',self.names());self.assertTrue(self.marker['own'])
        self.assertEqual(len(self.logs('own carry kept at the begin of the session')),1,'one line per boot')
        self.assertEqual(self.marker['begin_kept'],74.0)
        self.assertTrue(pair_auto.own_session_release(self.backend))
        with mock.patch.object(pair_auto,'carry_marker',mock.Mock(side_effect=OSError('ram'))):
            self.assertTrue(pair_auto.own_session_release(self.backend),'nothing is changed: the begin may go on')
    def test_begin_guard_vpn_only_while_the_own_carry_is_on_an_up_tunnel(self):
        # P7-boot (plug data alpha12-10 P7a/P1c/P10/P9b): begin's self-releasing FULL block (nft forward hook, priority -310, before our
        # iptables chains) dropped the LAN an own carry of this boot carried. own_vpn_guard: begin keeps VPN-only on the up tunnels.
        self.make()
        self.backend.devices=lambda:['wgclient1']
        self.assertFalse(pair_auto.own_vpn_guard(self.backend))   # no own carry: begin's full block as before
        self.step()
        self.assertTrue(pair_auto.own_vpn_guard(self.backend))
        self.backend.devices=lambda:['ovpnclient1']
        self.assertFalse(pair_auto.own_vpn_guard(self.backend))   # the carrier's tunnel is not up: the full block
        def unverified():raise n.Refused('GUARD-DEVICE-UNVERIFIED')
        self.backend.devices=unverified
        self.assertFalse(pair_auto.own_vpn_guard(self.backend))   # missing data never becomes VPN-only
        self.backend.devices=lambda:['wgclient1']
        self.wanted[0]=False;self.step()                          # Stop: the own carry goes, the full block again
        self.assertFalse(pair_auto.own_vpn_guard(self.backend))
    def test_calm_boot_session_of_this_boot_does_not_block_the_own_carry(self):
        # a12-10 field bug: carry_session_live() was true (resume Start at ~55 s) -> early carry 'SESSION', internet only at ~215 s
        self.make()
        with mock.patch.object(pair_auto,'read_state',lambda:{'phase':'STARTING'}),mock.patch.object(pair_auto,'carry_session_live',lambda:True):
            self.assertEqual(self.step(),'OWN-ON')
        self.assertEqual(self.installs(),['wgclient1'])
    def test_leftover_cleanup_at_start(self):
        self.make();self.backend.present=True
        self.assertEqual(pair_auto.own_cleanup_start(self.backend),'REMOVED');self.assertIn('remove',self.names())
        self.backend.present=True;self.marker={'own':True,'carrier':'A','dev':'wgclient1'}
        self.assertEqual(pair_auto.own_cleanup_start(self.backend),'KEPT')
        self.backend.present=False
        self.assertEqual(pair_auto.own_cleanup_start(self.backend),'CLEAN')
    def test_probe_fail_moves_to_the_other_tunnel_then_kept_never_wan(self):
        self.make();self.step()
        self.backend.probe['A']=False
        self.clock[0]=80.0;self.assertEqual(self.step(),'OWN-BEGIN-WAIT')
        self.clock[0]=86.0;self.assertEqual(self.step(),'OWN-ON')
        self.assertEqual(self.installs(),['wgclient1','ovpnclient1']);self.assertEqual(self.marker['carrier'],'B')
        self.assertNotIn('remove',self.names(),'a12-20: make-before-break')
        self.assertEqual([e for e in self.events if e[0]=='reset'],[('reset','A','B')])
        self.backend.probe['B']=False
        self.clock[0]=92.0;self.step()
        # a12-20 (plug alpha12-18 P1 19:33: 'removed (PROBE)' then a new carry 2.2 s later -> a 7.5 s gap): never released to nothing
        self.clock[0]=98.0;self.assertEqual(self.step(),'OWN-BEGIN-WAIT')
        self.assertNotIn('remove',self.names())
        self.assertEqual(self.installs(),['wgclient1','ovpnclient1'])
        self.assertTrue(self.marker['own']);self.assertEqual(self.marker['probe_kept'],98.0)
        self.assertEqual(len(self.logs('own carry kept on B at 98 s (probe failing, no other carrier)')),1)
    def test_p3_held_journal_stays_on_the_working_primary(self):
        self.make(profiles=('R','P'),devs=('ovpnclient1','wgclient1'))
        self.phase[0]='HELD-ON-RESERVE';self.backend.probe['R']=False
        self.assertEqual(self.step(),'OWN-ON')
        self.assertEqual(self.installs(),['wgclient1']);self.assertTrue(self.marker['stay'])
        self.backend.ready=True;self.backend.graph=True
        self.clock[0]=80.0;self.assertEqual(self.step(),'OWN-BEGIN-WAIT','a12-20: no hand-off before the session begins')
        W=74.0+pair_own.OWN_BEGIN_WAIT
        self.clock[0]=W;self.assertEqual(self.step(),'OWN-GL-SEEN')
        self.clock[0]=W+6;self.assertEqual(self.step(),'HANDED')
        self.assertIn(('swap','P'),self.events)
        self.assertTrue(self.marker['swapped']);self.assertTrue(self.marker['stay']);self.assertFalse(self.marker['done'])
        pair_auto._carry_checked[0]=None;self.clock[0]=W+226
        self.assertEqual(pair_auto.fast_carry_tick(self.backend),'STAY')
        self.assertEqual([e for e in self.events if e[0]=='swap'],[('swap','P')])
    # a12-19 C (plug 12.11.2026 alpha12-18 P10/P9: the own carry on OpenVPN, the client's first HTTPS ~29 s after it, ~12 s on
    # WireGuard): WireGuard carries first when both are up; a fresh OpenVPN waits OWN_WG_GRACE s for WireGuard; any first VPN after it
    def test_a1219_wireguard_first_when_both_are_up(self):
        self.make(profiles=('R','P'),devs=('ovpnclient1','wgclient1'))
        self.assertEqual(self.step(),'OWN-ON')
        self.assertEqual(self.installs(),['wgclient1']);self.assertEqual(self.marker['carrier'],'P')
        self.assertEqual([e for e in self.events if e[0]=='probe'],[('probe','P')])
    def test_a1219_wireguard_probe_failing_openvpn_carries(self):
        # a12-21 A (changed consciously): WireGuard is placed FIRST (no probe before it), its probe right after fails -> OpenVPN takes
        # the carry make-before-break (was: probe-first, only OpenVPN installed); a12-26 C: once the failures span OWN_FAIL_SPAN s
        self.make(profiles=('R','P'),devs=('ovpnclient1','wgclient1'));self.backend.probe['P']=False
        self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.installs(),['wgclient1'])
        self.clock[0]=75.0;self.step();self.clock[0]=77.0
        self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.installs(),['wgclient1','ovpnclient1'])
        self.assertEqual(self.marker['carrier'],'R');self.assertNotIn('remove',self.names())
        self.assertEqual([e for e in self.events if e[0]=='reset'],[('reset','P','R')])
    def test_a1219_a_fresh_openvpn_waits_for_wireguard_then_any_first_vpn(self):
        self.make();self.backend.up['A']=False;ages={'B':3}
        self.backend.tunnel_uptime=lambda member:ages.get(member['id'])
        self.assertEqual(self.step(),'WAIT');self.assertEqual(self.installs(),[])
        self.assertNotIn('probe',self.names())
        ages['B']=pair_own.OWN_WG_GRACE
        self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.installs(),['ovpnclient1'])
    def test_a1239_the_wireguard_grace_is_five_seconds(self):
        # a12-39 (owner decision 16.11.2026): OWN_WG_GRACE 8 -> 5 s; a fresh OpenVPN 4 s old still waits, 5 s old carries
        self.assertEqual(pair_own.OWN_WG_GRACE,5)
        self.make();self.backend.up['A']=False;ages={'B':4}
        self.backend.tunnel_uptime=lambda member:ages.get(member['id'])
        self.assertEqual(self.step(),'WAIT');self.assertEqual(self.installs(),[])
        ages['B']=5
        self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.installs(),['ovpnclient1'])
    def test_a1219_wireguard_up_within_the_grace_carries(self):
        self.make();self.backend.up['A']=False;ages={'B':3}
        self.backend.tunnel_uptime=lambda member:ages.get(member['id'])
        self.assertEqual(self.step(),'WAIT')
        self.backend.up['A']=True
        self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.installs(),['wgclient1'])
    def test_a1219_unknown_uptime_or_no_wireguard_member_never_waits(self):
        self.make();self.backend.up['A']=False
        self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.installs(),['ovpnclient1'])
        self.make(profiles=('R','S'),devs=('ovpnclient1','ovpnclient2'));self.backend.up['R']=False
        self.backend.tunnel_uptime=lambda member:1
        self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.installs(),['ovpnclient2'])
        self.make();self.backend.up['A']=False
        def broken(member):raise OSError('ubus')
        self.backend.tunnel_uptime=broken
        self.assertEqual(self.step(),'OWN-ON')
    def test_a1219_a_held_reserve_or_a_rollback_keeps_the_saved_order_and_never_waits(self):
        for phase in ('HELD-ON-RESERVE','COMMITTED'):
            self.make(profiles=('R','P'),devs=('ovpnclient1','wgclient1'));self.phase[0]=phase
            self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.installs(),['ovpnclient1'],phase)
            self.make();self.phase[0]=phase;self.backend.up['A']=False;self.backend.tunnel_uptime=lambda member:1
            self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.installs(),['ovpnclient1'],phase)
        self.make(profiles=('R','P'),devs=('ovpnclient1','wgclient1'));self.phase[0]='ROLLED-BACK'
        self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.installs(),['wgclient1'],'a settled journal prefers WireGuard')
    def test_a1219_a_move_after_failed_probes_never_waits(self):
        self.make();self.step();self.backend.probe['A']=False;self.backend.tunnel_uptime=lambda member:1
        self.clock[0]=80.0;self.step()
        self.clock[0]=86.0;self.assertEqual(self.step(),'OWN-ON')
        self.assertEqual(self.installs(),['wgclient1','ovpnclient1'])
    def test_watch_ends_on_handed(self):
        self.make();self.backend.ready=True;self.backend.graph=True
        def sleep(seconds):self.clock[0]+=3
        with mock.patch.object(pair_auto,'carry_lock',lambda:'tok'),mock.patch.object(pair_auto,'carry_unlock',lambda token:None):
            self.assertEqual(pair_auto.carry_watch(self.backend,'wgclient1',sleep),'HANDED')
        self.assertEqual(self.installs(),['wgclient1'])



class BootStartTests(unittest.TestCase):
    """boot-B (owner decision 11.11.2026 18:41; plug data alpha12-10 P7a/P1c/P10/P9b, the type B boots): no tunnel at the boot, the
    first one only from the resume's Start (`wgclient1 setting up` at ~139.6 s), LAN internet at ~200-213 s. With the owner's Auto
    on before the cut (resume marker, no newer Stop latch), boot_mode 'fast' and a settled journal, our service start brings up the
    FIRST tunnel of the saved pair (one `ubus ... up`, no UCI write); the own carry then takes it after ONE quick probe."""
    make=OwnStepTests.make;names=OwnStepTests.names;installs=OwnStepTests.installs;step=OwnStepTests.step
    logs=OwnStepTests.logs;last=OwnStepTests.last

    def ready(self,**kw):
        self.make(**kw)
        for x in self.backend.up:self.backend.up[x]=False
        self.started=[]
        def start(member):
            self.events.append(('start',member['interface']));self.started.append(member['interface']);return True
        self.backend.tunnel_start=start
    def boot(self):return pair_auto.own_boot_start(self.backend)
    def probes(self):return [e for e in self.events if e[0]=='probe']

    def test_type_b_starts_both_tunnels_of_the_pair_then_one_probe_carries(self):
        # a12-14 A2 (owner 12.11.2026): both tunnels of the pair start at once; the first that passes ONE probe carries
        self.ready()
        self.assertEqual(self.boot(),'STARTED')
        self.assertEqual(self.started,['wgclient1','ovpnclient1'],'both tunnels, saved order')
        self.assertEqual(self.probes(),[]);self.assertNotIn('install',self.names())
        self.assertTrue(any(e[0]=='log' and 'tunnels A, B started' in e[1] for e in self.events))
        self.assertEqual(self.step(),'WAIT')                 # netifd still sets it up
        self.backend.up['A']=True;self.clock[0]=79.0
        self.assertEqual(self.step(),'OWN-ON')
        self.assertEqual(self.probes(),[('probe','A')],'ONE quick probe');self.assertEqual(self.installs(),['wgclient1'])
    def test_type_a_the_tunnel_gl_brought_up_is_left_alone_and_the_other_is_started(self):
        for up,other in (('A','ovpnclient1'),('B','wgclient1')):
            self.ready();self.backend.up[up]=True
            self.assertEqual(self.boot(),'STARTED');self.assertEqual(self.started,[other])
        self.ready();self.backend.up['A']=True;self.backend.up['B']=True
        self.assertEqual(self.boot(),'UP');self.assertEqual(self.started,[])
    def test_auto_off_stopped_or_same_mode_starts_nothing(self):
        self.ready();self.wanted[0]=False
        self.assertEqual(self.boot(),'BOOT-CARRY-NOT-WANTED');self.assertEqual(self.started,[])
        self.ready();self.backend.policy=lambda:{'settings':{'boot_mode':'same'}}
        self.assertEqual(self.boot(),'MODE');self.assertEqual(self.started,[])
        self.ready();self.backend.carry_platform=lambda:False
        self.assertEqual(self.boot(),'BOOT-CARRY-PLATFORM');self.assertEqual(self.started,[])
    def test_a1265_open_return_starts_the_pair(self):
        # a12-65 B1 (B-DIAG B1b): an open journal of a confirmed return (COMMITTED, current role the primary) starts the pair tunnels like
        # a settled one; any other COMMITTED journal stays JOURNAL. Lua: test_own_carry.lua 'a12-65: the open journal ...'
        self.ready();self.phase[0]='COMMITTED'
        with mock.patch.object(pair_auto,'open_return',lambda journal:True):self.assertEqual(self.boot(),'STARTED')
        self.assertEqual(len(self.started),2)
        self.ready();self.phase[0]='COMMITTED'
        self.assertEqual(self.boot(),'JOURNAL');self.assertEqual(self.started,[])
    def test_stop_after_the_start_cancels_the_carry(self):
        self.ready();self.assertEqual(self.boot(),'STARTED')
        self.wanted[0]=False;self.backend.up['A']=True
        self.assertEqual(self.step(),'BOOT-CARRY-NOT-WANTED');self.assertNotIn('install',self.names())
    def test_missing_or_unsafe_data_does_nothing(self):
        def refused():raise n.Refused('BOOT-CARRY-ORDER')
        self.ready();self.backend.carry_pair=refused
        self.assertEqual(self.boot(),'BOOT-CARRY-ORDER');self.assertEqual(self.started,[])
        self.ready();self.marker={'early':True,'done':True,'carrier':'A'}
        self.assertEqual(self.boot(),'NONE');self.assertEqual(self.started,[])
        for phase in ('HELD-ON-RESERVE','COMMITTED','APPLYING','RESTORING','RELEASE-PENDING'):
            self.ready();self.phase[0]=phase
            self.assertEqual(self.boot(),'JOURNAL',phase);self.assertEqual(self.started,[])
        self.ready();self.clock[0]=float(pair_auto.FAST_CARRY_WINDOW+1)
        self.assertEqual(self.boot(),'WINDOW');self.assertEqual(self.started,[])
        self.ready()
        with mock.patch.object(pair_auto,'carry_session_live',lambda:True):self.assertEqual(self.boot(),'SESSION')
        self.assertEqual(self.started,[])
        self.ready();del self.backend.tunnel_start
        self.assertEqual(self.boot(),'NONE')
        self.ready();self.backend.tunnel_start=lambda member:False
        self.assertEqual(self.boot(),'START-REFUSED')
        self.ready()
        def broken():raise OSError('boot_id')
        with mock.patch.object(pair_auto,'carry_marker',broken):self.assertEqual(self.boot(),'ERROR')
        self.assertEqual(self.started,[])
    def test_the_backend_start_never_restarts_a_client_and_writes_no_uci(self):
        import json
        backend=n.Linux();calls=[];status=[{'up':False,'pending':False}]
        def command(argv,timeout=5):
            calls.append(argv)
            if argv[:2]==['uci','-q']:return b'0\n'
            if argv[-1]=='status':return json.dumps(status[0]).encode()
            return b''
        with mock.patch.object(n,'command',command):
            self.assertTrue(backend.tunnel_start({'id':'A','interface':'wgclient1'}))
            self.assertEqual(calls[-1],['ubus','-t','3','call','network.interface.wgclient1','up'])
            for state in ({'up':True},{'pending':True},{'available':False}):
                calls.clear();status[0]=dict({'up':False,'pending':False},**state)
                self.assertFalse(backend.tunnel_start({'id':'A','interface':'wgclient1'}),state)
                self.assertNotIn('up',[c[-1] for c in calls])
            calls.clear();status[0]={'up':False,'pending':False}
            for bad in ({'interface':'br-lan'},{'interface':'wan'},{'interface':'wgclient1;reboot'},{},None):
                self.assertFalse(backend.tunnel_start(bad))
            self.assertEqual(calls,[])
        with mock.patch.object(n,'command',lambda argv,timeout=5:b'1\n' if argv[:2]==['uci','-q'] else b'{"up":false}'):
            self.assertFalse(backend.tunnel_start({'id':'A','interface':'wgclient1'}),'disabled by the owner: never started')
        self.assertFalse(any(c[0]=='uci' and c[1] in ('set','commit') for c in calls))


    def test_a1219_the_backend_tunnel_uptime_reads_netifd(self):
        import json
        backend=n.Linux();status=[{'up':True,'uptime':5}];calls=[]
        def command(argv,timeout=5):
            calls.append(argv);return json.dumps(status[0]).encode()
        with mock.patch.object(n,'command',command):
            self.assertEqual(backend.tunnel_uptime({'id':'B','interface':'ovpnclient1'}),5)
            self.assertEqual(calls[-1],['ubus','-t','3','call','network.interface.ovpnclient1','status'])
            for state in ({'up':False,'uptime':5},{'up':True},{'up':True,'uptime':'5'},{'up':True,'uptime':-1},{'up':True,'uptime':True}):
                status[0]=state;self.assertIsNone(backend.tunnel_uptime({'id':'B','interface':'ovpnclient1'}),state)
            calls.clear()
            for bad in ({'interface':'wgclient1;reboot'},{},None):self.assertIsNone(backend.tunnel_uptime(bad))
            self.assertEqual(calls,[])
        with mock.patch.object(n,'command',lambda argv,timeout=5:b'not json'):
            self.assertIsNone(backend.tunnel_uptime({'id':'B','interface':'ovpnclient1'}))


class RollbackCarryTests(unittest.TestCase):
    """P2 (plug data alpha12-10 P2a/P2b: power cut during APPLYING to the reserve): tunnels up at 67-75 s, the boot rollback of the
    interrupted switch waits ROLLBACK-BOOT-RETRY: KERNEL-POLICY-UNVERIFIED from ~101/107 s to ~160/168 s, the LAN has no internet.
    The supervisor marks the rollback of this boot (carry-rollback.json {boot_id, tx}) and the own carry takes the LAN first; the
    hand-off waits for ROLLED-BACK (no swap of mangle ROUTE_POLICY under the rollback). A live switch is never carried."""
    make=OwnStepTests.make;names=OwnStepTests.names;installs=OwnStepTests.installs;step=OwnStepTests.step
    logs=OwnStepTests.logs;last=OwnStepTests.last
    TX='ab'*16

    def ready(self):
        self.make();self.phase[0]='APPLYING';self.mark=[None]
        p=mock.patch.object(n,'journal_read',lambda:{'phase':self.phase[0],'tx':self.TX});p.start();self.addCleanup(p.stop)
        def live(journal):
            return (isinstance(journal,dict) and journal.get('phase') in pair_auto.ROLLBACK_PHASES and self.mark[0] is not None
                    and self.mark[0]==journal.get('tx'))
        p=mock.patch.object(pair_auto,'carry_rollback_live',live);p.start();self.addCleanup(p.stop)

    def test_a_live_switch_is_never_carried(self):
        self.ready()
        for phase in ('ARMED','APPLYING','WAIT-CLIENT','RESTORING'):
            self.phase[0]=phase;self.assertEqual(self.step(),'JOURNAL',phase)
        self.mark[0]='cd'*16;self.assertEqual(self.step(),'JOURNAL','the mark of another transaction')
        self.assertEqual(self.installs(),[])
    def test_the_interrupted_switch_is_carried_first_and_handed_off_only_after_the_rollback(self):
        self.ready();self.mark[0]=self.TX
        self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.installs(),['wgclient1'])
        self.backend.ready=True;self.backend.graph=True;self.backend.first='t2'
        for clock,phase in ((80.0,'APPLYING'),(86.0,'RESTORING'),(92.0,'RESTORING')):
            self.clock[0]=clock;self.phase[0]=phase
            self.assertEqual(self.step(),'OWN-ROLLBACK')
        self.assertNotIn('swap',self.names(),'never a mangle swap under the rollback');self.assertNotIn('remove',self.names())
        self.assertTrue(self.marker['own'])
        self.phase[0]='ROLLED-BACK';self.backend.first='t1'      # the rollback restored GL's graph of the saved order
        # a12-20 (plug alpha12-18 P2 x3: 6-7.5 s gaps 7-13 s after 'handed to GL', right before the resumed session's begin): the
        # carry waits for the session of this boot (OWN_BEGIN_WAIT); only without a session the hand-off follows
        self.clock[0]=95.0;self.assertEqual(self.step(),'OWN-BEGIN-WAIT')
        self.assertEqual(len(self.logs('own carry kept until the session of this boot begins')),1)
        self.clock[0]=96.0;self.assertEqual(self.step(),'OWN-BEGIN-WAIT');self.assertNotIn('remove',self.names())
        self.assertEqual(len(self.logs('own carry kept until the session of this boot begins')),1,'logged once')
        W=74.0+pair_own.OWN_BEGIN_WAIT
        self.clock[0]=W;self.assertEqual(self.step(),'OWN-GL-SEEN')
        self.clock[0]=W+5;self.assertEqual(self.step(),'HANDED')
        self.assertNotIn('swap',self.names());self.assertIn('remove',self.names());self.assertFalse(self.marker['own'])
    def test_rollback_carry_table_only_for_our_live_carry_of_this_rollback(self):
        self.ready();self.mark[0]=self.TX
        self.assertIsNone(pair_auto.rollback_carry_table(),'no own carry yet')
        self.step()
        self.assertEqual(pair_auto.rollback_carry_table(),'1001')
        self.phase[0]='ROLLED-BACK';self.assertIsNone(pair_auto.rollback_carry_table(),'the rollback is over: strict again')
        self.phase[0]='RESTORING';self.mark[0]='cd'*16;self.assertIsNone(pair_auto.rollback_carry_table(),'another transaction')
        self.mark[0]=self.TX;self.marker=dict(self.marker,own_table='1001; reboot')
        self.assertIsNone(pair_auto.rollback_carry_table(),'never anything but a table number')
        self.marker=dict(self.marker,own_table='1001',own=False)
        self.assertIsNone(pair_auto.rollback_carry_table(),'the carry is gone')
        def broken():raise n.Refused('JOURNAL-INTEGRITY-FAILED')
        self.marker=dict(self.marker,own=True)
        with mock.patch.object(n,'journal_read',broken):self.assertIsNone(pair_auto.rollback_carry_table())
    def test_stop_during_the_rollback_removes_the_carry(self):
        self.ready();self.mark[0]=self.TX;self.step()
        self.wanted[0]=False
        self.assertEqual(self.step(),'BOOT-CARRY-NOT-WANTED')
        self.assertIn('remove',self.names());self.assertFalse(self.marker['own'])
        self.assertIsNone(pair_auto.rollback_carry_table())
    def test_probe_fail_during_the_rollback_moves_to_the_other_tunnel_never_wan(self):
        self.ready();self.mark[0]=self.TX;self.step()
        self.backend.probe['A']=False
        self.clock[0]=80.0;self.assertEqual(self.step(),'OWN-ROLLBACK')
        self.clock[0]=86.0;self.assertEqual(self.step(),'OWN-ON')
        self.assertEqual(self.installs(),['wgclient1','ovpnclient1']);self.assertEqual(pair_auto.rollback_carry_table(),'1001')
    def test_rollback_guard_is_vpn_only_over_the_own_carry_else_the_full_block(self):
        guards=[]
        class B:
            devs=['wgclient1']
            def devices(self):return list(self.devs)
            def guard(self,devices=None,control_revision=None):guards.append('full' if devices is None else 'vpn:'+','.join(devices))
        b=B()
        with mock.patch.object(pair_auto,'own_vpn_guard',lambda backend:True):n.rollback_guard(b)
        with mock.patch.object(pair_auto,'own_vpn_guard',lambda backend:False):n.rollback_guard(b)
        b.devs=[]
        with mock.patch.object(pair_auto,'own_vpn_guard',lambda backend:True):n.rollback_guard(b)
        self.assertEqual(guards,['vpn:wgclient1','full','full'])


class SessionBoundTests(unittest.TestCase):
    """a12-14 B (plug 12.11.2026 alpha12-12/13 P1: LAN internet at 85-149 s, but the session's kernel proof never passed while our
    rule 5000 stayed -> Auto not back in 900 s): during a session of this boot the kernel proof accepts exactly our carry rule, and the
    own carry stays at most OWN_SESSION_HOLD s from its start, then it is released (VPN-only guard stays) and the session owns the LAN."""
    make=OwnStepTests.make;names=OwnStepTests.names;installs=OwnStepTests.installs;step=OwnStepTests.step
    logs=OwnStepTests.logs;last=OwnStepTests.last

    def session(self,live):
        p=mock.patch.object(pair_auto,'carry_session_live',lambda:live);p.start();self.addCleanup(p.stop)

    def test_no_session_keeps_the_handoff_path(self):
        self.make();self.assertEqual(self.step(),'OWN-ON')
        self.clock[0]=74.0+pair_own.OWN_SESSION_CEILING+30;self.assertEqual(self.step(),'OWN')
        self.assertNotIn('remove',self.names())
    def test_a1217_session_keeps_the_carry_past_240_s_while_gl_does_not_route_then_the_ceiling(self):
        # a12-17 (12.11.2026 alpha12-15 P10): the 240 s bound released the carry while HELD KERNEL-POLICY-UNVERIFIED ~9 min -> 533 s gap
        self.make();self.assertEqual(self.step(),'OWN-ON');self.session(True)
        for clock in (80.0,74.0+240,74.0+600):
            self.clock[0]=clock;self.assertEqual(self.step(),'OWN-SESSION-WAIT',clock)
        self.assertNotIn('remove',self.names());self.assertTrue(self.marker['own'])
        self.clock[0]=74.0+pair_own.OWN_SESSION_CEILING;self.assertEqual(self.step(),'OWN-SESSION-BOUND')
        self.assertIn('remove',self.names());self.assertFalse(self.marker['own']);self.assertEqual(self.marker['released'],'SESSION-BOUND')
    def test_a1217_gl_routing_must_hold_and_a_flap_resets_it(self):
        self.make();self.assertEqual(self.step(),'OWN-ON');self.session(True)
        self.backend.graph=True;self.backend.first='t1';self.backend.ready=True
        self.clock[0]=300.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT');self.assertEqual(self.marker['session_ready_since'],300.0)
        self.backend.ready=False;self.clock[0]=303.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.assertNotIn('session_ready_since',self.marker,'a flap resets the hysteresis')
        self.backend.ready=True;self.clock[0]=304.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.clock[0]=308.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT','less than OWN_READY_HOLD')
        self.assertNotIn('remove',self.names())
        self.clock[0]=309.0;self.assertEqual(self.step(),'OWN-SESSION-HANDED')
        self.assertIn('remove',self.names());self.assertNotIn('swap',self.names());self.assertEqual(self.marker['released'],'SESSION-GL')
    def test_a1217_stop_releases_at_once_during_a_session(self):
        self.make();self.assertEqual(self.step(),'OWN-ON');self.session(True)
        self.clock[0]=400.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.wanted[0]=False;self.clock[0]=401.0
        self.assertEqual(self.step(),'BOOT-CARRY-NOT-WANTED')
        self.assertIn('remove',self.names());self.assertFalse(self.marker['own']);self.assertEqual(self.marker['released'],'BOOT-CARRY-NOT-WANTED')
    def test_a1215_session_hands_off_the_moment_gl_routes_the_lan_without_a_swap(self):
        # plug 12.11.2026 alpha12-14 P1: carry on the reserve (B, OpenVPN), GL's session graph routes the LAN by A (WireGuard) first
        # a12-21 A: A (WireGuard) is placed first, its probe fails, B takes the carry make-before-break (a12-26 C: after OWN_FAIL_SPAN s)
        self.make();self.backend.probe['A']=False;self.assertEqual(self.step(),'OWN-ON')
        self.clock[0]=75.0;self.step();self.clock[0]=77.0;self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.marker['carrier'],'B')
        self.assertEqual(self.installs(),['wgclient1','ovpnclient1'])
        self.session(True);self.clock[0]=90.0
        self.assertEqual(self.step(),'OWN-SESSION-WAIT','no GL graph yet')
        self.backend.graph=True;self.backend.first='t1';self.clock[0]=95.0
        self.assertEqual(self.step(),'OWN-SESSION-WAIT','GL path not ready yet')
        self.backend.ready=True;self.clock[0]=96.0
        self.assertEqual(self.step(),'OWN-SESSION-WAIT','GL routes, not yet for OWN_READY_HOLD s')
        # a12-21 B (changed consciously; was: released onto A at 101 s, the egress changed under the release): GL routes the LAN by A,
        # the carrier is B and A still fails OUR probe -> the carry stays on B (one line), nothing removed
        self.clock[0]=101.0
        self.assertEqual(self.step(),'OWN-SESSION-WAIT');self.assertNotIn('remove',self.names())
        self.assertEqual(self.marker['follow_kept'],101.0);self.assertEqual(len(self.logs('no release that changes the egress')),1)
        # A passes our probe: the carry follows GL onto A first (make-before-break, B's flows reset), the hold restarts on A
        # a12-21 review D2: one follow attempt (probe + move) per OWN_CHECK_EVERY - the next one is due at 106 s, not at 102 s
        self.backend.probe['A']=True;self.clock[0]=102.0
        self.assertEqual(self.step(),'OWN-SESSION-WAIT','follow back-off');self.assertEqual(self.marker['carrier'],'B')
        self.clock[0]=106.0
        self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.marker['carrier'],'A');self.assertNotIn('remove',self.names())
        self.assertNotIn('follow_kept',self.marker);self.assertNotIn('session_ready_since',self.marker)
        self.clock[0]=107.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.clock[0]=112.0
        self.assertEqual(self.step(),'OWN-SESSION-HANDED')
        self.assertNotIn('swap',self.names(),'the session owns the order');self.assertIn('remove',self.names())
        self.assertEqual(self.marker['released'],'SESSION-GL')
        self.assertEqual([e for e in self.events if e[0]=='reset'],[('reset','A','B'),('reset','B','A')],'no reset at the release itself')
    def test_a1215_session_does_not_hand_off_to_a_down_tunnel(self):
        self.make();self.assertEqual(self.step(),'OWN-ON');self.session(True)
        self.backend.graph=True;self.backend.ready=True;self.backend.first='t2';self.backend.up['B']=False;self.clock[0]=96.0
        self.assertEqual(self.step(),'OWN-SESSION-WAIT');self.assertNotIn('remove',self.names())
    def test_kernel_proof_accepts_our_table_during_a_session_only(self):
        self.make();self.assertEqual(self.step(),'OWN-ON')
        self.assertIsNone(pair_auto.rollback_carry_table(),'no session, no rollback: strict')
        self.session(True);self.assertEqual(pair_auto.rollback_carry_table(),'1001')
    def test_the_ceiling_is_an_hour_and_the_240_s_bound_is_gone(self):
        self.assertEqual(pair_own.OWN_SESSION_CEILING,3600);self.assertFalse(hasattr(pair_own,'OWN_SESSION_HOLD'))


class SessionSwitchTests(unittest.TestCase):
    """alpha12-16 (plug 12.11.2026 alpha12-15 P1: carry at 70 s, the resumed session's switch at ~166 s released it by 'JOURNAL' while
    GL's LAN path came only at ~229-238 s -> a 78 s gap): a LIVE switch of this boot's session keeps an ACTIVE own carry under the
    session rules. Lua twin: tests/lua/test_own_carry.lua 'alpha12-16'."""
    make=OwnStepTests.make;names=OwnStepTests.names;installs=OwnStepTests.installs;step=OwnStepTests.step
    logs=OwnStepTests.logs;last=OwnStepTests.last
    session=SessionBoundTests.session

    def norollback(self):
        p=mock.patch.object(pair_auto,'carry_rollback_live',lambda journal:False);p.start();self.addCleanup(p.stop)
    def switch(self,session=True):
        self.make();self.assertEqual(self.step(),'OWN-ON')
        self.norollback();self.phase[0]='APPLYING'
        if session:self.session(True)
    def kept(self):return [e for e in self.events if e[0]=='log' and 'kept through the session switch' in e[1]]

    def test_live_switch_keeps_the_carry_and_logs_once(self):
        self.switch();self.clock[0]=166.0
        self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.clock[0]=170.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.assertNotIn('remove',self.names());self.assertTrue(self.marker['own']);self.assertEqual(self.installs(),['wgclient1'])
        self.assertEqual(len(self.kept()),1,'logged once')
        self.assertIn('fast boot: own carry kept through the session switch (APPLYING) at 166 s',self.kept()[0][1])
        self.assertEqual(self.marker['switch_kept'],166.0)
    def test_live_switch_hands_off_when_gl_routes_the_lan(self):
        # a12-24 (changed consciously; was: released at 175 s inside the live switch): no SESSION-GL release while the switch is live;
        # the hold (OWN_READY_HOLD) starts after the journal settled
        self.switch();self.clock[0]=166.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.backend.graph=True;self.backend.first='t1';self.backend.ready=True;self.clock[0]=170.0
        self.assertEqual(self.step(),'OWN-SESSION-WAIT','a12-17: GL must route for OWN_READY_HOLD s')
        self.clock[0]=175.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT','a12-24: not inside the live switch')
        self.assertNotIn('session_ready_since',self.marker);self.assertNotIn('remove',self.names())
        self.phase[0]='ROLLED-BACK';self.clock[0]=180.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT','the hold starts after the switch')
        self.assertEqual(self.marker['session_ready_since'],180.0)
        self.clock[0]=185.0
        self.assertEqual(self.step(),'OWN-SESSION-HANDED')
        self.assertIn('remove',self.names());self.assertNotIn('swap',self.names());self.assertEqual(self.marker['released'],'SESSION-GL')
    def test_live_switch_releases_after_the_bound(self):
        self.switch();self.clock[0]=74.0+pair_own.OWN_SESSION_CEILING
        self.assertEqual(self.step(),'OWN-SESSION-BOUND')
        self.assertIn('remove',self.names());self.assertEqual(self.marker['released'],'SESSION-BOUND')
    def test_live_switch_without_a_session_releases_as_before(self):
        self.switch(session=False);self.clock[0]=166.0
        self.assertEqual(self.step(),'JOURNAL')
        self.assertIn('remove',self.names());self.assertFalse(self.marker['own']);self.assertEqual(self.marker['released'],'JOURNAL')
        self.assertEqual(self.kept(),[])
    def test_live_switch_never_places_a_carry(self):
        self.make();self.norollback();self.phase[0]='APPLYING';self.session(True)
        self.assertEqual(self.step(),'JOURNAL')
        self.assertEqual(self.installs(),[]);self.assertNotIn('remove',self.names());self.assertNotIn('probe',self.names())
    def test_live_switch_probe_fails_no_move_kept_or_released_only_onto_gl(self):
        # alpha12-16: no move during a live switch. a12-20: never released to nothing - kept while GL does not route the LAN by
        # another proven tunnel; released (PROBE) onto it, with the carrier's flows reset (FLOW-RESET-MOVED)
        self.switch();self.backend.probe['A']=False
        self.clock[0]=166.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.clock[0]=172.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.assertNotIn('remove',self.names());self.assertTrue(self.marker['own']);self.assertEqual(self.marker['probe_kept'],172.0)
        self.assertEqual(self.installs(),['wgclient1']);self.assertNotIn(('probe','B'),self.events)
        self.backend.graph=True;self.backend.ready=True;self.backend.first='t1'   # GL routes by the failing carrier itself
        self.clock[0]=178.0;self.assertNotIn(self.step(),('OWN-LOST',));self.assertNotIn(('reset','A','B'),self.events)
        self.backend.first='t2'                                                   # GL routes the LAN by B, proven
        self.clock[0]=184.0;self.assertEqual(self.step(),'OWN-LOST')
        self.assertIn('remove',self.names());self.assertEqual(self.marker['released'],'PROBE');self.assertTrue(self.marker['done'])
        self.assertEqual([e for e in self.events if e[0]=='reset'],[('reset','A','B')])
        self.assertLess(self.last('remove'),self.last('reset'))

class ZeroGapTests(unittest.TestCase):
    """a12-20 (owner 12.11.2026: once the LAN client is online after a power cut it is never interrupted again; plug alpha12-18
    P1/P2/P3 gaps after the first HTTPS): make-before-break moves, no release to nothing, the read-first repair at every check, no
    hand-off before the session begins, SESSION-GL only after GL's path is proven for the LAN, a flow reset exactly when the LAN's
    egress tunnel changes. Lua twin: tests/lua/test_own_carry.lua 'a1220 ...'."""
    make=OwnStepTests.make;names=OwnStepTests.names;installs=OwnStepTests.installs;step=OwnStepTests.step
    logs=OwnStepTests.logs;last=OwnStepTests.last;session=SessionBoundTests.session
    def resets(self):return [e[1:] for e in self.events if e[0]=='reset']

    def test_a_failed_move_keeps_the_carry_on_the_old_carrier(self):
        self.make();self.step();self.backend.probe['A']=False;self.backend.refuse={'ovpnclient1'}
        self.clock[0]=80.0;self.step()
        self.clock[0]=86.0;self.assertEqual(self.step(),'OWN-CARRY-IPTABLES')
        self.assertNotIn('remove',self.names(),'never to nothing');self.assertTrue(self.marker['own'])
        self.assertEqual((self.marker['carrier'],self.marker['dev']),('A','wgclient1'))
        self.assertEqual(self.installs(),['wgclient1','ovpnclient1','wgclient1'],'the old pieces repaired at once')
        self.assertEqual(self.resets(),[]);self.assertTrue(self.logs('own carry move to B failed OWN-CARRY-IPTABLES, kept on A'))
    def test_the_repair_runs_at_every_check_and_a_failure_is_logged_once(self):
        self.make();self.step()
        for clock in (80.0,86.0):self.clock[0]=clock;self.step()
        self.assertEqual(len([e for e in self.events if e==('install','wgclient1')]),3,'the placement + one repair per check')
        self.backend.refuse={'wgclient1'}
        for clock in (92.0,98.0):self.clock[0]=clock;self.step()
        self.assertEqual(len(self.logs('own carry repair failed OWN-CARRY-IPTABLES on wgclient1')),1)
        self.assertEqual(self.marker['repair_code'],'OWN-CARRY-IPTABLES');self.assertTrue(self.marker['own'])
        self.assertNotIn('remove',self.names())
        self.backend.refuse=set();self.clock[0]=104.0;self.step()
        self.assertNotIn('repair_code',self.marker)
    def test_no_hand_off_before_the_session_begins(self):
        self.make();self.step();self.backend.ready=True;self.backend.graph=True;self.backend.first='t2'
        for clock in (80.0,150.0,74.0+pair_own.OWN_BEGIN_WAIT-1):
            self.clock[0]=clock;self.assertEqual(self.step(),'OWN-BEGIN-WAIT',clock)
        self.assertNotIn('swap',self.names());self.assertNotIn('remove',self.names())
        self.assertEqual(len(self.logs('own carry kept until the session of this boot begins')),1)
        self.assertEqual(pair_own.OWN_BEGIN_WAIT,300)
        self.session(True);self.clock[0]=380.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT','the session begins: SESSION-GL rules')
    def test_session_gl_onto_the_other_tunnel_follows_first_then_releases_on_the_same_egress(self):
        # a12-21 B (changed consciously; was: the release onto B with the reset right after it): the carry first follows GL onto B
        # (make-before-break, A's flows reset), the hold restarts, and the later release keeps the egress (no second reset)
        self.make();self.step();self.session(True)
        self.backend.graph=True;self.backend.ready=True;self.backend.first='t2'
        self.clock[0]=120.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.clock[0]=125.0;self.assertEqual(self.step(),'OWN-ON')
        self.assertEqual(self.marker['carrier'],'B');self.assertTrue(self.marker['own']);self.assertEqual(self.marker['own_at'],74.0)
        self.assertNotIn('remove',self.names());self.assertEqual(self.resets(),[('A','B')])
        self.assertTrue(self.logs('own carry follows GL from A to B before the SESSION-GL release at 125 s'))
        self.clock[0]=126.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.clock[0]=131.0;self.assertEqual(self.step(),'OWN-SESSION-HANDED')
        self.assertEqual(self.resets(),[('A','B')]);self.assertLess(self.last('reset'),self.last('remove'))
        self.assertEqual(len(self.logs('FLOW-RESET-MOVED: the LAN left A for B (FLOW-RESET-DONE)')),1)
    def test_session_gl_onto_the_carrier_resets_nothing(self):
        self.make();self.step();self.session(True)
        self.backend.graph=True;self.backend.ready=True;self.backend.first='t1'
        self.clock[0]=120.0;self.step();self.clock[0]=125.0;self.assertEqual(self.step(),'OWN-SESSION-HANDED')
        self.assertEqual(self.resets(),[])
    def test_session_gl_needs_the_lan_proof_for_the_whole_hold(self):
        self.make();self.step();self.session(True)
        self.backend.graph=True;self.backend.first='t1';self.backend.ready=False   # own_ready: no marked route or no LAN resolver
        for clock in (120.0,125.0,200.0):
            self.clock[0]=clock;self.assertEqual(self.step(),'OWN-SESSION-WAIT',clock)
        self.assertNotIn('remove',self.names())
    def test_a_failed_release_retries_and_keeps_the_carry(self):
        # a12-21 B: GL routes by the carrier A (first='t1'; GL on B means a follow-move now, not a release)
        self.make();self.step();self.session(True);self.backend.stuck=True
        self.backend.graph=True;self.backend.ready=True;self.backend.first='t1'
        self.clock[0]=120.0;self.step();self.clock[0]=125.0;self.assertEqual(self.step(),'OWN-REMOVE-RETRY')
        self.assertTrue(self.marker['own']);self.assertEqual(self.resets(),[])
    def test_probe_fail_releases_only_onto_gl_on_another_proven_tunnel(self):
        self.make();self.step();self.backend.probe={'A':False,'B':False}
        self.backend.graph=True;self.backend.first='t2';self.backend.ready=False
        self.clock[0]=80.0;self.step();self.clock[0]=86.0;self.assertEqual(self.step(),'OWN-BEGIN-WAIT')
        self.assertNotIn('remove',self.names(),'GL routes by B but not proven for the LAN: kept')
        self.backend.ready=True;self.clock[0]=92.0;self.assertEqual(self.step(),'OWN-LOST')
        self.assertEqual(self.resets(),[('A','B')]);self.assertEqual(self.marker['released'],'PROBE')
    def test_own_release_to_gl_never_releases_to_nothing(self):
        self.make();self.step()
        self.assertFalse(pair_own.own_release_to_gl(self.backend,self.marker,'HANDOVER'));self.assertNotIn('remove',self.names())
        self.backend.graph=True;self.backend.ready=True;self.backend.up['A']=False
        self.assertFalse(pair_own.own_release_to_gl(self.backend,self.marker,'HANDOVER'),'a down tunnel')
        self.backend.up['A']=True
        self.assertTrue(pair_own.own_release_to_gl(self.backend,self.marker,'HANDOVER'));self.assertEqual(self.marker['released'],'HANDOVER')
        self.assertEqual(self.resets(),[])
    def test_flow_move_takes_ids_and_never_raises(self):
        self.make()
        self.assertEqual(pair_own._flow_move(self.backend,'A','B'),'FLOW-RESET-DONE')
        self.assertIsNone(pair_own._flow_move(self.backend,'A','A'));self.assertIsNone(pair_own._flow_move(self.backend,None,'B'))
        def broken(old,new):raise OSError('conntrack')
        self.backend.flow_reset=broken
        self.assertEqual(pair_own._flow_move(self.backend,'A','B'),'FLOW-RESET-FAILED')
        self.assertEqual(self.resets(),[('A','B')])


class RollbackMarkTests(unittest.TestCase):
    """The RAM mark of the boot rollback (carry-rollback.json): this boot and this transaction only; a power cut (new boot id) or a
    later switch (new tx) ends it; a missing or broken file is no mark."""
    def setUp(self):
        import agent
        from pathlib import Path
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)
        self.boot=['b1']
        for patcher in (mock.patch.object(agent,'RUNTIME',self.path),mock.patch.object(pair_auto,'carry_boot_id',lambda:self.boot[0])):
            patcher.start();self.addCleanup(patcher.stop)
    def test_mark_of_this_boot_and_transaction(self):
        journal={'phase':'APPLYING','tx':'ab'*16}
        self.assertFalse(pair_auto.carry_rollback_live(journal),'no mark')
        self.assertTrue(pair_auto.carry_rollback_mark(journal))
        self.assertTrue(pair_auto.carry_rollback_live(journal))
        self.assertTrue(pair_auto.carry_rollback_live(dict(journal,phase='RESTORING')))
        self.assertFalse(pair_auto.carry_rollback_live(dict(journal,phase='ROLLED-BACK')))
        self.assertFalse(pair_auto.carry_rollback_live(dict(journal,tx='cd'*16)),'a later switch')
        self.boot[0]='b2';self.assertFalse(pair_auto.carry_rollback_live(journal),'power cut: another boot')
        self.assertFalse(pair_auto.carry_rollback_mark({'phase':'APPLYING'}),'no transaction id: no mark')
        (self.path/pair_auto.CARRY_ROLLBACK_FILE).write_text('{broken')
        self.boot[0]='b1';self.assertFalse(pair_auto.carry_rollback_live(journal))


class SessionRunningTests(unittest.TestCase):
    """a12-24 (plug alpha12-23 P3, power cut in RESTORING): the boot cleanup returned to the primary and ended the old session STOPPED at
    244.2 s; SESSION-GL released the carry at 244.3 s (the session mark of the refused boot handover at 101 s), the resumed Start's begin()
    armed the LAN-wide block without a carry: no LAN internet 252.7-260.4 s. Now SESSION-GL waits for RUNNING and for the end of a live
    switch, then holds OWN_READY_HOLD s. Lua twin: tests/lua/test_own_carry.lua 'a1224 ...'."""
    make=OwnStepTests.make;names=OwnStepTests.names;installs=OwnStepTests.installs;step=OwnStepTests.step
    logs=OwnStepTests.logs;last=OwnStepTests.last;session=SessionBoundTests.session
    norollback=SessionSwitchTests.norollback

    def state(self,phase):
        self.session_phase=[phase]
        p=mock.patch.object(pair_auto,'carry_session_phase',lambda:self.session_phase[0]);p.start();self.addCleanup(p.stop)
    def waits(self):return self.logs('BOOT-CARRY-SESSION-WAIT')

    def test_p3_timeline_carry_stays_through_the_cleanup_end_and_the_next_begin(self):
        self.make();self.clock[0]=70.0;self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.marker['carrier'],'A')
        self.norollback();self.session(True);self.state('STOPPING')
        self.backend.graph=True;self.backend.first='t1';self.backend.ready=True     # GL's graph routes by the carrier (static proof)
        self.phase[0]='RESTORING'                                                   # the cleanup's finish_committed returns to A
        for clock in (221.3,230.0,236.0,243.5):
            self.clock[0]=clock;self.assertEqual(self.step(),'OWN-SESSION-WAIT',clock)
        self.assertNotIn('session_ready_since',self.marker,'no hold inside the restore')
        # 243.9 ROLLED-BACK, 244.2 'pair cleanup done' -> STOPPED; the release came at 244.3 before a12-24
        self.phase[0]='ROLLED-BACK';self.session_phase[0]='STOPPED'
        for clock in (244.3,249.3,252.0):
            self.clock[0]=clock;self.assertEqual(self.step(),'OWN-SESSION-WAIT',clock)
        self.assertEqual(self.marker['between_kept'],244.3);self.assertNotIn('session_ready_since',self.marker)
        self.assertEqual(self.waits(),['BOOT-CARRY-SESSION-WAIT: own carry kept while the session of this boot is STOPPED (SESSION-GL waits for RUNNING) at 244 s'])
        # 252.7 the resumed Start's begin(): STARTING, the carry stays (begin keeps the guard VPN-only through own_vpn_guard)
        self.session_phase[0]='STARTING';self.clock[0]=252.7;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.assertEqual(len(self.waits()),2);self.assertTrue(self.marker['own']);self.assertNotIn('remove',self.names())
        # 260.4 RUNNING: GL's path proven from now on, the release OWN_READY_HOLD s later onto the same tunnel (no reset)
        self.session_phase[0]='RUNNING';self.clock[0]=260.4;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.assertEqual(self.marker['session_ready_since'],260.4)
        self.assertEqual(self.marker['between_kept'],244.3,'review M2: the stamp stays');self.assertNotIn('between_logged',self.marker)
        self.clock[0]=264.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.clock[0]=265.5;self.assertEqual(self.step(),'OWN-SESSION-HANDED')
        self.assertEqual(self.marker['released'],'SESSION-GL');self.assertEqual([e for e in self.events if e[0]=='reset'],[])
        self.assertNotIn('swap',self.names())
    def test_between_is_bounded_by_the_begin_wait(self):
        self.make();self.step();self.session(True);self.state('STOPPED')
        self.backend.graph=True;self.backend.first='t1';self.backend.ready=True
        self.clock[0]=244.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.clock[0]=244.0+pair_own.OWN_BEGIN_WAIT-1;self.assertEqual(self.step(),'OWN-SESSION-WAIT');self.assertNotIn('remove',self.names())
        self.clock[0]=244.0+pair_own.OWN_BEGIN_WAIT;self.assertEqual(self.step(),'OWN-SESSION-WAIT','the rules as before: the hold starts')
        self.clock[0]=244.0+pair_own.OWN_BEGIN_WAIT+pair_own.OWN_READY_HOLD;self.assertEqual(self.step(),'OWN-SESSION-HANDED')
    def test_held_or_unknown_phase_keeps_the_rules_as_before(self):
        # review G2 (changed consciously; FAILED was here): FAILED is between sessions now (the boot resume presses Start again)
        for phase in ('HELD',None):
            self.make();self.step();self.session(True);self.state(phase)
            self.backend.graph=True;self.backend.first='t1';self.backend.ready=True
            self.clock[0]=120.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT',phase)
            self.clock[0]=125.0;self.assertEqual(self.step(),'OWN-SESSION-HANDED',phase);self.assertEqual(self.waits(),[],phase)
    def test_no_follow_between_sessions(self):
        self.make();self.step();self.session(True);self.state('STARTING')
        self.backend.graph=True;self.backend.first='t2';self.backend.ready=True
        for clock in (120.0,125.0,131.0):
            self.clock[0]=clock;self.assertEqual(self.step(),'OWN-SESSION-WAIT',clock)
        self.assertEqual(self.installs(),['wgclient1']);self.assertNotIn('follow_kept',self.marker)
    def test_review_g1_a_running_record_of_the_boot_before_is_not_running(self):
        # a plain power cut in RUNNING: the record still says RUNNING from the boot before; a refused boot handover wrote the session mark
        self.make();self.step();self.session(True)
        rows={'state':{'id':'s1','phase':'RUNNING'},'run':None}
        def read_json(path,default=None):return rows['run'] if str(path).endswith(pair_auto.SESSION_RUN_FILE) else default
        import agent
        with mock.patch.object(pair_auto,'read_state',lambda:rows['state']),mock.patch.object(pair_auto,'carry_boot_id',lambda:'b2'),\
             mock.patch.object(agent,'read_json',read_json):
            self.assertEqual(pair_auto.carry_session_phase(),'STARTING')
            self.backend.graph=True;self.backend.first='t1';self.backend.ready=True
            for clock in (120.0,125.0,130.0):
                self.clock[0]=clock;self.assertEqual(self.step(),'OWN-SESSION-WAIT',clock)
            self.assertNotIn('remove',self.names());self.assertEqual(len(self.waits()),1)
            rows['run']={'boot_id':'b1','id':'s1'};self.assertEqual(pair_auto.carry_session_phase(),'STARTING','another boot')
            rows['run']={'boot_id':'b2','id':'s0'};self.assertEqual(pair_auto.carry_session_phase(),'STARTING','another record')
            rows['run']={'boot_id':'b2','id':'s1'};self.assertEqual(pair_auto.carry_session_phase(),'RUNNING')
            self.clock[0]=131.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
            self.clock[0]=136.0;self.assertEqual(self.step(),'OWN-SESSION-HANDED')
    def test_review_g1_save_marks_a_running_record_of_this_boot(self):
        marks=[]
        import agent
        with mock.patch.object(agent,'atomic_json',lambda path,row:marks.append((str(path),row))),\
             mock.patch.object(pair_auto,'carry_boot_id',lambda:'b2'),mock.patch.object(pair_auto,'paths',lambda:(None,'state.json')):
            pair_auto.save({'id':'s1','phase':'STARTING'})
            self.assertEqual([m for m in marks if m[0].endswith(pair_auto.SESSION_RUN_FILE)],[])
            pair_auto.save({'id':'s1','phase':'RUNNING'})
        self.assertEqual([m[1] for m in marks if m[0].endswith(pair_auto.SESSION_RUN_FILE)],[{'boot_id':'b2','id':'s1'}])
    def test_review_m1_the_owner_stop_releases_at_once_while_stopped(self):
        # the owner's Stop latch closes the carry gate (boot_resume.wanted false) before any session rule: no 300 s hold
        self.make();self.step();self.session(True);self.state('STOPPED')
        self.clock[0]=244.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.wanted[0]=False;self.clock[0]=245.0;self.assertEqual(self.step(),'BOOT-CARRY-NOT-WANTED')
        self.assertIn('remove',self.names());self.assertEqual(self.marker['released'],'BOOT-CARRY-NOT-WANTED')
    def test_review_g2_failed_waits_for_the_resume_retry_then_the_bound(self):
        self.make();self.step();self.session(True);self.state('FAILED')
        self.backend.graph=True;self.backend.first='t1';self.backend.ready=True
        self.clock[0]=150.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT');self.assertEqual(self.marker['between_kept'],150.0)
        self.assertEqual(self.waits(),['BOOT-CARRY-SESSION-WAIT: own carry kept while the session of this boot is FAILED (SESSION-GL waits for RUNNING) at 150 s'])
        self.clock[0]=155.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT');self.assertNotIn('remove',self.names())
        self.clock[0]=150.0+pair_own.OWN_BEGIN_WAIT;self.step()
        self.clock[0]=150.0+pair_own.OWN_BEGIN_WAIT+pair_own.OWN_READY_HOLD;self.assertEqual(self.step(),'OWN-SESSION-HANDED')
    def test_review_a_stamp_ahead_of_the_clock_ends_the_bound(self):
        self.make();self.step();self.session(True);self.state('STOPPED')
        self.backend.graph=True;self.backend.first='t1';self.backend.ready=True
        self.marker['between_kept']=500.0
        self.clock[0]=200.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT','the rules as before: the hold starts')
        self.assertEqual(self.marker['session_ready_since'],200.0)
        self.clock[0]=205.0;self.assertEqual(self.step(),'OWN-SESSION-HANDED')
    def test_review_m2_a_flapping_session_keeps_the_bound(self):
        self.make();self.step();self.session(True);self.state('STOPPING')
        self.clock[0]=100.0;self.step();self.assertEqual(self.marker['between_kept'],100.0)
        self.session_phase[0]='RUNNING';self.clock[0]=101.0;self.step()
        self.session_phase[0]='STOPPING';self.clock[0]=102.0;self.step()
        self.assertEqual(self.marker['between_kept'],100.0,'not re-armed');self.assertEqual(len(self.waits()),2,'logged again')
    def test_carry_session_phase_reads_the_record_and_never_raises(self):
        with mock.patch.object(pair_auto,'read_state',lambda:{'phase':'STOPPED'}):self.assertEqual(pair_auto.carry_session_phase(),'STOPPED')
        with mock.patch.object(pair_auto,'read_state',lambda:{}):self.assertIsNone(pair_auto.carry_session_phase())
        def broken():raise ValueError('PAIR-STATE-UNVERIFIED')
        with mock.patch.object(pair_auto,'read_state',broken):self.assertIsNone(pair_auto.carry_session_phase())


class EventProbeTests(unittest.TestCase):
    """a12-24 (plug alpha12-23 P2: the carry on OpenVPN died ~5 s after wgclient1's ifup, the 5 s cadence + OWN_FAILS moved it ~8.5 s
    later): the carrier is probed at every pass after a failed probe and while a pair tunnel came up less than OWN_EVENT_WINDOW s ago.
    Lua twin: tests/lua/test_own_carry.lua 'a1224 ...'."""
    make=OwnStepTests.make;names=OwnStepTests.names;installs=OwnStepTests.installs;step=OwnStepTests.step
    logs=OwnStepTests.logs;last=OwnStepTests.last
    def probes(self,ident):return len([e for e in self.events if e==('probe',ident)])

    def test_constants(self):
        self.assertEqual((pair_own.OWN_EVENT_WINDOW,pair_own.OWN_EVENT_EVERY,pair_own.OWN_CHECK_EVERY),(30,1,5))
    def test_p2_timeline_a_tunnel_ifup_makes_every_pass_probe_and_the_dead_carrier_moves_within_two_passes(self):
        # the carry on B (OpenVPN) from 73 s; wgclient1 (A) up at 128.4 s; B stops carrying at ~133.7 s
        self.make();self.backend.probe['A']=False;self.clock[0]=73.0;self.assertEqual(self.step(),'OWN-ON')
        self.clock[0]=74.0;self.step();self.clock[0]=76.0;self.assertEqual(self.step(),'OWN-ON')  # a12-26 C: the move after OWN_FAIL_SPAN s
        self.assertEqual(self.marker['carrier'],'B');self.backend.probe['A']=True
        ages={'A':None,'B':60}
        self.backend.tunnel_uptime=lambda m:ages[m['id']]
        self.clock[0]=126.0;self.step();self.clock[0]=127.0;self.step()   # due at 126 (5 s cadence), not at 127: nothing came up
        before=self.probes('B')
        ages['A']=0;self.clock[0]=128.4;self.step()                         # review E2: the uptime read of 127 s is reused (< 2 s)
        self.assertEqual(self.probes('B'),before)
        self.clock[0]=129.2;self.step()                                     # A up: every pass probes B
        self.assertEqual(self.probes('B'),before+1)
        self.backend.probe['B']=False
        self.clock[0]=134.0;ages['A']=6;self.step();self.assertEqual((self.marker['fails'],self.marker['failed_since']),(1,134.0))
        # review E1: two failures 1 s apart (one GL ifup blip) never move the carry; they must span OWN_FAIL_SPAN s
        self.clock[0]=135.0;ages['A']=7;self.assertNotEqual(self.step(),'OWN-ON');self.assertEqual(self.marker['carrier'],'B')
        self.clock[0]=136.0;ages['A']=8;self.assertNotEqual(self.step(),'OWN-ON');self.assertEqual(self.marker['fails'],3)
        self.clock[0]=137.0;ages['A']=9;self.assertEqual(self.step(),'OWN-ON');self.assertNotIn('failed_since',self.marker)
        self.assertEqual(self.marker['carrier'],'A');self.assertEqual(self.logs('own carry probe failed on B, moving to A'),['fast boot: own carry probe failed on B, moving to A'])
        self.assertIn(('reset','B','A'),self.events)
    def test_one_failed_probe_makes_the_next_pass_probe(self):
        self.make();self.clock[0]=74.0;self.step()
        self.backend.probe['A']=False;self.clock[0]=79.0;self.step();self.assertEqual(self.marker['fails'],1)
        self.clock[0]=79.5;self.step();self.assertEqual(self.marker['fails'],1,'at most every OWN_EVENT_EVERY s')
        self.clock[0]=80.0;self.step();self.assertEqual((self.marker['fails'],self.marker['carrier']),(2,'A'),'review E1: span < 3 s')
        self.clock[0]=82.0;self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.marker['carrier'],'B')
    def test_review_e1_a_blip_that_passes_again_clears_the_run(self):
        self.make();self.clock[0]=74.0;self.step()
        self.backend.probe['A']=False;self.clock[0]=79.0;self.step();self.clock[0]=80.0;self.step()
        self.backend.probe['A']=True;self.clock[0]=81.0;self.step()
        self.assertEqual(self.marker['fails'],0);self.assertNotIn('failed_since',self.marker)
        self.backend.probe['A']=False;self.clock[0]=86.0;self.step();self.assertEqual(self.marker['failed_since'],86.0)
        self.clock[0]=87.0;self.step();self.assertEqual(self.marker['carrier'],'A','a new run counts from 86 s')
        self.assertEqual([e for e in self.events if e[0]=='reset'],[])
    def test_review_e2_the_uptime_is_read_at_most_every_two_seconds(self):
        self.make();self.clock[0]=74.0;self.step();reads=[]
        self.backend.tunnel_uptime=lambda m:(reads.append(m['id']),None)[1]
        for clock in (75.0,76.0,76.5,77.0,78.0):self.clock[0]=clock;self.step()
        self.assertEqual(reads,['A','B','A','B'],'reads at 75 s and 77 s only')
    def test_no_event_keeps_the_five_second_cadence(self):
        self.make();self.backend.tunnel_uptime=lambda m:None;self.clock[0]=74.0;self.step()
        n0=self.probes('A')
        for clock in (75.0,76.0,77.0,78.0):self.clock[0]=clock;self.step()
        self.assertEqual(self.probes('A'),n0)
        self.backend.tunnel_uptime=lambda m:31;self.clock[0]=78.5;self.step();self.assertEqual(self.probes('A'),n0,'older than the window')
        def broken(m):raise OSError('ubus')
        self.backend.tunnel_uptime=broken;self.clock[0]=78.9;self.step();self.assertEqual(self.probes('A'),n0,'unknown uptime: no event')
        self.clock[0]=79.0;self.step();self.assertEqual(self.probes('A'),n0+1)


class TlanTests(unittest.TestCase):
    """a12-21 A/B (owner 13.11.2026: T_lan <= 70 s after power-on; plug: tunnel ~70 s, carry ~73 s, client HTTPS ~85 s). A: with a
    settled journal the first placement no longer waits for the probe - the carry (fail-closed table 5100) is placed on the first up
    member (WireGuard first, the grace kept) and probed through the same tunnel right after. B: SESSION-GL releases only while GL routes
    the LAN by the CARRIER; otherwise the carry first follows GL (make-before-break) and the hold restarts. Lua twin:
    tests/lua/test_own_carry.lua 'a1221 ...'."""
    make=OwnStepTests.make;names=OwnStepTests.names;installs=OwnStepTests.installs;step=OwnStepTests.step
    logs=OwnStepTests.logs;last=OwnStepTests.last;session=SessionBoundTests.session
    def resets(self):return [e[1:] for e in self.events if e[0]=='reset']
    def index(self,event):return self.events.index(event)

    def test_first_placement_installs_before_the_probe(self):
        self.make();self.assertEqual(self.step(),'OWN-ON')
        self.assertLess(self.index(('install','wgclient1')),self.index(('probe','A')))
        self.assertEqual([e for e in self.events if e[0]=='probe'],[('probe','A')],'ONE probe, through the placed tunnel')
        self.assertEqual((self.marker['carrier'],self.marker['fails'],self.marker['own_at']),('A',0,74.0))
    def test_a1226_one_failed_probe_after_placing_never_moves_at_once(self):
        # a12-26 C (plug alpha12-23/-24: ONE failed early probe inside GL's firewall reload moved the carry and reset the LAN flows):
        # the placement probe is retried by own_step (unproven: every pass) and the carry moves only after OWN_FAILS failures that
        # span OWN_FAIL_SPAN s (review E1), as on every other path (changed consciously; was: moved to B right after the one probe)
        self.make();self.backend.probe['A']=False
        self.assertEqual(self.step(),'OWN-ON')
        self.assertEqual(self.installs(),['wgclient1']);self.assertEqual(self.marker['carrier'],'A')
        self.assertEqual((self.marker['fails'],self.marker['unproven'],self.marker['failed_since']),(1,True,74.0))
        self.assertEqual([e for e in self.events if e[0]=='probe'],[('probe','A')],'no other tunnel probed yet')
        self.assertEqual(len(self.logs('own carry probe failed on A right after placing at 74 s; retried before any move')),1)
        self.clock[0]=75.0;self.step()
        self.assertEqual((self.marker['carrier'],self.marker['fails']),('A',2),'two failures 1 s apart: inside OWN_FAIL_SPAN')
        self.clock[0]=77.0;self.assertEqual(self.step(),'OWN-ON')
        self.assertEqual(self.installs(),['wgclient1','ovpnclient1']);self.assertEqual(self.marker['carrier'],'B')
        self.assertEqual(self.marker['own_at'],74.0);self.assertEqual(self.marker['fails'],0)
        self.assertNotIn('remove',self.names());self.assertEqual(self.resets(),[('A','B')])
        self.assertTrue(self.logs('own carry probe failed on A, moving to B'))
    def test_a1226_a_retry_that_passes_keeps_the_carry(self):
        self.make();self.backend.probe['A']=False;self.assertEqual(self.step(),'OWN-ON')
        self.backend.probe['A']=True;self.clock[0]=76.0;self.step()
        self.assertEqual(self.installs(),['wgclient1']);self.assertEqual((self.marker['carrier'],self.marker['fails']),('A',0))
        self.assertNotIn('unproven',self.marker);self.assertNotIn('failed_since',self.marker);self.assertEqual(self.resets(),[])
        self.assertNotIn(('probe','B'),self.events)
    def test_failed_probe_without_another_carrier_keeps_it_fail_closed(self):
        self.make();self.backend.up['B']=False;self.backend.probe['A']=False
        self.assertEqual(self.step(),'OWN-ON')
        self.assertTrue(self.marker['own']);self.assertEqual((self.marker['carrier'],self.marker['fails']),('A',1))
        self.assertNotIn('remove',self.names());self.assertEqual(self.installs(),['wgclient1'])
        self.assertEqual(len(self.logs('own carry probe failed on A right after placing at 74 s; retried before any move')),1)
        self.clock[0]=79.0;self.assertEqual(self.step(),'OWN-BEGIN-WAIT')
        self.assertEqual(self.marker['fails'],2);self.assertEqual(self.marker['probe_kept'],79.0);self.assertNotIn('remove',self.names())
    def test_unknown_probe_after_placing_is_no_failure(self):
        self.make();self.backend.probe['A']=None
        self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.marker['fails'],0);self.assertEqual(self.installs(),['wgclient1'])
    def test_held_reserve_keeps_probe_first(self):
        for phase in ('HELD-ON-RESERVE','COMMITTED'):
            self.make();self.phase[0]=phase;self.backend.probe={'A':False,'B':False}
            self.assertEqual(self.step(),'WAIT',phase);self.assertEqual(self.installs(),[],phase)
    def test_install_failure_on_the_first_placement_as_before(self):
        self.make();self.backend.refuse={'wgclient1'}
        self.assertEqual(self.step(),'OWN-CARRY-IPTABLES')
        self.assertFalse(self.marker['own']);self.assertEqual(self.marker['released'],'INSTALL');self.assertNotIn('probe',self.names())
    def test_live_switch_never_follows_or_releases_onto_the_other_tunnel(self):
        self.make();self.assertEqual(self.step(),'OWN-ON')
        with mock.patch.object(pair_auto,'carry_rollback_live',lambda journal:False):
            self.phase[0]='APPLYING';self.session(True)
            self.backend.graph=True;self.backend.ready=True;self.backend.first='t2'
            self.clock[0]=166.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
            self.clock[0]=171.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
            self.clock[0]=172.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.assertEqual(self.installs(),['wgclient1']);self.assertNotIn('remove',self.names());self.assertEqual(self.resets(),[])
        # a12-24 (changed consciously; was: follow_kept 171 + its line): inside a live switch GL's graph is not even looked at
        self.assertEqual(self.marker['carrier'],'A');self.assertNotIn('follow_kept',self.marker)
        self.assertEqual(self.logs('no release that changes the egress'),[]);self.assertNotIn('session_ready_since',self.marker)
    def test_follow_refused_while_gl_first_fails_our_probe(self):
        self.make();self.step();self.session(True);self.backend.probe['B']=False
        self.backend.graph=True;self.backend.ready=True;self.backend.first='t2'
        for clock in (120.0,125.0,126.0,127.0):
            self.clock[0]=clock;self.assertEqual(self.step(),'OWN-SESSION-WAIT',clock)
        self.assertEqual(self.installs(),['wgclient1']);self.assertNotIn('remove',self.names());self.assertEqual(self.resets(),[])
        self.assertEqual(len(self.logs('no release that changes the egress')),1)
        self.clock[0]=74.0+pair_own.OWN_SESSION_CEILING;self.assertEqual(self.step(),'OWN-SESSION-BOUND','the ceiling still bounds it')
    def test_a_failed_follow_move_keeps_the_carry(self):
        self.make();self.step();self.session(True);self.backend.refuse={'ovpnclient1'}
        self.backend.graph=True;self.backend.ready=True;self.backend.first='t2'
        # a12-21 (API check of a GLM-5.3 review finding): a failed follow move is no terminal status - own_step goes on to the
        # OWN_SESSION_CEILING check (changed consciously; was: returned the install code OWN-CARRY-IPTABLES)
        self.clock[0]=120.0;self.step();self.clock[0]=125.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.assertTrue(self.marker['own']);self.assertEqual(self.marker['carrier'],'A');self.assertNotIn('remove',self.names())
        self.assertEqual(self.resets(),[])
        # every pass due (>= OWN_CHECK_EVERY apart) and the move keeps failing: the ceiling is still reached
        self.clock[0]=74.0+pair_own.OWN_SESSION_CEILING;self.assertEqual(self.step(),'OWN-SESSION-BOUND','the ceiling bounds a failing follow')



class RebuildPendingTests(unittest.TestCase):
    """a12-22 (plug alpha12-21 P3 10:55, a 12 s client gap): the carry followed GL onto the reserve at 100 s, SESSION-GL released it at
    108.5 s, the boot rebuild was refused VENDOR-WORKER-BUSY at 115.5 s and the LAN had no route ~115-127 s. No SESSION-GL release and
    no follow while this boot's rebuild may still come (pair_auto.boot_rebuild_pending, real-state cases in
    test_boot_held.RebuildPending); GL's path is proven again for OWN_READY_HOLD s after the last try. Stop, the ceiling and a dead
    carrier's move stay. Lua twin: tests/lua/test_own_carry.lua 'a1222 rebuild pending'."""
    make=OwnStepTests.make;names=OwnStepTests.names;installs=OwnStepTests.installs;step=OwnStepTests.step
    logs=OwnStepTests.logs;last=OwnStepTests.last;session=SessionBoundTests.session
    def resets(self):return [e[1:] for e in self.events if e[0]=='reset']
    def pending(self,value):
        self.pend=[value]
        p=mock.patch.object(pair_auto,'boot_rebuild_pending',lambda now=None:self.pend[0]);p.start();self.addCleanup(p.stop)
    def gl(self,first='t1'):self.backend.graph=True;self.backend.ready=True;self.backend.first=first
    def start(self,first='t1'):
        self.make();self.assertEqual(self.step(),'OWN-ON');self.session(True);self.pending((True,None));self.gl(first)

    def test_p3_replay_no_session_gl_release_while_the_rebuild_is_pending(self):
        self.start()
        for clock in (100.0,103.5,108.5,113.0):  # alpha12-21 released at 108.5 s
            self.clock[0]=clock;self.assertEqual(self.step(),'OWN-SESSION-WAIT',clock)
        self.assertNotIn('remove',self.names());self.assertTrue(self.marker['own']);self.assertNotIn('session_ready_since',self.marker)
        self.assertEqual(self.marker['rebuild_kept'],100.0)
        self.assertEqual(self.logs('kernel rebuild is pending'),
                         ['fast boot: own carry kept while the boot kernel rebuild is pending (no SESSION-GL release) at 100 s'])
        self.pend[0]=(True,115.5)   # the try at 115.5 s refused VENDOR-WORKER-BUSY: its retry window
        for clock in (115.5,120.0,125.0):
            self.clock[0]=clock;self.assertEqual(self.step(),'OWN-SESSION-WAIT',clock)
        self.pend[0]=(False,125.5)  # the retry rebuilt the graph
        self.clock[0]=127.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT');self.assertEqual(self.marker['session_ready_since'],127.0)
        self.clock[0]=131.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT','GL proven again for OWN_READY_HOLD s after the rebuild')
        self.assertNotIn('remove',self.names())
        self.clock[0]=132.0;self.assertEqual(self.step(),'OWN-SESSION-HANDED')
        self.assertEqual(self.marker['released'],'SESSION-GL');self.assertEqual(self.resets(),[])
        self.assertEqual(len(self.logs('kernel rebuild is pending')),1,'logged once')
    def test_a_hold_started_before_the_last_try_restarts(self):
        self.start();self.pend[0]=(False,None)
        self.clock[0]=120.0;self.step();self.assertEqual(self.marker['session_ready_since'],120.0)
        self.pend[0]=(False,122.0)  # a try came (and finished) after the hold had started
        self.clock[0]=125.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT');self.assertEqual(self.marker['session_ready_since'],125.0)
        self.clock[0]=130.0;self.assertEqual(self.step(),'OWN-SESSION-HANDED')
    def test_a_hold_in_progress_is_dropped_while_pending(self):
        self.start();self.pend[0]=(False,None)
        self.clock[0]=120.0;self.step();self.assertEqual(self.marker['session_ready_since'],120.0)
        self.pend[0]=(True,None);self.clock[0]=125.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.assertNotIn('session_ready_since',self.marker);self.assertNotIn('remove',self.names())
        self.marker['session_ready_since']=125.0;self.clock[0]=126.0;self.step()
        self.assertNotIn('session_ready_since',self.marker,'cleared again on a later pending pass')
    def test_no_follow_onto_the_other_tunnel_while_pending(self):
        self.start('t2')
        for clock in (120.0,125.0,131.0):
            self.clock[0]=clock;self.assertEqual(self.step(),'OWN-SESSION-WAIT',clock)
        self.assertEqual(self.installs(),['wgclient1']);self.assertEqual(self.resets(),[]);self.assertNotIn('remove',self.names())
        self.pend[0]=(False,None);self.clock[0]=135.0;self.step()
        self.clock[0]=140.0;self.assertEqual(self.step(),'OWN-ON','after the rebuild the carry follows GL as before')
        self.assertEqual(self.marker['carrier'],'B');self.assertEqual(self.resets(),[('A','B')])
    def test_review_d2_never_tried_is_bounded_by_own_rebuild_wait(self):
        # a rebuild never needed is never tried: SESSION-GL after OWN_REBUILD_WAIT from the first pending pass, then the hold
        self.start()
        self.clock[0]=100.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT');self.assertEqual(self.marker['rebuild_kept'],100.0)
        self.clock[0]=100.0+pair_own.OWN_REBUILD_WAIT-1;self.assertEqual(self.step(),'OWN-SESSION-WAIT')
        self.assertNotIn('session_ready_since',self.marker)
        wait=100.0+pair_own.OWN_REBUILD_WAIT
        self.clock[0]=wait;self.assertEqual(self.step(),'OWN-SESSION-WAIT');self.assertEqual(self.marker['session_ready_since'],wait)
        self.assertNotIn('remove',self.names())
        self.clock[0]=wait+pair_own.OWN_READY_HOLD;self.assertEqual(self.step(),'OWN-SESSION-HANDED')
        self.assertEqual(self.marker['released'],'SESSION-GL');self.assertEqual(pair_own.OWN_REBUILD_WAIT,45)
    def test_review_d2_a_try_inside_its_window_holds_then_d1_closes(self):
        # post-fix review: with a try recorded the busy window (D1, EVERY + GRACE = 20 s) always closes before OWN_REBUILD_WAIT, so
        # the states mocked here are the ones the real boot_rebuild_pending returns (pending until 149 s, closed at 150 s)
        self.start();self.clock[0]=100.0;self.step()
        self.pend[0]=(True,130.0)  # a busy try at 130 s, inside its retry window
        self.clock[0]=149.0;self.assertEqual(self.step(),'OWN-SESSION-WAIT');self.assertNotIn('session_ready_since',self.marker)
        self.pend[0]=(False,130.0)  # 130 + 20: closed
        self.clock[0]=150.0;self.step();self.assertEqual(self.marker['session_ready_since'],150.0)
        self.clock[0]=155.0;self.assertEqual(self.step(),'OWN-SESSION-HANDED')
    def test_safety_exits_stay_while_pending(self):
        self.start();self.clock[0]=100.0;self.step()
        self.wanted[0]=False;self.clock[0]=101.0;self.assertEqual(self.step(),'BOOT-CARRY-NOT-WANTED','an owner Stop')
        self.assertEqual(self.marker['released'],'BOOT-CARRY-NOT-WANTED')
        self.start();self.clock[0]=74.0+pair_own.OWN_SESSION_CEILING;self.assertEqual(self.step(),'OWN-SESSION-BOUND','the ceiling')
        self.start();self.backend.probe['A']=False
        self.clock[0]=80.0;self.step();self.clock[0]=86.0;self.assertEqual(self.step(),'OWN-ON','a dead carrier moves')
        self.assertEqual(self.marker['carrier'],'B');self.assertTrue(self.marker['own'])


class BootKeepPrimaryTests(unittest.TestCase):
    """a12-38 (owner 16.11.2026 09:50, "keep the channel that works"; MT3000 plug P23 nt10-plugp233329 on -35: the own carry rode the
    working primary, GL's graph of the COMMITTED journal routed by the reserve and the carry followed it at 124 s - FLOW-RESET-MOVED, 45
    flows). While the session accepts the working primary carry (pair_auto.boot_keeps_carry: the boot primary wait), the carry does
    not follow GL onto the other tunnel; once the restore makes GL route by the carrier, SESSION-GL releases it on the same egress.
    Stop, the ceiling and a dead carrier's move stay. Lua twin: tests/lua/test_own_carry.lua 'a1238 keep primary'."""
    make=OwnStepTests.make;names=OwnStepTests.names;installs=OwnStepTests.installs;step=OwnStepTests.step
    logs=OwnStepTests.logs;last=OwnStepTests.last;session=SessionBoundTests.session
    resets=RebuildPendingTests.resets;gl=RebuildPendingTests.gl
    def keep(self,value):
        self.kept=[value]
        p=mock.patch.object(pair_auto,'boot_keeps_carry',lambda backend:self.kept[0]);p.start();self.addCleanup(p.stop)
        q=mock.patch.object(pair_auto,'boot_rebuild_pending',lambda now=None:(False,None));q.start();self.addCleanup(q.stop)
    def start(self,first='t2'):
        self.make();self.assertEqual(self.step(),'OWN-ON');self.session(True);self.keep(True);self.gl(first)

    def test_p23_replay_no_follow_onto_the_reserve_while_the_primary_is_accepted(self):
        self.start('t2')
        for clock in (110.0,118.9,124.4,131.0,150.0):  # -35 followed at 124.4 s
            self.clock[0]=clock;self.assertEqual(self.step(),'OWN-SESSION-WAIT',clock)
        self.assertEqual(self.marker['carrier'],'A');self.assertEqual(self.resets(),[],'no FLOW-RESET-MOVED');self.assertNotIn('remove',self.names())
        self.assertEqual(self.installs(),['wgclient1'])
        self.assertEqual(len(self.logs(pair_auto.BOOT_PRIMARY_KEPT)),1,'logged once')
        self.assertNotIn('session_ready_since',self.marker,'the SESSION-GL hold restarts once GL routes by the carrier')
        # the cleanup restored the primary: GL routes by the carrier, SESSION-GL on the same egress, no reset
        self.backend.first='t1';self.kept[0]=False
        self.clock[0]=160.0;self.step();self.clock[0]=160.0+pair_own.OWN_READY_HOLD
        self.assertEqual(self.step(),'OWN-SESSION-HANDED');self.assertEqual(self.resets(),[])

    def test_without_the_acceptance_the_carry_follows_gl_as_before(self):
        self.start('t2');self.kept[0]=False
        self.clock[0]=120.0;self.step()
        self.clock[0]=125.0;self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.marker['carrier'],'B')
        self.assertEqual(self.resets(),[('A','B')])
        self.assertEqual(self.logs(pair_auto.BOOT_PRIMARY_KEPT),[])

    def test_safety_exits_stay(self):
        self.start();self.clock[0]=100.0;self.step()
        self.wanted[0]=False;self.clock[0]=101.0;self.assertEqual(self.step(),'BOOT-CARRY-NOT-WANTED','an owner Stop')
        self.start();self.clock[0]=74.0+pair_own.OWN_SESSION_CEILING;self.assertEqual(self.step(),'OWN-SESSION-BOUND','the ceiling')
        self.start();self.backend.probe['A']=False
        self.clock[0]=80.0;self.step();self.clock[0]=86.0;self.assertEqual(self.step(),'OWN-ON','a dead carrier moves')
        self.assertEqual(self.marker['carrier'],'B')


class GuardFake(OwnFake):
    """a12-23 F1: OwnFake with our nft guard (None / 'full' / ('vpn', devices)) ahead of the carry's iptables chains, the devices
    netifd reports up (backend.devices) and the control revision a Stop rotates."""
    def devices(self):return list(self.up_devs)
    def guard_state(self):
        if getattr(self,'query_fails',False):raise n.Refused('GUARD-QUERY-FAILED')
        return frozenset(self.guarded[1]) if isinstance(self.guarded,tuple) else self.guarded
    def guard_narrow(self,devices,revision=None):
        if revision!=self.revision:raise n.Refused('CONTROL-REVISION-STALE')
        if self.guarded is None:return False
        want=sorted(set(devices)|(set(self.guarded[1]) if isinstance(self.guarded,tuple) else set()))
        if isinstance(self.guarded,tuple) and want==sorted(self.guarded[1]):return False
        self.events.append(('narrow',tuple(want)));self.guarded=('vpn',tuple(want));return want
    def forwarded(self,out):
        """A LAN packet leaving by device out: the guard hook (priority -310) runs before the carry's chains."""
        if self.guarded=='full':return False
        return self.guarded is None or out in self.guarded[1]


class GuardNarrowTests(unittest.TestCase):
    """a12-23 F1 (plug alpha12-21 P6, power cut during a settings save; P4 on -21 also 142.7 s): 'PAIR-OUTSIDE-CHANGE-GUARD: no VPN
    tunnel up, LAN blocked until Start or Stop' at ~57 s put the self-releasing LAN-wide block (nft priority -310) above the own carry
    placed at ~68 s; the client's first HTTPS came only at 130-141 s. After every pass that keeps the carry active on an up pair tunnel
    our guard lets the LAN into the carrier (a full block narrowed, a VPN-only guard extended; never the WAN), under the control
    revision read before the Stop gate; with Auto off nothing of ours blocks the LAN. Lua twin: tests/lua/test_own_carry.lua 'a1223 ...'."""
    make=OwnStepTests.make;names=OwnStepTests.names;step=OwnStepTests.step;logs=OwnStepTests.logs
    def guarded(self,state,up=('wgclient1','ovpnclient1')):
        self.backend.__class__=GuardFake;self.backend.guarded=state;self.backend.up_devs=list(up);self.backend.revision='7'*32
        patcher=mock.patch.object(pair_own,'_revision',lambda:self.backend.revision);patcher.start();self.addCleanup(patcher.stop)
    def narrowed(self):return self.logs('BOOT-CARRY-GUARD-NARROWED')

    def test_p6_replay_the_carry_routes_the_lan_at_once_and_never_the_wan(self):
        self.make();self.clock[0]=68.0
        self.guarded('full')  # the outside-change hold at ~57 s, no tunnel up then
        self.assertFalse(self.backend.forwarded('wgclient1'),'before the fix: the carry placed under the block')
        self.assertEqual(self.step(),'OWN-ON')
        self.assertEqual(self.backend.guarded,('vpn',('ovpnclient1','wgclient1')))
        self.assertTrue(self.backend.forwarded('wgclient1'),'the LAN is routed by the carry right away (same pass)')
        self.assertFalse(self.backend.forwarded('eth0'),'LAN -> WAN stays dropped (no WAN leak)')
        self.assertLess(self.names().index('probe'),self.names().index('narrow'),'after the pass decided the carry stays')
        self.assertEqual(self.narrowed(),['BOOT-CARRY-GUARD-NARROWED: the guard lets the LAN only into ovpnclient1 wgclient1 (own carry on A) at 68 s'])

    def test_a_block_re_armed_later_is_narrowed_again(self):
        self.make();self.guarded(None);self.assertEqual(self.step(),'OWN-ON')
        self.assertIsNone(self.backend.guarded,'no guard: nothing is installed by the carry');self.assertEqual(self.narrowed(),[])
        self.backend.guarded='full';self.clock[0]=75.0  # a begin or the hold re-armed the full block; the ifup kick wakes the watcher
        self.step();self.assertTrue(self.backend.forwarded('wgclient1'));self.assertEqual(len(self.narrowed()),1)
        self.clock[0]=76.0;self.step();self.assertEqual(len(self.narrowed()),1,'a guard that covers the carrier is left alone')

    def test_a_carry_moved_after_the_narrowing_is_let_through(self):
        # API review HIGH 1: the narrowed set was frozen; the carry moved to B was dropped by the VPN-only guard for good
        self.make();self.guarded('full',up=('wgclient1',));self.backend.up['B']=False
        self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.backend.guarded,('vpn',('wgclient1',)))
        self.backend.up['B']=True;self.backend.up_devs=['wgclient1','ovpnclient1'];self.backend.probe['A']=False
        self.clock[0]=80.0;self.step();self.clock[0]=86.0;self.assertEqual(self.step(),'OWN-ON')
        self.assertEqual(self.marker['carrier'],'B')
        self.assertTrue(self.backend.forwarded('ovpnclient1'),'the moved carry is let through');self.assertFalse(self.backend.forwarded('eth0'))
        self.assertEqual(self.narrowed()[-1],'BOOT-CARRY-GUARD-NARROWED: the guard lets the LAN only into ovpnclient1 wgclient1 (own carry on B) at 86 s')

    def test_a_stop_since_the_revision_read_refuses_the_write(self):
        self.make();self.guarded('full')
        real=pair_own._revision
        def stale():
            value=real();self.backend.revision='8'*32;return value  # the owner's Stop rotates the revision right after the read
        with mock.patch.object(pair_own,'_revision',stale):self.assertEqual(self.step(),'OWN-ON')
        self.assertEqual(self.backend.guarded,'full','refused under the lock: nothing written');self.assertEqual(self.narrowed(),[])

    def test_carrier_not_up_or_unreadable_keeps_the_block_fail_closed(self):
        self.make();self.guarded(None);self.assertEqual(self.step(),'OWN-ON')
        self.backend.guarded='full';self.backend.up_devs=['ovpnclient1'];self.backend.up['A']=False;self.clock[0]=75.0
        self.step();self.assertEqual(self.backend.guarded,'full','the carrier is down: the block stays');self.assertEqual(self.narrowed(),[])
        self.backend.up_devs=['wgclient1'];self.backend.up['A']=True;self.backend.query_fails=True;self.clock[0]=76.0
        self.step();self.assertEqual(self.backend.guarded,'full','an unreadable guard is never touched (never raises)')
    def test_unreadable_device_list_narrows_onto_the_up_carrier_only(self):
        self.make();self.guarded('full')
        def unverified():raise n.Refused('GUARD-DEVICE-UNVERIFIED')
        self.backend.devices=unverified
        self.assertEqual(self.step(),'OWN-ON');self.assertEqual(self.backend.guarded,('vpn',('wgclient1',)))
        self.assertFalse(self.backend.forwarded('ovpnclient1'));self.assertFalse(self.backend.forwarded('eth0'))

    def test_a_carry_ended_in_the_pass_is_not_narrowed_onto(self):
        # API review MEDIUM 2: the narrowing ran at the top of the pass, before the checks that end the carry
        self.make();self.guarded(None);self.step()
        self.backend.guarded='full';self.wanted[0]=False;self.clock[0]=75.0
        self.assertEqual(self.step(),'BOOT-CARRY-NOT-WANTED');self.assertEqual(self.backend.guarded,'full');self.assertNotIn('narrow',self.names())

    def test_auto_off_nothing_of_ours_blocks_the_lan(self):
        self.make();self.wanted[0]=False;self.guarded(None)
        self.assertEqual(self.step(),'BOOT-CARRY-NOT-WANTED')
        self.assertIsNone(self.backend.guarded);self.assertNotIn('install',self.names());self.assertNotIn('narrow',self.names())
        self.wanted[0]=True;self.step();self.wanted[0]=False;self.backend.guarded=None
        self.assertEqual(self.step(),'BOOT-CARRY-NOT-WANTED');self.assertIn('remove',self.names())
        self.assertIsNone(self.backend.guarded,'the Stop leaves no guard of the carry behind');self.assertNotIn('narrow',self.names())

    def test_backend_without_the_guard_reads_is_the_old_path(self):
        self.make();self.assertEqual(self.step(),'OWN-ON');self.assertNotIn('narrow',self.names())


def _nft_time(seconds):
    seconds=int(seconds);return ('%dm%ds'%(seconds//60,seconds%60)) if seconds>=60 else '%ds'%seconds


class NftModel:
    """a12-23 F1: our guard table as the kernel keeps it - timed set elements expire on the clock, 'nft list' prints like nft (a
    one-element set without braces), 'nft -f' applies one transaction (a 'delete table' of a missing table aborts it) and the release
    job deletes only its own element. Lua twin: tests/lua/test_backend.lua nft_model."""
    def __init__(self):self.clock=0.0;self.table=None;self.scripts=[];self.jobs=[]
    def alive(self,name):
        return name in self.table['sets'] and self.table['sets'][name] is not None and self.clock<self.table['sets'][name]
    def text(self):
        t=self.table;out=['table inet %s {'%n.TABLE]
        for name,end in t['sets'].items():
            out.append('\tset %s {\n\t\ttype ifname\n\t\tflags timeout'%name)
            if end is not None and self.clock<end:
                out.append('\t\telements = { "br-lan" timeout %s expires %s }'%(_nft_time(t['ttl'][name]),_nft_time(end-self.clock)))
            out.append('\t}')
        out.append('\tchain forward {\n\t\ttype filter hook forward priority -310; policy accept;')
        for iif,six,oifs,comment in t['rules']:
            oif='' if oifs is None else ('oifname != "%s" '%oifs[0] if len(oifs)==1 else 'oifname != { %s } '%', '.join('"%s"'%d for d in oifs))
            out.append('\t\tiifname %s %s%sdrop comment "%s"'%(iif,'meta nfproto ipv6 ' if six else '',oif,comment))
        out.append('\t}\n}')
        return '\n'.join(out)+'\n'
    def apply(self,text):
        self.scripts.append(text)
        if text.startswith('delete table') and self.table is None:return 1
        sets={};ttl={}
        for name,seconds in re.findall(r'set (\w+) \{[^\n]*elements = \{ "br-lan" timeout (\d+)s \}',text):
            sets[name]=self.clock+int(seconds);ttl[name]=int(seconds)
        rules=[(m.group(1),bool(m.group(2)),[d for d in re.findall(r'"([^"]+)"',m.group(3))] if m.group(3) else None,m.group(4))
               for m in re.finditer(r'iifname (\S+) (meta nfproto ipv6 )?(?:oifname != \{ ([^}]*) \} )?drop comment "([^"]+)"',text)]
        self.table={'sets':sets,'ttl':ttl,'rules':rules}
        return 0
    def job(self,script):
        """the release job, run at its time: nft delete element inet <table> <set> { "br-lan" }"""
        name=re.search(r'nft delete element inet \S+ (\w+)',script).group(1)
        if self.table is None or not self.alive(name):return 1
        self.table['sets'][name]=None;return 0
    def forwarded(self,out,ipv6=False):
        if self.table is None:return True
        for iif,six,oifs,_ in self.table['rules']:
            lan=iif=='"br-lan"' or (iif.startswith('@') and self.alive(iif[1:]))
            if lan and (six is False or ipv6) and (oifs is None or out not in oifs):return False
        return True
    def run(self,argv,**kw):
        if argv[:2]==['nft','list']:
            return types.SimpleNamespace(returncode=0 if self.table else 1,stdout=(self.text() if self.table else '').encode())
        if argv[:2]==['nft','-c']:return types.SimpleNamespace(returncode=0,stdout=b'')
        with open(argv[-1]) as stream:return types.SimpleNamespace(returncode=self.apply(stream.read()),stdout=b'')
    def popen(self,argv,**kw):self.jobs.append(argv[2]);return mock.Mock()


class A1233DnsHandTests(unittest.TestCase):
    """a12-33 (plug P3 a1228..a1232: LAN DNS dead 28-37 s from GL's dnsmasq restart to the carry's removal; p3-snapshots a1231: DNAT and
    HOMENSAI_CARRY_IN counters grow together). The pure pieces: the answer counter in the payload, the counters, the stall rule, GL's
    dnsmasq start time, dns_release and the carry without DNS pieces. Lua twin: tests/lua/test_own_carry.lua 'a1233 dns ...'."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.run_dir=os.path.join(self.tmp.name,'run');os.makedirs(self.run_dir)
        self.k=CacheKernel(self.tmp.name);capabilities.forget();self.addCleanup(capabilities.forget)
        for name,value in (('PROC',os.path.join(self.tmp.name,'proc')),('SYS_NET',os.path.join(self.tmp.name,'net')),('cache_memo',None)):
            patcher=mock.patch.object(own_carry,name,value);patcher.start();self.addCleanup(patcher.stop)
    def rules(self):return RULES+''.join('5000:\tfrom all iif br-lan lookup %s\n'%t for t in self.k.own)

    def test_counters_from_iptables_save_c(self):
        nat=('[143:9207] -A PREROUTING -j HOMENSAI_CARRY_DNS\n'
             '[91:5737] -A HOMENSAI_CARRY_DNS -i br-lan -p udp -m udp --dport 53 -j DNAT --to-destination 192.168.12.1:5354\n'
             '[0:0] -A HOMENSAI_CARRY_DNS -i br-lan -p tcp -m tcp --dport 53 -j DNAT --to-destination 192.168.12.1:5354\n')
        filt='[7:500] -A HOMENSAI_CARRY_OUT -o br-lan -p udp -m udp --sport 5354 -j RETURN\n'
        self.assertEqual(own_carry.dns_counters(nat,filt),{'dnat':91,'answers':7})
        self.assertIsNone(own_carry.dns_counters(nat,''),'no answer counter: no evidence')
        self.assertIsNone(own_carry.dns_counters(nat.replace('192.168.12.1:5354','1.1.1.1:53'),filt),'the redirect to DNS_SERVER is not the cache')
        self.assertIsNone(own_carry.dns_counters('',''))

    def test_stall_rule(self):
        s=lambda t,q,a:{'t':t,'dnat':q,'answers':a}
        self.assertEqual(own_carry.dns_stalled(s(100,90,80),s(105,93,80),5,3),(3,0))
        self.assertIsNone(own_carry.dns_stalled(s(100,90,80),s(105,93,81),5,3),'one answer: not stalled')
        self.assertIsNone(own_carry.dns_stalled(s(100,90,80),s(104,99,80),5,3),'too short')
        self.assertIsNone(own_carry.dns_stalled(s(100,90,80),s(105,92,80),5,3),'too few questions')
        self.assertIsNone(own_carry.dns_stalled(s(100,90,80),s(105,10,0),5,3),'counters went back (rules re-written)')
        self.assertIsNone(own_carry.dns_stalled({'t':1},s(105,93,80),5,3))

    def test_gl_dns_started_is_the_newest_instance_start(self):
        run=os.path.join(self.tmp.name,'dnsmasq');os.makedirs(run)
        for name,pid,ticks in (('dnsmasq.cfg01411c.pid','26196','9700'),('dnsmasq.wgclient1.pid','26198','9712'),('other.pid','1','99999')):
            with open(os.path.join(run,name),'w') as stream:stream.write(pid+'\n')
            os.makedirs(os.path.join(self.tmp.name,'proc',pid),exist_ok=True)
            fields=['S']+['0']*18+[ticks,'0']
            with open(os.path.join(self.tmp.name,'proc',pid,'stat'),'w') as stream:stream.write('%s (dns masq) %s\n'%(pid,' '.join(fields)))
        self.assertEqual(own_carry.gl_dns_started(run,os.path.join(self.tmp.name,'proc')),97.12)
        self.assertIsNone(own_carry.gl_dns_started(os.path.join(self.tmp.name,'none'),os.path.join(self.tmp.name,'proc')))

    def test_payload_without_dns_and_intact_without_dns(self):
        text=own_carry.payload('wgclient1','','','192.168.8.1',False)
        self.assertNotIn('HOMENSAI_CARRY_DNS',text);self.assertNotIn('HOMENSAI_CARRY_IN',text);self.assertNotIn('HOMENSAI_CARRY_OUT',text)
        self.assertIn('-A HOMENSAI_CARRY_NAT -o wgclient1 -j MASQUERADE',text)
        self.assertEqual(own_carry.payload('wgclient1','','',None),PAYLOAD,'default: as before')

    def test_release_keeps_the_carry_and_install_off_never_brings_dns_back(self):
        self.assertEqual(own_carry.install('wgclient1',self.k,self.run_dir,{'others':[]}),('5100',None))
        self.assertIn('HOMENSAI_CARRY_OUT',self.k.filter)
        self.assertTrue(own_carry.dns_release(self.k,self.run_dir))
        order=[self.k.calls.index('iptables -w 5 -t nat -D PREROUTING -j HOMENSAI_CARRY_DNS'),
               self.k.calls.index('iptables -w 5 -t filter -D INPUT -j HOMENSAI_CARRY_IN'),self.k.calls.index('kill 4001')]
        self.assertEqual(order,sorted(order),'the redirect first, the cache last')
        self.assertNotIn('HOMENSAI_CARRY_DNS',self.k.nat);self.assertIn('HOMENSAI_CARRY_NAT',self.k.nat);self.assertIn('HOMENSAI_CARRY_FWD',self.k.filter)
        self.assertEqual(own_carry.intact('wgclient1',self.k.filter,self.k.nat,self.rules(),self.k.table(),None,False),(True,None))
        self.k.calls=[]
        self.assertEqual(own_carry.install('wgclient1',self.k,self.run_dir,{'others':[]},False),('5100',None))
        self.assertEqual(self.k.writes(),[],'intact without DNS: nothing written');self.assertEqual(len(self.k.starts),1,'no new cache')
        self.assertTrue(own_carry.present(self.k,self.run_dir),'the carry itself is still there')

    def test_server_mode_points_to_dns_server_and_stops_the_cache(self):
        own_carry.install('wgclient1',self.k,self.run_dir,{'others':[]})
        self.assertTrue(own_carry.dns_server(self.k,self.run_dir))
        self.assertIn('--to-destination 1.1.1.1:53',self.k.nat);self.assertIsNone(own_carry.cache_pid(self.run_dir))
        self.k.calls=[]
        self.assertEqual(own_carry.install('wgclient1',self.k,self.run_dir,None),('5100',None))
        self.assertEqual(len(self.k.starts),1,'the server mode starts no cache')


class DnsFake(OwnFake):
    """OwnFake + the a12-33 DNS hand-over methods (counters by pass, GL's dnsmasq start, the router resolver's answer)."""
    def __init__(self,*a):
        super().__init__(*a);self.counters=None;self.gl_started=None;self.gl_answers=False;self.dns_ok=True
    def own_dns_counters(self):return dict(self.counters) if self.counters else None
    def gl_dns_started(self):return self.gl_started
    def gl_dns_proof(self,quick=False):
        self.events.append(('gl_dns',));self.gl_asks=getattr(self,'gl_asks',0)+1
        self.quick=getattr(self,'quick',[])+[quick]
        return self.gl_answers or (getattr(self,'gl_answer_after',None) is not None and self.gl_asks>=self.gl_answer_after)
    def own_dns_release(self):self.events.append(('dns_release',));return self.dns_ok
    def own_dns_server(self):self.events.append(('dns_server',));return self.dns_ok
    def own_install(self,dev):
        self.events.append(('install_mode',getattr(self,'own_dns_mode',None)))
        return super().own_install(dev)


class A1233DnsStepTests(OwnStepTests):
    """a12-33 own_step: OWN-CARRY-DNS-HANDED after GL's dnsmasq restart once its resolver answers, OWN-CARRY-DNS-STALL with the hand-over
    or the redirect to DNS_SERVER; the carry itself stays. Lua twin: tests/lua/test_own_carry.lua 'a1233 own_step dns ...'."""
    def setUp(self):
        self.make()
        self.pauses=[];self.journal=[]
        for target,fake in (('_pause',self.pauses.append),):
            patcher=mock.patch.object(pair_own,target,fake);patcher.start();self.addCleanup(patcher.stop)
        patcher=mock.patch.object(pair_own.takeover_journal,'event',lambda kind,detail=None,stamp=None:self.journal.append((kind,detail)));patcher.start();self.addCleanup(patcher.stop)
        self.backend=DnsFake(self.events,('A','B'),('wgclient1','ovpnclient1'))
        self.assertEqual(self.step(),'OWN-ON')

    def dns_events(self):return [d for k,d in self.journal if k=='dns']

    def test_a1241_poll_hands_over_in_the_same_pass_as_soon_as_gl_answers(self):
        # (b) the hand-over follows GL's FIRST answer, not the next pass: asked every OWN_DNS_POLL_STEP s inside the pass
        self.backend.gl_started=97.0;self.clock[0]=98.0;self.backend.gl_answer_after=4
        self.step()
        self.assertEqual(self.names().count('gl_dns'),4);self.assertEqual(self.pauses,[pair_own.OWN_DNS_POLL_STEP]*3)
        self.assertEqual(self.names().count('dns_release'),1);self.assertEqual(len(self.logs('OWN-CARRY-DNS-HANDED')),1)
        self.assertEqual(self.dns_events(),[{'step':'gl_proof','asks':4,'ok':1}])
        self.assertLess(self.names().index('gl_dns'),self.names().index('dns_release'),'the release only after the answer')

    def test_a1245_dns_side_runs_before_the_probe_of_the_pass(self):
        # a12-45 (a1241 13507: GL's new dnsmasq at 200 s, the hand-over at 204 s): the DNS side is the first step of a pass, so the
        # hand-over never waits for the probe and the repair of that pass
        self.backend.gl_started=97.0;self.backend.gl_answers=True;self.clock[0]=98.0+pair_own.OWN_CHECK_EVERY
        del self.events[:];self.step()
        self.assertIn('probe',self.names(),'the probe of this pass is due');self.assertEqual(self.names().count('dns_release'),1)
        self.assertLess(self.names().index('dns_release'),self.names().index('probe'))
    def test_a1245_a_gl_start_after_the_pass_clock_counts_in_the_same_pass(self):
        # GL's dnsmasq started while this pass ran (after its `now`): no longer missed until the next pass
        self.backend.gl_started=98.6;self.backend.gl_answers=True;self.clock[0]=98.0
        with mock.patch.object(pair_own,'_fresh_uptime',lambda fallback:98.7):self.step()
        self.assertEqual(self.names().count('dns_release'),1)
        self.backend.gl_started=None
        with mock.patch.object(pair_own,'_fresh_uptime',lambda fallback:98.0):
            self.assertEqual(pair_own._fresh_uptime(1.0),98.0)
    def test_a1245_a_start_in_the_future_is_still_no_restart(self):
        self.backend.gl_started=500.0;self.backend.gl_answers=True;self.clock[0]=98.0
        with mock.patch.object(pair_own,'_fresh_uptime',lambda fallback:98.7):self.step()
        self.assertNotIn('dns_release',self.names())
    def test_a1241_poll_is_bounded_and_keeps_the_cache_when_gl_never_answers(self):
        self.backend.gl_started=97.0;self.clock[0]=98.0
        self.step()
        self.assertEqual(self.names().count('gl_dns'),pair_own.OWN_DNS_POLL_TRIES);self.assertEqual(self.names().count('dns_release'),0)
        self.assertEqual(self.dns_events(),[{'step':'gl_proof','asks':pair_own.OWN_DNS_POLL_TRIES,'ok':0}])
        self.assertIsNone(self.marker.get('dns_handed'),'the cache stays: it still serves')

    def test_a1241_patient_asks_are_quick_and_a_stall_ask_is_not(self):
        """a12-41 (Nano round 10 G2): every ask of the patient wait is bounded by own_carry.DNS_POLL_PROOF_SECONDS (quick).
        Lua twin: test_own_carry.lua 'a1241 own_step dns: patient asks are quick'."""
        self.backend.gl_started=97.0;self.clock[0]=98.0;self.backend.gl_answer_after=3;self.step()
        self.assertEqual(self.backend.quick,[True,True,True])
        import native_switch,own_carry
        seen=[]
        with mock.patch.object(own_carry,'execute',lambda argv,proof_seconds=None:(seen.append((argv[0],proof_seconds)),(1,''))[1]):
            native_switch.Linux.gl_dns_proof(object(),True);native_switch.Linux.gl_dns_proof(object())
        self.assertEqual(seen,[('ip',own_carry.DNS_POLL_PROOF_SECONDS),('ip',None)])

    def test_a1241_poll_wall_bound(self):
        ticks=iter([0.0,1.0,2.5,7.0,9.0,11.0,13.0])
        with mock.patch.object(pair_own,'_mono',lambda:next(ticks)):
            self.backend.gl_started=97.0;self.clock[0]=98.0;self.step()
        self.assertEqual(self.names().count('gl_dns'),3,'the first ask + the asks until OWN_DNS_POLL_SECONDS ran out')

    def test_a1241_no_restart_no_ask_and_a_stall_is_not_patient(self):
        self.clock[0]=98.0;self.step();self.assertNotIn('gl_dns',self.names());self.assertEqual(self.dns_events(),[])
        self.backend.counters={'dnat':90,'answers':80};self.clock[0]=100.0;self.step()
        self.backend.counters={'dnat':95,'answers':80};self.clock[0]=106.0;self.step()
        self.assertEqual(self.names().count('gl_dns'),1,'a stalled cache serves nobody: one ask, no waiting');self.assertEqual(self.pauses,[])

    def test_gl_restart_then_answer_hands_dns_over_once(self):
        self.clock[0]=90.0;self.backend.gl_started=60.0
        self.step();self.assertNotIn('dns_release',self.names(),'a start before the carry is no restart')
        self.backend.gl_started=97.0;self.clock[0]=98.0;self.backend.gl_answers=False
        self.step();self.assertNotIn('dns_release',self.names(),'restarted but not answering yet: keep ours')
        self.backend.gl_answers=True;self.clock[0]=100.0
        self.step()
        self.assertEqual(self.names().count('dns_release'),1)
        self.assertEqual(self.logs('OWN-CARRY-DNS-HANDED'),['OWN-CARRY-DNS-HANDED: LAN DNS handed to the router resolver (GL dnsmasq restarted at 97 s) while the carry stays on wgclient1 at 100 s'])
        self.assertEqual(self.marker['dns_handed'],100.0);self.assertTrue(self.marker['own'],'the carry stays')
        self.clock[0]=106.0;self.step()
        self.assertEqual(self.names().count('dns_release'),1,'once')
        self.assertEqual(self.backend.own_dns_mode,'off')
        modes=[e[1] for e in self.events if e[0]=='install_mode']
        self.assertEqual(modes[-1],'off','the repair keeps the hand-over')

    def test_stall_hands_over_when_the_router_resolver_answers(self):
        self.backend.counters={'dnat':90,'answers':80};self.clock[0]=80.0;self.step()
        self.backend.counters={'dnat':95,'answers':80};self.clock[0]=86.0;self.backend.gl_answers=True;self.step()
        self.assertEqual(self.logs('OWN-CARRY-DNS-STALL'),['OWN-CARRY-DNS-STALL: 5 LAN questions and 0 answers of the cache in 5 s on wgclient1; handed to the router resolver at 86 s'])
        self.assertEqual(self.logs('OWN-CARRY-DNS-HANDED'),['OWN-CARRY-DNS-HANDED: LAN DNS handed to the router resolver (stalled cache) while the carry stays on wgclient1 at 86 s'])

    def test_stall_without_a_router_resolver_goes_to_dns_server(self):
        self.backend.counters={'dnat':90,'answers':80};self.clock[0]=80.0;self.step()
        self.backend.counters={'dnat':94,'answers':80};self.clock[0]=86.0;self.step()
        self.assertEqual(self.logs('OWN-CARRY-DNS-STALL'),['OWN-CARRY-DNS-STALL: 4 LAN questions and 0 answers of the cache in 5 s on wgclient1; LAN DNS to 1.1.1.1:53 through wgclient1 at 86 s'])
        self.assertIn('dns_server',self.names());self.assertNotIn('dns_release',self.names())
        self.assertEqual(self.marker['dns_server'],86.0);self.assertEqual(self.backend.own_dns_mode,'server')
        self.clock[0]=92.0;self.step();self.assertEqual(len(self.logs('OWN-CARRY-DNS-STALL')),1,'one line')
        self.backend.gl_started=95.0;self.backend.gl_answers=True;self.clock[0]=96.0;self.step()
        self.assertEqual(len(self.logs('OWN-CARRY-DNS-HANDED')),1,'a later GL restart still hands over')

    def test_answering_cache_is_never_touched(self):
        self.backend.counters={'dnat':90,'answers':80};self.clock[0]=80.0;self.step()
        for t,q,a in ((86.0,95,85),(92.0,99,89),(98.0,120,110)):
            self.backend.counters={'dnat':q,'answers':a};self.clock[0]=t;self.step()
        self.assertFalse(self.logs('OWN-CARRY-DNS'));self.assertNotIn('gl_dns',self.names())

    def test_without_the_methods_nothing_changes(self):
        self.backend=OwnFake(self.events,('A','B'),('wgclient1','ovpnclient1'))
        self.clock[0]=100.0;self.step();self.assertFalse(self.logs('OWN-CARRY-DNS'))


class GuardNarrowBackendTests(unittest.TestCase):
    """a12-23 F1: native_switch.Linux.guard_state / guard_narrow - only an existing guard is rewritten, in ONE nft transaction that
    deletes the old table first; a narrowed block ends exactly when its full block would have (its release job is a no-op after the
    swap), a permanent VPN-only guard is extended and stays permanent; with a revision the write is dispatched under the control lock.
    Lua twin: tests/lua/test_backend.lua."""
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.k=NftModel();self.revision=['7'*32]
        def dispatch(argv,revision,timeout=5):
            if revision!=self.revision[0]:raise n.Refused('CONTROL-REVISION-STALE')
            if self.k.run(argv).returncode:raise subprocess.CalledProcessError(1,argv)
            return b''
        for patcher in (mock.patch.object(n,'RUNTIME',tmp.name),mock.patch.object(n.subprocess,'run',self.k.run),
                        mock.patch.object(n.subprocess,'Popen',self.k.popen),mock.patch.object(n,'forward_dispatch',dispatch)):
            patcher.start();self.addCleanup(patcher.stop)
        self.b=n.Linux()
    def test_arm_narrow_fire_the_job_the_end_stays_the_full_blocks(self):
        self.k.clock=57.0;self.b.guard()  # the outside-change hold: the full block, its release job at +90 s
        self.assertEqual(self.b.guard_state(),'full');self.assertEqual(len(self.k.jobs),1)
        self.assertFalse(self.k.forwarded('wgclient1'))
        self.k.clock=68.0
        self.assertEqual(self.b.guard_narrow(['wgclient1','ovpnclient1'],'7'*32),['ovpnclient1','wgclient1'])
        self.assertTrue(self.k.scripts[-1].startswith('delete table inet %s;\n'%n.TABLE),'one transaction, the old table first')
        self.assertIn('narrowed_lan_',self.k.scripts[-1]);self.assertNotIn('blocked_lan_',self.k.scripts[-1])
        self.assertIn('"br-lan" timeout 79s',self.k.scripts[-1],'the time the full block had left')
        self.assertEqual(len(self.k.jobs),1,'no job of its own: the kernel timeout ends it')
        self.assertEqual(self.b.guard_state(),frozenset({'ovpnclient1','wgclient1'}))
        self.assertTrue(self.k.forwarded('wgclient1'));self.assertFalse(self.k.forwarded('eth0'));self.assertFalse(self.k.forwarded('wgclient1',ipv6=True))
        self.k.clock=146.0;self.assertFalse(self.k.forwarded('eth0'),'still VPN-only before the full block\'s end')
        self.k.clock=147.0
        self.assertEqual(self.k.job(self.k.jobs[0]),1,'the old job deletes only its own blocked_lan_ element: a no-op now')
        self.assertIsNotNone(self.k.table,'it never deletes the table (a later guard generation stays)')
        self.assertTrue(self.k.forwarded('eth0'),'the narrowed block ended exactly when the full block would have')
        self.assertIsNone(self.b.guard_state(),'an expired table is inert');self.assertFalse(self.b.guard_narrow(['wgclient1'],'7'*32))
    def test_an_expired_full_block_is_not_narrowed(self):
        # API review LOW 3: an inert table (its element expired, the release job lost) is no block
        self.k.clock=0.0;self.b.guard();self.k.clock=95.0
        self.assertIsNone(self.b.guard_state());self.assertFalse(self.b.guard_narrow(['wgclient1'],'7'*32));self.assertEqual(len(self.k.scripts),1)
    def test_a_permanent_vpn_only_guard_is_extended_and_stays_permanent(self):
        self.b.guard(['wgclient1'])
        self.assertEqual(self.b.guard_state(),frozenset({'wgclient1'}),'nft prints a one-element set without braces')
        self.assertFalse(self.b.guard_narrow(['wgclient1'],'7'*32),'already covered: nothing written')
        self.assertEqual(self.b.guard_narrow(['ovpnclient1'],'7'*32),['ovpnclient1','wgclient1'])
        self.assertNotIn('narrowed_lan_',self.k.scripts[-1]);self.assertIn('iifname "br-lan" oifname != { "ovpnclient1", "wgclient1" } drop',self.k.scripts[-1])
        self.k.clock=10000.0;self.assertFalse(self.k.forwarded('eth0'),'permanent until Start or Stop, as before')
    def test_a1241_the_same_permanent_guard_is_not_rewritten(self):
        """a12-41 (plug a1239 stage B 8143: the guard re-created twice in 4 s while GL reloaded its firewall): the same permanent
        VPN-only guard is not written again; other devices, a timed block, a narrowed guard and no table are written as before.
        Lua twin: test_backend.lua 'a1241 the same permanent guard'."""
        self.b.guard(['wgclient1','ovpnclient1']);self.assertEqual(len(self.k.scripts),1)
        self.b.guard(['ovpnclient1','wgclient1']);self.b.guard(['wgclient1','ovpnclient1'],'7'*32)
        self.assertEqual(len(self.k.scripts),1,'the same guard: nothing written')
        self.b.guard(['wgclient1']);self.assertEqual(len(self.k.scripts),2,'other devices: written')
        self.assertEqual(self.b.guard_state(),frozenset({'wgclient1'}))
        self.b.guard();self.assertEqual(len(self.k.scripts),3,'the full block: written')
        self.b.guard(['wgclient1']);self.assertEqual(len(self.k.scripts),4,'from the full block to VPN-only: written')
        self.k.clock=0.0;self.b.guard();self.b.guard_narrow(['wgclient1'],'7'*32);count=len(self.k.scripts)
        self.b.guard(['wgclient1']);self.assertEqual(len(self.k.scripts),count+1,'a narrowed (timed) guard becomes permanent: written')
        self.assertFalse(self.k.forwarded('eth0'));self.assertTrue(self.k.forwarded('wgclient1'))
    def test_no_guard_or_a_stale_revision_writes_nothing(self):
        self.assertFalse(self.b.guard_narrow(['wgclient1'],'7'*32))
        with self.assertRaises(n.Refused):self.b.guard(['wgclient1'],replace=True)
        self.assertFalse(self.b.guard_narrow([],'7'*32));self.assertEqual(self.k.scripts,[]);self.assertIsNone(self.k.table)
        self.b.guard();self.revision[0]='8'*32  # the owner's Stop rotated the revision
        with self.assertRaises(n.Refused):self.b.guard_narrow(['wgclient1'],'7'*32)
        self.assertEqual(self.b.guard_state(),'full','refused under the lock: the block is unchanged')


if __name__=='__main__':
    unittest.main()


ZONE_FRESH=('*raw\n:HOMENSAI_CARRY_CTZ - [0:0]\n-F HOMENSAI_CARRY_CTZ\n'
            '-A HOMENSAI_CARRY_CTZ -i br-lan -p udp -m udp --dport 53 -j CT --zone 0\n-I PREROUTING 1 -j HOMENSAI_CARRY_CTZ\nCOMMIT\n')
RAW_GL=('-A PREROUTING -i br-lan -m comment --comment "!fw3: lan CT helper assignment" -j zone_lan_helper\n'
        '-A PREROUTING -p udp -m udp --dport 53 -j pre_dns_deal_conn_zone\n'
        '-A pre_dns_deal_conn_zone ! -i lo -p udp -m mark --mark 0x1000/0xf000 -m addrtype --dst-type LOCAL -j CT --zone 4096\n')
RAW_MINE='-A PREROUTING -j HOMENSAI_CARRY_CTZ\n'+RAW_GL+'-A HOMENSAI_CARRY_CTZ -i br-lan -p udp -m udp --dport 53 -j CT\n'


class A1249ZoneTests(unittest.TestCase):
    """a12-49 (plug -45 one-of-each 17.11.2026: a 3-6 s LAN DNS gap in every Auto boot, 2-4 s before GL's dnsmasq SIGTERM; our DNAT, IN
    and OUT counters grew through it): GL's raw 'pre_dns_deal_conn_zone' puts dns_mark-marked LAN DNS questions in conntrack zone
    4096/40960, our cache's answer stays in zone 0 and leaves without the reverse NAT. While our DNS divert is in force the FIRST raw
    PREROUTING rule pins LAN udp DNS to zone 0. Lua twin: tests/lua/test_own_carry.lua 'a1249 zone ...'."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.run_dir=os.path.join(self.tmp.name,'run');os.makedirs(self.run_dir)
        self.k=CacheKernel(self.tmp.name);capabilities.forget();self.addCleanup(capabilities.forget)
        for name,value in (('PROC',os.path.join(self.tmp.name,'proc')),('SYS_NET',os.path.join(self.tmp.name,'net')),('cache_memo',None),('zone_memo',None)):
            patcher=mock.patch.object(own_carry,name,value);patcher.start();self.addCleanup(patcher.stop)
    def raw_writes(self):return [c for c in self.k.calls if c.startswith('iptables-restore') and c.endswith('.raw')]

    def test_payload_byte_parity(self):
        self.assertEqual(own_carry.zone_payload(''),ZONE_FRESH)
        self.assertEqual(own_carry.zone_payload(RAW_GL),ZONE_FRESH,"the jump goes in front of GL's zone rule")
        ahead=RAW_GL+'-A PREROUTING -j HOMENSAI_CARRY_CTZ\n'
        self.assertEqual(own_carry.zone_payload(ahead),ZONE_FRESH.replace('-I PREROUTING 1','-D PREROUTING -j HOMENSAI_CARRY_CTZ\n-I PREROUTING 1'))
        self.assertEqual(own_carry.zone_payload(RAW_MINE),ZONE_FRESH.replace('-I PREROUTING 1 -j HOMENSAI_CARRY_CTZ\n',''))

    def test_placed_reads_the_bare_ct_of_iptables_save(self):
        self.assertTrue(own_carry.zone_placed(RAW_MINE),'iptables-save prints zone 0 as a bare -j CT')
        self.assertTrue(own_carry.zone_placed(RAW_MINE.replace('-j CT\n','-j CT --zone 0\n')))
        self.assertFalse(own_carry.zone_placed(RAW_MINE.replace('-j CT\n','-j CT --zone 4096\n')),'another zone is not ours')
        self.assertFalse(own_carry.zone_placed(RAW_MINE.replace('-j CT\n','-j CT --notrack\n')))
        behind=RAW_GL+'-A PREROUTING -j HOMENSAI_CARRY_CTZ\n-A HOMENSAI_CARRY_CTZ -i br-lan -p udp -m udp --dport 53 -j CT\n'
        self.assertFalse(own_carry.zone_placed(behind),"behind GL's zone rule the pin is dead")
        self.assertFalse(own_carry.zone_placed('-A PREROUTING -j HOMENSAI_CARRY_CTZ\n'),'jump without the rule')
        self.assertFalse(own_carry.zone_placed(''))

    def test_install_pins_before_the_divert_and_then_writes_nothing(self):
        self.k.raw=RAW_GL
        self.assertEqual(own_carry.install('wgclient1',self.k,self.run_dir,{'others':[]}),('5100',None))
        raw=next(i for i,c in enumerate(self.k.calls) if c.startswith('iptables-restore') and c.endswith('.raw'))
        main=next(i for i,c in enumerate(self.k.calls) if c.startswith('iptables-restore') and not c.endswith('.raw'))
        self.assertLess(raw,main,'the zone pin is in force before the DNAT exists')
        self.assertEqual(self.k.raw.split('\n')[0],'-A PREROUTING -j HOMENSAI_CARRY_CTZ','our jump is the first raw PREROUTING rule')
        self.assertTrue(own_carry.zone_placed(self.k.raw));self.assertEqual(self.k.logged(),[])
        self.k.calls=[]
        self.assertEqual(own_carry.install('wgclient1',self.k,self.run_dir,{'others':[]}),('5100',None))
        self.assertEqual(self.raw_writes(),[]);self.assertEqual(self.k.writes(),[]);self.assertEqual(self.k.logged(),[])

    def test_the_server_redirect_is_pinned_too(self):
        self.assertEqual(own_carry.install('wgclient1',self.k,self.run_dir,None),('5100',None))
        self.assertIn('--to-destination 1.1.1.1:53',self.k.nat);self.assertTrue(own_carry.zone_placed(self.k.raw))

    def test_a_rule_put_ahead_is_found_and_put_behind_with_one_line(self):
        own_carry.install('wgclient1',self.k,self.run_dir,{'others':[]})
        self.k.raw='-A PREROUTING -p udp -m udp --dport 53 -j pre_dns_deal_conn_zone\n'+self.k.raw  # GL's -I at its reload
        self.k.calls=[]
        self.assertEqual(own_carry.install('wgclient1',self.k,self.run_dir,{'others':[]}),('5100',None))
        self.assertEqual(len(self.raw_writes()),1);self.assertTrue(own_carry.zone_placed(self.k.raw))
        self.assertEqual([c for c in self.k.logged() if 'OWN-DNS-ZONE' in c],['logger -t homensai-vpn OWN-CARRY-REWRITTEN: OWN-DNS-ZONE on wgclient1'])

    def test_a_refused_raw_write_logs_once_and_the_carry_goes_on(self):
        def x(argv):
            if argv[0]=='iptables-restore' and argv[-1].endswith('.raw'):self.k.calls.append(' '.join(argv));return 2,''
            return self.k(argv)
        self.assertEqual(own_carry.install('wgclient1',x,self.run_dir,{'others':[]}),('5100',None),'fail-open: the carry as -47')
        self.assertIn('HOMENSAI_CARRY_DNS',self.k.nat)
        want=('logger -t homensai-vpn OWN-CARRY-IPTABLES: raw DNS zone piece not placed (iptables-restore rc 2) on wgclient1; '
              'LAN DNS of the carry as before')
        self.assertEqual([c for c in self.k.logged() if 'OWN-CARRY-IPTABLES' in c],[want])
        own_carry.install('wgclient1',x,self.run_dir,{'others':[]})
        self.assertEqual(len([c for c in self.k.logged() if 'OWN-CARRY-IPTABLES' in c]),1,'one line per reason and process')

    def test_release_remove_and_off_take_the_pin_away(self):
        own_carry.install('wgclient1',self.k,self.run_dir,{'others':[]})
        self.assertTrue(own_carry.dns_release(self.k,self.run_dir))
        order=[self.k.calls.index('iptables -w 5 -t nat -D PREROUTING -j HOMENSAI_CARRY_DNS'),
               self.k.calls.index('iptables -w 5 -t raw -D PREROUTING -j HOMENSAI_CARRY_CTZ'),self.k.calls.index('kill 4001')]
        self.assertEqual(order,sorted(order),'the redirect, then the pin, the cache last')
        self.assertNotIn('HOMENSAI_CARRY_CTZ',self.k.raw)
        self.k.raw='-A PREROUTING -j HOMENSAI_CARRY_CTZ\n:HOMENSAI_CARRY_CTZ - [0:0]\n-A HOMENSAI_CARRY_CTZ -i br-lan -p udp -m udp --dport 53 -j CT\n'
        self.assertEqual(own_carry.install('wgclient1',self.k,self.run_dir,{'others':[]},False),('5100',None))
        self.assertNotIn('HOMENSAI_CARRY_CTZ',self.k.raw,'handed: a left-over pin goes')
        self.assertTrue(own_carry.remove(self.k,self.run_dir))
        self.k.raw=':HOMENSAI_CARRY_CTZ - [0:0]\n'
        self.assertTrue(own_carry.present(self.k,self.run_dir),'a left-over chain counts as present')
        self.assertTrue(own_carry.remove(self.k,self.run_dir));self.assertNotIn('HOMENSAI_CARRY_CTZ',self.k.raw)

    def test_a_failed_first_install_leaves_no_pin_without_the_divert(self):
        # a12-49 Nano review D1: the pin alone would split GL's REDIRECT from its zoned answers
        def x(argv):
            if argv[0]=='iptables-restore' and not argv[-1].endswith('.raw'):self.k.calls.append(' '.join(argv));return 1,''
            return self.k(argv)
        self.assertEqual(own_carry.install('wgclient1',x,self.run_dir,{'others':[]}),(None,'OWN-CARRY-IPTABLES'))
        self.assertNotIn('HOMENSAI_CARRY_CTZ',self.k.raw,'no divert: no pin')
        own_carry.install('wgclient1',self.k,self.run_dir,{'others':[]})
        self.assertIn('-A PREROUTING -j HOMENSAI_CARRY_DNS',self.k.nat)
        self.k.filter=self.k.filter.replace('-A FORWARD -j HOMENSAI_CARRY_FWD\n','')
        self.assertEqual(own_carry.install('wgclient1',x,self.run_dir,{'others':[]}),(None,'OWN-CARRY-IPTABLES'))
        self.assertTrue(own_carry.zone_placed(self.k.raw),'the divert is still in force: the pin stays with it')

    def test_memo_resets_with_the_carry_and_a_stuck_pin_is_logged(self):
        # a12-49 Nano review D3 / D4
        own_carry.zone_memo='iptables-restore rc 2'
        own_carry.install('wgclient1',self.k,self.run_dir,{'others':[]})
        self.assertTrue(own_carry.dns_release(self.k,self.run_dir));self.assertIsNone(own_carry.zone_memo)
        def stuck(argv):
            if argv[:4]==['iptables','-w','5','-t'] and argv[4]=='raw':self.k.calls.append(' '.join(argv));return 1,''
            return self.k(argv)
        self.k.raw='-A PREROUTING -j HOMENSAI_CARRY_CTZ\n:HOMENSAI_CARRY_CTZ - [0:0]\n'
        self.assertEqual(own_carry.install('wgclient1',stuck,self.run_dir,{'others':[]},False),('5100',None))
        self.assertEqual([c for c in self.k.logged() if 'OWN-CARRY-IPTABLES' in c],
                         ['logger -t homensai-vpn OWN-CARRY-IPTABLES: raw DNS zone piece not placed (removal) on wgclient1; LAN DNS of the carry as before'])
        self.assertTrue(own_carry.remove(self.k,self.run_dir));self.assertIsNone(own_carry.zone_memo)
