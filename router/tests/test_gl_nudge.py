"""a12-40 GL KEYPAIR NUDGE (owner 16.11.2026, plug P4.1 = VPN-FLT-046 / 005-011-046): gl_nudge.parse / decide / watch / spawn and the
call from pair_auto.carry_watch under the owner's Stop. Observations are the plug a1237 rows (p4_clock_probe_a1237): slow 7811 (43376)
at 72 s = handshake, GL 'connecting', '_boot', netifd down, kmwan hotplug running; fast 7809 (43373) at 71 s = GL's wireguard
handler already running. Lua twin: tests/lua/test_gl_nudge.lua."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0,os.environ.get('HOMENSAI_PY',os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','files','usr','lib','homensai-vpn')))
import gl_nudge as g  # noqa: E402
import pair_auto  # noqa: E402

HS='kU4lEcFq5Yh3oK0tZBf6VmS1o0q1Hq9mR8Kx7wLcN2s=\t1794829812\n'
HS0='kU4lEcFq5Yh3oK0tZBf6VmS1o0q1Hq9mR8Kx7wLcN2s=\t0\n'
DOWN='{\n\t"up": false,\n\t"pending": true\n}'
UPST='{\n\t"up": true,\n\t"pending": false\n}'
PS_K='  1 root /sbin/procd\n 4121 root /bin/sh /sbin/hotplug-call kmwan\n 4122 root /bin/sh /sbin/hotplug-call kmwan\n'
PS_G='  1 root /sbin/procd\n 4130 root /bin/sh /sbin/hotplug-call wireguard\n'
PS_KG=PS_K+' 4131 root /bin/sh /sbin/hotplug-call wireguard\n'


class ParseDecide(unittest.TestCase):
    def test_slow_7811_nudges(self):
        obs=g.parse('connecting\n',True,HS,DOWN,PS_K)
        self.assertEqual(obs,{'state':'connecting','boot':True,'handshake':True,'up':False,'kmwan':True,'wg_hotplug':False,'switching':False})
        self.assertEqual(g.decide(obs),'NUDGE')

    def test_fast_7809_gl_handler_running_waits(self):
        self.assertEqual(g.decide(g.parse('connecting\n',True,HS,DOWN,PS_G)),'WAIT')
        self.assertEqual(g.decide(g.parse('connecting\n',True,HS,DOWN,PS_KG)),'WAIT')

    def test_up_is_up(self):
        self.assertEqual(g.decide(g.parse('connecting\n',True,HS,UPST,PS_K)),'UP')

    def test_each_missing_condition_waits(self):
        for args in (('connected\n',True,HS,DOWN,PS_K),        # GL already marked it
                     ('connecting\n',False,HS,DOWN,PS_K),      # no _boot: GL's handler already ran
                     ('connecting\n',True,HS0,DOWN,PS_K),      # no handshake yet
                     ('connecting\n',True,'',DOWN,PS_K),
                     ('connecting\n',True,HS,DOWN,'  1 root /sbin/procd\n'),   # queue not held by kmwan
                     (None,True,HS,DOWN,PS_K),                  # no state file
                     ('connecting\n',True,None,None,None)):
            self.assertEqual(g.decide(g.parse(*args)),'WAIT',args)

    def test_garbage_is_wait(self):
        self.assertEqual(g.decide(None),'WAIT')
        self.assertEqual(g.decide(g.parse('x'*5000,True,HS,DOWN,PS_K)),'WAIT')
        self.assertFalse(g.parse('connecting',True,'key\tabc\n',DOWN,PS_K)['handshake'])


class Spawn(unittest.TestCase):
    def test_runs_gl_handler_with_event_variables(self):
        with mock.patch.object(g.subprocess,'Popen') as popen:
            self.assertTrue(g.spawn('wgclient1'))
        argv=popen.call_args[0][0];env=popen.call_args[1]['env']
        self.assertEqual(argv,['/bin/sh','/etc/hotplug.d/wireguard/ifup.sh'])
        self.assertEqual((env['ACTION'],env['ifname']),('KEYPAIR-CREATED','wgclient1'))

    def test_rejects_other_names(self):
        with mock.patch.object(g.subprocess,'Popen') as popen:
            for bad in ('ovpnclient1','wgclient0','wgclient1;reboot','wan',None,'wgclient12345'):
                self.assertFalse(g.spawn(bad),bad)
        popen.assert_not_called()


class Backend:
    def __init__(self,pair=None):
        self.pair=pair or [{'id':'wireguard:peer_2006','interface':'wgclient1'},{'id':'openvpn:1','interface':'ovpnclient1'}]
    def carry_pair(self):return self.pair


class ClaimRelease(unittest.TestCase):
    def test_a1241_release_removes_the_claim_directory(self):
        tmp=tempfile.mkdtemp();self.addCleanup(shutil.rmtree,tmp,True)
        with mock.patch.object(g,'CLAIM',os.path.join(tmp,'c')):
            self.assertTrue(g.claim());self.assertFalse(g.claim());g.release();self.assertTrue(g.claim())


class Watch(unittest.TestCase):
    def setUp(self):
        self.clock=[66.0];self.logs=[];self.spawned=[];self.claims=[0];self.allowed=[True];self.released=[];self.switch=[False]
        self.seq=[]
        def observe(iface):
            return self.seq.pop(0) if len(self.seq)>1 else self.seq[0]
        def claim():
            self.claims[0]+=1;return self.claims[0]==1
        for name,value in (('observe',observe),('claim',claim),('spawn',lambda i:(self.spawned.append(i),True)[1]),
                           ('release',lambda:self.released.append(1)),('switching',lambda:self.switch[0])):
            p=mock.patch.object(g,name,value);p.start();self.addCleanup(p.stop)
        p=mock.patch.object(g.os.path,'isdir',lambda path:path==g.STATE_DIR);p.start();self.addCleanup(p.stop)
        tmp=tempfile.mkdtemp();self.addCleanup(shutil.rmtree,tmp,True)
        p=mock.patch.object(g,'ROTATION_SEEN',os.path.join(tmp,'rotation.seen'));p.start();self.addCleanup(p.stop)

    def sleep(self,seconds):self.clock[0]+=seconds

    def run_watch(self,backend=None):
        return g.watch(backend or Backend(),lambda:self.allowed[0],self.logs.append,lambda:self.clock[0],self.sleep)

    def test_slow_cycle_nudges_once_and_reports_up(self):
        wait=g.parse('connecting\n',True,HS0,DOWN,PS_K)
        slow=g.parse('connecting\n',True,HS,DOWN,PS_K)
        up=g.parse('connected\n',False,HS,UPST,PS_K)
        self.seq=[wait,wait,wait,slow,slow,up]
        self.assertEqual(self.run_watch(),'nudged-up')
        self.assertEqual(self.spawned,['wgclient1'])
        self.assertEqual(len(self.logs),2)
        self.assertTrue(self.logs[0].startswith('GL-KEYPAIR-NUDGE: wgclient1 handshake, GL state connecting'),self.logs[0])
        self.assertIn('started at 72 s (wireguard:peer_2006)',self.logs[0])
        self.assertEqual(self.logs[1],'GL-KEYPAIR-NUDGE: wgclient1 UP at 74 s (GL state connected)')

    def test_second_watch_in_the_boot_is_claimed(self):
        self.seq=[g.parse('connecting\n',True,HS,DOWN,PS_K)]
        self.claims[0]=1
        self.assertEqual(self.run_watch(),'claimed')
        self.assertEqual(self.spawned,[])

    def test_a1241_the_gate_is_read_again_right_before_the_spawn_and_after_it(self):
        """a12-41 (Nano round 9, E nudge-gate-before-spawn / nudge-gate-after-spawn): a Start during the probes of observe() spawns
        nothing; a Start during the observation after the spawn ends the loop. Lua twin: test_gl_nudge.lua 'a12-41 gate'."""
        slow=g.parse('connecting\n',True,HS,DOWN,PS_K)
        reads=[0]
        def gate(limit):
            def read():
                reads[0]+=1;return reads[0]<=limit
            return read
        self.seq=[slow]
        self.assertEqual(g.watch(Backend(),gate(1),self.logs.append,lambda:self.clock[0],self.sleep),'stop')
        self.assertEqual((self.spawned,self.claims[0],self.logs),([],0,[]),'no claim, no spawn')
        reads[0]=0
        self.assertEqual(g.watch(Backend(),gate(3),self.logs.append,lambda:self.clock[0],self.sleep),'stop')
        self.assertEqual(self.spawned,['wgclient1']);self.assertEqual(len(self.logs),1,'only the started line')

    def test_a1241_a_failed_spawn_gives_the_claim_back(self):
        """a12-41 (Nano round 9, E claim-before-spawn): SPAWN-FAILED releases the claim of the boot. Lua twin 'a12-41 spawn'."""
        self.seq=[g.parse('connecting\n',True,HS,DOWN,PS_K)]
        with mock.patch.object(g,'spawn',lambda i:False):
            self.assertEqual(self.run_watch(),'spawn-failed')
        self.assertEqual(self.released,[1]);self.assertEqual(self.logs,['GL-KEYPAIR-NUDGE: wgclient1 SPAWN-FAILED at 66 s'])

    def test_a1241_never_into_gl_rotation(self):
        """a12-41 (plug -40 8365/8366, 44-47 s: the nudge at 96-99 s inside GL's tunnel-switch rotation started at ~52 s): a running
        tunnel-switch.sh (ps) or its lock ends the watch for the boot with one SKIPPED line, also when it starts during the probes.
        Lua twin: test_gl_nudge.lua 'a12-41 never into GL rotation'."""
        rot=g.parse('connecting\n',True,HS,DOWN,PS_K+' 4200 root /bin/sh /usr/bin/tunnel-switch.sh 5841'+chr(10))
        self.assertTrue(rot['switching']);self.assertEqual(g.decide(rot),'SWITCHING')
        self.assertEqual(g.decide(g.parse('connecting\n',True,HS,DOWN,PS_K,True)),'SWITCHING','its lock alone')
        self.assertEqual(g.decide(g.parse('connected\n',False,HS,UPST,PS_K,True)),'SWITCHING','even up: GL rotates')
        self.seq=[g.parse('connecting\n',True,HS0,DOWN,PS_K),rot]
        self.assertEqual(self.run_watch(),'switching');self.assertEqual(self.spawned,[]);self.assertEqual(self.claims[0],0)
        self.assertEqual(self.logs,['GL-KEYPAIR-NUDGE: wgclient1 SKIPPED: GL tunnel-switch or its route-policy reload is running at 68 s; GL finishes it '
                                    'untouched, the devices have no VPN internet until it ends',
                                    'GL-KEYPAIR-NUDGE: wgclient1 GL tunnel-switch ended at 70 s (netifd not up, GL state connecting)'])
        # a12-45 (Nano round 12 finding 7): the claim ended with the rotation, so a REPEATED rotation of the boot is logged again
        self.assertFalse(os.path.exists(g.ROTATION_SEEN),'the claim covers one rotation')
        self.logs.clear();self.clock[0]=66.0;self.switch[0]=True
        self.seq=[g.parse('connecting\n',True,HS,DOWN,PS_K)]
        self.assertEqual(self.run_watch(),'window');self.assertEqual(self.spawned,[])
        self.assertEqual(len(self.logs),1);self.assertIn('SKIPPED: GL tunnel-switch or its route-policy reload is running at 66 s',self.logs[0])
        # a rotation another watcher observes (its claim stands) is not logged twice
        self.logs.clear();self.clock[0]=66.0
        self.assertTrue(os.path.exists(g.ROTATION_SEEN),"the repeated rotation still runs: its claim stands")
        self.assertEqual(self.run_watch(),'switching');self.assertEqual(self.logs,[])

    def test_a1243_no_nudge_from_the_gl_window(self):
        """a12-43 (plug -40/-41 P4: every action on wgclient1 inside GL's start window made GL's rotation worse): the nudge runs only
        before QUIET_FROM s of uptime; later one 'not nudged' line, nothing spawned, no claim. Lua twin 'a12-43 quiet'."""
        self.clock[0]=76.0
        self.seq=[g.parse('connecting\n',True,HS,DOWN,PS_K)]
        self.assertEqual(self.run_watch(),'quiet')
        self.assertEqual((self.spawned,self.claims[0]),([],0))
        self.assertEqual(self.logs,['GL-KEYPAIR-NUDGE: wgclient1 not nudged at 76 s: the GL start window runs from 75 s; GL finishes its '
                                    'start untouched'])

    def test_a1243_probes_into_the_window_spawn_nothing(self):
        slow=g.parse('connecting\n',True,HS,DOWN,PS_K)
        self.clock[0]=74.0
        def observe(iface):
            self.clock[0]+=2;return slow
        with mock.patch.object(g,'observe',observe):
            self.assertEqual(self.run_watch(),'quiet')
        self.assertEqual(self.spawned,[]);self.assertEqual(len(self.logs),1)

    def test_a1243_rotation_after_up_is_observed(self):
        """a12-43 (late P4 -40 8365: netifd up at ~70 s, GL state still connecting, tunnel-switch from ~87 s): an UP tunnel is
        still watched until ROTATION_WATCH; a rotation then gets its two lines, never an action. Lua twin 'a12-43 rotation after up'."""
        up=g.parse('connecting\n',True,HS,UPST,PS_K)
        rot=g.parse('connecting\n',True,HS,DOWN,PS_K,True)
        self.clock[0]=70.0
        self.seq=[up]*8+[rot]
        ends=[True,True,False]
        with mock.patch.object(g,'switching',lambda:ends.pop(0) if len(ends)>1 else ends[0]):
            self.assertEqual(self.run_watch(),'switching')
        self.assertEqual(self.spawned,[])
        self.assertEqual(len(self.logs),2);self.assertIn('SKIPPED: GL tunnel-switch or its route-policy reload is running at 86 s',self.logs[0])
        self.assertIn('ended at 92 s',self.logs[1])
        self.logs.clear();self.clock[0]=70.0;self.seq=[up]
        self.assertEqual(self.run_watch(),'up');self.assertGreaterEqual(self.clock[0],g.ROTATION_WATCH);self.assertEqual(self.logs,[])

    def test_a1241_switch_lock_reads_gl_locks(self):
        tmp=tempfile.mkdtemp();self.addCleanup(shutil.rmtree,tmp,True)
        with mock.patch.object(g,'SWITCH_DIR',tmp):
            self.assertFalse(g.switch_lock())
            open(os.path.join(tmp,'tunnel-switch-network-switch.lock'),'w').close();self.assertTrue(g.switch_lock())
        with mock.patch.object(g,'SWITCH_DIR',os.path.join(tmp,'missing')):self.assertFalse(g.switch_lock())

    def test_fast_cycle_never_nudges(self):
        self.seq=[g.parse('connecting\n',True,HS,DOWN,PS_G),g.parse('connected\n',False,HS,UPST,PS_G)]
        self.assertEqual(self.run_watch(),'up')
        self.assertEqual((self.spawned,self.logs),([],[]))

    def test_owner_start_ends_the_loop(self):
        self.seq=[g.parse('connecting\n',True,HS0,DOWN,PS_K)]
        self.allowed[0]=False
        self.assertEqual(self.run_watch(),'stop')
        self.assertEqual(self.spawned,[])

    def test_window(self):
        self.seq=[g.parse('connecting\n',True,HS0,DOWN,PS_K)]
        self.assertEqual(self.run_watch(),'window')
        self.assertGreater(self.clock[0],g.WINDOW)
        self.assertEqual(self.spawned,[])

    def test_frozen_clock_is_bounded(self):
        self.seq=[g.parse('connecting\n',True,HS0,DOWN,PS_K)]
        self.assertEqual(g.watch(Backend(),lambda:True,self.logs.append,lambda:70.0,lambda s:None),'window')

    def test_not_up_after_the_nudge(self):
        self.seq=[g.parse('connecting\n',True,HS,DOWN,PS_K)]
        self.assertEqual(self.run_watch(),'nudged-not-up')
        self.assertEqual(self.logs[-1],'GL-KEYPAIR-NUDGE: wgclient1 NOT-UP after 20 s (GL state connecting)')

    def test_no_wireguard_member(self):
        self.assertEqual(self.run_watch(Backend([{'id':'o1','interface':'ovpnclient1'},{'id':'o2','interface':'ovpnclient2'}])),'no-wg')

    def test_no_gl_state_dir(self):
        with mock.patch.object(g.os.path,'isdir',lambda path:False):
            self.assertEqual(self.run_watch(),'no-gl')
        self.assertGreater(self.clock[0],g.WINDOW)   # watched the whole window, not one look at entry
        self.assertEqual(self.spawned,[])

    def test_gl_state_dir_created_later_is_seen(self):
        # Nano round 9 E (nudge-statedir-once): GL's proto creates /tmp/wireguard after our watcher started (the target boots).
        made=[0]
        def isdir(path):
            made[0]+=1;return path==g.STATE_DIR and made[0]>3
        self.seq=[g.parse('connecting\n',True,HS,DOWN,PS_K),g.parse('connected\n',False,HS,UPST,PS_K)]
        with mock.patch.object(g.os.path,'isdir',isdir):
            self.assertEqual(self.run_watch(),'nudged-up')
        self.assertEqual(self.spawned,['wgclient1'])

    def test_results_are_not_codes(self):
        # The loop outcomes are not diagnostic codes (page coverage test): lower case, no CODE-LIKE string literal in the module.
        import re
        with open(g.__file__,encoding='utf8') as f:text=f.read()
        for word in ('no-wg','no-gl','spawn-failed','nudged-up','nudged-not-up'):self.assertIn("'%s'"%word,text)
        self.assertEqual(re.findall(r"'(NO-GL|NO-WG|SPAWN-FAILED|NUDGED-UP|NUDGED-NOT-UP)'",text),[])

    def test_never_raises(self):
        class Bad:
            def carry_pair(self):raise RuntimeError('x')
        self.assertEqual(self.run_watch(Bad()),'no-wg')
        self.assertEqual(g.watch(Backend(),lambda:1/0,self.logs.append,lambda:70.0,self.sleep),'error')


class CarryWatchUnderStop(unittest.TestCase):
    """pair_auto.carry_watch: the nudge runs only when the gate says BOOT-CARRY-NOT-WANTED (owner Stop / Auto off)."""
    def run_watch(self,status):
        calls=[]
        with mock.patch.object(pair_auto,'carry_lock',lambda:'tok'),mock.patch.object(pair_auto,'carry_unlock',lambda t:None),\
             mock.patch.object(pair_auto,'own_boot_start',lambda b:None),\
             mock.patch.object(pair_auto,'own_then_early',lambda b:status),\
             mock.patch.object(pair_auto,'stop_restore',lambda:calls.append('restore')),             mock.patch.object(pair_auto,'stop_nudge',lambda b,s=None:calls.append('nudge'),create=True):
            return pair_auto.carry_watch(object(),'wwan',sleep=lambda s:None),calls

    def test_stop_runs_the_nudge(self):
        # a12-43: the after-Stop restore (early stock reload) first, then the nudge watch
        self.assertEqual(self.run_watch('BOOT-CARRY-NOT-WANTED'),('BOOT-CARRY-NOT-WANTED',['restore','nudge']))

    def test_a1243_stop_restore_never_raises(self):
        import preparation_control
        with mock.patch.object(preparation_control,'autostart_after_stop',lambda:1/0):self.assertIsNone(pair_auto.stop_restore())
        with mock.patch.object(preparation_control,'autostart_after_stop',lambda:{'restored':['wgclient1']}):
            self.assertEqual(pair_auto.stop_restore(),{'restored':['wgclient1']})

    def test_other_ends_do_not(self):
        for status in ('HANDED','CARRY','MODE','BOOT-CARRY-PLATFORM','SESSION','WINDOW'):
            self.assertEqual(self.run_watch(status),(status,[]),status)

    def test_stop_nudge_reads_the_gate(self):
        import pair_own
        seen=[]
        def watch(backend,allowed,log,uptime,sleep):
            seen.append(allowed());return 'UP'
        with mock.patch.object(g,'watch',watch),mock.patch.object(pair_own,'own_gate',lambda b:('BOOT-CARRY-NOT-WANTED',None)):
            self.assertEqual(pair_auto.stop_nudge(object()),'UP')
        with mock.patch.object(g,'watch',watch),mock.patch.object(pair_own,'own_gate',lambda b:(None,None)):
            pair_auto.stop_nudge(object())
        self.assertEqual(seen,[True,False])


@unittest.skipUnless(shutil.which('sh'),'no sh')
class DoubleRunReplica(unittest.TestCase):
    """The guard of GL's /etc/hotplug.d/wireguard/ifup.sh (copy in private/gl-services-study, MT3000 4.11.0), verbatim: a second run
    after the first (the queued KEYPAIR-CREATED after the nudge) exits before netifd_update. The replica counts the updates."""
    GUARD=('if [ "${ACTION}" = "KEYPAIR-CREATED" -a -n "$(echo "${ifname}" | grep "^wgclient")" ]; then\n'
           '\t[ -f "$D/${ifname}"_state ] || exit 0\n'
           '\tstate="$(cat "$D/${ifname}"_state)"\n'
           '\t[ "$state" = "connecting" ] || exit 0\n'
           '\tif [ ! -f  "$D/${ifname}"_boot ]; then\n\t\texit 0\n\tfi\n'
           '\trm -f "$D/${ifname}"_boot\n'
           '\techo update >> "$D/updates"\n'
           '\techo "connected" >"$D/${ifname}"_state\n'
           'fi\n')

    def test_second_run_is_a_no_op(self):
        with tempfile.TemporaryDirectory() as d:
            script=os.path.join(d,'ifup.sh')
            with open(script,'w') as f:f.write(self.GUARD)
            with open(os.path.join(d,'wgclient1_state'),'w') as f:f.write('connecting\n')
            open(os.path.join(d,'wgclient1_boot'),'w').close()
            env=dict(os.environ,ACTION='KEYPAIR-CREATED',ifname='wgclient1',D=d)
            for _ in range(2):subprocess.run(['sh',script],env=env,check=True)
            with open(os.path.join(d,'updates')) as f:self.assertEqual(f.read().split(),['update'])
            with open(os.path.join(d,'wgclient1_state')) as f:self.assertEqual(f.read().strip(),'connected')
            self.assertFalse(os.path.exists(os.path.join(d,'wgclient1_boot')))


if __name__ == '__main__':
    unittest.main()
