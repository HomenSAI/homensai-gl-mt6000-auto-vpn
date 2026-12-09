# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""R31 lanes on plain Linux/OpenWrt: kill switch, selector, verify and plans (plain_killswitch.py, twin
lua/plain_killswitch.lua, shared cases plain_killswitch_cases.json). Review findings of 10.11 parts D and E are pinned here.
Developed and verified only in emulation."""
import copy
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB));sys.path.insert(0,str(HERE))
import plain_lanes as PL  # noqa: E402
import plain_killswitch as KS  # noqa: E402
import gen_plain_lanes_cases as GL  # noqa: E402
import gen_plain_killswitch_cases as G  # noqa: E402

CASES=json.loads((HERE/'plain_killswitch_cases.json').read_text(encoding='utf-8'))
LUA=shutil.which('lua5.1') or shutil.which('lua')


def by_name(name):return next(c['expect'] for c in CASES['cases'] if c['name']==name)


class Shared(unittest.TestCase):
    def test_file_current(self):
        self.assertEqual((HERE/'plain_killswitch_cases.json').read_text(encoding='utf-8'),G.text(),'run python3 router/tests/gen_plain_killswitch_cases.py')

    def test_replay_python(self):
        for c in CASES['cases']:
            mdl=CASES['models'][c['model']] if c['model'] else None
            self.assertEqual(GL.run(KS,c['fn'],c['args'],mdl),c['expect'],c['name'])

    @unittest.skipUnless(LUA,'lua not installed')
    def test_lua_twin(self):
        out=subprocess.run([LUA,str(HERE/'lua/test_plain_killswitch.lua')],cwd=str(HERE.parent.parent),stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT,universal_newlines=True)
        self.assertEqual(out.returncode,0,out.stdout)


class ReviewFindings(unittest.TestCase):
    def test_d1_journal_markers_are_steps(self):
        self.assertEqual(by_name("remove_resume 'sel-off'"),by_name("remove_resume 'apply_sel'"))
        self.assertEqual(by_name("add_resume 'ks-applied'"),['keep_ks','revert_dns','mark_blocked'])
        self.assertTrue(by_name("order_ok ['persisted', 'ks-applied', 'ks-verified', 'sel-file', 'sel-applied', 'full', 'ct-flushed', 'dns-file', 'dns-applied', 'done']"))

    def test_e1_unknown_marker_blocks_never_rolls_forward(self):
        for last in ('bogus','sel-o','ks-applied','full'):
            steps=by_name('remove_resume %r'%last)
            self.assertEqual(steps,['keep_ks','mark_blocked'],last)
            self.assertNotIn('apply_ks',steps)

    def test_e2_dns_written_only_after_full_verify(self):
        steps=[s['step'] for s in KS.ADD_PLAN]
        self.assertLess(steps.index('verify_full'),steps.index('persist_dns'))
        self.assertLess(steps.index('persist_dns'),steps.index('apply_dns'))
        self.assertEqual(KS.NEEDS['persist_dns'],'verify_full')
        self.assertFalse(by_name("order_ok ['persist', 'apply_ks', 'verify_ks', 'persist_sel', 'apply_sel', 'persist_dns']"))

    def test_e3_dns_off_before_the_ks_drop_goes(self):
        steps=[s['step'] for s in KS.REMOVE_PLAN]
        self.assertLess(steps.index('dns_off'),steps.index('persist_ks'))
        self.assertLess(steps.index('dns_off'),steps.index('apply_ks'))
        self.assertLess(steps.index('verify_sel_off'),steps.index('dns_off'))

    def test_e4_domain_sets_restored_at_boot(self):
        text=by_name('render_dom full: kept, deduplicated, family-checked')
        self.assertIn('add element inet homensai L3_dst4_dom { 198.51.100.1, 203.0.113.9 }',text)
        self.assertIn('add element inet homensai L3_dst6_dom { 2001:db8::4, 2001:db8::5 }',text)
        self.assertNotIn('flush',text)
        self.assertTrue(text.startswith('# HomenS.AI plain lanes: domain set restore'))
        self.assertIn('add table inet homensai',text,'self-contained: never references a missing table')

    def test_e5_conntrack_flush_after_the_selector(self):
        steps=[s['step'] for s in KS.ADD_PLAN]
        self.assertEqual(steps.index('flush_ct'),steps.index('verify_full')+1)
        self.assertEqual(by_name("boot_next {'ok': True}"),['load_sel','verify_full','flush_ct'])
        self.assertEqual(by_name('flush_steps'),[['conntrack','-F'],['conntrack','-F','-f','ipv6']])

    def test_e6_wan_default_through_lan_ifs_is_stale(self):
        v=by_name('verify wan_in_lan_ifs full')
        self.assertEqual((v['ok'],v['code'],v['part']),(False,'PLAIN-KS-STALE','lan_ifs'))

    def test_d2_interval_sets_merged(self):
        for name in ('verify interval_merged full','verify doh_merged full','verify full model doh_merged full'):
            self.assertTrue(by_name(name)['ok'],name)
        self.assertEqual(by_name('verify interval_wrong full')['code'],'PLAIN-KS-STALE')

    def test_no_leak_window_in_either_plan(self):
        for name in ('leak_free ADD_STATES up=True','leak_free ADD_STATES up=False','leak_free REMOVE_STATES up=True','leak_free REMOVE_STATES up=False'):
            self.assertIsNone(by_name(name),name)
        self.assertEqual(by_name('leak_free: KS removed before the journal says removed'),'dns_off')

    def test_fw4_include_not_nftables_d(self):
        steps=by_name('include_steps')
        self.assertIn(['uci','set','firewall.hs_ks.position=ruleset-post'],steps)
        self.assertIn(['uci','set','firewall.hs_ks.path=/etc/homensai/plain/ks.nft'],steps)
        src=(LIB/'plain_killswitch.py').read_text(encoding='utf-8')
        self.assertNotIn("'/etc/nftables.d/",src)

    def test_ks_never_marks_sel_never_adds_table(self):
        mdl=CASES['models']['m1']
        m,err=PL.build(copy.deepcopy(mdl['lanes']),copy.deepcopy(mdl['servers']),copy.deepcopy(mdl['ctx']))
        self.assertIsNone(err)
        self.assertNotIn('mark set',KS.render_ks(m))
        self.assertNotIn('add table',KS.render_sel(m))
        self.assertNotIn('flush set inet homensai L3_dst4_dom',KS.render_ks(m),'domain sets are never flushed by a render')


if __name__=='__main__':
    unittest.main()
