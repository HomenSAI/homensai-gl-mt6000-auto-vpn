"""flow_reset.py + its two call sites in native_switch (attempt COMMITTED, rollback ROLLED-BACK). The decision cases are
shared with tests/lua/test_auto_flow_reset.lua (flow_reset_cases.json): Python and Lua drop exactly the same flows."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch,MagicMock

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[0]/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(HERE))
import flow_reset as F
import native_switch as native
import retention_settings
from test_native_switch import Backend

DATA=json.loads((HERE/'flow_reset_cases.json').read_text(encoding='utf-8'))
CASES=DATA['cases']
CONFIG="config main 'main'\n"


class SharedCases(unittest.TestCase):
    def test_cases(self):
        for case in CASES:
            with self.subTest(case['name']):
                ran,logs,scripts=[],[],[]
                def execute(argv,case=case):
                    ran.append(argv)
                    if case['exec'].get('raise'):raise OSError('runner failed')
                    return case['exec']['rc'],case['exec']['out'],case['exec'].get('timed_out') is True
                def rst(script,case=case):
                    scripts.append(script)
                    if case['nft'].get('raise'):raise OSError('nft runner failed')
                    return case['nft']['rc'],False
                ctx={'config':case['config'],'old_status':case['old'],'new_status':case['new'],'exec':execute,'log':logs.append}
                if 'nft' in case:ctx['rst']=rst
                result=F.run(ctx)
                e=case['expect']
                self.assertEqual((result['code'],result['deleted'],result['address']),(e['code'],e['deleted'],e['address']))
                self.assertEqual(ran,[] if e['argv'] is None else [e['argv']])
                if 'logs' in e:self.assertEqual(logs,e['logs'])
                else:self.assertEqual(logs,[] if e['log'] is None else [e['log']])
                if 'rst' in e:
                    self.assertEqual(result.get('rst'),e['rst'])
                    self.assertEqual(scripts,e['scripts'])
                    if e['rst'] is not None:self.assertEqual((result['tcp'],result['armed']),(e['tcp'],e['armed']))
                else:self.assertNotIn('rst',result,'without the opt-in nothing new is attempted')

    def test_remove_cases(self):
        for case in DATA['remove']:
            with self.subTest(case['name']):
                steps=list(case['steps']);ran,logs=[],[]
                def execute(argv):
                    ran.append(argv);step=steps.pop(0)
                    if step.get('raise'):raise OSError('runner failed')
                    return step['rc'],step['out'],step.get('timed_out') is True
                self.assertEqual(F.remove({'exec':execute,'log':logs.append}),case['expect']['result'])
                self.assertEqual(ran,case['expect']['argvs']);self.assertEqual(logs,case['expect']['logs'])
                self.assertEqual(steps,[],'every step was used')

    def test_remove_survives_a_failing_log(self):
        def bad(line):raise OSError('log failed')
        self.assertEqual(F.remove({'exec':lambda argv:(124,'',True),'log':bad}),'failed')

    def test_unguard_removes_the_reset_table_and_never_raises(self):
        backend=object.__new__(native.Linux)
        with patch.object(F,'remove',side_effect=OSError('boom')):self.assertEqual(backend.rst_off(),'failed')
        with patch.object(F,'remove',return_value='removed') as m:self.assertEqual(backend.rst_off(),'removed');self.assertEqual(m.call_count,1)

    def test_rst_option_reader(self):
        for row in DATA['rst_enabled']:
            with self.subTest(row['config']):self.assertIs(F.rst_enabled(row['config']),row['expect'])

    def test_rst_batch_is_bounded(self):
        self.assertEqual(F.RST_MAX,DATA['rst_max'])
        out=''.join('tcp 6 1 ESTABLISHED src=192.168.12.2 dst=1.1.1.1 sport=%d dport=443\n'%(1000+i) for i in range(F.RST_MAX+50))
        found=F.flows(out);self.assertEqual(len(found),F.RST_MAX+50)
        script=F.rst_script(found)
        self.assertEqual(script.count(' . 443'),F.RST_MAX)
        self.assertIn('sport=%d'%(1000+F.RST_MAX-1),out);self.assertIn(' . %d . 443'%(1000+F.RST_MAX-1),script)
        self.assertNotIn(' . %d . 443'%(1000+F.RST_MAX),script)
        logs=[]
        result=F.run({'config':"option flow_reset_rst '1'\n",'old_status':CASES[3]['old'],'new_status':CASES[3]['new'],
                      'exec':lambda argv:(0,out,False),'rst':lambda script:(0,False),'log':logs.append})
        self.assertEqual((result['tcp'],result['armed']),(F.RST_MAX+50,F.RST_MAX))
        self.assertEqual(logs[-1],'FLOW-RESET-RST-DONE: tcp %d armed %d ttl 60'%(F.RST_MAX+50,F.RST_MAX))

    def test_rst_rule_matches_only_the_loose_pickup_of_the_armed_flows(self):
        script=F.rst_script([['192.168.12.2','1.1.1.1','1000','443']])
        rule=[line for line in script.split('\n') if line.startswith('add rule')]
        self.assertEqual(len(rule),1);rule=rule[0]
        for word in ('ct state new','tcp flags & (syn | rst) == 0','ip saddr . ip daddr . tcp sport . tcp dport @stale','reject with tcp reset'):
            self.assertIn(word,rule)
        self.assertNotIn('accept',rule.split('forward',1)[1]);self.assertNotIn('oifname',rule);self.assertNotIn('ip6',script)
        self.assertIn('flags timeout; timeout 60s;',script);self.assertIn('priority -300',script)
        self.assertLess(script.index('flush set'),script.index('add element'),'the old window is cancelled first')
        self.assertNotIn('delete table',script,'one transaction: the table is never deleted and recreated')

    def test_the_command_names_only_the_old_nat_address(self):
        self.assertEqual(F.argv('10.5.0.2'),['conntrack','-D','-f','ipv4','--reply-dst','10.5.0.2','--src-nat'])
        self.assertEqual(F.TIMEOUT,1)

    def test_lua_twin_has_the_same_command_and_bounds(self):
        lua=(ROOT/'lua/flow_reset.lua').read_text(encoding='utf-8')
        self.assertIn("{'conntrack','-D','-f','ipv4','--reply-dst',address,'--src-nat'}",lua)
        self.assertIn('M.TIMEOUT=1',lua);self.assertIn("M.PREFIX='FLOW-RESET-'",lua)
        self.assertIn("M.RST_TABLE='%s'"%F.RST_TABLE,lua);self.assertIn('M.RST_TTL=%d'%F.RST_TTL,lua)
        self.assertIn('M.RST_MAX=%d'%F.RST_MAX,lua);self.assertIn('M.RST_TIMEOUT=%d'%F.RST_TIMEOUT,lua)

    def test_execute_rst_writes_one_private_file_and_bounds_nft(self):
        with tempfile.TemporaryDirectory() as d:
            seen=[]
            def fake(args,**k):
                seen.append((args,k['timeout'],Path(args[2]).read_text(encoding='ascii')))
                return MagicMock(returncode=0)
            with patch.object(F.subprocess,'run',side_effect=fake):
                self.assertEqual(F.execute_rst('add table inet homensai_vpn_rst\n',d),(0,False))
            self.assertEqual(seen[0][0][:2],['nft','-f']);self.assertEqual(seen[0][1],F.RST_TIMEOUT)
            self.assertEqual(seen[0][2],'add table inet homensai_vpn_rst\n');self.assertEqual(list(Path(d).iterdir()),[],'file removed')
            with patch.object(F.subprocess,'run',side_effect=subprocess.TimeoutExpired(['nft'],2)):
                self.assertEqual(F.execute_rst('x\n',d),(124,True))
            with patch.object(F.subprocess,'run',side_effect=FileNotFoundError()):
                self.assertEqual(F.execute_rst('x\n',d),(127,False))
            self.assertEqual(list(Path(d).iterdir()),[])

    def test_execute_is_bounded_and_maps_a_missing_tool(self):
        with patch.object(F.subprocess,'run',side_effect=subprocess.TimeoutExpired(['conntrack'],1,output=b'a\n')) as run:
            self.assertEqual(F.execute(['conntrack']),(124,'a\n',True))
            self.assertEqual(run.call_args.kwargs['timeout'],1)
        with patch.object(F.subprocess,'run',side_effect=FileNotFoundError()):
            self.assertEqual(F.execute(['conntrack']),(127,'',False))
        with patch.object(F.subprocess,'run',return_value=MagicMock(returncode=0,stdout=b'x\ny\n')):
            self.assertEqual(F.execute(['conntrack']),(0,'x\ny\n',False))


class LinuxBackend(unittest.TestCase):
    PROFILES=[{'id':'wireguard:peer_2','interface':'wgclient1'},{'id':'openvpn:1_1','interface':'ovpnclient2'}]

    def statuses(self,args):
        name=args[2].split('.')[-1]
        address={'wgclient1':'10.5.0.2','ovpnclient2':'10.100.0.2'}[name]
        return json.dumps({'up':True,'l3_device':name,'ipv4-address':[{'address':address,'mask':32}]}).encode()

    def test_without_the_package_config_nothing_is_read_or_run(self):
        with patch.object(F,'read_config',return_value=None),patch.object(native,'command') as cmd,patch.object(F,'execute') as run:
            self.assertEqual(native.Linux().flow_reset('wireguard:peer_2','openvpn:1_1')['code'],'FLOW-RESET-OFF')
            cmd.assert_not_called();run.assert_not_called()

    def test_failover_deletes_by_the_old_tunnel_address(self):
        with patch.object(F,'read_config',return_value=CONFIG),patch.object(native,'inventory',return_value={'profiles':self.PROFILES}), \
             patch.object(native,'command',side_effect=self.statuses),patch.object(F,'execute',return_value=(0,'one\n',False)) as run, \
             patch.object(native.subprocess,'run') as logger:
            result=native.Linux().flow_reset('wireguard:peer_2','openvpn:1_1')
            self.assertEqual((result['code'],result['deleted'],result['address']),('FLOW-RESET-DONE',1,'10.5.0.2'))
            run.assert_called_once_with(['conntrack','-D','-f','ipv4','--reply-dst','10.5.0.2','--src-nat'])
            self.assertEqual(logger.call_args.args[0],['logger','-t','homensai-vpn','FLOW-RESET-DONE: address 10.5.0.2 deleted 1'])

    def test_opt_in_runs_one_nft_batch_in_the_runtime_directory(self):
        out='tcp 6 1 ESTABLISHED src=192.168.12.2 dst=1.1.1.1 sport=1000 dport=443 src=1.1.1.1 dst=10.5.0.2 sport=443 dport=1000\n'
        config=CONFIG+"\toption flow_reset_rst '1'\n"
        with patch.object(F,'read_config',return_value=config),patch.object(native,'inventory',return_value={'profiles':self.PROFILES}), \
             patch.object(native,'command',side_effect=self.statuses),patch.object(F,'execute',return_value=(0,out,False)), \
             patch.object(F,'execute_rst',return_value=(0,False)) as rst,patch.object(native.subprocess,'run') as logger:
            result=native.Linux().flow_reset('wireguard:peer_2','openvpn:1_1')
        self.assertEqual((result['code'],result['rst'],result['armed']),('FLOW-RESET-DONE','FLOW-RESET-RST-DONE',1))
        self.assertEqual(rst.call_args.args[1],native.RUNTIME);self.assertIn('192.168.12.2 . 1.1.1.1 . 1000 . 443',rst.call_args.args[0])
        self.assertEqual(logger.call_args.args[0][-1],'FLOW-RESET-RST-DONE: tcp 1 armed 1 ttl 60')

    def test_default_never_runs_nft(self):
        with patch.object(F,'read_config',return_value=CONFIG),patch.object(native,'inventory',return_value={'profiles':self.PROFILES}), \
             patch.object(native,'command',side_effect=self.statuses),patch.object(F,'execute',return_value=(0,'tcp 6 1 src=192.168.12.2 dst=1.1.1.1 sport=1 dport=2\n',False)), \
             patch.object(F,'execute_rst') as rst,patch.object(native.subprocess,'run'):
            self.assertNotIn('rst',native.Linux().flow_reset('wireguard:peer_2','openvpn:1_1'))
        rst.assert_not_called()

    def test_unreadable_status_is_no_address_not_an_error(self):
        with patch.object(F,'read_config',return_value=CONFIG),patch.object(native,'inventory',return_value={'profiles':self.PROFILES}), \
             patch.object(native,'command',side_effect=OSError('ubus')),patch.object(F,'execute') as run,patch.object(native.subprocess,'run'):
            self.assertEqual(native.Linux().flow_reset('wireguard:peer_2','openvpn:1_1')['code'],'FLOW-RESET-NO-ADDRESS')
            run.assert_not_called()


class Recorder(Backend):
    def __init__(self):
        super().__init__();self.resets=[]
    def flow_reset(self,old_id,new_id):
        self.calls.append(('flow_reset',old_id,new_id));self.resets.append((old_id,new_id))
        return {'code':'FLOW-RESET-DONE','deleted':1}


class CallSites(unittest.TestCase):
    def setUp(self):
        for patcher in (patch.object(native.os,'killpg'),patch.object(native,'RETURN_PAUSE',0),
                        patch.object(native,'clear_native_options',return_value=True),
                        patch.object(retention_settings,'configured_days',return_value=7)):
            patcher.start();self.addCleanup(patcher.stop)

    def test_reset_old_flows_roles_and_failures(self):
        b=Recorder();journal={'source':'s','target':'t'}
        self.assertEqual(native.reset_old_flows(b,journal,'target'),'FLOW-RESET-DONE')
        self.assertEqual(native.reset_old_flows(b,journal,'source'),'FLOW-RESET-DONE')
        self.assertEqual(b.resets,[('s','t'),('t','s')])
        self.assertIsNone(native.reset_old_flows(b,journal,None));self.assertEqual(len(b.resets),2)
        self.assertIsNone(native.reset_old_flows(Backend(),journal,'target'))
        b.flow_reset=MagicMock(side_effect=native.Refused('COMMAND-FAILED'))
        self.assertEqual(native.reset_old_flows(b,journal,'target'),'FLOW-RESET-FAILED')

    def test_a1219_the_flows_of_an_own_carry_on_the_channel_left_are_kept(self):
        """a12-19 B (plug 12.11.2026 alpha12-18 P2: a 7.5 s LAN gap while the own carry carried the LAN through the boot rollback,
        whose end ran FLOW-RESET-DONE): the own carry's LAN flows on the channel just left are live, so no conntrack delete there;
        a carry on the other channel, a released carry or no carry: the reset as before."""
        import pair_auto
        b=Recorder();journal={'source':'s','target':'t'};marker=[{'own':True,'carrier':'t','dev':'ovpnclient1'}];logs=[]
        with patch.object(pair_auto,'carry_marker',lambda:marker[0]),patch.object(pair_auto,'carry_log',logs.append):
            self.assertEqual(native.reset_old_flows(b,journal,'source'),'FLOW-RESET-CARRIED')
            self.assertEqual(b.resets,[]);self.assertEqual(logs,['FLOW-RESET-CARRIED: the own carry on t routes the LAN; no flow reset for t'])
            # a12-20: ANY active own carry skips it - rule 5000 routes every LAN flow by the carrier, a GL-level switch moves none
            # (the reset follows when the LAN's egress really changes: pair_own._flow_move, FLOW-RESET-MOVED). Lua twin:
            # tests/lua/test_auto_flow_reset.lua 'a1219 B'
            self.assertEqual(native.reset_old_flows(b,journal,'target'),'FLOW-RESET-CARRIED','a12-20: the carry on the new channel too')
            self.assertEqual(logs[-1],'FLOW-RESET-CARRIED: the own carry on t routes the LAN; no flow reset for s')
            self.assertEqual(b.resets,[])
            marker[0]=dict(marker[0],own=False)
            self.assertEqual(native.reset_old_flows(b,journal,'source'),'FLOW-RESET-DONE','released carry')
            # a12-19 review (API Opus): the real journal roles are profiles {'id','name',...}, not ids
            marker[0]=dict(marker[0],own=True);n0=len(b.resets)
            prof={'source':{'id':'s','name':'s','interface':'wgclient1'},'target':{'id':'t','name':'t','interface':'ovpnclient1'}}
            self.assertEqual(native.reset_old_flows(b,prof,'source'),'FLOW-RESET-CARRIED','profile roles: the carry on t is kept')
            self.assertEqual(len(b.resets),n0)
            marker[0]=dict(marker[0],own=False)
            marker[0]=None
            self.assertEqual(native.reset_old_flows(b,journal,'source'),'FLOW-RESET-DONE','no carry')
        with patch.object(pair_auto,'carry_marker',MagicMock(side_effect=OSError('ram'))):
            self.assertEqual(native.reset_old_flows(b,journal,'source'),'FLOW-RESET-DONE','any doubt: as before')
        self.assertEqual(b.resets,[('t','s'),('t','s'),('t','s')])

    def run_attempt(self,b,confirm=True,failing_reset=False):
        process=MagicMock(pid=123,returncode=0)
        def spawn(*a,**k):
            b.current[-2],b.current[-1]=b.current[-1],b.current[-2]
            if confirm:native.atomic_json(native.RUNTIME/'native-confirm.json',{'tx':'e'*32,'exit_ipv4':'9.9.9.9','dns_ok':True,'https_ok':True,'time':time.time()})
            return process
        if failing_reset:b.flow_reset=MagicMock(side_effect=RuntimeError('conntrack exploded'))
        with tempfile.TemporaryDirectory() as d,patch.object(native,'PERSIST',Path(d)),patch.object(native,'RUNTIME',Path(d)),patch.object(native,'JOURNAL',Path(d)/'journal'), \
             patch.object(native,'STATE',Path(d)/'status'),patch.object(native,'CERT',Path(d)/'cert'),patch.object(native.uuid,'uuid4',return_value=MagicMock(hex='e'*32)), \
             patch.object(native.subprocess,'Popen',side_effect=spawn),patch.object(native,'trace',return_value='9.9.9.9'), \
             patch.object(native,'transaction_expired',side_effect=lambda j:not confirm):
            try:native.attempt(b,b.selection,time.time()+120,False)
            finally:self.phase=native.journal_read()['phase']

    def test_committed_failover_resets_the_primary_flows_after_the_guard(self):
        b=Recorder();self.run_attempt(b)
        self.assertEqual(self.phase,'COMMITTED')
        self.assertEqual(b.resets,[(b.profiles[0]['id'],b.profiles[1]['id'])])
        names=[c[0] for c in b.calls]
        self.assertLess(names.index('guard'),names.index('flow_reset'))

    def test_a_failed_reset_never_fails_the_committed_switch(self):
        b=Recorder();self.run_attempt(b,failing_reset=True)
        self.assertEqual(self.phase,'COMMITTED');self.assertEqual(b.current[-2:],b.selection['order'][-2:][::-1])

    def test_rollback_after_a_failed_switch_resets_the_reserve_flows(self):
        b=Recorder()
        with self.assertRaisesRegex(native.Refused,'CONFIRMATION-TIMEOUT'):self.run_attempt(b,confirm=False)
        self.assertEqual(self.phase,'ROLLED-BACK')
        self.assertEqual(b.resets,[(b.profiles[1]['id'],b.profiles[0]['id'])])

    def test_rollback_resets_after_restoring_and_guarding(self):
        b=Recorder();before=b.current[:];after=before[:];after[-2],after[-1]=after[-1],after[-2];b.current=after
        with tempfile.TemporaryDirectory() as d,patch.object(native,'PERSIST',Path(d)),patch.object(native,'RUNTIME',Path(d)),patch.object(native,'JOURNAL',Path(d)/'tx.json'):
            native.rollback(b,{'before':before,'after':after,'hash':b.fingerprint,'source':'s','target':'t'},'PRIMARY-STABLY-RECOVERED')
            self.assertEqual(b.current,before)
        self.assertEqual(b.resets,[('t','s')])
        self.assertEqual(b.calls[-2:],[('guard',['wgclient1','tun0']),('flow_reset','t','s')])

    def test_failed_rollback_resets_nothing(self):
        b=Recorder();b.apply=MagicMock(side_effect=OSError('mock'))
        with self.assertRaises(OSError):native.rollback(b,{'hash':b.fingerprint,'before':b.current,'after':b.current,'source':'s','target':'t'},'test')
        self.assertEqual(b.resets,[])


if __name__=='__main__':
    unittest.main()
