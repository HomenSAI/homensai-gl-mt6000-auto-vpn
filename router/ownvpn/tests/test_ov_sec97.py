# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-97 security review of -96 (sec-web). Behaviour on both twins (Python is the reference; every pure call is replayed
on the Lua twin through test_ov_srv.Twin / ov_driver_srv; the resolver itself runs on both with fake sockets):
  SEC-01 (medium): the lane resolver accepted a forged answer from the LAN - fixed source port, ids 1, 2, 3..., socket on 0.0.0.0, only
         server address + port 53 + id checked. Now: random ids, the answer must carry the pending question (name, type, class), only
         the A records of the question name / its CNAME chain reach the lane set, a foreign answer is dropped (stat 'mismatch') and the
         query keeps waiting; the kill switch drops every packet to the lane resolver ports that did not come out of our tunnels
         (hv_ov_lanedns_in).
  SEC-02 (low): a hijacked OpenVPN server could push inactive / echo / tun-mtu / redirect-private / compression and a tunnel address
         inside a router network. Now they are ignored, --allow-compression forbids compressing what we send, and a pushed ifconfig
         inside a router network is rejected by openvpn before it is applied (VPN-OWN-356)."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_lanedns  # noqa: E402
import ov_lanes  # noqa: E402
import ov_ovnm  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_plan  # noqa: E402
from test_ov_srv import LUA, Twin  # noqa: E402

C = ov_codes.code


def qn(name):
    return b''.join(bytes([len(p)]) + p.encode() for p in name.split('.')) + b'\0'


def query(qid, name, qtype=1, qclass=1):
    return struct.pack('>HHHHHH', qid, 0x0100, 1, 0, 0, 0) + qn(name) + struct.pack('>HH', qtype, qclass)


def rr_a(owner, ip, ttl=300):
    return owner + struct.pack('>HHIH', 1, 1, ttl, 4) + bytes(int(x) for x in ip.split('.'))


def rr_cname(owner, target):
    return owner + struct.pack('>HHIH', 5, 1, 300, len(target)) + target


def answer(qid, qname, rrs, qtype=1, qclass=1, raw_q=None):
    q = raw_q if raw_q is not None else qn(qname) + struct.pack('>HH', qtype, qclass)
    return struct.pack('>HHHHHH', qid, 0x8180, 1, len(rrs), 0, 0) + q + b''.join(rrs)


def hx(b):
    return {'__hex__': b.hex()}


Q = query(0x4242, 'www.example.com')
PTR_Q = b'\xc0\x0c'  # a compression pointer to the question name


class AnswersCheckTheQuestion(Twin):
    """SEC-01: ov_lanes.answers(b, query) - exactly the pending question, only A records of its name / CNAME chain."""

    def a(self, b, q=Q):
        return self.call('ov_lanes.answers', hx(b), hx(q))

    def test_plain_answer_is_taken(self):
        r = self.a(answer(1, 'www.example.com', [rr_a(PTR_Q, '198.51.100.9')]))
        self.assertEqual(r['a'], [['198.51.100.9', 300]])
        self.assertEqual(r['id'], 1)

    def test_question_case_is_ignored(self):
        r = self.a(answer(1, 'WWW.Example.COM', [rr_a(PTR_Q, '198.51.100.9')]))
        self.assertEqual(r['a'], [['198.51.100.9', 300]])

    def test_other_question_is_refused(self):
        self.assertIsNone(self.a(answer(1, 'attacker-chosen.invalid', [rr_a(PTR_Q, '203.0.113.66')])))
        self.assertIsNone(self.a(answer(1, 'www.example.com', [rr_a(PTR_Q, '203.0.113.66')], qtype=28)))
        self.assertIsNone(self.a(answer(1, 'www.example.com', [rr_a(PTR_Q, '203.0.113.66')], qclass=3)))
        self.assertIsNone(self.a(answer(1, 'www.example.co', [rr_a(PTR_Q, '203.0.113.66')])))

    def test_no_question_or_two_questions_are_refused(self):
        b = answer(1, 'www.example.com', [rr_a(PTR_Q, '203.0.113.66')])
        self.assertIsNone(self.a(b[:4] + b'\x00\x00' + b[6:]))  # qdcount 0
        self.assertIsNone(self.a(b[:4] + b'\x00\x02' + b[6:]))  # qdcount 2
        self.assertIsNone(self.a(answer(1, '', [], raw_q=PTR_Q + struct.pack('>HH', 1, 1))))  # a pointer instead of the name

    def test_records_of_other_names_never_reach_the_set(self):
        r = self.a(answer(1, 'www.example.com', [rr_a(PTR_Q, '198.51.100.9'), rr_a(qn('bank.example.net'), '203.0.113.66')]))
        self.assertEqual(r['a'], [['198.51.100.9', 300]])

    def test_cname_chain_is_followed(self):
        r = self.a(answer(1, 'www.example.com', [rr_cname(PTR_Q, qn('cdn.example.net')), rr_cname(qn('cdn.example.net'), qn('edge.example.org')),
                                                 rr_a(qn('edge.example.org'), '198.51.100.20', 60), rr_a(qn('other.example.org'), '203.0.113.66')]))
        self.assertEqual(r['a'], [['198.51.100.20', 60]])

    def test_cname_chain_in_any_order_and_a_loop(self):
        r = self.a(answer(1, 'www.example.com', [rr_a(qn('b.example.net'), '198.51.100.21'), rr_cname(qn('a.example.net'), qn('b.example.net')),
                                                 rr_cname(PTR_Q, qn('a.example.net')), rr_cname(qn('b.example.net'), PTR_Q)]))
        self.assertEqual(r['a'], [['198.51.100.21', 300]])

    def test_without_query_the_old_answer(self):
        r = self.call('ov_lanes.answers', hx(answer(1, 'x.example', [rr_a(qn('y.example'), '198.51.100.30')])))
        self.assertEqual(r['a'], [['198.51.100.30', 300]])

    def test_damaged_query_refuses(self):
        self.assertIsNone(self.a(answer(1, 'www.example.com', [rr_a(PTR_Q, '198.51.100.9')]), Q[:20]))


class FakeSock:
    def __init__(self, port):
        self.sent, self.port = [], port

    def sendto(self, data, addr):
        self.sent.append((data, addr))

    def getsockname(self):
        return ('0.0.0.0', self.port)

    def close(self):
        pass


def resolver():
    r = ov_lanedns.Resolver(tempfile.mkdtemp())
    r.text = 'x'
    r.conf = {'port': 5353, 'ttl_min': 60, 'grace': 30,
              'lanes': [{'set': 'tv', 'sport': 5361, 'servers': ['192.0.2.53'], 'domains': ['example.com']}]}
    r.listen, r.ups = FakeSock(5353), {'tv': FakeSock(5361)}
    nft = []

    class Ctx:
        def run(self, argv, text=None):
            nft.append(text)
            return 0, '', ''
    r.ctx = Ctx()
    return r, nft


class ResolverPy(unittest.TestCase):
    """SEC-01 on the Python resolver (the Lua twin: ResolverLua)."""

    def test_ids_are_random_and_unique(self):
        r, _n = resolver()
        ids = []
        for i in range(200):
            r.on_query(query(0x4000 + i, 'www.example.com'), ('192.168.8.100', 40000 + i))
            ids.append(struct.unpack('>H', r.ups['tv'].sent[-1][0][:2])[0])
        self.assertEqual(len(set(ids)), 200)
        self.assertNotIn(0, ids)
        self.assertLess(sum(1 for a, b in zip(ids, ids[1:]) if b == a + 1), 3)
        self.assertEqual(sorted(r.pending), sorted(ids))

    def test_new_id_never_reuses_a_pending_id(self):
        pend = {i: 1 for i in range(1, 65535)}  # only 65535 free
        self.assertEqual(ov_lanedns.new_id(pend), 65535)

    def test_forged_answer_is_dropped_and_the_real_one_still_taken(self):
        r, nft = resolver()
        r.on_query(query(0x4001, 'www.example.com'), ('192.168.8.100', 40001))
        nid = struct.unpack('>H', r.ups['tv'].sent[-1][0][:2])[0]
        r.on_answer('tv', answer(nid, 'attacker-chosen.invalid', [rr_a(PTR_Q, '203.0.113.66')]), ('192.0.2.53', 53))
        self.assertEqual(r.stat['mismatch'], 1)
        self.assertFalse(nft)
        self.assertFalse(r.listen.sent)
        self.assertIn(nid, r.pending, 'the query keeps waiting for the real answer')
        # the real answer (the question matches): only the record of the asked name goes into the set
        r.on_answer('tv', answer(nid, 'www.example.com', [rr_a(qn('bank.example.net'), '203.0.113.67'), rr_a(PTR_Q, '198.51.100.9')]),
                    ('192.0.2.53', 53))
        self.assertEqual(r.listen.sent[-1][1], ('192.168.8.100', 40001))
        self.assertEqual(r.listen.sent[-1][0][:2], b'\x40\x01')
        self.assertTrue(any('198.51.100.9' in (t or '') for t in nft))
        self.assertFalse(any('203.0.113.67' in (t or '') for t in nft))
        self.assertNotIn(nid, r.pending)

    def test_real_answer_fills_the_set(self):
        r, nft = resolver()
        r.on_query(query(0x4001, 'www.example.com'), ('192.168.8.100', 40001))
        nid = struct.unpack('>H', r.ups['tv'].sent[-1][0][:2])[0]
        r.on_answer('tv', answer(nid + 1 if nid < 65535 else 1, 'www.example.com', [rr_a(PTR_Q, '203.0.113.68')]), ('192.0.2.53', 53))
        self.assertFalse(r.listen.sent)
        r.on_answer('tv', answer(nid, 'www.example.com', [rr_a(PTR_Q, '198.51.100.9')]), ('192.0.2.53', 53))
        self.assertTrue(any('198.51.100.9' in (t or '') for t in nft))
        self.assertEqual(r.listen.sent[-1][0][:2], b'\x40\x01')
        self.assertEqual(r.stat['mismatch'], 0)


LUA_RESOLVER = r'''
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
package.preload['socket']=function()
  local s={}
  function s.udp() return {setoption=function() return true end,setsockname=function() return true end,settimeout=function() end,
    sendto=function() return 1 end,receivefrom=function() return nil end,close=function() end} end
  function s.select() return {} end
  return s
end
local json=require('cjson')
local f=assert(io.open(dir..'/ov_lanedns.lua','rb'))
local src=f:read('*a');f:close()
local at=assert(string.find(src,"local ram='/var/run/homensai-ov'",1,true))
local R,new=assert(loadstring(string.sub(src,1,at-1)..'\nreturn R,new\n'))()
local c=json.decode(io.read('*a'))
local r=new(arg[2])
r.conf={port=5353,ttl_min=60,grace=30,lanes={{set='tv',sport=5361,servers={'192.0.2.53'},domains={'example.com'}}}}
local up,cl,nft={},{},{}
r.listen={send=function(_,d,ip,port) cl[#cl+1]={d,ip,port} end}
r.ups={tv={send=function(_,d,ip,port) up[#up+1]={d,ip,port} end}}
r.ctx.run=function(_,argv,text) nft[#nft+1]=text or '';return 0 end
local function unhex(h) return (string.gsub(h,'%x%x',function(x) return string.char(tonumber(x,16)) end)) end
local out={ids={},sent={},nft={}}
for _,s in ipairs(c) do
  if s.q then
    r:on_query(unhex(s.q),'192.168.8.100',s.port)
    local d=up[#up][1];out.ids[#out.ids+1]=string.byte(d,1)*256+string.byte(d,2)
  else
    local a=unhex(s.a)
    local id=s.id=='last' and out.ids[#out.ids] or s.id
    a=string.char(math.floor(id/256),id%256)..string.sub(a,3)
    r:on_answer('tv',a,'192.0.2.53',53)
  end
end
for _,x in ipairs(cl) do out.sent[#out.sent+1]={string.byte(x[1],1)*256+string.byte(x[1],2),x[3]} end
out.nft=nft
out.mismatch=r.stat.mismatch
local n=0;for _ in pairs(r.pending) do n=n+1 end
out.pending=n
print(json.encode(out))
'''


@unittest.skipUnless(LUA, 'lua5.1 not installed (the Lua twin is checked in the test image)')
class ResolverLua(unittest.TestCase):
    """SEC-01 on the Lua resolver (the router runs it): the same steps as ResolverPy, sockets replaced by stubs."""

    def run_lua(self, steps):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'drv.lua')
            with open(p, 'w', encoding='utf-8') as f:
                f.write(LUA_RESOLVER)
            r = subprocess.run([LUA, p, str(LIBLUA), d], input=json.dumps(steps), capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr[-1500:])
            return json.loads(r.stdout)

    def test_ids_are_random_and_unique(self):
        out = self.run_lua([{'q': query(0x4000 + i, 'www.example.com').hex(), 'port': 40000 + i} for i in range(200)])
        ids = out['ids']
        self.assertEqual(len(set(ids)), 200)
        self.assertNotIn(0, ids)
        self.assertLess(sum(1 for a, b in zip(ids, ids[1:]) if b == a + 1), 3)
        self.assertEqual(out['pending'], 200)

    def test_forged_then_real(self):
        out = self.run_lua([{'q': query(0x4001, 'www.example.com').hex(), 'port': 40001},
                            {'a': answer(0, 'attacker-chosen.invalid', [rr_a(PTR_Q, '203.0.113.66')]).hex(), 'id': 'last'},
                            {'a': answer(0, 'www.example.com', [rr_a(qn('bank.example.net'), '203.0.113.67'), rr_a(PTR_Q, '198.51.100.9')]).hex(),
                             'id': 'last'}])
        self.assertEqual(out['mismatch'], 1)
        self.assertEqual(out['sent'], [[0x4001, 40001]])
        self.assertTrue(any('198.51.100.9' in t for t in out['nft']))
        self.assertFalse(any('203.0.113.66' in t or '203.0.113.67' in t for t in out['nft']))
        self.assertEqual(out['pending'], 0)


class KillSwitchDropsForeignAnswers(Twin):
    """SEC-01: the lane resolver ports accept packets only from our tunnels (both firewall backends keep the rule)."""

    def test_rule(self):
        lanes = [{'set': 'video', 'mark': '0x00020000', 'sport': 5362}, {'set': 'tv', 'mark': '0x00030000', 'sport': 5363},
                 {'set': 'nodns', 'mark': '0x00040000'}]
        t = self.call('ov_plan.nft_text', ['ovw1', 'ovo2'], lanes, None, 5353)
        rule = ('add rule inet homensai_ov input iifname != { "ovw1", "ovo2" } udp dport { 5362, 5363 } counter drop '
                'comment "hv_ov_lanedns_in"')
        self.assertIn(rule, t.split('\n'))
        self.assertIn(rule, ov_plan.fw_nft_text(t).split('\n'))  # the iptables backend (MT3000): the input chain stays in nft
        self.assertEqual(ov_plan.nft_text(['ovw1'], [], None, 5353).count('hv_ov_lanedns_in'), 0)
        self.call('ov_plan.nft_text', [], lanes[:1], None, None)  # no tunnel yet: the placeholder device like hv_ov_leak_lanedns
        self.assertIn('iifname != { "ovw0" } udp dport { 5362 }', ov_plan.nft_text([], lanes[:1], None, None))


SPEC = {'dev': 'ovo1', 'host': '198.51.100.5', 'port': 1194, 'proto': 'udp', 'ca': '/var/run/x/ca.pem', 'tls_auth': '/var/run/x/tls.key',
        'key_direction': 1, 'cipher': 'AES-256-CBC', 'auth': 'SHA512', 'comp_lzo': 'no', 'mtu': 1420}
ADDR = json.dumps([
    {'ifname': 'lo', 'addr_info': [{'family': 'inet', 'local': '127.0.0.1', 'prefixlen': 8}]},
    {'ifname': 'br-lan', 'addr_info': [{'family': 'inet', 'local': '192.168.8.1', 'prefixlen': 24},
                                       {'family': 'inet6', 'local': 'fe80::1', 'prefixlen': 64}]},
    {'ifname': 'br-guest', 'addr_info': [{'family': 'inet', 'local': '192.168.9.1', 'prefixlen': 24}]},
    {'ifname': 'eth0', 'addr_info': [{'family': 'inet', 'local': '10.20.30.40', 'prefixlen': 22}]},
    {'ifname': 'ovo1', 'addr_info': [{'family': 'inet', 'local': '10.8.3.4', 'prefixlen': 24}]},
    {'ifname': 'ovw1', 'addr_info': [{'family': 'inet', 'local': '10.5.0.2', 'prefixlen': 32}]},
    {'ifname': 'bad', 'addr_info': [{'family': 'inet', 'local': '300.1.1.1', 'prefixlen': 24}, 'x']}, 7])


def filters(a, kind):
    return [a[i + 2] for i in range(len(a) - 2) if a[i] == '--pull-filter' and a[i + 1] == kind]


class OpenVpnPush(Twin):
    """SEC-02: what a server may still push."""

    def argv(self, spec):
        a, err = self.call('ov_ovpn.argv', spec, '/var/run/x')
        self.assertIsNone(err)
        return a

    def test_ignored_options_and_compression(self):
        a = self.argv(SPEC)
        ign = filters(a, 'ignore')
        for opt in ('inactive', 'echo', 'tun-mtu', 'redirect-private', 'comp-lzo', 'compress', 'route', 'dhcp-option', 'ping'):
            self.assertIn(opt, ign)
        self.assertNotIn('ifconfig', ign)  # the tunnel address itself still comes from the push
        self.assertEqual(a[a.index('--allow-compression') + 1], 'no')
        self.assertLess(a.index('--allow-compression'), a.index('--comp-lzo'))

    def test_profile_without_comp_lzo_keeps_the_server_framing(self):
        sp = dict(SPEC)
        del sp['comp_lzo']
        a = self.argv(sp)
        self.assertNotIn('comp-lzo', filters(a, 'ignore'))
        self.assertNotIn('compress', filters(a, 'ignore'))
        self.assertEqual(a[a.index('--allow-compression') + 1], 'no')

    def test_profile_with_compression_never_compresses_what_we_send(self):
        for c in ('yes', 'adaptive'):
            a = self.argv(dict(SPEC, comp_lzo=c))
            self.assertEqual(a[a.index('--allow-compression') + 1], 'asym')
            self.assertEqual(a[a.index('--comp-lzo') + 1], c)

    def test_local_nets(self):
        nets = self.call('ov_ovpn.local_nets', ADDR)
        self.assertEqual(nets, ['192.168.8.0/24', '192.168.9.0/24', '10.20.28.0/22'])
        for bad in ('', 'not json', '{}', '[1, 2]'):
            self.assertEqual(self.call('ov_ovpn.local_nets', bad), [])

    def test_ifconfig_rejects(self):
        r = self.call('ov_ovpn.ifconfig_rejects', ['192.168.8.0/24', '10.20.28.0/22', '172.16.0.0/12', '10.0.0.0/8', '192.0.2.7/32',
                                                    '203.0.113.128/25', '198.51.100.0/2', '0.0.0.0/0', 'x', '1.2.3.4/33'])
        self.assertEqual(r, ['ifconfig 192.168.8.', 'ifconfig 10.20.28.', 'ifconfig 10.20.29.', 'ifconfig 10.20.30.', 'ifconfig 10.20.31.',
                             'ifconfig 172.16.', 'ifconfig 172.17.', 'ifconfig 172.18.', 'ifconfig 172.19.', 'ifconfig 172.20.',
                             'ifconfig 172.21.', 'ifconfig 172.22.', 'ifconfig 172.23.', 'ifconfig 172.24.', 'ifconfig 172.25.',
                             'ifconfig 172.26.', 'ifconfig 172.27.', 'ifconfig 172.28.', 'ifconfig 172.29.', 'ifconfig 172.30.',
                             'ifconfig 172.31.', 'ifconfig 10.', 'ifconfig 192.0.2.7 ', 'ifconfig 203.0.113.'])
        self.assertEqual(len(self.call('ov_ovpn.ifconfig_rejects', ['10.%d.0.0/16' % i for i in range(100)])), ov_ovpn.REJECT_MAX)

    def test_rejects_come_first_and_spec_is_checked(self):
        a = self.argv(dict(SPEC, lan_nets=['192.168.8.0/24', '192.0.2.7/32']))
        self.assertEqual(filters(a, 'reject'), ['ifconfig 192.168.8.', 'ifconfig 192.0.2.7 '])
        first_ignore = next(i for i in range(len(a) - 1) if a[i] == '--pull-filter' and a[i + 1] == 'ignore')
        self.assertTrue(all(a[i + 1] != 'reject' for i in range(first_ignore, len(a) - 1) if a[i] == '--pull-filter'))
        for bad in ('192.168.8.0/24', ['192.168.8.0'], ['192.168.8.0/24/1'], ['x/24'], ['10.0.0.0/8'] * 33):
            a2, err = self.call('ov_ovpn.argv', dict(SPEC, lan_nets=bad), '/var/run/x')
            self.assertIsNone(a2)
            self.assertEqual(err, {'code': C('OWN-OVPN-SPEC-BAD'), 'reason': 'lan_nets'})
        a3, err = self.call('ov_ovnm.argv', dict(SPEC, lan_nets=['192.168.8.0/24']), '/var/run/x')  # the router's launch (no management)
        self.assertIsNone(err)
        self.assertEqual(filters(a3, 'reject'), ['ifconfig 192.168.8.'])
        self.assertIn('--allow-compression', a3)

    def test_rejected_push_ends_with_its_code_management(self):
        s = self.call('ov_ovpn.session', '198.51.100.5', 1194)
        steps = [{'ev': 'state', 'state': 'AUTH'},
                 {'ev': 'log', 'text': "Pushed option rejected by filter: 'ifconfig 192.168.8.7 255.255.255.0'. Restarting.",
                  'auth_failed': False},
                 {'ev': 'state', 'state': 'RECONNECTING', 'detail': 'Offending option received from server', 'kind': 'other'}]
        verdict = None
        for e in steps:
            s, _acts, v = self.call('ov_ovpn.session_step', s, e, 100)
            verdict = v or verdict
        self.assertEqual(verdict, {'code': C('OWN-OVPN-PUSH-LAN'), 'decide': True})

    def test_rejected_push_ends_with_its_code_no_management(self):
        s = self.call('ov_ovnm.session', '198.51.100.5', 1194)
        verdict = None
        for ln in ('TLS: Initial packet from [AF_INET]198.51.100.5:1194',
                   "Pushed option rejected by filter: 'ifconfig 192.168.8.7 255.255.255.0'. Restarting.",
                   'SIGTERM[soft,Offending option received from server] received, process exiting'):
            s, v = self.call('ov_ovnm.line', s, ln)
            verdict = v or verdict
        self.assertEqual(verdict, {'code': C('OWN-OVPN-PUSH-LAN'), 'decide': True})

    def test_code(self):
        self.assertEqual(C('OWN-OVPN-PUSH-LAN'), 'VPN-OWN-356')
        self.assertEqual(ov_codes.CODES['VPN-OWN-356']['class'], 'temp')


if __name__ == '__main__':
    unittest.main()
