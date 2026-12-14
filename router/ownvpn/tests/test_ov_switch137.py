# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-137 switching decisions (independent audit of -136, private/fix-a1270/REVIEW-136-CODEX63-20261212.ru.md):
  C4  the return to the primary / the owner's member / the lane's home needs THIS tick's answer: a miss the rule steady_miss tolerates
      keeps the answer window, it never moves the LAN at that moment (was: ok=false wait_sites=true -> VPN-OWN-063 + switch)  -> Return
  C5  a lane moves to its member of the other protocol only on a FRESH active answer - the pair's _fresh_answer (was: a passive «ok» or
      a site answer 9 s old -> VPN-OWN-034); the same for the make-before-break of a leaving server                          -> LaneFresh
  C8  a site answer / an RX window belongs to the measurement identity (peer key + server id + endpoint + connection generation):
      server B sharing A's public key never inherits A's answer (was: ok=true judged=sites by A's result)                      -> Judge
  C9  a WAN outage resets the RX window: after the WAN returns only NEW data counts (was: judged=traffic by the old bytes) -> Judge
  C10 a spare OpenVPN without a session is judged by ONE reader of the pre-auth probe (ov_ovprof.probe_alive): the record of the
      same IP for another port / protocol is no verdict, one freshness boundary (< fresh, the value unchanged)                -> Held
  C12 the lane DNS resolver: the first server's SERVFAIL never drops the query - the first good answer is taken; the failure goes
      to the client only when every server failed or at the deadline (was: the pending query removed, the good answer ignored) -> LaneDns
Every pure call is replayed on the Lua twin (test_ov_srv.Twin; lua5.1 on PATH, e.g. the homensai-ownvpn-lab image)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
from test_ov_srv import LUA, Twin  # noqa: E402
import test_ov_hold as H  # noqa: E402
import ov_judge  # noqa: E402

LIBLUA = (PKG / 'lua').resolve()

C = ov_codes.code
NOW = 1000
RET = {'bridge': 'on', 'return_primary': 'always', 'return_after': 60, 'steady_miss': 2}
LANE = {'bridge': 'on', 'return_primary': 'never', 'fails_needed': 2, 'restart': 'on', 'restart_every': 300, 'attempts_per_min': 99,
        'budget_lane': 99}
MISS = {'ok': False, 'wait_sites': True}  # the primary's current probe failed, the judge waits for the sites


def on_v1():
    m = H.model()
    m['channels'][0]['active'] = 'v1'
    return m


def ret_state(window=60):
    """The pair carries on v1; t1 (the primary) answered unbroken for `window` s (19 answers in the ring)."""
    return {'fails': {'t1': 0, 'v1': 0}, 'stats': {'t1': {'ring': '1' * 19, 'rtt': 20, 'ok_since': NOW - window},
                                                     'v1': {'ring': '1' * 20, 'rtt': 20, 'ok_since': NOW - 900}}}


class Return(Twin):
    def decide(self, st, t1, m=None, facts=None):
        f = {'ovpn_next': {'v1': True}}
        f.update(facts or {})
        return self.call('ov_ctl.decide', m or on_v1(), st, {'t1': t1, 'v1': True}, NOW, RET, True, f)

    def test_c4_failed_current_probe_never_returns(self):
        act, st = self.decide(ret_state(), MISS)
        self.assertEqual(act['do'], 'none', act)
        self.assertNotEqual(act.get('code'), C('OWN-RETURN-PRIMARY'))
        self.assertEqual(st['stats']['t1']['ok_since'], NOW - 60)  # the tolerated miss keeps the window
        act, _st = self.decide(st, True)  # the next answer: the window already counts, the return goes now
        self.assertEqual((act['do'], act['code'], act['tunnel']), ('switch', C('OWN-RETURN-PRIMARY'), 't1'))

    def test_c4_plain_miss_and_answer(self):
        act, _st = self.decide(ret_state(), False)
        self.assertEqual(act['do'], 'none', act)
        act, _st = self.decide(ret_state(), True)
        self.assertEqual((act['do'], act['code']), ('switch', C('OWN-RETURN-PRIMARY')))

    def test_c4_owner_member_needs_the_answer(self):
        m = on_v1()
        m['channels'][0]['primary'] = 'v1'  # the carrier is the primary; the owner chose t1 (manual.json)
        act, _st = self.decide(ret_state(), MISS, m, {'manual': {'c1': 't1'}})
        self.assertEqual(act['do'], 'none', act)
        act, _st = self.decide(ret_state(), True, m, {'manual': {'c1': 't1'}})
        self.assertEqual((act['do'], act['tunnel'], act.get('owner')), ('switch', 't1', True))


class LaneFresh(Twin):
    def lanes(self, st, probes, lanes=H.LANES, nxt=False, m=None):
        if m is None:
            m = H.model()
            m['channels'][1]['active'] = 'v2'
        return self.call('ov_ctl.decide_lanes', m, st, dict({'t1': True, 'v1': True}, **probes), NOW, LANE, lanes, True,
                         {'ovpn_next': {'v1': True, 'v2': nxt}, 'sessions': 3})

    def dead_v2(self):
        """The lane c2 carries on OpenVPN v2 (its executor has no host left), its WireGuard member t2 answered for 900 s."""
        return {'fails': {'t2': 0, 'v2': 2}, 'stats': {'t2': {'ring': '1' * 20, 'rtt': 20, 'ok_since': NOW - 900}}}

    def test_c5_passive_ok_does_not_move_the_lane(self):
        act, _st = self.lanes(self.dead_v2(), {'t2': {'ok': True, 'passive': True}, 'v2': False})
        self.assertNotEqual(act['do'], 'switch', act)
        self.assertNotEqual(act.get('code'), C('OWN-CHANNEL-SWITCH'))

    def test_c5_stale_sites_do_not_move_the_lane(self):
        act, _st = self.lanes(self.dead_v2(), {'t2': {'ok': True, 'judged': 'sites', 'web_age': 9}, 'v2': False})
        self.assertNotEqual(act['do'], 'switch', act)

    def test_c5_fresh_answer_moves_the_lane(self):
        for p in (True, {'ok': True}, {'ok': True, 'judged': 'sites', 'web_age': 3}):
            act, _st = self.lanes(self.dead_v2(), {'t2': p, 'v2': False})
            self.assertEqual((act['do'], act['code'], act['tunnel'], act['from']), ('switch', C('OWN-CHANNEL-SWITCH'), 't2', 'v2'), p)

    def test_c4_lane_home_needs_the_answer(self):
        m = H.model()
        m['channels'][1]['active'] = 'v2'  # the lane carries on v2, its home t2 answered for 900 s (return_after 300)
        st = {'fails': {'t2': 0, 'v2': 0}, 'stats': {'t2': {'ring': '1' * 20, 'rtt': 20, 'ok_since': NOW - 900},
                                                    'v2': {'ring': '1' * 20, 'rtt': 20, 'ok_since': NOW - 900}}}
        act, _st = self.lanes(st, {'t2': False, 'v2': True}, nxt=True, m=m)
        self.assertNotEqual(act.get('code'), C('OWN-LANE-HOME'), act)
        act, _st = self.lanes(st, {'t2': True, 'v2': True}, nxt=True, m=m)
        self.assertEqual((act['do'], act['code'], act['tunnel']), ('switch', C('OWN-LANE-HOME'), 't2'))

    def test_c5_leave_waits_for_a_fresh_member(self):
        m = H.model()
        m['channels'][0]['active'] = 'v1'
        st = {'fails': {}, 'stats': {}}
        for t1, want in (({'ok': True, 'passive': True}, False), ({'ok': True, 'judged': 'sites', 'web_age': 9}, False), (True, True)):
            act, _st = self.call('ov_ctl.decide_leave', m, st, {'t1': t1, 'v1': True}, NOW, {'bridge': 'on'}, H.LANES, True,
                                 {'ovpn_next': {'v1': True}}, ['v1'])
            self.assertEqual(act['do'] == 'switch' and act.get('tunnel') == 't1', want, (t1, act))


FOUR = '\n'.join('W ' + x[0] + ' ' + (x[2] if i < 4 else '000') for i, x in enumerate(ov_judge.SITES))  # 4 of 6 answered
MISS0 = {'ok': False, 'gen': 0}


def kp(idn, rx, pub='P'):
    return {'t1': {'pub': pub, 'rx': rx, 'idn': idn}}


class Judge(unittest.TestCase):
    """The daemon's judge_tick (both twins: ov_driver_switch137app.lua)."""

    def py_rows(self, steps):
        import ov_main
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, 'ram'), exist_ok=True)
        app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda line: None)
        app.ctx.run = lambda argv, stdin=None, **k: (0, '', '')
        app.say = lambda code, fields=None: None
        rows = []
        for st in steps:
            w = st.get('write')
            if w and w['tid'] in app.__dict__.get('_jjob', {}):
                with open(app._jjob[w['tid']]['path'], 'w') as f:
                    f.write(w['text'])
            res = app.judge_tick(json.loads(json.dumps(st['probes'])), [('t1', 'ovw1', 1, ['1.1.1.1'])], {'tunnels': {'t1': {'hs_age': 30}}},
                                 st['kp'], st['now'], bool(st.get('wan_down')), set(st.get('carriers', [])), set())
            rows.append({'probes': {t: [p.get('ok') is True, p.get('passive') is True, p.get('wait_sites') is True, p.get('judged')]
                                    for t, p in res.items()}, 'jobs': sorted(app._jjob) or None})
        return rows

    def py_held(self, held):
        import ov_main
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, 'ram'), exist_ok=True)
        app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda line: None)
        out = []
        for x in held:
            app._ovprobe_seen = json.loads(json.dumps(x['fx']))
            app.settings['ovpn_probe_fresh'] = x['fresh']
            out.append(app.ovpn_held('v2', json.loads(json.dumps(x['e'])), x['now']))
        return out

    def both(self, steps, idn=(), keys=(), held=()):
        import ov_main
        rows = self.py_rows(steps)
        out = {'rows': rows, 'idn': [ov_main.App.judge_idn(*x) for x in idn], 'keys': [ov_main.App.judge_key_of(x[0]) for x in keys],
               'held': self.py_held(held)}
        if LUA is not None:
            d = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, d, True)
            os.makedirs(os.path.join(d, 'ram'), exist_ok=True)
            r = subprocess.run([LUA, str(HERE / 'ov_driver_switch137app.lua'), str(LIBLUA)],
                               input=json.dumps({'conf': os.path.join(d, 'conf'), 'ram': os.path.join(d, 'ram'), 'steps': steps,
                                                 'idn': [list(x) for x in idn], 'keys': [list(x) for x in keys], 'held': list(held)}),
                               capture_output=True, text=True, encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
            self.assertEqual(r.returncode, 0, r.stderr[-1500:])
            got = {k: [] if v == {} else v for k, v in json.loads(r.stdout.strip().splitlines()[-1]).items()}  # cjson: an empty array = {}
            self.assertEqual(got['rows'], json.loads(json.dumps(rows)))
            self.assertEqual(got['idn'], out['idn'])
            self.assertEqual([None if k == {} else k for k in got['keys']], out['keys'])
            self.assertEqual(got['held'], out['held'])
        return out

    def test_c8_identity(self):
        t = {'id': 't1', 'active': 's1'}
        s = {'pub': 'P', 'host': '203.0.113.1', 'port': 51820}
        out = self.both([], idn=[(t, s, {}), (t, s, {'restarts': {'t1': 900}}), (dict(t, active='s2'), dict(s, host='203.0.113.2'), None)],
                        keys=[({'pub': 'P'},), ({'pub': 'P', 'idn': 'X'},), (None,)])
        self.assertEqual(out['idn'], ['P|s1|203.0.113.1|51820|-', 'P|s1|203.0.113.1|51820|900.000', 'P|s2|203.0.113.2|51820|-'])
        self.assertEqual(out['keys'], ['P', 'X', None])

    def test_c8_cmd_tick_passes_the_identity(self):
        for f, needle in ((PKG / 'py' / 'ov_main.py', "'idn': self.judge_idn(t, s, st)"), (LIBLUA / 'ov_main.lua', 'idn=App.judge_idn(t,s,st)')):
            self.assertEqual(f.read_text(encoding='utf-8').count(needle), 1, f)

    def test_c8_shared_key_never_inherits_the_sites(self):
        a, b = 'P|s1|203.0.113.1|51820|-', 'P|s2|203.0.113.2|51820|-'
        steps = [{'now': 0, 'kp': kp(a, 1000), 'probes': {'t1': MISS0}, 'carriers': ['t1']},
                 {'now': 2, 'kp': kp(a, 1000), 'probes': {'t1': MISS0}, 'carriers': ['t1'], 'write': {'tid': 't1', 'text': FOUR}},
                 {'now': 4, 'kp': kp(b, 0), 'probes': {'t1': MISS0}, 'carriers': ['t1']}]
        rows = self.both(steps)['rows']
        self.assertEqual(rows[1]['probes']['t1'][:1] + rows[1]['probes']['t1'][3:], [True, 'sites'])  # A answered 4 of 6 sites
        self.assertFalse(rows[2]['probes']['t1'][0], rows[2])  # B: the same key, another server - no answer of its own yet
        self.assertNotEqual(rows[2]['probes']['t1'][3], 'sites')
        self.assertEqual(rows[2]['jobs'], ['t1'])  # B's own check runs
        same = [dict(x, kp=kp(a, x['kp']['t1']['rx'])) for x in steps]  # the same server: the answer stays (control)
        self.assertEqual(self.both(same)['rows'][2]['probes']['t1'][3], 'sites')

    def test_c8_restart_is_a_new_measurement(self):
        a, a2 = 'P|s1|203.0.113.1|51820|-', 'P|s1|203.0.113.1|51820|3.000'
        steps = [{'now': 0, 'kp': kp(a, 1000), 'probes': {'t1': MISS0}, 'carriers': ['t1']},
                 {'now': 2, 'kp': kp(a, 1000), 'probes': {'t1': MISS0}, 'carriers': ['t1'], 'write': {'tid': 't1', 'text': FOUR}},
                 {'now': 4, 'kp': kp(a2, 1000), 'probes': {'t1': MISS0}, 'carriers': ['t1']}]
        self.assertNotEqual(self.both(steps)['rows'][2]['probes']['t1'][3], 'sites')

    def test_c9_wan_loss_resets_the_rx_window(self):
        a = 'P|s1|203.0.113.1|51820|-'
        steps = [{'now': 0, 'kp': kp(a, 0), 'probes': {'t1': MISS0}, 'carriers': ['t1']},
                 {'now': 5, 'kp': kp(a, 3000), 'probes': {'t1': MISS0}, 'carriers': ['t1'], 'wan_down': True},
                 {'now': 6, 'kp': kp(a, 3000), 'probes': {'t1': MISS0}, 'carriers': ['t1']}]
        rows = self.both(steps)['rows']
        self.assertNotEqual(rows[2]['probes']['t1'][3], 'traffic', rows)  # no new data after the WAN returned
        self.assertFalse(rows[2]['probes']['t1'][0])
        steps[1].pop('wan_down')  # control: the WAN stayed up - 3000 B over 6 s is data arriving
        self.assertEqual(self.both(steps)['rows'][2]['probes']['t1'][3], 'traffic')
        steps = [dict(x) for x in steps]  # after the outage new data counts again once the window has 5 s
        steps[1]['wan_down'] = True
        steps += [{'now': 11, 'kp': kp(a, 9000), 'probes': {'t1': MISS0}, 'carriers': ['t1']}]
        self.assertEqual(self.both(steps)['rows'][3]['probes']['t1'][3], 'traffic')


    def test_c10_held_spare_reads_the_same_probe(self):
        e = {'id': 'v2', 'kind': 'ovpn', 'servers': [TCP443]}
        same = {'id': 'v2', 'kind': 'ovpn', 'servers': [dict(TCP443, port=1194, proto='udp')]}
        cases = [{'fx': {IP: UDP1194}, 'e': e, 'now': 1000, 'fresh': 600},     # another port / protocol: unknown (was True)
                 {'fx': {IP: UDP1194}, 'e': same, 'now': 1000, 'fresh': 600},  # the same endpoint: alive
                 {'fx': {IP: UDP1194}, 'e': same, 'now': 1600, 'fresh': 600},  # exactly 600 s: unknown like probe_view (was True)
                 {'fx': {IP: dict(UDP1194, alive=False)}, 'e': same, 'now': 1000, 'fresh': 600}]
        self.assertEqual(self.both([], held=cases)['held'], [None, True, None, False])


IP = '198.51.100.4'
UDP1194 = {'alive': True, 'at': 1000, 'rtt_ms': 20, 'proto': 'udp', 'port': 1194}
TCP443 = {'host': IP, 'port': 443, 'proto': 'tcp', 'id': 'h4'}


class Held(Twin):
    def test_c10_probe_alive_is_per_endpoint(self):
        for row, rec, now, want in (
                (TCP443, UDP1194, 1000, None),                                      # the IP answered on UDP/1194: nothing about TCP/443
                (dict(TCP443, port=1194, proto='udp'), UDP1194, 1000, True),
                (dict(TCP443, port=1194, proto='udp'), UDP1194, 1599, True),
                (dict(TCP443, port=1194, proto='udp'), UDP1194, 1600, None),        # exactly `fresh` s old: no longer fresh
                (dict(TCP443, port=None, proto=None), UDP1194, 1000, True),         # no port / protocol = as targets probes it
                (dict(TCP443, proto='tcp-client'), dict(UDP1194, proto='tcp', port=443), 1000, True),
                (dict(TCP443, port=1194, proto='udp'), dict(UDP1194, alive=False), 1000, False)):
            self.assertEqual(self.call('ov_ovprof.probe_alive', row, rec, now, 600), want, (row, rec, now))
        self.assertEqual(self.call('ov_ovprof.probe_ep', {'port': 0, 'proto': 'TCP'}), [1194, 'udp'])

TWO = ['192.0.2.53', '192.0.2.54']
LUA_LANEDNS = r"""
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
r.conf={port=5353,ttl_min=60,grace=30,lanes={{set='tv',sport=5361,servers=c.servers,domains={'example.com'}}}}
local up,cl,nft={},{},{}
r.listen={send=function(_,d,ip,port) cl[#cl+1]={d,ip,port} end}
r.ups={tv={send=function(_,d,ip,port) up[#up+1]={d,ip,port} end}}
r.ctx.run=function(_,argv,text) nft[#nft+1]=text or '';return 0 end
local function unhex(h) return (string.gsub(h,'%x%x',function(x) return string.char(tonumber(x,16)) end)) end
local id=nil
for _,s in ipairs(c.steps) do
  if s.q then
    r:on_query(unhex(s.q),'192.168.8.100',40001)
    local d=up[#up][1];id=string.byte(d,1)*256+string.byte(d,2)
    for k in pairs(r.pending) do r.pending[k][5]=0 end
  elseif s.expire then r:expire(s.expire)
  else
    local a=unhex(s.a)
    a=string.char(math.floor(id/256),id%256)..string.sub(a,3)
    r:on_answer('tv',a,s.from,53)
  end
end
local out={sent={},nft=#nft,pending=0}
for _,x in ipairs(cl) do out.sent[#out.sent+1]={string.byte(x[1],1)*256+string.byte(x[1],2),string.byte(x[1],4)%16,x[3]} end
for _ in pairs(r.pending) do out.pending=out.pending+1 end
print(json.encode(out))
"""


def servfail(qname):
    from test_ov_sec97 import qn
    import struct
    return struct.pack('>HHHHHH', 0, 0x8182, 1, 0, 0, 0) + qn(qname) + struct.pack('>HH', 1, 1)


class LaneDns(unittest.TestCase):
    """C12 on both resolvers (the Lua one with stub sockets, like test_ov_sec97.ResolverLua)."""

    def run_py(self, servers, steps):
        import ov_lanedns
        from test_ov_sec97 import resolver
        r, nft = resolver()
        r.conf['lanes'][0]['servers'] = list(servers)
        nid = None
        for st in steps:
            if 'q' in st:
                r.on_query(bytes.fromhex(st['q']), ('192.168.8.100', 40001))
                nid = int.from_bytes(r.ups['tv'].sent[-1][0][:2], 'big')
                for v in r.pending.values():
                    v[3] = 0
            elif 'expire' in st:
                r.expire(st['expire'])
            else:
                a = bytes.fromhex(st['a'])
                r.on_answer('tv', nid.to_bytes(2, 'big') + a[2:], (st['from'], 53))
        self.assertTrue(ov_lanedns.PENDING_S < 5)
        return {'sent': [[int.from_bytes(d[:2], 'big'), d[3] & 15, addr[1]] for d, addr in r.listen.sent], 'nft': len(nft),
                'pending': len(r.pending)}

    def both(self, servers, steps):
        out = self.run_py(servers, steps)
        if LUA is not None:
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, 'drv.lua')
                with open(p, 'w', encoding='utf-8') as f:
                    f.write(LUA_LANEDNS)
                r = subprocess.run([LUA, p, str(LIBLUA), d], input=json.dumps({'servers': servers, 'steps': steps}), capture_output=True,
                                   text=True, timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr[-1500:])
                got = json.loads(r.stdout)
                got['sent'] = [] if got['sent'] == {} else got['sent']
                self.assertEqual(got, out)
        return out

    def steps(self, *answers):
        from test_ov_sec97 import query
        return [{'q': query(0x4001, 'www.example.com').hex()}] + list(answers)

    def good(self, frm):
        from test_ov_sec97 import answer, rr_a, PTR_Q
        return {'a': answer(0, 'www.example.com', [rr_a(PTR_Q, '198.51.100.9')]).hex(), 'from': frm}

    def bad(self, frm):
        return {'a': servfail('www.example.com').hex(), 'from': frm}

    def test_c12_servfail_then_good_answer(self):
        out = self.both(TWO, self.steps(self.bad(TWO[0]), self.good(TWO[1])))
        self.assertEqual(out, {'sent': [[0x4001, 0, 40001]], 'nft': 1, 'pending': 0})

    def test_c12_every_server_failed(self):
        out = self.both(TWO, self.steps(self.bad(TWO[0]), self.bad(TWO[0]), self.bad(TWO[1]), self.good(TWO[1])))
        self.assertEqual(out, {'sent': [[0x4001, 2, 40001]], 'nft': 0, 'pending': 0})  # one failure reply, after both servers

    def test_c12_deadline_sends_the_failure(self):
        out = self.both(TWO, self.steps(self.bad(TWO[0]), {'expire': 5}))
        self.assertEqual(out, {'sent': [[0x4001, 2, 40001]], 'nft': 0, 'pending': 0})
        out = self.both(TWO, self.steps({'expire': 5}))  # nobody answered: silent as before (the client asks again)
        self.assertEqual(out, {'sent': [], 'nft': 0, 'pending': 0})

    def test_c12_one_server_failure_is_the_answer(self):
        out = self.both(TWO[:1], self.steps(self.bad(TWO[0])))
        self.assertEqual(out, {'sent': [[0x4001, 2, 40001]], 'nft': 0, 'pending': 0})

    def test_c12_nxdomain_is_an_answer(self):
        import struct
        from test_ov_sec97 import qn
        nx = struct.pack('>HHHHHH', 0, 0x8183, 1, 0, 0, 0) + qn('www.example.com') + struct.pack('>HH', 1, 1)
        out = self.both(TWO, self.steps({'a': nx.hex(), 'from': TWO[0]}, self.good(TWO[1])))
        self.assertEqual(out['sent'], [[0x4001, 3, 40001]])


if __name__ == '__main__':
    unittest.main()
