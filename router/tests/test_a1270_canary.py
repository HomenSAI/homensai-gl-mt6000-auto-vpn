"""a12-70 A70-HANG A: the events-workqueue canary of net_freeze_reboot on a kernel without hung_task_panic (net_canary.py,
agent.net_canary_step). Lua twin: tests/lua/test_a1270_canary.lua (shared cases: tests/net_canary_cases.json)."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
import net_canary as nc
import net_freeze as nf
import agent

CASES=json.loads((Path(__file__).resolve().parent/'net_canary_cases.json').read_text(encoding='utf-8'))
UNSUPPORTED={'code':nf.UNSUPPORTED}


class Shared(unittest.TestCase):
    def test_constants_and_decisions(self):
        c=CASES['constants']
        self.assertEqual((nc.EVERY,nc.STUCK,nc.BOOT_GRACE,nc.LOOP_GUARD),(c['EVERY'],c['STUCK'],c['BOOT_GRACE'],c['LOOP_GUARD']))
        for case in CASES['cases']:
            d=nc.decide(case['in'])
            self.assertEqual(d['action'],case['action'],case['name'])
            if 'stuck' in case:self.assertEqual(d['stuck'],case['stuck'],case['name'])
            self.assertEqual(d['code'],case.get('code'),case['name'])
        for text,value in CASES['stamps']:self.assertEqual(nc.parse_stamp(text),value,text)
        for text,value in CASES['pids']:self.assertEqual(nc.parse_pid(text),value,text)

    def test_child_writes_its_pid_first(self):
        script=nc.child_script('/r/s','/r/d','/r/p')
        self.assertTrue(script.startswith("cut -d' ' -f4 /proc/self/stat > '/r/p'; "),script)
        self.assertLess(script.index('/r/p'),script.index('/r/s'))
        self.assertNotIn('/proc/self/stat',nc.child_script('/r/s','/r/d'))


class AgentStep(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name);(root/'run').mkdir();(root/'etc').mkdir()
        self.clock={'up':400.0,'wall':1795341860.0,'trigger':True}
        self.spawned=[];self.logs=[]
        agent.NET_CANARY.update(told=False,status=None,held=False,tx=None,kmsg=None,tx_held=False,board=None,nodev=False,rf={},km=None,km_held=False,ash_told=False)
        self.kmem={'ma_kb':100*1024,'su_kb':48*1024,'load':1.0}  # a12-71 KMEM: a normal hour
        self.episode={'text':None}  # a12-72: the RAM file of the episode, in memory here
        self.board={'text':'glinet,mt3000-snand\n'}  # a12-71 OPA-2b: the board the TX watch is made for
        self.probe={'carrier':False,'route':False,'clients':0,'tx':None,'ct':None,'kmsg':None}  # NETWD: WAN down = the TX watch is quiet
        for p in (patch.object(agent,'_txhang_probe',side_effect=lambda:dict(self.probe)),patch.object(agent,'_canary_board',side_effect=lambda:self.board['text']),patch.object(agent,'_kmem_probe',side_effect=lambda:dict(self.kmem)),
                  patch.object(agent,'_canary_boot',side_effect=lambda:self.clock.get('boot')),patch.object(agent,'_kmem_episode_read',side_effect=lambda:self.episode['text']),
                  patch.object(agent,'_kmem_episode_write',side_effect=lambda text:self.episode.update(text=text)),patch.object(agent,'RUNTIME',root/'run'),patch.object(agent,'PERSIST',root/'etc'),
                  patch.object(agent,'_canary_uptime',side_effect=lambda:self.clock['up']),
                  patch.object(agent.time,'time',side_effect=lambda:self.clock['wall']),
                  patch.object(agent,'_canary_spawn',side_effect=self.spawned.append),
                  patch.object(agent,'_canary_log',side_effect=self.logs.append),
                  patch.object(agent.os.path,'exists',side_effect=lambda p:p==nc.TRIGGER and self.clock['trigger'])):
            p.start();self.addCleanup(p.stop)
        self.root=root

    def has_record(self):  # not Path.exists(): setUp patches os.path.exists
        return nc.RECORD in [p.name for p in (self.root/'etc').iterdir()]

    def test_off_or_hung_task_armed_touches_nothing(self):
        self.assertIsNone(agent.net_canary_step({},UNSUPPORTED))
        s=agent.net_canary_step({'net_freeze_reboot':True},{'code':nf.ARMED})  # NETWD: only the TX-hang watch (WAN down here)
        self.assertEqual((s['action'],s['tx']['action']),('tx-only','down'))
        self.assertEqual(self.spawned,[]);self.assertEqual(list((self.root/'etc').iterdir()),[])

    def test_spawn_stuck_reboot_record_then_named_and_held(self):
        on={'net_freeze_reboot':True}
        s=agent.net_canary_step(on,UNSUPPORTED)
        self.assertEqual((s['armed'],s['code'],s['action']),(True,nc.ARMED,'spawn'));self.assertIn(nc.TRIGGER,self.spawned[0])
        (self.root/'run'/nc.START).write_text('400.00\n')
        self.clock['up']=460.0;self.assertEqual(agent.net_canary_step(on,UNSUPPORTED)['action'],'wait')
        self.clock['up']=491.0;self.assertEqual(agent.net_canary_step(on,UNSUPPORTED)['action'],'reboot')
        self.assertEqual(self.spawned[-1],nc.REBOOT_SCRIPT)
        record=json.loads((self.root/'etc'/nc.RECORD).read_text());self.assertEqual((record['stuck'],record['told']),(91,False))
        self.assertTrue(self.logs[-1].startswith(nc.REBOOT+': the events queue did not run for 91 s'))
        agent.NET_CANARY.update(told=False,status=None,held=False,tx=None,kmsg=None,tx_held=False,rf={},km=None,km_held=False);self.logs.clear()  # the next boot
        self.clock['wall']+=600;self.clock['up']=600.0
        self.assertEqual(agent.net_canary_step(on,UNSUPPORTED)['action'],'held')
        self.assertTrue(self.logs[0].startswith(nc.REBOOTED+': the router was rebooted by the network freeze canary: the events queue was stuck 91 s'))
        self.assertIs(json.loads((self.root/'etc'/nc.RECORD).read_text())['told'],True)
        agent.net_canary_step(on,UNSUPPORTED)
        self.assertEqual(len([l for l in self.logs if l.startswith(nc.HELD)]),1)
        self.assertEqual(self.spawned.count(nc.REBOOT_SCRIPT),1,'no second reboot')

    def test_killed_child_is_spawned_again_not_a_reboot(self):
        on={'net_freeze_reboot':True}
        agent.net_canary_step(on,UNSUPPORTED)
        self.assertIn("/proc/self/stat > '%s'"%(self.root/'run'/nc.PID),self.spawned[0])
        (self.root/'run'/nc.PID).write_text('4321'+chr(10));(self.root/'run'/nc.START).write_text('400.00'+chr(10))
        self.clock['up']=600.0
        with patch.object(agent,'_canary_alive',return_value=False) as alive:
            self.assertEqual(agent.net_canary_step(on,UNSUPPORTED)['action'],'spawn')
        alive.assert_called_with(4321)
        self.assertNotIn(nc.REBOOT_SCRIPT,self.spawned)
        with patch.object(agent,'_canary_alive',return_value=True):
            self.assertEqual(agent.net_canary_step(on,UNSUPPORTED)['action'],'reboot')

    def test_no_stat_refresh_is_unsupported_named_once(self):
        self.clock['trigger']=False
        s=agent.net_canary_step({'net_freeze_reboot':True},UNSUPPORTED)
        self.assertEqual((s['armed'],s['code'],s['action']),(False,nf.UNSUPPORTED,'unsupported'));self.assertEqual(self.spawned,[])
        agent.net_canary_step({'net_freeze_reboot':True},UNSUPPORTED)
        self.assertEqual(len([l for l in self.logs if 'canary unsupported' in l]),1)


class NetwdShared(unittest.TestCase):
    """a12-70 NETWD: the shared boot-loop guard (Codex M7), the TX-hang decision and its parsers (cases shared with the Lua twin)"""
    def test_constants(self):
        c=CASES['netwd']
        self.assertEqual((nc.FROZEN,nc.MAX_PER_HOUR,nc.HOUR,nc.REBOOT_WAIT,nc.TXHANG),(c['FROZEN'],c['MAX_PER_HOUR'],c['HOUR'],c['REBOOT_WAIT'],c['TXHANG']))
        self.assertEqual((nc.CONFIRM_S,nc.CONFIRM_MAX,nc.CONFIRM_WINDOW,nc.FROZEN_MAX,nc.ACTIVE_MIN,nc.ACTIVE_WINDOW,nc.RECORD_FAILED,nc.NOT_FOR_DEVICE),
                         tuple(c[k] for k in ('CONFIRM_S','CONFIRM_MAX','CONFIRM_WINDOW','FROZEN_MAX','ACTIVE_MIN','ACTIVE_WINDOW','RECORD_FAILED','NOT_FOR_DEVICE')))

    def test_guard(self):
        for case in CASES['guard']:self.assertIs(nc.guard_held(case['in']),case['held'],case['name'])

    def test_m7_canary_reboots_after_2h_uptime_with_the_clock_behind(self):
        s={'enabled':True,'supported':True,'uptime':7200,'started':7080,'history':[{'wall':1795340000,'uptime':500,'boot':'a'}],
           'wall':1700000000,'boot':'b'}
        self.assertEqual(nc.decide(s)['action'],'reboot')
        s['uptime']=600;s['started']=480
        self.assertEqual(nc.decide(s)['action'],'held')

    def test_tx_decisions(self):
        for case in CASES['tx']:
            d,mem=nc.decide_tx(case['in'],case['mem'])
            self.assertEqual((d['action'],d['reason'],d['code']),(case['action'],case['reason'],case['code']),case['name'])
            if 'since' in case:self.assertEqual(mem['since'],case['since'],case['name'])
            if 'pending' in case:self.assertIs(d['pending'],case['pending'],case['name'])
            if 'mv_n' in case:self.assertEqual(mem.get('mv_n'),case['mv_n'],case['name'])

    def test_kmem_cases(self):
        c=CASES['netwd']
        self.assertEqual((nc.KMEM,nc.KMEM_GAP,nc.KMEM_RING,nc.KMEM_SU_WINDOW,nc.KMEM_DEFAULTS),(c['KMEM'],c['KMEM_GAP'],c['KMEM_RING'],c['KMEM_SU_WINDOW'],c['KMEM_DEFAULTS']))
        self.assertEqual({k:list(v) for k,v in nc.KMEM_RANGES.items()},c['KMEM_RANGES'])
        for key in ('KMEM_LOOP_GUARD','KMEM_MAX_PER_HOUR','KMEM_HOLD_GROW_S','KMEM_HOLD_LOW_S','KMEM_HOLD_MID_S','KMEM_MARK_FLOOR','KMEM_MARK_MID','KMEM_SU_FLOOR_MB','KMEM_HOLD_SU_S','KMEM_EPISODE_STALE','KMEM_EPISODE_FILE','KMEM_ASH','KMEM_ASH_RECORD','OOM_SCORE_ADJ'):
            self.assertEqual(getattr(nc,key),c[key],key)
        for case in CASES['kmem']:
            d,mem=nc.decide_kmem(case['in'],case['mem'])
            self.assertEqual((d['action'],d['reason'],d['code']),(case['action'],case['reason'],case['code']),case['name'])
            if 'since' in case:self.assertEqual(d['since'],case['since'],case['name'])

    def test_kmem_replay_of_the_real_heartbeat(self):
        """the hangs of 22.11 15:50 and 20:37 (hb.log of the stand) fire, the normal hours never do"""
        for row in CASES['kmem_replay']:
            mem={};fire=None
            for i,(up,ma,load,su) in enumerate(row['series']):
                d,mem=nc.decide_kmem({'enabled':True,'uptime':up,'ma_kb':ma,'load':load,'su_kb':su,'held':False,'opts':{}},mem)
                if d['action']=='reboot' and fire is None:fire=i
            self.assertEqual(fire,row['fire_index'],row['name'])
            self.assertEqual('reboot' if fire is not None else 'none',row['expect'],row['name'])

    def test_kmem_episode_file(self):
        """a12-72: the episode of the watch survives a monitor respawn through one RAM line; a stale / foreign / damaged one is ignored"""
        for row in CASES['kmem_episode']:
            if 'mem' in row:self.assertEqual(nc.episode_encode(row['mem']),row['text'],row['name'])
            self.assertEqual(nc.episode_decode(row['text'],row['up']),row['decoded'],row['name'])

    def test_kmem_parse_and_options(self):
        for row in CASES['kmem_parse']:
            if 'meminfo' in row:self.assertEqual(nc.parse_meminfo(row['meminfo']),(row['ma'],row['su']))
            else:self.assertEqual(nc.parse_loadavg(row['loadavg']),row['load'])
        for row in CASES['kmem_options']:self.assertEqual(nc.kmem_opts(row['in']),row['out'],row['in'])

    def test_boards_and_settings(self):
        for text,want in CASES['boards']:self.assertIs(nc.tx_supported(text),want,repr(text))
        for kind,value,want in CASES['settings']:
            self.assertEqual((nc.confirm_s if kind=='confirm' else nc.frozen_s)(value),want,(kind,value))

    def test_parsers(self):
        for text,last,hit,top in CASES['kmsg']:self.assertEqual(nc.parse_tx_timeout(text,last),(hit,top),text)
        for text,want in CASES['routes']:self.assertIs(nc.has_default_route(text),want)
        for text,want in CASES['arp']:self.assertEqual(nc.lan_clients(text),want)

    def test_evidence_script_is_bounded_then_reboot_f_then_sysrq_b(self):
        sc=nc.txhang_script('/etc/hv/net-txhang-evidence')
        for part in ("head -c 65536 > '/etc/hv/net-txhang-evidence'/dmesg.txt","head -c 16384 /proc/meminfo","tc -s qdisc 2>&1 | head -c 32768",
                     "mv '/etc/hv/net-txhang-evidence' '/etc/hv/net-txhang-evidence.1'"):self.assertIn(part,sc)
        self.assertLess(sc.index('dmesg.txt'),sc.index('reboot -f'))
        self.assertTrue(sc.endswith('reboot -f & sleep 10; echo b > /proc/sysrq-trigger'),sc)


class NetwdAgentStep(AgentStep):
    """a12-70 NETWD: agent.net_canary_step with the TX-hang watch (probe mocked, reboot spawn recorded)"""
    def wan_up(self,**kw):
        self.probe={'carrier':True,'route':True,'clients':2,'tx':100,'ct':50,'kmsg':''};self.probe.update(kw)

    def reboots(self):return [sc for sc in self.spawned if 'reboot -f & sleep' in sc]

    def test_tx_timeout_kernel_line_needs_a_repeat_and_a_silent_eth0(self):
        on={'net_freeze_reboot':True};self.clock['up']=1000.0
        old='[  900.000000] mtk_soc_eth 15100000.ethernet eth0: transmit timed out\n'
        self.wan_up(kmsg=old)
        self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['tx']['action'],'watch')  # baseline: an old line never fires
        lines=old
        for up,stamp,action,pending in ((1010.0,905,'watch',True),(1020.0,915,'watch',True),(1030.0,925,'reboot',False)):
            lines+='[  %d.000000] mtk_soc_eth 15100000.ethernet eth0: transmit timed out\n'%stamp
            self.wan_up(kmsg=lines,tx=100+int(up)%7*0);self.clock['up']=up  # eth0 sends nothing: tx stays
            s=agent.net_canary_step(on,{'code':nf.ARMED});self.assertEqual((s['tx']['action'],s['tx']['pending']),(action,pending),up)
        self.assertEqual((s['action'],s['code'],s['tx']['reason']),('reboot',nc.TXHANG,'kmsg'))
        self.assertEqual(len(self.reboots()),1);self.assertIn(str(self.root/'etc'/nc.TXHANG_DIR),self.reboots()[0])
        rec=json.loads((self.root/'etc'/nc.RECORD).read_text())
        self.assertEqual((rec['kind'],rec['reason'],rec['iface'],rec['told'],len(rec['history'])),('txhang','kmsg','eth0',False,1))
        self.assertTrue(any(l.startswith(nc.TXHANG+': the kernel logged "eth0: transmit timed out"') for l in self.logs),self.logs)

    def test_one_line_then_the_queue_lives_never_reboots(self):
        on={'net_freeze_reboot':True};self.clock['up']=1000.0
        line='[  905.000000] x eth0: transmit timed out\n'
        self.wan_up(kmsg='[  900.000000] x eth0: transmit timed out\n');agent.net_canary_step(on,{'code':nf.ARMED})
        for up,tx in ((1010.0,100),(1020.0,140),(1030.0,190),(1100.0,300)):  # one new line at 1010, then eth0 sends again
            self.wan_up(kmsg='[  900.000000] x eth0: transmit timed out\n'+line,tx=tx);self.clock['up']=up
            self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['tx']['action'],'watch',up)
        self.assertEqual(self.reboots(),[]);self.assertFalse(self.has_record())

    def test_option_confirm_zero_reboots_on_the_first_new_line(self):
        on={'net_freeze_reboot':True,'net_freeze_confirm_s':0};self.clock['up']=1000.0
        self.wan_up(kmsg='[  900.000000] x eth0: transmit timed out\n');agent.net_canary_step(on,{'code':nf.ARMED})
        self.wan_up(kmsg='[  900.000000] x eth0: transmit timed out\n[  905.000000] x eth0: transmit timed out\n');self.clock['up']=1010.0
        self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['tx']['action'],'reboot')

    def drive_frozen(self,on,start=1000.0):
        """a live path (eth0 TX moves 4 passes), then frozen counters: -> uptime of the pass at which FROZEN s have passed"""
        up=start
        for i in range(4):
            self.wan_up(tx=100+i);self.clock['up']=up;agent.net_canary_step(on,{'code':nf.ARMED});up+=10
        self.wan_up(tx=103)
        return up-10

    def test_frozen_tx_and_conntrack_for_60s_after_a_live_path_fires(self):
        on={'net_freeze_reboot':True};last=self.drive_frozen(on)  # the counters last moved at 1030
        for up,action in ((last+10,'watch'),(last+30,'watch'),(last+59,'watch'),(last+60,'reboot')):
            self.clock['up']=up
            self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['tx']['action'],action,up)
        self.assertEqual(len(self.reboots()),1)
        self.assertTrue(any(l.startswith(nc.TXHANG+': eth0 TX packets and the conntrack count did not change for 60 s') for l in self.logs))

    def test_idle_router_whose_counters_never_moved_is_not_frozen(self):
        on={'net_freeze_reboot':True};self.wan_up()
        for up in (1000.0,1100.0,1200.0,1400.0,2000.0):
            self.clock['up']=up;self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['tx']['action'],'watch',up)
        self.assertEqual(self.reboots(),[])

    def test_option_frozen_seconds(self):
        on={'net_freeze_reboot':True,'net_freeze_frozen_s':30};last=self.drive_frozen(on)
        self.clock['up']=last+29;self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['tx']['action'],'watch')
        self.clock['up']=last+30;self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['tx']['action'],'reboot')

    def test_mt6000_board_is_not_for_this_device(self):
        on={'net_freeze_reboot':True};self.board['text']='glinet,gl-mt6000\n'
        self.wan_up(kmsg='[  905.000000] x eth0: transmit timed out\n',tx=1);self.clock['up']=1000.0
        for up in (1000.0,1010.0,1020.0,1030.0):
            self.clock['up']=up
            s=agent.net_canary_step(on,{'code':nf.ARMED})
            self.assertEqual((s['tx']['action'],s['tx']['code']),('unsupported',nc.NOT_FOR_DEVICE))
        self.assertEqual(self.reboots(),[]);self.assertFalse(self.has_record())
        self.assertEqual(len([l for l in self.logs if l.startswith(nc.NOT_FOR_DEVICE)]),1,'named once')

    def test_unreadable_board_is_not_cached_and_reads_again(self):
        on={'net_freeze_reboot':True};self.board['text']=None;self.wan_up()
        self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['tx']['action'],'unsupported')
        self.board['text']='glinet,mt3000-snand\n'
        self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['tx']['action'],'watch')

    def test_op_m1_no_record_no_reboot_then_named_once_and_retried(self):
        on={'net_freeze_reboot':True};last=self.drive_frozen(on)
        self.clock['up']=last+60
        with patch.object(agent,'atomic_json',side_effect=OSError('No space left on device')):
            for k in range(3):
                self.clock['up']=last+60+k*10
                s=agent.net_canary_step(on,{'code':nf.ARMED})
                self.assertEqual((s['tx']['action'],s['tx']['code']),('record-failed',nc.RECORD_FAILED),k)
        self.assertEqual(self.reboots(),[],'no reboot without the record')
        self.assertEqual(len([l for l in self.logs if l.startswith(nc.RECORD_FAILED)]),1,'named once')
        self.assertFalse(self.has_record())
        self.clock['up']=last+90  # the flash works again: the reboot goes and the record is there
        self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['tx']['action'],'reboot')
        self.assertEqual(len(self.reboots()),1);self.assertTrue(self.has_record())

    def test_op_m1_a_record_that_does_not_read_back_is_no_record(self):
        on={'net_freeze_reboot':True};last=self.drive_frozen(on);self.clock['up']=last+60
        with patch.object(agent,'read_json',return_value=None):
            self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['tx']['action'],'record-failed')
        self.assertEqual(self.reboots(),[])

    def test_op_m1_the_canary_path_does_not_reboot_without_the_record_either(self):
        on={'net_freeze_reboot':True}
        agent.net_canary_step(on,UNSUPPORTED);(self.root/'run'/nc.START).write_text('400.00\n');self.clock['up']=491.0
        with patch.object(agent,'atomic_json',side_effect=OSError('read-only file system')):
            s=agent.net_canary_step(on,UNSUPPORTED)
        self.assertEqual((s['action'],s['code']),('record-failed',nc.RECORD_FAILED))
        self.assertNotIn(nc.REBOOT_SCRIPT,self.spawned)
        self.assertEqual(agent.net_canary_step(on,UNSUPPORTED)['action'],'reboot');self.assertEqual(self.spawned[-1],nc.REBOOT_SCRIPT)

    def test_wan_down_never_fires(self):
        on={'net_freeze_reboot':True}
        for up,probe in ((1000.0,{'carrier':False}),(1030.0,{'carrier':False}),(1060.0,{'route':False}),(1100.0,{'route':False})):
            self.wan_up(kmsg='[ %d.000000] x eth0: transmit timed out\n'%up,**probe);self.clock['up']=up
            self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['tx']['action'],'down')
        self.assertEqual(self.reboots(),[]);self.assertFalse(self.has_record())

    def test_boot_loop_guard_holds(self):
        on={'net_freeze_reboot':True};self.clock.update(up=1000.0,boot='b1')
        last=self.drive_frozen(on);self.clock['up']=last+60
        self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['action'],'reboot')
        agent.NET_CANARY.update(told=False,status=None,tx=None,kmsg=None,tx_held=False,rf={},km=None,km_held=False)  # the next boot, clock behind (no RTC)
        self.clock.update(up=400.0,boot='b2',wall=self.clock['wall']-86400);self.logs.clear()
        last=self.drive_frozen(on,400.0);self.clock['up']=last+60
        self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['tx']['action'],'held')
        agent.net_canary_step(on,{'code':nf.ARMED})
        self.assertTrue(self.logs[0].startswith(nc.TXHANG+': the router was rebooted by the network freeze watch'),self.logs)
        self.assertEqual(len([l for l in self.logs if l.startswith(nc.HELD)]),1);self.assertEqual(len(self.reboots()),1)
        self.clock['up']=1900.0;last=self.drive_frozen(on,1900.0)  # M7: uptime alone proves 30 min since the last reboot, whatever the clock says
        self.clock['up']=last+10;self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['tx']['action'],'watch')
        self.clock['up']=last+60
        self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['action'],'reboot')
        rec=json.loads((self.root/'etc'/nc.RECORD).read_text());self.assertEqual([e['boot'] for e in rec['history']],['b1','b2'])

    def test_option_off_reads_nothing(self):
        with patch.object(agent,'_txhang_probe') as probe:
            self.assertIsNone(agent.net_canary_step({},{'code':nf.ARMED}))
        probe.assert_not_called()


class KmemAgentStep(AgentStep):
    """a12-71 KMEM: agent.net_canary_step with the kernel memory pressure watch (probe mocked, reboot spawn recorded)"""
    def pressure(self,**kw):
        self.kmem={'ma_kb':27*1024,'su_kb':50*1024,'load':14.0};self.kmem.update(kw)

    def kmem_reboots(self):return [sc for sc in self.spawned if net_kmem_dir in sc]

    def test_pressure_for_60s_reboots_with_the_record_and_one_line(self):
        on={'net_freeze_reboot':True};self.pressure()
        for up,action in ((1000.0,'watch'),(1030.0,'watch'),(1059.0,'watch'),(1060.0,'reboot')):
            self.clock['up']=up;s=agent.net_canary_step(on,{'code':nf.ARMED})
            self.assertEqual(s['kmem']['action'],action,up)
        self.assertEqual((s['action'],s['code'],s['kmem']['reason']),('reboot',nc.KMEM,'load'))
        self.assertEqual(len(self.kmem_reboots()),1);self.assertIn('reboot -f',self.kmem_reboots()[0])
        rec=json.loads((self.root/'etc'/nc.RECORD).read_text())
        self.assertEqual((rec['kind'],rec['reason'],rec['told'],rec['ma_kb'],len(rec['history'])),('kmem','load',False,27*1024,1))
        line=[l for l in self.logs if l.startswith(nc.KMEM+':')]
        self.assertEqual(len(line),1);self.assertIn('MemAvailable 27 MB (below 40 MB)',line[0]);self.assertIn('not the product',line[0])

    def test_normal_hour_and_the_option_never_reboot(self):
        on={'net_freeze_reboot':True}
        for up in (1000.0,1100.0,2000.0):  # MemAvailable 47 MB, load 7.8: the worst normal quarter of an hour
            self.clock['up']=up;self.kmem={'ma_kb':47*1024,'su_kb':49*1024,'load':7.8}
            self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['kmem']['action'],'watch')
        self.assertEqual(self.kmem_reboots(),[])
        self.pressure()
        off={'net_freeze_reboot':True,'net_freeze_kmem':False}
        for up in (3000.0,3100.0):
            self.clock['up']=up;self.assertIsNone(agent.net_canary_step(off,{'code':nf.ARMED})['kmem'])
        self.assertEqual(self.kmem_reboots(),[])

    def test_option_thresholds(self):
        on={'net_freeze_reboot':True,'net_freeze_kmem_hold_s':30,'net_freeze_kmem_ma_mb':20};self.pressure(ma_kb=30*1024)
        for up in (1000.0,1030.0):
            self.clock['up']=up;self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['kmem']['action'],'watch')  # 30 MB is not below 20 MB
        self.pressure(ma_kb=15*1024)
        for up,action in ((1040.0,'watch'),(1069.0,'watch'),(1070.0,'reboot')):
            self.clock['up']=up;self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['kmem']['action'],action,up)

    def test_no_record_no_reboot_and_the_guard_holds_after_the_boot(self):
        on={'net_freeze_reboot':True};self.pressure()
        for up in (1000.0,1030.0):self.clock['up']=up;agent.net_canary_step(on,{'code':nf.ARMED})
        self.clock['up']=1060.0
        with patch.object(agent,'atomic_json',side_effect=OSError('No space left on device')):
            s=agent.net_canary_step(on,{'code':nf.ARMED})
        self.assertEqual((s['kmem']['action'],s['kmem']['code']),('record-failed',nc.RECORD_FAILED));self.assertEqual(self.kmem_reboots(),[])
        self.clock['up']=1070.0;self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['kmem']['action'],'reboot')
        self.assertEqual(len(self.kmem_reboots()),1)
        agent.NET_CANARY.update(told=False,status=None,tx=None,kmsg=None,tx_held=False,rf={},km=None,km_held=False)  # the next boot (same boot id here)
        self.logs.clear();self.clock['up']=400.0;self.clock['wall']+=300
        agent.net_canary_step(on,{'code':nf.ARMED})
        self.assertTrue(self.logs[0].startswith(nc.KMEM+': the router was rebooted by the network freeze watch: kernel memory pressure'),self.logs)
        self.clock['up']=430.0;agent.net_canary_step(on,{'code':nf.ARMED})
        self.clock['up']=460.0;s=agent.net_canary_step(on,{'code':nf.ARMED});self.assertEqual(s['kmem']['action'],'held')
        self.assertEqual(len(self.kmem_reboots()),1,'one reboot only: the shared loop guard')

    def test_su_hard_reboots_after_30s_at_ma_55(self):
        """a12-72 (hang-1725): SUnreclaim 92 MB while MemAvailable is back at 55 MB (the OOM killer freed memory): the hard slab signal reboots after 30 s"""
        on={'net_freeze_reboot':True};self.pressure(ma_kb=55*1024,su_kb=92*1024,load=2.0)
        for up,action in ((1000.0,'watch'),(1015.0,'watch'),(1029.0,'watch'),(1030.0,'reboot')):
            self.clock['up']=up;s=agent.net_canary_step(on,{'code':nf.ARMED})
            self.assertEqual(s['kmem']['action'],action,up)
        self.assertEqual((s['code'],s['kmem']['reason']),(nc.KMEM,'su_hard'))
        self.assertEqual(len(self.kmem_reboots()),1)
        line=[l for l in self.logs if l.startswith(nc.KMEM+':')];self.assertEqual(len(line),1);self.assertIn('reason su_hard',line[0])

    def test_su_mid_reboots_after_60s_at_ma_150(self):
        """a12-72b (hang-2123): SUnreclaim stuck at 70 MB or more (79.7 MB there), MemAvailable and load normal: the su_mid episode fires after 60 s"""
        on={'net_freeze_reboot':True};self.pressure(ma_kb=150*1024,su_kb=72*1024,load=2.0)
        for up,action in ((1000.0,'watch'),(1030.0,'watch'),(1059.0,'watch'),(1060.0,'reboot')):
            self.clock['up']=up;s=agent.net_canary_step(on,{'code':nf.ARMED})
            self.assertEqual(s['kmem']['action'],action,up)
        self.assertEqual((s['code'],s['kmem']['reason']),(nc.KMEM,'su_mid'))
        self.assertEqual(len(self.kmem_reboots()),1)

    def test_su_ma_reboots_after_30s_and_the_growth_branch_after_20s(self):
        on={'net_freeze_reboot':True};self.pressure(ma_kb=39*1024,su_kb=66*1024,load=2.0)
        for up,action in ((1000.0,'watch'),(1029.0,'watch'),(1030.0,'reboot')):
            self.clock['up']=up;s=agent.net_canary_step(on,{'code':nf.ARMED})
            self.assertEqual(s['kmem']['action'],action,up)
        self.assertEqual(s['kmem']['reason'],'su_ma')

    def test_normal_day_su_never_fires(self):
        on={'net_freeze_reboot':True}
        for i,(ma,su,load) in enumerate(((63,50,2.0),(77,49,7.8),(60,47,3.0),(62,50,5.0))*30):
            self.clock['up']=1000.0+30*i;self.kmem={'ma_kb':ma*1024,'su_kb':su*1024,'load':load}
            self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['kmem']['action'],'watch')
        self.assertEqual(self.kmem_reboots(),[])

    def test_episode_survives_a_monitor_respawn_and_a_stale_one_is_ignored(self):
        on={'net_freeze_reboot':True};self.pressure(ma_kb=55*1024,su_kb=92*1024,load=2.0)
        for up in (1000.0,1020.0):self.clock['up']=up;agent.net_canary_step(on,{'code':nf.ARMED})
        self.assertTrue(self.episode['text'].startswith('2 '))
        agent.NET_CANARY['km']=None  # the monitor was killed and respawned: a new process reads the file
        self.clock['up']=1030.0;s=agent.net_canary_step(on,{'code':nf.ARMED})
        self.assertEqual(s['kmem']['action'],'reboot',s)
        # a stale file (the process was away over 120 s): a new episode, no reboot yet
        agent.NET_CANARY['km']=None;self.episode['text']=nc.episode_encode({'hsince':100.0,'hlast':110.0,'ring':[]})
        self.clock['up']=2000.0;self.assertEqual(agent.net_canary_step(on,{'code':nf.ARMED})['kmem']['action'],'watch')

    def test_ash_guard_record_is_named_once(self):
        on={'net_freeze_reboot':True}
        (self.root/'etc'/nc.KMEM_ASH_RECORD).write_text('KMEM-ASH wall=1795341000 up=900 su_kb=104448 ma_kb=60000 load=31.2 reason=su_hard hold=30 evidence=/overlay/hv-persist/net-kmem-ash-evidence\n')
        agent.net_canary_step(on,{'code':nf.ARMED})
        line=[l for l in self.logs if l.startswith(nc.KMEM_ASH+':')]
        self.assertEqual(len(line),1);self.assertIn('independent memory guard',line[0]);self.assertIn('su_kb=104448',line[0])
        self.assertTrue((self.root/'etc'/nc.KMEM_ASH_RECORD).read_text().startswith('TOLD '))
        agent.NET_CANARY['ash_told']=False;agent.net_canary_step(on,{'code':nf.ARMED})
        self.assertEqual(len([l for l in self.logs if l.startswith(nc.KMEM_ASH+':')]),1,'a named record is not named again')

    def test_protect_oom_writes_minus_900(self):
        target=self.root/'oom_score_adj'
        self.assertTrue(agent.protect_oom(str(target)));self.assertEqual(target.read_text(),'-900')
        self.assertFalse(agent.protect_oom(str(self.root/'nodir'/'x')))


net_kmem_dir=nc.KMEM_DIR


class HookToggleCache(unittest.TestCase):
    """a12-70 NETWD (ROOT-CAUSE §7 P3): the hook_toggle read (a printk each time) happens once, again only on a change"""
    def test_read_once_then_on_change(self):
        import native_switch as native
        native.ACCELERATION_CACHE.clear();self.addCleanup(native.ACCELERATION_CACHE.clear)
        key={'v':'mtkhnat|1'};clock={'t':1000.0}
        linux=native.Linux.__new__(native.Linux)
        with patch.object(native,'acceleration_key',side_effect=lambda:key['v']), \
             patch.object(native.Linux,'_acceleration',return_value={'hnat_runtime':'disabled'}) as read, \
             patch.object(native.time,'monotonic',side_effect=lambda:clock['t']):
            for _ in range(5):
                clock['t']+=60;self.assertEqual(linux.acceleration()['hnat_runtime'],'disabled')
            self.assertEqual(read.call_count,1,'one hook_toggle read for five minutes of passes')
            key['v']='|0';linux.acceleration();self.assertEqual(read.call_count,2,'a module change reads again')
            clock['t']+=native.ACCELERATION_TTL;linux.acceleration();self.assertEqual(read.call_count,3,'the safety re-read')

    def test_a_changed_hnat_setting_file_is_a_new_key_and_the_safety_reread_is_short(self):
        import native_switch as native
        self.assertLessEqual(native.ACCELERATION_TTL,900)
        with tempfile.TemporaryDirectory() as tmp:
            config=Path(tmp)/'mtkhnat'
            with patch.object(native,'ACCELERATION_CONFIG',str(config)):
                missing=native.acceleration_key()
                config.write_text("config mtkhnat 'global'\n\toption enable '1'\n")
                one=native.acceleration_key()
                config.write_text("config mtkhnat 'global'\n\toption enable '0'\n")
                zero=native.acceleration_key()
        self.assertEqual(len({missing,one,zero}),3,'every state of the GL setting file is its own cache key')


if __name__=='__main__':
    unittest.main()
