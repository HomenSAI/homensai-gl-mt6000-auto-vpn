# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""R31 plain Linux/OpenWrt mode: the executor TWINS plain_lane_apply.py and lua/plain_lane_apply.lua against the emulated
router (plain_router_emu.py; the Lua twin through tests/lua/plain_apply_driver.lua): every scenario below runs for both
twins (classes *Lua), and Parity compares their operation traces and final router state.
Developed and verified ONLY in this emulation; not tested on a real router (owner 09.11.2026: tested on a customer's
request). The owner's rules checked here: never a WAN leak once a lane exists (also across a power cut at EVERY
operation and the boot that follows), the owner's Stop wins, removal only after confirmation, GL mode untouched."""
import copy
import os
import sys
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'));sys.path.insert(0,str(HERE))
import plain_killswitch as KS  # noqa: E402
import plain_lane_apply as X  # noqa: E402
import plain_lanes as PL  # noqa: E402
import gen_plain_lanes_cases as G  # noqa: E402
from plain_router_emu import LuaTwin, PowerCut, Router  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402

SERVERS=copy.deepcopy(G.SERVERS)
CTX=copy.deepcopy(G.CTX)
ALL=copy.deepcopy(G.ALL)
DEV=copy.deepcopy(G.DEV)
DEST=copy.deepcopy(G.DEST)


def lane_state(r,lane_id):
    return X._state(X.load_doc(r),lane_id)


class Add(unittest.TestCase):
    E=X

    def test_add_builds_a_verified_lane(self):
        r=Router()
        out=self.E.add(r,ALL,SERVERS,CTX)
        self.assertEqual(out,{'done':True,'code':None,'part':None,'lane':'L1','step':'done'})
        self.assertEqual(lane_state(r,'L1'),'active')
        m,_=X.model(X.load_doc(r),SERVERS,CTX)
        self.assertTrue(KS.verify(*r.snapshot(),m,'full')['ok'])
        self.assertEqual(r.egress(1),'blackhole','no server chosen yet: the lane waits on its blackhole, never the WAN')
        self.assertEqual(r.uci['firewall.hs_ks']['position'],'ruleset-post')
        self.assertIn('dhcp.hs_L1',r.uci)
        self.assertEqual(r.dnsmasq_reloads,1)

    def test_every_check_runs_before_its_file(self):
        r=Router();self.E.add(r,DEV,SERVERS,CTX)
        checks=[a for a in r.log if a[:3]==['nft','-c','-f']]
        self.assertEqual(len(checks),3,'KS, domain restore, SEL')

    def test_dns_written_after_the_full_verify(self):
        r=Router();self.E.add(r,DEST,SERVERS,CTX)
        first_dhcp=next(i for i,a in enumerate(r.log) if a[0]=='uci' and any(x.startswith('dhcp.') for x in a))
        sel=r.log.index(['nft','-f',KS.SEL_FILE])
        self.assertLess(sel,first_dhcp)

    def test_refusals_write_nothing(self):
        for lane,code in ((dict(ALL,selector={'kind':'vlan','ifaces':['eth9']}),'PLAIN-LANE-INVALID'),
                          (dict(DEST,accept_residual=False),'PLAIN-DOH-BESTEFFORT')):
            r=Router()
            out=self.E.add(r,lane,SERVERS,CTX)
            self.assertEqual((out['done'],out['code']),(False,code))
            self.assertEqual((r.files,r.log),({},[]))

    def test_foreign_rule_in_our_range_refused_before_writing(self):
        r=Router();r.rules.append({'family':4,'priority':8050,'fwmark':'0x1','table':'100'})
        out=self.E.add(r,ALL,SERVERS,CTX)
        self.assertEqual((out['code'],out['part']),('PLAIN-TABLE-CONFLICT','priority'))
        self.assertEqual(r.files,{})

    def test_pbr_over_our_marks_refused_before_writing(self):
        """a12-70 item 10: OpenWrt pbr on with its default fw_mask (unset = 0x00ff0000, our lane field) -> LANES-PBR-CONFLICT
        before anything is written; pbr off, absent or on a disjoint mask -> the lane is made."""
        r=Router();r.pbr_info={'installed':True,'enabled':'1','boot':True,'fw_mask':None}
        out=self.E.add(r,ALL,SERVERS,CTX)
        self.assertEqual((out['done'],out['code'],out['part'],out['mask']),(False,'LANES-PBR-CONFLICT','mask:pbr','0x00ff0000'))
        self.assertEqual((r.files,r.log),({},[]))
        for info in ({'installed':True,'enabled':'0','boot':True,'fw_mask':'0x00ff0000'},{'installed':False},
                     {'installed':True,'enabled':'1','boot':True,'fw_mask':'0x0000ff00'}):
            r=Router();r.pbr_info=info
            self.assertTrue(self.E.add(r,ALL,SERVERS,CTX)['done'],info)

    def test_failed_nft_check_blocks_and_keeps_the_ks(self):
        r=Router();self.E.add(r,ALL,SERVERS,CTX)
        real=r._exec
        def broken(a):
            if a[:3]==['nft','-c','-f'] and 'L2_mac' in r.files.get(a[3],'') and 'pre' in r.files.get(a[3],'') and 'add table' not in r.files.get(a[3],''):return 1
            return real(a)
        r._exec=broken
        out=self.E.add(r,DEV,SERVERS,CTX)
        self.assertEqual((out['done'],out['code'],out['step'],out['blocked']),(False,'PLAIN-NFT-CHECK-FAILED','persist_sel',True))
        self.assertEqual(lane_state(r,'L2'),'blocked')
        self.assertEqual(r.egress(2),'drop','a blocked lane is dropped, never sent to the WAN')
        self.assertEqual(r.egress(1),'blackhole')


class Remove(unittest.TestCase):
    E=X

    def test_remove_needs_the_owner_confirmation(self):
        r=Router();self.E.add(r,ALL,SERVERS,CTX)
        out=self.E.remove(r,'L1',SERVERS,CTX,False)
        self.assertEqual(out['code'],'PLAIN-LANE-CONFIRM')
        self.assertEqual(lane_state(r,'L1'),'active')
        self.assertEqual(self.E.remove(r,'L9',SERVERS,CTX,True)['code'],'PLAIN-LANE-UNKNOWN')

    def test_remove_cleans_everything_of_the_lane(self):
        r=Router();self.E.add(r,ALL,SERVERS,CTX);self.E.add(r,DEST,SERVERS,CTX)
        out=self.E.remove(r,'L3',SERVERS,CTX,True)
        self.assertTrue(out['done'],out)
        self.assertNotIn('L3',[x['lane_id'] for x in X.load_doc(r)['lanes']])
        self.assertFalse([k for k in r.nft['sets'] if k.startswith('L3_')])
        self.assertFalse([k for k in r.uci if 'hs_L3' in k])
        self.assertFalse([x for x in r.rules if x['table']=='20103'],'ip rule del ran (no -q: docker OpenWrt 23.05 bench)')
        self.assertFalse([x for x in r.routes if x.get('table')=='20103'])
        self.assertFalse([v for v in r.uci.get('dhcp.@dnsmasq[0]',{}).get('server',[])])
        m,_=X.model(X.load_doc(r),SERVERS,CTX)
        self.assertTrue(KS.verify(*r.snapshot(),m,'full')['ok'])
        self.assertEqual(r.egress(1),'blackhole')


class PowerCuts(unittest.TestCase):
    """A power cut at EVERY operation of add and of remove, then the boot (fw4 includes, netifd) and resume()."""
    E=X

    def _cut_everywhere(self,prepare,action,lane_n,lane_id,offload=False):
        """offload: the lane clients have an offloaded WAN flow when the action starts and again after the boot when the
        lane is not in the persisted kill switch yet (review 12.11.2026 finding 1: flushed right after the KS load)."""
        total=None
        base=Router();prepare(base);start=base.ops;action(base);total=base.ops-start
        self.assertGreater(total,10)
        def one(k):
            r=Router();prepare(r)
            if offload:r.offloaded={lane_n}
            seen={'ks':False}
            def watch(w,n=lane_n):
                text=w.files.get(KS.KS_FILE,'')
                if w.nft['table'] and ('L%d_devs'%n) in str(w.nft['chains'].get('ks_fwd',{}).get('rules',[])):seen['ks']=True
                doc=X.load_doc(w)
                if w.log and w.log[-1]==['nft','-f',KS.KS_FILE] and n in w.offloaded:return  # the very next op flushes
                if seen['ks'] and any(x.get('lane_id')==lane_id for x in doc['lanes']):
                    self.assertNotEqual(w.egress(n),'direct','op %d: lane %s leaked'%(w.ops,lane_id))
            r.watch=watch
            r.crash_at=r.ops+k
            with self.assertRaises(PowerCut):action(r)
            r.watch=None
            persisted=(X.read_journal(r) or {}).get('last') not in (None,'remove-intent') or r.files.get(KS.KS_FILE)
            r.reboot()
            self.assertFalse(r.fw4_failed,'cut at op %d: the firewall failed to load'%k)
            doc=X.load_doc(r)
            listed=any(x.get('lane_id')==lane_id for x in doc['lanes'])
            if listed and ('hs_ks' in str(r.order)) and ('L%d_devs'%lane_n) in r.files.get(KS.KS_FILE,''):
                self.assertNotEqual(r.egress(lane_n),'direct','cut at op %d: lane %s direct after the boot'%(k,lane_id))
            elif offload:r.offloaded={lane_n}  # not protected by the boot KS yet: a flow went to the WAN before resume()
            res=self.E.resume(r,SERVERS,CTX)
            self.E.boot(r,SERVERS,CTX)
            doc=X.load_doc(r)
            st=X._state(doc,lane_id)
            if st is not None:
                self.assertIn(st,('active','blocked'),'cut at op %d: %s'%(k,res))
                self.assertNotEqual(r.egress(lane_n),'direct','cut at op %d: lane %s direct after resume (%s)'%(k,lane_id,res))
            self.assertFalse(r.fw4_failed)
            # whatever happened, the other lane is intact
            self.assertNotEqual(r.egress(1),'direct','cut at op %d: lane L1 direct'%k)
        # every cut point is a fresh router and its own Lua processes: run them side by side (the cases are the same, in
        # the same number; the first failure in cut order is re-raised)
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=max(2,min(4,os.cpu_count() or 2))) as pool:
            for future in [pool.submit(one,k) for k in range(1,total+1)]:future.result()

    def test_cut_during_add(self):
        self._cut_everywhere(lambda r:X.add(r,ALL,SERVERS,CTX),lambda r:self.E.add(r,DEV,SERVERS,CTX),2,'L2')  # the preparation by the Python twin (Parity: identical state)

    def test_cut_during_add_with_offloaded_flows(self):
        """Review finding 1: the new steps (conntrack probe, flush after the KS load, network reload) cut one by one, the
        lane clients' offloaded WAN flow never outlives the KS load by more than the flush op, also after resume()."""
        self._cut_everywhere(lambda r:X.add(r,ALL,SERVERS,CTX),lambda r:self.E.add(r,DEV,SERVERS,CTX),2,'L2',offload=True)

    def test_cut_during_move(self):
        """Review finding 2: a cut at every op of a ladder move (incl. the network reload): never the WAN."""
        def prep(r):
            X.add(r,dict(ALL,chain=G.LADDER,character='fast'),SERVERS,CTX);X.tick(r,{'s1':'up','s2':'up','s3':'up'},SERVERS,CTX,False)
        self._cut_everywhere(prep,lambda r:self.E.tick(r,{'s1':'down','s2':'up','s3':'up'},SERVERS,CTX,False),1,'L1')

    def test_cut_during_remove_retry(self):
        """Review finding 6: a removal refused after 'removed' (nft -c of the new KS) is finished by a new Remove; a cut at
        every op of that retry, then the boot: L3 never direct while listed, L1 intact."""
        def prep(r):
            X.add(r,ALL,SERVERS,CTX);X.add(r,DEST,SERVERS,CTX)
            real=r._exec;r._exec=lambda a:1 if a[:3]==['nft','-c','-f'] and 'ks_fwd' in r.files.get(a[3],'') else real(a)
            self.assertFalse(X.remove(r,'L3',SERVERS,CTX,True)['done'])
            r._exec=real
        self._cut_everywhere(prep,lambda r:self.E.remove(r,'L3',SERVERS,CTX,True),3,'L3')

    def test_cut_during_remove(self):
        def prep(r):X.add(r,ALL,SERVERS,CTX);X.add(r,DEST,SERVERS,CTX)
        self._cut_everywhere(prep,lambda r:self.E.remove(r,'L3',SERVERS,CTX,True),3,'L3')

    def test_unknown_journal_marker_blocks(self):
        r=Router();self.E.add(r,ALL,SERVERS,CTX)
        r.files[X.JOURNAL]='{"op":"remove","lane":"L1","last":"sel-o"}'
        out=self.E.resume(r,SERVERS,CTX)
        self.assertEqual(out['action'],'blocked')
        self.assertEqual(lane_state(r,'L1'),'blocked')
        self.assertNotEqual(r.egress(1),'direct')


class Auto(unittest.TestCase):
    E=X

    def test_ladder_moves_and_stop_wins(self):
        r=Router();self.E.add(r,dict(ALL,chain=G.LADDER,character='fast'),SERVERS,CTX)
        out=self.E.tick(r,{'s1':'up','s2':'up','s3':'up'},SERVERS,CTX,False)
        self.assertEqual(out['lanes'][0]['to'],'s1');self.assertTrue(out['lanes'][0]['done'])
        self.assertEqual(r.egress(1),'tunnel')
        self.assertEqual(r.uci['network.hs_L1_default']['interface'],'hw1')
        out=self.E.tick(r,{'s1':'down','s2':'up','s3':'up'},SERVERS,CTX,True)
        self.assertEqual(out['lanes'][0]['action'],'hold','the owner Stop wins: nothing is switched')
        self.assertEqual(r.uci['network.hs_L1_default']['interface'],'hw1')
        out=self.E.tick(r,{'s1':'down','s2':'up','s3':'up'},SERVERS,CTX,False)
        self.assertEqual((out['lanes'][0]['action'],out['lanes'][0]['to']),('switch','s2'))
        self.assertEqual(r.uci['network.hs_L1_default']['interface'],'hw2')
        # the tunnel goes away: netifd drops its route, the blackhole stays (never the WAN)
        r.routes=[x for x in r.routes if x.get('dev')!='hw2']
        self.assertEqual(r.egress(1),'blackhole')

    def test_learnt_domain_addresses_saved_for_the_boot(self):
        r=Router();self.E.add(r,DEST,SERVERS,CTX)
        r.nft['sets']['L3_dst4_dom']['elems']=['203.0.113.50']
        self.E.tick(r,{'s1':'up'},SERVERS,CTX,False)
        self.assertIn('203.0.113.50',r.files[KS.DOM_FILE])
        r.nft['sets']['L3_dst4_dom']['elems']=['203.0.113.50','203.0.113.51']
        self.E.tick(r,{'s1':'up'},SERVERS,CTX,False)
        self.assertNotIn('203.0.113.51',r.files[KS.DOM_FILE],'at most every DOM_EVERY seconds')
        r.reboot()
        self.assertEqual(r.nft['sets']['L3_dst4_dom']['elems'],['203.0.113.50'],'restored by the fw4 include at boot')
        self.assertEqual(r.egress(3),'drop')

    def test_boot_loads_the_selector_only_after_the_ks_verify(self):
        r=Router();self.E.add(r,ALL,SERVERS,CTX)
        r.reboot()
        self.assertEqual(r.egress(1),'drop','after the boot only the kill switch is loaded')
        out=self.E.boot(r,SERVERS,CTX)
        self.assertEqual(out['steps'],['load_sel','verify_full','flush_ct'])
        self.assertEqual(r.egress(1),'blackhole')
        r2=Router();self.E.add(r2,ALL,SERVERS,CTX);r2.reboot()
        r2.nft['chains']['ks_fwd']['rules']=[]
        out=self.E.boot(r2,SERVERS,CTX)
        self.assertEqual(out['steps'],['keep_blocked','alarm','auto_paused'])
        self.assertNotIn('pre',r2.nft['chains'])


def _breaking(r,pred,rc=1):
    """Make the emulated router fail every command matching pred(argv) with rc; returns the restore function."""
    real=r._exec
    r._exec=lambda a:rc if pred(a) else real(a)
    def restore():r._exec=real
    return restore


def _ks_check(r):
    return lambda a:a[:3]==['nft','-c','-f'] and 'ks_fwd' in r.files.get(a[3],'')


class Review1220(unittest.TestCase):
    """The review of 12.11.2026 (an independent security review of the plain lanes executor): one test per accepted
    finding, for both twins (Review1220Lua)."""
    E=X

    # finding 1: offloaded WAN flows of the lane clients
    def test_flush_right_after_the_ks_load(self):
        r=Router();self.E.add(r,ALL,SERVERS,CTX)
        i=r.log.index(['nft','-f',KS.KS_FILE])
        self.assertEqual(r.log[i+1:i+3],KS.flush_steps(),'the flush is the next op after the KS load (not only after the selector)')
        self.assertEqual(r.log.count(['conntrack','-F']),2,'after the KS load and after the selector (flush_ct)')
        self.assertEqual(r.log[0],['conntrack','-V'],'the probe comes before the journal')

    def test_offloaded_flows_end_when_a_later_step_fails(self):
        r=Router();self.E.add(r,ALL,SERVERS,CTX)
        r.offloaded={2}
        _breaking(r,lambda a:a==['/etc/init.d/firewall','reload'])
        out=self.E.add(r,DEV,SERVERS,CTX)
        self.assertEqual((out['done'],out['step'],out['blocked']),(False,'apply_ks',True))
        self.assertEqual(r.offloaded,set(),'flushed although the add stopped before the selector')
        self.assertEqual(r.egress(2),'drop')

    def test_missing_conntrack_refuses_before_writing(self):
        r=Router();r.conntrack=False
        out=self.E.add(r,ALL,SERVERS,CTX)
        self.assertEqual(out,{'done':False,'code':'PLAIN-LANE-NO-CONNTRACK','part':'conntrack','lane':'L1','step':None})
        self.assertEqual((r.files,r.log),({},[['conntrack','-V']]))

    def test_missing_conntrack_later_fails_the_keep_ks(self):
        """conntrack removed after the add: resume() of a pending lane fails with the code (fail-closed, KS loaded)."""
        r=Router();self.E.add(r,ALL,SERVERS,CTX)
        doc=X.load_doc(r);doc['lanes'][0]['state']='pending';r.files[X.DOC]=json.dumps(doc)
        r.conntrack=False;r.reboot()
        with self.assertRaises(Exception) as c:self.E.resume(r,SERVERS,CTX)
        self.assertIn('PLAIN-LANE-NO-CONNTRACK',str(c.exception))
        self.assertEqual(lane_state(r,'L1'),'blocked')
        self.assertEqual(r.egress(1),'drop')

    # finding 2: netifd learns every uci network commit
    def test_move_route_survives_a_tunnel_flap(self):
        r=Router();self.E.add(r,dict(ALL,chain=G.LADDER,character='fast'),SERVERS,CTX)
        self.E.tick(r,{'s1':'up','s2':'up','s3':'up'},SERVERS,CTX,False)
        self.assertEqual(r.egress(1),'tunnel')
        i=max(j for j,a in enumerate(r.log) if a==['uci','commit','network'])
        self.assertEqual(r.log[i+1],['ubus','call','network','reload'],'the reload follows the persisted move')
        r.flap('hw1')
        self.assertEqual(r.egress(1),'tunnel','netifd re-added hs_L1_default after the ifup (before: a silent blackhole)')

    def test_removed_lane_routes_do_not_come_back(self):
        r=Router();self.E.add(r,dict(ALL,chain=G.LADDER,character='fast'),SERVERS,CTX)
        self.E.tick(r,{'s1':'up','s2':'up','s3':'up'},SERVERS,CTX,False)
        r.reboot();self.E.boot(r,SERVERS,CTX)  # netifd loaded hs_L1_default at the boot
        self.assertTrue(self.E.remove(r,'L1',SERVERS,CTX,True)['done'])
        r.flap('hw1')
        t=str(PL.lane_table(1))
        self.assertFalse([x for x in r.routes if x.get('table')==t],'netifd forgot the removed lane (before: a foreign route)')
        self.assertFalse([x for x in r.rules if x['table']==t])
        self.assertTrue(self.E.add(r,ALL,SERVERS,CTX)['done'],'no PLAIN-TABLE-CONFLICT for the next lane')

    def test_netifd_holds_the_lane_after_add(self):
        r=Router();self.E.add(r,ALL,SERVERS,CTX)
        t=str(PL.lane_table(1))
        self.assertTrue([e for e in r.netifd if e[0]=='rule' and e[1]['table']==t],'netifd loaded the lane rules (reload after add)')
        self.assertTrue([e for e in r.netifd if e[0]=='route' and e[1]['table']==t and e[1].get('type')=='blackhole'])
        self.assertEqual(len([x for x in r.rules if x['table']==t]),2,'one rule per family: the reload comes before runtime_cmds '
                         '(netifd adds an identical rule twice, the del+add of runtime_cmds replaces it - bench 23.05/24.10)')

    # finding 6: a removal failed after 'removed'
    def test_remove_failed_after_removed_is_finished_by_remove(self):
        r=Router();self.E.add(r,ALL,SERVERS,CTX);self.E.add(r,DEST,SERVERS,CTX)
        restore=_breaking(r,_ks_check(r))
        out=self.E.remove(r,'L3',SERVERS,CTX,True)
        self.assertEqual((out['done'],out['code'],out['blocked']),(False,'PLAIN-NFT-CHECK-FAILED',True))
        self.assertNotIn('L3',[x['lane_id'] for x in X.load_doc(r)['lanes']])
        self.assertIn('L3_devs',r.files[KS.KS_FILE],'the KS still holds the lane')
        restore()
        out=self.E.remove(r,'L3',SERVERS,CTX,True)
        self.assertEqual((out['done'],out['step']),(True,'cleaned'),'finished from the journal (before: PLAIN-LANE-UNKNOWN)')
        self.assertNotIn('L3_',r.files[KS.KS_FILE])
        self.assertFalse([k for k in r.nft['sets'] if k.startswith('L3_')])
        self.assertEqual(X.read_journal(r)['last'],'cleaned')
        m,_=X.model(X.load_doc(r),SERVERS,CTX)
        self.assertTrue(KS.verify(*r.snapshot(),m,'full')['ok'])
        self.assertEqual(self.E.remove(r,'L3',SERVERS,CTX,True)['code'],'PLAIN-LANE-UNKNOWN','done once')

    # finding 7: a channel disabled or deleted after the add
    def test_disabled_channel_does_not_block_the_other_operations(self):
        r=Router();self.E.add(r,dict(ALL,chain=G.LADDER),SERVERS,CTX)
        live={k:v for k,v in SERVERS.items() if k!='s2'}
        self.assertEqual(X.load_doc(r)['lanes'][0]['servers_seen'],{k:SERVERS[k] for k in ('s1','s2','s3')})
        out=self.E.tick(r,{'s1':'up','s3':'up'},live,CTX,False)
        self.assertEqual((out['code'],out['lanes'][0]['to']),(None,'s1'))
        r.reboot()
        self.assertEqual(self.E.boot(r,live,CTX)['code'],None,'the selector loads (before: PLAIN-LANE-NO-SERVER for every lane)')
        self.assertTrue(self.E.add(r,dict(DEST,chain={'p1':{'protocol':'wireguard','servers':['s1']}}),live,CTX)['done'],'a new lane is accepted')
        out=self.E.add(r,dict(DEV,chain={'p1':{'protocol':'wireguard','servers':['s2']}}),live,CTX)
        self.assertEqual((out['done'],out['code']),(False,'PLAIN-LANE-NO-SERVER'),'a NEW lane only from the live channels')
        self.assertTrue(self.E.remove(r,'L1',live,CTX,True)['done'],'removable (before: PLAIN-LANE-NO-SERVER)')
        self.assertFalse([k for k in r.uci if 'hs_L1' in k])


class Review1220Python(unittest.TestCase):
    """Python-only parts: the shared directory lock (finding 3) and the directory fsync of RealIO (finding 8)."""

    def test_the_rpc_and_the_pass_share_one_lock(self):
        import os,tempfile
        d=tempfile.mkdtemp();path=os.path.join(d,'run','plain-lanes.lock')
        try:
            self.assertTrue(X._lock(path));self.assertFalse(X._lock(path),'held: the second taker is refused')
            old=time_now()-301;os.utime(path,(old,old))
            self.assertTrue(X._lock(path),'older than 300 s: a stale lock is broken')
            X._unlock(path);self.assertFalse(os.path.exists(path))
        finally:
            shutil.rmtree(d,ignore_errors=True)
        r=Router();r.locked=True
        out=X.rpc({'action':'enable','confirm':True},io=r,platform='plain-openwrt',rows=ROWS,texts=TEXTS,lock=r.lock,unlock=r.unlock)
        self.assertEqual(out['code'],'PLAIN-LANE-BUSY')

    def test_pbr_rules_alone_do_not_mean_running(self):
        """a12-71 (Nano 81a241ef X1): `running` == 0 wins; an init script without `running` falls back to rules AND enabled=1;
        enabled=0 with a failing `running` and leftover rules is a dead pbr."""
        from unittest import mock
        NL=chr(10)
        RULES='30000:  from all fwmark 0x10000/0xff0000 lookup pbr_wan'+NL
        io=X.RealIO()
        def run(rc,out):return mock.patch.object(X.RealIO,'_run',return_value=(rc,out))
        def rules(text):return mock.patch.object(X.RealIO,'_out',return_value=text)
        with rules(RULES):
            with run(0,''):self.assertTrue(io._pbr_running(True,'0'),'running==0 wins, even with enabled=0 (started by hand)')
            with run(1,''):self.assertFalse(io._pbr_running(True,'0'),'dead pbr, stale rules, enabled=0: not running')
            with run(1,''):self.assertFalse(io._pbr_running(True,'1'),'`running` said no without usage text: not running')
            with run(1,'Syntax: /etc/init.d/pbr [command]'+NL+'Usage: unknown command running'+NL):
                self.assertTrue(io._pbr_running(True,'1'),'old pbr without `running`: rules + enabled=1')
                self.assertFalse(io._pbr_running(True,'0'),'old pbr, enabled=0: leftover rules do not count')
                self.assertFalse(io._pbr_running(True,None),'enabled unknown: not running')
            self.assertFalse(io._pbr_running(False,'1'),'no init script: rules alone prove nothing')
        with rules('0:  from all lookup local'+NL):
            with run(1,'Unknown command: running'):self.assertFalse(io._pbr_running(True,'1'),'no `lookup pbr_` rule')

    def test_realio_write_fsyncs_the_directory(self):
        import os,tempfile
        d=tempfile.mkdtemp();calls=[]
        real=os.fsync
        def spy(fd):
            calls.append(os.path.isdir('/proc/self/fd/%d'%fd) if os.path.exists('/proc/self/fd') else fd);real(fd)
        os.fsync=spy
        try:
            self.assertTrue(X.RealIO().write(os.path.join(d,'sub','j.json'),'{}\n'))
        finally:
            os.fsync=real;shutil.rmtree(d,ignore_errors=True)
        self.assertEqual(len(calls),2,'the file, then its directory (the rename on flash)')
        if os.path.exists('/proc/self/fd'):self.assertEqual(calls,[False,True])


def time_now():
    import time
    return time.time()


LUA=shutil.which('lua5.1') or shutil.which('lua')
EL=LuaTwin(LUA,str(HERE/'lua/plain_apply_driver.lua')) if LUA else None


@unittest.skipUnless(LUA,'lua not installed')
class AddLua(Add):E=EL


@unittest.skipUnless(LUA,'lua not installed')
class RemoveLua(Remove):E=EL


@unittest.skipUnless(LUA,'lua not installed')
class PowerCutsLua(PowerCuts):E=EL


@unittest.skipUnless(LUA,'lua not installed')
class AutoLua(Auto):E=EL


@unittest.skipUnless(LUA,'lua not installed')
class Review1220Lua(Review1220):E=EL


def _state_of(r):
    files={}
    for k,v in r.files.items():
        try:
            files[k]=json.loads(v) if k.endswith('.json') else v
        except ValueError:
            files[k]=v
    return {'files':files,'uci':r.uci,'order':r.order,'nft':r.nft,'rules':sorted(json.dumps(x,sort_keys=True) for x in r.rules),
            'routes':sorted(json.dumps(x,sort_keys=True) for x in r.routes)}


@unittest.skipUnless(LUA,'lua not installed')
class Parity(unittest.TestCase):
    """Identical behaviour: the same scenario on two fresh routers, one per twin -> the same commands in the same order,
    the same files written in the same order (JSON files compared parsed) and the same final router state."""

    def scenario(self,E,cut=None):
        r=Router();out=[]
        def step(fn):
            try:
                out.append(json.loads(json.dumps(fn())))
            except PowerCut:
                out.append('cut');r.reboot()
        step(lambda:E.add(r,ALL,SERVERS,CTX))
        step(lambda:E.add(r,DEST,SERVERS,CTX))
        if cut is not None:r.crash_at=r.ops+cut
        step(lambda:E.add(r,DEV,SERVERS,CTX))
        r.crash_at=None
        step(lambda:E.resume(r,SERVERS,CTX))
        step(lambda:E.boot(r,SERVERS,CTX))
        step(lambda:E.tick(r,{'s1':'up','s2':'up','s3':'up'},SERVERS,CTX,False))
        step(lambda:E.tick(r,{'s1':'down','s2':'up','s3':'up'},SERVERS,CTX,True))
        step(lambda:E.tick(r,{'s1':'down','s2':'up','s3':'up'},SERVERS,CTX,False))
        step(lambda:E.remove(r,'L3',SERVERS,CTX,True))
        step(lambda:E.remove(r,'L1',SERVERS,CTX,False))
        return out,r

    def test_traces_equal(self):
        for cut in (None,5,17,29,41):
            a,ra=self.scenario(X,cut);b,rb=self.scenario(EL,cut)
            self.assertEqual(a,b,'results, cut %r'%cut)
            self.assertEqual(ra.log,rb.log,'command trace, cut %r'%cut)
            self.assertEqual([w[0] for w in ra.writes],[w[0] for w in rb.writes],'write order, cut %r'%cut)
            self.assertEqual(_state_of(ra),_state_of(rb),'final router state, cut %r'%cut)

    def test_ctx_from_router_texts(self):
        self.assertEqual(json.loads(json.dumps(X.ctx_from(TEXTS))),EL._call('ctx_from',None,[TEXTS]))

    def review_scenario(self,E):
        """Review 12.11.2026: the new paths (move + flap, a removal refused after 'removed' and finished by Remove, a
        disabled channel, a lane refused without conntrack, a cut inside the retry)."""
        r=Router();out=[]
        def step(fn):
            try:
                out.append(json.loads(json.dumps(fn())))
            except PowerCut:
                out.append('cut');r.reboot()
        live={k:v for k,v in SERVERS.items() if k!='s2'}
        step(lambda:E.add(r,dict(ALL,chain=G.LADDER,character='fast'),SERVERS,CTX))
        step(lambda:E.add(r,DEST,SERVERS,CTX))
        step(lambda:E.tick(r,{'s1':'up','s2':'up','s3':'up'},SERVERS,CTX,False))
        r.flap('hw1')
        step(lambda:E.tick(r,{'s1':'down','s2':'up','s3':'up'},SERVERS,CTX,False))
        restore=_breaking(r,_ks_check(r))
        step(lambda:E.remove(r,'L3',SERVERS,CTX,True))
        restore();r.crash_at=r.ops+4
        step(lambda:E.remove(r,'L3',SERVERS,CTX,True))
        step(lambda:E.resume(r,SERVERS,CTX))
        step(lambda:E.boot(r,live,CTX))
        step(lambda:E.tick(r,{'s1':'up','s3':'up'},live,CTX,False))
        step(lambda:E.add(r,DEV,live,CTX))
        r.conntrack=False
        step(lambda:E.add(r,dict(DEV,chain={'p1':{'protocol':'wireguard','servers':['s1']}}),live,CTX))
        r.conntrack=True
        step(lambda:E.remove(r,'L1',live,CTX,True))
        return out,r

    def test_review_traces_equal(self):
        a,ra=self.review_scenario(X);b,rb=self.review_scenario(EL)
        self.assertIn('cut',a)
        self.assertEqual(a,b,'results')
        self.assertEqual(ra.log,rb.log,'command trace')
        self.assertEqual([w[0] for w in ra.writes],[w[0] for w in rb.writes],'write order')
        self.assertEqual(_state_of(ra),_state_of(rb),'final router state')


FW="""firewall.lan=zone
firewall.lan.name='lan'
firewall.lan.network='lan' 'guest'
firewall.wan=zone
firewall.wan.name='wan'
firewall.wan.network='wan' 'wan6'
"""
NET="""network.lan=interface
network.lan.device='br-lan'
network.guest=interface
network.guest.device='br-guest'
network.wan=interface
network.wan.device='eth0'
network.hw1=interface
network.hw1.proto='wireguard'
network.nl1=interface
network.nl1.proto='none'
network.nl1.device='tun_nl1'
"""
TEXTS={'firewall':FW,'network':NET,'route4':'[{"dst":"default","dev":"pppoe-wan"}]','route6':'[]',
       'resolv':'nameserver 192.168.1.1\nnameserver fe80::1%eth0\n','dnsmasq':'Dnsmasq version 2.90 ... nftset ...',
       'doh':(HERE.parent/'files/usr/share/homensai-vpn/doh-endpoints.json').read_text(encoding='utf-8'),'nft':True,
       'dhcp':"dhcp.cfg01411c=dnsmasq\ndhcp.lan=dhcp\ndhcp.lan.interface='lan'\ndhcp.wan=dhcp\ndhcp.wan.ignore='1'\n"}
ROWS=[{'id':'wireguard:hw1','protocol':'wireguard','interface':'hw1','name':'NL','administrative_state':'enabled'},
      {'id':'openvpn:nl1','protocol':'openvpn','section':'nl1','interface':'nl1','name':'nl1','administrative_state':'enabled'}]


class Rpc(unittest.TestCase):
    def call(self,r,body,platform='plain-openwrt'):
        return X.rpc(body,io=r,platform=platform,rows=ROWS,texts=TEXTS,lock=lambda:True,unlock=lambda:None)

    def test_ctx_from_router_texts(self):
        c=X.ctx_from(TEXTS)
        self.assertEqual((c['lan_ifs'],c['wan_ifs'],c['main_upstreams']),(['br-lan','br-guest'],['eth0','pppoe-wan'],['192.168.1.1']))
        self.assertTrue(all(c['caps'].values()))
        m,err=PL.build([],{},c);self.assertIsNone(err,'the shipped DoH list is accepted (no overlap, valid)')

    def test_gl_firmware_refused_for_every_action(self):
        r=Router()
        for a in X.ACTIONS:
            self.assertEqual(self.call(r,{'action':a,'confirm':True},platform='gl')['code'],'PLAIN-OWNED-GL-FIRMWARE')
        self.assertEqual((r.files,r.log),({},[]))

    def test_off_by_default_view_and_enable(self):
        r=Router()
        for sec in ('dhcp.lan','dhcp.wan'):r.uci[sec]={'.type':'dhcp'};r.order.append(sec)
        v=self.call(r,{'action':'view'})
        self.assertEqual((v['enabled'],v['gate']),(False,'PLAIN-OWNED-OFF'))
        self.assertIn('проверено только в эмуляции',v['label'][0])
        self.assertEqual([x['id'] for x in v['servers']],['openvpn:nl1','wireguard:hw1'])
        lane={'lane_id':'L1','purpose':'Дом','selector':{'kind':'all'},'dns':{'resolvers':['10.9.0.1']},
              'chain':{'p1':{'protocol':'wireguard','servers':['wireguard:hw1']},'p2':{'protocol':'openvpn','servers':['openvpn:nl1']}}}
        self.assertEqual(self.call(r,{'action':'add','lane':lane,'confirm':True})['code'],'PLAIN-OWNED-OFF')
        self.assertEqual(self.call(r,{'action':'enable'})['code'],'PLAIN-LANE-CONFIRM')
        self.assertTrue(self.call(r,{'action':'enable','confirm':True})['enabled'])
        pv=self.call(r,{'action':'preview','lane':lane,'confirm':True})
        self.assertTrue(pv['done'],pv);self.assertIn('add table inet homensai',pv['ks'])
        out=self.call(r,{'action':'add','lane':lane,'confirm':True})
        self.assertTrue(out['done'],out)
        self.assertEqual(r.egress(1),'blackhole')
        self.assertIn('tun_nl1',r.nft['sets']['L1_devs']['elems'])
        self.assertEqual((r.uci['dhcp.lan'].get('instance'),r.uci['dhcp.wan'].get('instance')),('cfg01411c','cfg01411c'),
                         'dhcp pinned to the main instance while a lane instance exists (23.05 bench)')
        self.assertEqual(sorted(r.uci['firewall.hs_vpn']['network']),['hw1','nl1'],'tunnels outside any zone go into hs_vpn (23.05 bench)')
        self.assertEqual((r.uci['firewall.hs_vpn_f_lan']['src'],r.uci['firewall.hs_vpn_f_lan']['dest']),('lan','hs_vpn'))
        self.assertEqual(self.call(r,{'action':'disable','confirm':True})['part'],'lanes','lanes first')
        self.assertTrue(self.call(r,{'action':'remove','lane_id':'L1','confirm':True})['done'])
        self.assertIsNone(r.uci['dhcp.lan'].get('instance'),'unpinned with the last lane instance')
        self.assertNotIn('dhcp_pinned',X.load_doc(r))
        self.assertFalse(self.call(r,{'action':'disable','confirm':True})['enabled'])

    def test_bad_action(self):
        self.assertEqual(self.call(Router(),{'action':'drop-all'})['code'],'PLAIN-LANE-INVALID')

    def test_pbr_conflict_refuses_enable_and_start_view_shows_it(self):
        """a12-70 item 10: the mode and Auto are not turned on over pbr's marks; view shows the code; stop/disable stay."""
        r=Router();r.pbr_info={'installed':True,'enabled':'1','boot':False,'fw_mask':'0x00ff0000'}
        out=self.call(r,{'action':'enable','confirm':True})
        self.assertEqual((out['done'],out['code'],out['mask']),(False,'LANES-PBR-CONFLICT','0x00ff0000'))
        self.assertNotIn(X.DOC,r.files)
        self.assertEqual(self.call(r,{'action':'view'})['conflict']['code'],'LANES-PBR-CONFLICT')
        r.pbr_info=None
        self.assertTrue(self.call(r,{'action':'enable','confirm':True})['enabled'])
        self.assertIsNone(self.call(r,{'action':'view'})['conflict'])
        r.pbr_info={'installed':True,'enabled':'1','fw_mask':'ff0000'}
        self.assertEqual(self.call(r,{'action':'start','confirm':True})['code'],'LANES-PBR-CONFLICT')
        self.assertIsNot(X.load_doc(r).get('auto'),True)
        self.assertTrue(self.call(r,{'action':'stop','confirm':True})['done'],'the owner Stop is never refused')


MROWS=[{'id':'wireguard:hw1','protocol':'wireguard','interface':'hw1','name':'NL','administrative_state':'enabled','code':None},
       {'id':'openvpn:nl1','protocol':'openvpn','section':'nl1','interface':'nl1','name':'nl1','administrative_state':'enabled','code':None}]
MARK='/var/run/homensai-vpn/plain-lanes.boot'


class MonitorPass(unittest.TestCase):
    """Owner 12.11.2026: Auto of the plain lanes runs in the monitor pass (both runtimes); the owner's Start/Stop decides,
    never a silent Start; resume + boot once per boot."""
    E=X

    def pass_(self,r,rows):return json.loads(json.dumps(self.E.monitor_pass(r,rows,MARK)))

    def rpc(self,r,body):
        return X.rpc(body,io=r,platform='plain-openwrt',rows=ROWS,texts=TEXTS,lock=lambda:True,unlock=lambda:None)

    def test_auto_stub_refuses_the_start_and_holds_the_lanes(self):
        """a12-98 (owner decision 27.11.2026): while the package ships the Auto stub flag (VPN-INST-187) the plain lanes' Start is
        refused with AUTO-RETIRED before anything is written, an Auto flag stored earlier switches nothing, Stop is untouched; both twins."""
        r=Router();r.router_texts=TEXTS
        for sec in ('dhcp.lan','dhcp.wan'):r.uci[sec]={'.type':'dhcp'};r.order.append(sec)
        lane={'lane_id':'L1','selector':{'kind':'all'},'dns':{'resolvers':['10.9.0.1']},
              'chain':{'p1':{'protocol':'wireguard','servers':['wireguard:hw1']},'p2':{'protocol':'openvpn','servers':['openvpn:nl1']}}}
        self.rpc(r,{'action':'enable','confirm':True})
        self.assertTrue(self.rpc(r,{'action':'add','lane':lane,'confirm':True})['done'])
        self.assertTrue(self.rpc(r,{'action':'start','confirm':True})['auto'], 'without the flag the Start works as before')
        r.files[X.AUTO_RETIRED_FLAG]='VPN-INST-187\n'
        lua=(HERE.parent/'files/usr/lib/homensai-vpn/lua/plain_lane_apply.lua').read_text(encoding='utf-8')
        self.assertIn("M.AUTO_RETIRED_FLAG='"+X.AUTO_RETIRED_FLAG+"'",lua,'both twins read the same flag file')
        self.assertEqual(X.AUTO_RETIRED_FLAG,'/usr/share/homensai-vpn/auto-retired','the file of auto_control.AUTO_RETIRED_FLAG')
        out=self.pass_(r,MROWS)
        self.assertEqual(out['tick']['lanes'][0]['action'],'hold','an Auto flag stored before the stub switches nothing')
        before=dict(r.files)
        for body in ({'action':'start','confirm':True},{'action':'start'}):
            self.assertEqual(self.rpc(r,body),{'done':False,'code':'AUTO-RETIRED','part':'auto'},'the Start is refused with the stub code, with or without confirm')
        self.assertEqual(r.files,before,'nothing is written by the refused Start')
        self.assertFalse(self.rpc(r,{'action':'stop','confirm':True})['auto'],'Stop is untouched')
        r.files.pop(X.AUTO_RETIRED_FLAG)
        self.assertTrue(self.rpc(r,{'action':'start','confirm':True})['auto'],'the flag removed: the former behaviour')

    def test_owner_start_stop(self):
        r=Router();r.router_texts=TEXTS
        for sec in ('dhcp.lan','dhcp.wan'):r.uci[sec]={'.type':'dhcp'};r.order.append(sec)
        self.assertEqual(self.pass_(r,MROWS),{'enabled':False},'mode off: nothing at all')
        self.assertEqual(r.files,{})
        lane={'lane_id':'L1','selector':{'kind':'all'},'dns':{'resolvers':['10.9.0.1']},
              'chain':{'p1':{'protocol':'wireguard','servers':['wireguard:hw1']},'p2':{'protocol':'openvpn','servers':['openvpn:nl1']}}}
        self.rpc(r,{'action':'enable','confirm':True})
        self.assertEqual(self.rpc(r,{'action':'start'})['code'],'PLAIN-LANE-CONFIRM')
        self.assertTrue(self.rpc(r,{'action':'add','lane':lane,'confirm':True})['done'])
        out=self.pass_(r,MROWS)
        self.assertEqual((out['auto'],out['boot']['steps'][0]),(False,'load_sel'),'resume + boot on the first pass of the boot')
        self.assertEqual(out['tick']['lanes'][0]['action'],'hold','never a silent Start: Auto is off until the owner starts it')
        self.assertEqual(r.egress(1),'blackhole')
        self.assertNotIn('boot',self.pass_(r,MROWS),'once per boot')
        self.assertTrue(self.rpc(r,{'action':'start','confirm':True})['auto'])
        out=self.pass_(r,MROWS)
        self.assertEqual((out['tick']['lanes'][0]['action'],out['tick']['lanes'][0]['to']),('switch','wireguard:hw1'))
        self.assertEqual(r.egress(1),'tunnel')
        self.assertFalse(self.rpc(r,{'action':'stop','confirm':True})['auto'])
        rows=[dict(MROWS[0],code='VPN-001'),MROWS[1]]
        for _ in range(3):out=self.pass_(r,rows)
        self.assertEqual(out['tick']['lanes'][0]['action'],'hold','the owner Stop wins')
        self.assertEqual(r.uci['network.hs_L1_default']['interface'],'hw1')
        self.assertTrue(self.rpc(r,{'action':'start','confirm':True})['auto'])
        out=self.pass_(r,rows)
        self.assertEqual(out['tick']['lanes'][0]['to'],'openvpn:nl1','failover down the ladder after the Start')
        self.assertEqual(r.uci['network.hs_L1_default']['interface'],'nl1')
        self.assertFalse(self.rpc(r,{'action':'disable','confirm':True})['done'],'lanes first')

    def setup_lane(self,start=False):
        r=Router();r.router_texts=TEXTS
        for sec in ('dhcp.lan','dhcp.wan'):r.uci[sec]={'.type':'dhcp'};r.order.append(sec)
        self.rpc(r,{'action':'enable','confirm':True})
        self.assertTrue(self.rpc(r,{'action':'add','lane':MLANE,'confirm':True})['done'])
        if start:self.assertTrue(self.rpc(r,{'action':'start','confirm':True})['auto'])
        return r

    def test_pass_skips_while_the_rpc_holds_the_lock(self):
        """Review 12.11.2026 finding 3: the pass takes the RPC lock; busy = nothing done, the RPC's lock kept."""
        r=self.setup_lane()
        r.locked=True;before=(len(r.log),len(r.writes))
        self.assertEqual(self.pass_(r,MROWS),{'enabled':True,'busy':True})
        self.assertEqual((len(r.log),len(r.writes)),before,'nothing read-modify-written beside the RPC')
        self.assertTrue(r.locked,'the skipped pass does not release the RPC lock')
        r.locked=False
        self.assertIn('boot',self.pass_(r,MROWS))
        self.assertEqual(r.lock_log[-2:],['lock','unlock']);self.assertFalse(r.locked)

    def test_failed_resume_still_boots_and_runs_auto(self):
        """Review finding 4: a resume() failure (here conntrack removed after the add, a lane left pending) no longer
        stops boot() and the Auto pass; the next pass retries resume() (the selector is not loaded again)."""
        r=self.setup_lane(start=True)
        doc=X.load_doc(r);doc['lanes'][0]['state']='pending';r.files[X.DOC]=json.dumps(doc)
        r.conntrack=False;r.reboot()
        out=self.pass_(r,MROWS)
        self.assertEqual((out['resume']['action'],out['resume']['code'],out['resume']['tries']),('failed','PLAIN-LANE-NO-CONNTRACK',1))
        self.assertEqual(out['boot']['stage'],'full','the selector was loaded, its flush failed')
        self.assertEqual(r.files[MARK],'sel 1\n')
        self.assertEqual(out['tick'],{'code':None,'lanes':[]},'the Auto pass runs (the blocked lane is skipped)')
        self.assertNotEqual(r.egress(1),'direct')
        out=self.pass_(r,MROWS)
        self.assertEqual(out['resume']['action'],'none','the lane is blocked now: nothing left to resume')
        self.assertNotIn('boot',out,'the selector is not loaded again')
        self.assertEqual((r.files[MARK],lane_state(r,'L1')),('1\n','blocked'))
        self.assertNotEqual(r.egress(1),'direct')

    def test_failing_resume_retried_a_bounded_number_of_passes(self):
        """Review finding 4: a resume() that keeps failing (a removal whose new kill switch nft -c refuses) is retried
        RESUME_TRIES passes, then given up until the next boot (no flash writes every pass); the selector keeps being
        tried (read-only) and Auto holds; the owner's Remove then finishes the removal (finding 6)."""
        r=self.setup_lane(start=True)
        r.files[X.JOURNAL]='{"op":"remove","lane":"L1","last":"rt-off"}';r.reboot()
        restore=_breaking(r,_ks_check(r))
        for k in range(1,X.RESUME_TRIES+1):
            out=self.pass_(r,MROWS)
            self.assertEqual((out['resume']['code'],out['resume']['tries']),('PLAIN-NFT-CHECK-FAILED',k))
            self.assertEqual(out['boot']['steps'][0],'keep_blocked','the running KS still holds L1: STALE')
            self.assertNotEqual(r.egress(1),'direct')
        self.assertEqual(r.files[MARK],'boot\n')
        out=self.pass_(r,MROWS)
        self.assertNotIn('resume',out,'given up until the next boot')
        self.assertEqual(out['boot']['steps'][0],'keep_blocked')
        restore()
        self.assertEqual(self.rpc(r,{'action':'remove','lane_id':'L1','confirm':True})['step'],'cleaned')
        out=self.pass_(r,MROWS)
        self.assertEqual((out['boot']['code'],r.files[MARK]),(None,'1\n'))

    def test_boot_retried_until_the_ks_verifies_auto_held_meanwhile(self):
        """Review finding 4: the monitor started before netifd installed the lane blackhole: the selector is not loaded,
        Auto holds although the owner started it, and the next pass loads it (before: no selector until the reboot)."""
        r=self.setup_lane(start=True)
        r.reboot()
        t=str(PL.lane_table(1));late=[x for x in r.routes if x.get('table')==t]
        r.routes=[x for x in r.routes if x.get('table')!=t]
        out=self.pass_(r,MROWS)
        self.assertEqual((out['resume']['action'],out['boot']['steps'][0]),('none','keep_blocked'))
        self.assertEqual(out['tick']['lanes'][0]['action'],'hold','Auto holds while the kill switch is unverified')
        self.assertEqual(r.files[MARK],'boot\n')
        self.assertEqual(r.egress(1),'drop')
        r.routes+=late
        out=self.pass_(r,MROWS)
        self.assertNotIn('resume',out)
        self.assertEqual(out['boot']['steps'],['load_sel','verify_full','flush_ct'])
        self.assertEqual((out['tick']['lanes'][0]['action'],out['tick']['lanes'][0]['to']),('switch','wireguard:hw1'))
        self.assertEqual((r.files[MARK],r.egress(1)),('1\n','tunnel'))
        self.assertNotIn('boot',self.pass_(r,MROWS))

    def test_pbr_turned_on_later_holds_every_change(self):
        """a12-70 item 10: pbr switched on over our marks after the lane was made: the pass reports LANES-PBR-CONFLICT and
        changes nothing (no switch, the lane stays on its blackhole, never the WAN); pbr off again -> Auto resumes."""
        r=self.setup_lane(start=True)
        r.pbr_info={'installed':True,'enabled':'1','boot':True,'fw_mask':None}
        out=self.pass_(r,MROWS)
        self.assertEqual(out['conflict']['code'],'LANES-PBR-CONFLICT')
        self.assertEqual(out['tick'],{'code':'LANES-PBR-CONFLICT','lanes':[]})
        self.assertEqual(r.egress(1),'blackhole','held: not switched, not leaked')
        before=(len(r.log),len(r.writes))
        out=self.pass_(r,MROWS)
        self.assertEqual((len(r.log),len(r.writes)),before,'a held pass writes nothing')
        r.pbr_info['enabled']='0'
        out=self.pass_(r,MROWS)
        self.assertNotIn('conflict',out)
        self.assertEqual((out['tick']['lanes'][0]['action'],r.egress(1)),('switch','tunnel'))

    def test_marker_parse(self):
        for mk,want in ((None,(False,False,0)),('1\n',(True,True,0)),('boot\n',(True,False,0)),('try 3\n',(False,False,3)),
                        ('sel 2\n',(False,True,2)),('sel 2',(False,False,0)),('x 1\n',(False,False,0)),('try 1234\n',(False,False,0))):
            self.assertEqual(X._marker(mk),want,mk)


MLANE={'lane_id':'L1','selector':{'kind':'all'},'dns':{'resolvers':['10.9.0.1']},
       'chain':{'p1':{'protocol':'wireguard','servers':['wireguard:hw1']},'p2':{'protocol':'openvpn','servers':['openvpn:nl1']}}}


@unittest.skipUnless(LUA,'lua not installed')
class MonitorPassLua(MonitorPass):
    E=EL

    def test_marker_parse(self):
        for mk,want in ((None,[False,False,0]),('1\n',[True,True,0]),('boot\n',[True,False,0]),('try 3\n',[False,False,3]),
                        ('sel 2\n',[False,True,2]),('sel 2',[False,False,0]),('x 1\n',[False,False,0]),('try 1234\n',[False,False,0])):
            self.assertEqual(EL._call('marker',None,[mk]),want,mk)


@unittest.skipUnless(LUA,'lua not installed')
class MonitorParity(unittest.TestCase):
    """Identical monitor passes of both twins (review findings 3 and 4): results, commands, writes, final state."""

    def scenario(self,E):
        r=MonitorPass.setup_lane(MonitorPass('setup_lane'),start=True);out=[]
        def p():out.append(json.loads(json.dumps(E.monitor_pass(r,MROWS,MARK))))
        doc=X.load_doc(r);doc['lanes'][0]['state']='pending';r.files[X.DOC]=json.dumps(doc)
        r.conntrack=False;r.reboot()
        for _ in range(X.RESUME_TRIES+1):p()
        r.conntrack=True;r.reboot()
        t=str(PL.lane_table(1));late=[x for x in r.routes if x.get('table')==t];r.routes=[x for x in r.routes if x.get('table')!=t]
        p();r.routes+=late;p();r.locked=True;p();r.locked=False;p()
        r.files[X.JOURNAL]='{"op":"remove","lane":"L1","last":"rt-off"}';r.reboot()
        restore=_breaking(r,_ks_check(r))
        for _ in range(X.RESUME_TRIES+1):p()
        restore();p()
        return out,r

    def test_traces_equal(self):
        a,ra=self.scenario(X);b,rb=self.scenario(EL)
        self.assertEqual(a,b,'results')
        self.assertEqual(ra.log,rb.log,'command trace')
        self.assertEqual([w[0] for w in ra.writes],[w[0] for w in rb.writes],'write order')
        self.assertEqual(_state_of(ra),_state_of(rb),'final router state')
        self.assertEqual(ra.lock_log,rb.lock_log,'lock calls')


class Scope(unittest.TestCase):
    def test_gl_mode_never_imports_the_plain_modules(self):
        lib=HERE.parent/'files/usr/lib/homensai-vpn'
        for name in ('lanes.py','lane_apply.py','lane_dispatch.py','pair_auto.py','lua/lanes.lua','lua/lane_apply.lua'):
            text=(lib/name).read_text(encoding='utf-8')
            for mod in ('plain_lanes','plain_killswitch','plain_owned','plain_lane_apply'):self.assertNotIn(mod,text,name)

    def test_label(self):
        src=(HERE.parent/'files/usr/lib/homensai-vpn/plain_lane_apply.py').read_text(encoding='utf-8')
        self.assertIn('VERIFIED ONLY IN EMULATION',src)
        self.assertIn('NOT TESTED ON A REAL ROUTER',src)


if __name__=='__main__':
    unittest.main()
