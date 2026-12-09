"""a12-22 WireGuard endpoint seed (wg_seed.py; Lua twin: tests/lua/test_wg_seed.lua runs the same cases): disabled = no effect at
all, seed write/remove, expiry, verified-only refresh, Stop cleanup, a power cut at every step, the pure parsers, pair_own wiring."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0,os.environ.get('HOMENSAI_PY',os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','files','usr','lib','homensai-vpn')))
import pair_auto as p  # noqa: E402
import pair_own  # noqa: E402
import wg_seed as w  # noqa: E402

PUB='A'*43+'='
PUB2='B'*43+'='
HOST='vpn-endpoint.example'
IP='203.0.113.7'
WALL=1762900100
WG={'id':'wireguard:peer_2009','interface':'wgclient1'}
OV={'id':'openvpn:40354_2034','interface':'ovpnclient1'}


class Clock:
    def __init__(self):self.t=56.0
    def __call__(self):return self.t


class Backend:
    """The router as wg_seed sees it. The peer gets a handshake once the clock passes shake_at (after a kick when kick_shakes)."""
    def __init__(self,clock):
        self.clock=clock;self.calls=[];self.up=set();self.peer=None;self.shake_at=None
        self.answer=[IP];self.contract=True;self.wan=False;self.prof={'host':HOST,'port':51820,'pub':PUB}
        self.up_at=None  # netifd reports wgclient up once the clock passes up_at (the KEPT-STOP hotplug wait)
    def wg_profile(self,member):return dict(self.prof) if member['interface'].startswith('wgclient') else None
    def wg_peer(self,dev):
        if self.peer is None:return None
        peer=dict(self.peer)
        if self.shake_at is not None and self.clock.t>=self.shake_at:peer['handshake']=WALL-1
        return peer
    def wg_kick(self,dev,pub):self.calls.append(('kick',dev));return True
    def resolve(self,host,timeout):self.calls.append(('resolve',host));return self.answer
    def dns_reload(self):self.calls.append(('reload',));return True
    def seed_contract(self):return self.contract
    def tunnel_restart(self,member):self.calls.append(('restart',member['id']));return True
    def tunnel_up(self,member):return member['id'] in self.up or (self.up_at is not None and self.clock.t>=self.up_at)
    def tunnel_device(self,member):return member['interface']
    def carry_pair(self):return [WG,OV]
    def sleep(self,seconds):self.clock.t+=seconds
    def wan_up(self):return self.wan


class Base(unittest.TestCase):
    def setUp(self):
        self.dir=tempfile.mkdtemp(prefix='wgseed-')
        os.mkdir(os.path.join(self.dir,'hosts'))
        self.clock=Clock();self.logs=[]
        patches=[mock.patch.object(w,'WG_CACHE_PATH',os.path.join(self.dir,'etc','wg-endpoint.json')),
                 mock.patch.object(w,'WG_SEED_HOSTS',os.path.join(self.dir,'hosts','homensai-wg-seed')),
                 mock.patch.object(w,'WG_SEED_TMP',os.path.join(self.dir,'seed.tmp')),
                 mock.patch.object(w,'WG_SEED_STATE',os.path.join(self.dir,'state.json')),
                 mock.patch.object(w,'WG_SEED_CLAIMS',os.path.join(self.dir,'claims')),
                 mock.patch.object(w,'WG_SEED_ENABLED',True),
                 mock.patch.object(w,'GL_NUDGE_CLAIM',os.path.join(self.dir,'nudge.claim')),
                 mock.patch.object(w,'_wall',lambda:WALL),
                 mock.patch.object(p,'_uptime',self.clock),
                 mock.patch.object(p,'carry_log',self.logs.append)]
        import gl_nudge
        patches.append(mock.patch.object(gl_nudge,'switching',lambda:False))  # a12-41: no GL rotation unless a test says so
        for patch in patches:patch.start();self.addCleanup(patch.stop)
        self.addCleanup(shutil.rmtree,self.dir,True)
        self.b=Backend(self.clock)

    def put_cache(self,age=3600,uses=0,**over):
        entry={'interface':'wgclient1','host':HOST,'port':51820,'pub':PUB,'ip':IP,'verified_at':WALL-age,'uses':uses}
        entry.update(over)
        os.makedirs(os.path.dirname(w.WG_CACHE_PATH),exist_ok=True)
        with open(w.WG_CACHE_PATH,'w') as handle:json.dump({'v':1,'entries':{WG['id']:entry}},handle)

    def entry(self):
        return w._load().get(WG['id'])

    def hosts(self):
        try:
            with open(w.WG_SEED_HOSTS) as handle:return handle.read()
        except FileNotFoundError:return None

    def seeded(self):
        self.put_cache()
        self.assertEqual(w.seed_boot(self.b,[WG,OV]),'SEEDED')
        self.b.peer={'pub':PUB,'ip':IP,'port':51820,'handshake':0}
        self.b.calls.clear();self.clock.t=67.0;self.b.wan=True

    def snapshot(self):
        out={}
        for root,_,files in os.walk(self.dir):
            for name in files:
                with open(os.path.join(root,name),'rb') as handle:out[os.path.relpath(os.path.join(root,name),self.dir)]=handle.read()
        return out


class DisabledTests(Base):
    def test_disabled_flag_has_no_effect_at_all(self):
        """WG_SEED_ENABLED False (the owner's off switch; shipped default until a12-25): every entry point says OFF, the backend is
        never asked, no file changes."""
        self.put_cache(uses=1)
        with open(w.WG_SEED_HOSTS,'w') as handle:handle.write('%s %s\n'%(IP,HOST))
        before=self.snapshot()
        class Strict:
            def __getattr__(self,name):raise AssertionError('backend.%s asked while disabled'%name)
        with mock.patch.object(w,'WG_SEED_ENABLED',False):
            for clock in (56.0,67.0,120.0,700.0):
                self.clock.t=clock
                self.assertEqual(w.seed_boot(Strict(),[WG,OV]),'OFF')
                self.assertEqual(w.seed_wan_up(Strict()),'OFF')
                self.assertEqual(w.seed_tick(Strict()),'OFF')
                self.assertEqual(w.refresh(Strict()),'OFF')
                self.assertEqual(w.stop(Strict()),'OFF')
                self.assertEqual(pair_own.wg_side(Strict()),'OFF')
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.logs,[])

    def test_a1226_shipped_default_is_on(self):
        # a12-26 B (plug alpha12-23/-24, 84 boots: wgclient1 up ~64 s after wwan instead of ~2 s in 17 %, netifd
        # 'wgclient1: Try again: kyiv...:51820' at 58-66 s - the proto's endpoint resolution before the uplink DNS works): the server
        # address memory ships ON (changed consciously; was: shipped OFF since a12-22)
        import importlib
        fresh=importlib.reload(w)
        try:self.assertIs(fresh.WG_SEED_ENABLED,True)
        finally:importlib.reload(w)


class SeedBootTests(Base):
    def test_seed_writes_hosts_counts_use_and_reloads_once_per_boot(self):
        self.put_cache()
        self.assertEqual(w.seed_boot(self.b,[WG,OV]),'SEEDED')
        self.assertEqual(self.hosts(),'%s %s\n'%(IP,HOST))
        self.assertEqual(self.entry()['uses'],1)
        self.assertIn(('reload',),self.b.calls)
        self.assertTrue(any(line.startswith('WG-SEED-SEEDED: wireguard:peer_2009 %s -> %s (use 1) at 56 s'%(HOST,IP)) for line in self.logs))
        self.assertEqual(w.seed_boot(self.b,[WG,OV]),'ALREADY')
        self.assertEqual(self.entry()['uses'],1)

    def test_seed_refuses_expired_or_foreign_cache(self):
        for over in (dict(age=8*86400),dict(age=-60),dict(uses=3),dict(uses=-1),dict(uses=1.0),dict(pub=PUB2),dict(host='other.example'),
                     dict(port=51821),dict(ip='127.0.0.1'),dict(ip='203.0.113.07'),dict(ip='10.0.0'),dict(interface='wgclient2'),
                     dict(verified_at='x')):
            with self.subTest(over=over):
                over=dict(over)
                self.put_cache(age=over.pop('age',3600),uses=over.pop('uses',0),**over)
                self.assertEqual(w.seed_boot(self.b,[WG,OV]),'WG-SEED-NO-CACHE')
                self.assertIsNone(self.hosts())

    def test_seed_refuses_without_contract_with_wan_literal_or_bad_name(self):
        self.put_cache();self.b.contract=False
        self.assertEqual(w.seed_boot(self.b,[WG,OV]),'CONTRACT')
        self.b.contract=True
        for host in ('198.51.100.1','vpn.example\n1.2.3.4 evil.example','-bad.example','localhost','vpn example.com'):
            self.b.prof['host']=host
            self.assertEqual(w.seed_boot(self.b,[WG,OV]),'WG-SEED-NO-CACHE')
        self.assertIsNone(self.hosts())
        self.assertEqual(self.entry()['uses'],0)

    def test_seed_skips_a_tunnel_already_up_and_the_window(self):
        self.put_cache();self.b.up.add(WG['id'])
        self.assertEqual(w.seed_boot(self.b,[WG,OV]),'WG-SEED-NO-CACHE')
        self.b.up.clear();self.clock.t=601.0
        self.assertEqual(w.seed_boot(self.b,[WG,OV]),'WINDOW')
        self.assertIsNone(self.hosts())

    def test_ambiguous_host_is_never_seeded(self):
        wg2={'id':'wireguard:peer_7','interface':'wgclient2'}
        entries={WG['id']:{'interface':'wgclient1','host':HOST,'port':51820,'pub':PUB,'ip':IP,'verified_at':WALL-60,'uses':0},
                 wg2['id']:{'interface':'wgclient2','host':HOST,'port':51820,'pub':PUB,'ip':'203.0.113.9','verified_at':WALL-60,'uses':0}}
        os.makedirs(os.path.dirname(w.WG_CACHE_PATH),exist_ok=True)
        with open(w.WG_CACHE_PATH,'w') as handle:json.dump({'v':1,'entries':entries},handle)
        self.assertEqual(w.seed_boot(self.b,[WG,wg2]),'AMBIGUOUS')
        self.assertIsNone(self.hosts())

    def test_missing_backend_methods_do_nothing(self):
        self.put_cache()
        class Old:
            def carry_pair(self):return [WG]
        self.assertEqual(w.seed_boot(Old(),[WG]),'NONE')
        self.assertEqual(w.refresh(Old()),'NONE')
        self.assertEqual(self.entry()['uses'],0)


class WanUpTests(Base):
    def test_seed_goes_first_then_kick_and_handshake(self):
        self.seeded();self.b.shake_at=67.3;self.b.up.add(WG['id'])  # a12-30: the handshake counts with netifd's 'up'
        self.assertEqual(w.seed_wan_up(self.b),'HANDSHAKE')
        self.assertIsNone(self.hosts())  # a12-27: the seed goes WITH the handshake, not before it
        self.assertEqual(self.b.calls,[('kick','wgclient1'),('reload',)])
        self.assertNotIn(('restart',WG['id']),self.b.calls)
        self.assertEqual(w.seed_tick(self.b),'DONE')

    def test_wrong_ip_restarts_once_and_forgets(self):
        self.seeded();self.b.answer=['198.51.100.9']
        self.assertEqual(w.seed_wan_up(self.b),'WRONG')
        self.assertEqual(self.b.calls.count(('restart',WG['id'])),1)
        self.assertIsNone(self.entry())
        self.assertEqual(w.seed_wan_up(self.b),'DONE')
        self.clock.t=100.0
        self.assertEqual(w.seed_tick(self.b),'DONE')
        self.assertEqual(self.b.calls.count(('restart',WG['id'])),1)

    def test_no_handshake_falls_back_once_within_the_bound(self):
        self.seeded();self.b.answer=None
        self.assertEqual(w.seed_wan_up(self.b),'WG-SEED-NO-HANDSHAKE')
        self.assertEqual(self.b.calls.count(('restart',WG['id'])),1)
        self.assertTrue(67.0+w.WG_SEED_HOLD<=self.clock.t<67.0+w.WG_SEED_HOLD+0.5)
        self.assertIsNotNone(self.entry())  # not proven wrong: kept (its use count still bounds it)

    def test_stock_resolution_is_left_alone(self):
        self.seeded();self.b.peer['ip']='198.51.100.9'
        self.assertEqual(w.seed_wan_up(self.b),'STOCK')
        self.assertFalse(any(call[0]=='kick' for call in self.b.calls));self.assertLessEqual(self.b.calls.count(('restart',WG['id'])),1)  # a12-41: at most the one Stop re-kick

    def test_handshake_already_there_needs_no_kick(self):
        self.seeded();self.b.peer['handshake']=WALL-2;self.b.up.add(WG['id'])
        self.assertEqual(w.seed_wan_up(self.b),'HANDSHAKE')
        self.assertNotIn(('kick','wgclient1'),self.b.calls)

    def test_a1230_handshake_before_netifd_up_keeps_the_seed(self):
        # plug alpha12-28 P1 02:07: handshake at 78.6 s, netifd 'wgclient1 up' only at ~133 s because the seed went with the handshake
        # while the proto's own name loop had not consumed it. The seed stays until netifd says up.
        self.seeded();self.b.peer['handshake']=WALL-2
        self.assertEqual(w.seed_wan_up(self.b,False),'WAIT')
        self.assertEqual(self.hosts(),'%s %s\n'%(IP,HOST))
        self.assertFalse(any(call[0]=='restart' for call in self.b.calls))
        self.clock.t=75.0
        self.assertEqual(w.seed_tick(self.b),'WAIT')
        self.assertIsNotNone(self.hosts())
        self.b.up.add(WG['id'])
        self.assertEqual(w.seed_tick(self.b),'HANDSHAKE')
        self.assertIsNone(self.hosts())
        self.assertEqual(w.seed_tick(self.b),'DONE')

    def test_a1230_the_kicked_handshake_also_waits_for_netifd(self):
        self.seeded();self.b.shake_at=67.3
        self.assertEqual(w.seed_wan_up(self.b,False),'WAIT')
        self.assertEqual(self.b.calls.count(('kick','wgclient1')),1)
        self.assertIsNotNone(self.hosts())

    def test_a1230_the_wait_for_up_is_bounded(self):
        self.seeded();self.b.peer['handshake']=WALL-2
        self.assertEqual(w.seed_wan_up(self.b,False),'WAIT')
        self.clock.t=67.0+w.WG_SEED_UP_HOLD+1
        self.assertEqual(w.seed_tick(self.b),'HANDSHAKE')  # the old rule after the grace: the handshake decides
        self.assertIsNone(self.hosts())
        self.assertFalse(any(call[0]=='restart' for call in self.b.calls))

    def test_no_seed_no_action(self):
        self.assertEqual(w.seed_wan_up(self.b),'NONE')
        self.assertEqual(self.b.calls,[])


class TickTests(Base):
    def test_backstop_when_the_hotplug_is_missed(self):
        self.seeded()
        self.assertEqual(w.seed_tick(self.b),'WAIT')
        self.assertIsNotNone(self.hosts())  # a12-27: held until the handshake or the deadline
        self.assertIn(('kick','wgclient1'),self.b.calls)
        self.assertEqual(w.seed_tick(self.b),'WAIT')
        self.clock.t=67.0+w.WG_SEED_HOLD+1.5
        self.assertEqual(w.seed_tick(self.b),'WG-SEED-NO-HANDSHAKE')
        self.assertIsNone(self.hosts())
        self.assertEqual(self.b.calls.count(('restart',WG['id'])),1)
        self.clock.t+=4.0
        self.assertEqual(w.seed_tick(self.b),'DONE')
        self.assertEqual(self.b.calls.count(('restart',WG['id'])),1)

    def test_backstop_when_the_hotplug_process_died_after_its_claim(self):
        self.seeded()
        os.makedirs(os.path.join(w.WG_SEED_CLAIMS,'wan'))
        self.assertEqual(w.seed_tick(self.b),'CLAIMED')
        self.assertIsNotNone(self.hosts())
        self.clock.t=70.5
        self.assertEqual(w.seed_tick(self.b),'WAIT')
        self.clock.t=67.0+w.WG_SEED_HOLD+1.5
        self.assertEqual(w.seed_tick(self.b),'WG-SEED-NO-HANDSHAKE')
        self.assertIsNone(self.hosts())
        self.assertEqual(self.b.calls.count(('restart',WG['id'])),1)

    def test_window_end_without_wan_clears_the_seed(self):
        self.seeded();self.b.wan=False;self.clock.t=601.0
        self.assertEqual(w.seed_tick(self.b),'WINDOW')
        self.assertIsNone(self.hosts())
        self.assertEqual(w.seed_tick(self.b),'DONE')

    def test_leftover_seed_without_state_goes_after_the_window(self):
        with open(w.WG_SEED_HOSTS,'w') as handle:handle.write('%s %s\n'%(IP,HOST))
        self.assertEqual(w.seed_tick(self.b),'NONE')
        self.assertIsNotNone(self.hosts())
        self.clock.t=601.0
        self.assertEqual(w.seed_tick(self.b),'NONE')
        self.assertIsNone(self.hosts())


class A1227HoldTests(Base):
    """a12-27 finding 1: the seed must act on the REAL boot, where the WAN is already up when the early watcher / the service start
    run, and it is kept until the member has a handshake (or the bounded hold), never removed by the WAN ifup."""
    def late(self):
        self.put_cache();self.b.wan=True;self.clock.t=70.0
        self.assertEqual(w.seed_boot(self.b,[WG,OV]),'SEEDED')

    def test_seed_boot_acts_with_the_wan_already_up(self):
        self.late()
        self.assertEqual(self.hosts(),'%s %s\n'%(IP,HOST))
        self.assertEqual(self.entry()['uses'],1)
        self.assertEqual(w.seed_boot(self.b,[WG,OV]),'ALREADY')

    def test_late_seed_is_held_until_the_handshake_then_removed(self):
        self.late()
        self.b.peer={'pub':PUB,'ip':IP,'port':51820,'handshake':0}
        self.clock.t=75.0
        self.assertEqual(w.seed_tick(self.b),'WAIT')
        self.assertIsNotNone(self.hosts())
        self.assertEqual(self.b.calls.count(('kick','wgclient1')),1)
        self.clock.t=80.0
        self.assertEqual(w.seed_tick(self.b),'WAIT')
        self.assertEqual(self.b.calls.count(('kick','wgclient1')),1)
        self.b.peer['handshake']=WALL-1;self.b.up.add(WG['id'])
        self.assertEqual(w.seed_tick(self.b),'HANDSHAKE')
        self.assertIsNone(self.hosts())
        self.assertNotIn(('restart',WG['id']),self.b.calls)
        self.assertEqual(w.seed_tick(self.b),'DONE')

    def test_late_seed_goes_at_the_deadline_with_one_restart(self):
        self.late()
        self.b.peer={'pub':PUB,'ip':IP,'port':51820,'handshake':0};self.b.answer=['198.51.100.9']
        self.clock.t=70.0+w.WG_SEED_HOLD+1.5
        self.assertEqual(w.seed_tick(self.b),'WRONG')
        self.assertIsNone(self.hosts());self.assertIsNone(self.entry())
        self.assertEqual(self.b.calls.count(('restart',WG['id'])),1)

    def test_wan_ifup_hotplug_never_removes_the_seed_without_a_handshake(self):
        self.seeded()
        self.assertEqual(w.seed_wan_up(self.b,False),'WAIT')
        self.assertEqual(self.hosts(),'%s %s\n'%(IP,HOST))
        self.assertEqual(w.seed_wan_up(self.b,False),'CLAIMED')
        self.assertIsNotNone(self.hosts())

    def test_hotplug_before_the_seed_leaves_a_fresh_seed_alone(self):
        self.assertEqual(w.seed_wan_up(self.b),'NONE')
        self.put_cache();self.b.wan=True
        self.assertEqual(w.seed_boot(self.b,[WG,OV]),'SEEDED')
        self.assertIsNotNone(self.hosts())

    def test_a_peer_on_another_address_releases_the_seed(self):
        self.late();self.b.peer={'pub':PUB,'ip':'198.51.100.9','port':51820,'handshake':0}
        self.assertEqual(w.seed_tick(self.b),'STOCK')
        self.assertIsNone(self.hosts())


class A1227BoundTests(Base):
    def test_oversized_cache_is_no_cache(self):
        self.put_cache()
        with open(w.WG_CACHE_PATH) as handle:data=json.load(handle)
        data['pad']='x'*(2*1024*1024)
        with open(w.WG_CACHE_PATH,'w') as handle:json.dump(data,handle)
        self.assertEqual(w._load(),{})
        self.assertEqual(w.seed_boot(self.b,[WG,OV]),'WG-SEED-NO-CACHE')
        self.assertIsNone(self.hosts())

    def test_state_without_the_hosts_line_does_not_block_a_reseed(self):
        # finding 7: a kill between the state write and the hosts write
        self.put_cache()
        w._state_store({'seeded':{WG['id']:{'host':HOST,'port':51820,'pub':PUB,'ip':IP,'interface':'wgclient1'}},'seeded_at':56.0})
        self.assertIsNone(self.hosts())
        self.assertEqual(w.seed_boot(self.b,[WG,OV]),'SEEDED')
        self.assertIsNotNone(self.hosts())


class RefreshTests(Base):
    def live(self,shake=20):
        self.clock.t=120.0;self.b.up.add(WG['id']);self.b.wan=True
        self.b.peer={'pub':PUB,'ip':IP,'port':51820,'handshake':WALL-shake}

    def test_only_from_a_verified_resolution(self):
        self.live();self.b.answer=['198.51.100.9']
        self.assertEqual(w.refresh(self.b),'NONE')
        self.assertIsNone(self.entry())
        self.clock.t=181.0;self.b.answer=[IP,'203.0.113.8']
        self.assertEqual(w.refresh(self.b),'REFRESHED')
        self.assertEqual(self.entry(),{'interface':'wgclient1','host':HOST,'port':51820,'pub':PUB,'ip':IP,'verified_at':WALL,'uses':0})
        self.assertTrue(any(line.startswith('WG-SEED-CACHE: wireguard:peer_2009') for line in self.logs))
        self.assertEqual(w.refresh(self.b),'DONE')

    def test_refuses(self):
        for case,status in (('seed','SEED'),('stale','NONE'),('pub','NONE'),('port','NONE'),('early','EARLY'),('gate','GATE'),
                            ('noshake','NONE'),('down','NONE'),('nxdomain','NONE')):
            with self.subTest(case=case):
                self.tearDown_files()
                self.live();allowed=None
                if case=='seed':
                    with open(w.WG_SEED_HOSTS,'w') as handle:handle.write('%s %s\n'%(IP,HOST))
                if case=='stale':self.b.peer['handshake']=WALL-1000
                if case=='pub':self.b.peer['pub']=PUB2
                if case=='port':self.b.peer['port']=51821
                if case=='early':self.clock.t=60.0
                if case=='gate':allowed=lambda:False
                if case=='noshake':self.b.peer['handshake']=0
                if case=='down':self.b.up.clear()
                if case=='nxdomain':self.b.answer=[]
                self.assertEqual(w.refresh(self.b,allowed),status)
                self.assertIsNone(self.entry())

    def tearDown_files(self):
        for path in (w.WG_SEED_HOSTS,w.WG_SEED_STATE,w.WG_CACHE_PATH):
            try:os.remove(path)
            except FileNotFoundError:pass

    def test_tries_are_bounded_and_spaced_per_day(self):
        self.live();self.b.answer=None
        seen=[]
        for step in range(12):
            self.clock.t=120.0+step*30
            seen.append(w.refresh(self.b))
        self.assertEqual(seen.count('NONE'),w.WG_REFRESH_TRIES)
        self.assertEqual(self.b.calls.count(('resolve',HOST)),w.WG_REFRESH_TRIES)
        self.clock.t=86400.0+120;self.b.answer=[IP]
        self.assertEqual(w.refresh(self.b),'REFRESHED')

    def test_resets_the_use_count_and_rewrites_at_most_daily(self):
        self.put_cache(uses=2);self.live()
        self.assertEqual(w.refresh(self.b),'REFRESHED')
        self.assertEqual(self.entry()['uses'],0)
        self.clock.t=86400.0+120
        with mock.patch.object(w,'_wall',lambda:WALL+3600):
            self.b.peer['handshake']=WALL+3600-10
            self.assertEqual(w.refresh(self.b),'FRESH')
        self.assertEqual(self.entry()['verified_at'],WALL)
        self.clock.t=2*86400.0+120
        with mock.patch.object(w,'_wall',lambda:WALL+86400):
            self.b.peer['handshake']=WALL+86400-10
            self.assertEqual(w.refresh(self.b),'REFRESHED')
        self.assertEqual(self.entry()['verified_at'],WALL+86400)


class StopTests(Base):
    def test_stop_removes_seed_state_claims_and_cache_and_gives_the_peer_back(self):
        self.seeded();self.b.wan=False
        os.makedirs(os.path.join(w.WG_SEED_CLAIMS,'wan'))
        self.assertTrue(w.present())
        self.assertEqual(w.stop(self.b),'STOPPED')
        self.assertIsNone(self.hosts());self.assertIsNone(self.entry())
        self.assertFalse(os.path.exists(w.WG_SEED_STATE));self.assertFalse(os.path.exists(w.WG_SEED_CLAIMS))
        self.assertEqual(self.b.calls.count(('restart',WG['id'])),1)
        self.assertFalse(w.present())
        self.assertEqual(w.seed_wan_up(self.b),'NONE')

    def test_stop_after_a_handshake_restarts_nothing(self):
        self.seeded();self.b.peer['handshake']=WALL-3
        self.assertEqual(w.stop(self.b),'STOPPED')
        self.assertNotIn(('restart',WG['id']),self.b.calls)


class StopBootTests(Base):
    """a12-31 (owner 15.11.2026; plug P4: power cut under Stop, GL's watcher rotated the WireGuard members, up to 149 s): under Stop the
    seed hosts line (RAM) of the verified endpoint is KEPT through the boot window until the normal release (netifd up, at most
    WG_SEED_UP_HOLD s after the WAN), then removed. No kick, no restart, no cache write; everything else of ours goes as before."""
    def stopped(self):
        self.put_cache()
        self.assertEqual(w.seed_boot(self.b,[WG,OV],True),'SEEDED')
        self.b.peer={'pub':PUB,'ip':IP,'port':51820,'handshake':0}
        self.b.calls.clear();self.clock.t=67.0;self.b.wan=True

    def test_boot_under_stop_seeds_and_logs(self):
        self.stopped()
        self.assertEqual(self.hosts(),'%s %s\n'%(IP,HOST))
        self.assertTrue(any('WG-SEED-KEPT-STOP' in line for line in self.logs))
        self.assertEqual(self.entry()['uses'],1)

    def test_seed_is_kept_until_netifd_up_then_removed_without_kick_or_restart(self):
        self.stopped()
        self.assertEqual(w.seed_wan_up(self.b,False),'WAIT')
        self.clock.t=100.0
        self.assertEqual(w.seed_tick(self.b),'WAIT');self.assertIsNotNone(self.hosts())
        self.b.up.add(WG['id']);self.b.peer['handshake']=WALL-1
        self.assertEqual(w.seed_tick(self.b),'UP')
        self.assertIsNone(self.hosts())
        self.assertFalse(any(call[0]=='kick' for call in self.b.calls));self.assertLessEqual(self.b.calls.count(('restart',WG['id'])),1)  # a12-41: at most the one Stop re-kick

    def test_the_hold_is_bounded_after_the_wan(self):
        self.stopped()
        self.assertEqual(w.seed_wan_up(self.b,False),'WAIT')
        self.clock.t=67.0+w.WG_SEED_UP_HOLD+1
        self.assertEqual(w.seed_tick(self.b),'RELEASED')
        self.assertIsNone(self.hosts())
        self.assertFalse(any(call[0]=='kick' for call in self.b.calls));self.assertLessEqual(self.b.calls.count(('restart',WG['id'])),1)  # a12-41: at most the one Stop re-kick

    def test_owner_stop_after_the_hold_removes_everything_of_ours_but_the_cache(self):
        self.stopped();self.clock.t=200.0;self.b.up.add(WG['id'])
        w.seed_tick(self.b)
        self.assertTrue(w.present(True))
        self.assertEqual(w.stop(self.b,True),'STOPPED')
        self.assertIsNone(self.hosts());self.assertIsNotNone(self.entry())
        self.assertFalse(os.path.exists(w.WG_SEED_STATE));self.assertFalse(os.path.exists(w.WG_SEED_CLAIMS))
        self.assertFalse(w.present(True))

    def test_owner_stop_inside_the_boot_window_keeps_a_held_seed(self):
        self.seeded()
        self.assertEqual(w.stop(self.b,True),'HELD')
        self.assertEqual(self.hosts(),'%s %s\n'%(IP,HOST))
        self.assertEqual(w.stop(self.b,True),'HELD')
        self.assertEqual(sum('WG-SEED-KEPT-STOP' in line for line in self.logs),1)
        self.assertFalse(any(call[0]=='kick' for call in self.b.calls));self.assertLessEqual(self.b.calls.count(('restart',WG['id'])),1)  # a12-41: at most the one Stop re-kick
        self.b.up.add(WG['id']);self.clock.t=70.0
        self.assertEqual(w.seed_tick(self.b),'UP');self.assertIsNone(self.hosts())

    def test_owner_stop_after_the_window_removes_the_seed_as_before(self):
        self.seeded();self.clock.t=w.WG_SEED_WINDOW+5
        self.assertEqual(w.stop(self.b,True),'STOPPED')
        self.assertIsNone(self.hosts())

    def test_other_gates_still_remove_the_cache_and_the_seed(self):
        self.seeded()
        self.assertEqual(w.stop(self.b),'STOPPED')
        self.assertIsNone(self.hosts());self.assertIsNone(self.entry())

    def test_own_boot_start_under_stop_seeds_only_and_starts_nothing(self):
        self.put_cache();started=[]
        with mock.patch.object(pair_own,'own_gate',lambda b:('BOOT-CARRY-NOT-WANTED',None)):
            self.b.own_install=lambda dev:'5100'
            self.b.tunnel_start=lambda member:started.append(member['id']) or True
            self.assertEqual(pair_own.own_boot_start(self.b),'BOOT-CARRY-NOT-WANTED')
        self.assertEqual(self.hosts(),'%s %s\n'%(IP,HOST));self.assertEqual(started,[])

    def test_own_boot_start_under_other_closed_gates_seeds_nothing(self):
        self.put_cache()
        for reason in ('MODE','JOURNAL','BOOT-CARRY-PLATFORM'):
            with mock.patch.object(pair_own,'own_gate',lambda b,r=reason:(r,None)):
                self.b.own_install=lambda dev:'5100';self.b.tunnel_start=lambda member:True
                self.assertEqual(pair_own.own_boot_start(self.b),reason)
            self.assertIsNone(self.hosts())

    def test_own_boot_start_under_stop_without_cache_or_after_the_window_does_nothing(self):
        with mock.patch.object(pair_own,'own_gate',lambda b:('BOOT-CARRY-NOT-WANTED',None)):
            self.b.own_install=lambda dev:'5100';self.b.tunnel_start=lambda member:True
            self.assertEqual(pair_own.own_boot_start(self.b),'BOOT-CARRY-NOT-WANTED');self.assertIsNone(self.hosts())
            self.put_cache();self.clock.t=w.WG_SEED_WINDOW+5
            self.assertEqual(pair_own.own_boot_start(self.b),'BOOT-CARRY-NOT-WANTED');self.assertIsNone(self.hosts())


class A1241StopRekickTests(Base):
    """a12-41 restarted the seeded member through netifd once per boot under Stop (WG-SEED-STOP-REKICK). a12-43 (plug -41 P4 43497: that
    restart at 67.9 s cut the setup our early stock reload had started at 65 s; GL then rotated all 4 profiles, 207 s without internet):
    NEVER a restart under Stop; the old condition only leaves ONE log line per boot and member, the nudge claim is never taken. A KEPT-STOP
    seed is never written from GL_QUIET_FROM s or while GL's tunnel-switch runs, and a held seed goes at once when GL's rotation starts.
    Lua twin: tests/lua/test_wg_seed.lua (a1241/a1243 cases)."""
    def restarts(self):return self.b.calls.count(('restart',WG['id']))
    def lines(self):return [line for line in self.logs if line.startswith('WG-SEED-STOP-REKICK:')]

    def seed_stop(self,at=72.0,wan=True,peer='none'):
        self.put_cache();self.clock.t=at;self.b.wan=wan
        if peer!='none':self.b.peer=peer
        return w.seed_boot(self.b,[WG,OV],True)

    def test_a1243_old_condition_only_logs_once_and_keeps_the_seed(self):
        self.assertEqual(self.seed_stop(),'SEEDED')
        self.assertEqual(self.restarts(),0)
        self.assertEqual(self.hosts(),'%s %s\n'%(IP,HOST))
        self.assertEqual(self.lines(),['WG-SEED-STOP-REKICK: %s not up and no handshake with the seed in place at 72.0 s; no netifd restart '
                                       '(the early stock reload is the one boot action, GL finishes its own start)'%WG['id']])
        self.assertFalse(any(call[0] in ('kick','restart') for call in self.b.calls))
        for t in (73.0,74.0):
            self.clock.t=t;w.seed_tick(self.b);w.seed_wan_up(self.b,False)
        self.assertEqual((self.restarts(),len(self.lines())),(0,1))
        self.assertFalse(os.path.exists(w.GL_NUDGE_CLAIM),'a12-43: the nudge claim is never taken')

    def test_a1243_no_peer_or_no_handshake_is_never_restarted(self):
        for peer in (None,{'pub':PUB,'ip':IP,'port':51820,'handshake':0}):
            self.setUp()
            self.assertEqual(self.seed_stop(peer=peer),'SEEDED');self.assertEqual(self.restarts(),0);self.assertEqual(len(self.lines()),1)

    def test_a1243_wan_later_first_decision_pass_logs_no_restart(self):
        self.assertEqual(self.seed_stop(at=56.0,wan=False),'SEEDED')
        self.clock.t=70.0;self.b.wan=True
        self.assertEqual(w.seed_wan_up(self.b,False),'WAIT')
        self.clock.t=73.0;w.seed_tick(self.b)
        self.assertEqual((self.restarts(),len(self.lines())),(0,1))

    def test_nothing_when_up_shaken_late_or_without_wan(self):
        self.b.up.add(WG['id']);self.assertEqual(self.seed_stop(),'WG-SEED-NO-CACHE');self.assertEqual(self.lines(),[])
        self.setUp()
        self.assertEqual(self.seed_stop(peer={'pub':PUB,'ip':IP,'port':51820,'handshake':WALL-2}),'SEEDED');self.assertEqual(self.lines(),[])
        self.setUp()
        self.assertEqual(self.seed_stop(at=w.GL_QUIET_FROM),'LATE');self.assertIsNone(self.hosts())  # a12-43: GL's window
        self.setUp()
        self.clock.t=72.0;self.b.wan=True;w._state_store({'wan_up_at':10.0})
        self.assertEqual(w._stop_rekick(self.b,WG['id'],WG),'LATE','more than WG_SEED_UP_HOLD s after the WAN up of this boot')
        self.setUp()
        self.assertEqual(self.seed_stop(wan=False),'SEEDED');self.assertEqual(self.lines(),[])
        self.assertEqual(self.restarts(),0)

    def test_a1243_no_seed_while_gl_rotates_and_a_held_seed_goes_when_it_starts(self):
        """a12-43 (plug -41 43497: profile 2006 started at 86 s with the seed of 2007's server in place; 'use 2' at 138 s mid-rotation)."""
        import gl_nudge
        with mock.patch.object(gl_nudge,'switching',lambda:True):
            self.assertEqual(self.seed_stop(at=60.0),'SWITCHING')
        self.assertIsNone(self.hosts())
        self.setUp()
        self.assertEqual(self.seed_stop(at=60.0,wan=False),'SEEDED')
        self.clock.t=70.0;self.b.wan=True
        with mock.patch.object(gl_nudge,'switching',lambda:True):
            self.assertEqual(w.seed_wan_up(self.b,False),'SWITCHING')
        self.assertIsNone(self.hosts())
        self.assertIn('WG-SEED-KEPT-STOP: %s released (SWITCHING) at 70.0 s'%WG['id'],self.logs)
        self.assertEqual(self.restarts(),0)

    def test_not_under_auto_or_other_boots(self):
        self.put_cache();self.clock.t=72.0;self.b.wan=True
        self.assertEqual(w.seed_boot(self.b,[WG,OV]),'SEEDED')
        w.seed_tick(self.b)
        self.assertEqual(self.restarts(),0)
        self.assertEqual(self.lines(),[])


class A1233SeedResetTests(Base):
    """a12-33 (plug P4 a1231, router read 15.11 ~11:25: wg-endpoint.json uses=3, verified_at 10:22, not refreshed while Auto ran): a
    handshake of the peer on the SEEDED address with the seeded key resets the use count to 0 (HANDSHAKE in _decide, UP in _stop_pass);
    RELEASED never does. Under Stop every outcome but SEEDED leaves WG-SEED-KEPT-STOP-SKIP: <status> (<member> <reason>).
    Lua twin: tests/lua/test_wg_seed.lua 'a1233 ...'."""
    def boot(self,stop):
        """One boot of the plug series: RAM gone, the seed, the WAN, the peer on the cached address with its handshake, netifd up."""
        for path in (w.WG_SEED_HOSTS,w.WG_SEED_TMP,w.WG_SEED_STATE):
            try:os.remove(path)
            except FileNotFoundError:pass
        shutil.rmtree(w.WG_SEED_CLAIMS,True)
        self.clock.t=56.0;self.b.wan=False;self.b.peer=None;self.b.up=set();self.b.calls.clear();del self.logs[:]
        status=w.seed_boot(self.b,[WG,OV],stop)
        if status!='SEEDED':return status,None
        self.clock.t=67.0;self.b.wan=True
        self.b.peer={'pub':PUB,'ip':IP,'port':51820,'handshake':WALL-1};self.b.up.add(WG['id'])
        return status,w.seed_wan_up(self.b,False)

    def skip_lines(self):return [line for line in self.logs if line.startswith('WG-SEED-KEPT-STOP-SKIP:')]

    def test_p4_p1_p4_p1_p4_seeds_in_every_p4(self):
        self.put_cache()
        got=[]
        for stop in (True,False,True,False,True):
            status,decided=self.boot(stop)
            got.append((status,decided,self.entry()['uses']))
            self.assertTrue(any(line.endswith(', uses reset') for line in self.logs),self.logs)
        self.assertEqual(got,[('SEEDED','UP',0),('SEEDED','HANDSHAKE',0),('SEEDED','UP',0),('SEEDED','HANDSHAKE',0),('SEEDED','UP',0)])
        self.assertFalse(any(call[0]=='kick' for call in self.b.calls));self.assertLessEqual(self.b.calls.count(('restart',WG['id'])),1)  # a12-41: at most the one Stop re-kick

    def test_an_exhausted_entry_is_skipped_for_uses(self):
        """the a12-32 behaviour, kept for the record: three seeded boots without a proof exhaust the entry"""
        self.put_cache(uses=w.WG_CACHE_MAX_USES)
        self.assertEqual(self.boot(True),('WG-SEED-NO-CACHE',None))
        self.assertEqual(self.skip_lines(),['WG-SEED-KEPT-STOP-SKIP: WG-SEED-NO-CACHE (%s uses) at 56 s'%WG['id']])
        self.assertIsNone(self.hosts())

    def test_skip_reasons_under_stop(self):
        cases=[('missing',None),('expired',dict(age=w.WG_CACHE_MAX_AGE+10)),('profile',dict(host='other.example')),
               ('invalid',dict(ip='not-an-ip'))]
        for reason,over in cases:
            with self.subTest(reason=reason):
                try:os.remove(w.WG_CACHE_PATH)
                except FileNotFoundError:pass
                if over is not None:self.put_cache(**over)
                self.assertEqual(self.boot(True)[0],'WG-SEED-NO-CACHE')
                self.assertEqual(self.skip_lines(),['WG-SEED-KEPT-STOP-SKIP: WG-SEED-NO-CACHE (%s %s) at 56 s'%(WG['id'],reason)])

    def test_all_members_already_up_is_skip_up(self):
        self.put_cache();self.b.up.add(WG['id']);del self.logs[:]
        self.assertEqual(w.seed_boot(self.b,[WG,OV],True),'WG-SEED-NO-CACHE')
        self.assertEqual(self.skip_lines(),['WG-SEED-KEPT-STOP-SKIP: WG-SEED-NO-CACHE (%s UP) at 56 s'%WG['id']])
        self.assertEqual(self.entry()['uses'],0)

    def test_other_statuses_are_logged_under_stop_and_never_without_it(self):
        self.put_cache();self.clock.t=w.WG_SEED_WINDOW+1
        self.assertEqual(w.seed_boot(self.b,[WG,OV],True),'WINDOW')
        self.assertEqual(self.skip_lines(),['WG-SEED-KEPT-STOP-SKIP: WINDOW at %d s'%(w.WG_SEED_WINDOW+1)])
        del self.logs[:];self.clock.t=56.0;self.b.contract=False
        self.assertEqual(w.seed_boot(self.b,[WG,OV],True),'CONTRACT')
        self.assertEqual(self.skip_lines(),['WG-SEED-KEPT-STOP-SKIP: CONTRACT at 56 s'])
        del self.logs[:]
        self.assertEqual(w.seed_boot(self.b,[WG,OV]),'CONTRACT');self.assertEqual(self.skip_lines(),[])
        self.b.contract=True
        with mock.patch.object(w,'WG_SEED_ENABLED',False):
            self.assertEqual(w.seed_boot(self.b,[WG,OV],True),'OFF')
        self.assertEqual(self.skip_lines(),[],'switched off: silent')

    def test_released_without_netifd_up_never_resets(self):
        self.put_cache()
        self.assertEqual(w.seed_boot(self.b,[WG,OV],True),'SEEDED')
        self.b.peer={'pub':PUB,'ip':IP,'port':51820,'handshake':WALL-1};self.b.wan=True;self.clock.t=67.0
        self.assertEqual(w.seed_wan_up(self.b,False),'WAIT')
        self.clock.t=67.0+w.WG_SEED_UP_HOLD+1
        self.assertEqual(w.seed_tick(self.b),'RELEASED')
        self.assertEqual(self.entry()['uses'],1)
        self.assertFalse(any('uses reset' in line for line in self.logs))

    def test_up_without_the_proof_on_the_seeded_address_never_resets(self):
        for label,peer in (('no handshake',{'pub':PUB,'ip':IP,'port':51820,'handshake':0}),
                           ('another address',{'pub':PUB,'ip':'203.0.113.9','port':51820,'handshake':WALL-1}),
                           ('another key',{'pub':PUB2,'ip':IP,'port':51820,'handshake':WALL-1})):
            with self.subTest(label=label):
                self.put_cache()
                for path in (w.WG_SEED_HOSTS,w.WG_SEED_STATE):
                    try:os.remove(path)
                    except FileNotFoundError:pass
                shutil.rmtree(w.WG_SEED_CLAIMS,True);self.clock.t=56.0;self.b.wan=False;self.b.up=set();del self.logs[:]
                self.assertEqual(w.seed_boot(self.b,[WG,OV],True),'SEEDED')
                self.b.peer=peer;self.b.wan=True;self.b.up.add(WG['id']);self.clock.t=67.0
                self.assertEqual(w.seed_wan_up(self.b,False),'UP')
                self.assertEqual(self.entry()['uses'],1,label)

    def test_reset_touches_only_the_matching_entry(self):
        """a refresh that rewrote the entry to another address in between: the old seed's proof never resets the new row"""
        self.put_cache()
        self.assertEqual(w.seed_boot(self.b,[WG,OV],True),'SEEDED')
        self.put_cache(uses=2,ip='203.0.113.9')
        self.b.peer={'pub':PUB,'ip':IP,'port':51820,'handshake':WALL-1};self.b.wan=True;self.b.up.add(WG['id']);self.clock.t=67.0
        self.assertEqual(w.seed_wan_up(self.b,False),'UP')
        self.assertEqual((self.entry()['ip'],self.entry()['uses']),('203.0.113.9',2))


class A1236KeptStopHotplugTests(Base):
    """a12-36: the early seed (a12-34/-35) is gone, the KEPT-STOP seed (VPN-SET-102, own_boot_start under a Stop still pending at the cut)
    keeps its a12-34 release: the hotplug's own process waits for netifd's UP or the bounded hold, no kick, no restart. Lua twin:
    tests/lua/test_wg_seed.lua 'a1236 ...'."""
    def kept(self):
        self.put_cache();self.clock.t=51.0
        self.assertEqual(w.seed_boot(self.b,[WG,OV],True),'SEEDED')
        self.assertEqual(self.hosts(),'%s %s\n'%(IP,HOST));self.assertIs(w._state()['stop'],True)
        self.b.peer={'pub':PUB,'ip':IP,'port':51820,'handshake':0}
        self.b.calls.clear();del self.logs[:]

    def test_released_at_netifd_up_with_the_use_reset_and_nothing_kicked(self):
        self.kept();self.clock.t=70.0;self.b.wan=True
        self.assertEqual(w.seed_wan_up(self.b,False),'WAIT')
        self.b.up.add(WG['id']);self.b.peer['handshake']=WALL-1
        self.assertEqual(w.seed_tick(self.b),'UP')
        self.assertIsNone(self.hosts());self.assertEqual(self.entry()['uses'],0)
        self.assertTrue(any(line.startswith('WG-SEED-KEPT-STOP: wireguard:peer_2009 released (UP)') and line.endswith('uses reset')
                            for line in self.logs),self.logs)
        self.assertFalse(any(call[0]=='kick' for call in self.b.calls));self.assertLessEqual(self.b.calls.count(('restart',WG['id'])),1)  # a12-41: at most the one Stop re-kick

    def test_the_hotplug_process_itself_waits_for_netifd_up_past_the_short_hold(self):
        self.kept();self.clock.t=70.0;self.b.wan=True;self.b.up_at=70.0+w.WG_SEED_HOLD+10
        self.assertEqual(w.seed_wan_up(self.b,True),'UP')
        self.assertIsNone(self.hosts())
        self.assertLess(self.clock.t,70.0+w.WG_SEED_HOLD+12)
        self.assertFalse(any(call[0]=='kick' for call in self.b.calls));self.assertLessEqual(self.b.calls.count(('restart',WG['id'])),1)  # a12-41: at most the one Stop re-kick

    def test_the_hotplug_process_releases_at_the_bounded_hold_without_netifd_up(self):
        self.kept();self.clock.t=70.0;self.b.wan=True
        self.assertEqual(w.seed_wan_up(self.b,True),'RELEASED')
        self.assertIsNone(self.hosts());self.assertEqual(self.entry()['uses'],1)
        self.assertLessEqual(self.clock.t,70.0+w.WG_SEED_UP_HOLD+1)
        self.assertFalse(any(call[0]=='kick' for call in self.b.calls));self.assertLessEqual(self.b.calls.count(('restart',WG['id'])),1)  # a12-41: at most the one Stop re-kick

    def test_normal_seed_hotplug_still_decides_at_the_short_hold(self):
        self.seeded()
        self.assertEqual(w.seed_wan_up(self.b,True),'WG-SEED-NO-HANDSHAKE')
        self.assertLessEqual(self.clock.t,67.0+w.WG_SEED_HOLD+0.5)


class A1235AlreadyTests(Base):
    """a12-35 (plug a1233 nt10-plugp43201, the second P4, 19:43:37): WG-SEED-KEPT-STOP-SKIP: ALREADY (VPN-SET-101, 005-005-101) at 73 s
    although the owner's Start (19:25) and a working WireGuard lay between the two P4. The sequence Stop seed -> owner Start -> handshake
    on the seeded address -> Stop -> power cut, offline on the code: the use count IS reset and the second P4 seeds again (use 1);
    ALREADY is the second own_boot_start of the same boot (carry_watch at the first WAN ifup + auto.recover at the service start), not
    the use count. a12-35 makes both SKIP lines say what they saw: ALREADY names the seed of this boot (member, second, held / released
    / gone = the line vanished while not released) and the Stop seed no longer filters the up members out (reason UP).
    Lua twin: tests/lua/test_wg_seed.lua 'a1235 ...'."""
    def power_cut(self):
        for path in (w.WG_SEED_HOSTS,w.WG_SEED_TMP,w.WG_SEED_STATE):
            try:os.remove(path)
            except FileNotFoundError:pass
        shutil.rmtree(w.WG_SEED_CLAIMS,True)
        self.b.wan=False;self.b.peer=None;self.b.up=set();self.b.up_at=None;self.b.calls.clear();del self.logs[:]

    def boot_start(self,gate='BOOT-CARRY-NOT-WANTED'):
        with mock.patch.object(pair_own,'own_gate',lambda b:(gate,None)), \
             mock.patch.object(p,'carry_session_live',lambda:False),mock.patch.object(p,'carry_marker',lambda:None):
            self.b.own_install=lambda dev:'5100';self.b.tunnel_start=lambda member:True
            return pair_own.own_boot_start(self.b)

    def wg_side(self,gate):
        pair_own._wg_side_at[0]=None
        with mock.patch.object(pair_own,'own_gate',lambda b:(gate,None)):return pair_own.wg_side(self.b)

    def skip_lines(self):return [line for line in self.logs if line.startswith('WG-SEED-KEPT-STOP-SKIP:')]

    def p4_pending_stop(self):
        """One P4 whose Stop was still pending at the cut: Auto's auto='0' at the boot, the Stop seed at 51 s,
        the WAN at 69 s, the second own_boot_start at 73 s, netifd up with the handshake on the seeded address at 75 s."""
        self.power_cut()
        self.clock.t=51.0;self.assertEqual(self.boot_start(),'BOOT-CARRY-NOT-WANTED')
        self.assertEqual(self.entry()['uses'],1);self.assertEqual(self.hosts(),'%s %s\n'%(IP,HOST))
        self.b.peer={'pub':PUB,'ip':IP,'port':51820,'handshake':0}
        self.clock.t=69.0;self.b.wan=True;self.assertEqual(w.seed_wan_up(self.b,False),'WAIT')
        self.clock.t=73.0;self.assertEqual(self.boot_start(),'BOOT-CARRY-NOT-WANTED')
        self.assertEqual(self.entry()['uses'],1,'the second call of the same boot counts no second use')
        already=self.skip_lines()
        self.clock.t=75.0;self.b.peer['handshake']=WALL-1;self.b.up.add(WG['id'])
        self.assertEqual(w.seed_tick(self.b),'UP')
        self.assertEqual(self.entry()['uses'],0);self.assertIsNone(self.hosts())
        self.clock.t=80.0;self.assertEqual(self.wg_side('BOOT-CARRY-NOT-WANTED'),'STOPPED')
        self.assertIsNotNone(self.entry(),'the owner Stop keeps the verified cache')
        return already

    def test_p4_start_stop_p4_seeds_again_and_resets_the_uses(self):
        self.put_cache()
        self.p4_pending_stop()
        # the owner's Start: Auto runs, WireGuard works on the cached address; refresh keeps (or rewrites) the entry with uses 0
        self.clock.t=400.0;self.b.wan=True;self.b.up.add(WG['id']);self.b.peer={'pub':PUB,'ip':IP,'port':51820,'handshake':WALL-1}
        self.assertIn(self.wg_side(None),('FRESH','REFRESHED'))
        self.assertEqual(self.entry()['uses'],0)
        # the owner's Stop (no seed of this boot left): everything of ours goes but the cache
        self.clock.t=900.0;self.assertEqual(self.wg_side('BOOT-CARRY-NOT-WANTED'),'STOPPED');self.assertEqual(self.entry()['uses'],0)
        # the second P4: seeds again from the same entry (use 1), the second call is ALREADY again, the use is reset again
        self.p4_pending_stop()
        self.assertFalse(any('uses)' in line or 'missing)' in line for line in self.skip_lines()),self.logs)

    def test_a1236_p4_after_a_finished_stop_is_the_a1233_boot(self):
        """a12-36 (VPN-FLT-046, plug a1235 43284 on -35): the Stop finished before the cut, GL's autostart is back. Nothing of ours
        exists before our service (no early seed, no marker, no hosts line): netifd/GL bring wgclient1 up by themselves, the WAN
        ifup's check finds nothing, and the Stop seed of our service start finds the member up (one SKIP line, reason UP), no use."""
        self.put_cache();self.p4_pending_stop()
        self.power_cut()
        self.assertFalse(hasattr(w,'seed_early'));self.assertFalse(hasattr(w,'WG_SEED_DEFERRED'))
        self.clock.t=67.0;self.b.wan=True
        self.assertEqual(w.seed_wan_up(self.b,False),'NONE')  # the WAN ifup: no seed of this boot, nothing written
        self.assertIsNone(self.hosts());self.assertEqual(w._state(),{})
        self.b.peer={'pub':PUB,'ip':IP,'port':51820,'handshake':WALL-1};self.b.up.add(WG['id'])  # GL alone, as on -33
        self.clock.t=141.0;self.assertEqual(self.boot_start(),'BOOT-CARRY-NOT-WANTED')
        # a12-43: from GL_QUIET_FROM s no KEPT-STOP seed at all (GL's own start window): the skip line says LATE
        self.assertEqual(self.skip_lines(),['WG-SEED-KEPT-STOP-SKIP: LATE at 141 s'])
        self.assertIsNone(self.hosts());self.assertEqual(self.entry()['uses'],0)
        self.assertFalse(any('WG-SEED-EARLY' in line for line in self.logs),self.logs)
        self.assertFalse(any(call[0] in ('kick','restart') for call in self.b.calls),self.b.calls)

    def test_already_names_the_seed_of_this_boot(self):
        self.put_cache()
        self.assertEqual(self.p4_pending_stop(),['WG-SEED-KEPT-STOP-SKIP: ALREADY (%s seeded 51 s held) at 73 s'%WG['id']])

    def test_already_after_the_release_and_with_the_line_gone(self):
        self.put_cache();self.clock.t=51.0
        self.assertEqual(w.seed_boot(self.b,[WG,OV],True),'SEEDED')
        os.remove(w.WG_SEED_HOSTS)  # someone else removed our line before its release (a1233 43201: between ~80 and ~87 s)
        state=w._state();state['wan_up_at']=69.0;w._state_store(state)
        del self.logs[:];self.clock.t=73.0
        self.assertEqual(w.seed_boot(self.b,[WG,OV],True),'ALREADY')
        self.assertEqual(self.skip_lines(),['WG-SEED-KEPT-STOP-SKIP: ALREADY (%s seeded 51 s gone) at 73 s'%WG['id']])
        state=w._state();state['done']=True;w._state_store(state)
        del self.logs[:];self.clock.t=90.0
        self.assertEqual(w.seed_boot(self.b,[WG,OV],True),'ALREADY')
        self.assertEqual(self.skip_lines(),['WG-SEED-KEPT-STOP-SKIP: ALREADY (%s seeded 51 s released) at 90 s'%WG['id']])
        self.assertEqual(self.entry()['uses'],1)

    def test_stop_seed_names_an_up_member(self):
        """a1233 43201 136 s / 43214 73 s: 'WG-SEED-NO-CACHE' without a reason although the entry was good and wgclient1 was up"""
        self.put_cache();self.b.up.add(WG['id']);self.clock.t=73.0
        self.assertEqual(self.boot_start(),'BOOT-CARRY-NOT-WANTED')
        self.assertEqual(self.skip_lines(),['WG-SEED-KEPT-STOP-SKIP: WG-SEED-NO-CACHE (%s UP) at 73 s'%WG['id']])
        self.assertIsNone(self.hosts());self.assertEqual(self.entry()['uses'],0)

    def test_auto_boot_start_still_seeds_only_the_down_members(self):
        self.put_cache();self.clock.t=51.0
        self.assertEqual(self.boot_start(None),'STARTED')
        self.assertEqual(self.hosts(),'%s %s\n'%(IP,HOST));self.assertEqual(self.skip_lines(),[])


class A1236NoEarlySeedPackageTests(unittest.TestCase):
    """a12-36 (plug a1235 on -35, VPN-FLT-046): the early seed's boot script /etc/init.d/homensai-wgseed (START=18, VPN-SET-103) is not
    shipped, not enabled, not disabled by prerm; the postinst of an upgrade from -34/-35 disables and removes the old script, its rc.d
    links (S18homensai-wgseed) and an early seed still waiting in RAM. Twins: no seed_early, no netifd_auto, no wg-seed-early action."""
    ROUTER=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..')
    def hooks(self):
        sys.path.insert(0,self.ROUTER)
        try:
            import build_ipk
            import package_hooks
        finally:sys.path.remove(self.ROUTER)
        return build_ipk,package_hooks.scripts(build_ipk.VERSION)
    def read(self,*parts):
        with open(os.path.join(self.ROUTER,*parts),encoding='utf8') as handle:return handle.read()
    def test_the_boot_script_is_not_shipped_enabled_or_disabled(self):
        build_ipk,hooks=self.hooks()
        self.assertFalse(os.path.exists(os.path.join(self.ROUTER,'files','etc','init.d','homensai-wgseed')))
        self.assertNotIn('etc/init.d/homensai-wgseed',build_ipk.EXECUTABLE)
        self.assertNotIn('homensai-wgseed enable',hooks['postinst'])
        self.assertNotIn('homensai-wgseed',hooks['prerm'])
        self.assertNotIn('etc/init.d/homensai-wgseed',self.read('Makefile'))
        mk=self.read('package-hooks.mk')
        self.assertNotIn('homensai-wgseed enable',mk);self.assertIn('rm -f /etc/init.d/homensai-wgseed',mk)
    def test_the_twins_have_no_early_seed(self):
        import native_switch
        self.assertFalse(hasattr(native_switch.Linux,'netifd_auto'))
        for name in ('seed_early','autostart_on','WG_SEED_DEFERRED','_deferred_write','_undefer','_EARLY'):self.assertFalse(hasattr(w,name),name)
        lua=self.read('files','usr','lib','homensai-vpn','lua','wg_seed.lua')
        for word in ('M.seed_early','M.autostart_on','WG_SEED_DEFERRED','deferred_write','WG-SEED-EARLY:'):self.assertNotIn(word,lua)
        self.assertNotIn('wg-seed-early',self.read('files','usr','lib','homensai-vpn','lua','auto.lua'))
        self.assertNotIn('netifd_auto',self.read('files','usr','lib','homensai-vpn','lua','backend.lua'))
        self.assertNotIn('wg-seed-early',self.read('files','usr','lib','homensai-vpn','native_switch.py'))
        self.assertNotIn('homensai-wg-seed.wan',self.read('files','etc','hotplug.d','iface','15-homensai-wgseed'))
    def test_upgrade_from_35_leaves_no_s18_link_no_script_no_waiting_seed(self):
        import re
        import subprocess
        sh=shutil.which('sh')
        if sh is None or os.name=='nt':self.skipTest('needs a POSIX sh')
        _,hooks=self.hooks()
        post=hooks['postinst']
        self.assertIn('if [ -x /etc/init.d/homensai-wgseed ]',post,'postinst must clean the early seed of -34/-35')
        start=post.index('if [ -x /etc/init.d/homensai-wgseed ]');end=post.index('\n',post.index('if [ -e /tmp/homensai-wg-seed.wan ]'))
        block=post[start:end+1]
        self.assertLess(post.rindex('\n/etc/init.d/homensai-vpn enable\n'),start)
        for case in ('script','dangling','none','no-marker'):
            with self.subTest(case=case):
                root=tempfile.mkdtemp();self.addCleanup(shutil.rmtree,root,True)
                for d in ('etc/init.d','etc/rc.d','tmp'):os.makedirs(os.path.join(root,d))
                init=os.path.join(root,'etc/init.d/homensai-wgseed');log=os.path.join(root,'calls')
                s18=os.path.join(root,'etc/rc.d/S18homensai-wgseed');k=os.path.join(root,'etc/rc.d/K10homensai-wgseed')
                other=os.path.join(root,'etc/rc.d/S99homensai-vpn')
                open(os.path.join(root,'etc/init.d/homensai-vpn'),'w').close()
                os.symlink('../init.d/homensai-vpn',other)
                if case=='script':
                    # the -35 boot script as rc.common runs it: 'disable' removes its own link
                    with open(init,'w') as handle:
                        handle.write('#!/bin/sh\necho "$1" >> "%s"\n[ "$1" = disable ] && rm -f "%s"\nexit 0\n'%(log,s18))
                    os.chmod(init,0o755)
                if case!='none':os.symlink('../init.d/homensai-wgseed',s18);os.symlink('../init.d/homensai-wgseed',k)
                state=os.path.join(root,'tmp/homensai-wg-seed.json');marker=os.path.join(root,'tmp/homensai-wg-seed.wan')
                with open(state,'w') as handle:handle.write('{"seeded":{},"deferred":true,"early":true,"stop":true}')
                if case!='no-marker':open(marker,'w').close()
                text=re.sub(r'(?<![A-Za-z0-9_.])/(etc|tmp)/',lambda m:root+'/'+m.group(1)+'/',block)
                subprocess.run([sh,'-ec',text],check=True,timeout=10)
                for path in (init,s18,k,marker):self.assertFalse(os.path.lexists(path),path)
                self.assertTrue(os.path.lexists(other),'only the early seed is touched')
                self.assertEqual(os.path.exists(state),case=='no-marker','the RAM state goes only with the waiting marker')
                if case=='script':
                    with open(log) as handle:self.assertEqual(handle.read().split(),['disable'])


class PowerCutTests(Base):
    """A power cut at every step: RAM (seed, state, claims) is gone, the flash cache is the old or the new file, never torn; the next
    boot seeds from a valid entry or not at all and never acts on a leftover of the boot before."""
    def cut(self):
        for path in (w.WG_SEED_HOSTS,w.WG_SEED_TMP,w.WG_SEED_STATE):
            try:os.remove(path)
            except FileNotFoundError:pass
        shutil.rmtree(w.WG_SEED_CLAIMS,True)
        self.clock.t=56.0;self.b.wan=False;self.b.calls.clear();self.b.peer=None;self.b.shake_at=None

    def test_cut_after_the_use_count_before_the_seed(self):
        self.put_cache()
        real=w._state_store
        with mock.patch.object(w,'_state_store',lambda state:(_ for _ in ()).throw(SystemExit('cut'))):
            with self.assertRaises(SystemExit):
                w.seed_boot(self.b,[WG,OV])
        self.assertEqual(self.entry()['uses'],1)  # counted first: the cut costs a use, never an unbounded reuse
        self.assertIsNone(self.hosts())
        self.cut()
        with mock.patch.object(w,'_state_store',real):
            self.assertEqual(w.seed_boot(self.b,[WG,OV]),'SEEDED')
        self.assertEqual(self.entry()['uses'],2)

    def test_cut_while_seeded_and_before_the_wan_three_times_expires(self):
        self.put_cache()
        statuses=[]
        for _ in range(4):
            statuses.append(w.seed_boot(self.b,[WG,OV]))
            self.cut()
        self.assertEqual(statuses,['SEEDED','SEEDED','SEEDED','WG-SEED-NO-CACHE'])
        self.assertIsNone(self.hosts())

    def test_cut_during_the_cache_write_keeps_the_old_file(self):
        self.put_cache(uses=1)
        with open(w.WG_CACHE_PATH) as handle:old=handle.read()
        with mock.patch.object(w.os,'replace',side_effect=OSError('cut')):
            self.assertEqual(w.seed_boot(self.b,[WG,OV]),'WG-SEED-CACHE-WRITE')
        with open(w.WG_CACHE_PATH) as handle:self.assertEqual(handle.read(),old)
        self.assertIsNone(self.hosts())
        self.assertFalse(os.path.exists(w.WG_CACHE_PATH+'.tmp'))

    def test_torn_or_foreign_cache_is_no_cache(self):
        os.makedirs(os.path.dirname(w.WG_CACHE_PATH),exist_ok=True)
        for text in ('{"v":1,"entries":{"wireguard:peer_2009":{"ip":"203.0','','[]','{"v":2,"entries":{}}','{"v":1,"entries":[]}'):
            with open(w.WG_CACHE_PATH,'w') as handle:handle.write(text)
            self.assertEqual(w.seed_boot(self.b,[WG,OV]),'WG-SEED-NO-CACHE')
            self.assertIsNone(self.hosts())

    def test_cut_after_the_wan_claim_before_any_decision(self):
        self.seeded()
        os.makedirs(os.path.join(w.WG_SEED_CLAIMS,'wan'))  # the hotplug's process took the claim and the power went
        self.cut()
        self.assertEqual(w.seed_tick(self.b),'NONE')
        self.assertEqual(w.seed_boot(self.b,[WG,OV]),'SEEDED')  # this boot: a fresh claim set
        self.b.peer={'pub':PUB,'ip':IP,'port':51820,'handshake':0};self.clock.t=67.0;self.b.wan=True;self.b.shake_at=67.2;self.b.up.add(WG['id'])
        self.assertEqual(w.seed_wan_up(self.b),'HANDSHAKE')

    def test_cut_during_the_refresh_write_keeps_the_old_entry(self):
        self.put_cache(uses=2)
        self.clock.t=120.0;self.b.up.add(WG['id']);self.b.wan=True
        self.b.peer={'pub':PUB,'ip':IP,'port':51820,'handshake':WALL-20}
        with mock.patch.object(w.os,'fsync',side_effect=OSError('cut')):
            self.assertEqual(w.refresh(self.b),'WG-SEED-CACHE-WRITE')
        self.assertEqual(self.entry()['uses'],2)


class ParserTests(unittest.TestCase):
    def test_ipv4_and_names(self):
        self.assertEqual(w.ipv4('203.0.113.7'),'203.0.113.7')
        for bad in ('203.0.113.07','256.1.1.1','127.0.0.1','0.1.2.3','169.254.1.1','224.0.0.1','1.2.3','1.2.3.4 ',None,7):
            self.assertIsNone(w.ipv4(bad),bad)
        self.assertTrue(w.valid_host('vpn-1.example.com'))
        for bad in ('localhost','1.2.3.4','-a.example','a..example','VPN.example','a_b.example','x'*64+'.example'):
            self.assertFalse(w.valid_host(bad),bad)
        self.assertEqual(w.endpoint('VPN.Example.com:51820'),('vpn.example.com',51820))
        for bad in ('vpn.example.com','vpn.example.com:0','vpn.example.com:65536','1.2.3.4:51820','[2001:db8::1]:51820','a b:1'):
            self.assertIsNone(w.endpoint(bad),bad)

    def test_parse_peer(self):
        self.assertEqual(w.parse_peer(PUB+'\t203.0.113.7:51820\n',PUB+'\t0\n'),{'pub':PUB,'ip':IP,'port':51820,'handshake':0})
        self.assertEqual(w.parse_peer(PUB+'\t203.0.113.7:51820\n',PUB+'\t1762900000\n')['handshake'],1762900000)
        for endpoints,shakes in ((PUB+'\t(none)\n',PUB+'\t0\n'),(PUB+'\t[2001:db8::1]:51820\n',PUB+'\t0\n'),
                                 (PUB+'\t203.0.113.7:51820\n'+PUB2+'\t203.0.113.8:51820\n',PUB+'\t0\n'+PUB2+'\t0\n'),
                                 (PUB+'\t203.0.113.7:51820\n',PUB2+'\t0\n'),('',''),(PUB+'\t203.0.113.7:51820\n',PUB+'\t-1\n')):
            self.assertIsNone(w.parse_peer(endpoints,shakes))

    def test_parse_nslookup(self):
        ok='Server:\t\t127.0.0.1\nAddress:\t127.0.0.1:53\n\nNon-authoritative answer:\nName:\tvpn.example\nAddress: 203.0.113.7\n\nNon-authoritative answer:\nName:\tvpn.example\nAddress: 2001:db8::7\n'
        self.assertEqual(w.parse_nslookup(ok),['203.0.113.7'])
        self.assertEqual(w.parse_nslookup("Server:\t\t127.0.0.1\nAddress:\t127.0.0.1:53\n\n** server can't find vpn.example: NXDOMAIN\n"),[])
        self.assertIsNone(w.parse_nslookup(";; connection timed out; no servers could be reached\n"))
        self.assertIsNone(w.parse_nslookup("Server:\t\t127.0.0.1\nAddress:\t127.0.0.1:53\n"))

    def test_conf_ok(self):
        key='k'*43+'='
        good='[Interface]\nPrivateKey = %s\nListenPort = 51820\nFwMark = 0x1000\n\n[Peer]\nPublicKey = %s\nAllowedIPs = 0.0.0.0/0\nEndpoint = 203.0.113.7:51820\n'%(key,PUB)
        self.assertTrue(w.conf_ok(good,PUB))
        self.assertFalse(w.conf_ok(good,PUB2))
        self.assertFalse(w.conf_ok('',PUB))
        self.assertFalse(w.conf_ok(good+'\n[Peer]\nPublicKey = %s\nEndpoint = 1.2.3.4:1\n'%PUB2,PUB))
        self.assertFalse(w.conf_ok(good.replace('Endpoint = 203.0.113.7:51820\n',''),PUB))
        self.assertFalse(w.conf_ok(good.replace('PrivateKey = %s\n'%key,''),PUB))

    def test_contract_ok(self):
        conf='# auto-generated\nno-resolv\naddn-hosts=/tmp/hosts\n'
        self.assertTrue(w.contract_ok('search lan\nnameserver 127.0.0.1\nnameserver ::1\n',['x',conf]))
        self.assertFalse(w.contract_ok('nameserver 192.168.8.1\nnameserver 127.0.0.1\n',[conf]))
        self.assertFalse(w.contract_ok('nameserver 127.0.0.1\n',['addn-hosts=/tmp/hosts/dhcp.cfg01411c\n']))
        self.assertFalse(w.contract_ok(None,[conf]))


class WiringTests(Base):
    def test_own_boot_start_seeds_before_the_start(self):
        order=[]
        with mock.patch.object(pair_own,'own_gate',lambda b:(None,None)), \
             mock.patch.object(p,'carry_session_live',lambda:False), mock.patch.object(p,'carry_marker',lambda:None), \
             mock.patch.object(pair_own.wgs,'seed_boot',lambda b,down:order.append(('seed',[m['id'] for m in down])) or 'SEEDED'):
            self.b.own_install=lambda dev:'5100'
            self.b.tunnel_start=lambda member:order.append(('start',member['id'])) or True
            self.assertEqual(pair_own.own_boot_start(self.b),'STARTED')
        self.assertEqual(order,[('seed',[WG['id'],OV['id']]),('start',WG['id']),('start',OV['id'])])

    def test_a1226_own_boot_start_seeds_the_remembered_address_before_the_start(self):
        # a12-26 B: the real seed (the cached verified IP of the WireGuard member, one RAM hosts line) is in place before netifd's
        # proto resolves the endpoint name; the provider's UCI is never touched (no uci call exists on the seed path)
        self.put_cache();order=[]
        real_reload=self.b.dns_reload
        self.b.dns_reload=lambda:(order.append(('reload',self.hosts())),real_reload())[1]
        with mock.patch.object(pair_own,'own_gate',lambda b:(None,None)), \
             mock.patch.object(p,'carry_session_live',lambda:False), mock.patch.object(p,'carry_marker',lambda:None):
            self.b.own_install=lambda dev:'5100'
            self.b.tunnel_start=lambda member:order.append(('start',member['id'],self.hosts())) or True
            self.assertEqual(pair_own.own_boot_start(self.b),'STARTED')
        self.assertEqual(order[0],('reload','%s %s\n'%(IP,HOST)))
        self.assertEqual(order[1:],[('start',WG['id'],'%s %s\n'%(IP,HOST)),('start',OV['id'],'%s %s\n'%(IP,HOST))])
        self.assertEqual(self.entry()['uses'],1)

    def test_own_boot_start_real_seed_off_changes_nothing(self):
        self.put_cache()
        with mock.patch.object(w,'WG_SEED_ENABLED',False), mock.patch.object(pair_own,'own_gate',lambda b:(None,None)), \
             mock.patch.object(p,'carry_session_live',lambda:False), mock.patch.object(p,'carry_marker',lambda:None):
            self.b.own_install=lambda dev:'5100'
            self.b.tunnel_start=lambda member:True
            self.assertEqual(pair_own.own_boot_start(self.b),'STARTED')
        self.assertIsNone(self.hosts());self.assertEqual(self.entry()['uses'],0)

    def test_wg_side_refreshes_with_the_gate_open_and_stops_when_closed(self):
        calls=[]
        pair_own._wg_side_at[0]=None
        with mock.patch.object(pair_own.wgs,'seed_tick',lambda b:calls.append('tick') or 'NONE'), \
             mock.patch.object(pair_own.wgs,'refresh',lambda b:calls.append('refresh') or 'EARLY'), \
             mock.patch.object(pair_own.wgs,'stop',lambda b,owner=False:calls.append('stop-owner' if owner else 'stop') or 'STOPPED'), \
             mock.patch.object(pair_own.wgs,'present',lambda owner=False:True):
            with mock.patch.object(pair_own,'own_gate',lambda b:('JOURNAL',None)):
                self.clock.t=100.0;self.assertEqual(pair_own.wg_side(self.b),'EARLY')
                self.clock.t=102.0;self.assertEqual(pair_own.wg_side(self.b),'NONE')  # gate rate: WG_SIDE_EVERY
            with mock.patch.object(pair_own,'own_gate',lambda b:('BOOT-CARRY-NOT-WANTED',None)):
                self.clock.t=105.0;self.assertEqual(pair_own.wg_side(self.b),'STOPPED')
            with mock.patch.object(pair_own,'own_gate',mock.Mock(side_effect=OSError('policy'))):
                self.clock.t=111.0;self.assertEqual(pair_own.wg_side(self.b),'NONE')
        self.assertEqual(calls,['tick','refresh','tick','tick','stop-owner','tick'])
        pair_own._wg_side_at[0]=None

    def test_fast_carry_tick_runs_the_seed_side_first_and_never_fails_on_it(self):
        order=[]
        with mock.patch.object(p,'wg_side',mock.Mock(side_effect=RuntimeError('x'))), mock.patch.object(p,'carry_marker',lambda:{'done':True}):
            self.assertEqual(p.fast_carry_tick(self.b),'DONE')
        with mock.patch.object(p,'wg_side',lambda b:order.append('side')), mock.patch.object(p,'carry_marker',lambda:order.append('marker')):
            p.fast_carry_tick(self.b)
        self.assertEqual(order[:2],['side','marker'])


class SeedHotplugTests(unittest.TestCase):
    """15-homensai-wgseed: a WAN ifup starts ONE detached 'auto.lua wg-seed-wan' only while the seed line exists; nothing for wan6,
    tunnels, other events or without the line (the feature off). 'lua' is a stub that records its args."""
    SCRIPT=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','files','etc','hotplug.d','iface','15-homensai-wgseed')
    def run_event(self,iface,action='ifup',seed=True,deferred=False,expect=None):
        if expect is None:expect=seed and action=='ifup' and iface in ('wan','wwan','wan2')
        import subprocess
        import time
        sh=shutil.which('sh')
        if sh is None or os.name=='nt':self.skipTest('needs a POSIX sh')
        tmp=tempfile.mkdtemp();self.addCleanup(shutil.rmtree,tmp,True)
        auto=os.path.join(tmp,'auto.lua');open(auto,'w').close()
        hosts=os.path.join(tmp,'homensai-wg-seed')
        if seed:
            with open(hosts,'w') as handle:handle.write('%s %s\n'%(IP,HOST))
        marker=os.path.join(tmp,'homensai-wg-seed.wan')
        if deferred:open(marker,'w').close()
        bindir=os.path.join(tmp,'bin');os.mkdir(bindir)
        args=os.path.join(tmp,'lua.args')
        # the stub publishes its args ATOMICALLY (write a temp file, then mv): the file either does not exist or is complete
        with open(os.path.join(bindir,'lua'),'w') as handle:handle.write('#!/bin/sh\necho "$@" > "%s.part" && mv "%s.part" "%s"\n'%(args,args,args))
        os.chmod(os.path.join(bindir,'lua'),0o755)
        env=dict(os.environ,ACTION=action,INTERFACE=iface,HOMENSAI_WGSEED_HOSTS=hosts,HOMENSAI_WGSEED_AUTO=auto,HOMENSAI_WGSEED_DEFERRED=marker,
                 PATH=bindir+':'+os.environ.get('PATH',''))
        subprocess.run([sh,self.SCRIPT],env=env,check=True,timeout=10)
        # the detached child runs in the background. Expected start: wait for the complete file with a generous bound (no race: under
        # any load the file appears eventually). Expected NO start: a short grace only (a late start could only make this pass falsely,
        # never fail the positive cases).
        limit=time.monotonic()+(30 if expect else 1.0)
        while time.monotonic()<limit:
            if os.path.exists(args):
                with open(args) as handle:return handle.read()
            time.sleep(0.02)
        return None
    def test_wan_ifup_with_the_seed_starts_the_check(self):
        for iface in ('wan','wwan','wan2'):
            self.assertEqual(self.run_event(iface).split()[1:],['wg-seed-wan',iface])
    def test_nothing_without_the_seed_or_for_other_events(self):
        for case in (dict(iface='wwan',seed=False),dict(iface='wan6'),dict(iface='wgclient1'),dict(iface='lan'),dict(iface='wan2x'),
                     dict(iface='wwan',action='ifdown')):
            self.assertIsNone(self.run_event(**case),case)
    def test_a1236_a_left_over_early_marker_alone_starts_nothing(self):
        # a12-36: the early seed is gone; a RAM marker of -35 (upgrade in the same boot) is no trigger: only the seed line is (as on -33)
        self.assertIsNone(self.run_event('wwan',seed=False,deferred=True))
        self.assertEqual(self.run_event('wwan',seed=True,deferred=True).split()[1:],['wg-seed-wan','wwan'])
    def test_sorts_before_the_firewall(self):
        self.assertLess(os.path.basename(self.SCRIPT),'20-firewall')


if __name__=='__main__':
    unittest.main()
